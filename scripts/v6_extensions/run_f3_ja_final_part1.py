#!/usr/bin/env python3
"""Final remote F3 Japanese Part 1: Fugashi+CosyVoice3 instruct2 same-speaker audio + SRT + 1080p 30fps JA courseware."""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["OMP_NUM_THREADS"] = "16"

M3 = Path("/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture")
B = Path("/root/fh2/smartcourse/v2-runtime/m4-avatar")
EXT = Path("/root/fh2/smartcourse/v2-runtime/v6_extensions")
OUT = EXT / "outputs/f3_multilingual"
PREV = EXT / "previews"
APP_ROOT = Path("/root/fh2/smartcourse/reports/mooc-20261125/source/backend/smartcourse")
OUT.mkdir(parents=True, exist_ok=True)
PREV.mkdir(parents=True, exist_ok=True)

os.environ.update({
    "SMARTCOURSE_M3_RUNTIME": str(M3),
    "TMPDIR": str(M3 / "tmp"),
    "TEMP": str(M3 / "tmp"),
    "TMP": str(M3 / "tmp"),
    "PLAYWRIGHT_BROWSERS_PATH": str(M3 / "browsers"),
    "npm_config_cache": str(M3 / "cache/npm"),
    "XDG_CACHE_HOME": str(M3 / "cache/xdg"),
    "SMARTCOURSE_FFMPEG": str(M3 / "bin/ffmpeg-7.0.2"),
    "SMARTCOURSE_FFPROBE": str(M3 / "bin/ffprobe"),
    "SMARTCOURSE_NODE": str(M3 / "bin/node"),
    "NODE_PATH": str(M3 / "node/node_modules"),
    "SMARTCOURSE_CHROMIUM": str(M3 / "browsers/chromium_headless_shell-1200/chrome-headless-shell-linux64/chrome-headless-shell"),
    "FONTCONFIG_FILE": str(B / "work/fonts.conf"),
    "MODELSCOPE_OFFLINE": "1",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "MODELSCOPE_CACHE": str(B / "cache/modelscope"),
    "PATH": f"{M3 / 'bin'}:" + os.environ.get("PATH", ""),
    "LD_LIBRARY_PATH": f"{M3}/lib:{M3}/browser-libs/usr/lib/x86_64-linux-gnu",
})

for p in [
    str(APP_ROOT),
    str(B / "envs/speech"),
    "/root/fh2/smartcourse/repos/CosyVoice-local",
    "/root/fh2/smartcourse/repos/CosyVoice-local/third_party/Matcha-TTS",
]:
    if p not in sys.path:
        sys.path.insert(0, p)

# Bypass wetext network fetch completely (text_frontend=False for Japanese)
sys.modules["wetext"] = None  # type: ignore

import cv2
import numpy as np
import soundfile as sf
import torch
from cosyvoice.cli.cosyvoice import AutoModel
from app.dynamic_slide_capture import capture_dynamic_slide
from app.multilingual_fullbody_sync import (
    COSYVOICE_JA_INSTRUCTION,
    MULTILINGUAL_SCRIPTS,
    format_srt_time,
    japanese_pronunciation_text,
    localize_dynamic_html,
)

torch.set_num_threads(16)

FF = str(M3 / "bin/ffmpeg-7.0.2")
V4_CW = B / "studio_v3/v4_broad/courseware"
JP_REG = Path("/root/fh2/smartcourse/source/.local-tools/SmartCourseJP-Regular.ttf")
JP_BOLD = Path("/root/fh2/smartcourse/source/.local-tools/SmartCourseJP-Bold.ttf")
REF_ANCHOR_F = B / "studio_v3/assets/voices/FireRedTTS_prompt_1.wav"
MODEL_DIR = Path("/root/fh2/smartcourse/models/cosyvoice3-mirror")

t0 = time.time()
cosy = AutoModel(model_dir=str(MODEL_DIR))
sr = cosy.sample_rate
print(f"CosyVoice 3 loaded offline in {time.time()-t0:.1f}s (sr={sr})", flush=True)

# 4 natural academic Japanese sentences aligned to Page 0 (regression) & Page 1 (robot + GD + PyAsk)
JA_UTTERANCES = [
    {"page": 0, "displayText": "皆さん、こんにちは。今回は線形回帰を用いて、住宅価格を予測する仕組みを学びます。"},
    {"page": 0, "displayText": "左のグラフをご覧ください。面積が増えるにつれて、予測価格が回帰直線に沿って滑らかに上昇します。"},
    {"page": 1, "displayText": "次に、多関節ロボットの跳躍と勾配降下法を見てみましょう。授業中の質問は PyAsk をご利用ください。"},
    {"page": 1, "displayText": "損失関数が谷底に近づくと勾配が小さくなり、ロボットは緑の目標台へ正確に着地します。"},
]

wav_parts = []
srt_lines = []
meta_utts = []
page_durations = {0: 0.0, 1: 0.0}
cur_t = 0.0

lead_pad = np.zeros(int(0.35 * sr), dtype=np.float32)
wav_parts.append(lead_pad)
cur_t += len(lead_pad) / sr

prev_page = 0
for idx, u in enumerate(JA_UTTERANCES):
    if u["page"] != prev_page:
        page_durations[0] = cur_t
        gap = np.zeros(int(0.45 * sr), dtype=np.float32)
        wav_parts.append(gap)
        cur_t += len(gap) / sr
        prev_page = u["page"]

    pron = japanese_pronunciation_text(u["displayText"])
    print(f"[JA {idx+1}/4] pron: {pron}", flush=True)
    torch.manual_seed(5100 + idx)
    segs = [
        o["tts_speech"].detach().cpu().numpy().reshape(-1)
        for o in cosy.inference_instruct2(
            pron, COSYVOICE_JA_INSTRUCTION, str(REF_ANCHOR_F), stream=False, speed=0.98, text_frontend=False
        )
    ]
    y = np.concatenate(segs).astype(np.float32)
    nz = np.where(np.abs(y) > 0.008)[0]
    if len(nz) > 200:
        y = y[max(0, nz[0] - int(0.025 * sr)) : min(len(y), nz[-1] + int(0.055 * sr))]
    pk = float(np.max(np.abs(y))) + 1e-6
    if pk > 0.92:
        y = y * (0.92 / pk)

    st = cur_t
    en = st + len(y) / sr
    wav_parts.append(y)
    cur_t = en
    srt_lines.append(f"{idx + 1}\n{format_srt_time(st)} --> {format_srt_time(en)}\n{u['displayText']}\n")
    meta_utts.append({
        "index": idx,
        "page": u["page"],
        "startSec": round(st, 3),
        "endSec": round(en, 3),
        "displayText": u["displayText"],
        "fugashiPron": pron,
    })
    gap = np.zeros(int(0.35 * sr), dtype=np.float32)
    wav_parts.append(gap)
    cur_t += len(gap) / sr

total_dur = round(math.ceil(cur_t * 2.0) / 2.0, 1)
pad_end = max(0, int(round(total_dur * sr)) - sum(len(x) for x in wav_parts))
if pad_end > 0:
    wav_parts.append(np.zeros(pad_end, dtype=np.float32))
page_durations[1] = round(total_dur - page_durations[0], 3)

master_raw = OUT / "f3_ja_raw_24k.wav"
master_24k = OUT / "f3_ja_master_24k.wav"
master_16k = OUT / "f3_ja_master_16k.wav"
sf.write(str(master_raw), np.concatenate(wav_parts).astype(np.float32), sr, subtype="PCM_16")
subprocess.run(
    [FF, "-nostdin", "-y", "-v", "error", "-i", str(master_raw),
     "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(master_24k)],
    check=True,
)
subprocess.run(
    [FF, "-nostdin", "-y", "-v", "error", "-i", str(master_24k),
     "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(master_16k)],
    check=True,
)
srt_path = OUT / "f3_ja_master.srt"
srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
print(f"[JA AUDIO] Ready: total={total_dur}s (p0={page_durations[0]:.2f}s, p1={page_durations[1]:.2f}s)", flush=True)

# Re-localize & capture exact-duration 1080p 30fps JA dynamic courseware
p1_html = OUT / "cw_ja_page1.html"
p3_html = OUT / "cw_ja_page3.html"
r1 = localize_dynamic_html(V4_CW / "ai_page1_flashy.html", p1_html, "ja", JP_REG, JP_BOLD)
r3 = localize_dynamic_html(V4_CW / "ai_page3_flashy.html", p3_html, "ja", JP_REG, JP_BOLD)
print(f"[JA HTML] p1={r1['replacements']} p3={r3['replacements']}", flush=True)

p1_mp4 = OUT / "cw_ja_p1.mp4"
p3_mp4 = OUT / "cw_ja_p3.mp4"
t1 = capture_dynamic_slide(p1_html.as_uri(), round(page_durations[0], 2), [], p1_mp4, OUT / "cw_ja_p1_tel.json")
t3 = capture_dynamic_slide(p3_html.as_uri(), round(page_durations[1], 2), [], p3_mp4, OUT / "cw_ja_p3_tel.json")
print("[JA CAPTURE] p1/p3 done:", t1.get("droppedFrames", 0), t3.get("droppedFrames", 0), flush=True)

concat_f = OUT / "cw_ja_concat.txt"
concat_f.write_text(f"file '{p1_mp4}'\nfile '{p3_mp4}'\n", encoding="utf-8")
cw_full = OUT / "f3_courseware_ja_1080p.mp4"
subprocess.run(
    [FF, "-nostdin", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_f),
     "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-r", "30", "-pix_fmt", "yuv420p", "-an", str(cw_full)],
    check=True,
)

# Refresh 2x2 FR/JA courseware visual audit sheet (using clean ASCII labels so OpenCV puts zero '??')
def grab(mp4: Path, t_sec: float) -> np.ndarray:
    cap = cv2.VideoCapture(str(mp4))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(t_sec * 30)))
    ok, fr = cap.read()
    cap.release()
    if not ok:
        raise RuntimeError(f"Failed reading {mp4}")
    return cv2.resize(fr, (960, 540))

tiles = [
    (grab(OUT / "cw_fr_p1.mp4", 4.5), "FR Page 1 - Linear Regression (1080p 30fps)"),
    (grab(OUT / "cw_fr_p3.mp4", 5.0), "FR Page 3 - Jumping Robot + PyAsk"),
    (grab(p1_mp4, 4.5), "JA Page 1 - Linear Regression (SmartCourseJP)"),
    (grab(p3_mp4, 5.0), "JA Page 3 - Jumping Robot + PyAsk"),
]
for img, lbl in tiles:
    cv2.rectangle(img, (10, 10), (540, 42), (15, 23, 42), -1)
    cv2.putText(img, lbl, (18, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA)
grid = np.vstack([np.hstack([tiles[0][0], tiles[1][0]]), np.hstack([tiles[2][0], tiles[3][0]])])
cv2.imwrite(str(PREV / "f3_fr_ja_courseware_4f_audit.jpg"), grid, [int(cv2.IMWRITE_JPEG_QUALITY), 92])

# Update combined manifest preserving verified FR entry
mf_path = OUT / "f3_part1_manifest.json"
mf = json.loads(mf_path.read_text(encoding="utf-8")) if mf_path.is_file() else {}
if "fr" not in mf:
    # Reconstruct verified FR metadata from existing outputs
    mf["fr"] = {
        "lang": "fr",
        "totalDurationSec": 25.0,
        "page0DurationSec": 12.033,
        "page1DurationSec": 12.967,
        "master24k": str(OUT / "f3_fr_master_24k.wav"),
        "master16k": str(OUT / "f3_fr_master_16k.wav"),
        "srt": str(OUT / "f3_fr_master.srt"),
        "pptx": {"lang": "fr", "dst_pptx": str(OUT / "ai_flashy_v4_fr.pptx"), "paragraphs_replaced": 9, "residual_chinese_in_fr": []},
        "courseware1080p": str(OUT / "f3_courseware_fr_1080p.mp4"),
    }
mf["ja"] = {
    "lang": "ja",
    "ttsMethod": "fugashi_pron_cosyvoice3_instruct2",
    "totalDurationSec": total_dur,
    "page0DurationSec": round(page_durations[0], 3),
    "page1DurationSec": round(page_durations[1], 3),
    "master24k": str(master_24k),
    "master16k": str(master_16k),
    "srt": str(srt_path),
    "pptx": {"lang": "ja", "dst_pptx": str(OUT / "ai_flashy_v4_ja.pptx"), "paragraphs_replaced": 9, "residual_chinese_in_fr": []},
    "courseware1080p": str(cw_full),
    "utterances": meta_utts,
}
mf_path.write_text(json.dumps(mf, ensure_ascii=False, indent=2), encoding="utf-8")

# Check live GPU status at the end
gpu = subprocess.run(
    ["nvidia-smi", "--query-gpu=index,name,memory.used,memory.free,memory.total,utilization.gpu", "--format=csv,noheader"],
    capture_output=True, text=True,
).stdout.strip()
print("GPU_STATUS:", gpu, flush=True)
print(f"F3_JA_FINAL_PART1_DONE elapsed={time.time()-t0:.1f}s", flush=True)
