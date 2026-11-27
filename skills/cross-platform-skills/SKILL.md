---
name: cross-platform-skills
description: >-
  Audit and refactor Antigravity/Jetski skills, scripts, and plugins so they
  work identically on Windows and Linux (and macOS) agent daemons. Use when
  authoring new skills, porting corp Linux skills to Windows, or fixing
  OS-specific failures.
---

# Cross-Platform Skills & Scripts

Ensure every skill, helper script, and plugin runs reliably whether the
Antigravity/Jetski daemon is on **Windows (PowerShell)** or **Linux/macOS (bash/zsh)**.

## Core Rules

1. **One Python Script Beats Two Shell Scripts**
   - Implement skill logic in **Python 3.10+ stdlib** (`pathlib`, `json`,
     `shutil`, `tempfile`, `urllib.request`, `argparse`) rather than `.sh` or
     `.ps1` scripts.
   - Invoke scripts in `SKILL.md` with `python path/to/script.py ...` (or
     `uv run path/to/script.py ...`) — the exact same command works in
     PowerShell and bash.

2. **Never Assume Unix CLI Tools in `SKILL.md`**
   - Avoid `jq`, `sed`, `awk`, `grep`, `cat <<'EOF'`, `export VAR=...`, or
     `source /tmp/...` in skill instructions; Windows PowerShell lacks these or
     parses them differently.
   - Avoid `&&` in shell snippets that may run in Windows PowerShell 5.1;
     either put each command on its own line or move multi-step logic into Python.

3. **Always Pass `encoding="utf-8"`**
   - On Windows, `Path.read_text()`, `Path.write_text()`, and `open()` default
     to `cp1252` and crash on Unicode/emoji in `SKILL.md` or JSON files.
   - Always pass `encoding="utf-8"` explicitly.

4. **Use `pathlib.Path` and `tempfile.gettempdir()`**
   - Never hardcode `/tmp/...` or `C:\...`; use `Path(tempfile.gettempdir())`.
   - Use `Path.home()` instead of `$HOME` or `%USERPROFILE%`.
   - Use `path.as_posix()` when writing paths into Antigravity JSON configs
     (`skills.json`, `plugins.json`, `mcp_config.json`).

5. **Handle Windows Symlink Restrictions**
   - `os.symlink()` raises `OSError` on Windows without Developer Mode or
     Administrator privileges. Wrap `os.symlink()` in `try/except OSError` and
     fall back to `shutil.copy2()`.

## Workflow

### 1. Run the Automated Portability Auditor

```bash
python skills/cross-platform-skills/scripts/check_portability.py <target_path>
```

Use `--json` for machine-readable output. The auditor checks:
- Python AST: `open()`, `.read_text()`, `.write_text()` missing `encoding=`;
  `os.symlink()` without `try/except`; hardcoded `/tmp/` or Windows drive paths.
- Shell/file inventory: `.sh` or `.ps1` scripts without a `.py` counterpart.
- Markdown (`SKILL.md`): Unix-only commands (`jq`, `sed`, `awk`, `grep`,
  `cat <<`, `source /tmp/`, `export `).

### 2. Refactor Findings

- Replace shell pipelines in `SKILL.md` with a small Python stdlib script under
  `scripts/`.
- Fix any `encoding="utf-8"` or `/tmp/` findings in `.py` files.
- If a thin `.sh` / `.ps1` wrapper is truly needed, ensure `.gitattributes`
  keeps `*.sh` as `LF` and `*.ps1` as `CRLF`.

### 3. Re-Audit & Test

Re-run `check_portability.py <target_path>` until 0 issues remain, then run
your unit tests.
