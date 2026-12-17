"""Live Fingertip-Synced Board Annotation Layer (Zero-GPU Courseware Overlay).

Tracks lecturer pointing extension toward the smart screen from foreground frames
(or accepts explicit spoken-cue timings) and renders progressive hand-drawn red
circles, underlines, curved arrows, highlighter sweeps, and a soft glowing laser
pointer directly onto the 1080p courseware layer before stage composition.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np


def _ease_out_cubic(u: float) -> float:
    u = max(0.0, min(1.0, float(u)))
    return 1.0 - (1.0 - u) ** 3


def _quintic_ease(u: float) -> float:
    u = max(0.0, min(1.0, float(u)))
    return u * u * u * (u * (u * 6.0 - 15.0) + 10.0)


def extract_pointing_signal_from_avatar(avatar_video: Path, fps: float = 30.0) -> Dict[str, Any]:
    """Detect lecturer arm extension toward the left screen directly from raw avatar frames.

    Returns per-frame normalized pointing strength in [0, 1] and normalized fingertip (x, y)
    inside the raw portrait frame (pure CPU, no GPU required).
    """
    cap = cv2.VideoCapture(str(avatar_video))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open avatar video: {avatar_video}")
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    y0, y1 = int(h * 0.22), int(h * 0.58)

    # Estimate studio cyclorama background from first frame border strips
    ok, first = cap.read()
    if not ok:
        raise RuntimeError(f"Empty avatar video: {avatar_video}")
    border = np.concatenate([first[:32, :].reshape(-1, 3), first[:, :28].reshape(-1, 3)], axis=0)
    bg_med = np.median(border.astype(np.float32), axis=0)
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    min_xs: List[float] = []
    tip_ys: List[float] = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        band = frame[y0:y1, :].astype(np.float32)
        dist = np.linalg.norm(band - bg_med[None, None, :], axis=2)
        mask = (dist > 26.0).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        ys, xs = np.where(mask > 0)
        if len(xs) > 40:
            # Leftmost 2nd-percentile foreground pixel tracks the pointing fingertips reliably
            lx = float(np.percentile(xs, 1.5))
            near = ys[xs <= lx + 14.0]
            ly = float(np.median(near)) + y0 if len(near) else float(np.median(ys)) + y0
            min_xs.append(lx / max(1.0, float(w)))
            tip_ys.append(ly / max(1.0, float(h)))
        else:
            min_xs.append(0.35)
            tip_ys.append(0.45)
    cap.release()

    arr_x = np.array(min_xs, dtype=np.float32)
    arr_y = np.array(tip_ys, dtype=np.float32)
    # Neutral resting silhouette left edge is ~75th percentile of min_x (further right = resting)
    rest_x = float(np.percentile(arr_x, 75))
    ext_x = float(np.percentile(arr_x, 5))
    span = max(0.06, rest_x - ext_x)
    raw_sig = np.clip((rest_x - arr_x) / span, 0.0, 1.0)
    # Temporal Gaussian smoothing (sigma=3 frames) for jitter-free activation
    k = 13
    gx = np.arange(k) - k // 2
    ker = np.exp(-0.5 * (gx / 3.0) ** 2)
    ker /= ker.sum()
    sig = np.convolve(np.pad(raw_sig, k // 2, mode="edge"), ker, mode="valid").astype(np.float32)
    smooth_y = np.convolve(np.pad(arr_y, k // 2, mode="edge"), ker, mode="valid").astype(np.float32)

    active_intervals: List[Tuple[float, float]] = []
    in_seg = False
    seg_s = 0
    for i, v in enumerate(sig):
        if not in_seg and v >= 0.42:
            in_seg = True
            seg_s = i
        elif in_seg and v < 0.30:
            if i - seg_s >= 10:
                active_intervals.append((round(seg_s / fps, 2), round(i / fps, 2)))
            in_seg = False
    if in_seg and len(sig) - seg_s >= 10:
        active_intervals.append((round(seg_s / fps, 2), round(len(sig) / fps, 2)))

    return {
        "fps": fps,
        "frames": int(len(sig)),
        "rest_x": round(rest_x, 4),
        "ext_x": round(ext_x, 4),
        "pointing_intervals_sec": active_intervals,
        "signal": sig,
        "tip_y": smooth_y,
    }


def _hand_drawn_oval_pts(cx: float, cy: float, rx: float, ry: float, n: int = 96, seed: int = 7) -> np.ndarray:
    """Organic hand-drawn closed-plus-overshoot ellipse (like teacher red marker)."""
    ts = np.linspace(-0.35, 2.0 * math.pi + 0.25, n)
    pts = []
    for i, a in enumerate(ts):
        # Subtle harmonic organic hand wobble
        wob_r = 1.0 + 0.032 * math.sin(2.0 * a + seed) + 0.018 * math.cos(3.0 * a - seed * 0.5)
        # Slight spiral overshoot at end like real chalk/pen stroke
        spiral = 1.0 + 0.028 * (i / max(1, n - 1) - 0.5)
        x = cx + rx * wob_r * spiral * math.cos(a)
        y = cy + ry * wob_r * spiral * math.sin(a)
        pts.append((x, y))
    return np.array(pts, dtype=np.float32)


def _hand_drawn_underline_pts(x0: float, y0: float, x1: float, y1: float, n: int = 64, double: bool = True) -> List[np.ndarray]:
    ts = np.linspace(0.0, 1.0, n)
    line1 = np.stack([
        x0 + (x1 - x0) * ts,
        y0 + (y1 - y0) * ts + 3.5 * np.sin(math.pi * ts) + 1.4 * np.sin(5.0 * math.pi * ts),
    ], axis=1).astype(np.float32)
    if not double:
        return [line1]
    line2 = np.stack([
        x0 + 14.0 + (x1 - x0 - 24.0) * ts,
        y0 + 11.0 + (y1 - y0) * ts + 2.5 * np.sin(math.pi * ts + 0.4),
    ], axis=1).astype(np.float32)
    return [line1, line2]


def _curved_arrow_pts(p0: Tuple[float, float], pc: Tuple[float, float], p1: Tuple[float, float], n: int = 60) -> np.ndarray:
    ts = np.linspace(0.0, 1.0, n)
    x = (1 - ts) ** 2 * p0[0] + 2 * (1 - ts) * ts * pc[0] + ts ** 2 * p1[0]
    y = (1 - ts) ** 2 * p0[1] + 2 * (1 - ts) * ts * pc[1] + ts ** 2 * p1[1]
    return np.stack([x, y], axis=1).astype(np.float32)


def _draw_polyline_progressive(
    overlay_bgr: np.ndarray,
    overlay_a: np.ndarray,
    pts: np.ndarray,
    progress: float,
    color_bgr: Tuple[int, int, int],
    thickness: int = 7,
    alpha: float = 0.92,
    arrowhead: bool = False,
) -> Optional[Tuple[float, float]]:
    """Draw progressive anti-aliased stroke and return current pen tip position."""
    if progress <= 0.001 or len(pts) < 2:
        return None
    p = min(1.0, progress)
    f_idx = p * (len(pts) - 1)
    k = int(math.floor(f_idx))
    frac = f_idx - k
    sub = pts[: max(2, k + 1)].copy()
    if k + 1 < len(pts) and frac > 1e-4:
        tip = pts[k] * (1.0 - frac) + pts[k + 1] * frac
        sub = np.vstack([sub, tip[None, :]])
    else:
        tip = sub[-1]

    ip = np.round(sub).astype(np.int32).reshape(-1, 1, 2)
    mask = np.zeros(overlay_a.shape, dtype=np.uint8)
    cv2.polylines(mask, [ip], False, 255, thickness=thickness, lineType=cv2.LINE_AA)
    if arrowhead and p >= 0.85 and len(sub) >= 3:
        tail = sub[-3]
        head = sub[-1]
        vx, vy = float(head[0] - tail[0]), float(head[1] - tail[1])
        norm = math.hypot(vx, vy) + 1e-6
        ux, uy = vx / norm, vy / norm
        px, py = -uy, ux
        alen = 22.0
        awid = 12.0
        b1 = (int(round(head[0] - ux * alen + px * awid)), int(round(head[1] - uy * alen + py * awid)))
        b2 = (int(round(head[0] - ux * alen - px * awid)), int(round(head[1] - uy * alen - py * awid)))
        hpt = (int(round(head[0])), int(round(head[1])))
        cv2.line(mask, b1, hpt, 255, thickness=thickness, lineType=cv2.LINE_AA)
        cv2.line(mask, b2, hpt, 255, thickness=thickness, lineType=cv2.LINE_AA)

    m_f = (mask.astype(np.float32) / 255.0) * alpha
    # Composite onto RGBA overlay
    inv = 1.0 - m_f
    for c in range(3):
        overlay_bgr[:, :, c] = overlay_bgr[:, :, c] * inv + color_bgr[c] * m_f
    overlay_a[:, :] = np.clip(overlay_a + m_f * (1.0 - overlay_a), 0.0, 1.0)
    return (float(tip[0]), float(tip[1]))


def _draw_highlighter_sweep(
    frame_bgr: np.ndarray,
    x0: int, y0: int, x1: int, y1: int,
    progress: float,
    color_bgr: Tuple[int, int, int] = (40, 215, 255),
    opacity: float = 0.30,
) -> Optional[Tuple[float, float]]:
    if progress <= 0.001:
        return None
    cur_x1 = int(round(x0 + (x1 - x0) * min(1.0, progress)))
    if cur_x1 <= x0 + 2:
        return (float(x0), 0.5 * (y0 + y1))
    roi = frame_bgr[y0:y1, x0:cur_x1].astype(np.float32)
    col = np.array(color_bgr, dtype=np.float32).reshape(1, 1, 3)
    # Multiply-tinted translucent marker highlight keeps dark text super legible
    blended = roi * (1.0 - opacity) + np.minimum(roi, col * 1.05) * opacity + col * (opacity * 0.25)
    frame_bgr[y0:y1, x0:cur_x1] = np.clip(blended, 0.0, 255.0).astype(np.uint8)
    return (float(cur_x1), 0.5 * (y0 + y1))


def _draw_laser_dot(frame_bgr: np.ndarray, x: float, y: float, intensity: float = 1.0, trail: Sequence[Tuple[float, float]] = ()) -> None:
    if intensity <= 0.02:
        return
    H, W = frame_bgr.shape[:2]
    # Subtle laser trailing tail
    for idx, (tx, ty) in enumerate(trail):
        frac = (idx + 1) / max(1, len(trail) + 1)
        r = max(3, int(round(8 * frac)))
        a = 0.22 * frac * intensity
        ix, iy = int(round(tx)), int(round(ty))
        x0, x1 = max(0, ix - r - 2), min(W, ix + r + 3)
        y0, y1 = max(0, iy - r - 2), min(H, iy + r + 3)
        if x1 <= x0 or y1 <= y0:
            continue
        yy, xx = np.mgrid[y0:y1, x0:x1]
        d2 = ((xx - tx) ** 2 + (yy - ty) ** 2) / max(1.0, float(r * r))
        g = np.exp(-2.2 * d2).astype(np.float32) * a
        roi = frame_bgr[y0:y1, x0:x1].astype(np.float32)
        col = np.array([50.0, 65.0, 255.0], dtype=np.float32).reshape(1, 1, 3)
        frame_bgr[y0:y1, x0:x1] = np.clip(roi * (1.0 - g[:, :, None]) + col * g[:, :, None], 0.0, 255.0).astype(np.uint8)

    # Bright laser core + warm crimson halo
    rad = 26
    ix, iy = int(round(x)), int(round(y))
    x0, x1 = max(0, ix - rad), min(W, ix + rad + 1)
    y0, y1 = max(0, iy - rad), min(H, iy + rad + 1)
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    dist = np.sqrt((xx - x) ** 2 + (yy - y) ** 2)
    halo = np.exp(-0.5 * (dist / 10.5) ** 2).astype(np.float32) * 0.72 * intensity
    core = np.exp(-0.5 * (dist / 4.2) ** 2).astype(np.float32) * 0.96 * intensity
    roi = frame_bgr[y0:y1, x0:x1].astype(np.float32)
    red_halo = np.array([40.0, 48.0, 255.0], dtype=np.float32).reshape(1, 1, 3)
    white_core = np.array([235.0, 240.0, 255.0], dtype=np.float32).reshape(1, 1, 3)
    out = roi * (1.0 - halo[:, :, None]) + red_halo * halo[:, :, None]
    out = out * (1.0 - core[:, :, None]) + white_core * core[:, :, None]
    frame_bgr[y0:y1, x0:x1] = np.clip(out, 0.0, 255.0).astype(np.uint8)


def render_annotated_courseware(
    courseware_mp4: Path,
    out_mp4: Path,
    cues: List[Dict[str, Any]],
    *,
    pointing_signal: Optional[np.ndarray] = None,
    ffmpeg_bin: str = "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2",
) -> Dict[str, Any]:
    """Render progressive hand-drawn whiteboard annotations + laser pointer onto 1080p courseware."""
    cap = cv2.VideoCapture(str(courseware_mp4))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open courseware: {courseware_mp4}")
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [
            ffmpeg_bin, "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", f"{fps:.3f}", "-i", "-",
            "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p",
            str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )

    # Pre-build organic point paths for every cue so strokes never jitter between frames
    prepared = []
    for idx, c in enumerate(cues):
        item = dict(c)
        kind = c["kind"]
        if kind == "oval":
            item["pts"] = _hand_drawn_oval_pts(c["cx"], c["cy"], c["rx"], c["ry"], seed=7 + idx * 5)
        elif kind == "underline":
            item["lines"] = _hand_drawn_underline_pts(c["x0"], c["y0"], c["x1"], c["y1"], double=c.get("double", True))
        elif kind == "arrow":
            item["pts"] = _curved_arrow_pts(tuple(c["p0"]), tuple(c["pc"]), tuple(c["p1"]))
        elif kind == "path":
            # Smooth polyline tracing a real curve (e.g., loss parabola or regression line)
            raw_pts = np.array(c["points"], dtype=np.float32)
            dense = []
            for a, b in zip(raw_pts[:-1], raw_pts[1:]):
                for s in np.linspace(0.0, 1.0, 20, endpoint=False):
                    dense.append(a * (1.0 - s) + b * s)
            dense.append(raw_pts[-1])
            item["pts"] = np.array(dense, dtype=np.float32)
        prepared.append(item)

    laser_trail: List[Tuple[float, float]] = []
    frame_idx = 0
    annotated_frames = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        t = frame_idx / fps
        pt_boost = 1.0
        if pointing_signal is not None and frame_idx < len(pointing_signal):
            # Subtle laser intensity boost when lecturer actively points toward screen
            pt_boost = 0.78 + 0.22 * float(pointing_signal[frame_idx])

        ov_bgr = np.zeros((H, W, 3), dtype=np.float32)
        ov_a = np.zeros((H, W), dtype=np.float32)
        active_tip: Optional[Tuple[float, float]] = None
        any_drawn = False

        for c in prepared:
            t_start = float(c["startSec"])
            t_draw = max(0.25, float(c.get("drawDurSec", 1.1)))
            t_end = float(c["endSec"])
            if t < t_start or t > t_end:
                continue
            any_drawn = True
            # Fade out smoothly in the last 0.45 s before page turn / cue end
            fade = 1.0
            if t > t_end - 0.45:
                fade = max(0.0, (t_end - t) / 0.45)
            prog = _ease_out_cubic((t - t_start) / t_draw)
            col = tuple(c.get("colorBGR", (45, 55, 232)))  # vivid crimson marker default
            thick = int(c.get("thickness", 7))
            kind = c["kind"]
            tip = None

            if kind == "highlight":
                tip = _draw_highlighter_sweep(
                    frame, int(c["x0"]), int(c["y0"]), int(c["x1"]), int(c["y1"]),
                    prog, color_bgr=tuple(c.get("colorBGR", (55, 220, 255))), opacity=0.34 * fade,
                )
            elif kind == "oval":
                tip = _draw_polyline_progressive(ov_bgr, ov_a, c["pts"], prog, col, thickness=thick, alpha=0.92 * fade)
            elif kind == "underline":
                lines = c["lines"]
                if len(lines) == 1:
                    tip = _draw_polyline_progressive(ov_bgr, ov_a, lines[0], prog, col, thickness=thick, alpha=0.92 * fade)
                else:
                    tip1 = _draw_polyline_progressive(ov_bgr, ov_a, lines[0], min(1.0, prog / 0.62), col, thickness=thick, alpha=0.92 * fade)
                    tip2 = _draw_polyline_progressive(ov_bgr, ov_a, lines[1], max(0.0, (prog - 0.45) / 0.55), col, thickness=max(4, thick - 2), alpha=0.84 * fade)
                    tip = tip2 or tip1
            elif kind in ("arrow", "path"):
                tip = _draw_polyline_progressive(
                    ov_bgr, ov_a, c["pts"], prog, col, thickness=thick, alpha=0.92 * fade,
                    arrowhead=(kind == "arrow" or bool(c.get("arrowhead", False))),
                )

            if tip is not None and (t - t_start) <= t_draw + 0.65:
                active_tip = tip

        if any_drawn:
            annotated_frames += 1
            # Composite crisp ink strokes onto courseware frame
            a3 = ov_a[:, :, None]
            frame = np.clip(frame.astype(np.float32) * (1.0 - a3) + ov_bgr * a3, 0.0, 255.0).astype(np.uint8)
            if active_tip is not None:
                _draw_laser_dot(frame, active_tip[0], active_tip[1], intensity=pt_boost, trail=laser_trail[-8:])
                laser_trail.append(active_tip)
                if len(laser_trail) > 12:
                    laser_trail = laser_trail[-12:]
            else:
                laser_trail.clear()
        else:
            laser_trail.clear()

        assert proc.stdin is not None
        proc.stdin.write(frame.tobytes())
        frame_idx += 1

    cap.release()
    assert proc.stdin is not None
    proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg encode failed with code {ret}")
    return {
        "out_mp4": str(out_mp4),
        "frames": frame_idx,
        "annotated_frames": annotated_frames,
        "fps": fps,
        "cue_count": len(cues),
    }
