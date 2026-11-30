from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

IGNORED_DIRS: set[str] = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    "target",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
}

DEFAULT_EXTENSIONS: set[str] = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".go",
    ".java",
    ".kt",
    ".rs",
    ".cpp",
    ".cc",
    ".c",
    ".h",
    ".hpp",
    ".dart",
    ".rb",
    ".cs",
}


@dataclass
class FileMetrics:
    path: str
    line_count: int
    definition_count: int
    severity: str  # "critical" (>= 1000 lines), "warning" (>= min_lines), or "ok"
    authors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "line_count": self.line_count,
            "definition_count": self.definition_count,
            "severity": self.severity,
            "authors": self.authors,
        }


@dataclass
class AuditSummary:
    target_dir: str
    total_files_scanned: int
    total_lines: int
    flagged_files: list[FileMetrics]
    all_files: list[FileMetrics]

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_dir": self.target_dir,
            "total_files_scanned": self.total_files_scanned,
            "total_lines": self.total_lines,
            "flagged_files": [f.to_dict() for f in self.flagged_files],
            "all_files": [f.to_dict() for f in self.all_files],
        }


def count_definitions(content: str, extension: str) -> int:
    """Approximate definition count (functions, classes, methods) based on language syntax."""
    ext = extension.lower()
    lines = content.splitlines()
    count = 0
    if ext == ".py":
        pattern = re.compile(r"^\s*(?:async\s+)?def\s+|^\s*class\s+")
        for line in lines:
            if pattern.match(line):
                count += 1
    elif ext in {".ts", ".tsx", ".js", ".jsx", ".java", ".kt", ".cs", ".cpp", ".cc", ".c", ".h", ".hpp", ".rs"}:
        pattern = re.compile(r"\b(?:class|function|interface|struct|enum|fn)\s+[a-zA-Z0-9_]+|\b(?:public|private|protected|static|\s)*\s+[a-zA-Z0-9_<>]+\s+[a-zA-Z0-9_]+\s*\(")
        for line in lines:
            if "{" in line and pattern.search(line):
                count += 1
            elif pattern.match(line.strip()):
                count += 1
    elif ext == ".go":
        pattern = re.compile(r"^func\s+|^\s*type\s+[a-zA-Z0-9_]+\s+struct")
        for line in lines:
            if pattern.match(line):
                count += 1
    elif ext == ".dart":
        pattern = re.compile(r"^\s*(?:class|mixin|extension|enum|\w+\s+\w+)\s+[a-zA-Z0-9_]+\s*[\(\{]")
        for line in lines:
            if pattern.search(line):
                count += 1
    else:
        for line in lines:
            if "def " in line or "class " in line or "func " in line:
                count += 1
    return max(count, 1)


def get_file_authors(file_path: Path, repo_root: Path | None = None) -> list[str]:
    """Retrieve git authors for a file using git log."""
    try:
        cmd = ["git", "log", "--format=%an", "--", str(file_path.resolve())]
        res = subprocess.run(
            cmd,
            cwd=str(repo_root) if repo_root else str(file_path.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=3,
        )
        if res.returncode == 0 and res.stdout.strip():
            authors = [a.strip() for a in res.stdout.splitlines() if a.strip()]
            seen: set[str] = set()
            unique = []
            for a in authors:
                if a not in seen:
                    seen.add(a)
                    unique.append(a)
            return unique
    except (OSError, subprocess.SubprocessError, AttributeError):
        pass
    return []


def analyze_file(file_path: Path, min_lines: int, repo_root: Path | None = None) -> FileMetrics | None:
    try:
        content = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, AttributeError):
        return None

    lines = content.splitlines()
    line_count = len(lines)
    def_count = count_definitions(content, file_path.suffix)

    severity = "ok"
    if line_count >= 1000:
        severity = "critical"
    elif line_count >= min_lines:
        severity = "warning"

    authors = get_file_authors(file_path, repo_root)

    rel_path = file_path.as_posix()
    if repo_root:
        try:
            rel_path = file_path.relative_to(repo_root).as_posix()
        except ValueError:
            pass

    return FileMetrics(
        path=rel_path,
        line_count=line_count,
        definition_count=def_count,
        severity=severity,
        authors=authors,
    )


def audit_directory(
    target_path: Path,
    min_lines: int = 500,
    extensions: set[str] | None = None,
    author_filter: str | None = None,
) -> AuditSummary:
    if extensions is None:
        extensions = DEFAULT_EXTENSIONS

    target = target_path.resolve()
    repo_root = target if target.is_dir() else target.parent

    curr = repo_root
    while curr != curr.parent:
        if (curr / ".git").is_dir():
            repo_root = curr
            break
        curr = curr.parent

    files_to_scan: list[Path] = []
    if target.is_file():
        if target.suffix.lower() in extensions:
            files_to_scan.append(target)
    else:
        for dirpath, dirnames, filenames in os.walk(target):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
            for fname in sorted(filenames):
                fpath = Path(dirpath) / fname
                if fpath.suffix.lower() in extensions:
                    files_to_scan.append(fpath)

    all_metrics: list[FileMetrics] = []
    total_lines = 0

    for fpath in files_to_scan:
        metrics = analyze_file(fpath, min_lines=min_lines, repo_root=repo_root)
        if metrics is not None:
            total_lines += metrics.line_count
            if author_filter:
                pattern = re.compile(author_filter, re.IGNORECASE)
                if not any(pattern.search(a) for a in metrics.authors):
                    continue
            all_metrics.append(metrics)

    all_metrics.sort(key=lambda m: m.line_count, reverse=True)
    flagged = [m for m in all_metrics if m.severity in {"warning", "critical"}]

    return AuditSummary(
        target_dir=str(target_path),
        total_files_scanned=len(all_metrics),
        total_lines=total_lines,
        flagged_files=flagged,
        all_files=all_metrics,
    )


def format_markdown_report(summary: AuditSummary, top_n: int = 20) -> str:
    lines = [
        "# Tech Debt Audit Report",
        "",
        f"- **Target Directory**: `{summary.target_dir}`",
        f"- **Total Files Scanned**: `{summary.total_files_scanned}`",
        f"- **Total Lines of Code**: `{summary.total_lines}`",
        f"- **Flagged Files (God Objects / Complexity Hotspots)**: `{len(summary.flagged_files)}`",
        "",
        "## Flagged Hotspots",
        "",
    ]

    if not summary.flagged_files:
        lines.append("_No files exceeded the line count threshold._")
    else:
        lines.append("| Severity | File Path | Lines | Approx Definitions | Primary Authors |")
        lines.append("| :--- | :--- | --: | --: | :--- |")
        for m in summary.flagged_files[:top_n]:
            authors_str = ", ".join(m.authors[:3]) if m.authors else "Unknown"
            sev_badge = "🔴 CRITICAL" if m.severity == "critical" else "🟡 WARNING"
            lines.append(f"| {sev_badge} | `{m.path}` | {m.line_count} | {m.definition_count} | {authors_str} |")

    lines.extend([
        "",
        "## Top Largest Files",
        "",
        "| File Path | Lines | Definitions | Severity |",
        "| :--- | --: | --: | :--- |",
    ])
    for m in summary.all_files[:top_n]:
        lines.append(f"| `{m.path}` | {m.line_count} | {m.definition_count} | {m.severity} |")

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Cross-Platform Tech Debt & God Object Scanner")
    parser.add_argument("--target", type=str, default=".", help="Target directory or file to audit")
    parser.add_argument("--min-lines", type=int, default=500, help="Minimum line count threshold for warnings")
    parser.add_argument("--extensions", type=str, default=",".join(sorted(DEFAULT_EXTENSIONS)), help="Comma-separated file extensions")
    parser.add_argument("--author", type=str, help="Filter by git author pattern")
    parser.add_argument("--top", type=int, default=20, help="Top N files to display")
    parser.add_argument("--json", action="store_true", help="Output report in JSON format")
    parser.add_argument("--output", type=str, help="Write report to file")

    args = parser.parse_args()

    exts = {e.strip() for e in args.extensions.split(",") if e.strip()}
    target_path = Path(args.target)

    summary = audit_directory(
        target_path=target_path,
        min_lines=args.min_lines,
        extensions=exts,
        author_filter=args.author,
    )

    if args.json:
        report_content = json.dumps(summary.to_dict(), indent=2)
    else:
        report_content = format_markdown_report(summary, top_n=args.top)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report_content, encoding="utf-8")
        print(f"Tech debt audit report written to {out_path}")
    else:
        print(report_content)
    return 0


if __name__ == "__main__":
    sys.exit(main())
