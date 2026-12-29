"""Fast 5-second Pre-Render Visual & Prompt Gate executed before expensive GPU video rendering."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from smartcourse.contracts.pptx_theme import DeckTheme, default_style_contract, hex_to_rgb
from smartcourse.runtime.embodiment_guard import audit_raw_phrases


@dataclass
class VisualGateReport:
    passed: bool
    checks: dict[str, dict[str, Any]] = field(default_factory=dict)
    violations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _check_open_canvas_fidelity(arr: np.ndarray, contract: dict[str, Any], *, check_not_empty: bool = False) -> tuple[bool, dict[str, Any], list[str]]:
    h, w = arr.shape[:2]
    # Inspect content safe zone excluding header/footer chrome and subtitle strip
    roi = arr[int(h * 0.14) : int(h * 0.88), int(w * 0.04) : int(w * 0.96)].astype(np.int16)
    bg_rgb = np.array(hex_to_rgb(contract.get("bg_hex", "#D6DFE8"), (214, 223, 232)), dtype=np.int16)
    l1_bg = np.mean(np.abs(roi - bg_rgb), axis=2)
    bg_ratio = float(np.mean(l1_bg <= 24.0))
    # Only count white pixels that are genuinely distinct from the PPTX's own background color
    bright_white_ratio = float(
        np.mean((roi[:, :, 0] >= 245) & (roi[:, :, 1] >= 245) & (roi[:, :, 2] >= 245) & (l1_bg > 18.0))
    )

    th = contract.get("fidelity_thresholds") or {}
    min_bg = float(th.get("min_bg_pixel_ratio", 0.34))
    max_white = float(th.get("max_white_card_ratio", 0.28))
    mode = str(contract.get("card_container_mode", "open_canvas"))
    viols: list[str] = []
    if mode == "open_canvas":
        if bg_ratio < min_bg:
            viols.append(f"open_canvas_bg_ratio_too_low:{bg_ratio:.3f}<{min_bg:.2f}")
        if bright_white_ratio > max_white:
            viols.append(f"unauthorized_white_cards_detected:{bright_white_ratio:.3f}>{max_white:.2f}")
        if check_not_empty and bg_ratio > 0.968:
            viols.append(f"underpopulated_nearly_empty_slide:bg_ratio={bg_ratio:.4f}>0.968")
    return (
        len(viols) == 0,
        {"mode": mode, "bg_ratio": round(bg_ratio, 4), "bright_white_ratio": round(bright_white_ratio, 4), "min_bg": min_bg, "max_white": max_white},
        viols,
    )


def _check_subtitle_style_fidelity(arr: np.ndarray, contract: dict[str, Any], expect_subtitle: bool) -> tuple[bool, dict[str, Any], list[str]]:
    if not expect_subtitle:
        return True, {"skipped": True}, []
    h, w = arr.shape[:2]
    # Bottom subtitle band right of university footer
    roi_u8 = arr[int(h * 0.91) : int(h * 0.985), int(w * 0.22) : int(w * 0.95)]
    roi = roi_u8.astype(np.float32)
    bg_rgb = np.array(hex_to_rgb(contract.get("bg_hex", "#D6DFE8"), (214, 223, 232)), dtype=np.float32)
    l1_bg_sub = np.mean(np.abs(roi - bg_rgb), axis=2)
    luma = 0.299 * roi[:, :, 0] + 0.587 * roi[:, :, 1] + 0.114 * roi[:, :, 2]
    dark_pill_ratio = float(np.mean(luma < 95.0))
    white_box_ratio = float(
        np.mean((roi[:, :, 0] >= 242) & (roi[:, :, 1] >= 242) & (roi[:, :, 2] >= 242) & (l1_bg_sub > 18.0))
    )

    sub_cfg = contract.get("subtitle_style") or {}
    bg_rgba = sub_cfg.get("bg_rgba", [15, 23, 42, 178])
    expect_dark_pill = (0.299 * bg_rgba[0] + 0.587 * bg_rgba[1] + 0.114 * bg_rgba[2]) < 100.0
    viols: list[str] = []
    if expect_dark_pill:
        if white_box_ratio > 0.12:
            viols.append(f"subtitle_drifted_to_white_box:white={white_box_ratio:.3f},dark={dark_pill_ratio:.3f}")
        elif dark_pill_ratio < 0.015:
            viols.append(f"subtitle_dark_pill_missing:dark={dark_pill_ratio:.3f}")
    return (
        len(viols) == 0,
        {"expect_dark_pill": expect_dark_pill, "dark_pill_ratio": round(dark_pill_ratio, 4), "white_box_ratio": round(white_box_ratio, 4)},
        viols,
    )


def _check_occluded_solid_highlight(arr: np.ndarray) -> tuple[bool, dict[str, Any], list[str]]:
    """Detect solid saturated amber/orange blobs (>= 48x30 px) that erase interior node/table text."""
    h, w = arr.shape[:2]
    # Exclude compact focus tag strips near section headings; scan full content area via 24x24 block grid
    r = arr[:, :, 0].astype(np.int16)
    g = arr[:, :, 1].astype(np.int16)
    b = arr[:, :, 2].astype(np.int16)
    amber_mask = (r >= 180) & (r <= 240) & (g >= 80) & (g <= 145) & (b <= 35)
    # Downsample into 32x24 blocks (at 1080p); a solid occluded box fills >= 88% of a block with zero text contrast
    bh = max(16, int(round(28 * h / 1080.0)))
    bw = max(24, int(round(44 * w / 1920.0)))
    occluded_blocks = 0
    max_block_fill = 0.0
    for y0 in range(int(h * 0.16), int(h * 0.90) - bh, bh // 2):
        for x0 in range(int(w * 0.04), int(w * 0.96) - bw, bw // 2):
            blk = amber_mask[y0 : y0 + bh, x0 : x0 + bw]
            fill = float(np.mean(blk))
            if fill > max_block_fill:
                max_block_fill = fill
            if fill >= 0.88:
                occluded_blocks += 1
    viols: list[str] = []
    if occluded_blocks > 0:
        viols.append(f"solid_amber_occlusion_detected:blocks={occluded_blocks},max_fill={max_block_fill:.3f}")
    return (
        len(viols) == 0,
        {"occluded_blocks": occluded_blocks, "max_block_fill": round(max_block_fill, 4)},
        viols,
    )


def _check_bottom_edge_clipping(arr: np.ndarray, contract: dict[str, Any], expect_subtitle: bool) -> tuple[bool, dict[str, Any], list[str]]:
    """Detect non-background content ink clipped directly against the bottom frame edge."""
    if expect_subtitle:
        return True, {"skipped": True}, []
    h, w = arr.shape[:2]
    # Central content band right at the very bottom 4 pixels (excludes left university footer if any)
    band = arr[max(0, h - 5) : h, int(w * 0.24) : int(w * 0.80)].astype(np.int16)
    bg_rgb = np.array(hex_to_rgb(contract.get("bg_hex", "#D6DFE8"), (214, 223, 232)), dtype=np.int16)
    l1 = np.mean(np.abs(band - bg_rgb), axis=2)
    ink_ratio = float(np.mean(l1 > 32.0))
    viols: list[str] = []
    if ink_ratio > 0.012:
        viols.append(f"bottom_content_clipped_at_frame_edge:ink_ratio={ink_ratio:.4f}>0.012")
    return len(viols) == 0, {"bottom_edge_ink_ratio": round(ink_ratio, 4)}, viols


def _check_missing_glyph_boxes(arr: np.ndarray) -> tuple[bool, dict[str, Any], list[str]]:
    """Detect glyph-sized bordered rectangles with interior X diagonals (☒ / missing Symbol PUA tofu)."""
    h, w = arr.shape[:2]
    y_max = int(h * 0.90)
    sub = arr[:y_max, :, :].astype(np.int16)
    luma = 0.299 * sub[:, :, 0] + 0.587 * sub[:, :, 1] + 0.114 * sub[:, :, 2]
    chroma = np.max(sub, axis=2) - np.min(sub, axis=2)
    ink = (luma < 150.0) & (chroma < 45)

    cand_boxes: list[tuple[int, int, int, int]] = []
    try:
        from scipy.ndimage import find_objects, label as cc_label  # type: ignore[import-untyped]

        lbl, _ = cc_label(ink)
        for sl in find_objects(lbl):
            if sl is not None:
                cand_boxes.append((int(sl[1].start), int(sl[0].start), int(sl[1].stop), int(sl[0].stop)))
    except Exception:
        parent: dict[int, int] = {}
        boxes: dict[int, list[int]] = {}

        def _find(a: int) -> int:
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def _union(a: int, b: int) -> int:
            ra, rb = _find(a), _find(b)
            if ra == rb:
                return ra
            if ra > rb:
                ra, rb = rb, ra
            parent[rb] = ra
            bx, by = boxes[ra], boxes[rb]
            boxes[ra] = [min(bx[0], by[0]), min(bx[1], by[1]), max(bx[2], by[2]), max(bx[3], by[3])]
            return ra

        next_id = 1
        prev_runs: list[tuple[int, int, int]] = []
        ys, xs = np.nonzero(ink)
        if len(ys) > 0:
            row_starts = np.flatnonzero(np.diff(np.r_[-1, ys]))
            row_ends = np.r_[row_starts[1:], len(ys)]
            prev_y = -2
            for rs, re_ in zip(row_starts, row_ends):
                y = int(ys[rs])
                rx = xs[rs:re_]
                breaks = np.flatnonzero(np.diff(rx) > 1)
                starts = np.r_[0, breaks + 1]
                ends = np.r_[breaks, len(rx) - 1]
                cur_runs: list[tuple[int, int, int]] = []
                for s_i, e_i in zip(starts, ends):
                    x0, x1 = int(rx[s_i]), int(rx[e_i])
                    cid: int | None = None
                    if y == prev_y + 1:
                        for px0, px1, pid in prev_runs:
                            if px1 >= x0 - 1 and px0 <= x1 + 1:
                                if cid is None:
                                    cid = _find(pid)
                                    bx = boxes[cid]
                                    bx[0] = min(bx[0], x0)
                                    bx[2] = max(bx[2], x1)
                                    bx[3] = y
                                else:
                                    cid = _union(cid, pid)
                    if cid is None:
                        cid = next_id
                        next_id += 1
                        parent[cid] = cid
                        boxes[cid] = [x0, y, x1, y]
                    cur_runs.append((x0, x1, cid))
                prev_runs = cur_runs
                prev_y = y
            seen_r: set[int] = set()
            for k in parent:
                r = _find(k)
                if r not in seen_r:
                    seen_r.add(r)
                    bx0, by0, bx1, by1 = boxes[r]
                    cand_boxes.append((bx0, by0, bx1 + 1, by1 + 1))

    hits: list[dict[str, Any]] = []
    scale = h / 1080.0
    min_w, max_w = max(8, int(9 * scale)), int(44 * scale)
    min_h, max_h = max(12, int(13 * scale)), int(58 * scale)
    for x0, y0, x1, y1 in cand_boxes:
        bw, bh = x1 - x0, y1 - y0
        if not (min_w <= bw <= max_w and min_h <= bh <= max_h):
            continue
        aspect = bw / float(bh)
        if not (0.38 <= aspect <= 1.10):
            continue
        patch = ink[y0:y1, x0:x1]
        bt = max(1, min(2, bh // 8))
        bl = max(1, min(2, bw // 7))
        top_fill = float(np.mean(np.any(patch[:bt, :], axis=0)))
        bot_fill = float(np.mean(np.any(patch[-bt:, :], axis=0)))
        left_fill = float(np.mean(np.any(patch[:, :bl], axis=1)))
        right_fill = float(np.mean(np.any(patch[:, -bl:], axis=1)))
        if min(top_fill, bot_fill, left_fill, right_fill) < 0.78:
            continue
        n_samp = max(7, min(bw, bh) - 4)
        ts = np.linspace(0.20, 0.80, n_samp)
        d1_hits = 0
        d2_hits = 0
        for t in ts:
            iy = int(round(t * (bh - 1)))
            ix1 = int(round(t * (bw - 1)))
            ix2 = int(round((1.0 - t) * (bw - 1)))
            if np.any(patch[max(0, iy - 1) : min(bh, iy + 2), max(0, ix1 - 1) : min(bw, ix1 + 2)]):
                d1_hits += 1
            if np.any(patch[max(0, iy - 1) : min(bh, iy + 2), max(0, ix2 - 1) : min(bw, ix2 + 2)]):
                d2_hits += 1
        d1_r = d1_hits / float(n_samp)
        d2_r = d2_hits / float(n_samp)
        if min(d1_r, d2_r) < 0.72:
            continue
        cy, cx = bh // 2, bw // 2
        center_ink = float(np.mean(patch[max(0, cy - 1) : min(bh, cy + 2), max(0, cx - 1) : min(bw, cx + 2)]))
        if center_ink < 0.35:
            continue
        t_mid = float(np.mean(patch[bt + 1 : max(bt + 2, int(bh * 0.30)), max(bl + 1, int(bw * 0.38)) : min(bw - bl - 1, int(bw * 0.62))]))
        b_mid = float(np.mean(patch[min(bh - bt - 2, int(bh * 0.70)) : bh - bt - 1, max(bl + 1, int(bw * 0.38)) : min(bw - bl - 1, int(bw * 0.62))]))
        l_mid = float(np.mean(patch[max(bt + 1, int(bh * 0.38)) : min(bh - bt - 1, int(bh * 0.62)), bl + 1 : max(bl + 2, int(bw * 0.30))]))
        r_mid = float(np.mean(patch[max(bt + 1, int(bh * 0.38)) : min(bh - bt - 1, int(bh * 0.62)), min(bw - bl - 2, int(bw * 0.70)) : bw - bl - 1]))
        if max(t_mid, b_mid, l_mid, r_mid) > 0.35:
            continue
        hits.append({"bbox_px": [x0, y0, x1, y1], "size_px": [bw, bh]})

    viols: list[str] = []
    if hits:
        viols.append(f"missing_glyph_crossed_box_detected:count={len(hits)},first_bbox={hits[0]['bbox_px']}")
    return (
        len(viols) == 0,
        {"crossed_box_count": len(hits), "boxes": hits[:8]},
        viols,
    )


def check_missing_glyph_boxes_png(png_path: Path | str) -> tuple[bool, dict[str, Any], list[str]]:
    arr = np.array(Image.open(png_path).convert("RGB"), dtype=np.uint8)
    return _check_missing_glyph_boxes(arr)


def run_pre_render_gate(
    frame_png: Path | str | None = None,
    theme: DeckTheme | None = None,
    expect_subtitle: bool = False,
    manim_source: str | None = None,
    gesture_phrases: list[dict[str, Any]] | None = None,
    gesture_dur_s: float = 0.0,
    student_prompt_text: str | None = None,
    screen_side: str = "viewer_left",
    is_orig_slide: bool = False,
) -> VisualGateReport:
    """Verify pixel style fidelity, text legibility, missing-glyph tofu boxes, edge clipping, Manim safety, and Vidu/TTS invariants."""
    contract = theme.get_style_contract() if theme is not None else default_style_contract()
    checks: dict[str, dict[str, Any]] = {}
    all_viols: list[str] = []

    if frame_png and Path(frame_png).is_file():
        arr = np.array(Image.open(frame_png).convert("RGB"), dtype=np.uint8)
        if not is_orig_slide:
            ok_bg, info_bg, v_bg = _check_open_canvas_fidelity(arr, contract, check_not_empty=(theme is not None))
            checks["open_canvas_fidelity"] = {"passed": ok_bg, **info_bg}
            all_viols.extend(v_bg)

            ok_sub, info_sub, v_sub = _check_subtitle_style_fidelity(arr, contract, expect_subtitle=expect_subtitle)
            checks["subtitle_style_fidelity"] = {"passed": ok_sub, **info_sub}
            all_viols.extend(v_sub)

            ok_occ, info_occ, v_occ = _check_occluded_solid_highlight(arr)
            checks["text_occlusion_contrast"] = {"passed": ok_occ, **info_occ}
            all_viols.extend(v_occ)

        ok_clip, info_clip, v_clip = _check_bottom_edge_clipping(arr, contract, expect_subtitle=expect_subtitle)
        checks["bottom_edge_clipping"] = {"passed": ok_clip, **info_clip}
        all_viols.extend(v_clip)

        ok_tofu, info_tofu, v_tofu = _check_missing_glyph_boxes(arr)
        checks["missing_glyph_boxes"] = {"passed": ok_tofu, **info_tofu}
        all_viols.extend(v_tofu)

    if manim_source:
        m_viols: list[str] = []
        if "Indicate(" in manim_source and "rate_func=smooth" in manim_source:
            m_viols.append("manim_indicate_with_smooth_rate_func_risk")
        if contract.get("card_container_mode") == "open_canvas" and "fill_color='#FFFFFF', fill_opacity=1.0" in manim_source and "outer = Rectangle" in manim_source:
            m_viols.append("manim_white_card_shell_violates_open_canvas_contract")
        checks["manim_preflight"] = {"passed": len(m_viols) == 0, "violations": m_viols}
        all_viols.extend(m_viols)

    if gesture_phrases is not None:
        g_issues = audit_raw_phrases(gesture_phrases, max(1.0, gesture_dur_s), screen_side=screen_side)
        hard_g = [x for x in g_issues if ("wandering_gaze" in x or "reversed_screen_side" in x or "empty_action_phrases" in x)]
        checks["vidu_embodiment_preflight"] = {"passed": len(hard_g) == 0, "issues": g_issues}
        all_viols.extend(hard_g)

    if student_prompt_text is not None:
        s_ok = bool(student_prompt_text.strip())
        checks["student_tts_preflight"] = {"passed": s_ok, "has_prompt_text": s_ok}
        if not s_ok:
            all_viols.append("empty_student_zero_shot_prompt_text")

    return VisualGateReport(passed=(len(all_viols) == 0), checks=checks, violations=all_viols)


def run_vidu_post_gate(
    vidu_result: dict[str, Any],
    min_motion_diff: float = 1.2,
) -> VisualGateReport:
    """Post-render pixel gate checking Vidu avatar gaze stability AND anti-stiffness motion."""
    viols: list[str] = []
    gaze = vidu_result.get("gaze_stability") or {}
    motion = vidu_result.get("motion_score") or {}
    g_ok = bool(gaze.get("gaze_stable", True))
    m_mean = float(motion.get("mean_diff", 0.0))
    if not g_ok:
        viols.append(
            f"avatar_gaze_unstable:head_x_std={gaze.get('head_x_std_px')},eye_p95={gaze.get('eye_band_diff_p95')}"
        )
    if m_mean < min_motion_diff:
        viols.append(f"avatar_motion_too_stiff:mean_diff={m_mean:.2f}<{min_motion_diff:.2f}")
    return VisualGateReport(
        passed=(len(viols) == 0),
        checks={"gaze_stability": gaze, "motion_score": motion},
        violations=viols,
    )
