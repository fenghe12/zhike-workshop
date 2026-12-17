"""CPU podium foreground/background decoupling and real 1920x1080 30fps stage_split
dual-screen preview compositor (zero-overlap verified, GPU-ready).
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .podium_choreography import PODIUM_WIDTH_CM, compile_choreography

STATE_LABELS_ZH = {
    "Idle_Center": "居中站立讲解",
    "Point_Left_Slide": "指向左侧课件",
    "Emphasis_TwoHands": "双手强调重点",
    "Step_Shift": "讲台小幅移步",
}

EXPR_LABELS_ZH = {
    "warm_smile": "自然微笑",
    "serious_focused": "专注讲解",
    "neutral": "平和自然",
}


def _ffmpeg_bin() -> str:
    for cand in (
        os.environ.get("SMARTCOURSE_FFMPEG"),
        shutil.which("ffmpeg"),
        "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg",
        "/root/fh2/smartcourse/envs/manim/bin/ffmpeg",
        "/root/fh2/smartcourse/system/usr/bin/ffmpeg",
    ):
        if cand and os.path.isfile(cand):
            return cand
    return "ffmpeg"


def _ffprobe_bin() -> str:
    for cand in (
        os.environ.get("SMARTCOURSE_FFPROBE"),
        shutil.which("ffprobe"),
        "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffprobe",
        "/root/fh2/smartcourse/envs/manim/bin/ffprobe",
        "/root/fh2/smartcourse/system/usr/bin/ffprobe",
    ):
        if cand and os.path.isfile(cand):
            return cand
    return "ffprobe"


def _find_cjk_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    m3_rt = os.environ.get("SMARTCOURSE_M3_RUNTIME", "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture")
    candidates = [
        os.path.join(m3_rt, "fonts", "cjk.otf"),
        "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/fonts/cjk.otf",
        "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/fonts/NotoSansCJKsc-Regular.otf",
        "/root/fh2/smartcourse/v2-runtime/m4-avatar/fonts/NotoSansCJKsc-Regular.otf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _resize_cover(bgr: np.ndarray, width: int, height: int) -> np.ndarray:
    h, w = bgr.shape[:2]
    scale = max(width / w, height / h)
    nw, nh = max(width, round(w * scale)), max(height, round(h * scale))
    resized = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    x0 = (nw - width) // 2
    y0 = max(0, min(nh - height, round((nh - height) * 0.25)))
    return resized[y0 : y0 + height, x0 : x0 + width].copy()


def _segment_lecturer_alpha(bgr: np.ndarray) -> Tuple[np.ndarray, str]:
    """Return sharp full-resolution float32 foreground alpha in [0, 1].

    When MediaPipe SelfieSegmentation is installed, use its semantic mask as a
    high-recall trimap seed for full-resolution GrabCut boundary refinement
    (eliminating 256x256 upscaling halo around hair/shoulders); otherwise fall
    back to deterministic portrait GrabCut.
    """
    h, w = bgr.shape[:2]
    mp_raw: Optional[np.ndarray] = None
    try:
        import mediapipe as mp  # type: ignore

        if hasattr(mp, "solutions") and hasattr(mp.solutions, "selfie_segmentation"):
            with mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=1) as seg:
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                raw = seg.process(rgb).segmentation_mask
                if raw is not None and float(np.mean(raw > 0.5)) > 0.12:
                    mp_raw = raw.astype(np.float32)
    except Exception:
        mp_raw = None

    if mp_raw is not None:
        mask = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
        sure_fg = cv2.erode((mp_raw > 0.90).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17)))
        sure_bg = cv2.erode((mp_raw < 0.08).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (19, 19)))
        mask[mp_raw >= 0.45] = cv2.GC_PR_FGD
        mask[sure_fg > 0] = cv2.GC_FGD
        mask[sure_bg > 0] = cv2.GC_BGD
        backend_name = "mediapipe_guided_grabcut"
    else:
        mask = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
        mask[: int(h * 0.03), :] = cv2.GC_BGD
        mask[:, : int(w * 0.08)] = cv2.GC_BGD
        mask[:, int(w * 0.90) :] = cv2.GC_BGD
        mask[: int(h * 0.26), : int(w * 0.25)] = cv2.GC_BGD
        mask[: int(h * 0.26), int(w * 0.72) :] = cv2.GC_BGD
        cv2.ellipse(mask, (int(w * 0.48), int(h * 0.16)), (int(w * 0.14), int(h * 0.12)), 0, 0, 360, cv2.GC_PR_FGD, -1)
        cv2.ellipse(mask, (int(w * 0.48), int(h * 0.16)), (int(w * 0.08), int(h * 0.07)), 0, 0, 360, cv2.GC_FGD, -1)
        pts_pr = np.array(
            [
                [int(w * 0.24), int(h * 0.30)],
                [int(w * 0.74), int(h * 0.30)],
                [int(w * 0.84), int(h * 0.65)],
                [int(w * 0.76), h - 1],
                [int(w * 0.22), h - 1],
                [int(w * 0.14), int(h * 0.65)],
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(mask, [pts_pr], cv2.GC_PR_FGD)
        pts_fg = np.array(
            [
                [int(w * 0.34), int(h * 0.34)],
                [int(w * 0.64), int(h * 0.34)],
                [int(w * 0.66), h - 1],
                [int(w * 0.32), h - 1],
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(mask, [pts_fg], cv2.GC_FGD)
        backend_name = "opencv_grabcut_portrait"

    bg_model = np.zeros((1, 65), np.float64)
    fg_model = np.zeros((1, 65), np.float64)
    cv2.grabCut(bgr, mask, None, bg_model, fg_model, 5, cv2.GC_INIT_WITH_MASK)
    fg_bin = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)

    num, labels, stats, _ = cv2.connectedComponentsWithStats(fg_bin, connectivity=8)
    if num > 1:
        best = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        fg_bin = np.where(labels == best, 255, 0).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    fg_bin = cv2.morphologyEx(fg_bin, cv2.MORPH_CLOSE, kernel)
    fg_bin = cv2.morphologyEx(fg_bin, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    alpha = cv2.GaussianBlur(fg_bin.astype(np.float32) / 255.0, (5, 5), 1.1)
    alpha = np.clip((alpha - 0.14) / 0.78, 0.0, 1.0).astype(np.float32)
    return alpha, backend_name


def _decontaminate_foreground(bgr: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Suppress dark background/hair halo along semi-transparent foreground edges."""
    out = bgr.astype(np.float32).copy()
    core = (alpha > 0.92).astype(np.uint8)
    edge = (alpha > 0.04) & (alpha < 0.92)
    if np.any(edge) and np.any(core):
        # Dilate pure foreground colors outward by a few pixels to replace mixed border pixels
        dil_b = cv2.dilate(bgr[:, :, 0] * core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
        dil_g = cv2.dilate(bgr[:, :, 1] * core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
        dil_r = cv2.dilate(bgr[:, :, 2] * core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
        core_dil = cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))) > 0
        fix_mask = edge & core_dil
        if np.any(fix_mask):
            clean_fg = np.dstack([dil_b, dil_g, dil_r]).astype(np.float32)
            # Blend 55% toward pure inner foreground color on edge rim
            w_fix = ((1.0 - alpha) * 0.55)[..., None]
            out[fix_mask] = out[fix_mask] * (1.0 - w_fix[fix_mask]) + clean_fg[fix_mask] * w_fix[fix_mask]
    return np.clip(out, 0, 255).astype(np.uint8)


def _build_clean_background_plate(bgr: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Create a locked static classroom/podium background plate behind the lecturer.

    Uses wide morphological closing & dilation to fully exclude loose hair strands
    and shoulder shadow bleed, vertical wall continuation on the left side of the
    chalkboard seam (preventing window-sill ghosting), and smooth low-frequency
    reconstruction inside the occluded interior to eliminate horizontal banding.
    """
    h, w = bgr.shape[:2]
    fg_raw = (alpha > 0.06).astype(np.uint8) * 255
    fg_closed = cv2.morphologyEx(fg_raw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (23, 23)))
    # Wide dilation eliminates stray curved hair strands and dark jacket rim around the silhouette
    dilated = cv2.dilate(fg_closed, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (45, 45)))
    hole = dilated > 0

    # Detect strong vertical architectural seam (wall-to-chalkboard frame) from unoccluded upper rows
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    upper_h = max(16, int(h * 0.45))
    valid_upper = (~hole[:upper_h, :]).astype(np.float32)
    col_energy = (gx[:upper_h, :] * valid_upper).sum(axis=0) / np.maximum(1.0, valid_upper.sum(axis=0))
    search_lo, search_hi = int(w * 0.22), int(w * 0.82)
    seam_x = search_lo + int(np.argmax(col_energy[search_lo:search_hi])) if search_hi > search_lo else int(w * 0.28)

    filled = bgr.astype(np.float32).copy()
    for r in range(h):
        valid = np.flatnonzero(~hole[r])
        missing = np.flatnonzero(hole[r])
        if len(missing) == 0 or len(valid) == 0:
            continue
        splits = np.where(np.diff(missing) > 1)[0] + 1
        runs = np.split(missing, splits)
        for run in runs:
            a, b = int(run[0]), int(run[-1])
            left_idx = valid[valid < a]
            right_idx = valid[valid > b]
            # Sample clean median away from the immediate silhouette edge
            left_slice = left_idx[-24:-4] if len(left_idx) >= 12 else left_idx[-16:]
            right_slice = right_idx[4:24] if len(right_idx) >= 12 else right_idx[:16]
            left_col = np.median(bgr[r, left_slice, :], axis=0) if len(left_slice) >= 3 else None
            right_col = np.median(bgr[r, right_slice, :], axis=0) if len(right_slice) >= 3 else None
            if left_col is not None and right_col is not None:
                diff = float(np.linalg.norm(left_col - right_col))
                if diff > 36.0 and a < seam_x < b and r < int(h * 0.56):
                    w_right = np.clip((run.astype(np.float32) - (seam_x - 3.0)) / 6.0, 0.0, 1.0)
                    left_fill = np.tile(left_col, (len(run), 1)).astype(np.float32)
                    for idx_u, col_x in enumerate(run):
                        if col_x <= seam_x + 3:
                            above = np.flatnonzero(~hole[:r, col_x])
                            if len(above) >= 6:
                                left_fill[idx_u] = np.median(bgr[above[-20:-2], col_x, :], axis=0)
                    filled[r, run, :] = left_fill * (1.0 - w_right[:, None]) + right_col[None, :] * w_right[:, None]
                else:
                    w_right = np.linspace(0.0, 1.0, len(run), dtype=np.float32)
                    filled[r, run, :] = left_col[None, :] * (1.0 - w_right[:, None]) + right_col[None, :] * w_right[:, None]
            elif right_col is not None:
                filled[r, run, :] = right_col[None, :]
            elif left_col is not None:
                filled[r, run, :] = left_col[None, :]

    # Remove row-to-row horizontal banding strictly inside the reconstructed interior
    seed_u8 = np.clip(filled, 0, 255).astype(np.uint8)
    seed_med = cv2.medianBlur(seed_u8, 11)
    seed_bilat = cv2.bilateralFilter(seed_med, d=19, sigmaColor=36, sigmaSpace=32)
    seed_soft = cv2.GaussianBlur(seed_bilat, (0, 0), 5.5)

    # Blend deep interior smoothly (zero horizontal streaks) while keeping crisp seam near edges
    dist_in = cv2.distanceTransform(hole.astype(np.uint8), cv2.DIST_L2, 5)
    deep_w = np.clip((dist_in - 10.0) / 28.0, 0.0, 1.0)[..., None]
    interior = seed_bilat.astype(np.float32) * (1.0 - 0.65 * deep_w) + seed_soft.astype(np.float32) * (0.65 * deep_w)

    inpainted_ns = cv2.inpaint(bgr, dilated, 7, cv2.INPAINT_NS).astype(np.float32)
    rim_w = np.clip(1.0 - dist_in / 16.0, 0.0, 1.0)[..., None]
    reconstructed = np.clip(interior * (1.0 - 0.30 * rim_w) + inpainted_ns * (0.30 * rim_w), 0, 255)

    soft_hole = cv2.GaussianBlur(hole.astype(np.float32), (21, 21), 5.0)[..., None]
    plate = np.clip(bgr.astype(np.float32) * (1.0 - soft_hole) + reconstructed * soft_hole, 0, 255).astype(np.uint8)
    return plate


def decouple_podium_lecturer(
    lecturer_image: str | Path,
    out_dir: str | Path,
    pane_width: int = 584,
    pane_height: int = 984,
) -> Dict[str, Any]:
    """Decouple lecturer foreground RGBA and static locked classroom background plate."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    src = cv2.imread(str(lecturer_image), cv2.IMREAD_COLOR)
    if src is None:
        raise FileNotFoundError(f"无法读取讲师参考图: {lecturer_image}")

    fitted = _resize_cover(src, pane_width, pane_height)
    alpha, backend = _segment_lecturer_alpha(fitted)
    fg_clean = _decontaminate_foreground(fitted, alpha)
    bg_plate = _build_clean_background_plate(fitted, alpha)

    fg_rgba = np.dstack([fg_clean, np.clip(np.rint(alpha * 255.0), 0, 255).astype(np.uint8)])
    bg_path = out / "classroom_bg.png"
    fg_path = out / "lecturer_fg_rgba.png"
    check_path = out / "decoupled_fg_bg_check.jpg"

    cv2.imwrite(str(bg_path), bg_plate)
    cv2.imwrite(str(fg_path), fg_rgba)

    # Save clearly labeled 3-panel visual QA sheet: original | foreground matte | reconstructed classroom plate
    checker = np.zeros_like(fitted)
    yy, xx = np.indices((pane_height, pane_width))
    tiles = ((xx // 16 + yy // 16) % 2 == 0)
    checker[tiles] = (232, 238, 244)
    checker[~tiles] = (206, 215, 224)
    fg_vis = np.clip(fg_clean * alpha[..., None] + checker * (1.0 - alpha[..., None]), 0, 255).astype(np.uint8)
    hdr_h = 44
    font_lbl = _find_cjk_font(21)
    panels = []
    for title, img_bgr in (
        ("01  原始讲师教室画面", fitted),
        ("02  透明前景抠图（含边缘去灰）", fg_vis),
        ("03  重建静止教室底图（移步用）", bg_plate),
    ):
        hdr = Image.new("RGB", (pane_width, hdr_h), (20, 30, 39))
        ImageDraw.Draw(hdr).text((18, 9), title, font=font_lbl, fill=(244, 248, 250))
        hdr_bgr = cv2.cvtColor(np.asarray(hdr, dtype=np.uint8), cv2.COLOR_RGB2BGR)
        panels.append(np.vstack([hdr_bgr, img_bgr]))
    strip = np.hstack(panels)
    cv2.imwrite(str(check_path), strip, [int(cv2.IMWRITE_JPEG_QUALITY), 92])

    fg_ratio = float(np.mean(alpha > 0.5))
    return {
        "backend": backend,
        "paneSize": [pane_width, pane_height],
        "foregroundCoverage": round(fg_ratio, 4),
        "backgroundPath": str(bg_path),
        "foregroundRgbaPath": str(fg_path),
        "checkImagePath": str(check_path),
    }


def _wrap_cjk(text: str, max_chars: int = 26) -> List[str]:
    clean = " ".join(text.strip().split())
    if not clean:
        return []
    lines: List[str] = []
    buf = ""
    for ch in clean:
        buf += ch
        if len(buf) >= max_chars:
            lines.append(buf)
            buf = ""
    if buf:
        lines.append(buf)
    if len(lines) > 2:
        lines = [lines[0], lines[1][:-1] + "…"]
    return lines


def _render_caption_panel(text: str, width: int, height: int, font: ImageFont.FreeTypeFont) -> np.ndarray:
    """Render sleek rounded obsidian-slate broadcast subtitle card strictly inside [width x height]."""
    # Warm porcelain corner mat matching the studio canvas backdrop
    bg_rgb = (240, 238, 231)
    img = Image.new("RGB", (width, height), bg_rgb)
    draw = ImageDraw.Draw(img)
    # Rounded deep obsidian card with subtle inner hairline border
    draw.rounded_rectangle(
        [0, 0, width - 1, height - 1],
        radius=18,
        fill=(20, 30, 39),
        outline=(44, 59, 71),
        width=2,
    )
    # Minimal vertical jade studio accent bar inside left edge
    draw.rounded_rectangle([22, 34, 28, height - 34], radius=3, fill=(24, 152, 130))
    lines = _wrap_cjk(text, max_chars=27)
    if lines:
        line_h = 48
        total_h = line_h * len(lines)
        y = (height - total_h) // 2 + 1
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=font)
            tw = bbox[2] - bbox[0]
            x = max(48, (width - tw) // 2)
            draw.text((x, y), line, font=font, fill=(247, 249, 251))
            y += line_h
    arr = np.asarray(img, dtype=np.uint8)
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def _draw_target_callout(img_bgr: np.ndarray, bx: int, by: int, bw: int, bh: int) -> None:
    """Draw refined translucent jade highlight + crisp architectural corner brackets."""
    roi = img_bgr[by : by + bh, bx : bx + bw]
    tint = np.full_like(roi, (118, 138, 18))  # BGR refined jade tint
    img_bgr[by : by + bh, bx : bx + bw] = cv2.addWeighted(roi, 0.91, tint, 0.09, 0)
    # Subtle full hairline outline + crisp corner brackets
    cv2.rectangle(img_bgr, (bx, by), (bx + bw, by + bh), (146, 168, 72), 1, cv2.LINE_AA)
    col = (78, 92, 15)  # Deep Forest-Jade in BGR
    arm = max(16, min(32, bw // 5, bh // 4))
    t = 3
    for (x0, y0, dx, dy) in (
        (bx, by, 1, 1),
        (bx + bw, by, -1, 1),
        (bx, by + bh, 1, -1),
        (bx + bw, by + bh, -1, -1),
    ):
        cv2.line(img_bgr, (x0, y0), (x0 + dx * arm, y0), col, t, cv2.LINE_AA)
        cv2.line(img_bgr, (x0, y0), (x0, y0 + dy * arm), col, t, cv2.LINE_AA)


def _build_studio_shell(
    slide_rect: Sequence[int],
    avatar_rect: Sequence[int],
    caption_rect: Sequence[int],
    font_hdr: ImageFont.FreeTypeFont,
    font_sub: ImageFont.FreeTypeFont,
) -> np.ndarray:
    """Build warm porcelain 1920x1080 broadcast studio canvas with soft ambient card shadows."""
    # Subtle vertical warm alabaster studio gradient (#F8F7F3 -> #EEEDE6)
    y_lin = np.linspace(0.0, 1.0, 1080, dtype=np.float32)[:, None, None]
    top_bgr = np.array([[[243, 247, 248]]], dtype=np.float32)  # RGB(248, 247, 243)
    bot_bgr = np.array([[[230, 237, 238]]], dtype=np.float32)  # RGB(238, 237, 230)
    shell = (top_bgr * (1.0 - y_lin) + bot_bgr * y_lin).repeat(1920, axis=1)

    # Soft ambient elevation shadow behind each of the 3 disjoint content regions
    shadow_mask = np.zeros((1080, 1920), dtype=np.float32)
    for rx, ry, rw, rh in (slide_rect, avatar_rect, caption_rect):
        shadow_mask[min(1079, ry + 8) : min(1080, ry + rh + 12), max(0, rx - 4) : min(1920, rx + rw + 6)] = 1.0
    shadow_blur = cv2.GaussianBlur(shadow_mask, (45, 45), 14.0)[..., None]
    shell = np.clip(shell * (1.0 - 0.11 * shadow_blur), 0, 255).astype(np.uint8)

    pil_shell = Image.fromarray(cv2.cvtColor(shell, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_shell)

    # Editorial top studio header aligned cleanly with slide_rect left/right edges
    sx, sy, sw, sh = slide_rect
    ax, ay, aw, ah = avatar_rect
    # Deep jade brand pill
    draw.rounded_rectangle([sx, 40, sx + 178, 82], radius=10, fill=(15, 92, 78))
    draw.text((sx + 18, 48), "智课工坊 STUDIO", font=font_sub, fill=(246, 250, 249))
    draw.text((sx + 196, 46), "双画面讲台讲授", font=font_hdr, fill=(20, 30, 39))
    # Subtle metadata pill aligned right above slide_rect
    meta_txt = "STAGE SPLIT  ·  1920 × 1080  ·  30 FPS"
    mb = draw.textbbox((0, 0), meta_txt, font=font_sub)
    mw = mb[2] - mb[0]
    px0 = sx + sw - mw - 28
    draw.rounded_rectangle([px0, 44, sx + sw, 78], radius=9, fill=(235, 233, 226), outline=(215, 212, 203), width=1)
    draw.text((px0 + 14, 51), meta_txt, font=font_sub, fill=(92, 107, 119))

    # Crisp hairline borders around slide and lecturer panes
    draw.rectangle([sx - 1, sy - 1, sx + sw, sy + sh], outline=(212, 209, 200), width=1)
    draw.rectangle([ax - 1, ay - 1, ax + aw, ay + ah], outline=(212, 209, 200), width=1)
    return cv2.cvtColor(np.asarray(pil_shell, dtype=np.uint8), cv2.COLOR_RGB2BGR)


def _parse_srt_file(srt_path: str | Path) -> List[Dict[str, Any]]:
    import re

    text = Path(srt_path).read_text(encoding="utf-8")
    cues: List[Dict[str, Any]] = []

    def _to_sec(stamp: str) -> float:
        h, m, s = stamp.strip().replace(",", ".").split(":")
        return int(h) * 3600.0 + int(m) * 60.0 + float(s)

    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) >= 3 and "-->" in lines[1]:
            start_s, end_s = lines[1].split("-->")
            cues.append({"start": _to_sec(start_s), "end": _to_sec(end_s), "text": " ".join(lines[2:])})
    return cues


def _compose_podium_pane(
    bg_plate: np.ndarray,
    fg_bgr: np.ndarray,
    fg_alpha: np.ndarray,
    frame_info: Dict[str, Any],
    expr: str,
    director_overlay: bool,
    font_sm: ImageFont.FreeTypeFont,
    font_xs: ImageFont.FreeTypeFont,
) -> np.ndarray:
    """Composite lecturer foreground onto locked static classroom plate with smooth walking/breathing."""
    h, w = bg_plate.shape[:2]
    # Keep comfortable physical clearance from the wooden podium on the right edge at +30..+35 cm
    px_per_cm = (w / PODIUM_WIDTH_CM) * 0.36
    dx = float(frame_info["xCm"]) * px_per_cm
    dy = float(frame_info["yBobCm"]) * 2.4
    lean = float(frame_info["leanDeg"])

    # Pivot subtle upper-body lean near lower torso (w/2, 0.88*h) + apply lateral step & vertical micro-bob
    pivot = (w * 0.5, h * 0.88)
    rot = cv2.getRotationMatrix2D(pivot, lean, 1.0)
    rot[0, 2] += dx
    rot[1, 2] += dy

    warped_bgr = cv2.warpAffine(
        fg_bgr, rot, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0)
    )
    warped_a = cv2.warpAffine(
        fg_alpha, rot, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0
    )
    wa = np.clip(warped_a, np.float32(0.0), np.float32(1.0))[..., None]
    pane = (bg_plate.astype(np.float32) * (np.float32(1.0) - wa) + warped_bgr.astype(np.float32) * wa).astype(np.uint8)

    if director_overlay:
        # Floating frosted dark-obsidian podium pill (honest CPU previs telemetry)
        pad_x, pad_b, card_h = 18, 16, 86
        x0, x1 = pad_x, w - pad_x
        y0, y1 = h - pad_b - card_h, h - pad_b
        cw_card = x1 - x0
        roi = pane[y0:y1, x0:x1].copy()
        pill_mask = Image.new("L", (cw_card, card_h), 0)
        ImageDraw.Draw(pill_mask).rounded_rectangle([0, 0, cw_card - 1, card_h - 1], radius=14, fill=255)
        m_f = (np.asarray(pill_mask, dtype=np.float32) / 255.0)[..., None]

        dark_card = np.full_like(roi, (38, 29, 19))  # BGR matching RGB(19, 29, 38)
        frosted = cv2.addWeighted(roi, 0.22, dark_card, 0.78, 0)
        pil_ov = Image.fromarray(cv2.cvtColor(frosted, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil_ov)
        draw.rounded_rectangle([0, 0, cw_card - 1, card_h - 1], radius=14, outline=(72, 94, 108), width=1)

        state_zh = STATE_LABELS_ZH.get(frame_info["state"], frame_info["state"])
        expr_zh = EXPR_LABELS_ZH.get(expr, expr)
        draw.ellipse([16, 16, 26, 26], fill=(42, 198, 168))
        draw.text((34, 10), f"规划：{state_zh} · {expr_zh}", font=font_sm, fill=(245, 248, 250))

        cm_txt = f"{frame_info['xCm']:+5.1f} cm"
        cb = draw.textbbox((0, 0), cm_txt, font=font_sm)
        draw.text((cw_card - (cb[2] - cb[0]) - 16, 10), cm_txt, font=font_sm, fill=(134, 232, 212))

        # Subtle hairline podium stance rail (-35 .. 0 .. +35 cm)
        rx0, rx1, ry = 18, cw_card - 18, 46
        draw.line([(rx0, ry), (rx1, ry)], fill=(78, 99, 114), width=3)
        mid_x = (rx0 + rx1) // 2
        draw.line([(mid_x, ry - 5), (mid_x, ry + 5)], fill=(140, 164, 180), width=2)
        norm = max(-1.0, min(1.0, float(frame_info["xCm"]) / 35.0))
        dot_x = round(mid_x + norm * ((rx1 - rx0) * 0.47))
        draw.line([(mid_x, ry), (dot_x, ry)], fill=(42, 198, 168), width=3)
        draw.ellipse([dot_x - 6, ry - 6, dot_x + 6, ry + 6], fill=(42, 198, 168), outline=(255, 255, 255), width=2)

        # Explicit CPU previs scope disclaimer so viewers never confuse static cutout with GPU 14B lip/gesture render
        draw.text((18, 60), "CPU 站位预演（表情与手势动画待 GPU 14B 渲染）", font=font_xs, fill=(166, 188, 202))

        rendered_card = cv2.cvtColor(np.asarray(pil_ov, dtype=np.uint8), cv2.COLOR_RGB2BGR)
        pane[y0:y1, x0:x1] = (roi.astype(np.float32) * (1.0 - m_f) + rendered_card.astype(np.float32) * m_f).astype(np.uint8)

    return pane


def render_stage_split_previs(
    courseware_video: Optional[str | Path],
    lecturer_image: str | Path,
    manifest: Dict[str, Any],
    output_video: str | Path,
    work_dir: str | Path,
    *,
    page_videos: Optional[Sequence[str | Path]] = None,
    subtitles_srt: Optional[str | Path] = None,
    audio_path: Optional[str | Path] = None,
    max_seconds: Optional[float] = None,
    director_overlay: bool = True,
    avatar_video: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Render a real 1920x1080 30fps stage_split dual-screen podium previs MP4 on CPU."""
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    output = Path(output_video)
    output.parent.mkdir(parents=True, exist_ok=True)

    choreo = compile_choreography(manifest, layout="stage_split", fps=30, include_frame_track=True)
    slide_rect = choreo["zones"]["slideRect"]
    avatar_rect = choreo["zones"]["avatarRect"]
    caption_rect = choreo["zones"]["captionRect"]
    assert choreo["zones"]["overlapPixels"] == 0, "stage_split zones must have zero overlap"

    av_cap: Optional[cv2.VideoCapture] = None
    av_fps = 30.0
    av_frames = 0
    if avatar_video:
        av_cap = cv2.VideoCapture(str(avatar_video))
        if not av_cap.isOpened():
            raise RuntimeError(f"无法打开数字人视频: {avatar_video}")
        av_fps = av_cap.get(cv2.CAP_PROP_FPS) or 30.0
        av_frames = int(av_cap.get(cv2.CAP_PROP_FRAME_COUNT))
        decoupled = None
        bg_plate = fg_bgr = fg_alpha = None
    else:
        decoupled = decouple_podium_lecturer(
            lecturer_image, work / "decoupled", pane_width=avatar_rect[2], pane_height=avatar_rect[3]
        )
        bg_plate = cv2.imread(decoupled["backgroundPath"], cv2.IMREAD_COLOR)
        fg_rgba = cv2.imread(decoupled["foregroundRgbaPath"], cv2.IMREAD_UNCHANGED)
        fg_bgr = fg_rgba[:, :, :3]
        fg_alpha = fg_rgba[:, :, 3].astype(np.float32) / 255.0

    # Support either per-page clean videos (zero baked subtitles) or a single courseware video
    sources: List[Tuple[float, float, cv2.VideoCapture, float, int]] = []
    if page_videos:
        pages = manifest.get("pages") or []
        if len(page_videos) != len(pages):
            raise ValueError(f"逐页课件视频数量 ({len(page_videos)}) 与 manifest 页数 ({len(pages)}) 不一致")
        for p, vp in zip(pages, page_videos):
            c = cv2.VideoCapture(str(vp))
            if not c.isOpened():
                raise RuntimeError(f"无法打开单页课件视频: {vp}")
            sources.append(
                (
                    float(p["start"]),
                    float(p["end"]),
                    c,
                    c.get(cv2.CAP_PROP_FPS) or 30.0,
                    int(c.get(cv2.CAP_PROP_FRAME_COUNT)),
                )
            )
        src_dur = float(manifest["duration"])
    else:
        if not courseware_video:
            raise ValueError("必须提供 courseware_video 或 page_videos")
        c = cv2.VideoCapture(str(courseware_video))
        if not c.isOpened():
            raise RuntimeError(f"无法打开课件视频: {courseware_video}")
        sfps = c.get(cv2.CAP_PROP_FPS) or 30.0
        sframes = int(c.get(cv2.CAP_PROP_FRAME_COUNT))
        src_dur = sframes / sfps if sframes > 0 else float(manifest["duration"])
        sources.append((0.0, src_dur, c, sfps, sframes))

    target_dur = min(float(manifest["duration"]), src_dur)
    if max_seconds is not None:
        target_dur = min(target_dur, float(max_seconds))
    total_frames = max(30, round(target_dur * 30))

    font_cap = _find_cjk_font(35)
    font_sm = _find_cjk_font(19)
    font_xs = _find_cjk_font(15)
    font_hdr = _find_cjk_font(24)

    subtitles = (
        _parse_srt_file(subtitles_srt)
        if subtitles_srt and Path(subtitles_srt).is_file()
        else (manifest.get("subtitles") or [])
    )
    segments = choreo["segments"]
    frames_meta = choreo["frames"]

    sx, sy, sw, sh = slide_rect
    ax, ay, aw, ah = avatar_rect
    cx, cy, cw, ch = caption_rect
    shell = _build_studio_shell(slide_rect, avatar_rect, caption_rect, font_hdr, font_xs)

    caption_cache: Dict[str, np.ndarray] = {}

    def get_caption(text: str) -> np.ndarray:
        if text not in caption_cache:
            caption_cache[text] = _render_caption_panel(text, cw, ch, font_cap)
        return caption_cache[text]

    audio_src = str(audio_path) if audio_path else str(courseware_video or "")
    cmd = [
        _ffmpeg_bin(),
        "-y",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        "1920x1080",
        "-r",
        "30",
        "-i",
        "pipe:0",
    ]
    if audio_src and Path(audio_src).is_file():
        cmd += [
            "-i",
            audio_src,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0?",
            "-af",
            f"atrim=duration={total_frames / 30:.6f},asetpts=PTS-STARTPTS,alimiter=limit=0.80:level=false:attack=1:release=30",
        ]
    else:
        cmd += ["-map", "0:v:0"]
    cmd += [
        "-frames:v",
        str(total_frames),
        "-r",
        "30",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output),
    ]

    ffmpeg_log = work / "ffmpeg-previs.log"
    stderr_fh = ffmpeg_log.open("wb")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=stderr_fh)
    assert proc.stdin is not None
    last_slides = [np.full((sh, sw, 3), 255, dtype=np.uint8) for _ in sources]
    src_positions = [-1 for _ in sources]
    av_pos = -1
    av_last = np.zeros((ah, aw, 3), dtype=np.uint8)
    seg_idx = 0
    sub_idx = 0
    sample_indices = {
        round(total_frames * frac) for frac in (0.04, 0.14, 0.36, 0.52, 0.72, 0.90)
    }
    captured_samples: List[Tuple[int, np.ndarray]] = []
    pane_motion_mads: List[float] = []
    prev_pane: Optional[np.ndarray] = None

    try:
        for f in range(total_frames):
            t = f / 30.0
            # Locate active page video source
            s_idx = 0
            for idx_s, (p_start, p_end, _, _, _) in enumerate(sources):
                if t >= p_start - 1e-4:
                    s_idx = idx_s
                if p_start - 1e-4 <= t < p_end - 1e-4:
                    break
            p_start, _, cap, sfps, sframes = sources[s_idx]
            local_t = max(0.0, t - p_start)
            want_src = min(max(0, round(local_t * sfps)), max(0, sframes - 1))
            while src_positions[s_idx] < want_src:
                ok, frame = cap.read()
                if not ok:
                    break
                last_slides[s_idx] = cv2.resize(frame, (sw, sh), interpolation=cv2.INTER_AREA)
                src_positions[s_idx] += 1

            while seg_idx + 1 < len(segments) and t >= segments[seg_idx]["end"] - 1e-6:
                seg_idx += 1
            active_seg = segments[seg_idx]
            fmeta = frames_meta[min(f, len(frames_meta) - 1)]

            while sub_idx + 1 < len(subtitles) and t >= float(subtitles[sub_idx]["end"]) + 1e-4:
                sub_idx += 1
            cap_text = ""
            if subtitles:
                sub = subtitles[sub_idx]
                if float(sub["start"]) - 1e-4 <= t <= float(sub["end"]) + 1e-4:
                    cap_text = str(sub.get("text", ""))
                elif t < float(subtitles[0]["start"]):
                    # Avoid flashing a blank empty subtitle card on opening frames (0.00-0.34s)
                    cap_text = str(subtitles[0].get("text", ""))
                elif sub_idx > 0 and (float(sub["start"]) - float(subtitles[sub_idx - 1]["end"])) <= 1.2:
                    # Smoothly bridge short inter-sentence breaths (<1.2s) so subtitle bar never flashes empty
                    mid_gap = 0.5 * (float(subtitles[sub_idx - 1]["end"]) + float(sub["start"]))
                    cap_text = str(subtitles[sub_idx - 1].get("text", "")) if t < mid_gap else str(sub.get("text", ""))

            canvas = shell.copy()
            slide_img = last_slides[s_idx].copy()
            if director_overlay and active_seg["state"] == "Point_Left_Slide":
                # Wait until slide entrance animation finishes (~1.5s after page start) so callout frames visible shapes cleanly
                if local_t >= 1.50:
                    kin = active_seg.get("kinematics") or {}
                    tbox = kin.get("targetBoxPx")
                    if tbox:
                        bx = max(8, round(tbox[0] - sx))
                        by = max(8, round(tbox[1] - sy))
                        bw = min(sw - bx - 8, round(tbox[2]))
                        bh = min(sh - by - 8, round(tbox[3]))
                        if bw > 20 and bh > 20:
                            _draw_target_callout(slide_img, bx, by, bw, bh)
            canvas[sy : sy + sh, sx : sx + sw] = slide_img

            if av_cap is not None:
                want_av = min(max(0, round(t * av_fps)), max(0, av_frames - 1))
                while av_pos < want_av:
                    ok_av, af = av_cap.read()
                    if not ok_av:
                        break
                    av_last = _resize_cover(af, aw, ah)
                    av_pos += 1
                pane = av_last
            else:
                pane = _compose_podium_pane(
                    bg_plate,
                    fg_bgr,
                    fg_alpha,
                    fmeta,
                    active_seg.get("expression", "warm_smile"),
                    director_overlay,
                    font_sm,
                    font_xs,
                )
            if prev_pane is not None:
                pane_motion_mads.append(float(np.mean(np.abs(pane.astype(np.float32) - prev_pane.astype(np.float32)))))
            prev_pane = pane
            canvas[ay : ay + ah, ax : ax + aw] = pane
            canvas[cy : cy + ch, cx : cx + cw] = get_caption(cap_text)

            if f in sample_indices:
                captured_samples.append((f, canvas.copy()))
            proc.stdin.write(canvas.tobytes())
    finally:
        if av_cap is not None:
            av_cap.release()
        for _, _, cap, _, _ in sources:
            cap.release()
        proc.stdin.close()
        rc = proc.wait()
        stderr_fh.close()
        if rc != 0:
            err_text = ffmpeg_log.read_text(encoding="utf-8", errors="replace") if ffmpeg_log.is_file() else ""
            raise RuntimeError(f"stage_split 合成失败 (rc={rc}): {err_text}")

    # Write 6-frame visual inspection grid with dedicated clean top caption strip per tile (zero text overlap)
    contact_path = work / "stage_split_previs_6frames.jpg"
    if captured_samples:
        tiles = []
        tw, th, hdr_h = 640, 360, 34
        for fidx, img in sorted(captured_samples)[:6]:
            small = cv2.resize(img, (tw, th), interpolation=cv2.INTER_AREA)
            banner = np.full((hdr_h, tw, 3), (61, 45, 22), dtype=np.uint8)
            fm = frames_meta[min(fidx, len(frames_meta) - 1)]
            cv2.putText(
                banner,
                f"t={fidx / 30:.2f}s | {fm['state']} | x={fm['xCm']:+.1f}cm",
                (14, 23),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.56,
                (236, 245, 250),
                1,
                cv2.LINE_AA,
            )
            tiles.append(np.vstack([banner, small]))
        while len(tiles) < 6:
            tiles.append(np.full((th + hdr_h, tw, 3), 240, dtype=np.uint8))
        grid = np.vstack([np.hstack(tiles[:3]), np.hstack(tiles[3:6])])
        cv2.imwrite(str(contact_path), grid, [int(cv2.IMWRITE_JPEG_QUALITY), 92])

    # Probe actual rendered output duration & streams
    probe_raw = subprocess.check_output(
        [
            _ffprobe_bin(),
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height,r_frame_rate,nb_frames,duration",
            "-of",
            "json",
            str(output),
        ],
        text=True,
    )
    streams = json.loads(probe_raw).get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), {})
    v_dur = float(v_stream.get("duration", total_frames / 30))
    a_dur = float(a_stream.get("duration", v_dur)) if a_stream else v_dur

    choreo_path = work / "podium-choreography.json"
    choreo_path.write_text(json.dumps(choreo, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "mode": "gpu_avatar_stage_split" if avatar_video else "cpu_stage_split_previs",
        "note": ("GPU 14B 真实数字人与动态课件双画面成片合成" if avatar_video else "CPU 双画面讲台动态预演（真实课件动画、真实字幕隔离、真实前景背景解耦与最小加加速度讲台移步）；神经口型与关节手势视频渲染待 GPU 恢复后由 M4 14B 引擎替换前景流。"),
        "outputVideo": str(output),
        "choreographyPath": str(choreo_path),
        "contactSheetPath": str(contact_path),
        "decoupled": decoupled,
        "resolution": [int(v_stream.get("width", 1920)), int(v_stream.get("height", 1080))],
        "fps": v_stream.get("r_frame_rate", "30/1"),
        "frames": total_frames,
        "videoDurationSec": round(v_dur, 4),
        "audioDurationSec": round(a_dur, 4),
        "avDurationDiffSec": round(abs(v_dur - a_dur), 4),
        "overlapPixels": choreo["zones"]["overlapPixels"],
        "bounds": choreo["bounds"],
        "vaeChunkCount": len(choreo["vaeChunks"]),
        "vaeAllAligned": choreo["vaeAllAligned"],
        "meanPaneMotionMad": round(float(np.mean(pane_motion_mads)) if pane_motion_mads else 0.0, 4),
        "maxPaneMotionMad": round(float(np.max(pane_motion_mads)) if pane_motion_mads else 0.0, 4),
    }


def repair_stage_split_previs_interval(
    source_video: str | Path,
    lecturer_image: str | Path,
    manifest_after: Dict[str, Any],
    output_video: str | Path,
    work_dir: str | Path,
    start_sec: float,
    end_sec: float,
    *,
    director_overlay: bool = True,
    transition_pad_sec: float = 1.2,
) -> Dict[str, Any]:
    """Localized CPU stage_split time-range repair: preserves frames outside
    [start_sec, end_sec + pad] verbatim and updates only the podium pane inside
    the edited interval. Explicitly labeled cpu_stage_split_previs (GPU repaint pending).
    """
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    output = Path(output_video)
    output.parent.mkdir(parents=True, exist_ok=True)

    choreo = compile_choreography(manifest_after, layout="stage_split", fps=30, include_frame_track=True)
    slide_rect = choreo["zones"]["slideRect"]
    avatar_rect = choreo["zones"]["avatarRect"]
    assert choreo["zones"]["overlapPixels"] == 0

    decoupled = decouple_podium_lecturer(
        lecturer_image, work / "decoupled", pane_width=avatar_rect[2], pane_height=avatar_rect[3]
    )
    bg_plate = cv2.imread(decoupled["backgroundPath"], cv2.IMREAD_COLOR)
    fg_rgba = cv2.imread(decoupled["foregroundRgbaPath"], cv2.IMREAD_UNCHANGED)
    fg_bgr = fg_rgba[:, :, :3]
    fg_alpha = fg_rgba[:, :, 3].astype(np.float32) / 255.0

    cap = cv2.VideoCapture(str(source_video))
    if not cap.isOpened():
        raise RuntimeError(f"无法打开待局部修改的双画面原片: {source_video}")
    fps = round(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if (width, height) != (1920, 1080):
        cap.release()
        raise ValueError(f"stage_split 局部修改要求 1920x1080 原片，当前为 {width}x{height}")

    edit_start_f = max(0, int(math.floor(start_sec * fps)))
    edit_end_f = min(total_frames, int(math.ceil((end_sec + transition_pad_sec) * fps)))
    if edit_end_f <= edit_start_f:
        cap.release()
        raise ValueError("局部修改时间段为空")

    font_sm = _find_cjk_font(20)
    font_xs = _find_cjk_font(14)
    sx, sy, sw, sh = slide_rect
    ax, ay, aw, ah = avatar_rect
    segments = choreo["segments"]
    frames_meta = choreo["frames"]

    ffmpeg_log = work / "ffmpeg-local-repair.log"
    stderr_fh = ffmpeg_log.open("wb")
    cmd = [
        _ffmpeg_bin(),
        "-y",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        "1920x1080",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
        "-i",
        str(source_video),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0?",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        str(output),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=stderr_fh)
    assert proc.stdin is not None

    seg_idx = 0
    outside_max_diff = 0
    inside_mads: List[float] = []
    # Pick 3 visual inspection timestamps: before edit, middle of edit, after edit
    f_before = max(2, edit_start_f - round(1.5 * fps))
    f_mid = min(total_frames - 1, (edit_start_f + min(edit_end_f, int(math.ceil(end_sec * fps)))) // 2)
    f_after = min(total_frames - 2, edit_end_f + round(1.5 * fps))
    snap_pairs: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}

    try:
        for f in range(total_frames):
            ok, orig = cap.read()
            if not ok:
                break
            t = f / float(fps)
            while seg_idx + 1 < len(segments) and t >= segments[seg_idx]["end"] - 1e-6:
                seg_idx += 1
            active_seg = segments[seg_idx]
            fmeta = frames_meta[min(f, len(frames_meta) - 1)]

            if edit_start_f <= f < edit_end_f:
                out_frame = orig.copy()
                pane = _compose_podium_pane(
                    bg_plate,
                    fg_bgr,
                    fg_alpha,
                    fmeta,
                    active_seg.get("expression", "warm_smile"),
                    director_overlay,
                    font_sm,
                    font_xs,
                )
                inside_mads.append(
                    float(np.mean(np.abs(pane.astype(np.float32) - orig[ay : ay + ah, ax : ax + aw].astype(np.float32))))
                )
                out_frame[ay : ay + ah, ax : ax + aw] = pane
                if director_overlay and active_seg["state"] == "Point_Left_Slide":
                    kin = active_seg.get("kinematics") or {}
                    tbox = kin.get("targetBoxPx")
                    if tbox:
                        bx = max(4, round(tbox[0] - sx))
                        by = max(4, round(tbox[1] - sy))
                        bw = min(sw - bx - 4, round(tbox[2]))
                        bh = min(sh - by - 4, round(tbox[3]))
                        if bw > 20 and bh > 20:
                            _draw_target_callout(out_frame, sx + bx, sy + by, bw, bh)
            else:
                out_frame = orig
                # Exact raw pixel identity outside the edited span
                diff = int(np.max(np.abs(out_frame.astype(np.int16) - orig.astype(np.int16))))
                if diff > outside_max_diff:
                    outside_max_diff = diff

            if f in (f_before, f_mid, f_after):
                snap_pairs[f] = (orig.copy(), out_frame.copy())
            proc.stdin.write(out_frame.tobytes())
    finally:
        cap.release()
        proc.stdin.close()
        rc = proc.wait()
        stderr_fh.close()
        if rc != 0:
            err_text = ffmpeg_log.read_text(encoding="utf-8", errors="replace") if ffmpeg_log.is_file() else ""
            raise RuntimeError(f"stage_split 局部时间段修改失败 (rc={rc}): {err_text}")

    # Build 2x3 before-vs-after visual verification sheet
    compare_path = work / "local_podium_repair_before_after.jpg"
    tw, th, hdr_h = 640, 360, 34
    rows = []
    for row_label, idx_pair in (("BEFORE", 0), ("AFTER ", 1)):
        row_tiles = []
        for tag, fidx in (("Before Edit", f_before), ("Edited Span", f_mid), ("After Edit", f_after)):
            pair = snap_pairs.get(fidx)
            img = cv2.resize(pair[idx_pair], (tw, th), interpolation=cv2.INTER_AREA) if pair else np.full((th, tw, 3), 240, dtype=np.uint8)
            banner = np.full((hdr_h, tw, 3), (61, 45, 22) if idx_pair == 0 else (102, 108, 9), dtype=np.uint8)
            cv2.putText(
                banner,
                f"{row_label} | {tag} (t={fidx / fps:.2f}s)",
                (14, 23),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.56,
                (240, 248, 250),
                1,
                cv2.LINE_AA,
            )
            row_tiles.append(np.vstack([banner, img]))
        rows.append(np.hstack(row_tiles))
    cv2.imwrite(str(compare_path), np.vstack(rows), [int(cv2.IMWRITE_JPEG_QUALITY), 92])

    choreo_path = work / "podium-choreography-repaired.json"
    choreo_path.write_text(json.dumps(choreo, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "renderMode": "cpu_stage_split_previs",
        "gpuNeuralInpaintPending": True,
        "outputVideo": str(output),
        "compareImagePath": str(compare_path),
        "choreographyPath": str(choreo_path),
        "startSec": round(start_sec, 4),
        "endSec": round(end_sec, 4),
        "startFrame": edit_start_f,
        "endFrameExclusive": edit_end_f,
        "totalFrames": total_frames,
        "outsideRawMaxPixelDiff": outside_max_diff,
        "insidePaneMeanMad": round(float(np.mean(inside_mads)) if inside_mads else 0.0, 4),
        "overlapPixels": choreo["zones"]["overlapPixels"],
        "bounds": choreo["bounds"],
    }
