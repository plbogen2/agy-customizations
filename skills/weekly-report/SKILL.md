---
name: weekly-report
description: >-
  Generalized, corp-free, cross-platform weekly engineering status report skill.
  Aggregates the past 7 days of daily reports, git commits, GitHub PRs/issues,
  and local notes via report_toolkit harvest --mode weekly, drafts an outcome-driven
  weekly executive narrative, and validates with check-prose.
---

# Weekly Report Skill

Aggregates weekly engineering activity into an outcome-driven executive narrative.

## Workflow

1. **Signal Harvesting**:
   Harvest 7 days of commits, pull requests, notes, and daily reports:
   ```bash
   python3 skills/daily-report/scripts/report_toolkit.py harvest --mode weekly --date YYYY-MM-DD
   ```

2. **Outcome-Driven Executive Narrative Drafting**:
   Synthesize progress across features, bug fixes, and reliability work into structured H2 headings and concise paragraphs.

3. **Quality & Prose Verification**:
   Verify prose quality and anti-slop rules:
   ```bash
   python3 skills/daily-report/scripts/report_toolkit.py check-prose path/to/weekly_report.md
   ```
