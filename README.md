# agy-customizations

Cross-platform Antigravity / Jetski skills, rules, plugins, and corp-safe export tooling so agent behavior stays consistent across personal (Windows) and work (Linux / macOS) machines.

## Repository Layout

```text
agy-customizations/
├── rules/
│   └── GEMINI.md                 # Global agent rules
├── skills/
│   ├── command-guard/            # Cross-platform PreToolUse command guardrail hook
│   ├── corp-export/              # Audit & export non-sensitive corp customizations
│   ├── cross-platform-skills/    # Audit & refactor skills/scripts for Windows & Linux
│   ├── daily-report/             # Daily status signal harvesting & prose-first report
│   ├── library-first/            # Anti-reinvention & stdlib/SDK discovery protocol
│   ├── quality-coverage-gate/    # Lint, pattern/anti-pattern & >=95% coverage gate
│   ├── recipe-pdf-formatter/     # Concise recipe card & printable PDF formatter
│   ├── skill-loader/             # Discover & load dormant skills on demand
│   ├── tech-debt-audit/          # God-object & complexity hotspot scanner
│   └── weekly-report/            # Weekly status aggregation & narrative report
├── catalog/                      # Cold-storage vault for dormant on-demand skills
├── plugins/                      # Bundled plugins (skills + rules + MCP + hooks)
├── scripts/
│   ├── bootstrap.py              # Cross-platform setup (Windows, macOS, Linux)
│   ├── bootstrap.ps1             # Windows PowerShell wrapper
│   └── bootstrap.sh              # Linux / macOS bash wrapper
└── tests/                        # Automated unit tests (>=95% coverage)
```

## Quick Start (Cross-Platform)

Clone the repo on any machine (personal Windows, gLinux, or macOS) and run the bootstrapper:

### Windows (PowerShell)

```powershell
git clone https://github.com/plbogen2/agy-customizations.git
cd agy-customizations
.\scripts\bootstrap.ps1
```

### Linux / macOS

```bash
git clone https://github.com/plbogen2/agy-customizations.git
cd agy-customizations
bash ./scripts/bootstrap.sh
```

Or run Python directly on any OS:

```bash
python scripts/bootstrap.py --dry-run
python scripts/bootstrap.py
```

### What `bootstrap.py` Does

1. Registers `skills/` in `~/.gemini/config/skills.json` (preserving any existing entries).
2. Registers `plugins/` in `~/.gemini/config/plugins.json` (preserving any existing entries).
3. Symlinks `~/.gemini/GEMINI.md` to `rules/GEMINI.md` (with automatic copy fallback on Windows when symlink privileges are not enabled, backing up any prior `GEMINI.md` to `GEMINI.md.bak`).

## Exporting Non-Sensitive Customizations from Corp

Use the **`corp-export`** skill inside Jetski (or run its scanner directly) before copying any skill, rule, plugin, or script into this repository:

```bash
# Scan a candidate skill or directory for corp-sensitive content & OS portability issues
python skills/corp-export/scripts/scan_and_export.py scan /path/to/skill

# Export a clean skill into this repository
python skills/corp-export/scripts/scan_and_export.py export /path/to/skill . --kind skill
```

See [skills/corp-export/SKILL.md](skills/corp-export/SKILL.md) for the full audit, redaction, cross-platform check, and review workflow.

## Running Tests & Coverage

```bash
python -m unittest discover -s tests -v
```
