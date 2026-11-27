"""Unit tests for skills/skill-loader/scripts/skill_loader_mcp.py."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

MODULE_PATH = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "skill-loader"
    / "scripts"
    / "skill_loader_mcp.py"
)
SPEC = importlib.util.spec_from_file_location("skill_loader_mcp", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
skill_loader_mcp = importlib.util.module_from_spec(SPEC)
sys.modules["skill_loader_mcp"] = skill_loader_mcp
SPEC.loader.exec_module(skill_loader_mcp)


class TestMcpServer(unittest.TestCase):
    """Test JSON-RPC 2.0 MCP protocol handling and tool dispatch."""

    def _setup_repo(self, base: Path) -> tuple[Path, Path]:
        repo = base / "repo"
        home = base / "home"
        s1 = repo / "catalog" / "openscad-helper"
        (s1 / "refs").mkdir(parents=True)
        (s1 / "SKILL.md").write_text(
            "---\nname: openscad-helper\ndescription: Parametric CAD models\n---\nRun OpenSCAD.\n",
            encoding="utf-8",
        )
        (s1 / "refs" / "tips.md").write_text("Use Manifold.\n", encoding="utf-8")
        home.mkdir(parents=True)
        return repo, home

    def test_initialize_ping_and_tools_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, home = self._setup_repo(Path(tmp))
            init_resp = skill_loader_mcp.handle_request(
                {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                repo_root=repo,
                home=home,
            )
            assert init_resp is not None
            self.assertEqual(init_resp["result"]["serverInfo"]["name"], "agy-skill-loader")

            self.assertIsNone(
                skill_loader_mcp.handle_request(
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    repo_root=repo,
                    home=home,
                )
            )
            tools_resp = skill_loader_mcp.handle_request(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                repo_root=repo,
                home=home,
            )
            assert tools_resp is not None
            names = [t["name"] for t in tools_resp["result"]["tools"]]
            self.assertEqual(
                names,
                [
                    "search_skills",
                    "load_skill",
                    "read_skill_file",
                    "list_vaults",
                    "sync_github_vault",
                ],
            )

            bad_method = skill_loader_mcp.handle_request(
                {"jsonrpc": "2.0", "id": 3, "method": "unknown/method"},
                repo_root=repo,
                home=home,
            )
            assert bad_method is not None
            self.assertIn("error", bad_method)

            bad_params = skill_loader_mcp.handle_request(
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": "bad"},
                repo_root=repo,
                home=home,
            )
            assert bad_params is not None
            self.assertIn("error", bad_params)

    def test_tool_calls_and_stdio_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, home = self._setup_repo(Path(tmp))

            for tool, args, expected in [
                ("list_vaults", {}, "1 skills"),
                ("search_skills", {"query": "openscad"}, "openscad-helper"),
                ("search_skills", {"query": "zzzzz"}, "No matching skills found."),
                ("load_skill", {"name": "openscad-helper"}, "Run OpenSCAD."),
                ("read_skill_file", {"name": "openscad-helper", "relative_path": "refs/tips.md"}, "Use Manifold."),
            ]:
                resp = skill_loader_mcp.handle_request(
                    {
                        "jsonrpc": "2.0",
                        "id": 10,
                        "method": "tools/call",
                        "params": {"name": tool, "arguments": args},
                    },
                    repo_root=repo,
                    home=home,
                )
                assert resp is not None
                self.assertIn(expected, resp["result"]["content"][0]["text"])

            for tool, args in [
                ("load_skill", {"name": "missing"}),
                ("read_skill_file", {"name": "openscad-helper", "relative_path": "../escape"}),
                ("sync_github_vault", {"repo": "bad-slug"}),
                ("nonexistent_tool", {}),
            ]:
                err_resp = skill_loader_mcp.handle_request(
                    {
                        "jsonrpc": "2.0",
                        "id": 11,
                        "method": "tools/call",
                        "params": {"name": tool, "arguments": args},
                    },
                    repo_root=repo,
                    home=home,
                )
                assert err_resp is not None
                self.assertTrue(err_resp["result"].get("isError"))

            fake_stdin = io.StringIO(
                "\n{invalid json\n"
                + json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})
                + "\n"
            )
            fake_stdout = io.StringIO()
            with mock.patch("sys.stdin", fake_stdin), mock.patch("sys.stdout", fake_stdout):
                rc = skill_loader_mcp.main()
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(fake_stdout.getvalue())["id"], 1)


if __name__ == "__main__":
    unittest.main()
