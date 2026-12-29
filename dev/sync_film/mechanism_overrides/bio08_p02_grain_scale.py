#!/usr/bin/env python3
"""Isolated sync_film override for Course 08 Biology Slide 2 (Scale-dependent Landscape Perception):
Fixes:
1. Strict zero-cropping (`zoom=1.0`) on Hostetler & Holling (2000) figure, and replaces thick boxes
   bisecting '8 km' / '0.2 km' with smooth non-occluding lamp-spotlight dimming strictly on the inactive half!
2. Keeps moving hawk radar reticle and green tree patch nodes strictly below top label banner (with dark pill
   backing behind 'Tract / Home Range' and 'Micro Habitat & Food Patches') -> ZERO text overlap!
"""
from __future__ import annotations

import math
from typing import Any

import skia as sk

from skia_primitives import (
    active_beat_index,
    arrow,
    box,
    clamp,
    dot,
    draw_en,
    draw_image_fit,
    draw_slide_heading,
    draw_text,
    glow,
    intro,
    line,
    load_skia_image,
    mix,
    panel,
    traveling_pulse,
)
from themes import Theme

from dev.sync_film.skia_visual_cues import draw_skia_outer_spotlight


def _draw_scale_landscape_tile(
    canvas: sk.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    theme: Theme,
    t: float,
    fine_grain: bool,
    active: bool,
    a: float,
) -> None:
    panel(canvas, x, y, w, h, theme, r=20, light=False, active=active, a=a)
    mx, my, mw, mh = x + 20, y + 66, w - 40, h - 134
    box(canvas, mx, my, mw, mh, 14, "#041815", 0.92 * a)

    canvas.save()
    canvas.clipRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(mx, my, mw, mh), 14, 14), doAntiAlias=True)

    step = 26 if fine_grain else 52
    for gx in range(int(mx), int(mx + mw), step):
        line(canvas, gx, my, gx, my + mh, theme.ice, 0.08 * a, 1.0)
    for gy in range(int(my), int(my + mh), step):
        line(canvas, mx, gy, mx + mw, gy, theme.ice, 0.08 * a, 1.0)

    if not fine_grain:
        box(canvas, mx + 26, my + 48, 170, 82, 28, "#134e4a", 0.72 * a)
        box(canvas, mx + 230, my + 52, 220, 112, 36, "#166534", 0.65 * a)
        box(canvas, mx + 92, my + 128, 260, 62, 24, "#0f766e", 0.58 * a)
        box(canvas, mx + 18, my + 16, mw - 36, mh - 32, 12, theme.ice, 0.35 * a, 1.6)
        # Keep hawk radar strictly below top-left label pill (cy >= my + 106, radius <= 42) -> ZERO overlap!
        cx = mx + mw * 0.56 + 115 * math.sin(t * 0.72)
        cy = my + mh * 0.64 + 14 * math.cos(t * 0.58)
        r_scan = 38 + 6 * math.sin(t * 1.9)
        glow(canvas, cx, cy, r_scan * 1.32, theme.highlight, 0.26 * a)
        dot(canvas, cx, cy, r_scan, theme.highlight, 0.86 * a, stroke=2.4)
        dot(canvas, cx, cy, 6.5, theme.highlight, a)
        ping = (t * 0.65) % 1.0
        dot(canvas, cx, cy, r_scan * (0.3 + 0.85 * ping), theme.accent, (1.0 - ping) * 0.70 * a, stroke=2.0)
        zx, zy, zw, zh = mx + mw * 0.62, my + mh * 0.58, 42, 32
        pulse = 0.65 + 0.35 * math.sin(t * 4.0)
        box(canvas, zx, zy, zw, zh, 6, theme.accent, 0.35 * pulse * a)
        box(canvas, zx, zy, zw, zh, 6, theme.accent, 0.95 * a, 2.4)
        # Clean pill backing for top-left label -> 100% crisp legibility!
        box(canvas, mx + 14, my + 10, 214, 30, 10, "#041815", 0.92 * a)
        draw_text(canvas, "Tract / Home Range", mx + 24, my + 31, 18, theme.ice, True, a=0.95 * a)
    else:
        line(canvas, mx - 10, my + mh * 0.82, mx + mw + 10, my + mh * 0.60, "#475569", 0.75 * a, 16.0)
        line(canvas, mx - 10, my + mh * 0.82, mx + mw + 10, my + mh * 0.60, "#cbd5e1", 0.55 * a, 1.8)
        # Place ALL micro-patch trees & foraging path strictly below y=0.38 so top-left label is 100% clear!
        tree_pts = [
            (0.18, 0.44, 18), (0.34, 0.40, 17), (0.50, 0.46, 20), (0.66, 0.38, 19),
            (0.80, 0.42, 21), (0.24, 0.66, 18), (0.52, 0.64, 20), (0.82, 0.68, 18),
            (0.38, 0.84, 17), (0.68, 0.84, 18),
        ]
        for idx, (ux, uy, rad) in enumerate(tree_pts):
            tx, ty = mx + mw * ux, my + mh * uy
            lit = 0.5 + 0.5 * math.sin(t * 2.4 + idx * 0.7)
            glow(canvas, tx, ty, rad * 1.5, theme.accent, 0.16 * lit * a)
            dot(canvas, tx, ty, rad, "#15803d", 0.82 * a)
            dot(canvas, tx, ty, rad * 0.52, theme.accent, (0.35 + 0.4 * lit) * a)
        hops = [(0.18, 0.44), (0.50, 0.46), (0.80, 0.42), (0.82, 0.68), (0.52, 0.64), (0.24, 0.66)]
        seg_f = (t * 0.75) % len(hops)
        hi = int(seg_f)
        hf = seg_f - hi
        p0 = hops[hi]
        p1 = hops[(hi + 1) % len(hops)]
        wx = mx + mw * mix(p0[0], p1[0], hf)
        wy = my + mh * mix(p0[1], p1[1], hf)
        for k in range(len(hops)):
            q0 = hops[k]
            q1 = hops[(k + 1) % len(hops)]
            line(canvas, mx + mw * q0[0], my + mh * q0[1], mx + mw * q1[0], my + mh * q1[1], theme.highlight, 0.42 * a, 1.8)
        glow(canvas, wx, wy, 34, theme.highlight, 0.52 * a)
        dot(canvas, wx, wy, 13 + 5 * math.sin(t * 4.5), theme.accent, 0.55 * a, stroke=2.2)
        dot(canvas, wx, wy, 7.5, theme.highlight, a)
        box(canvas, mx + 14, my + 10, 294, 30, 10, "#041815", 0.94 * a)
        draw_text(canvas, "Micro Habitat & Food Patches", mx + 24, my + 31, 18, theme.accent, True, a=0.96 * a)

    canvas.restore()

    badge_txt = "红尾鹰 Red-tailed Hawk" if not fine_grain else "卡罗来纳鹪鹩 Carolina Wren"
    scale_txt = "8 km" if not fine_grain else "0.2 km"
    box(canvas, x + 20, y + 16, 122, 34, 17, theme.amber if active else theme.primary, a)
    draw_en(canvas, scale_txt, x + 81, y + 40, sz=20, c=theme.white, a=a, align=0.5)
    draw_text(canvas, badge_txt, x + 156, y + 42, 24, theme.white, True, maxw=w - 180, a=a)

    sy = y + h - 38
    bar_len = (w - 180) * (1.0 if not fine_grain else 0.35 + 0.12 * math.sin(t * 2.0))
    line(canvas, x + 28, sy, x + 28 + bar_len, sy, theme.highlight if not fine_grain else theme.accent, a, 4.0)
    line(canvas, x + 28, sy - 9, x + 28, sy + 9, theme.white, a, 2.4)
    line(canvas, x + 28 + bar_len, sy - 9, x + 28 + bar_len, sy + 9, theme.white, a, 2.4)
    lbl = "粗粒度宏观视野（跨数公里觅食与栖息区）" if not fine_grain else "细粒度微尺度感知（40× 放大，精确到单株灌木与庭院）"
    draw_text(canvas, lbl, x + 28, sy - 14, 19, theme.ice, False, maxw=w - 56, a=0.92 * a)


def render_mechanism(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
) -> None:
    draw_slide_heading(
        canvas,
        theme,
        spec.get("headline", "尺度依赖的景观结构感知"),
        spec.get("subhead", "SCALE-DEPENDENT LANDSCAPE PERCEPTION · HOSTETLER & HOLLING (2000)"),
        t,
    )
    bi = max(0, active_beat_index(beat_times, t))

    a1 = intro(t, 0.08, 0.48)
    _draw_scale_landscape_tile(canvas, 96, 260, 740, 302, theme, t, fine_grain=False, active=(bi == 0), a=a1)

    b2_start = beat_times[1][0] if len(beat_times) > 1 else 2.2
    a2 = intro(t, max(0.35, b2_start - 0.3), 0.55)
    arrow(canvas, 466, 566, 466, 608, a2, theme.accent, w=4.5, head=16, a=a2)
    traveling_pulse(canvas, 466, 566, 466, 608, t, theme.highlight, speed=1.1, a=a2)
    box(canvas, 492, 570, 198, 32, 16, theme.dark_glass, 0.92 * a2)
    draw_en(canvas, "40x SCALE ZOOM", 591, 593, sz=17, c=theme.highlight, a=a2, align=0.5)

    _draw_scale_landscape_tile(canvas, 96, 612, 740, 302, theme, t, fine_grain=True, active=(bi >= 1), a=a2)

    a_r = intro(t, 0.20, 0.50)
    rx, rw = 876, 948
    panel(canvas, rx, 260, rw, 356, theme, r=22, light=False, a=a_r)
    gx_info = rx + 24
    gw_info = 356
    box(canvas, gx_info, 282, 186, 30, 15, theme.primary, 0.92 * a_r)
    draw_text(canvas, "原课件教材图示", gx_info + 93, 303, 17, theme.white, True, align=0.5, a=a_r)
    draw_en(canvas, "Hostetler & Holling (2000)", gx_info, 340, sz=18, c=theme.accent, a=0.92 * a_r)

    p1_act = bi == 0
    box(canvas, gx_info, 362, gw_info, 96, 14, theme.amber if p1_act else "#092a25", (0.24 if p1_act else 0.85) * a_r)
    box(canvas, gx_info, 362, gw_info, 96, 14, theme.highlight if p1_act else theme.ice, (0.90 if p1_act else 0.22) * a_r, 2.0 if p1_act else 1.2)
    draw_text(canvas, "上层视图 · 8 km 粗粒度", gx_info + 16, 396, 21, theme.highlight if p1_act else theme.white, True, a=a_r)
    draw_text(canvas, "红尾鹰跨越林地与田野的大范围视野", gx_info + 16, 430, 18, theme.ice, False, maxw=gw_info - 32, a=0.92 * a_r)

    p2_act = bi >= 1
    box(canvas, gx_info, 476, gw_info, 96, 14, theme.primary if p2_act else "#092a25", (0.38 if p2_act else 0.85) * a_r)
    box(canvas, gx_info, 476, gw_info, 96, 14, theme.accent if p2_act else theme.ice, (0.95 if p2_act else 0.22) * a_r, 2.0 if p2_act else 1.2)
    draw_text(canvas, "下层视图 · 0.2 km 细粒度", gx_info + 16, 510, 21, theme.accent if p2_act else theme.white, True, a=a_r)
    draw_text(canvas, "鹪鹩聚焦单株乔木与道路周边微斑块", gx_info + 16, 544, 18, theme.ice, False, maxw=gw_info - 32, a=0.92 * a_r)

    # Strict zoom=1.0 zero cropping + clean soft spotlight dimming ONLY inactive half (NO stroke crossing '8 km' or '0.2 km'!)
    fx, fy, fw, fh = rx + 408, 278, rw - 428, 320
    img_path = assets.get("img_1") or assets.get("slide_png", "")
    img = load_skia_image(img_path)
    if img is not None:
        draw_image_fit(canvas, img, fx, fy, fw, fh, r=14, zoom=1.0, a=a_r, bg_fill="#ffffff")
    rel_a = clamp((dur - t) / 0.55) if dur > 1.0 else 1.0
    if p1_act:
        draw_skia_outer_spotlight(
            canvas,
            (fx, fy, fw, fh),
            [(fx, fy, fw, fh * 0.525)],
            dim_alpha=0.28 * a_r * rel_a,
            pad_px=0.0,
            corner_r=0.0,
            blur_sigma=4.0,
            stage_corner_r=14.0,
        )
        arrow(canvas, gx_info + gw_info + 4, 410, fx + 4, 360, a_r, theme.highlight, w=3.2, head=11, a=a_r)
    else:
        draw_skia_outer_spotlight(
            canvas,
            (fx, fy, fw, fh),
            [(fx, fy + fh * 0.495, fw, fh * 0.505)],
            dim_alpha=0.28 * a_r * rel_a,
            pad_px=0.0,
            corner_r=0.0,
            blur_sigma=4.0,
            stage_corner_r=14.0,
        )
        arrow(canvas, gx_info + gw_info + 4, 524, fx + 4, 514, a_r, theme.accent, w=3.2, head=11, a=a_r)

    panel(canvas, rx, 636, rw, 278, theme, r=22, light=True, active=(bi >= 1 and t >= 1.85), a=a_r)
    draw_text(canvas, "同一景观的四级空间尺度（随物种体型与活动半径缩放）", rx + 26, 680, 26, theme.ink, True, maxw=rw - 52, a=a_r)

    levels = [
        ("Tract", "景观区域"),
        ("Home Range", "活动家域"),
        ("Habitat Patches", "生境斑块"),
        ("Food Patches", "觅食斑块"),
    ]
    lw_box = (rw - 52 - 3 * 24) / 4.0
    # Do not highlight any hierarchy box until all 4 boxes have finished revealing (t >= 1.95s)!
    active_lvl = min(3, int(clamp((t - 1.95) / max(dur * 0.90 - 1.95, 1.0)) * 4.0)) if t >= 1.95 else -1
    for i, (en_l, zh_l) in enumerate(levels):
        li = intro(t, 0.45 + i * 0.35, 0.45)
        if li <= 0.01:
            continue
        lx = rx + 26 + i * (lw_box + 24)
        ly = 706
        is_lvl_act = (i == active_lvl) and (li >= 0.99)
        bg_c = theme.amber if is_lvl_act else (theme.primary if i < 2 else theme.secondary)
        box(canvas, lx, ly, lw_box, 88, 14, bg_c, li)
        if is_lvl_act:
            box(canvas, lx - 3, ly - 3, lw_box + 6, 94, 16, theme.highlight, 0.92 * li, 2.8)
        draw_en(canvas, en_l, lx + lw_box * 0.5, ly + 36, sz=17, c=theme.white if is_lvl_act else theme.highlight, a=li, align=0.5, maxw=lw_box - 12)
        draw_text(canvas, zh_l, lx + lw_box * 0.5, ly + 68, 22, theme.white, True, align=0.5, a=li)
        if i < 3:
            # Gate connector arrow on NEXT box appearing so no arrow EVER points into empty white space!
            li_next = intro(t, 0.45 + (i + 1) * 0.35, 0.45)
            if li_next > 0.05:
                arrow(canvas, lx + lw_box + 2, ly + 44, lx + lw_box + 22, ly + 44, li_next, theme.amber, w=3.0, head=10, a=li_next)
                if i == active_lvl:
                    traveling_pulse(canvas, lx + lw_box + 2, ly + 44, lx + lw_box + 22, ly + 44, t, theme.highlight, speed=1.4, a=li_next)

    bar_y = 834
    draw_text(canvas, "空间尺度比：8 km : 0.2 km = 40 : 1", rx + 26, bar_y, 23, theme.ink, True, a=a_r)
    bar_x0, bar_max = rx + 26, rw - 52
    box(canvas, bar_x0, bar_y + 18, bar_max, 22, 11, theme.paper_alt, a_r)
    fill_w = bar_max * clamp(intro(t, 0.3, dur * 0.72))
    box(canvas, bar_x0, bar_y + 18, fill_w, 22, 11, theme.amber, a_r)
    if fill_w > 30:
        traveling_pulse(canvas, bar_x0, bar_y + 29, bar_x0 + fill_w, bar_y + 29, t, theme.white, speed=0.55, a=a_r)
    wren_w = max(22.0, bar_max * (0.2 / 8.0))
    box(canvas, bar_x0, bar_y + 46, wren_w * 3.0, 16, 8, theme.secondary, a_r)
    draw_text(canvas, "红尾鹰 8 km（满格） vs 鹪鹩 0.2 km（仅占 2.5%）", bar_x0 + wren_w * 3.0 + 16, bar_y + 60, 19, theme.ink_sub, False, a=a_r)
