---
name: skill-loader
description: >-
  Discover and load dormant skills on demand from cold-storage vaults or cloned
  GitHub repos without permanently registering them in Customizations. Use when
  a task matches a specialized domain not in your active skills, or when
  managing a large skill library without bloating context.
---

# On-Demand Skill Loader

Keep your active Customizations lean while still having instant access to a
large library of dormant skills stored in cold-storage vaults (such as
`catalog/`, `~/.gemini/skill-vault/`, or cloned community skill repos).

## How It Works

Instead of registering dozens of skills in `~/.gemini/config/skills.json` (which
injects every skill's name and description into every conversation), store
dormant skills outside active discovery roots and load them **only when needed**.

## Commands (Cross-Platform Python Stdlib)

### 1. Search Dormant Skills

```bash
python skills/skill-loader/scripts/skill_loader.py search "<keywords>"
```

Pass `--vault <path>` (repeatable) to include extra directories (such as a
cloned community repo). By default, searches `<repo>/catalog` and
`~/.gemini/skill-vault`.

### 2. Load a Skill On Demand (Zero Context Bloat)

```bash
python skills/skill-loader/scripts/skill_loader.py load <skill-name>
```

Prints the skill's `SKILL.md` instructions and lists any bundled `scripts/` or
`references/` so you can follow them immediately for the current task without
modifying `~/.gemini/config/skills.json`.

### 3. Temporarily Activate / Deactivate in `skills.json` (Optional)

If a task spans multiple sessions and you want Antigravity to auto-discover the
skill temporarily:

```bash
python skills/skill-loader/scripts/skill_loader.py activate <skill-name> --vault <vault_dir>
python skills/skill-loader/scripts/skill_loader.py deactivate <skill-name> --vault <vault_dir>
```

`activate` adds the skill to `include_only` for that vault entry in
`~/.gemini/config/skills.json`; `deactivate` removes it cleanly.
