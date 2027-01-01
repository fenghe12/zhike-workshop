"""Cognitive Error Diagnosis, 5D Learner State, Prerequisite Graph Tracing & Anti-Cheat Engine.

Implements:
- 5D learner state (mastery, attention, engagement, cognitive_load, misconceptions).
- Anti-direct-answer Socratic gate (intercepts shortcut prompts -> asks for slider/prediction first).
- Prerequisite knowledge graph back-tracing on vague questions ("这页没看懂").
- 3-tier adaptive depth selection (foundation / standard / advanced).
- 4 error types -> 4 targeted remediation micro-courses:
    1. recall_failure     (知识点遗忘)   -> 要点回顾 (key_point_recap)
    2. conceptual_gap     (概念混淆)     -> 反例辨析 (counterexample_contrast)
    3. procedural_error   (推导步骤错误) -> 分步解析 (step_by_step_walkthrough)
    4. transfer_deficit   (知识迁移不足) -> 变式训练 (variant_transfer_drill)
- Same-parameter single-source quiz generation (guarantees exact numeric alignment with D_t).
"""
from __future__ import annotations

import json
import math
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.db import DB_PATH, tx, utc_now_iso
from backend.mp_sandbox import compute_mp_snapshot, number_to_spoken_zh

ERROR_TYPE_META = {
    "recall_failure": {
        "name_zh": "知识点遗忘",
        "branch_code": "key_point_recap",
        "branch_name_zh": "要点回顾",
        "strategy_zh": "先用前置核心定义与下划线卡片唤起记忆，再做同参数确认题",
    },
    "conceptual_gap": {
        "name_zh": "概念混淆",
        "branch_code": "counterexample_contrast",
        "branch_name_zh": "反例辨析",
        "strategy_zh": "自动搜索最小扰动临界反例，将误判状态与正确状态并排画在同一阶跃曲线对比",
    },
    "procedural_error": {
        "name_zh": "推导步骤错误",
        "branch_code": "step_by_step_walkthrough",
        "branch_name_zh": "分步解析",
        "strategy_zh": "按逐分量乘积与累加顺序拆解每一步数值，定位出错环节并用更简整数复演",
    },
    "transfer_deficit": {
        "name_zh": "知识迁移不足",
        "branch_code": "variant_transfer_drill",
        "branch_name_zh": "变式训练",
        "strategy_zh": "保持 M-P 原理不变，换入新输入向量 C=[1,0,1] 或逻辑门变式引导自主推演",
    },
}


def clamp01(v: float) -> float:
    return round(max(0.0, min(1.0, float(v))), 4)


def detect_language(text: str, explicit_lang: str | None = None) -> str:
    if explicit_lang and explicit_lang in ("zh", "en", "ja", "ko", "de", "fr", "es", "ru"):
        return explicit_lang
    s = str(text or "")
    if re.search(r"[\u3040-\u30ff]", s):
        return "ja"
    if re.search(r"[\uac00-\ud7af]", s):
        return "ko"
    zh_cnt = len(re.findall(r"[\u4e00-\u9fff]", s))
    en_cnt = len(re.findall(r"[A-Za-z]", s))
    if en_cnt >= 12 and zh_cnt == 0:
        return "en"
    return "zh"


def detect_anti_cheat_request(question: str, has_prediction: bool = False) -> bool:
    """Detect when a student tries to get the final answer directly without reasoning."""
    if has_prediction:
        return False
    q = str(question or "").strip()
    patterns = [
        r"直接告诉|直接给答案|别讲过程|不要过程|直接说结果|直接说答案|只要答案|告诉我答案就行|帮我算完给答案",
        r"just tell me the answer|give me the final answer|skip the explanation|don'?t explain",
    ]
    return any(re.search(p, q, re.I) for p in patterns)


def detect_vague_question(question: str) -> bool:
    q = str(question or "").strip()
    if len(q) <= 22 and re.search(r"(没看懂|看不懂|听不懂|不明白|好乱|怎么回事|啥意思|don'?t understand|confused)", q, re.I):
        if not re.search(r"(\d|阈值|权重|w1|w2|w3|XOR|异或|OR|AND|反例)", q, re.I):
            return True
    return False


def choose_depth_tier(mastery: float, cognitive_load: float, question: str) -> str:
    q = str(question or "")
    if re.search(r"(XOR|异或|线性可分|多层|证明|发散|极值|病态|linearly separable)", q, re.I) or (mastery >= 0.78 and cognitive_load < 0.55):
        return "advanced"
    if mastery < 0.52 or cognitive_load >= 0.72:
        return "foundation"
    return "standard"


def _real_elapsed_days(last_practiced_at: str | None) -> float:
    if not last_practiced_at:
        return 0.0
    try:
        dt = datetime.fromisoformat(str(last_practiced_at).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)
    except Exception:
        return 0.0


def get_learner_states(student_id: str, course_id: str) -> dict[str, dict[str, Any]]:
    with tx(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT * FROM learner_states WHERE student_id=? AND course_id=?",
            (student_id, course_id),
        ).fetchall()
        if not rows:
            crow = conn.execute("SELECT knowledge_graph_json FROM courses WHERE course_id=?", (course_id,)).fetchone()
            kg = json.loads(crow["knowledge_graph_json"] or "{}") if crow else {}
            nodes = kg.get("nodes", [])
            if nodes:
                now = utc_now_iso()
                for idx, n in enumerate(nodes):
                    cid = str(n.get("id") or f"{course_id}_c{idx+1}")
                    base_m = round(max(0.42, 0.58 - idx * 0.04), 4)
                    conn.execute(
                        """INSERT OR IGNORE INTO learner_states
                           (student_id, course_id, concept_id, mastery, attention, engagement, cognitive_load,
                            misconceptions_json, last_practiced_at, simulated_days_elapsed, retention_score)
                           VALUES (?, ?, ?, ?, 0.80, 0.72, 0.45, '[]', ?, 0.0, ?)""",
                        (student_id, course_id, cid, base_m, now, base_m),
                    )
                rows = conn.execute(
                    "SELECT * FROM learner_states WHERE student_id=? AND course_id=?",
                    (student_id, course_id),
                ).fetchall()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        eff_days = float(r["simulated_days_elapsed"]) + _real_elapsed_days(r["last_practiced_at"])
        m = float(r["mastery"])
        ret = round(m * math.exp(-eff_days / 30.0), 4)
        out[r["concept_id"]] = {
            "concept_id": r["concept_id"],
            "mastery": m,
            "attention": float(r["attention"]),
            "engagement": float(r["engagement"]),
            "cognitive_load": float(r["cognitive_load"]),
            "misconceptions": json.loads(r["misconceptions_json"] or "[]"),
            "last_practiced_at": r["last_practiced_at"],
            "simulated_days_elapsed": round(eff_days, 2),
            "retention_score": ret,
            "review_count": int(r["review_count"]),
        }
    return out


def find_weakest_prerequisite(
    course_kg: dict[str, Any],
    target_concept_id: str,
    states: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    """Walk upstream edges in prerequisite knowledge graph to find the weakest prerequisite concept."""
    edges = course_kg.get("edges", [])
    nodes_by_id = {n["id"]: n for n in course_kg.get("nodes", [])}
    prereqs: set[str] = set()
    frontier = [target_concept_id]
    while frontier:
        cur = frontier.pop()
        for e in edges:
            if e["to"] == cur and e["from"] not in prereqs:
                prereqs.add(e["from"])
                frontier.append(e["from"])
    if not prereqs:
        return None
    ranked = sorted(prereqs, key=lambda cid: states.get(cid, {}).get("retention_score", 0.5))
    weakest = ranked[0]
    node = nodes_by_id.get(weakest, {"id": weakest, "name": weakest, "summary": ""})
    prereq_checks = {
        "bio_neuron": {
            "question": "在展开当前页之前，先用 10 秒帮我确认前置概念【生物神经元结构】：在生物神经元中，哪一部分负责整合树突传来的电位信号并决定是否激发冲动？",
            "options": ["细胞体 (Soma)", "轴突末梢 (Axon Terminal)"],
            "correct": "细胞体 (Soma)",
        },
        "mp_concept": {
            "question": "在展开当前页之前，先用 10 秒帮我确认前置概念【M-P 神经元二元抽象】：M-P 神经元的最终输出 y 可以取哪些数值？",
            "options": ["只能取二元离散值 0 或 1", "可以直接输出任意连续加权和 z"],
            "correct": "只能取二元离散值 0 或 1",
        },
        "weighted_sum": {
            "question": "在展开当前页之前，先用 10 秒帮我确认前置概念【加权和与突触权重】：当输入 x=[1, 1, 0]、权重 w=[0.6, -0.6, 0.4] 时，加权和 z = w₁x₁ + w₂x₂ + w₃x₃ 等于多少？",
            "options": ["0.0（正负权重恰好抵消）", "1.2（忽略负号直接相加）"],
            "correct": "0.0（正负权重恰好抵消）",
        },
        "threshold_step": {
            "question": "在展开当前页之前，先用 10 秒帮我确认前置概念【阈值与阶跃激活函数】：当加权和 z 刚好等于阈值 θ 时，M-P 神经元的输出是 1 还是 0？",
            "options": ["输出 1（达到阈值即激活）", "输出 0（必须严格大于才激活）"],
            "correct": "输出 1（达到阈值即激活）",
        },
        "bio_mapping": {
            "question": "在展开当前页之前，先用 10 秒帮我确认前置概念【生物与数学模型映射】：生物神经元中的“抑制性突触”在 M-P 模型里对应怎样的权重 wᵢ？",
            "options": ["负权重（拉低加权和，抑制激活）", "正权重（提高加权和）"],
            "correct": "负权重（拉低加权和，抑制激活）",
        },
        "mp_and_gate": {
            "question": "在展开当前页之前，先用 10 秒帮我确认前置概念【M-P 实现逻辑门】：把两输入 M-P 神经元的阈值 θ 调低时，更容易还是更难输出 1？",
            "options": ["更容易激活（门槛变低）", "更难激活（门槛变高）"],
            "correct": "更容易激活（门槛变低）",
        },
    }
    qc = prereq_checks.get(weakest, {
        "question": f"在展开当前页之前，先用 10 秒帮我确认前置概念【{node.get('name', weakest)}】：当加权和 z 刚好等于阈值 θ 时，M-P 神经元的输出是 1 还是 0？",
        "options": ["输出 1（达到阈值即激活）", "输出 0（必须严格大于才激活）"],
        "correct": "输出 1（达到阈值即激活）",
    })
    return {
        "concept_id": weakest,
        "name": node.get("name", weakest),
        "summary": node.get("summary", ""),
        "retention_score": states.get(weakest, {}).get("retention_score", 0.5),
        "quick_check": qc,
    }


def build_single_source_quiz(
    snapshot: dict[str, Any],
    concept_id: str,
    category: str = "concept",
    lang: str = "zh",
) -> dict[str, Any]:
    """Generate an exact same-parameter diagnostic quiz from immutable sandbox snapshot D_t."""
    d = snapshot["d"]
    th = d["threshold"]
    zb = d["z_b"]
    yb = int(d["y_b"])
    za = d["z_a"]
    ya = int(d["y_a"])
    w = snapshot["theta"]["weights"]
    tc = snapshot["transfer_c"]

    if lang == "ja":
        opt1 = f"1（z_B={zb} >= {th} なので発火）" if yb == 1 else "1（発火）"
        opt0 = f"0（z_B={zb} < {th} なので非発火）" if yb == 0 else "0（非発火）"
        optz = f"{zb}（加重和をそのまま出力）"
        optth = f"{th}（しきい値をそのまま出力）"
        gt = opt1 if yb == 1 else opt0
        return {
            "category": "concept",
            "concept_id": concept_id,
            "question": f"【同パラメータ確認クイズ】重み w={w}、しきい値 θ={th} のとき、サンプル B=[0,1,0] の加重和は z_B={zb} です。M-P ニューロンの出力 y_B は？",
            "options": [opt1, opt0, optz, optth],
            "ground_truth": gt,
            "option_error_map": {
                (opt0 if yb == 1 else opt1): "conceptual_gap",
                optz: "recall_failure",
                optth: "procedural_error",
            },
            "numeric_refs": [th, zb, yb],
        }

    if lang == "en":
        return {
            "category": "concept",
            "concept_id": concept_id,
            "question": f"With weights w={w} and threshold θ={th}, sample B=[0,1,0] has weighted sum z_B={zb}. What is its M-P activation output y_B?",
            "options": [
                f"1 (activated since z_B={zb} >= {th})" if yb == 1 else f"1 (activated)",
                f"0 (inactive since z_B={zb} < {th})" if yb == 0 else f"0 (inactive)",
                f"{zb} (output equals raw weighted sum)",
                f"{th} (output equals threshold)",
            ],
            "ground_truth": (f"1 (activated since z_B={zb} >= {th})" if yb == 1 else f"0 (inactive since z_B={zb} < {th})"),
            "option_error_map": {
                (f"0 (inactive)" if yb == 1 else f"1 (activated)"): "conceptual_gap",
                f"{zb} (output equals raw weighted sum)": "recall_failure",
                f"{th} (output equals threshold)": "procedural_error",
            },
            "numeric_refs": [th, zb, yb],
        }

    if category == "transfer":
        gt = f"z_C={tc['z']}, y_C={tc['y']}"
        wrong_y = f"z_C={tc['z']}, y_C={1 - tc['y']}"
        wrong_z = f"z_C={round(tc['z'] + w[1], 4)}, y_C={1 if round(tc['z'] + w[1], 4) >= th else 0}"
        wrong_z2 = f"z_C={round(w[0] + w[1], 4)}, y_C={ya}"
        opts = list(dict.fromkeys([gt, wrong_y, wrong_z, wrong_z2]))
        while len(opts) < 4:
            opts.append(f"z_C={round(tc['z'] + 0.3 * len(opts), 2)}, y_C=0")
        return {
            "category": "transfer",
            "concept_id": concept_id,
            "question": f"【迁移检验】保持当前权重 w={w} 与阈值 θ={th} 不变，换入新样本 C=[1, 0, 1]，加权和 z_C 与输出 y_C 分别是多少？",
            "options": opts[:4],
            "ground_truth": gt,
            "option_error_map": {
                wrong_y: "conceptual_gap",
                wrong_z: "procedural_error",
                wrong_z2: "transfer_deficit",
            },
            "numeric_refs": [th, tc["z"], tc["y"]],
        }

    if category == "procedural":
        gt = f"z_A={za}, y_A={ya}"
        wrong_sum = f"z_A={round(za + w[2], 4)}, y_A={ya}"
        wrong_flip = f"z_A={za}, y_A={1 - ya}"
        wrong_raw = f"z_A={round(w[0] + w[2], 4)}, y_A={1 - ya}"
        return {
            "category": "procedural",
            "concept_id": concept_id,
            "question": f"【步骤验算】当前权重 w={w}、阈值 θ={th}，请逐步计算样本 A={snapshot['theta']['input_a']} 的加权和 z_A 与输出 y_A：",
            "options": [gt, wrong_sum, wrong_flip, wrong_raw],
            "ground_truth": gt,
            "option_error_map": {
                wrong_sum: "procedural_error",
                wrong_flip: "conceptual_gap",
                wrong_raw: "recall_failure",
            },
            "numeric_refs": [th, za, ya],
        }

    # Default: concept + threshold direction check
    opt_1 = "1（达到阈值，激活）"
    opt_0 = "0（未达阈值，静息）"
    opt_z = f"{zb}（直接输出加权和）"
    opt_th = f"{th}（直接输出阈值）"
    gt = opt_1 if yb == 1 else opt_0
    wrong_flip = opt_0 if yb == 1 else opt_1
    return {
        "category": "concept",
        "concept_id": concept_id,
        "question": f"【同参数随堂诊测】当前权重 w={w}、阈值 θ={th}，样本 B={snapshot['theta']['input_b']} 的加权和 z_B={zb}，请问 M-P 神经元的最终输出 y_B 是多少？",
        "options": [opt_1, opt_0, opt_z, opt_th],
        "ground_truth": gt,
        "option_error_map": {
            wrong_flip: "conceptual_gap",
            opt_z: "recall_failure",
            opt_th: "procedural_error",
        },
        "numeric_refs": [th, zb, yb],
    }


def diagnose_quiz_answer(
    quiz_row: dict[str, Any],
    student_answer: str,
    elapsed_ms: int,
    snapshot: dict[str, Any],
    lang: str = "zh",
) -> dict[str, Any]:
    """Classify answer correctness, infer one of 4 cognitive error types, and build targeted remediation."""
    gt = str(quiz_row["ground_truth"]).strip()
    ans = str(student_answer or "").strip()
    is_correct = ans == gt

    if is_correct:
        if lang == "ja":
            return {
                "is_correct": True,
                "error_type": None,
                "error_name_zh": None,
                "remediation_branch": None,
                "remediation": {
                    "title": "確認クイズ合格",
                    "summary": f"正解です（{gt}）。理解度スコアを更新しました。講義の一時停止位置からスムーズに再開できます。",
                    "lead_spoken_ja": "正解です。理解度が上がりました。講義の一時停止位置に戻りましょう。",
                    "spoken_ja": "正解です。理解度が上がりました。講義の一時停止位置からスムーズに続きを視聴できます。",
                    "spoken_zh": "回答完全正确！你的掌握度已经提升，我们可以继续挑战一道变式题，或者直接回到刚才暂停的主课画面。",
                    "can_resume_main": True,
                },
            }
        if lang == "en":
            return {
                "is_correct": True,
                "error_type": None,
                "error_name_zh": None,
                "remediation_branch": None,
                "remediation": {
                    "title": "Diagnostic Quiz Passed",
                    "summary": f"Accurate answer ({gt}). Your mastery score has been updated; you can now return smoothly to the paused lecture.",
                    "lead_spoken_en": "Correct! Your mastery score has been updated. You can try a transfer challenge or return smoothly to the lecture.",
                    "spoken_en": "Correct! Your mastery score has been updated. You can try a transfer challenge or return smoothly to the lecture.",
                    "spoken_zh": "回答完全正确！你的掌握度已经提升，我们可以继续挑战一道变式题，或者直接回到刚才暂停的主课画面。",
                    "can_resume_main": True,
                },
            }
        return {
            "is_correct": True,
            "error_type": None,
            "error_name_zh": None,
            "remediation_branch": None,
            "remediation": {
                "title": "随堂检验通过",
                "summary": f"回答准确（{gt}），当前知识点掌握度已上调，可挑战迁移变式题或直接返回主课暂停处继续听讲。",
                "lead_spoken_zh": "回答完全正确！你的掌握度已经提升，我们可以继续挑战一道变式题，或者直接回到刚才暂停的主课画面。",
                "spoken_zh": "回答完全正确！你的掌握度已经提升，我们可以继续挑战一道变式题，或者直接回到刚才暂停的主课画面。",
                "spoken_en": "Correct! Your mastery score has been updated. You can try a transfer challenge or return smoothly to the lecture.",
                "can_resume_main": True,
            },
        }

    # Determine specific error type among the 4 proposal categories (supports both M-P and non-MP courses!)
    category = quiz_row.get("category", "concept")
    sb_type = snapshot.get("sandbox_type", "mp_neuron")
    if sb_type != "mp_neuron":
        err_type = "conceptual_gap"
        if "学习率" in ans or "直接输出" in ans or "必须大于" in ans:
            err_type = "recall_failure"
        elif "固定下降" in ans or "恒为 1" in ans:
            err_type = "procedural_error"
        elif category == "transfer":
            err_type = "transfer_deficit"
        meta = ERROR_TYPE_META[err_type]
        ce = snapshot.get("min_counterexample", {"explanation_zh": f"对照当前参数与标准答案 {gt} 核对关键边界条件。"})
        remed = {
            "error_type": err_type,
            "error_name_zh": meta["name_zh"],
            "branch_code": meta["branch_code"],
            "branch_name_zh": meta["branch_name_zh"],
            "title": f"{meta['branch_name_zh']}：紧扣当前课程参数纠偏",
            "cards": [
                {"badge": "核心纠正", "text": f"正确答案应为：{gt}。"},
                {"badge": "临界反例", "text": ce.get("explanation_zh", "")},
            ],
            "lead_spoken_zh": f"这里属于{meta['name_zh']}，我们先按{meta['branch_name_zh']}快速核对关键规律。",
            "lead_spoken_en": f"This indicates a {err_type.replace('_', ' ')}. Let us review the core boundary condition.",
            "lead_spoken_ja": "境界条件をもう一度確認して、反例と一緒に整理しましょう。",
            "spoken_zh": f"这里属于{meta['name_zh']}。正确结果是{gt}。{ce.get('explanation_zh', '')}我们再确认一次。",
            "spoken_en": f"The accurate result is {gt}. Check the interactive parameter panel and retry.",
            "spoken_ja": f"正しい結果は {gt} です。左のスライダーとグラフで確認してからもう一度答えましょう。",
            "retest_category": "concept",
            "can_resume_main": False,
        }
        return {
            "is_correct": False,
            "error_type": err_type,
            "error_name_zh": meta["name_zh"],
            "remediation_branch": meta["branch_code"],
            "remediation_branch_zh": meta["branch_name_zh"],
            "remediation": remed,
        }

    d = snapshot["d"]
    w = snapshot["theta"]["weights"]
    th = d["threshold"]
    zb = d["z_b"]
    yb = int(d["y_b"])

    # Match option_error_map if stored, else classify deterministically
    err_type = "conceptual_gap"
    if category == "transfer":
        err_type = "transfer_deficit"
    elif "加权和" in ans or "raw weighted sum" in ans or "加重和をそのまま" in ans or elapsed_ms > 25000:
        err_type = "recall_failure"
    elif category == "procedural" or ("阈值" in ans and str(th) in ans) or "しきい値をそのまま" in ans:
        err_type = "procedural_error"
    elif "0" in ans or "1" in ans:
        # Check if numeric value differs -> procedural, vs binary flip -> conceptual
        if "z_A=" in ans and f"z_A={d['z_a']}" not in ans:
            err_type = "procedural_error"
        elif "z_C=" in ans and f"z_C={snapshot['transfer_c']['z']}" not in ans:
            err_type = "transfer_deficit"
        else:
            err_type = "conceptual_gap"

    meta = ERROR_TYPE_META[err_type]
    ce = snapshot["min_counterexample"]

    if err_type == "recall_failure":
        remediation = {
            "error_type": err_type,
            "error_name_zh": meta["name_zh"],
            "branch_code": meta["branch_code"],
            "branch_name_zh": meta["branch_name_zh"],
            "title": "要点復習：M-P 二値ステップ出力の定義" if lang == "ja" else ("Key Point Recap: M-P Binary Step Definition" if lang == "en" else "要点回顾：M-P 阶跃激活定义速览"),
            "cards": (
                [
                    {"badge": "定義 1", "text": "M-P ニューロンの出力は常に二値 0 または 1 であり、連続的な加重和 z を直接出力しません。"},
                    {"badge": "定義 2", "text": f"判定則：z ≥ θ なら 1（発火）、z < θ なら 0（非発火）。現在 z_B={zb}, θ={th} なので y_B={yb} です。"},
                ] if lang == "ja" else [
                    {"badge": "定义 1", "text": "M-P 神经元永远只输出离散二元值 0 或 1，绝不直接输出连续加权和 z。"},
                    {"badge": "定义 2", "text": f"判定法则：z ≥ θ 输出 1（激活），z < θ 输出 0（静息）。当前 z_B={zb}，θ={th}，所以 y_B={yb}。"},
                ]
            ),
            "lead_spoken_zh": "这里属于知识点遗忘，记住 M-P 输出只能是零或一，先看要点回顾。",
            "lead_spoken_en": "This is a recall gap. Remember an M-P neuron always outputs binary zero or one.",
            "lead_spoken_ja": "定義の確認です。M-P ニューロンの出力は必ず 0 か 1 になります。",
            "spoken_zh": f"这里属于知识点遗忘。记住一条铁律：M-P 神经元的最终输出只能是零或一，不能直接输出加权和。当前样本 B 加权和是{number_to_spoken_zh(zb)}，阈值是{number_to_spoken_zh(th)}，经过阶跃函数判定输出为{'一' if yb == 1 else '零'}。再做一道确认题巩固一下吧。",
            "spoken_en": f"This is a recall gap. An M-P neuron always outputs binary zero or one, never the raw weighted sum. Since z_B is {zb} and threshold theta is {th}, y_B equals {yb}. Try the confirmation quiz below.",
            "spoken_ja": f"M-P ニューロンの出力は必ず 0 か 1 です。現在 z_B={zb}、しきい値 θ={th} なので、出力 y_B は {yb} になります。もう一度確認クイズに挑戦しましょう。",
            "retest_category": "concept",
            "can_resume_main": False,
        }
    elif err_type == "conceptual_gap":
        remediation = {
            "error_type": err_type,
            "error_name_zh": meta["name_zh"],
            "branch_code": meta["branch_code"],
            "branch_name_zh": meta["branch_name_zh"],
            "title": "反例比較：しきい値反転の最小変化" if lang == "ja" else ("Counterexample Contrast: Minimal Threshold Flip" if lang == "en" else "反例辨析：最小扰动临界翻转对比"),
            "counterexample": ce,
            "cards": (
                [
                    {"badge": "ポイント", "text": "しきい値 θ は発火のハードルです。θ が低いほど発火しやすく、負の重みは加重和を下げて発火を抑えます。"},
                    {"badge": "最小反例", "text": f"重みはそのままで {ce['param_label']} を {ce['new_val']} に変えると出力が反転します。"},
                ] if lang == "ja" else [
                    {"badge": "纠偏要点", "text": "阈值 θ 是激活门槛：θ 越低门槛越矮、越容易跨过去输出 1；负权重会拉低加权和，抑制激活。"},
                    {"badge": "最小反例", "text": ce["explanation_zh"]},
                ]
            ),
            "lead_spoken_zh": "这里出现概念混淆，阈值越低越容易激活，请看最小反例对比。",
            "lead_spoken_en": "This is a conceptual gap. A lower threshold makes activation easier. Check the minimal counterexample.",
            "lead_spoken_ja": "概念の混同があります。しきい値が低いほど発火しやすくなります。",
            "spoken_zh": f"这里出现了概念混淆，很容易把阈值方向想反。阈值就像一道门槛，门槛越低越容易跨过去激活。看右侧的最小反例对比：{ce['explanation_zh']}现在我们马上复测一次验证。",
            "spoken_en": f"This is a conceptual gap. Threshold theta is the activation barrier, so lowering theta makes firing easier. With z_B={zb} and theta={th}, output y_B is {yb}. Let us retest immediately.",
            "spoken_ja": f"しきい値 θ は発火のハードルなので、θ が低いほど発火しやすくなります。z_B={zb}、θ={th} のとき出力は {yb} です。もう一度確認しましょう。",
            "retest_category": "concept",
            "can_resume_main": False,
        }
    elif err_type == "procedural_error":
        remediation = {
            "error_type": err_type,
            "error_name_zh": meta["name_zh"],
            "branch_code": meta["branch_code"],
            "branch_name_zh": meta["branch_name_zh"],
            "title": "段階的解説：項ごとの積と和の分解" if lang == "ja" else ("Step-by-Step Walkthrough: Term-by-Term Accumulation" if lang == "en" else "分步解析：逐项相乘与累加拆解"),
            "steps": [
                f"Step 1 (A): {' + '.join(snapshot['steps_a'])} = {d['z_a']}",
                f"Step 2 (B): {' + '.join(snapshot['steps_b'])} = {zb}",
                f"Step 3 (θ={th}): z_A={d['z_a']} → y_A={d['y_a']}; z_B={zb} → y_B={yb}",
            ] if lang in ("en", "ja") else [
                f"第 1 步（样本 A 乘积展开）：{' + '.join(snapshot['steps_a'])} = {d['z_a']}",
                f"第 2 步（样本 B 乘积展开）：{' + '.join(snapshot['steps_b'])} = {zb}",
                f"第 3 步（对照阈值 θ={th}）：z_A={d['z_a']} → y_A={d['y_a']}；z_B={zb} → y_B={yb}",
            ],
            "lead_spoken_zh": "这里属于推导步骤出错，我们按三步逐项乘积累加重新核对。",
            "lead_spoken_en": "This is a procedural error. Let us walk through each weight-input product step by step.",
            "lead_spoken_ja": "計算手順を三つのステップに分けて一緒に確認しましょう。",
            "spoken_zh": f"这一题属于推导步骤出错，我们把乘积拆成三步慢动作核对。每个输入分量都要乘以对应位置的权重，输入为零的那一项乘积直接为零。算下来样本 A 加权和是{number_to_spoken_zh(d['z_a'])}，样本 B 加权和是{number_to_spoken_zh(zb)}。对照步骤再验算一题试试。",
            "spoken_en": f"This is a procedural error. Multiply each input by its matching weight and sum them up: sample A gives z_A={d['z_a']}, and sample B gives z_B={zb}. Check the step breakdown and retry.",
            "spoken_ja": f"計算手順の誤りです。各入力に重みを掛けて足し合わせると、サンプル A は {d['z_a']}、サンプル B は {zb} になります。手順を見て再挑戦しましょう。",
            "retest_category": "procedural",
            "can_resume_main": False,
        }
    else:  # transfer_deficit
        tc = snapshot["transfer_c"]
        remediation = {
            "error_type": err_type,
            "error_name_zh": meta["name_zh"],
            "branch_code": meta["branch_code"],
            "branch_name_zh": meta["branch_name_zh"],
            "title": "応用演習：新入力ベクトル C=[1, 0, 1]" if lang == "ja" else ("Variant Transfer Drill: New Input Vector C=[1, 0, 1]" if lang == "en" else "变式训练：新输入向量 C=[1, 0, 1] 迁移演练"),
            "cards": [
                {"badge": "迁移方法", "text": f"换成新样本 C=[1, 0, 1] 时公式完全不变：只累加输入为 1 的对应权重 w1+w3 = {w[0]} + {w[2]} = {tc['z']}。"},
                {"badge": "阈值判定", "text": f"将 z_C={tc['z']} 与 θ={th} 比较，得到 y_C={tc['y']}（裕度 {tc['margin']}）。"},
            ],
            "lead_spoken_zh": "这里属于知识迁移不足，换入新样本法则不变，先看变式演练。",
            "lead_spoken_en": "This is a transfer deficit. The exact same rule applies to the new input vector C.",
            "lead_spoken_ja": "新しい入力ベクトル C でも計算のルールはまったく同じです。",
            "spoken_zh": f"这里属于知识迁移不足，换了新输入向量时不要慌，法则完全不变。样本 C 的第一和第三位是一，所以只要把 w1 和 w3 相加，得到{number_to_spoken_zh(tc['z'])}，再和阈值{number_to_spoken_zh(th)}对比即可。我们再来做一道变式巩固题。",
            "spoken_en": f"This is a transfer deficit. The same M-P formula applies to new input C=[1,0,1]: sum w1 and w3 to get {tc['z']}, compare with threshold {th}, and get y_C={tc['y']}.",
            "spoken_ja": f"新しい入力 C=[1,0,1] でも同じ式を使います。w1 と w3 を足して {tc['z']}、しきい値 {th} と比べて出力は {tc['y']} です。",
            "retest_category": "transfer",
            "can_resume_main": False,
        }

    return {
        "is_correct": False,
        "error_type": err_type,
        "error_name_zh": meta["name_zh"],
        "remediation_branch": meta["branch_code"],
        "remediation_branch_zh": meta["branch_name_zh"],
        "remediation": remediation,
    }


def update_learner_state_after_quiz(
    student_id: str,
    course_id: str,
    concept_id: str,
    *,
    is_correct: bool,
    elapsed_ms: int,
    error_type: str | None,
    theta: dict[str, Any],
) -> dict[str, Any]:
    now = utc_now_iso()
    with tx(DB_PATH) as conn:
        row = conn.execute(
            "SELECT * FROM learner_states WHERE student_id=? AND course_id=? AND concept_id=?",
            (student_id, course_id, concept_id),
        ).fetchone()
        if row is None:
            m, att, eng, load = 0.48, 0.80, 0.72, 0.42
            miscs: list[dict[str, Any]] = []
            rc = 0
        else:
            m = float(row["mastery"])
            att = float(row["attention"])
            eng = float(row["engagement"])
            load = float(row["cognitive_load"])
            miscs = json.loads(row["misconceptions_json"] or "[]")
            rc = int(row["review_count"])

        if is_correct:
            m = clamp01(m + 0.22 * (1.0 - m) + 0.08)
            load = clamp01(load - 0.10)
            att = clamp01(att + 0.04)
            eng = clamp01(eng + 0.05)
        else:
            m = clamp01(m - 0.08)
            load = clamp01(load + (0.14 if elapsed_ms > 15000 else 0.09))
            eng = clamp01(eng + 0.02)
            if error_type:
                miscs.append({
                    "error_type": error_type,
                    "error_name_zh": ERROR_TYPE_META.get(error_type, {}).get("name_zh", error_type),
                    "theta": theta,
                    "at": now,
                })
                miscs = miscs[-12:]

        # Practicing resets simulated_days_elapsed for this concept to 0 and refreshes retention_score
        conn.execute(
            """INSERT INTO learner_states
               (student_id, course_id, concept_id, mastery, attention, engagement, cognitive_load,
                misconceptions_json, last_practiced_at, simulated_days_elapsed, retention_score, review_count)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?)
               ON CONFLICT(student_id, course_id, concept_id) DO UPDATE SET
                 mastery=excluded.mastery,
                 attention=excluded.attention,
                 engagement=excluded.engagement,
                 cognitive_load=excluded.cognitive_load,
                 misconceptions_json=excluded.misconceptions_json,
                 last_practiced_at=excluded.last_practiced_at,
                 simulated_days_elapsed=0.0,
                 retention_score=excluded.retention_score,
                 review_count=learner_states.review_count + 1""",
            (student_id, course_id, concept_id, m, att, eng, load, json.dumps(miscs, ensure_ascii=False), now, m, rc + 1),
        )
    return {
        "concept_id": concept_id,
        "mastery": m,
        "attention": att,
        "engagement": eng,
        "cognitive_load": load,
        "retention_score": m,
        "misconceptions": miscs,
    }


def compose_teacher_reply(
    question: str,
    snapshot: dict[str, Any],
    depth_tier: str,
    lang: str,
    student_prediction: str | None = None,
) -> tuple[str, str]:
    """Produce (display_text, spoken_text) strictly aligned to single-source sandbox snapshot D_t."""
    d = snapshot["d"]
    sp = snapshot["spoken_zh"]
    w = snapshot["theta"]["weights"]
    th = d["threshold"]
    is_xor = bool(re.search(r"(XOR|异或)", question, re.I))

    if lang == "en":
        if is_xor:
            disp = (
                f"A single M-P neuron computes a linear boundary w₁x₁ + w₂x₂ = θ. "
                f"Because XOR outputs 1 on (1,0) and (0,1) but 0 on (0,0) and (1,1), no single straight line can separate them. "
                f"Right now with w={w} and θ={th}, the 2-input gate acts as {snapshot['gate_2d']['kind']}."
            )
            return disp, disp
        disp = (
            f"Using our exact sandbox with w={w} and threshold θ={th}: "
            f"Sample A gives z_A={d['z_a']}, so output y_A={d['y_a']}. "
            f"Sample B gives z_B={d['z_b']}, so output y_B={d['y_b']} (margin {d['margin_b']}). "
            f"Drag the sliders on the left to observe how lowering θ lowers the activation barrier."
        )
        return disp, disp

    if lang == "ja":
        disp = (
            f"正確な計算結果です。重み w={w}、しきい値 θ={th} のとき、"
            f"サンプル A の加重和は z_A={d['z_a']} で出力 y_A={d['y_a']}、"
            f"サンプル B の加重和は z_B={d['z_b']} で出力 y_B={d['y_b']} となります。"
        )
        return disp, disp

    # Chinese reply tailored to depth_tier + optional prediction comparison + XOR deep insight
    prefix = ""
    if student_prediction:
        pred_1 = "1" in student_prediction or "激活" in student_prediction or "一" in student_prediction or "变大" in student_prediction
        actual_1 = int(d["y_b"]) == 1
        if pred_1 == actual_1:
            prefix = f"你的预测“{student_prediction}”非常准确！"
        else:
            prefix = f"我们先核对一下你刚才的预测“{student_prediction}”：实际演算结果正好相反，这恰恰帮我们抓住了易错点。"

    if is_xor:
        disp = (
            f"{prefix}你这个问题非常有洞察力！单个 M-P 神经元本质上只在二维平面画一条直线 w₁x₁ + w₂x₂ = θ。"
            f"对于异或门 XOR，(0,0) 和 (1,1) 要输出 0，(1,0) 和 (0,1) 要输出 1，对角分布的这两类点无法用任何一条直线分开，"
            f"因此单层 M-P 无法实现 XOR，必须叠加隐藏层构成多层感知机。当前参数 w={w}、θ={th} 对应的两输入逻辑门为【{snapshot['gate_2d']['kind']}】。"
        )
        spoken = (
            f"{prefix}你这个问题非常有洞察力。单个 M-P 神经元本质上只能在平面画一条直线。"
            f"异或门的正负样本呈对角分布，任何一条直线都切不开，所以必须增加隐藏层组成多层感知机。"
            f"当前权重和阈值对应的是{snapshot['gate_2d']['kind']}。"
        )
        return disp, spoken

    if depth_tier == "foundation":
        a_cross = "跨过门槛输出" if int(d["y_a"]) == 1 else "未达门槛输出"
        disp = (
            f"{prefix}我们放慢一步看阈值就像“门槛”：当前权重 w={w}、门槛 θ={th}。"
            f"样本 A 加权和 z_A={d['z_a']}，{a_cross} y_A={d['y_a']}；"
            f"样本 B 加权和 z_B={d['z_b']}，与门槛差值为 {d['margin_b']}，因此输出 y_B={d['y_b']}。"
            f"你可以动手拖一拖左侧滑块，直观感受门槛越低越容易激活。"
        )
        spoken = (
            f"{prefix}我们把阈值想象成一道门槛。当前阈值是{sp['threshold']}。"
            f"样本 A 加权和是{sp['z_a']}，输出为{sp['y_a']}；"
            f"样本 B 加权和是{sp['z_b']}，因此输出为{sp['y_b']}。"
            f"你可以拖动左侧滑块，亲自观察门槛变化带来的翻转。"
        )
    elif depth_tier == "advanced":
        disp = (
            f"{prefix}直接看定量边界与定性翻转：在 w={w}、θ={th} 下，"
            f"z_A={d['z_a']}（裕度 {d['margin_a']} → y_A={d['y_a']}），"
            f"z_B={d['z_b']}（裕度 {d['margin_b']} → y_B={d['y_b']}），两输入等效为【{snapshot['gate_2d']['kind']}】。"
            f"最小翻转反例：{snapshot['min_counterexample']['explanation_zh']}"
        )
        spoken = (
            f"{prefix}直接看定量边界。当前阈值{sp['threshold']}，样本 A 加权和{sp['z_a']}输出{sp['y_a']}，"
            f"样本 B 加权和{sp['z_b']}输出{sp['y_b']}，两输入等效为{snapshot['gate_2d']['kind']}。"
            f"如果需要翻转样本 B，最小改动是调整{snapshot['min_counterexample']['param_label']}。"
        )
    else:
        disp = (
            f"{prefix}经精确程序演算，在权重 w={w}、阈值 θ={th} 条件下："
            f"样本 A 的加权和 z_A={d['z_a']}，输出 y_A={d['y_a']}；"
            f"样本 B 的加权和 z_B={d['z_b']}，输出 y_B={d['y_b']}（裕度 {d['margin_b']}）。"
            f"对应两输入逻辑门表现为【{snapshot['gate_2d']['kind']}】，新样本 C=[1,0,1] 的加权和 z_C={snapshot['transfer_c']['z']}、输出 y_C={snapshot['transfer_c']['y']}。"
        )
        spoken = (
            f"{prefix}精确演算结果已经出来了。当前阈值{sp['threshold']}，"
            f"样本 A 加权和{sp['z_a']}，输出{sp['y_a']}；"
            f"样本 B 加权和{sp['z_b']}，输出{sp['y_b']}。"
            f"请结合左侧的阶跃曲线和真值表高亮，确认一下这个变化规律。"
        )
    return disp, spoken
