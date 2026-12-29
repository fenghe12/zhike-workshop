"""Phases 4-7 (F05, F06, F07, F09, F10) comprehensive system acceptance tests."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from smartcourse.agents import VisualCodeAgent
from smartcourse.contracts import (
    DualGraphKernel,
    build_bayes_module,
    build_gradient_descent_module,
    build_knapsack_module,
    build_matmul_module,
    build_mp_neuron_module,
)
from smartcourse.pipeline_v2 import run_compiled_course_session
from smartcourse.renderers import export_interactive_html_deck, render_manim_scene
from smartcourse.runtime import FiveLayerCache, RuleEngine, ValidationGateError

SC_ROOT = Path(__file__).resolve().parents[2]
TMP_P47 = SC_ROOT / ".runtime" / "test_phase4_to_7"


def test_f06_agent_generated_manim_code_coexists_with_measured_tts_beats() -> None:
    mod = build_mp_neuron_module()
    k = DualGraphKernel(mod)
    d0 = k.initialize()
    vis = VisualCodeAgent().plan_visual(mod, d0, bullets=["θ=1.0"])
    vis.manim_code = (
        "from manim import *\n"
        "class SmartScene(Scene):\n"
        "    def construct(self):\n"
        "        t = Text('agent_custom_marker', font='Noto Sans CJK SC')\n"
        "        self.add(t)\n"
        "        self.wait(1.0)\n"
    )
    beats = [{"beat_id": "b1", "start_s": 0.0, "end_s": 3.2, "subtitle_text": "实测语音第一拍"}]
    res = render_manim_scene(
        vis,
        slide_title="自定义动画测试",
        out_dir=TMP_P47 / "agent_manim",
        runtime_tmp_dir=TMP_P47 / "tmp_m",
        duration_s=3.2,
        manim_python="/nonexistent/manim_py_for_script_test",
        beat_timings=beats,
        scene_source="agent_generated",
        timing_source="measured_tts",
    )
    # Even with measured TTS beats present, agent_generated code MUST be written and injected (never discarded!)
    assert res["scene_source"] == "agent_generated"
    assert res["timing_source"] == "measured_tts"
    written = Path(res["script_path"]).read_text(encoding="utf-8")
    assert "agent_custom_marker" in written
    assert "MEASURED_BEAT_ENDS = [3.2]" in written


def test_f05_all_5_stem_domains_build_rich_visual_primitives_and_knapsack_false_premise() -> None:
    builders = [
        ("neural_networks_mp", build_mp_neuron_module, {"theta": 0.4}, {"neuron_graph", "step_curve", "compare_table"}),
        ("neural_networks_optimization", build_gradient_descent_module, {"lr": 0.75}, {"update_graph", "loss_plot", "iter_table"}),
        ("linear_algebra", build_matmul_module, {"a00": -1.0, "a11": 1.0}, {"matrix_graph", "geom_plot", "matrix_table"}),
        ("probability_statistics", build_bayes_module, {"prior": 0.25}, {"bayes_graph", "bayes_plot", "bayes_table"}),
        ("algorithms_dp", build_knapsack_module, {"capacity": 4}, {"knapsack_graph", "dp_table"}),
    ]
    va = VisualCodeAgent()
    for dom, fn, patch, expected_ids in builders:
        mod = fn()
        k = DualGraphKernel(mod)
        d0 = k.initialize()
        d1 = k.apply_patch(patch)
        plan = va.plan_visual(mod, d1, bullets=[dom], prev_derived_d=d0.derived_d, prev_theta=d0.theta_after)
        got_ids = {p.element_id for p in plan.primitives}
        assert expected_ids.issubset(got_ids), f"{dom}: expected {expected_ids}, got {got_ids}"
        if dom == "algorithms_dp":
            # Verify exact capacity=4, w=[1,3,4], v=[12,24,28] gives DP=36 and Greedy=36 (equal!)
            assert d1.derived_d["dp_opt.dp_value"] == 36
            assert d1.derived_d["greedy.greedy_value"] == 36
            assert d1.regimes_r["greedy_equals_dp"] is True


def test_f07_five_layer_cache_six_mandatory_scenarios() -> None:
    cdir = TMP_P47 / "cache_test"
    if cdir.exists():
        import shutil

        shutil.rmtree(cdir)
    cache = FiveLayerCache(cdir)

    # Create dummy persisted media files so file-existence check validates genuine assets
    f_wav1 = TMP_P47 / "a1.wav"
    f_wav2 = TMP_P47 / "a2.wav"
    f_mp4_1 = TMP_P47 / "v1.mp4"
    f_mp4_2 = TMP_P47 / "v2.mp4"
    for f in (f_wav1, f_wav2, f_mp4_1, f_mp4_2):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"RIFF_DUMMY_CONTENT_OK")

    def run_sim(theta: float, voice: str, theme: str) -> dict[str, bool]:
        k_c = {"pptx": "ch4.pptx"}
        k_m = {"theta": theta}
        k_v = {"theta": theta, "theme": theme}
        k_a = {"text": f"阈值{theta}", "voice": voice}
        k_av = {"voice": voice, "theme": theme, "theta": theta}
        hits = {}
        for layer, key, val, gpu_s, tok in (
            ("course", k_c, {"slides": 9}, 2.0, 800),
            ("math", k_m, {"y_b": int(0.5 >= theta)}, 0.01, 0),
            ("visual", k_v, {"mp4_path": str(f_mp4_1 if theme == "hit" else f_mp4_2)}, 12.0, 1200),
            ("audio", k_a, {"wav_path": str(f_wav1 if voice == "female" else f_wav2)}, 3.5, 0),
            ("avatar", k_av, {"mp4_path": str(f_mp4_1)}, 35.0, 400),
        ):
            ok, _ = cache.lookup(layer, key)
            hits[layer] = ok
            if not ok:
                cache.store(layer, key, val, llm_calls=1 if tok else 0, gpu_seconds=gpu_s, tokens=tok)
        return hits

    # 1. Cold run: all 5 miss
    h1 = run_sim(1.0, "female", "hit")
    assert all(not v for v in h1.values())

    # 2. Identical input: all 5 hit!
    h2 = run_sim(1.0, "female", "hit")
    assert all(v for v in h2.values())

    # 3. Modify single parameter (theta 1.0 -> 0.4): course hits, math/visual/audio/avatar miss
    h3 = run_sim(0.4, "female", "hit")
    assert h3["course"] is True and h3["math"] is False and h3["visual"] is False

    # 4. Change voice timbre only: course/math/visual hit, audio & avatar regenerate
    h4 = run_sim(0.4, "male", "hit")
    assert h4["course"] is True and h4["math"] is True and h4["visual"] is True
    assert h4["audio"] is False and h4["avatar"] is False

    # 5. Change deck theme only: course/math/audio hit, visual & avatar regenerate
    h5 = run_sim(0.4, "male", "teal")
    assert h5["course"] is True and h5["math"] is True and h5["audio"] is True
    assert h5["visual"] is False and h5["avatar"] is False

    # 6. Restore prior state (theta=1.0, female, hit): ALL 5 hit!
    h6 = run_sim(1.0, "female", "hit")
    assert all(v for v in h6.values())

    rep = cache.summary()
    assert rep["total_hits"] > 0 and rep["total_saved_gpu_seconds"] > 50.0 and rep["total_saved_tokens"] > 1000


def test_f09_l0_to_l3_learns_all_6_real_error_families_and_persists_across_restart() -> None:
    rdir = TMP_P47 / "rule_learning"
    if rdir.exists():
        import shutil

        shutil.rmtree(rdir)
    eng = RuleEngine(rdir)

    # Record verified L0 repairs for all 6 historical real failure families from Section 9.4
    families = [
        (
            "insert_page_badge_mismatch",
            {"parent_page": 8, "badge_text": "5+"},
            {"parent_page": 8, "badge_text": "8+"},
            [{"parent_page": 7, "badge_text": "5+"}],
            [{"parent_page": 7, "badge_text": "7+"}],
        ),
        (
            "unauthorized_white_cards_detected",
            {"card_container_mode": "open_canvas", "white_card_ratio": 0.62},
            {"card_container_mode": "open_canvas", "white_card_ratio": 0.05},
            [{"card_container_mode": "open_canvas", "white_card_ratio": 0.45}],
            [{"card_container_mode": "card_panels", "white_card_ratio": 0.55}],
        ),
        (
            "solid_amber_occlusion_detected",
            {"amber_occluded_blocks": 4},
            {"amber_occluded_blocks": 0},
            [{"amber_occluded_blocks": 2}],
            [{"amber_occluded_blocks": 0}],
        ),
        (
            "cross_course_contamination",
            {"slide_title": "第四章 神经网络基础 · 苏统华", "allowed_course_corpus": "最优化 梯度下降"},
            {"slide_title": "梯度下降学习率分析", "allowed_course_corpus": "最优化 梯度下降"},
            [{"slide_title": "M-P神经元激活", "allowed_course_corpus": "大学物理 匀变速直线运动"}],
            [{"slide_title": "位移公式推导", "allowed_course_corpus": "大学物理 匀变速直线运动"}],
        ),
        (
            "weight_change_misattributed_to_threshold",
            {"delta_theta": {"w": [0.6, 0.2, 0.4]}, "subtitle_text": "把阈值降到 0.2 后输出为 0"},
            {"delta_theta": {"w": [0.6, 0.2, 0.4]}, "subtitle_text": "把第二个权重降到 0.2 后输出为 0"},
            [{"delta_theta": {"w": [0.6, -0.2, 0.4]}, "spoken_text": "阈值改为负零点二"}],
            [{"delta_theta": {"theta": 0.4}, "subtitle_text": "阈值降到 0.4"}],
        ),
        (
            "label_axis_tick_overlap",
            {"label_min_y_above_axis": -0.02},
            {"label_min_y_above_axis": 0.14},
            [{"label_min_y_above_axis": 0.01}],
            [{"label_min_y_above_axis": 0.10}],
        ),
    ]

    for fam, bad_s, good_s, ho_bad, ho_good in families:
        # Unverified repair MUST NOT be stored
        assert eng.record_verified_scene_repair(error_family=fam, failed_scene=bad_s, repaired_scene=good_s, repaired_gate_passed=False) is None
        # Verified repair enters L0 -> L1/L2 -> L3 with 5-course regression
        assert eng.record_verified_scene_repair(error_family=fam, failed_scene=bad_s, repaired_scene=good_s, repaired_gate_passed=True) is not None
        cand = eng.induce_and_compile_scene_rule(fam, held_out_fail=ho_bad, held_out_pass=ho_good)
        assert cand is not None
        ok, errs = eng.promote_l3(cand.rule_id)
        assert ok, f"Failed to promote {fam}: {errs}"

    # Permission boundary: immutable built-in rules cannot be overwritten
    with pytest.raises(PermissionError):
        eng.compile_l1_to_l2("no_latex_tex", "weaken", "a", "b", "NEVER_MATCH", "x")

    # Simulate fresh process restart loading persisted L3 rules & verify new unseen course catches errors!
    restarted = RuleEngine(rdir)
    chk_new = restarted.check_scene_record(
        {
            "parent_page": 3,
            "badge_text": "5+",
            "slide_title": "第四章 神经网络基础",
            "allowed_course_corpus": "大学物理 电磁感应 法拉第定律",
        }
    )
    assert not chk_new.passed
    hit_ids = {v["rule_id"] for v in chk_new.violations}
    assert "learned_insert_page_badge" in hit_ids
    assert "learned_no_cross_course_title_leak" in hit_ids


def test_f10_pipeline_v2_end_to_end_9_slide_su_deck_and_interactive_html() -> None:
    su_pptx = SC_ROOT / "benchmarks" / "01_neural_networks" / "source_deck.pptx"
    out = run_compiled_course_session(
        session_id="e2e_v2_su_9slides_offline",
        pptx_path=su_pptx,
        runtime_dir=TMP_P47 / "rt_v2",
        existing_slides_dir=SC_ROOT / ".runtime/test_phase2_compiler/out_su_9slides/rendered_slides",
        user_questions_by_slide={5: ["如果把第二个权重降到 0.2 会怎样？"]},
        use_live_llm=False,
        tts_mode="estimate",
        enable_manim=False,
        enable_vidu=False,
        compose_mp4=False,
        require_real_asr=False,
        strict_fail_fast=True,
        max_auto_inserts=3,
    )
    assert out["orig_slide_count"] == 9
    assert out["covered_orig_slides"] == [1, 2, 3, 4, 5, 6, 7, 8, 9]
    assert out["final_package_gate_passed"] is True
    html_p = Path(out["interactive_html"])
    assert html_p.is_file()
    txt = html_p.read_text(encoding="utf-8")
    assert "interactive-svg" in txt
    assert "slidersWrap" in txt
    assert "当前处于离线模式或 SmartCourse 后端服务不可用" in txt
