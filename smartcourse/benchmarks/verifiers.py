"""Deterministic pure-Python ground-truth verifiers for 5 STEM domains.

Each verifier implements ``compute(theta) -> (derived_d, regimes_r)`` plus
``build_quiz_items(theta, math_level)`` so benchmark evaluations validate
visual, subtitle, audio, and quiz outputs against exact computed values.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import Any, Callable


def _round_value(value: Any, ndigits: int = 4) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        v = float(value)
        if not math.isfinite(v):
            raise ValueError(f"Non-finite numeric value produced: {value}")
        return round(v, ndigits)
    if isinstance(value, list):
        return [_round_value(x, ndigits) for x in value]
    if isinstance(value, dict):
        return {k: _round_value(v, ndigits) for k, v in value.items()}
    return value


def compute_deltas(
    d_prev: dict[str, Any],
    d_curr: dict[str, Any],
    r_prev: dict[str, Any],
    r_curr: dict[str, Any],
    eps: float = 1e-6,
) -> tuple[list[str], list[str]]:
    """Compute numeric delta keys and qualitative regime-flip keys."""
    delta_d: list[str] = []
    for k in sorted(set(d_prev.keys()) | set(d_curr.keys())):
        v0 = d_prev.get(k)
        v1 = d_curr.get(k)
        if isinstance(v0, (int, float)) and isinstance(v1, (int, float)):
            if abs(float(v1) - float(v0)) > eps:
                delta_d.append(k)
        elif v0 != v1:
            delta_d.append(k)

    delta_r = [
        k for k in sorted(set(r_prev.keys()) | set(r_curr.keys()))
        if r_prev.get(k) != r_curr.get(k)
    ]
    return delta_d, delta_r


def deep_merge_theta(theta_base: dict[str, Any], delta_theta: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(theta_base)
    for k, v in delta_theta.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge_theta(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _fmt_num(x: float, ndigits: int = 2) -> str:
    val = round(float(x), ndigits)
    if abs(val - round(val)) < 1e-9:
        return f"{val:.1f}" if ndigits >= 1 else f"{int(round(val))}"
    return f"{val:.{ndigits}f}".rstrip("0").rstrip(".")


def _unique_options(answer: str, candidates: list[str], extra: list[str]) -> list[str]:
    """Keep the answer first/present and fill up to 4 distinct option strings."""
    out: list[str] = [answer]
    for cand in candidates + extra:
        if cand not in out:
            out.append(cand)
        if len(out) == 4:
            break
    return out


@dataclass(frozen=True)
class DomainVerifier:
    verifier_id: str
    domain: str
    compute_fn: Callable[[dict[str, Any]], tuple[dict[str, Any], dict[str, Any]]]
    quiz_fn: Callable[[dict[str, Any], str], list[dict[str, Any]]]
    numeric_keys_fn: Callable[[dict[str, Any]], list[str]]

    def compute(self, theta: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        d_raw, r_raw = self.compute_fn(theta)
        return _round_value(d_raw, 4), dict(r_raw)

    def build_quiz_items(self, theta: dict[str, Any], math_level: str = "intermediate") -> list[dict[str, Any]]:
        return self.quiz_fn(theta, math_level)

    def extract_key_numbers(self, derived_d: dict[str, Any], keys: list[str] | None = None) -> dict[str, float]:
        selected = keys if keys is not None else self.numeric_keys_fn(derived_d)
        out: dict[str, float] = {}
        for k in selected:
            v = derived_d.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out[k] = float(v)
        return out


# ── 1. Neural Networks (M-P Neuron) ───────────────────────────────────────────
def _nn_compute(theta: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    w = [float(x) for x in theta["weights"]]
    x_a = [float(x) for x in theta["input_a"]]
    x_b = [float(x) for x in theta["input_b"]]
    thresh = float(theta["threshold"])

    z_a = sum(wi * xi for wi, xi in zip(w, x_a))
    z_b = sum(wi * xi for wi, xi in zip(w, x_b))
    y_a = 1 if z_a >= thresh else 0
    y_b = 1 if z_b >= thresh else 0
    margin_a = z_a - thresh
    margin_b = z_b - thresh

    all_zero_w = all(abs(wi) < 1e-12 for wi in w)
    has_inhibitory = any(wi < 0.0 for wi in w)

    derived = {
        "w0": w[0],
        "w1": w[1],
        "w2": w[2],
        "threshold": thresh,
        "z_a": z_a,
        "z_b": z_b,
        "y_a": y_a,
        "y_b": y_b,
        "margin_a": margin_a,
        "margin_b": margin_b,
        "sum_weights": sum(w),
    }
    regimes = {
        "a_fires": bool(y_a == 1),
        "b_fires": bool(y_b == 1),
        "both_same": bool(y_a == y_b),
        "degenerate_zero_weights": bool(all_zero_w),
        "has_inhibitory_weight": bool(has_inhibitory),
    }
    return derived, regimes


def _nn_quiz(theta: dict[str, Any], math_level: str) -> list[dict[str, Any]]:
    d, r = _nn_compute(theta)
    th = float(d["threshold"])
    zb = float(d["z_b"])
    za = float(d["z_a"])
    yb = int(d["y_b"])
    ya = int(d["y_a"])
    new_th = round(zb - 0.1, 2)
    next_yb = 1 if zb >= new_th else 0
    transfer_z = round(float(d["w0"]) * 1.0 + float(d["w1"]) * 0.0 + float(d["w2"]) * 1.0, 2)
    transfer_y = 1 if transfer_z >= th else 0

    hint = "（先算加权和再与阈值比较）" if math_level == "novice" else ""
    return [
        {
            "category": "concept",
            "question": f"当前阈值 θ={_fmt_num(th, 2)}，样本 B 的加权和 z_B={_fmt_num(zb, 2)}，其输出 y_B 为多少？{hint}",
            "options": ["0", "1", _fmt_num(zb, 2), _fmt_num(th, 2)],
            "ground_truth_answer": str(yb),
            "target_misconception": "把加权和直接当作二元输出，或忽略阈值符号",
            "numeric_refs": [th, zb, float(yb)],
        },
        {
            "category": "counterfactual_prediction",
            "question": f"若保持权重与输入不变，把阈值从 {_fmt_num(th, 2)} 改为 {_fmt_num(new_th, 2)}，样本 B 输出 y_B 会变成多少？",
            "options": ["1", "0", "0.5", "无法计算"],
            "ground_truth_answer": str(next_yb),
            "target_misconception": "误认为阈值降低会导致输出减小",
            "numeric_refs": [th, new_th, zb, float(next_yb)],
        },
        {
            "category": "transfer",
            "question": f"对于新输入 C=[1,0,1]，在当前权重与阈值 θ={_fmt_num(th, 2)} 下，加权和 z_C 与输出 y_C 分别为多少？",
            "options": _unique_options(
                f"z_C={_fmt_num(transfer_z, 2)}, y_C={transfer_y}",
                [
                    f"z_C={_fmt_num(za, 2)}, y_C={ya}",
                    f"z_C={_fmt_num(transfer_z + th, 2)}, y_C={1 - transfer_y}",
                    f"z_C={_fmt_num(transfer_z, 2)}, y_C={1 - transfer_y}",
                ],
                [
                    f"z_C={_fmt_num(transfer_z + 0.5, 2)}, y_C={transfer_y}",
                    f"z_C={_fmt_num(transfer_z + 1.0, 2)}, y_C={1 - transfer_y}",
                    f"z_C={_fmt_num(transfer_z - 0.5, 2)}, y_C={transfer_y}",
                ],
            ),
            "ground_truth_answer": f"z_C={_fmt_num(transfer_z, 2)}, y_C={transfer_y}",
            "target_misconception": "漏乘某个分量或混淆 >= 与 > 的阶跃判定",
            "numeric_refs": [transfer_z, float(transfer_y), th],
        },
    ]


# ── 2. Optimization (Gradient Descent on Quadratic L(w) = 0.5*a*(w-w*)^2) ─────
def _opt_compute(theta: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    a = float(theta["curvature_a"])
    w_star = float(theta["w_star"])
    w0 = float(theta["w0"])
    lr = float(theta["lr"])
    steps = int(theta["steps"])

    ws = [w0]
    losses = [0.5 * a * (w0 - w_star) ** 2]
    grads = [a * (w0 - w_star)]
    w_curr = w0
    for _ in range(steps):
        g = a * (w_curr - w_star)
        w_curr = w_curr - lr * g
        ws.append(w_curr)
        grads.append(a * (w_curr - w_star))
        losses.append(0.5 * a * (w_curr - w_star) ** 2)

    factor = 1.0 - lr * a
    sign_flips = sum(
        1 for i in range(1, len(ws))
        if (ws[i] - w_star) * (ws[i - 1] - w_star) < 0
    )
    if abs(factor) < 1e-9:
        regime = "exact_one_step"
    elif abs(factor) >= 1.0 + 1e-9:
        regime = "diverging"
    elif factor < 0.0:
        regime = "oscillating_decreasing"
    else:
        regime = "monotone_decreasing"

    derived = {
        "lr": lr,
        "curvature_a": a,
        "w0": w0,
        "w1": ws[1] if len(ws) > 1 else w0,
        "w2": ws[2] if len(ws) > 2 else w0,
        "w3": ws[3] if len(ws) > 3 else w0,
        "w_final": ws[-1],
        "loss0": losses[0],
        "loss_final": losses[-1],
        "grad0": grads[0],
        "contraction_factor": factor,
        "critical_lr": 2.0 / a,
        "trajectory_w": ws,
        "trajectory_loss": losses,
        "sign_flips": sign_flips,
    }
    regimes = {
        "dynamics_mode": regime,
        "is_oscillating": bool(sign_flips > 0),
        "is_diverging": bool(losses[-1] > losses[0] + 1e-9),
        "reached_optimum": bool(abs(ws[-1] - w_star) < 0.05),
    }
    return derived, regimes


def _opt_quiz(theta: dict[str, Any], math_level: str) -> list[dict[str, Any]]:
    d, r = _opt_compute(theta)
    a = float(d["curvature_a"])
    lr = float(d["lr"])
    w0 = float(d["w0"])
    w1 = float(d["w1"])
    crit = float(d["critical_lr"])
    opt_lr = 1.0 / a
    hint = "（梯度为 a·(w-w*)）" if math_level == "novice" else ""
    next_lr = 1.2 if lr < crit else 0.25
    next_mode = "发散增大" if abs(1.0 - next_lr * a) >= 1.0 else ("震荡减小" if (1.0 - next_lr * a) < 0 else "单调减小")
    return [
        {
            "category": "concept",
            "question": f"在 L(w)=0.5×{_fmt_num(a, 1)}·w²、初值 w₀={_fmt_num(w0, 2)}、学习率 η={_fmt_num(lr, 2)} 时，第一步迭代后的 w₁ 是多少？{hint}",
            "options": [_fmt_num(w1, 3), _fmt_num(w0 + lr * a * w0, 3), _fmt_num(w0 - lr * w0, 3), _fmt_num(w0, 3)],
            "ground_truth_answer": _fmt_num(w1, 3),
            "target_misconception": "梯度更新符号写反，或漏掉曲率系数 a",
            "numeric_refs": [w0, lr, a, w1],
        },
        {
            "category": "counterfactual_prediction",
            "question": f"若把学习率改为 η={_fmt_num(next_lr, 2)}（临界值为 {_fmt_num(crit, 2)}），误差距离 |w_t| 将如何变化？",
            "options": ["单调减小", "震荡减小", "发散增大", "保持不变"],
            "ground_truth_answer": next_mode,
            "target_misconception": "误认为学习率越大下降必然越快",
            "numeric_refs": [next_lr, crit],
        },
        {
            "category": "transfer",
            "question": f"要使二次函数一步直接到达极小值点 w*=0，最优学习率 η* 应为多少？",
            "options": [_fmt_num(opt_lr, 3), _fmt_num(crit, 3), _fmt_num(a, 3), _fmt_num(0.5 * opt_lr, 3)],
            "ground_truth_answer": _fmt_num(opt_lr, 3),
            "target_misconception": "将稳定上限 2/a 与一步最优值 1/a 混淆",
            "numeric_refs": [opt_lr, crit, a],
        },
    ]


# ── 3. Linear Algebra (2x2 Matrix Multiplication & Linear Transform) ─────────
def _la_compute(theta: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    a = [[float(theta["A"][0][0]), float(theta["A"][0][1])], [float(theta["A"][1][0]), float(theta["A"][1][1])]]
    b = [[float(theta["B"][0][0]), float(theta["B"][0][1])], [float(theta["B"][1][0]), float(theta["B"][1][1])]]

    c = [
        [a[0][0] * b[0][0] + a[0][1] * b[1][0], a[0][0] * b[0][1] + a[0][1] * b[1][1]],
        [a[1][0] * b[0][0] + a[1][1] * b[1][0], a[1][0] * b[0][1] + a[1][1] * b[1][1]],
    ]
    det_a = a[0][0] * a[1][1] - a[0][1] * a[1][0]
    det_b = b[0][0] * b[1][1] - b[0][1] * b[1][0]
    det_c = c[0][0] * c[1][1] - c[0][1] * c[1][0]
    trace_a = a[0][0] + a[1][1]

    singular_a = abs(det_a) < 1e-9
    rank_a = 0 if all(abs(a[i][j]) < 1e-9 for i in range(2) for j in range(2)) else (1 if singular_a else 2)
    orientation = "collapsed" if singular_a else ("reversed" if det_a < 0 else "preserved")

    derived = {
        "c00": c[0][0],
        "c01": c[0][1],
        "c10": c[1][0],
        "c11": c[1][1],
        "det_a": det_a,
        "det_b": det_b,
        "det_c": det_c,
        "trace_a": trace_a,
        "rank_a": rank_a,
        "area_scale_a": abs(det_a),
        "matrix_c": c,
    }
    regimes = {
        "is_singular_a": bool(singular_a),
        "is_invertible_a": bool(not singular_a),
        "orientation_a": orientation,
        "rank_drop": bool(rank_a < 2),
    }
    return derived, regimes


def _la_quiz(theta: dict[str, Any], math_level: str) -> list[dict[str, Any]]:
    d, r = _la_compute(theta)
    a = theta["A"]
    b = theta["B"]
    c00 = float(d["c00"])
    c01 = float(d["c01"])
    det_a = float(d["det_a"])
    det_b = float(d["det_b"])
    hadamard_01 = float(a[0][1]) * float(b[0][1])
    wrong_transpose_00 = float(a[0][0]) * float(b[0][0]) + float(a[1][0]) * float(b[0][1])
    hint = "（行乘列再相加）" if math_level == "novice" else ""
    det_state = "面积塌缩为 0（不可逆）" if r["is_singular_a"] else ("翻转方向" if det_a < 0 else "保持方向")
    v_x = float(a[0][0]) * 1.0 + float(a[0][1]) * 1.0
    v_y = float(a[1][0]) * 1.0 + float(a[1][1]) * 1.0
    return [
        {
            "category": "concept",
            "question": f"计算矩阵乘积 C = A·B 的右上角元素 C₀₁ 是多少？{hint}",
            "options": _unique_options(
                _fmt_num(c01, 2),
                [_fmt_num(hadamard_01, 2), _fmt_num(c00, 2), _fmt_num(wrong_transpose_00, 2)],
                [_fmt_num(c01 + 1.0, 2), _fmt_num(c01 - 1.0, 2), _fmt_num(c01 + 2.0, 2)],
            ),
            "ground_truth_answer": _fmt_num(c01, 2),
            "target_misconception": "把矩阵乘法误当作逐元素相乘",
            "numeric_refs": [c01, c00],
        },
        {
            "category": "counterfactual_prediction",
            "question": f"当前 det(A)={_fmt_num(det_a, 2)}，矩阵 A 对二维单位正方形面积的几何作用属于哪一类？",
            "options": ["保持方向", "翻转方向", "面积塌缩为 0（不可逆）", "必然旋转 90°"],
            "ground_truth_answer": det_state,
            "target_misconception": "无法将行列式正负和零值对应到几何变换",
            "numeric_refs": [det_a, float(d["area_scale_a"])],
        },
        {
            "category": "transfer",
            "question": f"已知 det(A)={_fmt_num(det_a, 2)}、det(B)={_fmt_num(det_b, 2)}，且将向量 [1,1]ᵀ 左乘 A 得到什么？",
            "options": _unique_options(
                f"[{_fmt_num(v_x, 2)}, {_fmt_num(v_y, 2)}]ᵀ",
                [
                    f"[{_fmt_num(v_y, 2)}, {_fmt_num(v_x, 2)}]ᵀ",
                    f"[{_fmt_num(a[0][0], 2)}, {_fmt_num(a[1][1], 2)}]ᵀ",
                    f"[{_fmt_num(det_a, 2)}, {_fmt_num(det_b, 2)}]ᵀ",
                ],
                [
                    f"[{_fmt_num(v_x + 1.0, 2)}, {_fmt_num(v_y, 2)}]ᵀ",
                    f"[{_fmt_num(v_x, 2)}, {_fmt_num(v_y + 1.0, 2)}]ᵀ",
                    f"[{_fmt_num(v_x - 1.0, 2)}, {_fmt_num(v_y + 1.0, 2)}]ᵀ",
                ],
            ),
            "ground_truth_answer": f"[{_fmt_num(v_x, 2)}, {_fmt_num(v_y, 2)}]ᵀ",
            "target_misconception": "混淆矩阵左乘与转置或只取对角线",
            "numeric_refs": [v_x, v_y, det_a, det_b],
        },
    ]


# ── 4. Probability & Statistics (Bayesian Posterior Update) ──────────────────
def _prob_compute(theta: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    prior = float(theta["prior"])
    sens = float(theta["sensitivity"])  # P(+ | D)
    fpr = float(theta["false_positive_rate"])  # P(+ | ~D)

    p_true_pos = prior * sens
    p_false_pos = (1.0 - prior) * fpr
    evidence_pos = p_true_pos + p_false_pos
    posterior = p_true_pos / evidence_pos if evidence_pos > 1e-12 else 0.0
    posterior_neg = (prior * (1.0 - sens)) / max(1e-12, (1.0 - evidence_pos))
    bayes_factor = posterior / max(1e-12, prior)
    lift_pct = (posterior - prior) * 100.0

    derived = {
        "prior": prior,
        "sensitivity": sens,
        "false_positive_rate": fpr,
        "p_true_pos": p_true_pos,
        "p_false_pos": p_false_pos,
        "p_positive": evidence_pos,
        "posterior_pos": posterior,
        "posterior_neg": posterior_neg,
        "bayes_factor": bayes_factor,
        "posterior_pct": posterior * 100.0,
        "lift_pct": lift_pct,
    }
    regimes = {
        "posterior_above_half": bool(posterior >= 0.5),
        "base_rate_dominates": bool(p_false_pos > p_true_pos),
        "strong_update": bool(posterior - prior >= 0.25),
    }
    return derived, regimes


def _prob_quiz(theta: dict[str, Any], math_level: str) -> list[dict[str, Any]]:
    d, r = _prob_compute(theta)
    post = float(d["posterior_pos"])
    sens = float(d["sensitivity"])
    p_pos = float(d["p_positive"])
    prior = float(d["prior"])
    fpr = float(d["false_positive_rate"])
    post_pct = round(post * 100.0, 1)
    hint = "（分子是真阳性联合概率，分母是全部阳性概率）" if math_level == "novice" else ""
    next_ans = "是（>=50%）" if post >= 0.5 else "否（<50%）"
    new_prior = min(0.95, max(0.05, round(prior * 2.0, 2)))
    new_post = (new_prior * sens) / ((new_prior * sens) + (1.0 - new_prior) * fpr)
    return [
        {
            "category": "concept",
            "question": f"在先验 P(D)={_fmt_num(prior, 3)}、敏感度={_fmt_num(sens, 2)}、假阳性率={_fmt_num(fpr, 2)} 下，检测阳性后患病后验 P(D|+) 约为多少？{hint}",
            "options": _unique_options(
                f"{_fmt_num(post_pct, 1)}%",
                [
                    f"{_fmt_num(sens * 100.0, 1)}%",
                    f"{_fmt_num((1.0 - fpr) * 100.0, 1)}%",
                    f"{_fmt_num(p_pos * 100.0, 1)}%",
                ],
                [
                    f"{_fmt_num(prior * 100.0, 1)}%",
                    f"{_fmt_num(fpr * 100.0, 1)}%",
                    f"{_fmt_num(min(99.0, post_pct + 12.0), 1)}%",
                ],
            ),
            "ground_truth_answer": f"{_fmt_num(post_pct, 1)}%",
            "target_misconception": "将敏感度 P(+|D) 直接误当作后验概率 P(D|+)",
            "numeric_refs": [post_pct, post, p_pos, prior],
        },
        {
            "category": "counterfactual_prediction",
            "question": f"当前检测阳性后，真阳性联合概率 {_fmt_num(d['p_true_pos'], 4)} 与假阳性联合概率 {_fmt_num(d['p_false_pos'], 4)} 对比，后验是否超过 50%？",
            "options": ["是（>=50%）", "否（<50%）", "恰好等于敏感度", "与先验无关"],
            "ground_truth_answer": next_ans,
            "target_misconception": "忽略基准率（先验概率）对阳性预测值的拉动作用",
            "numeric_refs": [float(d["p_true_pos"]), float(d["p_false_pos"]), post],
        },
        {
            "category": "transfer",
            "question": f"若检测指标不变，将先验概率调整为 {_fmt_num(new_prior, 2)}，新的后验 P(D|+) 约为多少？",
            "options": [
                f"{_fmt_num(new_post * 100.0, 1)}%",
                f"{_fmt_num(post_pct, 1)}%",
                f"{_fmt_num(new_prior * 100.0, 1)}%",
                f"{_fmt_num(min(99.9, post_pct * 2.0), 1)}%",
            ],
            "ground_truth_answer": f"{_fmt_num(new_post * 100.0, 1)}%",
            "target_misconception": "误认为先验翻倍会让后验概率机械翻倍",
            "numeric_refs": [new_prior, round(new_post * 100.0, 1)],
        },
    ]


# ── 5. Algorithms (0/1 Knapsack Dynamic Programming Table) ───────────────────
def _dp_compute(theta: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    weights = [int(w) for w in theta["weights"]]
    values = [int(v) for v in theta["values"]]
    cap = int(theta["capacity"])
    n = len(weights)

    table = [[0] * (cap + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        wi, vi = weights[i - 1], values[i - 1]
        for c in range(cap + 1):
            best = table[i - 1][c]
            if wi <= c:
                take = table[i - 1][c - wi] + vi
                if take > best:
                    best = take
            table[i][c] = best

    chosen: list[int] = []
    rem = cap
    for i in range(n, 0, -1):
        if table[i][rem] != table[i - 1][rem]:
            chosen.append(i)
            rem -= weights[i - 1]
    chosen.reverse()

    total_weight = sum(weights[i - 1] for i in chosen)
    opt_val = table[n][cap]
    # Greedy-by-value-density comparison
    order = sorted(range(n), key=lambda idx: values[idx] / max(1e-9, weights[idx]), reverse=True)
    g_cap = cap
    g_val = 0
    for idx in order:
        if weights[idx] <= g_cap:
            g_cap -= weights[idx]
            g_val += values[idx]

    derived = {
        "capacity": cap,
        "item_count": n,
        "dp_final": opt_val,
        "dp_row_last": table[n],
        "dp_mid_cell": table[max(1, n - 1)][cap],
        "dp_cell_half": table[n][cap // 2],
        "dp_table": table,
        "chosen_items": chosen,
        "chosen_weight": total_weight,
        "greedy_value": g_val,
        "dp_vs_greedy_gap": opt_val - g_val,
    }
    regimes = {
        "item_last_selected": bool(n in chosen),
        "capacity_fully_used": bool(total_weight == cap),
        "dp_beats_greedy": bool(opt_val > g_val),
        "multi_item_combo": bool(len(chosen) >= 2),
    }
    return derived, regimes


def _dp_quiz(theta: dict[str, Any], math_level: str) -> list[dict[str, Any]]:
    d, r = _dp_compute(theta)
    cap = int(d["capacity"])
    opt_val = int(d["dp_final"])
    g_val = int(d["greedy_value"])
    n = int(d["item_count"])
    chosen = d["chosen_items"]
    last_taken = "选中" if r["item_last_selected"] else "不选"
    hint = "（逐行对比选与不选两个候选值）" if math_level == "novice" else ""
    half_cap = cap // 2
    half_val = int(d["dp_cell_half"])
    return [
        {
            "category": "concept",
            "question": f"在背包容量 W={cap} 下，最优总价值 dp[{n}][{cap}] 是多少？{hint}",
            "options": _unique_options(
                str(opt_val),
                [str(max(0, opt_val - 2)), str(opt_val + 3), str(int(d["dp_mid_cell"]))],
                [str(opt_val + 5), str(max(0, opt_val - 4)), str(opt_val + 1)],
            ),
            "ground_truth_answer": str(opt_val),
            "target_misconception": "状态转移时误用当前行 dp[i][c-w] 变成完全背包",
            "numeric_refs": [float(cap), float(opt_val)],
        },
        {
            "category": "counterfactual_prediction",
            "question": f"回溯最优方案（选中物品编号 {chosen}），第 {n} 号物品是否进入最优解？",
            "options": ["选中", "不选", "仅取一半", "取决于遍历顺序"],
            "ground_truth_answer": last_taken,
            "target_misconception": "只看单个物品价值最高就误以为必选",
            "numeric_refs": [float(n), float(opt_val)],
        },
        {
            "category": "transfer",
            "question": f"若容量缩减为 W={half_cap}，查表得 dp[{n}][{half_cap}] 为多少（贪心参考值为 {g_val}）？",
            "options": [str(half_val), str(opt_val), str(half_val + 1), str(max(0, half_val - 1))],
            "ground_truth_answer": str(half_val),
            "target_misconception": "误认为容量减半会导致最优价值简单减半",
            "numeric_refs": [float(half_cap), float(half_val), float(g_val)],
        },
    ]


VERIFIER_REGISTRY: dict[str, DomainVerifier] = {
    "nn_mp_neuron": DomainVerifier(
        verifier_id="nn_mp_neuron",
        domain="neural_networks",
        compute_fn=_nn_compute,
        quiz_fn=_nn_quiz,
        numeric_keys_fn=lambda d: ["threshold", "z_a", "z_b", "y_a", "y_b"],
    ),
    "opt_gradient_descent": DomainVerifier(
        verifier_id="opt_gradient_descent",
        domain="optimization",
        compute_fn=_opt_compute,
        quiz_fn=_opt_quiz,
        numeric_keys_fn=lambda d: ["lr", "w0", "w1", "w2", "w_final", "loss_final", "critical_lr"],
    ),
    "la_matmul_2x2": DomainVerifier(
        verifier_id="la_matmul_2x2",
        domain="linear_algebra",
        compute_fn=_la_compute,
        quiz_fn=_la_quiz,
        numeric_keys_fn=lambda d: ["c00", "c01", "c10", "c11", "det_a", "det_c"],
    ),
    "prob_bayes_update": DomainVerifier(
        verifier_id="prob_bayes_update",
        domain="probability_stats",
        compute_fn=_prob_compute,
        quiz_fn=_prob_quiz,
        numeric_keys_fn=lambda d: ["prior", "sensitivity", "false_positive_rate", "p_positive", "posterior_pos", "posterior_pct"],
    ),
    "alg_dp_knapsack": DomainVerifier(
        verifier_id="alg_dp_knapsack",
        domain="algorithms",
        compute_fn=_dp_compute,
        quiz_fn=_dp_quiz,
        numeric_keys_fn=lambda d: ["capacity", "dp_final", "dp_mid_cell", "dp_cell_half", "greedy_value"],
    ),
}


def get_verifier(verifier_id: str) -> DomainVerifier:
    if verifier_id not in VERIFIER_REGISTRY:
        raise KeyError(f"Unknown verifier_id: {verifier_id}")
    return VERIFIER_REGISTRY[verifier_id]
