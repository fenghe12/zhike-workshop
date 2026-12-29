#!/usr/bin/env python3
"""Isolated sync_film override for Course 08 Biology Slide 3 (r-selected vs K-selected):
Fixes:
1. Locks vertical comparison scanline & probe dot strictly to the already-drawn K-curve tip (`last_kx, last_ky`)
   -> ZERO floating dot in empty black space ahead of the curve!
2. Smooth C^1 r-selected boom peak (sin^1.8 surge matches cos(0) horizontal tangent at u=0.38 -> ZERO triangular cusp!).
3. Smooth K-selected logistic S-curve (`0.05 + 0.65 / (1 + exp(-8.5*(u-0.42)))` -> ZERO flat-clamped sharp elbow!).
4. Consistent capitalization: 'Ants' & 'Bears' matching 'Weeds' & 'Trees'.
"""
from __future__ import annotations

import math
from typing import Any

import skia as sk

from skia_primitives import (
    active_beat_index,
    box,
    clamp,
    dot,
    draw_en,
    draw_math,
    draw_slide_heading,
    draw_text,
    glow,
    intro,
    line,
    paint,
    panel,
    pop_begin,
    pop_end,
)
from themes import Theme

from dev.sync_film.skia_visual_cues import draw_skia_card_spotlights, ease_in_out_sine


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
        spec.get("headline", "r-策略与 K-策略生活史机制对比"),
        spec.get("subhead", "OPPORTUNISTIC EXPONENTIAL GROWTH VS EQUILIBRIUM LOGISTIC DYNAMICS"),
        t,
    )
    bi = max(0, active_beat_index(beat_times, t))

    a_g = intro(t, 0.05, 0.45)
    gx, gy, gw, gh = 96, 262, 820, 646
    panel(canvas, gx, gy, gw, gh, theme, r=24, light=False, active=True, a=a_g)
    draw_text(canvas, "种群数量动态模拟  N(t)", gx + 32, gy + 50, 28, theme.white, True, a=a_g)
    draw_en(canvas, "POPULATION TRAJECTORY", gx + gw - 32, gy + 48, sz=17, c=theme.accent, a=0.82 * a_g, align=1.0)

    px, py, pw, ph = gx + 88, gy + 94, gw - 134, 420
    box(canvas, px, py, pw, ph, 14, "#041614", 0.90 * a_g)

    for k in range(1, 5):
        gy_i = py + ph * (k / 5.0)
        line(canvas, px, gy_i, px + pw, gy_i, theme.ice, 0.10 * a_g, 1.0)
    line(canvas, px, py + ph, px + pw, py + ph, theme.ice, 0.72 * a_g, 2.4)
    line(canvas, px, py, px, py + ph, theme.ice, 0.72 * a_g, 2.4)
    draw_math(canvas, "N", px - 36, py + 24, sz=26, c=theme.ice, bold=True, a=a_g)
    draw_math(canvas, "t (时间)", px + pw - 20, py + ph + 34, sz=22, c=theme.ice, align=1.0, a=a_g)

    ky = py + ph * 0.30
    for seg in range(0, int(pw), 24):
        line(canvas, px + seg, ky, min(px + pw, px + seg + 14), ky, theme.accent, 0.78 * a_g, 2.2)

    prog_r = clamp(intro(t, 0.35, dur * 0.50))
    b_k_start = beat_times[1][0] if len(beat_times) > 1 else dur * 0.45
    prog_k = clamp(intro(t, max(0.6, b_k_start - 0.15), dur * 0.46))

    if prog_k > 0.35:
        band_a = clamp((prog_k - 0.35) / 0.4) * (0.14 + 0.06 * math.sin(t * 2.8))
        box(canvas, px + 2, ky - 22, pw - 4, 44, 8, theme.accent, band_a * a_g)

    # Smooth C^1 r-selected curve (zero cusp at u=0.38!)
    n_pts = 160
    if prog_r > 0.02:
        pth_r = sk.Path()
        max_i = max(2, int(n_pts * prog_r))
        last_rx, last_ry = px, py + ph - 12
        for i in range(max_i):
            u = i / (n_pts - 1)
            if u < 0.38:
                # sin(pi/2 * u/0.38)^1.8 has slope == 0 at u=0.38, joining cos(0) smoothly with ZERO cusp!
                val = 0.05 + 0.87 * (math.sin(math.pi * 0.5 * (u / 0.38)) ** 1.8)
            else:
                val = 0.52 + 0.40 * math.cos((u - 0.38) * 14.0) * math.exp(-(u - 0.38) * 0.45)
            cx = px + u * pw
            cy = py + ph - clamp(val, 0.04, 0.95) * ph
            if i == 0:
                pth_r.moveTo(cx, cy)
            else:
                pth_r.lineTo(cx, cy)
            last_rx, last_ry = cx, cy
        canvas.drawPath(pth_r, paint(theme.highlight, 0.95 * a_g, 4.5))
        glow(canvas, last_rx, last_ry, 26, theme.highlight, 0.55 * a_g)
        dot(canvas, last_rx, last_ry, 7.5, theme.highlight, a_g)

    # Smooth K-selected logistic S-curve (starts at 0.05 smoothly with ZERO flat clamp corner!)
    if prog_k > 0.02:
        pth_k = sk.Path()
        max_i = max(2, int(n_pts * prog_k))
        last_kx, last_ky = px, py + ph - 12
        for i in range(max_i):
            u = i / (n_pts - 1)
            val = 0.05 + 0.65 / (1.0 + math.exp(-8.5 * (u - 0.42)))
            cx = px + u * pw
            cy = py + ph - clamp(val, 0.04, 0.95) * ph
            if i == 0:
                pth_k.moveTo(cx, cy)
            else:
                pth_k.lineTo(cx, cy)
            last_kx, last_ky = cx, cy
        canvas.drawPath(pth_k, paint(theme.accent, 0.98 * a_g, 4.8))
        # Vertical comparison guide strictly locked to the live drawn K-curve tip (NEVER ahead in empty space!)
        line(canvas, last_kx, py + 8, last_kx, py + ph - 4, theme.white, 0.28 * a_g, 1.5)
        glow(canvas, last_kx, last_ky, 26, theme.accent, 0.60 * a_g)
        dot(canvas, last_kx, last_ky, 8.0, theme.accent, a_g)
        dot(canvas, last_kx, last_ky, 3.8, theme.white, a_g)

    # Compact '环境承载力 K' pill anchored cleanly at top-left (x=px+8..px+154, strictly left of r-curve crossing at px+178!)
    box(canvas, px + 8, ky - 40, 146, 28, 14, "#041614", 0.96 * a_g)
    box(canvas, px + 8, ky - 40, 146, 28, 14, theme.accent, 0.62 * a_g, 1.3)
    draw_math(canvas, "环境承载力 K", px + 81, ky - 20, sz=17, c=theme.accent, bold=True, align=0.5, a=a_g)

    ly_leg = gy + 566
    box(canvas, gx + 42, ly_leg, 356, 52, 16, "#1f2937", 0.90 * a_g)
    dot(canvas, gx + 68, ly_leg + 26, 7.5, theme.highlight, a_g)
    draw_math(canvas, "r-策略：机会型快速爆发", gx + 88, ly_leg + 34, sz=22, c=theme.highlight, bold=True, a=a_g)

    box(canvas, gx + 422, ly_leg, 356, 52, 16, "#092a25", 0.90 * a_g)
    dot(canvas, gx + 448, ly_leg + 26, 7.5, theme.accent, a_g)
    draw_math(canvas, "K-策略：平衡型稳定逼近 K", gx + 468, ly_leg + 34, sz=22, c=theme.accent, bold=True, a=a_g)

    cards_data = [
        {
            "title": "r-selected（机会型）",
            "color": theme.amber,
            "active": (bi == 0),
            "start": beat_times[0][0] if beat_times else 0.2,
            "bullets": [
                "大量小型后代（Many small offspring）",
                "发育快、寿命短（Rapid dev / Short lived）",
                "竞争弱、扩散快、亲代照料少",
            ],
            "examples": "典型示例：杂草（Weeds）、蚂蚁（Ants）",
        },
        {
            "title": "K-selected（平衡型）",
            "color": theme.primary,
            "active": (bi >= 1),
            "start": b_k_start,
            "bullets": [
                "后代少而精（Fewer offspring）",
                "发育慢、寿命长（Slow dev / Long lived）",
                "竞争强、扩散慢、亲代投入高",
            ],
            "examples": "典型示例：树木（Trees）、熊（Bears）",
        },
    ]

    rx, rw = 952, 872
    rh = 308
    rel_s = max(b_k_start + 1.0, dur - 0.58)
    card_rects_r: list[tuple[float, float, float, float, float]] = []
    card_scales: list[float] = []
    for idx, cd in enumerate(cards_data):
        ai = intro(t, max(0.15, cd["start"] - 0.15), 0.52)
        if ai <= 0.01:
            continue
        cy = 262 + idx * (rh + 30)
        card_rects_r.append((rx, cy, rw, rh, 22.0))
        card_scales.append(clamp((ai - 0.90) / 0.10))
        is_act = cd["active"] and (t < rel_s)
        pop_begin(canvas, rx + rw * 0.5, cy + rh * 0.5, ai, 36, 0)
        panel(canvas, rx, cy, rw, rh, theme, r=22, light=True, active=is_act, a=1.0)
        box(canvas, rx + 22, cy + 20, rw - 44, 52, 14, cd["color"], 1.0)
        draw_math(canvas, cd["title"], rx + 44, cy + 55, sz=28, c=theme.white, bold=True, a=1.0)
        for j, btxt in enumerate(cd["bullets"]):
            by = cy + 106 + j * 46
            dot(canvas, rx + 42, by - 7, 5.2, cd["color"], 1.0)
            draw_math(canvas, btxt, rx + 62, by, sz=24, c=theme.ink, bold=(j == 0), maxw=rw - 86, a=1.0)
        box(canvas, rx + 22, cy + rh - 64, rw - 44, 44, 12, theme.paper_alt, 1.0)
        box(canvas, rx + 22, cy + rh - 64, 7, 44, 3.5, cd["color"], 1.0)
        draw_math(canvas, cd["examples"], rx + 44, cy + rh - 34, sz=23, c=theme.ink, bold=True, maxw=rw - 72, a=1.0)
        pop_end(canvas, ai)

    if len(card_rects_r) >= 2 and t >= b_k_start:
        out_a = (1.0 - ease_in_out_sine((t - rel_s) / max(0.15, dur - rel_s))) if t >= rel_s else clamp((t - b_k_start) / 0.34)
        draw_skia_card_spotlights(
            canvas,
            card_rects_r,
            [0.0, 1.0],
            outer_alpha=out_a,
            dim_strength=0.26,
            card_scales=card_scales,
        )
