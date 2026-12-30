#!/usr/bin/env python3
"""Universal 6-Template Data-Driven Dynamic PPT Answer Board Engine (1080p24 Skia + 5+1 Visual Cues).

Zero per-question hardcoding: any course and any discipline question renders from a declarative JSON
`board_spec`, automatically inheriting the course discipline Theme and binding native Skia 5+1 Visual
Cues (card spotlight dimming, multiply highlighter sweep, Apple Pencil underline, hairline perimeter
frame, and 0.60s breathing release) to narration beat timings.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import skia as sk

from skia_primitives import (
    arrow,
    box,
    clamp,
    dot,
    draw_en,
    draw_image_fit,
    draw_math,
    draw_text,
    draw_wrapped_math,
    ease_out_cubic,
    glow,
    grad_paint,
    intro,
    line,
    load_skia_image,
    mix,
    paint,
    panel,
    polygon,
    smooth,
    traveling_pulse,
)
from skia_visual_cues import (
    draw_skia_apple_pencil_hairline_frame,
    draw_skia_apple_pencil_underline,
    draw_skia_card_spotlights,
    draw_skia_figure_module_crossfade,
    draw_skia_multiply_highlight,
)
from themes import Theme

TONE_PALETTE: dict[str, tuple[str, str, str]] = {
    # tone -> (border_accent, soft_bg, text_light)
    "danger": ("#F87171", "#EF4444", "#FECACA"),
    "warn": ("#FBBF24", "#F59E0B", "#FEF08A"),
    "ok": ("#34D399", "#10B981", "#A7F3D0"),
    "accent": ("#38BDF8", "#0284C7", "#BAE6FD"),
    "violet": ("#A78BFA", "#7C3AED", "#DDD6FE"),
    "gold": ("#FACC15", "#CA8A04", "#FEF08A"),
}


def _tone_colors(tone: str | None, theme: Theme) -> tuple[str, str, str]:
    if tone and tone in TONE_PALETTE:
        return TONE_PALETTE[tone]
    return (theme.accent, theme.ribbon_main, theme.ice)


def draw_qa_board_header(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float) -> None:
    """Crisp pinned student question context bar + answer headline strictly inside left 1268px dual-column stage."""
    a = intro(t, 0.0, 0.32)
    student = ep["student"]
    acc = student["accent"]
    box(canvas, 44, 108, 1268, 48, 14, "#07152B", 0.92 * a)
    box(canvas, 44, 108, 1268, 48, 14, acc, 0.60 * a, 1.6)
    box(canvas, 56, 117, 134, 30, 15, acc, 0.22 * a)
    draw_text(canvas, f"{student['name']} · 提问", 123, 138, 16.0, acc, True, align=0.5, a=a)
    draw_text(canvas, ep["question_text"], 204, 139, 19.0, theme.ice, False, align=0.0, a=0.96 * a, maxw=934)
    # Live studio teaching indicator pinned cleanly inside top-right corner of question bar (never near teacher!)
    box(canvas, 1146, 117, 156, 30, 15, "#10B981", 0.22 * a)
    box(canvas, 1146, 117, 156, 30, 15, "#34D399", 0.72 * a, 1.2)
    dot(canvas, 1164, 132, 4.8, "#34D399", (0.55 + 0.45 * math.sin(t * 6.0)) * a)
    draw_text(canvas, "实时动态讲解", 1232, 138, 15.5, "#A7F3D0", True, align=0.5, a=a)
    draw_math(canvas, ep["topic_title"], 44, 202, sz=32.0, c=theme.white, bold=True, align=0.0, a=a, maxw=1268)


def compute_5plus1_weights(
    t: float,
    beat_times: list[tuple[float, float]],
    dur: float,
) -> tuple[list[float], float, int, float]:
    """Stage 1 reveal -> Stage 2 active beat focus -> Stage 3 0.60s smooth breathing release."""
    rel_start = max(0.5, dur - 0.62)
    release_u = clamp((t - rel_start) / 0.56)
    outer_alpha = 1.0 - smooth(release_u)

    active_idx = -1
    cue_prog = 0.0
    for bi, (bs, be) in enumerate(beat_times):
        if bs <= t <= be + 0.16:
            active_idx = bi
            cue_prog = clamp((t - (bs + 0.22)) / 0.34)
            break

    w0 = 1.0 if active_idx in (0, -1) else 0.0
    w1 = 1.0 if active_idx in (1, -1) else 0.0
    if active_idx == -1:
        outer_alpha = 0.0
    return [w0, w1], outer_alpha, active_idx, cue_prog


def _apply_dual_card_5plus1(
    canvas: sk.Canvas,
    theme: Theme,
    l_rect: tuple[float, float, float, float],
    r_rect: tuple[float, float, float, float],
    l_cue: tuple[float, float, float, float],
    r_cue: tuple[float, float, float, float],
    weights: list[float],
    outer_alpha: float,
    act_idx: int,
    cue_prog: float,
    a_left: float,
    a_right: float,
    l_col: str,
    r_col: str,
) -> None:
    if outer_alpha <= 0.01 or act_idx not in (0, 1):
        return
    lx, ly, lw, lh = l_rect
    rx, ry, rw, rh = r_rect
    draw_skia_card_spotlights(
        canvas,
        [(lx, ly, lw, lh, 22.0), (rx, ry, rw, rh, 22.0)],
        weights,
        outer_alpha=outer_alpha,
        dim_strength=0.30,
        card_scales=[a_left, a_right],
    )
    act_cue = l_cue if act_idx == 0 else r_cue
    act_card = l_rect if act_idx == 0 else r_rect
    cue_col = l_col if act_idx == 0 else r_col
    draw_skia_multiply_highlight(
        canvas,
        act_cue,
        sweep_frac=cue_prog,
        alpha=outer_alpha * 0.90,
        is_light_card=False,
        theme=theme,
    )
    draw_skia_apple_pencil_underline(
        canvas,
        act_cue[0] + 22,
        act_cue[0] + act_cue[2] - 22,
        act_cue[1] + act_cue[3] - 4,
        sweep_frac=cue_prog,
        alpha=outer_alpha * 0.95,
        color_hex=cue_col,
        seed=act_idx + 5,
    )
    draw_skia_apple_pencil_hairline_frame(
        canvas,
        act_card,
        sweep_frac=clamp(cue_prog * 1.15),
        alpha=outer_alpha * 0.86,
        color_hex=cue_col,
        pad_px=6.0,
        seed=act_idx + 11,
    )


def _draw_card_base(
    canvas: sk.Canvas,
    rect: tuple[float, float, float, float],
    theme: Theme,
    border_col: str,
    active: bool,
    a: float,
) -> None:
    x, y, w, h = rect
    panel(canvas, x, y, w, h, theme, r=22.0, light=False, active=active, a=a)
    box(canvas, x, y, w, h, 22.0, border_col, (0.85 if active else 0.34) * a, 2.4)


def _draw_card_badge(
    canvas: sk.Canvas,
    x: float,
    y: float,
    text: str,
    border_col: str,
    bg_col: str,
    txt_col: str,
    a: float,
) -> None:
    bw = max(210.0, min(420.0, 44.0 + len(text) * 18.5))
    box(canvas, x, y, bw, 36, 18, bg_col, 0.22 * a)
    box(canvas, x, y, bw, 36, 18, border_col, 0.55 * a, 1.3)
    draw_text(canvas, text, x + bw * 0.5, y + 25, 19.0, txt_col, True, align=0.5, a=a, maxw=bw - 24)


def _draw_cue_bar(
    canvas: sk.Canvas,
    rect: tuple[float, float, float, float],
    text: str,
    border_col: str,
    txt_col: str,
    a: float,
) -> None:
    x, y, w, h = rect
    box(canvas, x, y, w, h, 12, border_col, 0.16 * a)
    draw_math(canvas, text, x + w * 0.5, y + 32, sz=22.5, c=txt_col, bold=True, align=0.5, a=a, maxw=w - 28)


# ---------------------------------------------------------------------------
# Template 1: compare_live_sim (Dual Live Misconception vs Truth / Simulation)
# ---------------------------------------------------------------------------

def _render_compare_live_sim(
    canvas: sk.Canvas,
    theme: Theme,
    ep: dict[str, Any],
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
) -> None:
    b0_s, b0_e = beat_times[0]
    b1_s, b1_e = beat_times[1] if len(beat_times) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.35)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.35)

    L_RECT = (44.0, 222.0, 622.0, 676.0)
    R_RECT = (690.0, 222.0, 622.0, 676.0)
    l_cue = (L_RECT[0] + 24, L_RECT[1] + L_RECT[3] - 68, L_RECT[2] - 48, 46)
    r_cue = (R_RECT[0] + 24, R_RECT[1] + R_RECT[3] - 68, R_RECT[2] - 48, 46)
    weights, outer_a, act_i, cue_p = compute_5plus1_weights(t, beat_times, dur)

    l_spec = spec.get("left", {})
    r_spec = spec.get("right", {})
    lc_b, lc_bg, lc_t = _tone_colors(l_spec.get("tone", "danger"), theme)
    rc_b, rc_bg, rc_t = _tone_colors(r_spec.get("tone", "ok"), theme)

    for side_idx, (c_spec, rect, cue_r, bc, bgc, tc, aa, bs, be) in enumerate([
        (l_spec, L_RECT, l_cue, lc_b, lc_bg, lc_t, a_l, b0_s, b0_e),
        (r_spec, R_RECT, r_cue, rc_b, rc_bg, rc_t, a_r, b1_s, b1_e),
    ]):
        if aa <= 0.01:
            continue
        x, y, w, h = rect
        _draw_card_base(canvas, rect, theme, bc, active=(act_i == side_idx), a=aa)
        _draw_card_badge(canvas, x + 28, y + 24, c_spec.get("badge", ""), bc, bgc, tc, aa)
        cur_y = y + 84.0

        # Optional code / formula strip
        code_lines = c_spec.get("code_lines") or []
        if code_lines:
            ch = 30.0 * len(code_lines) + 26.0
            box(canvas, x + 32, cur_y, w - 64, ch, 14, "#051020", 0.92 * aa)
            box(canvas, x + 32, cur_y, w - 64, ch, 14, bc, 0.35 * aa, 1.2)
            for ci, cl in enumerate(code_lines[:4]):
                draw_math(canvas, cl, x + 52, cur_y + 34 + ci * 30, sz=21.0, c=tc if ci == 0 else "#E2E8F0", bold=(ci == 0), a=aa, maxw=w - 104)
            cur_y += ch + 22.0

        # Optional animated 3-node cycle
        nodes = c_spec.get("nodes") or []
        if nodes:
            n_cnt = min(3, len(nodes))
            cycle_u = ((t - bs) * 0.95) % float(n_cnt)
            act_n = int(cycle_u) % n_cnt
            nw = 176.0
            gap = (w - 56 - n_cnt * nw) / max(1, n_cnt - 1) if n_cnt > 1 else 0.0
            ny = cur_y + 56.0
            for ni, nd in enumerate(nodes[:3]):
                nx = x + 28 + ni * (nw + gap) + nw * 0.5
                is_c = (ni == act_n)
                box(canvas, nx - nw * 0.5, ny - 48, nw, 96, 15, "#061A2C", 0.95 * aa)
                box(canvas, nx - nw * 0.5, ny - 48, nw, 96, 15, bc if is_c else theme.ice, (0.95 if is_c else 0.28) * aa, 2.4 if is_c else 1.4)
                if is_c:
                    glow(canvas, nx, ny, 64, bc, 0.22 * aa)
                draw_math(canvas, nd.get("title", ""), nx, ny - 6, sz=19.5, c="#FFFFFF", bold=True, align=0.5, a=aa, maxw=nw - 16)
                draw_math(canvas, nd.get("sub", ""), nx, ny + 26, sz=15.5, c=tc if is_c else theme.ice, align=0.5, a=aa, maxw=nw - 16)
                if ni < n_cnt - 1:
                    ax1 = nx + nw * 0.5 + 3
                    ax2 = nx + nw * 0.5 + gap - 3
                    arrow(canvas, ax1, ny, ax2, ny, 1.0, bc, w=2.5, head=10.0, a=aa)
                    if act_n == ni or act_n == ni + 1:
                        traveling_pulse(canvas, ax1, ny, ax2, ny, t, bc, speed=1.1, phase=ni * 0.3, a=aa)
            cur_y += 128.0

        # Optional animated spinning dial + live metric meter
        meter = c_spec.get("meter")
        if meter:
            has_dial = bool(meter.get("dial_label"))
            mx = x + (216.0 if has_dial else 32.0)
            mw = w - (248.0 if has_dial else 64.0)
            if has_dial:
                cx_w, cy_w = x + 118.0, cur_y + 72.0
                dot(canvas, cx_w, cy_w, 54, bgc, 0.15 * aa)
                dot(canvas, cx_w, cy_w, 54, bc, 0.72 * aa, stroke=2.6)
                ang = t * (6.2 if meter.get("jitter") else 2.2)
                for k in range(3):
                    aa_k = ang + k * (2.0 * math.pi / 3.0)
                    dot(canvas, cx_w + 42 * math.cos(aa_k), cy_w + 42 * math.sin(aa_k), 6.5, bc, aa)
                draw_text(canvas, meter["dial_label"], cx_w, cy_w + 6, 17.5, tc, True, align=0.5, a=aa, maxw=96)
            draw_text(canvas, meter.get("label", ""), mx, cur_y + 34, 21.0, theme.ice, True, align=0.0, a=aa)
            box(canvas, mx, cur_y + 52, mw, 44, 12, "#0B1930", aa)
            base_frac = clamp(float(meter.get("value_pct", 50.0)) / 100.0, 0.04, 1.0)
            if meter.get("jitter"):
                frac = clamp(base_frac - 0.03 + 0.05 * abs(math.sin(t * 9.5)), 0.05, 1.0)
            else:
                prog_m = smooth(clamp((t - bs) / max(1.2, (be - bs) * 0.70)))
                frac = clamp(base_frac * prog_m + 0.025 * math.sin(t * 4.0), 0.04, 1.0)
            box(canvas, mx, cur_y + 52, mw * frac, 44, 12, bgc, 0.92 * aa)
            draw_text(canvas, meter.get("status_text", ""), mx + mw * 0.5, cur_y + 82, 20.5, "#FFFFFF", True, align=0.5, a=aa, maxw=mw - 20)
            if meter.get("caption"):
                draw_math(canvas, meter["caption"], mx, cur_y + 126, sz=19.5, c=tc, bold=False, align=0.0, a=aa, maxw=mw)
            cur_y += 156.0

        # Bullet rows (progressive reveal across beat)
        bullets = c_spec.get("bullets") or []
        b_dur = max(1.0, be - bs)
        for bi, bl in enumerate(bullets[:3]):
            a_b = aa * intro(t, bs + bi * (b_dur * 0.24), 0.35)
            if a_b <= 0.02:
                continue
            by_i = cur_y + bi * 56.0
            if by_i + 44 > cue_r[1] - 10:
                break
            box(canvas, x + 36, by_i, w - 72, 46, 10, "#081A32", 0.85 * a_b)
            box(canvas, x + 36, by_i, 6, 46, 3, bc, 0.92 * a_b)
            draw_math(canvas, bl, x + 56, by_i + 30, sz=20.0, c="#F1F5F9", bold=False, align=0.0, a=a_b, maxw=w - 106)

        hi_txt = ep["answer_beats"][min(side_idx, len(ep["answer_beats"]) - 1)]["highlight_text"]
        _draw_cue_bar(canvas, cue_r, hi_txt, bc, tc, aa)

    _apply_dual_card_5plus1(canvas, theme, L_RECT, R_RECT, l_cue, r_cue, weights, outer_a, act_i, cue_p, a_l, a_r, lc_b, rc_b)


# ---------------------------------------------------------------------------
# Template 2: formula_step_derivation (Stepwise Math/Logic + Worked Example)
# ---------------------------------------------------------------------------

def _render_formula_step_derivation(
    canvas: sk.Canvas,
    theme: Theme,
    ep: dict[str, Any],
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
) -> None:
    b0_s, b0_e = beat_times[0]
    b1_s, b1_e = beat_times[1] if len(beat_times) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.35)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.35)

    L_RECT = (44.0, 222.0, 622.0, 676.0)
    R_RECT = (690.0, 222.0, 622.0, 676.0)
    l_cue = (L_RECT[0] + 24, L_RECT[1] + L_RECT[3] - 68, L_RECT[2] - 48, 46)
    r_cue = (R_RECT[0] + 24, R_RECT[1] + R_RECT[3] - 68, R_RECT[2] - 48, 46)
    weights, outer_a, act_i, cue_p = compute_5plus1_weights(t, beat_times, dur)

    lc_b, lc_bg, lc_t = _tone_colors(spec.get("left_tone", "accent"), theme)
    rc_b, rc_bg, rc_t = _tone_colors(spec.get("right_tone", "ok"), theme)

    # Left: Progressive step-by-step equations
    if a_l > 0.01:
        lx, ly, lw, lh = L_RECT
        _draw_card_base(canvas, L_RECT, theme, lc_b, active=(act_i == 0), a=a_l)
        _draw_card_badge(canvas, lx + 28, ly + 24, spec.get("left_badge", "原理推导"), lc_b, lc_bg, lc_t, a_l)
        steps = spec.get("formula_steps", [])[:4]
        b0_dur = max(1.0, b0_e - b0_s)
        step_h = 104.0 if len(steps) <= 3 else 88.0
        for si, st in enumerate(steps):
            st_t0 = b0_s + si * (b0_dur / max(1, len(steps)) * 0.72)
            sa = a_l * intro(t, st_t0, 0.35)
            if sa <= 0.02:
                continue
            sy = ly + 86.0 + si * (step_h + 16.0)
            is_hi = (act_i == 0) and (int(((t - b0_s) / max(0.8, b0_dur)) * len(steps)) == si)
            box(canvas, lx + 32, sy, lw - 64, step_h, 14, "#061529", 0.94 * sa)
            box(canvas, lx + 32, sy, lw - 64, step_h, 14, lc_b if is_hi else theme.ice, (0.90 if is_hi else 0.24) * sa, 2.2 if is_hi else 1.2)
            if is_hi:
                glow(canvas, lx + 64, sy + step_h * 0.5, 42, lc_b, 0.25 * sa)
            dot(canvas, lx + 64, sy + step_h * 0.5, 18, lc_bg, 0.85 * sa)
            draw_text(canvas, f"{si + 1}", lx + 64, sy + step_h * 0.5 + 7, 19.0, "#FFFFFF", True, align=0.5, a=sa)
            draw_text(canvas, st.get("label", ""), lx + 98, sy + 28, 17.5, lc_t, True, align=0.0, a=sa, maxw=lw - 148)
            draw_math(canvas, st.get("expr", ""), lx + 98, sy + 64, sz=24.5, c="#FFFFFF", bold=True, align=0.0, a=sa, maxw=lw - 148)
            if st.get("note") and step_h >= 96:
                draw_text(canvas, st["note"], lx + 98, sy + 92, 16.5, theme.ice, False, align=0.0, a=0.88 * sa, maxw=lw - 148)
            if si < len(steps) - 1:
                arrow(canvas, lx + 64, sy + step_h + 2, lx + 64, sy + step_h + 14, 1.0, lc_b, w=2.2, head=7.0, a=sa)
        _draw_cue_bar(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], lc_b, lc_t, a_l)

    # Right: Worked numeric / symbolic verification rows
    if a_r > 0.01:
        rx, ry, rw, rh = R_RECT
        _draw_card_base(canvas, R_RECT, theme, rc_b, active=(act_i == 1), a=a_r)
        _draw_card_badge(canvas, rx + 28, ry + 24, spec.get("right_badge", "代入演算验证"), rc_b, rc_bg, rc_t, a_r)
        if spec.get("worked_title"):
            draw_math(canvas, spec["worked_title"], rx + 36, ry + 96, sz=23.5, c="#FFFFFF", bold=True, align=0.0, a=a_r, maxw=rw - 72)
        rows = spec.get("example_rows", [])[:4]
        b1_dur = max(1.0, b1_e - b1_s)
        row_h = 84.0 if len(rows) <= 3 else 70.0
        start_ry = ry + 118.0
        for ri, row in enumerate(rows):
            rt0 = b1_s + ri * (b1_dur / max(1, len(rows)) * 0.72)
            ra = a_r * intro(t, rt0, 0.35)
            if ra <= 0.02:
                continue
            r_y = start_ry + ri * (row_h + 14.0)
            rc_row = row.get("color", rc_b)
            # Left input box -> animated arrow -> right result box (native 656px dual-column width)
            box(canvas, rx + 22, r_y, 218, row_h, 12, "#07172C", 0.94 * ra)
            box(canvas, rx + 22, r_y, 218, row_h, 12, theme.ice, 0.25 * ra, 1.2)
            draw_math(canvas, row.get("lhs", ""), rx + 131, r_y + row_h * 0.5 + 7, sz=18.5, c="#F8FAFC", bold=True, align=0.5, a=ra, maxw=202)

            arrow(canvas, rx + 248, r_y + row_h * 0.5, rx + 336, r_y + row_h * 0.5, 1.0, rc_row, w=2.5, head=10.0, a=ra)
            traveling_pulse(canvas, rx + 248, r_y + row_h * 0.5, rx + 336, r_y + row_h * 0.5, t, rc_row, speed=0.85, phase=ri * 0.25, a=ra)
            if row.get("arrow_txt"):
                draw_text(canvas, row["arrow_txt"], rx + 292, r_y + row_h * 0.5 - 12, 13.0, rc_t, True, align=0.5, a=ra, maxw=88)

            box(canvas, rx + 344, r_y, 256, row_h, 12, "#0A2434", 0.94 * ra)
            box(canvas, rx + 344, r_y, 256, row_h, 12, rc_row, 0.78 * ra, 1.8)
            draw_math(canvas, row.get("rhs", ""), rx + 472, r_y + row_h * 0.5 + 7, sz=19.0, c="#FFFFFF", bold=True, align=0.5, a=ra, maxw=236)

        if spec.get("result_badge"):
            res_a = a_r * intro(t, b1_s + b1_dur * 0.65, 0.35)
            pulse_g = 0.72 + 0.28 * math.sin(t * 5.0)
            box(canvas, rx + 34, r_cue[1] - 74, rw - 68, 56, 14, rc_bg, 0.22 * res_a)
            box(canvas, rx + 34, r_cue[1] - 74, rw - 68, 56, 14, rc_b, 0.85 * pulse_g * res_a, 2.0)
            draw_math(canvas, spec["result_badge"], rx + rw * 0.5, r_cue[1] - 38, sz=23.0, c="#FFFFFF", bold=True, align=0.5, a=res_a, maxw=rw - 96)

        _draw_cue_bar(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], rc_b, rc_t, a_r)

    _apply_dual_card_5plus1(canvas, theme, L_RECT, R_RECT, l_cue, r_cue, weights, outer_a, act_i, cue_p, a_l, a_r, lc_b, rc_b)


# ---------------------------------------------------------------------------
# Template 3: mechanism_flow_pipeline (Live 3-4 Stage Pipeline + Dual Analysis)
# ---------------------------------------------------------------------------

def _render_mechanism_flow_pipeline(
    canvas: sk.Canvas,
    theme: Theme,
    ep: dict[str, Any],
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
) -> None:
    b0_s, b0_e = beat_times[0]
    b1_s, b1_e = beat_times[1] if len(beat_times) > 1 else (b0_e, dur)
    a_top = intro(t, 0.0, 0.38)
    a_l = intro(t, max(0.0, b0_s - 0.04), 0.35)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.35)

    # Top full-width live pipeline rail (native 1340px dual-column width)
    stages = spec.get("stages", [])[:4]
    n_st = max(1, len(stages))
    stage_box = (44.0, 222.0, 1268.0, 206.0)
    if a_top > 0.01:
        panel(canvas, *stage_box, theme, r=20.0, light=False, active=True, a=a_top)
        box(canvas, *stage_box, 20.0, theme.accent, 0.55 * a_top, 1.8)
        nw = min(264.0, (1208.0 - (n_st - 1) * 52.0) / n_st)
        gap = (1208.0 - n_st * nw) / max(1, n_st - 1) if n_st > 1 else 0.0
        cyc = (t * 0.85) % float(n_st)
        act_st = int(cyc) % n_st
        ny = 325.0
        for i, st in enumerate(stages):
            nx = 74.0 + i * (nw + gap) + nw * 0.5
            is_c = (i == act_st)
            sc_b, sc_bg, sc_t = _tone_colors(st.get("tone"), theme)
            box(canvas, nx - nw * 0.5, ny - 66, nw, 132, 16, "#061529", 0.95 * a_top)
            box(canvas, nx - nw * 0.5, ny - 66, nw, 132, 16, sc_b if is_c else theme.ice, (0.95 if is_c else 0.28) * a_top, 2.6 if is_c else 1.4)
            if is_c:
                glow(canvas, nx, ny, 84, sc_b, 0.22 * a_top)
            box(canvas, nx - nw * 0.5 + 12, ny - 54, 44, 24, 12, sc_bg, 0.30 * a_top)
            draw_en(canvas, f"0{i+1}", nx - nw * 0.5 + 34, ny - 36, 14.0, sc_t, a_top, align=0.5)
            draw_math(canvas, st.get("title", ""), nx, ny - 6, sz=20.5, c="#FFFFFF", bold=True, align=0.5, a=a_top, maxw=nw - 22)
            draw_math(canvas, st.get("sub", ""), nx, ny + 30, sz=16.5, c=sc_t if is_c else theme.ice, align=0.5, a=a_top, maxw=nw - 22)
            if i < n_st - 1:
                ax1 = nx + nw * 0.5 + 5
                ax2 = nx + nw * 0.5 + gap - 5
                arrow(canvas, ax1, ny, ax2, ny, 1.0, theme.accent, w=2.8, head=11.0, a=a_top)
                traveling_pulse(canvas, ax1, ny, ax2, ny, t, theme.highlight, speed=0.95, phase=i * 0.28, a=a_top)

    # Bottom dual cards with 5+1 spotlight
    L_RECT = (44.0, 448.0, 622.0, 450.0)
    R_RECT = (690.0, 448.0, 622.0, 450.0)
    l_cue = (L_RECT[0] + 24, L_RECT[1] + L_RECT[3] - 66, L_RECT[2] - 48, 44)
    r_cue = (R_RECT[0] + 24, R_RECT[1] + R_RECT[3] - 66, R_RECT[2] - 48, 44)
    weights, outer_a, act_i, cue_p = compute_5plus1_weights(t, beat_times, dur)

    l_spec = spec.get("left", {})
    r_spec = spec.get("right", {})
    lc_b, lc_bg, lc_t = _tone_colors(l_spec.get("tone", "accent"), theme)
    rc_b, rc_bg, rc_t = _tone_colors(r_spec.get("tone", "ok"), theme)

    for idx, (cs, rect, cue_r, bc, bgc, tc, aa, bs, be) in enumerate([
        (l_spec, L_RECT, l_cue, lc_b, lc_bg, lc_t, a_l, b0_s, b0_e),
        (r_spec, R_RECT, r_cue, rc_b, rc_bg, rc_t, a_r, b1_s, b1_e),
    ]):
        if aa <= 0.01:
            continue
        x, y, w, h = rect
        _draw_card_base(canvas, rect, theme, bc, active=(act_i == idx), a=aa)
        _draw_card_badge(canvas, x + 28, y + 22, cs.get("badge", ""), bc, bgc, tc, aa)
        cur_y = y + 80.0
        if cs.get("formula"):
            box(canvas, x + 32, cur_y, w - 64, 56, 12, "#061529", 0.94 * aa)
            draw_math(canvas, cs["formula"], x + w * 0.5, cur_y + 37, sz=23.5, c=tc, bold=True, align=0.5, a=aa, maxw=w - 92)
            cur_y += 72.0
        bdur = max(1.0, be - bs)
        for bi, bl in enumerate((cs.get("bullets") or [])[:3]):
            ab = aa * intro(t, bs + bi * bdur * 0.25, 0.35)
            if ab <= 0.02 or cur_y + bi * 52 > cue_r[1] - 24:
                continue
            dot(canvas, x + 48, cur_y + bi * 52 + 14, 5.0, bc, ab)
            draw_math(canvas, bl, x + 66, cur_y + bi * 52 + 21, sz=20.5, c="#F1F5F9", align=0.0, a=ab, maxw=w - 102)
        _draw_cue_bar(canvas, cue_r, ep["answer_beats"][min(idx, 1)]["highlight_text"], bc, tc, aa)

    _apply_dual_card_5plus1(canvas, theme, L_RECT, R_RECT, l_cue, r_cue, weights, outer_a, act_i, cue_p, a_l, a_r, lc_b, rc_b)


# ---------------------------------------------------------------------------
# Template 4: plot_and_curve_live (Live Animated 2D Scientific/Math Curves)
# ---------------------------------------------------------------------------

def _eval_curve_points(curve: dict[str, Any], n: int = 96) -> list[tuple[float, float]]:
    """Generate normalized (u in [0..1], v in [0..1]) curve points from parametric math presets or explicit pts."""
    pts = curve.get("points")
    if pts:
        return [(float(p[0]), float(p[1])) for p in pts]
    fn = curve.get("fn", "gaussian_peaks")
    out: list[tuple[float, float]] = []
    for i in range(n):
        u = i / float(n - 1)
        if fn == "cmb_spectrum":
            # Realistic CMB acoustic power spectrum (Sachs-Wolfe plateau + 1st/2nd/3rd acoustic peaks + Silk damping)
            v = (
                0.22 * math.exp(-((u - 0.06) / 0.14) ** 2)
                + 0.78 * math.exp(-((u - 0.34) / 0.085) ** 2)
                + 0.44 * math.exp(-((u - 0.57) / 0.075) ** 2)
                + 0.36 * math.exp(-((u - 0.76) / 0.070) ** 2)
                + 0.12 * math.exp(-((u - 0.90) / 0.065) ** 2)
            ) * (0.95 - 0.15 * u)
        elif fn == "bbn_deuterium":
            # Decreasing D/H vs baryon density eta (steep power law drop)
            v = clamp(0.92 * math.exp(-3.1 * u) + 0.06, 0.05, 0.95)
        elif fn == "bbn_helium":
            # Gently rising He-4 mass fraction Y_p ~ 0.24-0.26
            v = clamp(0.45 + 0.20 * math.log1p(u * 4.5) / math.log(5.5), 0.1, 0.9)
        elif fn == "r_selected_exp":
            # Boom-and-bust exponential surge then crash
            v = clamp(0.08 + 0.84 * math.exp(-((u - 0.52) / 0.18) ** 2) if u > 0.52 else 0.08 + 0.84 * ((u / 0.52) ** 2.6), 0.05, 0.95)
        elif fn == "k_selected_logistic":
            # Smooth S-shaped logistic curve approaching carrying capacity K=0.78
            v = 0.08 + 0.70 / (1.0 + math.exp(-9.5 * (u - 0.42)))
        elif fn == "parabola_loss":
            # Quadratic loss bowl L(w) = (2u-1)^2
            v = 0.12 + 0.78 * ((2.0 * u - 1.0) ** 2)
        elif fn == "sigmoid":
            v = 0.12 + 0.76 / (1.0 + math.exp(-10.0 * (u - 0.5)))
        elif fn == "relu":
            v = 0.14 if u < 0.45 else clamp(0.14 + (u - 0.45) * 1.45, 0.14, 0.92)
        elif fn == "pareto_bars":
            v = clamp(0.88 * math.exp(-2.2 * u) + 0.06, 0.05, 0.95)
        elif fn == "pareto_cum":
            v = clamp(1.0 - 0.75 * math.exp(-3.4 * u), 0.15, 0.96)
        elif fn == "inverse_square":
            v = clamp(0.92 / ((1.0 + 3.2 * u) ** 1.4), 0.05, 0.95)
        else:
            v = 0.5 + 0.35 * math.sin(u * math.pi * 2.0)
        out.append((u, clamp(v, 0.04, 0.96)))
    return out


def _render_plot_and_curve_live(
    canvas: sk.Canvas,
    theme: Theme,
    ep: dict[str, Any],
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
) -> None:
    b0_s, b0_e = beat_times[0]
    b1_s, b1_e = beat_times[1] if len(beat_times) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.35)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.35)

    L_RECT = (44.0, 222.0, 712.0, 676.0)
    R_RECT = (780.0, 222.0, 532.0, 676.0)
    l_cue = (L_RECT[0] + 24, L_RECT[1] + L_RECT[3] - 68, L_RECT[2] - 48, 46)
    r_cue = (R_RECT[0] + 24, R_RECT[1] + R_RECT[3] - 68, R_RECT[2] - 48, 46)
    weights, outer_a, act_i, cue_p = compute_5plus1_weights(t, beat_times, dur)

    lc_b, lc_bg, lc_t = _tone_colors(spec.get("left_tone", "accent"), theme)
    rc_b, rc_bg, rc_t = _tone_colors(spec.get("right_tone", "ok"), theme)

    # Left: Live Animated Scientific Plot
    if a_l > 0.01:
        lx, ly, lw, lh = L_RECT
        _draw_card_base(canvas, L_RECT, theme, lc_b, active=(act_i == 0), a=a_l)
        _draw_card_badge(canvas, lx + 28, ly + 22, spec.get("plot_badge", "动态原理曲线"), lc_b, lc_bg, lc_t, a_l)

        px0, py0, pw, ph = lx + 82.0, ly + 84.0, lw - 116.0, 456.0
        box(canvas, px0, py0, pw, ph, 14, "#051020", 0.94 * a_l)
        # Subtle grid lines
        for gi in range(1, 5):
            gy = py0 + ph * (gi / 5.0)
            gx = px0 + pw * (gi / 5.0)
            line(canvas, px0 + 4, gy, px0 + pw - 4, gy, theme.ice, 0.10 * a_l, 1.0)
            line(canvas, gx, py0 + 4, gx, py0 + ph - 4, theme.ice, 0.10 * a_l, 1.0)
        # Axes
        line(canvas, px0, py0 + ph, px0 + pw, py0 + ph, theme.ice, 0.65 * a_l, 2.2)
        line(canvas, px0, py0, px0, py0 + ph, theme.ice, 0.65 * a_l, 2.2)
        draw_math(canvas, spec.get("x_label", "X"), px0 + pw * 0.5, py0 + ph + 34, sz=18.5, c=theme.ice, align=0.5, a=a_l)
        draw_math(canvas, spec.get("y_label", "Y"), px0 - 14, py0 + 24, sz=18.0, c=theme.ice, align=1.0, a=a_l, maxw=78)

        # Optional reference dashed horizontal line (e.g., carrying capacity K or optimal threshold)
        ref_y = spec.get("ref_line_y")
        if ref_y is not None:
            ry_px = py0 + ph * (1.0 - clamp(float(ref_y)))
            for dx_s in range(0, int(pw), 24):
                line(canvas, px0 + dx_s, ry_px, min(px0 + pw, px0 + dx_s + 13), ry_px, "#FACC15", 0.55 * a_l, 1.8)
            if spec.get("ref_line_label"):
                draw_math(canvas, spec["ref_line_label"], px0 + pw - 10, ry_px - 10, sz=16.5, c="#FDE047", bold=True, align=1.0, a=a_l)

        # Auto-select legend corner (top-left if any annotation occupies top-right, else top-right)
        anns = (spec.get("annotations") or [])[:2]
        tr_busy = any(float(a.get("u", 0.0)) > 0.56 and float(a.get("v", 0.0)) > 0.58 for a in anns)
        leg_x = (px0 + 18.0) if tr_busy else (px0 + pw - 216.0)

        # Progressive draw of curves across Beat 0, plus continuous scanning marker dot through full duration!
        draw_prog = smooth(clamp((t - b0_s) / max(1.8, (b0_e - b0_s) * 0.65)))
        curves = spec.get("curves", [])
        for ci, cv_spec in enumerate(curves[:3]):
            pts = _eval_curve_points(cv_spec)
            col_c = cv_spec.get("color", lc_b if ci == 0 else rc_b)
            n_draw = max(2, int(round(draw_prog * len(pts))))
            path = sk.Path()
            for pi, (u, v) in enumerate(pts[:n_draw]):
                sx = px0 + u * pw
                sy = py0 + (1.0 - v) * ph
                if pi == 0:
                    path.moveTo(sx, sy)
                else:
                    path.lineTo(sx, sy)
            # Outer soft glow + crisp core stroke
            canvas.drawPath(path, paint(col_c, 0.25 * a_l, stroke=8.5))
            canvas.drawPath(path, paint(col_c, 0.96 * a_l, stroke=3.4))

            # Continuous live scanning marker along primary curve (keeps plot visibly alive during Beat 0 & Beat 1!)
            if ci == 0 and n_draw >= 4:
                scan_u = 0.08 + 0.84 * (0.5 - 0.5 * math.cos(t * 0.95))
                m_idx = min(n_draw - 1, int(scan_u * (len(pts) - 1)))
                mu, mv = pts[m_idx]
                mx_p, my_p = px0 + mu * pw, py0 + (1.0 - mv) * ph
                line(canvas, mx_p, my_p, mx_p, py0 + ph, col_c, 0.35 * a_l, 1.5)
                glow(canvas, mx_p, my_p, 24, col_c, 0.45 * a_l)
                dot(canvas, mx_p, my_p, 7.5, "#FFFFFF", a_l)
                dot(canvas, mx_p, my_p, 11.5, col_c, 0.90 * a_l, stroke=2.2)

            # Legend pill at auto-selected clear top corner of plot
            leg_y = py0 + 16.0 + ci * 32.0
            box(canvas, leg_x, leg_y, 200, 26, 13, "#08172E", 0.88 * a_l)
            dot(canvas, leg_x + 16, leg_y + 13, 5.5, col_c, a_l)
            draw_math(canvas, cv_spec.get("name", ""), leg_x + 30, leg_y + 19, sz=15.5, c="#F8FAFC", bold=True, align=0.0, a=a_l, maxw=160)

        # Optional annotated peak/point callouts with automatic vertical collision avoidance
        placed_boxes: list[tuple[float, float, float, float]] = []
        for ann in anns:
            au, av = float(ann["u"]), float(ann["v"])
            if draw_prog >= au * 0.95:
                ax_p, ay_p = px0 + au * pw, py0 + (1.0 - av) * ph
                dot(canvas, ax_p, ay_p, 6.0, "#FACC15", a_l)
                bw, bh = 224.0, 32.0
                bx = min(px0 + pw - bw - 8.0, max(px0 + 10.0, ax_p - bw * 0.5))
                # Prefer above the point; flip below if top-clamped or colliding with an earlier callout box
                by = max(py0 + 10.0, ay_p - 46.0)
                if any(not (bx + bw < px or bx > px + pw_i or by + bh + 6.0 < py or by > py + ph_i + 6.0) for px, py, pw_i, ph_i in placed_boxes):
                    by_alt = min(py0 + ph - bh - 10.0, ay_p + 18.0)
                    if not any(not (bx + bw < px or bx > px + pw_i or by_alt + bh + 6.0 < py or by_alt > py + ph_i + 6.0) for px, py, pw_i, ph_i in placed_boxes):
                        by = by_alt
                    else:
                        by = min(py0 + ph - bh - 10.0, by + 44.0)
                placed_boxes.append((bx, by, bw, bh))
                box(canvas, bx, by, bw, bh, 10, "#0A1E3D", 0.94 * a_l)
                box(canvas, bx, by, bw, bh, 10, "#FACC15", 0.78 * a_l, 1.4)
                draw_math(canvas, ann["label"], bx + bw * 0.5, by + 22.0, sz=15.8, c="#FEF08A", bold=True, align=0.5, a=a_l, maxw=bw - 16.0)

        _draw_cue_bar(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], lc_b, lc_t, a_l)

    # Right: Synchronized Insight Cards
    if a_r > 0.01:
        rx, ry, rw, rh = R_RECT
        _draw_card_base(canvas, R_RECT, theme, rc_b, active=(act_i == 1), a=a_r)
        _draw_card_badge(canvas, rx + 28, ry + 22, spec.get("right_badge", "物理/数学机理拆解"), rc_b, rc_bg, rc_t, a_r)
        cards = spec.get("insights", [])[:3]
        b1_dur = max(1.0, b1_e - b1_s)
        ch = 130.0 if len(cards) <= 3 else 108.0
        for ci, ic in enumerate(cards):
            ca = a_r * intro(t, b1_s + ci * (b1_dur / max(1, len(cards)) * 0.70), 0.35)
            if ca <= 0.02:
                continue
            cy = ry + 84.0 + ci * (ch + 16.0)
            ic_b, ic_bg, ic_t = _tone_colors(ic.get("tone", "ok"), theme)
            is_c = (act_i == 1) and (int(((t - b1_s) / max(0.8, b1_dur)) * len(cards)) == ci)
            box(canvas, rx + 30, cy, rw - 60, ch, 16, "#07172C", 0.94 * ca)
            box(canvas, rx + 30, cy, 7, ch, 3.5, ic_b, 0.95 * ca)
            if is_c:
                box(canvas, rx + 30, cy, rw - 60, ch, 16, ic_b, 0.75 * ca, 2.0)
            draw_math(canvas, ic.get("title", ""), rx + 54, cy + 38, sz=22.0, c=ic_t, bold=True, align=0.0, a=ca, maxw=rw - 104)
            draw_wrapped_math(canvas, ic.get("desc", ""), rx + 54, cy + 74, rw - 104, sz=19.5, c="#F1F5F9", a=ca, max_lines=2)
        _draw_cue_bar(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], rc_b, rc_t, a_r)

    _apply_dual_card_5plus1(canvas, theme, L_RECT, R_RECT, l_cue, r_cue, weights, outer_a, act_i, cue_p, a_l, a_r, lc_b, rc_b)


# ---------------------------------------------------------------------------
# Template 5: memory_or_hierarchy_diagram (Live Stack/Heap/Canvas/Events)
# ---------------------------------------------------------------------------

def _render_memory_or_hierarchy(
    canvas: sk.Canvas,
    theme: Theme,
    ep: dict[str, Any],
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
) -> None:
    b0_s, b0_e = beat_times[0]
    b1_s, b1_e = beat_times[1] if len(beat_times) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.35)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.35)

    L_RECT = (44.0, 222.0, 622.0, 676.0)
    R_RECT = (690.0, 222.0, 622.0, 676.0)
    l_cue = (L_RECT[0] + 24, L_RECT[1] + L_RECT[3] - 68, L_RECT[2] - 48, 46)
    r_cue = (R_RECT[0] + 24, R_RECT[1] + R_RECT[3] - 68, R_RECT[2] - 48, 46)
    weights, outer_a, act_i, cue_p = compute_5plus1_weights(t, beat_times, dur)

    l_spec = spec.get("left", {})
    r_spec = spec.get("right", {})
    lc_b, lc_bg, lc_t = _tone_colors(l_spec.get("tone", "danger"), theme)
    rc_b, rc_bg, rc_t = _tone_colors(r_spec.get("tone", "ok"), theme)

    # Left Card
    if a_l > 0.01:
        lx, ly, lw, lh = L_RECT
        _draw_card_base(canvas, L_RECT, theme, lc_b, active=(act_i == 0), a=a_l)
        _draw_card_badge(canvas, lx + 28, ly + 24, l_spec.get("badge", "结构视图 A"), lc_b, lc_bg, lc_t, a_l)
        mode_l = l_spec.get("mode", "stack_pop")
        if mode_l == "stack_pop":
            pop_u = smooth(clamp((t - (b0_s + 0.8)) / max(1.8, (b0_e - b0_s) * 0.55)))
            box(canvas, lx + 64, ly + 92, lw - 128, 396, 16, "#061124", 0.92 * a_l)
            box(canvas, lx + 64, ly + 92, lw - 128, 396, 16, theme.ice, 0.25 * a_l, 1.4)
            # Bottom base frame
            box(canvas, lx + 96, ly + 382, lw - 192, 82, 12, "#13294B", a_l)
            draw_math(canvas, l_spec.get("base_frame", "Global Context"), lx + lw * 0.5, ly + 431, sz=22, c=theme.ice, align=0.5, a=a_l)
            # Floating/popping top frame
            fy = ly + 206 - 84 * pop_u + 4.0 * math.sin(t * 3.2)
            fa = a_l * (1.0 - 0.52 * pop_u)
            box(canvas, lx + 96, fy, lw - 192, 138, 14, "#2A1520", fa)
            box(canvas, lx + 96, fy, lw - 192, 138, 14, lc_b, 0.88 * fa, 2.2)
            draw_math(canvas, l_spec.get("pop_title", "Stack Frame"), lx + 124, fy + 42, sz=23, c=lc_t, bold=True, a=fa, maxw=lw - 248)
            for li_k, ln_k in enumerate((l_spec.get("pop_lines") or [])[:2]):
                draw_math(canvas, ln_k, lx + 124, fy + 82 + li_k * 34, sz=19.5, c="#FDE047" if li_k == 1 else "#FCA5A5", a=fa, maxw=lw - 248)
            if pop_u > 0.30:
                draw_text(canvas, l_spec.get("pop_tag", "↑ 栈帧弹出释放"), lx + lw * 0.5, ly + 126, 20, lc_b, True, align=0.5, a=a_l * pop_u)
        elif mode_l == "live_ghost_drag":
            # Rubber-band anti-example: fan of residual ghost lines continuously drawing
            drag_u = ((t - b0_s) % 3.2) / 3.2
            drag_s = smooth(clamp(drag_u / 0.82))
            box(canvas, lx + 42, ly + 86, lw - 84, 376, 16, "#F8FAFC", a_l)
            box(canvas, lx + 42, ly + 86, lw - 84, 36, 10, "#CBD5E1", a_l)
            draw_en(canvas, l_spec.get("win_title", "GWindow — Ghost Trail"), lx + 64, ly + 111, 17, "#991B1B", a_l)
            sx_l, sy_l = lx + 150, ly + 390
            n_g = max(1, int(drag_s * 12) + 1)
            for gi in range(n_g):
                gu = gi / 11.0
                ex_l = lx + 240 + 430 * gu
                ey_l = ly + 165 + 175 * math.sin(gu * math.pi * 0.85)
                line(canvas, sx_l, sy_l, ex_l, ey_l, "#EF4444", 0.62 * a_l, 3.0)
            dot(canvas, sx_l, sy_l, 7.5, "#B91C1C", a_l)
            draw_text(canvas, f"已堆积 {n_g} 条残留线段", lx + lw - 190, ly + 432, 20, "#DC2626", True, align=0.5, a=a_l)
        else:
            # Generic layered/orphan blocks with animated bobbing active item
            code_ls = l_spec.get("code_lines") or []
            if code_ls:
                box(canvas, lx + 32, ly + 78, lw - 64, 104, 14, "#051020", 0.92 * a_l)
                for ci, cl in enumerate(code_ls[:2]):
                    draw_math(canvas, cl, lx + 52, ly + 116 + ci * 40, sz=20.0, c="#E2E8F0" if ci == 0 else lc_t, a=a_l, maxw=lw - 104)
            blocks = l_spec.get("blocks") or []
            for bi, blk in enumerate(blocks[:3]):
                by = ly + (206.0 if code_ls else 104.0) + bi * 102.0
                bob = 4.5 * math.sin(t * 3.4 + bi * 1.1)
                box(canvas, lx + 48, by + bob, lw - 96, 86, 14, "#0B1B33", 0.94 * a_l)
                box(canvas, lx + 48, by + bob, lw - 96, 86, 14, lc_b, 0.72 * a_l, 1.8)
                draw_math(canvas, blk.get("title", ""), lx + 74, by + bob + 36, sz=21.5, c="#FFFFFF", bold=True, a=a_l, maxw=lw - 148)
                draw_math(canvas, blk.get("sub", ""), lx + 74, by + bob + 68, sz=18.5, c=lc_t, a=a_l, maxw=lw - 148)
        _draw_cue_bar(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], lc_b, lc_t, a_l)

    # Right Card
    if a_r > 0.01:
        rx, ry, rw, rh = R_RECT
        _draw_card_base(canvas, R_RECT, theme, rc_b, active=(act_i == 1), a=a_r)
        _draw_card_badge(canvas, rx + 28, ry + 24, r_spec.get("badge", "结构视图 B"), rc_b, rc_bg, rc_t, a_r)
        mode_r = r_spec.get("mode", "heap_tether")
        b1_dur = max(1.0, b1_e - b1_s)
        if mode_r == "heap_tether":
            # Top object -> glowing golden animated tether -> Bottom protected heap object
            box(canvas, rx + 64, ry + 96, rw - 128, 128, 16, "#09213B", a_r)
            box(canvas, rx + 64, ry + 96, rw - 128, 128, 16, theme.accent, 0.85 * a_r, 2.4)
            draw_math(canvas, r_spec.get("top_title", ""), rx + 94, ry + 142, sz=23.5, c="#FFFFFF", bold=True, a=a_r, maxw=rw - 188)
            draw_math(canvas, r_spec.get("top_sub", ""), rx + 94, ry + 186, sz=20.0, c="#FDE047", a=a_r, maxw=rw - 188)
            arrow(canvas, rx + rw * 0.5, ry + 228, rx + rw * 0.5, ry + 318, 1.0, "#FACC15", w=3.6, a=a_r)
            traveling_pulse(canvas, rx + rw * 0.5, ry + 228, rx + rw * 0.5, ry + 318, t, "#FACC15", speed=0.85, a=a_r)
            box(canvas, rx + 64, ry + 324, rw - 128, 168, 16, "#0A2826", a_r)
            box(canvas, rx + 64, ry + 324, rw - 128, 168, 16, rc_b, 0.90 * a_r, 2.6)
            glow(canvas, rx + rw * 0.5, ry + 408, 110, rc_b, (0.14 + 0.06 * math.sin(t * 4.0)) * a_r)
            draw_math(canvas, r_spec.get("bot_title", ""), rx + 94, ry + 368, sz=22.5, c=rc_t, bold=True, a=a_r, maxw=rw - 188)
            draw_math(canvas, r_spec.get("bot_sub", ""), rx + 94, ry + 414, sz=21.5, c="#FFFFFF", a=a_r, maxw=rw - 188)
            draw_text(canvas, r_spec.get("bot_note", ""), rx + 94, ry + 462, 19.5, rc_t, False, align=0.0, a=a_r, maxw=rw - 188)
        elif mode_r == "live_single_drag":
            drag_u = ((t - b1_s) % 3.2) / 3.2
            drag_s = smooth(clamp(drag_u / 0.82))
            box(canvas, rx + 42, ry + 86, rw - 84, 376, 16, "#F8FAFC", a_r)
            box(canvas, rx + 42, ry + 86, rw - 84, 36, 10, "#CBD5E1", a_r)
            draw_en(canvas, r_spec.get("win_title", "GWindow — Single GLine"), rx + 64, ry + 111, 17, "#065F46", a_r)
            sx_r, sy_r = rx + 150, ry + 390
            ex_r = rx + 240 + 430 * drag_s
            ey_r = ry + 165 + 175 * math.sin(drag_s * math.pi * 0.85)
            line(canvas, sx_r, sy_r, ex_r, ey_r, "#0284C7", a_r, 4.5)
            dot(canvas, sx_r, sy_r, 8.0, "#0F766E", a_r)
            dot(canvas, ex_r, ey_r, 9.5, "#0EA5E9", a_r)
            dot(canvas, ex_r, ey_r, 17.0 + 4.0 * math.sin(t * 7.0), "#38BDF8", 0.42 * a_r, stroke=2.0)
            draw_en(canvas, f"setEndPoint({int(ex_r-rx)}, {int(ey_r-ry)})", ex_r - 10, ey_r - 22, 17, "#0369A1", a_r, align=0.5)
            draw_text(canvas, "始终仅 1 个 GLine 实例，零重影", rx + rw - 210, ry + 432, 20, "#059669", True, align=0.5, a=a_r)
        elif mode_r == "live_events":
            # Spread events evenly across Beat 1 (15%, 45%, 75%) + continuous ripple pulse so Beat 1 NEVER stalls!
            code_ls = r_spec.get("code_lines") or []
            if code_ls:
                box(canvas, rx + 32, ry + 78, rw - 64, 104, 14, "#051020", 0.92 * a_r)
                for ci, cl in enumerate(code_ls[:2]):
                    draw_math(canvas, cl, rx + 52, ry + 116 + ci * 40, sz=20.0, c="#E2E8F0" if ci == 0 else rc_t, a=a_r, maxw=rw - 104)
            box(canvas, rx + 22, ry + 204, 348, 290, 14, "#F8FAFC", a_r)
            box(canvas, rx + 22, ry + 204, 348, 34, 10, "#CBD5E1", a_r)
            draw_en(canvas, r_spec.get("win_title", "Live Canvas"), rx + 40, ry + 228, 15.0, "#0F172A", a_r)
            evs = r_spec.get("events", [
                {"xf": 0.25, "yf": 0.45, "label": "dot#1"},
                {"xf": 0.54, "yf": 0.72, "label": "dot#2"},
                {"xf": 0.80, "yf": 0.42, "label": "dot#3"},
            ])
            shown_n = 0
            for ei, ev in enumerate(evs):
                ct = b1_s + b1_dur * (0.12 + 0.30 * ei)
                if t >= ct:
                    shown_n += 1
                    px_c = rx + 22 + float(ev["xf"]) * 348
                    py_c = ry + 238 + float(ev["yf"]) * 256
                    u_c = ease_out_cubic(clamp((t - ct) / 0.35))
                    # Continuous gentle radar ring on most recently placed dot!
                    rip = ((t - ct) % 1.4) / 1.4
                    dot(canvas, px_c, py_c, 16 + 24 * rip, "#0284C7", 0.48 * (1.0 - rip) * a_r, stroke=2.2)
                    dot(canvas, px_c, py_c, 17 * u_c, "#0EA5E9", a_r)
                    draw_en(canvas, ev["label"], px_c, py_c + 34, 15, "#0369A1", a_r, align=0.5)
            box(canvas, rx + 386, ry + 204, 214, 290, 14, "#0A2438", a_r)
            draw_text(canvas, r_spec.get("list_title", "显示列表"), rx + 493, ry + 240, 17.0, rc_t, True, align=0.5, a=a_r)
            for di in range(shown_n):
                box(canvas, rx + 402, ry + 264 + di * 64, 182, 48, 10, rc_bg, 0.26 * a_r)
                draw_en(canvas, f"[{di}] {evs[di]['label']}", rx + 493, ry + 295 + di * 64, 17.5, "#FFFFFF", a_r, align=0.5)
        else:
            blocks = r_spec.get("blocks") or []
            for bi, blk in enumerate(blocks[:3]):
                ba = a_r * intro(t, b1_s + bi * b1_dur * 0.26, 0.35)
                if ba <= 0.02:
                    continue
                by = ry + 104.0 + bi * 116.0
                box(canvas, rx + 48, by, rw - 96, 94, 14, "#0A2434", 0.94 * ba)
                box(canvas, rx + 48, by, rw - 96, 94, 14, rc_b, 0.78 * ba, 2.0)
                draw_math(canvas, blk.get("title", ""), rx + 74, by + 38, sz=22.0, c="#FFFFFF", bold=True, a=ba, maxw=rw - 148)
                draw_math(canvas, blk.get("sub", ""), rx + 74, by + 72, sz=19.0, c=rc_t, a=ba, maxw=rw - 148)
                if bi < len(blocks[:3]) - 1:
                    arrow(canvas, rx + rw * 0.5, by + 95, rx + rw * 0.5, by + 114, 1.0, rc_b, w=2.5, head=8.0, a=ba)
        _draw_cue_bar(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], rc_b, rc_t, a_r)

    _apply_dual_card_5plus1(canvas, theme, L_RECT, R_RECT, l_cue, r_cue, weights, outer_a, act_i, cue_p, a_l, a_r, lc_b, rc_b)


# ---------------------------------------------------------------------------
# Template 6: figure_zoom_callout (Original High-Res PPT Figure + 5+1 Spotlight)
# ---------------------------------------------------------------------------

def _render_figure_zoom_callout(
    canvas: sk.Canvas,
    theme: Theme,
    ep: dict[str, Any],
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
) -> None:
    b0_s, b0_e = beat_times[0]
    b1_s, b1_e = beat_times[1] if len(beat_times) > 1 else (b0_e, dur)
    a_fig = intro(t, 0.0, 0.38)
    a_c0 = intro(t, max(0.0, b0_s - 0.04), 0.35)
    a_c1 = intro(t, max(0.0, b1_s - 0.08), 0.35)

    FIG_STAGE = (44.0, 222.0, 712.0, 676.0)
    C0_RECT = (780.0, 222.0, 532.0, 326.0)
    C1_RECT = (780.0, 572.0, 532.0, 326.0)
    c0_cue = (C0_RECT[0] + 22, C0_RECT[1] + C0_RECT[3] - 60, C0_RECT[2] - 44, 42)
    c1_cue = (C1_RECT[0] + 22, C1_RECT[1] + C1_RECT[3] - 60, C1_RECT[2] - 44, 42)
    weights, outer_a, act_i, cue_p = compute_5plus1_weights(t, beat_times, dur)

    c0_b, c0_bg, c0_t = _tone_colors(spec.get("card0", {}).get("tone", "accent"), theme)
    c1_b, c1_bg, c1_t = _tone_colors(spec.get("card1", {}).get("tone", "ok"), theme)

    # Left: Real extracted PPT figure / slide image with smooth non-occluding 5+1 module spotlight crossfade!
    if a_fig > 0.01:
        fx, fy, fw, fh = FIG_STAGE
        panel(canvas, fx, fy, fw, fh, theme, r=22.0, light=False, active=True, a=a_fig)
        box(canvas, fx, fy, fw, fh, 22.0, theme.accent, 0.58 * a_fig, 2.0)
        img_p = spec.get("image_path", "")
        img = load_skia_image(img_p) if img_p and Path(img_p).is_file() else None
        inner = (fx + 22.0, fy + 22.0, fw - 44.0, fh - 84.0)
        if img is not None:
            drawn_rect = draw_image_fit(canvas, img, *inner, r=14.0, zoom=1.0, a=a_fig, bg_fill="#061224")
            # Optional normalized [x0, y0, w, h] spotlight modules inside the real figure
            frects = spec.get("focus_rects") or [[0.06, 0.08, 0.44, 0.84], [0.50, 0.08, 0.44, 0.84]]
            dx, dy, dw, dh = drawn_rect
            r0 = (dx + frects[0][0] * dw, dy + frects[0][1] * dh, frects[0][2] * dw, frects[0][3] * dh)
            r1 = (dx + frects[1][0] * dw, dy + frects[1][1] * dh, frects[1][2] * dw, frects[1][3] * dh) if len(frects) > 1 else r0
            morph_u = smooth(clamp((t - b1_s) / 0.45)) if t >= b1_s else 0.0
            draw_skia_figure_module_crossfade(
                canvas,
                inner,
                r0,
                r1,
                morph_u,
                dim_alpha=0.28 * outer_a,
                stage_corner_r=14.0,
                rim_color=c1_b if morph_u > 0.5 else c0_b,
                rim_alpha=0.52 * outer_a,
            )
            # Smooth scanning highlight + glowing indicator along active region border so figure feels alive
            act_r = r1 if morph_u > 0.5 else r0
            scan_f = (t * 0.45) % 1.0
            sx_dot = act_r[0] + act_r[2] * scan_f
            sy_top = act_r[1]
            scan_col = c1_b if morph_u > 0.5 else c0_b
            seg_len = min(84.0, act_r[2] * 0.28)
            line(canvas, max(act_r[0], sx_dot - seg_len), sy_top, sx_dot, sy_top, scan_col, 0.85 * outer_a, 3.6)
            glow(canvas, sx_dot, sy_top, 22.0, "#FACC15", 0.55 * outer_a)
            dot(canvas, sx_dot, sy_top, 6.0, "#FACC15", 0.95 * outer_a)
        else:
            box(canvas, *inner, 14, "#061529", a_fig)
            draw_text(canvas, spec.get("figure_caption", "原课件图示"), fx + fw * 0.5, fy + fh * 0.48, 28, theme.ice, True, align=0.5, a=a_fig)
        draw_math(canvas, spec.get("figure_caption", "原课件实景图示 · 非遮挡局部聚焦拆解"), fx + fw * 0.5, fy + fh - 26, sz=19.5, c=theme.ice, bold=False, align=0.5, a=a_fig, maxw=fw - 48)

    # Right: Stacked 2 diagnostic cards (Beat 0 top, Beat 1 bottom)
    for idx, (cs, rect, cue_r, bc, bgc, tc, aa) in enumerate([
        (spec.get("card0", {}), C0_RECT, c0_cue, c0_b, c0_bg, c0_t, a_c0),
        (spec.get("card1", {}), C1_RECT, c1_cue, c1_b, c1_bg, c1_t, a_c1),
    ]):
        if aa <= 0.01:
            continue
        x, y, w, h = rect
        _draw_card_base(canvas, rect, theme, bc, active=(act_i == idx), a=aa)
        _draw_card_badge(canvas, x + 26, y + 20, cs.get("badge", f"解析 {idx+1}"), bc, bgc, tc, aa)
        draw_math(canvas, cs.get("title", ""), x + 28, y + 92, sz=24.5, c="#FFFFFF", bold=True, align=0.0, a=aa, maxw=w - 56)
        draw_wrapped_math(canvas, cs.get("desc", ""), x + 28, y + 132, w - 56, sz=20.0, c="#E2E8F0", a=aa, max_lines=3)
        _draw_cue_bar(canvas, cue_r, ep["answer_beats"][min(idx, 1)]["highlight_text"], bc, tc, aa)

    _apply_dual_card_5plus1(canvas, theme, C0_RECT, C1_RECT, c0_cue, c1_cue, weights, outer_a, act_i, cue_p, a_c0, a_c1, c0_b, c1_b)


# ---------------------------------------------------------------------------
# Universal Dispatcher
# ---------------------------------------------------------------------------

def render_dynamic_ppt_board(
    canvas: sk.Canvas,
    theme: Theme,
    ep: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
) -> None:
    """Render any Q&A episode's dynamic PPT board inside left 1340px Studio Dual-Column stage.

    Tier-2 bespoke physics/geometry/math/CS/astro mechanism simulations take priority whenever
    `mechanism_id` is configured; Tier-1 universal 6-template engine handles all conceptual boards.
    """
    draw_qa_board_header(canvas, theme, ep, t)
    spec = ep.get("board_spec") or {}
    mech_id = ep.get("mechanism_id") or spec.get("mechanism_id")
    if mech_id:
        from custom_qa_animations import render_custom_mechanism
        if render_custom_mechanism(canvas, theme, ep, mech_id, t, dur, beat_times):
            return
    tpl = spec.get("template", "compare_live_sim")
    if tpl == "formula_step_derivation":
        _render_formula_step_derivation(canvas, theme, ep, spec, t, dur, beat_times)
    elif tpl == "mechanism_flow_pipeline":
        _render_mechanism_flow_pipeline(canvas, theme, ep, spec, t, dur, beat_times)
    elif tpl == "plot_and_curve_live":
        _render_plot_and_curve_live(canvas, theme, ep, spec, t, dur, beat_times)
    elif tpl == "memory_or_hierarchy_diagram":
        _render_memory_or_hierarchy(canvas, theme, ep, spec, t, dur, beat_times)
    elif tpl == "figure_zoom_callout":
        _render_figure_zoom_callout(canvas, theme, ep, spec, t, dur, beat_times)
    else:
        _render_compare_live_sim(canvas, theme, ep, spec, t, dur, beat_times)
