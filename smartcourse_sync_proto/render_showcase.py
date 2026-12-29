"""Render the 4-slide 1080p24 Visual Cue Showcase prototype with exact SenseVoice timestamps."""
from __future__ import annotations

import json
import math
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import cv2
import numpy as np

from visual_cue_engine import (
    CameraTransform,
    clamp01,
    detect_slide_palette,
    draw_bezier_arrow,
    draw_chart_crosshair,
    draw_cross_slide_pin,
    draw_execution_bar,
    draw_flow_pulse,
    draw_glow_rounded_box,
    draw_highlighter_sweep,
    draw_inline_pill,
    draw_laser_ripple,
    draw_magnifier_popout,
    draw_spotlight,
    draw_subtitle_ribbon,
    draw_top_progress,
    draw_underline_sweep,
    ease_in_out_sine,
    ease_out_cubic,
    lerp,
    lerp_rect,
    window_alpha,
)

PROTO_ROOT = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/smartcourse_sync_proto")
AUDIO_DIR = PROTO_ROOT / "work/audio"
OUT_DIR = PROTO_ROOT / "output"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SLIDE_PATHS = {
    "s1_mp": Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/smartcourse/benchmarks/01_neural_networks/reference_slide.png"),
    "s2_code": Path("/Users/Apple/Documents/New project/SmartCourse-RealSlides-20261227/ag-web/data/slides/01/page_007.png"),
    "s3_cmb_p3": Path("/Users/Apple/Documents/New project/SmartCourse-RealSlides-20261227/ag-web/data/slides/06/page_003.png"),
    "s4_cmb_p8": Path("/Users/Apple/Documents/New project/SmartCourse-RealSlides-20261227/ag-web/data/slides/06/page_008.png"),
}

FPS = 24
OUT_W, OUT_H = 1920, 1080


def norm_zh(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKC", s).lower().translate(str.maketrans("零一二三四五六七八九", "0123456789"))
        if c.isalnum()
    )


def find_phrase_t(align_entry: dict, phrase: str, fallback: float) -> tuple[float, float]:
    spoken = align_entry["spoken"]
    ts = align_entry["ts"]
    nq = norm_zh(phrase)
    idx = spoken.find(nq)
    if idx != -1:
        sub = [t for t in ts[idx : idx + len(nq)] if t is not None]
        if sub:
            return (float(sub[0]), float(sub[-1]))
    return (fallback, fallback + 1.0)


def active_subtitle(t: float, clauses: list[tuple[float, float, str]]) -> tuple[str, float]:
    for t0, t1, txt in clauses:
        if t0 - 0.12 <= t <= t1 + 0.35:
            a = window_alpha(t, t0 - 0.12, t1 + 0.12, fade_in=0.16, fade_out=0.22)
            return txt, a
    return "", 0.0


def render_s1_mp(slide_bgr: np.ndarray, align: dict, dur_total: float) -> list[np.ndarray]:
    pal = detect_slide_palette(slide_bgr)
    h, w = slide_bgr.shape[:2]
    cam = CameraTransform(w, h, OUT_W, OUT_H)

    t_binary, _ = find_phrase_t(align, "简化为一个二元激活过程", 3.06)
    t_inputs, _ = find_phrase_t(align, "三个输入信号", 5.10)
    t_sum, _ = find_phrase_t(align, "汇入求和节点", 6.24)
    t_z, _ = find_phrase_t(align, "得到加权和", 7.32)
    t_act, _ = find_phrase_t(align, "经过激活函数", 8.82)
    t_out, _ = find_phrase_t(align, "最终只输出", 10.38)

    clauses = [
        (0.0, t_binary - 0.15, "先看经典的 M-P 神经元模型，"),
        (t_binary - 0.1, t_inputs - 0.15, "它将神经元简化为一个二元激活过程。"),
        (t_inputs - 0.1, t_z - 0.15, "三个输入信号先汇入求和节点，"),
        (t_z - 0.1, t_act - 0.15, "得到加权和 z，"),
        (t_act - 0.1, t_out - 0.15, "再经过激活函数判断，"),
        (t_out - 0.1, dur_total - 0.25, "最终只输出 1 或 0。"),
    ]

    r_top_text = (145, 198, 1745, 444)
    r_diagram = (392, 588, 1545, 875)
    r_binary = (868, 268, 1076, 326)
    r_out1 = (882, 326, 1172, 384)
    r_x1, r_x2, r_x3 = (506, 600, 596, 658), (406, 700, 498, 758), (506, 802, 596, 860)
    r_sigma = (690, 658, 900, 798)
    r_z = (1008, 700, 1098, 758)
    r_act = (1210, 660, 1328, 798)
    r_out01 = (1436, 700, 1528, 758)

    n_frames = int(round(dur_total * FPS))
    frames = []
    for fi in range(n_frames):
        t = fi / FPS
        canvas = cam.render_base(slide_bgr, pal.backdrop_bgr)

        # Morphing spotlight: top text -> diagram at t_inputs - 0.35
        morph_t0 = t_inputs - 0.40
        if t < morph_t0:
            sp_rect = r_top_text
            sp_a = ease_out_cubic(t / 0.45)
            sp_items = [(cam.rect(sp_rect), sp_a, pal.primary_rgb)]
        elif t < morph_t0 + 0.45:
            u = ease_in_out_sine((t - morph_t0) / 0.45)
            sp_rect = lerp_rect(r_top_text, r_diagram, u)
            sp_items = [(cam.rect(sp_rect), 1.0, pal.primary_rgb)]
        else:
            # Keep diagram bright; when output links back to definition at t_out, softly re-lit out1 too
            sp_items = [(cam.rect(r_diagram), 1.0, pal.primary_rgb)]
            if t >= t_out - 0.10:
                re_a = ease_out_cubic((t - (t_out - 0.10)) / 0.35)
                sp_items.append((cam.rect(r_out1), 0.92 * re_a, None))
        draw_spotlight(canvas, sp_items, dim_strength=0.34, feather_px=34, pad=14, radius=16)

        # Multiply highlighter sweeps on top text
        if t >= t_binary - 0.12:
            a_hl = window_alpha(t, t_binary - 0.12, t_inputs - 0.35, 0.18, 0.30)
            draw_highlighter_sweep(canvas, cam.rect(r_binary), (t - (t_binary - 0.12)) / 0.40, a_hl, pal.accent_rgb, is_dark=False)
        if t >= t_binary + 0.65:
            a_hl2 = window_alpha(t, t_binary + 0.65, t_inputs - 0.35, 0.18, 0.30)
            draw_highlighter_sweep(canvas, cam.rect(r_out1), (t - (t_binary + 0.65)) / 0.40, a_hl2, pal.primary_rgb, is_dark=False)

        # Inputs x1, x2, x3 glow
        a_in = window_alpha(t, t_inputs - 0.12, t_z - 0.10, 0.22, 0.35)
        if a_in > 0.01:
            for rn in (r_x1, r_x2, r_x3):
                draw_glow_rounded_box(canvas, cam.rect(rn), pal.primary_rgb, alpha=a_in, pad=5, radius=28, width=2.8, fill_alpha=0.10)

        # 3 simultaneous flow pulses into Sigma
        if t_sum - 0.15 <= t <= t_sum + 1.05:
            p_f = (t - (t_sum - 0.15)) / 0.72
            for p0, p1 in [((592, 646), (703, 692)), ((502, 728), (688, 728)), ((594, 813), (707, 769))]:
                draw_flow_pulse(canvas, [cam.pt(*p0), cam.pt(*p1)], p_f, 1.0, pal.primary_rgb)

        # Sigma bloom
        a_sig = window_alpha(t, t_sum + 0.22, t_act - 0.25, 0.22, 0.35)
        if a_sig > 0.01:
            draw_glow_rounded_box(canvas, cam.rect(r_sigma), pal.accent_rgb, alpha=a_sig, pad=6, radius=72, width=3.0, fill_alpha=0.08)

        # Flow pulse Sigma -> z + inline pill
        if t_z - 0.15 <= t <= t_z + 1.05:
            draw_flow_pulse(canvas, [cam.pt(904, 728), cam.pt(1006, 728)], (t - (t_z - 0.15)) / 0.55, 1.0, pal.accent_rgb)
        a_z = window_alpha(t, t_z - 0.05, t_out + 0.2, 0.22, 0.35)
        if a_z > 0.01:
            draw_glow_rounded_box(canvas, cam.rect(r_z), pal.accent_rgb, alpha=a_z, pad=5, radius=28, width=2.8, fill_alpha=0.12)
            draw_inline_pill(canvas, cam.pt(1053, 692), "加权求和  z = Σ w_i · x_i", (t - (t_z - 0.05)) / 0.35, a_z, pal.accent_rgb, pal, position="above", font_size=21)

        # Flow pulse z -> Activation
        if t_act - 0.15 <= t <= t_act + 1.05:
            draw_flow_pulse(canvas, [cam.pt(1102, 728), cam.pt(1205, 728)], (t - (t_act - 0.15)) / 0.55, 1.0, pal.primary_rgb)
        a_act = window_alpha(t, t_act + 0.05, dur_total - 0.2, 0.22, 0.35)
        if a_act > 0.01:
            draw_glow_rounded_box(canvas, cam.rect(r_act), pal.primary_rgb, alpha=a_act * 0.9, pad=6, radius=10, width=2.8, fill_alpha=0.09)

        # Flow pulse Activation -> 0/1 + badge + Bezier callout back to top definition
        if t_out - 0.15 <= t <= t_out + 1.10:
            draw_flow_pulse(canvas, [cam.pt(1333, 728), cam.pt(1407, 728)], (t - (t_out - 0.15)) / 0.52, 1.0, pal.accent_rgb)
        a_out = window_alpha(t, t_out - 0.02, dur_total - 0.15, 0.24, 0.20)
        if a_out > 0.01:
            draw_glow_rounded_box(canvas, cam.rect(r_out01), pal.accent_rgb, alpha=a_out, pad=6, radius=28, width=3.2, fill_alpha=0.14)
            draw_inline_pill(canvas, cam.pt(1481, 766), "z ≥ θ → 1  |  否则 → 0", (t - (t_out - 0.02)) / 0.35, a_out, pal.accent_rgb, pal, position="below", font_size=20)
            # Graceful Bezier arc linking 0/1 node back to "导致输出为 1" in top paragraph
            bp = (t - (t_out + 0.12)) / 0.45
            if bp > 0.0:
                draw_bezier_arrow(
                    canvas,
                    cam.pt(1481, 694),
                    cam.pt(1470, 485),
                    cam.pt(1055, 386),
                    progress=bp,
                    alpha=a_out,
                    rgb=pal.accent_rgb,
                    palette=pal,
                    ripple_phase=(t - (t_out + 0.45)) * 1.1 if t > t_out + 0.45 else -1.0,
                )
                draw_highlighter_sweep(canvas, cam.rect(r_out1), bp, a_out * 0.9, pal.accent_rgb, is_dark=False)

        draw_top_progress(canvas, 0, 4, t / dur_total, pal.primary_rgb)
        sub_txt, sub_a = active_subtitle(t, clauses)
        draw_subtitle_ribbon(canvas, sub_txt, sub_a)
        frames.append(canvas)
    return frames


def render_s2_code(slide_bgr: np.ndarray, align: dict, dur_total: float) -> list[np.ndarray]:
    pal = detect_slide_palette(slide_bgr)
    h, w = slide_bgr.shape[:2]
    cam = CameraTransform(w, h, OUT_W, OUT_H)

    t_gw, _ = find_phrase_t(align, "创建画布窗口", 2.64)
    t_click, _ = find_phrase_t(align, "定义鼠标点击回调", 4.98)
    t_add, _ = find_phrase_t(align, "向窗口添加圆点", 8.34)
    t_closure, _ = find_phrase_t(align, "通过闭包", 10.80)
    t_bind, _ = find_phrase_t(align, "把点击事件", 14.10)

    clauses = [
        (0.0, t_gw - 0.15, "再看这段斯坦福交互图形代码 DrawDots。"),
        (t_gw - 0.1, t_click - 0.15, "程序先创建画布窗口 gw，"),
        (t_click - 0.1, t_add - 0.15, "接着定义鼠标点击回调 clickAction。"),
        (t_add - 0.1, t_closure - 0.20, "当执行到向窗口添加圆点时，"),
        (t_closure - 0.15, t_bind - 0.15, "内部函数通过闭包直接访问外部变量 gw，"),
        (t_bind - 0.1, dur_total - 0.25, "最后把点击事件和回调函数完成绑定。"),
    ]

    r_codebox = (158, 306, 1506, 875)
    r_line_gw = (226, 370, 1435, 420)
    r_line_click = (226, 418, 1038, 468)
    r_line_add = (298, 656, 650, 704)
    r_line_bind = (226, 750, 1295, 800)

    r_tok_gw1 = (352, 374, 415, 416)
    r_tok_click1 = (352, 422, 622, 464)
    r_tok_gw2 = (328, 660, 385, 700)
    r_tok_click2 = (950, 754, 1235, 796)

    r_b1 = (152, 902, 1495, 1008)
    r_b1_click = (1124, 906, 1430, 954)
    r_b2 = (152, 1030, 1480, 1148)
    r_b2_gw1 = (1400, 1034, 1465, 1080)
    r_b2_gw2 = (806, 1094, 870, 1140)
    r_b2_closure = (1224, 1094, 1425, 1142)

    n_frames = int(round(dur_total * FPS))
    frames = []
    for fi in range(n_frames):
        t = fi / FPS
        canvas = cam.render_base(slide_bgr, pal.backdrop_bgr)

        # Spotlight softly focuses code box, then opens to include bottom bullet 1 / bullet 2 when referenced
        sp_items = [(cam.rect(r_codebox), ease_out_cubic(t / 0.45), pal.primary_rgb)]
        if t_click + 0.15 <= t <= t_add - 0.20:
            a_b1 = window_alpha(t, t_click + 0.15, t_add - 0.50, 0.25, 0.30)
            sp_items.append((cam.rect(r_b1), a_b1 * 0.92, None))
        if t >= t_closure - 0.20:
            a_b2 = window_alpha(t, t_closure - 0.20, t_bind - 0.15, 0.28, 0.35)
            if a_b2 > 0.01:
                sp_items.append((cam.rect(r_b2), a_b2 * 0.95, pal.accent_rgb))
        draw_spotlight(canvas, sp_items, dim_strength=0.33, feather_px=30, pad=12, radius=14)

        # Smooth Morphing Execution Bar moving through lines 2 -> 3 -> 8 -> 10
        bar_rect = None
        bar_a = 0.0
        bar_rgb = pal.primary_rgb
        if t >= t_gw - 0.15:
            bar_a = ease_out_cubic((t - (t_gw - 0.15)) / 0.25)
            if t < t_click - 0.15:
                bar_rect = r_line_gw
            elif t < t_click + 0.12:
                bar_rect = lerp_rect(r_line_gw, r_line_click, ease_in_out_sine((t - (t_click - 0.15)) / 0.27))
            elif t < t_add - 0.15:
                bar_rect = r_line_click
                bar_rgb = pal.accent_rgb
            elif t < t_add + 0.15:
                bar_rect = lerp_rect(r_line_click, r_line_add, ease_in_out_sine((t - (t_add - 0.15)) / 0.30))
                bar_rgb = pal.primary_rgb
            elif t < t_bind - 0.15:
                bar_rect = r_line_add
                bar_rgb = pal.primary_rgb
            elif t < t_bind + 0.15:
                bar_rect = lerp_rect(r_line_add, r_line_bind, ease_in_out_sine((t - (t_bind - 0.15)) / 0.30))
                bar_rgb = pal.accent_rgb
            else:
                bar_rect = r_line_bind
                bar_rgb = pal.accent_rgb
        if bar_rect is not None and bar_a > 0.01:
            draw_execution_bar(canvas, cam.rect(bar_rect), bar_a, bar_rgb)

        # Paired token underlines & callouts
        # 1) gw creation badge
        a_g1 = window_alpha(t, t_gw - 0.05, t_click - 0.25, 0.22, 0.28)
        if a_g1 > 0.01:
            draw_underline_sweep(canvas, cam.rect(r_tok_gw1), (t - (t_gw - 0.05)) / 0.30, a_g1, pal.primary_rgb)
            draw_inline_pill(canvas, cam.pt(384, 368), "外层局部变量 gw", (t - (t_gw - 0.05)) / 0.30, a_g1, pal.primary_rgb, pal, position="above", font_size=19)

        # 2) clickAction paired highlight (code <-> bullet 1)
        a_c1 = window_alpha(t, t_click - 0.05, t_add - 0.35, 0.22, 0.30)
        if a_c1 > 0.01:
            p_c = (t - (t_click - 0.05)) / 0.35
            draw_underline_sweep(canvas, cam.rect(r_tok_click1), p_c, a_c1, pal.accent_rgb)
            draw_highlighter_sweep(canvas, cam.rect(r_b1_click), p_c, a_c1, pal.accent_rgb, is_dark=False)

        # 3) Closure link: code gw (line 8 + line 2) <-> bottom bullet closure & gw
        a_cl = window_alpha(t, t_closure - 0.15, t_bind - 0.20, 0.25, 0.30)
        if a_cl > 0.01:
            p_cl = (t - (t_closure - 0.15)) / 0.42
            draw_glow_rounded_box(canvas, cam.rect(r_tok_gw1), pal.primary_rgb, alpha=a_cl * 0.85, pad=4, radius=6, width=2.2, fill_alpha=0.14)
            draw_glow_rounded_box(canvas, cam.rect(r_tok_gw2), pal.accent_rgb, alpha=a_cl, pad=4, radius=6, width=2.4, fill_alpha=0.16)
            draw_highlighter_sweep(canvas, cam.rect(r_b2_closure), p_cl, a_cl, pal.accent_rgb, is_dark=False)
            draw_underline_sweep(canvas, cam.rect(r_b2_gw2), p_cl, a_cl, pal.primary_rgb)
            draw_underline_sweep(canvas, cam.rect(r_b2_gw1), p_cl, a_cl, pal.primary_rgb)
            # Clean Bezier curve from gw.add(dot) down to closure along right white corridor
            draw_bezier_arrow(
                canvas,
                cam.pt(390, 682),
                cam.pt(1120, 825),
                cam.pt(1224, 1106),
                progress=p_cl,
                alpha=a_cl,
                rgb=pal.accent_rgb,
                palette=pal,
                label="闭包跨作用域访问 gw",
                ripple_phase=(t - (t_closure + 0.25)) * 1.1 if t > t_closure + 0.25 else -1.0,
            )

        # 4) Final event binding: line 10 clickAction <-> line 3 clickAction along open right white margin
        a_bd = window_alpha(t, t_bind - 0.05, dur_total - 0.15, 0.25, 0.20)
        if a_bd > 0.01:
            p_bd = (t - (t_bind - 0.05)) / 0.42
            draw_glow_rounded_box(canvas, cam.rect(r_tok_click2), pal.accent_rgb, alpha=a_bd, pad=4, radius=6, width=2.4, fill_alpha=0.14)
            draw_glow_rounded_box(canvas, cam.rect(r_tok_click1), pal.accent_rgb, alpha=a_bd * 0.9, pad=4, radius=6, width=2.2, fill_alpha=0.10)
            draw_bezier_arrow(
                canvas,
                cam.pt(1245, 774),
                cam.pt(1470, 585),
                cam.pt(1025, 444),
                progress=p_bd,
                alpha=a_bd,
                rgb=pal.accent_rgb,
                palette=pal,
                label="绑定点击回调",
                ripple_phase=(t - (t_bind + 0.35)) * 1.1 if t > t_bind + 0.35 else -1.0,
            )

        draw_top_progress(canvas, 1, 4, t / dur_total, pal.primary_rgb)
        sub_txt, sub_a = active_subtitle(t, clauses)
        draw_subtitle_ribbon(canvas, sub_txt, sub_a)
        frames.append(canvas)
    return frames


def render_s3_cmb_p3(slide_bgr: np.ndarray, align: dict, dur_total: float) -> list[np.ndarray]:
    pal = detect_slide_palette(slide_bgr)
    h, w = slide_bgr.shape[:2]

    t_sh, _ = find_phrase_t(align, "球谐函数展开温度起伏", 4.20)
    t_cl, _ = find_phrase_t(align, "统计各阶角功率", 6.72)
    t_curve, _ = find_phrase_t(align, "观察绿色实测曲线", 8.34)
    t_deg, _ = find_phrase_t(align, "一度的角尺度", 10.20)
    t_peak, _ = find_phrase_t(align, "出现最高主峰", 13.86)
    t_val, _ = find_phrase_t(align, "幅值接近五千七百", 15.36)

    clauses = [
        (0.0, t_sh - 0.15, "来看暗底的普朗克宇宙微波背景功率谱。"),
        (t_sh - 0.1, t_cl - 0.15, "右上角先按球谐函数展开温度起伏，"),
        (t_cl - 0.1, t_curve - 0.15, "再统计各阶角功率 C(l)。"),
        (t_curve - 0.1, t_deg - 0.15, "观察绿色实测曲线，"),
        (t_deg - 0.1, t_peak - 0.15, "在 1° 的角尺度、即多极矩 l ≈ 200 处，"),
        (t_peak - 0.1, dur_total - 0.25, "出现最高主峰，幅值接近 5700 μK²。"),
    ]

    r_eq_block = (935, 344, 1445, 570)
    r_term1 = (950, 362, 1086, 416)
    r_term2 = (1128, 352, 1434, 456)
    r_eq2 = (1074, 494, 1312, 562)
    r_scale_txt = (878, 725, 1380, 770)

    peak_xy_s = (606.0, 348.0)
    left_ax_x_s = 225.0
    bot_ax_y_s = 945.0
    top_ax_y_s = 294.0

    # On white inner chart of dark slide, deep sky blue & rich amber give supreme contrast
    chart_primary = (2, 132, 199)    # vivid ocean cyan-blue on white chart
    chart_accent = (217, 119, 6)     # rich amber-gold on white chart

    n_frames = int(round(dur_total * FPS))
    frames = []
    for fi in range(n_frames):
        t = fi / FPS

        # Smooth micro-camera zoom into the peak + axes region (1.0 -> 1.24 -> 1.0)
        zoom_u = 0.0
        if t_curve - 0.15 <= t < dur_total - 1.1:
            zoom_u = ease_in_out_sine((t - (t_curve - 0.15)) / 0.95)
        elif t >= dur_total - 1.1:
            zoom_u = 1.0 - ease_in_out_sine((t - (dur_total - 1.1)) / 0.85)
        cam = CameraTransform(
            w, h, OUT_W, OUT_H,
            cx=lerp(w * 0.5, 650.0, zoom_u),
            cy=lerp(h * 0.5, 595.0, zoom_u),
            zoom=lerp(1.0, 1.18, zoom_u),
        )
        canvas = cam.render_base(slide_bgr, pal.backdrop_bgr)

        # Phase 1: Formula term relay spotlight
        a_eq_sp = window_alpha(t, t_sh - 0.25, t_curve - 0.15, 0.30, 0.40)
        if a_eq_sp > 0.01:
            draw_spotlight(
                canvas,
                [(cam.rect(r_eq_block), 1.0, pal.primary_rgb)],
                dim_strength=0.38 * a_eq_sp,
                feather_px=30,
                pad=14,
                radius=14,
            )
            # Term 1 -> Term 2 -> Eq 2 relay
            a_t1 = window_alpha(t, t_sh - 0.12, t_sh + 0.90, 0.20, 0.30)
            a_t2 = window_alpha(t, t_sh + 0.45, t_cl - 0.05, 0.22, 0.30)
            a_e2 = window_alpha(t, t_cl - 0.10, t_curve - 0.15, 0.22, 0.35)
            if a_t1 > 0.01:
                draw_glow_rounded_box(canvas, cam.rect(r_term1), chart_primary, alpha=a_t1, pad=5, radius=8, width=2.6, fill_alpha=0.10)
            if a_t2 > 0.01:
                draw_glow_rounded_box(canvas, cam.rect(r_term2), chart_primary, alpha=a_t2, pad=5, radius=8, width=2.8, fill_alpha=0.10)
            if a_e2 > 0.01:
                draw_glow_rounded_box(canvas, cam.rect(r_eq2), chart_accent, alpha=a_e2, pad=6, radius=10, width=2.8, fill_alpha=0.12)
                draw_inline_pill(canvas, cam.pt(1193, 568), "角功率谱  C(l) = <|a(l,m)|²>", (t - (t_cl - 0.10)) / 0.32, a_e2, pal.accent_rgb, pal, position="below", font_size=19)
                draw_underline_sweep(canvas, cam.rect(r_scale_txt), (t - (t_cl + 0.30)) / 0.40, a_e2 * 0.9, chart_primary, thickness=2.8)

        # Phase 2: Chart Crosshair & Axis Callouts on exact main peak (1°, l≈200, ~5700 μK²)
        a_ch = window_alpha(t, t_deg - 0.18, dur_total - 0.15, 0.25, 0.20)
        if a_ch > 0.01:
            # Subtle spotlight around peak + left/top/bottom axes
            draw_spotlight(
                canvas,
                [(cam.rect((140, 225, 860, 1020)), 1.0, None)],
                dim_strength=0.28 * a_ch,
                feather_px=42,
                pad=10,
                radius=20,
            )
            p_ch = (t - (t_deg - 0.18)) / 0.65
            px, py = cam.pt(*peak_xy_s)
            lx, _ = cam.pt(left_ax_x_s, 0)
            _, by = cam.pt(0, bot_ax_y_s)
            _, ty = cam.pt(0, top_ax_y_s)
            draw_chart_crosshair(
                canvas,
                peak_xy=(px, py),
                left_axis_x=lx,
                bot_axis_y=by,
                top_axis_y=ty,
                progress=p_ch,
                alpha=a_ch,
                rgb=chart_primary,
                accent_rgb=chart_accent,
                palette=pal,
                top_label="角尺度 ≈ 1°",
                left_label="D(l) ≈ 5700 μK²" if t >= t_val - 0.35 else None,
                bot_label="多极矩 l ≈ 200",
                ripple_phase=(t - (t_deg - 0.18)) * 0.9,
            )
            # Peak callout pill right of the peak
            if t >= t_peak - 0.15:
                a_pk = window_alpha(t, t_peak - 0.15, dur_total - 0.15, 0.25, 0.20)
                draw_inline_pill(canvas, (px + 20, py - 10), "第一声学主峰", (t - (t_peak - 0.15)) / 0.30, a_pk, pal.accent_rgb, pal, position="right", font_size=21)

        draw_top_progress(canvas, 2, 4, t / dur_total, pal.primary_rgb)
        sub_txt, sub_a = active_subtitle(t, clauses)
        draw_subtitle_ribbon(canvas, sub_txt, sub_a)
        frames.append(canvas)
    return frames


def render_s4_cmb_p8(slide_bgr: np.ndarray, ref_p3_bgr: np.ndarray, align: dict, dur_total: float) -> list[np.ndarray]:
    pal = detect_slide_palette(slide_bgr)
    h, w = slide_bgr.shape[:2]
    cam = CameraTransform(w, h, OUT_W, OUT_H)

    t_left, _ = find_phrase_t(align, "左侧展示总功率谱", 2.28)
    t_mag, _ = find_phrase_t(align, "底部图例标出了高频扩散截断项", 4.74)
    t_right, _ = find_phrase_t(align, "右侧把阻尼包络单独拆出", 7.68)
    t_bridge, _ = find_phrase_t(align, "共同解释了高多极矩处的快速衰减", 10.56)
    t_pin, _ = find_phrase_t(align, "结合前面第三页的实测主峰", 13.38)
    t_fit, _ = find_phrase_t(align, "理论曲线与观测高度吻合", 15.66)

    clauses = [
        (0.0, t_left - 0.15, "最后对比这两幅理论分解图。"),
        (t_left - 0.1, t_mag - 0.15, "左侧展示总功率谱的各物理成分，"),
        (t_mag - 0.1, t_right - 0.15, "底部图例标出了高频扩散截断项；"),
        (t_right - 0.1, t_bridge - 0.15, "右侧把阻尼包络单独拆出，"),
        (t_bridge - 0.1, t_pin - 0.15, "两者共同解释了高多极矩处的快速衰减。"),
        (t_pin - 0.1, t_fit - 0.15, "结合前面第三页的实测主峰，"),
        (t_fit - 0.1, dur_total - 0.25, "理论曲线与观测高度吻合。"),
    ]

    r_left_panel = (28, 56, 764, 708)
    r_right_panel = (786, 60, 1588, 698)
    r_diff_legend_s = (374, 664, 686, 704)
    r_damping_lbl_s = (870, 74, 1082, 118)

    # Destination rects in 1920x1080 canvas coordinates (strictly in clean black bottom zone below citations!)
    mag_dst_canvas = (260, 735, 890, 960)
    pin_dst_canvas = (1195, 705, 1735, 975)

    n_frames = int(round(dur_total * FPS))
    frames = []
    for fi in range(n_frames):
        t = fi / FPS
        canvas = cam.render_base(slide_bgr, pal.backdrop_bgr)

        # Dual-color split-compare spotlight
        if t >= t_left - 0.20:
            if t < t_right - 0.20:
                a_l = ease_out_cubic((t - (t_left - 0.20)) / 0.35)
                sp_items = [(cam.rect(r_left_panel), a_l, pal.primary_rgb)]
            else:
                u_r = ease_out_cubic((t - (t_right - 0.20)) / 0.38)
                # Left gently steps down to 0.62 reference, Right lights to 1.0 in warm gold!
                sp_items = [
                    (cam.rect(r_left_panel), lerp(1.0, 0.62, u_r), pal.primary_rgb),
                    (cam.rect(r_right_panel), u_r, pal.accent_rgb),
                ]
            draw_spotlight(canvas, sp_items, dim_strength=0.45, feather_px=30, pad=10, radius=14)

        # Glassmorphic Magnifier Pop-out for tiny "Diffusion Cut off" legend!
        a_mag = window_alpha(t, t_mag - 0.15, t_pin - 0.20, 0.24, 0.35)
        if a_mag > 0.01:
            draw_magnifier_popout(
                canvas,
                orig_slide_bgr=slide_bgr,
                src_slide_rect=r_diff_legend_s,
                src_canvas_rect=cam.rect(r_diff_legend_s),
                dst_canvas_rect=mag_dst_canvas,
                progress=(t - (t_mag - 0.15)) / 0.42,
                alpha=a_mag,
                accent_rgb=pal.primary_rgb,
                palette=pal,
                title="局部放大 · 左图底部图例（高频扩散截断）",
            )

        # Right panel "Damping env." highlight + Diff Bridge curve across panels
        a_rt = window_alpha(t, t_right - 0.10, t_pin - 0.15, 0.25, 0.35)
        if a_rt > 0.01:
            draw_glow_rounded_box(canvas, cam.rect(r_damping_lbl_s), pal.accent_rgb, alpha=a_rt, pad=5, radius=8, width=2.6, fill_alpha=0.14)

        a_br = window_alpha(t, t_bridge - 0.15, t_pin - 0.10, 0.25, 0.35)
        if a_br > 0.01:
            draw_bezier_arrow(
                canvas,
                cam.pt(650, 260),
                cam.pt(1015, 110),
                cam.pt(1382, 205),
                progress=(t - (t_bridge - 0.15)) / 0.48,
                alpha=a_br,
                rgb=pal.accent_rgb,
                palette=pal,
                label="高频阻尼衰减对应",
                ripple_phase=(t - (t_bridge + 0.30)) * 1.1 if t > t_bridge + 0.30 else -1.0,
            )

        # Cross-Slide Reference Pin (P3 measured Planck spectrum -> P8 theoretical acoustic peak l_A)
        a_pin = window_alpha(t, t_pin - 0.18, dur_total - 0.15, 0.30, 0.20)
        if a_pin > 0.01:
            draw_cross_slide_pin(
                canvas,
                ref_slide_bgr=ref_p3_bgr,
                ref_focus_norm_xy=(606.0 / 1600.0, 348.0 / 1200.0),
                dst_rect=pin_dst_canvas,
                target_canvas_xy=cam.pt(1268, 174),
                progress=(t - (t_pin - 0.18)) / 0.48,
                alpha=a_pin,
                accent_rgb=pal.accent_rgb,
                palette=pal,
                title="P3 普朗克实测功率谱 (1° 主峰)",
            )
            if t >= t_pin + 0.35:
                draw_laser_ripple(canvas, cam.pt(1268, 174), (t - (t_pin + 0.35)) * 1.0, a_pin, pal.accent_rgb, max_radius=30.0)

        draw_top_progress(canvas, 3, 4, t / dur_total, pal.accent_rgb)
        sub_txt, sub_a = active_subtitle(t, clauses)
        draw_subtitle_ribbon(canvas, sub_txt, sub_a)
        frames.append(canvas)
    return frames


def concat_audio(wav_specs: list[tuple[Path, float]], out_wav: Path) -> None:
    """Pad each WAV to its exact target slide duration and concatenate at 48kHz mono PCM16."""
    import wave

    chunks = []
    sr = 48000
    for wav_p, target_dur in wav_specs:
        with wave.open(str(wav_p), "rb") as wf:
            assert wf.getframerate() == sr and wf.getnchannels() == 1 and wf.getsampwidth() == 2
            pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
        need = int(round(target_dur * sr))
        if len(pcm) < need:
            pcm = np.concatenate([pcm, np.zeros(need - len(pcm), dtype=np.int16)])
        else:
            pcm = pcm[:need]
        chunks.append(pcm)
    full = np.concatenate(chunks)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setparams((1, 2, sr, 0, "NONE", ""))
        wf.writeframes(full.tobytes())


def main() -> None:
    t0 = time.time()
    align_all = json.loads((AUDIO_DIR / "alignment.json").read_text(encoding="utf-8"))
    imgs = {k: cv2.imread(str(p)) for k, p in SLIDE_PATHS.items()}
    for k, im in imgs.items():
        if im is None:
            raise RuntimeError(f"Failed to load slide {k}: {SLIDE_PATHS[k]}")

    durs = {
        "s1_mp": round(align_all["s1_mp"]["duration"] + 0.80, 3),
        "s2_code": round(align_all["s2_code"]["duration"] + 0.80, 3),
        "s3_cmb_p3": round(align_all["s3_cmb_p3"]["duration"] + 0.80, 3),
        "s4_cmb_p8": round(align_all["s4_cmb_p8"]["duration"] + 1.00, 3),
    }

    all_slides_frames = []
    print("Rendering Slide 1 (M-P neuron flow pulses)...", flush=True)
    all_slides_frames.append(render_s1_mp(imgs["s1_mp"], align_all["s1_mp"], durs["s1_mp"]))
    print("Rendering Slide 2 (Stanford DrawDots execution bar & closure)...", flush=True)
    all_slides_frames.append(render_s2_code(imgs["s2_code"], align_all["s2_code"], durs["s2_code"]))
    print("Rendering Slide 3 (Planck CMB dark formula & crosshair)...", flush=True)
    all_slides_frames.append(render_s3_cmb_p3(imgs["s3_cmb_p3"], align_all["s3_cmb_p3"], durs["s3_cmb_p3"]))
    print("Rendering Slide 4 (CMB dual-panel compare, magnifier & cross-slide pin)...", flush=True)
    all_slides_frames.append(render_s4_cmb_p8(imgs["s4_cmb_p8"], imgs["s3_cmb_p3"], align_all["s4_cmb_p8"], durs["s4_cmb_p8"]))

    # Smooth 8-frame crossfade transitions between slides (preserving exact total frame count)
    xf = 8
    merged: list[np.ndarray] = []
    for idx, seg in enumerate(all_slides_frames):
        if idx == 0:
            merged.extend(seg)
        else:
            for k in range(xf):
                u = (k + 1) / float(xf + 1)
                merged[-xf + k] = np.clip(
                    merged[-xf + k].astype(np.float32) * (1.0 - u) + seg[k].astype(np.float32) * u,
                    0, 255,
                ).astype(np.uint8)
            merged.extend(seg[xf:])

    # Sync audio durations to exact post-crossfade frame count
    xf_s = xf / float(FPS)
    wav_specs = [
        (AUDIO_DIR / "s1_mp.wav", durs["s1_mp"] - xf_s * 0.5),
        (AUDIO_DIR / "s2_code.wav", durs["s2_code"] - xf_s),
        (AUDIO_DIR / "s3_cmb_p3.wav", durs["s3_cmb_p3"] - xf_s),
        (AUDIO_DIR / "s4_cmb_p8.wav", durs["s4_cmb_p8"] - xf_s * 0.5),
    ]
    full_wav = OUT_DIR / "showcase_audio.wav"
    concat_audio(wav_specs, full_wav)

    raw_mp4 = OUT_DIR / "visual_cue_showcase_1080p24.mp4"
    print(f"Encoding {len(merged)} frames ({len(merged)/FPS:.2f}s) to {raw_mp4}...", flush=True)
    ff = subprocess.Popen(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS), "-i", "-",
            "-i", str(full_wav),
            "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
            str(raw_mp4),
        ],
        stdin=subprocess.PIPE,
    )
    assert ff.stdin is not None
    for fr in merged:
        ff.stdin.write(fr.tobytes())
    ff.stdin.close()
    if ff.wait(timeout=300) != 0:
        raise RuntimeError("ffmpeg encoding failed")

    # Export 8 hero inspection frames (2 per slide) into a 4x2 contact sheet for visual QA
    qa_dir = OUT_DIR / "qa_frames"
    qa_dir.mkdir(exist_ok=True)
    # Compute offsets
    o0 = 0
    o1 = len(all_slides_frames[0]) - xf
    o2 = o1 + len(all_slides_frames[1]) - xf
    o3 = o2 + len(all_slides_frames[2]) - xf
    picks = [
        ("s1_pulse_z", o0 + int(7.6 * FPS)),
        ("s1_output_link", o0 + int(11.2 * FPS)),
        ("s2_exec_closure", o1 + int(11.8 * FPS)),
        ("s2_exec_bind", o1 + int(15.2 * FPS)),
        ("s3_formula_relay", o2 + int(7.3 * FPS)),
        ("s3_peak_crosshair", o2 + int(15.8 * FPS)),
        ("s4_magnifier_popout", o3 + int(6.2 * FPS)),
        ("s4_bridge_and_pin", o3 + int(16.0 * FPS)),
    ]
    tiles = []
    for label, fidx in picks:
        fidx = max(0, min(len(merged) - 1, fidx))
        fr = merged[fidx]
        cv2.imwrite(str(qa_dir / f"{label}.jpg"), fr, [cv2.IMWRITE_JPEG_QUALITY, 92])
        tiles.append(cv2.resize(fr, (640, 360), interpolation=cv2.INTER_AREA))
    grid = np.vstack([np.hstack(tiles[i : i + 2]) for i in range(0, 8, 2)])
    cv2.imwrite(str(OUT_DIR / "qa_contact_sheet_8frames.jpg"), grid, [cv2.IMWRITE_JPEG_QUALITY, 90])

    print(f"DONE in {time.time() - t0:.1f}s -> {raw_mp4} ({raw_mp4.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
