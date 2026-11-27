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
    """Test frontmatter parsing, vault discovery, and keyword search."""

    def test_parse_frontmatter_folded_and_missing(self) -> None:
        md = (
            "---\n"
            "name: openscad-helper\n"
            "description: >-\n"
            "  Build and validate OpenSCAD\n"
            "  parametric 3D models.\n"
            "---\n\n# Body\n"
        )
        meta = skill_loader.parse_frontmatter(md)
        self.assertEqual(meta["name"], "openscad-helper")
        self.assertEqual(
            meta["description"], "Build and validate OpenSCAD parametric 3D models."
        )
        self.assertEqual(skill_loader.parse_frontmatter("# No frontmatter"), {})

    def test_discover_search_and_load(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vault = base / "catalog"
            s1 = vault / "openscad-cad"
            (s1 / "scripts").mkdir(parents=True)
            (s1 / "SKILL.md").write_text(
                "---\nname: openscad-cad\ndescription: Parametric 3D CAD\n---\nUse OpenSCAD.\n",
                encoding="utf-8",
            )
            (s1 / "scripts" / "render.py").write_text("print('ok')\n", encoding="utf-8")

            s2 = vault / "pdf-tools"
            s2.mkdir(parents=True)
            (s2 / "SKILL.md").write_text(
                "---\nname: pdf-tools\ndescription: Merge and split PDFs\n---\nUse pypdf.\n",
                encoding="utf-8",
            )

            # Ignored dir should be skipped
            ignored = vault / ".git" / "fake"
            ignored.mkdir(parents=True)
            (ignored / "SKILL.md").write_text("---\nname: bad\n---\n", encoding="utf-8")

            entries = skill_loader.discover_skills([vault, base / "missing"])
            self.assertEqual([e.name for e in entries], ["openscad-cad", "pdf-tools"])

            all_matches = skill_loader.search_skills(entries, "")
            self.assertEqual(len(all_matches), 2)

            cad_matches = skill_loader.search_skills(entries, "openscad 3d")
            self.assertEqual([m.name for m in cad_matches], ["openscad-cad"])

            entry, content, bundled = skill_loader.load_skill_content(
                entries, "openscad-cad"
            )
            self.assertEqual(entry.name, "openscad-cad")
            self.assertIn("Use OpenSCAD.", content)
            self.assertEqual(bundled, ["scripts/render.py"])

            with self.assertRaises(KeyError):
                skill_loader.load_skill_content(entries, "nonexistent")


class TestActivationAndCli(unittest.TestCase):
    """Test skills.json include_only toggling and CLI subcommands."""

    def test_activate_and_deactivate_include_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home = base / "home"
            vault = home / "vault"
            vault.mkdir(parents=True)
            outside = base / "outside-vault"
            outside.mkdir()
            skills_json = home / ".gemini" / "config" / "skills.json"

            # Activate inside home
            self.assertTrue(
                skill_loader.toggle_skill_activation(
                    skills_json, vault, "openscad-cad", activate=True, home=home
                )
            )
            # Idempotent re-activate
            self.assertFalse(
                skill_loader.toggle_skill_activation(
                    skills_json, vault, "openscad-cad", activate=True, home=home
                )
            )
            data = json.loads(skills_json.read_text(encoding="utf-8"))
            self.assertEqual(
                data["entries"],
                [{"path": "~/vault", "include_only": ["openscad-cad"]}],
            )

            # Deactivate removes entry when include_only becomes empty
            self.assertTrue(
                skill_loader.toggle_skill_activation(
                    skills_json, vault, "openscad-cad", activate=False, home=home
                )
            )
            data_after = json.loads(skills_json.read_text(encoding="utf-8"))
            self.assertEqual(data_after["entries"], [])

            # Deactivate on missing entry returns False
            self.assertFalse(
                skill_loader.toggle_skill_activation(
                    skills_json, outside, "nope", activate=False, home=home
                )
            )

    def test_cli_search_load_and_activate(self) -> None:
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

            out_search = io.StringIO()
            with redirect_stdout(out_search):
                rc = skill_loader.main(
                    ["--vault", str(vault), "--home", str(home), "search", "helpful"]
                )
            self.assertEqual(rc, 0)
            self.assertIn("my-skill", out_search.getvalue())

            out_json = io.StringIO()
            with redirect_stdout(out_json):
                rc_j = skill_loader.main(
                    ["--vault", str(vault), "--home", str(home), "search", "--json"]
                )
            self.assertEqual(rc_j, 0)
            self.assertEqual(len(json.loads(out_json.getvalue())), 1)

            out_none = io.StringIO()
            with redirect_stdout(out_none):
                skill_loader.main(
                    ["--vault", str(vault), "search", "zzzzz"]
                )
            self.assertIn("No matching skills found.", out_none.getvalue())

            out_load = io.StringIO()
            with redirect_stdout(out_load):
                rc_l = skill_loader.main(
                    ["--vault", str(vault), "load", "my-skill"]
                )
            self.assertEqual(rc_l, 0)
            self.assertIn("Bundled files: refs/guide.md", out_load.getvalue())
            self.assertIn("Steps here.", out_load.getvalue())

            err_load = io.StringIO()
            with redirect_stderr(err_load):
                rc_err = skill_loader.main(
                    ["--vault", str(vault), "load", "missing"]
                )
            self.assertEqual(rc_err, 2)

            out_act = io.StringIO()
            with redirect_stdout(out_act):
                rc_a = skill_loader.main(
                    [
                        "--home",
                        str(home),
                        "activate",
                        "my-skill",
                        "--vault-dir",
                        str(vault),
                    ]
                )
            self.assertEqual(rc_a, 0)
            self.assertIn("activated", out_act.getvalue())


if __name__ == "__main__":
    unittest.main()
