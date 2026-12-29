"""Two-level constrained layout engine with cross-turn stability and 8-dir label collision avoidance."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

from smartcourse.contracts.primitives import (
    MIN_BODY_PX_720P,
    MIN_TICK_PX_720P,
    PrimitiveBase,
)

DEFAULT_SAFE_ZONE = [0.055, 0.22, 0.89, 0.67]  # [x, y, w, h] normalized


@dataclass
class LayoutSolution:
    safe_zone_norm: list[float]
    boxes_norm: dict[str, list[float]]  # element_id -> [x, y, w, h]
    overlap_pairs: list[tuple[str, str, float]] = field(default_factory=list)
    out_of_bounds: list[str] = field(default_factory=list)
    stability_penalty: float = 0.0
    font_floors_ok: bool = True
    font_sizes_px: dict[str, dict[str, float]] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return (len(self.overlap_pairs) == 0) and (len(self.out_of_bounds) == 0) and self.font_floors_ok

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["passed"] = self.passed
        return d


@dataclass
class PlacedLabel:
    text: str
    anchor_px: tuple[float, float]
    bbox_px: tuple[float, float, float, float]  # (x0, y0, x1, y1)
    direction: str


def _iou_area(a: list[float], b: list[float]) -> float:
    ax0, ay0, ax1, ay1 = a[0], a[1], a[0] + a[2], a[1] + a[3]
    bx0, by0, bx1, by1 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    ix = max(0.0, min(ax1, bx1) - max(ax0, bx0))
    iy = max(0.0, min(ay1, by1) - max(ay0, by0))
    return ix * iy


def _box_center_dist2(a: list[float], b: list[float]) -> float:
    acx, acy = a[0] + a[2] / 2.0, a[1] + a[3] / 2.0
    bcx, bcy = b[0] + b[2] / 2.0, b[1] + b[3] / 2.0
    return (acx - bcx) ** 2 + (acy - bcy) ** 2


def _clamp_box(box: list[float], safe: list[float]) -> list[float]:
    sx, sy, sw, sh = safe
    x, y, w, h = box
    w = min(max(w, 0.05), sw)
    h = min(max(h, 0.05), sh)
    x = min(max(x, sx), sx + sw - w)
    y = min(max(y, sy), sy + sh - h)
    return [round(x, 4), round(y, 4), round(w, 4), round(h, 4)]


def _allocate_default_slots(
    primitives: list[PrimitiveBase],
    safe: list[float],
    gap: float = 0.018,
) -> dict[str, list[float]]:
    sx, sy, sw, sh = safe
    n = len(primitives)
    if n == 0:
        return {}
    if n == 1:
        return {primitives[0].element_id: [round(sx, 4), round(sy, 4), round(sw, 4), round(sh, 4)]}

    # Separate wide header/footer panels (preferred_aspect >= 2.5) from middle visual panels
    wide = [p for p in primitives if p.preferred_aspect >= 2.5]
    body = [p for p in primitives if p.preferred_aspect < 2.5]

    out: dict[str, list[float]] = {}
    cur_y = sy
    avail_h = sh

    # Reserve top slot if >= 1 wide panel; put extra wide panels at bottom
    top_wide = wide[:1] if wide else []
    bot_wide = wide[1:] if len(wide) > 1 else []
    top_h = min(0.115, avail_h * 0.19) if top_wide else 0.0
    bot_h = min(0.165, avail_h * 0.25) if bot_wide else 0.0
    if not body:
        # Stack all evenly vertically
        eh = (avail_h - gap * (n - 1)) / float(n)
        for i, p in enumerate(primitives):
            out[p.element_id] = [round(sx, 4), round(sy + i * (eh + gap), 4), round(sw, 4), round(eh, 4)]
        return out

    if top_wide:
        out[top_wide[0].element_id] = [round(sx, 4), round(cur_y, 4), round(sw, 4), round(top_h, 4)]
        cur_y += top_h + gap
        avail_h -= top_h + gap

    if bot_wide:
        avail_h -= bot_h + gap
        b_y = cur_y + avail_h + gap
        each_w = (sw - gap * (len(bot_wide) - 1)) / float(len(bot_wide))
        for i, p in enumerate(bot_wide):
            out[p.element_id] = [round(sx + i * (each_w + gap), 4), round(b_y, 4), round(each_w, 4), round(bot_h, 4)]

    # Place body panels in horizontal row (<= 3) or 2-row grid
    m = len(body)
    if m <= 3:
        ew = (sw - gap * (m - 1)) / float(m)
        for i, p in enumerate(body):
            out[p.element_id] = [round(sx + i * (ew + gap), 4), round(cur_y, 4), round(ew, 4), round(avail_h, 4)]
    else:
        cols = math.ceil(m / 2.0)
        rows = 2
        ew = (sw - gap * (cols - 1)) / float(cols)
        eh = (avail_h - gap * (rows - 1)) / float(rows)
        for idx, p in enumerate(body):
            r = idx // cols
            c = idx % cols
            out[p.element_id] = [
                round(sx + c * (ew + gap), 4),
                round(cur_y + r * (eh + gap), 4),
                round(ew, 4),
                round(eh, 4),
            ]
    return out


def solve_layout(
    primitives: list[PrimitiveBase],
    safe_zone_norm: list[float] | None = None,
    prev_boxes_norm: dict[str, list[float]] | None = None,
    unchanged_ids: set[str] | None = None,
    frame_height_px: int = 720,
    gap: float = 0.018,
) -> LayoutSolution:
    """Solve macroscopic non-overlapping boxes with cross-turn position stability penalty."""
    safe = list(safe_zone_norm or DEFAULT_SAFE_ZONE)
    prev = prev_boxes_norm or {}
    unchanged = unchanged_ids or set()
    active_ids = [p.element_id for p in primitives]
    boxes: dict[str, list[float]] = {}

    # Level 1a: Lock unchanged elements to previous exact coordinates if still inside safe zone
    locked: set[str] = set()
    if prev:
        for p in primitives:
            if p.element_id in prev and (p.element_id in unchanged or set(active_ids) == set(prev.keys())):
                candidate = _clamp_box(prev[p.element_id], safe)
                # Keep previous coordinate only if it does not collide with already locked boxes
                if all(_iou_area(candidate, boxes[lk]) < 1e-4 for lk in locked):
                    boxes[p.element_id] = candidate
                    locked.add(p.element_id)

    # Level 1b: Place remaining elements (reuse slot template for clean geometry)
    remaining = [p for p in primitives if p.element_id not in locked]
    if remaining:
        default_all = _allocate_default_slots(primitives, safe, gap=gap)
        for p in remaining:
            if p.element_id in prev and all(_iou_area(_clamp_box(prev[p.element_id], safe), boxes[k]) < 1e-4 for k in boxes):
                boxes[p.element_id] = _clamp_box(prev[p.element_id], safe)
            else:
                boxes[p.element_id] = _clamp_box(default_all[p.element_id], safe)

    # Level 1c: Iterative pairwise overlap resolution (moving unlocked elements only)
    for _ in range(16):
        moved = False
        for i, pa in enumerate(primitives):
            for pb in primitives[i + 1 :]:
                a_id, b_id = pa.element_id, pb.element_id
                ba, bb = boxes[a_id], boxes[b_id]
                if _iou_area(ba, bb) <= 1e-4:
                    continue
                target_id = b_id if b_id not in locked else (a_id if a_id not in locked else b_id)
                other = ba if target_id == b_id else bb
                tgt = boxes[target_id]
                # Try vertical nudge below/above or horizontal nudge right/left
                cands = [
                    [tgt[0], other[1] + other[3] + gap, tgt[2], tgt[3]],
                    [tgt[0], other[1] - tgt[3] - gap, tgt[2], tgt[3]],
                    [other[0] + other[2] + gap, tgt[1], tgt[2], tgt[3]],
                    [other[0] - tgt[2] - gap, tgt[1], tgt[2], tgt[3]],
                ]
                best = tgt
                best_score = math.inf
                for c in cands:
                    cc = _clamp_box(c, safe)
                    ov = sum(_iou_area(cc, boxes[k]) for k in boxes if k != target_id)
                    stab = _box_center_dist2(cc, prev[target_id]) if target_id in prev else 0.0
                    score = ov * 100.0 + stab
                    if score < best_score:
                        best_score = score
                        best = cc
                boxes[target_id] = best
                moved = True
        if not moved:
            break

    # Final fallback: if any overlap survived, re-run clean slot allocation preserving font floors
    overlaps: list[tuple[str, str, float]] = []
    for i, pa in enumerate(primitives):
        for pb in primitives[i + 1 :]:
            ov = _iou_area(boxes[pa.element_id], boxes[pb.element_id])
            if ov > 1e-4:
                overlaps.append((pa.element_id, pb.element_id, round(ov, 6)))
    if overlaps:
        boxes = _allocate_default_slots(primitives, safe, gap=gap)
        overlaps = []
        for i, pa in enumerate(primitives):
            for pb in primitives[i + 1 :]:
                ov = _iou_area(boxes[pa.element_id], boxes[pb.element_id])
                if ov > 1e-4:
                    overlaps.append((pa.element_id, pb.element_id, round(ov, 6)))

    # Validate out-of-bounds and compute cross-turn stability penalty on unchanged elements
    sx, sy, sw, sh = safe
    oob: list[str] = []
    for eid, b in boxes.items():
        if b[0] < sx - 1e-3 or b[1] < sy - 1e-3 or b[0] + b[2] > sx + sw + 1e-3 or b[1] + b[3] > sy + sh + 1e-3:
            oob.append(eid)

    stab_pen = 0.0
    for eid in unchanged:
        if eid in prev and eid in boxes:
            stab_pen += _box_center_dist2(boxes[eid], prev[eid])

    # Level 2: Verify microscopic font-size lower bounds (never uniformly scaled below floor)
    min_body = MIN_BODY_PX_720P * (frame_height_px / 720.0)
    min_tick = MIN_TICK_PX_720P * (frame_height_px / 720.0)
    font_sizes: dict[str, dict[str, float]] = {}
    font_ok = True
    for p in primitives:
        fm = p.font_metrics(frame_height_px)
        font_sizes[p.element_id] = fm
        if fm["body_px"] < min_body - 1e-3 or fm["tick_px"] < min_tick - 1e-3:
            font_ok = False

    return LayoutSolution(
        safe_zone_norm=safe,
        boxes_norm=boxes,
        overlap_pairs=overlaps,
        out_of_bounds=oob,
        stability_penalty=round(stab_pen, 6),
        font_floors_ok=font_ok,
        font_sizes_px=font_sizes,
    )


def place_labels_8dir(
    points: list[dict[str, Any]],
    plot_bounds_px: tuple[float, float, float, float],
    vertical_obstacles_x: list[float] | None = None,
    pad: float = 8.0,
) -> list[PlacedLabel]:
    """Place scatter labels around anchor points using 8 directions to prevent overlap."""
    px0, py0, px1, py1 = plot_bounds_px
    v_obs = vertical_obstacles_x or []
    directions = [
        ("NE", 1.0, -1.0),
        ("NW", -1.0, -1.0),
        ("SE", 1.0, 1.0),
        ("SW", -1.0, 1.0),
        ("E", 1.25, 0.0),
        ("W", -1.25, 0.0),
        ("N", 0.0, -1.3),
        ("S", 0.0, 1.3),
    ]
    placed: list[PlacedLabel] = []
    occupied: list[tuple[float, float, float, float]] = []

    def rect_ov(r1: tuple[float, float, float, float], r2: tuple[float, float, float, float]) -> float:
        ix = max(0.0, min(r1[2], r2[2]) - max(r1[0], r2[0]))
        iy = max(0.0, min(r1[3], r2[3]) - max(r1[1], r2[1]))
        return ix * iy

    for pt in points:
        ax = float(pt["x_px"])
        ay = float(pt["y_px"])
        text = str(pt["label"])
        tw = float(pt.get("label_w", max(36.0, len(text) * 8.5)))
        th = float(pt.get("label_h", 18.0))

        best_label: PlacedLabel | None = None
        best_cost = math.inf
        for dname, dx, dy in directions:
            if dx > 0:
                x0 = ax + pad * dx
            elif dx < 0:
                x0 = ax - tw + pad * dx
            else:
                x0 = ax - tw / 2.0

            if dy > 0:
                y0 = ay + pad * dy
            elif dy < 0:
                y0 = ay - th + pad * dy
            else:
                y0 = ay - th / 2.0

            rect = (x0, y0, x0 + tw, y0 + th)
            # Bounds penalty
            oob_pen = (
                max(0.0, px0 - rect[0])
                + max(0.0, rect[2] - px1)
                + max(0.0, py0 - rect[1])
                + max(0.0, rect[3] - py1)
            ) * 20.0
            # Label-label overlap penalty
            ov_pen = sum(rect_ov(rect, occ) for occ in occupied) * 50.0
            # Point-marker overlap penalty (avoid covering other anchors)
            pt_pen = 0.0
            for opt in points:
                ox, oy = float(opt["x_px"]), float(opt["y_px"])
                if rect[0] - 4 <= ox <= rect[2] + 4 and rect[1] - 4 <= oy <= rect[3] + 4:
                    pt_pen += 500.0
            # Vertical threshold line crossing penalty
            line_pen = sum(350.0 for vx in v_obs if rect[0] - 3 <= vx <= rect[2] + 3)
            cost = oob_pen + ov_pen + pt_pen + line_pen + directions.index((dname, dx, dy)) * 0.1
            if cost < best_cost:
                best_cost = cost
                best_label = PlacedLabel(text=text, anchor_px=(ax, ay), bbox_px=rect, direction=dname)

        assert best_label is not None
        placed.append(best_label)
        occupied.append(best_label.bbox_px)

    return placed


def build_ghost_delta(
    prev_values: dict[str, Any],
    curr_values: dict[str, Any],
    delta_keys: list[str],
) -> dict[str, Any]:
    """Extract previous values for changed keys so renderers draw light-gray residual state."""
    return {k: prev_values[k] for k in delta_keys if k in prev_values and prev_values[k] != curr_values.get(k)}
