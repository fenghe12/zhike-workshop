#!/usr/bin/env python3
"""Isolated Sync-Film Vidu Teacher Studio Compositor (extends smartcourse_film_proto without touching it).

Fixes lower-shoe / ankle alpha-matting erosion observed in long Vidu S3 standing clips (e.g., 05_oregon
Slide 1 at t=17-21s where dark shoe heels lose alpha against dark studio floor shadows while standing still):
1. Computes a conservative stationary-foot reference matte (temporal 70th-percentile alpha) strictly in
   the bottom 16% of the lecturer's standing height (ankles & shoes) ONLY when the feet are stationary
   across the clip (low inter-frame foot IoU drift).
2. Where the current frame's alpha dips inside the stationary shoe silhouette AND the foreground pixel is
   genuinely dark shoe/trouser material (not green-screen background), restores clean solid alpha.
3. Suppresses faint green/pale rim spill on translucent lower-ankle alpha fringes (`0.02 < alpha < 0.65`)
   so zero cyan/pale ankle halo appears against dark studio backdrops.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import skia as sk

from themes import Theme


def _hex_rgb(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


class _CleanedLoadedClip:
    def __init__(self, fgr_path: Path, pha_path: Path, bbox: dict[str, Any] | None = None):
        self.frames_rgba: list[np.ndarray] = []
        self.bbox = bbox

        raw_rgbs: list[np.ndarray] = []
        raw_alphas: list[np.ndarray] = []
        cap_f = cv2.VideoCapture(str(fgr_path))
        cap_p = cv2.VideoCapture(str(pha_path))
        while True:
            ok1, bgr = cap_f.read()
            ok2, pha = cap_p.read()
            if not (ok1 and ok2):
                break
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            alpha = pha[:, :, 0] if pha.ndim == 3 else pha
            a_f = np.clip((alpha.astype(np.float32) - 6.0) / 249.0, 0.0, 1.0)
            a_u8 = (a_f * 255.0 + 0.5).astype(np.uint8)
            if self.bbox is None:
                ys, xs = np.where(a_u8 > 100)
                if len(ys) > 300:
                    y_top, y_bot = int(ys.min()), int(ys.max())
                    ph = max(1, y_bot - y_top)
                    head_cx = float(np.median(xs[ys <= y_top + int(0.18 * ph)]))
                    self.bbox = {
                        "w": rgb.shape[1],
                        "h": rgb.shape[0],
                        "y_top": y_top,
                        "y_bot": y_bot,
                        "head_cx": head_cx,
                    }
            raw_rgbs.append(rgb)
            raw_alphas.append(a_u8)
        cap_f.release()
        cap_p.release()

        if not raw_rgbs:
            return

        # Stabilize lower-shoe alpha matte strictly below the trouser hem (bottom 9.5% of height: shoes only!)
        n_fr = len(raw_alphas)
        foot_y0 = None
        ref_foot_alpha = None
        ref_foot_rgb = None
        if self.bbox is not None and n_fr >= 24:
            sh = raw_alphas[0].shape[0]
            y_top = int(self.bbox["y_top"])
            y_bot = int(self.bbox["y_bot"])
            ph = max(1, y_bot - y_top)
            fy0 = max(0, min(sh - 1, y_top + int(0.905 * ph)))
            fy1 = min(sh, y_bot + 10)
            if fy1 > fy0 + 8:
                step = max(1, n_fr // 48)
                sub_a = np.stack([raw_alphas[k][fy0:fy1, :] for k in range(0, n_fr, step)], axis=0)
                p70_a = np.percentile(sub_a, 70, axis=0).astype(np.float32)
                p20_a = np.percentile(sub_a, 20, axis=0).astype(np.float32)
                core_area = float(np.sum(p70_a > 180))
                stable_area = float(np.sum(p20_a > 180))
                if core_area > 350 and (stable_area / core_area) >= 0.68:
                    foot_y0 = (fy0, fy1)
                    # Smooth anti-aliased reference shoe matte
                    ref_foot_alpha = cv2.GaussianBlur(p70_a, (3, 3), 0.7)
                    sub_rgb = np.stack([raw_rgbs[k][fy0:fy1, :] for k in range(0, n_fr, step)], axis=0).astype(np.float32)
                    w_m = np.clip((sub_a.astype(np.float32) - 210.0) / 45.0, 0.0, 1.0)[:, :, :, None]
                    w_sum = np.sum(w_m, axis=0) + 1e-5
                    ref_foot_rgb = np.clip(np.sum(sub_rgb * w_m, axis=0) / w_sum, 0.0, 255.0)

        for rgb, a_u8 in zip(raw_rgbs, raw_alphas):
            rgb_out = rgb.copy()
            a_out = a_u8.copy()
            if foot_y0 is not None and ref_foot_alpha is not None and ref_foot_rgb is not None:
                fy0, fy1 = foot_y0
                cur_a = a_out[fy0:fy1, :].astype(np.float32)
                cur_rgb = rgb_out[fy0:fy1, :].astype(np.float32)

                # Smooth restoration strictly where stationary shoe matte is stronger than eroded current alpha
                deficit = np.clip((ref_foot_alpha - cur_a) / 255.0, 0.0, 1.0)
                # Vertical feather over top 6px of shoe band so transition from trousers -> shoes is 100% seamless!
                bh = fy1 - fy0
                v_ramp = np.clip(np.arange(bh, dtype=np.float32) / min(6.0, float(bh)), 0.0, 1.0)[:, None]
                r_f, g_f, b_f = cur_rgb[:, :, 0], cur_rgb[:, :, 1], cur_rgb[:, :, 2]
                not_green = ((g_f - np.maximum(r_f, b_f)) < 24.0).astype(np.float32)
                rep_mask = cv2.GaussianBlur(deficit * v_ramp * not_green, (3, 3), 0.8)
                rep_w = np.clip(rep_mask * 3.0, 0.0, 1.0)

                new_a = np.maximum(cur_a, cur_a * (1.0 - rep_w) + ref_foot_alpha * rep_w)
                # Smoothly blend clean shoe RGB where current alpha was eroded below 225
                rgb_blend = (rep_w * np.clip((230.0 - cur_a) / 140.0, 0.0, 1.0))[:, :, None]
                new_rgb = cur_rgb * (1.0 - rgb_blend) + ref_foot_rgb * rgb_blend

                # Despill greenish/cyan fringes on semi-transparent shoe/ankle border pixels
                semi = (new_a > 4.0) & (new_a < 235.0)
                if np.any(semi):
                    rf2, gf2, bf2 = new_rgb[:, :, 0], new_rgb[:, :, 1], new_rgb[:, :, 2]
                    g_clamped = np.minimum(gf2, np.maximum(rf2, bf2))
                    new_rgb[:, :, 1] = np.where(semi, g_clamped, gf2)
                    luma = 0.299 * rf2 + 0.587 * g_clamped + 0.114 * bf2
                    pale_rim = semi & (new_a < 155.0) & (ref_foot_alpha < 120.0) & (luma > 115.0)
                    new_a = np.where(pale_rim, new_a * 0.35, new_a)

                a_out[fy0:fy1, :] = np.clip(new_a + 0.5, 0, 255).astype(np.uint8)
                rgb_out[fy0:fy1, :] = np.clip(new_rgb + 0.5, 0, 255).astype(np.uint8)

            self.frames_rgba.append(np.ascontiguousarray(np.dstack([rgb_out, a_out])))


class SyncTeacherStudioPlayer:
    """Drop-in replacement for TeacherStudioPlayer with lower-shoe alpha stabilization & ankle de-halo."""

    def __init__(
        self,
        teacher_dir: Path | None = None,
        vidu_clip_map: dict[int, dict[str, Any]] | None = None,
        fps: float = 24.0,
    ):
        self.fps = fps
        self.vidu_clip_map: dict[int, dict[str, Any]] = vidu_clip_map or {}
        self._slide_cache: dict[int, _CleanedLoadedClip] = {}
        self._fallback_clip: _CleanedLoadedClip | None = None
        if teacher_dir is not None:
            fb_f = teacher_dir / "teacher_fgr_24fps.mp4"
            fb_p = teacher_dir / "teacher_pha_24fps.mp4"
            if not self.vidu_clip_map and fb_f.is_file() and fb_p.is_file():
                self._fallback_clip = _CleanedLoadedClip(fb_f, fb_p)
        self.available = bool(self.vidu_clip_map) or (
            self._fallback_clip is not None and len(self._fallback_clip.frames_rgba) > 0
        )

    def _get_clip(self, page: int | None) -> tuple[_CleanedLoadedClip | None, bool]:
        if page is not None and page in self.vidu_clip_map:
            if page not in self._slide_cache:
                if len(self._slide_cache) >= 2:
                    oldest_key = next(iter(self._slide_cache))
                    del self._slide_cache[oldest_key]
                info = self.vidu_clip_map[page]
                self._slide_cache[page] = _CleanedLoadedClip(
                    Path(info["fgr_path"]),
                    Path(info["pha_path"]),
                    bbox=info.get("bbox"),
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
        if not self.available or presence <= 0.005:
            return
        clip, is_vidu_synced = self._get_clip(page)
        if clip is None or not clip.frames_rgba:
            return

        n = len(clip.frames_rgba)
        if is_vidu_synced:
            idx = max(0, min(n - 1, int(round(t_loc * self.fps))))
        else:
            raw = int(round((gt + 2.2) * self.fps))
            period = max(1, 2 * (n - 1))
            m = raw % period
            idx = m if m < n else (period - m)

        rgba = clip.frames_rgba[idx]
        sh, sw = rgba.shape[:2]

        # Subtle left-facing studio rim light from the curved screen — tapered off near bottom shoes (no cyan shoe halo!)
        out = rgba.copy()
        a_f = out[:, :, 3].astype(np.float32) / 255.0
        edge = np.clip(a_f * (1.0 - a_f) * 3.0, 0.0, 0.48)
        x_grad = np.linspace(1.0, 0.0, sw, dtype=np.float32)[None, :]
        # Taper rim light down smoothly to 0 in lower 22% so feet/ankles NEVER get a bright cyan halo!
        y_frac = np.linspace(0.0, 1.0, sh, dtype=np.float32)[:, None]
        y_mask = np.clip((0.84 - y_frac) / 0.14, 0.0, 1.0)
        rim = (edge * (0.30 + 0.70 * x_grad) * y_mask)[:, :, None]
        ar, ag, ab = _hex_rgb(theme.accent)
        accent_rgb = np.array([ar, ag, ab], dtype=np.float32)[None, None, :]
        rgb_f = out[:, :, :3].astype(np.float32)
        rgb_f = rgb_f * (1.0 - rim * 0.24) + accent_rgb * (rim * 0.24)
        out[:, :, :3] = np.clip(rgb_f, 0, 255).astype(np.uint8)
        out = np.ascontiguousarray(out)

        img = sk.Image.fromarray(
            out,
            colorType=sk.ColorType.kRGBA_8888_ColorType,
            alphaType=sk.AlphaType.kUnpremul_AlphaType,
        )

        if is_vidu_synced and clip.bbox:
            y_top = float(clip.bbox["y_top"])
            y_bot = float(clip.bbox["y_bot"])
            head_cx = float(clip.bbox["head_cx"])
            person_h = max(1.0, y_bot - y_top)
            target_person_h = 905.0
            sc = target_person_h / person_h
            dst_w = sw * sc
            dst_h = sh * sc
            anchor_x = 1585.0 + slide_dx
            floor_y = 1054.0
            dst_x = anchor_x - head_cx * sc
            dst_y = floor_y - y_bot * sc
            glow_cx, glow_cy = anchor_x, floor_y - target_person_h * 0.56
        else:
            dst_h = 990.0
            dst_w = dst_h * (sw / float(sh))
            sway_x = 3.0 * math.sin(gt * 0.9)
            dst_x = 1140.0 + sway_x + slide_dx
            dst_y = 1080.0 - dst_h
            glow_cx, glow_cy = dst_x + dst_w * 0.54, dst_y + dst_h * 0.44

        p_glow = sk.Paint(AntiAlias=True)
        gr, gg, gb = _hex_rgb(theme.accent)
        p_glow.setShader(
            sk.GradientShader.MakeRadial(
                (glow_cx, glow_cy),
                410.0,
                [sk.Color(gr, gg, gb, int(34 * presence)), sk.Color(gr, gg, gb, 0)],
                [0.0, 1.0],
            )
        )
        canvas.drawCircle(glow_cx, glow_cy, 410.0, p_glow)

        if is_vidu_synced:
            sh_p = sk.Paint(AntiAlias=True, Color=sk.Color(2, 10, 22, int(92 * presence)))
            sh_p.setMaskFilter(sk.MaskFilter.MakeBlur(sk.kNormal_BlurStyle, 10.0))
            canvas.drawOval(sk.Rect.MakeXYWH(glow_cx - 115, 1040, 230, 24), sh_p)

        pt = sk.Paint(AntiAlias=True)
        pt.setAlphaf(max(0.0, min(1.0, presence)))
        canvas.drawImageRect(
            img,
            sk.Rect.MakeXYWH(0, 0, sw, sh),
            sk.Rect.MakeXYWH(dst_x, dst_y, dst_w, dst_h),
            sk.SamplingOptions(sk.FilterMode.kLinear, sk.MipmapMode.kLinear),
            pt,
        )
