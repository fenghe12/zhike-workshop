"""Module 4: Hard Programmatic Veto Gates + Zoomed-Crop Qwen4 VLM Audit + Bounded Auto-Repair Loop.

Satisfies Requirement #4:
- Hard programmatic veto gates (final vs orig SSIM/MAE, reveal progress, non-target ink overlap,
  target ink sharpness retention, AV sync ms) CANNOT be overridden by VLM optimism.
- Qwen4-35B-A3B-Strata VLM audit ALWAYS receives both full frame AND a 2.8x zoomed side-by-side
  local crop (Original Crop vs Cue Crop) and scores 5 explicit defect dimensions.
- Bounded retries (max_retries=2):
    Retry 1: automatic positioning/opacity/primitive adjustment
    Retry 2: safe-highlight downgrade (safe_bar)
  All initial defects, repair actions, degradations, and unresolved failures are recorded transparently.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from dev.sync_engine.contracts import NarrationSentence, SlideFeedbackRecord, SlideRevealPlan, VisualCueSpec, WordTimestamp
from dev.sync_engine.cue_renderer import estimate_ink_mask, norm_to_px_rect, render_slide_timeline_frames
from dev.sync_engine.gemini_client import call_gemini_json
from dev.sync_engine.voice_aligner import _extract_json_payload, _img_to_data_url, call_qwen4_chat, locate_keyword_time_s


def compute_ssim_and_mae(img_a: np.ndarray, img_b: np.ndarray) -> tuple[float, float, float]:
    """Compute windowed SSIM (luminance+contrast+structure), pixel MAE, and changed-pixel ratio (>14)."""
    if img_a.shape != img_b.shape:
        im_b = Image.fromarray(img_b).resize((img_a.shape[1], img_a.shape[0]), Image.LANCZOS)
        img_b = np.array(im_b, dtype=np.uint8)
    a_f = img_a.astype(np.float32)
    b_f = img_b.astype(np.float32)
    diff = np.abs(a_f - b_f)
    mae = float(np.mean(diff))
    max_ch_diff = np.max(diff, axis=2)
    changed_ratio = float(np.mean(max_ch_diff > 14.0))

    # Windowed SSIM via 8x8 block pooling on luminance (fast, exact, zero external scipy/skimage dependency)
    ga = 0.299 * a_f[:, :, 0] + 0.587 * a_f[:, :, 1] + 0.114 * a_f[:, :, 2]
    gb = 0.299 * b_f[:, :, 0] + 0.587 * b_f[:, :, 1] + 0.114 * b_f[:, :, 2]
    h, w = ga.shape
    bh, bw = h // 8, w // 8
    if bh < 2 or bw < 2:
        return 1.0 if mae < 1.0 else 0.0, mae, changed_ratio
    ga_b = ga[: bh * 8, : bw * 8].reshape(bh, 8, bw, 8).transpose(0, 2, 1, 3).reshape(bh * bw, 64)
    gb_b = gb[: bh * 8, : bw * 8].reshape(bh, 8, bw, 8).transpose(0, 2, 1, 3).reshape(bh * bw, 64)
    mu_a = np.mean(ga_b, axis=1)
    mu_b = np.mean(gb_b, axis=1)
    var_a = np.var(ga_b, axis=1)
    var_b = np.var(gb_b, axis=1)
    cov_ab = np.mean((ga_b - mu_a[:, None]) * (gb_b - mu_b[:, None]), axis=1)
    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2
    ssim_map = ((2.0 * mu_a * mu_b + c1) * (2.0 * cov_ab + c2)) / (
        (mu_a ** 2 + mu_b ** 2 + c1) * (var_a + var_b + c2) + 1e-12
    )
    return float(np.mean(ssim_map)), mae, changed_ratio


def _grad_strength(rgb: np.ndarray) -> np.ndarray:
    gray = 0.299 * rgb[:, :, 0].astype(np.float32) + 0.587 * rgb[:, :, 1].astype(np.float32) + 0.114 * rgb[:, :, 2].astype(np.float32)
    gx = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    gy = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    return gx + gy


def run_hard_programmatic_gates(
    plan: SlideRevealPlan,
    sentences: list[NarrationSentence],
    word_timestamps: list[WordTimestamp],
    reveal_schedule: list[dict[str, Any]],
    cues: list[VisualCueSpec],
    keyframes: dict[str, np.ndarray],
    total_dur_s: float,
) -> tuple[bool, list[str], dict[str, Any]]:
    """Evaluate 4 hard programmatic veto gates. Any failure blocks PASS regardless of VLM score."""
    viols: list[str] = []
    metrics: dict[str, Any] = {}

    orig_rgb = np.array(Image.open(plan.orig_ref_png).convert("RGB"), dtype=np.uint8)
    backdrop_rgb = np.array(Image.open(plan.state0_png).convert("RGB"), dtype=np.uint8)
    base_final = keyframes.get("base_final", keyframes.get("end", orig_rgb))

    # Gate 1: Final Base State vs Unmodified Original Ground-Truth SSIM / MAE / Changed Ratio
    # Note: If a native slide has explicit exit animations, check pre-exit union state captured in plan.final_vs_orig_*
    has_exit = any(st.effect_type == "exit" for st in plan.steps)
    if has_exit and plan.final_vs_orig_ssim > 0.0:
        ssim_val = plan.final_vs_orig_ssim
        mae_val = plan.final_vs_orig_mae
        ch_ratio = plan.final_vs_orig_changed_ratio
    else:
        ssim_val, mae_val, ch_ratio = compute_ssim_and_mae(base_final, orig_rgb)
    metrics["final_vs_orig_ssim"] = round(ssim_val, 5)
    metrics["final_vs_orig_mae"] = round(mae_val, 3)
    metrics["final_vs_orig_changed_ratio"] = round(ch_ratio, 5)

    if ssim_val < 0.985:
        viols.append(f"hard_gate_final_ssim_low:{ssim_val:.4f}<0.985")
    if mae_val > 3.5:
        viols.append(f"hard_gate_final_mae_high:{mae_val:.2f}>3.5")
    if ch_ratio > 0.015:
        viols.append(f"hard_gate_final_changed_ratio_high:{ch_ratio:.4f}>0.015")

    # Gate 1b: Stage 3 Breathing Release check — final rendered frame MUST return to clean full-bright slide!
    end_fr = keyframes.get("end")
    if end_fr is not None:
        rel_ssim, _, _ = compute_ssim_and_mae(end_fr, base_final)
        metrics["breathing_release_end_ssim"] = round(rel_ssim, 5)
        if rel_ssim < 0.990:
            viols.append(f"hard_gate_breathing_release_incomplete:{rel_ssim:.4f}<0.990")

    # Gate 2: Progressive Reveal Effectiveness (no dead/empty reveal steps)
    empty_steps = [st.step_id for st in plan.steps if st.delta_pixels < 60 and st.effect_type != "exit"]
    metrics["empty_reveal_steps"] = empty_steps
    if empty_steps:
        viols.append(f"hard_gate_empty_reveal_steps:{','.join(empty_steps)}")
    if reveal_schedule:
        last_rev_end = max(float(r["reveal_end_s"]) for r in reveal_schedule)
        metrics["last_reveal_end_s"] = round(last_rev_end, 3)
        if last_rev_end > total_dur_s + 0.05:
            viols.append(f"hard_gate_reveal_exceeds_audio:{last_rev_end:.2f}>{total_dur_s:.2f}")

    # Gate 3: Visual Cue Non-Target Ink Overlap & Target Legibility Retention
    h, w = orig_rgb.shape[:2]
    all_ink = estimate_ink_mask(orig_rgb, backdrop_rgb)
    cue_checks: list[dict[str, Any]] = []
    worst_overlap = 0.0
    worst_sharpness = 1.0

    for c in cues:
        kf_cue = keyframes.get(f"cue_{c.cue_id}")
        if kf_cue is None:
            continue

        # Hard Gate 3a: NEVER fire a visual cue onto empty blank air before text/element has revealed!
        # For step_00 (already visible on State 0), measure local ink contrast directly (do NOT subtract state0 from state0!).
        start_base = keyframes.get(f"cue_start_base_{c.cue_id}")
        if start_base is not None:
            tx0s, ty0s, tx1s, ty1s = norm_to_px_rect(c.target_bbox_norm, w, h, pad_px=4)
            bg_ref = None if c.target_step_id == "step_00" else (backdrop_rgb[ty0s:ty1s, tx0s:tx1s] if backdrop_rgb.shape == start_base.shape else None)
            s_ink = estimate_ink_mask(start_base[ty0s:ty1s, tx0s:tx1s], bg_ref)
            start_ink_px = int(np.sum(s_ink))
            if start_ink_px < 18:
                viols.append(f"hard_gate_cue_on_empty_target:{c.cue_id}:ink={start_ink_px}<18")

        # Hard Gate 3b: NEVER allow clean_underline on oversized multi-object/multi-line boxes
        if c.primitive == "clean_underline" and float(c.target_bbox_norm[3]) > 0.125:
            viols.append(f"hard_gate_underline_oversized_box:{c.cue_id}:h={c.target_bbox_norm[3]:.3f}>0.125")

        # Use the exact underlying base frame captured right before apply_visual_cue() at t_peak!
        clean_base = keyframes.get(f"cue_base_{c.cue_id}")
        if clean_base is None:
            step_match = next((st for st in plan.steps if st.step_id == c.target_step_id), None)
            clean_base = np.array(Image.open(step_match.state_png_path).convert("RGB"), dtype=np.uint8) if (step_match and Path(step_match.state_png_path).is_file()) else orig_rgb
        if clean_base.shape != kf_cue.shape:
            clean_base = np.array(Image.fromarray(clean_base).resize((kf_cue.shape[1], kf_cue.shape[0]), Image.LANCZOS), dtype=np.uint8)

        # For non-destructive spotlight_focus & figure_module_lightup, verify target stays 100% sharp & bright!
        if c.primitive in ("soft_focus_zoom", "figure_module_lightup"):
            t_x0, t_y0, t_x1, t_y1 = norm_to_px_rect(c.target_bbox_norm, w, h, pad_px=0)
            t_ink = all_ink[t_y0:t_y1, t_x0:t_x1]
            if int(np.sum(t_ink)) >= 20:
                g_base = _grad_strength(clean_base[t_y0:t_y1, t_x0:t_x1])
                g_cue = _grad_strength(kf_cue[t_y0:t_y1, t_x0:t_x1])
                sharp_ratio = float(np.mean(g_cue[t_ink])) / float(max(1e-3, np.mean(g_base[t_ink])))
            else:
                sharp_ratio = 1.0
            base_luma = float(np.mean(clean_base[t_y0:t_y1, t_x0:t_x1]))
            cue_luma = float(np.mean(kf_cue[t_y0:t_y1, t_x0:t_x1]))
            luma_ratio = cue_luma / float(max(1.0, base_luma)) if base_luma > 15.0 else 1.0
            worst_sharpness = min(worst_sharpness, sharp_ratio)
            cue_checks.append(
                {
                    "cue_id": c.cue_id,
                    "primitive": c.primitive,
                    "target_sharpness_retention": round(sharp_ratio, 4),
                    "target_luma_retention": round(luma_ratio, 4),
                }
            )
            if sharp_ratio < 0.88:
                viols.append(f"hard_gate_spotlight_target_sharpness_drop:{c.cue_id}:{sharp_ratio:.3f}<0.88")
            if luma_ratio < 0.90:
                viols.append(f"hard_gate_spotlight_target_dimmed:{c.cue_id}:{luma_ratio:.3f}<0.90")
            continue

        # Measure inner cue ink sharpness & local non-target overlap strictly inside the outer bright block
        # (outer spotlight gently dims outside area by ~28% by design; check inner cue doesn't blur target or touch neighbor ink!)
        # When the outer spotlight window was tightened around target_bbox_norm (e.g. a single concluding paragraph inside
        # a full-slide single textbox), evaluate inner-cue painting strictly inside the ACTUAL spotlight bright zone
        # (expanded slightly around target_bbox_norm) so outer spotlight dimming on distant dimmed lines isn't miscounted as inner cue overlap!
        ob = c.outer_block_bbox_norm if (c.outer_block_bbox_norm and len(c.outer_block_bbox_norm) == 4 and c.outer_block_bbox_norm[2] > 0.02) else c.target_bbox_norm
        ob_area = float(ob[2]) * float(ob[3])
        tb_area = float(c.target_bbox_norm[2]) * float(c.target_bbox_norm[3])
        if ob_area > 0.50 and tb_area < 0.18:
            ob = c.target_bbox_norm
        ox0, oy0, ox1, oy1 = norm_to_px_rect(ob, w, h, pad_px=max(14, c.pad_px + 10))
        diff_map = np.max(np.abs(kf_cue.astype(np.int16) - clean_base.astype(np.int16)), axis=2)
        in_outer_mask = np.zeros((h, w), dtype=bool)
        in_outer_mask[oy0:oy1, ox0:ox1] = True
        cue_painted = (diff_map > 14) & in_outer_mask
        painted_px = int(np.sum(cue_painted))

        allow_mask = np.zeros((h, w), dtype=bool)
        if c.target_bboxes_norm and len(c.target_bboxes_norm) >= 2:
            for bb_sub in c.target_bboxes_norm:
                sx0, sy0, sx1, sy1 = norm_to_px_rect(bb_sub, w, h, pad_px=max(6, c.pad_px + 2))
                allow_mask[sy0:sy1, sx0:sx1] = True
        else:
            tx0, ty0, tx1, ty1 = norm_to_px_rect(c.target_bbox_norm, w, h, pad_px=max(8, c.pad_px + 4))
            allow_mask[ty0:ty1, tx0:tx1] = True

        # Use crisp text/edge ink gradient rather than flat shaded table backgrounds so neighboring cell fills
        # do not trigger false-positive "text overlap" failures!
        cur_ink = _grad_strength(clean_base) > 38.0
        non_target_ink = cur_ink & in_outer_mask & (~allow_mask)
        overlap_px = int(np.sum(cue_painted & non_target_ink))
        overlap_ratio = overlap_px / float(max(1, painted_px))
        worst_overlap = max(worst_overlap, overlap_ratio)

        # Target ink sharpness retention inside target rect (multiply highlight must keep dark ink >= 85% sharp!)
        t_x0, t_y0, t_x1, t_y1 = norm_to_px_rect(c.target_bbox_norm, w, h, pad_px=0)
        t_ink = all_ink[t_y0:t_y1, t_x0:t_x1]
        if int(np.sum(t_ink)) >= 20:
            g_base = _grad_strength(clean_base[t_y0:t_y1, t_x0:t_x1])
            g_cue = _grad_strength(kf_cue[t_y0:t_y1, t_x0:t_x1])
            sharp_ratio = float(np.mean(g_cue[t_ink])) / float(max(1e-3, np.mean(g_base[t_ink])))
        else:
            sharp_ratio = 1.0
        worst_sharpness = min(worst_sharpness, sharp_ratio)

        cue_checks.append(
            {
                "cue_id": c.cue_id,
                "primitive": c.primitive,
                "painted_px": painted_px,
                "non_target_ink_overlap_ratio": round(overlap_ratio, 4),
                "target_sharpness_retention": round(sharp_ratio, 4),
            }
        )
        if overlap_ratio > 0.045:
            viols.append(f"hard_gate_cue_non_target_ink_overlap:{c.cue_id}:{overlap_ratio:.3f}>0.045")
        if sharp_ratio < 0.82:
            viols.append(f"hard_gate_cue_target_sharpness_drop:{c.cue_id}:{sharp_ratio:.3f}<0.82")

    metrics["cue_checks"] = cue_checks
    metrics["max_non_target_ink_overlap_ratio"] = round(worst_overlap, 4)
    metrics["min_target_sharpness_retention"] = round(worst_sharpness, 4)

    # Gate 4: Audio-Visual Sync Error (ms) strictly checked against DP-aligned keyword & sentence bounds
    sent_by_idx = {s.sentence_idx: s for s in sentences}
    max_sync_err_ms = 0.0
    for c in cues:
        s = sent_by_idx.get(c.sentence_idx)
        if s is None:
            continue
        if c.start_s < s.start_s - 0.10 or c.start_s > s.end_s + 0.10:
            viols.append(f"hard_gate_cue_outside_sentence:{c.cue_id}:{c.start_s:.2f}not_in[{s.start_s:.2f},{s.end_s:.2f}]")
        expected_kw = locate_keyword_time_s(s, word_timestamps, c.anchor_keyword, lead_s=0.08)
        if c.primitive == "figure_module_lightup" or c.downgraded_from == "figure_module_lightup":
            expected_t = min(expected_kw, s.start_s + 0.45)
        else:
            speech_end_s = s.start_s + max(0.35, s.audio_dur_s)
            kw_pos_ch = s.subtitle_text.find(c.anchor_keyword) if c.anchor_keyword else -1
            if (kw_pos_ch > 0) and ("、" in s.subtitle_text[:kw_pos_ch]) and (expected_kw - s.start_s) > 1.25:
                expected_t = max(s.start_s + 1.25, min(expected_kw, speech_end_s - 1.15))
            else:
                expected_t = min(expected_kw, s.start_s + 1.25)
        # Allow waiting until target reveal completes (+100ms Stage 1 restraint), including multi-step reveals on the same sentence
        rev_ends = [
            float(r["reveal_end_s"])
            for r in reveal_schedule
            if r["step_id"] == c.target_step_id
            or (r.get("sentence_idx") == c.sentence_idx and float(r["reveal_end_s"]) <= s.start_s + 1.2)
        ]
        rev_end = max(rev_ends) if rev_ends else (expected_t - 0.10)
        expected_eff = max(expected_t, rev_end + 0.10) if c.target_step_id != "step_00" else expected_t
        err_ms = abs(c.start_s - expected_eff) * 1000.0
        max_sync_err_ms = max(max_sync_err_ms, err_ms)
        if err_ms > 250.0:
            viols.append(f"hard_gate_av_sync_drift:{c.cue_id}:{err_ms:.0f}ms>250ms")
    metrics["max_av_sync_error_ms"] = round(max_sync_err_ms, 1)

    return len(viols) == 0, viols, metrics


def build_zoomed_vlm_audit_sheet(
    orig_rgb: np.ndarray,
    action_rgb: np.ndarray,
    cue: VisualCueSpec | None,
    out_path: Path,
) -> Path:
    """Create a 2-panel VLM inspection image:
    Top: full rendered action frame (960px wide).
    Bottom: 2.8x zoomed local side-by-side crop (Left = Unmodified Original, Right = Active Cue).
    """
    h, w = orig_rgb.shape[:2]
    top_w = 960
    top_h = int(round(h * top_w / float(w)))
    top_im = Image.fromarray(action_rgb).resize((top_w, top_h), Image.LANCZOS)

    if cue is not None and cue.target_bbox_norm[2] > 0.01 and cue.target_bbox_norm[3] > 0.01:
        x0, y0, x1, y1 = norm_to_px_rect(cue.target_bbox_norm, w, h, pad_px=48)
    else:
        x0, y0, x1, y1 = int(w * 0.15), int(h * 0.25), int(w * 0.85), int(h * 0.75)

    # Ensure sensible crop aspect around cue so magnified text/digits are crystal clear
    cw = max(180, x1 - x0)
    ch = max(120, y1 - y0)
    cx = 0.5 * (x0 + x1)
    cy = 0.5 * (y0 + y1)
    x0 = max(0, int(round(cx - 0.55 * cw)))
    x1 = min(w, int(round(cx + 0.55 * cw)))
    y0 = max(0, int(round(cy - 0.60 * ch)))
    y1 = min(h, int(round(cy + 0.60 * ch)))

    half_w = top_w // 2 - 6
    crop_h = min(380, max(180, int(round((y1 - y0) * half_w / float(max(1, x1 - x0))))))
    crop_orig = Image.fromarray(orig_rgb[y0:y1, x0:x1]).resize((half_w, crop_h), Image.LANCZOS)
    crop_act = Image.fromarray(action_rgb[y0:y1, x0:x1]).resize((half_w, crop_h), Image.LANCZOS)

    header_h = 28
    canvas = Image.new("RGB", (top_w, top_h + header_h + crop_h + 10), (24, 28, 36))
    canvas.paste(top_im, (0, 0))
    dr = ImageDraw.Draw(canvas)
    dr.text((10, top_h + 6), "ZOOM LEFT: Unmodified Original Crop", fill=(210, 225, 245))
    dr.text((half_w + 18, top_h + 6), f"ZOOM RIGHT: Rendered Cue ({cue.primitive if cue else 'none'})", fill=(255, 225, 140))
    canvas.paste(crop_orig, (2, top_h + header_h))
    canvas.paste(crop_act, (half_w + 10, top_h + header_h))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, quality=92)
    return out_path


def audit_rendered_mp4_gemini(
    mp4_path: Path,
    *,
    slide_num: int,
    sentences: list[NarrationSentence],
    cues: list[VisualCueSpec],
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
) -> tuple[bool, list[str], dict[str, Any]]:
    """Direct full-video+audio+subtitle audit via `gemini-helium` API on the final rendered MP4!"""
    script_lines = [
        f"[{s.start_s:.1f}s-{s.end_s:.1f}s] ({s.cue_primitive}) {s.subtitle_text}"
        for s in sentences
    ]
    prompt = (
        f"你是极其严格的高校精品慕课成片质检审核员。请完整观看并收听这段第 {slide_num} 页的最终成片 MP4（包含画面、动态引导、底部字幕和讲师语音）。\n"
        "本页规划讲稿：\n" + "\n".join(script_lines) + "\n\n"
        "请逐项按 0–5 严重度打分（0=完全合格，1=极轻微可接受，2=明显缺陷必须修复，3–5=严重错误）：\n"
        "1. av_sync_drift: 讲师语音、逐步出现动画与视觉高亮是否明显脱节或错位？\n"
        "2. misaligned_cue: 荧光扫亮、下划线、极细外框或逐模块点亮是否指错了行/模块/区域？\n"
        "3. text_or_subtitle_occlusion: 视觉提示或底部字幕带是否遮挡、裁切或糊掉了文字、表格、数字或曲线？\n"
        "4. empty_or_premature_cue: 是否在文字尚未显现前就提前画空框/空高亮？\n"
        "5. transition_or_flicker_glitch: 过渡句是否乱画无关高亮，或外层聚光是否发生刺眼闪烁？\n"
        "6. visual_quality_and_cropping: 是否出现画面缩放裁切、红点激光、粗实心丑框、穿图长线或错字移位？\n"
        "只输出合法 JSON：\n"
        '{"scores": {"av_sync_drift": 0, "misaligned_cue": 0, "text_or_subtitle_occlusion": 0, '
        '"empty_or_premature_cue": 0, "transition_or_flicker_glitch": 0, "visual_quality_and_cropping": 0}, '
        '"defects": [], "brief_note": "..."}'
    )
    try:
        parsed = call_gemini_json(
            prompt=prompt,
            video_path=mp4_path,
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=0.05,
            max_output_tokens=700,
        )
        scores = parsed.get("scores") if isinstance(parsed, dict) else {}
        if not isinstance(scores, dict):
            scores = {}
        defects: list[str] = []
        for dim in (
            "av_sync_drift",
            "misaligned_cue",
            "text_or_subtitle_occlusion",
            "empty_or_premature_cue",
            "transition_or_flicker_glitch",
            "visual_quality_and_cropping",
        ):
            sc = int(scores.get(dim, 0))
            if sc >= 2:
                defects.append(f"helium_mp4_{dim}:score={sc}")
        return len(defects) == 0, defects, {
            "backend": "gemini-helium-mp4",
            "scores": scores,
            "note": str(parsed.get("brief_note", "")) if isinstance(parsed, dict) else "",
        }
    except Exception as exc:
        return False, [f"helium_mp4_audit_error:{exc}"], {"backend": "gemini-helium-mp4", "scores": {}, "note": str(exc)}


def run_qwen4_vlm_checklist_audit(
    audit_sheet_path: Path,
    *,
    slide_num: int,
    sentence_text: str,
    cue: VisualCueSpec | None,
    qwen4_base_url: str,
    qwen4_model: str = "qwen4-35b-a3b-ultra",
) -> tuple[bool, list[str], dict[str, Any]]:
    """Strict 5-dimension checklist visual inspection using Qwen4-35B-A3B-Strata on full + zoomed crop."""
    cue_desc = f"{cue.primitive} (keyword={cue.anchor_keyword})" if cue else "no_cue_reveal_only"
    prompt = (
        f"你是严格的课件视频视觉质检审核员。请仔细检查这张拼图（上方是第 {slide_num} 页全帧，左下是未改原图局部放大，右下是叠加视觉提示后的局部放大）。\n"
        f"当前讲稿：「{sentence_text}」\n"
        f"当前视觉提示类型：{cue_desc}\n"
        "请逐项按 0–5 严重度打分（0=完全正常，1=轻微可接受，2=明显缺陷须修复，3–5=严重错误）：\n"
        "1. misaligned_cue: 高亮/下划线/框选是否偏位、指错行或套住无关区域？\n"
        "2. text_or_number_occlusion: 高亮色块、线条或边框是否压住/遮挡/模糊了文字、数字、公式符号或曲线？\n"
        "3. element_overlap_or_shift: 对比左下原图与右下渲染图，是否出现文字叠字、位置错移、丢字或灰边残影？\n"
        "4. visual_clutter_or_contrast: 是否画面杂乱、对比度太差、出现穿字丑连线？\n"
        "5. speech_visual_mismatch: 当前呈现和强调的画面区域是否与讲稿内容明显脱节？\n"
        "只输出合法 JSON：\n"
        '{"scores": {"misaligned_cue": 0, "text_or_number_occlusion": 0, "element_overlap_or_shift": 0, '
        '"visual_clutter_or_contrast": 0, "speech_visual_mismatch": 0}, "defects": [], "brief_note": "..."}'
    )
    try:
        resp = call_qwen4_chat(
            base_url=qwen4_base_url,
            model_name=qwen4_model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": _img_to_data_url(audit_sheet_path, max_side=1100)}},
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
            max_tokens=500,
            temperature=0.05,
        )
        parsed = _extract_json_payload(resp)
        scores = parsed.get("scores") if isinstance(parsed, dict) else {}
        if not isinstance(scores, dict):
            scores = {}
        defects: list[str] = []
        for dim in (
            "misaligned_cue",
            "text_or_number_occlusion",
            "element_overlap_or_shift",
            "visual_clutter_or_contrast",
            "speech_visual_mismatch",
        ):
            sc = int(scores.get(dim, 0))
            if sc >= 2:
                defects.append(f"vlm_{dim}:score={sc}")
        return len(defects) == 0, defects, {"scores": scores, "note": str(parsed.get("brief_note", "")) if isinstance(parsed, dict) else ""}
    except Exception as exc:
        return False, [f"vlm_audit_error:{exc}"], {"scores": {}, "note": str(exc)}


def _apply_auto_repair(
    cues: list[VisualCueSpec],
    prog_viols: list[str],
    vlm_defects: list[str],
    retry_round: int,
) -> tuple[list[VisualCueSpec], list[str], list[str]]:
    """Deterministically adjust cue style/placement on retry 1, or downgrade to safe_bar on retry 2."""
    new_cues = copy.deepcopy(cues)
    actions: list[str] = []
    degraded: list[str] = []

    all_issues = " ".join(prog_viols + vlm_defects)
    # Identify specifically offending cue IDs so clean cues on the same slide are NEVER needlessly downgraded!
    bad_ids = {c.cue_id for c in new_cues if c.cue_id in all_issues}
    target_cues = [c for c in new_cues if (not bad_ids or c.cue_id in bad_ids)]

    if retry_round == 1:
        for c in target_cues:
            if "occlusion" in all_issues or "sharpness" in all_issues:
                old_prim = c.primitive
                if c.primitive == "multiply_highlight":
                    c.opacity = max(0.24, c.opacity - 0.12)
                    c.pad_px = max(2, c.pad_px - 2)
                    actions.append(f"retry1:{c.cue_id}:reduce_highlight_opacity_to_{c.opacity:.2f}")
                elif float(c.target_bbox_norm[3]) <= 0.105:
                    c.downgraded_from = old_prim
                    c.primitive = "clean_underline"
                    c.backref_bbox_norm = None
                    actions.append(f"retry1:{c.cue_id}:switch_{old_prim}_to_clean_underline")
                else:
                    c.opacity = max(0.24, c.opacity - 0.12)
                    c.pad_px = 2
                    actions.append(f"retry1:{c.cue_id}:soften_highlight_opacity_{c.opacity:.2f}")
            elif "underline_oversized_box" in all_issues and c.primitive == "clean_underline":
                c.downgraded_from = "clean_underline"
                c.primitive = "multiply_highlight"
                c.pad_px = 3
                actions.append(f"retry1:{c.cue_id}:replace_oversized_underline_with_multiply_highlight")
            elif "overlap" in all_issues or "misaligned" in all_issues or "clutter" in all_issues:
                c.backref_bbox_norm = None
                c.pad_px = 2
                c.opacity = max(0.24, c.opacity - 0.10)
                actions.append(f"retry1:{c.cue_id}:tighten_pad_2px_opacity_{c.opacity:.2f}")
            else:
                c.opacity = max(0.24, c.opacity - 0.08)
                c.pad_px = max(2, c.pad_px - 2)
                actions.append(f"retry1:{c.cue_id}:conservative_tighten")
    else:
        # Retry 2: safe-mode downgrade ONLY for still-failing cues on this slide
        for c in target_cues:
            if c.primitive != "safe_bar":
                c.downgraded_from = c.primitive
                c.primitive = "safe_bar"
                c.backref_bbox_norm = None
                c.downgrade_reason = "retry2_safe_bar_fallback"
                actions.append(f"retry2:{c.cue_id}:downgrade_{c.downgraded_from}_to_safe_bar")
                degraded.append(f"{c.cue_id}:{c.downgraded_from}->safe_bar")

    return new_cues, actions, degraded


def render_with_feedback_loop(
    plan: SlideRevealPlan,
    sentences: list[NarrationSentence],
    word_timestamps: list[WordTimestamp],
    reveal_schedule: list[dict[str, Any]],
    cues: list[VisualCueSpec],
    total_dur_s: float,
    *,
    out_dir: Path,
    qwen4_base_url: str | None = None,
    qwen4_model: str = "qwen4-35b-a3b-ultra",
    fps: int = 24,
    max_retries: int = 2,
) -> tuple[list[np.ndarray], list[VisualCueSpec], SlideFeedbackRecord, dict[str, Any]]:
    """Execute render -> hard programmatic veto gates -> zoomed-crop Qwen4 VLM audit -> bounded repair."""
    out_dir.mkdir(parents=True, exist_ok=True)
    orig_rgb = np.array(Image.open(plan.orig_ref_png).convert("RGB"), dtype=np.uint8)
    sent_by_idx = {s.sentence_idx: s for s in sentences}

    cur_cues = copy.deepcopy(cues)
    initial_prog_viols: list[str] = []
    initial_vlm_defects: list[str] = []
    repair_actions: list[str] = []
    degraded_items: list[str] = list(plan.degraded_notes)

    final_frames: list[np.ndarray] = []
    final_kfs: dict[str, np.ndarray] = {}
    final_stats: dict[str, Any] = {}
    final_prog_ok = False
    final_prog_viols: list[str] = []
    final_prog_metrics: dict[str, Any] = {}
    final_vlm_ok = True
    final_vlm_defects: list[str] = []
    final_vlm_scores: dict[str, Any] = {}
    retries_used = 0

    for attempt in range(max_retries + 1):
        frames, kfs, stats = render_slide_timeline_frames(plan, reveal_schedule, cur_cues, total_dur_s, fps=fps)
        prog_ok, prog_viols, prog_metrics = run_hard_programmatic_gates(
            plan, sentences, word_timestamps, reveal_schedule, cur_cues, kfs, total_dur_s
        )

        # Pick the primary cue frame (or mid frame if slide has no cues) for zoomed-crop VLM audit
        audit_cue = cur_cues[0] if cur_cues else None
        if audit_cue is not None:
            # Prefer a non-trivial cue if available
            for c in cur_cues:
                if c.primitive in ("outer_frame_and_backref", "multiply_highlight", "soft_focus_zoom"):
                    audit_cue = c
                    break
        action_rgb = kfs.get(f"cue_{audit_cue.cue_id}", kfs["mid"]) if audit_cue else kfs["mid"]
        audit_sheet = out_dir / f"slide_{plan.slide_num:02d}_audit_try{attempt}.jpg"
        build_zoomed_vlm_audit_sheet(orig_rgb, action_rgb, audit_cue, audit_sheet)

        if qwen4_base_url:
            sent_txt = sent_by_idx[audit_cue.sentence_idx].subtitle_text if (audit_cue and audit_cue.sentence_idx in sent_by_idx) else (sentences[0].subtitle_text if sentences else "")
            vlm_ok, vlm_defects, vlm_info = run_qwen4_vlm_checklist_audit(
                audit_sheet,
                slide_num=plan.slide_num,
                sentence_text=sent_txt,
                cue=audit_cue,
                qwen4_base_url=qwen4_base_url,
                qwen4_model=qwen4_model,
            )
        else:
            vlm_ok, vlm_defects, vlm_info = True, [], {"scores": {}, "note": "vlm_disabled_offline_unit_test"}

        if attempt == 0:
            initial_prog_viols = list(prog_viols)
            initial_vlm_defects = list(vlm_defects)

        final_frames = frames
        final_kfs = kfs
        final_stats = stats
        final_prog_ok = prog_ok
        final_prog_viols = prog_viols
        final_prog_metrics = prog_metrics
        final_vlm_ok = vlm_ok
        final_vlm_defects = vlm_defects
        final_vlm_scores = vlm_info

        # Record any arc clean-channel downgrades that happened inside cue_renderer
        for ev in stats.get("cue_runtime_events", []):
            if ev.get("downgraded_arc"):
                tag = f"{ev['cue_id']}:backref_arc_downgraded_to_dual_frame"
                if tag not in degraded_items:
                    degraded_items.append(tag)

        if prog_ok and vlm_ok:
            break

        if attempt < max_retries:
            retries_used = attempt + 1
            cur_cues, acts, degs = _apply_auto_repair(cur_cues, prog_viols, vlm_defects, retry_round=attempt + 1)
            repair_actions.extend(acts)
            degraded_items.extend(degs)

    # Save final keyframes
    kf_paths: dict[str, str] = {}
    for kname in ("start", "mid", "end"):
        if kname in final_kfs:
            kp = out_dir / f"slide_{plan.slide_num:02d}_{kname}.png"
            Image.fromarray(final_kfs[kname]).save(kp)
            kf_paths[kname] = str(kp)
    kf_paths["audit_sheet"] = str(out_dir / f"slide_{plan.slide_num:02d}_audit_try{retries_used}.jpg")

    if final_prog_ok and final_vlm_ok:
        if retries_used == 0:
            status = "passed"
        elif any("safe_bar" in d for d in degraded_items):
            status = "degraded_passed"
        else:
            status = "passed_after_repair"
    else:
        status = "unresolved_failed"

    record = SlideFeedbackRecord(
        slide_num=plan.slide_num,
        title_text=plan.title_text,
        has_native_timing=plan.has_native_timing,
        step_count=len(plan.steps),
        cue_count=len(cur_cues),
        retries_used=retries_used,
        initial_programmatic_violations=initial_prog_viols,
        initial_vlm_defects=initial_vlm_defects,
        repair_actions=repair_actions,
        final_programmatic_metrics=final_prog_metrics,
        final_programmatic_violations=final_prog_viols,
        final_vlm_scores=final_vlm_scores,
        final_vlm_defects=final_vlm_defects,
        degraded_items=degraded_items,
        status=status,
        keyframe_paths=kf_paths,
    )
    return final_frames, cur_cues, record, final_stats
