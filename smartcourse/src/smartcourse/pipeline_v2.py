"""Unified V2 Fail-Fast Course Execution Pipeline (Phases 1-7 / F01-F10).

Strictly 4 agents (CourseDirectorAgent, PedagogyLecturerAgent, VisualCodeAgent,
GestureEmbodimentAgent), zero hardcoded per-course question lists or slide indices,
5-layer real cache accounting, decoupled scene_source & timing_source, real SenseVoice
ASR audit, 5-stage fail-fast validation gates, and interactive SVG browser courseware.
"""
from __future__ import annotations

import json
import os
import re
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from smartcourse.agents import (
    AgentRegistry,
    CourseDirectorAgent,
    GestureEmbodimentAgent,
    LLMClient,
    PedagogyLecturerAgent,
    VisualCodeAgent,
)
from smartcourse.agents.base import clean_zh_text, extract_json_object
from smartcourse.contracts import (
    DualGraphKernel,
    SessionStateTree,
    build_bayes_module,
    build_gradient_descent_module,
    build_knapsack_module,
    build_matmul_module,
    build_mp_neuron_module,
    build_semantic_math_report,
    compile_course_pptx,
    detect_false_premise,
    parse_composite_interventions,
    parse_pptx_scene_graph,
    plan_full_course,
    resolve_contextual_reference,
)
from smartcourse.contracts.course_compiler import CompiledCourse, SlideCompilation
from smartcourse.contracts.pptx_theme import DeckTheme, extract_deck_theme, hex_to_rgb
from smartcourse.contracts.projector import tts_normalize
from smartcourse.renderers import (
    UnsupportedSlideObjectError,
    compose_lecture_mp4,
    export_interactive_html_deck,
    render_intro_card_mp4,
    render_manim_scene,
    render_outro_card_mp4,
    render_progressive_orig_slide,
    render_question_card_frames,
    render_stepwise_frames,
    render_vidu_clip,
    render_visual_plan_png,
    synth_outro_chime_wav,
    synthesize_beats_cosyvoice_remote,
    synthesize_beats_local_say,
    transcribe_offline_wav,
)
from smartcourse.runtime import (
    FiveLayerCache,
    RuleEngine,
    ValidationGateError,
    enforce_gate_or_stop,
    run_content_gate,
    run_final_package_gate,
    run_input_gate,
    run_post_render_gate,
    run_pre_render_gate_v2,
    optimize_visual_plan_with_feedback,
)
from smartcourse.runtime.validation_pipeline import (
    validate_question_bridge_gate,
    verify_semantic_inferences_and_targets,
)
from smartcourse.runtime.timing_binder import BeatSegment, estimate_zh_duration_s
from smartcourse.schemas import ExecutableStateModule, StudentState, TurnExecutionArtifact

DEFAULT_SC_ROOT = Path(__file__).resolve().parents[2]


def _build_slide_modules_and_trees(
    compiled: CompiledCourse,
) -> tuple[dict[int, ExecutableStateModule], dict[int, DualGraphKernel], dict[int, SessionStateTree], str]:
    """Build per-slide executable modules & state trees WITHOUT defaulting unknown domains to M-P neurons!"""
    domain = compiled.domain_inferred
    modules_by_slide: dict[int, ExecutableStateModule] = {}
    kernels_by_slide: dict[int, DualGraphKernel] = {}
    trees_by_slide: dict[int, SessionStateTree] = {}

    known_builders = {
        "neural_networks_mp": build_mp_neuron_module,
        "neural_networks_optimization": build_gradient_descent_module,
        "linear_algebra": build_matmul_module,
        "probability_statistics": build_bayes_module,
        "algorithms_dp": build_knapsack_module,
    }
    if domain in known_builders:
        shared_mod = known_builders[domain]()
        shared_ker = DualGraphKernel(shared_mod)
        shared_tree = SessionStateTree(shared_ker, initial_slide_num=1)
        shared_param_keys = set(shared_mod.params_schema.keys())
        shared_stems = {re.sub(r"[_0-9]+$", "", k.lower()) for k in shared_param_keys if re.sub(r"[_0-9]+$", "", k.lower())}
        _domain_alias_tokens = {
            "neural_networks_optimization": ("η", "eta", "lr", "学习率", "步长", "梯度下降", "收缩因子"),
            "neural_networks_mp": ("θ", "theta", "阈值", "权重", "阶跃", "神经元"),
            "linear_algebra": ("矩阵", "行列式", "det", "a00", "a11"),
            "probability_statistics": ("先验", "后验", "灵敏度", "特异度", "贝叶斯", "prior", "bayes"),
            "algorithms_dp": ("背包", "容量", "物品", "价值", "knapsack", "capacity"),
        }
        dom_toks = _domain_alias_tokens.get(domain, ())
        for sl in compiled.slides:
            # Even inside known STEM domains, if a slide defines its OWN genuinely distinct formula with variables
            # outside the shared domain kernel, honor that slide's own dynamically compiled ExecutableStateModule.
            # Never let a partial sub-formula (e.g. gw=2*w dropping lr/eta) shadow the complete shared domain kernel!
            slide_mod_dict = compiled.executable_modules.get(str(sl.slide_num))
            if isinstance(slide_mod_dict, dict):
                s_mod = ExecutableStateModule.from_dict(slide_mod_dict)
                s_keys = set(s_mod.params_schema.keys())
                s_stems = {re.sub(r"[_0-9]+$", "", k.lower()) for k in s_keys if re.sub(r"[_0-9]+$", "", k.lower())}
                sl_blob = " ".join(
                    [str(sl.title)]
                    + [str(x) for x in (sl.equations or [])]
                    + [str(x) for x in (sl.modifiable_variables or [])]
                ).lower()
                slide_uses_shared_domain = any(tok in sl_blob for tok in dom_toks)
                is_partial_subformula = (
                    (bool(s_stems) and s_stems.issubset(shared_stems))
                    or (slide_uses_shared_domain and len(s_keys) < len(shared_param_keys))
                )
                if s_keys and not s_keys.issubset(shared_param_keys) and not is_partial_subformula:
                    s_ker = DualGraphKernel(s_mod)
                    s_tree = SessionStateTree(s_ker, initial_slide_num=sl.slide_num)
                    modules_by_slide[sl.slide_num] = s_mod
                    kernels_by_slide[sl.slide_num] = s_ker
                    trees_by_slide[sl.slide_num] = s_tree
                    continue
            modules_by_slide[sl.slide_num] = shared_mod
            if sl.computable:
                kernels_by_slide[sl.slide_num] = shared_ker
            trees_by_slide[sl.slide_num] = shared_tree
        return modules_by_slide, kernels_by_slide, trees_by_slide, shared_mod.domain

    # Unknown / unseen course: instantiate EACH slide's OWN dynamically compiled ExecutableStateModule!
    # Never fabricate or fall back to an unrelated M-P neuron kernel on conceptual slides!
    for key_str, mod_dict in compiled.executable_modules.items():
        if str(key_str).isdigit():
            snum = int(key_str)
            s_mod = ExecutableStateModule.from_dict(mod_dict)
            s_ker = DualGraphKernel(s_mod)
            s_tree = SessionStateTree(s_ker, initial_slide_num=snum)
            modules_by_slide[snum] = s_mod
            kernels_by_slide[snum] = s_ker
            trees_by_slide[snum] = s_tree
    return modules_by_slide, kernels_by_slide, trees_by_slide, (domain or "general_stem")


def _is_readable_prose_clause(s: str) -> bool:
    """Reject broken multi-textbox fraction/symbol fragments (e.g. tab-separated '= - = 0 => ...') as standalone spoken prose."""
    t = str(s or "").strip()
    if len(t) < 6:
        return False
    if "\t" in t:
        return False
    if re.match(r"^[=＝−\-+⇒→∂€∑∫]", t):
        return False
    if "€" in t or "⇒" in t or "∂" in t:
        return False
    # Reject fragments whose majority of non-space tokens are isolated single-char math symbols/operators
    non_sp = re.sub(r"\s+", "", t)
    sym_cnt = sum(1 for ch in non_sp if ch in "=+-−*/^_|<>⇒→∂θΘηαβγλμσφ€()[]{}·×")
    if non_sp and (sym_cnt / float(len(non_sp))) > 0.35:
        return False
    return True


def _extract_complete_slide_sentence(
    body_texts: list[str] | None,
    teaching_goal: str,
    title: str,
    max_chars: int = 86,
) -> str:
    """Extract a complete, untruncated first substantive sentence/bullet from slide body without cutting mid-formula or mid-word."""
    candidates: list[str] = []
    for raw_b in (body_texts or []):
        s = str(raw_b or "").strip()
        if not s:
            continue
        # Split multi-bullet strings on newlines or bullet markers (never inside numbers/formulas)
        for part in re.split(r"[\n\r]+|\s*[•▪●◆]\s*", s):
            p = part.strip(" •·▪●◆-—")
            if _is_readable_prose_clause(p):
                candidates.append(p)
    if not candidates and teaching_goal:
        candidates.append(str(teaching_goal).strip())
    if not candidates:
        return str(title or "").strip()

    chosen = candidates[0]
    # Only join a trailing-colon lead-in with the next line if the next line is short readable prose (not a floating equation fragment)
    if (
        re.search(r"[：:]$", chosen)
        and len(candidates) >= 2
        and _is_readable_prose_clause(candidates[1])
        and len(re.findall(r"[A-Za-z\u4e00-\u9fff]{2,}", candidates[1])) >= 2
        and len(chosen) + len(candidates[1]) <= max_chars
    ):
        chosen = f"{chosen.rstrip('：: ')}：{candidates[1]}"
    chosen = chosen.rstrip(" ：:•·-—")

    if len(chosen) <= max_chars:
        return chosen

    # Trim ONLY at a real sentence/clause boundary OUTSIDE parentheses and brackets
    depth_p, depth_b = 0, 0
    best_cut = -1
    for idx, ch in enumerate(chosen[: max_chars + 1]):
        if ch in "(（":
            depth_p += 1
        elif ch in ")）":
            depth_p = max(0, depth_p - 1)
        elif ch in "[【":
            depth_b += 1
        elif ch in "]】":
            depth_b = max(0, depth_b - 1)
        elif depth_p == 0 and depth_b == 0 and idx >= 18:
            if ch in "。；;":
                best_cut = idx
                break
            if ch in "，," or (ch == "." and idx + 1 < len(chosen) and chosen[idx + 1] == " "):
                best_cut = idx
    if best_cut >= 18:
        return chosen[:best_cut].rstrip(" ，,。；;：:•·-—")
    # If a single formula/English sentence slightly exceeds max_chars, keep it whole up to 118 chars instead of cutting mid-word
    if len(chosen) <= 118:
        return chosen
    ws = chosen[:118].rfind(" ")
    return (chosen[:ws] if ws >= 40 else chosen[:118]).rstrip(" ，,。；;：:•·-—")


def _compose_orig_slide_narration(
    slide: SlideCompilation,
    compiled: CompiledCourse,
    llm: LLMClient | None,
    *,
    is_cover: bool = False,
    is_summary: bool = False,
    is_insert: bool = False,
    question: str = "",
    strict_live_llm: bool = False,
    prev_slide: SlideCompilation | None = None,
    next_slide: SlideCompilation | None = None,
    semantic_report: Any | None = None,
) -> tuple[str, list[BeatSegment], int, int, bool]:
    """Generate genuine multi-beat narration for ANY original PPTX slide (strict fail-fast when live LLM enabled)."""
    from smartcourse.runtime.validation_pipeline import strip_markdown_and_internal_tokens, verify_slide_formula_fidelity

    pt, ct = 0, 0
    beats_txt: list[str] = []
    fb_used = False

    if llm is not None and llm.enabled:
        sys_p = (
            "你是高校课程主讲教师（PedagogyLecturerAgent）。根据当前幻灯片截图、标题、正文、全部公式与视觉关系，"
            "编写 2 句简明清晰的课堂口播讲稿（每句 18~36 字，数字一律写阿拉伯数字如 0.75、1.0，禁止跨课程串词，禁止使用禁用套话，禁止出现 eval. 或 Markdown 星号 **）。\n"
            "公式与物理概念严谨性硬性要求：\n"
            "1. 严格区分有限差分的平均量（如含 Δt 或 Δx 的平均变化率）与取极限/求导得到的瞬时量（如不含有限增量 Δ 的导数结果）；绝不可把含 Δ 的平均变化率说成瞬时量或求导结果。\n"
            "2. 凡是口播中念出的几何约束或代数等式，必须与本页公式与图形代数等价（严禁调换等式中的斜边与直角边，严禁写反加减号或移项错误，例如 a² = c² - b² 等价于 a² + b² = c²）。\n"
            "3. 必须保留导数或变化率表达式中的负号与正方向说明，以及原始公式的物理单位（如 m、m/s、m/s²）。\n"
            "4. 严格区分标量与矢量概念：速度、位移、位矢、加速度是矢量；速率、路程是标量（平均速率等于路程与时间之比 Δs/Δt，瞬时速率等于路程对时间的导数或瞬时速度的大小 ds/dt=|dr/dt|）。严禁将速率或路程说成矢量，严禁把速度与速率混称为“均为矢量”，严禁将速率说成位移之比或未取模长的位矢导数。\n"
            "5. 准确区分正负号与加减速关系：当速度与加速度同号（同正或同负）时物体沿该方向做加速运动，切勿仅因加速度为负就误称减速运动；单位正交基矢点积结果为 1 或 0，严禁使用“非零即零”等空洞表述。\n"
            "严格只输出 JSON：{\"beats\": [\"第1句\", \"第2句\"]}。"
        )
        # Prioritize substantive multi-term equations so late equations on dense formula slides are NEVER truncated away!
        eq_ordered = sorted(
            list(dict.fromkeys(slide.equations)),
            key=lambda e: (1 if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,3}\s*=\s*-?\d+(?:\.\d+)?(?:[、，,\s]+-?\d+(?:\.\d+)?)*", str(e).strip()) else 0),
        )[:16]
        adj_ctx = ""
        if prev_slide is not None:
            adj_ctx += f"上一页（第 {prev_slide.slide_num} 页“{prev_slide.title}”）关键公式：{json.dumps(prev_slide.equations[:6], ensure_ascii=False)}\n"
        if next_slide is not None:
            adj_ctx += f"下一页（第 {next_slide.slide_num} 页“{next_slide.title}”）主题：{next_slide.title}\n"
        sem_block = ""
        if semantic_report is not None:
            from smartcourse.contracts.math_semantics import format_semantic_report_for_prompt

            sem_txt = format_semantic_report_for_prompt(semantic_report)
            if sem_txt:
                sem_block = f"结构化数学语义与 Python 实算结果（必须严格遵守并直接采用精确数值与单位）：\n{sem_txt}\n"
        img_p = Path(slide.rendered_png) if (slide.rendered_png and Path(slide.rendered_png).is_file()) else None
        base_usr_p = (
            f"课程：《{compiled.course_title}》\n"
            f"第 {slide.slide_num}/{compiled.slide_count} 页（类型：{slide.slide_type}）\n"
            f"标题：{slide.title}\n"
            f"正文：{json.dumps(slide.body_texts[:10], ensure_ascii=False)}\n"
            f"本页全部公式：{json.dumps(eq_ordered, ensure_ascii=False)}\n"
            f"视觉与结构关系：{json.dumps(slide.visual_relationships[:6], ensure_ascii=False)}\n"
            f"{adj_ctx}"
            f"{sem_block}"
            f"教学目标：{slide.teaching_goal}\n"
            + (
                f"学生针对第 {slide.slide_num} 页提出的追问：{question}\n"
                "要求：直接围绕学生追问展开严谨、清晰的针对性解答（结合本页公式与推导步骤说明原因，严禁重复原页概述讲稿）。"
                if (is_insert and question)
                else (
                    "要求：开场问好并自然引入左侧大屏展示的本章首页。"
                    if is_cover
                    else ("要求：回顾全章要点并自然收尾。" if is_summary else "要求：围绕本页核心概念与原页公式逐步准确讲解。")
                )
            )
        )
        usr_p = base_usr_p
        last_err = ""
        for _ in range(3):
            try:
                raw, u = llm.chat(sys_p, usr_p, image_path=img_p, temperature=0.15, max_tokens=1600)
                pt += u.prompt_tokens
                ct += u.completion_tokens
                js = extract_json_object(raw)
                cand = js.get("beats")
                if isinstance(cand, list):
                    cand_clean = [strip_markdown_and_internal_tokens(clean_zh_text(str(x))) for x in cand if str(x).strip()][:3]
                    if cand_clean:
                        joined_sub = " ".join(cand_clean)
                        joined_spk = " ".join(tts_normalize(x) for x in cand_clean)
                        ok_sub, _, v_sub = verify_slide_formula_fidelity(
                            text=joined_sub,
                            slide_equations=slide.equations,
                            slide_visual_relationships=slide.visual_relationships,
                            slide_body_texts=slide.body_texts,
                            field_name="subtitle_text",
                        )
                        ok_spk, _, v_spk = verify_slide_formula_fidelity(
                            text=joined_spk,
                            slide_equations=slide.equations,
                            slide_visual_relationships=slide.visual_relationships,
                            slide_body_texts=slide.body_texts,
                            field_name="spoken_text",
                        )
                        si_ok_s, _, si_v_s = verify_semantic_inferences_and_targets(
                            text=joined_sub,
                            field_name="subtitle_text",
                            semantic_report=semantic_report,
                            domain=compiled.domain_inferred,
                            is_asr=False,
                        )
                        si_ok_p, _, si_v_p = verify_semantic_inferences_and_targets(
                            text=joined_spk,
                            field_name="spoken_text",
                            semantic_report=semantic_report,
                            subtitle_text_for_tts=joined_sub,
                            domain=compiled.domain_inferred,
                            is_asr=False,
                        )
                        if ok_sub and ok_spk and si_ok_s and si_ok_p:
                            beats_txt = cand_clean
                            break
                        last_err = "; ".join((v_sub + v_spk + si_v_s + si_v_p)[:5])
                        usr_p = (
                            base_usr_p
                            + f"\n【上一次讲稿未通过公式忠实度校验，请严格修正】：{last_err}\n"
                            + f"请严格对照本页全部公式 {json.dumps(eq_ordered, ensure_ascii=False)} 重新编写 2 句准确讲稿，只输出 JSON。"
                        )
                        continue
                last_err = "empty_beats_json"
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
        if not beats_txt:
            fb_used = True
            if strict_live_llm:
                raise RuntimeError(f"Original slide narration strict live LLM failed on slide {slide.slide_num}: {last_err}")

    if not beats_txt:
        if is_cover:
            beats_txt = [
                clean_zh_text(f"同学们好，欢迎来到《{compiled.course_title}》，我们一起开启本节课程。"),
                clean_zh_text(f"本节共包含 {compiled.slide_count} 页核心内容，我们将结合动态演示逐步推导。"),
            ]
        elif is_summary:
            beats_txt = [
                clean_zh_text(f"回顾《{compiled.course_title}》全章，我们完成了核心原理与参数影响的验证。"),
                clean_zh_text("课后可以通过交互课件自由调节参数，巩固本节规律，本节到此结束。"),
            ]
        elif is_insert and question:
            rep_d = semantic_report.to_dict() if (semantic_report is not None and hasattr(semantic_report, "to_dict")) else (semantic_report if isinstance(semantic_report, dict) else None)
            tes = list(rep_d.get("target_evaluations") or []) if isinstance(rep_d, dict) else []
            avg_tes = [te for te in tes if "平均" in str(te.get("label", ""))]
            inst_tes = [te for te in tes if "瞬时" in str(te.get("label", ""))]
            if avg_tes and inst_tes:
                inst0 = inst_tes[0]
                u_v = f" {inst0.get('unit')}" if inst0.get("unit") else ""
                t_val = str(inst0.get("inputs", {}).get("t", "2"))
                avg_parts = [
                    f"取 Δt={te.get('inputs', {}).get('delta_t')} 时平均速度为 {te.get('display_value')}{u_v}"
                    for te in avg_tes[:3]
                ]
                beats_txt = [
                    clean_zh_text(f"在 t={t_val} 时，变速运动在有限时间间隔 Δt 内速度持续变化，因此平均速度仍依赖 Δt。"),
                    clean_zh_text(f"代入实算：{'；'.join(avg_parts)}，令 Δt 趋近于 0 得瞬时速度为 {inst0.get('display_value')}{u_v}。"),
                ]
            else:
                snippet = _extract_complete_slide_sentence(slide.body_texts, slide.teaching_goal, slide.title, max_chars=82)
                beats_txt = [
                    clean_zh_text(f"针对追问“{question[:44]}”，我们结合第 {slide.slide_num} 页核心推导来说明。"),
                    clean_zh_text(f"结合本页重点“{snippet}”，即可确定对应条件与结果。"),
                ]
        else:
            snippet = _extract_complete_slide_sentence(slide.body_texts, slide.teaching_goal, slide.title, max_chars=86)
            snippet = re.sub(r"^\s*[•·\-—]+\s*", "", str(snippet)).strip()
            clean_t = re.sub(r"^\s*(?:§\s*)?\d+(?:\.\d+)*\s*", "", str(slide.title or "")).strip() or slide.title
            filt_concepts: list[str] = []
            for c_raw in (slide.core_concepts or []):
                c_s = str(c_raw or "").strip(" •·-—\"'“”[](){}")
                if not (2 <= len(c_s) <= 12) or any(ch in c_s for ch in "[]{}<>\\=∂⇒€∑∫√"):
                    continue
                if c_s.endswith((":", "：", "+", "-", "若", "将", "当")):
                    continue
                if c_s in clean_t or c_s in snippet or snippet in c_s:
                    continue
                if any(c_s in prev or prev in c_s for prev in filt_concepts):
                    continue
                if filt_concepts and len(filt_concepts[-1]) >= 2 and filt_concepts[-1][-2:] == c_s[:2]:
                    continue
                filt_concepts.append(c_s)
                if len(filt_concepts) >= 2:
                    break
            if filt_concepts:
                b1_txt = f"现在来看第 {slide.slide_num} 页“{slide.title}”，本页重点梳理{'与'.join(filt_concepts)}。"
            else:
                b1_txt = f"现在来看第 {slide.slide_num} 页“{slide.title}”，下面逐条展开本页核心内容。"
            # Guard against duplicate consecutive 2-4 char Chinese words across clause boundaries
            b2_txt = f"{snippet}。" if (snippet and snippet not in b1_txt) else "请结合画面中的符号定义与逻辑关系逐步理解。"
            beats_txt = [clean_zh_text(b1_txt), clean_zh_text(b2_txt)]

    beats: list[BeatSegment] = []
    cur_t = 0.0
    for bi, txt in enumerate(beats_txt, start=1):
        tts_t = tts_normalize(txt)
        dur = max(2.2, estimate_zh_duration_s(tts_t))
        beats.append(
            BeatSegment(
                beat_id=f"b{bi}",
                target="orig_slide",
                intent="explain",
                raw_template=txt,
                subtitle_text=txt,
                tts_text=tts_t,
                audio_dur_s=round(dur, 3),
                pause_after_s=0.35,
                start_s=round(cur_t, 3),
                end_s=round(cur_t + dur + 0.35, 3),
                is_qualitative_flip=False,
                manim_run_time_s=0.0,
            )
        )
        cur_t += dur + 0.35
    return slide.title, beats, pt, ct, fb_used


def _fit_orig_slide_above_subtitle_band(
    orig_img: Image.Image,
    canvas_size: tuple[int, int],
    subtitle_top_y: int | None,
) -> Image.Image:
    """Fit an original slide cleanly above the reserved bottom subtitle band, preserving aspect ratio on matched edge background."""
    w, h = canvas_size
    src = orig_img.convert("RGB")
    if subtitle_top_y is None:
        return src.resize((w, h), Image.LANCZOS)
    avail_h = max(int(round(h * 0.84)), min(h - 84, int(subtitle_top_y) - 10))
    if avail_h >= h - 4:
        return src.resize((w, h), Image.LANCZOS)

    arr = np.array(src, dtype=np.uint8)
    edge_samples = np.concatenate(
        [
            arr[-min(16, arr.shape[0]) :, :, :].reshape(-1, 3),
            arr[:, : min(16, arr.shape[1]), :].reshape(-1, 3),
            arr[:, -min(16, arr.shape[1]) :, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_rgb = tuple(int(round(v)) for v in np.median(edge_samples, axis=0))
    ow, oh = src.size
    scale = min(w / float(max(1, ow)), avail_h / float(max(1, oh)))
    nw = max(1, int(round(ow * scale)))
    nh = max(1, int(round(oh * scale)))
    resized = src.resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGB", (w, h), bg_rgb)
    x_off = (w - nw) // 2
    y_off = max(0, (avail_h - nh) // 2)
    canvas.paste(resized, (x_off, y_off))
    return canvas


def _render_orig_slide_with_spotlight(
    orig_png: Path | str,
    out_png: Path | str,
    beat_timings: list[dict[str, Any]],
    total_dur_s: float,
    theme: DeckTheme,
    canvas_size: tuple[int, int] = (1920, 1080),
    fps: int = 24,
) -> list[np.ndarray]:
    """Render an original PPTX slide fitted cleanly above the reserved bottom subtitle safe band."""
    from smartcourse.renderers.pillow_renderer import build_subtitle_pill_overlay

    w, h = canvas_size
    pill_cache: dict[str, tuple[np.ndarray, np.ndarray, int, int] | None] = {}
    min_pill_y0: int | None = None
    for b in beat_timings:
        st = str(b.get("subtitle_text", ""))
        if st not in pill_cache:
            res = build_subtitle_pill_overlay(st, (w, h), theme=theme)
            if res is None:
                pill_cache[st] = None
            else:
                rgba, x0, y0 = res
                min_pill_y0 = y0 if min_pill_y0 is None else min(min_pill_y0, y0)
                pill_cache[st] = (rgba[:, :, :3].astype(np.float32), rgba[:, :, 3:4].astype(np.float32) / 255.0, x0, y0)

    raw_orig = Image.open(orig_png).convert("RGB")
    base = _fit_orig_slide_above_subtitle_band(raw_orig, (w, h), min_pill_y0)
    base.save(out_png)
    base_arr = np.array(base, dtype=np.uint8)
    nf = max(1, int(round(total_dur_s * fps)))

    def _active_sub(t_s: float) -> str:
        for b in beat_timings:
            if float(b.get("start_s", 0.0)) <= t_s <= float(b.get("end_s", 0.0)) + 1e-6:
                return str(b.get("subtitle_text", ""))
        return str(beat_timings[-1].get("subtitle_text", "")) if beat_timings else ""

    # Cache one composited frame per unique subtitle string (prevents O(nf) 1080p RAM explosion on 24-slide decks!)
    composited_by_sub: dict[str, np.ndarray] = {}
    for st_key, pill in pill_cache.items():
        if pill is None:
            composited_by_sub[st_key] = base_arr
            continue
        rgb_f, al_f, x0, y0 = pill
        ph, pw = rgb_f.shape[:2]
        fr = base_arr.copy()
        roi = fr[y0 : y0 + ph, x0 : x0 + pw].astype(np.float32)
        fr[y0 : y0 + ph, x0 : x0 + pw] = np.clip(rgb_f * al_f + roi * (1.0 - al_f), 0, 255).astype(np.uint8)
        composited_by_sub[st_key] = fr

    frames: list[np.ndarray] = [composited_by_sub.get(_active_sub(fi / float(max(1, fps))), base_arr) for fi in range(nf)]
    return frames


def _compute_logic_gate_facts(w: list[float], theta: float) -> dict[str, Any]:
    """Deterministically compute 4-combo 2-input truth table at exact current theta + valid AND/OR threshold ranges."""
    w1 = round(float(w[0]) if len(w) > 0 else 0.6, 4)
    w2 = round(float(w[1]) if len(w) > 1 else 0.5, 4)
    th = round(float(theta), 4)
    combos = [(0, 0), (1, 0), (0, 1), (1, 1)]
    rows = []
    activated: list[str] = []
    for x1, x2 in combos:
        z = round(w1 * x1 + w2 * x2, 4)
        y = 1 if z >= th - 1e-9 else 0
        rows.append({"x": [x1, x2], "z": z, "y": y, "satisfies_ge": (y == 1)})
        if y == 1:
            activated.append(f"({x1},{x2})")
    and_min_open = round(max(w1, w2), 4)
    and_max_closed = round(w1 + w2, 4)
    or_max_closed = round(min(w1, w2), 4)
    is_valid_and = (activated == ["(1,1)"])
    is_valid_or = (activated == ["(1,0)", "(0,1)", "(1,1)"])
    return {
        "w1": w1,
        "w2": w2,
        "theta": th,
        "four_combo_table": rows,
        "activated_combos": activated,
        "is_valid_and_at_current_theta": is_valid_and,
        "is_valid_or_at_current_theta": is_valid_or,
        "and_theta_min_open": and_min_open,
        "and_theta_max_closed": and_max_closed,
        "and_valid_interval_str": f"{and_min_open:g} < θ ≤ {and_max_closed:g}",
        "or_theta_min_open": 0.0,
        "or_theta_max_closed": or_max_closed,
        "or_valid_interval_str": f"0 < θ ≤ {or_max_closed:g}",
    }


def _build_logic_gate_truth_table_primitives(theta: float = 1.0, w1: float = 0.6, w2: float = 0.5) -> list[Any]:
    """Build complete 4-row AND/OR logic-gate truth table using ACTUAL live theta + computed valid ranges."""
    from smartcourse.contracts.primitives import DirectedComputeGraph, StepTracePanel, StructuredTableMatrix

    lg = _compute_logic_gate_facts([w1, w2], theta)
    and_lo, and_hi = lg["and_theta_min_open"], lg["and_theta_max_closed"]
    or_hi = lg["or_theta_max_closed"]
    rows = []
    for item in lg["four_combo_table"]:
        x1, x2 = item["x"]
        z = item["z"]
        y_cur = item["y"]
        y_and = 1 if (x1 == 1 and x2 == 1) else 0
        y_or = 1 if (x1 == 1 or x2 == 1) else 0
        rows.append([f"({x1}, {x2})", f"{z:g}", f"y={y_cur} (θ={theta:g})", f"AND={y_and} / OR={y_or}"])
    return [
        StepTracePanel(
            element_id="summary_panel",
            title="M-P 模型阈值判定与逻辑门范围",
            steps=[f"w1={w1:g}, w2={w2:g}, 当前 θ={theta:g}；有效 AND 区间 {and_lo:g}<θ≤{and_hi:g}，OR 区间 0<θ≤{or_hi:g}"],
            active_step_indices=[0],
            highlighted=True,
            preferred_aspect=3.4,
        ),
        DirectedComputeGraph(
            element_id="logic_graph",
            title="二输入逻辑门结构",
            subtitle=f"z = {w1:g}x1 + {w2:g}x2，θ={theta:g}",
            nodes=[
                {"id": "x1", "label": "x1∈{0,1}", "layer": 0, "role": "input"},
                {"id": "x2", "label": "x2∈{0,1}", "layer": 0, "role": "input"},
                {"id": "sum", "label": "Σ=w·x", "layer": 1, "role": "sum"},
                {"id": "th", "label": f"θ={theta:g}", "layer": 2, "role": "act"},
                {"id": "y", "label": "y∈{0,1}", "layer": 3, "role": "out"},
            ],
            edges=[
                {"id": "el1", "src": "x1", "dst": "sum", "label": f"w1={w1:g}"},
                {"id": "el2", "src": "x2", "dst": "sum", "label": f"w2={w2:g}"},
                {"id": "el3", "src": "sum", "dst": "th", "label": "z≥θ"},
                {"id": "el4", "src": "th", "dst": "y", "label": "阶跃"},
            ],
            highlighted_nodes=["th", "y"],
            highlighted=True,
        ),
        StructuredTableMatrix(
            element_id="truth_table",
            title=f"四组合真值表（当前 θ={theta:g} vs AND/OR 目标）",
            headers=["输入 (x1, x2)", "加权和 z", f"当前输出 (θ={theta:g})", "AND / OR 期望"],
            rows=rows,
            highlighted_rows=[i for i, r in enumerate(lg["four_combo_table"]) if r["y"] == 1],
            highlighted_cells=[(i, 2) for i, r in enumerate(lg["four_combo_table"]) if r["y"] == 1],
            highlighted=True,
            preferred_aspect=3.1,
        ),
    ]


def _pptx_structural_signature(pptx_path: Path) -> list[list[Any]]:
    """Build deterministic structural signature of a .pptx archive (entry names, sizes, timestamps) without hashing."""
    import zipfile as _zf

    sig: list[list[Any]] = []
    try:
        with _zf.ZipFile(pptx_path, "r") as zf:
            for zi in sorted(zf.infolist(), key=lambda x: x.filename):
                sig.append([zi.filename, int(zi.file_size), int(zi.compress_size), list(zi.date_time)])
    except Exception:
        sig.append(["raw_file", int(pptx_path.stat().st_size), int(pptx_path.stat().st_mtime_ns)])
    return sig


def run_compiled_course_session(
    *,
    session_id: str,
    pptx_path: Path | str,
    runtime_dir: Path | str,
    existing_slides_dir: Path | str | None = None,
    user_questions_by_slide: dict[int, list[str]] | None = None,
    use_live_llm: bool = False,
    tts_mode: str = "estimate",
    enable_manim: bool = False,
    enable_vidu: bool = False,
    compose_mp4: bool = False,
    enable_student_voice: bool = False,
    require_real_asr: bool = False,
    strict_fail_fast: bool = True,
    max_auto_inserts: int = 3,
    gpu_index: str = "0",
    config_path: Path | str | None = None,
    profile_path: Path | str | None = None,
    studio_profile_path: Path | str | None = None,
    student_level: str = "intermediate",
    student_responses_path: Path | str | None = None,
    resume_existing: bool = False,
    enable_question_bridge: bool = True,
    allow_shared_gpu: bool = False,
    reuse_compiled_course_from: Path | str | None = None,
    reuse_verified_avatar_from: Path | str | None = None,
) -> dict[str, Any]:
    """Compile any .pptx, execute all slides + dynamic inserts with 4 agents, 5-stage fail-fast gates & 5-layer cache."""
    from smartcourse.contracts.studio_profile import load_studio_profile

    session_t0 = time.perf_counter()
    cfg_p = Path(config_path) if config_path else (DEFAULT_SC_ROOT / "configs" / "default_config.json")
    cfg = json.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.is_file() else {}
    miyun_cfg = cfg.get("miyun", {})
    prof_p = Path(profile_path) if profile_path else (DEFAULT_SC_ROOT / "configs" / "render_profile.json")
    prof = json.loads(prof_p.read_text(encoding="utf-8")) if prof_p.is_file() else {}
    base_dir_p = Path(
        os.environ.get("SMARTCOURSE_ASSETS_ROOT")
        or str(miyun_cfg.get("base_dir") or "/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-digital-human-20261221")
    )
    studio_prof = load_studio_profile(
        studio_profile_path,
        sc_root=DEFAULT_SC_ROOT,
        base_dir=base_dir_p,
        miyun_cfg=miyun_cfg,
    )
    default_preset = str(prof.get("default_preset", "offline_hd"))
    preset_cfg = prof.get("presets", {}).get(default_preset, {})
    out_w, out_h = preset_cfg.get("output_resolution", [1920, 1080])
    container_fps = int(prof.get("container_fps", 24))
    step_fps = int(preset_cfg.get("profiles", {}).get("stepwise", {}).get("render_fps", 12))

    rt = Path(runtime_dir)
    sess_dir = rt / "sessions" / session_id
    tmp_dir = rt / "tmp" / session_id
    if (use_live_llm or compose_mp4) and (not resume_existing) and sess_dir.exists() and any(sess_dir.iterdir()):
        raise FileExistsError(
            f"Refusing to overwrite existing session directory {sess_dir}; preserve prior artifacts and pass a new independent session_id (or pass --resume to explicitly resume)."
        )
    cache = FiveLayerCache(rt / "five_layer_cache")
    rules = RuleEngine(rt / "rules")
    sess_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    (sess_dir / "run_inputs.json").write_text(
        json.dumps(
            {
                "session_id": session_id,
                "pptx_path": str(pptx_path),
                "existing_slides_dir": str(existing_slides_dir) if existing_slides_dir else None,
                "user_questions_by_slide": user_questions_by_slide or {},
                "use_live_llm": use_live_llm,
                "tts_mode": tts_mode,
                "enable_manim": enable_manim,
                "enable_vidu": enable_vidu,
                "compose_mp4": compose_mp4,
                "enable_student_voice": enable_student_voice,
                "enable_question_bridge": enable_question_bridge,
                "question_bridge_mode": ("agent_decided" if enable_question_bridge else "disabled"),
                "require_real_asr": require_real_asr,
                "strict_fail_fast": strict_fail_fast,
                "resume_existing": resume_existing,
                "max_auto_inserts": max_auto_inserts,
                "gpu_index": gpu_index,
                "allow_shared_gpu": allow_shared_gpu,
                "reuse_compiled_course_from": str(reuse_compiled_course_from) if reuse_compiled_course_from else None,
                "reuse_verified_avatar_from": str(reuse_verified_avatar_from) if reuse_verified_avatar_from else None,
                "student_level": student_level,
                "config_path": str(cfg_p),
                "profile_path": str(prof_p),
                "studio_profile_path": str(studio_profile_path) if studio_profile_path else None,
                "studio_profile": studio_prof.to_dict(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # --- Stage 1: Input Gate (Fail-Fast) ---
    req_execs: dict[str, str | Path] = {}
    if enable_manim and miyun_cfg.get("manim_python"):
        req_execs["manim_python"] = miyun_cfg["manim_python"]
    if enable_vidu and miyun_cfg.get("vidu_worker"):
        req_execs["vidu_worker"] = miyun_cfg["vidu_worker"]
    if tts_mode == "cosyvoice3" and miyun_cfg.get("cosyvoice_python"):
        req_execs["cosyvoice_python"] = miyun_cfg["cosyvoice_python"]
    in_gate = run_input_gate(runtime_dir=rt, pptx_path=pptx_path, required_executables=req_execs)
    enforce_gate_or_stop(in_gate, save_path=sess_dir / "input_gate.json", failure_dir=sess_dir / "failures")

    # --- Stage 1b: Fail-Closed Single-GPU Admission Preflight (Non-Preemption + OOM Guard) ---
    if enable_vidu or tts_mode == "cosyvoice3":
        from smartcourse.runtime.gpu_guard import GpuAdmissionError, admit_single_gpu_workload

        preflight_wl = "vidu_s3" if enable_vidu else "cosyvoice3"
        planned_co_res = ["qwen4_strata"] if use_live_llm else []
        try:
            admit_single_gpu_workload(
                requested_gpu=str(gpu_index),
                workload=preflight_wl,
                clip_dur_s=16.0,
                co_resident_workloads=planned_co_res,
                allow_gpu_switch=False,
                allow_shared_gpu=bool(allow_shared_gpu),
                save_report_path=sess_dir / "gpu_admission_preflight.json",
            )
        except GpuAdmissionError as exc:
            if exc.decision is not None:
                exc.decision.save(sess_dir / "failures" / "failure_gpu_admission_preflight.json")
            raise

    # Initialize strictly 4 agents
    llm_cfg = cfg.get("llm", {})
    llm = LLMClient(
        base_url=str(os.environ.get("SMARTCOURSE_LLM_BASE_URL") or llm_cfg.get("base_url", "http://127.0.0.1:17900/v1/chat/completions")),
        model=str(llm_cfg.get("model", "qwen4-35b-a3b-ultra")),
        timeout_s=float(llm_cfg.get("timeout_s", 180.0)),
        enabled=use_live_llm,
    )
    director = CourseDirectorAgent(llm=llm, bkt_params=cfg.get("bkt"))
    lecturer = PedagogyLecturerAgent(llm=llm)
    visual = VisualCodeAgent(llm=llm, rule_engine=rules, trace_jsonl_path=rt / "traces.jsonl")
    gesture = GestureEmbodimentAgent(llm=llm)
    registry = AgentRegistry()
    for ag in (director, lecturer, visual, gesture):
        registry.register(ag)

    # --- Course Compilation (Layer 1 Cache — structural PPTX content key, zero name/size-only collision!) ---
    pptx_p = Path(pptx_path).resolve()
    pptx_st = pptx_p.stat()
    course_cache_key = {
        "pptx": str(pptx_p),
        "size": int(pptx_st.st_size),
        "mtime_ns": int(pptx_st.st_mtime_ns),
        "struct_sig": _pptx_structural_signature(pptx_p),
        "existing_slides_dir": str(Path(existing_slides_dir).resolve()) if existing_slides_dir else None,
        "live_vlm": use_live_llm,
        "schema": "v11",
    }
    hit_c, cached_course_info = cache.lookup("course", course_cache_key)
    reused_compiled_ok = False
    compiled: CompiledCourse | None = None
    if reuse_compiled_course_from:
        rc_p = Path(reuse_compiled_course_from)
        if rc_p.is_dir():
            rc_p = rc_p / "compiled_course.json"
        if rc_p.is_file():
            cand_cc = CompiledCourse.load(rc_p)
            from pptx import Presentation as _PptxPres

            actual_n_slides = len(_PptxPres(str(pptx_p)).slides)
            if len(cand_cc.slides) == actual_n_slides and Path(cand_cc.source_pptx).name == pptx_p.name:
                all_pngs_ok = all(sl.rendered_png and Path(sl.rendered_png).is_file() for sl in cand_cc.slides)
                if all_pngs_ok:
                    compiled = cand_cc
                    reused_compiled_ok = True
    if not reused_compiled_ok:
        if hit_c and cached_course_info and Path(cached_course_info["compiled_json"]).is_file():
            compiled = CompiledCourse.load(cached_course_info["compiled_json"])
        else:
            t_comp = time.perf_counter()
            compiled = compile_course_pptx(
                pptx_p,
                sess_dir / "compiled",
                llm=llm if use_live_llm else None,
                existing_slides_dir=existing_slides_dir,
                canvas_size=(out_w, out_h),
            )
            cache.store(
                "course",
                course_cache_key,
                {"compiled_json": str(sess_dir / "compiled" / "compiled_course.json")},
                llm_calls=len(compiled.slides) if use_live_llm else 0,
                gpu_seconds=time.perf_counter() - t_comp,
            )
    assert compiled is not None
    # Load strictly gate-verified non-insert studio avatar clips if requested (never expired/failed/insert turns!)
    verified_avatar_by_key: dict[tuple[int, str], dict[str, Any]] = {}
    verified_avatar_by_page: dict[int, dict[str, Any]] = {}
    if reuse_verified_avatar_from and (not enable_vidu):
        rv_root = Path(reuse_verified_avatar_from)
        if rv_root.is_dir():
            for art_p in sorted(rv_root.glob("turn_*/artifact.json")):
                td_prev = art_p.parent
                cg_p = td_prev / "content_gate.json"
                pg_p = td_prev / "post_render_gate.json"
                vid_p = td_prev / "vidu_avatar.mp4"
                if not (cg_p.is_file() and pg_p.is_file() and vid_p.is_file()):
                    continue
                try:
                    art_d = json.loads(art_p.read_text(encoding="utf-8"))
                    cg_d = json.loads(cg_p.read_text(encoding="utf-8"))
                    pg_d = json.loads(pg_p.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if art_d.get("is_insert"):
                    continue
                if not (cg_d.get("passed") and pg_d.get("passed")):
                    continue
                v_aud = (pg_d.get("checks") or {}).get("vidu_post_audit") or {}
                if not v_aud.get("passed"):
                    continue
                wav_ref = (pg_d.get("artifact_refs") or {}).get("audio_wav")
                if not wav_ref or not Path(wav_ref).is_file():
                    wav_ref = str(td_prev / "audio" / "merged_turn.wav")
                if not wav_ref or not Path(wav_ref).is_file():
                    continue
                v_checks = v_aud.get("checks") or {}
                p_num = int(art_d.get("parent_page") or 0)
                t_act = str(art_d.get("teaching_action") or "")
                entry = {
                    "parent_page": p_num,
                    "teaching_action": t_act,
                    "mp4_path": str(vid_p),
                    "wav_path": str(wav_ref),
                    "subtitle_text": str(art_d.get("subtitle_text") or ""),
                    "spoken_text": str(art_d.get("spoken_text") or ""),
                    "beat_timings": list(art_d.get("beat_timings") or []),
                    "source_turn_dir": str(td_prev),
                    "vidu_result": {
                        "ok": True,
                        "mp4_path": str(vid_p),
                        "actual_fps": float(((pg_d.get("checks") or {}).get("rendered_video_exists") or {}).get("actual_fps") or 24.0),
                        "gaze_stability": dict(v_checks.get("gaze_stability") or {"gaze_stable": True}),
                        "motion_score": dict(v_checks.get("motion_score") or {"mean_diff": 2.0}),
                        "reused_verified_from": str(td_prev),
                    },
                }
                if p_num > 0:
                    verified_avatar_by_key[(p_num, t_act)] = entry
                    verified_avatar_by_page.setdefault(p_num, entry)
    # Deliverable #2: mirror compiled_course.json and native PPTX scene graph at session root
    (sess_dir / "compiled_course.json").write_text(json.dumps(compiled.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    deck_scene_graph = parse_pptx_scene_graph(pptx_p, media_out_dir=sess_dir / "compiled" / "pptx_media")
    (sess_dir / "pptx_scene_graph.json").write_text(
        json.dumps(deck_scene_graph.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    scene_graph_by_slide = {sg.slide_num: sg for sg in deck_scene_graph.slides}

    strict_live = bool(strict_fail_fast and use_live_llm)
    theme = DeckTheme.from_dict(compiled.theme)
    modules_by_slide, kernels_by_slide, trees_by_slide, primary_domain = _build_slide_modules_and_trees(compiled)
    # Primary state tree for session summary export (first available slide tree, if any)
    primary_tree: SessionStateTree | None = next(iter(trees_by_slide.values()), None)

    # Strict observation policy: per-concept mastery starts UNKNOWN until active responses are supplied
    cur_student = StudentState(
        student_id=f"stu_{session_id}",
        math_level=student_level,  # type: ignore[arg-type]
        mastery={},
    )
    primary_kernel = next(iter(kernels_by_slide.values()), None)
    cur_student = director.update_student_state(cur_student, concepts=[primary_domain], correct_obs=None)
    student_responses_applied: list[dict[str, Any]] = []
    if student_responses_path and Path(student_responses_path).is_file():
        raw_sr = json.loads(Path(student_responses_path).read_text(encoding="utf-8"))
        sr_items = raw_sr if isinstance(raw_sr, list) else list(raw_sr.get("responses") or [])
        for item in sr_items:
            if not isinstance(item, dict):
                continue
            cid = str(item.get("concept_id") or primary_domain)
            corr = item.get("correct")
            hints_n = int(item.get("hints_used", 0))
            misc = item.get("misconception")
            obs_src = str(item.get("observation_source") or "real_student_submission")
            cur_student = director.update_student_state(
                cur_student,
                concepts=[cid],
                correct_obs=(bool(corr) if corr is not None else None),
                misconception=(str(misc) if misc else None),
                hints_used=hints_n,
                observation_source=obs_src,
                kernel=primary_kernel,
            )
            student_responses_applied.append(
                {
                    "concept_id": cid,
                    "correct": corr,
                    "hints_used": hints_n,
                    "misconception": misc,
                    "observation_source": obs_src,
                }
            )
    (sess_dir / "student_personalization_state.json").write_text(
        json.dumps(
            {
                "student_responses_path": str(student_responses_path) if student_responses_path else None,
                "responses_applied_count": len(student_responses_applied),
                "responses_applied": student_responses_applied,
                "student_state": cur_student.to_dict(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # --- Full-Deck Orchestration (Covers 100% of slides dynamically!) ---
    course_plan = plan_full_course(
        compiled,
        kernels_by_slide=kernels_by_slide,
        user_questions_by_slide=user_questions_by_slide,
        student_state=cur_student,
        llm=llm if use_live_llm else None,
        max_auto_inserts=max_auto_inserts,
        strict_live_llm=strict_live,
    )
    (sess_dir / "course_plan.json").write_text(json.dumps(course_plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    def _query_gpu_snapshot(target_gpu: str) -> Any:
        from smartcourse.runtime.gpu_guard import GpuTelemetryUnavailableError, query_gpu_telemetry

        req_str = str(target_gpu).split(",")[0].strip()
        if not req_str.isdigit():
            raise GpuTelemetryUnavailableError(f"Invalid GPU index: {target_gpu!r}")
        req_i = int(req_str)
        snaps = query_gpu_telemetry()
        for s in snaps:
            if s.index == req_i:
                return s
        raise GpuTelemetryUnavailableError(f"Requested GPU {req_i} missing from nvidia-smi telemetry")

    def _measure_wav_dur_s(wav_p: str | Path | None, fallback_s: float) -> float:
        import wave as _w

        if not wav_p or not Path(wav_p).is_file():
            return round(float(fallback_s), 3)
        try:
            with _w.open(str(wav_p), "rb") as wf:
                sr = max(1, wf.getframerate())
                return round(wf.getnframes() / float(sr), 3)
        except Exception:
            return round(float(fallback_s), 3)

    def _extend_wav_trailing_silence(wav_p: str | Path, extra_s: float) -> float:
        import wave as _w

        p = Path(wav_p)
        if not p.is_file() or extra_s <= 0.02:
            return _measure_wav_dur_s(p, 0.0)
        with _w.open(str(p), "rb") as wf:
            params = wf.getparams()
            raw = wf.readframes(wf.getnframes())
        sr = max(1, params.framerate)
        bpf = max(1, params.nchannels * params.sampwidth)
        pad_frames = int(round(extra_s * sr))
        new_raw = raw + bytes(pad_frames * bpf)
        with _w.open(str(p), "wb") as wf:
            wf.setparams(params)
            wf.writeframes(new_raw)
        return round((len(new_raw) // bpf) / float(sr), 3)

    artifacts: list[TurnExecutionArtifact] = []
    video_segments: list[dict[str, Any]] = []
    prev_boxes: dict[str, list[float]] | None = None
    slide_by_num = {s.slide_num: s for s in compiled.slides}
    badge_themes: dict[str, DeckTheme] = {}
    turn_payload_dicts: list[dict[str, Any]] = []
    voice_id = f"{studio_prof.studio_id}|{studio_prof.teacher_prompt_wav}|{studio_prof.teacher_tts_instruction[:36]}"
    theme_sig = {"bg": theme.native_style.get("bg"), "primary": theme.native_style.get("chrome_primary"), "mode": theme.get_style_contract().get("card_container_mode")}
    init_mastery, _init_mastery_src = cur_student.get_mastery_for_scheduler(primary_domain)

    # =========================================================================
    # STAGES 3 & 4: Upstream Math Execution Gate, Visual Pre-Schedule Assessment,
    # Lecturer Scripts, Real Teacher + Student + Agent-Decided Bridge Audio & Real ASR
    # =========================================================================
    prepared_turns: list[dict[str, Any]] = []
    math_execution_records: list[dict[str, Any]] = []
    audio_timeline_records: list[dict[str, Any]] = []
    agent_bridge_count = 0
    live_used_patch_sigs: set[str] = set()
    live_used_param_keys: set[str] = set()
    live_prior_questions: list[str] = []
    for turn_idx, seg_plan in enumerate(course_plan.segments):
        t0 = time.perf_counter()
        turn_llm_calls_start = llm.usage.calls
        agent_requested_engine = str(seg_plan.requested_engine)
        turn_dir = sess_dir / f"turn_{turn_idx:02d}"
        turn_dir.mkdir(parents=True, exist_ok=True)
        sl_comp = slide_by_num.get(seg_plan.parent_page, compiled.slides[0])
        stu_before = cur_student.to_dict()
        turn_fallback_used = False

        # Resolve per-slide executable module & state tree (None for purely conceptual slides on unknown courses!)
        cur_mod: ExecutableStateModule | None = modules_by_slide.get(seg_plan.parent_page)
        cur_tree: SessionStateTree | None = trees_by_slide.get(seg_plan.parent_page)
        cur_kernel: DualGraphKernel | None = cur_tree.kernel if cur_tree is not None else None

        # Determine if this segment is an original PPTX narration slide vs a dynamic interactive/insert turn
        is_orig_slide_turn = (not seg_plan.is_insert) and seg_plan.scene_source in ("original_slide", "studio_avatar") and seg_plan.slide_type in ("cover", "toc", "section", "definition", "diagram", "example", "formula", "table", "summary", "algorithm")
        is_logic_gate_turn = (
            compiled.domain_inferred == "neural_networks_mp"
            and seg_plan.is_insert
            and any(k in (sl_comp.title + " " + seg_plan.question + " " + " ".join(sl_comp.body_texts)) for k in ("工作流程", "逻辑门", "AND", "OR", "真值表"))
        )

        # Resolve contextual references, composite multi-condition interventions & Layer 2 Math Cache (TRUE reuse + real CPU timing!)
        theta_before_turn: dict[str, Any] = deepcopy(cur_tree.current.theta) if cur_tree is not None else {}
        derived_before_turn: dict[str, Any] = deepcopy(cur_tree.current.derived_d) if cur_tree is not None else {}
        regimes_before_turn: dict[str, bool] = deepcopy(cur_tree.current.regimes_r) if cur_tree is not None else {}
        false_prem_det = False
        false_prem_reason = ""
        dec_patch: dict[str, Any] = dict(seg_plan.suggested_patch)
        req_interventions: list[dict[str, Any]] = []
        evaluated_scenarios: list[dict[str, Any]] = []
        dec_pt, dec_ct = 0, 0
        focus_cell = str(seg_plan.visual_focus or "C3")
        upstream_resolution_used = False
        upstream_resolution_method = ""
        upstream_op_type = ""
        is_hypothetical_branch = False
        math_cache_hit = False
        question_operation_type = "concept_only"

        if cur_mod is not None and cur_tree is not None and cur_kernel is not None:
            if not seg_plan.is_insert:
                # Original lecture slide narration MUST NEVER silently mutate session math parameters!
                ctx_res = resolve_contextual_reference("", cur_tree)
                dec_patch = {}
                req_interventions = []
            else:
                from smartcourse.contracts.state_history import (
                    question_contains_numeric_intervention_request,
                    question_requests_parameter_intervention,
                )

                # If this is an auto-generated question and prior turns mutated live state since initial planning,
                # regenerate the question against LIVE cur_kernel state (prevents stale theta=1.0 citation when live theta=0.4!).
                if seg_plan.question_source == "auto_generated" and cur_tree.current.theta != cur_mod.initial_theta:
                    from smartcourse.contracts.course_orchestrator import (
                        _patch_canonical_sig,
                        generate_dynamic_questions_for_slide,
                    )

                    next_sl_c = slide_by_num.get(seg_plan.parent_page + 1)
                    live_qs = generate_dynamic_questions_for_slide(
                        sl_comp,
                        next_slide=next_sl_c,
                        kernel=cur_kernel,
                        state_tree=cur_tree,
                        student_state=cur_student,
                        llm=(llm if use_live_llm else None),
                        max_questions=1,
                        strict_live_llm=strict_live,
                        used_patch_sigs=live_used_patch_sigs,
                        used_param_keys=live_used_param_keys,
                        prior_session_questions=live_prior_questions,
                    )
                    if live_qs:
                        seg_plan.question = live_qs[0].question
                        seg_plan.suggested_patch = dict(live_qs[0].suggested_patch)
                        dec_patch = dict(live_qs[0].suggested_patch)
                        live_prior_questions.append(seg_plan.question)
                        if dec_patch:
                            live_used_patch_sigs.add(_patch_canonical_sig(dec_patch))
                            live_used_param_keys.update(dec_patch.keys())
                ctx_res = resolve_contextual_reference(seg_plan.question, cur_tree)
                false_prem_det = ctx_res.false_premise_detected
                false_prem_reason = ctx_res.false_premise_reason
                if ctx_res.operation == "modify" and ctx_res.patch:
                    dec_patch = dict(ctx_res.patch)

                req_interventions = parse_composite_interventions(seg_plan.question, cur_tree.current.theta, cur_mod.params_schema)
                dec = director.plan_turn(seg_plan.question, cur_kernel, cur_student, strict_live_llm=strict_live)
                dec_pt, dec_ct = dec.prompt_tokens, dec.completion_tokens
                focus_cell = dec.focus_cell
                if dec.fallback_used:
                    turn_fallback_used = True
                if req_interventions:
                    # Prefer explicit parsed interventions from the actual question (prevents unrequested weight drift!)
                    dec_patch = dict(req_interventions[0])
                elif not dec_patch and dec.delta_theta:
                    dec_patch = dict(dec.delta_theta)
                # Strip unrelated parameter mutations from purely conceptual questions (prevents V4 turn_08!)
                if dec_patch and not req_interventions and ctx_res.operation == "noop":
                    ok_pi, _ = question_requests_parameter_intervention(seg_plan.question, cur_mod.params_schema, dec_patch)
                    if not ok_pi:
                        dec_patch = {}

                # --- P0-3 Hard Upstream Parameter Resolution & Blocking Gate (Eliminates V8-class silent empty patches!) ---
                needs_num_op, _ = question_contains_numeric_intervention_request(seg_plan.question)
                if needs_num_op and not dec_patch and not req_interventions and ctx_res.operation not in ("undo", "checkout"):
                    up_res = director.resolve_parameter_intervention_upstream(
                        seg_plan.question,
                        cur_kernel,
                        slide_title=sl_comp.title,
                        slide_equations=sl_comp.equations,
                        slide_body_texts=sl_comp.body_texts[:8],
                        strict_live_llm=strict_live,
                    )
                    dec_pt += int(up_res.get("prompt_tokens", 0))
                    dec_ct += int(up_res.get("completion_tokens", 0))
                    upstream_resolution_method = str(up_res.get("method", ""))
                    upstream_op_type = str(up_res.get("operation_type", ""))
                    is_hypothetical_branch = bool(up_res.get("is_hypothetical", False))
                    if up_res.get("resolved") and up_res.get("interventions"):
                        req_interventions = [dict(x) for x in up_res["interventions"]]
                        dec_patch = dict(req_interventions[0])
                        upstream_resolution_used = True
                        seg_plan.teaching_action = "modify_parameter"
                        seg_plan.scheduler_role = "causal_demo"
                        if seg_plan.requested_engine != "manim":
                            seg_plan.requested_engine = "manim"
                            agent_requested_engine = "manim"
                    elif upstream_op_type not in ("concept_only", "false_premise"):
                        from smartcourse.runtime.validation_pipeline import StageGateReport

                        enforce_gate_or_stop(
                            StageGateReport(
                                stage="math_execution_gate",
                                passed=False,
                                checks={
                                    "question": seg_plan.question,
                                    "params_schema": cur_mod.params_schema,
                                    "upstream_resolution": up_res,
                                },
                                violations=[
                                    f"unparsed_numeric_intervention_blocked_upstream:slide={seg_plan.parent_page}:question={seg_plan.question[:60]}"
                                ],
                            ),
                            save_path=turn_dir / "math_execution_gate.json",
                            failure_dir=sess_dir / "failures",
                        )

                if dec_patch and not needs_num_op and ctx_res.operation == "noop":
                    ok_pi2, _ = question_requests_parameter_intervention(seg_plan.question, cur_mod.params_schema, dec_patch)
                    if not ok_pi2:
                        dec_patch = {}
                        req_interventions = []
                if dec_patch and seg_plan.teaching_action == "ask_question":
                    seg_plan.teaching_action = "modify_parameter"
                    seg_plan.scheduler_role = "causal_demo"
                if dec_patch and seg_plan.is_insert and not is_logic_gate_turn:
                    seg_plan.scene_source = "agent_generated"
                if not req_interventions and dec_patch:
                    req_interventions = [dict(dec_patch)]

                # Classify question operation type explicitly for math_execution.json
                if any(tok in seg_plan.question for tok in ("假设仅", "仅假设", "如果临时", "假如不改变原状态")):
                    is_hypothetical_branch = True
                if false_prem_det:
                    question_operation_type = "false_premise"
                elif ctx_res.operation in ("undo", "checkout"):
                    question_operation_type = "state_rollback"
                elif len(req_interventions) >= 2:
                    question_operation_type = "composite_multi_scenario"
                elif is_hypothetical_branch and dec_patch:
                    question_operation_type = "hypothetical_branch"
                elif upstream_op_type == "parameter_delta" or (
                    dec_patch
                    and bool(re.search(r"(增加|提高|增大|加上|减少|降低|减小|减去)(?!到|至|成|为|=)\s*-?\d", seg_plan.question))
                ):
                    question_operation_type = "parameter_delta"
                elif dec_patch:
                    question_operation_type = "absolute_assignment"
                else:
                    question_operation_type = "concept_only"

            def _exec_single_math_step(step_patch: dict[str, Any], op_name: str, tgt_node: str | None) -> Any:
                nonlocal math_cache_hit
                base_th = deepcopy(cur_tree.current.theta)
                m_key = {
                    "domain": cur_mod.domain,
                    "schema_keys": sorted(cur_mod.params_schema.keys()),
                    "base_theta": base_th,
                    "patch": step_patch,
                    "op": op_name,
                    "target": tgt_node,
                    "schema": "v6",
                }
                hit_m, cached_m = cache.lookup("math", m_key)
                if hit_m and isinstance(cached_m, dict) and "derived_d" in cached_m and op_name == "modify" and step_patch:
                    math_cache_hit = True
                    _, d_res = cur_tree.apply_cached_result(
                        step_patch,
                        cached_m,
                        slide_num=seg_plan.parent_page,
                        question=seg_plan.question,
                        question_source=seg_plan.question_source,
                    )
                    return d_res
                t_m_cpu = time.perf_counter()
                if op_name == "undo":
                    _, d_res = cur_tree.undo(slide_num=seg_plan.parent_page, question=seg_plan.question, question_source=seg_plan.question_source)
                elif op_name == "checkout" and tgt_node:
                    _, d_res = cur_tree.checkout(tgt_node, slide_num=seg_plan.parent_page, question=seg_plan.question, question_source=seg_plan.question_source)
                elif step_patch:
                    _, d_res = cur_tree.apply_modification(step_patch, slide_num=seg_plan.parent_page, question=seg_plan.question, question_source=seg_plan.question_source)
                else:
                    d_res = cur_kernel.apply_patch({})
                cpu_s = time.perf_counter() - t_m_cpu
                if not hit_m:
                    cache.store(
                        "math",
                        m_key,
                        {
                            "derived_d": d_res.derived_d,
                            "regimes_r": d_res.regimes_r,
                            "delta_d_keys": d_res.delta_d_keys,
                            "delta_r_keys": d_res.delta_r_keys,
                            "dirty_nodes": d_res.dirty_nodes,
                            "cached_nodes": d_res.cached_nodes,
                            "highlighted_elements": d_res.highlighted_elements,
                            "unchanged_elements": d_res.unchanged_elements,
                        },
                        gpu_seconds=0.0,
                        cpu_seconds=cpu_s,
                    )
                return d_res

            saved_active_node_id = cur_tree.active_node_id
            if len(req_interventions) >= 2 and ctx_res.operation not in ("undo", "checkout"):
                # Evaluate ALL scenarios in composite question cleanly & record full trace!
                last_diff = None
                for sc_patch in req_interventions:
                    sc_before_d = deepcopy(cur_tree.current.derived_d)
                    sc_before_r = deepcopy(cur_tree.current.regimes_r)
                    sc_diff = _exec_single_math_step(sc_patch, "modify", None)
                    evaluated_scenarios.append(
                        {
                            "patch": deepcopy(sc_patch),
                            "theta_before": deepcopy(sc_diff.theta_before),
                            "theta_after": deepcopy(sc_diff.theta_after),
                            "derived_before": sc_before_d,
                            "derived_d": deepcopy(sc_diff.derived_d),
                            "regimes_before": sc_before_r,
                            "regimes_r": deepcopy(sc_diff.regimes_r),
                            "delta_d_keys": list(sc_diff.delta_d_keys),
                            "delta_r_keys": list(sc_diff.delta_r_keys),
                        }
                    )
                    last_diff = sc_diff
                diff = last_diff
                dec_patch = deepcopy(req_interventions[-1])
            else:
                op_eff = ctx_res.operation if ctx_res.operation in ("undo", "checkout") else ("modify" if dec_patch else "noop")
                diff = _exec_single_math_step(dec_patch, op_eff, ctx_res.target_node_id)
                if dec_patch:
                    evaluated_scenarios.append(
                        {
                            "patch": deepcopy(dec_patch),
                            "theta_before": deepcopy(diff.theta_before),
                            "theta_after": deepcopy(diff.theta_after),
                            "derived_before": deepcopy(derived_before_turn),
                            "derived_d": deepcopy(diff.derived_d),
                            "regimes_before": deepcopy(regimes_before_turn),
                            "regimes_r": deepcopy(diff.regimes_r),
                            "delta_d_keys": list(diff.delta_d_keys),
                            "delta_r_keys": list(diff.delta_r_keys),
                        }
                    )

            # Isolated hypothetical branch preserves main classroom cursor cleanly after capturing snapshot!
            if is_hypothetical_branch and dec_patch and saved_active_node_id in cur_tree.nodes:
                cur_tree.active_node_id = saved_active_node_id
                cur_tree._sync_kernel_to_theta(cur_tree.nodes[saved_active_node_id].theta)

            fp2, fp2_r = detect_false_premise(seg_plan.question, diff.derived_d, diff.regimes_r, cur_mod.domain)
            if fp2:
                false_prem_det, false_prem_reason = True, fp2_r
                question_operation_type = "false_premise"
        else:
            # Conceptual slide with NO executable math kernel (unknown course, non-computable page): NEVER fabricate neuron math!
            from smartcourse.contracts.dual_graph import TurnDiffResult

            if dec_patch:
                from smartcourse.runtime.validation_pipeline import StageGateReport

                enforce_gate_or_stop(
                    StageGateReport(
                        stage="content_gate",
                        passed=False,
                        violations=[f"missing_executable_module_for_slide:{seg_plan.parent_page}"],
                    ),
                    save_path=turn_dir / "content_gate.json",
                    failure_dir=sess_dir / "failures",
                )
            diff = TurnDiffResult(
                theta_before={},
                theta_after={},
                delta_theta={},
                derived_d={},
                regimes_r={},
                delta_d_keys=[],
                delta_r_keys=[],
                dirty_nodes=[],
                cached_nodes=[],
                highlighted_elements=[],
                unchanged_elements=[],
                compute_ms=0.0,
                cache_hit_ratio=0.0,
            )

        # Pre-schedule VisualCodeAgent requirement assessment (P0-4)
        vis_requirements = visual.assess_visual_requirements(
            is_insert=bool(seg_plan.is_insert),
            slide_type=str(seg_plan.slide_type),
            has_executable_module=(cur_mod is not None),
            has_parameter_delta=bool(dec_patch),
            eq_count=len(sl_comp.equations or []),
            body_count=len(sl_comp.body_texts or []),
            num_derived_keys=len(diff.derived_d or {}),
            is_multi_scenario=(len(evaluated_scenarios) >= 2),
        )
        seg_plan.visual_requirements = dict(vis_requirements)

        # Build unified SemanticMathReport connecting targets, premises, units, exact vs display precision, and valid/forbidden inferences
        eff_domain = cur_mod.domain if cur_mod is not None else compiled.domain_inferred
        semantic_report = build_semantic_math_report(
            question=seg_plan.question,
            domain=eff_domain,
            theta_before=theta_before_turn,
            theta_after=diff.theta_after,
            derived_before=derived_before_turn,
            derived_after=diff.derived_d,
            regimes_before=regimes_before_turn,
            regimes_after=diff.regimes_r,
            slide_equations=sl_comp.equations,
            slide_body_texts=sl_comp.body_texts,
            module_bindings=(cur_mod.bindings if cur_mod is not None else None),
        )

        # Immutable Stage-3 computation snapshot (Deliverable #4: math_execution.json)
        math_execution_records.append(
            {
                "turn_idx": turn_idx,
                "segment_id": seg_plan.segment_id,
                "parent_page": seg_plan.parent_page,
                "badge_text": seg_plan.badge_text,
                "is_insert": seg_plan.is_insert,
                "question": seg_plan.question,
                "question_source": seg_plan.question_source,
                "question_operation_type": question_operation_type,
                "domain": eff_domain,
                "has_executable_module": (cur_mod is not None),
                "upstream_resolution_used": upstream_resolution_used,
                "upstream_resolution_method": upstream_resolution_method,
                "hypothetical_branch_isolated": bool(is_hypothetical_branch and bool(dec_patch)),
                "theta_before": deepcopy(theta_before_turn),
                "delta_theta": deepcopy(dec_patch),
                "theta_after": deepcopy(diff.theta_after),
                "derived_before": deepcopy(derived_before_turn),
                "derived_after": deepcopy(diff.derived_d),
                "regimes_before": deepcopy(regimes_before_turn),
                "regimes_after": deepcopy(diff.regimes_r),
                "evaluated_scenarios": deepcopy(evaluated_scenarios),
                "semantic_math_report": semantic_report.to_dict(),
                "false_premise_detected": false_prem_det,
                "false_premise_reason": false_prem_reason,
                "compute_ms": round(float(diff.compute_ms), 4),
                "math_cache_hit": math_cache_hit,
            }
        )

        # Compute question-grounded domain facts (e.g. exact 4-combo logic gate table & valid AND/OR threshold ranges)
        extra_computed_facts: dict[str, Any] = {}
        if is_logic_gate_turn and cur_mod is not None:
            w_live = list(diff.theta_after.get("w") or [0.6, 0.5, 0.4])
            th_live = float(diff.theta_after.get("theta", 1.0))
            extra_computed_facts["logic_gate_analysis"] = _compute_logic_gate_facts(w_live, th_live)

        # --- Agent 2: PedagogyLecturerAgent (ZERO hardcoded logic-gate fixed scripts!) ---
        lec_pt, lec_ct = 0, 0
        if (is_orig_slide_turn and not dec_patch and not is_logic_gate_turn) or cur_mod is None:
            narr_key = {
                "kind": "orig_slide_narration",
                "course": course_cache_key,
                "slide_num": sl_comp.slide_num,
                "is_cover": (seg_plan.slide_type == "cover"),
                "is_summary": (seg_plan.slide_type == "summary"),
                "is_insert": bool(seg_plan.is_insert),
                "question": (seg_plan.question if seg_plan.is_insert else ""),
            }
            hit_n, cached_n = cache.lookup("course", narr_key)
            if hit_n and cached_n and cached_n.get("beats"):
                slide_title = str(cached_n["slide_title"])
                beats_objs = [BeatSegment(**bd) for bd in cached_n["beats"]]
                for _b in beats_objs:
                    _b.tts_text = tts_normalize(_b.subtitle_text)
            else:
                slide_title, beats_objs, lec_pt, lec_ct, narr_fb = _compose_orig_slide_narration(
                    sl_comp,
                    compiled,
                    llm if use_live_llm else None,
                    is_cover=(seg_plan.slide_type == "cover"),
                    is_summary=(seg_plan.slide_type == "summary"),
                    is_insert=bool(seg_plan.is_insert),
                    question=seg_plan.question,
                    strict_live_llm=strict_live,
                    prev_slide=slide_by_num.get(sl_comp.slide_num - 1),
                    next_slide=slide_by_num.get(sl_comp.slide_num + 1),
                    semantic_report=semantic_report,
                )
                if narr_fb:
                    turn_fallback_used = True
                cache.store(
                    "course",
                    narr_key,
                    {"slide_title": slide_title, "beats": [b.to_dict() for b in beats_objs]},
                    llm_calls=1 if use_live_llm else 0,
                    tokens=lec_pt + lec_ct,
                )
            subtitle_text = " ".join(b.subtitle_text for b in beats_objs)
            spoken_text = " ".join(b.tts_text for b in beats_objs)
            bullets = (
                [b.subtitle_text for b in beats_objs if b.subtitle_text][:2]
                if seg_plan.is_insert
                else (sl_comp.core_concepts[:3] or [slide_title])
            )
            proj_ok = True
            quiz_items = []
        else:
            assert cur_mod is not None
            lec_out = lecturer.compose(
                seg_plan.teaching_action,
                cur_mod,
                diff,
                cur_student,
                question=seg_plan.question,
                extra_computed_facts=extra_computed_facts or None,
                derived_before=derived_before_turn,
                regimes_before=regimes_before_turn,
                requested_interventions=req_interventions,
                evaluated_scenarios=evaluated_scenarios,
                slide_equations=sl_comp.equations,
                slide_body_texts=sl_comp.body_texts[:6],
                slide_title_orig=sl_comp.title,
                max_spoken_chars=(115 if seg_plan.scheduler_role in ("opening", "summary", "section_bridge") else (165 if len(evaluated_scenarios) >= 2 else 135)),
                strict_live_llm=strict_live,
                semantic_report=semantic_report,
            )
            if lec_out.fallback_used:
                turn_fallback_used = True
            slide_title = lec_out.slide_title
            beats_objs = list(lec_out.beats)
            subtitle_text = lec_out.subtitle_text
            spoken_text = lec_out.spoken_text
            bullets = lec_out.bullets
            proj_ok = lec_out.consistent
            quiz_items = lec_out.quiz_items
            lec_pt, lec_ct = lec_out.prompt_tokens, lec_out.completion_tokens
            if false_prem_det and false_prem_reason:
                corr_sub = clean_zh_text(f"先纠正一个前提：{false_prem_reason}")
                corr_tts = tts_normalize(corr_sub)
                cdur = max(2.2, estimate_zh_duration_s(corr_tts))
                beats_objs.insert(
                    0,
                    BeatSegment(
                        beat_id="b0_premise",
                        target="summary_panel",
                        intent="explain",
                        raw_template=corr_sub,
                        subtitle_text=corr_sub,
                        tts_text=corr_tts,
                        is_qualitative_flip=True,
                        audio_dur_s=round(cdur, 3),
                        pause_after_s=0.4,
                        start_s=0.0,
                        end_s=round(cdur + 0.4, 3),
                        manim_run_time_s=0.0,
                    ),
                )
                subtitle_text = corr_sub + " " + subtitle_text
                spoken_text = corr_tts + " " + spoken_text

        # --- Stage 2: Content Gate (Fail-Fast) + Quantitative Semantics + Promoted L3 Learned Scene Rules ---
        c_gate = run_content_gate(
            question=seg_plan.question,
            slide_title=slide_title,
            subtitle_text=subtitle_text,
            spoken_text=spoken_text,
            projected_consistent=proj_ok,
            parent_page=seg_plan.parent_page,
            badge_text=seg_plan.badge_text,
            allowed_course_corpus=compiled.allowed_course_corpus,
            extra_texts={"bullets": "；".join(str(b) for b in bullets)},
            delta_theta=dec_patch,
            false_premise_detected=false_prem_det,
            false_premise_addressed=(false_prem_reason[:10] in subtitle_text if false_prem_det else True),
            theta_before=theta_before_turn,
            theta_after=diff.theta_after,
            derived_before=derived_before_turn,
            derived_after=diff.derived_d,
            regimes_before=regimes_before_turn,
            regimes_after=diff.regimes_r,
            requested_interventions=req_interventions,
            evaluated_scenarios=evaluated_scenarios,
            extra_computed_facts=extra_computed_facts or None,
            params_schema=(cur_mod.params_schema if cur_mod is not None else None),
            slide_equations=sl_comp.equations,
            slide_visual_relationships=sl_comp.visual_relationships,
            slide_body_texts=sl_comp.body_texts,
            semantic_report=semantic_report,
            domain=eff_domain,
        )
        scene_rule_chk = rules.check_scene_record(
            {
                "parent_page": seg_plan.parent_page,
                "badge_text": seg_plan.badge_text,
                "slide_title": slide_title,
                "subtitle_text": subtitle_text,
                "spoken_text": spoken_text,
                "allowed_course_corpus": compiled.allowed_course_corpus,
                "delta_theta": dec_patch,
            }
        )
        if not scene_rule_chk.passed:
            c_gate.passed = False
            for sv in scene_rule_chk.violations:
                c_gate.violations.append(f"learned_rule:{sv['rule_id']}")
        enforce_gate_or_stop(c_gate, save_path=turn_dir / "content_gate.json", failure_dir=sess_dir / "failures")

        # Resolve per-turn badge theme so insert 4+ shows '4+', 5+ shows '5+', 8+ shows '8+' on actual canvas chrome!
        turn_theme = theme
        if seg_plan.badge_text:
            if seg_plan.badge_text not in badge_themes:
                badge_themes[seg_plan.badge_text] = extract_deck_theme(
                    pptx_p,
                    sess_dir / "theme_badges",
                    badge_text=seg_plan.badge_text,
                    canvas_size=(out_w, out_h),
                )
            turn_theme = badge_themes[seg_plan.badge_text]

        # Check whether a gate-verified non-insert studio avatar clip can be reused with its exact paired audio
        reused_avatar_entry: dict[str, Any] | None = None
        if (not enable_vidu) and (not seg_plan.is_insert) and seg_plan.slide_type in ("cover", "summary", "toc", "section"):
            reused_avatar_entry = verified_avatar_by_key.get((seg_plan.parent_page, seg_plan.teaching_action)) or verified_avatar_by_page.get(seg_plan.parent_page)
            if reused_avatar_entry and reused_avatar_entry.get("beat_timings") and reused_avatar_entry.get("subtitle_text"):
                subtitle_text = str(reused_avatar_entry["subtitle_text"])
                spoken_text = str(reused_avatar_entry["spoken_text"])
                reused_beats: list[BeatSegment] = []
                for rb_i, rb in enumerate(reused_avatar_entry["beat_timings"]):
                    reused_beats.append(
                        BeatSegment(
                            beat_id=str(rb.get("beat_id") or f"b{rb_i + 1}"),
                            target=str(rb.get("target") or "studio"),
                            intent=str(rb.get("intent") or "explain"),
                            raw_template=str(rb.get("raw_template") or rb.get("subtitle_text") or ""),
                            subtitle_text=str(rb.get("subtitle_text") or ""),
                            tts_text=str(rb.get("tts_text") or rb.get("subtitle_text") or ""),
                            is_qualitative_flip=bool(rb.get("is_qualitative_flip", False)),
                            audio_dur_s=float(rb.get("audio_dur_s", 2.0)),
                            pause_after_s=float(rb.get("pause_after_s", 0.25)),
                            start_s=float(rb.get("start_s", 0.0)),
                            end_s=float(rb.get("end_s", 2.25)),
                            manim_run_time_s=float(rb.get("manim_run_time_s", 0.0)),
                        )
                    )
                if reused_beats:
                    beats_objs = reused_beats

        # --- Audio Synthesis (Layer 4 Cache — includes beat pauses & voice/mode) & Real SenseVoice ASR ---
        audio_dir = turn_dir / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        audio_key = {
            "tts_texts": [b.tts_text for b in beats_objs],
            "beat_pauses": [round(float(b.pause_after_s), 3) for b in beats_objs],
            "voice": voice_id,
            "mode": tts_mode,
            "schema": "v6",
        }
        hit_a, cached_aud = cache.lookup("audio", audio_key)
        audio_path: str | None = None
        timing_source = "measured_tts" if tts_mode in ("cosyvoice3", "local_say") else "estimated"

        if reused_avatar_entry is not None and Path(str(reused_avatar_entry["wav_path"])).is_file():
            audio_path = str(reused_avatar_entry["wav_path"])
            timing_source = "reused_verified_measured_tts"
        elif hit_a and cached_aud:
            audio_path = cached_aud["wav_path"]
            meas = cached_aud["measured_durs"]
            cur_t = 0.0
            for b in beats_objs:
                d_s = float(meas.get(b.beat_id, b.audio_dur_s))
                b.audio_dur_s = round(d_s, 3)
                b.start_s = round(cur_t, 3)
                b.end_s = round(cur_t + d_s + b.pause_after_s, 3)
                cur_t = b.end_s
        else:
            t_aud = time.perf_counter()
            if tts_mode == "cosyvoice3":
                t_res = synthesize_beats_cosyvoice_remote(
                    beats_objs,
                    out_dir=audio_dir,
                    runtime_tmp_dir=tmp_dir / f"tts_{turn_idx}",
                    base_dir=str(miyun_cfg.get("base_dir", "")),
                    cosyvoice_python=str(miyun_cfg.get("cosyvoice_python", "")),
                    model_dir=str(miyun_cfg.get("cosyvoice_model", "")),
                    prompt_wav=str(studio_prof.teacher_prompt_wav or miyun_cfg.get("teacher_prompt_wav", "")),
                    gpu_index=gpu_index,
                    instruction=str(studio_prof.teacher_tts_instruction),
                    zero_shot_prompt_text=(str(studio_prof.teacher_zero_shot_prompt_text) or None),
                    allow_shared_gpu=bool(allow_shared_gpu),
                )
                if not t_res.get("ok"):
                    from smartcourse.runtime.validation_pipeline import StageGateReport

                    enforce_gate_or_stop(
                        StageGateReport(
                            stage="tts_synthesis_gate",
                            passed=False,
                            violations=[f"cosyvoice3_failed:{t_res.get('error', '')[:200]}"],
                        ),
                        save_path=turn_dir / "tts_gate.json",
                        failure_dir=sess_dir / "failures",
                    )
                audio_path = str(t_res["merged_wav"])
                meas = dict(t_res.get("beat_durations") or {})
            elif tts_mode == "local_say":
                t_res = synthesize_beats_local_say(beats_objs, audio_dir, tmp_dir / f"say_{turn_idx}")
                audio_path = str(t_res["merged_wav"])
                meas = dict(t_res.get("beat_durations") or {})
            else:
                meas = {b.beat_id: b.audio_dur_s for b in beats_objs}
                if compose_mp4:
                    import wave as _w

                    tot_e = max(2.0, sum(b.audio_dur_s + b.pause_after_s for b in beats_objs))
                    ew = audio_dir / "merged_turn.wav"
                    ts_e = np.arange(int(round(tot_e * 16000)), dtype=np.float32) / 16000.0
                    sig = np.sin(2.0 * np.pi * 220.0 * ts_e) * 0.04
                    with _w.open(str(ew), "wb") as wf:
                        wf.setnchannels(1)
                        wf.setsampwidth(2)
                        wf.setframerate(16000)
                        wf.writeframes(np.clip(sig * 32767.0, -32768, 32767).astype(np.int16).tobytes())
                    audio_path = str(ew)
            cur_t = 0.0
            for b in beats_objs:
                d_s = float(meas.get(b.beat_id, b.audio_dur_s))
                b.audio_dur_s = round(d_s, 3)
                b.start_s = round(cur_t, 3)
                b.end_s = round(cur_t + d_s + b.pause_after_s, 3)
                cur_t = b.end_s
            if audio_path:
                cache.store("audio", audio_key, {"wav_path": audio_path, "measured_durs": meas}, gpu_seconds=time.perf_counter() - t_aud)

        measured_teacher_dur_s = _measure_wav_dur_s(
            audio_path,
            max(2.2, sum(b.audio_dur_s + b.pause_after_s for b in beats_objs)),
        )
        net_speech_dur_s = round(sum(float(b.audio_dur_s) for b in beats_objs), 3)
        natural_breath_s = round(sum(float(b.pause_after_s) for b in beats_objs), 3)

        # Run REAL SenseVoice-Small-INT8 ASR on actual synthesized WAV (NEVER fallback to faster-whisper!)
        asr_res: dict[str, Any] | None = None
        if audio_path and (require_real_asr or tts_mode == "cosyvoice3"):
            ascii_alpha_cnt = sum(1 for ch in spoken_text if ch.isascii() and ch.isalpha())
            asr_lang = "auto" if ascii_alpha_cnt > 0.30 * max(1, len(spoken_text)) else "zh"
            asr_res = transcribe_offline_wav(audio_path, cache_dir=rt / "asr_cache", allow_fallback=False, lang=asr_lang)
            (turn_dir / "asr_audit.json").write_text(json.dumps(asr_res, ensure_ascii=False, indent=2), encoding="utf-8")

        # Synthesize & measure Student Question Audio BEFORE global scheduling so BOTH teacher & student audio durations are real!
        student_wav_for_gate: str | None = None
        student_asr_res: dict[str, Any] | None = None
        measured_student_dur_s = 0.0
        if seg_plan.is_insert and enable_student_voice and compose_mp4 and tts_mode in ("cosyvoice3", "local_say"):
            q_wav_dir = turn_dir / "student_q_audio"
            q_beat = [
                BeatSegment(
                    beat_id="sq1",
                    target="question_banner",
                    intent="explain",
                    raw_template=seg_plan.question,
                    subtitle_text=f"学生：{seg_plan.question}",
                    tts_text=tts_normalize(seg_plan.question),
                    is_qualitative_flip=False,
                    audio_dur_s=max(2.0, estimate_zh_duration_s(seg_plan.question)),
                    pause_after_s=0.35,
                    start_s=0.0,
                    end_s=2.5,
                    manim_run_time_s=0.0,
                )
            ]
            if tts_mode == "cosyvoice3":
                sq_res = synthesize_beats_cosyvoice_remote(
                    q_beat,
                    out_dir=q_wav_dir,
                    runtime_tmp_dir=tmp_dir / f"sq_{turn_idx}",
                    base_dir=str(miyun_cfg.get("base_dir", "")),
                    cosyvoice_python=str(miyun_cfg.get("cosyvoice_python", "")),
                    model_dir=str(miyun_cfg.get("cosyvoice_model", "")),
                    prompt_wav=str(studio_prof.student_prompt_wav or miyun_cfg.get("student_prompt_wav", miyun_cfg.get("teacher_prompt_wav", ""))),
                    gpu_index=gpu_index,
                    instruction=str(studio_prof.student_tts_instruction),
                    zero_shot_prompt_text=str(studio_prof.student_prompt_text or miyun_cfg.get("student_prompt_text", "")) or None,
                    allow_shared_gpu=bool(allow_shared_gpu),
                )
                if not sq_res.get("ok"):
                    from smartcourse.runtime.validation_pipeline import StageGateReport

                    enforce_gate_or_stop(
                        StageGateReport(
                            stage="student_tts_gate",
                            passed=False,
                            violations=[f"student_cosyvoice3_failed:{sq_res.get('error', '')[:200]}"],
                        ),
                        save_path=turn_dir / "student_tts_gate.json",
                        failure_dir=sess_dir / "failures",
                    )
            else:
                sq_res = synthesize_beats_local_say(q_beat, q_wav_dir, tmp_dir / f"sq_say_{turn_idx}")
            student_wav_for_gate = str(sq_res["merged_wav"])
            measured_student_dur_s = _measure_wav_dur_s(student_wav_for_gate, max(1.8, float(sq_res.get("total_dur_s", 2.5))))
            if require_real_asr or tts_mode == "cosyvoice3":
                student_asr_res = transcribe_offline_wav(student_wav_for_gate, cache_dir=rt / "asr_cache", allow_fallback=False)
                (turn_dir / "student_asr_audit.json").write_text(json.dumps(student_asr_res, ensure_ascii=False, indent=2), encoding="utf-8")

        # Agent-Driven Question-Acknowledgement Bridge + Measured-Audio Closed Revision Loop (2-4s strict gate):
        # CourseDirectorAgent autonomously decides whether & how to bridge; PedagogyLecturerAgent drafts, inspects,
        # synthesizes, measures real WAV duration, and revises if measured duration falls outside [2.0, 4.0]s!
        bridge_wav_path: str | None = None
        bridge_text = ""
        bridge_asr_res: dict[str, Any] | None = None
        measured_bridge_dur_s = 0.0
        bridge_decision: dict[str, Any] | None = None
        bridge_inspection: dict[str, Any] | None = None
        bridge_revision_history: list[dict[str, Any]] = []
        if seg_plan.is_insert and enable_question_bridge:
            delta_sum_str = json.dumps(dec_patch, ensure_ascii=False) if dec_patch else ""
            bridge_decision = director.decide_question_bridge(
                course_title=compiled.course_title,
                slide_title=sl_comp.title,
                question=seg_plan.question,
                teaching_action=seg_plan.teaching_action,
                has_param_change=bool(dec_patch),
                delta_summary=delta_sum_str,
                planned_engine=agent_requested_engine,
                turn_idx=turn_idx,
                recent_bridge_count=agent_bridge_count,
                strict_live_llm=strict_live,
            )
            dec_pt += int(bridge_decision.get("prompt_tokens", 0))
            dec_ct += int(bridge_decision.get("completion_tokens", 0))
            if bridge_decision.get("need_question_bridge"):
                agent_bridge_count += 1
                target_br_s = max(2.2, min(3.6, float(bridge_decision.get("target_dur_s") or 3.0)))
                measured_fb: dict[str, Any] | None = None
                br_gate = None
                for br_round in range(3):
                    bridge_inspection = lecturer.draft_and_inspect_question_bridge(
                        course_title=compiled.course_title,
                        slide_title=sl_comp.title,
                        question=seg_plan.question,
                        teaching_action=seg_plan.teaching_action,
                        bridge_style=str(bridge_decision.get("bridge_style") or "parameter_verify"),
                        target_dur_s=target_br_s,
                        has_param_change=bool(dec_patch),
                        delta_summary=delta_sum_str,
                        answer_preview_text=subtitle_text[:120],
                        lecturer_persona_zh=studio_prof.lecturer_persona_zh,
                        strict_live_llm=strict_live,
                        measured_feedback=measured_fb,
                        domain=eff_domain,
                    )
                    lec_pt += int(bridge_inspection.get("prompt_tokens", 0))
                    lec_ct += int(bridge_inspection.get("completion_tokens", 0))
                    bridge_text = str(bridge_inspection.get("bridge_text") or "").strip()
                    bridge_tts = tts_normalize(bridge_text)
                    bridge_beat = [
                        BeatSegment(
                            beat_id="qb1",
                            target="question_bridge",
                            intent="explain",
                            raw_template=bridge_text,
                            subtitle_text=bridge_text,
                            tts_text=bridge_tts,
                            is_qualitative_flip=False,
                            audio_dur_s=max(1.7, estimate_zh_duration_s(bridge_tts)),
                            pause_after_s=0.30,
                            start_s=0.0,
                            end_s=2.8,
                            manim_run_time_s=0.0,
                        )
                    ]
                    if compose_mp4 or tts_mode in ("cosyvoice3", "local_say"):
                        br_key = {"tts_texts": [bridge_tts], "beat_pauses": [0.30], "voice": voice_id, "mode": tts_mode, "kind": "question_bridge", "schema": "v8"}
                        hit_br, cached_br = cache.lookup("audio", br_key)
                        if hit_br and cached_br and cached_br.get("wav_path") and Path(str(cached_br["wav_path"])).is_file():
                            bridge_wav_path = str(cached_br["wav_path"])
                            measured_bridge_dur_s = _measure_wav_dur_s(bridge_wav_path, float(cached_br.get("dur_s", 2.8)))
                        else:
                            t_br = time.perf_counter()
                            br_dir = turn_dir / "question_bridge_audio" / f"attempt_{br_round + 1}"
                            br_dir.mkdir(parents=True, exist_ok=True)
                            if tts_mode == "cosyvoice3":
                                br_res = synthesize_beats_cosyvoice_remote(
                                    bridge_beat,
                                    out_dir=br_dir,
                                    runtime_tmp_dir=tmp_dir / f"qb_{turn_idx}_r{br_round + 1}",
                                    base_dir=str(miyun_cfg.get("base_dir", "")),
                                    cosyvoice_python=str(miyun_cfg.get("cosyvoice_python", "")),
                                    model_dir=str(miyun_cfg.get("cosyvoice_model", "")),
                                    prompt_wav=str(studio_prof.teacher_prompt_wav or miyun_cfg.get("teacher_prompt_wav", "")),
                                    gpu_index=gpu_index,
                                    instruction=str(studio_prof.teacher_tts_instruction),
                                    zero_shot_prompt_text=(str(studio_prof.teacher_zero_shot_prompt_text) or None),
                                    allow_shared_gpu=bool(allow_shared_gpu),
                                )
                                if not br_res.get("ok"):
                                    from smartcourse.runtime.validation_pipeline import StageGateReport

                                    enforce_gate_or_stop(
                                        StageGateReport(
                                            stage="bridge_tts_gate",
                                            passed=False,
                                            violations=[f"bridge_cosyvoice3_failed:{br_res.get('error', '')[:200]}"],
                                        ),
                                        save_path=turn_dir / "bridge_tts_gate.json",
                                        failure_dir=sess_dir / "failures",
                                    )
                                bridge_wav_path = str(br_res["merged_wav"])
                                measured_bridge_dur_s = _measure_wav_dur_s(bridge_wav_path, float(br_res.get("total_dur_s", 2.8)))
                            elif tts_mode == "local_say":
                                br_res = synthesize_beats_local_say(bridge_beat, br_dir, tmp_dir / f"qb_say_{turn_idx}_r{br_round + 1}")
                                bridge_wav_path = str(br_res["merged_wav"])
                                measured_bridge_dur_s = _measure_wav_dur_s(bridge_wav_path, float(br_res.get("total_dur_s", 2.8)))
                            else:
                                import wave as _w

                                measured_bridge_dur_s = round(max(1.8, bridge_beat[0].audio_dur_s + 0.30), 3)
                                bw = br_dir / "merged_turn.wav"
                                ts_b = np.arange(int(round(measured_bridge_dur_s * 16000)), dtype=np.float32) / 16000.0
                                sig_b = np.sin(2.0 * np.pi * 240.0 * ts_b) * 0.04
                                with _w.open(str(bw), "wb") as wf:
                                    wf.setnchannels(1)
                                    wf.setsampwidth(2)
                                    wf.setframerate(16000)
                                    wf.writeframes(np.clip(sig_b * 32767.0, -32768, 32767).astype(np.int16).tobytes())
                                bridge_wav_path = str(bw)
                            if bridge_wav_path:
                                cache.store("audio", br_key, {"wav_path": bridge_wav_path, "dur_s": measured_bridge_dur_s}, gpu_seconds=time.perf_counter() - t_br)
                        if bridge_wav_path and (require_real_asr or tts_mode == "cosyvoice3"):
                            bridge_asr_res = transcribe_offline_wav(bridge_wav_path, cache_dir=rt / "asr_cache", allow_fallback=False)
                            (turn_dir / "bridge_asr_audit.json").write_text(json.dumps(bridge_asr_res, ensure_ascii=False, indent=2), encoding="utf-8")
                    else:
                        measured_bridge_dur_s = round(bridge_beat[0].audio_dur_s + 0.30, 3)

                    br_gate = validate_question_bridge_gate(
                        director_need_bridge=True,
                        bridge_text=bridge_text,
                        measured_dur_s=measured_bridge_dur_s,
                        target_dur_s=target_br_s,
                        min_dur_s=2.0,
                        max_dur_s=4.0,
                        question=seg_plan.question,
                        answer_preview_text=subtitle_text,
                        asr_text=str((bridge_asr_res or {}).get("text", "")),
                        domain=eff_domain,
                    )
                    bridge_revision_history.append(
                        {
                            "round": br_round + 1,
                            "bridge_text": bridge_text,
                            "tts_text": bridge_tts,
                            "measured_dur_s": measured_bridge_dur_s,
                            "wav_path": bridge_wav_path,
                            "gate_passed": br_gate.passed,
                            "gate_violations": list(br_gate.violations),
                        }
                    )
                    if br_gate.passed:
                        break
                    measured_fb = {
                        "prev_text": bridge_text,
                        "measured_dur_s": measured_bridge_dur_s,
                        "target_dur_s": target_br_s,
                        "violations": list(br_gate.violations),
                    }

                assert br_gate is not None
                if strict_fail_fast:
                    enforce_gate_or_stop(br_gate, save_path=turn_dir / "question_bridge_gate.json", failure_dir=sess_dir / "failures")
                else:
                    br_gate.save(turn_dir / "question_bridge_gate.json")

            (turn_dir / "question_bridge_agent_audit.json").write_text(
                json.dumps(
                    {
                        "director_decision": bridge_decision,
                        "lecturer_draft_and_inspection": bridge_inspection,
                        "measured_audio_revision_history": bridge_revision_history,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

        audio_timeline_records.append(
            {
                "turn_idx": turn_idx,
                "segment_id": seg_plan.segment_id,
                "parent_page": seg_plan.parent_page,
                "badge_text": seg_plan.badge_text,
                "is_insert": seg_plan.is_insert,
                "timing_source": timing_source,
                "net_speech_dur_s": net_speech_dur_s,
                "natural_breath_s": natural_breath_s,
                "measured_teacher_wav_dur_s": measured_teacher_dur_s,
                "measured_student_question_dur_s": measured_student_dur_s,
                "measured_question_bridge_dur_s": measured_bridge_dur_s,
                "question_bridge_text": bridge_text,
                "question_bridge_decided_by_agent": bool(bridge_decision and bridge_decision.get("need_question_bridge")),
                "question_bridge_reason": (bridge_decision.get("reason", "") if bridge_decision else ""),
                "audio_path": audio_path,
                "student_wav_path": student_wav_for_gate,
                "bridge_wav_path": bridge_wav_path,
            }
        )

        # Update BKT student state sequentially across turns (P1-7: NEVER fabricate correct_obs=True from delta_r_keys!)
        cur_student = director.update_student_state(
            cur_student,
            concepts=[cur_mod.domain if cur_mod else primary_domain],
            correct_obs=None,
            turn_summary={
                "turn_idx": turn_idx,
                "parent_page": seg_plan.parent_page,
                "action": seg_plan.teaching_action,
                "mastery_observation_mode": "unobserved_no_student_quiz_response",
            },
        )
        prepared_turns.append(
            {
                "turn_idx": turn_idx,
                "t0": t0,
                "turn_llm_calls_start": turn_llm_calls_start,
                "agent_requested_engine": agent_requested_engine,
                "turn_dir": turn_dir,
                "seg_plan": seg_plan,
                "sl_comp": sl_comp,
                "stu_before": stu_before,
                "stu_after": cur_student.to_dict(),
                "turn_fallback_used": turn_fallback_used,
                "cur_mod": cur_mod,
                "cur_tree": cur_tree,
                "cur_kernel": cur_kernel,
                "is_orig_slide_turn": is_orig_slide_turn,
                "is_logic_gate_turn": is_logic_gate_turn,
                "theta_before_turn": theta_before_turn,
                "derived_before_turn": derived_before_turn,
                "regimes_before_turn": regimes_before_turn,
                "dec_patch": dec_patch,
                "req_interventions": req_interventions,
                "evaluated_scenarios": evaluated_scenarios,
                "extra_computed_facts": extra_computed_facts,
                "question_operation_type": question_operation_type,
                "diff": diff,
                "dec_pt": dec_pt,
                "dec_ct": dec_ct,
                "lec_pt": lec_pt,
                "lec_ct": lec_ct,
                "focus_cell": focus_cell,
                "slide_title": slide_title,
                "beats_objs": beats_objs,
                "subtitle_text": subtitle_text,
                "spoken_text": spoken_text,
                "bullets": bullets,
                "quiz_items": quiz_items,
                "turn_theme": turn_theme,
                "audio_key": audio_key,
                "audio_path": audio_path,
                "timing_source": timing_source,
                "net_speech_dur_s": net_speech_dur_s,
                "natural_breath_s": natural_breath_s,
                "measured_teacher_dur_s": measured_teacher_dur_s,
                "measured_student_dur_s": measured_student_dur_s,
                "measured_bridge_dur_s": measured_bridge_dur_s,
                "bridge_wav_path": bridge_wav_path,
                "bridge_text": bridge_text,
                "bridge_asr_res": bridge_asr_res,
                "bridge_decision": bridge_decision,
                "bridge_inspection": bridge_inspection,
                "bridge_revision_history": bridge_revision_history,
                "semantic_report": semantic_report,
                "eff_domain": eff_domain,
                "asr_res": asr_res,
                "student_wav_for_gate": student_wav_for_gate,
                "student_asr_res": student_asr_res,
                "reused_avatar_entry": reused_avatar_entry,
            }
        )

    # Deliverable #4: immutable Stage-3 math execution snapshots
    (sess_dir / "math_execution.json").write_text(
        json.dumps(
            {
                "session_id": session_id,
                "course_title": compiled.course_title,
                "domain": compiled.domain_inferred,
                "turn_count": len(math_execution_records),
                "turns": math_execution_records,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    # Deliverable #5: measured audio timeline BEFORE global scheduling
    (sess_dir / "measured_audio_timeline.json").write_text(
        json.dumps(
            {
                "session_id": session_id,
                "tts_mode": tts_mode,
                "total_net_speech_dur_s": round(sum(r["net_speech_dur_s"] for r in audio_timeline_records), 3),
                "total_natural_breath_s": round(sum(r["natural_breath_s"] for r in audio_timeline_records), 3),
                "total_teacher_wav_dur_s": round(sum(r["measured_teacher_wav_dur_s"] for r in audio_timeline_records), 3),
                "total_student_question_dur_s": round(sum(r["measured_student_question_dur_s"] for r in audio_timeline_records), 3),
                "total_question_bridge_dur_s": round(sum(r["measured_question_bridge_dur_s"] for r in audio_timeline_records), 3),
                "turns": audio_timeline_records,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # =========================================================================
    # STAGE 5: Measured-Audio + Live-VRAM + 4-Agent-Constrained Global DAG+DP Scheduling
    # =========================================================================
    from smartcourse.scheduler.offline_dag_dp import GraphSegment, load_calibrated_scheduler, solve_offline_dag_dp

    cal_path = DEFAULT_SC_ROOT / "configs" / "calibrated_scheduler.json"
    sched_cal, sched_modes = load_calibrated_scheduler(cal_path, profile_path=prof_p)
    if enable_vidu:
        from smartcourse.runtime.gpu_guard import (
            GpuAdmissionError,
            GpuOomRiskError,
            GpuSnapshot,
            admit_single_gpu_workload,
            compute_safe_vidu_chunk_s,
        )

        sched_co_res = ["qwen4_strata"] if use_live_llm else []
        try:
            sched_gpu_dec = admit_single_gpu_workload(
                requested_gpu=str(gpu_index),
                workload="vidu_s3",
                clip_dur_s=12.0,
                co_resident_workloads=sched_co_res,
                allow_gpu_switch=False,
                allow_shared_gpu=bool(allow_shared_gpu),
                save_report_path=sess_dir / "gpu_admission_schedule.json",
            )
        except GpuAdmissionError as exc:
            if exc.decision is not None:
                exc.decision.save(sess_dir / "failures" / "failure_gpu_admission_schedule.json")
            raise
        snap_d = sched_gpu_dec.target_gpu_snapshot or {}
        gpu_free_mib_at_schedule: int | None = int(snap_d["mem_free_mib"])
        sched_snap_obj = GpuSnapshot(
            index=int(snap_d["index"]),
            uuid=str(snap_d["uuid"]),
            util_gpu_pct=int(snap_d["util_gpu_pct"]),
            util_mem_pct=int(snap_d["util_mem_pct"]),
            mem_used_mib=int(snap_d["mem_used_mib"]),
            mem_free_mib=int(snap_d["mem_free_mib"]),
            mem_total_mib=int(snap_d["mem_total_mib"]),
        )
        vidu_single_pass_max_s = compute_safe_vidu_chunk_s(sched_snap_obj, co_resident_workloads=sched_co_res)
        if vidu_single_pass_max_s <= 0.0:
            raise GpuOomRiskError(
                f"GPU {gpu_index} free VRAM ({gpu_free_mib_at_schedule} MiB) cannot safely fit even a 4s Vidu S3 pass with co-resident {sched_co_res}.",
                decision=sched_gpu_dec,
            )
    else:
        gpu_free_mib_at_schedule = None
        vidu_single_pass_max_s = 0.0

    # P0-5: Explicitly exclude unsupported engine modes BEFORE solving DAG+DP!
    excluded_modes: dict[str, str] = {
        "M4": "vidu_generate_pipe_v4_fixed_24fps_no_fps_flag",
    }
    if compose_mp4:
        excluded_modes["M0"] = "offline_mp4_composition_forbids_browser_html_css"
    if not enable_vidu:
        excluded_modes["M5"] = "enable_vidu_disabled"
    if not enable_manim:
        excluded_modes["M2"] = "enable_manim_disabled"
        excluded_modes["M3"] = "enable_manim_disabled"

    graph_segs: list[GraphSegment] = []
    for pt in prepared_turns:
        seg_p = pt["seg_plan"]
        vreq = seg_p.visual_requirements or {}
        has_exec_mod = pt["cur_mod"] is not None
        meas_dur = float(pt["measured_teacher_dur_s"])
        if seg_p.scheduler_role == "causal_demo":
            pref_st = "math_glide"
        elif seg_p.scheduler_role == "turn_reply" and not has_exec_mod:
            pref_st = "conceptual_only"
        elif seg_p.scheduler_role in ("reading", "table"):
            pref_st = "stepwise"
        else:
            pref_st = None
        is_sec_hdr = (seg_p.slide_type in ("toc", "section")) or ("§" in str(seg_p.slide_title or ""))
        if seg_p.scheduler_role in ("opening", "summary") or (seg_p.scheduler_role == "section_bridge" and is_sec_hdr):
            dir_av: int | None = 1
        elif seg_p.scheduler_role in ("causal_demo", "reading", "table"):
            dir_av = 0
        elif meas_dur > vidu_single_pass_max_s:
            # Long mathematical derivations stay full-screen board/Manim rather than exceeding single-pass Vidu VRAM
            dir_av = 0
        else:
            dir_av = None

        cand_engines = list(seg_p.allowed_candidate_engines or [])
        if seg_p.scheduler_role == "causal_demo" and enable_manim:
            cand_engines = ["manim"]
        elif dir_av == 1 and enable_vidu:
            cand_engines = ["vidu", "pillow_stepwise"]
        elif dir_av == 0:
            cand_engines = [e for e in cand_engines if e != "vidu"]

        graph_segs.append(
            GraphSegment(
                seg_id=seg_p.segment_id,
                dur_s=meas_dur,
                role=str(seg_p.scheduler_role or "reading"),
                graph_complexity=float(vreq.get("visual_complexity") or seg_p.graph_complexity or 1.0),
                student_mastery=init_mastery,
                preferred_slide_type=pref_st,
                director_show_avatar=dir_av,
                allowed_candidate_engines=(cand_engines or None),
                min_required_fps=int(vreq.get("min_required_fps") or 12),
                needs_continuous_motion=bool(seg_p.needs_continuous_motion or vreq.get("needs_continuous_morph")),
            )
        )
    dag_dp_schedule = solve_offline_dag_dp(
        graph_segs,
        calibration=sched_cal,
        modes_override=sched_modes,
        allow_browser_m0=(not compose_mp4),
        offline_batch_mode=bool(compose_mp4),
        excluded_modes=excluded_modes,
    )
    dag_steps = dag_dp_schedule.get("steps", [])
    for pt, d_st in zip(prepared_turns, dag_steps):
        d_st["agent_requested_engine"] = pt["agent_requested_engine"]
        d_st["measured_teacher_dur_s"] = pt["measured_teacher_dur_s"]
        d_st["measured_student_dur_s"] = pt["measured_student_dur_s"]
        d_st["measured_bridge_dur_s"] = pt["measured_bridge_dur_s"]
        d_st["vram_single_pass_safe"] = bool(pt["measured_teacher_dur_s"] <= vidu_single_pass_max_s)
        seg_p = pt["seg_plan"]
        # P0-4 CRITICAL: NEVER overwrite seg_p.requested_engine! Preserve agent decision separately from scheduler decision!
        pt["scheduler_selected_engine"] = str(d_st["engine"])
        pt["scheduler_show_avatar"] = int(d_st["show_avatar"])
        if pt["scheduler_selected_engine"] == "vidu" and enable_vidu:
            seg_p.scene_source = "studio_avatar"
    sched_mastery_val, sched_mastery_src = cur_student.get_mastery_for_scheduler(primary_domain)
    dag_dp_schedule["mastery_for_scheduler"] = sched_mastery_val
    dag_dp_schedule["mastery_observation_source"] = sched_mastery_src
    dag_dp_schedule["scheduling_basis"] = "measured_teacher_student_bridge_audio_plus_live_vram_plus_4agent_constraints"
    dag_dp_schedule["gpu_free_mib_at_schedule"] = gpu_free_mib_at_schedule
    dag_dp_schedule["vidu_single_pass_max_s"] = vidu_single_pass_max_s
    dag_dp_schedule["total_measured_teacher_audio_s"] = round(sum(pt["measured_teacher_dur_s"] for pt in prepared_turns), 3)
    dag_dp_schedule["total_measured_student_audio_s"] = round(sum(pt["measured_student_dur_s"] for pt in prepared_turns), 3)
    dag_dp_schedule["total_measured_bridge_audio_s"] = round(sum(pt["measured_bridge_dur_s"] for pt in prepared_turns), 3)
    dag_dp_schedule["planned_avatar_ratio_pct"] = dag_dp_schedule.get("avatar_ratio_pct")
    (sess_dir / "dag_dp_schedule.json").write_text(json.dumps(dag_dp_schedule, ensure_ascii=False, indent=2), encoding="utf-8")
    (sess_dir / "course_plan.json").write_text(json.dumps(course_plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    # =========================================================================
    # STAGE 6: Visual Planning, Pre-Render Gate, Real Video Engine Execution & Post-Render Gate
    # =========================================================================
    execution_trace_segments: list[dict[str, Any]] = []
    validation_turn_reports: list[dict[str, Any]] = []
    for pt in prepared_turns:
        turn_idx = pt["turn_idx"]
        t0 = pt["t0"]
        turn_llm_calls_start = pt["turn_llm_calls_start"]
        agent_requested_engine = pt["agent_requested_engine"]
        turn_dir = pt["turn_dir"]
        seg_plan = pt["seg_plan"]
        sl_comp = pt["sl_comp"]
        stu_before = pt["stu_before"]
        stu_after = pt["stu_after"]
        turn_fallback_used = pt["turn_fallback_used"]
        cur_mod = pt["cur_mod"]
        is_orig_slide_turn = pt["is_orig_slide_turn"]
        is_logic_gate_turn = pt["is_logic_gate_turn"]
        theta_before_turn = pt["theta_before_turn"]
        derived_before_turn = pt["derived_before_turn"]
        regimes_before_turn = pt["regimes_before_turn"]
        dec_patch = pt["dec_patch"]
        req_interventions = pt["req_interventions"]
        evaluated_scenarios = pt["evaluated_scenarios"]
        extra_computed_facts = pt["extra_computed_facts"]
        diff = pt["diff"]
        dec_pt, dec_ct = pt["dec_pt"], pt["dec_ct"]
        lec_pt, lec_ct = pt["lec_pt"], pt["lec_ct"]
        focus_cell = pt["focus_cell"]
        slide_title = pt["slide_title"]
        beats_objs = pt["beats_objs"]
        subtitle_text = pt["subtitle_text"]
        spoken_text = pt["spoken_text"]
        bullets = pt["bullets"]
        quiz_items = pt["quiz_items"]
        turn_theme = pt["turn_theme"]
        audio_key = pt["audio_key"]
        audio_path = pt["audio_path"]
        timing_source = pt["timing_source"]
        asr_res = pt["asr_res"]
        student_wav_for_gate = pt["student_wav_for_gate"]
        student_asr_res = pt["student_asr_res"]
        measured_student_dur_s = pt["measured_student_dur_s"]
        measured_bridge_dur_s = pt["measured_bridge_dur_s"]
        bridge_wav_path = pt["bridge_wav_path"]
        bridge_text = pt["bridge_text"]
        semantic_report = pt["semantic_report"]
        eff_domain = pt["eff_domain"]

        reused_avatar_entry = pt.get("reused_avatar_entry")
        dag_step = dag_steps[turn_idx] if turn_idx < len(dag_steps) else None
        selected_engine = str(pt.get("scheduler_selected_engine") or (dag_step["engine"] if dag_step else seg_plan.requested_engine))
        if selected_engine == "browser_html_css":
            selected_engine = "pillow_stepwise"
        if reused_avatar_entry is not None and not enable_vidu:
            selected_engine = "vidu"
        elif selected_engine == "vidu" and not enable_vidu:
            selected_engine = "pillow_stepwise"
        if selected_engine == "manim" and not enable_manim:
            selected_engine = "pillow_stepwise"
        scheduled_pause_s = float(dag_step["pause_s"]) if dag_step else 0.0
        target_seg_fps = int(dag_step.get("fps", container_fps)) if dag_step else container_fps

        # Apply DAG+DP cognitive-load digestion pause cleanly without double-counting last beat's natural breath!
        actual_extra_pause_s = 0.0
        if (reused_avatar_entry is None) and beats_objs and scheduled_pause_s > float(beats_objs[-1].pause_after_s) + 0.05:
            extra_p = round(scheduled_pause_s - float(beats_objs[-1].pause_after_s), 3)
            actual_extra_pause_s = extra_p
            beats_objs[-1].pause_after_s = round(scheduled_pause_s, 3)
            beats_objs[-1].end_s = round(float(beats_objs[-1].end_s) + extra_p, 3)
            if audio_path and Path(audio_path).is_file():
                _extend_wav_trailing_silence(audio_path, extra_p)
        actual_pause_s = round(float(beats_objs[-1].pause_after_s), 3) if beats_objs else 0.0
        total_dur_s = _measure_wav_dur_s(
            audio_path,
            max(2.2, sum(b.audio_dur_s + b.pause_after_s for b in beats_objs)),
        )
        beat_dicts = [b.to_dict() for b in beats_objs]

        # --- Agent 3: VisualCodeAgent ---
        if cur_mod is not None:
            vis_plan = visual.plan_visual(
                cur_mod,
                diff,
                bullets=bullets,
                safe_zone_norm=turn_theme.safe_zone_norm,
                prev_boxes_norm=prev_boxes,
                prev_derived_d=derived_before_turn,
                prev_theta=theta_before_turn,
                frame_height_px=out_h,
                generate_custom_manim=(use_live_llm and selected_engine == "manim" and seg_plan.scene_source == "agent_generated" and not is_logic_gate_turn),
                evaluated_scenarios=evaluated_scenarios,
                strict_live_llm=strict_live,
                semantic_report=semantic_report,
            )
            if vis_plan.fallback_used:
                turn_fallback_used = True
        else:
            from smartcourse.agents.visual_code import VisualPlan
            from smartcourse.contracts.primitives import DirectedComputeGraph, StepTracePanel, StructuredTableMatrix
            from smartcourse.runtime.layout_engine import solve_layout

            concept_labels = [
                re.sub(r"[（(].*$", "", str(c).strip()).strip()[:10]
                for c in (sl_comp.core_concepts or [])
                if re.sub(r"[（(].*$", "", str(c).strip()).strip()
            ][:3]
            if len(concept_labels) < 3:
                concept_labels = (concept_labels + ["已知条件", "核心推导", "核心要点"])[:3]
            c_nodes = [
                {"id": f"c{ni}", "label": lbl, "layer": ni, "role": "act"}
                for ni, lbl in enumerate(concept_labels)
            ]
            c_edges = [
                {"id": "e0", "src": "c0", "dst": "c1", "label": "推导"},
                {"id": "e1", "src": "c1", "dst": "c2", "label": "确定"},
            ]
            def _clean_eq_display(s_raw: str) -> str:
                s_c = str(s_raw).strip()
                s_c = re.sub(r"\b([A-Za-z])_vec\b", r"\1", s_c)
                s_c = re.sub(r"\b([A-Za-z])_hat\b", r"\1", s_c)
                s_c = s_c.replace(" * ", " · ").replace(" => ", " ⇒ ")
                if len(s_c) > 54:
                    # Cut cleanly at nearest separator before 54 chars, never mid-token
                    cut = max(s_c.rfind(" = ", 0, 54), s_c.rfind(" ⇒ ", 0, 54), s_c.rfind("，", 0, 54), s_c.rfind(" ", 0, 54))
                    s_c = (s_c[:cut].rstrip(" =⇒，,") if cut >= 20 else s_c[:54])
                return s_c

            c_steps: list[str] = []
            if seg_plan.is_insert and seg_plan.question:
                c_steps.append(f"追问：{seg_plan.question.strip()}")
            for b_txt in (bullets or [sl_comp.teaching_goal])[:2]:
                if str(b_txt).strip():
                    c_steps.append(str(b_txt).strip())
            tbl_rows: list[list[str]] = []
            for eq_i, eq_raw in enumerate((sl_comp.equations or [])[:3], start=1):
                if str(eq_raw).strip():
                    tbl_rows.append([f"公式 {eq_i}", _clean_eq_display(str(eq_raw))])
            for cc_i, cc_raw in enumerate((sl_comp.core_concepts or [])[:3], start=1):
                if len(tbl_rows) < 3 and str(cc_raw).strip():
                    tbl_rows.append([f"概念 {cc_i}", str(cc_raw).strip()])
            if not tbl_rows:
                tbl_rows = [["核心目标", sl_comp.teaching_goal or slide_title]]
            c_prims = [
                DirectedComputeGraph(
                    element_id="concept_flow",
                    title="概念与推导逻辑",
                    nodes=c_nodes,
                    edges=c_edges,
                    highlighted_nodes=["c2"],
                    highlighted_edges=["e1"],
                    highlighted=True,
                    preferred_aspect=2.1,
                ),
                StructuredTableMatrix(
                    element_id="concept_ref_table",
                    title="本页关键公式与要点对照",
                    headers=["要素", "原课件核心内容"],
                    rows=tbl_rows,
                    highlighted_rows=[0],
                    highlighted=False,
                    preferred_aspect=2.2,
                ),
                StepTracePanel(
                    element_id="concept_panel",
                    title=slide_title[:24],
                    steps=c_steps or [sl_comp.teaching_goal],
                    active_step_indices=[min(1, max(0, len(c_steps) - 1))],
                    highlighted=False,
                    preferred_aspect=3.0,
                ),
            ]
            c_lay = solve_layout(c_prims, safe_zone_norm=turn_theme.safe_zone_norm, frame_height_px=out_h)
            vis_plan = VisualPlan(
                primitives=c_prims,
                layout=c_lay,
                highlighted_elements=["concept_flow"],
                unchanged_elements=["concept_ref_table", "concept_panel"],
            )
        if is_logic_gate_turn:
            vis_plan.primitives = _build_logic_gate_truth_table_primitives(
                theta=float(diff.theta_after.get("theta", 1.0)),
                w1=float((diff.theta_after.get("w") or [0.6, 0.5])[0]),
                w2=float((diff.theta_after.get("w") or [0.6, 0.5])[1]),
            )
            from smartcourse.runtime.layout_engine import solve_layout

            vis_plan.layout = solve_layout(vis_plan.primitives, safe_zone_norm=turn_theme.safe_zone_norm, frame_height_px=out_h)
            vis_plan.highlighted_elements = [p.element_id for p in vis_plan.primitives if p.highlighted]
            vis_plan.unchanged_elements = []

        prev_boxes = deepcopy(vis_plan.layout.boxes_norm)

        # Render 1080p keyframe preview for Stage 3 Pre-Render Gate
        clean_board_png = turn_dir / "slide_clean.png"
        frame_png = turn_dir / "slide_final.png"
        display_sub = beats_objs[0].subtitle_text if beats_objs else subtitle_text

        if is_orig_slide_turn and sl_comp.rendered_png and Path(sl_comp.rendered_png).is_file() and not is_logic_gate_turn:
            sg_slide = scene_graph_by_slide.get(sl_comp.slide_num)
            if sg_slide is not None and not sg_slide.progressive_supported:
                raise UnsupportedSlideObjectError(
                    sg_slide.slide_num,
                    [u.to_dict() for u in sg_slide.unsupported_objects],
                )
            Image.open(sl_comp.rendered_png).convert("RGB").resize((out_w, out_h), Image.LANCZOS).save(clean_board_png)
            frs_one = _render_orig_slide_with_spotlight(sl_comp.rendered_png, clean_board_png, beat_dicts[:1], 0.2, turn_theme, (out_w, out_h), fps=10)
            Image.fromarray(frs_one[0]).save(frame_png)
        else:
            vis_plan, opt_png, _vfo_rep = optimize_visual_plan_with_feedback(
                vis_plan,
                slide_title,
                turn_dir / "vfo",
                theme=turn_theme,
                canvas_size=(out_w, out_h),
                subtitle_text=display_sub,
                max_rounds=2,
            )
            render_visual_plan_png(vis_plan, slide_title, clean_board_png, theme=turn_theme, canvas_size=(out_w, out_h), subtitle_text="")
            render_visual_plan_png(vis_plan, slide_title, frame_png, theme=turn_theme, canvas_size=(out_w, out_h), subtitle_text=display_sub)

        # Agent 4: GestureEmbodimentAgent (for Vidu turns)
        g_clips_out: list[dict[str, Any]] = []
        g_phrases_for_gate: list[dict[str, Any]] | None = None
        gclip_cached_obj = None
        if selected_engine == "vidu":
            gclip_cached_obj = gesture.choreograph(
                seg_plan.segment_id,
                focus_cell,
                target_dur_s=total_dur_s,
                role=("opening" if seg_plan.slide_type == "cover" else ("summary" if seg_plan.slide_type == "summary" else "turn_reply")),
                strict_live_llm=strict_live,
                lecturer_gender=studio_prof.lecturer_gender,
                lecturer_side=studio_prof.lecturer_side,
                screen_side=studio_prof.screen_side,
            )
            if gclip_cached_obj.fallback_used:
                turn_fallback_used = True
            g_clips_out.append(gclip_cached_obj.to_dict())
            g_phrases_for_gate = gclip_cached_obj.action_phrases

        # --- Stage 3: Pre-Render Gate (Fail-Fast BEFORE expensive GPU rendering!) ---
        # Skip open_canvas pixel check on unmodified original PPTX slides (they ARE the original PPTX!)
        pre_gate = run_pre_render_gate_v2(
            frame_pngs=[frame_png] if not is_orig_slide_turn else None,
            theme=theme,
            expect_subtitle=bool(display_sub) and (not is_orig_slide_turn),
            boxes_norm=vis_plan.layout.boxes_norm if not is_orig_slide_turn else None,
            min_font_px=16.0,
            manim_source=vis_plan.manim_code if (selected_engine == "manim" and vis_plan.manim_code) else None,
            rule_engine=rules,
            gesture_phrases=g_phrases_for_gate,
            gesture_dur_s=total_dur_s,
            student_prompt_text=(str(studio_prof.student_prompt_text or miyun_cfg.get("student_prompt_text", "")) if (enable_student_voice and tts_mode == "cosyvoice3") else None),
            screen_side=studio_prof.screen_side,
        )
        enforce_gate_or_stop(pre_gate, save_path=turn_dir / "pre_render_gate.json", failure_dir=sess_dir / "failures")

        # --- Student Question Audio Card (uses Stage-4 real synthesized & measured student WAV!) ---
        if student_wav_for_gate and compose_mp4:
            sq_dur = max(1.8, measured_student_dur_s)
            base_for_q = sl_comp.rendered_png if (sl_comp.rendered_png and Path(sl_comp.rendered_png).is_file()) else str(clean_board_png)
            q_frs = render_question_card_frames(
                base_for_q,
                seg_plan.question,
                dur_s=sq_dur,
                theme=turn_theme,
                canvas_size=(out_w, out_h),
                container_fps=container_fps,
            )
            video_segments.append(
                {
                    "kind": "question",
                    "engine": "pillow_question_card",
                    "target_fps": container_fps,
                    "actual_source_fps": container_fps,
                    "actual_computed_frames": len(q_frs),
                    "frames_rgb": q_frs,
                    "wav_path": student_wav_for_gate,
                    "dur_s": sq_dur,
                    "parent_page": seg_plan.parent_page,
                    "badge_text": seg_plan.badge_text,
                    "is_insert": True,
                    "turn_idx": turn_idx,
                }
            )

        # --- Agent-Driven Teacher Question-Acknowledgement Transition Bridge ---
        bridge_visual_inspection: dict[str, Any] | None = None
        if bridge_wav_path and bridge_text and compose_mp4:
            br_dur = max(1.8, measured_bridge_dur_s)
            br_dec = pt.get("bridge_decision") or {}
            vis_trans_mode = str(br_dec.get("visual_transition_mode") or "slide_spotlight_hold")
            if vis_trans_mode == "clean_board_preview" and clean_board_png.is_file():
                base_for_br = str(clean_board_png)
            else:
                base_for_br = sl_comp.rendered_png if (sl_comp.rendered_png and Path(sl_comp.rendered_png).is_file()) else str(clean_board_png)
            br_beats = [{"beat_id": "qb1", "start_s": 0.0, "end_s": br_dur, "subtitle_text": bridge_text}]
            br_png_path = turn_dir / "question_bridge.png"
            br_frs = _render_orig_slide_with_spotlight(
                base_for_br,
                br_png_path,
                br_beats,
                br_dur,
                turn_theme,
                canvas_size=(out_w, out_h),
                fps=container_fps,
            )
            if br_frs:
                Image.fromarray(br_frs[0]).save(br_png_path)
            bridge_visual_inspection = visual.inspect_question_bridge_visual(
                bridge_png=br_png_path,
                theme=turn_theme,
                visual_transition_mode=vis_trans_mode,
                bridge_text=bridge_text,
                slide_title=slide_title,
            )
            video_segments.append(
                {
                    "kind": "question_bridge",
                    "engine": "pillow_question_bridge",
                    "visual_transition_mode": vis_trans_mode,
                    "target_fps": container_fps,
                    "actual_source_fps": 1.0,
                    "actual_computed_frames": 1,
                    "frames_rgb": br_frs,
                    "wav_path": bridge_wav_path,
                    "dur_s": br_dur,
                    "parent_page": seg_plan.parent_page,
                    "badge_text": seg_plan.badge_text,
                    "is_insert": True,
                    "turn_idx": turn_idx,
                }
            )

        # --- Actual Engine Execution (Strict Fail-Fast, ZERO Silent Substitution, Real Per-Engine FPS!) ---
        gpu_free_mib_before_render: int | None = None
        if selected_engine == "vidu" and reused_avatar_entry is None:
            gpu_free_mib_before_render = int(_query_gpu_snapshot(gpu_index).mem_free_mib)
        t_render_start = time.perf_counter()
        executed_engine = selected_engine
        actual_scene_source = seg_plan.scene_source
        execution_status = "passed"
        rendered_video: str | None = None
        rendered_frames = [str(frame_png)]
        extra_keyframes_for_gate: list[str] = []
        vidu_res: dict[str, Any] | None = None
        mres: dict[str, Any] | None = None
        custom_code_path: str | None = None
        actual_computed_frames = 0
        actual_video_frames = int(round(total_dur_s * container_fps))
        actual_render_fps_reported: float = float(target_seg_fps)

        if selected_engine == "vidu" and reused_avatar_entry is not None:
            vidu_res = dict(reused_avatar_entry["vidu_result"])
            rendered_video = str(reused_avatar_entry["mp4_path"])
            actual_scene_source = "reused_verified_studio_avatar"
            actual_render_fps_reported = float(vidu_res.get("actual_fps") or 24.0)
            actual_computed_frames = int(round(total_dur_s * actual_render_fps_reported))
            video_segments.append(
                {
                    "kind": "studio",
                    "engine": "vidu",
                    "reused_verified_avatar_from": str(reused_avatar_entry["source_turn_dir"]),
                    "target_fps": target_seg_fps,
                    "actual_source_fps": actual_render_fps_reported,
                    "actual_computed_frames": actual_computed_frames,
                    "mp4_path": rendered_video,
                    "wav_path": audio_path,
                    "tv_png": None,
                    "dur_s": total_dur_s,
                    "post_answer_digestion_pause_s": actual_pause_s,
                    "burn_subtitles": True,
                    "beat_timings": beat_dicts,
                    "parent_page": seg_plan.parent_page,
                    "badge_text": seg_plan.badge_text,
                    "is_insert": seg_plan.is_insert,
                    "turn_idx": turn_idx,
                }
            )
        elif selected_engine == "vidu":
            from smartcourse.runtime.visual_gate import run_vidu_post_gate

            av_key = {
                "studio_id": studio_prof.studio_id,
                "stage_bg": studio_prof.stage_bg_path,
                "teacher_img": studio_prof.teacher_image_path,
                "board": str(clean_board_png),
                "board_size": clean_board_png.stat().st_size if clean_board_png.is_file() else 0,
                "audio": audio_key,
                "phrases": g_phrases_for_gate,
                "focus_cell": focus_cell,
                "power_on": seg_plan.slide_type == "cover",
                "fps": target_seg_fps,
                "schema": "v7",
            }
            hit_av, cached_av = cache.lookup("avatar", av_key)
            if hit_av and cached_av and run_vidu_post_gate(cached_av).passed:
                vidu_res = cached_av
            else:
                t_v = time.perf_counter()
                gclip_obj = gclip_cached_obj or gesture.choreograph(
                    seg_plan.segment_id,
                    focus_cell,
                    target_dur_s=total_dur_s,
                    role=("opening" if seg_plan.slide_type == "cover" else ("summary" if seg_plan.slide_type == "summary" else "turn_reply")),
                    strict_live_llm=strict_live,
                    lecturer_gender=studio_prof.lecturer_gender,
                    lecturer_side=studio_prof.lecturer_side,
                    screen_side=studio_prof.screen_side,
                )
                vidu_res = None
                cur_vidu_gpu = str(gpu_index)
                _is_male = studio_prof.lecturer_gender == "male"
                _subj = "The male professor" if _is_male else "The female lecturer"
                _poss = "his" if _is_male else "her"
                _hand = "left" if studio_prof.screen_side == "viewer_right" else "right"
                _scr_side_en = "right" if studio_prof.screen_side == "viewer_right" else "left"
                _retry_gaze_styles = (
                    "",
                    f"keeps {_poss} head completely level and still, calm steady direct eye contact with the camera, gesturing gently with {_poss} {_hand} hand only",
                    f"relaxed still shoulders and completely level head, unwavering calm front camera gaze, soft minimal {_hand}-hand gesture toward {_scr_side_en} screen",
                    f"poised composed university lecturer standing still, steady front eye contact into the lens with minimal facial motion, calm subtle {_hand} hand at waist height",
                    f"serene steady camera gaze without blinking excessively or shifting {_poss} head, gentle calm posture with hands resting gracefully near waist",
                )
                gaze_retry_idx = 0

                def _select_available_vidu_gpu(preferred: str, clip_dur_s: float) -> str:
                    """Fail-closed single-GPU admission for Vidu S3 (never silently returns preferred on error/OOM/preemption)."""
                    from smartcourse.runtime.gpu_guard import GpuAdmissionError, admit_single_gpu_workload

                    co_res = ["qwen4_strata"] if use_live_llm else []
                    try:
                        dec = admit_single_gpu_workload(
                            requested_gpu=str(preferred),
                            workload="vidu_s3",
                            clip_dur_s=min(float(clip_dur_s), 16.0),
                            co_resident_workloads=co_res,
                            allow_gpu_switch=False,
                            allow_shared_gpu=bool(allow_shared_gpu),
                            save_report_path=turn_dir / "gpu_admission_vidu.json",
                        )
                    except GpuAdmissionError as exc:
                        if exc.decision is not None:
                            exc.decision.save(sess_dir / "failures" / f"failure_gpu_admission_vidu_turn_{turn_idx:02d}.json")
                        raise
                    assert dec.selected_gpu is not None
                    return dec.selected_gpu

                for v_try in range(5):
                    cur_vidu_gpu = _select_available_vidu_gpu(cur_vidu_gpu, clip_dur_s=total_dur_s)
                    cur_gclip = deepcopy(gclip_obj) if gclip_obj is not None else None
                    if gaze_retry_idx > 0 and cur_gclip is not None:
                        extra_st = _retry_gaze_styles[min(gaze_retry_idx, len(_retry_gaze_styles) - 1)]
                        for p_i, ph in enumerate(getattr(cur_gclip, "action_phrases", [])):
                            beat_cue = (
                                f"gentle welcoming smile without moving {_poss} head",
                                f"soft {_hand} palm gesture toward the {_scr_side_en} display",
                                "calm composed standing posture with arms lowered smoothly",
                            )[p_i % 3]
                            new_p = f"{_subj} speaks calmly facing the camera with {beat_cue}, {extra_st}."
                            if isinstance(ph, dict):
                                ph["prompt"] = new_p
                            else:
                                ph.prompt = new_p
                    out_v_mp4 = turn_dir / "vidu_avatar.mp4"
                    vidu_res = render_vidu_clip(
                        gesture_clip=cur_gclip,
                        wav_path=str(audio_path or ""),
                        board_png=clean_board_png,
                        out_mp4=out_v_mp4,
                        worker_script=str(miyun_cfg.get("vidu_worker", "")),
                        runtime_tmp_dir=tmp_dir / f"vidu_{turn_idx}_try{v_try}",
                        cache_dir=rt / "cache",
                        gpu_ids=cur_vidu_gpu,
                        req_id=turn_idx + 1 + v_try * 100,
                        tv_power_on=(seg_plan.slide_type == "cover"),
                        tv_standby_label=f"智课工坊 · 正在启动《{compiled.course_title[:16]}》",
                        tv_standby_badge="SmartCourse",
                        tv_primary_rgb=hex_to_rgb(theme.native_style.get("chrome_primary", "#0066B3")),
                        studio_profile=studio_prof,
                        allow_shared_gpu=bool(allow_shared_gpu),
                    )
                    if vidu_res.get("ok") and run_vidu_post_gate(vidu_res).passed:
                        break
                    if vidu_res.get("blocked_by_gpu_guard"):
                        break
                    is_oom = (not vidu_res.get("ok")) and ("out of memory" in str(vidu_res.get("error", "")).lower())
                    if is_oom:
                        time.sleep(10.0)
                    else:
                        gaze_retry_idx += 1
                    if v_try < 4:
                        if out_v_mp4.is_file():
                            failed_copy = turn_dir / f"vidu_avatar_failed_attempt{v_try + 1}.mp4"
                            out_v_mp4.replace(failed_copy)
                        (turn_dir / f"vidu_attempt{v_try + 1}_gate.json").write_text(
                            json.dumps(run_vidu_post_gate(vidu_res).to_dict(), ensure_ascii=False, indent=2),
                            encoding="utf-8",
                        )
                assert vidu_res is not None
                if vidu_res.get("ok") and run_vidu_post_gate(vidu_res).passed:
                    cache.store("avatar", av_key, vidu_res, gpu_seconds=time.perf_counter() - t_v)
            if not vidu_res.get("ok"):
                execution_status = f"failed:{vidu_res.get('error', 'vidu_error')}"
            else:
                rendered_video = vidu_res["mp4_path"]
                actual_render_fps_reported = float(vidu_res.get("actual_fps") or 24.0)
                actual_computed_frames = int(round(total_dur_s * actual_render_fps_reported))
                video_segments.append(
                    {
                        "kind": "studio",
                        "engine": "vidu",
                        "target_fps": target_seg_fps,
                        "actual_source_fps": actual_render_fps_reported,
                        "actual_computed_frames": actual_computed_frames,
                        "mp4_path": rendered_video,
                        "wav_path": audio_path,
                        "tv_png": None,
                        "dur_s": total_dur_s,
                        "post_answer_digestion_pause_s": actual_pause_s,
                        "burn_subtitles": True,
                        "beat_timings": beat_dicts,
                        "parent_page": seg_plan.parent_page,
                        "badge_text": seg_plan.badge_text,
                        "is_insert": seg_plan.is_insert,
                        "turn_idx": turn_idx,
                    }
                )
        elif selected_engine == "manim":
            # Decoupled scene_source + timing_source + REAL per-segment target_seg_fps (18 or 24 FPS)!
            want_scene_src = (
                "agent_generated"
                if (vis_plan.manim_code and seg_plan.scene_source == "agent_generated" and not is_logic_gate_turn)
                else "primitive_template"
            )
            vis_key = {
                "theme": theme_sig,
                "badge": seg_plan.badge_text,
                "start_theta": theta_before_turn,
                "end_theta": diff.theta_after,
                "scenarios": evaluated_scenarios,
                "title": slide_title,
                "scene_source": want_scene_src,
                "target_fps": target_seg_fps,
                "beat_durs": [b["audio_dur_s"] for b in beat_dicts],
                "custom_code_len": len(vis_plan.manim_code or ""),
                "schema": "v6",
            }
            hit_vis, cached_vis = cache.lookup("visual", vis_key)
            if hit_vis and cached_vis:
                mres = cached_vis
            else:
                t_m = time.perf_counter()
                mres = render_manim_scene(
                    vis_plan,
                    slide_title=slide_title,
                    out_dir=turn_dir / "manim",
                    runtime_tmp_dir=tmp_dir / f"manim_{turn_idx}",
                    theme=turn_theme,
                    duration_s=max(2.0, total_dur_s),
                    width=out_w,
                    height=out_h,
                    fps=target_seg_fps,
                    manim_python=str(miyun_cfg.get("manim_python", "")),
                    render_video=True,
                    rule_engine=rules,
                    beat_timings=beat_dicts,
                    scene_source=want_scene_src,
                    timing_source=timing_source,
                )
                # Bounded runtime + leaf-layout + multi-keyframe visual-gate + math-semantics repair loop for agent_generated Manim code
                if want_scene_src == "agent_generated" and vis_plan.manim_code and use_live_llm:
                    from smartcourse.runtime import run_pre_render_gate
                    from smartcourse.runtime.validation_pipeline import verify_quantitative_semantics

                    def _manim_issue(res_d: dict[str, Any]) -> str:
                        if not res_d.get("ok"):
                            return str(res_d.get("error", "manim_error"))
                        issues_acc: list[str] = []
                        lrep = res_d.get("layout_report") or {}
                        if not lrep.get("passed", False):
                            issues_acc.append(f"Manim叶对象几何审计未通过：{'; '.join(lrep.get('violations', [])[:6])}")
                        # Inspect ALL real extracted Manim keyframes (start, mid, final) from rendered MP4!
                        kf_check_list = list(res_d.get("keyframe_paths") or [])
                        if not kf_check_list and res_d.get("png_path"):
                            kf_check_list = [res_d["png_path"]]
                        for fp in kf_check_list:
                            if fp and Path(fp).is_file():
                                vg = run_pre_render_gate(frame_png=fp, theme=turn_theme, expect_subtitle=False)
                                is_partial_kf = Path(fp).name in ("start_frame.png", "mid_frame.png")
                                bg_r = float((vg.checks.get("open_canvas_fidelity") or {}).get("bg_ratio", 0.0))
                                eff_v = [
                                    v for v in vg.violations
                                    if not (is_partial_kf and v.startswith("underpopulated_nearly_empty_slide:") and bg_r < 0.998)
                                ]
                                if eff_v:
                                    issues_acc.append(f"像素视觉检查未通过({Path(fp).name})：{'; '.join(eff_v)}")
                        sp = res_d.get("script_path")
                        if sp and Path(sp).is_file():
                            msrc = Path(sp).read_text(encoding="utf-8", errors="ignore")
                            mlits = "。".join(re.findall(r"Text\(\s*[rf]?['\"]([^'\"]{3,140})['\"]", msrc))
                            if mlits:
                                ms_ok, _, ms_v = verify_quantitative_semantics(
                                    text=mlits,
                                    field_name="manim_animation_text",
                                    theta_before=theta_before_turn,
                                    theta_after=diff.theta_after,
                                    derived_before=derived_before_turn,
                                    derived_after=diff.derived_d,
                                    regimes_before=regimes_before_turn,
                                    regimes_after=diff.regimes_r,
                                    requested_interventions=req_interventions,
                                    evaluated_scenarios=evaluated_scenarios,
                                )
                                if not ms_ok:
                                    issues_acc.append(f"动画文字数值语义错误：{'; '.join(ms_v[:4])}")
                        return " | ".join(issues_acc)

                    issue = _manim_issue(mres)
                    prev_bad = vis_plan.manim_code
                    for r_try in range(3):
                        if not issue:
                            break
                        repaired_code, rpt, rct = visual.repair_manim_runtime_error(prev_bad, issue, cur_mod.domain if cur_mod else primary_domain)
                        if not repaired_code:
                            break
                        vis_plan.manim_code = repaired_code
                        mres = render_manim_scene(
                            vis_plan,
                            slide_title=slide_title,
                            out_dir=turn_dir / f"manim_repair_{r_try + 1}",
                            runtime_tmp_dir=tmp_dir / f"manim_rep_{turn_idx}_{r_try}",
                            theme=turn_theme,
                            duration_s=max(2.0, total_dur_s),
                            width=out_w,
                            height=out_h,
                            fps=target_seg_fps,
                            manim_python=str(miyun_cfg.get("manim_python", "")),
                            render_video=True,
                            rule_engine=rules,
                            beat_timings=beat_dicts,
                            scene_source="agent_generated",
                            timing_source=timing_source,
                        )
                        issue = _manim_issue(mres)
                        if not issue:
                            rules.record_l0_pair(prev_bad, repaired_code, f"manim_runtime_repair_{cur_mod.domain if cur_mod else primary_domain}")
                            break
                        prev_bad = repaired_code
                if mres.get("ok") and mres.get("layout_passed", False):
                    cache.store("visual", vis_key, mres, gpu_seconds=time.perf_counter() - t_m)
            actual_scene_source = str(mres.get("scene_source", want_scene_src))
            custom_code_path = mres.get("script_path")
            if not (mres.get("ok") and mres.get("mp4_path")):
                execution_status = f"failed:{mres.get('error', 'manim_error')}"
            else:
                rendered_video = mres["mp4_path"]
                kf_paths = [str(p) for p in (mres.get("keyframe_paths") or []) if Path(str(p)).is_file()]
                if kf_paths:
                    rendered_frames = [kf_paths[-1]]
                    extra_keyframes_for_gate = kf_paths[:-1]
                elif mres.get("png_path"):
                    rendered_frames = [mres["png_path"]]
                actual_render_fps_reported = float(mres.get("actual_render_fps") or target_seg_fps)
                actual_computed_frames = int(mres.get("actual_computed_frames") or round(total_dur_s * actual_render_fps_reported))
                video_segments.append(
                    {
                        "kind": "slide",
                        "engine": "manim",
                        "target_fps": target_seg_fps,
                        "actual_source_fps": actual_render_fps_reported,
                        "actual_computed_frames": actual_computed_frames,
                        "mp4_path": rendered_video,
                        "wav_path": audio_path,
                        "dur_s": total_dur_s,
                        "post_answer_digestion_pause_s": actual_pause_s,
                        "burn_subtitles": True,
                        "beat_timings": beat_dicts,
                        "parent_page": seg_plan.parent_page,
                        "badge_text": seg_plan.badge_text,
                        "is_insert": seg_plan.is_insert,
                        "turn_idx": turn_idx,
                    }
                )
        else:
            executed_engine = "pillow_stepwise"
            eff_step_fps = int(target_seg_fps if target_seg_fps in (1, 12, 18, 24) else step_fps)
            actual_render_fps_reported = float(eff_step_fps)
            if compose_mp4:
                if is_orig_slide_turn and sl_comp.rendered_png and Path(sl_comp.rendered_png).is_file() and not is_logic_gate_turn:
                    sg_slide = scene_graph_by_slide.get(sl_comp.slide_num)
                    if sg_slide is not None:
                        frs, prog_meta = render_progressive_orig_slide(
                            orig_png=sl_comp.rendered_png,
                            slide_graph=sg_slide,
                            beat_timings=beat_dicts,
                            total_dur_s=total_dur_s,
                            theme=turn_theme,
                            out_dir=turn_dir,
                            canvas_size=(out_w, out_h),
                            fps=container_fps,
                        )
                        if frs:
                            Image.fromarray(frs[-1]).save(turn_dir / "step_final.png")
                        actual_computed_frames = int(prog_meta.get("unique_rendered_frames", len(frs)))
                        actual_video_frames = int(prog_meta.get("total_frames", len(frs)))
                    else:
                        frs = _render_orig_slide_with_spotlight(
                            sl_comp.rendered_png,
                            turn_dir / "step_final.png",
                            beat_dicts,
                            total_dur_s,
                            turn_theme,
                            canvas_size=(out_w, out_h),
                            fps=container_fps,
                        )
                        actual_computed_frames = max(1, len({str(b.get("subtitle_text", "")) for b in beat_dicts}))
                        actual_video_frames = len(frs)
                else:
                    frs, step_meta = render_stepwise_frames(
                        vis_plan,
                        slide_title,
                        total_dur_s,
                        turn_dir / "step_final.png",
                        theme=turn_theme,
                        canvas_size=(out_w, out_h),
                        container_fps=container_fps,
                        step_fps=eff_step_fps,
                        subtitle_text=display_sub,
                        beat_timings=beat_dicts,
                    )
                    actual_computed_frames = int(step_meta.get("unique_rendered", len(frs)))
                    actual_video_frames = int(step_meta.get("total_frames", len(frs)))
                video_segments.append(
                    {
                        "kind": "slide",
                        "engine": "pillow_stepwise",
                        "target_fps": target_seg_fps,
                        "actual_source_fps": eff_step_fps,
                        "actual_computed_frames": actual_computed_frames,
                        "frames_rgb": frs,
                        "wav_path": audio_path,
                        "dur_s": total_dur_s,
                        "post_answer_digestion_pause_s": actual_pause_s,
                        "parent_page": seg_plan.parent_page,
                        "badge_text": seg_plan.badge_text,
                        "is_insert": seg_plan.is_insert,
                        "turn_idx": turn_idx,
                    }
                )
        render_wall_time_s = round(time.perf_counter() - t_render_start, 4)

        # --- Stage 4: Post-Render Gate (Fail-Fast, Real ASR + Pixel Missing-Glyph Audit + Animation Quantitative Semantics!) ---
        _post_frame_png = (
            str(turn_dir / "step_final.png")
            if (turn_dir / "step_final.png").is_file()
            else (rendered_frames[0] if rendered_frames else None)
        )
        _orig_extra_kfs = [
            str(p)
            for p in (
                turn_dir / f"slide_{sl_comp.slide_num:02d}_mid.png",
                turn_dir / f"slide_{sl_comp.slide_num:02d}_end.png",
            )
            if p.is_file()
        ]
        post_gate = run_post_render_gate(
            selected_engine=selected_engine,
            executed_engine=executed_engine,
            execution_status=execution_status,
            scene_source=actual_scene_source,
            rendered_frame_png=_post_frame_png,
            rendered_video_mp4=rendered_video if selected_engine in ("manim", "vidu") else None,
            audio_wav=audio_path if compose_mp4 else None,
            expected_spoken_text=spoken_text,
            asr_result=asr_res,
            require_real_asr=require_real_asr,
            vidu_result=vidu_res,
            theme=theme,
            expect_subtitle_on_frame=(selected_engine == "pillow_stepwise" and not is_orig_slide_turn),
            theta_before=theta_before_turn,
            theta_after=diff.theta_after,
            derived_before=derived_before_turn,
            derived_after=diff.derived_d,
            regimes_before=regimes_before_turn,
            regimes_after=diff.regimes_r,
            requested_interventions=req_interventions,
            evaluated_scenarios=evaluated_scenarios,
            manim_script_path=custom_code_path,
            question=seg_plan.question,
            extra_computed_facts=extra_computed_facts or None,
            student_audio_wav=student_wav_for_gate,
            student_question_text=tts_normalize(seg_plan.question) if student_wav_for_gate else "",
            student_asr_result=student_asr_res,
            manim_layout_report=(mres.get("layout_report") if (selected_engine == "manim" and isinstance(mres, dict)) else None),
            rendered_extra_keyframes=(
                extra_keyframes_for_gate
                if (selected_engine == "manim" and extra_keyframes_for_gate)
                else (_orig_extra_kfs if (is_orig_slide_turn and _orig_extra_kfs) else None)
            ),
            is_orig_slide=is_orig_slide_turn,
            slide_equations=sl_comp.equations,
            slide_visual_relationships=sl_comp.visual_relationships,
            slide_body_texts=sl_comp.body_texts,
            semantic_report=semantic_report,
            domain=eff_domain,
        )
        if strict_fail_fast:
            enforce_gate_or_stop(post_gate, save_path=turn_dir / "post_render_gate.json", failure_dir=sess_dir / "failures")
        else:
            post_gate.save(turn_dir / "post_render_gate.json")

        wall_s = round(time.perf_counter() - t0, 4)
        turn_llm_calls = max(0, int(llm.usage.calls - turn_llm_calls_start))
        v_probe_post = (post_gate.checks or {}).get("rendered_video_exists") or {}
        actual_fps_final = float(v_probe_post.get("actual_fps") or actual_render_fps_reported)
        actual_dur_final = float(v_probe_post.get("actual_dur_s") or total_dur_s)

        art = TurnExecutionArtifact(
            session_id=session_id,
            turn_idx=turn_idx,
            question=seg_plan.question,
            student_state_before=stu_before,
            student_state_after=stu_after,
            teaching_action=seg_plan.teaching_action,
            theta_before=theta_before_turn,
            theta_after=diff.theta_after,
            delta_theta=dec_patch,
            derived_d=diff.derived_d,
            regimes_r=diff.regimes_r,
            delta_d_keys=diff.delta_d_keys,
            delta_r_keys=diff.delta_r_keys,
            subtitle_text=subtitle_text,
            spoken_text=spoken_text,
            beat_timings=beat_dicts,
            engine=executed_engine,  # type: ignore[arg-type]
            visual_bboxes=vis_plan.layout.boxes_norm,
            highlighted_elements=vis_plan.highlighted_elements,
            unchanged_elements=vis_plan.unchanged_elements,
            focus_cell=focus_cell,
            gesture_clips=g_clips_out,
            rendered_frame_paths=rendered_frames,
            rendered_video_path=rendered_video,
            audio_path=audio_path,
            reference_slide_png=sl_comp.rendered_png,
            quiz_items=quiz_items,
            metrics_runtime={
                "prompt_tokens": float(dec_pt + lec_pt + vis_plan.prompt_tokens),
                "completion_tokens": float(dec_ct + lec_ct + vis_plan.completion_tokens),
                "llm_calls": float(turn_llm_calls),
                "wall_time_s": wall_s,
                "render_wall_time_s": render_wall_time_s,
                "cache_hit_ratio": cache.summary()["overall_hit_rate"],
                "fallback_used": 1.0 if turn_fallback_used else 0.0,
            },
        )
        art_dict = art.to_dict()
        art_dict["slide_title"] = slide_title
        art_dict["parent_page"] = seg_plan.parent_page
        if cur_mod is not None and isinstance(cur_mod.bindings, dict):
            if cur_mod.bindings.get("vector_semantics"):
                art_dict["vector_semantics"] = cur_mod.bindings["vector_semantics"]
            if cur_mod.bindings.get("data_origin"):
                art_dict["data_origin"] = cur_mod.bindings["data_origin"]
        art_dict["badge_text"] = seg_plan.badge_text
        art_dict["question_source"] = seg_plan.question_source
        art_dict["is_insert"] = seg_plan.is_insert
        art_dict["question_operation_type"] = pt["question_operation_type"]
        art_dict["derived_before"] = derived_before_turn
        art_dict["regimes_before"] = regimes_before_turn
        art_dict["requested_interventions"] = req_interventions
        art_dict["evaluated_scenarios"] = evaluated_scenarios
        art_dict["question_bridge_decision"] = pt.get("bridge_decision")
        art_dict["question_bridge_inspection"] = pt.get("bridge_inspection")
        art_dict["question_bridge_revision_history"] = pt.get("bridge_revision_history")
        art_dict["question_bridge_visual_inspection"] = bridge_visual_inspection
        art_dict["question_bridge_dur_s"] = measured_bridge_dur_s
        art_dict["post_answer_digestion_pause_s"] = actual_pause_s
        art_dict["semantic_math_report"] = semantic_report.to_dict()
        art_dict["studio_id"] = studio_prof.studio_id
        trace_row = {
            "turn_idx": turn_idx,
            "segment_id": seg_plan.segment_id,
            "parent_page": seg_plan.parent_page,
            "badge_text": seg_plan.badge_text,
            "is_insert": seg_plan.is_insert,
            "teaching_action": seg_plan.teaching_action,
            "scheduler_role": seg_plan.scheduler_role,
            "dag_dp_mode": (dag_step.get("mode") if dag_step else None),
            "dag_dp_cog_load": (dag_step.get("cog_load_out") if dag_step else None),
            "agent_requested_engine": agent_requested_engine,
            "scheduler_selected_engine": selected_engine,
            "actual_executed_engine": executed_engine,
            "requested_engine": agent_requested_engine,
            "selected_engine": selected_engine,
            "executed_engine": executed_engine,
            "requested_render_fps": target_seg_fps,
            "actual_render_fps": round(actual_fps_final, 2),
            "container_fps": container_fps,
            "actual_computed_frames": actual_computed_frames,
            "actual_video_frames": actual_video_frames,
            "target_fps": target_seg_fps,
            "actual_rendered_fps": round(actual_fps_final, 2),
            "planned_audio_dur_s": pt["measured_teacher_dur_s"],
            "actual_audio_dur_s": total_dur_s,
            "measured_teacher_dur_s": pt["measured_teacher_dur_s"],
            "measured_student_dur_s": measured_student_dur_s,
            "measured_bridge_dur_s": measured_bridge_dur_s,
            "final_turn_audio_dur_s": total_dur_s,
            "planned_pause_s": scheduled_pause_s,
            "actual_pause_s": actual_pause_s,
            "extra_digestion_pause_added_s": actual_extra_pause_s,
            "dag_dp_pause_s": scheduled_pause_s,
            "actual_avatar_dur_s": (round(actual_dur_final, 3) if executed_engine == "vidu" else 0.0),
            "actual_rendered_dur_s": round(actual_dur_final, 3),
            "gpu_free_mib_before_render": gpu_free_mib_before_render,
            "render_wall_time_s": render_wall_time_s,
            "turn_llm_calls": turn_llm_calls,
            "scene_source": actual_scene_source,
            "timing_source": timing_source,
            "custom_code_path": custom_code_path,
            "manim_keyframes": ([str(p) for p in (mres.get("keyframe_paths") or [])] if isinstance(mres, dict) else []),
            "execution_status": execution_status,
        }
        art_dict["execution_trace"] = trace_row
        execution_trace_segments.append(trace_row)
        validation_turn_reports.append(
            {
                "turn_idx": turn_idx,
                "segment_id": seg_plan.segment_id,
                "pre_render_passed": pre_gate.passed,
                "pre_render_violations": list(pre_gate.violations),
                "post_render_passed": post_gate.passed,
                "post_render_violations": list(post_gate.violations),
            }
        )
        (turn_dir / "artifact.json").write_text(json.dumps(art_dict, ensure_ascii=False, indent=2), encoding="utf-8")
        artifacts.append(art)
        turn_payload_dicts.append(art_dict)

    # --- Interactive Offline Browser Courseware (Phase 6 / F10 — embed real playable audio!) ---
    html_path = export_interactive_html_deck(
        artifacts,
        sess_dir / "interactive_deck.html",
        title=compiled.course_title,
        theme_style=theme.native_style,
        domain=compiled.domain_inferred,
        course_meta={
            "ribbon_left": theme.ribbons.get("left") or compiled.course_title[:16],
            "ribbon_right": theme.ribbons.get("right") or "智课工坊 · 交互式动态课件",
            "footer": compiled.institution_credit or theme.ribbons.get("footer", ""),
        },
        embed_audio=True,
        turn_overrides=turn_payload_dicts,
    )

    # --- Final 1080p MP4 Composition (Intro + All Slides/Inserts + Outro) ---
    final_mp4_info: dict[str, Any] | None = None
    if compose_mp4 and video_segments:
        import wave as _wave

        intro_dur = 4.0
        intro_title = compiled.course_title.strip()[:34]
        intro_sub = (compiled.slides[1].title.strip()[:32] if len(compiled.slides) > 1 else intro_title).rstrip("、，：;；")
        outro_sub = (compiled.institution_credit.split("核心主题")[0].strip() if "核心主题" in compiled.institution_credit else compiled.institution_credit).strip()[:32].rstrip("、，：;；")
        deck_footer = outro_sub or theme.ribbons.get("footer", "")
        intro_mp4 = render_intro_card_mp4(
            sess_dir / "intro_card.mp4",
            title=intro_title,
            subtitle=intro_sub,
            theme=theme,
            dur_s=intro_dur,
            resolution=(out_w, out_h),
            fps=container_fps,
            footer_text=deck_footer,
        )
        intro_wav = tmp_dir / "intro_chime.wav"
        n_samp = int(round(intro_dur * 16000))
        t_c = np.arange(n_samp, dtype=np.float32) / 16000.0
        chime = 0.35 * np.sin(2.0 * np.pi * 261.63 * t_c) + 0.28 * np.sin(2.0 * np.pi * 329.63 * t_c) + 0.22 * np.sin(2.0 * np.pi * 392.00 * t_c)
        env_c = np.minimum(1.0, t_c / 0.8) * np.minimum(1.0, (intro_dur - t_c) / 0.9) * np.exp(-0.22 * t_c)
        with _wave.open(str(intro_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(np.clip(chime * env_c * 0.055 * 32767.0, -32768, 32767).astype(np.int16).tobytes())

        outro_dur = 4.0
        takeaways = [sl.title.strip().rstrip("、，：;；")[:22] for sl in compiled.slides[1:4]] or [intro_title[:22]]
        outro_mp4 = render_outro_card_mp4(
            sess_dir / "outro_card.mp4",
            course_title=intro_title,
            subtitle=outro_sub,
            takeaways=takeaways,
            theme=theme,
            dur_s=outro_dur,
            resolution=(out_w, out_h),
            fps=container_fps,
            footer_text=deck_footer,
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
            bg_hex=theme.native_style["bg"],
            theme=theme,
        )

    # --- Stage 5: Final Package Gate (Fail-Fast, Exact PPTX Slide Order + Per-Slide Real Output + Zero Fallback) ---
    pkg_gate = run_final_package_gate(
        session_dir=sess_dir,
        expected_turn_count=len(course_plan.segments),
        expected_slide_numbers=[s.slide_num for s in compiled.slides],
        require_mp4=compose_mp4,
        require_html=True,
        allowed_course_corpus=compiled.allowed_course_corpus,
        forbid_fallback=strict_live,
    )
    if strict_fail_fast:
        enforce_gate_or_stop(pkg_gate, save_path=sess_dir / "final_package_gate.json", failure_dir=sess_dir / "failures")
    else:
        pkg_gate.save(sess_dir / "final_package_gate.json")

    cache_summary = cache.summary()
    (sess_dir / "five_layer_cache_summary.json").write_text(json.dumps(cache_summary, ensure_ascii=False, indent=2), encoding="utf-8")
    # Deliverable #8: cache_report.json (full 5-layer reuse & key-schema report)
    cache_report = {
        "session_id": session_id,
        "summary": cache_summary,
        "key_schemas": {
            "course": "pptx_path + file_size + mtime_ns + zip_structural_signature + existing_slides_dir + live_vlm + schema_v6",
            "math": "domain + schema_keys + base_theta + patch + op + target + schema_v6",
            "visual": "theme_sig + badge + start_theta + end_theta + scenarios + title + scene_source + target_fps + beat_durs + custom_code_len + schema_v6",
            "audio": "tts_texts + beat_pauses + voice_id + tts_mode + schema_v6",
            "avatar": "board_path + board_size + audio_key + gesture_phrases + focus_cell + power_on + fps + schema_v6",
        },
        "event_count": len(cache.events),
    }
    (sess_dir / "cache_report.json").write_text(json.dumps(cache_report, ensure_ascii=False, indent=2), encoding="utf-8")

    # Deliverable #7: execution_trace.json (complete per-segment & aggregated execution metrics)
    total_session_wall_s = round(time.perf_counter() - session_t0, 3)
    exec_trace_payload = {
        "session_id": session_id,
        "course_title": compiled.course_title,
        "domain": compiled.domain_inferred,
        "total_llm_calls": int(llm.usage.calls),
        "total_prompt_tokens": int(llm.usage.prompt_tokens),
        "total_completion_tokens": int(llm.usage.completion_tokens),
        "total_llm_wall_time_s": round(float(llm.usage.wall_time_s), 3),
        "total_render_wall_time_s": round(sum(float(s["render_wall_time_s"]) for s in execution_trace_segments), 3),
        "total_session_wall_time_s": total_session_wall_s,
        "aggregates": {
            "manim_actual_segments": sum(1 for s in execution_trace_segments if s["actual_executed_engine"] == "manim"),
            "pillow_actual_segments": sum(1 for s in execution_trace_segments if s["actual_executed_engine"] == "pillow_stepwise"),
            "vidu_actual_segments": sum(1 for s in execution_trace_segments if s["actual_executed_engine"] == "vidu"),
            "agent_custom_code_segments": sum(1 for s in execution_trace_segments if s["scene_source"] == "agent_generated"),
            "actual_18fps_segments": sum(1 for s in execution_trace_segments if abs(float(s["actual_render_fps"]) - 18.0) <= 0.6),
            "actual_24fps_segments": sum(1 for s in execution_trace_segments if abs(float(s["actual_render_fps"]) - 24.0) <= 0.6),
            "actual_12fps_segments": sum(1 for s in execution_trace_segments if abs(float(s["actual_render_fps"]) - 12.0) <= 0.6),
            "agent_vs_scheduler_engine_overrides": sum(
                1 for s in execution_trace_segments if s["agent_requested_engine"] != s["scheduler_selected_engine"]
            ),
        },
        "segments": execution_trace_segments,
    }
    (sess_dir / "execution_trace.json").write_text(json.dumps(exec_trace_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Phase 3 (4): Explicit 4-agent decision, scheduler selection, actual execution & override ledger
    agent_decisions_rows = []
    for seg_t in execution_trace_segments:
        req_e = str(seg_t.get("agent_requested_engine", ""))
        sch_e = str(seg_t.get("scheduler_selected_engine", ""))
        act_e = str(seg_t.get("actual_executed_engine", ""))
        overrides = []
        if req_e != sch_e:
            overrides.append(f"scheduler_overrode_director:{req_e}->{sch_e}")
        if sch_e != act_e:
            overrides.append(f"runtime_overrode_scheduler:{sch_e}->{act_e}")
        agent_decisions_rows.append(
            {
                "turn_idx": seg_t.get("turn_idx"),
                "segment_id": seg_t.get("segment_id"),
                "parent_page": seg_t.get("parent_page"),
                "badge_text": seg_t.get("badge_text"),
                "director_proposal": {
                    "teaching_action": seg_t.get("teaching_action"),
                    "requested_engine": req_e,
                    "scene_source": seg_t.get("scene_source"),
                },
                "scheduler_selection": {
                    "selected_engine": sch_e,
                    "selected_mode": seg_t.get("scheduler_mode"),
                    "target_fps": seg_t.get("target_fps"),
                    "show_avatar": seg_t.get("show_avatar"),
                },
                "actual_execution": {
                    "executed_engine": act_e,
                    "actual_render_fps": seg_t.get("actual_render_fps"),
                    "wall_time_s": seg_t.get("render_wall_time_s"),
                },
                "override_reasons": overrides,
            }
        )
    (sess_dir / "agent_decisions.json").write_text(
        json.dumps(
            {
                "session_id": session_id,
                "agent_count": 4,
                "agents": ["CourseDirectorAgent", "PedagogyLecturerAgent", "VisualCodeAgent", "GestureEmbodimentAgent"],
                "total_turns": len(agent_decisions_rows),
                "total_overrides": sum(1 for r in agent_decisions_rows if r["override_reasons"]),
                "decisions": agent_decisions_rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # Deliverable #10: consolidated 5-stage validation_report.json + post-composition telemetry check
    tl_summary_data: dict[str, Any] = {}
    tl_file = sess_dir / "final_lecture_timeline.json"
    if tl_file.is_file():
        try:
            tl_summary_data = json.loads(tl_file.read_text(encoding="utf-8"))
        except Exception:
            tl_summary_data = {}
    actual_avatar_tel = (pkg_gate.checks or {}).get("actual_video_avatar_telemetry") or {}
    if tl_summary_data.get("max_continuous_no_avatar_s") is not None:
        actual_avatar_tel["max_continuous_no_avatar_s"] = tl_summary_data["max_continuous_no_avatar_s"]
    content_gate_failures = []
    for td_i in range(len(artifacts)):
        cg_p = sess_dir / f"turn_{td_i:02d}" / "content_gate.json"
        if cg_p.is_file():
            try:
                cgd = json.loads(cg_p.read_text(encoding="utf-8"))
                if not cgd.get("passed", False):
                    content_gate_failures.append({"turn_idx": td_i, "violations": cgd.get("violations", [])})
            except Exception:
                pass
    pre_failures = [r for r in validation_turn_reports if not r["pre_render_passed"]]
    post_failures = [r for r in validation_turn_reports if not r["post_render_passed"]]
    failed_checks_count = (
        (0 if in_gate.passed else len(in_gate.violations))
        + sum(len(x.get("violations", [])) for x in content_gate_failures)
        + sum(len(r["pre_render_violations"]) for r in pre_failures)
        + sum(len(r["post_render_violations"]) for r in post_failures)
        + (0 if pkg_gate.passed else len(pkg_gate.violations))
    )
    validation_report = {
        "session_id": session_id,
        "all_passed": bool(in_gate.passed and pkg_gate.passed and not content_gate_failures and not pre_failures and not post_failures),
        "failed_checks_count": failed_checks_count,
        "stage_1_input_gate": in_gate.to_dict(),
        "stage_2_content_gate_failures": content_gate_failures,
        "stage_3_4_turn_visual_and_render_gates": validation_turn_reports,
        "stage_5_final_package_gate": pkg_gate.to_dict(),
        "actual_video_avatar_telemetry": actual_avatar_tel,
    }
    (sess_dir / "validation_report.json").write_text(json.dumps(validation_report, ensure_ascii=False, indent=2), encoding="utf-8")

    if primary_tree is not None:
        (sess_dir / "state_history_tree.json").write_text(json.dumps(primary_tree.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        (sess_dir / "state_history_tree.json").write_text(json.dumps({"conceptual_only": True, "trees_by_slide": {}}, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        "session_id": session_id,
        "course_title": compiled.course_title,
        "domain": compiled.domain_inferred,
        "agents": registry.names(),
        "orig_slide_count": compiled.slide_count,
        "covered_orig_slides": course_plan.covered_orig_slides,
        "turn_count": len(artifacts),
        "auto_generated_questions": course_plan.auto_generated_questions,
        "user_input_questions": course_plan.user_input_questions,
        "artifacts_dir": str(sess_dir),
        "interactive_html": str(html_path),
        "final_mp4": final_mp4_info,
        "actual_video_avatar_telemetry": actual_avatar_tel,
        "execution_aggregates": exec_trace_payload["aggregates"],
        "total_llm_calls": int(llm.usage.calls),
        "total_render_wall_time_s": exec_trace_payload["total_render_wall_time_s"],
        "total_session_wall_time_s": total_session_wall_s,
        "cache_summary": cache_summary,
        "failed_checks_count": failed_checks_count,
        "final_package_gate_passed": pkg_gate.passed,
    }
    (sess_dir / "session_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary
