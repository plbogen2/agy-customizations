---
name: quality-coverage-gate
description: >-
  Run a full software design-pattern, anti-pattern, style/lint, and >=95%
  per-module test coverage gate on code changes. Use before finalizing any
  code implementation or refactoring.
---

# Quality & Coverage Gate

Enforces clean architecture, pattern/anti-pattern discipline, style/lint checks,
and **>=95% statement coverage on every module** before finalizing code.

## Workflow

### 1. Full Pattern, Anti-Pattern & Style Audit
Review [patterns_and_antipatterns.md](./references/patterns_and_antipatterns.md)
and audit all new or modified files:
- Eliminate duplicated blocks, magic numbers, hidden global state, sprawling
  `if/elif` chains, blocking I/O in async paths, weak typing, and silent
  `except` blocks.
- Separate pure domain/math logic from framework/UI/host glue so core logic is
  100% unit-testable.
- Apply GoF design patterns only where justified (Simplicity First / YAGNI).

Run automated lint, type, and syntax checks:
```bash
uv run scripts/quality_gate.py lint --target <path_to_project> --output lint_report.json
```
Fix all lint, type, or syntax errors before proceeding.

### 2. Automated Test Suite & Offline Mocks
- Maintain an automated test suite under `tests/`.
- For external or proprietary runtimes (CAD, hardware, cloud SDKs), provide
  lightweight stateful stubs/mocks in `tests/` so command handlers, validation,
  and error paths are exercised offline.

### 3. Per-Module Coverage Gate (`>= 95%`)
Run the coverage gate with an explicit `--min-coverage` threshold:
```bash
uv run scripts/quality_gate.py check-coverage \
  --source <comma_separated_modules> \
  --test-cmd "python -m unittest discover -s tests" \
  --min-coverage 95.0 \
  --output coverage_report.json
```
- If **any single module** is below `95.0%` (even if the total aggregate is
  `>= 95%`), inspect the missing line numbers, add targeted tests for uncovered
  branches/guards, and re-run until **every module passes `>= 95%`**.
