"""CMNC: Cross-Modal Numeric Consistency with per-card bbox OCR and adaptive binarization."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Sequence

import cv2
import numpy as np

from smartcourse.eval.metrics.common import clamp01, extract_numbers, num_matches
from smartcourse.eval.protocol import TurnExecutionArtifact, get_persistent_subprocess_env


def _crop_region(img: np.ndarray, rect: Sequence[float], inset_px: int = 8) -> np.ndarray:
    h, w = img.shape[:2]
    x0 = int(max(0, min(w - 1, round(rect[0] * w) + inset_px)))
    y0 = int(max(0, min(h - 1, round(rect[1] * h) + inset_px)))
    x1 = int(max(x0 + 1, min(w, round((rect[0] + rect[2]) * w) - inset_px)))
    y1 = int(max(y0 + 1, min(h, round((rect[1] + rect[3]) * h) - inset_px)))
    return img[y0:y1, x0:x1]


def _prepare_card_variants(crop_bgr: np.ndarray) -> list[np.ndarray]:
    """Upscale, normalize dark/light polarity, and produce gray + adaptive binary views."""
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    if float(np.median(gray)) < 115.0:
        gray = 255 - gray
    scale = 2.5 if crop_bgr.shape[1] < 1200 else 2.0
    up = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    adap = cv2.adaptiveThreshold(
        up,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        10,
    )
    pad = 24
    return [
        cv2.copyMakeBorder(up, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255),
        cv2.copyMakeBorder(adap, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255),
    ]


def _run_tsv_ocr(
    mat: np.ndarray,
    tmp_png: Path,
    env: dict[str, str],
    min_conf: float = 50.0,
) -> list[str]:
    cv2.imwrite(str(tmp_png), mat)
    try:
        proc = subprocess.run(
            ["tesseract", str(tmp_png), "stdout", "--oem", "3", "--psm", "6", "-l", "eng", "tsv"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=20,
            check=False,
        )
    finally:
        if tmp_png.exists():
            tmp_png.unlink()

    tokens: list[str] = []
    for line in proc.stdout.splitlines()[1:]:
        cols = line.split("\t")
        if len(cols) < 12:
            continue
        word = cols[11].strip()
        if not word:
            continue
        try:
            conf = float(cols[10])
        except ValueError:
            continue
        # Keep confident tokens, plus explicit key=val numeric expressions down to conf 35
        is_explicit_assign = bool(re.search(r"=\s*[+\-−–]?[0-9lI]", word))
        if conf >= min_conf or (is_explicit_assign and conf >= 35.0):
            tokens.append(word)
    return tokens


def default_tesseract_ocr(
    frame_path: str | Path,
    runtime_dir: str | Path | None = None,
    safe_rect: Sequence[float] | None = None,
    visual_bboxes: dict[str, Sequence[float]] | None = None,
    min_conf: float = 50.0,
) -> str:
    """Run per-card cropped Tesseract OCR with upscaling, adaptive thresholding, and TSV confidence filter."""
    img = cv2.imread(str(frame_path), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"Unable to read image for OCR: {frame_path}")

    env = get_persistent_subprocess_env(runtime_dir)
    rt_tmp = Path(env["TMPDIR"])

    crops: list[tuple[str, np.ndarray]] = []
    if visual_bboxes:
        for elem_id, box in sorted(visual_bboxes.items()):
            if len(box) == 4 and float(box[2]) > 0.02 and float(box[3]) > 0.02:
                crops.append((elem_id, _crop_region(img, box, inset_px=8)))
    if not crops:
        if safe_rect is not None:
            crops.append(("safe", _crop_region(img, safe_rect, inset_px=4)))
        else:
            crops.append(("full", img))

    collected_lines: list[str] = []
    stem = Path(frame_path).stem
    for c_idx, (cid, crop) in enumerate(crops):
        variants = _prepare_card_variants(crop)
        card_tokens: list[str] = []
        for v_idx, mat in enumerate(variants):
            tmp_png = rt_tmp / f"ocr_{stem}_{c_idx}_{v_idx}.png"
            card_tokens.extend(_run_tsv_ocr(mat, tmp_png, env, min_conf=min_conf))
        if card_tokens:
            collected_lines.append(" ".join(card_tokens))
    return "\n".join(collected_lines)


def _score_modality_numbers(
    expected_items: dict[str, float],
    observed_vals: list[float],
    allowed_context_vals: Sequence[float],
    tolerance: float,
) -> dict[str, Any]:
    if not expected_items:
        return {
            "matched_keys": [],
            "missing_keys": [],
            "recall": 1.0,
            "contradiction_count": 0,
            "contradictions": [],
            "observed_numbers": observed_vals,
        }

    matched: list[str] = []
    missing: list[str] = []
    for k, target in expected_items.items():
        if any(num_matches(target, cand, tolerance) for cand in observed_vals):
            matched.append(k)
        else:
            missing.append(k)

    allowed: list[float] = list(allowed_context_vals)
    for v in expected_items.values():
        allowed.append(v)
        if 0.0 <= abs(v) <= 1.0:
            allowed.append(v * 100.0)
        if abs(v) >= 1.0:
            allowed.append(v / 100.0)

    contradictions: list[float] = []
    for cand in observed_vals:
        if not any(num_matches(a, cand, tolerance) for a in allowed):
            contradictions.append(round(cand, 4))

    recall = len(matched) / len(expected_items)
    return {
        "matched_keys": matched,
        "missing_keys": missing,
        "recall": round(recall, 4),
        "contradiction_count": len(contradictions),
        "contradictions": contradictions[:12],
        "observed_numbers": [round(x, 4) for x in observed_vals[:40]],
    }


def compute_cmnc(
    artifact: TurnExecutionArtifact,
    expected_numbers: dict[str, float],
    *,
    allowed_context_numbers: Sequence[float] = (),
    tolerance: float = 0.02,
    ocr_fn: Callable[[str | Path], str] | None = None,
    asr_fn: Callable[[str | Path], str] | None = None,
    runtime_dir: str | Path | None = None,
    safe_rect: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Compute Cross-Modal Numeric Consistency across visual, subtitle, and spoken tracks."""
    if ocr_fn is not None:
        active_ocr = ocr_fn
        ocr_backend = "injected_ocr"
    else:
        active_ocr = lambda p: default_tesseract_ocr(
            p,
            runtime_dir=runtime_dir,
            safe_rect=safe_rect,
            visual_bboxes=artifact.visual_bboxes,
        )
        ocr_backend = "tesseract_per_card_tsv_cpu"

    visual_texts: list[str] = []
    for fp in artifact.rendered_frame_paths:
        if Path(fp).is_file():
            visual_texts.append(active_ocr(fp))
    visual_nums = extract_numbers("\n".join(visual_texts), normalize_chinese=False, ocr_cleanup=True)
    vis_report = _score_modality_numbers(expected_numbers, visual_nums, allowed_context_numbers, tolerance)

    sub_nums = extract_numbers(artifact.subtitle_text, normalize_chinese=False)
    sub_report = _score_modality_numbers(expected_numbers, sub_nums, allowed_context_numbers, tolerance)

    if asr_fn is not None and artifact.audio_path and Path(artifact.audio_path).is_file():
        spoken_raw = asr_fn(artifact.audio_path)
        audio_source = "asr_transcript"
    else:
        spoken_raw = artifact.spoken_text
        audio_source = "spoken_text_normalized"
    spk_nums = extract_numbers(spoken_raw, normalize_chinese=True)
    spk_report = _score_modality_numbers(expected_numbers, spk_nums, allowed_context_numbers, tolerance)

    vis_set = set(vis_report["matched_keys"])
    sub_set = set(sub_report["matched_keys"])
    spk_set = set(spk_report["matched_keys"])
    if expected_numbers:
        agreed = sorted(vis_set & sub_set & spk_set)
        agreement = len(agreed) / len(expected_numbers)
    else:
        agreed = []
        agreement = 1.0

    total_contradictions = (
        vis_report["contradiction_count"]
        + sub_report["contradiction_count"]
        + spk_report["contradiction_count"]
    )
    contradiction_penalty = min(0.30, 0.06 * total_contradictions)

    raw_score = (
        0.45 * vis_report["recall"]
        + 0.20 * sub_report["recall"]
        + 0.15 * spk_report["recall"]
        + 0.20 * agreement
    )
    overall = clamp01(raw_score - contradiction_penalty)

    return {
        "score": round(overall, 4),
        "visual_acc": vis_report["recall"],
        "subtitle_acc": sub_report["recall"],
        "spoken_acc": spk_report["recall"],
        "cross_modal_agreement": round(agreement, 4),
        "agreed_keys": agreed,
        "contradiction_count": total_contradictions,
        "contradiction_penalty": round(contradiction_penalty, 4),
        "ocr_backend": ocr_backend,
        "audio_source": audio_source,
        "has_rendered_frames": bool(visual_texts),
        "visual": vis_report,
        "subtitle": sub_report,
        "spoken": spk_report,
    }
