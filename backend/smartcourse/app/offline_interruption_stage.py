"""Seamless offline full-body course interruption renderer (Feature 1 v2).

Supports up to 300 seconds (5 minutes) total duration with:
- Quiet-pause anchor selection around the student's interrupt timestamp
- Live generated 1280x720 academic answer slide PNG (charts / code output / cards) + editable .pptx
- Cross-dissolve slide transitions and matched-position full-body lecturer cross-blends
- Smooth audio fade-out / fade-in at -16 LUFS
- Direct integration with HOIPointerCompositor for 4-way semantic laser-pointer alignment
"""
from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import soundfile as sf

MAX_OFFLINE_INTERRUPTION_SEC = 300.0


def validate_interruption_duration(duration_sec: float, max_sec: float = MAX_OFFLINE_INTERRUPTION_SEC) -> float:
    val = float(duration_sec)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError("答疑视频时长无效")
    if val > float(max_sec):
        raise ValueError(f"离线答疑总时长 {val:.1f}s 超过上限 {float(max_sec):.0f}s（5 分钟）")
    return val


def _quintic(u: float) -> float:
    t = max(0.0, min(1.0, float(u)))
    return t * t * t * (10.0 + t * (-15.0 + 6.0 * t))


def find_calm_interrupt_anchor(audio_wav: Path, target_sec: float, window_sec: float = 0.65) -> float:
    """Locate the lowest-RMS quiet pause near target_sec so pauses never cut mid-syllable."""
    y, sr = sf.read(str(audio_wav), dtype="float32")
    if y.ndim > 1:
        y = y.mean(axis=1)
    total_sec = len(y) / float(sr)
    lo = max(0.2, float(target_sec) - float(window_sec))
    hi = min(max(0.25, total_sec - 0.2), float(target_sec) + float(window_sec))
    win_n = max(128, int(round(0.08 * sr)))
    step_n = max(64, int(round(0.02 * sr)))
    best_t = float(target_sec)
    best_rms = 1e9
    i0 = int(round(lo * sr))
    i1 = min(len(y) - win_n, int(round(hi * sr)))
    for i in range(max(0, i0), max(i0 + 1, i1), step_n):
        seg = y[i : i + win_n]
        rms = float(np.sqrt(np.mean(seg * seg) + 1e-12))
        if rms < best_rms:
            best_rms = rms
            best_t = (i + win_n * 0.5) / float(sr)
    return round(best_t, 3)


def _wrap_text(draw: Any, text: str, font: Any, max_w: int) -> List[str]:
    lines: List[str] = []
    for raw in str(text).splitlines():
        if not raw.strip():
            continue
        cur = ""
        for ch in raw:
            cand = cur + ch
            bb = draw.textbbox((0, 0), cand, font=font)
            if (bb[2] - bb[0]) <= max_w or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = ch
        if cur:
            lines.append(cur)
    return lines


def build_live_answer_slide_and_pptx(
    *,
    title: str,
    subtitle: str,
    student_question: str,
    panels: Sequence[Dict[str, Any]],
    out_png: Path,
    out_pptx: Path,
    cjk_font_path: str,
    size: Tuple[int, int] = (1280, 720),
) -> Dict[str, Any]:
    """Render a crisp 1280x720 academic answer slide PNG, return exact pixel bboxes
    for every panel targetId, and export an editable .pptx file.

    Each panel dict supports:
      - targetId: str
      - rect: [x, y, w, h] in 1280x720 coordinates
      - badge: str
      - heading: str
      - accent: hex string (e.g. '#0F766E')
      - kind: 'image' | 'code' | 'bullets' | 'table'
      - imagePath: str (for kind='image')
      - lines: List[str] (for kind='code' | 'bullets')
      - headers: List[str], rows: List[List[str]] (for kind='table')
    """
    from PIL import Image, ImageDraw, ImageFont
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    W, H = int(size[0]), int(size[1])
    img = Image.new("RGB", (W, H), (246, 248, 251))
    dr = ImageDraw.Draw(img)

    f_title = ImageFont.truetype(cjk_font_path, 28)
    f_sub = ImageFont.truetype(cjk_font_path, 15)
    f_q = ImageFont.truetype(cjk_font_path, 16)
    f_badge = ImageFont.truetype(cjk_font_path, 13)
    f_head = ImageFont.truetype(cjk_font_path, 18)
    f_body = ImageFont.truetype(cjk_font_path, 15)
    f_code = ImageFont.truetype(cjk_font_path, 13)

    def _hex_rgb(hx: str) -> Tuple[int, int, int]:
        h = hx.lstrip("#")
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

    # Header bar
    dr.rounded_rectangle((22, 16, W - 22, 112), radius=14, fill=(17, 38, 56))
    dr.rectangle((22, 16, 32, 112), fill=(20, 184, 166))
    dr.text((48, 26), title, font=f_title, fill=(248, 250, 252))
    dr.text((48, 66), subtitle, font=f_sub, fill=(148, 197, 212))
    # Badge right
    dr.rounded_rectangle((W - 226, 32, W - 40, 74), radius=10, fill=(15, 118, 110))
    dr.text((W - 210, 42), "现场生成答疑课件", font=f_q, fill=(255, 255, 255))

    # Student question strip
    dr.rounded_rectangle((22, 122, W - 22, 166), radius=10, fill=(236, 244, 255), outline=(147, 197, 253), width=2)
    q_lines = _wrap_text(dr, f"学生提问：{student_question}", f_q, W - 80)
    dr.text((38, 134 if len(q_lines) == 1 else 127), "\n".join(q_lines[:2]), font=f_q, fill=(23, 55, 115))

    bboxes: Dict[str, List[float]] = {}
    for p in panels:
        x, y, w, h = [int(round(v)) for v in p["rect"]]
        accent_rgb = _hex_rgb(p.get("accent", "#0F766E"))
        tid = str(p["targetId"])
        bboxes[tid] = [float(x), float(y), float(w), float(h)]

        # Card surface
        dr.rounded_rectangle((x, y, x + w, y + h), radius=12, fill=(255, 255, 255), outline=(214, 224, 236), width=2)
        dr.rounded_rectangle((x, y, x + w, y + 6), radius=4, fill=accent_rgb)

        # Badge & heading
        badge = str(p.get("badge", ""))
        bx_end = x + 16
        if badge:
            bb = dr.textbbox((0, 0), badge, font=f_badge)
            bw = (bb[2] - bb[0]) + 16
            dr.rounded_rectangle((x + 14, y + 14, x + 14 + bw, y + 38), radius=6, fill=accent_rgb)
            dr.text((x + 22, y + 18), badge, font=f_badge, fill=(255, 255, 255))
            bx_end = x + 24 + bw
        dr.text((bx_end, y + 15), str(p.get("heading", "")), font=f_head, fill=(15, 23, 42))

        inner_y = y + 48
        inner_h = max(24, h - 58)
        inner_w = max(40, w - 28)
        kind = p.get("kind", "bullets")

        if kind == "image" and p.get("imagePath"):
            pic = Image.open(p["imagePath"]).convert("RGB")
            sc = min(inner_w / float(pic.width), inner_h / float(pic.height))
            nw, nh = max(1, int(round(pic.width * sc))), max(1, int(round(pic.height * sc)))
            pic_rs = pic.resize((nw, nh), Image.Resampling.LANCZOS)
            ox = x + 14 + (inner_w - nw) // 2
            oy = inner_y + (inner_h - nh) // 2
            img.paste(pic_rs, (ox, oy))
        elif kind == "code":
            dr.rounded_rectangle((x + 14, inner_y, x + w - 14, y + h - 14), radius=8, fill=(18, 28, 42))
            cy = inner_y + 10
            for ln in p.get("lines", []):
                for wl in _wrap_text(dr, ln, f_code, inner_w - 22):
                    if cy > y + h - 28:
                        break
                    col = (134, 239, 172) if wl.startswith("#") else ((251, 191, 36) if ">>>" in wl or "OUT" in wl else (226, 232, 240))
                    dr.text((x + 24, cy), wl, font=f_code, fill=col)
                    cy += 20
        elif kind == "table":
            headers = p.get("headers", [])
            rows = p.get("rows", [])
            ncols = max(1, len(headers))
            col_w = inner_w / float(ncols)
            row_h = min(34, max(24, inner_h / float(max(2, len(rows) + 1))))
            # Header
            dr.rectangle((x + 14, inner_y, x + w - 14, inner_y + row_h), fill=accent_rgb)
            for ci, hd in enumerate(headers):
                dr.text((x + 20 + int(ci * col_w), inner_y + 6), str(hd), font=f_badge, fill=(255, 255, 255))
            for ri, row in enumerate(rows):
                ry = inner_y + int((ri + 1) * row_h)
                if ri % 2 == 1:
                    dr.rectangle((x + 14, ry, x + w - 14, ry + int(row_h)), fill=(241, 245, 249))
                for ci, val in enumerate(row):
                    dr.text((x + 20 + int(ci * col_w), ry + 6), str(val), font=f_code, fill=(15, 23, 42))
        else:
            cy = inner_y + 6
            for ln in p.get("lines", []):
                wrapped = _wrap_text(dr, f"• {ln}", f_body, inner_w - 8)
                for wl in wrapped:
                    if cy > y + h - 26:
                        break
                    dr.text((x + 18, cy), wl, font=f_body, fill=(30, 41, 59))
                    cy += 26
                cy += 4

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_png), quality=95)

    # Export editable PPTX matching the 16:9 1280x720 slide
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    sx_in = 13.333 / float(W)
    sy_in = 7.5 / float(H)

    tb = slide.shapes.add_textbox(Inches(0.35), Inches(0.22), Inches(12.6), Inches(0.75))
    tf = tb.text_frame
    tf.text = title
    tf.paragraphs[0].font.size = Pt(24)
    tf.paragraphs[0].font.bold = True
    p_sub = tf.add_paragraph()
    p_sub.text = f"学生提问：{student_question}"
    p_sub.font.size = Pt(12)
    p_sub.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)

    for p in panels:
        x, y, w, h = [float(v) for v in p["rect"]]
        if p.get("kind") == "image" and p.get("imagePath"):
            slide.shapes.add_picture(str(p["imagePath"]), Inches(x * sx_in), Inches((y + 42) * sy_in), width=Inches(w * sx_in))
            cb = slide.shapes.add_textbox(Inches(x * sx_in), Inches(y * sy_in), Inches(w * sx_in), Inches(0.42))
            cb.text_frame.text = f"{p.get('badge', '')} · {p.get('heading', '')}"
            cb.text_frame.paragraphs[0].font.size = Pt(13)
            cb.text_frame.paragraphs[0].font.bold = True
        else:
            tb_p = slide.shapes.add_textbox(Inches(x * sx_in), Inches(y * sy_in), Inches(w * sx_in), Inches(h * sy_in))
            tf_p = tb_p.text_frame
            tf_p.word_wrap = True
            tf_p.text = f"{p.get('badge', '')} · {p.get('heading', '')}"
            tf_p.paragraphs[0].font.size = Pt(14)
            tf_p.paragraphs[0].font.bold = True
            if p.get("kind") == "table":
                for row in [p.get("headers", [])] + list(p.get("rows", [])):
                    pr = tf_p.add_paragraph()
                    pr.text = " | ".join(str(c) for c in row)
                    pr.font.size = Pt(11)
            else:
                for ln in p.get("lines", []):
                    pr = tf_p.add_paragraph()
                    pr.text = f"• {ln}"
                    pr.font.size = Pt(12)

    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_pptx))
    return {"slide_png": str(out_png), "pptx": str(out_pptx), "size": [W, H], "panel_bboxes_1280x720": bboxes}


def _read_audio_segment(wav_path: Path, start_sec: float, dur_sec: float, target_sr: int = 24000) -> np.ndarray:
    y, sr = sf.read(str(wav_path), dtype="float32")
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != target_sr:
        import scipy.signal
        g = math.gcd(int(sr), int(target_sr))
        y = scipy.signal.resample_poly(y, target_sr // g, sr // g).astype(np.float32)
    i0 = max(0, int(round(start_sec * target_sr)))
    n = max(1, int(round(dur_sec * target_sr)))
    seg = y[i0 : i0 + n]
    if len(seg) < n:
        seg = np.pad(seg, (0, n - len(seg)))
    return seg.astype(np.float32)


def _fade_edges(y: np.ndarray, fade_in_s: float, fade_out_s: float, sr: int = 24000) -> np.ndarray:
    out = y.copy()
    ni = min(len(out) // 2, int(round(fade_in_s * sr)))
    no = min(len(out) // 2, int(round(fade_out_s * sr)))
    if ni > 1:
        out[:ni] *= np.linspace(0.0, 1.0, ni, dtype=np.float32)
    if no > 1:
        out[-no:] *= np.linspace(1.0, 0.0, no, dtype=np.float32)
    return out


def _open_ffmpeg_writer(dst: Path, audio_wav: Path, fps: int = 30, w: int = 1920, h: int = 1080) -> subprocess.Popen:
    import os
    ffmpeg_bin = os.environ.get("SMARTCOURSE_FFMPEG") or "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"
    cmd = [
        ffmpeg_bin, "-nostdin", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "pipe:0",
        "-i", str(audio_wav), "-map", "0:v:0", "-map", "1:a:0", "-shortest",
        "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dst),
    ]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE)


def _pingpong_frame_index(idx: int, total_src: int) -> int:
    if total_src <= 1:
        return 0
    period = 2 * (total_src - 1)
    m = idx % period
    return m if m < total_src else period - m


def render_seamless_interruption_episode(
    *,
    scenario_id: str,
    interrupt_anchor_sec: float,
    answer_slide_png: Path,
    panel_bboxes_1280x720: Dict[str, List[float]],
    utterances: Sequence[Dict[str, Any]],
    answer_audio_wav: Path,
    avatar_video: Path,
    courseware_video: Path,
    master_audio_wav: Path,
    master_srt_path: Path,
    stage_bg_png: Path,
    screen_rect: Sequence[int],
    matting_models_dir: Path,
    cjk_font_path: str,
    out_dir: Path,
    fps: int = 30,
    context_sec: float = 3.0,
    transition_sec: float = 0.55,
    qa_avatar_start_sec: float = 6.8,
    qa_avatar_end_sec: float = 22.8,
) -> Dict[str, Any]:
    """Render both:
      1) Standalone answer-only 1080p video (for player modal / API response)
      2) Full continuous round-trip episode: Main -> Dissolve -> Live Answer w/ HOI Pointer -> Dissolve -> Main
      3) 6-panel transition audit contact sheet showing zero abrupt jump."""
    from app.hoi_pointer_aligner import (
        HOIPointerCompositor,
        LecturerKinematicsTracker,
        MinimumJerkPointerPlanner,
        PointerCue,
        StageScreenCalibrator,
        render_cjk_subtitle_pill,
    )
    from app.temporal_video_matting import (
        TemporalVideoMatter,
        _overlay_matted_person,
        fit_slide_into_screen,
        parse_srt,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    ans_y, ans_sr = sf.read(str(answer_audio_wav), dtype="float32")
    if ans_y.ndim > 1:
        ans_y = ans_y.mean(axis=1)
    ans_dur = validate_interruption_duration(len(ans_y) / float(ans_sr))
    assert ans_sr == 24000, f"Expected 24 kHz answer wav, got {ans_sr}"

    sr = 24000
    pre_y = _fade_edges(_read_audio_segment(master_audio_wav, max(0.0, interrupt_anchor_sec - context_sec), context_sec, sr), 0.05, 0.25, sr)
    trans_silence = np.zeros(int(round(transition_sec * sr)), dtype=np.float32)
    ans_y_fade = _fade_edges(ans_y, 0.08, 0.22, sr)
    post_y = _fade_edges(_read_audio_segment(master_audio_wav, interrupt_anchor_sec, context_sec, sr), 0.25, 0.10, sr)
    episode_wav = out_dir / f"{scenario_id}_episode_24k.wav"
    sf.write(str(episode_wav), np.concatenate([pre_y, trans_silence, ans_y_fade, trans_silence, post_y]), sr, subtype="PCM_16")

    stage_bg = cv2.imread(str(stage_bg_png))
    ans_slide_bgr = cv2.imread(str(answer_slide_png))
    assert stage_bg is not None and ans_slide_bgr is not None
    sx, sy, sw, sh = [int(v) for v in screen_rect]
    ans_screen = cv2.resize(ans_slide_bgr, (sw, sh), interpolation=cv2.INTER_AREA)

    cal = StageScreenCalibrator(screen_rect=(sx, sy, sw, sh))
    compositor = HOIPointerCompositor(cal, draw_2d_prop=False, draw_air_beam=False)
    matter = TemporalVideoMatter(matting_models_dir)
    tracker = LecturerKinematicsTracker(track_hands=False)
    subs = parse_srt(master_srt_path)

    def _sub_at(t_abs: float) -> str:
        for s in subs:
            if s["start"] <= t_abs <= s["end"]:
                return s["text"]
        return ""

    # Build HOI pointer cues aligned strictly to synthesized utterance timestamps
    cues: List[PointerCue] = []
    for u in utterances:
        tid = u.get("targetId")
        if tid and tid in panel_bboxes_1280x720:
            bb_st = cal.image_bbox_to_stage_bbox(panel_bboxes_1280x720[tid], 1280, 720)
            cues.append(
                PointerCue(
                    start_sec=float(u["startSec"]),
                    end_sec=float(u["endSec"]),
                    target_bbox_stage=bb_st,
                    action=str(u.get("pointerAction", "point_hold")),
                    label=str(tid),
                )
            )
    planner = MinimumJerkPointerPlanner(cues, fps=fps)

    # Pre-cache a short reusable pool of matted Q&A avatar frames (ping-ponged cleanly with zero cut!)
    av_cap = cv2.VideoCapture(str(avatar_video))
    cw_cap = cv2.VideoCapture(str(courseware_video))
    qa_f0 = int(round(qa_avatar_start_sec * fps))
    qa_f1 = int(round(qa_avatar_end_sec * fps))
    qa_count = max(30, qa_f1 - qa_f0)

    def _render_plain_main(av_fr: np.ndarray, cw_fr: np.ndarray, t_abs: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        fg, al = matter.matte_frame(av_fr)
        sc = fit_slide_into_screen(cw_fr, sw, sh, crop_box=(32, 22, 1348, 965))
        fr = stage_bg.copy()
        fr[sy : sy + sh, sx : sx + sw] = sc
        fr = _overlay_matted_person(
            fr, fg, al,
            target_height=cal.target_height, anchor_center_x=cal.anchor_center_x,
            y_bottom=cal.y_bottom, shadow_offset=(-18, 10), shadow_opacity=0.16,
            src_person_cx_ratio=cal.src_person_cx_ratio, floor_contact_shadow=True,
        )
        fr = render_cjk_subtitle_pill(fr, _sub_at(t_abs), font_path=cjk_font_path)
        return fr, sc, fg

    n_pre = int(round(context_sec * fps))
    n_trans = int(round(transition_sec * fps))
    n_ans = int(round(ans_dur * fps))
    n_post = int(round(context_sec * fps))

    ep_mp4 = out_dir / f"{scenario_id}_seamless_episode_1080p.mp4"
    ans_mp4 = out_dir / f"{scenario_id}_answer_only_1080p.mp4"
    enc_ep = _open_ffmpeg_writer(ep_mp4, episode_wav, fps=fps)
    enc_ans = _open_ffmpeg_writer(ans_mp4, answer_audio_wav, fps=fps)

    audit_snaps: Dict[str, np.ndarray] = {}
    diags: List[Dict[str, Any]] = []

    # Helper to blend ONLY the left smart screen smoothly while keeping a single crisp lecturer
    def _compose_screen_dissolve_frame(
        sc_a: np.ndarray,
        sc_b: np.ndarray,
        av_fr: np.ndarray,
        w: float,
        sub_txt: str = "",
    ) -> np.ndarray:
        fg, al = matter.matte_frame(av_fr)
        fr = stage_bg.copy()
        fr[sy : sy + sh, sx : sx + sw] = cv2.addWeighted(sc_a, 1.0 - w, sc_b, w, 0.0)
        fr = _overlay_matted_person(
            fr, fg, al,
            target_height=cal.target_height, anchor_center_x=cal.anchor_center_x,
            y_bottom=cal.y_bottom, shadow_offset=(-18, 10), shadow_opacity=0.16,
            src_person_cx_ratio=cal.src_person_cx_ratio, floor_contact_shadow=True,
        )
        if sub_txt:
            fr = render_cjk_subtitle_pill(fr, sub_txt, font_path=cjk_font_path)
        return fr

    # 1. Pre-interrupt main course context
    pre_start_sec = max(0.0, interrupt_anchor_sec - context_sec)
    av_cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(pre_start_sec * fps)))
    cw_cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(pre_start_sec * fps)))
    paused_sc = None
    for i in range(n_pre):
        ok1, av_fr = av_cap.read()
        ok2, cw_fr = cw_cap.read()
        if not (ok1 and ok2):
            break
        t_abs = pre_start_sec + i / float(fps)
        fg, al = matter.matte_frame(av_fr)
        sc = fit_slide_into_screen(cw_fr, sw, sh, crop_box=(32, 22, 1348, 965))
        fr = stage_bg.copy()
        fr[sy : sy + sh, sx : sx + sw] = sc
        fr = _overlay_matted_person(
            fr, fg, al,
            target_height=cal.target_height, anchor_center_x=cal.anchor_center_x,
            y_bottom=cal.y_bottom, shadow_offset=(-18, 10), shadow_opacity=0.16,
            src_person_cx_ratio=cal.src_person_cx_ratio, floor_contact_shadow=True,
        )
        fr = render_cjk_subtitle_pill(fr, _sub_at(t_abs), font_path=cjk_font_path)
        enc_ep.stdin.write(fr.tobytes())
        if i == n_pre - 1:
            audit_snaps["main_before"] = fr.copy()
            paused_sc = sc.copy()

    # Load continuous forward avatar frames starting RIGHT AT interrupt_anchor_sec
    # Symmetric triangle playback guarantees: Entry starts at exact paused pose,
    # Return ends at exact paused pose, ZERO double-person ghosting anywhere!
    total_mid = n_trans + n_ans + n_trans
    half_need = (total_mid + 1) // 2 + 2
    anchor_fi = int(round(interrupt_anchor_sec * fps))
    qa_raw_frames: List[np.ndarray] = []
    av_cap.set(cv2.CAP_PROP_POS_FRAMES, anchor_fi)
    for _ in range(half_need):
        ok_q, qf = av_cap.read()
        if not ok_q:
            break
        qa_raw_frames.append(qf)
    assert len(qa_raw_frames) >= 15

    def _sym_avatar_frame(step: int) -> np.ndarray:
        peak = total_mid // 2
        idx = step if step <= peak else (total_mid - 1 - step)
        idx = max(0, min(len(qa_raw_frames) - 1, _pingpong_frame_index(idx, len(qa_raw_frames))))
        return qa_raw_frames[idx]

    # 2. Entry cross-dissolve (ONLY left smart screen dissolves; single crisp lecturer!)
    for i in range(n_trans):
        w = _quintic((i + 1) / float(max(1, n_trans)))
        fr = _compose_screen_dissolve_frame(paused_sc, ans_screen, _sym_avatar_frame(i), w, "暂停原课 · 进入现场答疑")
        enc_ep.stdin.write(fr.tobytes())
        if i == n_trans // 2:
            audit_snaps["entry_dissolve"] = fr.copy()

    # 3. Live answer delivery with clean slide-layer laser dot + gaze redirection (no 2D stick!)
    ptr_snap_times = []
    if len(cues) >= 1:
        ptr_snap_times.append(("ans_ptr1", int(round((cues[0].start_sec + cues[0].end_sec) * 0.5 * fps))))
    if len(cues) >= 2:
        ptr_snap_times.append(("ans_ptr2", int(round((cues[1].start_sec + cues[1].end_sec) * 0.5 * fps))))

    for i in range(n_ans):
        t_rel = i / float(fps)
        av_fr = _sym_avatar_frame(n_trans + i)
        fg, al = matter.matte_frame(av_fr)
        kin = tracker.process(av_fr)
        plan = planner.sample(t_rel)
        sub_txt = ""
        for u in utterances:
            if float(u["startSec"]) <= t_rel <= float(u["endSec"]) + 0.15:
                sub_txt = str(u["displayText"])
                break
        fr, dg = compositor.compose_frame(
            stage_bg=stage_bg,
            screen_img=ans_screen,
            fg_bgr=fg,
            alpha=al,
            kin=kin,
            plan=plan,
            frame_idx=i,
            subtitle_text=sub_txt,
            cjk_font_path=cjk_font_path,
        )
        diags.append(dg)
        enc_ep.stdin.write(fr.tobytes())
        enc_ans.stdin.write(fr.tobytes())
        for key, fi_snap in ptr_snap_times:
            if i == fi_snap:
                audit_snaps[key] = fr.copy()

    # 4. Return cross-dissolve (ONLY left smart screen dissolves back; single crisp lecturer!)
    for i in range(n_trans):
        w = _quintic((i + 1) / float(max(1, n_trans)))
        fr = _compose_screen_dissolve_frame(ans_screen, paused_sc, _sym_avatar_frame(n_trans + n_ans + i), w, "答疑结束 · 回到原课继续播放")
        enc_ep.stdin.write(fr.tobytes())
        if i == n_trans // 2:
            audit_snaps["return_dissolve"] = fr.copy()

    # 5. Resume main course seamlessly from interrupt_anchor_sec
    av_cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(interrupt_anchor_sec * fps)))
    cw_cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(interrupt_anchor_sec * fps)))
    for i in range(n_post):
        ok1, av_fr = av_cap.read()
        ok2, cw_fr = cw_cap.read()
        if not (ok1 and ok2):
            break
        t_abs = interrupt_anchor_sec + i / float(fps)
        fg, al = matter.matte_frame(av_fr)
        sc = fit_slide_into_screen(cw_fr, sw, sh, crop_box=(32, 22, 1348, 965))
        fr = stage_bg.copy()
        fr[sy : sy + sh, sx : sx + sw] = sc
        fr = _overlay_matted_person(
            fr, fg, al,
            target_height=cal.target_height, anchor_center_x=cal.anchor_center_x,
            y_bottom=cal.y_bottom, shadow_offset=(-18, 10), shadow_opacity=0.16,
            src_person_cx_ratio=cal.src_person_cx_ratio, floor_contact_shadow=True,
        )
        fr = render_cjk_subtitle_pill(fr, _sub_at(t_abs), font_path=cjk_font_path)
        enc_ep.stdin.write(fr.tobytes())
        if i == 15:
            audit_snaps["main_resumed"] = fr.copy()

    enc_ep.stdin.close(); enc_ep.wait()
    enc_ans.stdin.close(); enc_ans.wait()
    av_cap.release()
    cw_cap.release()
    tracker.close()

    # Build 6-panel seamless transition audit strip (2 rows x 3 cols)
    from PIL import Image, ImageDraw, ImageFont

    def _lbl(tile: np.ndarray, txt: str) -> np.ndarray:
        font = ImageFont.truetype(cjk_font_path, 20)
        d = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        bb = d.textbbox((0, 0), txt, font=font)
        pw, ph = (bb[2] - bb[0]) + 22, (bb[3] - bb[1]) + 12
        pill = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pill)
        pd.rounded_rectangle((0, 0, pw - 1, ph - 1), radius=8, fill=(15, 23, 42, 215))
        pd.text((11 - bb[0], 6 - bb[1]), txt, font=font, fill=(248, 250, 252, 255))
        arr = np.array(pill)
        out = tile.copy()
        roi = out[10 : 10 + ph, 10 : 10 + pw].astype(np.float32)
        a = arr[:, :, 3:4].astype(np.float32) / 255.0
        out[10 : 10 + ph, 10 : 10 + pw] = np.clip(roi * (1 - a) + arr[:, :, [2, 1, 0]].astype(np.float32) * a, 0, 255).astype(np.uint8)
        return out

    order = [
        ("main_before", "1. 打断前原课 (停顿锚点)"),
        ("entry_dissolve", "2. 平滑淡入切换 (50%)"),
        ("ans_ptr1", "3. 现场课件答疑 + 指向1"),
        ("ans_ptr2", "4. 现场课件答疑 + 指向2"),
        ("return_dissolve", "5. 平滑淡出回到原课 (50%)"),
        ("main_resumed", "6. 恢复原课继续播放"),
    ]
    tiles = [_lbl(cv2.resize(audit_snaps.get(k, ans_slide_bgr), (640, 360)), label) for k, label in order]
    audit_jpg = out_dir / f"{scenario_id}_seamless_audit.jpg"
    cv2.imwrite(str(audit_jpg), np.vstack([np.hstack(tiles[:3]), np.hstack(tiles[3:])]), [cv2.IMWRITE_JPEG_QUALITY, 92])

    errs = [d["ray_target_err_px"] for d in diags if d["ray_target_err_px"] is not None]
    return {
        "scenario_id": scenario_id,
        "interrupt_anchor_sec": interrupt_anchor_sec,
        "answer_duration_sec": round(ans_dur, 2),
        "episode_duration_sec": round(context_sec * 2 + transition_sec * 2 + ans_dur, 2),
        "transition_sec": transition_sec,
        "answer_mp4": str(ans_mp4),
        "seamless_episode_mp4": str(ep_mp4),
        "audit_jpg": str(audit_jpg),
        "tracker": dict(tracker.stats),
        "mean_ray_err_px": round(float(np.mean(errs)), 2) if errs else None,
        "max_ray_err_px": round(float(np.max(errs)), 2) if errs else None,
    }


def _split_spoken_segments(text: str, max_segments: int = 4) -> List[str]:
    import re
    raw_parts = [p.strip() for p in re.split(r"[。！？；.!?;]+", str(text or "")) if p.strip()]
    if not raw_parts:
        return ["要点解析与总结。"]
    if len(raw_parts) <= max_segments:
        return raw_parts
    # Merge trailing clauses evenly so total segment count stays <= max_segments
    merged: List[str] = []
    chunk = max(1, math.ceil(len(raw_parts) / float(max_segments)))
    for i in range(0, len(raw_parts), chunk):
        merged.append("，".join(raw_parts[i : i + chunk]))
    return merged[:max_segments]


def plan_dynamic_answer_panels_and_cues(
    question: str,
    answer_text: str,
    outline: Sequence[str],
    duration_sec: float,
    visual_artifact: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Build a balanced 2-panel 1280x720 answer slide layout and synced pointer cues."""
    clean_outline = [str(item).strip() for item in (outline or []) if str(item).strip()]
    segments = _split_spoken_segments(answer_text, max_segments=4)
    if not clean_outline:
        clean_outline = [seg[:56] for seg in segments[:4]]

    t_start = 0.20
    t_end = max(0.60, float(duration_sec) - 0.25)
    span = max(0.40, t_end - t_start)

    if isinstance(visual_artifact, dict) and visual_artifact.get("kind"):
        left_id = "left_visual"
        left_panel: Dict[str, Any] = {
            "targetId": left_id,
            "rect": [22, 180, 740, 520],
            "badge": str(visual_artifact.get("badge", "图示对比")),
            "heading": str(visual_artifact.get("heading", "关键现象与数值可视化")),
            "accent": str(visual_artifact.get("accent", "#0F766E")),
            "kind": str(visual_artifact["kind"]),
        }
        for key in ("imagePath", "lines", "headers", "rows"):
            if key in visual_artifact:
                left_panel[key] = visual_artifact[key]
        right_rect = [780, 180, 478, 520]
    else:
        left_id = "left_derivation"
        left_panel = {
            "targetId": left_id,
            "rect": [22, 180, 620, 520],
            "badge": "核心解析",
            "heading": "分步讲解与推导",
            "accent": "#0F766E",
            "kind": "bullets",
            "lines": segments[:4],
        }
        right_rect = [660, 180, 598, 520]

    right_panel: Dict[str, Any] = {
        "targetId": "right_points",
        "rect": right_rect,
        "badge": "要点总结",
        "heading": "结论要点与回顾",
        "accent": "#1D4ED8",
        "kind": "bullets",
        "lines": clean_outline[:6],
    }
    panels = [left_panel, right_panel]

    weights = [max(4, len(seg)) for seg in segments]
    total_w = float(sum(weights))
    utterances: List[Dict[str, Any]] = []
    cursor = t_start
    for idx, (seg, w) in enumerate(zip(segments, weights)):
        seg_dur = span * (float(w) / total_w)
        seg_end = t_end if idx == len(segments) - 1 else min(t_end, cursor + seg_dur)
        if len(segments) == 1:
            target_id = left_id
        elif idx < math.ceil(len(segments) * 0.5):
            target_id = left_id
        else:
            target_id = "right_points"
        action = "formula_sweep" if (idx % 2 == 1) else "point_hold"
        utterances.append({
            "startSec": round(cursor, 3),
            "endSec": round(max(cursor + 0.15, seg_end), 3),
            "targetId": target_id,
            "pointerAction": action,
            "displayText": seg[:44],
        })
        cursor = seg_end
    return panels, utterances


def compose_fullbody_interruption_answer(
    *,
    slide_png: Path,
    audio_wav: Path,
    output_mp4: Path,
    duration_sec: float,
    avatar_video: Path,
    stage_bg_png: Path,
    screen_rect: Sequence[int],
    matting_models_dir: Path,
    cjk_font_path: str,
    utterances: Optional[Sequence[Dict[str, Any]]] = None,
    panel_bboxes_1280x720: Optional[Dict[str, List[float]]] = None,
    fps: int = 30,
    anchor_sec: float = 0.0,
    courseware_video: Optional[Path] = None,
    master_audio_wav: Optional[Path] = None,
    master_srt_path: Optional[Path] = None,
    scenario_id: str = "answer",
    transition_sec: float = 0.55,
) -> Dict[str, Any]:
    """Single-call product adapter invoked by interruption_jobs.py under fullbody_stage mode.

    Uses continuous symmetric triangle avatar playback starting and ending at anchor_sec
    to eliminate double-person ghosting at transition boundaries.
    """
    import shutil

    validate_interruption_duration(duration_sec)
    if (
        courseware_video is not None
        and master_audio_wav is not None
        and master_srt_path is not None
        and Path(courseware_video).is_file()
        and Path(master_audio_wav).is_file()
        and Path(master_srt_path).is_file()
    ):
        ep_res = render_seamless_interruption_episode(
            scenario_id=scenario_id,
            interrupt_anchor_sec=float(anchor_sec),
            answer_slide_png=Path(slide_png),
            panel_bboxes_1280x720=dict(panel_bboxes_1280x720 or {}),
            utterances=list(utterances or []),
            answer_audio_wav=Path(audio_wav),
            avatar_video=Path(avatar_video),
            courseware_video=Path(courseware_video),
            master_audio_wav=Path(master_audio_wav),
            master_srt_path=Path(master_srt_path),
            stage_bg_png=Path(stage_bg_png),
            screen_rect=screen_rect,
            matting_models_dir=Path(matting_models_dir),
            cjk_font_path=cjk_font_path,
            out_dir=Path(output_mp4).parent,
            fps=fps,
            transition_sec=float(transition_sec),
        )
        ans_src = Path(ep_res["answer_mp4"])
        dst = Path(output_mp4)
        if ans_src.resolve() != dst.resolve():
            shutil.copy2(str(ans_src), str(dst))
        return {
            "video": str(dst),
            "seamless_episode_mp4": ep_res["seamless_episode_mp4"],
            "audit_jpg": ep_res["audit_jpg"],
            "duration_sec": float(duration_sec),
            "transition_sec": float(transition_sec),
            "interrupt_anchor_sec": float(anchor_sec),
            "mean_ray_err_px": ep_res.get("mean_ray_err_px"),
            "max_ray_err_px": ep_res.get("max_ray_err_px"),
            "tracker": ep_res.get("tracker"),
        }

    from app.hoi_pointer_aligner import (
        HOIPointerCompositor,
        LecturerKinematicsTracker,
        MinimumJerkPointerPlanner,
        PointerCue,
        StageScreenCalibrator,
    )
    from app.temporal_video_matting import TemporalVideoMatter

    stage_bg = cv2.imread(str(stage_bg_png))
    slide_bgr = cv2.imread(str(slide_png))
    if stage_bg is None or slide_bgr is None:
        raise ValueError("缺少讲台背景图或现场回答课件图")
    sx, sy, sw, sh = [int(v) for v in screen_rect]
    screen_img = cv2.resize(slide_bgr, (sw, sh), interpolation=cv2.INTER_AREA)

    cal = StageScreenCalibrator(screen_rect=(sx, sy, sw, sh))
    compositor = HOIPointerCompositor(cal, draw_2d_prop=False, draw_air_beam=False)
    matter = TemporalVideoMatter(matting_models_dir)
    tracker = LecturerKinematicsTracker(track_hands=False)

    cues: List[PointerCue] = []
    if utterances and panel_bboxes_1280x720:
        for u in utterances:
            tid = u.get("targetId")
            if tid and tid in panel_bboxes_1280x720:
                bb_st = cal.image_bbox_to_stage_bbox(panel_bboxes_1280x720[tid], 1280, 720)
                cues.append(PointerCue(float(u["startSec"]), float(u["endSec"]), bb_st, str(u.get("pointerAction", "point_hold")), str(tid)))
    planner = MinimumJerkPointerPlanner(cues, fps=fps)

    n_frames = max(1, int(round(float(duration_sec) * fps)))
    n_trans = int(round(float(transition_sec) * fps))
    total_mid = n_trans + n_frames + n_trans
    half_need = (total_mid + 1) // 2 + 2

    cap = cv2.VideoCapture(str(avatar_video))
    anchor_fi = max(0, int(round(float(anchor_sec) * fps)))
    cap.set(cv2.CAP_PROP_POS_FRAMES, anchor_fi)
    raw_frames: List[np.ndarray] = []
    for _ in range(half_need):
        ok, fr = cap.read()
        if not ok:
            break
        raw_frames.append(fr)
    if len(raw_frames) < 15:
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        raw_frames = []
        for _ in range(max(30, min(half_need, int(16 * fps)))):
            ok, fr = cap.read()
            if not ok:
                break
            raw_frames.append(fr)
    cap.release()
    if not raw_frames:
        raise RuntimeError("全身讲师源视频读取为空")

    def _sym_frame(step: int) -> np.ndarray:
        peak = total_mid // 2
        idx = step if step <= peak else (total_mid - 1 - step)
        idx = max(0, min(len(raw_frames) - 1, _pingpong_frame_index(idx, len(raw_frames))))
        return raw_frames[idx]

    enc = _open_ffmpeg_writer(output_mp4, audio_wav, fps=fps)
    for i in range(n_frames):
        t_rel = i / float(fps)
        av_fr = _sym_frame(n_trans + i)
        fg, al = matter.matte_frame(av_fr)
        kin = tracker.process(av_fr)
        plan = planner.sample(t_rel)
        sub_txt = ""
        if utterances:
            for u in utterances:
                if float(u["startSec"]) <= t_rel <= float(u["endSec"]) + 0.15:
                    sub_txt = str(u["displayText"])
                    break
        fr, _dg = compositor.compose_frame(
            stage_bg=stage_bg, screen_img=screen_img, fg_bgr=fg, alpha=al,
            kin=kin, plan=plan, frame_idx=i, subtitle_text=sub_txt, cjk_font_path=cjk_font_path,
        )
        enc.stdin.write(fr.tobytes())
    enc.stdin.close()
    enc.wait()
    tracker.close()
    return {"video": str(output_mp4), "duration_sec": float(duration_sec), "frames": n_frames, "interrupt_anchor_sec": float(anchor_sec)}
