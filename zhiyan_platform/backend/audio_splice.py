"""Frame-Accurate Single-Sentence Audio Splicer for Word-Level Pronunciation Overrides.

Splices a newly synthesized CosyVoice 3 single-sentence WAV directly into the course master MP4
at the exact beat timestamp recorded in `render_timeline.json` WITHOUT re-encoding video (`-c:v copy`).
All intermediate audio files live strictly under `zhiyan_platform/tmp/`.
"""
from __future__ import annotations

import json
import os
import subprocess
import uuid
import wave
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import resample_poly

from backend.db import ZHIYAN_ROOT

TARGET_SR = 48000


def _read_wav_f32(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        n = wf.getnframes()
        raw = wf.readframes(n)
    if sw == 2:
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 4:
        arr = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported sample width {sw}")
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1)
    if sr != TARGET_SR:
        arr = resample_poly(arr, TARGET_SR, sr).astype(np.float32)
    return arr, TARGET_SR


def _write_wav_i16(path: Path, arr: np.ndarray, sr: int = TARGET_SR) -> None:
    clipped = np.clip(arr, -0.99, 0.99)
    i16 = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(i16.tobytes())


def splice_beat_audio_into_master_mp4(
    *,
    master_mp4: Path,
    timeline_path: Path,
    slide_page: int,
    beat_index: int,
    new_beat_wav: Path,
    course_audio_dir: Path | None = None,
) -> dict[str, Any]:
    """Splice `new_beat_wav` cleanly into `master_mp4` at the exact timestamp of `(slide_page, beat_index)`."""
    if not master_mp4.is_file() or not timeline_path.is_file() or not new_beat_wav.is_file():
        return {"spliced": False, "reason": "missing_master_or_timeline"}

    tl = json.loads(timeline_path.read_text(encoding="utf-8"))
    target_sl = next((sl for sl in tl.get("slides", []) if int(sl.get("page", -1)) == int(slide_page)), None)
    if target_sl is None:
        return {"spliced": False, "reason": f"slide_{slide_page}_not_in_timeline"}

    sl_start = float(target_sl.get("global_start_s", target_sl.get("start_s", 0.0)))
    beat_times = target_sl.get("beat_times")
    beats = target_sl.get("beats", [])
    if isinstance(beat_times, list) and 0 <= beat_index < len(beat_times):
        bt_pair = beat_times[beat_index]
        t_start = sl_start + float(bt_pair[0])
        t_end = sl_start + float(bt_pair[1])
    elif isinstance(beats, list) and 0 <= beat_index < len(beats):
        bt = beats[beat_index]
        if "global_start_s" in bt and "global_end_s" in bt:
            t_start = float(bt["global_start_s"])
            t_end = float(bt["global_end_s"])
        elif "start_s" in bt and "end_s" in bt:
            b_s = float(bt["start_s"])
            b_e = float(bt["end_s"])
            if sl_start > 1.0 and b_s < sl_start:
                t_start = sl_start + b_s
                t_end = sl_start + b_e
            else:
                t_start = b_s
                t_end = b_e
        else:
            return {"spliced": False, "reason": "no_beat_timestamps"}
    else:
        return {"spliced": False, "reason": f"beat_{beat_index}_out_of_range"}

    win_dur = max(0.2, t_end - t_start)
    tmp_dir = ZHIYAN_ROOT / "tmp" / f"splice_{uuid.uuid4().hex[:8]}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    orig_wav = tmp_dir / "master_orig.wav"
    fit_wav = tmp_dir / "new_beat_fit.wav"
    spliced_wav = tmp_dir / "master_spliced.wav"
    remux_mp4 = master_mp4.with_suffix(".splicing.mp4")

    env = dict(os.environ, TMPDIR=str(tmp_dir), TEMP=str(tmp_dir), TMP=str(tmp_dir))
    try:
        # 1. Extract master audio to 48kHz mono PCM
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(master_mp4), "-vn", "-ac", "1", "-ar", str(TARGET_SR), str(orig_wav)],
            check=True, env=env,
        )
        master_arr, _ = _read_wav_f32(orig_wav)
        new_arr, _ = _read_wav_f32(new_beat_wav)
        new_dur = len(new_arr) / float(TARGET_SR)

        # 2. Match beat slot length cleanly (gentle ffmpeg atempo within [0.85, 1.35] if slightly longer)
        if new_dur > win_dur + 0.08:
            ratio = min(1.35, max(1.0, new_dur / max(0.3, win_dur - 0.05)))
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-i", str(new_beat_wav),
                    "-af", f"atempo={ratio:.3f}",
                    "-ac", "1", "-ar", str(TARGET_SR), str(fit_wav),
                ],
                check=True, env=env,
            )
            new_arr, _ = _read_wav_f32(fit_wav)

        # 3. Splice into [i0:i1] with 20ms crossfade edges for zero click artifacts
        i0 = max(0, int(round(t_start * TARGET_SR)))
        i1 = min(len(master_arr), int(round(t_end * TARGET_SR)))
        slot_len = max(1, i1 - i0)
        slot_buf = np.zeros(slot_len, dtype=np.float32)
        copy_n = min(slot_len, len(new_arr))
        slot_buf[:copy_n] = new_arr[:copy_n]

        # Match loudness gently to original beat segment if non-silent
        orig_rms = float(np.sqrt(np.mean(master_arr[i0:i1] ** 2) + 1e-9))
        new_rms = float(np.sqrt(np.mean(slot_buf[:copy_n] ** 2) + 1e-9))
        if orig_rms > 0.005 and new_rms > 0.005:
            gain = max(0.6, min(1.6, orig_rms / new_rms))
            slot_buf = np.clip(slot_buf * gain, -0.98, 0.98)

        fade = min(int(0.02 * TARGET_SR), slot_len // 6)
        if fade > 4:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            master_arr[i0 : i0 + fade] = master_arr[i0 : i0 + fade] * (1.0 - ramp) + slot_buf[:fade] * ramp
            master_arr[i0 + fade : i1 - fade] = slot_buf[fade : slot_len - fade]
            master_arr[i1 - fade : i1] = slot_buf[slot_len - fade :] * (1.0 - ramp) + master_arr[i1 - fade : i1] * ramp
        else:
            master_arr[i0:i1] = slot_buf

        _write_wav_i16(spliced_wav, master_arr, TARGET_SR)

        # 4. Remux with zero video re-encoding (-c:v copy)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-i", str(master_mp4),
                "-i", str(spliced_wav),
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(TARGET_SR),
                "-movflags", "+faststart", "-shortest",
                str(remux_mp4),
            ],
            check=True, env=env,
        )
        os.replace(remux_mp4, master_mp4)

        # Also update the individual beat wav file on disk for future re-renders
        if course_audio_dir and course_audio_dir.is_dir():
            beat_dst = course_audio_dir / f"s{int(slide_page):02d}_b{int(beat_index):02d}.wav"
            _write_wav_i16(beat_dst, new_arr, TARGET_SR)

        return {
            "spliced": True,
            "splice_window_s": [round(t_start, 3), round(t_end, 3)],
            "original_slot_dur_s": round(win_dur, 3),
            "new_audio_dur_s": round(new_dur, 3),
        }
    finally:
        import shutil
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if remux_mp4.exists():
            remux_mp4.unlink(missing_ok=True)
