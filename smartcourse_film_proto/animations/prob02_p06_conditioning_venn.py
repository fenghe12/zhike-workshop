#!/usr/bin/env python3
"""Custom mechanism animation for Course 02 Probability Slide 6:
Conditioning as Sample Space Restriction (Omega -> B), Venn focus onto B,
intersection A ∩ B highlight, and P(A | B) = P(A ∩ B) / P(B) on red/blue dice.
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
    draw_math,
    draw_slide_heading,
    draw_text,
    glow,
    intro,
    line,
    mix,
    paint,
    panel,
    pop_begin,
    pop_end,
    traveling_pulse,
)
from themes import Theme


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
        spec.get("headline", "条件概率机理：样本空间 Ω 收缩至条件事件 B"),
        spec.get("subhead", "SAMPLE SPACE RESTRICTION Ω → B  ·  INTERSECTION A ∩ B  ·  P(A | B) = P(A ∩ B) / P(B)"),
        t,
    )
    a0 = intro(t, 0.04, 0.42)
    bi = active_beat_index(beat_times, t)

    # Timeline phases driven smoothly by beat_times (distinct evolution across 22%, 55%, 85%)
    b2_start = beat_times[1][0] if len(beat_times) > 1 else dur * 0.48
    p_show_a = intro(t, 0.25, 0.55)
    p_show_b = intro(t, max(0.85, b2_start * 0.28), 0.65)
    p_restrict = intro(t, b2_start - 0.15, min(2.2, max(1.2, (dur - b2_start) * 0.42)))
    p_formula = intro(t, b2_start + (dur - b2_start) * 0.25, min(1.6, max(0.8, (dur - b2_start) * 0.32)))

    # =========================================================================
    # LEFT STAGE: 6x6 Red-Blue Dice Sample Space Ω -> Restricted Universe B
    # =========================================================================
    lx, ly, lw, lh = 96, 260, 864, 652
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, active=(bi == 0), a=a0)

    title_l = "双骰样本空间 Ω（36 等可能结果）" if p_restrict < 0.45 else "限制后的条件空间 B（仅剩 3 种结果）"
    draw_math(canvas, title_l, lx + 28, ly + 44, sz=25, c=theme.white, bold=True, a=a0)
    badge_txt = "B = {和为 4}" if p_restrict > 0.2 else "Ω = {1..6}×{1..6}"
    box(canvas, lx + lw - 216, ly + 18, 188, 34, 17, theme.secondary if p_restrict > 0.2 else theme.primary, a0)
    draw_math(canvas, badge_txt, lx + lw - 122, ly + 42, sz=19, c=theme.white, bold=True, align=0.5, a=a0)

    # 6x6 Grid coordinates
    gx0, gy0 = lx + 108, ly + 96
    cell_w, cell_h = 114, 58
    gap_x, gap_y = 6, 5

    # Column headers D2 = 1..6 (Blue die)
    for c_i in range(6):
        cx = gx0 + c_i * (cell_w + gap_x)
        box(canvas, cx, gy0 - 34, cell_w, 28, 8, "#1e3a8a", 0.85 * a0)
        draw_math(canvas, f"蓝 D_2={c_i + 1}", cx + cell_w * 0.5, gy0 - 13, sz=17, c=theme.highlight, bold=True, align=0.5, a=a0)

    # Row headers D1 = 1..6 (Red die)
    for r_i in range(6):
        ry = gy0 + r_i * (cell_h + gap_y)
        is_row_a = (r_i == 4)
        row_col = "#991b1b" if (is_row_a and p_show_a > 0.1) else "#27344d"
        box(canvas, lx + 22, ry, 78, cell_h, 8, row_col, mix(0.85, 0.96 if is_row_a else 0.42, p_restrict) * a0)
        draw_math(canvas, f"红 {r_i + 1}", lx + 61, ry + 37, sz=19, c=theme.white, bold=True, align=0.5, a=a0)

    # 36 Outcome Cells
    b_cells = {(1, 3), (2, 2), (3, 1)}
    for r_i in range(6):
        d1 = r_i + 1
        for c_i in range(6):
            d2 = c_i + 1
            in_a = (d1 == 5)
            in_b = ((d1, d2) in b_cells)
            cx = gx0 + c_i * (cell_w + gap_x)
            cy = gy0 + r_i * (cell_h + gap_y)

            if in_b and p_show_b > 0.05:
                pulse = 0.82 + 0.18 * math.sin(t * 4.0 + d1)
                fill_c = "#b45309" if p_restrict > 0.35 else "#3b2c0d"
                fill_a = mix(0.78, 0.96, p_restrict) * p_show_b * a0
                box(canvas, cx, cy, cell_w, cell_h, 10, fill_c, fill_a)
                box(canvas, cx, cy, cell_w, cell_h, 10, theme.accent, (0.60 + 0.40 * pulse) * p_show_b * a0, 2.6 + 1.2 * p_restrict)
                if p_restrict > 0.25:
                    glow(canvas, cx + cell_w * 0.5, cy + cell_h * 0.5, 42, theme.accent, 0.26 * p_restrict * pulse * a0)
                draw_math(canvas, f"({d1}, {d2})", cx + cell_w * 0.5, cy + 37, sz=22, c=theme.white, bold=True, align=0.5, a=a0)
            elif in_a and p_show_a > 0.05:
                cell_a = mix(0.88, 0.24, p_restrict) * a0
                box(canvas, cx, cy, cell_w, cell_h, 10, "#7f1d1d", cell_a)
                box(canvas, cx, cy, cell_w, cell_h, 10, "#f87171", mix(0.85, 0.25, p_restrict) * p_show_a * a0, 2.0)
                draw_math(canvas, f"({d1}, {d2})", cx + cell_w * 0.5, cy + 37, sz=20, c="#fecaca", bold=(p_restrict < 0.5), align=0.5, a=mix(1.0, 0.42, p_restrict) * a0)
            else:
                cell_a = mix(0.74, 0.14, p_restrict) * a0
                box(canvas, cx, cy, cell_w, cell_h, 9, "#1c2a44", cell_a)
                box(canvas, cx, cy, cell_w, cell_h, 9, theme.ice, mix(0.22, 0.06, p_restrict) * a0, 1.0)
                draw_math(canvas, f"({d1}, {d2})", cx + cell_w * 0.5, cy + 36, sz=19, c=theme.ice, align=0.5, a=mix(0.85, 0.22, p_restrict) * a0)

    # Bottom Extraction Strip inside Left Panel
    ex, ey, ew, eh = lx + 24, ly + 486, lw - 48, 144
    box(canvas, ex, ey, ew, eh, 16, "#0b1222", 0.94 * a0)
    box(canvas, ex, ey, ew, eh, 16, theme.accent if p_restrict > 0.25 else theme.ice, (0.65 if p_restrict > 0.25 else 0.28) * a0, 1.8)

    if p_restrict < 0.15:
        draw_math(canvas, "事件 A（红骰 = 5）：6 格  →  P(A) = 6 / 36 = 1 / 6", ex + 26, ey + 52, sz=23, c="#fca5a5", bold=True, a=max(0.75, p_show_a) * a0)
        draw_math(canvas, "事件 B（和为 4）：{(1,3), (2,2), (3,1)}  →  P(B) = 3 / 36", ex + 26, ey + 104, sz=23, c=theme.accent, bold=True, a=max(0.75, p_show_b) * a0)
    else:
        draw_math(canvas, "新样本空间 B（区域外 33 格概率归零，内部重归一化）：", ex + 24, ey + 34, sz=21, c=theme.accent, bold=True, a=p_restrict * a0)
        outcomes = [("(1, 3)", "红=1, 蓝=3"), ("(2, 2)", "红=2, 蓝=2"), ("(3, 1)", "红=3, 蓝=1")]
        tw = 236
        tgap = 24
        tx0 = ex + (ew - (tw * 3 + tgap * 2)) * 0.5
        for idx, (pair_s, sub_s) in enumerate(outcomes):
            ai_o = intro(t, b2_start - 0.05 + idx * 0.18, 0.45)
            tx = tx0 + idx * (tw + tgap)
            ty = ey + 50
            pop_begin(canvas, tx + tw * 0.5, ty + 38, ai_o, 0, -28)
            box(canvas, tx, ty, tw, 76, 12, "#1f2b47", 0.95 * ai_o)
            box(canvas, tx, ty, tw, 76, 12, theme.accent, 0.85 * ai_o, 2.0)
            draw_math(canvas, pair_s, tx + 22, ty + 34, sz=24, c=theme.white, bold=True, a=ai_o)
            draw_math(canvas, "1/36 → 1/3", tx + tw - 18, ty + 34, sz=18, c=theme.accent, bold=True, align=1.0, a=ai_o)
            draw_math(canvas, f"{sub_s}  (红≠5)", tx + 22, ty + 62, sz=17, c=theme.ice, a=ai_o)
            pop_end(canvas, ai_o)

    # =========================================================================
    # RIGHT STAGE: Live Zooming Venn Diagram (Ω -> B, A ∩ B) + Formula Card
    # =========================================================================
    rx, ry, rw, rh = 984, 260, 840, 652
    panel(canvas, rx, ry, rw, rh, theme, r=24, light=False, active=(bi >= 1), a=a0)
    draw_math(canvas, "韦恩图几何视角：聚焦事件 B 与交集 A ∩ B", rx + 28, ry + 44, sz=25, c=theme.white, bold=True, a=a0)
    draw_en(canvas, "VENN FOCUS", rx + rw - 28, ry + 42, sz=16, c=theme.accent, align=1.0, a=0.85 * a0)

    # Top Venn viewport (y = 326..668, height 342)
    vx, vy, vw, vh = rx + 24, ry + 66, rw - 48, 342
    box(canvas, vx, vy, vw, vh, 18, "#090f1d", 0.96 * a0)
    box(canvas, vx, vy, vw, vh, 18, theme.ice, 0.22 * a0, 1.2)

    # Clip Venn drawing strictly to upper arena (above the dedicated 44px caption bar!)
    arena_h = vh - 46
    canvas.save()
    canvas.clipRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(vx + 2, vy + 2, vw - 4, arena_h), 16, 16), doAntiAlias=True)

    # Generous overlap width (~84px) so "A ∩ B" sits 100% cleanly inside the luminous lens!
    zoom_v = mix(1.0, 1.24, p_restrict)
    acx_base, acy_base, ar_base = vx + vw * 0.415, vy + arena_h * 0.52, 98.0
    bcx_base, bcy_base, br_base = vx + vw * 0.585, vy + arena_h * 0.52, 98.0

    # Smoothly zoom & center onto circle B (keeping entire B circle strictly inside arena_h!)
    pivot_x = mix(vx + vw * 0.50, bcx_base - 22.0, p_restrict)
    pivot_y = bcy_base
    canvas.translate(vx + vw * 0.50, vy + arena_h * 0.52)
    canvas.scale(zoom_v, zoom_v)
    canvas.translate(-pivot_x, -pivot_y)

    # Sample space Ω outer frame
    om_a = mix(0.88, 0.20, p_restrict) * a0
    box(canvas, vx + 26, vy + 18, vw - 52, arena_h - 32, 14, "#111c33", 0.55 * om_a)
    box(canvas, vx + 26, vy + 18, vw - 52, arena_h - 32, 14, theme.ice, 0.45 * om_a, 1.8)
    draw_math(canvas, "Ω", vx + 46, vy + 52, sz=28, c=theme.ice, bold=True, a=om_a)

    # Circles A and B
    path_a = sk.Path()
    path_a.addCircle(acx_base, acy_base, ar_base)
    path_b = sk.Path()
    path_b.addCircle(bcx_base, bcy_base, br_base)

    a_out_alpha = mix(0.36, 0.10, p_restrict) * max(0.45, p_show_a) * a0
    canvas.drawPath(path_a, paint("#ef4444", a_out_alpha))
    canvas.drawPath(path_a, paint("#f87171", mix(0.85, 0.28, p_restrict) * a0, 2.6))

    b_fill_a = mix(0.28, 0.44, p_restrict) * max(0.55, p_show_b) * a0
    glow(canvas, bcx_base, bcy_base, br_base * 1.32, theme.accent, 0.22 * p_restrict * a0)
    canvas.drawPath(path_b, paint(theme.accent, b_fill_a))
    canvas.drawPath(path_b, paint(theme.accent, (0.76 + 0.24 * p_restrict) * a0, mix(2.6, 3.8, p_restrict)))

    # Highlighted intersection lens A ∩ B (wide luminous blue lens!)
    canvas.save()
    canvas.clipPath(path_a, doAntiAlias=True)
    canvas.clipPath(path_b, doAntiAlias=True)
    inter_pulse = 0.84 + 0.16 * math.sin(t * 4.5)
    canvas.drawPaint(paint("#93c5fd", (0.68 + 0.28 * p_restrict) * inter_pulse * a0))
    canvas.restore()

    # Crisp white outline of lens
    canvas.save()
    canvas.clipPath(path_b, doAntiAlias=True)
    canvas.drawPath(path_a, paint("#ffffff", (0.65 + 0.35 * p_restrict) * a0, 2.8))
    canvas.restore()
    canvas.save()
    canvas.clipPath(path_a, doAntiAlias=True)
    canvas.drawPath(path_b, paint("#ffffff", (0.65 + 0.35 * p_restrict) * a0, 2.8))
    canvas.restore()

    # Labels cleanly centered inside their regions (ZERO border spill!)
    draw_math(canvas, "A", acx_base - 48, acy_base + 10, sz=30, c="#fecaca", bold=True, align=0.5, a=mix(0.95, 0.38, p_restrict) * a0)
    draw_math(canvas, "B", bcx_base + 48, bcy_base + 10, sz=30, c=theme.white, bold=True, align=0.5, a=a0)
    draw_math(canvas, "A ∩ B", (acx_base + bcx_base) * 0.5, bcy_base + 7, sz=18, c="#0b1120", bold=True, align=0.5, a=a0)

    canvas.restore()

    # Overlay status badge in top-right of Venn viewport
    v_tag = "① 原始全空间 Ω" if p_restrict < 0.35 else "② 仅保留条件世界 B"
    box(canvas, vx + vw - 246, vy + 12, 230, 34, 17, "#162442", 0.94 * a0)
    box(canvas, vx + vw - 246, vy + 12, 230, 34, 17, theme.accent if p_restrict > 0.35 else theme.highlight, 0.72 * a0, 1.5)
    draw_math(canvas, v_tag, vx + vw - 131, vy + 36, sz=18, c=theme.white, bold=True, align=0.5, a=a0)

    # Dedicated bottom caption strip inside Venn viewport (100% separated from Venn circles!)
    cap_y = vy + arena_h + 4
    box(canvas, vx + 12, cap_y, vw - 24, 34, 10, "#121d33", 0.94 * a0)
    draw_math(canvas, "一般情形：计算交集 A ∩ B 在条件集合 B 中所占的比例", vx + vw * 0.5, cap_y + 24, sz=19, c=theme.ice, bold=False, align=0.5, a=a0)

    # =========================================================================
    # RIGHT BOTTOM: Cream Parchment Formula & Concrete Dice Calculation Card
    # =========================================================================
    fx, fy, fw, fh = rx + 24, ry + 426, rw - 48, 202
    panel(canvas, fx, fy, fw, fh, theme, r=18, light=True, active=(p_formula > 0.2), a=a0)

    box(canvas, fx + 20, fy + 16, fw - 40, 74, 14, theme.paper_alt, a0)
    box(canvas, fx + 20, fy + 16, 7, 74, 3.5, theme.primary, a0)
    draw_math(canvas, "P(A | B)  =  P(A ∩ B) / P(B)", fx + fw * 0.5 + 4, fy + 64, sz=34, c=theme.ink, bold=True, align=0.5, a=a0)

    col_w = (fw - 56) * 0.5
    box(canvas, fx + 20, fy + 106, col_w, 80, 12, "#fef2f2" if p_formula > 0.2 else theme.paper_alt, a0)
    box(canvas, fx + 20, fy + 106, col_w, 80, 12, "#dc2626", (0.35 + 0.55 * p_formula) * a0, 1.8)
    draw_math(canvas, "本题：红骰=5 | 和=4", fx + 36, fy + 136, sz=20, c="#991b1b", bold=True, a=a0)
    res_l = "无条件 1/6  →  条件后 0/3 = 0" if p_formula > 0.2 else "交集检查中：A ∩ B = ?"
    draw_math(canvas, res_l, fx + 36, fy + 170, sz=21, c=theme.ink, bold=True, maxw=col_w - 28, a=a0)

    rx2 = fx + 36 + col_w
    box(canvas, rx2, fy + 106, col_w, 80, 12, "#eff6ff", a0)
    box(canvas, rx2, fy + 106, col_w, 80, 12, theme.primary, (0.30 + 0.55 * p_formula) * a0, 1.8)
    draw_math(canvas, "对照：红骰=2 | 和=4", rx2 + 16, fy + 136, sz=20, c=theme.primary, bold=True, a=a0)
    res_r = "交集 {(2,2)}  →  (1/36)/(3/36) = 1/3" if p_formula > 0.2 else "若交集非空，则按 B 归一化"
    draw_math(canvas, res_r, rx2 + 16, fy + 170, sz=20, c=theme.ink, bold=True, maxw=col_w - 28, a=a0)

    if p_restrict > 0.25:
        arrow(canvas, lx + lw + 4, ly + 556, rx - 4, ly + 556, p_restrict, theme.accent, w=4.0, head=14, a=p_restrict * a0)
        traveling_pulse(canvas, lx + lw + 4, ly + 556, rx - 4, ly + 556, t, theme.accent, speed=1.3, a=p_restrict * a0)
