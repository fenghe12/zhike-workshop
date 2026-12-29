"""Calibratable Offline Oracle DAG + DP global reference scheduler (offline_dag_dp).

Note: Explicitly marked as an Offline Oracle reference optimizer. It links intrinsic cognitive
load, extrinsic distraction penalty, and pedagogical utility to compute-graph complexity and
student mastery gap (1 - p_c).
"""
from __future__ import annotations

import json
import math
import time
from copy import deepcopy
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

MODES: dict[str, dict[str, Any]] = {
    "M0": {"label": "浏览器 0帧", "engine": "browser_html_css", "fps": 0, "avatar": 0, "gpu_rate": 0.00, "frame_rate": 0.0},
    "M1": {"label": "Pillow 12帧", "engine": "pillow_stepwise", "fps": 12, "avatar": 0, "gpu_rate": 0.12, "frame_rate": 5.4},
    "M2": {"label": "Manim 18帧", "engine": "manim", "fps": 18, "avatar": 0, "gpu_rate": 0.38, "frame_rate": 18.0},
    "M3": {"label": "Manim 24帧", "engine": "manim", "fps": 24, "avatar": 0, "gpu_rate": 0.52, "frame_rate": 24.0},
    "M4": {"label": "Vidu 18帧", "engine": "vidu", "fps": 18, "avatar": 1, "gpu_rate": 0.92, "frame_rate": 18.0},
    "M5": {"label": "Vidu 24帧", "engine": "vidu", "fps": 24, "avatar": 1, "gpu_rate": 1.22, "frame_rate": 24.0},
}


@dataclass
class SchedulerCalibration:
    b_step: float = 0.5
    b_max: float = 12.0
    b_min: float = 1.5
    l_step: float = 0.5
    l_max_state: float = 10.0
    l_soft_cap: float = 6.0
    l_decay: float = 0.55
    max_avatar_ratio: float = 0.35
    pauses_s: tuple[float, ...] = (0.0, 0.6, 1.2)
    graph_complexity_weight: float = 0.35
    mastery_gap_weight: float = 1.4
    alpha_gpu: float = 0.14
    beta_transition: float = 2.6
    gamma_load: float = 4.5
    delta_pause: float = 0.45
    presence_reanchor_weight: float = 3.2
    consec_avatar_penalty: float = 4.5

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_config(cls, cfg: dict[str, Any]) -> "SchedulerCalibration":
        sc = cfg.get("scheduler", cfg)
        return cls(
            b_step=float(sc.get("b_step", 0.5)),
            b_max=float(sc.get("b_max", 12.0)),
            b_min=float(sc.get("b_min", 1.5)),
            l_step=float(sc.get("l_step", 0.5)),
            l_max_state=float(sc.get("l_max_state", 10.0)),
            l_soft_cap=float(sc.get("l_soft_cap", 6.0)),
            l_decay=float(sc.get("l_decay", 0.55)),
            max_avatar_ratio=float(sc.get("max_avatar_ratio", 0.35)),
            pauses_s=tuple(float(x) for x in sc.get("pauses_s", (0.0, 0.6, 1.2))),
            graph_complexity_weight=float(sc.get("graph_complexity_weight", 0.35)),
            mastery_gap_weight=float(sc.get("mastery_gap_weight", 1.4)),
            alpha_gpu=float(sc.get("alpha_gpu", 0.14)),
            beta_transition=float(sc.get("beta_transition", 2.6)),
            gamma_load=float(sc.get("gamma_load", 4.5)),
            delta_pause=float(sc.get("delta_pause", 0.45)),
            presence_reanchor_weight=float(sc.get("presence_reanchor_weight", 3.2)),
            consec_avatar_penalty=float(sc.get("consec_avatar_penalty", 4.5)),
        )


def load_modes_from_profile(profile_path: Path | str) -> dict[str, dict[str, Any]]:
    modes = deepcopy(MODES)
    p = Path(profile_path)
    if not p.is_file():
        return modes
    prof = json.loads(p.read_text(encoding="utf-8"))
    presets = prof.get("presets", {})
    rt = presets.get("realtime_low_latency", {}).get("profiles", {})
    hd = presets.get("offline_hd", {}).get("profiles", {})
    if "stepwise" in rt:
        modes["M0"]["fps"] = int(rt["stepwise"].get("render_fps", modes["M0"]["fps"]))
        modes["M0"]["engine"] = str(rt["stepwise"].get("engine", modes["M0"]["engine"]))
    if "stepwise" in hd:
        modes["M1"]["fps"] = int(hd["stepwise"].get("render_fps", modes["M1"]["fps"]))
        modes["M1"]["engine"] = str(hd["stepwise"].get("engine", modes["M1"]["engine"]))
    if "math_glide" in rt:
        modes["M2"]["fps"] = int(rt["math_glide"].get("render_fps", modes["M2"]["fps"]))
    if "math_glide" in hd:
        modes["M3"]["fps"] = int(hd["math_glide"].get("render_fps", modes["M3"]["fps"]))
    if "avatar" in rt:
        modes["M4"]["fps"] = int(rt["avatar"].get("render_fps", modes["M4"]["fps"]))
    if "avatar" in hd:
        modes["M5"]["fps"] = int(hd["avatar"].get("render_fps", modes["M5"]["fps"]))
    return modes


@dataclass
class GraphSegment:
    seg_id: str
    dur_s: float
    role: str  # opening | turn_reply | causal_demo | reading | table | summary | section_bridge
    graph_complexity: float = 1.0  # number of active nodes/edges normalized
    student_mastery: float = 0.5   # p_{c_j} in [0, 1]; mastery gap = (1 - p_{c_j})
    queue_factor: float = 1.0
    depends_on: str | None = None
    preserve_canvas: bool = False
    preferred_slide_type: str | None = None
    director_pause_s: float | None = None
    director_show_avatar: int | None = None
    allowed_candidate_engines: tuple[str, ...] | None = None
    min_required_fps: int = 0
    needs_continuous_motion: bool = False


def _intrinsic_load(seg: GraphSegment, cal: SchedulerCalibration) -> float:
    base_map = {
        "opening": 1.3,
        "summary": 1.6,
        "section_bridge": 1.6,
        "reading": 2.0,
        "table": 2.4,
        "turn_reply": 2.3,
        "causal_demo": 2.8,
    }
    base = base_map.get(seg.role, 2.2)
    mastery_gap = max(0.0, min(1.0, 1.0 - float(seg.student_mastery)))
    return base + cal.graph_complexity_weight * max(0.0, seg.graph_complexity) + cal.mastery_gap_weight * mastery_gap * 0.65


def _distraction_load(seg: GraphSegment, m: str, modes: dict[str, dict[str, Any]]) -> float:
    av = modes[m]["avatar"]
    if av == 1 and seg.role in ("reading", "table"):
        return 2.6
    if av == 1 and seg.role == "causal_demo":
        return 1.8
    if av == 1 and seg.role == "section_bridge":
        return 0.5
    if av == 1:
        return 0.6
    return 0.2 if m == "M0" else 0.4


def _edu_utility(seg: GraphSegment, m: str, modes: dict[str, dict[str, Any]], cal: SchedulerCalibration) -> float:
    tbl = {
        "opening":        {"M0": 1.0, "M1": 5.2, "M2": 2.0, "M3": 2.4, "M4": 10.5, "M5": 12.2},
        "summary":        {"M0": 1.5, "M1": 5.4, "M2": 2.2, "M3": 2.6, "M4": 10.6, "M5": 12.0},
        "section_bridge": {"M0": 4.2, "M1": 6.4, "M2": 4.0, "M3": 4.5, "M4": 10.2, "M5": 11.4},
        "turn_reply":     {"M0": 2.0, "M1": 6.8, "M2": 6.4, "M3": 7.2, "M4": 9.4, "M5": 10.4},
        "causal_demo":    {"M0": 0.5, "M1": 1.5, "M2": 7.4, "M3": 9.6, "M4": 2.5, "M5": 3.0},
        "reading":        {"M0": 6.8, "M1": 7.8, "M2": 5.5, "M3": 5.8, "M4": 1.2, "M5": 1.0},
        "table":          {"M0": 7.0, "M1": 8.0, "M2": 5.5, "M3": 5.8, "M4": 1.0, "M5": 0.8},
    }
    base = tbl.get(seg.role, tbl["reading"]).get(m, 2.0)
    mastery_gap = max(0.0, min(1.0, 1.0 - float(seg.student_mastery)))
    # Higher mastery gap boosts value of continuous visual demonstration & stepwise scaffolding
    if seg.role == "causal_demo" and m in ("M2", "M3"):
        base += cal.mastery_gap_weight * mastery_gap * 1.1
    elif seg.role in ("reading", "table") and m in ("M0", "M1"):
        base += cal.mastery_gap_weight * mastery_gap * 0.6
    if seg.preferred_slide_type == "stepwise" and m in ("M0", "M1"):
        base += 2.6
    elif seg.preferred_slide_type == "math_glide" and m in ("M2", "M3"):
        base += 2.0
    if seg.director_show_avatar == 1 and modes[m]["avatar"] == 1:
        base += 1.6
    elif seg.director_show_avatar == 0 and modes[m]["avatar"] == 0:
        base += 0.4
    return base


def _allowed_modes(
    seg: GraphSegment,
    *,
    allow_browser_m0: bool = True,
    excluded_modes: dict[str, str] | None = None,
    modes: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    md = modes or MODES
    excl = set((excluded_modes or {}).keys())
    if seg.role == "causal_demo":
        base = ["M2", "M3"]
    elif seg.role in ("reading", "table"):
        base = ["M0", "M1"] if allow_browser_m0 else ["M1"]
    elif seg.role == "section_bridge":
        base = ["M0", "M1", "M4", "M5"] if allow_browser_m0 else ["M1", "M4", "M5"]
    elif seg.role == "opening":
        base = ["M1", "M4", "M5"]
    elif seg.role == "summary":
        base = ["M1", "M4", "M5"]
    elif seg.role == "turn_reply":
        if seg.preferred_slide_type == "conceptual_only":
            base = ["M1", "M4", "M5"]
        else:
            base = ["M1", "M2", "M3", "M4", "M5"] if seg.preferred_slide_type == "stepwise" else ["M2", "M3", "M4", "M5"]
    else:
        base = list(md.keys()) if allow_browser_m0 else [k for k in md if k != "M0"]

    # Exclude unsupported engine/FPS modes BEFORE scheduling (P0-5)
    cand = [m for m in base if m not in excl and m in md]
    # Respect CourseDirectorAgent candidate engine preferences & VisualCodeAgent minimum FPS (P0-4/P0-5)
    if seg.allowed_candidate_engines:
        eng_set = set(seg.allowed_candidate_engines)
        by_eng = [m for m in cand if md[m]["engine"] in eng_set]
        if by_eng:
            cand = by_eng
    if seg.min_required_fps > 0:
        by_fps = [m for m in cand if int(md[m]["fps"]) >= seg.min_required_fps]
        if by_fps:
            cand = by_fps
    if not cand:
        # Keep non-excluded fallback within available modes
        cand = [m for m in base if m not in excl and m in md] or [m for m in md if m not in excl and (allow_browser_m0 or m != "M0")]
    return cand


def load_calibrated_scheduler(
    calibrated_path: Path | str | None = None,
    profile_path: Path | str | None = None,
) -> tuple[SchedulerCalibration, dict[str, dict[str, Any]]]:
    """Load empirically calibrated SchedulerCalibration and GPU rates from configs/calibrated_scheduler.json."""
    modes = load_modes_from_profile(profile_path) if profile_path else deepcopy(MODES)
    cal = SchedulerCalibration()
    if calibrated_path and Path(calibrated_path).is_file():
        cfg = json.loads(Path(calibrated_path).read_text(encoding="utf-8"))
        cal = SchedulerCalibration.from_config(cfg)
        emp_rates = cfg.get("empirical_gpu_rates")
        if isinstance(emp_rates, dict):
            for mk, rv in emp_rates.items():
                if mk in modes and isinstance(rv, (int, float)):
                    modes[mk]["gpu_rate"] = float(rv)
    return cal, modes


def _gpu_cost(seg: GraphSegment, m: str, modes: dict[str, dict[str, Any]]) -> float:
    return round(seg.dur_s * float(modes[m]["gpu_rate"]) * seg.queue_factor, 2)


def simulate_trace(
    segs: list[GraphSegment],
    choices: list[tuple[str, float]],
    calibration: SchedulerCalibration | None = None,
    modes: dict[str, dict[str, Any]] | None = None,
    b0: float = 5.0,
    l0: float = 1.0,
) -> dict[str, Any]:
    cal = calibration or SchedulerCalibration()
    md = modes or MODES
    b = b0
    lv = l0
    steps: list[dict[str, Any]] = []
    tot_dur = sum(s.dur_s for s in segs)
    av_dur = 0.0
    tot_gpu = 0.0
    tot_frames = 0.0
    tot_pause = 0.0
    transitions = 0
    overload_cnt = 0
    min_b = b0
    max_l = l0
    prev_av: int | None = None

    for seg, (m, p) in zip(segs, choices):
        gc = _gpu_cost(seg, m, md)
        av = int(md[m]["avatar"])
        tr = 1 if (prev_av is not None and av != prev_av) else 0
        transitions += tr
        b_end = max(0.0, min(cal.b_max, b + seg.dur_s + p - gc))
        i_load = _intrinsic_load(seg, cal)
        lv = max(0.0, min(cal.l_max_state, cal.l_decay * lv + i_load + _distraction_load(seg, m, md) - p * 1.35))
        if lv > cal.l_soft_cap + 1e-6:
            overload_cnt += 1
        min_b = min(min_b, b_end)
        max_l = max(max_l, lv)
        if av:
            av_dur += seg.dur_s
        tot_gpu += gc
        tot_frames += seg.dur_s * float(md[m]["frame_rate"])
        tot_pause += p
        steps.append(
            {
                "seg_id": seg.seg_id,
                "role": seg.role,
                "mode": m,
                "mode_label": md[m]["label"],
                "engine": md[m]["engine"],
                "fps": md[m]["fps"],
                "show_avatar": av,
                "pause_s": p,
                "gpu_cost_s": gc,
                "intrinsic_load": round(i_load, 2),
                "buffer_out_s": round(b_end, 2),
                "cog_load_out": round(lv, 2),
                "transitioned": tr,
                "edu_util": round(_edu_utility(seg, m, md, cal), 2),
            }
        )
        b = b_end
        prev_av = av

    return {
        "planner_kind": "offline_oracle",
        "total_dur_s": round(tot_dur, 2),
        "avatar_ratio_pct": round(100.0 * av_dur / max(0.1, tot_dur), 1),
        "total_gpu_s": round(tot_gpu, 2),
        "server_frames": int(round(tot_frames)),
        "total_pause_s": round(tot_pause, 2),
        "studio_slide_transitions": transitions,
        "min_buffer_s": round(min_b, 2),
        "max_cog_load": round(max_l, 2),
        "overload_steps": overload_cnt,
        "causal_high_fps": all(x["fps"] >= 18 and x["show_avatar"] == 0 for x in steps if x["role"] == "causal_demo"),
        "reading_no_avatar": all(x["show_avatar"] == 0 for x in steps if x["role"] in ("reading", "table")),
        "steps": steps,
    }


def _solve_once(
    segs: list[GraphSegment],
    mu_avatar: float,
    cal: SchedulerCalibration,
    modes: dict[str, dict[str, Any]],
    b0: float,
    l0: float,
    *,
    allow_browser_m0: bool = True,
    offline_batch_mode: bool = False,
    excluded_modes: dict[str, str] | None = None,
) -> list[tuple[str, float]]:
    n_b = int(round(cal.b_max / cal.b_step)) + 1
    n_l = int(round(cal.l_max_state / cal.l_step)) + 1

    def b_bin(v: float) -> int:
        return max(0, min(n_b - 1, int(math.floor(max(0.0, min(cal.b_max, v)) / cal.b_step))))

    def l_bin(v: float) -> int:
        return max(0, min(n_l - 1, int(math.ceil(max(0.0, min(cal.l_max_state, v)) / cal.l_step))))

    # Duration-aware non-avatar tracking in 30-second buckets (0..6 -> 0..180s+, P1-7: not fixed page interval!)
    no_av_bucket_s = 30.0
    max_no_av_bin = 6

    def no_av_bin_next(prev_bin: int, dur_s: float, av: int) -> int:
        if av == 1:
            return 0
        est_sec = prev_bin * no_av_bucket_s + max(0.0, dur_s)
        return min(max_no_av_bin, int(round(est_sec / no_av_bucket_s)))

    inf = 1e18
    # DP state: (mode, buffer_bin, cog_load_bin, no_avatar_duration_bin)
    dp_prev: dict[tuple[str, int, int, int], float] = {("START", b_bin(b0), l_bin(l0), 0): 0.0}
    backptrs: list[dict[tuple[str, int, int, int], tuple[tuple[str, int, int, int], float]]] = []

    for seg in segs:
        am = _allowed_modes(seg, allow_browser_m0=allow_browser_m0, excluded_modes=excluded_modes, modes=modes)
        i_load = _intrinsic_load(seg, cal)

        def expand(hard_buf: bool) -> tuple[dict[tuple[str, int, int, int], float], dict[tuple[str, int, int, int], tuple[tuple[str, int, int, int], float]]]:
            cur: dict[tuple[str, int, int, int], float] = {}
            bp: dict[tuple[str, int, int, int], tuple[tuple[str, int, int, int], float]] = {}
            for (m_prev, bb_prev, lb_prev, st_prev), c_prev in dp_prev.items():
                b_prev = bb_prev * cal.b_step
                l_prev = lb_prev * cal.l_step
                av_prev = int(modes[m_prev]["avatar"]) if m_prev in modes else None
                for m in am:
                    if seg.preserve_canvas and m_prev in ("M2", "M3") and m not in ("M2", "M3"):
                        continue
                    gc = _gpu_cost(seg, m, modes)
                    av = int(modes[m]["avatar"])
                    tr_cost = cal.beta_transition if (av_prev is not None and av != av_prev) else 0.0
                    # Duration-aware social-presence dynamics: re-entering camera after >=45-60s continuous absence
                    # boosts engagement proportionally to elapsed off-camera duration (seconds, not fixed slide count);
                    # back-to-back avatar segments incur monotony penalty to prevent clumping.
                    reanchor_gain = cal.presence_reanchor_weight * min(st_prev, 4) * 0.85 if (av == 1 and st_prev >= 2) else 0.0
                    consec_pen = cal.consec_avatar_penalty if (av == 1 and av_prev == 1) else 0.0
                    st_next = no_av_bin_next(st_prev, seg.dur_s, av)
                    u_val = _edu_utility(seg, m, modes, cal) + reanchor_gain
                    for p in cal.pauses_s:
                        if offline_batch_mode:
                            b_next = b_prev
                            b_pen = 0.0
                        else:
                            b_raw = b_prev + seg.dur_s + p - gc
                            if hard_buf and b_raw < cal.b_min:
                                continue
                            b_pen = 0.0 if b_raw >= cal.b_min else 18.0 * (cal.b_min - b_raw) ** 2 + 12.0
                            b_next = max(0.0, min(cal.b_max, b_raw))
                        l_next = max(0.0, min(cal.l_max_state, cal.l_decay * l_prev + i_load + _distraction_load(seg, m, modes) - p * 1.35))
                        ov = max(0.0, l_next - cal.l_soft_cap)
                        l_pen = cal.gamma_load * (ov ** 2 + 0.8 * ov) if ov > 0 else 0.0
                        av_pen = mu_avatar * seg.dur_s if av else 0.0
                        p_ref = 0.35 * abs(p - seg.director_pause_s) if seg.director_pause_s is not None else 0.0
                        step_cost = -u_val + cal.alpha_gpu * gc + tr_cost + consec_pen + l_pen + b_pen + cal.delta_pause * p + p_ref + av_pen
                        key = (m, b_bin(b_next), l_bin(l_next), st_next)
                        nc = c_prev + step_cost
                        if nc < cur.get(key, inf):
                            cur[key] = nc
                            bp[key] = ((m_prev, bb_prev, lb_prev, st_prev), p)
            return cur, bp

        cur, bp = expand(not offline_batch_mode)
        if not cur:
            cur, bp = expand(False)
        dp_prev = cur
        backptrs.append(bp)

    end_state = min(dp_prev.keys(), key=lambda k: dp_prev[k])
    choices: list[tuple[str, float]] = []
    st = end_state
    for t in range(len(segs) - 1, -1, -1):
        prev_st, p = backptrs[t][st]
        choices.append((st[0], p))
        st = prev_st
    choices.reverse()
    return choices


def solve_offline_dag_dp(
    segs: list[GraphSegment],
    calibration: SchedulerCalibration | None = None,
    profile_path: Path | str | None = None,
    b0: float = 5.0,
    l0: float = 1.0,
    *,
    modes_override: dict[str, dict[str, Any]] | None = None,
    allow_browser_m0: bool = True,
    offline_batch_mode: bool = False,
    excluded_modes: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Solve offline global reference schedule with Lagrangian bisection over avatar ratio limit."""
    t0 = time.perf_counter()
    cal = calibration or SchedulerCalibration()
    modes = deepcopy(modes_override) if modes_override is not None else (load_modes_from_profile(profile_path) if profile_path else deepcopy(MODES))
    excl_map = dict(excluded_modes or {})
    if not allow_browser_m0 and "M0" not in excl_map:
        excl_map["M0"] = "offline_mp4_mode_requires_rendered_frames"
    max_pct = cal.max_avatar_ratio * 100.0

    ch0 = _solve_once(segs, 0.0, cal, modes, b0, l0, allow_browser_m0=allow_browser_m0, offline_batch_mode=offline_batch_mode, excluded_modes=excl_map)
    tr0 = simulate_trace(segs, ch0, cal, modes, b0, l0)
    best_trace = tr0
    best_mu = 0.0
    iters = 0

    if tr0["avatar_ratio_pct"] > max_pct + 1e-6:
        lo, hi = 0.0, 4.0
        best_trace = None  # type: ignore[assignment]
        for _ in range(12):
            iters += 1
            mid = (lo + hi) / 2.0
            ch = _solve_once(segs, mid, cal, modes, b0, l0, allow_browser_m0=allow_browser_m0, offline_batch_mode=offline_batch_mode, excluded_modes=excl_map)
            tr = simulate_trace(segs, ch, cal, modes, b0, l0)
            if tr["avatar_ratio_pct"] <= max_pct + 1e-6:
                best_trace = tr
                best_mu = mid
                hi = mid
            else:
                lo = mid
        if best_trace is None:
            ch_hi = _solve_once(segs, hi, cal, modes, b0, l0, allow_browser_m0=allow_browser_m0, offline_batch_mode=offline_batch_mode, excluded_modes=excl_map)
            best_trace = simulate_trace(segs, ch_hi, cal, modes, b0, l0)
            best_mu = hi

    # Compute continuous non-avatar gap in real seconds across scheduled trace
    max_no_av_s = 0.0
    cur_no_av_s = 0.0
    for seg_i, st_i in zip(segs, best_trace["steps"]):
        if int(st_i.get("show_avatar", 0)) == 1:
            cur_no_av_s = 0.0
        else:
            cur_no_av_s += float(seg_i.dur_s) + float(st_i.get("pause_s", 0.0))
            max_no_av_s = max(max_no_av_s, cur_no_av_s)
    best_trace["max_continuous_no_avatar_s"] = round(max_no_av_s, 2)
    best_trace["excluded_modes"] = excl_map
    best_trace["solve_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    best_trace["lagrangian_mu"] = round(best_mu, 3)
    best_trace["bisection_iters"] = iters
    best_trace["calibration"] = cal.to_dict()
    best_trace["offline_batch_mode"] = offline_batch_mode
    return best_trace
