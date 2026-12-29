"""2x-supersampled visual cue rendering engine for SmartCourse teaching synchronization prototype."""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_CANDIDATES = [
    "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_qwen4_live_20261227/assets_bundle/assets/fonts/STHeiti-Medium.ttc",
    "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_qwen4_live_20261227/assets_bundle/assets/fonts/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

_FONT_CACHE: dict[tuple[int, int], ImageFont.FreeTypeFont] = {}


def get_font(size: int, index: int = 0) -> ImageFont.FreeTypeFont:
    key = (size, index)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    for fp in FONT_CANDIDATES:
        if Path(fp).is_file():
            try:
                f = ImageFont.truetype(fp, size=size, index=index)
                _FONT_CACHE[key] = f
                return f
            except Exception:
                try:
                    f = ImageFont.truetype(fp, size=size, index=0)
                    _FONT_CACHE[key] = f
                    return f
                except Exception:
                    continue
    return ImageFont.load_default()


# --- Easing & interpolation ---

def clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else float(x))


def ease_out_cubic(t: float) -> float:
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out_sine(t: float) -> float:
    t = clamp01(t)
    return 0.5 - 0.5 * math.cos(math.pi * t)


def ease_out_back(t: float, s: float = 1.15) -> float:
    t = clamp01(t)
    u = t - 1.0
    return 1.0 + u * u * ((s + 1.0) * u + s)


def window_alpha(t: float, t0: float, t1: float, fade_in: float = 0.28, fade_out: float = 0.30) -> float:
    if t < t0 or t > t1 + fade_out:
        return 0.0
    if t < t0 + fade_in:
        return ease_out_cubic((t - t0) / max(1e-4, fade_in))
    if t > t1:
        return 1.0 - ease_out_cubic((t - t1) / max(1e-4, fade_out))
    return 1.0


def lerp(a: float, b: float, u: float) -> float:
    return a + (b - a) * u


def lerp_rect(r0: Sequence[float], r1: Sequence[float], u: float) -> tuple[float, float, float, float]:
    return (
        lerp(r0[0], r1[0], u),
        lerp(r0[1], r1[1], u),
        lerp(r0[2], r1[2], u),
        lerp(r0[3], r1[3], u),
    )


# --- Automatic slide palette ---

@dataclass(frozen=True)
class SlidePalette:
    is_dark: bool
    primary_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    backdrop_bgr: tuple[int, int, int]
    glass_bg_rgba: tuple[int, int, int, int]
    glass_text_rgb: tuple[int, int, int]


def detect_slide_palette(slide_bgr: np.ndarray) -> SlidePalette:
    """Detect light/dark slide theme from outer border & global luminance."""
    h, w = slide_bgr.shape[:2]
    border = np.concatenate([
        slide_bgr[: max(4, h // 16), :, :].reshape(-1, 3),
        slide_bgr[-max(4, h // 16) :, :, :].reshape(-1, 3),
        slide_bgr[:, : max(4, w // 16), :].reshape(-1, 3),
        slide_bgr[:, -max(4, w // 16) :, :].reshape(-1, 3),
    ], axis=0)
    border_luma = float(np.mean(border[:, 2] * 0.299 + border[:, 1] * 0.587 + border[:, 0] * 0.114))
    is_dark = border_luma < 95.0
    if is_dark:
        return SlidePalette(
            is_dark=True,
            primary_rgb=(56, 189, 248),     # Bright sky cyan
            accent_rgb=(251, 191, 36),      # Soft warm gold
            backdrop_bgr=(14, 11, 8),       # Deep obsidian
            glass_bg_rgba=(15, 23, 42, 224),
            glass_text_rgb=(241, 245, 249),
        )
    # Subtle matching light backdrop from border median
    med_bgr = tuple(int(v) for v in np.median(border, axis=0))
    return SlidePalette(
        is_dark=False,
        primary_rgb=(29, 78, 216),          # Deep academic cobalt
        accent_rgb=(234, 88, 12),           # Warm amber-orange
        backdrop_bgr=(
            max(18, min(245, int(med_bgr[0] * 0.94))),
            max(18, min(245, int(med_bgr[1] * 0.94))),
            max(18, min(245, int(med_bgr[2] * 0.94))),
        ),
        glass_bg_rgba=(255, 255, 255, 236),
        glass_text_rgb=(15, 23, 42),
    )


# --- Camera projection (slide space -> 1920x1080 canvas) ---

@dataclass
class CameraTransform:
    slide_w: int
    slide_h: int
    out_w: int = 1920
    out_h: int = 1080
    stage_top: int = 6
    stage_bottom: int = 992
    cx: float = 0.0
    cy: float = 0.0
    zoom: float = 1.0
    base_scale: float = 1.0

    def __post_init__(self) -> None:
        stage_h = max(100, self.stage_bottom - self.stage_top)
        self.base_scale = min(self.out_w / float(self.slide_w), stage_h / float(self.slide_h))
        if self.cx == 0.0 and self.cy == 0.0:
            self.cx = self.slide_w * 0.5
            self.cy = self.slide_h * 0.5

    @property
    def scale(self) -> float:
        return self.base_scale * self.zoom

    @property
    def stage_cy(self) -> float:
        return (self.stage_top + self.stage_bottom) * 0.5

    def pt(self, x: float, y: float) -> tuple[float, float]:
        s = self.scale
        return (
            (x - self.cx) * s + self.out_w * 0.5,
            (y - self.cy) * s + self.stage_cy,
        )

    def rect(self, r: Sequence[float]) -> tuple[float, float, float, float]:
        x0, y0 = self.pt(r[0], r[1])
        x1, y1 = self.pt(r[2], r[3])
        return (x0, y0, x1, y1)

    def render_base(self, slide_bgr: np.ndarray, backdrop_bgr: tuple[int, int, int]) -> np.ndarray:
        s = self.scale
        tx = self.out_w * 0.5 - self.cx * s
        ty = self.stage_cy - self.cy * s
        M = np.array([[s, 0.0, tx], [0.0, s, ty]], dtype=np.float32)
        canvas = np.full((self.out_h, self.out_w, 3), backdrop_bgr, dtype=np.uint8)
        warped = cv2.warpAffine(
            slide_bgr, M, (self.out_w, self.out_h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=backdrop_bgr,
        )
        # Keep slide strictly inside [stage_top, stage_bottom] so bottom subtitle band stays 100% clean
        sx0, sy0, sx1, sy1 = self.rect((0, 0, self.slide_w, self.slide_h))
        ix0, iy0 = max(0, int(round(sx0))), max(self.stage_top, int(round(sy0)))
        ix1, iy1 = min(self.out_w, int(round(sx1))), min(self.stage_bottom, int(round(sy1)))
        canvas[iy0:iy1, ix0:ix1] = warped[iy0:iy1, ix0:ix1]
        return canvas


# --- 2x Supersampled RGBA patch compositing ---

def composite_rgba_patch(canvas_bgr: np.ndarray, patch_rgba: Image.Image, dst_x: int, dst_y: int, dst_w: int, dst_h: int) -> None:
    """Downsample 2x RGBA PIL patch with LANCZOS and alpha-blend cleanly onto canvas_bgr."""
    if dst_w <= 0 or dst_h <= 0:
        return
    if patch_rgba.size != (dst_w, dst_h):
        patch_rgba = patch_rgba.resize((dst_w, dst_h), Image.Resampling.LANCZOS)
    arr = np.asarray(patch_rgba, dtype=np.uint8)
    H, W = canvas_bgr.shape[:2]
    x0, y0 = max(0, dst_x), max(0, dst_y)
    x1, y1 = min(W, dst_x + dst_w), min(H, dst_y + dst_h)
    if x1 <= x0 or y1 <= y0:
        return
    sub = arr[y0 - dst_y : y1 - dst_y, x0 - dst_x : x1 - dst_x]
    alpha = sub[:, :, 3:4].astype(np.float32) / 255.0
    fg_bgr = sub[:, :, 2::-1].astype(np.float32)
    bg_bgr = canvas_bgr[y0:y1, x0:x1].astype(np.float32)
    canvas_bgr[y0:y1, x0:x1] = np.clip(fg_bgr * alpha + bg_bgr * (1.0 - alpha), 0, 255).astype(np.uint8)


def _rounded_rect_pts(x0: float, y0: float, x1: float, y1: float, rad: float) -> tuple[int, int, int, int, int]:
    return (int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1)), int(round(rad)))


# --- Cue 1: Spotlight + soft feathered dimming + glowing border ---

def draw_spotlight(
    canvas_bgr: np.ndarray,
    focus_items: Sequence[tuple[Sequence[float], float, tuple[int, int, int] | None]],
    dim_strength: float = 0.40,
    feather_px: int = 28,
    pad: int = 12,
    radius: int = 14,
    border_width: float = 2.6,
) -> None:
    """
    focus_items: list of (canvas_rect, brightness_weight_0_to_1, border_rgb_or_None).
    Areas outside focus_items are softly dimmed by dim_strength.
    """
    if not focus_items or dim_strength <= 0.001:
        return
    H, W = canvas_bgr.shape[:2]
    # Build lighting mask at 1/2 resolution for super smooth & fast Gaussian feathering
    mh, mw = H // 2, W // 2
    light = np.zeros((mh, mw), dtype=np.float32)
    for rect, weight, _ in focus_items:
        if weight <= 0.001:
            continue
        x0 = max(0, int(round((rect[0] - pad) / 2.0)))
        y0 = max(0, int(round((rect[1] - pad) / 2.0)))
        x1 = min(mw, int(round((rect[2] + pad) / 2.0)))
        y1 = min(mh, int(round((rect[3] + pad) / 2.0)))
        if x1 > x0 and y1 > y0:
            tmp = np.zeros((mh, mw), dtype=np.float32)
            # Draw rounded mask via PIL at half-res
            im_m = Image.new("L", (mw, mh), 0)
            dr = ImageDraw.Draw(im_m)
            dr.rounded_rectangle((x0, y0, x1, y1), radius=max(2, radius // 2), fill=int(round(255 * clamp01(weight))))
            tmp = np.asarray(im_m, dtype=np.float32) / 255.0
            light = np.maximum(light, tmp)

    k = max(3, (feather_px // 2) * 2 + 1)
    light = cv2.GaussianBlur(light, (k, k), 0)
    light_full = cv2.resize(light, (W, H), interpolation=cv2.INTER_LINEAR)
    # Apply dimming where light_full < 1
    factor = 1.0 - dim_strength * (1.0 - light_full)
    canvas_bgr[:] = np.clip(canvas_bgr.astype(np.float32) * factor[:, :, None], 0, 255).astype(np.uint8)

    # Crisp 2x-SSAA luminous borders around active items
    for rect, weight, border_rgb in focus_items:
        if border_rgb is None or weight <= 0.05:
            continue
        draw_glow_rounded_box(
            canvas_bgr, rect, border_rgb,
            alpha=weight, pad=pad, radius=radius, width=border_width,
        )


def draw_glow_rounded_box(
    canvas_bgr: np.ndarray,
    rect: Sequence[float],
    rgb: tuple[int, int, int],
    alpha: float = 1.0,
    pad: int = 8,
    radius: int = 12,
    width: float = 2.5,
    fill_alpha: float = 0.0,
) -> None:
    if alpha <= 0.01:
        return
    margin = 22
    x0 = int(math.floor(rect[0] - pad - margin))
    y0 = int(math.floor(rect[1] - pad - margin))
    x1 = int(math.ceil(rect[2] + pad + margin))
    y1 = int(math.ceil(rect[3] + pad + margin))
    w, h = x1 - x0, y1 - y0
    if w <= 4 or h <= 4:
        return
    ss = 2
    img = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    bx0, by0 = margin * ss, margin * ss
    bx1, by1 = (w - margin) * ss, (h - margin) * ss
    rad = radius * ss

    # Soft outer glow
    glow = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.rounded_rectangle((bx0, by0, bx1, by1), radius=rad, outline=(*rgb, int(135 * alpha)), width=max(2, int(round((width + 4.5) * ss))))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=7 * ss))
    img = Image.alpha_composite(img, glow)

    dr = ImageDraw.Draw(img)
    if fill_alpha > 0.005:
        dr.rounded_rectangle((bx0, by0, bx1, by1), radius=rad, fill=(*rgb, int(255 * fill_alpha * alpha)))
    dr.rounded_rectangle((bx0, by0, bx1, by1), radius=rad, outline=(*rgb, int(235 * alpha)), width=max(2, int(round(width * ss))))
    composite_rgba_patch(canvas_bgr, img, x0, y0, w, h)


# --- Cue 2: Multiply highlighter sweep (light slides) / glowing underline + bar (dark slides) ---

def draw_highlighter_sweep(
    canvas_bgr: np.ndarray,
    rect: Sequence[float],
    progress: float,
    alpha: float,
    rgb: tuple[int, int, int],
    is_dark: bool = False,
    pad_x: int = 6,
    pad_y: int = 3,
) -> None:
    p = ease_out_cubic(progress)
    if p <= 0.01 or alpha <= 0.01:
        return
    x0 = int(round(rect[0] - pad_x))
    y0 = int(round(rect[1] - pad_y))
    x1 = int(round(rect[0] - pad_x + (rect[2] - rect[0] + 2 * pad_x) * p))
    y1 = int(round(rect[3] + pad_y))
    H, W = canvas_bgr.shape[:2]
    cx0, cy0 = max(0, x0), max(0, y0)
    cx1, cy1 = min(W, x1), min(H, y1)
    if cx1 <= cx0 or cy1 <= cy0:
        return
    if not is_dark:
        # True multiply blend preserves dark text strokes razor-sharp!
        tint_bgr = np.array([rgb[2], rgb[1], rgb[0]], dtype=np.float32) / 255.0
        # Soft pastel tint so strokes remain ultra crisp
        tint_soft = 1.0 - (1.0 - tint_bgr) * (0.34 * alpha)
        roi = canvas_bgr[cy0:cy1, cx0:cx1].astype(np.float32)
        canvas_bgr[cy0:cy1, cx0:cx1] = np.clip(roi * tint_soft[None, None, :], 0, 255).astype(np.uint8)
        # Subtle crisp bottom accent stroke
        draw_underline_sweep(canvas_bgr, rect, progress, alpha * 0.85, rgb, thickness=2.5, y_offset=2)
    else:
        draw_underline_sweep(canvas_bgr, rect, progress, alpha, rgb, thickness=3.0, y_offset=4)


def draw_underline_sweep(
    canvas_bgr: np.ndarray,
    rect: Sequence[float],
    progress: float,
    alpha: float,
    rgb: tuple[int, int, int],
    thickness: float = 3.2,
    y_offset: float = 4.0,
) -> None:
    p = ease_out_cubic(progress)
    if p <= 0.01 or alpha <= 0.01:
        return
    margin = 14
    lx0 = rect[0]
    lx1 = rect[0] + (rect[2] - rect[0]) * p
    ly = rect[3] + y_offset
    x0 = int(math.floor(min(lx0, lx1) - margin))
    y0 = int(math.floor(ly - margin))
    x1 = int(math.ceil(max(lx0, lx1) + margin))
    y1 = int(math.ceil(ly + margin))
    w, h = x1 - x0, y1 - y0
    if w <= 2 or h <= 2:
        return
    ss = 2
    img = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    glow = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    px0, px1 = (lx0 - x0) * ss, (lx1 - x0) * ss
    py = (ly - y0) * ss
    gd = ImageDraw.Draw(glow)
    gd.line([(px0, py), (px1, py)], fill=(*rgb, int(140 * alpha)), width=int(round((thickness + 4) * ss)))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=4 * ss))
    img = Image.alpha_composite(img, glow)
    dr = ImageDraw.Draw(img)
    r_cap = thickness * ss * 0.5
    dr.line([(px0, py), (px1, py)], fill=(*rgb, int(240 * alpha)), width=int(round(thickness * ss)))
    dr.ellipse((px0 - r_cap, py - r_cap, px0 + r_cap, py + r_cap), fill=(*rgb, int(240 * alpha)))
    dr.ellipse((px1 - r_cap, py - r_cap, px1 + r_cap, py + r_cap), fill=(*rgb, int(240 * alpha)))
    composite_rgba_patch(canvas_bgr, img, x0, y0, w, h)


# --- Cue 3: Glassmorphic inline pill badge ---

def draw_inline_pill(
    canvas_bgr: np.ndarray,
    anchor_xy: tuple[float, float],
    text: str,
    progress: float,
    alpha: float,
    accent_rgb: tuple[int, int, int],
    palette: SlidePalette,
    position: str = "above",
    font_size: int = 22,
) -> None:
    p = ease_out_cubic(progress)
    if p <= 0.01 or alpha <= 0.01:
        return
    ss = 2
    font = get_font(font_size * ss, index=0)
    tmp_d = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bbox = tmp_d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 18 * ss, 10 * ss
    dot_space = 18 * ss
    pill_w = tw + pad_x * 2 + dot_space
    pill_h = th + pad_y * 2
    margin = 22 * ss
    W_ss, H_ss = pill_w + margin * 2, pill_h + margin * 2 + 12 * ss

    img = Image.new("RGBA", (W_ss, H_ss), (0, 0, 0, 0))
    # Soft drop shadow
    sh = Image.new("RGBA", (W_ss, H_ss), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    bx0, by0 = margin, margin
    bx1, by1 = margin + pill_w, margin + pill_h
    rad = pill_h // 2
    sd.rounded_rectangle((bx0, by0 + 6 * ss, bx1, by1 + 6 * ss), radius=rad, fill=(0, 0, 0, int(90 * alpha)))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=9 * ss))
    img = Image.alpha_composite(img, sh)

    dr = ImageDraw.Draw(img)
    bg_rgba = (*palette.glass_bg_rgba[:3], int(palette.glass_bg_rgba[3] * alpha))
    dr.rounded_rectangle((bx0, by0, bx1, by1), radius=rad, fill=bg_rgba, outline=(*accent_rgb, int(230 * alpha)), width=int(2.2 * ss))
    # Tiny glowing accent dot inside left of pill
    dx = bx0 + 16 * ss
    dy = (by0 + by1) // 2
    dr_r = 5 * ss
    dr.ellipse((dx - dr_r, dy - dr_r, dx + dr_r, dy + dr_r), fill=(*accent_rgb, int(255 * alpha)))
    # Crisp text
    tx = bx0 + pad_x + dot_space - bbox[0]
    ty = by0 + (pill_h - th) // 2 - bbox[1]
    dr.text((tx, ty), text, font=font, fill=(*palette.glass_text_rgb, int(255 * alpha)))

    dst_w, dst_h = W_ss // ss, H_ss // ss
    float_dy = (1.0 - p) * 12.0
    ax, ay = anchor_xy
    if position == "above":
        dst_x = int(round(ax - dst_w * 0.5))
        dst_y = int(round(ay - dst_h + margin // ss - 8 + float_dy))
    elif position == "below":
        dst_x = int(round(ax - dst_w * 0.5))
        dst_y = int(round(ay - margin // ss + 8 - float_dy))
    elif position == "right":
        dst_x = int(round(ax - margin // ss + 10 + (1.0 - p) * 10))
        dst_y = int(round(ay - dst_h * 0.5))
    else:
        dst_x = int(round(ax - dst_w + margin // ss - 10 - (1.0 - p) * 10))
        dst_y = int(round(ay - dst_h * 0.5))
    composite_rgba_patch(canvas_bgr, img, dst_x, dst_y, dst_w, dst_h)


# --- Cue 4: Flow-path energy pulse along diagram arrows ---

def _polyline_lengths(pts: Sequence[tuple[float, float]]) -> tuple[list[float], float]:
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
    return cum, cum[-1]


def _sample_polyline(pts: Sequence[tuple[float, float]], cum: Sequence[float], dist: float) -> tuple[float, float]:
    dist = max(0.0, min(cum[-1], dist))
    for i in range(1, len(cum)):
        if dist <= cum[i] or i == len(cum) - 1:
            seg = max(1e-6, cum[i] - cum[i - 1])
            u = (dist - cum[i - 1]) / seg
            return (lerp(pts[i - 1][0], pts[i][0], u), lerp(pts[i - 1][1], pts[i][1], u))
    return pts[-1]


def draw_flow_pulse(
    canvas_bgr: np.ndarray,
    pts: Sequence[tuple[float, float]],
    progress: float,
    alpha: float,
    rgb: tuple[int, int, int],
    tail_frac: float = 0.38,
) -> None:
    if alpha <= 0.01 or len(pts) < 2 or progress < 0.0 or progress > 1.25:
        return
    cum, total = _polyline_lengths(pts)
    if total < 2.0:
        return
    margin = 26
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, y0 = int(math.floor(min(xs) - margin)), int(math.floor(min(ys) - margin))
    x1, y1 = int(math.ceil(max(xs) + margin)), int(math.ceil(max(ys) + margin))
    w, h = x1 - x0, y1 - y0
    ss = 2
    img = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    glow = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    dr = ImageDraw.Draw(img)

    # Subtle lit track behind comet
    p_pts = [((px - x0) * ss, (py - y0) * ss) for px, py in pts]
    dr.line(p_pts, fill=(*rgb, int(85 * alpha)), width=int(3.2 * ss), joint="curve")

    head_u = min(1.0, progress)
    tail_u = max(0.0, progress - tail_frac)
    if head_u > tail_u:
        n_steps = 22
        for k in range(n_steps):
            u0 = lerp(tail_u, head_u, k / n_steps)
            u1 = lerp(tail_u, head_u, (k + 1) / n_steps)
            f = (k + 1) / n_steps
            a_seg = int(255 * (f ** 1.7) * alpha)
            q0 = _sample_polyline(pts, cum, u0 * total)
            q1 = _sample_polyline(pts, cum, u1 * total)
            sq0 = ((q0[0] - x0) * ss, (q0[1] - y0) * ss)
            sq1 = ((q1[0] - x0) * ss, (q1[1] - y0) * ss)
            gd.line([sq0, sq1], fill=(*rgb, int(a_seg * 0.75)), width=int((4 + 9 * f) * ss))
            dr.line([sq0, sq1], fill=(*rgb, a_seg), width=int((2.5 + 3.5 * f) * ss))

        # Bright comet head
        hx, hy = _sample_polyline(pts, cum, head_u * total)
        shx, shy = (hx - x0) * ss, (hy - y0) * ss
        r_out = 10 * ss
        r_core = 4.8 * ss
        fade_end = 1.0 if progress <= 1.0 else clamp01(1.0 - (progress - 1.0) / 0.25)
        gd.ellipse((shx - r_out, shy - r_out, shx + r_out, shy + r_out), fill=(*rgb, int(230 * alpha * fade_end)))
        dr.ellipse((shx - r_core, shy - r_core, shx + r_core, shy + r_core), fill=(255, 255, 255, int(250 * alpha * fade_end)))

    glow = glow.filter(ImageFilter.GaussianBlur(radius=6 * ss))
    out = Image.alpha_composite(glow, img)
    composite_rgba_patch(canvas_bgr, out, x0, y0, w, h)


# --- Cue 5: Smooth Bezier callout curve + laser ripple + optional midpoint bridge badge ---

def draw_laser_ripple(
    canvas_bgr: np.ndarray,
    center_xy: tuple[float, float],
    phase: float,
    alpha: float,
    rgb: tuple[int, int, int],
    max_radius: float = 34.0,
) -> None:
    if alpha <= 0.01 or phase < 0.0:
        return
    cx, cy = center_xy
    margin = int(max_radius + 16)
    x0, y0 = int(round(cx - margin)), int(round(cy - margin))
    w = h = margin * 2
    ss = 2
    img = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    scx, scy = margin * ss, margin * ss

    # Two concentric expanding ripples
    for off in (0.0, 0.35):
        u = (phase - off) % 1.0 if phase >= off else -1.0
        if 0.0 <= u <= 1.0:
            r = (6.0 + max_radius * ease_out_cubic(u)) * ss
            a_ring = int(220 * (1.0 - u) ** 1.4 * alpha)
            dr.ellipse((scx - r, scy - r, scx + r, scy + r), outline=(*rgb, a_ring), width=int(2.4 * ss))

    # Crisp laser core dot
    rc = 5.5 * ss
    rg = 11.0 * ss
    glow = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((scx - rg, scy - rg, scx + rg, scy + rg), fill=(*rgb, int(200 * alpha)))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=5 * ss))
    img = Image.alpha_composite(glow, img)
    dr = ImageDraw.Draw(img)
    dr.ellipse((scx - rc, scy - rc, scx + rc, scy + rc), fill=(*rgb, int(250 * alpha)))
    dr.ellipse((scx - rc * 0.48, scy - rc * 0.48, scx + rc * 0.48, scy + rc * 0.48), fill=(255, 255, 255, int(245 * alpha)))
    composite_rgba_patch(canvas_bgr, img, x0, y0, w, h)


def draw_bezier_arrow(
    canvas_bgr: np.ndarray,
    p0: tuple[float, float],
    ctrl: tuple[float, float],
    p1: tuple[float, float],
    progress: float,
    alpha: float,
    rgb: tuple[int, int, int],
    palette: SlidePalette,
    label: str | None = None,
    ripple_phase: float = -1.0,
    dashed: bool = False,
) -> None:
    p = ease_out_cubic(progress)
    if p <= 0.01 or alpha <= 0.01:
        return
    n = 48
    pts = []
    for k in range(n + 1):
        u = (k / n) * p
        x = (1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * ctrl[0] + u ** 2 * p1[0]
        y = (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * ctrl[1] + u ** 2 * p1[1]
        pts.append((x, y))

    margin = 26
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    x0, y0 = int(math.floor(min(xs) - margin)), int(math.floor(min(ys) - margin))
    x1, y1 = int(math.ceil(max(xs) + margin)), int(math.ceil(max(ys) + margin))
    w, h = max(4, x1 - x0), max(4, y1 - y0)
    ss = 2
    img = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    glow = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    dr = ImageDraw.Draw(img)

    spts = [((q[0] - x0) * ss, (q[1] - y0) * ss) for q in pts]
    if dashed:
        for i in range(0, len(spts) - 1, 2):
            gd.line([spts[i], spts[i + 1]], fill=(*rgb, int(115 * alpha)), width=int(6 * ss))
            dr.line([spts[i], spts[i + 1]], fill=(*rgb, int(235 * alpha)), width=int(2.8 * ss))
    else:
        gd.line(spts, fill=(*rgb, int(115 * alpha)), width=int(7.0 * ss), joint="curve")
        dr.line(spts, fill=(*rgb, int(242 * alpha)), width=int(3.2 * ss), joint="curve")

    # Open sleek chevron arrowhead
    if len(spts) >= 2:
        ex, ey = spts[-1]
        px, py = spts[-3] if len(spts) >= 4 else spts[-2]
        ang = math.atan2(ey - py, ex - px)
        alen = 15 * ss
        spread = 0.45
        a1 = (ex - alen * math.cos(ang - spread), ey - alen * math.sin(ang - spread))
        a2 = (ex - alen * math.cos(ang + spread), ey - alen * math.sin(ang + spread))
        dr.line([a1, (ex, ey), a2], fill=(*rgb, int(245 * alpha)), width=int(3.2 * ss), joint="curve")

    glow = glow.filter(ImageFilter.GaussianBlur(radius=5 * ss))
    out = Image.alpha_composite(glow, img)
    composite_rgba_patch(canvas_bgr, out, x0, y0, w, h)

    if ripple_phase >= 0.0 and p >= 0.92:
        draw_laser_ripple(canvas_bgr, p1, ripple_phase, alpha, rgb)

    if label and p >= 0.55:
        mid_u = 0.5
        mx = (1 - mid_u) ** 2 * p0[0] + 2 * (1 - mid_u) * mid_u * ctrl[0] + mid_u ** 2 * p1[0]
        my = (1 - mid_u) ** 2 * p0[1] + 2 * (1 - mid_u) * mid_u * ctrl[1] + mid_u ** 2 * p1[1]
        draw_inline_pill(canvas_bgr, (mx, my), label, clamp01((p - 0.55) / 0.45), alpha, rgb, palette, position="above", font_size=19)


# --- Cue 6: Chart Crosshair & Axis Callouts ---

def draw_chart_crosshair(
    canvas_bgr: np.ndarray,
    peak_xy: tuple[float, float],
    left_axis_x: float,
    bot_axis_y: float,
    top_axis_y: float | None,
    progress: float,
    alpha: float,
    rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    palette: SlidePalette,
    top_label: str | None = None,
    left_label: str | None = None,
    bot_label: str | None = None,
    ripple_phase: float = 0.0,
) -> None:
    p = ease_out_cubic(progress)
    if p <= 0.01 or alpha <= 0.01:
        return
    px, py = peak_xy
    # Draw crisp dashed drop-lines to axes
    lines = [
        ((px, py), (left_axis_x, py)),
        ((px, py), (px, bot_axis_y)),
    ]
    if top_axis_y is not None:
        lines.append(((px, py), (px, top_axis_y)))

    for (ax0, ay0), (ax1, ay1) in lines:
        ex, ey = lerp(ax0, ax1, p), lerp(ay0, ay1, p)
        _draw_dashed_segment(canvas_bgr, (ax0, ay0), (ex, ey), rgb, alpha * 0.92, width=2.4, dash=9.0, gap=6.0)

    # Peak beacon + axis intersection dots
    draw_laser_ripple(canvas_bgr, peak_xy, ripple_phase, alpha, accent_rgb, max_radius=32.0)

    if p > 0.7:
        ap = clamp01((p - 0.7) / 0.3)
        for pt in [(left_axis_x, py), (px, bot_axis_y)] + ([(px, top_axis_y)] if top_axis_y is not None else []):
            _draw_axis_dot(canvas_bgr, pt, rgb, alpha * ap)
        if top_label and top_axis_y is not None:
            draw_inline_pill(canvas_bgr, (px + 18, top_axis_y - 26), top_label, ap, alpha, accent_rgb, palette, position="right", font_size=20)
        if left_label:
            draw_inline_pill(canvas_bgr, (left_axis_x + 14, py), left_label, ap, alpha, rgb, palette, position="right", font_size=20)
        if bot_label:
            draw_inline_pill(canvas_bgr, (px + 16, bot_axis_y - 34), bot_label, ap, alpha, rgb, palette, position="right", font_size=20)


def _draw_dashed_segment(
    canvas_bgr: np.ndarray,
    p0: tuple[float, float],
    p1: tuple[float, float],
    rgb: tuple[int, int, int],
    alpha: float,
    width: float = 2.4,
    dash: float = 10.0,
    gap: float = 6.0,
) -> None:
    dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    if dist < 2.0 or alpha <= 0.01:
        return
    margin = 10
    x0 = int(math.floor(min(p0[0], p1[0]) - margin))
    y0 = int(math.floor(min(p0[1], p1[1]) - margin))
    x1 = int(math.ceil(max(p0[0], p1[0]) + margin))
    y1 = int(math.ceil(max(p0[1], p1[1]) + margin))
    w, h = max(4, x1 - x0), max(4, y1 - y0)
    ss = 2
    img = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    ux, uy = (p1[0] - p0[0]) / dist, (p1[1] - p0[1]) / dist
    d = 0.0
    while d < dist:
        d_end = min(dist, d + dash)
        sx0 = (p0[0] + ux * d - x0) * ss
        sy0 = (p0[1] + uy * d - y0) * ss
        sx1 = (p0[0] + ux * d_end - x0) * ss
        sy1 = (p0[1] + uy * d_end - y0) * ss
        dr.line([(sx0, sy0), (sx1, sy1)], fill=(*rgb, int(235 * alpha)), width=int(round(width * ss)))
        d += dash + gap
    composite_rgba_patch(canvas_bgr, img, x0, y0, w, h)


def _draw_axis_dot(canvas_bgr: np.ndarray, pt: tuple[float, float], rgb: tuple[int, int, int], alpha: float) -> None:
    cx, cy = pt
    m = 16
    x0, y0 = int(round(cx - m)), int(round(cy - m))
    ss = 2
    img = Image.new("RGBA", (m * 2 * ss, m * 2 * ss), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    c = m * ss
    dr.ellipse((c - 10 * ss, c - 10 * ss, c + 10 * ss, c + 10 * ss), fill=(*rgb, int(90 * alpha)))
    dr.ellipse((c - 5.5 * ss, c - 5.5 * ss, c + 5.5 * ss, c + 5.5 * ss), fill=(*rgb, int(250 * alpha)))
    dr.ellipse((c - 2.6 * ss, c - 2.6 * ss, c + 2.6 * ss, c + 2.6 * ss), fill=(255, 255, 255, int(250 * alpha)))
    composite_rgba_patch(canvas_bgr, img, x0, y0, m * 2, m * 2)


# --- Cue 7: Smooth Code Execution Bar ---

def draw_execution_bar(
    canvas_bgr: np.ndarray,
    rect: Sequence[float],
    alpha: float,
    rgb: tuple[int, int, int],
    pad_x: int = 12,
    pad_y: int = 4,
) -> None:
    if alpha <= 0.01:
        return
    margin = 14
    x0 = int(math.floor(rect[0] - pad_x - margin))
    y0 = int(math.floor(rect[1] - pad_y - margin))
    x1 = int(math.ceil(rect[2] + pad_x + margin))
    y1 = int(math.ceil(rect[3] + pad_y + margin))
    w, h = x1 - x0, y1 - y0
    if w <= 6 or h <= 6:
        return
    ss = 2
    img = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    bx0, by0 = margin * ss, margin * ss
    bx1, by1 = (w - margin) * ss, (h - margin) * ss
    dr.rounded_rectangle((bx0, by0, bx1, by1), radius=8 * ss, fill=(*rgb, int(42 * alpha)), outline=(*rgb, int(115 * alpha)), width=int(1.6 * ss))
    # Bright luminous left bar
    dr.rounded_rectangle((bx0, by0, bx0 + 6 * ss, by1), radius=3 * ss, fill=(*rgb, int(245 * alpha)))
    composite_rgba_patch(canvas_bgr, img, x0, y0, w, h)


# --- Cue 8: Glassmorphic Magnifier Pop-out Card ---

def draw_magnifier_popout(
    canvas_bgr: np.ndarray,
    orig_slide_bgr: np.ndarray,
    src_slide_rect: Sequence[float],
    src_canvas_rect: Sequence[float],
    dst_canvas_rect: Sequence[float],
    progress: float,
    alpha: float,
    accent_rgb: tuple[int, int, int],
    palette: SlidePalette,
    title: str,
    draw_tethers: bool = True,
    draw_src_box: bool = True,
) -> None:
    p = ease_out_back(progress, s=0.9)
    if progress <= 0.01 or alpha <= 0.01:
        return
    # Highlight source box cleanly when requested
    if draw_src_box:
        draw_glow_rounded_box(canvas_bgr, src_canvas_rect, accent_rgb, alpha=alpha, pad=4, radius=6, width=2.2)

    # Interpolate scale from source center to destination card
    scx = (src_canvas_rect[0] + src_canvas_rect[2]) * 0.5
    scy = (src_canvas_rect[1] + src_canvas_rect[3]) * 0.5
    dcx = (dst_canvas_rect[0] + dst_canvas_rect[2]) * 0.5
    dcy = (dst_canvas_rect[1] + dst_canvas_rect[3]) * 0.5
    dw_full = dst_canvas_rect[2] - dst_canvas_rect[0]
    dh_full = dst_canvas_rect[3] - dst_canvas_rect[1]
    u_pos = ease_out_cubic(progress)
    scale_u = 0.25 + 0.75 * p
    cur_cx, cur_cy = lerp(scx, dcx, u_pos), lerp(scy, dcy, u_pos)
    cur_w, cur_h = max(32, dw_full * scale_u), max(24, dh_full * scale_u)
    cur_rect = (cur_cx - cur_w * 0.5, cur_cy - cur_h * 0.5, cur_cx + cur_w * 0.5, cur_cy + cur_h * 0.5)

    # Tether lines connecting source corners to card corners (only when stroke-free)
    if draw_tethers and u_pos > 0.2:
        t_a = alpha * clamp01((u_pos - 0.2) / 0.5) * 0.75
        _draw_dashed_segment(canvas_bgr, (src_canvas_rect[0], src_canvas_rect[3]), (cur_rect[0] + 16, cur_rect[1] + 6), accent_rgb, t_a, width=1.8, dash=6, gap=5)
        _draw_dashed_segment(canvas_bgr, (src_canvas_rect[2], src_canvas_rect[3]), (cur_rect[2] - 16, cur_rect[1] + 6), accent_rgb, t_a, width=1.8, dash=6, gap=5)

    # Build 2x crisp glassmorphic card containing sharp upscaled crop
    sx0, sy0, sx1, sy1 = [int(round(v)) for v in src_slide_rect]
    crop_bgr = orig_slide_bgr[max(0, sy0):min(orig_slide_bgr.shape[0], sy1), max(0, sx0):min(orig_slide_bgr.shape[1], sx1)]
    if crop_bgr.size == 0:
        return
    # Mild unsharp mask to keep upscaled tiny text ultra crisp
    blur = cv2.GaussianBlur(crop_bgr, (0, 0), 1.0)
    sharp_bgr = cv2.addWeighted(crop_bgr, 1.35, blur, -0.35, 0)
    crop_rgb = Image.fromarray(cv2.cvtColor(sharp_bgr, cv2.COLOR_BGR2RGB))

    margin = 26
    card_w, card_h = int(round(cur_w)), int(round(cur_h))
    W_out, H_out = card_w + margin * 2, card_h + margin * 2
    ss = 2
    img = Image.new("RGBA", (W_out * ss, H_out * ss), (0, 0, 0, 0))
    bx0, by0 = margin * ss, margin * ss
    bx1, by1 = (margin + card_w) * ss, (margin + card_h) * ss
    rad = 14 * ss

    # Drop shadow
    sh = Image.new("RGBA", (W_out * ss, H_out * ss), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((bx0, by0 + 10 * ss, bx1, by1 + 10 * ss), radius=rad, fill=(0, 0, 0, int(150 * alpha)))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=14 * ss))
    img = Image.alpha_composite(img, sh)

    dr = ImageDraw.Draw(img)
    bg_rgba = (*palette.glass_bg_rgba[:3], int(244 * alpha))
    dr.rounded_rectangle((bx0, by0, bx1, by1), radius=rad, fill=bg_rgba, outline=(*accent_rgb, int(245 * alpha)), width=int(2.6 * ss))

    # Header bar
    hdr_h = 34 * ss
    font = get_font(18 * ss, index=0)
    dr.ellipse((bx0 + 14 * ss, by0 + 11 * ss, bx0 + 25 * ss, by0 + 22 * ss), fill=(*accent_rgb, int(255 * alpha)))
    dr.text((bx0 + 34 * ss, by0 + 7 * ss), title, font=font, fill=(*palette.glass_text_rgb, int(250 * alpha)))

    # Fit crop cleanly inside card body
    pad_in = 12 * ss
    inner_w = max(8, (bx1 - bx0) - pad_in * 2)
    inner_h = max(8, (by1 - by0) - hdr_h - pad_in)
    scale_c = min(inner_w / crop_rgb.width, inner_h / crop_rgb.height)
    cw, ch = max(4, int(round(crop_rgb.width * scale_c))), max(4, int(round(crop_rgb.height * scale_c)))
    crop_rs = crop_rgb.resize((cw, ch), Image.Resampling.LANCZOS).convert("RGBA")
    if alpha < 0.99:
        a_ch = crop_rs.split()[3].point(lambda v: int(v * alpha))
        crop_rs.putalpha(a_ch)
    px = bx0 + ((bx1 - bx0) - cw) // 2
    py = by0 + hdr_h + (inner_h - ch) // 2
    # Rounded mask for inner crop
    mask_c = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(mask_c).rounded_rectangle((0, 0, cw, ch), radius=8 * ss, fill=255)
    img.paste(crop_rs, (px, py), mask_c)

    composite_rgba_patch(canvas_bgr, img, int(round(cur_rect[0] - margin)), int(round(cur_rect[1] - margin)), W_out, H_out)


# --- Cue 9: Cross-Slide Reference Pin ---

def draw_cross_slide_pin(
    canvas_bgr: np.ndarray,
    ref_slide_bgr: np.ndarray,
    ref_focus_norm_xy: tuple[float, float],
    dst_rect: Sequence[float],
    target_canvas_xy: tuple[float, float],
    progress: float,
    alpha: float,
    accent_rgb: tuple[int, int, int],
    palette: SlidePalette,
    title: str,
) -> None:
    p = ease_out_cubic(progress)
    if p <= 0.01 or alpha <= 0.01:
        return
    slide_dx = (1.0 - p) * 90.0
    dx0 = dst_rect[0] + slide_dx
    dy0 = dst_rect[1]
    dx1 = dst_rect[2] + slide_dx
    dy1 = dst_rect[3]
    card_w, card_h = int(round(dx1 - dx0)), int(round(dy1 - dy0))
    margin = 24
    W_out, H_out = card_w + margin * 2, card_h + margin * 2
    ss = 2

    img = Image.new("RGBA", (W_out * ss, H_out * ss), (0, 0, 0, 0))
    bx0, by0 = margin * ss, margin * ss
    bx1, by1 = (margin + card_w) * ss, (margin + card_h) * ss
    rad = 14 * ss

    sh = Image.new("RGBA", (W_out * ss, H_out * ss), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((bx0, by0 + 8 * ss, bx1, by1 + 8 * ss), radius=rad, fill=(0, 0, 0, int(155 * alpha)))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=12 * ss))
    img = Image.alpha_composite(img, sh)

    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle((bx0, by0, bx1, by1), radius=rad, fill=(15, 23, 42, int(238 * alpha)), outline=(*accent_rgb, int(235 * alpha)), width=int(2.4 * ss))

    hdr_h = 34 * ss
    font = get_font(18 * ss, index=0)
    dr.rounded_rectangle((bx0 + 12 * ss, by0 + 7 * ss, bx0 + 86 * ss, by0 + 29 * ss), radius=9 * ss, fill=(*accent_rgb, int(230 * alpha)))
    dr.text((bx0 + 20 * ss, by0 + 9 * ss), "跨页回溯", font=get_font(14 * ss, index=0), fill=(15, 23, 42, int(255 * alpha)))
    dr.text((bx0 + 96 * ss, by0 + 7 * ss), title, font=font, fill=(241, 245, 249, int(250 * alpha)))

    # Place crisp thumbnail of ref slide
    pad_in = 10 * ss
    inner_w = (bx1 - bx0) - pad_in * 2
    inner_h = (by1 - by0) - hdr_h - pad_in
    ref_rgb = Image.fromarray(cv2.cvtColor(ref_slide_bgr, cv2.COLOR_BGR2RGB))
    sc = min(inner_w / ref_rgb.width, inner_h / ref_rgb.height)
    tw, th = int(round(ref_rgb.width * sc)), int(round(ref_rgb.height * sc))
    thumb = ref_rgb.resize((tw, th), Image.Resampling.LANCZOS).convert("RGBA")
    if alpha < 0.99:
        thumb.putalpha(thumb.split()[3].point(lambda v: int(v * alpha)))
    px = bx0 + ((bx1 - bx0) - tw) // 2
    py = by0 + hdr_h + (inner_h - th) // 2
    mask_t = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(mask_t).rounded_rectangle((0, 0, tw, th), radius=8 * ss, fill=255)
    img.paste(thumb, (px, py), mask_t)

    # Mini highlight ring on referenced peak inside thumbnail
    rx = px + ref_focus_norm_xy[0] * tw
    ry = py + ref_focus_norm_xy[1] * th
    mr = 16 * ss
    dr.ellipse((rx - mr, ry - mr, rx + mr, ry + mr), outline=(*accent_rgb, int(250 * alpha)), width=int(3.0 * ss))

    # Draw connecting dashed Bezier from card top-peak to target on current slide
    if p > 0.35:
        bp = clamp01((p - 0.35) / 0.65)
        start_xy = (dx0 + (rx - bx0) / ss, dy0 + (ry - by0) / ss)
        ctrl_xy = ((start_xy[0] + target_canvas_xy[0]) * 0.5 + 75, (start_xy[1] + target_canvas_xy[1]) * 0.5)
        draw_bezier_arrow(
            canvas_bgr, start_xy, ctrl_xy, target_canvas_xy,
            progress=bp, alpha=alpha * 0.92, rgb=accent_rgb, palette=palette, dashed=True,
        )

    composite_rgba_patch(canvas_bgr, img, int(round(dx0 - margin)), int(round(dy0 - margin)), W_out, H_out)


# --- Top Minimal Breadcrumb & Clean Bottom Subtitle Ribbon ---

def draw_top_progress(canvas_bgr: np.ndarray, slide_idx: int, total_slides: int, slide_frac: float, accent_rgb: tuple[int, int, int]) -> None:
    H, W = canvas_bgr.shape[:2]
    total_frac = (slide_idx + clamp01(slide_frac)) / float(max(1, total_slides))
    bar_w = int(round(W * total_frac))
    # Subtle 3px progress line at very top edge
    canvas_bgr[0:3, :] = (canvas_bgr[0:3, :].astype(np.float32) * 0.55).astype(np.uint8)
    bgr = (accent_rgb[2], accent_rgb[1], accent_rgb[0])
    if bar_w > 0:
        canvas_bgr[0:3, :bar_w] = bgr


def draw_subtitle_ribbon(canvas_bgr: np.ndarray, text: str, alpha: float = 1.0) -> None:
    if not text or alpha <= 0.02:
        return
    H, W = canvas_bgr.shape[:2]
    ss = 2
    font = get_font(28 * ss, index=0)
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bbox = tmp.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 26 * ss, 11 * ss
    pw, ph = tw + pad_x * 2, th + pad_y * 2
    margin = 16 * ss
    W_ss, H_ss = pw + margin * 2, ph + margin * 2
    img = Image.new("RGBA", (W_ss, H_ss), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    bx0, by0 = margin, margin
    bx1, by1 = margin + pw, margin + ph
    dr.rounded_rectangle((bx0, by0, bx1, by1), radius=14 * ss, fill=(10, 16, 28, int(196 * alpha)), outline=(255, 255, 255, int(45 * alpha)), width=int(1.2 * ss))
    tx = bx0 + pad_x - bbox[0]
    ty = by0 + (ph - th) // 2 - bbox[1]
    dr.text((tx, ty), text, font=font, fill=(248, 250, 252, int(252 * alpha)))
    dst_w, dst_h = W_ss // ss, H_ss // ss
    dst_x = (W - dst_w) // 2
    dst_y = H - dst_h - 6
    composite_rgba_patch(canvas_bgr, img, dst_x, dst_y, dst_w, dst_h)
