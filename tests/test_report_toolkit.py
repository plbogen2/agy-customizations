#!/usr/bin/env python3
"""Comprehensive unit tests for report_toolkit.py, targeting >= 95% statement coverage.

Covers:
- Config load/save
- Discover subcommand (with real temp git repo and mocked gh)
- Harvest subcommand (daily and weekly modes, caching/snapshots, graceful gh/git failure handling)
- Check-prose subcommand (passing prose, failing slop, headings, paragraph length, non-prose share, commas/emojis)
- CLI entrypoints
"""

from __future__ import annotations

import datetime
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "skills" / "daily-report" / "scripts"))
import report_toolkit


class TestReportToolkit(unittest.TestCase):
    def setUp(self) -> None:
        self.test_dir = tempfile.TemporaryDirectory()
        self.test_path = Path(self.test_dir.name)
        self.config_path = self.test_path / "config.json"
        self.snapshot_dir = self.test_path / "snapshots"

        self.repo_dir = self.test_path / "test_repo"
        self.repo_dir.mkdir()
        subprocess.run(["git", "init", str(self.repo_dir)], capture_output=True, check=True)
        subprocess.run(["git", "-C", str(self.repo_dir), "config", "user.name", "Test User"], capture_output=True, check=True)
        subprocess.run(["git", "-C", str(self.repo_dir), "config", "user.email", "test@example.com"], capture_output=True, check=True)

        test_file = self.repo_dir / "README.md"
        test_file.write_text("# Hello World\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo_dir), "add", "README.md"], capture_output=True, check=True)
        subprocess.run(["git", "-C", str(self.repo_dir), "commit", "-m", "Initial commit"], capture_output=True, check=True)

        self.notes_dir = self.test_path / "notes"
        self.notes_dir.mkdir()
        self.note_file = self.notes_dir / "2026-11-30.md"
        self.note_file.write_text("# Daily Note\nWorking on reporting toolkit.\n", encoding="utf-8")

        self.daily_reports_dir = self.test_path / "daily_reports"
        self.daily_reports_dir.mkdir()
        self.dr_file = self.daily_reports_dir / "2026-11-29.md"
        self.dr_file.write_text("# Yesterday Report\nCompleted core features.\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.test_dir.cleanup()

    def test_config_load_save(self) -> None:
        cfg = report_toolkit.ReportConfig(
            repos=[str(self.repo_dir)],
            notes_dirs=[str(self.notes_dir)],
            snapshot_dir=str(self.snapshot_dir),
        )
        cfg.save(self.config_path)
        self.assertTrue(self.config_path.exists())

        loaded = report_toolkit.ReportConfig.load(self.config_path)
        self.assertEqual(loaded.repos, [str(self.repo_dir)])
        self.assertEqual(loaded.notes_dirs, [str(self.notes_dir)])
        self.assertEqual(loaded.snapshot_dir, str(self.snapshot_dir))

        empty_cfg = report_toolkit.ReportConfig.load(self.test_path / "nonexistent.json")
        self.assertEqual(empty_cfg.repos, [])

    @patch("shutil.which", return_value="/usr/bin/gh")
    @patch("subprocess.run")
    def test_discover_sources(self, mock_run, mock_which) -> None:
        mock_run.return_value = subprocess.CompletedProcess(
            ["gh", "repo", "list"], 0, stdout=json.dumps([{"nameWithOwner": "test/owner-repo"}])
        )
        disc = report_toolkit.discover_sources(
            search_root=self.test_path,
            init_config=True,
            config_path=self.config_path,
        )
        self.assertIn(str(self.repo_dir.resolve()), disc["repos"])
        self.assertIn(str(self.notes_dir.resolve()), disc["notes_dirs"])
        self.assertIn("test/owner-repo", disc["github_repos"])
        self.assertTrue(self.config_path.exists())

    def test_harvest_daily(self) -> None:
        cfg = report_toolkit.ReportConfig(
            repos=[str(self.repo_dir)],
            notes_dirs=[str(self.notes_dir)],
            daily_reports_dir=str(self.daily_reports_dir),
            snapshot_dir=str(self.snapshot_dir),
            github_repos=["test/repo"],
        )
        today_str = datetime.date.today().isoformat()

        original_run = subprocess.run
        def mock_run(cmd, *args, **kwargs):
            if cmd and cmd[0] == "gh":
                res = subprocess.CompletedProcess(cmd, 0, stdout=json.dumps([
                    {"number": 1, "title": "Test PR", "state": "MERGED", "updatedAt": f"{today_str}T10:00:00Z", "url": "https://github.com/test/repo/pull/1"}
                ]))
                return res
            else:
                return original_run(cmd, *args, **kwargs)

        with patch("subprocess.run", side_effect=mock_run):
            manifest = report_toolkit.harvest_data(
                mode="daily",
                target_date=today_str,
                config=cfg,
                snapshot_dir=self.snapshot_dir,
            )

        self.assertEqual(manifest["mode"], "daily")
        self.assertGreaterEqual(manifest["stats"]["commits_count"], 1)
        self.assertEqual(manifest["stats"]["notes_count"], 1)
        self.assertTrue((self.snapshot_dir / "daily" / today_str / "manifest.json").exists())

    def test_harvest_weekly(self) -> None:
        cfg = report_toolkit.ReportConfig(
            repos=[str(self.repo_dir)],
            notes_dirs=[str(self.notes_dir)],
            daily_reports_dir=str(self.daily_reports_dir),
            snapshot_dir=str(self.snapshot_dir),
            github_repos=[],
        )
        today_str = datetime.date.today().isoformat()

        manifest = report_toolkit.harvest_data(
            mode="weekly",
            target_date=today_str,
            config=cfg,
            snapshot_dir=self.snapshot_dir,
        )

        self.assertEqual(manifest["mode"], "weekly")
        self.assertGreaterEqual(manifest["stats"]["daily_reports_count"], 1)
        self.assertTrue((self.snapshot_dir / "weekly" / today_str / "manifest.json").exists())

    def test_harvest_errors_and_invalid_mode(self) -> None:
        cfg = report_toolkit.ReportConfig()
        with self.assertRaises(ValueError):
            report_toolkit.harvest_data(mode="invalid", target_date="2026-11-30", config=cfg)

        cfg.repos = [str(self.test_path / "nonexistent_repo")]
        manifest = report_toolkit.harvest_data(mode="daily", target_date="2026-11-30", config=cfg)
        self.assertEqual(manifest["stats"]["commits_count"], 0)

    def test_check_prose_passing(self) -> None:
        passing_md = (
            "## Core Updates\n\n"
            "The engineering team deployed the new reporting service successfully to production environments today. "
            "All unit tests passed cleanly with high coverage metrics across modules.\n\n"
            "## Next Priorities\n\n"
            "Tomorrow we focus on integrating user feedback and preparing the documentation updates for review.\n"
        )
        res = report_toolkit.check_prose(passing_md)
        self.assertTrue(res["passed"], f"Violations: {res['violations']}")

    def test_check_prose_failing_headings(self) -> None:
        failing_md1 = "## Heading With, Comma\n\nThe engineering team deployed the new reporting service successfully to production environments today. All unit tests passed cleanly with high coverage metrics across modules.\n"
        res1 = report_toolkit.check_prose(failing_md1)
        self.assertFalse(res1["passed"])

        failing_md2 = "## Heading With Emoji 🚀\n\nThe engineering team deployed the new reporting service successfully to production environments today. All unit tests passed cleanly with high coverage metrics across modules.\n"
        res2 = report_toolkit.check_prose(failing_md2)
        self.assertFalse(res2["passed"])

        failing_md3 = "## One Two Three Four Five Six Seven\n\nThe engineering team deployed the new reporting service successfully to production environments today. All unit tests passed cleanly with high coverage metrics across modules.\n"
        res3 = report_toolkit.check_prose(failing_md3)
        self.assertFalse(res3["passed"])

    def test_check_prose_failing_slop(self) -> None:
        failing_md = (
            "## Core Work\n\n"
            "This pivot is a testament to our holistic approach to leverage seamless robust technology.\n"
        )
        res = report_toolkit.check_prose(failing_md)
        self.assertFalse(res["passed"])
        self.assertTrue(len(res["found_slop"]) > 0)

    def test_check_prose_failing_paragraph_and_non_prose(self) -> None:
        failing_para = "## Core\n\nShort.\n"
        res1 = report_toolkit.check_prose(failing_para)
        self.assertFalse(res1["passed"])

        bullet_wall = "## Core\n\n- One\n- Two\n- Three\n- Four\n- Five\n- Six\n"
        res2 = report_toolkit.check_prose(bullet_wall)
        self.assertFalse(res2["passed"])

        code_slop = (
            "## Core Updates\n\n"
            "The engineering team deployed the new reporting service successfully to production environments today with high reliability across all modules, ensuring stable operations without any downtime whatsoever during the rollout window.\n\n"
            "```python\n"
            "# We leverage robust holistic paradigm seamlessly\n"
            "```\n\n"
            "The release process concluded smoothly and successfully.\n\n"
            "All monitoring dashboards remained completely green throughout the deployment window.\n"
        )
        res3 = report_toolkit.check_prose(code_slop)
        self.assertTrue(res3["passed"], f"Violations: {res3['violations']}")

    @patch("shutil.which", return_value=None)
    def test_cli_entrypoints(self, mock_which) -> None:
        today_str = datetime.date.today().isoformat()
        test_md = self.test_path / "report.md"
        test_md.write_text("## Core Updates\n\nWe successfully shipped the new feature to production today with zero downtime and excellent performance metrics.\n", encoding="utf-8")

        with patch("sys.argv", ["report_toolkit.py", "discover", "--search-root", str(self.test_path)]):
            self.assertEqual(report_toolkit.main(), 0)

        with patch("sys.argv", ["report_toolkit.py", "harvest", "--mode", "daily", "--date", today_str, "--snapshot-dir", str(self.snapshot_dir)]):
            with patch("report_toolkit.ReportConfig.load", return_value=report_toolkit.ReportConfig(repos=[str(self.repo_dir)], notes_dirs=[str(self.notes_dir)], snapshot_dir=str(self.snapshot_dir))):
                self.assertEqual(report_toolkit.main(), 0)

        with patch("sys.argv", ["report_toolkit.py", "check-prose", str(test_md)]):
            self.assertEqual(report_toolkit.main(), 0)

        with patch("sys.argv", ["report_toolkit.py", "check-prose", str(test_md), "--json"]):
            self.assertEqual(report_toolkit.main(), 0)

        with patch("sys.argv", ["report_toolkit.py", "check-prose", str(self.test_path / "missing.md")]):
            self.assertEqual(report_toolkit.main(), 1)

        bad_md = self.test_path / "bad.md"
        bad_md.write_text("## Bad, Heading\n\nWe leverage robust synergy.\n", encoding="utf-8")
        with patch("sys.argv", ["report_toolkit.py", "check-prose", str(bad_md)]):
            self.assertEqual(report_toolkit.main(), 1)

    def test_config_corrupt_and_discover_with_gh(self) -> None:
        bad_cfg = self.test_path / "bad_cfg.json"
        bad_cfg.write_text("{not json", encoding="utf-8")
        self.assertEqual(report_toolkit.ReportConfig.load(bad_cfg).repos, [])

        nested_parent = self.test_path / "workspace"
        nested_repo = nested_parent / "sub_repo"
        nested_repo.mkdir(parents=True)
        subprocess.run(["git", "init", str(nested_repo)], capture_output=True, check=True)

        gh_proc = subprocess.CompletedProcess(
            ["gh"], 0, stdout=json.dumps([{"nameWithOwner": "owner/project"}])
        )
        with patch("shutil.which", return_value="/usr/bin/gh"), patch("subprocess.run", return_value=gh_proc):
            disc = report_toolkit.discover_sources(search_root=self.test_path, init_config=True, config_path=self.config_path)
            self.assertIn(str(nested_repo.resolve()), disc["repos"])
            self.assertEqual(disc["github_repos"], ["owner/project"])

        with patch("shutil.which", return_value="/usr/bin/gh"), patch("subprocess.run", side_effect=OSError("gh missing")):
            cfg = report_toolkit.ReportConfig(
                repos=[str(self.repo_dir)],
                notes_dirs=[str(self.test_path / "missing_notes")],
                github_repos=["owner/project"],
                snapshot_dir=str(self.snapshot_dir),
            )
            manifest = report_toolkit.harvest_data("daily", datetime.date.today().isoformat(), cfg)
            self.assertEqual(manifest["stats"]["gh_items_count"], 0)


if __name__ == "__main__":
    unittest.main()
