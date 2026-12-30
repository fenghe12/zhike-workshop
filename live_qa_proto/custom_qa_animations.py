#!/usr/bin/env python3
"""Tier-2 Bespoke Scientific, Physics, Geometry, Astro, CS & AI Mechanism Animations (Skia 1080p24).

Designed natively for the Studio Dual-Column Live-Teacher layout:
  Left Dynamic Stage : x=56..1396 (w=1340), y=226..900 (h=674)
  Right Live Teacher : x=1410..1910 (mid-thigh Vidu S3 speaking lecturer)

Every simulation renders genuine continuous mathematical/physical motion (warping grids, rotating 3D
projections, ray-traced light cones, harmonic springs, nuclear collisions, accretion spirals, neural
backprop pulses, rolling loss balls, ecological foraging paths) bound to Beat 0 & Beat 1 timings
with native Skia 5+1 Visual Cues.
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
    smooth,
    traveling_pulse,
)
from skia_visual_cues import (
    draw_skia_apple_pencil_hairline_frame,
    draw_skia_apple_pencil_underline,
    draw_skia_card_spotlights,
    draw_skia_multiply_highlight,
)
from themes import Theme

# Dual-column stage geometry (ends strictly at x=1312 -> 48px+ clear of wide S10 teacher gestures at anchor_x=1682!)
STAGE_X = 44.0
STAGE_Y = 222.0
STAGE_W = 1268.0
STAGE_H = 676.0

L_HALF = (STAGE_X, STAGE_Y, 622.0, STAGE_H)
R_HALF = (STAGE_X + 646.0, STAGE_Y, 622.0, STAGE_H)


def _compute_5plus1(t: float, beat_times: list[tuple[float, float]], dur: float) -> tuple[list[float], float, int, float]:
    rel_start = max(0.5, dur - 0.62)
    outer_alpha = 1.0 - smooth(clamp((t - rel_start) / 0.56))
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


def _card_frame(canvas: sk.Canvas, rect: tuple[float, float, float, float], theme: Theme, col: str, active: bool, a: float) -> None:
    x, y, w, h = rect
    panel(canvas, x, y, w, h, theme, r=20.0, light=False, active=active, a=a)
    box(canvas, x, y, w, h, 20.0, col, (0.86 if active else 0.36) * a, 2.2)


def _badge(canvas: sk.Canvas, x: float, y: float, label: str, col: str, txt_col: str, a: float) -> None:
    bw = min(380.0, max(160.0, 28.0 + len(label) * 14.5))
    box(canvas, x, y, bw, 36.0, 18.0, col, 0.20 * a)
    box(canvas, x, y, bw, 36.0, 18.0, col, 0.72 * a, 1.4)
    draw_math(canvas, label, x + 16.0, y + 24.0, sz=18.0, c=txt_col, bold=True, align=0.0, a=a, maxw=bw - 28.0)


def _cue_strip(canvas: sk.Canvas, rect: tuple[float, float, float, float], text: str, col: str, txt_col: str, a: float) -> None:
    cx, cy, cw, ch = rect
    box(canvas, cx, cy, cw, ch, 12.0, col, 0.16 * a)
    box(canvas, cx, cy, cw, ch, 12.0, col, 0.68 * a, 1.4)
    draw_math(canvas, text, cx + cw * 0.5, cy + ch * 0.66, sz=18.5, c=txt_col, bold=True, align=0.5, a=a, maxw=cw - 24.0)


def _apply_dual_cues(
    canvas: sk.Canvas,
    theme: Theme,
    l_rect: tuple[float, float, float, float],
    r_rect: tuple[float, float, float, float],
    l_cue: tuple[float, float, float, float],
    r_cue: tuple[float, float, float, float],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    a_l: float,
    a_r: float,
    l_col: str,
    r_col: str,
) -> None:
    weights, outer_a, act_i, cue_p = _compute_5plus1(t, beat_times, dur)
    if outer_a <= 0.01 or act_i not in (0, 1):
        return
    draw_skia_card_spotlights(
        canvas,
        [(l_rect[0], l_rect[1], l_rect[2], l_rect[3], 20.0), (r_rect[0], r_rect[1], r_rect[2], r_rect[3], 20.0)],
        weights,
        outer_alpha=outer_a,
        dim_strength=0.28,
        card_scales=[a_l, a_r],
    )
    act_cue = l_cue if act_i == 0 else r_cue
    act_card = l_rect if act_i == 0 else r_rect
    col = l_col if act_i == 0 else r_col
    draw_skia_multiply_highlight(canvas, act_cue, sweep_frac=cue_p, alpha=outer_a * 0.88, is_light_card=False, theme=theme)
    draw_skia_apple_pencil_underline(
        canvas, act_cue[0] + 18, act_cue[0] + act_cue[2] - 18, act_cue[1] + act_cue[3] - 4,
        sweep_frac=cue_p, alpha=outer_a * 0.94, color_hex=col, seed=act_i + 7,
    )
    draw_skia_apple_pencil_hairline_frame(
        canvas, act_card, sweep_frac=clamp(cue_p * 1.15), alpha=outer_a * 0.85, color_hex=col, pad_px=5.0, seed=act_i + 13,
    )


def _draw_cursor(canvas: sk.Canvas, x: float, y: float, a: float = 1.0, col: str = "#FFFFFF") -> None:
    pts = [(x, y), (x, y + 24), (x + 6, y + 18), (x + 12, y + 28), (x + 16, y + 26), (x + 10, y + 16), (x + 18, y + 16)]
    polygon(canvas, pts, col, a)
    p = sk.Path()
    p.moveTo(*pts[0])
    for px, py in pts[1:]:
        p.lineTo(px, py)
    p.close()
    canvas.drawPath(p, paint("#020617", a, stroke=1.8))


def _proj3d(x: float, y: float, z: float, yaw: float, pitch: float, cx: float, cy: float, scale: float) -> tuple[float, float, float]:
    cyaw, syaw = math.cos(yaw), math.sin(yaw)
    cpit, spit = math.cos(pitch), math.sin(pitch)
    x1 = x * cyaw - z * syaw
    z1 = x * syaw + z * cyaw
    y2 = y * cpit - z1 * spit
    z2 = y * spit + z1 * cpit
    persp = 4.6 / max(1.4, 4.6 - z2 * 0.55)
    return cx + x1 * scale * persp, cy - y2 * scale * persp, z2


# ---------------------------------------------------------------------------
# 1. stanax_event_loop_sim (01_stanax c01_q1): Live CPU Oscilloscope + OS Event Loop
# ---------------------------------------------------------------------------

def _mech_stanax_event_loop(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#F87171", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "反例 · 顺序死循环忙等", "#F87171", "#FECACA", a_l)
        # Spinning polling ring
        cx, cy = lx + 170, ly + 206
        dot(canvas, cx, cy, 88, "#EF4444", 0.14 * a_l)
        dot(canvas, cx, cy, 74, "#F87171", 0.45 * a_l, stroke=3.0)
        for k in range(8):
            ang = t * 5.2 + k * (math.pi / 4.0)
            dot(canvas, cx + 74 * math.cos(ang), cy + 74 * math.sin(ang), 6.0 if k % 2 == 0 else 4.0, "#FCA5A5", a_l)
        draw_en(canvas, "while(true)", cx, cy - 4, 21.0, "#FFFFFF", a_l, align=0.5)
        draw_text(canvas, "每秒空转千万次", cx, cy + 26, 16.5, "#FCA5A5", True, align=0.5, a=a_l)

        # Code & blocked UI window
        box(canvas, lx + 292, ly + 106, 338, 194, 14, "#051020", 0.94 * a_l)
        draw_text(canvas, "窗口消息队列（阻塞假死）", lx + 312, ly + 138, 17.5, "#FCA5A5", True, a=a_l)
        draw_en(canvas, "if (mouseClicked()) handle();", lx + 312, ly + 178, 16.5, "#E2E8F0", a_l)
        draw_text(canvas, "未交回控制权 → 界面无响应", lx + 312, ly + 216, 17.0, "#F87171", True, a=a_l)
        # Frozen spinner bar
        box(canvas, lx + 312, ly + 244, 296, 30, 8, "#3B1018", a_l)
        box(canvas, lx + 312, ly + 244, 292, 30, 8, "#EF4444", 0.85 * a_l)
        draw_text(canvas, "CPU 100% 满载过热", lx + 460, ly + 265, 16.5, "#FFFFFF", True, align=0.5, a=a_l)

        # Real-time CPU oscilloscope (100% flatline red jitter)
        ox, oy, ow, oh = lx + 28, ly + 336, lw - 56, 240
        box(canvas, ox, oy, ow, oh, 14, "#040D1B", 0.95 * a_l)
        draw_text(canvas, "实时 CPU 占用示波器（红线持续贴顶 99.8%）", ox + 18, oy + 30, 17.0, "#FCA5A5", True, a=a_l)
        for gi in range(1, 4):
            line(canvas, ox + 14, oy + 46 + gi * 44, ox + ow - 14, oy + 46 + gi * 44, "#F87171", 0.14 * a_l, 1.0)
        p = sk.Path()
        for i in range(72):
            u = i / 71.0
            sx = ox + 18 + u * (ow - 36)
            val = 0.94 + 0.045 * math.sin(i * 0.9 + t * 18.0) + 0.015 * math.cos(i * 2.1 - t * 11.0)
            sy = oy + oh - 22 - clamp(val) * (oh - 78)
            p.moveTo(sx, sy) if i == 0 else p.lineTo(sx, sy)
        canvas.drawPath(p, paint("#EF4444", 0.28 * a_l, stroke=8.0))
        canvas.drawPath(p, paint("#F87171", 0.96 * a_l, stroke=3.0))
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#F87171", "#FECACA", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "正解 · 事件循环按需唤醒", "#34D399", "#A7F3D0", a_r)

        # Animated click cycle every 3.0 seconds
        cyc = (t - b1_s) % 3.0 if t >= b1_s else 0.0
        click_active = 1.05 <= cyc <= 2.25
        # 3-node live event dispatch flow
        nodes = [("空闲休眠", "0.2% CPU", rx + 108), ("鼠标事件", "click(x,y)", rx + 311), ("派发回调", "clickAction", rx + 514)]
        ny = ry + 196
        for ni, (nt, ns, nx) in enumerate(nodes):
            lit = (ni == 0 and not click_active) or (ni == 1 and 1.05 <= cyc <= 1.65) or (ni == 2 and 1.55 <= cyc <= 2.35)
            col_n = "#34D399" if lit else "#38BDF8"
            box(canvas, nx - 78, ny - 54, 156, 108, 16, "#061D2C" if lit else "#071428", 0.95 * a_r)
            box(canvas, nx - 78, ny - 54, 156, 108, 16, col_n, (0.95 if lit else 0.35) * a_r, 2.6 if lit else 1.5)
            if lit:
                glow(canvas, nx, ny, 56, col_n, 0.28 * a_r)
            draw_text(canvas, nt, nx, ny - 8, 20.0, "#FFFFFF", True, align=0.5, a=a_r)
            draw_en(canvas, ns, nx, ny + 26, 16.0, col_n, a_r, align=0.5)
            if ni < 2:
                arrow(canvas, nx + 82, ny, nx + 120, ny, 1.0, "#38BDF8", w=2.8, head=11.0, a=a_r)
                if click_active:
                    traveling_pulse(canvas, nx + 82, ny, nx + 120, ny, t, "#FACC15", speed=1.8, phase=ni * 0.4, a=a_r)

        # Animated mouse clicking the middle node
        m_u = clamp((cyc - 0.55) / 0.50)
        mx = mix(rx + 268, rx + 328, smooth(m_u))
        my = mix(ry + 114, ry + 150, smooth(m_u))
        if 0.98 <= cyc <= 1.55:
            rip = (cyc - 0.98) / 0.57
            dot(canvas, rx + 328, ry + 150, 12 + 34 * rip, "#FACC15", (1.0 - rip) * 0.85 * a_r, stroke=2.5)
        _draw_cursor(canvas, mx, my, a_r, "#FEF08A" if 1.0 <= cyc <= 1.3 else "#FFFFFF")

        # Real-time CPU oscilloscope (flat 0.2% baseline + crisp brief spike on click!)
        ox, oy, ow, oh = rx + 28, ry + 336, rw - 56, 240
        box(canvas, ox, oy, ow, oh, 14, "#040D1B", 0.95 * a_r)
        st_lbl = "实时 CPU 示波器：点击触发瞬时脉冲 → 立即回落休眠" if click_active else "实时 CPU 示波器：无操作时主动休眠（占用仅 0.2%）"
        draw_text(canvas, st_lbl, ox + 18, oy + 30, 16.5, "#6EE7B7", True, a=a_r, maxw=ow - 32)
        for gi in range(1, 4):
            line(canvas, ox + 14, oy + 46 + gi * 44, ox + ow - 14, oy + 46 + gi * 44, "#34D399", 0.14 * a_r, 1.0)
        p = sk.Path()
        for i in range(72):
            u = i / 71.0
            sx = ox + 18 + u * (ow - 36)
            t_sample = (t - (1.0 - u) * 3.6) % 3.0
            spike = 0.72 * math.exp(-((t_sample - 1.55) / 0.22) ** 2)
            val = 0.04 + spike
            sy = oy + oh - 22 - clamp(val) * (oh - 78)
            p.moveTo(sx, sy) if i == 0 else p.lineTo(sx, sy)
        canvas.drawPath(p, paint("#10B981", 0.28 * a_r, stroke=8.0))
        canvas.drawPath(p, paint("#34D399", 0.96 * a_r, stroke=3.0))
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#F87171", "#34D399")


# ---------------------------------------------------------------------------
# 2. stanax_rubberband_canvas (01_stanax c01_q4): Live Ghost Fan vs Single GLine
# ---------------------------------------------------------------------------

def _mech_stanax_rubberband(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    for side, rect, cue_r, aa, col, b_s, b_e, is_single in [
        (0, L_HALF, l_cue, a_l, "#F87171", b0_s, b0_e, False),
        (1, R_HALF, r_cue, a_r, "#34D399", b1_s, b1_e, True),
    ]:
        if aa <= 0.01:
            continue
        x, y, w, h = rect
        _card_frame(canvas, rect, theme, col, active=(act_i == side), a=aa)
        _badge(canvas, x + 24, y + 20, "正解 · 单对象 setEndPoint" if is_single else "反例 · 每次 drag 新建 GLine", col, "#A7F3D0" if is_single else "#FECACA", aa)
        # Code bar
        box(canvas, x + 24, y + 72, w - 48, 56, 12, "#051020", 0.94 * aa)
        code = "drag: line.setEndPoint(e.getX(), e.getY());  // 复用 1 根线" if is_single else "drag: gw.add(GLine(x0, y0, x, y));  // 每帧堆积新对象!"
        draw_en(canvas, code, x + 42, y + 106, 17.5, "#6EE7B7" if is_single else "#FCA5A5", aa, maxw=w - 84)

        # Live white GWindow canvas
        wx, wy, ww, wh = x + 28, y + 146, w - 56, 434
        box(canvas, wx, wy, ww, wh, 16, "#F8FAFC", 0.98 * aa)
        box(canvas, wx, wy, ww, 38, 16, "#E2E8F0", aa)
        draw_en(canvas, "GWindow — DrawLines.js (1 Object)" if is_single else "GWindow — Ghost Fan Trail", wx + 18, wy + 25, 16.5, "#0F172A", aa)

        sx0, sy0 = wx + 86.0, wy + 340.0
        drag_u = 0.5 - 0.5 * math.cos(t * 1.05)
        n_steps = max(2, int(2 + 12 * drag_u))
        cur_ex = wx + 220.0 + drag_u * (ww - 290.0)
        cur_ey = wy + 96.0 + 195.0 * (0.5 + 0.5 * math.sin(drag_u * math.pi * 1.35))

        if not is_single:
            for k in range(n_steps):
                ku = k / 13.0
                ex_k = wx + 220.0 + ku * (ww - 290.0)
                ey_k = wy + 96.0 + 195.0 * (0.5 + 0.5 * math.sin(ku * math.pi * 1.35))
                line(canvas, sx0, sy0, ex_k, ey_k, "#DC2626", 0.72 * aa, 2.8)
            box(canvas, wx + ww - 220, wy + wh - 46, 204, 34, 10, "#FEE2E2", aa)
            draw_text(canvas, f"已堆积 {n_steps} 根残留线段", wx + ww - 118, wy + wh - 23, 16.5, "#B91C1C", True, align=0.5, a=aa)
        else:
            line(canvas, sx0, sy0, cur_ex, cur_ey, "#059669", 0.30 * aa, 9.0)
            line(canvas, sx0, sy0, cur_ex, cur_ey, "#0284C7", aa, 3.6)
            dot(canvas, cur_ex, cur_ey, 7.0, "#10B981", aa)
            draw_en(canvas, f"({int(cur_ex - wx)}, {int(cur_ey - wy)})", cur_ex - 16, cur_ey - 16, 15.5, "#0369A1", aa, align=1.0)
            box(canvas, wx + ww - 220, wy + wh - 46, 204, 34, 10, "#D1FAE5", aa)
            draw_text(canvas, "画布始终仅 1 根 GLine", wx + ww - 118, wy + wh - 23, 16.5, "#047857", True, align=0.5, a=aa)

        dot(canvas, sx0, sy0, 8.0, "#0F172A", aa)
        draw_en(canvas, "mousedown", sx0, sy0 + 26, 14.5, "#475569", aa, align=0.5)
        _draw_cursor(canvas, cur_ex, cur_ey, aa, "#0F172A")
        _cue_strip(canvas, cue_r, ep["answer_beats"][side]["highlight_text"], col, "#A7F3D0" if is_single else "#FECACA", aa)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#F87171", "#34D399")


# ---------------------------------------------------------------------------
# 3. prob_sample_space_crop (02_prob c02_q1): Live Geometric Sample-Space Renormalization
# ---------------------------------------------------------------------------

def _mech_prob_sample_space(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, theme.accent, active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "第一步 · 条件 B 裁切旧样本空间 Ω", theme.accent, theme.ice, a_l)

        # Animate cropping odd faces {1,3,5} out while highlighting even B={2,4,6}
        crop_u = smooth(clamp((t - (b0_s + 1.2)) / 2.2))
        pulse = 0.5 + 0.5 * math.sin(t * 3.4)
        gx, gy, gw = lx + 36.0, ly + 110.0, lw - 72.0
        box(canvas, gx, gy, gw, 290, 16, "#051020", 0.94 * a_l)
        draw_math(canvas, "全样本空间 Ω = {1, 2, 3, 4, 5, 6}   (总概率 = 1)", gx + gw * 0.5, gy + 34, sz=19.0, c=theme.ice, bold=True, align=0.5, a=a_l)

        cell_w = (gw - 84.0) / 6.0
        for d in range(1, 7):
            is_even = (d % 2 == 0)
            is_six = (d == 6)
            cx_d = gx + 42.0 + (d - 1) * cell_w + cell_w * 0.5
            drop_y = 0.0 if is_even else 42.0 * crop_u
            cy_d = gy + 148.0 + drop_y
            cell_a = a_l * (1.0 if is_even else max(0.18, 1.0 - 0.80 * crop_u))
            bg_c = "#064E3B" if is_six else ("#0C4A6E" if is_even else "#1E293B")
            bd_c = "#34D399" if is_six else ("#38BDF8" if is_even else "#64748B")
            box(canvas, cx_d - 38, cy_d - 46, 76, 92, 14, bg_c, cell_a)
            box(canvas, cx_d - 38, cy_d - 46, 76, 92, 14, bd_c, (0.95 if is_even else 0.4) * cell_a, 2.4 if is_even else 1.2)
            draw_en(canvas, str(d), cx_d, cy_d + 8, 34.0, "#FFFFFF", cell_a, align=0.5)
            draw_en(canvas, "1/6", cx_d, cy_d + 36, 15.0, bd_c, cell_a, align=0.5)
            if not is_even and crop_u > 0.35:
                line(canvas, cx_d - 26, cy_d - 32, cx_d + 26, cy_d + 20, "#F87171", 0.80 * crop_u * a_l, 2.8)

        draw_math(canvas, "淘汰奇数后，仅剩 B={2,4,6}，剩余概率总和仅 P(B) = 3/6 = 1/2", gx + gw * 0.5, gy + 266, sz=17.5, c="#FDE047", bold=True, align=0.5, a=a_l, maxw=gw - 24)

        # Bottom proportional bar showing sum = 0.5 < 1.0
        bx, by, bw = lx + 36.0, ly + 436.0, lw - 72.0
        draw_text(canvas, "未除以 P(B) 前：B 区域只占原全集的一半 (50%)", bx, by - 12, 18.0, "#E2E8F0", True, a=a_l)
        box(canvas, bx, by, bw, 46, 12, "#0B192C", a_l)
        box(canvas, bx, by, bw * 0.5, 46, 12, "#0284C7", (0.78 + 0.16 * pulse) * a_l)
        box(canvas, bx + bw * (2 / 6.0), by, bw * (1 / 6.0), 46, 10, "#10B981", a_l)
        draw_math(canvas, "P(B) = 1/2", bx + bw * 0.25, by + 30, sz=19.0, c="#FFFFFF", bold=True, align=0.5, a=a_l)
        draw_math(canvas, "淘汰 B^c = 1/2", bx + bw * 0.75, by + 30, sz=18.0, c="#64748B", align=0.5, a=a_l)
        draw_math(canvas, "若直接用 P(A∩B)=1/6，新世界总概率不等于 1！", lx + lw * 0.5, by + 84, sz=18.5, c="#FCA5A5", bold=True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], theme.accent, theme.ice, a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "第二步 · 除以 P(B) 拉满新宇宙为 100%", "#34D399", "#A7F3D0", a_r)

        # Animate B={2,4,6} expanding smoothly from 50% width -> 100% width!
        exp_u = smooth(clamp((t - b1_s) / 2.2))
        frac_w = mix(0.50, 1.00, exp_u)
        bx, by, bw = rx + 36.0, ry + 116.0, rw - 72.0
        draw_math(canvas, "将新样本空间 Ω' = B 放大 1/P(B) = 2 倍，总概率归回 1：", bx, by - 12, sz=18.0, c="#A7F3D0", bold=True, a=a_r)

        cur_bw = bw * frac_w
        seg_w = cur_bw / 3.0
        for idx, (val, is_hit) in enumerate([("2", False), ("4", False), ("6", True)]):
            sx = bx + idx * seg_w
            col_s = "#10B981" if is_hit else "#0284C7"
            box(canvas, sx + 3, by, seg_w - 6, 128, 14, col_s, (0.90 if is_hit else 0.45) * a_r)
            box(canvas, sx + 3, by, seg_w - 6, 128, 14, "#6EE7B7" if is_hit else "#38BDF8", a_r, 2.2)
            draw_en(canvas, val, sx + seg_w * 0.5, by + 58, 36.0, "#FFFFFF", a_r, align=0.5)
            pct_str = "1/3 ≈ 33.3%" if exp_u > 0.65 else "1/6"
            draw_en(canvas, pct_str, sx + seg_w * 0.5, by + 102, 18.0, "#FEF08A" if is_hit else "#E0F2FE", a_r, align=0.5)

        # Animated scaling arrows below expanding bar
        arrow(canvas, bx + bw * 0.50, by + 150, bx + cur_bw, by + 150, 1.0, "#FACC15", w=3.2, head=12.0, a=a_r * exp_u)
        draw_math(canvas, f"放大倍率 ×{mix(1.0, 2.0, exp_u):.2f}  →  新总概率 = {mix(0.5, 1.0, exp_u):.2f}", bx + bw * 0.5, by + 186, sz=20.0, c="#FDE047", bold=True, align=0.5, a=a_r)

        # Crisp formula box with glowing pulse
        fy = ry + 340.0
        box(canvas, rx + 36, fy, rw - 72, 232, 16, "#051426", 0.96 * a_r)
        box(canvas, rx + 36, fy, rw - 72, 232, 16, "#34D399", 0.68 * a_r, 1.8)
        draw_math(canvas, "P(A | B)  =  P(A ∩ B)  /  P(B)", rx + rw * 0.5, fy + 58, sz=29.0, c="#FFFFFF", bold=True, align=0.5, a=a_r)
        draw_math(canvas, "P(点数为6 | 偶数)  =  (1/6)  ÷  (1/2)  =  1/3", rx + rw * 0.5, fy + 128, sz=24.0, c="#6EE7B7", bold=True, align=0.5, a=a_r)
        draw_text(canvas, "几何本质：A∩B 在缩小后的新世界 B 里所占的面积比例", rx + rw * 0.5, fy + 194, 18.5, "#BAE6FD", False, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, theme.accent, "#34D399")


# ---------------------------------------------------------------------------
# 4. wpi_bar_vs_hist_morph (03_wpi c03_q2): Animated Swapping Bar Chart vs Continuous Histogram
# ---------------------------------------------------------------------------

def _mech_wpi_bar_vs_hist(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#38BDF8", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "柱状图 · 离散分类留缝，可自由重排", "#38BDF8", "#BAE6FD", a_l)
        px, py, pw, ph = lx + 44, ly + 96, lw - 88, 370
        box(canvas, px, py, pw, ph, 14, "#051020", 0.94 * a_l)
        # Smoothly swap bar order back and forth between original & descending sorted order!
        swap_u = smooth(0.5 - 0.5 * math.cos(t * 1.15))
        cats = [
            ("动作", 0.72, 0, 1, "#38BDF8"),
            ("解谜", 0.42, 1, 3, "#A78BFA"),
            ("策略", 0.92, 2, 0, "#F97316"),
            ("模拟", 0.28, 3, 4, "#34D399"),
            ("冒险", 0.58, 4, 2, "#FACC15"),
        ]
        slot_w = (pw - 56) / 5.0
        line(canvas, px + 24, py + ph - 54, px + pw - 24, py + ph - 54, theme.ice, 0.55 * a_l, 2.0)
        for name, val, i0, i1, col_b in cats:
            pos = mix(float(i0), float(i1), swap_u)
            bx = px + 36 + pos * slot_w
            bw = slot_w * 0.58  # explicit gap!
            bh = val * (ph - 110)
            by = py + ph - 54 - bh
            box(canvas, bx, by, bw, bh, 8, col_b, 0.88 * a_l)
            draw_text(canvas, name, bx + bw * 0.5, py + ph - 24, 17.5, "#F8FAFC", True, align=0.5, a=a_l)
        draw_text(canvas, "柱间明显留缝 → 横轴无连续顺序，可按高低重排", lx + lw * 0.5, ly + 518, 19.0, "#BAE6FD", True, align=0.5, a=a_l)
        draw_text(canvas, "（当前演示：离散类别动态按数值降序重排，含义完全不变）", lx + lw * 0.5, ly + 554, 17.0, theme.ice, False, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#38BDF8", "#BAE6FD", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#F97316", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "直方图 · 连续数值紧贴，严禁打乱", "#F97316", "#FFEDD5", a_r)
        px, py, pw, ph = rx + 44, ry + 96, rw - 88, 370
        box(canvas, px, py, pw, ph, 14, "#051020", 0.94 * a_r)
        # Touching zero-gap continuous bins + live sweeping density curve!
        bins = [0.12, 0.28, 0.54, 0.82, 0.94, 0.78, 0.50, 0.26, 0.14]
        nb = len(bins)
        bw = (pw - 64) / nb
        base_y = py + ph - 54
        line(canvas, px + 24, base_y, px + pw - 24, base_y, theme.ice, 0.55 * a_r, 2.0)
        for bi, bv in enumerate(bins):
            bx = px + 32 + bi * bw
            bh = bv * (ph - 110) * intro(t, b1_s + bi * 0.12, 0.45)
            box(canvas, bx, base_y - bh, bw - 1.2, bh, 2, "#EA580C", 0.76 * a_r)
            box(canvas, bx, base_y - bh, bw - 1.2, bh, 2, "#FDBA74", 0.55 * a_r, 1.2)
            if bi % 2 == 0:
                draw_en(canvas, str(bi * 10), bx, base_y + 26, 15.0, theme.ice, a_r, align=0.5)
        draw_en(canvas, "90", px + 32 + nb * bw, base_y + 26, 15.0, theme.ice, a_r, align=0.5)
        # Smooth continuous bell curve tracing across tops with moving marker
        cp = sk.Path()
        pts_c = []
        for i in range(60):
            u = i / 59.0
            sx = px + 32 + u * (pw - 64)
            v = 0.95 * math.exp(-((u - 0.50) / 0.24) ** 2)
            sy = base_y - v * (ph - 106)
            pts_c.append((sx, sy))
            cp.moveTo(sx, sy) if i == 0 else cp.lineTo(sx, sy)
        canvas.drawPath(cp, paint("#FACC15", 0.95 * a_r, stroke=3.2))
        mi = int((0.5 - 0.5 * math.cos(t * 1.4)) * (len(pts_c) - 1))
        dot(canvas, pts_c[mi][0], pts_c[mi][1], 7.5, "#FFFFFF", a_r)
        glow(canvas, pts_c[mi][0], pts_c[mi][1], 22, "#FACC15", 0.55 * a_r)

        draw_text(canvas, "柱子零缝紧贴 → 相邻区间首尾相接，展示概率密度形状", rx + rw * 0.5, ry + 518, 19.0, "#FDBA74", True, align=0.5, a=a_r)
        draw_text(canvas, "横轴为连续标尺 [0, 90]，打乱顺序会彻底破坏分布形态", rx + rw * 0.5, ry + 554, 17.0, theme.ice, False, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#F97316", "#FFEDD5", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#38BDF8", "#F97316")


# ---------------------------------------------------------------------------
# 5. ill_recursive_tree_growth (04_ill c04_q1): Infinite Unbounded Recursion vs IntLeaf Anchor
# ---------------------------------------------------------------------------

def _mech_ill_recursive_tree(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#F87171", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "反例 · 缺少基例导致无限向下套娃", "#F87171", "#FECACA", a_l)
        # Infinite falling tree scroll!
        bx, by, bw, bh = lx + 34, ly + 86, lw - 68, 480
        box(canvas, bx, by, bw, bh, 14, "#060D1E", 0.96 * a_l)
        canvas.save()
        canvas.clipRect(sk.Rect.MakeXYWH(bx, by, bw, bh))
        scroll = (t * 70.0) % 105.0
        cx_t = bx + bw * 0.5
        for lv in range(6):
            ny = by + 56 + lv * 105.0 - scroll
            spread = 95.0
            line(canvas, cx_t, ny, cx_t - spread, ny + 105.0, "#F87171", 0.55 * a_l, 2.2)
            line(canvas, cx_t, ny, cx_t + spread, ny + 105.0, "#F87171", 0.55 * a_l, 2.2)
            box(canvas, cx_t - 78, ny - 24, 156, 48, 12, "#450A0A", a_l)
            box(canvas, cx_t - 78, ny - 24, 156, 48, 12, "#F87171", 0.85 * a_l, 1.8)
            draw_en(canvas, "Node(?, ?)", cx_t, ny + 6, 18.0, "#FECACA", a_l, align=0.5)
        canvas.restore()
        box(canvas, bx + 90, by + bh - 62, bw - 180, 44, 12, "#7F1D1D", 0.94 * a_l)
        draw_text(canvas, "无非递归底座 → 深度 → ∞ 无法构造有限值", bx + bw * 0.5, by + bh - 34, 17.5, "#FFFFFF", True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#F87171", "#FECACA", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "正解 · IntLeaf 底座强制有限终止", "#34D399", "#A7F3D0", a_r)
        bx, by, bw, bh = rx + 34, ry + 86, rw - 68, 480
        box(canvas, bx, by, bw, bh, 14, "#060D1E", 0.96 * a_r)

        # Clean 3-level finite AST terminating in glowing emerald IntLeaf nodes
        root = (bx + bw * 0.5, by + 76)
        n1 = (bx + bw * 0.28, by + 204)
        n2 = (bx + bw * 0.72, by + 204)
        l1 = (bx + bw * 0.16, by + 356)
        l2 = (bx + bw * 0.40, by + 356)
        l3 = (bx + bw * 0.72, by + 356)

        edges = [(root, n1), (root, n2), (n1, l1), (n1, l2), (n2, l3)]
        for ei, (p1, p2) in enumerate(edges):
            ea = a_r * intro(t, b1_s + ei * 0.25, 0.4)
            line(canvas, p1[0], p1[1], p2[0], p2[1], "#A78BFA", 0.85 * ea, 2.6)
            traveling_pulse(canvas, p1[0], p1[1], p2[0], p2[1], t, "#34D399", speed=0.85, phase=ei * 0.22, a=ea)

        for p_nd, lbl in [(root, "IntNode"), (n1, "IntNode"), (n2, "IntNode")]:
            box(canvas, p_nd[0] - 64, p_nd[1] - 24, 128, 48, 12, "#2E1065", a_r)
            box(canvas, p_nd[0] - 64, p_nd[1] - 24, 128, 48, 12, "#A78BFA", 0.90 * a_r, 2.0)
            draw_en(canvas, lbl, p_nd[0], p_nd[1] + 6, 18.0, "#EDE9FE", a_r, align=0.5)

        pulse = 0.65 + 0.35 * math.sin(t * 4.0)
        for p_lf, lbl in [(l1, "IntLeaf 3"), (l2, "IntLeaf 7"), (l3, "IntLeaf 9")]:
            glow(canvas, p_lf[0], p_lf[1], 44, "#10B981", 0.35 * pulse * a_r)
            box(canvas, p_lf[0] - 62, p_lf[1] - 24, 124, 48, 24, "#064E3B", a_r)
            box(canvas, p_lf[0] - 62, p_lf[1] - 24, 124, 48, 24, "#34D399", a_r, 2.4)
            draw_en(canvas, lbl, p_lf[0], p_lf[1] + 6, 17.0, "#A7F3D0", a_r, align=0.5)

        draw_text(canvas, "每一条分支必抵达 IntLeaf 基准锚点 → 任意树实例深度有限", bx + bw * 0.5, by + bh - 34, 17.5, "#6EE7B7", True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#F87171", "#34D399")


# ---------------------------------------------------------------------------
# 6. oregon_3d_basis_span (05_oregon c05_q1): Real 3D Rotating Coplanar vs Full 3D Basis
# ---------------------------------------------------------------------------

def _mech_oregon_3d_basis(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    yaw = 0.52 + 0.38 * math.sin(t * 0.65)
    pitch = 0.44

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#F87171", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "反例 · 共面三向量（塌缩为 2D 平面）", "#F87171", "#FECACA", a_l)
        cx, cy = lx + lw * 0.5, ly + 368.0
        sc = 110.0
        # Flat XZ plane grid
        corners = [(-1.5, 0, -1.5), (1.5, 0, -1.5), (1.5, 0, 1.5), (-1.5, 0, 1.5)]
        c2d = [_proj3d(*p, yaw, pitch, cx, cy, sc)[:2] for p in corners]
        polygon(canvas, c2d, "#EF4444", 0.14 * a_l)
        for i in range(4):
            line(canvas, c2d[i][0], c2d[i][1], c2d[(i + 1) % 4][0], c2d[(i + 1) % 4][1], "#F87171", 0.65 * a_l, 1.8)
        o2 = _proj3d(0, 0, 0, yaw, pitch, cx, cy, sc)[:2]
        for vx, vy, vz, vcol, vlbl in [(1.35, 0, 0.2, "#38BDF8", "v1"), (0.2, 0, 1.3, "#FACC15", "v2"), (1.1, 0, 1.1, "#F87171", "v3 = 0.8v1+0.7v2")]:
            p2 = _proj3d(vx, vy, vz, yaw, pitch, cx, cy, sc)[:2]
            arrow(canvas, o2[0], o2[1], p2[0], p2[1], 1.0, vcol, w=3.2, head=12.0, a=a_l)
            draw_en(canvas, vlbl, p2[0] + 8, p2[1] - 8, 16.0, vcol, a_l)
        # Unreachable hovering point P above the plane!
        p_above = _proj3d(0.3, 1.45, 0.3, yaw, pitch, cx, cy, sc)[:2]
        p_foot = _proj3d(0.3, 0.0, 0.3, yaw, pitch, cx, cy, sc)[:2]
        line(canvas, p_foot[0], p_foot[1], p_above[0], p_above[1], "#FCA5A5", 0.75 * a_l, 2.0)
        glow(canvas, p_above[0], p_above[1], 28, "#FACC15", 0.55 * a_l)
        dot(canvas, p_above[0], p_above[1], 8.5, "#FEF08A", a_l)
        draw_text(canvas, "目标点 P（悬空不可达！）", p_above[0] + 16, p_above[1] + 4, 18.0, "#FEF08A", True, a=a_l)
        draw_text(canvas, "任意线性组合永远锁死在红框平面内，缺第三维自由度", lx + lw * 0.5, ly + 566, 17.5, "#FECACA", True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#F87171", "#FECACA", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "正解 · 线性无关三向量撑起完整 3D", "#34D399", "#A7F3D0", a_r)
        cx, cy = rx + rw * 0.5, ry + 368.0
        sc = 110.0
        # 3D wireframe unit box spanned by e1, e2, e3
        u_step = smooth(clamp((t - b1_s) / 2.6))
        a_c, b_c, c_c = 1.15 * u_step, 1.35 * u_step, 1.05 * u_step
        o2 = _proj3d(0, 0, 0, yaw, pitch, cx, cy, sc)[:2]
        # Draw 3 basis vectors
        for vx, vy, vz, vcol, vlbl in [(1.4, 0, 0, "#38BDF8", "e1"), (0, 1.45, 0, "#34D399", "e2 (独立升维)"), (0, 0, 1.4, "#FACC15", "e3")]:
            p2 = _proj3d(vx, vy, vz, yaw, pitch, cx, cy, sc)[:2]
            arrow(canvas, o2[0], o2[1], p2[0], p2[1], 1.0, vcol, w=3.2, head=12.0, a=a_r)
            draw_en(canvas, vlbl, p2[0] + 10, p2[1] - 6, 16.5, vcol, a_r)
        # Animated 3-step vector chain reaching P!
        p1 = _proj3d(a_c, 0, 0, yaw, pitch, cx, cy, sc)[:2]
        p2 = _proj3d(a_c, 0, c_c, yaw, pitch, cx, cy, sc)[:2]
        p3 = _proj3d(a_c, b_c, c_c, yaw, pitch, cx, cy, sc)[:2]
        line(canvas, o2[0], o2[1], p1[0], p1[1], "#38BDF8", 0.70 * a_r, 2.4)
        line(canvas, p1[0], p1[1], p2[0], p2[1], "#FACC15", 0.70 * a_r, 2.4)
        line(canvas, p2[0], p2[1], p3[0], p3[1], "#34D399", 0.90 * a_r, 2.8)
        glow(canvas, p3[0], p3[1], 28, "#34D399", 0.65 * a_r)
        dot(canvas, p3[0], p3[1], 8.5, "#FFFFFF", a_r)
        draw_math(canvas, "P = a·e1 + b·e2 + c·e3（唯一坐标）", p3[0] - 12, p3[1] - 18, sz=17.5, c="#A7F3D0", bold=True, align=0.5, a=a_r)
        draw_text(canvas, "det([e1 e2 e3]) ≠ 0 → 覆盖全空间且分解坐标严格唯一", rx + rw * 0.5, ry + 566, 17.5, "#A7F3D0", True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#F87171", "#34D399")


# ---------------------------------------------------------------------------
# 7. oregon_4x4_homogeneous_shear (05_oregon c05_q2): Why 3x3 Locks Origin & 4x4 Shear Translates!
# ---------------------------------------------------------------------------

def _mech_oregon_homogeneous(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#F87171", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "3×3 线性矩阵：原点被死锁 (M·0 = 0)", "#F87171", "#FECACA", a_l)
        cx, cy = lx + lw * 0.5, ly + 318.0
        box(canvas, lx + 34, ly + 86, lw - 68, 420, 14, "#051020", 0.94 * a_l)
        line(canvas, lx + 64, cy, lx + lw - 64, cy, theme.ice, 0.25 * a_l, 1.5)
        line(canvas, cx, ly + 110, cx, ly + 480, theme.ice, 0.25 * a_l, 1.5)
        # Rotating & scaling triangle pinned at origin!
        ang = t * 1.15
        sc_t = 1.0 + 0.25 * math.sin(t * 2.1)
        tri_base = [(0, 0), (110, -25), (35, -110)]
        tri_rot = [(cx + (px * math.cos(ang) - py * math.sin(ang)) * sc_t, cy + (px * math.sin(ang) + py * math.cos(ang)) * sc_t) for px, py in tri_base]
        polygon(canvas, tri_rot, "#38BDF8", 0.26 * a_l)
        for i in range(3):
            line(canvas, tri_rot[i][0], tri_rot[i][1], tri_rot[(i + 1) % 3][0], tri_rot[(i + 1) % 3][1], "#38BDF8", a_l, 2.8)
        # Red lock pin on origin (0,0,0)
        glow(canvas, cx, cy, 28, "#EF4444", 0.55 * a_l)
        dot(canvas, cx, cy, 9.5, "#EF4444", a_l)
        draw_text(canvas, "原点 (0,0,0) 永远不动", cx + 16, cy + 28, 17.5, "#FCA5A5", True, a=a_l)
        draw_math(canvas, "旋转 + 缩放均可，但无法把 +t 写进 3×3 乘法", lx + lw * 0.5, ly + 554, sz=18.0, c="#FECACA", bold=True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#F87171", "#FECACA", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "4×4 齐次坐标：高维错切 = 平面平移！", "#34D399", "#A7F3D0", a_r)
        box(canvas, rx + 34, ry + 86, rw - 68, 420, 14, "#051020", 0.94 * a_r)
        ox, oy = rx + 188.0, ry + 452.0
        w1_y = ry + 224.0
        # Draw w=0 origin and w=1 elevated slice line!
        line(canvas, rx + 62, oy, rx + rw - 62, oy, "#64748B", 0.45 * a_r, 1.5)
        line(canvas, rx + 62, w1_y, rx + rw - 62, w1_y, "#34D399", 0.72 * a_r, 2.2)
        draw_en(canvas, "w = 0 (高维原点)", rx + 72, oy - 10, 15.5, "#94A3B8", a_r)
        draw_en(canvas, "w = 1 切片（我们的 3D 空间）", rx + 72, w1_y - 14, 16.5, "#6EE7B7", a_r)

        shear = 155.0 * (0.5 - 0.5 * math.cos(t * 1.45))
        # Shear rays from origin (ox, oy) passing through w=1 slice!
        p_left = (ox + shear, w1_y)
        p_right = (ox + 150.0 + shear, w1_y)
        polygon(canvas, [(ox, oy), p_left, p_right, (ox + 150.0, oy)], "#10B981", 0.16 * a_r)
        line(canvas, ox, oy, p_left[0], p_left[1], "#FACC15", 0.85 * a_r, 2.6)
        line(canvas, ox + 150.0, oy, p_right[0], p_right[1], "#FACC15", 0.65 * a_r, 2.0)
        # Sliding glowing object along w=1!
        box(canvas, p_left[0], w1_y - 54, 150, 54, 10, "#10B981", 0.88 * a_r)
        draw_math(canvas, "x' = x + t·1", p_left[0] + 75, w1_y - 21, sz=18.5, c="#FFFFFF", bold=True, align=0.5, a=a_r)
        arrow(canvas, ox, w1_y - 78, p_left[0], w1_y - 78, 1.0, "#FACC15", w=3.0, head=11.0, a=a_r)
        draw_en(canvas, f"+tx = +{int(shear)}", (ox + p_left[0]) * 0.5, w1_y - 92, 16.5, "#FEF08A", a_r, align=0.5)
        dot(canvas, ox, oy, 7.5, "#FACC15", a_r)
        draw_math(canvas, "平移 + 旋转 + 缩放 + 透视 = 全部统一为 4×4 矩阵连乘！", rx + rw * 0.5, ry + 554, sz=18.0, c="#A7F3D0", bold=True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#F87171", "#34D399")


# ---------------------------------------------------------------------------
# 8. oregon_matrix_order_3d (05_oregon c05_q4): Non-Commutative 3D Transform Order (R·T vs T·R)
# ---------------------------------------------------------------------------

def _mech_oregon_matrix_order(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    def _draw_square(cx: float, cy: float, ang: float, sz: float, col: str, a: float) -> None:
        pts = []
        for dx, dy in [(-sz, -sz), (sz, -sz), (sz, sz), (-sz, sz)]:
            rx_p = dx * math.cos(ang) - dy * math.sin(ang)
            ry_p = dx * math.sin(ang) + dy * math.cos(ang)
            pts.append((cx + rx_p, cy + ry_p))
        polygon(canvas, pts, col, 0.28 * a)
        for i in range(4):
            line(canvas, pts[i][0], pts[i][1], pts[(i + 1) % 4][0], pts[(i + 1) % 4][1], col, a, 2.8)
        # Direction arrow on top of object
        tx = cx + sz * 0.8 * math.cos(ang - math.pi * 0.5)
        ty = cy + sz * 0.8 * math.sin(ang - math.pi * 0.5)
        dot(canvas, tx, ty, 5.5, "#FEF08A", a)

    phase = (t * 0.55) % 2.4
    u1 = smooth(clamp(phase / 0.9))
    u2 = smooth(clamp((phase - 1.1) / 0.9))

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#34D399", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "正解 · 先旋转 R 后平移 T（T · R · P）", "#34D399", "#A7F3D0", a_l)
        ox, oy = lx + 170.0, ly + 340.0
        box(canvas, lx + 34, ly + 86, lw - 68, 430, 14, "#051020", 0.94 * a_l)
        line(canvas, lx + 64, oy, lx + lw - 64, oy, theme.ice, 0.25 * a_l, 1.4)
        line(canvas, ox, ly + 110, ox, ly + 490, theme.ice, 0.25 * a_l, 1.4)
        # Target viewport box at (ox + 260, oy)
        box(canvas, ox + 190, oy - 74, 140, 148, 12, "#10B981", 0.14 * a_l)
        box(canvas, ox + 190, oy - 74, 140, 148, 12, "#34D399", 0.72 * a_l, 1.8)
        draw_text(canvas, "相机可见视锥", ox + 260, oy - 86, 16.0, "#6EE7B7", True, align=0.5, a=a_l)
        # Step 1: rotate in place -> Step 2: translate cleanly into camera box!
        ang = u1 * (math.pi * 0.45)
        cur_x = ox + u2 * 260.0
        _draw_square(cur_x, oy, ang, 42.0, "#34D399", a_l)
        draw_text(canvas, "① 原地自转 80°  →  ② 沿轴精准落入视野中心", lx + lw * 0.5, ly + 558, 18.0, "#A7F3D0", True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#34D399", "#A7F3D0", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#F87171", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "错误 · 颠倒顺序先平移后旋转（R · T · P）", "#F87171", "#FECACA", a_r)
        ox, oy = rx + 170.0, ry + 390.0
        box(canvas, rx + 34, ry + 86, rw - 68, 430, 14, "#051020", 0.94 * a_r)
        line(canvas, rx + 64, oy, rx + rw - 64, oy, theme.ice, 0.25 * a_r, 1.4)
        line(canvas, ox, ry + 110, ox, ry + 490, theme.ice, 0.25 * a_r, 1.4)
        box(canvas, ox + 190, oy - 74, 140, 148, 12, "#64748B", 0.14 * a_r)
        box(canvas, ox + 190, oy - 74, 140, 148, 12, "#94A3B8", 0.55 * a_r, 1.5)
        # Step 1: translate out to R=260 -> Step 2: orbit wildly around origin!
        r_dist = u1 * 260.0
        ang = u2 * (-math.pi * 0.45)
        cur_x = ox + r_dist * math.cos(ang)
        cur_y = oy + r_dist * math.sin(ang)
        # Draw orbit arc
        if u2 > 0.02:
            arc_p = sk.Path()
            for k in range(28):
                ka = (k / 27.0) * ang
                ax, ay = ox + 260.0 * math.cos(ka), oy + 260.0 * math.sin(ka)
                arc_p.moveTo(ax, ay) if k == 0 else arc_p.lineTo(ax, ay)
            canvas.drawPath(arc_p, paint("#F87171", 0.72 * a_r, stroke=2.4))
        _draw_square(cur_x, cur_y, ang, 42.0, "#F87171", a_r)
        draw_text(canvas, "① 先移出 260  →  ② 绕原点公转甩飞出视野！", rx + rw * 0.5, ry + 558, 18.0, "#FECACA", True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#F87171", "#FECACA", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#34D399", "#F87171")


# ---------------------------------------------------------------------------
# 9. astro_cmb_standard_ruler (06_astro c06_q1): Acoustic Sound Horizon & Flat vs Curved Space Geodesics
# ---------------------------------------------------------------------------

def _mech_astro_cmb_ruler(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#38BDF8", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "宇宙标准尺 · 复合时刻声视界 r_s", "#38BDF8", "#BAE6FD", a_l)
        cx, cy = lx + lw * 0.5, ly + 318.0
        box(canvas, lx + 34, ly + 86, lw - 68, 420, 14, "#040B1A", 0.96 * a_l)
        # Expanding sound wave rings freezing at r_s!
        wave_u = clamp((t % 3.4) / 2.2)
        r_max = 152.0
        r_cur = r_max * smooth(wave_u)
        glow(canvas, cx, cy, r_cur + 28, "#F59E0B", 0.25 * a_l)
        for ri in range(1, 4):
            dot(canvas, cx, cy, r_cur * (ri / 3.0), "#38BDF8", (0.28 + 0.22 * ri) * a_l, stroke=2.4)
        dot(canvas, cx, cy, r_max, "#FACC15", 0.85 * a_l, stroke=2.6)
        dot(canvas, cx, cy, 12.0, "#F97316", a_l)
        arrow(canvas, cx, cy, cx + r_max, cy, 1.0, "#FEF08A", w=3.0, head=11.0, a=a_l)
        draw_math(canvas, "声视界 r_s ≈ 150 Mpc（已知物理尺长）", cx, cy + r_max + 36, sz=18.5, c="#FEF08A", bold=True, align=0.5, a=a_l)
        draw_text(canvas, "t = 38 万年光子退耦：声波瞬间冻结成 CMB 温差亮斑", lx + lw * 0.5, ly + 558, 17.5, "#BAE6FD", True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#38BDF8", "#BAE6FD", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "三大宇宙几何张角对比（实测 θ ≈ 1°）", "#34D399", "#A7F3D0", a_r)
        box(canvas, rx + 34, ry + 86, rw - 68, 430, 14, "#040B1A", 0.96 * a_r)
        # 3 rows: Closed (>1 deg), Flat (1 deg MATCH!), Open (<1 deg)
        geoms = [
            ("闭合宇宙 (正曲率)", "#F87171", 26.0, "光线内弯 → 视张角 > 1° (偏大)", False),
            ("平坦宇宙 (欧氏几何)", "#34D399", 0.0, "直线传播 → θ ≈ 1° (ℓ≈200 精准实证!)", True),
            ("开放宇宙 (负曲率)", "#A78BFA", -24.0, "光线外弯 → 视张角 < 1° (偏小)", False),
        ]
        for gi, (glbl, gcol, bend, gdesc, is_ok) in enumerate(geoms):
            gy = ry + 158 + gi * 128
            x_ruler, x_obs = rx + 106.0, rx + 368.0
            if is_ok:
                box(canvas, rx + 50, gy - 48, rw - 100, 100, 14, "#064E3B", 0.35 * a_r)
                box(canvas, rx + 50, gy - 48, rw - 100, 100, 14, "#34D399", 0.85 * a_r, 2.0)
            # Standard ruler vertical bar
            line(canvas, x_ruler, gy - 26, x_ruler, gy + 26, "#FACC15", a_r, 4.5)
            # Two light rays (top & bottom) curving by bend
            for sgn in (-1.0, 1.0):
                p = sk.Path()
                p.moveTo(x_ruler, gy + sgn * 26)
                p.quadTo((x_ruler + x_obs) * 0.5, gy + sgn * (13 + bend), x_obs, gy)
                canvas.drawPath(p, paint(gcol, 0.90 * a_r, stroke=2.6))
                # Moving photon along geodesic!
                pu = (t * 0.7 + gi * 0.33) % 1.0
                px_m = (1 - pu) ** 2 * x_ruler + 2 * (1 - pu) * pu * ((x_ruler + x_obs) * 0.5) + pu ** 2 * x_obs
                py_m = (1 - pu) ** 2 * (gy + sgn * 26) + 2 * (1 - pu) * pu * (gy + sgn * (13 + bend)) + pu ** 2 * gy
                dot(canvas, px_m, py_m, 4.5, "#FFFFFF", a_r)
            dot(canvas, x_obs, gy, 7.0, "#38BDF8", a_r)
            draw_text(canvas, glbl, x_obs + 20, gy - 8, 17.5, gcol, True, a=a_r)
            draw_math(canvas, gdesc, x_obs + 20, gy + 20, sz=15.0, c="#E2E8F0", a=a_r, maxw=228)
        draw_text(canvas, "实测第一峰稳稳落在 ℓ ≈ 200 → 宇宙空间曲率 Ω_k ≈ 0", rx + rw * 0.5, ry + 558, 17.5, "#A7F3D0", True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#38BDF8", "#34D399")


# ---------------------------------------------------------------------------
# 10. astro_baryon_spring_osc (06_astro c06_q3): Live Mass-on-Spring Acoustic Oscillator + Odd/Even Peaks
# ---------------------------------------------------------------------------

def _mech_astro_baryon_spring(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    def _draw_spring_osc(cx: float, top_y: float, eq_y: float, amp: float, heavy: bool, a: float) -> float:
        phase = t * 2.8
        ball_y = eq_y + amp * math.sin(phase)
        # Ceiling anchor (photon radiation pressure)
        line(canvas, cx - 58, top_y, cx + 58, top_y, "#38BDF8", a, 4.0)
        # Coiled spring path
        sp = sk.Path()
        sp.moveTo(cx, top_y)
        coils = 10
        for ci in range(1, coils):
            yy = mix(top_y + 12, ball_y - 26, ci / float(coils))
            xx = cx + (22.0 if ci % 2 == 0 else -22.0)
            sp.lineTo(xx, yy)
        sp.lineTo(cx, ball_y - 24)
        canvas.drawPath(sp, paint("#38BDF8", 0.92 * a, stroke=2.8))
        # Equilibrium dashed line
        line(canvas, cx - 80, eq_y, cx + 80, eq_y, "#FACC15", 0.50 * a, 1.5)
        # Oscillating plasma mass
        r_m = 34.0 if heavy else 26.0
        col_m = "#F59E0B" if heavy else "#38BDF8"
        glow(canvas, cx, ball_y, r_m + 18, col_m, 0.45 * a)
        dot(canvas, cx, ball_y, r_m, col_m, a)
        draw_en(canvas, "γ+重子" if heavy else "γ + b", cx, ball_y + 6, 14.5, "#020617", a, align=0.5)
        return ball_y

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#38BDF8", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "基础谐振：引力压缩(奇峰) vs 辐射反弹(偶峰)", "#38BDF8", "#BAE6FD", a_l)
        box(canvas, lx + 34, ly + 86, lw - 68, 430, 14, "#040B1A", 0.96 * a_l)
        by_cur = _draw_spring_osc(lx + 168, ly + 126, ly + 290, 96.0, heavy=False, a=a_l)
        # Live traced wave on right side of box
        wx0, ww = lx + 286, 300
        wp = sk.Path()
        for i in range(64):
            u = i / 63.0
            sx = wx0 + u * ww
            sy = ly + 290 + 96.0 * math.sin(t * 2.8 - u * 6.0)
            wp.moveTo(sx, sy) if i == 0 else wp.lineTo(sx, sy)
        canvas.drawPath(wp, paint("#38BDF8", 0.92 * a_l, stroke=3.0))
        line(canvas, lx + 194, by_cur, wx0, by_cur, "#FACC15", 0.55 * a_l, 1.5)
        draw_text(canvas, "↑ 偶峰：最大稀疏反弹", wx0 + 150, ly + 168, 16.5, "#93C5FD", True, align=0.5, a=a_l)
        draw_text(canvas, "↓ 奇峰：引力最大压缩", wx0 + 150, ly + 422, 16.5, "#FDE047", True, align=0.5, a=a_l)
        draw_text(canvas, "无额外重子负重时，上下振幅对称 → 奇偶峰等高", lx + lw * 0.5, ly + 558, 18.0, "#BAE6FD", True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#38BDF8", "#BAE6FD", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#F59E0B", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "加码重子 Ω_b：压缩更深，反弹受阻！", "#F59E0B", "#FEF08A", a_r)
        box(canvas, rx + 34, ry + 86, rw - 68, 430, 14, "#040B1A", 0.96 * a_r)
        # Equilibrium point shifts DOWN by +46px due to baryon gravity load!
        by_cur = _draw_spring_osc(rx + 168, ry + 126, ry + 336, 96.0, heavy=True, a=a_r)
        # Asymmetric squared power spectrum (Odd Peak 1 tall, Even Peak 2 suppressed!)
        wx0, base_y, ww = rx + 286, ry + 454, 300
        line(canvas, wx0, base_y, wx0 + ww, base_y, theme.ice, 0.55 * a_r, 2.0)
        pp = sk.Path()
        for i in range(64):
            u = i / 63.0
            sx = wx0 + u * ww
            p1 = 238.0 * math.exp(-((u - 0.28) / 0.12) ** 2)
            p2 = 104.0 * math.exp(-((u - 0.60) / 0.11) ** 2)
            p3 = 148.0 * math.exp(-((u - 0.86) / 0.10) ** 2)
            sy = base_y - (p1 + p2 + p3)
            pp.moveTo(sx, sy) if i == 0 else pp.lineTo(sx, sy)
        canvas.drawPath(pp, paint("#F59E0B", 0.95 * a_r, stroke=3.4))
        draw_text(canvas, "奇峰1 ↑↑", wx0 + ww * 0.28, base_y - 252, 16.5, "#FDE047", True, align=0.5, a=a_r)
        draw_text(canvas, "偶峰2 ↓", wx0 + ww * 0.60, base_y - 120, 16.5, "#FCA5A5", True, align=0.5, a=a_r)
        draw_text(canvas, "奇峰3 ↑", wx0 + ww * 0.86, base_y - 164, 16.5, "#FDE047", True, align=0.5, a=a_r)
        draw_text(canvas, "由第1/第2峰高度比可直接称出全宇宙重子占比 Ω_b", rx + rw * 0.5, ry + 558, 18.0, "#FEF08A", True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#F59E0B", "#FEF08A", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#38BDF8", "#F59E0B")


# ---------------------------------------------------------------------------
# 11. texas_quasar_light_cone (07_texas c07_q1): Relativistic Light-Crossing Causality R <= c*dt
# ---------------------------------------------------------------------------

def _mech_texas_light_cone(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    cyc = (t * 0.55) % 1.0
    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#F87171", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "巨大发光区（R >> c·Δt）：光信号传不过去", "#F87171", "#FECACA", a_l)
        cx, cy = lx + lw * 0.5, ly + 276.0
        box(canvas, lx + 34, ly + 86, lw - 68, 430, 14, "#040B1A", 0.96 * a_l)
        # Huge galaxy disk (r=148) with slowly rotating spiral arms vs tiny crawling light front!
        glow(canvas, cx, cy, 160, "#A78BFA", 0.25 * a_l)
        dot(canvas, cx, cy, 142, "#2E1065", 0.55 * a_l)
        dot(canvas, cx, cy, 142, "#A78BFA", 0.80 * a_l, stroke=2.0)
        for arm in range(3):
            sp = sk.Path()
            for k in range(28):
                ku = k / 27.0
                ang = t * 0.65 + arm * (2.0 * math.pi / 3.0) + ku * 2.8
                rr = 16.0 + ku * 122.0
                sx_a, sy_a = cx + rr * math.cos(ang), cy + rr * math.sin(ang)
                sp.moveTo(sx_a, sy_a) if k == 0 else sp.lineTo(sx_a, sy_a)
            canvas.drawPath(sp, paint("#C4B5FD", 0.48 * a_l, stroke=3.0))
        r_sig = 12.0 + 44.0 * cyc
        dot(canvas, cx, cy, r_sig, "#FACC15", a_l, stroke=3.4)
        draw_text(canvas, "c·Δt 仅走出一小步", cx, cy + 72, 16.5, "#FEF08A", True, align=0.5, a=a_l)
        draw_text(canvas, "边缘数万光年外收不到同步指令 → 光变曲线被严重抹平", lx + lw * 0.5, ly + 468, 17.0, "#FECACA", True, align=0.5, a=a_l)
        draw_math(canvas, "因果律极限：同步闪变区必满足 R ≤ c · Δt", lx + lw * 0.5, ly + 558, sz=19.0, c="#FCA5A5", bold=True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#F87171", "#FECACA", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "致密类星体（Δt ≈ 数天 → 仅太阳系大小）", "#34D399", "#A7F3D0", a_r)
        cx, cy = rx + rw * 0.5, ry + 240.0
        box(canvas, rx + 34, ry + 86, rw - 68, 430, 14, "#040B1A", 0.96 * a_r)
        # Compact core (r=44) completely swept by light wave -> sharp light curve spike below!
        flash = 0.5 + 0.5 * math.sin(t * 5.0)
        glow(canvas, cx, cy, 88 + 24 * flash, "#38BDF8", (0.45 + 0.35 * flash) * a_r)
        dot(canvas, cx, cy, 38, "#0284C7", a_r)
        dot(canvas, cx, cy, 38 * cyc + 14, "#FEF08A", (1.0 - cyc) * a_r, stroke=3.0)
        draw_math(canvas, "R ≤ c·(3天) ≈ 太阳系尺度", cx + 62, cy + 6, sz=17.5, c="#6EE7B7", bold=True, a=a_r)

        # Sharp synchronized light curve monitor at bottom of box
        mx0, my0, mw, mh = rx + 68, ry + 356, rw - 136, 126
        line(canvas, mx0, my0 + mh, mx0 + mw, my0 + mh, theme.ice, 0.5 * a_r, 1.8)
        lp = sk.Path()
        for i in range(64):
            u = i / 63.0
            sx = mx0 + u * mw
            v = 0.22 + 0.68 * (0.5 + 0.5 * math.sin(u * 12.0 - t * 4.0)) ** 3
            sy = my0 + mh - v * (mh - 12)
            lp.moveTo(sx, sy) if i == 0 else lp.lineTo(sx, sy)
        canvas.drawPath(lp, paint("#34D399", 0.95 * a_r, stroke=3.0))
        draw_text(canvas, "实测 3C 273 剧烈短周期光变（百倍银河系光度！）", rx + rw * 0.5, my0 + 18, 16.5, "#A7F3D0", True, align=0.5, a=a_r)
        draw_text(canvas, "太阳系体积释放百倍星系能量 → 唯超大质量黑洞可解释", rx + rw * 0.5, ry + 558, 17.5, "#A7F3D0", True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#F87171", "#34D399")


# ---------------------------------------------------------------------------
# 12. texas_accretion_disk_sim (07_texas c07_q2): Animated Relativistic Black Hole Accretion Disk + Jets
# ---------------------------------------------------------------------------

def _mech_texas_accretion(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#F59E0B", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "吸积盘物理引擎 · 引力势能转为炽热辐射", "#F59E0B", "#FEF08A", a_l)
        cx, cy = lx + lw * 0.5, ly + 318.0
        box(canvas, lx + 34, ly + 86, lw - 68, 430, 14, "#020612", 0.98 * a_l)

        # Twin vertical relativistic jets
        for sgn in (-1.0, 1.0):
            jp = grad_paint(cx, cy, cx, cy + sgn * 195, ["#38BDF8", "#0284C7"], 0.48 * a_l)
            jpath = sk.Path()
            jpath.moveTo(cx - 8, cy)
            jpath.lineTo(cx + 8, cy)
            jpath.lineTo(cx + 30, cy + sgn * 192)
            jpath.lineTo(cx - 30, cy + sgn * 192)
            jpath.close()
            canvas.drawPath(jpath, jp)
            traveling_pulse(canvas, cx, cy + sgn * 32, cx, cy + sgn * 185, t, "#BAE6FD", speed=1.4, phase=0.0 if sgn > 0 else 0.5, a=a_l)

        # Tilted glowing elliptical accretion disk rings + vivid swirling plasma clumps!
        for ri, (rx_r, ry_r, col_r) in enumerate([(212, 62, "#9A3412"), (166, 48, "#EA580C"), (120, 36, "#F59E0B"), (80, 24, "#FEF08A")]):
            ov = sk.Rect.MakeXYWH(cx - rx_r, cy - ry_r, rx_r * 2, ry_r * 2)
            pulse_r = 0.28 + 0.14 * math.sin(t * 3.2 + ri)
            canvas.drawOval(ov, paint(col_r, pulse_r * a_l, stroke=16.0))
            canvas.drawOval(ov, paint(col_r, 0.90 * a_l, stroke=3.2))
            spd = 1.2 + ri * 1.25
            for k in range(6):
                ang = t * spd + k * (2 * math.pi / 6.0) + ri
                px_p = cx + rx_r * math.cos(ang)
                py_p = cy + ry_r * math.sin(ang)
                glow(canvas, px_p, py_p, 18.0, col_r, 0.48 * a_l)
                dot(canvas, px_p, py_p, 6.5 + (3 - ri) * 0.7, "#FFFFFF" if ri == 3 else "#FEF08A", a_l)

        # Pitch-black Event Horizon + blazing photon ring
        glow(canvas, cx, cy, 56, "#FACC15", 0.55 * a_l)
        dot(canvas, cx, cy, 38, "#000000", a_l)
        dot(canvas, cx, cy, 40, "#FEF08A", a_l, stroke=2.4)
        draw_text(canvas, "黑洞视界本身漆黑 → 耀眼光芒来自视界外高温吸积盘！", lx + lw * 0.5, ly + 558, 17.5, "#FEF08A", True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#F59E0B", "#FEF08A", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "质能转化率对比（E = η · m c²）", "#34D399", "#A7F3D0", a_r)
        box(canvas, rx + 34, ry + 86, rw - 68, 430, 14, "#051020", 0.96 * a_r)

        u_bar = smooth(clamp((t - b1_s) / 1.8))
        bars = [
            ("化学燃烧（煤炭/火箭）", "0.0000001%", 0.02, "#64748B", "仅改变化学键"),
            ("恒星氢核聚变（太阳）", "0.7%", 0.08, "#38BDF8", "4H → ⁴He 质量亏损 0.7%"),
            ("史瓦西不转黑洞吸积", "10.0%", 0.42, "#F59E0B", "超太阳核聚变 14 倍"),
            ("克尔高速自旋黑洞吸积", "42.0%", 0.96, "#34D399", "宇宙最高效稳定发光引擎！"),
        ]
        for bi, (lbl, pct, frac, bcol, note) in enumerate(bars):
            by = ry + 114 + bi * 96
            draw_text(canvas, lbl, rx + 58, by + 22, 18.0, "#F8FAFC", True, a=a_r)
            draw_math(canvas, pct, rx + rw - 58, by + 22, sz=20.0, c=bcol, bold=True, align=1.0, a=a_r)
            box(canvas, rx + 58, by + 34, rw - 116, 26, 13, "#0B1B30", a_r)
            fw = max(14.0, (rw - 116) * frac * u_bar)
            box(canvas, rx + 58, by + 34, fw, 26, 13, bcol, 0.92 * a_r)
            draw_text(canvas, note, rx + 58, by + 80, 15.5, theme.ice, False, a=a_r)

        draw_math(canvas, "极少量坠落物质即可点亮百倍整座银河系的光芒", rx + rw * 0.5, ry + 558, sz=18.0, c="#A7F3D0", bold=True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#F59E0B", "#34D399")


# ---------------------------------------------------------------------------
# 13. bio_habitat_grain_sim (08_bio c08_q1): Live 2D Forest Patch Mosaic (Wren vs Red-Tailed Hawk!)
# ---------------------------------------------------------------------------

def _mech_bio_habitat_grain(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    patch_cols = ["#065F46", "#166534", "#0F766E", "#3F6212", "#14532D", "#115E59"]

    def _draw_mosaic(mx: float, my: float, mw: float, mh: float, a: float) -> None:
        cols_n, rows_n = 5, 4
        cw, ch = mw / cols_n, mh / rows_n
        for r in range(rows_n):
            for c in range(cols_n):
                pc = patch_cols[(r * 3 + c * 2) % len(patch_cols)]
                box(canvas, mx + c * cw + 2, my + r * ch + 2, cw - 4, ch - 4, 8, pc, 0.72 * a)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#FBBF24", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "粗粒感知 · 卡罗来纳鹪鹩（活动 << 斑块）", "#FBBF24", "#FEF08A", a_l)
        mx, my, mw, mh = lx + 36, ly + 92, lw - 72, 392
        _draw_mosaic(mx, my, mw, mh, a_l)
        # Highlight ONE single forest patch where tiny wren hops locally with pulsing territory radar + trail!
        px0, py0, pw0, ph0 = mx + mw * 0.4, my + mh * 0.25, mw * 0.2, mh * 0.25
        box(canvas, px0, py0, pw0, ph0, 8, "#FACC15", a_l, 3.0)
        rip_w = (t * 0.75) % 1.0
        dot(canvas, px0 + pw0 * 0.5, py0 + ph0 * 0.5, 16 + 44 * rip_w, "#FACC15", (1.0 - rip_w) * 0.70 * a_l, stroke=2.6)
        wp_t = sk.Path()
        for k in range(28):
            tk = t - k * 0.06
            tx_w = px0 + pw0 * 0.5 + 34.0 * math.cos(tk * 2.1)
            ty_w = py0 + ph0 * 0.5 + 28.0 * math.sin(tk * 3.1)
            wp_t.moveTo(tx_w, ty_w) if k == 0 else wp_t.lineTo(tx_w, ty_w)
        canvas.drawPath(wp_t, paint("#FDE047", 0.78 * a_l, stroke=3.0))
        wx = px0 + pw0 * 0.5 + 34.0 * math.cos(t * 2.1)
        wy = py0 + ph0 * 0.5 + 28.0 * math.sin(t * 3.1)
        glow(canvas, wx, wy, 26, "#FACC15", 0.72 * a_l)
        dot(canvas, wx, wy, 9.5, "#FFFFFF", a_l)
        draw_text(canvas, "小鸟领地（仅限 1 块林地）", px0 + pw0 * 0.5, py0 - 12, 16.5, "#FEF08A", True, align=0.5, a=a_l)
        draw_text(canvas, "同一片森林：小鸟终身停留单一斑块 → 环境颗粒极粗", lx + lw * 0.5, ly + 542, 18.0, "#FEF08A", True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#FBBF24", "#FEF08A", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "细粒感知 · 红尾鹰（活动 >> 斑块）", "#34D399", "#A7F3D0", a_r)
        mx, my, mw, mh = rx + 36, ry + 92, rw - 72, 392
        _draw_mosaic(mx, my, mw, mh, a_r)
        # Wide figure-8 gliding trail across 12+ patches!
        tp = sk.Path()
        for k in range(56):
            ang = t * 1.15 - k * 0.075
            hx = mx + mw * 0.5 + (mw * 0.39) * math.sin(ang)
            hy = my + mh * 0.5 + (mh * 0.36) * math.sin(ang * 2.0) * 0.85
            tp.moveTo(hx, hy) if k == 0 else tp.lineTo(hx, hy)
        canvas.drawPath(tp, paint("#38BDF8", 0.72 * a_r, stroke=3.2))
        hx0 = mx + mw * 0.5 + (mw * 0.39) * math.sin(t * 1.15)
        hy0 = my + mh * 0.5 + (mh * 0.36) * math.sin(t * 2.30) * 0.85
        glow(canvas, hx0, hy0, 26, "#38BDF8", 0.65 * a_r)
        dot(canvas, hx0, hy0, 10.5, "#FFFFFF", a_r)
        draw_text(canvas, "红尾鹰高空巡航（跨 10+ 斑块）", hx0, hy0 - 18, 16.0, "#BAE6FD", True, align=0.5, a=a_r)
        draw_text(canvas, "老鹰轻松飞跃整片嵌合生境 → 感知为均匀细粒环境", rx + rw * 0.5, ry + 542, 18.0, "#A7F3D0", True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#FBBF24", "#34D399")


# ---------------------------------------------------------------------------
# 14. bbn_deuterium_reaction_sim (09_astro_bbn c09_q1): Live Nuclear Reaction Chamber + Steep D/H Curve
# ---------------------------------------------------------------------------

def _mech_bbn_deuterium(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#38BDF8", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "早期核反应炉（t ≈ 3 min）：重子越密氘越少", "#38BDF8", "#BAE6FD", a_l)
        # Top chamber: Low baryon density -> plenty of D survives; Bottom chamber: High baryon density -> burns into He-4!
        for ci, (cy0, lbl, col_c, dense) in enumerate([(ly + 92, "低重子密度 η（碰撞稀少 → 大量氘 D 幸存）", "#38BDF8", False), (ly + 318, "高重子密度 η（剧烈碰撞 → 氘几乎全烧成 ⁴He！）", "#F97316", True)]):
            bx, bw, bh = lx + 34, lw - 68, 200
            box(canvas, bx, cy0, bw, bh, 14, "#040C1D", 0.96 * a_l)
            box(canvas, bx, cy0, bw, bh, 14, col_c, 0.55 * a_l, 1.6)
            draw_text(canvas, lbl, bx + 18, cy0 + 28, 16.5, col_c, True, a=a_l)
            n_p = 14 if dense else 7
            for k in range(n_p):
                px = bx + 42 + ((k * 73 + int(t * (95 if dense else 48) * (1 if k % 2 == 0 else -1))) % int(bw - 84))
                py = cy0 + 62 + ((k * 41 + int(t * (65 if dense else 32) * (1 if k % 3 == 0 else -1))) % int(bh - 86))
                if dense and k < 9:
                    # He-4 cluster (4 tightly fused nucleons!)
                    dot(canvas, px - 5, py - 4, 6.5, "#34D399", a_l)
                    dot(canvas, px + 5, py - 4, 6.5, "#38BDF8", a_l)
                    dot(canvas, px - 5, py + 5, 6.5, "#38BDF8", a_l)
                    dot(canvas, px + 5, py + 5, 6.5, "#34D399", a_l)
                else:
                    # Fragile Deuterium pair (p + n)!
                    glow(canvas, px, py, 16, "#FACC15", 0.35 * a_l)
                    dot(canvas, px - 5, py, 6.5, "#F97316", a_l)
                    dot(canvas, px + 5, py, 6.5, "#FACC15", a_l)
        draw_text(canvas, "黄橙双球 = 脆弱氘核 D    蓝绿四球 = 稳定氦核 ⁴He", lx + lw * 0.5, ly + 558, 17.5, "#BAE6FD", True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#38BDF8", "#BAE6FD", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "陡峭重子秤：测准 D/H 直接锁定 Ω_B h²", "#34D399", "#A7F3D0", a_r)
        px, py, pw, ph = rx + 62, ry + 96, rw - 98, 396
        box(canvas, px, py, pw, ph, 14, "#040C1D", 0.96 * a_r)
        line(canvas, px, py + ph, px + pw, py + ph, theme.ice, 0.65 * a_r, 2.0)
        line(canvas, px, py, px, py + ph, theme.ice, 0.65 * a_r, 2.0)
        # Steep D/H curve + flat He-4 curve
        p_d, p_h = sk.Path(), sk.Path()
        for i in range(64):
            u = i / 63.0
            sx = px + u * pw
            vd = clamp(0.90 * math.exp(-3.1 * u) + 0.06, 0.05, 0.94)
            vh = clamp(0.45 + 0.16 * math.log1p(u * 4.5) / math.log(5.5), 0.1, 0.9)
            p_d.moveTo(sx, py + (1 - vd) * ph) if i == 0 else p_d.lineTo(sx, py + (1 - vd) * ph)
            p_h.moveTo(sx, py + (1 - vh) * ph) if i == 0 else p_h.lineTo(sx, py + (1 - vh) * ph)
        canvas.drawPath(p_d, paint("#38BDF8", 0.96 * a_r, stroke=3.6))
        canvas.drawPath(p_h, paint("#A78BFA", 0.85 * a_r, stroke=2.8))
        # Animated vertical CMB crosshair locking onto u=0.58!
        scan_u = 0.58 + 0.08 * math.sin(t * 2.2) * (1.0 - smooth(clamp((t - b1_s) / 2.2)))
        vx = px + scan_u * pw
        vd_s = clamp(0.90 * math.exp(-3.1 * scan_u) + 0.06, 0.05, 0.94)
        vy = py + (1 - vd_s) * ph
        line(canvas, vx, py + 8, vx, py + ph, "#34D399", 0.85 * a_r, 2.4)
        glow(canvas, vx, vy, 24, "#FACC15", 0.65 * a_r)
        dot(canvas, vx, vy, 7.5, "#FFFFFF", a_r)
        box(canvas, vx - 110, vy - 54, 224, 34, 10, "#064E3B", 0.94 * a_r)
        draw_math(canvas, "Ω_B h² ≈ 0.022 (D/H 精准定标)", vx + 2, vy - 31, sz=15.0, c="#A7F3D0", bold=True, align=0.5, a=a_r)
        # Legend top-right (clear!)
        draw_math(canvas, "— 氘氢比 D/H（斜率极陡）", px + pw - 16, py + 32, sz=15.5, c="#38BDF8", bold=True, align=1.0, a=a_r)
        draw_math(canvas, "— ⁴He 质量比（变化平缓）", px + pw - 16, py + 60, sz=15.5, c="#A78BFA", bold=True, align=1.0, a=a_r)
        draw_math(canvas, "重子密度 η (Ω_B h²)", px + pw * 0.5, py + ph + 32, sz=17.0, c=theme.ice, align=0.5, a=a_r)
        draw_text(canvas, "斜率越陡误差放大越小 → 氘是宇宙最灵敏的重子秤", rx + rw * 0.5, ry + 558, 17.5, "#A7F3D0", True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#38BDF8", "#34D399")


# ---------------------------------------------------------------------------
# 15. ai_xor_space_warp_sim (10_ai_nn c10_q1): SHOWSTOPPER — Sweeping Perceptron vs Live Space Warping MLP!
# ---------------------------------------------------------------------------

def _mech_ai_xor_warp(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#F87171", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "单层感知机：直尺旋转 360° 永远切不开", "#F87171", "#FECACA", a_l)
        cx, cy = lx + lw * 0.5, ly + 312.0
        box(canvas, lx + 34, ly + 86, lw - 68, 426, 14, "#051020", 0.96 * a_l)
        # 2D square grid
        g_s = 128.0
        for g in (-1, 0, 1):
            line(canvas, cx - g_s * 1.25, cy + g * g_s, cx + g_s * 1.25, cy + g * g_s, theme.ice, 0.14 * a_l, 1.0)
            line(canvas, cx + g * g_s, cy - g_s * 1.25, cx + g * g_s, cy + g_s * 1.25, theme.ice, 0.14 * a_l, 1.0)

        # Sweeping rotating straight decision line trying every angle!
        ang = t * 1.25
        nx_l, ny_l = math.cos(ang), math.sin(ang)
        dx_l, dy_l = -ny_l * 195.0, nx_l * 195.0
        shift = 34.0 * math.sin(t * 0.9)
        lcx, lcy = cx + nx_l * shift, cy + ny_l * shift
        line(canvas, lcx - dx_l, lcy - dy_l, lcx + dx_l, lcy + dy_l, "#F87171", 0.30 * a_l, 10.0)
        line(canvas, lcx - dx_l, lcy - dy_l, lcx + dx_l, lcy + dy_l, "#FCA5A5", a_l, 3.2)

        # 4 XOR corner points
        pts_xor = [(-1, 1, "0", "#38BDF8", "(0,0)"), (1, -1, "0", "#38BDF8", "(1,1)"), (-1, -1, "1", "#F97316", "(0,1)"), (1, 1, "1", "#F97316", "(1,0)")]
        for ux, uy, lbl, pcol, coord in pts_xor:
            px, py = cx + ux * g_s * 0.78, cy + uy * g_s * 0.78
            glow(canvas, px, py, 24, pcol, 0.45 * a_l)
            dot(canvas, px, py, 16, pcol, a_l)
            draw_en(canvas, lbl, px, py + 6, 18.0, "#020617", a_l, align=0.5)
            draw_en(canvas, coord, px, py + 34, 15.0, pcol, a_l, align=0.5)

        draw_text(canvas, "无论怎么旋转平移直线，最高仅切对 3/4 点（上限 75%）", lx + lw * 0.5, ly + 558, 17.5, "#FECACA", True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#F87171", "#FECACA", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "MLP 隐藏层：实时折叠空间 → 一刀切开！", "#34D399", "#A7F3D0", a_r)
        cx, cy = rx + rw * 0.5, ry + 312.0
        box(canvas, rx + 34, ry + 86, rw - 68, 426, 14, "#051020", 0.96 * a_r)

        # Smooth physical space-warp factor w_u oscillating smoothly from 0 -> 1 and holding!
        w_u = smooth(clamp((t - b1_s) / 2.4))
        w_pulse = clamp(w_u + 0.08 * math.sin(t * 2.2) * w_u, 0.0, 1.0)
        g_s = 116.0

        def _warp_pt(u: float, v: float, wu: float) -> tuple[float, float]:
            # Map raw (u, v) in [0,1]^2 smoothly to hidden space (h1=OR, h2=NAND)
            h1 = clamp(u + v, 0.0, 1.0)  # (0,0)->0, (0,1),(1,0),(1,1)->1
            h2 = clamp(1.0 - max(0.0, u + v - 1.0), 0.0, 1.0)  # (1,1)->0, others->1
            mu = mix(u, h1, wu)
            mv = mix(v, h2, wu)
            return cx + (mu - 0.5) * 2.0 * g_s, cy - (mv - 0.5) * 2.0 * g_s

        # Draw warped coordinate mesh lines!
        for k in range(7):
            f = k / 6.0
            ph, pv = sk.Path(), sk.Path()
            for j in range(19):
                g = j / 18.0
                xh, yh = _warp_pt(g, f, w_pulse)
                xv, yv = _warp_pt(f, g, w_pulse)
                ph.moveTo(xh, yh) if j == 0 else ph.lineTo(xh, yh)
                pv.moveTo(xv, yv) if j == 0 else pv.lineTo(xv, yv)
            canvas.drawPath(ph, paint("#38BDF8", 0.24 * a_r, stroke=1.4))
            canvas.drawPath(pv, paint("#A78BFA", 0.24 * a_r, stroke=1.4))

        # Crisp emerald linear decision hyperplane slicing cleanly between class 0 and class 1!
        if w_u > 0.45:
            la = clamp((w_u - 0.45) / 0.45) * a_r
            p_a = (cx - g_s * 1.15, cy - g_s * 0.12)
            p_b = (cx + g_s * 0.12, cy + g_s * 1.15)
            # In hidden space: (0,1) & (1,0) -> (1,1) top-right! (0,0)->(0,1) top-left, (1,1)->(1,0) bottom-right!
            # So diagonal separating (1,1) from {(0,1),(1,0)} goes from (0.25, 1.15) to (1.15, 0.25)!
            pa = (cx - g_s * 0.45, cy - g_s * 1.28)
            pb = (cx + g_s * 1.28, cy + g_s * 0.45)
            line(canvas, pa[0], pa[1], pb[0], pb[1], "#10B981", 0.30 * la, 12.0)
            line(canvas, pa[0], pa[1], pb[0], pb[1], "#34D399", la, 3.6)

        pts_m = [(0.0, 0.0, "0", "#38BDF8", "(0,0)"), (1.0, 1.0, "0", "#38BDF8", "(1,1)"), (0.0, 1.0, "1", "#F97316", "(0,1)"), (1.0, 0.0, "1", "#F97316", "(1,0)")]
        for u, v, lbl, pcol, coord in pts_m:
            px, py = _warp_pt(u, v, w_pulse)
            lbl_dx, lbl_dy = 0.0, 34.0
            if u == 0.0 and v == 1.0:
                px -= 22.0 * w_pulse
                lbl_dx, lbl_dy = -26.0 * w_pulse, -24.0 * w_pulse
            elif u == 1.0 and v == 0.0:
                py += 22.0 * w_pulse
                lbl_dx, lbl_dy = 26.0 * w_pulse, 36.0
            glow(canvas, px, py, 24, pcol, 0.48 * a_r)
            dot(canvas, px, py, 16, pcol, a_r)
            draw_en(canvas, lbl, px, py + 6, 18.0, "#020617", a_r, align=0.5)
            draw_en(canvas, coord, px + lbl_dx, py + lbl_dy, 14.5, pcol, a_r, align=0.5)

        draw_text(canvas, "非线性隐藏层把 (0,1) 与 (1,0) 叠到右上角 → 单直线 100% 切开！", rx + rw * 0.5, ry + 558, 17.5, "#A7F3D0", True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#F87171", "#34D399")


# ---------------------------------------------------------------------------
# 16. ai_backprop_network_sim (10_ai_nn c10_q3): Full-Stage Animated 4-Layer Neural Network Forward & Backprop!
# ---------------------------------------------------------------------------

def _mech_ai_backprop(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_all = intro(t, 0.0, 0.32)
    is_b1 = t >= b1_s
    _, outer_a, act_i, cue_p = _compute_5plus1(t, bt, dur)

    # Top full-width live neural network graph (1340 x 430) + Bottom Beat 0 / Beat 1 synchronized formula cards!
    top_rect = (STAGE_X, STAGE_Y, STAGE_W, 434.0)
    box(canvas, *top_rect, 20, "#051020", 0.96 * a_all)
    box(canvas, *top_rect, 20, "#F59E0B" if is_b1 else "#38BDF8", 0.72 * a_all, 2.2)
    mode_lbl = "反向传播阶段（Backprop）：梯度 δ 从 Loss 逐层右→左精准分摊并更新权重" if is_b1 else "前向传播阶段（Forward）：信号左→右逐层激活并缓存中间值 a^(l)"
    _badge(canvas, STAGE_X + 24, STAGE_Y + 18, mode_lbl, "#F59E0B" if is_b1 else "#38BDF8", "#FEF08A" if is_b1 else "#BAE6FD", a_all)

    layers = [3, 4, 4, 2]
    layer_names = ["输入层 x", "隐藏层 h^(1)", "隐藏层 h^(2)", "输出 & 损失 L"]
    lx_xs = [STAGE_X + 166, STAGE_X + 464, STAGE_X + 762, STAGE_X + 1060]
    coords: list[list[tuple[float, float]]] = []
    for li, n_nd in enumerate(layers):
        ys = [STAGE_Y + 244 + (ni - (n_nd - 1) * 0.5) * 74.0 for ni in range(n_nd)]
        coords.append([(lx_xs[li], yy) for yy in ys])
        draw_text(canvas, layer_names[li], lx_xs[li], STAGE_Y + 412, 17.5, "#FDE047" if (is_b1 and li == 3) else theme.ice, True, align=0.5, a=a_all)

    # Edges with live directional pulses (cyan forward in Beat 0, amber-gold backward in Beat 1 + thickness update!)
    for li in range(len(layers) - 1):
        for i, p1 in enumerate(coords[li]):
            for j, p2 in enumerate(coords[li + 1]):
                w_var = 1.6 + 1.4 * abs(math.sin(i * 1.7 + j * 2.3 + (t * 2.2 if is_b1 else 0.0)))
                e_col = "#F59E0B" if is_b1 else "#38BDF8"
                line(canvas, p1[0], p1[1], p2[0], p2[1], e_col, (0.34 if is_b1 else 0.25) * a_all, w_var)
                if (i + j) % 2 == 0:
                    if not is_b1:
                        traveling_pulse(canvas, p1[0], p1[1], p2[0], p2[1], t, "#38BDF8", speed=0.95, phase=(li * 0.32 + i * 0.17), a=a_all)
                    else:
                        traveling_pulse(canvas, p2[0], p2[1], p1[0], p1[1], t, "#FACC15", speed=1.10, phase=((2 - li) * 0.32 + j * 0.19), a=a_all)

    # Neurons lighting up dynamically
    for li, pts in enumerate(coords):
        for ni, (nx, ny) in enumerate(pts):
            ncol = "#F59E0B" if (is_b1 and li >= 1) else ("#34D399" if li == 3 else "#38BDF8")
            pulse = 0.5 + 0.5 * math.sin(t * 4.2 - li * (1.2 if not is_b1 else -1.2) + ni)
            glow(canvas, nx, ny, 26, ncol, 0.32 * pulse * a_all)
            dot(canvas, nx, ny, 16, "#08182E", a_all)
            dot(canvas, nx, ny, 16, ncol, a_all, stroke=2.6)
            tag = "L" if li == 3 else ("δ" if is_b1 else "a")
            draw_en(canvas, tag, nx, ny + 6, 15.5, "#FFFFFF", a_all, align=0.5)

    # Bottom dual formula cards with 5+1 cues
    b_l = (STAGE_X, STAGE_Y + 454, 622.0, 222.0)
    b_r = (STAGE_X + 646, STAGE_Y + 454, 622.0, 222.0)
    lc = (b_l[0] + 22, b_l[1] + b_l[3] - 58, b_l[2] - 44, 42)
    rc = (b_r[0] + 22, b_r[1] + b_r[3] - 58, b_r[2] - 44, 42)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)

    _card_frame(canvas, b_l, theme, "#38BDF8", active=(act_i == 0), a=a_all)
    draw_math(canvas, "① 前向缓存：z^(l) = W^(l)·a^(l-1) + b^(l)", b_l[0] + 28, b_l[1] + 54, sz=22.0, c="#BAE6FD", bold=True, a=a_all)
    draw_text(canvas, "逐层算损失 L，并在显存留存每层激活值供反推求导使用", b_l[0] + 28, b_l[1] + 104, 18.5, "#E2E8F0", False, a=a_all)
    _cue_strip(canvas, lc, ep["answer_beats"][0]["highlight_text"], "#38BDF8", "#BAE6FD", a_all)

    if a_r > 0.01:
        _card_frame(canvas, b_r, theme, "#F59E0B", active=(act_i == 1), a=a_r)
        draw_math(canvas, "② 链式法则：∂L/∂W^(l) = δ^(l) · (a^(l-1))^T", b_r[0] + 28, b_r[1] + 54, sz=22.0, c="#FEF08A", bold=True, a=a_r)
        draw_text(canvas, "上游误差 × 局部导数，一次反向遍历同步算出百万权重更新方向", b_r[0] + 28, b_r[1] + 104, 18.5, "#E2E8F0", False, a=a_r)
        _cue_strip(canvas, rc, ep["answer_beats"][1]["highlight_text"], "#F59E0B", "#FEF08A", a_r)

    _apply_dual_cues(canvas, theme, b_l, b_r, lc, rc, t, dur, bt, a_all, a_r, "#38BDF8", "#F59E0B")


# ---------------------------------------------------------------------------
# 17. physics_displacement_vs_path (11_nankai_physics c11_q1): Live Particle Kinematics (|Δr| vs Δs)
# ---------------------------------------------------------------------------

def _mech_physics_displacement(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#34D399", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "相等条件 · 单向直线无折返（|Δr| = Δs）", "#34D399", "#A7F3D0", a_l)
        bx, by, bw, bh = lx + 34, ly + 86, lw - 68, 426
        box(canvas, bx, by, bw, bh, 14, "#051020", 0.96 * a_l)
        u_m = smooth((t * 0.36) % 1.0)
        x0, x1, y_tr = bx + 74.0, bx + bw - 74.0, by + 186.0
        cx_p = mix(x0, x1, u_m)
        line(canvas, x0, y_tr, x1, y_tr, theme.ice, 0.28 * a_l, 4.0)
        # Path trail & displacement vector coincide!
        line(canvas, x0, y_tr + 10, cx_p, y_tr + 10, "#FACC15", a_l, 5.0)
        arrow(canvas, x0, y_tr - 10, cx_p, y_tr - 10, 1.0, "#34D399", w=4.0, head=13.0, a=a_l)
        dot(canvas, x0, y_tr, 8.0, "#FFFFFF", a_l)
        glow(canvas, cx_p, y_tr, 24, "#34D399", 0.65 * a_l)
        dot(canvas, cx_p, y_tr, 10.5, "#34D399", a_l)
        draw_text(canvas, "起点 A", x0, y_tr + 42, 16.5, "#E2E8F0", True, align=0.5, a=a_l)
        draw_text(canvas, "质点 P", cx_p, y_tr - 32, 16.5, "#A7F3D0", True, align=0.5, a=a_l)
        # Live digital odometers
        dist_m = 12.0 * u_m
        box(canvas, bx + 42, by + 286, 232, 92, 12, "#064E3B", 0.55 * a_l)
        draw_math(canvas, f"|Δr| = {dist_m:.1f} m", bx + 158, by + 344, sz=24.0, c="#6EE7B7", bold=True, align=0.5, a=a_l)
        box(canvas, bx + bw - 274, by + 286, 232, 92, 12, "#451A03", 0.65 * a_l)
        draw_math(canvas, f"Δs = {dist_m:.1f} m", bx + bw - 158, by + 344, sz=24.0, c="#FDE047", bold=True, align=0.5, a=a_l)
        draw_text(canvas, "位移箭头与轨迹完全重合 → 大小时刻严格相等", lx + lw * 0.5, ly + 558, 18.0, "#A7F3D0", True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#34D399", "#A7F3D0", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#F59E0B", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "严格不等 · 曲线或闭合绕圈（|Δr| < Δs）", "#F59E0B", "#FEF08A", a_r)
        bx, by, bw, bh = rx + 34, ry + 86, rw - 68, 426
        box(canvas, bx, by, bw, bh, 14, "#051020", 0.96 * a_r)
        # Animated particle moving around a closed elliptical track returning to A!
        u_loop = (t * 0.30) % 1.0
        ocx, ocy, arx, ary = bx + bw * 0.5, by + 184.0, 178.0, 96.0
        # Background track oval
        canvas.drawOval(sk.Rect.MakeXYWH(ocx - arx, ocy - ary, arx * 2, ary * 2), paint(theme.ice, 0.22 * a_r, stroke=3.0))
        # Glowing traveled arc trail Δs
        n_arc = max(2, int(u_loop * 64))
        ap = sk.Path()
        sx0, sy0 = ocx - arx, ocy
        cur_x, cur_y = sx0, sy0
        for k in range(n_arc + 1):
            ang = math.pi + (k / 64.0) * 2.0 * math.pi
            px, py = ocx + arx * math.cos(ang), ocy + ary * math.sin(ang)
            ap.moveTo(px, py) if k == 0 else ap.lineTo(px, py)
            cur_x, cur_y = px, py
        canvas.drawPath(ap, paint("#FACC15", 0.95 * a_r, stroke=4.2))
        # Straight chord displacement vector |Δr| from A to current P!
        chord_px = math.hypot(cur_x - sx0, cur_y - sy0)
        if chord_px > 10.0:
            arrow(canvas, sx0, sy0, cur_x, cur_y, 1.0, "#38BDF8", w=3.6, head=12.0, a=a_r)
        dot(canvas, sx0, sy0, 8.0, "#FFFFFF", a_r)
        glow(canvas, cur_x, cur_y, 24, "#FACC15", 0.65 * a_r)
        dot(canvas, cur_x, cur_y, 10.5, "#38BDF8", a_r)
        draw_text(canvas, "起点 A", sx0 - 12, sy0 + 30, 15.5, "#E2E8F0", True, align=1.0, a=a_r)

        dr_m = (chord_px / (2.0 * arx)) * 12.0
        ds_m = u_loop * 26.8
        box(canvas, bx + 42, by + 306, 232, 86, 12, "#0C4A6E", 0.65 * a_r)
        draw_math(canvas, f"|Δr| = {dr_m:.1f} m", bx + 158, by + 360, sz=24.0, c="#7DD3FC", bold=True, align=0.5, a=a_r)
        box(canvas, bx + bw - 274, by + 306, 232, 86, 12, "#451A03", 0.65 * a_r)
        draw_math(canvas, f"Δs = {ds_m:.1f} m", bx + bw - 158, by + 360, sz=24.0, c="#FDE047", bold=True, align=0.5, a=a_r)
        draw_text(canvas, "绕回起点瞬间 |Δr| 归零，但真实路程 Δs 持续累加！", rx + rw * 0.5, ry + 558, 18.0, "#FEF08A", True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#F59E0B", "#FEF08A", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#34D399", "#F59E0B")


# ---------------------------------------------------------------------------
# 18a. gd_parabola_regimes_sim (12_grad_descent c12_q1): 3 Live Gradient Descent Regimes Side-by-Side!
# ---------------------------------------------------------------------------

def _mech_gd_regimes(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_all = intro(t, 0.0, 0.32)
    a_b1 = intro(t, max(0.0, b1_s - 0.08), 0.32)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    # Top derivation ribbon (Beat 0) + Bottom 3 synchronized animated parabola bowls (Beat 1)!
    top_r = (STAGE_X, STAGE_Y, STAGE_W, 198.0)
    bot_r = (STAGE_X, STAGE_Y + 216.0, STAGE_W, 460.0)
    tc = (top_r[0] + 24, top_r[1] + top_r[3] - 54, top_r[2] - 48, 40)
    bc = (bot_r[0] + 24, bot_r[1] + bot_r[3] - 56, bot_r[2] - 48, 42)

    _card_frame(canvas, top_r, theme, "#38BDF8", active=(act_i == 0), a=a_all)
    # Animated 3-stage derivation boxes + traveling pulse so Beat 0 is vividly dynamic!
    d_steps = [("目标函数", "L(w) = w²"), ("求导得梯度", "∇L = 2w"), ("单步迭代化简", "w_{t+1} = (1 − 2η)·w_t")]
    sw_d = (top_r[2] - 116.0) / 3.0
    act_d = int((t * 0.95) % 3.0)
    for di, (dlbl, dexpr) in enumerate(d_steps):
        dx_d = top_r[0] + 28 + di * (sw_d + 30)
        is_cd = (di == act_d)
        box(canvas, dx_d, top_r[1] + 18, sw_d, 74, 12, "#061930" if is_cd else "#051020", 0.96 * a_all)
        box(canvas, dx_d, top_r[1] + 18, sw_d, 74, 12, "#FACC15" if is_cd else "#38BDF8", (0.95 if is_cd else 0.35) * a_all, 2.4 if is_cd else 1.2)
        draw_text(canvas, dlbl, dx_d + sw_d * 0.5, top_r[1] + 42, 15.0, "#FEF08A" if is_cd else theme.ice, True, align=0.5, a=a_all)
        draw_math(canvas, dexpr, dx_d + sw_d * 0.5, top_r[1] + 74, sz=20.0, c="#FFFFFF", bold=True, align=0.5, a=a_all)
        if di < 2:
            arrow(canvas, dx_d + sw_d + 4, top_r[1] + 55, dx_d + sw_d + 26, top_r[1] + 55, 1.0, "#38BDF8", w=2.5, head=8.0, a=a_all)
            traveling_pulse(canvas, dx_d + sw_d + 4, top_r[1] + 55, dx_d + sw_d + 26, top_r[1] + 55, t, "#FACC15", speed=1.4, phase=di * 0.3, a=a_all)
    draw_math(canvas, "递推通项：w_t = (1 − 2η)^t · w_0   （公比 |1 − 2η| < 1 误差衰减，> 1 指数发散！）", top_r[0] + top_r[2] * 0.5, top_r[1] + 124, sz=19.5, c="#FEF08A", bold=True, align=0.5, a=a_all)
    _cue_strip(canvas, tc, ep["answer_beats"][0]["highlight_text"], "#38BDF8", "#BAE6FD", a_all)

    if a_b1 > 0.01:
        _card_frame(canvas, bot_r, theme, "#34D399", active=(act_i == 1), a=a_b1)
        regimes = [
            ("η = 0.20 (稳健衰减)", 0.20, "#38BDF8", "q = +0.60"),
            ("η = 0.50 (一步归零!)", 0.50, "#34D399", "q = 0.00"),
            ("η = 1.15 (发散爆炸!)", 1.15, "#F87171", "q = −1.30"),
        ]
        bw = (bot_r[2] - 96.0) / 3.0
        step_f = (t * 0.85) % 6.0
        step_i = int(step_f)
        frac = smooth(step_f - step_i)

        for ri, (rlbl, eta, col_r, qtxt) in enumerate(regimes):
            px = bot_r[0] + 28 + ri * (bw + 20)
            py, ph = bot_r[1] + 20, 354.0
            box(canvas, px, py, bw, ph, 14, "#051020", 0.96 * a_b1)
            draw_text(canvas, rlbl, px + bw * 0.5, py + 30, 18.0, col_r, True, align=0.5, a=a_b1)
            draw_en(canvas, qtxt, px + bw * 0.5, py + 56, 15.5, theme.ice, a_b1, align=0.5)

            # Draw parabola L(w) = w^2
            cx_p, base_y = px + bw * 0.5, py + ph - 34.0
            sx_sc, sy_sc = bw * 0.24, 155.0
            pp = sk.Path()
            for k in range(49):
                w_v = -1.65 + (k / 48.0) * 3.30
                sx = cx_p + w_v * sx_sc
                sy = base_y - min(1.55, w_v * w_v) * sy_sc
                pp.moveTo(sx, sy) if k == 0 else pp.lineTo(sx, sy)
            canvas.drawPath(pp, paint(col_r, 0.55 * a_b1, stroke=2.6))

            # Animate hopping ball across steps 0..step_i!
            q = 1.0 - 2.0 * eta
            w0 = 0.85
            pts_ball = [w0 * (q ** k) for k in range(step_i + 2)]
            for k in range(step_i):
                wa, wb = clamp(pts_ball[k], -1.65, 1.65), clamp(pts_ball[k + 1], -1.65, 1.65)
                xa, ya = cx_p + wa * sx_sc, base_y - min(1.55, wa * wa) * sy_sc
                xb, yb = cx_p + wb * sx_sc, base_y - min(1.55, wb * wb) * sy_sc
                line(canvas, xa, ya, xb, yb, col_r, 0.80 * a_b1, 2.2)
            wa = clamp(pts_ball[step_i], -1.65, 1.65)
            wb = clamp(pts_ball[step_i + 1], -1.65, 1.65)
            w_cur = mix(wa, wb, frac)
            bx_c = cx_p + w_cur * sx_sc
            by_c = base_y - min(1.55, w_cur * w_cur) * sy_sc
            glow(canvas, bx_c, by_c, 22, col_r, 0.65 * a_b1)
            dot(canvas, bx_c, by_c, 8.5, "#FFFFFF", a_b1)
        _cue_strip(canvas, bc, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_b1)

    _apply_dual_cues(canvas, theme, top_r, bot_r, tc, bc, t, dur, bt, a_all, a_b1, "#38BDF8", "#34D399")


# ---------------------------------------------------------------------------
# 18b. gd_zigzag_osc_sim (12_grad_descent c12_q2): Live Zig-Zag Valley Bounce (η=0.9 vs η=0.25)!
# ---------------------------------------------------------------------------

def _mech_gd_zigzag(canvas: sk.Canvas, theme: Theme, ep: dict[str, Any], t: float, dur: float, bt: list[tuple[float, float]]) -> None:
    b0_s, b0_e = bt[0]
    b1_s, b1_e = bt[1] if len(bt) > 1 else (b0_e, dur)
    a_l = intro(t, max(0.0, b0_s - 0.05), 0.32)
    a_r = intro(t, max(0.0, b1_s - 0.08), 0.32)
    l_cue = (L_HALF[0] + 24, L_HALF[1] + L_HALF[3] - 66, L_HALF[2] - 48, 44)
    r_cue = (R_HALF[0] + 24, R_HALF[1] + R_HALF[3] - 66, R_HALF[2] - 48, 44)
    _, _, act_i, _ = _compute_5plus1(t, bt, dur)

    step_f = (t * 0.85) % 6.0
    step_i = int(step_f)
    frac = smooth(step_f - step_i)

    if a_l > 0.01:
        lx, ly, lw, lh = L_HALF
        _card_frame(canvas, L_HALF, theme, "#F97316", active=(act_i == 0), a=a_l)
        _badge(canvas, lx + 24, ly + 20, "η = 0.90：q = −0.8 每步变号跨谷反弹！", "#F97316", "#FFEDD5", a_l)
        bx, by, bw, bh = lx + 34, ly + 86, lw - 68, 430
        box(canvas, bx, by, bw, bh, 14, "#051020", 0.96 * a_l)
        cx_p, base_y = bx + bw * 0.5, by + bh - 48.0
        sx_sc, sy_sc = bw * 0.34, 290.0
        pp = sk.Path()
        for k in range(61):
            w_v = -1.15 + (k / 60.0) * 2.30
            sx, sy = cx_p + w_v * sx_sc, base_y - (w_v * w_v) * sy_sc
            pp.moveTo(sx, sy) if k == 0 else pp.lineTo(sx, sy)
        canvas.drawPath(pp, paint("#38BDF8", 0.65 * a_l, stroke=3.0))
        dot(canvas, cx_p, base_y, 6.0, "#34D399", a_l)
        draw_en(canvas, "w* = 0", cx_p, base_y + 24, 15.5, "#6EE7B7", a_l, align=0.5)

        # Zig-zag bounce hops w_k = (-0.8)^k * 1.0!
        ws = [1.0 * ((-0.8) ** k) for k in range(7)]
        for k in range(step_i):
            xa, ya = cx_p + ws[k] * sx_sc, base_y - (ws[k] ** 2) * sy_sc
            xb, yb = cx_p + ws[k + 1] * sx_sc, base_y - (ws[k + 1] ** 2) * sy_sc
            arrow(canvas, xa, ya, xb, yb, 1.0, "#F97316", w=2.8, head=10.0, a=a_l)
        w_cur = mix(ws[step_i], ws[step_i + 1], frac)
        xc, yc = cx_p + w_cur * sx_sc, base_y - (w_cur * w_cur) * sy_sc
        glow(canvas, xc, yc, 24, "#F97316", 0.65 * a_l)
        dot(canvas, xc, yc, 9.5, "#FEF08A", a_l)
        draw_math(canvas, f"Step {step_i}:  w = {ws[step_i]:+.2f}   (正负号交替横跳!)", cx_p, by + 36, sz=18.5, c="#FDBA74", bold=True, align=0.5, a=a_l)
        draw_text(canvas, "步长超过 0.5 → 一步迈过谷底冲到对面山坡，反复锯齿反弹", lx + lw * 0.5, ly + 558, 17.5, "#FFEDD5", True, align=0.5, a=a_l)
        _cue_strip(canvas, l_cue, ep["answer_beats"][0]["highlight_text"], "#F97316", "#FFEDD5", a_l)

    if a_r > 0.01:
        rx, ry, rw, rh = R_HALF
        _card_frame(canvas, R_HALF, theme, "#34D399", active=(act_i == 1), a=a_r)
        _badge(canvas, rx + 24, ry + 20, "6 步真实损失对照：稳健下降 vs 锯齿振荡", "#34D399", "#A7F3D0", a_r)
        bx, by, bw, bh = rx + 34, ry + 86, rw - 68, 430
        box(canvas, bx, by, bw, bh, 14, "#051020", 0.96 * a_r)
        # Animated 6-step paired loss bar chart comparing eta=0.9 (orange, slow) vs eta=0.25 (emerald, drops to 0.0002!)
        line(canvas, bx + 42, by + bh - 54, bx + bw - 32, by + bh - 54, theme.ice, 0.55 * a_r, 2.0)
        slot_w = (bw - 88.0) / 6.0
        for s in range(6):
            l_osc = (0.8 ** (2 * (s + 1)))
            l_ok = (0.5 ** (2 * (s + 1)))
            sx = bx + 52 + s * slot_w
            vis = 1.0 if s <= step_i else 0.25
            h_osc = max(6.0, l_osc * 280.0)
            h_ok = max(6.0, l_ok * 280.0)
            box(canvas, sx, by + bh - 54 - h_osc, slot_w * 0.34, h_osc, 5, "#F97316", 0.92 * vis * a_r)
            box(canvas, sx + slot_w * 0.38, by + bh - 54 - h_ok, slot_w * 0.34, h_ok, 5, "#34D399", 0.92 * vis * a_r)
            draw_en(canvas, f"t={s+1}", sx + slot_w * 0.36, by + bh - 24, 15.0, theme.ice, a_r, align=0.5)
        draw_text(canvas, "■ η=0.90 振荡残余（第6步仍有 6.9% 损失）", bx + 48, by + 36, 16.5, "#FDBA74", True, a=a_r)
        draw_text(canvas, "■ η=0.25 稳健下降（第6步仅剩 0.02% 损失）", bx + 48, by + 66, 16.5, "#6EE7B7", True, a=a_r)
        draw_text(canvas, "过大的学习率把步数白白浪费在山谷两侧来回折腾上", rx + rw * 0.5, ry + 558, 17.5, "#A7F3D0", True, align=0.5, a=a_r)
        _cue_strip(canvas, r_cue, ep["answer_beats"][1]["highlight_text"], "#34D399", "#A7F3D0", a_r)

    _apply_dual_cues(canvas, theme, L_HALF, R_HALF, l_cue, r_cue, t, dur, bt, a_l, a_r, "#F97316", "#34D399")


# ---------------------------------------------------------------------------
# Unified Dispatcher for All 18 Bespoke Scientific/Engineering Mechanisms
# ---------------------------------------------------------------------------

CUSTOM_MECHANISMS: dict[str, Any] = {
    "stanax_event_loop_sim": _mech_stanax_event_loop,
    "stanax_rubberband_canvas": _mech_stanax_rubberband,
    "prob_sample_space_crop": _mech_prob_sample_space,
    "wpi_bar_vs_hist_morph": _mech_wpi_bar_vs_hist,
    "ill_recursive_tree_growth": _mech_ill_recursive_tree,
    "oregon_3d_basis_span": _mech_oregon_3d_basis,
    "oregon_4x4_homogeneous_shear": _mech_oregon_homogeneous,
    "oregon_matrix_order_3d": _mech_oregon_matrix_order,
    "astro_cmb_standard_ruler": _mech_astro_cmb_ruler,
    "astro_baryon_spring_osc": _mech_astro_baryon_spring,
    "texas_quasar_light_cone": _mech_texas_light_cone,
    "texas_accretion_disk_sim": _mech_texas_accretion,
    "bio_habitat_grain_sim": _mech_bio_habitat_grain,
    "bbn_deuterium_reaction_sim": _mech_bbn_deuterium,
    "ai_xor_space_warp_sim": _mech_ai_xor_warp,
    "ai_backprop_network_sim": _mech_ai_backprop,
    "physics_displacement_vs_path": _mech_physics_displacement,
    "gd_parabola_regimes_sim": _mech_gd_regimes,
    "gd_zigzag_osc_sim": _mech_gd_zigzag,
}


def render_custom_mechanism(
    canvas: sk.Canvas,
    theme: Theme,
    ep: dict[str, Any],
    mech_id: str,
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
) -> bool:
    fn = CUSTOM_MECHANISMS.get(mech_id)
    if fn is None:
        return False
    fn(canvas, theme, ep, t, dur, beat_times)
    return True
