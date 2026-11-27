"""Unit tests for scripts/bootstrap.py."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

MODULE_PATH = (
    Path(__file__).resolve().parent.parent / "scripts" / "bootstrap.py"
)
SPEC = importlib.util.spec_from_file_location("bootstrap", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
bootstrap = importlib.util.module_from_spec(SPEC)
sys.modules["bootstrap"] = bootstrap
SPEC.loader.exec_module(bootstrap)


class TestBootstrap(unittest.TestCase):
    """Test cross-platform config registration and rule syncing."""

    def _make_repo(self, base: Path) -> Path:
        repo = base / "agy-customizations"
        (repo / "skills").mkdir(parents=True)
        (repo / "plugins").mkdir(parents=True)
        (repo / "rules").mkdir(parents=True)
        (repo / "rules" / "GEMINI.md").write_text("# Global Rule\n", encoding="utf-8")
        mcp_dir = repo / "skills" / "skill-loader" / "scripts"
        mcp_dir.mkdir(parents=True)
        (mcp_dir / "skill_loader_mcp.py").write_text("# mcp\n", encoding="utf-8")
        return repo

    def test_format_entry_path_inside_and_outside_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home = base / "home"
            inside = home / "code" / "agy" / "skills"
            inside.mkdir(parents=True)
            outside = base / "other" / "skills"
            outside.mkdir(parents=True)

            self.assertEqual(
                bootstrap.format_entry_path(inside, home),
                "~/code/agy/skills",
            )
            self.assertEqual(
                bootstrap.format_entry_path(outside, home),
                outside.resolve().as_posix(),
            )

    def test_upsert_preserves_existing_entries_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "skills.json"
            cfg.write_text(
                json.dumps({"entries": [{"path": "~/existing-skills"}]}),
                encoding="utf-8",
            )

            changed = bootstrap.upsert_entry(cfg, "~/repo/skills")
            self.assertTrue(changed)
            data = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertEqual(
                [e["path"] for e in data["entries"]],
                ["~/existing-skills", "~/repo/skills"],
            )

            changed_again = bootstrap.upsert_entry(cfg, "~/repo/skills")
            self.assertFalse(changed_again)

    def test_upsert_handles_empty_and_invalid_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "empty.json"
            cfg.write_text("   ", encoding="utf-8")
            self.assertTrue(bootstrap.upsert_entry(cfg, "~/skills", dry_run=True))

            cfg_no_entries = Path(tmp) / "no_entries.json"
            cfg_no_entries.write_text("{}", encoding="utf-8")
            self.assertTrue(bootstrap.upsert_entry(cfg_no_entries, "~/skills"))
            self.assertEqual(
                json.loads(cfg_no_entries.read_text(encoding="utf-8"))["entries"],
                [{"path": "~/skills"}],
            )

            bad = Path(tmp) / "bad.json"
            bad.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                bootstrap.load_json_config(bad)

            bad_entries = Path(tmp) / "bad_entries.json"
            bad_entries.write_text('{"entries": "nope"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                bootstrap.upsert_entry(bad_entries, "~/skills")

    def test_sync_global_rule_copy_fallback_and_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = self._make_repo(base)
            home = base / "home"
            dest = home / ".gemini" / "GEMINI.md"
            dest.parent.mkdir(parents=True)
            dest.write_text("# Old Rule\n", encoding="utf-8")

            with mock.patch("bootstrap.os.symlink", side_effect=OSError("no priv")):
                status = bootstrap.sync_global_rule(
                    repo / "rules" / "GEMINI.md", dest
                )
            self.assertEqual(status, "copied")
            self.assertEqual(dest.read_text(encoding="utf-8"), "# Global Rule\n")
            self.assertTrue(dest.with_suffix(".md.bak").exists())

            with self.assertRaises(FileNotFoundError):
                bootstrap.sync_global_rule(base / "missing.md", dest)

    def test_sync_global_rule_symlink_success_and_already_linked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = self._make_repo(base)
            src = repo / "rules" / "GEMINI.md"
            dest = base / "home" / ".gemini" / "GEMINI.md"

            with mock.patch("bootstrap.os.symlink") as mock_sym:
                status = bootstrap.sync_global_rule(src, dest)
            self.assertEqual(status, "linked")
            mock_sym.assert_called_once()

            with (
                mock.patch.object(Path, "is_symlink", return_value=True),
                mock.patch.object(Path, "resolve", return_value=src.resolve()),
            ):
                status2 = bootstrap.sync_global_rule(src, dest)
            self.assertEqual(status2, "already-linked")

            with (
                mock.patch.object(Path, "is_symlink", return_value=True),
                mock.patch.object(Path, "resolve", side_effect=[OSError("broken"), src.resolve()]),
                mock.patch.object(Path, "unlink") as mock_unlink,
                mock.patch("bootstrap.os.symlink"),
            ):
                status3 = bootstrap.sync_global_rule(src, dest)
            self.assertEqual(status3, "linked")
            mock_unlink.assert_called_once()

    def test_cli_dry_run_and_copy_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = self._make_repo(base)
            home = base / "home"
            home.mkdir()

            dry_out = io.StringIO()
            with redirect_stdout(dry_out):
                rc = bootstrap.main(
                    ["--repo-root", str(repo), "--home", str(home), "--dry-run"]
                )
            self.assertEqual(rc, 0)
            self.assertIn("[DRY RUN]", dry_out.getvalue())
            self.assertFalse((home / ".gemini" / "config" / "skills.json").exists())

            out = io.StringIO()
            with redirect_stdout(out):
                rc = bootstrap.main(
                    ["--repo-root", str(repo), "--home", str(home), "--copy-rule"]
                )
            self.assertEqual(rc, 0)
            self.assertIn("copied", out.getvalue())
            self.assertTrue((home / ".gemini" / "config" / "skills.json").exists())
            self.assertTrue((home / ".gemini" / "config" / "plugins.json").exists())
            self.assertTrue((home / ".gemini" / "config" / "mcp_config.json").exists())
            self.assertTrue((home / ".gemini" / "GEMINI.md").exists())

            # Re-running is idempotent and preserves existing mcpServers
            mcp_path = home / ".gemini" / "config" / "mcp_config.json"
            mcp_data = json.loads(mcp_path.read_text(encoding="utf-8"))
            self.assertIn("agy-skill-loader", mcp_data["mcpServers"])
            self.assertFalse(bootstrap.upsert_mcp_server(mcp_path, repo))


if __name__ == "__main__":
    unittest.main()
