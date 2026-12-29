#!/usr/bin/env python3
"""Custom mechanism animation for Course 02 Probability Slide 30:
Bayes' Rule live animated probability tree + glowing signal flow:
Prior P(B) -> Conditional Test P(A | B) -> Joint Probabilities -> Posterior P(B | A)
with animated probability mass bars on the Wonka Bar golden ticket test.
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


def _draw_branch_edge(
    canvas: sk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    prog: float,
    color: str,
    width: float,
    a: float,
    t: float,
    pulse_speed: float = 0.0,
    pulse_phase: float = 0.0,
) -> None:
    if prog <= 0.01 or a <= 0.01:
        return
    ex = mix(x1, x2, prog)
    ey = mix(y1, y2, prog)
    line(canvas, x1, y1, ex, ey, color, a, width)
    if prog > 0.85 and pulse_speed > 0.0:
        traveling_pulse(canvas, x1, y1, x2, y2, t, color, speed=pulse_speed, phase=pulse_phase, a=a)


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
        spec.get("headline", "贝叶斯定理机理：概率树信号流与条件方向反转"),
        spec.get("subhead", "BAYES' RULE PROBABILITY TREE  ·  PRIOR P(B) → TEST P(A | B) → POSTERIOR P(B | A)"),
        t,
    )
    a0 = intro(t, 0.04, 0.42)
    bi = active_beat_index(beat_times, t)

    b2_start = beat_times[1][0] if len(beat_times) > 1 else dur * 0.48
    # Phase 1: Prior -> Conditional Test -> Joint probabilities animate left-to-right
    p_prior = intro(t, 0.18, 0.75)
    p_test = intro(t, max(1.0, b2_start * 0.34), 0.90)
    p_joint = intro(t, max(1.8, b2_start * 0.64), 0.85)
    # Phase 2: Condition on A (dim A^c), grow probability mass bars, compute Posterior P(B | A)
    p_cond_a = intro(t, b2_start - 0.18, min(1.6, max(0.85, (dur - b2_start) * 0.30)))
    p_bars = intro(t, b2_start - 0.05, min(2.4, max(1.2, (dur - b2_start) * 0.45)))
    p_post = intro(t, b2_start + (dur - b2_start) * 0.24, min(2.4, max(1.2, (dur - b2_start) * 0.45)))

    # =========================================================================
    # LEFT STAGE: Live Animated Probability Tree + Signal Pulses (ZERO overlap!)
    # =========================================================================
    lx, ly, lw, lh = 96, 260, 1014, 652
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, active=(bi == 0), a=a0)

    # Spacious column X centers inside lx..lx+lw (96..1110)
    root_x, root_y = lx + 64, ly + 366
    b_x, b_y = lx + 292, ly + 220       # Prior B (width 148 -> 218..366)
    bc_x, bc_y = lx + 292, ly + 512     # Prior B^c (width 148 -> 218..366)

    t_x = lx + 576                      # Test leaves (width 146 -> 503..649) -> 137px clear edge span!
    tp_y = ly + 150                     # B -> A  (True Positive)
    fn_y = ly + 292                     # B -> A^c (False Negative)
    fp_y = ly + 442                     # B^c -> A (False Positive)
    tn_y = ly + 584                     # B^c -> A^c (True Negative)

    jx = lx + 712                       # Joint cards (width 276 -> 712..988)
    jw = 276

    # Column header pills aligned directly over each stage center
    cols = [
        (root_x, "全空间 Ω", 104),
        (b_x, "先验 Prior", 142),
        (t_x, "检测 Test", 142),
        (jx + jw * 0.5, "联合概率 Joint", 168),
    ]
    for idx_c, (cx_h, lbl, hw) in enumerate(cols):
        is_hot = (idx_c == 0) or (idx_c == 1 and p_prior > 0.2) or (idx_c == 2 and p_test > 0.2) or (idx_c == 3 and p_joint > 0.2)
        box(canvas, cx_h - hw * 0.5, ly + 18, hw, 34, 17, "#1e2e4f" if is_hot else "#121c30", 0.92 * a0)
        box(canvas, cx_h - hw * 0.5, ly + 18, hw, 34, 17, theme.accent if is_hot else theme.ice, (0.62 if is_hot else 0.18) * a0, 1.3)
        draw_math(canvas, lbl, cx_h, ly + 41, sz=17, c=theme.accent if is_hot else theme.ice, bold=is_hot, align=0.5, a=a0)

    # --- 1. Draw All Tree Edges FIRST (lowest z-layer) ---
    _draw_branch_edge(canvas, root_x + 38, root_y - 16, b_x - 74, b_y + 10, p_prior, theme.accent, 4.0, 0.95 * a0, t, pulse_speed=0.75, pulse_phase=0.0)
    _draw_branch_edge(canvas, root_x + 38, root_y + 16, bc_x - 74, bc_y - 10, p_prior, theme.highlight, 4.0, 0.90 * a0, t, pulse_speed=0.75, pulse_phase=0.5)

    dim_neg = mix(0.75, 0.16, p_cond_a)
    _draw_branch_edge(canvas, b_x + 74, b_y - 10, t_x - 73, tp_y + 8, p_test, theme.accent, 4.2, 0.98 * a0, t, pulse_speed=0.90, pulse_phase=0.1)
    _draw_branch_edge(canvas, b_x + 74, b_y + 10, t_x - 73, fn_y - 8, p_test, theme.ice, 2.2, dim_neg * a0, t, pulse_speed=0.0)
    _draw_branch_edge(canvas, bc_x + 74, bc_y - 10, t_x - 73, fp_y + 8, p_test, "#fb7185", 4.2, 0.98 * a0, t, pulse_speed=0.90, pulse_phase=0.45)
    _draw_branch_edge(canvas, bc_x + 74, bc_y + 10, t_x - 73, tn_y - 8, p_test, theme.ice, 2.2, dim_neg * a0, t, pulse_speed=0.0)

    # --- 2. Draw Root Node Ω ---
    glow(canvas, root_x, root_y, 52, theme.highlight, 0.24 * a0)
    dot(canvas, root_x, root_y, 38, theme.primary, a0)
    dot(canvas, root_x, root_y, 38, theme.ice, 0.85 * a0, stroke=2.4)
    draw_math(canvas, "Ω", root_x, root_y + 10, sz=32, c=theme.white, bold=True, align=0.5, a=a0)
    draw_math(canvas, "1000 块", root_x, root_y + 62, sz=17, c=theme.ice, align=0.5, a=a0)

    # --- 3. Draw Prior Nodes (B & B^c) ---
    prior_nodes = [
        (b_x, b_y, "B  有金券", "先验 0.1%", theme.accent, "#3b2706"),
        (bc_x, bc_y, "B^c  无金券", "先验 99.9%", theme.highlight, "#13294d"),
    ]
    for nx, ny, ntitle, nsub, ncol, nbg in prior_nodes:
        if p_prior <= 0.02:
            continue
        pop_begin(canvas, nx, ny, p_prior, -16, 0)
        box(canvas, nx - 74, ny - 38, 148, 76, 15, nbg, 0.96 * p_prior * a0)
        box(canvas, nx - 74, ny - 38, 148, 76, 15, ncol, 0.90 * p_prior * a0, 2.4)
        draw_math(canvas, ntitle, nx, ny - 4, sz=21, c=theme.white, bold=True, align=0.5, a=p_prior * a0)
        draw_math(canvas, nsub, nx, ny + 24, sz=17, c=ncol, bold=True, align=0.5, a=p_prior * a0)
        pop_end(canvas, p_prior)

    # --- 4. Draw 4 Test Leaf Nodes & Joint Probability Pills ---
    leaves = [
        (tp_y, "A  报警", "真阳性 TP", theme.accent, "#3b2706", True, "P(A ∩ B) = 0.000999", "≈ 1 块真金券"),
        (fn_y, "A^c  未报", "漏检 FN", theme.ice, "#141e33", False, "P(A^c ∩ B) = 0.000001", "极少漏检"),
        (fp_y, "A  报警", "假阳性 FP", "#fb7185", "#3f1422", True, "P(A ∩ B^c) = 0.009990", "≈ 10 块误报警"),
        (tn_y, "A^c  未报", "真阴性 TN", theme.ice, "#141e33", False, "P(A^c ∩ B^c) = 0.98901", "绝大多数未报"),
    ]
    for ly_n, ltitle, lsub, lcol, lbg, is_alert, j_expr, j_note in leaves:
        if p_test <= 0.02:
            continue
        vis_a = (1.0 if is_alert else mix(0.82, 0.22, p_cond_a)) * p_test * a0
        if is_alert and p_cond_a > 0.2:
            pulse = 0.8 + 0.2 * math.sin(t * 4.5 + ly_n)
            glow(canvas, t_x, ly_n, 58, lcol, 0.28 * p_cond_a * pulse * a0)

        box(canvas, t_x - 73, ly_n - 32, 146, 64, 14, lbg, 0.96 * vis_a)
        box(canvas, t_x - 73, ly_n - 32, 146, 64, 14, lcol, (0.95 if is_alert else 0.45) * vis_a, 2.5 if is_alert else 1.4)
        draw_math(canvas, ltitle, t_x, ly_n - 2, sz=20, c=theme.white, bold=is_alert, align=0.5, a=vis_a)
        draw_math(canvas, lsub, t_x, ly_n + 22, sz=15, c=lcol, bold=is_alert, align=0.5, a=vis_a)

        if p_joint > 0.02:
            ja = vis_a * p_joint
            line(canvas, t_x + 75, ly_n, jx - 6, ly_n, lcol, (0.85 if is_alert else 0.30) * ja, 2.4 if is_alert else 1.4)
            box(canvas, jx, ly_n - 32, jw, 64, 12, "#0d1629" if not is_alert else lbg, 0.95 * ja)
            box(canvas, jx, ly_n - 32, jw, 64, 12, lcol, (0.92 if is_alert else 0.25) * ja, 2.4 if is_alert else 1.2)
            draw_math(canvas, j_expr, jx + jw * 0.5, ly_n - 2, sz=19, c=theme.white if is_alert else theme.ice, bold=is_alert, align=0.5, maxw=jw - 18, a=ja)
            draw_math(canvas, j_note, jx + jw * 0.5, ly_n + 22, sz=16, c=lcol, bold=is_alert, align=0.5, a=ja)

    # --- 5. Draw ALL Edge Probability Pills LAST (top z-layer, positioned strictly in open whitespace!) ---
    if p_prior > 0.35:
        # Stage 1 labels positioned cleanly to the upper-left / lower-left of prior nodes
        box(canvas, lx + 74, ly + 230, 126, 28, 9, "#0b1222", 0.94 * p_prior * a0)
        box(canvas, lx + 74, ly + 230, 126, 28, 9, theme.accent, 0.45 * p_prior * a0, 1.1)
        draw_math(canvas, "P(B)=0.001", lx + 137, ly + 250, sz=16, c=theme.accent, bold=True, align=0.5, a=p_prior * a0)

        box(canvas, lx + 68, ly + 474, 134, 28, 9, "#0b1222", 0.94 * p_prior * a0)
        box(canvas, lx + 68, ly + 474, 134, 28, 9, theme.highlight, 0.45 * p_prior * a0, 1.1)
        draw_math(canvas, "P(B^c)=0.999", lx + 135, ly + 494, sz=16, c=theme.highlight, bold=True, align=0.5, a=p_prior * a0)

    if p_test > 0.35:
        # Stage 2 labels placed cleanly in the 137px open gap (x = 366..503, center = 434.5)!
        mid_2 = lx + 434
        # TP edge label cleanly above B->A branch (y = ly + 112..140, completely clear of all boxes!)
        box(canvas, mid_2 - 70, ly + 114, 140, 28, 9, "#0b1222", 0.96 * p_test * a0)
        box(canvas, mid_2 - 70, ly + 114, 140, 28, 9, theme.accent, 0.55 * p_test * a0, 1.2)
        draw_math(canvas, "P(A|B)=0.999", mid_2, ly + 134, sz=16, c=theme.accent, bold=True, align=0.5, a=p_test * a0)

        # FN edge label cleanly below B->A^c branch
        draw_math(canvas, "0.001", mid_2 - 6, fn_y + 18, sz=15, c=theme.ice, align=0.5, a=dim_neg * p_test * a0)

        # FP edge label cleanly above B^c->A branch (y = ly + 404..432, completely clear of all boxes!)
        box(canvas, mid_2 - 70, ly + 406, 140, 28, 9, "#0b1222", 0.96 * p_test * a0)
        box(canvas, mid_2 - 70, ly + 406, 140, 28, 9, "#fb7185", 0.55 * p_test * a0, 1.2)
        draw_math(canvas, "P(A|B^c)=0.01", mid_2, ly + 426, sz=16, c="#fda4af", bold=True, align=0.5, a=p_test * a0)

        # TN edge label cleanly below B^c->A^c branch
        draw_math(canvas, "0.990", mid_2 - 6, tn_y + 18, sz=15, c=theme.ice, align=0.5, a=dim_neg * p_test * a0)

    # Clean orthogonal bus routing from TP/FP Joint cards into Right Panel during Phase 2
    if p_cond_a > 0.15:
        bus_x = lx + lw + 13
        # TP gold elbow -> right panel TP bar height (y = 375)
        line(canvas, jx + jw + 4, tp_y, bus_x, tp_y, theme.accent, 0.92 * p_cond_a * a0, 3.2)
        line(canvas, bus_x, tp_y, bus_x, 376, theme.accent, 0.92 * p_cond_a * a0, 3.2)
        arrow(canvas, bus_x, 376, 1138, 376, p_cond_a, theme.accent, w=3.2, head=10, a=p_cond_a * a0)
        # FP coral elbow -> right panel FP bar height (y = 456)
        line(canvas, jx + jw + 4, fp_y, bus_x, fp_y, "#fb7185", 0.92 * p_cond_a * a0, 3.2)
        line(canvas, bus_x, fp_y, bus_x, 458, "#fb7185", 0.92 * p_cond_a * a0, 3.2)
        arrow(canvas, bus_x, 458, 1138, 458, p_cond_a, "#fb7185", w=3.2, head=10, a=p_cond_a * a0)
        if p_cond_a > 0.7:
            traveling_pulse(canvas, bus_x, fp_y, bus_x, 458, t, "#fb7185", speed=1.2, a=a0)
            traveling_pulse(canvas, bus_x, tp_y, bus_x, 376, t, theme.accent, speed=1.2, phase=0.5, a=a0)

    # =========================================================================
    # RIGHT TOP STAGE: Animated Probability Mass Bars (TP vs FP -> Posterior)
    # =========================================================================
    rx, ry, rw = 1138, 260, 686
    rh_top = 362
    panel(canvas, rx, ry, rw, rh_top, theme, r=24, light=False, active=(bi >= 1), a=a0)
    draw_math(canvas, "条件反转：报警事件 A 的概率质量条", rx + 26, ry + 44, sz=25, c=theme.white, bold=True, a=a0)
    draw_en(canvas, "POSTERIOR MASS", rx + rw - 26, ry + 42, sz=15, c=theme.accent, align=1.0, a=0.85 * a0)

    bx0 = rx + 28
    bw_max = rw - 56

    # Bar 1: True Positive P(A ∩ B) = 0.000999 (1/11 of total A)
    y_b1 = ry + 84
    draw_math(canvas, "真阳性  P(A ∩ B) = 0.000999  (占报警总量的 1/11)", bx0, y_b1, sz=19, c=theme.accent, bold=True, a=a0)
    box(canvas, bx0, y_b1 + 12, bw_max, 34, 10, "#0b1222", 0.90 * a0)
    tp_bar_w = max(12.0, bw_max * (0.000999 / 0.010989) * p_bars)
    if p_bars > 0.02:
        box(canvas, bx0, y_b1 + 12, tp_bar_w, 34, 10, theme.accent, 0.96 * a0)
        glow(canvas, bx0 + tp_bar_w, y_b1 + 29, 18, theme.accent, 0.50 * a0)
    draw_math(canvas, "9.09%", bx0 + tp_bar_w + 14, y_b1 + 36, sz=19, c=theme.accent, bold=True, a=p_bars * a0)

    # Bar 2: False Positive P(A ∩ B^c) = 0.009990 (10/11 of total A — 10x larger!)
    y_b2 = ry + 166
    draw_math(canvas, "假阳性  P(A ∩ B^c) = 0.009990  (占报警总量的 10/11)", bx0, y_b2, sz=19, c="#fda4af", bold=True, a=a0)
    box(canvas, bx0, y_b2 + 12, bw_max, 34, 10, "#0b1222", 0.90 * a0)
    fp_bar_w = max(12.0, bw_max * (0.009990 / 0.010989) * p_bars)
    if p_bars > 0.02:
        box(canvas, bx0, y_b2 + 12, fp_bar_w, 34, 10, "#e11d48", 0.92 * a0)
        glow(canvas, bx0 + fp_bar_w, y_b2 + 29, 20, "#fb7185", 0.45 * a0)
    draw_math(canvas, "90.91%", bx0 + fp_bar_w - 14, y_b2 + 36, sz=19, c=theme.white, bold=True, align=1.0, a=p_bars * a0)

    # Stacked Posterior Normalization Bar
    line(canvas, bx0, ry + 236, bx0 + bw_max, ry + 236, theme.ice, 0.22 * a0, 1.4)
    y_b3 = ry + 266
    cur_pct = 9.09 * p_post
    draw_math(canvas, f"归一化至报警空间 A：  后验 P(B | A) = {cur_pct:.2f}%", bx0, y_b3, sz=22, c=theme.white, bold=True, a=a0)

    bar_y = y_b3 + 16
    bar_h = 46
    box(canvas, bx0, bar_y, bw_max, bar_h, 12, "#0b1222", 0.94 * a0)
    if p_post > 0.02:
        split_w = bw_max * (1.0 / 11.0)
        box(canvas, bx0, bar_y, split_w * p_post, bar_h, 10, theme.accent, 0.98 * a0)
        rem_x = bx0 + split_w + 4
        rem_w = (bw_max - split_w - 4) * p_post
        box(canvas, rem_x, bar_y, rem_w, bar_h, 10, "#be123c", 0.85 * a0)
        if p_post > 0.75:
            draw_math(canvas, "1/11", bx0 + split_w * p_post * 0.5, bar_y + 30, sz=18, c="#101522", bold=True, align=0.5, maxw=max(20.0, split_w * p_post - 6), a=clamp((p_post - 0.75) / 0.25) * a0)
        if p_post > 0.45:
            draw_math(canvas, "10 / 11  误报警主导分母 P(A)", rem_x + rem_w * 0.5, bar_y + 31, sz=20, c=theme.white, bold=True, align=0.5, maxw=max(40.0, rem_w - 16), a=clamp((p_post - 0.45) / 0.35) * a0)

    # =========================================================================
    # RIGHT BOTTOM STAGE: Cream Parchment Bayes' Rule Theorem Card
    # =========================================================================
    by_card = ry + rh_top + 20
    rh_bot = 652 - rh_top - 20
    panel(canvas, rx, by_card, rw, rh_bot, theme, r=22, light=True, active=(p_post > 0.3), a=a0)

    box(canvas, rx + 24, by_card + 18, 224, 34, 17, theme.primary, a0)
    draw_math(canvas, "Bayes' Rule 贝叶斯定理", rx + 136, by_card + 42, sz=19, c=theme.white, bold=True, align=0.5, a=a0)
    draw_math(canvas, "反转条件方向的核心桥梁", rx + 266, by_card + 43, sz=22, c=theme.ink_sub, bold=True, a=a0)

    box(canvas, rx + 24, by_card + 68, rw - 48, 106, 16, theme.paper_alt, a0)
    box(canvas, rx + 24, by_card + 68, 7, 106, 3.5, theme.amber, a0)
    draw_math(canvas, "P(B | A)  =  P(A | B) · P(B)  /  P(A)", rx + rw * 0.5 + 4, by_card + 114, sz=32, c=theme.ink, bold=True, align=0.5, a=a0)
    sub_str = "=  0.000999 / 0.010989  =  1 / 11  ≈  9.09%" if p_post > 0.25 else "分子：真阳性联合概率  |  分母：全概率 P(A)"
    draw_math(canvas, sub_str, rx + rw * 0.5 + 4, by_card + 156, sz=23, c=theme.primary if p_post > 0.25 else theme.ink_sub, bold=True, align=0.5, maxw=rw - 80, a=a0)

    box(canvas, rx + 24, by_card + 192, rw - 48, 56, 14, "#1e293b", 0.94 * a0)
    draw_math(canvas, "教材等价式：  P(A | B)  =  P(B | A) · P(A) / P(B)", rx + rw * 0.5, by_card + 228, sz=23, c=theme.accent, bold=True, align=0.5, maxw=rw - 76, a=a0)
