#!/usr/bin/env python3
"""Sync-Enhanced 7 Skia Templates combining SmartCourse Film Aesthetics + 5+1 Visual Cues + Sub-Beat Sync.

Built directly on top of `smartcourse_film_proto`'s themes, math typography, 3D tilted screen,
and 63 cached Vidu S3 clips — WITHOUT modifying any file in `smartcourse_film_proto/src/`.

Key Upgrades Across All 7 Templates:
1. Sub-beat acoustic clause-synced progressive reveal (fixes all 342 slides where visual items > beats!).
2. Absolute ZERO zoom cropping (`zoom=1.0` strictly on all 121 `figure_focus` and `hero_cover` figures!).
3. Replaces static yellow corner brackets with smooth ink-verified `figure_module_lightup` + Apple Pencil hairline.
4. Outer non-cropping soft spotlight smoothly morphs (0.40s) across active cards/rows/nodes/formulas/columns
   with ZERO mid-slide flash, plus simultaneous left-symbol cross-lighting on `formula_derivation`.
5. Inner `multiply_highlight` sweep + Apple Pencil `clean_underline` + Apple Pencil `hairline_frame` strictly
   obey Stage-1 reveal restraint (`>= reveal_end + 120ms`) and Stage-3 `0.60s` breathing release.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import skia as sk

from skia_primitives import (
    _draw_hero_emblem,
    _measure_math_parts,
    arrow,
    box,
    clamp,
    dot,
    draw_curved_3d_screen,
    draw_en,
    draw_image_fit,
    draw_math,
    draw_slide_heading,
    draw_text,
    draw_wrapped_math,
    glow,
    grad_paint,
    intro,
    layout_runs,
    line,
    load_skia_image,
    mix,
    panel,
    pop_begin,
    pop_end,
    traveling_pulse,
)
from themes import H, Theme, W

from dev.sync_film.skia_visual_cues import (
    compute_active_item_visual_state,
    draw_skia_apple_pencil_hairline_frame,
    draw_skia_apple_pencil_underline,
    draw_skia_card_spotlights,
    draw_skia_figure_module_crossfade,
    draw_skia_multiply_highlight,
    ease_in_out_sine,
    ease_out_cubic,
    resolve_figure_focus_modules,
)

BODY_STAGE = (48.0, 134.0, float(W - 96), 804.0)


# ---------------------------------------------------------------------------
# Template 1: hero_cover (Zero-crop figure + sub-beat synced chip progression)
# ---------------------------------------------------------------------------


def render_hero_cover_sync(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
    sync_sched: dict[str, Any],
) -> None:
    a_stage = intro(t, 0.0, 0.60)
    teacher_mode = bool(spec.get("teacher_host", True))
    items_sched = sync_sched.get("items", [])
    vis = compute_active_item_visual_state(
        items_sched, t, float(sync_sched.get("release_start_s", dur - 0.6)), float(sync_sched.get("release_dur_s", 0.6))
    )

    if teacher_mode:
        sw, sh = 1280, 760
        off = sk.Surface(sw, sh)
        oc = off.getCanvas()
        oc.clear(sk.Color(0, 0, 0, 0))

        box(oc, 0, 0, sw, sh, 0, grad_paint(0, 0, sw * 0.4, sh, [theme.dark_card, theme.dark_glass], 0.94))
        for gx in range(80, sw, 110):
            line(oc, gx, 0, gx, sh, theme.ice, 0.055, 1.0)
        for gy in range(80, sh, 110):
            line(oc, 0, gy, sw, gy, theme.ice, 0.055, 1.0)
        glow(oc, sw * 0.50, sh * 0.42, 420, theme.accent, 0.14)

        chips = spec.get("chips", [])[:3]
        p_idx = (
            vis["secondary_idx"]
            if (vis["secondary_idx"] >= 0 and vis["morph_u"] > 0.01)
            else (vis["primary_idx"] if vis["outer_alpha"] > 0.05 else -1)
        )
        if chips:
            tab_w = (sw - 140) / max(1, len(chips))
            for i, ch_item in enumerate(chips):
                tx = 70 + i * tab_w
                is_act = (i == p_idx)
                line(oc, tx, 56, tx + tab_w - 36, 56, theme.accent if is_act else theme.ice, 0.92 if is_act else 0.22, 3.2 if is_act else 1.5)
                tw_drawn = draw_math(oc, f"{i + 1:02d}  {ch_item.get('title', '')}", tx, 94, sz=24, c=theme.accent if is_act else theme.ice, bold=is_act, maxw=tab_w - 40, a=0.95 if is_act else 0.62)
                if i < len(vis["inner_states"]):
                    ia, swf = vis["inner_states"][i]
                    if ia > 0.02:
                        draw_skia_apple_pencil_underline(oc, tx, tx + min(tab_w - 40, tw_drawn), 104, sweep_frac=swf, alpha=ia, color_hex=theme.highlight, seed=10 + i)

        fig_key = spec.get("figure_asset")
        has_fig = bool(fig_key and fig_key in assets)
        if has_fig:
            img = load_skia_image(assets[fig_key])
            text_x, text_maxw = 74, 680
            draw_en(oc, spec.get("kicker", "COURSE OVERVIEW"), text_x, 194, sz=22, c=theme.accent, a=0.95, align=0.0, maxw=text_maxw)
            line(oc, text_x, 214, text_x + 320 * a_stage, 214, theme.accent, 0.78, 2.4)
            draw_wrapped_math(oc, spec.get("headline", ""), text_x, 294, text_maxw, sz=58, c=theme.white, bold=True, a=1.0, max_lines=2)
            sub = spec.get("subhead", "")
            if sub:
                draw_math(oc, sub, text_x, 424, sz=26, c=theme.ice, bold=False, align=0.0, maxw=text_maxw)
            if img is not None:
                fx, fy, fw, fh = 786, 152, 424, 316
                panel(oc, fx - 8, fy - 8, fw + 16, fh + 16, theme, r=18, light=False, active=True, a=1.0)
                # Strict zero cropping (zoom=1.0)!
                draw_image_fit(oc, img, fx, fy, fw, fh, r=12, zoom=1.0, a=1.0)
        else:
            _draw_hero_emblem(oc, theme, sw * 0.5, 224, t, a_stage)
            draw_en(oc, spec.get("kicker", "COURSE OVERVIEW"), sw * 0.5, 352, sz=22, c=theme.accent, a=0.94, align=0.5, maxw=sw - 140)
            draw_math(oc, spec.get("headline", ""), sw * 0.5, 438, sz=66, c=theme.white, bold=True, align=0.5, maxw=sw - 140)
            lw = 640 * a_stage
            line(oc, sw * 0.5 - lw * 0.5, 474, sw * 0.5 + lw * 0.5, 474, theme.accent, 0.80, 2.6)
            traveling_pulse(oc, sw * 0.5 - lw * 0.5, 474, sw * 0.5 + lw * 0.5, 474, t, theme.accent, speed=0.35)
            sub = spec.get("subhead", "")
            if sub:
                draw_math(oc, sub, sw * 0.5, 526, sz=28, c=theme.ice, bold=False, align=0.5, maxw=sw - 140)

        tagline = spec.get("tagline", "")
        if tagline:
            ty = 576 if not has_fig else 522
            box(oc, 74, ty, sw - 148, 66, 33, "#041224", 0.84)
            box(oc, 74, ty, sw - 148, 66, 33, theme.highlight, 0.45, 1.5)
            box(oc, 96, ty + 18, 6, 30, 3, theme.highlight, 1.0)
            draw_math(oc, tagline, sw * 0.5 + 8, ty + 43, sz=25, c=theme.highlight, bold=True, align=0.5, maxw=sw - 210)

        if chips:
            n = len(chips)
            gap = 18
            cw = (sw - 148 - gap * (n - 1)) / n
            cy_c = 660 if not has_fig else 618
            for i, ch_item in enumerate(chips):
                cx_c = 74 + i * (cw + gap)
                ia, swf = vis["inner_states"][i] if i < len(vis["inner_states"]) else (0.0, 0.0)
                is_act = ia > 0.05
                box(oc, cx_c, cy_c, cw, 74, 14, "#06192e" if not is_act else theme.primary, 0.78 if not is_act else 0.45)
                box(oc, cx_c, cy_c, cw, 74, 14, theme.highlight if is_act else theme.ice, 0.72 if is_act else 0.22, 1.6 if is_act else 1.0)
                if ia > 0.02:
                    draw_skia_multiply_highlight(oc, (cx_c + 10, cy_c + 14, cw - 20, 46), sweep_frac=swf, alpha=ia, is_light_card=False, theme=theme)
                draw_math(oc, ch_item.get("desc", ""), cx_c + 16, cy_c + 44, sz=19, c=theme.white if is_act else theme.ice, bold=is_act, maxw=cw - 32)
                if ia > 0.02:
                    draw_skia_apple_pencil_hairline_frame(oc, (cx_c, cy_c, cw, 74), sweep_frac=swf, alpha=ia, color_hex=theme.highlight, pad_px=4.0, seed=100 + i)

        off_rgba = np.ascontiguousarray(off.makeImageSnapshot().toarray(colorType=sk.ColorType.kRGBA_8888_ColorType))
        dx_in = -38.0 * (1.0 - a_stage)
        draw_curved_3d_screen(
            canvas,
            off_rgba,
            theme,
            dst_x=76.0 + dx_in,
            dst_y=158.0,
            out_w=1152,
            out_h=754,
            a=a_stage,
            draw_reflection=False,
        )
        return

    # Full-width non-teacher cover
    sx, sy, sw, sh = 128, 174, 1664, 520
    pop_begin(canvas, sx + sw * 0.5, sy + sh * 0.5, a_stage, 0, 26, 0.96)
    panel(canvas, sx, sy, sw, sh, theme, r=30, light=False, a=0.96)
    fig_key = spec.get("figure_asset")
    has_fig = bool(fig_key and fig_key in assets)
    text_cx = sx + (sw * 0.305 if has_fig else sw * 0.5)
    text_maxw = sw * (0.54 if has_fig else 0.82)
    if has_fig:
        img = load_skia_image(assets[fig_key])
        if img is not None:
            fx, fy, fw, fh = sx + sw * 0.62, sy + 46, sw * 0.34, sh - 92
            panel(canvas, fx - 8, fy - 8, fw + 16, fh + 16, theme, r=20, light=False, active=True, a=a_stage)
            draw_image_fit(canvas, img, fx, fy, fw, fh, r=14, zoom=1.0, a=a_stage)
    draw_en(canvas, spec.get("kicker", "COURSE OVERVIEW"), text_cx, sy + 96, sz=22, c=theme.accent, a=0.92 * a_stage, align=0.5, maxw=text_maxw)
    draw_math(canvas, spec.get("headline", ""), text_cx, sy + 206, sz=66, c=theme.white, bold=True, align=0.5, a=a_stage, maxw=text_maxw)
    sub = spec.get("subhead", "")
    if sub:
        draw_math(canvas, sub, text_cx, sy + 306, sz=32, c=theme.ice, bold=False, align=0.5, maxw=text_maxw)
    pop_end(canvas, a_stage)

    chips = spec.get("chips", [])[:4]
    if chips:
        n = len(chips)
        gap = 28
        cw = (1664 - gap * (n - 1)) / n
        cy, ch = 724, 178
        light_mode = not theme.prefer_dark_cards
        fg = theme.ink if light_mode else theme.white
        fg_sub = theme.ink_sub if light_mode else theme.ice
        for i, ch_item in enumerate(chips):
            rs = float(items_sched[i]["reveal_start_s"]) if i < len(items_sched) else (0.30 + i * 0.45)
            ai = intro(t, rs, 0.34)
            if ai <= 0.01:
                continue
            cx = 128 + i * (cw + gap)
            ia, swf = vis["inner_states"][i] if i < len(vis["inner_states"]) else (0.0, 0.0)
            pop_begin(canvas, cx + cw * 0.5, cy + ch * 0.5, ai, 0, 22)
            panel(canvas, cx, cy, cw, ch, theme, r=20, light=light_mode, active=(ia > 0.05), a=1.0)
            box(canvas, cx + 22, cy + 20, 56, 32, 16, theme.amber if ia > 0.05 else theme.primary, 1.0)
            draw_en(canvas, f"{i + 1:02d}", cx + 50, cy + 43, sz=18, c=theme.white, a=1.0, align=0.5)
            tw_d = draw_math(canvas, ch_item.get("title", ""), cx + 22, cy + 92, sz=30, c=fg, bold=True, maxw=cw - 44, a=1.0)
            if ia > 0.02:
                draw_skia_apple_pencil_underline(canvas, cx + 22, cx + 22 + min(cw - 44, tw_d), cy + 102, sweep_frac=swf, alpha=ia, color_hex=theme.primary if light_mode else theme.highlight, seed=20 + i)
            draw_wrapped_math(canvas, ch_item.get("desc", ""), cx + 22, cy + 128, cw - 44, sz=22, c=fg_sub, a=1.0, max_lines=2)
            pop_end(canvas, ai)


# ---------------------------------------------------------------------------
# Template 2: concept_cards (Sub-beat progressive cards + Outer spotlight + Multiply + Pencil underline)
# ---------------------------------------------------------------------------


def render_concept_cards_sync(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
    sync_sched: dict[str, Any],
) -> None:
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    cards = spec.get("cards", [])[:4]
    items_sched = sync_sched.get("items", [])
    vis = compute_active_item_visual_state(
        items_sched, t, float(sync_sched.get("release_start_s", dur - 0.6)), float(sync_sched.get("release_dur_s", 0.6))
    )

    glide = intro(t, 0.15, 0.55)
    lx = mix(520, 96, glide)
    ly, lw, lh = 264.0, 520.0, 622.0
    a_left = intro(t, 0.04, 0.36)
    pop_begin(canvas, lx + lw * 0.5, ly + lh * 0.5, a_left, 0, 18)
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, active=True, a=1.0)
    box(canvas, lx + 28, ly + 28, 128, 36, 18, theme.primary, 1.0)
    draw_text(canvas, spec.get("anchor_badge", "核心概念"), lx + 92, ly + 53, 20, theme.white, True, align=0.5, a=1.0)
    draw_wrapped_math(canvas, spec.get("anchor_title", spec.get("headline", "")), lx + 28, ly + 112, lw - 56, sz=36, c=theme.white, bold=True, a=1.0, max_lines=3)
    line(canvas, lx + 28, ly + 238, lx + lw - 28, ly + 238, theme.accent, 0.55, 2.0)

    fig_key = spec.get("figure_asset")
    if fig_key and fig_key in assets:
        img = load_skia_image(assets[fig_key])
        if img is not None:
            draw_image_fit(canvas, img, lx + 28, ly + 260, lw - 56, 220, r=14, zoom=1.0, a=1.0, bg_fill=theme.paper)
            draw_wrapped_math(canvas, spec.get("anchor_summary", ""), lx + 28, ly + 516, lw - 56, sz=23, c=theme.ice, a=1.0, max_lines=3)
    else:
        draw_wrapped_math(canvas, spec.get("anchor_summary", ""), lx + 28, ly + 280, lw - 56, sz=26, c=theme.ice, a=1.0, line_h=40, max_lines=7)
    pop_end(canvas, a_left)

    n = max(1, len(cards))
    rx, rw = 656.0, 1168.0
    gap = 20.0
    ch = (622.0 - gap * (n - 1)) / n
    light_mode = not theme.prefer_dark_cards
    fg = theme.ink if light_mode else theme.white
    fg_sub = theme.ink_sub if light_mode else theme.ice

    card_rects: list[tuple[float, float, float, float]] = []
    visible_count = 0
    for i, card in enumerate(cards):
        cy = 264.0 + i * (ch + gap)
        card_rects.append((rx, cy, rw, ch))
        rs = float(items_sched[i]["reveal_start_s"]) if i < len(items_sched) else (0.35 + i * 0.55)
        ai = intro(t, rs, 0.34)
        if ai <= 0.01:
            continue
        visible_count += 1
        ia, swf = vis["inner_states"][i] if i < len(vis["inner_states"]) else (0.0, 0.0)
        is_act = ia > 0.05
        pop_begin(canvas, rx + rw * 0.5, cy + ch * 0.5, ai, 36, 0)
        panel(canvas, rx, cy, rw, ch, theme, r=20, light=light_mode, active=is_act, a=1.0)
        box(canvas, rx + 18, cy + 18, 7, ch - 36, 3.5, theme.amber if is_act else theme.accent, 1.0)
        tag = card.get("tag", f"要点 {i + 1}")
        box(canvas, rx + 42, cy + 20, 152, 34, 17, theme.amber if is_act else theme.primary, 1.0)
        draw_text(canvas, tag, rx + 118, cy + 44, 20, theme.white, True, align=0.5, maxw=138, a=1.0)

        # Title + inner multiply highlighter sweep on active title/description strictly after reveal!
        title_str = card.get("title", "")
        tw_drawn = draw_math(canvas, title_str, rx + 214, cy + 47, sz=30, c=fg, bold=True, maxw=rw - 244, a=1.0)
        if ia > 0.02:
            draw_skia_multiply_highlight(
                canvas,
                (rx + 208, cy + 18, min(rw - 232, tw_drawn + 14), 38),
                sweep_frac=swf,
                alpha=ia,
                is_light_card=light_mode,
                theme=theme,
            )
            draw_skia_apple_pencil_underline(
                canvas,
                rx + 214,
                rx + 214 + min(rw - 244, tw_drawn),
                cy + (62 if ("_" in title_str or any(c in title_str for c in "gypqj")) else 58),
                sweep_frac=swf,
                alpha=ia,
                color_hex=theme.primary if light_mode else theme.highlight,
                seed=200 + i,
            )
        draw_wrapped_math(canvas, card.get("desc", ""), rx + 44, cy + 93, rw - 76, sz=24, c=fg_sub, a=1.0, max_lines=3 if n <= 3 else 2)
        arrow(canvas, lx + lw + 6, cy + ch * 0.5, rx - 8, cy + ch * 0.5, ai, theme.amber if is_act else theme.accent, w=3.2, head=13, a=0.85)
        pop_end(canvas, ai)

    # Per-card smooth dim crossfade strictly on settled visible right cards (ZERO protruding dark box during slide-in!)
    if visible_count >= 2 and vis["outer_alpha"] > 0.01:
        vis_cards: list[tuple[float, float, float, float, float]] = []
        vis_weights: list[float] = []
        vis_scales: list[float] = []
        i_ws = vis.get("item_weights", [])
        for i, r in enumerate(card_rects):
            rs = float(items_sched[i]["reveal_start_s"]) if i < len(items_sched) else (0.35 + i * 0.55)
            ai_c = intro(t, rs, 0.34)
            if ai_c > 0.01:
                vis_cards.append((r[0], r[1], r[2], r[3], 20.0))
                vis_weights.append(float(i_ws[i]) if i < len(i_ws) else 0.0)
                vis_scales.append(clamp((ai_c - 0.90) / 0.10))
        draw_skia_card_spotlights(
            canvas,
            vis_cards,
            vis_weights,
            outer_alpha=vis["outer_alpha"],
            dim_strength=0.28,
            card_scales=vis_scales,
        )


# ---------------------------------------------------------------------------
# Template 3: dual_mapping (Sub-beat pair reveal + Outer pair spotlight + Multiply + Pencil underline)
# ---------------------------------------------------------------------------


def render_dual_mapping_sync(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
    sync_sched: dict[str, Any],
) -> None:
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    rows = spec.get("rows", [])[:4]
    items_sched = sync_sched.get("items", [])
    vis = compute_active_item_visual_state(
        items_sched, t, float(sync_sched.get("release_start_s", dur - 0.6)), float(sync_sched.get("release_dur_s", 0.6))
    )

    col_lx, col_rx, col_w = 96.0, 1024.0, 800.0
    a0 = intro(t, 0.06, 0.36)
    box(canvas, col_lx, 256, col_w, 56, 28, theme.dark_card, 0.88 * a0)
    box(canvas, col_lx, 256, col_w, 56, 28, theme.accent, 0.65 * a0, 1.8)
    draw_text(canvas, spec.get("left_header", "原件概念 / 现象"), col_lx + col_w * 0.5, 294, 27, theme.accent, True, align=0.5, a=a0)

    box(canvas, col_rx, 256, col_w, 56, 28, theme.primary, 0.90 * a0)
    box(canvas, col_rx, 256, col_w, 56, 28, theme.ice, 0.55 * a0, 1.8)
    draw_text(canvas, spec.get("right_header", "核心原理 / 数学对应"), col_rx + col_w * 0.5, 294, 27, theme.white, True, align=0.5, a=a0)

    n = max(1, len(rows))
    gap = 20.0
    rh = (560.0 - gap * (n - 1)) / n
    visible_count = 0
    light_row = not theme.prefer_dark_cards
    fg = theme.ink if light_row else theme.white
    fg_sub = theme.ink_sub if light_row else theme.ice

    # Optional column-first focus mode (e.g. "Last Time" Left column -> "Today" Right column)
    dcm = sync_sched.get("dual_column_mode")
    col_outer_a = 0.0
    col_left_w = 1.0
    col_right_w = 1.0
    col_left_inner = (0.0, 0.0)
    col_right_inner = (0.0, 0.0)
    if isinstance(dcm, dict):
        rel_s = float(sync_sched.get("release_start_s", dur - 0.6))
        rel_d = float(sync_sched.get("release_dur_s", 0.6))
        ls, le = float(dcm["left_start_s"]), float(dcm["left_end_s"])
        rs_c, re_c = float(dcm["right_start_s"]), min(rel_s, float(dcm["right_end_s"]))
        if t >= ls and t < rel_s + rel_d:
            if t >= rel_s:
                col_outer_a = 1.0 - ease_in_out_sine((t - rel_s) / max(0.12, rel_d))
            elif t < ls + 0.30:
                col_outer_a = ease_out_cubic((t - ls) / 0.30)
            else:
                col_outer_a = 1.0
            # Smooth crossfade from Left column to Right column over 0.34s
            t_sw1 = max(le + 0.08, rs_c)
            t_sw0 = max(ls, t_sw1 - 0.34)
            if t <= t_sw0:
                col_left_w, col_right_w = 1.0, 0.0
            elif t < t_sw1:
                u_sw = ease_in_out_sine((t - t_sw0) / max(0.05, t_sw1 - t_sw0))
                col_left_w, col_right_w = 1.0 - u_sw, u_sw
            else:
                col_left_w, col_right_w = 0.0, 1.0
            # Inner highlight envelopes per column
            if ls <= t <= le + 0.25:
                sw_l = clamp((t - ls) / 0.28)
                al_l = (1.0 - ease_out_cubic((t - le) / 0.25)) if t > le else clamp((t - ls) / 0.12)
                col_left_inner = (al_l, sw_l)
            if rs_c <= t <= re_c + 0.25:
                sw_r = clamp((t - rs_c) / 0.28)
                if t >= rel_s:
                    al_r = 1.0 - ease_in_out_sine((t - rel_s) / max(0.12, rel_d))
                elif t > re_c:
                    al_r = 1.0 - ease_out_cubic((t - re_c) / 0.25)
                else:
                    al_r = clamp((t - rs_c) / 0.12)
                col_right_inner = (al_r, sw_r)

    dm_cards: list[tuple[float, float, float, float, float]] = []
    dm_weights: list[float] = []
    dm_scales: list[float] = []
    i_ws = vis.get("item_weights", [])

    for i, row in enumerate(rows):
        ry = 334.0 + i * (rh + gap)
        rs = float(items_sched[i]["reveal_start_s"]) if i < len(items_sched) else (0.30 + i * 0.55)
        ai = intro(t, rs, 0.34)
        if ai <= 0.01:
            continue
        visible_count += 1
        if isinstance(dcm, dict):
            ia_l, swf_l = col_left_inner
            ia_r, swf_r = col_right_inner
            is_act_l = ia_l > 0.05
            is_act_r = ia_r > 0.05
            is_act = is_act_l or is_act_r
            w_l, w_r = col_left_w, col_right_w
        else:
            ia, swf = vis["inner_states"][i] if i < len(vis["inner_states"]) else (0.0, 0.0)
            ia_l, swf_l = ia, swf
            ia_r, swf_r = ia, swf
            is_act_l = is_act_r = is_act = ia > 0.05
            w_l = w_r = float(i_ws[i]) if i < len(i_ws) else 0.0

        c_sc_i = clamp((ai - 0.90) / 0.10)
        dm_cards.append((col_lx, ry, col_w, rh, 20.0))
        dm_weights.append(w_l)
        dm_scales.append(c_sc_i)
        dm_cards.append((col_rx, ry, col_w, rh, 20.0))
        dm_weights.append(w_r)
        dm_scales.append(c_sc_i)

        # Left card (always consistent light/dark card style — ZERO dark-navy blackout flash!)
        pop_begin(canvas, col_lx + col_w * 0.5, ry + rh * 0.5, ai, -24, 0)
        panel(canvas, col_lx, ry, col_w, rh, theme, r=20, light=light_row, active=is_act_l, a=1.0)
        box(canvas, col_lx + 20, ry + 20, 7, rh - 40, 3.5, theme.amber if is_act_l else theme.accent, 1.0)
        lt_w = draw_math(canvas, row.get("left_title", ""), col_lx + 44, ry + 50, sz=31, c=fg, bold=True, maxw=col_w - 68, a=1.0)
        if ia_l > 0.02:
            draw_skia_multiply_highlight(
                canvas,
                (col_lx + 38, ry + 21, min(col_w - 58, lt_w + 14), 38),
                sweep_frac=swf_l,
                alpha=ia_l,
                is_light_card=light_row,
                theme=theme,
            )
        draw_wrapped_math(canvas, row.get("left_desc", ""), col_lx + 44, ry + 88, col_w - 68, sz=23, c=fg_sub, a=1.0, max_lines=2)
        pop_end(canvas, ai)

        # Center animated arrow + pulse
        ax1, ax2, ay = col_lx + col_w + 14, col_rx - 14, ry + rh * 0.5
        arrow(canvas, ax1, ay, ax2, ay, ai, theme.amber if is_act else theme.accent, w=4.2, head=16, a=ai)
        if is_act:
            traveling_pulse(canvas, ax1, ay, ax2, ay, t, theme.highlight, speed=0.9, phase=i * 0.25, a=ai)

        # Right card
        pop_begin(canvas, col_rx + col_w * 0.5, ry + rh * 0.5, ai, 24, 0)
        panel(canvas, col_rx, ry, col_w, rh, theme, r=20, light=light_row, active=is_act_r, a=1.0)
        box(canvas, col_rx + 20, ry + 20, 7, rh - 40, 3.5, theme.amber if is_act_r else theme.primary, 1.0)
        rt_str = row.get("right_title", "")
        rt_w = draw_math(canvas, rt_str, col_rx + 44, ry + 50, sz=31, c=fg, bold=True, maxw=col_w - 68, a=1.0)
        if ia_r > 0.02:
            draw_skia_apple_pencil_underline(
                canvas,
                col_rx + 44,
                col_rx + 44 + min(col_w - 68, rt_w),
                ry + (66 if ("_" in rt_str or any(c in rt_str for c in "gypqj")) else 61),
                sweep_frac=swf_r,
                alpha=ia_r,
                color_hex=theme.primary if light_row else theme.highlight,
                seed=300 + i,
            )
        draw_wrapped_math(canvas, row.get("right_desc", ""), col_rx + 44, ry + 93, col_w - 68, sz=23, c=fg_sub, a=1.0, max_lines=2)
        pop_end(canvas, ai)

    eff_outer = col_outer_a if isinstance(dcm, dict) else vis["outer_alpha"]
    if visible_count >= 2 and eff_outer > 0.01:
        draw_skia_card_spotlights(
            canvas,
            dm_cards,
            dm_weights,
            outer_alpha=eff_outer,
            dim_strength=0.28,
            card_scales=dm_scales,
        )


# ---------------------------------------------------------------------------
# Template 4: flow_pipeline (Sequential node light-up + Apple Pencil hairline frame + pulse)
# ---------------------------------------------------------------------------


def render_flow_pipeline_sync(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
    sync_sched: dict[str, Any],
) -> None:
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    steps = spec.get("steps", [])[:5]
    items_sched = sync_sched.get("items", [])
    vis = compute_active_item_visual_state(
        items_sched, t, float(sync_sched.get("release_start_s", dur - 0.6)), float(sync_sched.get("release_dur_s", 0.6))
    )

    a_bg = intro(t, 0.04, 0.36)
    sx, sy, sw, sh = 96.0, 266.0, 1728.0, 456.0
    panel(canvas, sx, sy, sw, sh, theme, r=28, light=False, a=a_bg)

    n = max(1, len(steps))
    # Evenly divide container width with generous inner side padding so NO node caption EVER touches container border!
    inner_pad = 34.0
    col_w = (sw - inner_pad * 2.0) / float(n)
    cy = sy + 204.0
    centers = [(sx + inner_pad + (i + 0.5) * col_w, cy) for i in range(n)]

    # Connecting luminous arrows
    nw, nh = min(184.0, col_w - 54.0) if n >= 5 else 184.0, 136.0
    for i in range(n - 1):
        rs = float(items_sched[i + 1]["reveal_start_s"]) if (i + 1) < len(items_sched) else (0.35 + i * 0.45)
        ai = intro(t, rs - 0.12, 0.36)
        if ai <= 0.01:
            continue
        x1, y1 = centers[i][0] + nw * 0.5 + 10, centers[i][1]
        x2, y2 = centers[i + 1][0] - nw * 0.5 - 10, centers[i + 1][1]
        if x2 <= x1 + 14:
            continue
        is_hot = vis["primary_idx"] >= i + 1
        arrow(canvas, x1, y1, x2, y2, ai, theme.highlight if is_hot else theme.accent, w=4.5, head=16, a=ai)
        if ai > 0.75:
            traveling_pulse(canvas, x1, y1, x2, y2, t, theme.accent, speed=0.75, phase=i * 0.3, a=ai)

    vis_nodes: list[tuple[float, float, float, float, float]] = []
    vis_node_weights: list[float] = []
    vis_node_scales: list[float] = []
    i_ws = vis.get("item_weights", [])
    visible_count = 0
    for i, st_item in enumerate(steps):
        nx, ny = centers[i]
        cap_w = min(286.0, col_w - 22.0)
        cap_cx = max(sx + 28.0 + cap_w * 0.5, min(sx + sw - 28.0 - cap_w * 0.5, nx))
        rs = float(items_sched[i]["reveal_start_s"]) if i < len(items_sched) else (0.20 + i * 0.45)
        ai = intro(t, rs, 0.34)
        if ai <= 0.01:
            continue
        visible_count += 1
        ia, swf = vis["inner_states"][i] if i < len(vis["inner_states"]) else (0.0, 0.0)
        is_act = ia > 0.05
        vis_nodes.append((nx - nw * 0.5, ny - nh * 0.5, nw, nh, 24.0))
        vis_node_weights.append(float(i_ws[i]) if i < len(i_ws) else 0.0)
        vis_node_scales.append(clamp((ai - 0.90) / 0.10))
        pop_begin(canvas, nx, ny, ai, 0, 18, 0.92)
        glow(canvas, nx, ny, 128 if is_act else 92, theme.highlight if is_act else theme.accent, 0.28 if is_act else 0.15)
        panel(canvas, nx - nw * 0.5, ny - nh * 0.5, nw, nh, theme, r=24, light=True, active=is_act, a=1.0)
        # Draw hairline frame BEFORE the top '01'/'02' pill badge so the stroke sits neatly behind the badge!
        if ia > 0.02:
            draw_skia_apple_pencil_hairline_frame(
                canvas,
                (nx - nw * 0.5, ny - nh * 0.5, nw, nh),
                sweep_frac=swf,
                alpha=ia,
                color_hex=theme.highlight,
                pad_px=6.0,
                seed=400 + i,
            )
        box(canvas, nx - 36, ny - nh * 0.5 - 16, 72, 30, 15, theme.amber if is_act else theme.primary, 1.0)
        draw_en(canvas, f"0{i + 1}", nx, ny - nh * 0.5 + 5, sz=17, c=theme.white, a=1.0, align=0.5)
        draw_math(canvas, st_item.get("node", ""), nx, ny + 6, sz=30, c=theme.ink, bold=True, align=0.5, maxw=nw - 24, a=1.0)
        draw_math(canvas, st_item.get("sub", ""), nx, ny + 42, sz=20, c=theme.ink_sub, bold=False, align=0.5, maxw=nw - 24, a=1.0)
        draw_wrapped_math(canvas, st_item.get("caption", ""), cap_cx, ny + nh * 0.5 + 40, cap_w, sz=22, c=theme.highlight if is_act else theme.ice, bold=is_act, a=1.0, align=0.5, max_lines=2)
        pop_end(canvas, ai)

    # Smooth per-node dim crossfade strictly on node cards (ZERO drifting spotlight box over dark backdrop!)
    if visible_count >= 2 and vis["outer_alpha"] > 0.01:
        draw_skia_card_spotlights(
            canvas,
            vis_nodes,
            vis_node_weights,
            outer_alpha=vis["outer_alpha"],
            dim_strength=0.28,
            card_scales=vis_node_scales,
        )

    takeaway = spec.get("takeaway", "")
    if takeaway:
        last_rs = float(items_sched[-1]["reveal_start_s"]) if items_sched else 0.5
        at = intro(t, max(0.5, last_rs - 0.1), 0.45)
        bx, by, bw, bh = 160.0, 764.0, 1600.0, 96.0
        panel(canvas, bx, by, bw, bh, theme, r=24, light=False, active=True, a=at)
        box(canvas, bx + 26, by + 24, 7, bh - 48, 3.5, theme.accent, at)
        draw_math(canvas, takeaway, bx + bw * 0.5 + 12, by + 60, sz=30, c=theme.white, bold=True, align=0.5, a=at, maxw=bw - 90)


# ---------------------------------------------------------------------------
# Template 5: formula_derivation (Synchronized step spotlight + left symbol cross-light + Pencil underline)
# ---------------------------------------------------------------------------


def render_formula_derivation_sync(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
    sync_sched: dict[str, Any],
) -> None:
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    items_sched = sync_sched.get("items", [])
    sym_links: list[list[int]] = sync_sched.get("symbol_links", [])
    vis = compute_active_item_visual_state(
        items_sched, t, float(sync_sched.get("release_start_s", dur - 0.6)), float(sync_sched.get("release_dur_s", 0.6))
    )
    active_step = (
        vis["secondary_idx"]
        if (vis["secondary_idx"] >= 0 and vis["morph_u"] > 0.01)
        else (vis["primary_idx"] if vis["outer_alpha"] > 0.05 else -1)
    )
    active_syms = set(sym_links[active_step]) if (0 <= active_step < len(sym_links)) else set()

    # Left symbol legend card
    a_left = intro(t, 0.05, 0.36)
    lx, ly, lw, lh = 96.0, 262.0, 540.0, 560.0
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, a=a_left)
    draw_text(canvas, spec.get("legend_title", "关键符号与物理量"), lx + lw * 0.5, ly + 52, 28, theme.accent, True, align=0.5, a=a_left)
    line(canvas, lx + 28, ly + 74, lx + lw - 28, ly + 74, theme.ice, 0.25 * a_left, 1.5)

    fig_key = spec.get("figure_asset")
    y_sym = ly + 102
    if fig_key and fig_key in assets:
        img = load_skia_image(assets[fig_key])
        if img is not None:
            draw_image_fit(canvas, img, lx + 28, ly + 92, lw - 56, 200, r=14, zoom=1.0, a=a_left, bg_fill=theme.paper)
            y_sym = ly + 314

    symbols = spec.get("symbols", [])[:5]
    ia_cur, swf_cur = vis["inner_states"][active_step] if (0 <= active_step < len(vis["inner_states"])) else (0.0, 0.0)
    for i, sym in enumerate(symbols):
        sy = y_sym + i * 52
        if sy + 42 > ly + lh - 12:
            break
        is_linked = (i in active_syms) and (ia_cur > 0.04)
        box(canvas, lx + 28, sy, lw - 56, 42, 12, theme.primary if is_linked else theme.dark_glass, (0.48 if is_linked else 0.85) * a_left)
        if is_linked:
            box(canvas, lx + 28, sy, lw - 56, 42, 12, theme.highlight, 0.72 * ia_cur, 1.8)
            draw_skia_multiply_highlight(canvas, (lx + 30, sy + 2, lw - 60, 38), sweep_frac=swf_cur, alpha=ia_cur, is_light_card=False, theme=theme)
        draw_text(canvas, sym.get("label", ""), lx + 46, sy + 29, 22, theme.white if is_linked else theme.ice, True, maxw=160, a=a_left)
        draw_math(canvas, sym.get("expr", ""), lx + 218, sy + 29, sz=24, c=theme.highlight, bold=True, maxw=lw - 260, a=a_left)

    # Right sequential formula derivation steps
    steps = spec.get("formula_steps", [])[:3]
    rx, rw = 674.0, 1150.0
    n = max(1, len(steps))
    gap = 24.0
    sh = (560.0 - gap * (n - 1)) / n
    step_rects: list[tuple[float, float, float, float]] = []
    visible_count = 0

    for i, fst in enumerate(steps):
        sy = 262.0 + i * (sh + gap)
        step_rects.append((rx, sy, rw, sh))
        rs = float(items_sched[i]["reveal_start_s"]) if i < len(items_sched) else (0.30 + i * 0.6)
        ai = intro(t, rs, 0.34)
        if ai <= 0.01:
            continue
        visible_count += 1
        ia, swf = vis["inner_states"][i] if i < len(vis["inner_states"]) else (0.0, 0.0)
        is_act = ia > 0.05
        pop_begin(canvas, rx + rw * 0.5, sy + sh * 0.5, ai, 0, 20)
        panel(canvas, rx, sy, rw, sh, theme, r=22, light=True, active=is_act, a=1.0)
        box(canvas, rx + 26, sy + 22, 134, 34, 17, theme.amber if is_act else theme.primary, 1.0)
        draw_text(canvas, fst.get("badge", f"第 {i + 1} 步"), rx + 93, sy + 46, 20, theme.white, True, align=0.5, a=1.0)
        draw_math(canvas, fst.get("title", ""), rx + 180, sy + 48, sz=28, c=theme.ink, bold=True, maxw=rw - 210, a=1.0)

        px_box, py_box, pw_box, ph_box = rx + 26, sy + 72, rw - 52, sh - 96
        box(canvas, px_box, py_box, pw_box, ph_box, 16, theme.paper_alt, 0.95)
        box(canvas, px_box, py_box, pw_box, ph_box, 16, theme.amber if is_act else theme.primary, 0.45 if is_act else 0.32, 1.8)
        f_expr = fst.get("formula", "")
        f_base_y = py_box + ph_box * 0.5 + 12
        fw_drawn = draw_math(canvas, f_expr, rx + rw * 0.5, f_base_y, sz=40, c=theme.ink, bold=True, align=0.5, maxw=rw - 104, a=1.0)
        if ia > 0.02 and fw_drawn > 10:
            # Clean Apple Pencil underline strictly below formula baseline/subscripts + subtle multiply highlight!
            fx0 = rx + rw * 0.5 - fw_drawn * 0.5
            fx1 = rx + rw * 0.5 + fw_drawn * 0.5
            draw_skia_multiply_highlight(
                canvas,
                (fx0 - 10, f_base_y - 36, fw_drawn + 20, 46),
                sweep_frac=swf,
                alpha=ia * 0.72,
                is_light_card=True,
                theme=theme,
            )
            draw_skia_apple_pencil_underline(
                canvas,
                fx0,
                fx1,
                min(py_box + ph_box - 6, f_base_y + 18),
                sweep_frac=swf,
                alpha=ia,
                color_hex=theme.primary,
                seed=500 + i,
            )
        pop_end(canvas, ai)

    if visible_count >= 2 and vis["outer_alpha"] > 0.01:
        vis_steps: list[tuple[float, float, float, float, float]] = []
        vis_sw: list[float] = []
        vis_ss: list[float] = []
        i_ws = vis.get("item_weights", [])
        for i, r in enumerate(step_rects):
            rs = float(items_sched[i]["reveal_start_s"]) if i < len(items_sched) else (0.30 + i * 0.6)
            ai_s = intro(t, rs, 0.34)
            if ai_s > 0.01:
                vis_steps.append((r[0], r[1], r[2], r[3], 22.0))
                vis_sw.append(float(i_ws[i]) if i < len(i_ws) else 0.0)
                vis_ss.append(clamp((ai_s - 0.90) / 0.10))
        draw_skia_card_spotlights(
            canvas,
            vis_steps,
            vis_sw,
            outer_alpha=vis["outer_alpha"],
            dim_strength=0.28,
            card_scales=vis_ss,
        )

    takeaway = spec.get("takeaway", "")
    if takeaway:
        last_rs = float(items_sched[-1]["reveal_start_s"]) if items_sched else 0.5
        at = intro(t, max(0.5, last_rs - 0.1), 0.45)
        box(canvas, 160, 846, 1600, 68, 34, theme.dark_card, 0.90 * at)
        box(canvas, 160, 846, 1600, 68, 34, theme.accent, 0.55 * at, 1.8)
        box(canvas, 188, 862, 6, 36, 3, theme.accent, at)
        draw_math(canvas, takeaway, 968, 891, sz=28, c=theme.white, bold=True, align=0.5, maxw=1510, a=at)


# ---------------------------------------------------------------------------
# Template 6: comparison_matrix (Sequential column spotlight + metric underline + row multiply)
# ---------------------------------------------------------------------------


def render_comparison_matrix_sync(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
    sync_sched: dict[str, Any],
) -> None:
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    cols = spec.get("columns", [])[:4]
    items_sched = sync_sched.get("items", [])
    vis = compute_active_item_visual_state(
        items_sched, t, float(sync_sched.get("release_start_s", dur - 0.6)), float(sync_sched.get("release_dur_s", 0.6))
    )

    n = max(1, len(cols))
    gap = 26.0
    total_w = 1728.0
    cw = (total_w - gap * (n - 1)) / n
    cy, ch = 268.0, 560.0
    col_rects: list[tuple[float, float, float, float]] = []
    visible_count = 0

    for i, col in enumerate(cols):
        cx = 96.0 + i * (cw + gap)
        col_rects.append((cx, cy, cw, ch))
        rs = float(items_sched[i]["reveal_start_s"]) if i < len(items_sched) else (0.25 + i * 0.45)
        ai = intro(t, rs, 0.34)
        if ai <= 0.01:
            continue
        visible_count += 1
        ia, swf = vis["inner_states"][i] if i < len(vis["inner_states"]) else (0.0, 0.0)
        is_act = ia > 0.05
        light_card = not theme.prefer_dark_cards
        fg = theme.ink if light_card else theme.white
        fg_sub = theme.ink_sub if light_card else theme.ice

        pop_begin(canvas, cx + cw * 0.5, cy + ch * 0.5, ai, 0, 22)
        panel(canvas, cx, cy, cw, ch, theme, r=24, light=light_card, active=is_act, a=1.0)
        box(canvas, cx + 20, cy + 20, cw - 40, 66, 16, theme.amber if is_act else theme.primary, 1.0)
        draw_math(canvas, col.get("title", ""), cx + cw * 0.5, cy + 63, sz=30, c=theme.white, bold=True, align=0.5, maxw=cw - 64, a=1.0)

        metric = col.get("metric", "")
        y_cur = cy + 124
        if metric:
            mw_d = draw_math(canvas, metric, cx + cw * 0.5, y_cur + 14, sz=36, c=theme.amber if is_act else theme.primary if light_card else theme.accent, bold=True, align=0.5, maxw=cw - 48, a=1.0)
            if ia > 0.02:
                draw_skia_apple_pencil_underline(canvas, cx + cw * 0.5 - mw_d * 0.5, cx + cw * 0.5 + mw_d * 0.5, y_cur + 26, sweep_frac=swf, alpha=ia, color_hex=theme.primary if light_card else theme.highlight, seed=600 + i)
            y_cur += 54
            line(canvas, cx + 28, y_cur - 12, cx + cw - 28, y_cur - 12, fg_sub, 0.25, 1.5)

        items = col.get("items", [])[:5]
        for j, it in enumerate(items):
            iy = y_cur + j * 66
            if iy + 40 > cy + ch - 20:
                break
            dot(canvas, cx + 36, iy + 14, 5.0, theme.amber if is_act else theme.accent, 1.0)
            if is_act and j == 0 and ia > 0.02:
                draw_skia_multiply_highlight(canvas, (cx + 48, iy - 4, cw - 70, 36), sweep_frac=swf, alpha=ia, is_light_card=light_card, theme=theme)
            draw_wrapped_math(canvas, it, cx + 54, iy + 22, cw - 78, sz=23, c=fg if j == 0 else fg_sub, bold=(j == 0), a=1.0, max_lines=2)
        pop_end(canvas, ai)

    if visible_count >= 2 and vis["outer_alpha"] > 0.01:
        vis_cols: list[tuple[float, float, float, float, float]] = []
        vis_cw: list[float] = []
        vis_cs: list[float] = []
        i_ws = vis.get("item_weights", [])
        for i, r in enumerate(col_rects):
            rs = float(items_sched[i]["reveal_start_s"]) if i < len(items_sched) else (0.25 + i * 0.45)
            ai_col = intro(t, rs, 0.34)
            if ai_col > 0.01:
                vis_cols.append((r[0], r[1], r[2], r[3], 24.0))
                vis_cw.append(float(i_ws[i]) if i < len(i_ws) else 0.0)
                vis_cs.append(clamp((ai_col - 0.90) / 0.10))
        draw_skia_card_spotlights(
            canvas,
            vis_cols,
            vis_cw,
            outer_alpha=vis["outer_alpha"],
            dim_strength=0.28,
            card_scales=vis_cs,
        )

    takeaway = spec.get("takeaway", "")
    if takeaway:
        last_rs = float(items_sched[-1]["reveal_start_s"]) if items_sched else 0.5
        at = intro(t, max(0.5, last_rs - 0.1), 0.45)
        box(canvas, 160, 852, 1600, 64, 32, theme.dark_card, 0.90 * at)
        box(canvas, 160, 852, 1600, 64, 32, theme.accent, 0.55 * at, 1.6)
        draw_math(canvas, takeaway, 960, 894, sz=27, c=theme.white, bold=True, align=0.5, maxw=1520, a=at)


# ---------------------------------------------------------------------------
# Template 7: figure_focus (ABSOLUTE ZERO CROPPING + Sequential Module Light-Up + Synced Callout Spotlight!)
# ---------------------------------------------------------------------------


def render_figure_focus_sync(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
    sync_sched: dict[str, Any],
    *,
    course_slug: str = "",
) -> None:
    """Zero-cropping figure focus:
    - Left high-res scientific figure stays strictly at zoom=1.0 (ZERO cropping of axes/captions/panels!).
    - Replaces clunky yellow corner brackets with smooth ink-verified `figure_module_lightup` (gently dimming
      non-active diagram panels by ~32% while keeping the spoken module at 100% original brightness + whisper
      2px rim glow) OR crisp Apple Pencil `hairline_frame` on undivided single photos.
    - Right callout cards reveal & spotlight in 1:1 sync with the active module, with Apple Pencil underline!
    """
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    callouts = spec.get("callouts", [])[:3]
    items_sched = sync_sched.get("items", [])
    vis = compute_active_item_visual_state(
        items_sched, t, float(sync_sched.get("release_start_s", dur - 0.6)), float(sync_sched.get("release_dur_s", 0.6))
    )

    a_fig = intro(t, 0.05, 0.36)
    fx, fy, fw, fh = 96.0, 262.0, 1110.0, 636.0
    panel(canvas, fx, fy, fw, fh, theme, r=24, light=False, active=True, a=a_fig)

    fig_key = spec.get("figure_asset", "slide_png")
    img_path = assets.get(fig_key) or assets.get("slide_png", "")
    img = load_skia_image(img_path)

    img_rect = (fx + 18, fy + 18, fw - 36, fh - 36)
    if img is not None:
        # STRICT ZERO CROPPING (`zoom=1.0` ALWAYS!)
        img_rect = draw_image_fit(
            canvas,
            img,
            fx + 18,
            fy + 18,
            fw - 36,
            fh - 36,
            r=16,
            zoom=1.0,
            focus_xy=(0.5, 0.5),
            a=a_fig,
            bg_fill=spec.get("figure_bg", "#050a18"),
        )

        # Resolve ink-verified module boxes inside `img_rect`
        mod_norms = resolve_figure_focus_modules(
            img_path,
            callouts,
            course_slug=course_slug,
            page=int(spec.get("page", 0)),
            figure_asset=fig_key,
        )
        rx0, ry0, rw0, rh0 = img_rect
        mod_px_rects: list[tuple[float, float, float, float] | None] = []
        for mn in mod_norms:
            if mn is None:
                mod_px_rects.append(None)
            else:
                mx0 = rx0 + mn[0] * rw0
                my0 = ry0 + mn[1] * rh0
                mw0 = (mn[2] - mn[0]) * rw0
                mh0 = (mn[3] - mn[1]) * rh0
                mod_px_rects.append((mx0, my0, mw0, mh0))

        # Apply Outer 2: Smooth Lamp-Crossfade Figure Module Light-Up (or crisp Apple Pencil hairline on undivided figure!)
        if vis["outer_alpha"] > 0.01 and mod_px_rects:
            p_i = vis["primary_idx"]
            s_i = vis["secondary_idx"]
            u_m = vis["morph_u"]
            r_p = mod_px_rects[p_i] if (0 <= p_i < len(mod_px_rects)) else None
            r_s = mod_px_rects[s_i] if (0 <= s_i < len(mod_px_rects)) else None

            if r_p is not None or r_s is not None:
                draw_skia_figure_module_crossfade(
                    canvas,
                    (fx + 18, fy + 18, fw - 36, fh - 36),
                    r_p,
                    r_s,
                    u_m,
                    dim_alpha=0.30 * vis["outer_alpha"],
                    stage_corner_r=16.0,
                    rim_color=theme.accent,
                    rim_alpha=0.46 * vis["outer_alpha"],
                )
            else:
                # Undivided single figure -> hold hairline frame smoothly on `vis["outer_alpha"]` so it NEVER blinks off between cards!
                first_cs = float(items_sched[0]["cue_start_s"]) if items_sched and float(items_sched[0].get("cue_start_s", -1)) >= 0 else 0.4
                sw_full = clamp((t - first_cs) / 0.32)
                if vis["outer_alpha"] > 0.02 and sw_full > 0.01:
                    draw_skia_apple_pencil_hairline_frame(
                        canvas,
                        img_rect,
                        sweep_frac=sw_full,
                        alpha=vis["outer_alpha"] * 0.85,
                        color_hex=theme.highlight,
                        pad_px=4.0,
                        seed=700 + int(spec.get("page", 0)),
                    )

    # Right callout explanation stack (sub-beat synced progressive reveal + outer spotlight + Apple Pencil underline)
    rx, rw = 1236.0, 588.0
    n = max(1, len(callouts))
    gap = 20.0
    ch = (636.0 - gap * (n - 1)) / n
    light_card = not theme.prefer_dark_cards
    fg = theme.ink if light_card else theme.white
    fg_sub = theme.ink_sub if light_card else theme.ice

    co_rects: list[tuple[float, float, float, float]] = []
    visible_co = 0
    for i, co_item in enumerate(callouts):
        cy = 262.0 + i * (ch + gap)
        co_rects.append((rx, cy, rw, ch))
        rs = float(items_sched[i]["reveal_start_s"]) if i < len(items_sched) else (0.25 + i * 0.5)
        ai = intro(t, rs, 0.34)
        if ai <= 0.01:
            continue
        visible_co += 1
        ia, swf = vis["inner_states"][i] if i < len(vis["inner_states"]) else (0.0, 0.0)
        is_act = ia > 0.05
        pop_begin(canvas, rx + rw * 0.5, cy + ch * 0.5, ai, 26, 0)
        panel(canvas, rx, cy, rw, ch, theme, r=20, light=light_card, active=is_act, a=1.0)
        badge_txt = co_item.get("badge", f"焦点 {i + 1}")
        _, bw_txt = layout_runs(badge_txt, 19, True, "PingFang SC", False)
        pill_w = max(124.0, bw_txt + 36.0)
        box(canvas, rx + 20, cy + 20, pill_w, 32, 16, theme.amber if is_act else theme.primary, 1.0)
        draw_text(canvas, badge_txt, rx + 20 + pill_w * 0.5, cy + 43, 19, theme.white, True, align=0.5, a=1.0)
        co_title = co_item.get("title", "")
        tw_d = draw_math(canvas, co_title, rx + 20, cy + 90, sz=29, c=fg, bold=True, maxw=rw - 40, a=1.0)
        if ia > 0.02:
            draw_skia_multiply_highlight(
                canvas,
                (rx + 16, cy + 62, min(rw - 32, tw_d + 10), 36),
                sweep_frac=swf,
                alpha=ia,
                is_light_card=light_card,
                theme=theme,
            )
            draw_skia_apple_pencil_underline(
                canvas,
                rx + 20,
                rx + 20 + min(rw - 40, tw_d),
                cy + (104 if ("_" in co_title or any(c in co_title for c in "gypqj")) else 100),
                sweep_frac=swf,
                alpha=ia,
                color_hex=theme.primary if light_card else theme.highlight,
                seed=750 + i,
            )
        draw_wrapped_math(canvas, co_item.get("desc", ""), rx + 20, cy + 134, rw - 40, sz=23, c=fg_sub, a=1.0, max_lines=3 if n <= 2 else 2)
        pop_end(canvas, ai)

    if visible_co >= 2 and vis["outer_alpha"] > 0.01:
        vis_co: list[tuple[float, float, float, float, float]] = []
        vis_co_w: list[float] = []
        vis_co_s: list[float] = []
        i_ws = vis.get("item_weights", [])
        for i, r in enumerate(co_rects):
            rs = float(items_sched[i]["reveal_start_s"]) if i < len(items_sched) else (0.25 + i * 0.5)
            ai_co = intro(t, rs, 0.34)
            if ai_co > 0.01:
                vis_co.append((r[0], r[1], r[2], r[3], 20.0))
                vis_co_w.append(float(i_ws[i]) if i < len(i_ws) else 0.0)
                vis_co_s.append(clamp((ai_co - 0.90) / 0.10))
        draw_skia_card_spotlights(
            canvas,
            vis_co,
            vis_co_w,
            outer_alpha=vis["outer_alpha"],
            dim_strength=0.28,
            card_scales=vis_co_s,
        )


SYNC_TEMPLATE_DISPATCH = {
    "hero_cover": render_hero_cover_sync,
    "concept_cards": render_concept_cards_sync,
    "dual_mapping": render_dual_mapping_sync,
    "flow_pipeline": render_flow_pipeline_sync,
    "formula_derivation": render_formula_derivation_sync,
    "comparison_matrix": render_comparison_matrix_sync,
    "figure_focus": render_figure_focus_sync,
}
