"""Vidu S3 studio full-body avatar renderer driven strictly by GestureEmbodimentAgent on ONE GPU."""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

from smartcourse.agents.gesture_embodiment import GestureClip
from smartcourse.contracts.pptx_theme import pick_cjk_font
from smartcourse.contracts.studio_profile import StudioProfile
from smartcourse.runtime.embodiment_guard import compute_avatar_gaze_stability, enforce_vidu_physical_constraints

BASE_CHARACTER_PROMPT = (
    "Full-body photorealistic female university lecturer standing in front of a plain solid "
    "light gray studio backdrop. Preserve the reference person's exact face, eyes, hair, navy "
    "blazer, white shirt and gray trousers. Keep her head posture natural and eye gaze steady "
    "directly toward the camera without darting or wandering eyes. Fixed tripod camera, keep the plain background completely still."
)
TARGET_ANCHOR_X, TARGET_FLOOR_Y, TARGET_HEIGHT = 1544, 999, 774
_NO_LINE_START_PUNCT = set("，。、；：！？）》】”’,.!?;:)]}%~·—…")
_SUBSCRIPT_FIX = str.maketrans("₀₁₂₃₄₅₆₇₈₉ᵢⱼₖₗₘₙ", "0123456789ijklmn")


def _sanitize_subtitle_text(text: str) -> str:
    return str(text or "").translate(_SUBSCRIPT_FIX).strip()


def _wrap_studio_subtitle_lines(text: str, font: Any, max_width_px: int) -> list[str]:
    """Wrap broadcast subtitle into 1-2 balanced lines without splitting ASCII words or hanging punctuation."""
    from PIL import Image, ImageDraw

    text = _sanitize_subtitle_text(text)
    if not text:
        return []
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))

    def _w(s: str) -> float:
        bb = tmp.textbbox((0, 0), s, font=font)
        return float(bb[2] - bb[0])

    if _w(text) <= max_width_px:
        return [text]

    tokens = re.findall(r"[A-Za-z0-9]+(?:[._\-/+#'][A-Za-z0-9]+)*|\s+|.", text)
    lines: list[str] = []
    cur = ""
    for tok in tokens:
        cand = cur + tok
        if not cur or _w(cand) <= max_width_px:
            cur = cand
        elif len(tok) == 1 and tok in _NO_LINE_START_PUNCT:
            cur = cand
        else:
            lines.append(cur.rstrip())
            cur = tok.lstrip()
    if cur.strip():
        lines.append(cur.rstrip())

    for i in range(1, len(lines)):
        while lines[i] and lines[i][0] in _NO_LINE_START_PUNCT:
            lines[i - 1] += lines[i][0]
            lines[i] = lines[i][1:].lstrip()
    lines = [ln for ln in lines if ln.strip()]

    if len(lines) == 2 and len(lines[1]) <= 3 and len(lines[0]) > 14:
        matches = list(re.finditer(r"[，、；：]", lines[0]))
        if matches:
            pos = matches[-1].end()
            if 6 <= pos <= len(lines[0]) - 4:
                new0 = lines[0][:pos].strip()
                new1 = (lines[0][pos:] + lines[1]).strip()
                if _w(new0) <= max_width_px and _w(new1) <= max_width_px:
                    lines = [new0, new1]
    return lines[:2]


def _ease_out_cubic(u: float) -> float:
    x = 0.0 if u <= 0.0 else (1.0 if u >= 1.0 else float(u))
    return 1.0 - (1.0 - x) ** 3


def active_studio_subtitle(
    t_sec: float,
    subtitle_beats: list[dict[str, Any]] | None,
) -> tuple[str, float]:
    """Return active broadcast subtitle text and smooth fade alpha for global timestamp t_sec."""
    if not subtitle_beats:
        return "", 0.0
    fade_in = 0.14
    fade_out = 0.20
    # Exact active window takes priority so adjacent beats never mask the new beat
    for b in subtitle_beats:
        t0 = float(b.get("start", 0.0))
        t1 = float(b.get("end", 0.0))
        if t0 <= t_sec <= t1:
            txt = str(b.get("subtitle", "")).strip()
            if not txt:
                continue
            a = _ease_out_cubic((t_sec - (t0 - 0.06)) / fade_in) if t_sec < t0 + fade_in else 1.0
            return txt, a
    # Smooth pre-entry and tail fade-out windows
    for b in subtitle_beats:
        t0 = float(b.get("start", 0.0))
        t1 = float(b.get("end", 0.0))
        if t0 - 0.08 <= t_sec <= t1 + fade_out:
            txt = str(b.get("subtitle", "")).strip()
            if not txt:
                continue
            if t_sec < t0:
                a = _ease_out_cubic((t_sec - (t0 - 0.08)) / fade_in)
            elif t_sec > t1:
                a = 1.0 - _ease_out_cubic((t_sec - t1) / fade_out)
            else:
                a = 1.0
            return txt, max(0.0, min(1.0, a))
    return "", 0.0


def draw_studio_subtitle_ribbon(
    canvas: np.ndarray,
    text: str,
    alpha: float = 1.0,
    *,
    is_bgr: bool = False,
    band_top: int = 1004,
    band_bottom: int = 1074,
) -> None:
    """Draw a 2x-supersampled frosted broadcast subtitle ribbon inside y=[band_top, band_bottom]."""
    from PIL import Image, ImageDraw

    clean = _sanitize_subtitle_text(text)
    if not clean or alpha <= 0.02:
        return
    full_h, full_w = canvas.shape[:2]
    b_top = max(0, min(full_h - 40, int(band_top)))
    b_bot = max(b_top + 36, min(full_h, int(band_bottom)))
    band_h = b_bot - b_top
    ss = 2
    max_w_ss = int(full_w * 0.88) * ss

    font_sz = 26
    font = pick_cjk_font(font_sz * ss, bold=False)
    lines = _wrap_studio_subtitle_lines(clean, font, max_w_ss)
    if len(lines) >= 2:
        font_sz = 20
        font = pick_cjk_font(font_sz * ss, bold=False)
        lines = _wrap_studio_subtitle_lines(clean, font, max_w_ss)
    if not lines:
        return

    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    while True:
        bboxes = [tmp.textbbox((0, 0), ln, font=font) for ln in lines]
        widths = [max(1, bb[2] - bb[0]) for bb in bboxes]
        heights = [max(1, bb[3] - bb[1]) for bb in bboxes]
        line_gap = (4 if len(lines) >= 2 else 0) * ss
        tw = max(widths)
        th = sum(heights) + line_gap * max(0, len(lines) - 1)
        pad_x = 26 * ss
        pad_y = (9 if len(lines) == 1 else 6) * ss
        margin = 2 * ss
        pw = tw + pad_x * 2
        ph = th + pad_y * 2
        total_h = (ph + margin * 2) // ss
        if total_h <= band_h or font_sz <= 14:
            break
        font_sz -= 2
        font = pick_cjk_font(font_sz * ss, bold=False)
        lines = _wrap_studio_subtitle_lines(clean, font, max_w_ss)
        if not lines:
            return

    w_ss, h_ss = pw + margin * 2, ph + margin * 2
    img = Image.new("RGBA", (w_ss, h_ss), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    bx0, by0 = margin, margin
    bx1, by1 = margin + pw, margin + ph
    dr.rounded_rectangle(
        (bx0, by0, bx1, by1),
        radius=12 * ss,
        fill=(10, 16, 28, int(218 * alpha)),
        outline=(255, 255, 255, int(56 * alpha)),
        width=max(1, int(round(1.2 * ss))),
    )
    cy = by0 + pad_y
    for ln, bb, lw, lh in zip(lines, bboxes, widths, heights):
        tx = bx0 + (pw - lw) // 2 - bb[0]
        ty = cy - bb[1]
        dr.text((tx, ty), ln, font=font, fill=(248, 250, 252, int(252 * alpha)))
        cy += lh + line_gap

    dst_w = max(1, w_ss // ss)
    dst_h = max(1, h_ss // ss)
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
    patch = np.array(img.resize((dst_w, dst_h), resample=resample), dtype=np.uint8)
    dst_x = (full_w - dst_w) // 2
    dst_y = b_top + max(0, (band_h - dst_h) // 2)

    x0 = max(0, dst_x)
    y0 = max(0, dst_y)
    x1 = min(full_w, dst_x + dst_w)
    y1 = min(full_h, dst_y + dst_h)
    if x1 <= x0 or y1 <= y0:
        return
    px0, py0 = x0 - dst_x, y0 - dst_y
    px1, py1 = px0 + (x1 - x0), py0 + (y1 - y0)
    sub_rgba = patch[py0:py1, px0:px1]
    a_f = sub_rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = sub_rgba[:, :, :3].astype(np.float32)
    if is_bgr:
        fg = fg[:, :, ::-1]
    bg = canvas[y0:y1, x0:x1].astype(np.float32)
    canvas[y0:y1, x0:x1] = np.clip(fg * a_f + bg * (1.0 - a_f), 0, 255).astype(np.uint8)


def compute_person_motion_score(
    frames_bgr: list[np.ndarray],
    fps: int = 24,
    lecturer_anchor_x_frac: float = 0.805,
) -> dict[str, float]:
    """Measure inter-second motion activity in the lecturer standing region."""
    if len(frames_bgr) < max(2, fps):
        return {"mean_diff": 0.0, "max_diff": 0.0}
    h, w = frames_bgr[0].shape[:2]
    x0 = max(0, int(w * (float(lecturer_anchor_x_frac) - 0.155)))
    x1 = min(w, int(w * (float(lecturer_anchor_x_frac) + 0.155)))
    crops = [
        fr[int(h * 0.14) : int(h * 0.96), x0:x1].astype(np.float32)
        for fr in frames_bgr[::fps]
    ]
    if len(crops) < 2:
        return {"mean_diff": 0.0, "max_diff": 0.0}
    diffs = [float(np.mean(np.abs(crops[i] - crops[i - 1]))) for i in range(1, len(crops))]
    return {
        "mean_diff": round(float(np.mean(diffs)), 2),
        "max_diff": round(float(np.max(diffs)), 2),
    }


def _encode_bgr_mp4(frames_bgr: list[np.ndarray], out_mp4: Path, fps: int = 24) -> None:
    h, w = frames_bgr[0].shape[:2]
    ff = subprocess.Popen(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
            "-c:v", "libx264", "-preset", "medium", "-crf", "15", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )
    assert ff.stdin is not None
    for fr in frames_bgr:
        ff.stdin.write(fr.tobytes())
    ff.stdin.close()
    if ff.wait(timeout=240) != 0:
        raise RuntimeError("Vidu studio MP4 encoding failed")


def _build_prompt_timeline(
    gesture_clip: GestureClip,
    target_total_s: float | None = None,
    base_character_prompt: str = BASE_CHARACTER_PROMPT,
) -> list[dict[str, Any]]:
    total = max(1.0, float(target_total_s if target_total_s is not None else gesture_clip.total_dur_s))
    base_p = str(base_character_prompt or BASE_CHARACTER_PROMPT).strip()
    phrases = gesture_clip.action_phrases or [
        {"dur_s": total, "prompt": "The university lecturer speaks calmly facing the camera with natural hand gestures."}
    ]
    raw_sum = sum(max(0.5, float(p.get("dur_s", 2.0))) for p in phrases)
    scale = total / max(raw_sum, 1e-6)
    timeline: list[dict[str, Any]] = []
    cur = 0.0
    for idx, p in enumerate(phrases):
        d = max(0.5, float(p.get("dur_s", 2.0)) * scale)
        nxt = total if idx == len(phrases) - 1 else min(total, round(cur + d, 3))
        if nxt <= cur + 0.05:
            continue
        act = str(p.get("prompt", "")).strip()
        full_prompt = f"{base_p} {act}".strip()
        timeline.append({"start": round(cur, 3), "end": round(nxt, 3), "prompt": full_prompt})
        cur = nxt
    if not timeline:
        timeline = [{"start": 0.0, "end": round(total, 3), "prompt": base_p}]
    elif timeline[-1]["end"] < total:
        timeline[-1]["end"] = round(total, 3)
    return timeline


def _build_tv_standby_rgb(
    sw: int,
    sh: int,
    label: str = "智课工坊 · 正在启动课程课件",
    badge: str = "SmartCourse",
    primary_rgb: tuple[int, int, int] = (0, 102, 179),
) -> np.ndarray:
    """Render sleek dark standby display inheriting course primary color & title (zero cross-course leak)."""
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (sw, sh), (15, 27, 43))
    d = ImageDraw.Draw(im)
    d.rectangle((22, 22, sw - 23, sh - 23), outline=primary_rgb, width=2)
    f_badge = pick_cjk_font(max(18, int(sh * 0.048)), bold=True)
    f_sub = pick_cjk_font(max(16, int(sh * 0.042)), bold=False)
    b_txt = badge or "SmartCourse"
    bw = d.textlength(b_txt, font=f_badge)
    bx = (sw - bw) / 2.0
    by = sh * 0.38
    d.rectangle((bx - 22, by - 10, bx + bw + 22, by + f_badge.size + 12), fill=primary_rgb)
    d.text((bx, by), b_txt, font=f_badge, fill=(255, 255, 255))
    lw = d.textlength(label, font=f_sub)
    d.text(((sw - lw) / 2.0, sh * 0.54), label, font=f_sub, fill=(186, 214, 240))
    return np.array(im, dtype=np.uint8)


def _render_tv_power_on_frame(
    standby_rgb: np.ndarray,
    board_rgb: np.ndarray,
    t_sec: float,
) -> np.ndarray:
    """Animate display power-on beam, vertical shutter wake-up, and PPT slide boot-in."""
    sh, sw = board_rgb.shape[:2]
    cy = sh // 2
    cx = sw // 2
    if t_sec < 1.35:
        pulse = 0.86 + 0.14 * math.sin(t_sec * 4.5)
        frame = np.clip(standby_rgb.astype(np.float32) * pulse, 0, 255).astype(np.uint8)
        bar_w = int(sw * 0.28 * min(1.0, t_sec / 1.25))
        if bar_w > 2:
            y0 = int(sh * 0.67)
            frame[y0 : y0 + 5, cx - int(sw * 0.14) : cx + int(sw * 0.14)] = (35, 58, 86)
            frame[y0 : y0 + 5, cx - int(sw * 0.14) : cx - int(sw * 0.14) + bar_w] = (56, 189, 248)
        return frame
    if t_sec < 1.65:
        # Luminous horizontal startup beam expanding from center
        u = (t_sec - 1.35) / 0.30
        e = 1.0 - (1.0 - min(1.0, max(0.0, u))) ** 3
        frame = np.clip(standby_rgb.astype(np.float32) * (1.0 - 0.55 * e), 0, 255).astype(np.uint8)
        hw = max(6, int((sw // 2) * e))
        bh = max(3, int(6 * (1.0 - 0.3 * e)))
        frame[max(0, cy - bh) : min(sh, cy + bh), max(0, cx - hw) : min(sw, cx + hw)] = (125, 211, 252)
        return frame
    if t_sec < 2.35:
        # Vertical display shutter opening to reveal HIT pale-blue slide canvas + bright scan edges
        u = (t_sec - 1.65) / 0.70
        e = 1.0 - (1.0 - min(1.0, max(0.0, u))) ** 3
        hh = max(4, int((sh // 2) * e))
        y0, y1 = max(0, cy - hh), min(sh, cy + hh)
        frame = np.full((sh, sw, 3), (12, 22, 36), dtype=np.uint8)
        lit_bg = np.full((y1 - y0, sw, 3), (214, 223, 232), dtype=np.float32)
        blended = board_rgb[y0:y1].astype(np.float32) * (0.28 + 0.42 * e) + lit_bg * (0.72 - 0.42 * e)
        frame[y0:y1] = np.clip(blended, 0, 255).astype(np.uint8)
        glow_h = 4
        frame[max(0, y0 - glow_h) : min(sh, y0 + glow_h), :] = (56, 189, 248)
        frame[max(0, y1 - glow_h) : min(sh, y1 + glow_h), :] = (56, 189, 248)
        return frame
    if t_sec < 3.15:
        # Crisp PPT slide boot-in wipe with gentle brightness settle
        u = (t_sec - 2.35) / 0.80
        e = 1.0 - (1.0 - min(1.0, max(0.0, u))) ** 3
        lit = np.full((sh, sw, 3), (214, 223, 232), dtype=np.float32)
        alpha = 0.70 + 0.30 * e
        bloom = 1.0 + 0.14 * (1.0 - e)
        out = (board_rgb.astype(np.float32) * alpha + lit * (1.0 - alpha)) * bloom
        return np.clip(out, 0, 255).astype(np.uint8)
    return board_rgb


def _composite_studio_rvm(
    raw_mp4: Path,
    board_png: Path,
    base_dir: Path,
    gpu_id: int,
    full_w: int = 1920,
    full_h: int = 1080,
    fps: int = 24,
    tv_power_on: bool = False,
    tv_standby_label: str = "智课工坊 · 正在启动课程课件",
    tv_standby_badge: str = "SmartCourse",
    tv_primary_rgb: tuple[int, int, int] = (0, 102, 179),
    studio_profile: StudioProfile | None = None,
    board_video_mp4: Path | str | None = None,
    board_video_start_frame: int = 0,
    subtitle_beats: list[dict[str, Any]] | None = None,
) -> list[np.ndarray]:
    """Matte raw Vidu portrait frames with RVM on the SAME single GPU and composite onto 1080p studio."""
    import cv2
    import torch

    if studio_profile is not None and studio_profile.stage_bg_path and Path(studio_profile.stage_bg_path).is_file():
        stage_bg_p = Path(studio_profile.stage_bg_path)
        sx, sy, sw, sh = [int(v) for v in studio_profile.screen_inner_rect]
        anchor_x = int(studio_profile.lecturer_anchor_x)
        floor_y = int(studio_profile.floor_y)
        target_h = int(studio_profile.target_height)
    else:
        stage_bg_p = base_dir / "assets/m4-avatar/studio_v3/assets/lecture_hall_fullbody_stage_1080p.png"
        stage_geom_p = base_dir / "assets/m4-avatar/studio_v3/assets/stage_fullbody_geometry.json"
        geom = json.loads(stage_geom_p.read_text(encoding="utf-8"))
        sx, sy, sw, sh = [int(v) for v in geom["screenInnerRect"]]
        anchor_x = int(geom.get("lecturerAnchorX", TARGET_ANCHOR_X))
        floor_y = int(geom.get("floorY", TARGET_FLOOR_Y))
        target_h = int(geom.get("targetHeight", TARGET_HEIGHT))
    rvm_model_p = base_dir / "assets/m4-avatar/models/matting/rvm_resnet50_fp32.torchscript"
    bg_bgr = cv2.imread(str(stage_bg_p))
    if bg_bgr is None:
        raise RuntimeError(f"Failed to read studio stage background: {stage_bg_p}")
    stage_rgb = cv2.cvtColor(cv2.resize(bg_bgr, (full_w, full_h)), cv2.COLOR_BGR2RGB)

    board_video_path = Path(board_video_mp4) if (board_video_mp4 is not None and str(board_video_mp4).strip()) else None
    use_board_video = board_video_path is not None and board_video_path.is_file()

    board_rgb: np.ndarray | None = None
    standby_rgb: np.ndarray | None = None
    board_png_path = Path(board_png) if (board_png is not None and str(board_png).strip()) else None
    if board_png_path is not None and board_png_path.is_file():
        brd_bgr = cv2.imread(str(board_png_path))
        if brd_bgr is not None:
            board_rgb = cv2.cvtColor(cv2.resize(brd_bgr, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)

    if tv_power_on and (use_board_video or board_rgb is not None):
        standby_rgb = _build_tv_standby_rgb(
            sw,
            sh,
            label=tv_standby_label,
            badge=tv_standby_badge,
            primary_rgb=tv_primary_rgb,
        )
    elif (not use_board_video) and (board_rgb is not None):
        stage_rgb[sy : sy + sh, sx : sx + sw] = board_rgb

    cap = cv2.VideoCapture(str(raw_mp4))
    raw_frames_rgb: list[np.ndarray] = []
    while True:
        ok, fr_bgr = cap.read()
        if not ok:
            break
        raw_frames_rgb.append(cv2.cvtColor(fr_bgr, cv2.COLOR_BGR2RGB))
    cap.release()
    if not raw_frames_rgb:
        raise RuntimeError(f"No frames decoded from raw Vidu MP4: {raw_mp4}")

    board_cap: Any | None = None
    last_board_rgb: np.ndarray | None = board_rgb
    start_f = max(0, int(board_video_start_frame))
    if use_board_video and board_video_path is not None:
        board_cap = cv2.VideoCapture(str(board_video_path))
        if not board_cap.isOpened():
            board_cap.release()
            raise RuntimeError(f"Failed to open board_video_mp4: {board_video_path}")
        total_board_f = int(board_cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        seek_f = min(start_f, total_board_f - 1) if total_board_f > 0 else start_f
        if seek_f > 0:
            ok_seek = board_cap.set(cv2.CAP_PROP_POS_FRAMES, float(seek_f))
            if not ok_seek:
                board_cap.set(cv2.CAP_PROP_POS_FRAMES, 0.0)
                for _ in range(seek_f):
                    ok_skip, skip_bgr = board_cap.read()
                    if not ok_skip or skip_bgr is None:
                        break
                    last_board_rgb = cv2.cvtColor(
                        cv2.resize(skip_bgr, (sw, sh), interpolation=cv2.INTER_AREA),
                        cv2.COLOR_BGR2RGB,
                    )

    if torch.cuda.is_available():
        dev_idx = gpu_id if gpu_id < torch.cuda.device_count() else 0
        device = torch.device(f"cuda:{dev_idx}")
    else:
        device = torch.device("cpu")
    rvm = torch.jit.load(str(rvm_model_p), map_location=device).eval()
    rec_state: list[Any] = [None, None, None, None]
    tf_box: tuple[int, int, int, int] | None = None
    out_bgr_frames: list[np.ndarray] = []
    sub_band_top = min(full_h - 64, max(floor_y + 5, full_h - 76))
    sub_band_bottom = full_h - 6

    try:
        with torch.inference_mode():
            for fi, fr in enumerate(raw_frames_rgb):
                ten = torch.from_numpy(fr).to(device=device, dtype=torch.float32).permute(2, 0, 1).unsqueeze(0) / 255.0
                fgr, pha, *rec_new = rvm(ten, *rec_state, downsample_ratio=0.4)
                for k in range(4):
                    rec_state[k] = rec_new[k]
                alpha = np.clip((pha[0, 0].clamp(0.0, 1.0).cpu().numpy() - 0.08) / 0.86, 0.0, 1.0)
                fg = fgr[0].permute(1, 2, 0).clamp(0.0, 1.0).cpu().numpy() * 255.0
                if tf_box is None:
                    ys, xs = np.where(alpha > 0.40)
                    if len(ys) > 500:
                        y_top, y_bot = int(ys.min()), int(ys.max())
                        ph = max(1, y_bot - y_top)
                        hcx = float(np.median(xs[ys <= y_top + int(0.18 * ph)]))
                        sc = target_h / float(ph)
                        tf_box = (
                            int(round(anchor_x - hcx * sc)),
                            int(round(floor_y - y_bot * sc)),
                            max(1, int(round(fr.shape[1] * sc))),
                            max(1, int(round(fr.shape[0] * sc))),
                        )
                px0, py0, tw, th = tf_box if tf_box is not None else (anchor_x - 230, floor_y - 805, 460, 805)
                fg_r = cv2.resize(fg, (tw, th), interpolation=cv2.INTER_LINEAR)
                al_r = cv2.resize(alpha, (tw, th), interpolation=cv2.INTER_LINEAR)[..., None]

                cur_board_rgb: np.ndarray | None
                if board_cap is not None:
                    ok_b, b_bgr = board_cap.read()
                    if ok_b and b_bgr is not None:
                        cur_board_rgb = cv2.cvtColor(
                            cv2.resize(b_bgr, (sw, sh), interpolation=cv2.INTER_AREA),
                            cv2.COLOR_BGR2RGB,
                        )
                        last_board_rgb = cur_board_rgb
                    else:
                        cur_board_rgb = last_board_rgb
                else:
                    cur_board_rgb = board_rgb

                canvas = stage_rgb.copy()
                if cur_board_rgb is not None:
                    if tv_power_on and standby_rgb is not None:
                        canvas[sy : sy + sh, sx : sx + sw] = _render_tv_power_on_frame(
                            standby_rgb,
                            cur_board_rgb,
                            fi / float(max(1, fps)),
                        )
                    elif use_board_video:
                        canvas[sy : sy + sh, sx : sx + sw] = cur_board_rgb

                cx0, cy0 = max(0, px0), max(0, py0)
                cx1, cy1 = min(full_w, px0 + tw), min(full_h, py0 + th)
                if cx1 > cx0 and cy1 > cy0:
                    sx0, sy0 = cx0 - px0, cy0 - py0
                    sx1, sy1 = sx0 + (cx1 - cx0), sy0 + (cy1 - cy0)
                    a_crop = al_r[sy0:sy1, sx0:sx1]
                    f_crop = fg_r[sy0:sy1, sx0:sx1]
                    bg_crop = canvas[cy0:cy1, cx0:cx1].astype(np.float32)
                    canvas[cy0:cy1, cx0:cx1] = np.clip(f_crop * a_crop + bg_crop * (1.0 - a_crop), 0, 255).astype(np.uint8)

                if subtitle_beats:
                    t_sub = (start_f + fi) / float(max(1, fps))
                    sub_txt, sub_a = active_studio_subtitle(t_sub, subtitle_beats)
                    if sub_txt and sub_a > 0.02:
                        draw_studio_subtitle_ribbon(
                            canvas,
                            sub_txt,
                            alpha=sub_a,
                            is_bgr=False,
                            band_top=sub_band_top,
                            band_bottom=sub_band_bottom,
                        )

                out_bgr_frames.append(cv2.cvtColor(canvas, cv2.COLOR_RGB2BGR))
    finally:
        if board_cap is not None:
            board_cap.release()
        del rvm
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    return out_bgr_frames


MAX_SINGLE_VIDU_CHUNK_S = 18.0


def _pad_wav_to_duration(src_wav: Path, dst_wav: Path, min_dur_s: float) -> Path:
    """Pad trailing silence so driving audio strictly covers the requested 0.5s-aligned duration."""
    with wave.open(str(src_wav), "rb") as wf:
        params = wf.getparams()
        raw = wf.readframes(wf.getnframes())
    sr = max(1, params.framerate)
    bytes_per_frame = params.nchannels * params.sampwidth
    cur_frames = len(raw) // max(1, bytes_per_frame)
    need_frames = int(math.ceil((min_dur_s + 0.15) * sr))
    if cur_frames < need_frames:
        raw = raw + bytes((need_frames - cur_frames) * bytes_per_frame)
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst_wav), "wb") as wf:
        wf.setparams(params)
        wf.writeframes(raw)
    return dst_wav


def _slice_wav_chunk(src_wav: Path, dst_wav: Path, start_s: float, end_s: float) -> Path:
    """Extract [start_s, end_s] (+0.15s trailing safety padding) from a PCM WAV for bounded-VRAM chunk rendering."""
    with wave.open(str(src_wav), "rb") as wf:
        params = wf.getparams()
        raw = wf.readframes(wf.getnframes())
    sr = max(1, params.framerate)
    bpf = max(1, params.nchannels * params.sampwidth)
    f0 = max(0, int(round(start_s * sr)))
    f1 = max(f0 + sr, int(math.ceil((end_s + 0.15) * sr)))
    slice_bytes = raw[f0 * bpf : f1 * bpf]
    need_bytes = (f1 - f0) * bpf
    if len(slice_bytes) < need_bytes:
        slice_bytes = slice_bytes + bytes(need_bytes - len(slice_bytes))
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst_wav), "wb") as wf:
        wf.setparams(params)
        wf.writeframes(slice_bytes)
    return dst_wav


def _slice_prompt_timeline(
    timeline: list[dict[str, Any]],
    start_s: float,
    end_s: float,
    base_character_prompt: str = BASE_CHARACTER_PROMPT,
) -> list[dict[str, Any]]:
    """Slice global prompt timeline onto chunk-local [0, end_s - start_s]."""
    chunk_dur = round(max(1.0, end_s - start_s), 3)
    out: list[dict[str, Any]] = []
    for item in timeline:
        s = max(start_s, float(item.get("start", 0.0)))
        e = min(end_s, float(item.get("end", 0.0)))
        if e <= s + 0.05:
            continue
        out.append({"start": round(s - start_s, 3), "end": round(e - start_s, 3), "prompt": str(item.get("prompt", base_character_prompt))})
    if not out:
        return [{"start": 0.0, "end": chunk_dur, "prompt": base_character_prompt}]
    out[0]["start"] = 0.0
    out[-1]["end"] = chunk_dur
    return out


def render_vidu_clip(
    gesture_clip: GestureClip,
    wav_path: Path | str,
    board_png: Path | str,
    out_mp4: Path | str,
    worker_script: str,
    runtime_tmp_dir: Path | str,
    cache_dir: Path | str,
    gpu_ids: str = "0",
    fps: int = 24,
    req_id: int = 1,
    tv_power_on: bool = False,
    tv_standby_label: str = "智课工坊 · 正在启动课程课件",
    tv_standby_badge: str = "SmartCourse",
    tv_primary_rgb: tuple[int, int, int] = (0, 102, 179),
    studio_profile: StudioProfile | None = None,
    allow_shared_gpu: bool = False,
    board_video_mp4: Path | str | None = None,
    board_video_start_frame: int = 0,
    subtitle_beats: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Invoke native single-GPU Vidu S3 (--no-pipeline) + RVM studio compositor with safe VRAM window chunking."""
    import cv2

    vidu_bin = Path(worker_script)
    if not vidu_bin.is_file():
        return {"ok": False, "error": f"Vidu binary missing: {worker_script}"}
    if not gesture_clip.action_phrases:
        return {"ok": False, "error": "GestureClip has empty action_phrases"}

    from smartcourse.runtime.gpu_guard import GpuAdmissionError, admit_single_gpu_workload

    gpu_str = str(gpu_ids).split(",")[0].strip() or "0"
    gpu_int = int(gpu_str)
    req_dur_s = round(math.ceil(max(1.0, float(gesture_clip.total_dur_s)) * 2.0) / 2.0, 1)
    try:
        admit_single_gpu_workload(
            requested_gpu=gpu_str,
            workload="vidu_s3",
            clip_dur_s=min(req_dur_s, MAX_SINGLE_VIDU_CHUNK_S),
            allow_gpu_switch=False,
            allow_shared_gpu=bool(allow_shared_gpu),
            save_report_path=Path(runtime_tmp_dir) / f"gpu_admission_vidu_{req_id}.json",
        )
    except GpuAdmissionError as exc:
        return {
            "ok": False,
            "blocked_by_gpu_guard": True,
            "error": str(exc),
            "gpu_admission": exc.decision.to_dict() if exc.decision else None,
        }
    # Infer persistent base dir D from binary path (.../build/build-sm90-u22/bin/vidu_generate_pipe_v4)
    base_dir = vidu_bin.parents[3] if vidu_bin.parent.name == "bin" else Path("/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-digital-human-20261221")
    model_root = base_dir / "models/locraftapp/vidu-s3-avatar-mini-int4"
    if studio_profile is not None and studio_profile.teacher_image_path and Path(studio_profile.teacher_image_path).is_file():
        teacher_img = Path(studio_profile.teacher_image_path)
    else:
        teacher_img = base_dir / "assets/m4-avatar/studio_v3/hd_proto/teacher_a_vertical_hd.jpg"
    base_char_prompt = (
        studio_profile.base_character_prompt
        if (studio_profile is not None and studio_profile.base_character_prompt)
        else BASE_CHARACTER_PROMPT
    )
    screen_side = studio_profile.screen_side if studio_profile is not None else "viewer_left"
    lecturer_gender = studio_profile.lecturer_gender if studio_profile is not None else "female"
    anchor_x_frac = (float(studio_profile.lecturer_anchor_x) / 1920.0) if studio_profile is not None else (TARGET_ANCHOR_X / 1920.0)

    tmp_p = Path(runtime_tmp_dir)
    tmp_p.mkdir(parents=True, exist_ok=True)
    cache_p = Path(cache_dir)
    cache_p.mkdir(parents=True, exist_ok=True)
    (cache_p / "xdg").mkdir(parents=True, exist_ok=True)
    (cache_p / "nv_compute_cache").mkdir(parents=True, exist_ok=True)
    out_p = Path(out_mp4)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    dur_s = round(math.ceil(max(1.0, float(gesture_clip.total_dur_s)) * 2.0) / 2.0, 1)
    guard_rep = enforce_vidu_physical_constraints(
        gesture_clip.action_phrases,
        total_dur_s=dur_s,
        screen_side=screen_side,
        lecturer_gender=lecturer_gender,
    )
    if not guard_rep.passed:
        return {"ok": False, "error": f"EmbodimentGuard blocked Vidu prompt: {guard_rep.violations}", "guard_report": guard_rep.to_dict()}
    guarded_clip = GestureClip(
        seg_id=gesture_clip.seg_id,
        focus_cell=gesture_clip.focus_cell,
        gaze_target=gesture_clip.gaze_target,
        total_dur_s=dur_s,
        action_phrases=guard_rep.sanitized_phrases,
    )
    timeline = _build_prompt_timeline(guarded_clip, target_total_s=dur_s, base_character_prompt=base_char_prompt)
    prompt_file = tmp_p / f"prompt_timeline_{req_id}.json"
    prompt_file.write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")
    padded_wav = _pad_wav_to_duration(Path(wav_path), tmp_p / f"driving_padded_{req_id}.wav", dur_s)

    env = os.environ.copy()
    env.pop("LOCAVATAR_PIPELINE_GPUS", None)
    env.pop("VIDU_LIVE_PIPE", None)
    env.pop("LD_LIBRARY_PATH", None)
    env.update(
        {
            "CUDA_VISIBLE_DEVICES": gpu_str,
            "TMPDIR": str(tmp_p),
            "TEMP": str(tmp_p),
            "TMP": str(tmp_p),
            "XDG_CACHE_HOME": str(cache_p / "xdg"),
            "CUDA_CACHE_PATH": str(cache_p / "nv_compute_cache"),
        }
    )

    # Partition long clips (> 18s) into balanced <=16s single-GPU windows so DiT attention VRAM stays bounded
    chunk_windows: list[tuple[float, float]] = []
    if dur_s <= MAX_SINGLE_VIDU_CHUNK_S + 0.5:
        chunk_windows = [(0.0, dur_s)]
    else:
        n_chunks = max(2, int(math.ceil(dur_s / 16.0)))
        step_half = round((dur_s / float(n_chunks)) * 2.0) / 2.0
        cur_t = 0.0
        for ci in range(n_chunks):
            nxt_t = dur_s if ci == n_chunks - 1 else round(min(dur_s - 2.0, cur_t + step_half), 1)
            if nxt_t > cur_t + 0.4:
                chunk_windows.append((round(cur_t, 1), round(nxt_t, 1)))
                cur_t = nxt_t

    frames_bgr: list[np.ndarray] = []
    last_raw_mp4 = tmp_p / f"vidu_raw_{req_id}.mp4"
    for ci, (t0_c, t1_c) in enumerate(chunk_windows):
        c_dur = round(max(1.0, t1_c - t0_c), 1)
        if len(chunk_windows) == 1:
            c_wav = padded_wav
            c_prompt_f = prompt_file
            c_raw_mp4 = tmp_p / f"vidu_raw_{req_id}.mp4"
            stale_glob = f"vidu_raw_{req_id}.*"
        else:
            c_wav = _slice_wav_chunk(padded_wav, tmp_p / f"driving_chunk_{req_id}_{ci}.wav", t0_c, t1_c)
            c_tl = _slice_prompt_timeline(timeline, t0_c, t1_c, base_character_prompt=base_char_prompt)
            c_prompt_f = tmp_p / f"prompt_timeline_{req_id}_{ci}.json"
            c_prompt_f.write_text(json.dumps(c_tl, ensure_ascii=False, indent=2), encoding="utf-8")
            c_raw_mp4 = tmp_p / f"vidu_raw_{req_id}_c{ci}.mp4"
            stale_glob = f"vidu_raw_{req_id}_c{ci}.*"
        last_raw_mp4 = c_raw_mp4
        for stale_f in tmp_p.glob(stale_glob):
            stale_f.unlink(missing_ok=True)
        cmd = [
            str(vidu_bin),
            "--no-pipeline",
            "--model-root", str(model_root),
            "--image", str(teacher_img),
            "--audio", str(c_wav),
            "--duration", f"{c_dur:.1f}",
            "--exact-duration",
            "--avatar-size", "768", "1344",
            "--sage-attention", "all",
            "--prompt-file", str(c_prompt_f),
            "--output", str(c_raw_mp4),
        ]
        try:
            pr = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"Single-GPU Vidu S3 render timeout (600s) on chunk {ci}"}
        if pr.returncode != 0 or not c_raw_mp4.is_file():
            return {"ok": False, "error": f"Vidu rc={pr.returncode}: {(pr.stderr or pr.stdout)[-1200:]}"}
        try:
            chunk_start_frame = int(board_video_start_frame) + int(round(t0_c * fps))
            c_frames = _composite_studio_rvm(
                c_raw_mp4,
                Path(board_png),
                base_dir=base_dir,
                gpu_id=gpu_int,
                fps=fps,
                tv_power_on=(tv_power_on and ci == 0),
                tv_standby_label=tv_standby_label,
                tv_standby_badge=tv_standby_badge,
                tv_primary_rgb=tv_primary_rgb,
                studio_profile=studio_profile,
                board_video_mp4=board_video_mp4,
                board_video_start_frame=chunk_start_frame,
                subtitle_beats=None,
            )
        except Exception as exc:
            return {"ok": False, "error": f"RVM studio composite failed on chunk {ci}: {exc}"}
        if frames_bgr and len(c_frames) >= 2 and len(frames_bgr) >= 2 and board_video_mp4 is not None:
            # Zero-frame-drop 4-frame seam smooth keeps multi-chunk lip-sync and animated PPT strictly frame-locked
            tail0 = frames_bgr[-1].astype(np.float32)
            head1 = c_frames[0].astype(np.float32)
            frames_bgr[-2] = np.clip(frames_bgr[-2].astype(np.float32) * 0.85 + head1 * 0.15, 0, 255).astype(np.uint8)
            frames_bgr[-1] = np.clip(tail0 * 0.65 + head1 * 0.35, 0, 255).astype(np.uint8)
            c_frames[0] = np.clip(tail0 * 0.35 + head1 * 0.65, 0, 255).astype(np.uint8)
            c_frames[1] = np.clip(tail0 * 0.15 + c_frames[1].astype(np.float32) * 0.85, 0, 255).astype(np.uint8)
            frames_bgr.extend(c_frames)
        elif frames_bgr and len(c_frames) >= 6 and len(frames_bgr) >= 6:
            # Smooth 5-frame crossfade across chunk boundary
            xf = 5
            for k in range(xf):
                alpha = (k + 1) / float(xf + 1)
                frames_bgr[-xf + k] = np.clip(
                    frames_bgr[-xf + k].astype(np.float32) * (1.0 - alpha) + c_frames[k].astype(np.float32) * alpha,
                    0,
                    255,
                ).astype(np.uint8)
            frames_bgr.extend(c_frames[xf:])
        else:
            frames_bgr.extend(c_frames)

    motion = compute_person_motion_score(frames_bgr, fps=fps, lecturer_anchor_x_frac=anchor_x_frac)
    gaze_stability = compute_avatar_gaze_stability(
        frames_bgr,
        fps=fps,
        lecturer_anchor_x_frac=anchor_x_frac,
        screen_side=screen_side,
    )
    if subtitle_beats:
        floor_y_val = int(studio_profile.floor_y) if studio_profile is not None else TARGET_FLOOR_Y
        h_out = frames_bgr[0].shape[0]
        sub_top = min(h_out - 64, max(floor_y_val + 5, h_out - 76))
        sub_bot = h_out - 6
        for fi, fr_bgr in enumerate(frames_bgr):
            t_sub = fi / float(max(1, fps))
            sub_txt, sub_a = active_studio_subtitle(t_sub, subtitle_beats)
            if sub_txt and sub_a > 0.02:
                draw_studio_subtitle_ribbon(
                    fr_bgr,
                    sub_txt,
                    alpha=sub_a,
                    is_bgr=True,
                    band_top=sub_top,
                    band_bottom=sub_bot,
                )

    _encode_bgr_mp4(frames_bgr, out_p, fps=fps)
    strip_path = out_p.parent / f"{out_p.stem}_motion_strip.jpg"
    sample_idx = [min(len(frames_bgr) - 1, int(round(f * (len(frames_bgr) - 1)))) for f in (0.12, 0.38, 0.65, 0.90)]
    strip = np.hstack([cv2.resize(frames_bgr[i], (480, 270)) for i in sample_idx])
    cv2.imwrite(str(strip_path), strip)
    h, w = frames_bgr[0].shape[:2]
    return {
        "ok": True,
        "mp4_path": str(out_p),
        "raw_vidu_mp4": str(last_raw_mp4),
        "board_video_mp4": str(board_video_mp4) if board_video_mp4 else None,
        "motion_strip_jpg": str(strip_path),
        "frames": len(frames_bgr),
        "chunks_rendered": len(chunk_windows),
        "resolution": [w, h],
        "motion_score": motion,
        "gaze_stability": gaze_stability,
        "action_phrases_used": guarded_clip.action_phrases,
        "prompt_timeline": timeline,
        "guard_report": guard_rep.to_dict(),
    }
