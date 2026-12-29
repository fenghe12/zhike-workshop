#!/usr/bin/env python3
"""Custom mechanism animation for Course 01 Stanford CS 106AX Slide 7:
DrawDots.js live interactive canvas + closure(gw) callback execution animation.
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
    polygon,
    traveling_pulse,
)
from themes import Theme


def _draw_cursor(canvas: sk.Canvas, x: float, y: float, clicking: bool, a: float) -> None:
    pts = [(x, y), (x, y + 26), (x + 7, y + 20), (x + 14, y + 30), (x + 18, y + 27), (x + 11, y + 17), (x + 20, y + 17)]
    polygon(canvas, pts, "#ffffff" if not clicking else "#ffda83", a)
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
        spec.get("headline", "DrawDots.js：闭包捕获 gw 与点击回调执行机理"),
        spec.get("subhead", "LIVE EVENT CALLBACK SIMULATION & CLOSURE MEMORY CAPTURE"),
        t,
    )
    a0 = intro(t, 0.05, 0.45)

    # Left: Code execution card with active line highlight + Closure memory bubble
    lx, ly, lw, lh = 96, 260, 812, 434
    panel(canvas, lx, ly, lw, lh, theme, r=22, light=False, a=a0)
    draw_en(canvas, "DrawDots.js", lx + 28, ly + 42, sz=22, c=theme.accent, a=a0)
    code_lines = [
        "function DrawDots() {",
        "  let gw = GWindow(500, 300);",
        "  let clickAction = function(e) {",
        "    let dot = GOval(e.getX()-r, e.getY()-r, 2*r, 2*r);",
        "    dot.setFilled(true);",
        "    gw.add(dot);   // 经由闭包访问外部变量 gw",
        "  };",
        "  gw.addEventListener(\"click\", clickAction);",
        "}",
    ]

    # Define 3 timed click events spread across slide duration
    clicks = [
        (dur * 0.22, 0.26, 0.34, "(130, 102)"),
        (dur * 0.50, 0.56, 0.58, "(280, 174)"),
        (dur * 0.76, 0.76, 0.30, "(380, 90)"),
    ]
    recent_click = -1
    click_age = 99.0
    for idx, (ct, _, _, _) in enumerate(clicks):
        if t >= ct and (t - ct) < click_age:
            recent_click = idx
            click_age = t - ct

    firing = (recent_click >= 0 and click_age < 1.35)
    active_line = 5 if firing and click_age > 0.45 else (3 if firing else (7 if t > dur * 0.12 else 1))

    for i, cl in enumerate(code_lines):
        cy = ly + 74 + i * 38
        if i == active_line:
            box(canvas, lx + 18, cy - 24, lw - 36, 34, 8, theme.amber if firing else theme.primary, 0.34 * a0)
            box(canvas, lx + 18, cy - 24, 5, 34, 2.5, theme.highlight if firing else theme.accent, a0)
        col = theme.highlight if i == active_line else (theme.accent if "gw" in cl else theme.white)
        draw_text(canvas, cl, lx + 34, cy, 22, col, bold=(i == active_line), family="Menlo", maxw=lw - 56, a=a0)

    # Bottom-left: Closure memory capsule
    cy_mem = 716
    panel(canvas, lx, cy_mem, lw, 190, theme, r=22, light=False, active=firing, a=a0)
    box(canvas, lx + 26, cy_mem + 22, 168, 34, 17, theme.amber if firing else theme.primary, a0)
    draw_text(canvas, "Closure 闭包环境", lx + 110, cy_mem + 46, 19, theme.white, True, align=0.5, a=a0)
    draw_math(canvas, "clickAction 打包保存了外层变量 gw 的引用", lx + 214, cy_mem + 47, sz=24, c=theme.white, bold=True, maxw=lw - 240, a=a0)

    # Memory pill boxes inside closure
    box(canvas, lx + 28, cy_mem + 78, 350, 86, 16, theme.dark_glass, a0)
    draw_en(canvas, "CAPTURED VARIABLE", lx + 48, cy_mem + 106, sz=15, c=theme.accent, a=a0)
    draw_text(canvas, "gw  →  GWindow(500×300)", lx + 48, cy_mem + 142, 23, theme.highlight if firing else theme.white, True, family="Menlo", a=a0)

    box(canvas, lx + 408, cy_mem + 78, 376, 86, 16, theme.dark_glass, a0)
    draw_en(canvas, "LAST EVENT PARAMETER e", lx + 428, cy_mem + 106, sz=15, c=theme.accent, a=a0)
    ev_txt = f"e.getX(), e.getY() = {clicks[recent_click][3]}" if recent_click >= 0 else "等待用户鼠标点击..."
    draw_text(canvas, ev_txt, lx + 428, cy_mem + 142, 22, theme.highlight if firing else theme.ice, True, family="Menlo", maxw=340, a=a0)

    # Right: Live Interactive GWindow Canvas Simulator!
    rx, ry, rw, rh = 960, 260, 864, 646
    panel(canvas, rx, ry, rw, rh, theme, r=24, light=True, active=firing, a=a0)
    # macOS window chrome header
    box(canvas, rx + 2, ry + 2, rw - 4, 52, 22, "#dbeafe", a0)
    dot(canvas, rx + 32, ry + 28, 7.5, "#ef4444", a0)
    dot(canvas, rx + 56, ry + 28, 7.5, "#f59e0b", a0)
    dot(canvas, rx + 80, ry + 28, 7.5, "#22c55e", a0)
    draw_en(canvas, "DrawDots  —  GWindow (500 × 300)", rx + rw * 0.5, ry + 35, sz=20, c=theme.ink, a=a0, align=0.5)

    # White drawing canvas
    cx0, cy0, cw, ch = rx + 28, ry + 76, rw - 56, rh - 144
    box(canvas, cx0, cy0, cw, ch, 14, "#ffffff", a0)
    box(canvas, cx0, cy0, cw, ch, 14, "#94a3b8", 0.55 * a0, 1.5)
    for gx in range(int(cx0) + 60, int(cx0 + cw), 80):
        line(canvas, gx, cy0, gx, cy0 + ch, "#e2e8f0", 0.85 * a0, 1.0)
    for gy in range(int(cy0) + 60, int(cy0 + ch), 80):
        line(canvas, cx0, gy, cx0 + cw, gy, "#e2e8f0", 0.85 * a0, 1.0)

    # Spawned dots & click ripple waves
    for idx, (ct, ux, uy, coord_lbl) in enumerate(clicks):
        if t < ct:
            continue
        age = t - ct
        dx, dy = cx0 + ux * cw, cy0 + uy * ch
        # Expanding ripple ring
        if age < 1.1:
            rr = 14 + age * 68
            dot(canvas, dx, dy, rr, theme.amber, (1.0 - age / 1.1) * 0.85, stroke=3.0)
        # Spawned blue GOval dot (pop in smoothly)
        sc = intro(age, 0.0, 0.25)
        glow(canvas, dx, dy, 38 * sc, theme.primary, 0.28 * sc)
        dot(canvas, dx, dy, 22 * sc, "#1d4ed8", sc)
        dot(canvas, dx, dy, 22 * sc, "#0a3466", sc, stroke=2.0)
        draw_en(canvas, f"#{idx+1} {coord_lbl}", dx, dy + 44, sz=17, c=theme.ink, a=sc, align=0.5)

    # Smooth moving mouse cursor gliding between click targets
    cur_x, cur_y = cx0 + cw * 0.14, cy0 + ch * 0.72
    clicking_now = False
    for idx, (ct, ux, uy, _) in enumerate(clicks):
        tx, ty = cx0 + ux * cw, cy0 + uy * ch
        if t < ct:
            prev_t = clicks[idx - 1][0] + 0.35 if idx > 0 else 0.0
            px = cx0 + clicks[idx - 1][1] * cw if idx > 0 else cx0 + cw * 0.14
            py = cy0 + clicks[idx - 1][2] * ch if idx > 0 else cy0 + ch * 0.72
            u = intro(t, prev_t, max(0.35, ct - prev_t))
            cur_x, cur_y = mix(px, tx, u), mix(py, ty, u)
            break
        else:
            cur_x, cur_y = tx, ty
            if (t - ct) < 0.25:
                clicking_now = True

    _draw_cursor(canvas, cur_x, cur_y, clicking_now, a0)

    # Connector pulse between Closure(gw) and GWindow when firing
    if firing:
        arrow(canvas, lx + lw + 6, cy_mem + 95, rx - 8, cy_mem + 95, 1.0, theme.highlight, w=4.5, head=16, a=a0)
        traveling_pulse(canvas, lx + lw + 6, cy_mem + 95, rx - 8, cy_mem + 95, t, theme.highlight, speed=1.6, a=a0)

    # Status bar inside GWindow footer
    n_dots = sum(1 for (ct, _, _, _) in clicks if t >= ct)
    draw_math(canvas, f"已触发 click 回调次数：{n_dots}   |   gw.add(dot) 实时添加图形对象", rx + rw * 0.5, ry + rh - 24, sz=22, c=theme.ink, bold=True, align=0.5, a=a0)
