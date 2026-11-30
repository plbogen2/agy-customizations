---
name: tech-debt-audit
description: >-
  Audits a codebase for oversized 'God object' source files, complexity hotspots,
  and code maintainability metrics. Use when performing tech debt audits or
  refactoring assessments across Python, TypeScript, Go, Java, and other languages.
---

# Tech Debt Audit

The `tech-debt-audit` skill provides a cross-platform Python 3.10+ stdlib scanner
(`audit_tech_debt.py`) that analyzes source trees for oversized files and
complexity hotspots.

## Usage

### Run Tech Debt Audit on a Directory

```bash
python skills/tech-debt-audit/scripts/audit_tech_debt.py --target . --min-lines 500 --output tech_debt_report.md
```

### Options

- `--target <path>`: Directory or file to audit (default: current directory).
- `--min-lines <N>`: Minimum line count to flag as tech debt (default: `500`).
- `--extensions <exts>`: Comma-separated list of file extensions (default: `.py,.ts,.tsx,.js,.jsx,.go,.java,.kt,.rs,.cpp,.cc,.c,.h,.hpp,.dart,.rb,.cs`).
- `--author <pattern>`: Filter files by git author using `git log --author`.
- `--top <N>`: Show top N largest files in the report (default: `20`).
- `--json`: Output report in JSON format.
- `--output <path>`: Write report to specified file.
