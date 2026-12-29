#!/usr/bin/env python3
"""Isolated sync_film override for Course 06 Astronomy Slide 2 (Spherical Harmonics):
Fixes:
1. Replaces thick yellow corner brackets (which overlapped tiny 'l=..., m=...' labels) with smooth
   non-occluding lamp-spotlight dimming of inactive tiles + thin organic hairline oval rim strictly on the oval!
2. Fixes Row 2 Col 2 mode mismatch: (8, 6, 2, 2) -> (8, 8, 2, 2) so left sectoral tile matches right Y_{8,8} preview!
3. Syncs row transitions cleanly to Beat 1 ('从上到下，多极矩 l 增大') so Row 2 (l=4) triggers right on cue!
"""
from __future__ import annotations

import functools
import math
from typing import Any

import cv2
import numpy as np
import skia as sk

from skia_primitives import (
    box,
    clamp,
    draw_image_fit,
    draw_math,
    draw_slide_heading,
    draw_text,
    draw_wrapped_math,
    glow,
    intro,
    load_skia_image,
    paint,
    panel,
)
from themes import Theme

from dev.sync_film.skia_visual_cues import draw_skia_outer_spotlight


@functools.lru_cache(8)
def _detect_oval_grid(img_path: str) -> list[tuple[float, float, float, float]]:
    im = cv2.imread(img_path, cv2.IMREAD_UNCHANGED)
    if im is None:
        return []
    h, w = im.shape[:2]
    if im.ndim == 3 and im.shape[2] == 4:
        rgb = im[..., :3]
        alpha = im[..., 3]
        mask = ((alpha > 30) & (rgb.max(axis=2) > 42)).astype(np.uint8)
    else:
        mask = (im.max(axis=2) > 42).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    boxes = [
        (s[0] / w, s[1] / h, s[2] / w, s[3] / h)
        for s in stats[1:]
        if s[4] > (w * h * 0.015) and s[2] > s[3] * 1.15
    ]
    if len(boxes) >= 9:
        boxes = sorted(boxes, key=lambda b: b[2] * b[3], reverse=True)[:9]
        boxes.sort(key=lambda b: b[1])
        grid = []
        for r in range(3):
            row = sorted(boxes[r * 3 : (r + 1) * 3], key=lambda b: b[0])
            grid.extend(row)
        return grid
    return []


@functools.lru_cache(1)
def _mollweide_grid(w: int = 360, h: int = 180):
    xs = np.linspace(-1.0, 1.0, w, dtype=np.float32)
    ys = np.linspace(-1.0, 1.0, h, dtype=np.float32)
    xx, yy = np.meshgrid(xs, ys)
    inside = (xx * xx + yy * yy) <= 1.0
    yy_c = np.clip(yy, -0.9999, 0.9999)
    beta = np.arcsin(yy_c)
    sin_lat = np.clip((2.0 * beta + np.sin(2.0 * beta)) / math.pi, -0.9999, 0.9999)
    lat = np.arcsin(sin_lat)
    theta = (math.pi * 0.5) - lat
    cos_beta = np.maximum(np.cos(beta), 1e-4)
    phi = np.clip(xx / cos_beta, -1.0, 1.0) * math.pi
    return theta, phi, inside


def _assoc_legendre(ell: int, m: int, x: np.ndarray) -> np.ndarray:
    pmm = np.ones_like(x)
    if m > 0:
        somx2 = np.sqrt(np.maximum(0.0, (1.0 - x) * (1.0 + x)))
        fact = 1.0
        for _ in range(m):
            pmm = -pmm * fact * somx2
            fact += 2.0
    if ell == m:
        return pmm
    pmmp1 = x * (2.0 * m + 1.0) * pmm
    if ell == m + 1:
        return pmmp1
    pll = pmmp1
    for ll in range(m + 2, ell + 1):
        pll = ((2.0 * ll - 1.0) * x * pmmp1 - (ll + m - 1.0) * pmm) / (ll - m)
        pmm, pmmp1 = pmmp1, pll
    return pll


def _render_smooth_harmonic_image(ell: int, m: int, phase: float) -> sk.Image:
    theta, phi, inside = _mollweide_grid(360, 180)
    plm = _assoc_legendre(ell, m, np.cos(theta))
    field = plm * np.cos(m * (phi + phase))
    peak = float(np.max(np.abs(field[inside]))) if np.any(inside) else 1.0
    norm = np.clip(field / max(peak, 1e-6), -1.0, 1.0)

    rgba = np.zeros((180, 360, 4), dtype=np.uint8)
    pos_g = np.power(np.clip(norm, 0.0, 1.0), 0.82)
    neg_g = np.power(np.clip(-norm, 0.0, 1.0), 0.82)

    r = (248.0 * (1.0 - neg_g) + 28.0 * neg_g) * (1.0 - pos_g) + 236.0 * pos_g
    g = 248.0 * (1.0 - pos_g) * (1.0 - neg_g) + 52.0 * pos_g + 84.0 * neg_g
    b = (252.0 * (1.0 - pos_g) + 46.0 * pos_g) * (1.0 - neg_g) + 235.0 * neg_g

    rgba[..., 0] = np.clip(r, 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip(g, 0, 255).astype(np.uint8)
    rgba[..., 2] = np.clip(b, 0, 255).astype(np.uint8)
    rgba[..., 3] = np.where(inside, 255, 0).astype(np.uint8)
    rgba = np.ascontiguousarray(rgba)
    return sk.Image.fromarray(rgba, colorType=sk.ColorType.kRGBA_8888_ColorType, alphaType=sk.AlphaType.kUnpremul_AlphaType)


def _draw_harmonic_mollweide(
    canvas: sk.Canvas,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    ell: int,
    m: int,
    phase: float,
    a: float,
) -> None:
    img = _render_smooth_harmonic_image(ell, m, phase)
    dst = sk.Rect.MakeXYWH(cx - rx, cy - ry, rx * 2.0, ry * 2.0)
    canvas.save()
    oval_path = sk.Path()
    oval_path.addOval(dst)
    canvas.clipPath(oval_path, doAntiAlias=True)
    pt = sk.Paint(AntiAlias=True)
    pt.setAlphaf(clamp(a))
    canvas.drawImageRect(
        img,
        sk.Rect.MakeXYWH(0, 0, img.width(), img.height()),
        dst,
        sk.SamplingOptions(sk.FilterMode.kLinear, sk.MipmapMode.kLinear),
        pt,
    )
    grat_p = paint("#0a162e", 0.22 * a, 1.1)
    for frac in (-0.5, 0.0, 0.5):
        gy = cy + frac * ry
        canvas.drawLine(cx - rx, gy, cx + rx, gy, grat_p)
    for m_frac in (0.33, 0.67):
        canvas.drawOval(sk.Rect.MakeXYWH(cx - rx * m_frac, cy - ry, rx * 2 * m_frac, ry * 2), grat_p)
    canvas.restore()
    canvas.drawOval(dst, paint("#cde4ff", 0.72 * a, 2.2))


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
        spec.get("headline", "球谐函数多极矩分解：从粗尺度到细斑块"),
        spec.get("subhead", "SPHERICAL HARMONICS Y_lm(θ, φ) ON FULL-SKY MOLLWEIDE PROJECTION"),
        t,
    )
    a0 = intro(t, 0.06, 0.45)

    # Exact 6 progressive modes matching the 3x3 grid rows (l=2, 4, 8) and columns (m=0, l/2, l)
    # Fixed Row 2 Col 2: (8, 8, 2, 2) strictly matches sectoral vertical stripes!
    modes = [
        (2, 0, 0, 0),
        (2, 1, 0, 1),
        (2, 2, 0, 2),
        (4, 2, 1, 1),
        (8, 0, 2, 0),
        (8, 8, 2, 2),
    ]
    # Sync Row 2 (l=4) cleanly with Beat 1 ("从上到下，多极矩 l 增大") so ZERO 1s lag!
    b1_start = beat_times[1][0] if len(beat_times) > 1 else dur * 0.45
    if t < b1_start:
        u0 = clamp(t / max(0.5, b1_start))
        m_idx = min(2, int(u0 * 3.0))
    else:
        u1 = clamp((t - b1_start) / max(0.5, dur - b1_start - 0.5))
        m_idx = 3 + min(2, int(u1 * 3.0))
    ell, m_val, row_idx, col_idx = modes[m_idx]

    # Left panel: Original 3x3 Mollweide harmonic grid + clean lamp-spotlight & hairline oval rim (ZERO thick yellow brackets!)
    lx, ly, lw, lh = 96, 260, 960, 646
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, a=a0)
    img_path = assets.get("img_1") or assets.get("slide_png", "")
    img = load_skia_image(img_path)
    if img is not None:
        irx, iry, irw, irh = draw_image_fit(canvas, img, lx + 20, ly + 22, lw - 40, lh - 108, r=14, zoom=1.0, a=a0, bg_fill="#000000")
        grid = _detect_oval_grid(img_path)
        if len(grid) == 9:
            ox, oy, ow, oh = grid[row_idx * 3 + col_idx]
            bx = irx + irw * ox
            by = iry + irh * oy
            bw = irw * ow
            bh = irh * oh
            # Gentle Stage-3 release in last 0.55s
            rel_a = clamp((dur - t) / 0.55) if dur > 1.0 else 1.0
            if rel_a > 0.02:
                # Include mode label safely above oval in bright window while dimming inactive tiles by 30%
                bright_r = (bx - 4, max(iry, by - 22), bw + 8, bh + 26)
                draw_skia_outer_spotlight(
                    canvas,
                    (irx, iry, irw, irh),
                    [bright_r],
                    dim_alpha=0.30 * a0 * rel_a,
                    pad_px=2.0,
                    corner_r=14.0,
                    blur_sigma=4.0,
                    stage_corner_r=14.0,
                )
                # Crisp 2.4px luminous oval outline strictly hugging the active Mollweide ellipse (ZERO overlap with labels above!)
                oval_r = sk.Rect.MakeXYWH(bx - 3, by - 3, bw + 6, bh + 6)
                canvas.drawOval(oval_r, paint(theme.accent, 0.30 * a0 * rel_a, 6.0))
                canvas.drawOval(oval_r, paint(theme.highlight, 0.92 * a0 * rel_a, 2.4))

    draw_math(canvas, "莫尔韦德全天投影（椭圆形为球面展开投影外框）", lx + lw * 0.5, ly + lh - 36, sz=23, c=theme.ice, align=0.5, a=a0)

    # Right panel: High-res real-time spherical harmonic wave visualizer + synchronized parameter meters
    rx, ry, rw, rh = 1094, 260, 730, 646
    panel(canvas, rx, ry, rw, rh, theme, r=24, light=False, active=True, a=a0)
    draw_text(canvas, "实时多极矩模式演化", rx + 30, ry + 50, 28, theme.white, True, a=a0)
    draw_math(canvas, f"Y_{{{ell},{m_val}}}(θ, φ)", rx + rw - 32, ry + 50, sz=24, c=theme.accent, bold=True, align=1.0, a=a0)

    cx, cy = rx + rw * 0.5, ry + 244
    glow(canvas, cx, cy, 240, theme.accent, 0.16 * a0)
    _draw_harmonic_mollweide(canvas, cx, cy, 294, 148, ell, m_val, phase=t * 0.55, a=a0)

    box(canvas, rx + 34, ry + 422, 318, 62, 16, theme.dark_glass, a0)
    box(canvas, rx + 34, ry + 422, 318, 62, 16, theme.accent, 0.55 * a0, 1.6)
    draw_math(canvas, f"多极矩  ℓ = {ell}   (θ ≈ {int(200/ell)}°)", rx + 193, ry + 462, sz=24, c=theme.accent, bold=True, align=0.5, a=a0)

    box(canvas, rx + 378, ry + 422, 318, 62, 16, theme.dark_glass, a0)
    box(canvas, rx + 378, ry + 422, 318, 62, 16, theme.highlight, 0.55 * a0, 1.6)
    draw_math(canvas, f"方位模态  m = {m_val}", rx + 537, ry + 462, sz=24, c=theme.highlight, bold=True, align=0.5, a=a0)

    explain = [
        "• 纵向从上到下：多极矩 ℓ 增大，冷热斑块角尺度变小",
        "• 横向从左到右：m 从 0 增至 ℓ，条纹从纬向转为经向分瓣",
    ]
    for j, ex in enumerate(explain):
        draw_wrapped_math(canvas, ex, rx + 36, ry + 530 + j * 48, rw - 72, sz=23, c=theme.ice, a=a0, max_lines=2)
