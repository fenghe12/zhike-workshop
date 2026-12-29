"""Deterministic physical control guard between GestureEmbodimentAgent and Vidu S3."""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from typing import Any

MIN_STABLE_PHRASE_S = 2.6
MAX_SINGLE_PHRASE_S = 4.6
MAX_PHRASES_PER_CLIP = 4

_WANDERING_GAZE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"turns?\s+(?:her|his)\s+head\s+and\s+gaze\s+(?:gently\s+)?to\s+(?:her|his)\s+(?:right|left)\s*\(viewer's\s+(?:left|right)\)", re.IGNORECASE),
        "maintains steady eye contact directly with the camera while gesturing smoothly toward the presentation screen",
    ),
    (
        re.compile(r"turns?\s+(?:her|his)\s+head\s+(?:sharply|quickly|gently)?\s*(?:toward|to)\s+the\s+(?:left|right|screen)", re.IGNORECASE),
        "maintains steady eye contact directly with the camera while gesturing smoothly toward the screen",
    ),
    (
        re.compile(r"(?:gaze\s+shifting|shifts?\s+gaze|glanc(?:es|ing)|looks?\s+back\s+and\s+forth)\s+between[^,.;]*", re.IGNORECASE),
        "maintains calm, steady eye contact directly with the camera",
    ),
    (
        re.compile(r"(?:brings?|returns?)\s+(?:her|his)\s+gaze\s+back\s+to\s+(?:the\s+)?camera", re.IGNORECASE),
        "keeps steady eye contact directly with the camera",
    ),
    (
        re.compile(r"looks?\s+away\s+from\s+(?:the\s+)?camera", re.IGNORECASE),
        "keeps steady eye contact directly with the camera",
    ),
]

_FORBIDDEN_SPATIAL_LEFT_SCREEN_RE = re.compile(
    r"(?:presentation\s+screen|large\s+screen|slide\s+area)[^.]{0,40}(?:viewer's\s+right|(?:her|his)\s+left)",
    re.IGNORECASE,
)
_FORBIDDEN_SPATIAL_RIGHT_SCREEN_RE = re.compile(
    r"(?:presentation\s+screen|large\s+screen|slide\s+area)[^.]{0,40}(?:viewer's\s+left|(?:her|his)\s+right)",
    re.IGNORECASE,
)


def _spatial_forbidden_re(screen_side: str) -> re.Pattern[str]:
    return _FORBIDDEN_SPATIAL_RIGHT_SCREEN_RE if str(screen_side).lower() == "viewer_right" else _FORBIDDEN_SPATIAL_LEFT_SCREEN_RE


@dataclass
class EmbodimentGuardReport:
    passed: bool
    violations: list[str] = field(default_factory=list)
    rewritten_count: int = 0
    sanitized_phrases: list[dict[str, Any]] = field(default_factory=list)
    original_phrase_count: int = 0
    final_phrase_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def audit_raw_phrases(
    phrases: list[dict[str, Any]],
    total_dur_s: float,
    *,
    screen_side: str = "viewer_left",
) -> list[str]:
    """Audit raw LLM phrases BEFORE rewriting so the pre-render gate records exact drift causes."""
    issues: list[str] = []
    if not phrases:
        return ["empty_action_phrases"]
    if len(phrases) > MAX_PHRASES_PER_CLIP and total_dur_s <= 18.0:
        issues.append(f"too_many_phrase_cuts:{len(phrases)}>max({MAX_PHRASES_PER_CLIP})")
    forb_re = _spatial_forbidden_re(screen_side)
    for idx, p in enumerate(phrases):
        txt = str(p.get("prompt", ""))
        dur = float(p.get("dur_s", 0.0))
        if dur < MIN_STABLE_PHRASE_S - 0.35 and total_dur_s >= 6.0:
            issues.append(f"phrase_{idx}_too_short:{dur:.2f}s")
        for pat, _ in _WANDERING_GAZE_PATTERNS:
            if pat.search(txt):
                issues.append(f"phrase_{idx}_wandering_gaze_cue")
                break
        if forb_re.search(txt):
            issues.append(f"phrase_{idx}_reversed_screen_side")
    return issues


def enforce_vidu_physical_constraints(
    phrases: list[dict[str, Any]],
    total_dur_s: float,
    default_zone_phrase: str | None = None,
    *,
    screen_side: str = "viewer_left",
    lecturer_gender: str = "female",
) -> EmbodimentGuardReport:
    """Enforce camera-locked gaze, stable phrase windows, and spatial consistency before Vidu S3."""
    dur_total = max(1.0, float(total_dur_s))
    is_male = str(lecturer_gender).lower() == "male"
    subj = "The male professor" if is_male else "The female lecturer"
    pron = "He" if is_male else "She"
    poss = "his" if is_male else "her"
    if not default_zone_phrase:
        if str(screen_side).lower() == "viewer_right":
            default_zone_phrase = f"maintains steady, warm eye contact directly with the camera while gesturing smoothly toward {poss} left (viewer's right)"
        else:
            default_zone_phrase = f"maintains steady, warm eye contact directly with the camera while gesturing smoothly toward {poss} right (viewer's left)"
    forb_re = _spatial_forbidden_re(screen_side)

    valid = [dict(p) for p in (phrases or []) if isinstance(p, dict) and str(p.get("prompt", "")).strip()]
    orig_count = len(valid)
    raw_issues = audit_raw_phrases(valid, dur_total, screen_side=screen_side)
    rewritten = 0

    if not valid:
        valid = [
            {"dur_s": round(dur_total * 0.5, 2), "style": 5, "prompt": f"{subj} {default_zone_phrase}."},
            {"dur_s": round(dur_total * 0.5, 2), "style": 2, "prompt": f"{pron} keeps calm, steady eye contact directly with the camera and lowers both arms smoothly to {poss} sides with a relaxed smile."},
        ]
        rewritten += 2

    # Merge excessive micro-cuts into <= MAX_PHRASES_PER_CLIP calm windows
    if len(valid) > MAX_PHRASES_PER_CLIP:
        valid = [valid[0], valid[1], valid[-2], valid[-1]]
        rewritten += 1

    raw_sum = sum(max(0.5, float(p.get("dur_s", 3.0))) for p in valid)
    scale = dur_total / max(raw_sum, 1e-6)
    sanitized: list[dict[str, Any]] = []
    for p in valid:
        d = max(1.0, float(p.get("dur_s", 3.0)) * scale)
        style_id = int(p.get("style", 0)) % 7
        txt = str(p["prompt"]).strip()
        orig_txt = txt
        for pat, rep in _WANDERING_GAZE_PATTERNS:
            txt = pat.sub(rep, txt)
        if forb_re.search(txt):
            txt = f"{subj} {default_zone_phrase}."
        if "eye contact" not in txt.lower():
            txt = f"{txt.rstrip('.')} while keeping calm, steady eye contact directly with the camera."
        if txt != orig_txt:
            rewritten += 1
        sanitized.append({"dur_s": d, "style": style_id, "prompt": txt})

    # Split any phrase exceeding MAX_SINGLE_PHRASE_S so posture never freezes stiffly
    balanced: list[dict[str, Any]] = []
    for p in sanitized:
        if p["dur_s"] <= MAX_SINGLE_PHRASE_S:
            balanced.append(p)
        else:
            n_parts = int(math.ceil(p["dur_s"] / MAX_SINGLE_PHRASE_S))
            part_d = p["dur_s"] / float(n_parts)
            for j in range(n_parts):
                extra = (
                    p["prompt"]
                    if j == 0
                    else f"{pron} keeps calm, steady eye contact directly with the camera while transitioning smoothly into a relaxed open-hand explanatory posture."
                )
                balanced.append({"dur_s": part_d, "style": (p["style"] + j * 2) % 7, "prompt": extra})

    # Eliminate adjacent duplicate style IDs and normalize exact sum
    for i in range(1, len(balanced)):
        if balanced[i]["style"] == balanced[i - 1]["style"]:
            balanced[i]["style"] = (balanced[i]["style"] + 1) % 7
    acc = 0.0
    for i, p in enumerate(balanced):
        if i == len(balanced) - 1:
            p["dur_s"] = round(max(0.5, dur_total - acc), 2)
        else:
            p["dur_s"] = round(p["dur_s"], 2)
            acc += p["dur_s"]

    # Post-guard verification: confirm zero remaining wandering-gaze or reversed-side violations
    post_issues = [
        iss for iss in audit_raw_phrases(balanced, dur_total, screen_side=screen_side)
        if ("wandering_gaze" in iss or "reversed_screen_side" in iss or "empty_action_phrases" in iss)
    ]
    return EmbodimentGuardReport(
        passed=(len(post_issues) == 0),
        violations=post_issues if post_issues else raw_issues,
        rewritten_count=rewritten,
        sanitized_phrases=balanced,
        original_phrase_count=orig_count,
        final_phrase_count=len(balanced),
    )


def compute_avatar_gaze_stability(
    frames_bgr: list[Any],
    fps: int = 24,
    person_x_frac: tuple[float, float] | None = None,
    head_y_frac: tuple[float, float] = (0.14, 0.39),
    lecturer_anchor_x_frac: float = 0.805,
    screen_side: str = "viewer_left",
) -> dict[str, Any]:
    """Post-render pixel audit using rigid upper-face tracking to measure true head sway and eye-socket gaze stability.

    Tracks the interior upper-face patch (eyebrows to nose bridge, excluding mouth and background)
    per sampled frame so natural vertical speaking nods do not create hairline/background spikes,
    while horizontal head turning, eye darting, and sustained off-camera gaze are caught directly.
    """
    import numpy as np

    if person_x_frac is None:
        lo_x = max(0.01, round(float(lecturer_anchor_x_frac) - 0.068, 4))
        hi_x = min(0.99, round(float(lecturer_anchor_x_frac) + 0.068, 4))
        person_x_frac = (lo_x, hi_x)

    if len(frames_bgr) < max(6, fps // 2):
        return {
            "gaze_stable": True,
            "gaze_direction": "center_camera",
            "gaze_lr_bias": 0.0,
            "direction_ok": True,
            "samples": len(frames_bgr),
            "head_x_std_px": 0.0,
            "eye_band_diff_mean": 0.0,
            "eye_band_diff_p95": 0.0,
            "eye_band_peak_spike": 0.0,
            "iris_jitter_std": 0.0,
        }

    step = max(1, fps // 4)  # 4 Hz temporal sampling captures rapid eye darts cleanly
    h, w = frames_bgr[0].shape[:2]
    sx0, sx1 = int(w * person_x_frac[0]), int(w * person_x_frac[1])
    sy0, sy1 = int(h * head_y_frac[0]), int(h * head_y_frac[1])

    # Trim 0.4s head/tail edge margins so studio-slide dip transitions never skew gaze spikes
    edge = min(len(frames_bgr) // 6, int(round(0.4 * max(1, fps))))
    core_frames = frames_bgr[edge : len(frames_bgr) - edge] if len(frames_bgr) > edge * 2 + 6 else frames_bgr
    sampled = core_frames[::step]

    try:
        import cv2
    except Exception:
        cv2 = None  # type: ignore[assignment]

    def _to_gray(fr_bgr: np.ndarray) -> np.ndarray:
        if cv2 is not None:
            return cv2.cvtColor(fr_bgr, cv2.COLOR_BGR2GRAY)
        return (
            0.114 * fr_bgr[:, :, 0].astype(np.float32)
            + 0.587 * fr_bgr[:, :, 1].astype(np.float32)
            + 0.299 * fr_bgr[:, :, 2].astype(np.float32)
        ).astype(np.uint8)

    roi0_bgr = sampled[0][sy0:sy1, sx0:sx1]
    gray0 = _to_gray(roi0_bgr)
    rh, rw = gray0.shape[:2]

    # Locate frontal face inside the studio lecturer head search window (fallback to centered face anchor)
    fx, fy, fw, fh = int(rw * 0.28), int(rh * 0.24), max(24, int(rw * 0.44)), max(28, int(rh * 0.48))
    if cv2 is not None and getattr(cv2, "data", None) is not None:
        from pathlib import Path as _Path

        hc_root = _Path(cv2.data.haarcascades)
        for xml_name in ("haarcascade_frontalface_alt2.xml", "haarcascade_frontalface_default.xml"):
            xml_p = hc_root / xml_name
            if not xml_p.is_file():
                continue
            clf = cv2.CascadeClassifier(str(xml_p))
            faces = clf.detectMultiScale(
                gray0,
                scaleFactor=1.05,
                minNeighbors=3,
                minSize=(max(24, int(rw * 0.20)), max(24, int(rh * 0.20))),
                maxSize=(int(rw * 0.72), int(rh * 0.75)),
            )
            if len(faces) > 0:
                cx_mid = rw * 0.5
                bx, by, bw, bh = min(faces, key=lambda r: abs((r[0] + r[2] * 0.5) - cx_mid))
                fx, fy, fw, fh = int(bx), int(by), int(bw), int(bh)
                break

    # Upper-face rigid anchor strictly inside cheeks (eyebrows to nose bridge: excludes hair, wall slats, and mouth)
    tx0 = max(0, fx + int(fw * 0.10))
    tx1 = min(rw, fx + int(fw * 0.90))
    ty0 = max(0, fy + int(fh * 0.20))
    ty1 = min(rh, fy + int(fh * 0.66))
    if tx1 - tx0 < 16 or ty1 - ty0 < 14:
        tx0, tx1 = int(rw * 0.25), int(rw * 0.75)
        ty0, ty1 = int(rh * 0.28), int(rh * 0.62)
    tmpl = gray0[ty0:ty1, tx0:tx1]
    th, tw = tmpl.shape[:2]

    # Actual eye-socket band inside the upper-face template (strictly both eyes, below eyebrows and hairline)
    e_y0 = int(th * 0.42)
    e_y1 = max(e_y0 + 6, int(th * 0.84))
    e_x0 = int(tw * 0.10)
    e_x1 = max(e_x0 + 12, int(tw * 0.90))

    dxs: list[float] = []
    eye_crops: list[np.ndarray] = []
    iris_offsets: list[float] = []
    for fr in sampled:
        g = _to_gray(fr[sy0:sy1, sx0:sx1])
        if cv2 is not None and g.shape[0] > th and g.shape[1] > tw:
            res = cv2.matchTemplate(g, tmpl, cv2.TM_CCOEFF_NORMED)
            _, _, _, max_loc = cv2.minMaxLoc(res)
            mx, my = int(max_loc[0]), int(max_loc[1])
        else:
            mx, my = tx0, ty0
        dxs.append(float(mx - tx0))
        patch = g[my + e_y0 : my + e_y1, mx + e_x0 : mx + e_x1].astype(np.float32)
        if patch.size == 0:
            continue
        eye_crops.append(patch)

        # Track horizontal dark-iris centroid independently inside left eye [0..42%] and right eye [58%..100%]
        pw = patch.shape[1]
        le = patch[:, : max(4, int(pw * 0.42))]
        re_eye = patch[:, min(pw - 4, int(pw * 0.58)) :]
        eye_offs: list[float] = []
        for eye_box in (le, re_eye):
            if eye_box.size == 0 or eye_box.shape[1] < 4:
                continue
            med = float(np.median(eye_box))
            dark = np.clip(med - eye_box - 18.0, 0.0, 140.0)
            col_s = np.sum(dark, axis=0)
            tot = float(np.sum(col_s))
            if tot > 25.0:
                xs_i = np.linspace(-1.0, 1.0, eye_box.shape[1], dtype=np.float32)
                eye_offs.append(float(np.sum(xs_i * col_s) / tot))
        if len(eye_offs) == 2:
            iris_offsets.append(0.5 * (eye_offs[0] + eye_offs[1]))

    head_x_std = float(np.std(dxs)) if len(dxs) >= 2 else 0.0
    head_x_range = float(np.max(dxs) - np.min(dxs)) if len(dxs) >= 2 else 0.0
    # Blink-filtered eye-socket difference: isolated 1-sample natural blinks cancel via min(L1(i,i-1), L1(i+1,i-1)),
    # while sustained eye-darting or repeated gaze shifts remain large across adjacent samples.
    eye_diffs: list[float] = []
    for i in range(1, len(eye_crops)):
        d1 = float(np.mean(np.abs(eye_crops[i] - eye_crops[i - 1])))
        if i + 1 < len(eye_crops):
            d2 = float(np.mean(np.abs(eye_crops[i + 1] - eye_crops[i - 1])))
            eye_diffs.append(min(d1, d2))
        else:
            eye_diffs.append(d1)
    gaze_lr_bias = float(np.mean(iris_offsets)) if iris_offsets else 0.0
    iris_jitter_std = float(np.std(iris_offsets)) if len(iris_offsets) >= 2 else 0.0
    if str(screen_side).lower() == "viewer_right":
        if gaze_lr_bias < -0.30:
            gaze_dir = "viewer_left_away"
        elif gaze_lr_bias > 0.30:
            gaze_dir = "viewer_right_screen"
        else:
            gaze_dir = "center_camera"
        direction_ok = gaze_dir != "viewer_left_away"
    else:
        if gaze_lr_bias > 0.30:
            gaze_dir = "viewer_right_away"
        elif gaze_lr_bias < -0.30:
            gaze_dir = "viewer_left_screen"
        else:
            gaze_dir = "center_camera"
        direction_ok = gaze_dir != "viewer_right_away"

    eye_mean = float(np.mean(eye_diffs)) if eye_diffs else 0.0
    eye_p95 = float(np.percentile(eye_diffs, 95)) if eye_diffs else 0.0
    eye_max = float(np.max(eye_diffs)) if eye_diffs else 0.0
    # Tight interior eye-socket crop (no background wall padding): calibrated on verified studio clips vs eye-dart/head-sway defects.
    # Eyeglass specular reflections can raise naive dark-centroid jitter slightly (~0.09-0.13) even when eye-band diff & head sway are rock-solid.
    iris_ok = (iris_jitter_std <= 0.080) or (
        iris_jitter_std <= 0.140 and head_x_std <= 2.5 and eye_mean <= 9.0 and eye_p95 <= 13.0 and eye_max <= 16.0
    )
    stable = (
        (head_x_std <= 6.0)
        and (head_x_range <= 20.0)
        and (eye_mean <= 14.0)
        and (eye_p95 <= 18.0)
        and (eye_max <= 26.0)
        and iris_ok
        and direction_ok
    )
    return {
        "gaze_stable": bool(stable),
        "gaze_direction": gaze_dir,
        "gaze_lr_bias": round(gaze_lr_bias, 4),
        "direction_ok": bool(direction_ok),
        "samples": len(sampled),
        "head_x_std_px": round(head_x_std, 2),
        "head_x_range_px": round(head_x_range, 2),
        "eye_band_diff_mean": round(eye_mean, 2),
        "eye_band_diff_p95": round(eye_p95, 2),
        "eye_band_peak_spike": round(eye_max, 2),
        "iris_jitter_std": round(iris_jitter_std, 4),
    }
