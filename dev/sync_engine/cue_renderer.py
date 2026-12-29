"""Module 3: Universal 3-Stage Non-Cropping Progressive Reveal + 5+1 Visual Cue Engine.

Strictly implements the exact approved 5+1 visual cue choreography (100% universal, zero cropping,
zero red laser dots, zero thick clunky boxes, zero screen-crossing arrows/lines):

Stage 1 — Reveal Stage (0.25–0.35s):
  - Single-line text / code / table row: clean left-to-right feathered wipe (0.28s).
  - Formula blocks / figures / charts / groups: soft fade-in + subtle 8px upward float (0.32s).
  - Strict restraint: ZERO cues appear during reveal; cues only trigger >= reveal_end + 100ms.

Stage 2 — 5 Visual Cue Primitives (2 Outer + 3 Inner) + 1 Clean None State:
  Outer Layer (Non-Cropping Focus):
    1. Block-Level Soft Spotlight (`outer block`):
       * Activates only when slide has dense content (code block, table, figure, or >= 2 blocks).
       * Keeps active block (+14px pad, 20px Gaussian feather) at 100% brightness while softly dimming
         surrounding area by 28%-30% soft gray.
       * Stays 100% motionless while speaking through lines in the same block AND across short transition
         sentences (< 2.5s) within the same block (prevents lamp-flicker!).
       * Smoothly morphs over 0.40s (ease_in_out_sine) when moving to another block.
       * Smoothly fades dim to 0 (0.35s) during long clean transitions (>= 2.5s) or before/after explanations.
    2. Complex Figure / Flowchart Sequential Module Light-Up (`figure_module_lightup`):
       * Gently dims entire figure + slide by ~32% soft gray while lighting ONLY the active module
         at 100% original brightness (+10px pad, 14px Gaussian feather + whisper 1.5px rim glow).
       * Advancing Module 1 -> Module 2 -> Module 3 uses 0.38s smooth lamp cross-fade (Module 1's light
         softly dims down as Module 2 lights up cleanly, keeping connecting arrows visible).

  Inner Layer (Micro-Focus synchronized to speech):
    3. `multiply_highlight`: 0.28s left-to-right smooth translucent highlighter sweep (true multiply warm
       yellow/cyan on light bg keeping black text/digits 100% sharp; background-only cyan on dark bg),
       with 0.25s smooth fade-out of the previous line when advancing.
    4. `clean_underline` (Apple Pencil brush-stroke feel): 0.28s smooth progressive hand-drawn underline
       strictly 5-6px below real character ink bottom (gentle deterministic organic wave +-1.1px, tapered
       entry/exit width, subtle ink halo, never touches descenders or subscripts).
    5. `hairline_frame` (Apple Pencil organic 2px perimeter stroke): 0.32s progressive hand-drawn rounded
       2px hairline strictly 6px outside target content (ZERO solid fill, 100% text sharpness retained,
       smooth 0.25s fade-out).

  Clean State:
    +1 `none`: Zero inner cues during transition/framing sentences; short transitions (< 2.5s inside same
       block) keep outer spotlight rock-steady and fade only the inner cue; long transitions (>= 2.5s)
       or opening/closing transitions smoothly fade outer dim back to 0 (100% full-bright clean frame).

Stage 3 — Breathing Release (final 0.60s before slide end):
  - Smoothly fades both outer dim and inner highlights to 0 so the complete 100%-bright final slide breathes.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from dev.sync_engine.contracts import SlideRevealPlan, VisualCueSpec


def ease_out_cubic(u: float) -> float:
    x = 0.0 if u <= 0.0 else (1.0 if u >= 1.0 else float(u))
    return 1.0 - (1.0 - x) ** 3


def ease_in_out_sine(u: float) -> float:
    x = 0.0 if u <= 0.0 else (1.0 if u >= 1.0 else float(u))
    return 0.5 - 0.5 * math.cos(math.pi * x)


def norm_to_px_rect(bbox_norm: list[float], w: int, h: int, pad_px: int = 0) -> tuple[int, int, int, int]:
    bx, by, bw, bh = [float(v) for v in bbox_norm]
    x0 = max(0, min(w - 2, int(math.floor(bx * w)) - pad_px))
    y0 = max(0, min(h - 2, int(math.floor(by * h)) - pad_px))
    x1 = max(x0 + 2, min(w, int(math.ceil((bx + bw) * w)) + pad_px))
    y1 = max(y0 + 2, min(h, int(math.ceil((by + bh) * h)) + pad_px))
    return x0, y0, x1, y1


def estimate_ink_mask(img_rgb: np.ndarray, backdrop_rgb: np.ndarray | None = None) -> np.ndarray:
    """Return boolean mask of foreground text/line/figure ink pixels."""
    if backdrop_rgb is not None and backdrop_rgb.shape == img_rgb.shape:
        diff = np.max(np.abs(img_rgb.astype(np.int16) - backdrop_rgb.astype(np.int16)), axis=2)
        return diff > 22
    gray = 0.299 * img_rgb[:, :, 0] + 0.587 * img_rgb[:, :, 1] + 0.114 * img_rgb[:, :, 2]
    med = float(np.median(gray))
    return np.abs(gray - med) > 42.0


def find_ink_bottom_y(img_rgb: np.ndarray, rect: tuple[int, int, int, int], backdrop_rgb: np.ndarray | None = None) -> int:
    """Find true lowest foreground ink pixel row inside rect so underline sits strictly 5-6px below in whitespace."""
    x0, y0, x1, y1 = rect
    roi = img_rgb[y0:y1, x0:x1]
    bg_roi = backdrop_rgb[y0:y1, x0:x1] if (backdrop_rgb is not None and backdrop_rgb.shape == img_rgb.shape) else None
    ink = estimate_ink_mask(roi, bg_roi)
    row_counts = np.sum(ink, axis=1)
    # Use a fine threshold (0.3% of line width, min 2px) so single-letter descenders ('g','y','p','q') on wide lines are ALWAYS detected!
    active_rows = np.where(row_counts >= max(2, int(0.003 * (x1 - x0))))[0]
    if len(active_rows) > 0:
        return y0 + int(active_rows[-1])
    return y1


def find_clean_backref_arc(*args: Any, **kwargs: Any) -> None:
    """Deprecated crossing arcs permanently disabled (returns None)."""
    return None


# ---------------------------------------------------------------------------
# Stage 1: Clean Progressive Reveal Transitions (0.25-0.35s)
# ---------------------------------------------------------------------------


def blend_state_transition(
    prev_rgb: np.ndarray,
    next_rgb: np.ndarray,
    u: float,
    *,
    effect_type: str,
    effect_direction: str,
    bbox_norm: list[float],
    sprite_rgba: np.ndarray | None = None,
) -> np.ndarray:
    """Blend cumulative real-background state prev_rgb -> next_rgb:
    - wipe / text / code / table row: smooth left-to-right feathered wipe (0.28s)
    - fade / figure / formula / group: soft fade-in + subtle 8px upward float (0.32s)
    """
    eu = ease_out_cubic(u)
    if eu <= 0.001:
        return prev_rgb
    if eu >= 0.999:
        return next_rgb

    h, w = prev_rgb.shape[:2]
    if effect_type == "fly" and sprite_rgba is not None and sprite_rgba.shape[:2] == (h, w):
        dx, dy = 0, int(round(0.06 * h * (1.0 - eu)))
        if effect_direction == "l":
            dx, dy = -int(round(0.08 * w * (1.0 - eu))), 0
        elif effect_direction == "r":
            dx, dy = int(round(0.08 * w * (1.0 - eu))), 0
        elif effect_direction == "u":
            dx, dy = 0, -int(round(0.06 * h * (1.0 - eu)))
        shifted = np.zeros_like(sprite_rgba)
        sx0, sy0 = max(0, -dx), max(0, -dy)
        tx0, ty0 = max(0, dx), max(0, dy)
        cw, ch = w - abs(dx), h - abs(dy)
        if cw > 0 and ch > 0:
            shifted[ty0 : ty0 + ch, tx0 : tx0 + cw] = sprite_rgba[sy0 : sy0 + ch, sx0 : sx0 + cw]
        a = (shifted[:, :, 3:4].astype(np.float32) / 255.0) * eu
        out = prev_rgb.astype(np.float32) * (1.0 - a) + shifted[:, :, :3].astype(np.float32) * a
        return np.clip(out, 0, 255).astype(np.uint8)

    if effect_type in ("wipe", "split"):
        x0, y0, x1, y1 = norm_to_px_rect(bbox_norm, w, h, pad_px=8)
        feather = 22.0
        xx = np.arange(w, dtype=np.float32)[None, :]
        if effect_direction == "r":
            cut = x1 - (x1 - x0) * eu
            m_x = np.clip((xx - (cut - feather)) / feather, 0.0, 1.0)
        else:
            cut = x0 + (x1 - x0) * eu
            m_x = np.clip(((cut + feather) - xx) / feather, 0.0, 1.0)
        mask = np.zeros((h, w), dtype=np.float32)
        mask[y0:y1, :] = m_x
        m3 = mask[:, :, None]
        out = prev_rgb.astype(np.float32) * (1.0 - m3) + next_rgb.astype(np.float32) * m3
        return np.clip(out, 0, 255).astype(np.uint8)

    if effect_type in ("fade", "degraded_fade"):
        dy = int(round(8.0 * (1.0 - eu)))
        diff_mask = np.max(np.abs(next_rgb.astype(np.int16) - prev_rgb.astype(np.int16)), axis=2) > 10
        if dy > 0 and int(np.sum(diff_mask)) > 64:
            # Never float (`dy > 0`) when the changing area overlaps already-visible foreground text/edges in `prev_rgb`
            # (prevents vertical double-ghosting when a backdrop/container changes behind existing text!).
            g_prev = 0.299 * prev_rgb[:, :, 0].astype(np.float32) + 0.587 * prev_rgb[:, :, 1].astype(np.float32) + 0.114 * prev_rgb[:, :, 2].astype(np.float32)
            edge_prev = (np.abs(np.diff(g_prev, axis=1, prepend=g_prev[:, :1])) + np.abs(np.diff(g_prev, axis=0, prepend=g_prev[:1, :]))) > 38.0
            if int(np.sum(diff_mask & edge_prev)) < 120:
                out = prev_rgb.astype(np.float32).copy()
                src_y1 = h - dy
                m_sub = diff_mask[:src_y1, :]
                out_slice = out[dy:h, :]
                nxt_slice = next_rgb[:src_y1, :].astype(np.float32)
                out_slice[m_sub] = out_slice[m_sub] * (1.0 - eu) + nxt_slice[m_sub] * eu
                out[dy:h, :] = out_slice
                return np.clip(out, 0, 255).astype(np.uint8)

    out = prev_rgb.astype(np.float32) * (1.0 - eu) + next_rgb.astype(np.float32) * eu
    return np.clip(out, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# Stage 2 Outer Layer: Block Spotlight & Flowchart Sequential Module Light-Up
# ---------------------------------------------------------------------------


def _build_feathered_rect_mask(
    w: int,
    h: int,
    rect_px: tuple[float, float, float, float],
    *,
    pad_px: int = 14,
    blur_radius_half: int = 10,
    corner_radius_half: int = 8,
) -> np.ndarray:
    """Fast half-res Gaussian-feathered bright window mask in [0, 1]."""
    x0 = max(0, int(round(rect_px[0])) - pad_px)
    y0 = max(0, int(round(rect_px[1])) - pad_px)
    x1 = min(w, int(round(rect_px[2])) + pad_px)
    y1 = min(h, int(round(rect_px[3])) + pad_px)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return np.ones((h, w), dtype=np.float32)
    sw, sh = max(2, w // 2), max(2, h // 2)
    mask_im = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(mask_im).rounded_rectangle(
        [x0 // 2, y0 // 2, x1 // 2, y1 // 2],
        radius=corner_radius_half,
        fill=255,
    )
    mask_im = mask_im.filter(ImageFilter.GaussianBlur(radius=blur_radius_half)).resize((w, h), Image.BILINEAR)
    return np.array(mask_im, dtype=np.float32) / 255.0


def apply_outer_spotlight(
    frame_rgb: np.ndarray,
    rect_px: tuple[float, float, float, float],
    dim_strength: float,
    *,
    is_dark_theme: bool,
    secondary_rect_px: tuple[float, float, float, float] | None = None,
    secondary_weight: float = 0.0,
    is_module_lightup: bool = False,
    primary_is_mod: bool | None = None,
    secondary_is_mod: bool | None = None,
) -> np.ndarray:
    """Apply non-cropping soft spotlight or sequential flowchart module light-up."""
    if dim_strength <= 0.008:
        return frame_rgb
    h, w = frame_rgb.shape[:2]
    p_mod = is_module_lightup if primary_is_mod is None else bool(primary_is_mod)
    s_mod = is_module_lightup if secondary_is_mod is None else bool(secondary_is_mod)
    pad1, blur1, rad1 = (10, 7, 7) if p_mod else (14, 10, 8)
    m1 = _build_feathered_rect_mask(w, h, rect_px, pad_px=pad1, blur_radius_half=blur1, corner_radius_half=rad1)
    if secondary_rect_px is not None and secondary_weight > 0.005:
        w2 = max(0.0, min(1.0, float(secondary_weight)))
        pad2, blur2, rad2 = (10, 7, 7) if s_mod else (14, 10, 8)
        m2 = _build_feathered_rect_mask(w, h, secondary_rect_px, pad_px=pad2, blur_radius_half=blur2, corner_radius_half=rad2)
        bright = np.clip((1.0 - w2) * m1 + w2 * m2, 0.0, 1.0)[:, :, None]
    else:
        bright = m1[:, :, None]

    # Cap dim strictly inside [0, 0.36] so background & flowchart arrows stay clearly legible
    d = min(0.36, max(0.0, float(dim_strength)))
    factor = 1.0 - d * (1.0 - bright)
    out = np.clip(frame_rgb.astype(np.float32) * factor, 0, 255).astype(np.uint8)

    # Only draw subtle rim glow strictly around actual `figure_module_lightup` rect(s) — NEVER around non-module text blocks!
    if p_mod or (secondary_rect_px is not None and s_mod):
        rim_rgb = (78, 224, 255) if is_dark_theme else (42, 134, 232)
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        dr = ImageDraw.Draw(ov)
        env = min(1.0, d / 0.28)
        items: list[tuple[tuple[float, float, float, float], float]] = []
        if p_mod:
            items.append((rect_px, (1.0 - secondary_weight) if secondary_rect_px is not None else 1.0))
        if secondary_rect_px is not None and s_mod and secondary_weight > 0.05:
            items.append((secondary_rect_px, secondary_weight))
        for rpx, wt in items:
            a_rim = int(round(105 * env * wt))
            if a_rim < 12:
                continue
            # Keep rim padding symmetric (4-6px) while respecting nearby vertical divider lines and canvas edges
            pad_l = 4 if rpx[0] > 40 else 6
            rx0 = max(2, int(round(rpx[0])) - pad_l)
            ry0 = max(2, int(round(rpx[1])) - 5)
            rx1 = min(w - 2, int(round(rpx[2])) + 5)
            ry1 = min(h - 2, int(round(rpx[3])) + 5)
            if rx1 - rx0 >= 12 and ry1 - ry0 >= 12:
                dr.rounded_rectangle([rx0, ry0, rx1, ry1], radius=10, outline=(*rim_rgb, a_rim), width=2)
        ov_arr = np.array(ov, dtype=np.float32)
        aa = ov_arr[:, :, 3:4] / 255.0
        out = np.clip(out.astype(np.float32) * (1.0 - aa) + ov_arr[:, :, :3] * aa, 0, 255).astype(np.uint8)
    return out


# ---------------------------------------------------------------------------
# Stage 2 Inner Layer: Apple Pencil Brush-Stroke Helpers + 3 Clean Primitives
# ---------------------------------------------------------------------------


def _draw_apple_pencil_underline(
    frame_rgb: np.ndarray,
    x0: int,
    x1: int,
    uy: int,
    *,
    sw_u: float,
    env: float,
    is_dark_theme: bool,
    seed_val: int = 0,
) -> np.ndarray:
    """Draw a smooth hand-drawn Apple Pencil brush-stroke underline strictly below text ink.
    Features subtle natural sine/cubic organic wave (+-1.1px), tapered start/end pressure curve,
    and whisper-soft outer ink halo — zero jagged straight bars.
    """
    h, w = frame_rgb.shape[:2]
    span = max(8, x1 - x0)
    n_pts = max(18, min(90, span // 6))
    phase = (seed_val % 17) * 0.37

    pts: list[tuple[float, float]] = []
    for i in range(n_pts + 1):
        t = i / float(n_pts)
        if t > sw_u + 1e-4:
            break
        px = x0 + span * t
        # Subtle organic Apple Pencil curve: gentle downward smile (never bows up into descenders!) + soft wave
        arch = 0.55 * math.sin(math.pi * t)
        wave = 0.55 * math.sin(2.0 * math.pi * t * 1.15 + phase)
        py = min(float(h - 4), max(2.0, float(uy) + arch + wave))
        pts.append((px, py))

    if len(pts) < 2:
        return frame_rgb

    line_rgb = (64, 226, 255) if is_dark_theme else (28, 124, 228)
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)

    # Draw variable-pressure tapered brush segments (thin entry -> confident mid-stroke -> delicate tip!)
    total_segs = len(pts) - 1
    for i in range(total_segs):
        t_mid = (i + 0.5) / float(max(1, n_pts))
        # Natural Apple Pencil pressure envelope: tapers gracefully at start & tip
        pressure = math.sin(math.pi * min(1.0, max(0.05, t_mid))) ** 0.35
        # Soft feathering at the moving drawing tip during progressive entry
        tip_taper = min(1.0, max(0.25, (sw_u - t_mid) * 8.0)) if sw_u < 0.99 else 1.0
        core_w = max(2, int(round(3.4 * pressure * (0.75 + 0.25 * tip_taper))))
        halo_w = core_w + 3
        a_halo = int(round(env * 58 * tip_taper))
        a_core = int(round(env * 228 * tip_taper))
        p0, p1 = pts[i], pts[i + 1]
        dr.line([p0, p1], fill=(*line_rgb, a_halo), width=halo_w, joint="curve")
        dr.line([p0, p1], fill=(*line_rgb, a_core), width=core_w, joint="curve")

    # Tiny smooth round caps at stroke start & active tip
    for cap_pt, cap_r, cap_a in (
        (pts[0], 1.3, int(round(env * 190))),
        (pts[-1], 1.5, int(round(env * 215))),
    ):
        dr.ellipse(
            [cap_pt[0] - cap_r, cap_pt[1] - cap_r, cap_pt[0] + cap_r, cap_pt[1] + cap_r],
            fill=(*line_rgb, cap_a),
        )

    ov_arr = np.array(ov, dtype=np.float32)
    aa = ov_arr[:, :, 3:4] / 255.0
    blended = frame_rgb.astype(np.float32) * (1.0 - aa) + ov_arr[:, :, :3] * aa
    return np.clip(blended, 0, 255).astype(np.uint8)


def _draw_apple_pencil_hairline_frame(
    frame_rgb: np.ndarray,
    rect: tuple[int, int, int, int],
    *,
    sw_u: float,
    env: float,
    is_dark_theme: bool,
    seed_val: int = 0,
) -> np.ndarray:
    """Draw a 2px organic Apple Pencil rounded perimeter stroke strictly OUTSIDE target content.
    - Progressively traces smoothly around the perimeter over ~0.32s (like hand-framing on an iPad).
    - ZERO solid fill inside -> 100.0% of text/diagram pixels inside remain completely untouched!
    - Subtle +-0.9px organic edge softness so it reads as human lecturer guidance, not a stiff box.
    """
    h, w = frame_rgb.shape[:2]
    x0 = max(4, rect[0] - 6)
    y0 = max(4, rect[1] - 6)
    x1 = min(w - 5, rect[2] + 6)
    y1 = min(h - 5, rect[3] + 6)
    rw, rh = x1 - x0, y1 - y0
    if rw < 14 or rh < 14:
        return frame_rgb

    rad = float(min(14, max(6, min(rw, rh) // 5)))
    phase = (seed_val % 19) * 0.41

    # Sample smooth rounded-rectangle closed perimeter clockwise starting top-left
    raw_pts: list[tuple[float, float]] = []

    def _add_line(ax: float, ay: float, bx: float, by: float, steps: int) -> None:
        for k in range(steps):
            u = k / float(steps)
            raw_pts.append((ax + (bx - ax) * u, ay + (by - ay) * u))

    def _add_arc(cx: float, cy: float, r: float, a0: float, a1: float, steps: int = 7) -> None:
        for k in range(steps):
            u = k / float(steps)
            ang = a0 + (a1 - a0) * u
            raw_pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))

    s_h = max(10, min(32, rw // 14))
    s_v = max(8, min(24, rh // 14))
    _add_line(x0 + rad, y0, x1 - rad, y0, s_h)
    _add_arc(x1 - rad, y0 + rad, rad, -math.pi / 2, 0.0, 7)
    _add_line(x1, y0 + rad, x1, y1 - rad, s_v)
    _add_arc(x1 - rad, y1 - rad, rad, 0.0, math.pi / 2, 7)
    _add_line(x1 - rad, y1, x0 + rad, y1, s_h)
    _add_arc(x0 + rad, y1 - rad, rad, math.pi / 2, math.pi, 7)
    _add_line(x0, y1 - rad, x0, y0 + rad, s_v)
    _add_arc(x0 + rad, y0 + rad, rad, math.pi, 1.5 * math.pi, 7)
    # Natural tiny closing overlap (+2% past start like a real pen stroke)
    raw_pts.append((x0 + rad + min(6.0, rw * 0.03), y0 + 0.6))

    # Apply subtle organic hand-drawn micro-wave (+-0.85px outward/inward)
    cx_m, cy_m = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    n_tot = len(raw_pts)
    pts: list[tuple[float, float]] = []
    for i, (px, py) in enumerate(raw_pts):
        t = i / float(max(1, n_tot - 1))
        wob = 0.85 * math.sin(2.0 * math.pi * t * 3.0 + phase)
        dx, dy = px - cx_m, py - cy_m
        dist = math.hypot(dx, dy) + 1e-6
        pts.append((px + wob * (dx / dist), py + wob * (dy / dist)))

    # Progressively trace perimeter up to sw_u
    draw_n = max(2, min(len(pts), int(math.ceil(sw_u * len(pts)))))
    active_pts = pts[:draw_n]
    if len(active_pts) < 2:
        return frame_rgb

    stroke_rgb = (72, 222, 255) if is_dark_theme else (34, 126, 232)
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)

    for i in range(len(active_pts) - 1):
        t_pos = i / float(max(1, len(pts) - 1))
        # Taper softly at very start & very end of pen stroke
        pressure = 0.72 + 0.28 * math.sin(math.pi * min(1.0, max(0.02, t_pos)))
        a_halo = int(round(env * 42 * pressure))
        a_core = int(round(env * 212 * pressure))
        p0, p1 = active_pts[i], active_pts[i + 1]
        dr.line([p0, p1], fill=(*stroke_rgb, a_halo), width=4, joint="curve")
        dr.line([p0, p1], fill=(*stroke_rgb, a_core), width=2, joint="curve")

    ov_arr = np.array(ov, dtype=np.float32)
    aa = ov_arr[:, :, 3:4] / 255.0
    blended = frame_rgb.astype(np.float32) * (1.0 - aa) + ov_arr[:, :, :3] * aa
    return np.clip(blended, 0, 255).astype(np.uint8)


def apply_visual_cue(
    frame_rgb: np.ndarray,
    cue: VisualCueSpec,
    progress_u: float,
    *,
    is_dark_theme: bool,
    backdrop_rgb: np.ndarray | None = None,
    fade_alpha: float | None = None,
    sweep_frac: float | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Apply clean inner micro-focus primitives (ZERO stiff boxes, ZERO red laser dots, ZERO arcs):
    1. multiply_highlight: 0.28s left-to-right smooth translucent highlighter sweep (true multiply on light bg).
    2. clean_underline: 0.28s Apple Pencil hand-drawn underline strictly 5-6px below real ink bottom.
    3. hairline_frame: 0.32s Apple Pencil 2px organic perimeter stroke strictly outside content (zero fill).
    4. figure_module_lightup: handled cleanly by Outer Layer lamp spotlight (no messy ink overlay on top!).
    """
    u = max(0.0, min(1.0, float(progress_u)))
    if fade_alpha is not None:
        env = max(0.0, min(1.0, float(fade_alpha)))
    else:
        if u <= 0.01:
            return frame_rgb, {"applied": False}
        env = ease_out_cubic(u / 0.14) if u < 0.14 else (ease_out_cubic((1.0 - u) / 0.16) if u > 0.84 else 1.0)
    if env <= 0.015:
        return frame_rgb, {"applied": False}

    sw_u = ease_out_cubic(min(1.0, float(sweep_frac))) if sweep_frac is not None else ease_out_cubic(min(1.0, u / 0.24))
    h, w = frame_rgb.shape[:2]

    eff_prim = cue.primitive
    if eff_prim == "figure_module_lightup":
        # Sequential module light-up is executed cleanly by the outer lamp mask (+ subtle whisper rim)
        return frame_rgb, {"applied": True, "primitive": "figure_module_lightup", "downgraded_arc": False}

    if eff_prim == "clean_underline" and float(cue.target_bbox_norm[3]) > 0.115:
        eff_prim = "multiply_highlight"
    if eff_prim == "hairline_frame" and float(cue.target_bbox_norm[2]) < 0.085 and float(cue.target_bbox_norm[3]) < 0.085:
        # Avoid cramped nested hairline frames around tiny 2-4 char diagram labels inside thick borders
        eff_prim = "multiply_highlight"
    if eff_prim in ("soft_focus_zoom", "outer_frame_and_backref"):
        if float(cue.target_bbox_norm[3]) <= 0.22:
            eff_prim = "multiply_highlight"
        else:
            return frame_rgb, {
                "applied": True,
                "primitive": "outer_spotlight_only",
                "downgraded_arc": (cue.primitive == "outer_frame_and_backref"),
            }

    rect = norm_to_px_rect(cue.target_bbox_norm, w, h, pad_px=max(2, min(6, int(cue.pad_px))))
    x0, y0, x1, y1 = rect
    info: dict[str, Any] = {"applied": True, "primitive": eff_prim, "rect": list(rect), "downgraded_arc": False}
    seed_val = sum(ord(ch) for ch in str(cue.cue_id))

    if eff_prim == "clean_underline":
        ink_bot = find_ink_bottom_y(frame_rgb, (x0, y0, x1, y1), backdrop_rgb)
        full_ink = estimate_ink_mask(frame_rgb, backdrop_rgb)
        best_uy = min(h - 6, ink_bot + 6)
        best_hits = 10**9
        for cand_y in range(min(h - 6, ink_bot + 5), min(h - 4, ink_bot + 10)):
            hits = int(np.sum(full_ink[max(0, cand_y - 1) : min(h, cand_y + 2), x0:x1]))
            if hits < best_hits:
                best_hits = hits
                best_uy = cand_y
                if hits == 0:
                    break
        # If no clean whitespace corridor exists below the text (e.g. a vertical arrow shaft sits directly
        # underneath the label), fall back cleanly to multiply_highlight instead of crossing through it!
        if best_hits > max(6, int(0.08 * max(1, x1 - x0))):
            eff_prim = "multiply_highlight"
            info["primitive"] = eff_prim
        else:
            out = _draw_apple_pencil_underline(
                frame_rgb,
                x0,
                x1,
                best_uy,
                sw_u=sw_u,
                env=env,
                is_dark_theme=is_dark_theme,
                seed_val=seed_val,
            )
            info["underline_y"] = best_uy
            return out, info

    if eff_prim == "hairline_frame":
        tight_rect = norm_to_px_rect(cue.target_bbox_norm, w, h, pad_px=0)
        # Keep perimeter frame inside safe margins so it never cuts across near-edge bottom lines!
        h_fr, w_fr = frame_rgb.shape[:2]
        if tight_rect[3] >= h_fr - 8:
            eff_prim = "multiply_highlight"
            info["primitive"] = eff_prim
        else:
            out = _draw_apple_pencil_hairline_frame(
                frame_rgb,
                tight_rect,
                sw_u=sw_u,
                env=env,
                is_dark_theme=is_dark_theme,
                seed_val=seed_val,
            )
            return out, info

    if eff_prim == "safe_bar":
        out = frame_rgb.copy()
        sweep_x1 = x0 + max(2, int(round((x1 - x0) * sw_u)))
        roi = out[y0:y1, x0:sweep_x1].astype(np.float32)
        strength = 0.28 * env
        if not is_dark_theme:
            tint = np.array((255, 238, 165), dtype=np.float32) / 255.0
            out[y0:y1, x0:sweep_x1] = np.clip(roi * (1.0 - strength + strength * tint[None, None, :]), 0, 255).astype(np.uint8)
        else:
            lum = 0.299 * roi[:, :, 0] + 0.587 * roi[:, :, 1] + 0.114 * roi[:, :, 2]
            bg_w = np.clip((75.0 - lum) / 55.0, 0.0, 1.0)[:, :, None]
            plate = np.array((56, 185, 235), dtype=np.float32)[None, None, :]
            a = strength * 0.45 * bg_w
            out[y0:y1, x0:sweep_x1] = np.clip(roi * (1.0 - a) + plate * a, 0, 255).astype(np.uint8)
        return out, info

    # Default: multiply_highlight — pure rounded left-to-right highlighter sweep (supports single OR multi-region targets!)
    out = frame_rgb.copy()
    sub_boxes = cue.target_bboxes_norm if (cue.target_bboxes_norm and len(cue.target_bboxes_norm) >= 2) else None
    rects_to_draw = (
        [norm_to_px_rect(bb, w, h, pad_px=max(0, min(3, int(cue.pad_px) - 2))) for bb in sub_boxes]
        if sub_boxes
        else [rect]
    )
    for rx0_i, ry0_i, rx1_i, ry1_i in rects_to_draw:
        sweep_x1 = rx0_i + max(2, int(round((rx1_i - rx0_i) * sw_u)))
        rw = sweep_x1 - rx0_i
        rh = ry1_i - ry0_i
        if rw < 2 or rh < 2:
            continue

        hm = Image.new("L", (rw, rh), 0)
        ImageDraw.Draw(hm).rounded_rectangle([0, 0, rw - 1, rh - 1], radius=min(6, rh // 3), fill=255)
        hm_f = (np.array(hm, dtype=np.float32) / 255.0)[:, :, None]

        roi = out[ry0_i:ry1_i, rx0_i:sweep_x1].astype(np.float32)
        strength = min(0.68, max(0.36, float(cue.opacity))) * env * hm_f

        if not is_dark_theme:
            tint_rgb = (182, 236, 252) if cue.backref_step_id else (255, 230, 122)
            tint = np.array(tint_rgb, dtype=np.float32) / 255.0
            mult = roi * (1.0 - strength + strength * tint[None, None, :])
            out[ry0_i:ry1_i, rx0_i:sweep_x1] = np.clip(mult, 0, 255).astype(np.uint8)
        else:
            lum = 0.299 * roi[:, :, 0] + 0.587 * roi[:, :, 1] + 0.114 * roi[:, :, 2]
            bg_w = np.clip((88.0 - lum) / 62.0, 0.0, 1.0)[:, :, None]
            plate = np.array((48, 178, 232), dtype=np.float32)[None, None, :]
            a = strength * 0.72 * bg_w
            out[ry0_i:ry1_i, rx0_i:sweep_x1] = np.clip(roi * (1.0 - a) + plate * a, 0, 255).astype(np.uint8)

    return out, info


# ---------------------------------------------------------------------------
# Full 3-Stage Timeline Compositor (Reveal -> Outer Sessions/Light-Up + Inner -> Breathing Release)
# ---------------------------------------------------------------------------


def _outer_rect_px(
    cue: VisualCueSpec,
    w: int,
    h: int,
    plan: SlideRevealPlan | None = None,
) -> tuple[float, float, float, float]:
    """Resolve outer spotlight rect with 3 universal invariants:
    1. HARD INVARIANT: The outer bright window MUST ALWAYS contain `cue.target_bbox_norm`.
    2. ADJACENT FIGURE ANTI-BLEED: A non-module text spotlight never bleeds across a separate figure panel.
    3. DISCONNECTED PARAGRAPH CLUSTER: If a non-table/non-code/non-figure multi-shape step has an oversized
       union outer_block covering separate regions (e.g. right column + bottom takeaway box), focus tightly
       on the connected sub-element cluster around `cue.target_bbox_norm`.
    """
    tx0, ty0, tx1, ty1 = norm_to_px_rect(cue.target_bbox_norm, w, h, pad_px=4)
    if cue.primitive == "figure_module_lightup":
        # Expand figure module spotlight cleanly to include any adjacent small external text label
        # (e.g. "Red-tailed Hawk" / "Carolina Wren" sitting directly to the left of a split diagram!)
        rx0, ry0, rx1, ry1 = float(tx0), float(ty0), float(tx1), float(ty1)
        if plan is not None:
            m_h = max(1.0, ry1 - ry0)
            for st in plan.steps:
                if st.kind != "text_block":
                    continue
                for se in st.sub_elements:
                    sx0, sy0, sx1, sy1 = norm_to_px_rect(se.bbox_norm, w, h, pad_px=2)
                    sw_p, sh_p = sx1 - sx0, sy1 - sy0
                    if sw_p > int(0.18 * w) or sh_p > int(0.22 * h):
                        continue
                    scy = 0.5 * (sy0 + sy1)
                    # Label vertically centered inside this module band and horizontally immediately adjacent (<= 10% width gap)
                    h_gap_left = rx0 - sx1
                    h_gap_right = sx0 - rx1
                    if (ry0 - 0.04 * m_h) <= scy <= (ry1 + 0.04 * m_h):
                        if -12 <= h_gap_left <= int(0.10 * w):
                            rx0 = min(rx0, float(sx0))
                            ry0 = min(ry0, float(sy0))
                            ry1 = max(ry1, float(sy1))
                        elif -12 <= h_gap_right <= int(0.10 * w):
                            rx1 = max(rx1, float(sx1))
                            ry0 = min(ry0, float(sy0))
                            ry1 = max(ry1, float(sy1))
        return float(rx0), float(ry0), float(rx1), float(ry1)

    rx0, ry0, rx1, ry1 = float(tx0), float(ty0), float(tx1), float(ty1)
    if cue.outer_block_bbox_norm and len(cue.outer_block_bbox_norm) == 4 and cue.outer_block_bbox_norm[2] > 0.02:
        ox0, oy0, ox1, oy1 = norm_to_px_rect(cue.outer_block_bbox_norm, w, h, pad_px=0)
        tcx, tcy = 0.5 * (tx0 + tx1), 0.5 * (ty0 + ty1)
        if (ox0 - 18) <= tcx <= (ox1 + 18) and (oy0 - 18) <= tcy <= (oy1 + 18):
            rx0, ry0, rx1, ry1 = float(min(ox0, tx0)), float(min(oy0, ty0)), float(max(ox1, tx1)), float(max(oy1, ty1))

    if plan is not None:
        # 2. Disconnected multi-shape loose-paragraph cluster tightening
        step_obj = next((st for st in plan.steps if st.step_id == cue.target_step_id), None)
        step_kind = step_obj.kind if step_obj is not None else "textbox"
        if step_kind not in ("table", "code_block", "figure", "group") and (ry1 - ry0) > 0.45 * h and (ty1 - ty0) < 0.14 * h:
            pool = (step_obj.sub_elements if step_obj is not None else plan.state0_sub_elements) or []
            cluster = [[tx0, ty0, tx1, ty1]]
            changed = True
            while changed:
                changed = False
                cy0 = min(b[1] for b in cluster)
                cy1 = max(b[3] for b in cluster)
                cx0 = min(b[0] for b in cluster)
                cx1 = max(b[2] for b in cluster)
                for se in pool:
                    if se.kind == "figure_module":
                        continue
                    sx0, sy0, sx1, sy1 = norm_to_px_rect(se.bbox_norm, w, h, pad_px=4)
                    if [sx0, sy0, sx1, sy1] in cluster:
                        continue
                    v_gap = max(sy0 - cy1, cy0 - sy1, 0)
                    h_ov = min(sx1, cx1) - max(sx0, cx0)
                    if v_gap <= int(0.068 * h) and h_ov >= -int(0.08 * w):
                        cluster.append([sx0, sy0, sx1, sy1])
                        changed = True
            rx0 = float(min(b[0] for b in cluster))
            ry0 = float(min(b[1] for b in cluster))
            rx1 = float(max(b[2] for b in cluster))
            ry1 = float(max(b[3] for b in cluster))

        # 3. Adjacent figure anti-bleed: clip text spotlight at boundary of any separate figure block
        fig_rects: list[tuple[int, int, int, int]] = []
        for se in list(plan.state0_sub_elements) + [s for st in plan.steps for s in st.sub_elements]:
            if se.kind == "figure_module" and se.outer_block_bbox_norm and len(se.outer_block_bbox_norm) == 4:
                fr = norm_to_px_rect(se.outer_block_bbox_norm, w, h, pad_px=0)
                if fr not in fig_rects:
                    fig_rects.append(fr)
        for fc in (plan.figure_crops or []):
            fb = fc.get("bbox_norm")
            if isinstance(fb, list) and len(fb) == 4 and fb[2] > 0.05 and fb[3] > 0.05:
                fr = norm_to_px_rect(fb, w, h, pad_px=0)
                if fr not in fig_rects:
                    fig_rects.append(fr)
        t_area = max(1.0, float((tx1 - tx0) * (ty1 - ty0)))
        for fx0, fy0, fx1, fy1 in fig_rects:
            # Overlap between target itself and figure
            ix = max(0, min(tx1, fx1) - max(tx0, fx0))
            iy = max(0, min(ty1, fy1) - max(ty0, fy0))
            if (ix * iy) / t_area >= 0.25:
                continue  # target genuinely belongs inside this figure
            # Trim outer rect if it bleeds horizontally across the separate figure (leave >= 26px feather clearance!)
            if min(ry1, fy1) - max(ry0, fy0) > 20:
                if rx0 < fx1 + 26 and tx1 > fx1 + 20 and rx0 < tx0 - 6:
                    rx0 = max(rx0, float(min(tx0 - 4, fx1 + 26)))
                if rx1 > fx0 - 26 and tx0 < fx0 - 20 and rx1 > tx1 + 6:
                    rx1 = min(rx1, float(max(tx1 + 4, fx0 - 26)))

    # Re-enforce hard invariant: always contain target_bbox_norm (clipped inside canvas)
    rx0 = min(rx0, float(tx0)) if (rx0 > tx1 - 16) else rx0
    rx1 = max(rx1, float(tx1)) if (rx1 < tx0 + 16) else rx1
    return float(rx0), float(ry0), float(rx1), float(ry1)


def render_slide_timeline_frames(
    plan: SlideRevealPlan,
    reveal_schedule: list[dict[str, Any]],
    cues: list[VisualCueSpec],
    total_dur_s: float,
    *,
    fps: int = 24,
) -> tuple[list[np.ndarray], dict[str, np.ndarray], dict[str, Any]]:
    """Render full 24fps 3-stage slide video:
    Stage 1: Clean 0.25-0.35s reveal (zero cues during reveal).
    Stage 2:
      - Outer spotlight sessions:
          * Same block across short transition (< 2.5s): outer spotlight stays 100% ROCK-STEADY (zero lamp flicker!).
          * Adjacent block switch (gap <= 1.2s): 0.40s smooth morph (or 0.38s lamp cross-fade for figure_module_lightup!).
          * Long clean transition (>= 2.5s same block, or > 1.2s across blocks) or no-cue opening/closing:
            smoothly fades outer dim to 0 (0.35s) so screen is 100% clean full-bright!
      - Inner dynamic micro-focus (0.28s multiply sweep / 0.28s Apple Pencil underline / 0.32s Apple Pencil hairline).
    Stage 3: Smooth 0.60s breathing release back to 100% full-bright complete final slide.
    """
    state_imgs: dict[int, np.ndarray] = {0: np.array(Image.open(plan.state0_png).convert("RGB"), dtype=np.uint8)}
    sprites: dict[int, np.ndarray | None] = {}
    for st in plan.steps:
        state_imgs[st.step_index] = np.array(Image.open(st.state_png_path).convert("RGB"), dtype=np.uint8)
        if st.sprite_rgba_path and Path(st.sprite_rgba_path).is_file():
            sprites[st.step_index] = np.array(Image.open(st.sprite_rgba_path).convert("RGBA"), dtype=np.uint8)
        else:
            sprites[st.step_index] = None

    ordered_sched = sorted(reveal_schedule, key=lambda r: (float(r["reveal_start_s"]), int(r["step_index"])))
    ordered_cues = sorted(cues, key=lambda c: float(c.start_s))
    nf = max(1, int(round(max(0.5, float(total_dur_s)) * fps)))
    backdrop_rgb = state_imgs[0]
    h_img, w_img = backdrop_rgb.shape[:2]

    # Stage 3 breathing release window: final 0.60s smoothly returns to 100% full-bright clean slide
    release_dur_s = min(0.65, max(0.35, total_dur_s * 0.12))
    release_start_s = max(0.5, total_dur_s - release_dur_s)

    # Precompute ink density of each cumulative state so outer spotlight activates ONLY on genuinely populated slides
    # (NEVER dims sparse 3-4 line title cover slides!).
    step_kinds = {st.step_index: st.kind for st in plan.steps}
    has_s0_dense = len(plan.state0_sub_elements) >= 5 or any(se.kind == "figure_module" for se in plan.state0_sub_elements)
    state_is_dense: dict[int, bool] = {}
    for idx, img in state_imgs.items():
        if idx == 0:
            state_is_dense[idx] = has_s0_dense
        else:
            any_dense_kind = any(step_kinds.get(k) in ("code_block", "table", "figure", "group") for k in range(1, idx + 1))
            ink_frac = float(np.mean(np.max(np.abs(img.astype(np.int16) - backdrop_rgb.astype(np.int16)), axis=2) > 16))
            # Count distinct outer blocks visible so far (sparse 1-column cover slides stay full-bright!)
            vis_blocks = {
                (st.sub_elements[0].outer_block_id if st.sub_elements else st.step_id)
                for st in plan.steps
                if st.step_index <= idx
            }
            state_is_dense[idx] = any_dense_kind or has_s0_dense or (ink_frac >= 0.068) or (len(vis_blocks) >= 2 and ink_frac >= 0.032)

    def _tighten_rect_to_visible_ink(
        rect_px: tuple[float, float, float, float],
        cur_img: np.ndarray,
        is_mod: bool,
        min_keep_px: tuple[float, float, float, float] | None = None,
    ) -> tuple[float, float, float, float]:
        """Clip outer spotlight window to visible foreground ink while ALWAYS preserving `min_keep_px`
        AND expanding cleanly to include any enclosing white/bordered box frame (e.g. code box right border!).
        """
        if is_mod:
            return rect_px
        rx0 = max(0, int(math.floor(rect_px[0])))
        ry0 = max(0, int(math.floor(rect_px[1])))
        rx1 = min(w_img, int(math.ceil(rect_px[2])))
        ry1 = min(h_img, int(math.ceil(rect_px[3])))
        if rx1 - rx0 < 24 or ry1 - ry0 < 24:
            return rect_px
        # Also peek slightly wider (+110px horizontally, +24px vertically) ONLY to catch an enclosing framed code/card box border!
        ex0 = max(0, rx0 - 24)
        ey0 = max(0, ry0 - 20)
        ex1 = min(w_img, rx1 + 110)
        ey1 = min(h_img, ry1 + 24)
        roi = cur_img[ry0:ry1, rx0:rx1]
        ink = estimate_ink_mask(roi, None)
        ys, xs = np.where(ink)
        if len(xs) < 40:
            return rect_px
        tx0 = float(rx0 + int(xs.min()))
        ty0 = float(ry0 + int(ys.min()))
        tx1 = float(rx0 + int(xs.max()) + 1)
        ty1 = float(ry0 + int(ys.max()) + 1)
        # Expand right edge cleanly to catch an enclosing framed code/card box right border (even when a header
        # bullet above sits slightly further left than the box's left border!).
        ex1_wide = min(w_img, max(ex1, int(tx1) + 150))
        if ex1_wide > int(tx1) + 6 and (ty1 - ty0) >= 80:
            sub_r = cur_img[int(ty0) : int(ty1), int(tx1) : ex1_wide]
            dark_r = (0.299 * sub_r[:, :, 0] + 0.587 * sub_r[:, :, 1] + 0.114 * sub_r[:, :, 2]) < 95.0
            col_cov = np.mean(dark_r, axis=0)
            border_cols = np.where(col_cov >= 0.42)[0]
            if len(border_cols) > 0:
                tx1 = max(tx1, float(int(tx1) + int(border_cols[-1]) + 6))
        # Bottom border scan strictly gated by `has_left_border` AND bounded to <= 36px below `ty1`
        # (never scans +160px down into an unrelated window or widget below!).
        has_left_border = False
        if (ty1 - ty0) >= 80:
            sub_l = cur_img[int(ty0) : int(ty1), ex0 : min(w_img, int(tx0) + 12)]
            if sub_l.size > 0:
                dark_l = (0.299 * sub_l[:, :, 0] + 0.587 * sub_l[:, :, 1] + 0.114 * sub_l[:, :, 2]) < 95.0
                has_left_border = bool(np.any(np.mean(dark_l, axis=0) >= 0.45))
        ey_bot = min(h_img, int(ty1) + 36)
        if has_left_border and ey_bot > int(ty1) + 4 and (tx1 - tx0) >= 120:
            sub_b = cur_img[int(ty1) : ey_bot, int(tx0) : int(tx1)]
            dark_b = (0.299 * sub_b[:, :, 0] + 0.587 * sub_b[:, :, 1] + 0.114 * sub_b[:, :, 2]) < 95.0
            row_cov = np.mean(dark_b, axis=1)
            border_rows = np.where(row_cov >= 0.55)[0]
            if len(border_rows) > 0:
                ty1 = max(ty1, float(int(ty1) + int(border_rows[0]) + 4))
        if min_keep_px is not None:
            tx0 = min(tx0, min_keep_px[0])
            ty0 = min(ty0, min_keep_px[1])
            tx1 = max(tx1, min_keep_px[2])
            ty1 = max(ty1, min_keep_px[3])
        return (tx0, ty0, tx1, ty1)

    step_idx_by_id = {st.step_id: st.step_index for st in plan.steps}
    step_reveal_end = {int(r["step_index"]): max(float(r["reveal_start_s"]) + 0.08, float(r["reveal_end_s"])) for r in ordered_sched}
    first_dense_t: float | None = 0.0 if state_is_dense.get(0, False) else None
    if first_dense_t is None:
        for s_idx in sorted(step_reveal_end.keys()):
            if state_is_dense.get(s_idx, False):
                first_dense_t = step_reveal_end[s_idx]
                break

    # Coupled live-simulation slide detector: on native animation slides where >= 3 click steps simultaneously update
    # BOTH top text bullets AND a live interactive simulation canvas below (step delta height > 0.35), outer dimming
    # would dim the live animation canvas while it plays! Keep the entire slide full-bright and rely on crisp inner cues!
    is_coupled_live_sim = (
        bool(plan.has_native_timing)
        and (not any(c.primitive == "figure_module_lightup" for c in ordered_cues))
        and sum(1 for st in plan.steps if float(st.bbox_norm[3]) >= 0.35 and len(st.text) >= 15) >= 3
    )

    # Group outer cues into contiguous spotlight SESSIONS respecting short vs long transition gaps:
    # - Skip non-module cues that finished BEFORE `first_dense_t` (prevents spawning spotlight on a stale pre-dense cue!)
    # - Same block with gap < 2.5s -> keep spotlight rock-steady (ZERO flicker during short transition!)
    # - Different block (or module -> module) with gap <= 2.45s or adjacent sentence -> stay in same session & morph / lamp-crossfade smoothly!
    # - Longer gap -> end current session (smooth 0.35s fade-out to 100% clean full-bright!) & start a fresh session later!
    sessions: list[list[dict[str, Any]]] = []
    for c in ([] if is_coupled_live_sim else ordered_cues):
        is_mod = c.primitive == "figure_module_lightup"
        bid = f"mod_{c.cue_id}" if is_mod else (c.outer_block_id or c.target_step_id or c.cue_id)
        rect = _outer_rect_px(c, w_img, h_img, plan)
        area_frac = ((rect[2] - rect[0]) * (rect[3] - rect[1])) / float(max(1, w_img * h_img))
        if (not is_mod) and area_frac > 0.78:
            continue
        c_start = float(c.start_s)
        c_end = min(release_start_s, float(c.end_s))
        if c_end <= c_start + 0.05:
            continue
        if (not is_mod) and (first_dense_t is None or c_end <= first_dense_t + 0.08):
            continue

        raw_tr = tuple(float(v) for v in norm_to_px_rect(c.target_bbox_norm, w_img, h_img, pad_px=4))
        clamped_tr = (
            max(rect[0], raw_tr[0]),
            max(rect[1], raw_tr[1]),
            min(rect[2], raw_tr[2]),
            min(rect[3], raw_tr[3]),
        )
        # Compute TRUE `reveal_end_s` across BOTH `c.target_step_id` AND any step revealed in this same sentence
        # (including adjacent external labels like `Carolina Wren` or `Hostetler and Holling 2000` inside `rect`!)
        c_rev_end = float(step_reveal_end.get(step_idx_by_id.get(c.target_step_id, 0), 0.0))
        c_rev_start = 1e9
        for r_sc in ordered_sched:
            r_sidx = int(r_sc["step_index"])
            r_re = float(step_reveal_end.get(r_sidx, 0.0))
            r_rs = float(r_sc["reveal_start_s"])
            if int(r_sc.get("sentence_idx", -99)) == int(c.sentence_idx):
                c_rev_end = max(c_rev_end, r_re)
                c_rev_start = min(c_rev_start, r_rs)
            else:
                # Also guard if a step overlapping `rect` finishes revealing right near `c_start`
                rb = norm_to_px_rect(list(r_sc.get("bbox_norm", [0, 0, 0, 0])), w_img, h_img, pad_px=4)
                ix = max(0.0, min(rect[2], float(rb[2])) - max(rect[0], float(rb[0])))
                iy = max(0.0, min(rect[3], float(rb[3])) - max(rect[1], float(rb[1])))
                if ix * iy > 100.0 and r_rs <= c_start + 0.25 and r_re <= c_end:
                    c_rev_end = max(c_rev_end, r_re)
                    c_rev_start = min(c_rev_start, r_rs)
        if c_rev_end > 0.05:
            c_start = max(c_start, c_rev_end + 0.10)
            if c_end <= c_start + 0.05:
                continue
        item = {
            "block_id": bid,
            "rect": rect,
            "target_rect": clamped_tr if (clamped_tr[2] > clamped_tr[0] + 8 and clamped_tr[3] > clamped_tr[1] + 8) else rect,
            "start_s": c_start,
            "end_s": c_end,
            "reveal_end_s": c_rev_end,
            "reveal_start_s": c_rev_start if c_rev_start < 1e8 else 0.0,
            "is_mod": is_mod,
            "parent_fig_id": c.outer_block_id if is_mod else "",
            "sentence_idx": int(c.sentence_idx),
        }
        if not sessions:
            sessions.append([item])
            continue

        cur_sess = sessions[-1]
        prev_it = cur_sess[-1]
        gap = c_start - prev_it["end_s"]
        is_adjacent_sent = (item["sentence_idx"] <= prev_it["sentence_idx"] + 1) and (gap < 3.0)
        # Only stay stationary in prev_it when the new cue's target actually sits INSIDE prev_it["rect"]!
        # If a later reveal step grew the block (e.g. P(A|B) below Let A/B/C) or moved to a separate sub-box,
        # append to cur_sess so the spotlight smoothly morphs to frame the new target!
        tr = item["target_rect"]
        pr_box = prev_it["rect"]
        target_inside_prev = (
            (pr_box[0] - 12) <= tr[0]
            and tr[2] <= (pr_box[2] + 12)
            and (pr_box[1] - 12) <= tr[1]
            and tr[3] <= (pr_box[3] + 12)
        )

        # Keep consecutive spotlighted sentences in the SAME continuous session across short reveal transitions
        # (prevents jarring full-screen dim->white->dim flashes!). Stage-1 post-reveal restraint is enforced inside
        # `_outer_spotlight_state` via `nxt_ready = b_nxt["reveal_end_s"] + 0.10` so the incoming block NEVER
        # illuminates or draws its rim before finishing its reveal!
        # Also NEVER merge an upcoming newly-revealed bullet (`item["reveal_end_s"] > prev_it["end_s"]`) into
        # `prev_it["target_rect"]`, which would pre-illuminate blank air reserved for the unrevealed bullet!
        is_future_reveal = item["reveal_end_s"] > prev_it["end_s"] + 0.05
        if (
            (not is_mod)
            and (not prev_it["is_mod"])
            and (not is_future_reveal)
            and prev_it["block_id"] == bid
            and target_inside_prev
            and (gap < 2.5 or is_adjacent_sent)
        ):
            # Same outer block across a short transition (< 2.5s) or adjacent sentence: keep outer spotlight 100% steady!
            prev_it["end_s"] = max(prev_it["end_s"], c_end)
            pr = prev_it["target_rect"]
            prev_it["target_rect"] = (min(pr[0], tr[0]), min(pr[1], tr[1]), max(pr[2], tr[2]), max(pr[3], tr[3]))
        elif is_mod and prev_it["is_mod"] and prev_it["parent_fig_id"] == item["parent_fig_id"] and (gap < 2.5 or is_adjacent_sent):
            # Same complex diagram across a short transition (< 2.5s) or adjacent sentence: lamp cross-fade cleanly!
            cur_sess.append(item)
        elif gap <= 2.45 or is_adjacent_sent:
            # Consecutive cued sentences or brief cross-block move (< 2.45s): stay in same session & morph smoothly (ZERO mid-slide white flash!)
            cur_sess.append(item)
        else:
            # Long clean transition sentence (>= 2.5s): release previous session to 100% full-bright and start new session!
            sessions.append([item])

    outer_block_count = sum(len(s) for s in sessions)

    def _outer_spotlight_state(
        t_s: float,
        done_idx: int,
    ) -> tuple[tuple[float, float, float, float], float, tuple[float, float, float, float] | None, float, bool, bool, tuple[float, float, float, float], tuple[float, float, float, float] | None] | None:
        if not sessions or t_s >= total_dur_s - 0.02:
            return None

        fade_in_s = 0.34
        fade_out_s = 0.36
        for sess in sessions:
            s_is_mod = any(b["is_mod"] for b in sess)
            if (not s_is_mod) and (first_dense_t is None or not state_is_dense.get(done_idx, False)):
                continue
            # Avoid jarring single-cue late dim flash on a tiny diagram node when earlier cues on this slide were all full-bright!
            if (
                (not s_is_mod)
                and first_dense_t is not None
                and ordered_cues
                and first_dense_t > float(ordered_cues[0].start_s) + 2.0
                and len(sess) == 1
            ):
                r_only = sess[0]["rect"]
                only_area = ((r_only[2] - r_only[0]) * (r_only[3] - r_only[1])) / float(max(1, w_img * h_img))
                if only_area < 0.12:
                    continue
            s_start = max(sess[0]["start_s"], first_dense_t) if (not s_is_mod and first_dense_t is not None) else sess[0]["start_s"]
            s_end = min(release_start_s, sess[-1]["end_s"])
            fade_in_s = 0.28
            fade_out_s = 0.24
            # Ensure session fade-out NEVER overlaps the start of the next session!
            next_sess_start = total_dur_s
            for s_other in sessions:
                if s_other is sess:
                    continue
                so_st = max(s_other[0]["start_s"], first_dense_t) if (not any(b["is_mod"] for b in s_other) and first_dense_t is not None) else s_other[0]["start_s"]
                if so_st > s_end - 0.05:
                    next_sess_start = min(next_sess_start, so_st)
            eff_fade_out_s = min(fade_out_s, max(0.08, next_sess_start - s_end - 0.02))
            if t_s < s_start - 0.01 or t_s > min(total_dur_s - 0.02, s_end + max(eff_fade_out_s, release_dur_s)):
                continue

            target_dim = 0.33 if s_is_mod else (0.30 if plan.is_dark_theme else 0.28)
            if t_s >= release_start_s:
                dim = target_dim * (1.0 - ease_in_out_sine((t_s - release_start_s) / max(0.1, release_dur_s)))
            elif t_s > s_end:
                if t_s >= s_end + eff_fade_out_s:
                    continue
                dim = target_dim * (1.0 - ease_in_out_sine((t_s - s_end) / max(0.05, eff_fade_out_s)))
            elif t_s < s_start + fade_in_s:
                dim = target_dim * ease_out_cubic((t_s - s_start) / fade_in_s)
            else:
                dim = target_dim
            if dim <= 0.01:
                continue

            active_rect = sess[0]["rect"]
            active_tgt = sess[0]["target_rect"]
            sec_rect: tuple[float, float, float, float] | None = None
            sec_tgt: tuple[float, float, float, float] | None = None
            sec_w = 0.0
            p_is_mod = sess[0]["is_mod"]
            s_is_mod_cur = False

            for bi in range(len(sess)):
                b_cur = sess[bi]
                active_rect = b_cur["rect"]
                active_tgt = b_cur["target_rect"]
                p_is_mod = b_cur["is_mod"]
                if bi + 1 < len(sess):
                    b_nxt = sess[bi + 1]
                    trans_s = 0.34 if (b_cur["is_mod"] or b_nxt["is_mod"]) else 0.36
                    # HARD STAGE-1 GUARD: NEVER begin illuminating or drawing the rim for `b_nxt` before
                    # `b_nxt["reveal_end_s"] + 0.10`! Always wait until `b_nxt` has finished revealing!
                    nxt_ready = max(float(b_nxt.get("reveal_end_s", 0.0)) + 0.10, b_cur["start_s"] + 0.10) if float(b_nxt.get("reveal_end_s", 0.0)) > 0.05 else (b_nxt["start_s"] - trans_s)
                    t_m0 = max(b_cur["start_s"], min(b_cur["end_s"], b_nxt["start_s"] - trans_s), nxt_ready)
                    t_m1 = max(t_m0 + 0.16, min(b_nxt["end_s"] - 0.10, t_m0 + trans_s))
                    if t_s < t_m0:
                        break
                    if t_m0 <= t_s <= t_m1:
                        u_m = ease_in_out_sine((t_s - t_m0) / max(0.05, t_m1 - t_m0))
                        if b_cur["is_mod"] or b_nxt["is_mod"]:
                            # Cross-fade cleanly preserving each side's OWN is_mod flag (never draws module rim on text!)
                            active_rect = b_cur["rect"]
                            active_tgt = b_cur["target_rect"]
                            p_is_mod = b_cur["is_mod"]
                            sec_rect = b_nxt["rect"]
                            sec_tgt = b_nxt["target_rect"]
                            s_is_mod_cur = b_nxt["is_mod"]
                            sec_w = u_m
                        else:
                            r0, r1 = b_cur["rect"], b_nxt["rect"]
                            t0r, t1r = b_cur["target_rect"], b_nxt["target_rect"]
                            active_rect = tuple(r0[k] * (1.0 - u_m) + r1[k] * u_m for k in range(4))  # type: ignore[assignment]
                            active_tgt = tuple(t0r[k] * (1.0 - u_m) + t1r[k] * u_m for k in range(4))  # type: ignore[assignment]
                        break
            return active_rect, dim, sec_rect, sec_w, p_is_mod, s_is_mod_cur, active_tgt, sec_tgt
        return None

    frames: list[np.ndarray] = []
    base_frames: list[np.ndarray] = []
    unique_count = 0
    prev_sig: tuple[Any, ...] | None = None
    prev_frame: np.ndarray | None = None
    prev_base: np.ndarray | None = None
    cue_runtime_events: list[dict[str, Any]] = []
    cue_logged: set[str] = set()

    for fi in range(nf):
        t_s = fi / float(max(1, fps))

        # 1. Reveal Stage
        done_idx = 0
        active_tr: tuple[int, int, float, dict[str, Any]] | None = None
        for r in ordered_sched:
            t0 = float(r["reveal_start_s"])
            t1 = max(t0 + 0.08, float(r["reveal_end_s"]))
            s_idx = int(r["step_index"])
            if fi >= nf - 2 or t_s >= t1:
                done_idx = max(done_idx, s_idx)
            elif t_s >= t0:
                u_q = max(1, min(18, int(round(18.0 * (t_s - t0) / (t1 - t0)))))
                active_tr = (done_idx, s_idx, u_q / 18.0, r)
                break

        # 2. Outer Layer (Block spotlight / Flowchart sequential module light-up)
        out_st = _outer_spotlight_state(t_s, done_idx)
        if out_st is not None:
            r1, dm, r2, w2, p_m, s_m, _, _ = out_st
            out_sig: Any = (
                tuple(int(round(v / 3.0)) for v in r1),
                int(round(dm * 40.0)),
                tuple(int(round(v / 3.0)) for v in r2) if r2 is not None else None,
                int(round(w2 * 20.0)),
                p_m,
                s_m,
            )
        else:
            out_sig = None

        # 3. Inner Layer (0.28s multiply sweep / 0.28s Apple Pencil underline / 0.32s Apple Pencil hairline)
        active_inners: list[tuple[VisualCueSpec, float, float]] = []
        revealing_sid = str(active_tr[3].get("step_id", "")) if active_tr is not None else ""
        if t_s < total_dur_s - 0.05:
            fade_out_s = 0.25
            for c in ordered_cues:
                if c.primitive == "figure_module_lightup":
                    continue  # handled cleanly by Outer Layer lamp spotlight!
                c_end_eff = min(c.end_s, release_start_s + 0.10)
                if not (c.start_s <= t_s <= c_end_eff + fade_out_s):
                    continue
                if active_tr is not None:
                    if c.target_step_id == revealing_sid or t_s <= c_end_eff:
                        continue
                sweep_dur = 0.32 if c.primitive == "hairline_frame" else 0.28
                sw_f = min(1.0, max(0.0, (t_s - c.start_s) / sweep_dur))
                if t_s > c_end_eff:
                    fa = 1.0 - ease_out_cubic((t_s - c_end_eff) / fade_out_s)
                elif t_s >= release_start_s:
                    fa = 1.0 - ease_in_out_sine((t_s - release_start_s) / max(0.1, release_dur_s))
                else:
                    fa = min(1.0, (t_s - c.start_s) / 0.08)
                if fa > 0.02:
                    active_inners.append((c, round(fa * 16.0) / 16.0, round(sw_f * 16.0) / 16.0))

        inner_sig = tuple((c.cue_id, fa, sw_f) for c, fa, sw_f in active_inners)
        sig = (
            done_idx,
            (active_tr[0], active_tr[1], round(active_tr[2], 3)) if active_tr else None,
            out_sig,
            inner_sig,
        )
        if sig == prev_sig and prev_frame is not None and prev_base is not None:
            frames.append(prev_frame)
            base_frames.append(prev_base)
            continue

        # Render Base Layer
        if active_tr is not None:
            prev_i, nxt_i, u_val, r_meta = active_tr
            base_fr = blend_state_transition(
                state_imgs.get(prev_i, backdrop_rgb),
                state_imgs.get(nxt_i, state_imgs.get(prev_i, backdrop_rgb)),
                u_val,
                effect_type=str(r_meta.get("effect_type", "fade")),
                effect_direction=str(r_meta.get("effect_direction", "")),
                bbox_norm=list(r_meta.get("bbox_norm", [0, 0, 1, 1])),
                sprite_rgba=sprites.get(nxt_i),
            )
        else:
            base_fr = state_imgs.get(done_idx, backdrop_rgb)

        # Render Outer Spotlight / Sequential Module Light-Up Layer (preserving spoken target & enclosing box borders!)
        if out_st is not None:
            r1_tight = _tighten_rect_to_visible_ink(out_st[0], base_fr, out_st[4], min_keep_px=out_st[6])
            r2_tight = _tighten_rect_to_visible_ink(out_st[2], base_fr, out_st[5], min_keep_px=out_st[7]) if out_st[2] is not None else None
            fr_out = apply_outer_spotlight(
                base_fr,
                r1_tight,
                out_st[1],
                is_dark_theme=plan.is_dark_theme,
                secondary_rect_px=r2_tight,
                secondary_weight=out_st[3],
                primary_is_mod=out_st[4],
                secondary_is_mod=out_st[5],
            )
        else:
            fr_out = base_fr

        # Render Inner Dynamic Highlight / Apple Pencil Stroke Layer
        for c_obj, fa, sw_f in active_inners:
            fr_out, c_info = apply_visual_cue(
                fr_out,
                c_obj,
                0.5,
                is_dark_theme=plan.is_dark_theme,
                backdrop_rgb=backdrop_rgb,
                fade_alpha=fa,
                sweep_frac=sw_f,
            )
            if c_obj.cue_id not in cue_logged and sw_f >= 0.85:
                cue_logged.add(c_obj.cue_id)
                cue_runtime_events.append({"cue_id": c_obj.cue_id, **c_info})

        frames.append(fr_out)
        base_frames.append(base_fr)
        prev_sig = sig
        prev_frame = fr_out
        prev_base = base_fr
        unique_count += 1

    # Capture audit keyframes
    keyframes: dict[str, np.ndarray] = {
        "start": frames[min(len(frames) - 1, max(0, int(round(0.08 * fps))))],
        "mid": frames[len(frames) // 2],
        "end": frames[-1],
        "base_final": state_imgs.get(max(state_imgs.keys()), backdrop_rgb),
    }
    for c in ordered_cues:
        c_end_eff = min(c.end_s, release_start_s)
        t_peak = min(c_end_eff, max(c.start_s + 0.34, 0.5 * (c.start_s + c_end_eff)))
        f_idx = min(len(frames) - 1, max(0, int(round(t_peak * fps))))
        s_idx = min(len(frames) - 1, max(0, int(round(c.start_s * fps))))
        keyframes[f"cue_{c.cue_id}"] = frames[f_idx]
        keyframes[f"cue_base_{c.cue_id}"] = base_frames[f_idx]
        keyframes[f"cue_start_base_{c.cue_id}"] = base_frames[s_idx]

    stats = {
        "total_frames": len(frames),
        "unique_frames": unique_count,
        "cue_runtime_events": cue_runtime_events,
        "outer_block_count": outer_block_count,
        "outer_session_count": len(sessions),
    }
    return frames, keyframes, stats
