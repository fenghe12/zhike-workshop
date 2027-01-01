"""After-Class Forgetting Curve Scheduler, Personalized Exam Review MP4 Generator,
Class Difficulty Heatmap & Common-Error Micro-Course Generator, and SCORM 1.2 Exporter.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

from backend.course_sandboxes import build_course_specific_quiz, compute_course_sandbox, detect_sandbox_type
from backend.db import DB_PATH, ZHIYAN_ROOT, log_interaction, tx, utc_now_iso
from backend.diagnosis_engine import ERROR_TYPE_META, _real_elapsed_days, build_single_source_quiz, get_learner_states
from backend.gpu_scheduler import GPU_SCHEDULER
from backend.llm_client import generate_llm_course_quiz
from backend.mp_sandbox import DEFAULT_THETA, compute_mp_snapshot

REPO_ROOT = ZHIYAN_ROOT.parent
FILM_VENV_PY = REPO_ROOT / "smartcourse_film_proto" / ".venv" / "bin" / "python"
RENDER_SCRIPT = ZHIYAN_ROOT / "media_pipeline" / "render_ch04_skia.py"
RETENTION_DUE_THRESHOLD = 0.62

FORGETTING_SCHEDULER_STATE_FILE = ZHIYAN_ROOT / "data" / "cache" / "forgetting_scheduler_state.json"
FORGETTING_SCHEDULER_STATUS: dict[str, Any] = {
    "running": False,
    "interval_s": 60,
    "runs_count": 0,
    "last_run_at": None,
    "checked_rows": 0,
    "due_total": 0,
    "due_preview": [],
}


def recompute_all_forgetting_retentions() -> dict[str, Any]:
    """Background scheduled sweep: update retention_score from real wall-clock elapsed days + simulated_days_elapsed."""
    now = utc_now_iso()
    due_preview: list[dict[str, Any]] = []
    checked = 0
    with tx(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT student_id, course_id, concept_id, mastery, simulated_days_elapsed, last_practiced_at FROM learner_states"
        ).fetchall()
        for r in rows:
            checked += 1
            eff_days = float(r["simulated_days_elapsed"]) + _real_elapsed_days(r["last_practiced_at"])
            new_ret = round(float(r["mastery"]) * math.exp(-eff_days / 30.0), 4)
            conn.execute(
                """UPDATE learner_states SET retention_score=?
                   WHERE student_id=? AND course_id=? AND concept_id=?""",
                (new_ret, r["student_id"], r["course_id"], r["concept_id"]),
            )
            if new_ret < RETENTION_DUE_THRESHOLD:
                due_preview.append({
                    "student_id": r["student_id"],
                    "course_id": r["course_id"],
                    "concept_id": r["concept_id"],
                    "retention_score": new_ret,
                    "days_elapsed": round(eff_days, 2),
                })
    FORGETTING_SCHEDULER_STATUS["runs_count"] += 1
    FORGETTING_SCHEDULER_STATUS["last_run_at"] = now
    FORGETTING_SCHEDULER_STATUS["checked_rows"] = checked
    FORGETTING_SCHEDULER_STATUS["due_total"] = len(due_preview)
    FORGETTING_SCHEDULER_STATUS["due_preview"] = due_preview[:12]
    try:
        FORGETTING_SCHEDULER_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        FORGETTING_SCHEDULER_STATE_FILE.write_text(
            json.dumps(FORGETTING_SCHEDULER_STATUS, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass
    return dict(FORGETTING_SCHEDULER_STATUS)


def _get_course_kg(course_id: str) -> dict[str, Any]:
    with tx(DB_PATH) as conn:
        row = conn.execute("SELECT knowledge_graph_json FROM courses WHERE course_id=?", (course_id,)).fetchone()
    return json.loads(row["knowledge_graph_json"]) if row else {"nodes": [], "edges": []}


def _topological_sort_concepts(kg: dict[str, Any], concept_ids: list[str]) -> list[str]:
    nodes = [n["id"] for n in kg.get("nodes", [])]
    edges = kg.get("edges", [])
    subset = set(concept_ids)
    indeg = {c: 0 for c in subset}
    adj: dict[str, list[str]] = {c: [] for c in subset}
    for e in edges:
        u, v = e["from"], e["to"]
        if u in subset and v in subset:
            adj[u].append(v)
            indeg[v] += 1
    q = [c for c in nodes if c in subset and indeg[c] == 0]
    for c in subset:
        if c not in q and indeg[c] == 0:
            q.append(c)
    order: list[str] = []
    while q:
        u = q.pop(0)
        order.append(u)
        for v in adj.get(u, []):
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    for c in concept_ids:
        if c not in order:
            order.append(c)
    return order


def advance_forgetting_curve(student_id: str, course_id: str, delta_days: float) -> dict[str, Any]:
    """Advance simulated days elapsed on learner's concept states to evaluate forgetting-curve triggers."""
    delta_days = max(0.0, min(90.0, float(delta_days)))
    with tx(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT concept_id, mastery, simulated_days_elapsed FROM learner_states WHERE student_id=? AND course_id=?",
            (student_id, course_id),
        ).fetchall()
        for r in rows:
            new_days = float(r["simulated_days_elapsed"]) + delta_days
            new_ret = round(float(r["mastery"]) * math.exp(-new_days / 30.0), 4)
            conn.execute(
                """UPDATE learner_states SET simulated_days_elapsed=?, retention_score=?
                   WHERE student_id=? AND course_id=? AND concept_id=?""",
                (new_days, new_ret, student_id, course_id, r["concept_id"]),
            )
    log_interaction(student_id, course_id, "forgetting_advance_days", payload={"delta_days": delta_days})
    return get_forgetting_review_queue(student_id, course_id)


def get_forgetting_review_queue(student_id: str, course_id: str) -> dict[str, Any]:
    """Compute effective retention = mastery * exp(-days/30) and build course-matched 20-second delayed review tasks."""
    with tx(DB_PATH) as conn:
        crow = conn.execute("SELECT title, knowledge_graph_json FROM courses WHERE course_id=?", (course_id,)).fetchone()
    course_title = crow["title"] if crow else course_id
    kg = json.loads(crow["knowledge_graph_json"]) if (crow and crow["knowledge_graph_json"]) else {"nodes": [], "edges": []}
    sb_type = detect_sandbox_type(course_id, course_title)
    nodes_by_id = {n["id"]: n for n in kg.get("nodes", [])}
    states = get_learner_states(student_id, course_id)

    due_items: list[dict[str, Any]] = []
    all_items: list[dict[str, Any]] = []

    snap_default = compute_mp_snapshot({"weights": [0.6, 0.5, 0.4], "threshold": 0.4, "input_a": [1, 1, 0], "input_b": [0, 1, 0]})

    for idx_c, (cid, st) in enumerate(states.items()):
        node = nodes_by_id.get(cid, {"name": cid, "summary": "", "slide_pages": [1]})
        ret = st["retention_score"]
        is_due = ret < RETENTION_DUE_THRESHOLD
        item = {
            "concept_id": cid,
            "concept_name": node.get("name", cid),
            "summary": node.get("summary", ""),
            "slide_pages": node.get("slide_pages", [1]),
            "mastery": st["mastery"],
            "days_elapsed": round(st["simulated_days_elapsed"], 1),
            "retention_score": ret,
            "due": is_due,
            "misconceptions_count": len(st["misconceptions"]),
        }
        if is_due:
            if sb_type == "mp_neuron":
                concept_thetas = {
                    "bio_neuron": {"weights": [0.6, 0.5, 0.4], "threshold": 1.0, "input_a": [1, 1, 0], "input_b": [0, 1, 0]},
                    "mp_concept": {"weights": [0.6, 0.5, 0.4], "threshold": 0.4, "input_a": [1, 1, 0], "input_b": [0, 1, 0]},
                    "weighted_sum": {"weights": [0.6, -0.6, 0.4], "threshold": 0.4, "input_a": [1, 1, 0], "input_b": [0, 1, 0]},
                    "threshold_step": {"weights": [0.6, 0.5, 0.4], "threshold": 0.5, "input_a": [1, 1, 0], "input_b": [0, 1, 0]},
                    "bio_mapping": {"weights": [0.8, -0.3, 0.5], "threshold": 0.6, "input_a": [1, 1, 0], "input_b": [0, 1, 0]},
                    "mp_and_gate": {"weights": [0.6, 0.6, 0.4], "threshold": 1.0, "input_a": [1, 1, 0], "input_b": [0, 1, 0]},
                }
                theta = st["misconceptions"][-1]["theta"] if st["misconceptions"] else concept_thetas.get(cid, snap_default["theta"])
                snap = compute_mp_snapshot(theta)
                if cid == "bio_neuron":
                    quiz = {
                        "category": "recall",
                        "concept_id": cid,
                        "question": "【延迟复测·生物神经元】在生物神经元中，负责整合所有树突传入电位并在越过阈值时触发动作电位的是哪个结构？",
                        "options": ["细胞体 (Soma)", "树突 (Dendrites)", "轴突髓鞘", "突触间隙"],
                        "ground_truth": "细胞体 (Soma)",
                    }
                elif cid == "bio_mapping":
                    quiz = {
                        "category": "concept",
                        "concept_id": cid,
                        "question": "【延迟复测·模型映射】在 M-P 模型与生物神经元的对应关系中，当某个突触为“抑制性突触”时，其对应的权重 w_i 取值符号应为？",
                        "options": ["负值（拉低加权和，抑制激活）", "正值（提高加权和）", "固定等于 0", "等于阈值 θ"],
                        "ground_truth": "负值（拉低加权和，抑制激活）",
                    }
                else:
                    cat = "transfer" if cid == "mp_and_gate" else ("procedural" if cid == "weighted_sum" else "concept")
                    quiz = build_single_source_quiz(snap, cid, category=cat, lang="zh")
            elif sb_type == "gradient_descent":
                lr_choices = [0.25, 1.1, 0.75, 0.5]
                theta = {"learning_rate": lr_choices[idx_c % len(lr_choices)], "w0": 2.0, "steps": 6}
                snap = compute_course_sandbox("gradient_descent", theta)
                quiz = build_course_specific_quiz("gradient_descent", snap, cid, lang="zh")
                quiz["question"] = f"【延迟复测·{node.get('name', '梯度下降')}】" + quiz["question"].replace("【同参数梯度下降诊测】", "")
            elif sb_type == "activation_fn":
                z_choices = [-2.0, 1.2, 5.0, -0.5]
                theta = {"z": z_choices[idx_c % len(z_choices)], "alpha": 0.1}
                snap = compute_course_sandbox("activation_fn", theta)
                quiz = build_course_specific_quiz("activation_fn", snap, cid, lang="zh")
                quiz["question"] = f"【延迟复测·{node.get('name', '激活函数')}】" + quiz["question"].replace("【同参数激活函数诊测】", "")
            else:
                theta = {"focus_step": idx_c + 1, "course_title": course_title}
                summary_txt = node.get("summary") or node.get("name") or course_title
                quiz = generate_llm_course_quiz(
                    course_title=course_title,
                    slide_context=f"{node.get('name', cid)}：{summary_txt}",
                    question_context=f"针对知识点【{node.get('name', cid)}】出一道20秒延迟复测概念题",
                    concept_id=cid,
                    lang="zh",
                ) or {
                    "category": "recall",
                    "concept_id": cid,
                    "question": f"【延迟复测·{node.get('name', cid)}】关于《{course_title}》中“{node.get('name', cid)}”的核心要点，以下哪项表述准确？",
                    "options": [
                        summary_txt[:48],
                        "该概念与梯度方向、函数关系或模型边界条件完全无关",
                        "所有参数都必须固定设为 0 才能生效",
                        "只需要记住标题，无需推导公式与约束条件",
                    ],
                    "ground_truth": summary_txt[:48],
                }
            item["delayed_quiz"] = {
                "quiz_id": f"fquiz_{cid}_{int(st['simulated_days_elapsed'])}",
                **quiz,
                "theta": theta,
            }
            due_items.append(item)
        all_items.append(item)

    due_items.sort(key=lambda x: x["retention_score"])
    return {
        "student_id": student_id,
        "course_id": course_id,
        "course_title": course_title,
        "sandbox_type": sb_type,
        "threshold": RETENTION_DUE_THRESHOLD,
        "scheduler": dict(FORGETTING_SCHEDULER_STATUS),
        "due_count": len(due_items),
        "due_items": due_items,
        "all_concepts": all_items,
    }


def generate_personalized_exam_review(student_id: str, course_id: str) -> dict[str, Any]:
    """Generate a personalized 1080p24 weak-point exam review MP4 ordered by prerequisite graph + consolidation quiz."""
    t0 = time.perf_counter()
    kg = _get_course_kg(course_id)
    nodes_by_id = {n["id"]: n for n in kg.get("nodes", [])}
    states = get_learner_states(student_id, course_id)

    # Query student's interruption and wrong-quiz counts per concept
    with tx(DB_PATH) as conn:
        q_rows = conn.execute(
            "SELECT concept_id, COUNT(*) AS cnt FROM qa_turns WHERE student_id=? AND course_id=? GROUP BY concept_id",
            (student_id, course_id),
        ).fetchall()
        err_rows = conn.execute(
            "SELECT concept_id, error_type, COUNT(*) AS cnt FROM quiz_records WHERE student_id=? AND course_id=? AND is_correct=0 GROUP BY concept_id, error_type",
            (student_id, course_id),
        ).fetchall()
    qa_cnt = {r["concept_id"]: int(r["cnt"]) for r in q_rows}
    err_by_c: dict[str, list[str]] = {}
    for r in err_rows:
        err_by_c.setdefault(r["concept_id"], []).append(ERROR_TYPE_META.get(r["error_type"], {}).get("name_zh", str(r["error_type"])))

    # Score weakness: lower retention + more interruptions + more errors
    scored = []
    for cid, st in states.items():
        weak_score = (1.0 - st["retention_score"]) * 2.0 + qa_cnt.get(cid, 0) * 0.35 + len(st["misconceptions"]) * 0.45
        scored.append((weak_score, cid))
    scored.sort(reverse=True)
    selected_raw = [cid for _, cid in scored[:4]]
    ordered_cids = _topological_sort_concepts(kg, selected_raw)

    review_id = f"examrev_{student_id}_{uuid.uuid4().hex[:8]}"
    rdir = ZHIYAN_ROOT / "data" / "exam_reviews" / review_id
    audio_dir = rdir / "audio"
    slides_dir = ZHIYAN_ROOT / "data" / "courses" / course_id / "slides"
    vidu_dir = ZHIYAN_ROOT / "data" / "courses" / course_id / "vidu"
    audio_dir.mkdir(parents=True, exist_ok=True)

    # Build personalized storyboard ordered by prerequisite graph
    sb_slides = [
        {
            "page": 1,
            "concept_id": ordered_cids[0] if ordered_cids else "mp_concept",
            "section": "考前专属串讲",
            "template": "hero_cover",
            "teacher_host": True,
            "kicker": f"PERSONALIZED EXAM REVIEW · 学号 {student_id}",
            "headline": "考前个人薄弱点专属串讲微课",
            "subhead": f"按先修知识图谱串讲 {len(ordered_cids)} 个核心薄弱知识点与历史错因",
            "tagline": "一人一版定制串讲：聚焦你的高频提问、错题算例与遗忘临界点",
            "chips": [
                {
                    "title": nodes_by_id.get(cid, {}).get("name", cid)[:14],
                    "desc": f"保持度 {round(states.get(cid, {}).get('retention_score', 0.5)*100)}% · 提问 {qa_cnt.get(cid, 0)} 次",
                }
                for cid in ordered_cids[:3]
            ],
            "beats": [
                {
                    "narration": f"同学你好，这是为你定制的考前个人薄弱点串讲微课。我们按先修依赖顺序，重点攻克你最需要巩固的{len(ordered_cids)}个核心概念。",
                    "subtitle": f"学号 {student_id} 考前专属串讲：按先修图谱依次攻克 {len(ordered_cids)} 个薄弱点",
                }
            ],
        }
    ]

    consolidation_quiz: list[dict[str, Any]] = []
    weak_details = []

    for idx, cid in enumerate(ordered_cids, start=2):
        node = nodes_by_id.get(cid, {"name": cid, "summary": "", "slide_pages": [5]})
        st = states.get(cid, {"mastery": 0.5, "retention_score": 0.5, "misconceptions": []})
        err_names = list(dict.fromkeys(err_by_c.get(cid, []))) or ["遗忘临界点巩固"]
        theta = st["misconceptions"][-1]["theta"] if st["misconceptions"] else {"weights": [0.6, 0.5, 0.4], "threshold": 0.4, "input_a": [1, 1, 0], "input_b": [0, 1, 0]}
        snap = compute_mp_snapshot(theta)
        ce = snap["min_counterexample"]

        ret_pct = round(st["retention_score"] * 100)
        ce_short = f"保持权重不变，将{ce['param_label']}调至 {ce['new_val']} 即可使样本 B 翻转。"
        sb_slides.append({
            "page": idx,
            "concept_id": cid,
            "section": node.get("name", cid)[:12],
            "template": "concept_cards",
            "teacher_host": False,
            "headline": f"薄弱点 {idx - 1}：{node.get('name', cid)}",
            "subhead": f"RETENTION {ret_pct}% · HISTORY ERRORS: {' / '.join(err_names)}",
            "anchor_badge": "个人档案定位",
            "anchor_title": f"当前保持度 {ret_pct}%",
            "anchor_summary": node.get("summary", ""),
            "cards": [
                {"tag": "历史错因", "title": " / ".join(err_names), "desc": f"累计主动追问 {qa_cnt.get(cid, 0)} 次，已从你的错题档案自动提取当时参数 w={theta['weights']}, θ={theta['threshold']}。"},
                {"tag": "精确演算", "title": f"z_A={snap['d']['z_a']}→y_A={snap['d']['y_a']} | z_B={snap['d']['z_b']}→y_B={snap['d']['y_b']}", "desc": f"当前两输入对应【{snap['gate_2d']['kind']}】，新样本 C=[1,0,1] 输出 y_C={snap['transfer_c']['y']}。"},
                {"tag": "防错反例", "title": f"最小翻转：{ce['param_label']} → {ce['new_val']}", "desc": ce_short},
            ],
            "beats": [
                {
                    "narration": f"第{idx - 1}个薄弱点是{node.get('name', cid)}，当前记忆保持度为百分之{ret_pct}。结合你之前的记录，核心要记住：{node.get('summary', '')}。",
                    "subtitle": f"薄弱点 {idx - 1}：{node.get('name', cid)}（保持度 {ret_pct}%）",
                }
            ],
        })

        if cid == "bio_neuron":
            q_item = {
                "category": "recall",
                "concept_id": cid,
                "question": "【考前巩固·生物神经元】在生物神经元中，负责整合树突传入电位并在越过阈值时触发动作电位的是？",
                "options": ["细胞体 (Soma)", "树突 (Dendrites)", "轴突髓鞘", "突触间隙"],
                "ground_truth": "细胞体 (Soma)",
            }
        elif cid == "bio_mapping":
            q_item = {
                "category": "concept",
                "concept_id": cid,
                "question": "【考前巩固·模型映射】在 M-P 模型与生物神经元的对应关系中，“抑制性突触”对应的权重 wᵢ 符号应为？",
                "options": ["负值（拉低加权和，抑制激活）", "正值（提高加权和）", "固定等于 0", "等于阈值 θ"],
                "ground_truth": "负值（拉低加权和，抑制激活）",
            }
        elif cid == "mp_concept":
            q_item = {
                "category": "recall",
                "concept_id": cid,
                "question": "【考前巩固·二元抽象】关于 M-P 神经元的最终输出 y，下列哪项表述准确？",
                "options": [
                    "经阶跃函数判定，严格只能取二元离散值 0 或 1",
                    "可以直接输出连续加权和 z",
                    "当 z 等于阈值 θ 时输出 0",
                    "输出与阈值 θ 无关",
                ],
                "ground_truth": "经阶跃函数判定，严格只能取二元离散值 0 或 1",
            }
        else:
            cat = "transfer" if cid == "mp_and_gate" or idx == len(ordered_cids) + 1 else ("procedural" if cid == "weighted_sum" else "concept")
            q_item = build_single_source_quiz(snap, cid, category=cat, lang="zh")
        consolidation_quiz.append({"item_id": f"cq_{idx-1}", **q_item})
        weak_details.append({
            "concept_id": cid,
            "name": node.get("name", cid),
            "retention_score": st["retention_score"],
            "qa_count": qa_cnt.get(cid, 0),
            "error_types": err_names,
        })

    sb = {
        "course_slug": review_id,
        "course_id": course_id,
        "course_tag": "考前串讲",
        "course_code": f"STU {student_id}",
        "theme_id": "tech_cyan",
        "title": f"考前个人薄弱点串讲微课 ({student_id})",
        "slides": sb_slides,
    }
    sb_path = rdir / "storyboard.json"
    sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")

    # Synthesize bridge & review TTS via low-priority GPU queue (leveraging L4 audio cache)
    for sl in sb_slides:
        pg = int(sl["page"])
        for bi, beat in enumerate(sl["beats"]):
            tts_res = GPU_SCHEDULER.synthesize_tts(
                beat["narration"], speaker="teacher", lang="zh", priority="low",
                course_id=course_id, student_id=student_id, allow_degrade=False,
            )
            shutil.copy2(tts_res["wav_path"], audio_dir / f"s{pg:02d}_b{bi:02d}.wav")

    out_mp4 = rdir / f"{review_id}_1080p24.mp4"
    out_tl = rdir / "render_timeline.json"

    def _render_fn() -> dict[str, Any]:
        env = dict(os.environ)
        env["TMPDIR"] = str(ZHIYAN_ROOT / "tmp")
        subprocess.run(
            [
                str(FILM_VENV_PY), "-u", str(RENDER_SCRIPT),
                "--storyboard", str(sb_path),
                "--audio-dir", str(audio_dir),
                "--slides-dir", str(slides_dir),
                "--vidu-dir", str(vidu_dir),
                "--out-mp4", str(out_mp4),
                "--out-timeline", str(out_tl),
                "--no-bumpers", "--skip-qa-loops",
            ],
            check=True,
            env=env,
        )
        return json.loads(out_tl.read_text(encoding="utf-8"))

    job_id, tl_doc = GPU_SCHEDULER.run_low_priority_job("exam_review_render", _render_fn, course_id=course_id, student_id=student_id)
    video_url = f"/media/exam_reviews/{review_id}/{out_mp4.name}"
    now = utc_now_iso()
    with tx(DB_PATH) as conn:
        conn.execute(
            """INSERT INTO exam_reviews
               (review_id, student_id, course_id, weak_concepts_json, video_url, duration_s, quiz_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (review_id, student_id, course_id, json.dumps(weak_details, ensure_ascii=False), video_url, tl_doc["duration_s"], json.dumps(consolidation_quiz, ensure_ascii=False), now),
        )
    log_interaction(student_id, course_id, "exam_review_generated", payload={"review_id": review_id, "weak_concepts": ordered_cids})
    return {
        "review_id": review_id,
        "student_id": student_id,
        "course_id": course_id,
        "ordered_concepts": weak_details,
        "video_url": video_url,
        "duration_s": tl_doc["duration_s"],
        "consolidation_quiz": consolidation_quiz,
        "job_id": job_id,
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }


def get_class_heatmap(course_id: str) -> dict[str, Any]:
    """Aggregate anonymized class difficulty heatmap by slide page & concept from persistent DB logs."""
    kg = _get_course_kg(course_id)
    nodes_by_id = {n["id"]: n for n in kg.get("nodes", [])}

    with tx(DB_PATH) as conn:
        qa_rows = conn.execute(
            "SELECT slide_page, concept_id, theta_json, anti_cheat_triggered, lang, degraded_lightweight, fast_latency_ms FROM qa_turns WHERE course_id=? AND cancelled=0 AND session_id NOT LIKE 'stress_%'",
            (course_id,),
        ).fetchall()
        quiz_rows = conn.execute(
            "SELECT slide_page, concept_id, is_correct, error_type, remediation_branch, retest_of_quiz_id FROM quiz_records WHERE course_id=? AND answered_at IS NOT NULL",
            (course_id,),
        ).fetchall()
        slider_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM interaction_logs WHERE course_id=? AND event_type='slider_adjust' AND payload_json NOT LIKE '%\"stress_test\"%'",
            (course_id,),
        ).fetchone()["c"]
        active_students = conn.execute(
            "SELECT COUNT(DISTINCT student_id) AS c FROM interaction_logs WHERE course_id=?",
            (course_id,),
        ).fetchone()["c"]
        total_students = conn.execute("SELECT COUNT(*) AS c FROM users WHERE role='student'").fetchone()["c"]
        prev_mcs = conn.execute(
            "SELECT mc_id, top_concepts_json, video_url, duration_s, summary_text, created_at FROM heatmap_microcourses WHERE course_id=? ORDER BY created_at DESC LIMIT 5",
            (course_id,),
        ).fetchall()

    pages_agg: dict[int, dict[str, Any]] = {
        p: {"slide_page": p, "interrupt_count": 0, "quiz_total": 0, "quiz_correct": 0, "error_counts": {}, "param_samples": []}
        for p in range(1, 10)
    }
    concept_agg: dict[str, dict[str, Any]] = {
        n["id"]: {"concept_id": n["id"], "name": n["name"], "interrupts": 0, "errors": 0, "error_types": {}}
        for n in kg.get("nodes", [])
    }
    error_dist = {k: 0 for k in ERROR_TYPE_META}

    latencies = []
    for r in qa_rows:
        pg = int(r["slide_page"])
        cid = r["concept_id"]
        if pg not in pages_agg:
            pages_agg[pg] = {"slide_page": pg, "interrupt_count": 0, "quiz_total": 0, "quiz_correct": 0, "error_counts": {}, "param_samples": []}
        pages_agg[pg]["interrupt_count"] += 1
        try:
            th = json.loads(r["theta_json"] or "{}")
            if th:
                pages_agg[pg]["param_samples"].append({"threshold": th.get("threshold"), "weights": th.get("weights")})
        except Exception:
            pass
        if cid in concept_agg:
            concept_agg[cid]["interrupts"] += 1
        if r["fast_latency_ms"]:
            latencies.append(float(r["fast_latency_ms"]))

    first_try_total = 0
    first_try_pass = 0
    retest_pass = 0
    for r in quiz_rows:
        pg = int(r["slide_page"])
        cid = r["concept_id"]
        ok = int(r["is_correct"] or 0) == 1
        if pg in pages_agg:
            pages_agg[pg]["quiz_total"] += 1
            if ok:
                pages_agg[pg]["quiz_correct"] += 1
        if r["retest_of_quiz_id"] is None:
            first_try_total += 1
            if ok:
                first_try_pass += 1
        else:
            if ok:
                retest_pass += 1
        et = r["error_type"]
        if et and not ok:
            error_dist[et] = error_dist.get(et, 0) + 1
            if pg in pages_agg:
                pages_agg[pg]["error_counts"][et] = pages_agg[pg]["error_counts"].get(et, 0) + 1
            if cid in concept_agg:
                concept_agg[cid]["errors"] += 1
                concept_agg[cid]["error_types"][et] = concept_agg[cid]["error_types"].get(et, 0) + 1

    # Compute heat intensity (0..1) per slide page
    max_heat = max([p["interrupt_count"] + sum(p["error_counts"].values()) * 1.5 for p in pages_agg.values()] + [1.0])
    page_list = []
    for pg in sorted(pages_agg.keys()):
        p = pages_agg[pg]
        raw_h = p["interrupt_count"] + sum(p["error_counts"].values()) * 1.5
        p["heat_score"] = round(raw_h / max_heat, 3)
        p["pass_rate"] = round(p["quiz_correct"] / p["quiz_total"], 3) if p["quiz_total"] else None
        p["param_samples"] = p["param_samples"][-5:]
        page_list.append(p)

    ranked_concepts = sorted(concept_agg.values(), key=lambda x: (x["errors"] * 2 + x["interrupts"]), reverse=True)
    cum_solved = min(first_try_total, first_try_pass + retest_pass)

    return {
        "course_id": course_id,
        "summary_metrics": {
            "student_coverage_rate": round(active_students / max(1, total_students), 3),
            "active_students": active_students,
            "total_qa_turns": len(qa_rows),
            "total_slider_adjusts": slider_cnt,
            "first_try_pass_rate": round(first_try_pass / max(1, first_try_total), 3) if first_try_total else 0.0,
            "cumulative_resolution_rate": round(cum_solved / max(1, first_try_total), 3) if first_try_total else 0.0,
            "avg_fast_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
        },
        "error_distribution": [
            {"error_type": k, "name_zh": ERROR_TYPE_META[k]["name_zh"], "count": error_dist.get(k, 0)}
            for k in ERROR_TYPE_META
        ],
        "by_slide": page_list,
        "by_concept": ranked_concepts,
        "generated_microcourses": [
            {
                "mc_id": m["mc_id"],
                "top_concepts": json.loads(m["top_concepts_json"]),
                "video_url": m["video_url"],
                "duration_s": m["duration_s"],
                "summary_text": m["summary_text"],
                "created_at": m["created_at"],
            }
            for m in prev_mcs
        ],
    }


def generate_heatmap_common_error_microcourse(course_id: str) -> dict[str, Any]:
    """Generate a real 1080p24 class common-misconception review MP4 targeting the top-2 class weak concepts."""
    t0 = time.perf_counter()
    hm = get_class_heatmap(course_id)
    top2 = hm["by_concept"][:2]
    top_err = sorted(hm["error_distribution"], key=lambda x: x["count"], reverse=True)
    main_err_name = top_err[0]["name_zh"] if top_err and top_err[0]["count"] > 0 else "阈值方向与加权和步骤"

    mc_id = f"hm_mc_{uuid.uuid4().hex[:8]}"
    mdir = ZHIYAN_ROOT / "data" / "heatmap_videos" / mc_id
    audio_dir = mdir / "audio"
    slides_dir = ZHIYAN_ROOT / "data" / "courses" / course_id / "slides"
    vidu_dir = ZHIYAN_ROOT / "data" / "courses" / course_id / "vidu"
    audio_dir.mkdir(parents=True, exist_ok=True)

    c1_name = top2[0]["name"] if len(top2) > 0 else "阈值与阶跃激活函数"
    c2_name = top2[1]["name"] if len(top2) > 1 else "加权和与突触权重"

    sb = {
        "course_slug": mc_id,
        "course_id": course_id,
        "course_tag": "课堂讲评",
        "course_code": "CLASS HEATMAP",
        "theme_id": "tech_cyan",
        "title": f"全班共性错题与高频疑难精讲微课",
        "slides": [
            {
                "page": 1,
                "concept_id": top2[0]["concept_id"] if top2 else "threshold_step",
                "section": "共性学情汇总",
                "template": "hero_cover",
                "teacher_host": True,
                "kicker": "CLASS DIFFICULTY HEATMAP · 全班高频疑难反哺课堂",
                "headline": "全班共性错题与高频疑难集中讲评",
                "subhead": f"聚焦 Top-2 难点：{c1_name} 与 {c2_name}（高频错因：{main_err_name}）",
                "tagline": f"基于全班 {hm['summary_metrics']['total_qa_turns']} 轮真实追问与 {hm['summary_metrics']['total_slider_adjusts']} 次滑块探究统计生成",
                "chips": [
                    {"title": f"难点 1：{c1_name[:10]}", "desc": f"打断 {top2[0]['interrupts'] if top2 else 0} 次 · 错题 {top2[0]['errors'] if top2 else 0} 次"},
                    {"title": f"难点 2：{c2_name[:10]}", "desc": f"打断 {top2[1]['interrupts'] if len(top2)>1 else 0} 次 · 错题 {top2[1]['errors'] if len(top2)>1 else 0} 次"},
                    {"title": "讲评策略", "desc": "正反临界算例对照 + 逐项步骤核对"},
                ],
                "beats": [
                    {
                        "narration": f"同学们，汇总全班近期的互动提问和随堂测验数据，大家最容易卡壳的两个地方是{c1_name}和{c2_name}，主要集中在{main_err_name}。",
                        "subtitle": f"班级共性讲评：聚焦 {c1_name} 与 {c2_name}",
                    }
                ],
            },
            {
                "page": 2,
                "concept_id": top2[0]["concept_id"] if top2 else "threshold_step",
                "section": "临界反例精讲",
                "template": "dual_mapping",
                "headline": "全班高频误区正反对照与一次纠偏",
                "subhead": "COMMON MISCONCEPTIONS VS EXACT M-P NEURON RULES",
                "left_header": "常见错误直觉（需警惕）",
                "right_header": "精确数学规律与检验法",
                "rows": [
                    {
                        "left_title": "误把阈值降低当作更难激活",
                        "left_desc": "混淆门槛高低方向，看到 θ 从 1.0 降到 0.4 反而判为输出 0",
                        "right_title": "阈值 θ 是激活门槛，越低越容易激活",
                        "right_desc": "当 z_B=0.5、θ=0.4 时，0.5 ≥ 0.4 立刻翻转为输出 1",
                    },
                    {
                        "left_title": "忽略负权重的抑制拉低作用",
                        "left_desc": "把权重全部按绝对值相加，漏掉抑制性突触的负号",
                        "right_title": "严格按带符号乘积累加 z = Σ wᵢxᵢ",
                        "right_desc": "若 w₂=-0.6，样本 B=[0,1,0] 的加权和直接降为 -0.6，输出回落为 0",
                    },
                    {
                        "left_title": "直接输出加权和 z 忘记阶跃",
                        "left_desc": "在填空或选择中把 0.5 当作神经元最终输出",
                        "right_title": "M-P 最终输出严格二元：y ∈ {0, 1}",
                        "right_desc": "最后一步必须经阶跃函数判定，且临界点 z = θ 归入输出 1",
                    },
                ],
                "beats": [
                    {
                        "narration": "请牢记三条纠偏法则：第一，阈值越低越容易激活；第二，负权重会拉低加权和；第三，M-P 神经元的最终输出永远只能是零或一。",
                        "subtitle": "三大纠偏法则：阈值越低越易激活 · 负权重起抑制作用 · 输出严格为 0 或 1",
                    }
                ],
            },
        ],
    }
    sb_path = mdir / "storyboard.json"
    sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")

    for sl in sb["slides"]:
        pg = int(sl["page"])
        for bi, beat in enumerate(sl["beats"]):
            tts_res = GPU_SCHEDULER.synthesize_tts(
                beat["narration"], speaker="teacher", lang="zh", priority="low", course_id=course_id, allow_degrade=False,
            )
            shutil.copy2(tts_res["wav_path"], audio_dir / f"s{pg:02d}_b{bi:02d}.wav")

    out_mp4 = mdir / f"{mc_id}_1080p24.mp4"
    out_tl = mdir / "render_timeline.json"

    def _render_fn() -> dict[str, Any]:
        env = dict(os.environ)
        env["TMPDIR"] = str(ZHIYAN_ROOT / "tmp")
        subprocess.run(
            [
                str(FILM_VENV_PY), "-u", str(RENDER_SCRIPT),
                "--storyboard", str(sb_path),
                "--audio-dir", str(audio_dir),
                "--slides-dir", str(slides_dir),
                "--vidu-dir", str(vidu_dir),
                "--out-mp4", str(out_mp4),
                "--out-timeline", str(out_tl),
                "--no-bumpers", "--skip-qa-loops",
            ],
            check=True,
            env=env,
        )
        return json.loads(out_tl.read_text(encoding="utf-8"))

    job_id, tl_doc = GPU_SCHEDULER.run_low_priority_job("heatmap_microcourse_render", _render_fn, course_id=course_id)
    video_url = f"/media/heatmap_videos/{mc_id}/{out_mp4.name}"
    summary_text = f"聚焦全班高频难点【{c1_name}】与【{c2_name}】（高频错因：{main_err_name}）"
    now = utc_now_iso()
    with tx(DB_PATH) as conn:
        conn.execute(
            """INSERT INTO heatmap_microcourses
               (mc_id, course_id, top_concepts_json, video_url, duration_s, summary_text, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (mc_id, course_id, json.dumps(top2, ensure_ascii=False), video_url, tl_doc["duration_s"], summary_text, now),
        )
    return {
        "mc_id": mc_id,
        "course_id": course_id,
        "top_concepts": top2,
        "video_url": video_url,
        "duration_s": tl_doc["duration_s"],
        "summary_text": summary_text,
        "job_id": job_id,
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }


def export_scorm_12_package(course_id: str) -> dict[str, Any]:
    """Build a real SCORM 1.2 compliant .zip package (imsmanifest.xml + SCO player + M-P slider + quiz + API bridge)."""
    with tx(DB_PATH) as conn:
        crow = conn.execute("SELECT * FROM courses WHERE course_id=?", (course_id,)).fetchone()
    if crow is None:
        raise ValueError(f"Course not found: {course_id}")

    title = crow["title"]
    out_zip = ZHIYAN_ROOT / "data" / "scorm" / f"SCORM12_{course_id}.zip"
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = out_zip.with_suffix(".building.zip")

    video_path = Path(crow["master_video_path"]) if crow["master_video_path"] else None
    has_video = bool(video_path and video_path.is_file())
    tl_path = Path(crow["timeline_path"]) if crow["timeline_path"] else None

    manifest_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="ZHIYAN_{course_id}" version="1.2"
  xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2"
  xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>1.2</schemaversion>
  </metadata>
  <organizations default="ORG_HIT_ZHIYAN">
    <organization identifier="ORG_HIT_ZHIYAN">
      <title>{title}</title>
      <item identifier="ITEM_01" identifierref="RES_SCO_01" isvisible="true">
        <title>{title} - 交互式微课与随堂测验</title>
        <adlcp:masteryscore>80</adlcp:masteryscore>
      </item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="RES_SCO_01" type="webcontent" adlcp:scormtype="sco" href="index.html">
      <file href="index.html"/>
      <file href="scorm_api.js"/>
      {"<file href='course_master.mp4'/>" if has_video else ""}
      {"<file href='render_timeline.json'/>" if (tl_path and tl_path.is_file()) else ""}
    </resource>
  </resources>
</manifest>
"""

    scorm_api_js = """// Standard SCORM 1.2 RTE API Discovery & Progress Reporter
window.ZhiYanSCORM = (function () {
  var api = null;
  function findAPI(win) {
    var tries = 0;
    while (win && !win.API && win.parent && win.parent !== win && tries < 10) {
      tries++; win = win.parent;
    }
    return win && win.API ? win.API : null;
  }
  return {
    init: function () {
      api = findAPI(window) || (window.opener ? findAPI(window.opener) : null);
      if (api) {
        api.LMSInitialize("");
        var prev = api.LMSGetValue ? api.LMSGetValue("cmi.core.lesson_status") : "";
        if (!prev || prev === "not attempted") {
          api.LMSSetValue("cmi.core.lesson_status", "incomplete");
          api.LMSCommit("");
        }
      }
      return !!api;
    },
    getValue: function (key) {
      return (api && api.LMSGetValue) ? api.LMSGetValue(key) : "";
    },
    getLastError: function () {
      return (api && api.LMSGetLastError) ? api.LMSGetLastError() : "0";
    },
    reportScore: function (score, passed) {
      if (!api) return false;
      api.LMSSetValue("cmi.core.score.min", "0");
      api.LMSSetValue("cmi.core.score.max", "100");
      api.LMSSetValue("cmi.core.score.raw", String(score));
      api.LMSSetValue("cmi.core.lesson_status", passed ? "passed" : "incomplete");
      api.LMSCommit("");
      return true;
    },
    finish: function () { if (api) { api.LMSCommit(""); api.LMSFinish(""); } }
  };
})();
"""

    sb_type = detect_sandbox_type(course_id, title)
    if sb_type == "gradient_descent":
        widget_html = """<div class="card"><h2>交互式梯度下降学习率滑块（L(w)=w²）</h2>
<label>学习率 η: <input id="lr" type="range" min="0.05" max="1.2" step="0.05" value="0.25" oninput="calc()"> <span id="lrv">0.25</span></label>
<label>初始值 w₀: <input id="w0" type="range" min="-4" max="4" step="0.2" value="2.0" oninput="calc()"> <span id="w0v">2.0</span></label>
<p id="out"></p></div>
<div class="card"><h2>随堂测验（回传 SCORM 成绩）</h2>
<p>在 L(w)=w² 上取学习率 η=0.25 时，收缩因子 |1-2η|=0.5，迭代将如何演化？</p>
<button onclick="submitQuiz(1)">稳定趋向极小值 w*=0</button> <button onclick="submitQuiz(0)">步长过大发散爆炸</button>
<p id="qres"></p></div></div>
<script>
function calc(){var lr=+document.getElementById('lr').value,w0=+document.getElementById('w0').value;
document.getElementById('lrv').textContent=lr.toFixed(2);document.getElementById('w0v').textContent=w0.toFixed(1);
var f=Math.abs(1-2*lr).toFixed(2),w6=(w0*Math.pow(1-2*lr,6)).toFixed(4);
document.getElementById('out').textContent='收缩因子 |1-2η|='+f+' | 第6步 w₆='+w6+(+f<1?'（稳定下降）':'（不下降/发散）');}
function submitQuiz(ans){var ok=(ans===1);document.getElementById('qres').textContent=ok?'回答正确！已上报 SCORM 成绩 100 分（passed）。':'回答有误，提示：|1-2×0.25|=0.5 < 1，稳定下降至 w*=0。';ZhiYanSCORM.reportScore(ok?100:0,ok);}
calc();</script>"""
    elif sb_type == "activation_fn":
        widget_html = """<div class="card"><h2>交互式激活函数对比滑块（Sigmoid vs ReLU）</h2>
<label>输入 z: <input id="zv" type="range" min="-6" max="6" step="0.2" value="1.2" oninput="calc()"> <span id="zout">1.2</span></label>
<label>LeakyReLU 斜率 α: <input id="av" type="range" min="0" max="0.3" step="0.02" value="0.1" oninput="calc()"> <span id="aout">0.10</span></label>
<p id="out"></p></div>
<div class="card"><h2>随堂测验（回传 SCORM 成绩）</h2>
<p>深层神经网络隐藏层优先选用 ReLU 的核心数学原因是？</p>
<button onclick="submitQuiz(1)">正区间导数恒为 1，显著缓解梯度消失</button> <button onclick="submitQuiz(0)">输出严格在 (0, 1) 之间</button>
<p id="qres"></p></div></div>
<script>
function calc(){var z=+document.getElementById('zv').value,a=+document.getElementById('av').value;
document.getElementById('zout').textContent=z.toFixed(1);document.getElementById('aout').textContent=a.toFixed(2);
var s=1/(1+Math.exp(-z)),sg=s*(1-s),r=Math.max(0,z),rg=z>0?1:0,lr=z>=0?z:a*z;
document.getElementById('out').textContent='Sigmoid='+s.toFixed(4)+' (导数 '+sg.toFixed(4)+') | ReLU='+r.toFixed(2)+' (导数 '+rg+') | LeakyReLU='+lr.toFixed(2);}
function submitQuiz(ans){var ok=(ans===1);document.getElementById('qres').textContent=ok?'回答正确！已上报 SCORM 成绩 100 分（passed）。':'回答有误，提示：ReLU 正区导数恒为 1，不易饱和。';ZhiYanSCORM.reportScore(ok?100:0,ok);}
calc();</script>"""
    elif sb_type == "generic_concept":
        kg_doc = json.loads(crow["knowledge_graph_json"] or "{}")
        nodes_g = kg_doc.get("nodes", [])
        n0 = nodes_g[0] if nodes_g else {"name": title, "summary": "梳理核心定义、数学推导与边界条件"}
        items_html = "".join(
            f"<li><strong>{n.get('name', '')}</strong>：{n.get('summary', '')}</li>"
            for n in nodes_g[:5]
        ) or f"<li><strong>{title}</strong>：掌握核心公式、推导链条与典型边界</li>"
        widget_html = f"""<div class="card"><h2>本课核心知识点梳理（通用概念视图）</h2>
<ul>{items_html}</ul></div>
<div class="card"><h2>随堂测验（回传 SCORM 成绩）</h2>
<p>关于本课核心概念「{n0.get('name', title)}」，以下哪项总结最准确？</p>
<button onclick="submitQuiz(1)">{str(n0.get('summary') or title)[:48]}</button> <button onclick="submitQuiz(0)">与课程数学原理与边界条件无关</button>
<p id="qres"></p></div></div>
<script>
function submitQuiz(ans){{var ok=(ans===1);document.getElementById('qres').textContent=ok?'回答正确！已上报 SCORM 成绩 100 分（passed）。':'回答有误，请重新对照上方知识要点。';ZhiYanSCORM.reportScore(ok?100:0,ok);}}
</script>"""
    else:
        widget_html = """<div class="card"><h2>交互式 M-P 神经元参数滑块</h2>
<label>阈值 θ: <input id="th" type="range" min="-1" max="2" step="0.1" value="1.0" oninput="calc()"> <span id="thv">1.0</span></label>
<label>权重 w2: <input id="w2" type="range" min="-1.5" max="1.5" step="0.1" value="0.5" oninput="calc()"> <span id="w2v">0.5</span></label>
<p id="out"></p></div>
<div class="card"><h2>随堂测验（回传 SCORM 成绩）</h2>
<p>当 w=[0.6, 0.5, 0.4]、阈值 θ=0.4 时，样本 B=[0, 1, 0]（加权和 z_B=0.5）的输出 y_B 是？</p>
<button onclick="submitQuiz(1)">输出 1（激活）</button> <button onclick="submitQuiz(0)">输出 0（静息）</button>
<p id="qres"></p></div></div>
<script>
function calc(){var th=+document.getElementById('th').value,w2=+document.getElementById('w2').value;
document.getElementById('thv').textContent=th.toFixed(1);document.getElementById('w2v').textContent=w2.toFixed(1);
var za=+(0.6+w2).toFixed(2),zb=+w2.toFixed(2),ya=za>=th?1:0,yb=zb>=th?1:0;
document.getElementById('out').textContent='样本A: z='+za+' -> y='+ya+' | 样本B: z='+zb+' -> y='+yb;}
function submitQuiz(ans){var ok=(ans===1);document.getElementById('qres').textContent=ok?'回答正确！已上报 SCORM 成绩 100 分（passed）。':'回答有误，提示：0.5 >= 0.4，应输出 1。';ZhiYanSCORM.reportScore(ok?100:0,ok);}
calc();</script>"""

    sco_html = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{title} (SCORM 1.2)</title>
<style>
body{{margin:0;font-family:-apple-system,"PingFang SC",sans-serif;background:#071b2d;color:#e2e8f0;padding:24px}}
.wrap{{max-width:1120px;margin:0 auto}}.card{{background:#0d2740;border:1px solid #1e4d70;border-radius:12px;padding:18px;margin-bottom:16px}}
video{{width:100%;border-radius:8px;background:#000}}label{{display:block;margin:8px 0}}
button{{background:#06b6d4;color:#041524;border:0;padding:8px 16px;border-radius:8px;font-weight:700;cursor:pointer}}
</style><script src="scorm_api.js"></script></head>
<body onload="ZhiYanSCORM.init()" onunload="ZhiYanSCORM.finish()"><div class="wrap">
<h1>{title}（SCORM 1.2 标准课件包）</h1>
<div class="card">{"<video controls src='course_master.mp4'></video>" if has_video else "<p>主课视频待生成</p>"}</div>
{widget_html}
</body></html>
"""

    imscp_xsd = """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"
  targetNamespace="http://www.imsproject.org/xsd/imscp_rootv1p1p2"
  xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2"
  elementFormDefault="qualified">
  <xs:element name="manifest"/>
</xs:schema>
"""
    adlcp_xsd = """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"
  targetNamespace="http://www.adlnet.org/xsd/adlcp_rootv1p1p2"
  xmlns="http://www.adlnet.org/xsd/adlcp_rootv1p1p2"
  elementFormDefault="qualified">
  <xs:attribute name="scormtype" type="xs:string"/>
  <xs:element name="masteryscore" type="xs:decimal"/>
</xs:schema>
"""

    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("imsmanifest.xml", manifest_xml)
        zf.writestr("imscp_rootv1p1p2.xsd", imscp_xsd)
        zf.writestr("adlcp_rootv1p2.xsd", adlcp_xsd)
        zf.writestr("scorm_api.js", scorm_api_js)
        zf.writestr("index.html", sco_html)
        if has_video and video_path:
            zf.write(video_path, arcname="course_master.mp4", compress_type=zipfile.ZIP_STORED)
        if tl_path and tl_path.is_file():
            zf.write(tl_path, arcname="render_timeline.json")

    os.replace(tmp_zip, out_zip)
    with zipfile.ZipFile(out_zip, "r") as zf:
        entries = zf.namelist()
    return {
        "course_id": course_id,
        "filename": out_zip.name,
        "download_url": f"/media/scorm/{out_zip.name}",
        "size_bytes": out_zip.stat().st_size,
        "entries": entries,
        "scorm_version": "1.2",
        "has_video": has_video,
    }
