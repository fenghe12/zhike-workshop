#!/usr/bin/env python3
"""Custom mechanism animation for Course 07 Texas Astronomy Slide 18:
M31 nuclear disk rotating across the spectrograph slit (approaching blue-shifted
vs receding red-shifted starlight), synchronized 2D absorption-line Doppler zigzag
spectrum, and live animated Keplerian rotation speed curve v(r) spike proving
M_BH ≈ 10^8 M_sun.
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
    paint,
    panel,
)
from themes import Theme


def _m31_velocity_kms(r_arcsec: float) -> float:
    """Smooth empirical M31 nuclear rotation profile matching Kormendy (1988) & Kormendy & Bender (1999).
    Negative r (upper slit, receding) -> negative or positive?
    Convention matching Slide 18 spectrum (upper = Redshift/receding, lower = Blueshift/approaching):
      r < 0 (upper slit) -> receding (+v, redshift, bends left toward Red)
      r > 0 (lower slit) -> approaching (-v, blueshift, bends right toward Blue)
    Peaks near ±155 km/s at |r| ≈ 1.1 arcsec, falling as Keplerian ~1/sqrt(r) before settling to bulge ~±30 km/s.
    """
    r = r_arcsec
    # Sharp Keplerian nuclear black hole peak near |r| ≈ 1.1"
    bh_term = -310.0 * r / (r * r + 1.25)
    # Outer smooth galactic bulge rotation (~±30 km/s)
    bulge_term = -32.0 * math.tanh(r / 6.5)
    return bh_term + bulge_term


def _no_bh_velocity_kms(r_arcsec: float) -> float:
    """Baseline rotation curve if M31 had only visible stars and NO central supermassive black hole."""
    return -36.0 * math.tanh(r_arcsec / 5.5)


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
        spec.get("headline", "M 31 核盘多普勒频移：一亿倍太阳质量黑洞"),
        spec.get("subhead", "SPECTROGRAPH SLIT DOPPLER ZIGZAG & KEPLERIAN ROTATION SPIKE (M• ≈ 10⁸ M☉)"),
        t,
    )
    bi = active_beat_index(beat_times, t)
    a0 = intro(t, 0.05, 0.45)

    # Smooth continuous slit scanning position u_scan in [-0.82, +0.82]
    # Sweeps from upper redshifted half (22%) -> steep nuclear core (55%) -> lower blueshifted half (85%)
    u_frac = clamp(t / max(dur, 4.0))
    u_scan = mix(-0.78, 0.78, u_frac) + 0.14 * math.sin(u_frac * math.pi * 3.0)
    u_scan = clamp(u_scan, -0.84, 0.84)
    r_scan = u_scan * 12.0  # -10.1" .. +10.1"
    v_scan = _m31_velocity_kms(r_scan)

    # =========================================================================
    # PANEL 1 (LEFT): Rotating M31 Nuclear Disk + Vertical Spectrograph Slit
    # =========================================================================
    x1, y1, w1, h1 = 96, 260, 548, 648
    panel(canvas, x1, y1, w1, h1, theme, r=24, light=False, active=(bi == 0), a=a0)
    draw_text(canvas, "M 31 核盘与光谱狭缝", x1 + 26, y1 + 48, 26, theme.white, True, a=a0)
    draw_en(canvas, "SLIT VIEW", x1 + w1 - 26, y1 + 46, sz=16, c=theme.accent, a=0.85 * a0, align=1.0)

    vx1, vy1, vw1, vh1 = x1 + 22, y1 + 68, w1 - 44, 446
    box(canvas, vx1, vy1, vw1, vh1, 16, "#030716", 0.96 * a0)
    box(canvas, vx1, vy1, vw1, vh1, 16, theme.ice, 0.24 * a0, 1.2)

    cx1, cy1 = vx1 + vw1 * 0.50, vy1 + vh1 * 0.50

    canvas.save()
    canvas.clipRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(vx1, vy1, vw1, vh1), 16, 16), doAntiAlias=True)

    # Faint host bulge glow
    glow(canvas, cx1, cy1, 210, "#93c5fd", 0.14 * a0)
    glow(canvas, cx1, cy1, 95, "#fde047", 0.22 * a0)

    # Tilted elliptical orbit guides (major axis vertical along slit so top recedes & bottom approaches!)
    for r_maj in (48, 92, 138, 182):
        r_min = r_maj * 0.42
        canvas.drawOval(
            sk.Rect.MakeXYWH(cx1 - r_min, cy1 - r_maj, r_min * 2.0, r_maj * 2.0),
            paint(theme.ice, 0.13 * a0, 1.2),
        )

    # Animated orbiting nuclear stars with Keplerian speed & Doppler redshift/blueshift coloring
    for k in range(56):
        u_r = ((k * 0.317) % 1.0)
        r_maj = mix(24.0, 184.0, u_r)
        r_min = r_maj * 0.42
        # Keplerian angular velocity: inner stars orbit drastically faster!
        omega = 2.6 / ((r_maj / 45.0) ** 1.32)
        th = (k * 2.39996 + t * omega) % (2.0 * math.pi)
        # Orbit coordinates: y = -r_maj * sin(th) (top = negative y), x = r_min * cos(th)
        sx = cx1 + r_min * math.cos(th)
        sy = cy1 - r_maj * math.sin(th)
        # Radial line-of-sight velocity sign matches vertical side: top (sy < cy1) recedes (Red), bottom (sy > cy1) approaches (Blue)
        los = clamp((cy1 - sy) / 60.0, -1.0, 1.0)
        if los > 0.15:
            scol = "#ff5a5f"
        elif los < -0.15:
            scol = "#38bdf8"
        else:
            scol = "#fef08a"
        r_star = mix(4.2, 2.2, u_r)
        # Motion trail tail behind star
        th_prev = th - 0.14 * clamp(omega * 0.35, 0.2, 1.2)
        tx = cx1 + r_min * math.cos(th_prev)
        ty = cy1 - r_maj * math.sin(th_prev)
        line(canvas, tx, ty, sx, sy, scol, 0.45 * a0, 1.8)
        glow(canvas, sx, sy, r_star * 3.0, scol, 0.35 * a0)
        dot(canvas, sx, sy, r_star, scol, 0.94 * a0)

    # Central Supermassive Black Hole core
    glow(canvas, cx1, cy1, 24, "#fde047", 0.55 * a0)
    dot(canvas, cx1, cy1, 9.5, "#020512", a0)
    dot(canvas, cx1, cy1, 9.5, "#fde047", 0.92 * a0, stroke=2.2)

    # Vertical Spectrograph Slit cutting through center
    slit_w = 22.0
    box(canvas, cx1 - slit_w * 0.5, vy1 + 10, slit_w, vh1 - 20, 4, "#ffffff", 0.08 * a0)
    line(canvas, cx1 - slit_w * 0.5, vy1 + 10, cx1 - slit_w * 0.5, vy1 + vh1 - 10, "#fde047", 0.80 * a0, 1.8)
    line(canvas, cx1 + slit_w * 0.5, vy1 + 10, cx1 + slit_w * 0.5, vy1 + vh1 - 10, "#fde047", 0.80 * a0, 1.8)

    # Live synchronized scanning cursor on slit
    y_cursor1 = cy1 + u_scan * (vh1 * 0.43)
    c_scan = "#ff5a5f" if u_scan < -0.04 else ("#38bdf8" if u_scan > 0.04 else "#fde047")
    line(canvas, vx1 + 16, y_cursor1, vx1 + vw1 - 16, y_cursor1, c_scan, 0.40 * a0, 1.4)
    glow(canvas, cx1, y_cursor1, 18, c_scan, 0.65 * a0)
    dot(canvas, cx1, y_cursor1, 5.5, "#ffffff", a0)

    # Corner Doppler direction badges (cleanly away from vertical slit!)
    box(canvas, vx1 + 14, vy1 + 14, 184, 52, 11, "#2a0b12", 0.90 * a0)
    box(canvas, vx1 + 14, vy1 + 14, 184, 52, 11, "#ff5a5f", 0.68 * a0, 1.4)
    draw_text(canvas, "上半盘 · 远离红移", vx1 + 106, vy1 + 37, 17, "#ff878b", True, align=0.5, a=a0)
    draw_en(canvas, "RECEDING (RED)", vx1 + 106, vy1 + 57, sz=13, c="#fecaca", align=0.5, a=0.9 * a0)

    box(canvas, vx1 + 14, vy1 + vh1 - 66, 184, 52, 11, "#082038", 0.90 * a0)
    box(canvas, vx1 + 14, vy1 + vh1 - 66, 184, 52, 11, "#38bdf8", 0.68 * a0, 1.4)
    draw_text(canvas, "下半盘 · 逼近蓝移", vx1 + 106, vy1 + vh1 - 43, 17, "#7dd3fc", True, align=0.5, a=a0)
    draw_en(canvas, "APPROACHING (BLUE)", vx1 + 106, vy1 + vh1 - 23, sz=13, c="#e0f2fe", align=0.5, a=0.9 * a0)

    # Slit label top-right
    box(canvas, vx1 + vw1 - 150, vy1 + 14, 136, 36, 10, theme.dark_glass, 0.88 * a0)
    box(canvas, vx1 + vw1 - 150, vy1 + 14, 136, 36, 10, theme.highlight, 0.55 * a0, 1.2)
    draw_text(canvas, "光谱仪狭缝", vx1 + vw1 - 82, vy1 + 38, 18, theme.highlight, True, align=0.5, a=a0)

    canvas.restore()

    # Bottom explanation inside Panel 1
    box(canvas, vx1, y1 + 530, vw1, 96, 14, theme.dark_glass, 0.92 * a0)
    draw_wrapped_math(
        canvas,
        "狭缝切过 M 31 核盘中心：中心引力越强，靠近核心的恒星公转越快，上下两侧星光产生强烈红蓝多普勒频移。",
        vx1 + 18,
        y1 + 562,
        vw1 - 36,
        sz=19,
        c=theme.ice,
        a=a0,
        line_h=30,
        max_lines=3,
    )

    # =========================================================================
    # PANEL 2 (CENTER): Real M31 2D Spectrum + Synchronized Absorption Zigzag
    # =========================================================================
    x2, y2, w2, h2 = 668, 260, 444, 648
    panel(canvas, x2, y2, w2, h2, theme, r=24, light=False, active=(bi == 0), a=a0)
    draw_text(canvas, "狭缝二维光谱锯齿", x2 + 26, y2 + 48, 26, theme.white, True, a=a0)
    draw_en(canvas, "CFHT SPECTRUM", x2 + w2 - 26, y2 + 46, sz=16, c=theme.accent, a=0.85 * a0, align=1.0)

    vx2, vy2, vw2, vh2 = x2 + 22, y2 + 68, w2 - 44, 446
    box(canvas, vx2, vy2, vw2, vh2, 16, "#2a0404", 0.96 * a0)

    # Embed authentic CFHT M31 spectrum (`img_2`) softly as real scientific substrate
    spec_img = load_skia_image(assets.get("img_2", ""))
    if spec_img is not None:
        draw_image_fit(canvas, spec_img, vx2, vy2, vw2, vh2, r=16, zoom=1.02, a=0.85 * a0, bg_fill="#2a0404")

    # Crisp glowing synchronized trace of the 3 Ca II absorption lines highlighting the Doppler zigzag!
    canvas.save()
    canvas.clipRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(vx2, vy2, vw2, vh2), 16, 16), doAntiAlias=True)
    # Subtle center nucleus dashed horizon
    cy2 = vy2 + vh2 * 0.50
    for seg in range(0, int(vw2), 18):
        line(canvas, vx2 + seg, cy2, min(vx2 + vw2, vx2 + seg + 10), cy2, "#fde047", 0.42 * a0, 1.3)

    # Trace 3 dark absorption lines at normalized horizontal fractions matching s18_img2.jpg (0.24, 0.615, 0.745)
    prog_spec = clamp(intro(t, 0.30, max(3.5, dur * 0.52)))
    line_fracs = [0.24, 0.615, 0.745]
    for lf in line_fracs:
        x_base = vx2 + vw2 * lf
        pth = sk.Path()
        n_s = 90
        max_k = max(2, int(n_s * prog_spec))
        for k in range(max_k):
            u = mix(-1.0, 1.0, k / (n_s - 1))  # -1 top .. +1 bottom
            r_arc = u * 12.0
            v_val = _m31_velocity_kms(r_arc)
            # Positive v (receding/red) -> shift LEFT (-dx); negative v (approaching/blue) -> shift RIGHT (+dx)
            dx = -v_val * 0.145
            px = x_base + dx
            py = vy2 + (0.5 + 0.45 * u) * vh2
            if k == 0:
                pth.moveTo(px, py)
            else:
                pth.lineTo(px, py)
        canvas.drawPath(pth, paint("#fde047", 0.88 * a0, 2.8))

    # Synchronized horizontal scanning bar across spectrum
    y_cursor2 = vy2 + (0.5 + 0.45 * u_scan) * vh2
    line(canvas, vx2 + 8, y_cursor2, vx2 + vw2 - 8, y_cursor2, c_scan, 0.85 * a0, 2.2)
    x_dot_main = vx2 + vw2 * 0.62 - v_scan * 0.145
    glow(canvas, x_dot_main, y_cursor2, 16, c_scan, 0.75 * a0)
    dot(canvas, x_dot_main, y_cursor2, 5.2, "#ffffff", a0)

    # Top overlay caption badge
    box(canvas, vx2 + 12, vy2 + 12, 168, 34, 10, "#050a18", 0.82 * a0)
    draw_text(canvas, "Ca II 吸收线追踪", vx2 + 96, vy2 + 35, 17, theme.highlight, True, align=0.5, a=a0)
    canvas.restore()
    box(canvas, vx2, vy2, vw2, vh2, 16, theme.accent, 0.35 * a0, 1.4)

    # Red <-> Blue wavelength direction indicator strip directly below spectrum
    wy = y2 + 530
    box(canvas, vx2, wy, vw2, 40, 12, theme.dark_glass, 0.94 * a0)
    draw_math(canvas, "← 红移 Red (长波)", vx2 + 16, wy + 27, sz=18, c="#ff878b", bold=True, a=a0)
    draw_math(canvas, "蓝移 Blue (短波) →", vx2 + vw2 - 16, wy + 27, sz=18, c="#7dd3fc", bold=True, align=1.0, a=a0)

    # Live shift readout pill
    box(canvas, vx2, y2 + 580, vw2, 46, 12, "#061530", 0.92 * a0)
    box(canvas, vx2, y2 + 580, vw2, 46, 12, c_scan, 0.55 * a0, 1.3)
    dir_txt = "红移" if v_scan > 8 else ("蓝移" if v_scan < -8 else "核中心")
    draw_math(
        canvas,
        f"当前采样  r = {r_scan:+.1f}″  |  {dir_txt}  v = {v_scan:+.0f} km/s",
        vx2 + vw2 * 0.5,
        y2 + 610,
        sz=19,
        c=theme.white,
        bold=True,
        align=0.5,
        a=a0,
    )

    # =========================================================================
    # PANEL 3 (RIGHT): Live Animated Keplerian Rotation Speed Curve v(r) Spike
    # =========================================================================
    x3, y3, w3, h3 = 1136, 260, 688, 648
    panel(canvas, x3, y3, w3, h3, theme, r=24, light=False, active=(bi >= 1), a=a0)
    draw_text(canvas, "开普勒旋转速度尖峰  v(r)", x3 + 28, y3 + 48, 26, theme.white, True, a=a0)
    draw_en(canvas, "KEPLERIAN SPIKE", x3 + w3 - 28, y3 + 46, sz=16, c=theme.highlight, a=0.90 * a0, align=1.0)

    # Plot canvas inside right panel (height 372 leaves clean non-overlapping room for ticks + centered axis title)
    px3, py3, pw3, ph3 = x3 + 82, y3 + 76, w3 - 112, 372
    box(canvas, px3, py3, pw3, ph3, 14, "#040a1e", 0.96 * a0)

    # Grid & zero-axes
    cy3 = py3 + ph3 * 0.50
    cx3 = px3 + pw3 * 0.50
    for v_tick in (-150, -100, -50, 0, 50, 100, 150):
        yt = cy3 - (v_tick / 200.0) * (ph3 * 0.46)
        line(canvas, px3, yt, px3 + pw3, yt, theme.ice, (0.28 if v_tick == 0 else 0.09) * a0, 1.4 if v_tick == 0 else 1.0)
        if v_tick in (-150, 0, 150):
            draw_math(canvas, f"{v_tick:+d}" if v_tick != 0 else "0", px3 - 12, yt + 6, sz=17, c=theme.ice, align=1.0, a=0.88 * a0)

    for r_tick in (-10, -5, 0, 5, 10):
        xt = cx3 + (r_tick / 12.0) * (pw3 * 0.46)
        line(canvas, xt, py3, xt, py3 + ph3, theme.ice, (0.28 if r_tick == 0 else 0.09) * a0, 1.4 if r_tick == 0 else 1.0)
        draw_math(canvas, f"{r_tick:+d}″" if r_tick != 0 else "0″", xt, py3 + ph3 + 22, sz=16, c=theme.ice, align=0.5, a=0.88 * a0)

    # Axis titles (centered cleanly below tick labels -> zero overlap with +10″!)
    draw_math(canvas, "v (km/s)", px3 - 10, py3 + 20, sz=18, c=theme.accent, bold=True, align=1.0, a=a0)
    draw_math(canvas, "距核中心角距  r (arcsec)", cx3, py3 + ph3 + 48, sz=17, c=theme.ice, align=0.5, a=0.92 * a0)

    # Coordinate helper for right plot
    def _plot_xy(r_arc: float, v_val: float) -> tuple[float, float]:
        xx = cx3 + (r_arc / 12.0) * (pw3 * 0.46)
        yy = cy3 - (v_val / 200.0) * (ph3 * 0.46)
        return (xx, yy)

    # 1. Baseline "No Black Hole (Stars Only)" dashed curve
    n_curve = 140
    for i in range(0, n_curve - 1, 2):
        r0 = mix(-12.0, 12.0, i / (n_curve - 1))
        r1 = mix(-12.0, 12.0, (i + 1) / (n_curve - 1))
        p0 = _plot_xy(r0, _no_bh_velocity_kms(r0))
        p1 = _plot_xy(r1, _no_bh_velocity_kms(r1))
        line(canvas, p0[0], p0[1], p1[0], p1[1], "#94a3b8", 0.62 * a0, 2.2)

    # 2. Live progressive draw of M31 Black Hole Keplerian Spike curve synchronized across beats!
    prog_v = clamp(intro(t, 0.35, max(5.0, dur * 0.68)))
    max_i = max(2, int(n_curve * prog_v))
    for i in range(max_i - 1):
        r0 = mix(-12.0, 12.0, i / (n_curve - 1))
        r1 = mix(-12.0, 12.0, (i + 1) / (n_curve - 1))
        v0 = _m31_velocity_kms(r0)
        v1 = _m31_velocity_kms(r1)
        p0 = _plot_xy(r0, v0)
        p1 = _plot_xy(r1, v1)
        seg_col = "#ff6b6b" if r0 < -0.2 else ("#38bdf8" if r0 > 0.2 else "#fde047")
        line(canvas, p0[0], p0[1], p1[0], p1[1], seg_col, 0.96 * a0, 4.4)

    # Synchronized live probe dot moving along v(r) curve
    probe_x, probe_y = _plot_xy(r_scan, v_scan)
    glow(canvas, probe_x, probe_y, 20, c_scan, 0.72 * a0)
    dot(canvas, probe_x, probe_y, 6.2, "#ffffff", a0)

    # Legend pills inside top corners of plot (zero overlap with curve!)
    box(canvas, px3 + 14, py3 + 14, 214, 34, 10, "#101a38", 0.88 * a0)
    line(canvas, px3 + 26, py3 + 31, px3 + 52, py3 + 31, "#94a3b8", 0.85 * a0, 2.4)
    draw_text(canvas, "无黑洞恒星基线", px3 + 62, py3 + 38, 17, "#cbd5e1", False, a=a0)

    box(canvas, px3 + pw3 - 236, py3 + 14, 222, 34, 10, "#121b3d", 0.90 * a0)
    box(canvas, px3 + pw3 - 236, py3 + 14, 222, 34, 10, theme.highlight, 0.50 * a0, 1.2)
    draw_math(canvas, "实测尖峰：±155 km/s", px3 + pw3 - 125, py3 + 38, sz=18, c=theme.highlight, bold=True, align=0.5, a=a0)

    # Peak velocity annotation callout at bottom-left of plot (r ~ -1.1" peak is upper-left, r ~ +1.1" dip is lower-right -> bottom-left is clean!)
    box(canvas, px3 + 14, py3 + ph3 - 48, 226, 36, 10, "#0b1736", 0.88 * a0)
    draw_math(canvas, "核心 1″ 内速度陡增", px3 + 127, py3 + ph3 - 23, sz=18, c=theme.accent, bold=True, align=0.5, a=a0)

    # Bottom Quantitative Black Hole Mass Proof Banner
    by3 = y3 + 516
    box(canvas, x3 + 26, by3, w3 - 52, 110, 16, "#071430", 0.95 * a0)
    box(canvas, x3 + 26, by3, w3 - 52, 110, 16, theme.highlight if bi >= 1 else theme.accent, 0.72 * a0, 2.0)
    box(canvas, x3 + 42, by3 + 18, 6, 74, 3, theme.highlight, a0)
    draw_math(
        canvas,
        "M_•  ≈  r · v^2 / G   ⇒   M_•  ≈  10^8 M_☉",
        x3 + 64,
        by3 + 48,
        sz=27,
        c=theme.highlight,
        bold=True,
        maxw=w3 - 104,
        a=a0,
    )
    draw_math(
        canvas,
        "核心引力势远超可见恒星总质量，直接锁定一亿倍太阳质量黑洞",
        x3 + 64,
        by3 + 88,
        sz=20,
        c=theme.white,
        maxw=w3 - 104,
        a=0.95 * a0,
    )
