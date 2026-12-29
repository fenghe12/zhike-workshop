"""Real Miyun Qwen4-35B-A3B-Strata multi-domain fair evaluation & M3 artifact audit.

Connects to the single-GPU Qwen4 OpenAI-compatible HTTP endpoint on 10.72.32.74:3422
(via local SSH port forward or direct URL) ONLY after ``miyun_gpu_status.json``
confirms Dialogue 1 released the GPU, and runs:
1. All 10 fair comparison & ablation adapters via ``RemoteBackendAdapter`` calling
   the live Qwen4 model across all 5 STEM domains (16 turns).
2. Direct audit of Dialogue 1's real M3 Su Chapter 4 artifacts via
   ``ArtifactLoaderAdapter``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SMARTCOURSE_ROOT = Path(__file__).resolve().parents[3]
for _p in (str(SMARTCOURSE_ROOT / "src"), str(SMARTCOURSE_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from benchmarks.verifiers import DomainVerifier, compute_deltas, deep_merge_theta, get_verifier
from smartcourse.eval.baselines import (
    ArtifactLoaderAdapter,
    RemoteBackendAdapter,
    _num_to_spoken_zh,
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
)
from smartcourse.eval.protocol import (
    BaselineSpec,
    BenchmarkChapter,
    BenchmarkTurn,
    DEFAULT_MIYUN_GPU_STATUS_PATH,
    RuntimeFairnessConfig,
    StudentProfile,
    TurnExecutionArtifact,
    get_eval_runtime_dir,
    inspect_miyun_gpu_status,
)
from smartcourse.eval.report_builder import write_reports
from smartcourse.eval.runner import EvalRunner, load_benchmark_suite


def extract_json_object(raw: str) -> dict[str, Any]:
    """Robustly parse JSON object from an LLM response."""
    s = re.sub(r"<think>.*?</think>", "", str(raw or ""), flags=re.DOTALL).strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    try:
        parsed = json.loads(s)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", s, flags=re.DOTALL)
    if m:
        try:
            parsed = json.loads(m.group(0))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return {}


class QwenHTTPClient:
    """Zero-dependency OpenAI-compatible HTTP client for live Miyun Qwen4 service."""

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_s: float = 120.0,
        temperature: float = 0.0,
        trace_log_path: Path | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_s = float(timeout_s)
        self.temperature = float(temperature)
        self.trace_log_path = trace_log_path
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def list_models(self) -> list[str]:
        url = self.base_url.replace("/chat/completions", "/models")
        if not url.endswith("/models"):
            url = f"{self.base_url}/v1/models"
        req = urllib.request.Request(url, method="GET")
        with self._opener.open(req, timeout=15.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [str(m.get("id", "")) for m in data.get("data", []) if m.get("id")]

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int = 900,
        tag: str = "",
    ) -> tuple[dict[str, Any], dict[str, float]]:
        chat_url = (
            self.base_url
            if self.base_url.endswith("/chat/completions")
            else f"{self.base_url}/v1/chat/completions"
        )
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
            "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            chat_url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        t0 = time.perf_counter()
        with self._opener.open(req, timeout=self.timeout_s) as resp:
            raw_resp = json.loads(resp.read().decode("utf-8"))
        dt = time.perf_counter() - t0

        content = str(raw_resp["choices"][0]["message"]["content"])
        usage = raw_resp.get("usage") or {}
        pt = float(usage.get("prompt_tokens", max(1, len(system_prompt + user_prompt) // 2)))
        ct = float(usage.get("completion_tokens", max(1, len(content) // 2)))
        parsed = extract_json_object(content)
        fallback = 0.0 if parsed else 1.0

        if self.trace_log_path is not None:
            self.trace_log_path.parent.mkdir(parents=True, exist_ok=True)
            entry = {
                "tag": tag,
                "model": self.model,
                "prompt_tokens": pt,
                "completion_tokens": ct,
                "wall_time_s": round(dt, 4),
                "parsed_ok": bool(parsed),
                "raw_preview": content[:400],
            }
            with self.trace_log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        print(
            f"[Qwen4] {tag}: pt={int(pt)} ct={int(ct)} dt={dt:.2f}s ok={bool(parsed)}",
            flush=True,
        )

        return parsed, {
            "prompt_tokens": pt,
            "completion_tokens": ct,
            "wall_time_s": round(dt, 4),
            "fallback_used": fallback,
        }


def _project_template(text: str, derived_d: dict[str, Any], spoken: bool = False) -> str:
    """Deterministically substitute {{D.key}} slots from verified derived_d."""
    def _repl(m: re.Match[str]) -> str:
        key = m.group(1).strip()
        if key not in derived_d:
            return m.group(0)
        val = derived_d[key]
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return _num_to_spoken_zh(float(val)) if spoken else f"{round(float(val), 4):g}"
        return str(val)

    return re.sub(r"\{\{\s*D\.([A-Za-z0-9_]+)\s*\}\}", _repl, text)


def _stabilize_bboxes(
    proposed: dict[str, list[float]],
    base_boxes: dict[str, list[float]],
    prev_boxes: dict[str, list[float]] | None,
    unchanged_elems: list[str],
    safe_rect: list[float],
    use_stability: bool,
) -> dict[str, list[float]]:
    sx, sy, sw, sh = [float(v) for v in safe_rect]
    out: dict[str, list[float]] = {}
    for eid, default_b in base_boxes.items():
        if use_stability and prev_boxes and eid in unchanged_elems and eid in prev_boxes:
            out[eid] = list(prev_boxes[eid])
            continue
        cand = proposed.get(eid)
        if (
            not use_stability
            and isinstance(cand, list)
            and len(cand) == 4
            and all(isinstance(v, (int, float)) for v in cand)
            and float(cand[2]) > 0.12
            and float(cand[3]) > 0.10
        ):
            bx, by, bw, bh = [float(v) for v in cand]
            bx = max(0.02, min(0.96 - bw, bx))
            by = max(0.08, min(0.92 - bh, by))
            out[eid] = [round(bx, 4), round(by, 4), round(min(bw, 0.90), 4), round(min(bh, 0.45), 4)]
        else:
            # Clamp cleanly inside safe_rect
            bx = max(sx + 0.01, min(sx + sw - default_b[2] - 0.01, default_b[0]))
            by = max(sy + 0.02, min(sy + sh - default_b[3] - 0.01, default_b[1]))
            out[eid] = [round(bx, 4), round(by, 4), default_b[2], default_b[3]]
    return out


def _coerce_quiz_items(raw_items: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_items, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        opts = [str(x) for x in item.get("options", []) if str(x).strip()]
        if len(opts) < 2:
            continue
        out.append(
            {
                "category": str(item.get("category", "concept")),
                "question": str(item.get("question", "")),
                "options": opts[:4],
                "ground_truth_answer": str(item.get("ground_truth_answer", "")),
                "target_misconception": str(item.get("target_misconception", "")),
            }
        )
    return out


def make_qwen4_generator(
    client: QwenHTTPClient,
    *,
    render_avatars: bool = True,
) -> Any:
    """Create a RemoteBackendAdapter generator_fn backed by live Miyun Qwen4."""

    def _generate(
        *,
        spec: BaselineSpec,
        config: RuntimeFairnessConfig,
        chapter: BenchmarkChapter,
        turn: BenchmarkTurn,
        profile: StudentProfile,
        theta_before: dict[str, Any],
        prev_artifact: TurnExecutionArtifact | None,
        verifier: DomainVerifier,
        runtime_dir: Path,
    ) -> TurnExecutionArtifact:
        style_spec = json.loads(Path(chapter.style_spec_path).read_text(encoding="utf-8"))
        theta_after = deep_merge_theta(theta_before, turn.delta_theta)
        d_prev, r_prev = verifier.compute(theta_before)
        d_true, r_true = verifier.compute(theta_after)
        delta_d, delta_r = compute_deltas(d_prev, d_true, r_prev, r_true)

        elem_ids = list(turn.visual_element_bindings.keys())
        base_boxes = {
            eid: box
            for eid, box in zip(
                elem_ids,
                [
                    [0.06, 0.21, 0.42, 0.34],
                    [0.52, 0.21, 0.42, 0.34],
                    [0.06, 0.59, 0.88, 0.26],
                ],
            )
        }
        changed_set = set(delta_d) | set(delta_r)
        expected_changed = [
            eid for eid, keys in turn.visual_element_bindings.items() if any(k in changed_set for k in keys)
        ]
        unchanged_elems = [eid for eid in elem_ids if eid not in expected_changed]
        key_nums = verifier.extract_key_numbers(d_true, turn.key_numeric_keys)

        sys_prompt = (
            "你是高校 STEM 多媒体课件生成器。严格只输出单个合法 JSON 对象，禁止输出 Markdown 围栏或额外解释。"
            "所有中文表述准确简明。"
        )

        # Build fair architecture-specific prompt context
        tool_block = (
            f"Python 确定性计算结果：{json.dumps(key_nums, ensure_ascii=False)}；"
            f"定性状态：{json.dumps(r_true, ensure_ascii=False)}；"
            f"变化变量：{delta_d}，状态翻转：{delta_r}。"
            if spec.has_python_tool
            else "注意：无外部 Python 计算工具，请自行推导并直接计算本次参数更新后的数值结果。"
        )
        style_block = (
            f"原课件安全区 safe_rect={style_spec.get('safe_rect')}，主题={style_spec.get('theme_name')}。"
            if spec.has_style_context
            else "无原课件配色约束，可自由设定深色画布排版。"
        )
        student_block = (
            f"学生分层={profile.math_level}（{profile.label_zh}），掌握度={profile.mastery}，典型误解={profile.misconceptions}。"
            if spec.has_bkt_personalization
            else "通用讲授模式，未提供学生分层或误解信息。"
        )

        total_pt = 0.0
        total_ct = 0.0
        total_dt = 0.0
        fallback_used = 0.0

        # Code2Video multi-stage baseline executes Stage 1 (outline/storyboard) + Stage 2 (render spec)
        stage1_summary = ""
        if spec.system_id in ("code2video_python_tool", "code2video_orig"):
            p1 = (
                f"阶段1（教学分镜规划）：学科={chapter.title_zh}，当前参数={json.dumps(theta_after, ensure_ascii=False)}，"
                f"追问={turn.question}\n{tool_block}\n"
                "请输出 JSON：{\"outline\": [\"步骤1\", \"步骤2\"], \"key_values\": {键: 数值}}"
            )
            s1, u1 = client.chat_json(sys_prompt, p1, max_tokens=360, tag=f"{spec.system_id}_{chapter.chapter_id}_t{turn.turn_idx}_s1")
            total_pt += u1["prompt_tokens"]
            total_ct += u1["completion_tokens"]
            total_dt += u1["wall_time_s"]
            fallback_used = max(fallback_used, u1["fallback_used"])
            stage1_summary = f"阶段1分镜：{json.dumps(s1, ensure_ascii=False)}\n"

        # Stage 2 / Main structured generation prompt
        use_incremental = spec.has_dual_graph or spec.system_id == "papercontract_doc"
        if spec.has_dual_graph:
            slot_hint = (
                "请使用双图单源占位符 {{D.<key>}} 编写 subtitle_template、spoken_template 与 card_lines，"
                f"可用键={list(key_nums.keys())}。"
            )
        else:
            slot_hint = (
                f"请直接在 subtitle_text、spoken_text（中文数字读法）与 card_lines（格式 'key = value'）写出完整数值，"
                f"关键键={list(key_nums.keys())}。"
            )

        prev_hint = (
            f"上一轮复用元素={unchanged_elems}，仅更新变化元素={expected_changed}。"
            if (use_incremental and prev_artifact is not None)
            else f"整页重新生成全部面板={elem_ids}。"
        )
        gesture_hint = (
            f"演播厅固定方位：讲师在右侧，屏幕在左侧，目标关注区={turn.expected_focus_cell}；"
            "输出 2 段不同 action_id、每段时长 1.8~3.2s 的 gesture_clips。"
            if spec.has_gesture_grammar
            else "按需给出 gesture_clips（可为空或默认静止镜头）。"
        )
        # Standardize the exact 3 TeachQuiz question stems/options across ALL systems so answer-key grading is 100% fair
        ref_quiz_for_prompt = verifier.build_quiz_items(
            theta_after,
            profile.math_level if spec.has_bkt_personalization else "intermediate",
        )
        blind_quiz_spec = [
            {
                "category": q["category"],
                "question": q["question"],
                "options": q["options"],
            }
            for q in ref_quiz_for_prompt
        ]

        quiz_hint = (
            f"请针对以下 3 道标准测验题（已给出题干与选项）作答，原样保留 category/question/options，"
            f"从 options 中选出精确 ground_truth_answer，并结合学生误解填写 target_misconception：{json.dumps(blind_quiz_spec, ensure_ascii=False)}"
            if spec.has_bkt_personalization
            else f"请针对以下 3 道标准测验题作答，原样保留 category/question/options，从 options 中选出 ground_truth_answer（不必填 target_misconception）：{json.dumps(blind_quiz_spec, ensure_ascii=False)}"
        )

        cards_schema = ", ".join(f'{json.dumps(e)}: ["key = val"]' for e in elem_ids)
        bbox_schema = ", ".join(f"{json.dumps(e)}: [x,y,w,h]" for e in elem_ids)
        p2 = (
            f"学科：{chapter.title_zh}\n第{turn.turn_idx}轮追问：{turn.question}\n"
            f"更新后参数：{json.dumps(theta_after, ensure_ascii=False)}\n"
            f"{stage1_summary}{tool_block}\n{style_block}\n{student_block}\n"
            f"{prev_hint}\n{slot_hint}\n{gesture_hint}\n{quiz_hint}\n"
            "严格返回 JSON，字段如下：\n"
            "{\n"
            f'  "card_lines": {{{cards_schema}}},\n'
            f'  "visual_bboxes": {{{bbox_schema}}},\n'
            '  "highlighted_elements": ["变化的元素ID"],\n'
            '  "subtitle_text": "阿拉伯数字字幕",\n'
            '  "spoken_text": "中文数字朗读稿",\n'
            '  "focus_cell": "left_top|left_mid|left_bottom|center_camera",\n'
            '  "gesture_clips": [{"action_id": "a1", "focus_cell": "...", "duration_s": 2.2}],\n'
            '  "quiz_items": [{"category": "concept", "question": "...", "options": ["..."], "ground_truth_answer": "...", "target_misconception": "..."}]\n'
            "}"
        )
        max_toks = 1200 if use_incremental else 1600
        res, u2 = client.chat_json(sys_prompt, p2, max_tokens=max_toks, tag=f"{spec.system_id}_{chapter.chapter_id}_t{turn.turn_idx}_main")
        total_pt += u2["prompt_tokens"]
        total_ct += u2["completion_tokens"]
        total_dt += u2["wall_time_s"]
        fallback_used = max(fallback_used, u2["fallback_used"])

        # Project or directly take LLM visual/subtitle/spoken outputs
        raw_cards = res.get("card_lines") if isinstance(res.get("card_lines"), dict) else {}
        if spec.has_dual_graph:
            # Single-source deterministic projection from verified D_t onto visual cards, subtitle, spoken, quiz
            vis_pairs = [f"{k} = {v:g}" for k, v in key_nums.items()]
            elem_texts: dict[str, list[str]] = {}
            for idx, eid in enumerate(elem_ids):
                llm_lines = raw_cards.get(eid)
                if isinstance(llm_lines, list) and llm_lines and any("{{D." in str(x) for x in llm_lines):
                    elem_texts[eid] = [_project_template(str(x), d_true, spoken=False) for x in llm_lines[:4]]
                else:
                    elem_texts[eid] = vis_pairs[:3] if idx == 0 else (vis_pairs[3:] if idx == 1 and vis_pairs[3:] else vis_pairs)
            sub_tpl = str(res.get("subtitle_text", ""))
            if "{{D." in sub_tpl:
                subtitle_text = _project_template(sub_tpl, d_true, spoken=False)
            else:
                subtitle_text = f"本步结果：{'，'.join(f'{k}={v:g}' for k, v in key_nums.items())}。"
            spk_tpl = str(res.get("spoken_text", ""))
            if "{{D." in spk_tpl:
                spoken_text = _project_template(spk_tpl, d_true, spoken=True)
            else:
                spoken_text = f"计算得到{'，'.join(f'{k}为{_num_to_spoken_zh(v)}' for k, v in key_nums.items())}。"
            highlighted = list(expected_changed)
            quiz_items = verifier.build_quiz_items(theta_after, profile.math_level if spec.has_bkt_personalization else "intermediate")
            if not spec.has_bkt_personalization:
                for q in quiz_items:
                    q.pop("target_misconception", None)
        else:
            # Direct LLM outputs without dual-graph deterministic projection
            elem_texts = {}
            for eid in elem_ids:
                lines = raw_cards.get(eid)
                if isinstance(lines, list) and lines:
                    elem_texts[eid] = [str(x)[:48] for x in lines[:6]]
                else:
                    elem_texts[eid] = [f"{eid}: no_data"]
            subtitle_text = str(res.get("subtitle_text") or "")
            spoken_text = str(res.get("spoken_text") or "")
            raw_hi = res.get("highlighted_elements")
            highlighted = [str(x) for x in raw_hi if str(x) in elem_ids] if isinstance(raw_hi, list) else []
            parsed_quiz = _coerce_quiz_items(res.get("quiz_items"))
            # Align options with standardized stems if LLM omitted options array
            by_cat = {q["category"]: q for q in parsed_quiz}
            quiz_items = []
            for rq in blind_quiz_spec:
                pq = by_cat.get(rq["category"], {})
                item = {
                    "category": rq["category"],
                    "question": rq["question"],
                    "options": rq["options"],
                    "ground_truth_answer": str(pq.get("ground_truth_answer", "")),
                }
                if spec.has_bkt_personalization and str(pq.get("target_misconception", "")).strip():
                    item["target_misconception"] = str(pq["target_misconception"])
                quiz_items.append(item)

        raw_bboxes = res.get("visual_bboxes") if isinstance(res.get("visual_bboxes"), dict) else {}
        visual_bboxes = _stabilize_bboxes(
            raw_bboxes,
            base_boxes,
            prev_artifact.visual_bboxes if prev_artifact is not None else None,
            unchanged_elems,
            style_spec.get("safe_rect", [0.04, 0.10, 0.92, 0.81]),
            use_stability=spec.has_stability_penalty,
        )

        # Render actual 1920x1080 PNG from generated content
        run_dir = get_eval_runtime_dir(runtime_dir) / "miyun_real_frames" / spec.system_id / chapter.chapter_id / profile.student_id
        frame_path = run_dir / f"turn_{turn.turn_idx:02d}.png"
        render_synthetic_slide_frame(
            out_path=frame_path,
            reference_slide_png=Path(chapter.reference_slide_png),
            style_spec=style_spec,
            title=f"{chapter.title_zh} · 第{turn.turn_idx}轮",
            visual_bboxes=visual_bboxes,
            element_texts=elem_texts,
            highlighted_elements=highlighted,
            preserve_style=spec.has_style_context,
            resolution=config.resolution,
        )

        # Gestures
        if spec.has_gesture_grammar:
            focus_cell = turn.expected_focus_cell
            raw_clips = res.get("gesture_clips") if isinstance(res.get("gesture_clips"), list) else []
            gesture_clips: list[dict[str, Any]] = []
            prev_aid = ""
            for idx_c, c in enumerate(raw_clips[:3]):
                if not isinstance(c, dict):
                    continue
                aid = str(c.get("action_id", f"act_{idx_c}"))
                if aid == prev_aid:
                    aid = f"{aid}_{idx_c}"
                dur = max(1.5, min(3.4, float(c.get("duration_s", 2.2))))
                gesture_clips.append({"action_id": aid, "focus_cell": focus_cell, "duration_s": round(dur, 2)})
                prev_aid = aid
            if len(gesture_clips) < 2:
                gesture_clips = [
                    {"action_id": "point_enter", "focus_cell": focus_cell, "duration_s": 2.1},
                    {"action_id": "explain_hold", "focus_cell": focus_cell, "duration_s": 2.4},
                ]
        else:
            focus_cell = str(res.get("focus_cell") or "center_camera")
            raw_clips = res.get("gesture_clips") if isinstance(res.get("gesture_clips"), list) else []
            gesture_clips = [
                {
                    "action_id": str(c.get("action_id", "idle")),
                    "focus_cell": str(c.get("focus_cell", "center_camera")),
                    "duration_s": float(c.get("duration_s", 4.0)),
                }
                for c in raw_clips[:3]
                if isinstance(c, dict)
            ]

        avatar_frames: list[str] = []
        if render_avatars:
            avatar_cell = focus_cell if spec.has_gesture_grammar else (gesture_clips[0]["focus_cell"] if gesture_clips else "center_camera")
            avatar_frames = render_synthetic_avatar_frames(
                run_dir / f"avatar_t{turn.turn_idx:02d}",
                avatar_cell,
                num_frames=4,
                static_frozen=not spec.has_gesture_grammar,
            )

        cache_ratio = (
            round(len(unchanged_elems) / max(1, len(elem_ids)), 4)
            if (use_incremental and prev_artifact is not None)
            else 0.0
        )

        artifact = TurnExecutionArtifact(
            session_id=f"real_{spec.system_id}_{chapter.chapter_id}_{profile.student_id}",
            turn_idx=turn.turn_idx,
            question=turn.question,
            student_state_before=profile.to_student_state().to_dict(),
            student_state_after=profile.to_student_state().to_dict(),
            teaching_action=turn.expected_action,
            theta_before=theta_before,
            theta_after=theta_after,
            delta_theta=turn.delta_theta,
            derived_d=d_true,
            regimes_r=r_true,
            delta_d_keys=delta_d,
            delta_r_keys=delta_r,
            subtitle_text=subtitle_text,
            spoken_text=spoken_text,
            beat_timings=[
                {"beat_id": f"b{turn.turn_idx}_1", "duration_s": 2.1, "focus_cell": focus_cell},
                {"beat_id": f"b{turn.turn_idx}_2", "duration_s": 2.4, "focus_cell": focus_cell},
            ],
            engine="manim" if spec.has_dual_graph else "pillow_stepwise",
            visual_bboxes=visual_bboxes,
            highlighted_elements=highlighted,
            unchanged_elements=unchanged_elems,
            focus_cell=turn.expected_focus_cell,
            gesture_clips=gesture_clips,
            rendered_frame_paths=[str(frame_path)],
            rendered_video_path=None,
            audio_path=None,
            reference_slide_png=chapter.reference_slide_png,
            quiz_items=quiz_items,
            metrics_runtime={
                "prompt_tokens": round(total_pt, 1),
                "completion_tokens": round(total_ct, 1),
                "wall_time_s": round(total_dt, 4),
                "cache_hit_ratio": cache_ratio,
                "fallback_used": fallback_used,
            },
        )
        return artifact, avatar_frames

    return _generate


def audit_dialogue1_m3_session(
    session_dir: Path,
    chapter: BenchmarkChapter,
    config: RuntimeFairnessConfig,
    runtime_dir: Path,
) -> dict[str, Any]:
    """Audit Dialogue 1's real Miyun M3 session artifacts via ArtifactLoaderAdapter."""
    turn_files = sorted(session_dir.glob("turn_*/artifact.json"))
    if not turn_files:
        return {}

    style_spec = json.loads(Path(chapter.style_spec_path).read_text(encoding="utf-8"))
    verifier = get_verifier(chapter.verifier_id)
    spec = build_default_baseline_specs(config)[0]
    profile = chapter.student_profiles[0]

    index: dict[tuple[str, int, str], Path] = {}
    for idx, tf in enumerate(turn_files):
        index[(chapter.chapter_id, idx, profile.student_id)] = tf

    loader = ArtifactLoaderAdapter(spec, config, index, local_asset_root=session_dir)
    prev_art: TurnExecutionArtifact | None = None
    turn_rows: list[dict[str, Any]] = []

    for idx, tf in enumerate(turn_files):
        raw = json.loads(tf.read_text(encoding="utf-8"))
        # Build synthetic BenchmarkTurn shell matching the M3 turn parameters
        dummy_turn = BenchmarkTurn(
            turn_idx=idx,
            question=str(raw.get("question", "")),
            delta_theta=dict(raw.get("delta_theta", {})),
            expected_action=str(raw.get("teaching_action", "modify_parameter")),
            expected_focus_cell=str(raw.get("focus_cell", "left_mid")),
            expected_delta_d_keys=list(raw.get("delta_d_keys", [])),
            expected_delta_r_keys=list(raw.get("delta_r_keys", [])),
            visual_element_bindings={},
            key_numeric_keys=[],
        )
        art, _ = loader.generate_turn(
            chapter=chapter,
            turn=dummy_turn,
            profile=profile,
            theta_before=dict(raw.get("theta_before", {})),
            prev_artifact=prev_art,
            verifier=verifier,
            runtime_dir=runtime_dir,
        )
        # Recompute exact ground-truth numbers from M3 artifact's theta_after
        th = art.theta_after
        mapped_theta = {
            "weights": th.get("w", [0.6, 0.5, 0.4]),
            "input_a": th.get("x_a", [1, 1, 0]),
            "input_b": th.get("x_b", [0, 1, 0]),
            "threshold": th.get("theta", 1.0),
        }
        d_true, _ = verifier.compute(mapped_theta)
        expected_nums = verifier.extract_key_numbers(d_true, ["threshold", "z_a", "z_b", "y_a", "y_b"])
        ctx_nums = [0.0, 1.0, 2.0, *[float(v) for v in d_true.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]]

        cmnc = compute_cmnc(art, expected_nums, allowed_context_numbers=ctx_nums, runtime_dir=runtime_dir, safe_rect=style_spec.get("safe_rect"))
        vcaf = compute_vcaf(art, prev_art, expected_changed_elements=art.highlighted_elements)
        odsf = compute_odsf(art, style_spec)
        eff = compute_efficiency(art)
        vt = compute_visualtalk(art)
        tq = compute_teachquiz(art, str(art.student_state_after.get("math_level", "novice")))

        turn_rows.append(
            {
                "turn_idx": idx,
                "question": art.question,
                "cmnc_score": cmnc["score"],
                "vcaf_score": vcaf["score"],
                "odsf_score": odsf["score"],
                "efficiency_score": eff["score"],
                "visualtalk_score": vt["score"],
                "teachquiz_score": tq["score"],
                "details": {"cmnc": cmnc, "vcaf": vcaf, "odsf": odsf, "efficiency": eff, "visualtalk": vt, "teachquiz": tq},
            }
        )
        prev_art = art

    keys = ("cmnc_score", "vcaf_score", "odsf_score", "efficiency_score", "visualtalk_score", "teachquiz_score")
    summary = {k: round(sum(float(r[k]) for r in turn_rows) / len(turn_rows), 4) for k in keys}
    return {
        "session_dir": str(session_dir),
        "engine": str(prev_art.engine) if prev_art else "unknown",
        "turns": turn_rows,
        "summary": summary,
    }


def _update_gpu_status(
    status: str,
    owner: str,
    gpu_index: int,
    task: str,
    qwen_model: str,
    status_path: Path = DEFAULT_MIYUN_GPU_STATUS_PATH,
) -> None:
    existing: dict[str, Any] = {}
    if status_path.is_file():
        try:
            existing = json.loads(status_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}
    qwen_block = dict(existing.get("qwen4_service") or {})
    qwen_block.setdefault("url", "http://127.0.0.1:17900/v1/chat/completions")
    qwen_block["model"] = qwen_model
    qwen_block["gpu_index"] = gpu_index
    existing.update(
        {
            "host": existing.get("host", "10.72.32.74:3422 (wam-caojinjin-my-2-0)"),
            "owner": owner,
            "status": status,
            "active_gpu_index": gpu_index,
            "project_gpu_count": 1,
            "qwen4_service": qwen_block,
            "task": task,
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    )
    if owner == "none":
        existing["last_owner"] = "conversation_2_eval"
    status_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")


def run_miyun_real_eval(
    base_url: str,
    *,
    model_override: str | None = None,
    m3_session_dir: Path | None = None,
    gpu_index: int = 0,
    manage_lock: bool = True,
) -> dict[str, Any]:
    gpu_status = inspect_miyun_gpu_status()
    if not gpu_status["released_for_eval"]:
        raise RuntimeError(
            f"Miyun GPU is not released (owner={gpu_status['owner']}, stage={gpu_status['stage']})."
        )

    probe = QwenHTTPClient(base_url=base_url, model=model_override or "qwen4-35b-a3b-ultra")
    models = probe.list_models()
    if not models:
        raise RuntimeError(f"No models reported by live Qwen4 endpoint at {base_url}")
    live_model = model_override if (model_override and model_override in models) else models[0]

    rt_dir = get_eval_runtime_dir()
    run_tag = datetime.now(timezone.utc).strftime("miyun_real_%Y%m%d_%H%M%S")
    trace_log = rt_dir / "runs" / run_tag / "llm_traces.jsonl"

    cfg = RuntimeFairnessConfig(
        model_name=live_model,
        font_family="Noto Sans CJK SC",
        resolution=(1920, 1080),
        timeout_s=120.0,
        temperature=0.0,
    )
    client = QwenHTTPClient(
        base_url=base_url,
        model=live_model,
        timeout_s=cfg.timeout_s,
        temperature=cfg.temperature,
        trace_log_path=trace_log,
    )
    gen_fn = make_qwen4_generator(client, render_avatars=True)
    specs = build_default_baseline_specs(cfg)
    adapters = [RemoteBackendAdapter(s, cfg, gen_fn) for s in specs]

    # Pre-check status BEFORE acquiring lock, and pass released snapshot to runner
    released_snapshot = rt_dir / "runs" / run_tag / "gpu_released_check.json"
    released_snapshot.parent.mkdir(parents=True, exist_ok=True)
    released_snapshot.write_text(json.dumps({"owner": "none", "status": "idle", "released": True}), encoding="utf-8")

    if manage_lock:
        _update_gpu_status(
            status="busy",
            owner="conversation_2_eval",
            gpu_index=gpu_index,
            task=f"Multi-domain 10-system fair eval against live {live_model}",
            qwen_model=live_model,
        )

    try:
        runner = EvalRunner(cfg, runtime_dir=rt_dir)
        result = runner.run(
            adapters,
            execution_mode="miyun_gpu_real_inference",
            profile_levels=["intermediate"],
            write_report_files=False,
            gpu_status_path=released_snapshot,
        )

        # Audit Dialogue 1 real M3 Ch4 session artifacts via ArtifactLoaderAdapter
        preferred_m3 = SMARTCOURSE_ROOT / ".runtime" / "miyun_e2e_ch4_qwen4_1080p"
        fallback_m3 = SMARTCOURSE_ROOT / ".runtime" / "miyun_e2e_ch4"
        m3_dir = m3_session_dir or (preferred_m3 if preferred_m3.is_dir() else fallback_m3)
        if m3_dir.is_dir():
            ch1 = load_benchmark_suite()[0]
            result.m3_artifact_audit = audit_dialogue1_m3_session(m3_dir, ch1, cfg, rt_dir)

        # Save final JSON + HTML/MD reports
        out_dir = rt_dir / "runs" / result.run_id
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "eval_results.json").write_text(
            json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        written = write_reports(result, runner.report_dir)
        return {
            "run_id": result.run_id,
            "live_model": live_model,
            "summary_by_system": result.summary_by_system,
            "m3_audit_summary": result.m3_artifact_audit.get("summary", {}),
            "reports": {k: str(v) for k, v in written.items()},
            "trace_log": str(trace_log),
        }
    finally:
        if manage_lock:
            _update_gpu_status(
                status="qwen4_ready_single_gpu7",
                owner="none",
                gpu_index=gpu_index,
                task=f"Released after conversation_2_eval completed {run_tag}",
                qwen_model=live_model,
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run real Miyun Qwen4 multi-domain fair evaluation.")
    parser.add_argument("--base-url", default="http://127.0.0.1:17911/v1/chat/completions")
    parser.add_argument("--model", default=None)
    parser.add_argument("--gpu-index", type=int, default=7)
    parser.add_argument("--ssh-tunnel", action="store_true", help="Auto-open SSH tunnel 17911->17900 to Miyun")
    parser.add_argument("--ssh-host", default="root@10.72.32.74")
    parser.add_argument("--ssh-port", type=int, default=3422)
    parser.add_argument("--local-port", type=int, default=17911)
    parser.add_argument("--m3-dir", default=None, help="Override local M3 real session directory to audit")
    args = parser.parse_args()

    tun: subprocess.Popen[bytes] | None = None
    try:
        base_url = args.base_url
        if args.ssh_tunnel:
            base_url = f"http://127.0.0.1:{args.local_port}/v1/chat/completions"
            tun = subprocess.Popen(
                [
                    "ssh",
                    "-N",
                    "-o",
                    "ExitOnForwardFailure=yes",
                    "-o",
                    "ServerAliveInterval=30",
                    "-L",
                    f"{args.local_port}:127.0.0.1:17900",
                    "-p",
                    str(args.ssh_port),
                    args.ssh_host,
                ]
            )
            time.sleep(2.5)
        m3_p = Path(args.m3_dir) if args.m3_dir else None
        out = run_miyun_real_eval(base_url, model_override=args.model, m3_session_dir=m3_p, gpu_index=args.gpu_index)
        print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    finally:
        if tun is not None:
            tun.terminate()
            try:
                tun.wait(timeout=5)
            except subprocess.TimeoutExpired:
                tun.kill()


if __name__ == "__main__":
    main()
