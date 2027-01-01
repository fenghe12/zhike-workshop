#!/usr/bin/env bash
set -euo pipefail
ZHIYAN="/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/zhiyan_platform"
PORT="${1:-8890}"
export TMPDIR="$ZHIYAN/tmp" TEMP="$ZHIYAN/tmp" TMP="$ZHIYAN/tmp" XDG_CACHE_HOME="$ZHIYAN/cache"
export PYTHONPATH="$ZHIYAN"
cd "$ZHIYAN"
exec "$ZHIYAN/.venv/bin/python" -m uvicorn backend.app:app --host 127.0.0.1 --port "$PORT" --workers 1
