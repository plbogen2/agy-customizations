#!/usr/bin/env python3
"""Report Toolkit: Shared Python 3.10+ stdlib toolkit for daily and weekly reports.

Provides config management, source discovery, harvesting (git commits, gh PRs/issues,
local notes, daily reports), prose quality checking (anti-slop, heading density,
paragraph length, non-prose share), and CLI entrypoints.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_CONFIG_PATH = Path.home() / ".gemini" / "report_sources.json"
DEFAULT_SNAPSHOT_DIR = Path.home() / ".gemini" / "report_snapshots"

SLOP_TERMS = [
    "pivotal",
    "testament to",
    "delve",
    "holistic",
    "leverage",
    "seamlessly",
    "robust",
    "landscape",
    "unlock",
    "spearhead",
    "synergy",
    "paradigm",
    "game-changer",
    "cutting-edge",
    "best-in-class",
    "mission-critical",
    "revolutionize",
    "empower",
    "supercharge",
    "deep dive",
]

@dataclass
class ReportConfig:
    repos: List[str] = field(default_factory=list)
    notes_dirs: List[str] = field(default_factory=list)
    daily_reports_dir: str = str(Path.home() / "notes" / "daily_reports")
    weekly_reports_dir: str = str(Path.home() / "notes" / "weekly_reports")
    snapshot_dir: str = str(DEFAULT_SNAPSHOT_DIR)
    exclude_patterns: List[str] = field(default_factory=lambda: ["node_modules", ".git", "__pycache__", ".venv", "venv"])
    github_repos: List[str] = field(default_factory=list)
    onboarding_status: str = "configured"

    @classmethod
    def load(cls, path: Path | str = DEFAULT_CONFIG_PATH) -> ReportConfig:
        p = Path(path)
        if not p.exists():
            return cls()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        except (OSError, json.JSONDecodeError, ValueError, TypeError):
            return cls()

    def save(self, path: Path | str = DEFAULT_CONFIG_PATH) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.__dict__, indent=2), encoding="utf-8")


def discover_sources(search_root: Path | str = Path.home(), init_config: bool = False, config_path: Path | str = DEFAULT_CONFIG_PATH) -> Dict[str, Any]:
    root = Path(search_root)
    discovered_repos: List[str] = []
    discovered_notes: List[str] = []
    gh_available = shutil.which("gh") is not None

    if root.exists():
        try:
            for p in root.glob("*"):
                if p.is_dir() and not p.name.startswith("."):
                    if (p / ".git").exists():
                        discovered_repos.append(str(p.resolve()))
                    for sub in p.glob("*"):
                        if sub.is_dir() and not sub.name.startswith("."):
                            if (sub / ".git").exists():
                                discovered_repos.append(str(sub.resolve()))
                    if p.name.lower() in ["notes", "docs", "journal", "diary"]:
                        discovered_notes.append(str(p.resolve()))
        except (OSError, PermissionError):
            pass

    if not discovered_notes:
        default_notes = root / "notes"
        if default_notes.exists():
            discovered_notes.append(str(default_notes.resolve()))

    gh_repos = []
    if gh_available:
        try:
            res = subprocess.run(
                ["gh", "repo", "list", "--limit", "20", "--json", "nameWithOwner"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0:
                items = json.loads(res.stdout)
                gh_repos = [item.get("nameWithOwner") for item in items if item.get("nameWithOwner")]
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            pass

    result = {
        "repos": discovered_repos,
        "notes_dirs": discovered_notes,
        "github_repos": gh_repos,
        "gh_available": gh_available,
    }

    if init_config:
        try:
            cfg = ReportConfig.load(config_path)
            if not cfg.repos:
                cfg.repos = discovered_repos
            if not cfg.notes_dirs:
                cfg.notes_dirs = discovered_notes
            if not cfg.github_repos:
                cfg.github_repos = gh_repos
            cfg.save(config_path)
        except (OSError, ValueError, TypeError):
            pass

    return result


def harvest_data(
    mode: str,
    target_date: str,
    config: ReportConfig,
    snapshot_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    if mode not in ["daily", "weekly"]:
        raise ValueError("Mode must be 'daily' or 'weekly'")

    d = datetime.date.fromisoformat(target_date)
    days_back = 1 if mode == "daily" else 7
    start_date = d - datetime.timedelta(days=days_back)
    start_iso = start_date.isoformat()
    end_iso = d.isoformat()

    commits = []
    for repo in config.repos:
        repo_path = Path(repo)
        if not (repo_path / ".git").exists():
            continue
        try:
            cmd = [
                "git",
                "-C",
                str(repo_path),
                "log",
                f"--since={start_iso}",
                f"--until={end_iso}",
                "--pretty=format:%h|%an|%ad|%s",
                "--date=iso",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if res.returncode == 0 and res.stdout.strip():
                for line in res.stdout.strip().splitlines():
                    parts = line.split("|", 3)
                    if len(parts) == 4:
                        commits.append({
                            "repo": repo_path.name,
                            "repo_path": str(repo_path),
                            "hash": parts[0],
                            "author": parts[1],
                            "date": parts[2],
                            "message": parts[3],
                        })
        except (OSError, subprocess.SubprocessError):
            pass

    gh_items = []
    if shutil.which("gh") and config.github_repos:
        for gh_repo in config.github_repos:
            try:
                cmd = [
                    "gh",
                    "search",
                    "prs",
                    f"--repo={gh_repo}",
                    f"--updated>={start_iso}",
                    "--json",
                    "number,title,state,updatedAt,url,author",
                ]
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
                if res.returncode == 0 and res.stdout.strip():
                    items = json.loads(res.stdout)
                    for item in items:
                        gh_items.append({
                            "repo": gh_repo,
                            "type": "pull_request",
                            "number": item.get("number"),
                            "title": item.get("title"),
                            "state": item.get("state"),
                            "updated_at": item.get("updatedAt"),
                            "url": item.get("url"),
                        })
            except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
                pass

    notes = []
    for notes_dir_str in config.notes_dirs:
        nd = Path(notes_dir_str)
        if not nd.exists():
            continue
        try:
            for p in nd.rglob("*.md"):
                try:
                    content = p.read_text(encoding="utf-8")
                    mtime = datetime.date.fromtimestamp(p.stat().st_mtime)
                    if start_date <= mtime <= d:
                        notes.append({
                            "path": str(p.resolve()),
                            "name": p.name,
                            "modified": mtime.isoformat(),
                            "snippet": content[:300],
                        })
                except (OSError, UnicodeDecodeError):
                    pass
        except (OSError, PermissionError):
            pass

    daily_reports_harvested = []
    if mode == "weekly":
        dr_dir = Path(config.daily_reports_dir)
        if dr_dir.exists():
            try:
                for p in dr_dir.glob("*.md"):
                    try:
                        content = p.read_text(encoding="utf-8")
                        mtime = datetime.date.fromtimestamp(p.stat().st_mtime)
                        if start_date <= mtime <= d:
                            daily_reports_harvested.append({
                                "path": str(p.resolve()),
                                "name": p.name,
                                "modified": mtime.isoformat(),
                                "content": content,
                            })
                    except (OSError, UnicodeDecodeError):
                        pass
            except (OSError, PermissionError):
                pass

    manifest = {
        "mode": mode,
        "target_date": target_date,
        "start_date": start_iso,
        "end_date": end_iso,
        "harvested_at": datetime.datetime.now().isoformat(),
        "stats": {
            "commits_count": len(commits),
            "gh_items_count": len(gh_items),
            "notes_count": len(notes),
            "daily_reports_count": len(daily_reports_harvested),
        },
        "commits": commits,
        "github_items": gh_items,
        "notes": notes,
        "daily_reports": daily_reports_harvested,
    }

    snap_root = Path(snapshot_dir or config.snapshot_dir)
    target_snap_dir = snap_root / mode / target_date
    target_snap_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = target_snap_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return manifest


def check_prose(markdown_content: str) -> Dict[str, Any]:
    lines = markdown_content.splitlines()

    # Strip code blocks for slop checking
    non_code_lines = []
    in_code_block = False
    for line in lines:
        if line.strip().startswith("```"):
            in_code_block = not in_code_block
            continue
        if not in_code_block:
            non_code_lines.append(line)

    non_code_text = "\n".join(non_code_lines).lower()

    headings = [l for l in lines if l.startswith("#")]
    heading_count = len(headings)

    heading_word_counts = []
    commas_in_headings = 0
    emojis_in_headings = 0
    emoji_pattern = re.compile(r"[\U00010000-\U0010ffff]")

    for h in headings:
        clean_h = re.sub(r"^#+\s*", "", h).strip()
        words = clean_h.split()
        heading_word_counts.append(len(words))
        if "," in clean_h:
            commas_in_headings += 1
        if emoji_pattern.search(clean_h):
            emojis_in_headings += 1

    avg_words_per_heading = sum(heading_word_counts) / heading_count if heading_count > 0 else 0.0
    max_words_per_heading = max(heading_word_counts) if heading_word_counts else 0

    paragraphs = []
    current_p = []
    for line in lines:
        if line.startswith("#") or not line.strip():
            if current_p:
                paragraphs.append(" ".join(current_p))
                current_p = []
        else:
            if not line.startswith("```") and not line.startswith("-") and not line.startswith("*"):
                current_p.append(line.strip())
    if current_p:
        paragraphs.append(" ".join(current_p))

    paragraph_count = len(paragraphs)
    para_word_counts = [len(p.split()) for p in paragraphs]
    avg_words_per_paragraph = sum(para_word_counts) / paragraph_count if paragraph_count > 0 else 0.0

    total_lines = len([l for l in lines if l.strip()])
    non_prose_lines = len([l for l in lines if l.strip().startswith("-") or l.strip().startswith("*") or l.strip().startswith("```") or l.strip().startswith("#")])
    non_prose_share = (non_prose_lines / total_lines * 100.0) if total_lines > 0 else 0.0

    found_slop = []
    for term in SLOP_TERMS:
        pattern = re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE)
        if pattern.search(non_code_text):
            found_slop.append(term)

    violations = []
    if heading_count > 0:
        if avg_words_per_heading > 4.0:
            violations.append(f"Average heading word count {avg_words_per_heading:.1f} exceeds 4.0 target.")
        if max_words_per_heading > 6:
            violations.append(f"Max heading word count {max_words_per_heading} exceeds limit.")
        if commas_in_headings > 0:
            violations.append(f"Found {commas_in_headings} comma(s) in headings (zero commas required).")
        if emojis_in_headings > 0:
            violations.append(f"Found {emojis_in_headings} emoji(s) in headings (zero emojis required).")

    if paragraph_count > 0:
        if not (15.0 <= avg_words_per_paragraph <= 70.0):
            violations.append(f"Average words per paragraph {avg_words_per_paragraph:.1f} outside 15.0–70.0 range.")

    if not (0.0 <= non_prose_share <= 60.0):
        violations.append(f"Non-prose share {non_prose_share:.1f}% outside 0.0–60.0% range.")

    if found_slop:
        violations.append(f"Found AI slop terms: {', '.join(found_slop)}.")

    passed = len(violations) == 0

    return {
        "passed": passed,
        "heading_count": heading_count,
        "avg_words_per_heading": avg_words_per_heading,
        "paragraph_count": paragraph_count,
        "avg_words_per_paragraph": avg_words_per_paragraph,
        "non_prose_share_pct": non_prose_share,
        "found_slop": found_slop,
        "violations": violations,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Report Toolkit CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_disc = subparsers.add_parser("discover", help="Discover git repos and notes dirs")
    p_disc.add_argument("--search-root", default=str(Path.home()), help="Root directory to search")
    p_disc.add_argument("--init-config", action="store_true", help="Write discovered sources to config")
    p_disc.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Config file path")

    p_harv = subparsers.add_parser("harvest", help="Harvest git, GitHub, and notes signals")
    p_harv.add_argument("--mode", required=True, choices=["daily", "weekly"], help="Report mode")
    p_harv.add_argument("--date", default=datetime.date.today().isoformat(), help="Target date YYYY-MM-DD")
    p_harv.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Config file path")
    p_harv.add_argument("--snapshot-dir", default=None, help="Snapshot output dir")

    p_chk = subparsers.add_parser("check-prose", help="Check Markdown prose quality and anti-slop")
    p_chk.add_argument("file", help="Markdown file to check")
    p_chk.add_argument("--json", action="store_true", help="Output JSON report")

    args = parser.parse_args()

    if args.command == "discover":
        res = discover_sources(search_root=args.search_root, init_config=args.init_config, config_path=args.config)
        print(json.dumps(res, indent=2))
        return 0

    elif args.command == "harvest":
        cfg = ReportConfig.load(args.config)
        manifest = harvest_data(mode=args.mode, target_date=args.date, config=cfg, snapshot_dir=args.snapshot_dir)
        print(json.dumps(manifest, indent=2))
        return 0

    elif args.command == "check-prose":
        fpath = Path(args.file)
        if not fpath.exists():
            print(f"Error: file {fpath} not found.", file=sys.stderr)
            return 1
        content = fpath.read_text(encoding="utf-8")
        report = check_prose(content)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            status = "PASS" if report["passed"] else "FAIL"
            print(f"Prose Check: {status}")
            for v in report["violations"]:
                print(f"  - {v}")
        return 0 if report["passed"] else 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
