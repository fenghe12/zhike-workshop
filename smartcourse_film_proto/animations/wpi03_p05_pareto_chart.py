#!/usr/bin/env python3
"""Custom mechanism animation for Course 03 WPI Slide 5:
Categorical Pareto Chart — animated descending frequency bars, live cumulative percentage
curve (0% -> 100%), glowing 80/20 vital-few crosshair & category highlight.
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
    draw_wrapped_math,
    ease_out_cubic,
    glow,
    grad_paint,
    intro,
    line,
    mix,
    paint,
    panel,
    pop_begin,
    pop_end,
)
from themes import Theme

# Ordered categories summing cleanly to 100 (top 3 categories A+B+C = 80% exactly!)
_CATS = ["A", "B", "C", "D", "E", "F", "G"]
_COUNTS = [46, 22, 12, 8, 6, 4, 2]
_TOTAL = float(sum(_COUNTS))
_CUM_PCTS = []
_acc = 0.0
for _v in _COUNTS:
    _acc += _v
    _CUM_PCTS.append(_acc / _TOTAL * 100.0)


def _dashed_line(
    canvas: sk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    c: str,
    a: float,
    w: float = 2.4,
    dash: float = 12.0,
    gap: float = 8.0,
) -> None:
    if a <= 0.01:
        return
    dx, dy = x2 - x1, y2 - y1
    dist = math.hypot(dx, dy)
    if dist < 1e-3:
        return
    ux, uy = dx / dist, dy / dist
    cur = 0.0
    while cur < dist:
        nxt = min(dist, cur + dash)
        line(canvas, x1 + ux * cur, y1 + uy * cur, x1 + ux * nxt, y1 + uy * nxt, c, a, w)
        cur += dash + gap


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
        spec.get("headline", "分类数据：帕累托图（Pareto Chart）"),
        spec.get("subhead", "DESCENDING FREQUENCY BARS  +  CUMULATIVE PERCENTAGE CURVE (80/20 RULE)"),
        t,
    )
    bi = active_beat_index(beat_times, t)
    u_t = clamp(t / max(dur, 1.0))
    a_stage = intro(t, 0.04, 0.42)

    # Beat split time
    b1_start = beat_times[1][0] if len(beat_times) > 1 else dur * 0.48

    # ------------------------------------------------------------------
    # Left Stage: Animated Dual-Axis Pareto Chart (x=96..1176, y=262..906)
    # ------------------------------------------------------------------
    lx, ly, lw, lh = 96.0, 262.0, 1080.0, 644.0
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, active=True, a=a_stage)

    # Top header inside left stage
    draw_text(canvas, "帕累托双轴组合图动态演示", lx + 30, ly + 46, 26, theme.white, True, a=a_stage)

    # Cumulative progress fraction across the 7 categories (smoothstep gives textbook 22% -> 55% -> 85% pacing!)
    raw_c = clamp((u_t - 0.14) / 0.58)
    curve_prog = raw_c * raw_c * (3.0 - 2.0 * raw_c)
    # Current cumulative % tracked by the moving curve head
    if curve_prog <= 0.0:
        live_cum = 0.0
        live_idx = 0
    else:
        seg_pos = curve_prog * (len(_CATS) - 1)
        idx0 = min(len(_CATS) - 2, int(seg_pos))
        frac_seg = seg_pos - idx0
        live_cum = mix(_CUM_PCTS[idx0], _CUM_PCTS[idx0 + 1], frac_seg)
        live_idx = min(len(_CATS) - 1, int(round(seg_pos)))

    # Dynamic live status badge top-right of left stage
    cross_prog = ease_out_cubic(clamp((u_t - 0.56) / 0.24))
    if cross_prog > 0.35:
        badge_txt = "关键少数：A–C 累计达 80%"
        badge_col = theme.accent
    else:
        badge_txt = f"当前累计占比：{live_cum:4.0f}%（至类别 {_CATS[live_idx]}）"
        badge_col = theme.highlight
    bw_p = 356.0
    box(canvas, lx + lw - bw_p - 28, ly + 16, bw_p, 38, 19, theme.dark_glass, 0.94 * a_stage)
    box(canvas, lx + lw - bw_p - 28, ly + 16, bw_p, 38, 19, badge_col, 0.68 * a_stage, 1.5)
    draw_math(canvas, badge_txt, lx + lw - bw_p * 0.5 - 28, ly + 42, sz=20, c=badge_col, bold=True, align=0.5, a=a_stage)

    # Plot box inside left stage
    px, py, pw, ph = lx + 94.0, ly + 86.0, lw - 196.0, 446.0
    box(canvas, px, py, pw, ph, 14, "#071324", 0.92 * a_stage)

    # Horizontal subtle gridlines at 25%, 50%, 75%, 100% (right axis) -> 15, 30, 45, 60 (left axis)
    max_count = 60.0
    for pct_tick, cnt_tick in [(0, 0), (25, 15), (50, 30), (75, 45), (100, 60)]:
        ty = py + ph - (pct_tick / 100.0) * ph
        if pct_tick > 0:
            line(canvas, px, ty, px + pw, ty, theme.ice, 0.11 * a_stage, 1.0)
        # Left axis tick label (Frequency)
        draw_en(canvas, str(cnt_tick), px - 14, ty + 6, sz=18, c=theme.ice, a=0.82 * a_stage, align=1.0)
        # Right axis tick label (Cumulative %) — soften 75% label once amber 80% pill locks in to prevent overlap
        pct_a = 0.88 * a_stage * ((1.0 - 0.88 * cross_prog) if pct_tick == 75 else 1.0)
        draw_en(canvas, f"{pct_tick}%", px + pw + 14, ty + 6, sz=18, c=theme.highlight, a=pct_a, align=0.0)

    # Axes spines
    line(canvas, px, py + ph, px + pw, py + ph, theme.ice, 0.78 * a_stage, 2.2)
    line(canvas, px, py, px, py + ph, theme.primary, 0.88 * a_stage, 2.4)
    line(canvas, px + pw, py, px + pw, py + ph, theme.highlight, 0.88 * a_stage, 2.4)

    # Axis titles
    draw_text(canvas, "频数", px - 42, py - 14, 19, theme.ice, True, align=0.5, a=a_stage)
    draw_text(canvas, "累计占比", px + pw + 38, py - 14, 19, theme.highlight, True, align=0.5, a=a_stage)

    # Compute bar geometry
    n_bars = len(_CATS)
    slot_w = pw / n_bars
    bar_w = slot_w * 0.56
    bar_centers_x = [px + (i + 0.5) * slot_w for i in range(n_bars)]

    # Vital-few background zone covering A, B, C (fades in with 80/20 crosshair!)
    if cross_prog > 0.01:
        zone_x = px + 6.0
        zone_w = slot_w * 3.0 - 8.0
        box(
            canvas,
            zone_x,
            py + 6.0,
            zone_w,
            ph - 8.0,
            10,
            grad_paint(zone_x, py, zone_x, py + ph, [theme.accent, theme.primary], 0.15 * cross_prog * a_stage),
        )
        box(canvas, zone_x, py + 6.0, zone_w, ph - 8.0, 10, theme.accent, 0.42 * cross_prog * a_stage, 1.4)

    # Draw descending bars sequentially (u_t from 0.05 to 0.48)
    for i, (cat, cnt) in enumerate(zip(_CATS, _COUNTS)):
        st_i = 0.04 + i * 0.055
        b_prog = ease_out_cubic(clamp((u_t - st_i) / 0.16))
        cx = bar_centers_x[i]
        bx = cx - bar_w * 0.5
        bh = (cnt / max_count) * ph * b_prog
        by = py + ph - bh

        is_vital = i < 3
        is_current = (i == live_idx) and (curve_prog < 0.98)

        # Color transitions: vital few stay luminous sky/teal, long tail softens once crosshair engages
        if is_vital:
            top_col = theme.accent if (cross_prog > 0.2 or is_current) else "#38bdf8"
            bot_col = theme.primary
            bar_alpha = 0.96 * a_stage
        else:
            top_col = "#64748b" if cross_prog > 0.4 else "#38bdf8"
            bot_col = "#334155" if cross_prog > 0.4 else "#0369a1"
            bar_alpha = mix(0.86, 0.58, cross_prog) * a_stage

        if bh > 1.5:
            if is_current or (is_vital and cross_prog > 0.4):
                glow(canvas, cx, by + bh * 0.4, bar_w * 0.85, theme.accent if is_vital else theme.primary, 0.18 * a_stage)
            box(canvas, bx, by, bar_w, bh, 8, grad_paint(bx, by, bx, py + ph, [top_col, bot_col], bar_alpha))
            box(canvas, bx, by, bar_w, bh, 8, theme.white if is_current else top_col, 0.55 * a_stage, 1.4)

            # Value label cleanly above bar (skip C here; redraw C cleanly in front of vertical crosshair below!)
            if b_prog > 0.65 and i != 2:
                val_a = clamp((b_prog - 0.65) / 0.35) * a_stage
                draw_en(canvas, str(cnt), cx, by - 10, sz=19, c=theme.white if is_vital else theme.ice, a=val_a, align=0.5)

        # Category tick label under X-axis
        cat_col = theme.accent if (is_vital and cross_prog > 0.35) else theme.white
        draw_en(canvas, cat, cx, py + ph + 30, sz=22, c=cat_col, a=a_stage, align=0.5)

    # 80% Horizontal + Vertical Crosshair targeting Category C (exact 80% point!)
    c_idx = 2  # Category C -> 80%
    cx_80 = bar_centers_x[c_idx]
    cy_80 = py + ph - 0.80 * ph
    if cross_prog > 0.02:
        # Horizontal dashed beam from right axis (80%) to C's node
        hx_end = mix(px + pw, cx_80, cross_prog)
        _dashed_line(canvas, px + pw, cy_80, hx_end, cy_80, theme.amber, 0.92 * a_stage, w=2.8)
        # Vertical dashed drop line from C's node down to X-axis
        vy_end = mix(cy_80, py + ph, clamp((cross_prog - 0.25) / 0.75))
        if cross_prog > 0.25:
            _dashed_line(canvas, cx_80, cy_80, cx_80, vy_end, theme.amber, 0.88 * a_stage, w=2.6)
        # 80% right-axis highlight pill
        box(canvas, px + pw + 6, cy_80 - 15, 62, 30, 10, theme.amber, 0.95 * cross_prog * a_stage)
        draw_en(canvas, "80%", px + pw + 37, cy_80 + 7, sz=17, c="#0f172a", a=cross_prog * a_stage, align=0.5)

    # Redraw Bar C count label ("12") with a crisp dark backing pill so the vertical dashed crosshair never cuts through text
    b_prog_c = ease_out_cubic(clamp((u_t - (0.04 + 2 * 0.055)) / 0.16))
    if b_prog_c > 0.65:
        val_ac = clamp((b_prog_c - 0.65) / 0.35) * a_stage
        bh_c = (_COUNTS[2] / max_count) * ph * b_prog_c
        by_c = py + ph - bh_c
        box(canvas, cx_80 - 20, by_c - 30, 40, 24, 8, "#071324", 0.94 * val_ac)
        draw_en(canvas, str(_COUNTS[2]), cx_80, by_c - 11, sz=19, c=theme.white, a=val_ac, align=0.5)

    # Cumulative Percentage Curve (drawn progressively along bar centers!)
    cum_pts = [(bar_centers_x[i], py + ph - (_CUM_PCTS[i] / 100.0) * ph) for i in range(n_bars)]
    if curve_prog > 0.01:
        total_segs = n_bars - 1
        cur_f = curve_prog * total_segs
        full_segs = int(cur_f)
        rem = cur_f - full_segs

        pth = sk.Path()
        pth.moveTo(cum_pts[0][0], cum_pts[0][1])
        head_x, head_y = cum_pts[0]
        for s_i in range(min(full_segs, total_segs)):
            pth.lineTo(cum_pts[s_i + 1][0], cum_pts[s_i + 1][1])
            head_x, head_y = cum_pts[s_i + 1]
        if full_segs < total_segs and rem > 0.001:
            hx = mix(cum_pts[full_segs][0], cum_pts[full_segs + 1][0], rem)
            hy = mix(cum_pts[full_segs][1], cum_pts[full_segs + 1][1], rem)
            pth.lineTo(hx, hy)
            head_x, head_y = hx, hy

        # Luminous coral curve
        canvas.drawPath(pth, paint(theme.highlight, 0.30 * a_stage, 10.0))
        canvas.drawPath(pth, paint(theme.highlight, 0.98 * a_stage, 4.4))

        # Node markers & percent readouts for reached nodes
        reached = min(n_bars, full_segs + 1)
        for i in range(reached):
            nx, ny = cum_pts[i]
            is_80_node = (i == c_idx) and (cross_prog > 0.15)
            rad = 9.5 if is_80_node else 6.8
            col_n = theme.amber if is_80_node else theme.highlight
            if is_80_node:
                glow(canvas, nx, ny, 28, theme.amber, 0.65 * cross_prog * a_stage)
            dot(canvas, nx, ny, rad, col_n, a_stage)
            dot(canvas, nx, ny, rad * 0.45, theme.white, a_stage)
            # Clean percent label above key nodes (A, B, C, E, G) to keep zero clutter
            if i in (0, 1, 2, 4, 6):
                dy_lbl = -18 if i != 6 else 26
                dx_lbl = -8 if i == 6 else 0
                draw_en(
                    canvas,
                    f"{int(round(_CUM_PCTS[i]))}%",
                    nx + dx_lbl,
                    ny + dy_lbl,
                    sz=18 if is_80_node else 16,
                    c=theme.amber if is_80_node else "#ffe4e6",
                    a=a_stage,
                    align=0.5,
                )

        # Glowing moving tracer head while curve draws
        if curve_prog < 0.99:
            glow(canvas, head_x, head_y, 24, theme.highlight, 0.68 * a_stage)
            dot(canvas, head_x, head_y, 7.5, theme.white, a_stage)

    # Floating "80/20 Vital Few" callout card positioned in empty lower-right area of plot (below curve, above D-G bars!)
    if cross_prog > 0.15:
        ca = clamp((cross_prog - 0.15) / 0.55) * a_stage
        cx_box, cy_box, cw_box, ch_box = px + pw * 0.44, py + ph * 0.40, 444.0, 92.0
        box(canvas, cx_box, cy_box, cw_box, ch_box, 16, "#0c223c", 0.94 * ca)
        box(canvas, cx_box, cy_box, cw_box, ch_box, 16, theme.amber, 0.78 * ca, 1.8)
        box(canvas, cx_box + 14, cy_box + 18, 6, ch_box - 36, 3, theme.amber, ca)
        draw_text(canvas, "二八法则聚焦区间（A + B + C）", cx_box + 32, cy_box + 40, 22, theme.amber, True, a=ca)
        draw_math(canvas, "前 3 类频数合计 80 / 100，快速锁定核心原因", cx_box + 32, cy_box + 72, sz=19, c=theme.ice, a=ca, maxw=cw_box - 48)

    # Bottom Legend strip inside left stage
    ly_leg = ly + lh - 58
    box(canvas, lx + 94, ly_leg, 396, 40, 12, theme.dark_glass, 0.88 * a_stage)
    box(canvas, lx + 114, ly_leg + 12, 22, 16, 4, theme.primary, a_stage)
    draw_text(canvas, "降序频数柱（由多到少排列）", lx + 148, ly_leg + 27, 19, theme.ice, True, a=a_stage)

    box(canvas, lx + 516, ly_leg, 396, 40, 12, theme.dark_glass, 0.88 * a_stage)
    line(canvas, lx + 536, ly_leg + 20, lx + 564, ly_leg + 20, theme.highlight, a_stage, 3.8)
    dot(canvas, lx + 550, ly_leg + 20, 5.0, theme.highlight, a_stage)
    draw_text(canvas, "累计百分比折线（0% → 100%）", lx + 576, ly_leg + 27, 19, "#ffe4e6", True, a=a_stage)

    # ------------------------------------------------------------------
    # Right Stage: 2 Stacked Editorial Cards (x=1208..1824, y=262..906)
    # ------------------------------------------------------------------
    rx, rw = 1208.0, 616.0

    # Card 1: Structure & Principle (active in Beat 0)
    a_c1 = intro(t, 0.12, 0.45)
    c1y, c1h = 262.0, 308.0
    pop_begin(canvas, rx + rw * 0.5, c1y + c1h * 0.5, a_c1, 28, 0)
    panel(canvas, rx, c1y, rw, c1h, theme, r=22, light=True, active=(bi == 0), a=a_c1)
    box(canvas, rx + 22, c1y + 20, rw - 44, 48, 13, theme.primary if bi != 0 else theme.amber, a_c1)
    draw_text(canvas, "核心结构：排序柱状 + 累计折线", rx + 42, c1y + 52, 24, theme.white, True, a=a_c1)

    c1_items = [
        ("降序排列", "柱子按频数从高到低依次排布，最常见类别排在最左侧。"),
        ("累计折线", "右侧纵轴叠加累计百分比，直观追踪前几项的总贡献。"),
        ("聚焦核心", "一眼识别占比最高的少数关键类别，指导资源优先投入。"),
    ]
    for idx, (k_lbl, desc) in enumerate(c1_items):
        iy = c1y + 102 + idx * 66
        box(canvas, rx + 24, iy - 22, 102, 32, 10, theme.paper_alt, a_c1)
        box(canvas, rx + 24, iy - 22, 6, 32, 3, theme.primary if idx < 2 else theme.secondary, a_c1)
        draw_text(canvas, k_lbl, rx + 38, iy, 19, theme.ink, True, a=a_c1)
        draw_wrapped_math(canvas, desc, rx + 138, iy, rw - 162, sz=20, c=theme.ink_sub, a=a_c1, max_lines=2)
    pop_end(canvas, a_c1)

    # Card 2: Practical Excel Recipe (active in Beat 1, matches original WPI slide notes!)
    a_c2 = intro(t, max(0.35, b1_start - 0.35), 0.48)
    c2y, c2h = 594.0, 312.0
    if a_c2 > 0.01:
        pop_begin(canvas, rx + rw * 0.5, c2y + c2h * 0.5, a_c2, 28, 0)
        panel(canvas, rx, c2y, rw, c2h, theme, r=22, light=True, active=(bi >= 1), a=a_c2)
        box(canvas, rx + 22, c2y + 20, rw - 44, 48, 13, theme.secondary if bi >= 1 else theme.primary, a_c2)
        draw_text(canvas, "实操步骤（imgdpops.xlsx 组合图）", rx + 42, c2y + 52, 24, theme.white, True, a=a_c2)

        steps_txt = [
            "1. 按频数列 D 从大到小降序排序",
            "2. 计算占比列 E：=D2 / SUM(D$2:D$12)",
            "3. 计算累计列 F：=SUM(E$2:E2)（$ 锁定首行）",
            "4. 选中类别、占比与累计三列，插入双轴组合图",
        ]
        for idx, st_line in enumerate(steps_txt):
            sy_i = c2y + 104 + idx * 50
            dot(canvas, rx + 36, sy_i - 7, 5.0, theme.secondary if bi >= 1 else theme.primary, a_c2)
            draw_math(canvas, st_line, rx + 52, sy_i, sz=21, c=theme.ink, bold=(idx in (1, 2)), maxw=rw - 74, a=a_c2)
        pop_end(canvas, a_c2)
