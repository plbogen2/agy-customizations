"""Unit tests for skills/corp-export/scripts/scan_and_export.py."""

from __future__ import annotations

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

MODULE_PATH = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "corp-export"
    / "scripts"
    / "scan_and_export.py"
)
SPEC = importlib.util.spec_from_file_location("scan_and_export", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
scan_and_export = importlib.util.module_from_spec(SPEC)
import sys

sys.modules["scan_and_export"] = scan_and_export
SPEC.loader.exec_module(scan_and_export)


class TestScannerRules(unittest.TestCase):
    """Test sensitivity, secret, and portability detection."""

    def test_detects_high_severity_corp_and_secrets(self) -> None:
        sample = "\n".join(
            [
                "url = 'https://critique.corp.google.com/cl/123456'",
                "owner = 'alice@google.com'",
                "root = '/google/src/cloud/alice/ws/google3'",
                "key = 'AIzaSyDummyKeyValue1234567890abcd'",
                "gh = 'ghp_1234567890abcdef1234567890abcdef1234'",
                "api_key = 'super_secret_token_value_12345'",
                "-----BEGIN RSA PRIVATE KEY-----",
            ]
        )
        findings = scan_and_export.scan_text(sample, "test.py")
        rule_ids = {f.rule_id for f in findings}
        self.assertIn("corp-domain", rule_ids)
        self.assertIn("corp-email", rule_ids)
        self.assertIn("corp-filesystem-path", rule_ids)
        self.assertIn("corp-internal-tooling", rule_ids)
        self.assertIn("secret-google-api-key", rule_ids)
        self.assertIn("secret-github-token", rule_ids)
        self.assertIn("secret-generic-assignment", rule_ids)
        self.assertIn("secret-private-key", rule_ids)
        self.assertTrue(scan_and_export.has_blocking_findings(findings))

        # Secrets must be redacted in snippets.
        for finding in findings:
            if finding.rule_id.startswith("secret-"):
                self.assertIn("<REDACTED>", finding.snippet)
                self.assertNotIn("AIzaSyDummy", finding.snippet)
                self.assertNotIn("ghp_12345", finding.snippet)

    def test_detects_medium_and_low_portability(self) -> None:
        sample = "\n".join(
            [
                "#!/usr/bin/env bash",
                "See go/my-team-doc and b/12345678 for piper details.",
                "cache = '/tmp/my_cache.json'",
            ]
        )
        findings = scan_and_export.scan_text(sample, "run.sh")
        rule_ids = {f.rule_id for f in findings}
        self.assertIn("portability-bash-shebang", rule_ids)
        self.assertIn("corp-shortlink", rule_ids)
        self.assertIn("corp-infra-term", rule_ids)
        self.assertIn("portability-tmp-path", rule_ids)
        self.assertFalse(scan_and_export.has_blocking_findings(findings))

    def test_allow_rule_and_snippet_truncation(self) -> None:
        long_line = "path = '/google/src/head/depot/" + ("x" * 150) + "'"
        findings = scan_and_export.scan_text(long_line, "long.py")
        self.assertEqual(len(findings), 1)
        self.assertTrue(findings[0].snippet.endswith("..."))
        self.assertLessEqual(
            len(findings[0].snippet), scan_and_export.MAX_SNIPPET_LEN
        )

        skipped = scan_and_export.scan_text(
            long_line,
            "long.py",
            allowed_rules=frozenset({"corp-filesystem-path"}),
        )
        self.assertEqual(skipped, [])


class TestPathAndBinaryHelpers(unittest.TestCase):
    """Test ignored paths, binary detection, and directory scanning."""

    def test_ignored_and_binary_files_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "__pycache__").mkdir()
            (root / "__pycache__" / "mod.cpython-312.pyc").write_bytes(b"\x00\x01")
            (root / ".DS_Store").write_bytes(b"junk")
            (root / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            (root / "raw.bin").write_bytes(b"abc\x00def")
            (root / "SKILL.md").write_text("# Clean Skill\n", encoding="utf-8")

            self.assertTrue(scan_and_export.is_ignored_path(root / "__pycache__" / "a.py"))
            self.assertTrue(scan_and_export.is_ignored_path(root / ".DS_Store"))
            self.assertTrue(scan_and_export.is_ignored_path(root / "x.pyc"))
            self.assertTrue(scan_and_export.is_binary_file(root / "logo.png"))
            self.assertTrue(scan_and_export.is_binary_file(root / "raw.bin"))
            self.assertTrue(scan_and_export.is_binary_file(root / "missing.txt"))

            files = scan_and_export.iter_scannable_files(root)
            self.assertEqual(
                sorted(f.name for f in files), ["SKILL.md", "logo.png", "raw.bin"]
            )
            self.assertEqual(scan_and_export.scan_path(root), [])

    def test_single_file_and_missing_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            single = root / "note.md"
            single.write_text("See go/design-doc\n", encoding="utf-8")
            findings = scan_and_export.scan_path(single)
            self.assertEqual(len(findings), 1)

            with self.assertRaises(FileNotFoundError):
                scan_and_export.iter_scannable_files(root / "nonexistent")


class TestExportAndCli(unittest.TestCase):
    """Test export_customization and CLI subcommands."""

    def test_export_skill_directory_and_overwrite_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "my-skill"
            (src / "scripts").mkdir(parents=True)
            (src / "__pycache__").mkdir()
            (src / "__pycache__" / "x.pyc").write_bytes(b"\x00")
            (src / "SKILL.md").write_text("# My Skill\n", encoding="utf-8")
            (src / "scripts" / "helper.py").write_text("print('ok')\n", encoding="utf-8")

            repo = base / "repo"
            repo.mkdir()

            dest_dry, _, dry_files = scan_and_export.export_customization(
                src, repo, "skill", dry_run=True
            )
            self.assertFalse(dest_dry.exists())
            self.assertEqual(len(dry_files), 2)

            dest, findings, copied = scan_and_export.export_customization(
                src, repo, "skill"
            )
            self.assertEqual(findings, [])
            self.assertEqual(len(copied), 2)
            self.assertTrue((dest / "SKILL.md").exists())
            self.assertFalse((dest / "__pycache__").exists())

            with self.assertRaises(FileExistsError):
                scan_and_export.export_customization(src, repo, "skill")

            _, _, overwritten = scan_and_export.export_customization(
                src, repo, "skill", force=True
            )
            self.assertEqual(len(overwritten), 2)

    def test_export_single_file_and_blocked_high(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            repo.mkdir()

            rule_file = base / "GEMINI.md"
            rule_file.write_text("# Clean Rule\n", encoding="utf-8")
            dest, _, copied = scan_and_export.export_customization(
                rule_file, repo, "rule", name="GEMINI.md"
            )
            self.assertTrue(dest.exists())
            self.assertEqual(len(copied), 1)

            dirty = base / "dirty.md"
            dirty.write_text("Contact me@google.com\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                scan_and_export.export_customization(dirty, repo, "rule")

    def test_cli_scan_and_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            clean_dir = base / "clean-skill"
            clean_dir.mkdir()
            (clean_dir / "SKILL.md").write_text("# Clean\n", encoding="utf-8")
            repo = base / "repo"
            repo.mkdir()

            out = io.StringIO()
            with redirect_stdout(out):
                rc = scan_and_export.main(["scan", str(clean_dir)])
            self.assertEqual(rc, 0)
            self.assertIn("CLEAN: 0 findings.", out.getvalue())

            out_json = io.StringIO()
            (clean_dir / "notes.md").write_text("See go/my-doc\n", encoding="utf-8")
            with redirect_stdout(out_json):
                rc = scan_and_export.main(["scan", str(clean_dir), "--json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(out_json.getvalue())
            self.assertEqual(len(parsed), 1)

            out_exp = io.StringIO()
            with redirect_stdout(out_exp):
                rc = scan_and_export.main(
                    ["export", str(clean_dir), str(repo), "--kind", "skill"]
                )
            self.assertEqual(rc, 0)
            self.assertIn("Exported 2 file(s)", out_exp.getvalue())

            (clean_dir / "bad.txt").write_text("https://moma.corp.google.com\n", encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err):
                rc = scan_and_export.main(
                    ["export", str(clean_dir), str(repo), "--kind", "skill", "--force"]
                )
            self.assertEqual(rc, 2)
            self.assertIn("HIGH", err.getvalue())


if __name__ == "__main__":
    unittest.main()
