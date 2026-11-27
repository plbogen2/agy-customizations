#!/usr/bin/env python3
"""Cross-platform sensitivity scanner and exporter for agy-customizations.

Scans candidate skills, plugins, rules, and scripts for Google corp-sensitive
references, credentials/secrets, and cross-platform portability issues before
exporting them into the shared repository. Uses Python 3.10+ stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

Severity = Literal["HIGH", "MEDIUM", "LOW"]
ExportKind = Literal["skill", "plugin", "rule", "script"]

MAX_SNIPPET_LEN = 120
IGNORED_DIR_NAMES: frozenset[str] = frozenset(
    {
        "__pycache__",
        ".git",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".venv",
        "venv",
        "node_modules",
    }
)
IGNORED_FILE_NAMES: frozenset[str] = frozenset({".DS_Store", "Thumbs.db"})
IGNORED_SUFFIXES: frozenset[str] = frozenset({".pyc", ".pyo", ".pyd"})
BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".woff",
        ".woff2",
        ".ttf",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
    }
)
KIND_DEST_SUBDIRS: dict[ExportKind, str] = {
    "skill": "skills",
    "plugin": "plugins",
    "rule": "rules",
    "script": "scripts",
}


@dataclass(frozen=True)
class SensitivityRule:
    """A single regex-based sensitivity or portability check."""

    rule_id: str
    severity: Severity
    message: str
    pattern: re.Pattern[str]
    redact_match: bool = False


@dataclass(frozen=True)
class Finding:
    """A single finding discovered while scanning a file."""

    rule_id: str
    severity: Severity
    file: str
    line: int
    message: str
    snippet: str


RULE_SPECS: tuple[SensitivityRule, ...] = (
    # --- HIGH: Credentials & Secrets ---
    SensitivityRule(
        rule_id="secret-private-key",
        severity="HIGH",
        message="Private key block detected.",
        pattern=re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
        redact_match=True,
    ),
    SensitivityRule(
        rule_id="secret-google-api-key",
        severity="HIGH",
        message="Google API key pattern detected.",
        pattern=re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
        redact_match=True,
    ),
    SensitivityRule(
        rule_id="secret-github-token",
        severity="HIGH",
        message="GitHub personal/OAuth token pattern detected.",
        pattern=re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
        redact_match=True,
    ),
    SensitivityRule(
        rule_id="secret-generic-assignment",
        severity="HIGH",
        message="Hardcoded credential/token assignment detected.",
        pattern=re.compile(
            r"""(?i)\b(?:api_key|secret_key|access_token|auth_token|password)\b\s*[:=]\s*["'][A-Za-z0-9_\-./+=]{12,}["']"""
        ),
        redact_match=True,
    ),
    # --- HIGH: Unmistakably Google Corp ---
    SensitivityRule(
        rule_id="corp-domain",
        severity="HIGH",
        message="Internal Google corp/prod domain detected.",
        pattern=re.compile(
            r"(?i)\b[a-z0-9.-]+\.(?:corp|prod|internal)\.google\.com\b"
        ),
    ),
    SensitivityRule(
        rule_id="corp-email",
        severity="HIGH",
        message="Google corp email address detected.",
        pattern=re.compile(
            r"(?i)\b[a-z0-9._%+-]+@(?:prod\.)?google\.com\b"
        ),
    ),
    SensitivityRule(
        rule_id="corp-filesystem-path",
        severity="HIGH",
        message="Google corp filesystem path detected.",
        pattern=re.compile(
            r"(?:/google/(?:src|data|bin|corp)/|/export/hda3/)"
        ),
    ),
    SensitivityRule(
        rule_id="corp-internal-tooling",
        severity="HIGH",
        message="Google corp internal tooling/repo term detected.",
        pattern=re.compile(
            r"(?i)\b(?:google3|blaze-bin|citc|gcert|prodaccess|critique)\b"
        ),
    ),
    # --- MEDIUM: Review Required ---
    SensitivityRule(
        rule_id="corp-shortlink",
        severity="MEDIUM",
        message="Possible corp shortlink (go/, goto/, b/, cl/). Verify context.",
        pattern=re.compile(
            r"(?<![A-Za-z0-9_.-])(?:goto/[A-Za-z0-9_-]+|go/[A-Za-z0-9_-]{2,}|(?:b|cl)/\d{5,})\b"
        ),
    ),
    SensitivityRule(
        rule_id="corp-infra-term",
        severity="MEDIUM",
        message="Possible Google-internal infra term. Verify not corp-specific.",
        pattern=re.compile(
            r"(?i)\b(?:piper|blaze|borg|borgcfg|chubby|stubby|ganpati|monarch|moma|guts|plx|dremel)\b"
        ),
    ),
    # --- LOW: Cross-Platform Portability ---
    SensitivityRule(
        rule_id="portability-tmp-path",
        severity="LOW",
        message="Hardcoded /tmp/ path may fail on Windows; prefer tempfile.gettempdir().",
        pattern=re.compile(r"(?<![A-Za-z0-9_])/tmp/[A-Za-z0-9_.-]*"),
    ),
    SensitivityRule(
        rule_id="portability-bash-shebang",
        severity="LOW",
        message="Bash shebang detected; consider Python stdlib for Windows compatibility.",
        pattern=re.compile(r"^#!\s*/(?:usr/)?bin/(?:env\s+)?bash\b"),
    ),
)


def is_ignored_path(path: Path) -> bool:
    """Return True if path is a cache, VCS, or OS junk file/directory."""
    if any(part in IGNORED_DIR_NAMES for part in path.parts):
        return True
    if path.name in IGNORED_FILE_NAMES:
        return True
    if path.suffix.lower() in IGNORED_SUFFIXES:
        return True
    return False


def is_binary_file(path: Path) -> bool:
    """Return True if path is a known binary extension or contains NUL bytes."""
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        chunk = path.read_bytes()[:1024]
    except OSError:
        return True
    return b"\x00" in chunk


def _build_snippet(line: str, rule: SensitivityRule, match: re.Match[str]) -> str:
    """Build a truncated, optionally redacted line snippet."""
    text = line.strip()
    if rule.redact_match:
        text = text.replace(match.group(0), "<REDACTED>")
    if len(text) > MAX_SNIPPET_LEN:
        return text[: MAX_SNIPPET_LEN - 3] + "..."
    return text


def scan_text(
    text: str,
    display_path: str,
    *,
    rules: tuple[SensitivityRule, ...] = RULE_SPECS,
    allowed_rules: frozenset[str] = frozenset(),
) -> list[Finding]:
    """Scan text content line-by-line against sensitivity and portability rules."""
    findings: list[Finding] = []
    normalized_lines = text.replace("\\", "/")
    for line_no, (raw_line, norm_line) in enumerate(
        zip(text.splitlines(), normalized_lines.splitlines()), start=1
    ):
        for rule in rules:
            if rule.rule_id in allowed_rules:
                continue
            target = norm_line if rule.rule_id == "corp-filesystem-path" else raw_line
            match = rule.pattern.search(target)
            if match:
                findings.append(
                    Finding(
                        rule_id=rule.rule_id,
                        severity=rule.severity,
                        file=display_path,
                        line=line_no,
                        message=rule.message,
                        snippet=_build_snippet(raw_line, rule, match),
                    )
                )
    return findings


def iter_scannable_files(source: Path) -> list[Path]:
    """Collect all non-ignored files under source (file or directory)."""
    if not source.exists():
        raise FileNotFoundError(f"Source path does not exist: {source}")
    if source.is_file():
        return [] if is_ignored_path(source) else [source]

    files: list[Path] = []
    for item in sorted(source.rglob("*")):
        if item.is_file() and not is_ignored_path(item):
            files.append(item)
    return files


def scan_path(
    source: Path,
    *,
    allowed_rules: frozenset[str] = frozenset(),
) -> list[Finding]:
    """Scan a file or directory tree and return all findings."""
    findings: list[Finding] = []
    base = source if source.is_dir() else source.parent
    for file_path in iter_scannable_files(source):
        if is_binary_file(file_path):
            continue
        rel_str = file_path.relative_to(base).as_posix()
        content = file_path.read_text(encoding="utf-8", errors="replace")
        findings.extend(
            scan_text(content, rel_str, allowed_rules=allowed_rules)
        )
    return findings


def has_blocking_findings(findings: list[Finding]) -> bool:
    """Return True if any finding has HIGH severity."""
    return any(f.severity == "HIGH" for f in findings)


def export_customization(
    source: Path,
    dest_repo: Path,
    kind: ExportKind,
    *,
    name: str | None = None,
    force: bool = False,
    dry_run: bool = False,
    allowed_rules: frozenset[str] = frozenset(),
) -> tuple[Path, list[Finding], list[Path]]:
    """Scan source and copy clean files into dest_repo/<kind_dir>/<name>.

    Raises ValueError on HIGH findings or existing destination without force.
    Returns (destination_path, findings, copied_files).
    """
    findings = scan_path(source, allowed_rules=allowed_rules)
    if has_blocking_findings(findings):
        raise ValueError(
            "Export blocked: HIGH severity corp/secret findings detected."
        )

    target_name = name or source.name
    dest_base = dest_repo / KIND_DEST_SUBDIRS[kind]
    dest_path = dest_base / target_name

    if dest_path.exists() and not force:
        raise FileExistsError(
            f"Destination already exists (use --force to overwrite): {dest_path}"
        )

    source_files = iter_scannable_files(source)
    copied: list[Path] = []
    if source.is_file():
        target_files = [dest_path]
        if not dry_run:
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest_path)
        copied.extend(target_files)
        return dest_path, findings, copied

    if not dry_run:
        if dest_path.exists() and force:
            shutil.rmtree(dest_path)
        dest_path.mkdir(parents=True, exist_ok=True)

    for src_file in source_files:
        rel = src_file.relative_to(source)
        out_file = dest_path / rel
        if not dry_run:
            out_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, out_file)
        copied.append(out_file)

    return dest_path, findings, copied


def format_report(findings: list[Finding]) -> str:
    """Format findings as a concise human-readable report."""
    if not findings:
        return "CLEAN: 0 findings."
    counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
    lines: list[str] = []
    for item in findings:
        counts[item.severity] += 1
        lines.append(
            f"[{item.severity}] {item.rule_id} | {item.file}:{item.line} | "
            f"{item.message} -> {item.snippet}"
        )
    summary = (
        f"Summary: {counts['HIGH']} HIGH, {counts['MEDIUM']} MEDIUM, "
        f"{counts['LOW']} LOW"
    )
    lines.append(summary)
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scan and export non-sensitive customizations."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    scan_p = sub.add_parser("scan", help="Scan a path for sensitivity/portability.")
    scan_p.add_argument("source", type=Path, help="File or directory to scan.")
    scan_p.add_argument("--json", action="store_true", help="Output JSON.")
    scan_p.add_argument(
        "--allow-rule",
        action="append",
        default=[],
        help="Rule ID to ignore (repeatable).",
    )

    exp_p = sub.add_parser("export", help="Scan and export to agy-customizations.")
    exp_p.add_argument("source", type=Path, help="Source file or directory.")
    exp_p.add_argument("dest_repo", type=Path, help="Destination repo root.")
    exp_p.add_argument(
        "--kind",
        choices=("skill", "plugin", "rule", "script"),
        required=True,
        help="Customization type.",
    )
    exp_p.add_argument("--name", default=None, help="Override target name.")
    exp_p.add_argument("--force", action="store_true", help="Overwrite target.")
    exp_p.add_argument("--dry-run", action="store_true", help="Preview export.")
    exp_p.add_argument(
        "--allow-rule",
        action="append",
        default=[],
        help="Rule ID to ignore (repeatable).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    allowed = frozenset(args.allow_rule)

    if args.command == "scan":
        findings = scan_path(args.source, allowed_rules=allowed)
        if args.json:
            print(json.dumps([asdict(f) for f in findings], indent=2))
        else:
            print(format_report(findings))
        return 2 if has_blocking_findings(findings) else 0

    try:
        dest_path, findings, copied = export_customization(
            args.source,
            args.dest_repo,
            args.kind,
            name=args.name,
            force=args.force,
            dry_run=args.dry_run,
            allowed_rules=allowed,
        )
    except (ValueError, FileExistsError, FileNotFoundError) as exc:
        if isinstance(exc, ValueError):
            findings = scan_path(args.source, allowed_rules=allowed)
            print(format_report(findings), file=sys.stderr)
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if findings:
        print(format_report(findings))
    prefix = "[DRY RUN] " if args.dry_run else ""
    print(f"{prefix}Exported {len(copied)} file(s) to {dest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
