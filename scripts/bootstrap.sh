#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY_SCRIPT="${SCRIPT_DIR}/bootstrap.py"

if command -v python3 >/dev/null 2>&1; then
  exec python3 "${PY_SCRIPT}" "$@"
elif command -v python >/dev/null 2>&1; then
  exec python "${PY_SCRIPT}" "$@"
else
  echo "Error: Python 3.10+ is required to run bootstrap.py." >&2
  exit 1
fi
