"""Phase 3 (F01 + F03) tests: multi-turn state tree, contextual resolution, false-premise detection, and 9-slide orchestration."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from smartcourse.contracts import (
    DualGraphKernel,
    SessionStateTree,
    build_mp_neuron_module,
    compile_course_pptx,
    detect_false_premise,
    generate_dynamic_questions_for_slide,
    plan_full_course,
    resolve_contextual_reference,
)
from smartcourse.runtime.validation_pipeline import validate_insert_page_badge

SC_ROOT = Path(__file__).resolve().parents[2]
TMP_P3 = SC_ROOT / ".runtime" / "test_phase3_orchestrator"


def test_multiturn_state_tree_inherits_modifies_negates_restores_branches_and_compares() -> None:
    mod = build_mp_neuron_module()
    kernel = DualGraphKernel(mod)
    tree = SessionStateTree(kernel, initial_slide_num=5)
    tree.save_lecture_cursor(slide_num=5, step_idx=2)

    # Initial: theta=1.0, w=[0.6, 0.5, 0.4], y_b=0
    assert tree.current.theta["theta"] == 1.0
    assert tree.current.derived_d["activate_b.y"] == 0

    # Turn 1: theta -> 0.4 => y_b flips to 1
    n1, _ = tree.apply_modification({"theta": 0.4}, slide_num=5, question="把阈值降低到 0.4")
    assert n1.theta["theta"] == 0.4 and n1.theta["w"][1] == 0.5 and n1.derived_d["activate_b.y"] == 1

    # Turn 2: w2 -> 0.2 (MUST inherit theta=0.4!) => y_b flips to 0
    n2, _ = tree.apply_modification({"w": [0.6, 0.2, 0.4]}, slide_num=5, question="第二个权重改成 0.2")
    assert n2.theta["theta"] == 0.4 and n2.theta["w"][1] == 0.2 and n2.derived_d["activate_b.y"] == 0

    # Turn 3: contextual reference "那改成负数呢？" -> w2 becomes -0.2 while keeping theta=0.4!
    res3 = resolve_contextual_reference("那改成负数呢？", tree)
    assert res3.operation == "modify"
    assert res3.patch["w"] == [0.6, -0.2, 0.4]
    n3, _ = tree.apply_modification(res3.patch, slide_num=5, question="那改成负数呢？")
    assert n3.theta["theta"] == 0.4 and n3.theta["w"][1] == -0.2 and n3.derived_d["activate_b.y"] == 0

    # Turn 4: "恢复刚才第二次修改之前" -> restores n1 (theta=0.4, w2=0.5, y_b=1)!
    res4 = resolve_contextual_reference("恢复刚才第二次修改之前", tree)
    assert res4.operation == "checkout" and res4.target_node_id == "n1"
    n4, _ = tree.checkout(res4.target_node_id, slide_num=5, question="恢复刚才第二次修改之前")
    assert n4.theta["theta"] == 0.4 and n4.theta["w"][1] == 0.5 and n4.derived_d["activate_b.y"] == 1

    # Branch from n1 with a different threshold without erasing n2/n3
    n5, _ = tree.branch_from("n1", {"theta": 0.8}, slide_num=5, question="从第一次修改后改为阈值 0.8")
    assert n5.parent_id == "n1" and n5.theta["theta"] == 0.8 and n5.theta["w"][1] == 0.5
    assert "n2" in tree.nodes and "n3" in tree.nodes

    # Compare n1 vs n3
    cmp_rep = tree.compare_states("n1", "n3")
    assert "w" in cmp_rep["theta_diffs"]
    assert "activate_b.y" in cmp_rep["derived_d_diffs"]

    # Return to original lecture cursor
    cur_pos = tree.return_to_lecture_cursor()
    assert cur_pos == {"slide_num": 5, "step_idx": 2}


def test_false_premise_detection_catches_knapsack_greedy_equal_dp() -> None:
    # Exact benchmark case: capacity=4, w=[1,3,4], v=[12,24,28] -> greedy=36, dp=36!
    derived_d = {"dp_opt.dp_value": 36, "greedy.greedy_value": 36}
    detected, reason = detect_false_premise("在这个容量为 4 的例子里，为什么贪心方法表现更差？", derived_d, {"greedy_equals_dp": True}, "algorithms_dp")
    assert detected
    assert "36" in reason and "相等" in reason


def test_full_course_plan_covers_all_9_su_slides_and_adapts_when_reordered() -> None:
    su_pptx = SC_ROOT / "benchmarks" / "01_neural_networks" / "source_deck.pptx"
    compiled = compile_course_pptx(su_pptx, TMP_P3 / "su_compiled", existing_slides_dir=SC_ROOT / ".runtime/test_phase2_compiler/out_su_9slides/rendered_slides")
    ker = DualGraphKernel(build_mp_neuron_module())
    ker.initialize()

    plan = plan_full_course(
        compiled,
        kernels_by_slide={5: ker, 8: ker},
        user_questions_by_slide={5: ["如果把第二个权重改成负数会怎样？"]},
        max_auto_inserts=3,
    )
    assert plan.total_orig_slides == 9
    assert plan.covered_orig_slides == [1, 2, 3, 4, 5, 6, 7, 8, 9]
    assert len(plan.auto_generated_questions) >= 1
    assert len(plan.user_input_questions) == 1
    assert all(q["question_source"] == "auto_generated" for q in plan.auto_generated_questions)
    assert all(q["question_source"] == "user_input" for q in plan.user_input_questions)

    # Every insert badge strictly inherits parent_page (zero hardcoded 5+ leak!)
    for seg in plan.segments:
        if seg.is_insert:
            ok_b, err = validate_insert_page_badge(seg.parent_page, seg.badge_text)
            assert ok_b, err

    # Reordering slides in compiled deck MUST automatically reorder the planned lecture!
    reordered = deepcopy(compiled)
    reordered.slides[3], reordered.slides[4] = reordered.slides[4], reordered.slides[3]
    plan2 = plan_full_course(reordered, max_auto_inserts=1)
    main_order = [s.parent_page for s in plan2.segments if not s.is_insert and s.segment_id != "closing_summary"]
    assert main_order == [1, 2, 3, 5, 4, 6, 7, 8, 9]
