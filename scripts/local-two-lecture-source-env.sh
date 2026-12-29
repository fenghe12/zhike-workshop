#!/usr/bin/env bash
# Explicit local source environment; this file starts no service or model.
set -eo pipefail
LOCAL_SOURCE_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
: "${SMARTCOURSE_PERSISTENT_ROOT:?Set an existing writable persistent root before sourcing this file.}"
: "${SMARTCOURSE_ROOT:?Set an existing project runtime root under SMARTCOURSE_PERSISTENT_ROOT.}"
export SMARTCOURSE_PERSISTENT_ROOT SMARTCOURSE_ROOT
export PYTHONPATH="$LOCAL_SOURCE_REPO/backend/smartcourse${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
python3 -c 'from app.config import configured_persistent_storage_root; from pathlib import Path; import os; p=Path(os.environ["SMARTCOURSE_ROOT"]).expanduser().resolve(); r=configured_persistent_storage_root(); assert p.is_dir() and p.is_relative_to(r), "SMARTCOURSE_ROOT is outside configured persistent storage"'
export TMPDIR="$SMARTCOURSE_ROOT/tmp" TEMP="$SMARTCOURSE_ROOT/tmp" TMP="$SMARTCOURSE_ROOT/tmp"
export XDG_CACHE_HOME="$SMARTCOURSE_ROOT/cache" PIP_CACHE_DIR="$SMARTCOURSE_ROOT/cache/pip"
export HF_HOME="$SMARTCOURSE_ROOT/cache/huggingface" TORCH_HOME="$SMARTCOURSE_ROOT/cache/torch"
export TORCH_EXTENSIONS_DIR="$SMARTCOURSE_ROOT/cache/torch-extensions"
export MPLCONFIGDIR="$SMARTCOURSE_ROOT/cache/matplotlib" NUMBA_CACHE_DIR="$SMARTCOURSE_ROOT/cache/numba"
export npm_config_cache="$SMARTCOURSE_ROOT/cache/npm" PYTHONDONTWRITEBYTECODE=1
export SMARTCOURSE_DATA_ROOT="$SMARTCOURSE_ROOT/app-data"
export SMARTCOURSE_ARTIFACT_ROOT="$SMARTCOURSE_ROOT/artifacts"
export SMARTCOURSE_WORKSPACE_ROOT="$SMARTCOURSE_ARTIFACT_ROOT/tasks"
export SMARTCOURSE_AUTO_EXECUTE=0 CUDA_VISIBLE_DEVICES=''
export SMARTCOURSE_AUTHOR_GATEWAY_URL='http://127.0.0.1:17816/v1/chat/completions'
export SMARTCOURSE_AUTHOR_GATEWAY_MODEL='codex-host-agent'
export SMARTCOURSE_GATEWAY_URL='http://127.0.0.1:17817/v1/chat/completions'
export SMARTCOURSE_GATEWAY_MODEL='codex-independent-supervisor'
mkdir -p "$TMPDIR" "$PIP_CACHE_DIR" "$HF_HOME" "$TORCH_HOME" "$TORCH_EXTENSIONS_DIR" "$MPLCONFIGDIR" "$NUMBA_CACHE_DIR" "$npm_config_cache" "$SMARTCOURSE_ROOT/logs"
