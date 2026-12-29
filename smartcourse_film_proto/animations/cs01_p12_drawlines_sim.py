#!/usr/bin/env python3
"""Custom mechanism animation for Course 01 Stanford CS 106AX Slide 12:
DrawLines.js rubber-banding simulation (addEventListener -> mousedown -> drag -> mouseup -> repeat).
"""
from __future__ import annotations

from typing import Any

import skia as sk

from skia_primitives import (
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
    polygon,
)
from themes import Theme


def _draw_cursor(canvas: sk.Canvas, x: float, y: float, down: bool, a: float) -> None:
    pts = [(x, y), (x, y + 26), (x + 7, y + 20), (x + 14, y + 30), (x + 18, y + 27), (x + 11, y + 17), (x + 20, y + 17)]
    polygon(canvas, pts, "#ffda83" if down else "#ffffff", a)
    p = sk.Path()
    p.moveTo(*pts[0])
    for pt in pts[1:]:
        p.lineTo(*pt)
    p.close()
    canvas.drawPath(p, paint("#061d36", a, 2.0))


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
        spec.get("headline", "DrawLines.js 实时模拟：按下建线与拖拽拉伸"),
        spec.get("subhead", "RUBBER-BANDING INTERACTION · MOUSEDOWN → DRAG → MOUSEUP"),
        t,
    )
    a0 = intro(t, 0.05, 0.45)

    # Normalized phase across duration:
    # 0.00-0.14: register listeners
    # 0.14-0.24: mousedown line 1 (zero-length GLine)
    # 0.24-0.52: drag line 1 (setEndPoint continuously)
    # 0.52-0.60: mouseup line 1 fixed
    # 0.60-0.68: mousedown line 2
    # 0.68-0.90: drag line 2
    # 0.90-1.00: mouseup line 2 fixed
    u = clamp(t / max(dur, 1.0))
    if u < 0.14:
        step_idx = 0
        event_badge = "addEventListener(\"mousedown\" & \"drag\")"
    elif u < 0.24:
        step_idx = 1
        event_badge = "mousedown → line = GLine(x0, y0, x0, y0)"
    elif u < 0.52:
        step_idx = 2
        event_badge = "drag → line.setEndPoint(e.getX(), e.getY())"
    elif u < 0.60:
        step_idx = 3
        event_badge = "mouseup → 停止拖拽，线条定型"
    else:
        step_idx = 4
        event_badge = "重复上述流程 → 在画布添加新线段"

    # Left: Clean 5-step interactive state machine (ZERO text overlap — fixes original 35-object PPT!)
    lx, ly, lw, lh = 96, 260, 760, 646
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, a=a0)
    draw_text(canvas, "事件响应执行步骤", lx + 28, ly + 50, 28, theme.accent, True, a=a0)

    steps = [
        ("01", "注册双监听器", "绑定 mousedownAction 与 dragAction 监听事件"),
        ("02", "鼠标按下（mousedown）", "在起点创建零长度 GLine 并添加到画布 gw"),
        ("03", "持续拖拽（drag）", "不断调用 line.setEndPoint(x, y) 橡皮筋拉伸"),
        ("04", "松开按键（mouseup）", "停止更新终点，当前直线段固定在画布上"),
        ("05", "重复交互操作", "再次按下与拖拽，在画布中继续添加新线段"),
    ]
    for i, (num, st_t, st_d) in enumerate(steps):
        sy = ly + 78 + i * 108
        is_act = (i == step_idx)
        is_done = (i < step_idx)
        box(canvas, lx + 22, sy, lw - 44, 94, 16, theme.paper if is_act else theme.dark_glass, (0.98 if is_act else 0.85) * a0)
        if is_act:
            box(canvas, lx + 22, sy, lw - 44, 94, 16, theme.amber, 0.95 * a0, 2.8)
        box(canvas, lx + 38, sy + 24, 54, 46, 12, theme.amber if is_act else (theme.secondary if is_done else theme.primary), a0)
        draw_en(canvas, num, lx + 65, sy + 55, sz=20, c=theme.white, a=a0, align=0.5)
        draw_math(canvas, st_t, lx + 112, sy + 42, sz=25, c=theme.ink if is_act else theme.white, bold=True, maxw=lw - 150, a=a0)
        draw_math(canvas, st_d, lx + 112, sy + 74, sz=20, c=theme.ink_sub if is_act else theme.ice, maxw=lw - 150, a=a0)

    # Right: Live 500x300 GWindow rubber-banding canvas
    rx, ry, rw, rh = 894, 260, 930, 646
    panel(canvas, rx, ry, rw, rh, theme, r=24, light=True, active=(step_idx in (1, 2, 4)), a=a0)
    box(canvas, rx + 2, ry + 2, rw - 4, 52, 22, "#dbeafe", a0)
    dot(canvas, rx + 32, ry + 28, 7.5, "#ef4444", a0)
    dot(canvas, rx + 56, ry + 28, 7.5, "#f59e0b", a0)
    dot(canvas, rx + 80, ry + 28, 7.5, "#22c55e", a0)
    draw_en(canvas, "DrawLines  —  Live Rubber-Banding Canvas", rx + rw * 0.5, ry + 35, sz=20, c=theme.ink, a=a0, align=0.5)

    cx0, cy0, cw, ch = rx + 28, ry + 74, rw - 56, rh - 156
    box(canvas, cx0, cy0, cw, ch, 14, "#ffffff", a0)
    box(canvas, cx0, cy0, cw, ch, 14, "#94a3b8", 0.55 * a0, 1.5)
    for gx in range(int(cx0) + 70, int(cx0 + cw), 80):
        line(canvas, gx, cy0, gx, cy0 + ch, "#e2e8f0", 0.85 * a0, 1.0)
    for gy in range(int(cy0) + 70, int(cy0 + ch), 80):
        line(canvas, cx0, gy, cx0 + cw, gy, "#e2e8f0", 0.85 * a0, 1.0)

    # Line 1 geometry
    l1_s = (cx0 + cw * 0.18, cy0 + ch * 0.24)
    l1_e = (cx0 + cw * 0.78, cy0 + ch * 0.72)
    # Line 2 geometry
    l2_s = (cx0 + cw * 0.22, cy0 + ch * 0.78)
    l2_e = (cx0 + cw * 0.82, cy0 + ch * 0.28)

    cur_x, cur_y = l1_s
    mouse_down = False

    # Render Line 1
    if u >= 0.14:
        p1 = clamp((u - 0.24) / 0.28) if u >= 0.24 else 0.0
        ex1, ey1 = mix(l1_s[0], l1_e[0], p1), mix(l1_s[1], l1_e[1], p1)
        is_drag1 = (0.14 <= u < 0.52)
        if is_drag1:
            glow(canvas, ex1, ey1, 28, theme.amber, 0.45)
        line(canvas, l1_s[0], l1_s[1], ex1, ey1, "#0284c7" if not is_drag1 else "#d97706", 1.0, 5.0)
        dot(canvas, l1_s[0], l1_s[1], 7.0, "#0a3466", 1.0)
        dot(canvas, ex1, ey1, 7.0, "#d97706" if is_drag1 else "#0284c7", 1.0)
        draw_en(canvas, "Line 1", mix(l1_s[0], ex1, 0.5), mix(l1_s[1], ey1, 0.5) - 14, sz=18, c="#0a3466", a=1.0, align=0.5)
        if u < 0.60:
            cur_x, cur_y = ex1, ey1
            mouse_down = is_drag1

    # Render Line 2
    if u >= 0.60:
        p2 = clamp((u - 0.68) / 0.22) if u >= 0.68 else 0.0
        ex2, ey2 = mix(l2_s[0], l2_e[0], p2), mix(l2_s[1], l2_e[1], p2)
        is_drag2 = (0.60 <= u < 0.90)
        if is_drag2:
            glow(canvas, ex2, ey2, 28, theme.amber, 0.45)
        line(canvas, l2_s[0], l2_s[1], ex2, ey2, "#0f766e" if not is_drag2 else "#d97706", 1.0, 5.0)
        dot(canvas, l2_s[0], l2_s[1], 7.0, "#0a3466", 1.0)
        dot(canvas, ex2, ey2, 7.0, "#d97706" if is_drag2 else "#0f766e", 1.0)
        draw_en(canvas, "Line 2", mix(l2_s[0], ex2, 0.5), mix(l2_s[1], ey2, 0.5) - 14, sz=18, c="#0f766e", a=1.0, align=0.5)
        cur_x, cur_y = ex2, ey2
        mouse_down = is_drag2
    elif u < 0.14:
        g0 = intro(u, 0.0, 0.14)
        cur_x, cur_y = mix(cx0 + cw * 0.5, l1_s[0], g0), mix(cy0 + ch * 0.5, l1_s[1], g0)

    _draw_cursor(canvas, cur_x, cur_y, mouse_down, a0)

    # Bottom live event console pill
    box(canvas, rx + 28, ry + rh - 64, rw - 56, 46, 14, theme.dark_card, a0)
    draw_text(canvas, f"LIVE EVENT  |  {event_badge}", rx + rw * 0.5, ry + rh - 34, 21, theme.highlight if mouse_down else theme.accent, True, family="Menlo", align=0.5, maxw=rw - 88, a=a0)
