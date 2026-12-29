"""Single-GPU Qwen4-35B-A3B-Strata Vision -> CosyVoice 3 -> SenseVoice pipeline runner on Volcano."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

FH = Path("/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh")
LIVE = FH / "smartcourse_qwen4_live_20261227"
TEACH = FH / "smartcourse_teach_20261227"
AB = LIVE / "assets_bundle"
SYNC = LIVE / "sync_v2_unseen8"
PY = str(LIVE / "envs/py312_conda/bin/python3.12")
PROXY_VARS = ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY")


def strip_proxies(env: dict[str, str]) -> dict[str, str]:
    for k in PROXY_VARS:
        env.pop(k, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    return env


def pick_best_gpu(min_free_mib: int = 68000) -> tuple[int, int, int]:
    """Select one single GPU with >= min_free_mib free VRAM, preferring lowest util then highest free VRAM."""
    out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=index,memory.used,memory.free,utilization.gpu", "--format=csv,noheader,nounits"],
        text=True,
    )
    cands: list[tuple[int, int, int, int]] = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 4:
            idx, used, free, util = int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3])
            if free >= min_free_mib:
                cands.append((util, -free, idx, used))
    if not cands:
        raise RuntimeError(f"No GPU with >= {min_free_mib} MiB free VRAM available:\n{out}")
    cands.sort()
    util, neg_free, idx, used = cands[0]
    return idx, used, -neg_free


def gpu_mem_used(gpu: int) -> int:
    out = subprocess.check_output(
        ["nvidia-smi", "-i", str(gpu), "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
        text=True,
    ).strip()
    return int(out.splitlines()[0].strip())


def wait_ready(url: str, proc: subprocess.Popen, timeout_s: float = 1200.0) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if proc.poll() is not None:
            return False
        try:
            with opener.open(url, timeout=3.0) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(3.0)
    return False


def stop_proc_group(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        proc.terminate()
    try:
        proc.wait(timeout=45.0)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            proc.kill()
        proc.wait(timeout=15.0)


def main() -> int:
    # 1. Clean any prior non-Qwen4 grounding artifacts completely
    for rel in (
        "vlm_grounding_results.json",
        "qwen4_vision_grounding_results.json",
        "pre_audio_plans.json",
        "tts_repair_jobs.json",
        "plan_summary.json",
        "repaired_audio",
        "courses",
    ):
        p = SYNC / rel
        if p.is_dir():
            shutil.rmtree(p)
        elif p.is_file():
            p.unlink()

    tmp_dir = SYNC / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    cache_xdg = LIVE / "cache/xdg_sync_v2"
    cache_xdg.mkdir(parents=True, exist_ok=True)
    (LIVE / "cache/nv_compute_cache").mkdir(parents=True, exist_ok=True)

    gpu, base_used, base_free = pick_best_gpu(min_free_mib=68000)
    port = 17910 + gpu
    print(f"[PIPELINE] Selected single H20 GPU {gpu} (used={base_used} MiB, free={base_free} MiB), Qwen4 port={port}", flush=True)

    # Build GPU-pinned profile from existing verified Qwen4 H20 profile
    base_prof = json.loads((AB / "configs/qwen4_h20_gpu0_p17901.json").read_text(encoding="utf-8"))
    prof = dict(base_prof)
    prof["gpu"] = gpu
    prof["port"] = port
    prof["host"] = "127.0.0.1"
    prof["log"] = str(tmp_dir / f"qwen4_sync_v2_gpu{gpu}_p{port}_engine.log")
    new_args = list(prof.get("args", []))
    reserve_mib = 16384 if base_free >= 80000 else 10240
    for i in range(len(new_args) - 1):
        if new_args[i] == "--gpu":
            new_args[i + 1] = str(gpu)
        elif new_args[i] == "--vram-reserve-mib":
            new_args[i + 1] = str(reserve_mib)
    prof["args"] = new_args
    prof_path = tmp_dir / f"qwen4_sync_v2_gpu{gpu}_p{port}.json"
    prof_path.write_text(json.dumps(prof, ensure_ascii=False, indent=2), encoding="utf-8")

    compat_lib = str(AB / "envs/cuda-compat-12-9/usr/local/cuda-12.9/compat")
    q4_lib = str(AB / "tools/strata/q4_lite")
    q_env = strip_proxies(os.environ.copy())
    q_env.pop("CUDA_VISIBLE_DEVICES", None)
    q_env.update({
        "TMPDIR": str(tmp_dir),
        "TEMP": str(tmp_dir),
        "TMP": str(tmp_dir),
        "XDG_CACHE_HOME": str(cache_xdg),
        "PYTHONPATH": str(AB / "envs/cosyvoice3/lib/python3.12/site-packages"),
        "LD_LIBRARY_PATH": f"{compat_lib}:{q4_lib}",
        "STRATA_PREFILL_CPU_SHARE": "auto",
        "CUDA_CACHE_DISABLE": "0",
        "CUDA_CACHE_PATH": str(LIVE / "cache/nv_compute_cache"),
        "CUDA_CACHE_MAXSIZE": "2147483648",
    })

    qlog = tmp_dir / f"qwen4_sync_v2_gpu{gpu}_p{port}.stdout.log"
    ready_file = tmp_dir / f"qwen4_{port}.ready"
    ready_file.unlink(missing_ok=True)

    q_proc: subprocess.Popen | None = None
    try:
        print(f"[STAGE 1] Launching Qwen4-35B-A3B-Strata Vision on GPU {gpu}:{port}...", flush=True)
        t_start = time.time()
        with qlog.open("w", encoding="utf-8") as qlf:
            q_proc = subprocess.Popen(
                [
                    PY,
                    str(AB / "tools/strata/control/strata.py"),
                    "serve",
                    "--profile", str(prof_path),
                    "--host", "127.0.0.1",
                    "--port", str(port),
                    "--ready-file", str(ready_file),
                ],
                cwd=str(AB / "tools/strata/control"),
                env=q_env,
                stdout=qlf,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        if not wait_ready(f"http://127.0.0.1:{port}/v1/models", q_proc, timeout_s=1200.0):
            tail = qlog.read_text(encoding="utf-8", errors="replace")[-1500:] if qlog.is_file() else ""
            raise RuntimeError(f"Qwen4 Strata failed to start on GPU {gpu}:{port}. Log tail:\n{tail}")
        print(f"[STAGE 1] Qwen4-35B-A3B-Strata READY in {time.time() - t_start:.1f}s (GPU {gpu} mem={gpu_mem_used(gpu)} MiB)", flush=True)

        # Run universal_ground_and_repair.py --stage plan_and_vlm against Qwen4 Vision endpoint
        py_env = strip_proxies(os.environ.copy())
        py_env.pop("LD_LIBRARY_PATH", None)
        py_env.update({
            "TMPDIR": str(tmp_dir),
            "TEMP": str(tmp_dir),
            "TMP": str(tmp_dir),
            "CUDA_VISIBLE_DEVICES": "",
            "PYTHONPATH": f"{TEACH}/src:{TEACH}/deps:{AB}/envs/smartcourse-u22-overlay:{AB}/envs/manim-u22-overlay:{AB}/envs/cosyvoice3/lib/python3.12/site-packages:{LIVE}/smartcourse/src",
            "SMARTCOURSE_SENSEVOICE_DIR": str(AB / "models/locraftapp/vidu-s3-avatar-mini-int4/asr/sensevoice-small-int8"),
        })
        subprocess.run(
            [
                PY, "-u", str(SYNC / "src/universal_ground_and_repair.py"),
                "--stage", "plan_and_vlm",
                "--qwen4-url", f"http://127.0.0.1:{port}/v1/chat/completions",
            ],
            env=py_env,
            check=True,
        )
    finally:
        print(f"[STAGE 1] Stopping Qwen4 Strata on GPU {gpu}...", flush=True)
        stop_proc_group(q_proc)
        for _ in range(30):
            if gpu_mem_used(gpu) <= base_used + 1500:
                break
            time.sleep(1.0)
        print(f"[STAGE 1] GPU {gpu} memory after stop: {gpu_mem_used(gpu)} MiB (baseline={base_used} MiB)", flush=True)

    # 2. Stage 2: CosyVoice 3 TTS for repaired beats (sequentially on the SAME single GPU!)
    tts_jobs = json.loads((SYNC / "tts_repair_jobs.json").read_text(encoding="utf-8"))
    print(f"[STAGE 2] TTS repair jobs count: {len(tts_jobs)}", flush=True)
    if tts_jobs:
        subprocess.run(
            ["bash", "voice.sh", str(gpu), str(SYNC / "tts_repair_jobs.json"), str(SYNC / "repaired_audio")],
            cwd=str(TEACH),
            check=True,
        )
        print(f"[STAGE 2] GPU {gpu} memory after CosyVoice 3: {gpu_mem_used(gpu)} MiB", flush=True)

    # 3. Stage 3: CPU SenseVoice alignment + exact 48 kHz WAV assembly + final sync_v2_plan.json
    print("[STAGE 3] Finalizing audio, SenseVoice timestamps, and 8-course plans...", flush=True)
    fin_env = strip_proxies(os.environ.copy())
    fin_env.pop("LD_LIBRARY_PATH", None)
    fin_env.update({
        "TMPDIR": str(tmp_dir),
        "TEMP": str(tmp_dir),
        "TMP": str(tmp_dir),
        "CUDA_VISIBLE_DEVICES": "",
        "PYTHONPATH": f"{TEACH}/src:{TEACH}/deps:{AB}/envs/smartcourse-u22-overlay:{AB}/envs/manim-u22-overlay:{AB}/envs/cosyvoice3/lib/python3.12/site-packages:{LIVE}/smartcourse/src",
        "SMARTCOURSE_SENSEVOICE_DIR": str(AB / "models/locraftapp/vidu-s3-avatar-mini-int4/asr/sensevoice-small-int8"),
    })
    subprocess.run(
        [PY, "-u", str(SYNC / "src/universal_ground_and_repair.py"), "--stage", "finalize"],
        env=fin_env,
        check=True,
    )
    print(f"[PIPELINE DONE] Final GPU {gpu} mem={gpu_mem_used(gpu)} MiB", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
