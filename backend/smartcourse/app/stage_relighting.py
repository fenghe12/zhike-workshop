"""Cross-Room Ambient Relighting & Dynamic Smart-Screen Rim/Bounce Compositor.

Pure CPU/NumPy/OpenCV physically motivated relighting for 3-layer composited
full-body lecturers:
  1) Room ambient exposure + color temperature matching (skin-hue protected).
  2) Dynamic left-facing rim light & soft directional bounce driven by the
     real-time color & luminance of the smart screen edge facing the lecturer
     (temporally EMA-smoothed to eliminate frame-to-frame flicker).
  3) Subtle vertical studio key-to-floor falloff and soft screen reflection on
     the auditorium wood floor.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple
import cv2
import numpy as np


def _estimate_skin_mask(bgr: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Soft skin-probability mask in [0, 1] using YCrCb bounds (protects face hue)."""
    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
    y, cr, cb = ycrcb[:, :, 0], ycrcb[:, :, 1], ycrcb[:, :, 2]
    raw = ((y > 60) & (cr >= 132) & (cr <= 176) & (cb >= 76) & (cb <= 128) & (alpha > 0.5)).astype(np.float32)
    return cv2.GaussianBlur(raw, (0, 0), sigmaX=7.0, sigmaY=7.0)


def sample_screen_edge_color(screen_bgr: np.ndarray, edge_fraction: float = 0.24) -> Tuple[np.ndarray, float]:
    """Sample mean BGR color and normalized luminance [0, 1] of the screen side facing the lecturer."""
    h, w = screen_bgr.shape[:2]
    x0 = max(0, int(round(w * (1.0 - edge_fraction))))
    strip = screen_bgr[:, x0:, :].astype(np.float32)
    # Emphasize luminous pixels (the actual glowing graphics/text on dark themes)
    lum = 0.114 * strip[:, :, 0] + 0.587 * strip[:, :, 1] + 0.299 * strip[:, :, 2]
    weights = np.power(np.clip(lum / 255.0, 0.05, 1.0), 1.35)
    wsum = float(np.sum(weights)) + 1e-6
    mean_bgr = np.array([
        float(np.sum(strip[:, :, c] * weights)) / wsum for c in range(3)
    ], dtype=np.float32)
    mean_lum = float(np.mean(lum)) / 255.0
    return mean_bgr, mean_lum


def relight_lecturer_foreground(
    fg_bgr: np.ndarray,
    alpha: np.ndarray,
    *,
    room_ambient_bgr: np.ndarray,
    room_exposure: float = 0.92,
    screen_edge_bgr: np.ndarray,
    screen_luminance: float = 0.5,
    screen_side: str = "left",
    rim_strength: float = 0.42,
    bounce_strength: float = 0.22,
    key_top_boost: float = 0.06,
) -> np.ndarray:
    """Apply room ambient matching + dynamic screen-side rim light & bounce to matted lecturer."""
    h, w = fg_bgr.shape[:2]
    fg_f = fg_bgr.astype(np.float32)
    skin = _estimate_skin_mask(fg_bgr, alpha)

    # 1. Room ambient color temperature & exposure matching (gentler on skin to preserve natural complexion)
    # Normalize ambient tint around neutral gray so we shift color cast without destroying brightness
    amb_mean = max(1.0, float(np.mean(room_ambient_bgr)))
    amb_tint = np.clip(room_ambient_bgr / amb_mean, 0.84, 1.18)  # BGR ratio
    # Vertical ceiling-to-floor falloff (slight warm overhead key on head/shoulders, grounded trousers)
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    vert_gain = 1.0 + key_top_boost * (1.0 - 2.0 * yy)

    # Blend ambient tint strongly on clothes (0.60), softly on skin (0.22)
    tint_w = (0.60 * (1.0 - skin) + 0.22 * skin)[:, :, None]
    exp_w = (room_exposure * (1.0 - 0.35 * skin) + 1.0 * (0.35 * skin))[:, :, None]
    relight = fg_f * exp_w * vert_gain[:, :, None] * ((1.0 - tint_w) + tint_w * amb_tint[None, None, :])

    # 2. Screen-side rim light + soft directional bounce (computed purely from smooth alpha silhouette)
    al_soft = cv2.GaussianBlur(alpha.astype(np.float32), (0, 0), sigmaX=5.0, sigmaY=5.0)
    gx = cv2.Sobel(al_soft, cv2.CV_32F, 1, 0, ksize=5)
    # Positive gx => left silhouette edge (facing screen on left); negative gx => right silhouette edge
    facing_edge = np.clip(gx if screen_side == "left" else -gx, 0.0, None)
    peak_g = float(np.percentile(facing_edge, 99.5)) + 1e-5
    rim_mask = np.clip(facing_edge / peak_g, 0.0, 1.0)
    # Restrict rim to foreground interior & soften along silhouette
    rim_mask = cv2.GaussianBlur(rim_mask, (0, 0), sigmaX=4.5, sigmaY=4.5) * np.clip(alpha, 0.0, 1.0)
    # Taper rim off near shoes/floor so ankles stay grounded
    foot_taper = np.ones((h, 1), dtype=np.float32)
    y_t0, y_t1 = int(h * 0.78), int(h * 0.94)
    if y_t1 > y_t0:
        foot_taper[y_t0:y_t1, 0] = np.linspace(1.0, 0.15, y_t1 - y_t0, dtype=np.float32)
        foot_taper[y_t1:, 0] = 0.15
    rim_mask = rim_mask * foot_taper

    # Broad soft directional bounce decaying across horizontal distance from facing silhouette
    nz_y, nz_x = np.where(alpha > 0.35)
    bounce_mask = np.zeros((h, w), dtype=np.float32)
    if len(nz_x) > 50:
        x_min, x_max = int(nz_x.min()), int(nz_x.max())
        bw = max(20.0, float(x_max - x_min))
        xx = np.arange(w, dtype=np.float32)[None, :]
        if screen_side == "left":
            rel = np.clip((xx - x_min) / (0.48 * bw), 0.0, 1.0)
        else:
            rel = np.clip((x_max - xx) / (0.48 * bw), 0.0, 1.0)
        horiz_falloff = np.power(1.0 - rel, 2.2)
        bounce_mask = horiz_falloff * np.clip(alpha, 0.0, 1.0) * foot_taper

    # Construct vivid yet realistic screen bounce color (keep saturation clear on dark cyan/blue screens)
    scr_norm = screen_edge_bgr / max(1.0, float(np.max(screen_edge_bgr)))
    # Boost luminous glow color slightly above raw dark-card mean so rim light reads clearly like LED panel spill
    glow_bgr = np.clip(scr_norm * (165.0 + 75.0 * np.clip(screen_luminance, 0.15, 1.0)), 30.0, 255.0)
    # Screen additive-screen blend (screen blending prevents harsh clipping on white shirts)
    skin_damp = (1.0 - 0.42 * skin)[:, :, None]
    eff_rim = (rim_mask[:, :, None] * rim_strength) * skin_damp
    eff_bounce = (bounce_mask[:, :, None] * bounce_strength) * skin_damp

    # Soft screen-blend for rim + diffuse tint for bounce
    glow3 = glow_bgr[None, None, :]
    relight_screen = 255.0 - (255.0 - relight) * (1.0 - eff_rim * (glow3 / 255.0))
    relight = relight_screen * (1.0 - eff_bounce) + (relight_screen * 0.72 + glow3 * 0.36) * eff_bounce

    return np.clip(relight, 0.0, 255.0).astype(np.uint8)


def add_floor_screen_reflection(
    canvas_bgr: np.ndarray,
    screen_bgr: np.ndarray,
    screen_rect: Tuple[int, int, int, int],
    floor_y: int = 860,
    opacity: float = 0.14,
) -> np.ndarray:
    """Project a subtle blurred inverted reflection of the lower screen onto polished auditorium wood floor."""
    H, W = canvas_bgr.shape[:2]
    sx, sy, sw, sh = [int(v) for v in screen_rect]
    refl_h = min(H - floor_y, 175)
    if refl_h <= 10 or sw <= 10:
        return canvas_bgr
    # Take bottom 35% of screen, flip vertically, blur heavily
    bot = screen_bgr[int(screen_bgr.shape[0] * 0.65) :, :, :]
    refl = cv2.flip(cv2.resize(bot, (sw, refl_h), interpolation=cv2.INTER_AREA), 0)
    refl = cv2.GaussianBlur(refl, (0, 0), sigmaX=18.0, sigmaY=12.0).astype(np.float32)

    # Vertical fade from floor top to bottom + horizontal soft edge feather
    vy = np.linspace(1.0, 0.0, refl_h, dtype=np.float32)[:, None] ** 1.6
    hx = np.ones((1, sw), dtype=np.float32)
    fe = min(60, sw // 6)
    hx[0, :fe] = np.linspace(0.0, 1.0, fe)
    hx[0, -fe:] = np.linspace(1.0, 0.0, fe)
    wmap = (vy * hx * opacity)[:, :, None]

    out = canvas_bgr.copy()
    x0, x1 = max(0, sx), min(W, sx + sw)
    y0, y1 = max(0, floor_y), min(H, floor_y + refl_h)
    if x1 > x0 and y1 > y0:
        roi = out[y0:y1, x0:x1].astype(np.float32)
        sub_r = refl[y0 - floor_y : y1 - floor_y, x0 - sx : x1 - sx]
        sub_w = wmap[y0 - floor_y : y1 - floor_y, x0 - sx : x1 - sx]
        # Screen-style soft floor sheen
        out[y0:y1, x0:x1] = np.clip(roi * (1.0 - sub_w * 0.35) + sub_r * sub_w, 0.0, 255.0).astype(np.uint8)
    return out
