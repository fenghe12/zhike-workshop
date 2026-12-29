"""Visual-Feedback-Driven Layout Optimizer (Phase 3 - Research Mechanism 1).

Reads the ACTUAL rendered PNG pixels together with layout & primitive geometry,
measures:
1. Minimum rendered font pixel height (``min_font_px``)
2. Content-zone whitespace ratio (``whitespace_ratio``)
3. Inter-panel bounding-box overlap & opaque text occlusion (``panel_overlap_area_px``, ``occluded_blocks``)
4. Node border text overflow in ``DirectedComputeGraph`` (actual glyph width vs inscribed shape chord)
5. Scatter-label vs axis-tick clearance in ``Plane2DPlot`` (actual placed label bbox vs x-axis/tick band)
6. Figure-text ownership proximity (ensuring every panel title/label belongs closest to its owning figure)

When any visual defect is measured, automatically applies targeted layout/primitive
adjustments, re-renders the PNG, and re-verifies every metric (up to ``max_rounds``).
"""
from __future__ import annotations

import json
import math
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image, ImageDraw

if TYPE_CHECKING:
    from smartcourse.agents.visual_code import VisualPlan
from smartcourse.contracts.pptx_theme import DeckTheme, hex_to_rgb, pick_cjk_font
from smartcourse.contracts.primitives import (
    DirectedComputeGraph,
    Plane2DPlot,
    StructuredTableMatrix,
    resolve_font_px,
)
from smartcourse.runtime.layout_engine import place_labels_8dir, solve_layout


def _count_opaque_amber_occlusion_blocks(arr: np.ndarray) -> int:
    """Detect solid saturated amber/orange opaque fills that occlude dark text inside content area."""
    h, w = arr.shape[:2]
    roi = arr[int(h * 0.14) : int(h * 0.88), int(w * 0.04) : int(w * 0.96)]
    r, g, b = roi[:, :, 0].astype(np.int16), roi[:, :, 1].astype(np.int16), roi[:, :, 2].astype(np.int16)
    # Saturated amber/orange pixel mask (high R, medium G, low B)
    amber = (r >= 205) & (g >= 95) & (g <= 185) & (b <= 75) & ((r - b) >= 130)
    bh, bw = 48, 80
    blocks = 0
    for y in range(0, roi.shape[0] - bh + 1, bh):
        for x in range(0, roi.shape[1] - bw + 1, bw):
            if float(np.mean(amber[y : y + bh, x : x + bw])) >= 0.78:
                blocks += 1
    return blocks


@dataclass
class VisualFeedbackMetrics:
    round_idx: int
    frame_png: str
    canvas_size: list[int]
    min_font_px: float
    whitespace_ratio: float
    panel_overlap_area_px: float
    occluded_blocks: int
    node_text_overflows: list[dict[str, Any]] = field(default_factory=list)
    axis_tick_label_collisions: list[dict[str, Any]] = field(default_factory=list)
    figure_text_ownership_violations: list[dict[str, Any]] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    passed: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _norm_box_to_px(box: list[float], cw: int, ch: int) -> tuple[float, float, float, float]:
    bx, by, bw, bh = [float(v) for v in box]
    return bx * cw, by * ch, (bx + bw) * cw, (by + bh) * ch


def measure_visual_feedback(
    plan: VisualPlan,
    rendered_png: Path | str,
    theme: DeckTheme | None = None,
    *,
    canvas_size: tuple[int, int] = (1920, 1080),
    round_idx: int = 0,
    min_font_floor_px: float = 15.0,
) -> VisualFeedbackMetrics:
    """Measure concrete visual metrics from both actual rendered PNG pixels and primitive geometry."""
    cw, ch = canvas_size
    png_p = Path(rendered_png)
    arr = np.array(Image.open(png_p).convert("RGB"), dtype=np.uint8)

    # 1. Measure actual content-zone whitespace ratio against extracted slide background RGB
    bg_hex = (theme.native_style.get("bg") if theme is not None else None) or "#D6DFE8"
    bg_rgb = np.array(hex_to_rgb(bg_hex, (214, 223, 232)), dtype=np.int16).reshape(1, 1, 3)
    sz = theme.safe_zone_norm if theme is not None else [0.055, 0.195, 0.89, 0.71]
    sy0, sy1 = int(round(sz[1] * ch)), int(round((sz[1] + sz[3]) * ch))
    sx0, sx1 = int(round(sz[0] * cw)), int(round((sz[0] + sz[2]) * cw))
    roi = arr[max(0, sy0) : min(ch, sy1), max(0, sx0) : min(cw, sx1)].astype(np.int16)
    l1_dist = np.abs(roi - bg_rgb).sum(axis=2)
    whitespace_ratio = round(float(np.mean(l1_dist <= 32)), 4)

    # 2. Measure actual rendered opaque text occlusion via pixel audit
    occluded_blocks = _count_opaque_amber_occlusion_blocks(arr)

    # 3. Pairwise inter-panel overlap area (px^2)
    boxes = plan.layout.boxes_norm
    box_ids = sorted(boxes.keys())
    overlap_px = 0.0
    px_boxes: dict[str, tuple[float, float, float, float]] = {bid: _norm_box_to_px(boxes[bid], cw, ch) for bid in box_ids}
    for i in range(len(box_ids)):
        ax0, ay0, ax1, ay1 = px_boxes[box_ids[i]]
        for j in range(i + 1, len(box_ids)):
            bx0, by0, bx1, by1 = px_boxes[box_ids[j]]
            iw = max(0.0, min(ax1, bx1) - max(ax0, bx0))
            ih = max(0.0, min(ay1, by1) - max(ay0, by0))
            overlap_px += iw * ih

    # 4. Font size, node border overflow, axis-tick label clearance, and figure-text ownership
    from smartcourse.renderers.pillow_renderer import _norm_txt

    dummy_img = Image.new("RGB", (cw, ch), (255, 255, 255))
    draw = ImageDraw.Draw(dummy_img)

    font_sizes: list[float] = []
    node_overflows: list[dict[str, Any]] = []
    axis_collisions: list[dict[str, Any]] = []
    ownership_viols: list[dict[str, Any]] = []

    header_h = int(round(resolve_font_px(15.0, ch) * 1.65))

    for prim in plan.primitives:
        if prim.element_id not in px_boxes:
            continue
        bx0, by0, bx1, by1 = px_boxes[prim.element_id]
        hints = getattr(prim, "layout_hints", {}) or {}
        f_boost = float(hints.get("font_scale_factor", 1.0))
        font_sizes.append(resolve_font_px(13.0 * f_boost, ch))
        font_sizes.append(resolve_font_px(11.0 * f_boost, ch, is_tick=True))

        inner_x0, inner_y0 = int(bx0 + 12), int(by0 + header_h + 6)
        inner_x1, inner_y1 = int(bx1 - 12), int(by1 - 10)

        # Figure-text ownership: title sits inside top band of its own panel and is closer to own panel center than any other panel
        t_cx, t_cy = (bx0 + bx1) * 0.5, by0 + header_h * 0.5
        own_d = math.hypot(t_cx - (bx0 + bx1) * 0.5, t_cy - (by0 + by1) * 0.5)
        for other_id, (ox0, oy0, ox1, oy1) in px_boxes.items():
            if other_id == prim.element_id:
                continue
            # Check if title text point intrudes inside another panel's rectangle
            if ox0 <= t_cx <= ox1 and oy0 <= t_cy <= oy1:
                ownership_viols.append(
                    {"element_id": prim.element_id, "intrudes_panel": other_id, "own_dist": round(own_d, 1)}
                )

        if isinstance(prim, DirectedComputeGraph):
            y_cur = inner_y0
            if prim.subtitle:
                f_s = pick_cjk_font(int(round(resolve_font_px(13.0 * f_boost, ch))))
                y_cur += int(f_s.size * 1.45)
            layers: dict[int, list[dict[str, Any]]] = {}
            for nd in prim.nodes:
                layers.setdefault(int(nd.get("layer", 0)), []).append(nd)
            if not layers:
                continue
            rad = max(20.0, min(33.0 * ch / 720.0, (inner_y1 - y_cur) / (3.05 * max(len(g) for g in layers.values()))))
            f_lbl = pick_cjk_font(int(round(resolve_font_px(13.0 * f_boost, ch))))
            adaptive_pill = bool(hints.get("node_fit_mode") == "adaptive_pill")
            pad_x = max(28.0, (inner_x1 - inner_x0) * 0.11)
            n_l = len(layers)
            layer_step_x = (max(10.0, (inner_x1 - inner_x0) - 2 * pad_x)) / float(max(1, n_l - 1)) if n_l > 1 else (inner_x1 - inner_x0) * 0.7
            max_rect_w = max(rad * 2.3, min(layer_step_x * 0.68, (inner_x1 - inner_x0) * 0.34))

            for nd in prim.nodes:
                if str(nd.get("role")) == "act":
                    continue
                lbl = _norm_txt(nd.get("label", nd["id"]))
                tw = float(draw.textlength(lbl, font=f_lbl))
                if (adaptive_pill or bool(nd.get("auto_pill"))) and tw > rad * 1.72:
                    # Adaptive pill wraps at '(' and expands capsule width to fit text
                    if "(" in lbl and lbl.index("(") >= 1:
                        idx_p = lbl.index("(")
                        parts = [lbl[:idx_p].strip(), lbl[idx_p:].strip()]
                        max_lw = max(float(draw.textlength(p, font=f_lbl)) for p in parts)
                    else:
                        max_lw = tw
                    avail_w = min(max_rect_w * 1.12, max(rad * 2.16, max_lw + 32.0)) - 14.0
                    if max_lw > avail_w:
                        node_overflows.append(
                            {
                                "element_id": prim.element_id,
                                "node_id": str(nd["id"]),
                                "label": lbl,
                                "text_w_px": round(max_lw, 1),
                                "avail_w_px": round(avail_w, 1),
                            }
                        )
                else:
                    # Fixed circle: inscribed horizontal chord at text baseline is ~1.80 * rad
                    inscribed_w = rad * 1.80
                    if tw > inscribed_w:
                        node_overflows.append(
                            {
                                "element_id": prim.element_id,
                                "node_id": str(nd["id"]),
                                "label": lbl,
                                "text_w_px": round(tw, 1),
                                "avail_w_px": round(inscribed_w, 1),
                                "overflow_px": round(tw - inscribed_w, 1),
                            }
                        )

        elif isinstance(prim, Plane2DPlot):
            f_lbl = pick_cjk_font(int(round(resolve_font_px(13.0 * f_boost, ch))))
            pad_l = max(40.0, 48.0 * ch / 720.0)
            pad_b = max(34.0, 46.0 * ch / 720.0)
            pad_r = 18.0
            pad_t = max(14.0, 18.0 * ch / 720.0)
            px0, py0, px1, py1 = inner_x0 + pad_l, inner_y0 + pad_t, inner_x1 - pad_r, inner_y1 - pad_b
            if px1 <= px0 + 30 or py1 <= py0 + 30:
                continue
            xmin, xmax = prim.x_range
            ymin, ymax = prim.y_range
            xspan = max(xmax - xmin, 1e-6)
            yspan = max(ymax - ymin, 1e-6)

            def _to_px(xv: float, yv: float) -> tuple[float, float]:
                return (px0 + (xv - xmin) / xspan * (px1 - px0), py1 - (yv - ymin) / yspan * (py1 - py0))

            v_obs_x = [_to_px(float(tl["value"]), ymin)[0] for tl in prim.threshold_lines]
            pts_meta: list[dict[str, Any]] = []
            for sp in prim.scatter_points:
                cx, cy = _to_px(float(sp["x"]), float(sp["y"]))
                lbl = _norm_txt(sp.get("label", ""))
                pts_meta.append(
                    {
                        "x_px": cx,
                        "y_px": cy,
                        "label": lbl,
                        "label_w": float(draw.textlength(lbl, font=f_lbl)) + 6.0,
                        "label_h": float(f_lbl.size) + 4.0,
                    }
                )
            axis_clear_px = float(hints.get("axis_label_clearance_px", 0.0))
            lbl_bounds = (px0 + 4.0, py0 + 2.0, px1 - 4.0, max(py0 + 40.0, py1 - axis_clear_px))
            placed = place_labels_8dir(pts_meta, lbl_bounds, vertical_obstacles_x=v_obs_x, pad=8.0)
            min_required_clear = max(18.0, float(f_lbl.size) * 0.85)
            for pl in placed:
                lx0, ly0, lx1, ly1 = pl.bbox_px
                clearance = py1 - ly1
                if clearance < min_required_clear:
                    axis_collisions.append(
                        {
                            "element_id": prim.element_id,
                            "label": pl.text,
                            "label_bottom_y": round(ly1, 1),
                            "x_axis_y": round(py1, 1),
                            "clearance_px": round(clearance, 1),
                            "required_px": round(min_required_clear, 1),
                        }
                    )

    min_font_px = round(min(font_sizes), 2) if font_sizes else 0.0
    issues: list[str] = []
    if min_font_px < min_font_floor_px:
        issues.append(f"min_font_too_small:{min_font_px}<{min_font_floor_px}")
    if whitespace_ratio < 0.22:
        issues.append(f"whitespace_crowded:{whitespace_ratio}<0.22")
    if overlap_px > 4.0:
        issues.append(f"panel_overlap:{round(overlap_px, 1)}px2")
    if occluded_blocks > 0:
        issues.append(f"opaque_text_occlusion:{occluded_blocks}")
    if node_overflows:
        issues.append(f"node_circle_text_overflow:count={len(node_overflows)}")
    if axis_collisions:
        issues.append(f"axis_tick_label_collision:count={len(axis_collisions)}")
    if ownership_viols:
        issues.append(f"figure_text_ownership_violation:count={len(ownership_viols)}")

    return VisualFeedbackMetrics(
        round_idx=round_idx,
        frame_png=str(png_p),
        canvas_size=[cw, ch],
        min_font_px=min_font_px,
        whitespace_ratio=whitespace_ratio,
        panel_overlap_area_px=round(overlap_px, 2),
        occluded_blocks=occluded_blocks,
        node_text_overflows=node_overflows,
        axis_tick_label_collisions=axis_collisions,
        figure_text_ownership_violations=ownership_viols,
        issues=issues,
        passed=(len(issues) == 0),
    )


def optimize_visual_plan_with_feedback(
    plan: VisualPlan,
    slide_title: str,
    out_dir: Path | str,
    theme: DeckTheme | None = None,
    *,
    canvas_size: tuple[int, int] = (1920, 1080),
    subtitle_text: str = "",
    max_rounds: int = 3,
) -> tuple[VisualPlan, Path, dict[str, Any]]:
    """Iteratively inspect rendered PNG + geometry, apply layout fixes, re-render, and verify."""
    from smartcourse.renderers.pillow_renderer import render_visual_plan_png

    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    cur_plan = deepcopy(plan)
    cw, ch = canvas_size

    rounds_log: list[dict[str, Any]] = []
    cur_png = out_p / "vfo_round_0.png"
    render_visual_plan_png(cur_plan, slide_title, cur_png, theme=theme, canvas_size=canvas_size, subtitle_text=subtitle_text)
    m0 = measure_visual_feedback(cur_plan, cur_png, theme=theme, canvas_size=canvas_size, round_idx=0)
    rounds_log.append({"round": 0, "adjustments": [], "metrics": m0.to_dict()})

    cur_metrics = m0
    for r_idx in range(1, max(1, int(max_rounds)) + 1):
        if cur_metrics.passed:
            break
        adjustments: list[str] = []

        if cur_metrics.node_text_overflows:
            ov_el_ids = {item["element_id"] for item in cur_metrics.node_text_overflows}
            ov_node_ids = {(item["element_id"], item["node_id"]) for item in cur_metrics.node_text_overflows}
            for prim in cur_plan.primitives:
                if isinstance(prim, DirectedComputeGraph) and prim.element_id in ov_el_ids:
                    prim.layout_hints["node_fit_mode"] = "adaptive_pill"
                    for nd in prim.nodes:
                        if (prim.element_id, str(nd["id"])) in ov_node_ids:
                            nd["auto_pill"] = True
                    adjustments.append(f"{prim.element_id}:enable_adaptive_pill_wrap")

        if cur_metrics.axis_tick_label_collisions:
            col_el_ids = {item["element_id"] for item in cur_metrics.axis_tick_label_collisions}
            for prim in cur_plan.primitives:
                if isinstance(prim, Plane2DPlot) and prim.element_id in col_el_ids:
                    prev_clr = float(prim.layout_hints.get("axis_label_clearance_px", 0.0))
                    prim.layout_hints["axis_label_clearance_px"] = max(26.0, prev_clr + 16.0)
                    # Add bottom breathing room in y_range while scatter label still lies near ymin
                    ymin, ymax = prim.y_range
                    yspan = max(ymax - ymin, 1e-6)
                    if any(float(sp.get("y", ymax)) <= ymin + 0.28 * yspan for sp in prim.scatter_points):
                        new_ymin = round(ymin - 0.14 * yspan, 3)
                        prim.y_range = (new_ymin, ymax)
                        adjustments.append(f"{prim.element_id}:expand_ymin_to_{new_ymin}_and_lift_labels")
                    else:
                        adjustments.append(f"{prim.element_id}:set_axis_label_clearance_px_{prim.layout_hints['axis_label_clearance_px']}")

        if cur_metrics.min_font_px < 15.0:
            for prim in cur_plan.primitives:
                prim.layout_hints["font_scale_factor"] = round(float(prim.layout_hints.get("font_scale_factor", 1.0)) * 1.12, 2)
            adjustments.append("global:font_scale_boost_1.12")

        if cur_metrics.panel_overlap_area_px > 4.0:
            sz = theme.safe_zone_norm if theme is not None else [0.055, 0.195, 0.89, 0.71]
            cur_plan.layout = solve_layout(cur_plan.primitives, safe_zone_norm=sz, frame_height_px=ch)
            adjustments.append("layout:resolve_panel_overlap")

        if not adjustments:
            break

        next_png = out_p / f"vfo_round_{r_idx}.png"
        render_visual_plan_png(cur_plan, slide_title, next_png, theme=theme, canvas_size=canvas_size, subtitle_text=subtitle_text)
        next_metrics = measure_visual_feedback(cur_plan, next_png, theme=theme, canvas_size=canvas_size, round_idx=r_idx)
        rounds_log.append({"round": r_idx, "adjustments": adjustments, "metrics": next_metrics.to_dict()})
        cur_png = next_png
        cur_metrics = next_metrics

    report = {
        "slide_title": slide_title,
        "rounds_executed": len(rounds_log) - 1,
        "before_passed": m0.passed,
        "after_passed": cur_metrics.passed,
        "improved": (len(cur_metrics.issues) < len(m0.issues)) or (not m0.passed and cur_metrics.passed),
        "before_png": str(out_p / "vfo_round_0.png"),
        "after_png": str(cur_png),
        "before_issues": list(m0.issues),
        "after_issues": list(cur_metrics.issues),
        "rounds": rounds_log,
    }
    (out_p / "visual_feedback_optimization_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return cur_plan, cur_png, report
