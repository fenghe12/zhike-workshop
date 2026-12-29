#!/usr/bin/env python3
"""Render the Offline Live-Danmaku 5-Q&A Interactive Lecture Prototype on top of 01_stanax_tech_synced_vidu_1080p24.mp4.

Features per Q&A episode (5 episodes total):
1. Live-stream pop-up danmaku bubble with distinct vector student portrait avatar, pulsing LIVE badge,
   real-time RMS audio equalizer bars, and per-character karaoke pop-zoom (1.38x) synced to student CosyVoice 3 audio.
2. Continuous single-shot Vidu S3 digital human teacher transitioning smoothly from S1 closed-mouth attentive
   listening state -> warm affirming speaking opening bridge (mid-thigh broadcast framing, clean decontaminated matte).
3. Bespoke live animated answer board (P3+, P6+, P7+, P9+, P12+) with native Skia 5+1 Visual Cues
   (card spotlight dimming, multiply highlighter sweep, Apple Pencil underline, hairline frame, end breathing release).
4. Vidu S3 teacher closing transition back into the exact next slide of 01_stanax_tech_synced_vidu_1080p24.mp4.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time
import wave
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import skia as sk

ROOT = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125")
sys.path.insert(0, str(ROOT / "smartcourse_film_proto" / "src"))
sys.path.insert(0, str(ROOT / "dev" / "sync_film"))
sys.path.insert(0, str(ROOT / "live_qa_proto"))

from qa_spec import BASE_VIDEO_PATH, QA_EPISODES
from skia_primitives import (
    arrow,
    box,
    clamp,
    dot,
    draw_bg_animated,
    draw_chrome,
    draw_curved_3d_screen,
    draw_en,
    draw_math,
    draw_subtitle_pill,
    draw_text,
    ease_out_cubic,
    get_font,
    glow,
    grad_paint,
    intro,
    layout_runs,
    line,
    mix,
    paint,
    panel,
    polygon,
    smooth,
    traveling_pulse,
    wrap_text_clean,
)
from skia_visual_cues import (
    draw_skia_apple_pencil_hairline_frame,
    draw_skia_apple_pencil_underline,
    draw_skia_card_spotlights,
    draw_skia_multiply_highlight,
)
from teacher_compositor import TeacherStudioPlayer
from themes import H, THEMES, W, build_theme_backdrop, hex_color

WORK_DIR = ROOT / "live_qa_proto" / "work"
OUT_DIR = ROOT / "live_qa_proto" / "out"
TMP_DIR = WORK_DIR / "tmp"
FPS = 24
SR = 48000


def _read_wav_i16(p: Path) -> np.ndarray:
    with wave.open(str(p), "rb") as wf:
        ch = wf.getnchannels()
        sr = wf.getframerate()
        arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1).astype(np.int16)
    if sr != SR:
        n_out = int(round(len(arr) * SR / sr))
        arr = np.interp(np.linspace(0, len(arr) - 1, n_out), np.arange(len(arr)), arr.astype(np.float32)).astype(np.int16)
    return arr


def _write_wav_i16(p: Path, arr: np.ndarray, sr: int = SR) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as wf:
        wf.setparams((1, 2, sr, 0, "NONE", ""))
        wf.writeframes(arr.astype(np.int16).tobytes())


def _synth_danmaku_chime(sr: int = SR) -> np.ndarray:
    """Crisp, pleasant two-tone glass live-chat pop notification chime (0.28s)."""
    dur = 0.28
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float64) / sr
    sig = np.zeros(n, dtype=np.float64)
    for freq, onset, amp in [(783.99, 0.0, 0.24), (1046.50, 0.065, 0.26), (1567.98, 0.065, 0.09)]:
        dt = np.maximum(0.0, t - onset)
        env = np.where(t >= onset, np.exp(-dt * 18.0) * np.minimum(1.0, dt / 0.008), 0.0)
        sig += amp * env * np.sin(2.0 * math.pi * freq * dt)
    return np.clip(sig * 26000.0, -32767, 32767).astype(np.int16)


def _synth_transition_whoosh(sr: int = SR) -> np.ndarray:
    """Subtle soft harmonic swell (0.22s) when returning to main course."""
    dur = 0.22
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float64) / sr
    env = np.sin(math.pi * t / dur) ** 1.5
    sig = 0.14 * env * (np.sin(2.0 * math.pi * 523.25 * t) + 0.5 * np.sin(2.0 * math.pi * 659.25 * t))
    return np.clip(sig * 24000.0, -32767, 32767).astype(np.int16)


def _extract_frame_rgba(video_path: Path, t_sec: float) -> np.ndarray:
    """Extract a crisp 1920x1080 RGBA frame right before interruption point from base lecture video."""
    out_png = TMP_DIR / f"ctx_{int(round(t_sec * 10))}.png"
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{max(0.0, t_sec - 0.65):.3f}",
            "-i", str(video_path),
            "-frames:v", "1",
            str(out_png),
        ],
        check=True,
    )
    bgr = cv2.imread(str(out_png), cv2.IMREAD_COLOR)
    if bgr is None:
        return np.zeros((H, W, 4), dtype=np.uint8)
    if bgr.shape[1] != W or bgr.shape[0] != H:
        bgr = cv2.resize(bgr, (W, H), interpolation=cv2.INTER_AREA)
    rgba = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGBA)
    rgba[:, :, 3] = 255
    return np.ascontiguousarray(rgba)


def _spring_overshoot(u: float) -> float:
    """Lively live-stream spring pop-in easing with gentle 6% bounce."""
    x = clamp(u)
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    c1 = 1.65
    c3 = c1 + 1.0
    return 1.0 + c3 * ((x - 1.0) ** 3) + c1 * ((x - 1.0) ** 2)


# ---------------------------------------------------------------------------
# Vector Student Portrait Avatar + Live Danmaku Bubble with Karaoke Pop-Zoom
# ---------------------------------------------------------------------------

def draw_student_avatar(
    canvas: sk.Canvas,
    cx: float,
    cy: float,
    r: float,
    student: dict[str, Any],
    speaking_level: float,
    gt: float,
    alpha: float = 1.0,
) -> None:
    """Draw a crisp stylized circular university student portrait avatar with live speaking aura."""
    if alpha <= 0.02:
        return
    acc = student["accent"]
    # Animated speaking ripple rings
    if speaking_level > 0.08:
        pulse_r = r + 6.0 + speaking_level * 14.0 + 3.0 * math.sin(gt * 9.0)
        dot(canvas, cx, cy, pulse_r, acc, 0.22 * speaking_level * alpha)
        dot(canvas, cx, cy, r + 4.0 + speaking_level * 6.0, acc, 0.45 * alpha, stroke=2.4)

    # Outer accent border ring
    dot(canvas, cx, cy, r + 3.0, acc, 0.92 * alpha)
    dot(canvas, cx, cy, r, student["avatar_bg"], alpha)

    # Clip interior bust cleanly to circle
    canvas.save()
    clip_p = sk.Path()
    clip_p.addCircle(cx, cy, r - 1.5)
    canvas.clipPath(clip_p, doAntiAlias=True)

    # Soft backdrop gradient inside avatar
    canvas.drawCircle(cx, cy, r, grad_paint(cx, cy - r, cx, cy + r, [student["avatar_bg"], "#0B162C"], alpha))

    # Shoulders & hoodie/shirt
    shirt_p = sk.Path()
    shirt_p.addOval(sk.Rect.MakeXYWH(cx - r * 0.82, cy + r * 0.30, r * 1.64, r * 1.10))
    canvas.drawPath(shirt_p, paint(student["shirt"], alpha))
    # White collar V-accent
    polygon(canvas, [(cx - r * 0.22, cy + r * 0.30), (cx + r * 0.22, cy + r * 0.30), (cx, cy + r * 0.56)], "#F8FAFC", 0.90 * alpha)

    # Back hair for female students
    is_female = student.get("gender") == "female"
    hair_col = student["hair"]
    if is_female:
        canvas.drawOval(sk.Rect.MakeXYWH(cx - r * 0.48, cy - r * 0.58, r * 0.96, r * 1.05), paint(hair_col, alpha))

    # Neck & head
    box(canvas, cx - r * 0.14, cy + r * 0.14, r * 0.28, r * 0.28, 6, "#F3C7A8", alpha)
    canvas.drawOval(sk.Rect.MakeXYWH(cx - r * 0.35, cy - r * 0.46, r * 0.70, r * 0.76), paint("#FAD8BE", alpha))

    # Front hair crown & bangs
    hair_top = sk.Path()
    hair_top.addArc(sk.Rect.MakeXYWH(cx - r * 0.38, cy - r * 0.54, r * 0.76, r * 0.62), 185, 170)
    hair_top.close()
    canvas.drawPath(hair_top, paint(hair_col, alpha))
    if is_female:
        # Soft side bangs
        canvas.drawOval(sk.Rect.MakeXYWH(cx - r * 0.39, cy - r * 0.35, r * 0.16, r * 0.48), paint(hair_col, alpha))
        canvas.drawOval(sk.Rect.MakeXYWH(cx + r * 0.23, cy - r * 0.35, r * 0.16, r * 0.48), paint(hair_col, alpha))
    else:
        # Short tapered bangs
        polygon(canvas, [(cx - r * 0.34, cy - r * 0.24), (cx - r * 0.08, cy - r * 0.44), (cx + r * 0.34, cy - r * 0.22), (cx + r * 0.28, cy - r * 0.48), (cx - r * 0.26, cy - r * 0.48)], hair_col, alpha)

    # Eyes (friendly slight blink)
    eye_y = cy - r * 0.08
    blink = 1.0 if ((gt % 3.8) > 0.12) else 0.18
    for dx in (-r * 0.14, r * 0.14):
        canvas.drawOval(sk.Rect.MakeXYWH(cx + dx - 3.6, eye_y - 3.6 * blink, 7.2, max(1.5, 7.2 * blink)), paint("#1E293B", alpha))

    # Glasses if enabled
    if student.get("glasses"):
        g_pt = paint("#E2E8F0", 0.92 * alpha, stroke=2.0)
        canvas.drawRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(cx - r * 0.28, eye_y - 9, r * 0.24, 18), 5, 5), g_pt)
        canvas.drawRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(cx + r * 0.04, eye_y - 9, r * 0.24, 18), 5, 5), g_pt)
        line(canvas, cx - r * 0.04, eye_y, cx + r * 0.04, eye_y, "#E2E8F0", 0.92 * alpha, 2.0)

    # Mouth animates gently with speaking_level!
    mouth_y = cy + r * 0.14
    if speaking_level > 0.12:
        mh = 3.0 + speaking_level * 7.5
        canvas.drawOval(sk.Rect.MakeXYWH(cx - 7.5, mouth_y - mh * 0.45, 15.0, mh), paint("#C2415A", alpha))
    else:
        arc_p = sk.Path()
        arc_p.addArc(sk.Rect.MakeXYWH(cx - 9, mouth_y - 6, 18, 12), 20, 140)
        canvas.drawPath(arc_p, paint("#A14C56", alpha, stroke=2.3))

    canvas.restore()

    # Live corner dot
    dot(canvas, cx + r * 0.72, cy + r * 0.72, 10.0, "#020B18", alpha)
    dot(canvas, cx + r * 0.72, cy + r * 0.72, 6.5, "#EF4444" if speaking_level > 0.05 else "#22C55E", alpha)


def _layout_danmaku_chars(
    chars: list[dict[str, Any]],
    max_w: float,
    base_sz: float = 34.0,
) -> list[list[dict[str, Any]]]:
    """Wrap character list into clean balanced lines keeping English/code words intact and tracking x offsets."""
    lines_out: list[list[dict[str, Any]]] = []
    no_start = set("，。、；：！？）》】”’,.!?;:)]}")
    cur_line: list[dict[str, Any]] = []
    cur_w = 0.0

    # Group contiguous ASCII word characters so English identifiers like `clickAction()` don't wrap mid-word
    groups: list[list[dict[str, Any]]] = []
    i = 0
    while i < len(chars):
        ch = chars[i]["ch"]
        if ch.isascii() and (ch.isalnum() or ch in "_.()"):
            grp = [chars[i]]
            i += 1
            while i < len(chars) and chars[i]["ch"].isascii() and (chars[i]["ch"].isalnum() or chars[i]["ch"] in "_.()"):
                grp.append(chars[i])
                i += 1
            groups.append(grp)
        else:
            groups.append([chars[i]])
            i += 1

    def _measure_char(c: str) -> float:
        _, w = layout_runs(c, base_sz, True, "PingFang SC")
        return max(w, base_sz * 0.28)

    for grp in groups:
        gw = sum(_measure_char(item["ch"]) for item in grp)
        first_c = grp[0]["ch"]
        if cur_line and (cur_w + gw > max_w) and not (len(grp) == 1 and first_c in no_start):
            lines_out.append(cur_line)
            cur_line = []
            cur_w = 0.0
        for item in grp:
            cw = _measure_char(item["ch"])
            cur_line.append({**item, "x_off": cur_w, "w": cw})
            cur_w += cw
    if cur_line:
        lines_out.append(cur_line)
    return lines_out


def draw_live_danmaku_bubble(
    canvas: sk.Canvas,
    theme: Theme,
    ep: dict[str, Any],
    char_info: dict[str, Any],
    t_phase: float,
    listen_dur: float,
    gt: float,
) -> None:
    """Draw the live-stream pop-up danmaku bubble with student avatar, live RMS bars, and per-character zoom-pop!"""
    student = ep["student"]
    acc = student["accent"]

    # Spring pop-in at [0.05..0.52], stay bold during student speech, then smoothly dock/shrink into top-left pinned pill during teacher opening!
    pop_u = _spring_overshoot((t_phase - 0.05) / 0.45)
    dock_u = smooth((t_phase - (listen_dur - 0.15)) / 0.55)

    if pop_u <= 0.01:
        return

    # RMS level for student speaking equalizer
    fi = int(round((t_phase - 0.45) * FPS))
    rms_arr = char_info["rms_24fps"]
    spk_lvl = rms_arr[fi] if (0 <= fi < len(rms_arr)) else 0.0

    if dock_u >= 0.99:
        # Compact pinned live-question bar while teacher gives warm opening response
        px, py, pw, ph = 92.0, 178.0, 1118.0, 82.0
        box(canvas, px, py + 4, pw, ph, 18, "#020B18", 0.50)
        box(canvas, px, py, pw, ph, 18, "#08172E", 0.92)
        box(canvas, px, py, pw, ph, 18, acc, 0.72, 2.0)
        draw_student_avatar(canvas, px + 42, py + ph * 0.5, 25.0, student, 0.0, gt, 1.0)
        box(canvas, px + 78, py + 15, 128, 26, 13, acc, 0.22)
        draw_text(canvas, f"{student['name']} · 实时提问", px + 142, py + 33, 15.5, acc, True, align=0.5)
        draw_text(canvas, ep["question_text"], px + 80, py + 66, 22.5, "#F8FAFC", True, align=0.0, maxw=pw - 102)
        return

    # Interpolate from full hero live-danmaku overlay -> compact top dock during transition
    bx = mix(84.0, 92.0, dock_u)
    by = mix(512.0, 178.0, dock_u)
    bw = mix(1148.0, 1118.0, dock_u)
    bh = mix(320.0, 82.0, dock_u)
    fade_full = 1.0 - dock_u

    canvas.save()
    cx_pop = bx + bw * 0.5
    cy_pop = by + bh * 0.5
    sc_pop = mix(0.82, 1.0, pop_u)
    dy_pop = (1.0 - pop_u) * 58.0
    canvas.translate(cx_pop, cy_pop + dy_pop)
    canvas.scale(sc_pop, sc_pop)
    canvas.translate(-cx_pop, -cy_pop)

    if fade_full > 0.05:
        # Avatar column on the left
        av_cx = bx + 78.0
        av_cy = by + 104.0
        draw_student_avatar(canvas, av_cx, av_cy, 58.0, student, spk_lvl, gt, fade_full)

        # Student name & live equalizer pill right underneath avatar
        box(canvas, bx + 12, by + 178, 132, 34, 17, "#071429", 0.92 * fade_full)
        box(canvas, bx + 12, by + 178, 132, 34, 17, acc, 0.72 * fade_full, 1.6)
        draw_text(canvas, f"同学 · {student['name']}", av_cx, by + 201, 18.5, "#FFFFFF", True, align=0.5, a=fade_full)

        # 7-bar dancing live audio equalizer
        eq_x0 = bx + 28.0
        eq_cy = by + 244.0
        for bi in range(7):
            wave_f = 0.45 + 0.55 * abs(math.sin(gt * 11.5 + bi * 0.85))
            bar_h = max(6.0, (6.0 + 34.0 * spk_lvl * wave_f))
            box(canvas, eq_x0 + bi * 15.0, eq_cy - bar_h * 0.5, 8.5, bar_h, 4.2, acc, (0.35 + 0.65 * spk_lvl) * fade_full)

        # Glassmorphic Live-Stream Dialog Bubble on the right of avatar
        dx = bx + 168.0
        dy = by + 8.0
        dw = bw - 168.0
        dh = bh - 16.0

        # Ambient glow + drop shadow
        box(canvas, dx + 6, dy + 12, dw, dh, 26, "#010712", 0.58 * fade_full)
        box(canvas, dx, dy, dw, dh, 26, grad_paint(dx, dy, dx + dw, dy + dh, ["#0A1C3A", "#07142A"], 0.95 * fade_full))
        # Subtle neon rim + top sheen
        box(canvas, dx, dy, dw, dh, 26, acc, 0.85 * fade_full, 2.6)
        box(canvas, dx + 22, dy + 3, dw - 44, 3.0, 1.5, acc, 0.65 * fade_full)

        # Speech bubble left pointer triangle aiming straight at student avatar
        ptr = [(dx + 2, by + 88), (dx - 20, by + 104), (dx + 2, by + 120)]
        polygon(canvas, ptr, "#0A1C3A", 0.95 * fade_full)
        line(canvas, dx, by + 88, dx - 20, by + 104, acc, 0.85 * fade_full, 2.4)
        line(canvas, dx - 20, by + 104, dx, by + 120, acc, 0.85 * fade_full, 2.4)

        # Bubble header: pulsing LIVE badge + student department + episode tag
        live_pulse = 0.65 + 0.35 * math.sin(gt * 7.5)
        box(canvas, dx + 28, dy + 22, 168, 34, 17, "#EF4444", 0.20 * fade_full)
        box(canvas, dx + 28, dy + 22, 168, 34, 17, "#F87171", 0.80 * fade_full, 1.4)
        dot(canvas, dx + 48, dy + 39, 5.5, "#F87171", live_pulse * fade_full)
        draw_text(canvas, "LIVE 弹幕提问", dx + 120, dy + 45, 17.5, "#FCA5A5", True, align=0.5, a=fade_full)

        draw_text(canvas, student["tag"], dx + 214, dy + 45, 18.0, theme.ice, False, align=0.0, a=0.86 * fade_full)
        box(canvas, dx + dw - 196, dy + 22, 168, 34, 17, theme.accent, 0.16 * fade_full)
        draw_text(canvas, ep["badge"], dx + dw - 112, dy + 45, 17.0, theme.accent, True, align=0.5, a=fade_full)

        line(canvas, dx + 28, dy + 68, dx + dw - 28, dy + 68, theme.ice, 0.18 * fade_full, 1.2)

        # PER-CHARACTER KARAOKE POP-SCALE TEXT!
        base_sz = 35.0
        text_x0 = dx + 34.0
        text_y0 = dy + 128.0
        line_h = 64.0
        wrapped_lines = _layout_danmaku_chars(char_info["chars"], max_w=dw - 74.0, base_sz=base_sz)

        for li, line_chars in enumerate(wrapped_lines[:3]):
            ly = text_y0 + li * line_h
            for item in line_chars:
                ch = item["ch"]
                cx_ch = text_x0 + item["x_off"] + item["w"] * 0.5
                t0_c = item["start_s"]
                t1_c = item["end_s"]
                mid_c = 0.5 * (t0_c + t1_c)
                half_w = max(0.11, 0.5 * (t1_c - t0_c) + 0.065)

                # Smooth bell-shaped pop zoom right when the student's voice speaks this exact character!
                dist = abs(t_phase - mid_c)
                if dist < half_w and not item["is_punct"]:
                    pop_k = math.cos((dist / half_w) * math.pi * 0.5) ** 1.4
                else:
                    pop_k = 0.0

                spoken_done = t_phase >= t0_c
                scale_ch = 1.0 + 0.38 * pop_k if spoken_done else 0.96
                lift_y = -7.0 * pop_k

                if pop_k > 0.12:
                    # Radiant golden-accent glow directly behind currently magnified character
                    glow(canvas, cx_ch, ly - base_sz * 0.30 + lift_y, 26.0 * scale_ch, "#FACC15", 0.34 * pop_k * fade_full)
                    glow(canvas, cx_ch, ly - base_sz * 0.30 + lift_y, 18.0 * scale_ch, acc, 0.38 * pop_k * fade_full)
                    ch_col = "#FEF08A" if pop_k > 0.52 else "#FFFFFF"
                elif spoken_done:
                    ch_col = "#F8FAFC"
                else:
                    ch_col = "#8DA2BE"

                canvas.save()
                canvas.translate(cx_ch, ly + lift_y)
                canvas.scale(scale_ch, scale_ch)
                runs_d, rw = layout_runs(ch, base_sz, True, "PingFang SC")
                pt = paint(ch_col, fade_full)
                for seg, font, xx in runs_d:
                    canvas.drawString(seg, xx - rw * 0.5, 0.0, font, pt)
                canvas.restore()

        # Reading progress bar along bottom of dialog bubble
        sp_s = char_info["speech_start_s"]
        sp_e = char_info["speech_end_s"]
        read_prog = clamp((t_phase - sp_s) / max(0.2, sp_e - sp_s))
        bar_x = dx + 34.0
        bar_w = dw - 68.0
        bar_y = dy + dh - 20.0
        line(canvas, bar_x, bar_y, bar_x + bar_w, bar_y, theme.ice, 0.16 * fade_full, 3.0)
        if read_prog > 0.01:
            line(canvas, bar_x, bar_y, bar_x + bar_w * read_prog, bar_y, acc, 0.92 * fade_full, 4.0)

    canvas.restore()


# ---------------------------------------------------------------------------
# 5 Bespoke Animated Dynamic Answer Boards + Native Skia 5+1 Visual Cues
# ---------------------------------------------------------------------------

def _draw_qa_board_header(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float) -> None:
    """Crisp top question context bar + answer headline on full-screen dynamic answer board."""
    a = intro(t, 0.0, 0.35)
    student = ep["student"]
    acc = student["accent"]
    # Compact pinned student question banner
    box(canvas, 96, 138, 1728, 56, 14, "#08172E", 0.88 * a)
    box(canvas, 96, 138, 1728, 56, 14, acc, 0.55 * a, 1.5)
    box(canvas, 110, 150, 148, 32, 16, acc, 0.22 * a)
    draw_text(canvas, f"{student['name']} · 提问", 184, 172, 17.5, acc, True, align=0.5, a=a)
    draw_text(canvas, ep["question_text"], 276, 173, 21.5, theme.ice, False, align=0.0, a=0.95 * a, maxw=1520)
    # Answer board title
    draw_math(canvas, ep["topic_title"], 96, 246, sz=40.0, c=theme.white, bold=True, align=0.0, a=a, maxw=1728)


def _compute_5plus1_weights(t: float, beat_times: list[tuple[float, float]], dur: float) -> tuple[list[float], float, int, float]:
    """Compute Stage 1 reveal -> Stage 2 active beat focus -> Stage 3 0.60s smooth breathing release."""
    rel_start = max(0.5, dur - 0.62)
    release_u = clamp((t - rel_start) / 0.56)
    outer_alpha = 1.0 - smooth(release_u)

    active_idx = -1
    cue_prog = 0.0
    for bi, (bs, be) in enumerate(beat_times):
        if bs <= t <= be + 0.15:
            active_idx = bi
            cue_prog = clamp((t - (bs + 0.25)) / 0.32)
            break

    w_left = 1.0 if active_idx in (0, -1) else 0.0
    w_right = 1.0 if active_idx in (1, -1) else 0.0
    if active_idx == -1:
        outer_alpha = 0.0
    return [w_left, w_right], outer_alpha, active_idx, cue_prog


def render_dynamic_answer_board(
    canvas: sk.Canvas,
    theme: Theme,
    ep: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
) -> None:
    """Render one of the 5 bespoke live-animated dynamic answer boards with native Skia 5+1 Visual Cues."""
    _draw_qa_board_header(canvas, theme, ep, t)
    qid = ep["id"]
    b0_s, b0_e = beat_times[0]
    b1_s, b1_e = beat_times[1] if len(beat_times) > 1 else (b0_e, dur)

    a_left = intro(t, max(0.0, b0_s - 0.05), 0.35)
    a_right = intro(t, max(0.0, b1_s - 0.08), 0.35)

    # Two balanced side-by-side interactive cards: (96, 276, 834, 622) & (990, 276, 834, 622)
    L_RECT = (96.0, 276.0, 834.0, 622.0)
    R_RECT = (990.0, 276.0, 834.0, 622.0)
    lx, ly, lw, lh = L_RECT
    rx, ry, rw, rh = R_RECT

    weights, outer_alpha, act_idx, cue_prog = _compute_5plus1_weights(t, beat_times, dur)
    l_cue_rect: tuple[float, float, float, float] = (lx + 32, ly + lh - 76, lw - 64, 48)
    r_cue_rect: tuple[float, float, float, float] = (rx + 32, ry + rh - 76, rw - 64, 48)

    # ---- LEFT CARD ----
    if a_left > 0.01:
        panel(canvas, lx, ly, lw, lh, theme, r=22.0, light=False, active=(act_idx == 0), a=a_left)
        box(canvas, lx, ly, lw, lh, 22.0, "#F87171", (0.85 if act_idx == 0 else 0.35) * a_left, 2.4)
    # ---- RIGHT CARD ----
    if a_right > 0.01:
        panel(canvas, rx, ry, rw, rh, theme, r=22.0, light=False, active=(act_idx == 1), a=a_right)
        box(canvas, rx, ry, rw, rh, 22.0, "#34D399", (0.85 if act_idx == 1 else 0.35) * a_right, 2.4)

    # Dispatch bespoke animated visual for each Q&A episode!
    if qid == "q1":
        # Q1: Busy-Wait Sequential Polling Loop vs Event-Driven Idle-Sleep Callback
        if a_left > 0.01:
            box(canvas, lx + 28, ly + 24, 240, 36, 18, "#EF4444", 0.18 * a_left)
            draw_text(canvas, "反例 · 传统顺序轮询", lx + 148, ly + 49, 20, "#FCA5A5", True, align=0.5, a=a_left)
            # Code snippet box
            box(canvas, lx + 32, ly + 82, lw - 64, 152, 14, "#051020", 0.90 * a_left)
            code_l = ["while (true) {", "    if (mouseClicked()) { handle(); }", "    // 永不休眠：每秒空转数千万次", "}"]
            for ci, cl in enumerate(code_l):
                draw_en(canvas, cl, lx + 52, ly + 118 + ci * 32, 22, "#FCA5A5" if ci == 0 else "#E2E8F0", a_left)
            # Spinning busy-wait wheel & 100% red CPU meter
            cx_w, cy_w = lx + 220, ly + 374
            dot(canvas, cx_w, cy_w, 72, "#EF4444", 0.14 * a_left)
            dot(canvas, cx_w, cy_w, 72, "#F87171", 0.65 * a_left, stroke=3.0)
            ang = t * 6.5
            for k in range(3):
                aa = ang + k * (2.0 * math.pi / 3.0)
                dot(canvas, cx_w + 56 * math.cos(aa), cy_w + 56 * math.sin(aa), 8.5, "#F87171", a_left)
            draw_text(canvas, "死循环空转", cx_w, cy_w + 8, 22, "#FECACA", True, align=0.5, a=a_left)
            # CPU meter bar
            draw_text(canvas, "CPU 处理器占用", lx + 355, ly + 336, 22, theme.ice, True, align=0.0, a=a_left)
            box(canvas, lx + 355, ly + 356, 420, 44, 12, "#0B1930", a_left)
            jit = 0.96 + 0.04 * math.sin(t * 14.0)
            box(canvas, lx + 355, ly + 356, 420 * jit, 44, 12, "#EF4444", 0.90 * a_left)
            draw_text(canvas, "99.8% 满载卡顿", lx + 565, ly + 386, 22, "#FFFFFF", True, align=0.5, a=a_left)
            draw_text(canvas, "界面消息队列阻塞，窗口无响应", lx + 355, ly + 440, 20, "#FCA5A5", False, align=0.0, a=a_left)
            box(canvas, *l_cue_rect, 12, "#F87171", 0.16 * a_left)
            draw_text(canvas, ep["answer_beats"][0]["highlight_text"], lx + lw * 0.5, l_cue_rect[1] + 32, 23, "#FECACA", True, align=0.5, a=a_left)

        if a_right > 0.01:
            box(canvas, rx + 28, ry + 24, 240, 36, 18, "#10B981", 0.20 * a_right)
            draw_text(canvas, "正解 · 事件驱动循环", rx + 148, ry + 49, 20, "#6EE7B7", True, align=0.5, a=a_right)
            # 3-node event cycle
            nodes = [(rx + 145, ry + 185, "空闲休眠", "CPU 0.2%"), (rx + 420, ry + 185, "鼠标事件", "click(x,y)"), (rx + 695, ry + 185, "派发回调", "clickAction")]
            cycle_u = (t - b1_s) % 3.2
            active_n = 0 if cycle_u < 1.2 else (1 if cycle_u < 2.0 else 2)
            for ni, (nx, ny, nt, ns) in enumerate(nodes):
                is_cur = (ni == active_n)
                box(canvas, nx - 104, ny - 54, 208, 108, 16, "#061A2C", 0.94 * a_right)
                box(canvas, nx - 104, ny - 54, 208, 108, 16, "#34D399" if is_cur else theme.accent, (0.95 if is_cur else 0.32) * a_right, 2.8 if is_cur else 1.5)
                if is_cur:
                    glow(canvas, nx, ny, 78, "#34D399", 0.22 * a_right)
                draw_text(canvas, nt, nx, ny - 6, 23, "#FFFFFF", True, align=0.5, a=a_right)
                draw_en(canvas, ns, nx, ny + 30, 18, "#6EE7B7" if is_cur else theme.ice, a_right, align=0.5)
            arrow(canvas, rx + 252, ry + 185, rx + 312, ry + 185, 1.0, theme.accent, w=3.0, a=a_right)
            arrow(canvas, rx + 528, ry + 185, rx + 588, ry + 185, 1.0, theme.accent, w=3.0, a=a_right)
            if active_n == 1:
                traveling_pulse(canvas, rx + 252, ry + 185, rx + 312, ry + 185, (cycle_u - 1.2) / 0.8, "#34D399", speed=1.0, a=a_right)
            elif active_n == 2:
                traveling_pulse(canvas, rx + 528, ry + 185, rx + 588, ry + 185, (cycle_u - 2.0) / 1.2, "#34D399", speed=1.0, a=a_right)
            # CPU meter green calm
            draw_text(canvas, "CPU 处理器占用", rx + 56, ry + 336, 22, theme.ice, True, align=0.0, a=a_right)
            box(canvas, rx + 56, ry + 356, 720, 44, 12, "#0B1930", a_right)
            load_w = 18.0 if active_n == 0 else (165.0 if active_n == 1 else 240.0)
            box(canvas, rx + 56, ry + 356, load_w, 44, 12, "#10B981", 0.92 * a_right)
            status_lbl = "0.2% 节能休眠（绝不卡死）" if active_n == 0 else "毫秒级瞬时唤醒执行回调"
            draw_text(canvas, status_lbl, rx + 420, ry + 386, 22, "#D1FAE5", True, align=0.5, a=a_right)
            draw_text(canvas, "执行完回调后立即自动回到休眠态，窗口始终流畅响应", rx + 56, ry + 440, 20, "#6EE7B7", False, align=0.0, a=a_right)
            box(canvas, *r_cue_rect, 12, "#34D399", 0.16 * a_right)
            draw_text(canvas, ep["answer_beats"][1]["highlight_text"], rx + rw * 0.5, r_cue_rect[1] + 32, 23, "#A7F3D0", True, align=0.5, a=a_right)

    elif qid == "q2":
        # Q2: Call Stack Pop vs Heap Closure Environment retaining gw
        if a_left > 0.01:
            box(canvas, lx + 28, ly + 24, 290, 36, 18, "#F87171", 0.18 * a_left)
            draw_text(canvas, "Call Stack · 调用栈帧弹出", lx + 173, ly + 49, 20, "#FCA5A5", True, align=0.5, a=a_left)
            pop_phase = smooth(clamp((t - (b0_s + 1.2)) / 1.4))
            # Stack container
            box(canvas, lx + 80, ly + 100, lw - 160, 390, 16, "#061124", 0.90 * a_left)
            box(canvas, lx + 80, ly + 100, lw - 160, 390, 16, theme.ice, 0.25 * a_left, 1.5)
            # Bottom global frame
            box(canvas, lx + 112, ly + 378, lw - 224, 86, 12, "#13294B", a_left)
            draw_en(canvas, "Global Execution Context", lx + lw * 0.5, ly + 428, 22, theme.ice, a_left, align=0.5)
            # DrawDots() frame floating UP and fading out as POPPED
            fy = ly + 210 - 92 * pop_phase
            fa = a_left * (1.0 - 0.62 * pop_phase)
            box(canvas, lx + 112, fy, lw - 224, 134, 14, "#2D1824", fa)
            box(canvas, lx + 112, fy, lw - 224, 134, 14, "#F87171", 0.85 * fa, 2.2)
            draw_en(canvas, "DrawDots() Stack Frame", lx + 140, fy + 44, 23, "#FECACA", fa)
            draw_en(canvas, "tempCount = 0  ->  [回收销毁]", lx + 140, fy + 84, 20, "#FCA5A5", fa)
            draw_en(canvas, "gw  -->  已迁入堆区闭包!", lx + 140, fy + 116, 20, "#FDE047", fa)
            if pop_phase > 0.35:
                draw_text(canvas, "↑ 栈帧已弹出", lx + lw * 0.5, ly + 132, 20, "#F87171", True, align=0.5, a=a_left * pop_phase)
            box(canvas, *l_cue_rect, 12, "#F87171", 0.16 * a_left)
            draw_text(canvas, ep["answer_beats"][0]["highlight_text"], lx + lw * 0.5, l_cue_rect[1] + 32, 23, "#FECACA", True, align=0.5, a=a_left)

        if a_right > 0.01:
            box(canvas, rx + 28, ry + 24, 310, 36, 18, "#34D399", 0.20 * a_right)
            draw_text(canvas, "Heap · 闭包词法环境常驻", rx + 183, ry + 49, 20, "#6EE7B7", True, align=0.5, a=a_right)
            # Function object card (top)
            box(canvas, rx + 64, ry + 96, rw - 128, 128, 16, "#09213B", a_right)
            box(canvas, rx + 64, ry + 96, rw - 128, 128, 16, theme.accent, 0.85 * a_right, 2.4)
            draw_en(canvas, "Function: clickAction(e)", rx + 96, ry + 140, 24, "#FFFFFF", a_right)
            draw_en(canvas, "[[Environment]]  ==>  Heap Closure #0x7A", rx + 96, ry + 184, 21, "#FDE047", a_right)
            # Golden tether arrow with live traveling pulse
            arrow(canvas, rx + rw * 0.5, ry + 228, rx + rw * 0.5, ry + 318, 1.0, "#FACC15", w=3.6, a=a_right)
            traveling_pulse(canvas, rx + rw * 0.5, ry + 228, rx + rw * 0.5, ry + 318, t, "#FACC15", speed=0.85, a=a_right)
            # Heap Closure Environment box (bottom)
            box(canvas, rx + 64, ry + 324, rw - 128, 168, 16, "#0A2826", a_right)
            box(canvas, rx + 64, ry + 324, rw - 128, 168, 16, "#34D399", 0.90 * a_right, 2.6)
            glow(canvas, rx + rw * 0.5, ry + 408, 110, "#34D399", 0.14 * a_right)
            draw_en(canvas, "Closure Heap Frame #0x7A (Alive!)", rx + 96, ry + 368, 23, "#6EE7B7", a_right)
            draw_en(canvas, "gw : GWindow(500 x 300)  [受引用保护]", rx + 96, ry + 414, 22, "#FFFFFF", a_right)
            draw_text(canvas, "只要监听器还在，垃圾回收器就不会释放 gw", rx + 96, ry + 462, 20, "#A7F3D0", False, align=0.0, a=a_right)
            box(canvas, *r_cue_rect, 12, "#34D399", 0.16 * a_right)
            draw_text(canvas, ep["answer_beats"][1]["highlight_text"], rx + rw * 0.5, r_cue_rect[1] + 32, 23, "#A7F3D0", True, align=0.5, a=a_right)

    elif qid == "q3":
        # Q3: Missing gw.add(dot) vs 3 clicks with gw.add(dot)
        if a_left > 0.01:
            box(canvas, lx + 28, ly + 24, 290, 36, 18, "#F87171", 0.18 * a_left)
            draw_text(canvas, "情况 A · 漏写 gw.add(dot)", lx + 173, ly + 49, 20, "#FCA5A5", True, align=0.5, a=a_left)
            # Code strip
            box(canvas, lx + 32, ly + 78, lw - 64, 108, 14, "#051020", 0.90 * a_left)
            draw_en(canvas, "let dot = GOval(x - r, y - r, 2*r, 2*r);", lx + 52, ly + 116, 20, "#E2E8F0", a_left)
            draw_en(canvas, "// 漏写了 gw.add(dot);  <-- 未挂入显示列表", lx + 52, ly + 158, 20, "#FCA5A5", a_left)
            # Blank GWindow canvas + floating orphan dot outside
            box(canvas, lx + 42, ly + 212, 460, 276, 14, "#F8FAFC", a_left)
            box(canvas, lx + 42, ly + 212, 460, 34, 10, "#CBD5E1", a_left)
            draw_en(canvas, "GWindow (Blank Canvas)", lx + 64, ly + 236, 16, "#334155", a_left)
            draw_text(canvas, "画布始终空白", lx + 272, ly + 372, 26, "#94A3B8", True, align=0.5, a=a_left)
            # Orphan heap area
            box(canvas, lx + 536, ly + 248, 260, 206, 16, "#1E1B2E", a_left)
            box(canvas, lx + 536, ly + 248, 260, 206, 16, "#F87171", 0.65 * a_left, 2.0)
            draw_text(canvas, "孤立堆对象", lx + 666, ly + 286, 20, "#FCA5A5", True, align=0.5, a=a_left)
            bob = 8.0 * math.sin(t * 3.5)
            dot(canvas, lx + 666, ly + 362 + bob, 24, "#38BDF8", 0.85 * a_left)
            draw_text(canvas, "未加入窗口列表", lx + 666, ly + 428, 18, "#E2E8F0", False, align=0.5, a=a_left)
            box(canvas, *l_cue_rect, 12, "#F87171", 0.16 * a_left)
            draw_text(canvas, ep["answer_beats"][0]["highlight_text"], lx + lw * 0.5, l_cue_rect[1] + 32, 23, "#FECACA", True, align=0.5, a=a_left)

        if a_right > 0.01:
            box(canvas, rx + 28, ry + 24, 330, 36, 18, "#34D399", 0.20 * a_right)
            draw_text(canvas, "情况 B · 连续 3 次点击 + gw.add", rx + 193, ry + 49, 20, "#6EE7B7", True, align=0.5, a=a_right)
            box(canvas, rx + 32, ry + 78, rw - 64, 108, 14, "#051020", 0.90 * a_right)
            draw_en(canvas, "let dot = GOval(x - r, y - r, 2*r, 2*r);", rx + 52, ry + 116, 20, "#E2E8F0", a_right)
            draw_en(canvas, "dot.setFilled(true);  gw.add(dot);  // 每次新增实例", rx + 52, ry + 158, 20, "#6EE7B7", a_right)
            # Live animated GWindow canvas with 3 timed clicks!
            box(canvas, rx + 42, ry + 212, 490, 276, 14, "#F8FAFC", a_right)
            box(canvas, rx + 42, ry + 212, 490, 34, 10, "#CBD5E1", a_right)
            draw_en(canvas, "GWindow (DrawDots Live)", rx + 64, ry + 236, 16, "#0F172A", a_right)
            clicks = [(rx + 156, ry + 320, b1_s + 0.6, "dot#1"), (rx + 296, ry + 392, b1_s + 1.8, "dot#2"), (rx + 426, ry + 312, b1_s + 3.0, "dot#3")]
            shown_n = 0
            for px_c, py_c, ct, lbl in clicks:
                if t >= ct:
                    shown_n += 1
                    u_c = ease_out_cubic(clamp((t - ct) / 0.30))
                    if t - ct < 0.55:
                        dot(canvas, px_c, py_c, 14 + 34 * ((t - ct) / 0.55), "#0284C7", 0.55 * (1.0 - (t - ct) / 0.55), stroke=2.5)
                    dot(canvas, px_c, py_c, 19 * u_c, "#0EA5E9", a_right)
                    draw_en(canvas, lbl, px_c, py_c + 38, 16, "#0369A1", a_right, align=0.5)
            # Display list sidebar
            box(canvas, rx + 556, ry + 212, 240, 276, 14, "#0A2438", a_right)
            draw_text(canvas, "显示列表 (Display List)", rx + 676, ry + 248, 18, "#6EE7B7", True, align=0.5, a=a_right)
            for di in range(shown_n):
                box(canvas, rx + 576, ry + 272 + di * 62, 200, 48, 10, "#10B981", 0.22 * a_right)
                draw_en(canvas, f"[{di}] GOval #{di+1}", rx + 676, ry + 303 + di * 62, 19, "#FFFFFF", a_right, align=0.5)
            box(canvas, *r_cue_rect, 12, "#34D399", 0.16 * a_right)
            draw_text(canvas, ep["answer_beats"][1]["highlight_text"], rx + rw * 0.5, r_cue_rect[1] + 32, 23, "#A7F3D0", True, align=0.5, a=a_right)

    elif qid == "q4":
        # Q4: clickAction (Function Reference) vs clickAction() (Immediate Execution Crash)
        if a_left > 0.01:
            box(canvas, lx + 28, ly + 24, 290, 36, 18, "#34D399", 0.20 * a_left)
            draw_text(canvas, "正确 · 传入函数本体引用", lx + 173, ly + 49, 20, "#6EE7B7", True, align=0.5, a=a_left)
            box(canvas, lx + 32, ly + 86, lw - 64, 78, 14, "#051020", a_left)
            draw_en(canvas, 'gw.addEventListener("click", clickAction);', lx + 56, ly + 134, 23, "#6EE7B7", a_left)
            # Animated flow: Blueprint 0x4F2A -> Listener Table -> Mouse Click -> Run!
            box(canvas, lx + 52, ly + 216, 260, 120, 16, "#09213B", a_left)
            box(canvas, lx + 52, ly + 216, 260, 120, 16, "#34D399", 0.85 * a_left, 2.2)
            draw_en(canvas, "clickAction", lx + 182, ly + 266, 24, "#FFFFFF", a_left, align=0.5)
            draw_en(canvas, "地址: 0x4F2A (未调用)", lx + 182, ly + 306, 18, "#6EE7B7", a_left, align=0.5)
            arrow(canvas, lx + 318, ly + 276, lx + 436, ly + 276, 1.0, "#34D399", w=3.2, a=a_left)
            traveling_pulse(canvas, lx + 318, ly + 276, lx + 436, ly + 276, t, "#34D399", speed=0.75, a=a_left)
            box(canvas, lx + 444, ly + 216, 336, 120, 16, "#0A2826", a_left)
            draw_text(canvas, "事件监听登记表", lx + 612, ly + 260, 22, "#A7F3D0", True, align=0.5, a=a_left)
            draw_en(canvas, '"click" -> 0x4F2A', lx + 612, ly + 304, 21, "#FDE047", a_left, align=0.5)
            draw_text(canvas, "✓ 启动期静默登记，直到用户点击鼠标才自动传入事件对象 e 并执行", lx + lw * 0.5, ly + 412, 21, "#D1FAE5", True, align=0.5, a=a_left)
            box(canvas, *l_cue_rect, 12, "#34D399", 0.16 * a_left)
            draw_text(canvas, ep["answer_beats"][0]["highlight_text"], lx + lw * 0.5, l_cue_rect[1] + 32, 23, "#A7F3D0", True, align=0.5, a=a_left)

        if a_right > 0.01:
            box(canvas, rx + 28, ry + 24, 300, 36, 18, "#EF4444", 0.20 * a_right)
            draw_text(canvas, "陷阱 · 加括号立即强制调用", rx + 178, ry + 49, 20, "#FCA5A5", True, align=0.5, a=a_right)
            box(canvas, rx + 32, ry + 86, rw - 64, 78, 14, "#051020", a_right)
            draw_en(canvas, 'gw.addEventListener("click", clickAction());', rx + 56, ry + 134, 23, "#FCA5A5", a_right)
            # Explosion / immediate invocation diagram
            box(canvas, rx + 52, ry + 216, 280, 120, 16, "#2E121B", a_right)
            box(canvas, rx + 52, ry + 216, 280, 120, 16, "#F87171", 0.90 * a_right, 2.4)
            draw_en(canvas, "clickAction()", rx + 192, ry + 266, 24, "#FECACA", a_right, align=0.5)
            draw_en(canvas, "启动即运行! e = undefined", rx + 192, ry + 306, 18, "#F87171", a_right, align=0.5)
            arrow(canvas, rx + 338, ry + 276, rx + 448, ry + 276, 1.0, "#F87171", w=3.2, a=a_right)
            box(canvas, rx + 456, ry + 216, 324, 120, 16, "#2A0F17", a_right)
            blink_r = 0.65 + 0.35 * math.sin(t * 9.0)
            draw_en(canvas, "TypeError!", rx + 618, ry + 264, 28, "#F87171", blink_r * a_right, align=0.5)
            draw_en(canvas, "Cannot read e.getX()", rx + 618, ry + 306, 19, "#FECACA", a_right, align=0.5)
            draw_text(canvas, "✕ 尚未点击就被强行执行，e 为空值直接崩溃且监听器注册失败", rx + rw * 0.5, ry + 412, 21, "#FCA5A5", True, align=0.5, a=a_right)
            box(canvas, *r_cue_rect, 12, "#F87171", 0.16 * a_right)
            draw_text(canvas, ep["answer_beats"][1]["highlight_text"], rx + rw * 0.5, r_cue_rect[1] + 32, 23, "#FECACA", True, align=0.5, a=a_right)

    elif qid == "q5":
        # Q5: Live Rubber-Band Dragging (Ghost Fan vs Single Reused GLine + setEndPoint)
        drag_u = (t % 3.4) / 3.4
        drag_s = smooth(clamp(drag_u / 0.80))
        if a_left > 0.01:
            box(canvas, lx + 28, ly + 24, 300, 36, 18, "#EF4444", 0.18 * a_left)
            draw_text(canvas, "反例 · 每次 drag 新建 GLine", lx + 178, ly + 49, 20, "#FCA5A5", True, align=0.5, a=a_left)
            box(canvas, lx + 42, ly + 86, lw - 84, 376, 16, "#F8FAFC", a_left)
            box(canvas, lx + 42, ly + 86, lw - 84, 36, 10, "#CBD5E1", a_left)
            draw_en(canvas, "GWindow — Ghost Trail Fan (12 Objects!)", lx + 64, ly + 111, 17, "#991B1B", a_left)
            sx_l, sy_l = lx + 150, ly + 390
            n_ghost = max(1, int(drag_s * 12) + 1)
            for gi in range(n_ghost):
                gu = gi / 11.0
                ex_l = lx + 240 + 430 * gu
                ey_l = ly + 165 + 175 * math.sin(gu * math.pi * 0.85)
                line(canvas, sx_l, sy_l, ex_l, ey_l, "#EF4444", 0.62 * a_left, 3.0)
            dot(canvas, sx_l, sy_l, 7.5, "#B91C1C", a_left)
            draw_text(canvas, f"已堆积 {n_ghost} 条残留线段", lx + lw - 190, ly + 432, 20, "#DC2626", True, align=0.5, a=a_left)
            box(canvas, *l_cue_rect, 12, "#F87171", 0.16 * a_left)
            draw_text(canvas, ep["answer_beats"][0]["highlight_text"], lx + lw * 0.5, l_cue_rect[1] + 32, 23, "#FECACA", True, align=0.5, a=a_left)

        if a_right > 0.01:
            box(canvas, rx + 28, ry + 24, 320, 36, 18, "#34D399", 0.20 * a_right)
            draw_text(canvas, "正解 · 单对象 + setEndPoint", rx + 188, ry + 49, 20, "#6EE7B7", True, align=0.5, a=a_right)
            box(canvas, rx + 42, ry + 86, rw - 84, 376, 16, "#F8FAFC", a_right)
            box(canvas, rx + 42, ry + 86, rw - 84, 36, 10, "#CBD5E1", a_right)
            draw_en(canvas, "GWindow — DrawLines.js (Only 1 GLine Object)", rx + 64, ry + 111, 17, "#065F46", a_right)
            sx_r, sy_r = rx + 150, ry + 390
            ex_r = rx + 240 + 430 * drag_s
            ey_r = ry + 165 + 175 * math.sin(drag_s * math.pi * 0.85)
            # Single clean elastic line!
            line(canvas, sx_r, sy_r, ex_r, ey_r, "#0284C7", a_right, 4.5)
            dot(canvas, sx_r, sy_r, 8.0, "#0F766E", a_right)
            dot(canvas, ex_r, ey_r, 9.5, "#0EA5E9", a_right)
            dot(canvas, ex_r, ey_r, 17.0, "#38BDF8", 0.35 * a_right, stroke=2.0)
            draw_en(canvas, f"setEndPoint({int(ex_r-rx)}, {int(ey_r-ry)})", ex_r - 10, ey_r - 22, 17, "#0369A1", a_right, align=0.5)
            draw_text(canvas, "始终仅 1 个 GLine 实例，零重影", rx + rw - 210, ry + 432, 20, "#059669", True, align=0.5, a=a_right)
            box(canvas, *r_cue_rect, 12, "#34D399", 0.16 * a_right)
            draw_text(canvas, ep["answer_beats"][1]["highlight_text"], rx + rw * 0.5, r_cue_rect[1] + 32, 23, "#A7F3D0", True, align=0.5, a=a_right)

    # ---- NATIVE SKIA 5+1 VISUAL CUE OVERLAY (Zero-cropping card spotlight + multiply sweep + Apple Pencil underline + hairline frame) ----
    if outer_alpha > 0.01 and act_idx in (0, 1):
        draw_skia_card_spotlights(
            canvas,
            [(lx, ly, lw, lh, 22.0), (rx, ry, rw, rh, 22.0)],
            weights,
            outer_alpha=outer_alpha,
            dim_strength=0.30,
            card_scales=[a_left, a_right],
        )
        act_cue_rect = l_cue_rect if act_idx == 0 else r_cue_rect
        act_card_rect = L_RECT if act_idx == 0 else R_RECT
        cue_col = "#38BDF8" if act_idx == 1 else "#FBBF24"
        draw_skia_multiply_highlight(
            canvas,
            act_cue_rect,
            sweep_frac=cue_prog,
            alpha=outer_alpha * 0.92,
            is_light_card=False,
            theme=theme,
        )
        draw_skia_apple_pencil_underline(
            canvas,
            act_cue_rect[0] + 24,
            act_cue_rect[0] + act_cue_rect[2] - 24,
            act_cue_rect[1] + act_cue_rect[3] - 4,
            sweep_frac=cue_prog,
            alpha=outer_alpha * 0.95,
            color_hex=cue_col,
            seed=act_idx + 3,
        )
        draw_skia_apple_pencil_hairline_frame(
            canvas,
            act_card_rect,
            sweep_frac=clamp(cue_prog * 1.15),
            alpha=outer_alpha * 0.85,
            color_hex=cue_col,
            pad_px=6.0,
            seed=act_idx + 7,
        )


def _render_takeaway_offscreen(theme: Theme, bg_img: sk.Image, ep: dict[str, Any], t: float) -> np.ndarray:
    """Render sleek Answer Takeaway summary card to warp onto 3D curved screen during Closing Bridge."""
    surf = sk.Surface(W, H)
    c = surf.getCanvas()
    draw_bg_animated(c, bg_img, theme, t)
    box(c, 96, 128, 1728, 760, 28, "#08172E", 0.86)
    box(c, 96, 128, 1728, 760, 28, theme.accent, 0.72, 2.5)
    box(c, 148, 180, 250, 44, 22, theme.accent, 0.22)
    draw_text(c, ep["badge"], 273, 210, 22, theme.accent, True, align=0.5)
    draw_math(c, ep["takeaway_title"], 148, 298, sz=46, c=theme.white, bold=True, align=0.0, maxw=1600)
    line(c, 148, 336, 1740, 336, theme.accent, 0.55, 2.2)

    for bi, bullet in enumerate(ep["takeaway_bullets"]):
        by = 408 + bi * 168
        box(c, 148, by, 1624, 134, 20, "#0C2140", 0.92)
        box(c, 148, by, 8, 134, 4, "#34D399" if bi == 1 else theme.accent, 0.95)
        draw_text(c, f"0{bi + 1}", 196, by + 82, 34, theme.accent, True, align=0.5)
        draw_math(c, bullet, 248, by + 82, sz=34, c="#F8FAFC", bold=True, align=0.0, maxw=1490)

    box(c, 148, 762, 540, 68, 34, "#10B981", 0.20)
    draw_text(c, "→ 即将平滑返回主线课程继续讲解", 418, 806, 26, "#6EE7B7", True, align=0.5)

    img = surf.makeImageSnapshot()
    return np.ascontiguousarray(img.toarray(colorType=sk.ColorType.kRGBA_8888_ColorType))


# ---------------------------------------------------------------------------
# Episode Renderer + Full Lecture Assembler
# ---------------------------------------------------------------------------

def render_single_qa_episode(
    ep: dict[str, Any],
    ep_idx: int,
    manifest: dict[str, Any],
    theme: Any,
    bg_img: sk.Image,
) -> dict[str, Any]:
    """Render one complete 4-phase interactive Q&A episode (Danmaku+Listen -> Open -> Dynamic Board -> Close)."""
    qid = ep["id"]
    tts = manifest["tts"]
    char_info = manifest["char_timings"][qid]
    vidu_open = manifest["vidu"][f"{qid}_listen_open"]
    vidu_close = manifest["vidu"][f"{qid}_close"]

    # 1. Load & assemble exact phase audio tracks (48kHz mono int16)
    stu_wav = _read_wav_i16(Path(tts[f"{qid}_student"]["wav_path"]))
    open_wav = _read_wav_i16(Path(tts[f"{qid}_open"]["wav_path"]))
    ans0_wav = _read_wav_i16(Path(tts[f"{qid}_ans0"]["wav_path"]))
    ans1_wav = _read_wav_i16(Path(tts[f"{qid}_ans1"]["wav_path"]))
    close_wav = _read_wav_i16(Path(tts[f"{qid}_close"]["wav_path"]))

    # Phase 1+2 (Listen + Open): matches vidu_open exact sample length!
    # [0.00..0.45 chime + lead-in] [0.45..0.45+stu_dur student speaks] [0.35 breath] [teacher opening] [0.30 tail]
    lead_in_n = int(round(0.45 * SR))
    breath_n = int(round(0.35 * SR))
    tail_open_n = int(round(0.30 * SR))
    p12_audio = np.zeros(lead_in_n + len(stu_wav) + breath_n + len(open_wav) + tail_open_n, dtype=np.int16)
    chime = _synth_danmaku_chime(SR)
    chime_pos = int(round(0.08 * SR))
    p12_audio[chime_pos : chime_pos + len(chime)] = chime
    p12_audio[lead_in_n : lead_in_n + len(stu_wav)] = stu_wav
    open_start_n = lead_in_n + len(stu_wav) + breath_n
    p12_audio[open_start_n : open_start_n + len(open_wav)] = open_wav

    listen_dur = open_start_n / float(SR)
    p12_dur = len(p12_audio) / float(SR)

    # Phase 3 (Dynamic Answer Board with 2 animated beats + 5+1 Visual Cues)
    ans_lead_n = int(round(0.35 * SR))
    ans_gap_n = int(round(0.32 * SR))
    ans_tail_n = int(round(0.72 * SR))  # includes 0.60s breathing release
    p3_audio = np.concatenate([
        np.zeros(ans_lead_n, dtype=np.int16),
        ans0_wav,
        np.zeros(ans_gap_n, dtype=np.int16),
        ans1_wav,
        np.zeros(ans_tail_n, dtype=np.int16),
    ])
    p3_dur = len(p3_audio) / float(SR)
    b0_s = ans_lead_n / float(SR)
    b0_e = (ans_lead_n + len(ans0_wav)) / float(SR)
    b1_s = (ans_lead_n + len(ans0_wav) + ans_gap_n) / float(SR)
    b1_e = (ans_lead_n + len(ans0_wav) + ans_gap_n + len(ans1_wav)) / float(SR)
    ans_beat_times = [(b0_s, b0_e), (b1_s, b1_e)]

    # Phase 4 (Teacher Closing Bridge back to lecture)
    close_lead_n = int(round(0.25 * SR))
    close_tail_n = int(round(0.35 * SR))
    p4_audio = np.zeros(close_lead_n + len(close_wav) + close_tail_n, dtype=np.int16)
    p4_audio[close_lead_n : close_lead_n + len(close_wav)] = close_wav
    whoosh = _synth_transition_whoosh(SR)
    w_pos = max(0, len(p4_audio) - len(whoosh) - int(0.05 * SR))
    p4_audio[w_pos : w_pos + len(whoosh)] = np.clip(
        p4_audio[w_pos : w_pos + len(whoosh)].astype(np.int32) + whoosh.astype(np.int32), -32767, 32767
    ).astype(np.int16)
    p4_dur = len(p4_audio) / float(SR)

    full_audio = np.concatenate([p12_audio, p3_audio, p4_audio])
    total_dur = len(full_audio) / float(SR)
    ep_wav = TMP_DIR / f"{qid}_full.wav"
    _write_wav_i16(ep_wav, full_audio, SR)

    # 2. Extract frozen base-lecture context frame right at interruption point
    ctx_rgba = _extract_frame_rgba(Path(BASE_VIDEO_PATH), float(ep["insert_time_s"]))

    # 3. Load real Vidu S3 matted teacher clips via our clean mid-thigh TeacherStudioPlayer!
    teacher_player = TeacherStudioPlayer(
        vidu_clip_map={
            1: {"fgr_path": vidu_open["fgr_path"], "pha_path": vidu_open["pha_path"]},
            2: {"fgr_path": vidu_close["fgr_path"], "pha_path": vidu_close["pha_path"]},
        },
        fps=float(FPS),
    )

    # Pre-render takeaway card once (static content on 3D curved screen during closing bridge)
    takeaway_rgba = _render_takeaway_offscreen(theme, bg_img, ep, 1.0)

    # 4. Stream 1080p24 Skia frames directly to ffmpeg H.264 + AAC mux
    ep_mp4 = TMP_DIR / f"{qid}_episode.mp4"
    n_frames = int(round(total_dur * FPS))
    ff_cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
        "-i", str(ep_wav),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "1",
        "-shortest", "-movflags", "+faststart",
        str(ep_mp4),
    ]
    proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
    surf = sk.Surface(W, H)
    canvas = surf.getCanvas()

    t_p3_start = p12_dur
    t_p4_start = p12_dur + p3_dur

    print(f"  Rendering {qid} ({ep['badge']}): {n_frames} frames ({total_dur:.2f}s = Listen/Open {p12_dur:.1f}s + Board {p3_dur:.1f}s + Close {p4_dur:.1f}s)...", flush=True)
    for fi in range(n_frames):
        gt = fi / float(FPS)
        draw_bg_animated(canvas, bg_img, theme, gt)

        if gt < t_p3_start:
            # PHASE 1 & 2: 3D Curved Screen + Continuous Vidu Teacher (S1 Listening -> S5/S2 Warm Opening!) + Live Danmaku Bubble!
            t_loc = gt
            draw_curved_3d_screen(canvas, ctx_rgba, theme, a=0.88 if t_loc < listen_dur else 0.94)
            # Subtle paused lecture pill on upper-left of curved screen
            if t_loc < listen_dur - 0.10:
                box(canvas, 102, 182, 276, 38, 19, "#020B18", 0.80)
                box(canvas, 102, 182, 276, 38, 19, theme.accent, 0.65, 1.4)
                draw_text(canvas, "⏸ 主课暂停 · 课堂实时答疑", 240, 207, 17.5, theme.ice, True, align=0.5)

            # Real Vidu S3 mid-thigh teacher on viewer's right
            teacher_player.draw(canvas, theme, gt, presence=1.0, page=1, t_loc=t_loc)

            # Live teacher state badge cleanly placed in the open studio space left of teacher's head (zero hair overlap)
            is_listening = t_loc < listen_dur
            st_x, st_y, st_w, st_h = 1244.0, 152.0, 224.0, 38.0
            st_col = "#38BDF8" if is_listening else "#34D399"
            box(canvas, st_x, st_y, st_w, st_h, 19, "#051126", 0.88)
            box(canvas, st_x, st_y, st_w, st_h, 19, st_col, 0.82, 1.6)
            dot(canvas, st_x + 22, st_y + 19, 5.5, st_col, 0.55 + 0.45 * math.sin(gt * 6.0))
            draw_text(canvas, "讲师倾听提问中..." if is_listening else "讲师实时回应中", st_x + 124, st_y + 25, 17.5, "#F8FAFC", True, align=0.5)

            # Live Danmaku Student Bubble with Per-Character Karaoke Pop-Zoom
            draw_live_danmaku_bubble(canvas, theme, ep, char_info, t_loc, listen_dur, gt)

            draw_chrome(canvas, theme, "实时答疑", ep["badge"], "CS 106AX", ep["insert_after_page"], 13, t_loc, p12_dur, teacher_on_screen=True)

            # Teacher opening subtitle pill (only once teacher begins speaking!)
            if t_loc >= listen_dur - 0.04:
                op_prog = clamp((t_loc - listen_dur) / max(0.3, p12_dur - listen_dur - 0.25))
                draw_subtitle_pill(canvas, theme, ep["opening_text"], a=intro(t_loc, listen_dur - 0.04, 0.22), teacher_on_screen=True, beat_prog=op_prog)

        elif gt < t_p4_start:
            # PHASE 3: Full-Screen Dynamic Animated Answer Board + 5+1 Visual Cues + Teacher Voice
            t_loc = gt - t_p3_start
            render_dynamic_answer_board(canvas, theme, ep, t_loc, p3_dur, ans_beat_times)
            draw_chrome(canvas, theme, "动态答疑", ep["badge"], "CS 106AX", ep["insert_after_page"], 13, t_loc, p3_dur, teacher_on_screen=False)
            # Beat subtitle
            if b0_s <= t_loc <= b0_e + 0.18:
                bp = clamp((t_loc - b0_s) / max(0.2, b0_e - b0_s))
                draw_subtitle_pill(canvas, theme, ep["answer_beats"][0]["subtitle"], a=1.0, teacher_on_screen=False, beat_prog=bp)
            elif b1_s <= t_loc <= b1_e + 0.25:
                bp = clamp((t_loc - b1_s) / max(0.2, b1_e - b1_s))
                draw_subtitle_pill(canvas, theme, ep["answer_beats"][1]["subtitle"], a=1.0, teacher_on_screen=False, beat_prog=bp)

        else:
            # PHASE 4: 3D Curved Screen (Takeaway Card) + Vidu S3 Teacher Closing Transition Back to Main Lecture
            t_loc = gt - t_p4_start
            draw_curved_3d_screen(canvas, takeaway_rgba, theme, a=1.0)
            teacher_player.draw(canvas, theme, gt, presence=1.0, page=2, t_loc=t_loc)
            box(canvas, 1244.0, 152.0, 224.0, 38.0, 19, "#051126", 0.88)
            box(canvas, 1244.0, 152.0, 224.0, 38.0, 19, "#34D399", 0.82, 1.6)
            draw_text(canvas, "↩ 返回主线课程", 1356.0, 177.0, 17.5, "#A7F3D0", True, align=0.5)
            draw_chrome(canvas, theme, "答疑收束", ep["badge"], "CS 106AX", ep["insert_after_page"], 13, t_loc, p4_dur, teacher_on_screen=True)
            cl_prog = clamp((t_loc - 0.25) / max(0.3, p4_dur - 0.55))
            draw_subtitle_pill(canvas, theme, ep["closing_text"], a=1.0, teacher_on_screen=True, beat_prog=cl_prog)

        img = surf.makeImageSnapshot()
        raw = img.toarray(colorType=sk.ColorType.kRGBA_8888_ColorType)
        assert proc.stdin is not None
        proc.stdin.write(raw.tobytes())

    assert proc.stdin is not None
    proc.stdin.close()
    ret = proc.wait()
    assert ret == 0, f"ffmpeg failed for {qid}"

    return {
        "id": qid,
        "badge": ep["badge"],
        "insert_after_page": ep["insert_after_page"],
        "insert_time_s": ep["insert_time_s"],
        "student_name": ep["student"]["name"],
        "question_text": ep["question_text"],
        "episode_mp4": str(ep_mp4),
        "dur_s": round(total_dur, 3),
        "listen_dur_s": round(listen_dur, 3),
        "p12_dur_s": round(p12_dur, 3),
        "p3_dur_s": round(p3_dur, 3),
        "p4_dur_s": round(p4_dur, 3),
    }


def splice_full_lecture(ep_results: list[dict[str, Any]]) -> tuple[Path, Path, list[dict[str, Any]]]:
    """Splice all 5 Q&A episodes seamlessly into 01_stanax_tech_synced_vidu_1080p24.mp4 + build 5-Q&A highlights reel."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    base_mp4 = Path(BASE_VIDEO_PATH)
    base_dur = float(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(base_mp4)],
            text=True,
        ).strip()
    )

    # Slice the 6 base-lecture segments with identical 1080p24 / 48kHz mono AAC encoding for click-free concat
    cut_points = [0.0] + [float(e["insert_time_s"]) for e in ep_results] + [base_dur]
    concat_parts: list[Path] = []
    qa_timeline: list[dict[str, Any]] = []
    cur_t = 0.0

    for si in range(len(cut_points) - 1):
        t0, t1 = cut_points[si], cut_points[si + 1]
        seg_out = TMP_DIR / f"base_seg_{si:02d}.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{t0:.4f}", "-to", f"{t1:.4f}", "-i", str(base_mp4),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-r", str(FPS), "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "1",
                str(seg_out),
            ],
            check=True,
        )
        seg_dur = float(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(seg_out)],
                text=True,
            ).strip()
        )
        concat_parts.append(seg_out)
        cur_t += seg_dur

        if si < len(ep_results):
            ep_r = ep_results[si]
            concat_parts.append(Path(ep_r["episode_mp4"]))
            qa_timeline.append({
                "id": ep_r["id"],
                "badge": ep_r["badge"],
                "student_name": ep_r["student_name"],
                "question_text": ep_r["question_text"],
                "abs_start_s": round(cur_t, 2),
                "teacher_open_s": round(cur_t + ep_r["listen_dur_s"], 2),
                "answer_board_s": round(cur_t + ep_r["p12_dur_s"], 2),
                "teacher_close_s": round(cur_t + ep_r["p12_dur_s"] + ep_r["p3_dur_s"], 2),
                "abs_end_s": round(cur_t + ep_r["dur_s"], 2),
            })
            cur_t += ep_r["dur_s"]

    # 1. Full Integrated Lecture with 5 Live-Danmaku Q&As
    list_full = TMP_DIR / "concat_full.txt"
    list_full.write_text("\n".join(f"file '{p}'" for p in concat_parts) + "\n", encoding="utf-8")
    full_out = OUT_DIR / "01_stanax_live_danmaku_5qa_1080p24.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(list_full),
            "-c", "copy", "-movflags", "+faststart",
            str(full_out),
        ],
        check=True,
    )

    # 2. Standalone 5-Q&A Highlights Reel (for instant side-by-side preview of all 5 Q&As!)
    list_hi = TMP_DIR / "concat_highlights.txt"
    list_hi.write_text("\n".join(f"file '{e['episode_mp4']}'" for e in ep_results) + "\n", encoding="utf-8")
    hi_out = OUT_DIR / "01_stanax_5qa_highlights_1080p24.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(list_hi),
            "-c", "copy", "-movflags", "+faststart",
            str(hi_out),
        ],
        check=True,
    )
    return full_out, hi_out, qa_timeline


def _render_ep_worker(idx: int) -> dict[str, Any]:
    manifest_p = WORK_DIR / "live_qa_assets_manifest.json"
    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    theme = THEMES["tech_cyan"]
    bg_img = build_theme_backdrop(theme)
    return render_single_qa_episode(QA_EPISODES[idx], idx, manifest, theme, bg_img)


def main() -> None:
    from concurrent.futures import ProcessPoolExecutor

    t0 = time.time()
    with ProcessPoolExecutor(max_workers=len(QA_EPISODES)) as ex:
        ep_results = list(ex.map(_render_ep_worker, range(len(QA_EPISODES))))

    full_mp4, hi_mp4, qa_timeline = splice_full_lecture(ep_results)

    summary = {
        "full_video": str(full_mp4),
        "highlights_video": str(hi_mp4),
        "full_size_mb": round(full_mp4.stat().st_size / 1048576, 2),
        "highlights_size_mb": round(hi_mp4.stat().st_size / 1048576, 2),
        "qa_timeline": qa_timeline,
        "elapsed_s": round(time.time() - t0, 1),
    }
    (OUT_DIR / "live_qa_timeline.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DONE! Live-Danmaku 5-Q&A Demo Summary:", json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
