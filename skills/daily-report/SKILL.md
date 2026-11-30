---
name: daily-report
description: >-
  Generalized, corp-free, cross-platform daily engineering status report skill.
  Discovers git repos and notes sources, harvests daily commits, GitHub PRs/issues,
  and local notes into structured snapshots, and drafts a Prose-First Executive
  Narrative validated by report_toolkit check-prose.
---

# Daily Report Skill

Generates concise, factual, Prose-First daily engineering status reports.

## Workflow

1. **First-Run Source Discovery**:
   Run the toolkit discovery command to locate local repositories, notes directories, and GitHub integration status:
   ```bash
   python3 skills/daily-report/scripts/report_toolkit.py discover --init-config
   ```

2. **Signal Harvesting**:
   Harvest commits, pull requests, and local notes for the target date:
   ```bash
   python3 skills/daily-report/scripts/report_toolkit.py harvest --mode daily --date YYYY-MM-DD
   ```

3. **Prose-First Executive Narrative Drafting**:
   Draft the report using dynamic work-driven H2 headings (maximum 4 words, zero commas, zero emojis), connected 2–3 sentence paragraphs, plain-English mechanisms and outcomes, and next-day priorities.

4. **Quality & Prose Verification**:
   Verify prose quality and anti-slop rules:
   ```bash
   python3 skills/daily-report/scripts/report_toolkit.py check-prose path/to/report.md
   ```
