#!/usr/bin/env python3
"""Generate multi-speaker CosyVoice 3 TTS (2 GPUs parallel) + Vidu S3 & RVM clips (7 GPUs parallel) for all 12 courses."""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125")
sys.path.insert(0, str(ROOT / "live_qa_proto"))

from all12_qa_specs import COURSES, get_resolved_courses

REMOTE_HOST = os.environ.get("SMARTCOURSE_REMOTE_HOST", "root@10.48.44.96")
REMOTE_PORT = os.environ.get("SMARTCOURSE_REMOTE_PORT", "32233")
REMOTE_BASE = "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_film_proto_20261228/live_qa_all12"
GESTURES_FILE = ROOT / "smartcourse_film_proto/assets/teaching_gestures_32.json"

WORK_DIR = ROOT / "live_qa_proto/work_all12"
TTS_DIR = WORK_DIR / "tts"
VIDU_DIR = WORK_DIR / "vidu_clips"
TMP_DIR = WORK_DIR / "tmp"
SR = 48000

BASE_CHARACTER_PROMPT = (
    "Full-body photorealistic female university lecturer standing in front of a plain solid "
    "light gray studio backdrop. Preserve the reference person's exact face, eyes, hair, navy "
    "blazer, white shirt and gray trousers. Keep her head posture natural and eye gaze steady "
    "with confident warm expression. Fixed tripod camera, keep the plain background completely still."
)

REMOTE_MULTI_TTS_PY = r'''#!/usr/bin/env python3
import json, math, os, sys, time, wave
from pathlib import Path as P
import numpy as np
from scipy.signal import resample_poly
D = P(os.environ["D"])
sys.path[:0] = [str(D / "repos/CosyVoice-local"), str(D / "repos/CosyVoice-local/third_party/Matcha-TTS")]
from cosyvoice.cli.cosyvoice import CosyVoice3
import torch

def main():
    jobs = json.loads(P(sys.argv[1]).read_text(encoding="utf-8"))
    dest = P(sys.argv[2])
    dest.mkdir(parents=True, exist_ok=True)
    if not torch.cuda.is_available():
        raise RuntimeError("TTS missing GPU")

    R = P(os.environ["R"])
    cfg_b = json.loads((R / "configs/studios/studio_b_bright_female.json").read_text(encoding="utf-8"))
    cfg_a = json.loads((R / "configs/studios/studio_a_dark_male.json").read_text(encoding="utf-8"))

    SPEAKERS = {
        "teacher": {
            "prompt_wav": cfg_b["teacher_prompt_wav"],
            "instruction": cfg_b["teacher_tts_instruction"],
        },
        "student_male": {
            "prompt_wav": cfg_b["student_prompt_wav"],
            "instruction": "You are a helpful assistant. 请用清晰、自然、好奇的年轻男大学生课堂提问语气朗读，语速明快自然。<|endofprompt|>",
        },
        "student_female": {
            "prompt_wav": cfg_a["student_prompt_wav"],
            "instruction": "You are a helpful assistant. 请用清晰、自然、活泼好奇的年轻女大学生课堂提问语气朗读，语速明快自然。<|endofprompt|>",
        },
    }

    todo = []
    for j in jobs:
        fn = dest / f"{j['id']}.wav"
        jf = fn.with_suffix(".json")
        if fn.exists() and fn.stat().st_size > 4000 and jf.exists():
            try:
                old = json.loads(jf.read_text(encoding="utf-8"))
                if old.get("utterance") == j["text"] and old.get("speaker") == j["voice"]:
                    continue
            except Exception:
                pass
        todo.append(j)
    if not todo:
        print("ALL_TTS_SHARD_CACHED", flush=True)
        return

    model = CosyVoice3(str(D / "models/Fun-CosyVoice3-0.5B-2512"), load_trt=False, fp16=True)
    for idx, j in enumerate(todo, 1):
        fn = dest / f"{j['id']}.wav"
        jf = fn.with_suffix(".json")
        sp = SPEAKERS[j["voice"]]
        t0 = time.time()
        outs = model.inference_instruct2(j["text"], sp["instruction"], sp["prompt_wav"], stream=False, text_frontend=False)
        sound = np.concatenate([o["tts_speech"].detach().cpu().numpy().reshape(-1) for o in outs])
        g = math.gcd(48000, model.sample_rate)
        sig = resample_poly(sound, 48000 // g, model.sample_rate // g)
        if not np.isfinite(sig).all() or sig.size < 8000:
            raise ValueError(f"Bad synth for {j['id']}")
        pcm = (sig * 0.88 / max(float(abs(sig).max()), 0.88) * 32767.0).astype("int16")
        with wave.open(str(fn), "wb") as wf:
            wf.setparams((1, 2, 48000, 0, "NONE", ""))
            wf.writeframes(pcm.tobytes())
        dur = round(len(pcm) / 48000.0, 4)
        jf.write_text(json.dumps({"utterance": j["text"], "speaker": j["voice"], "duration": dur}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[TTS {idx}/{len(todo)}] {j['id']} ({j['voice']}) dur={dur:.2f}s in {time.time()-t0:.1f}s", flush=True)

if __name__ == "__main__":
    main()
'''


def _ssh_cmd() -> list[str]:
    return ["ssh", "-p", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", REMOTE_HOST]


def _scp_to(local: Path, remote: str) -> None:
    subprocess.run(
        ["scp", "-P", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", str(local), f"{REMOTE_HOST}:{remote}"],
        check=True,
    )


def _read_wav_i16(p: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(p), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1).astype(np.int16)
    if sr != SR:
        n_out = int(round(len(arr) * SR / sr))
        arr = np.interp(np.linspace(0, len(arr) - 1, n_out), np.arange(len(arr)), arr.astype(np.float32)).astype(np.int16)
        sr = SR
    return arr, sr


def _write_wav_i16(p: Path, arr: np.ndarray, sr: int = SR) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as wf:
        wf.setparams((1, 2, sr, 0, "NONE", ""))
        wf.writeframes(arr.astype(np.int16).tobytes())


def generate_all_tts(courses: list[dict[str, Any]], tts_gpus: list[str]) -> dict[str, dict[str, Any]]:
    TTS_DIR.mkdir(parents=True, exist_ok=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)

    jobs: list[dict[str, str]] = []
    for c in courses:
        for ep in c["episodes"]:
            qid = ep["id"]
            jobs.append({"id": f"{qid}_student", "voice": ep["student"]["voice_key"], "text": ep["question_text"]})
            jobs.append({"id": f"{qid}_open", "voice": "teacher", "text": ep["opening_text"]})
            for bi, beat in enumerate(ep["answer_beats"]):
                jobs.append({"id": f"{qid}_ans{bi}", "voice": "teacher", "text": beat["narration"]})
            jobs.append({"id": f"{qid}_close", "voice": "teacher", "text": ep["closing_text"]})

    pending = [j for j in jobs if not (TTS_DIR / f"{j['id']}.wav").is_file() or (TTS_DIR / f"{j['id']}.wav").stat().st_size < 4000]
    if pending:
        r_tts_in = f"{REMOTE_BASE}/tts_in"
        r_tts_out = f"{REMOTE_BASE}/tts_out"
        subprocess.run(_ssh_cmd() + [f"mkdir -p '{r_tts_in}' '{r_tts_out}' '{REMOTE_BASE}/tmp' '{REMOTE_BASE}/cache'"], check=True)
        script_local = TMP_DIR / "remote_multi_tts_all12.py"
        script_local.write_text(REMOTE_MULTI_TTS_PY, encoding="utf-8")
        _scp_to(script_local, f"{r_tts_in}/remote_multi_tts.py")

        buckets: dict[str, list[dict[str, str]]] = {g: [] for g in tts_gpus}
        for i, j in enumerate(pending):
            buckets[tts_gpus[i % len(tts_gpus)]].append(j)

        def _run_tts_gpu(gid: str, g_jobs: list[dict[str, str]]) -> None:
            if not g_jobs:
                return
            jf_local = TMP_DIR / f"tts_jobs_g{gid}.json"
            jf_local.write_text(json.dumps(g_jobs, ensure_ascii=False, indent=2), encoding="utf-8")
            jf_remote = f"{r_tts_in}/tts_jobs_g{gid}.json"
            _scp_to(jf_local, jf_remote)
            cmd = f"""
set -eo pipefail
F=/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh
W=$F/smartcourse_teach_20261227
L=$F/smartcourse_qwen4_live_20261227
D=$L/assets_bundle
R=$L/smartcourse
export D R
export TMPDIR='{REMOTE_BASE}/tmp/tts_g{gid}' TEMP='{REMOTE_BASE}/tmp/tts_g{gid}' TMP='{REMOTE_BASE}/tmp/tts_g{gid}'
export XDG_CACHE_HOME='{REMOTE_BASE}/cache/xdg' HF_HOME='{REMOTE_BASE}/cache/hf' TORCH_HOME='{REMOTE_BASE}/cache/torch'
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME" "$HF_HOME" "$TORCH_HOME"
uuid=$(nvidia-smi -i "{gid}" --query-gpu=uuid --format=csv,noheader)
test -n "$uuid"
exec 9>"$F/.smartcourse_$uuid.lock"
flock -n 9
export CUDA_VISIBLE_DEVICES="$uuid"
export PYTHONPATH="$W/tts_cuda12:$D/envs/cosyvoice3/lib/python3.12/site-packages:$W/deps:$D/envs/smartcourse-u22-overlay:$R/src"
export LD_LIBRARY_PATH="$D/envs/cuda-compat-12-9/usr/local/cuda-12.9/compat"
for lib in "$D"/envs/cosyvoice3/lib/python3.12/site-packages/nvidia/*/lib; do
  export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$lib"
done
"$L/envs/py312_conda/bin/python3.12" -u '{r_tts_in}/remote_multi_tts.py' '{jf_remote}' '{r_tts_out}'
"""
            print(f"[TTS GPU {gid}] Synthesizing {len(g_jobs)} utterances...", flush=True)
            subprocess.run(_ssh_cmd() + [cmd], check=True)
            print(f"[TTS GPU {gid}] Finished {len(g_jobs)} utterances!", flush=True)

        with ThreadPoolExecutor(max_workers=len(tts_gpus)) as ex:
            futs = [ex.submit(_run_tts_gpu, g, b) for g, b in buckets.items() if b]
            for fut in as_completed(futs):
                fut.result()

        subprocess.run(
            [
                "rsync", "-az",
                "-e", f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
                f"{REMOTE_HOST}:{r_tts_out}/", f"{TTS_DIR}/",
            ],
            check=True,
        )

    out_map: dict[str, dict[str, Any]] = {}
    for j in jobs:
        wp = TTS_DIR / f"{j['id']}.wav"
        assert wp.is_file() and wp.stat().st_size > 4000, f"Missing TTS WAV: {wp}"
        arr, sr = _read_wav_i16(wp)
        out_map[j["id"]] = {"wav_path": str(wp), "duration": round(len(arr) / float(sr), 4), "voice": j["voice"], "text": j["text"]}
    return out_map


def compute_char_timings(text: str, wav_path: Path, lead_offset_s: float = 0.45) -> dict[str, Any]:
    pcm, sr = _read_wav_i16(wav_path)
    arr = pcm.astype(np.float32) / 32768.0
    dur = len(arr) / float(sr)
    hop = int(round(0.02 * sr))
    n_win = max(1, len(arr) // hop)
    rms = np.array([float(np.sqrt(np.mean(arr[i * hop : (i + 1) * hop] ** 2) + 1e-10)) for i in range(n_win)], dtype=np.float32)
    peak = max(float(rms.max()), 1e-4)
    rms_norm = rms / peak

    active = np.where(rms_norm > 0.055)[0]
    t_speech_start = (int(active[0]) * 0.02) if len(active) else 0.05
    t_speech_end = (min(n_win, int(active[-1]) + 2) * 0.02) if len(active) else max(0.2, dur - 0.05)

    parts = re.split(r"([，。！？；、])", text)
    clauses: list[str] = []
    cur = ""
    for part in parts:
        if not part:
            continue
        cur += part
        if part in "，。！？；、":
            clauses.append(cur)
            cur = ""
    if cur:
        clauses.append(cur)

    def _cw(ch: str) -> float:
        if ch in "，、；":
            return 0.65
        if ch in "。！？":
            return 0.85
        if ch in " ()[].,'\"":
            return 0.22
        if ch.isascii() and ch.isalnum():
            return 0.50
        return 1.0

    c_weights = [sum(_cw(c) for c in cl) for cl in clauses]
    tot_w = sum(c_weights) or 1.0
    bounds = [t_speech_start]
    cum_w = 0.0
    for ci in range(len(clauses) - 1):
        cum_w += c_weights[ci]
        est_t = t_speech_start + (t_speech_end - t_speech_start) * (cum_w / tot_w)
        lo_i = max(int(bounds[-1] / 0.02) + 4, int((est_t - 0.45) / 0.02))
        hi_i = min(n_win - 4, int((est_t + 0.45) / 0.02))
        snapped = (lo_i + int(np.argmin(rms_norm[lo_i:hi_i]))) * 0.02 if hi_i > lo_i else est_t
        bounds.append(max(bounds[-1] + 0.15, min(t_speech_end - 0.15, snapped)))
    bounds.append(t_speech_end)

    char_windows: list[dict[str, Any]] = []
    g_idx = 0
    for cl, c_t0, c_t1 in zip(clauses, bounds[:-1], bounds[1:]):
        ws = [_cw(c) for c in cl]
        sw = sum(ws) or 1.0
        ct = c_t0
        for ch, w in zip(cl, ws):
            dt = (c_t1 - c_t0) * (w / sw)
            char_windows.append({
                "idx": g_idx, "ch": ch,
                "start_s": round(lead_offset_s + ct, 4),
                "end_s": round(lead_offset_s + ct + dt, 4),
                "is_punct": ch in "，。！？；、 ()[].,'\"−·",
            })
            ct += dt
            g_idx += 1

    fps_rms: list[float] = []
    step_24 = int(round(sr / 24.0))
    for fi in range(max(1, int(math.ceil(dur * 24.0)))):
        seg = arr[fi * step_24 : (fi + 1) * step_24]
        val = float(np.sqrt(np.mean(seg ** 2) + 1e-10)) / peak if len(seg) else 0.0
        fps_rms.append(round(min(1.0, val * 1.45), 3))

    return {
        "duration_s": round(dur, 4),
        "speech_start_s": round(lead_offset_s + t_speech_start, 4),
        "speech_end_s": round(lead_offset_s + t_speech_end, 4),
        "chars": char_windows,
        "rms_24fps": fps_rms,
    }


def generate_all_vidu(
    courses: list[dict[str, Any]],
    tts_map: dict[str, dict[str, Any]],
    gpu_ids: list[str],
    matte_backend: str = "birefnet_vitmatte",
    keep_raw: bool = False,
    force_matte: bool = False,
) -> dict[str, dict[str, Any]]:
    VIDU_DIR.mkdir(parents=True, exist_ok=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    gestures = {g["code"]: g for g in json.loads(GESTURES_FILE.read_text(encoding="utf-8"))}
    s1_listen = gestures["S1"]["prompt"]

    clip_specs: list[dict[str, Any]] = []
    for c in courses:
        for ep in c["episodes"]:
            qid = ep["id"]
            stu_dur = float(tts_map[f"{qid}_student"]["duration"])
            open_arr, _ = _read_wav_i16(Path(tts_map[f"{qid}_open"]["wav_path"]))
            open_dur = len(open_arr) / float(SR)
            close_arr, _ = _read_wav_i16(Path(tts_map[f"{qid}_close"]["wav_path"]))
            close_dur = len(close_arr) / float(SR)

            listen_total = round(0.45 + stu_dur + 0.35, 3)
            raw_a = listen_total + open_dur + 0.30
            total_a = round(math.ceil(raw_a * 2.0) / 2.0, 1)
            vidu_a_wav = TMP_DIR / f"{qid}_listen_open_vidu.wav"
            body_a = np.concatenate([np.zeros(int(round(listen_total * SR)), dtype=np.int16), open_arr])
            pad_a = max(int(round(0.30 * SR)), int(round((total_a + 0.30) * SR)) - len(body_a))
            _write_wav_i16(vidu_a_wav, np.concatenate([body_a, np.zeros(pad_a, dtype=np.int16)]), SR)
            open_g_p = gestures[ep.get("opening_gesture", "S5")]["prompt"]
            clip_specs.append({
                "clip_id": f"{qid}_listen_open",
                "local_wav": str(vidu_a_wav),
                "dur_s": total_a,
                "listen_dur_s": listen_total,
                "open_dur_s": round(open_dur, 3),
                "prompt_timeline": [
                    {"start": 0.0, "end": round(listen_total, 2), "prompt": f"{BASE_CHARACTER_PROMPT} {s1_listen}"},
                    {"start": round(listen_total, 2), "end": round(total_a, 2), "prompt": f"{BASE_CHARACTER_PROMPT} {open_g_p}"},
                ],
            })

            vidu_b_wav = TMP_DIR / f"{qid}_close_vidu.wav"
            raw_b = 0.25 + close_dur + 0.35
            total_b = round(math.ceil(raw_b * 2.0) / 2.0, 1)
            body_b = np.concatenate([np.zeros(int(round(0.25 * SR)), dtype=np.int16), close_arr])
            pad_b = max(int(round(0.35 * SR)), int(round((total_b + 0.30) * SR)) - len(body_b))
            _write_wav_i16(vidu_b_wav, np.concatenate([body_b, np.zeros(pad_b, dtype=np.int16)]), SR)
            close_g_p = gestures[ep.get("closing_gesture", "S10")]["prompt"]
            clip_specs.append({
                "clip_id": f"{qid}_close",
                "local_wav": str(vidu_b_wav),
                "dur_s": total_b,
                "prompt_timeline": [
                    {"start": 0.0, "end": round(total_b, 2), "prompt": f"{BASE_CHARACTER_PROMPT} {close_g_p}"},
                ],
            })

            # Clip 3: Middle Dynamic PPT / Custom Mechanism live lip-synced & board-gesturing explanation (Beat 0 + Beat 1)!
            ans0_arr, _ = _read_wav_i16(Path(tts_map[f"{qid}_ans0"]["wav_path"]))
            ans1_arr, _ = _read_wav_i16(Path(tts_map[f"{qid}_ans1"]["wav_path"]))
            ans_lead_n = int(round(0.35 * SR))
            ans_gap_n = int(round(0.32 * SR))
            ans_tail_n = int(round(0.72 * SR))
            body_e = np.concatenate([
                np.zeros(ans_lead_n, dtype=np.int16), ans0_arr,
                np.zeros(ans_gap_n, dtype=np.int16), ans1_arr,
            ])
            b1_split_s = round((ans_lead_n + len(ans0_arr) + ans_gap_n) / float(SR), 2)
            raw_e = (len(body_e) + ans_tail_n) / float(SR)
            total_e = round(math.ceil(raw_e * 2.0) / 2.0, 1)
            pad_e = max(ans_tail_n, int(round((total_e + 0.30) * SR)) - len(body_e))
            vidu_e_wav = TMP_DIR / f"{qid}_explain_vidu.wav"
            _write_wav_i16(vidu_e_wav, np.concatenate([body_e, np.zeros(pad_e, dtype=np.int16)]), SR)
            g_b0 = gestures["S10"]["prompt"]
            g_b1 = gestures["S12"]["prompt"] if (len(clip_specs) % 2 == 0) else gestures["S18"]["prompt"]
            clip_specs.append({
                "clip_id": f"{qid}_explain",
                "local_wav": str(vidu_e_wav),
                "dur_s": total_e,
                "b1_split_s": b1_split_s,
                "prompt_timeline": [
                    {"start": 0.0, "end": min(round(total_e - 1.0, 2), b1_split_s), "prompt": f"{BASE_CHARACTER_PROMPT} {g_b0}"},
                    {"start": min(round(total_e - 1.0, 2), b1_split_s), "end": round(total_e, 2), "prompt": f"{BASE_CHARACTER_PROMPT} {g_b1}"},
                ],
            })

    def _is_clip_cached(cid: str) -> bool:
        fgr = VIDU_DIR / f"{cid}_fgr.mp4"
        pha = VIDU_DIR / f"{cid}_pha.mp4"
        if not (fgr.is_file() and pha.is_file()):
            return False
        if not force_matte:
            return True
        meta_p = VIDU_DIR / f"{cid}_meta.json"
        if meta_p.is_file():
            try:
                old_b = json.loads(meta_p.read_text(encoding="utf-8")).get("matte_backend", "rvm")
                return old_b == matte_backend
            except Exception:
                return False
        return matte_backend == "rvm"

    pending = [cs for cs in clip_specs if not _is_clip_cached(cs["clip_id"])]
    print(f"Vidu S3 clips ({matte_backend}): total={len(clip_specs)}, cached={len(clip_specs)-len(pending)}, pending={len(pending)}", flush=True)

    if pending:
        r_vidu_in = f"{REMOTE_BASE}/vidu_in"
        r_vidu_out = f"{REMOTE_BASE}/vidu_out"
        r_worker_dir = "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_film_proto_20261228/vidu_worker"
        r_worker = f"{r_worker_dir}/remote_vidu_worker.py"
        subprocess.run(_ssh_cmd() + [f"mkdir -p '{r_vidu_in}' '{r_vidu_out}' '{r_worker_dir}' '{REMOTE_BASE}/tmp' '{REMOTE_BASE}/cache'"], check=True)
        # Keep remote worker & interchangeable matting backends synced with local repo
        _scp_to(ROOT / "smartcourse_film_proto/src/matting_backends.py", f"{r_worker_dir}/matting_backends.py")
        _scp_to(ROOT / "smartcourse_film_proto/src/remote_vidu_worker.py", r_worker)

        # Pull any clips already persisted on the remote shared volume before sharding GPUs!
        subprocess.run(
            [
                "rsync", "-az",
                "-e", f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
                f"{REMOTE_HOST}:{r_vidu_out}/", f"{VIDU_DIR}/",
            ],
            check=True,
        )
        pending = [cs for cs in clip_specs if not _is_clip_cached(cs["clip_id"])]
        print(f"Vidu S3 clips after remote-volume sync: total={len(clip_specs)}, cached={len(clip_specs)-len(pending)}, pending={len(pending)}", flush=True)

    if pending:
        # Batch upload all pending WAVs in one fast rsync call!
        wav_stage = TMP_DIR / "vidu_wav_stage"
        wav_stage.mkdir(parents=True, exist_ok=True)
        for p in wav_stage.glob("*.wav"):
            p.unlink()
        for cs in pending:
            os.link(cs["local_wav"], wav_stage / f"{cs['clip_id']}.wav")
        subprocess.run(
            [
                "rsync", "-az",
                "-e", f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
                f"{wav_stage}/", f"{REMOTE_HOST}:{r_vidu_in}/",
            ],
            check=True,
        )

        # LPT load-balanced sharding across GPUs (longest clips first -> minimal tail latency!)
        pending_sorted = sorted(pending, key=lambda x: -float(x["dur_s"]))
        buckets: dict[str, list[dict[str, Any]]] = {g: [] for g in gpu_ids}
        loads: dict[str, float] = {g: 0.0 for g in gpu_ids}
        for idx, cs in enumerate(pending_sorted):
            best_g = min(gpu_ids, key=lambda g: loads[g])
            buckets[best_g].append({
                "clip_id": cs["clip_id"],
                "page": idx + 1,
                "sig": f"all12_v1_{cs['clip_id']}_{cs['dur_s']}_{matte_backend}",
                "matte_backend": matte_backend,
                "wav_path": f"{r_vidu_in}/{cs['clip_id']}.wav",
                "dur_s": cs["dur_s"],
                "prompt_timeline": cs["prompt_timeline"],
            })
            loads[best_g] += float(cs["dur_s"]) + 40.0

        keep_raw_flag = "--keep-raw" if keep_raw else ""

        def _run_gpu(gid: str, g_jobs: list[dict[str, Any]]) -> None:
            if not g_jobs:
                return
            jf_local = TMP_DIR / f"vidu_jobs_g{gid}.json"
            jf_local.write_text(json.dumps(g_jobs, ensure_ascii=False, indent=2), encoding="utf-8")
            jf_remote = f"{r_vidu_in}/vidu_jobs_g{gid}.json"
            _scp_to(jf_local, jf_remote)
            cmd = f"""
set -eo pipefail
F=/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh
L=$F/smartcourse_qwen4_live_20261227
D=$L/assets_bundle
AB=$F/smartcourse_film_proto_20261228/matte_ab_proto_20261230
export PATH="$D/build/build-sm90-u22/bin:$PATH"
export CUDA_VISIBLE_DEVICES='{gid}'
export HF_HUB_DISABLE_XET=1
export HF_HOME="$AB/hf_cache"
export HUGGINGFACE_HUB_CACHE="$AB/hf_cache/hub"
export TMPDIR='{REMOTE_BASE}/tmp/vidu_g{gid}' TEMP='{REMOTE_BASE}/tmp/vidu_g{gid}' TMP='{REMOTE_BASE}/tmp/vidu_g{gid}'
export XDG_CACHE_HOME='{REMOTE_BASE}/cache/xdg' TORCH_HOME='{REMOTE_BASE}/cache/torch'
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME" "$TORCH_HOME"
export PYTHONPATH="$AB/py_overlay:$D/envs/cosyvoice3/lib/python3.12/site-packages:$D/envs/smartcourse-u22-overlay:$F/v4_structured_hoi_20261207/runtime/v4_site:$F/smartcourse_teach_20261227/deps"
export LD_LIBRARY_PATH="$D/envs/cuda-compat-12-9/usr/local/cuda-12.9/compat"
for lib in "$D"/envs/cosyvoice3/lib/python3.12/site-packages/nvidia/*/lib; do
  export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$lib"
done
"$L/envs/py312_conda/bin/python3.12" -u '{r_worker}' \\
  --manifest '{jf_remote}' \\
  --gpu '{gid}' \\
  --out-dir '{r_vidu_out}' \\
  --tmp-dir "$TMPDIR" \\
  --cache-dir '{REMOTE_BASE}/cache' \\
  --matte-backend '{matte_backend}' {keep_raw_flag}
"""
            print(f"[VIDU GPU {gid}] Launching {len(g_jobs)} clips ({matte_backend}, est load={loads[gid]:.0f}): {[x['clip_id'] for x in g_jobs]}", flush=True)
            subprocess.run(_ssh_cmd() + [cmd], check=True)
            print(f"[VIDU GPU {gid}] ALL {len(g_jobs)} clips DONE!", flush=True)

        with ThreadPoolExecutor(max_workers=len(gpu_ids)) as ex:
            futs = [ex.submit(_run_gpu, g, b) for g, b in buckets.items() if b]
            for fut in as_completed(futs):
                fut.result()

        subprocess.run(
            [
                "rsync", "-az",
                "-e", f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
                f"{REMOTE_HOST}:{r_vidu_out}/", f"{VIDU_DIR}/",
            ],
            check=True,
        )

    out_manifest: dict[str, dict[str, Any]] = {}
    for cs in clip_specs:
        cid = cs["clip_id"]
        fgr = VIDU_DIR / f"{cid}_fgr.mp4"
        pha = VIDU_DIR / f"{cid}_pha.mp4"
        assert fgr.is_file() and pha.is_file(), f"Missing Vidu clip outputs for {cid}"
        meta_p = VIDU_DIR / f"{cid}_meta.json"
        meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.is_file() else {}
        out_manifest[cid] = {
            **cs,
            "fgr_path": str(fgr),
            "pha_path": str(pha),
            "matte_backend": meta.get("matte_backend", "rvm"),
            "bbox": meta.get("bbox"),
        }
    return out_manifest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--courses", default="", help="Comma-separated course slugs (empty = all 12)")
    ap.add_argument("--tts-gpus", default="6,7")
    ap.add_argument("--vidu-gpus", default="1,2,3,4,5,6,7")
    ap.add_argument("--matte-backend", choices=["rvm", "birefnet", "birefnet_vitmatte"], default="birefnet_vitmatte")
    ap.add_argument("--keep-raw", action="store_true", help="Keep raw 768x1344 Vidu MP4s on remote volume for re-matting")
    ap.add_argument("--force-matte", action="store_true", help="Re-generate clips whose cached matte_backend differs")
    ap.add_argument("--tts-only", action="store_true")
    args = ap.parse_args()

    wanted = {s.strip() for s in args.courses.split(",") if s.strip()} or None
    # Note: do NOT resolve render_timeline yet if 09/10 base videos are still rendering — TTS & Vidu only depend on text!
    selected = [c for c in COURSES if (not wanted or c["slug"] in wanted)]
    t0 = time.time()

    tts_map = generate_all_tts(selected, [g.strip() for g in args.tts_gpus.split(",") if g.strip()])
    char_timings: dict[str, Any] = {}
    for c in selected:
        for ep in c["episodes"]:
            qid = ep["id"]
            char_timings[qid] = compute_char_timings(ep["question_text"], Path(tts_map[f"{qid}_student"]["wav_path"]), lead_offset_s=0.45)

    manifest_p = WORK_DIR / "all12_assets_manifest.json"
    prev = json.loads(manifest_p.read_text(encoding="utf-8")) if manifest_p.is_file() else {"tts": {}, "char_timings": {}, "vidu": {}}
    prev["tts"].update(tts_map)
    prev["char_timings"].update(char_timings)
    manifest_p.write_text(json.dumps(prev, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.tts_only:
        print(f"TTS-ONLY COMPLETE for {len(selected)} courses ({len(tts_map)} WAVs) in {time.time()-t0:.1f}s!", flush=True)
        return

    vidu_map = generate_all_vidu(
        selected,
        tts_map,
        [g.strip() for g in args.vidu_gpus.split(",") if g.strip()],
        matte_backend=args.matte_backend,
        keep_raw=args.keep_raw,
        force_matte=args.force_matte,
    )
    prev["vidu"].update(vidu_map)
    manifest_p.write_text(json.dumps(prev, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ALL REMOTE ASSETS READY for {len(selected)} courses ({len(tts_map)} WAVs + {len(vidu_map)} Vidu clips) in {time.time()-t0:.1f}s!", flush=True)


if __name__ == "__main__":
    main()
