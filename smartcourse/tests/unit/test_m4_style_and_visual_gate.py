"""Tests for PPTX-derived StyleContract, EmbodimentGuard, and 5-second Pre-Render VisualGate."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from smartcourse.agents import VisualCodeAgent
from smartcourse.contracts import DualGraphKernel, build_mp_neuron_module, extract_deck_theme
from smartcourse.contracts.pptx_theme import DeckTheme, default_style_contract
from smartcourse.renderers import generate_manim_scene_source, render_visual_plan_png
from smartcourse.runtime import enforce_vidu_physical_constraints, run_pre_render_gate

SC_ROOT = Path(__file__).resolve().parents[2]
TMP_M4 = SC_ROOT / ".runtime" / "test_m4_gates"


def _make_pptx(path: Path, with_cards: bool) -> Path:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches

    path.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]
    for i in range(3):
        sl = prs.slides.add_slide(blank_layout)
        fill = sl.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor(214, 223, 232)
        if with_cards:
            card = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.4), Inches(11.5), Inches(5.0))
            card.fill.solid()
            card.fill.fore_color.rgb = RGBColor(255, 255, 255)
        tb = sl.shapes.add_textbox(Inches(0.9), Inches(0.6), Inches(10.0), Inches(0.8))
        tb.text_frame.text = f"Slide {i + 1} ✓ 示例内容"
    prs.save(str(path))
    return path


def test_pptx_style_contract_distinguishes_open_canvas_vs_card_panels() -> None:
    p_open = _make_pptx(TMP_M4 / "open_deck.pptx", with_cards=False)
    p_card = _make_pptx(TMP_M4 / "card_deck.pptx", with_cards=True)

    th_open = extract_deck_theme(p_open, TMP_M4 / "th_open")
    th_card = extract_deck_theme(p_card, TMP_M4 / "th_card")

    assert th_open.get_style_contract()["card_container_mode"] == "open_canvas"
    assert th_card.get_style_contract()["card_container_mode"] == "card_panels"

    # Both Manim and Pillow read the same style_contract automatically
    mod = build_mp_neuron_module()
    k = DualGraphKernel(mod)
    d0 = k.initialize()
    plan = VisualCodeAgent().plan_visual(mod, d0, bullets=["init"], frame_height_px=1080)
    src_open = generate_manim_scene_source(plan, "开放风格", theme=th_open, duration_s=6.0)
    src_card = generate_manim_scene_source(plan, "卡片风格", theme=th_card, duration_s=6.0)
    assert "CARD_MODE = 'open_canvas'" in src_open
    assert "CARD_MODE = 'card_panels'" in src_card


def test_embodiment_guard_catches_and_rewrites_wandering_gaze_and_micro_cuts() -> None:
    bad_phrases = [
        {"dur_s": 2.0, "style": 5, "prompt": "Turns head and gaze gently to her right (viewer's left) toward the screen."},
        {"dur_s": 2.0, "style": 2, "prompt": "Brings gaze back to camera."},
        {"dur_s": 2.0, "style": 3, "prompt": "Turns head and gaze gently to her right (viewer's left) again."},
        {"dur_s": 2.0, "style": 1, "prompt": "Gaze shifting between the screen and the camera rapidly."},
        {"dur_s": 2.0, "style": 4, "prompt": "Returns gaze to camera."},
        {"dur_s": 2.0, "style": 0, "prompt": "Looks away from camera toward the presentation screen on viewer's right."},
    ]
    pre_gate = run_pre_render_gate(gesture_phrases=bad_phrases, gesture_dur_s=12.0)
    assert not pre_gate.passed
    assert any("wandering_gaze" in v for v in pre_gate.violations)

    rep = enforce_vidu_physical_constraints(bad_phrases, total_dur_s=12.0)
    assert rep.passed
    assert rep.rewritten_count > 0
    assert rep.final_phrase_count <= 4
    post_gate = run_pre_render_gate(gesture_phrases=rep.sanitized_phrases, gesture_dur_s=12.0)
    assert post_gate.passed


def test_visual_gate_catches_white_cards_white_subtitles_and_solid_orange_occlusion() -> None:
    TMP_M4.mkdir(parents=True, exist_ok=True)
    mod = build_mp_neuron_module()
    k = DualGraphKernel(mod)
    d0 = k.initialize()
    d1 = k.apply_patch({"theta": 0.4})
    plan = VisualCodeAgent().plan_visual(mod, d1, bullets=["θ=0.4"], prev_derived_d=d0.derived_d, prev_theta=d0.theta_after, frame_height_px=1080)

    # 1. Clean open-canvas frame + dark pill subtitle MUST PASS
    clean_png = TMP_M4 / "clean_v6.png"
    render_visual_plan_png(plan, "阈值降低对输出的影响", clean_png, canvas_size=(1920, 1080), subtitle_text="阈值从 1.0 降至 0.4，样本 B 被激活。")
    rep_ok = run_pre_render_gate(frame_png=clean_png, expect_subtitle=True)
    assert rep_ok.passed, f"Clean open-canvas frame unexpectedly failed gate: {rep_ok.to_dict()}"

    # 2. Unauthorized giant white dashboard cards on open_canvas MUST FAIL
    white_cards_png = TMP_M4 / "bad_white_cards.png"
    im = Image.open(clean_png).convert("RGB")
    d = ImageDraw.Draw(im)
    d.rectangle((100, 220, 1820, 900), fill=(255, 255, 255), outline=(0, 102, 179), width=3)
    im.save(white_cards_png)
    rep_cards = run_pre_render_gate(frame_png=white_cards_png, expect_subtitle=True)
    assert not rep_cards.passed
    assert any("white_cards" in v or "bg_ratio" in v for v in rep_cards.violations)

    # 3. Drifted white-box subtitle bar MUST FAIL
    white_sub_png = TMP_M4 / "bad_white_sub.png"
    im2 = Image.open(clean_png).convert("RGB")
    d2 = ImageDraw.Draw(im2)
    d2.rectangle((500, 990, 1420, 1060), fill=(255, 255, 255), outline=(0, 102, 179), width=2)
    im2.save(white_sub_png)
    rep_sub = run_pre_render_gate(frame_png=white_sub_png, expect_subtitle=True)
    assert not rep_sub.passed
    assert any("subtitle" in v for v in rep_sub.violations)

    # 4. Solid orange occluded node/row (the v4 Manim Indicate bug!) MUST FAIL
    orange_blob_png = TMP_M4 / "bad_orange_blob.png"
    im3 = Image.open(clean_png).convert("RGB")
    d3 = ImageDraw.Draw(im3)
    d3.rectangle((560, 520, 720, 620), fill=(217, 119, 6))
    im3.save(orange_blob_png)
    rep_occ = run_pre_render_gate(frame_png=orange_blob_png, expect_subtitle=True)
    assert not rep_occ.passed
    assert any("solid_amber_occlusion" in v for v in rep_occ.violations)


def test_scheduler_calibrator_fits_from_eval_json() -> None:
    import json
    from smartcourse.scheduler import SchedulerCalibration, fit_scheduler_calibration

    mock_eval = TMP_M4 / "mock_eval_results.json"
    mock_eval.parent.mkdir(parents=True, exist_ok=True)
    mock_eval.write_text(
        json.dumps(
            {
                "run_id": "unit_cal_test",
                "execution_mode": "miyun_gpu_real_inference",
                "fairness_config": {"model_name": "qwen4-35b-a3b-ultra"},
                "summary_by_system": {
                    "smartcourse_full": {"cmnc_score": 1.0, "vcaf_score": 0.96, "teachquiz_score": 0.94},
                    "ablation_no_bkt": {"cmnc_score": 1.0, "vcaf_score": 0.95, "teachquiz_score": 0.68},
                    "ablation_no_stability": {"cmnc_score": 1.0, "vcaf_score": 0.72, "teachquiz_score": 0.90},
                    "ablation_no_dual_graph": {"cmnc_score": 0.78, "vcaf_score": 0.92, "teachquiz_score": 0.85},
                },
                "summary_by_chapter": {},
                "turn_records": [{"system_id": "smartcourse_full", "metrics_runtime": {"wall_time_s": 2.8}}],
            }
        ),
        encoding="utf-8",
    )
    fitted = fit_scheduler_calibration(mock_eval)
    cal = SchedulerCalibration.from_config(fitted)
    assert 0.8 <= cal.mastery_gap_weight <= 2.4
    assert 1.6 <= cal.beta_transition <= 4.2
    assert fitted["validation_comparison_5course"]["calibrated_data_driven"]["overload_steps"] == 0


def test_stdlib_xml_pptx_parser_matches_deck_theme() -> None:
    from smartcourse.contracts.pptx_theme import _XmlPresentation

    p_opt = SC_ROOT / "benchmarks" / "02_optimization" / "source_deck.pptx"
    xp = _XmlPresentation(p_opt)
    assert len(xp.slides) >= 1
    assert xp.slides[0].background.fill.fore_color.rgb == "F4F7F6"
    assert len(xp.slides[0].shapes) >= 2


def test_registered_gaze_stability_allows_vertical_nod_and_blocks_sway_or_dart() -> None:
    import cv2
    from smartcourse.runtime.embodiment_guard import compute_avatar_gaze_stability

    def _make_studio_frame(dx: int = 0, dy: int = 0, pupil_dx: int = 0) -> np.ndarray:
        fr = np.full((540, 960, 3), (185, 192, 198), dtype=np.uint8)
        # Lecturer head centered at x=0.805*960=773, y=0.265*540=143
        cx, cy = 773 + dx, 143 + dy
        # Dark hair cap above forehead
        cv2.ellipse(fr, (cx, cy - 10), (30, 34), 0, 0, 360, (25, 22, 20), -1)
        # Smooth skin face oval
        cv2.ellipse(fr, (cx, cy + 4), (24, 30), 0, 0, 360, (182, 204, 226), -1)
        # Eyebrows
        cv2.line(fr, (cx - 14, cy - 8), (cx - 4, cy - 9), (45, 38, 35), 2)
        cv2.line(fr, (cx + 4, cy - 9), (cx + 14, cy - 8), (45, 38, 35), 2)
        # Eyes (sclera + dark iris)
        for ex in (cx - 9, cx + 9):
            cv2.ellipse(fr, (ex, cy), (6, 3), 0, 0, 360, (238, 236, 234), -1)
            cv2.circle(fr, (ex + pupil_dx, cy), 2, (20, 18, 16), -1)
        # Nose bridge shadow
        cv2.line(fr, (cx, cy + 2), (cx, cy + 12), (145, 168, 190), 2)
        return fr

    # 1. Natural gentle vertical speaking nod (+-5px in 540p == +-10px in 1080p) with steady camera gaze MUST PASS
    nod_frames = [_make_studio_frame(dx=0, dy=int(round(5 * np.sin(i * 0.25))), pupil_dx=0) for i in range(96)]
    rep_nod = compute_avatar_gaze_stability(nod_frames, fps=24)
    assert rep_nod["gaze_stable"], rep_nod

    # 2. Horizontal head sway (+-10px in 540p == +-20px in 1080p) MUST FAIL
    sway_frames = [_make_studio_frame(dx=int(round(10 * np.sin(i * 0.28))), dy=0, pupil_dx=0) for i in range(96)]
    rep_sway = compute_avatar_gaze_stability(sway_frames, fps=24)
    assert not rep_sway["gaze_stable"], rep_sway

    # 3. Darting eyes inside stationary head MUST FAIL
    dart_frames = [_make_studio_frame(dx=0, dy=0, pupil_dx=(-3 if ((i // 6) % 2 == 0) else 3)) for i in range(96)]
    rep_dart = compute_avatar_gaze_stability(dart_frames, fps=24)
    assert not rep_dart["gaze_stable"], rep_dart
