"""Adversarial & structural audit tests for Supervision Review Items 1, 2, and 3.

Verifies general quantitative semantics (comparison, direction, subject state across subtitles,
spoken text, ASR text, and Manim animation literals), composite multi-condition questions,
zero silent fallback in formal runs, per-slide executable modules, non-neuron unknown courses,
honest math cache accounting, embedded HTML audio, and strict PPTX slide-order verification.
"""
from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np
import pytest
from pptx import Presentation
from pptx.util import Inches

from smartcourse.agents import (
    CourseDirectorAgent,
    GestureEmbodimentAgent,
    LLMClient,
    PedagogyLecturerAgent,
    VisualCodeAgent,
)
from smartcourse.contracts import (
    DualGraphKernel,
    SessionStateTree,
    build_gradient_descent_module,
    build_mp_neuron_module,
    compile_course_pptx,
    parse_composite_interventions,
)
from smartcourse.contracts.course_orchestrator import generate_dynamic_questions_for_slide
from smartcourse.pipeline_v2 import _build_slide_modules_and_trees, _compose_orig_slide_narration, run_compiled_course_session
from smartcourse.renderers import export_interactive_html_deck, transcribe_offline_wav
from smartcourse.runtime import (
    FiveLayerCache,
    ValidationGateError,
    run_content_gate,
    run_final_package_gate,
    run_post_render_gate,
    verify_quantitative_semantics,
)
from smartcourse.schemas import StudentState

SC_ROOT = Path(__file__).resolve().parents[2]
TMP_SUP = SC_ROOT / ".runtime" / "test_supervision_audit"


def _make_wav(path: Path, dur_s: float = 1.6) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sr = 16000
    t = np.arange(int(sr * dur_s), dtype=np.float32) / sr
    sig = (np.sin(2.0 * np.pi * 440.0 * t) * 0.2 * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(sig.tobytes())
    return path


def test_item1_general_inequality_and_state_semantics_catches_turn05_and_cross_domain() -> None:
    # Turn 05 counterexample: w=[0.6,0.5,0.4] -> [0.6,0.2,0.4], theta=1.0 => A: 1.1->0.8 (<1.0, y:1->0), B: 0.5->0.2 (y:0->0)
    mod = build_mp_neuron_module()
    k = DualGraphKernel(mod)
    d0 = k.initialize()
    d1 = k.apply_patch({"w": [0.6, 0.2, 0.4]})
    assert d1.derived_d["sample_a.z"] == 0.8
    assert d1.derived_d["activate_a.y"] == 0

    # 1a. Contradictory subtitle & spoken text ("0.8 仍高于阈值 1.0") MUST be blocked by content_gate!
    bad_sub = "样本A的加权和为0.8，仍高于阈值1.0，但margin降至-0.2，样本A不再被激活。"
    bad_spk = "样本A的加权和为零点八，仍高于阈值一点零，但margin降至负零点二，样本A不再被激活。"
    rep_bad = run_content_gate(
        question="把第二个权重降到 0.2 会怎样？",
        slide_title="权重变化分析",
        subtitle_text=bad_sub,
        spoken_text=bad_spk,
        projected_consistent=True,
        parent_page=5,
        badge_text="5+",
        delta_theta={"w": [0.6, 0.2, 0.4]},
        theta_before=d0.theta_after,
        theta_after=d1.theta_after,
        derived_before=d0.derived_d,
        derived_after=d1.derived_d,
        regimes_before=d0.regimes_r,
        regimes_after=d1.regimes_r,
    )
    assert not rep_bad.passed
    assert any("comparison_contradiction:subtitle_text" in v for v in rep_bad.violations)
    assert any("comparison_contradiction:spoken_text" in v for v in rep_bad.violations)

    # 1b. Same contradiction inside REAL ASR text OR Manim Text(...) literal MUST be blocked by post_render_gate!
    wav_p = _make_wav(TMP_SUP / "t5_bad.wav")
    bad_manim = TMP_SUP / "bad_scene.py"
    bad_manim.parent.mkdir(parents=True, exist_ok=True)
    bad_manim.write_text('from manim import *\nclass SmartScene(Scene):\n    def construct(self):\n        t = Text("样本A加权和0.8仍高于阈值1.0")\n', encoding="utf-8")
    rep_post = run_post_render_gate(
        selected_engine="manim",
        executed_engine="manim",
        execution_status="passed",
        audio_wav=wav_p,
        expected_spoken_text=bad_spk,
        asr_result={"ok": True, "backend": "sensevoice-small-int8-onnx", "text": bad_sub},
        require_real_asr=True,
        theta_before=d0.theta_after,
        theta_after=d1.theta_after,
        derived_before=d0.derived_d,
        derived_after=d1.derived_d,
        regimes_before=d0.regimes_r,
        regimes_after=d1.regimes_r,
        manim_script_path=bad_manim,
    )
    assert not rep_post.passed
    assert any("comparison_contradiction:asr_text" in v for v in rep_post.violations)
    assert any("comparison_contradiction:manim_animation_text" in v for v in rep_post.violations)

    # 1c. Cross-domain generality (Optimization & Probability — zero domain hardcoding!)
    ok_opt, _, v_opt = verify_quantitative_semantics(text="当前收缩因子为1.2，低于1.0，迭代平稳下降。")
    assert not ok_opt and any("comparison_contradiction" in v for v in v_opt)
    ok_prob, _, v_prob = verify_quantitative_semantics(text="计算后验概率为0.32，超过0.5，超过半数。")
    assert not ok_prob and any("comparison_contradiction" in v for v in v_prob)

    # 1d. Accurate statement matching 0.8 < 1.0 (A: 1->0, B: 0->0) MUST pass!
    good_sub = "将第二个权重从0.5降至0.2后，样本A加权和从1.1降至0.8，低于阈值1.0，输出变为0；样本B加权和从0.5降至0.2，输出保持0。"
    good_spk = "将第二个权重从零点五降至零点二后，样本A加权和从一点一降至零点八，低于阈值一点零，输出变为零；样本B加权和从零点五降至零点二，输出保持零。"
    rep_good = run_content_gate(
        question="把第二个权重降到 0.2 会怎样？",
        slide_title="权重变化分析",
        subtitle_text=good_sub,
        spoken_text=good_spk,
        projected_consistent=True,
        parent_page=5,
        badge_text="5+",
        delta_theta={"w": [0.6, 0.2, 0.4]},
        theta_before=d0.theta_after,
        theta_after=d1.theta_after,
        derived_before=d0.derived_d,
        derived_after=d1.derived_d,
        regimes_before=d0.regimes_r,
        regimes_after=d1.regimes_r,
    )
    assert rep_good.passed, rep_good.violations


def test_item2_composite_question_parsing_completeness_and_direction_counterexample() -> None:
    # Reproduce Turn 06 inherited state (after Turn 05 left w=[0.6, 0.2, 0.4], B=0.2)
    mod = build_mp_neuron_module()
    k = DualGraphKernel(mod)
    tree = SessionStateTree(k, initial_slide_num=5)
    _, d_t5 = tree.apply_modification({"w": [0.6, 0.2, 0.4]}, slide_num=5, question="把第二个权重降到 0.2 会怎样？")
    assert d_t5.derived_d["sample_b.z"] == 0.2

    q_t6 = (
        "当前两组输入 x_a=[1,1,0] 和 x_b=[0,1,0]，权重 w=[0.6,0.5,0.4]，阈值 θ=1.0。"
        "请分别计算它们的加权和 z，判断各自输出是 0 还是 1。"
        "如果权重变为 w=[0.3,0.5,0.4]，同样的两组输入结果会怎样变化？"
    )
    reqs = parse_composite_interventions(q_t6, tree.current.theta, mod.params_schema)
    assert len(reqs) == 2
    assert reqs[0]["w"] == [0.6, 0.5, 0.4] and reqs[0]["theta"] == 1.0
    assert reqs[1]["w"] == [0.3, 0.5, 0.4] and reqs[1]["theta"] == 1.0

    # 2a. Failure Case 1: Only execute first vector + wrongly claim B decreased from 0.2 -> 0.5 ("降至0.5") -> MUST FAIL!
    d_before = dict(tree.current.derived_d)
    r_before = dict(tree.current.regimes_r)
    _, d_sc1 = tree.apply_modification(reqs[0], slide_num=5, question=q_t6)
    assert d_sc1.derived_d["sample_a.z"] == 1.1 and d_sc1.derived_d["sample_b.z"] == 0.5
    bad_t6_gate = run_content_gate(
        question=q_t6,
        slide_title="权重变化对照",
        subtitle_text="同一权重变化使样本B的加权和降至0.5，低于阈值1.0，输出0；样本A加权和1.1，输出1。",
        spoken_text="同一权重变化使样本B的加权和降至零点五，低于阈值一点零，输出零；样本A加权和一点一，输出一。",
        projected_consistent=True,
        parent_page=5,
        badge_text="5+2",
        theta_before=d_t5.theta_after,
        theta_after=d_sc1.theta_after,
        derived_before=d_before,
        derived_after=d_sc1.derived_d,
        regimes_before=r_before,
        regimes_after=d_sc1.regimes_r,
        requested_interventions=reqs,
        evaluated_scenarios=[{"patch": reqs[0], "theta_after": d_sc1.theta_after, "derived_d": d_sc1.derived_d, "regimes_r": d_sc1.regimes_r}],
    )
    assert not bad_t6_gate.passed
    assert any("implicit_direction_contradiction" in v for v in bad_t6_gate.violations)
    assert any("composite_question_incomplete_evaluation" in v for v in bad_t6_gate.violations)

    # 2b. Full evaluation of BOTH scenarios (2nd scenario: w=[0.3,0.5,0.4] -> A=0.8, y=0; B=0.5, y=0) -> MUST PASS!
    _, d_sc2 = tree.apply_modification(reqs[1], slide_num=5, question=q_t6)
    assert d_sc2.derived_d["sample_a.z"] == 0.8 and d_sc2.derived_d["activate_a.y"] == 0
    assert d_sc2.derived_d["sample_b.z"] == 0.5 and d_sc2.derived_d["activate_b.y"] == 0
    all_scs = [
        {"patch": reqs[0], "theta_after": d_sc1.theta_after, "derived_d": d_sc1.derived_d, "regimes_r": d_sc1.regimes_r},
        {"patch": reqs[1], "theta_after": d_sc2.theta_after, "derived_d": d_sc2.derived_d, "regimes_r": d_sc2.regimes_r},
    ]
    good_t6_sub = (
        "情形1（w=[0.6,0.5,0.4]）：样本A加权和1.1达到阈值1.0输出1，样本B加权和从0.2升至0.5低于阈值1.0输出0。"
        "情形2（w=[0.3,0.5,0.4]）：样本A加权和降至0.8低于阈值1.0输出0，样本B加权和仍为0.5低于阈值1.0输出0，两者均不激活。"
    )
    good_t6_gate = run_content_gate(
        question=q_t6,
        slide_title="两组权重多情形对照",
        subtitle_text=good_t6_sub,
        spoken_text=good_t6_sub,
        projected_consistent=True,
        parent_page=5,
        badge_text="5+2",
        theta_before=d_t5.theta_after,
        theta_after=d_sc2.theta_after,
        derived_before=d_before,
        derived_after=d_sc2.derived_d,
        regimes_before=r_before,
        regimes_after=d_sc2.regimes_r,
        requested_interventions=reqs,
        evaluated_scenarios=all_scs,
    )
    assert good_t6_gate.passed, good_t6_gate.violations

    # 2c. Cross-domain composite parsing (Optimization: lr=0.15 vs lr=0.75)
    opt_mod = build_gradient_descent_module()
    opt_reqs = parse_composite_interventions("请对比学习率 lr=0.15 与 lr=0.75 时的迭代稳定性", opt_mod.initial_theta, opt_mod.params_schema)
    assert len(opt_reqs) == 2 and opt_reqs[0]["lr"] == 0.15 and opt_reqs[1]["lr"] == 0.75


def test_item3_unknown_domain_per_slide_modules_cache_reuse_no_silent_fallback_and_order() -> None:
    # 3a. Pure conceptual unknown PPTX MUST NOT default to build_mp_neuron_module()!
    hist_pptx = TMP_SUP / "history_conceptual.pptx"
    hist_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    for ttl, txt in [("中国古代史导论", "丝绸之路与商贸交流"), ("唐代长安城市格局", "坊市制度与文化繁荣")]:
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        tb = sl.shapes.add_textbox(Inches(1), Inches(1), Inches(10), Inches(1))
        tb.text_frame.paragraphs[0].text = ttl
        bb = sl.shapes.add_textbox(Inches(1), Inches(2.5), Inches(10), Inches(3))
        bb.text_frame.paragraphs[0].text = txt
    prs.save(str(hist_pptx))
    cc_hist = compile_course_pptx(hist_pptx, TMP_SUP / "compiled_hist")
    mods_h, kers_h, trees_h, dom_h = _build_slide_modules_and_trees(cc_hist)
    assert mods_h == {} and kers_h == {} and trees_h == {}
    assert dom_h == "general_stem"

    # 3b. Multi-formula dev-sample PPTX gets DISTINCT per-slide executable modules (Slide 2 != Slide 3)!
    unseen_dev = SC_ROOT / ".runtime/unseen_decks/unseen_physics_kinematics.pptx"
    if unseen_dev.is_file():
        cc_phys = compile_course_pptx(unseen_dev, TMP_SUP / "compiled_phys")
        mods_p, _, _, _ = _build_slide_modules_and_trees(cc_phys)
        assert 2 in mods_p and 3 in mods_p
        assert mods_p[2].kernel_source != mods_p[3].kernel_source

    # 3c. Layer 2 Math Cache records genuine cpu_seconds (gpu_seconds == 0.0) & apply_cached_result skips recompute!
    cdir = TMP_SUP / "math_cache_check"
    if cdir.exists():
        import shutil

        shutil.rmtree(cdir)
    cache = FiveLayerCache(cdir)
    cache.store("math", {"theta": 0.4}, {"derived_d": {"sample_b.z": 0.5, "activate_b.y": 1}, "regimes_r": {"b_activated": True}}, gpu_seconds=0.0, cpu_seconds=0.0004)
    hit, val = cache.lookup("math", {"theta": 0.4})
    assert hit and val["derived_d"]["activate_b.y"] == 1
    rep_c = cache.summary()
    assert rep_c["by_layer"]["math"]["saved_gpu_seconds"] == 0.0
    assert rep_c["by_layer"]["math"]["saved_cpu_seconds"] > 0.0

    # 3d. SenseVoice failure with allow_fallback=False MUST report failure instead of switching to faster-whisper!
    wav_p = _make_wav(TMP_SUP / "asr_fail.wav")
    asr_fail = transcribe_offline_wav(wav_p, cache_dir=TMP_SUP / "asr_c", sensevoice_dir=TMP_SUP / "nonexistent_sv", allow_fallback=False)
    assert asr_fail["ok"] is False and asr_fail["backend"] == "sensevoice_failed"

    # 3e. Strict live LLM failure MUST raise (never silently fall back to hardcoded templates)!
    dead_llm = LLMClient(base_url="http://127.0.0.1:1/dead", model="none", timeout_s=0.5, enabled=True)
    mod = build_mp_neuron_module()
    k = DualGraphKernel(mod)
    d0 = k.initialize()
    stu = StudentState(student_id="s1", math_level="intermediate", mastery={"neural_networks": 0.5})
    with pytest.raises(RuntimeError):
        CourseDirectorAgent(llm=dead_llm).plan_turn("阈值降到0.4", k, stu, strict_live_llm=True)
    with pytest.raises(RuntimeError):
        PedagogyLecturerAgent(llm=dead_llm).compose("modify_parameter", mod, d0, stu, strict_live_llm=True)
    with pytest.raises(RuntimeError):
        VisualCodeAgent(llm=dead_llm).plan_visual(mod, d0, bullets=["a"], generate_custom_manim=True, strict_live_llm=True)
    with pytest.raises(RuntimeError):
        GestureEmbodimentAgent(llm=dead_llm).choreograph("s01", "C3", 6.0, "opening", strict_live_llm=True)
    with pytest.raises(RuntimeError):
        generate_dynamic_questions_for_slide(cc_hist.slides[0], llm=dead_llm, strict_live_llm=True)
    with pytest.raises(RuntimeError):
        _compose_orig_slide_narration(cc_hist.slides[0], cc_hist, dead_llm, strict_live_llm=True)

    # 3f. Final package gate blocks out-of-order PPTX slides and unauthorized fallback_used > 0!
    bad_sess = TMP_SUP / "bad_order_sess"
    bad_sess.mkdir(parents=True, exist_ok=True)
    dummy_png = bad_sess / "ok.png"
    dummy_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 100)
    for ti, (pg, fb_v) in enumerate([(1, 0.0), (3, 0.0), (2, 1.0)]):
        td = bad_sess / f"turn_{ti:02d}"
        td.mkdir(parents=True, exist_ok=True)
        (td / "artifact.json").write_text(
            json.dumps({
                "parent_page": pg,
                "is_insert": False,
                "subtitle_text": f"第{pg}页讲解",
                "rendered_frame_paths": [str(dummy_png)],
                "metrics_runtime": {"fallback_used": fb_v},
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        for gf in ("content_gate.json", "pre_render_gate.json", "post_render_gate.json"):
            (td / gf).write_text(json.dumps({"passed": True}), encoding="utf-8")
    (bad_sess / "interactive_deck.html").write_text("<html><body>" + "x" * 1200 + "</body></html>", encoding="utf-8")
    fg = run_final_package_gate(
        session_dir=bad_sess,
        expected_turn_count=3,
        expected_slide_numbers=[1, 2, 3],
        require_mp4=False,
        require_html=True,
        forbid_fallback=True,
    )
    assert not fg.passed
    assert any("slide_presentation_order_mismatch" in v for v in fg.violations)
    assert any("unauthorized_fallback_used" in v for v in fg.violations)

    # 3g. Offline HTML embeds real playable audio data URI when audio_path exists
    from smartcourse.schemas import TurnExecutionArtifact

    art_aud = TurnExecutionArtifact(
        session_id="aud_test",
        turn_idx=0,
        question="测试音频嵌入",
        student_state_before={},
        student_state_after={},
        teaching_action="opening",
        theta_before={"theta": 1.0},
        theta_after={"theta": 1.0},
        delta_theta={},
        derived_d={"sample_a.z": 1.1},
        regimes_r={"a_activated": True},
        delta_d_keys=[],
        delta_r_keys=[],
        subtitle_text="测试字幕",
        spoken_text="测试语音",
        beat_timings=[{"beat_id": "b1", "start_s": 0.0, "end_s": 1.6, "subtitle_text": "测试字幕"}],
        engine="pillow_stepwise",
        visual_bboxes={},
        highlighted_elements=[],
        unchanged_elements=[],
        focus_cell="C3",
        gesture_clips=[],
        rendered_frame_paths=[],
        rendered_video_path=None,
        audio_path=str(wav_p),
        reference_slide_png="",
        quiz_items=[],
        metrics_runtime={},
    )
    hp = export_interactive_html_deck([art_aud], TMP_SUP / "audio_embed_test.html", embed_audio=True)
    htxt = hp.read_text(encoding="utf-8")
    assert "data:audio/mpeg;base64," in htxt or "data:audio/wav;base64," in htxt


def test_audit2_turn12_logic_gate_range_and_duplicate_subtitle_blocked() -> None:
    from smartcourse.pipeline_v2 import _compute_logic_gate_facts

    # With w=[0.6, 0.5, 0.4] and theta=0.5: B has z=0.5 >= 0.5 (activated!), valid AND range is 0.6 < theta <= 1.1
    lg = _compute_logic_gate_facts([0.6, 0.5, 0.4], 0.5)
    assert lg["and_theta_min_open"] == 0.6
    assert lg["and_theta_max_closed"] == 1.1
    b_row = next(r for r in lg["four_combo_table"] if r["x"] == [0, 1])
    assert b_row["z"] == 0.5 and b_row["y"] == 1

    q_t12 = "如果将阈值 θ 从 1.0 降低到 0.5，B 是否激活？AND 门的有效阈值范围是多少？"
    # Old fixed script citing only 0.9 and 0.4 MUST fail content_gate!
    old_fixed_sub = "固定权重 w1=0.6、w2=0.5，观察全部四种二进制输入组合的加权和。把阈值提高到 0.9 时仅 (1,1) 激活，构成 AND 门；把阈值降到 0.4 时构成 OR 门。"
    rep_fail = run_content_gate(
        question=q_t12,
        slide_title="逻辑门演示",
        subtitle_text=old_fixed_sub,
        spoken_text=old_fixed_sub,
        projected_consistent=True,
        parent_page=8,
        badge_text="8+",
        extra_computed_facts={"logic_gate_analysis": lg},
    )
    assert not rep_fail.passed
    assert any("range_subquestion_missing_interval" in v or "and_valid_threshold_range_missing_bounds" in v for v in rep_fail.violations)

    # Proper answer explicitly stating B activates at 0.5 >= 0.5 and AND requires 0.6 < θ ≤ 1.1 MUST pass!
    good_sub = "阈值降到0.5时样本B加权和0.5等于阈值仍激活输出1；要实现严格AND门须满足0.6<θ≤1.1。"
    rep_ok = run_content_gate(
        question=q_t12,
        slide_title="阈值与AND门范围分析",
        subtitle_text=good_sub,
        spoken_text=good_sub,
        projected_consistent=True,
        parent_page=8,
        badge_text="8+",
        extra_computed_facts={"logic_gate_analysis": lg},
    )
    assert rep_ok.passed, rep_ok.violations

    # Duplicate verbatim subtitles across distinct questions MUST be blocked in Stage 5 final_package_gate!
    dup_sess = TMP_SUP / "dup_sub_sess"
    dup_sess.mkdir(parents=True, exist_ok=True)
    png_p = dup_sess / "f.png"
    png_p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 100)
    for ti, (pg, q_s) in enumerate([(1, "第一问：降到0.4能否实现AND？"), (2, "第二问：降到0.5时AND有效范围是多少？")]):
        td = dup_sess / f"turn_{ti:02d}"
        td.mkdir(parents=True, exist_ok=True)
        (td / "artifact.json").write_text(
            json.dumps({
                "parent_page": pg,
                "is_insert": False,
                "question": q_s,
                "subtitle_text": old_fixed_sub,
                "rendered_frame_paths": [str(png_p)],
                "metrics_runtime": {"fallback_used": 0.0},
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        for gf in ("content_gate.json", "pre_render_gate.json", "post_render_gate.json"):
            (td / gf).write_text(json.dumps({"passed": True}), encoding="utf-8")
    (dup_sess / "interactive_deck.html").write_text("<html><body>" + "x" * 1200 + "</body></html>", encoding="utf-8")
    fg_dup = run_final_package_gate(
        session_dir=dup_sess,
        expected_turn_count=2,
        expected_slide_numbers=[1, 2],
        require_mp4=False,
        require_html=True,
    )
    assert not fg_dup.passed
    assert any("duplicate_verbatim_subtitle_for_distinct_questions" in v for v in fg_dup.violations)


def test_audit2_real_pptx_sldIdLst_reordered_without_renaming_slide_xml() -> None:
    import xml.etree.ElementTree as ET
    import zipfile

    orig_pptx = TMP_SUP / "order_orig.pptx"
    reord_pptx = TMP_SUP / "order_reordered_sldIdLst.pptx"
    orig_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    for ttl in ("封面标题页", "原文件Slide2：第一概念", "原文件Slide3：第二概念"):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        tb = sl.shapes.add_textbox(Inches(1), Inches(1), Inches(10), Inches(1))
        tb.text_frame.paragraphs[0].text = ttl
    prs.save(str(orig_pptx))

    # Reorder <p:sldIdLst> inside ppt/presentation.xml putting slide3 BEFORE slide2 WITHOUT renaming slide2.xml/slide3.xml!
    with zipfile.ZipFile(str(orig_pptx), "r") as zin, zipfile.ZipFile(str(reord_pptx), "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "ppt/presentation.xml":
                ET.register_namespace("p", "http://schemas.openxmlformats.org/presentationml/2006/main")
                ET.register_namespace("r", "http://schemas.openxmlformats.org/officeDocument/2006/relationships")
                ET.register_namespace("a", "http://schemas.openxmlformats.org/drawingml/2006/main")
                root = ET.fromstring(data)
                ns_p = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
                sld_lst = root.find("p:sldIdLst", ns_p)
                assert sld_lst is not None
                kids = list(sld_lst)
                assert len(kids) == 3
                sld_lst.remove(kids[1])
                sld_lst.remove(kids[2])
                sld_lst.append(kids[2])  # slide3.xml now comes BEFORE slide2.xml!
                sld_lst.append(kids[1])
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            zout.writestr(item, data)

    cc = compile_course_pptx(reord_pptx, TMP_SUP / "compiled_reordered")
    assert [s.title for s in cc.slides] == ["封面标题页", "原文件Slide3：第二概念", "原文件Slide2：第一概念"]


def test_audit3_known_domain_different_formula_slides_get_distinct_modules() -> None:
    opt_multi = TMP_SUP / "opt_two_formulas.pptx"
    opt_multi.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    slides_data = [
        ("第 2 章 最优化方法：梯度下降法", "核心主题：学习率与衰减策略"),
        ("梯度下降更新公式", "目标函数 L = w^2，学习率 lr = 0.15，收缩因子分析"),
        ("学习率衰减公式", "逆时间衰减公式：eta_t = lr0 / (1 + k * t)，其中 lr0 = 0.5, k = 0.2, t = 4.0"),
    ]
    for ttl, body in slides_data:
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        tb = sl.shapes.add_textbox(Inches(1), Inches(0.8), Inches(10), Inches(1))
        tb.text_frame.paragraphs[0].text = ttl
        bb = sl.shapes.add_textbox(Inches(1), Inches(2.2), Inches(10), Inches(3))
        bb.text_frame.paragraphs[0].text = body
    prs.save(str(opt_multi))

    cc = compile_course_pptx(opt_multi, TMP_SUP / "compiled_opt_two")
    assert cc.domain_inferred == "neural_networks_optimization"
    mods, kers, _, _ = _build_slide_modules_and_trees(cc)
    assert 2 in mods and 3 in mods
    assert mods[2].slide_id != mods[3].slide_id
    assert "lr" in mods[2].params_schema
    assert "lr0" in mods[3].params_schema and "k" in mods[3].params_schema
    kers[3].initialize()
    d3 = kers[3].apply_patch({"lr0": 0.5, "k": 0.2, "t": 4.0})
    eta_val = next(float(v) for k, v in d3.derived_d.items() if k.endswith(".eta_t"))
    assert abs(eta_val - (0.5 / (1.0 + 0.2 * 4.0))) < 1e-3


def test_audit4_visual_clipping_overlap_and_manim_layout_gate() -> None:
    import numpy as np
    from PIL import Image
    from smartcourse.renderers.manim_renderer import _inject_agent_timing_preamble, generate_manim_scene_source
    from smartcourse.runtime.rule_engine import RuleEngine
    from smartcourse.runtime.visual_gate import run_pre_render_gate

    # 1. Bottom-edge clipped text ink on a raw slide frame MUST be blocked by pixel gate!
    img = np.full((720, 1280, 3), (214, 223, 232), dtype=np.uint8)
    img[715:720, 420:820] = (17, 17, 17)  # Simulates clipped bottom bullet line
    clipped_png = TMP_SUP / "clipped_bottom.png"
    clipped_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(img).save(clipped_png)
    vg_bad = run_pre_render_gate(frame_png=clipped_png, expect_subtitle=False)
    assert not vg_bad.passed
    assert any("bottom_content_clipped_at_frame_edge" in v for v in vg_bad.violations)

    # Clean bottom margin passes cleanly
    img_ok = np.full((720, 1280, 3), (214, 223, 232), dtype=np.uint8)
    clean_png = TMP_SUP / "clean_bottom.png"
    Image.fromarray(img_ok).save(clean_png)
    vg_ok = run_pre_render_gate(frame_png=clean_png, expect_subtitle=False)
    assert vg_ok.passed, vg_ok.violations

    # 2. Raw internal code identifiers in Manim Text() MUST be rejected by RuleEngine!
    re_eng = RuleEngine()
    rc_bad = re_eng.check_code("t = Text('a_activated: FALSE -> TRUE', font='Noto Sans CJK SC')")
    assert not rc_bad.passed

    # 3. Stage 4 post_render_gate MUST block failed Manim leaf-mobject layout audit (overlap / clipping / y-axis 2)
    pg_bad = run_post_render_gate(
        selected_engine="manim",
        executed_engine="manim",
        execution_status="passed",
        scene_source="agent_generated",
        manim_layout_report={
            "passed": False,
            "violations": [
                "text_overlap:'w2=0.5'<->'w3=0.4'(0.41x0.18)",
                "binary_y_axis_tick_2_aligned_with_y_equals_1",
                "text_clipped_bottom_or_subtitle:B组(y0=-3.85)",
            ],
        },
    )
    assert not pg_bad.passed
    assert any("text_overlap" in v for v in pg_bad.violations)
    assert any("binary_y_axis_tick_2_aligned_with_y_equals_1" in v for v in pg_bad.violations)

    # 4. Injected agent preamble includes leaf auditor, exact-fit chrome wrapper, and StyleContract helpers
    wrapped = _inject_agent_timing_preamble(
        "class SmartScene(Scene):\n    def construct(self):\n        pass\n",
        theme=None,
        duration_s=4.0,
        beat_timings=None,
        slide_title="测试页",
        layout_json_path=str(TMP_SUP / "layout.json"),
    )
    assert "_sc_audit_scene" in wrapped
    assert "def smart_axes" in wrapped and "def smart_table" in wrapped and "def smart_arrow" in wrapped
    assert "bg_img.set(width=config.frame_width, height=config.frame_height)" in wrapped or "_auto_bg.set(width=config.frame_width, height=config.frame_height)" in wrapped


def test_audit5_v4_composite_scenario_binding_and_conceptual_precision_counterexamples() -> None:
    from smartcourse.contracts import DualGraphKernel, build_mp_neuron_module
    from smartcourse.contracts.projector import format_slot_value
    from smartcourse.contracts.state_history import question_requests_parameter_intervention

    mod = build_mp_neuron_module()
    k = DualGraphKernel(mod)
    k.initialize()

    # Counterexample 1 (V4 turn_06): w=[0.6,0.5,0.4] vs [0.3,0.5,0.4], B=[0,1,0] is 0.5 in BOTH scenarios!
    # Text wrongly claiming "变更前w=[0.6,0.5,0.4]时加权和为0.2，变更后升至0.5" MUST FAIL content_gate!
    k.apply_patch({"w": [0.6, 0.2, 0.4]})
    d_before = dict(k.current_d)
    r_before = dict(k.current_r)
    th_before = dict(k.current_theta)
    s1 = k.apply_patch({"w": [0.6, 0.5, 0.4]})
    s2 = k.apply_patch({"w": [0.3, 0.5, 0.4]})
    eval_scs = [
        {"patch": {"w": [0.6, 0.5, 0.4]}, "theta_after": s1.theta_after, "derived_d": s1.derived_d, "regimes_r": s1.regimes_r},
        {"patch": {"w": [0.3, 0.5, 0.4]}, "theta_after": s2.theta_after, "derived_d": s2.derived_d, "regimes_r": s2.regimes_r},
    ]
    bad_v4_t6 = (
        "先看样本A，输入[1,1,0]。变更前w=[0.6,0.5,0.4]时加权和为1.1，超过阈值1.0，神经元激活。"
        "变更后w=[0.3,0.5,0.4]时加权和降为0.8，低于阈值，不再激活。"
        "再看样本B，输入[0,1,0]。变更前w=[0.6,0.5,0.4]时加权和为0.2，变更后升至0.5，始终未激活。"
    )
    cg_bad_t6 = run_content_gate(
        question="比较权重 w=[0.6,0.5,0.4] 与 w=[0.3,0.5,0.4] 在阈值 1.0 下的输出变化",
        slide_title="权重对照",
        subtitle_text=bad_v4_t6,
        spoken_text=bad_v4_t6,
        projected_consistent=True,
        theta_before=th_before,
        theta_after=s2.theta_after,
        derived_before=d_before,
        derived_after=s2.derived_d,
        regimes_before=r_before,
        regimes_after=s2.regimes_r,
        requested_interventions=[{"w": [0.6, 0.5, 0.4]}, {"w": [0.3, 0.5, 0.4]}],
        evaluated_scenarios=eval_scs,
        params_schema=mod.params_schema,
    )
    assert not cg_bad_t6.passed
    assert any("scenario_subject_value_mismatch" in v or "implicit_direction_contradiction" in v for v in cg_bad_t6.violations), cg_bad_t6.violations

    good_t6 = (
        "先看样本A：w=[0.6,0.5,0.4]时加权和为1.1，高于阈值1.0，输出1；w=[0.3,0.5,0.4]时加权和降为0.8，低于阈值1.0，输出0。"
        "再看样本B：在w=[0.6,0.5,0.4]与w=[0.3,0.5,0.4]两种情形下加权和均为0.5，均低于阈值1.0，始终输出0。"
    )
    cg_ok_t6 = run_content_gate(
        question="比较权重 w=[0.6,0.5,0.4] 与 w=[0.3,0.5,0.4] 在阈值 1.0 下的输出变化",
        slide_title="权重对照",
        subtitle_text=good_t6,
        spoken_text=good_t6,
        projected_consistent=True,
        theta_before=th_before,
        theta_after=s2.theta_after,
        derived_before=d_before,
        derived_after=s2.derived_d,
        regimes_before=r_before,
        regimes_after=s2.regimes_r,
        requested_interventions=[{"w": [0.6, 0.5, 0.4]}, {"w": [0.3, 0.5, 0.4]}],
        evaluated_scenarios=eval_scs,
        params_schema=mod.params_schema,
    )
    assert cg_ok_t6.passed, cg_ok_t6.violations

    # Unpunctuated ASR transcript ("...输出激活情形2，将第一个权重降至0.3，加权和变为0.8...") MUST bind 1.1 to sc1 and 0.8 to sc2!
    asr_t6 = "情形一中W等于0.60.50.4，样本A加权和为1.1超过阈值1.0输出激活情形2，将第一个权重降至0.3，加权和变为0.8，低于阈值输出未激活样本B输入010两种情形下，加权和均为0.5，始终低于阈值1.0。"
    cg_asr_t6 = run_content_gate(
        question="比较权重 w=[0.6,0.5,0.4] 与 w=[0.3,0.5,0.4] 在阈值 1.0 下的输出变化",
        slide_title="两组权重输出对比",
        subtitle_text=asr_t6,
        spoken_text=asr_t6,
        projected_consistent=True,
        theta_before=th_before,
        theta_after=s2.theta_after,
        derived_before=d_before,
        derived_after=s2.derived_d,
        regimes_before=r_before,
        regimes_after=s2.regimes_r,
        requested_interventions=[{"w": [0.6, 0.5, 0.4]}, {"w": [0.3, 0.5, 0.4]}],
        evaluated_scenarios=eval_scs,
        params_schema=mod.params_schema,
    )
    assert cg_asr_t6.passed, cg_asr_t6.violations

    # Counterexample 2A (V4 turn_08): conceptual question MUST NOT attach unrelated theta=0.5015 mutation!
    q_concept = "如果去掉激活函数，让z直接输出，M-P模型还能实现逻辑判断吗？"
    ok_pi, _ = question_requests_parameter_intervention(q_concept, mod.params_schema, {"theta": 0.5015})
    assert not ok_pi
    cg_concept_bad = run_content_gate(
        question=q_concept,
        slide_title="激活函数作用",
        subtitle_text="阈值调整为0.5015后样本B未激活。",
        spoken_text="阈值调整为0.5015后样本B未激活。",
        projected_consistent=True,
        delta_theta={"theta": 0.5015},
        params_schema=mod.params_schema,
    )
    assert not cg_concept_bad.passed
    assert any("unrelated_parameter_mutation_on_conceptual_question" in v for v in cg_concept_bad.violations), cg_concept_bad.violations

    # Counterexample 2B (V4 turn_08 precision): theta=0.5015 MUST preserve 0.5015 & -0.0015 (never 0.5 / -0.0)!
    k2 = DualGraphKernel(mod)
    k2.initialize()
    d_crit = k2.apply_patch({"theta": 0.5015})
    assert d_crit.derived_d["activate_b.th"] == 0.5015
    assert d_crit.derived_d["activate_b.margin"] == -0.0015
    assert format_slot_value(0.5015) == "0.5015"
    assert format_slot_value(-0.0015) == "-0.0015"
    assert format_slot_value(-0.0) == "0.0"

    # And any text containing "-0.0" or equal z=0.5/th=0.5 claiming inactive MUST FAIL content_gate!
    cg_round_bad = run_content_gate(
        question="把阈值提高到 0.5015 会怎样？",
        slide_title="临界阈值",
        subtitle_text="样本B的z=0.5，阈值增大到0.5，差值降为-0.0，输出从1变为0，未激活。",
        spoken_text="样本B的z=0.5，阈值增大到0.5，差值降为-0.0，输出从1变为0，未激活。",
        projected_consistent=True,
        delta_theta={"theta": 0.5015},
        derived_after={"sample_b.z": 0.5, "activate_b.th": 0.5, "activate_b.y": 0},
        params_schema=mod.params_schema,
    )
    assert not cg_round_bad.passed
    assert any("negative_zero_display_artifact" in v for v in cg_round_bad.violations)
    assert any("display_rounding_contradicts_decision" in v or "displayed_equality_contradicts_inactive_claim" in v for v in cg_round_bad.violations)

    # Transition wording check ("样本A由未激活变为激活", "样本B从未激活翻转为激活" when 0 -> 1 MUST PASS; wrong direction MUST FAIL)
    cg_trans_ok = run_content_gate(
        question="把权重设为 w=[0.6,0.5,0.4] 并把阈值从 1.0 降到 0.4 会怎样？",
        slide_title="双样本同时激活",
        subtitle_text="阈值降到0.4后，样本A由未激活变为激活输出1，样本B从未激活翻转为激活输出1。",
        spoken_text="阈值降到0.4后，样本A由未激活变为激活输出1，样本B从未激活翻转为激活输出1。",
        projected_consistent=True,
        delta_theta={"w": [0.6, 0.5, 0.4], "theta": 0.4},
        derived_before={"sample_a.z": 0.8, "sample_b.z": 0.5, "activate_a.y": 0, "activate_b.y": 0, "activate_b.th": 1.0},
        derived_after={"sample_a.z": 1.1, "sample_b.z": 0.5, "activate_a.y": 1, "activate_b.y": 1, "activate_b.th": 0.4},
        params_schema=mod.params_schema,
    )
    assert cg_trans_ok.passed, cg_trans_ok.violations

    cg_trans_bad = run_content_gate(
        question="把权重设为 w=[0.6,0.5,0.4] 并把阈值从 1.0 降到 0.4 会怎样？",
        slide_title="双样本同时激活",
        subtitle_text="阈值降到0.4后，样本A由激活变为未激活输出0，样本B从未激活变为未激活。",
        spoken_text="阈值降到0.4后，样本A由激活变为未激活输出0，样本B从未激活变为未激活。",
        projected_consistent=True,
        delta_theta={"w": [0.6, 0.5, 0.4], "theta": 0.4},
        derived_before={"sample_a.z": 0.8, "sample_b.z": 0.5, "activate_a.y": 0, "activate_b.y": 0, "activate_b.th": 1.0},
        derived_after={"sample_a.z": 1.1, "sample_b.z": 0.5, "activate_a.y": 1, "activate_b.y": 1, "activate_b.th": 0.4},
        params_schema=mod.params_schema,
    )
    assert not cg_trans_bad.passed
    assert any("subject_state_contradiction" in v for v in cg_trans_bad.violations)

    # Unpunctuated ASR gap check ("样本B加权和为0.2，同样低于阈值差值-0.8") MUST NOT compare 0.2 < -0.8!
    cg_asr_gap = run_content_gate(
        question="在阈值 1.0 下，把第二个权重降到 0.2 会怎样？",
        slide_title="降权重验证",
        subtitle_text="样本A加权和为0.8，低于阈值1.0，差值-0.2，输出翻转为未激活样本B加权和为0.2，同样低于阈值差值-0.8，仍保持未激活。",
        spoken_text="样本A加权和为0.8，低于阈值1.0，差值-0.2，输出翻转为未激活样本B加权和为0.2，同样低于阈值差值-0.8，仍保持未激活。",
        projected_consistent=True,
        delta_theta={"w": [0.6, 0.2, 0.4]},
        derived_before={"sample_a.z": 1.1, "sample_b.z": 0.5, "activate_a.y": 1, "activate_b.y": 0, "activate_b.th": 1.0},
        derived_after={"sample_a.z": 0.8, "sample_b.z": 0.2, "activate_a.y": 0, "activate_b.y": 0, "activate_b.th": 1.0},
        params_schema=mod.params_schema,
    )
    assert cg_asr_gap.passed, cg_asr_gap.violations

    # Equal-threshold activation sentence mentioning another inactive input ("阈值调到0.5，样本B加权和为0.5激活，但输入(0,0)未激活") MUST PASS!
    cg_eq_ok = run_content_gate(
        question="阈值调到0.5时B是否激活？",
        slide_title="阈值等于加权和",
        subtitle_text="阈值调到0.5，样本B加权和为0.5达到阈值激活输出1，但输入(0,0)加权和0.0未激活。",
        spoken_text="阈值调到0.5，样本B加权和为0.5达到阈值激活输出1，但输入(0,0)加权和0.0未激活。",
        projected_consistent=True,
        delta_theta={"theta": 0.5},
        derived_after={"sample_a.z": 1.1, "sample_b.z": 0.5, "activate_a.y": 1, "activate_b.y": 1, "activate_b.th": 0.5},
        params_schema=mod.params_schema,
    )
    assert cg_eq_ok.passed, cg_eq_ok.violations

    # Conditional clause after outcome verb ("学习率增至0.75则正负交替震荡趋稳，超过1.0时直接发散") MUST NOT be mis-parsed as 0.75 > 1.0!
    cg_opt_ok = run_content_gate(
        question="讲解第 3 页：典型例题：学习率 η 对轨迹的影响",
        slide_title="学习率对轨迹的影响",
        subtitle_text="学习率增至0.75则正负交替震荡趋稳，超过1.0时直接发散。",
        spoken_text="学习率增至零点七五则正负交替震荡趋稳，超过一点零时直接发散。",
        projected_consistent=True,
    )
    assert cg_opt_ok.passed, cg_opt_ok.violations


def test_audit6_supervision_round3_counterexamples() -> None:
    from smartcourse.contracts import DualGraphKernel, build_bayes_module, build_matmul_module, build_mp_neuron_module
    from smartcourse.contracts.state_history import parse_composite_interventions

    # 1A. su_ch4/turn_08: stale threshold 1.0 in question & unexecuted x3=1 MUST FAIL; x3=1 MUST parse & execute to z=1.5!
    mp = build_mp_neuron_module()
    live_mp_th = {"w": [0.6, 0.5, 0.4], "theta": 0.4, "x_a": [1, 1, 0], "x_b": [0, 1, 0]}
    stale_q = "当前参数下x_a=[1,1,0]加权求和为1.1超过阈值1.0输出1，那若把x3从0改成1，z会变成多少？"
    cg_stale = run_content_gate(
        question=stale_q,
        slide_title="输入变化",
        subtitle_text="当前样本A加权和1.1，若把x3改成1则z变为1.5。",
        spoken_text="当前样本A加权和一点一，若把x3改成一则z变为一点五。",
        projected_consistent=True,
        theta_before=live_mp_th,
        theta_after=live_mp_th,
        delta_theta={},
        params_schema=mp.params_schema,
    )
    assert not cg_stale.passed
    assert any("question_stale_state_mismatch" in v for v in cg_stale.violations), cg_stale.violations
    assert any("question_target_param_mismatch" in v for v in cg_stale.violations), cg_stale.violations

    live_q_x3 = "当前阈值0.4下，若把样本A的x3从0改成1，加权和z会变成多少？"
    scs_x3 = parse_composite_interventions(live_q_x3, live_mp_th, mp.params_schema)
    assert scs_x3 == [{"x_a": [1, 1, 1]}], scs_x3
    k_mp = DualGraphKernel(mp)
    k_mp.initialize()
    k_mp.apply_patch({"theta": 0.4})
    d_x3 = k_mp.apply_patch(scs_x3[0])
    assert abs(d_x3.derived_d["sample_a.z"] - 1.5) < 1e-6

    # 1B. su_ch4/turn_12: explicit baseline 1.0 -> 0.5 when inherited theta=0.4 MUST evaluate [1.0, 0.5] & block "从0.4增大到0.5"!
    q_t12 = "权重 w=[0.6,0.5,0.4] 时把阈值从 1.0 降到 0.5，B 是否激活？AND 门的有效阈值范围是多少？"
    scs_t12 = parse_composite_interventions(q_t12, live_mp_th, mp.params_schema)
    assert len(scs_t12) == 2 and scs_t12[0]["theta"] == 1.0 and scs_t12[1]["theta"] == 0.5, scs_t12
    k_b = DualGraphKernel(mp)
    k_b.initialize()
    d_10 = k_b.apply_patch(scs_t12[0])
    d_05 = k_b.apply_patch(scs_t12[1])
    assert d_10.derived_d["activate_b.y"] == 0 and d_05.derived_d["activate_b.y"] == 1
    eval_t12 = [
        {"patch": scs_t12[0], "theta_after": d_10.theta_after, "derived_d": d_10.derived_d, "regimes_r": d_10.regimes_r},
        {"patch": scs_t12[1], "theta_after": d_05.theta_after, "derived_d": d_05.derived_d, "regimes_r": d_05.regimes_r},
    ]
    from smartcourse.pipeline_v2 import _compute_logic_gate_facts

    lg_05 = _compute_logic_gate_facts([0.6, 0.5, 0.4], 0.5)
    cg_t12_bad = run_content_gate(
        question=q_t12,
        slide_title="逻辑门阈值",
        subtitle_text="阈值从 0.4 增大到 0.5，B 的加权和为 0.5 仍然激活，AND 门有效区间为 0.6 < θ ≤ 1.1。",
        spoken_text="阈值从零点四增大到零点五，B的加权和为零点五仍然激活，AND门有效区间为零点六小于阈值小于等于一点一。",
        projected_consistent=True,
        theta_before=live_mp_th,
        theta_after=d_05.theta_after,
        derived_before=d_10.derived_d,
        derived_after=d_05.derived_d,
        requested_interventions=scs_t12,
        evaluated_scenarios=eval_t12,
        extra_computed_facts={"logic_gate_analysis": lg_05},
        params_schema=mp.params_schema,
    )
    assert not cg_t12_bad.passed
    assert any("explicit_question_baseline_contradiction" in v or "start_value_contradiction" in v for v in cg_t12_bad.violations), cg_t12_bad.violations

    # 2. linalg/turn_03: "把 a00 从 1.2 改成 -1.0" MUST parse -1.0 (NEVER -2.2!), compute det=-1.9, C[0]=[-2.0, 0.5]!
    la = build_matmul_module()
    q_la = "如果把 a00 从 1.2 改成 -1.0，行列式变负后矩阵还保持可逆吗？"
    scs_la = parse_composite_interventions(q_la, la.initial_theta, la.params_schema)
    assert scs_la == [{"a00": -1.0}], scs_la
    k_la = DualGraphKernel(la)
    k_la.initialize()
    d_la = k_la.apply_patch(scs_la[0])
    assert abs(d_la.derived_d["det_a.det"] - (-1.9)) < 1e-6
    assert abs(d_la.derived_d["product.c00"] - (-2.0)) < 1e-6
    assert abs(d_la.derived_d["product.c01"] - 0.5) < 1e-6
    # Relative delta check ("把 a00 减少 0.5" -> 1.2 - 0.5 = 0.7)
    assert parse_composite_interventions("把 a00 减少 0.5 后行列式如何变化？", la.initial_theta, la.params_schema) == [{"a00": 0.7}]
    # Wrong execution -2.2 & wrong start value "行列式从 -3.7 变为负值" MUST BOTH FAIL content_gate!
    cg_la_bad = run_content_gate(
        question=q_la,
        slide_title="矩阵可逆性",
        subtitle_text="将 a00 从 1.2 改为 -2.2，行列式从 -3.7 变为负值，矩阵依然可逆。",
        spoken_text="将 a00 从一点二改为负二点二，行列式从负三点七变为负值，矩阵依然可逆。",
        projected_consistent=True,
        theta_before=la.initial_theta,
        theta_after={**la.initial_theta, "a00": -2.2},
        derived_before={"det_a.det": 1.4},
        derived_after={"det_a.det": -3.7},
        params_schema=la.params_schema,
    )
    assert not cg_la_bad.passed
    assert any("question_target_param_mismatch" in v for v in cg_la_bad.violations), cg_la_bad.violations
    assert any("start_value_contradiction" in v for v in cg_la_bad.violations), cg_la_bad.violations

    # 3A. prob_bayes/turn_02: "当前TP=2、FP=3... 使TP增大到5" MUST parse TP=5.0 AND block calling posterior 0.4 "灵敏度"!
    tp_schema = {"TP": {"type": "float", "min": 0.0, "max": 50.0}, "FP": {"type": "float", "min": 0.0, "max": 50.0}}
    q_pb2 = "当前TP=2、FP=3，后验概率P(D|+)是多少？如果提高灵敏度使TP增大到5，结果会怎么变？"
    scs_pb2 = parse_composite_interventions(q_pb2, {"TP": 2.0, "FP": 3.0}, tp_schema)
    assert scs_pb2 == [{"TP": 5.0}], scs_pb2
    cg_pb2_bad = run_content_gate(
        question=q_pb2,
        slide_title="后验计算",
        subtitle_text="当前 TP=2.0，FP=3.0。后验概率 P(D|+) = 0.40，即灵敏度 PD=0.4。若 TP 增至 5 则灵敏度显著上升。",
        spoken_text="当前TP等于二，FP等于三。后验概率等于零点四，即灵敏度等于零点四。灵敏度显著上升。",
        projected_consistent=True,
        theta_before={"TP": 2.0, "FP": 3.0},
        theta_after={"TP": 2.0, "FP": 3.0},
        derived_after={"eval.PD": 0.4, "eval.TP": 2.0, "eval.FP": 3.0},
        params_schema=tp_schema,
    )
    assert not cg_pb2_bad.passed
    assert any("question_target_param_mismatch" in v for v in cg_pb2_bad.violations), cg_pb2_bad.violations
    assert any("quantity_definition_conflation" in v for v in cg_pb2_bad.violations), cg_pb2_bad.violations
    assert any("uncomputable_quantity_claimed" in v for v in cg_pb2_bad.violations), cg_pb2_bad.violations

    # 3B. prob_bayes/turn_04: "真阳性联合概率从0.0495增大" when actual is 0.045 -> 0.0495 MUST FAIL!
    bm = build_bayes_module()
    cg_pb4_bad = run_content_gate(
        question="灵敏度从0.9提高到0.99，在P(D)=0.05时后验概率能超过一半吗？",
        slide_title="灵敏度与后验",
        subtitle_text="将灵敏度从0.9提高到0.99，真阳性联合概率从0.0495增大，后验概率升至0.3426。",
        spoken_text="将灵敏度从零点九提高到零点九九，真阳性联合概率从零点零四九五增大，后验概率升至零点三四二六。",
        projected_consistent=True,
        theta_before={"prior": 0.05, "sensitivity": 0.9, "specificity": 0.9},
        theta_after={"prior": 0.05, "sensitivity": 0.99, "specificity": 0.9},
        derived_before={"joint.tp": 0.045, "joint.fp": 0.095, "joint.p_pos": 0.14, "posterior.posterior": 0.3214},
        derived_after={"joint.tp": 0.0495, "joint.fp": 0.095, "joint.p_pos": 0.1445, "posterior.posterior": 0.3426},
        params_schema=bm.params_schema,
    )
    assert not cg_pb4_bad.passed
    assert any("start_value_contradiction" in v for v in cg_pb4_bad.violations), cg_pb4_bad.violations

    cg_pb4_ok = run_content_gate(
        question="灵敏度从0.9提高到0.99，在P(D)=0.05时后验概率能超过一半吗？",
        slide_title="灵敏度与后验",
        subtitle_text="将灵敏度从0.9提高到0.99，真阳性联合概率从0.045增至0.0495，假阳性联合概率保持0.095，后验概率升至0.3426，仍未过半。",
        spoken_text="将灵敏度从零点九提高到零点九九，真阳性联合概率从零点零四五增至零点零四九五，假阳性联合概率保持零点零九五，后验概率升至零点三四二六，仍未过半。",
        projected_consistent=True,
        theta_before={"prior": 0.05, "sensitivity": 0.9, "specificity": 0.9},
        theta_after={"prior": 0.05, "sensitivity": 0.99, "specificity": 0.9},
        derived_before={"joint.tp": 0.045, "joint.fp": 0.095, "joint.p_pos": 0.14, "posterior.posterior": 0.3214},
        derived_after={"joint.tp": 0.0495, "joint.fp": 0.095, "joint.p_pos": 0.1445, "posterior.posterior": 0.3426},
        params_schema=bm.params_schema,
    )
    assert cg_pb4_ok.passed, cg_pb4_ok.violations

    # 3C. Unpunctuated ASR transcript ("后验概率公式为PB加等于TP除以TP加FPTP从2.0增大到5.0FP保持3.0不变，后验概率从0.4升至0.625") MUST PASS!
    cg_pb2_asr_ok = run_content_gate(
        question=q_pb2,
        slide_title="TP变化对后验概率的影响",
        subtitle_text="后验概率公式为PB加等于TP除以TP加FPTP从2.0增大到5.0FP保持3.0不变，后验概率从0.4升至0.625。",
        spoken_text="后验概率公式为PB加等于TP除以TP加FPTP从2.0增大到5.0FP保持3.0不变，后验概率从0.4升至0.625。",
        projected_consistent=True,
        theta_before={"TP": 2.0, "FP": 3.0},
        theta_after={"TP": 5.0, "FP": 3.0},
        derived_before={"eval.posterior_prob": 0.4, "eval.TP": 2.0, "eval.FP": 3.0},
        derived_after={"eval.posterior_prob": 0.625, "eval.TP": 5.0, "eval.FP": 3.0},
        params_schema=tp_schema,
    )
    assert cg_pb2_asr_ok.passed, cg_pb2_asr_ok.violations

    # 3D. Valid small negative numbers like -0.003 ("负零点零零三") MUST NOT trigger negative_zero_display_artifact!
    cg_small_neg = run_content_gate(
        question="学习率取 0.5015 时收缩因子是多少？",
        slide_title="临界收缩因子",
        subtitle_text="学习率取 0.5015 时，收缩因子为 -0.003，进入正负交替衰减区间。",
        spoken_text="学习率取零点五零一五时，收缩因子为负零点零零三，进入正负交替衰减区间。",
        projected_consistent=True,
    )
    assert cg_small_neg.passed, cg_small_neg.violations


def test_audit7_general_formula_fidelity_vector_basis_and_pptx_parsing() -> None:
    from smartcourse.contracts.course_compiler import (
        SlideCompilation,
        _decode_symbol_pua,
        _is_date_or_page_noise,
        _try_compile_formula_algebraic,
        parse_pptx_structure,
    )
    from smartcourse.contracts.projector import tts_normalize
    from smartcourse.runtime.validation_pipeline import verify_slide_formula_fidelity

    # 1A. Finite-increment vs instantaneous derivative counterexample (general F08-1 & F08-2B & F08-2C):
    # Claiming v_x = 8 - 8t - 4Δt is instantaneous velocity / derivative MUST FAIL; average vs instantaneous MUST PASS!
    eqs_kin = [
        "∴ v̄_x = Δx / Δt = 8 - 8t - 4Δt",
        "x = 10 + 8t - 4t²",
        "∴ v_x = dx/dt = 8 - 8t",
    ]
    bad_inst_sub = "将位移方程对时间求导，即可得到瞬时速度方程 v_x = 8 - 8t - 4Δt。"
    cg_bad_inst = run_content_gate(
        question="讲解本页运动学速度推导",
        slide_title="平均速度与瞬时速度",
        subtitle_text=bad_inst_sub,
        spoken_text=tts_normalize(bad_inst_sub),
        projected_consistent=True,
        slide_equations=eqs_kin,
    )
    assert not cg_bad_inst.passed
    assert any("finite_increment_claimed_as_instantaneous_derivative" in v for v in cg_bad_inst.violations), cg_bad_inst.violations
    assert any("slide_lhs_formula_mismatch" in v or "derivative_calculus_mismatch" in v for v in cg_bad_inst.violations), cg_bad_inst.violations

    good_kin_sub = "有限时间间隔内的平均速度为 v̄_x = 8 - 8t - 4Δt；对位移方程 x = 10 + 8t - 4t² 求导得到瞬时速度 v_x = 8 - 8t。"
    cg_good_kin = run_content_gate(
        question="讲解本页运动学速度推导",
        slide_title="平均速度与瞬时速度",
        subtitle_text=good_kin_sub,
        spoken_text=tts_normalize(good_kin_sub),
        projected_consistent=True,
        slide_equations=eqs_kin,
    )
    assert cg_good_kin.passed, cg_good_kin.violations

    # 1B. Algebraic constraint contradiction (general F08-2A):
    # Swapping hypotenuse l and leg h (x²+l²=h² vs slide's x²=l²-h²) MUST FAIL on BOTH subtitle and spoken Chinese!
    eqs_rope = ["x^2 = l^2 - h^2"]
    rels_rope = ["直角三角形模型：斜边为绳长l，直角边为h与x", "几何约束：x^2 + h^2 = l^2"]
    bad_rope_sub = "小船、滑轮与绳构成直角三角形，几何约束为x²+l²=h²。"
    bad_rope_spk = "小船、滑轮与绳构成直角三角形，几何约束为x的平方加l的平方等于h的平方。"
    cg_bad_rope = run_content_gate(
        question="讲解几何约束与关联速度",
        slide_title="绳拉小船几何约束",
        subtitle_text=bad_rope_sub,
        spoken_text=bad_rope_spk,
        projected_consistent=True,
        slide_equations=eqs_rope,
        slide_visual_relationships=rels_rope,
    )
    assert not cg_bad_rope.passed
    assert any("slide_equation_algebraic_contradiction:subtitle_text" in v for v in cg_bad_rope.violations), cg_bad_rope.violations
    assert any("slide_equation_algebraic_contradiction:spoken_text" in v for v in cg_bad_rope.violations), cg_bad_rope.violations

    good_rope_sub = "小船、滑轮与绳构成直角三角形，斜边为绳长l，几何约束满足x²+h²=l²，即x²=l²-h²。"
    cg_good_rope = run_content_gate(
        question="讲解几何约束与关联速度",
        slide_title="绳拉小船几何约束",
        subtitle_text=good_rope_sub,
        spoken_text=tts_normalize(good_rope_sub),
        projected_consistent=True,
        slide_equations=eqs_rope,
        slide_visual_relationships=rels_rope,
    )
    assert cg_good_rope.passed, cg_good_rope.violations

    # 1C. Independent unseen physics equations (proves generality beyond any single course!)
    ok_sign_bad, _, v_sign_bad = verify_slide_formula_fidelity(
        text="匀加速位移公式为 s = v0*t - 0.5*a*t²。",
        slide_equations=["s = v0*t + 0.5*a*t^2"],
    )
    assert not ok_sign_bad and any("slide_equation_algebraic_contradiction" in v for v in v_sign_bad), v_sign_bad

    ok_pyth_bad, _, v_pyth_bad = verify_slide_formula_fidelity(
        text="由直角三角形斜边 c 可得 a² + c² = b²。",
        slide_equations=["a^2 + b^2 = c^2"],
    )
    assert not ok_pyth_bad and any("slide_equation_algebraic_contradiction" in v for v in v_pyth_bad), v_pyth_bad

    # 1D. Instantaneous velocity mislabel WITHOUT '=' sign and spoken Chinese delta
    ok_noeq, _, v_noeq = verify_slide_formula_fidelity(
        text="由此得到瞬时速度为 8 - 8t - 4Δt。",
        slide_equations=["x = 10 + 8t - 4t^2", "v_x = 8 - 8t"],
    )
    assert not ok_noeq and any("finite_increment_claimed_as_instantaneous_derivative" in v for v in v_noeq), v_noeq

    ok_spk_delta, _, v_spk_delta = verify_slide_formula_fidelity(
        text="求导后瞬时速度为 8 减 8t 减 4 德尔塔 t。",
        slide_equations=["x = 10 + 8t - 4t^2", "v_x = 8 - 8t"],
        field_name="spoken_text",
    )
    assert not ok_spk_delta and any("finite_increment_claimed_as_instantaneous_derivative" in v for v in v_spk_delta), v_spk_delta

    # 2. Cartesian unit basis vector expansion (r_1 = x_1 i + y_1 j + z_1 k):
    # MUST NOT treat i, j, k as scalar params; (2, 4, 6) -> sqrt(56) ≈ 7.4833 with direction cosines & displacement!
    import math as _math
    from smartcourse.contracts.course_compiler import synthesize_executable_module
    from smartcourse.runtime.validation_pipeline import humanize_math_key, strip_markdown_and_internal_tokens

    vec_slide = SlideCompilation(
        slide_num=5,
        title="位矢与位移",
        body_texts=["位移 Δr = r_2 - r_1"],
        equations=["r_1 = x_1 i + y_1 j + z_1 k", "r_2 = x_2 i + y_2 j + z_2 k", "Δr = r_2 - r_1"],
        computable=True,
    )
    vec_mod = _try_compile_formula_algebraic(vec_slide, "general_stem")
    assert vec_mod is not None
    assert "i" not in vec_mod.params_schema and "j" not in vec_mod.params_schema and "k" not in vec_mod.params_schema
    assert {"x_1", "y_1", "z_1", "x_2", "y_2", "z_2"} <= set(vec_mod.params_schema.keys())
    assert vec_mod.bindings.get("data_origin") == "illustrative_example"
    from smartcourse.contracts import DualGraphKernel
    from smartcourse.contracts.state_history import parse_composite_interventions, question_requests_parameter_intervention

    vk = DualGraphKernel(vec_mod)
    d_vec = vk.initialize()
    # Default illustrative (2, 4, 6) -> sqrt(4 + 16 + 36) = sqrt(56) ≈ 7.4833 (NEVER 68!)
    assert abs(float(d_vec.derived_d["eval.r_1_mag"]) - _math.sqrt(56.0)) < 1e-3, d_vec.derived_d
    assert abs(float(d_vec.derived_d["eval.r_1_dir_x"]) - 2.0 / _math.sqrt(56.0)) < 1e-3
    assert abs(float(d_vec.derived_d["eval.r_1_dir_y"]) - 4.0 / _math.sqrt(56.0)) < 1e-3
    assert abs(float(d_vec.derived_d["eval.r_1_dir_z"]) - 6.0 / _math.sqrt(56.0)) < 1e-3
    # Displacement from (2,4,6) to (5,8,6): Δr = (3, 4, 0), |Δr| = 5.0
    assert abs(float(d_vec.derived_d["eval.delta_mag"]) - 5.0) < 1e-3

    # 2A. V3 turn_05 regression: hypothetical endpoint intervention "若把末位置z坐标改成10" MUST parse to z_2=10.0,
    # execute via kernel -> sqrt(3^2+4^2+4^2)=sqrt(41)≈6.4031, AND block unexecuted hallucination "约等于6.16"!
    q_v3 = "当前z方向位移为零，若把末位置z坐标改成10，位移大小会怎么变？"
    parsed_v3 = parse_composite_interventions(q_v3, d_vec.theta_after, vec_mod.params_schema)
    assert parsed_v3 == [{"z_2": 10.0}], parsed_v3
    ok_req, _ = question_requests_parameter_intervention(q_v3, vec_mod.params_schema, {"z_2": 10.0})
    assert ok_req
    d_after_10 = vk.apply_patch({"z_2": 10.0})
    assert abs(float(d_after_10.derived_d["eval.d_z"]) - 4.0) < 1e-4
    assert abs(float(d_after_10.derived_d["eval.delta_mag"]) - _math.sqrt(41.0)) < 1e-3

    # Unexecuted delta_theta={} with hallucinated 6.16 MUST fail Stage 2 content_gate!
    cg_halluc = run_content_gate(
        question=q_v3,
        slide_title="位移与z坐标的关系",
        subtitle_text="当前位移模长为5.0。若把末位置z坐标改成10，位移模长将增大为根号下3²加4²加4²，约等于6.16。",
        spoken_text="当前位移模长为五点零。若把末位置z坐标改成十，位移模长将增大为根号下三的平方加四的平方加四的平方，约等于六点一六。",
        projected_consistent=True,
        delta_theta={},
        theta_before=d_vec.theta_after,
        theta_after=d_vec.theta_after,
        derived_before=d_vec.derived_d,
        derived_after=d_vec.derived_d,
        params_schema=vec_mod.params_schema,
    )
    assert not cg_halluc.passed
    assert any("unexecuted_numeric_intervention_in_question" in v for v in cg_halluc.violations), cg_halluc.violations
    assert any("inline_radical_arithmetic_error" in v for v in cg_halluc.violations), cg_halluc.violations
    assert any("ungrounded_result_without_kernel_execution" in v for v in cg_halluc.violations), cg_halluc.violations

    # 2A-general. Arbitrary variable names + negative sign preservation + slide_original data_origin (ZERO x_1/y_1/z_1 dependency!)
    gen_vec_slide = SlideCompilation(
        slide_num=12,
        title="一般矢量差与负分量",
        body_texts=["已知 u_a = 1, v_a = 2, u_b = 4, v_b = 6"],
        equations=["p_a = u_a i - v_a j", "p_b = u_b i - v_b j", "Δp = p_b - p_a"],
        computable=True,
    )
    gen_mod = _try_compile_formula_algebraic(gen_vec_slide, "general_stem")
    assert gen_mod is not None
    assert gen_mod.bindings.get("data_origin") == "slide_original"
    gk = DualGraphKernel(gen_mod)
    gd0 = gk.initialize()
    # p_a = (1, -2) -> dir_y MUST be negative (-2 / sqrt(5)); p_b = (4, -6) -> Δp = (3, -4) -> |Δp| = 5.0!
    assert float(gd0.derived_d["eval.p_a_dir_y"]) < -0.85, gd0.derived_d
    assert abs(float(gd0.derived_d["eval.d_y"]) - (-4.0)) < 1e-4, gd0.derived_d
    assert abs(float(gd0.derived_d["eval.delta_mag"]) - 5.0) < 1e-4, gd0.derived_d

    # Uncompilable vector expression (e.g. cross product with i,j,k) MUST flag warning and return None (no bogus scalar module!)
    bad_vec_slide = SlideCompilation(
        slide_num=6,
        title="矢量叉乘",
        equations=["c = a × (i + j)"],
        computable=True,
    )
    assert synthesize_executable_module(bad_vec_slide, "general_stem", llm=None) is None
    assert bad_vec_slide.unrecognized_warning == "vector_basis_equation_uncompiled_stopped"

    # 2B. Internal field leak & Markdown leak check (Item 4) + Derivative sign omission check (Item 6 Slide 21)
    assert humanize_math_key("eval.r_1_mag") == "|r_1|（模长）"
    assert humanize_math_key("eval.r_1_dir_x") == "r_1 方向余弦 cosα"
    assert strip_markdown_and_internal_tokens("位矢 **r** 的模长 eval.r_1_mag") == "位矢 r 的模长 |r_1|（模长）"

    cg_leak = run_content_gate(
        question="把 x_1 改为 2 时 eval.r_1_mag 是多少？",
        slide_title="位矢 **r** 分析",
        subtitle_text="计算结果 eval.r_1_mag 为 7.4833。",
        spoken_text="计算结果 eval.r_1_mag 为 7.4833。",
        projected_consistent=True,
    )
    assert not cg_leak.passed and any("internal_code_token_leaked_in_speech" in v for v in cg_leak.violations), cg_leak.violations

    ok_sign_deriv, _, v_sign_deriv = verify_slide_formula_fidelity(
        text="收绳速率 v = dl/dt，船速 u = dx/dt。",
        slide_equations=["x^2 = l^2 - h^2", "v = -dl/dt", "u = -(sqrt(x^2+h^2)/x)*v"],
    )
    assert not ok_sign_deriv and any("derivative_sign_omitted" in v for v in v_sign_deriv), v_sign_deriv

    # 3. Symbol PUA decoding, date/page noise filtering, and PPTX superscript/placeholder parsing
    assert _decode_symbol_pua("P\uf0ae Q, \uf071, \uf044t") == "P→ Q, θ, Δt"
    assert _is_date_or_page_noise("2021-2-20", 15) and _is_date_or_page_noise("2", 2)
    assert not _is_date_or_page_noise("第二章 质点力学", 2)

    # Build a tiny synthetic PPTX with dt/sldNum placeholders FIRST and superscript 4t^2 to verify general XML parser!
    import zipfile

    syn_pptx = TMP_SUP / "synthetic_date_sup.pptx"
    syn_pptx.parent.mkdir(parents=True, exist_ok=True)
    pres_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst>'
        '<p:sldSz cx="12192000" cy="6858000"/>'
        "</p:presentation>"
    )
    pres_rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>'
        "</Relationships>"
    )
    slide1_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<p:cSld><p:spTree>"
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Date"/><p:cNvSpPr/><p:nvPr><p:ph type="dt"/></p:nvPr></p:nvSpPr>'
        '<p:spPr/><p:txBody><a:bodyPr/><a:p><a:r><a:t>2021-2-20</a:t></a:r></a:p></p:txBody></p:sp>'
        '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Num"/><p:cNvSpPr/><p:nvPr><p:ph type="sldNum"/></p:nvPr></p:nvSpPr>'
        '<p:spPr/><p:txBody><a:bodyPr/><a:p><a:r><a:t>1</a:t></a:r></a:p></p:txBody></p:sp>'
        '<p:sp><p:nvSpPr><p:cNvPr id="4" name="Heading"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="500000" y="300000"/><a:ext cx="8000000" cy="800000"/></a:xfrm></p:spPr>'
        '<p:txBody><a:bodyPr/><a:p><a:r><a:rPr sz="3200"/><a:t>抛体运动方程</a:t></a:r></a:p></p:txBody></p:sp>'
        '<p:sp><p:nvSpPr><p:cNvPr id="5" name="Body"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="500000" y="2000000"/><a:ext cx="8000000" cy="800000"/></a:xfrm></p:spPr>'
        '<p:txBody><a:bodyPr/><a:p>'
        '<a:r><a:rPr sz="2000"/><a:t>x = 10 + 8t - 4t</a:t></a:r>'
        '<a:r><a:rPr sz="2000" baseline="30000"/><a:t>2</a:t></a:r>'
        "</a:p></p:txBody></p:sp>"
        "</p:spTree></p:cSld></p:sld>"
    )
    with zipfile.ZipFile(str(syn_pptx), "w") as zf:
        zf.writestr("ppt/presentation.xml", pres_xml)
        zf.writestr("ppt/_rels/presentation.xml.rels", pres_rels)
        zf.writestr("ppt/slides/slide1.xml", slide1_xml)
    parsed_slides, _ = parse_pptx_structure(syn_pptx)
    assert len(parsed_slides) == 1
    assert parsed_slides[0].title == "抛体运动方程", parsed_slides[0].title
    assert any("4t^2" in eq for eq in parsed_slides[0].equations), parsed_slides[0].equations


def test_audit8_v4_self_audit_physics_tts_algebra_and_subtitle_safe_band() -> None:
    """General counterexample tests for the 7 defects caught during direct V4 self-audit."""
    import numpy as np
    from PIL import Image
    from smartcourse.agents.base import clean_zh_text
    from smartcourse.contracts.course_compiler import SlideCompilation, _try_compile_formula_algebraic
    from smartcourse.contracts import DualGraphKernel
    from smartcourse.contracts.projector import tts_normalize
    from smartcourse.pipeline_v2 import _fit_orig_slide_above_subtitle_band
    from smartcourse.runtime.validation_pipeline import verify_slide_formula_fidelity

    # 1. Same-sign negative velocity & acceleration MUST reject "减速" (speed increases along -x!)
    boat_eqs = [
        "x^2 = l^2 - h^2",
        "u = dx/dt = -(sqrt(x^2 + h^2)/x)v",
        "a = du/dt = -(v^2h^2)/x^3",
    ]
    ok_dec, _, v_dec = verify_slide_formula_fidelity(
        text="再对速度表达式求导得到加速度为负值，说明小船做减速运动且方向与x轴正向相反。",
        slide_equations=boat_eqs,
    )
    assert not ok_dec and any("kinematics_same_sign_va_mislabelled_deceleration" in v for v in v_dec), v_dec
    ok_acc, _, v_acc = verify_slide_formula_fidelity(
        text="速度和加速度均为负值且同向，说明小船沿x轴负向做加速运动。",
        slide_equations=boat_eqs,
    )
    assert ok_acc, v_acc

    # 2. Scalar speed vs vector displacement / position-derivative MUST be distinguished
    speed_eqs = ["v = lim(Δt→0) Δs/Δt = ds/dt = |dr/dt|", "⟨v⟩ ≡ v̄ ≡ Δs/Δt"]
    speed_vrel = ["大括号将平均速率和瞬时速率公式归纳为“均为标量”"]
    ok_sp_bad, _, v_sp_bad = verify_slide_formula_fidelity(
        text="平均速率是位移与时间之比，而瞬时速率为位矢对时间的导数。",
        slide_equations=speed_eqs,
        slide_visual_relationships=speed_vrel,
    )
    assert not ok_sp_bad
    assert any("scalar_speed_confused_with_displacement" in v for v in v_sp_bad), v_sp_bad
    assert any("scalar_speed_confused_with_vector_derivative" in v for v in v_sp_bad), v_sp_bad

    ok_sp_good, _, v_sp_good = verify_slide_formula_fidelity(
        text="平均速率是路程与时间之比，而瞬时速率是路程对时间的导数，等于瞬时速度的大小。",
        slide_equations=speed_eqs,
        slide_visual_relationships=speed_vrel,
    )
    assert ok_sp_good, v_sp_good

    # 3. Logical tautology guard ("非零即零")
    ok_taut, _, v_taut = verify_slide_formula_fidelity(
        text="直角坐标系的单位基矢量点积结果非零即零。",
        slide_equations=["i · j = 0", "i · i = 1"],
    )
    assert not ok_taut and any("logical_tautology_in_narration" in v for v in v_taut), v_taut

    # 4. TTS normalization for math/physics symbols (√, ≈, Δ, m/s, dx/dt, binary minus, 作业2-2 和 2-4)
    t_rad = tts_normalize("位移模长为√(9+16+16)=√41≈6.4031，速率为4.47 m/s，含dx/dt与Δt，作业2-2和2-4")
    assert "根号下" in t_rad and "√" not in t_rad
    assert "约等于" in t_rad and "≈" not in t_rad
    assert "米每秒" in t_rad and "dx比dt" in t_rad and "德尔塔" in t_rad
    assert "二杠二" in t_rad and "二杠四" in t_rad

    t_sub = tts_normalize("几何关系 x² = l² - h²，平均速度 8 - 8t - 4Δt，方向角为 -63°26'，v = -4")
    assert "减 h的平方" in t_sub and "负h" not in t_sub.lower(), t_sub
    assert "八 减 8t 减 四德尔塔" in t_sub, t_sub
    assert "负六十三度二十六分" in t_sub and "负四" in t_sub, t_sub
    ok_spk_eq, _, v_spk_eq = verify_slide_formula_fidelity(
        text=tts_normalize("根据勾股定理得到 x² = l² - h²，平均速度 v̄_x = 8 - 8t - 4Δt，位置方程 x = 10 + 8t - 4t²。"),
        slide_equations=["x^2 = l^2 - h^2", "v̄_x = 8 - 8t - 4Δt", "x = 10 + 8t - 4t^2"],
        field_name="spoken_text",
    )
    assert ok_spk_eq, v_spk_eq

    ok_dim_bad, _, v_dim_bad = verify_slide_formula_fidelity(
        text="瞬时速度的大小不等于速率的变化率。",
        slide_equations=["|a| != dv/dt"],
    )
    assert not ok_dim_bad and any("velocity_confused_with_acceleration_magnitude" in v for v in v_dim_bad), v_dim_bad

    # 5. clean_zh_text natural grammar replacement (no clunky "这里采用")
    cleaned = clean_zh_text("如果初始条件并非静止" + "\u800c\u662f" + "有初速度，积分常数如何确定？")
    assert "这里采用" not in cleaned and "实为" in cleaned, cleaned

    # 6. Algebraic compiler: skip differential equations (dv = adt) & choose positive domain init for x^2 = l^2 - h^2
    diff_slide = SlideCompilation(slide_num=13, title="积分例题", equations=["dv = adt", "dx = v dt"], computable=True)
    assert _try_compile_formula_algebraic(diff_slide, "general_stem") is None

    sq_slide = SlideCompilation(slide_num=20, title="勾股约束", equations=["x^2 = l^2 - h^2"], computable=True)
    sq_mod = _try_compile_formula_algebraic(sq_slide, "general_stem")
    assert sq_mod is not None
    sq_k = DualGraphKernel(sq_mod)
    sq_d = sq_k.initialize()
    assert float(sq_d.derived_d["eval.x2"]) > 0.0, sq_d.derived_d

    # 7. Original slide fitted strictly above bottom subtitle safe band (zero overlap on bottom red banners!)
    orig_arr = np.full((1080, 1920, 3), 255, dtype=np.uint8)
    orig_arr[1010:1045, 400:1500] = (220, 20, 20)  # Bottom red banner like Slide 15
    fitted = _fit_orig_slide_above_subtitle_band(Image.fromarray(orig_arr), (1920, 1080), subtitle_top_y=990)
    fit_arr = np.array(fitted)
    # Red pixels MUST now sit completely ABOVE y=980 (subtitle_top_y - 10)!
    red_ys = np.where((fit_arr[:, :, 0] > 180) & (fit_arr[:, :, 1] < 60))[0]
    assert len(red_ys) > 0 and int(red_ys.max()) < 980, f"red banner still in subtitle band: max_y={red_ys.max()}"

    # 8. Parameter-instantiated worked-example formula check (e.g., t=2 substituted into vbar_x = 8 - 8t - 4Δt)
    ok_sub_good, _, v_sub_good = verify_slide_formula_fidelity(
        text="代入 t = 2 秒，平均速度 v̄_x = 8 - 8×2 - 4Δt = -8 - 4Δt。",
        slide_equations=["v̄_x = Δx / Δt", "v̄_x = 8 - 8t - 4Δt"],
    )
    assert ok_sub_good, v_sub_good
    ok_sub_bad, _, v_sub_bad = verify_slide_formula_fidelity(
        text="代入 t = 2 秒，平均速度 v̄_x = -4 - 4Δt。",
        slide_equations=["v̄_x = Δx / Δt", "v̄_x = 8 - 8t - 4Δt"],
    )
    assert not ok_sub_bad and any("slide_lhs_formula_mismatch" in v for v in v_sub_bad), v_sub_bad

    # 9. LaTeX glyph humanization in Pillow renderer (_norm_txt)
    from smartcourse.renderers.pillow_renderer import _norm_txt

    assert _norm_txt(r"a = a_0 + \frac{a_0}{\tau}t") == "a = a_0 + (a_0/τ)·t"
    assert _norm_txt(r"a = \frac{dv}{dt}") == "a = dv/dt"

