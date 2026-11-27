#!/usr/bin/env python3
"""Cross-platform on-demand skill loader for Antigravity / Jetski.

Indexes dormant SKILL.md files from cold-storage vaults, searches them by
keyword, loads their instructions on demand without bloating active
customizations, and optionally toggles include_only entries in
~/.gemini/config/skills.json. Uses Python 3.10+ stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

IGNORED_DIRS: frozenset[str] = frozenset(
    {".git", "__pycache__", "node_modules", ".venv", "venv"}
)
SKILLS_JSON_REL = Path(".gemini") / "config" / "skills.json"
DEFAULT_VAULT_REL = Path(".gemini") / "skill-vault"
FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", re.DOTALL)


@dataclass(frozen=True)
class SkillEntry:
    """Metadata for a discovered dormant skill."""

    name: str
    description: str
    skill_dir: str
    skill_md: str
    vault: str


def parse_frontmatter(text: str) -> dict[str, str]:
    """Parse simple YAML frontmatter (name, description) without PyYAML."""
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


def discover_skills(vaults: list[Path]) -> list[SkillEntry]:
    """Discover all SKILL.md files across the given vault directories."""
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
            name = meta.get("name") or skill_dir.name
            desc = meta.get("description", "")
            entries.append(
                SkillEntry(
                    name=name,
                    description=desc,
                    skill_dir=skill_dir.as_posix(),
                    skill_md=skill_md.as_posix(),
                    vault=resolved_vault.as_posix(),
                )
            )
    return entries


def search_skills(
    entries: list[SkillEntry], query: str
) -> list[SkillEntry]:
    """Return entries matching all query tokens in name or description."""
    tokens = [tok.lower() for tok in re.split(r"\s+", query.strip()) if tok]
    if not tokens:
        return list(entries)

    scored: list[tuple[int, SkillEntry]] = []
    for entry in entries:
        name_l = entry.name.lower()
        desc_l = entry.description.lower()
        haystack = f"{name_l} {desc_l}"
        if all(tok in haystack for tok in tokens):
            score = sum(3 if tok in name_l else 1 for tok in tokens)
            scored.append((score, entry))
    scored.sort(key=lambda pair: (-pair[0], pair[1].name.lower()))
    return [pair[1] for pair in scored]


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
            entries.append(
                {"path": vault_str, "include_only": [skill_dir_name]}
            )
            changed = True
        else:
            inc = target_entry.setdefault("include_only", [])
            if skill_dir_name in inc:
                return False
            inc.append(skill_dir_name)
            changed = True
    else:
        if target_entry is None:
            return False
        inc = target_entry.get("include_only")
        if not isinstance(inc, list) or skill_dir_name not in inc:
            return False
        inc.remove(skill_dir_name)
        if not inc:
            entries.remove(target_entry)
        changed = True

    skills_json.parent.mkdir(parents=True, exist_ok=True)
    skills_json.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return changed


def default_vaults(repo_root: Path, home: Path) -> list[Path]:
    """Return default cold-storage vault directories."""
    return [repo_root / "catalog", home / DEFAULT_VAULT_REL]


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
    sub = parser.add_subparsers(dest="command", required=True)

    search_p = sub.add_parser("search", help="Search dormant skills.")
    search_p.add_argument("query", nargs="?", default="", help="Search query.")
    search_p.add_argument("--json", action="store_true", help="Output JSON.")

    load_p = sub.add_parser("load", help="Load a skill's SKILL.md on demand.")
    load_p.add_argument("name", help="Skill name.")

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
    vaults = args.vault or default_vaults(repo_root, args.home)

    if args.command == "search":
        matches = search_skills(discover_skills(vaults), args.query)
        if args.json:
            print(json.dumps([asdict(m) for m in matches], indent=2))
        elif not matches:
            print("No matching skills found.")
        else:
            for item in matches:
                print(f"- {item.name}: {item.description} ({item.skill_dir})")
        return 0

    if args.command == "load":
        try:
            entry, content, bundled = load_skill_content(
                discover_skills(vaults), args.name
            )
        except KeyError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print(f"# Loaded Skill: {entry.name} ({entry.skill_dir})")
        if bundled:
            print("Bundled files: " + ", ".join(bundled))
        print("\n" + content)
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
    state = action_word if changed else "unchanged"
    print(f"{args.name}: {state} in {skills_json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
