"""Single-GPU Staged Suite Runner on Volcano Persistent Storage (Dev Set vs Frozen Blind Set).

Strictly enforces:
- Single physical GPU across all project processes (serializes Qwen4-35B-A3B-Strata, CosyVoice 3, Vidu S3).
- Persistent directories only under DEV_ROOT (never /tmp or /var/tmp).
- Strict separation between `--suite dev4` (4 dev decks, 46 pages) and `--suite blind_nankai`
  (frozen-code blind test on Nankai Physics, 24 complete pages — never tuned after inspection).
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
from pathlib import Path
from typing import Any

NEW_ROOT = Path("/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_qwen4_live_20261227")
DEV_ROOT = NEW_ROOT / "dev_sync_engine"
AB = NEW_ROOT / "assets_bundle"
SC_SRC = NEW_ROOT / "smartcourse/src"
PY = NEW_ROOT / "envs/py312_conda/bin/python3.12"
UNSEEN8 = Path("/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_teach_20261227/unseen8_20261227_2256/inputs")

SUITES: dict[str, list[dict[str, Any]]] = {
    "all8": [
        {
            "name": "01_stanford_interactive_graphics",
            "title": "Stanford CS106AX Interactive Graphics",
            "pptx": str(UNSEEN8 / "01-stanax-04-Interactive-Graphics.pptx"),
            "max_slides": None,  # 13 pages complete
        },
        {
            "name": "02_uw_conditional_prob_ch1",
            "title": "UW CSE312 Conditional Probability",
            "pptx": str(UNSEEN8 / "02-prob-05-conditional.pptx"),
            "max_slides": 15,  # 15 pages Ch.1 (6x6 tables + OMML)
        },
        {
            "name": "03_wpi_present_data",
            "title": "WPI Presenting Data Visually",
            "pptx": str(UNSEEN8 / "03-wpi-present-data.pptx"),
            "max_slides": 15,  # 15 pages (charts & visual figures)
        },
        {
            "name": "04_uiuc_type_systems",
            "title": "UIUC Programming Languages: Type Systems",
            "pptx": str(UNSEEN8 / "04-ill-11-12-type-systems.pptx"),
            "max_slides": 15,  # 15 pages (code & formal type rules)
        },
        {
            "name": "05_oregon_cis441_graphics",
            "title": "Oregon CIS441 Computer Graphics Pipeline",
            "pptx": str(UNSEEN8 / "05-oregon-CIS441_Lec5_S21.pptx"),
            "max_slides": 15,  # 15 pages (heavy native anim + flowcharts)
        },
        {
            "name": "06_berkeley_astro_cmb",
            "title": "UC Berkeley Cosmic Microwave Background",
            "pptx": str(UNSEEN8 / "06-astro-cmb.pptx"),
            "max_slides": None,  # 9 pages complete (dark/light plots)
        },
        {
            "name": "07_texas_black_holes",
            "title": "UT Austin Gravitational Lensing & Black Holes",
            "pptx": str(UNSEEN8 / "07-texas-GL-BH-Intro-2013.pptx"),
            "max_slides": 15,  # 15 pages (native anim + astronomy diagrams)
        },
        {
            "name": "08_bio_grain_rselected",
            "title": "Ecology: Grain & r-Selected Species",
            "pptx": str(UNSEEN8 / "08-bio-grain-and-rselected.pptx"),
            "max_slides": None,  # 3 pages complete
        },
    ],
    "dev4": [
        {
            "name": "01_stanford_interactive_graphics",
            "title": "Stanford CS106AX Interactive Graphics",
            "pptx": str(UNSEEN8 / "01-stanax-04-Interactive-Graphics.pptx"),
            "max_slides": None,  # complete 13 pages
        },
        {
            "name": "02_berkeley_astro_cmb",
            "title": "UC Berkeley Cosmic Microwave Background",
            "pptx": str(UNSEEN8 / "06-astro-cmb.pptx"),
            "max_slides": None,  # complete 9 pages
        },
        {
            "name": "03_zh_neural_networks",
            "title": "人工神经网络与深度学习基础",
            "pptx": str(NEW_ROOT / "smartcourse/benchmarks/01_neural_networks/source_deck.pptx"),
            "max_slides": None,  # complete 9 pages
        },
        {
            "name": "04_uw_conditional_prob_ch1",
            "title": "UW CSE312 Conditional Probability (Ch.1)",
            "pptx": str(UNSEEN8 / "02-prob-05-conditional.pptx"),
            "max_slides": 15,  # chapter 1 (15 pages, includes 6x6 native tables + OMML)
        },
    ],
    "blind_nankai": [
        {
            "name": "05_blind_nankai_physics",
            "title": "南开大学质点力学：矢量与坐标",
            "pptx": str(NEW_ROOT / "inputs/decks/nankai_lizubin_02_质点力学-1_矢量与坐标.pptx"),
            "max_slides": None,  # complete 24 pages (strict blind test!)
        }
    ],
}

PROXY_VARS = ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY")


def pick_best_free_gpu(min_free_mib: int = 24000) -> tuple[int, int]:
    out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=index,memory.free", "--format=csv,noheader,nounits"],
        text=True,
    )
    cands = []
    for line in out.strip().splitlines():
        ps = [x.strip() for x in line.split(",")]
        if len(ps) == 2:
            cands.append((int(ps[0]), int(ps[1])))
    cands.sort(key=lambda x: x[1], reverse=True)
    if not cands or cands[0][1] < min_free_mib:
        raise RuntimeError(f"No GPU with >= {min_free_mib} MiB free VRAM available: {cands}")
    return cands[0]


def start_qwen4_strata(gpu_id: int, port: int, free_mib: int) -> tuple[subprocess.Popen, str]:
    base_cfg = json.loads((AB / "configs/qwen4_h20_gpu1_p17902.json").read_text(encoding="utf-8"))
    cfg_dir = DEV_ROOT / "configs"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = DEV_ROOT / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    log_dir = DEV_ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    # Adapt vram reserve cleanly so Strata fits comfortably in free VRAM without crowding neighbors
    reserve_mib = 12288 if free_mib >= 42000 else 8192
    new_args = []
    skip_next = False
    for i, a in enumerate(base_cfg["args"]):
        if skip_next:
            skip_next = False
            continue
        if a == "--gpu":
            new_args.extend(["--gpu", str(gpu_id)])
            skip_next = True
        elif a == "--vram-reserve-mib":
            new_args.extend(["--vram-reserve-mib", str(reserve_mib)])
            skip_next = True
        else:
            new_args.append(a)
    base_cfg["args"] = new_args
    base_cfg["gpu"] = gpu_id
    base_cfg["port"] = port
    base_cfg["log"] = str(log_dir / f"qwen4_dev_gpu{gpu_id}_p{port}_engine.log")
    base_cfg["thinking"] = "off"
    base_cfg["effort"] = "medium"
    if isinstance(base_cfg.get("vision"), dict):
        base_cfg["vision"]["max_tokens"] = 1536
        base_cfg["vision"]["gpu"] = True

    cfg_p = cfg_dir / f"qwen4_dev_gpu{gpu_id}_p{port}.json"
    cfg_p.write_text(json.dumps(base_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    q_env = os.environ.copy()
    for k in PROXY_VARS:
        q_env.pop(k, None)
    q_env.pop("CUDA_VISIBLE_DEVICES", None)
    q_env.update(
        {
            "NO_PROXY": "127.0.0.1,localhost",
            "no_proxy": "127.0.0.1,localhost",
            "TMPDIR": str(tmp_dir),
            "TEMP": str(tmp_dir),
            "TMP": str(tmp_dir),
            "XDG_CACHE_HOME": str(DEV_ROOT / "cache/xdg"),
            "PYTHONPATH": str(AB / "envs/cosyvoice3/lib/python3.12/site-packages"),
            "LD_LIBRARY_PATH": f"{AB}/envs/cuda-compat-12-9/usr/local/cuda-12.9/compat:{AB}/tools/strata/q4_lite",
            "STRATA_PREFILL_CPU_SHARE": "auto",
            "CUDA_CACHE_DISABLE": "0",
            "CUDA_CACHE_PATH": str(NEW_ROOT / "cache/nv_compute_cache"),
            "CUDA_CACHE_MAXSIZE": "2147483648",
        }
    )

    qlog = log_dir / f"qwen4_dev_gpu{gpu_id}_p{port}.log"
    qlf = qlog.open("a", encoding="utf-8")
    proc = subprocess.Popen(
        [
            str(PY),
            str(AB / "tools/strata/control/strata.py"),
            "serve",
            "--profile",
            str(cfg_p),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--ready-file",
            str(tmp_dir / f"qwen4_dev_{port}.ready"),
        ],
        cwd=str(AB / "tools/strata/control"),
        env=q_env,
        stdout=qlf,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    print(f"[Qwen4-Strata] Launching on GPU {gpu_id} (free={free_mib} MiB, reserve={reserve_mib} MiB) port {port} pid={proc.pid}", flush=True)
    url = f"http://127.0.0.1:{port}/v1"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    t0 = time.time()
    while time.time() - t0 < 1500.0:
        if proc.poll() is not None:
            raise RuntimeError(f"Qwen4-Strata exited early rc={proc.returncode}; see {qlog}")
        try:
            with opener.open(url + "/models", timeout=3.0) as r:
                if r.status == 200:
                    print(f"[Qwen4-Strata] Ready at {url} in {time.time() - t0:.1f}s!", flush=True)
                    return proc, url
        except Exception:
            pass
        time.sleep(3.0)
    stop_proc_group(proc)
    raise TimeoutError(f"Qwen4-Strata startup timeout on GPU {gpu_id}; see {qlog}")


def stop_proc_group(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    if proc.poll() is None:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:
            proc.terminate()
        try:
            proc.wait(timeout=30.0)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                proc.kill()
            proc.wait(timeout=10.0)
    time.sleep(3.0)  # allow GPU memory teardown cleanly before next GPU stage


def _run_pipeline_stage(
    course: dict[str, Any],
    stage: str,
    *,
    planner: str = "gemini",
    gemini_model: str = "gemini-helium",
    qwen4_url: str = "",
    gpu: str = "1",
    no_vidu: bool = False,
) -> None:
    out_dir = DEV_ROOT / "runs" / course["name"]
    cmd = [
        str(PY),
        "-m",
        "dev.sync_engine.pipeline",
        "--stage",
        stage,
        "--pptx",
        course["pptx"],
        "--course-name",
        course["name"],
        "--course-title",
        course["title"],
        "--out-dir",
        str(out_dir),
        "--dev-root",
        str(DEV_ROOT),
        "--smartcourse-src",
        str(SC_SRC),
        "--assets-bundle",
        str(AB),
        "--cosyvoice-python",
        str(PY),
        "--planner",
        planner,
        "--gemini-model",
        gemini_model,
        "--gpu",
        str(gpu),
    ]
    if course.get("max_slides") is not None:
        cmd += ["--max-slides", str(course["max_slides"])]
    if qwen4_url:
        cmd += ["--qwen4-url", qwen4_url]
    if no_vidu:
        cmd += ["--no-vidu"]

    env = os.environ.copy()
    for k in PROXY_VARS:
        env.pop(k, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["TMPDIR"] = str(DEV_ROOT / "tmp")
    env["TEMP"] = str(DEV_ROOT / "tmp")
    env["TMP"] = str(DEV_ROOT / "tmp")
    env["SMARTCOURSE_ASSETS_ROOT"] = str(AB)
    env["FONTCONFIG_FILE"] = str(DEV_ROOT / "lo_fonts.conf")
    py_deps = "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_teach_20261227/deps"
    env["PYTHONPATH"] = ":".join(
        [
            str(DEV_ROOT / "src"),
            str(SC_SRC),
            py_deps,
            str(AB / "envs/smartcourse-u22-overlay"),
            str(AB / "envs/cosyvoice3/lib/python3.12/site-packages"),
        ]
    )
    subprocess.run(cmd, env=env, check=True)


def stop_pid_group(pid: int | None) -> None:
    if pid is None:
        return
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", errors="ignore")
    except Exception:
        return
    if "strata.py" not in cmdline or "serve" not in cmdline:
        return
    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    except Exception:
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:
            return
    for _ in range(30):
        try:
            os.kill(pid, 0)
            time.sleep(1.0)
        except OSError:
            break
    else:
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except Exception:
            pass
    time.sleep(3.0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=["all8", "dev4", "blind_nankai"], required=True)
    ap.add_argument("--stages", default="analyze,plan,tts_align,audit_render,compose")
    ap.add_argument("--planner", choices=["gemini", "qwen4"], default="gemini")
    ap.add_argument("--gemini-model", default="gemini-helium")
    ap.add_argument("--qwen4-port", type=int, default=17921)
    ap.add_argument("--attach-qwen4-url", default="")
    ap.add_argument("--stop-qwen4-pid", type=int, default=None)
    ap.add_argument("--gpu", type=int, default=None, help="Optional pinned GPU index; otherwise auto-picks highest free VRAM.")
    ap.add_argument("--no-vidu", action="store_true")
    args = ap.parse_args()

    courses = SUITES[args.suite]
    wanted = [s.strip() for s in args.stages.split(",") if s.strip()]

    # Stage 1: CPU Analyze (0 GPU)
    if "analyze" in wanted:
        for c in courses:
            _run_pipeline_stage(c, "analyze", planner=args.planner, gemini_model=args.gemini_model)

    # Stage 2: Gemini Helium API (0 GPU on Volcano!) or Legacy Qwen4
    if "plan" in wanted:
        if args.planner == "gemini":
            for c in courses:
                _run_pipeline_stage(c, "plan", planner="gemini", gemini_model=args.gemini_model)
        else:
            if args.attach_qwen4_url:
                q_proc, q_url = None, args.attach_qwen4_url
                gpu_id = args.gpu if args.gpu is not None else 0
            else:
                gpu_id, free_mib = (args.gpu, 45000) if args.gpu is not None else pick_best_free_gpu(26000)
                q_proc, q_url = start_qwen4_strata(gpu_id, args.qwen4_port, free_mib)
            try:
                for c in courses:
                    _run_pipeline_stage(c, "plan", planner="qwen4", qwen4_url=q_url, gpu=str(gpu_id))
            finally:
                if q_proc is not None:
                    stop_proc_group(q_proc)
                elif args.stop_qwen4_pid and "audit_render" not in wanted:
                    stop_pid_group(args.stop_qwen4_pid)

    # Stage 3: CosyVoice 3 TTS + CPU SenseVoice CTC DP Alignment (1 GPU sequentially)
    if "tts_align" in wanted:
        gpu_id, _ = (args.gpu, 45000) if args.gpu is not None else pick_best_free_gpu(16000)
        for c in courses:
            _run_pipeline_stage(c, "tts_align", planner=args.planner, gemini_model=args.gemini_model, gpu=str(gpu_id))

    # Stage 4: Hard Programmatic Gates + Render + Gemini Helium MP4 Audit (0 GPU on Volcano!)
    if "audit_render" in wanted:
        if args.planner == "gemini":
            for c in courses:
                _run_pipeline_stage(c, "audit_render", planner="gemini", gemini_model=args.gemini_model)
        else:
            if args.attach_qwen4_url:
                q_proc, q_url = None, args.attach_qwen4_url
                gpu_id = args.gpu if args.gpu is not None else 0
            else:
                gpu_id, free_mib = (args.gpu, 45000) if args.gpu is not None else pick_best_free_gpu(26000)
                q_proc, q_url = start_qwen4_strata(gpu_id, args.qwen4_port, free_mib)
            try:
                for c in courses:
                    _run_pipeline_stage(c, "audit_render", planner="qwen4", qwen4_url=q_url, gpu=str(gpu_id))
            finally:
                if q_proc is not None:
                    stop_proc_group(q_proc)
                elif args.stop_qwen4_pid:
                    stop_pid_group(args.stop_qwen4_pid)

    # Stage 5: Studio Vidu S3 Anchor + Fullscreen Dynamic PPT Master Composition (1 GPU)
    if "compose" in wanted:
        gpu_id, _ = (args.gpu, 45000) if args.gpu is not None else pick_best_free_gpu(24000)
        for c in courses:
            _run_pipeline_stage(c, "compose", planner=args.planner, gemini_model=args.gemini_model, gpu=str(gpu_id), no_vidu=args.no_vidu)

    print(f"=== SUITE {args.suite} COMPLETE ({wanted}) ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
