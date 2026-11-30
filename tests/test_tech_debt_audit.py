from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import importlib.util
spec = importlib.util.spec_from_file_location(
    "audit_tech_debt",
    str(Path(__file__).resolve().parent.parent / "skills" / "tech-debt-audit" / "scripts" / "audit_tech_debt.py")
)
audit_tech_debt = importlib.util.module_from_spec(spec)
sys.modules["audit_tech_debt"] = audit_tech_debt
spec.loader.exec_module(audit_tech_debt)

AuditSummary = audit_tech_debt.AuditSummary
FileMetrics = audit_tech_debt.FileMetrics
analyze_file = audit_tech_debt.analyze_file
audit_directory = audit_tech_debt.audit_directory
count_definitions = audit_tech_debt.count_definitions
format_markdown_report = audit_tech_debt.format_markdown_report
get_file_authors = audit_tech_debt.get_file_authors
main = audit_tech_debt.main


class TestTechDebtAudit(unittest.TestCase):
    def test_count_definitions(self):
        py_code = "def foo():\n    pass\n\nclass Bar:\n    def baz(self):\n        pass\n"
        self.assertEqual(count_definitions(py_code, ".py"), 3)

        go_code = "func Foo() {}\ntype Bar struct {}\n"
        self.assertEqual(count_definitions(go_code, ".go"), 2)

        ts_code = "class MyClass {\n  constructor() {}\n  public test() {}\n}\nfunction helper() {}\n"
        self.assertGreaterEqual(count_definitions(ts_code, ".ts"), 2)

        dart_code = "class MyWidget extends StatelessWidget {\n  Widget build(BuildContext context) {}\n}\n"
        self.assertGreaterEqual(count_definitions(dart_code, ".dart"), 1)

        unknown_code = "def test\nclass test\nfunc test\n"
        self.assertEqual(count_definitions(unknown_code, ".txt"), 3)

    @patch("subprocess.run")
    def test_get_file_authors(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout="Alice\nBob\nAlice\n")
        authors = get_file_authors(Path("dummy.py"))
        self.assertEqual(authors, ["Alice", "Bob"])

    @patch("subprocess.run")
    def test_get_file_authors_failure(self, mock_run):
        mock_run.side_effect = subprocess.SubprocessError("Git error")
        authors = get_file_authors(Path("dummy.py"))
        self.assertEqual(authors, [])

    @patch("pathlib.Path.read_text")
    @patch.object(audit_tech_debt, "get_file_authors")
    def test_analyze_file_critical_and_warning(self, mock_authors, mock_read):
        mock_authors.return_value = ["Alice"]
        mock_read.return_value = "\n".join([f"line {i}" for i in range(1200)])
        metrics = analyze_file(Path("big.py"), min_lines=500)
        self.assertIsNotNone(metrics)
        self.assertEqual(metrics.severity, "critical")
        self.assertEqual(metrics.line_count, 1200)

        mock_read.return_value = "\n".join([f"line {i}" for i in range(600)])
        metrics2 = analyze_file(Path("medium.py"), min_lines=500)
        self.assertIsNotNone(metrics2)
        self.assertEqual(metrics2.severity, "warning")

        mock_read.return_value = "\n".join([f"line {i}" for i in range(100)])
        metrics3 = analyze_file(Path("small.py"), min_lines=500)
        self.assertIsNotNone(metrics3)
        self.assertEqual(metrics3.severity, "ok")

    @patch("pathlib.Path.read_text")
    def test_analyze_file_exception(self, mock_read):
        mock_read.side_effect = UnicodeDecodeError("utf-8", b"", 0, 1, "invalid")
        res = analyze_file(Path("error.py"), min_lines=500)
        self.assertIsNone(res)

    @patch.object(audit_tech_debt, "get_file_authors")
    def test_audit_directory(self, mock_authors):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            f1 = root / "file1.py"
            f1.write_text("\n".join([f"line {i}" for i in range(600)]), encoding="utf-8")
            ignored_dir = root / "node_modules"
            ignored_dir.mkdir()
            (ignored_dir / "file2.py").write_text("x = 1\n", encoding="utf-8")
            other = root / "other.py"
            other.write_text("x = 1\n", encoding="utf-8")

            def fake_authors(path: Path, repo_root: Path | None = None) -> list[str]:
                return ["Alice"] if path.name == "file1.py" else ["Bob"]

            mock_authors.side_effect = fake_authors
            summary = audit_directory(root, min_lines=500, extensions={".py"}, author_filter="Alice")
            self.assertEqual(summary.total_files_scanned, 1)
            self.assertEqual(len(summary.flagged_files), 1)
            self.assertEqual(summary.flagged_files[0].path, "file1.py")

    def test_audit_single_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            f = Path(tmpdir) / "test.py"
            f.write_text("def foo():\n    pass\n", encoding="utf-8")
            summary = audit_directory(f, min_lines=500, extensions={".py"})
            self.assertEqual(summary.total_files_scanned, 1)

    def test_format_markdown_report(self):
        m1 = FileMetrics(path="src/god.py", line_count=1200, definition_count=20, severity="critical", authors=["Alice"])
        m2 = FileMetrics(path="src/normal.py", line_count=100, definition_count=2, severity="ok", authors=["Bob"])
        summary = AuditSummary(
            target_dir="/repo",
            total_files_scanned=2,
            total_lines=1300,
            flagged_files=[m1],
            all_files=[m1, m2],
        )
        report = format_markdown_report(summary, top_n=2)
        self.assertIn("Tech Debt Audit Report", report)
        self.assertIn("src/god.py", report)
        self.assertIn("🔴 CRITICAL", report)

        summary_empty = AuditSummary(
            target_dir="/repo",
            total_files_scanned=1,
            total_lines=100,
            flagged_files=[],
            all_files=[m2],
        )
        report_empty = format_markdown_report(summary_empty, top_n=2)
        self.assertIn("No files exceeded", report_empty)

    @patch("builtins.print")
    def test_main_json(self, mock_print):
        with tempfile.TemporaryDirectory() as tmpdir:
            (Path(tmpdir) / "sample.py").write_text("def ok():\n    pass\n", encoding="utf-8")
            with patch("sys.argv", ["audit_tech_debt.py", "--target", tmpdir, "--json"]):
                self.assertEqual(main(), 0)
            self.assertTrue(mock_print.called)

    @patch("builtins.print")
    def test_main_stdout(self, mock_print):
        with tempfile.TemporaryDirectory() as tmpdir:
            (Path(tmpdir) / "sample.py").write_text("def ok():\n    pass\n", encoding="utf-8")
            with patch("sys.argv", ["audit_tech_debt.py", "--target", tmpdir]):
                self.assertEqual(main(), 0)
            self.assertTrue(mock_print.called)

    def test_main_output_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            (Path(tmpdir) / "sample.py").write_text("def ok():\n    pass\n", encoding="utf-8")
            out_file = str(Path(tmpdir) / "report.md")
            with patch("sys.argv", ["audit_tech_debt.py", "--target", tmpdir, "--output", out_file]):
                self.assertEqual(main(), 0)
            self.assertTrue(Path(out_file).is_file())


if __name__ == "__main__":
    unittest.main()
