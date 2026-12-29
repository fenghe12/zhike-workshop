#!/usr/bin/env python3
"""Custom mechanism animation for Course 06 Astronomy Slide 3:
CMB Acoustic Power Spectrum D_l vs Multipole moment l (theta ≈ 200/l degrees) + live standing-wave simulator.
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
    intro,
    line,
    load_skia_image,
    mix,
    paint,
    panel,
)
from themes import Theme


def _ell_to_chart_xnorm(ell: float) -> float:
    """Calibrated piecewise mapping from multipole ell to x-fraction inside the cropped Planck white chart:
    - log axis from l=2 (u=0.145) to l=50 (u=0.318)
    - linear axis from l=50 (u=0.318) to l=2500 (u=0.910), hitting l=200 peak dead-on at u=0.373.
    """
    e = max(2.0, min(2500.0, ell))
    if e <= 50.0:
        f = (math.log10(e) - math.log10(2.0)) / (math.log10(50.0) - math.log10(2.0))
        return mix(0.145, 0.318, f)
    if e <= 200.0:
        return mix(0.318, 0.373, (e - 50.0) / 150.0)
    return mix(0.373, 0.910, (e - 200.0) / 2300.0)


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
        spec.get("headline", "CMB 声学功率谱：主峰位于 ℓ ≈ 200（约 1° 角尺度）"),
        spec.get("subhead", "ACOUSTIC PEAKS & ANGULAR SCALE RELATION  θ ≈ 200 / ℓ DEGREES"),
        t,
    )
    a0 = intro(t, 0.05, 0.45)

    # Smooth timeline sweep through key physical landmarks (stays centered on real peaks!)
    # 0.00..0.38: sweep l=10 -> l=200 (1st primary peak ~5700 uK^2)
    # 0.38..0.52: dwell gently right on l=200 peak
    # 0.52..0.76: sweep l=200 -> l=540 -> l=810 (2nd & 3rd harmonic peaks)
    # 0.76..1.00: sweep l=810 -> l=1600 (Silk damping tail)
    u_t = clamp(t / max(dur, 1.0))
    if u_t < 0.36:
        cur_ell = mix(12.0, 200.0, u_t / 0.36)
        peak_label = "第一声学主峰  ℓ ≈ 200 (θ ≈ 1°)"
    elif u_t < 0.50:
        cur_ell = 200.0
        peak_label = "第一声学主峰  ℓ ≈ 200 (θ ≈ 1°)"
    elif u_t < 0.74:
        cur_ell = mix(200.0, 810.0, (u_t - 0.50) / 0.24)
        peak_label = "高阶谐波峰  ℓ ≈ 540–810"
    else:
        cur_ell = mix(810.0, 1650.0, (u_t - 0.74) / 0.26)
        peak_label = "小尺度阻尼尾  ℓ > 1000"
    ell_int = int(round(cur_ell))

    # Left stage: Dedicated top status header + cleanly cropped Planck white chart (ZERO black border margins!)
    lx, ly, lw, lh = 96, 260, 1020, 646
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, a=a0)

    # Top header bar inside left panel (keeps readout pill 100% clear of "Angular scale" in the chart!)
    draw_text(canvas, "Planck 实测角功率谱扫描", lx + 28, ly + 46, 25, theme.white, True, a=a0)
    box(canvas, lx + lw - 372, ly + 18, 344, 38, 19, "#081430", 0.94 * a0)
    box(canvas, lx + lw - 372, ly + 18, 344, 38, 19, theme.highlight, 0.60 * a0, 1.4)
    draw_math(canvas, peak_label, lx + lw - 200, ly + 44, sz=20, c=theme.highlight, bold=True, align=0.5, a=a0)

    # Cropped Planck chart viewport (crop source to white chart bbox [0.025..0.974, 0.088..0.889])
    cx0, cy0, cw0, ch0 = lx + 20, ly + 68, lw - 40, lh - 88
    img = load_skia_image(assets.get("slide_png", ""))
    if img is not None:
        iw, ih = float(img.width()), float(img.height())
        src = sk.Rect.MakeXYWH(iw * 0.025, ih * 0.088, iw * 0.949, ih * 0.801)
        src_ar = src.width() / max(src.height(), 1.0)
        # Fit src cleanly inside (cx0, cy0, cw0, ch0) on white plate
        scale = min(cw0 / src.width(), ch0 / src.height())
        dw, dh = src.width() * scale, src.height() * scale
        dx = cx0 + (cw0 - dw) * 0.5
        dy = cy0 + (ch0 - dh) * 0.5
        canvas.save()
        canvas.clipRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(cx0, cy0, cw0, ch0), 16, 16), doAntiAlias=True)
        box(canvas, cx0, cy0, cw0, ch0, 0, "#ffffff", a0)
        pt = sk.Paint(AntiAlias=True)
        pt.setAlphaf(clamp(a0))
        canvas.drawImageRect(
            img,
            src,
            sk.Rect.MakeXYWH(dx, dy, dw, dh),
            sk.SamplingOptions(sk.FilterMode.kLinear, sk.MipmapMode.kLinear),
            pt,
        )
        # Calibrated vertical laser scan beam inside the plot frame (between top & bottom axes!)
        x_norm = _ell_to_chart_xnorm(cur_ell)
        sx = dx + dw * x_norm
        y_top = dy + dh * 0.195
        y_bot = dy + dh * 0.870
        line(canvas, sx, y_top, sx, y_bot, theme.amber, 0.92 * a0, 3.2)
        glow(canvas, sx, y_top + 16, 22, theme.amber, 0.55 * a0)
        dot(canvas, sx, y_top + 4, 6.0, theme.amber, a0)
        canvas.restore()

    # Right stage: Live Photon-Baryon Fluid Acoustic Standing Wave + Formula Box
    rx, ry, rw, rh = 1148, 260, 676, 646
    panel(canvas, rx, ry, rw, rh, theme, r=24, light=False, active=True, a=a0)
    draw_text(canvas, "早期宇宙声学驻波模拟", rx + 28, ry + 50, 28, theme.white, True, a=a0)
    draw_en(canvas, "PHOTON-BARYON OSCILLATION", rx + rw - 28, ry + 48, sz=15, c=theme.accent, align=1.0, a=0.85 * a0)

    # Wave simulation viewport
    wx, wy, ww, wh = rx + 28, ry + 78, rw - 56, 250
    box(canvas, wx, wy, ww, wh, 16, "#04091e", 0.94 * a0)
    line(canvas, wx + 18, wy + wh * 0.5, wx + ww - 18, wy + wh * 0.5, theme.ice, 0.25 * a0, 1.4)

    k_mode = 1 if cur_ell < 340 else (2 if cur_ell < 680 else 3)
    amp_env = 1.0 if cur_ell < 900 else 0.48
    osc = math.cos(t * 3.4)
    pth = sk.Path()
    for i in range(100):
        u = i / 99.0
        px_i = wx + 22 + u * (ww - 44)
        py_i = wy + wh * 0.5 - math.sin(k_mode * math.pi * u) * osc * (wh * 0.36 * amp_env)
        if i == 0:
            pth.moveTo(px_i, py_i)
        else:
            pth.lineTo(px_i, py_i)
    canvas.drawPath(pth, paint(theme.accent, 0.95 * a0, 4.5))
    for m_i in range(k_mode):
        ux = (m_i + 0.5) / k_mode
        ax = wx + 22 + ux * (ww - 44)
        ay = wy + wh * 0.5 - math.sin(k_mode * math.pi * ux) * osc * (wh * 0.36 * amp_env)
        glow(canvas, ax, ay, 24, theme.highlight, 0.55 * a0)
        dot(canvas, ax, ay, 7.0, theme.highlight, a0)

    mode_cap = {
        1: "第一声学峰（ℓ ≈ 200）：最大压缩基频驻波",
        2: "第二声学峰（ℓ ≈ 540）：一次完整压缩 + 稀疏",
        3: "第三声学峰及阻尼尾：小尺度光子扩散衰减",
    }[k_mode]
    draw_math(canvas, mode_cap, wx + ww * 0.5, wy + wh - 18, sz=21, c=theme.highlight, bold=True, align=0.5, a=a0)

    # Quantitative formula & readout card
    fy = ry + 354
    panel(canvas, rx + 28, fy, rw - 56, 134, theme, r=18, light=True, active=True, a=a0)
    draw_math(canvas, "角尺度换算：  θ  ≈  200 / ℓ  (度)", rx + rw * 0.5, fy + 56, sz=32, c=theme.ink, bold=True, align=0.5, a=a0)
    cur_deg = 200.0 / max(cur_ell, 2.0)
    draw_math(canvas, f"当前扫描：ℓ ≈ {ell_int}   →   θ ≈ {cur_deg:.2f}°", rx + rw * 0.5, fy + 106, sz=25, c=theme.primary, bold=True, align=0.5, a=a0)

    notes = [
        "• ℓ ≈ 200 对应 1° 角尺度主峰，涨落功率达 ~5700 μK^2",
        "• ℓ = 50 对应约 4° 大尺度（位于主峰左侧上升沿）",
    ]
    for j, nt in enumerate(notes):
        draw_wrapped_math(canvas, nt, rx + 32, ry + 528 + j * 48, rw - 64, sz=22, c=theme.ice, a=a0, max_lines=2)
