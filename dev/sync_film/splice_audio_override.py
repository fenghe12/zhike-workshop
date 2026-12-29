#!/usr/bin/env python3
"""Losslessly splice pronunciation-fixed CosyVoice3 beat WAVs into a course's master audio & remux MP4.

Strictly isolated inside `dev/sync_film/`: NEVER modifies any file in `smartcourse_film_proto/`.
"""
from __future__ import annotations

import json
import os
import subprocess
import wave
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
PROTO = REPO / "smartcourse_film_proto/runs"
DEV = REPO / "dev/sync_film"


def _load_wav_f32(path: Path) -> tuple[np.ndarray, int, int]:
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if sw != 2:
        raise RuntimeError(f"Unsupported sample width {sw} in {path}")
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        arr = arr.reshape(-1, ch)
    else:
        arr = arr[:, None]
    return arr, sr, ch


def _save_wav_f32(path: Path, arr: np.ndarray, sr: int) -> None:
    pcm = np.clip(arr * 32768.0, -32768.0, 32767.0).astype(np.int16)
    ch = pcm.shape[1] if pcm.ndim == 2 else 1
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(ch)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def splice_beat_and_remux(
    slug: str,
    page: int,
    beat_idx: int,
    override_wav: Path,
    final_mp4_name: str,
) -> Path:
    tmp_dir = DEV / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TMPDIR"] = str(tmp_dir)
    env["TEMP"] = str(tmp_dir)
    env["TMP"] = str(tmp_dir)

    src_vidu = PROTO / slug / "out_vidu"
    tl = json.loads((src_vidu / "render_timeline.json").read_text(encoding="utf-8"))
    sb = json.loads((PROTO / slug / "storyboard.json").read_text(encoding="utf-8"))
    intro_s = float(tl.get("intro_dur_s", 3.2))
    master_src = src_vidu / "master_audio_with_bumpers.wav"
    if not master_src.is_file():
        master_src = src_vidu / "master_audio.wav"

    tm = [t for s, t in zip(sb["slides"], tl["slides"]) if int(s["page"]) == page][0]
    bs, be = [float(x) for x in tm["beat_times"][beat_idx]]
    g_start = intro_s + float(tm["start_s"]) + bs
    g_end = intro_s + float(tm["start_s"]) + be
    slot_dur = g_end - g_start

    master_arr, m_sr, m_ch = _load_wav_f32(master_src)
    # Probe override duration
    probe = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(override_wav)],
            env=env,
        ).decode("utf-8")
    )
    ov_dur = float(probe["format"]["duration"])

    # Convert override wav cleanly to master sr/channels, gently speed-fitting ONLY if ov_dur > slot_dur - 0.04
    fitted_wav = tmp_dir / f"{slug}_p{page:02d}_b{beat_idx:02d}_fitted.wav"
    af_parts = ["silenceremove=start_periods=1:start_silence=0.05:start_threshold=-45dB:stop_periods=-1:stop_silence=0.08:stop_threshold=-45dB"]
    # First measure trimmed duration
    trim_wav = tmp_dir / f"{slug}_p{page:02d}_b{beat_idx:02d}_trim.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(override_wav), "-af", af_parts[0], "-ar", str(m_sr), "-ac", str(m_ch), str(trim_wav)],
        env=env,
        check=True,
    )
    trim_arr, _, _ = _load_wav_f32(trim_wav)
    trim_dur = len(trim_arr) / float(m_sr)
    if trim_dur > slot_dur - 0.04:
        ratio = min(1.22, trim_dur / max(0.2, slot_dur - 0.06))
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(trim_wav), "-af", f"atempo={ratio:.4f}", "-ar", str(m_sr), "-ac", str(m_ch), str(fitted_wav)],
            env=env,
            check=True,
        )
        ov_arr, _, _ = _load_wav_f32(fitted_wav)
    else:
        ov_arr = trim_arr

    i0 = max(0, int(round(g_start * m_sr)))
    i1 = min(len(master_arr), int(round(g_end * m_sr)))
    slot_n = i1 - i0

    # Match RMS loudness cleanly to original beat segment
    orig_seg = master_arr[i0:i1]
    orig_rms = float(np.sqrt(np.mean(orig_seg * orig_seg) + 1e-10))
    new_rms = float(np.sqrt(np.mean(ov_arr * ov_arr) + 1e-10))
    if new_rms > 1e-4 and orig_rms > 1e-4:
        gain = min(1.35, max(0.75, orig_rms / new_rms))
        ov_arr = np.clip(ov_arr * gain, -0.98, 0.98)

    # Place into exact slot_n buffer (centered slightly near start, padded with silence, 20ms smooth fade-in/out)
    buf = np.zeros((slot_n, m_ch), dtype=np.float32)
    n_copy = min(slot_n, len(ov_arr))
    buf[:n_copy] = ov_arr[:n_copy]
    fade_n = min(int(0.020 * m_sr), n_copy // 4)
    if fade_n > 2:
        ramp = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)[:, None]
        buf[:fade_n] *= ramp
        buf[n_copy - fade_n : n_copy] *= ramp[::-1]

    fixed_arr = master_arr.copy()
    fixed_arr[i0:i1] = buf
    out_wav = DEV / "runs" / slug / "master_audio_fixed.wav"
    _save_wav_f32(out_wav, fixed_arr, m_sr)

    # Atomic lossless video-stream copy + AAC audio remux
    run_mp4 = DEV / "runs" / slug / f"{sb['course_slug']}_synced_vidu_1080p24.mp4"
    tmp_mp4 = DEV / "runs" / slug / f".{sb['course_slug']}_remux.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(run_mp4),
            "-i", str(out_wav),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            str(tmp_mp4),
        ],
        env=env,
        check=True,
    )
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(tmp_mp4), "-f", "null", "-"], env=env, check=True)
    os.replace(tmp_mp4, run_mp4)

    final_dst = DEV / "videos_synced" / final_mp4_name
    tmp_link = DEV / "videos_synced" / f".{final_mp4_name}.linktmp"
    if tmp_link.exists():
        tmp_link.unlink()
    os.link(run_mp4, tmp_link)
    os.replace(tmp_link, final_dst)
    print(f"REMUX_OK: {slug} p{page:02d} b{beat_idx:02d} (slot={slot_dur:.2f}s, new={n_copy/m_sr:.2f}s) -> {final_dst.name}")
    return final_dst


if __name__ == "__main__":
    import sys
    slug, p_s, b_s, wav_s, out_n = sys.argv[1:6]
    splice_beat_and_remux(slug, int(p_s), int(b_s), Path(wav_s), out_n)
