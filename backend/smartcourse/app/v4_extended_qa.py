"""Extended V4 Multimodal QA Module (additive alongside frozen whiteboard_stage_validator.py):
Landmark-locked thin-stroke vertical black-hat detector for flickering glasses / eyewear frames.
Uses MediaPipe 478 3D landmarks locked to mid-nasal bridge (lm 6) and under-eye lower rim strips
(well below eyelids/eyebrows) + vertical morphological black-hat (isolating thin dark horizontal
strokes from smooth facial lighting shadows).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple
import cv2
import numpy as np


def _blackhat_score(bh: np.ndarray, skin_lum: float, cx: float, cy: float, hw: float, hh: float) -> float:
    H, W = bh.shape[:2]
    x0 = max(0, int(round(cx - hw)))
    x1 = min(W, int(round(cx + hw)))
    y0 = max(0, int(round(cy - hh)))
    y1 = min(H, int(round(cy + hh)))
    if x1 <= x0 + 2 or y1 <= y0 + 2:
        return float("nan")
    patch = bh[y0:y1, x0:x1]
    return float(np.percentile(patch, 92)) / max(40.0, skin_lum)


def check_accessory_and_hair_stability(
    video_path: Path | str,
    *,
    span_sec: Tuple[float, float] = (0.0, 60.0),
    person_x_min_ratio: float = 0.55,
    sample_step_sec: float = 0.75,
) -> Dict[str, Any]:
    """Scan landmark-locked mid-bridge & lower-rim thin dark strokes to detect glasses flicker."""
    from .risk_face_models import RiskFaceModels

    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    tot = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    x0 = int(W * person_x_min_ratio)
    region = (x0, 0, W - x0, H)

    models = RiskFaceModels(Path("/root/fh2/smartcourse/v2-runtime/m2-risk-qa/models"))
    t = max(0.0, float(span_sec[0]))
    t_end = min(tot / fps, float(span_sec[1]))

    samples: List[Dict[str, float]] = []
    face_detected = 0
    try:
        while t < t_end - 0.05:
            fi = min(tot - 1, int(round(t * fps)))
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, fr = cap.read()
            if not ok:
                break
            rec = models.measure(fr, max(0.001, t + 0.001), region=region, detect=True, identity=False)
            if rec.get("faceFound") and rec.get("landmarks") is not None:
                pts = rec["landmarks"]
                iod = float(np.linalg.norm(pts[263, :2] - pts[33, :2]))
                if iod >= 16.0:
                    mid_eye_x = 0.5 * (float(pts[33, 0]) + float(pts[263, 0]))
                    yaw_ratio = abs(float(pts[1, 0]) - mid_eye_x) / iod
                    if yaw_ratio < 0.22:
                        face_detected += 1
                        gray = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
                        # Kernel height scales with inter-ocular distance (~14% of IOD) to isolate thin frames
                        kh = max(5, int(round(iod * 0.16)) | 1)
                        kern = cv2.getStructuringElement(cv2.MORPH_RECT, (1, kh))
                        bh = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, kern).astype(np.float32)

                        fx0 = max(0, int(round(pts[151, 0] - 0.14 * iod)))
                        fx1 = min(W, int(round(pts[151, 0] + 0.14 * iod)))
                        fy0 = max(0, int(round(pts[151, 1] - 0.10 * iod)))
                        fy1 = min(H, int(round(pts[151, 1] + 0.10 * iod)))
                        skin_lum = float(np.median(gray[fy0:fy1, fx0:fx1])) if (fx1 > fx0 and fy1 > fy0) else 150.0

                        # Mid-nose bridge (lm 6, safely below eyebrows) + lower rim zones safely below smiling eye creases
                        s_bridge = _blackhat_score(bh, skin_lum, pts[6, 0], pts[6, 1], 0.08 * iod, 0.09 * iod)
                        s_lrim = _blackhat_score(bh, skin_lum, pts[145, 0], pts[145, 1] + 0.28 * iod, 0.15 * iod, 0.09 * iod)
                        s_rrim = _blackhat_score(bh, skin_lum, pts[374, 0], pts[374, 1] + 0.28 * iod, 0.15 * iod, 0.09 * iod)
                        vals = [v for v in (s_bridge, s_lrim, s_rrim) if np.isfinite(v)]
                        if vals:
                            rim_bh = float(np.mean(vals))
                            samples.append({
                                "t": round(t, 2),
                                "rimBlackHat": round(rim_bh, 4),
                                "bridgeBlackHat": round(s_bridge, 4) if np.isfinite(s_bridge) else 0.0,
                            })
            t += sample_step_sec
    finally:
        cap.release()
        models.close()

    rvals = [s["rimBlackHat"] for s in samples]
    bvals = [s["bridgeBlackHat"] for s in samples]
    if len(rvals) >= 4:
        med = float(np.median(rvals))
        p10 = float(np.percentile(rvals, 10))
        p90 = float(np.percentile(rvals, 90))
        span = p90 - p10
        bp10 = float(np.percentile(bvals, 10))
        bp90 = float(np.percentile(bvals, 90))
        bspan = bp90 - bp10
        # Calibrated separation: real flickering eyewear shows strong thin-stroke transitions across BOTH rims and nasal bridge,
        # preventing false triggers from smiling lower-eyelid creases on high-contrast whiteboards where nasal bridge stays bare.
        flicker_detected = bool(p90 >= 0.035 and span >= 0.025 and bp90 >= 0.045 and bspan >= 0.030)
    else:
        med = p10 = p90 = span = bp10 = bp90 = bspan = 0.0
        flicker_detected = False

    return {
        "video": str(video_path),
        "spanSec": list(span_sec),
        "frontalFacesMeasured": face_detected,
        "rimBlackHatMedian": round(med, 4),
        "rimBlackHatP10": round(p10, 4),
        "rimBlackHatP90": round(p90, 4),
        "rimBlackHatSpan": round(span, 4),
        "bridgeBlackHatP90": round(bp90, 4),
        "bridgeBlackHatSpan": round(bspan, 4),
        "accessoryFlickerDetected": flicker_detected,
        "passed": not flicker_detected,
        "samples": samples,
    }
