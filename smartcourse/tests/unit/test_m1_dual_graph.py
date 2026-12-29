"""Unit tests for M1: schemas, PPTX theme, AST sandbox, property fuzzer, dual-graph kernel, 4-way projector, and layout engine."""
from __future__ import annotations

from pathlib import Path

import pytest

from smartcourse.contracts import (
    ASTSecurityError,
    DirectedComputeGraph,
    DualGraphKernel,
    Plane2DPlot,
    StepTracePanel,
    StructuredTableMatrix,
    build_bayes_module,
    build_gradient_descent_module,
    build_matmul_module,
    build_mp_neuron_module,
    build_projectile_module,
    compile_kernel_module,
    extract_deck_theme,
    fuzz_verify_module,
    project_four_ways,
    tts_normalize,
)
from smartcourse.runtime import build_ghost_delta, place_labels_8dir, solve_layout
from smartcourse.schemas import ExecutableStateModule, StudentState, TurnExecutionArtifact

REPO_SC_DIR = Path(__file__).resolve().parents[2]
RUNTIME_TEST_DIR = REPO_SC_DIR / ".runtime" / "test_m1"
SU_PPTX = Path("/Users/Apple/Downloads/ch4-神经网络基础-前10页-中文翻译版.pptx")


def test_schemas_round_trip_and_validation() -> None:
    st = StudentState(
        student_id="stu_001",
        math_level="novice",
        mastery={"threshold": 0.4, "weighted_sum": 0.75},
        misconceptions=["confuses_bias_and_threshold"],
        history_turns=[{"turn_idx": 1, "action": "modify_parameter"}],
    )
    st2 = StudentState.from_dict(st.to_dict())
    assert st2 == st

    with pytest.raises(ValueError):
        StudentState(student_id="bad", mastery={"x": 1.2})

    mod = build_mp_neuron_module()
    mod2 = ExecutableStateModule.from_dict(mod.to_dict())
    assert mod2.slide_id == mod.slide_id
    assert mod2.initial_theta == mod.initial_theta

    art = TurnExecutionArtifact(
        session_id="sess_1",
        turn_idx=0,
        question="如果阈值降到 0.4 会怎样？",
        student_state_before=st.to_dict(),
        student_state_after=st.to_dict(),
        teaching_action="modify_parameter",
        theta_before={"theta": 1.0},
        theta_after={"theta": 0.4},
        delta_theta={"theta": 0.4},
        derived_d={"sample_b.z": 0.5},
        regimes_r={"b_activated": True},
        delta_d_keys=["activate_b.margin", "activate_b.th", "activate_b.y"],
        delta_r_keys=["b_activated"],
        subtitle_text="阈值降到 0.4 后，B组输出变为 1。",
        spoken_text="阈值降到 零点四 后，B组输出变为 1。",
        beat_timings=[{"id": "b1", "dur_s": 2.4}],
        engine="manim",
        visual_bboxes={"neuron_graph": [0.06, 0.25, 0.42, 0.35]},
        highlighted_elements=["step_curve"],
        unchanged_elements=["neuron_graph"],
        focus_cell="C5",
        gesture_clips=[],
        rendered_frame_paths=[],
        rendered_video_path=None,
        audio_path=None,
        reference_slide_png="",
        quiz_items=[],
        metrics_runtime={"prompt_tokens": 120, "completion_tokens": 45, "wall_time_s": 0.8, "cache_hit_ratio": 0.5, "fallback_used": 0.0},
    )
    art2 = TurnExecutionArtifact.from_dict(art.to_dict())
    assert art2.to_dict() == art.to_dict()


@pytest.mark.parametrize(
    "bad_source",
    [
        "import os\ndef compute(theta): return {'x': 1}",
        "def compute(theta): return {'x': open('/etc/passwd').read()}",
        "def compute(theta): return {'x': eval('1+1')}",
        "def node_loop(theta, state):\n    i = 0\n    while i < 5:\n        i += 1\n    return {'i': i}",
        "def node_big(theta, state):\n    s = 0\n    for i in range(1000):\n        s += i\n    return {'s': s}",
        "def node_dunder(theta, state):\n    return {'x': theta.__class__.__name__}",
    ],
)
def test_ast_sandbox_rejects_unsafe_code(bad_source: str) -> None:
    with pytest.raises(ASTSecurityError):
        compile_kernel_module(bad_source)


def test_property_fuzzer_all_domains_and_failure_detection() -> None:
    for builder in (
        build_mp_neuron_module,
        build_gradient_descent_module,
        build_matmul_module,
        build_projectile_module,
        build_bayes_module,
    ):
        mod = builder()
        rep = fuzz_verify_module(mod)
        assert rep.passed, f"{mod.domain} fuzz failed: {rep.feedback_hints}"

    # Unflipped predicate detection
    unflipped_mod = ExecutableStateModule(
        slide_id="bad_pred",
        domain="math",
        params_schema={"x": {"type": "float", "min": 1.0, "max": 2.0}},
        initial_theta={"x": 1.5},
        kernel_source="def node_v(theta, state):\n    return {'y': float(theta['x']) * 2.0}\ndef pred_always_true(d):\n    return d['v.y'] > 0.0\n",
        predicates=["always_true"],
    )
    rep_bad = fuzz_verify_module(unflipped_mod)
    assert not rep_bad.passed
    assert "always_true" in rep_bad.unflipped_predicates

    # Non-finite detection
    nan_mod = ExecutableStateModule(
        slide_id="bad_nan",
        domain="math",
        params_schema={"x": {"type": "float", "min": 0.0, "max": 2.0}},
        initial_theta={"x": 1.0},
        kernel_source="def node_v(theta, state):\n    return {'y': 1.0 / float(theta['x']) if theta['x'] != 0 else float('inf')}\ndef pred_p(d):\n    return d['v.y'] > 1.0\n",
        predicates=["p"],
    )
    rep_nan = fuzz_verify_module(nan_mod)
    assert not rep_nan.passed
    assert len(rep_nan.non_finite_values) >= 1


def test_multi_domain_counterfactual_diff_and_cache_reuse() -> None:
    # 1. Neural Network M-P multi-turn counterfactual
    mp_kernel = DualGraphKernel(build_mp_neuron_module())
    init_mp = mp_kernel.initialize()
    assert init_mp.derived_d["sample_a.z"] == 1.1
    assert init_mp.derived_d["sample_b.z"] == 0.5
    assert init_mp.regimes_r["a_activated"] is True
    assert init_mp.regimes_r["b_activated"] is False

    # Turn 2: change ONLY theta from 1.0 -> 0.4; sample_a & sample_b MUST hit cache!
    t2 = mp_kernel.apply_patch({"theta": 0.4})
    assert t2.compute_ms < 5.0
    assert "sample_a" in t2.cached_nodes
    assert "sample_b" in t2.cached_nodes
    assert t2.cache_hit_ratio >= 0.5
    assert "b_activated" in t2.delta_r_keys
    assert t2.regimes_r["b_activated"] is True

    # Turn 3: change w2 from 0.5 -> 0.2 while keeping theta=0.4
    t3 = mp_kernel.apply_patch({"w": [0.6, 0.2, 0.4]})
    assert t3.compute_ms < 5.0
    assert t3.derived_d["sample_a.z"] == 0.8
    assert t3.derived_d["sample_b.z"] == 0.2
    assert t3.regimes_r["b_activated"] is False
    assert "b_activated" in t3.delta_r_keys

    # Minimal perturbation counterexample search from initial state
    ce_mp = mp_kernel.search_minimal_counterexample(build_mp_neuron_module().initial_theta, target_predicate="b_activated")
    assert ce_mp.found
    assert "b_activated" in ce_mp.flipped_predicates
    assert ce_mp.normalized_l1_cost < 0.35

    # 2. Linear Algebra matmul 2x2
    la_kernel = DualGraphKernel(build_matmul_module())
    la0 = la_kernel.initialize()
    assert la0.derived_d["product.c00"] == 2.4
    assert la0.derived_d["product.c11"] == 5.3
    la1 = la_kernel.apply_patch({"b00": 1.0})
    assert la1.compute_ms < 5.0
    assert "det_a" in la1.cached_nodes
    assert la1.cache_hit_ratio >= 0.5
    assert "det_panel" in la1.unchanged_elements
    assert "matrix_table" in la1.highlighted_elements

    # 3. Physics kinematics projectile
    ph_kernel = DualGraphKernel(build_projectile_module())
    ph0 = ph_kernel.initialize()
    assert ph0.regimes_r["reaches_target"] is True
    # Only move target_x further away; velocity_comp & flight MUST hit cache!
    ph1 = ph_kernel.apply_patch({"target_x": 35.0})
    assert ph1.compute_ms < 5.0
    assert "velocity_comp" in ph1.cached_nodes
    assert "flight" in ph1.cached_nodes
    assert ph1.cache_hit_ratio >= 0.66
    assert "reaches_target" in ph1.delta_r_keys
    assert ph1.regimes_r["reaches_target"] is False
    ce_ph = ph_kernel.search_minimal_counterexample(ph1.theta_after, target_predicate="reaches_target")
    assert ce_ph.found

    # 4. Probability Bayes diagnostic
    by_kernel = DualGraphKernel(build_bayes_module())
    by0 = by_kernel.initialize()
    assert by0.regimes_r["majority_positive"] is False
    by1 = by_kernel.apply_patch({"prior": 0.25})
    assert by1.compute_ms < 5.0
    assert by1.regimes_r["majority_positive"] is True


def test_single_source_four_way_projection() -> None:
    mod = build_mp_neuron_module()
    kernel = DualGraphKernel(mod)
    t = kernel.initialize()
    bundle = project_four_ways(
        module=mod,
        derived_d=t.derived_d,
        regimes_r=t.regimes_r,
        subtitle_template="A组加权和 {{D.sample_a.z}}，阈值 {{D.activate_a.th}}，B组加权和 {{D.sample_b.z}}。",
        vis_slot_keys=["sample_a.z", "activate_a.th", "sample_b.z"],
    )
    assert bundle.consistent, f"Mismatches: {bundle.mismatches}"
    assert "1.1" in bundle.subtitle_text
    assert "一点一" in bundle.spoken_text
    assert len(bundle.quiz_items) >= 2
    assert "一点二" in tts_normalize("阈值 θ=1.2 → y=1")
    norm_ints = tts_normalize("输出变为 1，B组输出 0，共 15 步，变化 -3。")
    assert "输出变为 一" in norm_ints
    assert "B组输出 零" in norm_ints
    assert "十五" in norm_ints
    assert "负三" in norm_ints
    assert not any(ch.isdigit() for ch in norm_ints)


def test_two_level_layout_stability_and_8dir_labels() -> None:
    prims = [
        StepTracePanel(element_id="header", title="结论", steps=["θ=1.0 -> B组 y=0"], preferred_aspect=3.2),
        DirectedComputeGraph(element_id="neuron", title="M-P", nodes=[{"id": "x1", "label": "x1"}], edges=[]),
        Plane2DPlot(element_id="plot", title="阶跃曲线", x_range=(0.0, 2.0), y_range=(0.0, 1.2)),
        StructuredTableMatrix(element_id="tbl", title="对比表", headers=["组", "z", "y"], rows=[["A", "1.1", "1"]], preferred_aspect=2.8),
    ]
    sol0 = solve_layout(prims, frame_height_px=720)
    assert sol0.passed, f"Initial layout failed: {sol0.to_dict()}"
    for eid, fm in sol0.font_sizes_px.items():
        assert fm["body_px"] >= 13.0, f"{eid} body font too small: {fm}"
        assert fm["tick_px"] >= 10.5, f"{eid} tick font too small: {fm}"

    # Turn 2: mark neuron & header unchanged -> zero coordinate drift!
    sol1 = solve_layout(
        prims,
        prev_boxes_norm=sol0.boxes_norm,
        unchanged_ids={"header", "neuron"},
        frame_height_px=720,
    )
    assert sol1.passed
    assert sol1.stability_penalty == 0.0
    assert sol1.boxes_norm["header"] == sol0.boxes_norm["header"]
    assert sol1.boxes_norm["neuron"] == sol0.boxes_norm["neuron"]

    # Ghost delta helper
    ghost = build_ghost_delta({"theta": 1.0, "a": 1.1}, {"theta": 0.4, "a": 1.1}, ["theta", "a"])
    assert ghost == {"theta": 1.0}

    # 8-direction label placement avoids vertical threshold line and overlapping boxes
    labels = place_labels_8dir(
        points=[
            {"x_px": 180, "y_px": 120, "label": "A(0.8,1)", "label_w": 64, "label_h": 18},
            {"x_px": 185, "y_px": 130, "label": "B(0.2,0)", "label_w": 64, "label_h": 18},
        ],
        plot_bounds_px=(40, 20, 420, 280),
        vertical_obstacles_x=[175.0],
    )
    assert len(labels) == 2
    b0, b1 = labels[0].bbox_px, labels[1].bbox_px
    ix = max(0.0, min(b0[2], b1[2]) - max(b0[0], b1[0]))
    iy = max(0.0, min(b0[3], b1[3]) - max(b0[1], b1[1]))
    assert ix * iy == 0.0


def test_pptx_theme_extraction_on_su_ch4() -> None:
    if not SU_PPTX.is_file():
        pytest.skip("Su ch4 PPTX not found on this host")
    RUNTIME_TEST_DIR.mkdir(parents=True, exist_ok=True)
    theme = extract_deck_theme(SU_PPTX, RUNTIME_TEST_DIR / "su_theme", badge_text="5+")
    assert theme.slide_count == 9
    assert Path(theme.blank_slide_png).is_file()
    assert theme.native_style["chrome_primary"] == "#0066B3"
    assert 0.0 < theme.safe_zone_norm[2] <= 1.0
    assert 0.0 < theme.safe_zone_norm[3] <= 1.0
