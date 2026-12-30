#!/usr/bin/env python3
"""Matted realistic Vidu S3 digital-human studio teacher compositor (audio-synced & gesture-synced)."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import skia as sk

from themes import Theme


DEFAULT_TEACHER_DIR = Path(__file__).resolve().parent.parent / "assets" / "teacher"


def _hex_rgb(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _guided_filter_luma(rgb_f01: np.ndarray, p_f01: np.ndarray, r: int = 2, eps: float = 1.2e-3) -> np.ndarray:
    """Fast O(1) RGB-luma guided filter snapping RVM soft alpha edges precisely to ear & finger contours."""
    guide = 0.299 * rgb_f01[:, :, 0] + 0.587 * rgb_f01[:, :, 1] + 0.114 * rgb_f01[:, :, 2]
    k = (2 * r + 1, 2 * r + 1)
    mean_i = cv2.boxFilter(guide, cv2.CV_32F, k)
    mean_p = cv2.boxFilter(p_f01, cv2.CV_32F, k)
    corr_i = cv2.boxFilter(guide * guide, cv2.CV_32F, k)
    corr_ip = cv2.boxFilter(guide * p_f01, cv2.CV_32F, k)
    var_i = np.maximum(corr_i - mean_i * mean_i, 0.0)
    cov_ip = corr_ip - mean_i * mean_p
    a = cov_ip / (var_i + eps)
    b = mean_p - a * mean_i
    mean_a = cv2.boxFilter(a, cv2.CV_32F, k)
    mean_b = cv2.boxFilter(b, cv2.CV_32F, k)
    return np.clip(mean_a * guide + mean_b, 0.0, 1.0)


def _clean_studio_matte_premul(rgb: np.ndarray, alpha_u8: np.ndarray, bbox: dict[str, Any]) -> np.ndarray:
    """V4 Guided-Alpha + Skin-Safe Decontaminated Studio Matte.

    Fixes ear-lobe notches, outer-ear/ponytail/collar gray specks, and wrist-cuff/finger edge halos
    without punching holes into the white silk blouse or eroding delicate fingertips:
    1. Strict unblurred warm-skin detector protects ears, face, neck, and fingers without leaking into adjacent wall slits.
    2. Tight interior masks protect eyes/teeth core and solid opaque white blouse (`alpha>=244, dist_ext>4`).
    3. RGB-guided alpha refinement snaps ear and finger boundaries cleanly to true foreground contours.
    4. Skin-preserving soft anti-aliased alpha curve (`0.22..0.90` on skin; `0.38..0.94` on dark hair/blazer/cuffs).
    5. 7-pass Gaussian foreground RGB extension eliminates studio-wall gray contamination on all semi-transparent rims.
    """
    h, w = alpha_u8.shape
    y_top = float(bbox["y_top"])
    y_bot = float(bbox["y_bot"])
    head_cx = float(bbox["head_cx"])
    ph = max(1.0, y_bot - y_top)

    rgb_f = rgb.astype(np.float32)
    r, g, b = rgb_f[:, :, 0], rgb_f[:, :, 1], rgb_f[:, :, 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    chroma = mx - mn
    warmth = r - b
    luma = 0.299 * r + 0.587 * g + 0.114 * b

    # 1. Strict unblurred warm-skin protection (real skin warmth=35..75; trapped gray wall=0..16)
    is_skin_strict = ((warmth >= 24.0) & (r >= g + 2.0) & (luma >= 58.0)).astype(np.uint8)
    is_skin_soft = cv2.GaussianBlur(is_skin_strict.astype(np.float32), (3, 3), 0.6)

    # 2. Protect strictly interior face core (eyes/teeth), solid white blouse core, and deep body interior
    dist_ext = cv2.distanceTransform((alpha_u8 >= 200).astype(np.uint8), cv2.DIST_L2, 5)
    yy, xx = np.ogrid[:h, :w]
    in_face_core = (
        (yy >= y_top + 0.04 * ph)
        & (yy <= y_top + 0.20 * ph)
        & (xx >= head_cx - 40)
        & (xx <= head_cx + 40)
        & (dist_ext > 8.0)
    )
    in_blouse_core = (
        (yy > y_top + 0.19 * ph)
        & (yy <= y_top + 0.49 * ph)
        & (xx >= head_cx - 86)
        & (xx <= head_cx + 68)
        & (alpha_u8 >= 244)
        & (dist_ext > 4.0)
        & (luma > 150.0)
    )
    protected = in_face_core | in_blouse_core | (dist_ext > 28.0) | (is_skin_strict > 0)

    # 3. Key out trapped neutral light-gray studio wall slits (arm-waist, cuffs, ear outer rim, ponytail, thighs)
    luma_thresh = np.where(yy <= int(y_top + 0.50 * ph), 82.0, 136.0).astype(np.float32)
    wall_luma = np.clip((luma - luma_thresh) / 24.0, 0.0, 1.0)
    wall_neutral = np.clip((24.0 - chroma) / 10.0, 0.0, 1.0) * np.clip((20.0 - warmth) / 9.0, 0.0, 1.0)
    trapped_wall = wall_luma * wall_neutral * (~protected).astype(np.float32)

    a01 = np.clip((alpha_u8.astype(np.float32) / 255.0) * (1.0 - trapped_wall), 0.0, 1.0)

    # 4. RGB-guided alpha refinement on outer transition band (eliminates ear notches & blocky finger cutouts)
    a_guided = _guided_filter_luma(rgb_f / 255.0, a01, r=2, eps=1.2e-3)
    band = (a01 > 0.04) & (a01 < 0.96)
    a_ref = np.where(band, 0.50 * a01 + 0.50 * a_guided, a01)

    # 5. Smooth skin-preserving anti-aliased alpha curve
    a_lo = 0.22 * is_skin_soft + 0.38 * (1.0 - is_skin_soft)
    a_hi = 0.90 * is_skin_soft + 0.94 * (1.0 - is_skin_soft)
    a_clean = np.clip((a_ref - a_lo) / np.maximum(0.15, a_hi - a_lo), 0.0, 1.0)
    a_clean = a_clean * a_clean * (3.0 - 2.0 * a_clean) * 0.40 + a_clean * 0.60

    # 6. 7-pass Gaussian interior foreground color extension across all semi-transparent rim pixels
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    solid = ((a_clean >= 0.93) & (trapped_wall < 0.04)).astype(np.uint8)
    core_body = cv2.erode(solid, k3, iterations=2)
    core_skin = cv2.erode(solid, k3, iterations=1) & is_skin_strict
    core = np.maximum(core_body, core_skin).astype(np.float32)

    cur_rgb = rgb_f * core[:, :, None]
    cur_w = core.copy()
    for _ in range(7):
        sum_rgb = cv2.GaussianBlur(cur_rgb, (5, 5), 1.2, borderType=cv2.BORDER_REPLICATE)
        sum_w = cv2.GaussianBlur(cur_w, (5, 5), 1.2, borderType=cv2.BORDER_REPLICATE)
        valid = (cur_w < 0.5) & (sum_w > 1e-4)
        if valid.any():
            cur_rgb[valid] = sum_rgb[valid] / sum_w[valid, None]
            cur_w[valid] = 1.0

    dist_in = cv2.distanceTransform(solid, cv2.DIST_L2, 3)
    edge_px = 1.2 * is_skin_soft + 2.4 * (1.0 - is_skin_soft)
    interior_keep = np.clip((dist_in - edge_px) / 1.5, 0.0, 1.0)[:, :, None]
    clean_rgb = rgb_f * interior_keep + cur_rgb * (1.0 - interior_keep)

    premul = np.empty((h, w, 4), dtype=np.uint8)
    premul[:, :, :3] = np.clip(clean_rgb * a_clean[:, :, None] + 0.5, 0, 255).astype(np.uint8)
    premul[:, :, 3] = np.clip(a_clean * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(premul)


class _LoadedClip:
    def __init__(self, fgr_path: Path, pha_path: Path, bbox: dict[str, Any] | None = None):
        self.sk_images: list[sk.Image] = []
        self.frame_size: tuple[int, int] = (576, 1008)
        self.bbox = bbox
        cap_f = cv2.VideoCapture(str(fgr_path))
        cap_p = cv2.VideoCapture(str(pha_path))
        while True:
            ok1, bgr = cap_f.read()
            ok2, pha = cap_p.read()
            if not (ok1 and ok2):
                break
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            alpha = pha[:, :, 0] if pha.ndim == 3 else pha
            self.frame_size = (rgb.shape[1], rgb.shape[0])
            if self.bbox is None:
                ys, xs = np.where(alpha > 106)
                if len(ys) > 300:
                    y_top, y_bot = int(ys.min()), int(ys.max())
                    ph = max(1, y_bot - y_top)
                    head_cx = float(np.median(xs[ys <= y_top + int(0.18 * ph)]))
                    self.bbox = {"w": rgb.shape[1], "h": rgb.shape[0], "y_top": y_top, "y_bot": y_bot, "head_cx": head_cx}
            eff_bbox = self.bbox or {"w": rgb.shape[1], "h": rgb.shape[0], "y_top": 117, "y_bot": 962, "head_cx": 366.0}
            premul = _clean_studio_matte_premul(rgb, alpha, eff_bbox)
            self.sk_images.append(
                sk.Image.fromarray(
                    premul,
                    colorType=sk.ColorType.kRGBA_8888_ColorType,
                    alphaType=sk.AlphaType.kPremul_AlphaType,
                )
            )
        cap_f.release()
        cap_p.release()


class TeacherStudioPlayer:
    """Composites per-slide audio-driven Vidu S3 matted teacher clips (strictly frame-locked to slide time)."""

    def __init__(
        self,
        teacher_dir: Path | None = None,
        vidu_clip_map: dict[int, dict[str, Any]] | None = None,
        fps: float = 24.0,
        max_cache: int = 2,
    ):
        self.fps = fps
        self.max_cache = max(1, int(max_cache))
        self.vidu_clip_map: dict[int, dict[str, Any]] = vidu_clip_map or {}
        self._slide_cache: dict[int, _LoadedClip] = {}
        self._fallback_clip: _LoadedClip | None = None

        tdir = teacher_dir or DEFAULT_TEACHER_DIR
        fb_f = tdir / "teacher_fgr_24fps.mp4"
        fb_p = tdir / "teacher_pha_24fps.mp4"
        if not self.vidu_clip_map and fb_f.is_file() and fb_p.is_file():
            self._fallback_clip = _LoadedClip(fb_f, fb_p)

        self.available = bool(self.vidu_clip_map) or (self._fallback_clip is not None and len(self._fallback_clip.sk_images) > 0)

    def _get_clip(self, page: int | None) -> tuple[_LoadedClip | None, bool]:
        if page is not None and page in self.vidu_clip_map:
            if page not in self._slide_cache:
                # Keep bounded clips in memory for RAM efficiency
                if len(self._slide_cache) >= self.max_cache:
                    oldest_key = next(iter(self._slide_cache))
                    del self._slide_cache[oldest_key]
                info = self.vidu_clip_map[page]
                self._slide_cache[page] = _LoadedClip(Path(info["fgr_path"]), Path(info["pha_path"]), bbox=info.get("bbox"))
            return self._slide_cache[page], True
        return self._fallback_clip, False

    def draw(
        self,
        canvas: sk.Canvas,
        theme: Theme,
        gt: float,
        presence: float = 1.0,
        slide_dx: float = 0.0,
        page: int | None = None,
        t_loc: float = 0.0,
    ) -> None:
        """Composite the lip-synced & gesture-synced teacher cleanly beside the 3D tilted screen."""
        if not self.available or presence <= 0.005:
            return
        clip, is_vidu_synced = self._get_clip(page)
        if clip is None or not clip.sk_images:
            return

        n = len(clip.sk_images)
        if is_vidu_synced:
            # Strictly 1:1 frame-locked to slide narration audio!
            idx = max(0, min(n - 1, int(round(t_loc * self.fps))))
        else:
            raw = int(round((gt + 2.2) * self.fps))
            period = max(1, 2 * (n - 1))
            m = raw % period
            idx = m if m < n else (period - m)

        img = clip.sk_images[idx]
        sw, sh = clip.frame_size

        # Match reference broadcast mid-thigh framing (head top ~y=132, cleanly cut at mid-thigh y=1080 — NO knees/feet/shoes!)
        if is_vidu_synced and clip.bbox:
            y_top = float(clip.bbox["y_top"])
            y_bot = float(clip.bbox["y_bot"])
            head_cx = float(clip.bbox["head_cx"])
            full_person_h = max(1.0, y_bot - y_top)
            vis_h_src = full_person_h * 0.715
            head_top_y = 132.0
            sc = (1080.0 - head_top_y) / vis_h_src
            dst_w = sw * sc
            dst_h = sh * sc
            anchor_x = 1628.0 + slide_dx
            dst_x = anchor_x - head_cx * sc
            dst_y = head_top_y - y_top * sc
            glow_cx, glow_cy = anchor_x, 540.0
        else:
            dst_h = 990.0
            dst_w = dst_h * (sw / float(sh))
            sway_x = 3.0 * math.sin(gt * 0.9)
            dst_x = 1140.0 + sway_x + slide_dx
            dst_y = 1080.0 - dst_h
            glow_cx, glow_cy = dst_x + dst_w * 0.54, dst_y + dst_h * 0.44

        # Soft ambient studio halo behind teacher so she separates crisply from deep backdrops
        p_glow = sk.Paint(AntiAlias=True)
        gr, gg, gb = _hex_rgb(theme.accent)
        p_glow.setShader(
            sk.GradientShader.MakeRadial(
                (glow_cx, glow_cy),
                430.0,
                [sk.Color(gr, gg, gb, int(32 * presence)), sk.Color(gr, gg, gb, 0)],
                [0.0, 1.0],
            )
        )
        canvas.drawCircle(glow_cx, glow_cy, 430.0, p_glow)

        pt = sk.Paint(AntiAlias=True)
        pt.setAlphaf(max(0.0, min(1.0, presence)))
        canvas.drawImageRect(
            img,
            sk.Rect.MakeXYWH(0, 0, sw, sh),
            sk.Rect.MakeXYWH(dst_x, dst_y, dst_w, dst_h),
            sk.SamplingOptions(sk.CubicResampler.Mitchell()),
            pt,
        )
