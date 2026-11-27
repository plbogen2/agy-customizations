#!/usr/bin/env python3
"""Cross-platform bootstrapper for agy-customizations.

Registers this repository's skills/ and plugins/ directories in
~/.gemini/config/skills.json and ~/.gemini/config/plugins.json without
clobbering existing entries, and links or copies rules/GEMINI.md to
~/.gemini/GEMINI.md.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

CONFIG_DIR_REL = Path(".gemini") / "config"
GLOBAL_RULE_REL = Path(".gemini") / "GEMINI.md"
MCP_SCRIPT_REL = (
    Path("skills") / "skill-loader" / "scripts" / "skill_loader_mcp.py"
)


def format_entry_path(target: Path, home: Path) -> str:
    """Format a directory path for Antigravity JSON configs (POSIX / ~/ form)."""
    resolved_target = target.resolve()
    resolved_home = home.resolve()
    try:
        rel = resolved_target.relative_to(resolved_home)
        return f"~/{rel.as_posix()}"
    except ValueError:
        return resolved_target.as_posix()


def load_json_config(config_path: Path) -> dict[str, object]:
    """Load an existing JSON config file or return an empty skeleton."""
    if not config_path.exists():
        return {"entries": []}
    raw = config_path.read_text(encoding="utf-8")
    if not raw.strip():
        return {"entries": []}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {config_path}")
    return data


def upsert_entry(
    config_path: Path,
    entry_path: str,
    *,
    dry_run: bool = False,
) -> bool:
    """Ensure entry_path is present in config_path['entries'].

    Returns True if the file was modified (or would be modified in dry_run).
    """
    data = load_json_config(config_path)
    entries = data.get("entries")
    if entries is None:
        entries = []
        data["entries"] = entries
    if not isinstance(entries, list):
        raise ValueError(f"Expected 'entries' list in {config_path}")

    existing_paths = {
        item.get("path") for item in entries if isinstance(item, dict)
    }
    if entry_path in existing_paths:
        return False

    entries.append({"path": entry_path})
    if not dry_run:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(
            json.dumps(data, indent=2) + "\n", encoding="utf-8"
        )
    return True


def sync_global_rule(
    source_rule: Path,
    dest_rule: Path,
    *,
    dry_run: bool = False,
    force_copy: bool = False,
) -> str:
    """Link (or copy as fallback) source_rule to dest_rule.

    Returns one of: 'already-linked', 'linked', 'copied', 'would-link'.
    """
    if not source_rule.exists():
        raise FileNotFoundError(f"Source rule not found: {source_rule}")

    if dest_rule.is_symlink():
        try:
            if dest_rule.resolve() == source_rule.resolve():
                return "already-linked"
        except OSError:
            pass

    if dry_run:
        return "would-link"

    dest_rule.parent.mkdir(parents=True, exist_ok=True)
    if dest_rule.exists() or dest_rule.is_symlink():
        if dest_rule.is_symlink():
            dest_rule.unlink()
        else:
            backup = dest_rule.with_suffix(".md.bak")
            shutil.copy2(dest_rule, backup)
            dest_rule.unlink()

    if not force_copy:
        try:
            os.symlink(source_rule.resolve(), dest_rule)
            return "linked"
        except OSError:
            # Windows without Developer Mode / Admin privileges falls back to copy.
            pass

    shutil.copy2(source_rule, dest_rule)
    return "copied"


def upsert_mcp_server(
    mcp_config_path: Path,
    repo_root: Path,
    *,
    dry_run: bool = False,
) -> bool:
    """Register agy-skill-loader in mcp_config.json without clobbering others."""
    mcp_script = (repo_root / MCP_SCRIPT_REL).resolve()
    if not mcp_script.exists():
        return False

    if mcp_config_path.exists() and mcp_config_path.read_text(encoding="utf-8").strip():
        data = json.loads(mcp_config_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Expected JSON object in {mcp_config_path}")
    else:
        data = {}

    servers = data.get("mcpServers")
    if servers is None:
        servers = {}
        data["mcpServers"] = servers
    if not isinstance(servers, dict):
        raise ValueError(f"Expected 'mcpServers' object in {mcp_config_path}")

    desired = {
        "command": Path(sys.executable).as_posix(),
        "args": [mcp_script.as_posix()],
    }
    if servers.get("agy-skill-loader") == desired:
        return False

    servers["agy-skill-loader"] = desired
    if not dry_run:
        mcp_config_path.parent.mkdir(parents=True, exist_ok=True)
        mcp_config_path.write_text(
            json.dumps(data, indent=2) + "\n", encoding="utf-8"
        )
    return True


def run_bootstrap(
    repo_root: Path,
    home_dir: Path,
    *,
    dry_run: bool = False,
    force_copy: bool = False,
) -> dict[str, str]:
    """Execute full cross-platform bootstrap and return a summary dict."""
    config_dir = home_dir / CONFIG_DIR_REL
    skills_dir = repo_root / "skills"
    plugins_dir = repo_root / "plugins"
    source_rule = repo_root / "rules" / "GEMINI.md"
    dest_rule = home_dir / GLOBAL_RULE_REL

    skills_entry = format_entry_path(skills_dir, home_dir)
    plugins_entry = format_entry_path(plugins_dir, home_dir)

    skills_changed = upsert_entry(
        config_dir / "skills.json", skills_entry, dry_run=dry_run
    )
    plugins_changed = upsert_entry(
        config_dir / "plugins.json", plugins_entry, dry_run=dry_run
    )
    mcp_changed = upsert_mcp_server(
        config_dir / "mcp_config.json", repo_root, dry_run=dry_run
    )
    rule_status = sync_global_rule(
        source_rule, dest_rule, dry_run=dry_run, force_copy=force_copy
    )

    return {
        "skills.json": "updated" if skills_changed else "unchanged",
        "plugins.json": "updated" if plugins_changed else "unchanged",
        "mcp_config.json": "updated" if mcp_changed else "unchanged",
        "GEMINI.md": rule_status,
        "skills_entry": skills_entry,
        "plugins_entry": plugins_entry,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for cross-platform bootstrap."""
    parser = argparse.ArgumentParser(
        description="Wire agy-customizations into ~/.gemini/config/."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to the agy-customizations repository root.",
    )
    parser.add_argument(
        "--home",
        type=Path,
        default=Path.home(),
        help="Override home directory (useful for testing).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes without modifying files.",
    )
    parser.add_argument(
        "--copy-rule",
        action="store_true",
        help="Copy rules/GEMINI.md instead of creating a symlink.",
    )
    args = parser.parse_args(argv)

    summary = run_bootstrap(
        args.repo_root,
        args.home,
        dry_run=args.dry_run,
        force_copy=args.copy_rule,
    )
    prefix = "[DRY RUN] " if args.dry_run else ""
    print(f"{prefix}skills.json    : {summary['skills.json']} ({summary['skills_entry']})")
    print(f"{prefix}plugins.json   : {summary['plugins.json']} ({summary['plugins_entry']})")
    print(f"{prefix}mcp_config.json: {summary['mcp_config.json']} (agy-skill-loader)")
    print(f"{prefix}GEMINI.md      : {summary['GEMINI.md']}")
    if summary["GEMINI.md"] == "copied":
        print(
            "Note: Symlink creation was unavailable or skipped; GEMINI.md was copied. "
            "Re-run this script after pulling rule updates."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
