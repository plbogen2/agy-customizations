"""Unit tests for skills/skill-loader/scripts/skill_loader.py."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

MODULE_PATH = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "skill-loader"
    / "scripts"
    / "skill_loader.py"
)
SPEC = importlib.util.spec_from_file_location("skill_loader", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
skill_loader = importlib.util.module_from_spec(SPEC)
sys.modules["skill_loader"] = skill_loader
SPEC.loader.exec_module(skill_loader)


class TestFrontmatterAndDiscovery(unittest.TestCase):
    """Test frontmatter parsing, cache, vault discovery, and BM25 search."""

    def test_parse_frontmatter_folded_and_missing(self) -> None:
        md = (
            "---\n"
            "name: openscad-helper\n"
            "tags: cad, 3d-printing\n"
            "description: >-\n"
            "  Build and validate OpenSCAD\n"
            "  parametric 3D models.\n"
            "---\n\n# Body\n"
        )
        meta = skill_loader.parse_frontmatter(md)
        self.assertEqual(meta["name"], "openscad-helper")
        self.assertEqual(meta["tags"], "cad, 3d-printing")
        self.assertEqual(
            meta["description"], "Build and validate OpenSCAD parametric 3D models."
        )
        self.assertEqual(skill_loader.parse_frontmatter("# No frontmatter"), {})

    def test_discover_cache_bm25_and_read_resource(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vault = base / "catalog"
            s1 = vault / "openscad-cad"
            (s1 / "scripts").mkdir(parents=True)
            (s1 / "SKILL.md").write_text(
                "---\nname: openscad-cad\ntags: cad stl\ndescription: Parametric 3D CAD\n---\nUse OpenSCAD.\n",
                encoding="utf-8",
            )
            (s1 / "scripts" / "render.py").write_text("print('ok')\n", encoding="utf-8")

            s2 = vault / "pdf-tools"
            s2.mkdir(parents=True)
            (s2 / "SKILL.md").write_text(
                "---\nname: pdf-tools\ndescription: Merge and split PDFs\n---\nUse pypdf.\n",
                encoding="utf-8",
            )

            cache_file = base / "cache.json"
            entries = skill_loader.discover_skills([vault, base / "missing"], cache_path=cache_file)
            self.assertEqual([e.name for e in entries], ["openscad-cad", "pdf-tools"])
            self.assertTrue(all(e.tokens_est >= 1 for e in entries))
            self.assertTrue(cache_file.exists())

            # Cache hit
            cached_entries = skill_loader.discover_skills([vault], cache_path=cache_file)
            self.assertEqual(len(cached_entries), 2)

            # Corrupt cache falls back cleanly
            cache_file.write_text("{bad json", encoding="utf-8")
            rebuilt = skill_loader.discover_skills([vault], cache_path=cache_file)
            self.assertEqual(len(rebuilt), 2)

            # BM25 OR-semantics + name boost
            cad_matches = skill_loader.search_skills(entries, "openscad printer")
            self.assertEqual([m.name for m in cad_matches], ["openscad-cad"])
            self.assertEqual(skill_loader.search_skills([], "openscad"), [])

            # Load & read_skill_resource
            entry, content, bundled = skill_loader.load_skill_content(entries, "openscad-cad")
            self.assertEqual(entry.name, "openscad-cad")
            self.assertIn("Use OpenSCAD.", content)
            self.assertEqual(bundled, ["scripts/render.py"])
            self.assertEqual(
                skill_loader.read_skill_resource(entries, "openscad-cad", "scripts/render.py"),
                "print('ok')\n",
            )

            with self.assertRaises(ValueError):
                skill_loader.read_skill_resource(entries, "openscad-cad", "../pdf-tools/SKILL.md")
            with self.assertRaises(FileNotFoundError):
                skill_loader.read_skill_resource(entries, "openscad-cad", "missing.txt")
            with self.assertRaises(KeyError):
                skill_loader.read_skill_content_missing = skill_loader.load_skill_content(entries, "nope")


class TestVaultConfigActivationAndCli(unittest.TestCase):
    """Test skill_vaults.json, skills.json toggling, and CLI."""

    def test_vault_config_and_activation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home = base / "home"
            vault = home / "vault"
            vault.mkdir(parents=True)
            vaults_cfg = home / ".gemini" / "config" / "skill_vaults.json"

            self.assertTrue(skill_loader.save_vault_config(vaults_cfg, vault, add=True, home=home))
            self.assertFalse(skill_loader.save_vault_config(vaults_cfg, vault, add=True, home=home))
            loaded = skill_loader.load_configured_vaults(base / "repo", home)
            self.assertIn(vault, [p.expanduser() for p in loaded])
            self.assertTrue(skill_loader.save_vault_config(vaults_cfg, vault, add=False, home=home))
            self.assertFalse(skill_loader.save_vault_config(vaults_cfg, vault, add=False, home=home))

            skills_json = home / ".gemini" / "config" / "skills.json"
            self.assertTrue(
                skill_loader.toggle_skill_activation(skills_json, vault, "s1", activate=True, home=home)
            )
            self.assertFalse(
                skill_loader.toggle_skill_activation(skills_json, vault, "s1", activate=True, home=home)
            )
            self.assertTrue(
                skill_loader.toggle_skill_activation(skills_json, vault, "s1", activate=False, home=home)
            )
            self.assertFalse(
                skill_loader.toggle_skill_activation(skills_json, vault, "s1", activate=False, home=home)
            )

    def test_cli_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home = base / "home"
            vault = home / "vault"
            s1 = vault / "my-skill"
            (s1 / "refs").mkdir(parents=True)
            (s1 / "SKILL.md").write_text(
                "---\nname: my-skill\ndescription: Helpful tool\n---\nSteps here.\n",
                encoding="utf-8",
            )
            (s1 / "refs" / "guide.md").write_text("Guide\n", encoding="utf-8")

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(skill_loader.main(["--home", str(home), "add-vault", str(vault)]), 0)
                self.assertEqual(skill_loader.main(["--home", str(home), "list-vaults"]), 0)
                self.assertEqual(skill_loader.main(["--home", str(home), "--no-cache", "search", "helpful"]), 0)
                self.assertEqual(skill_loader.main(["--home", str(home), "--no-cache", "search", "--json"]), 0)
                self.assertEqual(skill_loader.main(["--home", str(home), "--no-cache", "search", "zzzzz"]), 0)
                self.assertEqual(skill_loader.main(["--home", str(home), "--no-cache", "load", "my-skill"]), 0)
                self.assertEqual(
                    skill_loader.main(["--home", str(home), "--no-cache", "read-file", "my-skill", "refs/guide.md"]),
                    0,
                )
                self.assertEqual(
                    skill_loader.main(["--home", str(home), "activate", "my-skill", "--vault-dir", str(vault)]),
                    0,
                )
            self.assertIn("Guide", out.getvalue())

            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(skill_loader.main(["--home", str(home), "--no-cache", "load", "missing"]), 2)
                self.assertEqual(
                    skill_loader.main(["--home", str(home), "--no-cache", "read-file", "my-skill", "../nope"]),
                    2,
                )

    def test_sync_github_repo_and_sync_all(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()

            self.assertEqual(skill_loader.sync_all_github_repos(home), [])

            with self.assertRaises(ValueError):
                skill_loader.sync_github_repo("https://bad/url/extra", home)

            with mock.patch("skill_loader.subprocess.run") as mock_run:
                action, dest = skill_loader.sync_github_repo(
                    "OrcaSlicer/orcaslicer-mcp-skills", home
                )
            self.assertEqual(action, "cloned")
            self.assertTrue(mock_run.called)
            self.assertEqual(dest.name, "OrcaSlicer__orcaslicer-mcp-skills")

            # Simulate existing .git for update + sync_all
            (dest / ".git").mkdir(parents=True)
            with mock.patch("skill_loader.subprocess.run"):
                action2, _ = skill_loader.sync_github_repo(
                    "OrcaSlicer/orcaslicer-mcp-skills", home
                )
                self.assertEqual(action2, "updated")
                all_res = skill_loader.sync_all_github_repos(home)
                self.assertEqual(len(all_res), 1)

            out = io.StringIO()
            with mock.patch("skill_loader.subprocess.run"), redirect_stdout(out):
                self.assertEqual(
                    skill_loader.main(
                        ["--home", str(home), "sync-gh", "ModelRift/openscad-skill"]
                    ),
                    0,
                )
                self.assertEqual(
                    skill_loader.main(["--home", str(home), "sync-all"]), 0
                )
            self.assertIn("cloned ModelRift/openscad-skill", out.getvalue())

            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(
                    skill_loader.main(["--home", str(home), "sync-gh", "bad_slug"]), 2
                )
            with (
                mock.patch(
                    "skill_loader.subprocess.run",
                    side_effect=skill_loader.subprocess.CalledProcessError(1, "git"),
                ),
                redirect_stderr(err),
            ):
                self.assertEqual(
                    skill_loader.main(["--home", str(home), "sync-all"]), 2
                )


if __name__ == "__main__":
    unittest.main()
