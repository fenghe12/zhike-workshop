"""VCAF: Visual Continuity and Attention Fidelity across consecutive turns."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np

from smartcourse.eval.metrics.common import clamp01
from smartcourse.eval.protocol import TurnExecutionArtifact


def bbox_iou(box_a: Sequence[float], box_b: Sequence[float]) -> float:
    ax, ay, aw, ah = float(box_a[0]), float(box_a[1]), float(box_a[2]), float(box_a[3])
    bx, by, bw, bh = float(box_b[0]), float(box_b[1]), float(box_b[2]), float(box_b[3])
    if aw <= 0.0 or ah <= 0.0 or bw <= 0.0 or bh <= 0.0:
        return 0.0
    ix0 = max(ax, bx)
    iy0 = max(ay, by)
    ix1 = min(ax + aw, bx + bw)
    iy1 = min(ay + ah, by + bh)
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    union = aw * ah + bw * bh - inter
    return inter / union if union > 1e-12 else 0.0


def _bbox_center_dist(box_a: Sequence[float], box_b: Sequence[float]) -> float:
    cax = float(box_a[0]) + 0.5 * float(box_a[2])
    cay = float(box_a[1]) + 0.5 * float(box_a[3])
    cbx = float(box_b[0]) + 0.5 * float(box_b[2])
    cby = float(box_b[1]) + 0.5 * float(box_b[3])
    return math.hypot(cax - cbx, cay - cby)


def _pixel_change_inside_box(prev_img: np.ndarray, curr_img: np.ndarray, box: Sequence[float]) -> float:
    h, w = curr_img.shape[:2]
    x0 = int(max(0, min(w - 1, round(box[0] * w))))
    y0 = int(max(0, min(h - 1, round(box[1] * h))))
    x1 = int(max(x0 + 1, min(w, round((box[0] + box[2]) * w))))
    y1 = int(max(y0 + 1, min(h, round((box[1] + box[3]) * h))))
    diff = cv2.absdiff(curr_img[y0:y1, x0:x1], prev_img[y0:y1, x0:x1])
    return float(np.mean(diff) / 255.0)


def compute_vcaf(
    curr_artifact: TurnExecutionArtifact,
    prev_artifact: TurnExecutionArtifact | None = None,
    *,
    expected_changed_elements: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Compute Visual Continuity and Attention Fidelity across consecutive turns."""
    curr_boxes = curr_artifact.visual_bboxes

    if prev_artifact is None:
        mean_iou = 1.0
        mean_drift = 0.0
        max_drift = 0.0
        is_initial = True
        unchanged_checked = 0
    else:
        is_initial = False
        prev_boxes = prev_artifact.visual_bboxes
        ious: list[float] = []
        drifts: list[float] = []
        for elem in curr_artifact.unchanged_elements:
            if elem in prev_boxes and elem in curr_boxes:
                ious.append(bbox_iou(prev_boxes[elem], curr_boxes[elem]))
                drifts.append(_bbox_center_dist(prev_boxes[elem], curr_boxes[elem]))
        if not ious:
            shared = sorted(
                set(prev_boxes.keys()) & set(curr_boxes.keys()) - set(curr_artifact.highlighted_elements)
            )
            ious = [bbox_iou(prev_boxes[e], curr_boxes[e]) for e in shared]
            drifts = [_bbox_center_dist(prev_boxes[e], curr_boxes[e]) for e in shared]
        unchanged_checked = len(ious)
        if ious:
            mean_iou = float(sum(ious) / len(ious))
            mean_drift = float(sum(drifts) / len(drifts))
            max_drift = float(max(drifts))
        else:
            mean_iou = 1.0
            mean_drift = 0.0
            max_drift = 0.0

    hi_set = set(curr_artifact.highlighted_elements)
    exp_set = (
        set(expected_changed_elements)
        if expected_changed_elements is not None
        else (set(curr_artifact.delta_d_keys) | set(curr_artifact.delta_r_keys))
    )
    if exp_set:
        hits = len(hi_set & exp_set)
        recall = hits / len(exp_set)
        precision = hits / len(hi_set) if hi_set else 0.0
        f1 = (2.0 * recall * precision / (recall + precision)) if (recall + precision) > 1e-12 else 0.0
    else:
        recall = 1.0
        precision = 1.0 if not hi_set else 0.5
        f1 = 2.0 * recall * precision / (recall + precision)

    visual_diff_alignment: float | None = None
    if (
        prev_artifact is not None
        and prev_artifact.rendered_frame_paths
        and curr_artifact.rendered_frame_paths
        and Path(prev_artifact.rendered_frame_paths[-1]).is_file()
        and Path(curr_artifact.rendered_frame_paths[-1]).is_file()
    ):
        im0 = cv2.imread(prev_artifact.rendered_frame_paths[-1], cv2.IMREAD_COLOR)
        im1 = cv2.imread(curr_artifact.rendered_frame_paths[-1], cv2.IMREAD_COLOR)
        if im0 is not None and im1 is not None and im0.shape == im1.shape:
            hi_c = [_pixel_change_inside_box(im0, im1, curr_boxes[e]) for e in hi_set if e in curr_boxes]
            un_c = [
                _pixel_change_inside_box(im0, im1, curr_boxes[e])
                for e in curr_artifact.unchanged_elements
                if e in curr_boxes
            ]
            if hi_c and un_c:
                avg_hi = sum(hi_c) / len(hi_c)
                avg_un = sum(un_c) / len(un_c)
                visual_diff_alignment = round(clamp01(avg_hi / max(1e-5, avg_hi + avg_un)), 4)

    keys = sorted(curr_boxes.keys())
    overlap_count = sum(
        1
        for i in range(len(keys))
        for j in range(i + 1, len(keys))
        if bbox_iou(curr_boxes[keys[i]], curr_boxes[keys[j]]) > 0.02
    )
    oob_count = sum(
        1
        for b in curr_boxes.values()
        if b[0] < -1e-4 or b[1] < -1e-4 or b[0] + b[2] > 1.0001 or b[1] + b[3] > 1.0001 or b[2] <= 0 or b[3] <= 0
    )

    layout_clean = clamp01(1.0 - 0.25 * overlap_count - 0.25 * oob_count)
    drift_penalty = min(0.25, mean_drift * 1.2)
    overall = clamp01(0.40 * mean_iou + 0.35 * f1 + 0.25 * layout_clean - drift_penalty)

    return {
        "score": round(overall, 4),
        "is_initial_turn": is_initial,
        "unchanged_checked_count": unchanged_checked,
        "unchanged_mean_iou": round(mean_iou, 4),
        "unchanged_mean_drift": round(mean_drift, 4),
        "unchanged_max_drift": round(max_drift, 4),
        "highlight_recall": round(recall, 4),
        "highlight_precision": round(precision, 4),
        "highlight_f1": round(f1, 4),
        "visual_diff_alignment": visual_diff_alignment,
        "overlap_count": overlap_count,
        "oob_count": oob_count,
        "layout_clean_score": round(layout_clean, 4),
    }
