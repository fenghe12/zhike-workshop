"""Data-driven parameter calibration for the offline DAG+DP global scheduler (Phase 4).

Automatically estimates rendering & interaction costs from real execution traces:
- Real per-turn audio duration and render wall-time from ``turn_*/artifact.json`` and
  ``final_lecture_timeline.json`` (never fabricating default durations).
- Real visual frame change (``pixel_mae``) from progressive slide keyframe metadata.
- Real classroom interaction latency and real-vs-simulated response filtering from
  ``interaction_log.jsonl`` (strictly excluding ``functional_check_simulation`` from real student counts).
- Explicit 4-tier observability separation for cognitive load, teaching utility, student mastery,
  avatar ratio (preserving hard 35% cap), and camera transition cost:
  ``observable_measurement``, ``proxy_estimate``, ``manual_prior``, and ``real_student_calibration``.
- Leave-one-course-out (LOCO) holdout validation across multi-course real session traces.
"""
from __future__ import annotations

import json
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from smartcourse.scheduler.offline_dag_dp import (
    MODES,
    GraphSegment,
    SchedulerCalibration,
    solve_offline_dag_dp,
)

CALIBRATION_VERSION = "3.0-observability-separated-loco"


def _mean(vals: list[float]) -> float | None:
    return (sum(vals) / len(vals)) if vals else None


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def _measure_turn_audio_dur_s(art: dict[str, Any]) -> float | None:
    """Read real measured turn audio duration from execution_trace or beat_timings."""
    et = art.get("execution_trace") or {}
    for k in ("final_turn_audio_dur_s", "measured_teacher_dur_s", "actual_rendered_dur_s"):
        v = et.get(k)
        if isinstance(v, (int, float)) and float(v) > 0.2:
            return float(v)
    beats = art.get("beat_timings") or []
    if beats and isinstance(beats, list):
        end_max = max((float(b.get("end_s", 0.0)) for b in beats if isinstance(b, dict)), default=0.0)
        if end_max > 0.2:
            return end_max
        sum_aud = sum(
            float(b.get("audio_dur_s", 0.0)) + float(b.get("pause_after_s", 0.0))
            for b in beats
            if isinstance(b, dict)
        )
        if sum_aud > 0.2:
            return sum_aud
    return None


def _compute_rates_from_engine_lists(
    by_engine: dict[str, list[float]],
) -> tuple[dict[str, float], dict[str, str]]:
    pil_m = _mean(by_engine.get("pillow_stepwise") or [])
    man_m = _mean(by_engine.get("manim") or [])
    vid_m = _mean(by_engine.get("vidu") or [])

    provenance: dict[str, str] = {"M0": "analytic_zero_server_render"}
    pil_r = pil_m if pil_m is not None else 0.14
    provenance["M1"] = (
        f"observable_measurement(n={len(by_engine.get('pillow_stepwise') or [])})"
        if pil_m is not None
        else "manual_prior(no_real_samples)"
    )
    man_r = man_m if man_m is not None else 0.52
    provenance["M3"] = (
        f"observable_measurement(n={len(by_engine.get('manim') or [])})"
        if man_m is not None
        else "manual_prior(no_real_samples)"
    )
    provenance["M2"] = f"proxy_18_over_24_from_M3({provenance['M3']})"
    vid_r = vid_m if vid_m is not None else 1.25
    provenance["M5"] = (
        f"observable_measurement(n={len(by_engine.get('vidu') or [])})"
        if vid_m is not None
        else "manual_prior(no_real_samples)"
    )
    provenance["M4"] = "excluded_unsupported_vidu_18fps"

    base_scale = max(0.35, min(6.0, man_r / 0.52))
    rates = {
        "M0": 0.0,
        "M1": round(_clamp(pil_r / max(0.5, base_scale), 0.06, 0.35), 3),
        "M2": round(_clamp((man_r * 0.75) / max(0.5, base_scale), 0.25, 0.75), 3),
        "M3": round(_clamp(man_r / max(0.5, base_scale), 0.35, 0.98), 3),
        "M4": round(_clamp((vid_r * 0.75) / max(0.5, base_scale), 0.70, 1.55), 3),
        "M5": round(_clamp(vid_r / max(0.5, base_scale), 0.90, 1.95), 3),
    }
    return rates, provenance


def _infer_discipline_group(session_name: str, session_path: str = "") -> str:
    """Group historical sessions into their canonical STEM discipline for cross-discipline holdout."""
    s = f"{session_name} {session_path}".lower()
    if any(k in s for k in ("nankai", "physics", "kinematics")):
        return "06_physics_nankai"
    if any(k in s for k in ("linalg", "linear_algebra", "matmul")):
        return "03_linear_algebra"
    if any(k in s for k in ("opt_gd", "opt_v", "opt_grad", "optimization", "optgd")):
        return "02_optimization"
    if any(k in s for k in ("bayes", "prob_", "probability", "yale")):
        return "04_probability_stats"
    if any(k in s for k in ("knapsack", "algo_", "algorithm")):
        return "05_algorithms"
    if any(k in s for k in ("su_ch4", "ch4_", "neural", "mp_neuron", "miyun_real", "miyun_e2e")):
        return "01_neural_networks"
    return f"other:{session_name}"


def extract_empirical_gpu_rates(
    session_dirs: list[Path],
) -> tuple[dict[str, float], dict[str, str], list[dict[str, Any]]]:
    """Measure real render-wall-seconds per lecture-second from completed session logs."""
    by_engine: dict[str, list[float]] = {"pillow_stepwise": [], "manim": [], "vidu": []}
    samples: list[dict[str, Any]] = []

    for sdir in session_dirs:
        if not sdir.is_dir():
            continue
        disc = _infer_discipline_group(sdir.name, str(sdir))
        for tf in sorted(sdir.glob("turn_*/artifact.json")):
            try:
                art = json.loads(tf.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            et = art.get("execution_trace") or {}
            engine = str(et.get("executed_engine") or art.get("engine") or "")
            if engine not in by_engine:
                continue
            dur_s = _measure_turn_audio_dur_s(art)
            if dur_s is None or dur_s <= 0.5:
                continue
            mr = art.get("metrics_runtime") or {}
            render_wall = et.get("render_wall_time_s")
            if isinstance(render_wall, (int, float)) and float(render_wall) > 0.01:
                wall_s = float(render_wall)
                metric_src = "render_wall_time_s"
            else:
                wt = float(mr.get("wall_time_s", 0.0))
                if wt <= 0.01 or wt > 600.0:
                    continue
                wall_s = wt
                metric_src = "turn_wall_time_s"
            ratio = wall_s / dur_s
            by_engine[engine].append(ratio)
            samples.append(
                {
                    "session": sdir.name,
                    "discipline": disc,
                    "session_path": str(sdir),
                    "turn_idx": int(art.get("turn_idx", 0)),
                    "role": str(art.get("scheduler_role") or art.get("teaching_action") or "reading"),
                    "engine": engine,
                    "show_avatar": int(et.get("show_avatar", 1 if engine == "vidu" else 0)),
                    "dur_s": round(dur_s, 3),
                    "wall_s": round(wall_s, 3),
                    "rate": round(ratio, 4),
                    "metric_source": metric_src,
                }
            )

    rates, provenance = _compute_rates_from_engine_lists(by_engine)
    return rates, provenance, samples


def extract_visual_change_and_timeline_telemetry(
    session_dirs: list[Path],
    progressive_meta_paths: list[Path] | None = None,
) -> dict[str, Any]:
    """Read real measured pixel change (MAE), actual avatar ratios, and studio transitions."""
    frame_maes: list[float] = []
    avatar_ratios: list[dict[str, Any]] = []
    transition_counts: list[int] = []

    meta_candidates: list[Path] = list(progressive_meta_paths or [])
    for sdir in session_dirs:
        if not sdir.is_dir():
            continue
        meta_candidates.extend(sorted(sdir.rglob("progressive_reveal_meta.json")))
        tl_p = sdir / "final_lecture_timeline.json"
        if tl_p.is_file():
            try:
                tl = json.loads(tl_p.read_text(encoding="utf-8"))
                segs = tl.get("segments") or tl.get("turns") or []
                tot_d = 0.0
                av_d = 0.0
                trans = 0
                prev_av: int | None = None
                for seg in segs:
                    if not isinstance(seg, dict):
                        continue
                    d = float(seg.get("duration_s") or seg.get("dur_s") or 0.0)
                    if d <= 0.0 and "end_s" in seg and "start_s" in seg:
                        d = max(0.0, float(seg["end_s"]) - float(seg["start_s"]))
                    if d <= 0.0:
                        continue
                    eng_s = str(seg.get("engine", "")).lower()
                    kind_s = str(seg.get("kind", "")).lower()
                    av = (
                        1
                        if (
                            int(seg.get("show_avatar", 0)) == 1
                            or eng_s == "vidu"
                            or "avatar" in kind_s
                            or kind_s in ("studio_opening", "studio_summary", "studio_turn")
                        )
                        else 0
                    )
                    tot_d += d
                    if av:
                        av_d += d
                    if prev_av is not None and av != prev_av:
                        trans += 1
                    prev_av = av
                # Honor authoritative top-level measured durations when recorded in timeline JSON
                if isinstance(tl.get("actual_video_dur_s"), (int, float)) and float(tl["actual_video_dur_s"]) > 1.0:
                    tot_d = float(tl["actual_video_dur_s"])
                if isinstance(tl.get("actual_studio_avatar_dur_s"), (int, float)):
                    av_d = float(tl["actual_studio_avatar_dur_s"])
                if tot_d > 1.0:
                    ratio_pct = (
                        float(tl["actual_avatar_ratio_pct"])
                        if isinstance(tl.get("actual_avatar_ratio_pct"), (int, float))
                        else (100.0 * av_d / tot_d)
                    )
                    avatar_ratios.append(
                        {
                            "session": sdir.name,
                            "discipline": _infer_discipline_group(sdir.name, str(sdir)),
                            "total_dur_s": round(tot_d, 2),
                            "avatar_dur_s": round(av_d, 2),
                            "avatar_ratio_pct": round(ratio_pct, 2),
                            "studio_slide_transitions": trans,
                        }
                    )
                    transition_counts.append(trans)
            except (OSError, json.JSONDecodeError, ValueError, TypeError):
                pass

    seen_meta: set[str] = set()
    for mp in meta_candidates:
        rp = str(mp.resolve()) if mp.exists() else str(mp)
        if rp in seen_meta or not mp.is_file():
            continue
        seen_meta.add(rp)
        try:
            md = json.loads(mp.read_text(encoding="utf-8"))
            for key in (
                "pixel_mae_start_to_mid",
                "pixel_mae_mid_to_end",
                "pixel_mae_start_to_end",
                "mae_start_to_mid",
                "mae_mid_to_end",
                "mae_start_to_end",
                "mean_frame_delta_mae",
            ):
                v = md.get(key)
                if isinstance(v, (int, float)) and float(v) >= 0.0:
                    frame_maes.append(float(v))
        except (OSError, json.JSONDecodeError, ValueError, TypeError):
            pass

    return {
        "frame_change_mae_samples": len(frame_maes),
        "mean_frame_change_mae": round(_mean(frame_maes), 4) if frame_maes else None,
        "measured_session_timelines": avatar_ratios,
        "mean_measured_avatar_ratio_pct": (
            round(_mean([x["avatar_ratio_pct"] for x in avatar_ratios]), 2) if avatar_ratios else None
        ),
        "mean_measured_transitions": round(_mean([float(x) for x in transition_counts]), 2) if transition_counts else None,
    }


def extract_interaction_log_telemetry(interaction_log_paths: list[Path] | None = None) -> dict[str, Any]:
    """Summarize measured browser interaction latencies and strictly separate real vs simulated quiz observations."""
    elapsed_by_type: dict[str, list[float]] = defaultdict(list)
    total_events = 0
    blocked_service_events = 0
    real_student_quiz_events = 0
    simulated_check_quiz_events = 0
    sources: list[str] = []

    for lp in interaction_log_paths or []:
        if not lp.is_file():
            continue
        sources.append(str(lp))
        for raw_line in lp.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            total_events += 1
            et = str(ev.get("event_type", "unknown"))
            ms = ev.get("elapsed_ms")
            if isinstance(ms, (int, float)):
                elapsed_by_type[et].append(float(ms))
            if et in ("free_text_question_blocked", "free_text_question_error"):
                blocked_service_events += 1
            if et == "quiz_submitted":
                src = str((ev.get("payload") or {}).get("observation_source", ""))
                if src == "real_student_submission":
                    real_student_quiz_events += 1
                else:
                    simulated_check_quiz_events += 1

    mean_ms_by_type = {k: round(_mean(v) or 0.0, 3) for k, v in sorted(elapsed_by_type.items())}
    return {
        "log_files": sources,
        "total_interaction_events": total_events,
        "mean_latency_ms_by_event": mean_ms_by_type,
        "blocked_service_events": blocked_service_events,
        "real_student_quiz_observations": real_student_quiz_events,
        "functional_check_simulated_quiz_observations": simulated_check_quiz_events,
    }


def _run_grouped_holdout(
    rate_samples: list[dict[str, Any]],
    calibration: SchedulerCalibration,
    *,
    group_key: str,
    method_name: str,
) -> dict[str, Any]:
    """Grouped leave-one-group-out validation separating pure render-time vs mixed turn-time."""
    by_group: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in rate_samples:
        by_group[str(s.get(group_key) or s["session"])].append(s)

    groups = sorted(by_group.keys())
    if len(groups) < 2:
        return {
            "status": "insufficient_groups",
            "method": method_name,
            "n_groups": len(groups),
            "folds": [],
            "overall_wall_time_mae_s": None,
            "overall_wall_time_mape_pct": None,
            "all_folds_respect_35pct_avatar_cap": None,
        }

    folds: list[dict[str, Any]] = []
    all_abs_errs: list[float] = []
    all_pct_errs: list[float] = []
    pure_render_abs: list[float] = []
    pure_render_pct: list[float] = []
    all_cap_ok = True

    for held_out in groups:
        # Fit separate engine rates by (metric_source, engine) so pure render_wall_time_s is never mixed with turn_wall_time_s
        train_by_src_eng: dict[tuple[str, str], list[float]] = defaultdict(list)
        train_by_eng: dict[str, list[float]] = {"pillow_stepwise": [], "manim": [], "vidu": []}
        for g_name, rows in by_group.items():
            if g_name == held_out:
                continue
            for r in rows:
                train_by_src_eng[(str(r["metric_source"]), str(r["engine"]))].append(float(r["rate"]))
                train_by_eng[str(r["engine"])].append(float(r["rate"]))

        defaults = {"pillow_stepwise": 0.14, "manim": 0.52, "vidu": 1.25}
        fold_abs: list[float] = []
        fold_pct: list[float] = []
        fold_render_abs: list[float] = []
        test_rows = by_group[held_out]
        for tr in test_rows:
            eng = str(tr["engine"])
            msrc = str(tr["metric_source"])
            matched_rates = train_by_src_eng.get((msrc, eng)) or train_by_eng.get(eng) or [defaults[eng]]
            # Use median for outlier robustness against GPU cold starts
            sr = sorted(matched_rates)
            med_rate = sr[len(sr) // 2]
            pred_wall = float(med_rate) * float(tr["dur_s"])
            actual_wall = float(tr["wall_s"])
            ae = abs(pred_wall - actual_wall)
            pe = 100.0 * ae / max(0.5, actual_wall)
            fold_abs.append(ae)
            fold_pct.append(pe)
            all_abs_errs.append(ae)
            all_pct_errs.append(pe)
            if msrc == "render_wall_time_s":
                fold_render_abs.append(ae)
                pure_render_abs.append(ae)
                pure_render_pct.append(pe)

        train_rates, _ = _compute_rates_from_engine_lists(train_by_eng)
        fold_modes = deepcopy(MODES)
        for m_id, rv in train_rates.items():
            fold_modes[m_id]["gpu_rate"] = rv
        # Build representative workload from the latest session in the held-out group (cap at 24 segments)
        segs: list[GraphSegment] = []
        for idx, tr in enumerate(test_rows[:24]):
            r_name = str(tr.get("role", "reading"))
            if r_name not in ("opening", "reading", "causal_demo", "table", "turn_reply", "summary"):
                r_name = "opening" if idx == 0 else ("summary" if idx == len(test_rows[:24]) - 1 else "reading")
            segs.append(
                GraphSegment(
                    seg_id=f"{held_out}_t{idx:02d}",
                    dur_s=max(4.0, min(40.0, float(tr["dur_s"]))),
                    role=r_name,
                    graph_complexity=1.8 if r_name in ("causal_demo", "turn_reply") else 1.2,
                    student_mastery=0.50,
                )
            )
        dp_res = solve_offline_dag_dp(
            segs,
            calibration=calibration,
            modes_override=fold_modes,
            excluded_modes={"M4": "vidu_generate_pipe_v4_fixed_24fps_no_fps_flag"},
        )
        cap_ok = float(dp_res["avatar_ratio_pct"]) <= calibration.max_avatar_ratio * 100.0 + 1e-6
        if not cap_ok:
            all_cap_ok = False
        folds.append(
            {
                "held_out_group": held_out,
                "train_groups_count": len(groups) - 1,
                "test_turns_count": len(test_rows),
                "wall_time_mae_s": round(_mean(fold_abs) or 0.0, 3),
                "wall_time_mape_pct": round(_mean(fold_pct) or 0.0, 2),
                "pure_render_mae_s": (round(_mean(fold_render_abs), 3) if fold_render_abs else None),
                "dp_avatar_ratio_pct": round(float(dp_res["avatar_ratio_pct"]), 2),
                "dp_respects_35pct_cap": cap_ok,
                "dp_overload_steps": int(dp_res["overload_steps"]),
            }
        )

    return {
        "status": "completed",
        "method": method_name,
        "n_groups": len(groups),
        "total_held_out_turns": len(all_abs_errs),
        "overall_wall_time_mae_s": round(_mean(all_abs_errs) or 0.0, 3),
        "overall_wall_time_mape_pct": round(_mean(all_pct_errs) or 0.0, 2),
        "pure_render_turns_count": len(pure_render_abs),
        "pure_render_wall_time_mae_s": (round(_mean(pure_render_abs), 3) if pure_render_abs else None),
        "pure_render_wall_time_mape_pct": (round(_mean(pure_render_pct), 2) if pure_render_pct else None),
        "all_folds_respect_35pct_avatar_cap": all_cap_ok,
        "folds": folds,
    }


def run_leave_one_course_out_holdout(
    rate_samples: list[dict[str, Any]],
    calibration: SchedulerCalibration,
) -> dict[str, Any]:
    """Leave-one-discipline-out (and per-session) validation over real multi-course turn runtime samples."""
    disc_res = _run_grouped_holdout(
        rate_samples,
        calibration,
        group_key="discipline",
        method_name="leave_one_discipline_out_holdout",
    )
    sess_res = _run_grouped_holdout(
        rate_samples,
        calibration,
        group_key="session",
        method_name="leave_one_session_out_holdout",
    )
    return {
        "status": disc_res["status"] if disc_res["status"] == "completed" else sess_res["status"],
        "leave_one_discipline_out": disc_res,
        "leave_one_session_out": sess_res,
        "all_folds_respect_35pct_avatar_cap": bool(
            (disc_res["all_folds_respect_35pct_avatar_cap"] in (True, None))
            and (sess_res["all_folds_respect_35pct_avatar_cap"] in (True, None))
        ),
    }


def fit_scheduler_calibration(
    eval_results_path: Path | str | None,
    session_dirs: list[Path | str] | None = None,
    *,
    progressive_meta_paths: list[Path | str] | None = None,
    interaction_log_paths: list[Path | str] | None = None,
) -> dict[str, Any]:
    """Fit ``SchedulerCalibration`` with explicit 4-tier observability separation and LOCO holdout."""
    data: dict[str, Any] = {}
    if eval_results_path and Path(eval_results_path).is_file():
        data = json.loads(Path(eval_results_path).read_text(encoding="utf-8"))
    summary_sys: dict[str, dict[str, Any]] = data.get("summary_by_system") or {}
    summary_ch: dict[str, dict[str, dict[str, Any]]] = data.get("summary_by_chapter") or {}
    per_turn: list[dict[str, Any]] = list(data.get("per_turn_scores") or data.get("turn_records") or [])

    full = summary_sys.get("smartcourse_full") or {}
    no_bkt = summary_sys.get("smartcourse_no_bkt_personalization") or summary_sys.get("ablation_no_bkt") or {}
    no_stab = summary_sys.get("smartcourse_no_stability_penalty") or summary_sys.get("ablation_no_stability") or {}
    c2v_tool = summary_sys.get("code2video_python_tool") or {}
    ecovid = summary_sys.get("ecovid_timing") or {}

    provenance: dict[str, str] = {
        "b_step": "manual_prior",
        "b_max": "manual_prior",
        "b_min": "manual_prior",
        "l_step": "manual_prior",
        "l_max_state": "manual_prior",
        "l_soft_cap": "manual_prior",
        "max_avatar_ratio": "manual_prior(preserved_hard_cap_0.35)",
        "pauses_s": "manual_prior",
        "delta_pause": "manual_prior",
        "presence_reanchor_weight": "manual_prior",
        "consec_avatar_penalty": "manual_prior",
        "edu_utility_role_table": "manual_prior",
    }

    s_paths = [Path(p) for p in (session_dirs or [])]
    emp_rates, rate_prov, rate_samples = extract_empirical_gpu_rates(s_paths)
    visual_tel = extract_visual_change_and_timeline_telemetry(
        s_paths,
        progressive_meta_paths=[Path(p) for p in (progressive_meta_paths or [])],
    )
    inter_tel = extract_interaction_log_telemetry([Path(p) for p in (interaction_log_paths or [])])

    # 1. mastery_gap_weight
    if "teachquiz_score" in full and "teachquiz_score" in no_bkt:
        tq_full = float(full["teachquiz_score"])
        tq_no_bkt = float(no_bkt["teachquiz_score"])
        tq_gain = max(0.04, tq_full - tq_no_bkt)
        mastery_gap_weight = round(_clamp(0.95 + 3.6 * tq_gain, 0.90, 2.40), 3)
        provenance["mastery_gap_weight"] = "proxy_estimate(eval_teachquiz_bkt_lift)"
    else:
        tq_full, tq_no_bkt, tq_gain = None, None, None
        mastery_gap_weight = 1.4
        provenance["mastery_gap_weight"] = "manual_prior(no_eval_teachquiz_available)"

    # 2. beta_transition (VCAF lift if available, else scaled gently by real progressive frame change MAE if present)
    if "vcaf_score" in full and "vcaf_score" in no_stab:
        vcaf_full = float(full["vcaf_score"])
        vcaf_no_stab = float(no_stab["vcaf_score"])
        vcaf_refs = [float(x["vcaf_score"]) for x in (c2v_tool, ecovid) if "vcaf_score" in x]
        vcaf_ref = min(vcaf_no_stab, _mean(vcaf_refs) or vcaf_no_stab)
        vcaf_gain = max(0.05, vcaf_full - vcaf_ref)
        beta_transition = round(_clamp(1.65 + 3.4 * vcaf_gain, 1.65, 4.00), 3)
        provenance["beta_transition"] = "proxy_estimate(eval_vcaf_continuity_lift)"
    elif visual_tel["mean_frame_change_mae"] is not None:
        vcaf_full, vcaf_no_stab, vcaf_ref, vcaf_gain = None, None, None, None
        mae_norm = min(1.0, float(visual_tel["mean_frame_change_mae"]) / 40.0)
        beta_transition = round(_clamp(2.2 + 0.8 * mae_norm, 2.0, 3.4), 3)
        provenance["beta_transition"] = (
            f"proxy_estimate(frame_change_mae_n={visual_tel['frame_change_mae_samples']})"
        )
    else:
        vcaf_full, vcaf_no_stab, vcaf_ref, vcaf_gain = None, None, None, None
        beta_transition = 2.6
        provenance["beta_transition"] = "manual_prior(no_vcaf_or_frame_mae)"

    # 3. graph_complexity_weight from real per_turn_scores wall_time_s
    ch_walls: list[float] = []
    for rec in per_turn:
        if rec.get("system_id") in ("smartcourse_full", None):
            wt = rec.get("wall_time_s")
            if wt is None and isinstance(rec.get("metrics_runtime"), dict):
                wt = rec["metrics_runtime"].get("wall_time_s")
            if isinstance(wt, (int, float)) and float(wt) > 0.0:
                ch_walls.append(float(wt))
    mean_wall = _mean(ch_walls)
    ch_cmnc_drops: list[float] = []
    for _ch_id, smap in sorted(summary_ch.items()):
        s_full = smap.get("smartcourse_full") or {}
        s_nodg = smap.get("smartcourse_no_dual_graph") or smap.get("ablation_no_dual_graph") or {}
        if "cmnc_score" in s_full and "cmnc_score" in s_nodg:
            ch_cmnc_drops.append(max(0.0, float(s_full["cmnc_score"]) - float(s_nodg["cmnc_score"])))
    mean_cmnc_drop = _mean(ch_cmnc_drops)
    if mean_wall is not None and mean_cmnc_drop is not None:
        graph_complexity_weight = round(_clamp(0.22 + 0.65 * mean_cmnc_drop + 0.025 * min(mean_wall, 12.0), 0.25, 0.85), 3)
        provenance["graph_complexity_weight"] = f"proxy_estimate(per_turn_scores_n={len(ch_walls)})"
    else:
        graph_complexity_weight = 0.35
        provenance["graph_complexity_weight"] = "manual_prior(no_eval_per_turn_scores)"

    emp_modes = deepcopy(MODES)
    for m_id, rate in emp_rates.items():
        emp_modes[m_id]["gpu_rate"] = rate

    val_workload = [
        GraphSegment("opening", 12.0, "opening", graph_complexity=1.0, student_mastery=0.50),
        GraphSegment("ch1_mp_step", 14.0, "reading", graph_complexity=1.4, student_mastery=0.50, preferred_slide_type="stepwise"),
        GraphSegment("ch1_mp_theta", 15.0, "causal_demo", graph_complexity=2.1, student_mastery=0.50, preferred_slide_type="math_glide"),
        GraphSegment("ch2_gd_osc", 15.0, "causal_demo", graph_complexity=2.4, student_mastery=0.50, preserve_canvas=True, preferred_slide_type="math_glide"),
        GraphSegment("ch3_dp_tbl", 13.0, "table", graph_complexity=2.2, student_mastery=0.50, preferred_slide_type="stepwise"),
        GraphSegment("ch4_bayes_turn", 14.0, "turn_reply", graph_complexity=2.0, student_mastery=0.50, preferred_slide_type="math_glide"),
        GraphSegment("ch5_linalg_turn", 14.0, "causal_demo", graph_complexity=2.5, student_mastery=0.50, preferred_slide_type="math_glide"),
        GraphSegment("closing", 11.0, "summary", graph_complexity=1.0, student_mastery=0.50),
    ]

    best_score = -1e18
    best_cal = SchedulerCalibration(
        graph_complexity_weight=graph_complexity_weight,
        mastery_gap_weight=mastery_gap_weight,
        beta_transition=beta_transition,
        max_avatar_ratio=0.35,
    )
    best_trace: dict[str, Any] = {}
    for alpha_cand in (0.10, 0.14, 0.18, 0.24, 0.30):
        for gamma_cand in (4.0, 5.0, 6.0):
            for l_decay_cand in (0.50, 0.55, 0.60):
                cal = SchedulerCalibration(
                    l_decay=l_decay_cand,
                    graph_complexity_weight=graph_complexity_weight,
                    mastery_gap_weight=mastery_gap_weight,
                    alpha_gpu=alpha_cand,
                    beta_transition=beta_transition,
                    gamma_load=gamma_cand,
                    max_avatar_ratio=0.35,
                )
                tr = solve_offline_dag_dp(
                    val_workload,
                    calibration=cal,
                    modes_override=emp_modes,
                    excluded_modes={"M4": "vidu_generate_pipe_v4_fixed_24fps_no_fps_flag"},
                )
                tot_u = sum(float(s["edu_util"]) for s in tr["steps"])
                feasible = (
                    tr["min_buffer_s"] >= cal.b_min - 1e-6
                    and tr["overload_steps"] == 0
                    and tr["avatar_ratio_pct"] <= cal.max_avatar_ratio * 100.0 + 1e-6
                    and tr["causal_high_fps"]
                    and tr["reading_no_avatar"]
                )
                score = (
                    tot_u
                    - 0.22 * float(tr["total_gpu_s"])
                    - 1.8 * int(tr["studio_slide_transitions"])
                    - (0.0 if feasible else 500.0)
                )
                if score > best_score:
                    best_score = score
                    best_cal = cal
                    best_trace = tr

    provenance["alpha_gpu"] = "proxy_grid_search_on_measured_rates"
    provenance["gamma_load"] = "proxy_grid_search_on_measured_rates"
    provenance["l_decay"] = "proxy_grid_search_on_measured_rates"

    loco_holdout = run_leave_one_course_out_holdout(rate_samples, best_cal)

    real_student_uncalibrated = {
        "status": "uncalibrated_no_real_student_data",
        "n_real_students": 0,
        "real_student_quiz_observations": inter_tel["real_student_quiz_observations"],
        "functional_check_simulated_observations_excluded": inter_tel["functional_check_simulated_quiz_observations"],
        "note": "No human student study performed; real-student calibration stays explicitly uncalibrated.",
    }

    observability_tiers = {
        "cognitive_load": {
            "observable_measurement": {
                "mean_frame_change_mae": visual_tel["mean_frame_change_mae"],
                "frame_change_mae_samples": visual_tel["frame_change_mae_samples"],
                "empirical_turn_count": len(rate_samples),
            },
            "proxy_estimate": {
                "graph_complexity_weight": best_cal.graph_complexity_weight,
                "source": provenance["graph_complexity_weight"],
            },
            "manual_prior": {
                "l_decay": best_cal.l_decay,
                "l_soft_cap": best_cal.l_soft_cap,
                "l_max_state": best_cal.l_max_state,
                "pauses_s": list(best_cal.pauses_s),
                "delta_pause": float(best_cal.delta_pause),
            },
            "real_student_calibration": dict(real_student_uncalibrated),
        },
        "teaching_utility": {
            "observable_measurement": {
                "real_student_quiz_observations": inter_tel["real_student_quiz_observations"],
                "empirical_session_turn_samples": len(rate_samples),
            },
            "proxy_estimate": {
                "teachquiz_bkt_lift": round(tq_gain, 4) if tq_gain is not None else None,
                "mean_dual_graph_cmnc_lift": round(mean_cmnc_drop, 4) if mean_cmnc_drop is not None else None,
            },
            "manual_prior": {
                "edu_utility_role_table": "manual_prior",
                "alpha_gpu": best_cal.alpha_gpu,
                "gamma_load": best_cal.gamma_load,
            },
            "real_student_calibration": dict(real_student_uncalibrated),
        },
        "student_mastery": {
            "observable_measurement": {
                "real_student_quiz_observations": inter_tel["real_student_quiz_observations"],
                "functional_check_simulated_observations_excluded": inter_tel["functional_check_simulated_quiz_observations"],
                "unobserved_policy": "strict_unknown_until_active_submission",
            },
            "proxy_estimate": {
                "scheduler_unobserved_neutral_prior": 0.50,
                "mastery_gap_weight": best_cal.mastery_gap_weight,
                "source": provenance["mastery_gap_weight"],
            },
            "manual_prior": {
                "mastery_gap_weight_default": 1.4,
            },
            "real_student_calibration": dict(real_student_uncalibrated),
        },
        "avatar_ratio": {
            "observable_measurement": {
                "measured_session_timelines": visual_tel["measured_session_timelines"],
                "mean_measured_avatar_ratio_pct": visual_tel["mean_measured_avatar_ratio_pct"],
                "empirical_gpu_rates": emp_rates,
                "empirical_gpu_rate_provenance": rate_prov,
            },
            "proxy_estimate": {
                "dp_selected_workload_avatar_ratio_pct": round(float(best_trace.get("avatar_ratio_pct", 0.0)), 2),
                "selection_mechanism": "teaching_state_and_empirical_render_cost_dp",
            },
            "manual_prior": {
                "max_avatar_ratio_hard_cap": 0.35,
                "presence_reanchor_weight": best_cal.presence_reanchor_weight,
                "consec_avatar_penalty": best_cal.consec_avatar_penalty,
            },
            "real_student_calibration": dict(real_student_uncalibrated),
        },
        "camera_transition_cost": {
            "observable_measurement": {
                "mean_measured_transitions": visual_tel["mean_measured_transitions"],
                "mean_frame_change_mae": visual_tel["mean_frame_change_mae"],
                "interaction_latency_ms_by_event": inter_tel["mean_latency_ms_by_event"],
            },
            "proxy_estimate": {
                "beta_transition": best_cal.beta_transition,
                "source": provenance["beta_transition"],
            },
            "manual_prior": {
                "beta_transition_default": 2.6,
            },
            "real_student_calibration": dict(real_student_uncalibrated),
        },
    }

    return {
        "version": CALIBRATION_VERSION,
        "fitted_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_sources": {
            "eval_results_path": str(eval_results_path) if eval_results_path else None,
            "session_dirs": [str(p) for p in s_paths],
            "progressive_meta_paths": [str(p) for p in (progressive_meta_paths or [])],
            "interaction_log_paths": inter_tel["log_files"],
        },
        "sample_counts": {
            "empirical_session_turns": len(rate_samples),
            "unique_sessions_with_turn_traces": len({s["session"] for s in rate_samples}),
            "measured_timelines": len(visual_tel["measured_session_timelines"]),
            "frame_change_mae_samples": visual_tel["frame_change_mae_samples"],
            "interaction_log_events": inter_tel["total_interaction_events"],
            "real_student_quiz_observations": inter_tel["real_student_quiz_observations"],
            "functional_check_simulated_observations": inter_tel["functional_check_simulated_quiz_observations"],
            "per_turn_eval_wall_samples": len(ch_walls),
        },
        "observability_tiers": observability_tiers,
        "leave_one_course_out_holdout": loco_holdout,
        "empirical_gpu_rates": emp_rates,
        "empirical_gpu_rate_provenance": rate_prov,
        "visual_and_timeline_telemetry": visual_tel,
        "interaction_log_telemetry": inter_tel,
        "parameter_provenance": provenance,
        "scheduler": best_cal.to_dict(),
    }


def save_calibrated_scheduler(
    eval_results_path: Path | str | None,
    out_path: Path | str,
    session_dirs: list[Path | str] | None = None,
    *,
    progressive_meta_paths: list[Path | str] | None = None,
    interaction_log_paths: list[Path | str] | None = None,
) -> dict[str, Any]:
    """Fit and persist ``calibrated_scheduler.json``."""
    payload = fit_scheduler_calibration(
        eval_results_path,
        session_dirs=session_dirs,
        progressive_meta_paths=progressive_meta_paths,
        interaction_log_paths=interaction_log_paths,
    )
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload
