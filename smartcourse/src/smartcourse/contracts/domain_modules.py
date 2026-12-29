"""Built-in ExecutableStateModule builders across multiple STEM domains."""
from __future__ import annotations

from smartcourse.schemas.models import ExecutableStateModule


def build_mp_neuron_module(slide_id: str = "ch4_s5_mp_neuron") -> ExecutableStateModule:
    source = '''
import numpy as np

def node_sample_a(theta, state):
    w = theta["w"]
    x = theta["x_a"]
    z_raw = float(np.dot(np.array(x, dtype=float), np.array(w, dtype=float)))
    z = 0.0 if abs(z_raw) < 1e-9 else round(z_raw, 4)
    return {"x": list(x), "z": z}

def node_sample_b(theta, state):
    w = theta["w"]
    x = theta["x_b"]
    z_raw = float(np.dot(np.array(x, dtype=float), np.array(w, dtype=float)))
    z = 0.0 if abs(z_raw) < 1e-9 else round(z_raw, 4)
    return {"x": list(x), "z": z}

def node_activate_a(theta, state):
    th_raw = float(theta["theta"])
    th = 0.0 if abs(th_raw) < 1e-9 else round(th_raw, 4)
    z = float(state["sample_a"]["z"])
    m_raw = z - th
    m = 0.0 if abs(m_raw) < 1e-9 else round(m_raw, 4)
    return {"y": int(z >= th), "th": th, "margin": m}

def node_activate_b(theta, state):
    th_raw = float(theta["theta"])
    th = 0.0 if abs(th_raw) < 1e-9 else round(th_raw, 4)
    z = float(state["sample_b"]["z"])
    m_raw = z - th
    m = 0.0 if abs(m_raw) < 1e-9 else round(m_raw, 4)
    return {"y": int(z >= th), "th": th, "margin": m}

def pred_a_activated(d):
    return int(d["activate_a.y"]) == 1

def pred_b_activated(d):
    return int(d["activate_b.y"]) == 1

def pred_same_decision(d):
    return int(d["activate_a.y"]) == int(d["activate_b.y"])
'''
    return ExecutableStateModule(
        slide_id=slide_id,
        domain="neural_networks",
        params_schema={
            "w": {"type": "list_float", "min": -1.0, "max": 2.0, "length": 3, "step": 0.1},
            "theta": {"type": "float", "min": -0.5, "max": 2.5, "step": 0.1},
            "x_a": {"type": "list_int", "min": 0, "max": 1, "length": 3, "counterfactual_mutable": False},
            "x_b": {"type": "list_int", "min": 0, "max": 1, "length": 3, "counterfactual_mutable": False},
        },
        initial_theta={
            "w": [0.6, 0.5, 0.4],
            "theta": 1.0,
            "x_a": [1, 1, 0],
            "x_b": [0, 1, 0],
        },
        kernel_source=source,
        predicates=["a_activated", "b_activated", "same_decision"],
        bindings={
            "summary_panel:formula": "rule_formula",
            "neuron_graph:z_a": "sample_a.z",
            "neuron_graph:z_b": "sample_b.z",
            "step_curve:theta": "activate_b.th",
            "step_curve:a_flip": "a_activated",
            "step_curve:b_flip": "b_activated",
            "compare_table:y_a": "activate_a.y",
            "compare_table:y_b": "activate_b.y",
        },
    )


def build_gradient_descent_module(slide_id: str = "ch4_gd_lr") -> ExecutableStateModule:
    source = '''
def node_trajectory(theta, state):
    w = float(theta["w0"])
    lr = float(theta["lr"])
    steps = int(theta["steps"])
    ws_exact = [float(w)]
    losses_exact = [float(w * w)]
    for _ in range(steps):
        w = w - lr * (2.0 * w)
        if w > 50.0:
            w = 50.0
        elif w < -50.0:
            w = -50.0
        ws_exact.append(float(w))
        losses_exact.append(float(w * w))
    ws = [0.0 if abs(v) < 1e-12 else (round(v, 4) if abs(v) >= 1e-2 else round(v, 8)) for v in ws_exact]
    losses = [0.0 if abs(v) < 1e-12 else (round(v, 4) if abs(v) >= 1e-2 else round(v, 9)) for v in losses_exact]
    fw_ex = ws_exact[-1]
    fl_ex = losses_exact[-1]
    return {
        "ws": ws,
        "losses": losses,
        "final_w": ws[-1],
        "final_w_exact": fw_ex,
        "final_loss": losses[-1],
        "final_loss_exact": fl_ex,
        "final_is_exact_zero": int(abs(fw_ex) < 1e-12),
        "init_loss": losses[0],
    }

def node_stability(theta, state):
    lr = float(theta["lr"])
    signed = round(1.0 - 2.0 * lr, 6)
    if abs(signed) < 1e-12:
        signed = 0.0
    factor = round(abs(signed), 6)
    return {
        "lr": round(lr, 4),
        "signed_factor": signed,
        "contraction": factor,
        "oscillates": int(lr > 0.5),
        "exact_one_step_zero": int(abs(signed) < 1e-9),
    }

def pred_stable_decay(d):
    return float(d["stability.contraction"]) < 1.0

def pred_oscillating(d):
    return int(d["stability.oscillates"]) == 1

def pred_exact_zero_reached(d):
    return int(d["trajectory.final_is_exact_zero"]) == 1
'''
    return ExecutableStateModule(
        slide_id=slide_id,
        domain="neural_networks_optimization",
        params_schema={
            "w0": {"type": "float", "min": 0.5, "max": 3.0, "step": 0.1, "counterfactual_mutable": False},
            "lr": {"type": "float", "min": 0.05, "max": 1.25, "step": 0.05},
            "steps": {"type": "int", "min": 3, "max": 10, "counterfactual_mutable": False},
        },
        initial_theta={"w0": 1.8, "lr": 0.15, "steps": 6},
        kernel_source=source,
        predicates=["stable_decay", "oscillating", "exact_zero_reached"],
        bindings={
            "loss_plot:traj": "trajectory.losses",
            "loss_plot:final_w": "trajectory.final_w",
            "trace_panel:signed_factor": "stability.signed_factor",
            "trace_panel:factor": "stability.contraction",
            "trace_panel:osc": "oscillating",
        },
    )


def build_matmul_module(slide_id: str = "linalg_matmul_2x2") -> ExecutableStateModule:
    source = '''
import numpy as np

def node_product(theta, state):
    a = np.array([[theta["a00"], theta["a01"]], [theta["a10"], theta["a11"]]], dtype=float)
    b = np.array([[theta["b00"], theta["b01"]], [theta["b10"], theta["b11"]]], dtype=float)
    c = np.round(a @ b, 4)
    det_ab = round(float(c[0, 0] * c[1, 1] - c[0, 1] * c[1, 0]), 4)
    return {
        "c00": round(float(c[0, 0]), 2), "c01": round(float(c[0, 1]), 2),
        "c10": round(float(c[1, 0]), 2), "c11": round(float(c[1, 1]), 2),
        "trace": round(float(c[0, 0] + c[1, 1]), 2),
        "det_ab": det_ab,
        "area_scale_ab": round(abs(det_ab), 4),
    }

def node_det_a(theta, state):
    det = round(float(theta["a00"] * theta["a11"] - theta["a01"] * theta["a10"]), 4)
    if abs(det) < 1e-12:
        det = 0.0
    area_scale = round(abs(det), 4)
    orient = 1 if det > 1e-9 else (-1 if det < -1e-9 else 0)
    return {
        "det": det,
        "area_scale": area_scale,
        "orientation_sign": orient,
        "orientation_flipped": int(det < -1e-9),
    }

def pred_a_invertible(d):
    return abs(float(d["det_a.det"])) > 0.05

def pred_orientation_flipped(d):
    return float(d["det_a.det"]) < -1e-9

def pred_positive_trace(d):
    return float(d["product.trace"]) > 0.0
'''
    return ExecutableStateModule(
        slide_id=slide_id,
        domain="linear_algebra",
        params_schema={
            "a00": {"type": "float", "min": -3.0, "max": 3.0, "step": 0.2},
            "a01": {"type": "float", "min": -3.0, "max": 3.0, "step": 0.2},
            "a10": {"type": "float", "min": -3.0, "max": 3.0, "step": 0.2},
            "a11": {"type": "float", "min": -3.0, "max": 3.0, "step": 0.2},
            "b00": {"type": "float", "min": -3.0, "max": 3.0, "step": 0.5},
            "b01": {"type": "float", "min": -3.0, "max": 3.0, "step": 0.5},
            "b10": {"type": "float", "min": -3.0, "max": 3.0, "step": 0.5},
            "b11": {"type": "float", "min": -3.0, "max": 3.0, "step": 0.5},
        },
        initial_theta={
            "a00": 1.2, "a01": 0.5, "a10": 0.8, "a11": 1.5,
            "b00": 2.0, "b01": 1.0, "b10": 0.0, "b11": 3.0,
        },
        kernel_source=source,
        predicates=["a_invertible", "orientation_flipped", "positive_trace"],
        bindings={
            "matrix_table:product": "product",
            "det_panel:det": "det_a.det",
            "det_panel:area_scale": "det_a.area_scale",
            "det_panel:inv": "a_invertible",
            "det_panel:flip": "orientation_flipped",
        },
    )


def build_projectile_module(slide_id: str = "physics_projectile") -> ExecutableStateModule:
    source = '''
import math

def node_velocity_comp(theta, state):
    v0 = float(theta["v0"])
    rad = math.radians(float(theta["angle_deg"])) if False else float(theta["angle_deg"]) * math.pi / 180.0
    vx = round(v0 * math.cos(rad), 2)
    vy = round(v0 * math.sin(rad), 2)
    return {"vx": vx, "vy": vy}

def node_flight(theta, state):
    g = float(theta["g"])
    vx = float(state["velocity_comp"]["vx"])
    vy = float(state["velocity_comp"]["vy"])
    t_flight = round(2.0 * vy / g, 2)
    max_h = round(vy * vy / (2.0 * g), 2)
    horiz_range = round(vx * t_flight, 2)
    return {"t_flight": t_flight, "max_h": max_h, "range": horiz_range}

def node_target_check(theta, state):
    target_x = float(theta["target_x"])
    horiz_range = float(state["flight"]["range"])
    return {"err": round(horiz_range - target_x, 2), "target_x": round(target_x, 2)}

def pred_reaches_target(d):
    return float(d["target_check.err"]) >= 0.0

def pred_high_arc(d):
    return float(d["flight.max_h"]) >= 8.0
'''
    return ExecutableStateModule(
        slide_id=slide_id,
        domain="physics_kinematics",
        params_schema={
            "v0": {"type": "float", "min": 5.0, "max": 25.0, "step": 1.0},
            "angle_deg": {"type": "float", "min": 15.0, "max": 75.0, "step": 5.0},
            "g": {"type": "float", "min": 9.8, "max": 9.8, "counterfactual_mutable": False},
            "target_x": {"type": "float", "min": 5.0, "max": 45.0, "step": 2.0},
        },
        initial_theta={"v0": 15.0, "angle_deg": 45.0, "g": 9.8, "target_x": 20.0},
        kernel_source=source,
        predicates=["reaches_target", "high_arc"],
        bindings={
            "traj_plot:range": "flight.range",
            "traj_plot:max_h": "flight.max_h",
            "vel_graph:vx": "velocity_comp.vx",
            "vel_graph:vy": "velocity_comp.vy",
            "target_panel:err": "target_check.err",
            "target_panel:hit": "reaches_target",
        },
    )


def build_bayes_module(slide_id: str = "prob_bayes_diag") -> ExecutableStateModule:
    source = '''
def node_joint(theta, state):
    prior = float(theta["prior"])
    sens = float(theta["sensitivity"])
    spec = float(theta["specificity"])
    tp = round(prior * sens, 4)
    fp = round((1.0 - prior) * (1.0 - spec), 4)
    return {"tp": tp, "fp": fp, "p_pos": round(tp + fp, 4)}

def node_posterior(theta, state):
    tp = float(state["joint"]["tp"])
    p_pos = float(state["joint"]["p_pos"])
    post = round(tp / max(p_pos, 1e-6), 4)
    return {"posterior": post}

def pred_majority_positive(d):
    return float(d["posterior.posterior"]) >= 0.5
'''
    return ExecutableStateModule(
        slide_id=slide_id,
        domain="probability_statistics",
        params_schema={
            "prior": {"type": "float", "min": 0.01, "max": 0.6, "step": 0.02},
            "sensitivity": {"type": "float", "min": 0.5, "max": 0.99, "step": 0.02},
            "specificity": {"type": "float", "min": 0.5, "max": 0.99, "step": 0.02},
        },
        initial_theta={"prior": 0.05, "sensitivity": 0.90, "specificity": 0.90},
        kernel_source=source,
        predicates=["majority_positive"],
        bindings={
            "bayes_graph:tp": "joint.tp",
            "bayes_graph:fp": "joint.fp",
            "bayes_table:p_pos": "joint.p_pos",
            "result_panel:post": "posterior.posterior",
            "result_panel:maj": "majority_positive",
        },
    )


def build_knapsack_module(slide_id: str = "algo_knapsack_01") -> ExecutableStateModule:
    source = '''
def node_dp_opt(theta, state):
    cap = int(theta["capacity"])
    ws = [int(x) for x in theta["weights"]]
    vs = [int(x) for x in theta["values"]]
    n = min(len(ws), len(vs))
    dp = [[0] * (cap + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        wi, vi = ws[i - 1], vs[i - 1]
        for c in range(cap + 1):
            dp[i][c] = dp[i - 1][c]
            if wi <= c and dp[i - 1][c - wi] + vi > dp[i][c]:
                dp[i][c] = dp[i - 1][c - wi] + vi
    # Backtrack optimal selected item indices (1-based)
    chosen = []
    c = cap
    for i in range(n, 0, -1):
        if dp[i][c] != dp[i - 1][c]:
            chosen.append(i)
            c -= ws[i - 1]
    chosen.reverse()
    return {
        "capacity": cap,
        "dp_value": int(dp[n][cap]),
        "chosen_items": chosen,
        "dp_table": dp,
    }

def node_greedy(theta, state):
    cap = int(theta["capacity"])
    ws = [int(x) for x in theta["weights"]]
    vs = [int(x) for x in theta["values"]]
    n = min(len(ws), len(vs))
    scored = [(-vs[i] / float(max(ws[i], 1)), -vs[i], i) for i in range(n)]
    order = [item[2] for item in sorted(scored)]
    rem = cap
    g_val = 0
    g_items = []
    for i in order:
        if ws[i] <= rem:
            rem -= ws[i]
            g_val += vs[i]
            g_items.append(i + 1)
    dp_val = int(state["dp_opt"]["dp_value"])
    return {
        "greedy_value": int(g_val),
        "greedy_items": sorted(g_items),
        "gap": int(dp_val - g_val),
    }

def pred_dp_beats_greedy(d):
    return int(d["greedy.gap"]) > 0

def pred_greedy_equals_dp(d):
    return int(d["greedy.gap"]) == 0
'''
    return ExecutableStateModule(
        slide_id=slide_id,
        domain="algorithms_dp",
        params_schema={
            "capacity": {"type": "int", "min": 2, "max": 8, "step": 1},
            "weights": {"type": "list_int", "length": 3, "min": 1, "max": 6, "counterfactual_mutable": False},
            "values": {"type": "list_int", "length": 3, "min": 5, "max": 50, "counterfactual_mutable": False},
        },
        initial_theta={"capacity": 4, "weights": [1, 3, 4], "values": [12, 24, 28]},
        kernel_source=source,
        predicates=["dp_beats_greedy", "greedy_equals_dp"],
        bindings={
            "dp_table:opt": "dp_opt.dp_value",
            "dp_table:chosen": "dp_opt.chosen_items",
            "compare_panel:greedy": "greedy.greedy_value",
            "compare_panel:gap": "greedy.gap",
        },
    )
