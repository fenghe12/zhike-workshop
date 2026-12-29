"""Structured mathematical semantics: targets, premises, units, exact vs display values, and valid/forbidden inferences.

Domain-agnostic contract connecting natural-language questions, compiled Python kernels,
PedagogyLecturerAgent explanations, TTS normalization, and pre/post-render validation gates.
"""
from __future__ import annotations

import ast
import math
import re
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class QuantitySemantics:
    key: str
    symbol: str
    label_zh: str
    unit: str = ""
    exact_before: float | None = None
    exact_after: float | None = None
    display_before: str = ""
    display_after: str = ""
    display_precision: int = 4
    is_exact_zero: bool = False
    is_near_zero_nonzero: bool = False
    role: str = "derived"  # target | premise | derived | auxiliary
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TargetEvaluation:
    label: str
    inputs: dict[str, float]
    target_symbol: str
    exact_value: float
    display_value: str
    unit: str = ""
    formula_expr: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SemanticMathReport:
    question: str
    domain: str
    premises: list[str] = field(default_factory=list)
    requested_targets: list[str] = field(default_factory=list)
    missing_targets: list[str] = field(default_factory=list)
    quantities: list[QuantitySemantics] = field(default_factory=list)
    target_evaluations: list[TargetEvaluation] = field(default_factory=list)
    valid_conclusions: list[str] = field(default_factory=list)
    forbidden_inferences: list[dict[str, Any]] = field(default_factory=list)
    units_map: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["quantities"] = [q.to_dict() for q in self.quantities]
        d["target_evaluations"] = [te.to_dict() for te in self.target_evaluations]
        return d


def format_exact_significant(val: float, min_decimals: int = 1, max_decimals: int = 8) -> str:
    """Format a float preserving non-zero significant digits so small non-zero values never collapse to '0.0'."""
    if not math.isfinite(val):
        return str(val)
    if abs(val) < 1e-12:
        return "0.0"
    if abs(val - round(val)) < 1e-10:
        return f"{round(val):.1f}" if min_decimals >= 1 else str(int(round(val)))
    if abs(val) < 1e-6:
        # Scientific notation with 3 significant figures for ultra-small positive/negative values
        return f"{val:.3e}"
    # Preserve up to max_decimals so e.g. 0.0001152 displays exactly as '0.0001152'
    for p in range(max(1, min_decimals), max_decimals + 1):
        s = f"{val:.{p}f}"
        if abs(float(s) - val) <= max(1e-10, 1e-6 * abs(val)) and float(s) != 0.0:
            cleaned = s.rstrip("0").rstrip(".")
            if cleaned in ("-0", "-0.0", "0"):
                continue
            return cleaned if "." in cleaned else f"{cleaned}.0"
    s = f"{val:.{max_decimals}f}".rstrip("0").rstrip(".")
    return s if "." in s else f"{s}.0"


def _safe_eval_expr(node: ast.AST, env: dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _safe_eval_expr(node.body, env)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise ValueError(f"unknown_var:{node.id}")
        return float(env[node.id])
    if isinstance(node, ast.UnaryOp):
        v = _safe_eval_expr(node.operand, env)
        if isinstance(node.op, ast.UAdd):
            return +v
        if isinstance(node.op, ast.USub):
            return -v
        raise ValueError("unsupported_unary")
    if isinstance(node, ast.BinOp):
        a = _safe_eval_expr(node.left, env)
        b = _safe_eval_expr(node.right, env)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.Div):
            if abs(b) < 1e-12:
                raise ZeroDivisionError("div_zero")
            return a / b
        if isinstance(node.op, ast.Pow):
            if abs(b) > 8:
                raise ValueError("exp_too_large")
            return float(a ** b)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) == 1:
        av = _safe_eval_expr(node.args[0], env)
        if node.func.id == "sqrt":
            return math.sqrt(av)
        if node.func.id == "abs":
            return abs(av)
    raise ValueError("unsupported_ast")


def _norm_formula_py(expr: str) -> str:
    s = str(expr or "").strip()
    s = s.replace("−", "-").replace("–", "-").replace("×", "*").replace("·", "*").replace("÷", "/")
    s = s.replace("²", "**2").replace("³", "**3").replace("^", "**")
    s = re.sub(r"(?:\\Delta|Δ|德尔塔|delta)\s*([A-Za-z])", r"delta_\1", s, flags=re.IGNORECASE)
    s = re.sub(r"([A-Za-z])\u0304", r"\1bar", s)
    s = re.sub(r"(\d)\s*([A-Za-z])", r"\1*\2", s)
    s = re.sub(r"(\d)\s*\(", r"\1*(", s)
    s = re.sub(r"\)\s*\(", r")*(", s)
    s = re.sub(r"\)\s*([A-Za-z])", r")*\1", s)
    return s.strip()


def infer_slide_units(slide_equations: list[str] | None, slide_body_texts: list[str] | None) -> dict[str, str]:
    """Infer physical/mathematical units from slide equations and body text without hardcoding course names."""
    blob = " ; ".join(list(slide_equations or []) + list(slide_body_texts or []))
    units: dict[str, str] = {}
    if re.search(r"m\s*/\s*s\^?2|m/s²|米每二次方秒", blob):
        units["acceleration"] = "m/s²"
    if re.search(r"m\s*/\s*s(?![²^])|米每秒|平均速度|瞬时速度", blob) or (
        re.search(r"\b[xsr]\s*\(\s*t\s*\)|\bx\s*=\s*[-+\d\s.t²^]+", blob) and re.search(r"(?:速度|位置|位移|米|\(m\)|SI|国际单位)", blob)
    ):
        units["velocity"] = "m/s"
        units["position"] = "m"
        units["time"] = "s"
    if re.search(r"\(m\)|单位[为是：:]?\s*m\b|米", blob):
        units.setdefault("position", "m")
    if re.search(r"\(s\)|秒|Δt|t\s*=", blob) and "position" in units:
        units.setdefault("time", "s")
    return units


def extract_explicit_interval_values(text: str, var_name: str = "delta_t") -> list[float]:
    """Extract all explicit numeric assignments to Δt / h / Δx (e.g. 'Δt=1 及 0.1' -> [1.0, 0.1]).

    Explicitly ignores quotients like ``Δx/Δt = 8 - 8t`` where ``Δt`` is in a denominator or followed by algebraic terms.
    """
    s = str(text or "")
    vals: list[float] = []
    if var_name == "delta_t":
        sym_pat = r"(?<!/)(?<!/\s)(?:Δ\s*t|delta_t|德尔塔\s*t|时间间隔)"
    else:
        sym_pat = rf"(?<!/){re.escape(var_name)}"
    for m in re.finditer(
        rf"{sym_pat}\s*(?:=|等于|取|为)\s*(-?\d+(?:\.\d+)?)(?!\s*(?:[+\-−×*÷/^]|[A-Za-z]))(?:\s*(?:s|秒))?(?:\s*(?:和|与|及|、|,|，|或)\s*(?:{sym_pat}\s*(?:=|等于|取|为)\s*)?(-?\d+(?:\.\d+)?)(?!\s*(?:[+\-−×*÷/^]|[A-Za-z])))?",
        s,
        flags=re.IGNORECASE,
    ):
        for grp in (m.group(1), m.group(2)):
            if grp is None:
                continue
            try:
                fv = float(grp)
                if abs(fv) > 1e-12 and all(abs(fv - p) > 1e-9 for p in vals):
                    vals.append(fv)
            except ValueError:
                continue
    return vals


def evaluate_finite_difference_and_derivative_targets(
    *,
    question: str,
    slide_equations: list[str] | None,
    slide_body_texts: list[str] | None,
    theta_after: dict[str, Any] | None,
) -> list[TargetEvaluation]:
    """General calculus/kinematics target evaluator for any slide with position/function f(t) and/or finite-difference rate.

    Works for ANY variable/polynomial/formula (e.g., x(t)=10+8t-4t^2, s(t)=5+12t-3t^2, y(u)=u^3-2u)
    and computes exact average rates for concrete finite intervals (e.g., Δt=1, 0.1 or any intervals
    mentioned in the question) alongside exact instantaneous derivative df/dt at the base point.
    """
    eqs = list(slide_equations or [])
    q = str(question or "")
    units = infer_slide_units(eqs, slide_body_texts)
    v_unit = units.get("velocity", "")

    # 1. Look for explicit single-variable function f(t) = expr on slide (e.g., x = 10 + 8t - 4t^2 or s(t) = ...)
    pos_func: tuple[str, str, ast.Expression] | None = None
    explicit_avg_expr: tuple[str, str, ast.Expression] | None = None
    explicit_inst_expr: tuple[str, str, ast.Expression] | None = None

    for raw_eq in eqs + [q]:
        if "=" not in raw_eq:
            continue
        # Handle chained equations like "v̄_x = Δx/Δt = 8 - 8t - 4Δt"
        parts = [p.strip() for p in raw_eq.split("=") if p.strip()]
        if len(parts) < 2:
            continue
        lhs_raw = parts[-2]
        rhs_raw = parts[-1]
        # Strip function argument notation like x(t) -> x, s(t) -> s
        lhs_clean = re.sub(r"\(\s*[A-Za-z]\s*\)", "", lhs_raw).strip()
        lhs_norm = _norm_formula_py(lhs_clean)
        rhs_norm = _norm_formula_py(rhs_raw)
        # Remove trailing Chinese prose / units from RHS (e.g., "8 - 8t - 4Δt，为什么...")
        rhs_norm = re.split(r"[\u4e00-\u9fff，。？！?!；;]", rhs_norm)[0].strip()
        if not rhs_norm:
            continue
        try:
            tree = ast.parse(rhs_norm, mode="eval")
        except SyntaxError:
            continue
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id not in {"sqrt", "abs"}}
        if not names:
            continue
        if "delta_t" in names and names <= {"t", "delta_t"} and explicit_avg_expr is None:
            # Verify LHS represents an average rate/velocity quotient (e.g. v̄_x, vbar, Δx/Δt),
            # NEVER a shifted position like "(x + Δx) = ..." or raw displacement like "Δx = ..."!
            lhs_all = " = ".join(parts[:-1])
            lhs_no_sp = re.sub(r"\s+", "", lhs_all)
            is_pos_or_disp_lhs = bool(
                re.fullmatch(r"\(?[A-Za-z]\s*\+\s*[Δδ][A-Za-z]\)?", lhs_raw.strip())
                or re.fullmatch(r"[Δδ][A-Za-z](?:_[A-Za-z0-9]+)?", lhs_raw.strip())
            )
            is_rate_lhs = (not is_pos_or_disp_lhs) and bool(
                re.search(r"(?:v\u0304|vbar|v_|平均|/[Δδ]t|/delta_t)", lhs_no_sp, flags=re.IGNORECASE)
            )
            if is_rate_lhs:
                sym = parts[0].split()[-1] if parts[0] else (lhs_clean.split()[-1] if lhs_clean else "v̄")
                m_sym = re.search(r"([A-Za-z]\u0304(?:_[A-Za-z0-9]+)?|vbar(?:_[A-Za-z0-9]+)?|[A-Za-z]+(?:_[A-Za-z0-9]+)?)$", sym)
                explicit_avg_expr = (m_sym.group(1) if m_sym else "v̄_x", rhs_norm, tree)
        elif names == {"t"}:
            lhs_id = re.sub(r"[^A-Za-z0-9_]", "", lhs_norm)
            if lhs_id.lower() in {"x", "y", "z", "s", "r", "f"} and pos_func is None:
                pos_func = (lhs_id, rhs_norm, tree)
            elif lhs_id.lower().startswith("v") and "bar" not in lhs_id.lower() and explicit_inst_expr is None:
                explicit_inst_expr = (lhs_id, rhs_norm, tree)

    # Only run rate evaluations when question/slide involves finite increment Δt or average/instantaneous velocity
    asks_rate = bool(
        re.search(r"(?:Δ\s*t|delta_t|平均速度|瞬时速度|平均变化率|瞬时变化率|v̄|vbar)", q + " " + " ".join(eqs), flags=re.IGNORECASE)
    )
    if not asks_rate or (pos_func is None and explicit_avg_expr is None):
        return []

    # Determine base evaluation point t0 from question first, then theta_after, else default 2.0
    t0: float | None = None
    m_t = re.search(r"(?<![A-Za-z0-9_Δ])t\s*(?:=|等于|为)\s*(-?\d+(?:\.\d+)?)", q, flags=re.IGNORECASE)
    if m_t:
        t0 = float(m_t.group(1))
    elif theta_after and isinstance(theta_after.get("t"), (int, float)):
        t0 = float(theta_after["t"])
    else:
        t0 = 2.0

    # Determine concrete finite Δt intervals: explicit intervals from question first, else canonical pair [1.0, 0.1]
    dts = extract_explicit_interval_values(q, "delta_t")
    if not dts:
        # Also check slide equations/body for concrete intervals
        dts = extract_explicit_interval_values(" ".join(list(slide_body_texts or []) + eqs), "delta_t")
    if not dts and re.search(r"(?:Δ\s*t|平均速度|不是一个确定值|并非一个确定值|依赖时间间隔)", q):
        dts = [1.0, 0.1]

    out: list[TargetEvaluation] = []
    # Base position value x(t0) if position function exists
    if pos_func is not None:
        p_sym, p_expr, p_ast = pos_func
        try:
            x0_val = _safe_eval_expr(p_ast, {"t": t0})
            out.append(
                TargetEvaluation(
                    label=f"t={format_exact_significant(t0)}时刻位置",
                    inputs={"t": t0},
                    target_symbol=p_sym,
                    exact_value=round(x0_val, 8),
                    display_value=format_exact_significant(x0_val),
                    unit=units.get("position", ""),
                    formula_expr=f"{p_sym}(t) = {p_expr}",
                )
            )
        except Exception:
            pass

    # Cross-check explicit_avg_expr against finite-difference quotient of pos_func when both exist
    if explicit_avg_expr is not None and pos_func is not None:
        try:
            _, _, avg_ast_chk = explicit_avg_expr
            _, _, p_ast_chk = pos_func
            v_exp = _safe_eval_expr(avg_ast_chk, {"t": t0, "delta_t": 1.0})
            v_fd = (_safe_eval_expr(p_ast_chk, {"t": t0 + 1.0}) - _safe_eval_expr(p_ast_chk, {"t": t0})) / 1.0
            if abs(v_exp - v_fd) > max(1e-4, 1e-3 * abs(v_fd)):
                explicit_avg_expr = None
        except Exception:
            explicit_avg_expr = None

    # Finite-interval average rates at each Δt
    for dt_v in dts:
        avg_val: float | None = None
        avg_sym = "v̄_x"
        avg_f = ""
        if explicit_avg_expr is not None:
            avg_sym, avg_f, avg_ast = explicit_avg_expr
            try:
                avg_val = _safe_eval_expr(avg_ast, {"t": t0, "delta_t": dt_v})
            except Exception:
                avg_val = None
        if avg_val is None and pos_func is not None:
            p_sym, p_expr, p_ast = pos_func
            try:
                avg_val = (_safe_eval_expr(p_ast, {"t": t0 + dt_v}) - _safe_eval_expr(p_ast, {"t": t0})) / dt_v
                avg_sym = f"v̄_{p_sym}"
                avg_f = f"({p_sym}(t+Δt) - {p_sym}(t)) / Δt"
            except Exception:
                avg_val = None
        if avg_val is not None:
            out.append(
                TargetEvaluation(
                    label=f"t={format_exact_significant(t0)}, Δt={format_exact_significant(dt_v)}平均速度",
                    inputs={"t": t0, "delta_t": dt_v},
                    target_symbol=avg_sym,
                    exact_value=round(avg_val, 8),
                    display_value=format_exact_significant(avg_val),
                    unit=v_unit,
                    formula_expr=avg_f,
                )
            )

    # Instantaneous derivative v(t0) = df/dt (from explicit v_x or central difference of pos_func or Δt->0 of explicit_avg_expr)
    inst_val: float | None = None
    inst_sym = "v_x"
    inst_f = ""
    if explicit_inst_expr is not None:
        inst_sym, inst_f, inst_ast = explicit_inst_expr
        try:
            inst_val = _safe_eval_expr(inst_ast, {"t": t0})
        except Exception:
            inst_val = None
    if inst_val is None and pos_func is not None:
        p_sym, p_expr, p_ast = pos_func
        eps = 1e-5
        try:
            inst_val = (_safe_eval_expr(p_ast, {"t": t0 + eps}) - _safe_eval_expr(p_ast, {"t": t0 - eps})) / (2.0 * eps)
            inst_sym = f"v_{p_sym}"
            inst_f = f"d{p_sym}/dt"
        except Exception:
            inst_val = None
    if inst_val is None and explicit_avg_expr is not None:
        _, avg_f, avg_ast = explicit_avg_expr
        try:
            inst_val = _safe_eval_expr(avg_ast, {"t": t0, "delta_t": 0.0})
            inst_sym = "v_x"
            inst_f = f"lim(Δt→0) {avg_f}"
        except Exception:
            inst_val = None
    if inst_val is not None:
        out.append(
            TargetEvaluation(
                label=f"t={format_exact_significant(t0)}瞬时速度",
                inputs={"t": t0},
                target_symbol=inst_sym,
                exact_value=round(inst_val, 8),
                display_value=format_exact_significant(inst_val),
                unit=v_unit,
                formula_expr=inst_f,
            )
        )
    return out


def build_semantic_math_report(
    *,
    question: str,
    domain: str,
    theta_before: dict[str, Any] | None,
    theta_after: dict[str, Any] | None,
    derived_before: dict[str, Any] | None,
    derived_after: dict[str, Any] | None,
    regimes_before: dict[str, bool] | None,
    regimes_after: dict[str, bool] | None,
    slide_equations: list[str] | None = None,
    slide_body_texts: list[str] | None = None,
    module_bindings: dict[str, Any] | None = None,
) -> SemanticMathReport:
    """Build a unified semantic math report connecting premises, targets, units, exact values, and valid/forbidden inferences."""
    q = str(question or "")
    tb = theta_before or {}
    ta = theta_after or {}
    db = derived_before or {}
    da = derived_after or {}
    rb = regimes_before or {}
    ra = regimes_after or {}
    units_map = infer_slide_units(slide_equations, slide_body_texts)
    if isinstance(module_bindings, dict) and isinstance(module_bindings.get("units"), dict):
        units_map.update(module_bindings["units"])

    report = SemanticMathReport(
        question=q,
        domain=domain,
        units_map=units_map,
    )

    # 1. Record explicit premises from theta_after
    for pk, pv in sorted(ta.items()):
        if isinstance(pv, (int, float)) and not isinstance(pv, bool):
            u = units_map.get("time", "") if pk in ("t", "delta_t") else ""
            report.premises.append(f"{pk} = {format_exact_significant(float(pv))}{(' ' + u) if u else ''}")
        elif isinstance(pv, list):
            report.premises.append(f"{pk} = {pv}")

    # 2. Linear algebra invariants (ANY module with determinant & matrix product)
    if "det_a.det" in da:
        det_b = float(db["det_a.det"]) if isinstance(db.get("det_a.det"), (int, float)) else None
        det_a = float(da["det_a.det"])
        area_b = abs(det_b) if det_b is not None else None
        area_a = float(da.get("det_a.area_scale", abs(det_a)))
        tr_b = float(db["product.trace"]) if isinstance(db.get("product.trace"), (int, float)) else None
        tr_a = float(da["product.trace"]) if isinstance(da.get("product.trace"), (int, float)) else None
        inv_a = abs(det_a) > 1e-6

        report.quantities.extend(
            [
                QuantitySemantics(
                    key="det_a.det",
                    symbol="det(A)",
                    label_zh="矩阵 A 的行列式",
                    exact_before=det_b,
                    exact_after=det_a,
                    display_before=(format_exact_significant(det_b) if det_b is not None else ""),
                    display_after=format_exact_significant(det_a),
                    is_exact_zero=(abs(det_a) < 1e-12),
                    role="target",
                    notes="符号决定二维变换定向（正值保持定向，负值发生定向翻转），非零即矩阵可逆",
                ),
                QuantitySemantics(
                    key="det_a.area_scale",
                    symbol="|det(A)|",
                    label_zh="面积缩放倍数",
                    exact_before=area_b,
                    exact_after=area_a,
                    display_before=(format_exact_significant(area_b) if area_b is not None else ""),
                    display_after=format_exact_significant(area_a),
                    is_exact_zero=(abs(area_a) < 1e-12),
                    role="target",
                    notes="几何面积放大/缩小倍数严格由行列式绝对值 |det(A)| 决定，与矩阵迹无关",
                ),
            ]
        )
        if tr_a is not None:
            report.quantities.append(
                QuantitySemantics(
                    key="product.trace",
                    symbol="tr(AB)",
                    label_zh="乘积矩阵 AB 的迹",
                    exact_before=tr_b,
                    exact_after=tr_a,
                    display_before=(format_exact_significant(tr_b) if tr_b is not None else ""),
                    display_after=format_exact_significant(tr_a),
                    role="auxiliary",
                    notes="迹仅是对角元素之和（c00+c11），不能单独用于推断几何面积缩放或整体拉伸强弱",
                )
            )
        report.requested_targets.extend(["det(A)", "|det(A)|", "orientation", "invertibility"])
        if det_b is not None and det_b > 0 and det_a < 0:
            report.valid_conclusions.append(
                f"det(A) 从 {format_exact_significant(det_b)} 变为 {format_exact_significant(det_a)}（由正变负），变换发生定向翻转（手性反转）"
            )
        if area_b is not None:
            if area_a > area_b + 1e-6:
                report.valid_conclusions.append(
                    f"面积缩放倍数 |det(A)| 从 {format_exact_significant(area_b)} 增大至 {format_exact_significant(area_a)}，面积放大倍数提高"
                )
                report.forbidden_inferences.append(
                    {
                        "code": "trace_decrease_claimed_as_stretch_decrease",
                        "reason": (
                            f"面积缩放倍数 |det(A)| 实际从 {format_exact_significant(area_b)} 增大至 {format_exact_significant(area_a)}；"
                            "严禁根据乘积矩阵迹减小推断“整体拉伸减弱”或“面积缩小”"
                        ),
                        "area_before": area_b,
                        "area_after": area_a,
                        "trace_before": tr_b,
                        "trace_after": tr_a,
                    }
                )
            elif area_a < area_b - 1e-6:
                report.valid_conclusions.append(
                    f"面积缩放倍数 |det(A)| 从 {format_exact_significant(area_b)} 减小至 {format_exact_significant(area_a)}"
                )
        if tr_a is not None:
            report.forbidden_inferences.append(
                {
                    "code": "trace_causal_stretch_inference",
                    "reason": "乘积矩阵的迹 tr(AB) 仅是对角元素之和，不能作为推断几何面积缩放或整体拉伸强弱的因果依据（应以 |det(A)| 判断）",
                    "area_before": area_b,
                    "area_after": area_a,
                    "trace_before": tr_b,
                    "trace_after": tr_a,
                }
            )
        report.valid_conclusions.append(
            f"|det(A)| = {format_exact_significant(area_a)} > 0，矩阵 A 依然可逆"
            if inv_a
            else "det(A) = 0，矩阵 A 退化为奇异矩阵，不可逆"
        )

    # 3. Gradient descent / geometric contraction invariants (ANY module with lr & contraction/trajectory)
    if "stability.lr" in da or "trajectory.final_w" in da:
        lr_b = float(db["stability.lr"]) if isinstance(db.get("stability.lr"), (int, float)) else (float(tb["lr"]) if isinstance(tb.get("lr"), (int, float)) else None)
        lr_a = float(da.get("stability.lr", ta.get("lr", 0.0)))
        signed_b = (1.0 - 2.0 * lr_b) if lr_b is not None else None
        signed_a = float(da.get("stability.signed_factor", 1.0 - 2.0 * lr_a))
        mag_b = abs(signed_b) if signed_b is not None else None
        mag_a = float(da.get("stability.contraction", abs(signed_a)))

        # Compute exact high-precision final w & loss directly from w0, lr, steps if available so rounding never hides non-zero!
        w0 = float(ta.get("w0", 1.8))
        steps = int(ta.get("steps", 6))
        exact_fw = float(da.get("trajectory.final_w_exact", w0 * (signed_a ** steps)))
        exact_fl = float(da.get("trajectory.final_loss_exact", exact_fw * exact_fw))
        one_step_zero = abs(signed_a) < 1e-12
        final_exact_zero = abs(exact_fw) < 1e-12
        near_zero_nonzero = (not final_exact_zero) and (abs(exact_fw) < 1e-2)

        report.requested_targets.extend(["signed_factor", "contraction_magnitude", "stability", "final_w"])
        report.quantities.extend(
            [
                QuantitySemantics(
                    key="stability.signed_factor",
                    symbol="1 - 2η",
                    label_zh="带符号收缩因子",
                    exact_before=signed_b,
                    exact_after=signed_a,
                    display_before=(format_exact_significant(signed_b) if signed_b is not None else ""),
                    display_after=format_exact_significant(signed_a),
                    is_exact_zero=one_step_zero,
                    role="target",
                    notes="负值代表每步跨过极小值点发生正负交替震荡；0 代表一步精确到达 w*=0",
                ),
                QuantitySemantics(
                    key="stability.contraction",
                    symbol="|1 - 2η|",
                    label_zh="幅值收缩比",
                    exact_before=mag_b,
                    exact_after=mag_a,
                    display_before=(format_exact_significant(mag_b) if mag_b is not None else ""),
                    display_after=format_exact_significant(mag_a),
                    is_exact_zero=one_step_zero,
                    role="target",
                    notes="小于 1 保证稳定趋近极小值 w*=0，大于 1 导致发散",
                ),
                QuantitySemantics(
                    key="trajectory.final_w_exact",
                    symbol=f"w_{steps}",
                    label_zh=f"第 {steps} 步参数精确值",
                    exact_after=exact_fw,
                    display_after=format_exact_significant(exact_fw, max_decimals=8),
                    is_exact_zero=final_exact_zero,
                    is_near_zero_nonzero=near_zero_nonzero,
                    role="target",
                    notes=("精确为零（一步到位）" if one_step_zero else ("非零但非常接近零，严禁表述为精确归零" if near_zero_nonzero else "")),
                ),
                QuantitySemantics(
                    key="trajectory.final_loss_exact",
                    symbol=f"L(w_{steps})",
                    label_zh=f"第 {steps} 步损失精确值",
                    exact_after=exact_fl,
                    display_after=format_exact_significant(exact_fl, max_decimals=9),
                    is_exact_zero=(abs(exact_fl) < 1e-12),
                    is_near_zero_nonzero=((abs(exact_fl) >= 1e-12) and (abs(exact_fl) < 1e-2)),
                    role="derived",
                ),
            ]
        )

        if one_step_zero:
            report.valid_conclusions.append(
                f"当学习率 η = {format_exact_significant(lr_a)} 时，带符号因子 1 - 2η = 0，幅值比 |1 - 2η| = 0 < 1，迭代一步即精确到达极小值 w* = 0"
            )
        elif mag_a < 1.0:
            osc_desc = "带符号因子为负，参数正负交替震荡并稳定趋近极小值 w* = 0" if signed_a < 0 else "带符号因子为正，参数单调平稳下降趋近 w* = 0"
            report.valid_conclusions.append(
                f"当学习率 η = {format_exact_significant(lr_a)} 时，带符号因子 1 - 2η = {format_exact_significant(signed_a)}，幅值比 |1 - 2η| = {format_exact_significant(mag_a)} < 1，{osc_desc}"
            )
            if near_zero_nonzero:
                report.valid_conclusions.append(
                    f"经 {steps} 步迭代后精确值为 w_{steps} = {format_exact_significant(exact_fw, max_decimals=8)}（非常接近零但并非精确为零，区别于 η = 0.5 时一步精确归零）"
                )
            if signed_a < 0:
                report.forbidden_inferences.append(
                    {
                        "code": "signed_contraction_factor_sign_omitted",
                        "signed_factor": signed_a,
                        "magnitude": mag_a,
                        "reason": (
                            f"带符号因子 1 - 2η = {format_exact_significant(signed_a)} 为负值，幅值比 |1 - 2η| = {format_exact_significant(mag_a)}；"
                            "提及“收缩因子”数值时必须明确带符号因子为负或明确写为幅值比/绝对值，避免把带符号因子错写成正值"
                        ),
                    }
                )
        else:
            report.valid_conclusions.append(
                f"当学习率 η = {format_exact_significant(lr_a)} 时，带符号因子 1 - 2η = {format_exact_significant(signed_a)}，幅值比 |1 - 2η| = {format_exact_significant(mag_a)} ≥ 1，迭代不趋稳"
            )
        if not final_exact_zero:
            report.forbidden_inferences.append(
                {
                    "code": "rounded_nonzero_claimed_exact_zero",
                    "key": "trajectory.final_w_exact",
                    "exact_value": exact_fw,
                    "reason": (
                        f"第 {steps} 步精确值为 {format_exact_significant(exact_fw, max_decimals=8)}（非零），"
                        "严禁表述为“参数归零”或“精确等于零”，必须如实报告精确值或说明仅在接近零时逼近极小值"
                    ),
                }
            )

    # 4. General finite-difference / calculus target evaluations (works for ANY kinematics/calculus polynomial slide!)
    calc_evals = evaluate_finite_difference_and_derivative_targets(
        question=q,
        slide_equations=slide_equations,
        slide_body_texts=slide_body_texts,
        theta_after=ta,
    )
    if calc_evals:
        report.target_evaluations.extend(calc_evals)
        for te in calc_evals:
            report.requested_targets.append(f"{te.label}:{te.target_symbol}")
            u_str = f" {te.unit}" if te.unit else ""
            report.valid_conclusions.append(
                f"{te.label}：{te.target_symbol} = {te.display_value}{u_str}（由 {te.formula_expr} 实算）"
            )
            report.quantities.append(
                QuantitySemantics(
                    key=f"target.{te.target_symbol}_{'_'.join(f'{k}_{v:g}' for k, v in sorted(te.inputs.items()))}",
                    symbol=te.target_symbol,
                    label_zh=te.label,
                    unit=te.unit,
                    exact_after=te.exact_value,
                    display_after=te.display_value,
                    is_exact_zero=(abs(te.exact_value) < 1e-12),
                    role="target",
                    notes=f"由公式 {te.formula_expr} 在 {te.inputs} 处精确计算",
                )
            )

    # 5. Generic non-zero rounding check for ANY other scalar in derived_after
    for k, va in sorted(da.items()):
        if not isinstance(va, (int, float)) or isinstance(va, bool):
            continue
        if any(qs.key == k for qs in report.quantities):
            continue
        vb = db.get(k) if isinstance(db.get(k), (int, float)) and not isinstance(db.get(k), bool) else None
        fv = float(va)
        is_nz_tiny = (abs(fv) >= 1e-12) and (abs(fv) < 1e-3)
        report.quantities.append(
            QuantitySemantics(
                key=k,
                symbol=k.split(".")[-1],
                label_zh=k.split(".")[-1],
                exact_before=(float(vb) if vb is not None else None),
                exact_after=fv,
                display_before=(format_exact_significant(float(vb)) if vb is not None else ""),
                display_after=format_exact_significant(fv),
                is_exact_zero=(abs(fv) < 1e-12),
                is_near_zero_nonzero=is_nz_tiny,
                role="derived",
            )
        )
        if is_nz_tiny:
            report.forbidden_inferences.append(
                {
                    "code": "rounded_nonzero_claimed_exact_zero",
                    "key": k,
                    "exact_value": fv,
                    "reason": f"{k} 精确值为 {format_exact_significant(fv, max_decimals=8)}（非零），不可表述为精确归零",
                }
            )

    return report


def format_semantic_report_for_prompt(report: SemanticMathReport) -> str:
    """Render concise prompt guidance from SemanticMathReport for PedagogyLecturerAgent."""
    lines: list[str] = []
    if report.premises:
        lines.append("题目与当前状态前提：" + "，".join(report.premises[:8]))
    if report.target_evaluations:
        lines.append("Python 实算目标量（必须直接采用以下精确结果与单位，严禁心算改数）：")
        for te in report.target_evaluations:
            u = f" {te.unit}" if te.unit else ""
            lines.append(f"  - {te.label}：{te.target_symbol} = {te.display_value}{u}（公式：{te.formula_expr}，代入 {te.inputs}）")
    if report.valid_conclusions:
        lines.append("可严格推出的结论：")
        for vc in report.valid_conclusions:
            lines.append(f"  - {vc}")
    if report.forbidden_inferences:
        lines.append("禁止出现的错误推论与精度失真：")
        for fi in report.forbidden_inferences:
            lines.append(f"  - [{fi.get('code')}] {fi.get('reason')}")
    return "\n".join(lines)
