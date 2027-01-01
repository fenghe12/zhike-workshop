"""Multi-Course Deterministic Interactive Sandboxes for ZhiYan Platform.

Supports distinct mathematically exact Python sandboxes per course:
1. `mp_neuron`        -> 《人工智能：原理与应用》第四章 M-P 神经元 (weights w1..w3, threshold θ)
2. `gradient_descent` -> 优化与梯度下降导论 (learning rate η, initial w0, steps T on L(w)=w^2)
3. `activation_fn`    -> 激活函数 Sigmoid 与 ReLU 对比 (input z, LeakyReLU negative slope α)

Also generates matching course-specific quizzes and SCORM 1.2 interactive HTML widgets!
"""
from __future__ import annotations

import math
import re
from typing import Any

from backend.mp_sandbox import (
    DEFAULT_THETA,
    compute_mp_snapshot,
    extract_delta_theta_from_question,
    normalize_theta,
)


def detect_sandbox_type(course_id: str, course_title: str = "") -> str:
    cid = str(course_id or "").lower()
    title = str(course_title or "").lower()
    if cid == "ai_ch04_mp_neuron" or "m-p" in title or "神经元" in title:
        return "mp_neuron"
    if "梯度下降" in title or "最优化" in title or "gradient descent" in title or "opt" in cid:
        return "gradient_descent"
    if "sigmoid" in title or "relu" in title or "激活函数" in title:
        return "activation_fn"
    return "generic_concept"


def default_params_for_sandbox(sandbox_type: str) -> dict[str, Any]:
    if sandbox_type == "gradient_descent":
        return {"learning_rate": 0.25, "w0": 2.0, "steps": 6}
    if sandbox_type == "activation_fn":
        return {"z": 1.2, "alpha": 0.1}
    if sandbox_type == "generic_concept":
        return {"focus_step": 1}
    return dict(DEFAULT_THETA)


def extract_params_for_sandbox(sandbox_type: str, question: str, current_params: dict[str, Any] | None) -> dict[str, Any]:
    q = str(question or "")
    if sandbox_type == "mp_neuron":
        return extract_delta_theta_from_question(q, normalize_theta(current_params))

    if sandbox_type == "gradient_descent":
        cur = dict(default_params_for_sandbox("gradient_descent"))
        if isinstance(current_params, dict):
            for k in ("learning_rate", "w0", "steps"):
                if k in current_params:
                    cur[k] = current_params[k]
        m_lr = re.search(r"(?:学习率|步长|eta|η|lr)[^\-\d]{0,12}(?:降到|调到|改成|设为|到|=|to)?\s*([0-9]+(?:\.[0-9]+)?)", q, re.I)
        if m_lr:
            cur["learning_rate"] = round(max(0.05, min(1.25, float(m_lr.group(1)))), 2)
        m_w0 = re.search(r"(?:初值|w0|起点)[^\-\d]{0,10}(?:调到|改成|设为|=|to)?\s*(-?[0-9]+(?:\.[0-9]+)?)", q, re.I)
        if m_w0:
            cur["w0"] = round(max(-4.0, min(4.0, float(m_w0.group(1)))), 2)
        return cur

    if sandbox_type == "generic_concept":
        cur = dict(default_params_for_sandbox("generic_concept"))
        if isinstance(current_params, dict):
            cur.update(current_params)
        return cur

    # activation_fn
    cur = dict(default_params_for_sandbox("activation_fn"))
    if isinstance(current_params, dict):
        for k in ("z", "alpha"):
            if k in current_params:
                cur[k] = current_params[k]
    m_z = re.search(r"(?:输入|z)[^\-\d]{0,10}(?:调到|改成|设为|为|=|to)?\s*(-?[0-9]+(?:\.[0-9]+)?)", q, re.I)
    if m_z:
        cur["z"] = round(max(-6.0, min(6.0, float(m_z.group(1)))), 2)
    m_a = re.search(r"(?:alpha|α|负斜率)[^\-\d]{0,10}(?:调到|改成|设为|=|to)?\s*([0-9]+(?:\.[0-9]+)?)", q, re.I)
    if m_a:
        cur["alpha"] = round(max(0.0, min(0.3, float(m_a.group(1)))), 2)
    return cur


def compute_course_sandbox(
    sandbox_type: str,
    params: dict[str, Any] | None = None,
    prev_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if sandbox_type == "mp_neuron":
        snap = compute_mp_snapshot(normalize_theta(params), normalize_theta(prev_params) if prev_params else None)
        snap["sandbox_type"] = "mp_neuron"
        return snap

    if sandbox_type == "gradient_descent":
        base = default_params_for_sandbox("gradient_descent")
        if isinstance(params, dict):
            base.update({k: params[k] for k in ("learning_rate", "w0", "steps") if k in params})
        lr = round(max(0.05, min(1.25, float(base["learning_rate"]))), 2)
        w0 = round(max(-4.0, min(4.0, float(base["w0"]))), 2)
        steps = max(1, min(10, int(base["steps"])))
        factor = round(1.0 - 2.0 * lr, 4)
        abs_f = round(abs(factor), 4)
        traj = []
        w = w0
        for t in range(steps + 1):
            loss = round(w * w, 4)
            grad = round(2.0 * w, 4)
            traj.append({"t": t, "w": round(w, 4), "loss": loss, "grad": grad})
            w = w - lr * grad

        if lr < 0.5:
            regime_zh = "单调趋近极小值"
        elif lr == 0.5:
            regime_zh = "一步直达极小值 w*=0"
        elif lr < 1.0:
            regime_zh = "左右震荡但仍趋近 0"
        elif lr == 1.0:
            regime_zh = "等幅周期震荡（不下降）"
        else:
            regime_zh = "步长过大导致梯度发散"

        return {
            "sandbox_type": "gradient_descent",
            "theta": {"learning_rate": lr, "w0": w0, "steps": steps},
            "d": {
                "learning_rate": lr,
                "w0": w0,
                "steps": steps,
                "factor": factor,
                "contraction_factor": abs_f,
                "w_final": traj[-1]["w"],
                "loss_final": traj[-1]["loss"],
                "converges": abs_f < 1.0,
                "regime_zh": regime_zh,
            },
            "trajectory": traj,
            "min_counterexample": {
                "param_label": "学习率 η",
                "new_val": 1.05 if abs_f < 1.0 else 0.25,
                "explanation_zh": (
                    f"当学习率 η 从 {lr} 增大到 1.05 时，|1-2η|=1.1 > 1，参数会从收敛翻转为发散爆炸。"
                    if abs_f < 1.0
                    else f"将学习率 η 从 {lr} 降到 0.25 后，|1-2η|=0.5 < 1，迭代立刻恢复稳定下降至 w*=0。"
                ),
            },
        }

    if sandbox_type == "generic_concept":
        base = default_params_for_sandbox("generic_concept")
        if isinstance(params, dict):
            base.update(params)
        return {
            "sandbox_type": "generic_concept",
            "theta": base,
            "d": {
                "mode_zh": "通用学科概念推演视图（按当前课件页与知识图谱自动适配）",
                "focus_step": int(base.get("focus_step", 1)),
                "course_title": str(base.get("course_title") or ""),
                "slide_context": str(base.get("slide_context") or ""),
            },
            "min_counterexample": {
                "param_label": "边界条件检验",
                "new_val": "边界情形",
                "explanation_zh": "尝试改变本节公式中的关键假设或边界输入，对比推导结果的变化方向。",
            },
        }

    # activation_fn: Sigmoid vs ReLU vs LeakyReLU
    base = default_params_for_sandbox("activation_fn")
    if isinstance(params, dict):
        base.update({k: params[k] for k in ("z", "alpha") if k in params})
    z = round(max(-6.0, min(6.0, float(base["z"]))), 2)
    alpha = round(max(0.0, min(0.3, float(base["alpha"]))), 2)
    sig = round(1.0 / (1.0 + math.exp(-z)), 4)
    sig_g = round(sig * (1.0 - sig), 4)
    relu = round(max(0.0, z), 4)
    relu_g = 1.0 if z > 0 else 0.0
    lrelu = round(z if z >= 0 else alpha * z, 4)
    lrelu_g = 1.0 if z >= 0 else alpha

    if abs(z) >= 4.0:
        status_zh = "Sigmoid 进入梯度饱和区（梯度 < 0.02）"
    elif z < 0:
        status_zh = "ReLU 处于负半轴静息区（Dead ReLU 风险）"
    else:
        status_zh = "正半轴健康激活区（ReLU 导数恒为 1）"

    return {
        "sandbox_type": "activation_fn",
        "theta": {"z": z, "alpha": alpha},
        "d": {
            "z": z,
            "alpha": alpha,
            "sigmoid": sig,
            "sigmoid_grad": sig_g,
            "relu": relu,
            "relu_grad": relu_g,
            "leaky_relu": lrelu,
            "leaky_relu_grad": lrelu_g,
            "status_zh": status_zh,
        },
        "min_counterexample": {
            "param_label": "输入 z",
            "new_val": -2.0 if z >= 0 else 2.0,
            "explanation_zh": (
                "当 z 变为 -2.0 时，ReLU 输出和导数同时归零，而 LeakyReLU 保留斜率 α 避免神经元失活。"
                if z >= 0
                else "当 z 回到 +2.0 时，ReLU 立刻恢复线性导数 1.0，无梯度消失。"
            ),
        },
    }


def build_course_specific_quiz(
    sandbox_type: str,
    snapshot: dict[str, Any],
    concept_id: str,
    lang: str = "zh",
) -> dict[str, Any] | None:
    """Build exact parameter-aligned quizzes for gradient_descent or activation_fn sandboxes."""
    d = snapshot.get("d", {})
    if sandbox_type == "gradient_descent":
        lr = d["learning_rate"]
        abs_f = d["contraction_factor"]
        conv = d["converges"]
        if lang == "en":
            gt = f"Converges (|1-2η|={abs_f} < 1)" if conv else f"Does not converge (|1-2η|={abs_f} >= 1)"
            opts = [
                f"Converges (|1-2η|={abs_f} < 1)" if conv else "Converges to w*=0",
                f"Does not converge (|1-2η|={abs_f} >= 1)" if not conv else "Diverges immediately",
                f"Loss equals learning rate {lr}",
                "Gradient is always zero",
            ]
            return {
                "category": "concept",
                "concept_id": concept_id,
                "question": f"For L(w)=w² with learning rate η={lr}, what is the contraction factor |1-2η|={abs_f} behavior?",
                "options": opts,
                "ground_truth": gt,
                "numeric_refs": [lr, abs_f],
            }
        opt_c = f"稳定趋向极小值 w*=0（因为 |1-2η|={abs_f} < 1）"
        opt_d = f"不会趋向极小值（因为 |1-2η|={abs_f} ≥ 1）"
        gt = opt_c if conv else opt_d
        return {
            "category": "concept",
            "concept_id": concept_id,
            "question": f"【同参数梯度下降诊测】在 L(w)=w² 上取学习率 η={lr}、初值 w₀={d['w0']}，收缩因子 |1-2η|={abs_f}，迭代行为是？",
            "options": [opt_c, opt_d, f"每步固定下降 {lr}（与当前梯度无关）", f"直接输出学习率 {lr}"],
            "ground_truth": gt,
            "numeric_refs": [lr, abs_f],
        }

    if sandbox_type == "activation_fn":
        z = d["z"]
        relu_v = d["relu"]
        relu_g = d["relu_grad"]
        sig_v = d["sigmoid"]
        gt = f"ReLU={relu_v}（导数 {relu_g}），Sigmoid={sig_v}"
        return {
            "category": "concept",
            "concept_id": concept_id,
            "question": f"【同参数激活函数诊测】当前输入 z={z}、LeakyReLU 斜率 α={d['alpha']}，关于 ReLU 与 Sigmoid 的输出及导数，哪项准确？",
            "options": [
                gt,
                f"ReLU={z}（导数恒为 1），Sigmoid={sig_v}",
                f"ReLU 导数最大只有 0.25，Sigmoid 导数恒为 1",
                f"两者输出都必须大于 1",
            ],
            "ground_truth": gt,
            "numeric_refs": [z, relu_v, sig_v],
        }
    return None
