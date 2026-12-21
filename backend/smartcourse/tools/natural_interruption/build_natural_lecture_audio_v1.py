#!/usr/bin/env python3
"""Build ONE complete, naturally flowing 1080p @ 30fps animated PPT + classroom audio video.

No fake mismatched-mouth CPU avatar loops. Uses:
  - Main animated courseware (ai_flashy_courseware_1080p.mp4) & master audio (74s)
  - 3 quiet-gap interruptions matching anchor_female_ai_74s_master.srt (15.65s, 47.98s, 65.65s)
  - Distinct male student voice asking each question + same female teacher voice replying in 4 beats
  - Real low-level ambient room tone bed across pauses + soft classroom chime
  - Per-frame 30fps progressive animations synced to exact beat timestamps:
      Q1: Scatter points -> Linear fit & residuals -> Quadratic x1^2 curve -> Takeaway cards
      Q2: Dark Python NumPy editor -> Line-by-line highlight -> Live sandbox table rows -> Shape takeaway
      Q3: Dual loss parabolas -> Step-by-step lr=0.15 ball -> Diverging lr=1.08 ball -> Practical rule
  - Smooth 0.45s cubic ease-in-out scale/glide transitions + live audio-reactive student waveform
  - Matching editable 3-slide .pptx + 9-panel animation check sheet + 6 audio transition audit WAVs
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["OMP_NUM_THREADS"] = "16"

V6 = Path("/root/fh2/smartcourse/v2-runtime/v6_extensions")
B = Path("/root/fh2/smartcourse/v2-runtime/m4-avatar")
P = B / "studio_v3/hd_proto"
V4 = B / "studio_v3/v4_broad"
R_M3 = Path("/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture")
APP_ROOT = Path("/root/fh2/smartcourse/reports/mooc-20261125/source/backend/smartcourse")
OUT = V6 / "natural_ppt_lecture"
TTS_DIR = OUT / "tts_cache"
AUDIT_AUDIO_DIR = OUT / "audio_audits"
for d in (OUT, TTS_DIR, AUDIT_AUDIO_DIR, V6 / "tmp", V6 / "cache", V6 / "cache/mpl"):
    d.mkdir(parents=True, exist_ok=True)

os.environ.update({
    "TMPDIR": str(V6 / "tmp"),
    "TEMP": str(V6 / "tmp"),
    "TMP": str(V6 / "tmp"),
    "XDG_CACHE_HOME": str(V6 / "cache"),
    "MPLCONFIGDIR": str(V6 / "cache/mpl"),
    "SMARTCOURSE_FFMPEG": str(R_M3 / "bin/ffmpeg-7.0.2"),
    "MODELSCOPE_OFFLINE": "1",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "MODELSCOPE_CACHE": str(B / "cache/modelscope"),
    "PATH": f"{R_M3 / 'bin'}:" + os.environ.get("PATH", ""),
    "LD_LIBRARY_PATH": f"{R_M3 / 'lib'}:{R_M3 / 'browser-libs/usr/lib/x86_64-linux-gnu'}:" + os.environ.get("LD_LIBRARY_PATH", ""),
})

for p in [
    str(APP_ROOT),
    "/root/fh2/smartcourse/v2-runtime/m2-risk-qa/lib",
    str(V6 / "functional_qa_full/pylibs"),
    str(B / "envs/speech"),
    "/root/fh2/smartcourse/repos/CosyVoice-local",
    "/root/fh2/smartcourse/repos/CosyVoice-local/third_party/Matcha-TTS",
]:
    if p not in sys.path:
        sys.path.insert(0, p)

sys.modules["wetext"] = None  # type: ignore

import cv2
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

from app.code_demo_capture import execute_sandboxed_workload
from app.temporal_video_matting import parse_srt

W, H = 1920, 1080
FPS = 30
SR = 24000
FF = str(R_M3 / "bin/ffmpeg-7.0.2")
CW_SRC = V4 / "courseware/ai_flashy_courseware_1080p.mp4"
MASTER_WAV = P / "v5_audio/anchor_female_ai_74s_master.wav"
MASTER_SRT = P / "v5_audio/anchor_female_ai_74s_master.srt"
TEACHER_VOICE = str(B / "studio_v3/assets/voices/FireRedTTS_prompt_1.wav")
STUDENT_VOICE = str(B / "studio_v3/assets/voices/ref_male_cctv_broadcast.wav")
STUDENT_VOICE_ALT = str(B / "studio_v3/assets/voices/Spark-TTS_prompt_audio.wav")
CJK_FONT = "/root/fh2/smartcourse/system/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

TEACHER_INST = "You are a helpful assistant. 请用自然亲切、清晰流畅的高校女讲师课堂对话语气说出这句话，像正在直接回复学生提问。<|endofprompt|>"
STUDENT_INST = "You are a helpful assistant. 请用自然轻松的男大学生课堂举手提问语气说出这句话，语速自然。<|endofprompt|>"

# Exact Hydrogen-authored scripts (verbatim)
INTERRUPTIONS = [
    {
        "id": "i1",
        "page": 1,
        "anchor_sec": 15.65,
        "title": "大户型单价变低时，线性回归还能用吗？",
        "badge": "第 1 页插问 · 曲线特征扩展",
        "student": "老师，暂停一下。要是大户型单价慢慢变低，房价和面积画出来是一条弯线，线性回归还能用吗？",
        "teacher_beats": [
            "可以继续用。咱们先在这儿停一下，看看画面左侧这组带弯曲趋势的房价样本。",
            "如果只放面积本身，直线在两头都会偏离真实点，均方根误差，也就是平均预测偏差，会达到二十七万元。",
            "解决办法是把面积的平方当成一个新输入特征加进来。参数之间依然是简单相加的线性组合，所以旧公式照样能算，平均偏差一下子降到十三点三万元。",
            "记住这个扩展思路之后，咱们先回到主课件的第一条直线，看看面积连续增大时，权重具体怎么起作用。",
        ],
    },
    {
        "id": "i2",
        "page": 2,
        "anchor_sec": 47.98,
        "title": "用 Python 矩阵乘法一次预测五套房",
        "badge": "第 2 页插问 · 批量矩阵计算",
        "student": "老师，刚才算的是一套房。如果要一次算出五套不同面积和房间数的房子，Python 里用矩阵怎么写，结果是多少？",
        "teacher_beats": [
            "正好趁第二页算完单套房，咱们用矩阵乘法一次算五套。矩阵乘法就是把五套房的数据排成一张表，让电脑一口气算完。",
            "左侧代码里，先把五套房的面积和房间数写进五行两列的输入矩阵 X，再写好权重向量 w 和偏置 b，最后一行 X 乘 w 加 b 就完成了批量计算。",
            "右侧是程序现场算出的五组结果：六十八平方米一间房对应二百八十四点二万元，一百八十一点六平方米那套正好是刚才的六百九十八点八四万元，五套平均五百二十四点五万元。",
            "算完前向批量预测，接下来咱们翻到第三页，看看模型怎么通过损失函数和机器人仿真去调整这些参数。",
        ],
    },
    {
        "id": "i3",
        "page": 3,
        "anchor_sec": 65.65,
        "title": "学习率太大时，为什么机器人越跳越远？",
        "badge": "第 3 页插问 · 步长与发散对比",
        "student": "老师，那要是把学习率步长设得太大，参数会怎么动？为什么机器人反而会越跳越远？",
        "teacher_beats": [
            "咱们用画面上左右两条动态轨迹对比一下。学习率就是每次改参数时迈出的步子大小。",
            "左边把学习率设成零点一五，每次沿着斜坡往下走一小步，参数很快就能平稳停在谷底零点附近，机器人落点也越来越准。",
            "右边把学习率放大到一点零八，第一步直接跨过谷底跳到对面更高的斜坡上，下一次反弹得更远，误差越滚越大，这就是发散。",
            "所以调参时通常先选较小的学习率观察下降趋势。看明白步长的影响后，咱们回到主课件做最后总结。",
        ],
    },
]

# Preload fonts at commonly used sizes
_FONT_CACHE: Dict[int, ImageFont.FreeTypeFont] = {}


def get_font(sz: int) -> ImageFont.FreeTypeFont:
    f = _FONT_CACHE.get(sz)
    if f is None:
        f = ImageFont.truetype(CJK_FONT, sz)
        _FONT_CACHE[sz] = f
    return f


def ease_out_cubic(t: float) -> float:
    x = max(0.0, min(1.0, float(t)))
    return 1.0 - (1.0 - x) ** 3


def ease_in_out_cubic(t: float) -> float:
    x = max(0.0, min(1.0, float(t)))
    return 4.0 * x * x * x if x < 0.5 else 1.0 - ((-2.0 * x + 2.0) ** 3) / 2.0


def clamp01(t: float) -> float:
    return max(0.0, min(1.0, float(t)))


def active_speech_rms(wav: np.ndarray, thr: float = 0.012) -> float:
    mask = np.abs(wav) > thr
    if np.any(mask):
        return float(np.sqrt(np.mean(wav[mask] ** 2) + 1e-12))
    return float(np.sqrt(np.mean(wav ** 2) + 1e-12))


def fade_cosine(wav: np.ndarray, fade_ms: float = 28.0) -> np.ndarray:
    out = wav.astype(np.float32).copy()
    n = min(len(out) // 3, max(8, int(round(SR * fade_ms / 1000.0))))
    ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, n, dtype=np.float32))
    out[:n] *= ramp
    out[-n:] *= ramp[::-1]
    return out


def trim_silence(wav: np.ndarray, thr: float = 0.008, pad_ms: float = 65.0) -> np.ndarray:
    idx = np.flatnonzero(np.abs(wav) > thr)
    if len(idx) == 0:
        return wav
    pad = int(round(SR * pad_ms / 1000.0))
    i0 = max(0, int(idx[0]) - pad)
    i1 = min(len(wav), int(idx[-1]) + pad)
    return wav[i0:i1]


def build_ambient_bed(master: np.ndarray, target_rms: float = 0.0018) -> np.ndarray:
    """Extract lowest-RMS 0.45s room-tone snippet from master WAV for crossfade looping."""
    win = int(round(0.45 * SR))
    step = int(round(0.05 * SR))
    best_i = 0
    best_rms = 1e9
    for i in range(0, max(1, len(master) - win), step):
        seg = master[i : i + win]
        r = float(np.sqrt(np.mean(seg ** 2) + 1e-12))
        if 1e-5 < r < best_rms:
            best_rms = r
            best_i = i
    grain = master[best_i : best_i + win].astype(np.float32).copy()
    if best_rms > 1e-6:
        grain *= min(target_rms / best_rms, 1.5)
    # Apply gentle window edges so looping never clicks
    return fade_cosine(grain, fade_ms=40.0)


def sample_ambient(bed_grain: np.ndarray, n_samples: int) -> np.ndarray:
    if n_samples <= 0:
        return np.zeros((0,), dtype=np.float32)
    g = len(bed_grain)
    reps = int(math.ceil(n_samples / max(1, g))) + 1
    tile = np.tile(bed_grain, reps)[:n_samples].copy()
    return tile


def make_hand_raise_chime(dur_s: float = 0.26) -> np.ndarray:
    """Warm subtle classroom hand-raise two-tone chime at -24 dB."""
    n = int(round(dur_s * SR))
    t = np.arange(n, dtype=np.float32) / float(SR)
    tone1 = np.sin(2.0 * math.pi * 587.33 * t) * np.exp(-t * 11.0)
    t2 = np.maximum(0.0, t - 0.075)
    tone2 = np.where(t >= 0.075, np.sin(2.0 * math.pi * 880.0 * t2) * np.exp(-t2 * 9.5), 0.0)
    sig = (0.55 * tone1 + 0.45 * tone2).astype(np.float32)
    peak = float(np.max(np.abs(sig)) + 1e-9)
    sig = sig / peak * (10.0 ** (-24.0 / 20.0))
    return fade_cosine(sig, fade_ms=10.0)


def synthesize_mooc_ambient_bgm(total_samples: int, sr: int = SR) -> np.ndarray:
    """Warm, calm, seamlessly looping 16-second academic MOOC ambient bed (Cmaj9 -> Am9 -> Fmaj7 -> G6sus4)."""
    import scipy.signal

    chord_dur = 4.0
    n_chord = int(round(chord_dur * sr))
    loop_len = n_chord * 4
    loop = np.zeros((loop_len,), dtype=np.float32)

    # Soft Rhodes / felt-piano voicings (Hz)
    chords = [
        [261.63, 329.63, 392.00, 493.88, 587.33],  # Cmaj9
        [220.00, 261.63, 329.63, 392.00, 493.88],  # Am9
        [174.61, 220.00, 261.63, 329.63, 392.00],  # Fmaj7
        [196.00, 246.94, 293.66, 329.63, 392.00],  # G6sus4
    ]
    t = np.arange(n_chord, dtype=np.float32) / float(sr)
    # Slow warm pad swell across each chord
    pad_env = np.minimum(1.0, t / 0.85) * np.minimum(1.0, (chord_dur - t) / 0.85)
    pad_env = 0.5 - 0.5 * np.cos(math.pi * np.clip(pad_env, 0.0, 1.0))

    for ci, freqs in enumerate(chords):
        seg = np.zeros((n_chord,), dtype=np.float32)
        for ni, f in enumerate(freqs):
            # Subtle pad voice (fundamental + quiet 2nd harmonic)
            detune = 1.0 + 0.0012 * ((ni % 2) * 2 - 1)
            seg += 0.11 * pad_env * (
                np.sin(2.0 * math.pi * f * t)
                + 0.35 * np.sin(2.0 * math.pi * f * detune * t)
                + 0.14 * np.sin(2.0 * math.pi * (f * 2.0) * t)
            )
            # Gentle felt-piano arpeggio note staggered every 0.62s
            onset = 0.18 + ni * 0.62
            dt = t - onset
            note_mask = dt >= 0.0
            dt_pos = np.maximum(0.0, dt)
            atk = np.minimum(1.0, dt_pos / 0.035)
            dec = np.exp(-dt_pos * 1.15)
            seg += np.where(
                note_mask,
                0.085 * atk * dec * (
                    np.sin(2.0 * math.pi * f * dt_pos)
                    + 0.22 * np.sin(2.0 * math.pi * (f * 2.0) * dt_pos)
                ),
                0.0,
            )
        # Subtle warm bass root octave below
        f_bass = freqs[0] * 0.5
        seg += 0.16 * pad_env * np.sin(2.0 * math.pi * f_bass * t)
        i0 = ci * n_chord
        loop[i0 : i0 + n_chord] += seg

    # Warm low-pass filter so BGM never competes with speech consonants
    sos = scipy.signal.butter(3, 620.0 / (sr * 0.5), btype="low", output="sos")
    loop = scipy.signal.sosfiltfilt(sos, loop).astype(np.float32)

    # Seamless circular crossfade repeat to fill exact total_samples
    xf = int(round(0.60 * sr))
    out = np.zeros((total_samples,), dtype=np.float32)
    pos = 0
    while pos < total_samples:
        chunk = loop.copy()
        rem = total_samples - pos
        take = min(rem, len(chunk))
        if pos == 0:
            out[:take] = chunk[:take]
        else:
            ov = min(xf, take, pos)
            ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, ov, dtype=np.float32))
            out[pos - ov : pos] = out[pos - ov : pos] * (1.0 - ramp) + chunk[:ov] * ramp
            if take > ov:
                out[pos : pos + (take - ov)] = chunk[ov:take]
        pos += take

    # Normalize to unit RMS before speech-envelope ducking
    rms = float(np.sqrt(np.mean(out ** 2) + 1e-12))
    out = out / max(rms, 1e-6)

    # 1.0s fade-in at start, 1.5s fade-out at end
    n_in = min(total_samples // 4, int(round(1.0 * sr)))
    n_out = min(total_samples // 4, int(round(1.5 * sr)))
    out[:n_in] *= 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, n_in, dtype=np.float32))
    out[-n_out:] *= 0.5 - 0.5 * np.cos(np.linspace(math.pi, 0.0, n_out, dtype=np.float32))
    return out


def mix_bgm_with_ducking(speech_audio: np.ndarray, target_rms: float, sr: int = SR) -> np.ndarray:
    """Layer continuous warm MOOC BGM underneath the full track with smooth speech ducking."""
    n = len(speech_audio)
    bgm = synthesize_mooc_ambient_bgm(n, sr=sr)

    # Compute smooth speech activity envelope (0.25s moving average)
    win = max(64, int(round(0.25 * sr)))
    kernel = np.ones((win,), dtype=np.float32) / float(win)
    env_raw = np.convolve(np.abs(speech_audio).astype(np.float32), kernel, mode="same")
    # Smoothly map active speech RMS into [0, 1]
    env = np.clip((env_raw - target_rms * 0.08) / max(target_rms * 0.35, 1e-5), 0.0, 1.0)
    # Second light smoothing pass avoids fast pumping between words
    env = np.convolve(env, kernel, mode="same")
    env = np.clip(env, 0.0, 1.0)

    bgm_speech_rms = target_rms * 0.13   # ~ -17.7 dB under voice
    bgm_pause_rms = target_rms * 0.21    # ~ -13.6 dB during pauses & transitions
    bgm_gain = bgm_pause_rms * (1.0 - env) + bgm_speech_rms * env

    mixed = (speech_audio + bgm * bgm_gain).astype(np.float32)
    pk = float(np.max(np.abs(mixed)))
    if pk > 0.94:
        mixed *= 0.94 / pk
    print(f"[BGM] Mixed continuous MOOC bed (speech_ratio=0.13, pause_ratio=0.21, peak={float(np.max(np.abs(mixed))):.3f})", flush=True)
    return mixed


def synthesize_all_clips(target_rms: float) -> Dict[str, Dict[str, Any]]:
    import scipy.signal
    import torch
    from cosyvoice.cli.cosyvoice import CosyVoice3

    torch.set_num_threads(16)
    needed: List[Tuple[str, str, str, str]] = []
    for item in INTERRUPTIONS:
        iid = item["id"]
        needed.append((f"{iid}_student", item["student"], STUDENT_INST, STUDENT_VOICE))
        for bi, bt in enumerate(item["teacher_beats"], 1):
            needed.append((f"{iid}_b{bi}", bt, TEACHER_INST, TEACHER_VOICE))

    to_gen = [row for row in needed if not (TTS_DIR / f"{row[0]}.wav").is_file()]
    if to_gen:
        print(f"[TTS] Loading CosyVoice 3 CPU to synthesize {len(to_gen)} clips...", flush=True)
        cv3 = CosyVoice3("/root/fh2/smartcourse/models/cosyvoice3-mirror", load_trt=False, fp16=False)
        for key, text, inst, ref_wav in to_gen:
            print(f"[TTS] -> {key}: {text[:36]}...", flush=True)
            t0 = time.time()
            try:
                chunks = [
                    out["tts_speech"].detach().cpu().numpy().reshape(-1)
                    for out in cv3.inference_instruct2(text, inst, ref_wav, stream=False, text_frontend=False)
                ]
            except Exception as exc:
                if ref_wav == STUDENT_VOICE and Path(STUDENT_VOICE_ALT).is_file():
                    print(f"[TTS] fallback student voice due to {exc}", flush=True)
                    chunks = [
                        out["tts_speech"].detach().cpu().numpy().reshape(-1)
                        for out in cv3.inference_instruct2(text, inst, STUDENT_VOICE_ALT, stream=False, text_frontend=False)
                    ]
                else:
                    raise
            wav = np.concatenate(chunks).astype(np.float32)
            sr = int(cv3.sample_rate)
            if sr != SR:
                wav = scipy.signal.resample_poly(wav, SR, sr).astype(np.float32)
            wav = trim_silence(wav)
            cur_rms = active_speech_rms(wav)
            wav = wav * (target_rms / max(cur_rms, 1e-6))
            pk = float(np.max(np.abs(wav)))
            if pk > 0.92:
                wav *= 0.92 / pk
            wav = fade_cosine(wav, fade_ms=26.0)
            sf.write(str(TTS_DIR / f"{key}.wav"), wav, SR, subtype="PCM_16")
            print(f"[TTS]    saved {key}.wav ({len(wav)/SR:.2f}s in {time.time()-t0:.1f}s)", flush=True)
    else:
        print("[TTS] All 15 cached clips present, skipping synthesis.", flush=True)

    loaded: Dict[str, Dict[str, Any]] = {}
    for key, text, _inst, _ref in needed:
        w, sr = sf.read(str(TTS_DIR / f"{key}.wav"), dtype="float32")
        if w.ndim > 1:
            w = w.mean(axis=1)
        assert sr == SR
        loaded[key] = {"wav": w, "dur": len(w) / float(SR), "text": text}
    return loaded


def run_iq2_sandbox() -> Tuple[str, List[List[str]], float]:
    code = """import numpy as np
X = np.array([
    [68.0, 1.0],
    [92.0, 2.0],
    [125.0, 3.0],
    [156.0, 3.0],
    [181.6, 1.0],
])
w = np.array([3.65, 34.0])
b = 2.0
pred = X @ w + b
for i, (row, p) in enumerate(zip(X, pred), 1):
    print(f"APT{i}: {row[0]:.1f} {int(row[1])} {p:.2f}")
print(f"MEAN: {pred.mean():.2f}")
"""
    res = execute_sandboxed_workload(
        code,
        work_dir=OUT / "sandbox_i2",
        language="python",
        cpu_limit_sec=15,
        wall_timeout_sec=25,
        mem_limit_mb=1536,
    )
    assert res["status"] == "PASS", f"Sandbox failed: {res}"
    rows: List[List[str]] = []
    mean_v = 524.50
    for ln in res["stdout"].splitlines():
        if ln.startswith("APT"):
            p = ln.split()
            rows.append([p[0].rstrip(":"), f"{p[1]} ㎡", f"{p[2]} 间", f"{p[3]} 万元"])
        elif ln.startswith("MEAN:"):
            mean_v = float(ln.split()[1])
    print(f"[SANDBOX] PASS rows={len(rows)} mean={mean_v:.2f}", flush=True)
    return code.strip(), rows, mean_v


def wrap_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> List[str]:
    out: List[str] = []
    for para in str(text).splitlines():
        if not para:
            continue
        cur = ""
        for ch in para:
            cand = cur + ch
            bb = draw.textbbox((0, 0), cand, font=font)
            if (bb[2] - bb[0]) <= max_w or not cur:
                cur = cand
            else:
                out.append(cur)
                cur = ch
        if cur:
            out.append(cur)
    return out


def draw_subtitle_pill(frame_bgr: np.ndarray, text: str, role: str = "teacher") -> np.ndarray:
    if not text:
        return frame_bgr
    img = Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
    dr = ImageDraw.Draw(img, "RGBA")
    fnt = get_font(30)
    lines = wrap_lines(dr, text, fnt, 1520)[:2]
    if not lines:
        return frame_bgr
    line_hs = []
    max_lw = 0
    for ln in lines:
        bb = dr.textbbox((0, 0), ln, font=fnt)
        max_lw = max(max_lw, bb[2] - bb[0])
        line_hs.append(bb[3] - bb[1])
    total_h = sum(line_hs) + (len(lines) - 1) * 10
    pw = max_lw + 64
    ph = total_h + 26
    x0 = (W - pw) // 2
    y0 = H - ph - 32
    bg = (29, 78, 216, 224) if role == "student" else (15, 23, 42, 214)
    dr.rounded_rectangle((x0, y0, x0 + pw, y0 + ph), radius=18, fill=bg)
    cy = y0 + 13
    for ln, lh in zip(lines, line_hs):
        bb = dr.textbbox((0, 0), ln, font=fnt)
        lx = x0 + (pw - (bb[2] - bb[0])) // 2
        dr.text((lx - bb[0], cy - bb[1]), ln, font=fnt, fill=(248, 250, 252, 255))
        cy += lh + 10
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def overlay_student_banner(frame_bgr: np.ndarray, question: str, env_amp: float, enter_p: float, frame_idx: int) -> np.ndarray:
    """Dim main slide slightly and glide down a top student-question banner with live audio waveform."""
    p = ease_out_cubic(enter_p)
    dim = 1.0 - 0.14 * p
    base = np.clip(frame_bgr.astype(np.float32) * dim, 0, 255).astype(np.uint8)
    img = Image.fromarray(cv2.cvtColor(base, cv2.COLOR_BGR2RGB))
    dr = ImageDraw.Draw(img, "RGBA")

    bx0, bx1 = 100, W - 100
    bh = 114
    by0 = int(round(-bh + (bh + 30) * p))
    dr.rounded_rectangle((bx0, by0, bx1, by0 + bh), radius=18, fill=(255, 255, 255, 246), outline=(29, 78, 216, 220), width=3)
    dr.rounded_rectangle((bx0 + 18, by0 + 22, bx0 + 168, by0 + 62), radius=10, fill=(29, 78, 216, 255))
    dr.text((bx0 + 34, by0 + 29), "学生举手提问", font=get_font(21), fill=(255, 255, 255, 255))

    # Question text
    qf = get_font(26)
    qlines = wrap_lines(dr, question, qf, 1260)[:2]
    ty = by0 + (34 if len(qlines) == 1 else 20)
    for ln in qlines:
        dr.text((bx0 + 188, ty), ln, font=qf, fill=(15, 23, 42, 255))
        ty += 38

    # Live audio-reactive equalizer waveform on right side
    wx0 = bx1 - 220
    wcy = by0 + bh // 2
    for bi in range(12):
        phase = math.sin(frame_idx * 0.48 + bi * 0.72) * 0.5 + 0.5
        amp = min(1.0, max(0.08, env_amp * (0.55 + 0.9 * phase)))
        bar_h = int(round(8 + amp * 54))
        lx = wx0 + bi * 15
        dr.rounded_rectangle((lx, wcy - bar_h // 2, lx + 9, wcy + bar_h // 2), radius=4, fill=(15, 118, 110, 235))

    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def blend_transition(frame_a: np.ndarray, frame_b: np.ndarray, t: float, mode: str = "enter") -> np.ndarray:
    """Smooth 0.45s cubic ease-in-out scale + glide transition matching main courseware feel."""
    e = ease_in_out_cubic(t)
    if mode == "enter":
        # Main frame subtly scales 1.00 -> 0.96 & dims; answer frame glides up slightly & fades in
        s_a = 1.0 - 0.04 * e
        dy_b = int(round(44 * (1.0 - e)))
        w_b = e
    else:
        # Answer frame glides down & fades out; main frame scales 0.96 -> 1.00
        s_a = 0.96 + 0.04 * e
        dy_b = int(round(44 * e))
        w_b = 1.0 - e

    main_fr = frame_a if mode == "enter" else frame_b
    ans_fr = frame_b if mode == "enter" else frame_a

    # Scale main frame centered on soft slate bg
    nw, nh = int(round(W * s_a)), int(round(H * s_a))
    scaled_m = cv2.resize(main_fr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    bg_m = np.full((H, W, 3), (242, 246, 250), dtype=np.uint8)
    ox, oy = (W - nw) // 2, (H - nh) // 2
    bg_m[oy : oy + nh, ox : ox + nw] = scaled_m

    # Glide answer frame vertically
    shifted_a = np.full((H, W, 3), (242, 246, 250), dtype=np.uint8)
    if dy_b < H:
        shifted_a[dy_b:, :] = ans_fr[: H - dy_b, :]

    return cv2.addWeighted(bg_m, 1.0 - w_b, shifted_a, w_b, 0.0)


def draw_header_card(dr: ImageDraw.ImageDraw, badge: str, title: str, student_q: str, active_step: int) -> None:
    dr.rectangle((0, 0, W, H), fill=(248, 250, 252))
    # Top header bar matching main courseware aesthetic
    dr.rounded_rectangle((48, 30, W - 48, 146), radius=18, fill=(17, 34, 51))
    dr.rectangle((48, 30, 62, 146), fill=(20, 184, 166))
    dr.rounded_rectangle((86, 48, 86 + dr.textbbox((0, 0), badge, font=get_font(20))[2] + 32, 82), radius=8, fill=(15, 118, 110))
    dr.text((102, 53), badge, font=get_font(20), fill=(255, 255, 255))
    dr.text((86, 90), title, font=get_font(34), fill=(248, 250, 252))

    # Beat progress dots top-right
    labels = ["引入", "对比", "展开", "回扣"]
    for idx, lb in enumerate(labels):
        px = W - 420 + idx * 92
        done = idx < active_step
        cur = idx == active_step
        fill_c = (20, 184, 166) if (cur or done) else (51, 65, 85)
        dr.rounded_rectangle((px, 68, px + 78, 106), radius=12, fill=fill_c)
        dr.text((px + 18, 75), lb, font=get_font(19), fill=(255, 255, 255))

    # Student question strip
    dr.rounded_rectangle((48, 160, W - 48, 218), radius=12, fill=(239, 246, 255), outline=(147, 197, 253), width=2)
    dr.text((72, 175), f"学生提问：{student_q}", font=get_font(23), fill=(30, 58, 138))


def draw_laser_dot(dr: ImageDraw.ImageDraw, x: float, y: float, alpha: float = 1.0) -> None:
    if alpha <= 0.05:
        return
    a = int(round(255 * clamp01(alpha)))
    dr.ellipse((x - 16, y - 16, x + 16, y + 16), fill=(239, 68, 68, int(a * 0.28)))
    dr.ellipse((x - 9, y - 9, x + 9, y + 9), outline=(185, 28, 28, a), width=2)
    dr.ellipse((x - 4, y - 4, x + 4, y + 4), fill=(239, 68, 68, a))


# ---------------- Precomputed Data for Q1 & Q3 ----------------
def get_q1_data() -> Dict[str, Any]:
    rng = np.random.default_rng(2026)
    x = np.linspace(55, 220, 26)
    y_true = -0.0115 * (x - 140) ** 2 + 5.1 * x + 15.0
    y = y_true + rng.normal(0, 18.0, size=x.shape)
    c1 = np.polyfit(x, y, 1)
    c2 = np.polyfit(x, y, 2)
    xg = np.linspace(50, 225, 160)
    y1 = np.polyval(c1, xg)
    y2 = np.polyval(c2, xg)
    rmse1 = float(np.sqrt(np.mean((y - np.polyval(c1, x)) ** 2)))
    rmse2 = float(np.sqrt(np.mean((y - np.polyval(c2, x)) ** 2)))
    return {"x": x, "y": y, "c1": c1, "c2": c2, "xg": xg, "y1": y1, "y2": y2, "rmse1": rmse1, "rmse2": rmse2}


Q1_DATA = get_q1_data()


def render_q1_frame(b_idx: int, bp: float, item: Dict[str, Any]) -> np.ndarray:
    img = Image.new("RGB", (W, H), (248, 250, 252))
    dr = ImageDraw.Draw(img, "RGBA")
    draw_header_card(dr, item["badge"], item["title"], item["student"], b_idx)

    # Left chart card
    dr.rounded_rectangle((48, 238, 1270, 960), radius=16, fill=(255, 255, 255), outline=(203, 213, 225), width=2)
    dr.text((80, 262), "真实样本散点与两种模型拟合动画", font=get_font(26), fill=(15, 23, 42))

    px0, py0, px1, py1 = 150, 340, 1200, 860
    x_min, x_max = 45.0, 230.0
    y_min, y_max = 120.0, 1140.0

    def tx(xv: float) -> float:
        return px0 + (xv - x_min) / (x_max - x_min) * (px1 - px0)

    def ty(yv: float) -> float:
        return py1 - (yv - y_min) / (y_max - y_min) * (py1 - py0)

    # Grid & axes
    for yv in range(200, 1101, 200):
        yy = ty(yv)
        dr.line((px0, yy, px1, yy), fill=(226, 232, 240), width=2)
        dr.text((px0 - 66, yy - 13), f"{yv}", font=get_font(18), fill=(100, 116, 139))
    for xv in range(60, 221, 40):
        xx = tx(xv)
        dr.line((xx, py0, xx, py1), fill=(226, 232, 240), width=2)
        dr.text((xx - 16, py1 + 12), f"{xv}", font=get_font(18), fill=(100, 116, 139))
    dr.line((px0, py0, px0, py1), fill=(51, 65, 85), width=3)
    dr.line((px0, py1, px1, py1), fill=(51, 65, 85), width=3)
    dr.text((px0 + 430, py1 + 48), "房屋面积 x1（平方米）", font=get_font(22), fill=(51, 65, 85))
    dr.text((px0 - 16, py0 - 34), "总价（万元）", font=get_font(20), fill=(51, 65, 85))

    # Beat 1: scatter points pop in left-to-right
    xs, ys = Q1_DATA["x"], Q1_DATA["y"]
    n_pts = len(xs) if b_idx > 0 else max(1, int(round(ease_out_cubic(bp) * len(xs))))
    for xi, yi in zip(xs[:n_pts], ys[:n_pts]):
        cx, cy = tx(float(xi)), ty(float(yi))
        dr.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=(51, 65, 85, 225), outline=(255, 255, 255), width=2)

    # Beat 2: linear red line + residual bars
    if b_idx >= 1:
        lp = 1.0 if b_idx > 1 else ease_out_cubic(bp)
        xg, y1 = Q1_DATA["xg"], Q1_DATA["y1"]
        k = max(2, int(round(lp * len(xg))))
        pts = [(tx(float(a)), ty(float(b))) for a, b in zip(xg[:k], y1[:k])]
        dr.line(pts, fill=(220, 38, 38), width=5)
        if b_idx == 1:
            # Draw vertical residual bars growing gently
            ra = int(round(130 * clamp01(lp * 1.2)))
            for xi, yi in zip(xs, ys):
                if tx(float(xi)) <= pts[-1][0]:
                    yp = float(np.polyval(Q1_DATA["c1"], xi))
                    dr.line((tx(float(xi)), ty(float(yi)), tx(float(xi)), ty(yp)), fill=(220, 38, 38, ra), width=2)
        draw_laser_dot(dr, pts[-1][0], pts[-1][1], 1.0 if b_idx == 1 else 0.0)
        dr.rounded_rectangle((px0 + 18, py0 + 14, px0 + 360, py0 + 62), radius=10, fill=(254, 242, 242), outline=(220, 38, 38), width=2)
        dr.text((px0 + 34, py0 + 24), f"纯直线 RMSE = {Q1_DATA['rmse1']:.1f} 万元", font=get_font(22), fill=(185, 28, 28))

    # Beat 3: quadratic teal curve drawing smoothly
    if b_idx >= 2:
        qp = 1.0 if b_idx > 2 else ease_out_cubic(bp)
        xg, y2 = Q1_DATA["xg"], Q1_DATA["y2"]
        k = max(2, int(round(qp * len(xg))))
        pts2 = [(tx(float(a)), ty(float(b))) for a, b in zip(xg[:k], y2[:k])]
        dr.line(pts2, fill=(15, 118, 110), width=6)
        draw_laser_dot(dr, pts2[-1][0], pts2[-1][1], 1.0 if b_idx == 2 else 0.0)
        dr.rounded_rectangle((px0 + 18, py0 + 72, px0 + 420, py0 + 120), radius=10, fill=(240, 253, 250), outline=(15, 118, 110), width=2)
        dr.text((px0 + 34, py0 + 82), f"加入 x1^2 后 RMSE = {Q1_DATA['rmse2']:.1f} 万元", font=get_font(22), fill=(15, 118, 110))

    # Right takeaway cards (reveal smoothly by beat)
    rx0, rx1 = 1300, W - 48
    cards = [
        (0, "现象观察", "大户型单价放缓，样本散点呈向上弯曲再回落的趋势。", "#334155", "#F1F5F9"),
        (1, "只用直线的问题", f"只放面积 x1 时，两头偏差大，平均偏差（RMSE）为 {Q1_DATA['rmse1']:.1f} 万元。", "#B91C1C", "#FEF2F2"),
        (2, "核心改法：加平方特征", f"把 x1^2 作为新列输入：y = w1*x1 + w2*(x1^2) + b。参数仍是线性相加，RMSE 降至 {Q1_DATA['rmse2']:.1f} 万元。", "#0F766E", "#F0FDFA"),
        (3, "回到主课", "保留这套扩展思路，接下来回到第 1 页主课件继续看权重变化。", "#1D4ED8", "#EFF6FF"),
    ]
    cy = 238
    for ci, head, body, col_hex, bg_hex in cards:
        if b_idx < ci:
            continue
        cp = 1.0 if b_idx > ci else ease_out_cubic(bp * 2.0)
        oy = int(round(18 * (1.0 - cp)))
        active = b_idx == ci
        dr.rounded_rectangle(
            (rx0, cy + oy, rx1, cy + oy + 162),
            radius=14,
            fill=bg_hex,
            outline=col_hex if active else "#CBD5E1",
            width=4 if active else 2,
        )
        dr.text((rx0 + 26, cy + oy + 20), head, font=get_font(25), fill=col_hex)
        ly = cy + oy + 62
        for wl in wrap_lines(dr, body, get_font(22), rx1 - rx0 - 52):
            dr.text((rx0 + 26, ly), wl, font=get_font(22), fill=(30, 41, 59))
            ly += 31
        cy += 182

    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def render_q2_frame(b_idx: int, bp: float, item: Dict[str, Any], code_str: str, rows: List[List[str]], mean_v: float) -> np.ndarray:
    img = Image.new("RGB", (W, H), (248, 250, 252))
    dr = ImageDraw.Draw(img, "RGBA")
    draw_header_card(dr, item["badge"], item["title"], item["student"], b_idx)

    # Left dark code editor card
    dr.rounded_rectangle((48, 238, 1005, 960), radius=16, fill=(15, 23, 42), outline=(51, 65, 85), width=2)
    dr.ellipse((78, 260, 94, 276), fill=(239, 68, 68))
    dr.ellipse((104, 260, 120, 276), fill=(245, 158, 11))
    dr.ellipse((130, 260, 146, 276), fill=(34, 197, 94))
    dr.text((168, 256), "batch_predict.py  ·  隔离沙箱真实运行", font=get_font(20), fill=(148, 163, 184))
    dr.line((48, 294, 1005, 294), fill=(51, 65, 85), width=2)

    lines = code_str.splitlines()
    # Active moving highlight bar during beat 2
    hi_line = -1
    if b_idx == 1:
        hi_line = min(len(lines) - 1, int(bp * 12))
    cy = 324
    cf = get_font(23)
    for li, ln in enumerate(lines):
        if li == hi_line:
            dr.rounded_rectangle((68, cy - 5, 984, cy + 32), radius=8, fill=(15, 118, 110, 120))
            draw_laser_dot(dr, 962, cy + 14, 0.95)
        col = (125, 211, 252) if ("import" in ln or "for " in ln or "print" in ln) else (
            (134, 239, 172) if "X @ w + b" in ln else (226, 232, 240)
        )
        dr.text((88, cy), f"{li+1:02d}  {ln}", font=cf, fill=col)
        cy += 42

    # Matrix dimension summary card inside bottom of left editor
    if b_idx >= 1:
        dr.rounded_rectangle((74, 868, 978, 934), radius=10, fill=(30, 41, 59), outline=(45, 212, 191), width=2)
        dr.text((100, 886), "维度对应： X (5 行 × 2 列)  @  w (2,)  +  b  →  预测结果 (5,)", font=get_font(23), fill=(94, 234, 212))

    # Right table & result card
    dr.rounded_rectangle((1034, 238, W - 48, 960), radius=16, fill=(255, 255, 255), outline=(203, 213, 225), width=2)
    dr.text((1068, 262), "沙箱现场计算输出（5 套房产批量预测）", font=get_font(26), fill=(15, 23, 42))

    headers = ["编号", "面积 x1", "房间数 x2", "预测总价"]
    tx0, ty0, tw = 1068, 326, 770
    col_ws = [140, 200, 190, 240]
    cx = tx0
    dr.rounded_rectangle((tx0, ty0, tx0 + tw, ty0 + 56), radius=8, fill=(15, 118, 110))
    for hd, cw in zip(headers, col_ws):
        dr.text((cx + 22, ty0 + 14), hd, font=get_font(22), fill=(255, 255, 255))
        cx += cw

    # Rows reveal smoothly in Beat 3 (or dimmed placeholders before Beat 3)
    n_show = len(rows) if b_idx > 2 else (max(1, int(math.ceil(bp * len(rows)))) if b_idx == 2 else 0)
    for ri, row in enumerate(rows[:n_show]):
        ry = ty0 + 64 + ri * 68
        is_match = ri == 4  # APT5 matches Page 2 main course 181.6m2 -> 698.84
        bg = (254, 243, 199) if is_match else ((241, 245, 249) if ri % 2 == 1 else (255, 255, 255))
        outl = (217, 119, 6) if is_match else (226, 232, 240)
        dr.rounded_rectangle((tx0, ry, tx0 + tw, ry + 58), radius=8, fill=bg, outline=outl, width=3 if is_match else 1)
        cx = tx0
        for val, cw in zip(row, col_ws):
            dr.text((cx + 22, ry + 15), val, font=get_font(23), fill=(15, 23, 42))
            cx += cw
        if b_idx == 2 and ri == n_show - 1:
            draw_laser_dot(dr, tx0 + tw - 24, ry + 29, 0.95)

    # Mean & Page-2 cross-check card
    if b_idx >= 2:
        dr.rounded_rectangle((1068, 690, tx0 + tw, 766), radius=12, fill=(240, 253, 250), outline=(15, 118, 110), width=3)
        dr.text((1098, 712), f"五套房屋预测均值 = {mean_v:.2f} 万元（APT5 与主课 698.8 万元一致）", font=get_font(23), fill=(15, 118, 110))

    if b_idx >= 3:
        dr.rounded_rectangle((1068, 792, tx0 + tw, 922), radius=12, fill=(239, 246, 255), outline=(29, 78, 216), width=3)
        dr.text((1098, 814), "接下来回到第 3 页主课件", font=get_font(25), fill=(29, 78, 216))
        dr.text((1098, 856), "观察损失函数如何带着机器人仿真把参数调得更准。", font=get_font(22), fill=(30, 41, 59))

    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def render_q3_frame(b_idx: int, bp: float, item: Dict[str, Any]) -> np.ndarray:
    img = Image.new("RGB", (W, H), (248, 250, 252))
    dr = ImageDraw.Draw(img, "RGBA")
    draw_header_card(dr, item["badge"], item["title"], item["student"], b_idx)

    # Two side-by-side parabola cards
    specs = [
        ("左图：适中学习率 lr = 0.15（稳步下降）", 48, 946, 0.15, -2.2, (15, 118, 110), (240, 253, 250), 1),
        ("右图：过大学习率 lr = 1.08（越跳越远）", 974, W - 48, 1.08, -0.80, (220, 38, 38), (254, 242, 242), 2),
    ]
    for heading, x0, x1, lr, w0, col, bg, trigger_b in specs:
        active = b_idx == trigger_b
        dr.rounded_rectangle((x0, 238, x1, 836), radius=16, fill=(255, 255, 255), outline=col if active else (203, 213, 225), width=4 if active else 2)
        dr.text((x0 + 28, 260), heading, font=get_font(26), fill=col)

        px0, py0, px1, py1 = x0 + 70, 336, x1 - 48, 760
        w_min, w_max = -2.4, 2.4
        l_min, l_max = 0.0, 5.6

        def tw(wv: float) -> float:
            return px0 + (wv - w_min) / (w_max - w_min) * (px1 - px0)

        def tl(lv: float) -> float:
            return py1 - (lv - l_min) / (l_max - l_min) * (py1 - py0)

        # Axes & grid
        dr.line((px0, py1, px1, py1), fill=(71, 85, 105), width=3)
        dr.line((tw(0.0), py0, tw(0.0), py1), fill=(148, 163, 184), width=2)
        dr.text((tw(0.0) - 70, py1 + 12), "目标谷底 w = 0", font=get_font(19), fill=(71, 85, 105))

        # Parabola L(w) = w^2
        wg = np.linspace(-2.32, 2.32, 120)
        draw_frac = ease_out_cubic(bp) if b_idx == 0 else 1.0
        kn = max(2, int(round(draw_frac * len(wg))))
        poly = [(tw(float(wv)), tl(float(wv * wv))) for wv in wg[:kn]]
        dr.line(poly, fill=(51, 65, 85), width=4)

        # Compute gradient descent path L(w)=w^2 -> w_new = w - lr * 2 * w = (1 - 2*lr) * w
        steps = [w0]
        cur_w = w0
        for _ in range(7 if lr < 0.5 else 6):
            cur_w = cur_w * (1.0 - 2.0 * lr)
            cur_w = max(-2.28, min(2.28, cur_w))
            steps.append(cur_w)

        if b_idx >= trigger_b:
            sp = 1.0 if b_idx > trigger_b else bp
            f_step = sp * (len(steps) - 1)
            si = min(len(steps) - 2, int(f_step))
            frac = ease_in_out_cubic(f_step - si)
            for k in range(si):
                a, b = steps[k], steps[k + 1]
                dr.line((tw(a), tl(a * a), tw(b), tl(b * b)), fill=col, width=4)
                dr.ellipse((tw(a) - 6, tl(a * a) - 6, tw(a) + 6, tl(a * a) + 6), fill=col)
            wa, wb = steps[si], steps[si + 1]
            wc = wa + (wb - wa) * frac
            dr.line((tw(wa), tl(wa * wa), tw(wc), tl(wc * wc)), fill=col, width=5)
            bx, by = tw(wc), tl(wc * wc)
            dr.ellipse((bx - 13, by - 13, bx + 13, by + 13), fill=col, outline=(255, 255, 255), width=3)
            if active:
                draw_laser_dot(dr, bx, by, 0.95)
            dr.rounded_rectangle((x0 + 28, 782, x1 - 28, 822), radius=8, fill=bg)
            status_txt = f"第 {si+1} 步：w = {wc:+.2f}   损失 L = {wc*wc:.2f}" + ("（发散放大）" if lr > 0.5 and sp > 0.6 else ("（靠近谷底）" if lr < 0.5 and sp > 0.6 else ""))
            dr.text((x0 + 48, 790), status_txt, font=get_font(21), fill=col)

    # Bottom rule card
    rb_bg = (239, 246, 255) if b_idx >= 3 else (241, 245, 249)
    rb_ol = (29, 78, 216) if b_idx >= 3 else (203, 213, 225)
    dr.rounded_rectangle((48, 856, W - 48, 962), radius=14, fill=rb_bg, outline=rb_ol, width=4 if b_idx >= 3 else 2)
    dr.text((82, 876), "课堂总结规则：学习率决定每次参数调整的步子大小", font=get_font(25), fill=(29, 78, 216) if b_idx >= 3 else (51, 65, 85))
    dr.text((82, 916), "通常先用较小的学习率确认误差持续下降，再微调速度；步子太大容易反复跨过谷底并越跳越远。", font=get_font(22), fill=(30, 41, 59))

    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def export_editable_pptx(dst: Path, q1_png: Path, q2_png: Path, q3_png: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slides_meta = [
        (q1_png, INTERRUPTIONS[0]),
        (q2_png, INTERRUPTIONS[1]),
        (q3_png, INTERRUPTIONS[2]),
    ]
    for img_p, item in slides_meta:
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        sl.shapes.add_picture(str(img_p), Inches(0), Inches(0), width=Inches(13.333), height=Inches(7.5))
        # Add clean speaker notes carrying full Hydrogen script for teacher reuse
        ns = sl.notes_slide.notes_text_frame
        ns.text = f"学生提问：{item['student']}\n\n讲师回复：\n" + "\n".join(item["teacher_beats"])
    prs.save(str(dst))


def main() -> None:
    t_start = time.time()
    master_y, msr = sf.read(str(MASTER_WAV), dtype="float32")
    if master_y.ndim > 1:
        master_y = master_y.mean(axis=1)
    assert msr == SR, f"Expected 24000 Hz master audio, got {msr}"
    target_rms = active_speech_rms(master_y)
    bed_grain = build_ambient_bed(master_y, target_rms=0.0018)
    chime = make_hand_raise_chime(0.26)
    print(f"[AUDIO] master={len(master_y)/SR:.2f}s target_rms={target_rms:.4f}", flush=True)

    # 1. Run real sandbox code for Q2
    q2_code, q2_rows, q2_mean = run_iq2_sandbox()

    # 2. Synthesize 3 student + 12 teacher beat clips on CosyVoice 3 CPU
    clips = synthesize_all_clips(target_rms)

    # 3. Pre-plan exact frame-aligned timeline (30 fps)
    # Build segments list with exact frame counts so A/V drift is 0.000s
    master_dur = len(master_y) / float(SR)
    anchors = [item["anchor_sec"] for item in INTERRUPTIONS]
    main_spans = [
        (0.0, anchors[0]),
        (anchors[0], anchors[1]),
        (anchors[1], anchors[2]),
        (anchors[2], master_dur),
    ]

    trans_frames = 14  # 0.467s smooth cubic transition
    chime_frames = 10  # 0.33s chime breath
    react_frames = 8   # 0.27s natural listening pause
    beat_gap_frames = 5  # 0.167s natural breath between beats

    def sec_to_frames(s: float) -> int:
        return max(1, int(round(s * FPS)))

    audio_chunks: List[np.ndarray] = []
    timeline_log: List[Dict[str, Any]] = []
    cur_frame = 0

    def append_audio_for_frames(n_fr: int, wav_src: Optional[np.ndarray] = None, offset_s: int = 0) -> None:
        need = int(round((cur_frame + n_fr) * SR / FPS)) - sum(len(c) for c in audio_chunks)
        need = max(1, need)
        bed = sample_ambient(bed_grain, need)
        if wav_src is not None:
            seg = wav_src[offset_s : offset_s + need]
            if len(seg) < need:
                seg = np.pad(seg, (0, need - len(seg)))
            audio_chunks.append(seg + bed * 0.15)
        else:
            audio_chunks.append(bed)

    # Build timeline structure & master audio track simultaneously
    plan_segments: List[Dict[str, Any]] = []
    for m_idx, (t0, t1) in enumerate(main_spans):
        n_m = sec_to_frames(t1 - t0)
        s0 = int(round(t0 * SR))
        s_end = min(len(master_y), int(round(t1 * SR)))
        main_seg = fade_cosine(master_y[s0:s_end], fade_ms=22.0)
        start_f = cur_frame
        append_audio_for_frames(n_m, main_seg, 0)
        cur_frame += n_m
        plan_segments.append({"kind": "main", "t0": t0, "t1": t1, "start_f": start_f, "n_f": n_m})

        if m_idx < len(INTERRUPTIONS):
            item = INTERRUPTIONS[m_idx]
            iid = item["id"]
            i_start_f = cur_frame
            # Chime breath
            chime_pad = np.zeros(int(round(chime_frames * SR / FPS)) + 16, dtype=np.float32)
            chime_pad[: min(len(chime_pad), len(chime))] = chime[: min(len(chime_pad), len(chime))]
            append_audio_for_frames(chime_frames, chime_pad, 0)
            cur_frame += chime_frames

            # Student question
            sw = clips[f"{iid}_student"]["wav"]
            n_st = sec_to_frames(len(sw) / float(SR))
            st_start_f = cur_frame
            append_audio_for_frames(n_st, sw, 0)
            cur_frame += n_st

            # Listening reaction pause
            append_audio_for_frames(react_frames, None)
            cur_frame += react_frames

            # Smooth slide-in transition (0.47s)
            in_start_f = cur_frame
            append_audio_for_frames(trans_frames, None)
            cur_frame += trans_frames

            # 4 Teacher beats
            beats_plan = []
            for bi in range(1, 5):
                bw = clips[f"{iid}_b{bi}"]["wav"]
                n_b = sec_to_frames(len(bw) / float(SR))
                b_start_f = cur_frame
                append_audio_for_frames(n_b, bw, 0)
                cur_frame += n_b
                beats_plan.append({"bi": bi, "start_f": b_start_f, "n_f": n_b, "text": clips[f"{iid}_b{bi}"]["text"]})
                if bi < 4:
                    append_audio_for_frames(beat_gap_frames, None)
                    cur_frame += beat_gap_frames

            # Smooth slide-out transition (0.47s)
            out_start_f = cur_frame
            append_audio_for_frames(trans_frames, None)
            cur_frame += trans_frames

            plan_segments.append({
                "kind": "interrupt",
                "item": item,
                "anchor_sec": t1,
                "start_f": i_start_f,
                "chime_f": chime_frames,
                "st_start_f": st_start_f,
                "st_n_f": n_st,
                "st_wav": sw,
                "react_f": react_frames,
                "in_start_f": in_start_f,
                "trans_f": trans_frames,
                "beats": beats_plan,
                "beat_gap_f": beat_gap_frames,
                "out_start_f": out_start_f,
                "end_f": cur_frame,
            })
            timeline_log.append({
                "id": iid,
                "page": item["page"],
                "anchor_sec": t1,
                "video_start_sec": round(i_start_f / FPS, 2),
                "video_end_sec": round(cur_frame / FPS, 2),
                "duration_sec": round((cur_frame - i_start_f) / FPS, 2),
                "student_sec": round(len(sw) / SR, 2),
                "teacher_sec": round(sum(b["n_f"] for b in beats_plan) / FPS, 2),
                "title": item["title"],
            })

    full_audio_raw = np.concatenate(audio_chunks).astype(np.float32)
    full_audio = mix_bgm_with_ducking(full_audio_raw, target_rms=target_rms, sr=SR)
    full_audio_wav = OUT / "full_lecture_24k.wav"
    sf.write(str(full_audio_wav), full_audio, SR, subtype="PCM_16")
    total_dur = len(full_audio) / float(SR)
    print(f"[TIMELINE] total_frames={cur_frame} total_dur={total_dur:.2f}s (limit 300s)", flush=True)
    assert total_dur < 300.0, f"Exceeded 5 min limit: {total_dur:.2f}s"

    # Export 6 audio transition audit WAVs (2.5s before -> transition -> 4.5s after) AFTER mixing BGM
    for tl in timeline_log:
        iid = tl["id"]
        for tag, center_s in (("in", tl["video_start_sec"]), ("out", tl["video_end_sec"])):
            a0 = max(0, int(round((center_s - 2.5) * SR)))
            a1 = min(len(full_audio), int(round((center_s + 4.5) * SR)))
            sf.write(str(AUDIT_AUDIO_DIR / f"audit_{iid}_{tag}.wav"), full_audio[a0:a1], SR, subtype="PCM_16")

    # 4. Render single continuous 1920x1080 @ 30fps MP4 via FFmpeg pipe
    out_mp4 = OUT / "smartcourse_natural_interruption_ppt_audio_1080p.mp4"
    enc = subprocess.Popen(
        [
            FF, "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
            "-i", str(full_audio_wav), "-map", "0:v:0", "-map", "1:a:0", "-shortest",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )

    cw_cap = cv2.VideoCapture(str(CW_SRC))
    subs = parse_srt(MASTER_SRT)

    def main_sub_at(t_abs: float) -> str:
        for s in subs:
            if s["start"] <= t_abs <= s["end"]:
                return s["text"]
        return ""

    def render_ans_frame(item: Dict[str, Any], b_idx: int, bp: float) -> np.ndarray:
        if item["id"] == "i1":
            return render_q1_frame(b_idx, bp, item)
        elif item["id"] == "i2":
            return render_q2_frame(b_idx, bp, item, q2_code, q2_rows, q2_mean)
        else:
            return render_q3_frame(b_idx, bp, item)

    snaps: Dict[str, np.ndarray] = {}
    last_main_raw: Optional[np.ndarray] = None
    f_global = 0

    for seg in plan_segments:
        if seg["kind"] == "main":
            t0, n_f = seg["t0"], seg["n_f"]
            cw_cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(t0 * FPS)))
            for i in range(n_f):
                ok, fr = cw_cap.read()
                if not ok:
                    fr = last_main_raw.copy() if last_main_raw is not None else np.full((H, W, 3), 248, dtype=np.uint8)
                elif fr.shape[1] != W or fr.shape[0] != H:
                    fr = cv2.resize(fr, (W, H), interpolation=cv2.INTER_AREA)
                last_main_raw = fr.copy()
                t_abs = t0 + i / float(FPS)
                out_fr = draw_subtitle_pill(fr, main_sub_at(t_abs), role="teacher")
                enc.stdin.write(out_fr.tobytes())
                if abs(t_abs - 14.5) < 0.02 and "main_p1" not in snaps:
                    snaps["main_p1"] = out_fr.copy()
                elif abs(t_abs - 46.5) < 0.02 and "main_p2" not in snaps:
                    snaps["main_p2"] = out_fr.copy()
                elif abs(t_abs - 64.5) < 0.02 and "main_p3" not in snaps:
                    snaps["main_p3"] = out_fr.copy()
                elif abs(t_abs - 71.0) < 0.02 and "main_end" not in snaps:
                    snaps["main_end"] = out_fr.copy()
                f_global += 1
        else:
            item = seg["item"]
            iid = item["id"]
            paused_main = last_main_raw.copy()
            # a) Chime breath
            for i in range(seg["chime_f"]):
                fr = overlay_student_banner(paused_main, item["student"], 0.12, (i + 1) / seg["chime_f"] * 0.6, f_global)
                enc.stdin.write(fr.tobytes())
                f_global += 1

            # b) Student speaking with live audio-reactive waveform
            sw = seg["st_wav"]
            n_st = seg["st_n_f"]
            for i in range(n_st):
                s0 = int(round(i * SR / FPS))
                s1 = min(len(sw), int(round((i + 1) * SR / FPS)))
                rms = float(np.sqrt(np.mean(sw[s0:s1] ** 2) + 1e-12)) if s1 > s0 else 0.0
                env_amp = min(1.0, rms / max(0.08, target_rms * 1.45))
                enter_p = min(1.0, 0.6 + (i + 1) / 8.0)
                fr = overlay_student_banner(paused_main, item["student"], env_amp, enter_p, f_global)
                fr = draw_subtitle_pill(fr, item["student"], role="student")
                enc.stdin.write(fr.tobytes())
                if iid == "i1" and i == n_st // 2:
                    snaps["q1_student"] = fr.copy()
                f_global += 1

            # c) Short reaction pause
            for i in range(seg["react_f"]):
                fr = overlay_student_banner(paused_main, item["student"], 0.06, 1.0, f_global)
                enc.stdin.write(fr.tobytes())
                f_global += 1

            # d) Smooth 0.47s slide-in transition
            ans_entry = render_ans_frame(item, 0, 0.0)
            for i in range(seg["trans_f"]):
                fr = blend_transition(paused_main, ans_entry, (i + 1) / seg["trans_f"], mode="enter")
                enc.stdin.write(fr.tobytes())
                f_global += 1

            # e) 4 Teacher beats with progressive animations
            beats = seg["beats"]
            for b_i, bp_info in enumerate(beats):
                nb = bp_info["n_f"]
                txt = bp_info["text"]
                for i in range(nb):
                    bp = (i + 1) / float(max(1, nb))
                    fr = render_ans_frame(item, b_i, bp)
                    fr = draw_subtitle_pill(fr, txt, role="teacher")
                    enc.stdin.write(fr.tobytes())
                    if iid == "i1" and b_i == 2 and i == int(nb * 0.85):
                        snaps["q1_anim"] = fr.copy()
                    if iid == "i2" and b_i == 2 and i == int(nb * 0.85):
                        snaps["q2_anim"] = fr.copy()
                    if iid == "i3" and b_i == 2 and i == int(nb * 0.72):
                        snaps["q3_anim"] = fr.copy()
                    f_global += 1
                if b_i < len(beats) - 1:
                    hold = draw_subtitle_pill(render_ans_frame(item, b_i, 1.0), "", role="teacher")
                    for _ in range(seg["beat_gap_f"]):
                        enc.stdin.write(hold.tobytes())
                        f_global += 1

            # f) Smooth 0.47s slide-out transition back into exact paused main slide
            ans_exit = render_ans_frame(item, 3, 1.0)
            for i in range(seg["trans_f"]):
                fr = blend_transition(ans_exit, paused_main, (i + 1) / seg["trans_f"], mode="exit")
                enc.stdin.write(fr.tobytes())
                if iid == "i3" and i == seg["trans_f"] // 2:
                    snaps["q3_return"] = fr.copy()
                f_global += 1

    cw_cap.release()
    enc.stdin.close()
    rc = enc.wait()
    assert rc == 0, f"FFmpeg exited {rc}"

    # 5. Export final 3-slide editable PPTX
    q1_png = OUT / "q1_final.png"
    q2_png = OUT / "q2_final.png"
    q3_png = OUT / "q3_final.png"
    cv2.imwrite(str(q1_png), render_q1_frame(3, 1.0, INTERRUPTIONS[0]))
    cv2.imwrite(str(q2_png), render_q2_frame(3, 1.0, INTERRUPTIONS[1], q2_code, q2_rows, q2_mean))
    cv2.imwrite(str(q3_png), render_q3_frame(3, 1.0, INTERRUPTIONS[2]))
    pptx_path = OUT / "smartcourse_interruption_answer_slides.pptx"
    export_editable_pptx(pptx_path, q1_png, q2_png, q3_png)

    # 6. Build 9-panel animation & transition audit sheet
    order = [
        ("main_p1", "1. 主课第 1 页 (14.5s)"),
        ("q1_student", "2. Q1 学生提问 + 实时波形"),
        ("q1_anim", "3. Q1 曲线对比动画 (RMSE 27→13.3)"),
        ("main_p2", "4. 主课第 2 页 (46.5s)"),
        ("q2_anim", "5. Q2 Python 矩阵 + 5 套实算表"),
        ("main_p3", "6. 主课第 3 页 (64.5s)"),
        ("q3_anim", "7. Q3 学习率双轨动画 (发散对比)"),
        ("q3_return", "8. Q3 缩放平滑回到主课 (50%)"),
        ("main_end", "9. 主课第 3 页结尾总结 (71.0s)"),
    ]
    tiles = []
    for k, lbl in order:
        raw_t = snaps.get(k, np.full((H, W, 3), 248, dtype=np.uint8))
        sm = cv2.resize(raw_t, (640, 360), interpolation=cv2.INTER_AREA)
        pil_t = Image.fromarray(cv2.cvtColor(sm, cv2.COLOR_BGR2RGB))
        tdr = ImageDraw.Draw(pil_t, "RGBA")
        tdr.rounded_rectangle((10, 10, 380, 46), radius=8, fill=(15, 23, 42, 220))
        tdr.text((22, 16), lbl, font=get_font(20), fill=(248, 250, 252, 255))
        tiles.append(cv2.cvtColor(np.array(pil_t), cv2.COLOR_RGB2BGR))
    sheet = np.vstack([np.hstack(tiles[0:3]), np.hstack(tiles[3:6]), np.hstack(tiles[6:9])])
    sheet_path = OUT / "natural_ppt_lecture_9f.jpg"
    cv2.imwrite(str(sheet_path), sheet, [cv2.IMWRITE_JPEG_QUALITY, 92])

    # 7. ffprobe verification
    ffprobe_bin = str(R_M3 / "bin/ffprobe")
    if not Path(ffprobe_bin).is_file():
        ffprobe_bin = "ffprobe"
    meta = json.loads(subprocess.check_output([
        ffprobe_bin, "-v", "error", "-show_entries", "stream=codec_type,width,height,duration,r_frame_rate",
        "-of", "json", str(out_mp4),
    ], text=True))
    summary = {
        "video_mp4": str(out_mp4),
        "pptx": str(pptx_path),
        "audit_sheet": str(sheet_path),
        "total_frames": f_global,
        "total_duration_sec": round(total_dur, 2),
        "interruptions": timeline_log,
        "ffprobe": meta,
        "elapsed_sec": round(time.time() - t_start, 1),
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
