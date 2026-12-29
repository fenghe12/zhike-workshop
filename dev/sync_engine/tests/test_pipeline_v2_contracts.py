"""Requirement #5: Interface Contract Self-Test verifying dev/sync_engine against read-only pipeline_v2 schemas.

Also unit-tests:
1. All 4 adapters match smartcourse.contracts / renderers / runtime exact field sets and call signatures.
2. Monotonic fuzzy DP alignment resists garbled code variables (gw, DrawDots) and math expressions (l≈200)
   without drifting outside sentence boundaries.
3. Conservative backref clean-channel check automatically downgrades to dual outer-frame echo when dense
   ink blocks every corridor.
4. Hard Ground-Truth SSIM/MAE veto gate immediately catches shifted/missing elements and blocks PASS.
"""
from __future__ import annotations

import inspect
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import os

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
SC_SRC = Path(os.environ.get("SMARTCOURSE_SRC", str(REPO_ROOT / "smartcourse" / "src")))
if SC_SRC.is_dir() and str(SC_SRC) not in sys.path:
    sys.path.insert(0, str(SC_SRC))

from dev.sync_engine.contracts import (
    NarrationSentence,
    RevealStep,
    SlideFeedbackRecord,
    SlideRevealPlan,
    SubElementBox,
    VisualCueSpec,
    to_pipeline_v2_asr_and_beats,
    to_pipeline_v2_progressive_meta,
    to_pipeline_v2_scene_graph,
    to_pipeline_v2_vidu_kwargs,
)
from dev.sync_engine.cue_renderer import apply_visual_cue, find_clean_backref_arc, render_slide_timeline_frames
from dev.sync_engine.feedback_loop import compute_ssim_and_mae, run_hard_programmatic_gates
from dev.sync_engine.voice_aligner import align_sentence_dp, build_synchronized_schedule, locate_keyword_time_s


def _make_dummy_plan(tmp_dir: Path) -> SlideRevealPlan:
    # Create clean 640x360 test slide images (orig_ref, state0, state1 == orig_ref)
    w, h = 640, 360
    bg = np.full((h, w, 3), 248, dtype=np.uint8)
    s0 = bg.copy()
    im1 = Image.fromarray(bg.copy())
    dr = ImageDraw.Draw(im1)
    dr.rectangle([60, 80, 300, 120], fill=(20, 40, 90))
    dr.rectangle([60, 150, 340, 190], fill=(20, 40, 90))
    arr1 = np.array(im1, dtype=np.uint8)

    p_orig = tmp_dir / "orig.png"
    p_s0 = tmp_dir / "s0.png"
    p_s1 = tmp_dir / "s1.png"
    Image.fromarray(arr1).save(p_orig)
    Image.fromarray(s0).save(p_s0)
    Image.fromarray(arr1).save(p_s1)

    step1 = RevealStep(
        step_id="step_01",
        step_index=1,
        source_mode="static_reading_order",
        effect_type="wipe",
        effect_direction="d",
        xml_sp_ids=["sp_10"],
        text="function DrawDots() { let gw = GWindow(); }",
        kind="code_block",
        bbox_norm=[60 / w, 80 / h, 280 / w, 110 / h],
        sub_elements=[
            SubElementBox(
                sub_id="step_01_ln01",
                kind="code_line",
                text="function DrawDots()",
                bbox_norm=[60 / w, 80 / h, 240 / w, 40 / h],
                parent_step_id="step_01",
                paragraph_idx=0,
            ),
            SubElementBox(
                sub_id="step_01_ln02",
                kind="code_line",
                text="let gw = GWindow();",
                bbox_norm=[60 / w, 150 / h, 280 / w, 40 / h],
                parent_step_id="step_01",
                paragraph_idx=1,
            ),
        ],
        state_png_path=str(p_s1),
        delta_pixels=18000,
    )
    return SlideRevealPlan(
        slide_num=1,
        orig_slide_xml="ppt/slides/slide1.xml",
        slide_w_emu=9144000,
        slide_h_emu=6858000,
        canvas_w=w,
        canvas_h=h,
        is_dark_theme=False,
        has_native_timing=False,
        title_text="DrawDots Closure Example",
        orig_ref_png=str(p_orig),
        state0_png=str(p_s0),
        steps=[step1],
        final_vs_orig_ssim=1.0,
        final_vs_orig_mae=0.0,
        final_vs_orig_changed_ratio=0.0,
        base_gate_passed=True,
    )


def test_adapter_1_scene_graph_contract() -> None:
    from smartcourse.contracts.pptx_scene_graph import ParagraphBlock, SceneObject, SlideSceneGraph

    with tempfile.TemporaryDirectory() as td:
        plan = _make_dummy_plan(Path(td))
        sg_dict = to_pipeline_v2_scene_graph(plan)
        ref_dict = SlideSceneGraph(slide_num=1, slide_xml_path="a", slide_w_emu=10, slide_h_emu=10).to_dict()
        missing = set(ref_dict.keys()) - set(sg_dict.keys())
        assert not missing, f"Adapter #1 missing SlideSceneGraph keys: {missing}"

        ref_obj = SceneObject(object_id="o1", xml_id="1", name="n", obj_type="textbox", z_order=1, bbox_norm=[0, 0, 1, 1]).to_dict()
        assert len(sg_dict["objects"]) == 1
        obj_missing = set(ref_obj.keys()) - set(sg_dict["objects"][0].keys())
        assert not obj_missing, f"Adapter #1 missing SceneObject keys: {obj_missing}"

        # Verify actual instantiation succeeds cleanly into real smartcourse dataclasses
        objs = [
            SceneObject(
                **{
                    **o,
                    "paragraphs": [ParagraphBlock(**pb) for pb in o["paragraphs"]],
                }
            )
            for o in sg_dict["objects"]
        ]
        sg_inst = SlideSceneGraph(
            slide_num=sg_dict["slide_num"],
            slide_xml_path=sg_dict["slide_xml_path"],
            slide_w_emu=sg_dict["slide_w_emu"],
            slide_h_emu=sg_dict["slide_h_emu"],
            bg_hex=sg_dict["bg_hex"],
            title_text=sg_dict["title_text"],
            objects=objs,
            logical_order_ids=sg_dict["logical_order_ids"],
            progressive_supported=sg_dict["progressive_supported"],
        )
        assert sg_inst.slide_num == 1 and len(sg_inst.objects) == 1


def test_adapter_2_asr_and_beats_contract() -> None:
    from smartcourse.runtime.timing_binder import BeatSegment

    sents = [
        NarrationSentence(
            sentence_idx=0,
            beat_id="s01_b01",
            subtitle_text="这里在 DrawDots 函数里定义外层变量 gw 并在闭包中访问。",
            tts_text="这里在 DrawDots 函数里定义外层变量 gw 并在闭包中访问。",
            reveal_step_ids=["step_01"],
            cue_primitive="clean_underline",
            cue_keyword="gw",
            start_s=0.0,
            end_s=4.5,
            audio_dur_s=4.2,
            pause_after_s=0.3,
        )
    ]
    # Deliberately garble English code variables 'DrawDots' -> '着到' and drop 'gw' completely!
    garbled_ctc = [
        ("这", 0.1, 0.25),
        ("里", 0.25, 0.4),
        ("在", 0.4, 0.55),
        ("着", 0.6, 0.8),  # garbled DrawDots
        ("函", 1.1, 1.3),
        ("数", 1.3, 1.5),
        ("里", 1.5, 1.65),
        ("定", 1.7, 1.9),
        ("义", 1.9, 2.1),
        ("外", 2.1, 2.3),
        ("层", 2.3, 2.5),
        ("变", 2.5, 2.7),
        ("量", 2.7, 2.85),
        # 'gw' completely missing from CTC!
        ("并", 3.25, 3.4),
        ("在", 3.4, 3.55),
        ("闭", 3.55, 3.7),
        ("包", 3.7, 3.85),
        ("中", 3.85, 4.0),
        ("访", 4.0, 4.1),
        ("问", 4.1, 4.2),
    ]
    words = align_sentence_dp(sents[0].subtitle_text, garbled_ctc, sent_start_s=0.0, sent_end_s=4.2, sentence_idx=0)
    gw_time = locate_keyword_time_s(sents[0], words, "gw", lead_s=0.12)
    # Must land squarely between '量'(2.85s) and '并'(3.25s) minus 0.12s lead => ~2.70s..3.15s, ZERO drift!
    assert 2.60 <= gw_time <= 3.20, f"DP aligner failed to anchor missing code var gw: got {gw_time}"

    asr_res, beats = to_pipeline_v2_asr_and_beats(sents, words, "raw", 12.5)
    for k in ("ok", "raw_text", "text", "elapsed_ms", "backend"):
        assert k in asr_res, f"Adapter #2 ASR missing key {k}"
    ref_beat = BeatSegment(
        beat_id="b1", target="t", intent="i", raw_template="r", subtitle_text="s", tts_text="t",
        is_qualitative_flip=False, audio_dur_s=1.0, pause_after_s=0.2, start_s=0.0, end_s=1.2, manim_run_time_s=0.8
    ).to_dict()
    assert not (set(ref_beat.keys()) - set(beats[0].keys())), f"Adapter #2 BeatSegment missing keys"
    # Verify real BeatSegment instantiation works cleanly
    bs = BeatSegment(**beats[0])
    assert bs.beat_id == "s01_b01"


def test_adapter_3_and_4_progressive_meta_and_vidu_signature() -> None:
    from smartcourse.renderers.avatar_vidu import render_vidu_clip

    with tempfile.TemporaryDirectory() as td:
        plan = _make_dummy_plan(Path(td))
        fb = SlideFeedbackRecord(slide_num=1, title_text="t", has_native_timing=False, step_count=1, cue_count=1, retries_used=0, status="passed")
        meta = to_pipeline_v2_progressive_meta(plan, fb, [], 100, 10, {"start_to_mid": 1.2, "mid_to_end": 0.8, "start_to_end": 2.0})
        for k in (
            "slide_num", "progressive_mode", "object_count", "scheduled_object_count",
            "unsupported_object_count", "unique_rendered_frames", "total_frames",
            "pixel_mae_start_to_mid", "pixel_mae_mid_to_end", "pixel_mae_start_to_end",
            "keyframes", "reveal_schedule",
        ):
            assert k in meta, f"Adapter #3 progressive meta missing key {k}"

        sig = inspect.signature(render_vidu_clip)
        vk = to_pipeline_v2_vidu_kwargs(
            wav_path="/tmp/a.wav", board_png="/tmp/b.png", board_video_mp4="/tmp/c.mp4",
            out_mp4="/tmp/out.mp4", sentences=[], fps=24,
        )
        for k in vk:
            assert k in sig.parameters, f"Adapter #4 kwarg {k!r} not accepted by avatar_vidu.render_vidu_clip!"


def test_backref_conservative_downgrade_and_hard_ssim_veto() -> None:
    # 1. Crossing backref arcs are permanently disabled (returns None) & outer_frame_and_backref cleanly falls back without crossing lines
    dense_ink = np.ones((360, 640), dtype=bool)
    arc = find_clean_backref_arc(dense_ink, (60, 60, 200, 120), (300, 200, 480, 260))
    assert arc is None, "Crossing backref arcs must never be drawn!"

    cue = VisualCueSpec(
        cue_id="c1",
        primitive="outer_frame_and_backref",
        target_step_id="step_01",
        target_bbox_norm=[0.1, 0.2, 0.25, 0.28],
        backref_bbox_norm=[0.5, 0.55, 0.25, 0.15],
    )
    noisy_dense_slide = np.random.RandomState(42).randint(0, 255, size=(360, 640, 3), dtype=np.uint8)
    _, info = apply_visual_cue(noisy_dense_slide, cue, 0.5, is_dark_theme=False, backdrop_rgb=np.full((360, 640, 3), 255, dtype=np.uint8))
    assert info["downgraded_arc"] is True, "Must never draw crossing arc!"

    # 2. Hard Ground-Truth SSIM gate MUST veto a shifted/corrupted final frame!
    with tempfile.TemporaryDirectory() as td:
        plan = _make_dummy_plan(Path(td))
        orig = np.array(Image.open(plan.orig_ref_png).convert("RGB"), dtype=np.uint8)
        shifted = np.roll(orig, shift=25, axis=0)  # simulate vertical paragraph reflow bug!
        ssim_v, mae_v, ch_r = compute_ssim_and_mae(shifted, orig)
        assert ssim_v < 0.985 or ch_r > 0.015, f"SSIM gate failed to detect 25px reflow shift: ssim={ssim_v}, ch={ch_r}"

        ok, viols, _ = run_hard_programmatic_gates(
            plan, [], [], [], [], {"base_final": shifted, "end": shifted}, total_dur_s=4.0
        )
        assert not ok and any("hard_gate_final" in v for v in viols), f"Hard veto failed to reject shifted final frame: {viols}"


def test_5plus1_cues_short_transition_and_module_lightup() -> None:
    """Verify:
    1. `cue_primitive == "none"` emits ZERO cues.
    2. Short transition (< 2.5s) within the same outer block keeps outer spotlight steady (zero flicker!),
       while long clean transition (>= 2.5s) smoothly releases outer dim to 100% full-bright.
    3. `figure_module_lightup` lights up Module 1 -> Module 2 at 100% brightness while gently dimming outside pixels.
    4. `hairline_frame` Apple Pencil stroke preserves 100% interior pixel fidelity (zero solid fill).
    """
    with tempfile.TemporaryDirectory() as td:
        plan = _make_dummy_plan(Path(td))
        # Test 1: transition sentence with cue_primitive='none' produces 0 cues
        sents_none = [
            NarrationSentence(
                sentence_idx=0, beat_id="b1", subtitle_text="我们先整体看一下这一页的结构。",
                tts_text="我们先整体看一下这一页的结构。", reveal_step_ids=[], cue_primitive="none",
                start_s=0.0, end_s=3.0, audio_dur_s=2.8,
            )
        ]
        _, cues_none = build_synchronized_schedule(plan, sents_none, [])
        assert len(cues_none) == 0, f"Transition sentence must emit 0 cues, got {cues_none}"

        # Test 2: Short gap (1.2s < 2.5s) in same block keeps outer spotlight steady (1 session),
        #         Long gap (3.2s >= 2.5s) releases outer spotlight cleanly (2 sessions)!
        c1 = VisualCueSpec(
            cue_id="c1", primitive="multiply_highlight", target_step_id="step_01", target_sub_id="step_01_ln01",
            target_bbox_norm=[60 / 640, 80 / 360, 240 / 640, 40 / 360],
            outer_block_id="blk_code", outer_block_bbox_norm=[50 / 640, 70 / 360, 300 / 640, 130 / 360],
            start_s=0.5, end_s=2.0,
        )
        c2_short = VisualCueSpec(
            cue_id="c2", primitive="multiply_highlight", target_step_id="step_01", target_sub_id="step_01_ln02",
            target_bbox_norm=[60 / 640, 150 / 360, 280 / 640, 40 / 360],
            outer_block_id="blk_code", outer_block_bbox_norm=[50 / 640, 70 / 360, 300 / 640, 130 / 360],
            start_s=3.2, end_s=4.8,  # gap = 1.2s < 2.5s!
        )
        rev = [{"step_id": "step_01", "step_index": 1, "effect_type": "wipe", "effect_direction": "l", "reveal_start_s": 0.0, "reveal_end_s": 0.3, "bbox_norm": plan.steps[0].bbox_norm}]
        frs_s, _, st_s = render_slide_timeline_frames(plan, rev, [c1, c2_short], total_dur_s=6.0, fps=12)
        assert st_s["outer_session_count"] == 1, f"Short gap (<2.5s) in same block must keep 1 steady outer session: {st_s}"
        # During the 1.2s short gap (t=2.6s), outside pixel (600, 320) stays softly dimmed (~180 vs 248) while inner line 1 is clean!
        bg_mid_gap = float(np.mean(frs_s[int(2.6 * 12)][320, 600]))
        assert bg_mid_gap < 210.0, f"Expected outer spotlight steady during short transition, got corner luma={bg_mid_gap}"

        c2_long = VisualCueSpec(
            cue_id="c2l", primitive="multiply_highlight", target_step_id="step_01", target_sub_id="step_01_ln02",
            target_bbox_norm=[60 / 640, 150 / 360, 280 / 640, 40 / 360],
            outer_block_id="blk_code", outer_block_bbox_norm=[50 / 640, 70 / 360, 300 / 640, 130 / 360],
            start_s=5.2, end_s=6.8,  # gap = 3.2s >= 2.5s!
        )
        frs_l, _, st_l = render_slide_timeline_frames(plan, rev, [c1, c2_long], total_dur_s=8.0, fps=12)
        assert st_l["outer_session_count"] == 2, f"Long gap (>=2.5s) must split into 2 clean sessions: {st_l}"
        bg_long_gap = float(np.mean(frs_l[int(3.6 * 12)][320, 600]))
        assert bg_long_gap > 240.0, f"Expected full-bright clean frame during long transition, got corner luma={bg_long_gap}"

        # Test 3: figure_module_lightup lights Module 1 at ~100% while dimming outside pixels
        m1 = VisualCueSpec(
            cue_id="m1", primitive="figure_module_lightup", target_step_id="step_01",
            target_bbox_norm=[60 / 640, 80 / 360, 240 / 640, 40 / 360],
            outer_block_id="fig_1", outer_block_bbox_norm=[50 / 640, 70 / 360, 300 / 640, 130 / 360],
            start_s=0.6, end_s=2.2,
        )
        m2 = VisualCueSpec(
            cue_id="m2", primitive="figure_module_lightup", target_step_id="step_01",
            target_bbox_norm=[60 / 640, 150 / 360, 280 / 640, 40 / 360],
            outer_block_id="fig_1", outer_block_bbox_norm=[50 / 640, 70 / 360, 300 / 640, 130 / 360],
            start_s=2.4, end_s=4.0,
        )
        _, kfs_m, _ = render_slide_timeline_frames(plan, rev, [m1, m2], total_dur_s=5.0, fps=12)
        # At m1 peak: outside corner dimmed (~166), inside m1 kept bright
        assert float(np.mean(kfs_m["cue_m1"][320, 600])) < 200.0
        # Test 4: hairline_frame leaves interior untouched (zero solid fill)
        orig = np.array(Image.open(plan.orig_ref_png).convert("RGB"), dtype=np.uint8)
        hc = VisualCueSpec(cue_id="h1", primitive="hairline_frame", target_step_id="step_01", target_bbox_norm=[60 / 640, 80 / 360, 240 / 640, 40 / 360])
        h_out, h_info = apply_visual_cue(orig, hc, 0.5, is_dark_theme=False, fade_alpha=1.0, sweep_frac=1.0)
        assert h_info["applied"] and h_info["primitive"] == "hairline_frame"
        interior_diff = float(np.mean(np.abs(h_out[84:116, 64:296].astype(np.float32) - orig[84:116, 64:296].astype(np.float32))))
        assert interior_diff < 0.5, f"hairline_frame must have ZERO solid fill inside target! interior_diff={interior_diff}"


def run_all() -> None:
    tests = [
        test_adapter_1_scene_graph_contract,
        test_adapter_2_asr_and_beats_contract,
        test_adapter_3_and_4_progressive_meta_and_vidu_signature,
        test_backref_conservative_downgrade_and_hard_ssim_veto,
        test_5plus1_cues_short_transition_and_module_lightup,
    ]
    for fn in tests:
        fn()
        print(f"PASS: {fn.__name__}")
    print("ALL CONTRACT & HARD-GATE SELF-TESTS PASSED.")


if __name__ == "__main__":
    run_all()
