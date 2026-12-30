#!/usr/bin/env python3
"""Native Skia 1080p24 5+1 Visual Cue Primitives + Universal Ink-Verified Figure Module Detector (v2).

Zero-cropping 5+1 visual cue choreography directly in Skia:
- Outer 1: Per-card smooth dim crossfade (`draw_skia_card_spotlights`) — ZERO half-card bisection,
           ZERO drifting pale box over empty gaps, ZERO dark box halo on studio backdrop!
- Outer 2: Complex figure sequential module light-up (`draw_skia_figure_module_crossfade`) — zero zoom
           cropping, ~30% soft veil + 100%-bright module with smooth dual-mask crossfade (never sweeps a
           moving box across unrelated chart elements!), plus automatic full-bright hairline fallback on
           undivided single photos or bilateral/holistic callouts.
- Inner 3: Dynamic translucent highlighter sweep (0.28s left->right; true kMultiply on light cards, soft
           luminous wash on dark cards; 0.25s smooth fade-out).
- Inner 4: Apple Pencil hand-drawn brush underline (0.28s organic wave strictly below baseline/descenders).
- Inner 5: Apple Pencil organic 2.2px perimeter hairline frame (0.32s progressive clockwise trace, ZERO fill).
- +1 Clean neutral state (quiet intro / unmentioned items) + Stage-3 final 0.60s breathing release.
"""
from __future__ import annotations

import functools
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import skia as sk

from themes import Theme, hex_color


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def ease_out_cubic(u: float) -> float:
    x = clamp(u)
    return 1.0 - (1.0 - x) ** 3


def ease_in_out_sine(u: float) -> float:
    x = clamp(u)
    return 0.5 - 0.5 * math.cos(math.pi * x)


def lerp_rect(
    r0: tuple[float, float, float, float],
    r1: tuple[float, float, float, float],
    u: float,
) -> tuple[float, float, float, float]:
    return (
        r0[0] + (r1[0] - r0[0]) * u,
        r0[1] + (r1[1] - r0[1]) * u,
        r0[2] + (r1[2] - r0[2]) * u,
        r0[3] + (r1[3] - r0[3]) * u,
    )


# ---------------------------------------------------------------------------
# Outer Layer 1: Per-Card Smooth Dim Crossfade (ZERO Half-Card Slicing!)
# ---------------------------------------------------------------------------


def draw_skia_card_spotlights(
    canvas: sk.Canvas,
    card_rects_r: list[tuple[float, float, float, float, float]],
    active_weights: list[float],
    *,
    outer_alpha: float,
    dim_strength: float = 0.28,
    card_scales: list[float] | None = None,
) -> None:
    """Smoothly dim each individual discrete card according to `1.0 - active_weights[i]`.

    Optional `card_scales[i]` (e.g. `clamp((ai - 0.90) / 0.10)`) ensures a sliding-in card is NEVER
    overlaid by a static dark dim rectangle at its destination while still animating!
    """
    if outer_alpha <= 0.008 or not card_rects_r:
        return
    base_dim = clamp(dim_strength, 0.0, 0.34) * clamp(outer_alpha)
    if base_dim <= 0.005:
        return
    for idx, ((cx, cy, cw, ch, cr), w_act) in enumerate(zip(card_rects_r, active_weights)):
        if cw < 6 or ch < 6:
            continue
        c_sc = clamp(card_scales[idx]) if (card_scales is not None and idx < len(card_scales)) else 1.0
        card_dim = base_dim * clamp(1.0 - clamp(w_act)) * c_sc
        if card_dim <= 0.006:
            continue
        rr = sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(cx, cy, cw, ch), cr, cr)
        pt = sk.Paint(AntiAlias=True, Color=sk.Color(4, 10, 22, int(round(card_dim * 255))))
        canvas.drawRRect(rr, pt)


# ---------------------------------------------------------------------------
# Outer Layer 2: Continuous Figure Module Light-Up (Smooth Crossfade, Zero Sweep Glitch!)
# ---------------------------------------------------------------------------


def draw_skia_outer_spotlight(
    canvas: sk.Canvas,
    stage_rect: tuple[float, float, float, float],
    bright_rects: list[tuple[float, float, float, float]],
    *,
    dim_alpha: float = 0.30,
    pad_px: float = 6.0,
    corner_r: float = 14.0,
    blur_sigma: float = 6.0,
    stage_corner_r: float = 0.0,
    rim_color: str | None = None,
    rim_alpha: float = 0.0,
    rim_rects: list[tuple[float, float, float, float]] | None = None,
) -> None:
    """Dim everything inside `stage_rect` EXCEPT `bright_rects` (for continuous figure panels)."""
    if dim_alpha <= 0.008 or not bright_rects:
        return
    d = clamp(dim_alpha, 0.0, 0.34)
    sx, sy, sw, sh = stage_rect

    outer_path = sk.Path()
    outer_path.addRect(sk.Rect.MakeXYWH(sx - 40, sy - 40, sw + 80, sh + 80))
    cut_path = sk.Path()
    for bx, by, bw, bh in bright_rects:
        if bw < 8 or bh < 8:
            continue
        # Clamp cutout strictly inside stage_rect so feathered blur never bleeds across adjacent elements
        x0 = max(sx, bx - pad_px)
        y0 = max(sy, by - pad_px)
        x1 = min(sx + sw, bx + bw + pad_px)
        y1 = min(sy + sh, by + bh + pad_px)
        if x1 - x0 < 8 or y1 - y0 < 8:
            continue
        rr = sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(x0, y0, x1 - x0, y1 - y0), corner_r, corner_r)
        cut_path.addRRect(rr)

    veil_path = sk.Op(outer_path, cut_path, sk.PathOp.kDifference_PathOp)
    if veil_path is None:
        return

    canvas.save()
    if stage_corner_r > 0.5:
        canvas.clipRRect(
            sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(sx, sy, sw, sh), stage_corner_r, stage_corner_r),
            doAntiAlias=True,
        )
    else:
        canvas.clipRect(sk.Rect.MakeXYWH(sx, sy, sw, sh))

    pt = sk.Paint(AntiAlias=True, Color=sk.Color(4, 10, 22, int(round(d * 255))))
    if blur_sigma > 0.5:
        pt.setMaskFilter(sk.MaskFilter.MakeBlur(sk.kNormal_BlurStyle, float(blur_sigma)))
    canvas.drawPath(veil_path, pt)

    if rim_color and rim_alpha > 0.02:
        targets = rim_rects if rim_rects is not None else bright_rects
        r_pt = sk.Paint(AntiAlias=True, Color=hex_color(rim_color, clamp(rim_alpha, 0.0, 0.55)))
        r_pt.setStyle(sk.Paint.kStroke_Style)
        r_pt.setStrokeWidth(2.2)
        for bx, by, bw, bh in targets:
            if bw < 14 or bh < 14:
                continue
            rr = sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(bx - 3, by - 3, bw + 6, bh + 6), 12.0, 12.0)
            canvas.drawRRect(rr, r_pt)
    canvas.restore()


def draw_skia_figure_module_crossfade(
    canvas: sk.Canvas,
    stage_rect: tuple[float, float, float, float],
    r_prev: tuple[float, float, float, float] | None,
    r_next: tuple[float, float, float, float] | None,
    morph_u: float,
    *,
    dim_alpha: float = 0.30,
    stage_corner_r: float = 16.0,
    rim_color: str | None = None,
    rim_alpha: float = 0.46,
) -> None:
    """Smooth lamp-style crossfade between two figure sub-panels WITHOUT sliding a cutting box across gaps."""
    if dim_alpha <= 0.008:
        return
    u = clamp(morph_u)
    if r_prev is not None and r_next is not None and u > 0.01 and u < 0.99:
        # Crossfade: dim everything outside BOTH boxes at full dim_alpha,
        # fade dim onto r_prev proportional to u, and fade dim off r_next proportional to (1 - u)!
        draw_skia_outer_spotlight(
            canvas,
            stage_rect,
            bright_rects=[r_prev, r_next],
            dim_alpha=dim_alpha,
            pad_px=5.0,
            corner_r=12.0,
            blur_sigma=5.5,
            stage_corner_r=stage_corner_r,
            rim_color=None,
        )
        canvas.save()
        canvas.clipRRect(
            sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(*stage_rect), stage_corner_r, stage_corner_r),
            doAntiAlias=True,
        )
        # Softly dim departing module r_prev
        if u > 0.02:
            p0 = sk.Paint(AntiAlias=True, Color=sk.Color(4, 10, 22, int(round(dim_alpha * u * 255))))
            p0.setMaskFilter(sk.MaskFilter.MakeBlur(sk.kNormal_BlurStyle, 4.0))
            canvas.drawRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(r_prev[0] - 5, r_prev[1] - 5, r_prev[2] + 10, r_prev[3] + 10), 12.0, 12.0), p0)
        # Softly un-dim arriving module r_next
        if (1.0 - u) > 0.02:
            p1 = sk.Paint(AntiAlias=True, Color=sk.Color(4, 10, 22, int(round(dim_alpha * (1.0 - u) * 255))))
            p1.setMaskFilter(sk.MaskFilter.MakeBlur(sk.kNormal_BlurStyle, 4.0))
            canvas.drawRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(r_next[0] - 5, r_next[1] - 5, r_next[2] + 10, r_next[3] + 10), 12.0, 12.0), p1)
        if rim_color and rim_alpha > 0.02:
            for r_box, w_r in ((r_prev, 1.0 - u), (r_next, u)):
                if w_r > 0.05:
                    rp = sk.Paint(AntiAlias=True, Color=hex_color(rim_color, clamp(rim_alpha * w_r, 0.0, 0.55)))
                    rp.setStyle(sk.Paint.kStroke_Style)
                    rp.setStrokeWidth(2.2)
                    canvas.drawRRect(sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(r_box[0] - 3, r_box[1] - 3, r_box[2] + 6, r_box[3] + 6), 12.0, 12.0), rp)
        canvas.restore()
    elif r_prev is not None and (r_next is None or u <= 0.01):
        # Fading from spotlighted panel r_prev to full-bright figure if r_next is None
        eff_dim = dim_alpha * (1.0 - u) if (r_next is None and u > 0.01) else dim_alpha
        eff_rim = rim_alpha * (1.0 - u) if (r_next is None and u > 0.01) else rim_alpha
        draw_skia_outer_spotlight(
            canvas,
            stage_rect,
            bright_rects=[r_prev],
            dim_alpha=eff_dim,
            pad_px=5.0,
            corner_r=12.0,
            blur_sigma=5.5,
            stage_corner_r=stage_corner_r,
            rim_color=rim_color,
            rim_alpha=eff_rim,
        )
    elif r_next is not None:
        eff_dim = dim_alpha * u if (r_prev is None and u < 0.99) else dim_alpha
        eff_rim = rim_alpha * u if (r_prev is None and u < 0.99) else rim_alpha
        draw_skia_outer_spotlight(
            canvas,
            stage_rect,
            bright_rects=[r_next],
            dim_alpha=eff_dim,
            pad_px=5.0,
            corner_r=12.0,
            blur_sigma=5.5,
            stage_corner_r=stage_corner_r,
            rim_color=rim_color,
            rim_alpha=eff_rim,
        )


# ---------------------------------------------------------------------------
# Inner Layer: Multiply Highlighter Sweep, Apple Pencil Underline & Hairline Frame
# ---------------------------------------------------------------------------


def draw_skia_multiply_highlight(
    canvas: sk.Canvas,
    rect: tuple[float, float, float, float],
    *,
    sweep_frac: float,
    alpha: float,
    is_light_card: bool,
    theme: Theme,
) -> None:
    """0.28s left->right smooth rounded translucent highlighter sweep (true kMultiply on light cards)."""
    if alpha <= 0.015 or sweep_frac <= 0.01:
        return
    x, y, w, h = rect
    sw = max(4.0, w * ease_out_cubic(sweep_frac))
    rad = min(7.0, h * 0.30)
    rr = sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(x, y, sw, h), rad, rad)
    pt = sk.Paint(AntiAlias=True)
    if is_light_card:
        pt.setBlendMode(sk.BlendMode.kMultiply)
        pt.setColor(sk.Color(255, 232, 132, int(round(clamp(alpha) * 188))))
    else:
        pt.setColor(hex_color(theme.accent, clamp(alpha) * 0.22))
    canvas.drawRRect(rr, pt)


def draw_skia_apple_pencil_underline(
    canvas: sk.Canvas,
    x0: float,
    x1: float,
    y: float,
    *,
    sweep_frac: float,
    alpha: float,
    color_hex: str,
    seed: int = 0,
) -> None:
    """0.28s progressive hand-drawn Apple Pencil underline strictly below text baseline/descenders."""
    if alpha <= 0.015 or sweep_frac <= 0.01 or x1 <= x0 + 6:
        return
    sw_u = ease_out_cubic(sweep_frac)
    span = x1 - x0
    n_pts = max(16, min(72, int(span / 8.0)))
    phase = (seed % 17) * 0.43

    pts: list[tuple[float, float]] = []
    for i in range(n_pts + 1):
        t = i / float(n_pts)
        if t > sw_u + 1e-4:
            break
        px = x0 + span * t
        smile = 0.55 * math.sin(math.pi * t)
        wave = 0.45 * math.sin(2.0 * math.pi * t * 1.15 + phase)
        pts.append((px, y + smile + wave))
    if len(pts) < 2:
        return

    path = sk.Path()
    path.moveTo(pts[0][0], pts[0][1])
    for i in range(1, len(pts)):
        path.lineTo(pts[i][0], pts[i][1])

    p_halo = sk.Paint(AntiAlias=True, Color=hex_color(color_hex, clamp(alpha) * 0.24))
    p_halo.setStyle(sk.Paint.kStroke_Style)
    p_halo.setStrokeWidth(6.0)
    p_halo.setStrokeCap(sk.Paint.kRound_Cap)
    p_halo.setStrokeJoin(sk.Paint.kRound_Join)
    canvas.drawPath(path, p_halo)

    p_core = sk.Paint(AntiAlias=True, Color=hex_color(color_hex, clamp(alpha) * 0.90))
    p_core.setStyle(sk.Paint.kStroke_Style)
    p_core.setStrokeWidth(3.0)
    p_core.setStrokeCap(sk.Paint.kRound_Cap)
    p_core.setStrokeJoin(sk.Paint.kRound_Join)
    canvas.drawPath(path, p_core)


def draw_skia_apple_pencil_hairline_frame(
    canvas: sk.Canvas,
    rect: tuple[float, float, float, float],
    *,
    sweep_frac: float,
    alpha: float,
    color_hex: str,
    pad_px: float = 5.0,
    seed: int = 0,
) -> None:
    """0.32s progressive clockwise Apple Pencil 2.2px organic perimeter stroke strictly outside content."""
    if alpha <= 0.015 or sweep_frac <= 0.01:
        return
    sw_u = ease_out_cubic(sweep_frac)
    x0 = rect[0] - pad_px
    y0 = rect[1] - pad_px
    x1 = rect[0] + rect[2] + pad_px
    y1 = rect[1] + rect[3] + pad_px
    rw, rh = x1 - x0, y1 - y0
    if rw < 16 or rh < 16:
        return

    rad = min(14.0, max(6.0, min(rw, rh) * 0.16))
    phase = (seed % 19) * 0.39
    raw_pts: list[tuple[float, float]] = []

    def _add_line(ax: float, ay: float, bx: float, by: float, steps: int) -> None:
        for k in range(steps):
            u = k / float(steps)
            raw_pts.append((ax + (bx - ax) * u, ay + (by - ay) * u))

    def _add_arc(cx: float, cy: float, r: float, a0: float, a1: float, steps: int = 6) -> None:
        for k in range(steps):
            u = k / float(steps)
            ang = a0 + (a1 - a0) * u
            raw_pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))

    s_h = max(10, min(28, int(rw / 18)))
    s_v = max(8, min(22, int(rh / 18)))
    _add_line(x0 + rad, y0, x1 - rad, y0, s_h)
    _add_arc(x1 - rad, y0 + rad, rad, -math.pi / 2, 0.0, 6)
    _add_line(x1, y0 + rad, x1, y1 - rad, s_v)
    _add_arc(x1 - rad, y1 - rad, rad, 0.0, math.pi / 2, 6)
    _add_line(x1 - rad, y1, x0 + rad, y1, s_h)
    _add_arc(x0 + rad, y1 - rad, rad, math.pi / 2, math.pi, 6)
    _add_line(x0, y1 - rad, x0, y0 + rad, s_v)
    _add_arc(x0 + rad, y0 + rad, rad, math.pi, 1.5 * math.pi, 6)
    raw_pts.append((x0 + rad + min(6.0, rw * 0.025), y0 + 0.5))

    cx_m, cy_m = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    n_tot = len(raw_pts)
    pts: list[tuple[float, float]] = []
    for i, (px, py) in enumerate(raw_pts):
        t = i / float(max(1, n_tot - 1))
        wob = 0.75 * math.sin(2.0 * math.pi * t * 3.0 + phase)
        dx, dy = px - cx_m, py - cy_m
        dist = math.hypot(dx, dy) + 1e-6
        pts.append((px + wob * (dx / dist), py + wob * (dy / dist)))

    draw_n = max(2, min(len(pts), int(math.ceil(sw_u * len(pts)))))
    path = sk.Path()
    path.moveTo(pts[0][0], pts[0][1])
    for px, py in pts[1:draw_n]:
        path.lineTo(px, py)

    p_halo = sk.Paint(AntiAlias=True, Color=hex_color(color_hex, clamp(alpha) * 0.20))
    p_halo.setStyle(sk.Paint.kStroke_Style)
    p_halo.setStrokeWidth(5.0)
    p_halo.setStrokeCap(sk.Paint.kRound_Cap)
    p_halo.setStrokeJoin(sk.Paint.kRound_Join)
    canvas.drawPath(path, p_halo)

    p_core = sk.Paint(AntiAlias=True, Color=hex_color(color_hex, clamp(alpha) * 0.88))
    p_core.setStyle(sk.Paint.kStroke_Style)
    p_core.setStrokeWidth(2.2)
    p_core.setStrokeCap(sk.Paint.kRound_Cap)
    p_core.setStrokeJoin(sk.Paint.kRound_Join)
    canvas.drawPath(path, p_core)


# ---------------------------------------------------------------------------
# Universal Timeline State Helpers (Supports Sparse / Semantic-Gated Active Items!)
# ---------------------------------------------------------------------------


def compute_active_item_visual_state(
    items_sched: list[dict[str, Any]],
    t: float,
    release_start_s: float,
    release_dur_s: float,
) -> dict[str, Any]:
    """Compute smooth per-item active weights + outer spotlight envelope + inner cue states at time `t`.

    Handles:
    - Quiet neutral intro (`t < first_active_cue_start_s`): outer_alpha = 0, ZERO premature highlight!
    - Unmentioned items (`has_cue = False`): revealed cleanly on screen, NEVER falsely hijacks spotlight!
    - Smooth 0.34s per-card crossfade between consecutive active items (`item_weights[i] in [0, 1]`).
    - Smooth 0.60s Stage-3 breathing release restoring 100% full-bright clean frame before transition.
    """
    n = len(items_sched)
    if n == 0:
        return {
            "outer_alpha": 0.0,
            "primary_idx": -1,
            "secondary_idx": -1,
            "morph_u": 0.0,
            "item_weights": [],
            "inner_states": [],
        }

    inner_states: list[tuple[float, float]] = [(0.0, 0.0)] * n
    active_list: list[tuple[int, dict[str, Any]]] = []
    for i, it in enumerate(items_sched):
        has_cue = bool(it.get("has_cue", True))
        cs = float(it.get("cue_start_s", -1.0))
        ce = min(float(it.get("cue_end_s", -1.0)), release_start_s)
        if (not has_cue) or cs < 0.0 or ce <= cs + 0.06:
            continue
        active_list.append((i, it))

    item_weights = [0.0] * n
    if not active_list:
        return {
            "outer_alpha": 0.0,
            "primary_idx": -1,
            "secondary_idx": -1,
            "morph_u": 0.0,
            "item_weights": item_weights,
            "inner_states": inner_states,
        }

    # Phase-locked inner cue envelopes:
    # Each outgoing item finishes fading out cleanly AT `nxt_cs` (while still 100% bright!),
    # so ZERO frames ever show a dimmed card still carrying active highlights/underlines!
    fade_out_s = 0.18
    for k, (idx_k, it_k) in enumerate(active_list):
        cs = float(it_k["cue_start_s"])
        ce = min(float(it_k["cue_end_s"]), release_start_s)
        if k + 1 < len(active_list):
            nxt_cs = float(active_list[k + 1][1]["cue_start_s"])
            # Fade out strictly inside [nxt_cs - fade_out_s, nxt_cs) before outer spotlight moves at nxt_cs!
            hard_end = nxt_cs
            fade_start = max(cs + 0.12, min(ce, hard_end - fade_out_s))
            if cs <= t < hard_end:
                sw = clamp((t - cs) / 0.26)
                if t >= fade_start:
                    al = 1.0 - ease_out_cubic((t - fade_start) / max(0.04, hard_end - fade_start))
                else:
                    al = clamp((t - cs) / 0.08)
                inner_states[idx_k] = (al, sw)
        else:
            # Last active item: strictly monotonic single release (NEVER re-flashes at release_start_s!)
            rel_t0 = min(ce, release_start_s)
            rel_d = release_dur_s if (ce >= release_start_s - 0.15) else min(0.36, max(0.24, release_dur_s))
            rel_t1 = min(release_start_s + release_dur_s, rel_t0 + rel_d)
            if cs <= t < rel_t1:
                sw = clamp((t - cs) / 0.26)
                if t >= rel_t0:
                    al = 1.0 - ease_in_out_sine((t - rel_t0) / max(0.12, rel_t1 - rel_t0))
                else:
                    al = clamp((t - cs) / 0.08)
                inner_states[idx_k] = (al, sw)

    first_cs = float(active_list[0][1]["cue_start_s"])
    last_ce = min(release_start_s, float(active_list[-1][1]["cue_end_s"]))
    out_rel_t0 = min(last_ce, release_start_s)
    out_rel_d = release_dur_s if (last_ce >= release_start_s - 0.15) else min(0.36, max(0.24, release_dur_s))
    out_rel_t1 = min(release_start_s + release_dur_s, out_rel_t0 + out_rel_d)
    if t < first_cs or t >= out_rel_t1 or last_ce <= first_cs:
        return {
            "outer_alpha": 0.0,
            "primary_idx": -1,
            "secondary_idx": -1,
            "morph_u": 0.0,
            "item_weights": item_weights,
            "inner_states": inner_states,
        }

    if t >= out_rel_t0:
        out_env = 1.0 - ease_in_out_sine((t - out_rel_t0) / max(0.12, out_rel_t1 - out_rel_t0))
    elif t < first_cs + 0.26:
        out_env = ease_out_cubic((t - first_cs) / 0.26)
    else:
        out_env = 1.0

    # Phase-locked outer spotlight crossfade: starts EXACTLY at `nxt_cs` (when outgoing cue == 0 and incoming cue starts!)
    p_idx = active_list[0][0]
    s_idx = -1
    morph_u = 0.0
    trans_s = 0.22
    for k, (idx_k, it_k) in enumerate(active_list):
        p_idx = idx_k
        if k + 1 < len(active_list):
            idx_nxt, it_nxt = active_list[k + 1]
            nxt_cs = float(it_nxt["cue_start_s"])
            t_m0 = nxt_cs
            t_m1 = nxt_cs + trans_s
            if t < t_m0:
                break
            if t_m0 <= t <= t_m1:
                s_idx = idx_nxt
                morph_u = ease_in_out_sine((t - t_m0) / max(0.05, t_m1 - t_m0))
                break

    # Keep a freshly pre-revealing upcoming active card 100% bright continuously across reveal -> cue handoff
    nxt_was_prereveal = False
    if s_idx >= 0:
        for idx_k, it_k in active_list:
            if idx_k == s_idx:
                n_rs = float(it_k.get("reveal_start_s", -1.0))
                n_cs = float(it_k.get("cue_start_s", -1.0))
                if n_rs >= 0.0 and n_cs > n_rs and (n_cs - n_rs) <= 0.72:
                    nxt_was_prereveal = True
                break

    if s_idx >= 0 and morph_u > 0.005:
        item_weights[p_idx] = 1.0 - morph_u
        item_weights[s_idx] = 1.0 if nxt_was_prereveal else morph_u
    elif p_idx >= 0:
        item_weights[p_idx] = 1.0
        for k_pos, (idx_k, _it_k) in enumerate(active_list):
            if idx_k == p_idx and k_pos + 1 < len(active_list):
                idx_nxt, it_nxt = active_list[k_pos + 1]
                n_rs = float(it_nxt.get("reveal_start_s", -1.0))
                n_cs = float(it_nxt.get("cue_start_s", -1.0))
                if n_rs >= 0.0 and n_cs > n_rs and (n_cs - n_rs) <= 0.72 and t >= n_rs and t <= n_cs + 0.01:
                    item_weights[idx_nxt] = 1.0
                break

    return {
        "outer_alpha": clamp(out_env),
        "primary_idx": p_idx,
        "secondary_idx": s_idx,
        "morph_u": morph_u,
        "item_weights": item_weights,
        "inner_states": inner_states,
    }


# ---------------------------------------------------------------------------
# Universal Ink-Verified Multi-Panel Figure Module Detector (v2 Conservative Guard!)
# ---------------------------------------------------------------------------

_ALL8_CACHE_SLUG_MAP = {
    "01_stanax": "01_stanford_interactive_graphics",
    "02_prob": "02_uw_conditional_prob_ch1",
    "03_wpi": "03_wpi_present_data",
    "04_ill": "04_uiuc_type_systems",
    "05_oregon": "05_oregon_cis441_graphics",
    "06_astro": "06_berkeley_astro_cmb",
    "07_texas": "07_texas_black_holes",
    "08_bio": "08_bio_grain_rselected",
}

_HOLISTIC_TERMS = (
    "双侧", "两侧", "整体", "全局", "全图", "完整", "对称", "两端", "所有", "全部", "整体结构",
)


@functools.lru_cache(512)
def _inspect_figure_structure(img_path_str: str) -> dict[str, Any]:
    """Detect cleanly separated sub-panels and identify undivided dark-background photos."""
    p = Path(img_path_str)
    if not p.is_file():
        return {"panels": (), "is_dark_photo": False, "uncovered_frac": 0.0}
    bgr = cv2.imread(str(p))
    if bgr is None:
        return {"panels": (), "is_dark_photo": False, "uncovered_frac": 0.0}
    h, w = bgr.shape[:2]
    if w < 180 or h < 140:
        return {"panels": (), "is_dark_photo": False, "uncovered_frac": 0.0}

    border = np.concatenate(
        [bgr[:8, :, :].reshape(-1, 3), bgr[-8:, :, :].reshape(-1, 3), bgr[:, :8, :].reshape(-1, 3), bgr[:, -8:, :].reshape(-1, 3)],
        axis=0,
    )
    bg_med = np.median(border, axis=0).astype(np.float32)
    bg_luma = float(np.mean(bg_med))
    dist = np.max(np.abs(bgr.astype(np.float32) - bg_med[None, None, :]), axis=2)
    fg = (dist > 20.0).astype(np.uint8)

    # Dark-background natural/astro photograph heuristic: dark border + high non-white colorful gradient
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    bright_white_px = float(np.mean((bgr[:, :, 0] > 215) & (bgr[:, :, 1] > 215) & (bgr[:, :, 2] > 215)))
    is_dark_bg = bg_luma < 36.0 and bright_white_px < 0.06

    # Gentle (3,3) opening preserves crisp text tables; (21,21) closing unifies each chart/panel
    k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (21, 21))
    opened = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k_open)
    closed = cv2.morphologyEx(opened, cv2.MORPH_CLOSE, k_close)
    num_l, _, stats, _ = cv2.connectedComponentsWithStats(closed, connectivity=8)

    img_area = float(w * h)
    cands: list[tuple[float, float, float, float]] = []
    edge_touch_cnt = 0
    for li in range(1, num_l):
        cx, cy, cw, ch, area = [int(v) for v in stats[li]]
        box_area = float(cw * ch)
        if cw < int(0.14 * w) or ch < int(0.11 * h):
            continue
        if box_area < 0.04 * img_area or box_area > 0.72 * img_area:
            continue
        if area < 0.16 * box_area:
            continue
        x0, y0, x1, y1 = cx / float(w), cy / float(h), (cx + cw) / float(w), (cy + ch) / float(h)
        if x0 <= 0.005 or x1 >= 0.995 or y0 <= 0.005 or y1 >= 0.995:
            edge_touch_cnt += 1
        cands.append((x0, y0, x1, y1))

    # If a dark-background photo's blobs touch image borders (e.g. Cygnus A radio lobes), it's a single photo!
    if is_dark_bg and edge_touch_cnt >= 1:
        return {"panels": (), "is_dark_photo": True, "uncovered_frac": 0.0}

    if len(cands) < 2:
        return {"panels": (), "is_dark_photo": is_dark_bg, "uncovered_frac": 0.0}

    cands.sort(key=lambda b: (round(b[1] / 0.14), b[0]))
    panels = tuple(cands[:6])

    # Check how much true foreground ink lies OUTSIDE the detected panels (e.g. top API table missed by CV)
    mask_cov = np.zeros((h, w), dtype=np.uint8)
    for x0, y0, x1, y1 in panels:
        mask_cov[int(y0 * h) : int(y1 * h), int(x0 * w) : int(x1 * w)] = 1
    tot_fg = float(np.sum(fg))
    uncov = float(np.sum(fg * (1 - mask_cov))) / max(1.0, tot_fg)
    # Also detect if the top body band (y in [0.14, 0.32]) has significant uncovered text/table rows
    min_py = min(p[1] for p in panels)
    top_band_fg = float(np.sum(fg[int(0.12 * h) : int(min(0.32, min_py) * h), :])) if min_py > 0.18 else 0.0
    top_missed = top_band_fg > 0.008 * float(w * h)
    return {"panels": panels, "is_dark_photo": is_dark_bg, "uncovered_frac": uncov, "top_missed": top_missed}


def _detect_cv_panels(img_path_str: str) -> tuple[tuple[float, float, float, float], ...]:
    return _inspect_figure_structure(img_path_str)["panels"]


def _roi_straddles_empty_gutter(roi: list[float], cv_panels: tuple[tuple[float, float, float, float], ...]) -> bool:
    if len(cv_panels) < 2:
        return False
    rx0, ry0, rx1, ry1 = [float(v) for v in roi]
    partial_hits = 0
    for px0, py0, px1, py1 in cv_panels:
        ix0, iy0 = max(rx0, px0), max(ry0, py0)
        ix1, iy1 = min(rx1, px1), min(ry1, py1)
        if ix1 > ix0 and iy1 > iy0:
            inter = (ix1 - ix0) * (iy1 - iy0)
            p_area = max(1e-6, (px1 - px0) * (py1 - py0))
            frac = inter / p_area
            if 0.10 <= frac <= 0.85:
                partial_hits += 1
    return partial_hits >= 2


def _snap_roi_to_gutter(
    img_path_str: str,
    roi: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """Pull back any storyboard `roi_norm` edge that pokes into an adjacent high-ink column/table (e.g. D1=2..6)."""
    p = Path(img_path_str)
    if not p.is_file():
        return roi
    bgr = cv2.imread(str(p))
    if bgr is None:
        return roi
    h, w = bgr.shape[:2]
    if w < 180 or h < 140:
        return roi
    border = np.concatenate(
        [bgr[:8, :, :].reshape(-1, 3), bgr[-8:, :, :].reshape(-1, 3), bgr[:, :8, :].reshape(-1, 3), bgr[:, -8:, :].reshape(-1, 3)],
        axis=0,
    )
    bg_med = np.median(border, axis=0).astype(np.float32)
    fg = (np.max(np.abs(bgr.astype(np.float32) - bg_med[None, None, :]), axis=2) > 20.0).astype(np.float32)

    rx0, ry0, rx1, ry1 = roi
    y0_i, y1_i = max(0, int(ry0 * h)), min(h, int(ry1 * h))
    x0_i, x1_i = max(0, int(rx0 * w)), min(w, int(rx1 * w))
    if y1_i <= y0_i + 10 or x1_i <= x0_i + 10:
        return roi

    # Check right edge `x1_i`: if landing on dense foreground (>0.12), scan inward up to 8% width for a clean whitespace gutter!
    col_dens = fg[y0_i:y1_i, :].mean(axis=0)
    max_shift_x = int(0.085 * w)
    if x1_i < w - 4 and float(np.mean(col_dens[max(0, x1_i - 3) : min(w, x1_i + 3)])) > 0.10:
        for dx in range(3, max_shift_x):
            cx = x1_i - dx
            if cx <= x0_i + int(0.08 * w):
                break
            if float(np.mean(col_dens[max(0, cx - 2) : min(w, cx + 2)])) < 0.025:
                rx1 = max(rx0 + 0.08, (cx - 2) / float(w))
                break

    # Similarly check left edge `x0_i`
    if x0_i > 4 and float(np.mean(col_dens[max(0, x0_i - 3) : min(w, x0_i + 3)])) > 0.10:
        for dx in range(3, max_shift_x):
            cx = x0_i + dx
            if cx >= int(rx1 * w) - int(0.08 * w):
                break
            if float(np.mean(col_dens[max(0, cx - 2) : min(w, cx + 2)])) < 0.025:
                rx0 = min(rx1 - 0.08, (cx + 2) / float(w))
                break

    return (rx0, ry0, rx1, ry1)


def resolve_figure_focus_modules(
    img_path: str,
    callouts: list[dict[str, Any]],
    *,
    course_slug: str = "",
    page: int = 0,
    figure_asset: str = "",
) -> list[tuple[float, float, float, float] | None]:
    """Resolve clean, ink-verified normalized [x0, y0, x1, y1] module boxes for each callout.

    Returns `None` for any callout that:
    - describes a holistic/bilateral property ("双侧/两侧/整体/全局/完整"), OR
    - targets a dark-background undivided photograph (e.g. Cygnus A radio galaxy) where rough ROIs
      frequently clip jets or dim half the bilateral lobes, OR
    - targets a `slide_png` where CV missed >18% of top text/API ink (keeping full slide 100% legible!).
    """
    n = len(callouts)
    if n == 0 or not img_path:
        return []
    info = _inspect_figure_structure(img_path)
    cv_panels: tuple[tuple[float, float, float, float], ...] = info["panels"]
    is_dark_photo: bool = bool(info["is_dark_photo"])
    uncov_frac: float = float(info["uncovered_frac"])

    # Load pre-verified Gemini 4 semantic figure modules when figure_asset == "slide_png"
    sem_mods: list[tuple[float, float, float, float]] = []
    if figure_asset == "slide_png":
        import os as _os
        env_cache = _os.environ.get("SMARTCOURSE_FIGURE_MODULE_CACHE", "").strip()
        cache_root = Path(env_cache) if env_cache else Path("/root/fh2/smartcourse/film_qa_v2/figure_modules_cache")
        if not cache_root.is_dir():
            mac_fallback = Path("/Users/Apple/.gemini/antigravity/brain/64040cae-cae9-4162-b1d8-f1ee268c5864/scratch/all8_cache")
            if mac_fallback.is_dir():
                cache_root = mac_fallback
        short = "_".join(course_slug.split("_")[:2])
        full_slug = _ALL8_CACHE_SLUG_MAP.get(short, "")
        fm_file = cache_root / full_slug / "figure_modules.json"
        if full_slug and fm_file.is_file():
            try:
                fm_raw = json.loads(fm_file.read_text(encoding="utf-8"))
                page_m = fm_raw.get(str(page))
                if isinstance(page_m, dict):
                    for mlist in page_m.values():
                        if isinstance(mlist, list):
                            for m in mlist:
                                bb = m.get("bbox_norm")
                                if isinstance(bb, list) and len(bb) == 4 and bb[2] > 0.05 and bb[3] > 0.05:
                                    sem_mods.append((bb[0], bb[1], bb[0] + bb[2], bb[1] + bb[3]))
            except Exception:
                pass

    # If slide_png has significant uncovered ink or missed top API/text table outside CV panels,
    # keep full slide 100% bright with crisp hairline frame instead of dimming the explained table!
    top_missed: bool = bool(info.get("top_missed", False))
    usable_cv = cv_panels if (figure_asset != "slide_png" or (uncov_frac <= 0.12 and not top_missed)) else ()

    out: list[tuple[float, float, float, float] | None] = []
    for i, co in enumerate(callouts):
        co_txt = f"{co.get('badge', '')} {co.get('title', '')} {co.get('desc', '')}"
        if any(term in co_txt for term in _HOLISTIC_TERMS):
            out.append(None)
            continue

        # On dark-background single astrophysics/natural photos (e.g. Cygnus A), rough storyboard roi_norm
        # often clips diagonal jets or leaves 85% blank space -> keep full photo 100% bright with hairline frame!
        if is_dark_photo and figure_asset != "slide_png":
            out.append(None)
            continue

        roi = co.get("roi_norm")
        chosen: tuple[float, float, float, float] | None = None
        if isinstance(roi, list) and len(roi) == 4:
            rx0, ry0, rx1, ry1 = [clamp(float(v)) for v in roi]
            area = max(0.0, rx1 - rx0) * max(0.0, ry1 - ry0)
            if 0.04 <= area <= 0.72 and not _roi_straddles_empty_gutter([rx0, ry0, rx1, ry1], usable_cv):
                chosen = _snap_roi_to_gutter(img_path, (rx0, ry0, rx1, ry1))
        if chosen is None and len(usable_cv) >= 2:
            fxy = co.get("focus_xy")
            if isinstance(fxy, list) and len(fxy) == 2 and (abs(fxy[0] - 0.5) > 0.06 or abs(fxy[1] - 0.5) > 0.06):
                fx, fy = float(fxy[0]), float(fxy[1])
                chosen = min(
                    usable_cv,
                    key=lambda b: math.hypot(0.5 * (b[0] + b[2]) - fx, 0.5 * (b[1] + b[3]) - fy),
                )
            else:
                chosen = usable_cv[min(i, len(usable_cv) - 1)]
        elif chosen is None and len(sem_mods) >= 2:
            chosen = sem_mods[min(i, len(sem_mods) - 1)]
        out.append(chosen)

    if len(usable_cv) >= n and all(x is not None for x in out) and len(set(out)) < n:
        out = [usable_cv[i] for i in range(n)]
    return out
