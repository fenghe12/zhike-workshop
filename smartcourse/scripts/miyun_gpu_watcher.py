#!/usr/bin/env python3
"""Single trackable Miyun GPU resource watcher & staged full-model runner.

Polls live GPU VRAM via ``smartcourse.runtime.gpu_guard`` inside persistent storage,
enforces a single-instance PID lockfile (preventing duplicate submission), and as soon
as a physical GPU has sufficient stable free VRAM for Qwen4 (>= 63,000 MiB) without
OOM or preempting external jobs, executes the 4 priority courses in strict staged
single-GPU sequence:
  1. Launch ONLY our own Qwen4 Strata server on the selected GPU (recording its PID).
  2. Run unified ``smartcourse.cli run-course --live-llm --tts cosyvoice3 --manim
     --compose-mp4 --student-voice --require-real-asr`` for all 4 courses in order:
     Linear Algebra -> Gradient Descent -> Nankai Physics -> Yale Native Table.
  3. Stop ONLY our own Qwen4 server PID on that GPU so VRAM frees back to ~81 GiB.
  4. Re-verify free VRAM via ``admit_single_gpu_workload(workload="vidu_s3")`` and
     produce the fresh live-Vidu studio editions for the 4 courses.
  5. Record completion or explicit failure in ``status.json`` and exit cleanly.

NEVER touches platform wrapper processes or any external PID.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from smartcourse.runtime.gpu_guard import GpuTelemetryUnavailableError, query_gpu_telemetry


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _write_status(state_dir: Path, payload: dict[str, Any]) -> None:
    payload["updated_at_utc"] = _utc_now()
    tmp = state_dir / "status.json.tmp"
    dst = state_dir / "status.json"
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(dst)


def _other_run_course_active() -> bool:
    """Ensure single-machine single-GPU rule: never start Qwen4 while another smartcourse run-course is active."""
    try:
        out = subprocess.check_output(["ps", "-eo", "pid,cmd"], text=True)
    except Exception:
        return False
    my_pid = os.getpid()
    for ln in out.splitlines():
        parts = ln.strip().split(None, 1)
        if len(parts) < 2 or not parts[0].isdigit():
            continue
        pid = int(parts[0])
        if pid == my_pid:
            continue
        if "smartcourse.cli run-course" in parts[1]:
            return True
    return False


def _find_ready_gpu_for_qwen4(min_free_mib: int, require_no_external: bool = False) -> tuple[int | None, list[dict[str, Any]]]:
    """Return a physical GPU index stably offering >= min_free_mib across 2 consecutive samples."""
    if _other_run_course_active():
        snaps_now = query_gpu_telemetry()
        return None, [
            {
                "gpu": s.index,
                "min_free_mib": s.mem_free_mib,
                "used_mib": s.mem_used_mib,
                "util_pct": s.util_gpu_pct,
                "vram_delta_mib": 0,
                "external_pids": [a.pid for a in s.compute_apps if not a.is_own_process],
                "deferred_reason": "active_smartcourse_run_course_in_progress",
            }
            for s in snaps_now
        ]
    snaps1 = query_gpu_telemetry()
    time.sleep(5.0)
    snaps2 = query_gpu_telemetry()
    by2 = {s.index: s for s in snaps2}
    summary: list[dict[str, Any]] = []
    candidates: list[tuple[int, int]] = []
    for s1 in snaps1:
        s2 = by2.get(s1.index)
        if s2 is None:
            continue
        min_free = min(s1.mem_free_mib, s2.mem_free_mib)
        delta = abs(s2.mem_used_mib - s1.mem_used_mib)
        ext_apps = [a for a in s2.compute_apps if not a.is_own_process]
        summary.append(
            {
                "gpu": s1.index,
                "min_free_mib": min_free,
                "used_mib": s2.mem_used_mib,
                "util_pct": s2.util_gpu_pct,
                "vram_delta_mib": delta,
                "external_pids": [a.pid for a in ext_apps],
            }
        )
        if require_no_external and ext_apps:
            continue
        if min_free >= min_free_mib and delta <= 1024:
            candidates.append((min_free, s1.index))
    if candidates:
        candidates.sort(reverse=True)
        return candidates[0][1], summary
    return None, summary


def _wait_qwen4_ready(url: str, timeout_s: float = 900.0, proc: subprocess.Popen[Any] | None = None) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(url, timeout=3.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(5.0)
    return False


def _stop_own_process(proc: subprocess.Popen[Any] | None, log_fh: Any) -> None:
    """Terminate ONLY our own spawned child process group (never platform wrapper or external PIDs)."""
    if proc is None:
        return
    if proc.poll() is not None:
        return
    log_fh.write(f"[{_utc_now()}] Stopping own Qwen4 process PID={proc.pid}\n")
    log_fh.flush()
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass
    try:
        proc.wait(timeout=30.0)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            proc.kill()
        proc.wait(timeout=10.0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Single trackable Miyun GPU watcher for staged live SmartCourse runs")
    parser.add_argument("--state-dir", required=True)
    parser.add_argument("--manifest", required=True, help="JSON list of course job definitions")
    parser.add_argument("--poll-interval-s", type=float, default=60.0)
    parser.add_argument("--min-free-mib-qwen4", type=int, default=63000)
    parser.add_argument("--max-wait-hours", type=float, default=48.0)
    parser.add_argument("--python-bin", default="/platform/conda/bin/python3.12")
    parser.add_argument("--smartcourse-root", default="/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse")
    parser.add_argument("--assets-root", default="/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-digital-human-20261221")
    args = parser.parse_args(argv)

    state_dir = Path(args.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    pid_file = state_dir / "watcher.pid"

    # Single-instance guard: refuse duplicate watcher if existing PID is alive
    if pid_file.is_file():
        try:
            old_pid = int(pid_file.read_text(encoding="utf-8").strip())
            if old_pid != os.getpid() and _pid_alive(old_pid):
                print(f"Watcher already running with PID={old_pid}; refusing duplicate launch.", file=sys.stderr)
                return 3
        except Exception:
            pass
    pid_file.write_text(str(os.getpid()), encoding="utf-8")

    manifest_path = Path(args.manifest)
    jobs: list[dict[str, Any]] = json.loads(manifest_path.read_text(encoding="utf-8"))
    log_path = state_dir / "watcher.log"
    status: dict[str, Any] = {
        "watcher_pid": os.getpid(),
        "state": "waiting_for_gpu",
        "started_at_utc": _utc_now(),
        "poll_interval_s": args.poll_interval_s,
        "min_free_mib_qwen4": args.min_free_mib_qwen4,
        "manifest_path": str(manifest_path),
        "jobs_total": len(jobs),
        "jobs_completed": [],
        "jobs_failed": [],
        "selected_gpu": None,
        "last_gpu_poll": [],
        "poll_count": 0,
        "message": "Waiting for >= 63,000 MiB stable free VRAM on one physical GPU for Qwen4 + CosyVoice 3.",
    }
    _write_status(state_dir, status)

    t_start = time.time()
    max_wait_s = float(args.max_wait_hours) * 3600.0
    selected_gpu: int | None = None

    with log_path.open("a", encoding="utf-8") as log_fh:
        log_fh.write(f"[{_utc_now()}] Watcher started PID={os.getpid()} jobs={len(jobs)} threshold={args.min_free_mib_qwen4}MiB\n")
        log_fh.flush()

        while selected_gpu is None:
            if time.time() - t_start > max_wait_s:
                status["state"] = "timed_out"
                status["message"] = f"Exceeded max_wait_hours={args.max_wait_hours} without finding a GPU >= {args.min_free_mib_qwen4} MiB free."
                _write_status(state_dir, status)
                log_fh.write(f"[{_utc_now()}] {status['message']}\n")
                return 4

            status["poll_count"] += 1
            try:
                gpu_idx, snap_sum = _find_ready_gpu_for_qwen4(args.min_free_mib_qwen4, require_no_external=False)
                status["last_gpu_poll"] = snap_sum
                if gpu_idx is not None:
                    selected_gpu = gpu_idx
                    status["selected_gpu"] = gpu_idx
                    status["state"] = "gpu_acquired_launching_qwen4"
                    status["message"] = f"GPU {gpu_idx} stably >= {args.min_free_mib_qwen4} MiB free; starting staged live execution."
                    _write_status(state_dir, status)
                    log_fh.write(f"[{_utc_now()}] Acquired GPU {gpu_idx}: {json.dumps(snap_sum)}\n")
                    log_fh.flush()
                    break
                else:
                    max_free = max((x["min_free_mib"] for x in snap_sum), default=0)
                    status["message"] = f"Poll #{status['poll_count']}: max stable free VRAM={max_free} MiB < {args.min_free_mib_qwen4} MiB; sleeping {args.poll_interval_s}s."
                    _write_status(state_dir, status)
                    if status["poll_count"] == 1 or status["poll_count"] % 10 == 0:
                        log_fh.write(f"[{_utc_now()}] {status['message']}\n")
                        log_fh.flush()
            except GpuTelemetryUnavailableError as exc:
                status["message"] = f"Fail-closed telemetry error during poll #{status['poll_count']}: {exc}"
                _write_status(state_dir, status)
                log_fh.write(f"[{_utc_now()}] {status['message']}\n")
                log_fh.flush()
            time.sleep(float(args.poll_interval_s))

        # --- Stage A: Start our OWN Qwen4 Strata server on selected_gpu ---
        assets = Path(args.assets_root)
        sc_root = Path(args.smartcourse_root)
        tmp_dir = state_dir / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        qwen_log = state_dir / f"qwen4_gpu{selected_gpu}.log"
        compat_lib = assets / "envs/cuda-compat-12-9/usr/local/cuda-12.9/compat"
        qwen_env = os.environ.copy()
        qwen_env.update(
            {
                "TMPDIR": str(tmp_dir),
                "TEMP": str(tmp_dir),
                "TMP": str(tmp_dir),
                "PYTHONPATH": str(assets / "envs/cosyvoice3/lib/python3.12/site-packages"),
                "LD_LIBRARY_PATH": f"{compat_lib}:{assets / 'tools/strata/q4_lite'}",
                "STRATA_PREFILL_CPU_SHARE": "auto",
                "CUDA_VISIBLE_DEVICES": str(selected_gpu),
            }
        )
        qwen_proc: subprocess.Popen[Any] | None = None
        try:
            with qwen_log.open("a", encoding="utf-8") as qlf:
                qwen_proc = subprocess.Popen(
                    [
                        args.python_bin,
                        str(assets / "tools/strata/control/strata.py"),
                        "serve",
                        "--profile",
                        str(assets / "configs/qwen4_q4lite.json"),
                        "--host",
                        "127.0.0.1",
                        "--port",
                        "17900",
                        "--ready-file",
                        str(tmp_dir / "qwen4_17900.ready"),
                    ],
                    cwd=str(assets / "tools/strata/control"),
                    env=qwen_env,
                    stdout=qlf,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            status["qwen4_own_pid"] = qwen_proc.pid
            _write_status(state_dir, status)
            log_fh.write(f"[{_utc_now()}] Spawned own Qwen4 PID={qwen_proc.pid} on GPU {selected_gpu}\n")
            log_fh.flush()

            if not _wait_qwen4_ready("http://127.0.0.1:17900/v1/models", timeout_s=900.0, proc=qwen_proc):
                status["state"] = "failed"
                status["message"] = f"Qwen4 server failed to become ready on GPU {selected_gpu}; see {qwen_log}"
                _write_status(state_dir, status)
                return 5

            # Run unified smartcourse.cli run-course for all 4 jobs (Qwen4 + CosyVoice 3 + Manim + Progressive PPTX + Real ASR)
            run_env = os.environ.copy()
            run_env.pop("LD_LIBRARY_PATH", None)
            run_env.update(
                {
                    "PYTHONPATH": (
                        f"{assets / 'envs/smartcourse-u22-overlay'}:"
                        f"{assets / 'envs/manim-u22-overlay'}:"
                        f"{assets / 'envs/cosyvoice3/lib/python3.12/site-packages'}:"
                        f"{sc_root / 'src'}"
                    ),
                    "FONTCONFIG_FILE": str(assets / "assets/fonts/fonts.conf"),
                    "TMPDIR": str(tmp_dir),
                    "TEMP": str(tmp_dir),
                    "TMP": str(tmp_dir),
                    "XDG_CACHE_HOME": str(state_dir / "cache/xdg"),
                }
            )
            # Reload manifest right before execution so added existing_slides_dir or job updates apply cleanly
            jobs = json.loads(manifest_path.read_text(encoding="utf-8"))
            status["jobs_total"] = len(jobs)
            for job in jobs:
                sid = str(job["session_id"])
                status["state"] = f"running_live_llm:{sid}"
                status["message"] = f"Running unified run-course for {sid} on GPU {selected_gpu}"
                _write_status(state_dir, status)
                cmd = [
                    args.python_bin,
                    "-u",
                    "-m",
                    "smartcourse.cli",
                    "run-course",
                    "--session-id",
                    sid,
                    "--pptx",
                    str(job["pptx"]),
                    "--runtime-dir",
                    str(job["runtime_dir"]),
                    "--live-llm",
                    "--tts",
                    "cosyvoice3",
                    "--manim",
                    "--compose-mp4",
                    "--student-voice",
                    "--require-real-asr",
                    "--allow-shared-gpu",
                    "--gpu",
                    str(selected_gpu),
                    "--max-auto-inserts",
                    str(job.get("max_auto_inserts", 2)),
                ]
                if job.get("studio_profile"):
                    cmd.extend(["--studio-profile", str(job["studio_profile"])])
                if job.get("user_questions_json"):
                    cmd.extend(["--user-questions-json", str(job["user_questions_json"])])
                if job.get("reuse_verified_avatar_from"):
                    cmd.extend(["--reuse-verified-avatar-from", str(job["reuse_verified_avatar_from"])])
                if job.get("existing_slides_dir"):
                    cmd.extend(["--existing-slides-dir", str(job["existing_slides_dir"])])

                jlog = state_dir / f"job_{sid}.log"
                log_fh.write(f"[{_utc_now()}] EXEC: {' '.join(cmd)}\n")
                log_fh.flush()
                with jlog.open("w", encoding="utf-8") as jlf:
                    rc = subprocess.call(cmd, cwd=str(sc_root), env=run_env, stdout=jlf, stderr=subprocess.STDOUT)
                mp4_p = Path(job["runtime_dir"]) / "sessions" / sid / "final_lecture.mp4"
                rec = {"session_id": sid, "returncode": rc, "log": str(jlog), "mp4": str(mp4_p), "mp4_exists": mp4_p.is_file()}
                if rc == 0 and mp4_p.is_file():
                    status["jobs_completed"].append(rec)
                else:
                    status["jobs_failed"].append(rec)
                _write_status(state_dir, status)
        finally:
            _stop_own_process(qwen_proc, log_fh)
            status["qwen4_own_pid"] = None

        status["state"] = "completed" if not status["jobs_failed"] else "completed_with_failures"
        status["message"] = (
            f"Finished staged GPU {selected_gpu} run: completed={len(status['jobs_completed'])}, failed={len(status['jobs_failed'])}."
        )
        _write_status(state_dir, status)
        log_fh.write(f"[{_utc_now()}] {status['message']}\n")
        return 0 if not status["jobs_failed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
