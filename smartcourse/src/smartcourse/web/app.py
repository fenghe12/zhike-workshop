"""Phase 4 Interactive Browser Course Application & Real-Response Student Personalization.

Provides a runnable HTTP server + interactive single-page classroom interface supporting:
1. Step-by-step slide & beat playback, pause, prev/next, and main-lecture cursor resume.
2. Live parameter intervention wired directly to the compiled Python ``DualGraphKernel``
   and ``SemanticMathReport`` (zero fabricated JS-only math for backend compute).
3. Free-text question submission connected to approved live Qwen4 / CosyVoice services:
   explicitly blocks with HTTP 503 and a visible UI warning when live approved services are offline.
4. Real active student quiz submission & hint logging that updates per-concept mastery and
   misconception tags (strictly ``"unknown"`` when unobserved; any automated check is tagged
   ``functional_check_simulation``), driving subsequent explanation scaffolding, counterexamples,
   difficulty, and next practice item.
"""
from __future__ import annotations

import html
import json
import threading
import time
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from smartcourse.agents.base import LLMClient
from smartcourse.contracts.domain_modules import (
    build_bayes_module,
    build_gradient_descent_module,
    build_knapsack_module,
    build_matmul_module,
    build_mp_neuron_module,
)
from smartcourse.contracts.dual_graph import DualGraphKernel
from smartcourse.contracts.math_semantics import build_semantic_math_report
from smartcourse.contracts.projector import build_default_quiz
from smartcourse.contracts.state_history import parse_composite_interventions


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _domain_to_module(domain: str):
    if domain == "linear_algebra":
        return build_matmul_module()
    if domain == "neural_networks_optimization":
        return build_gradient_descent_module()
    if domain == "probability_statistics":
        return build_bayes_module()
    if domain == "algorithms_dp":
        return build_knapsack_module()
    return build_mp_neuron_module()


class InteractiveCourseState:
    """Thread-safe classroom session state with strict observation-driven mastery tracking."""

    def __init__(
        self,
        *,
        session_dir: Path | str,
        course_title: str = "交互式课程演示",
        domain: str = "linear_algebra",
        slides: list[dict[str, Any]] | None = None,
        live_llm_url: str | None = None,
        live_tts_available: bool = False,
        log_dir: Path | str | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self.session_dir = Path(session_dir)
        self.log_dir = Path(log_dir) if log_dir else (self.session_dir / "interactive_logs")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.interaction_log_path = self.log_dir / "interaction_log.jsonl"

        self.course_title = course_title
        self.domain = domain
        self.module = _domain_to_module(domain)
        self.kernel = DualGraphKernel(self.module)
        self.init_diff = self.kernel.initialize()
        self.current_theta = dict(self.init_diff.theta_after)
        self.current_d = dict(self.init_diff.derived_d)
        self.current_r = dict(self.init_diff.regimes_r)

        self.slides = slides or self._load_slides_from_session()
        if not self.slides:
            self.slides = [
                {
                    "slide_num": 1,
                    "title": f"{course_title} · 概览",
                    "concept_id": f"{domain}:overview",
                    "beats": [
                        {"beat_id": "b1", "subtitle_text": f"欢迎进入《{course_title}》，先明确本节核心问题。"},
                        {"beat_id": "b2", "subtitle_text": "结合公式与参数观察输出结果随条件变化的规律。"},
                    ],
                },
                {
                    "slide_num": 2,
                    "title": f"{course_title} · 核心机制",
                    "concept_id": f"{domain}:core_mechanism",
                    "beats": [
                        {"beat_id": "b1", "subtitle_text": "逐步展开核心公式与关键变量之间的依赖关系。"},
                        {"beat_id": "b2", "subtitle_text": "通过修改参数验证状态是否发生定性翻转。"},
                    ],
                },
                {
                    "slide_num": 3,
                    "title": f"{course_title} · 临界分析与练习",
                    "concept_id": f"{domain}:critical_regime",
                    "beats": [
                        {"beat_id": "b1", "subtitle_text": "对比不同参数区间下的输出差异与常见误解。"},
                        {"beat_id": "b2", "subtitle_text": "完成随堂小测，系统将依据作答情况调整后续讲解。"},
                    ],
                },
            ]

        self.cur_slide_idx = 0
        self.cur_beat_idx = 0
        self.saved_resume_cursor: dict[str, int] = {"slide_idx": 0, "beat_idx": 0}
        self.in_exploration_mode = False

        # Service availability (NEVER fabricate live LLM/TTS responses when offline!)
        self.live_llm_url = live_llm_url
        self.live_tts_available = bool(live_tts_available)
        self.llm = LLMClient(base_url=live_llm_url) if live_llm_url else LLMClient(enabled=False)

        # Per-concept mastery strictly starts as UNKNOWN until a real student actively submits a response!
        self.concept_mastery: dict[str, dict[str, Any]] = {}
        for sl in self.slides:
            cid = str(sl.get("concept_id") or f"{domain}:slide_{sl.get('slide_num', 1)}")
            self.concept_mastery[cid] = {
                "concept_id": cid,
                "status": "unknown",
                "mastery_score": None,
                "attempts": 0,
                "correct_count": 0,
                "hints_used": 0,
                "misconceptions": [],
                "observation_source": "unobserved_no_student_response",
                "recommended_difficulty": "intermediate",
                "recommended_scaffolding": "standard",
                "recommended_counterexample": None,
            }
        self.default_observation_source = "real_student_submission"
        self.active_quiz = build_default_quiz(self.module, self.current_d, self.current_r, math_level="intermediate")

    def _load_slides_from_session(self) -> list[dict[str, Any]]:
        cc_p = self.session_dir / "compiled_course.json"
        if not cc_p.is_file():
            return []
        try:
            cc = json.loads(cc_p.read_text(encoding="utf-8"))
            self.course_title = str(cc.get("course_title") or self.course_title)
            out: list[dict[str, Any]] = []
            for sl in cc.get("slides") or []:
                sn = int(sl.get("slide_num", len(out) + 1))
                title = str(sl.get("title") or f"第 {sn} 页")
                btexts = list(sl.get("body_texts") or []) or [title]
                beats = [
                    {"beat_id": f"b{i + 1}", "subtitle_text": str(bt)[:120]}
                    for i, bt in enumerate(btexts[:4])
                ]
                out.append(
                    {
                        "slide_num": sn,
                        "title": title,
                        "concept_id": f"{self.domain}:slide_{sn:02d}",
                        "beats": beats,
                    }
                )
            return out
        except Exception:
            return []

    def _log_event(self, event_type: str, payload: dict[str, Any], elapsed_ms: float = 0.0) -> None:
        rec = {
            "timestamp_utc": _utc_now(),
            "event_type": event_type,
            "elapsed_ms": round(float(elapsed_ms), 3),
            "slide_idx": self.cur_slide_idx,
            "beat_idx": self.cur_beat_idx,
            "payload": payload,
        }
        with self.interaction_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _current_concept_id(self) -> str:
        sl = self.slides[self.cur_slide_idx]
        return str(sl.get("concept_id") or f"{self.domain}:slide_{sl.get('slide_num', 1)}")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            sl = self.slides[self.cur_slide_idx]
            beats = sl.get("beats") or [{"beat_id": "b1", "subtitle_text": sl.get("title", "")}]
            b_idx = min(self.cur_beat_idx, len(beats) - 1)
            cid = self._current_concept_id()
            return {
                "course_title": self.course_title,
                "domain": self.domain,
                "slide_idx": self.cur_slide_idx,
                "total_slides": len(self.slides),
                "beat_idx": b_idx,
                "total_beats": len(beats),
                "current_slide": sl,
                "current_beat": beats[b_idx],
                "saved_resume_cursor": dict(self.saved_resume_cursor),
                "in_exploration_mode": self.in_exploration_mode,
                "params_schema": self.module.params_schema,
                "theta": dict(self.current_theta),
                "derived_d": dict(self.current_d),
                "regimes_r": dict(self.current_r),
                "concept_mastery": self.concept_mastery,
                "active_concept": self.concept_mastery.get(cid),
                "active_quiz": self.active_quiz,
                "service_status": {
                    "compute_kernel_online": True,
                    "live_llm_online": bool(self.llm.enabled),
                    "live_tts_online": bool(self.live_tts_available),
                },
            }

    def step_playback(self, action: str, target_slide: int | None = None) -> dict[str, Any]:
        t0 = time.perf_counter()
        with self._lock:
            if action == "next_beat":
                beats = self.slides[self.cur_slide_idx].get("beats") or []
                if self.cur_beat_idx + 1 < len(beats):
                    self.cur_beat_idx += 1
                elif self.cur_slide_idx + 1 < len(self.slides):
                    self.cur_slide_idx += 1
                    self.cur_beat_idx = 0
            elif action == "prev_beat":
                if self.cur_beat_idx > 0:
                    self.cur_beat_idx -= 1
                elif self.cur_slide_idx > 0:
                    self.cur_slide_idx -= 1
                    prev_b = self.slides[self.cur_slide_idx].get("beats") or []
                    self.cur_beat_idx = max(0, len(prev_b) - 1)
            elif action == "goto_slide" and target_slide is not None:
                self.cur_slide_idx = max(0, min(len(self.slides) - 1, int(target_slide)))
                self.cur_beat_idx = 0
            if not self.in_exploration_mode:
                self.saved_resume_cursor = {"slide_idx": self.cur_slide_idx, "beat_idx": self.cur_beat_idx}
            self._log_event("playback", {"action": action, "target_slide": target_slide}, (time.perf_counter() - t0) * 1000.0)
        return self.snapshot()

    def apply_parameter_edit(self, patch: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        with self._lock:
            if not self.in_exploration_mode:
                self.saved_resume_cursor = {"slide_idx": self.cur_slide_idx, "beat_idx": self.cur_beat_idx}
                self.in_exploration_mode = True
            prev_theta = dict(self.current_theta)
            prev_d = dict(self.current_d)
            prev_r = dict(self.current_r)
            diff = self.kernel.apply_patch(patch)
            self.current_theta = dict(diff.theta_after)
            self.current_d = dict(diff.derived_d)
            self.current_r = dict(diff.regimes_r)
            sem = build_semantic_math_report(
                question=f"修改参数 {patch}",
                domain=self.domain,
                theta_before=prev_theta,
                theta_after=self.current_theta,
                derived_before=prev_d,
                derived_after=self.current_d,
                regimes_before=prev_r,
                regimes_after=self.current_r,
            )
            cid = self._current_concept_id()
            diff_lvl = str((self.concept_mastery.get(cid) or {}).get("recommended_difficulty", "intermediate"))
            self.active_quiz = build_default_quiz(self.module, self.current_d, self.current_r, math_level=diff_lvl)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self._log_event("parameter_edit", {"patch": patch, "delta_d_keys": diff.delta_d_keys, "delta_r_keys": diff.delta_r_keys}, elapsed_ms)
        snap = self.snapshot()
        snap["last_compute"] = {
            "patch": patch,
            "delta_d_keys": diff.delta_d_keys,
            "delta_r_keys": diff.delta_r_keys,
            "semantic_report": sem.to_dict(),
            "compute_ms": round(elapsed_ms, 3),
        }
        return snap

    def submit_free_text_question(self, question: str) -> tuple[int, dict[str, Any]]:
        t0 = time.perf_counter()
        q = str(question or "").strip()
        if not q:
            return int(HTTPStatus.BAD_REQUEST), {"ok": False, "error": "问题内容不能为空"}
        with self._lock:
            if not self.in_exploration_mode:
                self.saved_resume_cursor = {"slide_idx": self.cur_slide_idx, "beat_idx": self.cur_beat_idx}
                self.in_exploration_mode = True
            parsed_ops = parse_composite_interventions(q, self.current_theta, self.module.params_schema)
            # STRICT BLOCK: If live approved LLM is offline, explicitly refuse free-text answer generation (NO fake reply!)
            if not self.llm.enabled:
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                self._log_event("free_text_question_blocked", {"question": q, "parsed_ops": parsed_ops, "reason": "approved_live_llm_offline"}, elapsed_ms)
                return int(HTTPStatus.SERVICE_UNAVAILABLE), {
                    "ok": False,
                    "blocked": True,
                    "reason": "approved_live_llm_offline",
                    "message": "已批准的实时 Qwen4 模型服务当前未在线，已明确阻止自由文本追问生成（禁止用模板或伪造回复替代）。",
                    "parsed_interventions": parsed_ops,
                    "service_status": {"compute_kernel_online": True, "live_llm_online": False, "live_tts_online": self.live_tts_available},
                }
            # When approved live LLM IS online, run real Python compute first, then live Qwen4 grounded answer
            prev_theta, prev_d, prev_r = dict(self.current_theta), dict(self.current_d), dict(self.current_r)
            if parsed_ops and isinstance(parsed_ops[0], dict):
                diff = self.kernel.apply_patch(parsed_ops[0])
                self.current_theta, self.current_d, self.current_r = dict(diff.theta_after), dict(diff.derived_d), dict(diff.regimes_r)
            sem = build_semantic_math_report(
                question=q, domain=self.domain,
                theta_before=prev_theta, theta_after=self.current_theta,
                derived_before=prev_d, derived_after=self.current_d,
                regimes_before=prev_r, regimes_after=self.current_r,
            )
            try:
                ans, _ = self.llm.chat(
                    "你是高校授课教师，必须严格依据提供的 Python 实算结果回答学生提问，禁止自行心算。",
                    f"学生提问：{q}\n实算状态：{json.dumps(self.current_d, ensure_ascii=False)}\n语义核查：{json.dumps(sem.to_dict(), ensure_ascii=False)}",
                    temperature=0.2,
                    max_tokens=400,
                )
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                self._log_event("free_text_question_error", {"question": q, "error": str(exc)}, elapsed_ms)
                return int(HTTPStatus.SERVICE_UNAVAILABLE), {
                    "ok": False,
                    "blocked": True,
                    "reason": "live_llm_request_failed",
                    "message": f"已批准的 Qwen4 服务调用失败，已阻止回答生成：{exc}",
                }
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self._log_event("free_text_question_answered", {"question": q, "parsed_ops": parsed_ops}, elapsed_ms)
        snap = self.snapshot()
        snap["answer"] = {"ok": True, "text": ans, "parsed_interventions": parsed_ops, "semantic_report": sem.to_dict()}
        return int(HTTPStatus.OK), snap

    def request_hint(self, concept_id: str | None = None) -> dict[str, Any]:
        t0 = time.perf_counter()
        with self._lock:
            cid = concept_id or self._current_concept_id()
            entry = self.concept_mastery.setdefault(
                cid,
                {
                    "concept_id": cid, "status": "unknown", "mastery_score": None,
                    "attempts": 0, "correct_count": 0, "hints_used": 0,
                    "misconceptions": [], "observation_source": "unobserved_no_student_response",
                    "recommended_difficulty": "intermediate", "recommended_scaffolding": "standard",
                    "recommended_counterexample": None,
                },
            )
            entry["hints_used"] = int(entry.get("hints_used", 0)) + 1
            hint_text = f"提示：先对照当前计算快照中的关键数值 {json.dumps({k: v for k, v in list(self.current_d.items())[:3]}, ensure_ascii=False)}，再检验判定条件。"
            self._log_event("hint_requested", {"concept_id": cid, "hints_used": entry["hints_used"]}, (time.perf_counter() - t0) * 1000.0)
        snap = self.snapshot()
        snap["hint_text"] = hint_text
        return snap

    def submit_quiz_answer(
        self,
        *,
        quiz_idx: int,
        selected_answer: str,
        concept_id: str | None = None,
        observation_source: str = "real_student_submission",
    ) -> tuple[int, dict[str, Any]]:
        """Update per-concept mastery & misconceptions ONLY from active submitted response & hint count."""
        t0 = time.perf_counter()
        if observation_source not in ("real_student_submission", "functional_check_simulation"):
            observation_source = "real_student_submission"
        with self._lock:
            if not (0 <= int(quiz_idx) < len(self.active_quiz)):
                return int(HTTPStatus.BAD_REQUEST), {"ok": False, "error": "无效的题目索引"}
            q_item = self.active_quiz[int(quiz_idx)]
            gt = str(q_item.get("ground_truth_answer", "")).strip()
            ans = str(selected_answer or "").strip()
            is_correct = (ans == gt)

            cid = concept_id or self._current_concept_id()
            entry = self.concept_mastery[cid]
            entry["attempts"] = int(entry.get("attempts", 0)) + 1
            if is_correct:
                entry["correct_count"] = int(entry.get("correct_count", 0)) + 1
            hints_n = int(entry.get("hints_used", 0))

            # Explicit transparent mastery update from active submission + hint penalty (never guessing when attempts == 0!)
            prior_m = 0.50 if entry["mastery_score"] is None else float(entry["mastery_score"])
            if is_correct:
                gain = max(0.08, 0.22 - 0.05 * min(hints_n, 2))
                new_m = round(min(0.98, prior_m + gain), 3)
            else:
                drop = 0.18 + 0.04 * min(hints_n, 2)
                new_m = round(max(0.05, prior_m - drop), 3)
                misc_tag = f"misconception:{q_item.get('category', 'concept')}:answered_{ans}_expected_{gt}"
                if misc_tag not in entry["misconceptions"]:
                    entry["misconceptions"].append(misc_tag)

            entry["mastery_score"] = new_m
            entry["status"] = "mastered" if new_m >= 0.78 else ("developing" if new_m >= 0.45 else "needs_remediation")
            entry["observation_source"] = observation_source

            # Adapt next explanation scaffolding, counterexample, difficulty & practice item directly from updated mastery!
            if new_m < 0.45:
                entry["recommended_difficulty"] = "novice"
                entry["recommended_scaffolding"] = "step_by_step_with_counterexample"
                cf = self.kernel.search_minimal_counterexample()
                entry["recommended_counterexample"] = (
                    {"delta_theta": cf.delta_theta, "flipped_predicates": cf.flipped_predicates}
                    if cf.found else None
                )
            elif new_m >= 0.78:
                entry["recommended_difficulty"] = "advanced"
                entry["recommended_scaffolding"] = "concise_transfer_challenge"
                entry["recommended_counterexample"] = None
            else:
                entry["recommended_difficulty"] = "intermediate"
                entry["recommended_scaffolding"] = "standard"
                entry["recommended_counterexample"] = None

            # Regenerate practice items at the newly adapted difficulty level
            self.active_quiz = build_default_quiz(
                self.module, self.current_d, self.current_r, math_level=entry["recommended_difficulty"]
            )
            feedback = (
                f"回答正确（{gt}）。已按本次作答更新掌握度至 {new_m}，下一阶段练习难度调整为 {entry['recommended_difficulty']}。"
                if is_correct
                else f"回答有误（提交 {ans}，实算答案 {gt}）。已记录误解并更新掌握度至 {new_m}，后续将启用分步讲解与临界反例辅助。"
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self._log_event(
                "quiz_submitted",
                {
                    "concept_id": cid,
                    "quiz_idx": quiz_idx,
                    "selected_answer": ans,
                    "ground_truth": gt,
                    "is_correct": is_correct,
                    "hints_used": hints_n,
                    "updated_mastery": new_m,
                    "observation_source": observation_source,
                },
                elapsed_ms,
            )
        snap = self.snapshot()
        snap["quiz_feedback"] = {
            "is_correct": is_correct,
            "ground_truth": gt,
            "feedback_text": feedback,
            "updated_concept": snap["concept_mastery"][cid],
        }
        return int(HTTPStatus.OK), snap

    def resume_lecture(self) -> dict[str, Any]:
        t0 = time.perf_counter()
        with self._lock:
            self.cur_slide_idx = int(self.saved_resume_cursor.get("slide_idx", 0))
            self.cur_beat_idx = int(self.saved_resume_cursor.get("beat_idx", 0))
            self.in_exploration_mode = False
            self._log_event("resume_lecture", {"restored_cursor": dict(self.saved_resume_cursor)}, (time.perf_counter() - t0) * 1000.0)
        return self.snapshot()


_INDEX_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8"/>
  <title>SmartCourse 交互式教学课堂</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", sans-serif; margin: 0; background: #F1F5F9; color: #0F172A; }
    header { background: #005BAC; color: #fff; padding: 14px 24px; display: flex; justify-content: space-between; align-items: center; }
    main { max-width: 1220px; margin: 20px auto; display: grid; grid-template-columns: 1.55fr 1fr; gap: 18px; padding: 0 16px; }
    .card { background: #fff; border: 1px solid #CBD5E1; border-radius: 6px; padding: 16px; }
    .row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin: 10px 0; }
    button { background: #005BAC; color: #fff; border: none; padding: 8px 14px; border-radius: 4px; cursor: pointer; font-size: 14px; }
    button.sec { background: #475569; }
    button.warn { background: #B45309; }
    .subtitle-box { background: #1E293B; color: #F8FAFC; padding: 12px 16px; border-radius: 6px; font-size: 16px; margin-top: 12px; }
    .status-pill { padding: 4px 10px; border-radius: 99px; font-size: 12px; background: #E2E8F0; color: #0F172A; }
    .err-banner { background: #FEF2F2; border: 1px solid #DC2626; color: #991B1B; padding: 10px 12px; border-radius: 4px; margin-top: 10px; display: none; }
    .ok-banner { background: #ECFDF5; border: 1px solid #059669; color: #065F46; padding: 10px 12px; border-radius: 4px; margin-top: 10px; display: none; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 8px; }
    th, td { border: 1px solid #CBD5E1; padding: 6px 8px; text-align: left; }
    th { background: #E2E8F0; }
    input[type=text], input[type=number] { padding: 7px 10px; border: 1px solid #94A3B8; border-radius: 4px; font-size: 14px; }
  </style>
</head>
<body>
  <header>
    <div><strong id="courseTitle">SmartCourse 交互式教学课堂</strong></div>
    <div id="serviceBadges" class="row"></div>
  </header>
  <main>
    <section class="card">
      <div class="row">
        <span id="slideBadge" class="status-pill">第 1 页</span>
        <span id="beatBadge" class="status-pill">节拍 1</span>
        <span id="modeBadge" class="status-pill">主课播放</span>
      </div>
      <h2 id="slideTitle">加载中...</h2>
      <div id="subtitleBox" class="subtitle-box"></div>
      <div class="row">
        <button id="btnPrev" class="sec">上一拍</button>
        <button id="btnNext">下一拍</button>
        <button id="btnResume" class="warn">恢复主课位置</button>
      </div>
      <hr/>
      <h3>实时参数计算（Python 确定性内核）</h3>
      <div id="paramControls" class="row"></div>
      <table id="derivedTable"><thead><tr><th>计算量</th><th>实时数值</th></tr></thead><tbody></tbody></table>
    </section>

    <section class="card">
      <h3>自由文本追问</h3>
      <div class="row">
        <input id="questionInput" type="text" placeholder="输入数学追问..." style="flex:1"/>
        <button id="btnAsk">发送追问</button>
      </div>
      <div id="askBanner" class="err-banner"></div>
      <hr/>
      <h3>随堂练习与掌握度追踪</h3>
      <div id="masteryPanel" class="status-pill" style="display:block;border-radius:6px;padding:8px;">掌握度：未知（尚无作答）</div>
      <div id="quizBox" style="margin-top:10px;"></div>
      <div class="row">
        <button id="btnHint" class="sec">查看提示</button>
      </div>
      <div id="hintBanner" class="ok-banner"></div>
      <div id="quizFeedback" class="ok-banner"></div>
    </section>
  </main>
  <script>
    let STATE = null;
    async function api(path, body) {
      const opts = body ? { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) } : {};
      const res = await fetch(path, opts);
      const data = await res.json();
      return { status: res.status, data };
    }
    function renderState(s) {
      STATE = s;
      document.getElementById('courseTitle').textContent = s.course_title;
      document.getElementById('slideBadge').textContent = `第 ${s.slide_idx + 1} / ${s.total_slides} 页`;
      document.getElementById('beatBadge').textContent = `节拍 ${s.beat_idx + 1} / ${s.total_beats}`;
      document.getElementById('modeBadge').textContent = s.in_exploration_mode ? '参数/追问探索中' : '主课播放';
      document.getElementById('slideTitle').textContent = s.current_slide.title;
      document.getElementById('subtitleBox').textContent = s.current_beat.subtitle_text;
      const sv = s.service_status || {};
      document.getElementById('serviceBadges').innerHTML =
        `<span class="status-pill">Python计算: ${sv.compute_kernel_online ? '在线' : '离线'}</span>` +
        `<span class="status-pill">Qwen4模型: ${sv.live_llm_online ? '在线' : '离线(追问阻止)'}</span>`;

      const pc = document.getElementById('paramControls');
      pc.innerHTML = '';
      for (const [k, v] of Object.entries(s.theta || {})) {
        if (typeof v === 'number') {
          const wrap = document.createElement('label');
          wrap.innerHTML = `${k}: <input type="number" step="0.1" id="param_${k}" value="${v}" style="width:78px"/> `;
          const btn = document.createElement('button');
          btn.textContent = `应用 ${k}`;
          btn.id = `apply_${k}`;
          btn.onclick = async () => {
            const val = parseFloat(document.getElementById(`param_${k}`).value);
            const r = await api('/api/compute', { patch: { [k]: val } });
            renderState(r.data);
          };
          wrap.appendChild(btn);
          pc.appendChild(wrap);
        }
      }
      const tb = document.querySelector('#derivedTable tbody');
      tb.innerHTML = Object.entries(s.derived_d || {}).slice(0, 10).map(([k, v]) => `<tr><td>${k}</td><td>${JSON.stringify(v)}</td></tr>`).join('');

      const ac = s.active_concept || {};
      const ceTxt = ac.recommended_counterexample
        ? `｜建议反例参数：${JSON.stringify(ac.recommended_counterexample.delta_theta)}`
        : '';
      document.getElementById('masteryPanel').textContent =
        ac.mastery_score === null || ac.mastery_score === undefined
          ? `知识点 ${ac.concept_id}｜状态：未知（${ac.observation_source}）｜提示次数：${ac.hints_used || 0}`
          : `知识点 ${ac.concept_id}｜状态：${ac.status}｜掌握度：${ac.mastery_score}｜来源：${ac.observation_source}｜建议难度：${ac.recommended_difficulty}｜支架：${ac.recommended_scaffolding}｜误解数：${(ac.misconceptions||[]).length}${ceTxt}`;

      const urlParams = new URLSearchParams(window.location.search);
      const obsSource = urlParams.get('sim') === '1' ? 'functional_check_simulation' : 'real_student_submission';
      const qb = document.getElementById('quizBox');
      qb.innerHTML = '';
      (s.active_quiz || []).slice(0, 1).forEach((q, qi) => {
        const d = document.createElement('div');
        d.innerHTML = `<p><strong>${q.question}</strong></p>`;
        (q.options || []).forEach((opt, oi) => {
          const b = document.createElement('button');
          b.textContent = opt;
          b.id = `quiz_opt_${qi}_${oi}`;
          b.style.marginRight = '8px';
          b.style.marginBottom = '6px';
          b.onclick = async () => {
            const r = await api('/api/quiz/submit', { quiz_idx: qi, selected_answer: opt, observation_source: obsSource });
            renderState(r.data);
            const fb = document.getElementById('quizFeedback');
            fb.style.display = 'block';
            fb.textContent = r.data.quiz_feedback.feedback_text;
          };
          d.appendChild(b);
        });
        qb.appendChild(d);
      });
    }
    document.getElementById('btnNext').onclick = async () => renderState((await api('/api/playback', { action: 'next_beat' })).data);
    document.getElementById('btnPrev').onclick = async () => renderState((await api('/api/playback', { action: 'prev_beat' })).data);
    document.getElementById('btnResume').onclick = async () => renderState((await api('/api/resume', {})).data);
    document.getElementById('btnHint').onclick = async () => {
      const r = await api('/api/hint', {});
      renderState(r.data);
      const hb = document.getElementById('hintBanner');
      hb.style.display = 'block';
      hb.textContent = r.data.hint_text;
    };
    document.getElementById('btnAsk').onclick = async () => {
      const q = document.getElementById('questionInput').value;
      const r = await api('/api/ask', { question: q });
      const ab = document.getElementById('askBanner');
      ab.style.display = 'block';
      if (r.status !== 200 || r.data.blocked) {
        ab.className = 'err-banner';
        ab.textContent = r.data.message || '服务不可用，已阻止。';
      } else {
        ab.className = 'ok-banner';
        ab.textContent = r.data.answer.text;
        renderState(r.data);
      }
    };
    api('/api/state').then(r => renderState(r.data));
  </script>
</body>
</html>
"""


def create_course_server(
    state: InteractiveCourseState,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
) -> ThreadingHTTPServer:
    """Create a live HTTP server serving the interactive classroom UI and grounded API."""

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict[str, Any]:
            ln = int(self.headers.get("Content-Length", "0") or "0")
            if ln <= 0:
                return {}
            return json.loads(self.rfile.read(ln).decode("utf-8"))

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                raw = _INDEX_HTML.encode("utf-8")
                self.send_response(int(HTTPStatus.OK))
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/api/state":
                self._send_json(int(HTTPStatus.OK), state.snapshot())
                return
            self._send_json(int(HTTPStatus.NOT_FOUND), {"ok": False, "error": f"Unknown path {path}"})

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            body = self._read_json()
            if path == "/api/playback":
                self._send_json(int(HTTPStatus.OK), state.step_playback(str(body.get("action", "next_beat")), body.get("target_slide")))
                return
            if path == "/api/compute":
                self._send_json(int(HTTPStatus.OK), state.apply_parameter_edit(dict(body.get("patch") or {})))
                return
            if path == "/api/ask":
                code, res = state.submit_free_text_question(str(body.get("question", "")))
                self._send_json(code, res)
                return
            if path == "/api/hint":
                self._send_json(int(HTTPStatus.OK), state.request_hint(body.get("concept_id")))
                return
            if path == "/api/quiz/submit":
                code, res = state.submit_quiz_answer(
                    quiz_idx=int(body.get("quiz_idx", 0)),
                    selected_answer=str(body.get("selected_answer", "")),
                    concept_id=body.get("concept_id"),
                    observation_source=str(body.get("observation_source", "real_student_submission")),
                )
                self._send_json(code, res)
                return
            if path == "/api/resume":
                self._send_json(int(HTTPStatus.OK), state.resume_lecture())
                return
            self._send_json(int(HTTPStatus.NOT_FOUND), {"ok": False, "error": f"Unknown path {path}"})

    return ThreadingHTTPServer((host, int(port)), _Handler)
