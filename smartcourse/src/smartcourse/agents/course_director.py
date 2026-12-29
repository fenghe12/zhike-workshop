"""CourseDirectorAgent: 9 Slide2Lecture actions, BKT student state, and counterexample search."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from typing import Any

from smartcourse.agents.base import BaseAgent, LLMClient, extract_json_object
from smartcourse.agents.prompts import SYS_COURSE_DIRECTOR
from smartcourse.contracts.dual_graph import CounterexampleResult, DualGraphKernel
from smartcourse.schemas.models import TEACHING_ACTIONS, StudentState


def bkt_update(
    prior: float,
    correct: bool,
    p_learn: float = 0.18,
    p_slip: float = 0.10,
    p_guess: float = 0.20,
) -> float:
    """Standard Bayesian Knowledge Tracing update keeping mastery strictly in [0.0, 1.0]."""
    p_prev = max(0.0, min(1.0, float(prior)))
    if correct:
        num = p_prev * (1.0 - p_slip)
        den = num + (1.0 - p_prev) * p_guess
    else:
        num = p_prev * p_slip
        den = num + (1.0 - p_prev) * (1.0 - p_guess)
    post = num / max(den, 1e-9)
    updated = post + (1.0 - post) * p_learn
    return round(max(0.0, min(1.0, updated)), 4)


@dataclass
class DirectorDecision:
    teaching_action: str
    delta_theta: dict[str, Any]
    focus_cell: str
    slide_type: str  # static | stepwise | math_glide
    role: str        # opening | turn_reply | causal_demo | reading | table | summary
    show_avatar: int
    pause_s: float
    reason: str
    target_concepts: list[str] = field(default_factory=list)
    counterexample: dict[str, Any] | None = None
    composite_interventions: list[dict[str, Any]] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    wall_time_s: float = 0.0
    fallback_used: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _infer_action_and_patch(
    question: str,
    kernel: DualGraphKernel,
    student_state: StudentState,
) -> tuple[str, dict[str, Any], str, str, str, int, float, str]:
    q = question.strip()
    cur_theta = kernel.current_theta
    schema = kernel.module.params_schema

    if any(k in q for k in ("开场", "介绍本章", "开始上课")):
        return ("opening", {}, "C3", "static", "opening", 1, 0.6, "开场引导进入主题")
    if any(k in q for k in ("总结", "小结", "结课", "回顾")):
        return ("summary", {}, "D4", "static", "summary", 1, 0.8, "总结本节参数变化规律")

    # Parse explicit numeric parameter modifications BEFORE generic keyword intents
    patch: dict[str, Any] = {}
    if "theta" in schema:
        m_th = re.search(
            r"(?:阈值|theta|θ)(?:[^0-9\-]{0,12}?(?:降到|降至|提高到|调到|调至|改为|设为|变成|取|=|为)\s*|\s+)(-?\d+(?:\.\d+)?)",
            q,
            flags=re.IGNORECASE,
        )
        if m_th:
            patch["theta"] = float(m_th.group(1))
    if "w" in schema and isinstance(cur_theta.get("w"), list):
        w_cur = list(cur_theta["w"])
        m_vec = re.search(r"w\s*=\s*\[\s*([^\]]+)\]", q, flags=re.IGNORECASE)
        if m_vec:
            vals = [float(x.strip()) for x in m_vec.group(1).split(",") if x.strip()]
            if len(vals) == len(w_cur):
                patch["w"] = vals
        else:
            m_wi = re.search(
                r"(?:w([1-3])|第([一二三1-3])个?权重)(?:[^0-9\-]{0,12}?(?:降到|降至|提高到|调到|调至|改为|设为|变成|取|=|为)\s*|\s+)(-?\d+(?:\.\d+)?)",
                q,
                flags=re.IGNORECASE,
            )
            if m_wi:
                zh_idx = {"一": 1, "二": 2, "三": 3}
                raw_i = m_wi.group(1) or m_wi.group(2)
                idx = (int(raw_i) if raw_i.isdigit() else zh_idx[raw_i]) - 1
                if 0 <= idx < len(w_cur):
                    w_cur[idx] = float(m_wi.group(3))
                    patch["w"] = w_cur
            elif "全零" in q or "全为0" in q or "都是0" in q:
                patch["w"] = [0.0] * len(w_cur)
    if "lr" in schema:
        m_lr = re.search(
            r"(?:学习率|步长|eta|η|lr)(?:.{0,20}?(?:提高到|增大到|调到|调至|调回|降到|降至|改为|设为|变成|取|=|为)\s*|\s+)(-?\d+(?:\.\d+)?)",
            q,
            flags=re.IGNORECASE,
        )
        if m_lr:
            patch["lr"] = float(m_lr.group(1))
    for k, spec in schema.items():
        if k in ("w", "theta", "lr") or patch.get(k) is not None:
            continue
        if spec.get("type") in ("float", "int") and k in q:
            m_k = re.search(
                rf"{re.escape(k)}(?:[^0-9\-]{{0,12}}?(?:提高到|降到|调到|改为|设为|变成|取|=|为)\s*|\s+)(-?\d+(?:\.\d+)?)",
                q,
            )
            if m_k:
                val = float(m_k.group(1))
                patch[k] = int(val) if spec.get("type") == "int" else val

    if patch:
        focus = "C2" if "w" in patch else ("C5" if ("theta" in patch or "lr" in patch) else "C4")
        return ("modify_parameter", patch, focus, "math_glide", "causal_demo", 0, 1.1, "单参数变化演示因果影响")

    # Check explicit counterexample intent (only when user did not supply explicit numeric value)
    if any(k in q for k in ("反例", "翻转", "怎样变", "怎么变", "临界", "最小改动")):
        return (
            "show_counterexample",
            {},
            "C5",
            "math_glide",
            "causal_demo",
            0,
            1.2,
            "搜索最小扰动反例触发定性翻转",
        )
    if any(k in q for k in ("定义", "什么是", "映射", "生物神经元")):
        return ("define_concept", {}, "B2", "stepwise", "reading", 0, 0.7, "概念要点逐行说明")
    if any(k in q for k in ("真值表", "表格", "AND", "OR", "与门", "或门", "对比")):
        return ("compare_results", {}, "C3", "stepwise", "table", 0, 0.8, "表格逐行对比结果")
    if any(k in q for k in ("推导", "公式", "为什么")):
        return ("derive_formula", {}, "C3", "stepwise", "reading", 0, 0.8, "分步公式推导")
    if any(k in q for k in ("测验", "检查", "考一考", "练习")):
        return ("check_understanding", {}, "C4", "stepwise", "reading", 0, 0.8, "检验当前理解程度")
    if any(k in q for k in ("预测", "猜")):
        return ("guide_prediction", {}, "C5", "stepwise", "turn_reply", 0, 0.9, "引导学生先做预测")
    if any(k in q for k in ("继续", "回到主线")):
        return ("resume_lecture", {}, "C3", "stepwise", "reading", 0, 0.6, "回到原课件主线")

    if student_state.math_level == "novice":
        return ("guide_prediction", {}, "C3", "stepwise", "turn_reply", 0, 0.9, "面向初学者先引导直觉预测")
    return ("ask_question", {}, "C3", "stepwise", "turn_reply", 0, 0.8, "围绕当前概念发起提问互动")


class CourseDirectorAgent(BaseAgent):
    name = "CourseDirectorAgent"
    system_prompt = SYS_COURSE_DIRECTOR

    def __init__(self, llm: LLMClient | None = None, bkt_params: dict[str, float] | None = None) -> None:
        super().__init__(llm=llm)
        self.bkt_params = bkt_params or {"p_learn": 0.18, "p_slip": 0.10, "p_guess": 0.20}

    def update_student_state(
        self,
        state: StudentState,
        concepts: list[str],
        correct_obs: bool | None = None,
        misconception: str | None = None,
        turn_summary: dict[str, Any] | None = None,
        *,
        hints_used: int = 0,
        observation_source: str = "real_student_submission",
        kernel: DualGraphKernel | None = None,
    ) -> StudentState:
        """Update per-concept mastery strictly from active quiz responses and hint counts.

        When ``correct_obs is None``, unobserved concepts remain strictly ``status="unknown"``
        with ``mastery_score=None`` (never fabricating an observed mastery score).
        """
        nxt = StudentState.from_dict(state.to_dict())
        obs_src = (
            observation_source
            if observation_source in ("real_student_submission", "functional_check_simulation")
            else "real_student_submission"
        )
        for c in concepts:
            entry = nxt.concept_observations.setdefault(
                c,
                {
                    "concept_id": c,
                    "status": "unknown",
                    "mastery_score": None,
                    "attempts": 0,
                    "correct_count": 0,
                    "hints_used": 0,
                    "misconceptions": [],
                    "observation_source": "unobserved_no_student_response",
                    "recommended_difficulty": nxt.math_level,
                    "recommended_scaffolding": "standard",
                    "recommended_counterexample": None,
                },
            )
            if hints_used > 0:
                entry["hints_used"] = int(entry.get("hints_used", 0)) + int(hints_used)
            if correct_obs is not None:
                prior = (
                    float(entry["mastery_score"])
                    if entry.get("mastery_score") is not None
                    else float(nxt.mastery.get(c, 0.50))
                )
                post = bkt_update(
                    prior,
                    bool(correct_obs),
                    p_learn=self.bkt_params["p_learn"],
                    p_slip=self.bkt_params["p_slip"],
                    p_guess=self.bkt_params["p_guess"],
                )
                tot_hints = int(entry.get("hints_used", 0))
                hint_adj = 0.04 * min(tot_hints, 2)
                new_m = round(max(0.05, min(0.98, post - hint_adj)), 4)
                entry["attempts"] = int(entry.get("attempts", 0)) + 1
                if correct_obs:
                    entry["correct_count"] = int(entry.get("correct_count", 0)) + 1
                entry["mastery_score"] = new_m
                entry["status"] = (
                    "mastered" if new_m >= 0.78 else ("developing" if new_m >= 0.45 else "needs_remediation")
                )
                entry["observation_source"] = obs_src
                if misconception and misconception not in entry["misconceptions"]:
                    entry["misconceptions"].append(misconception)
                if new_m < 0.45:
                    entry["recommended_difficulty"] = "novice"
                    entry["recommended_scaffolding"] = "step_by_step_with_counterexample"
                    if kernel is not None:
                        try:
                            cf = kernel.search_minimal_counterexample()
                            entry["recommended_counterexample"] = (
                                {"delta_theta": cf.delta_theta, "flipped_predicates": cf.flipped_predicates}
                                if cf.found
                                else None
                            )
                        except Exception:
                            entry["recommended_counterexample"] = None
                elif new_m >= 0.78:
                    entry["recommended_difficulty"] = "advanced"
                    entry["recommended_scaffolding"] = "concise_transfer_challenge"
                    entry["recommended_counterexample"] = None
                else:
                    entry["recommended_difficulty"] = "intermediate"
                    entry["recommended_scaffolding"] = "standard"
                    entry["recommended_counterexample"] = None
                nxt.mastery[c] = new_m
                nxt.math_level = entry["recommended_difficulty"]  # type: ignore[assignment]
        if misconception and misconception not in nxt.misconceptions:
            nxt.misconceptions.append(misconception)
        if turn_summary:
            nxt.history_turns.append(deepcopy(turn_summary))
        return nxt

    def plan_turn(
        self,
        question: str,
        kernel: DualGraphKernel,
        student_state: StudentState,
        target_concepts: list[str] | None = None,
        *,
        strict_live_llm: bool = False,
    ) -> DirectorDecision:
        from smartcourse.contracts.state_history import parse_composite_interventions

        concepts = target_concepts or [kernel.module.domain]
        prompt_t, comp_t, wall_s = 0, 0, 0.0
        fb = False

        action, patch, focus, slide_type, role, show_av, pause_s, reason = _infer_action_and_patch(
            question, kernel, student_state
        )
        comp_list = parse_composite_interventions(question, kernel.current_theta, kernel.module.params_schema)
        if comp_list and not patch:
            patch = deepcopy(comp_list[0])
        # Adapt standalone teaching action & counterexample from observed student mastery/misconceptions
        obs_c = student_state.concept_observations.get(concepts[0]) if concepts else None
        if (
            isinstance(obs_c, dict)
            and int(obs_c.get("attempts", 0)) > 0
            and obs_c.get("status") == "needs_remediation"
            and not patch
            and action in ("ask_question", "guide_prediction", "define_concept", "derive_formula")
        ):
            rec_ce = obs_c.get("recommended_counterexample")
            if isinstance(rec_ce, dict) and isinstance(rec_ce.get("delta_theta"), dict) and rec_ce["delta_theta"]:
                patch = deepcopy(rec_ce["delta_theta"])
            action = "show_counterexample"
            slide_type = "math_glide"
            role = "causal_demo"
            pause_s = 1.2
            misc_str = "、".join(obs_c.get("misconceptions") or []) or "概念易错项"
            reason = (
                f"依据实测掌握度 {obs_c.get('mastery_score')} 与误解记录（{misc_str}），"
                f"启用 {obs_c.get('recommended_scaffolding')} 分步反例演示"
            )

        if self.llm is not None and self.llm.enabled:
            usr = (
                f"课程领域：{kernel.module.domain}\n"
                f"参数区间：{json.dumps(kernel.module.params_schema, ensure_ascii=False)}\n"
                f"当前参数：{json.dumps(kernel.current_theta, ensure_ascii=False)}\n"
                f"当前状态谓词：{json.dumps(kernel.current_r, ensure_ascii=False)}\n"
                f"学生状态：{json.dumps(student_state.to_dict(), ensure_ascii=False)}\n"
                f"本轮提问：{question}\n"
                "重要规范：delta_theta 必须填写参数修改后的绝对目标值（例如把 a00 从 1.2 改成 -1.0 必须写 {\"a00\": -1.0}，严禁填写差值 -2.2）。\n"
                "请输出严格 JSON：teaching_action, delta_theta, focus_cell, slide_type, role, show_avatar, pause_s, reason。"
            )
            last_exc: Exception | None = None
            accepted = False
            for _att in range(3):
                try:
                    raw, u = self.llm.chat(self.system_prompt, usr, temperature=0.15, max_tokens=2400)
                    prompt_t += u.prompt_tokens
                    comp_t += u.completion_tokens
                    wall_s = round(wall_s + u.wall_time_s, 4)
                    js = extract_json_object(raw)
                    if not isinstance(js, dict) or not js:
                        last_exc = RuntimeError(f"empty director JSON on attempt {_att + 1}")
                        continue
                    cand_action = str(js.get("teaching_action", action))
                    if cand_action in TEACHING_ACTIONS:
                        action = cand_action
                    if isinstance(js.get("delta_theta"), dict):
                        clean_patch: dict[str, Any] = {}
                        for k, v in js["delta_theta"].items():
                            spec = kernel.module.params_schema.get(k)
                            if spec is None:
                                continue
                            pt = spec.get("type", "float")
                            if pt == "list_float" and isinstance(v, list) and len(v) == int(spec.get("length", len(v))):
                                clean_patch[k] = [float(x) for x in v]
                            elif pt == "list_int" and isinstance(v, list) and len(v) == int(spec.get("length", len(v))):
                                clean_patch[k] = [int(x) for x in v]
                            elif pt == "float" and isinstance(v, (int, float)):
                                clean_patch[k] = float(v)
                            elif pt == "int" and isinstance(v, (int, float)):
                                clean_patch[k] = int(v)
                            elif pt in ("bool", "enum"):
                                clean_patch[k] = v
                        if clean_patch:
                            patch = clean_patch
                    cand_cell = str(js.get("focus_cell", focus)).upper()
                    if len(cand_cell) == 2 and cand_cell[0] in "ABCDEF" and cand_cell[1] in "123456":
                        focus = cand_cell
                    if js.get("slide_type") in ("static", "stepwise", "math_glide"):
                        slide_type = js["slide_type"]
                    if js.get("role") in ("opening", "turn_reply", "causal_demo", "reading", "table", "summary"):
                        role = js["role"]
                    if js.get("show_avatar") in (0, 1):
                        show_av = int(js["show_avatar"])
                    if js.get("pause_s") is not None:
                        pause_s = min(1.6, max(0.25, float(js["pause_s"])))
                    if js.get("reason"):
                        reason = str(js["reason"])[:40]
                    accepted = True
                    break
                except Exception as exc:
                    last_exc = exc
            if not accepted:
                fb = True
                if strict_live_llm:
                    raise RuntimeError(f"CourseDirectorAgent strict live LLM failed after 3 attempts: {last_exc}") from last_exc

        # Enforce hard distraction rule on reading/table/causal_demo
        if role in ("reading", "table", "causal_demo"):
            show_av = 0

        ce_dict: dict[str, Any] | None = None
        if action == "show_counterexample" and not patch:
            ce: CounterexampleResult = kernel.search_minimal_counterexample(kernel.current_theta)
            if ce.found:
                patch = deepcopy(ce.delta_theta)
                ce_dict = ce.to_dict()
                slide_type = "math_glide"
                role = "causal_demo"
                show_av = 0
                pause_s = max(pause_s, 1.1)

        return DirectorDecision(
            teaching_action=action,
            delta_theta=patch,
            focus_cell=focus,
            slide_type=slide_type,
            role=role,
            show_avatar=show_av,
            pause_s=round(pause_s, 2),
            reason=reason,
            target_concepts=concepts,
            counterexample=ce_dict,
            composite_interventions=comp_list,
            prompt_tokens=prompt_t,
            completion_tokens=comp_t,
            wall_time_s=wall_s,
            fallback_used=fb,
        )

    def resolve_parameter_intervention_upstream(
        self,
        question: str,
        kernel: DualGraphKernel,
        *,
        slide_title: str = "",
        slide_equations: list[str] | None = None,
        slide_body_texts: list[str] | None = None,
        strict_live_llm: bool = False,
    ) -> dict[str, Any]:
        """Upstream parameter-intervention resolver (P0-3).

        General domain-agnostic resolution for natural-language numeric parameter edits
        (including slide-declared entity/point labels like A->B or P->Q mapped to indexed
        schema parameters <axis>_1 / <axis>_2) BEFORE entering PedagogyLecturerAgent.
        """
        q = str(question or "").strip()
        schema = kernel.module.params_schema
        cur_theta = kernel.current_theta
        bindings = kernel.module.bindings if isinstance(kernel.module.bindings, dict) else {}
        prompt_t, comp_t, wall_s = 0, 0, 0.0
        llm_calls = 0

        def _sanitize_patch(raw_p: dict[str, Any]) -> dict[str, Any]:
            clean: dict[str, Any] = {}
            for k, v in raw_p.items():
                spec = schema.get(k)
                if spec is None:
                    continue
                pt = str(spec.get("type", "float"))
                lo = spec.get("min")
                hi = spec.get("max")
                try:
                    if pt == "list_float" and isinstance(v, list):
                        exp_len = int(spec.get("length", len(v)))
                        if len(v) == exp_len:
                            clean[k] = [round(float(x), 4) for x in v]
                    elif pt == "list_int" and isinstance(v, list):
                        exp_len = int(spec.get("length", len(v)))
                        if len(v) == exp_len:
                            clean[k] = [int(round(float(x))) for x in v]
                    elif pt == "float" and isinstance(v, (int, float)) and not isinstance(v, bool):
                        fv = round(float(v), 4)
                        if lo is not None:
                            fv = max(float(lo), fv)
                        if hi is not None:
                            fv = min(float(hi), fv)
                        clean[k] = fv
                    elif pt == "int" and isinstance(v, (int, float)) and not isinstance(v, bool):
                        iv = int(round(float(v)))
                        if lo is not None:
                            iv = max(int(lo), iv)
                        if hi is not None:
                            iv = min(int(hi), iv)
                        clean[k] = iv
                    elif pt in ("bool", "enum"):
                        clean[k] = v
                except (TypeError, ValueError):
                    continue
            return clean

        # Step 1: General deterministic point/entity-label -> indexed schema key resolution
        # Inspects ordered endpoint/state labels declared in the slide's own text/equations
        # (e.g., "由点A运动到点B", "从P到Q", "起点M...终点N") and maps them to (<base>_1, <base>_2).
        det_patch: dict[str, Any] = {}
        op_type = "absolute_assignment"
        is_hypothetical = any(tok in q for tok in ("假设仅", "仅假设", "如果临时", "假如不改变原状态"))
        slide_blob = " ; ".join(
            [str(slide_title or "")]
            + [str(x) for x in (slide_body_texts or [])]
            + [str(x) for x in (slide_equations or [])]
        )
        indexed_bases: dict[str, dict[str, str]] = {}
        for k in schema:
            m_idx = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*)_?([12abAB])", k)
            if m_idx:
                base_l = m_idx.group(1).lower()
                slot = "1" if m_idx.group(2).lower() in ("1", "a") else "2"
                indexed_bases.setdefault(base_l, {})[slot] = k
        paired_bases = {b: slots for b, slots in indexed_bases.items() if "1" in slots and "2" in slots}

        if paired_bases:
            # Extract ordered point/entity pairs declared in slide text or equations
            pair_labels: list[tuple[str, str]] = []
            for pat_pair in (
                r"(?:由|从)\s*(?:点|位置|状态)?\s*([A-Z])\b[^。；\n]{0,24}?(?:到|至|运动到|移动到|变为)\s*(?:点|位置|状态)?\s*([A-Z])\b",
                r"(?:初|始|起)(?:位置|点|状态)\s*([A-Z])\b[^。；\n]{0,24}?(?:末|终)(?:位置|点|状态)\s*([A-Z])\b",
                r"\b([A-Z])\s*\(\s*-?\d+(?:\.\d+)?\s*[,，]\s*-?\d+(?:\.\d+)?[^)]*\)[^。；\n]{0,20}?\b([A-Z])\s*\(\s*-?\d+(?:\.\d+)?\s*[,，]",
            ):
                for m_p in re.finditer(pat_pair, slide_blob):
                    la, lb = m_p.group(1), m_p.group(2)
                    if la != lb and (la, lb) not in pair_labels:
                        pair_labels.append((la, lb))
            abs_verbs = (
                r"(?:降到|降至|降低到|降低至|减小到|减小至|减少到|减少至|下调到|下调至|"
                r"提高到|提高至|增大到|增大至|增加到|增加至|升到|升至|上调到|上调至|"
                r"调到|调至|调回|改为|改成|换成|改到|调整为|调整到|修改为|修改成|更新为|更新成|设为|变成|变为|=|为)"
            )
            rel_verbs = r"(增加|提高|增大|加上|减少|降低|减小|减去)(?!到|至|成|为|=)"
            for la, lb in pair_labels:
                for lbl, slot in ((la, "1"), (lb, "2")):
                    for base_l, slots in paired_bases.items():
                        key_target = slots[slot]
                        base_esc = re.escape(base_l)
                        lbl_pat = rf"(?:点\s*{re.escape(lbl)}|(?<![A-Za-z0-9_]){re.escape(lbl)}(?:\s*点)?)"
                        # Absolute assignment: "<Point>的<axis>坐标改成<val>" or "<axis> of <Point> -> <val>"
                        m_abs = re.search(
                            rf"{lbl_pat}[^，。；\n]{{0,10}}?(?<![A-Za-z0-9_]){base_esc}(?:坐标|分量|轴|值)?[^0-9\-\n，。；]{{0,12}}?(?:从\s*-?\d+(?:\.\d+)?\s*)?{abs_verbs}\s*(-?\d+(?:\.\d+)?)",
                            q,
                            flags=re.IGNORECASE,
                        )
                        if m_abs:
                            det_patch[key_target] = float(m_abs.group(1))
                            continue
                        # Relative delta: "<Point>的<axis>坐标增加/减少<val>"
                        m_rel = re.search(
                            rf"{lbl_pat}[^，。；\n]{{0,10}}?(?<![A-Za-z0-9_]){base_esc}(?:坐标|分量|轴|值)?[^0-9\-\n，。；]{{0,10}}?{rel_verbs}\s*(-?\d+(?:\.\d+)?)",
                            q,
                            flags=re.IGNORECASE,
                        )
                        if m_rel and isinstance(cur_theta.get(key_target), (int, float)):
                            dv = float(m_rel.group(2))
                            op_w = m_rel.group(1)
                            det_patch[key_target] = float(cur_theta[key_target]) + (dv if op_w in ("增加", "提高", "增大", "加上") else -dv)
                            op_type = "parameter_delta"

        det_patch = _sanitize_patch(det_patch)
        if det_patch:
            return {
                "resolved": True,
                "method": "deterministic_entity_role_binding",
                "operation_type": op_type,
                "is_hypothetical": is_hypothetical,
                "interventions": [det_patch],
                "prompt_tokens": prompt_t,
                "completion_tokens": comp_t,
                "llm_calls": llm_calls,
                "wall_time_s": wall_s,
                "reason": f"按原课件声明的实体顺序将提问参数解析为 {json.dumps(det_patch, ensure_ascii=False)}",
            }

        # Step 2: Live LLM typed semantic resolution against params_schema + slide context
        if self.llm is not None and self.llm.enabled:
            sys_p = (
                "你是高校课程数学参数解析器（CourseDirectorAgent 上游解析阶段）。"
                "你的唯一任务是把学生自然语言提问精确映射为当前可执行数学模块的参数目标值。"
                "规则：1) 只能使用 params_schema 中存在的参数名；"
                "2) 必须填写修改后的绝对目标值（若提问是相对增减如“增加2”，请基于 current_theta 算出绝对目标值并标明 parameter_delta）；"
                "3) 复合对比提问可返回多个有序场景；"
                "4) 若提问本身属于纯概念问题、不包含可映射到当前参数空间的数值修改，则 interventions 返回空列表并标明 concept_only。"
                "严格只输出 JSON：{\"operation_type\": \"absolute_assignment|parameter_delta|composite_multi_scenario|hypothetical_branch|concept_only|false_premise\", "
                "\"interventions\": [{\"<param_key>\": <number_or_list>}], \"is_hypothetical\": false, \"reason\": \"简短依据\"}。"
            )
            usr_p = (
                f"当前页标题：{slide_title}\n"
                f"本页公式：{json.dumps((slide_equations or [])[:10], ensure_ascii=False)}\n"
                f"本页正文：{json.dumps((slide_body_texts or [])[:8], ensure_ascii=False)}\n"
                f"矢量/语义绑定：{json.dumps(bindings.get('vector_semantics') or {}, ensure_ascii=False)}\n"
                f"params_schema：{json.dumps(schema, ensure_ascii=False)}\n"
                f"current_theta：{json.dumps(cur_theta, ensure_ascii=False)}\n"
                f"学生提问：{q}\n"
                "请输出严格 JSON。"
            )
            for _att in range(2):
                try:
                    raw, u = self.llm.chat(sys_p, usr_p, temperature=0.05, max_tokens=1000)
                    prompt_t += u.prompt_tokens
                    comp_t += u.completion_tokens
                    wall_s = round(wall_s + u.wall_time_s, 4)
                    llm_calls += 1
                    js = extract_json_object(raw)
                    if not isinstance(js, dict) or not js:
                        continue
                    raw_ints = js.get("interventions")
                    clean_ints: list[dict[str, Any]] = []
                    if isinstance(raw_ints, list):
                        for item in raw_ints:
                            if isinstance(item, dict):
                                sp = _sanitize_patch(item)
                                if sp:
                                    clean_ints.append(sp)
                    cand_op = str(js.get("operation_type") or "absolute_assignment")
                    cand_hyp = bool(js.get("is_hypothetical", is_hypothetical))
                    cand_reason = str(js.get("reason") or "")[:120]
                    if clean_ints:
                        return {
                            "resolved": True,
                            "method": "llm_typed_parameter_resolution",
                            "operation_type": cand_op,
                            "is_hypothetical": cand_hyp,
                            "interventions": clean_ints,
                            "prompt_tokens": prompt_t,
                            "completion_tokens": comp_t,
                            "llm_calls": llm_calls,
                            "wall_time_s": wall_s,
                            "reason": cand_reason,
                        }
                    if cand_op in ("concept_only", "false_premise"):
                        return {
                            "resolved": False,
                            "method": "llm_classified_non_intervention",
                            "operation_type": cand_op,
                            "is_hypothetical": cand_hyp,
                            "interventions": [],
                            "prompt_tokens": prompt_t,
                            "completion_tokens": comp_t,
                            "llm_calls": llm_calls,
                            "wall_time_s": wall_s,
                            "reason": cand_reason,
                        }
                except Exception:
                    if strict_live_llm and _att == 1:
                        break

        return {
            "resolved": False,
            "method": "unresolved",
            "operation_type": "unresolved_numeric_intervention",
            "is_hypothetical": is_hypothetical,
            "interventions": [],
            "prompt_tokens": prompt_t,
            "completion_tokens": comp_t,
            "llm_calls": llm_calls,
            "wall_time_s": wall_s,
            "reason": "自然语言参数修改未成功映射到当前模块的参数空间",
        }

    def decide_question_bridge(
        self,
        *,
        course_title: str,
        slide_title: str,
        question: str,
        teaching_action: str,
        has_param_change: bool,
        delta_summary: str = "",
        planned_engine: str = "pillow_stepwise",
        turn_idx: int = 0,
        recent_bridge_count: int = 0,
        strict_live_llm: bool = False,
    ) -> dict[str, Any]:
        """Autonomously decide whether a student question needs a teacher transition bridge and how to stage it."""
        prompt_t, comp_t, wall_s, llm_calls = 0, 0, 0.0, 0
        default_need = bool(has_param_change or planned_engine == "manim" or teaching_action in ("modify_parameter", "show_counterexample", "derive_formula"))
        default_style = "parameter_verify" if has_param_change else ("concept_unpack" if default_need else "direct_skip")
        default_vis = "slide_spotlight_hold" if planned_engine == "manim" else "question_ack_banner"
        decision = {
            "need_question_bridge": default_need,
            "bridge_style": default_style,
            "visual_transition_mode": default_vis,
            "target_dur_s": 3.0 if default_need else 0.0,
            "reason": "由导演智能体根据问题复杂度与板书切换节奏规划承接缓冲" if default_need else "问题较直接，跳过额外口头缓冲直接进入板书讲解",
            "decision_source": "offline_rule_default",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "llm_calls": 0,
            "wall_time_s": 0.0,
        }

        if self.llm is not None and self.llm.enabled:
            sys_p = (
                "你是 CourseDirectorAgent（课程导演与课堂节奏规划师）。"
                "现在学生在课堂中提出了一个问题，马上要从学生提问画面进入新的教学板书或动画演示。"
                "请你独立判断本轮是否需要插入一段 2.2 至 4.0 秒的“教师承接缓冲语”，并决定画面过渡方式：\n"
                "- 当学生提出了参数变化、反例验证、复杂概念追问或即将进入 Manim 动态演示时，通常适合安排简短教师承接，给学生 2.5–3.8 秒心理缓冲，再展开新板书；\n"
                "- 当问题非常简短且紧接上一轮连续追问、再插入承接语会显得啰嗦时，可以自主决定 need_question_bridge=false，直接进入回答板书；\n"
                "- visual_transition_mode 可选：slide_spotlight_hold（保持原页聚焦高光并显示教师承接字幕）、question_ack_banner（原页顶部显示简洁承接提示条与底部字幕）、clean_board_preview（先预览无字幕静态新板书并由教师一句话引入）。\n"
                "严格只输出单个 JSON 对象："
                '{"need_question_bridge": true|false, "bridge_style": "parameter_verify|concept_unpack|counterexample_check|direct_skip", '
                '"visual_transition_mode": "slide_spotlight_hold|question_ack_banner|clean_board_preview", '
                '"target_dur_s": 2.8, "reason": "简短教学节奏依据"}。'
            )
            usr_p = (
                f"课程名称：{course_title}\n"
                f"当前页标题：{slide_title}\n"
                f"学生提问：{question}\n"
                f"教学行为：{teaching_action}\n"
                f"是否涉及参数改变：{has_param_change}\n"
                f"参数变化摘要：{delta_summary or '无参数数值改动'}\n"
                f"计划回答渲染引擎：{planned_engine}\n"
                f"当前课内已安排过的教师承接次数：{recent_bridge_count}\n"
                "请自主判断并输出严格 JSON。"
            )
            last_exc: Exception | None = None
            for _att in range(2):
                try:
                    raw, u = self.llm.chat(sys_p, usr_p, temperature=0.2, max_tokens=500)
                    prompt_t += u.prompt_tokens
                    comp_t += u.completion_tokens
                    wall_s = round(wall_s + u.wall_time_s, 4)
                    llm_calls += 1
                    js = extract_json_object(raw)
                    if isinstance(js, dict) and "need_question_bridge" in js:
                        need = bool(js.get("need_question_bridge"))
                        b_style = str(js.get("bridge_style") or ("parameter_verify" if has_param_change else "concept_unpack")).strip()
                        if b_style not in ("parameter_verify", "concept_unpack", "counterexample_check", "direct_skip"):
                            b_style = "direct_skip" if not need else ("parameter_verify" if has_param_change else "concept_unpack")
                        v_mode = str(js.get("visual_transition_mode") or default_vis).strip()
                        if v_mode not in ("slide_spotlight_hold", "question_ack_banner", "clean_board_preview"):
                            v_mode = default_vis
                        t_dur = float(js.get("target_dur_s") or (3.0 if need else 0.0))
                        t_dur = round(max(2.0, min(4.2, t_dur)), 2) if need else 0.0
                        decision = {
                            "need_question_bridge": need,
                            "bridge_style": b_style if need else "direct_skip",
                            "visual_transition_mode": v_mode,
                            "target_dur_s": t_dur,
                            "reason": str(js.get("reason") or "")[:120],
                            "decision_source": "agent_llm",
                            "prompt_tokens": prompt_t,
                            "completion_tokens": comp_t,
                            "llm_calls": llm_calls,
                            "wall_time_s": wall_s,
                        }
                        return decision
                except Exception as exc:
                    last_exc = exc
            if strict_live_llm and last_exc is not None:
                raise RuntimeError(f"CourseDirectorAgent.decide_question_bridge failed: {last_exc}") from last_exc

        decision["prompt_tokens"] = prompt_t
        decision["completion_tokens"] = comp_t
        decision["llm_calls"] = llm_calls
        decision["wall_time_s"] = wall_s
        return decision
