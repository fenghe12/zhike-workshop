"""Beat-synchronized CosyVoice 3 TTS runner (plus explicit local macOS prototype helper)."""
from __future__ import annotations

import json
import os
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

from smartcourse.runtime.timing_binder import BeatSegment

SR = 16000


def read_wav_duration_s(wav_path: Path | str) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        return round(wf.getnframes() / float(max(1, wf.getframerate())), 4)


def concat_wavs_with_pauses(
    beat_wavs: list[tuple[Path, float]],
    out_wav: Path | str,
    sample_rate: int = SR,
) -> tuple[Path, float]:
    chunks: list[np.ndarray] = []
    for wav_p, pause_s in beat_wavs:
        with wave.open(str(wav_p), "rb") as wf:
            pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
            chunks.append(pcm)
        if pause_s > 0.0:
            chunks.append(np.zeros(int(round(pause_s * sample_rate)), dtype=np.float32))
    full = np.concatenate(chunks, axis=0) if chunks else np.zeros(sample_rate // 2, dtype=np.float32)
    s16 = np.clip(full * 32767.0, -32768, 32767).astype(np.int16)
    out_p = Path(out_wav)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_p), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(s16.tobytes())
    return out_p, round(len(full) / float(sample_rate), 4)


def synthesize_beats_cosyvoice_remote(
    beats: list[BeatSegment],
    out_dir: Path | str,
    runtime_tmp_dir: Path | str,
    base_dir: str,
    cosyvoice_python: str,
    model_dir: str,
    prompt_wav: str,
    gpu_index: str = "0",
    instruction: str = "You are a helpful assistant. 请用清晰、温和、自然平稳的高校女讲师中文授课语气朗读，避免夸张感叹。<|endofprompt|>",
    zero_shot_prompt_text: str | None = None,
    allow_shared_gpu: bool = False,
) -> dict[str, Any]:
    """Run CosyVoice 3 offline synthesis sequentially on ONE GPU inside persistent volumes."""
    from smartcourse.runtime.gpu_guard import admit_single_gpu_workload

    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    tmp_p = Path(runtime_tmp_dir)
    tmp_p.mkdir(parents=True, exist_ok=True)
    admit_single_gpu_workload(
        requested_gpu=str(gpu_index),
        workload="cosyvoice3",
        allow_gpu_switch=False,
        allow_shared_gpu=bool(allow_shared_gpu),
        save_report_path=out_p / "gpu_admission_cosyvoice.json",
    )

    jobs = [
        {"id": b.beat_id, "tts_text": b.tts_text, "out": str(out_p / f"{b.beat_id}.wav")}
        for b in beats
        if b.tts_text.strip()
    ]
    jobs_json = out_p / "cosyvoice_jobs.json"
    res_json = out_p / "cosyvoice_res.json"
    jobs_json.write_text(json.dumps(jobs, ensure_ascii=False, indent=2), encoding="utf-8")

    zs_txt_val = zero_shot_prompt_text or ""
    worker_py = out_p / "_run_cosyvoice_worker.py"
    worker_code = f'''
import json, os, sys, time, types, wave
from pathlib import Path
D = Path({base_dir!r})
TMP = Path({str(tmp_p)!r})
TMP.mkdir(parents=True, exist_ok=True)
os.environ.update({{
    "CUDA_VISIBLE_DEVICES": {gpu_index!r},
    "TMPDIR": str(TMP), "TEMP": str(TMP), "TMP": str(TMP),
    "XDG_CACHE_HOME": str(D / "cache/xdg"),
    "MODELSCOPE_CACHE": str(D / "cache/modelscope"),
    "HF_HOME": str(D / "cache/hf"),
    "TORCH_HOME": str(D / "cache/torch"),
    "MODELSCOPE_OFFLINE": "1", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
}})
for p in [str(D / "repos/CosyVoice-local"), str(D / "repos/CosyVoice-local/third_party/Matcha-TTS")]:
    if p not in sys.path:
        sys.path.insert(0, p)
for _u in ("wetext", "gdown", "wget", "pyworld"):
    if _u not in sys.modules:
        sys.modules[_u] = types.ModuleType(_u)
import numpy as np
import scipy.signal
from cosyvoice.cli.cosyvoice import CosyVoice3

model = CosyVoice3({model_dir!r}, load_trt=False, fp16=True)
jobs = json.loads(Path({str(jobs_json)!r}).read_text(encoding="utf-8"))
zs_prompt = {zs_txt_val!r}
out_res = {{}}
for j in jobs:
    t0 = time.time()
    if zs_prompt:
        zs_full = zs_prompt if "<|endofprompt|>" in zs_prompt else ("You are a helpful assistant.<|endofprompt|>" + zs_prompt)
        gen = model.inference_zero_shot(j["tts_text"], zs_full, {prompt_wav!r}, stream=False)
    else:
        gen = model.inference_instruct2(j["tts_text"], {instruction!r}, {prompt_wav!r}, stream=False)
    chunks = [o["tts_speech"].detach().cpu().numpy().squeeze() for o in gen]
    wav = np.concatenate(chunks, axis=0).astype(np.float32)
    g = int(np.gcd(int(model.sample_rate), 16000))
    wav = scipy.signal.resample_poly(wav, 16000 // g, int(model.sample_rate) // g).astype(np.float32)
    peak = float(np.max(np.abs(wav)) + 1e-6)
    wav = wav * (0.85 / max(peak, 0.85))
    s16 = np.clip(wav * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(j["out"], "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(16000); wf.writeframes(s16.tobytes())
    out_res[j["id"]] = {{"wav": j["out"], "dur_s": round(len(wav) / 16000.0, 4), "gen_s": round(time.time() - t0, 2)}}
    print("COSY_BEAT", j["id"], out_res[j["id"]]["dur_s"], flush=True)
Path({str(res_json)!r}).write_text(json.dumps(out_res, ensure_ascii=False, indent=2), encoding="utf-8")
'''
    worker_py.write_text(worker_code, encoding="utf-8")
    py_bin = cosyvoice_python
    run_env = os.environ.copy()
    conda_py312 = Path("/platform/conda/bin/python3.12")
    site_py312 = Path(base_dir) / "envs/cosyvoice3/lib/python3.12/site-packages"
    if conda_py312.is_file() and site_py312.is_dir():
        py_bin = str(conda_py312)
        prev_pp = run_env.get("PYTHONPATH", "")
        run_env["PYTHONPATH"] = f"{site_py312}:{prev_pp}" if prev_pp else str(site_py312)
    run_env.update({"TMPDIR": str(tmp_p), "TEMP": str(tmp_p), "TMP": str(tmp_p)})
    pr = subprocess.run(
        [py_bin, "-u", str(worker_py)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        env=run_env,
        timeout=300,
    )
    if pr.returncode != 0 or not res_json.is_file():
        return {"ok": False, "backend": "cosyvoice3", "error": (pr.stderr or pr.stdout)[-1000:]}
    res = json.loads(res_json.read_text(encoding="utf-8"))
    durations = {bid: float(info["dur_s"]) for bid, info in res.items()}
    beat_wavs = [(Path(res[b.beat_id]["wav"]), b.pause_after_s) for b in beats if b.beat_id in res]
    merged_wav, total_dur = concat_wavs_with_pauses(beat_wavs, out_p / "merged_turn.wav")
    return {
        "ok": True,
        "backend": "cosyvoice3",
        "fallback_used": 0.0,
        "beat_durations": durations,
        "beat_wavs": {k: v["wav"] for k, v in res.items()},
        "merged_wav": str(merged_wav),
        "total_dur_s": total_dur,
    }


def synthesize_beats_local_say(
    beats: list[BeatSegment],
    out_dir: Path | str,
    runtime_tmp_dir: Path | str,
    voice: str = "Tingting",
    rate: int = 195,
) -> dict[str, Any]:
    """Explicit macOS prototype TTS for local integration checks (marks fallback_used=1.0)."""
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    tmp_p = Path(runtime_tmp_dir)
    tmp_p.mkdir(parents=True, exist_ok=True)

    durations: dict[str, float] = {}
    beat_wavs_map: dict[str, str] = {}
    concat_items: list[tuple[Path, float]] = []

    for b in beats:
        aiff = tmp_p / f"{b.beat_id}.aiff"
        wav_p = out_p / f"{b.beat_id}.wav"
        try:
            subprocess.run(["say", "-v", voice, "-r", str(rate), "-o", str(aiff), b.tts_text], check=True, stdin=subprocess.DEVNULL, capture_output=True)
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(aiff), "-ac", "1", "-ar", str(SR), "-sample_fmt", "s16", str(wav_p)], check=True, stdin=subprocess.DEVNULL)
        except (FileNotFoundError, subprocess.CalledProcessError):
            # Generate deterministic silent placeholder wav matching estimated duration if `say` voice unavailable
            n_samp = max(SR // 2, int(round(b.audio_dur_s * SR)))
            with wave.open(str(wav_p), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(SR)
                wf.writeframes(np.zeros(n_samp, dtype=np.int16).tobytes())
        dur = read_wav_duration_s(wav_p)
        durations[b.beat_id] = dur
        beat_wavs_map[b.beat_id] = str(wav_p)
        concat_items.append((wav_p, b.pause_after_s))

    merged_wav, total_dur = concat_wavs_with_pauses(concat_items, out_p / "merged_turn.wav")
    return {
        "ok": True,
        "backend": "local_say_prototype",
        "fallback_used": 1.0,
        "beat_durations": durations,
        "beat_wavs": beat_wavs_map,
        "merged_wav": str(merged_wav),
        "total_dur_s": total_dur,
    }
