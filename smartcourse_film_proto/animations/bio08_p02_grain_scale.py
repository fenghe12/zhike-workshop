#!/usr/bin/env python3
"""Custom mechanism animation for Course 08 Biology Slide 2:
Scale-dependent landscape perception (Red-tailed Hawk 8 km vs Carolina Wren 0.2 km, Hostetler & Holling 2000).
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
    draw_math,
    draw_slide_heading,
    draw_text,
    draw_wrapped_math,
    glow,
    intro,
    line,
    load_skia_image,
    mix,
    panel,
    paint,
    pop_begin,
    pop_end,
    traveling_pulse,
)
from themes import Theme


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
    """Animated isometric-feel ecological patch map illustrating coarse (8 km) vs fine (0.2 km) grain."""
    panel(canvas, x, y, w, h, theme, r=20, light=False, active=active, a=a)
    # Interior map viewport
    mx, my, mw, mh = x + 20, y + 66, w - 40, h - 134
    box(canvas, mx, my, mw, mh, 14, "#041815", 0.92 * a)

    canvas.save()
    canvas.clipRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(mx, my, mw, mh), 14, 14), doAntiAlias=True)

    # Subtle terrain grid
    step = 26 if fine_grain else 52
    for gx in range(int(mx), int(mx + mw), step):
        line(canvas, gx, my, gx, my + mh, theme.ice, 0.08 * a, 1.0)
    for gy in range(int(my), int(my + mh), step):
        line(canvas, mx, gy, mx + mw, gy, theme.ice, 0.08 * a, 1.0)

    if not fine_grain:
        # Coarse landscape (8 km): broad tracts, forest corridor, home range box, small zoom target
        # River / forest patches
        box(canvas, mx + 26, my + 24, 170, 96, 32, "#134e4a", 0.72 * a)
        box(canvas, mx + 230, my + 48, 220, 128, 42, "#166534", 0.65 * a)
        box(canvas, mx + 92, my + 146, 260, 74, 28, "#0f766e", 0.58 * a)
        # Tract outer dashed boundary
        box(canvas, mx + 18, my + 16, mw - 36, mh - 32, 12, theme.ice, 0.35 * a, 1.6)
        # Home range animated scanning radar circle + sweeping patrol arc for Red-tailed Hawk
        cx = mx + mw * 0.50 + 135 * math.sin(t * 0.72)
        cy = my + mh * 0.50 + 26 * math.cos(t * 0.58)
        r_scan = 54 + 10 * math.sin(t * 1.9)
        glow(canvas, cx, cy, r_scan * 1.38, theme.highlight, 0.28 * a)
        dot(canvas, cx, cy, r_scan, theme.highlight, 0.86 * a, stroke=2.6)
        dot(canvas, cx, cy, 7.0, theme.highlight, a)
        # Expanding radar ping ring for continuous visual clarity across all beats
        ping = (t * 0.65) % 1.0
        dot(canvas, cx, cy, r_scan * (0.3 + 0.9 * ping), theme.accent, (1.0 - ping) * 0.72 * a, stroke=2.0)
        # Highlighted zoomed patch (0.2 km nested inside 8 km!)
        zx, zy, zw, zh = mx + mw * 0.57, my + mh * 0.52, 42, 32
        pulse = 0.65 + 0.35 * math.sin(t * 4.0)
        box(canvas, zx, zy, zw, zh, 6, theme.accent, 0.35 * pulse * a)
        box(canvas, zx, zy, zw, zh, 6, theme.accent, 0.95 * a, 2.4)
        draw_text(canvas, "Tract / Home Range", mx + 28, my + 40, 18, theme.ice, True, a=0.88 * a)
    else:
        # Fine-grained landscape (0.2 km): individual trees, yard patches, shrubs & foraging micro-patches
        # Road stripe
        line(canvas, mx - 10, my + mh * 0.78, mx + mw + 10, my + mh * 0.56, "#475569", 0.75 * a, 18.0)
        line(canvas, mx - 10, my + mh * 0.78, mx + mw + 10, my + mh * 0.56, "#cbd5e1", 0.55 * a, 1.8)
        # Micro food & habitat patches (individual trees & gardens)
        tree_pts = [
            (0.18, 0.28, 22), (0.30, 0.22, 18), (0.44, 0.34, 24), (0.62, 0.26, 20),
            (0.76, 0.32, 25), (0.24, 0.54, 19), (0.52, 0.52, 22), (0.82, 0.58, 18),
            (0.36, 0.80, 20), (0.68, 0.82, 21),
        ]
        for idx, (ux, uy, rad) in enumerate(tree_pts):
            tx, ty = mx + mw * ux, my + mh * uy
            lit = 0.5 + 0.5 * math.sin(t * 2.4 + idx * 0.7)
            glow(canvas, tx, ty, rad * 1.6, theme.accent, 0.16 * lit * a)
            dot(canvas, tx, ty, rad, "#15803d", 0.82 * a)
            dot(canvas, tx, ty, rad * 0.55, theme.accent, (0.35 + 0.4 * lit) * a)
        # Moving Carolina Wren foraging hop path across micro patches (active continuous foraging wave)
        hops = [(0.18, 0.28), (0.44, 0.34), (0.76, 0.32), (0.82, 0.58), (0.52, 0.52), (0.24, 0.54)]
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
        glow(canvas, wx, wy, 36, theme.highlight, 0.55 * a)
        dot(canvas, wx, wy, 14 + 6 * math.sin(t * 4.5), theme.accent, 0.55 * a, stroke=2.2)
        dot(canvas, wx, wy, 8.0, theme.highlight, a)
        draw_text(canvas, "Micro Habitat & Food Patches", mx + 24, my + 36, 18, theme.accent, True, a=0.92 * a)

    canvas.restore()

    # Header inside tile
    badge_txt = "红尾鹰 Red-tailed Hawk" if not fine_grain else "卡罗来纳鹪鹩 Carolina Wren"
    scale_txt = "8 km" if not fine_grain else "0.2 km"
    box(canvas, x + 20, y + 16, 122, 34, 17, theme.amber if active else theme.primary, a)
    draw_en(canvas, scale_txt, x + 81, y + 40, sz=20, c=theme.white, a=a, align=0.5)
    draw_text(canvas, badge_txt, x + 156, y + 42, 24, theme.white, True, maxw=w - 180, a=a)

    # Bottom dynamic scale bar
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
    draw_slide_heading(canvas, theme, spec.get("headline", "尺度依赖的景观结构感知"), spec.get("subhead", "SCALE-DEPENDENT LANDSCAPE PERCEPTION · HOSTETLER & HOLLING (2000)"), t)
    bi = active_beat_index(beat_times, t)

    # Left column: Top (8 km Hawk) -> animated zoom beam -> Bottom (0.2 km Wren)
    a1 = intro(t, 0.08, 0.48)
    _draw_scale_landscape_tile(canvas, 96, 260, 740, 302, theme, t, fine_grain=False, active=(bi == 0), a=a1)

    b2_start = beat_times[1][0] if len(beat_times) > 1 else 2.2
    a2 = intro(t, max(0.35, b2_start - 0.3), 0.55)
    # Zoom connector beam from Hawk's small patch down to Wren's fine-grained map
    arrow(canvas, 466, 566, 466, 608, a2, theme.accent, w=4.5, head=16, a=a2)
    traveling_pulse(canvas, 466, 566, 466, 608, t, theme.highlight, speed=1.1, a=a2)
    box(canvas, 492, 570, 198, 32, 16, theme.dark_glass, 0.92 * a2)
    draw_en(canvas, "40x SCALE ZOOM", 591, 593, sz=17, c=theme.highlight, a=a2, align=0.5)

    _draw_scale_landscape_tile(canvas, 96, 612, 740, 302, theme, t, fine_grain=True, active=(bi >= 1), a=a2)

    # Right column: Original reference figure with synchronized callout panel (no awkward white side bars)
    a_r = intro(t, 0.20, 0.50)
    rx, rw = 876, 948
    panel(canvas, rx, 260, rw, 356, theme, r=22, light=False, a=a_r)
    # Left metadata & active-region guide inside the dark showcase panel
    gx_info = rx + 24
    gw_info = 356
    box(canvas, gx_info, 282, 186, 30, 15, theme.primary, 0.92 * a_r)
    draw_text(canvas, "原课件教材图示", gx_info + 93, 303, 17, theme.white, True, align=0.5, a=a_r)
    draw_en(canvas, "Hostetler & Holling (2000)", gx_info, 340, sz=18, c=theme.accent, a=0.92 * a_r)

    # Top pointer card -> Hawk 8 km half
    p1_act = (bi == 0)
    box(canvas, gx_info, 362, gw_info, 96, 14, theme.amber if p1_act else "#092a25", (0.24 if p1_act else 0.85) * a_r)
    box(canvas, gx_info, 362, gw_info, 96, 14, theme.highlight if p1_act else theme.ice, (0.90 if p1_act else 0.22) * a_r, 2.0 if p1_act else 1.2)
    draw_text(canvas, "上层视图 · 8 km 粗粒度", gx_info + 16, 396, 21, theme.highlight if p1_act else theme.white, True, a=a_r)
    draw_text(canvas, "红尾鹰跨越林地与田野的大范围视野", gx_info + 16, 430, 18, theme.ice, False, maxw=gw_info - 32, a=0.92 * a_r)

    # Bottom pointer card -> Wren 0.2 km half
    p2_act = (bi >= 1)
    box(canvas, gx_info, 476, gw_info, 96, 14, theme.primary if p2_act else "#092a25", (0.38 if p2_act else 0.85) * a_r)
    box(canvas, gx_info, 476, gw_info, 96, 14, theme.accent if p2_act else theme.ice, (0.95 if p2_act else 0.22) * a_r, 2.0 if p2_act else 1.2)
    draw_text(canvas, "下层视图 · 0.2 km 细粒度", gx_info + 16, 510, 21, theme.accent if p2_act else theme.white, True, a=a_r)
    draw_text(canvas, "鹪鹩聚焦单株乔木与道路周边微斑块", gx_info + 16, 544, 18, theme.ice, False, maxw=gw_info - 32, a=0.92 * a_r)

    # Original figure neatly framed on the right (matches its natural aspect ratio)
    fx, fy, fw, fh = rx + 408, 278, rw - 428, 320
    img_path = assets.get("img_1") or assets.get("slide_png", "")
    img = load_skia_image(img_path)
    if img is not None:
        draw_image_fit(canvas, img, fx, fy, fw, fh, r=14, zoom=1.08, a=a_r, bg_fill="#ffffff")
    # Active half highlight bracket on the original figure + horizontal link arrows
    if p1_act:
        box(canvas, fx + 8, fy + 6, fw - 16, fh * 0.47, 10, theme.amber, 0.92 * a_r, 3.0)
        arrow(canvas, gx_info + gw_info + 4, 410, fx + 4, 360, a_r, theme.highlight, w=3.2, head=11, a=a_r)
    else:
        box(canvas, fx + 8, fy + fh * 0.50, fw - 16, fh * 0.47, 10, theme.primary, 0.92 * a_r, 3.0)
        arrow(canvas, gx_info + gw_info + 4, 524, fx + 4, 514, a_r, theme.accent, w=3.2, head=11, a=a_r)

    # Bottom right: 4-level hierarchy bar (Tract -> Home Range -> Habitat Patches -> Food Patches) + ratio comparison
    panel(canvas, rx, 636, rw, 278, theme, r=22, light=True, active=(bi >= 1), a=a_r)
    draw_text(canvas, "同一景观的四级空间尺度（随物种体型与活动半径缩放）", rx + 26, 680, 26, theme.ink, True, maxw=rw - 52, a=a_r)

    levels = [
        ("Tract", "景观区域"),
        ("Home Range", "活动家域"),
        ("Habitat Patches", "生境斑块"),
        ("Food Patches", "觅食斑块"),
    ]
    lw_box = (rw - 52 - 3 * 24) / 4.0
    # Active focus sweep progresses across the 4 hierarchy levels throughout the full slide duration
    active_lvl = min(3, int(clamp(t / max(dur * 0.88, 1.0)) * 4.0))
    for i, (en_l, zh_l) in enumerate(levels):
        li = intro(t, 0.45 + i * 0.35, 0.45)
        lx = rx + 26 + i * (lw_box + 24)
        ly = 706
        is_lvl_act = (i == active_lvl)
        bg_c = theme.amber if is_lvl_act else (theme.primary if i < 2 else theme.secondary)
        box(canvas, lx, ly, lw_box, 88, 14, bg_c, li)
        if is_lvl_act:
            box(canvas, lx - 3, ly - 3, lw_box + 6, 94, 16, theme.highlight, 0.92 * li, 2.8)
        draw_en(canvas, en_l, lx + lw_box * 0.5, ly + 36, sz=17, c=theme.white if is_lvl_act else theme.highlight, a=li, align=0.5, maxw=lw_box - 12)
        draw_text(canvas, zh_l, lx + lw_box * 0.5, ly + 68, 22, theme.white, True, align=0.5, a=li)
        if i < 3:
            arrow(canvas, lx + lw_box + 2, ly + 44, lx + lw_box + 22, ly + 44, li, theme.amber, w=3.0, head=10, a=li)
            if i == active_lvl:
                traveling_pulse(canvas, lx + lw_box + 2, ly + 44, lx + lw_box + 22, ly + 44, t, theme.highlight, speed=1.4, a=li)

    # Quantitative ratio bar comparing 8 km vs 0.2 km (progressive sweep across slide duration)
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
