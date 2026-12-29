"""VisualCodeAgent: builds 4 generic primitives bound to D/R, Manim repair & trace logging."""
from __future__ import annotations

import ast
import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from smartcourse.agents.base import BaseAgent, LLMClient, extract_python_block
from smartcourse.agents.prompts import SYS_VISUAL_CODE
from smartcourse.contracts.dual_graph import TurnDiffResult
from smartcourse.contracts.primitives import (
    DirectedComputeGraph,
    Plane2DPlot,
    PrimitiveBase,
    StepTracePanel,
    StructuredTableMatrix,
)
from smartcourse.contracts.projector import format_slot_value
from smartcourse.runtime.layout_engine import LayoutSolution, build_ghost_delta, solve_layout
from smartcourse.runtime.rule_engine import RuleEngine
from smartcourse.schemas.models import ExecutableStateModule


@dataclass
class VisualPlan:
    primitives: list[PrimitiveBase]
    layout: LayoutSolution
    highlighted_elements: list[str]
    unchanged_elements: list[str]
    manim_code: str | None = None
    rule_passed: bool = True
    repair_attempts: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    wall_time_s: float = 0.0
    fallback_used: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_metadata(self) -> dict[str, Any]:
        return {
            "layout": self.layout.to_dict(),
            "highlighted_elements": self.highlighted_elements,
            "unchanged_elements": self.unchanged_elements,
            "primitive_kinds": {p.element_id: p.kind for p in self.primitives},
            "rule_passed": self.rule_passed,
            "repair_attempts": self.repair_attempts,
            "warnings": self.warnings,
        }


def build_primitives_from_state(
    module: ExecutableStateModule,
    diff: TurnDiffResult,
    bullets: list[str],
    prev_derived_d: dict[str, Any] | None = None,
    prev_theta: dict[str, Any] | None = None,
    evaluated_scenarios: list[dict[str, Any]] | None = None,
    semantic_report: Any | None = None,
) -> list[PrimitiveBase]:
    """Instantiate domain-agnostic primitives bound directly to D_t and R_t."""
    d = diff.derived_d
    r = diff.regimes_r
    hi_set = set(diff.highlighted_elements)
    ghost_d = build_ghost_delta(prev_derived_d or {}, d, diff.delta_d_keys)

    if module.domain == "neural_networks" and "sample_a.z" in d and "sample_b.z" in d:
        w = list(diff.theta_after.get("w", [0.6, 0.5, 0.4]))
        x_b = list(diff.theta_after.get("x_b", [0, 1, 0]))
        th = float(d.get("activate_b.th", diff.theta_after.get("theta", 1.0)))
        z_a = float(d["sample_a.z"])
        y_a = int(d["activate_a.y"])
        z_b = float(d["sample_b.z"])
        y_b = int(d["activate_b.y"])
        prev_th = float((prev_theta or {}).get("theta", th))
        w_changed = diff.delta_theta.get("w") is not None
        prev_w = (prev_theta or {}).get("w", w)
        hi_edges = [f"e{i+1}" for i in range(len(w)) if w_changed and i < len(prev_w) and abs(float(w[i]) - float(prev_w[i])) > 1e-6]

        graph_nodes = [
            {"id": f"x{i+1}", "label": f"x{i+1}={x_b[i]}", "layer": 0, "role": "input"}
            for i in range(len(w))
        ] + [
            {"id": "sum", "label": f"Σ={format_slot_value(z_b)}", "layer": 1, "role": "sum"},
            {"id": "act", "label": f"θ={format_slot_value(th)}", "layer": 2, "role": "act"},
            {"id": "out", "label": f"y={y_b}", "layer": 3, "role": "out"},
        ]
        graph_edges = [
            {"id": f"e{i+1}", "src": f"x{i+1}", "dst": "sum", "label": f"w{i+1}={format_slot_value(w[i])}"}
            for i in range(len(w))
        ] + [
            {"id": "e_sum", "src": "sum", "dst": "act", "label": ""},
            {"id": "e_act", "src": "act", "dst": "out", "label": ""},
        ]

        curve_pts = [(0.0, 0.0), (th, 0.0), (th, 1.0), (2.0, 1.0)]
        ref_pts = [(0.0, 0.0), (prev_th, 0.0), (prev_th, 1.0), (2.0, 1.0)] if abs(prev_th - th) > 1e-6 else []
        prev_za = float(ghost_d.get("sample_a.z", z_a))
        prev_ya = int(ghost_d.get("activate_a.y", y_a))
        prev_zb = float(ghost_d.get("sample_b.z", z_b))
        prev_yb = int(ghost_d.get("activate_b.y", y_b))

        scatter = [
            {"id": "A", "x": z_a, "y": float(y_a), "label": f"A({format_slot_value(z_a)},{y_a})", "changed": ("sample_a.z" in diff.delta_d_keys or "activate_a.y" in diff.delta_d_keys), "prev": (prev_za, float(prev_ya))},
            {"id": "B", "x": z_b, "y": float(y_b), "label": f"B({format_slot_value(z_b)},{y_b})", "changed": ("sample_b.z" in diff.delta_d_keys or "activate_b.y" in diff.delta_d_keys or "b_activated" in diff.delta_r_keys), "prev": (prev_zb, float(prev_yb))},
        ]

        is_incremental = bool(diff.delta_theta)
        th_changed = "theta" in diff.delta_theta
        cmp_a = "≥" if y_a else "<"
        cmp_b = "≥" if y_b else "<"
        hi_rows = [1] if (is_incremental and ("b_activated" in diff.delta_r_keys or "sample_b.z" in diff.delta_d_keys)) else ([0] if (is_incremental and "a_activated" in diff.delta_r_keys) else [])
        header = StepTracePanel(
            element_id="summary_panel",
            title="加权求和与阈值判定",
            steps=[f"w={w}，阈值 θ={format_slot_value(th)}；若 z≥θ 则 y=1，否则 y=0"],
            active_step_indices=[],
            highlighted=False,
            preferred_aspect=3.4,
            depends_on_keys=["rule_formula"],
        )
        neuron_hi = is_incremental and ("neuron_graph" in hi_set or w_changed)
        neuron = DirectedComputeGraph(
            element_id="neuron_graph",
            title="M-P 神经元（示例 B组）",
            subtitle=f"x={x_b}，z={format_slot_value(z_b)}",
            nodes=graph_nodes,
            edges=graph_edges,
            highlighted_nodes=(["sum", "out"] if (w_changed and "b_activated" in diff.delta_r_keys) else (["sum"] if w_changed else (["act"] if th_changed else []))),
            highlighted_edges=hi_edges,
            highlighted=neuron_hi,
            ghost_previous={"theta": prev_th, "w": prev_w} if (w_changed or abs(prev_th - th) > 1e-6) else None,
            depends_on_keys=["sample_a.z", "sample_b.z"],
        )
        plot_hi = is_incremental and ("step_curve" in hi_set or th_changed or bool(diff.delta_r_keys))
        plot = Plane2DPlot(
            element_id="step_curve",
            title="阶跃激活函数",
            x_range=(0.0, 2.0),
            y_range=(-0.15, 1.25),
            x_label="加权和 z",
            y_label="输出 y",
            curve_points=curve_pts,
            reference_curve_points=ref_pts,
            threshold_lines=[{"axis": "x", "value": th, "label": f"θ={format_slot_value(th)}", "prev": prev_th if abs(prev_th - th) > 1e-6 else None}],
            scatter_points=scatter,
            highlighted=plot_hi,
            ghost_previous={"theta": prev_th} if abs(prev_th - th) > 1e-6 else None,
            depends_on_keys=["activate_b.th", "a_activated", "b_activated"],
        )
        tbl_hi = is_incremental and ("compare_table" in hi_set or bool(diff.delta_r_keys))
        if evaluated_scenarios and len(evaluated_scenarios) >= 2:
            sc_rows = []
            for s_i, sc in enumerate(evaluated_scenarios, start=1):
                st_a = sc.get("theta_after") or {}
                sd_a = sc.get("derived_d") or {}
                sw = st_a.get("w", w)
                sth = float(sd_a.get("activate_b.th", st_a.get("theta", th)))
                sza, sya = float(sd_a.get("sample_a.z", z_a)), int(sd_a.get("activate_a.y", y_a))
                szb, syb = float(sd_a.get("sample_b.z", z_b)), int(sd_a.get("activate_b.y", y_b))
                sc_rows.append(
                    [
                        f"情形{s_i}",
                        f"w={sw}, θ={format_slot_value(sth)}",
                        f"A:{format_slot_value(sza)}→{sya}",
                        f"B:{format_slot_value(szb)}→{syb}",
                        f"A{'激活' if sya else '未激活'}/B{'激活' if syb else '未激活'}",
                    ]
                )
            tbl = StructuredTableMatrix(
                element_id="compare_table",
                title="多情形参数输出对照",
                headers=["情形", "参数配置", "样本A(z→y)", "样本B(z→y)", "激活状态"],
                rows=sc_rows,
                highlighted_rows=list(range(len(sc_rows))),
                highlighted_cells=[],
                highlighted=True,
                ghost_previous=ghost_d if ghost_d else None,
                preferred_aspect=3.1,
                depends_on_keys=["activate_a.y", "activate_b.y"],
            )
        else:
            tbl = StructuredTableMatrix(
                element_id="compare_table",
                title="两组输入计算对比",
                headers=["组别", "输入 x", "加权和 z", f"与 {format_slot_value(th)} 比较", "输出 y"],
                rows=[
                    ["A组", str(diff.theta_after.get("x_a", [1, 1, 0])), format_slot_value(z_a), f"{format_slot_value(z_a)} {cmp_a} {format_slot_value(th)}", str(y_a)],
                    ["B组", str(x_b), format_slot_value(z_b), f"{format_slot_value(z_b)} {cmp_b} {format_slot_value(th)}", str(y_b)],
                ],
                highlighted_rows=hi_rows,
                highlighted_cells=[(1, 4)] if (is_incremental and "b_activated" in diff.delta_r_keys) else [],
                highlighted=tbl_hi,
                ghost_previous=ghost_d if ghost_d else None,
                preferred_aspect=3.1,
                depends_on_keys=["activate_a.y", "activate_b.y"],
            )
        return [header, neuron, plot, tbl]

    if module.domain == "neural_networks_optimization" and "trajectory.ws" in d:
        lr = float(diff.theta_after.get("lr", 0.15))
        prev_lr = float((prev_theta or {}).get("lr", lr))
        ws = [float(v) for v in d["trajectory.ws"]]
        losses = [float(v) for v in d["trajectory.losses"]]
        signed_f = float(d.get("stability.signed_factor", 1.0 - 2.0 * lr))
        contr = float(d.get("stability.contraction", abs(signed_f)))
        fw_exact = float(d.get("trajectory.final_w_exact", ws[-1] if ws else 0.0))
        one_step_zero = abs(signed_f) < 1e-12
        near_zero_nz = (not one_step_zero) and (abs(fw_exact) >= 1e-12) and (abs(fw_exact) < 1e-2)
        osc = bool(r.get("oscillating", lr > 0.5))
        stable = bool(r.get("stable_decay", contr < 1.0))
        regime_zh = (
            "一步精确归零"
            if one_step_zero
            else ("发散增大" if not stable else ("震荡趋稳(接近零)" if (osc and near_zero_nz) else ("震荡趋稳" if osc else "单调趋稳")))
        )
        is_inc = bool(diff.delta_theta)
        lr_ch = "lr" in diff.delta_theta

        # Clip visual coordinates cleanly to [-2.6, 2.6] x [-0.3, 6.2] so diverging runs stay legible
        x_lim = 2.6
        y_lim = 6.2
        parabola_pts = [(round(-x_lim + 2.0 * x_lim * i / 36.0, 3), round(min(y_lim, (-x_lim + 2.0 * x_lim * i / 36.0) ** 2), 3)) for i in range(37)]
        traj_pts = [(round(max(-x_lim, min(x_lim, wx)), 3), round(min(y_lim, ly), 3)) for wx, ly in zip(ws[:5], losses[:5])]

        prev_ws = [float(v) for v in (prev_derived_d or {}).get("trajectory.ws", ws)]
        prev_ls = [float(v) for v in (prev_derived_d or {}).get("trajectory.losses", losses)]
        scatter_pts = []
        for idx_s in (0, 1, 2, len(ws) - 1):
            if idx_s >= len(ws):
                continue
            wx = max(-x_lim, min(x_lim, ws[idx_s]))
            ly = min(y_lim, losses[idx_s])
            pwx = max(-x_lim, min(x_lim, prev_ws[min(idx_s, len(prev_ws) - 1)]))
            ply = min(y_lim, prev_ls[min(idx_s, len(prev_ls) - 1)])
            tag_id = f"w{idx_s}" if idx_s < len(ws) - 1 else "w_end"
            scatter_pts.append(
                {
                    "id": tag_id,
                    "x": round(wx, 3),
                    "y": round(ly, 3),
                    "label": f"{tag_id}({format_slot_value(ws[idx_s])})",
                    "changed": bool(is_inc and idx_s > 0),
                    "prev": (round(pwx, 3), round(ply, 3)),
                }
            )

        header = StepTracePanel(
            element_id="summary_panel",
            title="梯度下降更新律与稳定性条件",
            steps=[
                f"L(w)=w²，w_(t+1)=(1-2η)w_t；η={format_slot_value(lr)}，带符号因子 1-2η={format_slot_value(signed_f)}，幅值比 |1-2η|={format_slot_value(contr)}（{regime_zh}）"
            ],
            active_step_indices=[0] if is_inc else [],
            highlighted=False,
            preferred_aspect=3.4,
            depends_on_keys=["stability.signed_factor", "stability.contraction"],
        )
        update_graph = DirectedComputeGraph(
            element_id="update_graph",
            title="单步梯度更新计算图",
            subtitle=f"w0={format_slot_value(ws[0])} → w1={format_slot_value(ws[1] if len(ws)>1 else ws[0])}",
            nodes=[
                {"id": "wt", "label": f"w0={format_slot_value(ws[0])}", "layer": 0, "role": "input"},
                {"id": "grad", "label": f"g={format_slot_value(2.0 * ws[0])}", "layer": 1, "role": "sum"},
                {"id": "step", "label": f"η={format_slot_value(lr)}", "layer": 2, "role": "act"},
                {"id": "wn", "label": f"w1={format_slot_value(ws[1] if len(ws)>1 else ws[0])}", "layer": 3, "role": "out"},
            ],
            edges=[
                {"id": "eg1", "src": "wt", "dst": "grad", "label": "2w"},
                {"id": "eg2", "src": "grad", "dst": "step", "label": f"-η·g"},
                {"id": "eg3", "src": "step", "dst": "wn", "label": "更新"},
            ],
            highlighted_nodes=["step", "wn"] if lr_ch else [],
            highlighted_edges=["eg2"] if lr_ch else [],
            highlighted=bool(lr_ch),
            ghost_previous={"lr": prev_lr} if abs(prev_lr - lr) > 1e-6 else None,
            depends_on_keys=["trajectory.ws"],
        )
        loss_plot = Plane2DPlot(
            element_id="loss_plot",
            title=f"损失曲线与迭代轨迹（{regime_zh}）",
            x_range=(-x_lim, x_lim),
            y_range=(-0.3, y_lim),
            x_label="参数 w",
            y_label="损失 L(w)",
            curve_points=traj_pts,
            reference_curve_points=parabola_pts,
            threshold_lines=[{"axis": "x", "value": 0.0, "label": "极小值 w*=0", "prev": None}],
            scatter_points=scatter_pts,
            highlighted=bool(is_inc),
            ghost_previous={"lr": prev_lr} if abs(prev_lr - lr) > 1e-6 else None,
            depends_on_keys=["trajectory.losses", "stable_decay", "oscillating"],
        )
        rows = []
        for idx_r in (0, 1, len(ws) - 1):
            if idx_r < len(ws):
                w_disp = format_slot_value(fw_exact) if idx_r == len(ws) - 1 else format_slot_value(ws[idx_r])
                l_disp = format_slot_value(float(d.get("trajectory.final_loss_exact", losses[idx_r]))) if idx_r == len(ws) - 1 else format_slot_value(losses[idx_r])
                rows.append([f"t={idx_r}", w_disp, l_disp, f"{format_slot_value(signed_f)} / {format_slot_value(contr)}", regime_zh])
        iter_tbl = StructuredTableMatrix(
            element_id="iter_table",
            title="梯度下降关键步数值对照",
            headers=["迭代步", "参数 w_t", "损失 L(w_t)", "1-2η / |1-2η|", "稳定状态"],
            rows=rows,
            highlighted_rows=[1, len(rows) - 1] if is_inc else [],
            highlighted_cells=[(len(rows) - 1, 4)] if (is_inc and bool(diff.delta_r_keys)) else [],
            highlighted=bool(is_inc and bool(diff.delta_r_keys)),
            preferred_aspect=3.1,
            depends_on_keys=["trajectory.final_w", "trajectory.final_loss"],
        )
        return [header, update_graph, loss_plot, iter_tbl]

    if module.domain == "probability_statistics" and "posterior.posterior" in d:
        pr = float(diff.theta_after.get("prior", 0.05))
        prev_pr = float((prev_theta or {}).get("prior", pr))
        se = float(diff.theta_after.get("sensitivity", 0.90))
        sp = float(diff.theta_after.get("specificity", 0.90))
        tp = float(d["joint.tp"])
        fp = float(d["joint.fp"])
        p_pos = float(d["joint.p_pos"])
        post = float(d["posterior.posterior"])
        prev_post = float((prev_derived_d or {}).get("posterior.posterior", post))
        maj = bool(r.get("majority_positive", post >= 0.5))
        is_inc = bool(diff.delta_theta)
        header = StepTracePanel(
            element_id="summary_panel",
            title="贝叶斯后验概率更新公式",
            steps=[f"P(患病|阳性)=TP/(TP+FP)={format_slot_value(tp)}/{format_slot_value(p_pos)}={format_slot_value(post)}（{'超半数' if maj else '不足半数'}）"],
            active_step_indices=[0] if is_inc else [],
            highlighted=False,
            preferred_aspect=3.4,
        )
        b_graph = DirectedComputeGraph(
            element_id="bayes_graph",
            title="先验到后验概率树",
            subtitle=f"先验={format_slot_value(pr)}，后验={format_slot_value(post)}",
            nodes=[
                {"id": "p", "label": f"先验={format_slot_value(pr)}", "layer": 0, "role": "input"},
                {"id": "tp", "label": f"TP={format_slot_value(tp)}", "layer": 1, "role": "sum"},
                {"id": "fp", "label": f"FP={format_slot_value(fp)}", "layer": 1, "role": "sum"},
                {"id": "post", "label": f"后验={format_slot_value(post)}", "layer": 2, "role": "out"},
            ],
            edges=[
                {"id": "eb1", "src": "p", "dst": "tp", "label": f"×{format_slot_value(se)}"},
                {"id": "eb2", "src": "p", "dst": "fp", "label": "1-特异"},
                {"id": "eb3", "src": "tp", "dst": "post", "label": "分子"},
                {"id": "eb4", "src": "fp", "dst": "post", "label": "分母"},
            ],
            highlighted_nodes=["p", "post"] if is_inc else [],
            highlighted_edges=["eb1", "eb3"] if is_inc else [],
            highlighted=is_inc,
        )
        # Prior -> Posterior curve for dynamic probability intuition
        curve_pts = [
            (round(0.01 + 0.59 * i / 24.0, 3), round(((0.01 + 0.59 * i / 24.0) * se) / max((0.01 + 0.59 * i / 24.0) * se + (1.0 - (0.01 + 0.59 * i / 24.0)) * (1.0 - sp), 1e-6), 3))
            for i in range(25)
        ]
        b_plot = Plane2DPlot(
            element_id="bayes_plot",
            title="先验与后验概率曲线",
            x_range=(0.0, 0.62),
            y_range=(0.0, 1.05),
            x_label="先验概率 P(D)",
            y_label="后验概率 P(D|+)",
            curve_points=curve_pts,
            reference_curve_points=[(0.0, 0.5), (0.62, 0.5)],
            threshold_lines=[{"axis": "x", "value": pr, "label": f"先验={format_slot_value(pr)}", "prev": prev_pr if abs(prev_pr - pr) > 1e-5 else None}],
            scatter_points=[
                {
                    "id": "Post",
                    "x": round(pr, 3),
                    "y": round(post, 3),
                    "label": f"后验({format_slot_value(pr)},{format_slot_value(post)})",
                    "changed": is_inc,
                    "prev": (round(prev_pr, 3), round(prev_post, 3)),
                }
            ],
            highlighted=is_inc,
        )
        b_tbl = StructuredTableMatrix(
            element_id="bayes_table",
            title="联合概率与后验对比",
            headers=["状态", "先验 P(D)", "真阳性 TP", "假阳性 FP", "后验 P(D|+)"],
            rows=[
                ["上一状态", format_slot_value(prev_pr), format_slot_value(round(prev_pr * se, 4)), format_slot_value(round((1.0 - prev_pr) * (1.0 - sp), 4)), format_slot_value(prev_post)],
                ["当前状态", format_slot_value(pr), format_slot_value(tp), format_slot_value(fp), format_slot_value(post)],
            ] if abs(prev_pr - pr) > 1e-5 else [
                ["当前状态", format_slot_value(pr), format_slot_value(tp), format_slot_value(fp), format_slot_value(post)]
            ],
            highlighted_cells=[(1 if abs(prev_pr - pr) > 1e-5 else 0, 4)] if (is_inc and "majority_positive" in diff.delta_r_keys) else [],
            highlighted=bool(is_inc and "majority_positive" in diff.delta_r_keys),
            preferred_aspect=3.1,
        )
        return [header, b_graph, b_plot, b_tbl]

    if module.domain == "linear_algebra" and "det_a.det" in d:
        a00 = float(diff.theta_after.get("a00", 1.2))
        a01 = float(diff.theta_after.get("a01", 0.5))
        a10 = float(diff.theta_after.get("a10", 0.8))
        a11 = float(diff.theta_after.get("a11", 1.5))
        det_v = float(d["det_a.det"])
        inv_ok = bool(r.get("a_invertible", abs(det_v) > 0.05))
        is_inc = bool(diff.delta_theta)
        orient_zh = "退化压扁（奇异）" if not inv_ok else ("定向翻转（反射）" if det_v < 0 else "保持定向")

        # Unit square vs transformed parallelogram A @ unit_square
        unit_sq = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.0)]
        p1 = (round(a00, 3), round(a10, 3))
        p2 = (round(a01, 3), round(a11, 3))
        p12 = (round(a00 + a01, 3), round(a10 + a11, 3))
        trans_poly = [(0.0, 0.0), p1, p12, p2, (0.0, 0.0)]
        prev_th = prev_theta or diff.theta_after
        prev_p1 = (round(float(prev_th.get("a00", a00)), 3), round(float(prev_th.get("a10", a10)), 3))
        prev_p2 = (round(float(prev_th.get("a01", a01)), 3), round(float(prev_th.get("a11", a11)), 3))
        all_xs = [pt[0] for pt in unit_sq + trans_poly]
        all_ys = [pt[1] for pt in unit_sq + trans_poly]
        x_lo, x_hi = min(-0.8, min(all_xs) - 0.6), max(2.6, max(all_xs) + 0.6)
        y_lo, y_hi = min(-0.8, min(all_ys) - 0.6), max(2.6, max(all_ys) + 0.6)

        det_prev = float((prev_derived_d or {}).get("det_a.det", det_v))
        area_prev = abs(det_prev)
        area_cur = float(d.get("det_a.area_scale", abs(det_v)))
        area_note = (
            f"面积倍数 |det(A)|：{format_slot_value(area_prev)} → {format_slot_value(area_cur)}"
            if abs(area_cur - area_prev) > 1e-6
            else f"面积倍数 |det(A)|={format_slot_value(area_cur)}"
        )
        header = StepTracePanel(
            element_id="summary_panel",
            title="二维矩阵线性变换与行列式面积",
            steps=[f"det(A)={format_slot_value(det_v)}，{area_note}（{orient_zh}，{'可逆' if inv_ok else '奇异'}）；tr(AB)={format_slot_value(d.get('product.trace', 0))}（非面积倍数）"],
            active_step_indices=[0] if is_inc else [],
            highlighted=False,
            preferred_aspect=3.4,
        )
        m_graph = DirectedComputeGraph(
            element_id="matrix_graph",
            title="基向量变换映射",
            subtitle=f"e1'={p1}, e2'={p2}",
            nodes=[
                {"id": "e1", "label": "e1=(1,0)", "layer": 0, "role": "input"},
                {"id": "e2", "label": "e2=(0,1)", "layer": 0, "role": "input"},
                {"id": "mat", "label": f"det={format_slot_value(det_v)}", "layer": 1, "role": "act"},
                {"id": "t1", "label": f"e1'({format_slot_value(a00)},{format_slot_value(a10)})", "layer": 2, "role": "out"},
                {"id": "t2", "label": f"e2'({format_slot_value(a01)},{format_slot_value(a11)})", "layer": 2, "role": "out"},
            ],
            edges=[
                {"id": "em1", "src": "e1", "dst": "mat", "label": "左乘A"},
                {"id": "em2", "src": "e2", "dst": "mat", "label": "左乘A"},
                {"id": "em3", "src": "mat", "dst": "t1", "label": "列1"},
                {"id": "em4", "src": "mat", "dst": "t2", "label": "列2"},
            ],
            highlighted_nodes=["mat", "t1", "t2"] if is_inc else [],
            highlighted=is_inc,
        )
        geo_plot = Plane2DPlot(
            element_id="geom_plot",
            title=f"单位正方形经矩阵 A 变换（{orient_zh}）",
            x_range=(round(x_lo, 2), round(x_hi, 2)),
            y_range=(round(y_lo, 2), round(y_hi, 2)),
            x_label="x",
            y_label="y",
            curve_points=trans_poly,
            reference_curve_points=unit_sq,
            threshold_lines=[],
            scatter_points=[
                {"id": "e1'", "x": p1[0], "y": p1[1], "label": f"e1'({format_slot_value(p1[0])},{format_slot_value(p1[1])})", "changed": is_inc, "prev": prev_p1},
                {"id": "e2'", "x": p2[0], "y": p2[1], "label": f"e2'({format_slot_value(p2[0])},{format_slot_value(p2[1])})", "changed": is_inc, "prev": prev_p2},
            ],
            highlighted=is_inc,
        )
        m_tbl = StructuredTableMatrix(
            element_id="matrix_table",
            title="矩阵乘积 C = A × B 与可逆性",
            headers=["行/指标", "第1列", "第2列", "行列式 det(A)", "几何判定"],
            rows=[
                ["C 第1行", format_slot_value(d["product.c00"]), format_slot_value(d["product.c01"]), format_slot_value(det_v), orient_zh],
                ["C 第2行", format_slot_value(d["product.c10"]), format_slot_value(d["product.c11"]), f"tr={format_slot_value(d['product.trace'])}", "可逆" if inv_ok else "奇异"],
            ],
            highlighted_cells=[(0, 3), (0, 4)] if is_inc else [],
            highlighted=is_inc,
            preferred_aspect=3.1,
        )
        return [header, m_graph, geo_plot, m_tbl]

    if module.domain == "algorithms_dp" and "dp_opt.dp_value" in d:
        cap = int(d["dp_opt.capacity"])
        dp_val = int(d["dp_opt.dp_value"])
        chosen = list(d.get("dp_opt.chosen_items", []))
        dp_tbl_raw = d.get("dp_opt.dp_table") or []
        g_val = int(d.get("greedy.greedy_value", dp_val))
        g_items = list(d.get("greedy.greedy_items", []))
        gap = int(d.get("greedy.gap", dp_val - g_val))
        ws = list(diff.theta_after.get("weights", [1, 3, 4]))
        vs = list(diff.theta_after.get("values", [12, 24, 28]))
        is_inc = bool(diff.delta_theta)
        cmp_msg = (
            f"动态规划最优={dp_val}（选物品{chosen}），贪心={g_val}（选物品{g_items}）——两者结果相等！"
            if gap == 0
            else f"动态规划最优={dp_val}（选物品{chosen}）高于贪心={g_val}（选物品{g_items}），差值={gap}"
        )
        header = StepTracePanel(
            element_id="summary_panel",
            title="0/1 背包动态规划状态转移与贪心对照",
            steps=[f"容量 W={cap}；{cmp_msg}"],
            active_step_indices=[0],
            highlighted=(gap == 0 or is_inc),
            preferred_aspect=3.4,
        )
        dp_graph = DirectedComputeGraph(
            element_id="knapsack_graph",
            title="物品选择与最优回溯",
            subtitle=f"W={cap}，最优总价值={dp_val}",
            nodes=[
                {"id": f"item{i+1}", "label": f"物{i+1}(w={ws[i]},v={vs[i]})", "layer": 0, "role": "input"}
                for i in range(min(3, len(ws)))
            ] + [
                {"id": "dp_res", "label": f"DP={dp_val}", "layer": 1, "role": "sum"},
                {"id": "gr_res", "label": f"贪心={g_val}", "layer": 2, "role": "out"},
            ],
            edges=[
                {"id": f"ek{i+1}", "src": f"item{i+1}", "dst": "dp_res", "label": "入选" if (i + 1) in chosen else "放弃"}
                for i in range(min(3, len(ws)))
            ] + [{"id": "ek_cmp", "src": "dp_res", "dst": "gr_res", "label": f"差={gap}"}],
            highlighted_nodes=[f"item{i}" for i in chosen] + ["dp_res"],
            highlighted_edges=[f"ek{i}" for i in chosen],
            highlighted=True,
        )
        # Format 2D DP table cleanly
        max_c_show = min(cap, 6)
        hdrs = ["阶段\\容量"] + [f"w={c}" for c in range(max_c_show + 1)]
        rows = []
        for i_row, row_vals in enumerate(dp_tbl_raw):
            lbl = "初始(0)" if i_row == 0 else f"物{i_row}(w={ws[i_row-1]},v={vs[i_row-1]})"
            rows.append([lbl] + [str(row_vals[c]) for c in range(min(len(row_vals), max_c_show + 1))])
        hi_cells = [(len(rows) - 1, max_c_show + 1)] if rows else []
        dp_tbl = StructuredTableMatrix(
            element_id="dp_table",
            title="0/1 背包二维 DP 状态表 dp[i][w]",
            headers=hdrs,
            rows=rows,
            highlighted_rows=[len(rows) - 1] if rows else [],
            highlighted_cells=hi_cells,
            highlighted=True,
            preferred_aspect=3.2,
        )
        return [header, dp_graph, dp_tbl]

    # Semantic Cartesian vector-basis visualization (reads vector_semantics from module.bindings — ZERO hardcoded variable names!)
    from smartcourse.runtime.validation_pipeline import humanize_math_key, strip_markdown_and_internal_tokens

    vec_sem = (module.bindings or {}).get("vector_semantics") if isinstance(module.bindings, dict) else None
    if isinstance(vec_sem, dict) and vec_sem.get("vectors"):
        is_inc = bool(diff.delta_d_keys)
        vecs_meta = vec_sem["vectors"]
        disp_meta = vec_sem.get("displacement")
        origin_tag = "【原题数据】" if vec_sem.get("data_origin") == "slide_original" else "【扩展示例参数】"

        def _signed_xy(vm: dict[str, Any]) -> tuple[float, float, float]:
            vals = []
            for pname, sgn in zip(vm["params"], vm["signs"]):
                raw_v = float(d.get(f"eval.{pname}", diff.theta_after.get(pname, 0.0)))
                vals.append(round(float(sgn) * raw_v, 4))
            xv0 = vals[0] if len(vals) > 0 else 0.0
            yv0 = vals[1] if len(vals) > 1 else 0.0
            zv0 = vals[2] if len(vals) > 2 else 0.0
            return xv0, yv0, zv0

        v0_meta = vecs_meta[0]
        x0, y0, z0 = _signed_xy(v0_meta)
        mag0 = float(d.get(v0_meta["mag_key"], 0.0))
        d_cos0 = [float(d.get(dk, 0.0)) for dk in v0_meta.get("dir_keys", [])]
        lim = max(5.0, abs(x0) + 2.0, abs(y0) + 2.0)

        sc_pts = [
            {"id": "O", "x": 0.0, "y": 0.0, "label": "O(0,0)", "changed": False},
            {
                "id": v0_meta["name"],
                "x": x0,
                "y": y0,
                "label": f"{v0_meta['name']}({format_slot_value(x0)},{format_slot_value(y0)}" + (f",{format_slot_value(z0)})" if len(v0_meta["axes"]) >= 3 else ")"),
                "changed": is_inc,
            },
        ]
        curve_pts = [(0.0, 0.0), (x0, y0)]
        ref_pts: list[tuple[float, float]] = []
        vec_desc = (
            f"{origin_tag} |{v0_meta['name']}| = {format_slot_value(mag0)}，"
            f"方向余弦=({', '.join(format_slot_value(c) for c in d_cos0)})"
        )
        if isinstance(disp_meta, dict) and len(vecs_meta) >= 2:
            v1_meta = vecs_meta[1]
            x1, y1, z1 = _signed_xy(v1_meta)
            disp_mag = float(d.get(disp_meta["mag_key"], 0.0))
            lim = max(lim, abs(x1) + 2.0, abs(y1) + 2.0)
            ref_pts = [(0.0, 0.0), (x1, y1)]
            sc_pts.append(
                {
                    "id": v1_meta["name"],
                    "x": x1,
                    "y": y1,
                    "label": f"{v1_meta['name']}(|{disp_meta['name']}|={format_slot_value(disp_mag)})",
                    "changed": is_inc,
                }
            )
            vec_desc += f"；{disp_meta['name']} 模长 = {format_slot_value(disp_mag)}"

        clean_bullets = [strip_markdown_and_internal_tokens(str(b)) for b in (bullets or [])]
        header = StepTracePanel(
            element_id="summary_panel",
            title=f"正交单位基矢分解、模长与方向 {origin_tag}",
            steps=clean_bullets or [vec_desc],
            active_step_indices=[0] if is_inc else [],
            highlighted=bool(diff.delta_d_keys),
            preferred_aspect=3.4,
        )
        ax_x = v0_meta["axes"][0] if len(v0_meta["axes"]) > 0 else "x"
        ax_y = v0_meta["axes"][1] if len(v0_meta["axes"]) > 1 else "y"
        vec_plot = Plane2DPlot(
            element_id="vector_plot",
            title=f"矢量在 {ax_x}{ax_y} 平面投影（单位基矢正交）",
            x_range=(-round(lim * 0.25, 1), round(lim, 1)),
            y_range=(-round(lim * 0.25, 1), round(lim, 1)),
            x_label=f"{ax_x} (基矢 i)",
            y_label=f"{ax_y} (基矢 j)",
            curve_points=curve_pts,
            reference_curve_points=ref_pts,
            threshold_lines=[],
            scatter_points=sc_pts,
            highlighted=is_inc,
        )
        # Prioritize difference magnitude, vector magnitudes, direction cosines, and changed keys
        ordered_keys = sorted(
            d.keys(),
            key=lambda k: (0 if "delta_mag" in k else (1 if k.endswith("_mag") else (2 if "_dir_" in k else 3)), k),
        )[:9]
        rows = [
            [humanize_math_key(k), format_slot_value(d[k]), "变更" if k in diff.delta_d_keys else "沿用"]
            for k in ordered_keys
        ]
        hi_rows = [i for i, row in enumerate(rows) if row[2] == "变更"]
        table = StructuredTableMatrix(
            element_id="state_table",
            title=f"矢量分量、方向余弦与模长 {origin_tag}",
            headers=["物理量", "数值", "状态"],
            rows=rows,
            highlighted_rows=hi_rows,
            highlighted=bool(hi_rows),
            ghost_previous=ghost_d if ghost_d else None,
        )
        return [header, vec_plot, table]

    # Generic STEM visual synthesis: StepTracePanel + auto-swept Plane2DPlot (or DirectedComputeGraph) + StructuredTableMatrix
    rep_d = semantic_report.to_dict() if (semantic_report is not None and hasattr(semantic_report, "to_dict")) else (semantic_report if isinstance(semantic_report, dict) else None)
    sem_tes = list(rep_d.get("target_evaluations") or []) if isinstance(rep_d, dict) else []
    if sem_tes:
        def _pretty_formula(raw: str) -> str:
            s = str(raw or "实算").strip()
            s = re.sub(r"\bdelta_([a-zA-Z])\b", r"Δ\1", s)
            s = s.replace("**2", "²").replace("**3", "³")
            s = re.sub(r"(\d)\*([a-zA-ZΔ])", r"\1\2", s)
            s = re.sub(r"([a-zA-Z])\*([a-zA-ZΔ])", r"\1·\2", s)
            return s

        rows = [
            [
                str(te.get("label") or te.get("target_symbol")),
                f"{te.get('display_value')}{(' ' + str(te.get('unit'))) if te.get('unit') else ''}",
                _pretty_formula(str(te.get("formula_expr") or "实算")),
            ]
            for te in sem_tes[:8]
        ]
        hi_rows = list(range(len(rows)))
        table_headers = ["计算目标与条件", "Python 实算值", "对应公式"]
        table_title = "目标量实算对照"
    else:
        rows = [
            [humanize_math_key(k), format_slot_value(d[k]), "变更" if k in diff.delta_d_keys else "沿用"]
            for k in sorted(d.keys())[:8]
        ]
        hi_rows = [i for i, row in enumerate(rows) if row[2] == "变更"]
        table_headers = ["物理量", "数值", "状态"]
        table_title = "核心状态数值"
    clean_bullets = [strip_markdown_and_internal_tokens(str(b)) for b in (bullets or [])]
    step_panel = StepTracePanel(
        element_id="summary_panel",
        title="核心公式与状态追踪",
        steps=clean_bullets or ["按当前参数实时计算关键状态量"],
        active_step_indices=[0] if (diff.delta_d_keys or sem_tes) else [],
        highlighted=bool(diff.delta_r_keys or sem_tes),
        preferred_aspect=3.2,
    )
    table = StructuredTableMatrix(
        element_id="state_table",
        title=table_title,
        headers=table_headers,
        rows=rows,
        highlighted_rows=hi_rows,
        highlighted=bool(hi_rows),
        ghost_previous=ghost_d if ghost_d else None,
    )

    # Attempt fast domain-agnostic 1D parameter curve sweep using the compiled Python kernel
    extra_prim: PrimitiveBase | None = None
    try:
        from smartcourse.contracts.dual_graph import DualGraphKernel

        num_params = [
            pk
            for pk, pmeta in (module.params_schema or {}).items()
            if isinstance(diff.theta_after.get(pk), (int, float))
            and not isinstance(diff.theta_after.get(pk), bool)
            and isinstance(pmeta, dict)
        ]
        # Pick primary computed output key distinct from swept input parameter (prefer actually intervened param in delta_theta!)
        if num_params:
            intervened_num = [pk for pk in num_params if pk in (diff.delta_theta or {})]
            p0 = intervened_num[0] if intervened_num else num_params[0]
            out_cands = [
                dk
                for dk, dv in d.items()
                if isinstance(dv, (int, float))
                and not isinstance(dv, bool)
                and dk != f"eval.{p0}"
                and not dk.endswith(f".{p0}")
            ]
            # Prioritize genuine derived quantities (mag/delta/norm/result/loss/posterior) over pass-through echoes like r1.x
            def _out_priority(k_name: str) -> tuple[int, str]:
                kl = k_name.lower()
                if "delta" in kl or kl.startswith("dr.") or kl.endswith("mag"):
                    return (0 if ("delta" in kl or kl.startswith("dr.")) else 1, k_name)
                if any(tok in kl for tok in ("norm", "result", "loss", "posterior", "det", "value", "speed", "vel", "acc", "dist")):
                    return (2, k_name)
                if re.search(r"\.[xyz]$", kl):
                    return (4, k_name)
                return (3, k_name)

            out_cands.sort(key=_out_priority)
            if out_cands:
                v0 = float(diff.theta_after[p0])
                pmeta = module.params_schema.get(p0) or {}
                lo_lim = float(pmeta["min"]) if isinstance(pmeta.get("min"), (int, float)) else None
                hi_lim = float(pmeta["max"]) if isinstance(pmeta.get("max"), (int, float)) else None
                span = max(2.0, abs(v0) * 1.2)
                x_lo = max(0.0, v0 - span) if v0 >= 0.0 else (v0 - span)
                x_hi = v0 + span
                if lo_lim is not None:
                    x_lo = max(lo_lim, x_lo)
                if hi_lim is not None:
                    x_hi = min(hi_lim, x_hi)
                if x_hi > x_lo + 1e-4:
                    k_sw = DualGraphKernel(module)
                    k_sw.initialize()
                    base_th = dict(diff.theta_after)
                    sweep_cache: list[tuple[float, dict[str, Any]]] = []
                    for si in range(25):
                        xv = round(x_lo + (x_hi - x_lo) * si / 24.0, 4)
                        try:
                            st_th = dict(base_th)
                            st_th[p0] = xv
                            sw_d, _ = k_sw.evaluate_pure(st_th)
                            sweep_cache.append((xv, sw_d))
                        except Exception:
                            continue
                    # Pick the highest-priority candidate that genuinely varies and is NOT a trivial y == x identity echo
                    chosen_yk: str | None = None
                    chosen_pts: list[tuple[float, float]] = []
                    for cand_yk in out_cands:
                        pts_c = [
                            (xv, round(float(sw_d[cand_yk]), 4))
                            for xv, sw_d in sweep_cache
                            if isinstance(sw_d.get(cand_yk), (int, float)) and math.isfinite(float(sw_d[cand_yk]))
                        ]
                        if len(pts_c) < 8:
                            continue
                        ys_c = [pt[1] for pt in pts_c]
                        if max(ys_c) - min(ys_c) <= 1e-4:
                            continue
                        is_identity = all(abs(pt[1] - pt[0]) <= 1e-3 for pt in pts_c)
                        if not is_identity:
                            chosen_yk = cand_yk
                            chosen_pts = pts_c
                            break
                        if chosen_yk is None:
                            chosen_yk = cand_yk
                            chosen_pts = pts_c
                    if chosen_yk is not None and len(chosen_pts) >= 8:
                        yk = chosen_yk
                        pts = chosen_pts
                        y0 = float(d[yk])
                        ys_all = [pt[1] for pt in pts]
                        ymin, ymax = min(ys_all), max(ys_all)
                        if ymax - ymin > 1e-4:
                            ypad = max(0.5, (ymax - ymin) * 0.16)
                            p_lbl = humanize_math_key(f"eval.{p0}")
                            y_lbl = humanize_math_key(yk)
                            sc_pts = [
                                {
                                    "id": "cur",
                                    "x": round(v0, 4),
                                    "y": round(y0, 4),
                                    "label": f"({format_slot_value(v0)}, {format_slot_value(y0)})",
                                    "changed": bool(diff.delta_d_keys),
                                }
                            ]
                            extra_prim = Plane2DPlot(
                                element_id="auto_param_curve",
                                title=f"函数变化关系：{y_lbl} 随 {p_lbl} 变化",
                                x_range=(round(x_lo, 2), round(x_hi, 2)),
                                y_range=(round(ymin - ypad, 2), round(ymax + ypad, 2)),
                                x_label=p_lbl,
                                y_label=y_lbl,
                                curve_points=pts,
                                threshold_lines=[{"axis": "x", "value": round(v0, 4), "label": f"{p0}={format_slot_value(v0)}", "prev": None}],
                                scatter_points=sc_pts,
                                highlighted=bool(diff.delta_d_keys),
                            )
                            # Enrich sparse tables (<=3 scalar rows) only when semantic target evaluations are absent
                            if len(rows) <= 3 and not sem_tes:
                                raw_cands = [pts[i] for i in sorted({0, len(pts) // 4, (3 * len(pts)) // 4, len(pts) - 1})]
                                dedup_pts = [(sx, sy) for sx, sy in raw_cands if abs(sx - v0) > max(0.15, (x_hi - x_lo) / 14.0)]
                                merged_pts = sorted(dedup_pts + [(round(v0, 4), round(y0, 4))], key=lambda pair: pair[0])
                                s_rows = []
                                s_hi: list[int] = []
                                for sx, sy in merged_pts:
                                    is_cur = abs(sx - round(v0, 4)) < 1e-6
                                    if is_cur:
                                        s_hi.append(len(s_rows))
                                    s_rows.append([f"{p_lbl} = {format_slot_value(sx)}", format_slot_value(sy), "当前点" if is_cur else "采样点"])
                                table = StructuredTableMatrix(
                                    element_id="state_table",
                                    title=f"核心状态与采样对照（{y_lbl}）",
                                    headers=[f"参数 {p_lbl}", f"计算值 {y_lbl}", "状态"],
                                    rows=s_rows,
                                    highlighted_rows=s_hi,
                                    highlighted=True,
                                    ghost_previous=ghost_d if ghost_d else None,
                                )
    except Exception:
        extra_prim = None

    if extra_prim is None:
        # Build clean structural compute-flow graph from module parameters -> kernel -> outputs
        in_nodes = [
            {"id": f"in_{i}", "label": f"{pk}={format_slot_value(diff.theta_after.get(pk))}", "layer": 0, "role": "input"}
            for i, pk in enumerate(list((module.params_schema or {}).keys())[:3])
        ]
        if not in_nodes:
            in_nodes = [{"id": "in_0", "label": "输入参数", "layer": 0, "role": "input"}]
        out_keys = [k for k in sorted(d.keys()) if not any(k == f"eval.{pk}" for pk in (module.params_schema or {}))][:2] or sorted(d.keys())[:2]
        out_nodes = [
            {"id": f"out_{i}", "label": f"{humanize_math_key(ok)[:8]}={format_slot_value(d[ok])}", "layer": 2, "role": "act"}
            for i, ok in enumerate(out_keys)
        ]
        g_nodes = in_nodes + [{"id": "fn_core", "label": "可执行方程计算", "layer": 1, "role": "act"}] + out_nodes
        g_edges = [
            {"id": f"ei_{i}", "src": nd["id"], "dst": "fn_core", "label": "代入"}
            for i, nd in enumerate(in_nodes)
        ] + [
            {"id": f"eo_{i}", "src": "fn_core", "dst": nd["id"], "label": "求得"}
            for i, nd in enumerate(out_nodes)
        ]
        extra_prim = DirectedComputeGraph(
            element_id="auto_compute_flow",
            title="可执行参数与计算依赖图",
            nodes=g_nodes,
            edges=g_edges,
            highlighted_nodes=[nd["id"] for nd in out_nodes],
            highlighted_edges=[f"eo_{i}" for i in range(len(out_nodes))],
            highlighted=bool(diff.delta_d_keys),
        )
    return [step_panel, extra_prim, table]


class VisualCodeAgent(BaseAgent):
    name = "VisualCodeAgent"
    system_prompt = SYS_VISUAL_CODE

    def assess_visual_requirements(
        self,
        *,
        is_insert: bool,
        slide_type: str,
        has_executable_module: bool,
        has_parameter_delta: bool,
        eq_count: int = 0,
        body_count: int = 0,
        num_derived_keys: int = 0,
        is_multi_scenario: bool = False,
    ) -> dict[str, Any]:
        """Pre-schedule visual requirements proposal fed into global DAG+DP BEFORE rendering (P0-4)."""
        needs_morph = bool(is_insert and has_executable_module and (has_parameter_delta or is_multi_scenario))
        needs_stepwise = bool((not needs_morph) and (eq_count >= 1 or body_count >= 3 or slide_type in ("table", "formula", "example")))
        needs_custom = bool(needs_morph)
        # Visual complexity score in [0.6, 4.0] combining equations, derived state variables, and morphing demand
        v_comp = round(
            min(
                4.0,
                max(
                    0.6,
                    0.55 + 0.30 * eq_count + 0.10 * body_count + 0.08 * min(num_derived_keys, 12) + (0.75 if needs_morph else 0.0),
                ),
            ),
            2,
        )
        min_fps = 18 if needs_morph else (12 if needs_stepwise else 0)
        layout_needs = (
            "split_curve_and_state_table"
            if needs_morph
            else ("concept_flow_and_formula_table" if is_insert else "original_slide_above_subtitle_band")
        )
        return {
            "visual_complexity": v_comp,
            "needs_continuous_morph": needs_morph,
            "needs_stepwise": needs_stepwise,
            "needs_custom_code": needs_custom,
            "min_required_fps": min_fps,
            "layout_needs": layout_needs,
        }

    def __init__(
        self,
        llm: LLMClient | None = None,
        rule_engine: RuleEngine | None = None,
        trace_jsonl_path: Path | str | None = None,
    ) -> None:
        super().__init__(llm=llm)
        self.rule_engine = rule_engine or RuleEngine()
        self.trace_jsonl_path = Path(trace_jsonl_path) if trace_jsonl_path else None
        if self.trace_jsonl_path is not None:
            self.trace_jsonl_path.parent.mkdir(parents=True, exist_ok=True)

    def _append_trace(self, entry: dict[str, Any]) -> None:
        if self.trace_jsonl_path is None:
            return
        with self.trace_jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def plan_visual(
        self,
        module: ExecutableStateModule,
        diff: TurnDiffResult,
        bullets: list[str],
        safe_zone_norm: list[float] | None = None,
        prev_boxes_norm: dict[str, list[float]] | None = None,
        prev_derived_d: dict[str, Any] | None = None,
        prev_theta: dict[str, Any] | None = None,
        frame_height_px: int = 720,
        generate_custom_manim: bool = False,
        evaluated_scenarios: list[dict[str, Any]] | None = None,
        strict_live_llm: bool = False,
        semantic_report: Any | None = None,
    ) -> VisualPlan:
        prims = build_primitives_from_state(
            module,
            diff,
            bullets,
            prev_derived_d,
            prev_theta,
            evaluated_scenarios=evaluated_scenarios,
            semantic_report=semantic_report,
        )
        all_ids = {p.element_id for p in prims}
        highlighted = [p.element_id for p in prims if p.highlighted]
        unchanged = sorted(all_ids - set(highlighted))

        layout = solve_layout(
            prims,
            safe_zone_norm=safe_zone_norm,
            prev_boxes_norm=prev_boxes_norm,
            unchanged_ids=set(unchanged),
            frame_height_px=frame_height_px,
        )

        code: str | None = None
        rule_ok = True
        repairs = 0
        prompt_t, comp_t, wall_s = 0, 0, 0.0
        fb = False
        warnings: list[str] = []

        if generate_custom_manim and self.llm is not None and self.llm.enabled:
            sc_hint = ""
            if evaluated_scenarios and len(evaluated_scenarios) >= 2:
                sc_hint = f"多情形对照全部结果（必须在画面中同时展示全部情形，不得漏掉任一情形）：{json.dumps(evaluated_scenarios, ensure_ascii=False)}\n"
            usr = (
                f"领域：{module.domain}\n"
                f"变更前参数 theta_before：{json.dumps(prev_theta or {}, ensure_ascii=False)}\n"
                f"变更后参数 theta_after：{json.dumps(diff.theta_after, ensure_ascii=False)}\n"
                f"变更前数值 D_before：{json.dumps(prev_derived_d or {}, ensure_ascii=False)}\n"
                f"变更后数值 D：{json.dumps(diff.derived_d, ensure_ascii=False)}\n"
                f"{sc_hint}"
                f"排版框（归一化）：{json.dumps(layout.boxes_norm, ensure_ascii=False)}\n"
                "运行环境已在文件顶部自动注入原课件底图、主题色常量（THEME_BG_HEX, PRIMARY, TITLE_C, ACCENT, AMBER, INK, MINT, LAV, ICE, HDR）、"
                "以及已绑定当前计算结果 D_t 与原课件排版的组件构建函数 build_plan_components(self)：\n"
                "  comps = build_plan_components(self) 返回字典，含：\n"
                "  - comps['title']（原课件标题）、comps['tracked']（各组件 VGroup 字典，如 summary_panel / neuron_graph / step_curve / compare_table 等）\n"
                "  - comps['play_stage1'](self, rt=0.85)：渐入公式条与计算图并圈出变化边/节点\n"
                "  - comps['play_stage2'](self, rt=1.45)：渐入坐标系并平滑演示阈值线滑移/曲线/散点变化与闪光提示\n"
                "  - comps['play_stage3'](self, rt=0.80)：渐入对比结果表（含多情形对照行）并高亮翻转单元格\n"
                "  - comps['wait_until'](self, t_s)：按实测语音节拍 MEASURED_BEAT_ENDS 与 TARGET_DURATION_S 对齐停顿\n"
                "硬性规范（运行后将自动做逐文字外接框重叠、对比度、画面空白度与裁剪检测，违反即打回）：\n"
                "1. 必须定义 class SmartScene(Scene)，在 construct(self) 中调用 comps = build_plan_components(self) 编排分阶段教学动效（依次执行 play_stage1 / play_stage2 / play_stage3 并按 MEASURED_BEAT_ENDS 对齐节奏），严禁重定义 smart_table 或覆盖 TARGET_DURATION_S。\n"
                "2. 可在关键翻转处用 Circumscribe / Flash 强化 comps['tracked'] 中的重点组件，禁止使用 GRAY_B/LIGHT_GRAY/WHITE 等低对比度浅灰文字，禁止画白色大卡片外壳。\n"
                "3. 严禁在 build_plan_components(self) 之外新建任何悬浮 Text(...) 或使用 to_edge(DOWN) 叠加文字条（所有核心数值、图元与对比表均已由内置组件完成无重叠排版），严禁打印英文变量名（z_a、z_b、out_A、before、after、a_activated、same_decision、margin）及禁用词；如需视觉强调请仅使用 SurroundingRectangle / Circumscribe / Flash 作用在 comps['tracked'] 内的组件上。\n"
                "4. 禁止使用 MathTex、Tex、RoundedRectangle、get_axis_labels、Indicate(..., rate_func=smooth)。代码精简在 55 行以内并完整闭合 ```python ... ```。\n"
                "请只输出单个 Python 代码块。"
            )
            last_code = ""
            for attempt in range(3):
                try:
                    raw, u = self.llm.chat(self.system_prompt, usr, temperature=0.15, max_tokens=3600)
                    prompt_t += u.prompt_tokens
                    comp_t += u.completion_tokens
                    wall_s = round(wall_s + u.wall_time_s, 4)
                    cand = extract_python_block(raw)
                    syntax_err = ""
                    try:
                        ast.parse(cand)
                        if "class SmartScene" not in cand:
                            syntax_err = "缺少 class SmartScene(Scene) 定义"
                        elif "build_plan_components" in cand and ("Text(" in cand or "to_edge(DOWN" in cand):
                            syntax_err = (
                                "禁止在 build_plan_components(self) 之外新建悬浮 Text(...) 或 to_edge(DOWN) 文字条"
                                "（所有公式、图示与对比表已由内置组件无重叠排版）；请删除额外 Text(...)，"
                                "仅用 play_stage1/play_stage2/play_stage3/wait_until 与 SurroundingRectangle/Circumscribe/Flash 编排动画"
                            )
                        elif "build_plan_components" in cand and any(st not in cand for st in ("play_stage1", "play_stage2", "play_stage3")):
                            syntax_err = (
                                "调用 build_plan_components(self) 时必须完整依次调用 play_stage1、play_stage2、play_stage3，"
                                "严禁省略右侧状态数值表（play_stage3）或曲线图（play_stage2）"
                            )
                    except SyntaxError as exc:
                        syntax_err = f"SyntaxError 第 {exc.lineno} 行：{exc.msg}"
                    chk = self.rule_engine.check_code(cand)
                    if chk.passed and not syntax_err:
                        if last_code:
                            self.rule_engine.record_l0_pair(last_code, cand, "rule_repair_passed")
                        code = cand
                        rule_ok = True
                        self._append_trace({"domain": module.domain, "attempt": attempt, "passed": True, "code": cand})
                        break
                    last_code = cand
                    repairs += 1
                    rule_ok = False
                    v_list = list(chk.violations) + ([{"rule_id": "syntax", "hint": syntax_err}] if syntax_err else [])
                    self._append_trace({"domain": module.domain, "attempt": attempt, "passed": False, "violations": v_list, "code": cand})
                    hints = "; ".join(v["hint"] for v in v_list)
                    usr = f"上一次代码未通过语法或静态规则检查：{hints}\n请精简在 85 行以内并修复后重新输出完整的单个 Python 代码块。\n原代码：\n```python\n{cand[-2000:]}\n```"
                except Exception as exc:
                    fb = True
                    warnings.append(f"LLM custom Manim generation error: {type(exc).__name__}")
                    if strict_live_llm:
                        raise RuntimeError(f"VisualCodeAgent strict live LLM custom Manim error: {exc}") from exc
                    break
            if code is None and strict_live_llm:
                fb = True
                raise RuntimeError("VisualCodeAgent strict live LLM failed to produce valid Manim code after 3 attempts")

        return VisualPlan(
            primitives=prims,
            layout=layout,
            highlighted_elements=highlighted,
            unchanged_elements=unchanged,
            manim_code=code,
            rule_passed=rule_ok,
            repair_attempts=repairs,
            prompt_tokens=prompt_t,
            completion_tokens=comp_t,
            wall_time_s=wall_s,
            fallback_used=fb,
            warnings=warnings,
        )

    def repair_manim_runtime_error(
        self,
        failed_code: str,
        stderr_text: str,
        domain: str,
    ) -> tuple[str | None, int, int]:
        """Feed real Manim 0.19.0 runtime traceback back to VisualCodeAgent for bounded repair."""
        if self.llm is None or not self.llm.enabled:
            return None, 0, 0
        usr = (
            f"领域：{domain}\n"
            f"以下 Manim 0.19.0 脚本在实际渲染或几何/视觉审计中未通过，具体问题如下：\n{stderr_text[-1600:]}\n\n"
            f"原脚本：\n```python\n{failed_code}\n```\n"
            "请针对上述问题修复：\n"
            "- 若报错包含 text_overlap 或 text_clipped，请直接删除你在 build_plan_components(self) 之外额外添加的全部悬浮 Text(...) 和 to_edge(DOWN) 文字条，只保留 play_stage1 / play_stage2 / play_stage3 / wait_until 以及 SurroundingRectangle / Circumscribe / Flash 高亮动效；\n"
            "- 在 class SmartScene(Scene) 的 construct(self) 中必须完整依次调用 build_plan_components(self) 的 play_stage1、play_stage2 与 play_stage3 及 wait_until，严禁通过删除 play_stage3（右侧状态数值表）来简化画面；\n"
            "- 严禁重定义 smart_table 或覆盖 TARGET_DURATION_S，严禁使用 GRAY_B/LIGHT_GRAY/WHITE 等低对比度浅灰文字；\n"
            "- 严禁打印内部代码变量名（z_a、z_b、out_A、before、after、a_activated、same_decision、margin），禁止 MathTex/Tex/RoundedRectangle/get_axis_labels；\n"
            "- 代码精简在 55 行以内，只输出修复后的单个完整 Python 代码块。"
        )
        try:
            raw, u = self.llm.chat(self.system_prompt, usr, temperature=0.1, max_tokens=3600)
            cand = extract_python_block(raw)
            ast.parse(cand)
            chk = self.rule_engine.check_code(cand)
            if "build_plan_components" in cand and ("Text(" in cand or "to_edge(DOWN" in cand):
                return None, u.prompt_tokens, u.completion_tokens
            if "build_plan_components" in cand and any(st not in cand for st in ("play_stage1", "play_stage2", "play_stage3")):
                return None, u.prompt_tokens, u.completion_tokens
            if chk.passed and "class SmartScene" in cand:
                return cand, u.prompt_tokens, u.completion_tokens
            return None, u.prompt_tokens, u.completion_tokens
        except Exception:
            return None, 0, 0

    def inspect_question_bridge_visual(
        self,
        *,
        bridge_png: Path | str,
        theme: Any,
        visual_transition_mode: str,
        bridge_text: str,
        slide_title: str,
    ) -> dict[str, Any]:
        """Inspect the rendered teacher question-bridge keyframe for theme, subtitle contrast, and occlusion."""
        from smartcourse.runtime.visual_gate import (
            _check_occluded_solid_highlight,
            _check_subtitle_style_fidelity,
        )
        from PIL import Image
        import numpy as np

        p = Path(bridge_png)
        if not p.is_file():
            return {
                "passed": False,
                "visual_transition_mode": visual_transition_mode,
                "violations": ["bridge_keyframe_missing"],
                "checks": {},
            }
        arr = np.array(Image.open(p).convert("RGB"), dtype=np.uint8)
        contract = theme.get_style_contract() if hasattr(theme, "get_style_contract") else {}
        ok_sub, info_sub, v_sub = _check_subtitle_style_fidelity(arr, contract, expect_subtitle=bool(bridge_text.strip()))
        ok_occ, info_occ, v_occ = _check_occluded_solid_highlight(arr)
        viols = list(v_sub) + list(v_occ)
        return {
            "passed": len(viols) == 0,
            "visual_transition_mode": visual_transition_mode,
            "slide_title": slide_title,
            "bridge_keyframe": str(p),
            "checks": {
                "subtitle_style_fidelity": {"passed": ok_sub, **info_sub},
                "text_occlusion_contrast": {"passed": ok_occ, **info_occ},
            },
            "violations": viols,
        }
