"""Unit tests for M2: strict 4 agents, BKT, @beat timing binder, Reels-RSI rules, cache, and offline_dag_dp."""
from __future__ import annotations

from pathlib import Path

import pytest

from smartcourse.agents import (
    ALLOWED_AGENT_NAMES,
    MAX_SINGLE_POSE_S,
    AgentRegistry,
    CourseDirectorAgent,
    GestureEmbodimentAgent,
    PedagogyLecturerAgent,
    VisualCodeAgent,
    bkt_update,
    map_focus_cell_to_zone,
)
from smartcourse.contracts import DualGraphKernel, build_mp_neuron_module
from smartcourse.runtime import (
    PersistentContextCache,
    RuleEngine,
    bind_beat_timings,
    parse_beat_script,
)
from smartcourse.scheduler import GraphSegment, SchedulerCalibration, solve_offline_dag_dp
from smartcourse.schemas import StudentState

SC_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_M2 = SC_ROOT / ".runtime" / "test_m2"


def test_strict_four_agent_registry() -> None:
    reg = AgentRegistry()
    reg.register(CourseDirectorAgent())
    reg.register(PedagogyLecturerAgent())
    reg.register(VisualCodeAgent())
    reg.register(GestureEmbodimentAgent())
    assert tuple(reg.names()) == ALLOWED_AGENT_NAMES

    class FifthAgent:
        name = "CriticAgent"

    with pytest.raises(RuntimeError):
        reg.register(FifthAgent())


def test_director_bkt_and_minimal_counterexample_search() -> None:
    director = CourseDirectorAgent()
    p_up = bkt_update(0.35, correct=True)
    p_dn = bkt_update(0.60, correct=False)
    assert p_up > 0.35
    assert p_dn < 0.70

    mod = build_mp_neuron_module()
    kernel = DualGraphKernel(mod)
    kernel.initialize()

    st = StudentState(student_id="s1", math_level="novice", mastery={"neural_networks": 0.30})
    st_after = director.update_student_state(st, ["neural_networks"], correct_obs=True, misconception="bias_confusion")
    assert st_after.mastery["neural_networks"] > st.mastery["neural_networks"]
    assert "bias_confusion" in st_after.misconceptions

    # Trigger show_counterexample -> calls kernel minimal perturbation search
    dec = director.plan_turn("请给我一个最小改动的反例让输出翻转", kernel, st_after)
    assert dec.teaching_action == "show_counterexample"
    assert dec.delta_theta
    assert dec.counterexample is not None
    assert dec.counterexample["found"] is True
    assert dec.show_avatar == 0

    # Single parameter modification parses cleanly
    dec_mod = director.plan_turn("把阈值降到 0.4", kernel, st_after)
    assert dec_mod.teaching_action == "modify_parameter"
    assert dec_mod.delta_theta == {"theta": 0.4}


def test_lecturer_beat_slots_and_ecovid_timing_binder() -> None:
    mod = build_mp_neuron_module()
    kernel = DualGraphKernel(mod)
    kernel.initialize()
    diff = kernel.apply_patch({"theta": 0.4})

    novice = StudentState(student_id="n1", math_level="novice", mastery={"neural_networks": 0.25})
    adv = StudentState(student_id="a1", math_level="advanced", mastery={"neural_networks": 0.90})

    lec = PedagogyLecturerAgent()
    out_n = lec.compose("modify_parameter", mod, diff, novice)
    out_a = lec.compose("modify_parameter", mod, diff, adv)
    assert out_n.consistent
    assert out_a.consistent
    assert len(out_n.beats) >= 2
    assert len(out_n.spoken_text) > 0
    assert out_n.subtitle_text != out_a.subtitle_text  # adapted by mastery/level

    # Verify qualitative-flip beat gets 0.8-1.4s pause and ordinary beat gets 0.20-0.30s gap
    raw_script = "@beat[id=b1, target=neuron_graph, intent=explain] 阈值 {{D.activate_b.th}}。 @beat[id=b2, target=b_activated, intent=flip] 输出变为 {{D.activate_b.y}}。"
    parsed = parse_beat_script(raw_script)
    assert len(parsed) == 2
    bound = bind_beat_timings(
        raw_script,
        diff.derived_d,
        diff.regimes_r,
        delta_r_keys=diff.delta_r_keys,
        measured_durations={"b1": 2.2, "b2": 1.8},
        ordinary_gap_s=0.25,
        flip_pause_s=1.1,
    )
    assert bound[0].audio_dur_s == 2.2
    assert 0.20 <= bound[0].pause_after_s <= 0.30
    assert bound[1].is_qualitative_flip is True
    assert 0.80 <= bound[1].pause_after_s <= 1.40
    assert bound[1].end_s == pytest.approx(2.2 + 0.25 + 1.8 + 1.1, abs=1e-3)


def test_visual_code_agent_and_gesture_grammar() -> None:
    mod = build_mp_neuron_module()
    kernel = DualGraphKernel(mod)
    d0 = kernel.initialize()
    vis = VisualCodeAgent(trace_jsonl_path=RUNTIME_M2 / "traces.jsonl")
    p0 = vis.plan_visual(mod, d0, bullets=["init"], frame_height_px=720)
    assert p0.layout.passed
    assert len(p0.primitives) == 4

    d1 = kernel.apply_patch({"theta": 0.4})
    p1 = vis.plan_visual(
        mod,
        d1,
        bullets=["theta=0.4"],
        prev_boxes_norm=p0.layout.boxes_norm,
        prev_derived_d=d0.derived_d,
        prev_theta=d0.theta_after,
        frame_height_px=1080,
    )
    assert p1.layout.passed
    assert "step_curve" in p1.highlighted_elements
    assert "summary_panel" in p1.unchanged_elements
    assert "neuron_graph" in p1.unchanged_elements
    assert len(p1.highlighted_elements) < len(p1.primitives)

    # Turn 2: weight w2 changed only -> lecturer script reflects weight change, not threshold change
    d2 = kernel.apply_patch({"w": [0.6, 0.2, 0.4]})
    lec = PedagogyLecturerAgent()
    nov = StudentState(student_id="n_w", math_level="novice", mastery={"neural_networks": 0.3})
    out_w = lec.compose("modify_parameter", mod, d2, nov)
    assert "第二个权重调到 0.2" in out_w.subtitle_text
    assert "阈值调到" not in out_w.subtitle_text
    assert "阈值降到" not in out_w.subtitle_text
    assert not any(ch.isdigit() for ch in out_w.spoken_text)

    p2 = vis.plan_visual(
        mod,
        d2,
        bullets=["w2=0.2"],
        prev_boxes_norm=p1.layout.boxes_norm,
        prev_derived_d=d1.derived_d,
        prev_theta=d1.theta_after,
        frame_height_px=1080,
    )
    assert p2.layout.passed
    assert "neuron_graph" in p2.highlighted_elements
    assert "summary_panel" in p2.unchanged_elements

    # Gesture spatial mapping & anti-stiffness checks
    assert map_focus_cell_to_zone("A2", "turn_reply") == "upper_left_screen"
    assert map_focus_cell_to_zone("C5", "turn_reply") == "mid_left_screen"
    assert map_focus_cell_to_zone("F1", "turn_reply") == "lower_left_screen"
    assert map_focus_cell_to_zone("C3", "opening") == "camera"

    ges = GestureEmbodimentAgent()
    clip = ges.choreograph("t2_reply", focus_cell="C5", target_dur_s=13.5, role="turn_reply")
    assert sum(p["dur_s"] for p in clip.action_phrases) == pytest.approx(13.5, abs=0.05)
    assert all(p["dur_s"] <= MAX_SINGLE_POSE_S + 0.05 for p in clip.action_phrases)
    for i in range(1, len(clip.action_phrases)):
        assert clip.action_phrases[i]["style"] != clip.action_phrases[i - 1]["style"]
    assert "viewer's left" in clip.action_phrases[0]["prompt"]


def test_reels_rsi_rule_compiler_and_context_cache() -> None:
    eng = RuleEngine(store_dir=RUNTIME_M2 / "rules")
    assert not eng.check_code("x = MathTex('a')").passed
    assert not eng.check_code("place_at_grid(m, 'B7')").passed
    assert eng.check_code("t = Text('你好', font='Noto Sans CJK SC')").passed

    # L0 -> L1 -> L2 -> L3 promotion
    eng.record_l0_pair("Arrow(a, b, tip_length=9)", "safe_arrow(a, b)", "oversized tip")
    eng.compile_l1_to_l2(
        rule_id="no_huge_tip",
        description="Prevent oversized arrow tip",
        failed_code="Arrow(a, b, tip_length=9)",
        passed_code="safe_arrow(a, b)",
        pattern=r"tip_length\s*=\s*[5-9]",
        fix_hint="使用 safe_arrow 或将 tip_length 控制在 0.25 以下。",
    )
    ok, errs = eng.promote_l3("no_huge_tip")
    assert ok, f"Promotion failed: {errs}"
    assert not eng.check_code("Arrow(a, b, tip_length=8)").passed

    # Bad rule causing false positive MUST be rejected at L3 gate
    eng.compile_l1_to_l2(
        rule_id="too_broad_text",
        description="Overly broad rule",
        failed_code="Text('bad')",
        passed_code="Rectangle(width=1, height=1)",
        pattern=r"Text\(",
        fix_hint="wrong",
    )
    ok_bad, errs_bad = eng.promote_l3("too_broad_text")
    assert not ok_bad
    assert errs_bad

    # Persistent context cache (clean subdirectory per run inside .runtime)
    cache_dir = RUNTIME_M2 / "cache"
    if cache_dir.exists():
        import shutil
        shutil.rmtree(cache_dir)
    cache = PersistentContextCache(cache_dir)
    assert cache.get("node", {"k": 1}) is None
    cache.put("node", {"k": 1}, {"z": 1.1})
    assert cache.get("node", {"k": 1}) == {"z": 1.1}
    assert cache.hit_ratio == 0.5


def test_offline_dag_dp_oracle_scheduler() -> None:
    segs = [
        GraphSegment("opening", 15.2, "opening", graph_complexity=0.5, student_mastery=0.4),
        GraphSegment("t1_build", 25.5, "turn_reply", graph_complexity=1.8, student_mastery=0.3, depends_on="opening"),
        GraphSegment("t2_theta", 13.1, "causal_demo", graph_complexity=2.1, student_mastery=0.25, queue_factor=1.3, depends_on="t1_build", preserve_canvas=True),
        GraphSegment("t3_w2", 15.5, "causal_demo", graph_complexity=2.2, student_mastery=0.35, queue_factor=1.3, depends_on="t2_theta", preserve_canvas=True),
        GraphSegment("s4p", 19.2, "reading", graph_complexity=1.0, student_mastery=0.5),
        GraphSegment("s8p", 18.6, "table", graph_complexity=1.4, student_mastery=0.4),
        GraphSegment("closing", 16.7, "summary", graph_complexity=0.8, student_mastery=0.7),
    ]
    res = solve_offline_dag_dp(
        segs,
        calibration=SchedulerCalibration(max_avatar_ratio=0.35),
        profile_path=SC_ROOT / "configs" / "render_profile.json",
    )
    assert res["planner_kind"] == "offline_oracle"
    assert res["avatar_ratio_pct"] <= 35.0
    assert res["causal_high_fps"] is True
    assert res["reading_no_avatar"] is True
    assert res["solve_ms"] < 500.0
