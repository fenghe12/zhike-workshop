"""Full-Deck Course Orchestrator & Dynamic Multi-Turn Question Planner (Phase 3 / F01 + F03).

Operates strictly under ``CourseDirectorAgent`` (no 5th agent!):
- Plans complete slide-by-slide lectures from ANY ``CompiledCourse`` covering 100% of slides
  (e.g., all 9/9 slides of Prof. Su's Ch.4 deck, or any unseen teacher PPTX).
- Automatically updates lecture order if slide order changes (zero hardcoded slide indices!).
- Dynamically generates multi-tier follow-up questions grounded in slide concepts + deterministic
  minimum-L1 counterfactual search, separating ``auto_generated`` vs ``user_input`` questions.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from smartcourse.agents.base import LLMClient
from smartcourse.contracts.course_compiler import CompiledCourse, SlideCompilation
from smartcourse.contracts.dual_graph import DualGraphKernel
from smartcourse.contracts.state_history import SessionStateTree
from smartcourse.schemas.models import StudentState

QUESTION_CATEGORIES = (
    "concept_understanding",
    "parameter_intervention",
    "outcome_prediction",
    "causal_explanation",
    "counterexample_exploration",
    "condition_transfer",
    "knowledge_extension",
)


@dataclass
class PlannedQuestion:
    question: str
    category: str
    question_source: str  # "auto_generated" | "user_input"
    parent_page: int
    suggested_patch: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LectureSegmentPlan:
    segment_id: str
    parent_page: int
    is_insert: bool
    insert_index: int
    badge_text: str
    slide_title: str
    slide_type: str
    teaching_action: str
    requested_engine: str  # Agent-recommended engine: vidu | pillow_stepwise | manim | browser_html_css (NEVER overwritten by scheduler!)
    scene_source: str      # original_slide | primitive_template | agent_generated | studio_avatar
    show_avatar: int
    question: str
    question_source: str   # lecture_main | auto_generated | user_input
    insert_reason: str = ""
    resume_page: int | None = None
    suggested_patch: dict[str, Any] = field(default_factory=dict)
    prerequisite_slides: list[int] = field(default_factory=list)
    rendered_orig_png: str = ""
    scheduler_role: str = "reading"  # opening | summary | section_bridge | turn_reply | causal_demo | reading | table
    graph_complexity: float = 1.0
    est_dur_s: float = 12.0
    # Explicit pre-schedule 4-agent decision records (P0-4)
    allowed_candidate_engines: list[str] = field(default_factory=list)
    avatar_rationale: str = ""
    visual_focus: str = "C3"
    needs_continuous_motion: bool = False
    preserve_canvas: bool = False
    needs_digestion_pause: bool = True
    visual_requirements: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FullCoursePlan:
    source_pptx: str
    course_title: str
    total_orig_slides: int
    covered_orig_slides: list[int]
    segments: list[LectureSegmentPlan]
    auto_generated_questions: list[dict[str, Any]]
    user_input_questions: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_pptx": self.source_pptx,
            "course_title": self.course_title,
            "total_orig_slides": self.total_orig_slides,
            "covered_orig_slides": self.covered_orig_slides,
            "segments": [s.to_dict() for s in self.segments],
            "auto_generated_questions": self.auto_generated_questions,
            "user_input_questions": self.user_input_questions,
        }


def _prereqs_for_slide(kg: dict[str, Any], slide_num: int) -> list[int]:
    target = f"slide_{slide_num:02d}"
    out: list[int] = []
    for edge in kg.get("edges", []):
        if edge.get("dst") == target and edge.get("relation") == "prerequisite_concept":
            src = str(edge.get("src", ""))
            if src.startswith("slide_") and src[6:].isdigit():
                p = int(src[6:])
                if p not in out:
                    out.append(p)
    return sorted(out)


def _patch_canonical_sig(patch: dict[str, Any]) -> str:
    """Deterministic canonical signature for deduplicating identical follow-up parameter perturbations."""
    return json.dumps({k: patch[k] for k in sorted(patch.keys())}, ensure_ascii=False, sort_keys=True)


def _is_patch_mathematically_effective(kernel: DualGraphKernel, patch: dict[str, Any]) -> tuple[bool, list[str]]:
    """Verify via exact pure execution that a candidate patch actually changes at least one derived quantity or regime.

    Prevents degenerate/no-op follow-up questions such as modifying a weight multiplied by a zero input (x_i = 0).
    """
    if not patch:
        return False, []
    try:
        base_th = dict(kernel.current_theta)
        base_d, base_r = kernel.evaluate_pure(base_th)
        cand_th = dict(base_th)
        for k, v in patch.items():
            cand_th[k] = v
        cand_d, cand_r = kernel.evaluate_pure(cand_th)
        changed_d = []
        for k, v in cand_d.items():
            bv = base_d.get(k)
            if isinstance(v, (int, float)) and isinstance(bv, (int, float)):
                if abs(float(v) - float(bv)) > 1e-6:
                    changed_d.append(k)
            elif v != bv:
                changed_d.append(k)
        changed_r = [k for k, v in cand_r.items() if base_r.get(k) != v]
        return (len(changed_d) > 0 or len(changed_r) > 0), (changed_d + changed_r)
    except Exception:
        return False, []


def _find_diverse_effective_patch(
    kernel: DualGraphKernel,
    used_patch_sigs: set[str],
    used_param_keys: set[str],
) -> tuple[dict[str, Any], str]:
    """Search for an effective, non-redundant parameter perturbation avoiding zero-impact inputs and repeated keys."""
    base_th = dict(kernel.current_theta)
    # 1. Try minimal L1 regime-flipping perturbation first if not already used
    try:
        cf = kernel.search_minimal_counterexample()
        if cf.found and cf.delta_theta:
            sig = _patch_canonical_sig(cf.delta_theta)
            eff, _ = _is_patch_mathematically_effective(kernel, cf.delta_theta)
            if eff and sig not in used_patch_sigs and not (set(cf.delta_theta.keys()) <= used_param_keys):
                return dict(cf.delta_theta), f"最小 L1 临界变化：delta_theta={cf.delta_theta}，翻转谓词={cf.flipped_predicates}"
    except Exception:
        pass

    # 2. Systematically scan candidate parameters & vector coordinates skipping zero-effect & already-explored axes
    schema = kernel.module.params_schema or {}
    for pname, spec in schema.items():
        if pname in used_param_keys:
            continue
        cur_v = base_th.get(pname)
        if isinstance(cur_v, list):
            for idx_el, el_v in enumerate(cur_v):
                if not isinstance(el_v, (int, float)):
                    continue
                for mult in (0.4, -0.5, 1.5, 0.0):
                    new_vec = list(cur_v)
                    new_vec[idx_el] = round(float(el_v) * mult if abs(float(el_v)) > 1e-6 else (0.5 if mult >= 0 else -0.5), 2)
                    cand_p = {pname: new_vec}
                    sig = _patch_canonical_sig(cand_p)
                    if sig in used_patch_sigs:
                        continue
                    eff, changed_keys = _is_patch_mathematically_effective(kernel, cand_p)
                    if eff:
                        return cand_p, f"有效非零分量探索：{pname}[{idx_el}] 调整为 {new_vec[idx_el]}（影响 {changed_keys[:3]}）"
        elif isinstance(cur_v, (int, float)):
            lo = float(spec.get("min", -10.0)) if isinstance(spec, dict) else -10.0
            hi = float(spec.get("max", 10.0)) if isinstance(spec, dict) else 10.0
            for cand_v in (
                round(max(lo, min(hi, float(cur_v) * 0.5)), 2),
                round(max(lo, min(hi, float(cur_v) * 1.6)), 2),
                round(max(lo, min(hi, -abs(float(cur_v)) if abs(float(cur_v)) > 0.1 else 0.5)), 2),
            ):
                if abs(cand_v - float(cur_v)) < 1e-6:
                    continue
                cand_p = {pname: cand_v}
                sig = _patch_canonical_sig(cand_p)
                if sig in used_patch_sigs:
                    continue
                eff, changed_keys = _is_patch_mathematically_effective(kernel, cand_p)
                if eff:
                    return cand_p, f"有效参数探索：{pname} 调整为 {cand_v}（影响 {changed_keys[:3]}）"
    return {}, ""


def _question_is_near_duplicate(q_text: str, history_qs: list[str]) -> bool:
    """Detect repeated or near-identical follow-up questions across a course session."""
    norm_q = set(re.findall(r"[A-Za-z0-9_.]+|[\u4e00-\u9fff]{2}", str(q_text or "").lower()))
    if not norm_q:
        return False
    for hq in history_qs:
        norm_h = set(re.findall(r"[A-Za-z0-9_.]+|[\u4e00-\u9fff]{2}", str(hq or "").lower()))
        if not norm_h:
            continue
        jaccard = len(norm_q & norm_h) / float(max(1, len(norm_q | norm_h)))
        if jaccard >= 0.72:
            return True
    return False


def generate_dynamic_questions_for_slide(
    slide: SlideCompilation,
    *,
    next_slide: SlideCompilation | None = None,
    kernel: DualGraphKernel | None = None,
    state_tree: SessionStateTree | None = None,
    student_state: StudentState | None = None,
    llm: LLMClient | None = None,
    max_questions: int = 2,
    strict_live_llm: bool = False,
    used_patch_sigs: set[str] | None = None,
    used_param_keys: set[str] | None = None,
    prior_session_questions: list[str] | None = None,
) -> list[PlannedQuestion]:
    """Generate dynamic curriculum-grounded questions + non-redundant effective perturbations."""
    history_qs = [n.question for n in (state_tree.nodes.values() if state_tree else []) if n.question_source != "lecture_main"]
    if prior_session_questions:
        history_qs.extend(prior_session_questions)
    u_sigs = used_patch_sigs if used_patch_sigs is not None else set()
    u_keys = used_param_keys if used_param_keys is not None else set()

    # Deterministic non-redundant effective perturbation search (excludes zero-input no-op edits!)
    cf_patch: dict[str, Any] = {}
    cf_desc = ""
    if kernel is not None:
        cf_patch, cf_desc = _find_diverse_effective_patch(kernel, u_sigs, u_keys)

    # 1. Try live Qwen4 dynamic question synthesis grounded in the 7 slide context dimensions
    if llm is not None and llm.enabled:
        sys_p = (
            "你是高校课程导演智能体（CourseDirectorAgent）。请仅根据当前幻灯片与可执行计算信息，"
            "自主提出贴合本页知识的教学追问。禁止使用任何固定模板或照抄其他课程问题。"
            "严格只输出单个合法 JSON 对象。"
        )
        usr_p = (
            f"当前页码：第 {slide.slide_num} 页\n"
            f"页面标题：{slide.title}\n"
            f"教学目标：{slide.teaching_goal}\n"
            f"核心概念：{json.dumps(slide.core_concepts, ensure_ascii=False)}\n"
            f"可调变量：{json.dumps(slide.modifiable_variables or (list(kernel.module.params_schema.keys()) if kernel else []), ensure_ascii=False)}\n"
            f"常见误解：{json.dumps(slide.common_misconceptions, ensure_ascii=False)}\n"
            f"视觉与公式关系：{json.dumps(slide.visual_relationships + slide.equations, ensure_ascii=False)}\n"
            f"下一页主题：{next_slide.title if next_slide else '课程总结'}\n"
            f"历史提问记录：{json.dumps(history_qs[-5:], ensure_ascii=False)}\n"
            f"Python 最小扰动临界搜索结果：{cf_desc or '无可执行数值内核'}\n"
            f"当前参数：{json.dumps(kernel.current_theta if kernel else {}, ensure_ascii=False)}\n"
            f"当前程序计算结果：{json.dumps(kernel.current_d if kernel else {}, ensure_ascii=False)}\n"
            f"学生掌握层级：{student_state.math_level if student_state else 'intermediate'}\n"
            "问题长度硬性要求：每个问题控制在 20~52 个汉字以内，模仿学生课堂口头简洁提问（1 句话，不要写成多段大题或重复列出完整参数数组），若问题中提及当前阈值/参数/结果必须与上方【当前参数】和【当前程序计算结果】完全一致，严禁引用已过期的初始值。\n"
            "格式要求：严禁在提问中出现 eval.、calc.、margin、z_a、z_b、sample_a、sample_b、same_decision 等内部字段或英文代码变量名，也禁止 Markdown 星号(**)（请改用中文表述如“差值”“样本A”“样本B”）；若本页涉及直角坐标系单位基矢 i, j, k，只可追问改变分量 x, y, z 后模长、方向或位移的变化，严禁把 i, j, k 当成标量赋值。\n"
            f"请生成 {max_questions} 个不同层次的问题（category 选自 {list(QUESTION_CATEGORIES)}）。"
            "硬性约束：只有当问题明确要求修改具体数值参数（如把阈值/权重/学习率调到某值）时才填写 suggested_patch；"
            "如果问题是纯概念或结构探讨（例如“去掉激活函数会怎样”“为什么需要阈值”），suggested_patch 必须为空字典 {}，严禁附加无关参数改动！\n"
            '请输出 JSON：{"questions": [{"question": "...", "category": "...", "suggested_patch": {}, "rationale": "..."}]}'
        )
        last_exc: Exception | None = None
        for _attempt in range(3):
            try:
                from smartcourse.agents.base import clean_zh_text, extract_json_object

                raw, _ = llm.chat(sys_p, usr_p, temperature=0.25, max_tokens=1600)
                js = extract_json_object(raw)
                out_llm: list[PlannedQuestion] = []
                for item in (js.get("questions") or [])[:max_questions]:
                    if not isinstance(item, dict) or not str(item.get("question", "")).strip():
                        continue
                    from smartcourse.runtime.validation_pipeline import _INTERNAL_LEAK_RE, strip_markdown_and_internal_tokens

                    q_txt = strip_markdown_and_internal_tokens(clean_zh_text(str(item["question"]).strip()))
                    q_txt = re.sub(r"\bmargin\b", "差值", q_txt, flags=re.IGNORECASE)
                    q_txt = re.sub(r"\bsample_a\b", "样本A", q_txt, flags=re.IGNORECASE)
                    q_txt = re.sub(r"\bsample_b\b", "样本B", q_txt, flags=re.IGNORECASE)
                    if _INTERNAL_LEAK_RE.search(q_txt):
                        last_exc = RuntimeError(f"internal token leaked in generated question: {q_txt[:60]}")
                        continue
                    cat = str(item.get("category", "concept_understanding"))
                    if cat not in QUESTION_CATEGORIES:
                        cat = "concept_understanding"
                    sp = item.get("suggested_patch") if isinstance(item.get("suggested_patch"), dict) else {}
                    from smartcourse.contracts.state_history import question_requests_parameter_intervention

                    p_schema = kernel.module.params_schema if kernel is not None else {}
                    # NEVER attach or keep parameter mutations on conceptual questions, and reject zero-effect or repeated patches!
                    if sp:
                        ok_sp, _ = question_requests_parameter_intervention(q_txt, p_schema, sp)
                        if not ok_sp:
                            sp = {}
                        elif kernel is not None:
                            eff_sp, _ = _is_patch_mathematically_effective(kernel, sp)
                            if (not eff_sp) or (_patch_canonical_sig(sp) in u_sigs):
                                last_exc = RuntimeError(f"ineffective or repeated patch rejected: {sp}")
                                continue
                    elif cf_patch and cat in ("parameter_intervention", "counterexample_exploration"):
                        ok_cf, _ = question_requests_parameter_intervention(q_txt, p_schema, cf_patch)
                        if ok_cf:
                            sp = dict(cf_patch)
                    if _question_is_near_duplicate(q_txt, history_qs + [x.question for x in out_llm]):
                        last_exc = RuntimeError(f"duplicate follow-up question rejected: {q_txt[:48]}")
                        continue
                    if sp:
                        u_sigs.add(_patch_canonical_sig(sp))
                        u_keys.update(sp.keys())
                    out_llm.append(
                        PlannedQuestion(
                            question=q_txt,
                            category=cat,
                            question_source="auto_generated",
                            parent_page=slide.slide_num,
                            suggested_patch=sp,
                            rationale=str(item.get("rationale", ""))[:80],
                        )
                    )
                if out_llm:
                    return out_llm
                last_exc = RuntimeError(f"empty JSON questions on attempt {_attempt + 1}")
            except Exception as exc:
                last_exc = exc
        if strict_live_llm:
            raise RuntimeError(f"CourseDirectorAgent strict live question generation failed on slide {slide.slide_num}: {last_exc}") from last_exc

    # 2. Schema-driven general dynamic question generator (zero course-specific hardcoded text!)
    generated: list[PlannedQuestion] = []
    main_concept = slide.core_concepts[0] if slide.core_concepts else slide.title

    if cf_patch and kernel is not None:
        # Build natural parameter intervention question directly from verified effective non-redundant delta
        parts = [f"{k} 调整为 {v}" for k, v in cf_patch.items()]
        q_cf = f"围绕第 {slide.slide_num} 页“{slide.title}”，如果把 {'、'.join(parts)}，当前输出结果会发生怎样的变化？"
        if not _question_is_near_duplicate(q_cf, history_qs):
            u_sigs.add(_patch_canonical_sig(cf_patch))
            u_keys.update(cf_patch.keys())
            generated.append(
                PlannedQuestion(
                    question=q_cf,
                    category="counterexample_exploration",
                    question_source="auto_generated",
                    parent_page=slide.slide_num,
                    suggested_patch=cf_patch,
                    rationale=cf_desc or "基于有效非重复参数搜索自动构造临界参数问题",
                )
            )

    if len(generated) < max_questions:
        if next_slide is not None:
            q_ext = f"结合第 {slide.slide_num} 页的核心概念“{main_concept}”，它如何过渡到下一页“{next_slide.title}”？"
            cat = "knowledge_extension"
        else:
            q_ext = f"请结合“{main_concept}”解释第 {slide.slide_num} 页中的关键因果关系与易错点。"
            cat = "concept_understanding"
        generated.append(
            PlannedQuestion(
                question=q_ext,
                category=cat,
                question_source="auto_generated",
                parent_page=slide.slide_num,
                suggested_patch={},
                rationale="基于课程知识图与相邻页结构自动生成的概念拓展问题",
            )
        )
    return generated[:max_questions]


def _director_plan_slides_llm(
    compiled: CompiledCourse,
    llm: LLMClient | None,
    student_state: StudentState | None,
) -> dict[int, dict[str, Any]]:
    """Run CourseDirectorAgent whole-deck semantic planning BEFORE global scheduling (P0-4)."""
    if llm is None or not llm.enabled or not compiled.slides:
        return {}
    slide_briefs = [
        {
            "slide_num": sl.slide_num,
            "title": sl.title,
            "slide_type": sl.slide_type,
            "eq_count": len(sl.equations or []),
            "body_count": len(sl.body_texts or []),
            "computable": bool(sl.computable),
            "goal": str(sl.teaching_goal or "")[:60],
        }
        for sl in compiled.slides
    ]
    sys_p = (
        "你是课程导演智能体（CourseDirectorAgent）。请在全局调度前，逐页结合课程语义给出教学行为、"
        "视觉重点、数字人出镜建议及理由、推荐引擎与候选引擎、是否需要连续动画与消化停顿。\n"
        "可选 teaching_action: opening, summary, define_concept, ask_question, guide_prediction, "
        "show_counterexample, derive_formula, modify_parameter, compare_results, check_understanding, resume_curriculum。\n"
        "可选引擎: vidu, pillow_stepwise, manim。\n"
        "原则：封面开场、章节过渡、低公式密度概念过渡与总结页适合数字人出镜（show_avatar=1）；"
        "高公式密度推导页与真值表/对照表页隐藏数字人（show_avatar=0）保证板书清晰。\n"
        '严格输出单个 JSON 对象：{"slides": [{"slide_num": 1, "teaching_action": "...", "scheduler_role": "opening|summary|section_bridge|reading|table", "visual_focus": "C3", "show_avatar": 1, "avatar_rationale": "...", "recommended_engine": "vidu", "candidate_engines": ["vidu", "pillow_stepwise"], "needs_continuous_motion": false, "needs_digestion_pause": true}]}'
    )
    usr_p = (
        f"课程：《{compiled.course_title}》，共 {len(compiled.slides)} 页，"
        f"学生基础：{student_state.math_level if student_state else 'intermediate'}。\n"
        f"各页结构摘要：{json.dumps(slide_briefs, ensure_ascii=False)}"
    )
    try:
        from smartcourse.agents.base import extract_json_object

        raw, _ = llm.chat(sys_p, usr_p, temperature=0.15, max_tokens=3200)
        js = extract_json_object(raw)
        out: dict[int, dict[str, Any]] = {}
        valid_roles = {"opening", "summary", "section_bridge", "reading", "table"}
        valid_engs = {"vidu", "pillow_stepwise", "manim"}
        for item in js.get("slides") or []:
            if not isinstance(item, dict) or not str(item.get("slide_num", "")).isdigit():
                continue
            snum = int(item["slide_num"])
            rec_eng = str(item.get("recommended_engine", "pillow_stepwise"))
            if rec_eng not in valid_engs:
                rec_eng = "pillow_stepwise"
            cands = [str(e) for e in (item.get("candidate_engines") or []) if str(e) in valid_engs]
            if rec_eng not in cands:
                cands.insert(0, rec_eng)
            srole = str(item.get("scheduler_role", "reading"))
            if srole not in valid_roles:
                srole = "reading"
            out[snum] = {
                "teaching_action": str(item.get("teaching_action") or "define_concept"),
                "scheduler_role": srole,
                "visual_focus": str(item.get("visual_focus") or "C3")[:6],
                "show_avatar": 1 if int(item.get("show_avatar", 0)) else 0,
                "avatar_rationale": str(item.get("avatar_rationale") or "")[:90],
                "recommended_engine": rec_eng,
                "candidate_engines": cands,
                "needs_continuous_motion": bool(item.get("needs_continuous_motion", False)),
                "needs_digestion_pause": bool(item.get("needs_digestion_pause", True)),
            }
        return out
    except Exception:
        return {}


def plan_full_course(
    compiled: CompiledCourse,
    *,
    kernels_by_slide: dict[int, DualGraphKernel] | None = None,
    user_questions_by_slide: dict[int, list[str]] | None = None,
    student_state: StudentState | None = None,
    llm: LLMClient | None = None,
    max_auto_inserts: int = 3,
    strict_live_llm: bool = False,
) -> FullCoursePlan:
    """Orchestrate a complete multi-page lecture with real CourseDirectorAgent pre-schedule decisions (P0-4)."""
    from smartcourse.contracts.state_history import question_contains_numeric_intervention_request

    segments: list[LectureSegmentPlan] = []
    auto_qs_log: list[dict[str, Any]] = []
    user_qs_log: list[dict[str, Any]] = []
    k_map = kernels_by_slide or {}
    u_map = user_questions_by_slide or {}
    auto_inserts_used = 0
    total_slides = len(compiled.slides)
    llm_slide_plans = _director_plan_slides_llm(compiled, llm, student_state)
    session_used_patch_sigs: set[str] = set()
    session_used_param_keys: set[str] = set()
    session_prior_questions: list[str] = []

    for idx, sl in enumerate(compiled.slides):
        nxt_sl = compiled.slides[idx + 1] if idx + 1 < total_slides else None
        prereqs = _prereqs_for_slide(compiled.knowledge_graph, sl.slide_num)

        eq_cnt = len(sl.equations or [])
        body_cnt = len(sl.body_texts or [])
        g_comp = round(min(4.0, 0.5 + 0.35 * eq_cnt + 0.12 * body_cnt + (0.6 if sl.computable else 0.0)), 2)
        est_dur = round(max(9.0, min(22.0, 10.0 + 1.2 * eq_cnt + 0.5 * body_cnt)), 1)
        is_section_or_bridge = bool(
            sl.slide_type in ("toc", "section")
            or ("§" in str(sl.title or ""))
            or ("第" in str(sl.title or "") and "章" in str(sl.title or "") and eq_cnt <= 1)
            or (sl.slide_type in ("definition", "diagram", "example") and eq_cnt <= 2 and body_cnt <= 6)
        )
        if sl.slide_type == "cover":
            act, eng, ssrc, av, srole, av_why = "opening", "vidu", "studio_avatar", 1, "opening", "课程首页开场引入，安排讲师出镜建立课堂临场感"
            cands = ["vidu", "pillow_stepwise"]
        elif sl.slide_type == "summary":
            act, eng, ssrc, av, srole, av_why = "summary", "vidu", "studio_avatar", 1, "summary", "章节总结收尾，讲师出镜回顾全章主线"
            cands = ["vidu", "pillow_stepwise"]
        elif sl.slide_type == "table":
            act, eng, ssrc, av, srole, av_why = "compare_results", "pillow_stepwise", "original_slide", 0, "table", "表格信息密度高，隐藏讲师避免视觉干扰"
            cands = ["pillow_stepwise"]
        elif is_section_or_bridge:
            act, eng, ssrc, av, srole, av_why = "define_concept", "pillow_stepwise", "original_slide", 0, "section_bridge", "章节或概念过渡页，允许调度器按连续未出镜时长综合决策出镜"
            cands = ["pillow_stepwise", "vidu"]
        elif sl.slide_type in ("formula", "diagram", "algorithm", "example"):
            act, eng, ssrc, av, srole, av_why = (
                "derive_formula" if sl.slide_type == "formula" else "define_concept",
                "pillow_stepwise",
                "original_slide",
                0,
                "reading",
                "公式或例题推导密集，保持全屏板书无遮挡",
            )
            cands = ["pillow_stepwise"]
        else:
            act, eng, ssrc, av, srole, av_why = "define_concept", "pillow_stepwise", "original_slide", 0, "reading", "常规知识点逐行说明，保持全屏课件"
            cands = ["pillow_stepwise"]

        v_focus = "C3"
        need_cont = False
        need_pause = True
        dp_llm = llm_slide_plans.get(sl.slide_num)
        if dp_llm:
            act = dp_llm["teaching_action"]
            v_focus = dp_llm["visual_focus"]
            av_why = dp_llm["avatar_rationale"] or av_why
            need_cont = bool(dp_llm["needs_continuous_motion"])
            need_pause = bool(dp_llm["needs_digestion_pause"])
            # Preserve safety: dense formula/table slides never allow avatar distraction
            if sl.slide_type == "cover":
                srole, av, eng, cands = "opening", 1, "vidu", ["vidu", "pillow_stepwise"]
            elif sl.slide_type == "summary":
                srole, av, eng, cands = "summary", 1, "vidu", ["vidu", "pillow_stepwise"]
            elif sl.slide_type == "table" or eq_cnt >= 3:
                srole = "table" if sl.slide_type == "table" else "reading"
                av, eng, cands = 0, "pillow_stepwise", ["pillow_stepwise"]
            else:
                srole = dp_llm["scheduler_role"]
                if srole == "opening" and sl.slide_type != "cover":
                    srole = "section_bridge"
                av = int(dp_llm["show_avatar"])
                eng = dp_llm["recommended_engine"] if dp_llm["recommended_engine"] in ("vidu", "pillow_stepwise") else "pillow_stepwise"
                cands = [e for e in dp_llm["candidate_engines"] if e in ("vidu", "pillow_stepwise")] or [eng]
                if av == 1 and srole == "reading":
                    srole = "section_bridge"
                if srole == "section_bridge" and "vidu" not in cands:
                    cands.append("vidu")
                if "pillow_stepwise" not in cands:
                    cands.append("pillow_stepwise")
                ssrc = "studio_avatar" if eng == "vidu" else "original_slide"

        segments.append(
            LectureSegmentPlan(
                segment_id=f"s{sl.slide_num:02d}_main",
                parent_page=sl.slide_num,
                is_insert=False,
                insert_index=0,
                badge_text=str(sl.slide_num),
                slide_title=sl.title,
                slide_type=sl.slide_type,
                teaching_action=act,
                requested_engine=eng,
                scene_source=ssrc,
                show_avatar=av,
                question=f"讲解第 {sl.slide_num} 页：{sl.title}",
                question_source="lecture_main",
                prerequisite_slides=prereqs,
                rendered_orig_png=sl.rendered_png,
                scheduler_role=srole,
                graph_complexity=g_comp,
                est_dur_s=est_dur,
                allowed_candidate_engines=cands,
                avatar_rationale=av_why,
                visual_focus=v_focus,
                needs_continuous_motion=need_cont,
                preserve_canvas=False,
                needs_digestion_pause=need_pause,
            )
        )

        # 1. Explicit user-supplied follow-up questions attached to this slide
        ins_idx = 0
        for uq in u_map.get(sl.slide_num, []):
            ins_idx += 1
            badge = f"{sl.slide_num}+" if ins_idx == 1 else f"{sl.slide_num}+{ins_idx}"
            user_qs_log.append({"parent_page": sl.slide_num, "badge": badge, "question": uq, "question_source": "user_input"})
            asks_num_u, _ = question_contains_numeric_intervention_request(uq)
            segments.append(
                LectureSegmentPlan(
                    segment_id=f"s{sl.slide_num:02d}_user_{ins_idx}",
                    parent_page=sl.slide_num,
                    is_insert=True,
                    insert_index=ins_idx,
                    badge_text=badge,
                    slide_title=f"{sl.title} · 动态答疑",
                    slide_type=sl.slide_type,
                    teaching_action=("modify_parameter" if asks_num_u else "ask_question"),
                    requested_engine="manim",
                    scene_source="agent_generated",
                    show_avatar=0,
                    question=uq,
                    question_source="user_input",
                    insert_reason="响应学生临场追问",
                    resume_page=sl.slide_num + 1 if sl.slide_num < total_slides else sl.slide_num,
                    prerequisite_slides=prereqs,
                    rendered_orig_png=sl.rendered_png,
                    scheduler_role=("causal_demo" if asks_num_u else "turn_reply"),
                    graph_complexity=round(max(1.5, g_comp), 2),
                    est_dur_s=18.0,
                    allowed_candidate_engines=["manim", "pillow_stepwise"],
                    avatar_rationale="参数演示或深度答疑需完整展示公式、曲线与数值表，隐藏讲师",
                    visual_focus="C4",
                    needs_continuous_motion=True,
                    preserve_canvas=bool(asks_num_u),
                    needs_digestion_pause=True,
                )
            )

        # 2. Automatic dynamic follow-up insert on high-value computable/diagram/example slides
        has_uncompiled_warn = str(sl.unrecognized_warning or "").startswith(("vector_", "formula_uncompiled"))
        should_auto_insert = (
            (not has_uncompiled_warn)
            and sl.slide_type in ("formula", "diagram", "table", "algorithm", "example")
            and sl.computable
            and auto_inserts_used < max_auto_inserts
        )
        if should_auto_insert:
            ker = k_map.get(sl.slide_num)
            pqs = generate_dynamic_questions_for_slide(
                sl,
                next_slide=nxt_sl,
                kernel=ker,
                student_state=student_state,
                llm=llm,
                max_questions=1,
                strict_live_llm=strict_live_llm,
                used_patch_sigs=session_used_patch_sigs,
                used_param_keys=session_used_param_keys,
                prior_session_questions=session_prior_questions,
            )
            for pq in pqs:
                session_prior_questions.append(pq.question)
                if pq.suggested_patch:
                    session_used_patch_sigs.add(_patch_canonical_sig(pq.suggested_patch))
                    session_used_param_keys.update(pq.suggested_patch.keys())
                ins_idx += 1
                auto_inserts_used += 1
                badge = f"{sl.slide_num}+" if ins_idx == 1 else f"{sl.slide_num}+{ins_idx}"
                auto_qs_log.append(pq.to_dict())
                # Fix V8 bug #6: classify numeric intervention questions as modify_parameter even if suggested_patch needs upstream parse
                asks_num_a, _ = question_contains_numeric_intervention_request(pq.question)
                is_param_mod = bool(pq.suggested_patch) or asks_num_a
                req_eng = "manim" if (is_param_mod or sl.slide_type in ("formula", "diagram", "algorithm")) else "pillow_stepwise"
                cand_engs = ["manim"] if is_param_mod else (["manim", "pillow_stepwise", "vidu"] if req_eng == "manim" else ["pillow_stepwise", "vidu"])
                segments.append(
                    LectureSegmentPlan(
                        segment_id=f"s{sl.slide_num:02d}_auto_{ins_idx}",
                        parent_page=sl.slide_num,
                        is_insert=True,
                        insert_index=ins_idx,
                        badge_text=badge,
                        slide_title=f"{sl.title} · 动态演示",
                        slide_type=sl.slide_type,
                        teaching_action=("modify_parameter" if is_param_mod else "ask_question"),
                        requested_engine=req_eng,
                        scene_source=("agent_generated" if is_param_mod else "primitive_template"),
                        show_avatar=0,
                        question=pq.question,
                        question_source="auto_generated",
                        insert_reason=pq.rationale or "自动生成的深度动态演示插页",
                        resume_page=sl.slide_num + 1 if sl.slide_num < total_slides else sl.slide_num,
                        suggested_patch=pq.suggested_patch,
                        prerequisite_slides=prereqs,
                        rendered_orig_png=sl.rendered_png,
                        scheduler_role=("causal_demo" if is_param_mod else "turn_reply"),
                        graph_complexity=round(max(1.4, g_comp), 2),
                        est_dur_s=16.0,
                        allowed_candidate_engines=cand_engs,
                        avatar_rationale=("参数变化演示需保留全屏动态曲线与状态表，隐藏讲师" if is_param_mod else "概念追问可由全局调度器结合认知负荷和连贯性决策是否出镜"),
                        visual_focus=("C4" if is_param_mod else "C3"),
                        needs_continuous_motion=bool(is_param_mod),
                        preserve_canvas=bool(is_param_mod),
                        needs_digestion_pause=True,
                    )
                )

    # Always append a dedicated closing avatar summary if the deck's final slide wasn't already classified as summary
    if compiled.slides and compiled.slides[-1].slide_type != "summary":
        last_num = compiled.slides[-1].slide_num
        segments.append(
            LectureSegmentPlan(
                segment_id="closing_summary",
                parent_page=last_num,
                is_insert=False,
                insert_index=0,
                badge_text=str(last_num),
                slide_title=f"{compiled.course_title} · 课程总结",
                slide_type="summary",
                teaching_action="summary",
                requested_engine="vidu",
                scene_source="studio_avatar",
                show_avatar=1,
                question=f"总结《{compiled.course_title}》全章核心规律并收尾",
                question_source="lecture_main",
                rendered_orig_png=compiled.slides[-1].rendered_png,
                scheduler_role="summary",
                graph_complexity=1.0,
                est_dur_s=12.0,
                allowed_candidate_engines=["vidu", "pillow_stepwise"],
                avatar_rationale="全章结课总结，讲师出镜归纳主线并自然收尾",
                visual_focus="D4",
                needs_continuous_motion=False,
                preserve_canvas=False,
                needs_digestion_pause=True,
            )
        )

    return FullCoursePlan(
        source_pptx=compiled.source_pptx,
        course_title=compiled.course_title,
        total_orig_slides=total_slides,
        covered_orig_slides=[sl.slide_num for sl in compiled.slides],
        segments=segments,
        auto_generated_questions=auto_qs_log,
        user_input_questions=user_qs_log,
    )
