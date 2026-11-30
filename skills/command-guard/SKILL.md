---
name: command-guard
description: >-
  PreToolUse guardrail hook and CLI that prevents dangerous operations such as
  process-wide kills, catastrophic root deletions, force pushes without lease,
  and unbounded recursive directory scans. Use for securing agent executions
  across Windows, macOS, and Linux.
---

# Command Guard

The `command-guard` skill provides a cross-platform Python 3.10+ stdlib safety hook
and CLI that inspects tool commands before execution and blocks or rewrites
dangerous operations.

## Features

- **Process-Wide Kills Protection**: Blocks `pkill` and `killall`.
- **Destructive Deletion Defense**: Blocks catastrophic root/home deletions (`rm -rf /`, `rm -rf ~`, `mkfs`, `dd of=/dev/...`).
- **Git Worktree Protection**: Blocks unprotected force pushes (`git push --force`, `git push -f` without `--force-with-lease` on `main`/`master`), `git reset --hard`, and destructive `git clean` flags.
- **Recursion Guard**: Blocks unbounded recursive filesystem walks (`find /`, `find ~`, `grep -r` on root or home).
- **Custom User Rules**: Loads regex deny rules and command rewrites from `~/.gemini/config/command_guard.json`.

## Usage

### Check a Command

```bash
python skills/command-guard/scripts/command_guard.py --check "rm -rf /"
```

### Register PreToolUse Hook

```bash
python skills/command-guard/scripts/command_guard.py --install
```

### Uninstall Hook

```bash
python skills/command-guard/scripts/command_guard.py --uninstall
```
