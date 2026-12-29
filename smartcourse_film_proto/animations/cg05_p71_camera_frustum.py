#!/usr/bin/env python3
"""Custom mechanism animation for Course 05 Oregon CIS 441 Slide 71:
Camera Specification, Orthonormal Basis (u, v, w), & 3D Perspective View Frustum.

Uses real 3D vector cross products, Camera Transform M_C, and View Transform M_V
in Python to smoothly orbit a virtual camera + frustum around a 3D wireframe mesh
in World Space while simultaneously rendering the live projected Camera View.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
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
)
from themes import Theme


def _norm(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-8 else np.array([0.0, 0.0, 1.0], dtype=np.float64)


def _camera_frame(pos: np.ndarray, focus: np.ndarray, up: np.ndarray):
    """CIS 441 exact orthonormal camera frame construction:
    w = normalize(O - focus), u = normalize(Up x w), v = normalize(w x u).
    """
    w = _norm(pos - focus)
    u = _norm(np.cross(up, w))
    v = _norm(np.cross(w, u))
    return u, v, w


def _camera_transform_matrix(pos: np.ndarray, u: np.ndarray, v: np.ndarray, w: np.ndarray) -> np.ndarray:
    """CIS 441 row-vector Camera Transform M_C (4x4)."""
    t = -pos
    return np.array(
        [
            [u[0], v[0], w[0], 0.0],
            [u[1], v[1], w[1], 0.0],
            [u[2], v[2], w[2], 0.0],
            [float(np.dot(u, t)), float(np.dot(v, t)), float(np.dot(w, t)), 1.0],
        ],
        dtype=np.float64,
    )


def _view_transform_matrix(fov_deg: float, near: float, far: float) -> np.ndarray:
    """CIS 441 row-vector View Transform M_V (4x4) for symmetric frustum (alpha, n, f)."""
    cot_half = 1.0 / math.tan(math.radians(fov_deg) * 0.5)
    a = (far + near) / (far - near)
    b = (2.0 * far * near) / (far - near)
    return np.array(
        [
            [cot_half, 0.0, 0.0, 0.0],
            [0.0, cot_half, 0.0, 0.0],
            [0.0, 0.0, a, -1.0],
            [0.0, 0.0, b, 0.0],
        ],
        dtype=np.float64,
    )


def _project_points(
    pts_world: np.ndarray,
    M_c: np.ndarray,
    M_v: np.ndarray,
    vx: float,
    vy: float,
    vw: float,
    vh: float,
    aspect_fix: bool = True,
):
    """Project Nx3 world points into viewport pixel coordinates + clip-space z."""
    n = pts_world.shape[0]
    hom = np.ones((n, 4), dtype=np.float64)
    hom[:, :3] = pts_world
    cam = hom @ M_c
    clip = cam @ M_v
    w = clip[:, 3]
    valid = (w > 0.15) & (cam[:, 2] < -0.15)
    w_safe = np.where(np.abs(w) > 1e-5, w, 1e-5)
    ndc_x = clip[:, 0] / w_safe
    ndc_y = clip[:, 1] / w_safe
    ndc_z = clip[:, 2] / w_safe

    scale = min(vw, vh) * 0.48 if aspect_fix else vw * 0.48
    sx = vx + vw * 0.5 + ndc_x * scale
    sy = vy + vh * 0.5 - ndc_y * scale
    return sx, sy, ndc_z, cam[:, 2], valid


def _build_scene_mesh(spin: float):
    """Build a distinctive 3D faceted crystal/prism + reference cube mesh near origin."""
    # Octahedral crystal + pedestal base (8 vertices, clean faceted triangles)
    h_top = 1.15
    h_mid = 0.05
    h_bot = -0.95
    r = 0.88
    raw = np.array(
        [
            [0.0, h_top, 0.0],       # 0: top apex
            [r, h_mid, 0.0],         # 1: +X
            [0.0, h_mid, r],         # 2: +Z
            [-r, h_mid, 0.0],        # 3: -X
            [0.0, h_mid, -r],        # 4: -Z
            [0.0, h_bot, 0.0],       # 5: bottom apex
            # Small floating satellite triangle to emphasize asymmetric orientation
            [0.95, 0.72, 0.45],      # 6
            [1.35, 0.25, 0.20],      # 7
            [0.85, 0.18, 0.85],      # 8
        ],
        dtype=np.float64,
    )
    cs, sn = math.cos(spin), math.sin(spin)
    rot_y = np.array([[cs, 0.0, sn], [0.0, 1.0, 0.0], [-sn, 0.0, cs]], dtype=np.float64)
    verts = raw @ rot_y.T
    faces = [
        (0, 1, 2, "#38bdf8"),
        (0, 2, 3, "#22d3ee"),
        (0, 3, 4, "#0ea5e9"),
        (0, 4, 1, "#5ff5dd"),
        (5, 2, 1, "#0284c7"),
        (5, 3, 2, "#0369a1"),
        (5, 4, 3, "#0e7490"),
        (5, 1, 4, "#0891b2"),
        (6, 7, 8, "#fbbf24"),
    ]
    edges = [
        (0, 1), (0, 2), (0, 3), (0, 4),
        (1, 2), (2, 3), (3, 4), (4, 1),
        (5, 1), (5, 2), (5, 3), (5, 4),
        (6, 7), (7, 8), (8, 6),
    ]
    return verts, faces, edges


def _draw_dashed_line(canvas: sk.Canvas, x1: float, y1: float, x2: float, y2: float, col: str, a: float, w: float = 2.0) -> None:
    p = paint(col, a, w)
    p.setPathEffect(sk.DashPathEffect.Make([8.0, 6.0], 0.0))
    canvas.drawLine(x1, y1, x2, y2, p)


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
        spec.get("headline", "相机定义与 3D 视锥体（View Frustum）实时投影"),
        spec.get("subhead", "CAMERA SPECIFICATION · BASIS (u, v, w) · WORLD → CAMERA PROJECTION"),
        t,
    )
    a0 = intro(t, 0.04, 0.42)
    bi = active_beat_index(beat_times, t)
    u_prog = clamp(t / max(dur, 1.0))

    # Smooth virtual camera orbit in World Space + gentle FOV breathing
    az = mix(-0.85, 1.45, u_prog)
    elev = 0.24 + 0.16 * math.sin(u_prog * math.pi * 1.6)
    cam_dist = 4.65
    cam_pos = np.array(
        [
            cam_dist * math.cos(elev) * math.cos(az),
            cam_dist * math.sin(elev) + 0.45,
            cam_dist * math.cos(elev) * math.sin(az),
        ],
        dtype=np.float64,
    )
    cam_focus = np.array([0.0, 0.0, 0.0], dtype=np.float64)
    cam_up = np.array([0.0, 1.0, 0.0], dtype=np.float64)

    fov_deg = 52.0 + 16.0 * math.sin(u_prog * math.pi * 2.0)
    near_d = 1.65
    far_d = 6.35

    u_vec, v_vec, w_vec = _camera_frame(cam_pos, cam_focus, cam_up)
    M_c_virt = _camera_transform_matrix(cam_pos, u_vec, v_vec, w_vec)
    M_v_virt = _view_transform_matrix(fov_deg, near_d, far_d)

    # 3D scene mesh gently spinning around Y
    mesh_verts, mesh_faces, mesh_edges = _build_scene_mesh(spin=u_prog * 1.15)

    # Outer observer camera viewing the entire World Space + Virtual Camera + Frustum
    obs_az = 0.52 + 0.18 * math.sin(u_prog * math.pi)
    obs_pos = np.array([9.6 * math.cos(obs_az), 5.6, 9.6 * math.sin(obs_az)], dtype=np.float64)
    obs_focus = np.array([0.35, 0.05, 0.0], dtype=np.float64)
    ou, ov, ow = _camera_frame(obs_pos, obs_focus, np.array([0.0, 1.0, 0.0]))
    M_c_obs = _camera_transform_matrix(obs_pos, ou, ov, ow)
    M_v_obs = _view_transform_matrix(46.0, 1.0, 40.0)

    # ------------------------------------------------------------------
    # LEFT PANEL: World Space 3D Scene + Orbiting Virtual Camera + Frustum
    # ------------------------------------------------------------------
    lx, ly, lw, lh = 96, 258, 1026, 650
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, active=(bi == 0), a=a0)
    draw_text(canvas, "世界空间 3D 场景与相机视锥体（World Space）", lx + 26, ly + 44, 25, theme.white, True, a=a0)
    # Top-right live angle badge
    box(canvas, lx + lw - 270, ly + 16, 246, 38, 19, theme.dark_glass, 0.9 * a0)
    box(canvas, lx + lw - 270, ly + 16, 246, 38, 19, theme.accent, 0.55 * a0, 1.5)
    draw_en(canvas, f"FOV α={fov_deg:4.1f}°  n={near_d:.1f}  f={far_d:.1f}", lx + lw - 147, ly + 42, sz=17, c=theme.accent, a=a0, align=0.5)

    vp_x, vp_y, vp_w, vp_h = lx + 18, ly + 64, lw - 36, lh - 146
    box(canvas, vp_x, vp_y, vp_w, vp_h, 16, "#031224", 0.92 * a0)
    box(canvas, vp_x, vp_y, vp_w, vp_h, 16, theme.ice, 0.18 * a0, 1.2)

    canvas.save()
    canvas.clipRect(sk.Rect.MakeXYWH(vp_x + 2, vp_y + 2, vp_w - 4, vp_h - 4))

    # 1. Floor grid at y = -1.55
    grid_pts = []
    grid_segs = []
    for k in range(-4, 5):
        i0 = len(grid_pts)
        grid_pts.append([k * 1.15, -1.55, -4.6])
        grid_pts.append([k * 1.15, -1.55, 4.6])
        grid_segs.append((i0, i0 + 1))
        i1 = len(grid_pts)
        grid_pts.append([-4.6, -1.55, k * 1.15])
        grid_pts.append([4.6, -1.55, k * 1.15])
        grid_segs.append((i1, i1 + 1))
    gx, gy, _, _, gv = _project_points(np.array(grid_pts), M_c_obs, M_v_obs, vp_x, vp_y, vp_w, vp_h)
    for i0, i1 in grid_segs:
        if gv[i0] and gv[i1]:
            line(canvas, gx[i0], gy[i0], gx[i1], gy[i1], theme.ice, 0.14 * a0, 1.0)

    # 2. Compute exact Near & Far plane corners of virtual camera frustum in World Space
    half_tan = math.tan(math.radians(fov_deg) * 0.5)
    near_h = near_d * half_tan
    far_h = far_d * half_tan
    near_c = cam_pos - w_vec * near_d
    far_c = cam_pos - w_vec * far_d

    # Corners: TL, TR, BR, BL
    n_corners = np.array(
        [
            near_c - u_vec * near_h + v_vec * near_h,
            near_c + u_vec * near_h + v_vec * near_h,
            near_c + u_vec * near_h - v_vec * near_h,
            near_c - u_vec * near_h - v_vec * near_h,
        ]
    )
    f_corners = np.array(
        [
            far_c - u_vec * far_h + v_vec * far_h,
            far_c + u_vec * far_h + v_vec * far_h,
            far_c + u_vec * far_h - v_vec * far_h,
            far_c - u_vec * far_h - v_vec * far_h,
        ]
    )
    fr_pts = np.vstack([[cam_pos], n_corners, f_corners, [cam_focus]])
    fx, fy, _, _, fv = _project_points(fr_pts, M_c_obs, M_v_obs, vp_x, vp_y, vp_w, vp_h)

    # Translucent frustum side faces + far plane tint
    far_poly = [(fx[5 + i], fy[5 + i]) for i in range(4)]
    near_poly = [(fx[1 + i], fy[1 + i]) for i in range(4)]
    polygon(canvas, far_poly, "#0ea5e9", 0.08 * a0)
    for i in range(4):
        j = (i + 1) % 4
        side_quad = [(fx[1 + i], fy[1 + i]), (fx[1 + j], fy[1 + j]), (fx[5 + j], fy[5 + j]), (fx[5 + i], fy[5 + i])]
        polygon(canvas, side_quad, "#38bdf8", 0.065 * a0)

    # Pyramid rays from eye O to near corners (dashed) and near -> far (solid cyan)
    for i in range(4):
        _draw_dashed_line(canvas, fx[0], fy[0], fx[1 + i], fy[1 + i], "#93c5fd", 0.50 * a0, 1.4)
        line(canvas, fx[1 + i], fy[1 + i], fx[5 + i], fy[5 + i], "#38bdf8", 0.72 * a0, 2.0)

    # Far plane wireframe
    for i in range(4):
        j = (i + 1) % 4
        line(canvas, fx[5 + i], fy[5 + i], fx[5 + j], fy[5 + j], "#38bdf8", 0.62 * a0, 1.8)

    # Sightline from camera O through focus
    _draw_dashed_line(canvas, fx[0], fy[0], fx[9], fy[9], "#ffda83", 0.55 * a0, 1.6)

    # 3. Draw 3D Scene Mesh (depth-sorted translucent faces + luminous wireframe)
    mx, my, _, m_camz, mv = _project_points(mesh_verts, M_c_obs, M_v_obs, vp_x, vp_y, vp_w, vp_h)
    sorted_faces = sorted(mesh_faces, key=lambda f: (m_camz[f[0]] + m_camz[f[1]] + m_camz[f[2]]) / 3.0)
    for i0, i1, i2, fcol in sorted_faces:
        if mv[i0] and mv[i1] and mv[i2]:
            tri = [(mx[i0], my[i0]), (mx[i1], my[i1]), (mx[i2], my[i2])]
            polygon(canvas, tri, fcol, 0.34 * a0)
    for i0, i1 in mesh_edges:
        if mv[i0] and mv[i1]:
            is_sat = i0 >= 6
            line(canvas, mx[i0], my[i0], mx[i1], my[i1], "#ffda83" if is_sat else "#e0f2fe", 0.92 * a0, 2.5 if is_sat else 2.0)
    for vi in range(len(mesh_verts)):
        if mv[vi]:
            dot(canvas, mx[vi], my[vi], 4.2, "#ffda83" if vi >= 6 else "#ffffff", a0)

    # Projection rays from virtual camera eye O to top/bottom crystal vertices
    for vi in (0, 5, 6):
        _draw_dashed_line(canvas, fx[0], fy[0], mx[vi], my[vi], "#fbbf24", 0.35 * a0, 1.2)

    # 4. Near plane bright highlight frame (drawn over back edges for clarity)
    polygon(canvas, near_poly, "#5ff5dd", 0.16 * a0)
    for i in range(4):
        j = (i + 1) % 4
        line(canvas, fx[1 + i], fy[1 + i], fx[1 + j], fy[1 + j], "#5ff5dd", 0.95 * a0, 2.8)

    # Label near plane & far plane cleanly
    draw_en(canvas, "near plane", (fx[1] + fx[2]) * 0.5, min(fy[1], fy[2]) - 10, sz=16, c="#5ff5dd", a=0.95 * a0, align=0.5)
    draw_en(canvas, "far plane", (fx[5] + fx[6]) * 0.5, min(fy[5], fy[6]) - 10, sz=16, c="#7dd3fc", a=0.88 * a0, align=0.5)

    # 5. Camera Orthonormal Basis (u, v, w) arrows at camera eye O!
    b_len = 1.35
    basis_pts = np.array([cam_pos, cam_pos + u_vec * b_len, cam_pos + v_vec * b_len, cam_pos + w_vec * b_len])
    bx, by, _, _, _ = _project_points(basis_pts, M_c_obs, M_v_obs, vp_x, vp_y, vp_w, vp_h)

    glow(canvas, bx[0], by[0], 26, theme.highlight, 0.50 * a0)
    dot(canvas, bx[0], by[0], 7.5, "#ffffff", a0)
    dot(canvas, bx[0], by[0], 4.2, theme.amber, a0)

    for idx_b, (lbl, col) in enumerate([("u", "#fb7185"), ("v", "#5ff5dd"), ("w (+Z)", "#ffda83")], 1):
        arrow(canvas, bx[0], by[0], bx[idx_b], by[idx_b], 1.0, col, w=3.6, head=12, a=a0)
        dx = bx[idx_b] - bx[0]
        dy = by[idx_b] - by[0]
        mag = max(math.hypot(dx, dy), 1.0)
        draw_en(canvas, lbl, bx[idx_b] + (dx / mag) * 20, by[idx_b] + (dy / mag) * 20 + 5, sz=18, c=col, a=a0, align=0.5)

    # Clean non-overlapping pill for O (Camera) offset cleanly below/away from w arrow
    w_dy = by[3] - by[0]
    o_lbl_y = (by[0] - 26) if w_dy > 14 else (by[0] + 30)
    box(canvas, bx[0] - 56, o_lbl_y - 16, 112, 24, 8, "#031224", 0.82 * a0)
    draw_en(canvas, "O (Camera)", bx[0], o_lbl_y + 2, sz=15, c="#ffffff", a=a0, align=0.5)

    # Focus marker placed cleanly below the octahedron so it never overlaps wireframe
    dot(canvas, fx[9], fy[9], 5.0, theme.accent, 0.9 * a0)
    f_lbl_y = max(my) + 22
    box(canvas, fx[9] - 32, f_lbl_y - 14, 64, 22, 6, "#031224", 0.78 * a0)
    draw_en(canvas, "focus", fx[9], f_lbl_y + 2, sz=14, c=theme.ice, a=0.92 * a0, align=0.5)

    canvas.restore()

    # Bottom live basis vector readout bar inside Left Panel
    bar_y = ly + lh - 68
    box(canvas, lx + 18, bar_y, lw - 36, 50, 14, theme.dark_glass, 0.92 * a0)
    readout = (
        f"O=({cam_pos[0]:+.1f},{cam_pos[1]:+.1f},{cam_pos[2]:+.1f})   "
        f"u=({u_vec[0]:+.2f},{u_vec[1]:+.2f},{u_vec[2]:+.2f})   "
        f"v=({v_vec[0]:+.2f},{v_vec[1]:+.2f},{v_vec[2]:+.2f})   "
        f"w=({w_vec[0]:+.2f},{w_vec[1]:+.2f},{w_vec[2]:+.2f})"
    )
    draw_text(canvas, readout, lx + lw * 0.5, bar_y + 33, 18, theme.accent, True, align=0.5, family="Menlo", maxw=lw - 64, a=a0)

    # ------------------------------------------------------------------
    # RIGHT TOP PANEL: Live Projected Camera Space View (What Camera C Sees!)
    # ------------------------------------------------------------------
    rx, ry, rw = 1152, 258, 672
    rh_top = 378
    panel(canvas, rx, ry, rw, rh_top, theme, r=24, light=False, active=(bi == 1), a=a0)
    draw_text(canvas, "相机空间实时成像（Camera View）", rx + 24, ry + 42, 23, theme.white, True, a=a0)
    draw_en(canvas, "LOOK DOWN -w (-Z)", rx + rw - 24, ry + 42, sz=16, c=theme.highlight, a=0.92 * a0, align=1.0)

    cv_x, cv_y, cv_w, cv_h = rx + 20, ry + 58, rw - 40, rh_top - 78
    box(canvas, cv_x, cv_y, cv_w, cv_h, 16, "#020c1a", 0.95 * a0)
    box(canvas, cv_x, cv_y, cv_w, cv_h, 16, theme.accent, 0.45 * a0, 1.6)

    canvas.save()
    canvas.clipRect(sk.Rect.MakeXYWH(cv_x + 2, cv_y + 2, cv_w - 4, cv_h - 4))
    # Viewfinder crosshair axes (u, v)
    cx_m, cy_m = cv_x + cv_w * 0.5, cv_y + cv_h * 0.5
    line(canvas, cv_x + 24, cy_m, cv_x + cv_w - 24, cy_m, theme.ice, 0.16 * a0, 1.2)
    line(canvas, cx_m, cv_y + 20, cx_m, cv_y + cv_h - 20, theme.ice, 0.16 * a0, 1.2)
    draw_en(canvas, "+u", cv_x + cv_w - 30, cy_m - 8, sz=15, c="#fb7185", a=0.85 * a0, align=1.0)
    draw_en(canvas, "+v (Up)", cx_m + 10, cv_y + 24, sz=15, c="#5ff5dd", a=0.85 * a0)

    # Project the EXACT 3D mesh through Virtual Camera's real M_C & M_V!
    px, py, pz, p_camz, pv = _project_points(mesh_verts, M_c_virt, M_v_virt, cv_x, cv_y, cv_w, cv_h)
    sorted_cam_faces = sorted(mesh_faces, key=lambda f: (p_camz[f[0]] + p_camz[f[1]] + p_camz[f[2]]) / 3.0)
    for i0, i1, i2, fcol in sorted_cam_faces:
        if pv[i0] and pv[i1] and pv[i2]:
            tri = [(px[i0], py[i0]), (px[i1], py[i1]), (px[i2], py[i2])]
            polygon(canvas, tri, fcol, 0.48 * a0)
    for i0, i1 in mesh_edges:
        if pv[i0] and pv[i1]:
            is_sat = i0 >= 6
            line(canvas, px[i0], py[i0], px[i1], py[i1], "#ffda83" if is_sat else "#e0f2fe", 0.96 * a0, 2.8 if is_sat else 2.2)
    for vi in range(len(mesh_verts)):
        if pv[vi]:
            dot(canvas, px[vi], py[vi], 4.8, "#ffda83" if vi >= 6 else "#ffffff", a0)

    # Camera viewfinder corner ticks
    for sx_c, sy_c, dx_c, dy_c in [
        (cv_x + 14, cv_y + 14, 18, 18),
        (cv_x + cv_w - 14, cv_y + 14, -18, 18),
        (cv_x + 14, cv_y + cv_h - 14, 18, -18),
        (cv_x + cv_w - 14, cv_y + cv_h - 14, -18, -18),
    ]:
        line(canvas, sx_c, sy_c, sx_c + dx_c, sy_c, theme.highlight, 0.72 * a0, 2.2)
        line(canvas, sx_c, sy_c, sx_c, sy_c + dy_c, theme.highlight, 0.72 * a0, 2.2)
    canvas.restore()

    # ------------------------------------------------------------------
    # RIGHT BOTTOM PANEL: class Camera Specification & Frame Rules
    # ------------------------------------------------------------------
    ry2 = ry + rh_top + 20
    rh_bot = 650 - rh_top - 20
    panel(canvas, rx, ry2, rw, rh_bot, theme, r=24, light=True, active=False, a=a0)
    draw_text(canvas, "class Camera 六大核心参数与正交基", rx + 24, ry2 + 40, 23, theme.ink, True, a=a0)
    line(canvas, rx + 24, ry2 + 54, rx + rw - 24, ry2 + 54, theme.primary, 0.25 * a0, 1.5)

    specs_left = [
        ("position[3]", "相机位置 O"),
        ("focus[3]", "注视目标点"),
        ("up[3]", "头顶向上方向"),
    ]
    specs_right = [
        ("angle α", f"视角 {fov_deg:.0f}°"),
        ("near / far", f"近远裁剪面 {near_d:.1f}..{far_d:.1f}"),
        ("u, v, w", "归一化右手正交基"),
    ]
    for i, (k, v_txt) in enumerate(specs_left):
        sy_r = ry2 + 86 + i * 44
        box(canvas, rx + 24, sy_r - 22, 130, 30, 8, theme.primary, 0.92 * a0)
        draw_en(canvas, k, rx + 89, sy_r - 1, sz=15, c=theme.white, a=a0, align=0.5)
        draw_text(canvas, v_txt, rx + 166, sy_r, 19, theme.ink, True, a=a0, maxw=160)
    for i, (k, v_txt) in enumerate(specs_right):
        sy_r = ry2 + 86 + i * 44
        box(canvas, rx + 340, sy_r - 22, 118, 30, 8, theme.secondary, 0.92 * a0)
        draw_en(canvas, k, rx + 399, sy_r - 1, sz=15, c=theme.white, a=a0, align=0.5)
        draw_text(canvas, v_txt, rx + 470, sy_r, 19, theme.ink, True, a=a0, maxw=185)

    # Bottom orthonormal construction formula pill
    box(canvas, rx + 22, ry2 + rh_bot - 52, rw - 44, 38, 12, theme.dark_card, 0.95 * a0)
    draw_math(
        canvas,
        "w = O - focus    |    u = Up × w    |    v = w × u  (均需归一化)",
        rx + rw * 0.5,
        ry2 + rh_bot - 26,
        sz=19,
        c=theme.highlight,
        bold=True,
        align=0.5,
        maxw=rw - 64,
        a=a0,
    )
