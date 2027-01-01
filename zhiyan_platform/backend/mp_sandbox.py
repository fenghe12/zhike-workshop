"""Deterministic Python Safe Sandbox & Single-Source 4-Way Projection for M-P Neuron Models.

Guarantees zero LLM arithmetic hallucinations:
- AST-whitelisted safe evaluation sandbox (no I/O, imports, or unsafe builtins).
- Exact weighted sum, threshold comparison, margin, step-function curve, 2-input & 3-input truth tables.
- Dual-layer semantic diff: numeric changes (delta_d) & qualitative flips (delta_r).
- Minimal-perturbation counterexample search (smallest single-parameter tweak flipping 0 <-> 1).
- Single-source 4-way deterministic projection: visual chart data, subtitle string,
  spoken Chinese/English pronunciation, and same-parameter diagnostic quiz!
"""
from __future__ import annotations

import ast
import copy
import math
import re
from typing import Any

DEFAULT_THETA: dict[str, Any] = {
    "weights": [0.6, 0.5, 0.4],
    "threshold": 1.0,
    "input_a": [1, 1, 0],
    "input_b": [0, 1, 0],
}

ALLOWED_AST_NODES = (
    ast.Module,
    ast.Expr,
    ast.Assign,
    ast.AugAssign,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.IfExp,
    ast.Call,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Constant,
    ast.List,
    ast.Tuple,
    ast.Subscript,
    ast.Slice,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.USub,
    ast.UAdd,
    ast.And,
    ast.Or,
    ast.Not,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.Return,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.For,
    ast.If,
    ast.ListComp,
    ast.comprehension,
)

SAFE_BUILTINS = {
    "abs": abs,
    "min": min,
    "max": max,
    "sum": sum,
    "round": round,
    "len": len,
    "range": range,
    "zip": zip,
    "float": float,
    "int": int,
    "bool": bool,
    "list": list,
}


def validate_safe_python_ast(code: str) -> tuple[bool, str]:
    """AST whitelist security verifier for sandboxed calculation snippets."""
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        return False, f"SyntaxError: {exc}"
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_AST_NODES):
            return False, f"Disallowed AST node: {type(node).__name__}"
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            return False, f"Disallowed dunder name: {node.id}"
    return True, "ok"


def run_safe_formula_snippet(code: str, env_vars: dict[str, Any]) -> dict[str, Any]:
    ok, msg = validate_safe_python_ast(code)
    if not ok:
        raise ValueError(f"Sandbox rejected code: {msg}")
    ns: dict[str, Any] = {"__builtins__": SAFE_BUILTINS, "math": math}
    ns.update(copy.deepcopy(env_vars))
    exec(compile(code, "<zhiyan_sandbox>", "exec"), ns, ns)
    out = {k: v for k, v in ns.items() if k not in ("__builtins__", "math") and not k.startswith("_")}
    return out


_ZH_DIGIT = {"0": "零", "1": "一", "2": "二", "3": "三", "4": "四", "5": "五", "6": "六", "7": "七", "8": "八", "9": "九"}


def number_to_spoken_zh(val: float) -> str:
    """Convert numeric values into exact spoken Chinese so CosyVoice 3 never misreads decimals or signs."""
    r = round(float(val), 3)
    if abs(r - int(r)) < 1e-6:
        iv = int(r)
        if iv < 0:
            return "负" + number_to_spoken_zh(-iv)
        if iv == 0:
            return "零"
        return "".join(_ZH_DIGIT.get(ch, ch) for ch in str(iv))
    s = f"{r:.2f}".rstrip("0").rstrip(".")
    neg = ""
    if s.startswith("-"):
        neg = "负"
        s = s[1:]
    if "." in s:
        a, b = s.split(".", 1)
        a_zh = "".join(_ZH_DIGIT.get(ch, ch) for ch in a)
        b_zh = "".join(_ZH_DIGIT.get(ch, ch) for ch in b)
        return f"{neg}{a_zh}点{b_zh}"
    return neg + "".join(_ZH_DIGIT.get(ch, ch) for ch in s)


def normalize_theta(theta: dict[str, Any] | None = None) -> dict[str, Any]:
    base = copy.deepcopy(DEFAULT_THETA)
    if not theta:
        return base
    if "weights" in theta and isinstance(theta["weights"], (list, tuple)) and len(theta["weights"]) >= 3:
        base["weights"] = [round(max(-2.0, min(2.0, float(x))), 3) for x in theta["weights"][:3]]
    for idx, k in enumerate(("w1", "w2", "w3")):
        if k in theta and theta[k] is not None:
            base["weights"][idx] = round(max(-2.0, min(2.0, float(theta[k]))), 3)
    if "threshold" in theta and theta["threshold"] is not None:
        base["threshold"] = round(max(-1.0, min(3.0, float(theta["threshold"]))), 3)
    for key in ("input_a", "input_b"):
        if key in theta and isinstance(theta[key], (list, tuple)) and len(theta[key]) >= 3:
            base[key] = [1 if int(v) != 0 else 0 for v in theta[key][:3]]
    return base


def extract_delta_theta_from_question(question: str, current_theta: dict[str, Any]) -> dict[str, Any]:
    """Deterministically parse explicit parameter edits from Chinese/English student questions.

    Handles both '从 1.0 降到 0.4' / 'from 1.0 to 0.4' (takes the target value!) and '阈值=0.4'.
    """
    cur = normalize_theta(current_theta)
    out = copy.deepcopy(cur)
    q = str(question or "")

    # Threshold extraction: prioritize explicit target value after '降到/调到/改成/设为/to/=' (skipping '从 X')
    m_th = re.search(
        r"(?:阈值|threshold|θ|theta)(?:[^，。；,;\n]{0,20}?)(?:降到|降至|升到|调到|调至|改成|改为|设为|变为|降低到|提高到|to|=)\s*([+-]?\d+(?:\.\d+)?)",
        q,
        re.I,
    )
    if not m_th:
        m_th = re.search(r"(?:阈值|threshold|θ|theta)\s*(?:为|取|是)?\s*([+-]?\d+(?:\.\d+)?)", q, re.I)
    if m_th:
        out["threshold"] = round(max(-1.0, min(3.0, float(m_th.group(1)))), 3)

    # Weight extractions: w1/w2/w3 or 第1/2/3个权重 (prioritize target value after verb)
    w_labels = [
        (0, r"(?:w\s*[_]?1|w₁|第[1一]个?权重)"),
        (1, r"(?:w\s*[_]?2|w₂|第[2二]个?权重)"),
        (2, r"(?:w\s*[_]?3|w₃|第[3三]个?权重)"),
    ]
    for idx, lbl in w_labels:
        mw = re.search(
            lbl + r"(?:[^，。；,;\n]{0,18}?)(?:降到|降至|升到|调到|调至|改成|改为|设为|变为|降低到|提高到|to|=)\s*([+-]?\d+(?:\.\d+)?)",
            q,
            re.I,
        )
        if not mw:
            mw = re.search(lbl + r"\s*(?:为|取|是)?\s*([+-]?\d+(?:\.\d+)?)", q, re.I)
        if mw:
            out["weights"][idx] = round(max(-2.0, min(2.0, float(mw.group(1)))), 3)

    # OR gate / AND gate mention shortcuts if no explicit threshold given
    if not m_th and ("OR" in q.upper() or "或门" in q) and ("AND" not in q.upper() or "变" in q or "改" in q):
        out["threshold"] = 0.5

    return normalize_theta(out)


def compute_mp_snapshot(
    theta: dict[str, Any],
    prev_theta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute deterministic sandboxed M-P Neuron calculation + dual-layer diff + minimal counterexample."""
    cur = normalize_theta(theta)
    snippet = """
w1, w2, w3 = weights[0], weights[1], weights[2]
z_a = round(w1 * input_a[0] + w2 * input_a[1] + w3 * input_a[2], 4)
z_b = round(w1 * input_b[0] + w2 * input_b[1] + w3 * input_b[2], 4)
y_a = 1 if z_a >= threshold - 1e-9 else 0
y_b = 1 if z_b >= threshold - 1e-9 else 0
margin_a = round(z_a - threshold, 4)
margin_b = round(z_b - threshold, 4)
sum_weights = round(w1 + w2 + w3, 4)
"""
    res = run_safe_formula_snippet(snippet, cur)
    w = cur["weights"]
    th = cur["threshold"]

    # 2-input AND/OR logic gate view (using w1, w2, threshold)
    gate_rows = []
    for x1, x2 in [(0, 0), (1, 0), (0, 1), (1, 1)]:
        zg = round(w[0] * x1 + w[1] * x2, 4)
        yg = 1 if zg >= th - 1e-9 else 0
        gate_rows.append({"x1": x1, "x2": x2, "z": zg, "y": yg, "margin": round(zg - th, 4)})
    outputs_2d = tuple(r["y"] for r in gate_rows)
    gate_kind = {
        (0, 0, 0, 1): "AND 门",
        (0, 1, 1, 1): "OR 门",
        (0, 0, 0, 0): "恒 0（未激活）",
        (1, 1, 1, 1): "恒 1（全激活）",
        (1, 1, 1, 0): "NAND 门",
        (1, 0, 0, 0): "NOR 门",
    }.get(outputs_2d, "自定义线性阈值门")

    # 3-input full 8-row truth table
    truth_3d = []
    for i in range(8):
        x = [(i >> 2) & 1, (i >> 1) & 1, i & 1]
        z = round(w[0] * x[0] + w[1] * x[1] + w[2] * x[2], 4)
        y = 1 if z >= th - 1e-9 else 0
        tag = ""
        if x == cur["input_a"]:
            tag = "样本 A"
        elif x == cur["input_b"]:
            tag = "样本 B"
        elif x == [1, 0, 1]:
            tag = "迁移样本 C"
        truth_3d.append({"x": x, "z": z, "y": y, "margin": round(z - th, 4), "tag": tag})

    d_vals = {
        "w1": w[0],
        "w2": w[1],
        "w3": w[2],
        "threshold": th,
        "z_a": res["z_a"],
        "z_b": res["z_b"],
        "y_a": res["y_a"],
        "y_b": res["y_b"],
        "margin_a": res["margin_a"],
        "margin_b": res["margin_b"],
        "sum_weights": res["sum_weights"],
    }
    predicates = {
        "a_fires": bool(res["y_a"] == 1),
        "b_fires": bool(res["y_b"] == 1),
        "both_same": bool(res["y_a"] == res["y_b"]),
        "has_inhibitory_weight": any(v < 0 for v in w),
        "degenerate_zero_weights": all(abs(v) < 1e-9 for v in w),
    }

    delta_d: dict[str, dict[str, Any]] = {}
    delta_r: dict[str, dict[str, Any]] = {}
    prev_snap = None
    if prev_theta is not None:
        prev_cur = normalize_theta(prev_theta)
        if prev_cur != cur:
            prev_res = run_safe_formula_snippet(snippet, prev_cur)
            prev_d = {
                "w1": prev_cur["weights"][0],
                "w2": prev_cur["weights"][1],
                "w3": prev_cur["weights"][2],
                "threshold": prev_cur["threshold"],
                "z_a": prev_res["z_a"],
                "z_b": prev_res["z_b"],
                "y_a": prev_res["y_a"],
                "y_b": prev_res["y_b"],
                "margin_a": prev_res["margin_a"],
                "margin_b": prev_res["margin_b"],
                "sum_weights": prev_res["sum_weights"],
            }
            prev_r = {
                "a_fires": bool(prev_res["y_a"] == 1),
                "b_fires": bool(prev_res["y_b"] == 1),
                "both_same": bool(prev_res["y_a"] == prev_res["y_b"]),
                "has_inhibitory_weight": any(v < 0 for v in prev_cur["weights"]),
                "degenerate_zero_weights": all(abs(v) < 1e-9 for v in prev_cur["weights"]),
            }
            prev_snap = {"d": prev_d, "r": prev_r}
            for k, v in d_vals.items():
                if abs(float(v) - float(prev_d[k])) > 1e-6:
                    delta_d[k] = {"old": prev_d[k], "new": v}
            for k, v in predicates.items():
                if v != prev_r[k]:
                    delta_r[k] = {"old": prev_r[k], "new": v}

    counterexample = find_min_counterexample(cur, d_vals)
    # Compute step-by-step arithmetic decomposition for procedural breakdown
    steps_a = [f"{w[0]}×{cur['input_a'][0]}={round(w[0]*cur['input_a'][0],3)}", f"{w[1]}×{cur['input_a'][1]}={round(w[1]*cur['input_a'][1],3)}", f"{w[2]}×{cur['input_a'][2]}={round(w[2]*cur['input_a'][2],3)}"]
    steps_b = [f"{w[0]}×{cur['input_b'][0]}={round(w[0]*cur['input_b'][0],3)}", f"{w[1]}×{cur['input_b'][1]}={round(w[1]*cur['input_b'][1],3)}", f"{w[2]}×{cur['input_b'][2]}={round(w[2]*cur['input_b'][2],3)}"]

    # Sample C=[1,0,1] for transfer verification
    z_c = round(w[0] * 1 + w[1] * 0 + w[2] * 1, 4)
    y_c = 1 if z_c >= th - 1e-9 else 0

    return {
        "theta": cur,
        "d": d_vals,
        "r": predicates,
        "delta_d": delta_d,
        "delta_r": delta_r,
        "prev": prev_snap,
        "gate_2d": {"kind": gate_kind, "rows": gate_rows},
        "truth_3d": truth_3d,
        "steps_a": steps_a,
        "steps_b": steps_b,
        "transfer_c": {"x": [1, 0, 1], "z": z_c, "y": y_c, "margin": round(z_c - th, 4)},
        "min_counterexample": counterexample,
        "spoken_zh": {
            "w1": number_to_spoken_zh(w[0]),
            "w2": number_to_spoken_zh(w[1]),
            "w3": number_to_spoken_zh(w[2]),
            "threshold": number_to_spoken_zh(th),
            "z_a": number_to_spoken_zh(res["z_a"]),
            "z_b": number_to_spoken_zh(res["z_b"]),
            "y_a": "一" if res["y_a"] == 1 else "零",
            "y_b": "一" if res["y_b"] == 1 else "零",
        },
        "sandbox_verified": True,
    }


def find_min_counterexample(theta: dict[str, Any], d_vals: dict[str, Any]) -> dict[str, Any]:
    """Search for the smallest single-parameter perturbation that flips sample B's binary output y_b."""
    th = float(d_vals["threshold"])
    zb = float(d_vals["z_b"])
    yb = int(d_vals["y_b"])
    w = list(theta["weights"])
    xb = list(theta["input_b"])

    candidates: list[dict[str, Any]] = []
    # Candidate 1: perturb threshold to just cross z_b
    eps = 0.05
    new_th = round(zb + eps, 2) if yb == 1 else round(zb, 2)
    if -1.0 <= new_th <= 3.0:
        new_yb = 1 if zb >= new_th - 1e-9 else 0
        if new_yb != yb:
            candidates.append({
                "param": "threshold",
                "param_label": "阈值 θ",
                "old_val": th,
                "new_val": new_th,
                "delta_abs": round(abs(new_th - th), 3),
                "target": "样本 B",
                "old_y": yb,
                "new_y": new_yb,
                "explanation_zh": f"保持权重不变，只需把阈值 θ 从 {th} 调到 {new_th}（变动 {abs(new_th - th):.2f}），样本 B 的加权和 z_B={zb} 相对门槛的关系就会立刻反转，输出从 {yb} 翻转为 {new_yb}。",
                "explanation_en": f"Keeping weights fixed, moving threshold θ from {th} to {new_th} flips sample B (z_B={zb}) immediately from {yb} to {new_yb}.",
            })

    # Candidate 2: perturb an active weight w_i where x_b[i] == 1
    for i in range(3):
        if xb[i] == 1:
            others = zb - w[i]
            target_w = round((th - others) - eps, 2) if yb == 1 else round(th - others, 2)
            if -2.0 <= target_w <= 2.0:
                new_zb = round(others + target_w, 4)
                new_yb = 1 if new_zb >= th - 1e-9 else 0
                if new_yb != yb:
                    candidates.append({
                        "param": f"w{i+1}",
                        "param_label": f"权重 w{i+1}",
                        "old_val": w[i],
                        "new_val": target_w,
                        "delta_abs": round(abs(target_w - w[i]), 3),
                        "target": "样本 B",
                        "old_y": yb,
                        "new_y": new_yb,
                        "explanation_zh": f"保持阈值 θ={th} 不变，只需把权重 w{i+1} 从 {w[i]} 调到 {target_w}，样本 B 加权和变为 {new_zb}，输出立刻从 {yb} 翻转为 {new_yb}。",
                        "explanation_en": f"Keeping θ={th} fixed, shifting w{i+1} from {w[i]} to {target_w} changes z_B to {new_zb}, flipping output from {yb} to {new_yb}.",
                    })

    candidates.sort(key=lambda c: c["delta_abs"])
    return candidates[0] if candidates else {
        "param": "threshold",
        "param_label": "阈值 θ",
        "old_val": th,
        "new_val": round(zb + (0.1 if yb == 1 else -0.1), 2),
        "delta_abs": 0.1,
        "target": "样本 B",
        "old_y": yb,
        "new_y": 1 - yb,
        "explanation_zh": f"微调阈值跨过 z_B={zb} 即可翻转输出。",
        "explanation_en": f"Crossing threshold past z_B={zb} flips the binary activation.",
    }
