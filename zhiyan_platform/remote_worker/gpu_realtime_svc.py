#!/usr/bin/env python3
"""Persistent Remote GPU Microservice (GPU 0: warm CosyVoice 3 + SenseVoice ASR + Vidu S3 lipsync).

Runs purely on Python stdlib ThreadingHTTPServer + existing persistent CosyVoice3/ONNX env.
Zero non-persistent temp writes: all tmp/cache/output paths strictly live under REMOTE_BASE.
Supports:
  GET  /health  -> GPU & model readiness + active queue stats
  POST /tts     -> Fast warm CosyVoice 3 synthesis (Chinese + EN/JA/KO/DE/FR/RU/ES same-speaker!)
  POST /asr     -> Fast warm SenseVoice-Small-INT8 ONNX transcription (+ domain lexicon & optional CER)
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import subprocess
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import resample_poly

FH_ROOT = Path(os.environ.get("ZHIYAN_REMOTE_FH_ROOT", "/mnt/shared/smartcourse"))
LIVE_ROOT = Path(os.environ.get("ZHIYAN_REMOTE_LIVE_ROOT", str(FH_ROOT / "smartcourse_qwen4_live_20261227")))
ASSETS_ROOT = LIVE_ROOT / "assets_bundle"
REMOTE_BASE = Path(os.environ.get("ZHIYAN_REMOTE_BASE", str(FH_ROOT / "zhiyan_platform")))
TMP_DIR = REMOTE_BASE / "tmp"
CACHE_DIR = REMOTE_BASE / "cache" / "tts_audio"
TMP_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

sys.path[:0] = [
    str(ASSETS_ROOT / "repos/CosyVoice-local"),
    str(ASSETS_ROOT / "repos/CosyVoice-local/third_party/Matcha-TTS"),
    str(LIVE_ROOT / "smartcourse/src"),
]

import torch
from cosyvoice.cli.cosyvoice import CosyVoice3
from smartcourse.renderers.asr_offline import SenseVoiceONNX, char_error_rate, normalize_domain_lexicon

CFG_B = json.loads((LIVE_ROOT / "smartcourse/configs/studios/studio_b_bright_female.json").read_text(encoding="utf-8"))
CFG_A = json.loads((LIVE_ROOT / "smartcourse/configs/studios/studio_a_dark_male.json").read_text(encoding="utf-8"))
SENSEVOICE_DIR = ASSETS_ROOT / "models/locraftapp/vidu-s3-avatar-mini-int4/asr/sensevoice-small-int8"

LANG_INSTRUCTIONS = {
    "zh": "You are a helpful assistant. 请用清脆、亲切、条理清晰的青年高校女副教授中文授课语气朗读，语调平和自然，避免撒娇和夸张感叹。<|endofprompt|>",
    "en": "You are a helpful assistant. Please speak in clear, warm, articulate English like a university computer science professor teaching a class, keeping a steady natural pace.<|endofprompt|>",
    "ja": "You are a helpful assistant. 大学の情報工学の女性准教授のように、明瞭で親しみやすく落ち着いた自然な日本語で話してください。<|endofprompt|>",
    "ko": "You are a helpful assistant. 대학교 컴퓨터공학과 교수님처럼 또렷하고 친근하며 차분한 한국어로 설명해 주세요.<|endofprompt|>",
    "de": "You are a helpful assistant. Bitte sprechen Sie klar, freundlich und strukturiert auf Deutsch wie eine Universitätsprofessorin im Unterricht.<|endofprompt|>",
    "fr": "You are a helpful assistant. Veuillez parler en français de manière claire, chaleureuse et structurée comme une professeure d'université.<|endofprompt|>",
    "es": "You are a helpful assistant. Por favor habla en español claro, cálido y estructurado como una profesora universitaria en clase.<|endofprompt|>",
    "ru": "You are a helpful assistant. Пожалуйста, говорите по-русски четко, доброжелательно и структурированно, как преподаватель университета.<|endofprompt|>",
}

SPEAKER_PROMPTS = {
    "teacher": CFG_B["teacher_prompt_wav"],
    "student_male": CFG_B["student_prompt_wav"],
    "student_female": CFG_A["student_prompt_wav"],
}

STUDENT_INSTRUCTIONS = {
    "student_male": {
        "zh": "You are a helpful assistant. 请用清晰、自然、聪敏好奇的年轻男大学生课堂提问语气朗读，语速明快自然。<|endofprompt|>",
        "en": "You are a helpful assistant. Speak in clear, natural, curious English like a bright male undergraduate student asking a question in class.<|endofprompt|>",
    },
    "student_female": {
        "zh": "You are a helpful assistant. 请用清晰、自然、活泼好奇的年轻女大学生课堂提问语气朗读，语速明快自然。<|endofprompt|>",
        "en": "You are a helpful assistant. Speak in clear, natural, curious English like a bright female undergraduate student asking a question in class.<|endofprompt|>",
    },
}

TTS_LOCK = threading.Lock()
ASR_LOCK = threading.Lock()
STATS = {"tts_calls": 0, "tts_cache_hits": 0, "asr_calls": 0, "started_at": time.time()}

print("[zhiyan-gpu-svc] Loading Fun-CosyVoice3-0.5B-2512 on CUDA...", flush=True)
assert torch.cuda.is_available(), "CUDA GPU is required for CosyVoice3"
TTS_MODEL = CosyVoice3(str(ASSETS_ROOT / "models/Fun-CosyVoice3-0.5B-2512"), load_trt=False, fp16=True)
print("[zhiyan-gpu-svc] CosyVoice3 loaded! Providers:", TTS_MODEL.frontend.speech_tokenizer_session.get_providers(), flush=True)

print("[zhiyan-gpu-svc] Loading SenseVoice-Small-INT8 ONNX...", flush=True)
ASR_MODEL = SenseVoiceONNX(SENSEVOICE_DIR)
print("[zhiyan-gpu-svc] SenseVoice ONNX loaded!", flush=True)


def _encode_flac_24k(raw_wav: bytes, key: str) -> bytes | None:
    """Encode 48kHz WAV into compact lossless 24kHz mono FLAC (~12x smaller over SSH tunnel)."""
    in_p = TMP_DIR / f"wire_{key}_{threading.get_ident()}.wav"
    out_p = TMP_DIR / f"wire_{key}_{threading.get_ident()}.flac"
    try:
        in_p.write_bytes(raw_wav)
        cp = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(in_p), "-ac", "1", "-ar", "24000", "-c:a", "flac", str(out_p)],
            timeout=10,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if cp.returncode == 0 and out_p.is_file() and out_p.stat().st_size > 1000:
            return out_p.read_bytes()
    except Exception:
        pass
    finally:
        for fp in (in_p, out_p):
            try:
                fp.unlink(missing_ok=True)
            except Exception:
                pass
    return None


def _synth_tts(text: str, speaker: str = "teacher", lang: str = "zh", speed_hint: str = "normal", force: bool = False, wire_format: str = "wav") -> dict[str, Any]:
    text = str(text or "").strip()
    if not text:
        raise ValueError("Empty TTS text")
    speaker = speaker if speaker in SPEAKER_PROMPTS else "teacher"
    lang = lang if lang in LANG_INSTRUCTIONS else "zh"

    if speaker == "teacher":
        instr = LANG_INSTRUCTIONS[lang]
        if speed_hint == "slow" and lang == "zh":
            instr = "You are a helpful assistant. 请用清脆、亲切、语速稍慢且格外耐心的青年高校女副教授中文授课语气朗读，把每个关键步骤讲清楚。<|endofprompt|>"
        elif speed_hint == "fast" and lang == "zh":
            instr = "You are a helpful assistant. 请用干练明快、条理清晰的青年高校女副教授中文授课语气朗读，节奏紧凑自然。<|endofprompt|>"
    else:
        instr = STUDENT_INSTRUCTIONS.get(speaker, {}).get(lang, LANG_INSTRUCTIONS[lang])

    prompt_wav = SPEAKER_PROMPTS[speaker]
    key = hashlib.sha256(f"v1|{speaker}|{lang}|{speed_hint}|{text}".encode("utf-8")).hexdigest()[:24]
    wav_file = CACHE_DIR / f"{key}.wav"
    meta_file = CACHE_DIR / f"{key}.json"

    t0 = time.time()
    if not force and wav_file.is_file() and meta_file.is_file():
        STATS["tts_cache_hits"] += 1
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        raw_cached = wav_file.read_bytes()
        if wire_format == "flac":
            flac_bytes = _encode_flac_24k(raw_cached, key)
            if flac_bytes is not None:
                return {
                    **meta,
                    "cache_hit": True,
                    "elapsed_s": round(time.time() - t0, 4),
                    "audio_format": "flac",
                    "flac_b64": base64.b64encode(flac_bytes).decode("ascii"),
                }
        return {
            **meta,
            "cache_hit": True,
            "elapsed_s": round(time.time() - t0, 4),
            "audio_format": "wav",
            "wav_b64": base64.b64encode(raw_cached).decode("ascii"),
        }

    with TTS_LOCK:
        outs = TTS_MODEL.inference_instruct2(text, instr, prompt_wav, stream=False, text_frontend=False)
        sound = np.concatenate([o["tts_speech"].detach().cpu().numpy().reshape(-1) for o in outs])

    g = math.gcd(48000, TTS_MODEL.sample_rate)
    sig = resample_poly(sound, 48000 // g, TTS_MODEL.sample_rate // g)
    if not np.isfinite(sig).all() or sig.size < 4000:
        raise RuntimeError("Invalid synthesized audio waveform")
    pcm = (sig * 0.88 / max(float(abs(sig).max()), 0.88) * 32767.0).astype("int16")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setparams((1, 2, 48000, 0, "NONE", ""))
        wf.writeframes(pcm.tobytes())
    raw_wav = buf.getvalue()
    wav_file.write_bytes(raw_wav)

    dur = round(len(pcm) / 48000.0, 4)
    meta = {
        "cache_key": key,
        "utterance": text,
        "speaker": speaker,
        "lang": lang,
        "speed_hint": speed_hint,
        "duration_s": dur,
        "sample_rate": 48000,
        "engine": "Fun-CosyVoice3-0.5B-2512",
        "prompt_wav": Path(prompt_wav).name,
    }
    meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    STATS["tts_calls"] += 1
    if wire_format == "flac":
        flac_bytes = _encode_flac_24k(raw_wav, key)
        if flac_bytes is not None:
            return {
                **meta,
                "cache_hit": False,
                "elapsed_s": round(time.time() - t0, 4),
                "audio_format": "flac",
                "flac_b64": base64.b64encode(flac_bytes).decode("ascii"),
            }
    return {
        **meta,
        "cache_hit": False,
        "elapsed_s": round(time.time() - t0, 4),
        "audio_format": "wav",
        "wav_b64": base64.b64encode(raw_wav).decode("ascii"),
    }


def _run_asr(audio_bytes: bytes, ext: str = "wav", lang: str = "auto", reference_text: str = "") -> dict[str, Any]:
    t0 = time.time()
    uid = f"asr_{int(time.time()*1000)}_{threading.get_ident()}"
    in_p = TMP_DIR / f"{uid}.{ext.lstrip('.') or 'wav'}"
    wav16_p = TMP_DIR / f"{uid}_16k.wav"
    try:
        in_p.write_bytes(audio_bytes)
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(in_p), "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(wav16_p)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with wave.open(str(wav16_p), "rb") as wf:
            pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
        wav_f32 = pcm.astype(np.float32) / 32768.0
        with ASR_LOCK:
            raw_text = ASR_MODEL._transcribe_single_chunk(wav_f32, lang=lang)
        norm_text = normalize_domain_lexicon(raw_text)
        STATS["asr_calls"] += 1
        res: dict[str, Any] = {
            "raw_text": raw_text,
            "text": norm_text,
            "lang": lang,
            "duration_s": round(len(pcm) / 16000.0, 3),
            "elapsed_s": round(time.time() - t0, 4),
            "engine": "SenseVoice-Small-INT8-ONNX",
        }
        if reference_text:
            res["cer"] = char_error_rate(reference_text, norm_text)
        return res
    finally:
        for fp in (in_p, wav16_p):
            try:
                fp.unlink(missing_ok=True)
            except Exception:
                pass


VIDU_WORKER = FH_ROOT / "smartcourse_film_proto_20261228" / "vidu_worker" / "remote_vidu_worker.py"
VIDU_CACHE_DIR = REMOTE_BASE / "cache" / "vidu_lipsync"
VIDU_CACHE_DIR.mkdir(parents=True, exist_ok=True)

BASE_TEACHER_PROMPT = (
    "Studio medium shot of a warm, articulate young Chinese female university computer science associate professor "
    "wearing a tailored navy blazer over a white shirt, speaking clearly to camera with natural head nods and subtle "
    "open-hand gestures, clean neutral studio background, crisp lighting, steady camera."
)


def _run_vidu_lipsync(audio_bytes: bytes, clip_id: str, lang: str = "zh", max_dur_s: float = 8.0, include_matte: bool = False) -> dict[str, Any]:
    """Generate a real audio-driven Vidu S3 + RVM matted 640x960 lip-synced teacher MP4 on GPU 0."""
    t0 = time.time()
    ck = hashlib.sha256(audio_bytes + lang.encode("utf-8")).hexdigest()[:20]
    cached_mp4 = VIDU_CACHE_DIR / f"ls_{ck}.mp4"
    cached_fgr = VIDU_CACHE_DIR / f"ls_{ck}_fgr.mp4"
    cached_pha = VIDU_CACHE_DIR / f"ls_{ck}_pha.mp4"
    cached_meta = VIDU_CACHE_DIR / f"ls_{ck}_meta.json"
    if cached_mp4.is_file() and (not include_matte or (cached_fgr.is_file() and cached_pha.is_file())):
        raw_mp4 = cached_mp4.read_bytes()
        resp: dict[str, Any] = {
            "clip_id": clip_id,
            "cache_hit": True,
            "elapsed_s": round(time.time() - t0, 3),
            "engine": "vidu-s3-avatar-mini-int4",
            "mp4_b64": base64.b64encode(raw_mp4).decode("ascii"),
        }
        if include_matte:
            resp["fgr_b64"] = base64.b64encode(cached_fgr.read_bytes()).decode("ascii")
            resp["pha_b64"] = base64.b64encode(cached_pha.read_bytes()).decode("ascii")
            if cached_meta.is_file():
                resp["matte_meta"] = json.loads(cached_meta.read_text(encoding="utf-8"))
        return resp

    job_dir = TMP_DIR / f"lipsync_{ck}_{int(time.time())}"
    out_dir = job_dir / "out"
    job_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    in_wav = job_dir / "raw_in.wav"
    trim_wav = job_dir / "trimmed.wav"
    in_wav.write_bytes(audio_bytes)
    try:
        # Normalize to 48kHz mono, cap at max_dur_s, and pad with silence so driving audio strictly covers dur_05!
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(in_wav), "-t", f"{max_dur_s:.1f}", "-ac", "1", "-ar", "48000", str(trim_wav)],
            check=True,
        )
        with wave.open(str(trim_wav), "rb") as wf:
            pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
            sr_w = wf.getframerate()
        raw_dur = len(pcm) / float(sr_w)
        dur_05 = round(max(2.5, math.ceil(raw_dur * 2.0) / 2.0), 1)
        need_samples = int(round((dur_05 + 0.45) * sr_w))
        if len(pcm) < need_samples:
            pcm = np.concatenate([pcm, np.zeros(need_samples - len(pcm), dtype=np.int16)])
            with wave.open(str(trim_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr_w)
                wf.writeframes(pcm.tobytes())
        manifest = [{
            "clip_id": clip_id,
            "page": 1,
            "sig": f"ls_{ck}_{dur_05}",
            "wav_path": str(trim_wav),
            "dur_s": dur_05,
            "prompt_timeline": [{"start": 0.0, "end": dur_05, "prompt": BASE_TEACHER_PROMPT}],
        }]
        mf_path = job_dir / "manifest.json"
        mf_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        env = dict(os.environ)
        env["PATH"] = f"{ASSETS_ROOT / 'build/build-sm90-u22/bin'}:{env.get('PATH', '')}"
        env["CUDA_VISIBLE_DEVICES"] = os.environ.get("CUDA_VISIBLE_DEVICES", "0")
        env["TMPDIR"] = str(job_dir)
        env["TEMP"] = str(job_dir)
        env["TMP"] = str(job_dir)
        env["PYTHONPATH"] = f"{ASSETS_ROOT / 'envs/cosyvoice3/lib/python3.12/site-packages'}:{ASSETS_ROOT / 'envs/smartcourse-u22-overlay'}"
        with TTS_LOCK:
            subprocess.run(
                [
                    str(LIVE_ROOT / "envs/py312_conda/bin/python3.12"),
                    "-u", str(VIDU_WORKER),
                    "--manifest", str(mf_path),
                    "--gpu", "0",
                    "--out-dir", str(out_dir),
                    "--tmp-dir", str(job_dir),
                    "--cache-dir", str(REMOTE_BASE / "cache"),
                ],
                check=True,
                env=env,
            )

        fgr = out_dir / f"{clip_id}_fgr.mp4"
        pha = out_dir / f"{clip_id}_pha.mp4"
        if not (fgr.is_file() and pha.is_file()):
            raise RuntimeError("Vidu S3 worker did not produce fgr/pha clips")

        # Composite RVM matted foreground over ZhiYan deep-sea studio backdrop (640x960 @ 24fps) with synced audio!
        comp_mp4 = job_dir / "comp.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "lavfi", "-i", f"color=c=#08304d:s=640x960:r=24:d={dur_05:.2f}",
                "-i", str(fgr),
                "-i", str(pha),
                "-i", str(trim_wav),
                "-filter_complex",
                "[1:v]scale=640:960:force_original_aspect_ratio=increase,crop=640:960,format=rgb24[fg];"
                "[2:v]scale=640:960:force_original_aspect_ratio=increase,crop=640:960,format=gray[al];"
                "[fg][al]alphamerge[cut];[0:v][cut]overlay=0:0:shortest=1,format=yuv420p[v]",
                "-map", "[v]", "-map", "3:a:0",
                "-c:v", "libx264", "-preset", "fast", "-crf", "20",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                "-shortest", "-movflags", "+faststart",
                str(comp_mp4),
            ],
            check=True,
        )
        raw_mp4 = comp_mp4.read_bytes()
        cached_mp4.write_bytes(raw_mp4)
        fgr_bytes = fgr.read_bytes()
        pha_bytes = pha.read_bytes()
        cached_fgr.write_bytes(fgr_bytes)
        cached_pha.write_bytes(pha_bytes)
        meta_p = out_dir / f"{clip_id}_meta.json"
        matte_meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.is_file() else {
            "clip_id": clip_id, "page": 1, "dur_s": dur_05, "fps": 24, "w": 576, "h": 1008,
            "bbox": {"w": 576, "h": 1008, "y_top": 117, "y_bot": 962, "head_cx": 288.0},
        }
        cached_meta.write_text(json.dumps(matte_meta, ensure_ascii=False, indent=2), encoding="utf-8")
        resp = {
            "clip_id": clip_id,
            "duration_s": dur_05,
            "cache_hit": False,
            "elapsed_s": round(time.time() - t0, 3),
            "engine": "vidu-s3-avatar-mini-int4",
            "mp4_b64": base64.b64encode(raw_mp4).decode("ascii"),
        }
        if include_matte:
            resp["fgr_b64"] = base64.b64encode(fgr_bytes).decode("ascii")
            resp["pha_b64"] = base64.b64encode(pha_bytes).decode("ascii")
            resp["matte_meta"] = matte_meta
        return resp
    finally:
        import shutil
        shutil.rmtree(job_dir, ignore_errors=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    def _send_json(self, payload: Any, code: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            mem_used = round(torch.cuda.memory_allocated() / 1048576.0, 1)
            self._send_json({
                "status": "ok",
                "gpu_name": torch.cuda.get_device_name(0),
                "cuda_mem_mb": mem_used,
                "tts_engine": "Fun-CosyVoice3-0.5B-2512",
                "asr_engine": "SenseVoice-Small-INT8-ONNX",
                "languages": list(LANG_INSTRUCTIONS.keys()),
                "stats": STATS,
            })
            return
        self._send_json({"error": "not_found"}, 404)

    def do_POST(self) -> None:
        try:
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n) if n > 0 else b"{}"
            body = json.loads(raw.decode("utf-8"))
            if self.path == "/tts":
                res = _synth_tts(
                    text=body.get("text", ""),
                    speaker=body.get("speaker", "teacher"),
                    lang=body.get("lang", "zh"),
                    speed_hint=body.get("speed_hint", "normal"),
                    force=bool(body.get("force", False)),
                    wire_format=str(body.get("wire_format", "wav")),
                )
                self._send_json(res, 200)
                return
            if self.path == "/asr":
                audio_b64 = body.get("audio_b64", "")
                if not audio_b64:
                    self._send_json({"error": "missing audio_b64"}, 400)
                    return
                res = _run_asr(
                    audio_bytes=base64.b64decode(audio_b64),
                    ext=body.get("ext", "wav"),
                    lang=body.get("lang", "auto"),
                    reference_text=body.get("reference_text", ""),
                )
                self._send_json(res, 200)
                return
            if self.path == "/lipsync":
                audio_b64 = body.get("audio_b64", "")
                if not audio_b64:
                    self._send_json({"error": "missing audio_b64"}, 400)
                    return
                res = _run_vidu_lipsync(
                    audio_bytes=base64.b64decode(audio_b64),
                    clip_id=str(body.get("clip_id") or f"ls_{int(time.time())}"),
                    lang=str(body.get("lang", "zh")),
                    max_dur_s=float(body.get("max_dur_s", 8.0)),
                    include_matte=bool(body.get("include_matte", False)),
                )
                self._send_json(res, 200)
                return
            self._send_json({"error": "not_found"}, 404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, 500)


def main() -> None:
    port = int(os.environ.get("ZHIYAN_GPU_SVC_PORT", "18101"))
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"[zhiyan-gpu-svc] Listening on http://127.0.0.1:{port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
