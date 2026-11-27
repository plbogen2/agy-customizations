# Corp Sensitivity & Cross-Platform Checklist

Use this checklist during the **Semantic Audit** step of `corp-export` before
committing any customization to a personal or public GitHub repository.

## 1. Never Export (Hard Redact or Exclude)

- **Credentials & Secrets**: API keys (`AIza...`), GitHub tokens (`ghp_...`,
  `gho_...`), OAuth client secrets, private keys, bearer tokens, cookies.
- **Corp Identity**: `@google.com` email addresses, personal corp usernames
  when tied to internal systems, team mailing lists (`*@google.com`).
- **Corp URLs & Shortlinks**:
  - `*.corp.google.com`, `*.prod.google.com`, `*.internal.google.com`
  - `go/<anything>`, `goto/<anything>`, `b/<bug_id>`, `cl/<cl_id>`
  - `critique`, `moma`, `guts`, `plx`, `dremel`, `buganizer`
- **Corp Filesystem & VCS**:
  - `/google/src/...`, `/google/data/...`, `/google/bin/...`, `/export/hda3/...`
  - `google3`, `piper`, `citc`, `blaze-bin`, `gcert`, `prodaccess`
- **Internal Infrastructure & Codenames**:
  - `borg`, `borgcfg`, `chubby`, `stubby`, `ganpati`, `monarch`, `boq`, `gslb`
  - Any unreleased project/product codenames or internal team OKRs/roadmaps.

## 2. Generalize vs. Leave in Corp

Ask: *"Is this skill useful outside Google without internal tools?"*
- **Keep in corp**: Skills that wrap internal CLIs (`g4`, `hg` corp workflows,
  `critique`, `blaze` internal flags, internal Borg/Plx queries).
- **Generalize & export**: Engineering practices (testing, coverage gates,
  code review, refactoring), general CLI/language workflows (Python, TypeScript,
  Git, Docker), personal productivity skills (PDF formatting, recipe cards).

## 3. Cross-Platform Portability Check (Windows + macOS + Linux)

Since `agy-customizations` is shared between work (Linux/macOS) and personal
(Windows) machines:
- **Scripts**: Prefer Python 3.10+ stdlib (`pathlib`, `json`, `shutil`,
  `tempfile`, `subprocess`) over `.sh` or `.ps1` scripts.
- **Temp paths**: Use `tempfile.gettempdir()` instead of `/tmp/...`.
- **File encodings**: Always pass `encoding="utf-8"` to `Path.read_text()`,
  `Path.write_text()`, and `open()` (Windows defaults to `cp1252`).
- **Line endings & path separators**: Use `Path.as_posix()` when writing paths
  into `skills.json` / `plugins.json`, and avoid hardcoded `\\` or `/` in logic.
- **Shell commands in `SKILL.md`**: Avoid assuming `grep`, `sed`, `awk`, `jq`,
  or `curl` flags that differ or are absent on Windows PowerShell.
