"""Zero-shared-state anti-cheat multimodal validator and visual proof dashboard.

Reads ONLY final decoded .mp4 video frames, decoded audio samples, and .srt subtitles.
Never reads generator telemetry, choreography plans, or animation IR files.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np


POSE_CONNECTIONS = [
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
    (11, 23), (12, 24), (23, 24), (23, 25), (25, 27), (24, 26), (26, 28),
]

DEBUG_TOKENS = ("STAGE SPLIT", "STAGE_SPLIT", "PREVIS", "CPU 站位", "DEBUG", "30 FPS", "1920×1080", "1920X1080")


def _ffmpeg_bin() -> str:
    for p in (
        os.environ.get("SMARTCOURSE_FFMPEG"),
        "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2",
        "/root/fh2/smartcourse/envs/manim/bin/ffmpeg",
    ):
        if p and os.path.isfile(p):
            return p
    return "ffmpeg"


def _median_smooth_1d(arr: np.ndarray, k: int = 5) -> np.ndarray:
    if len(arr) == 0:
        return arr
    pad = k // 2
    padded = np.pad(arr, (pad, pad), mode="edge")
    out = np.empty_like(arr, dtype=np.float64)
    for i in range(len(arr)):
        out[i] = float(np.median(padded[i : i + k]))
    return out


def _median_smooth_2d(arr: np.ndarray, k: int = 5) -> np.ndarray:
    if len(arr) == 0:
        return arr
    return np.stack([_median_smooth_1d(arr[:, 0], k), _median_smooth_1d(arr[:, 1], k)], axis=1)


def _decode_audio_envelope(video_path: Path, work_dir: Path, rate: int = 16000) -> Tuple[np.ndarray, int]:
    work_dir.mkdir(parents=True, exist_ok=True)
    wav_path = work_dir / "validator_decoded_16k.wav"
    cmd = [_ffmpeg_bin(), "-nostdin", "-y", "-v", "error", "-i", str(video_path), "-vn", "-ac", "1", "-ar", str(rate), "-f", "wav", str(wav_path)]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0 or not wav_path.is_file():
        return np.zeros(rate, dtype=np.float32), rate
    import wave
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm, rate


def _mouth_mar_from_face_mesh(crop_bgr: np.ndarray, face_mesh: Any) -> Optional[float]:
    res = face_mesh.process(cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB))
    if not res.multi_face_landmarks:
        return None
    lm = res.multi_face_landmarks[0].landmark
    # Inner lip vertical (13, 14) vs mouth corners (78, 308)
    h, w = crop_bgr.shape[:2]
    p13 = np.array([lm[13].x * w, lm[13].y * h])
    p14 = np.array([lm[14].x * w, lm[14].y * h])
    p78 = np.array([lm[78].x * w, lm[78].y * h])
    p308 = np.array([lm[308].x * w, lm[308].y * h])
    denom = max(float(np.linalg.norm(p308 - p78)), 1.0)
    return float(np.linalg.norm(p14 - p13) / denom)


def _detect_split_box_and_chalkboard(frames_bgr: Sequence[np.ndarray]) -> Dict[str, Any]:
    if not frames_bgr:
        return {"hasSplitBox": False, "hasBlankChalkboard": False, "chalkboardRatio": 0.0, "verticalSeamStrength": 0.0}
    sample = frames_bgr[len(frames_bgr) // 2]
    H, W = sample.shape[:2]
    # 1. Vertical split-box gutter/border between x in [0.58W, 0.75W]
    x_lo, x_hi = int(W * 0.58), int(W * 0.75)
    gray = cv2.cvtColor(sample[int(H * 0.08) : int(H * 0.88), x_lo:x_hi], cv2.COLOR_BGR2GRAY)
    gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    col_persistence = (gx > 28.0).mean(axis=0)
    seam_strength = float(col_persistence.max()) if len(col_persistence) else 0.0
    # Check if there is a uniform light-beige outer gutter strip around top/bottom & middle divider
    top_strip_std = float(sample[4:28, int(W * 0.1) : int(W * 0.6)].std())
    has_split_box = bool(seam_strength > 0.72 and top_strip_std < 12.0)

    # 2. Blank dark-green chalkboard in upper-right behind lecturer
    rx0, ry0, rx1, ry1 = int(W * 0.65), int(H * 0.04), int(W * 0.98), int(H * 0.45)
    upper_right = sample[ry0:ry1, rx0:rx1]
    hsv = cv2.cvtColor(upper_right, cv2.COLOR_BGR2HSV)
    green_slate = (
        (hsv[:, :, 0] >= 58) & (hsv[:, :, 0] <= 108)
        & (hsv[:, :, 1] >= 22) & (hsv[:, :, 1] <= 155)
        & (hsv[:, :, 2] >= 35) & (hsv[:, :, 2] <= 155)
    )
    chalk_ratio = float(green_slate.mean())
    has_blank_chalk = bool(chalk_ratio > 0.16)
    return {
        "hasSplitBox": has_split_box,
        "hasBlankChalkboard": has_blank_chalk,
        "chalkboardRatio": round(chalk_ratio, 4),
        "verticalSeamStrength": round(seam_strength, 4),
    }


def validate_whiteboard_lecture_video(
    video_path: Path | str,
    work_dir: Path | str,
    *,
    person_roi: Optional[Sequence[int]] = None,
    whiteboard_roi: Optional[Sequence[int]] = None,
    expected_reveals: Optional[Sequence[Dict[str, Any]]] = None,
    expected_deictics: Optional[Sequence[Dict[str, Any]]] = None,
    expected_identity_image: Optional[Path | str] = None,
    previous_identity_image: Optional[Path | str] = None,
    identity_span_sec: Optional[Tuple[float, float]] = None,
    pre_edit_video: Optional[Path | str] = None,
    lip_edit_span_sec: Optional[Tuple[float, float]] = None,
    require_full_stage_fusion: bool = True,
    sample_fps: float = 10.0,
    dashboard_path: Optional[Path | str] = None,
) -> Dict[str, Any]:
    import mediapipe as mp
    from rapidocr_onnxruntime import RapidOCR

    video_path = Path(video_path)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {video_path}")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    duration_sec = total_frames / fps
    stride = max(1, round(fps / sample_fps))

    if person_roi is None:
        # Auto-focus right half on 16:9 composite videos so slide diagrams don't confuse pose; full frame on single-person clips
        p_roi = [int(W * 0.42), 0, W - int(W * 0.42), H] if (W >= 1600 and H <= 1200 and require_full_stage_fusion) else [0, 0, W, H]
    else:
        p_roi = list(map(int, person_roi))

    if whiteboard_roi is None:
        wb_roi = [0, 0, int(W * 0.74), int(H * 0.84)]
    else:
        wb_roi = list(map(int, whiteboard_roi))

    pose = mp.solutions.pose.Pose(static_image_mode=False, model_complexity=1, enable_segmentation=True, min_detection_confidence=0.45, min_tracking_confidence=0.45)
    face_mesh = mp.solutions.face_mesh.FaceMesh(static_image_mode=False, max_num_faces=1, refine_landmarks=True, min_detection_confidence=0.45)
    ocr_engine = RapidOCR()

    times: List[float] = []
    hip_canvas_x: List[float] = []
    sh_canvas_x: List[float] = []
    lw_rel_list: List[List[float]] = []
    rw_rel_list: List[List[float]] = []
    leg_sep_list: List[float] = []
    yaw_left_list: List[float] = []
    mar_list: List[float] = []
    point_rays: List[Dict[str, Any]] = []

    dashboard_indices = set(np.linspace(0, max(0, total_frames - 1), 16, dtype=int).tolist())
    dashboard_frames: Dict[int, Dict[str, Any]] = {}
    ocr_timeline: List[Dict[str, Any]] = []
    ocr_stride = max(1, round(fps / 2.0))  # 2 Hz full-frame RapidOCR
    green_tint_ratios: List[Tuple[float, float]] = []
    occlusion_hits: List[Dict[str, Any]] = []

    px, py, pw, ph = p_roi
    wx, wy, ww, wh = wb_roi

    f_idx = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            t_sec = f_idx / fps
            need_pose = (f_idx % stride == 0) or (f_idx in dashboard_indices)
            need_ocr = ((require_full_stage_fusion or bool(expected_reveals)) and (f_idx % ocr_stride == 0)) or (f_idx in dashboard_indices)

            pose_lm_canvas = None
            seg_mask_canvas = None
            cur_yaw = 0.0
            cur_ray = None

            if need_pose:
                crop = frame[py : py + ph, px : px + pw]
                rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
                pres = pose.process(rgb)
                mar_val = _mouth_mar_from_face_mesh(crop, face_mesh)
                if pres.pose_landmarks:
                    lm = np.array([[p.x * pw + px, p.y * ph + py, p.z * pw, p.visibility] for p in pres.pose_landmarks.landmark], dtype=np.float64)
                    pose_lm_canvas = lm
                    if pres.segmentation_mask is not None:
                        seg_mask_canvas = np.zeros((H, W), dtype=np.uint8)
                        seg_mask_canvas[py : py + ph, px : px + pw] = (pres.segmentation_mask > 0.55).astype(np.uint8)

                    hip = 0.5 * (lm[23, :2] + lm[24, :2])
                    sh = 0.5 * (lm[11, :2] + lm[12, :2])
                    th = max(float(np.linalg.norm(sh - hip)), 40.0)
                    ear_mid_x = 0.5 * (lm[7, 0] + lm[8, 0])
                    ear_span = max(abs(float(lm[7, 0] - lm[8, 0])), 12.0)
                    cur_yaw = float((ear_mid_x - lm[0, 0]) / ear_span)  # >0 means nose shifted screen-left relative to ears

                    # Choose more active/left-reaching arm for pointing ray
                    # Person's right arm is landmarks 12 (shoulder) -> 14 (elbow) -> 16 (wrist) -> 20 (index)
                    # Person's left arm is landmarks 11 -> 13 -> 15 -> 19
                    r_tip = 0.5 * (lm[16, :2] + lm[20, :2])
                    l_tip = 0.5 * (lm[15, :2] + lm[19, :2])
                    if r_tip[0] <= l_tip[0]:
                        origin, tip = lm[14, :2], r_tip
                    else:
                        origin, tip = lm[13, :2], l_tip
                    vec = tip - origin
                    norm = float(np.linalg.norm(vec))
                    cur_ray = {
                        "origin": origin.tolist(),
                        "tip": tip.tolist(),
                        "dir": (vec / max(norm, 1e-5)).tolist(),
                        "wristLeftwardFromHip": float((hip[0] - min(lm[15, 0], lm[16, 0])) / th),
                    }

                    if f_idx % stride == 0:
                        times.append(t_sec)
                        hip_canvas_x.append(float(hip[0] / W))
                        sh_canvas_x.append(float(sh[0] / W))
                        lw_rel_list.append(((lm[15, :2] - hip) / th).tolist())
                        rw_rel_list.append(((lm[16, :2] - hip) / th).tolist())
                        leg_sep_list.append(float((lm[25, 0] - lm[26, 0]) / th))
                        yaw_left_list.append(cur_yaw)
                        mar_list.append(float(mar_val) if mar_val is not None else 0.0)
                        point_rays.append({"t": t_sec, **cur_ray, "hip": hip.tolist(), "torsoPx": th})

            cur_ocr_boxes = []
            if need_ocr:
                ocr_res, _ = ocr_engine(frame)
                if ocr_res:
                    for box, txt, score in ocr_res:
                        pts = np.array(box, dtype=np.float32)
                        x0, y0 = float(pts[:, 0].min()), float(pts[:, 1].min())
                        x1, y1 = float(pts[:, 0].max()), float(pts[:, 1].max())
                        cur_ocr_boxes.append({"text": str(txt), "score": float(score), "bbox": [x0, y0, x1, y1]})
                ocr_timeline.append({"t": t_sec, "frame": f_idx, "items": cur_ocr_boxes})

                # Check green debug tint overlay inside whiteboard ROI
                wb_crop = frame[wy : wy + wh, wx : wx + ww]
                if wb_crop.size > 0:
                    b_ch, g_ch, r_ch = wb_crop[:, :, 0].astype(np.int16), wb_crop[:, :, 1].astype(np.int16), wb_crop[:, :, 2].astype(np.int16)
                    green_tint = float(((g_ch - r_ch > 10) & (g_ch > 180) & (r_ch > 150)).mean())
                    green_tint_ratios.append((t_sec, green_tint))

                # Check person opaque mask overlapping dilated whiteboard OCR text boxes OR intruding into core whiteboard teaching interior
                if require_full_stage_fusion and seg_mask_canvas is not None:
                    for item in cur_ocr_boxes:
                        bx0, by0, bx1, by1 = map(int, item["bbox"])
                        if bx0 <= int(W * 0.76) and by1 <= int(H * 0.84) and len(item["text"].strip()) >= 1:
                            sub = seg_mask_canvas[max(0, by0 - 10) : min(H, by1 + 10), max(0, bx0 - 10) : min(W, bx1 + 10)]
                            ov_px = int(sub.sum())
                            if ov_px > 25:
                                occlusion_hits.append({"t": round(t_sec, 3), "text": item["text"], "overlapPx": ov_px})
                    core_x0, core_x1 = wx + int(ww * 0.04), wx + int(ww * 0.76)
                    core_y0, core_y1 = wy + int(wh * 0.06), wy + int(wh * 0.92)
                    core_area = max(1, (core_x1 - core_x0) * (core_y1 - core_y0))
                    core_cov = float(seg_mask_canvas[max(0, core_y0):min(H, core_y1), max(0, core_x0):min(W, core_x1)].sum()) / core_area
                    if core_cov > 0.035:
                        occlusion_hits.append({"t": round(t_sec, 3), "text": "<core_whiteboard_interior_blocked>", "coreCoverage": round(core_cov, 4)})

            if f_idx in dashboard_indices:
                dashboard_frames[f_idx] = {
                    "t": t_sec,
                    "bgr": frame.copy(),
                    "pose": pose_lm_canvas,
                    "yaw": cur_yaw,
                    "ray": cur_ray,
                    "ocr": cur_ocr_boxes,
                }
            f_idx += 1
    finally:
        cap.release()
        pose.close()
        face_mesh.close()

    failures: List[Dict[str, Any]] = []
    t_arr = np.array(times, dtype=np.float64)
    hx = np.array(hip_canvas_x, dtype=np.float64)
    sx = np.array(sh_canvas_x, dtype=np.float64)
    lw = _median_smooth_2d(np.array(lw_rel_list, dtype=np.float64), k=5) if lw_rel_list else np.zeros((0, 2))
    rw = _median_smooth_2d(np.array(rw_rel_list, dtype=np.float64), k=5) if rw_rel_list else np.zeros((0, 2))
    yaw_arr = _median_smooth_1d(np.array(yaw_left_list, dtype=np.float64), k=3) if yaw_left_list else np.zeros(0)
    mar_arr = np.array(mar_list, dtype=np.float64)

    if len(t_arr) < 8:
        failures.append({"code": "pose_unmeasurable", "detail": f"Only {len(t_arr)} pose samples detected"})
    else:
        dt = float(np.median(np.diff(t_arr))) if len(t_arr) > 1 else 0.1
        # 1. Anti-cheat: rigid cutout sliding detection
        hip_span = float(hx.max() - hx.min())
        dh, ds = np.diff(hx), np.diff(sx)
        step_corr = float(np.corrcoef(dh, ds)[0, 1]) if (len(dh) > 5 and np.std(dh) > 1e-5 and np.std(ds) > 1e-5) else 0.0
        wrist_std = max(float(np.linalg.norm(lw.std(axis=0))), float(np.linalg.norm(rw.std(axis=0))))
        mar_std = float(mar_arr.std())
        if hip_span >= 0.035 and ((step_corr > 0.86 and wrist_std < 0.035) or mar_std < 0.008):
            failures.append({
                "code": "rigid_cutout_sliding_cheat",
                "detail": f"Rigid translation without real gait/articulation (hipSpan={hip_span:.3f}, hipShCorr={step_corr:.3f}, wristStd={wrist_std:.3f}, marStd={mar_std:.4f})",
            })

        # 2. Wooden mannequin wrist stagnation & gesture cycles
        win_n = max(4, int(round(8.0 / max(dt, 0.02))))
        stagnant_spans: List[Tuple[float, float]] = []
        if len(t_arr) >= win_n:
            for s_i in range(0, len(t_arr) - win_n + 1, max(1, win_n // 4)):
                sub_l = lw[s_i : s_i + win_n]
                sub_r = rw[s_i : s_i + win_n]
                rad_l = float(np.linalg.norm(sub_l - np.median(sub_l, axis=0), axis=1).max())
                rad_r = float(np.linalg.norm(sub_r - np.median(sub_r, axis=0), axis=1).max())
                if rad_l < 0.13 and rad_r < 0.13:
                    stagnant_spans.append((round(float(t_arr[s_i]), 2), round(float(t_arr[s_i + win_n - 1]), 2)))

        # Rest state: natural low hanging arms sit near hip height (y_rel > -0.18), whereas crab-claw hovers around [-0.42, -0.26]
        rest_mask = (lw[:, 1] > -0.18) | (rw[:, 1] > -0.18)
        rest_ratio = float(rest_mask.mean())
        # Active gesture excursion cycles (hysteresis between low/rest > -0.22 and raised/extended < -0.36 or lateral > 0.72)
        active_signal = np.maximum(-lw[:, 1], -rw[:, 1]) + 0.35 * np.maximum(np.abs(lw[:, 0]) - 0.62, np.abs(rw[:, 0]) - 0.62).clip(0, None)
        hi_th, lo_th = float(np.percentile(active_signal, 20)) + 0.18, float(np.percentile(active_signal, 20)) + 0.07
        in_peak = False
        cycles = 0
        for val in active_signal:
            if not in_peak and val >= hi_th:
                in_peak = True
            elif in_peak and val <= lo_th:
                in_peak = False
                cycles += 1

        if duration_sec >= 25.0:
            if stagnant_spans or rest_ratio < 0.18 or cycles < 2:
                failures.append({
                    "code": "wooden_mannequin_wrist_stagnation",
                    "detail": f"stagnant8sWindows={len(stagnant_spans)}, restRatio={rest_ratio:.2f}, gestureCycles={cycles}, wristStd={wrist_std:.3f}",
                    "windows": stagnant_spans[:5],
                })
        elif stagnant_spans:
            failures.append({
                "code": "wooden_mannequin_wrist_stagnation",
                "detail": f"8s wrist stagnation detected in short clip (wristStd={wrist_std:.3f})",
            })

        # 3. Frozen raised arm hold (>5.5s continuous hold in raised/extended pose without returning)
        hold_n = max(4, int(round(5.5 / max(dt, 0.02))))
        if len(t_arr) >= hold_n:
            for arm_name, arm_xy in (("left_wrist", lw), ("right_wrist", rw)):
                for s_i in range(0, len(t_arr) - hold_n + 1):
                    seg = arm_xy[s_i : s_i + hold_n]
                    is_raised = bool(np.mean((seg[:, 1] < -0.36) | (np.abs(seg[:, 0]) > 0.68)) > 0.88)
                    rad = float(np.linalg.norm(seg - np.median(seg, axis=0), axis=1).max())
                    if is_raised and rad < 0.13:
                        failures.append({
                            "code": "frozen_raised_arm_hold",
                            "detail": f"{arm_name} held static in mid-air from {t_arr[s_i]:.2f}s to {t_arr[s_i+hold_n-1]:.2f}s (radius={rad:.3f})",
                        })
                        break

        # 4. Stage stepping & head turns for full lecture clips (>= 25s)
        if duration_sec >= 25.0:
            turn_peaks = int(np.sum((yaw_arr[1:-1] >= 0.17) & (yaw_arr[1:-1] >= yaw_arr[:-2]) & (yaw_arr[1:-1] >= yaw_arr[2:]))) if len(yaw_arr) >= 3 else 0
            if hip_span < 0.035 or float(yaw_arr.max()) < 0.17:
                failures.append({
                    "code": "insufficient_stage_locomotion_or_turn",
                    "detail": f"hipSpan={hip_span:.4f} (need >=0.035), maxLeftYawProxy={float(yaw_arr.max()):.3f} (need >=0.17), turnPeaks={turn_peaks}",
                })

    # 5. Scene fusion, split-box, blank chalkboard, occlusion, debug HUD
    sampled_imgs = [v["bgr"] for _, v in sorted(dashboard_frames.items())]
    scene_check = _detect_split_box_and_chalkboard(sampled_imgs)
    if require_full_stage_fusion and (scene_check["hasSplitBox"] or scene_check["hasBlankChalkboard"]):
        failures.append({
            "code": "split_box_and_blank_chalkboard",
            "detail": f"splitBox={scene_check['hasSplitBox']} (seam={scene_check['verticalSeamStrength']}), blankChalkboard={scene_check['hasBlankChalkboard']} (ratio={scene_check['chalkboardRatio']})",
        })

    if occlusion_hits:
        failures.append({
            "code": "whiteboard_text_occlusion",
            "detail": f"Foreground person occluded whiteboard text in {len(occlusion_hits)} checks: {occlusion_hits[:3]}",
        })

    debug_text_hits = []
    for row in ocr_timeline:
        for it in row["items"]:
            up = it["text"].upper()
            if any(tok in up for tok in DEBUG_TOKENS):
                debug_text_hits.append((round(row["t"], 2), it["text"]))
    tint_vals = [v for _, v in green_tint_ratios]
    has_green_debug_flash = bool(tint_vals and (max(tint_vals) - float(np.median(tint_vals)) > 0.25))
    if debug_text_hits or has_green_debug_flash:
        failures.append({
            "code": "debug_overlay_contamination",
            "detail": f"debugWatermarkHits={debug_text_hits[:3]}, greenDebugFlash={has_green_debug_flash}",
        })

    # 6. Premature answer spoiler check via pure video RapidOCR vs audio/expected timestamp
    if expected_reveals:
        for rev in expected_reveals:
            token = str(rev["token"])
            page_start = float(rev.get("pageStartSec", 0.0))
            spoken_sec = float(rev["spokenSec"])
            early_hits = [
                round(row["t"], 2)
                for row in ocr_timeline
                if page_start + 0.15 <= row["t"] < spoken_sec - 0.35
                and any(token in it["text"].replace(",", "").replace(" ", "") for it in row["items"])
            ]
            if early_hits:
                failures.append({
                    "code": "premature_answer_spoiler",
                    "detail": f"Token '{token}' visible on whiteboard at {early_hits[0]}s before spoken at {spoken_sec:.2f}s (hits={early_hits[:5]})",
                })

    # 7. Deictic speech -> head gaze + pointing direction alignment
    if expected_deictics and len(t_arr) > 0:
        for cue in expected_deictics:
            tc = float(cue["timeSec"])
            target_xy = cue.get("targetXy")  # [x_px, y_px] on canvas
            win_idx = [i for i, t in enumerate(times) if tc - 0.4 <= t <= tc + 2.4]
            if not win_idx:
                continue
            max_yaw = max(float(yaw_arr[i]) for i in win_idx)
            max_reach = max(float(point_rays[i]["wristLeftwardFromHip"]) for i in win_idx)
            angle_ok = True
            if target_xy is not None:
                tx, ty = float(target_xy[0]), float(target_xy[1])
                best_deg = 180.0
                for i in win_idx:
                    ox, oy = point_rays[i]["origin"]
                    dx, dy = point_rays[i]["dir"]
                    goal = np.array([tx - ox, ty - oy], dtype=np.float64)
                    gn = float(np.linalg.norm(goal))
                    if gn > 1.0:
                        cos_a = float(np.clip((goal[0] * dx + goal[1] * dy) / gn, -1.0, 1.0))
                        best_deg = min(best_deg, math.degrees(math.acos(cos_a)))
                angle_ok = best_deg <= 42.0
            if max_yaw < 0.15 or max_reach < 0.68 or not angle_ok:
                failures.append({
                    "code": "deictic_gaze_gesture_mismatch",
                    "detail": f"At cue {tc:.2f}s ('{cue.get('phrase','')}'): maxYaw={max_yaw:.3f}, maxLeftReach={max_reach:.3f}, rayTargetMatch={angle_ok}",
                })

    # 8. Lip regeneration anti-cheat (detects unchanged mouth or linear time-warp stretching)
    if pre_edit_video is not None and lip_edit_span_sec is not None:
        t0, t1 = float(lip_edit_span_sec[0]), float(lip_edit_span_sec[1])
        old_cap = cv2.VideoCapture(str(pre_edit_video))
        old_fps = float(old_cap.get(cv2.CAP_PROP_FPS) or 30.0)
        fm2 = mp.solutions.face_mesh.FaceMesh(static_image_mode=False, max_num_faces=1, refine_landmarks=True)
        old_mars, new_mars = [], []
        try:
            old_cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(round(t0 * old_fps))))
            for _ in range(max(1, int(round((t1 - t0) * old_fps)))):
                ok, ofr = old_cap.read()
                if not ok:
                    break
                m = _mouth_mar_from_face_mesh(ofr[py : py + ph, px : px + pw], fm2)
                if m is not None:
                    old_mars.append(m)
        finally:
            old_cap.release()
            fm2.close()
        new_cap = cv2.VideoCapture(str(video_path))
        fm3 = mp.solutions.face_mesh.FaceMesh(static_image_mode=False, max_num_faces=1, refine_landmarks=True)
        try:
            new_cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(round(t0 * fps))))
            for _ in range(max(1, int(round((t1 - t0) * fps)))):
                ok, nfr = new_cap.read()
                if not ok:
                    break
                m = _mouth_mar_from_face_mesh(nfr[py : py + ph, px : px + pw], fm3)
                if m is not None:
                    new_mars.append(m)
        finally:
            new_cap.release()
            fm3.close()
        if len(old_mars) >= 8 and len(new_mars) >= 8:
            grid = np.linspace(0, 1, 32)
            a_curve = np.interp(grid, np.linspace(0, 1, len(old_mars)), np.array(old_mars))
            b_curve = np.interp(grid, np.linspace(0, 1, len(new_mars)), np.array(new_mars))
            mad_mar = float(np.abs(a_curve - b_curve).mean())
            corr_mar = float(np.corrcoef(a_curve, b_curve)[0, 1]) if (np.std(a_curve) > 1e-5 and np.std(b_curve) > 1e-5) else 1.0
            if mad_mar < 0.004 or corr_mar > 0.965:
                failures.append({
                    "code": "unregenerated_or_timewarped_lips",
                    "detail": f"Mouth trajectory unchanged or time-stretched (marMAD={mad_mar:.5f}, timeNormCorr={corr_mar:.4f})",
                })

    # 9. Lecturer identity swap verification ("换一个人进去")
    if expected_identity_image is not None:
        from .risk_face_models import RiskFaceModels
        models_root = Path(os.environ.get("SMARTCOURSE_M4_RUNTIME", "/root/fh2/smartcourse/v2-runtime/m4-avatar")) / "models"
        rf = RiskFaceModels(models_root)
        try:
            ref_new = cv2.imread(str(expected_identity_image))
            emb_new = rf.measure(ref_new, 0.0, identity=True).get("embedding")
            emb_old = None
            if previous_identity_image is not None:
                ref_old = cv2.imread(str(previous_identity_image))
                emb_old = rf.measure(ref_old, 1.0, identity=True).get("embedding")
            s0, s1 = identity_span_sec if identity_span_sec is not None else (0.0, duration_sec)
            sims_new, sims_old = [], []
            ts_check = 2.0
            for _, df in sorted(dashboard_frames.items()):
                if s0 <= df["t"] <= s1:
                    crop = df["bgr"][py : py + ph, px : px + pw]
                    ts_check += 1.0
                    m = rf.measure(crop, ts_check, identity=True)
                    emb = m.get("embedding")
                    if emb is not None and emb_new is not None:
                        sims_new.append(float(np.dot(emb, emb_new)))
                    if emb is not None and emb_old is not None:
                        sims_old.append(float(np.dot(emb, emb_old)))
            med_new = float(np.median(sims_new)) if sims_new else -1.0
            med_old = float(np.median(sims_old)) if sims_old else -1.0
            if med_new < 0.42 or (emb_old is not None and med_old > 0.40):
                failures.append({
                    "code": "identity_swap_unverified",
                    "detail": f"Target lecturer similarity={med_new:.3f} (need >=0.42), old lecturer similarity={med_old:.3f} (need <=0.40)",
                })
        finally:
            rf.close()

    pcm, pcm_rate = _decode_audio_envelope(video_path, work_dir)
    report = {
        "video": str(video_path),
        "resolution": [W, H],
        "fps": round(fps, 3),
        "frames": total_frames,
        "durationSec": round(duration_sec, 3),
        "passed": len(failures) == 0,
        "failureCodes": [f["code"] for f in failures],
        "failures": failures,
        "scene": scene_check,
        "kinematicsSummary": {
            "samples": len(t_arr),
            "hipSpan": round(float(hx.max() - hx.min()), 4) if len(hx) else 0.0,
            "maxLeftYawProxy": round(float(yaw_arr.max()), 4) if len(yaw_arr) else 0.0,
            "leftWristStd": round(float(np.linalg.norm(lw.std(axis=0))), 4) if len(lw) else 0.0,
            "rightWristStd": round(float(np.linalg.norm(rw.std(axis=0))), 4) if len(rw) else 0.0,
            "marStd": round(float(mar_arr.std()), 4) if len(mar_arr) else 0.0,
        },
    }

    if dashboard_path is not None:
        render_qa_proof_dashboard(
            Path(dashboard_path),
            report=report,
            dashboard_frames=dashboard_frames,
            t_arr=t_arr,
            lw=lw,
            rw=rw,
            hx=hx,
            yaw_arr=yaw_arr,
            pcm=pcm,
            pcm_rate=pcm_rate,
            ocr_timeline=ocr_timeline,
        )
        report["dashboardPath"] = str(dashboard_path)

    (work_dir / "whiteboard_validation_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def render_qa_proof_dashboard(
    out_png: Path,
    *,
    report: Dict[str, Any],
    dashboard_frames: Dict[int, Dict[str, Any]],
    t_arr: np.ndarray,
    lw: np.ndarray,
    rw: np.ndarray,
    hx: np.ndarray,
    yaw_arr: np.ndarray,
    pcm: np.ndarray,
    pcm_rate: int,
    ocr_timeline: List[Dict[str, Any]],
) -> Path:
    DW, DH = 2000, 1480
    canvas = np.full((DH, DW, 3), (22, 26, 33), dtype=np.uint8)

    # Top header
    passed = report["passed"]
    hdr_col = (28, 96, 62) if passed else (36, 38, 128)
    cv2.rectangle(canvas, (0, 0), (DW, 76), hdr_col, -1)
    verdict = "VERDICT: PASS" if passed else f"VERDICT: FAIL ({', '.join(report['failureCodes'])})"
    cv2.putText(canvas, verdict[:125], (24, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.82, (255, 255, 255), 2, cv2.LINE_AA)
    ks = report["kinematicsSummary"]
    sub = f"Video: {Path(report['video']).name} | {report['resolution'][0]}x{report['resolution'][1]} {report['durationSec']}s | hipSpan={ks['hipSpan']} maxYaw={ks['maxLeftYawProxy']} lwStd={ks['leftWristStd']} rwStd={ks['rightWristStd']}"
    cv2.putText(canvas, sub[:150], (24, 62), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (215, 228, 240), 1, cv2.LINE_AA)

    # 16-frame 4x4 grid with pose skeleton + head yaw arrow + pointing ray + OCR boxes
    items = [v for _, v in sorted(dashboard_frames.items())][:16]
    tw, th = 480, 220
    for idx, item in enumerate(items):
        r, c = divmod(idx, 4)
        x0 = 20 + c * (tw + 13)
        y0 = 90 + r * (th + 10)
        src = item["bgr"]
        sh_h, sh_w = src.shape[:2]
        scale = min(tw / sh_w, th / sh_h)
        nw, nh = int(round(sh_w * scale)), int(round(sh_h * scale))
        tile = np.full((th, tw, 3), (12, 15, 20), dtype=np.uint8)
        ox, oy = (tw - nw) // 2, (th - nh) // 2
        vis = src.copy()

        # Draw RapidOCR boxes in magenta
        for ob in item.get("ocr", []):
            bx0, by0, bx1, by1 = map(int, ob["bbox"])
            cv2.rectangle(vis, (bx0, by0), (bx1, by1), (220, 80, 240), 2)

        # Draw 33-point Pose skeleton + arrows
        lm = item.get("pose")
        if lm is not None:
            for a, b in POSE_CONNECTIONS:
                pa = (int(round(lm[a, 0])), int(round(lm[a, 1])))
                pb = (int(round(lm[b, 0])), int(round(lm[b, 1])))
                cv2.line(vis, pa, pb, (60, 235, 120), 3, cv2.LINE_AA)
            for k in (0, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26):
                pk = (int(round(lm[k, 0])), int(round(lm[k, 1])))
                cv2.circle(vis, pk, 5, (0, 200, 255), -1)
            # Head yaw arrow from nose
            nose = (int(round(lm[0, 0])), int(round(lm[0, 1])))
            yaw_px = int(round(-item.get("yaw", 0.0) * 180))
            cv2.arrowedLine(vis, nose, (nose[0] + yaw_px, nose[1]), (255, 240, 0), 4, tipLength=0.28)

        ray = item.get("ray")
        if ray is not None:
            tip = (int(round(ray["tip"][0])), int(round(ray["tip"][1])))
            end = (int(round(ray["tip"][0] + ray["dir"][0] * 280)), int(round(ray["tip"][1] + ray["dir"][1] * 280)))
            cv2.arrowedLine(vis, tip, end, (0, 220, 255), 4, tipLength=0.2)

        tile[oy : oy + nh, ox : ox + nw] = cv2.resize(vis, (nw, nh), interpolation=cv2.INTER_AREA)
        cv2.rectangle(tile, (4, 4), (175, 26), (10, 14, 20), -1)
        cv2.putText(tile, f"t={item['t']:.1f}s yaw={item.get('yaw',0):.2f}", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
        canvas[y0 : y0 + th, x0 : x0 + tw] = tile

    # Bottom 4 synchronized time-series tracks
    px0, pw_plot = 150, DW - 180
    dur = max(float(report["durationSec"]), 1.0)

    def draw_track_box(y_top: int, h_box: int, label: str) -> None:
        cv2.rectangle(canvas, (px0, y_top), (px0 + pw_plot, y_top + h_box), (34, 40, 50), -1)
        cv2.rectangle(canvas, (px0, y_top), (px0 + pw_plot, y_top + h_box), (70, 82, 98), 1)
        cv2.putText(canvas, label, (18, y_top + h_box // 2 + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (200, 215, 230), 1, cv2.LINE_AA)

    # Track 1: Audio RMS envelope
    y1, h1 = 1018, 86
    draw_track_box(y1, h1, "1. Audio RMS")
    if len(pcm) > 100:
        bins = 360
        step = max(1, len(pcm) // bins)
        env = [float(np.sqrt(np.mean(pcm[i * step : (i + 1) * step] ** 2))) for i in range(min(bins, len(pcm) // step))]
        mx = max(max(env), 0.05)
        pts = [(px0 + int(i / max(1, len(env) - 1) * pw_plot), y1 + h1 - 6 - int((v / mx) * (h1 - 14))) for i, v in enumerate(env)]
        cv2.polylines(canvas, [np.array(pts, np.int32)], False, (110, 220, 170), 2, cv2.LINE_AA)

    # Track 2: Left & Right Wrist Elevation (-y_rel)
    y2, h2 = 1118, 96
    draw_track_box(y2, h2, "2. Wrist Lift")
    if len(t_arr) > 1:
        # Shaded rest band (-y_rel < 0.18)
        rest_y = y2 + h2 - 8 - int((0.18 / 0.85) * (h2 - 16))
        cv2.line(canvas, (px0, rest_y), (px0 + pw_plot, rest_y), (90, 130, 90), 1)
        for arr_w, col in ((lw, (80, 180, 255)), (rw, (255, 190, 60))):
            vals = np.clip(-arr_w[:, 1], -0.05, 0.80)
            pts = [(px0 + int((t / dur) * pw_plot), y2 + h2 - 8 - int(((v + 0.05) / 0.85) * (h2 - 16))) for t, v in zip(t_arr, vals)]
            cv2.polylines(canvas, [np.array(pts, np.int32)], False, col, 2, cv2.LINE_AA)

    # Track 3: Stage Hip X & Leftward Head Yaw
    y3, h3 = 1228, 96
    draw_track_box(y3, h3, "3. Step & Yaw")
    if len(t_arr) > 1:
        hx_norm = (hx - hx.mean()) * 5.0 + 0.5
        pts_h = [(px0 + int((t / dur) * pw_plot), y3 + h3 - 8 - int(np.clip(v, 0.0, 1.0) * (h3 - 16))) for t, v in zip(t_arr, hx_norm)]
        pts_y = [(px0 + int((t / dur) * pw_plot), y3 + h3 - 8 - int(np.clip((v + 0.1) / 0.5, 0.0, 1.0) * (h3 - 16))) for t, v in zip(t_arr, yaw_arr)]
        cv2.polylines(canvas, [np.array(pts_h, np.int32)], False, (130, 255, 130), 2, cv2.LINE_AA)
        cv2.polylines(canvas, [np.array(pts_y, np.int32)], False, (255, 240, 80), 2, cv2.LINE_AA)

    # Track 4: OCR text count & Failure banners
    y4, h4 = 1338, 86
    draw_track_box(y4, h4, "4. OCR & Faults")
    if ocr_timeline:
        pts_o = [(px0 + int((row["t"] / dur) * pw_plot), y4 + h4 - 8 - int(min(1.0, len(row["items"]) / 18.0) * (h4 - 16))) for row in ocr_timeline]
        cv2.polylines(canvas, [np.array(pts_o, np.int32)], False, (220, 120, 250), 2, cv2.LINE_AA)
    for idx_f, fl in enumerate(report["failures"][:4]):
        cv2.putText(canvas, f"FAIL: {fl['code']} -> {fl['detail'][:115]}", (px0 + 10, y4 + 18 + idx_f * 17), cv2.FONT_HERSHEY_SIMPLEX, 0.43, (110, 130, 255), 1, cv2.LINE_AA)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_png), canvas)
    return out_png
