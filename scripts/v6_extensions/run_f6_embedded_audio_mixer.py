from __future__ import annotations
import json, math, os, subprocess, sys, time
from pathlib import Path
import cv2, numpy as np, soundfile as sf

V6 = Path("/root/fh2/smartcourse/v2-runtime/v6_extensions")
os.environ["TMPDIR"] = str(V6 / "tmp")
os.environ["TEMP"] = str(V6 / "tmp")
os.environ["TMP"] = str(V6 / "tmp")
os.environ["XDG_CACHE_HOME"] = str(V6 / "cache")
sys.path.insert(0, "/root/fh2/smartcourse/reports/mooc-20261125/source/backend/smartcourse")

from app.embedded_media_mixer import mix_embedded_video_and_lecturer

B = Path("/root/fh2/smartcourse/v2-runtime/m4-avatar")
P = B / "studio_v3/hd_proto"
OUT = V6 / "outputs/f6_embedded_mixer"
OUT.mkdir(parents=True, exist_ok=True)
FF = "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"

t0 = time.time()
# 1. Create a realistic 10s embedded physics-experiment audio track (servo actuation pulse +
#    hydraulic launch thump + telemetry harmonic ping synchronized to each robot jump!)
sr = 24000
dur = 10.0
n = int(dur * sr)
t = np.arange(n, dtype=np.float32) / sr
# Continuous subtle lab ambient motor hum + crisp mechanical jump sounds every 2.0s
lab_sig = 0.06 * np.sin(2 * math.pi * 110.0 * t) + 0.03 * np.sin(2 * math.pi * 220.0 * t)
for j_t in [0.6, 2.6, 4.6, 6.6, 8.6]:
    # Rising servo whirr (0.35s) + impact thump + confirmation telemetry chime (880 Hz -> 1320 Hz)
    mask_s = (t >= j_t) & (t < j_t + 0.45)
    ts = t[mask_s] - j_t
    freq = 280.0 + 420.0 * (ts / 0.45)
    env = np.sin(math.pi * ts / 0.45)
    lab_sig[mask_s] += 0.24 * env * np.sin(2 * math.pi * freq * ts)

    mask_c = (t >= j_t + 0.55) & (t < j_t + 1.05)
    tc = t[mask_c] - (j_t + 0.55)
    env_c = np.exp(-5.5 * tc)
    lab_sig[mask_c] += 0.28 * env_c * (0.65 * np.sin(2 * math.pi * 880.0 * tc) + 0.35 * np.sin(2 * math.pi * 1320.0 * tc))

lab_sig = np.clip(lab_sig, -0.9, 0.9).astype(np.float32)
emb_audio_wav = OUT / "embedded_robot_lab_sound_10s.wav"
sf.write(str(emb_audio_wav), lab_sig, sr, subtype="PCM_16")

# Extract 10s lecturer voice (48.2s - 58.2s from flagship broadcast female master: has clear speech + pause around 56.4-57.4s!)
lec_wav = OUT / "lecturer_10s.wav"
subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-ss", "48.2", "-t", "10.0",
                "-i", str(P / "v5_audio/anchor_female_ai_74s_master.wav"),
                "-ac", "1", "-ar", str(sr), str(lec_wav)], check=True)

# Take existing stage video slice (48.2 - 58.2s) as clean visual base
base_vid = OUT / "stage_base_10s.mp4"
subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-ss", "48.2", "-t", "10.0",
                "-i", str(P / "v5_deliverables/hd_ai_sweet_broadcast_74s_stage.mp4"),
                "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-an", str(base_vid)], check=True)

# 2. Run ALL 3 mixing policies and mux into 3 playable 10s MP4 deliverables
results = {}
for mode, solo_win in [
    ("mute_embedded", None),
    ("duck_under_lecturer", None),
    ("alternate_solo", (0.5, 4.3)),
]:
    out_wav = OUT / f"f6_mix_{mode}.wav"
    res = mix_embedded_video_and_lecturer(
        embedded_media=emb_audio_wav,
        lecturer_wav=lec_wav,
        out_wav=out_wav,
        mode=mode,
        duration_sec=dur,
        duck_db=-15.0,
        idle_db=-3.0,
        solo_window=solo_win,
        sr=sr,
        work_dir=OUT / "work",
        ffmpeg_bin=FF,
    )
    out_mp4 = OUT / f"f6_stage_{mode}_10s.mp4"
    subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-i", str(base_vid), "-i", str(out_wav),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-shortest", str(out_mp4)], check=True)
    res["out_mp4"] = str(out_mp4)
    results[mode] = res
    print(f"F6 mode={mode}: min_emb={res['min_emb_gain_db']}dB max_emb={res['max_emb_gain_db']}dB", flush=True)

(OUT / "f6_mix_summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

# 3. Draw a crisp 3-panel gain envelope & waveform verification image (for visual + aural audit!)
W, H = 1260, 620
canvas = np.full((H, W, 3), 255, dtype=np.uint8)
modes_meta = [
    ("mute_embedded", "Mode 1: Mute Embedded Video (Lecturer Only, -16 LUFS)", (100, 116, 139)),
    ("duck_under_lecturer", "Mode 2: Auto-Ducking (-15 dB under speech, -3 dB in pauses)", (199, 132, 2)),
    ("alternate_solo", "Mode 3: Alternate Solo (0.5-4.3s Video Solo -> Lecturer Commentary)", (110, 118, 15)),
]
for idx, (mkey, label, col_bgr) in enumerate(modes_meta):
    y0 = 24 + idx * 196
    y1 = y0 + 168
    cv2.rectangle(canvas, (30, y0), (W - 30, y1), (241, 245, 249), -1)
    cv2.rectangle(canvas, (30, y0), (W - 30, y1), (203, 213, 225), 1)
    cv2.putText(canvas, label, (46, y0 + 26), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (15, 23, 42), 2, cv2.LINE_AA)
    eg = results[mkey]["emb_gain_20hz"]
    lg = results[mkey]["lec_gain_20hz"]
    # Plot mixed waveform in background
    mw, _ = sf.read(results[mkey]["out_wav"], dtype="float32")
    n_px = W - 100
    mid_y = (y0 + 40 + y1 - 16) // 2
    amp_h = 48
    step_s = max(1, len(mw) // n_px)
    for px in range(n_px):
        seg = mw[px * step_s : (px + 1) * step_s]
        if len(seg):
            pk = float(np.max(np.abs(seg)))
            dy = int(round(pk * amp_h))
            cv2.line(canvas, (50 + px, mid_y - dy), (50 + px, mid_y + dy), (190, 210, 235), 1)
    # Plot embedded gain curve (0..1 mapped to y1-14 .. y0+42)
    pts_e = []
    pts_l = []
    for k, (ev, lv) in enumerate(zip(eg, lg)):
        x = int(round(50 + (k / max(1, len(eg) - 1)) * (n_px - 1)))
        ye = int(round((y1 - 16) - ev * (y1 - y0 - 62)))
        yl = int(round((y1 - 16) - lv * (y1 - y0 - 62)))
        pts_e.append((x, ye)); pts_l.append((x, yl))
    cv2.polylines(canvas, [np.array(pts_l, np.int32)], False, (9, 108, 217), 2, cv2.LINE_AA)
    cv2.polylines(canvas, [np.array(pts_e, np.int32)], False, col_bgr, 3, cv2.LINE_AA)
    cv2.putText(canvas, "Orange: Lecturer Gain | Blue/Teal: Embedded Video Gain", (W - 470, y0 + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (71, 85, 105), 1, cv2.LINE_AA)

cv2.imwrite(str(V6 / "previews/f6_mixer_envelopes_audit.jpg"), canvas, [cv2.IMWRITE_JPEG_QUALITY, 92])
print("ALL F6 DONE total_sec=", round(time.time() - t0, 1), flush=True)
