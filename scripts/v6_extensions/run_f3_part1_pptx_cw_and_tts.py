from __future__ import annotations
import json, math, os, subprocess, sys, time
from pathlib import Path
import numpy as np
import soundfile as sf

V6 = Path("/root/fh2/smartcourse/v2-runtime/v6_extensions")
B = Path("/root/fh2/smartcourse/v2-runtime/m4-avatar")
R_M3 = Path("/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture")

os.environ["SMARTCOURSE_M3_RUNTIME"] = str(R_M3)
os.environ["TMPDIR"] = str(R_M3 / "tmp")
os.environ["TEMP"] = str(R_M3 / "tmp")
os.environ["TMP"] = str(R_M3 / "tmp")
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(R_M3 / "browsers")
os.environ["npm_config_cache"] = str(R_M3 / "cache/npm")
os.environ["XDG_CACHE_HOME"] = str(R_M3 / "cache/xdg")
os.environ["SMARTCOURSE_FFMPEG"] = str(R_M3 / "bin/ffmpeg-7.0.2")
os.environ["SMARTCOURSE_FFPROBE"] = str(R_M3 / "bin/ffprobe")
os.environ["SMARTCOURSE_NODE"] = str(R_M3 / "bin/node")
os.environ["SMARTCOURSE_CHROMIUM"] = str(R_M3 / "browsers/chromium_headless_shell-1200/chrome-headless-shell-linux64/chrome-headless-shell")
os.environ["FONTCONFIG_FILE"] = str(B / "work/fonts.conf")
os.environ["NODE_PATH"] = str(R_M3 / "node/node_modules")
os.environ["HF_HOME"] = str(B / "cache/hf")
os.environ["MODELSCOPE_CACHE"] = "/root/fh2/smartcourse/cache/modelscope"
os.environ["MODELSCOPE_OFFLINE"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
# Auto-select GPU only when >= 6 GiB VRAM is free; otherwise run CosyVoice 3 cleanly on remote multi-core CPU
_free_mb = 0
try:
    _out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], text=True
    ).strip().splitlines()
    _free_mb = int(_out[0].strip()) if _out else 0
except Exception:
    _free_mb = 0
if _free_mb >= 6000:
    os.environ["CUDA_VISIBLE_DEVICES"] = "0"
    print(f"CosyVoice 3 device: CUDA (free={_free_mb} MiB)", flush=True)
else:
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    print(f"CosyVoice 3 device: CPU fallback (GPU free={_free_mb} MiB < 6000 MiB)", flush=True)
os.environ["PATH"] = f"{R_M3 / 'bin'}:" + os.environ.get("PATH", "")
os.environ["LD_LIBRARY_PATH"] = f"{R_M3 / 'lib'}:{R_M3 / 'browser-libs/usr/lib/x86_64-linux-gnu'}:" + os.environ.get("LD_LIBRARY_PATH", "")

sys.path.insert(0, str(B / "envs/speech"))
sys.path.insert(0, "/root/fh2/smartcourse/reports/mooc-20261125/source/backend/smartcourse")
sys.path.insert(0, "/root/fh2/smartcourse/repos/CosyVoice-local")
sys.path.insert(0, "/root/fh2/smartcourse/repos/CosyVoice-local/third_party/Matcha-TTS")

from app.multilingual_fullbody_sync import (
    MULTILINGUAL_SCRIPTS,
    translate_pptx_inplace,
    localize_dynamic_html,
    format_srt_time,
)
from app.dynamic_slide_capture import capture_dynamic_slide
from cosyvoice.cli.cosyvoice import AutoModel
import torch

V4_CW = B / "studio_v3/v4_broad/courseware"
OUT = V6 / "outputs/f3_multilingual"
OUT.mkdir(parents=True, exist_ok=True)
FF = str(R_M3 / "bin/ffmpeg-7.0.2")
JP_REG = Path("/root/fh2/smartcourse/source/.local-tools/SmartCourseJP-Regular.ttf")
JP_BOLD = Path("/root/fh2/smartcourse/source/.local-tools/SmartCourseJP-Bold.ttf")

REF_ANCHOR_F = B / "studio_v3/assets/voices/FireRedTTS_prompt_1.wav"
TXT_ANCHOR_F = "You are a helpful assistant.<|endofprompt|>这还是香凝儿第一次听丁兰唱曲，她觉得很奇妙。"

t0 = time.time()

# 1. Translate editable .pptx for French & Japanese
pptx_reports = {}
for lang in ("fr", "ja"):
    r = translate_pptx_inplace(V4_CW / "ai_flashy_v4_editable.pptx", OUT / f"ai_flashy_v4_{lang}.pptx", lang)
    pptx_reports[lang] = r
    print(f"PPTX [{lang}]:", r, flush=True)
    if lang == "fr":
        assert len(r["residual_chinese_in_fr"]) == 0, r

# 2. Load CosyVoice 3 (same-speaker cross-lingual zero-shot voice cloning)
MODEL_DIR = Path("/root/fh2/smartcourse/models/cosyvoice3-mirror")
print("Loading CosyVoice 3 from:", MODEL_DIR, flush=True)
model = AutoModel(model_dir=str(MODEL_DIR))
sr = model.sample_rate
print("CosyVoice 3 loaded, sr=", sr, flush=True)


def synth_cross(tts_text: str, lang: str, seed: int = 2026) -> np.ndarray:
    torch.manual_seed(seed)
    # CosyVoice 3 cross-lingual uses "You are a helpful assistant.<|endofprompt|>" prefix!
    full_prompt = "You are a helpful assistant.<|endofprompt|>" + tts_text
    chunks = []
    for out in model.inference_cross_lingual(full_prompt, str(REF_ANCHOR_F), stream=False, speed=0.95, text_frontend=True):
        chunks.append(out["tts_speech"].detach().cpu().numpy().reshape(-1))
    if not chunks:
        return np.zeros(int(0.3 * sr), dtype=np.float32)
    y = np.concatenate(chunks).astype(np.float32)
    nz = np.where(np.abs(y) > 0.008)[0]
    if len(nz) > 200:
        y = y[max(0, nz[0] - int(0.03 * sr)) : min(len(y), nz[-1] + int(0.06 * sr))]
    pk = float(np.max(np.abs(y))) + 1e-6
    if pk > 0.92:
        y = y * (0.92 / pk)
    return y


def synth_zs(tts_text: str, seed: int = 2026) -> np.ndarray:
    torch.manual_seed(seed)
    chunks = []
    for out in model.inference_zero_shot(tts_text, TXT_ANCHOR_F, str(REF_ANCHOR_F), stream=False, speed=0.95, text_frontend=True):
        chunks.append(out["tts_speech"].detach().cpu().numpy().reshape(-1))
    y = np.concatenate(chunks).astype(np.float32)
    pk = float(np.max(np.abs(y))) + 1e-6
    if pk > 0.92:
        y = y * (0.92 / pk)
    return y


# Save 1-sentence zero-shot vs cross-lingual comparison probes for audition
for lang in ("fr", "ja"):
    s0 = MULTILINGUAL_SCRIPTS[lang][0]["ttsText"]
    sf.write(str(OUT / f"probe_{lang}_cross.wav"), synth_cross(s0, lang, seed=4001), sr, subtype="PCM_16")
    sf.write(str(OUT / f"probe_{lang}_zeroshot.wav"), synth_zs(s0, seed=4001), sr, subtype="PCM_16")
    print(f"Saved FR/JA audition probes for {lang}", flush=True)

# 3. Synthesize complete 4-sentence French & Japanese master tracks + exact SRT + localized 1080p 30fps dynamic courseware
lang_manifests = {}
for lang in ("fr", "ja"):
    utts = MULTILINGUAL_SCRIPTS[lang]
    wav_parts = []
    srt_lines = []
    page_durations = {0: 0.0, 1: 0.0}
    cur_t = 0.0
    lead_pad = np.zeros(int(0.35 * sr), dtype=np.float32)
    wav_parts.append(lead_pad)
    cur_t += len(lead_pad) / sr

    meta_utts = []
    prev_page = 0
    for idx, u in enumerate(utts):
        if u["page"] != prev_page:
            # Record exact page 0 end boundary right before page 1 starts
            page_durations[0] = cur_t
            gap = np.zeros(int(0.45 * sr), dtype=np.float32)
            wav_parts.append(gap)
            cur_t += len(gap) / sr
            prev_page = u["page"]

        y = synth_cross(u["ttsText"], lang, seed=4100 + idx)
        st = cur_t
        dur_u = len(y) / sr
        en = st + dur_u
        wav_parts.append(y)
        cur_t = en
        srt_lines.append(f"{idx + 1}\n{format_srt_time(st)} --> {format_srt_time(en)}\n{u['displayText']}\n")
        meta_utts.append({"index": idx, "page": u["page"], "startSec": round(st, 3), "endSec": round(en, 3), "displayText": u["displayText"]})
        gap = np.zeros(int(0.35 * sr), dtype=np.float32)
        wav_parts.append(gap)
        cur_t += len(gap) / sr

    # Round total duration cleanly to 0.5s grid for Vidu-S3
    total_dur = round(math.ceil(cur_t * 2.0) / 2.0, 1) if "math" in globals() else float(int(cur_t) + 1)
    pad_end = max(0, int(round(total_dur * sr)) - sum(len(x) for x in wav_parts))
    if pad_end > 0:
        wav_parts.append(np.zeros(pad_end, dtype=np.float32))
    page_durations[1] = round(total_dur - page_durations[0], 3)

    master_raw = OUT / f"f3_{lang}_raw_24k.wav"
    master_24k = OUT / f"f3_{lang}_master_24k.wav"
    master_16k = OUT / f"f3_{lang}_master_16k.wav"
    sf.write(str(master_raw), np.concatenate(wav_parts).astype(np.float32), sr, subtype="PCM_16")
    # Loudness normalize to -16 LUFS
    subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-i", str(master_raw),
                    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(master_24k)], check=True)
    subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-i", str(master_24k),
                    "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(master_16k)], check=True)

    srt_path = OUT / f"f3_{lang}_master.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    # Localize Page 1 & Page 3 dynamic HTML and capture exact durations at 30.00 fps
    p1_html = OUT / f"cw_{lang}_page1.html"
    p3_html = OUT / f"cw_{lang}_page3.html"
    r1 = localize_dynamic_html(V4_CW / "ai_page1_flashy.html", p1_html, lang, JP_REG, JP_BOLD)
    r3 = localize_dynamic_html(V4_CW / "ai_page3_flashy.html", p3_html, lang, JP_REG, JP_BOLD)
    print(f"HTML [{lang}] p1={r1['replacements']} cjk={r1['cjk_residue']} | p3={r3['replacements']} cjk={r3['cjk_residue']}", flush=True)

    p1_mp4 = OUT / f"cw_{lang}_p1.mp4"
    p3_mp4 = OUT / f"cw_{lang}_p3.mp4"
    capture_dynamic_slide(p1_html.as_uri(), round(page_durations[0], 2), [], p1_mp4, OUT / f"cw_{lang}_p1_tel.json")
    capture_dynamic_slide(p3_html.as_uri(), round(page_durations[1], 2), [], p3_mp4, OUT / f"cw_{lang}_p3_tel.json")

    concat_f = OUT / f"cw_{lang}_concat.txt"
    concat_f.write_text(f"file '{p1_mp4}'\nfile '{p3_mp4}'\n", encoding="utf-8")
    cw_full = OUT / f"f3_courseware_{lang}_1080p.mp4"
    subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_f),
                    "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-r", "30", "-pix_fmt", "yuv420p", "-an", str(cw_full)], check=True)

    lang_manifests[lang] = {
        "lang": lang,
        "totalDurationSec": total_dur,
        "page0DurationSec": round(page_durations[0], 3),
        "page1DurationSec": round(page_durations[1], 3),
        "master24k": str(master_24k),
        "master16k": str(master_16k),
        "srt": str(srt_path),
        "pptx": pptx_reports[lang],
        "courseware1080p": str(cw_full),
        "utterances": meta_utts,
    }
    print(f"F3 Part 1 [{lang}] READY: dur={total_dur}s (p0={page_durations[0]:.2f}s, p1={page_durations[1]:.2f}s)", flush=True)

(OUT / "f3_part1_manifest.json").write_text(json.dumps(lang_manifests, ensure_ascii=False, indent=2), encoding="utf-8")
print("ALL F3 PART 1 DONE elapsed=", round(time.time() - t0, 1), flush=True)
