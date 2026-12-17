"""Temporal video matting (RobustVideoMatting) with foreground color despill,
soft contact shadow, seamless Full-Canvas Whiteboard Fusion (Mode A),
Photorealistic Lecture-Hall Smart-Screen Embedding (Mode B), and Dual-Stream export.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _ffmpeg_bin() -> str:
    for p in (
        os.environ.get("SMARTCOURSE_FFMPEG"),
        "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2",
        "/root/fh2/smartcourse/envs/manim/bin/ffmpeg",
    ):
        if p and os.path.isfile(p):
            return p
    return "ffmpeg"


def _find_cjk_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in (
        "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/fonts/cjk.otf",
        "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/fonts/NotoSansCJKsc-Regular.otf",
        "/root/fh2/smartcourse/system/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ):
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def parse_srt(srt_path: Path) -> List[Dict[str, Any]]:
    if not srt_path.is_file():
        return []
    text = srt_path.read_text(encoding="utf-8", errors="ignore").strip()
    entries: List[Dict[str, Any]] = []
    for block in text.split("\n\n"):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        ts_line = lines[1] if "-->" in lines[1] else (lines[0] if "-->" in lines[0] else "")
        if "-->" not in ts_line:
            continue
        body_idx = lines.index(ts_line) + 1
        caption = " ".join(lines[body_idx:]).strip()
        if not caption:
            continue

        def _to_sec(s: str) -> float:
            s = s.strip().replace(",", ".")
            h, m, rest = s.split(":")
            return int(h) * 3600 + int(m) * 60 + float(rest)

        a, b = ts_line.split("-->")
        entries.append({"start": _to_sec(a), "end": _to_sec(b), "text": caption})
    return entries


class TemporalVideoMatter:
    """Recurrent RobustVideoMatting wrapper with cyclorama foreground color unmixing."""

    def __init__(self, models_dir: Path | str, device: Optional[str] = None) -> None:
        import torch

        self.torch = torch
        models_dir = Path(models_dir)
        cand_r50 = models_dir / "rvm_resnet50_fp32.torchscript"
        cand_mbv3 = models_dir / "rvm_mobilenetv3_fp32.torchscript"
        weight_path = cand_r50 if (cand_r50.is_file() and cand_r50.stat().st_size > 80_000_000) else cand_mbv3
        if not weight_path.is_file():
            raise FileNotFoundError(f"Missing RVM weights in {models_dir}")

        if device is None:
            use_cuda = torch.cuda.is_available() and os.environ.get("CUDA_VISIBLE_DEVICES", "") != ""
            device = "cuda:0" if use_cuda else "cpu"
        self.device = torch.device(device)
        self.model = torch.jit.load(str(weight_path), map_location=self.device).eval()
        self.rec: List[Optional[Any]] = [None, None, None, None]
        self.bg_bgr_prior: Optional[np.ndarray] = None

    def reset(self) -> None:
        self.rec = [None, None, None, None]
        self.bg_bgr_prior = None

    def matte_frame(self, bgr: np.ndarray, downsample_ratio: float = 0.4) -> Tuple[np.ndarray, np.ndarray]:
        """Return (despilled_fg_bgr uint8 HxWx3, clean_alpha float32 HxW in [0, 1])."""
        torch = self.torch
        if self.bg_bgr_prior is None:
            # Sample studio cyclorama color from top-left and top-right clean corners
            tl = bgr[12:72, 12:92].reshape(-1, 3).astype(np.float32)
            tr = bgr[12:72, -92:-12].reshape(-1, 3).astype(np.float32)
            self.bg_bgr_prior = np.median(np.vstack([tl, tr]), axis=0)

        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        src = torch.from_numpy(rgb).to(self.device, dtype=torch.float32).permute(2, 0, 1).unsqueeze(0) / 255.0
        with torch.inference_mode():
            fgr, pha, *self.rec = self.model(src, *self.rec, downsample_ratio)
        alpha = pha[0, 0].detach().cpu().numpy().astype(np.float32)
        fgr_rgb = (fgr[0].permute(1, 2, 0).detach().cpu().numpy().clip(0.0, 1.0) * 255.0).astype(np.float32)
        fgr_bgr = fgr_rgb[:, :, ::-1]

        # Refine soft edge contrast & solidify semi-transparent hair core while removing 1-2px pale studio halo
        alpha = np.clip((alpha - 0.11) / 0.82, 0.0, 1.0).astype(np.float32)
        # 1px morphological erosion strictly on thin translucent halo rim (alpha < 0.78) removes white shoe/finger fringe
        eroded = cv2.erode(alpha, np.ones((3, 3), np.uint8), iterations=1)
        alpha = np.where(alpha < 0.78, np.minimum(alpha, eroded), alpha).astype(np.float32)
        # Guarantee zero bleed from raw bottom-right cyclorama corner watermark
        h_a, w_a = alpha.shape[:2]
        alpha[max(0, h_a - int(round(h_a * 0.08))) :, max(0, w_a - int(round(w_a * 0.21))) :] = 0.0
        bg = self.bg_bgr_prior.reshape(1, 1, 3)
        raw_f = bgr.astype(np.float32)
        denom = np.maximum(alpha[:, :, None], 0.24)
        unmixed = np.clip((raw_f - (1.0 - alpha[:, :, None]) * bg) / denom, 0.0, 255.0)
        # Strong color decontamination (88%) on partial-alpha edge band eliminates dark-card fingertip pale fringe
        edge_w = ((alpha > 0.04) & (alpha < 0.93)).astype(np.float32)[:, :, None]
        clean_fg = np.clip(fgr_bgr * (1.0 - 0.94 * edge_w) + unmixed * (0.94 * edge_w), 0.0, 255.0).astype(np.uint8)
        return clean_fg, alpha


def _overlay_matted_person(
    canvas_bgr: np.ndarray,
    fg_bgr: np.ndarray,
    alpha: np.ndarray,
    *,
    target_height: int,
    anchor_center_x: int,
    y_bottom: int = 1080,
    shadow_offset: Tuple[int, int] = (-16, 10),
    shadow_opacity: float = 0.15,
    src_person_cx_ratio: float = 0.625,
    floor_contact_shadow: bool = False,
) -> np.ndarray:
    """Composite matted 16:9 lecturer onto 1920x1080 canvas with realistic contact shadow."""
    H, W = canvas_bgr.shape[:2]
    sh, sw = fg_bgr.shape[:2]
    scale = target_height / float(sh)
    nw, nh = int(round(sw * scale)), int(round(sh * scale))
    fg_rs = cv2.resize(fg_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    al_rs = cv2.resize(alpha, (nw, nh), interpolation=cv2.INTER_LINEAR)

    # Align source person reference center (x ~ 0.625 of 1280) to anchor_center_x on 1920 canvas
    x0 = int(round(anchor_center_x - nw * src_person_cx_ratio))
    y0 = int(round(y_bottom - nh))

    out = canvas_bgr.copy()

    # Restrict blending to tight non-zero alpha bounding box (identical output, ~5x faster on 1080p!)
    nz_y, nz_x = np.where(al_rs > 0.004)
    if len(nz_x) == 0:
        return out
    bx0, bx1 = max(0, int(nz_x.min()) - 28), min(nw, int(nz_x.max()) + 29)
    by0, by1 = max(0, int(nz_y.min()) - 28), min(nh, int(nz_y.max()) + 29)
    al_crop = al_rs[by0:by1, bx0:bx1]
    fg_crop = fg_rs[by0:by1, bx0:bx1]
    cw, ch = bx1 - bx0, by1 - by0
    ox0, oy0 = x0 + bx0, y0 + by0

    # 1. Soft wall drop shadow (for full-body floor standing, taper wall shadow to zero near floor/shoes
    # so no downward-shifted floating shadow ever leaks beneath the heels or soles!)
    sx0, sy0 = ox0 + shadow_offset[0], oy0 + shadow_offset[1]
    sh_small = cv2.resize(al_crop, (max(4, cw // 4), max(4, ch // 4)), interpolation=cv2.INTER_AREA)
    sh_small = cv2.GaussianBlur(sh_small, (0, 0), sigmaX=3.75, sigmaY=3.75) * float(shadow_opacity)
    sh_blur = cv2.resize(sh_small, (cw, ch), interpolation=cv2.INTER_LINEAR)
    if floor_contact_shadow:
        # Smoothly zero out vertical wall shadow across the lower shins/ankles/shoes (bottom ~22% of crop)
        fade_end = max(1, ch - 115)
        fade_start = max(0, ch - 230)
        if fade_end > fade_start:
            ramp = np.ones((ch, 1), dtype=np.float32)
            ramp[fade_start:fade_end, 0] = np.linspace(1.0, 0.0, fade_end - fade_start, dtype=np.float32)
            ramp[fade_end:, 0] = 0.0
            sh_blur = sh_blur * ramp
    cx0, cy0 = max(0, sx0), max(0, sy0)
    cx1, cy1 = min(W, sx0 + cw), min(H, sy0 + ch)
    if cx1 > cx0 and cy1 > cy0:
        sub_s = sh_blur[cy0 - sy0 : cy1 - sy0, cx0 - sx0 : cx1 - sx0][:, :, None]
        roi = out[cy0:cy1, cx0:cx1].astype(np.float32) * (1.0 - sub_s)
        out[cy0:cy1, cx0:cx1] = np.clip(roi, 0.0, 255.0).astype(np.uint8)

    # 1b. Physically grounded per-shoe contour contact AO + floor-plane cast shadow (tracks BOTH heels & toes!)
    if floor_contact_shadow:
        foot_band_h = min(ch, 125)
        y_band0 = ch - foot_band_h
        foot_al = al_crop[y_band0:, :]
        # Find lowest opaque shoe pixel in every column to trace exact heel + arch + toe contact curve
        solid = foot_al > 0.42
        has_foot = solid.any(axis=0)
        xs = np.where(has_foot)[0]
        if len(xs) >= 10:
            # Lowest row index per column within foot_al
            rev_idx = np.argmax(solid[::-1, xs], axis=0)
            y_sole_local = (foot_band_h - 1) - rev_idx  # exact sole/heel bottom y per column
            # Filter out stray upper-leg edges far above the real foot contact plane
            y_floor_max = int(np.percentile(y_sole_local, 97))
            keep = y_sole_local >= (y_floor_max - 58)
            xs_k = xs[keep]
            ys_k = y_sole_local[keep]
            if len(xs_k) >= 8:
                # Build tight local shadow canvas covering the foot region with padding
                pad_x, pad_y = 64, 42
                gx_min = max(0, ox0 + int(xs_k.min()) - pad_x)
                gx_max = min(W, ox0 + int(xs_k.max()) + pad_x)
                gy_min = max(0, oy0 + y_band0 + int(ys_k.min()) - pad_y)
                gy_max = min(H, oy0 + y_band0 + int(ys_k.max()) + pad_y)
                sw_f, sh_f = gx_max - gx_min, gy_max - gy_min
                if sw_f > 8 and sh_f > 8:
                    ao_mask = np.zeros((sh_f, sw_f), dtype=np.float32)
                    cast_mask = np.zeros((sh_f, sw_f), dtype=np.float32)
                    for lx, ly in zip(xs_k, ys_k):
                        gx = ox0 + int(lx) - gx_min
                        gy = oy0 + y_band0 + int(ly) - gy_min
                        # Tight contact AO right at sole/heel contact line (-1..+4 px vertically)
                        y_a0 = max(0, gy - 1)
                        y_a1 = min(sh_f, gy + 5)
                        ao_mask[y_a0:y_a1, gx] = 1.0
                        # Perspective cast shadow spreading slightly behind/leftward from each heel & sole
                        y_c0 = max(0, gy - 5)
                        y_c1 = min(sh_f, gy + 8)
                        x_c0 = max(0, gx - 10)
                        x_c1 = min(sw_f, gx + 5)
                        cast_mask[y_c0:y_c1, x_c0:x_c1] = np.maximum(cast_mask[y_c0:y_c1, x_c0:x_c1], 0.85)
                    # Layer 1: tight dark contact crease under heels & soles (eliminates floating look!)
                    ao_blur = cv2.GaussianBlur(ao_mask, (0, 0), sigmaX=4.0, sigmaY=2.4)
                    ao_blur = np.clip(ao_blur * 0.68, 0.0, 0.66)
                    # Layer 2: broader soft ambient floor shadow around both shoes
                    cast_blur = cv2.GaussianBlur(cast_mask, (0, 0), sigmaX=18.0, sigmaY=7.5)
                    cast_blur = np.clip(cast_blur * 0.34, 0.0, 0.34)
                    # Layer 3: wide gentle under-stance floor shading bridging both feet naturally
                    f_cx_l = 0.5 * (float(xs_k.min()) + float(xs_k.max())) + ox0 - gx_min
                    f_cy_l = float(np.median(ys_k)) + oy0 + y_band0 - gy_min + 2.0
                    f_rx_l = max(46.0, 0.58 * float(xs_k.max() - xs_k.min()) + 24.0)
                    f_ry_l = max(13.0, 0.19 * f_rx_l)
                    yy, xx = np.mgrid[0:sh_f, 0:sw_f]
                    d2 = ((xx - f_cx_l) / f_rx_l) ** 2 + ((yy - f_cy_l) / f_ry_l) ** 2
                    stance_blur = (0.20 * np.exp(-1.7 * d2)).astype(np.float32)
                    # Combine shadow attenuation multiplicatively (physically grounded, never clipped black)
                    att = (1.0 - ao_blur) * (1.0 - cast_blur) * (1.0 - stance_blur)
                    roi_f = out[gy_min:gy_max, gx_min:gx_max].astype(np.float32) * att[:, :, None]
                    out[gy_min:gy_max, gx_min:gx_max] = np.clip(roi_f, 0.0, 255.0).astype(np.uint8)

    # 2. Foreground alpha composite inside tight bbox
    vx0, vy0 = max(0, ox0), max(0, oy0)
    vx1, vy1 = min(W, ox0 + cw), min(H, oy0 + ch)
    if vx1 > vx0 and vy1 > vy0:
        sub_fg = fg_crop[vy0 - oy0 : vy1 - oy0, vx0 - ox0 : vx1 - ox0].astype(np.float32)
        sub_al = al_crop[vy0 - oy0 : vy1 - oy0, vx0 - ox0 : vx1 - ox0][:, :, None]
        roi = out[vy0:vy1, vx0:vx1].astype(np.float32)
        out[vy0:vy1, vx0:vx1] = np.clip(roi * (1.0 - sub_al) + sub_fg * sub_al, 0.0, 255.0).astype(np.uint8)

    return out


_SUBTITLE_PILL_CACHE: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}


def render_clean_subtitle(frame_bgr: np.ndarray, text: str, *, center_x: int = 690, y_bottom: int = 1048) -> np.ndarray:
    text = text.strip()
    if not text:
        return frame_bgr
    cached = _SUBTITLE_PILL_CACHE.get(text)
    if cached is None:
        font = _find_cjk_font(28)
        dummy = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        bbox = ImageDraw.Draw(dummy).textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        pad_x, pad_y = 26, 13
        pw, ph = tw + 2 * pad_x, th + 2 * pad_y
        pill = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        draw = ImageDraw.Draw(pill)
        draw.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=14, fill=(17, 24, 34, 196))
        draw.text((pad_x, pad_y - bbox[1]), text, font=font, fill=(248, 250, 252, 255))
        arr = np.array(pill, dtype=np.float32)
        bgr_pill = arr[:, :, [2, 1, 0]]
        alpha_pill = arr[:, :, 3:4] / 255.0
        cached = (bgr_pill, alpha_pill)
        _SUBTITLE_PILL_CACHE[text] = cached
    bgr_pill, alpha_pill = cached
    ph, pw = bgr_pill.shape[:2]
    H, W = frame_bgr.shape[:2]
    x0 = max(36, min(W - 36 - pw, center_x - pw // 2))
    y0 = max(0, y_bottom - ph)
    x1, y1 = min(W, x0 + pw), min(H, y0 + ph)
    cw, ch = x1 - x0, y1 - y0
    if cw <= 0 or ch <= 0:
        return frame_bgr
    out = frame_bgr.copy()
    roi = out[y0:y1, x0:x1].astype(np.float32)
    blended = roi * (1.0 - alpha_pill[:ch, :cw]) + bgr_pill[:ch, :cw] * alpha_pill[:ch, :cw]
    out[y0:y1, x0:x1] = np.clip(blended, 0.0, 255.0).astype(np.uint8)
    return out


def fit_slide_into_screen(wb_fr: np.ndarray, sw: int, sh: int, crop_box: Tuple[int, int, int, int] = (32, 22, 1348, 965)) -> np.ndarray:
    """Aspect-preserving fit of active whiteboard region onto physical smart-screen rect with matched backdrop."""
    x0, y0, x1, y1 = crop_box
    H, W = wb_fr.shape[:2]
    crop = wb_fr[max(0, y0):min(H, y1), max(0, x0):min(W, x1)]
    ch, cw = crop.shape[:2]
    bg_col = wb_fr[-16:, -16:].reshape(-1, 3).mean(axis=0).astype(np.uint8)
    panel = np.empty((sh, sw, 3), dtype=np.uint8)
    panel[:, :] = bg_col
    scale = min(sw / float(cw), sh / float(ch))
    nw, nh = max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))
    rs = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA)
    ox, oy = (sw - nw) // 2, (sh - nh) // 2
    panel[oy : oy + nh, ox : ox + nw] = rs
    return panel


def composite_whiteboard_and_stage_videos(
    *,
    whiteboard_video: Path,
    avatar_video_16x9: Path,
    stage_bg_png: Path,
    stage_screen_rect: Sequence[int],
    audio_wav: Path,
    subtitles_srt: Optional[Path],
    out_whiteboard_fusion_mp4: Path,
    out_stage_embedded_mp4: Path,
    out_panorama_lecturer_mp4: Optional[Path] = None,
    models_dir: Path,
    fps: int = 30,
    framing: str = "halfbody",
    src_person_cx_ratio: Optional[float] = None,
) -> Dict[str, Any]:
    """Single-pass temporal RVM matting producing BOTH:
    1) Mode A: Full-canvas seamless whiteboard fusion (whiteboard_fusion)
    2) Mode B: Photorealistic lecture-hall smart-screen embedded (stage_screen_embedded)
    3) Optional clean panoramic lecturer 1080p stream for dual-stream playback.
    """
    stage_bg = cv2.imread(str(stage_bg_png))
    if stage_bg is None or stage_bg.shape[:2] != (1080, 1920):
        raise ValueError(f"Expected 1920x1080 stage background at {stage_bg_png}")
    sx, sy, sw, sh = map(int, stage_screen_rect)

    wb_cap = cv2.VideoCapture(str(whiteboard_video))
    av_cap = cv2.VideoCapture(str(avatar_video_16x9))
    if not (wb_cap.isOpened() and av_cap.isOpened()):
        raise ValueError("Cannot open whiteboard or avatar video")

    total = min(int(wb_cap.get(cv2.CAP_PROP_FRAME_COUNT)), int(av_cap.get(cv2.CAP_PROP_FRAME_COUNT)))
    subs = parse_srt(subtitles_srt) if subtitles_srt else []
    matter = TemporalVideoMatter(models_dir)

    for p in (out_whiteboard_fusion_mp4, out_stage_embedded_mp4, out_panorama_lecturer_mp4):
        if p is not None:
            p.parent.mkdir(parents=True, exist_ok=True)

    def _open_enc(dst: Path) -> subprocess.Popen:
        cmd = [
            _ffmpeg_bin(), "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "1920x1080", "-r", str(fps), "-i", "pipe:0",
            "-i", str(audio_wav), "-map", "0:v:0", "-map", "1:a:0",
            "-frames:v", str(total), "-shortest",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dst),
        ]
        return subprocess.Popen(cmd, stdin=subprocess.PIPE)

    enc_fusion = _open_enc(out_whiteboard_fusion_mp4)
    enc_stage = _open_enc(out_stage_embedded_mp4)
    enc_pano = _open_enc(out_panorama_lecturer_mp4) if out_panorama_lecturer_mp4 is not None else None

    try:
        for idx in range(total):
            ok1, wb_fr = wb_cap.read()
            ok2, av_fr = av_cap.read()
            if not (ok1 and ok2):
                break
            if wb_fr.shape[:2] != (1080, 1920):
                wb_fr = cv2.resize(wb_fr, (1920, 1080), interpolation=cv2.INTER_AREA)

            fg_bgr, alpha = matter.matte_frame(av_fr)
            t_sec = idx / float(fps)
            active_sub = ""
            for s in subs:
                if s["start"] <= t_sec <= s["end"]:
                    active_sub = s["text"]
                    break

            is_fb = (framing == "fullbody")
            cx_r = float(src_person_cx_ratio) if src_person_cx_ratio is not None else (0.50 if is_fb else 0.625)

            # Mode A: Seamless Full-Canvas Electronic Whiteboard Fusion (1920x1080)
            fusion_fr = _overlay_matted_person(
                wb_fr,
                fg_bgr,
                alpha,
                target_height=940 if is_fb else 905,
                anchor_center_x=1635 if is_fb else 1660,
                y_bottom=1046 if is_fb else 1080,
                shadow_offset=(-14, 8),
                shadow_opacity=0.11,
                src_person_cx_ratio=cx_r,
                floor_contact_shadow=is_fb,
            )
            fusion_fr = render_clean_subtitle(fusion_fr, active_sub, center_x=680, y_bottom=1052)
            assert enc_fusion.stdin is not None
            enc_fusion.stdin.write(fusion_fr.tobytes())

            # Mode B: Photorealistic Lecture-Hall Smart-Screen Stage (1920x1080)
            stage_fr = stage_bg.copy()
            if is_fb:
                screen_img = fit_slide_into_screen(wb_fr, sw, sh, crop_box=(32, 22, 1348, 965))
            else:
                wb_content = wb_fr[0:848, 0:1420]
                screen_img = cv2.resize(wb_content, (sw, sh), interpolation=cv2.INTER_AREA)
            stage_fr[sy : sy + sh, sx : sx + sw] = screen_img
            stage_fr = _overlay_matted_person(
                stage_fr,
                fg_bgr,
                alpha,
                target_height=910 if is_fb else 915,
                anchor_center_x=1535 if is_fb else 1505,
                y_bottom=1030 if is_fb else 1080,
                shadow_offset=(-18, 10),
                shadow_opacity=0.16,
                src_person_cx_ratio=cx_r,
                floor_contact_shadow=is_fb,
            )
            stage_fr = render_clean_subtitle(stage_fr, active_sub, center_x=690, y_bottom=1048)
            assert enc_stage.stdin is not None
            enc_stage.stdin.write(stage_fr.tobytes())

            # Optional Dual-Stream Panoramic Stage Lecturer (lecturer walking on full stage without slide)
            if enc_pano is not None and enc_pano.stdin is not None:
                pano_fr = _overlay_matted_person(
                    stage_bg,
                    fg_bgr,
                    alpha,
                    target_height=910 if is_fb else 915,
                    anchor_center_x=1360 if is_fb else 1260,
                    y_bottom=1030 if is_fb else 1080,
                    shadow_offset=(-16, 10),
                    shadow_opacity=0.15,
                    src_person_cx_ratio=cx_r,
                    floor_contact_shadow=is_fb,
                )
                enc_pano.stdin.write(pano_fr.tobytes())
    finally:
        wb_cap.release()
        av_cap.release()
        for enc in (enc_fusion, enc_stage, enc_pano):
            if enc is not None and enc.stdin is not None:
                enc.stdin.close()
                rc = enc.wait()
                if rc != 0:
                    raise RuntimeError(f"FFmpeg encode failed with exit code {rc}")

    return {
        "frames": total,
        "durationSec": round(total / float(fps), 3),
        "whiteboardFusionVideo": str(out_whiteboard_fusion_mp4),
        "stageEmbeddedVideo": str(out_stage_embedded_mp4),
        "panoramaLecturerVideo": str(out_panorama_lecturer_mp4) if out_panorama_lecturer_mp4 else None,
    }
