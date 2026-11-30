from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, NamedTuple


class GuardRule(NamedTuple):
    name: str
    pattern: re.Pattern[str]
    reason: str


class GuardConfig:
    def __init__(self, custom_rules: list[dict[str, Any]] | None = None, rewrites: dict[str, str] | None = None):
        self.custom_rules: list[GuardRule] = []
        if custom_rules:
            for r in custom_rules:
                if "name" in r and "pattern" in r and "reason" in r:
                    self.custom_rules.append(
                        GuardRule(
                            name=r["name"],
                            pattern=re.compile(r["pattern"], re.IGNORECASE),
                            reason=r["reason"],
                        )
                    )
        self.rewrites: dict[str, str] = rewrites or {}

    @classmethod
    def load_from_path(cls, path: Path | str | None = None) -> GuardConfig:
        if path is None:
            path = Path.home() / ".gemini" / "config" / "command_guard.json"
        p = Path(path)
        if not p.is_file():
            return cls()
        try:
            content = p.read_text(encoding="utf-8")
            data = json.loads(content)
            return cls(
                custom_rules=data.get("rules"),
                rewrites=data.get("rewrites"),
            )
        except (OSError, json.JSONDecodeError, ValueError, AttributeError):
            return cls()


class GuardDecision(NamedTuple):
    decision: str  # "allow" or "deny"
    reason: str | None = None
    overwrite: str | None = None

    def to_dict(self) -> dict[str, Any]:
        res: dict[str, Any] = {"decision": self.decision}
        if self.reason:
            res["reason"] = self.reason
        if self.overwrite:
            res["overwrite"] = self.overwrite
        return res


BUILTIN_RULES: list[GuardRule] = [
    GuardRule(
        name="process_kill",
        pattern=re.compile(r"(?:^|&&\s*|;\s*|\|\s*)(?:sudo\s+)?(?:pkill|killall)\b", re.IGNORECASE),
        reason="Process-wide kills (pkill, killall) are blocked to prevent disrupting background daemons or peer sessions.",
    ),
    GuardRule(
        name="destructive_root",
        pattern=re.compile(
            r"(?:^|&&\s*|;\s*|\|\s*)(?:sudo\s+)?(?:rm\s+.*(?:/\s*$|/\*|~\s*$|~/\s*$|~/\*|\$HOME\s*$|\$HOME/\s*$|\$HOME/\*)|mkfs\b|dd\s+.*of=/dev/)",
            re.IGNORECASE,
        ),
        reason="Catastrophic root/home deletion, filesystem formatting, or raw disk writes are blocked.",
    ),
    GuardRule(
        name="unprotected_git_push",
        pattern=re.compile(
            r"(?:^|&&\s*|;\s*|\|\s*)git\s+push\b(?!.*--force-with-lease)(?:.*(?:--force\b|\s-f\b))",
            re.IGNORECASE,
        ),
        reason="Force push (-f / --force) without --force-with-lease is blocked to prevent overwriting remote work.",
    ),
    GuardRule(
        name="destructive_git_reset",
        pattern=re.compile(r"(?:^|&&\s*|;\s*|\|\s*)git\s+reset\s+--hard\b", re.IGNORECASE),
        reason="git reset --hard is blocked to prevent accidental uncommitted work loss.",
    ),
    GuardRule(
        name="destructive_git_clean",
        pattern=re.compile(r"(?:^|&&\s*|;\s*|\|\s*)git\s+clean\s+.*-[a-zA-Z]*f", re.IGNORECASE),
        reason="Destructive git clean (-f) is blocked to prevent deleting untracked files.",
    ),
    GuardRule(
        name="unbounded_find",
        pattern=re.compile(r"(?:^|&&\s*|;\s*|\|\s*)(?:sudo\s+)?find\s+(?:/|~|\$HOME)(?:\s|$)", re.IGNORECASE),
        reason="Unbounded recursive find on root or home directory is blocked.",
    ),
    GuardRule(
        name="unbounded_grep",
        pattern=re.compile(r"(?:^|&&\s*|;\s*|\|\s*)(?:sudo\s+)?grep\s+-[a-zA-Z]*r[a-zA-Z]*(?:\s+\S+)*\s+(?:/|~|\$HOME|\.)(?:\s|$)", re.IGNORECASE),
        reason="Unbounded recursive grep on root, home, or working directory is blocked.",
    ),
]


def evaluate_command(cmd: str, cwd: str = "", config: GuardConfig | None = None) -> GuardDecision:
    if not cmd or not cmd.strip():
        return GuardDecision(decision="allow")

    stripped = cmd.strip()
    if config and config.rewrites and stripped in config.rewrites:
        new_cmd = config.rewrites[stripped]
        return GuardDecision(decision="allow", overwrite=new_cmd)

    if config and config.custom_rules:
        for rule in config.custom_rules:
            if rule.pattern.search(stripped):
                return GuardDecision(decision="deny", reason=rule.reason)

    for rule in BUILTIN_RULES:
        if rule.pattern.search(stripped):
            return GuardDecision(decision="deny", reason=rule.reason)

    return GuardDecision(decision="allow")


def handle_hook_input() -> None:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            print(json.dumps({"decision": "allow"}))
            return
        data = json.loads(raw)
        tool_input = data.get("toolInput") or data.get("args") or data
        cmd = tool_input.get("CommandLine") or tool_input.get("command") or tool_input.get("cmd") or ""
        cwd = tool_input.get("cwd") or tool_input.get("workingDirectory") or ""
        
        config = GuardConfig.load_from_path()
        decision = evaluate_command(str(cmd), cwd=str(cwd), config=config)
        print(json.dumps(decision.to_dict()))
    except (OSError, json.JSONDecodeError, ValueError, AttributeError):
        print(json.dumps({"decision": "allow"}))


def _strip_guard_hooks(hooks_list: list[Any]) -> list[Any]:
    """Return a copy of hooks_list with any command_guard.py entries removed."""
    filtered: list[Any] = []
    for item in hooks_list:
        if not isinstance(item, dict):
            filtered.append(item)
            continue
        sub_hooks = item.get("hooks")
        if isinstance(sub_hooks, list):
            sub_filtered = [
                sh
                for sh in sub_hooks
                if not (isinstance(sh, dict) and "command_guard.py" in str(sh.get("command", "")))
            ]
            if sub_filtered:
                updated_item = dict(item)
                updated_item["hooks"] = sub_filtered
                filtered.append(updated_item)
        elif "command_guard.py" not in str(item.get("command", "")):
            filtered.append(item)
    return filtered


def register_hook(hooks_path: Path | None = None) -> None:
    if hooks_path is None:
        hooks_path = Path.home() / ".gemini" / "config" / "hooks.json"
    p = Path(hooks_path)
    p.parent.mkdir(parents=True, exist_ok=True)

    hooks_data: dict[str, Any] = {"hooks": []}
    if p.is_file():
        try:
            parsed = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                hooks_data = parsed
        except (OSError, json.JSONDecodeError, ValueError):
            pass

    script_path = Path(__file__).resolve().as_posix()
    hook_entry = {
        "matcher": "run_command",
        "hooks": [
            {
                "type": "command",
                "command": f"python {script_path} --hook",
                "timeout": 5,
            }
        ],
    }

    hooks_list = hooks_data.get("hooks", [])
    if not isinstance(hooks_list, list):
        hooks_list = []

    filtered_list = _strip_guard_hooks(hooks_list)
    filtered_list.append(hook_entry)
    hooks_data["hooks"] = filtered_list

    try:
        p.write_text(json.dumps(hooks_data, indent=2), encoding="utf-8")
        print(f"Successfully registered command_guard hook in {p}")
    except OSError as e:
        print(f"Error registering hook: {e}")


def remove_hook(hooks_path: Path | None = None) -> None:
    if hooks_path is None:
        hooks_path = Path.home() / ".gemini" / "config" / "hooks.json"
    p = Path(hooks_path)
    if not p.is_file():
        print(f"No hooks config found at {p}")
        return
    try:
        hooks_data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(hooks_data, dict) and isinstance(hooks_data.get("hooks"), list):
            hooks_data["hooks"] = _strip_guard_hooks(hooks_data["hooks"])
        p.write_text(json.dumps(hooks_data, indent=2), encoding="utf-8")
        print(f"Successfully removed command_guard hook from {p}")
    except (OSError, json.JSONDecodeError, ValueError) as e:
        print(f"Error removing hook: {e}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Command Guardrail PreToolUse Hook & CLI")
    parser.add_argument("--hook", action="store_true", help="Run as PreToolUse JSON stdin hook")
    parser.add_argument("--check", type=str, help="Check a specific command string")
    parser.add_argument("--cwd", type=str, default="", help="Working directory for check")
    parser.add_argument("--install", action="store_true", help="Install hook into ~/.gemini/config/hooks.json")
    parser.add_argument("--uninstall", action="store_true", help="Uninstall hook from ~/.gemini/config/hooks.json")
    parser.add_argument("--hooks-path", type=str, help="Custom hooks.json path")

    args = parser.parse_args()

    if args.install:
        register_hook(Path(args.hooks_path) if args.hooks_path else None)
        return 0

    if args.uninstall:
        remove_hook(Path(args.hooks_path) if args.hooks_path else None)
        return 0

    if args.check is not None:
        config = GuardConfig.load_from_path()
        decision = evaluate_command(args.check, cwd=args.cwd, config=config)
        print(json.dumps(decision.to_dict(), indent=2))
        return 0

    handle_hook_input()
    return 0


if __name__ == "__main__":
    sys.exit(main())
