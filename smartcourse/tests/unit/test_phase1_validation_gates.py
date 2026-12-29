"""Phase 1 (F08) adversarial error-injection acceptance tests for the 5-stage fail-fast pipeline."""
from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from smartcourse.agents import VisualCodeAgent
from smartcourse.contracts import DualGraphKernel, build_mp_neuron_module
from smartcourse.contracts.pptx_theme import default_style_contract
from smartcourse.renderers import render_visual_plan_png
from smartcourse.runtime.validation_pipeline import (
    ValidationGateError,
    enforce_gate_or_stop,
    run_content_gate,
    run_final_package_gate,
    run_input_gate,
    run_post_render_gate,
    run_pre_render_gate_v2,
)

SC_ROOT = Path(__file__).resolve().parents[2]
TMP_P1 = SC_ROOT / ".runtime" / "test_phase1_gates"


def _write_wav(path: Path, amp: float, dur_s: float = 1.0, sr: int = 16000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    t = np.arange(int(sr * dur_s), dtype=np.float32) / float(sr)
    pcm = np.sin(2.0 * np.pi * 440.0 * t) * amp
    s16 = np.clip(pcm * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(s16.tobytes())
    return path


def test_stage1_input_gate_blocks_tmp_and_missing_pptx() -> None:
    rep_tmp = run_input_gate(runtime_dir="/tmp/bad_non_persistent")
    assert not rep_tmp.passed
    assert any("non_persistent" in v for v in rep_tmp.violations)
    with pytest.raises(ValidationGateError):
        enforce_gate_or_stop(rep_tmp)

    rep_missing = run_input_gate(runtime_dir=TMP_P1, pptx_path=TMP_P1 / "does_not_exist.pptx")
    assert not rep_missing.passed
    assert any("invalid_or_missing_pptx" in v for v in rep_missing.violations)


def test_stage2_content_gate_blocks_wrong_course_title_and_wrong_insert_badge() -> None:
    # 1. Wrong course title (Neural Network / Prof. Su leaked into Gradient Descent course!)
    rep_cc = run_content_gate(
        question="学习率提高到 0.75 会怎样？",
        slide_title="第四章 神经网络基础 · M-P模型",
        subtitle_text="苏统华 · 哈尔滨工业大学 · 学习率调整至 0.75",
        spoken_text="学习率调整至零点七五",
        projected_consistent=True,
        parent_page=2,
        badge_text="2+",
        allowed_course_corpus="第 2 章 梯度下降法 最优化方法 学习率 收缩因子",
    )
    assert not rep_cc.passed
    assert any("cross_course_contamination" in v for v in rep_cc.violations)
    with pytest.raises(ValidationGateError):
        enforce_gate_or_stop(rep_cc, failure_dir=TMP_P1 / "fail_cc")

    # 2. Wrong insert page badge (parent_page=8 with hardcoded 5+ badge!)
    rep_badge = run_content_gate(
        question="请展示第 8 页的逻辑门真值表",
        slide_title="逻辑门真值表",
        subtitle_text="当前输出为 1",
        spoken_text="当前输出为一",
        projected_consistent=True,
        parent_page=8,
        badge_text="5+",
    )
    assert not rep_badge.passed
    assert any("insert_page_badge_mismatch" in v for v in rep_badge.violations)

    # 3. Weight change falsely attributed to threshold change
    rep_attr = run_content_gate(
        question="把第二个权重降到 0.2",
        slide_title="权重调整",
        subtitle_text="把阈值降到 0.2 后输出为 0",
        spoken_text="把阈值降到零点二后输出为零",
        projected_consistent=True,
        delta_theta={"w": [0.6, 0.2, 0.4]},
    )
    assert not rep_attr.passed
    assert any("weight_change_misattributed_to_threshold" in v for v in rep_attr.violations)


def test_stage3_pre_render_blocks_white_subtitle_occlusion_overlap_and_bad_manim() -> None:
    TMP_P1.mkdir(parents=True, exist_ok=True)
    mod = build_mp_neuron_module()
    k = DualGraphKernel(mod)
    d0 = k.initialize()
    d1 = k.apply_patch({"theta": 0.4})
    plan = VisualCodeAgent().plan_visual(mod, d1, bullets=["θ=0.4"], prev_derived_d=d0.derived_d, prev_theta=d0.theta_after, frame_height_px=1080)
    clean_png = TMP_P1 / "clean.png"
    render_visual_plan_png(plan, "阈值调整", clean_png, canvas_size=(1920, 1080), subtitle_text="阈值降至 0.4，输出翻转为 1。")

    # White-box subtitle drift
    white_sub = TMP_P1 / "white_sub.png"
    im = Image.open(clean_png).convert("RGB")
    ImageDraw.Draw(im).rectangle((480, 990, 1440, 1060), fill=(255, 255, 255), outline=(0, 102, 179), width=2)
    im.save(white_sub)
    r_sub = run_pre_render_gate_v2(frame_pngs=[white_sub], expect_subtitle=True)
    assert not r_sub.passed
    assert any("subtitle" in v for v in r_sub.violations)

    # Solid amber text occlusion
    occ_png = TMP_P1 / "occ.png"
    im2 = Image.open(clean_png).convert("RGB")
    ImageDraw.Draw(im2).rectangle((550, 500, 720, 620), fill=(217, 119, 6))
    im2.save(occ_png)
    r_occ = run_pre_render_gate_v2(frame_pngs=[occ_png], expect_subtitle=True)
    assert not r_occ.passed
    assert any("solid_amber_occlusion" in v for v in r_occ.violations)

    # Overlapping bounding boxes & tiny font size
    r_geo = run_pre_render_gate_v2(
        boxes_norm={"a": [0.1, 0.2, 0.5, 0.4], "b": [0.2, 0.3, 0.5, 0.4]},
        min_font_px=9.0,
    )
    assert not r_geo.passed
    assert any("geometry_element_overlap" in v for v in r_geo.violations)
    assert any("font_size_below_minimum" in v for v in r_geo.violations)

    # Invalid Manim syntax & forbidden Tex()
    r_code = run_pre_render_gate_v2(manim_source="def broken(:\n  x = MathTex('a')")
    assert not r_code.passed
    assert any("manim_syntax_error" in v for v in r_code.violations)
    assert any("rule_l3_no_latex_tex" in v for v in r_code.violations)


def test_stage4_post_render_blocks_silent_fallback_vidu_failure_silent_audio_and_fake_asr() -> None:
    # 1. Manim failed -> silently substituted pillow_stepwise MUST BE BLOCKED
    r_sub_eng = run_post_render_gate(
        selected_engine="manim",
        executed_engine="pillow_stepwise",
        execution_status="passed",
    )
    assert not r_sub_eng.passed
    assert any("silent_engine_substitution_blocked" in v for v in r_sub_eng.violations)

    # 2. Vidu failed MUST BE BLOCKED
    r_vidu = run_post_render_gate(
        selected_engine="vidu",
        executed_engine="vidu",
        execution_status="failed",
        vidu_result={"ok": False},
    )
    assert not r_vidu.passed
    assert any("vidu_generation_failed" in v for v in r_vidu.violations)

    # 3. Silent audio track MUST BE BLOCKED
    silent_wav = _write_wav(TMP_P1 / "silent.wav", amp=0.0)
    r_aud = run_post_render_gate(
        selected_engine="pillow_stepwise",
        executed_engine="pillow_stepwise",
        audio_wav=silent_wav,
    )
    assert not r_aud.passed
    assert any("audio_missing_or_silent" in v for v in r_aud.violations)

    # 4. Raw-script fake ASR MUST BE BLOCKED when require_real_asr=True
    good_wav = _write_wav(TMP_P1 / "audible.wav", amp=0.25)
    r_asr = run_post_render_gate(
        selected_engine="pillow_stepwise",
        executed_engine="pillow_stepwise",
        audio_wav=good_wav,
        expected_spoken_text="阈值降到零点四",
        asr_result={"ok": True, "backend": "raw_script_stub", "text": "阈值降到零点四"},
        require_real_asr=True,
    )
    assert not r_asr.passed
    assert any("real_asr_unavailable_or_failed" in v for v in r_asr.violations)


def test_stage5_final_package_gate_blocks_empty_dir_and_deleted_turn_gate() -> None:
    # 1. Empty session directory MUST BE BLOCKED
    empty_dir = TMP_P1 / "empty_session"
    empty_dir.mkdir(parents=True, exist_ok=True)
    r_empty = run_final_package_gate(session_dir=empty_dir, require_mp4=False, require_html=False)
    assert not r_empty.passed
    assert any("empty_session" in v for v in r_empty.violations)

    # 2. Missing one turn's post_render_gate.json MUST BE BLOCKED
    sdir = TMP_P1 / "partial_gate_session"
    t0 = sdir / "turn_00"
    t0.mkdir(parents=True, exist_ok=True)
    (t0 / "artifact.json").write_text(json.dumps({"turn_idx": 0, "parent_page": 1}), encoding="utf-8")
    (t0 / "content_gate.json").write_text(json.dumps({"passed": True}), encoding="utf-8")
    (t0 / "pre_render_gate.json").write_text(json.dumps({"passed": True}), encoding="utf-8")
    # Deliberately delete post_render_gate.json
    (t0 / "post_render_gate.json").unlink(missing_ok=True)

    r_del = run_final_package_gate(session_dir=sdir, expected_turn_count=1, require_mp4=False, require_html=False)
    assert not r_del.passed
    assert any("missing_or_empty_post_render_gate.json" in v for v in r_del.violations)

    # 3. Missing slide coverage (e.g. only slide 1 covered out of 1..9) MUST BE BLOCKED
    (t0 / "post_render_gate.json").write_text(json.dumps({"passed": True}), encoding="utf-8")
    r_cov = run_final_package_gate(
        session_dir=sdir,
        expected_turn_count=1,
        expected_slide_numbers=[1, 2, 3, 4, 5, 6, 7, 8, 9],
        require_mp4=False,
        require_html=False,
    )
    assert not r_cov.passed
    assert any("missing_slide_coverage" in v for v in r_cov.violations)
