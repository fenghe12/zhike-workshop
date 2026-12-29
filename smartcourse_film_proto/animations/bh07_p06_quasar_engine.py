#!/usr/bin/env python3
"""Custom mechanism animation for Course 07 Texas Astronomy Slide 6:
Relativistic Supermassive Black Hole accretion disk + twin magnetic polar jets
+ animated E = epsilon * m * c^2 mass-to-energy efficiency comparison
(0.7% nuclear H->He fusion vs ~10-40% black hole gravitational accretion).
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
    glow,
    grad_paint,
    intro,
    line,
    mix,
    paint,
    panel,
    polygon,
)
from themes import Theme, hex_color


def _rot_pt(x: float, y: float, cx: float, cy: float, ang: float) -> tuple[float, float]:
    ca, sa = math.cos(ang), math.sin(ang)
    return (cx + x * ca - y * sa, cy + x * sa + y * ca)


def _draw_polar_jet(
    canvas: sk.Canvas,
    cx: float,
    cy: float,
    ang: float,
    sign: float,
    t: float,
    a: float,
    jet_len: float = 252.0,
) -> None:
    """Draw one relativistic magnetic polar jet cone with rotating helical B-field and moving plasma knots."""
    # Translucent outer plasma sheath cone + bright inner core cone
    layers = [
        (8.0, 44.0, "#38bdf8", 0.16 * a),
        (5.0, 24.0, "#67e8f9", 0.34 * a),
        (2.5, 10.0, "#ffffff", 0.72 * a),
    ]
    start_r = 38.0
    for w0, w1, col, al in layers:
        p0 = _rot_pt(-w0, sign * start_r, cx, cy, ang)
        p1 = _rot_pt(w0, sign * start_r, cx, cy, ang)
        p2 = _rot_pt(w1, sign * jet_len, cx, cy, ang)
        p3 = _rot_pt(-w1, sign * jet_len, cx, cy, ang)
        pth = sk.Path()
        pth.moveTo(*p0)
        pth.lineTo(*p1)
        pth.lineTo(*p2)
        pth.lineTo(*p3)
        pth.close()
        x_base, y_base = _rot_pt(0.0, sign * start_r, cx, cy, ang)
        x_tip, y_tip = _rot_pt(0.0, sign * jet_len, cx, cy, ang)
        gp = sk.Paint(AntiAlias=True)
        gp.setShader(
            sk.GradientShader.MakeLinear(
                [(x_base, y_base), (x_tip, y_tip)],
                [hex_color(col, al), hex_color(col, al * 0.55), hex_color(col, 0.0)],
                [0.0, 0.58, 1.0],
            )
        )
        canvas.drawPath(pth, gp)

    # Rotating helical magnetic field lines (2 intertwined strands)
    for strand in (0, 1):
        pth = sk.Path()
        phase0 = strand * math.pi + t * 4.2
        steps = 46
        for k in range(steps):
            u = k / (steps - 1)
            yy = sign * mix(start_r + 6.0, jet_len - 10.0, u)
            rad = mix(11.0, 38.0, u)
            xx = rad * math.sin(u * 13.5 - phase0)
            px, py = _rot_pt(xx, yy, cx, cy, ang)
            if k == 0:
                pth.moveTo(px, py)
            else:
                pth.lineTo(px, py)
        col = "#67e8f9" if strand == 0 else "#a5b4fc"
        canvas.drawPath(pth, paint(col, 0.42 * a, 1.7))

    # Fast outward-traveling relativistic plasma knots
    for k in range(5):
        u = (t * 0.52 + k * 0.20 + (0.10 if sign > 0 else 0.0)) % 1.0
        yy = sign * mix(start_r + 14.0, jet_len - 18.0, u)
        wob = 3.5 * math.sin(u * 10.0 + k)
        kx, ky = _rot_pt(wob, yy, cx, cy, ang)
        fade = math.sin(u * math.pi)
        r_glow = mix(10.0, 22.0, u)
        glow(canvas, kx, ky, r_glow, "#67e8f9", 0.52 * fade * a)
        dot(canvas, kx, ky, mix(3.2, 5.2, u), "#ffffff", 0.92 * fade * a)


def _draw_accretion_half(
    canvas: sk.Canvas,
    cx: float,
    cy: float,
    ang: float,
    t: float,
    a: float,
    front: bool,
) -> None:
    """Draw back or front half of relativistic Doppler-beamed accretion disk with orbiting plasma."""
    tilt_y = 0.30
    rings = [
        (228, "#7c2d12", "#f97316", 0.36, 9.0, 0.55),
        (196, "#b45309", "#fb923c", 0.48, 8.5, 0.72),
        (166, "#d97706", "#fbbf24", 0.62, 8.0, 0.95),
        (138, "#f59e0b", "#fde047", 0.76, 7.2, 1.25),
        (112, "#fbbf24", "#fef08a", 0.86, 6.2, 1.65),
        (88, "#fde68a", "#e0f2fe", 0.92, 5.2, 2.20),
        (68, "#bae6fd", "#ffffff", 0.96, 4.2, 2.95),
    ]
    n_seg = 44
    th_start = 0.0 if front else math.pi
    th_end = math.pi if front else 2.0 * math.pi

    for rad, col_dim, col_bright, al, sw, omega in rings:
        for i in range(n_seg):
            th0 = mix(th_start, th_end, i / n_seg)
            th1 = mix(th_start, th_end, (i + 1) / n_seg)
            thm = 0.5 * (th0 + th1)
            # Relativistic Doppler beaming: left side (cos < 0) approaching -> brighter/hotter
            beam = clamp(0.55 - 0.45 * math.cos(thm))
            # Subtle spiral ripple moving around disk
            ripple = 0.78 + 0.22 * math.sin(3.0 * thm - t * omega * 2.4 + rad * 0.06)
            x0, y0 = _rot_pt(rad * math.cos(th0), rad * tilt_y * math.sin(th0), cx, cy, ang)
            x1, y1 = _rot_pt(rad * math.cos(th1), rad * tilt_y * math.sin(th1), cx, cy, ang)
            col = col_bright if beam > 0.52 else col_dim
            line(canvas, x0, y0, x1, y1, col, al * ripple * (0.65 + 0.35 * beam) * a, sw * (0.82 + 0.25 * beam))

    # Animated orbiting plasma clumps spiraling faster near ISCO
    for k in range(38):
        u_r = ((k * 0.371) % 1.0)
        rad = mix(64.0, 224.0, u_r)
        omega = 2.8 / ((rad / 70.0) ** 1.35)
        th = (k * 1.618 + t * omega) % (2.0 * math.pi)
        is_front = (0.0 <= th <= math.pi)
        if is_front != front:
            continue
        lx = rad * math.cos(th)
        ly = rad * tilt_y * math.sin(th)
        px, py = _rot_pt(lx, ly, cx, cy, ang)
        beam = clamp(0.55 - 0.45 * math.cos(th))
        col = "#ffffff" if rad < 92 else ("#fde047" if beam > 0.5 else "#fb923c")
        r_dot = mix(3.6, 2.0, u_r) * (0.85 + 0.35 * beam)
        glow(canvas, px, py, r_dot * 3.2, col, 0.36 * a)
        dot(canvas, px, py, r_dot, col, 0.92 * a)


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
        spec.get("headline", "类星体能量引擎：引力吸积效率远超核聚变"),
        spec.get("subhead", "LYNDEN-BELL (1969) · RELATIVISTIC ACCRETION DISK, JETS & E = εmc²"),
        t,
    )
    bi = active_beat_index(beat_times, t)
    a0 = intro(t, 0.05, 0.45)

    # =========================================================================
    # LEFT STAGE: Relativistic SMBH Accretion Disk + Twin Magnetic Polar Jets
    # =========================================================================
    lx, ly, lw, lh = 96, 260, 910, 648
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, active=(bi >= 1), a=a0)
    draw_text(canvas, "超大质量黑洞吸积与双极喷流", lx + 30, ly + 48, 27, theme.white, True, a=a0)
    draw_en(canvas, "SMBH QUASAR ENGINE", lx + lw - 30, ly + 46, sz=17, c=theme.accent, a=0.85 * a0, align=1.0)

    vx, vy, vw, vh = lx + 24, ly + 68, lw - 48, lh - 92
    box(canvas, vx, vy, vw, vh, 18, "#020616", 0.96 * a0)
    box(canvas, vx, vy, vw, vh, 18, theme.accent, 0.25 * a0, 1.4)

    cx, cy = vx + vw * 0.50, vy + vh * 0.51
    jet_ang = -0.22  # ~-12.6 deg cinematic tilt

    canvas.save()
    canvas.clipRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(vx, vy, vw, vh), 18, 18), doAntiAlias=True)

    # Subtle background deep-space stars inside viewport
    for s_i in range(36):
        sx = vx + ((s_i * 197 + 41) % int(vw - 20)) + 10
        sy = vy + ((s_i * 113 + 29) % int(vh - 20)) + 10
        tw = 0.35 + 0.35 * math.sin(t * 2.0 + s_i)
        dot(canvas, sx, sy, 1.3 + (s_i % 2) * 0.7, theme.ice, tw * a0)

    # Ambient central corona glow
    glow(canvas, cx, cy, 245, "#f59e0b", 0.16 * a0)
    glow(canvas, cx, cy, 130, "#38bdf8", 0.18 * a0)

    # 1. Back accretion disk half
    _draw_accretion_half(canvas, cx, cy, jet_ang, t, a0, front=False)

    # 2. Upper polar jet (partially emerging behind photon ring)
    _draw_polar_jet(canvas, cx, cy, jet_ang, -1.0, t, a0, jet_len=246.0)

    # 3. Gravitationally lensed upper & lower photon halo arcs + black hole shadow
    canvas.save()
    canvas.translate(cx, cy)
    canvas.rotate(math.degrees(jet_ang))
    # Lensed halo ring (warped back-of-disk light arching over & under horizon)
    canvas.drawOval(sk.Rect.MakeXYWH(-62, -56, 124, 112), paint("#fb923c", 0.38 * a0, 8.5))
    canvas.drawOval(sk.Rect.MakeXYWH(-53, -49, 106, 98), paint("#fde047", 0.72 * a0, 4.2))
    canvas.drawOval(sk.Rect.MakeXYWH(-46, -44, 92, 88), paint("#ffffff", 0.90 * a0, 2.0))
    # Event Horizon pitch-black shadow
    dot(canvas, 0, 0, 43.0, "#01030b", a0)
    canvas.restore()

    # 4. Front accretion disk half crossing in front of shadow
    _draw_accretion_half(canvas, cx, cy, jet_ang, t, a0, front=True)

    # 5. Lower polar jet
    _draw_polar_jet(canvas, cx, cy, jet_ang, 1.0, t, a0, jet_len=246.0)

    # Clean non-occluding annotation tags anchored in viewport corners
    # Top-left: Twin magnetic jets
    box(canvas, vx + 18, vy + 18, 256, 56, 12, theme.dark_glass, 0.88 * a0)
    box(canvas, vx + 18, vy + 18, 256, 56, 12, theme.accent, 0.55 * a0, 1.3)
    draw_text(canvas, "双极磁流体喷流", vx + 34, vy + 42, 20, theme.accent, True, a=a0)
    draw_math(canvas, "沿自转轴加速至近光速 c", vx + 34, vy + 64, sz=16, c=theme.ice, a=0.92 * a0)

    # Bottom-left: Relativistic accretion disk
    box(canvas, vx + 18, vy + vh - 76, 294, 58, 12, theme.dark_glass, 0.88 * a0)
    box(canvas, vx + 18, vy + vh - 76, 294, 58, 12, theme.amber, 0.60 * a0, 1.3)
    draw_text(canvas, "炽热相对论吸积盘", vx + 34, vy + vh - 51, 20, theme.highlight, True, a=a0)
    draw_math(canvas, "气体盘旋坠落释放引力势能", vx + 34, vy + vh - 28, sz=16, c=theme.ice, a=0.92 * a0)

    # Top-right: Scale & mass readout
    box(canvas, vx + vw - 252, vy + 18, 234, 56, 12, theme.dark_glass, 0.88 * a0)
    box(canvas, vx + vw - 252, vy + 18, 234, 56, 12, theme.ice, 0.35 * a0, 1.2)
    draw_math(canvas, "引擎尺度 ≤ 太阳系", vx + vw - 135, vy + 42, sz=19, c=theme.white, bold=True, align=0.5, a=a0)
    draw_math(canvas, "M_• ≈ 10^6 – 10^9 M_☉", vx + vw - 135, vy + 64, sz=17, c=theme.accent, bold=True, align=0.5, a=a0)

    canvas.restore()

    # =========================================================================
    # RIGHT STAGE: Animated E = ε m c^2 Energy Conversion Comparison
    # =========================================================================
    rx, ry, rw, rh = 1034, 260, 790, 648
    panel(canvas, rx, ry, rw, rh, theme, r=24, light=False, active=True, a=a0)
    draw_text(canvas, "质能转化效率定量对比", rx + 30, ry + 48, 27, theme.white, True, a=a0)
    draw_math(canvas, "E = ε · m · c^2", rx + rw - 30, ry + 48, sz=25, c=theme.highlight, bold=True, align=1.0, a=a0)

    # Top Quasar Energy Demand Box (Lynden-Bell 1969 starting constraint)
    bx0, by0, bw0, bh0 = rx + 26, ry + 70, rw - 52, 76
    box(canvas, bx0, by0, bw0, bh0, 14, theme.dark_glass, 0.92 * a0)
    box(canvas, bx0, by0, bw0, bh0, 14, theme.ice, 0.28 * a0, 1.2)
    box(canvas, bx0 + 14, by0 + 16, 6, bh0 - 32, 3, theme.accent, a0)
    draw_math(canvas, "类星体射电晕总能量  E ≥ 10^{54} J", bx0 + 34, by0 + 34, sz=22, c=theme.white, bold=True, a=a0)
    draw_math(canvas, "按 E = m c^2 折算，纯粹光能即相当于  10^7 M_☉  质量", bx0 + 34, by0 + 62, sz=19, c=theme.ice, a=0.92 * a0)

    # Progress drivers cleanly animated over time t across beats
    b1_start = beat_times[1][0] if len(beat_times) > 1 else dur * 0.48
    p_nuc = clamp(intro(t, 0.35, min(3.2, max(1.6, b1_start * 0.72))))
    p_bh = clamp(intro(t, max(0.8, b1_start - 0.35), min(4.0, max(2.0, (dur - b1_start) * 0.75))))
    # Smooth spin sweep inside BH efficiency: 10% (Schwarzschild) -> 40% (spinning Kerr)
    bh_eff_pct = mix(10.0, 40.0, clamp((t - b1_start) / max((dur - b1_start) * 0.62, 1.5))) if p_bh > 0.35 else mix(0.0, 10.0, p_bh / 0.35)

    # --- Comparison Track 1: Nuclear H -> He Fusion (ε = 0.7%) ---
    c1y, c1h = ry + 164, 144
    c1_act = (bi == 0)
    box(canvas, bx0, c1y, bw0, c1h, 16, "#1a1324" if c1_act else theme.dark_glass, 0.92 * a0)
    box(canvas, bx0, c1y, bw0, c1h, 16, theme.amber if c1_act else theme.ice, (0.82 if c1_act else 0.26) * a0, 2.2 if c1_act else 1.2)
    draw_text(canvas, "恒星核聚变（H → He）", bx0 + 22, c1y + 36, 23, theme.white, True, a=a0)
    draw_math(canvas, f"ε ≈ {0.7 * p_nuc:.1f}%  (不足 1%)", bx0 + bw0 - 22, c1y + 36, sz=23, c="#fb923c", bold=True, align=1.0, a=a0)

    # Meter bar track (scale 0% .. 45% across width bar_w)
    bar_x, bar_w, bar_h = bx0 + 22, bw0 - 44, 34
    bar1_y = c1y + 54
    box(canvas, bar_x, bar1_y, bar_w, bar_h, 10, "#090f24", 0.95 * a0)
    # 0.7% on 45% scale = 1.56% of width (~11px minimum visible glowing sliver)
    w_nuc = max(4.0, bar_w * (0.7 / 45.0) * p_nuc) if p_nuc > 0.02 else 0.0
    if w_nuc > 0:
        box(canvas, bar_x, bar1_y, max(w_nuc, 12.0 * p_nuc), bar_h, 8, "#f97316", a0)
        glow(canvas, bar_x + max(w_nuc, 12.0 * p_nuc), bar1_y + bar_h * 0.5, 16, "#fb923c", 0.55 * a0)
    # Gray leftover waste mass indicator on remainder of bar
    draw_math(canvas, "99.3% 留作残余质量（~10^9 M_☉ 灰烬）", bar_x + 30, bar1_y + 24, sz=18, c="#fda4af", bold=False, a=0.90 * p_nuc * a0)
    draw_math(canvas, "若塞入太阳系尺度，引力收缩本身已释放 ~10^{55} J", bx0 + 22, c1y + 122, sz=19, c=theme.ice, a=0.92 * a0)

    # --- Comparison Track 2: Black Hole Gravitational Accretion (ε = 10% - 40%) ---
    c2y, c2h = ry + 324, 158
    c2_act = (bi >= 1)
    box(canvas, bx0, c2y, bw0, c2h, 16, "#081f38" if c2_act else theme.dark_glass, 0.94 * a0)
    box(canvas, bx0, c2y, bw0, c2h, 16, theme.accent if c2_act else theme.ice, (0.90 if c2_act else 0.28) * a0, 2.4 if c2_act else 1.2)
    draw_text(canvas, "黑洞引力吸积（旋转黑洞引擎）", bx0 + 22, c2y + 36, 23, theme.white, True, a=a0)
    draw_math(canvas, f"ε ≈ {bh_eff_pct:.0f}%  (10% – 40%)", bx0 + bw0 - 22, c2y + 36, sz=24, c=theme.accent, bold=True, align=1.0, a=a0)

    bar2_y = c2y + 54
    box(canvas, bar_x, bar2_y, bar_w, bar_h, 10, "#061026", 0.95 * a0)
    # Reference tick marks at 10%, 20%, 30%, 40%
    for pct in (10, 20, 30, 40):
        tx = bar_x + bar_w * (pct / 45.0)
        line(canvas, tx, bar2_y, tx, bar2_y + bar_h, theme.ice, 0.22 * a0, 1.1)
    w_bh = bar_w * clamp(bh_eff_pct / 45.0, 0.0, 0.94)
    if w_bh > 4.0:
        box(canvas, bar_x, bar2_y, w_bh, bar_h, 10, grad_paint(bar_x, bar2_y, bar_x + w_bh, bar2_y, ["#0284c7", "#38bdf8", "#67e8f9", "#fde047"], a0))
        # Animated energy flow pulses inside the BH efficiency bar
        for kp in range(4):
            u_p = (t * 0.85 + kp * 0.25) % 1.0
            px = bar_x + u_p * max(w_bh - 10.0, 1.0)
            dot(canvas, px, bar2_y + bar_h * 0.5, 4.0, "#ffffff", 0.82 * a0)
        glow(canvas, bar_x + w_bh, bar2_y + bar_h * 0.5, 22, theme.highlight, 0.65 * a0)
        dot(canvas, bar_x + w_bh, bar2_y + bar_h * 0.5, 5.5, "#ffffff", a0)

    # Scale ticks below bar 2
    for pct, lbl in [(0, "0%"), (10, "10% 无自转"), (25, "25%"), (40, "40% 强自转")]:
        tx = bar_x + bar_w * (pct / 45.0)
        draw_math(canvas, lbl, tx, bar2_y + 56, sz=15, c=theme.ice, align=0.0 if pct == 0 else 0.5, a=0.80 * a0)

    draw_math(canvas, "转化效率为氢核聚变的 15 至 50 倍，极少量气体即可点亮类星体", bx0 + 22, c2y + 140, sz=19, c=theme.highlight, bold=True, maxw=bw0 - 44, a=a0)

    # --- Bottom Takeaway Box: Donald Lynden-Bell (1969) ---
    c3y, c3h = ry + 498, 126
    box(canvas, bx0, c3y, bw0, c3h, 16, "#06122c", 0.94 * a0)
    box(canvas, bx0, c3y, bw0, c3h, 16, theme.highlight, 0.52 * a0, 1.5)
    box(canvas, bx0 + 16, c3y + 18, 6, c3h - 36, 3, theme.highlight, a0)
    draw_text(canvas, "Donald Lynden-Bell（1969）核心结论", bx0 + 36, c3y + 38, 22, theme.highlight, True, a=a0)
    draw_wrapped_math(
        canvas,
        "试图以核燃料解释类星体时，堆积质量仅凭引力收缩即释放 ~10^{55} J，超大质量黑洞引力吸积主导类星体供能。",
        bx0 + 36,
        c3y + 72,
        bw0 - 58,
        sz=20,
        c=theme.white,
        a=0.95 * a0,
        line_h=32,
        max_lines=2,
    )
