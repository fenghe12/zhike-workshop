#!/usr/bin/env python3
"""Custom 1080p24 Skia mechanism animation for Ch04 Slide 4: Biological Neuron Signal Propagation.

Uses exact smartcourse_film_proto skia_primitives matching 01_stanax_tech_synced_vidu_1080p24.mp4.
"""
from __future__ import annotations

from typing import Any

import skia as sk

from skia_primitives import (
    active_beat_index,
    box,
    clamp,
    dot,
    draw_math,
    draw_slide_heading,
    draw_text,
    glow,
    intro,
    line,
    mix,
    paint,
    panel,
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
    bi = active_beat_index(beat_times, t)
    draw_slide_heading(
        canvas,
        theme,
        spec.get("headline", "生物神经元的结构与电信号传递机理"),
        spec.get("subhead", "DENDRITES → SOMA INTEGRATION → ACTION POTENTIAL → AXON"),
        t,
    )

    p_in = intro(t, 0.12, 0.45)
    panel(canvas, 76, 246, 1768, 646, theme, r=20, light=False, active=False, a=p_in)

    cyc = (t % 4.0) / 4.0
    soma_cx, soma_cy = 685.0, 502.0
    soma_r = 90.0

    # 3 Dendrite branches entering soma (kept cleanly inside glass panel left margin x >= 112)
    dendrites = [
        (295.0, 342.0, "树突输入 x₁", "突触权重 w₁ = 0.6"),
        (270.0, 502.0, "树突输入 x₂", "突触权重 w₂ = 0.5"),
        (295.0, 662.0, "树突输入 x₃", "突触权重 w₃ = 0.4"),
    ]
    for idx, (sx, sy, label, wlabel) in enumerate(dendrites):
        ex = soma_cx - soma_r * 0.85
        ey = soma_cy + (idx - 1) * 40.0
        col = "#38bdf8" if bi == 0 else theme.accent
        line(canvas, sx, sy, ex, ey, col, 0.88 * p_in, 4.5 if bi == 0 else 3.0)
        glow(canvas, sx, sy, 28, theme.accent, 0.45 * p_in)
        dot(canvas, sx, sy, 16, "#38bdf8" if bi == 0 else theme.accent, p_in)
        draw_text(canvas, label, 112.0, sy - 10, 19, "#f1f5f9", bold=True, a=p_in)
        draw_text(canvas, wlabel, 112.0, sy + 20, 15, "#fbbf24", bold=True, a=0.95 * p_in)
        traveling_pulse(canvas, sx, sy, ex, ey, t, "#fbbf24", speed=0.45, phase=idx * 0.14, a=p_in)

    # Soma integration core
    charge = clamp((cyc - 0.22) / 0.30, 0.0, 1.0) if cyc < 0.72 else max(0.0, 1.0 - (cyc - 0.72) / 0.24)
    fired = 0.48 <= cyc <= 0.90
    soma_col = "#fbbf24" if (fired or bi == 1) else "#38bdf8"
    glow(canvas, soma_cx, soma_cy, soma_r + 28 * charge, soma_col, (0.30 + 0.40 * charge) * p_in)
    dot(canvas, soma_cx, soma_cy, soma_r, "#0b243d", 0.96 * p_in)
    dot(canvas, soma_cx, soma_cy, soma_r, soma_col, 0.95 * p_in, stroke=4.5)
    draw_text(canvas, "细胞体 Soma", soma_cx, soma_cy - 18, 22, "#f8fafc", bold=True, align=0.5, a=p_in)
    draw_math(canvas, "z = Σ wᵢ·xᵢ", soma_cx, soma_cy + 14, 19, soma_col, bold=True, align=0.5, a=p_in)
    status_txt = "超过阈值 → 发放脉冲" if fired else f"电位累积 {int(charge * 100)}%"
    draw_text(canvas, status_txt, soma_cx, soma_cy + 46, 15, "#fde68a" if fired else "#94a3b8", bold=True, align=0.5, a=p_in)

    # Axon with 4 myelin sheaths
    ax_x0 = soma_cx + soma_r
    ax_x1 = 1515.0
    ax_y = soma_cy
    ax_col = "#fbbf24" if (fired or bi >= 2) else theme.accent
    line(canvas, ax_x0, ax_y, ax_x1, ax_y, ax_col, 0.90 * p_in, 6.5)
    for mi in range(4):
        mx0 = ax_x0 + 42 + mi * 178
        box(canvas, mx0, ax_y - 22, 134, 44, 18, "#164e63", 0.92 * p_in)
        box(canvas, mx0, ax_y - 22, 134, 44, 18, "#38bdf8", 0.78 * p_in, stroke=2.0)
        draw_text(canvas, f"髓鞘 {mi + 1}", mx0 + 67, ax_y + 6, 16, "#e0f2fe", bold=True, align=0.5, a=p_in)
    if fired:
        au = clamp((cyc - 0.48) / 0.40, 0.0, 1.0)
        ap_x = mix(ax_x0, ax_x1, au)
        glow(canvas, ap_x, ax_y, 34, "#fbbf24", 0.85 * p_in)
        dot(canvas, ap_x, ax_y, 13, "#fef3c7", p_in)

    # Axon terminals
    for dy in (-96.0, 0.0, 96.0):
        tx, ty = 1715.0, ax_y + dy
        line(canvas, ax_x1, ax_y, tx, ty, ax_col, 0.90 * p_in, 4.0)
        glow(canvas, tx, ty, 24, ax_col, 0.50 * p_in)
        dot(canvas, tx, ty, 13, "#fef08a" if fired else "#38bdf8", p_in)
    draw_text(canvas, "轴突末梢输出", 1685.0, ax_y - 134, 20, "#f8fafc", bold=True, align=0.5, a=p_in)
    draw_math(canvas, "y ∈ {0, 1}", 1685.0, ax_y + 148, 24, "#fbbf24", bold=True, align=0.5, a=p_in)

    # Bottom 3 synchronized 5+1 spotlight explanation cards
    cards = [
        ("01 树突 (Dendrites)", "接收上游多路传入信号 x₁, x₂, x₃，每条突触具备不同强度的权重。"),
        ("02 细胞体 (Soma)", "对多路加权电位进行线性累加整合，只有越过阈值才激发动作电位。"),
        ("03 轴突 (Axon)", "沿髓鞘高速传递全或无脉冲至下一级神经元，对应二元输出 0 或 1。"),
    ]
    for ci, (ctitle, cdesc) in enumerate(cards):
        is_active = ci == min(bi, 2)
        cx = 104 + ci * 578
        cy = 740
        cw, ch = 552, 128
        if is_active:
            box(canvas, cx, cy, cw, ch, 14, "#fffbeb", 0.97 * p_in)
            box(canvas, cx, cy, cw, ch, 14, "#f59e0b", 0.98 * p_in, stroke=3.0)
            box(canvas, cx + 18, cy + 16, 260, 32, 6, "#fde68a", 0.72 * p_in)
            draw_text(canvas, ctitle, cx + 24, cy + 40, 22, "#0f172a", bold=True, a=p_in)
            draw_text(canvas, cdesc[:24], cx + 24, cy + 78, 17, "#1e293b", a=p_in)
            if len(cdesc) > 24:
                draw_text(canvas, cdesc[24:], cx + 24, cy + 104, 17, "#1e293b", a=p_in)
        else:
            box(canvas, cx, cy, cw, ch, 14, "#132c45", 0.86 * p_in)
            box(canvas, cx, cy, cw, ch, 14, theme.accent, 0.35 * p_in, stroke=1.5)
            draw_text(canvas, ctitle, cx + 24, cy + 40, 22, "#cbd5e1", bold=True, a=0.78 * p_in)
            draw_text(canvas, cdesc[:24], cx + 24, cy + 78, 17, "#94a3b8", a=0.75 * p_in)
            if len(cdesc) > 24:
                draw_text(canvas, cdesc[24:], cx + 24, cy + 104, 17, "#94a3b8", a=0.75 * p_in)
