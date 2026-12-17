"""Additive QA blindspot detectors for SmartCourse V4+:
  1) check_hand_quality_1to1: 1:1 native-pixel raised-hand sharpness, skin chroma anomaly,
     and MediaPipe 21-point hand anatomy detection (catches low-res melted/blurred/red-blotched hands).
  2) check_grounding_and_matting_qa: per-heel contact ambient-occlusion & floating-gap check,
     plus pale studio-backdrop sliver / edge-halo detection along ankles, shoes, and hands.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np


def _crop_clamped(img: np.ndarray, cx: float, cy: float, half_w: int, half_h: int) -> Tuple[np.ndarray, Tuple[int, int, int, int]]:
    H, W = img.shape[:2]
    x0 = max(0, int(round(cx - half_w)))
    y0 = max(0, int(round(cy - half_h)))
    x1 = min(W, int(round(cx + half_w)))
    y1 = min(H, int(round(cy + half_h)))
    return img[y0:y1, x0:x1], (x0, y0, x1, y1)


def _skin_mask_ycrcb(bgr: np.ndarray) -> np.ndarray:
    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
    cr, cb = ycrcb[:, :, 1], ycrcb[:, :, 2]
    return (cr >= 133) & (cr <= 178) & (cb >= 77) & (cb <= 129)


def _sharpness_metrics(bgr: np.ndarray, mask: Optional[np.ndarray] = None) -> Dict[str, float]:
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad = np.sqrt(gx * gx + gy * gy)
    lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F, ksize=3))
    if mask is not None and int(mask.sum()) >= 25:
        # Dilate skin mask by 3px to include finger boundary edges!
        m_dil = cv2.dilate(mask.astype(np.uint8), np.ones((7, 7), np.uint8), iterations=1) > 0
        ten = float(np.percentile(grad[m_dil], 85))
        lap_p85 = float(np.percentile(lap[m_dil], 85))
        lap_var = float(np.var(cv2.Laplacian(gray, cv2.CV_32F, ksize=3)[m_dil]))
    else:
        ten = float(np.percentile(grad, 85))
        lap_p85 = float(np.percentile(lap, 85))
        lap_var = float(np.var(cv2.Laplacian(gray, cv2.CV_32F, ksize=3)))
    return {"ten85": ten, "lap85": lap_p85, "lapVar": lap_var}


def detect_lecturer_roi(video_path: Path, sample_fracs: Tuple[float, ...] = (0.06, 0.18, 0.35, 0.55, 0.75, 0.90)) -> Dict[str, Any]:
    """Automatically locate lecturer horizontal ROI and first active face timestamp on unseen course layouts."""
    import mediapipe as mp

    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    tot = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    dur = tot / max(1.0, fps)
    fd = mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=0.35)
    hits: List[Tuple[float, float, float, float]] = []
    try:
        for frac in sample_fracs:
            t = min(max(0.5, dur * frac), max(0.5, dur - 0.5))
            cap.set(cv2.CAP_PROP_POS_FRAMES, min(tot - 1, int(round(t * fps))))
            ok, fr = cap.read()
            if not ok:
                continue
            res = fd.process(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
            if res.detections:
                # Pick highest-confidence face
                d = max(res.detections, key=lambda x: x.score[0])
                bb = d.location_data.relative_bounding_box
                hits.append((t, float(bb.xmin), float(bb.width), float(bb.height)))
    finally:
        cap.release()
        fd.close()

    if not hits:
        return {"found": False, "personXMinRatio": 0.0, "personXMaxRatio": 1.0, "firstFaceSec": 0.5}
    med_x = float(np.median([h[1] for h in hits]))
    med_w = float(np.median([h[2] for h in hits]))
    x_min = max(0.0, med_x - 2.6 * med_w)
    x_max = min(1.0, med_x + 3.6 * med_w)
    return {
        "found": True,
        "detections": len(hits),
        "faceWidthRatio": round(med_w, 4),
        "personXMinRatio": round(x_min, 3),
        "personXMaxRatio": round(x_max, 3),
        "firstFaceSec": round(min(h[0] for h in hits), 2),
    }


def check_hand_quality_1to1(
    video_path: Path,
    *,
    span_sec: Tuple[float, float] = (0.5, 999.0),
    person_x_min_ratio: Optional[float] = 0.55,
    sample_step_sec: float = 1.5,
    out_evidence_jpg: Optional[Path] = None,
) -> Dict[str, Any]:
    """Inspect raised gesturing hands at 1:1 native pixels for blur/melting, red blotching, and broken anatomy."""
    import mediapipe as mp

    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    tot = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    auto_roi = None
    if person_x_min_ratio is None:
        auto_roi = detect_lecturer_roi(video_path)
        x_off = int(W * auto_roi["personXMinRatio"])
        x_end = int(W * auto_roi["personXMaxRatio"])
        t = max(float(span_sec[0]), float(auto_roi["firstFaceSec"]))
    else:
        x_off = int(W * person_x_min_ratio)
        x_end = W
        t = max(0.0, float(span_sec[0]))
    t_end = min(tot / fps - 0.1, float(span_sec[1]))

    pose = mp.solutions.pose.Pose(static_image_mode=True, model_complexity=1, min_detection_confidence=0.45)
    hands = mp.solutions.hands.Hands(static_image_mode=True, max_num_hands=1, model_complexity=1, min_detection_confidence=0.25)

    hand_samples: List[Dict[str, Any]] = []
    face_sharps: List[float] = []
    worst_crops: List[Tuple[float, str, np.ndarray]] = []

    try:
        while t < t_end:
            fi = min(tot - 1, int(round(t * fps)))
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, fr = cap.read()
            if not ok:
                break
            roi = fr[:, x_off:x_end]
            rh, rw = roi.shape[:2]
            res_p = pose.process(cv2.cvtColor(roi, cv2.COLOR_BGR2RGB))
            if res_p.pose_landmarks:
                lm = res_p.pose_landmarks.landmark
                lsh, rsh = lm[11], lm[12]
                lhip, rhip = lm[23], lm[24]
                nose = lm[0]
                if min(lsh.visibility, rsh.visibility) > 0.45:
                    sh_w = float(np.hypot((lsh.x - rsh.x) * rw, (lsh.y - rsh.y) * rh))
                    hip_y = 0.5 * (lhip.y + rhip.y) * rh
                    sh_y = 0.5 * (lsh.y + rsh.y) * rh
                    torso_h = max(40.0, hip_y - sh_y)
                    if sh_w < 25.0:
                        t += sample_step_sec
                        continue

                    # Face 1:1 reference sharpness & skin Lab a*
                    f_rad = max(24, int(round(0.32 * sh_w)))
                    f_crop, _ = _crop_clamped(roi, nose.x * rw, nose.y * rh, f_rad, int(f_rad * 1.15))
                    f_skin = _skin_mask_ycrcb(f_crop)
                    if int(f_skin.sum()) < 40:
                        t += sample_step_sec
                        continue
                    f_sharp = _sharpness_metrics(f_crop, f_skin)
                    face_sharps.append(f_sharp["ten85"])
                    f_lab = cv2.cvtColor(f_crop, cv2.COLOR_BGR2LAB).astype(np.float32)
                    face_a = float(np.median(f_lab[:, :, 1][f_skin]))

                    # Inspect both left (15->19) and right (16->20) raised gesturing hands
                    for side, w_idx, i_idx in [("left", 15, 19), ("right", 16, 20)]:
                        wl, il = lm[w_idx], lm[i_idx]
                        if wl.visibility < 0.45:
                            continue
                        hx = (0.45 * wl.x + 0.55 * il.x) * rw if il.visibility > 0.35 else wl.x * rw
                        hy = (0.45 * wl.y + 0.55 * il.y) * rh if il.visibility > 0.35 else wl.y * rh
                        # Raised hand above hip level (gesturing / pointing / open-palm)
                        if hy > hip_y - 0.05 * torso_h:
                            continue
                        h_rad = max(32, int(round(0.42 * sh_w)))
                        h_crop, _ = _crop_clamped(roi, hx, hy, h_rad, h_rad)
                        if h_crop.shape[0] < 24 or h_crop.shape[1] < 24:
                            continue
                        h_skin = _skin_mask_ycrcb(h_crop)
                        skin_px = int(h_skin.sum())
                        if skin_px < 35:
                            continue
                        h_sharp = _sharpness_metrics(h_crop, h_skin)
                        h_lab = cv2.cvtColor(h_crop, cv2.COLOR_BGR2LAB).astype(np.float32)
                        # Erode skin mask by 1px to drop warm-wood / whiteboard boundary bleed right outside finger contours
                        h_skin_core = cv2.erode(h_skin.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
                        chroma_mask = h_skin_core if int(h_skin_core.sum()) >= 25 else h_skin
                        hand_a = float(np.median(h_lab[:, :, 1][chroma_mask]))
                        red_shift = hand_a - face_a
                        # High-redness pixel fraction inside interior foreground skin (catches melted red claws, ignores wood slats)
                        hot_red_frac = float(np.mean(h_lab[:, :, 1][chroma_mask] > (face_a + 10.0)))

                        # Run MediaPipe Hands on 2x bicubic upscaled crop to test 21-point finger geometry
                        up = cv2.resize(h_crop, (224, 224), interpolation=cv2.INTER_CUBIC)
                        res_h = hands.process(cv2.cvtColor(up, cv2.COLOR_BGR2RGB))
                        mp_ok = bool(res_h.multi_hand_landmarks)
                        mp_conf = float(res_h.multi_handedness[0].classification[0].score) if (mp_ok and res_h.multi_handedness) else 0.0
                        bone_ok = True
                        max_finger_ratio = 0.0
                        if mp_ok:
                            hl = res_h.multi_hand_landmarks[0].landmark
                            palm = float(np.hypot(hl[9].x - hl[0].x, hl[9].y - hl[0].y)) + 1e-6
                            for mcp, tip in [(5, 8), (9, 12), (13, 16), (17, 20)]:
                                fl = float(np.hypot(hl[tip].x - hl[mcp].x, hl[tip].y - hl[mcp].y))
                                max_finger_ratio = max(max_finger_ratio, fl / palm)
                            if max_finger_ratio > 1.75 or max_finger_ratio < 0.25:
                                bone_ok = False

                        rec = {
                            "t": round(t, 2),
                            "side": side,
                            "handTen85": round(h_sharp["ten85"], 2),
                            "handLap85": round(h_sharp["lap85"], 2),
                            "faceTen85": round(f_sharp["ten85"], 2),
                            "handRedShiftLabA": round(red_shift, 2),
                            "hotRedFrac": round(hot_red_frac, 3),
                            "mpHandDetected": mp_ok,
                            "mpConf": round(mp_conf, 3),
                            "boneOk": bone_ok,
                        }
                        hand_samples.append(rec)
                        # Severity score for worst-hand evidence strip
                        sev = (120.0 - h_sharp["ten85"]) + 4.0 * max(0.0, red_shift) + (35.0 if not mp_ok else 0.0)
                        worst_crops.append((sev, f"t={t:.1f}s {side} ten={h_sharp['ten85']:.0f} dA={red_shift:+.1f} mp={int(mp_ok)}", cv2.resize(h_crop, (220, 220), interpolation=cv2.INTER_NEAREST)))
            t += sample_step_sec
    finally:
        cap.release()
        pose.close()
        hands.close()

    if out_evidence_jpg is not None and worst_crops:
        worst_crops.sort(key=lambda x: -x[0])
        tiles = []
        for _, lbl, im in worst_crops[:6]:
            im_c = im.copy()
            cv2.putText(im_c, lbl, (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1)
            tiles.append(im_c)
        out_evidence_jpg.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out_evidence_jpg), np.hstack(tiles), [int(cv2.IMWRITE_JPEG_QUALITY), 92])

    if not hand_samples:
        return {
            "video": str(video_path),
            "raisedHandsMeasured": 0,
            "passed": True,
            "reason": "no_raised_hands_in_span",
        }

    tens = [s["handTen85"] for s in hand_samples]
    laps = [s["handLap85"] for s in hand_samples]
    ftens = [s["faceTen85"] for s in hand_samples]
    reds = [s["handRedShiftLabA"] for s in hand_samples]
    hotr = [s["hotRedFrac"] for s in hand_samples]
    det_rate = float(np.mean([1.0 if s["mpHandDetected"] else 0.0 for s in hand_samples]))

    med_ten = float(np.median(tens))
    med_lap = float(np.median(laps))
    med_ften = float(np.median(ftens))
    p90_red = float(np.percentile(reds, 90))
    p90_hotr = float(np.percentile(hotr, 90))

    # Calibrated separation from real 1:1 low-res melted-hand vs native 768x1344 HD ground truth:
    # - handLap85Median: bad low-res = 86..91, good HD = 112..118 (threshold 100.0)
    # - handHotRedFracP90: bad low-res = 0.124..0.142, good HD = 0.019..0.071 (threshold 0.10)
    # - mpHandDetectRate: bad low-res = 0.833..0.917, good HD = 1.000 (threshold 0.94 when >= 6 hands)
    flags: List[str] = []
    if med_lap < 100.0 or med_ten < 120.0:
        flags.append("blurry_or_melted_hands_low_sharpness")
    if p90_red > 6.5 or (p90_hotr > 0.16 and p90_red > 2.5) or (p90_hotr > 0.11 and med_lap < 105.0):
        flags.append("abnormal_red_blotched_hand_chroma")
    if det_rate < 0.94 and len(hand_samples) >= 6:
        flags.append("poor_hand_skeleton_recognizability")

    return {
        "video": str(video_path),
        "raisedHandsMeasured": len(hand_samples),
        "handTen85Median": round(med_ten, 2),
        "handLap85Median": round(med_lap, 2),
        "faceTen85Median": round(med_ften, 2),
        "handRedShiftLabAP90": round(p90_red, 2),
        "handHotRedFracP90": round(p90_hotr, 3),
        "mpHandDetectRate": round(det_rate, 3),
        "flags": flags,
        "passed": len(flags) == 0,
    }


def check_grounding_and_matting_qa(
    video_path: Path,
    *,
    stage_bg_path: Optional[Path] = None,
    span_sec: Tuple[float, float] = (0.5, 999.0),
    person_x_min_ratio: float = 0.65,
    sample_step_sec: float = 2.0,
) -> Dict[str, Any]:
    """Detect floating heels (lack of heel contact AO / disconnected floating shadow) and pale studio matting slivers."""
    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    tot = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    x0 = int(W * person_x_min_ratio)

    bg_gray = None
    bg_bgr = None
    if stage_bg_path is not None and Path(stage_bg_path).is_file():
        bg_bgr = cv2.resize(cv2.imread(str(stage_bg_path)), (W, H), interpolation=cv2.INTER_AREA)
        bg_gray = cv2.cvtColor(bg_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)

    t = max(0.0, float(span_sec[0]))
    t_end = min(tot / fps - 0.1, float(span_sec[1]))

    heel_ao_drops: List[float] = []
    floating_gaps: List[float] = []
    ankle_sliver_frames: List[Dict[str, Any]] = []
    frames_checked = 0

    try:
        while t < t_end:
            fi = min(tot - 1, int(round(t * fps)))
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, fr = cap.read()
            if not ok:
                break
            frames_checked += 1
            gray = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY).astype(np.float32)
            hsv = cv2.cvtColor(fr, cv2.COLOR_BGR2HSV)

            # Lower shoe band y in [870, 1020] on right lecturer zone
            y_b0, y_b1 = int(H * 0.81), int(H * 0.955)
            band_g = gray[y_b0:y_b1, x0:W]
            # Shoes are dark (lum < 68)
            shoe_mask = band_g < 68.0
            # Keep only largest connected shoe components (filter noise)
            num_l, labels, stats, _ = cv2.connectedComponentsWithStats(shoe_mask.astype(np.uint8), connectivity=8)
            clean_shoe = np.zeros_like(shoe_mask)
            for li in range(1, num_l):
                if stats[li, cv2.CC_STAT_AREA] >= 120:
                    clean_shoe |= (labels == li)

            xs = np.where(clean_shoe.any(axis=0))[0]
            if len(xs) >= 24:
                rev = np.argmax(clean_shoe[::-1, xs], axis=0)
                ys = (clean_shoe.shape[0] - 1) - rev
                y_max = int(np.percentile(ys, 95))
                keep = ys >= (y_max - 48)
                xs_k, ys_k = xs[keep], ys[keep]
                if len(xs_k) >= 20:
                    # Reference clean floor luminance 40px left & right of shoe span at median shoe height
                    y_ref = y_b0 + int(np.median(ys_k))
                    ref_l = gray[max(0, y_ref - 8):min(H, y_ref + 8), max(x0, x0 + int(xs_k.min()) - 70):max(x0 + 4, x0 + int(xs_k.min()) - 30)]
                    ref_r = gray[max(0, y_ref - 8):min(H, y_ref + 8), min(W - 4, x0 + int(xs_k.max()) + 30):min(W, x0 + int(xs_k.max()) + 70)]
                    floor_ref = float(np.median(np.concatenate([ref_l.ravel(), ref_r.ravel()]))) if (ref_l.size + ref_r.size) > 20 else 145.0

                    # Split into heel columns (top 40% highest y = furthest back on floor plane) vs toe columns
                    y_heel_cut = np.percentile(ys_k, 40)
                    heel_idx = ys_k <= y_heel_cut
                    near_lums, far_lums = [], []
                    for lx, ly in zip(xs_k[heel_idx], ys_k[heel_idx]):
                        gx = x0 + int(lx)
                        gy = y_b0 + int(ly)
                        if gy + 16 < H:
                            near_lums.append(float(np.mean(gray[gy + 1 : gy + 5, gx])))
                            far_lums.append(float(np.mean(gray[gy + 9 : gy + 16, gx])))
                    if near_lums:
                        near_med = float(np.median(near_lums))
                        far_med = float(np.median(far_lums))
                        ao_drop = (floor_ref - near_med) / max(1.0, floor_ref)
                        # Positive floating_gap means floor gets DARKER further below heel than right at the heel!
                        float_gap = (near_med - far_med) / max(1.0, floor_ref)
                        heel_ao_drops.append(ao_drop)
                        floating_gaps.append(float_gap)

                    # Pale studio-backdrop sliver detection strictly inside the lecturer shoe/ankle zone
                    # (x >= 0.65*W excludes the bottom-left dark subtitle bar & white subtitle letters!).
                    # Physics invariant over warm oak floor: leaked neutral light-gray studio backdrop causes
                    # simultaneous blue-channel surge (fg_B - bg_B >= 34) and warmth drop ((bg_R-bg_B)-(fg_R-fg_B) >= 28).
                    if bg_gray is not None and bg_bgr is not None:
                        ank_y0 = max(int(H * 0.805), y_b0)
                        ank_y1 = min(int(H * 0.94), y_b1)
                        ank_x0 = max(x0, x0 + int(xs_k.min()) - 18)
                        ank_x1 = min(W, x0 + int(xs_k.max()) + 18)
                        fg_g = gray[ank_y0:ank_y1, ank_x0:ank_x1]
                        fg_crop = fr[ank_y0:ank_y1, ank_x0:ank_x1].astype(np.float32)
                        bg_crop = bg_bgr[ank_y0:ank_y1, ank_x0:ank_x1].astype(np.float32)
                        rb_diff = np.abs(fg_crop[:, :, 2] - fg_crop[:, :, 0])
                        blue_surge = (fg_crop[:, :, 0] - bg_crop[:, :, 0]) >= 34.0
                        cool_drop = ((bg_crop[:, :, 2] - bg_crop[:, :, 0]) - (fg_crop[:, :, 2] - fg_crop[:, :, 0])) >= 28.0
                        shoe_sub = (fg_g < 68.0).astype(np.uint8)
                        collar = (cv2.dilate(shoe_sub, np.ones((31, 31), np.uint8), iterations=1) > 0) & (shoe_sub == 0)
                        pale_leak = collar & (fg_g >= 132.0) & (rb_diff <= 24.0) & blue_surge & cool_drop
                        leak_px = int(pale_leak.sum())
                        if leak_px >= 18:
                            ankle_sliver_frames.append({"t": round(t, 2), "paleLeakPx": leak_px})
            t += sample_step_sec
    finally:
        cap.release()

    med_ao = float(np.median(heel_ao_drops)) if heel_ao_drops else 0.0
    p10_ao = float(np.percentile(heel_ao_drops, 10)) if heel_ao_drops else 0.0
    med_gap = float(np.median(floating_gaps)) if floating_gaps else 0.0

    # Calibrated separation: old pre-fix floating heels P10 AO = 0.115..0.240 (gap -0.011..-0.179);
    # fixed per-shoe contact AO P10 = 0.395..0.422 (gap -0.216..-0.329).
    # Severe matting sliver = any frame >= 45 px OR >= 3 sampled frames >= 18 px;
    # 1-2 brief micro-sliver frames (18..44 px, e.g. brief ankle turn at 25.5s) are surfaced in warnings.
    severe_slivers = [s for s in ankle_sliver_frames if s["paleLeakPx"] >= 45]
    flags: List[str] = []
    warnings: List[str] = []
    if heel_ao_drops and (p10_ao < 0.28 or med_gap > -0.10):
        flags.append("floating_heel_missing_contact_shadow")
    if len(severe_slivers) > 0 or len(ankle_sliver_frames) >= 3:
        flags.append("pale_matting_sliver_near_ankle_or_shoe")
    elif len(ankle_sliver_frames) > 0:
        warnings.append(f"brief_ankle_matting_micro_sliver({len(ankle_sliver_frames)}_frames)")

    return {
        "video": str(video_path),
        "framesChecked": frames_checked,
        "shoeFramesMeasured": len(heel_ao_drops),
        "heelContactAODropMedian": round(med_ao, 4),
        "heelContactAODropP10": round(p10_ao, 4),
        "floatingShadowGapMedian": round(med_gap, 4),
        "ankleMattingSliverCount": len(ankle_sliver_frames),
        "ankleMattingSliverSamples": ankle_sliver_frames[:6],
        "warnings": warnings,
        "flags": flags,
        "passed": len(flags) == 0,
    }
