"""Embedded PPT Video Audio & Lecturer Narration Automatic Mixer.

Supports 3 explicit per-slide audio mixing policies for .pptx slides containing
real embedded .mp4 videos with audio tracks:
  1) mute_embedded       : Embedded video muted; lecturer speaks continuously.
  2) duck_under_lecturer : Smooth RMS envelope ducking (-15 dB under lecturer speech,
                           smoothly rising to -3 dB during natural pauses).
  3) alternate_solo      : Explicit [solo_start, solo_end] window where lecturer pauses
                           and embedded experiment video plays at full clarity (0 dB),
                           then smoothly ducks (-16 dB) when lecturer resumes commentary.

All outputs are loudness-normalized to -16 LUFS with true-peak limiting (-1.5 dBTP).
"""
from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import soundfile as sf


def _resample_mono_wav(src_media: Path, dst_wav: Path, sr: int = 24000, ffmpeg_bin: str = "ffmpeg") -> np.ndarray:
    subprocess.run(
        [ffmpeg_bin, "-nostdin", "-y", "-v", "error", "-i", str(src_media),
         "-vn", "-ac", "1", "-ar", str(sr), "-c:a", "pcm_s16le", str(dst_wav)],
        check=True,
    )
    y, _ = sf.read(str(dst_wav), dtype="float32")
    return y.reshape(-1)


def _normalize_lufs_ffmpeg(in_wav: Path, out_wav: Path, target_lufs: float = -16.0, sr: int = 24000, ffmpeg_bin: str = "ffmpeg") -> None:
    subprocess.run(
        [
            ffmpeg_bin, "-nostdin", "-y", "-v", "error", "-i", str(in_wav),
            "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11",
            "-ac", "1", "-ar", str(sr), "-c:a", "pcm_s16le", str(out_wav),
        ],
        check=True,
    )


def _compute_smooth_speech_activity(lecturer: np.ndarray, sr: int, win_ms: float = 60.0, smooth_ms: float = 220.0) -> np.ndarray:
    """Return smooth speech-presence envelope in [0, 1] for click-free ducking."""
    win = max(16, int(round(sr * win_ms / 1000.0)))
    sq = lecturer.astype(np.float64) ** 2
    ker = np.ones(win, dtype=np.float64) / float(win)
    rms = np.sqrt(np.maximum(0.0, np.convolve(sq, ker, mode="same")))
    # Speech gate threshold calibrated against RMS (above -34 dBFS relative to unit peak)
    gate = np.clip((rms - 0.014) / 0.024, 0.0, 1.0)
    # Asymmetric attack/release smoothing via broad Hann kernel (zero clicks)
    sm = max(32, int(round(sr * smooth_ms / 1000.0)))
    if sm % 2 == 0:
        sm += 1
    hwin = np.hanning(sm)
    hwin /= hwin.sum()
    env = np.convolve(np.pad(gate, sm // 2, mode="edge"), hwin, mode="valid")
    return np.clip(env, 0.0, 1.0).astype(np.float32)


def mix_embedded_video_and_lecturer(
    *,
    embedded_media: Path,
    lecturer_wav: Path,
    out_wav: Path,
    mode: str = "duck_under_lecturer",
    duration_sec: float = 12.0,
    duck_db: float = -15.0,
    idle_db: float = -3.0,
    solo_window: Optional[Tuple[float, float]] = None,
    sr: int = 24000,
    work_dir: Path,
    ffmpeg_bin: str = "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2",
) -> Dict[str, Any]:
    """Mix embedded PPT video audio with lecturer narration according to selected policy."""
    work_dir.mkdir(parents=True, exist_ok=True)
    emb_tmp = work_dir / f"emb_{mode}.wav"
    lec_tmp = work_dir / f"lec_{mode}.wav"
    raw_mix = work_dir / f"raw_mix_{mode}.wav"

    emb = _resample_mono_wav(embedded_media, emb_tmp, sr=sr, ffmpeg_bin=ffmpeg_bin)
    lec = _resample_mono_wav(lecturer_wav, lec_tmp, sr=sr, ffmpeg_bin=ffmpeg_bin)

    n = int(round(duration_sec * sr))
    if len(emb) < n:
        emb = np.pad(emb, (0, n - len(emb)))
    else:
        emb = emb[:n]
    if len(lec) < n:
        lec = np.pad(lec, (0, n - len(lec)))
    else:
        lec = lec[:n]

    # Match baseline RMS of embedded audio to ~0.85x lecturer before applying policy gains
    lec_rms = float(np.sqrt(np.mean(lec[np.abs(lec) > 0.01] ** 2))) if np.any(np.abs(lec) > 0.01) else 0.12
    emb_rms = float(np.sqrt(np.mean(emb[np.abs(emb) > 0.005] ** 2))) if np.any(np.abs(emb) > 0.005) else 0.12
    emb_scaled = emb * (lec_rms / max(emb_rms, 1e-4))

    duck_lin = 10.0 ** (duck_db / 20.0)
    idle_lin = 10.0 ** (idle_db / 20.0)

    if mode == "mute_embedded":
        emb_gain = np.zeros(n, dtype=np.float32)
        lec_gain = np.ones(n, dtype=np.float32)
    elif mode == "duck_under_lecturer":
        speech_env = _compute_smooth_speech_activity(lec, sr)
        emb_gain = (idle_lin * (1.0 - speech_env) + duck_lin * speech_env).astype(np.float32)
        lec_gain = np.ones(n, dtype=np.float32)
    elif mode == "alternate_solo":
        s0, s1 = solo_window if solo_window is not None else (0.6, 5.2)
        t_axis = np.arange(n, dtype=np.float32) / float(sr)
        # Smooth 250ms cosine ramps entering and leaving the embedded solo window
        ramp = 0.25
        solo_mask = np.zeros(n, dtype=np.float32)
        for i_s in range(n):
            t = t_axis[i_s]
            if t <= s0 - ramp or t >= s1 + ramp:
                solo_mask[i_s] = 0.0
            elif s0 <= t <= s1:
                solo_mask[i_s] = 1.0
            elif t < s0:
                u = (t - (s0 - ramp)) / ramp
                solo_mask[i_s] = 0.5 - 0.5 * math.cos(math.pi * u)
            else:
                u = (t - s1) / ramp
                solo_mask[i_s] = 0.5 + 0.5 * math.cos(math.pi * u)
        # During solo window: embedded video at 0 dB (1.0), lecturer silent (paused listening);
        # Outside solo window: lecturer speaks at 1.0, embedded audio smoothly ducked under commentary
        speech_env = _compute_smooth_speech_activity(lec * (1.0 - solo_mask), sr)
        commentary_emb = idle_lin * (1.0 - speech_env) + duck_lin * speech_env
        emb_gain = (solo_mask * 1.0 + (1.0 - solo_mask) * commentary_emb).astype(np.float32)
        lec_gain = (1.0 - solo_mask).astype(np.float32)
    else:
        raise ValueError(f"Unsupported mix mode: {mode}")

    mixed = lec * lec_gain + emb_scaled * emb_gain
    peak = float(np.max(np.abs(mixed))) + 1e-6
    if peak > 0.92:
        mixed = mixed * (0.92 / peak)

    sf.write(str(raw_mix), mixed.astype(np.float32), sr, subtype="PCM_16")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    _normalize_lufs_ffmpeg(raw_mix, out_wav, target_lufs=-16.0, sr=sr, ffmpeg_bin=ffmpeg_bin)

    # Compute summary telemetry (downsample gain envelope to 20 Hz for visualization)
    step = max(1, sr // 20)
    return {
        "mode": mode,
        "out_wav": str(out_wav),
        "duration_sec": duration_sec,
        "duck_db": duck_db,
        "idle_db": idle_db,
        "solo_window": list(solo_window) if solo_window else None,
        "min_emb_gain_db": round(20.0 * math.log10(max(1e-4, float(np.min(emb_gain)))), 2),
        "max_emb_gain_db": round(20.0 * math.log10(max(1e-4, float(np.max(emb_gain)))), 2),
        "emb_gain_20hz": [round(float(v), 4) for v in emb_gain[::step]],
        "lec_gain_20hz": [round(float(v), 4) for v in lec_gain[::step]],
    }
