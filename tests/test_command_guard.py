from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch, sys

import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import importlib.util
spec = importlib.util.spec_from_file_location(
    "command_guard",
    str(Path(__file__).resolve().parent.parent / "skills" / "command-guard" / "scripts" / "command_guard.py")
)
command_guard = importlib.util.module_from_spec(spec)
sys.modules["command_guard"] = command_guard
spec.loader.exec_module(command_guard)

GuardConfig = command_guard.GuardConfig
GuardDecision = command_guard.GuardDecision
GuardRule = command_guard.GuardRule
evaluate_command = command_guard.evaluate_command
handle_hook_input = command_guard.handle_hook_input
register_hook = command_guard.register_hook
remove_hook = command_guard.remove_hook
main = command_guard.main


class TestCommandGuard(unittest.TestCase):
    def test_allow_safe_command(self):
        d = evaluate_command("ls -la")
        self.assertEqual(d.decision, "allow")
        self.assertEqual(d.to_dict(), {"decision": "allow"})

    def test_empty_or_none_command(self):
        self.assertEqual(evaluate_command("").decision, "allow")
        self.assertEqual(evaluate_command("   ").decision, "allow")

    def test_process_kills(self):
        for cmd in ["pkill python", "sudo killall node", "  killall -9 java"]:
            d = evaluate_command(cmd)
            self.assertEqual(d.decision, "deny")
            self.assertIn("Process-wide kills", d.reason)

    def test_chained_commands_pkill(self):
        d = evaluate_command("cd dir && pkill foo")
        self.assertEqual(d.decision, "deny")
        self.assertIn("Process-wide kills", d.reason)

    def test_destructive_root(self):
        for cmd in [
            "rm -rf /",
            "rm -rf /*",
            "sudo rm -rf ~",
            "rm -rf ~/",
            "rm -rf ~/*",
            "rm -rf $HOME",
            "rm -rf $HOME/",
            "rm -rf $HOME/*",
            "mkfs.ext4 /dev/sda1",
            "dd if=/dev/zero of=/dev/sda bs=1M",
        ]:
            d = evaluate_command(cmd)
            self.assertEqual(d.decision, "deny")
            self.assertIn("Catastrophic root/home deletion", d.reason)

        # Verify rm -rf ~/project is allowed
        d_allowed = evaluate_command("rm -rf ~/project")
        self.assertEqual(d_allowed.decision, "allow")

    def test_unprotected_git_push(self):
        for cmd in ["git push --force", "git push -f origin main"]:
            d = evaluate_command(cmd)
            self.assertEqual(d.decision, "deny")
            self.assertIn("Force push", d.reason)

    def test_protected_git_push_allowed(self):
        d = evaluate_command("git push --force-with-lease origin main")
        self.assertEqual(d.decision, "allow")

    def test_destructive_git_reset(self):
        d = evaluate_command("git reset --hard HEAD~1")
        self.assertEqual(d.decision, "deny")
        self.assertIn("git reset --hard", d.reason)

    def test_destructive_git_clean(self):
        d = evaluate_command("git clean -fdx")
        self.assertEqual(d.decision, "deny")
        self.assertIn("git clean (-f)", d.reason)

    def test_unbounded_find_grep(self):
        for cmd in ["find / -name foo", "find ~ -print", "grep -r pattern /", "grep -rn search ."]:
            d = evaluate_command(cmd)
            self.assertEqual(d.decision, "deny")

    def test_custom_config_rules_and_rewrites(self):
        config_data = {
            "rules": [
                {
                    "name": "block_foo",
                    "pattern": "\\bfoo\\b",
                    "reason": "Foo is forbidden.",
                }
            ],
            "rewrites": {
                "rm dangerous": "echo safe",
            },
        }
        config = GuardConfig(
            custom_rules=config_data["rules"],
            rewrites=config_data["rewrites"],
        )

        d = evaluate_command("echo foo bar", config=config)
        self.assertEqual(d.decision, "deny")
        self.assertEqual(d.reason, "Foo is forbidden.")

        d2 = evaluate_command("rm dangerous", config=config)
        self.assertEqual(d2.decision, "allow")
        self.assertEqual(d2.overwrite, "echo safe")

    @patch("pathlib.Path.is_file")
    @patch("pathlib.Path.read_text")
    def test_load_from_path_missing(self, mock_read, mock_is_file):
        mock_is_file.return_value = False
        config = GuardConfig.load_from_path(Path("/nonexistent/config.json"))
        self.assertEqual(config.custom_rules, [])
        self.assertEqual(config.rewrites, {})

    @patch("pathlib.Path.is_file")
    @patch("pathlib.Path.read_text")
    def test_load_from_path_valid(self, mock_read, mock_is_file):
        mock_is_file.return_value = True
        mock_read.return_value = json.dumps({
            "rules": [{"name": "test", "pattern": "test", "reason": "test"}],
            "rewrites": {"a": "b"},
        })
        config = GuardConfig.load_from_path(Path("/fake/config.json"))
        self.assertEqual(len(config.custom_rules), 1)
        self.assertEqual(config.rewrites, {"a": "b"})

    @patch("pathlib.Path.is_file")
    @patch("pathlib.Path.read_text")
    def test_load_from_path_invalid_json(self, mock_read, mock_is_file):
        mock_is_file.return_value = True
        mock_read.return_value = "invalid json{"
        config = GuardConfig.load_from_path(Path("/fake/config.json"))
        self.assertEqual(config.custom_rules, [])
        self.assertEqual(config.rewrites, {})

    @patch("sys.stdin")
    @patch("builtins.print")
    def test_handle_hook_input_empty(self, mock_print, mock_stdin):
        mock_stdin.read.return_value = ""
        handle_hook_input()
        mock_print.assert_called_with('{"decision": "allow"}')

    @patch("sys.stdin")
    @patch("builtins.print")
    def test_handle_hook_input_valid(self, mock_print, mock_stdin):
        mock_stdin.read.return_value = json.dumps({"toolInput": {"CommandLine": "ls"}})
        handle_hook_input()
        mock_print.assert_called_with('{"decision": "allow"}')

    @patch("sys.stdin")
    @patch("builtins.print")
    def test_handle_hook_input_exception(self, mock_print, mock_stdin):
        mock_stdin.read.side_effect = json.JSONDecodeError("Error", "", 0)
        handle_hook_input()
        mock_print.assert_called_with('{"decision": "allow"}')

    def test_register_and_remove_hook_with_temp_dir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_hook = Path(tmpdir) / "hooks.json"
            register_hook(tmp_hook)
            self.assertTrue(tmp_hook.is_file())
            content = json.loads(tmp_hook.read_text(encoding="utf-8"))
            self.assertEqual(content["hooks"][0]["matcher"], "run_command")

            remove_hook(tmp_hook)
            content_after = json.loads(tmp_hook.read_text(encoding="utf-8"))
            self.assertEqual(content_after["hooks"], [])

    @patch("pathlib.Path.is_file")
    def test_remove_hook_missing(self, mock_is_file):
        mock_is_file.return_value = False
        remove_hook(Path("/nonexistent/hooks.json"))

    @patch("sys.argv", ["command_guard.py", "--check", "ls"])
    @patch("builtins.print")
    def test_main_check(self, mock_print):
        res = main()
        self.assertEqual(res, 0)
        self.assertTrue(mock_print.called)

    @patch("sys.argv", ["command_guard.py", "--install", "--hooks-path"])
    def test_main_install_uninstall(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            hooks_file = str(Path(tmpdir) / "hooks.json")
            with patch("sys.argv", ["command_guard.py", "--install", "--hooks-path", hooks_file]):
                self.assertEqual(main(), 0)
            with patch("sys.argv", ["command_guard.py", "--uninstall", "--hooks-path", hooks_file]):
                self.assertEqual(main(), 0)

    @patch("sys.argv", ["command_guard.py", "--hook"])
    @patch("sys.stdin")
    @patch("builtins.print")
    def test_main_hook(self, mock_print, mock_stdin):
        mock_stdin.read.return_value = json.dumps({"command": "ls"})
        self.assertEqual(main(), 0)

    def test_decision_to_dict_and_hook_edge_cases(self):
        d = GuardDecision(decision="deny", reason="blocked", overwrite="safe")
        self.assertEqual(d.to_dict(), {"decision": "deny", "reason": "blocked", "overwrite": "safe"})

        with tempfile.TemporaryDirectory() as tmpdir:
            hooks_file = Path(tmpdir) / "hooks.json"
            hooks_file.write_text(
                json.dumps({
                    "hooks": [
                        {"matcher": "other", "hooks": [{"type": "command", "command": "python other.py"}]},
                        {"type": "PreToolUse", "command": "python command_guard.py --hook"},
                        "ignored_non_dict",
                    ]
                }),
                encoding="utf-8",
            )
            register_hook(hooks_file)
            data = json.loads(hooks_file.read_text(encoding="utf-8"))
            self.assertEqual(len(data["hooks"]), 3)

            remove_hook(hooks_file)
            after = json.loads(hooks_file.read_text(encoding="utf-8"))
            self.assertEqual(len(after["hooks"]), 2)

            hooks_file.write_text("{corrupt", encoding="utf-8")
            register_hook(hooks_file)
            self.assertTrue(json.loads(hooks_file.read_text(encoding="utf-8"))["hooks"])

            hooks_file.write_text("{corrupt", encoding="utf-8")
            remove_hook(hooks_file)

            with patch("pathlib.Path.write_text", side_effect=OSError("disk full")):
                register_hook(hooks_file)

            with patch.object(Path, "home", return_value=Path(tmpdir)):
                register_hook(None)
                remove_hook(None)


if __name__ == "__main__":
    unittest.main()
