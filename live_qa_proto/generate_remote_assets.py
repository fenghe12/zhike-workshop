#!/usr/bin/env python3
"""Generate all multi-speaker CosyVoice 3 TTS audio + 10 real Vidu S3 digital human clips
(5 continuous Listening->Opening Speaking single-shot clips + 5 Closing Speaking clips)
on remote H20 container 10.48.44.96:32233 using persistent storage only.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np

from qa_spec import QA_EPISODES

ROOT = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125")
WORK_DIR = ROOT / "live_qa_proto" / "work"
AUDIO_DIR = WORK_DIR / "audio"
VIDU_DIR = WORK_DIR / "vidu_clips"
TMP_DIR = WORK_DIR / "tmp"
GESTURES_FILE = ROOT / "smartcourse_film_proto" / "assets" / "teaching_gestures_32.json"

REMOTE_HOST = os.environ.get("SMARTCOURSE_REMOTE_HOST", "root@10.48.44.96")
REMOTE_PORT = os.environ.get("SMARTCOURSE_REMOTE_PORT", "32233")
REMOTE_BASE = "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_film_proto_20261228/live_qa_proto"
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


def generate_all_tts(gpu_id: str = "7") -> dict[str, dict[str, Any]]:
    """Synthesize all 25 utterances (5 student questions + 20 teacher clips) with 3 distinct CosyVoice3 voices."""
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    jobs: list[dict[str, str]] = []
    for ep in QA_EPISODES:
        qid = ep["id"]
        spk = "student_female" if ep["student"]["gender"] == "female" else "student_male"
        jobs.append({"id": f"{qid}_student", "speaker": spk, "text": ep["question_text"]})
        jobs.append({"id": f"{qid}_open", "speaker": "teacher", "text": ep["opening_text"]})
        for bi, b in enumerate(ep["answer_beats"]):
            jobs.append({"id": f"{qid}_{b['id']}", "speaker": "teacher", "text": b["narration"]})
        jobs.append({"id": f"{qid}_close", "speaker": "teacher", "text": ep["closing_text"]})

    all_cached = True
    for j in jobs:
        wf = AUDIO_DIR / f"{j['id']}.wav"
        jf = AUDIO_DIR / f"{j['id']}.json"
        if not (wf.is_file() and jf.is_file()):
            all_cached = False
            break
        m = json.loads(jf.read_text(encoding="utf-8"))
        if m.get("utterance") != j["text"] or m.get("speaker") != j["speaker"]:
            all_cached = False
            break

    if not all_cached:
        jobs_file = AUDIO_DIR / "tts_jobs_live_qa.json"
        jobs_file.write_text(json.dumps(jobs, ensure_ascii=False, indent=2), encoding="utf-8")

        remote_tts_py = TMP_DIR / "remote_multi_tts.py"
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        remote_tts_py.write_text(
            r'''import json, math, os, sys, time, wave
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
            "mode": "instruct2",
            "prompt_wav": cfg_b["teacher_prompt_wav"],
            "instruction": cfg_b["teacher_tts_instruction"],
        },
        "student_male": {
            "mode": "instruct2",
            "prompt_wav": cfg_b["student_prompt_wav"],
            "instruction": "You are a helpful assistant. 请用清晰、自然、好奇的年轻男大学生课堂提问语气朗读，语速明快自然。<|endofprompt|>",
        },
        "student_female": {
            "mode": "instruct2",
            "prompt_wav": cfg_a["student_prompt_wav"],
            "instruction": "You are a helpful assistant. 请用清晰、自然、活泼好奇的年轻女大学生课堂提问语气朗读，语速明快自然。<|endofprompt|>",
        },
    }

    model = CosyVoice3(str(D / "models/Fun-CosyVoice3-0.5B-2512"), load_trt=False, fp16=True)
    for j in jobs:
        fn = dest / f"{j['id']}.wav"
        jf = fn.with_suffix(".json")
        if fn.exists() and jf.exists():
            old = json.loads(jf.read_text(encoding="utf-8"))
            if old.get("utterance") == j["text"] and old.get("speaker") == j["speaker"]:
                print("Reusing", fn.name, flush=True)
                continue
        sp = SPEAKERS[j["speaker"]]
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
        info = {
            "utterance": j["text"],
            "speaker": j["speaker"],
            "duration": round(len(pcm) / 48000.0, 4),
            "elapsed": round(time.time() - t0, 2),
            "engine": "CosyVoice3",
            "prompt": sp["prompt_wav"],
        }
        jf.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[TTS OK] {j['id']} ({j['speaker']}) dur={info['duration']:.2f}s in {info['elapsed']:.1f}s", flush=True)

if __name__ == "__main__":
    main()
''',
            encoding="utf-8",
        )

        r_tts_dir = f"{REMOTE_BASE}/tts"
        subprocess.run(_ssh_cmd() + [f"mkdir -p '{r_tts_dir}/out' '{REMOTE_BASE}/tmp' '{REMOTE_BASE}/cache'"], check=True)
        _scp_to(jobs_file, f"{r_tts_dir}/tts_jobs_live_qa.json")
        _scp_to(remote_tts_py, f"{r_tts_dir}/remote_multi_tts.py")

        remote_cmd = f"""
set -eo pipefail
F=/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh
W=$F/smartcourse_teach_20261227
L=$F/smartcourse_qwen4_live_20261227
D=$L/assets_bundle
R=$L/smartcourse
export D R
export TMPDIR='{REMOTE_BASE}/tmp' TEMP='{REMOTE_BASE}/tmp' TMP='{REMOTE_BASE}/tmp'
export XDG_CACHE_HOME='{REMOTE_BASE}/cache' HF_HOME='{REMOTE_BASE}/cache/hf' TORCH_HOME='{REMOTE_BASE}/cache/torch'
uuid=$(nvidia-smi -i "{gpu_id}" --query-gpu=uuid --format=csv,noheader)
test -n "$uuid"
exec 9>"$F/.smartcourse_$uuid.lock"
flock -n 9
export CUDA_VISIBLE_DEVICES="$uuid"
export PYTHONPATH="$W/tts_cuda12:$D/envs/cosyvoice3/lib/python3.12/site-packages:$W/deps:$D/envs/smartcourse-u22-overlay:$R/src"
export LD_LIBRARY_PATH="$D/envs/cuda-compat-12-9/usr/local/cuda-12.9/compat"
for lib in "$D"/envs/cosyvoice3/lib/python3.12/site-packages/nvidia/*/lib; do
  export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$lib"
done
"$L/envs/py312_conda/bin/python3.12" -u '{r_tts_dir}/remote_multi_tts.py' '{r_tts_dir}/tts_jobs_live_qa.json' '{r_tts_dir}/out'
"""
        print(f"Running multi-speaker CosyVoice3 TTS for {len(jobs)} utterances on remote GPU {gpu_id}...", flush=True)
        subprocess.run(_ssh_cmd() + [remote_cmd], check=True)
        subprocess.run(
            [
                "rsync", "-az",
                "-e", f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
                f"{REMOTE_HOST}:{r_tts_dir}/out/",
                f"{AUDIO_DIR}/",
            ],
            check=True,
        )

    out_map: dict[str, dict[str, Any]] = {}
    for j in jobs:
        jf = AUDIO_DIR / f"{j['id']}.json"
        m = json.loads(jf.read_text(encoding="utf-8"))
        m["wav_path"] = str(AUDIO_DIR / f"{j['id']}.wav")
        out_map[j["id"]] = m
    return out_map


def compute_char_timings(text: str, wav_path: Path, lead_offset_s: float = 0.0) -> dict[str, Any]:
    """Compute acoustic-envelope-anchored per-character speaking windows + 24fps RMS bars for live karaoke zoom."""
    pcm, sr = _read_wav_i16(wav_path)
    arr = pcm.astype(np.float32) / 32768.0
    dur = len(arr) / float(sr)

    # 20ms hop RMS envelope
    hop = int(round(0.02 * sr))
    n_win = max(1, len(arr) // hop)
    rms = np.array([float(np.sqrt(np.mean(arr[i * hop : (i + 1) * hop] ** 2) + 1e-10)) for i in range(n_win)], dtype=np.float32)
    peak = max(float(rms.max()), 1e-4)
    rms_norm = rms / peak

    # Find active speech start & end
    active = np.where(rms_norm > 0.055)[0]
    t_speech_start = (int(active[0]) * 0.02) if len(active) else 0.05
    t_speech_end = (min(n_win, int(active[-1]) + 2) * 0.02) if len(active) else max(0.2, dur - 0.05)

    # Split text into clauses on Chinese/English punctuation to snap clause boundaries to real acoustic pause valleys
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

    def _char_weight(ch: str) -> float:
        if ch in "，、；":
            return 0.65
        if ch in "。！？":
            return 0.85
        if ch in " ()[].,'\"":
            return 0.20
        if ch.isascii() and ch.isalnum():
            return 0.52
        return 1.0

    clause_weights = [sum(_char_weight(c) for c in cl) for cl in clauses]
    tot_w = sum(clause_weights) or 1.0

    # Snap internal clause boundaries to nearest low-energy RMS valley within +-0.45s
    bounds = [t_speech_start]
    cum_w = 0.0
    for ci in range(len(clauses) - 1):
        cum_w += clause_weights[ci]
        est_t = t_speech_start + (t_speech_end - t_speech_start) * (cum_w / tot_w)
        lo_i = max(int(bounds[-1] / 0.02) + 4, int((est_t - 0.45) / 0.02))
        hi_i = min(n_win - 4, int((est_t + 0.45) / 0.02))
        if hi_i > lo_i:
            best_i = lo_i + int(np.argmin(rms_norm[lo_i:hi_i]))
            snapped = best_i * 0.02
        else:
            snapped = est_t
        bounds.append(max(bounds[-1] + 0.15, min(t_speech_end - 0.15, snapped)))
    bounds.append(t_speech_end)

    char_windows: list[dict[str, Any]] = []
    global_idx = 0
    for cl, c_t0, c_t1 in zip(clauses, bounds[:-1], bounds[1:]):
        ws = [_char_weight(c) for c in cl]
        sw = sum(ws) or 1.0
        ct = c_t0
        for ch, w in zip(cl, ws):
            dt = (c_t1 - c_t0) * (w / sw)
            char_windows.append({
                "idx": global_idx,
                "ch": ch,
                "start_s": round(lead_offset_s + ct, 4),
                "end_s": round(lead_offset_s + ct + dt, 4),
                "is_punct": ch in "，。！？；、 ()[].,'\"",
            })
            ct += dt
            global_idx += 1

    # Also store 24fps RMS level array for live audio equalizer bars in the student danmaku widget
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


def generate_vidu_clips(tts_map: dict[str, dict[str, Any]], gpu_ids: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Generate 10 real Vidu S3 digital-human clips (5 continuous Listening->Opening + 5 Closing) in parallel across GPUs."""
    VIDU_DIR.mkdir(parents=True, exist_ok=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    gestures = {g["code"]: g for g in json.loads(GESTURES_FILE.read_text(encoding="utf-8"))}
    s1_listen = gestures["S1"]["prompt"]

    if gpu_ids is None:
        gpu_ids = ["2", "3", "4", "5", "6"]

    clip_specs: list[dict[str, Any]] = []
    for ep in QA_EPISODES:
        qid = ep["id"]
        stu_dur = float(tts_map[f"{qid}_student"]["duration"])
        open_arr, _ = _read_wav_i16(Path(tts_map[f"{qid}_open"]["wav_path"]))
        open_dur = len(open_arr) / float(SR)
        close_arr, _ = _read_wav_i16(Path(tts_map[f"{qid}_close"]["wav_path"]))
        close_dur = len(close_arr) / float(SR)

        # Clip A: Single-shot continuous Listening (silent audio during student question) -> Warm Opening Speaking!
        # Timeline inside Listen+Open phase:
        #   [0.00 .. 0.45]: danmaku pop-in lead-in (teacher silently listening)
        #   [0.45 .. 0.45 + stu_dur]: student speaks question (teacher silently listening, S1)
        #   [0.45 + stu_dur .. 0.45 + stu_dur + 0.35]: tiny natural breath pause before teacher responds
        #   [open_start .. open_start + open_dur]: teacher speaks opening bridge (S5/S2)
        #   [+0.30]: tail settle
        listen_total = round(0.45 + stu_dur + 0.35, 3)
        raw_a_dur = listen_total + open_dur + 0.30
        # Vidu S3 requires duration strictly in 0.5-second steps and driving audio >= requested duration
        total_a_dur = round(math.ceil(raw_a_dur * 2.0) / 2.0, 1)
        vidu_a_wav = TMP_DIR / f"{qid}_listen_open_vidu.wav"
        silent_listen = np.zeros(int(round(listen_total * SR)), dtype=np.int16)
        need_a_n = int(round((total_a_dur + 0.30) * SR))
        body_a = np.concatenate([silent_listen, open_arr])
        pad_a_n = max(int(round(0.30 * SR)), need_a_n - len(body_a))
        _write_wav_i16(vidu_a_wav, np.concatenate([body_a, np.zeros(pad_a_n, dtype=np.int16)]), SR)

        open_g_code = ep.get("opening_gesture", "S5")
        open_g_prompt = gestures[open_g_code]["prompt"]
        clip_specs.append({
            "clip_id": f"{qid}_listen_open",
            "local_wav": str(vidu_a_wav),
            "dur_s": total_a_dur,
            "listen_dur_s": listen_total,
            "open_dur_s": round(open_dur, 3),
            "prompt_timeline": [
                {"start": 0.0, "end": round(listen_total, 2), "prompt": f"{BASE_CHARACTER_PROMPT} {s1_listen}"},
                {"start": round(listen_total, 2), "end": round(total_a_dur, 2), "prompt": f"{BASE_CHARACTER_PROMPT} {open_g_prompt}"},
            ],
        })

        # Clip B: Closing Bridge back to main course (S10 / S6 / S0 / S31)
        vidu_b_wav = TMP_DIR / f"{qid}_close_vidu.wav"
        lead_b = np.zeros(int(round(0.25 * SR)), dtype=np.int16)
        raw_b_dur = 0.25 + close_dur + 0.35
        total_b_dur = round(math.ceil(raw_b_dur * 2.0) / 2.0, 1)
        body_b = np.concatenate([lead_b, close_arr])
        need_b_n = int(round((total_b_dur + 0.30) * SR))
        pad_b_n = max(int(round(0.35 * SR)), need_b_n - len(body_b))
        _write_wav_i16(vidu_b_wav, np.concatenate([body_b, np.zeros(pad_b_n, dtype=np.int16)]), SR)
        close_g_code = ep.get("closing_gesture", "S10")
        close_g_prompt = gestures[close_g_code]["prompt"]
        clip_specs.append({
            "clip_id": f"{qid}_close",
            "local_wav": str(vidu_b_wav),
            "dur_s": total_b_dur,
            "prompt_timeline": [
                {"start": 0.0, "end": round(total_b_dur, 2), "prompt": f"{BASE_CHARACTER_PROMPT} {close_g_prompt}"},
            ],
        })

    # Filter clips not yet cached locally
    pending = []
    for cs in clip_specs:
        cid = cs["clip_id"]
        if (VIDU_DIR / f"{cid}_fgr.mp4").is_file() and (VIDU_DIR / f"{cid}_pha.mp4").is_file():
            print(f"[Vidu Cached] {cid}", flush=True)
        else:
            pending.append(cs)

    if pending:
        r_vidu_in = f"{REMOTE_BASE}/vidu_in"
        r_vidu_out = f"{REMOTE_BASE}/vidu_out"
        r_worker = "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_film_proto_20261228/vidu_worker/remote_vidu_worker.py"
        subprocess.run(_ssh_cmd() + [f"mkdir -p '{r_vidu_in}' '{r_vidu_out}'"], check=True)

        # Upload pending WAVs
        for cs in pending:
            _scp_to(Path(cs["local_wav"]), f"{r_vidu_in}/{cs['clip_id']}.wav")

        # Partition across GPUs (round-robin: 2 clips per GPU across 5 GPUs!)
        buckets: dict[str, list[dict[str, Any]]] = {g: [] for g in gpu_ids}
        for idx, cs in enumerate(pending):
            g = gpu_ids[idx % len(gpu_ids)]
            buckets[g].append({
                "clip_id": cs["clip_id"],
                "page": idx + 1,
                "sig": f"liveqa_v1_{cs['clip_id']}_{cs['dur_s']}",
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
F=/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh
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
            print(f"[GPU {gid}] Launching Vidu S3 for {[x['clip_id'] for x in g_jobs]}...", flush=True)
            subprocess.run(_ssh_cmd() + [cmd], check=True)
            print(f"[GPU {gid}] Vidu S3 finished cleanly!", flush=True)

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

    out_manifest: dict[str, dict[str, Any]] = {}
    for cs in clip_specs:
        cid = cs["clip_id"]
        fgr = VIDU_DIR / f"{cid}_fgr.mp4"
        pha = VIDU_DIR / f"{cid}_pha.mp4"
        assert fgr.is_file() and pha.is_file(), f"Missing Vidu clip outputs for {cid}"
        out_manifest[cid] = {
            **cs,
            "fgr_path": str(fgr),
            "pha_path": str(pha),
        }
    return out_manifest


def main() -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)

    tts_map = generate_all_tts(gpu_id="7")

    # Compute exact acoustic character-level timings for all 5 student questions
    char_timings: dict[str, Any] = {}
    for ep in QA_EPISODES:
        qid = ep["id"]
        char_timings[qid] = compute_char_timings(
            ep["question_text"],
            Path(tts_map[f"{qid}_student"]["wav_path"]),
            lead_offset_s=0.45,
        )

    vidu_map = generate_vidu_clips(tts_map, gpu_ids=["2", "3", "4", "5", "6"])

    manifest = {
        "tts": tts_map,
        "char_timings": char_timings,
        "vidu": vidu_map,
    }
    (WORK_DIR / "live_qa_assets_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("ALL 25 CosyVoice3 WAVs + 5 Karaoke Char Timings + 10 Vidu S3 Clips READY!", flush=True)


if __name__ == "__main__":
    main()
