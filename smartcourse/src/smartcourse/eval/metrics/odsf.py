"""ODSF: Original Deck Style Fidelity via CIEDE2000 delta-E, SSIM, and safe zone."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np
from PIL import Image

from smartcourse.eval.metrics.common import clamp01
from smartcourse.eval.protocol import TurnExecutionArtifact


def rgb_to_cielab(rgb: Sequence[float]) -> np.ndarray:
    """Convert sRGB [0, 255] triplet to CIE L*a*b* (D65 white point)."""
    arr = np.asarray(rgb, dtype=np.float64) / 255.0
    linear = np.where(arr > 0.04045, ((arr + 0.055) / 1.055) ** 2.4, arr / 12.92)
    x = 0.4124564 * linear[0] + 0.3575761 * linear[1] + 0.1804375 * linear[2]
    y = 0.2126729 * linear[0] + 0.7151522 * linear[1] + 0.0721750 * linear[2]
    z = 0.0193339 * linear[0] + 0.1191920 * linear[1] + 0.9503041 * linear[2]
    xr, yr, zr = x / 0.95047, y / 1.0, z / 1.08883

    eps = 216.0 / 24389.0
    kappa = 24389.0 / 27.0

    def _f(t: float) -> float:
        return t ** (1.0 / 3.0) if t > eps else (kappa * t + 16.0) / 116.0

    fx, fy, fz = _f(xr), _f(yr), _f(zr)
    return np.array([116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz)], dtype=np.float64)


def delta_e_ciede2000(rgb1: Sequence[float], rgb2: Sequence[float]) -> float:
    """Compute CIEDE2000 perceptual color difference between two sRGB [0, 255] triplets."""
    L1, a1, b1 = rgb_to_cielab(rgb1)
    L2, a2, b2 = rgb_to_cielab(rgb2)

    C1, C2 = math.hypot(a1, b1), math.hypot(a2, b2)
    C_bar = 0.5 * (C1 + C2)
    C_bar7 = C_bar ** 7
    G = 0.5 * (1.0 - math.sqrt(C_bar7 / (C_bar7 + 25.0 ** 7)))

    ap1, ap2 = (1.0 + G) * a1, (1.0 + G) * a2
    Cp1, Cp2 = math.hypot(ap1, b1), math.hypot(ap2, b2)

    def _hp(ap: float, b: float) -> float:
        if abs(ap) < 1e-12 and abs(b) < 1e-12:
            return 0.0
        ang = math.degrees(math.atan2(b, ap))
        return ang + 360.0 if ang < 0.0 else ang

    hp1, hp2 = _hp(ap1, b1), _hp(ap2, b2)
    dLp, dCp = L2 - L1, Cp2 - Cp1
    if Cp1 * Cp2 == 0.0:
        dhp = 0.0
    elif abs(hp2 - hp1) <= 180.0:
        dhp = hp2 - hp1
    elif hp2 - hp1 > 180.0:
        dhp = hp2 - hp1 - 360.0
    else:
        dhp = hp2 - hp1 + 360.0
    dHp = 2.0 * math.sqrt(Cp1 * Cp2) * math.sin(math.radians(0.5 * dhp))

    Lp_bar, Cp_bar = 0.5 * (L1 + L2), 0.5 * (Cp1 + Cp2)
    if Cp1 * Cp2 == 0.0:
        hp_bar = hp1 + hp2
    elif abs(hp1 - hp2) <= 180.0:
        hp_bar = 0.5 * (hp1 + hp2)
    elif (hp1 + hp2) < 360.0:
        hp_bar = 0.5 * (hp1 + hp2 + 360.0)
    else:
        hp_bar = 0.5 * (hp1 + hp2 - 360.0)

    T = (
        1.0
        - 0.17 * math.cos(math.radians(hp_bar - 30.0))
        + 0.24 * math.cos(math.radians(2.0 * hp_bar))
        + 0.32 * math.cos(math.radians(3.0 * hp_bar + 6.0))
        - 0.20 * math.cos(math.radians(4.0 * hp_bar - 63.0))
    )
    dTheta = 30.0 * math.exp(-(((hp_bar - 275.0) / 25.0) ** 2))
    Cp_bar7 = Cp_bar ** 7
    RC = 2.0 * math.sqrt(Cp_bar7 / (Cp_bar7 + 25.0 ** 7))
    SL = 1.0 + (0.015 * ((Lp_bar - 50.0) ** 2)) / math.sqrt(20.0 + ((Lp_bar - 50.0) ** 2))
    SC = 1.0 + 0.045 * Cp_bar
    SH = 1.0 + 0.015 * Cp_bar * T
    RT = -math.sin(math.radians(2.0 * dTheta)) * RC

    val = (dLp / SL) ** 2 + (dCp / SC) ** 2 + (dHp / SH) ** 2 + RT * (dCp / SC) * (dHp / SH)
    return math.sqrt(max(0.0, val))


def compute_ssim(img_a_gray: np.ndarray, img_b_gray: np.ndarray) -> float:
    """Compute Wang et al. (2004) SSIM between two 2D arrays."""
    a = img_a_gray.astype(np.float64)
    b = img_b_gray.astype(np.float64)
    if a.shape != b.shape:
        b = cv2.resize(b, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_AREA)
    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2
    win, sigma = (11, 11), 1.5
    mu_a = cv2.GaussianBlur(a, win, sigma)
    mu_b = cv2.GaussianBlur(b, win, sigma)
    mu_a2, mu_b2, mu_ab = mu_a * mu_a, mu_b * mu_b, mu_a * mu_b
    sigma_a2 = cv2.GaussianBlur(a * a, win, sigma) - mu_a2
    sigma_b2 = cv2.GaussianBlur(b * b, win, sigma) - mu_b2
    sigma_ab = cv2.GaussianBlur(a * b, win, sigma) - mu_ab
    num = (2.0 * mu_ab + c1) * (2.0 * sigma_ab + c2)
    den = (mu_a2 + mu_b2 + c1) * (sigma_a2 + sigma_b2 + c2)
    return float(clamp01(float(np.mean(num / np.maximum(den, 1e-12)))))


def _crop_norm_rect(arr: np.ndarray, rect: Sequence[float]) -> np.ndarray:
    h, w = arr.shape[:2]
    x0 = int(max(0, min(w - 1, round(rect[0] * w))))
    y0 = int(max(0, min(h - 1, round(rect[1] * h))))
    x1 = int(max(x0 + 1, min(w, round((rect[0] + rect[2]) * w))))
    y1 = int(max(y0 + 1, min(h, round((rect[1] + rect[3]) * h))))
    return arr[y0:y1, x0:x1]


def compute_odsf(
    artifact: TurnExecutionArtifact,
    style_spec: dict[str, Any],
    *,
    reference_png_override: str | Path | None = None,
) -> dict[str, Any]:
    """Compute Original Deck Style Fidelity from rendered and reference slide PNGs."""
    ref_path = Path(reference_png_override) if reference_png_override else Path(artifact.reference_slide_png)
    frame_path = Path(artifact.rendered_frame_paths[-1]) if artifact.rendered_frame_paths else None
    header_rect = style_spec.get("header_rect", [0.0, 0.0, 1.0, 0.085])
    footer_rect = style_spec.get("footer_rect", [0.0, 0.93, 1.0, 0.07])
    safe_rect = style_spec.get("safe_rect", [0.04, 0.10, 0.92, 0.81])

    sx, sy, sw, sh = [float(v) for v in safe_rect]
    tol = 0.008
    boxes = artifact.visual_bboxes
    if boxes:
        violating = [
            eid
            for eid, b in boxes.items()
            if not (
                float(b[0]) >= sx - tol
                and float(b[1]) >= sy - tol
                and float(b[0]) + float(b[2]) <= sx + sw + tol
                and float(b[1]) + float(b[3]) <= sy + sh + tol
            )
        ]
        safe_compliance = (len(boxes) - len(violating)) / len(boxes)
    else:
        safe_compliance = 1.0
        violating = []

    if frame_path is None or not frame_path.is_file() or not ref_path.is_file():
        return {
            "score": round(0.20 * safe_compliance, 4),
            "bg_delta_e": None,
            "header_delta_e": None,
            "header_ssim": None,
            "footer_ssim": None,
            "structural_ssim": None,
            "color_score": 0.0,
            "safe_zone_compliance": round(safe_compliance, 4),
            "safe_zone_violations": violating,
            "status": "missing_rendered_or_reference_frame",
        }

    ref_rgb = np.array(Image.open(ref_path).convert("RGB"))
    frm_rgb = np.array(Image.open(frame_path).convert("RGB"))
    if frm_rgb.shape[:2] != ref_rgb.shape[:2]:
        frm_rgb = cv2.resize(frm_rgb, (ref_rgb.shape[1], ref_rgb.shape[0]), interpolation=cv2.INTER_AREA)

    bg_de = delta_e_ciede2000(
        np.median(_crop_norm_rect(ref_rgb, safe_rect).reshape(-1, 3), axis=0),
        np.median(_crop_norm_rect(frm_rgb, safe_rect).reshape(-1, 3), axis=0),
    )
    hdr_de = delta_e_ciede2000(
        np.median(_crop_norm_rect(ref_rgb, header_rect).reshape(-1, 3), axis=0),
        np.median(_crop_norm_rect(frm_rgb, header_rect).reshape(-1, 3), axis=0),
    )
    color_score = clamp01(0.65 * math.exp(-bg_de / 16.0) + 0.35 * math.exp(-hdr_de / 18.0))

    ref_gray = cv2.cvtColor(ref_rgb, cv2.COLOR_RGB2GRAY)
    frm_gray = cv2.cvtColor(frm_rgb, cv2.COLOR_RGB2GRAY)
    header_ssim = compute_ssim(_crop_norm_rect(ref_gray, header_rect), _crop_norm_rect(frm_gray, header_rect))
    footer_ssim = compute_ssim(_crop_norm_rect(ref_gray, footer_rect), _crop_norm_rect(frm_gray, footer_rect))
    structural_ssim = 0.5 * (header_ssim + footer_ssim)

    overall = clamp01(0.45 * color_score + 0.35 * structural_ssim + 0.20 * safe_compliance)
    return {
        "score": round(overall, 4),
        "bg_delta_e": round(bg_de, 3),
        "header_delta_e": round(hdr_de, 3),
        "header_ssim": round(header_ssim, 4),
        "footer_ssim": round(footer_ssim, 4),
        "structural_ssim": round(structural_ssim, 4),
        "color_score": round(color_score, 4),
        "safe_zone_compliance": round(safe_compliance, 4),
        "safe_zone_violations": violating,
        "status": "computed_from_pixels",
    }
