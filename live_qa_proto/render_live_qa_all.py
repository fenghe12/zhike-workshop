#!/usr/bin/env python3
"""Render ALL 12 Interactive Live-Danmaku Q&A Courses (1080p24 Skia + Universal Dynamic PPT Engine + 4 Audit Fixes).

Upgrades baked in from our deep visual audit:
1. Elastic Anti-Collision Karaoke Pop-Zoom: extra inter-character tracking (+3.0px) + dynamic spring
   repulsion on neighboring glyphs (±5.2px * pop_k) so magnified golden characters NEVER touch neighbors.
2. Smooth 0.42s Cinematic Morph-In & Morph-Out: smoothly zooms/warps the full-screen main lecture frame
   into the 3D tilted curved studio screen while the mid-thigh Vidu S3 teacher glides in from right.
3. Unobstructed Teacher State Badge placed cleanly in open studio space left of teacher's head (1244, 152).
4. Universal 6-Template Data-Driven Dynamic PPT Board Engine (`dynamic_ppt_engine.py`) with continuous
   full-beat animation vitality and native Skia 5+1 Visual Cues across all 6 discipline themes.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time
import wave
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import skia as sk

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartcourse_film_proto/src"))
sys.path.insert(0, str(ROOT / "dev/sync_film"))
sys.path.insert(0, str(ROOT / "live_qa_proto"))

from all12_qa_specs import get_resolved_courses
from dynamic_ppt_engine import render_dynamic_ppt_board
from skia_primitives import (
    TEMPLATE_DISPATCH,
    box,
    clamp,
    dot,
    draw_bg_animated,
    draw_chrome,
    draw_curved_3d_screen,
    draw_curved_3d_screen_morph,
    draw_math,
    draw_subtitle_pill,
    draw_text,
    ease_out_cubic,
    glow,
    grad_paint,
    intro,
    layout_runs,
    line,
    mix,
    paint,
    polygon,
    smooth,
)
from teacher_compositor import TeacherStudioPlayer
from themes import H, THEMES, W, build_theme_backdrop

WORK_DIR = ROOT / "live_qa_proto/work_all12"
OUT_DIR = ROOT / "live_qa_proto/out_all12"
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
    dur = 0.22
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float64) / sr
    env = np.sin(math.pi * t / dur) ** 1.5
    sig = 0.14 * env * (np.sin(2.0 * math.pi * 523.25 * t) + 0.5 * np.sin(2.0 * math.pi * 659.25 * t))
    return np.clip(sig * 24000.0, -32767, 32767).astype(np.int16)


def _extract_frame_rgba(video_path: Path, t_sec: float, tag: str) -> np.ndarray:
    out_png = TMP_DIR / f"ctx_{tag}.png"
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{max(0.0, t_sec):.3f}", "-i", str(video_path),
            "-frames:v", "1", str(out_png),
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
    x = clamp(u)
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    c1 = 1.55
    return 1.0 + (c1 + 1.0) * ((x - 1.0) ** 3) + c1 * ((x - 1.0) ** 2)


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
    if alpha <= 0.02:
        return
    acc = student["accent"]
    if speaking_level > 0.08:
        pulse_r = r + 6.0 + speaking_level * 14.0 + 3.0 * math.sin(gt * 9.0)
        dot(canvas, cx, cy, pulse_r, acc, 0.22 * speaking_level * alpha)
        dot(canvas, cx, cy, r + 4.0 + speaking_level * 6.0, acc, 0.45 * alpha, stroke=2.4)

    dot(canvas, cx, cy, r + 3.0, acc, 0.92 * alpha)
    dot(canvas, cx, cy, r, student["avatar_bg"], alpha)

    canvas.save()
    clip_p = sk.Path()
    clip_p.addCircle(cx, cy, r - 1.5)
    canvas.clipPath(clip_p, doAntiAlias=True)
    canvas.drawCircle(cx, cy, r, grad_paint(cx, cy - r, cx, cy + r, [student["avatar_bg"], "#0B162C"], alpha))

    shirt_p = sk.Path()
    shirt_p.addOval(sk.Rect.MakeXYWH(cx - r * 0.82, cy + r * 0.30, r * 1.64, r * 1.10))
    canvas.drawPath(shirt_p, paint(student["shirt"], alpha))
    polygon(canvas, [(cx - r * 0.22, cy + r * 0.30), (cx + r * 0.22, cy + r * 0.30), (cx, cy + r * 0.56)], "#F8FAFC", 0.90 * alpha)

    is_female = student.get("gender") == "female"
    hair_col = student["hair"]
    if is_female:
        canvas.drawOval(sk.Rect.MakeXYWH(cx - r * 0.48, cy - r * 0.58, r * 0.96, r * 1.05), paint(hair_col, alpha))

    box(canvas, cx - r * 0.14, cy + r * 0.14, r * 0.28, r * 0.28, 6, "#F3C7A8", alpha)
    canvas.drawOval(sk.Rect.MakeXYWH(cx - r * 0.35, cy - r * 0.46, r * 0.70, r * 0.76), paint("#FAD8BE", alpha))

    hair_top = sk.Path()
    hair_top.addArc(sk.Rect.MakeXYWH(cx - r * 0.38, cy - r * 0.54, r * 0.76, r * 0.62), 185, 170)
    hair_top.close()
    canvas.drawPath(hair_top, paint(hair_col, alpha))
    if is_female:
        canvas.drawOval(sk.Rect.MakeXYWH(cx - r * 0.39, cy - r * 0.35, r * 0.16, r * 0.48), paint(hair_col, alpha))
        canvas.drawOval(sk.Rect.MakeXYWH(cx + r * 0.23, cy - r * 0.35, r * 0.16, r * 0.48), paint(hair_col, alpha))
    else:
        polygon(canvas, [(cx - r * 0.34, cy - r * 0.24), (cx - r * 0.08, cy - r * 0.44), (cx + r * 0.34, cy - r * 0.22), (cx + r * 0.28, cy - r * 0.48), (cx - r * 0.26, cy - r * 0.48)], hair_col, alpha)

    eye_y = cy - r * 0.08
    blink = 1.0 if ((gt % 3.8) > 0.12) else 0.18
    for dx in (-r * 0.14, r * 0.14):
        canvas.drawOval(sk.Rect.MakeXYWH(cx + dx - 3.6, eye_y - 3.6 * blink, 7.2, max(1.5, 7.2 * blink)), paint("#1E293B", alpha))

    if student.get("glasses"):
        g_pt = paint("#E2E8F0", 0.92 * alpha, stroke=2.0)
        canvas.drawRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(cx - r * 0.28, eye_y - 9, r * 0.24, 18), 5, 5), g_pt)
        canvas.drawRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(cx + r * 0.04, eye_y - 9, r * 0.24, 18), 5, 5), g_pt)
        line(canvas, cx - r * 0.04, eye_y, cx + r * 0.04, eye_y, "#E2E8F0", 0.92 * alpha, 2.0)

    mouth_y = cy + r * 0.14
    if speaking_level > 0.12:
        mh = 3.0 + speaking_level * 7.5
        canvas.drawOval(sk.Rect.MakeXYWH(cx - 7.5, mouth_y - mh * 0.45, 15.0, mh), paint("#C2415A", alpha))
    else:
        arc_p = sk.Path()
        arc_p.addArc(sk.Rect.MakeXYWH(cx - 9, mouth_y - 6, 18, 12), 20, 140)
        canvas.drawPath(arc_p, paint("#A14C56", alpha, stroke=2.3))
    canvas.restore()

    dot(canvas, cx + r * 0.72, cy + r * 0.72, 10.0, "#020B18", alpha)
    dot(canvas, cx + r * 0.72, cy + r * 0.72, 6.5, "#EF4444" if speaking_level > 0.05 else "#22C55E", alpha)


def _layout_danmaku_chars(chars: list[dict[str, Any]], max_w: float, base_sz: float = 33.0, track_px: float = 3.0) -> list[list[dict[str, Any]]]:
    """Wrap character list cleanly with extra inter-char tracking so 1.36x pop-zoom never collides with neighbors."""
    lines_out: list[list[dict[str, Any]]] = []
    no_start = set("，。、；：！？）》】”’,.!?;:)]}")
    cur_line: list[dict[str, Any]] = []
    cur_w = 0.0

    groups: list[list[dict[str, Any]]] = []
    i = 0
    while i < len(chars):
        ch = chars[i]["ch"]
        if ch.isascii() and (ch.isalnum() or ch in "_.()|/-"):
            grp = [chars[i]]
            i += 1
            while i < len(chars) and chars[i]["ch"].isascii() and (chars[i]["ch"].isalnum() or chars[i]["ch"] in "_.()|/-"):
                grp.append(chars[i])
                i += 1
            groups.append(grp)
        else:
            groups.append([chars[i]])
            i += 1

    def _m(c: str) -> float:
        _, w = layout_runs(c, base_sz, True, "PingFang SC")
        extra = track_px if not c.isascii() else 1.2
        return max(w, base_sz * 0.28) + extra

    for grp in groups:
        gw = sum(_m(item["ch"]) for item in grp)
        first_c = grp[0]["ch"]
        if cur_line and (cur_w + gw > max_w) and not (len(grp) == 1 and first_c in no_start):
            lines_out.append(cur_line)
            cur_line = []
            cur_w = 0.0
        for item in grp:
            cw = _m(item["ch"])
            cur_line.append({**item, "x_off": cur_w, "w": cw})
            cur_w += cw
    if cur_line:
        lines_out.append(cur_line)
    return lines_out


def draw_live_danmaku_bubble(
    canvas: sk.Canvas,
    theme: Any,
    ep: dict[str, Any],
    char_info: dict[str, Any],
    t_phase: float,
    listen_dur: float,
    gt: float,
) -> None:
    """Live-stream danmaku bubble with student avatar, RMS equalizer, and ELASTIC ANTI-COLLISION karaoke pop-zoom!"""
    student = ep["student"]
    acc = student["accent"]
    pop_u = _spring_overshoot((t_phase - 0.14) / 0.44)
    dock_u = smooth((t_phase - (listen_dur - 0.15)) / 0.55)
    if pop_u <= 0.01:
        return

    fi = int(round((t_phase - 0.45) * FPS))
    rms_arr = char_info["rms_24fps"]
    spk_lvl = rms_arr[fi] if (0 <= fi < len(rms_arr)) else 0.0

    if dock_u >= 0.99:
        px, py, pw, ph = 92.0, 178.0, 1118.0, 82.0
        box(canvas, px, py + 4, pw, ph, 18, "#020B18", 0.50)
        box(canvas, px, py, pw, ph, 18, "#08172E", 0.92)
        box(canvas, px, py, pw, ph, 18, acc, 0.72, 2.0)
        draw_student_avatar(canvas, px + 42, py + ph * 0.5, 25.0, student, 0.0, gt, 1.0)
        box(canvas, px + 78, py + 15, 132, 26, 13, acc, 0.22)
        draw_text(canvas, f"{student['name']} · 实时提问", px + 144, py + 33, 15.5, acc, True, align=0.5)
        draw_text(canvas, ep["question_text"], px + 80, py + 66, 22.0, "#F8FAFC", True, align=0.0, maxw=pw - 102)
        return

    bx = mix(84.0, 92.0, dock_u)
    by = mix(508.0, 178.0, dock_u)
    bw = mix(1148.0, 1118.0, dock_u)
    bh = mix(326.0, 82.0, dock_u)
    fade_full = 1.0 - dock_u

    canvas.save()
    cx_pop, cy_pop = bx + bw * 0.5, by + bh * 0.5
    sc_pop = mix(0.84, 1.0, pop_u)
    dy_pop = (1.0 - pop_u) * 52.0
    canvas.translate(cx_pop, cy_pop + dy_pop)
    canvas.scale(sc_pop, sc_pop)
    canvas.translate(-cx_pop, -cy_pop)

    if fade_full > 0.05:
        av_cx, av_cy = bx + 78.0, by + 106.0
        draw_student_avatar(canvas, av_cx, av_cy, 58.0, student, spk_lvl, gt, fade_full)
        box(canvas, bx + 12, by + 180, 132, 34, 17, "#071429", 0.92 * fade_full)
        box(canvas, bx + 12, by + 180, 132, 34, 17, acc, 0.72 * fade_full, 1.6)
        draw_text(canvas, f"同学 · {student['name']}", av_cx, by + 203, 18.5, "#FFFFFF", True, align=0.5, a=fade_full)

        eq_x0, eq_cy = bx + 28.0, by + 246.0
        for bi in range(7):
            wave_f = 0.45 + 0.55 * abs(math.sin(gt * 11.5 + bi * 0.85))
            bar_h = max(6.0, 6.0 + 34.0 * spk_lvl * wave_f)
            box(canvas, eq_x0 + bi * 15.0, eq_cy - bar_h * 0.5, 8.5, bar_h, 4.2, acc, (0.35 + 0.65 * spk_lvl) * fade_full)

        dx, dy, dw, dh = bx + 168.0, by + 8.0, bw - 168.0, bh - 16.0
        box(canvas, dx + 6, dy + 12, dw, dh, 26, "#010712", 0.58 * fade_full)
        box(canvas, dx, dy, dw, dh, 26, grad_paint(dx, dy, dx + dw, dy + dh, ["#0A1C3A", "#07142A"], 0.95 * fade_full))
        box(canvas, dx, dy, dw, dh, 26, acc, 0.85 * fade_full, 2.6)
        box(canvas, dx + 22, dy + 3, dw - 44, 3.0, 1.5, acc, 0.65 * fade_full)

        ptr = [(dx + 2, by + 90), (dx - 20, by + 106), (dx + 2, by + 122)]
        polygon(canvas, ptr, "#0A1C3A", 0.95 * fade_full)
        line(canvas, dx, by + 90, dx - 20, by + 106, acc, 0.85 * fade_full, 2.4)
        line(canvas, dx - 20, by + 106, dx, by + 122, acc, 0.85 * fade_full, 2.4)

        live_pulse = 0.65 + 0.35 * math.sin(gt * 7.5)
        box(canvas, dx + 28, dy + 22, 168, 34, 17, "#EF4444", 0.20 * fade_full)
        box(canvas, dx + 28, dy + 22, 168, 34, 17, "#F87171", 0.80 * fade_full, 1.4)
        dot(canvas, dx + 48, dy + 39, 5.5, "#F87171", live_pulse * fade_full)
        draw_text(canvas, "LIVE 弹幕提问", dx + 120, dy + 45, 17.5, "#FCA5A5", True, align=0.5, a=fade_full)
        draw_text(canvas, student["tag"], dx + 214, dy + 45, 18.0, theme.ice, False, align=0.0, a=0.86 * fade_full)
        box(canvas, dx + dw - 196, dy + 22, 168, 34, 17, theme.accent, 0.16 * fade_full)
        draw_text(canvas, ep["badge"], dx + dw - 112, dy + 45, 17.0, theme.accent, True, align=0.5, a=fade_full)
        line(canvas, dx + 28, dy + 68, dx + dw - 28, dy + 68, theme.ice, 0.18 * fade_full, 1.2)

        # ELASTIC ANTI-COLLISION KARAOKE POP-ZOOM!
        base_sz = 33.0
        text_x0, text_y0 = dx + 34.0, dy + 124.0
        wrapped_lines = _layout_danmaku_chars(char_info["chars"], max_w=dw - 78.0, base_sz=base_sz, track_px=3.0)
        line_h = 62.0 if len(wrapped_lines) <= 2 else 54.0

        for li, line_chars in enumerate(wrapped_lines[:3]):
            ly = text_y0 + li * line_h
            # Precompute pop_k for every char in this line so neighbors elastically step aside!
            pop_ks: list[float] = []
            for item in line_chars:
                t0_c, t1_c = item["start_s"], item["end_s"]
                mid_c = 0.5 * (t0_c + t1_c)
                half_w = max(0.11, 0.5 * (t1_c - t0_c) + 0.06)
                dist = abs(t_phase - mid_c)
                pk = (math.cos((dist / half_w) * math.pi * 0.5) ** 1.45) if (dist < half_w and not item["is_punct"]) else 0.0
                pop_ks.append(pk)

            # Draw un-popped characters first, popped characters on top so golden glow is crisp!
            draw_order = sorted(range(len(line_chars)), key=lambda idx_c: pop_ks[idx_c])
            for ci in draw_order:
                item = line_chars[ci]
                pop_k = pop_ks[ci]
                # Elastic neighbor repulsion from active popped glyph immediately to left/right
                push_dx = 0.0
                if ci - 1 >= 0:
                    push_dx += 5.4 * pop_ks[ci - 1]
                if ci + 1 < len(line_chars):
                    push_dx -= 5.4 * pop_ks[ci + 1]
                if ci - 2 >= 0:
                    push_dx += 2.0 * pop_ks[ci - 2]
                if ci + 2 < len(line_chars):
                    push_dx -= 2.0 * pop_ks[ci + 2]

                cx_ch = text_x0 + item["x_off"] + item["w"] * 0.5 + push_dx
                spoken_done = t_phase >= item["start_s"]
                scale_ch = 1.0 + 0.35 * pop_k if spoken_done else 0.96
                lift_y = -6.5 * pop_k

                if pop_k > 0.12:
                    glow(canvas, cx_ch, ly - base_sz * 0.30 + lift_y, 26.0 * scale_ch, "#FACC15", 0.34 * pop_k * fade_full)
                    glow(canvas, cx_ch, ly - base_sz * 0.30 + lift_y, 18.0 * scale_ch, acc, 0.38 * pop_k * fade_full)
                    ch_col = "#FEF08A" if pop_k > 0.50 else "#FFFFFF"
                elif spoken_done:
                    ch_col = "#F8FAFC"
                else:
                    ch_col = "#8DA2BE"

                canvas.save()
                canvas.translate(cx_ch, ly + lift_y)
                canvas.scale(scale_ch, scale_ch)
                runs_d, rw = layout_runs(item["ch"], base_sz, True, "PingFang SC")
                pt = paint(ch_col, fade_full)
                for seg, font, xx in runs_d:
                    canvas.drawString(seg, xx - rw * 0.5, 0.0, font, pt)
                canvas.restore()

        sp_s, sp_e = char_info["speech_start_s"], char_info["speech_end_s"]
        read_prog = clamp((t_phase - sp_s) / max(0.2, sp_e - sp_s))
        bar_x, bar_w, bar_y = dx + 34.0, dw - 68.0, dy + dh - 20.0
        line(canvas, bar_x, bar_y, bar_x + bar_w, bar_y, theme.ice, 0.16 * fade_full, 3.0)
        if read_prog > 0.01:
            line(canvas, bar_x, bar_y, bar_x + bar_w * read_prog, bar_y, acc, 0.92 * fade_full, 4.0)

    canvas.restore()


def _build_clean_context_screen(
    course: dict[str, Any],
    ep: dict[str, Any],
    theme: Any,
    raw_ctx_rgba: np.ndarray,
) -> tuple[np.ndarray, bool]:
    """Eliminate double-teacher Danmaku frames whenever a Q&A inserts after a teacher-present main slide.

    If `insert_after_page` in the course's storyboard has `teacher_host=True` (or `hero_cover`), renders
    a clean teacher-free Skia slide frame directly from `storyboard.json` + `extracted_deck.json` so the
    left 3D curved studio screen NEVER contains a duplicate mini-teacher next to the live listening lecturer.
    """
    run_slug = course.get("run_slug")
    run_dir_override = course.get("run_dir_override")
    if run_dir_override:
        run_dir = Path(run_dir_override)
        sb_p = run_dir / "storyboard.json"
        dk_p = run_dir / "extracted" / "extracted_deck.json"
        if not dk_p.is_file():
            dk_p = run_dir / "extracted_deck.json"
    else:
        if not run_slug:
            return raw_ctx_rgba, False
        run_dir = ROOT / "smartcourse_film_proto" / "runs" / run_slug
        sb_p = run_dir / "storyboard.json"
        dk_p = run_dir / "extracted_deck.json"
    if not (sb_p.is_file() and dk_p.is_file()):
        return raw_ctx_rgba, False

    sb = json.loads(sb_p.read_text(encoding="utf-8"))
    page_num = int(ep["insert_after_page"])
    sl = next((s for s in sb.get("slides", []) if int(s["page"]) == page_num), None)
    if sl is None:
        return raw_ctx_rgba, False

    is_teacher_slide = bool(sl["teacher_host"]) if "teacher_host" in sl else (sl.get("template") == "hero_cover")
    if not is_teacher_slide:
        return raw_ctx_rgba, False

    dk = json.loads(dk_p.read_text(encoding="utf-8"))
    d_sl = next((s for s in dk.get("slides", []) if int(s["visible_page"]) == page_num), {})
    assets: dict[str, str] = {}
    if d_sl.get("slide_png"):
        assets["slide_png"] = d_sl["slide_png"]
    for im in d_sl.get("embedded_images", []):
        assets[im["asset_key"]] = im["path"]

    tpl = sl.get("template", "concept_cards")
    rfn = TEMPLATE_DISPATCH.get(tpl)
    if rfn is None:
        return raw_ctx_rgba, False

    sl_clean = {**sl, "teacher_host": False}
    n_beats = max(1, len(sl.get("beats") or []))
    dur = max(6.0, n_beats * 3.0)
    bt = [(i * (dur / n_beats), (i + 1) * (dur / n_beats)) for i in range(n_beats)]

    csurf = sk.Surface(W, H)
    cc = csurf.getCanvas()
    cc.clear(sk.Color(0, 0, 0, 0))
    box(cc, 48, 134, W - 96, 804, 0, grad_paint(48, 134, W * 0.5, 938, [theme.dark_card, theme.dark_glass], 0.96))
    rfn(cc, theme, sl_clean, dur * 0.88, dur, bt, assets)
    full_rgba = csurf.makeImageSnapshot().toarray(colorType=sk.ColorType.kRGBA_8888_ColorType)
    crop_rgba = np.ascontiguousarray(full_rgba[134:938, 48 : W - 48, :])
    return crop_rgba, True


def _draw_morph_in_screen(
    canvas: sk.Canvas,
    ctx_rgba: np.ndarray,
    raw_ctx_img: sk.Image,
    theme: Any,
    morph_u: float,
    target_a: float,
    is_teacher_cut: bool = False,
) -> None:
    """Single-pass continuous 0.42s perspective warp from full-screen main lecture (u=0) into 3D tilted curved screen (u=1).

    ZERO double-text ghosting! When the paused main-course slide already had a teacher (`is_teacher_cut=True`),
    smoothly crossfades into the clean teacher-free 3D screen instead of shrinking the old teacher onto the left side.
    """
    u = smooth(clamp(morph_u))
    if u >= 0.995:
        draw_curved_3d_screen(canvas, ctx_rgba, theme, a=target_a)
        return
    if is_teacher_cut:
        draw_curved_3d_screen(canvas, ctx_rgba, theme, a=target_a * u)
        return
    draw_curved_3d_screen_morph(canvas, ctx_rgba, theme, u, a=mix(1.0, target_a, u))


def _render_takeaway_offscreen(theme: Any, bg_img: sk.Image, ep: dict[str, Any]) -> np.ndarray:
    surf = sk.Surface(W, H)
    c = surf.getCanvas()
    draw_bg_animated(c, bg_img, theme, 1.0)
    box(c, 96, 128, 1728, 760, 28, "#08172E", 0.88)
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
    return np.ascontiguousarray(surf.makeImageSnapshot().toarray(colorType=sk.ColorType.kRGBA_8888_ColorType))


def _render_episode_worker(task: tuple[dict[str, Any], dict[str, Any], dict[str, Any]]) -> dict[str, Any]:
    course, ep, manifest = task
    qid = ep["id"]
    theme = THEMES[course["theme_id"]]
    bg_img = build_theme_backdrop(theme)
    tts = manifest["tts"]
    char_info = manifest["char_timings"][qid]
    vidu_open = manifest["vidu"].get(f"{qid}_listen_open") or {}
    vidu_explain = manifest["vidu"].get(f"{qid}_explain") or {}
    vidu_close = manifest["vidu"].get(f"{qid}_close") or {}

    stu_wav = _read_wav_i16(Path(tts[f"{qid}_student"]["wav_path"]))
    open_wav = _read_wav_i16(Path(tts[f"{qid}_open"]["wav_path"]))
    ans0_wav = _read_wav_i16(Path(tts[f"{qid}_ans0"]["wav_path"]))
    ans1_wav = _read_wav_i16(Path(tts[f"{qid}_ans1"]["wav_path"]))
    close_wav = _read_wav_i16(Path(tts[f"{qid}_close"]["wav_path"]))

    # Phase 1+2 (Listen + Open)
    lead_in_n = int(round(0.45 * SR))
    breath_n = int(round(0.35 * SR))
    tail_open_n = int(round(0.30 * SR))
    p12_audio = np.zeros(lead_in_n + len(stu_wav) + breath_n + len(open_wav) + tail_open_n, dtype=np.int16)
    chime = _synth_danmaku_chime(SR)
    cpos = int(round(0.10 * SR))
    p12_audio[cpos : cpos + len(chime)] = chime
    p12_audio[lead_in_n : lead_in_n + len(stu_wav)] = stu_wav
    open_start_n = lead_in_n + len(stu_wav) + breath_n
    p12_audio[open_start_n : open_start_n + len(open_wav)] = open_wav
    listen_dur = open_start_n / float(SR)
    p12_dur = len(p12_audio) / float(SR)

    # Phase 3 (Dynamic PPT Answer Board)
    ans_lead_n = int(round(0.35 * SR))
    ans_gap_n = int(round(0.32 * SR))
    ans_tail_n = int(round(0.72 * SR))
    p3_audio = np.concatenate([
        np.zeros(ans_lead_n, dtype=np.int16), ans0_wav,
        np.zeros(ans_gap_n, dtype=np.int16), ans1_wav,
        np.zeros(ans_tail_n, dtype=np.int16),
    ])
    p3_dur = len(p3_audio) / float(SR)
    b0_s = ans_lead_n / float(SR)
    b0_e = (ans_lead_n + len(ans0_wav)) / float(SR)
    b1_s = (ans_lead_n + len(ans0_wav) + ans_gap_n) / float(SR)
    b1_e = (ans_lead_n + len(ans0_wav) + ans_gap_n + len(ans1_wav)) / float(SR)
    ans_beat_times = [(b0_s, b0_e), (b1_s, b1_e)]

    # Phase 4 (Teacher Closing Bridge back to main course)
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
    # Quantize audio sample count to exact integer 24fps video frames (0.000s A/V drift during concat!)
    n_frames = int(math.ceil((len(full_audio) / float(SR)) * FPS))
    exact_samples = int(round(n_frames * SR / float(FPS)))
    if len(full_audio) < exact_samples:
        full_audio = np.concatenate([full_audio, np.zeros(exact_samples - len(full_audio), dtype=np.int16)])
    else:
        full_audio = full_audio[:exact_samples]
    total_dur = n_frames / float(FPS)
    ep_wav = Path(ep.get("tmp_wav_override") or (TMP_DIR / f"{qid}_full.wav"))
    _write_wav_i16(ep_wav, full_audio, SR)

    static_ctx = ep.get("static_ctx_png") or course.get("static_ctx_png")
    cut_t = float(ep.get("insert_time_s", 0.0))
    if static_ctx and Path(static_ctx).is_file():
        bgr = cv2.imread(str(static_ctx), cv2.IMREAD_COLOR)
        if bgr is None:
            raw_ctx_rgba = np.zeros((H, W, 4), dtype=np.uint8)
        else:
            if bgr.shape[1] != W or bgr.shape[0] != H:
                bgr = cv2.resize(bgr, (W, H), interpolation=cv2.INTER_AREA)
            raw_ctx_rgba = np.ascontiguousarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGBA))
            raw_ctx_rgba[:, :, 3] = 255
        ctx_rgba, is_teacher_cut = raw_ctx_rgba, False
        nxt_rgba = raw_ctx_rgba
    else:
        base_p = Path(course["base_video"])
        # Exact last frame BEFORE cut (cut_t - 0.042s -> zero flash-back of old subtitle/highlighter!)
        raw_ctx_rgba = _extract_frame_rgba(base_p, max(0.0, cut_t - 0.042), f"{qid}_pre")
        ctx_rgba, is_teacher_cut = _build_clean_context_screen(course, ep, theme, raw_ctx_rgba)
        # Pure clean NEXT slide frame strictly AFTER 0.35s base crossfade (cut_t + 0.42s -> zero ghost double-exposure!)
        nxt_rgba = _extract_frame_rgba(base_p, cut_t + 0.42, f"{qid}_post")
    raw_ctx_img = sk.Image.fromarray(raw_ctx_rgba, colorType=sk.ColorType.kRGBA_8888_ColorType, alphaType=sk.AlphaType.kUnpremul_AlphaType)
    nxt_img = sk.Image.fromarray(nxt_rgba, colorType=sk.ColorType.kRGBA_8888_ColorType, alphaType=sk.AlphaType.kUnpremul_AlphaType)

    vclip_map: dict[int, dict[str, Any]] = {}
    for k_idx, vc in ((1, vidu_open), (2, vidu_close), (3, vidu_explain)):
        fp = str(vc.get("fgr_path") or "")
        pp = str(vc.get("pha_path") or "")
        if fp and pp and Path(fp).is_file() and Path(pp).is_file():
            vclip_map[k_idx] = {"fgr_path": fp, "pha_path": pp}
    teacher_player = TeacherStudioPlayer(
        teacher_dir=Path("/nonexistent_skip_fallback"),
        vidu_clip_map=vclip_map,
        fps=float(FPS),
        max_cache=1,
    )
    has_teacher = bool(teacher_player.available)
    # Precompute 24fps RMS voice energy envelope for clean studio audio panel when Vidu clips are skipped
    hop_n = max(1, int(round(SR / float(FPS))))
    full_rms: list[float] = []
    for k0 in range(0, len(full_audio), hop_n):
        seg = full_audio[k0 : k0 + hop_n].astype(np.float32) / 32768.0
        full_rms.append(min(1.0, float(np.sqrt(np.mean(seg * seg) + 1e-12)) * 5.2))

    def _draw_audio_lecturer_panel(c_in: sk.Canvas, gt_now: float, f_idx: int, mode_label: str, accent_col: str, alpha_v: float = 1.0) -> None:
        if alpha_v <= 0.02:
            return
        px, py, pw, ph = 1358.0, 222.0, 518.0, 676.0
        box(c_in, px, py, pw, ph, 24, "#07152B", 0.90 * alpha_v)
        box(c_in, px, py, pw, ph, 24, accent_col, 0.58 * alpha_v, 2.0)
        cx_p = px + pw * 0.5
        box(c_in, px + 36, py + 28, pw - 72, 40, 20, accent_col, 0.18 * alpha_v)
        draw_text(c_in, mode_label, cx_p, py + 55, 19.0, "#F8FAFC", True, align=0.5, a=alpha_v)
        lvl = full_rms[f_idx] if 0 <= f_idx < len(full_rms) else 0.0
        # Glowing acoustic lecturer emblem
        cy_orb = py + 248.0
        glow(c_in, cx_p, cy_orb, 118.0 + lvl * 28.0, accent_col, (0.20 + 0.18 * lvl) * alpha_v)
        dot(c_in, cx_p, cy_orb, 86.0, "#0B1E3B", 0.95 * alpha_v)
        dot(c_in, cx_p, cy_orb, 86.0, accent_col, (0.72 + 0.25 * lvl) * alpha_v, stroke=3.0)
        dot(c_in, cx_p, cy_orb, 66.0 + lvl * 8.0, accent_col, 0.14 * alpha_v)
        draw_text(c_in, "主讲教授", cx_p, cy_orb - 6, 30.0, "#FFFFFF", True, align=0.5, a=alpha_v)
        draw_text(c_in, "沉稳学术授课声学通道", cx_p, cy_orb + 30, 17.5, theme.ice, False, align=0.5, a=0.92 * alpha_v)
        # Live 21-bar audio spectrum driven by actual CosyVoice 3 PCM RMS
        n_bars = 21
        bw_bar, bgap = 12.0, 7.0
        tot_bw = n_bars * bw_bar + (n_bars - 1) * bgap
        bx0 = cx_p - tot_bw * 0.5
        by_mid = py + 454.0
        for bi in range(n_bars):
            dist = abs(bi - (n_bars - 1) * 0.5) / ((n_bars - 1) * 0.5)
            shape = math.cos(dist * math.pi * 0.48) ** 1.4
            wave_k = 0.55 + 0.45 * abs(math.sin(gt_now * 7.5 + bi * 0.62))
            bh = max(10.0, (12.0 + 116.0 * lvl * shape * wave_k))
            bx_i = bx0 + bi * (bw_bar + bgap)
            box(c_in, bx_i, by_mid - bh * 0.5, bw_bar, bh, 6, accent_col, (0.45 + 0.50 * lvl) * alpha_v)
        box(c_in, px + 36, py + ph - 122, pw - 72, 86, 16, "#0A1C36", 0.90 * alpha_v)
        box(c_in, px + 36, py + ph - 122, pw - 72, 86, 16, theme.accent, 0.35 * alpha_v, 1.2)
        draw_text(c_in, "数字人演播室槽位已就绪", cx_p, py + ph - 82, 19.0, theme.ice, True, align=0.5, a=alpha_v)
        draw_text(c_in, "CosyVoice 3 + Skia 5+1 视觉引导同步运行", cx_p, py + ph - 52, 16.0, "#94A3B8", False, align=0.5, a=alpha_v)
    takeaway_rgba = _render_takeaway_offscreen(theme, bg_img, ep)

    ep_mp4 = Path(ep.get("out_mp4_override") or (TMP_DIR / f"{qid}_episode.mp4"))
    ep_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
            "-i", str(ep_wav),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "1",
            "-shortest", "-movflags", "+faststart", str(ep_mp4),
        ],
        stdin=subprocess.PIPE,
    )
    surf = sk.Surface(W, H)
    canvas = surf.getCanvas()
    t_p3 = p12_dur
    t_p4 = p12_dur + p3_dur
    tot_slides = int(course["total_slides"])

    for fi in range(n_frames):
        gt = fi / float(FPS)
        draw_bg_animated(canvas, bg_img, theme, gt)

        if gt < t_p3:
            t_loc = gt
            # 0.42s smooth cinematic morph-in (or zero-double-teacher crossfade on teacher-present main slides!)
            morph_u = clamp(t_loc / 0.42)
            _draw_morph_in_screen(canvas, ctx_rgba, raw_ctx_img, theme, morph_u, target_a=0.88 if t_loc < listen_dur else 0.94, is_teacher_cut=is_teacher_cut)

            if t_loc < listen_dur - 0.10 and morph_u > 0.35:
                pa = clamp((morph_u - 0.35) / 0.65)
                box(canvas, 102, 182, 276, 38, 19, "#020B18", 0.80 * pa)
                box(canvas, 102, 182, 276, 38, 19, theme.accent, 0.65 * pa, 1.4)
                draw_text(canvas, "⏸ 主课暂停 · 课堂实时答疑", 240, 207, 17.5, theme.ice, True, align=0.5, a=pa)

            t_glide = ease_out_cubic(clamp(t_loc / 0.42))
            t_dx = 0.0 if is_teacher_cut else (240.0 * (1.0 - t_glide))
            if has_teacher:
                teacher_player.draw(canvas, theme, gt, presence=t_glide, slide_dx=t_dx, page=1, t_loc=t_loc)
            else:
                _draw_audio_lecturer_panel(
                    canvas, gt, fi,
                    "讲师倾听提问中..." if (t_loc < listen_dur) else "讲师实时回应中",
                    "#38BDF8" if (t_loc < listen_dur) else "#34D399",
                    t_glide,
                )
            if is_teacher_cut and morph_u < 0.99:
                pt_old = sk.Paint(AntiAlias=True)
                pt_old.setAlphaf(1.0 - smooth(morph_u))
                canvas.drawImage(raw_ctx_img, 0, 0, sk.SamplingOptions(sk.FilterMode.kLinear), pt_old)

            if has_teacher and morph_u > 0.40:
                ba = clamp((morph_u - 0.40) / 0.60)
                is_listening = t_loc < listen_dur
                st_x, st_y, st_w, st_h = 1244.0, 152.0, 224.0, 38.0
                st_col = "#38BDF8" if is_listening else "#34D399"
                box(canvas, st_x, st_y, st_w, st_h, 19, "#051126", 0.88 * ba)
                box(canvas, st_x, st_y, st_w, st_h, 19, st_col, 0.82 * ba, 1.6)
                dot(canvas, st_x + 22, st_y + 19, 5.5, st_col, (0.55 + 0.45 * math.sin(gt * 6.0)) * ba)
                draw_text(canvas, "讲师倾听提问中..." if is_listening else "讲师实时回应中", st_x + 124, st_y + 25, 17.5, "#F8FAFC", True, align=0.5, a=ba)

            draw_live_danmaku_bubble(canvas, theme, ep, char_info, t_loc, listen_dur, gt)
            if morph_u > 0.35:
                draw_chrome(canvas, theme, "实时答疑", ep["badge"], course["course_code"], ep["insert_after_page"], tot_slides, t_loc, p12_dur, teacher_on_screen=True)
            if t_loc >= listen_dur - 0.04:
                op_prog = clamp((t_loc - listen_dur) / max(0.3, p12_dur - listen_dur - 0.25))
                draw_subtitle_pill(canvas, theme, ep["opening_text"], a=intro(t_loc, listen_dur - 0.04, 0.22), teacher_on_screen=True, beat_prog=op_prog)

        elif gt < t_p4:
            t_loc = gt - t_p3
            # Studio Dual-Column Stage: Left 1340px Dynamic PPT / Custom Mechanism + Right Live Teacher (or Audio Studio Card)!
            render_dynamic_ppt_board(canvas, theme, ep, t_loc, p3_dur, ans_beat_times)
            slide_in = smooth(clamp(t_loc / 0.32))
            slide_out = smooth(clamp((t_loc - (p3_dur - 0.32)) / 0.32))
            t_shift = 74.0 * slide_in * (1.0 - slide_out)
            if has_teacher:
                teacher_player.draw(canvas, theme, gt, presence=1.0, slide_dx=t_shift, page=3, t_loc=t_loc)
            else:
                _draw_audio_lecturer_panel(canvas, gt, fi, "主讲教授 · 实时板书答疑", theme.accent, 1.0)
            draw_chrome(canvas, theme, "动态答疑", ep["badge"], course["course_code"], ep["insert_after_page"], tot_slides, t_loc, p3_dur, teacher_on_screen=True)
            if b0_s <= t_loc <= b0_e + 0.18:
                draw_subtitle_pill(canvas, theme, ep["answer_beats"][0]["subtitle"], a=1.0, teacher_on_screen=True, beat_prog=clamp((t_loc - b0_s) / max(0.2, b0_e - b0_s)))
            elif b1_s <= t_loc <= b1_e + 0.25:
                draw_subtitle_pill(canvas, theme, ep["answer_beats"][1]["subtitle"], a=1.0, teacher_on_screen=True, beat_prog=clamp((t_loc - b1_s) / max(0.2, b1_e - b1_s)))

        else:
            t_loc = gt - t_p4
            out_u = smooth(clamp((t_loc - (p4_dur - 0.34)) / 0.34))
            draw_curved_3d_screen(canvas, takeaway_rgba, theme, a=1.0 - out_u * 0.85)
            if has_teacher:
                teacher_player.draw(canvas, theme, gt, presence=1.0 - out_u, slide_dx=180.0 * out_u, page=2, t_loc=t_loc)
                box(canvas, 1244.0, 152.0, 224.0, 38.0, 19, "#051126", 0.88 * (1.0 - out_u))
                box(canvas, 1244.0, 152.0, 224.0, 38.0, 19, "#34D399", 0.82 * (1.0 - out_u), 1.6)
                draw_text(canvas, "↩ 返回主线课程", 1356.0, 177.0, 17.5, "#A7F3D0", True, align=0.5, a=1.0 - out_u)
            else:
                _draw_audio_lecturer_panel(canvas, gt, fi, "↩ 即将返回主线课程", "#34D399", 1.0 - out_u)
            draw_chrome(canvas, theme, "答疑小结", ep["badge"], course["course_code"], ep["insert_after_page"], tot_slides, t_loc, p4_dur, teacher_on_screen=True)
            cl_prog = clamp((t_loc - 0.25) / max(0.3, p4_dur - 0.55))
            draw_subtitle_pill(canvas, theme, ep["closing_text"], a=1.0 - out_u, teacher_on_screen=True, beat_prog=cl_prog)
            # Smooth 0.34s dissolve right into exact next main-course frame!
            if out_u > 0.02:
                pt_n = sk.Paint(AntiAlias=True)
                pt_n.setAlphaf(out_u)
                canvas.drawImage(nxt_img, 0, 0, sk.SamplingOptions(sk.FilterMode.kLinear), pt_n)

        assert proc.stdin is not None
        proc.stdin.write(surf.makeImageSnapshot().toarray(colorType=sk.ColorType.kRGBA_8888_ColorType).tobytes())

    assert proc.stdin is not None
    proc.stdin.close()
    assert proc.wait() == 0, f"ffmpeg failed for {qid}"
    print(f"  [EP OK] {qid} ({ep['badge']}, {ep['board_spec']['template']}): {total_dur:.1f}s", flush=True)
    return {
        "id": qid, "badge": ep["badge"], "template": ep.get("mechanism_id") or ep["board_spec"]["template"],
        "is_custom_mechanism": bool(ep.get("mechanism_id")),
        "insert_after_page": ep["insert_after_page"], "insert_time_s": cut_t,
        "student_name": ep["student"]["name"], "question_text": ep["question_text"],
        "episode_mp4": str(ep_mp4), "dur_s": round(total_dur, 3),
        "listen_dur_s": round(listen_dur, 3), "p12_dur_s": round(p12_dur, 3),
        "p3_dur_s": round(p3_dur, 3), "p4_dur_s": round(p4_dur, 3),
    }


def render_and_splice_course(course: dict[str, Any], manifest: dict[str, Any], workers: int = 4) -> dict[str, Any]:
    slug = course["slug"]
    t0 = time.time()
    print(f"\n=== Rendering Course {slug} ({len(course['episodes'])} Q&As, theme={course['theme_id']}) ===", flush=True)

    tasks = [(course, ep, manifest) for ep in course["episodes"]]
    with ProcessPoolExecutor(max_workers=min(workers, len(tasks))) as ex:
        ep_results = list(ex.map(_render_episode_worker, tasks))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "highlights").mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "timelines").mkdir(parents=True, exist_ok=True)

    base_mp4 = Path(course["base_video"])
    base_dur = float(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(base_mp4)],
            text=True,
        ).strip()
    )
    cut_points = [0.0] + [min(base_dur - 0.5, float(e["insert_time_s"])) for e in ep_results] + [base_dur]
    concat_parts: list[Path] = []
    qa_timeline: list[dict[str, Any]] = []
    cur_t = 0.0

    for si in range(len(cut_points) - 1):
        t_a, t_b = cut_points[si], cut_points[si + 1]
        if t_b > t_a + 0.08:
            seg_out = TMP_DIR / f"{slug}_base_seg_{si:02d}.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{t_a:.4f}", "-to", f"{t_b:.4f}", "-i", str(base_mp4),
                    "-vf", f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2",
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
            er = ep_results[si]
            concat_parts.append(Path(er["episode_mp4"]))
            qa_timeline.append({
                "id": er["id"], "badge": er["badge"], "template": er["template"],
                "student_name": er["student_name"], "question_text": er["question_text"],
                "abs_start_s": round(cur_t, 2),
                "teacher_open_s": round(cur_t + er["listen_dur_s"], 2),
                "answer_board_s": round(cur_t + er["p12_dur_s"], 2),
                "teacher_close_s": round(cur_t + er["p12_dur_s"] + er["p3_dur_s"], 2),
                "abs_end_s": round(cur_t + er["dur_s"], 2),
            })
            cur_t += er["dur_s"]

    list_full = TMP_DIR / f"{slug}_concat_full.txt"
    list_full.write_text("\n".join(f"file '{p}'" for p in concat_parts) + "\n", encoding="utf-8")
    full_out = OUT_DIR / f"{slug}_live_danmaku_qa_1080p24.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(list_full), "-c", "copy", "-movflags", "+faststart", str(full_out)],
        check=True,
    )

    list_hi = TMP_DIR / f"{slug}_concat_hi.txt"
    list_hi.write_text("\n".join(f"file '{e['episode_mp4']}'" for e in ep_results) + "\n", encoding="utf-8")
    hi_out = OUT_DIR / "highlights" / f"{slug}_qa_highlights_1080p24.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(list_hi), "-c", "copy", "-movflags", "+faststart", str(hi_out)],
        check=True,
    )

    summary = {
        "slug": slug, "group": course["group"], "theme_id": course["theme_id"],
        "full_video": str(full_out), "highlights_video": str(hi_out),
        "full_dur_s": round(cur_t, 2),
        "full_size_mb": round(full_out.stat().st_size / 1048576, 2),
        "highlights_size_mb": round(hi_out.stat().st_size / 1048576, 2),
        "qa_timeline": qa_timeline,
        "elapsed_s": round(time.time() - t0, 1),
    }
    (OUT_DIR / "timelines" / f"{slug}_timeline.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[COURSE DONE] {slug}: full={summary['full_size_mb']}MB ({summary['full_dur_s']}s), hi={summary['highlights_size_mb']}MB in {summary['elapsed_s']}s", flush=True)
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--courses", default="", help="Comma-separated slugs (empty = all 12)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--skip-existing", action="store_true")
    args = ap.parse_args()

    wanted = {s.strip() for s in args.courses.split(",") if s.strip()} or None
    courses = get_resolved_courses(wanted)
    manifest = json.loads((WORK_DIR / "all12_assets_manifest.json").read_text(encoding="utf-8"))

    all_summaries: list[dict[str, Any]] = []
    for c in courses:
        tl_p = OUT_DIR / "timelines" / f"{c['slug']}_timeline.json"
        out_p = OUT_DIR / f"{c['slug']}_live_danmaku_qa_1080p24.mp4"
        if args.skip_existing and tl_p.is_file() and out_p.is_file() and out_p.stat().st_size > 1_000_000:
            print(f"[SKIP EXISTING] {c['slug']}", flush=True)
            all_summaries.append(json.loads(tl_p.read_text(encoding="utf-8")))
            continue
        all_summaries.append(render_and_splice_course(c, manifest, workers=args.workers))

    (OUT_DIR / "all12_master_manifest.json").write_text(json.dumps(all_summaries, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nALL {len(all_summaries)} COURSES RENDERED & SPLICED!", flush=True)


if __name__ == "__main__":
    main()
