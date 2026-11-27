"""Unit tests for skills/cross-platform-skills/scripts/check_portability.py."""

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
    / "cross-platform-skills"
    / "scripts"
    / "check_portability.py"
)
SPEC = importlib.util.spec_from_file_location("check_portability", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
check_portability = importlib.util.module_from_spec(SPEC)
sys.modules["check_portability"] = check_portability
SPEC.loader.exec_module(check_portability)


class TestPythonAudit(unittest.TestCase):
    """Test AST-based Python portability checks."""

    def test_detects_missing_encoding_unguarded_symlink_and_tmp_path(self) -> None:
        src = "\n".join(
            [
                "import os",
                "from pathlib import Path",
                "with open('a.txt', 'r') as f:",
                "    pass",
                "Path('b.txt').read_text()",
                "Path('c.txt').write_text('hi')",
                "os.symlink('a', 'b')",
                "tmp = '/tmp/work.json'",
            ]
        )
        issues = check_portability.audit_python_source(src, "bad.py")
        rule_ids = [i.rule_id for i in issues]
        self.assertEqual(rule_ids.count("py-missing-encoding"), 3)
        self.assertIn("py-unguarded-symlink", rule_ids)
        self.assertIn("py-hardcoded-os-path", rule_ids)

    def test_allows_binary_open_utf8_and_guarded_symlink(self) -> None:
        src = "\n".join(
            [
                "import os, tempfile",
                "from pathlib import Path",
                "with open('a.bin', mode='rb') as f:",
                "    pass",
                "with open('b.bin', 'wb') as f:",
                "    pass",
                "with open('c.txt', encoding='utf-8') as f:",
                "    pass",
                "Path('c.txt').read_text(encoding='utf-8')",
                "try:",
                "    os.symlink('a', 'b')",
                "except OSError:",
                "    pass",
                "tmp = Path(tempfile.gettempdir()) / 'work.json'",
            ]
        )
        issues = check_portability.audit_python_source(src, "good.py")
        self.assertEqual(issues, [])

    def test_handles_syntax_error(self) -> None:
        issues = check_portability.audit_python_source("def broken(:\n", "broken.py")
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].rule_id, "py-syntax-error")


class TestMarkdownAndDirectoryAudit(unittest.TestCase):
    """Test markdown code block checks, shell pairing, and CLI."""

    def test_detects_unix_cli_in_markdown_fences_only(self) -> None:
        md = "\n".join(
            [
                "Prose mentioning jq and grep is fine.",
                "```bash",
                "curl -s http://x | jq '.a'",
                "```",
            ]
        )
        issues = check_portability.audit_markdown_source(md, "SKILL.md")
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].rule_id, "md-unix-cli")

    def test_shell_without_python_and_cli_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "__pycache__").mkdir()
            (root / "__pycache__" / "x.py").write_text("open('a')", encoding="utf-8")
            (root / "only.sh").write_text("#!/bin/bash\n", encoding="utf-8")
            (root / "paired.sh").write_text("#!/bin/bash\n", encoding="utf-8")
            (root / "paired.py").write_text("print('ok')\n", encoding="utf-8")
            (root / "SKILL.md").write_text("```bash\njq '.'\n```\n", encoding="utf-8")

            out_text = io.StringIO()
            with redirect_stdout(out_text):
                rc_text = check_portability.main([str(root)])
            self.assertEqual(rc_text, 1)
            self.assertIn("Total: 2 issue(s)", out_text.getvalue())

            out_json = io.StringIO()
            with redirect_stdout(out_json):
                rc = check_portability.main([str(root), "--json"])
            self.assertEqual(rc, 1)
            data = json.loads(out_json.getvalue())
            self.assertEqual(len(data), 2)
            self.assertIn("shell-without-python", {d["rule_id"] for d in data})
            self.assertIn("md-unix-cli", {d["rule_id"] for d in data})

            clean_dir = root / "clean"
            clean_dir.mkdir()
            (clean_dir / "ok.py").write_text("print('hi')\n", encoding="utf-8")
            out_clean = io.StringIO()
            with redirect_stdout(out_clean):
                rc_clean = check_portability.main([str(clean_dir)])
            self.assertEqual(rc_clean, 0)
            self.assertIn("PORTABLE: 0 issues.", out_clean.getvalue())

            err = io.StringIO()
            with redirect_stderr(err):
                rc_missing = check_portability.main([str(root / "missing")])
            self.assertEqual(rc_missing, 2)


if __name__ == "__main__":
    unittest.main()
