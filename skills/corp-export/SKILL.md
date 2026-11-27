---
name: corp-export
description: >-
  Audit, sanitize, verify cross-platform portability, and export non-sensitive
  skills, plugins/extensions, rules, and scripts from a Google corp Jetski
  environment into the shared agy-customizations GitHub repository.
---

# Corp-Safe Customization Export

Safely promote reusable skills, plugins, rules, and scripts from a Google corp
workstation into your shared `agy-customizations` repository without leaking
internal URLs, paths, codenames, credentials, or corp-only tooling—and ensure
exported artifacts work across Linux, macOS, and Windows.

## When to Use

- Exporting a skill, plugin/extension, rule (`GEMINI.md` / `AGENTS.md`), or
  helper script from `~/.gemini/config/` or a corp workspace into
  `agy-customizations`.
- Auditing a candidate customization for Google corp sensitivity or OS-specific
  portability issues before committing or pushing to GitHub.

## Workflow

### 1. Discover & Select Candidates

List customizations in the source environment (for example `~/.gemini/config/`
or `<workspace>/.agents/`) and confirm with the user which items to export.
Never bulk-export an entire directory without reviewing each item.

### 2. Run the Automated Sensitivity & Portability Scanner

Run `scan_and_export.py` (uses Python 3.10+ stdlib only, works on Windows,
macOS, and Linux):

```bash
python skills/corp-export/scripts/scan_and_export.py scan <source_path>
```

Use `--json` for machine-readable output.

Severity levels:
- **HIGH (Hard Block)**: Secrets/API keys, `@google.com` emails,
  `*.corp.google.com` / `*.prod.google.com` / `*.internal.google.com` URLs,
  `/google/src/` / `/google/data/` / `/google/bin/` paths, `google3`, `citc`,
  `piper`, `gcert`, `prodaccess`, `critique`. Export is **refused** until
  removed or generalized.
- **MEDIUM (Review Required)**: Shortlinks (`go/<slug>`, `b/<id>`, `cl/<id>`),
  internal infra terms (`blaze`, `borg`, `stubby`, `ganpati`, `monarch`,
  `chubby`, `plx`, `dremel`, `moma`, `guts`). Verify whether the reference is
  truly generic (e.g., Go language `go/` path) or corp-specific; redact or
  generalize if internal.
- **LOW (Portability)**: OS-specific assumptions that may break on Windows or
  macOS (bash-only scripts without Python fallback, hardcoded `/tmp/`, Unix-only
  CLI tools like `jq`/`sed`/`grep` in skill instructions, or Python file I/O
  missing explicit `encoding="utf-8"`).

### 3. Semantic Audit (Human + Agent Review)

Automated regexes cannot catch everything. Read [references/sensitivity_checklist.md](./references/sensitivity_checklist.md)
and manually inspect every file in the candidate for:
- **Internal codenames, team names, or unreleased product names**.
- **Proprietary architecture or internal-only workflows** that have no meaning
  outside Google corp (do not export corp-only skills; keep them in corp).
- **MCP server configs (`mcp_config.json`)**: verify no internal endpoints,
  corp auth helpers, or hardcoded tokens are included.
- **Cross-platform compatibility**: prefer Python stdlib scripts over bash/awk/jq
  snippets, use `pathlib.Path` / `tempfile.gettempdir()`, and avoid OS-specific
  paths.

### 4. Stage & Export

Once `HIGH` findings are resolved and `MEDIUM`/`LOW` items are reviewed:

```bash
# Preview export
python skills/corp-export/scripts/scan_and_export.py export <source_path> <repo_root> --kind skill --dry-run

# Export into the repository
python skills/corp-export/scripts/scan_and_export.py export <source_path> <repo_root> --kind skill
```

Supported `--kind` values: `skill`, `plugin`, `rule`, `script`.
Use `--name <target_name>` to rename on export, or `--force` to overwrite an
existing destination.

### 5. Final Diff & Approval

Before committing to Git:
1. Run `git status` and `git diff` in `agy-customizations`.
2. Re-run `scan_and_export.py scan <exported_path>` on the staged destination.
3. Ask the user to confirm the diff before `git commit` and `git push`.
