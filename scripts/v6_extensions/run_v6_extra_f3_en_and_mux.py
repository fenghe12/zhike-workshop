#!/usr/bin/env python3
"""Remote Batch 2:
  - F3 Case 3: English (en-US) editable PPTX + same-speaker CosyVoice 3 audio + 1080p 30fps dynamic courseware
  - Mux synced 1080p courseware + same-speaker audio + crisp PIL-rendered subtitles for FR, JA, EN
  - Extract 4-language (ZH/EN/FR/JA) single-sentence same-speaker voice comparison WAVs
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["OMP_NUM_THREADS"] = "16"

V6 = Path("/root/fh2/smartcourse/v2-runtime/v6_extensions")
B = Path("/root/fh2/smartcourse/v2-runtime/m4-avatar")
R_M3 = Path("/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture")
OUT = V6 / "outputs/f3_multilingual"
PREV = V6 / "previews"
APP_ROOT = Path("/root/fh2/smartcourse/reports/mooc-20261125/source/backend/smartcourse")
OUT.mkdir(parents=True, exist_ok=True)
PREV.mkdir(parents=True, exist_ok=True)

os.environ.update({
    "SMARTCOURSE_M3_RUNTIME": str(R_M3),
    "TMPDIR": str(R_M3 / "tmp"),
    "TEMP": str(R_M3 / "tmp"),
    "TMP": str(R_M3 / "tmp"),
    "PLAYWRIGHT_BROWSERS_PATH": str(R_M3 / "browsers"),
    "npm_config_cache": str(R_M3 / "cache/npm"),
    "XDG_CACHE_HOME": str(R_M3 / "cache/xdg"),
    "SMARTCOURSE_FFMPEG": str(R_M3 / "bin/ffmpeg-7.0.2"),
    "SMARTCOURSE_FFPROBE": str(R_M3 / "bin/ffprobe"),
    "SMARTCOURSE_NODE": str(R_M3 / "bin/node"),
    "NODE_PATH": str(R_M3 / "node/node_modules"),
    "SMARTCOURSE_CHROMIUM": str(R_M3 / "browsers/chromium_headless_shell-1200/chrome-headless-shell-linux64/chrome-headless-shell"),
    "FONTCONFIG_FILE": str(B / "work/fonts.conf"),
    "MODELSCOPE_OFFLINE": "1",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "MODELSCOPE_CACHE": str(B / "cache/modelscope"),
    "PATH": f"{R_M3 / 'bin'}:" + os.environ.get("PATH", ""),
    "LD_LIBRARY_PATH": f"{R_M3}/lib:{R_M3}/browser-libs/usr/lib/x86_64-linux-gnu",
})

for p in [
    str(APP_ROOT),
    str(B / "envs/speech"),
    "/root/fh2/smartcourse/repos/CosyVoice-local",
    "/root/fh2/smartcourse/repos/CosyVoice-local/third_party/Matcha-TTS",
]:
    if p not in sys.path:
        sys.path.insert(0, p)

sys.modules["wetext"] = None  # type: ignore

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import soundfile as sf
import torch
from cosyvoice.cli.cosyvoice import AutoModel
from app.dynamic_slide_capture import capture_dynamic_slide
from app.multilingual_fullbody_sync import format_srt_time, localize_dynamic_html, translate_pptx_inplace

torch.set_num_threads(16)
FF = str(R_M3 / "bin/ffmpeg-7.0.2")
V4_CW = B / "studio_v3/v4_broad/courseware"
REF_F = B / "studio_v3/assets/voices/FireRedTTS_prompt_1.wav"
JP_BOLD = Path("/root/fh2/smartcourse/source/.local-tools/SmartCourseJP-Bold.ttf")
CJK_FONT = Path("/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/fonts/cjk.otf")

t0 = time.time()

# 1. Editable English PPTX
pptx_en = translate_pptx_inplace(V4_CW / "ai_flashy_v4_editable.pptx", OUT / "ai_flashy_v4_en.pptx", "en")
print("[F3-EN] PPTX:", pptx_en, flush=True)
assert len(pptx_en["residual_chinese_in_fr"]) == 0

# 2. Same-speaker English audio via CosyVoice 3 (offline)
EN_UTTS = [
    {"page": 0, "displayText": "Hello everyone. In this lesson, we explore how linear regression predicts continuous housing prices.",
     "ttsText": "Hello everyone. In this lesson, we explore how linear regression predicts continuous housing prices."},
    {"page": 0, "displayText": "On the left chart, as floor area increases, the predicted price rises smoothly along the fitted line.",
     "ttsText": "On the left chart, as floor area increases, the predicted price rises smoothly along the fitted line."},
    {"page": 1, "displayText": "Next, observe gradient descent driving this jumping robot. Submit your live questions on PyAsk.",
     "ttsText": "Next, observe gradient descent driving this jumping robot. Submit your live questions on Pie Ask."},
    {"page": 1, "displayText": "As the loss approaches zero, step sizes shrink and the robot lands accurately on the green target pad.",
     "ttsText": "As the loss approaches zero, step sizes shrink and the robot lands accurately on the green target pad."},
]

cosy = AutoModel(model_dir="/root/fh2/smartcourse/models/cosyvoice3-mirror")
sr = cosy.sample_rate
wav_parts = [np.zeros(int(0.35 * sr), dtype=np.float32)]
cur_t = 0.35
srt_lines = []
meta_utts = []
page_durs = {0: 0.0, 1: 0.0}
prev_p = 0

for idx, u in enumerate(EN_UTTS):
    if u["page"] != prev_p:
        page_durs[0] = cur_t
        gap = np.zeros(int(0.45 * sr), dtype=np.float32)
        wav_parts.append(gap)
        cur_t += len(gap) / sr
        prev_p = u["page"]
    torch.manual_seed(7100 + idx)
    prompt = "You are a helpful assistant.<|endofprompt|>" + u["ttsText"]
    segs = [o["tts_speech"].detach().cpu().numpy().reshape(-1)
            for o in cosy.inference_cross_lingual(prompt, str(REF_F), stream=False, speed=0.98, text_frontend=False)]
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
    srt_lines.append(f"{idx+1}\n{format_srt_time(st)} --> {format_srt_time(en)}\n{u['displayText']}\n")
    meta_utts.append({"index": idx, "page": u["page"], "startSec": round(st, 3), "endSec": round(en, 3), "displayText": u["displayText"]})
    gap = np.zeros(int(0.35 * sr), dtype=np.float32)
    wav_parts.append(gap)
    cur_t += len(gap) / sr

total_dur = round(math.ceil(cur_t * 2.0) / 2.0, 1)
pad_end = max(0, int(round(total_dur * sr)) - sum(len(x) for x in wav_parts))
if pad_end > 0:
    wav_parts.append(np.zeros(pad_end, dtype=np.float32))
page_durs[1] = round(total_dur - page_durs[0], 3)

en_raw = OUT / "f3_en_raw_24k.wav"
en_24k = OUT / "f3_en_master_24k.wav"
en_16k = OUT / "f3_en_master_16k.wav"
sf.write(str(en_raw), np.concatenate(wav_parts).astype(np.float32), sr, subtype="PCM_16")
subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-i", str(en_raw),
                "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(en_24k)], check=True)
subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-i", str(en_24k),
                "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(en_16k)], check=True)
en_srt = OUT / "f3_en_master.srt"
en_srt.write_text("\n".join(srt_lines), encoding="utf-8")
print(f"[F3-EN] Audio ready: {total_dur}s (p0={page_durs[0]:.2f}s, p1={page_durs[1]:.2f}s)", flush=True)

# 3. Capture exact-duration 1080p 30fps English dynamic courseware
p1_html = OUT / "cw_en_page1.html"
p3_html = OUT / "cw_en_page3.html"
r1 = localize_dynamic_html(V4_CW / "ai_page1_flashy.html", p1_html, "en")
r3 = localize_dynamic_html(V4_CW / "ai_page3_flashy.html", p3_html, "en")
print(f"[F3-EN] HTML p1={r1['replacements']} cjk={r1['cjk_residue']} | p3={r3['replacements']} cjk={r3['cjk_residue']}", flush=True)
assert not r1["cjk_residue"] and not r3["cjk_residue"]

p1_mp4 = OUT / "cw_en_p1.mp4"
p3_mp4 = OUT / "cw_en_p3.mp4"
capture_dynamic_slide(p1_html.as_uri(), round(page_durs[0], 2), [], p1_mp4, OUT / "cw_en_p1_tel.json")
capture_dynamic_slide(p3_html.as_uri(), round(page_durs[1], 2), [], p3_mp4, OUT / "cw_en_p3_tel.json")
concat_en = OUT / "cw_en_concat.txt"
concat_en.write_text(f"file '{p1_mp4}'\nfile '{p3_mp4}'\n", encoding="utf-8")
cw_en_full = OUT / "f3_courseware_en_1080p.mp4"
subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_en),
                "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-r", "30", "-pix_fmt", "yuv420p", "-an", str(cw_en_full)], check=True)
print("[F3-EN] 1080p 30fps courseware ready:", cw_en_full, flush=True)

# 4. Burn crisp PIL-rendered synchronized subtitles + mux same-speaker audio for FR, JA, EN
def parse_srt_blocks(srt_p: Path) -> list[tuple[float, float, str]]:
    blocks = []
    txt = srt_p.read_text(encoding="utf-8").strip()
    for blk in re.split(r"\n\s*\n", txt):
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if len(lines) < 3:
            continue
        m = re.match(r"(\d+):(\d+):(\d+),(\d+)\s*-->\s*(\d+):(\d+):(\d+),(\d+)", lines[1])
        if not m:
            continue
        h1, m1, s1, ms1, h2, m2, s2, ms2 = [int(x) for x in m.groups()]
        t1 = h1*3600 + m1*60 + s1 + ms1/1000.0
        t2 = h2*3600 + m2*60 + s2 + ms2/1000.0
        blocks.append((t1, t2, " ".join(lines[2:])))
    return blocks

def burn_sub_and_mux(cw_mp4: Path, audio_wav: Path, srt_p: Path, out_mp4: Path, lang_tag: str, font_path: Path) -> None:
    blocks = parse_srt_blocks(srt_p)
    font = ImageFont.truetype(str(font_path), 30 if lang_tag != "ja" else 31)
    tag_font = ImageFont.truetype(str(font_path), 20)
    cap = cv2.VideoCapture(str(cw_mp4))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W, H = 1920, 1080
    enc = subprocess.Popen([
        FF, "-nostdin", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", "30", "-i", "-",
        "-i", str(audio_wav), "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-crf", "17", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_mp4),
    ], stdin=subprocess.PIPE)
    badge_map = {
        "fr": "FR-FR · Même voix de l'enseignante · PPTX + Animation + Sous-titres",
        "ja": "JA-JP · 同一女性講師の声質保持 · PPTX・動的教材・字幕同期",
        "en": "EN-US · Same Female Lecturer Voice · Synced PPTX + Dynamic Slides + SRT",
    }
    f_idx = 0
    cache_sub_text = None
    cache_overlay = None
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        t_cur = f_idx / fps
        sub_txt = ""
        for t1, t2, txt in blocks:
            if t1 <= t_cur <= t2:
                sub_txt = txt
                break
        if sub_txt != cache_sub_text:
            cache_sub_text = sub_txt
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov)
            # Subtle bottom-right language pill above subtitle bar
            bt = badge_map[lang_tag]
            bb = dr.textbbox((0, 0), bt, font=tag_font)
            bw = bb[2] - bb[0] + 28
            dr.rounded_rectangle([W - bw - 34, 14, W - 34, 48], radius=16, fill=(15, 23, 42, 215))
            dr.text((W - bw - 20, 19), bt, font=tag_font, fill=(226, 232, 240, 255))
            if sub_txt:
                # Semi-transparent floating academic subtitle bar at bottom
                sb = dr.textbbox((0, 0), sub_txt, font=font)
                tw = sb[2] - sb[0]
                th = sb[3] - sb[1]
                # Auto-wrap if > 1700px
                lines_to_draw = [sub_txt]
                if tw > 1680:
                    mid = len(sub_txt) // 2
                    sp = sub_txt.rfind(" ", 0, mid + 12)
                    if sp > 15:
                        lines_to_draw = [sub_txt[:sp], sub_txt[sp+1:]]
                    else:
                        lines_to_draw = [sub_txt[:mid], sub_txt[mid:]]
                bar_h = 26 + len(lines_to_draw) * 40
                y_top = H - bar_h - 16
                dr.rounded_rectangle([64, y_top, W - 64, H - 16], radius=12, fill=(15, 23, 42, 224))
                for li, ltxt in enumerate(lines_to_draw):
                    lb = dr.textbbox((0, 0), ltxt, font=font)
                    lw = lb[2] - lb[0]
                    dr.text(((W - lw) // 2, y_top + 12 + li * 38), ltxt, font=font, fill=(248, 250, 252, 255))
            ov_np = np.array(ov)
            cache_overlay = (ov_np[:, :, :3][:, :, ::-1].astype(np.float32), (ov_np[:, :, 3:4].astype(np.float32) / 255.0))
        rgb_ov, a_ov = cache_overlay
        comp = (fr.astype(np.float32) * (1.0 - a_ov) + rgb_ov * a_ov).clip(0, 255).astype(np.uint8)
        enc.stdin.write(comp.tobytes())
        f_idx += 1
    cap.release()
    enc.stdin.close()
    assert enc.wait() == 0, f"ffmpeg failed for {out_mp4}"
    print(f"[F3-MUX] {lang_tag} -> {out_mp4} ({f_idx} frames)", flush=True)

fr_synced = OUT / "f3_case1_fr_synced_courseware_25s.mp4"
ja_synced = OUT / "f3_case2_ja_synced_courseware_33s.mp4"
en_synced = OUT / "f3_case3_en_synced_courseware.mp4"

burn_sub_and_mux(OUT / "f3_courseware_fr_1080p.mp4", OUT / "f3_fr_master_24k.wav", OUT / "f3_fr_master.srt", fr_synced, "fr", CJK_FONT)
burn_sub_and_mux(OUT / "f3_courseware_ja_1080p.mp4", OUT / "f3_ja_master_24k.wav", OUT / "f3_ja_master.srt", ja_synced, "ja", JP_BOLD)
burn_sub_and_mux(cw_en_full, en_24k, en_srt, en_synced, "en", CJK_FONT)

# 5. Extract 4 matched single-sentence opening clips (ZH / EN / FR / JA, same female voice)
subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-ss", "0.0", "-t", "6.2",
                "-i", str(B / "studio_v3/hd_proto/v5_audio/anchor_female_ai_74s_master.wav"),
                "-ac", "1", "-ar", "24000", str(OUT / "f3_compare_s1_zh.wav")], check=True)
for lang, src_w, t_end in [
    ("en", en_24k, meta_utts[0]["endSec"] + 0.25),
    ("fr", OUT / "f3_fr_master_24k.wav", 6.8),
    ("ja", OUT / "f3_ja_master_24k.wav", 8.2),
]:
    subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-ss", "0.0", "-t", f"{t_end:.2f}",
                    "-i", str(src_w), "-ac", "1", "-ar", "24000", str(OUT / f"f3_compare_s1_{lang}.wav")], check=True)

# 6. Visual 6-frame audit strip across FR / JA / EN (Page 1 & Page 3 with burned subtitles)
tiles = []
for mp4_p, tag, t1, t2 in [
    (fr_synced, "FR", 4.5, 17.5),
    (ja_synced, "JA", 4.5, 22.0),
    (en_synced, "EN", 4.0, page_durs[0] + 4.0),
]:
    cap = cv2.VideoCapture(str(mp4_p))
    for ts in (t1, t2):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(ts * 30))
        ok, fr = cap.read()
        fr = cv2.resize(fr, (640, 360))
        cv2.rectangle(fr, (0, 0), (165, 26), (15, 23, 42), -1)
        cv2.putText(fr, f"{tag} t={ts:.1f}s", (8, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(fr)
    cap.release()
cv2.imwrite(str(PREV / "f3_en_fr_ja_6f_audit.jpg"), np.vstack([np.hstack(tiles[:3]), np.hstack(tiles[3:])]), [int(cv2.IMWRITE_JPEG_QUALITY), 90])

# Update manifest
mf_p = OUT / "f3_part1_manifest.json"
mf = json.loads(mf_p.read_text(encoding="utf-8")) if mf_p.is_file() else {}
mf["en"] = {
    "lang": "en",
    "totalDurationSec": total_dur,
    "page0DurationSec": round(page_durs[0], 3),
    "page1DurationSec": round(page_durs[1], 3),
    "master24k": str(en_24k),
    "srt": str(en_srt),
    "pptx": pptx_en,
    "courseware1080p": str(cw_en_full),
    "syncedCoursewareMp4": str(en_synced),
    "utterances": meta_utts,
}
mf["fr"]["syncedCoursewareMp4"] = str(fr_synced)
mf["ja"]["syncedCoursewareMp4"] = str(ja_synced)
mf_p.write_text(json.dumps(mf, ensure_ascii=False, indent=2), encoding="utf-8")

print(f"BATCH2_F3_EN_FR_JA_ALL_DONE elapsed={time.time()-t0:.1f}s", flush=True)
