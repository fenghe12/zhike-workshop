"""VisualTalk: Studio digital human orientation alignment and motion liveness."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np

from smartcourse.eval.metrics.common import clamp01
from smartcourse.eval.protocol import TurnExecutionArtifact


def _load_video_frames(video_path: Path, max_samples: int = 16) -> tuple[list[np.ndarray], float]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return [], 0.0
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if total <= 0:
        cap.release()
        return [], fps
    step = max(1, total // max_samples)
    frames: list[np.ndarray] = []
    idx = 0
    while idx < total and len(frames) < max_samples:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
        idx += step
    cap.release()
    return frames, fps / step


def _infer_quadrant_from_keypoints(kp: dict[str, Sequence[float]]) -> tuple[str, str, str]:
    sl, sr = kp["shoulder_l"], kp["shoulder_r"]
    wl, wr = kp["wrist_l"], kp["wrist_r"]
    nose = kp["nose"]

    shoulder_mid_x = 0.5 * (sl[0] + sr[0])
    shoulder_mid_y = 0.5 * (sl[1] + sr[1])
    shoulder_w = max(0.05, abs(sl[0] - sr[0]))

    torso_dir = "left" if (shoulder_mid_x - nose[0]) / shoulder_w > 0.14 else "center_camera"
    active_w = wl if wl[0] <= wr[0] else wr
    if shoulder_mid_x - active_w[0] > 0.25 * shoulder_w:
        rel_y = (active_w[1] - shoulder_mid_y) / shoulder_w
        if rel_y < -0.15:
            hand_dir = "left_top"
        elif rel_y <= 0.65:
            hand_dir = "left_mid"
        else:
            hand_dir = "left_bottom"
    else:
        hand_dir = "center_camera"

    if "eye_l" in kp and "eye_r" in kp:
        eye_mid_x = 0.5 * (kp["eye_l"][0] + kp["eye_r"][0])
        gaze_dir = "left" if (eye_mid_x - nose[0]) / shoulder_w > 0.08 else "center_camera"
    else:
        gaze_dir = torso_dir
    return torso_dir, hand_dir, gaze_dir


def _infer_quadrant_from_silhouette(frame_bgr: np.ndarray) -> tuple[str, str, str]:
    h, w = frame_bgr.shape[:2]
    roi = frame_bgr[:, int(w * 0.52) :]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    bg_val = float(np.median(gray[:, -max(4, gray.shape[1] // 15) :]))
    fg_mask = (np.abs(gray.astype(np.float32) - bg_val) > 22.0).astype(np.uint8)
    ys, xs = np.where(fg_mask > 0)
    if xs.size < 50:
        return "center_camera", "center_camera", "center_camera"

    left_q = np.percentile(xs, 3.0)
    center_x = np.median(xs)
    roi_w = max(1.0, float(roi.shape[1]))
    extension = (center_x - left_q) / roi_w
    left_band_ys = ys[xs <= left_q + 0.08 * roi_w]
    if extension > 0.16 and left_band_ys.size > 15:
        norm_y = float(np.median(left_band_ys)) / max(1.0, float(h))
        if norm_y < 0.42:
            hand_dir = "left_top"
        elif norm_y < 0.66:
            hand_dir = "left_mid"
        else:
            hand_dir = "left_bottom"
        return "left", hand_dir, "left"
    return "center_camera", "center_camera", "center_camera"


def _normalize_focus_cell(cell: str) -> str:
    """Map grid coordinates like A1/B3/C5 onto canonical quadrant labels if needed."""
    c = str(cell or "").strip()
    if c in ("left_top", "left_mid", "left_bottom", "center_camera"):
        return c
    if len(c) >= 2 and c[0].upper() in ("A", "B", "C", "D", "E", "F") and c[1:].isdigit():
        row = int(c[1:])
        if row <= 2:
            return "left_top"
        if row <= 5:
            return "left_mid"
        return "left_bottom"
    return "center_camera"


def compute_visualtalk(
    artifact: TurnExecutionArtifact,
    *,
    avatar_frame_paths: Sequence[str | Path] | None = None,
    pose_keypoints_seq: Sequence[dict[str, Sequence[float]]] | None = None,
    sample_fps: float = 2.0,
    max_static_threshold_s: float = 3.5,
) -> dict[str, Any]:
    """Compute VisualTalk quadrant alignment, gesture grammar compliance, and motion liveness."""
    target_cell = _normalize_focus_cell(artifact.focus_cell)
    expected_side = "left" if target_cell.startswith("left_") else "center_camera"

    clips = artifact.gesture_clips
    adj_repeats = 0
    static_violations = 0
    clip_quad_hits = 0
    max_clip_dur = 0.0
    prev_id: str | None = None
    for clip in clips:
        cid = str(clip.get("action_id", clip.get("gesture_id", "")))
        dur = float(clip.get("duration_s", 0.0))
        qcell = _normalize_focus_cell(str(clip.get("focus_cell", target_cell)))
        max_clip_dur = max(max_clip_dur, dur)
        if prev_id is not None and cid == prev_id and cid != "":
            adj_repeats += 1
        if dur > max_static_threshold_s + 1e-6:
            static_violations += 1
        if qcell == target_cell:
            clip_quad_hits += 1
        prev_id = cid

    clip_quad_rate = (clip_quad_hits / len(clips)) if clips else 0.0
    grammar_score = clamp01(1.0 - 0.25 * adj_repeats - 0.25 * static_violations - (0.30 if not clips else 0.0))

    frames: list[np.ndarray] = []
    eff_fps = sample_fps
    if avatar_frame_paths:
        for p in avatar_frame_paths:
            if Path(p).is_file():
                im = cv2.imread(str(p), cv2.IMREAD_COLOR)
                if im is not None:
                    frames.append(im)
    elif artifact.rendered_video_path and Path(artifact.rendered_video_path).is_file():
        frames, loaded_fps = _load_video_frames(Path(artifact.rendered_video_path))
        if loaded_fps > 0:
            eff_fps = loaded_fps

    torso_hits = hand_hits = gaze_hits = 0
    if pose_keypoints_seq:
        pose_backend = "keypoints"
        n_obs = len(pose_keypoints_seq)
        for kp in pose_keypoints_seq:
            td, hd, gd = _infer_quadrant_from_keypoints(kp)
            torso_hits += int(td == expected_side)
            hand_hits += int(hd == target_cell)
            gaze_hits += int(gd == expected_side)
        torso_rate, hand_rate, gaze_rate = torso_hits / n_obs, hand_hits / n_obs, gaze_hits / n_obs
    elif frames:
        pose_backend = "silhouette_heuristic"
        n_obs = len(frames)
        for frm in frames:
            td, hd, gd = _infer_quadrant_from_silhouette(frm)
            torso_hits += int(td == expected_side)
            hand_hits += int(hd == target_cell)
            gaze_hits += int(gd == expected_side)
        torso_rate, hand_rate, gaze_rate = torso_hits / n_obs, hand_hits / n_obs, gaze_hits / n_obs
    else:
        pose_backend = "clips_only_no_frames"
        torso_rate = hand_rate = gaze_rate = clip_quad_rate

    quadrant_match = (torso_rate + hand_rate + gaze_rate) / 3.0

    frozen_segments = 0
    max_static_s = max_clip_dur
    if len(frames) >= 2:
        diffs: list[float] = []
        static_run = 0
        dt = 1.0 / max(0.1, eff_fps)
        for i in range(1, len(frames)):
            w = frames[i].shape[1]
            d = float(np.mean(cv2.absdiff(frames[i - 1][:, int(w * 0.52) :], frames[i][:, int(w * 0.52) :]))) / 255.0
            diffs.append(d)
            if d < 0.004:
                static_run += 1
                max_static_s = max(max_static_s, static_run * dt)
            else:
                if static_run * dt > max_static_threshold_s:
                    frozen_segments += 1
                static_run = 0
        if static_run * dt > max_static_threshold_s:
            frozen_segments += 1
        motion_liveness = clamp01((sum(diffs) / len(diffs)) / 0.03)
        if frozen_segments > 0:
            motion_liveness = clamp01(motion_liveness * (0.6 ** frozen_segments))
    else:
        motion_liveness = 1.0 if (clips and static_violations == 0) else 0.5

    overall = clamp01(0.45 * quadrant_match + 0.30 * motion_liveness + 0.25 * grammar_score)
    return {
        "score": round(overall, 4),
        "target_focus_cell": target_cell,
        "pose_backend": pose_backend,
        "quadrant_match_rate": round(quadrant_match, 4),
        "torso_match_rate": round(torso_rate, 4),
        "hand_match_rate": round(hand_rate, 4),
        "gaze_match_rate": round(gaze_rate, 4),
        "clip_quadrant_rate": round(clip_quad_rate, 4),
        "motion_liveness": round(motion_liveness, 4),
        "frozen_segment_count": frozen_segments,
        "max_static_duration_s": round(max_static_s, 2),
        "gesture_repetition_violations": adj_repeats,
        "static_clip_violations": static_violations,
        "grammar_score": round(grammar_score, 4),
    }
