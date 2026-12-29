#!/usr/bin/env python3
"""Custom mechanism animation for Course 04 UIUC CS 421 Slide 4:
OCaml algebraic recursive data type construction (`int_Bin_Tree`) & live
recursive pattern-matching call-frame traversal (`sum_tree bin_tree`).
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
    paint,
    panel,
    traveling_pulse,
)
from themes import Theme


def _phase_split(dur: float, beat_times: list[tuple[float, float]]) -> float:
    if len(beat_times) >= 2 and dur > 1.0:
        return clamp(beat_times[1][0] / dur, 0.36, 0.52)
    return 0.46


def _draw_tree_node(
    canvas: sk.Canvas,
    cx: float,
    cy: float,
    title: str,
    val_lbl: str,
    is_leaf: bool,
    scale: float,
    active: bool,
    done_val: str | None,
    theme: Theme,
    a: float,
    pill_offset: tuple[float, float] | None = None,
) -> None:
    if scale <= 0.02 or a <= 0.01:
        return
    canvas.save()
    canvas.translate(cx, cy)
    canvas.scale(scale, scale)

    if active:
        glow(canvas, 0, 0, 82, theme.highlight, 0.34 * a)
    else:
        glow(canvas, 0, 0, 58, theme.accent if is_leaf else theme.glow_primary, 0.18 * a)

    if is_leaf:
        w, h = 154, 70
        fill_c = "#13323a" if not active else "#3b2c0a"
        border_c = theme.highlight if active else theme.accent
        box(canvas, -w * 0.5, -h * 0.5 + 6, w, h, 20, "#03020d", 0.35 * a)
        box(canvas, -w * 0.5, -h * 0.5, w, h, 20, fill_c, 0.96 * a)
        box(canvas, -w * 0.5, -h * 0.5, w, h, 20, border_c, a, 3.2 if active else 2.2)
        draw_en(canvas, "LEAF", 0, -11, sz=13, c=theme.highlight if active else theme.accent, a=0.92 * a, align=0.5)
        draw_text(canvas, val_lbl, 0, 19, 24, theme.white, True, align=0.5, family="Menlo", a=a)
    else:
        r = 44
        fill_c = "#2a1b66" if not active else "#452908"
        border_c = theme.highlight if active else theme.glow_primary
        dot(canvas, 0, 6, r, "#03020d", 0.36 * a)
        dot(canvas, 0, 0, r, fill_c, 0.98 * a)
        dot(canvas, 0, 0, r, border_c, a, stroke=3.4 if active else 2.4)
        draw_en(canvas, "NODE", 0, -6, sz=13, c=theme.highlight if active else theme.ice, a=0.90 * a, align=0.5)
        draw_text(canvas, title, 0, 18, 21, theme.white, True, align=0.5, family="Menlo", a=a)

    # Return value pill floating neatly beside node without colliding with edges or DFS orb
    if done_val:
        px, py = pill_offset if pill_offset is not None else ((68, -22) if not is_leaf else (0, 56))
        pw, ph = 86, 30
        box(canvas, px - pw * 0.5, py - ph * 0.5, pw, ph, 15, theme.secondary, 0.96 * a)
        box(canvas, px - pw * 0.5, py - ph * 0.5, pw, ph, 15, theme.accent, a, 1.6)
        draw_text(canvas, done_val, px, py + 7, 17, theme.white, True, align=0.5, family="Menlo", a=a)

    canvas.restore()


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
        spec.get("headline", "递归数据类型值构造与模式匹配求值机理"),
        spec.get("subhead", "ALGEBRAIC DATA TYPE CONSTRUCTION · RECURSIVE CALL-FRAME TRAVERSAL"),
        t,
    )
    a0 = intro(t, 0.04, 0.40)
    u = clamp(t / max(dur, 1.0))
    split_u = _phase_split(dur, beat_times)
    in_phase2 = u >= split_u
    p1 = clamp(u / max(split_u, 1e-3))
    p2 = clamp((u - split_u) / max(1.0 - split_u, 1e-3))

    # ------------------------------------------------------------------
    # LEFT TOP: OCaml ADT definition + constructor expression + sum_tree
    # ------------------------------------------------------------------
    lx, ly, lw, lh = 96, 258, 766, 356
    panel(canvas, lx, ly, lw, lh, theme, r=22, light=False, active=False, a=a0)
    box(canvas, lx + 24, ly + 18, 224, 30, 15, theme.primary, a0)
    draw_en(canvas, "OCAML ALGEBRAIC TYPE", lx + 136, ly + 39, sz=14, c=theme.white, a=a0, align=0.5)
    phase_tag = "阶段 2 · 模式匹配遍历" if in_phase2 else "阶段 1 · 树值递归构造"
    box(canvas, lx + lw - 230, ly + 18, 206, 30, 15, theme.amber if in_phase2 else theme.secondary, a0)
    draw_text(canvas, phase_tag, lx + lw - 127, ly + 39, 16, theme.white, True, align=0.5, a=a0)

    code_lines = [
        "type int_Bin_Tree =",
        "  | Leaf of int",
        "  | Node of (int_Bin_Tree * int_Bin_Tree);;",
        "let bin_tree =",
        "  Node (Node (Leaf 3, Leaf 6), Leaf (-7));;",
        "let rec sum_tree t = match t with",
        "  | Leaf n -> n",
        "  | Node (l, r) -> sum_tree l + sum_tree r;;",
    ]

    # Determine highlighted code line based on animation phase
    if not in_phase2:
        if p1 < 0.25:
            active_line = 1
        elif p1 < 0.58:
            active_line = 2
        else:
            active_line = 4
    else:
        # Brisk Phase 2 traversal schedule so 55% shows multi-frame descent and 85% shows full right-branch + root merge!
        # 0.00..0.10: Root Node -> Node(l,r) (line 7)
        # 0.10..0.24: Left Node -> Node(l,r) (line 7)
        # 0.24..0.38: Leaf 3 -> Leaf n (line 6)
        # 0.38..0.52: Leaf 6 -> Leaf n (line 6)
        # 0.52..0.64: Left Node returns 9 (line 7)
        # 0.64..0.78: Leaf (-7) -> Leaf n (line 6)
        # 0.78..1.00: Root combines 9 + (-7) = 2 (line 7)
        if p2 < 0.24 or (0.52 <= p2 < 0.64) or p2 >= 0.78:
            active_line = 7
        else:
            active_line = 6

    for i, cl in enumerate(code_lines):
        cy = ly + 82 + i * 33
        if i == 3 or i == 5:
            line(canvas, lx + 24, cy - 23, lx + lw - 24, cy - 23, theme.ice, 0.16 * a0, 1.0)
        if i == active_line:
            hi_c = theme.amber if in_phase2 else theme.primary
            box(canvas, lx + 16, cy - 21, lw - 32, 30, 8, hi_c, 0.38 * a0)
            box(canvas, lx + 16, cy - 21, 5, 30, 2.5, theme.highlight if in_phase2 else theme.accent, a0)
        col = theme.highlight if i == active_line else (theme.accent if ("Leaf" in cl or "Node" in cl) else theme.white)
        draw_text(canvas, cl, lx + 30, cy, 19.5, col, bold=(i == active_line), family="Menlo", maxw=lw - 52, a=a0)

    # ------------------------------------------------------------------
    # LEFT BOTTOM: Constructor Queue (Phase 1) -> Recursive Call Stack (Phase 2)
    # ------------------------------------------------------------------
    by = 632
    bh = 282
    panel(canvas, lx, by, lw, bh, theme, r=22, light=False, active=in_phase2, a=a0)
    if not in_phase2:
        box(canvas, lx + 24, by + 20, 196, 32, 16, theme.primary, a0)
        draw_text(canvas, "构造器求值序列", lx + 122, by + 42, 18, theme.white, True, align=0.5, a=a0)
        draw_math(canvas, "由叶到根嵌套分配 int_Bin_Tree 内存节点", lx + 236, by + 43, sz=21, c=theme.ice, bold=False, maxw=lw - 260, a=a0)

        steps_c = [
            (0.08, "01", "Leaf 3", "int_Bin_Tree", "包装整数 3 为叶节点"),
            (0.24, "02", "Leaf 6", "int_Bin_Tree", "包装整数 6 为叶节点"),
            (0.42, "03", "Node (Leaf 3, Leaf 6)", "左子树", "组合两枚叶节点形成子树"),
            (0.62, "04", "Leaf (-7)", "int_Bin_Tree", "包装负整数 -7 为右叶"),
            (0.80, "05", "Node (Left, Leaf -7)", "bin_tree 根", "完成完整二叉树值构造"),
        ]
        for idx, (st_p, num, expr, tag, note) in enumerate(steps_c):
            ry = by + 68 + idx * 40
            vis = intro(p1, st_p, 0.14)
            is_cur = (p1 >= st_p) and (idx == len(steps_c) - 1 or p1 < steps_c[idx + 1][0])
            bg_c = theme.primary if is_cur else theme.dark_glass
            box(canvas, lx + 24, ry, lw - 48, 34, 10, bg_c, (0.48 if is_cur else 0.78) * a0)
            if is_cur:
                box(canvas, lx + 24, ry, lw - 48, 34, 10, theme.highlight, 0.85 * a0, 1.8)
            box(canvas, lx + 34, ry + 5, 38, 24, 12, theme.amber if is_cur else (theme.secondary if vis > 0.5 else "#32265a"), a0)
            draw_en(canvas, num, lx + 53, ry + 22, sz=13, c=theme.white, a=a0, align=0.5)
            alpha_row = (0.35 + 0.65 * vis) * a0
            draw_text(canvas, expr, lx + 86, ry + 23, 18.5, theme.highlight if is_cur else theme.white, is_cur, family="Menlo", maxw=275, a=alpha_row)
            draw_text(canvas, note, lx + 372, ry + 23, 17.5, theme.ice, False, maxw=260, a=alpha_row)
            status_txt = "已构造 ✓" if vis > 0.85 else ("构造中…" if vis > 0.05 else "待构造")
            draw_text(canvas, status_txt, lx + lw - 38, ry + 23, 16.5, theme.accent if vis > 0.85 else theme.ice, True, align=1.0, a=alpha_row)
    else:
        box(canvas, lx + 24, by + 20, 206, 32, 16, theme.amber, a0)
        draw_text(canvas, "递归调用栈帧追踪", lx + 127, by + 42, 18, theme.white, True, align=0.5, a=a0)
        draw_math(canvas, "sum_tree bin_tree 逐层展开与归约", lx + 246, by + 43, sz=21, c=theme.highlight, bold=True, maxw=lw - 270, a=a0)

        # Build live active stack frames depending on p2
        frames: list[tuple[str, str, str, bool, bool]] = []
        root_state = "等待左右子树..." if p2 < 0.52 else ("9 + sum_tree(Leaf -7)" if p2 < 0.78 else "返回 9 + (-7) = 2 ✓")
        frames.append(("Frame 0", "sum_tree (Root Node)", root_state, p2 < 0.10 or p2 >= 0.78, p2 >= 0.78))

        if 0.08 <= p2 < 0.64:
            l_state = "匹配 Node(l, r)..." if p2 < 0.34 else ("3 + sum_tree(Leaf 6)" if p2 < 0.52 else "返回 3 + 6 = 9 ✓")
            frames.append(("Frame 1", "sum_tree (Left Node)", l_state, (0.10 <= p2 < 0.24) or (0.52 <= p2 < 0.64), p2 >= 0.52))
        elif p2 >= 0.64:
            frames.append(("Frame 1", "sum_tree (Leaf (-7))", "匹配 Leaf (-7) → -7 ✓" if p2 >= 0.70 else "进入右叶 Leaf (-7)...", 0.64 <= p2 < 0.78, p2 >= 0.70))

        if 0.22 <= p2 < 0.38:
            frames.append(("Frame 2", "sum_tree (Leaf 3)", "匹配 Leaf 3 → 返回 3 ✓", True, p2 >= 0.30))
        elif 0.38 <= p2 < 0.52:
            frames.append(("Frame 2", "sum_tree (Leaf 6)", "匹配 Leaf 6 → 返回 6 ✓", True, p2 >= 0.46))

        for fi, (ftag, fcall, fstate, fact, fdone) in enumerate(frames):
            fy = by + 72 + fi * 64
            indent = fi * 20
            fw = lw - 48 - indent
            fx = lx + 24 + indent
            bg_c = "#3a250a" if fact else ("#12312e" if fdone else theme.dark_glass)
            bd_c = theme.highlight if fact else (theme.accent if fdone else theme.ice)
            box(canvas, fx, fy, fw, 52, 13, bg_c, 0.90 * a0)
            box(canvas, fx, fy, fw, 52, 13, bd_c, (0.95 if fact else 0.45) * a0, 2.2 if fact else 1.3)
            box(canvas, fx + 12, fy + 11, 86, 30, 15, theme.amber if fact else (theme.secondary if fdone else theme.primary), a0)
            draw_en(canvas, ftag, fx + 55, fy + 31, sz=14, c=theme.white, a=a0, align=0.5)
            draw_text(canvas, fcall, fx + 110, fy + 33, 19, theme.white, True, family="Menlo", maxw=260, a=a0)
            draw_text(canvas, fstate, fx + fw - 16, fy + 33, 18, theme.highlight if fact else (theme.accent if fdone else theme.ice), fact or fdone, align=1.0, maxw=265, a=a0)

        # Bottom summary bar of stack
        res_txt = "当前归约进度：左子树 = 9，右叶 = -7，总和 = 2 ✓" if p2 >= 0.78 else (
            "左子树已归约返回 9，正在求值右分支 Leaf (-7)" if p2 >= 0.64 else (
                "正在展开左子树 Node (Leaf 3, Leaf 6)" if p2 >= 0.10 else "进入根节点 Node，按模式拆分为左右子调用"
            )
        )
        draw_math(canvas, res_txt, lx + lw * 0.5, by + bh - 16, sz=19, c=theme.accent if p2 >= 0.78 else theme.ice, bold=True, align=0.5, maxw=lw - 48, a=a0)

    # ------------------------------------------------------------------
    # RIGHT PANEL: Glowing Binary Tree Runtime Graph
    # ------------------------------------------------------------------
    rx, ry, rw, rh = 918, 258, 906, 656
    panel(canvas, rx, ry, rw, rh, theme, r=24, light=False, active=in_phase2, a=a0)
    # Subtle inner grid
    for gx in range(rx + 64, rx + rw - 20, 76):
        line(canvas, gx, ry + 62, gx, ry + rh - 68, theme.ice, 0.055 * a0, 1.0)
    for gy in range(ry + 90, ry + rh - 68, 76):
        line(canvas, rx + 24, gy, rx + rw - 24, gy, theme.ice, 0.055 * a0, 1.0)

    # Right panel header bar
    box(canvas, rx + 20, ry + 18, rw - 40, 44, 14, theme.dark_glass, 0.88 * a0)
    draw_en(canvas, "RUNTIME HEAP TREE  ·  bin_tree : int_Bin_Tree", rx + 42, ry + 47, sz=17, c=theme.accent, a=a0)
    hdr_r = "DFS 模式匹配求值" if in_phase2 else "自底向上构造中"
    draw_text(canvas, hdr_r, rx + rw - 42, ry + 47, 18, theme.highlight if in_phase2 else theme.ice, True, align=1.0, a=a0)

    # Tree node coordinates inside right canvas
    pos = {
        "root": (rx + rw * 0.50, ry + 158),
        "left": (rx + rw * 0.29, ry + 332),
        "rleaf": (rx + rw * 0.72, ry + 332),
        "lleaf3": (rx + rw * 0.16, ry + 498),
        "lleaf6": (rx + rw * 0.42, ry + 498),
    }

    # Construction scale factors in Phase 1 (all 1.0 in Phase 2)
    sc_l3 = 1.0 if in_phase2 else intro(p1, 0.05, 0.16)
    sc_l6 = 1.0 if in_phase2 else intro(p1, 0.21, 0.16)
    sc_left = 1.0 if in_phase2 else intro(p1, 0.39, 0.16)
    sc_r7 = 1.0 if in_phase2 else intro(p1, 0.59, 0.16)
    sc_root = 1.0 if in_phase2 else intro(p1, 0.77, 0.16)

    # Active & return states for nodes
    act_node = ""
    if not in_phase2:
        if p1 < 0.21:
            act_node = "lleaf3"
        elif p1 < 0.39:
            act_node = "lleaf6"
        elif p1 < 0.59:
            act_node = "left"
        elif p1 < 0.77:
            act_node = "rleaf"
        else:
            act_node = "root"
    else:
        if p2 < 0.10:
            act_node = "root"
        elif p2 < 0.24 or (0.52 <= p2 < 0.64):
            act_node = "left"
        elif p2 < 0.38:
            act_node = "lleaf3"
        elif p2 < 0.52:
            act_node = "lleaf6"
        elif p2 < 0.78:
            act_node = "rleaf"
        else:
            act_node = "root"

    done_map: dict[str, str | None] = {
        "lleaf3": "→ 3" if (in_phase2 and p2 >= 0.30) else None,
        "lleaf6": "→ 6" if (in_phase2 and p2 >= 0.46) else None,
        "left": "= 9" if (in_phase2 and p2 >= 0.54) else None,
        "rleaf": "→ -7" if (in_phase2 and p2 >= 0.70) else None,
        "root": "= 2" if (in_phase2 and p2 >= 0.82) else None,
    }

    # Draw glowing tree edges (connecting children to parents as parents appear)
    edges = [
        ("left", "lleaf3", sc_left, in_phase2 and (0.22 <= p2 < 0.38)),
        ("left", "lleaf6", sc_left, in_phase2 and (0.38 <= p2 < 0.52)),
        ("root", "left", sc_root, in_phase2 and (0.08 <= p2 < 0.64)),
        ("root", "rleaf", sc_root, in_phase2 and (0.64 <= p2 < 0.88)),
    ]
    for parent_k, child_k, esc, hot in edges:
        if esc <= 0.02:
            continue
        x1, y1 = pos[parent_k]
        x2, y2 = pos[child_k]
        ec = theme.highlight if hot else theme.accent
        arrow(canvas, x1, y1 + 36, x2, y2 - 36, esc, ec, w=4.2 if hot else 3.0, head=13, a=(0.95 if hot else 0.72) * a0)
        if esc > 0.85:
            traveling_pulse(canvas, x1, y1 + 36, x2, y2 - 36, t, theme.highlight if hot else theme.accent, speed=0.85 if hot else 0.45, a=a0)

    # Edge labels (l / r) positioned cleanly away from nodes & pills
    if sc_root > 0.7:
        draw_text(canvas, "left_tree", (pos["root"][0] + pos["left"][0]) * 0.5 - 88, (pos["root"][1] + pos["left"][1]) * 0.5 - 12, 15.5, theme.ice, False, family="Menlo", a=0.78 * a0)
        draw_text(canvas, "right_tree", (pos["root"][0] + pos["rleaf"][0]) * 0.5 + 22, (pos["root"][1] + pos["rleaf"][1]) * 0.5 - 12, 15.5, theme.ice, False, family="Menlo", a=0.78 * a0)

    # Draw all 5 tree nodes with non-overlapping return-value pill offsets
    _draw_tree_node(canvas, *pos["lleaf3"], "Leaf", "Leaf 3", True, sc_l3, act_node == "lleaf3", done_map["lleaf3"], theme, a0, pill_offset=(0, 56))
    _draw_tree_node(canvas, *pos["lleaf6"], "Leaf", "Leaf 6", True, sc_l6, act_node == "lleaf6", done_map["lleaf6"], theme, a0, pill_offset=(0, 56))
    _draw_tree_node(canvas, *pos["left"], "(l, r)", "", False, sc_left, act_node == "left", done_map["left"], theme, a0, pill_offset=(-96, 0))
    _draw_tree_node(canvas, *pos["rleaf"], "Leaf", "Leaf (-7)", True, sc_r7, act_node == "rleaf", done_map["rleaf"], theme, a0, pill_offset=(0, 56))
    _draw_tree_node(canvas, *pos["root"], "(l, r)", "", False, sc_root, act_node == "root", done_map["root"], theme, a0, pill_offset=(98, 0))

    # Animated DFS cursor orb gliding between tree nodes in Phase 2
    if in_phase2:
        waypoints = [
            (0.00, pos["root"]),
            (0.12, pos["left"]),
            (0.26, pos["lleaf3"]),
            (0.40, pos["lleaf6"]),
            (0.54, pos["left"]),
            (0.66, pos["rleaf"]),
            (0.82, pos["root"]),
            (1.01, pos["root"]),
        ]
        ox, oy = pos["root"]
        for wi in range(len(waypoints) - 1):
            w0, p0 = waypoints[wi]
            w1, p1_pt = waypoints[wi + 1]
            if w0 <= p2 < w1:
                seg_u = intro(p2, w0, max(0.04, (w1 - w0) * 0.65))
                ox = mix(p0[0], p1_pt[0], seg_u)
                oy = mix(p0[1], p1_pt[1], seg_u)
                break
        pulse = 1.0 + 0.14 * math.sin(t * 7.0)
        glow(canvas, ox, oy - 58, 34 * pulse, theme.highlight, 0.55 * a0)
        dot(canvas, ox, oy - 58, 11 * pulse, theme.highlight, a0)
        dot(canvas, ox, oy - 58, 5.5, theme.white, a0)

    # Connector arrow + pulse from left stack/queue to right tree
    arrow(canvas, lx + lw + 6, 770, rx - 8, 770, 1.0, theme.highlight if in_phase2 else theme.accent, w=4.0, head=15, a=a0)
    traveling_pulse(canvas, lx + lw + 6, 770, rx - 8, 770, t, theme.highlight if in_phase2 else theme.accent, speed=1.2, a=a0)

    # Bottom footer inside right panel
    box(canvas, rx + 24, ry + rh - 58, rw - 48, 40, 14, theme.dark_glass, 0.90 * a0)
    if not in_phase2:
        n_built = sum(1 for sc in (sc_l3, sc_l6, sc_left, sc_r7, sc_root) if sc > 0.5)
        foot_txt = f"已分配代数数据节点：{n_built} / 5   |   构造器自动保证类型安全 int_Bin_Tree"
    else:
        if p2 >= 0.78:
            foot_txt = "归约完成：sum_tree bin_tree = (3 + 6) + (-7) = 2 : int ✓"
        elif p2 >= 0.64:
            foot_txt = "左子树归约结果 9 已返回，继续模式匹配右分支 Leaf (-7)"
        else:
            foot_txt = "模式匹配自动解构 Node(l, r) 与 Leaf n，按结构递归求值"
    draw_math(canvas, foot_txt, rx + rw * 0.5, ry + rh - 31, sz=20.5, c=theme.highlight if (in_phase2 and p2 >= 0.78) else theme.white, bold=True, align=0.5, maxw=rw - 80, a=a0)
