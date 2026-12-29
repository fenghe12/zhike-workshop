#!/usr/bin/env python3
"""Custom mechanism animation for Course 05 Oregon CIS 441 Slide 131:
Complete 4-Stage 3D Graphics Transform Pipeline:
  World Space -> Camera Transform M_C -> View Transform M_V
  -> Homogeneous Perspective Divide (/w) -> Device Viewport Mapping M_D -> Live Pixel Rasterization.

Computes exact CIS 441 row-vector 4x4 matrix multiplications on a moving 3D triangle
and illuminates exact device pixels via edge-function coverage + depth shading in real time.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import skia as sk

from skia_primitives import (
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


def _norm(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-8 else np.array([0.0, 0.0, 1.0], dtype=np.float64)


def _build_matrices(cam_pos: np.ndarray, focus: np.ndarray, up: np.ndarray, fov_deg: float, near: float, far: float, n_px: int, m_px: int):
    w = _norm(cam_pos - focus)
    u = _norm(np.cross(up, w))
    v = _norm(np.cross(w, u))
    t = -cam_pos

    M_C = np.array(
        [
            [u[0], v[0], w[0], 0.0],
            [u[1], v[1], w[1], 0.0],
            [u[2], v[2], w[2], 0.0],
            [float(np.dot(u, t)), float(np.dot(v, t)), float(np.dot(w, t)), 1.0],
        ],
        dtype=np.float64,
    )
    cot_h = 1.0 / math.tan(math.radians(fov_deg) * 0.5)
    M_V = np.array(
        [
            [cot_h, 0.0, 0.0, 0.0],
            [0.0, cot_h, 0.0, 0.0],
            [0.0, 0.0, (far + near) / (far - near), -1.0],
            [0.0, 0.0, (2.0 * far * near) / (far - near), 0.0],
        ],
        dtype=np.float64,
    )
    M_D = np.array(
        [
            [n_px * 0.5, 0.0, 0.0, 0.0],
            [0.0, m_px * 0.5, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [n_px * 0.5, m_px * 0.5, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    return M_C, M_V, M_D, u, v, w


def _edge_fn(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> float:
    return (px - ax) * (by - ay) - (py - ay) * (bx - ax)


def _iso_project(p: np.ndarray, cx: float, cy: float, scale: float) -> tuple[float, float]:
    """Clean isometric projection for small 3D stage boxes."""
    x, y, z = float(p[0]), float(p[1]), float(p[2])
    sx = cx + (x * 0.86 - z * 0.50) * scale
    sy = cy - (y * 0.90 + (x * 0.30 + z * 0.42)) * scale
    return sx, sy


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
        spec.get("headline", "3D 图形变换全管线：M_C · M_V · /w · M_D 实时演算"),
        spec.get("subhead", "WORLD → CAMERA → CLIP (4D) → PERSPECTIVE DIVIDE (/w) → DEVICE PIXELS"),
        t,
    )
    a0 = intro(t, 0.04, 0.42)
    u_prog = clamp(t / max(dur, 1.0))

    # Active stage advances smoothly 0 -> 1 -> 2 -> 3 across slide duration
    if u_prog < 0.25:
        stage_idx = 0
    elif u_prog < 0.50:
        stage_idx = 1
    elif u_prog < 0.75:
        stage_idx = 2
    else:
        stage_idx = 3

    # Moving 3D triangle in World Space (smooth depth + lateral + tilt motion so every stage visibly updates!)
    ang = mix(-0.55, 0.95, u_prog)
    z_shift = mix(-1.2, 2.4, u_prog)
    x_shift = 0.75 * math.sin(u_prog * math.pi * 1.5)
    y_shift = 0.45 * math.cos(u_prog * math.pi * 1.4)

    base_tri = np.array(
        [
            [0.0, 1.65, 0.0],    # V0 (tracked golden vertex!)
            [-1.55, -1.05, 0.45],
            [1.65, -0.90, -0.55],
        ],
        dtype=np.float64,
    )
    cs, sn = math.cos(ang), math.sin(ang)
    rot = np.array([[cs, 0.0, sn], [0.0, 1.0, 0.0], [-sn, 0.0, cs]], dtype=np.float64)
    tri_world = (base_tri @ rot.T) + np.array([x_shift, y_shift, z_shift])

    # Fixed CIS 441 style camera specification
    cam_pos = np.array([0.8, 0.5, 8.2], dtype=np.float64)
    cam_focus = np.array([0.0, 0.0, 0.0], dtype=np.float64)
    cam_up = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    fov_deg, near_d, far_d = 68.0, 3.0, 14.0
    grid_n, grid_m = 16, 16

    M_C, M_V, M_D, _, _, _ = _build_matrices(cam_pos, cam_focus, cam_up, fov_deg, near_d, far_d, grid_n, grid_m)

    # Exact step-by-step 4D row-vector transformations
    hom_world = np.hstack([tri_world, np.ones((3, 1))])
    tri_cam = hom_world @ M_C
    tri_clip = tri_cam @ M_V
    tri_img = np.column_stack([tri_clip[:, 0] / tri_clip[:, 3], tri_clip[:, 1] / tri_clip[:, 3], tri_clip[:, 2] / tri_clip[:, 3], np.ones(3)])
    tri_dev = tri_img @ M_D

    # Tracked vertex V0 across all 4 stages
    p0_w = hom_world[0]
    p0_c = tri_cam[0]
    p0_v = tri_clip[0]
    p0_i = tri_img[0]
    p0_d = tri_dev[0]

    # ------------------------------------------------------------------
    # TOP PIPELINE STAGE RAIL (4 glowing stage badges + animated pulses)
    # ------------------------------------------------------------------
    stages = [
        ("01", "相机变换  M_C", "World → Camera"),
        ("02", "视图变换  M_V", "Camera → 4D Clip"),
        ("03", "透视除法  / w", "Clip → Image [-1,1]³"),
        ("04", "设备映射  M_D", "Image → Pixels 16×16"),
    ]
    rail_y = 258
    card_w = 408
    card_gap = 32
    xs = [96 + i * (card_w + card_gap) for i in range(4)]

    for i in range(3):
        ax1 = xs[i] + card_w + 2
        ax2 = xs[i + 1] - 2
        ay = rail_y + 48
        hot = stage_idx > i
        arrow(canvas, ax1, ay, ax2, ay, 1.0, theme.highlight if hot else theme.accent, w=3.5, head=11, a=a0)
        if stage_idx >= i:
            traveling_pulse(canvas, ax1, ay, ax2, ay, t, theme.highlight if hot else theme.accent, speed=1.1, phase=i * 0.25, a=a0)

    for i, (num, st_title, st_sub) in enumerate(stages):
        is_act = (i == stage_idx)
        is_done = (i < stage_idx)
        sx = xs[i]
        panel(canvas, sx, rail_y, card_w, 96, theme, r=18, light=is_act, active=is_act, a=a0)
        box(canvas, sx + 16, rail_y + 22, 52, 52, 14, theme.amber if is_act else (theme.secondary if is_done else theme.primary), a0)
        draw_en(canvas, num, sx + 42, rail_y + 56, sz=21, c=theme.white, a=a0, align=0.5)
        draw_math(canvas, st_title, sx + 82, rail_y + 45, sz=25, c=theme.ink if is_act else theme.white, bold=True, maxw=card_w - 98, a=a0)
        draw_en(canvas, st_sub, sx + 82, rail_y + 76, sz=16, c=theme.ink_sub if is_act else theme.accent, a=0.92 * a0, maxw=card_w - 98)

    # ------------------------------------------------------------------
    # MIDDLE 4 LIVE SPACE VIEWPORTS (y=372..786, h=414)
    # ------------------------------------------------------------------
    vp_y, vp_h = 372, 412

    # --- BOX 1: Camera Space (after M_C) ---
    x0 = xs[0]
    panel(canvas, x0, vp_y, card_w, vp_h, theme, r=20, light=False, active=(stage_idx == 0), a=a0)
    draw_text(canvas, "① 相机空间 Camera Space", x0 + 20, vp_y + 38, 21, theme.highlight if stage_idx == 0 else theme.accent, True, a=a0)
    b1x, b1y, b1w, b1h = x0 + 16, vp_y + 52, card_w - 32, 282
    box(canvas, b1x, b1y, b1w, b1h, 14, "#031224", 0.94 * a0)

    # Draw camera origin cleanly in upper-left, transformed triangle cleanly shifted right-lower (zero label overlap!)
    c1x, c1y = b1x + b1w * 0.28, b1y + b1h * 0.44
    iso_s = 26.0
    cam_origin_2d = _iso_project(np.array([0.0, 0.0, 0.0]), c1x, c1y, iso_s)
    for ax_v, ax_lbl, ax_col, ox_l, oy_l in [
        (np.array([2.0, 0.0, 0.0]), "+X (u)", "#fb7185", 22, -6),
        (np.array([0.0, 2.2, 0.0]), "+Y (v)", "#5ff5dd", 0, -10),
        (np.array([0.0, 0.0, -3.2]), "-Z", "#ffda83", -16, 14),
    ]:
        ex, ey = _iso_project(ax_v, c1x, c1y, iso_s)
        arrow(canvas, cam_origin_2d[0], cam_origin_2d[1], ex, ey, 1.0, ax_col, w=2.5, head=9, a=0.88 * a0)
        draw_en(canvas, ax_lbl, ex + ox_l, ey + oy_l, sz=13, c=ax_col, a=0.95 * a0, align=0.5)

    # Shift camera-space triangle cleanly into the right half of Box 1 away from axis triad (zero overlap!)
    cam_disp = tri_cam[:, :3].copy()
    cam_disp[:, 0] += 5.10
    cam_disp[:, 1] -= 0.40
    cam_disp[:, 2] = (cam_disp[:, 2] + 7.5) * 0.40 - 1.6
    tri_c_2d = [_iso_project(cam_disp[k], c1x, c1y, iso_s) for k in range(3)]
    polygon(canvas, tri_c_2d, "#38bdf8", 0.38 * a0)
    for k in range(3):
        kn = (k + 1) % 3
        line(canvas, tri_c_2d[k][0], tri_c_2d[k][1], tri_c_2d[kn][0], tri_c_2d[kn][1], "#5ff5dd", 0.95 * a0, 2.6)
    glow(canvas, tri_c_2d[0][0], tri_c_2d[0][1], 16, theme.highlight, 0.55 * a0)
    dot(canvas, tri_c_2d[0][0], tri_c_2d[0][1], 5.5, theme.highlight, a0)
    draw_en(canvas, "P0", tri_c_2d[0][0] + 16, tri_c_2d[0][1] - 8, sz=15, c=theme.highlight, a=a0)
    draw_text(canvas, f"P_cam = ({p0_c[0]:+.2f}, {p0_c[1]:+.2f}, {p0_c[2]:+.2f}, 1)", x0 + card_w * 0.5, vp_y + vp_h - 32, 17, theme.ice, True, align=0.5, family="Menlo", maxw=card_w - 28, a=a0)

    # --- BOX 2: View Transform M_V (Frustum -> 4D Clip with w = -z_c) ---
    x1 = xs[1]
    panel(canvas, x1, vp_y, card_w, vp_h, theme, r=20, light=False, active=(stage_idx == 1), a=a0)
    draw_text(canvas, "② 视图变换 4D Clip Space", x1 + 20, vp_y + 38, 21, theme.highlight if stage_idx == 1 else theme.accent, True, a=a0)
    b2x, b2y, b2w, b2h = x1 + 16, vp_y + 52, card_w - 32, 282
    box(canvas, b2x, b2y, b2w, b2h, 14, "#031224", 0.94 * a0)

    # Side-profile view frustum (depth -z_c horizontally from eye -> near -> far)
    eye_x, eye_y = b2x + 34, b2y + b2h * 0.54
    z_scale = (b2w - 72) / far_d
    n_x = eye_x + near_d * z_scale
    f_x = eye_x + far_d * z_scale
    half_t = math.tan(math.radians(fov_deg) * 0.5)
    n_hy = min(b2h * 0.40, near_d * half_t * 14.0)
    f_hy = min(b2h * 0.42, far_d * half_t * 14.0)
    # Frustum trapezoid
    fr_quad = [(n_x, eye_y - n_hy), (f_x, eye_y - f_hy), (f_x, eye_y + f_hy), (n_x, eye_y + n_hy)]
    polygon(canvas, fr_quad, "#0ea5e9", 0.16 * a0)
    line(canvas, eye_x, eye_y, f_x, eye_y - f_hy, "#38bdf8", 0.55 * a0, 1.5)
    line(canvas, eye_x, eye_y, f_x, eye_y + f_hy, "#38bdf8", 0.55 * a0, 1.5)
    line(canvas, n_x, eye_y - n_hy, n_x, eye_y + n_hy, "#5ff5dd", 0.92 * a0, 2.4)
    line(canvas, f_x, eye_y - f_hy, f_x, eye_y + f_hy, "#7dd3fc", 0.85 * a0, 2.2)
    draw_en(canvas, f"n={near_d:.0f}", n_x, eye_y + n_hy + 18, sz=13, c="#5ff5dd", a=a0, align=0.5)
    draw_en(canvas, f"f={far_d:.0f}", f_x, eye_y + f_hy + 18, sz=13, c="#7dd3fc", a=a0, align=0.5)
    dot(canvas, eye_x, eye_y, 5.0, "#ffffff", a0)

    # Plot triangle depth/height in frustum side view
    f_pts = []
    for k in range(3):
        d_val = clamp(-tri_cam[k, 2], 1.0, far_d)
        px_f = eye_x + d_val * z_scale
        py_f = eye_y - tri_cam[k, 1] * 22.0
        f_pts.append((px_f, py_f))
    polygon(canvas, f_pts, "#38bdf8", 0.35 * a0)
    for k in range(3):
        kn = (k + 1) % 3
        line(canvas, f_pts[k][0], f_pts[k][1], f_pts[kn][0], f_pts[kn][1], "#5ff5dd", 0.9 * a0, 2.4)
    glow(canvas, f_pts[0][0], f_pts[0][1], 16, theme.highlight, 0.55 * a0)
    dot(canvas, f_pts[0][0], f_pts[0][1], 5.5, theme.highlight, a0)
    # Highlight live w = -z_c badge inside viewport (rendered with crisp math subscript!)
    box(canvas, b2x + 14, b2y + 12, 172, 34, 10, theme.dark_card, 0.92 * a0)
    box(canvas, b2x + 14, b2y + 12, 172, 34, 10, theme.amber, 0.85 * a0, 1.5)
    draw_math(canvas, f"w = -z_c = {p0_v[3]:.2f}", b2x + 100, b2y + 35, sz=18, c=theme.highlight, bold=True, align=0.5, a=a0)
    draw_text(canvas, f"P_clip = ({p0_v[0]:+.1f}, {p0_v[1]:+.1f}, {p0_v[2]:+.1f}, w={p0_v[3]:.2f})", x1 + card_w * 0.5, vp_y + vp_h - 32, 16, theme.highlight, True, align=0.5, family="Menlo", maxw=card_w - 28, a=a0)

    # --- BOX 3: Perspective Divide (/w) -> Image Space Cube [-1, +1]³ ---
    x2 = xs[2]
    panel(canvas, x2, vp_y, card_w, vp_h, theme, r=20, light=False, active=(stage_idx == 2), a=a0)
    draw_text(canvas, "③ 透视除法 /w → 图像空间", x2 + 20, vp_y + 38, 21, theme.highlight if stage_idx == 2 else theme.accent, True, a=a0)
    b3x, b3y, b3w, b3h = x2 + 16, vp_y + 52, card_w - 32, 282
    box(canvas, b3x, b3y, b3w, b3h, 14, "#031224", 0.94 * a0)

    # Top half: Homogeneous w=1 projection ray diagram (like Slide 100!)
    ray_ox, ray_oy = b3x + 64, b3y + 116
    w1_y = ray_oy - 28
    # Axes w (up) and y (right)
    arrow(canvas, ray_ox, ray_oy + 8, ray_ox, b3y + 16, 1.0, theme.ice, w=1.8, head=8, a=0.7 * a0)
    arrow(canvas, ray_ox - 16, ray_oy, b3x + b3w - 24, ray_oy, 1.0, theme.ice, w=1.8, head=8, a=0.7 * a0)
    draw_en(canvas, "w", ray_ox - 16, b3y + 26, sz=14, c=theme.ice, a=0.85 * a0)
    # Dashed w=1 line
    dp = paint("#5ff5dd", 0.78 * a0, 1.8)
    dp.setPathEffect(sk.DashPathEffect.Make([6.0, 5.0], 0.0))
    canvas.drawLine(ray_ox - 12, w1_y, b3x + b3w - 24, w1_y, dp)
    draw_en(canvas, "w = 1", b3x + b3w - 30, w1_y - 6, sz=13, c="#5ff5dd", a=0.9 * a0, align=1.0)

    # Point P_clip(y, w) -> ray to origin -> intersection Q(y/w, 1)
    w_vis = clamp(p0_v[3] / 12.0, 0.25, 0.92)
    pt_px = ray_ox + 50 + clamp(p0_i[1], -0.8, 0.8) * 140 * (p0_v[3] / 7.5)
    pt_px = clamp(pt_px, ray_ox + 28, b3x + b3w - 40)
    pt_py = ray_oy - 28 * (1.2 + w_vis * 2.1)
    # Intersect line (ray_ox, ray_oy) -> (pt_px, pt_py) with y = w1_y
    frac_w1 = (ray_oy - w1_y) / max(ray_oy - pt_py, 1.0)
    qx = ray_ox + (pt_px - ray_ox) * frac_w1
    qy = w1_y
    line(canvas, ray_ox, ray_oy, pt_px, pt_py, "#fbbf24", 0.85 * a0, 2.0)
    dot(canvas, pt_px, pt_py, 5.0, "#fb7185", a0)
    draw_en(canvas, "P(x,y,z,w)", pt_px + 8, pt_py + 4, sz=13, c="#fb7185", a=a0)
    glow(canvas, qx, qy, 12, "#5ff5dd", 0.55 * a0)
    dot(canvas, qx, qy, 5.2, "#5ff5dd", a0)
    draw_en(canvas, "Q=P/w", qx + 10, qy + 16, sz=13, c="#5ff5dd", a=a0)

    # Bottom half: Canonical Image Space square [-1, +1]² with foreshortened triangle
    sq_s = 128
    sq_x = b3x + b3w * 0.5 - sq_s * 0.5
    sq_y = b3y + 138
    box(canvas, sq_x, sq_y, sq_s, sq_s, 6, "#08294a", 0.85 * a0)
    box(canvas, sq_x, sq_y, sq_s, sq_s, 6, "#5ff5dd", 0.72 * a0, 1.8)
    line(canvas, sq_x, sq_y + sq_s * 0.5, sq_x + sq_s, sq_y + sq_s * 0.5, theme.ice, 0.22 * a0, 1.0)
    line(canvas, sq_x + sq_s * 0.5, sq_y, sq_x + sq_s * 0.5, sq_y + sq_s, theme.ice, 0.22 * a0, 1.0)
    draw_en(canvas, "-1", sq_x - 20, sq_y + sq_s + 2, sz=13, c=theme.ice, a=0.8 * a0)
    draw_en(canvas, "+1", sq_x + sq_s + 6, sq_y + 12, sz=13, c=theme.ice, a=0.8 * a0)

    img_pts_2d = [
        (
            sq_x + (clamp(tri_img[k, 0], -1.0, 1.0) * 0.5 + 0.5) * sq_s,
            sq_y + (0.5 - clamp(tri_img[k, 1], -1.0, 1.0) * 0.5) * sq_s,
        )
        for k in range(3)
    ]
    polygon(canvas, img_pts_2d, "#38bdf8", 0.45 * a0)
    for k in range(3):
        kn = (k + 1) % 3
        line(canvas, img_pts_2d[k][0], img_pts_2d[k][1], img_pts_2d[kn][0], img_pts_2d[kn][1], "#ffffff", 0.92 * a0, 2.2)
    dot(canvas, img_pts_2d[0][0], img_pts_2d[0][1], 4.8, theme.highlight, a0)
    draw_text(canvas, f"P_img = ({p0_i[0]:+.2f}, {p0_i[1]:+.2f}, {p0_i[2]:+.2f})", x2 + card_w * 0.5, vp_y + vp_h - 32, 17, theme.accent, True, align=0.5, family="Menlo", maxw=card_w - 28, a=a0)

    # --- BOX 4: Device Space Viewport Mapping M_D + Live Pixel Rasterization ---
    x3 = xs[3]
    panel(canvas, x3, vp_y, card_w, vp_h, theme, r=20, light=False, active=(stage_idx == 3), a=a0)
    draw_text(canvas, "④ 设备空间像素光栅化", x3 + 20, vp_y + 38, 21, theme.highlight if stage_idx == 3 else theme.accent, True, a=a0)
    b4x, b4y, b4w, b4h = x3 + 16, vp_y + 52, card_w - 32, 282
    box(canvas, b4x, b4y, b4w, b4h, 14, "#031224", 0.94 * a0)

    # 16x16 live pixel grid (lower-left (0,0) matching CIS 441 Device Space!)
    cell = 15.0
    gw = grid_n * cell
    gh = grid_m * cell
    gx0 = b4x + (b4w - gw) * 0.5
    gy0 = b4y + (b4h - gh) * 0.5 - 4

    # Rasterize triangle via exact edge-function coverage
    ax, ay = float(tri_dev[0, 0]), float(tri_dev[0, 1])
    bx, by = float(tri_dev[1, 0]), float(tri_dev[1, 1])
    cx_t, cy_t = float(tri_dev[2, 0]), float(tri_dev[2, 1])
    area = _edge_fn(ax, ay, bx, by, cx_t, cy_t)
    lit_pixels = 0
    for py_i in range(grid_m):
        for px_i in range(grid_n):
            sx_c = px_i + 0.5
            sy_c = py_i + 0.5
            w0 = _edge_fn(bx, by, cx_t, cy_t, sx_c, sy_c)
            w1 = _edge_fn(cx_t, cy_t, ax, ay, sx_c, sy_c)
            w2 = _edge_fn(ax, ay, bx, by, sx_c, sy_c)
            inside = (w0 >= 0 and w1 >= 0 and w2 >= 0) if area >= 0 else (w0 <= 0 and w1 <= 0 and w2 <= 0)
            rx_cell = gx0 + px_i * cell
            ry_cell = gy0 + (grid_m - 1 - py_i) * cell  # y=0 at bottom-left!
            if inside and abs(area) > 1e-4:
                lit_pixels += 1
                b0 = w0 / area
                b1 = w1 / area
                b2 = w2 / area
                z_interp = clamp((b0 * tri_dev[0, 2] + b1 * tri_dev[1, 2] + b2 * tri_dev[2, 2] + 1.0) * 0.5)
                col_cell = "#5ff5dd" if z_interp > 0.55 else ("#38bdf8" if z_interp > 0.30 else "#0284c7")
                box(canvas, rx_cell + 1, ry_cell + 1, cell - 2, cell - 2, 2, col_cell, 0.88 * a0)
            else:
                box(canvas, rx_cell + 1, ry_cell + 1, cell - 2, cell - 2, 1, "#0a2542", 0.55 * a0)

    # Draw crisp triangle outline over pixel grid
    dev_pts_2d = [
        (gx0 + clamp(tri_dev[k, 0], 0.0, grid_n) * cell, gy0 + (grid_m - clamp(tri_dev[k, 1], 0.0, grid_m)) * cell)
        for k in range(3)
    ]
    for k in range(3):
        kn = (k + 1) % 3
        line(canvas, dev_pts_2d[k][0], dev_pts_2d[k][1], dev_pts_2d[kn][0], dev_pts_2d[kn][1], "#ffda83", 0.92 * a0, 2.2)
    glow(canvas, dev_pts_2d[0][0], dev_pts_2d[0][1], 14, theme.highlight, 0.55 * a0)
    dot(canvas, dev_pts_2d[0][0], dev_pts_2d[0][1], 4.8, "#ffffff", a0)
    draw_en(canvas, "(0,0)", gx0 - 2, gy0 + gh + 16, sz=13, c=theme.ice, a=0.85 * a0)
    draw_en(canvas, f"lit: {lit_pixels} px", gx0 + gw, gy0 + gh + 16, sz=13, c=theme.highlight, a=0.92 * a0, align=1.0)
    draw_text(canvas, f"P_dev = ({p0_d[0]:.1f}, {p0_d[1]:.1f}) px", x3 + card_w * 0.5, vp_y + vp_h - 32, 17, theme.highlight, True, align=0.5, family="Menlo", maxw=card_w - 28, a=a0)

    # ------------------------------------------------------------------
    # BOTTOM LIVE COMPOSITE EQUATION & VERTEX TELEMETRY BAR (y=802..906)
    # ------------------------------------------------------------------
    by, bh = 802, 104
    panel(canvas, 96, by, 1728, bh, theme, r=20, light=False, active=True, a=a0)
    box(canvas, 118, by + 20, 6, bh - 40, 3, theme.highlight, a0)
    draw_math(
        canvas,
        "组合总矩阵：M = M_C · M_V · M_D   （先对每帧相机合成单一 4×4 矩阵 M，再对每顶点左乘并执行 /w 透视除法）",
        142,
        by + 42,
        sz=24,
        c=theme.white,
        bold=True,
        maxw=1650,
        a=a0,
    )
    chain = (
        f"顶点 P0 实时演化：({p0_w[0]:+.1f},{p0_w[1]:+.1f},{p0_w[2]:+.1f},1)"
        f" ─M_C→ ({p0_c[0]:+.1f},{p0_c[1]:+.1f},{p0_c[2]:+.1f},1)"
        f" ─M_V→ ({p0_v[0]:+.1f},{p0_v[1]:+.1f},{p0_v[2]:+.1f}, w={p0_v[3]:.2f})"
        f" ─/w→ ({p0_i[0]:+.2f},{p0_i[1]:+.2f},{p0_i[2]:+.2f})"
        f" ─M_D→ ({p0_d[0]:.1f},{p0_d[1]:.1f}) px"
    )
    draw_text(canvas, chain, 142, by + 82, 20, theme.accent, True, family="Menlo", maxw=1650, a=a0)
