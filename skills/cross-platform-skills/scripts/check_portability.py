#!/usr/bin/env python3
"""Cross-platform portability auditor for Antigravity/Jetski skills & scripts.

Uses Python 3.10+ stdlib (including AST inspection) to detect Windows/Linux
portability issues in Python scripts, shell files, and SKILL.md instructions.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

Severity = Literal["WARN", "INFO"]

IGNORED_DIRS: frozenset[str] = frozenset(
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

TEXT_IO_METHODS: frozenset[str] = frozenset({"read_text", "write_text"})
UNIX_CMD_PATTERN = re.compile(
    r"(?:^|\|\s*|\s)(?:jq|sed|awk|grep|cat\s+<<|source\s+/tmp/|export\s+[A-Z_]+=)",
    re.MULTILINE,
)
HARDCODED_PATH_PATTERN = re.compile(
    r"(?:(?<![A-Za-z0-9_])/tmp/[A-Za-z0-9_.-]*|[A-Za-z]:\\\\)"
)


@dataclass(frozen=True)
class PortabilityIssue:
    """A single cross-platform portability finding."""

    rule_id: str
    severity: Severity
    file: str
    line: int
    message: str


def _is_ignored(path: Path) -> bool:
    return any(part in IGNORED_DIRS for part in path.parts)


def _has_keyword(node: ast.Call, name: str) -> bool:
    return any(kw.arg == name for kw in node.keywords)


def _is_binary_open_mode(node: ast.Call) -> bool:
    """Return True if open() mode argument contains 'b'."""
    mode_node: ast.expr | None = None
    if len(node.args) >= 2:
        mode_node = node.args[1]
    else:
        for kw in node.keywords:
            if kw.arg == "mode":
                mode_node = kw.value
                break
    if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
        return "b" in mode_node.value
    return False


class _PythonPortabilityVisitor(ast.NodeVisitor):
    """AST visitor checking Python files for cross-platform pitfalls."""

    def __init__(self, rel_path: str) -> None:
        self.rel_path = rel_path
        self.issues: list[PortabilityIssue] = []
        self._in_try = False

    def visit_Try(self, node: ast.Try) -> None:  # noqa: N802
        prev = self._in_try
        self._in_try = True
        self.generic_visit(node)
        self._in_try = prev

    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
        func = node.func
        if isinstance(func, ast.Name) and func.id == "open":
            if not _is_binary_open_mode(node) and not _has_keyword(
                node, "encoding"
            ):
                self.issues.append(
                    PortabilityIssue(
                        rule_id="py-missing-encoding",
                        severity="WARN",
                        file=self.rel_path,
                        line=node.lineno,
                        message="open() in text mode without encoding='utf-8' fails on Windows cp1252.",
                    )
                )
        elif isinstance(func, ast.Attribute):
            if func.attr in TEXT_IO_METHODS and not _has_keyword(
                node, "encoding"
            ):
                self.issues.append(
                    PortabilityIssue(
                        rule_id="py-missing-encoding",
                        severity="WARN",
                        file=self.rel_path,
                        line=node.lineno,
                        message=f".{func.attr}() without encoding='utf-8' fails on Windows cp1252.",
                    )
                )
            elif (
                func.attr == "symlink"
                and isinstance(func.value, ast.Name)
                and func.value.id == "os"
                and not self._in_try
            ):
                self.issues.append(
                    PortabilityIssue(
                        rule_id="py-unguarded-symlink",
                        severity="WARN",
                        file=self.rel_path,
                        line=node.lineno,
                        message="os.symlink() without try/except OSError fails on unprivileged Windows.",
                    )
                )
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:  # noqa: N802
        if isinstance(node.value, str) and HARDCODED_PATH_PATTERN.search(
            node.value
        ):
            self.issues.append(
                PortabilityIssue(
                    rule_id="py-hardcoded-os-path",
                    severity="WARN",
                    file=self.rel_path,
                    line=node.lineno,
                    message="Hardcoded /tmp/ or drive-letter path; use tempfile.gettempdir() or Path.home().",
                )
            )
        self.generic_visit(node)


def audit_python_source(source_text: str, rel_path: str) -> list[PortabilityIssue]:
    """Parse Python source and return portability issues."""
    try:
        tree = ast.parse(source_text, filename=rel_path)
    except SyntaxError as exc:
        return [
            PortabilityIssue(
                rule_id="py-syntax-error",
                severity="WARN",
                file=rel_path,
                line=exc.lineno or 1,
                message=f"Could not parse Python file: {exc.msg}",
            )
        ]
    visitor = _PythonPortabilityVisitor(rel_path)
    visitor.visit(tree)
    return visitor.issues


def audit_markdown_source(source_text: str, rel_path: str) -> list[PortabilityIssue]:
    """Check Markdown code blocks for Unix-only CLI assumptions."""
    issues: list[PortabilityIssue] = []
    in_fence = False
    for line_no, line in enumerate(source_text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence and UNIX_CMD_PATTERN.search(line):
            issues.append(
                PortabilityIssue(
                    rule_id="md-unix-cli",
                    severity="INFO",
                    file=rel_path,
                    line=line_no,
                    message="Code block uses Unix-only CLI syntax (jq/sed/awk/grep/source); prefer Python stdlib.",
                )
            )
    return issues


def audit_path(target: Path) -> list[PortabilityIssue]:
    """Audit a file or directory tree for cross-platform portability."""
    if not target.exists():
        raise FileNotFoundError(f"Target path does not exist: {target}")

    files = (
        [target]
        if target.is_file()
        else sorted(
            p for p in target.rglob("*") if p.is_file() and not _is_ignored(p)
        )
    )
    base = target if target.is_dir() else target.parent
    issues: list[PortabilityIssue] = []
    py_stems = {p.with_suffix("").as_posix() for p in files if p.suffix == ".py"}

    for file_path in files:
        rel = file_path.relative_to(base).as_posix()
        suffix = file_path.suffix.lower()
        if suffix == ".py":
            text = file_path.read_text(encoding="utf-8", errors="replace")
            issues.extend(audit_python_source(text, rel))
        elif suffix == ".md":
            text = file_path.read_text(encoding="utf-8", errors="replace")
            issues.extend(audit_markdown_source(text, rel))
        elif suffix in {".sh", ".ps1"}:
            stem = file_path.with_suffix("").as_posix()
            if stem not in py_stems:
                issues.append(
                    PortabilityIssue(
                        rule_id="shell-without-python",
                        severity="WARN",
                        file=rel,
                        line=1,
                        message=f"OS-specific {suffix} script without a cross-platform .py counterpart.",
                    )
                )
    return issues


def format_issues(issues: list[PortabilityIssue]) -> str:
    """Format portability issues for terminal display."""
    if not issues:
        return "PORTABLE: 0 issues."
    lines = [
        f"[{item.severity}] {item.rule_id} | {item.file}:{item.line} | {item.message}"
        for item in issues
    ]
    lines.append(f"Total: {len(issues)} issue(s)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for portability auditing."""
    parser = argparse.ArgumentParser(
        description="Audit skills and scripts for Windows/Linux portability."
    )
    parser.add_argument("target", type=Path, help="File or directory to audit.")
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    args = parser.parse_args(argv)

    try:
        issues = audit_path(args.target)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps([asdict(i) for i in issues], indent=2))
    else:
        print(format_issues(issues))
    return 1 if any(i.severity == "WARN" for i in issues) else 0


if __name__ == "__main__":
    sys.exit(main())
