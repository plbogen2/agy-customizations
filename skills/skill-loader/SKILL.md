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
large library of dormant skills stored in cold-storage vaults (`catalog/`,
`~/.gemini/skill-vault/`, or persisted repos in `~/.gemini/config/skill_vaults.json`).

## Option A: Native MCP Server (Recommended)

`skill_loader_mcp.py` is a zero-dependency Python 3.10+ stdio MCP server
exposing `search_skills`, `load_skill`, `read_skill_file`, and `list_vaults`.

Add to `~/.gemini/config/mcp_config.json` (use `python` on Windows or `python3`
on Linux/macOS):

```json
{
  "mcpServers": {
    "agy-skill-loader": {
      "command": "python",
      "args": ["/path/to/agy-customizations/skills/skill-loader/scripts/skill_loader_mcp.py"]
    }
  }
}
```

## Option B: Cross-Platform CLI

### 1. Manage & Sync Cold-Storage Vaults (Including GitHub Repos)

```bash
# Clone or update any GitHub skill repo into ~/.gemini/skill-vault/github/
python skills/skill-loader/scripts/skill_loader.py sync-gh OrcaSlicer/orcaslicer-mcp-skills
python skills/skill-loader/scripts/skill_loader.py sync-all

# Or register a local directory manually
python skills/skill-loader/scripts/skill_loader.py add-vault /path/to/cloned-skills-repo
python skills/skill-loader/scripts/skill_loader.py list-vaults
```

### 2. Search Dormant Skills (BM25 + Token Estimates)

```bash
python skills/skill-loader/scripts/skill_loader.py search "openscad 3d"
```

Uses mtime-validated index caching and multi-signal BM25 ranking (OR semantics
with field boosts on `name` and `tags`).

### 3. Load a Skill or Bundled Resource On Demand

```bash
python skills/skill-loader/scripts/skill_loader.py load <skill-name>
python skills/skill-loader/scripts/skill_loader.py read-file <skill-name> references/guide.md
```

### 4. Temporarily Activate / Deactivate in `skills.json`

```bash
python skills/skill-loader/scripts/skill_loader.py activate <skill-name> --vault-dir <vault_dir>
python skills/skill-loader/scripts/skill_loader.py deactivate <skill-name> --vault-dir <vault_dir>
```
