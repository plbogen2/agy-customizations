#!/usr/bin/env python3
"""Cross-platform on-demand skill loader for Antigravity / Jetski.

Indexes dormant SKILL.md files from cold-storage vaults (with mtime-validated
JSON caching), searches them using multi-signal BM25-style ranking, loads
instructions and bundled files on demand with token estimates, and optionally
toggles include_only entries in ~/.gemini/config/skills.json.
Uses Python 3.10+ stdlib only.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

IGNORED_DIRS: frozenset[str] = frozenset(
    {".git", "__pycache__", "node_modules", ".venv", "venv"}
)
SKILLS_JSON_REL = Path(".gemini") / "config" / "skills.json"
VAULTS_JSON_REL = Path(".gemini") / "config" / "skill_vaults.json"
DEFAULT_VAULT_REL = Path(".gemini") / "skill-vault"
GH_VAULT_SUBDIR = "github"
GH_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", re.DOTALL)
TOKEN_RE = re.compile(r"[a-z0-9]+")
CHARS_PER_TOKEN = 4


@dataclass(frozen=True)
class SkillEntry:
    """Metadata for a discovered dormant skill."""

    name: str
    description: str
    tags: str
    skill_dir: str
    skill_md: str
    vault: str
    tokens_est: int = 0


def estimate_tokens(text: str) -> int:
    """Estimate LLM token count (~4 chars/token)."""
    return max(1, (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN)


def parse_frontmatter(text: str) -> dict[str, str]:
    """Parse simple YAML frontmatter (name, description, tags) without PyYAML."""
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}
    block = match.group(1)
    result: dict[str, str] = {}
    current_key: str | None = None
    folded_lines: list[str] = []

    def _flush() -> None:
        nonlocal current_key, folded_lines
        if current_key is not None:
            result[current_key] = " ".join(
                part.strip() for part in folded_lines if part.strip()
            ).strip("\"'")
        current_key = None
        folded_lines = []

    for raw_line in block.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        if raw_line[0].isspace() and current_key is not None:
            folded_lines.append(raw_line)
            continue
        _flush()
        if ":" not in raw_line:
            continue
        key, val = raw_line.split(":", 1)
        current_key = key.strip()
        cleaned = val.strip()
        if cleaned not in {">", ">-", "|", "|-", ""}:
            folded_lines.append(cleaned)
    _flush()
    return result


def load_configured_vaults(
    repo_root: Path, home: Path, extra_vaults: list[Path] | None = None
) -> list[Path]:
    """Return deduplicated list of default, configured, and extra vaults."""
    candidates: list[Path] = [repo_root / "catalog", home / DEFAULT_VAULT_REL]
    vaults_cfg = home / VAULTS_JSON_REL
    if vaults_cfg.exists():
        raw = vaults_cfg.read_text(encoding="utf-8", errors="replace").strip()
        if raw:
            data = json.loads(raw)
            for item in data.get("vaults", []):
                if isinstance(item, str) and item.strip():
                    if item.startswith("~/"):
                        candidates.append(home / item[2:])
                    else:
                        candidates.append(Path(item).expanduser())
    if extra_vaults:
        candidates.extend(extra_vaults)

    unique: list[Path] = []
    seen: set[str] = set()
    for p in candidates:
        key = p.resolve().as_posix() if p.exists() else p.as_posix()
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def save_vault_config(
    vaults_cfg: Path, vault_dir: Path, *, add: bool, home: Path
) -> bool:
    """Add or remove a vault directory in skill_vaults.json."""
    if vaults_cfg.exists() and vaults_cfg.read_text(encoding="utf-8").strip():
        data = json.loads(vaults_cfg.read_text(encoding="utf-8"))
    else:
        data = {"vaults": []}
    vaults: list[str] = data.setdefault("vaults", [])
    formatted = _format_vault_path(vault_dir, home)

    if add:
        if formatted in vaults:
            return False
        vaults.append(formatted)
    else:
        if formatted not in vaults:
            return False
        vaults.remove(formatted)

    vaults_cfg.parent.mkdir(parents=True, exist_ok=True)
    vaults_cfg.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return True


def sync_github_repo(
    repo_slug: str,
    home: Path,
    *,
    vault_root: Path | None = None,
) -> tuple[str, Path]:
    """Shallow-clone or fast-forward a GitHub repo into ~/.gemini/skill-vault/github/.

    Validates owner/repo format, clones/pulls using git without shell=True,
    and registers the directory in skill_vaults.json.
    Returns (action, local_path) where action is 'cloned' or 'updated'.
    """
    cleaned = repo_slug.strip().removesuffix(".git")
    if not GH_REPO_RE.match(cleaned):
        raise ValueError(
            f"Invalid GitHub repo slug '{repo_slug}'. Expected 'owner/repo'."
        )

    gh_root = vault_root or (home / DEFAULT_VAULT_REL / GH_VAULT_SUBDIR)
    dest = gh_root / cleaned.replace("/", "__")

    if (dest / ".git").exists():
        subprocess.run(
            ["git", "-C", str(dest), "pull", "--ff-only", "--quiet"],
            check=True,
        )
        action = "updated"
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/{cleaned}.git"
        subprocess.run(
            ["git", "clone", "--depth", "1", "--quiet", url, str(dest)],
            check=True,
        )
        action = "cloned"

    save_vault_config(home / VAULTS_JSON_REL, dest, add=True, home=home)
    return action, dest


def sync_all_github_repos(home: Path) -> list[tuple[str, Path]]:
    """Fast-forward all GitHub repos currently under ~/.gemini/skill-vault/github/."""
    gh_root = home / DEFAULT_VAULT_REL / GH_VAULT_SUBDIR
    if not gh_root.exists():
        return []
    results: list[tuple[str, Path]] = []
    for child in sorted(gh_root.iterdir()):
        if child.is_dir() and (child / ".git").exists():
            subprocess.run(
                ["git", "-C", str(child), "pull", "--ff-only", "--quiet"],
                check=True,
            )
            results.append(("updated", child))
    return results


def _vault_fingerprint(vaults: list[Path]) -> list[tuple[str, float]]:
    """Compute (resolved_path, mtime) pairs for cache invalidation."""
    fp: list[tuple[str, float]] = []
    for v in vaults:
        if v.exists() and v.is_dir():
            fp.append((v.resolve().as_posix(), v.stat().st_mtime))
    return fp


def _default_cache_path() -> Path:
    return Path(tempfile.gettempdir()) / "agy-skill-loader-index.json"


def discover_skills(
    vaults: list[Path],
    *,
    cache_path: Path | None = None,
    use_cache: bool = True,
) -> list[SkillEntry]:
    """Discover all SKILL.md files across vaults, using an mtime-checked cache."""
    resolved_cache = cache_path or _default_cache_path()
    fingerprint = _vault_fingerprint(vaults)

    if use_cache and resolved_cache.exists():
        try:
            cached = json.loads(resolved_cache.read_text(encoding="utf-8"))
            if cached.get("fingerprint") == [list(x) for x in fingerprint]:
                return [SkillEntry(**item) for item in cached.get("entries", [])]
        except (OSError, json.JSONDecodeError, TypeError):
            pass

    entries: list[SkillEntry] = []
    seen_dirs: set[Path] = set()
    for vault in vaults:
        if not vault.exists() or not vault.is_dir():
            continue
        resolved_vault = vault.resolve()
        for skill_md in sorted(resolved_vault.rglob("SKILL.md")):
            if any(part in IGNORED_DIRS for part in skill_md.parts):
                continue
            skill_dir = skill_md.parent.resolve()
            if skill_dir in seen_dirs:
                continue
            seen_dirs.add(skill_dir)
            text = skill_md.read_text(encoding="utf-8", errors="replace")
            meta = parse_frontmatter(text)
            entries.append(
                SkillEntry(
                    name=meta.get("name") or skill_dir.name,
                    description=meta.get("description", ""),
                    tags=meta.get("tags", ""),
                    skill_dir=skill_dir.as_posix(),
                    skill_md=skill_md.as_posix(),
                    vault=resolved_vault.as_posix(),
                    tokens_est=estimate_tokens(text),
                )
            )

    if use_cache:
        try:
            resolved_cache.write_text(
                json.dumps(
                    {
                        "fingerprint": [list(x) for x in fingerprint],
                        "entries": [asdict(e) for e in entries],
                    }
                ),
                encoding="utf-8",
            )
        except OSError:
            pass
    return entries


def _tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def search_skills(
    entries: list[SkillEntry], query: str, *, limit: int | None = None
) -> list[SkillEntry]:
    """Rank entries using BM25-style IDF + field-weighted scoring (OR semantics)."""
    q_tokens = _tokenize(query)
    if not q_tokens:
        return list(entries[:limit] if limit else entries)

    n_docs = len(entries)
    if n_docs == 0:
        return []

    doc_tokens: list[list[str]] = [
        _tokenize(f"{e.name} {e.tags} {e.description}") for e in entries
    ]
    df: Counter[str] = Counter()
    for toks in doc_tokens:
        df.update(set(toks))

    avg_dl = sum(len(t) for t in doc_tokens) / n_docs or 1.0
    k1 = 1.5
    b = 0.75
    query_lower = query.strip().lower()

    scored: list[tuple[float, SkillEntry]] = []
    for entry, toks in zip(entries, doc_tokens):
        tf = Counter(toks)
        dl = len(toks) or 1
        score = 0.0
        for qt in set(q_tokens):
            freq = tf.get(qt, 0)
            if freq == 0:
                continue
            idf = math.log(1.0 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
            bm25 = idf * (freq * (k1 + 1.0)) / (freq + k1 * (1.0 - b + b * dl / avg_dl))
            field_boost = 2.0 if qt in entry.name.lower() else 1.0
            score += bm25 * field_boost

        if score > 0.0:
            if query_lower in entry.name.lower():
                score += 3.0
            scored.append((score, entry))

    scored.sort(key=lambda pair: (-pair[0], pair[1].name.lower()))
    results = [pair[1] for pair in scored]
    return results[:limit] if limit else results


def load_skill_content(
    entries: list[SkillEntry], skill_name: str
) -> tuple[SkillEntry, str, list[str]]:
    """Find skill_name and return (entry, markdown_text, bundled_files)."""
    target_lower = skill_name.lower()
    matched = next(
        (e for e in entries if e.name.lower() == target_lower), None
    )
    if matched is None:
        raise KeyError(f"Skill not found in vaults: {skill_name}")

    md_path = Path(matched.skill_md)
    skill_dir = Path(matched.skill_dir)
    content = md_path.read_text(encoding="utf-8", errors="replace")
    bundled = [
        p.relative_to(skill_dir).as_posix()
        for p in sorted(skill_dir.rglob("*"))
        if p.is_file()
        and p.name != "SKILL.md"
        and not any(part in IGNORED_DIRS for part in p.parts)
    ]
    return matched, content, bundled


def read_skill_resource(
    entries: list[SkillEntry], skill_name: str, relative_path: str
) -> str:
    """Safely read a bundled file inside skill_name's directory."""
    target_lower = skill_name.lower()
    matched = next(
        (e for e in entries if e.name.lower() == target_lower), None
    )
    if matched is None:
        raise KeyError(f"Skill not found in vaults: {skill_name}")

    skill_dir = Path(matched.skill_dir).resolve()
    candidate = (skill_dir / relative_path).resolve()
    try:
        candidate.relative_to(skill_dir)
    except ValueError as exc:
        raise ValueError(
            f"Path escapes skill directory: {relative_path}"
        ) from exc
    if not candidate.is_file():
        raise FileNotFoundError(f"Resource not found: {relative_path}")
    return candidate.read_text(encoding="utf-8", errors="replace")


def _format_vault_path(vault: Path, home: Path) -> str:
    resolved = vault.resolve()
    resolved_home = home.resolve()
    try:
        rel = resolved.relative_to(resolved_home)
        return f"~/{rel.as_posix()}"
    except ValueError:
        return resolved.as_posix()


def toggle_skill_activation(
    skills_json: Path,
    vault_dir: Path,
    skill_dir_name: str,
    *,
    activate: bool,
    home: Path,
) -> bool:
    """Add or remove skill_dir_name in include_only for vault_dir in skills.json."""
    if skills_json.exists() and skills_json.read_text(encoding="utf-8").strip():
        data = json.loads(skills_json.read_text(encoding="utf-8"))
    else:
        data = {"entries": []}

    entries = data.setdefault("entries", [])
    vault_str = _format_vault_path(vault_dir, home)
    target_entry = next(
        (
            item
            for item in entries
            if isinstance(item, dict) and item.get("path") == vault_str
        ),
        None,
    )

    if activate:
        if target_entry is None:
            entries.append({"path": vault_str, "include_only": [skill_dir_name]})
        else:
            inc = target_entry.setdefault("include_only", [])
            if skill_dir_name in inc:
                return False
            inc.append(skill_dir_name)
    else:
        if target_entry is None:
            return False
        inc = target_entry.get("include_only")
        if not isinstance(inc, list) or skill_dir_name not in inc:
            return False
        inc.remove(skill_dir_name)
        if not inc:
            entries.remove(target_entry)

    skills_json.parent.mkdir(parents=True, exist_ok=True)
    skills_json.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return True


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Search and load dormant skills on demand."
    )
    parser.add_argument(
        "--vault",
        type=Path,
        action="append",
        default=[],
        help="Additional skill vault directory (repeatable).",
    )
    parser.add_argument(
        "--home",
        type=Path,
        default=Path.home(),
        help="Override home directory.",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass the mtime index cache.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    search_p = sub.add_parser("search", help="Search dormant skills.")
    search_p.add_argument("query", nargs="?", default="", help="Search query.")
    search_p.add_argument("--limit", type=int, default=10, help="Max results.")
    search_p.add_argument("--json", action="store_true", help="Output JSON.")

    load_p = sub.add_parser("load", help="Load a skill's SKILL.md on demand.")
    load_p.add_argument("name", help="Skill name.")

    read_p = sub.add_parser("read-file", help="Read a bundled file in a skill.")
    read_p.add_argument("name", help="Skill name.")
    read_p.add_argument("relative_path", help="Relative path inside skill.")

    add_v = sub.add_parser("add-vault", help="Persist a vault path.")
    add_v.add_argument("vault_dir", type=Path, help="Vault directory.")

    rem_v = sub.add_parser("remove-vault", help="Remove a persisted vault.")
    rem_v.add_argument("vault_dir", type=Path, help="Vault directory.")

    sub.add_parser("list-vaults", help="List configured vaults.")

    gh_p = sub.add_parser(
        "sync-gh", help="Clone or update a GitHub owner/repo into the skill vault."
    )
    gh_p.add_argument("repo", help="GitHub repository slug (owner/repo).")

    sub.add_parser(
        "sync-all", help="Update all GitHub-cloned skill vaults."
    )

    act_p = sub.add_parser("activate", help="Add skill to skills.json include_only.")
    act_p.add_argument("name", help="Skill directory name.")
    act_p.add_argument("--vault-dir", type=Path, required=True, help="Vault path.")

    deact_p = sub.add_parser("deactivate", help="Remove skill from include_only.")
    deact_p.add_argument("name", help="Skill directory name.")
    deact_p.add_argument("--vault-dir", type=Path, required=True, help="Vault path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    repo_root = Path(__file__).resolve().parents[3]
    vaults = load_configured_vaults(repo_root, args.home, args.vault or None)

    if args.command == "list-vaults":
        for v in vaults:
            status = "exists" if v.exists() else "missing"
            print(f"- {v.as_posix()} ({status})")
        return 0

    if args.command == "sync-gh":
        try:
            action, dest = sync_github_repo(args.repo, args.home)
        except (ValueError, subprocess.CalledProcessError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        synced_entries = discover_skills([dest], use_cache=False)
        print(f"{action} {args.repo} -> {dest.as_posix()} ({len(synced_entries)} skill(s))")
        return 0

    if args.command == "sync-all":
        try:
            updated = sync_all_github_repos(args.home)
        except subprocess.CalledProcessError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print(f"Updated {len(updated)} GitHub vault(s).")
        return 0

    if args.command in {"add-vault", "remove-vault"}:
        changed = save_vault_config(
            args.home / VAULTS_JSON_REL,
            args.vault_dir,
            add=(args.command == "add-vault"),
            home=args.home,
        )
        print(f"{args.command}: {'updated' if changed else 'unchanged'}")
        return 0

    entries = discover_skills(vaults, use_cache=not args.no_cache)

    if args.command == "search":
        matches = search_skills(entries, args.query, limit=args.limit)
        if args.json:
            print(json.dumps([asdict(m) for m in matches], indent=2))
        elif not matches:
            print("No matching skills found.")
        else:
            for item in matches:
                print(
                    f"- {item.name} (~{item.tokens_est} tok): "
                    f"{item.description} ({item.skill_dir})"
                )
        return 0

    if args.command == "load":
        try:
            entry, content, bundled = load_skill_content(entries, args.name)
        except KeyError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print(f"# Loaded Skill: {entry.name} (~{entry.tokens_est} tok | {entry.skill_dir})")
        if bundled:
            print("Bundled files: " + ", ".join(bundled))
        print("\n" + content)
        return 0

    if args.command == "read-file":
        try:
            print(read_skill_resource(entries, args.name, args.relative_path))
        except (KeyError, ValueError, FileNotFoundError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        return 0

    skills_json = args.home / SKILLS_JSON_REL
    is_activate = args.command == "activate"
    changed = toggle_skill_activation(
        skills_json,
        args.vault_dir,
        args.name,
        activate=is_activate,
        home=args.home,
    )
    action_word = "activated" if is_activate else "deactivated"
    print(f"{args.name}: {action_word if changed else 'unchanged'} in {skills_json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
