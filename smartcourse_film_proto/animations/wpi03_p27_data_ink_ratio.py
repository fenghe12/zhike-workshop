#!/usr/bin/env python3
"""Custom mechanism animation for Course 03 WPI Slide 27:
Minimize Ink / Maximize Information-to-Ink Ratio — live animated Before-vs-After chart
decluttering simulator progressively stripping heavy backgrounds, grids, 3D shadows &
cluttered borders while a live Data-Ink Ratio gauge climbs from 32% to 92%.
"""
from __future__ import annotations

import math
from typing import Any

import skia as sk

from skia_primitives import (
    active_beat_index,
    box,
    clamp,
    dot,
    draw_en,
    draw_math,
    draw_slide_heading,
    draw_text,
    draw_wrapped_math,
    ease_out_cubic,
    glow,
    grad_paint,
    intro,
    line,
    mix,
    paint,
    panel,
    polygon,
    pop_begin,
    pop_end,
)
from themes import Theme, hex_color

_SERVERS = ["S1", "S2", "S3", "S4", "S5"]
_DOWNTIME = [8.6, 1.4, 7.8, 9.4, 2.8]  # % downtime = 1 - uptime
_UPTIME = [100.0 - d for d in _DOWNTIME]
_GARISH_COLS = ["#e11d48", "#f59e0b", "#65a30d", "#7c3aed", "#06b6d4"]
_CLEAN_COLS = ["#0284c7", "#0284c7", "#0284c7", "#e11d48", "#0284c7"]


def _lerp_hex(c1: str, c2: str, f: float) -> str:
    f = clamp(f)
    s1, s2 = c1.lstrip("#"), c2.lstrip("#")
    r = int(round(mix(int(s1[0:2], 16), int(s2[0:2], 16), f)))
    g = int(round(mix(int(s1[2:4], 16), int(s2[2:4], 16), f)))
    b = int(round(mix(int(s1[4:6], 16), int(s2[4:6], 16), f)))
    return f"#{r:02x}{g:02x}{b:02x}"


def _draw_arc(
    canvas: sk.Canvas,
    cx: float,
    cy: float,
    r: float,
    start_deg: float,
    sweep_deg: float,
    c: str,
    a: float,
    stroke: float,
) -> None:
    if abs(sweep_deg) < 0.2 or a <= 0.01:
        return
    rect = sk.Rect.MakeXYWH(cx - r, cy - r, r * 2.0, r * 2.0)
    pth = sk.Path()
    pth.addArc(rect, start_deg, sweep_deg)
    canvas.drawPath(pth, paint(c, a, stroke))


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
        spec.get("headline", "优秀图表准则（3/5）：减少冗余墨水，提升信息墨水比"),
        spec.get("subhead", "MINIMIZE INK  ·  MAXIMIZE INFORMATION-TO-INK RATIO (DATA-INK SIMULATOR)"),
        t,
    )
    bi = active_beat_index(beat_times, t)
    u = clamp(t / max(dur, 1.0))
    a_stage = intro(t, 0.04, 0.42)

    # ------------------------------------------------------------------
    # Progressive Decluttering Timeline (textbook 32% @22% -> ~64% @55% -> 92% @85%!)
    # ------------------------------------------------------------------
    # Layer 1: Heavy plot shading, outer box border, noisy legend box (fade out u=0.24..0.42)
    clutter_bg = 1.0 - ease_out_cubic(clamp((u - 0.24) / 0.18))
    # Plot width expands ONLY AFTER the redundant legend box has faded out (u=0.38..0.52) -> ZERO legend overflow!
    legend_expand = ease_out_cubic(clamp((u - 0.38) / 0.14))
    # Layer 2: Heavy dark gridlines + top/right spines + dense tick clutter (fade out u=0.34..0.54)
    clutter_grid = 1.0 - ease_out_cubic(clamp((u - 0.34) / 0.20))
    # Layer 3: Fake 3D extrusions, dark drop shadows, thick bar borders & rainbow fill (fade out u=0.48..0.74)
    clutter_3d = 1.0 - ease_out_cubic(clamp((u - 0.48) / 0.26))
    # Layer 4: Clean direct labels & minimal high-signal focus (fade in u=0.66..0.84)
    clean_labels = ease_out_cubic(clamp((u - 0.66) / 0.18))

    # Overall declutter progress 0 -> 1 drives Data-Ink Ratio smoothly from 32% -> 92%
    declutter_frac = (
        (1.0 - clutter_bg) * 0.26
        + (1.0 - clutter_grid) * 0.28
        + (1.0 - clutter_3d) * 0.32
        + clean_labels * 0.14
    )
    data_ink_pct = mix(32.0, 92.0, declutter_frac)
    clutter_ink_pct = 100.0 - data_ink_pct

    # Stage label & badge color
    if u < 0.24:
        stage_lbl = "减墨前：背景底纹、密集网格与 3D 装饰过多"
        stage_col = theme.highlight
    elif u < 0.48:
        stage_lbl = "减墨中：去除厚重底色、外框与密集网格线"
        stage_col = theme.amber
    elif u < 0.72:
        stage_lbl = "减墨中：消除 3D 阴影、粗描边与杂乱配色"
        stage_col = theme.amber
    else:
        stage_lbl = "减墨后：单色聚焦 + 直接标注（高信噪比）"
        stage_col = theme.accent

    # ------------------------------------------------------------------
    # Left Stage: Live Before -> After Decluttering Chart (x=96..1236, y=262..906)
    # ------------------------------------------------------------------
    lx, ly, lw, lh = 96.0, 262.0, 1140.0, 644.0
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, active=True, a=a_stage)

    draw_text(canvas, "图表减墨净化实时模拟器", lx + 30, ly + 46, 26, theme.white, True, a=a_stage)
    # Live stage pill top-right
    spw = 486.0
    box(canvas, lx + lw - spw - 28, ly + 16, spw, 38, 19, theme.dark_glass, 0.94 * a_stage)
    box(canvas, lx + lw - spw - 28, ly + 16, spw, 38, 19, stage_col, 0.72 * a_stage, 1.5)
    draw_text(canvas, stage_lbl, lx + lw - spw * 0.5 - 28, ly + 41, 19, stage_col, True, align=0.5, a=a_stage)

    # White editorial chart sheet inside left stage
    cx0, cy0, cw0, ch0 = lx + 28.0, ly + 72.0, lw - 56.0, 480.0
    sheet_bg = _lerp_hex("#e2e8f0", "#ffffff", 1.0 - clutter_bg)
    box(canvas, cx0, cy0, cw0, ch0, 16, sheet_bg, a_stage)
    # Heavy outer decorative border (fades with clutter_bg)
    if clutter_bg > 0.02:
        box(canvas, cx0 + 10, cy0 + 10, cw0 - 20, ch0 - 20, 4, "#334155", 0.85 * clutter_bg * a_stage, 3.2)

    # Chart title inside sheet (gray title box stays centered directly around title text as it glides!)
    title_x = cx0 + mix(48.0, 316.0, clutter_bg)
    if clutter_bg > 0.02:
        box(canvas, title_x - 24.0, cy0 + 22, 430.0, 44, 4, "#cbd5e1", 0.95 * clutter_bg * a_stage)
        box(canvas, title_x - 24.0, cy0 + 22, 430.0, 44, 4, "#475569", 0.90 * clutter_bg * a_stage, 2.2)
    draw_text(
        canvas,
        "各节点停机率对比  Downtime (%)",
        title_x,
        cy0 + 52,
        24,
        theme.ink,
        True,
        a=a_stage,
    )
    if clean_labels > 0.05:
        draw_text(
            canvas,
            "S4 节点停机率最高（9.4%），优先排查",
            cx0 + cw0 - 46,
            cy0 + 50,
            20,
            theme.secondary,
            True,
            align=1.0,
            a=clean_labels * a_stage,
        )

    # Plot rectangle expands cleanly rightward ONLY after redundant legend box fades away!
    lgw, lgh = 166.0, 224.0
    legend_space = mix(lgw + 32.0, 0.0, legend_expand)
    px = cx0 + 96.0
    py = cy0 + 92.0
    pw = cw0 - 150.0 - legend_space
    ph = 320.0

    # Shaded heavy plot background & hatch stripes (fades with clutter_bg)
    if clutter_bg > 0.02:
        box(canvas, px, py, pw, ph, 0, "#cbd5e1", 0.72 * clutter_bg * a_stage)
        for hx in range(0, int(pw), 26):
            line(canvas, px + hx, py, px + hx, py + ph, "#94a3b8", 0.45 * clutter_bg * a_stage, 1.0)

    # Heavy horizontal & vertical gridlines (fade with clutter_grid)
    max_val = 10.0
    for tick in range(0, 11, 2):
        ty = py + ph - (tick / max_val) * ph
        if tick > 0:
            if clutter_grid > 0.02:
                line(canvas, px, ty, px + pw, ty, "#334155", 0.72 * clutter_grid * a_stage, 1.8)
            else:
                # Minimal hairline at 5% & 10% only? Keep clean — zero clutter grid!
                pass
            # Extra noisy odd-value gridlines fade with clutter_grid
            if tick < 10 and clutter_grid > 0.02:
                ty_odd = py + ph - ((tick + 1) / max_val) * ph
                line(canvas, px, ty_odd, px + pw, ty_odd, "#64748b", 0.55 * clutter_grid * a_stage, 1.2)
        # Y-axis labels (stay clean & crisp on 0, 2, 4, 6, 8, 10 -> reduce to 0, 5, 10 when direct labels arrive!)
        lbl_a = a_stage if (tick in (0, 10) or clutter_grid > 0.15) else mix(0.35, 1.0, 1.0 - clean_labels) * a_stage
        draw_en(canvas, f"{tick}%", px - 14, ty + 6, sz=17, c="#334155", a=lbl_a, align=1.0)

    # Top & right heavy box spines (fade with clutter_grid)
    if clutter_grid > 0.02:
        line(canvas, px, py, px + pw, py, "#1e293b", 0.85 * clutter_grid * a_stage, 2.2)
        line(canvas, px + pw, py, px + pw, py + ph, "#1e293b", 0.85 * clutter_grid * a_stage, 2.2)
        # Vertical gridlines
        for k in range(1, 5):
            vx = px + pw * (k / 5.0)
            line(canvas, vx, py, vx, py + ph, "#475569", 0.55 * clutter_grid * a_stage, 1.4)

    # Clean bottom baseline (and left axis softens cleanly once direct labels appear)
    line(canvas, px, py + ph, px + pw, py + ph, "#334155", 0.88 * a_stage, 2.2)
    line(canvas, px, py, px, py + ph, "#334155", mix(0.30, 0.90, clutter_grid) * a_stage, 2.0)

    # Draw 5 bars transforming from 3D shadowed garish boxes -> flat editorial high-signal bars
    n_s = len(_SERVERS)
    slot_w = pw / n_s
    bar_w = min(94.0, slot_w * 0.56)
    depth_3d = 18.0 * clutter_3d

    for i, (srv, val) in enumerate(zip(_SERVERS, _DOWNTIME)):
        cx_b = px + (i + 0.5) * slot_w
        bx = cx_b - bar_w * 0.5
        bh = (val / max_val) * ph
        by = py + ph - bh

        fill_col = _lerp_hex(_CLEAN_COLS[i], _GARISH_COLS[i], clutter_3d)

        # Heavy drop shadow behind bar (fades with clutter_3d)
        if clutter_3d > 0.02:
            box(canvas, bx + 12 * clutter_3d, by + 10 * clutter_3d, bar_w, bh, 2, "#0f172a", 0.36 * clutter_3d * a_stage)
            # Fake 3D top face
            top_pts = [
                (bx, by),
                (bx + depth_3d, by - depth_3d * 0.65),
                (bx + bar_w + depth_3d, by - depth_3d * 0.65),
                (bx + bar_w, by),
            ]
            polygon(canvas, top_pts, _lerp_hex(fill_col, "#ffffff", 0.30), 0.95 * clutter_3d * a_stage)
            # Fake 3D right side face
            side_pts = [
                (bx + bar_w, by),
                (bx + bar_w + depth_3d, by - depth_3d * 0.65),
                (bx + bar_w + depth_3d, py + ph - depth_3d * 0.65),
                (bx + bar_w, py + ph),
            ]
            polygon(canvas, side_pts, _lerp_hex(fill_col, "#0f172a", 0.35), 0.95 * clutter_3d * a_stage)

        # Main bar body (rounded top corners emerge smoothly as 3D vanishes!)
        rad_bar = mix(7.0, 0.0, clutter_3d)
        box(canvas, bx, by, bar_w, bh, rad_bar, fill_col, 0.96 * a_stage)

        # Thick black border around bar (fades with clutter_3d)
        if clutter_3d > 0.02:
            box(canvas, bx, by, bar_w, bh, rad_bar, "#0f172a", 0.92 * clutter_3d * a_stage, 2.6)

        # Crisp direct numeric label glides in cleanly above each bar
        if clean_labels > 0.02:
            lbl_col = theme.secondary if i == 3 else theme.ink
            dy_off = (1.0 - clean_labels) * 14.0
            draw_en(
                canvas,
                f"{val:.1f}%",
                cx_b,
                by - 12.0 + dy_off,
                sz=22 if i == 3 else 20,
                c=lbl_col,
                a=clean_labels * a_stage,
                align=0.5,
            )

        # Server X-axis label
        draw_en(canvas, srv, cx_b, py + ph + 30, sz=21, c=theme.secondary if (i == 3 and clean_labels > 0.4) else theme.ink, a=a_stage, align=0.5)

    # Redundant heavy boxed Legend anchored strictly inside the white chart sheet (fades cleanly before pw expands!)
    if clutter_bg > 0.02:
        lgx = cx0 + cw0 - lgw - 28.0
        lgy = py + 24.0
        box(canvas, lgx + 6, lgy + 6, lgw, lgh, 4, "#334155", 0.32 * clutter_bg * a_stage)
        box(canvas, lgx, lgy, lgw, lgh, 4, "#f8fafc", 0.95 * clutter_bg * a_stage)
        box(canvas, lgx, lgy, lgw, lgh, 4, "#1e293b", 0.90 * clutter_bg * a_stage, 2.0)
        draw_text(canvas, "冗余图例框", lgx + lgw * 0.5, lgy + 30, 17, "#1e293b", True, align=0.5, a=clutter_bg * a_stage)
        for i, (srv, gcol) in enumerate(zip(_SERVERS, _GARISH_COLS)):
            ry_l = lgy + 52 + i * 32
            box(canvas, lgx + 18, ry_l, 22, 16, 2, gcol, clutter_bg * a_stage)
            box(canvas, lgx + 18, ry_l, 22, 16, 2, "#0f172a", clutter_bg * a_stage, 1.2)
            draw_en(canvas, f"Server {srv}", lgx + 52, ry_l + 14, sz=16, c="#1e293b", a=clutter_bg * a_stage)

    # Bottom 4-step live checklist strip inside left stage
    chk_items = [
        ("去除底纹外框", 1.0 - clutter_bg),
        ("清除密集网格", 1.0 - clutter_grid),
        ("消除 3D 杂色", 1.0 - clutter_3d),
        ("直接数据标注", clean_labels),
    ]
    strip_y = ly + lh - 72.0
    cw_chk = (lw - 56.0 - 3 * 16.0) / 4.0
    for idx, (lbl, prog_i) in enumerate(chk_items):
        sx_i = lx + 28.0 + idx * (cw_chk + 16.0)
        done = prog_i > 0.72
        active_now = (0.05 < prog_i <= 0.72)
        bg_c = "#092a30" if done else theme.dark_glass
        bd_c = theme.accent if done else (theme.amber if active_now else theme.ice)
        box(canvas, sx_i, strip_y, cw_chk, 48, 12, bg_c, 0.92 * a_stage)
        box(canvas, sx_i, strip_y, cw_chk, 48, 12, bd_c, (0.85 if (done or active_now) else 0.25) * a_stage, 1.6)
        dot(canvas, sx_i + 22, strip_y + 24, 7.0, theme.accent if done else (theme.amber if active_now else theme.highlight), a_stage)
        draw_text(canvas, lbl, sx_i + 38, strip_y + 31, 19, theme.white if (done or active_now) else theme.ice, True, a=a_stage)

    # ------------------------------------------------------------------
    # Right Stage Top: Live Data-Ink Ratio Radial Gauge (32% -> 92%)
    # ------------------------------------------------------------------
    rx, rw = 1266.0, 558.0
    g_y, g_h = 262.0, 326.0
    panel(canvas, rx, g_y, rw, g_h, theme, r=24, light=False, active=True, a=a_stage)
    draw_text(canvas, "信息墨水比实时仪表", rx + 28, g_y + 42, 24, theme.white, True, a=a_stage)
    draw_en(canvas, "DATA-INK RATIO", rx + rw - 28, g_y + 40, sz=15, c=theme.accent, align=1.0, a=0.85 * a_stage)

    # Gauge arc centered in upper portion of right card
    gcx, gcy, gr = rx + 150.0, g_y + 188.0, 92.0
    # Background track (220 deg sweep from 160 deg to 380 deg)
    _draw_arc(canvas, gcx, gcy, gr, 160.0, 220.0, theme.ice, 0.18 * a_stage, 18.0)
    # Active colored sweep proportional to data_ink_pct / 100
    sweep = 220.0 * (data_ink_pct / 100.0)
    if data_ink_pct < 55.0:
        g_col = theme.highlight
    elif data_ink_pct < 78.0:
        g_col = theme.amber
    else:
        g_col = theme.accent
    _draw_arc(canvas, gcx, gcy, gr, 160.0, sweep, g_col, 0.96 * a_stage, 18.0)

    # Glowing tip dot on gauge arc
    tip_rad = math.radians(160.0 + sweep)
    tx_tip = gcx + gr * math.cos(tip_rad)
    ty_tip = gcy + gr * math.sin(tip_rad)
    glow(canvas, tx_tip, ty_tip, 22, g_col, 0.65 * a_stage)
    dot(canvas, tx_tip, ty_tip, 7.5, theme.white, a_stage)

    # Large live percentage center readout
    draw_en(canvas, f"{int(round(data_ink_pct))}%", gcx, gcy + 14, sz=46, c=g_col, a=a_stage, align=0.5)
    draw_text(canvas, "目标 ≥ 85%", gcx, gcy + 48, 17, theme.ice, False, align=0.5, a=0.85 * a_stage)

    # Right-side breakdown bars inside gauge card (Data ink vs Clutter ink)
    bx_s = rx + 276.0
    bw_s = rw - 304.0
    # Formula pill
    box(canvas, bx_s, g_y + 72, bw_s, 46, 12, theme.dark_glass, 0.90 * a_stage)
    box(canvas, bx_s, g_y + 72, bw_s, 46, 12, theme.ice, 0.28 * a_stage, 1.2)
    draw_math(canvas, "数据墨水 / 总墨水", bx_s + bw_s * 0.5, g_y + 102, sz=20, c=theme.white, bold=True, align=0.5, a=a_stage)

    # Bar 1: Useful data ink
    draw_text(canvas, f"有效数据墨水  {int(round(data_ink_pct))}%", bx_s, g_y + 154, 19, theme.accent, True, a=a_stage)
    box(canvas, bx_s, g_y + 166, bw_s, 18, 9, "#071324", a_stage)
    box(canvas, bx_s, g_y + 166, bw_s * (data_ink_pct / 100.0), 18, 9, theme.accent, 0.95 * a_stage)

    # Bar 2: Redundant clutter ink
    draw_text(canvas, f"冗余装饰墨水  {int(round(clutter_ink_pct))}%", bx_s, g_y + 224, 19, theme.highlight, True, a=a_stage)
    box(canvas, bx_s, g_y + 236, bw_s, 18, 9, "#071324", a_stage)
    box(canvas, bx_s, g_y + 236, bw_s * (clutter_ink_pct / 100.0), 18, 9, theme.highlight, 0.92 * a_stage)

    draw_text(canvas, "删减无效元素，让数据本身成为主角", rx + rw * 0.5, g_y + g_h - 24, 19, theme.ice, False, align=0.5, a=0.90 * a_stage)

    # ------------------------------------------------------------------
    # Right Stage Bottom: Same Data Uptime vs Downtime Contrast (from original WPI slide!)
    # ------------------------------------------------------------------
    b_y, b_h = 612.0, 294.0
    a_bot = intro(t, 0.25, 0.48)
    pop_begin(canvas, rx + rw * 0.5, b_y + b_h * 0.5, a_bot, 24, 0)
    panel(canvas, rx, b_y, rw, b_h, theme, r=22, light=True, active=(bi >= 1), a=a_bot)
    box(canvas, rx + 22, b_y + 18, rw - 44, 44, 12, theme.primary if bi == 0 else theme.secondary, a_bot)
    draw_math(canvas, "同数据优选：Downtime = 1 − Uptime", rx + rw * 0.5, b_y + 47, sz=22, c=theme.white, bold=True, align=0.5, a=a_bot)

    # Two miniature side-by-side comparison charts inside bottom card
    mc_y = b_y + 84.0
    mc_h = 112.0
    # Left mini: Uptime (all bars ~0.91..0.99, tiny visual contrast)
    ux0, uw0 = rx + 34.0, 200.0
    box(canvas, ux0, mc_y, uw0, mc_h, 10, theme.paper_alt, a_bot)
    line(canvas, ux0 + 18, mc_y + mc_h - 20, ux0 + uw0 - 12, mc_y + mc_h - 20, theme.ink_sub, 0.7 * a_bot, 1.5)
    for j, upv in enumerate(_UPTIME):
        mbw = 24.0
        mbx = ux0 + 26 + j * 31.0
        mbh = (upv / 100.0) * 74.0
        box(canvas, mbx, mc_y + mc_h - 20 - mbh, mbw, mbh, 3, "#64748b", 0.85 * a_bot)
    draw_text(canvas, "Uptime (差异极难分辨)", ux0 + uw0 * 0.5, mc_y + mc_h - 4, 15, theme.ink_sub, True, align=0.5, a=a_bot)

    # Center arrow
    draw_math(canvas, "→", rx + rw * 0.5, mc_y + mc_h * 0.5 + 8, sz=32, c=theme.secondary, bold=True, align=0.5, a=a_bot)

    # Right mini: Downtime (0..10%, differences jump out cleanly!)
    dx0, dw0 = rx + rw - 234.0, 200.0
    box(canvas, dx0, mc_y, dw0, mc_h, 10, "#fff1f2" if bi >= 1 else theme.paper_alt, a_bot)
    box(canvas, dx0, mc_y, dw0, mc_h, 10, theme.secondary, 0.45 * a_bot, 1.4)
    line(canvas, dx0 + 18, mc_y + mc_h - 20, dx0 + dw0 - 12, mc_y + mc_h - 20, theme.ink_sub, 0.7 * a_bot, 1.5)
    for j, dnv in enumerate(_DOWNTIME):
        mbw = 24.0
        mbx = dx0 + 26 + j * 31.0
        mbh = (dnv / 10.0) * 74.0
        box(canvas, mbx, mc_y + mc_h - 20 - mbh, mbw, mbh, 3, theme.secondary if j == 3 else theme.primary, 0.92 * a_bot)
    draw_text(canvas, "Downtime (差异清晰)", dx0 + dw0 * 0.5, mc_y + mc_h - 4, 15, theme.secondary, True, align=0.5, a=a_bot)

    draw_wrapped_math(
        canvas,
        "面对同一组系统运行数据，改画停机率既减少了大面积色块墨水，又让各节点差距一眼可见。",
        rx + 28,
        b_y + 228,
        rw - 56,
        sz=20,
        c=theme.ink,
        a=a_bot,
        max_lines=2,
    )
    pop_end(canvas, a_bot)
