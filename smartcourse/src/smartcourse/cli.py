"""SmartCourse CLI & unified strictly-4-agent offline session orchestrator."""
from __future__ import annotations

import argparse
import json
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

from smartcourse.agents import (
    AgentRegistry,
    CourseDirectorAgent,
    GestureEmbodimentAgent,
    LLMClient,
    PedagogyLecturerAgent,
    VisualCodeAgent,
)
from smartcourse.contracts import (
    DualGraphKernel,
    build_gradient_descent_module,
    build_mp_neuron_module,
    extract_deck_theme,
    fuzz_verify_module,
)
from smartcourse.contracts.pptx_theme import export_slide_png
from smartcourse.renderers import (
    compose_lecture_mp4,
    export_interactive_html_deck,
    render_intro_card_mp4,
    render_manim_scene,
    render_outro_card_mp4,
    render_question_card_frames,
    render_stepwise_frames,
    render_vidu_clip,
    render_visual_plan_png,
    synth_outro_chime_wav,
    synthesize_beats_cosyvoice_remote,
    synthesize_beats_local_say,
)
from smartcourse.runtime import PersistentContextCache, RuleEngine, run_pre_render_gate, run_vidu_post_gate
from smartcourse.runtime.timing_binder import BeatSegment
from smartcourse.contracts.projector import tts_normalize
from smartcourse.scheduler import GraphSegment, SchedulerCalibration, solve_offline_dag_dp
from smartcourse.schemas import ExecutableStateModule, StudentState, TurnExecutionArtifact

DEFAULT_SC_ROOT = Path(__file__).resolve().parents[2]


def run_offline_session(
    session_id: str,
    questions: list[str],
    module: ExecutableStateModule | None = None,
    pptx_path: Path | str | None = None,
    theme_json_path: Path | str | None = None,
    reference_slide_override: Path | str | None = None,
    student_state: StudentState | None = None,
    runtime_dir: Path | str | None = None,
    config_path: Path | str | None = None,
    profile_path: Path | str | None = None,
    use_live_llm: bool = False,
    tts_mode: str = "estimate",  # estimate | local_say | cosyvoice3
    enable_manim: bool = False,
    enable_vidu: bool = False,
    compose_mp4: bool = False,
    enable_student_voice: bool = False,
    reference_slide_idx: int = 5,
    gpu_index: str = "0",
    intro_title: str = "第四章  神经网络基础",
    intro_subtitle: str = "M-P 神经元模型  ·  动态参数演示与智能答疑",
    orig_slides_map: dict[int, str] | None = None,
) -> dict[str, Any]:
    rt_dir = Path(runtime_dir) if runtime_dir else (DEFAULT_SC_ROOT / ".runtime")
    sess_dir = rt_dir / "sessions" / session_id
    tmp_dir = rt_dir / "tmp" / session_id
    cache_dir = rt_dir / "cache"
    sess_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    cfg_p = Path(config_path) if config_path else (DEFAULT_SC_ROOT / "configs" / "default_config.json")
    prof_p = Path(profile_path) if profile_path else (DEFAULT_SC_ROOT / "configs" / "render_profile.json")
    cfg = json.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.is_file() else {}
    prof_data = json.loads(prof_p.read_text(encoding="utf-8")) if prof_p.is_file() else {}
    default_preset = str(prof_data.get("default_preset", "offline_hd"))
    preset_cfg = prof_data.get("presets", {}).get(default_preset, {})
    out_res = preset_cfg.get("output_resolution", [1920, 1080])
    out_w, out_h = int(out_res[0]), int(out_res[1])
    container_fps = int(prof_data.get("container_fps", 24))
    step_fps = int(preset_cfg.get("profiles", {}).get("stepwise", {}).get("render_fps", 12)) or 12
    miyun_cfg = cfg.get("miyun", {})
    llm_cfg = cfg.get("llm", {})

    mod = module or build_mp_neuron_module()
    fuzz_rep = fuzz_verify_module(mod)
    if not fuzz_rep.passed:
        raise RuntimeError(f"Module failed compile-time fuzz verification: {fuzz_rep.feedback_hints}")

    theme = None
    ref_slide_png = sess_dir / "reference_slide.png"
    if theme_json_path and Path(theme_json_path).is_file():
        from smartcourse.contracts.pptx_theme import DeckTheme
        theme = DeckTheme.from_dict(json.loads(Path(theme_json_path).read_text(encoding="utf-8")))
        if reference_slide_override and Path(reference_slide_override).is_file():
            ref_slide_png.write_bytes(Path(reference_slide_override).read_bytes())
        else:
            ref_slide_png.write_bytes(b"")
    elif pptx_path and Path(pptx_path).is_file():
        theme = extract_deck_theme(pptx_path, sess_dir / "theme", badge_text="5+", canvas_size=(out_w, out_h))
        export_slide_png(pptx_path, reference_slide_idx, ref_slide_png, tmp_dir / "soffice", canvas_size=(out_w, out_h))
    else:
        ref_slide_png.write_bytes(b"")

    # Initialize STRICTLY 4 agents
    llm = LLMClient(
        base_url=str(llm_cfg.get("base_url", "http://127.0.0.1:17900/v1/chat/completions")),
        model=str(llm_cfg.get("model", "qwen4-35b-a3b-ultra")),
        timeout_s=float(llm_cfg.get("timeout_s", 180.0)),
        enabled=use_live_llm,
    )
    rules = RuleEngine(store_dir=rt_dir / "rules")
    director = CourseDirectorAgent(llm=llm, bkt_params=cfg.get("bkt"))
    lecturer = PedagogyLecturerAgent(llm=llm)
    visual = VisualCodeAgent(llm=llm, rule_engine=rules, trace_jsonl_path=rt_dir / "traces" / "traces.jsonl")
    gesture = GestureEmbodimentAgent(llm=llm)

    registry = AgentRegistry()
    for ag in (director, lecturer, visual, gesture):
        registry.register(ag)

    cache = PersistentContextCache(cache_dir)
    kernel = DualGraphKernel(mod)
    init_diff = kernel.initialize()

    cur_student = student_state or StudentState(
        student_id="stu_ch4",
        math_level="novice",
        mastery={mod.domain: 0.32},
    )

    # Pass 1: Plan all turns with CourseDirectorAgent & compute dual-graph diffs so
    # offline_dag_dp schedules the ENTIRE session globally (honoring 35% avatar ratio across turns).
    planned_turns: list[dict[str, Any]] = []
    cur_stu_plan = StudentState.from_dict(cur_student.to_dict())
    plan_kernel = DualGraphKernel(mod)
    plan_init = plan_kernel.initialize()
    est_lecturer = PedagogyLecturerAgent(llm=None)
    for t_idx, q in enumerate(questions):
        dec = director.plan_turn(q, plan_kernel, cur_stu_plan, target_concepts=[mod.domain])
        diff_p = plan_kernel.apply_patch(dec.delta_theta) if dec.delta_theta else (plan_init if t_idx == 0 else plan_kernel.apply_patch({}))
        lec_est = est_lecturer.compose(dec.teaching_action, mod, diff_p, cur_stu_plan)
        est_dur = round(lec_est.beats[-1].end_s, 3) if lec_est.beats else 6.0
        gseg = GraphSegment(
            seg_id=f"turn_{t_idx:02d}",
            dur_s=max(2.0, est_dur),
            role=dec.role,
            graph_complexity=max(1.0, len(diff_p.dirty_nodes) * 0.6),
            student_mastery=cur_stu_plan.mastery.get(mod.domain, 0.35),
            depends_on=(f"turn_{t_idx - 1:02d}" if (t_idx > 0 and dec.role == "causal_demo") else None),
            preserve_canvas=(dec.role == "causal_demo"),
            preferred_slide_type=dec.slide_type,
            director_pause_s=dec.pause_s,
            director_show_avatar=dec.show_avatar,
        )
        planned_turns.append({"turn_idx": t_idx, "question": q, "dec": dec, "gseg": gseg, "est_dur": est_dur})
        cur_stu_plan = director.update_student_state(
            cur_stu_plan,
            concepts=[mod.domain],
            correct_obs=None,  # No real student quiz observation during offline planning (P1-7)
            turn_summary={"turn_idx": t_idx, "action": dec.teaching_action, "delta_r_keys": diff_p.delta_r_keys},
        )

    session_sched = solve_offline_dag_dp(
        [pt["gseg"] for pt in planned_turns],
        calibration=SchedulerCalibration.from_config(cfg),
        profile_path=prof_p,
    )
    (sess_dir / "schedule_oracle.json").write_text(json.dumps(session_sched, ensure_ascii=False, indent=2), encoding="utf-8")
    route_by_seg = {st["seg_id"]: st for st in session_sched["steps"]}

    artifacts: list[TurnExecutionArtifact] = []
    video_segments: list[dict[str, Any]] = []
    prev_boxes: dict[str, list[float]] | None = None
    prev_d = init_diff.derived_d
    prev_theta = init_diff.theta_after
    last_clean_board_png: Path | None = None

    for pt in planned_turns:
        turn_idx = int(pt["turn_idx"])
        q = str(pt["question"])
        dec = pt["dec"]
        gseg = pt["gseg"]
        sched_step = route_by_seg[gseg.seg_id]
        chosen_engine = str(sched_step["engine"])
        t0 = time.perf_counter()
        stu_before = cur_student.to_dict()
        turn_dir = sess_dir / f"turn_{turn_idx:02d}"
        turn_dir.mkdir(parents=True, exist_ok=True)

        # Optional full-deck interleaving: show original PPTX slide before cross-page dynamic turns
        if orig_slides_map and compose_mp4 and turn_idx in orig_slides_map:
            orig_p = Path(orig_slides_map[turn_idx])
            if orig_p.is_file():
                video_segments.append({"kind": "slide", "png_path": str(orig_p), "wav_path": None, "dur_s": 1.4})
                last_clean_board_png = orig_p

        # Synthesize distinct-timbre student follow-up question banner before interactive follow-up turns
        if (
            enable_student_voice
            and compose_mp4
            and turn_idx > 0
            and dec.teaching_action in ("modify_parameter", "show_counterexample", "ask_question", "guide_prediction")
        ):
            q_tts_text = tts_normalize(q)
            q_beat = [
                BeatSegment(
                    beat_id=f"stu_q{turn_idx}",
                    target="question_banner",
                    intent="explain",
                    raw_template=q,
                    subtitle_text=q,
                    tts_text=q_tts_text,
                    is_qualitative_flip=False,
                    audio_dur_s=2.8,
                    pause_after_s=0.35,
                    start_s=0.0,
                    end_s=3.2,
                    manim_run_time_s=0.0,
                )
            ]
            q_wav: str | None = None
            q_dur = 3.2
            if tts_mode == "cosyvoice3" and miyun_cfg.get("student_prompt_wav"):
                sq_res = synthesize_beats_cosyvoice_remote(
                    q_beat,
                    out_dir=turn_dir / "student_audio",
                    runtime_tmp_dir=tmp_dir / f"stu_tts_{turn_idx}",
                    base_dir=str(miyun_cfg.get("base_dir", "")),
                    cosyvoice_python=str(miyun_cfg.get("cosyvoice_python", "")),
                    model_dir=str(miyun_cfg.get("cosyvoice_model", "")),
                    prompt_wav=str(miyun_cfg.get("student_prompt_wav", "")),
                    gpu_index=gpu_index,
                    instruction="You are a helpful assistant. 请用清晰、自然、年轻男大学生的课堂提问语气朗读。<|endofprompt|>",
                    zero_shot_prompt_text=str(miyun_cfg.get("student_prompt_text", "")) or None,
                )
                if sq_res.get("ok"):
                    q_wav = sq_res["merged_wav"]
                    q_dur = max(1.8, float(sq_res.get("total_dur_s", 3.2)))
            elif tts_mode == "local_say":
                sq_res = synthesize_beats_local_say(q_beat, turn_dir / "student_audio", tmp_dir / f"stu_say_{turn_idx}", voice="Eddy", rate=190)
                if sq_res.get("ok"):
                    q_wav = sq_res["merged_wav"]
                    q_dur = max(1.8, float(sq_res.get("total_dur_s", 3.2)))
            q_frs = render_question_card_frames(
                base_slide_png=last_clean_board_png,
                question_text=q,
                dur_s=q_dur,
                theme=theme,
                canvas_size=(out_w, out_h),
                container_fps=container_fps,
            )
            video_segments.append({"kind": "question", "frames_rgb": q_frs, "wav_path": q_wav, "dur_s": q_dur})

        diff = kernel.apply_patch(dec.delta_theta) if dec.delta_theta else (init_diff if turn_idx == 0 else kernel.apply_patch({}))
        lec_out = lecturer.compose(dec.teaching_action, mod, diff, cur_student)

        # Audio synthesis & exact beat timing binding
        fb_used = float(dec.fallback_used or lec_out.fallback_used)
        audio_path: str | None = None
        measured_durs: dict[str, float] | None = None
        if tts_mode == "cosyvoice3":
            t_res = synthesize_beats_cosyvoice_remote(
                lec_out.beats,
                out_dir=turn_dir / "audio",
                runtime_tmp_dir=tmp_dir / f"tts_{turn_idx}",
                base_dir=str(miyun_cfg.get("base_dir", "")),
                cosyvoice_python=str(miyun_cfg.get("cosyvoice_python", "")),
                model_dir=str(miyun_cfg.get("cosyvoice_model", "")),
                prompt_wav=str(miyun_cfg.get("teacher_prompt_wav", "")),
                gpu_index=gpu_index,
            )
            if t_res.get("ok"):
                audio_path = t_res["merged_wav"]
                measured_durs = t_res["beat_durations"]
                from smartcourse.runtime.timing_binder import bind_beat_timings
                lec_out.beats = bind_beat_timings(
                    lec_out.script_template,
                    diff.derived_d,
                    diff.regimes_r,
                    delta_r_keys=diff.delta_r_keys,
                    measured_durations=measured_durs,
                )
            else:
                fb_used = 1.0
        elif tts_mode == "local_say":
            t_res = synthesize_beats_local_say(lec_out.beats, turn_dir / "audio", tmp_dir / f"say_{turn_idx}")
            audio_path = t_res["merged_wav"]
            measured_durs = t_res["beat_durations"]
            fb_used = 1.0
            from smartcourse.runtime.timing_binder import bind_beat_timings
            lec_out.beats = bind_beat_timings(
                lec_out.script_template,
                diff.derived_d,
                diff.regimes_r,
                delta_r_keys=diff.delta_r_keys,
                measured_durations=measured_durs,
            )

        total_dur_s = round(lec_out.beats[-1].end_s, 3) if lec_out.beats else 4.0

        # Plan visual layout (with cross-turn stability)
        vis_plan = visual.plan_visual(
            mod,
            diff,
            bullets=lec_out.bullets,
            safe_zone_norm=theme.safe_zone_norm if theme else None,
            prev_boxes_norm=prev_boxes,
            prev_derived_d=prev_d,
            prev_theta=prev_theta,
            frame_height_px=out_h,
            generate_custom_manim=(use_live_llm and chosen_engine == "manim" and enable_manim),
        )
        prev_boxes = deepcopy(vis_plan.layout.boxes_norm)

        # Render visual frame(s) & optional MP4 at profile resolution (offline_hd = 1920x1080)
        key_beat = next((b for b in lec_out.beats if b.is_qualitative_flip), lec_out.beats[0] if lec_out.beats else None)
        display_sentence = key_beat.subtitle_text if key_beat is not None else lec_out.subtitle_text
        beat_dicts = [b.to_dict() for b in lec_out.beats]
        frame_png = turn_dir / "slide_final.png"
        clean_board_png = turn_dir / "slide_clean.png"
        render_visual_plan_png(vis_plan, lec_out.slide_title, clean_board_png, theme=theme, canvas_size=(out_w, out_h), subtitle_text="")
        render_visual_plan_png(vis_plan, lec_out.slide_title, frame_png, theme=theme, canvas_size=(out_w, out_h), subtitle_text=display_sentence)
        pre_gate = run_pre_render_gate(
            frame_png=frame_png,
            theme=theme,
            expect_subtitle=bool(display_sentence),
            student_prompt_text=(str(miyun_cfg.get("student_prompt_text", "")) if (enable_student_voice and tts_mode == "cosyvoice3") else None),
        )
        (turn_dir / "pre_render_gate.json").write_text(json.dumps(pre_gate.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        last_clean_board_png = clean_board_png
        rendered_frames = [str(frame_png)]
        rendered_video: str | None = None
        actual_engine = chosen_engine
        g_clips_out: list[dict[str, Any]] = []
        g_prompt_t, g_comp_t = 0, 0

        seg_rendered = False
        if chosen_engine == "vidu" and enable_vidu and audio_path:
            gclip = gesture.choreograph(gseg.seg_id, dec.focus_cell, target_dur_s=total_dur_s, role=dec.role)
            g_prompt_t += gclip.prompt_tokens
            g_comp_t += gclip.completion_tokens
            g_clips_out.append(gclip.to_dict())
            vidu_gate = run_pre_render_gate(
                frame_png=clean_board_png,
                theme=theme,
                expect_subtitle=False,
                gesture_phrases=gclip.action_phrases,
                gesture_dur_s=total_dur_s,
            )
            (turn_dir / "vidu_preflight_gate.json").write_text(json.dumps(vidu_gate.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
            if not vidu_gate.passed:
                vres = {"ok": False, "error": f"Pre-render gate blocked Vidu: {vidu_gate.violations}"}
            else:
                vres = render_vidu_clip(
                gesture_clip=gclip,
                wav_path=audio_path,
                board_png=clean_board_png,
                out_mp4=turn_dir / "vidu_avatar.mp4",
                worker_script=str(miyun_cfg.get("vidu_worker", "")),
                runtime_tmp_dir=tmp_dir / f"vidu_{turn_idx}",
                cache_dir=cache_dir,
                gpu_ids=gpu_index,
                req_id=turn_idx + 1,
                tv_power_on=(dec.role == "opening"),
            )
            if vres.get("ok"):
                v_post = run_vidu_post_gate(vres)
                (turn_dir / "vidu_post_gate.json").write_text(json.dumps(v_post.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
                rendered_video = vres["mp4_path"]
                video_segments.append(
                    {
                        "kind": "studio",
                        "mp4_path": rendered_video,
                        "wav_path": audio_path,
                        "tv_png": None,
                        "dur_s": total_dur_s,
                        "burn_subtitles": True,
                        "beat_timings": beat_dicts,
                    }
                )
                seg_rendered = True
            else:
                (turn_dir / "vidu_error.json").write_text(json.dumps(vres, ensure_ascii=False, indent=2), encoding="utf-8")
                fb_used = 1.0
                actual_engine = "pillow_stepwise"
        elif chosen_engine == "manim" and enable_manim:
            mres = render_manim_scene(
                vis_plan,
                slide_title=lec_out.slide_title,
                out_dir=turn_dir / "manim",
                runtime_tmp_dir=tmp_dir / f"manim_{turn_idx}",
                theme=theme,
                duration_s=max(2.0, total_dur_s),
                width=out_w,
                height=out_h,
                fps=int(sched_step["fps"] or container_fps),
                manim_python=str(miyun_cfg.get("manim_python", "")),
                render_video=True,
                rule_engine=rules,
                beat_timings=beat_dicts,
                prefer_progressive_scene=bool(beat_dicts),
            )
            if not (mres.get("ok") and mres.get("mp4_path")) and vis_plan.manim_code:
                det_plan = deepcopy(vis_plan)
                det_plan.manim_code = ""
                mres = render_manim_scene(
                    det_plan,
                    slide_title=lec_out.slide_title,
                    out_dir=turn_dir / "manim_det",
                    runtime_tmp_dir=tmp_dir / f"manim_det_{turn_idx}",
                    theme=theme,
                    duration_s=max(2.0, total_dur_s),
                    width=out_w,
                    height=out_h,
                    fps=int(sched_step["fps"] or container_fps),
                    manim_python=str(miyun_cfg.get("manim_python", "")),
                    render_video=True,
                    rule_engine=rules,
                    beat_timings=beat_dicts,
                    prefer_progressive_scene=True,
                )
            if mres.get("ok") and mres.get("mp4_path"):
                m_src = Path(mres["script_path"]).read_text(encoding="utf-8") if mres.get("script_path") and Path(mres["script_path"]).is_file() else ""
                m_gate = run_pre_render_gate(frame_png=mres.get("png_path"), theme=theme, expect_subtitle=False, manim_source=m_src)
                (turn_dir / "manim_post_gate.json").write_text(json.dumps(m_gate.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
                rendered_video = mres["mp4_path"]
                if mres.get("png_path"):
                    rendered_frames = [mres["png_path"]]
                    last_clean_board_png = Path(mres["png_path"])
                video_segments.append(
                    {
                        "kind": "slide",
                        "mp4_path": rendered_video,
                        "wav_path": audio_path,
                        "dur_s": total_dur_s,
                        "burn_subtitles": True,
                        "beat_timings": beat_dicts,
                    }
                )
                seg_rendered = True
            else:
                (turn_dir / "manim_error.json").write_text(json.dumps(mres, ensure_ascii=False, indent=2), encoding="utf-8")
                fb_used = 1.0
                actual_engine = "pillow_stepwise"

        if not seg_rendered:
            if actual_engine not in ("pillow_stepwise", "browser_html_css"):
                if actual_engine == "vidu" and not g_clips_out:
                    gclip = gesture.choreograph(gseg.seg_id, dec.focus_cell, target_dur_s=total_dur_s, role=dec.role)
                    g_prompt_t += gclip.prompt_tokens
                    g_comp_t += gclip.completion_tokens
                    g_clips_out.append(gclip.to_dict())
                actual_engine = "pillow_stepwise"
                fb_used = 1.0 if (chosen_engine in ("manim", "vidu") and (enable_manim or enable_vidu)) else fb_used
            if compose_mp4:
                frs, _ = render_stepwise_frames(
                    vis_plan,
                    lec_out.slide_title,
                    total_dur_s,
                    turn_dir / "step_final.png",
                    theme=theme,
                    canvas_size=(out_w, out_h),
                    container_fps=container_fps,
                    step_fps=step_fps,
                    subtitle_text=display_sentence,
                    beat_timings=beat_dicts,
                )
                video_segments.append({"kind": "slide", "frames_rgb": frs, "wav_path": audio_path, "dur_s": total_dur_s})

        # Ensure GestureEmbodimentAgent also emits metadata when avatar role is requested
        if dec.show_avatar == 1 and not g_clips_out:
            gclip = gesture.choreograph(gseg.seg_id, dec.focus_cell, target_dur_s=total_dur_s, role=dec.role)
            g_prompt_t += gclip.prompt_tokens
            g_comp_t += gclip.completion_tokens
            g_clips_out.append(gclip.to_dict())

        # Persist state snapshot in cache
        cache.put("turn_state", {"session": session_id, "turn": turn_idx, "theta": diff.theta_after}, {"d": diff.derived_d, "r": diff.regimes_r})

        cur_student = director.update_student_state(
            cur_student,
            concepts=[mod.domain],
            correct_obs=True if diff.delta_r_keys else None,
            turn_summary={"turn_idx": turn_idx, "action": dec.teaching_action, "delta_r_keys": diff.delta_r_keys},
        )
        wall_s = round(time.perf_counter() - t0, 4)

        art = TurnExecutionArtifact(
            session_id=session_id,
            turn_idx=turn_idx,
            question=q,
            student_state_before=stu_before,
            student_state_after=cur_student.to_dict(),
            teaching_action=dec.teaching_action,
            theta_before=diff.theta_before,
            theta_after=diff.theta_after,
            delta_theta=diff.delta_theta,
            derived_d=diff.derived_d,
            regimes_r=diff.regimes_r,
            delta_d_keys=diff.delta_d_keys,
            delta_r_keys=diff.delta_r_keys,
            subtitle_text=lec_out.subtitle_text,
            spoken_text=lec_out.spoken_text,
            beat_timings=beat_dicts,
            engine=actual_engine,  # type: ignore[arg-type]
            visual_bboxes=vis_plan.layout.boxes_norm,
            highlighted_elements=vis_plan.highlighted_elements,
            unchanged_elements=vis_plan.unchanged_elements,
            focus_cell=dec.focus_cell,
            gesture_clips=g_clips_out,
            rendered_frame_paths=rendered_frames,
            rendered_video_path=rendered_video,
            audio_path=audio_path,
            reference_slide_png=str(ref_slide_png) if ref_slide_png.is_file() else "",
            quiz_items=lec_out.quiz_items,
            metrics_runtime={
                "prompt_tokens": float(dec.prompt_tokens + lec_out.prompt_tokens + vis_plan.prompt_tokens + g_prompt_t),
                "completion_tokens": float(dec.completion_tokens + lec_out.completion_tokens + vis_plan.completion_tokens + g_comp_t),
                "wall_time_s": wall_s,
                "cache_hit_ratio": float(diff.cache_hit_ratio),
                "fallback_used": fb_used,
            },
        )
        artifacts.append(art)
        (turn_dir / "artifact.json").write_text(json.dumps(art.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        prev_d = diff.derived_d
        prev_theta = diff.theta_after

    html_path = export_interactive_html_deck(
        artifacts,
        sess_dir / "interactive_deck.html",
        title=f"SmartCourse 会话回放：{session_id}",
        theme_style=theme.native_style if theme else None,
    )

    final_mp4_info: dict[str, Any] | None = None
    if compose_mp4 and video_segments:
        import wave as _wave
        import numpy as _np

        intro_dur = 4.2
        intro_mp4 = render_intro_card_mp4(
            sess_dir / "intro_card.mp4",
            title=intro_title,
            subtitle=intro_subtitle,
            theme=theme,
            dur_s=intro_dur,
            resolution=(out_w, out_h),
            fps=container_fps,
        )
        intro_wav = tmp_dir / "intro_chime.wav"
        n_samp = int(round(intro_dur * 16000))
        t_c = _np.arange(n_samp, dtype=_np.float32) / 16000.0
        chime = (
            0.35 * _np.sin(2.0 * _np.pi * 261.63 * t_c)
            + 0.28 * _np.sin(2.0 * _np.pi * 329.63 * t_c)
            + 0.22 * _np.sin(2.0 * _np.pi * 392.00 * t_c)
        )
        env_c = _np.minimum(1.0, t_c / 0.8) * _np.minimum(1.0, (intro_dur - t_c) / 0.9) * _np.exp(-0.22 * t_c)
        s16 = _np.clip(chime * env_c * 0.055 * 32767.0, -32768, 32767).astype(_np.int16)
        with _wave.open(str(intro_wav), "wb") as _wf:
            _wf.setnchannels(1)
            _wf.setsampwidth(2)
            _wf.setframerate(16000)
            _wf.writeframes(s16.tobytes())
        outro_dur = 4.0
        if mod.domain == "neural_networks_optimization":
            outro_takeaways = ["步长决定下降稳定性", "|1-2η|<1 时趋向极小值", "下节预告：动量与自适应优化"]
        else:
            outro_takeaways = ["阈值划定激活分界线", "权重调节加权和大小", "下节预告：感知机与学习规则"]
        outro_mp4 = render_outro_card_mp4(
            sess_dir / "outro_card.mp4",
            course_title=intro_title,
            subtitle=intro_subtitle,
            takeaways=outro_takeaways,
            theme=theme,
            dur_s=outro_dur,
            resolution=(out_w, out_h),
            fps=container_fps,
        )
        outro_wav = synth_outro_chime_wav(tmp_dir / "outro_chime.wav", dur_s=outro_dur)
        all_segs = (
            [{"kind": "intro", "mp4_path": str(intro_mp4), "wav_path": str(intro_wav), "dur_s": intro_dur}]
            + video_segments
            + [{"kind": "outro", "mp4_path": str(outro_mp4), "wav_path": str(outro_wav), "dur_s": outro_dur}]
        )
        final_mp4_info = compose_lecture_mp4(
            all_segs,
            sess_dir / "final_lecture.mp4",
            tmp_dir / "compose",
            profile_path=prof_p,
            preset_name=default_preset,
            bg_hex=theme.native_style["bg"] if theme else "#D6DFE8",
            theme=theme,
        )

    summary = {
        "session_id": session_id,
        "agents": registry.names(),
        "turn_count": len(artifacts),
        "artifacts_dir": str(sess_dir),
        "interactive_html": str(html_path),
        "final_mp4": final_mp4_info,
        "fuzz_passed": fuzz_rep.passed,
        "cache_hits": cache.hits,
        "cache_misses": cache.misses,
    }
    (sess_dir / "session_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="smartcourse", description="SmartCourse offline 4-agent CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_th = sub.add_parser("extract-theme")
    p_th.add_argument("--pptx", required=True)
    p_th.add_argument("--out-dir", required=True)
    p_th.add_argument("--badge", default="5+")

    p_run = sub.add_parser("run-session", help="[DEPRECATED LEGACY] Old single-module session entry (requires --allow-legacy-session)")
    p_run.add_argument("--allow-legacy-session", action="store_true", help="Explicit opt-in required to invoke deprecated legacy run-session")
    p_run.add_argument("--session-id", default="ch4_demo")
    p_run.add_argument("--pptx", default="")
    p_run.add_argument("--theme-json", default="")
    p_run.add_argument("--ref-slide", default="")
    p_run.add_argument("--runtime-dir", default="")
    p_run.add_argument("--live-llm", action="store_true")
    p_run.add_argument("--tts", choices=["estimate", "local_say", "cosyvoice3"], default="estimate")
    p_run.add_argument("--manim", action="store_true")
    p_run.add_argument("--vidu", action="store_true")
    p_run.add_argument("--compose-mp4", action="store_true")
    p_run.add_argument("--student-voice", action="store_true")
    p_run.add_argument("--domain", choices=["neural_networks", "optimization"], default="neural_networks")
    p_run.add_argument("--full-deck", action="store_true", help="Interleave original multi-page PPTX slides with dynamic 4+/5+/7+/8+ turns")
    p_run.add_argument("--orig-slides-dir", default="")
    p_run.add_argument("--gpu", default="0")

    sub.add_parser("scheduler-oracle")
    sub.add_parser("verify-rules")
    p_gpu = sub.add_parser("check-gpu", help="Fail-closed single-GPU non-preemption and OOM admission check")
    p_gpu.add_argument("--gpu", default="0")
    p_gpu.add_argument("--workload", choices=["qwen4_strata", "cosyvoice3", "vidu_s3", "manim_cairo"], default="vidu_s3")
    p_gpu.add_argument("--clip-dur-s", type=float, default=16.0)
    p_gpu.add_argument("--co-resident", action="append", default=[])
    p_gpu.add_argument("--allow-gpu-switch", action="store_true")
    p_gpu.add_argument("--allow-shared-gpu", action="store_true")
    p_gpu.add_argument("--save-report", default="")

    p_course = sub.add_parser("run-course", help="Unified production 7-stage 4-agent pipeline for any arbitrary PPTX")
    p_course.add_argument("--session-id", required=True)
    p_course.add_argument("--pptx", required=True)
    p_course.add_argument("--runtime-dir", default="")
    p_course.add_argument("--existing-slides-dir", default="")
    p_course.add_argument("--user-questions-json", default="", help="Optional JSON mapping slide_num -> list[str]")
    p_course.add_argument("--config", default="", help="Optional path to default_config.json")
    p_course.add_argument("--profile", default="", help="Optional path to render_profile.json")
    p_course.add_argument("--studio-profile", default="", help="Optional path to studio/screen/avatar/voice profile JSON")
    p_course.add_argument("--live-llm", action="store_true")
    p_course.add_argument("--tts", choices=["estimate", "local_say", "cosyvoice3"], default="estimate")
    p_course.add_argument("--manim", action="store_true")
    p_course.add_argument("--vidu", action="store_true")
    p_course.add_argument("--compose-mp4", action="store_true")
    p_course.add_argument("--student-voice", action="store_true")
    p_course.add_argument("--require-real-asr", action="store_true")
    p_course.add_argument("--max-auto-inserts", type=int, default=3)
    p_course.add_argument("--gpu", default="0")
    p_course.add_argument("--student-level", choices=["novice", "intermediate", "advanced"], default="intermediate")
    p_course.add_argument("--student-responses", default="", help="Optional JSON file of active student quiz submissions & hints")
    p_course.add_argument("--resume", action="store_true", help="Explicitly resume an existing session directory")
    p_course.add_argument("--no-strict-fail-fast", action="store_true")
    p_course.add_argument("--no-question-bridge", action="store_true", help="Disable teacher transition bridge after student questions")
    p_course.add_argument("--allow-shared-gpu", action="store_true", help="Allow OOM-safe shared-VRAM execution when verified free VRAM exceeds peak+margin+buffer")
    p_course.add_argument("--reuse-compiled-course-from", default="", help="Optional verified prior session dir or compiled_course.json for the exact same PPTX")
    p_course.add_argument("--reuse-verified-avatar-from", default="", help="Optional verified prior session dir to reuse gate-passed non-insert Vidu avatar clips + paired audio")

    args = parser.parse_args(argv)
    if args.cmd == "extract-theme":
        th = extract_deck_theme(args.pptx, args.out_dir, badge_text=args.badge)
        print(json.dumps(th.to_dict(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "scheduler-oracle":
        segs = [
            GraphSegment("opening", 15.2, "opening", 0.5, 0.4),
            GraphSegment("t1", 22.0, "turn_reply", 1.8, 0.3, depends_on="opening"),
            GraphSegment("t2", 13.0, "causal_demo", 2.1, 0.25, queue_factor=1.3, depends_on="t1", preserve_canvas=True),
            GraphSegment("t3", 15.0, "causal_demo", 2.2, 0.35, queue_factor=1.3, depends_on="t2", preserve_canvas=True),
            GraphSegment("closing", 16.0, "summary", 0.8, 0.7),
        ]
        res = solve_offline_dag_dp(segs, profile_path=DEFAULT_SC_ROOT / "configs" / "render_profile.json")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "verify-rules":
        reng = RuleEngine()
        for rid in list(reng.rules.keys()):
            ok, errs = reng.promote_l3(rid)
            print(f"{rid}: ok={ok} errs={errs}")
        return 0
    if args.cmd == "check-gpu":
        from smartcourse.runtime.gpu_guard import GpuAdmissionError, admit_single_gpu_workload

        try:
            dec = admit_single_gpu_workload(
                requested_gpu=args.gpu,
                workload=args.workload,
                clip_dur_s=args.clip_dur_s,
                co_resident_workloads=list(args.co_resident or []),
                allow_gpu_switch=bool(args.allow_gpu_switch),
                allow_shared_gpu=bool(args.allow_shared_gpu),
                save_report_path=(args.save_report or None),
            )
            print(json.dumps(dec.to_dict(), ensure_ascii=False, indent=2))
            return 0
        except GpuAdmissionError as exc:
            payload = exc.decision.to_dict() if exc.decision else {"admitted": False, "message": str(exc)}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 2
    if args.cmd == "run-course":
        from smartcourse.pipeline_v2 import run_compiled_course_session

        uq_map: dict[int, list[str]] | None = None
        if args.user_questions_json:
            raw_uq = Path(args.user_questions_json)
            parsed_uq = json.loads(raw_uq.read_text(encoding="utf-8")) if raw_uq.is_file() else json.loads(args.user_questions_json)
            uq_map = {int(k): list(v) for k, v in parsed_uq.items()}
        res = run_compiled_course_session(
            session_id=args.session_id,
            pptx_path=args.pptx,
            runtime_dir=args.runtime_dir or (DEFAULT_SC_ROOT / ".runtime"),
            existing_slides_dir=args.existing_slides_dir or None,
            user_questions_by_slide=uq_map,
            config_path=args.config or None,
            profile_path=args.profile or None,
            studio_profile_path=args.studio_profile or None,
            use_live_llm=bool(args.live_llm),
            tts_mode=args.tts,
            enable_manim=bool(args.manim),
            enable_vidu=bool(args.vidu),
            compose_mp4=bool(args.compose_mp4),
            enable_student_voice=bool(args.student_voice or (args.compose_mp4 and args.tts == "cosyvoice3")),
            require_real_asr=bool(args.require_real_asr),
            strict_fail_fast=(not bool(args.no_strict_fail_fast)),
            max_auto_inserts=int(args.max_auto_inserts),
            gpu_index=args.gpu,
            student_level=args.student_level,
            student_responses_path=args.student_responses or None,
            resume_existing=bool(args.resume),
            enable_question_bridge=(not bool(args.no_question_bridge)),
            allow_shared_gpu=bool(args.allow_shared_gpu),
            reuse_compiled_course_from=args.reuse_compiled_course_from or None,
            reuse_verified_avatar_from=args.reuse_verified_avatar_from or None,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "run-session":
        if not bool(getattr(args, "allow_legacy_session", False)):
            raise SystemExit(
                "Error: 'run-session' is deprecated and disabled for official production tasks (P0-1). "
                "Use 'python -m smartcourse.cli run-course --session-id <id> --pptx <path>' instead, "
                "or pass --allow-legacy-session explicitly for historical comparison only."
            )
        if args.domain == "optimization":
            mod_sel = build_gradient_descent_module()
            qs = [
                "开场介绍本章梯度下降学习率示例",
                "什么是梯度下降中的学习率与收缩因子定义？",
                "老师，把学习率 η 从 0.15 提高到 0.75，为什么参数开始来回跳动？",
                "那再把学习率增大到 1.10 呢？会发散吗？",
                "请用表格对比当前各迭代步的参数与损失状态",
                "请总结本节学习率与下降稳定性的规律",
            ]
            i_title = "最优化方法  ·  梯度下降"
            i_sub = "学习率趋稳、震荡与发散动态演练"
            orig_map = None
        elif args.full_deck:
            mod_sel = build_mp_neuron_module()
            qs = [
                "开场介绍本章 M-P 神经元示例",
                "什么是生物神经元到 M-P 数学模型的映射定义？",
                "老师，把阈值降到 0.4 会怎样？",
                "那再把第二个权重降到 0.2 呢？",
                "请推导阈值与线性可分性的关系",
                "请用表格对比当前两组样本的真值表和 AND/OR 判定结果",
                "请总结本节参数变化规律",
            ]
            i_title = "第四章  神经网络基础"
            i_sub = "整章课件自动适配  ·  原页与动态答疑融合"
            orig_map = None
            if args.orig_slides_dir and Path(args.orig_slides_dir).is_dir():
                od = Path(args.orig_slides_dir)
                orig_map = {
                    1: str(od / "slide_04.png"),
                    2: str(od / "slide_05.png"),
                    4: str(od / "slide_07.png"),
                    5: str(od / "slide_08.png"),
                }
        else:
            mod_sel = build_mp_neuron_module()
            qs = [
                "开场介绍本章 M-P 神经元示例",
                "什么是 M-P 神经元的加权求和与阈值定义？",
                "老师，把阈值降到 0.4 会怎样？",
                "那再把第二个权重降到 0.2 呢？",
                "请用表格对比当前两组样本的真值表和判定结果",
                "请总结本节参数变化规律",
            ]
            i_title = "第四章  神经网络基础"
            i_sub = "M-P 神经元模型  ·  动态参数演示与智能答疑"
            orig_map = None
        res = run_offline_session(
            session_id=args.session_id,
            questions=qs,
            module=mod_sel,
            pptx_path=args.pptx or None,
            theme_json_path=args.theme_json or None,
            reference_slide_override=args.ref_slide or None,
            runtime_dir=args.runtime_dir or None,
            use_live_llm=bool(args.live_llm),
            tts_mode=args.tts,
            enable_manim=bool(args.manim),
            enable_vidu=bool(args.vidu),
            compose_mp4=bool(args.compose_mp4),
            enable_student_voice=bool(args.student_voice or (args.compose_mp4 and args.tts == "cosyvoice3")),
            gpu_index=args.gpu,
            intro_title=i_title,
            intro_subtitle=i_sub,
            orig_slides_map=orig_map,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
