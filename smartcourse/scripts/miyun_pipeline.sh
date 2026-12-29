#!/usr/bin/env bash
# SmartCourse unified Miyun GPU production pipeline & fh persistent delivery manager (P0-1).
#
# Subcommands:
#   deploy      Sync production code, configs, benchmarks, docs, and scripts to Miyun persistent dir
#               and verify native .pptx parsing + Qwen4 endpoint health.
#   run         Deploy (unless --skip-deploy) and execute the unified 7-stage 4-agent production
#               entry (`python -m smartcourse.cli run-course`) for ANY arbitrary PPTX file,
#               with independent session ID, explicit --resume support, optional --tmux execution,
#               and full retrieval of all 11 production artifacts.
#   eval        Run real Qwen4 evaluation and refresh calibrated_scheduler.json from real runs.
#   publish-fh  Mirror verified production code, configs, scripts, and deliverables to local & Miyun fh.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SC_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
WORKSPACE_ROOT="$(cd "${SC_ROOT}/.." && pwd)"

# Configurable endpoints & persistent fh roots
SSH_HOST="${SMARTCOURSE_SSH_HOST:-root@10.72.32.26}"
SSH_PORT="${SMARTCOURSE_SSH_PORT:-3422}"
MIYUN_FH_ROOT="${SMARTCOURSE_MIYUN_FH_ROOT:-/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh}"
MIYUN_ASSETS_ROOT="${MIYUN_FH_ROOT}/smartcourse-digital-human-20261221"
MIYUN_SC_DIR="${MIYUN_FH_ROOT}/smartcourse"
MIYUN_LEGACY_SC_DIR="${MIYUN_ASSETS_ROOT}/outputs/smartcourse_v2_refactor/smartcourse"
LOCAL_FH_DIR="${SMARTCOURSE_LOCAL_FH_DIR:-${WORKSPACE_ROOT}/fh/smartcourse}"

SSH_OPTS=(-p "${SSH_PORT}" -o ServerAliveInterval=30 -o BatchMode=yes)

usage() {
  cat <<'EOF'
Usage:
  ./scripts/miyun_pipeline.sh deploy
  ./scripts/miyun_pipeline.sh run \
      --session-id <unique_run_id> \
      --pptx <local_or_remote_pptx_path> \
      [--runtime-dir <remote_persistent_runtime_dir>] \
      [--existing-slides-dir <remote_or_local_slides_dir>] \
      [--user-questions-json <local_or_remote_json>] \
      [--studio-profile <local_or_remote_studio_json>] \
      [--gpu 0] \
      [--max-auto-inserts 3] \
      [--student-level intermediate] \
      [--tts cosyvoice3|local_say|estimate] \
      [--resume] \
      [--tmux] \
      [--skip-deploy] \
      [--no-pull]
  ./scripts/miyun_pipeline.sh eval [--gpu 0] [--m3-dir <session_dir>]
  ./scripts/miyun_pipeline.sh publish-fh
EOF
}

remote_python_env() {
  local rt_root="${1:-${MIYUN_LEGACY_SC_DIR}/.runtime}"
  cat <<EOF
unset LD_LIBRARY_PATH
export D="${MIYUN_ASSETS_ROOT}"
export RD="${MIYUN_SC_DIR}"
export LEGACY_SC="${MIYUN_LEGACY_SC_DIR}"
export PYTHONPATH="\$D/envs/smartcourse-u22-overlay:\$D/envs/manim-u22-overlay:\$D/envs/cosyvoice3/lib/python3.12/site-packages:\$RD/src"
export FONTCONFIG_FILE="\$D/assets/fonts/fonts.conf"
export TMPDIR="${rt_root}/tmp"
export TEMP="\$TMPDIR"
export TMP="\$TMPDIR"
export XDG_CACHE_HOME="${rt_root}/cache/xdg"
mkdir -p "\$TMPDIR" "\$XDG_CACHE_HOME"
EOF
}

cmd_deploy() {
  echo "[deploy] Syncing SmartCourse production code to Miyun persistent dir: ${MIYUN_SC_DIR}"
  ssh "${SSH_OPTS[@]}" "${SSH_HOST}" "mkdir -p '${MIYUN_SC_DIR}' '${MIYUN_SC_DIR}/.runtime/tmp' '${MIYUN_LEGACY_SC_DIR}'"

  rsync -az --delete \
    --exclude '.runtime/' \
    --exclude 'deliverables/' \
    --exclude '__pycache__/' \
    --exclude '*.pyc' \
    --exclude '.pytest_cache/' \
    -e "ssh -p ${SSH_PORT} -o ServerAliveInterval=30 -o BatchMode=yes" \
    "${SC_ROOT}/pyproject.toml" \
    "${SC_ROOT}/ARCHITECTURE_SPEC.md" \
    "${SC_ROOT}/src" \
    "${SC_ROOT}/configs" \
    "${SC_ROOT}/assets" \
    "${SC_ROOT}/benchmarks" \
    "${SC_ROOT}/docs" \
    "${SC_ROOT}/scripts" \
    "${SC_ROOT}/tests" \
    "${SSH_HOST}:${MIYUN_SC_DIR}/"

  # Keep legacy persistent path synchronized with the exact same production code
  rsync -az \
    --exclude '.runtime/' \
    --exclude '__pycache__/' \
    --exclude '*.pyc' \
    -e "ssh -p ${SSH_PORT} -o ServerAliveInterval=30 -o BatchMode=yes" \
    "${SC_ROOT}/src" "${SC_ROOT}/configs" "${SC_ROOT}/assets" "${SC_ROOT}/docs" "${SC_ROOT}/scripts" \
    "${SSH_HOST}:${MIYUN_LEGACY_SC_DIR}/"

  # Keep local fh/smartcourse code synchronized as well
  mkdir -p "${LOCAL_FH_DIR}"
  rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' "${SC_ROOT}/src/" "${LOCAL_FH_DIR}/src/"
  rsync -a --delete "${SC_ROOT}/configs/" "${LOCAL_FH_DIR}/configs/"
  rsync -a --delete "${SC_ROOT}/assets/" "${LOCAL_FH_DIR}/assets/"
  rsync -a --delete "${SC_ROOT}/scripts/" "${LOCAL_FH_DIR}/scripts/"

  echo "[deploy] Verifying Qwen4 endpoint & persistent storage on Miyun..."
  ssh "${SSH_OPTS[@]}" "${SSH_HOST}" "
set -euo pipefail
$(remote_python_env "${MIYUN_SC_DIR}/.runtime")
cd \"\$RD\"
/platform/conda/bin/python3.12 -c 'import smartcourse.cli, smartcourse.pipeline_v2; print(\"IMPORT_OK\")'
curl -sf http://127.0.0.1:17900/v1/models | head -c 220
echo ''
echo '[deploy] OK: unified production code and Qwen4 endpoint verified.'
"
}

cmd_run() {
  local session_id=""
  local pptx_arg=""
  local remote_runtime_dir=""
  local existing_slides_arg=""
  local user_q_arg=""
  local studio_profile_arg=""
  local gpu="0"
  local max_auto_inserts="3"
  local student_level="intermediate"
  local tts_mode="cosyvoice3"
  local resume_flag=0
  local use_tmux=0
  local skip_deploy=0
  local no_pull=0
  local no_question_bridge=0

  while [[ $# -gt 0 ]]; do
    case "$1" in
      --session-id) session_id="$2"; shift 2 ;;
      --pptx) pptx_arg="$2"; shift 2 ;;
      --runtime-dir) remote_runtime_dir="$2"; shift 2 ;;
      --existing-slides-dir) existing_slides_arg="$2"; shift 2 ;;
      --user-questions-json) user_q_arg="$2"; shift 2 ;;
      --studio-profile) studio_profile_arg="$2"; shift 2 ;;
      --gpu) gpu="$2"; shift 2 ;;
      --max-auto-inserts) max_auto_inserts="$2"; shift 2 ;;
      --student-level) student_level="$2"; shift 2 ;;
      --tts) tts_mode="$2"; shift 2 ;;
      --resume) resume_flag=1; shift ;;
      --tmux) use_tmux=1; shift ;;
      --skip-deploy) skip_deploy=1; shift ;;
      --no-pull) no_pull=1; shift ;;
      --no-question-bridge) no_question_bridge=1; shift ;;
      *) echo "[run] Unknown arg: $1" >&2; usage; exit 1 ;;
    esac
  done

  if [[ -z "${session_id}" ]]; then
    echo "[run] --session-id is required (independent run ID)." >&2
    exit 1
  fi
  if [[ -z "${pptx_arg}" ]]; then
    echo "[run] --pptx is required (no course-specific default PPTX allowed)." >&2
    exit 1
  fi

  if [[ "${skip_deploy}" -eq 0 ]]; then
    cmd_deploy
  fi

  if [[ -z "${remote_runtime_dir}" ]]; then
    remote_runtime_dir="${MIYUN_LEGACY_SC_DIR}/.runtime/${session_id}"
  fi

  # Resolve PPTX on Miyun (upload local file intact if provided locally)
  local remote_pptx=""
  if [[ -f "${pptx_arg}" ]]; then
    local base_pptx
    base_pptx="$(basename "${pptx_arg}")"
    remote_pptx="${remote_runtime_dir}/input/${base_pptx}"
    ssh "${SSH_OPTS[@]}" "${SSH_HOST}" "mkdir -p '${remote_runtime_dir}/input' '${remote_runtime_dir}/logs'"
    scp -P "${SSH_PORT}" "${pptx_arg}" "${SSH_HOST}:${remote_pptx}"
  else
    remote_pptx="${pptx_arg}"
    ssh "${SSH_OPTS[@]}" "${SSH_HOST}" "mkdir -p '${remote_runtime_dir}/logs'"
  fi

  # Optional existing slides directory (upload if local directory)
  local slides_flag=""
  if [[ -n "${existing_slides_arg}" ]]; then
    if [[ -d "${existing_slides_arg}" ]]; then
      local remote_slides="${remote_runtime_dir}/input/orig_slides"
      ssh "${SSH_OPTS[@]}" "${SSH_HOST}" "mkdir -p '${remote_slides}'"
      rsync -az -e "ssh -p ${SSH_PORT} -o ServerAliveInterval=30 -o BatchMode=yes" "${existing_slides_arg}/" "${SSH_HOST}:${remote_slides}/"
      slides_flag="--existing-slides-dir '${remote_slides}'"
    else
      slides_flag="--existing-slides-dir '${existing_slides_arg}'"
    fi
  fi

  # Optional user questions JSON
  local uq_flag=""
  if [[ -n "${user_q_arg}" ]]; then
    if [[ -f "${user_q_arg}" ]]; then
      local remote_uq="${remote_runtime_dir}/input/user_questions.json"
      scp -P "${SSH_PORT}" "${user_q_arg}" "${SSH_HOST}:${remote_uq}"
      uq_flag="--user-questions-json '${remote_uq}'"
    else
      uq_flag="--user-questions-json '${user_q_arg}'"
    fi
  fi

  # Optional studio profile JSON
  local studio_flag=""
  if [[ -n "${studio_profile_arg}" ]]; then
    if [[ -f "${studio_profile_arg}" && "${studio_profile_arg}" = /* ]]; then
      local remote_sp="${remote_runtime_dir}/input/$(basename "${studio_profile_arg}")"
      ssh "${SSH_OPTS[@]}" "${SSH_HOST}" "mkdir -p '${remote_runtime_dir}/input'"
      scp -P "${SSH_PORT}" "${studio_profile_arg}" "${SSH_HOST}:${remote_sp}"
      studio_flag="--studio-profile '${remote_sp}'"
    else
      studio_flag="--studio-profile '${studio_profile_arg}'"
    fi
  fi

  local extra_cli=""
  if [[ "${resume_flag}" -eq 1 ]]; then
    extra_cli="${extra_cli} --resume"
  fi
  if [[ "${no_question_bridge}" -eq 1 ]]; then
    extra_cli="${extra_cli} --no-question-bridge"
  fi

  local remote_log="${remote_runtime_dir}/logs/${session_id}.log"
  local remote_exit="${remote_runtime_dir}/logs/${session_id}.exit"
  local remote_runner="${remote_runtime_dir}/run_${session_id}.sh"
  local tmux_name="sc_${session_id//[^A-Za-z0-9_]/_}"
  tmux_name="${tmux_name:0:36}"

  echo "[run] Running fail-closed GPU admission preflight for GPU ${gpu} (non-preemption + OOM check)..."
  ssh "${SSH_OPTS[@]}" "${SSH_HOST}" "
set -euo pipefail
$(remote_python_env "${remote_runtime_dir}")
mkdir -p '${remote_runtime_dir}/logs'
cd \"\$RD\"
/platform/conda/bin/python3.12 -m smartcourse.cli check-gpu \
  --gpu '${gpu}' \
  --workload vidu_s3 \
  --clip-dur-s 16 \
  --co-resident qwen4_strata \
  --save-report '${remote_runtime_dir}/logs/gpu_preflight_${session_id}.json'
"
  echo "[run] Launching unified production entry 'smartcourse.cli run-course' for '${session_id}' on Miyun GPU ${gpu}"
  ssh "${SSH_OPTS[@]}" "${SSH_HOST}" "
set -euo pipefail
mkdir -p '${remote_runtime_dir}/logs' '${remote_runtime_dir}/tmp' '${remote_runtime_dir}/cache/xdg'
if [[ '${resume_flag}' -eq 0 && -e '${remote_runtime_dir}/sessions/${session_id}' ]]; then
  echo '[run] Refusing to overwrite existing session directory without --resume: ${remote_runtime_dir}/sessions/${session_id}' >&2
  exit 1
fi
rm -f '${remote_exit}'
cat > '${remote_runner}' <<'RUNNER_EOF'
#!/usr/bin/env bash
set -euo pipefail
trap 'rc=\$?; echo \"\$rc\" > \"${remote_exit}\"' EXIT
$(remote_python_env "${remote_runtime_dir}")
cd \"\$RD\"
echo \"[RUN_COURSE] Starting ${session_id} at \$(date)\" | tee '${remote_log}'
/platform/conda/bin/python3.12 -u -m smartcourse.cli run-course \
  --session-id '${session_id}' \
  --pptx '${remote_pptx}' \
  --runtime-dir '${remote_runtime_dir}' \
  ${slides_flag} \
  ${uq_flag} \
  ${studio_flag} \
  --live-llm \
  --tts '${tts_mode}' \
  --manim \
  --vidu \
  --compose-mp4 \
  --student-voice \
  --require-real-asr \
  --max-auto-inserts '${max_auto_inserts}' \
  --student-level '${student_level}' \
  --gpu '${gpu}' \
  ${extra_cli} \
  >> '${remote_log}' 2>&1
echo \"[RUN_COURSE_EXIT_OK] ${session_id} at \$(date)\" >> '${remote_log}'
RUNNER_EOF
chmod +x '${remote_runner}'
if [[ '${use_tmux}' -eq 1 ]]; then
  tmux kill-session -t '${tmux_name}' 2>/dev/null || true
  touch '${remote_log}'
  tmux new-session -d -s '${tmux_name}' \"bash '${remote_runner}'\"
  echo \"[run] Launched in tmux session ${tmux_name} (log=${remote_log})\"
  tail -n +1 -f '${remote_log}' &
  TAIL_PID=\$!
  while tmux has-session -t '${tmux_name}' 2>/dev/null; do
    sleep 3
  done
  sleep 1
  kill \"\$TAIL_PID\" 2>/dev/null || true
  wait \"\$TAIL_PID\" 2>/dev/null || true
  RC=\$(cat '${remote_exit}' 2>/dev/null || echo 1)
  if [[ \"\$RC\" != \"0\" ]]; then
    echo \"[run] FAILED: ${session_id} exited with code \$RC\" >&2
    exit \"\$RC\"
  fi
else
  bash '${remote_runner}'
  tail -n 40 '${remote_log}'
fi
"

  if [[ "${no_pull}" -eq 0 ]]; then
    local local_sess="${SC_ROOT}/.runtime/${session_id}/${session_id}"
    mkdir -p "${local_sess}"
    echo "[run] Pulling all production artifacts to local ${local_sess}"
    rsync -az \
      --include 'final_lecture.mp4' \
      --include 'final_lecture_timeline.json' \
      --include 'run_inputs.json' \
      --include 'compiled_course.json' \
      --include 'compiled/' \
      --include 'compiled/compiled_course.json' \
      --include 'course_plan.json' \
      --include 'math_execution.json' \
      --include 'measured_audio_timeline.json' \
      --include 'dag_dp_schedule.json' \
      --include 'execution_trace.json' \
      --include 'cache_report.json' \
      --include 'five_layer_cache_summary.json' \
      --include 'validation_report.json' \
      --include 'final_package_gate.json' \
      --include 'session_summary.json' \
      --include 'state_history_tree.json' \
      --include 'turn_*/' \
      --include 'turn_*/artifact.json' \
      --include 'turn_*/*_gate.json' \
      --include 'turn_*/asr_audit.json' \
      --include 'turn_*/student_asr_audit.json' \
      --include 'turn_*/bridge_asr_audit.json' \
      --include 'turn_*/audio/' \
      --include 'turn_*/audio/merged_turn.wav' \
      --include 'turn_*/student_q_audio/' \
      --include 'turn_*/student_q_audio/merged_turn.wav' \
      --include 'turn_*/question_bridge_audio/' \
      --include 'turn_*/question_bridge_audio/merged_turn.wav' \
      --exclude '*' \
      -e "ssh -p ${SSH_PORT} -o ServerAliveInterval=30 -o BatchMode=yes" \
      "${SSH_HOST}:${remote_runtime_dir}/sessions/${session_id}/" \
      "${local_sess}/"
  fi
}

cmd_eval() {
  local gpu="0"
  local m3_dir="${SC_ROOT}/.runtime/ch4_full_deck_1080p"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --gpu) gpu="$2"; shift 2 ;;
      --m3-dir) m3_dir="$2"; shift 2 ;;
      *) echo "Unknown arg: $1" >&2; usage; exit 1 ;;
    esac
  done

  export TMPDIR="${SC_ROOT}/.runtime/tmp/eval_pipeline"
  export TEMP="${TMPDIR}"
  export TMP="${TMPDIR}"
  mkdir -p "${TMPDIR}"

  cd "${SC_ROOT}"
  PYTHONPATH=src python3 -u src/smartcourse/eval/miyun_real_eval.py \
    --ssh-tunnel \
    --ssh-host "${SSH_HOST}" \
    --ssh-port "${SSH_PORT}" \
    --gpu-index "${gpu}" \
    --m3-dir "${m3_dir}"

  PYTHONPATH=src python3 - <<'PY'
from pathlib import Path
from smartcourse.scheduler import save_calibrated_scheduler

runs = sorted(Path(".runtime/eval/runs").glob("eval_*/eval_results.json"))
assert runs, "No eval_results.json found"
latest = runs[-1]
sessions = [p for p in sorted(Path(".runtime").glob("nankai_repair_v*/nankai_physics_24slides_repair_v*")) if p.is_dir()]
save_calibrated_scheduler(latest, Path("configs/calibrated_scheduler.json"), session_dirs=sessions)
PY
}

cmd_publish_fh() {
  echo "[publish-fh] Mirroring production code, configs, scripts to local & Miyun fh/smartcourse"
  mkdir -p "${LOCAL_FH_DIR}"
  rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' "${SC_ROOT}/src/" "${LOCAL_FH_DIR}/src/"
  rsync -a --delete "${SC_ROOT}/configs/" "${LOCAL_FH_DIR}/configs/"
  rsync -a --delete "${SC_ROOT}/scripts/" "${LOCAL_FH_DIR}/scripts/"
  cmd_deploy
}

SUBCMD="${1:-}"
if [[ -z "${SUBCMD}" ]]; then
  usage
  exit 1
fi
shift
case "${SUBCMD}" in
  deploy) cmd_deploy "$@" ;;
  run) cmd_run "$@" ;;
  eval) cmd_eval "$@" ;;
  publish-fh) cmd_publish_fh "$@" ;;
  *) echo "Unknown subcommand: ${SUBCMD}" >&2; usage; exit 1 ;;
esac
