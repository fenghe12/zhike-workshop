#!/usr/bin/env python3
"""Matted realistic Vidu S3 digital-human studio teacher compositor (audio-synced & gesture-synced)."""
from __future__ import annotations

import json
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


def _diffuse_rgb(rgb_f: np.ndarray, core_mask: np.ndarray, iters: int = 9) -> np.ndarray:
    """Propagate pure interior foreground RGB outward into semi-transparent boundary rims (never black 0)."""
    cur_w = core_mask.astype(np.float32)
    cur_rgb = rgb_f * cur_w[:, :, None]
    for _ in range(iters):
        sum_rgb = cv2.GaussianBlur(cur_rgb, (5, 5), 1.2, borderType=cv2.BORDER_REPLICATE)
        sum_w = cv2.GaussianBlur(cur_w, (5, 5), 1.2, borderType=cv2.BORDER_REPLICATE)
        valid = (cur_w < 0.5) & (sum_w > 1e-4)
        if valid.any():
            cur_rgb[valid] = sum_rgb[valid] / sum_w[valid, None]
            cur_w[valid] = 1.0
    return np.where(cur_w[:, :, None] > 0.5, cur_rgb, rgb_f)


def _clean_studio_matte_premul(rgb: np.ndarray, alpha_u8: np.ndarray, bbox: dict[str, Any]) -> np.ndarray:
    """V6e Topological Class-Separated Guided Studio Matte.

    Eliminates hand thumb-index webbing, fingertip pinholes/white stubs, pale motion-blur finger halos,
    white silk blouse edge bites, ear-lobe notches, and ponytail/collar/cuff specks:
    1. Topological boundary guard confines wall removal to the outer silhouette (`dist_bg<=9.5 | alpha<242`),
       making interior holes in the white blouse, waistband, or foreground hands impossible.
    2. Scale-invariant warm-skin detector protects both sunlit palms and shaded finger undersides while
       excluding desaturated beige-gray studio-wall webs between thumb and forefinger.
    3. Semi-transparent finger-web cleanup (`alpha<246`) cleanly carves concave finger gaps and fingertip stubs
       without ever punching pinholes into solid opaque fingernails or specular fingertips (`alpha==255`).
    4. RGB-guided alpha refinement + connected-component speck removal yields smooth ear and finger silhouettes.
    5. Class-separated foreground RGB diffusion (`rgb_skin_ext` vs `rgb_body_ext`) + pale-rim flesh restoration
       removes studio-wall gray contamination with zero dark-fabric bleeding onto fingers.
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
    warm_ratio = warmth / np.maximum(luma, 30.0)
    chroma_ratio = chroma / np.maximum(luma, 30.0)

    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))

    dist_bg = cv2.distanceTransform((alpha_u8 >= 180).astype(np.uint8), cv2.DIST_L2, 5)
    yy, xx = np.ogrid[:h, :w]

    # Topological guard: studio-wall leaks only exist near the outer silhouette or where RVM alpha dips
    near_outer_bg = (dist_bg <= 9.5) | (alpha_u8 < 242)

    # 1. Scale-invariant warm skin detector (covers bright palms & shaded finger undersides; excludes gray webs)
    rich_skin = (
        (warmth >= 14.0)
        & (warm_ratio >= 0.160)
        & (r >= g + 3.0)
        & (luma >= 50.0)
    ).astype(np.uint8)

    solid_skin_interior = (
        (alpha_u8 >= 240)
        & (
            (rich_skin > 0)
            | ((cv2.dilate(rich_skin, k5) > 0) & (luma >= 72.0) & (warmth >= 6.0))
        )
    ).astype(np.uint8)
    solid_skin_closed = cv2.morphologyEx(solid_skin_interior, cv2.MORPH_CLOSE, k5) & (alpha_u8 >= 238).astype(np.uint8)

    # 2. Protected anatomical cores (white silk blouse excludes rich_skin so gesturing hands stay skin)
    in_face_core = (
        (yy >= y_top + 0.04 * ph)
        & (yy <= y_top + 0.20 * ph)
        & (xx >= head_cx - 42)
        & (xx <= head_cx + 42)
        & (dist_bg > 7.5)
    )
    in_blouse_core = (
        (yy > y_top + 0.18 * ph)
        & (yy <= y_top + 0.58 * ph)
        & (xx >= head_cx - 102)
        & (xx <= head_cx + 80)
        & (alpha_u8 >= 238)
        & (dist_bg > 3.5)
        & (luma > 120.0)
        & (rich_skin == 0)
    )
    protected = (~near_outer_bg) | in_face_core | in_blouse_core | (rich_skin > 0) | (solid_skin_closed > 0)

    # 3A. Key out trapped neutral light-gray studio wall slits only within outer boundary zone
    luma_thresh = np.where(yy <= int(y_top + 0.48 * ph), 82.0, 136.0).astype(np.float32)
    wall_luma = np.clip((luma - luma_thresh) / 24.0, 0.0, 1.0)
    wall_neutral = np.clip((25.0 - chroma) / 10.0, 0.0, 1.0) * np.clip((21.0 - warmth) / 9.0, 0.0, 1.0)
    trapped_wall = wall_luma * wall_neutral * (~protected).astype(np.float32)

    # 3B. Key out warm-tinted semi-transparent studio-wall webbing in concave thumb/finger gaps & tip stubs
    is_web_zone = (alpha_u8 < 246) & (~(in_face_core | in_blouse_core)) & (yy > y_top + 0.24 * ph)
    web_luma = np.clip((luma - 140.0) / 26.0, 0.0, 1.0)
    web_desat = np.clip((0.170 - warm_ratio) / 0.030, 0.0, 1.0) * np.clip((0.186 - chroma_ratio) / 0.036, 0.0, 1.0)
    web_alpha_w = np.clip((246.0 - alpha_u8.astype(np.float32)) / 24.0, 0.0, 1.0)
    finger_web = web_luma * web_desat * web_alpha_w * is_web_zone.astype(np.float32)

    wall_kill = np.maximum(trapped_wall, finger_web)
    a01 = np.clip((alpha_u8.astype(np.float32) / 255.0) * (1.0 - wall_kill), 0.0, 1.0)

    # Close any 1px pinhole strictly inside solid foreground
    a01_closed = cv2.morphologyEx(a01, cv2.MORPH_CLOSE, k3)
    in_solid_seam = (alpha_u8 >= 242) & (dist_bg >= 2.2) & (wall_kill < 0.85)
    a01 = np.where(in_solid_seam, np.maximum(a01, a01_closed), a01)

    # 4. RGB-guided alpha refinement on outer transition band
    a_guided = _guided_filter_luma(rgb_f / 255.0, a01, r=2, eps=1.2e-3)
    band = (a01 > 0.04) & (a01 < 0.96)
    a_ref = np.where(band, 0.50 * a01 + 0.50 * a_guided, a01)

    # 5. Smooth anti-aliased alpha curve + tiny floating-speck removal
    skin_soft = cv2.GaussianBlur(np.maximum(rich_skin, solid_skin_closed).astype(np.float32), (3, 3), 0.6)
    a_lo = 0.28 * skin_soft + 0.42 * (1.0 - skin_soft)
    a_hi = 0.91 * skin_soft + 0.95 * (1.0 - skin_soft)
    a_clean = np.clip((a_ref - a_lo) / np.maximum(0.15, a_hi - a_lo), 0.0, 1.0)
    a_clean = a_clean * a_clean * (3.0 - 2.0 * a_clean) * 0.40 + a_clean * 0.60

    bin_m = (a_clean > 0.08).astype(np.uint8)
    num_lbl, labels, stats, _ = cv2.connectedComponentsWithStats(bin_m, connectivity=8)
    if num_lbl > 2:
        keep_lbl = np.zeros(num_lbl, dtype=np.uint8)
        for li in range(1, num_lbl):
            if stats[li, cv2.CC_STAT_AREA] >= 18:
                keep_lbl[li] = 1
        a_clean *= keep_lbl[labels].astype(np.float32)

    # 6. Class-separated foreground RGB decontamination (pure skin rim vs pure body rim)
    solid = ((a_clean >= 0.92) & (wall_kill < 0.05)).astype(np.uint8)
    dist_in = cv2.distanceTransform(solid, cv2.DIST_L2, 5)

    core_skin = cv2.erode((solid & rich_skin).astype(np.uint8), k3, iterations=1)
    core_skin = np.maximum(core_skin, (solid & (warm_ratio >= 0.205) & (warmth >= 28.0)).astype(np.uint8))
    core_body = cv2.erode((solid & (1 - rich_skin)).astype(np.uint8), k3, iterations=2)

    rgb_skin_ext = _diffuse_rgb(rgb_f, core_skin, iters=9)
    rgb_body_ext = _diffuse_rgb(rgb_f, core_body, iters=9)

    any_skin = np.maximum(rich_skin, solid_skin_closed)
    near_skin = cv2.GaussianBlur(cv2.dilate(any_skin, k5).astype(np.float32), (5, 5), 1.0)
    is_dark_fabric = (luma < 48.0) & (warmth < 5.0) & (any_skin == 0)
    skin_w = np.clip(near_skin, 0.0, 1.0) * (~in_blouse_core).astype(np.float32) * (~is_dark_fabric).astype(np.float32)
    skin_w = np.where(any_skin > 0, 1.0, skin_w)
    ext_rgb = rgb_skin_ext * skin_w[:, :, None] + rgb_body_ext * (1.0 - skin_w[:, :, None])

    edge_px = 1.8 * skin_w + 2.6 * (1.0 - skin_w)
    interior_keep = np.clip((dist_in - edge_px) / 1.6, 0.0, 1.0)

    pale_skin_rim = (
        (skin_w > 0.35)
        & (dist_in <= 4.0)
        & (luma > 145.0)
        & (warm_ratio < 0.185)
    ).astype(np.float32)
    pale_skin_rim = cv2.GaussianBlur(pale_skin_rim, (3, 3), 0.7)
    eff_keep = interior_keep * (1.0 - 0.85 * pale_skin_rim)
    clean_rgb = rgb_f * eff_keep[:, :, None] + ext_rgb * (1.0 - eff_keep[:, :, None])

    premul = np.empty((h, w, 4), dtype=np.uint8)
    premul[:, :, :3] = np.clip(clean_rgb * a_clean[:, :, None] + 0.5, 0, 255).astype(np.uint8)
    premul[:, :, 3] = np.clip(a_clean * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(premul)


def _direct_hq_matte_premul(rgb: np.ndarray, alpha_u8: np.ndarray) -> np.ndarray:
    """Fast direct premultiplied RGBA conversion for pre-decontaminated BiRefNet / ViTMatte clips."""
    h, w = alpha_u8.shape
    a01 = alpha_u8.astype(np.float32) / 255.0
    premul = np.empty((h, w, 4), dtype=np.uint8)
    premul[:, :, :3] = np.clip(rgb.astype(np.float32) * a01[:, :, None] + 0.5, 0, 255).astype(np.uint8)
    premul[:, :, 3] = alpha_u8
    return np.ascontiguousarray(premul)


def _infer_clip_meta(fgr_path: Path) -> dict[str, Any]:
    """Read sibling `<clip_id>_meta.json` if present (provides matte_backend and bbox automatically)."""
    stem = fgr_path.stem
    base = stem[:-4] if stem.endswith("_fgr") else stem
    meta_p = fgr_path.with_name(f"{base}_meta.json")
    if meta_p.is_file():
        try:
            return json.loads(meta_p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


class _LoadedClip:
    def __init__(
        self,
        fgr_path: Path,
        pha_path: Path,
        bbox: dict[str, Any] | None = None,
        matte_backend: str | None = None,
    ):
        self.sk_images: list[sk.Image] = []
        self.frame_size: tuple[int, int] = (576, 1008)
        meta = _infer_clip_meta(fgr_path)
        self.bbox = bbox if bbox is not None else meta.get("bbox")
        self.matte_backend = (matte_backend or meta.get("matte_backend") or "rvm").strip().lower()
        use_direct_hq = self.matte_backend in ("birefnet", "birefnet_vitmatte")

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
            if use_direct_hq:
                premul = _direct_hq_matte_premul(rgb, alpha)
            else:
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
                self._slide_cache[page] = _LoadedClip(
                    Path(info["fgr_path"]),
                    Path(info["pha_path"]),
                    bbox=info.get("bbox"),
                    matte_backend=info.get("matte_backend"),
                )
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
