#!/usr/bin/env python3
"""Custom mechanism animation for Course 04 UIUC CS 421 Slide 68:
Live formal typing judgment derivation tree (`Γ ⊢ e : τ`) building step-by-step
from Var/Const axioms and `Γ` environment lookups through Binary, Fun, App, and
`let`-polymorphism (`Gen(τ_1, Γ)`) rules with glowing inference bars.
"""
from __future__ import annotations

import math
from typing import Any

import skia as sk

from skia_primitives import (
    arrow,
    box,
    clamp,
    dot,
    draw_en,
    draw_math,
    draw_slide_heading,
    draw_text,
    glow,
    intro,
    line,
    mix,
    panel,
    traveling_pulse,
)
from themes import Theme


def _phase_split(dur: float, beat_times: list[tuple[float, float]]) -> float:
    if len(beat_times) >= 2 and dur > 1.0:
        return clamp(beat_times[1][0] / dur, 0.38, 0.52)
    return 0.48


def _draw_inf_bar(
    canvas: sk.Canvas,
    x1: float,
    x2: float,
    y: float,
    prog: float,
    rule_label: str,
    active: bool,
    theme: Theme,
    t: float,
    a: float,
) -> None:
    q = clamp(prog)
    if q <= 0.01 or a <= 0.01:
        return
    cx = (x1 + x2) * 0.5
    half = (x2 - x1) * 0.5 * q
    col = theme.highlight if active else theme.accent
    if active:
        line(canvas, cx - half, y, cx + half, y, col, 0.30 * a, 10.0)
    line(canvas, cx - half, y, cx + half, y, col, a, 3.4 if active else 2.6)
    if q > 0.7:
        ba = clamp((q - 0.7) / 0.3) * a
        if active:
            traveling_pulse(canvas, cx - half, y, cx + half, y, t, theme.highlight, speed=1.1, a=ba)
        # Rule badge on right end of bar
        bw = max(56.0, len(rule_label) * 10.5 + 18.0)
        bx = x2 + 8
        box(canvas, bx, y - 13, bw, 26, 13, theme.amber if active else theme.primary, 0.95 * ba)
        draw_en(canvas, rule_label, bx + bw * 0.5, y + 5, sz=13, c=theme.white, a=ba, align=0.5)


def _draw_judgment(
    canvas: sk.Canvas,
    expr: str,
    cx: float,
    y: float,
    sz: float,
    prog: float,
    active: bool,
    theme: Theme,
    maxw: float,
    a: float,
) -> None:
    q = clamp(prog)
    if q <= 0.01 or a <= 0.01:
        return
    col = theme.highlight if active else theme.white
    dy = (1.0 - q) * 10.0
    if active:
        glow(canvas, cx, y - 8, 72, theme.highlight, 0.14 * q * a)
    draw_math(canvas, expr, cx, y + dy, sz=sz, c=col, bold=True, align=0.5, a=q * a, maxw=maxw)


def render_mechanism(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
) -> None:
    draw_slide_heading(
        canvas,
        theme,
        spec.get("headline", "完整类型推导树：从公理查找至 let 多态规则"),
        spec.get("subhead", "FORMAL TYPING JUDGMENT DERIVATION TREE  ·  Γ ⊢ e : τ"),
        t,
    )
    a0 = intro(t, 0.04, 0.40)
    u = clamp(t / max(dur, 1.0))
    split_u = _phase_split(dur, beat_times)
    in_phase2 = u >= split_u
    p1 = clamp(u / max(split_u, 1e-3))
    p2 = clamp((u - split_u) / max(1.0 - split_u, 1e-3))

    # ------------------------------------------------------------------
    # TOP STRIP: Live Typing Environment Γ Lookup Bar
    # ------------------------------------------------------------------
    gx, gy, gw, gh = 96, 256, 1728, 92
    panel(canvas, gx, gy, gw, gh, theme, r=20, light=False, active=True, a=a0)
    box(canvas, gx + 20, gy + 24, 152, 44, 22, theme.amber if in_phase2 else theme.primary, a0)
    draw_math(canvas, "环境 Γ", gx + 96, gy + 54, sz=24, c=theme.white, bold=True, align=0.5, a=a0)

    if not in_phase2:
        # Phase 1 bindings for {x:int} ⊢ x + 2 = 3 : bool (continuous zero-gap highlights)
        lookup_x = (p1 < 0.30)
        lookup_plus = (0.30 <= p1 < 0.62)
        lookup_eq = (p1 >= 0.62)
        chips = [
            ("x : int", "变量绑定", lookup_x, 232),
            ("(+) : int → int → int", "算术算符", lookup_plus, 344),
            ("(=) : int → int → bool", "关系算符", lookup_eq, 356),
        ]
        cx_c = gx + 194
        for expr_c, sub_c, is_hi, cw in chips:
            box(canvas, cx_c, gy + 16, cw, 60, 14, "#3b2809" if is_hi else theme.dark_glass, 0.92 * a0)
            box(canvas, cx_c, gy + 16, cw, 60, 14, theme.highlight if is_hi else theme.ice, (0.95 if is_hi else 0.30) * a0, 2.4 if is_hi else 1.2)
            draw_math(canvas, expr_c, cx_c + cw * 0.5, gy + 44, sz=22, c=theme.highlight if is_hi else theme.white, bold=True, align=0.5, maxw=cw - 24, a=a0)
            draw_text(canvas, sub_c, cx_c + cw * 0.5, gy + 67, 14.5, theme.accent if is_hi else theme.ice, is_hi, align=0.5, a=a0)
            cx_c += cw + 18

        probe = "查询 Γ(x) = int ✓" if lookup_x else ("验证 (+) 签名 → int ✓" if lookup_plus else "验证 (=) 签名 → bool ✓")
        box(canvas, gx + gw - 376, gy + 20, 354, 52, 16, "#102d2f", 0.92 * a0)
        box(canvas, gx + gw - 376, gy + 20, 354, 52, 16, theme.highlight if lookup_eq else theme.accent, 0.78 * a0, 1.8)
        draw_math(canvas, probe, gx + gw - 199, gy + 54, sz=22, c=theme.highlight if lookup_eq else theme.accent, bold=True, align=0.5, maxw=330, a=a0)
    else:
        # Phase 2 bindings: Fun extends Γ, then Gen generalizes id to ∀α. α → α
        hi_x = (p2 < 0.22)
        hi_gen = (0.22 <= p2 < 0.42)
        hi_inst1 = (0.42 <= p2 < 0.58)
        hi_inst2 = (p2 >= 0.58)
        chips2 = [
            ("{x : α} + Γ", "Fun 局部扩展", hi_x, 224),
            ("id : ∀α. α → α", "Gen(α→α, ∅) 泛化", hi_gen or hi_inst1 or hi_inst2, 316),
            ("φ_1 : α := int", "实例化 id 3", hi_inst1, 240),
            ("φ_2 : α := bool", "实例化 id true", hi_inst2, 256),
        ]
        cx_c = gx + 194
        for idx2, (expr_c, sub_c, is_hi, cw) in enumerate(chips2):
            vis2 = 1.0 if idx2 == 0 else intro(p2, [0.0, 0.14, 0.34, 0.48][idx2], 0.10)
            al2 = (0.28 + 0.72 * vis2) * a0
            box(canvas, cx_c, gy + 16, cw, 60, 14, "#3b2809" if is_hi else theme.dark_glass, 0.92 * al2)
            box(canvas, cx_c, gy + 16, cw, 60, 14, theme.highlight if is_hi else theme.accent, (0.95 if is_hi else 0.35) * al2, 2.4 if is_hi else 1.2)
            draw_math(canvas, expr_c, cx_c + cw * 0.5, gy + 44, sz=21.5, c=theme.highlight if is_hi else theme.white, bold=True, align=0.5, maxw=cw - 20, a=al2)
            draw_text(canvas, sub_c, cx_c + cw * 0.5, gy + 67, 14.5, theme.accent if is_hi else theme.ice, is_hi, align=0.5, a=al2)
            cx_c += cw + 16

        probe2 = "多态 let 推导完成 ✓" if p2 >= 0.72 else ("多态替换 φ(τ) 实例化" if p2 >= 0.40 else ("Gen 量化自由类型变量 α" if p2 >= 0.18 else "推导 fun x → x : α → α"))
        box(canvas, gx + gw - 376, gy + 20, 354, 52, 16, "#102d2f", 0.92 * a0)
        box(canvas, gx + gw - 376, gy + 20, 354, 52, 16, theme.highlight if p2 >= 0.72 else theme.accent, 0.75 * a0, 1.8)
        draw_math(canvas, probe2, gx + gw - 199, gy + 54, sz=21.5, c=theme.highlight if p2 >= 0.72 else theme.accent, bold=True, align=0.5, maxw=330, a=a0)

    # ------------------------------------------------------------------
    # LEFT PANEL: Formal Rule Inspector (highlights active inference rule)
    # ------------------------------------------------------------------
    lx, ly, lw, lh = 96, 368, 474, 546
    panel(canvas, lx, ly, lw, lh, theme, r=22, light=False, a=a0)
    draw_en(canvas, "FORMAL INFERENCE RULES", lx + 26, ly + 38, sz=17, c=theme.accent, a=a0)
    line(canvas, lx + 24, ly + 52, lx + lw - 24, ly + 52, theme.ice, 0.22 * a0, 1.2)

    if not in_phase2:
        act_rule = 0 if p1 < 0.18 else (1 if p1 < 0.32 else 2)
    else:
        if p2 < 0.12:
            act_rule = 0
        elif p2 < 0.34:
            act_rule = 3
        elif p2 < 0.68:
            act_rule = 2
        else:
            act_rule = 3

    rules_spec = [
        ("Var 公理", "Γ(x) = ∀α. τ", "Γ ⊢ x : φ(τ)"),
        ("Const 公理", "n ∈ Int, b ∈ Bool", "Γ ⊢ n : int   |   b : bool"),
        ("Bin / App 规则", "Γ ⊢ e_1 : τ_1 → τ_2   Γ ⊢ e_2 : τ_1", "Γ ⊢ (e_1 e_2) : τ_2"),
        ("Fun & Let-Poly", "Γ ⊢ e_1 : τ_1   {x:Gen(τ_1,Γ)}+Γ ⊢ e_2 : τ_2", "Γ ⊢ let x = e_1 in e_2 : τ_2"),
    ]
    active_rule_cy = ly + 110
    for ri, (rname, rprem, rconc) in enumerate(rules_spec):
        ry_c = ly + 70 + ri * 114
        rh_c = 100
        is_r = (ri == act_rule)
        if is_r:
            active_rule_cy = ry_c + rh_c * 0.5
        box(canvas, lx + 20, ry_c, lw - 40, rh_c, 16, "#342209" if is_r else theme.dark_glass, 0.90 * a0)
        box(canvas, lx + 20, ry_c, lw - 40, rh_c, 16, theme.highlight if is_r else theme.ice, (0.95 if is_r else 0.24) * a0, 2.4 if is_r else 1.2)
        box(canvas, lx + 32, ry_c + 10, 134, 24, 12, theme.amber if is_r else theme.primary, a0)
        draw_text(canvas, rname, lx + 99, ry_c + 27, 14.5, theme.white, True, align=0.5, a=a0)
        draw_math(canvas, rprem, lx + lw * 0.5, ry_c + 54, sz=18.5, c=theme.ice if not is_r else theme.white, bold=False, align=0.5, maxw=lw - 72, a=a0)
        line(canvas, lx + 46, ry_c + 64, lx + lw - 46, ry_c + 64, theme.highlight if is_r else theme.accent, 0.90 * a0, 2.0)
        draw_math(canvas, rconc, lx + lw * 0.5, ry_c + 88, sz=20.0, c=theme.highlight if is_r else theme.white, bold=True, align=0.5, maxw=lw - 72, a=a0)

    # ------------------------------------------------------------------
    # RIGHT STAGE: Live Proof Derivation Tree
    # ------------------------------------------------------------------
    rx, ry, rw, rh = 602, 368, 1222, 546
    panel(canvas, rx, ry, rw, rh, theme, r=24, light=False, active=True, a=a0)

    # Connector arrow from active rule card to proof tree canvas
    arrow(canvas, lx + lw + 4, active_rule_cy, rx - 6, active_rule_cy, 1.0, theme.highlight, w=4.0, head=14, a=a0)
    traveling_pulse(canvas, lx + lw + 4, active_rule_cy, rx - 6, active_rule_cy, t, theme.highlight, speed=1.3, a=a0)

    # Header bar inside proof stage
    box(canvas, rx + 22, ry + 18, rw - 44, 42, 13, theme.dark_glass, 0.88 * a0)
    if not in_phase2:
        draw_en(canvas, "STAGE 1  ·  COMPLETE MONOMORPHIC PROOF TREE (SLIDE 68)", rx + 42, ry + 45, sz=16.5, c=theme.accent, a=a0)
        draw_math(canvas, "目标：{x:int} ⊢ x + 2 = 3 : bool", rx + rw - 42, ry + 45, sz=19.5, c=theme.highlight, bold=True, align=1.0, a=a0)
    else:
        draw_en(canvas, "STAGE 2  ·  FUN, APP & LET-POLYMORPHISM DERIVATION TREE", rx + 42, ry + 45, sz=16.5, c=theme.highlight, a=a0)
        draw_math(canvas, "目标：∅ ⊢ let id = (fun x → x) in (id 3, id true) : int × bool", rx + rw - 42, ry + 45, sz=19, c=theme.accent, bold=True, align=1.0, a=a0)

    if not in_phase2:
        # --------------------------------------------------------------
        # PHASE 1: Exact Slide 68 Complete Proof Tree (brisk pacing!)
        # --------------------------------------------------------------
        a_var = intro(p1, 0.02, 0.16)
        a_c2 = intro(p1, 0.16, 0.16)
        a_bin1 = intro(p1, 0.30, 0.18)
        a_c3 = intro(p1, 0.42, 0.16)
        a_bin2 = intro(p1, 0.58, 0.20)

        # Level 1 (Axioms): Var & Const 2
        _draw_inf_bar(canvas, rx + 70, rx + 355, ry + 132, a_var, "Var", p1 < 0.24, theme, t, a0)
        _draw_judgment(canvas, "{x:int} ⊢ x : int", rx + 212, ry + 178, 28, a_var, p1 < 0.24, theme, 320, a0)

        _draw_inf_bar(canvas, rx + 440, rx + 725, ry + 132, a_c2, "Const", 0.16 <= p1 < 0.36, theme, t, a0)
        _draw_judgment(canvas, "{x:int} ⊢ 2 : int", rx + 582, ry + 178, 28, a_c2, 0.16 <= p1 < 0.36, theme, 320, a0)

        # Glowing lookup beam from top Γ chip (x:int) down to Var axiom when active!
        if p1 < 0.32:
            beam_a = intro(p1, 0.02, 0.08) * a0
            line(canvas, rx + 212, gy + gh + 2, rx + 212, ry + 118, theme.highlight, 0.55 * beam_a, 2.5)
            traveling_pulse(canvas, rx + 212, gy + gh + 2, rx + 212, ry + 118, t, theme.highlight, speed=1.4, a=beam_a)

        # Level 2: Bin (+) on left, Const 3 on right
        _draw_inf_bar(canvas, rx + 58, rx + 716, ry + 236, a_bin1, "Bin (+)", 0.30 <= p1 < 0.62, theme, t, a0)
        _draw_judgment(canvas, "{x:int} ⊢ x + 2 : int", rx + 387, ry + 292, 31, a_bin1, 0.30 <= p1 < 0.62, theme, 580, a0)

        _draw_inf_bar(canvas, rx + 846, rx + 1096, ry + 236, a_c3, "Const", 0.42 <= p1 < 0.64, theme, t, a0)
        _draw_judgment(canvas, "{x:int} ⊢ 3 : int", rx + 971, ry + 292, 29, a_c3, 0.42 <= p1 < 0.64, theme, 290, a0)

        # Level 3 (Root Conclusion): Bin (=)
        _draw_inf_bar(canvas, rx + 58, rx + 1084, ry + 362, a_bin2, "Bin (=)", p1 >= 0.58, theme, t, a0)
        _draw_judgment(canvas, "{x:int} ⊢ x + 2 = 3 : bool", rx + 571, ry + 424, 36, a_bin2, p1 >= 0.58, theme, 900, a0)

        # Bottom status pill
        box(canvas, rx + 36, ry + rh - 62, rw - 72, 42, 16, "#102e2f" if p1 >= 0.72 else theme.dark_glass, 0.90 * a0)
        st1 = (
            "完整推导证明达成：所有叶子均由 Var / Const 公理闭合，推出 bool 类型 ✓"
            if p1 >= 0.72
            else ("应用二元规则 Bin (+) 与 Const 3，向上归并左右子推导树..." if p1 >= 0.30 else "从环境 Γ 查得 x:int，并用 Const 公理闭合常量 2")
        )
        draw_math(canvas, st1, rx + rw * 0.5, ry + rh - 34, sz=20.5, c=theme.highlight if p1 >= 0.72 else theme.ice, bold=True, align=0.5, maxw=rw - 104, a=a0)
    else:
        # --------------------------------------------------------------
        # PHASE 2: Fun + Gen + Polymorphic App + Let-Poly Derivation Tree
        # --------------------------------------------------------------
        a_fvar = intro(p2, 0.00, 0.10)
        a_fun = intro(p2, 0.06, 0.14)
        a_gen = intro(p2, 0.14, 0.14)
        a_app1 = intro(p2, 0.28, 0.16)
        a_app2 = intro(p2, 0.42, 0.16)
        a_pair = intro(p2, 0.54, 0.14)
        a_let = intro(p2, 0.64, 0.16)

        # Left branch: Fun rule + Gen generalization
        _draw_inf_bar(canvas, rx + 48, rx + 332, ry + 118, a_fvar, "Var", p2 < 0.12, theme, t, a0)
        _draw_judgment(canvas, "{x:α} ⊢ x : α", rx + 190, ry + 158, 24, a_fvar, p2 < 0.12, theme, 290, a0)

        _draw_inf_bar(canvas, rx + 38, rx + 346, ry + 206, a_fun, "Fun", 0.06 <= p2 < 0.24, theme, t, a0)
        _draw_judgment(canvas, "∅ ⊢ fun x → x : α → α", rx + 192, ry + 250, 24, a_fun, 0.06 <= p2 < 0.24, theme, 330, a0)

        # Gen(τ_1, ∅) badge card feeding Γ_1 rightward to right subtree
        if a_gen > 0.02:
            gx_b, gy_b, gw_b, gh_b = rx + 42, ry + 284, 344, 66
            hi_g = 0.14 <= p2 < 0.36
            box(canvas, gx_b, gy_b, gw_b, gh_b, 14, "#36230a" if hi_g else "#122b36", 0.94 * a_gen * a0)
            box(canvas, gx_b, gy_b, gw_b, gh_b, 14, theme.highlight if hi_g else theme.accent, a_gen * a0, 2.2 if hi_g else 1.5)
            draw_math(canvas, "GENERALIZE  Gen(τ_1, ∅)", gx_b + gw_b * 0.5, gy_b + 24, sz=15, c=theme.highlight if hi_g else theme.accent, bold=True, align=0.5, a=a_gen * a0)
            draw_math(canvas, "Γ_1 = { id : ∀α. α → α }", gx_b + gw_b * 0.5, gy_b + 53, sz=21.5, c=theme.white, bold=True, align=0.5, maxw=gw_b - 24, a=a_gen * a0)
            arrow(canvas, gx_b + gw_b + 6, gy_b + 33, rx + 438, gy_b + 33, a_gen, theme.highlight if hi_g else theme.accent, w=3.2, head=12, a=a_gen * a0)

        # Right branch: two polymorphic instantiations & App rules (clean non-overlapping columns!)
        # Sub-branch A: id 3 : int
        _draw_judgment(canvas, "Γ_1 ⊢ id : int→int   Γ_1 ⊢ 3 : int", rx + 586, ry + 146, 19.5, a_app1, 0.28 <= p2 < 0.48, theme, 318, a0)
        _draw_inf_bar(canvas, rx + 448, rx + 686, ry + 172, a_app1, "App [int]", 0.28 <= p2 < 0.48, theme, t, a0)
        _draw_judgment(canvas, "Γ_1 ⊢ id 3 : int", rx + 567, ry + 216, 23.5, a_app1, 0.28 <= p2 < 0.48, theme, 250, a0)

        # Sub-branch B: id true : bool
        _draw_judgment(canvas, "Γ_1 ⊢ id : bool→bool   Γ_1 ⊢ true : bool", rx + 972, ry + 146, 18.5, a_app2, 0.42 <= p2 < 0.62, theme, 344, a0)
        _draw_inf_bar(canvas, rx + 826, rx + 1068, ry + 172, a_app2, "App [bool]", 0.42 <= p2 < 0.62, theme, t, a0)
        _draw_judgment(canvas, "Γ_1 ⊢ id true : bool", rx + 947, ry + 216, 23.5, a_app2, 0.42 <= p2 < 0.62, theme, 250, a0)

        # Pair rule joining id 3 and id true
        _draw_inf_bar(canvas, rx + 452, rx + 1094, ry + 266, a_pair, "Pair", 0.54 <= p2 < 0.68, theme, t, a0)
        _draw_judgment(canvas, "Γ_1 ⊢ (id 3, id true) : int × bool", rx + 773, ry + 318, 25.5, a_pair, 0.54 <= p2 < 0.68, theme, 610, a0)

        # Root Let-Polymorphism bar across entire tree
        _draw_inf_bar(canvas, rx + 40, rx + 1080, ry + 378, a_let, "Let-Poly", p2 >= 0.64, theme, t, a0)
        _draw_judgment(canvas, "∅ ⊢ let id = (fun x → x) in (id 3, id true) : int × bool", rx + 560, ry + 434, 29.5, a_let, p2 >= 0.64, theme, 1050, a0)

        # Bottom summary pill
        box(canvas, rx + 36, ry + rh - 62, rw - 72, 42, 16, "#102e2f" if p2 >= 0.72 else theme.dark_glass, 0.90 * a0)
        st2 = (
            "let 多态推导完成：同一 id 分别实例化为 int→int 与 bool→bool，无需重复编写函数 ✓"
            if p2 >= 0.70
            else ("利用 φ_1=[α:=int] 与 φ_2=[α:=bool] 分别实例化多态变量 id 并完成函数应用" if p2 >= 0.28 else "先由 Fun 规则求得 α → α，再经 Gen 泛化为多态类型方案 ∀α. α → α")
        )
        draw_math(canvas, st2, rx + rw * 0.5, ry + rh - 34, sz=20, c=theme.highlight if p2 >= 0.70 else theme.ice, bold=True, align=0.5, maxw=rw - 104, a=a0)
