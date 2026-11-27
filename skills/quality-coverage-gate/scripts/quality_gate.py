"""CLI helper for the quality-coverage-gate skill."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List


def _write_output(output_path: str | None, payload: Dict[str, Any]) -> None:
    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"Report written to: {out}")


def _run_cmd(cmd: List[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)


def cmd_lint(args: argparse.Namespace) -> int:
    target = Path(args.target).resolve()
    if not target.exists():
        print(f"Error: target path does not exist: {target}", file=sys.stderr)
        return 1

    results: List[Dict[str, Any]] = []
    failed = False

    # 1. Python syntax check (always available)
    py_files = (
        [target]
        if target.is_file() and target.suffix == ".py"
        else [
            p
            for p in target.rglob("*.py")
            if ".git" not in p.parts and "__pycache__" not in p.parts
        ]
    )
    if py_files:
        proc = _run_cmd(
            [sys.executable, "-m", "py_compile", *[str(p) for p in py_files]],
            target if target.is_dir() else target.parent,
        )
        ok = proc.returncode == 0
        results.append(
            {
                "tool": "py_compile",
                "files_checked": len(py_files),
                "ok": ok,
                "stderr": proc.stderr.strip(),
            }
        )
        if not ok:
            failed = True
            print(proc.stderr, file=sys.stderr)

    # 2. Optional installed linters/type-checkers
    cwd = target if target.is_dir() else target.parent
    optional_tools = [
        ("ruff", ["ruff", "check", str(target)]),
        ("mypy", ["mypy", str(target)]),
    ]
    for tool_name, cmd in optional_tools:
        if shutil.which(tool_name):
            proc = _run_cmd(cmd, cwd)
            ok = proc.returncode == 0
            results.append(
                {
                    "tool": tool_name,
                    "ok": ok,
                    "stdout": proc.stdout.strip(),
                    "stderr": proc.stderr.strip(),
                }
            )
            if not ok:
                failed = True
                print(proc.stdout or proc.stderr, file=sys.stderr)

    payload = {"target": str(target), "passed": not failed, "checks": results}
    _write_output(args.output, payload)
    print(json.dumps(payload, indent=2))
    return 1 if failed else 0


def cmd_check_coverage(args: argparse.Namespace) -> int:
    cwd = Path(args.cwd).resolve()
    cov_json = cwd / ".coverage_gate_tmp.json"

    run_cmd = [
        sys.executable,
        "-m",
        "coverage",
        "run",
        f"--source={args.source}",
        "-m",
        *args.test_cmd.split(),
    ]
    if args.test_cmd.startswith("python "):
        run_cmd = [
            sys.executable,
            "-m",
            "coverage",
            "run",
            f"--source={args.source}",
            *args.test_cmd.split()[1:],
        ]

    proc = _run_cmd(run_cmd, cwd)
    if proc.returncode != 0:
        print(proc.stdout, file=sys.stderr)
        print(proc.stderr, file=sys.stderr)
        return 1

    json_proc = _run_cmd(
        [sys.executable, "-m", "coverage", "json", "-o", str(cov_json)], cwd
    )
    if json_proc.returncode != 0 or not cov_json.exists():
        print(json_proc.stderr or "Failed to generate coverage JSON.", file=sys.stderr)
        return 1

    try:
        data = json.loads(cov_json.read_text(encoding="utf-8"))
    finally:
        if cov_json.exists():
            os.remove(cov_json)

    min_cov = float(args.min_coverage)
    modules: List[Dict[str, Any]] = []
    failing: List[Dict[str, Any]] = []

    for filename, info in sorted(data.get("files", {}).items()):
        summary = info.get("summary", {})
        pct = float(summary.get("percent_covered", 0.0))
        entry = {
            "module": filename,
            "percent_covered": round(pct, 2),
            "statements": summary.get("num_statements", 0),
            "missing_lines": info.get("missing_lines", []),
            "passed": pct >= min_cov,
        }
        modules.append(entry)
        if pct < min_cov:
            failing.append(entry)

    total_pct = round(float(data.get("totals", {}).get("percent_covered", 0.0)), 2)
    passed = len(failing) == 0 and len(modules) > 0
    payload = {
        "min_coverage": min_cov,
        "total_percent_covered": total_pct,
        "passed": passed,
        "failing_modules": failing,
        "modules": modules,
    }
    _write_output(args.output, payload)
    print(json.dumps(payload, indent=2))
    if not passed:
        print(
            f"Coverage gate failed: {len(failing)} module(s) below {min_cov}%.",
            file=sys.stderr,
        )
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run style/lint and per-module coverage gates."
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_lint = sub.add_parser("lint", help="Run syntax, lint, and type checks.")
    p_lint.add_argument("--target", required=True, help="File or directory to check.")
    p_lint.add_argument("--output", required=False, help="Optional JSON output file.")
    p_lint.set_defaults(func=cmd_lint)

    p_cov = sub.add_parser(
        "check-coverage", help="Run tests and enforce per-module coverage."
    )
    p_cov.add_argument(
        "--source", required=True, help="Comma-separated modules/packages to measure."
    )
    p_cov.add_argument(
        "--test-cmd", required=True, help="Test command (e.g. '-m unittest discover -s tests')."
    )
    p_cov.add_argument(
        "--min-coverage",
        required=True,
        type=float,
        help="Required minimum coverage percentage for EVERY module.",
    )
    p_cov.add_argument(
        "--cwd", default=".", help="Working directory for running tests."
    )
    p_cov.add_argument("--output", required=False, help="Optional JSON output file.")
    p_cov.set_defaults(func=cmd_check_coverage)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
