#!/usr/bin/env python3
"""Zero-dependency stdio MCP server for on-demand skill loading.

Exposes search_skills, load_skill, read_skill_file, and list_vaults over
JSON-RPC 2.0 stdio so Antigravity/Jetski can load dormant skills natively
without shell-spawn overhead. Uses Python 3.10+ stdlib only.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Callable

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import skill_loader  # noqa: E402

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "agy-skill-loader", "version": "0.2.0"}

TOOLS_SPEC: list[dict[str, object]] = [
    {
        "name": "search_skills",
        "description": "Search dormant skills across configured vaults using BM25 ranking.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keywords."},
                "limit": {"type": "integer", "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "load_skill",
        "description": "Load a dormant skill's SKILL.md instructions, token estimate, and bundled file list.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Skill name."},
            },
            "required": ["name"],
        },
    },
    {
        "name": "read_skill_file",
        "description": "Read a bundled reference or script file inside a dormant skill.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Skill name."},
                "relative_path": {"type": "string", "description": "Relative path inside skill directory."},
            },
            "required": ["name", "relative_path"],
        },
    },
    {
        "name": "list_vaults",
        "description": "List configured cold-storage skill vaults and skill counts.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "sync_github_vault",
        "description": "Shallow-clone or update a GitHub owner/repo into ~/.gemini/skill-vault/github/ and index its skills.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "GitHub slug (owner/repo)."},
            },
            "required": ["repo"],
        },
    },
]


def _text_result(text: str, *, is_error: bool = False) -> dict[str, object]:
    payload: dict[str, object] = {
        "content": [{"type": "text", "text": text}],
    }
    if is_error:
        payload["isError"] = True
    return payload


def dispatch_tool(
    tool_name: str,
    arguments: dict[str, object],
    *,
    repo_root: Path,
    home: Path,
) -> dict[str, object]:
    """Execute an MCP tool call and return an MCP CallToolResult dict."""
    vaults = skill_loader.load_configured_vaults(repo_root, home)
    entries = skill_loader.discover_skills(vaults)

    if tool_name == "list_vaults":
        counts: dict[str, int] = {}
        for entry in entries:
            counts[entry.vault] = counts.get(entry.vault, 0) + 1
        lines = [
            f"- {v.as_posix()} ({'exists' if v.exists() else 'missing'}, "
            f"{counts.get(v.resolve().as_posix(), 0) if v.exists() else 0} skills)"
            for v in vaults
        ]
        return _text_result("\n".join(lines))

    if tool_name == "search_skills":
        query = str(arguments.get("query", ""))
        raw_limit = arguments.get("limit", 10)
        limit = int(raw_limit) if isinstance(raw_limit, (int, float)) else 10
        matches = skill_loader.search_skills(entries, query, limit=limit)
        if not matches:
            return _text_result("No matching skills found.")
        lines = [
            f"- {m.name} (~{m.tokens_est} tok): {m.description}"
            for m in matches
        ]
        return _text_result("\n".join(lines))

    if tool_name == "load_skill":
        name = str(arguments.get("name", ""))
        try:
            entry, content, bundled = skill_loader.load_skill_content(entries, name)
        except KeyError as exc:
            return _text_result(str(exc), is_error=True)
        header = f"# {entry.name} (~{entry.tokens_est} tok | {entry.skill_dir})\n"
        if bundled:
            header += "Bundled files: " + ", ".join(bundled) + "\n"
        return _text_result(f"{header}\n{content}")

    if tool_name == "read_skill_file":
        name = str(arguments.get("name", ""))
        rel_path = str(arguments.get("relative_path", ""))
        try:
            body = skill_loader.read_skill_resource(entries, name, rel_path)
        except (KeyError, ValueError, FileNotFoundError) as exc:
            return _text_result(str(exc), is_error=True)
        return _text_result(body)

    if tool_name == "sync_github_vault":
        repo_slug = str(arguments.get("repo", ""))
        try:
            action, dest = skill_loader.sync_github_repo(repo_slug, home)
        except (ValueError, subprocess.CalledProcessError) as exc:
            return _text_result(str(exc), is_error=True)
        found = skill_loader.discover_skills([dest], use_cache=False)
        return _text_result(
            f"{action} {repo_slug} -> {dest.as_posix()} ({len(found)} skill(s))"
        )

    return _text_result(f"Unknown tool: {tool_name}", is_error=True)


def handle_request(
    msg: dict[str, object],
    *,
    repo_root: Path,
    home: Path,
) -> dict[str, object] | None:
    """Handle a single JSON-RPC 2.0 request; return None for notifications."""
    req_id = msg.get("id")
    method = msg.get("method")
    if req_id is None:
        return None

    handlers: dict[str, Callable[[], dict[str, object]]] = {
        "initialize": lambda: {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        },
        "ping": lambda: {},
        "tools/list": lambda: {"tools": TOOLS_SPEC},
    }

    if isinstance(method, str) and method in handlers:
        return {"jsonrpc": "2.0", "id": req_id, "result": handlers[method]()}

    if method == "tools/call":
        params = msg.get("params")
        if not isinstance(params, dict):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Invalid params"},
            }
        tool_name = str(params.get("name", ""))
        args = params.get("arguments")
        arg_dict = args if isinstance(args, dict) else {}
        result = dispatch_tool(tool_name, arg_dict, repo_root=repo_root, home=home)
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    """Run the stdio JSON-RPC 2.0 MCP loop."""
    repo_root = Path(__file__).resolve().parents[3]
    home = Path.home()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(msg, dict):
            continue
        response = handle_request(msg, repo_root=repo_root, home=home)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
