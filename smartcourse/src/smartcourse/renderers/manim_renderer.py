"""Manim 0.19.0 renderer driven directly by VisualPlan and DeckTheme."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from smartcourse.agents.visual_code import VisualPlan
from smartcourse.contracts.pptx_theme import DeckTheme, default_style_contract
from smartcourse.contracts.primitives import (
    DirectedComputeGraph,
    Plane2DPlot,
    StepTracePanel,
    StructuredTableMatrix,
)
from smartcourse.runtime.rule_engine import RuleEngine

DEFAULT_MANIM_PY = "/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-runtime/manim-env/bin/python"


def _norm_to_manim_rect(box: list[float], fw: float = 14.222, fh: float = 8.0) -> tuple[float, float, float, float]:
    """Return (cx, cy, w, h) in Manim scene coordinates."""
    x, y, w, h = box
    mw = w * fw
    mh = h * fh
    cx = -fw / 2.0 + (x + w / 2.0) * fw
    cy = fh / 2.0 - (y + h / 2.0) * fh
    return (round(cx, 3), round(cy, 3), round(mw, 3), round(mh, 3))


def generate_manim_scene_source(
    plan: VisualPlan,
    slide_title: str,
    theme: DeckTheme | None = None,
    duration_s: float = 4.0,
    layout_json_path: str = "",
    beat_timings: list[dict[str, Any]] | None = None,
) -> str:
    """Emit deterministic flat-style Manim 0.19.0 Python scene with beat-synced progressive animations."""
    ns = theme.native_style if theme else {}
    sc = theme.get_style_contract() if theme is not None else default_style_contract()
    card_mode = str(sc.get("card_container_mode", "open_canvas"))
    card_fill = str(sc.get("card_fill_hex", "#FFFFFF"))
    card_border = str(sc.get("card_border_hex", ns.get("chrome_primary", "#0066B3")))
    bullet_sym = "•  " if sc.get("bullet_marker") == "dot" else "✓  "
    bg = ns.get("bg", "#D6DFE8")
    primary = ns.get("chrome_primary", "#0066B3")
    title_c = ns.get("title", "#145396")
    accent = ns.get("accent", "#0000FF")
    amber = ns.get("highlight_amber", "#D97706")
    amber_bg = ns.get("highlight_amber_bg", "#FEF3C7")
    ghost = ns.get("ghost_gray", "#94A3B8")
    ink = ns.get("ink", "#111111")
    mint = ns.get("node_mint", "#DFF6E6")
    lav = ns.get("sum_lavender", "#EBE2FF")
    ice = ns.get("act_ice", "#F0F4FD")
    hdr = ns.get("header_pale", "#DCE9F7")
    blank_png = theme.blank_slide_png if (theme and Path(theme.blank_slide_png).is_file()) else ""
    safe_x = theme.safe_zone_manim[0] if theme else -6.3

    beats = beat_timings or []
    t_total = round(max(float(duration_s), float(beats[-1]["end_s"]) if beats else float(duration_s)), 3)
    if len(beats) >= 3:
        t_b1_end = round(float(beats[0]["end_s"]), 3)
        t_b2_end = round(float(beats[1]["end_s"]), 3)
    elif len(beats) == 2:
        t_b1_end = round(float(beats[0]["end_s"]), 3)
        t_b2_end = round(min(t_total - 0.6, t_b1_end + max(1.2, (t_total - t_b1_end) * 0.55)), 3)
    else:
        t_b1_end = round(t_total * 0.30, 3)
        t_b2_end = round(t_total * 0.68, 3)

    lines = [
        "import json",
        "from pathlib import Path",
        "import numpy as np",
        "from manim import *",
        "",
        "Text.set_default(font='Noto Sans CJK SC')",
        f"config.background_color = {bg!r}",
        f"CARD_MODE = {card_mode!r}",
        f"CARD_FILL = {card_fill!r}",
        f"CARD_BORDER = {card_border!r}",
        f"BG = {bg!r}",
        f"PRIMARY = {primary!r}",
        f"TITLE_C = {title_c!r}",
        f"ACCENT = {accent!r}",
        f"AMBER = {amber!r}",
        f"AMBER_BG = {amber_bg!r}",
        f"GHOST = {ghost!r}",
        f"INK = {ink!r}",
        f"MINT = {mint!r}",
        f"LAV = {lav!r}",
        f"ICE = {ice!r}",
        f"HDR = {hdr!r}",
        "",
        "def _fit_in_box(mob, cx, cy, bw, bh, pad=0.14):",
        "    tw = max(0.3, bw - pad * 2.0)",
        "    th = max(0.25, bh - pad * 2.0)",
        "    if mob.width > tw and mob.width > 1e-4:",
        "        mob.scale(tw / mob.width)",
        "    if mob.height > th and mob.height > 1e-4:",
        "        mob.scale(th / mob.height)",
        "    mob.move_to(np.array([cx, cy, 0.0]))",
        "    return mob",
        "",
        "def _panel(title, cx, cy, bw, bh, highlighted=False):",
        "    # Strictly follows DeckTheme.style_contract (open_canvas vs card_panels)",
        "    if CARD_MODE == 'card_panels':",
        "        col = AMBER if highlighted else CARD_BORDER",
        "        bgc = AMBER_BG if highlighted else HDR",
        "        outer = Rectangle(width=bw, height=bh, stroke_color=col, stroke_width=2.6 if highlighted else 1.8, fill_color=CARD_FILL, fill_opacity=1.0)",
        "        outer.move_to(np.array([cx, cy, 0.0]))",
        "        bar_h = min(0.46, max(0.32, bh * 0.16))",
        "        bar = Rectangle(width=bw, height=bar_h, stroke_color=col, stroke_width=2.0 if highlighted else 1.6, fill_color=bgc, fill_opacity=1.0)",
        "        bar.move_to(np.array([cx, cy + bh / 2.0 - bar_h / 2.0, 0.0]))",
        "        ttl = Text(title, font='Noto Sans CJK SC', font_size=18, color=AMBER if highlighted else TITLE_C)",
        "        if ttl.width > bw - 0.3:",
        "            ttl.scale_to_fit_width(bw - 0.3)",
        "        ttl.move_to(np.array([cx - bw / 2.0 + ttl.width / 2.0 + 0.14, bar.get_center()[1], 0.0]))",
        "        return VGroup(outer, bar, ttl), (cx, cy - bar_h / 2.0, max(0.3, bw - 0.18), max(0.3, bh - bar_h - 0.12))",
        "    col = AMBER if highlighted else ACCENT",
        "    top_y = cy + bh / 2.0",
        "    left_x = cx - bw / 2.0",
        "    bar_h = min(0.42, max(0.30, bh * 0.14))",
        "    hdr_y = top_y - bar_h / 2.0",
        "    sq = Rectangle(width=0.17, height=0.17, stroke_color=col, stroke_width=2.4, fill_opacity=0.0)",
        "    sq.move_to(np.array([left_x + 0.14, hdr_y, 0.0]))",
        "    ttl = Text(title, font='Noto Sans CJK SC', font_size=20, color=col)",
        "    if ttl.width > bw - 0.5:",
        "        ttl.scale_to_fit_width(bw - 0.5)",
        "    ttl.move_to(np.array([left_x + 0.32 + ttl.width / 2.0, hdr_y, 0.0]))",
        "    parts = [sq, ttl]",
        "    if highlighted:",
        "        ft = Text('变化重点', font='Noto Sans CJK SC', font_size=13, color='#FFFFFF')",
        "        fb = Rectangle(width=ft.width + 0.18, height=ft.height + 0.10, fill_color=AMBER, fill_opacity=1.0, stroke_width=0.0)",
        "        tx = ttl.get_right()[0] + 0.18 + fb.width / 2.0",
        "        if tx + fb.width / 2.0 < left_x + bw:",
        "            fb.move_to(np.array([tx, hdr_y, 0.0]))",
        "            ft.move_to(fb.get_center())",
        "            parts.extend([fb, ft])",
        "    inner_cy = cy - bar_h / 2.0",
        "    inner_bh = max(0.3, bh - bar_h - 0.08)",
        "    return VGroup(*parts), (cx, inner_cy, max(0.3, bw - 0.14), inner_bh)",
        "",
        "def _make_label_pill(txt_str, color, font_size=14):",
        "    t = Text(str(txt_str), font='Noto Sans CJK SC', font_size=font_size, color=color)",
        "    bg = Rectangle(width=t.width + 0.08, height=t.height + 0.04, fill_color=BG, fill_opacity=0.92, stroke_width=0.0)",
        "    bg.move_to(t.get_center())",
        "    return VGroup(bg, t)",
        "",
        "def _place_scatter_label(pill, dot_pt, ax_bounds, vline_xs, placed_boxes, dot_pts):",
        "    ax_l, ax_b, ax_r, ax_t = ax_bounds",
        "    pw, ph = float(pill.width), float(pill.height)",
        "    cands = [",
        "        (0.0, ph * 0.5 + 0.18),",
        "        (pw * 0.45 + 0.12, ph * 0.5 + 0.16),",
        "        (-pw * 0.45 - 0.12, ph * 0.5 + 0.16),",
        "        (pw * 0.45 + 0.12, -ph * 0.5 - 0.16),",
        "        (-pw * 0.45 - 0.12, -ph * 0.5 - 0.16),",
        "        (0.0, -ph * 0.5 - 0.18),",
        "        (pw * 0.55 + 0.22, 0.06),",
        "        (-pw * 0.55 - 0.22, 0.06),",
        "        (0.0, ph * 1.5 + 0.28),",
        "        (pw * 0.55 + 0.26, ph * 1.35 + 0.24),",
        "        (-pw * 0.55 - 0.26, ph * 1.35 + 0.24),",
        "        (pw * 0.85 + 0.30, ph * 0.5 + 0.20),",
        "        (-pw * 0.85 - 0.30, ph * 0.5 + 0.20),",
        "        (0.0, ph * 2.5 + 0.34),",
        "        (pw * 0.70 + 0.24, ph * 2.3 + 0.30),",
        "        (pw * 1.05 + 0.34, ph * 1.4 + 0.22),",
        "    ]",
        "    best_pos = np.array([min(ax_r - pw / 2.0 - 0.04, max(ax_l + pw / 2.0 + 0.05, float(dot_pt[0]))), float(dot_pt[1]) + ph * 0.5 + 0.18, 0.0])",
        "    best_pen = 1e9",
        "    for ox, oy in cands:",
        "        cx = min(ax_r - pw / 2.0 - 0.04, max(ax_l + pw / 2.0 + 0.05, float(dot_pt[0] + ox)))",
        "        cy = float(dot_pt[1] + oy)",
        "        x0, x1 = cx - pw / 2.0, cx + pw / 2.0",
        "        y0, y1 = cy - ph / 2.0, cy + ph / 2.0",
        "        pen = 0.0",
        "        if y0 < ax_b + 0.08:",
        "            pen += 180.0 + 60.0 * (ax_b + 0.08 - y0)",
        "        if y1 > ax_t - 0.04:",
        "            pen += 50.0 + 30.0 * (y1 - (ax_t - 0.04))",
        "        for vx in vline_xs:",
        "            if (x0 - 0.06) <= vx <= (x1 + 0.06):",
        "                pen += 95.0",
        "        for bx0, by0, bx1, by1 in placed_boxes:",
        "            ix = min(x1, bx1) - max(x0, bx0)",
        "            iy = min(y1, by1) - max(y0, by0)",
        "            if ix > -0.06 and iy > -0.06:",
        "                pen += 450.0",
        "        for dp in dot_pts:",
        "            if (x0 - 0.08) <= dp[0] <= (x1 + 0.08) and (y0 - 0.08) <= dp[1] <= (y1 + 0.08):",
        "                pen += 80.0",
        "        pen += 0.35 * float(np.hypot(cx - dot_pt[0], cy - dot_pt[1]))",
        "        if pen < best_pen:",
        "            best_pen = pen",
        "            best_pos = np.array([cx, cy, 0.0])",
        "    # Final collision-free vertical step if all candidates still touch an earlier box",
        "    for _step in range(5):",
        "        x0, x1 = best_pos[0] - pw / 2.0, best_pos[0] + pw / 2.0",
        "        y0, y1 = best_pos[1] - ph / 2.0, best_pos[1] + ph / 2.0",
        "        hit_b = any((min(x1, bx1) - max(x0, bx0) > -0.05 and min(y1, by1) - max(y0, by0) > -0.05) for bx0, by0, bx1, by1 in placed_boxes)",
        "        if not hit_b:",
        "            break",
        "        best_pos[1] += ph + 0.12",
        "    pill.move_to(best_pos)",
        "    placed_boxes.append((best_pos[0] - pw / 2.0, best_pos[1] - ph / 2.0, best_pos[0] + pw / 2.0, best_pos[1] + ph / 2.0))",
        "    return pill",
        "",
        "class SmartScene(Scene):",
        "    def construct(self):",
        "        elapsed = 0.0",
        "        def _play(*a, run_time=0.75, rate_func=None):",
        "            nonlocal elapsed",
        "            if a:",
        "                kw = {'run_time': run_time}",
        "                if rate_func is not None:",
        "                    kw['rate_func'] = rate_func",
        "                self.play(*a, **kw)",
        "                elapsed += float(run_time)",
        "        def _wait_until(t_target):",
        "            nonlocal elapsed",
        "            dt = round(float(t_target) - elapsed, 3)",
        "            if dt > 0.06:",
        "                self.wait(dt)",
        "                elapsed += dt",
    ]
    if blank_png:
        lines.extend([
            f"        bg_img = ImageMobject({blank_png!r})",
            "        bg_img.set(width=config.frame_width, height=config.frame_height)",
            "        bg_img.move_to(ORIGIN)",
            "        bg_img.z_index = -20",
            "        self.add(bg_img)",
        ])
    lines.extend([
        f"        slide_ttl = Text({slide_title!r}, font='Noto Sans CJK SC', font_size=29, color=TITLE_C)",
        f"        slide_ttl.move_to(np.array([{safe_x:.3f} + slide_ttl.width / 2.0, 3.08, 0.0]))",
        "        self.add(slide_ttl)",
        "        tracked = {}",
        "        stage1_mobs = []",
        "        stage1_hi = []",
        "        stage2_ops = []",
        "        stage3_mobs = []",
        "        stage3_hi = []",
    ])

    for idx, prim in enumerate(plan.primitives):
        nb = plan.layout.boxes_norm.get(prim.element_id)
        if not nb:
            continue
        cx, cy, bw, bh = _norm_to_manim_rect(nb)
        var = f"p_{idx}"
        panel_title = "核心公式与条件" if (isinstance(prim, StepTracePanel) and str(prim.title).strip() == str(slide_title).strip()) else prim.title
        lines.append(f"        {var}_shell, ({var}_cx, {var}_cy, {var}_bw, {var}_bh) = _panel({panel_title!r}, {cx}, {cy}, {bw}, {bh}, highlighted={prim.highlighted!r})")
        lines.append(f"        {var}_body = VGroup()")

        if isinstance(prim, StepTracePanel):
            clean_steps = [str(s).strip() for s in (prim.steps or []) if str(s).strip()][:2]
            if not clean_steps:
                clean_steps = [slide_title]
            lines.append(f"        _step_rows = VGroup()")
            for s_line in clean_steps:
                row_txt = f"{bullet_sym}{s_line}"
                lines.append(
                    f"        _step_rows.add(Text({row_txt!r}, font='Noto Sans CJK SC', font_size=19, color=AMBER if {prim.highlighted!r} else INK))"
                )
            lines.extend([
                "        _step_rows.arrange(DOWN, aligned_edge=LEFT, buff=0.07)",
                f"        _fit_in_box(_step_rows, {var}_cx, {var}_cy, {var}_bw, {var}_bh, pad=0.06)",
                f"        _step_rows.align_to({var}_shell, LEFT).shift(RIGHT * 0.24)",
                f"        {var}_body.add(_step_rows)",
                f"        {var}_grp = VGroup({var}_shell, {var}_body)",
                f"        tracked[{prim.element_id!r}] = {var}_grp",
                f"        stage1_mobs.append({var}_grp)",
            ])
        elif isinstance(prim, DirectedComputeGraph):
            lines.extend([
                f"        _nodes = {prim.nodes!r}",
                f"        _edges = {prim.edges!r}",
                f"        _hi_nodes = {list(prim.highlighted_nodes)!r}",
                f"        _hi_edges = {list(prim.highlighted_edges)!r}",
                "        _layers = {}",
                "        for _nd in _nodes: _layers.setdefault(int(_nd.get('layer', 0)), []).append(_nd)",
                "        _lks = sorted(_layers.keys())",
                "        _pos = {}",
                f"        _rad = min(0.32, {var}_bh / (2.7 * max(1, max(len(_v) for _v in _layers.values()))))",
                "        for _li, _lk in enumerate(_lks):",
                "            _grp = _layers[_lk]",
                f"            _nx = {var}_cx - {var}_bw * 0.39 + (_li / float(max(1, len(_lks) - 1))) * {var}_bw * 0.78",
                "            for _ni, _nd in enumerate(_grp):",
                f"                _ny = {var}_cy + {var}_bh * 0.40 - ((_ni + 0.5) / float(len(_grp))) * {var}_bh * 0.80",
                "                _pos[str(_nd['id'])] = np.array([_nx, _ny, 0.0])",
                "        _placed_elbls = []",
                "        _out_deg = {}",
                "        _in_deg = {}",
                "        for _ed0 in _edges:",
                "            _out_deg[str(_ed0['src'])] = _out_deg.get(str(_ed0['src']), 0) + 1",
                "            _in_deg[str(_ed0['dst'])] = _in_deg.get(str(_ed0['dst']), 0) + 1",
                "        for _ed in _edges:",
                "            _p0, _p1 = _pos[str(_ed['src'])], _pos[str(_ed['dst'])]",
                "            _dv = _p1 - _p0",
                "            _dl = max(float(np.linalg.norm(_dv)), 1e-4)",
                "            _u = _dv / _dl",
                "            _ehi = str(_ed.get('id', '')) in _hi_edges",
                "            _s_pt = _p0 + _u * (_rad + 0.02)",
                "            _e_pt = _p1 - _u * (_rad + 0.05)",
                "            _ar = Arrow(_s_pt, _e_pt, buff=0.0, stroke_width=2.6 if _ehi else 1.8, tip_length=0.15, max_tip_length_to_length_ratio=0.16, color=AMBER if _ehi else INK)",
                f"            {var}_body.add(_ar)",
                "            if _ehi:",
                "                stage1_hi.append(_ar)",
                "            if _ed.get('label'):",
                "                _el = Text(str(_ed['label']), font='Noto Sans CJK SC', font_size=13, color=AMBER if _ehi else INK)",
                "                _is_div = _out_deg.get(str(_ed['src']), 1) > 1 and _in_deg.get(str(_ed['dst']), 1) <= 1",
                "                if abs(_p1[0] - _p0[0]) < 0.25:",
                "                    _epos = 0.50 * (_s_pt + _e_pt) + np.array([0.46, 0.0, 0.0])",
                "                elif _p1[1] > _p0[1] + 0.12:",
                "                    _epos = (0.48 * _s_pt + 0.52 * _e_pt + np.array([0.0, 0.24, 0.0])) if _is_div else (0.56 * _s_pt + 0.44 * _e_pt + np.array([0.04, -0.22, 0.0]))",
                "                elif _p1[1] < _p0[1] - 0.12:",
                "                    _epos = (0.48 * _s_pt + 0.52 * _e_pt + np.array([0.0, -0.24, 0.0])) if _is_div else (0.56 * _s_pt + 0.44 * _e_pt + np.array([0.04, 0.22, 0.0]))",
                "                else:",
                "                    _epos = 0.36 * _s_pt + 0.64 * _e_pt + np.array([-0.14, 0.14, 0.0])",
                "                _el.move_to(_epos)",
                "                for _pb in _placed_elbls:",
                "                    _ex0, _ey0 = float(_el.get_left()[0]), float(_el.get_bottom()[1])",
                "                    _ex1, _ey1 = float(_el.get_right()[0]), float(_el.get_top()[1])",
                "                    if min(_ex1, _pb[2]) - max(_ex0, _pb[0]) > 0.02 and min(_ey1, _pb[3]) - max(_ey0, _pb[1]) > 0.02:",
                "                        _nudge = (UP * 0.26 if _p1[1] > _p0[1] else DOWN * 0.26) if _is_div else (DOWN * 0.24 if _p1[1] > _p0[1] else UP * 0.24)",
                "                        _el.shift(_nudge)",
                "                _placed_elbls.append((float(_el.get_left()[0]), float(_el.get_bottom()[1]), float(_el.get_right()[0]), float(_el.get_top()[1])))",
                f"                {var}_body.add(_el)",
                "                if _ehi:",
                "                    stage1_hi.append(_el)",
                "        for _nd in _nodes:",
                "            _nid = str(_nd['id'])",
                "            _nhi = _nid in _hi_nodes",
                "            _role = str(_nd.get('role', 'input'))",
                "            _fc = AMBER_BG if _nhi else (LAV if _role == 'sum' else (ICE if _role == 'act' else MINT))",
                "            _ec = AMBER if _nhi else INK",
                "            if _role == 'act':",
                "                _sh = Rectangle(width=_rad * 2.1, height=_rad * 1.8, fill_color=_fc, fill_opacity=1.0, stroke_color=_ec, stroke_width=2.6 if _nhi else 1.8)",
                "            else:",
                "                _sh = Circle(radius=_rad, fill_color=_fc, fill_opacity=1.0, stroke_color=_ec, stroke_width=2.6 if _nhi else 1.8)",
                "            _sh.move_to(_pos[_nid])",
                "            _nt = Text(str(_nd.get('label', _nid)), font='Noto Sans CJK SC', font_size=13, color=AMBER if _nhi else INK)",
                "            if _nt.width > _rad * 1.8: _nt.scale_to_fit_width(_rad * 1.8)",
                "            _nt.move_to(_pos[_nid])",
                "            _ng = VGroup(_sh, _nt)",
                f"            {var}_body.add(_ng)",
                "            if _nhi:",
                "                stage1_hi.append(_ng)",
                f"        {var}_grp = VGroup({var}_shell, {var}_body)",
                f"        tracked[{prim.element_id!r}] = {var}_grp",
                f"        stage1_mobs.append({var}_grp)",
            ])
        elif isinstance(prim, Plane2DPlot):
            lines.extend([
                f"        _xr = {list(prim.x_range)!r}",
                f"        _yr = {list(prim.y_range)!r}",
                "        _xstep = round(max(0.1, (_xr[1] - _xr[0]) / 4.0), 2)",
                "        _ystep = round(max(0.1, (_yr[1] - _yr[0]) / 3.0), 2)",
                f"        _ax = Axes(x_range=[_xr[0], _xr[1], _xstep], y_range=[_yr[0], _yr[1], _ystep], x_length={var}_bw * 0.78, y_length={var}_bh * 0.68, tips=False, axis_config={{'color': INK, 'stroke_width': 2.0}})",
                f"        _ax.move_to(np.array([{var}_cx + 0.12, {var}_cy - 0.04, 0.0]))",
                f"        {var}_static = VGroup(_ax)",
                "        _xt_vals = [0.0, 0.5, 1.0, 1.5, 2.0] if (abs(_xr[0]) < 1e-4 and abs(_xr[1] - 2.0) < 1e-4) else [round(float(v), 1) for v in np.linspace(_xr[0], _xr[1], 5)]",
                "        for _xv in _xt_vals:",
                "            if _xr[0] - 1e-4 <= _xv <= _xr[1] + 1e-4:",
                "                _tl = Text(f'{_xv:.1f}', font='Noto Sans CJK SC', font_size=12, color=INK).next_to(_ax.c2p(_xv, _yr[0]), DOWN, buff=0.12)",
                f"                {var}_static.add(_tl)",
                "        _yt_vals = [0.0, 1.0] if (_yr[0] <= 0.0 and _yr[1] <= 1.35) else [round(float(v), 1) for v in np.linspace(max(0.0, _yr[0]), _yr[1], 4)]",
                "        for _yv in _yt_vals:",
                "            if _yr[0] - 1e-4 <= _yv <= _yr[1] + 1e-4:",
                "                _yl = Text(f'{_yv:g}', font='Noto Sans CJK SC', font_size=12, color=INK).next_to(_ax.c2p(_xr[0], _yv), LEFT, buff=0.14)",
                f"                {var}_static.add(_yl)",
                f"        _ref_pts = {list(map(list, prim.reference_curve_points))!r}",
                f"        _c_pts = {list(map(list, prim.curve_points))!r}",
                f"        _tlines = {prim.threshold_lines!r}",
                f"        _spts = {prim.scatter_points!r}",
                "        _ax_bounds = (float(_ax.c2p(_xr[0], _yr[0])[0]), float(_ax.c2p(_xr[0], _yr[0])[1]), float(_ax.c2p(_xr[1], _yr[1])[0]), float(_ax.c2p(_xr[1], _yr[1])[1]))",
                "        _vline_xs = [float(_ax.c2p(float(_d['value']), _yr[0])[0]) for _d in _tlines] + [float(_ax.c2p(float(_d['prev']), _yr[0])[0]) for _d in _tlines if _d.get('prev') is not None]",
                "        _has_th_glide = (len(_ref_pts) >= 2 and any(_d.get('prev') is not None and abs(float(_d['prev']) - float(_d['value'])) > 1e-6 for _d in _tlines))",
                "        _has_pt_glide = any(_sp.get('prev') is not None and (abs(float(_sp['prev'][0]) - float(_sp['x'])) > 1e-4 or abs(float(_sp['prev'][1]) - float(_sp['y'])) > 1e-4) for _sp in _spts)",
                f"        {var}_ghosts = VGroup()",
                "        if len(_ref_pts) >= 2:",
                "            _rline = DashedVMobject(VMobject(color=GHOST, stroke_width=2.0).set_points_as_corners([_ax.c2p(a, b) for a, b in _ref_pts]), num_dashes=16)",
                f"            {var}_ghosts.add(_rline)",
                "        _cline_target = VMobject(color=ACCENT, stroke_width=3.2).set_points_as_corners([_ax.c2p(a, b) for a, b in _c_pts]) if len(_c_pts) >= 2 else VMobject()",
                "        _cline_live = VMobject(color=ACCENT, stroke_width=3.2).set_points_as_corners([_ax.c2p(a, b) for a, b in (_ref_pts if _has_th_glide else _c_pts)]) if len(_c_pts) >= 2 else VMobject()",
                "        _th_live_mobs = []",
                "        _th_target_mobs = []",
                "        for _tl_d in _tlines:",
                "            _tv = float(_tl_d['value'])",
                "            _pv = float(_tl_d['prev']) if _tl_d.get('prev') is not None else _tv",
                "            if _tl_d.get('prev') is not None and abs(_pv - _tv) > 1e-6:",
                "                _od = DashedLine(_ax.c2p(_pv, _yr[0]), _ax.c2p(_pv, _yr[1]), color=GHOST, stroke_width=1.8)",
                f"                {var}_ghosts.add(_od)",
                "            _dl_init = DashedLine(_ax.c2p(_pv if _has_th_glide else _tv, _yr[0]), _ax.c2p(_pv if _has_th_glide else _tv, _yr[1]), color=AMBER, stroke_width=2.2)",
                "            _dl_tgt = DashedLine(_ax.c2p(_tv, _yr[0]), _ax.c2p(_tv, _yr[1]), color=AMBER, stroke_width=2.2)",
                "            _lbl_init_str = f'θ={_pv:g}' if _has_th_glide else str(_tl_d.get('label', ''))",
                "            _dl_t_init = Text(_lbl_init_str, font='Noto Sans CJK SC', font_size=12, color=AMBER).next_to(_ax.c2p(_pv if _has_th_glide else _tv, _yr[1]), UP, buff=0.14)",
                "            _dl_t_tgt = Text(str(_tl_d.get('label', '')), font='Noto Sans CJK SC', font_size=12, color=AMBER).next_to(_ax.c2p(_tv, _yr[1]), UP, buff=0.14)",
                "            _th_live_mobs.extend([_dl_init, _dl_t_init])",
                "            _th_target_mobs.extend([_dl_tgt, _dl_t_tgt])",
                "        _dot_pts_final = [_ax.c2p(float(_sp['x']), float(_sp['y'])) for _sp in _spts]",
                "        _placed_final = [(float(_m.get_left()[0]), float(_m.get_bottom()[1]), float(_m.get_right()[0]), float(_m.get_top()[1])) for _m in _th_target_mobs if isinstance(_m, Text)]",
                "        _placed_init = [(float(_m.get_left()[0]), float(_m.get_bottom()[1]), float(_m.get_right()[0]), float(_m.get_top()[1])) for _m in _th_live_mobs if isinstance(_m, Text)]",
                "        _dot_live = []",
                "        _dot_targets = []",
                "        _lbl_live = []",
                "        _lbl_targets = []",
                "        _hi_dots = []",
                "        for _si, _sp in enumerate(_spts):",
                "            _sx, _sy = float(_sp['x']), float(_sp['y'])",
                "            _px = float(_sp['prev'][0]) if _sp.get('prev') is not None else _sx",
                "            _py = float(_sp['prev'][1]) if _sp.get('prev') is not None else _sy",
                "            _moved = (abs(_px - _sx) > 1e-4 or abs(_py - _sy) > 1e-4)",
                "            _pt_init = _ax.c2p(_px if (_has_th_glide or _has_pt_glide) else _sx, _py if (_has_th_glide or _has_pt_glide) else _sy)",
                "            _pt_final = _ax.c2p(_sx, _sy)",
                "            if _moved:",
                "                _gdot = Circle(radius=0.065, color=GHOST, stroke_width=2.0).move_to(_pt_init)",
                "                _gline = DashedLine(_pt_init, _pt_final, color=GHOST, stroke_width=1.6)",
                f"                {var}_ghosts.add(_gdot, _gline)",
                "            _scol = AMBER if _sp.get('changed') else ACCENT",
                "            _d_init = Dot(point=_pt_init, radius=0.085, color=ACCENT if (_moved and _sp.get('changed')) else _scol)",
                "            _d_tgt = VGroup(Dot(point=_pt_final, radius=0.085, color=AMBER), Circle(radius=0.145, color=AMBER, stroke_width=2.6).move_to(_pt_final)) if _sp.get('changed') else Dot(point=_pt_final, radius=0.085, color=_scol)",
                "            _p_final = _make_label_pill(str(_sp.get('label', '')), _scol, font_size=14)",
                "            _place_scatter_label(_p_final, _pt_final, _ax_bounds, _vline_xs, _placed_final, _dot_pts_final)",
                "            _init_lbl = f\"{str(_sp.get('id', ''))}({_px:g},{int(round(_py))})\" if (_moved and _sp.get('id')) else str(_sp.get('label', ''))",
                "            _p_init = _make_label_pill(_init_lbl, ACCENT if (_moved and _sp.get('changed')) else _scol, font_size=14)",
                "            _place_scatter_label(_p_init, _pt_init, _ax_bounds, _vline_xs, _placed_init, [_pt_init])",
                "            _dot_live.append(_d_init)",
                "            _dot_targets.append(_d_tgt)",
                "            _lbl_live.append(_p_init)",
                "            _lbl_targets.append(_p_final)",
                "            if _sp.get('changed'):",
                "                _hi_dots.append(_d_init)",
                f"        {var}_body.add({var}_static, {var}_ghosts, _cline_live, *_th_live_mobs, *_dot_live, *_lbl_live)",
                f"        {var}_grp = VGroup({var}_shell, {var}_body)",
                f"        tracked[{prim.element_id!r}] = {var}_grp",
                f"        stage2_ops.append(({var}_shell, {var}_static, {var}_ghosts, _cline_live, _cline_target, _th_live_mobs, _th_target_mobs, _dot_live, _dot_targets, _lbl_live, _lbl_targets, _hi_dots, _has_th_glide, _has_pt_glide))",
            ])
        elif isinstance(prim, StructuredTableMatrix):
            rows_data = [prim.headers] + prim.rows
            lines.extend([
                f"        _tbl_rows = {rows_data!r}",
                f"        _hi_rows = {list(prim.highlighted_rows)!r}",
                f"        _hi_cells = {list(map(list, prim.highlighted_cells))!r}",
                "        _nr = max(1, len(_tbl_rows))",
                "        _nc = max(1, len(_tbl_rows[0]))",
                f"        _cw = {var}_bw / float(_nc)",
                f"        _rh = min({var}_bh / float(_nr), 0.56)",
                f"        _top_y = {var}_cy + (_nr * _rh) / 2.0",
                f"        _left_x = {var}_cx - {var}_bw / 2.0",
                "        for _r, _rvals in enumerate(_tbl_rows):",
                "            for _c, _val in enumerate(_rvals):",
                "                _is_hdr = (_r == 0)",
                "                _is_rh = (not _is_hdr) and ((_r - 1) in _hi_rows)",
                "                _is_ch = (not _is_hdr) and ([_r - 1, _c] in _hi_cells)",
                "                _fc = HDR if _is_hdr else (AMBER_BG if _is_ch else (MINT if _is_rh else '#FFFFFF'))",
                "                _ec = AMBER if (_is_ch or _is_rh) else INK",
                "                _cell = Rectangle(width=_cw, height=_rh, fill_color=_fc, fill_opacity=1.0, stroke_color=_ec, stroke_width=2.6 if _is_ch else 1.4)",
                "                _cell.move_to(np.array([_left_x + (_c + 0.5) * _cw, _top_y - (_r + 0.5) * _rh, 0.0]))",
                "                _tx = Text(str(_val), font='Noto Sans CJK SC', font_size=14, color=TITLE_C if _is_hdr else (AMBER if _is_ch else INK))",
                "                if _tx.width > _cw - 0.14: _tx.scale_to_fit_width(_cw - 0.14)",
                "                if _tx.height > _rh * 0.62: _tx.scale_to_fit_height(_rh * 0.62)",
                "                _tx.move_to(_cell.get_center())",
                "                _cg = VGroup(_cell, _tx)",
                f"                {var}_body.add(_cg)",
                "                if _is_ch or _is_rh:",
                "                    stage3_hi.append(_cg)",
                f"        {var}_grp = VGroup({var}_shell, {var}_body)",
                f"        tracked[{prim.element_id!r}] = {var}_grp",
                f"        stage3_mobs.append({var}_grp)",
            ])

    lines.extend([
        "        # Stage 1 (Beat 1): Header + Compute Graph",
        "        if stage1_mobs:",
        "            _play(*[FadeIn(m) for m in stage1_mobs], run_time=0.85)",
        "        if stage1_hi:",
        "            _play(*[Circumscribe(m, color=AMBER, time_width=1.4, buff=0.05) for m in stage1_hi], run_time=0.95)",
        f"        _wait_until({t_b1_end})",
        "",
        "        # Stage 2 (Beat 2): 2D Plot with Smooth Threshold / Scatter Glide",
        "        for (_psh, _pst, _pgh, _cl_l, _cl_t, _th_l, _th_t, _dt_l, _dt_t, _lb_l, _lb_t, _h_dots, _do_th, _do_pt) in stage2_ops:",
        "            _play(FadeIn(_psh), FadeIn(_pst), run_time=0.55)",
        "            if _do_th or _do_pt:",
        "                _pre_a = [FadeIn(_cl_l)] + [FadeIn(m) for m in _th_l] + [FadeIn(d) for d in _dt_l] + [FadeIn(l) for l in _lb_l]",
        "                _play(*_pre_a, run_time=0.55)",
        "                if len(_pgh) > 0:",
        "                    _play(FadeIn(_pgh), run_time=0.35)",
        "                _glide_a = []",
        "                if _do_th:",
        "                    _glide_a.append(Transform(_cl_l, _cl_t))",
        "                    for _m1, _m2 in zip(_th_l, _th_t):",
        "                        _glide_a.append(Transform(_m1, _m2))",
        "                for _d1, _d2 in zip(_dt_l, _dt_t):",
        "                    _glide_a.append(Transform(_d1, _d2))",
        "                for _l1, _l2 in zip(_lb_l, _lb_t):",
        "                    _glide_a.append(Transform(_l1, _l2))",
        "                if _glide_a:",
        "                    _play(*_glide_a, run_time=1.45, rate_func=smooth)",
        "                if _h_dots:",
        "                    _play(*[Flash(d, color=AMBER, line_length=0.14, flash_radius=0.18, num_lines=10) for d in _h_dots], run_time=0.80)",
        "            else:",
        "                _play(Create(_cl_l), *[FadeIn(m) for m in _th_l], run_time=0.85)",
        "                _play(*[FadeIn(d) for d in _dt_l], *[FadeIn(l) for l in _lb_l], run_time=0.65)",
        f"        _wait_until({t_b2_end})",
        "",
        "        # Stage 3 (Beat 3): Comparison Table Reveal & Flip Highlight",
        "        if stage3_mobs:",
        "            _play(*[FadeIn(m) for m in stage3_mobs], run_time=0.75)",
        "        if stage3_hi:",
        "            _play(*[Circumscribe(m, color=AMBER, time_width=1.4, buff=0.03) for m in stage3_hi], run_time=0.90)",
        f"        _wait_until({t_total})",
        "",
        f"        _out_j = {layout_json_path!r}",
        "        if _out_j:",
        f"            _sc_audit_scene(self, _out_j, tracked=tracked, blank_bg_expected={blank_png!r})",
    ])
    return _MANIM_LEAF_AUDITOR_SOURCE + "\n" + "\n".join(lines) + "\n"


_MANIM_LEAF_AUDITOR_SOURCE = r'''
import json as _sc_json
import re as _sc_re
from pathlib import Path as _sc_Path
from manim import ImageMobject as _sc_Img, Text as _sc_Text, Axes as _sc_Axes, config as _sc_cfg

_SC_RAW_LEAK_PATS = (
    "a_activated", "b_activated", "same_decision", "delta_theta", "delta_r",
    "sample_a", "sample_b", "FALSE -> TRUE", "TRUE -> FALSE", "谓词翻转", "\u8fb9\u754c",
    "z_a", "z_b", "out_A", "out_B", "margin",
)
_SC_RAW_EXACT_WORDS = ("before", "after", "True", "False", "TRUE", "FALSE")

def _sc_hex_luma(h):
    s = str(h or "#D6DFE8").lstrip("#")
    if len(s) != 6:
        return 0.85
    r, g, b = int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0
    return 0.299 * r + 0.587 * g + 0.114 * b

def _sc_collect_leaves(mobs):
    texts, imgs, axes_list = [], [], []
    seen = set()
    def _walk(m):
        mid = id(m)
        if mid in seen:
            return
        seen.add(mid)
        if isinstance(m, _sc_Img):
            imgs.append(m)
            return
        if isinstance(m, _sc_Axes):
            axes_list.append(m)
        if isinstance(m, _sc_Text):
            if float(getattr(m, "fill_opacity", 1.0)) > 0.02 and float(m.width) > 1e-4 and float(m.height) > 1e-4:
                texts.append(m)
            return
        for sub in getattr(m, "submobjects", []) or []:
            _walk(sub)
    for top in mobs:
        _walk(top)
    return texts, imgs, axes_list

def _sc_audit_scene(scene, out_json_path, tracked=None, blank_bg_expected=""):
    texts, imgs, axes_list = _sc_collect_leaves(scene.mobjects)
    viols = []
    text_boxes = []
    text_overlaps = []
    oob_list = []
    tiny_list = []
    raw_leaks = []

    bg_luma = _sc_hex_luma(globals().get("THEME_BG_HEX", globals().get("BG", "#D6DFE8")))
    low_contrast = []

    for tm in texts:
        tstr = str(getattr(tm, "text", "") or "").strip()
        if not tstr:
            continue
        x0, y0 = float(tm.get_left()[0]), float(tm.get_bottom()[1])
        x1, y1 = float(tm.get_right()[0]), float(tm.get_top()[1])
        w, h = x1 - x0, y1 - y0
        text_boxes.append((tstr, x0, y0, x1, y1, w, h))
        try:
            trgb = tm.get_color().to_rgb()
            tluma = 0.299 * float(trgb[0]) + 0.587 * float(trgb[1]) + 0.114 * float(trgb[2])
            # Ignore white text on dark/amber pills (e.g., focus badge '变化重点')
            if abs(tluma - bg_luma) < 0.20 and tstr != "变化重点":
                low_contrast.append({"text": tstr[:24], "luma": round(tluma, 3), "bg_luma": round(bg_luma, 3)})
                viols.append(f"low_contrast_text:{tstr[:16]}(luma={tluma:.2f},bg={bg_luma:.2f})")
        except Exception:
            pass
        if x0 < -6.95 or x1 > 6.95:
            oob_list.append({"text": tstr[:24], "axis": "x", "range": [round(x0, 2), round(x1, 2)]})
            viols.append(f"text_oob_x:{tstr[:16]}[{x0:.2f},{x1:.2f}]")
        if y1 > 3.38:
            oob_list.append({"text": tstr[:24], "axis": "y_top", "y1": round(y1, 2)})
            viols.append(f"text_overlaps_top_header:{tstr[:16]}(y1={y1:.2f})")
        if y0 < -3.22:
            oob_list.append({"text": tstr[:24], "axis": "y_bot", "y0": round(y0, 2)})
            viols.append(f"text_clipped_bottom_or_subtitle:{tstr[:16]}(y0={y0:.2f})")
        if h < 0.085 and len(tstr) >= 2:
            tiny_list.append({"text": tstr[:24], "h": round(h, 3)})
            viols.append(f"tiny_unreadable_text:{tstr[:16]}(h={h:.3f})")
        for pat in _SC_RAW_LEAK_PATS:
            if pat in tstr:
                raw_leaks.append({"text": tstr[:32], "pattern": pat})
                viols.append(f"raw_code_or_banned_text_leak:{pat}_in_{tstr[:20]}")
        if tstr in _SC_RAW_EXACT_WORDS:
            raw_leaks.append({"text": tstr[:32], "pattern": tstr})
            viols.append(f"raw_code_or_banned_text_leak:{tstr}")

    for i in range(len(text_boxes)):
        t1, ax0, ay0, ax1, ay1, _, _ = text_boxes[i]
        for j in range(i + 1, len(text_boxes)):
            t2, bx0, by0, bx1, by1, _, _ = text_boxes[j]
            ix = min(ax1, bx1) - max(ax0, bx0)
            iy = min(ay1, by1) - max(ay0, by0)
            if ix > 0.045 and iy > 0.045:
                text_overlaps.append({"a": t1[:24], "b": t2[:24], "ix": round(ix, 3), "iy": round(iy, 3)})
                viols.append(f"text_overlap:'{t1[:14]}'<->'{t2[:14]}'({ix:.2f}x{iy:.2f})")

    # Top-level panel overlap check (when tracked panels provided)
    panel_ovs = []
    if tracked:
        pitems = [(eid, [float(m.get_left()[0]), float(m.get_bottom()[1]), float(m.get_right()[0]), float(m.get_top()[1])]) for eid, m in tracked.items()]
        for i in range(len(pitems)):
            na, ba = pitems[i]
            for j in range(i + 1, len(pitems)):
                nb, bb = pitems[j]
                ix = min(ba[2], bb[2]) - max(ba[0], bb[0])
                iy = min(ba[3], bb[3]) - max(ba[1], bb[1])
                if ix > 0.06 and iy > 0.06:
                    panel_ovs.append({"a": na, "b": nb, "area": round(ix * iy, 3)})
                    viols.append(f"panel_overlap:{na}<->{nb}")

    # Background chrome presence & uncropped frame check
    bg_ok = True
    if blank_bg_expected:
        if not imgs:
            bg_ok = False
            viols.append("missing_pptx_background_chrome")
        else:
            bg0 = imgs[0]
            if float(bg0.height) > float(_sc_cfg.frame_height) + 0.10 or float(bg0.width) > float(_sc_cfg.frame_width) + 0.10:
                bg_ok = False
                viols.append(f"cropped_pptx_background_chrome:{bg0.width:.2f}x{bg0.height:.2f}")

    # White axes on light canvas check (inspect actual x_axis/y_axis stroke, not outer VGroup default)
    white_axes = 0
    for ax in axes_list:
        try:
            sub_ax = getattr(ax, "x_axis", None) or ax
            rgb = sub_ax.get_stroke_color().to_rgb()
            if rgb[0] > 0.90 and rgb[1] > 0.90 and rgb[2] > 0.90:
                white_axes += 1
        except Exception:
            pass
    if white_axes > 0:
        viols.append(f"white_axes_on_light_canvas:count={white_axes}")

    # Binary step-function Y-axis mismatch check (Y-axis tick "2" strictly LEFT of an Axes y-axis & ABOVE its x-axis)
    bin_y1_ys = [0.5 * (y0 + y1) for (t, x0, y0, x1, y1, _, _) in text_boxes if _sc_re.search(r"[AB]\s*\([^,]+,\s*1\)", t)]
    if bin_y1_ys and axes_list:
        for ax in axes_list:
            try:
                ax_left = float(ax.get_left()[0])
                ax_bot = float(ax.get_bottom()[1])
                ax_top = float(ax.get_top()[1])
                y_tick2_ys = [
                    0.5 * (y0 + y1)
                    for (t, x0, y0, x1, y1, _, _) in text_boxes
                    if t in ("2", "2.0") and (x1 <= ax_left + 0.15) and (x0 >= ax_left - 0.85) and (0.5 * (y0 + y1) > ax_bot + 0.45 * (ax_top - ax_bot))
                ]
                if any(abs(ty - (by - 0.28)) < 0.45 or abs(ty - by) < 0.45 for ty in y_tick2_ys for by in bin_y1_ys):
                    viols.append("binary_y_axis_tick_2_aligned_with_y_equals_1")
                    break
            except Exception:
                pass

    rep = {
        "checked_text_count": len(text_boxes),
        "text_overlaps": text_overlaps,
        "panel_overlaps": panel_ovs,
        "out_of_bounds": oob_list,
        "tiny_texts": tiny_list,
        "raw_leaks": raw_leaks,
        "bg_chrome_ok": bg_ok,
        "white_axes_count": white_axes,
        "violations": list(dict.fromkeys(viols)),
        "passed": len(viols) == 0,
    }
    if out_json_path:
        _sc_Path(out_json_path).write_text(_sc_json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    return rep
'''


def _build_plan_components_helper_src(
    plan: VisualPlan | None,
    slide_title: str,
    theme: DeckTheme | None,
    duration_s: float,
    beat_timings: list[dict[str, Any]] | None,
) -> str:
    """Emit build_plan_components(scene) exposing theme-locked, exact-math primitive VGroups + stage players."""
    if plan is None:
        return "def build_plan_components(scene):\n    return {'tracked': {}, 'play_stage1': lambda s, rt=0.85: None, 'play_stage2': lambda s, rt=1.45: None, 'play_stage3': lambda s, rt=0.8: None, 'wait_until': lambda s, t: None}\n"
    full_prim = generate_manim_scene_source(
        plan,
        slide_title=slide_title,
        theme=theme,
        duration_s=duration_s,
        layout_json_path="",
        beat_timings=beat_timings,
    )
    # Extract helper definitions (_fit_in_box, _panel, _make_label_pill, _place_scatter_label) and SmartScene body
    marker_helpers = "def _fit_in_box("
    marker_cls = "class SmartScene(Scene):"
    marker_s1 = "        # Stage 1 (Beat 1): Header + Compute Graph"
    i_h = full_prim.find(marker_helpers)
    i_c = full_prim.find(marker_cls)
    i_s1 = full_prim.find(marker_s1)
    if i_h < 0 or i_c < 0 or i_s1 < 0:
        return "def build_plan_components(scene):\n    return {'tracked': {}, 'play_stage1': lambda s, rt=0.85: None, 'play_stage2': lambda s, rt=1.45: None, 'play_stage3': lambda s, rt=0.8: None, 'wait_until': lambda s, t: None}\n"

    helpers_src = full_prim[i_h:i_c]
    # Body from `def construct(self):` up to `# Stage 1` (strip self.add(bg_img) since wrapper adds bg_img)
    body_raw = full_prim[i_c:i_s1]
    body_lines = []
    skip_bg = False
    for ln in body_raw.splitlines():
        if ln.startswith("class SmartScene") or ln.startswith("    def construct(self):"):
            continue
        if "bg_img = ImageMobject(" in ln:
            skip_bg = True
            continue
        if skip_bg:
            if "self.add(bg_img)" in ln:
                skip_bg = False
            continue
        # Dedent from 8 spaces (method body) to 4 spaces (function body) and replace self. with scene.
        if ln.startswith("        "):
            ln = "    " + ln[8:]
        ln = ln.replace("self.add(", "scene.add(").replace("self.play(", "scene.play(").replace("self.wait(", "scene.wait(")
        body_lines.append(ln)

    stage_players = """
    def _play_stage1(s=None, rt=0.85):
        if stage1_mobs:
            _play(*[FadeIn(m) for m in stage1_mobs], run_time=rt)
        if stage1_hi:
            _play(*[Circumscribe(m, color=AMBER, time_width=1.4, buff=0.05) for m in stage1_hi], run_time=0.90)

    def _play_stage2(s=None, rt=1.45):
        for (_psh, _pst, _pgh, _cl_l, _cl_t, _th_l, _th_t, _dt_l, _dt_t, _lb_l, _lb_t, _h_dots, _do_th, _do_pt) in stage2_ops:
            _play(FadeIn(_psh), FadeIn(_pst), run_time=0.55)
            if _do_th or _do_pt:
                _pre_a = [FadeIn(_cl_l)] + [FadeIn(m) for m in _th_l] + [FadeIn(d) for d in _dt_l] + [FadeIn(l) for l in _lb_l]
                _play(*_pre_a, run_time=0.55)
                if len(_pgh) > 0:
                    _play(FadeIn(_pgh), run_time=0.35)
                _glide_a = []
                if _do_th:
                    _glide_a.append(Transform(_cl_l, _cl_t))
                    for _m1, _m2 in zip(_th_l, _th_t):
                        _glide_a.append(Transform(_m1, _m2))
                for _d1, _d2 in zip(_dt_l, _dt_t):
                    _glide_a.append(Transform(_d1, _d2))
                for _l1, _l2 in zip(_lb_l, _lb_t):
                    _glide_a.append(Transform(_l1, _l2))
                if _glide_a:
                    _play(*_glide_a, run_time=rt, rate_func=smooth)
                if _h_dots:
                    _play(*[Flash(d, color=AMBER, line_length=0.14, flash_radius=0.18, num_lines=10) for d in _h_dots], run_time=0.80)
            else:
                _play(Create(_cl_l), *[FadeIn(m) for m in _th_l], run_time=0.85)
                _play(*[FadeIn(d) for d in _dt_l], *[FadeIn(l) for l in _lb_l], run_time=0.65)

    def _play_stage3(s=None, rt=0.80):
        if stage3_mobs:
            _play(*[FadeIn(m) for m in stage3_mobs], run_time=rt)
        if stage3_hi:
            _play(*[Circumscribe(m, color=AMBER, time_width=1.4, buff=0.03) for m in stage3_hi], run_time=0.85)

    def _wait_u(*args):
        if args:
            _wait_until(float(args[-1]))

    scene.wait_until = _wait_u

    return {
        'title': slide_ttl,
        'tracked': tracked,
        'stage1_mobs': stage1_mobs,
        'stage1_hi': stage1_hi,
        'stage2_ops': stage2_ops,
        'stage3_mobs': stage3_mobs,
        'stage3_hi': stage3_hi,
        'play_stage1': _play_stage1,
        'play_stage2': _play_stage2,
        'play_stage3': _play_stage3,
        'wait_until': _wait_u,
    }
"""
    return (
        f"CARD_MODE = {(theme.get_style_contract() if theme else default_style_contract()).get('card_container_mode', 'open_canvas')!r}\n"
        f"CARD_FILL = {(theme.get_style_contract() if theme else default_style_contract()).get('card_fill_hex', '#FFFFFF')!r}\n"
        f"CARD_BORDER = {(theme.get_style_contract() if theme else default_style_contract()).get('card_border_hex', '#0066B3')!r}\n"
        + helpers_src
        + "\ndef build_plan_components(scene):\n"
        + "\n".join(body_lines)
        + stage_players
        + "\n"
    )


def _inject_agent_timing_preamble(
    agent_code: str,
    *,
    theme: DeckTheme | None,
    duration_s: float,
    beat_timings: list[dict[str, Any]] | None,
    slide_title: str = "",
    layout_json_path: str = "",
    plan: VisualPlan | None = None,
) -> str:
    """Inject measured TTS timings, StyleContract helpers, auto PPTX chrome, and leaf-mobject runtime auditor."""
    ns = theme.native_style if theme else {}
    bg_hex = str(ns.get("bg", "#D6DFE8"))
    primary = str(ns.get("chrome_primary", "#0066B3"))
    title_c = str(ns.get("title", "#145396"))
    accent = str(ns.get("accent", "#0000FF"))
    amber = str(ns.get("highlight_amber", "#D97706"))
    amber_bg = str(ns.get("highlight_amber_bg", "#FEF3C7"))
    ghost = str(ns.get("ghost_gray", "#94A3B8"))
    ink = str(ns.get("ink", "#111111"))
    mint = str(ns.get("node_mint", "#DFF6E6"))
    lav = str(ns.get("sum_lavender", "#EBE2FF"))
    ice = str(ns.get("act_ice", "#F0F4FD"))
    hdr = str(ns.get("header_pale", "#DCE9F7"))
    blank_png = theme.blank_slide_png if (theme and theme.blank_slide_png and Path(theme.blank_slide_png).is_file()) else ""
    safe_x = theme.safe_zone_manim[0] if theme else -6.3
    beat_ends = [round(float(b.get("end_s", 0.0)), 3) for b in (beat_timings or [])]

    preamble = (
        "# --- SmartCourse Injected Measured-TTS, StyleContract Helpers & Leaf Auditor ---\n"
        "from pathlib import Path\n"
        "import numpy as np\n"
        "from manim import *\n"
        f"THEME_BG_HEX = {bg_hex!r}\n"
        f"BG = {bg_hex!r}\n"
        f"PRIMARY = {primary!r}\n"
        f"TITLE_C = {title_c!r}\n"
        f"ACCENT = {accent!r}\n"
        f"AMBER = {amber!r}\n"
        f"AMBER_BG = {amber_bg!r}\n"
        f"GHOST = {ghost!r}\n"
        f"INK = {ink!r}\n"
        f"MINT = {mint!r}\n"
        f"LAV = {lav!r}\n"
        f"ICE = {ice!r}\n"
        f"HDR = {hdr!r}\n"
        f"BLANK_BG_PNG = {blank_png!r}\n"
        f"SLIDE_TITLE = {slide_title!r}\n"
        f"SAFE_X_LEFT = {safe_x:.3f}\n"
        f"LAYOUT_JSON_PATH = {layout_json_path!r}\n"
        f"TARGET_DURATION_S = {round(max(2.0, float(duration_s)), 3)}\n"
        f"MEASURED_BEAT_ENDS = {beat_ends!r}\n"
        "config.background_color = THEME_BG_HEX\n"
        "Text.set_default(font='Noto Sans CJK SC')\n"
        + _MANIM_LEAF_AUDITOR_SOURCE
        + "\n"
        "def smart_node(label, fill=MINT, radius=0.30, stroke=INK, font_size=14, text_color=INK):\n"
        "    c = Circle(radius=radius, fill_color=fill, fill_opacity=1.0, stroke_color=stroke, stroke_width=2.0)\n"
        "    t = Text(str(label), font='Noto Sans CJK SC', font_size=font_size, color=text_color)\n"
        "    if t.width > radius * 1.75: t.scale_to_fit_width(radius * 1.75)\n"
        "    t.move_to(c.get_center())\n"
        "    return VGroup(c, t)\n\n"
        "def smart_arrow(p0, p1, color=INK, stroke_width=2.0):\n"
        "    return Arrow(np.array(p0), np.array(p1), buff=0.04, stroke_width=stroke_width, tip_length=0.15, max_tip_length_to_length_ratio=0.16, color=color)\n\n"
        "def smart_axes(x_range, y_range, x_length=4.6, y_length=2.7, x_ticks=None, y_ticks=None):\n"
        "    ax = Axes(x_range=list(x_range), y_range=list(y_range), x_length=x_length, y_length=y_length, tips=False, axis_config={'color': INK, 'stroke_width': 2.0})\n"
        "    ticks = VGroup()\n"
        "    xts = x_ticks if x_ticks is not None else [round(float(v), 1) for v in np.linspace(x_range[0], x_range[1], 5)]\n"
        "    for xv in xts:\n"
        "        ticks.add(Text(f'{xv:g}', font='Noto Sans CJK SC', font_size=12, color=INK).next_to(ax.c2p(xv, y_range[0]), DOWN, buff=0.09))\n"
        "    yts = y_ticks if y_ticks is not None else ([0, 1] if (y_range[0] <= 0 and y_range[1] <= 1.35) else [round(float(v), 1) for v in np.linspace(max(0.0, y_range[0]), y_range[1], 4)])\n"
        "    for yv in yts:\n"
        "        ticks.add(Text(f'{yv:g}', font='Noto Sans CJK SC', font_size=12, color=INK).next_to(ax.c2p(x_range[0], yv), LEFT, buff=0.09))\n"
        "    return ax, ticks\n\n"
        "def smart_table(headers, rows, width=10.8, row_h=0.42, hi_rows=None):\n"
        "    hi_set = set(hi_rows or [])\n"
        "    all_rows = [list(headers)] + [list(r) for r in rows]\n"
        "    nr, nc = max(1, len(all_rows)), max(1, len(all_rows[0]))\n"
        "    cw = width / float(nc)\n"
        "    grp = VGroup()\n"
        "    for r, rv in enumerate(all_rows):\n"
        "        for c, val in enumerate(rv):\n"
        "            is_h = (r == 0)\n"
        "            is_hi = (not is_h) and ((r - 1) in hi_set)\n"
        "            fc = HDR if is_h else (AMBER_BG if is_hi else '#FFFFFF')\n"
        "            ec = AMBER if is_hi else INK\n"
        "            cell = Rectangle(width=cw, height=row_h, fill_color=fc, fill_opacity=1.0, stroke_color=ec, stroke_width=2.0 if is_hi else 1.4)\n"
        "            cell.move_to(np.array([(c - (nc - 1) / 2.0) * cw, ((nr - 1) / 2.0 - r) * row_h, 0.0]))\n"
        "            tx = Text(str(val), font='Noto Sans CJK SC', font_size=14, color=TITLE_C if is_h else (AMBER if is_hi else INK))\n"
        "            if tx.width > cw - 0.14: tx.scale_to_fit_width(cw - 0.14)\n"
        "            if tx.height > row_h * 0.62: tx.scale_to_fit_height(row_h * 0.62)\n"
        "            tx.move_to(cell.get_center())\n"
        "            grp.add(VGroup(cell, tx))\n"
        "    return grp\n"
        + _build_plan_components_helper_src(plan, slide_title, theme, duration_s, beat_timings)
        + "# --- End Injected Preamble ---\n\n"
    )
    postamble = (
        "\n# --- SmartCourse Automatic PPTX Chrome & Leaf-Mobject Geometry Audit ---\n"
        "if 'SmartScene' in globals():\n"
        "    _sc_orig_construct = SmartScene.construct\n"
        "    def _sc_wrapped_construct(self):\n"
        "        if BLANK_BG_PNG and Path(BLANK_BG_PNG).is_file():\n"
        "            _auto_bg = ImageMobject(BLANK_BG_PNG)\n"
        "            _auto_bg.set(width=config.frame_width, height=config.frame_height)\n"
        "            _auto_bg.move_to(ORIGIN)\n"
        "            _auto_bg.z_index = -20\n"
        "            self.add(_auto_bg)\n"
        "        _sc_orig_construct(self)\n"
        "        # Clamp any secondary background ImageMobject added by agent to avoid cropping\n"
        "        for _m in list(self.mobjects):\n"
        "            if isinstance(_m, ImageMobject):\n"
        "                if float(_m.height) > float(config.frame_height) + 0.05 or float(_m.width) > float(config.frame_width) + 0.05:\n"
        "                    _m.set(width=config.frame_width, height=config.frame_height)\n"
        "                    _m.move_to(ORIGIN)\n"
        "        _sc_audit_scene(self, LAYOUT_JSON_PATH, blank_bg_expected=BLANK_BG_PNG)\n"
        "    SmartScene.construct = _sc_wrapped_construct\n"
    )
    return preamble + agent_code + postamble


def render_manim_scene(
    plan: VisualPlan,
    slide_title: str,
    out_dir: Path | str,
    runtime_tmp_dir: Path | str,
    theme: DeckTheme | None = None,
    duration_s: float = 4.0,
    width: int = 1280,
    height: int = 720,
    fps: int = 24,
    manim_python: str | None = None,
    render_video: bool = True,
    rule_engine: RuleEngine | None = None,
    beat_timings: list[dict[str, Any]] | None = None,
    prefer_progressive_scene: bool = False,
    scene_source: str | None = None,
    timing_source: str | None = None,
) -> dict[str, Any]:
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    tmp_p = Path(runtime_tmp_dir)
    tmp_p.mkdir(parents=True, exist_ok=True)
    layout_json = out_p / "layout_report.json"

    # Decouple scene_source from timing_source: measured TTS beats NEVER discard agent-generated code!
    resolved_timing = timing_source or ("measured_tts" if beat_timings else "estimated")
    if scene_source is not None:
        resolved_scene = scene_source
    elif bool(plan.manim_code) and not prefer_progressive_scene:
        resolved_scene = "agent_generated"
    else:
        resolved_scene = "primitive_template"

    use_custom = (resolved_scene == "agent_generated") and bool(plan.manim_code)
    if use_custom:
        source = _inject_agent_timing_preamble(
            str(plan.manim_code),
            theme=theme,
            duration_s=duration_s,
            beat_timings=beat_timings,
            slide_title=slide_title,
            layout_json_path=str(layout_json),
            plan=plan,
        )
    else:
        resolved_scene = "primitive_template"
        source = generate_manim_scene_source(
            plan,
            slide_title=slide_title,
            theme=theme,
            duration_s=duration_s,
            layout_json_path=str(layout_json),
            beat_timings=beat_timings,
        )
    reng = rule_engine or RuleEngine()
    rcheck = reng.check_code(source)
    if not rcheck.passed:
        return {
            "ok": False,
            "error": f"RuleEngine rejected scene: {rcheck.violations}",
            "source": source,
            "scene_source": resolved_scene,
            "timing_source": resolved_timing,
            "executed_engine": "manim",
        }

    py_path = out_p / ("scene_agent.py" if use_custom else "scene.py")
    py_path.write_text(source, encoding="utf-8")

    py_bin = manim_python or DEFAULT_MANIM_PY
    if not Path(py_bin).is_file():
        return {
            "ok": False,
            "error": f"Manim python not found: {py_bin}",
            "script_path": str(py_path),
            "scene_source": resolved_scene,
            "timing_source": resolved_timing,
            "executed_engine": "manim",
        }

    media_dir = out_p / "media"
    env = os.environ.copy()
    fc_default = "/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-digital-human-20261221/assets/fonts/fonts.conf"
    if "FONTCONFIG_FILE" not in env and Path(fc_default).is_file():
        env["FONTCONFIG_FILE"] = fc_default
    env.update(
        {
            "TMPDIR": str(tmp_p),
            "TEMP": str(tmp_p),
            "TMP": str(tmp_p),
            "XDG_CACHE_HOME": str(tmp_p / "xdg"),
            "MPLCONFIGDIR": str(tmp_p / "mpl"),
        }
    )
    args = [py_bin, "-m", "manim", "--disable_caching", "--progress_bar", "none", "--media_dir", str(media_dir)]
    if render_video:
        args.extend(["-r", f"{width},{height}", "--fps", str(fps), "--format=mp4"])
    else:
        args.extend(["-r", f"{width},{height}", "-s", "--format=png"])
    args.extend([str(py_path), "SmartScene"])

    try:
        pr = subprocess.run(args, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=420)
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "error": "Manim render timeout (420s)",
            "script_path": str(py_path),
            "scene_source": resolved_scene,
            "timing_source": resolved_timing,
            "executed_engine": "manim",
        }

    if pr.returncode != 0:
        return {
            "ok": False,
            "error": (pr.stderr or pr.stdout)[-1000:],
            "script_path": str(py_path),
            "scene_source": resolved_scene,
            "timing_source": resolved_timing,
            "executed_engine": "manim",
        }

    ext = "*.mp4" if render_video else "*.png"
    cands = [p for p in media_dir.rglob(ext) if "partial_movie_files" not in str(p)]
    if not cands:
        return {
            "ok": False,
            "error": f"No {ext} produced by Manim",
            "script_path": str(py_path),
            "scene_source": resolved_scene,
            "timing_source": resolved_timing,
            "executed_engine": "manim",
        }
    output_file = max(cands, key=lambda p: p.stat().st_size)

    final_png = out_p / "final_frame.png"
    start_png = out_p / "start_frame.png"
    mid_png = out_p / "mid_frame.png"
    probed_fps: float = float(fps)
    probed_frames: int = 0
    probed_dur_s: float = float(duration_s)
    if render_video:
        try:
            pr_p = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "stream=r_frame_rate,avg_frame_rate,nb_frames,duration",
                    "-of", "json", str(output_file),
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=15,
            )
            if pr_p.returncode == 0 and pr_p.stdout.strip():
                st0 = (json.loads(pr_p.stdout).get("streams") or [{}])[0]
                fr_s = str(st0.get("r_frame_rate") or st0.get("avg_frame_rate") or f"{fps}/1")
                if "/" in fr_s:
                    n_s, d_s = fr_s.split("/", 1)
                    probed_fps = round(float(n_s) / max(1.0, float(d_s)), 2)
                else:
                    probed_fps = round(float(fr_s), 2)
                probed_dur_s = round(float(st0.get("duration") or duration_s), 3)
                nb_raw = st0.get("nb_frames")
                probed_frames = int(nb_raw) if (nb_raw and str(nb_raw).isdigit()) else int(round(probed_dur_s * probed_fps))
        except Exception:
            probed_frames = int(round(probed_dur_s * probed_fps))
        # Extract real start, mid, and end keyframes directly from the actual Manim video (P0-6 Layer 3)
        subprocess.run(
            ["ffmpeg", "-nostdin", "-y", "-v", "error", "-ss", str(round(min(0.6, max(0.1, probed_dur_s * 0.12)), 2)), "-i", str(output_file), "-frames:v", "1", str(start_png)],
            check=False,
            stdin=subprocess.DEVNULL,
        )
        subprocess.run(
            ["ffmpeg", "-nostdin", "-y", "-v", "error", "-ss", str(round(max(0.2, probed_dur_s * 0.50), 2)), "-i", str(output_file), "-frames:v", "1", str(mid_png)],
            check=False,
            stdin=subprocess.DEVNULL,
        )
        subprocess.run(
            ["ffmpeg", "-nostdin", "-y", "-v", "error", "-sseof", "-0.1", "-i", str(output_file), "-frames:v", "1", str(final_png)],
            check=False,
            stdin=subprocess.DEVNULL,
        )
    else:
        final_png.write_bytes(output_file.read_bytes())

    rep = (
        json.loads(layout_json.read_text(encoding="utf-8"))
        if layout_json.is_file()
        else {"passed": False, "violations": ["missing_layout_report"]}
    )
    keyframe_paths = [str(p) for p in (start_png, mid_png, final_png) if p.is_file()]
    return {
        "ok": True,
        "script_path": str(py_path),
        "mp4_path": str(output_file) if render_video else None,
        "png_path": str(final_png) if final_png.is_file() else None,
        "keyframe_paths": keyframe_paths,
        "requested_render_fps": int(fps),
        "actual_render_fps": probed_fps,
        "actual_computed_frames": probed_frames,
        "actual_dur_s": probed_dur_s,
        "layout_report": rep,
        "layout_passed": bool(rep.get("passed", False)),
        "scene_source": resolved_scene,
        "timing_source": resolved_timing,
        "executed_engine": "manim",
    }
