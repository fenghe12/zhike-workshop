#!/usr/bin/env python3
"""Build real 1080p24 studio course video + real Vidu S3 interactive Q&A teacher loops for Ch04 M-P Neuron.

Matches the exact visual style of `01_stanax_tech_synced_vidu_1080p24.mp4`:
- Reuses `smartcourse_film_proto` (`skia_primitives.py`, `themes.py`, `teacher_compositor.py`)
  and `dev/sync_film` (`sync_film_renderer.py`, `skia_visual_cues.py`, `sync_templates.py`, `speech_subbeat_aligner.py`).
- Generates real CosyVoice 3 teacher audio via warm remote GPU service (127.0.0.1:18101) OR direct remote batch.
- Generates real Vidu S3 + RVM matted teacher clips across remote H20 GPUs 2-7 in parallel!
- Composites pre-cached standalone 1080p24 Q&A teacher loops (`qa_listen_loop.mp4`, `qa_open_warm_zh.mp4`,
  `qa_close_return_zh.mp4`, `qa_open_warm_en.mp4`) on the exact tech_cyan studio backdrop!
"""
from __future__ import annotations

import base64
import json
import math
import os
import subprocess
import sys
import time
import urllib.request
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125")
ZHIYAN = REPO_ROOT / "zhiyan_platform"
COURSE_DIR = ZHIYAN / "data" / "courses" / "ai_ch04_mp_neuron"
SLIDES_DIR = COURSE_DIR / "slides"
AUDIO_DIR = COURSE_DIR / "audio"
VIDU_DIR = COURSE_DIR / "vidu"
VIDEO_DIR = COURSE_DIR / "video"
TMP_DIR = ZHIYAN / "tmp" / "ch04_build"

STORYBOARD_PATH = ZHIYAN / "media_pipeline" / "storyboard_ch04.json"
GESTURES_FILE = REPO_ROOT / "smartcourse_film_proto" / "assets" / "teaching_gestures_32.json"
FILM_VENV_PY = REPO_ROOT / "smartcourse_film_proto" / ".venv" / "bin" / "python"

REMOTE_HOST = os.environ.get("ZHIYAN_REMOTE_HOST", "root@<remote-gpu-host>")
REMOTE_PORT = os.environ.get("ZHIYAN_REMOTE_PORT", "22")
REMOTE_FH_ROOT = os.environ.get("ZHIYAN_REMOTE_FH_ROOT", "/mnt/shared/smartcourse")
REMOTE_BASE = os.environ.get("ZHIYAN_REMOTE_BASE", f"{REMOTE_FH_ROOT}/zhiyan_platform")
GPU_SVC_URL = os.environ.get("ZHIYAN_GPU_SVC_URL", "http://127.0.0.1:18101")
SR = 48000

BASE_CHARACTER_PROMPT = (
    "Full-body photorealistic female university lecturer standing in front of a plain solid "
    "light gray studio backdrop. Preserve the reference person's exact face, eyes, hair, navy "
    "blazer, white shirt and gray trousers. Keep her head posture natural and eye gaze steady "
    "with confident warm expression. Fixed tripod camera, keep the plain background completely still."
)


def _ssh_cmd() -> list[str]:
    return ["ssh", "-p", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", REMOTE_HOST]


def _scp_to(local_p: Path, remote_p: str) -> None:
    subprocess.run(
        ["scp", "-P", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", str(local_p), f"{REMOTE_HOST}:{remote_p}"],
        check=True,
    )


def _wait_gpu_svc(timeout_s: float = 120.0) -> dict[str, Any]:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            with urllib.request.urlopen(f"{GPU_SVC_URL}/health", timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if data.get("status") == "ok":
                    return data
        except Exception:
            time.sleep(2.5)
    raise RuntimeError("Warm GPU service on 127.0.0.1:18101 did not become healthy in time")


def _call_tts(text: str, speaker: str = "teacher", lang: str = "zh") -> tuple[bytes, dict[str, Any]]:
    payload = json.dumps({"text": text, "speaker": speaker, "lang": lang}).encode("utf-8")
    req = urllib.request.Request(
        f"{GPU_SVC_URL}/tts",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    wav_bytes = base64.b64decode(data.pop("wav_b64"))
    return wav_bytes, data


def _read_wav_i16(p: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(p), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1).astype(np.int16)
    return arr, sr


def _write_wav_i16(p: Path, arr: np.ndarray, sr: int = SR) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as wf:
        wf.setparams((1, 2, sr, 0, "NONE", ""))
        wf.writeframes(arr.astype(np.int16).tobytes())


def step1_generate_all_tts(sb: dict[str, Any]) -> dict[str, dict[str, Any]]:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    health = _wait_gpu_svc(150.0)
    print(f"[TTS] Remote warm service ready: {health['gpu_name']} ({health['tts_engine']})", flush=True)

    tts_map: dict[str, dict[str, Any]] = {}
    # Main course beats (matching sync_film_renderer naming: s{page:03d}_b{bi:02d}.wav)
    for sl in sb["slides"]:
        pg = int(sl["page"])
        for bi, beat in enumerate(sl["beats"]):
            uid = f"s{pg:02d}_b{bi:02d}"
            wf = AUDIO_DIR / f"{uid}.wav"
            jf = AUDIO_DIR / f"{uid}.json"
            text = beat["narration"]
            if wf.is_file() and jf.is_file():
                meta = json.loads(jf.read_text(encoding="utf-8"))
                if meta.get("utterance") == text:
                    meta["wav_path"] = str(wf)
                    tts_map[uid] = meta
                    continue
            wav_b, meta = _call_tts(text, speaker="teacher", lang="zh")
            wf.write_bytes(wav_b)
            meta["duration"] = meta["duration_s"]
            jf.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            meta["wav_path"] = str(wf)
            tts_map[uid] = meta
            print(f"[TTS] {uid} dur={meta['duration_s']:.2f}s elapsed={meta['elapsed_s']:.2f}s", flush=True)

    # Interactive Q&A loop narrations
    for qv in sb.get("qa_vidu_loops", []):
        cid = qv["clip_id"]
        if not qv.get("text"):
            continue
        wf = AUDIO_DIR / f"{cid}.wav"
        jf = AUDIO_DIR / f"{cid}.json"
        if wf.is_file() and jf.is_file():
            meta = json.loads(jf.read_text(encoding="utf-8"))
            if meta.get("utterance") == qv["text"]:
                meta["wav_path"] = str(wf)
                tts_map[cid] = meta
                continue
        wav_b, meta = _call_tts(qv["text"], speaker="teacher", lang=qv.get("lang", "zh"))
        wf.write_bytes(wav_b)
        meta["duration"] = meta["duration_s"]
        jf.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        meta["wav_path"] = str(wf)
        tts_map[cid] = meta
        print(f"[TTS] {cid} ({qv.get('lang')}) dur={meta['duration_s']:.2f}s elapsed={meta['elapsed_s']:.2f}s", flush=True)

    return tts_map


def step2_generate_vidu_clips(sb: dict[str, Any], tts_map: dict[str, dict[str, Any]]) -> dict[str, Any]:
    VIDU_DIR.mkdir(parents=True, exist_ok=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    gestures = {g["code"]: g for g in json.loads(GESTURES_FILE.read_text(encoding="utf-8"))}

    clip_specs: list[dict[str, Any]] = []
    # A) Teacher-hosted main course slides (slides 1, 3, 6, 9) -> naming vidu_s{pg:03d}
    slide_gestures = {
        1: ["S5", "S2"],
        3: ["S2", "S11"],
        6: ["S11", "S4"],
        9: ["S2", "S10"],
    }
    for sl in sb["slides"]:
        pg = int(sl["page"])
        if not sl.get("teacher_host"):
            continue
        cid = f"vidu_s{pg:03d}"
        # Concat beats exactly as sync_film_renderer does (0.35s lead + beats with 0.25s gaps + 0.45s tail)
        chunks = [np.zeros(int(round(0.35 * SR)), dtype=np.int16)]
        t_cur = 0.35
        tl = []
        g_pair = slide_gestures.get(pg, ["S2", "S5"])
        for bi, _beat in enumerate(sl["beats"]):
            arr, _ = _read_wav_i16(Path(tts_map[f"s{pg:02d}_b{bi:02d}"]["wav_path"]))
            b_dur = len(arr) / float(SR)
            g_code = g_pair[min(bi, len(g_pair) - 1)]
            tl.append({
                "start": round(t_cur, 2),
                "end": round(t_cur + b_dur, 2),
                "prompt": f"{BASE_CHARACTER_PROMPT} {gestures[g_code]['prompt']}",
            })
            chunks.append(arr)
            t_cur += b_dur
            if bi < len(sl["beats"]) - 1:
                chunks.append(np.zeros(int(round(0.25 * SR)), dtype=np.int16))
                t_cur += 0.25
        chunks.append(np.zeros(int(round(0.60 * SR)), dtype=np.int16))
        total_raw = t_cur + 0.45
        dur_05 = round(math.ceil(total_raw * 2.0) / 2.0, 1)
        body = np.concatenate(chunks)
        need_n = int(round((dur_05 + 0.35) * SR))
        if len(body) < need_n:
            body = np.concatenate([body, np.zeros(need_n - len(body), dtype=np.int16)])
        wav_p = TMP_DIR / f"{cid}_audio.wav"
        _write_wav_i16(wav_p, body, SR)
        if tl:
            tl[0]["start"] = 0.0
            tl[-1]["end"] = dur_05
        clip_specs.append({
            "clip_id": cid,
            "page": pg,
            "sig": f"ch04_v1_{cid}_{dur_05}",
            "local_wav": str(wav_p),
            "dur_s": dur_05,
            "prompt_timeline": tl,
        })

    # B) 4 Interactive Q&A Vidu S3 teacher clips!
    for idx, qv in enumerate(sb.get("qa_vidu_loops", []), start=101):
        cid = qv["clip_id"]
        g_code = qv.get("gesture", "S1")
        if qv["kind"] == "listen":
            dur_05 = round(float(qv.get("dur_s", 8.0)) * 2.0) / 2.0
            wav_p = TMP_DIR / f"{cid}_audio.wav"
            _write_wav_i16(wav_p, np.zeros(int(round((dur_05 + 0.35) * SR)), dtype=np.int16), SR)
        else:
            arr, _ = _read_wav_i16(Path(tts_map[cid]["wav_path"]))
            lead = np.zeros(int(round(0.25 * SR)), dtype=np.int16)
            raw_dur = 0.25 + len(arr) / float(SR) + 0.35
            dur_05 = round(math.ceil(raw_dur * 2.0) / 2.0, 1)
            body = np.concatenate([lead, arr])
            need_n = int(round((dur_05 + 0.35) * SR))
            if len(body) < need_n:
                body = np.concatenate([body, np.zeros(need_n - len(body), dtype=np.int16)])
            wav_p = TMP_DIR / f"{cid}_audio.wav"
            _write_wav_i16(wav_p, body, SR)
        clip_specs.append({
            "clip_id": cid,
            "page": idx,
            "sig": f"ch04_v1_{cid}_{dur_05}",
            "local_wav": str(wav_p),
            "dur_s": dur_05,
            "prompt_timeline": [{"start": 0.0, "end": dur_05, "prompt": f"{BASE_CHARACTER_PROMPT} {gestures[g_code]['prompt']}"}],
        })

    pending = [
        cs for cs in clip_specs
        if not ((VIDU_DIR / f"{cs['clip_id']}_fgr.mp4").is_file() and (VIDU_DIR / f"{cs['clip_id']}_pha.mp4").is_file())
    ]

    if pending:
        gpu_ids = [g.strip() for g in os.environ.get("ZHIYAN_VIDU_GPUS", "0").split(",") if g.strip()]
        r_vidu_in = f"{REMOTE_BASE}/vidu_in"
        r_vidu_out = f"{REMOTE_BASE}/vidu_out"
        r_worker = os.environ.get("ZHIYAN_VIDU_WORKER", f"{REMOTE_FH_ROOT}/smartcourse_film_proto_20261228/vidu_worker/remote_vidu_worker.py")
        subprocess.run(_ssh_cmd() + [f"mkdir -p '{r_vidu_in}' '{r_vidu_out}'"], check=True)
        for cs in pending:
            _scp_to(Path(cs["local_wav"]), f"{r_vidu_in}/{cs['clip_id']}.wav")

        buckets: dict[str, list[dict[str, Any]]] = {g: [] for g in gpu_ids}
        for i, cs in enumerate(pending):
            g = gpu_ids[i % len(gpu_ids)]
            buckets[g].append({
                "clip_id": cs["clip_id"],
                "page": cs["page"],
                "sig": cs["sig"],
                "wav_path": f"{r_vidu_in}/{cs['clip_id']}.wav",
                "dur_s": cs["dur_s"],
                "prompt_timeline": cs["prompt_timeline"],
            })

        def _run_gpu(gid: str, g_jobs: list[dict[str, Any]]) -> None:
            if not g_jobs:
                return
            jf_local = TMP_DIR / f"vidu_jobs_g{gid}.json"
            jf_local.write_text(json.dumps(g_jobs, ensure_ascii=False, indent=2), encoding="utf-8")
            jf_remote = f"{r_vidu_in}/vidu_jobs_g{gid}.json"
            _scp_to(jf_local, jf_remote)
            cmd = f"""
set -eo pipefail
F='{REMOTE_FH_ROOT}'
L=$F/smartcourse_qwen4_live_20261227
D=$L/assets_bundle
export PATH="$D/build/build-sm90-u22/bin:$PATH"
export CUDA_VISIBLE_DEVICES='{gid}'
export TMPDIR='{REMOTE_BASE}/tmp/vidu_g{gid}' TEMP='{REMOTE_BASE}/tmp/vidu_g{gid}' TMP='{REMOTE_BASE}/tmp/vidu_g{gid}'
export XDG_CACHE_HOME='{REMOTE_BASE}/cache/xdg' TORCH_HOME='{REMOTE_BASE}/cache/torch'
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME" "$TORCH_HOME"
export PYTHONPATH="$D/envs/cosyvoice3/lib/python3.12/site-packages:$D/envs/smartcourse-u22-overlay"
export LD_LIBRARY_PATH="$D/envs/cuda-compat-12-9/usr/local/cuda-12.9/compat"
for lib in "$D"/envs/cosyvoice3/lib/python3.12/site-packages/nvidia/*/lib; do
  export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$lib"
done
"$L/envs/py312_conda/bin/python3.12" -u '{r_worker}' \\
  --manifest '{jf_remote}' \\
  --gpu '{gid}' \\
  --out-dir '{r_vidu_out}' \\
  --tmp-dir "$TMPDIR" \\
  --cache-dir '{REMOTE_BASE}/cache'
"""
            print(f"[Vidu GPU {gid}] Launching {[x['clip_id'] for x in g_jobs]}...", flush=True)
            subprocess.run(_ssh_cmd() + [cmd], check=True)
            print(f"[Vidu GPU {gid}] Finished cleanly!", flush=True)

        with ThreadPoolExecutor(max_workers=len(gpu_ids)) as ex:
            futs = [ex.submit(_run_gpu, g, b) for g, b in buckets.items() if b]
            for fut in as_completed(futs):
                fut.result()

        subprocess.run(
            [
                "rsync", "-az",
                "-e", f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
                f"{REMOTE_HOST}:{r_vidu_out}/",
                f"{VIDU_DIR}/",
            ],
            check=True,
        )

    return {cs["clip_id"]: cs for cs in clip_specs}


def step3_render_master_and_qa_loops() -> None:
    """Invoke film venv Python (with skia-python) to render master 1080p24 lecture + standalone Q&A studio loops."""
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    render_script = ZHIYAN / "media_pipeline" / "render_ch04_skia.py"
    env = dict(os.environ)
    env["TMPDIR"] = str(ZHIYAN / "tmp")
    env["TEMP"] = str(ZHIYAN / "tmp")
    env["TMP"] = str(ZHIYAN / "tmp")
    subprocess.run([str(FILM_VENV_PY), "-u", str(render_script)], check=True, env=env)


def main() -> None:
    sb = json.loads(STORYBOARD_PATH.read_text(encoding="utf-8"))
    tts_map = step1_generate_all_tts(sb)
    step2_generate_vidu_clips(sb, tts_map)
    step3_render_master_and_qa_loops()
    print("CH04_MEDIA_BUILD_COMPLETE", flush=True)


if __name__ == "__main__":
    main()
