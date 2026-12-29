"""Progressive Original-PPTX Slide Reveal Renderer (Phase 2).

Renders original editable PPTX slides so text, paragraphs, tables, equations, pictures,
and grouped diagrams appear progressively in sync with measured spoken narration beats
instead of holding a static full slide while only swapping subtitles.

Guarantees:
1. Preserves original slide styling, typography, CJK glyphs, chrome, and aspect ratio.
2. Reveals short text character-by-character, paragraphs line-by-line, tables row-by-row,
   chained equations step-by-step, and groups stage-by-stage in logical order.
3. Cumulative persistence: already-explained objects stay visible; later objects stay
   strictly hidden until their beat begins (no premature conclusion spoilers).
4. Explicit fail-stop on unsupported objects (SmartArt, Charts, non-equation OLE, media):
   raises ``UnsupportedSlideObjectError`` instead of silently degrading to static full slide.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from smartcourse.contracts.pptx_scene_graph import (
    SceneObject,
    SlideSceneGraph,
    align_beats_to_scene_objects,
)
from smartcourse.contracts.pptx_theme import DeckTheme, hex_to_rgb
from smartcourse.renderers.pillow_renderer import build_subtitle_pill_overlay


class UnsupportedSlideObjectError(RuntimeError):
    """Raised when a slide contains objects outside the Phase-2 supported PPTX scope."""

    def __init__(self, slide_num: int, unsupported: list[dict[str, Any]]) -> None:
        self.slide_num = slide_num
        self.unsupported = unsupported
        desc = "; ".join(f"{u.get('object_id')}({u.get('reason')})" for u in unsupported)
        super().__init__(f"Slide {slide_num} blocked: unsupported PPTX object(s): {desc}")


def _ease_out_cubic(u: float) -> float:
    u = max(0.0, min(1.0, float(u)))
    return 1.0 - (1.0 - u) ** 3


def _fit_orig_with_transform(
    orig_img: Image.Image,
    canvas_size: tuple[int, int],
    subtitle_top_y: int | None,
) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Fit original slide cleanly above subtitle band and return (fitted_rgb, (x_off, y_off, nw, nh))."""
    w, h = canvas_size
    src = orig_img.convert("RGB")
    if subtitle_top_y is None:
        avail_h = h
    else:
        avail_h = max(int(round(h * 0.84)), min(h - 84, int(subtitle_top_y) - 10))
    if avail_h >= h - 4:
        resized = src.resize((w, h), Image.LANCZOS)
        return np.array(resized, dtype=np.uint8), (0, 0, w, h)

    arr = np.array(src, dtype=np.uint8)
    edge_samples = np.concatenate(
        [
            arr[-min(16, arr.shape[0]) :, :, :].reshape(-1, 3),
            arr[:, : min(16, arr.shape[1]), :].reshape(-1, 3),
            arr[:, -min(16, arr.shape[1]) :, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_rgb = tuple(int(round(v)) for v in np.median(edge_samples, axis=0))
    ow, oh = src.size
    scale = min(w / float(max(1, ow)), avail_h / float(max(1, oh)))
    nw = max(1, int(round(ow * scale)))
    nh = max(1, int(round(oh * scale)))
    resized = src.resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGB", (w, h), bg_rgb)
    x_off = (w - nw) // 2
    y_off = max(0, (avail_h - nh) // 2)
    canvas.paste(resized, (x_off, y_off))
    return np.array(canvas, dtype=np.uint8), (x_off, y_off, nw, nh)


def _norm_to_px_rect(
    bbox_norm: list[float],
    fit_rect: tuple[int, int, int, int],
    canvas_size: tuple[int, int],
    pad_px: int = 4,
) -> tuple[int, int, int, int]:
    """Map normalized slide bbox [x, y, w, h] into fitted canvas pixel coords (x0, y0, x1, y1)."""
    x_off, y_off, nw, nh = fit_rect
    cw, ch = canvas_size
    bx, by, bw, bh = [float(v) for v in bbox_norm]
    x0 = max(0, min(cw - 1, int(math.floor(x_off + bx * nw)) - pad_px))
    y0 = max(0, min(ch - 1, int(math.floor(y_off + by * nh)) - pad_px))
    x1 = max(x0 + 1, min(cw, int(math.ceil(x_off + (bx + bw) * nw)) + pad_px))
    y1 = max(y0 + 1, min(ch, int(math.ceil(y_off + (by + bh) * nh)) + pad_px))
    return x0, y0, x1, y1


def _sample_border_fill(img_arr: np.ndarray, rect: tuple[int, int, int, int], fallback_rgb: tuple[int, int, int]) -> np.ndarray:
    """Sample clean background color right outside an object's bounding box perimeter to hide unrevealed objects cleanly."""
    h, w = img_arr.shape[:2]
    x0, y0, x1, y1 = rect
    samples: list[np.ndarray] = []
    if y0 >= 3:
        samples.append(img_arr[max(0, y0 - 4) : y0, x0:x1].reshape(-1, 3))
    if y1 + 3 < h:
        samples.append(img_arr[y1 : min(h, y1 + 4), x0:x1].reshape(-1, 3))
    if x0 >= 3:
        samples.append(img_arr[y0:y1, max(0, x0 - 4) : x0].reshape(-1, 3))
    if x1 + 3 < w:
        samples.append(img_arr[y0:y1, x1 : min(w, x1 + 4)].reshape(-1, 3))
    if samples:
        cat = np.concatenate(samples, axis=0)
        if len(cat) >= 8:
            med = np.median(cat, axis=0)
            return np.clip(med, 0, 255).astype(np.uint8)
    return np.array(fallback_rgb, dtype=np.uint8)


def _compute_obj_px_rects(
    objs: list[SceneObject],
    fit_rect: tuple[int, int, int, int],
    canvas_size: tuple[int, int],
) -> dict[str, tuple[int, int, int, int]]:
    """Compute neighbor-safe pixel rectangles for objects, expanding text/equation boxes
    downward slightly (within half the gap to any overlapping neighbor below) so LibreOffice
    line-wrapping descenders never leave unmasked slivers or get clipped on reveal.
    """
    cw, ch = canvas_size
    base: dict[str, tuple[int, int, int, int]] = {}
    for obj in objs:
        base[obj.object_id] = _norm_to_px_rect(obj.bbox_norm, fit_rect, canvas_size, pad_px=4)

    expanded: dict[str, tuple[int, int, int, int]] = {}
    for obj in objs:
        x0, y0, x1, y1 = base[obj.object_id]
        if obj.obj_type in ("textbox", "equation", "ole_equation"):
            # Find nearest horizontally overlapping object starting below y0
            nearest_below = ch
            for other in objs:
                if other.object_id == obj.object_id or other.parent_group_id == obj.object_id:
                    continue
                ox0, oy0, ox1, oy1 = base[other.object_id]
                # Skip full-slide decorative containers
                if (ox1 - ox0) >= int(fit_rect[2] * 0.92) and (oy1 - oy0) >= int(fit_rect[3] * 0.85):
                    continue
                horiz_overlap = min(x1, ox1) - max(x0, ox0) > 8
                if horiz_overlap and oy0 >= y1 - 2:
                    nearest_below = min(nearest_below, oy0)
            gap_below = max(0, nearest_below - y1)
            # Allow wrapped descender overhang up to 16px when not intruding on slide footer chrome
            footer_guard = int(round(fit_rect[1] + fit_rect[3] * 0.86))
            extra_bottom = min(24, max(gap_below - 2, 16 if y1 + 16 < footer_guard else 0))
            extra_right = min(10, max(0, cw - x1))
            y1 = min(ch, y1 + extra_bottom)
            x1 = min(cw, x1 + extra_right)
        expanded[obj.object_id] = (x0, y0, x1, y1)
    return expanded


def _build_clean_backdrop(
    full_arr: np.ndarray,
    reveal_objs: list[SceneObject],
    fit_rect: tuple[int, int, int, int],
    canvas_size: tuple[int, int],
    bg_rgb: tuple[int, int, int],
    rect_map: dict[str, tuple[int, int, int, int]] | None = None,
) -> np.ndarray:
    """Build slide backdrop preserving original header/footer chrome while masking out unrevealed objects."""
    backdrop = full_arr.copy()
    # Mask larger objects first, then finer objects, using perimeter median color
    for obj in sorted(reveal_objs, key=lambda o: o.bbox_norm[2] * o.bbox_norm[3], reverse=True):
        x0, y0, x1, y1 = (
            rect_map[obj.object_id]
            if (rect_map and obj.object_id in rect_map)
            else _norm_to_px_rect(obj.bbox_norm, fit_rect, canvas_size, pad_px=4)
        )
        if (x1 - x0) >= int(fit_rect[2] * 0.94) and (y1 - y0) >= int(fit_rect[3] * 0.88):
            continue  # Skip full-slide decorative background rectangle so slide background stays intact
        fill_col = _sample_border_fill(full_arr, (x0, y0, x1, y1), bg_rgb)
        backdrop[y0:y1, x0:x1] = fill_col
    return backdrop


def _blend_rect(
    dst: np.ndarray,
    src: np.ndarray,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    alpha: float,
    dy_offset: int = 0,
) -> None:
    if alpha <= 0.005 or x1 <= x0 or y1 <= y0:
        return
    h, w = dst.shape[:2]
    sy0, sy1 = max(0, y0), min(h, y1)
    sx0, sx1 = max(0, x0), min(w, x1)
    dy0 = sy0 + dy_offset
    dy1 = sy1 + dy_offset
    if dy0 < 0:
        sy0 -= dy0
        dy0 = 0
    if dy1 > h:
        sy1 -= (dy1 - h)
        dy1 = h
    if sy1 <= sy0 or sx1 <= sx0:
        return
    if alpha >= 0.995:
        dst[dy0:dy1, sx0:sx1] = src[sy0:sy1, sx0:sx1]
    else:
        a = float(alpha)
        roi_d = dst[dy0:dy1, sx0:sx1].astype(np.float32)
        roi_s = src[sy0:sy1, sx0:sx1].astype(np.float32)
        dst[dy0:dy1, sx0:sx1] = np.clip(roi_s * a + roi_d * (1.0 - a), 0, 255).astype(np.uint8)


def _draw_focus_accent(
    frame: np.ndarray,
    rect: tuple[int, int, int, int],
    accent_rgb: tuple[int, int, int],
    strength: float,
) -> None:
    """Draw subtle non-occluding left/bottom focus indicator while an object is actively revealing."""
    if strength <= 0.05:
        return
    x0, y0, x1, y1 = rect
    h, w = frame.shape[:2]
    bar_x0 = max(0, x0 - 8)
    bar_x1 = max(bar_x0 + 1, min(w, x0 - 3))
    bar_y0 = max(0, y0 + 4)
    bar_y1 = min(h, max(bar_y0 + 1, y1 - 4))
    a = min(0.85, 0.72 * strength)
    roi = frame[bar_y0:bar_y1, bar_x0:bar_x1].astype(np.float32)
    col = np.array(accent_rgb, dtype=np.float32).reshape(1, 1, 3)
    frame[bar_y0:bar_y1, bar_x0:bar_x1] = np.clip(col * a + roi * (1.0 - a), 0, 255).astype(np.uint8)


def _reveal_single_object(
    frame: np.ndarray,
    full_arr: np.ndarray,
    obj: SceneObject,
    by_id: dict[str, SceneObject],
    u: float,
    fit_rect: tuple[int, int, int, int],
    canvas_size: tuple[int, int],
    accent_rgb: tuple[int, int, int],
    rect_map: dict[str, tuple[int, int, int, int]] | None = None,
) -> None:
    """Composite a single PPTX object onto ``frame`` at normalized reveal progress ``u in [0, 1]``."""
    if u <= 0.0:
        return
    x0, y0, x1, y1 = (
        rect_map[obj.object_id]
        if (rect_map and obj.object_id in rect_map)
        else _norm_to_px_rect(obj.bbox_norm, fit_rect, canvas_size, pad_px=4)
    )
    mode = obj.reveal_mode
    is_active = 0.02 < u < 0.98

    if u >= 1.0:
        _blend_rect(frame, full_arr, x0, y0, x1, y1, 1.0)
        return

    e = _ease_out_cubic(u)

    if mode == "char_reveal":
        # Stepped character-aligned left-to-right wipe across short text/title box
        n_chars = max(3, len(obj.text.strip()) or 8)
        step_frac = min(1.0, math.ceil(e * n_chars) / float(n_chars))
        wx = x0 + max(1, int(round((x1 - x0) * step_frac)))
        _blend_rect(frame, full_arr, x0, y0, wx, y1, min(1.0, 0.35 + 0.65 * e))
        if is_active:
            _draw_focus_accent(frame, (x0, y0, wx, y1), accent_rgb, 1.0 - abs(2.0 * u - 1.0))
        return

    if mode == "line_reveal":
        # Paragraph / line-by-line progressive reveal
        n_lines = max(2, len(obj.paragraphs))
        if n_lines <= 1:
            n_lines = max(2, int(round((y1 - y0) / 44.0)))
        weights = [max(1, len(p.text)) for p in obj.paragraphs] if len(obj.paragraphs) >= 2 else [1] * n_lines
        tot_w = float(sum(weights))
        cum_y = float(y0)
        prog_lines = u * len(weights)
        for li, lw in enumerate(weights):
            band_h = (y1 - y0) * (lw / tot_w)
            ly0 = int(round(cum_y))
            ly1 = y1 if li == len(weights) - 1 else int(round(cum_y + band_h))
            cum_y += band_h
            local_u = max(0.0, min(1.0, prog_lines - li))
            if local_u <= 0.0:
                continue
            le = _ease_out_cubic(local_u)
            wx = x0 + max(1, int(round((x1 - x0) * le)))
            _blend_rect(frame, full_arr, x0, ly0, wx, ly1, min(1.0, 0.4 + 0.6 * le))
            if 0.05 < local_u < 0.95:
                _draw_focus_accent(frame, (x0, ly0, wx, ly1), accent_rgb, 0.85)
        return

    if mode == "row_reveal":
        # Table header first, then row-by-row synced reveal
        n_rows = max(2, len(obj.table_rows))
        row_h = (y1 - y0) / float(n_rows)
        prog_rows = u * n_rows
        for ri in range(n_rows):
            ry0 = int(round(y0 + ri * row_h))
            ry1 = y1 if ri == n_rows - 1 else int(round(y0 + (ri + 1) * row_h))
            local_u = max(0.0, min(1.0, prog_rows - ri))
            if local_u <= 0.0:
                continue
            le = _ease_out_cubic(local_u)
            wx = x0 + max(1, int(round((x1 - x0) * le)))
            _blend_rect(frame, full_arr, x0, ry0, wx, ry1, min(1.0, 0.35 + 0.65 * le))
            if 0.05 < local_u < 0.95:
                _draw_focus_accent(frame, (x0, ry0, wx, ry1), accent_rgb, 0.85)
        return

    if mode == "equation_step_reveal":
        steps = obj.equation_steps or [obj.text]
        n_st = max(2, len(steps))
        full_len = max(1, len(steps[-1]))
        fracs = [min(1.0, max(0.25, len(st) / float(full_len))) for st in steps]
        stage_f = u * n_st
        idx_st = min(n_st - 1, int(stage_f))
        prev_frac = fracs[idx_st - 1] if idx_st > 0 else 0.0
        cur_frac = prev_frac + (fracs[idx_st] - prev_frac) * _ease_out_cubic(stage_f - idx_st)
        wx = x0 + max(1, int(round((x1 - x0) * cur_frac)))
        _blend_rect(frame, full_arr, x0, y0, wx, y1, min(1.0, 0.4 + 0.6 * e))
        if is_active:
            _draw_focus_accent(frame, (x0, y0, wx, y1), accent_rgb, 0.9)
        return

    if mode == "group_logical_reveal" and obj.group_child_ids:
        children = [by_id[cid] for cid in obj.group_child_ids if cid in by_id]
        # Order children left-to-right then top-to-bottom (logical signal/derivation flow)
        children.sort(key=lambda c: (round(c.bbox_norm[0] / 0.14), round(c.bbox_norm[1], 3), c.z_order))
        n_ch = max(1, len(children))
        prog_ch = u * n_ch
        for ci, ch_obj in enumerate(children):
            local_u = max(0.0, min(1.0, prog_ch - ci))
            if local_u <= 0.0:
                continue
            cx0, cy0, cx1, cy1 = _norm_to_px_rect(ch_obj.bbox_norm, fit_rect, canvas_size, pad_px=2)
            le = _ease_out_cubic(local_u)
            _blend_rect(frame, full_arr, cx0, cy0, cx1, cy1, le, dy_offset=int(round((1.0 - le) * 6)))
        return

    # Default crisp fade_in with gentle 8px upward settle
    dy = int(round((1.0 - e) * 8))
    _blend_rect(frame, full_arr, x0, y0, x1, y1, e, dy_offset=dy)


def render_progressive_orig_slide(
    *,
    orig_png: Path | str,
    slide_graph: SlideSceneGraph,
    beat_timings: list[dict[str, Any]],
    total_dur_s: float,
    theme: DeckTheme,
    out_dir: Path | str,
    canvas_size: tuple[int, int] = (1920, 1080),
    fps: int = 24,
) -> tuple[list[np.ndarray], dict[str, Any]]:
    """Render progressive beat-aligned frames for an original editable PPTX slide.

    Raises ``UnsupportedSlideObjectError`` if the slide contains unsupported PPTX objects
    instead of silently falling back to static full-page display.
    Also saves start/mid/end verification keyframes and alignment telemetry in ``out_dir``.
    """
    if not slide_graph.progressive_supported:
        raise UnsupportedSlideObjectError(
            slide_graph.slide_num,
            [u.to_dict() for u in slide_graph.unsupported_objects],
        )

    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    w, h = canvas_size
    accent_rgb = hex_to_rgb(theme.native_style.get("chrome_primary", theme.native_style.get("title", "#0066B3")))
    bg_rgb = hex_to_rgb(slide_graph.bg_hex or theme.native_style.get("bg", "#F4F6F9"))

    # Pre-render subtitle pills and find reserved bottom band height
    pill_cache: dict[str, tuple[np.ndarray, np.ndarray, int, int] | None] = {}
    min_pill_y0: int | None = None
    for b in beat_timings:
        st = str(b.get("subtitle_text", ""))
        if st not in pill_cache:
            res = build_subtitle_pill_overlay(st, (w, h), theme=theme)
            if res is None:
                pill_cache[st] = None
            else:
                rgba, x0, y0 = res
                min_pill_y0 = y0 if min_pill_y0 is None else min(min_pill_y0, y0)
                pill_cache[st] = (
                    rgba[:, :, :3].astype(np.float32),
                    rgba[:, :, 3:4].astype(np.float32) / 255.0,
                    x0,
                    y0,
                )

    raw_orig = Image.open(orig_png).convert("RGB")
    full_arr, fit_rect = _fit_orig_with_transform(raw_orig, (w, h), min_pill_y0)

    schedule = align_beats_to_scene_objects(slide_graph, beat_timings)
    by_id = {o.object_id: o for o in slide_graph.objects}
    sched_objs = [by_id[s["object_id"]] for s in schedule if s["object_id"] in by_id]
    rect_map = _compute_obj_px_rects(slide_graph.objects, fit_rect, (w, h))

    backdrop_arr = _build_clean_backdrop(full_arr, sched_objs, fit_rect, (w, h), bg_rgb, rect_map=rect_map)
    nf = max(1, int(round(max(0.5, float(total_dur_s)) * fps)))

    def _active_sub(t_s: float) -> str:
        for b in beat_timings:
            if float(b.get("start_s", 0.0)) <= t_s <= float(b.get("end_s", 0.0)) + 1e-6:
                return str(b.get("subtitle_text", ""))
        return str(beat_timings[-1].get("subtitle_text", "")) if beat_timings else ""

    frames: list[np.ndarray] = []
    unique_states = 0
    prev_state_sig: tuple[Any, ...] | None = None
    prev_rendered: np.ndarray | None = None

    for fi in range(nf):
        t_s = fi / float(max(1, fps))
        sub_txt = _active_sub(t_s)
        # Quantize animation progress cleanly to 1/24 steps so static holds reuse exact array with zero CPU waste
        state_items: list[tuple[str, int]] = []
        for s_item in schedule:
            t0 = float(s_item["reveal_start_s"])
            t1 = max(t0 + 0.05, float(s_item["reveal_end_s"]))
            if fi >= nf - 2 or t_s >= t1:
                q_u = 24
            elif t_s < t0:
                q_u = 0
            else:
                q_u = max(1, min(23, int(round(24.0 * (t_s - t0) / (t1 - t0)))))
            state_items.append((s_item["object_id"], q_u))
        sig = (sub_txt, tuple(state_items))
        if sig == prev_state_sig and prev_rendered is not None:
            frames.append(prev_rendered)
            continue

        fr = backdrop_arr.copy()
        for (oid, q_u) in state_items:
            if q_u <= 0:
                continue
            obj = by_id.get(oid)
            if obj is None:
                continue
            _reveal_single_object(fr, full_arr, obj, by_id, q_u / 24.0, fit_rect, (w, h), accent_rgb, rect_map=rect_map)

        pill = pill_cache.get(sub_txt)
        if pill is not None:
            rgb_f, al_f, px0, py0 = pill
            ph, pw = rgb_f.shape[:2]
            roi = fr[py0 : py0 + ph, px0 : px0 + pw].astype(np.float32)
            fr[py0 : py0 + ph, px0 : px0 + pw] = np.clip(rgb_f * al_f + roi * (1.0 - al_f), 0, 255).astype(np.uint8)

        frames.append(fr)
        prev_state_sig = sig
        prev_rendered = fr
        unique_states += 1

    # Save start, mid, end keyframes for deterministic + visual verification
    start_idx = min(len(frames) - 1, max(0, int(round(0.08 * fps))))
    mid_idx = len(frames) // 2
    end_idx = len(frames) - 1
    kf_start = out_p / f"slide_{slide_graph.slide_num:02d}_start.png"
    kf_mid = out_p / f"slide_{slide_graph.slide_num:02d}_mid.png"
    kf_end = out_p / f"slide_{slide_graph.slide_num:02d}_end.png"
    Image.fromarray(frames[start_idx]).save(kf_start)
    Image.fromarray(frames[mid_idx]).save(kf_mid)
    Image.fromarray(frames[end_idx]).save(kf_end)

    # Quantify actual progressive visual change across start -> mid -> end (above subtitle band)
    check_h = min_pill_y0 - 10 if (min_pill_y0 is not None and min_pill_y0 > 200) else int(h * 0.85)
    diff_start_mid = float(np.mean(np.abs(frames[mid_idx][:check_h].astype(np.float32) - frames[start_idx][:check_h].astype(np.float32))))
    diff_mid_end = float(np.mean(np.abs(frames[end_idx][:check_h].astype(np.float32) - frames[mid_idx][:check_h].astype(np.float32))))
    diff_start_end = float(np.mean(np.abs(frames[end_idx][:check_h].astype(np.float32) - frames[start_idx][:check_h].astype(np.float32))))

    meta = {
        "slide_num": slide_graph.slide_num,
        "progressive_mode": "native_pptx_scene_graph",
        "object_count": len(slide_graph.objects),
        "scheduled_object_count": len(schedule),
        "unsupported_object_count": len(slide_graph.unsupported_objects),
        "unique_rendered_frames": unique_states,
        "total_frames": len(frames),
        "pixel_mae_start_to_mid": round(diff_start_mid, 3),
        "pixel_mae_mid_to_end": round(diff_mid_end, 3),
        "pixel_mae_start_to_end": round(diff_start_end, 3),
        "keyframes": {
            "start": str(kf_start),
            "mid": str(kf_mid),
            "end": str(kf_end),
        },
        "reveal_schedule": schedule,
    }
    (out_p / f"slide_{slide_graph.slide_num:02d}_progressive_schedule.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return frames, meta
