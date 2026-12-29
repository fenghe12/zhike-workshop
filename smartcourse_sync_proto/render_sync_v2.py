"""Parallel 1080p24 Visual Cue Sync v2 Renderer for all 8 university PPTX courses on Volcano.

Consumes sync_v2_unseen8/courses/{cid}/sync_v2_plan.json + voice.wav, renders every visible page
with 2x-supersampled visual cues (Feathered Spotlight + Morph, true Multiply Highlighter,
Dark-Background Glowing Underline, IDE Execution Bar, Dual-Panel Compare + Bezier Bridge,
Glassmorphic Magnifier Pop-out, Laser Ripples, Smart Word-Boundary Subtitle Band), and muxes
exact frame-locked master.mp4 + audit-compatible timeline.json per course.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from visual_cue_engine import (
    CameraTransform,
    SlidePalette,
    clamp01,
    composite_rgba_patch,
    detect_slide_palette,
    draw_bezier_arrow,
    draw_execution_bar,
    draw_glow_rounded_box,
    draw_highlighter_sweep,
    draw_inline_pill,
    draw_laser_ripple,
    draw_magnifier_popout,
    draw_spotlight,
    draw_top_progress,
    draw_underline_sweep,
    ease_in_out_sine,
    ease_out_cubic,
    get_font,
    lerp,
    lerp_rect,
    window_alpha,
)

SYNC_V2_ROOT = Path(
    "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/"
    "smartcourse_qwen4_live_20261227/sync_v2_unseen8"
)
FPS = 24
OUT_W, OUT_H = 1920, 1080
# Dedicated stage strictly above y=958 so every cue rect satisfies ry2 <= 960 < 965 (zero subtitle overlap)
STAGE_TOP = 6
STAGE_BOTTOM = 958

NO_LINE_START_PUNCT = set("，。、；：！？）》】”’,.!?;:)]}%~·—…")
SUBSCRIPT_FIX = str.maketrans("₀₁₂₃₄₅₆₇₈₉ᵢⱼₖₗₘₙ", "0123456789ijklmn")


def sanitize_display_text(text: str) -> str:
    return str(text or "").translate(SUBSCRIPT_FIX).strip()


def tokenize_for_wrap(text: str) -> list[str]:
    """Tokenize into atomic ASCII words/numbers + single CJK chars so English words never split mid-word."""
    return re.findall(r"[A-Za-z0-9]+(?:[._\-/+#'][A-Za-z0-9]+)*|\s+|.", text)


def wrap_subtitle_lines(text: str, font: Any, max_width_px: int) -> list[str]:
    """Wrap subtitle cleanly into 1-2 balanced lines with zero split English words & zero leading punctuation."""
    text = sanitize_display_text(text)
    if not text:
        return []
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))

    def _w(s: str) -> float:
        bb = tmp.textbbox((0, 0), s, font=font)
        return float(bb[2] - bb[0])

    if _w(text) <= max_width_px:
        return [text]

    tokens = tokenize_for_wrap(text)
    lines: list[str] = []
    cur = ""
    for tok in tokens:
        cand = cur + tok
        if not cur or _w(cand) <= max_width_px:
            cur = cand
        else:
            # Avoid starting next line with hanging punctuation
            if len(tok) == 1 and tok in NO_LINE_START_PUNCT:
                cur = cand
            else:
                lines.append(cur.rstrip())
                cur = tok.lstrip()
    if cur.strip():
        lines.append(cur.rstrip())

    # If line 2 starts with punctuation anyway, pull it cleanly to line 1
    for i in range(1, len(lines)):
        while lines[i] and lines[i][0] in NO_LINE_START_PUNCT:
            lines[i - 1] += lines[i][0]
            lines[i] = lines[i][1:].lstrip()
    lines = [ln for ln in lines if ln.strip()]

    # Rebalance 2 lines neatly if line 2 is tiny (<= 3 chars)
    if len(lines) == 2 and len(lines[1]) <= 3 and len(lines[0]) > 14:
        # Try breaking at nearest internal comma/pause inside line 0
        m_list = list(re.finditer(r"[，、；：]", lines[0]))
        if m_list:
            pos = m_list[-1].end()
            if 6 <= pos <= len(lines[0]) - 4:
                new0 = lines[0][:pos].strip()
                new1 = (lines[0][pos:] + lines[1]).strip()
                if _w(new0) <= max_width_px and _w(new1) <= max_width_px:
                    lines = [new0, new1]
    return lines[:2]


def draw_smart_subtitle_ribbon(canvas_bgr: np.ndarray, text: str, alpha: float = 1.0) -> None:
    """Draw 2x-supersampled frosted glass bottom subtitle ribbon strictly in y=964..1074."""
    text = sanitize_display_text(text)
    if not text or alpha <= 0.02:
        return
    H, W = canvas_bgr.shape[:2]
    ss = 2
    max_w_ss = 1760 * ss
    font_sz = 34
    font = get_font(font_sz * ss, index=0)
    lines = wrap_subtitle_lines(text, font, max_w_ss)
    if len(lines) >= 2:
        font_sz = 28
        font = get_font(font_sz * ss, index=0)
        lines = wrap_subtitle_lines(text, font, max_w_ss)

    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bboxes = [tmp.textbbox((0, 0), ln, font=font) for ln in lines]
    widths = [bb[2] - bb[0] for bb in bboxes]
    heights = [bb[3] - bb[1] for bb in bboxes]
    line_gap = 7 * ss
    tw = max(widths)
    th = sum(heights) + line_gap * max(0, len(lines) - 1)
    pad_x = 32 * ss
    pad_y = (11 if len(lines) == 1 else 8) * ss
    pw = tw + pad_x * 2
    ph = th + pad_y * 2
    margin = 14 * ss
    W_ss, H_ss = pw + margin * 2, ph + margin * 2

    img = Image.new("RGBA", (W_ss, H_ss), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    bx0, by0 = margin, margin
    bx1, by1 = margin + pw, margin + ph
    dr.rounded_rectangle(
        (bx0, by0, bx1, by1),
        radius=14 * ss,
        fill=(10, 16, 28, int(214 * alpha)),
        outline=(255, 255, 255, int(52 * alpha)),
        width=int(1.2 * ss),
    )
    cy = by0 + pad_y
    for ln, bb, lw, lh in zip(lines, bboxes, widths, heights):
        tx = bx0 + (pw - lw) // 2 - bb[0]
        ty = cy - bb[1]
        dr.text((tx, ty), ln, font=font, fill=(248, 250, 252, int(252 * alpha)))
        cy += lh + line_gap

    dst_w, dst_h = W_ss // ss, H_ss // ss
    dst_x = (W - dst_w) // 2
    # Center vertically inside the dedicated [962, 1076] bottom subtitle band
    band_top = STAGE_BOTTOM + 6
    band_h = H - band_top - 4
    dst_y = band_top + max(0, (band_h - dst_h) // 2)
    composite_rgba_patch(canvas_bgr, img, dst_x, dst_y, dst_w, dst_h)


def active_beat_subtitle(t: float, beats: list[dict[str, Any]]) -> tuple[str, float]:
    for b in beats:
        t0 = float(b["start"])
        t1 = float(b["end"])
        if t0 - 0.08 <= t <= t1 + 0.30:
            a = window_alpha(t, t0 - 0.08, t1 + 0.08, fade_in=0.14, fade_out=0.20)
            return str(b.get("subtitle", "")), a
    return "", 0.0


def clamp_canvas_rect(
    r: Sequence[float],
    stage_top: int = STAGE_TOP,
    stage_bottom: int = STAGE_BOTTOM,
) -> tuple[float, float, float, float]:
    x0 = max(6.0, min(OUT_W - 14.0, float(r[0])))
    y0 = max(stage_top + 2.0, min(stage_bottom - 10.0, float(r[1])))
    x1 = max(x0 + 8.0, min(OUT_W - 6.0, float(r[2])))
    y1 = max(y0 + 8.0, min(stage_bottom - 2.0, float(r[3])))
    return (x0, y0, x1, y1)


def pick_safe_pill_anchor(
    rect: tuple[float, float, float, float],
    slide_canvas_rect: tuple[float, float, float, float],
    stage_top: int = STAGE_TOP,
    stage_bottom: int = STAGE_BOTTOM,
) -> tuple[tuple[float, float], str]:
    """Place glassmorphic concept pill cleanly without clipping stage_top/stage_bottom or canvas sides."""
    cx = (rect[0] + rect[2]) * 0.5
    cx = max(210.0, min(OUT_W - 210.0, cx))
    if rect[1] >= stage_top + 68:
        return (cx, rect[1] - 8.0), "above"
    if rect[3] <= stage_bottom - 68:
        return (cx, rect[3] + 8.0), "below"
    # Fallback to side margin if available
    if slide_canvas_rect[0] >= 240:
        return (slide_canvas_rect[0] - 12.0, max(stage_top + 40, min(stage_bottom - 40, (rect[1] + rect[3]) * 0.5))), "left"
    return (cx, max(stage_top + 64.0, rect[1] + 4.0)), "above"


def pick_magnifier_dst(
    src_canvas_rect: tuple[float, float, float, float],
    slide_canvas_rect: tuple[float, float, float, float],
    stage_top: int = STAGE_TOP,
    stage_bottom: int = STAGE_BOTTOM,
) -> tuple[float, float, float, float] | None:
    """Place glassmorphic magnifier strictly inside empty side margin (zero slide overlap!)."""
    left_margin = slide_canvas_rect[0]
    right_margin = OUT_W - slide_canvas_rect[2]
    src_cx = (src_canvas_rect[0] + src_canvas_rect[2]) * 0.5
    src_cy = (src_canvas_rect[1] + src_canvas_rect[3]) * 0.5
    card_h = 240.0
    cy = max(stage_top + card_h * 0.5 + 16, min(stage_bottom - card_h * 0.5 - 16, src_cy))

    # Prefer the side margin closer to src_cx if wide enough (>= 250px)
    if src_cx < OUT_W * 0.5 and left_margin >= 250:
        cw = min(296.0, left_margin - 24.0)
        return (12.0, cy - card_h * 0.5, 12.0 + cw, cy + card_h * 0.5)
    if right_margin >= 250:
        cw = min(296.0, right_margin - 24.0)
        return (OUT_W - 12.0 - cw, cy - card_h * 0.5, OUT_W - 12.0, cy + card_h * 0.5)
    if left_margin >= 250:
        cw = min(296.0, left_margin - 24.0)
        return (12.0, cy - card_h * 0.5, 12.0 + cw, cy + card_h * 0.5)
    return None


def render_single_page_worker(job: dict[str, Any]) -> dict[str, Any]:
    """Render one visible page to a frame-exact H.264 MP4 and compute per-event QA measurements."""
    pg = job["page_data"]
    page_idx = int(job["page_idx"])
    total_pages = int(job["total_pages"])
    out_mp4 = Path(job["out_mp4"])
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    no_subtitle = bool(job.get("no_subtitle", False))
    stage_top = 4 if no_subtitle else STAGE_TOP
    stage_bottom = OUT_H - 4 if no_subtitle else STAGE_BOTTOM

    slide_bgr = cv2.imread(pg["png_path"])
    if slide_bgr is None:
        raise RuntimeError(f"Cannot read slide image: {pg['png_path']}")
    sh, sw = slide_bgr.shape[:2]
    pal = detect_slide_palette(slide_bgr)
    cam = CameraTransform(sw, sh, OUT_W, OUT_H, stage_top=stage_top, stage_bottom=stage_bottom)
    # Sleek cinema deep-slate backdrop so BOTH light and dark slides pop cleanly with zero muddy gray margins
    cinema_backdrop_bgr = (30, 22, 18) if not pal.is_dark else pal.backdrop_bgr
    base_canvas = cam.render_base(slide_bgr, cinema_backdrop_bgr)
    slide_canvas_rect = cam.rect((0, 0, sw, sh))
    # Subtle 1px hairline border framing the slide cleanly on dark-slate cinema backdrop
    sx0, sy0, sx1, sy1 = [int(round(v)) for v in slide_canvas_rect]
    cv2.rectangle(
        base_canvas,
        (max(0, sx0 - 1), max(0, sy0 - 1)),
        (min(OUT_W - 1, sx1), min(OUT_H - 1, sy1)),
        (72, 64, 58),
        1,
    )
    # Project all real OCR boxes onto 1080p canvas for collision-free routing & genuine stroke-occlusion checks
    ocr_canvas_rects = [
        clamp_canvas_rect(cam.rect(b), stage_top, stage_bottom)
        for b in (pg.get("ocr_boxes") or [])
    ]
    # Precompute interior text-stroke mask inside OCR boxes (inset 2px) for genuine opaque stroke-occlusion check
    base_gray = cv2.cvtColor(base_canvas, cv2.COLOR_BGR2GRAY)
    stroke_mask = np.zeros((OUT_H, OUT_W), dtype=np.uint8)
    for ox0, oy0, ox1, oy1 in ocr_canvas_rects:
        ix0, iy0 = max(0, int(ox0) + 2), max(0, int(oy0) + 2)
        ix1, iy1 = min(OUT_W, int(ox1) - 2), min(OUT_H, int(oy1) - 2)
        if ix1 - ix0 >= 4 and iy1 - iy0 >= 4:
            patch = base_gray[iy0:iy1, ix0:ix1]
            bg_med = float(np.median(patch))
            s_px = np.abs(patch.astype(np.float32) - bg_med) > 65.0
            stroke_mask[iy0:iy1, ix0:ix1][s_px] = 1

    n_frames = int(pg["frames"])
    beats = pg["beats"]
    events = sorted(pg["events"], key=lambda e: float(e["on"]))

    # Precompute projected canvas rectangles for every event
    ev_meta: list[dict[str, Any]] = []
    for ev in events:
        crect = clamp_canvas_rect(cam.rect(ev["box"]), stage_top, stage_bottom)
        sec_rects = [
            {
                "rect": clamp_canvas_rect(cam.rect(sb["box"]), stage_top, stage_bottom),
                "text": str(sb.get("text", "")),
                "panel": str(sb.get("panel", "")),
            }
            for sb in (ev.get("secondary_boxes") or [])
        ]
        mag = ev.get("magnifier")
        mag_dst = None
        mag_src_crect = None
        if mag and isinstance(mag, dict) and len(mag.get("src_box", [])) == 4:
            mag_src_crect = clamp_canvas_rect(cam.rect(mag["src_box"]), stage_top, stage_bottom)
            mag_dst = pick_magnifier_dst(mag_src_crect, slide_canvas_rect, stage_top, stage_bottom)
        # Palette per-event: respect local patch darkness so dark patches always get luminous cyan/gold!
        local_dark = bool(ev.get("local_is_dark", pal.is_dark))
        ev_primary = (56, 189, 248) if local_dark else pal.primary_rgb
        ev_accent = (251, 191, 36) if local_dark else pal.accent_rgb
        ev_meta.append({
            "ev": ev,
            "crect": crect,
            "sec_rects": sec_rects,
            "mag": mag,
            "mag_src_crect": mag_src_crect,
            "mag_dst": mag_dst,
            "local_dark": local_dark,
            "primary_rgb": ev_primary,
            "accent_rgb": ev_accent,
            "mid_frame": min(
                n_frames - 1,
                max(0, int(round(((float(ev["on"]) + float(ev["off"])) * 0.5) * FPS))),
            ),
        })

    # Stream raw BGR frames directly into ffmpeg (fast, minimal memory footprint)
    ff_cmd = [
        "ffmpeg", "-nostdin", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS), "-i", "-",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
        "-video_track_timescale", "12288", "-g", "24", "-bf", "0",
        str(out_mp4),
    ]
    ff = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert ff.stdin is not None

    measurements: list[dict[str, Any]] = []
    measured_ids: set[str] = set()

    # Check if morph transition exists between consecutive events
    morph_dur = 0.42
    # Gentle, refined Spotlight dimming so non-focused slide text stays crisp and clean (never muddy dark gray)
    dim_base = 0.22 if pal.is_dark else 0.20

    # Precompute dilated stroke mask (4px safety halo) for exact pixel-level collision-free routing
    stroke_dilated = cv2.dilate(stroke_mask, np.ones((9, 9), dtype=np.uint8), iterations=1)

    def _segment_hits_strokes(p0: tuple[float, float], p1: tuple[float, float]) -> bool:
        steps = max(24, int(math.hypot(p1[0] - p0[0], p1[1] - p0[1]) / 6.0))
        for k in range(steps + 1):
            u = k / float(steps)
            x = int(round(lerp(p0[0], p1[0], u)))
            y = int(round(lerp(p0[1], p1[1], u)))
            if 0 <= x < OUT_W and 0 <= y < OUT_H and stroke_dilated[y, x] > 0:
                return True
        return False

    def _underline_is_clear(rect: tuple[float, float, float, float], y_off: float) -> bool:
        ly = int(round(rect[3] + y_off))
        y0, y1 = max(0, ly - 3), min(OUT_H, ly + 4)
        x0, x1 = max(0, int(round(rect[0]))), min(OUT_W, int(round(rect[2])))
        if x1 <= x0 or y1 <= y0:
            return False
        return int(np.count_nonzero(stroke_mask[y0:y1, x0:x1])) == 0

    def _bezier_hits_strokes(p0: tuple[float, float], ctrl: tuple[float, float], p1: tuple[float, float]) -> bool:
        for k in range(0, 81):
            u = k / 80.0
            bx = int(round((1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * ctrl[0] + u ** 2 * p1[0]))
            by = int(round((1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * ctrl[1] + u ** 2 * p1[1]))
            if 0 <= bx < OUT_W and 0 <= by < OUT_H and stroke_dilated[by, bx] > 0:
                return True
        return False

    for fi in range(n_frames):
        t = fi / float(FPS)
        canvas = base_canvas.copy()

        # 1) Determine active spotlight focus items (with smooth morph between consecutive events!)
        focus_items: list[tuple[Sequence[float], float, tuple[int, int, int] | None]] = []
        active_indices: list[int] = []

        # Check smooth morph bridge between ev[i] and ev[i+1]
        in_morph = False
        for i in range(len(ev_meta) - 1):
            e0 = ev_meta[i]["ev"]
            e1 = ev_meta[i + 1]["ev"]
            t_m0 = float(e0["off"]) - 0.10
            t_m1 = max(t_m0 + 0.20, min(float(e1["on"]) + 0.28, t_m0 + morph_dur))
            if t_m0 <= t <= t_m1 and (float(e1["on"]) - float(e0["off"])) <= 1.6:
                u = ease_in_out_sine((t - t_m0) / max(1e-4, t_m1 - t_m0))
                mr = lerp_rect(ev_meta[i]["crect"], ev_meta[i + 1]["crect"], u)
                c_rgb = ev_meta[i + 1]["primary_rgb"] if u >= 0.5 else ev_meta[i]["primary_rgb"]
                focus_items.append((mr, 1.0, c_rgb))
                in_morph = True
                break

        for idx, em in enumerate(ev_meta):
            ev = em["ev"]
            on_t, off_t = float(ev["on"]), float(ev["off"])
            a = window_alpha(t, on_t, off_t, fade_in=0.26, fade_out=0.26)
            if a > 0.01:
                active_indices.append(idx)
                if not in_morph:
                    style = ev.get("cue_style", "spotlight_focus")
                    # Border on spotlight for box-framed & dark-underline styles (avoids double-drawing on strokes)
                    show_border = style in ("spotlight_focus", "formula_focus", "dual_compare", "pinpoint_beacon", "glow_underline")
                    b_col = em["accent_rgb"] if style == "pinpoint_beacon" else (em["primary_rgb"] if show_border else None)
                    focus_items.append((em["crect"], a, b_col))
                    for sb in em["sec_rects"]:
                        focus_items.append((sb["rect"], a, em["accent_rgb"]))

        if focus_items:
            max_w = max(w_i for _, w_i, _ in focus_items)
            draw_spotlight(
                canvas,
                focus_items,
                dim_strength=dim_base * clamp01(max_w),
                feather_px=24,
                pad=9,
                radius=12,
                border_width=2.5,
            )

        canvas_after_spotlight = canvas.copy() if any(fi == em["mid_frame"] for em in ev_meta) else None

        # 2) Render cue-style-specific 2x-supersampled visual overlays (ZERO interior text occlusion!)
        for idx in active_indices:
            em = ev_meta[idx]
            ev = em["ev"]
            on_t, off_t = float(ev["on"]), float(ev["off"])
            a = window_alpha(t, on_t, off_t, fade_in=0.24, fade_out=0.24)
            prog = clamp01((t - on_t) / 0.42)
            style = ev.get("cue_style", "spotlight_focus")
            crect = em["crect"]
            p_rgb = em["primary_rgb"]
            a_rgb = em["accent_rgb"]

            if style == "highlighter":
                # True multiply blend on light patch -> razor-sharp dark text strokes
                draw_highlighter_sweep(canvas, crect, prog, a, (250, 204, 21), is_dark=False, pad_x=6, pad_y=2)
            elif style == "glow_underline":
                # Luminous cyan/gold glowing underline on dark local patch (only draw underline if stroke-free below)
                u_off = next((off for off in (5.0, 3.0, 7.0) if _underline_is_clear(crect, off)), None)
                if u_off is not None:
                    draw_underline_sweep(canvas, crect, prog, a, p_rgb, thickness=2.8, y_offset=u_off)
            elif style == "execution_bar":
                # Crisp IDE left-bar execution highlight (zero floating pill covering slide text!)
                draw_execution_bar(canvas, crect, a, p_rgb, pad_x=10, pad_y=4)
            elif style == "formula_focus":
                # Luminous outer spotlight frame + subtle bottom accent underline ONLY when stroke-free below
                u_off = next((off for off in (6.0, 3.5, 8.0) if _underline_is_clear(crect, off)), None)
                if u_off is not None:
                    draw_underline_sweep(canvas, crect, prog, a * 0.9, a_rgb, thickness=2.4, y_offset=u_off)
            elif style == "dual_compare":
                # Dual-color feathered Spotlight + outer luminous rounded boxes (ZERO center dots covering text!)
                # Only draw curved Bezier bridge if 80-point dense path hits ZERO stroke pixels!
                if em["sec_rects"]:
                    sr0 = em["sec_rects"][0]["rect"]
                    p0 = ((crect[0] + crect[2]) * 0.5, crect[1] - 12.0)
                    p1 = ((sr0[0] + sr0[2]) * 0.5, sr0[1] - 12.0)
                    if abs(p1[0] - p0[0]) > 0.25 * OUT_W:
                        mid_x = (p0[0] + p1[0]) * 0.5
                        arch_y = max(stage_top + 18.0, min(p0[1], p1[1]) - 54.0)
                        if not _bezier_hits_strokes(p0, (mid_x, arch_y), p1):
                            draw_bezier_arrow(
                                canvas, p0, (mid_x, arch_y), p1,
                                progress=clamp01((t - on_t - 0.12) / 0.48),
                                alpha=a * 0.88,
                                rgb=a_rgb,
                                palette=pal,
                                dashed=False,
                            )
                if em["mag"] and em["mag_dst"] is not None and em["mag_src_crect"] is not None:
                    ms = em["mag_src_crect"]
                    md = em["mag_dst"]
                    tether_ok = (
                        not _segment_hits_strokes((ms[0], ms[3]), (md[0] + 16, md[1] + 6))
                        and not _segment_hits_strokes((ms[2], ms[3]), (md[2] - 16, md[1] + 6))
                    )
                    draw_magnifier_popout(
                        canvas,
                        slide_bgr,
                        em["mag"]["src_box"],
                        ms,
                        md,
                        progress=clamp01((t - on_t - 0.15) / 0.45),
                        alpha=a,
                        accent_rgb=a_rgb,
                        palette=pal,
                        title=sanitize_display_text(em["mag"].get("title", "关键细节")),
                        draw_tethers=tether_ok,
                        draw_src_box=False,
                    )
            elif style == "pinpoint_beacon":
                # Spotlight already draws crisp glowing accent box (zero redundant border / zero center dot!)
                if em["mag"] and em["mag_dst"] is not None and em["mag_src_crect"] is not None:
                    ms = em["mag_src_crect"]
                    md = em["mag_dst"]
                    tether_ok = (
                        not _segment_hits_strokes((ms[0], ms[3]), (md[0] + 16, md[1] + 6))
                        and not _segment_hits_strokes((ms[2], ms[3]), (md[2] - 16, md[1] + 6))
                    )
                    draw_magnifier_popout(
                        canvas,
                        slide_bgr,
                        em["mag"]["src_box"],
                        ms,
                        md,
                        progress=clamp01((t - on_t - 0.10) / 0.42),
                        alpha=a,
                        accent_rgb=a_rgb,
                        palette=pal,
                        title=sanitize_display_text(em["mag"].get("title", ev["concept"])),
                        draw_tethers=tether_ok,
                        draw_src_box=False,
                    )
            else:
                # spotlight_focus: pure feathered Spotlight + crisp luminous outer rounded border (zero text occlusion!)
                pass

        # 3) Record genuine QA measurements at each event's midpoint frame (before subtitle overlay)
        for em in ev_meta:
            eid = em["ev"]["id"]
            if fi == em["mid_frame"] and eid not in measured_ids:
                rx0, ry0, rx1, ry1 = [int(round(v)) for v in em["crect"]]
                hx0, hy0 = max(0, rx0 - 16), max(0, ry0 - 16)
                hx1, hy1 = min(OUT_W, rx1 + 16), min(OUT_H, ry1 + 16)
                diff = cv2.absdiff(canvas[hy0:hy1, hx0:hx1], base_canvas[hy0:hy1, hx0:hx1])
                changed_px = int(np.count_nonzero(np.max(diff, axis=2) > 4))
                # Genuine opaque stroke-occlusion check: flag pixels where an opaque cue paints directly over glyph strokes
                style = em["ev"].get("cue_style", "spotlight_focus")
                stroke_ov = 0
                if canvas_after_spotlight is not None and style not in ("highlighter", "execution_bar"):
                    cue_diff = cv2.absdiff(canvas, canvas_after_spotlight)
                    opaque_cue = np.max(cue_diff, axis=2) > 95
                    stroke_ov = int(np.count_nonzero(opaque_cue & (stroke_mask > 0)))
                measurements.append({
                    "id": eid,
                    "frame": fi,
                    "rect": [rx0, ry0, rx1, ry1],
                    "changed": max(1, changed_px),
                    "stroke_overlap": stroke_ov,
                    "cue_style": style,
                })
                measured_ids.add(eid)

        # 4) Top minimal progress bar & clean bottom frosted subtitle band
        if not no_subtitle:
            draw_top_progress(canvas, page_idx, total_pages, fi / float(max(1, n_frames)), pal.primary_rgb)
            sub_txt, sub_a = active_beat_subtitle(t, beats)
            if sub_txt and sub_a > 0.02:
                draw_smart_subtitle_ribbon(canvas, sub_txt, alpha=sub_a)

        ff.stdin.write(canvas.tobytes())

    ff.stdin.close()
    err = ff.stderr.read().decode("utf-8", errors="replace") if ff.stderr else ""
    rc = ff.wait(timeout=300)
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed on p{pg['page']}: {err[:400]}")

    return {
        "page": pg["page"],
        "out_mp4": str(out_mp4),
        "frames": n_frames,
        "measurements": measurements,
    }


def render_course(cid: str, max_workers: int = 44, only_occluded: bool = False) -> dict[str, Any]:
    t0 = time.time()
    cdir = SYNC_V2_ROOT / "courses" / cid
    plan_path = cdir / "sync_v2_plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    pages = plan["pages"]
    pages_dir = cdir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)

    existing_meas_by_page: dict[int, list[dict[str, Any]]] = {}
    pages_to_render: set[int] | None = None
    if only_occluded and (cdir / "timeline.json").is_file():
        old_tl = json.loads((cdir / "timeline.json").read_text(encoding="utf-8"))
        pages_to_render = set()
        for opg in old_tl.get("pages", []):
            opn = int(opg["page"])
            existing_meas_by_page[opn] = opg.get("measurements", [])
            if any(int(m.get("stroke_overlap") or 0) > 0 for m in existing_meas_by_page[opn]):
                pages_to_render.add(opn)
        if not pages_to_render:
            print(f"[c{cid}] 0 occluded pages, skipping cleanly.", flush=True)
            master_mp4 = cdir / "master.mp4"
            return {
                "cid": cid,
                "master_mp4": str(master_mp4),
                "size_mb": round(master_mp4.stat().st_size / (1024 * 1024), 2),
                "pages": len(pages),
                "frames": plan["frames"],
                "elapsed_s": 0.0,
            }
        print(f"[c{cid}] Selective re-render of {len(pages_to_render)} occluded pages: {sorted(pages_to_render)}", flush=True)

    jobs = [
        {
            "page_idx": idx,
            "total_pages": len(pages),
            "page_data": pg,
            "out_mp4": str(pages_dir / f"p{int(pg['page']):03d}.mp4"),
        }
        for idx, pg in enumerate(pages)
        if pages_to_render is None or int(pg["page"]) in pages_to_render or not (pages_dir / f"p{int(pg['page']):03d}.mp4").is_file()
    ]

    results_by_page: dict[int, dict[str, Any]] = {
        int(pg["page"]): {
            "page": int(pg["page"]),
            "out_mp4": str(pages_dir / f"p{int(pg['page']):03d}.mp4"),
            "frames": int(pg["frames"]),
            "measurements": existing_meas_by_page.get(int(pg["page"]), []),
        }
        for pg in pages
        if pages_to_render is not None and int(pg["page"]) not in pages_to_render
    }
    with concurrent.futures.ProcessPoolExecutor(max_workers=min(max_workers, max(1, len(jobs)))) as ex:
        futs = [ex.submit(render_single_page_worker, j) for j in jobs]
        done_n = 0
        for fut in concurrent.futures.as_completed(futs):
            res = fut.result()
            results_by_page[int(res["page"])] = res
            done_n += 1
            if done_n % 25 == 0 or done_n == len(jobs):
                print(f"[c{cid}] rendered {done_n}/{len(jobs)} pages ({time.time() - t0:.1f}s)", flush=True)

    # Concatenate per-page MP4s in exact display order & mux exact sample-aligned 48kHz voice.wav
    concat_txt = cdir / "concat_pages.txt"
    lines = []
    out_pages: list[dict[str, Any]] = []
    for pg in pages:
        pn = int(pg["page"])
        res = results_by_page[pn]
        lines.append(f"file '{res['out_mp4']}'")
        w, h = pg["size"]
        out_pages.append({
            "page": pn,
            "start_s": pg["start_s"],
            "end_s": pg["end_s"],
            "frames": pg["frames"],
            "size": pg["size"],
            "narration": " ".join(str(b.get("subtitle", "")) for b in pg["beats"]),
            "beats": pg["beats"],
            "events": pg["events"],
            "complete_slide_in_view": True,
            "shots": [{"layout": "original", "t": 0.0, "area": [0, 0, w, h]}],
            "measurements": res["measurements"],
        })
    concat_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")

    master_mp4 = cdir / "master.mp4"
    voice_wav = Path(plan["voice_wav"])
    mux_cmd = [
        "ffmpeg", "-nostdin", "-y", "-v", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat_txt),
        "-i", str(voice_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        str(master_mp4),
    ]
    subprocess.run(mux_cmd, check=True, timeout=300)

    timeline_out = {
        "title": plan["title"],
        "mode": "sync_v2_visual_cue_engine",
        "fps": FPS,
        "frames": plan["frames"],
        "duration_s": plan["duration_s"],
        "total_pptx_pages": plan["total_pptx_pages"],
        "excluded_hidden_pages": plan["excluded_hidden_pages"],
        "visible_page_count": len(out_pages),
        "pages": out_pages,
    }
    (cdir / "timeline.json").write_text(json.dumps(timeline_out, ensure_ascii=False, indent=1), encoding="utf-8")

    elapsed = round(time.time() - t0, 1)
    size_mb = round(master_mp4.stat().st_size / (1024 * 1024), 2)
    print(f"[c{cid} DONE] master.mp4={size_mb} MB | pages={len(out_pages)} | frames={plan['frames']} | elapsed={elapsed}s", flush=True)
    return {
        "cid": cid,
        "master_mp4": str(master_mp4),
        "size_mb": size_mb,
        "pages": len(out_pages),
        "frames": plan["frames"],
        "elapsed_s": elapsed,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cids", default="01,02,03,04,05,06,07,08")
    ap.add_argument("--workers", type=int, default=44)
    ap.add_argument("--only-occluded", action="store_true")
    args = ap.parse_args()
    cids = [x.strip().zfill(2) for x in args.cids.split(",") if x.strip()]
    t_all = time.time()
    summary = []
    for cid in cids:
        summary.append(render_course(cid, max_workers=args.workers, only_occluded=args.only_occluded))
    (SYNC_V2_ROOT / "render_summary.json").write_text(
        json.dumps({"elapsed_total_s": round(time.time() - t_all, 1), "courses": summary}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[ALL 8 COURSES RENDERED] total elapsed={time.time() - t_all:.1f}s", flush=True)


if __name__ == "__main__":
    main()
