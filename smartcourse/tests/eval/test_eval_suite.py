"""Comprehensive unit tests for SmartCourse benchmarks, 6 objective metrics, and fairness guards."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

SMARTCOURSE_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = SMARTCOURSE_ROOT / "src"
for p in (str(SRC_DIR), str(SMARTCOURSE_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from benchmarks.verifiers import get_verifier
from smartcourse.eval.baselines import (
    SyntheticPipelineAdapter,
    build_default_baseline_specs,
    render_synthetic_avatar_frames,
    render_synthetic_slide_frame,
)
from smartcourse.eval.metrics import (
    compute_cmnc,
    compute_efficiency,
    compute_odsf,
    compute_teachquiz,
    compute_vcaf,
    compute_visualtalk,
    delta_e_ciede2000,
    normalize_spoken_numbers,
)
from smartcourse.eval.protocol import (
    BaselineSpec,
    ExecutableStateModule,
    RuntimeFairnessConfig,
    StudentState,
    TurnExecutionArtifact,
    get_eval_runtime_dir,
    validate_fairness_comparison,
)
from smartcourse.eval.report_builder import render_html_report, render_markdown_report, scan_forbidden_terms
from smartcourse.eval.runner import EvalRunner, load_benchmark_suite


def _make_artifact(
    *,
    frame_paths: list[str],
    ref_png: str,
    subtitle_text: str = "本步结果：z_a=1.1，z_b=0.5，threshold=0.4。",
    spoken_text: str = "z_a为一点一，z_b为零点五，threshold为零点四。",
    visual_bboxes: dict[str, list[float]] | None = None,
    highlighted_elements: list[str] | None = None,
    unchanged_elements: list[str] | None = None,
    delta_d_keys: list[str] | None = None,
    delta_r_keys: list[str] | None = None,
    focus_cell: str = "left_top",
    gesture_clips: list[dict[str, object]] | None = None,
    quiz_items: list[dict[str, object]] | None = None,
    metrics_runtime: dict[str, float] | None = None,
) -> TurnExecutionArtifact:
    return TurnExecutionArtifact(
        session_id="unit_test_sess",
        turn_idx=1,
        question="test question",
        student_state_before={"student_id": "s1", "math_level": "intermediate", "mastery": {}, "misconceptions": [], "history_turns": []},
        student_state_after={"student_id": "s1", "math_level": "intermediate", "mastery": {}, "misconceptions": [], "history_turns": []},
        teaching_action="modify_parameter",
        theta_before={"threshold": 1.0},
        theta_after={"threshold": 0.4},
        delta_theta={"threshold": 0.4},
        derived_d={"z_a": 1.1, "z_b": 0.5, "threshold": 0.4},
        regimes_r={"b_fires": True},
        delta_d_keys=delta_d_keys if delta_d_keys is not None else ["threshold"],
        delta_r_keys=delta_r_keys if delta_r_keys is not None else ["b_fires"],
        subtitle_text=subtitle_text,
        spoken_text=spoken_text,
        beat_timings=[{"beat_id": "b1", "duration_s": 2.0, "focus_cell": focus_cell}],
        engine="manim",
        visual_bboxes=visual_bboxes
        if visual_bboxes is not None
        else {
            "panel_a": [0.06, 0.20, 0.40, 0.34],
            "panel_b": [0.52, 0.20, 0.40, 0.34],
        },
        highlighted_elements=highlighted_elements if highlighted_elements is not None else ["panel_b"],
        unchanged_elements=unchanged_elements if unchanged_elements is not None else ["panel_a"],
        focus_cell=focus_cell,
        gesture_clips=gesture_clips
        if gesture_clips is not None
        else [
            {"action_id": "point_enter", "focus_cell": focus_cell, "duration_s": 2.0},
            {"action_id": "hold_explain", "focus_cell": focus_cell, "duration_s": 2.2},
        ],
        rendered_frame_paths=frame_paths,
        rendered_video_path=None,
        audio_path=None,
        reference_slide_png=ref_png,
        quiz_items=quiz_items if quiz_items is not None else [],
        metrics_runtime=metrics_runtime
        if metrics_runtime is not None
        else {
            "prompt_tokens": 800.0,
            "completion_tokens": 350.0,
            "wall_time_s": 6.0,
            "cache_hit_ratio": 0.7,
            "fallback_used": 0.0,
        },
    )


def test_benchmark_suite_and_verifiers() -> None:
    chapters = load_benchmark_suite()
    assert len(chapters) == 5
    for ch in chapters:
        assert 3 <= len(ch.turns) <= 4
        assert {p.math_level for p in ch.student_profiles} == {"novice", "intermediate", "advanced"}
        assert Path(ch.reference_slide_png).is_file()
        assert Path(ch.style_spec_path).is_file()
        assert Path(ch.source_pptx).is_file()

    # Hand-checked verifier outputs
    d_nn, r_nn = get_verifier("nn_mp_neuron").compute(
        {"weights": [0.6, 0.5, 0.4], "input_a": [1, 1, 0], "input_b": [0, 1, 0], "threshold": 0.4}
    )
    assert d_nn["z_a"] == 1.1 and d_nn["z_b"] == 0.5 and r_nn["b_fires"] is True

    d_opt, r_opt = get_verifier("opt_gradient_descent").compute(
        {"curvature_a": 2.0, "w_star": 0.0, "w0": 2.0, "lr": 1.1, "steps": 4}
    )
    assert r_opt["dynamics_mode"] == "diverging" and d_opt["loss_final"] > d_opt["loss0"]

    d_la, r_la = get_verifier("la_matmul_2x2").compute(
        {"A": [[1.0, 2.0], [0.5, 1.0]], "B": [[2.0, 1.0], [0.0, 3.0]]}
    )
    assert r_la["is_singular_a"] is True and d_la["det_a"] == 0.0

    d_prob, r_prob = get_verifier("prob_bayes_update").compute(
        {"prior": 0.01, "sensitivity": 0.95, "false_positive_rate": 0.05}
    )
    assert r_prob["base_rate_dominates"] is True
    assert abs(d_prob["posterior_pos"] - (0.0095 / (0.0095 + 0.0495))) < 1e-4

    d_dp, r_dp = get_verifier("alg_dp_knapsack").compute(
        {"weights": [1, 3, 4], "values": [12, 24, 28], "capacity": 4}
    )
    assert d_dp["dp_final"] == 36


def test_schema_roundtrip_and_persistent_dir() -> None:
    st = StudentState(student_id="stu_1", math_level="novice", mastery={"c1": 0.4}, misconceptions=["m1"])
    assert StudentState.from_dict(st.to_dict()) == st

    mod = ExecutableStateModule(
        slide_id="s5",
        domain="neural_networks",
        params_schema={"threshold": {"type": "float"}},
        initial_theta={"threshold": 1.0},
        kernel_source="def f(theta): return theta",
        predicates=["b_fires"],
        bindings={"z_b": "z_b"},
    )
    assert ExecutableStateModule.from_dict(mod.to_dict()) == mod

    with pytest.raises(ValueError, match="Non-persistent"):
        get_eval_runtime_dir("/tmp/smartcourse_illegal_cache")


def test_cmnc_detects_visual_subtitle_and_spoken_mismatch() -> None:
    rt = get_eval_runtime_dir() / "unit_tests" / "cmnc"
    chapters = load_benchmark_suite()
    ch0 = chapters[0]
    style = json.loads(Path(ch0.style_spec_path).read_text(encoding="utf-8"))
    ref_png = Path(ch0.reference_slide_png)

    good_frame = render_synthetic_slide_frame(
        rt / "good.png",
        ref_png,
        style,
        title="CMNC Test",
        visual_bboxes={"panel_a": [0.06, 0.22, 0.42, 0.36]},
        element_texts={"panel_a": ["z_a = 1.1", "z_b = 0.5", "threshold = 0.4"]},
        highlighted_elements=[],
        preserve_style=True,
    )
    bad_vis_frame = render_synthetic_slide_frame(
        rt / "bad_vis.png",
        ref_png,
        style,
        title="CMNC Bad Visual",
        visual_bboxes={"panel_a": [0.06, 0.22, 0.42, 0.36]},
        element_texts={"panel_a": ["z_a = 1.1", "z_b = 0.9", "threshold = 0.4"]},
        highlighted_elements=[],
        preserve_style=True,
    )
    expected = {"z_a": 1.1, "z_b": 0.5, "threshold": 0.4}

    # Positive check using real local per-card Tesseract OCR + real Chinese spoken normalizer
    good_art = _make_artifact(
        frame_paths=[str(good_frame)],
        ref_png=str(ref_png),
        visual_bboxes={"panel_a": [0.06, 0.22, 0.42, 0.36]},
    )
    res_good = compute_cmnc(good_art, expected, runtime_dir=rt, safe_rect=style.get("safe_rect"))
    assert res_good["ocr_backend"] == "tesseract_per_card_tsv_cpu"
    assert res_good["visual_acc"] == 1.0
    assert res_good["subtitle_acc"] == 1.0
    assert res_good["spoken_acc"] == 1.0
    assert res_good["score"] == 1.0

    # Negative check 1: wrong number rendered inside slide PNG
    bad_vis_art = _make_artifact(
        frame_paths=[str(bad_vis_frame)],
        ref_png=str(ref_png),
        visual_bboxes={"panel_a": [0.06, 0.22, 0.42, 0.36]},
    )
    res_bad_vis = compute_cmnc(bad_vis_art, expected, runtime_dir=rt, safe_rect=style.get("safe_rect"))
    assert res_bad_vis["visual_acc"] < 1.0
    assert res_bad_vis["cross_modal_agreement"] < 1.0
    assert res_bad_vis["score"] < res_good["score"] - 0.15

    # Negative check 2: subtitle inconsistency
    bad_sub_art = _make_artifact(
        frame_paths=[str(good_frame)],
        ref_png=str(ref_png),
        visual_bboxes={"panel_a": [0.06, 0.22, 0.42, 0.36]},
        subtitle_text="本步结果：z_a=1.1，z_b=0.9，threshold=0.4。",
    )
    res_bad_sub = compute_cmnc(bad_sub_art, expected, runtime_dir=rt, safe_rect=style.get("safe_rect"))
    assert res_bad_sub["subtitle_acc"] < 1.0
    assert res_bad_sub["cross_modal_agreement"] < 1.0

    # Negative check 3: spoken Chinese numeral inconsistency
    assert "0.9" in normalize_spoken_numbers("这里得到零点九")
    bad_spk_art = _make_artifact(
        frame_paths=[str(good_frame)],
        ref_png=str(ref_png),
        visual_bboxes={"panel_a": [0.06, 0.22, 0.42, 0.36]},
        spoken_text="z_a为一点一，z_b为零点九，threshold为零点四。",
    )
    res_bad_spk = compute_cmnc(bad_spk_art, expected, runtime_dir=rt, safe_rect=style.get("safe_rect"))
    assert res_bad_spk["spoken_acc"] < 1.0
    assert res_bad_spk["cross_modal_agreement"] < 1.0


def test_cmnc_light_theme_all_five_chapters_near_perfect() -> None:
    """Verify per-card OCR achieves >= 0.98 CMNC on clear light-theme frames across all 5 STEM domains."""
    cfg = RuntimeFairnessConfig()
    spec = build_default_baseline_specs(cfg)[0]  # smartcourse_full (light-theme reference style)
    adapter = SyntheticPipelineAdapter(spec, cfg)
    rt_dir = get_eval_runtime_dir() / "unit_tests" / "cmnc_all5"
    runner = EvalRunner(cfg, runtime_dir=rt_dir, report_dir=rt_dir / "rep")
    res = runner.run(
        [adapter],
        execution_mode="synthetic_pipeline_check",
        profile_levels=["intermediate"],
        write_report_files=False,
    )
    cmnc_avg = res.summary_by_system["smartcourse_full"]["cmnc_score"]
    assert cmnc_avg >= 0.98, f"Expected light-theme per-card CMNC >= 0.98, got {cmnc_avg}"
    for ch_id, ch_map in res.summary_by_chapter.items():
        ch_cmnc = ch_map["smartcourse_full"]["cmnc_score"]
        assert ch_cmnc >= 0.95, f"{ch_id} CMNC too low: {ch_cmnc}"


def test_vcaf_detects_drift_missing_highlight_and_overlap() -> None:
    ref = str(load_benchmark_suite()[0].reference_slide_png)
    prev = _make_artifact(frame_paths=[], ref_png=ref)
    good_curr = _make_artifact(
        frame_paths=[],
        ref_png=ref,
        visual_bboxes={
            "panel_a": [0.06, 0.20, 0.40, 0.34],
            "panel_b": [0.52, 0.20, 0.40, 0.34],
        },
        highlighted_elements=["panel_b"],
        unchanged_elements=["panel_a"],
    )
    r_good = compute_vcaf(good_curr, prev, expected_changed_elements=["panel_b"])
    assert r_good["unchanged_mean_iou"] == 1.0
    assert r_good["unchanged_max_drift"] == 0.0
    assert r_good["highlight_recall"] == 1.0
    assert r_good["score"] == 1.0

    bad_curr = _make_artifact(
        frame_paths=[],
        ref_png=ref,
        visual_bboxes={
            "panel_a": [0.22, 0.32, 0.40, 0.34],  # jumped and overlapped panel_b
            "panel_b": [0.46, 0.28, 0.40, 0.34],
        },
        highlighted_elements=[],  # missed highlight
        unchanged_elements=["panel_a"],
    )
    r_bad = compute_vcaf(bad_curr, prev, expected_changed_elements=["panel_b"])
    assert r_bad["unchanged_mean_iou"] < 0.5
    assert r_bad["unchanged_max_drift"] > 0.15
    assert r_bad["highlight_recall"] == 0.0
    assert r_bad["overlap_count"] >= 1
    assert r_bad["score"] < 0.35


def test_odsf_distinguishes_matching_vs_mismatched_style() -> None:
    rt = get_eval_runtime_dir() / "unit_tests" / "odsf"
    ch0 = load_benchmark_suite()[0]  # HIT blue/gray Ch4 slide
    style = json.loads(Path(ch0.style_spec_path).read_text(encoding="utf-8"))
    ref_png = Path(ch0.reference_slide_png)

    assert delta_e_ciede2000([214, 223, 232], [214, 223, 232]) < 1e-6
    assert delta_e_ciede2000([214, 223, 232], [0, 0, 0]) > 70.0

    same_style = render_synthetic_slide_frame(
        rt / "same_style.png",
        ref_png,
        style,
        title="同风格",
        visual_bboxes={"p1": [0.06, 0.22, 0.40, 0.30]},
        element_texts={"p1": ["z = 1.1"]},
        highlighted_elements=["p1"],
        preserve_style=True,
    )
    diff_style = render_synthetic_slide_frame(
        rt / "diff_style.png",
        ref_png,
        style,
        title="异风格",
        visual_bboxes={"p1": [0.00, 0.02, 0.40, 0.30]},  # also violates safe zone
        element_texts={"p1": ["z = 1.1"]},
        highlighted_elements=["p1"],
        preserve_style=False,
    )

    r_same = compute_odsf(
        _make_artifact(
            frame_paths=[str(same_style)],
            ref_png=str(ref_png),
            visual_bboxes={"p1": [0.06, 0.22, 0.40, 0.30]},
        ),
        style,
    )
    r_diff = compute_odsf(
        _make_artifact(
            frame_paths=[str(diff_style)],
            ref_png=str(ref_png),
            visual_bboxes={"p1": [0.00, 0.02, 0.40, 0.30]},
        ),
        style,
    )
    assert r_same["bg_delta_e"] < 5.0
    assert r_same["structural_ssim"] > 0.90
    assert r_same["safe_zone_compliance"] == 1.0
    assert r_diff["bg_delta_e"] > 50.0
    assert r_diff["structural_ssim"] < 0.50
    assert r_diff["safe_zone_compliance"] == 0.0
    assert r_same["score"] > r_diff["score"] + 0.65


def test_efficiency_metric() -> None:
    ref = str(load_benchmark_suite()[0].reference_slide_png)
    fast = _make_artifact(
        frame_paths=[],
        ref_png=ref,
        metrics_runtime={"prompt_tokens": 600.0, "completion_tokens": 250.0, "wall_time_s": 5.0, "cache_hit_ratio": 0.75, "fallback_used": 0.0},
    )
    slow = _make_artifact(
        frame_paths=[],
        ref_png=ref,
        metrics_runtime={"prompt_tokens": 2600.0, "completion_tokens": 1400.0, "wall_time_s": 30.0, "cache_hit_ratio": 0.0, "fallback_used": 1.0},
    )
    r_fast = compute_efficiency(fast)
    r_slow = compute_efficiency(slow)
    assert r_fast["token_ratio"] < 0.35
    assert r_fast["score"] > r_slow["score"] + 0.45


def test_visualtalk_orientation_and_liveness() -> None:
    rt = get_eval_runtime_dir() / "unit_tests" / "vt"
    ref = str(load_benchmark_suite()[0].reference_slide_png)

    good_frames = render_synthetic_avatar_frames(rt / "good_top", "left_top", num_frames=4, static_frozen=False)
    bad_frames = render_synthetic_avatar_frames(rt / "bad_static", "center_camera", num_frames=4, static_frozen=True)

    good_art = _make_artifact(
        frame_paths=[],
        ref_png=ref,
        focus_cell="left_top",
        gesture_clips=[
            {"action_id": "raise_arm", "focus_cell": "left_top", "duration_s": 2.0},
            {"action_id": "hold_point", "focus_cell": "left_top", "duration_s": 2.2},
        ],
    )
    bad_art = _make_artifact(
        frame_paths=[],
        ref_png=ref,
        focus_cell="left_top",
        gesture_clips=[
            {"action_id": "idle", "focus_cell": "center_camera", "duration_s": 4.2},
            {"action_id": "idle", "focus_cell": "center_camera", "duration_s": 4.0},
        ],
    )
    r_good = compute_visualtalk(good_art, avatar_frame_paths=good_frames)
    r_bad = compute_visualtalk(bad_art, avatar_frame_paths=bad_frames)
    assert r_good["quadrant_match_rate"] >= 0.8
    assert r_good["gesture_repetition_violations"] == 0
    assert r_good["score"] > r_bad["score"] + 0.45
    assert r_bad["gesture_repetition_violations"] == 1
    assert r_bad["static_clip_violations"] == 2

    # Keypoints backend validation
    kp_match = [
        {"shoulder_l": [0.76, 0.45], "shoulder_r": [0.88, 0.45], "wrist_l": [0.58, 0.36], "wrist_r": [0.88, 0.65], "nose": [0.79, 0.30], "eye_l": [0.79, 0.27], "eye_r": [0.83, 0.27]}
    ]
    r_kp = compute_visualtalk(good_art, pose_keypoints_seq=kp_match)
    assert r_kp["pose_backend"] == "keypoints"
    assert r_kp["quadrant_match_rate"] == 1.0


def test_teachquiz_key_integrity_and_student_grading() -> None:
    ref = str(load_benchmark_suite()[0].reference_slide_png)
    ref_quiz = get_verifier("nn_mp_neuron").build_quiz_items(
        {"weights": [0.6, 0.5, 0.4], "input_a": [1, 1, 0], "input_b": [0, 1, 0], "threshold": 0.4},
        "novice",
    )
    good_art = _make_artifact(frame_paths=[], ref_png=ref, quiz_items=ref_quiz)
    r_good = compute_teachquiz(good_art, "novice", reference_quiz_items=ref_quiz)
    assert r_good["answer_key_accuracy"] == 1.0
    assert r_good["misconception_coverage"] == 1.0
    assert r_good["score"] == 1.0

    bad_quiz = [dict(q) for q in ref_quiz]
    bad_quiz[0]["ground_truth_answer"] = bad_quiz[0]["options"][-1]
    bad_quiz[1].pop("target_misconception", None)
    bad_art = _make_artifact(frame_paths=[], ref_png=ref, quiz_items=bad_quiz)
    r_bad = compute_teachquiz(bad_art, "novice", reference_quiz_items=ref_quiz)
    assert r_bad["answer_key_accuracy"] < 1.0
    assert r_bad["misconception_coverage"] < 1.0
    assert r_bad["score"] < r_good["score"]


def test_fairness_guard_rejects_cheating_configurations() -> None:
    cfg = RuntimeFairnessConfig()
    specs = build_default_baseline_specs(cfg)
    notes = validate_fairness_comparison(specs, cfg)
    assert len(notes) == 3

    # 1. Asymmetric Python tool inside matched_tool must raise ValueError
    cheated = BaselineSpec(
        system_id="unfair_c2v",
        display_name="Unfair C2V",
        comparison_group="matched_tool",
        has_python_tool=False,
        has_style_context=True,
        has_dual_graph=False,
        has_stability_penalty=False,
        has_gesture_grammar=False,
        has_bkt_personalization=False,
        model_name=cfg.model_name,
        font_family=cfg.font_family,
        resolution=cfg.resolution,
        timeout_s=cfg.timeout_s,
    )
    with pytest.raises(ValueError, match="without Python tool"):
        validate_fairness_comparison([specs[0], cheated], cfg)

    # 2. Hardcoded precomputed flag must raise ValueError
    hardcoded = BaselineSpec(
        **{**specs[1].to_dict(), "system_id": "hc", "resolution": cfg.resolution, "precomputed_flags": {"style_compliant": False}}
    )
    with pytest.raises(ValueError, match="hardcoded precomputed"):
        validate_fairness_comparison([specs[0], hardcoded], cfg)

    # 3. Mismatched base model must raise ValueError
    diff_model = BaselineSpec(
        **{**specs[1].to_dict(), "system_id": "dm", "resolution": cfg.resolution, "model_name": "OtherModel"}
    )
    with pytest.raises(ValueError, match="model mismatch"):
        validate_fairness_comparison([specs[0], diff_model], cfg)


def test_runner_and_report_builder_end_to_end_clean_terms() -> None:
    cfg = RuntimeFairnessConfig()
    specs = [s for s in build_default_baseline_specs(cfg) if s.system_id in ("smartcourse_full", "code2video_python_tool", "code2video_orig")]
    adapters = [SyntheticPipelineAdapter(s, cfg) for s in specs]
    rt_dir = get_eval_runtime_dir() / "unit_tests" / "runner"
    out_dir = rt_dir / "report_out"

    # GPU release guard must refuse real GPU execution when status file reports busy
    busy_status = rt_dir / "busy_gpu_status.json"
    busy_status.write_text(json.dumps({"owner": "conversation_1", "status": "busy"}), encoding="utf-8")
    runner = EvalRunner(cfg, runtime_dir=rt_dir, report_dir=out_dir)
    with pytest.raises(RuntimeError, match="has not been released"):
        runner.run(
            adapters,
            execution_mode="miyun_gpu_real_inference",
            chapter_ids=["01_neural_networks"],
            write_report_files=False,
            gpu_status_path=busy_status,
        )

    result = runner.run(
        adapters,
        execution_mode="synthetic_pipeline_check",
        chapter_ids=["01_neural_networks"],
        profile_levels=["intermediate"],
        write_report_files=True,
    )
    assert result.summary_by_system["smartcourse_full"]["macro_avg"] > result.summary_by_system["code2video_orig"]["macro_avg"]
    md_text = (out_dir / "eval_report.md").read_text(encoding="utf-8")
    html_text = (out_dir / "eval_report.html").read_text(encoding="utf-8")
    assert "合成管线校验模式，非真实大模型实测数据" in md_text
    assert "非真实大模型实测结果" in html_text
    assert scan_forbidden_terms(md_text) == []
    assert scan_forbidden_terms(html_text) == []


def test_m3_artifact_loader_audit_when_present() -> None:
    """Verify ArtifactLoaderAdapter evaluates Dialogue 1 real M3 Ch4 artifacts cleanly."""
    from smartcourse.eval.miyun_real_eval import audit_dialogue1_m3_session

    m3_dir = SMARTCOURSE_ROOT / ".runtime" / "miyun_e2e_ch4"
    if not m3_dir.is_dir():
        pytest.skip("Dialogue 1 M3 artifacts directory not present")
    ch0 = load_benchmark_suite()[0]
    cfg = RuntimeFairnessConfig()
    rt = get_eval_runtime_dir() / "unit_tests" / "m3_audit"
    audit = audit_dialogue1_m3_session(m3_dir, ch0, cfg, rt)
    assert len(audit["turns"]) >= 1
    assert audit["summary"]["odsf_score"] > 0.70
    assert audit["summary"]["cmnc_score"] > 0.0
