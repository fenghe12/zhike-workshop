"""Pillow high-resolution renderer for the 4 generic primitives and adaptive stepwise animations."""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from smartcourse.agents.visual_code import VisualPlan
from smartcourse.contracts.pptx_theme import DeckTheme, default_style_contract, hex_to_rgb, pick_cjk_font
from smartcourse.contracts.primitives import (
    DirectedComputeGraph,
    Plane2DPlot,
    PrimitiveBase,
    StepTracePanel,
    StructuredTableMatrix,
    resolve_font_px,
)
from smartcourse.runtime.layout_engine import place_labels_8dir

_SUB_MAP = str.maketrans(
    {"ᵢ": "i", "ⱼ": "j", "ₖ": "k", "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5", "⁰": "^0", "¹": "^1", "²": "^2", "³": "^3"}
)


_LATEX_GLYPHS = (
    (r"\\Delta\b", "Δ"), (r"\\tau\b", "τ"), (r"\\theta\b", "θ"), (r"\\alpha\b", "α"),
    (r"\\beta\b", "β"), (r"\\gamma\b", "γ"), (r"\\omega\b", "ω"), (r"\\pi\b", "π"),
    (r"\\lambda\b", "λ"), (r"\\mu\b", "μ"), (r"\\sigma\b", "σ"), (r"\\phi\b", "φ"),
    (r"\\cdot\b", "·"), (r"\\times\b", "×"), (r"\\leq\b", "≤"), (r"\\geq\b", "≥"),
    (r"\\neq\b", "≠"), (r"\\approx\b", "≈"), (r"\\to\b|\\rightarrow\b", "→"), (r"\\infty\b", "∞"),
    (r"\\int\b", "∫"),
)


def _norm_txt(s: Any) -> str:
    txt = str(s if s is not None else "")
    if "\\" in txt:
        txt = re.sub(r"\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}(?=[A-Za-z])", r"(\1/\2)·", txt)
        txt = re.sub(r"\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"\1/\2", txt)
        txt = re.sub(r"\\sqrt\s*\{([^{}]+)\}", r"√(\1)", txt)
        txt = re.sub(r"\\(?:vec|mathbf|mathrm|text|bar|hat)\s*\{([^{}]+)\}", r"\1", txt)
        for pat, rep in _LATEX_GLYPHS:
            txt = re.sub(pat, rep, txt)
        txt = txt.replace("{", "").replace("}", "")
    return txt.translate(_SUB_MAP)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: float) -> list[str]:
    lines: list[str] = []
    for para in _norm_txt(text).split("\n"):
        cur = ""
        for ch in para:
            if draw.textlength(cur + ch, font=font) <= max_w:
                cur += ch
            else:
                if cur:
                    lines.append(cur)
                cur = ch
        if cur:
            lines.append(cur)
    return lines or [""]


def _draw_arrow(
    draw: ImageDraw.ImageDraw,
    p0: tuple[float, float],
    p1: tuple[float, float],
    color: tuple[int, int, int],
    width: int = 2,
    head_len: float = 11.0,
) -> None:
    draw.line([p0, p1], fill=color, width=width)
    ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    draw.polygon(
        [
            p1,
            (p1[0] - head_len * math.cos(ang - 0.42), p1[1] - head_len * math.sin(ang - 0.42)),
            (p1[0] - head_len * math.cos(ang + 0.42), p1[1] - head_len * math.sin(ang + 0.42)),
        ],
        fill=color,
    )


def _draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    p0: tuple[float, float],
    p1: tuple[float, float],
    color: tuple[int, int, int],
    width: int = 2,
    dash: float = 8.0,
    gap: float = 6.0,
) -> None:
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    dist = math.hypot(dx, dy)
    if dist < 1e-3:
        return
    ux, uy = dx / dist, dy / dist
    pos = 0.0
    while pos < dist:
        end = min(dist, pos + dash)
        draw.line([(p0[0] + ux * pos, p0[1] + uy * pos), (p0[0] + ux * end, p0[1] + uy * end)], fill=color, width=width)
        pos += dash + gap


def _palette(theme: DeckTheme | None) -> dict[str, tuple[int, int, int]]:
    ns = theme.native_style if theme else {}
    bg = hex_to_rgb(ns.get("bg", "#D6DFE8"))
    primary = hex_to_rgb(ns.get("chrome_primary", "#0066B3"))
    hdr = hex_to_rgb(ns.get("header_pale", "#DCE9F7"))
    mint = hex_to_rgb(ns.get("node_mint", "#DFF6E6"))
    # On bright-white PPTX backgrounds, subtly tint table header with deck primary color for visual hierarchy
    if sum(bg) >= 730:
        hdr = tuple(int(round(0.82 * 245 + 0.18 * c)) for c in primary)
        mint = (206, 240, 218)
    return {
        "bg": bg,
        "primary": primary,
        "title": hex_to_rgb(ns.get("title", "#145396")),
        "accent": hex_to_rgb(ns.get("accent", "#0000FF")),
        "amber": hex_to_rgb(ns.get("highlight_amber", "#D97706")),
        "amber_bg": hex_to_rgb(ns.get("highlight_amber_bg", "#FEF3C7")),
        "ghost": hex_to_rgb(ns.get("ghost_gray", "#94A3B8")),
        "ink": hex_to_rgb(ns.get("ink", "#111111")),
        "footer": hex_to_rgb(ns.get("footer_gray", "#535353")),
        "mint": mint,
        "lav": hex_to_rgb(ns.get("sum_lavender", "#EBE2FF")),
        "ice": hex_to_rgb(ns.get("act_ice", "#F0F4FD")),
        "hdr": hdr,
    }


def _draw_panel_shell(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    prim: PrimitiveBase,
    pal: dict[str, tuple[int, int, int]],
    fh: int,
    contract: dict[str, Any] | None = None,
) -> tuple[int, int, int, int]:
    """Render section header strictly following DeckTheme.style_contract (open_canvas vs card_panels)."""
    sc = contract or default_style_contract()
    x0, y0, x1, y1 = box
    if sc.get("card_container_mode") == "card_panels":
        border = pal["amber"] if prim.highlighted else hex_to_rgb(sc.get("card_border_hex", "#0066B3"), pal["primary"])
        fill_c = hex_to_rgb(sc.get("card_fill_hex", "#FFFFFF"), (255, 255, 255))
        bw = 3 if prim.highlighted else 2
        draw.rectangle(box, fill=fill_c, outline=border, width=bw)
        title_px = int(round(resolve_font_px(16.0, fh)))
        f_t = pick_cjk_font(title_px, bold=True)
        bar_h = title_px + max(10, int(12 * fh / 720.0))
        draw.rectangle((x0, y0, x1, y0 + bar_h), fill=pal["amber_bg"] if prim.highlighted else pal["hdr"], outline=border, width=bw)
        draw.text((x0 + 10, y0 + 5), _norm_txt(prim.title), font=f_t, fill=pal["amber"] if prim.highlighted else pal["title"])
        return (x0 + 10, y0 + bar_h + 8, x1 - 10, y1 - 8)

    # Open-canvas PPTX style directly on background
    title_px = int(round(resolve_font_px(18.0, fh)))
    f_t = pick_cjk_font(title_px, bold=False)
    sq = max(12, int(round(14.0 * fh / 720.0)))
    accent_c = pal["amber"] if prim.highlighted else pal["accent"]
    draw.rectangle((x0 + 2, y0 + 5, x0 + 2 + sq, y0 + 5 + sq), outline=accent_c, width=max(2, int(round(2.5 * fh / 720.0))))
    draw.text((x0 + sq + 12, y0 + 1), _norm_txt(prim.title), font=f_t, fill=accent_c)
    if prim.highlighted:
        tag = "变化重点"
        f_tag = pick_cjk_font(max(12, int(round(resolve_font_px(12.5, fh, is_tick=True)))), bold=False)
        tw = draw.textlength(tag, font=f_tag)
        tx = x0 + sq + 24 + draw.textlength(_norm_txt(prim.title), font=f_t)
        if tx + tw + 18 < x1:
            draw.rectangle((tx, y0 + 3, tx + tw + 16, y0 + title_px + 6), fill=pal["amber"])
            draw.text((tx + 8, y0 + 5), tag, font=f_tag, fill=(255, 255, 255))
    bar_h = title_px + max(10, int(12 * fh / 720.0))
    return (x0 + 6, y0 + bar_h, x1 - 6, y1 - 4)


def _draw_step_panel(draw: ImageDraw.ImageDraw, prim: StepTracePanel, inner: tuple[int, int, int, int], pal: dict[str, tuple[int, int, int]], fh: int) -> None:
    x0, y0, x1, y1 = inner
    f_b = pick_cjk_font(int(round(resolve_font_px(17.5, fh))))
    cy = y0 + 2
    max_w = max(80.0, x1 - x0 - 30.0)
    chk_s = max(11, int(round(13.0 * fh / 720.0)))
    for idx, step in enumerate(prim.steps):
        lines = _wrap_text(draw, step, f_b, max_w)
        if not lines or cy + f_b.size > y1 + 4:
            break
        active = idx in prim.active_step_indices
        col = pal["amber"] if active else pal["ink"]
        chk_c = pal["amber"] if active else pal["accent"]
        cx_c = x0 + 12
        cy_c = cy + int(round(6 * fh / 720.0))
        draw.line(
            [(cx_c, cy_c + int(chk_s * 0.55)), (cx_c + int(chk_s * 0.36), cy_c + chk_s), (cx_c + chk_s, cy_c + int(chk_s * 0.12))],
            fill=chk_c,
            width=max(2, int(round(2.5 * fh / 720.0))),
        )
        for ln in lines:
            if cy + f_b.size > y1 + 4:
                break
            draw.text((cx_c + chk_s + 10, cy), ln, font=f_b, fill=col)
            cy += int(f_b.size * 1.32)


def _draw_table_matrix(draw: ImageDraw.ImageDraw, prim: StructuredTableMatrix, inner: tuple[int, int, int, int], pal: dict[str, tuple[int, int, int]], fh: int) -> None:
    x0, y0, x1, y1 = inner
    n_cols = max(1, len(prim.headers) or (len(prim.rows[0]) if prim.rows else 1))
    n_rows = 1 + len(prim.rows)
    cw = (x1 - x0) / float(n_cols)
    rh = min((y1 - y0) / float(max(1, n_rows)), max(28.0, 44.0 * fh / 720.0))
    t_px = min(int(round(resolve_font_px(13.5, fh))), max(12, int(rh * 0.58)))
    f_h = pick_cjk_font(t_px, bold=True)
    f_v = pick_cjk_font(t_px)
    hi_cells = set(tuple(c) for c in prim.highlighted_cells)

    for c, htxt in enumerate(prim.headers):
        cx0, cy0 = x0 + c * cw, y0
        draw.rectangle((cx0, cy0, cx0 + cw, cy0 + rh), fill=pal["hdr"], outline=pal["ink"], width=1)
        t = _norm_txt(htxt)
        tw = draw.textlength(t, font=f_h)
        draw.text((cx0 + max(4, (cw - tw) / 2.0), cy0 + max(3, (rh - f_h.size) / 2.0)), t, font=f_h, fill=pal["title"])

    for r_idx, row in enumerate(prim.rows):
        cy0 = y0 + (r_idx + 1) * rh
        if cy0 + rh > y1 + 4:
            break
        row_hi = r_idx in prim.highlighted_rows
        for c_idx, val in enumerate(row):
            cx0 = x0 + c_idx * cw
            cell_hi = (r_idx, c_idx) in hi_cells
            col_hi = c_idx in prim.highlighted_cols
            zebra_bg = (246, 248, 252) if (r_idx % 2 == 1) else (255, 255, 255)
            fill = pal["amber_bg"] if cell_hi else (pal["mint"] if (row_hi or col_hi) else zebra_bg)
            outline = pal["amber"] if (cell_hi or row_hi) else pal["ink"]
            ow = 3 if cell_hi else (2 if row_hi else 1)
            draw.rectangle((cx0, cy0, cx0 + cw, cy0 + rh), fill=fill, outline=outline, width=ow)
            t = _norm_txt(val)
            tw = draw.textlength(t, font=f_v)
            draw.text((cx0 + max(4, (cw - tw) / 2.0), cy0 + max(3, (rh - f_v.size) / 2.0)), t, font=f_v, fill=pal["amber"] if cell_hi else pal["ink"])


def _draw_compute_graph(draw: ImageDraw.ImageDraw, prim: DirectedComputeGraph, inner: tuple[int, int, int, int], pal: dict[str, tuple[int, int, int]], fh: int) -> None:
    x0, y0, x1, y1 = inner
    if prim.subtitle:
        f_s = pick_cjk_font(int(round(resolve_font_px(13.0, fh))))
        draw.text((x0 + 4, y0), _norm_txt(prim.subtitle), font=f_s, fill=pal["title"])
        y0 += int(f_s.size * 1.45)

    layers: dict[int, list[dict[str, Any]]] = {}
    for nd in prim.nodes:
        layers.setdefault(int(nd.get("layer", 0)), []).append(nd)
    sorted_layers = sorted(layers.keys())
    if not sorted_layers:
        return
    n_l = len(sorted_layers)
    pos: dict[str, tuple[float, float]] = {}
    pad_x = max(28.0, (x1 - x0) * 0.11)
    pad_y = max(26.0, (y1 - y0) * 0.14)
    for li, lk in enumerate(sorted_layers):
        grp = layers[lk]
        cx = x0 + pad_x + (li / float(max(1, n_l - 1))) * max(10.0, (x1 - x0) - 2 * pad_x)
        for ni, nd in enumerate(grp):
            cy = y0 + pad_y + ((ni + 0.5) / float(len(grp))) * max(10.0, (y1 - y0) - 2 * pad_y)
            pos[str(nd["id"])] = (cx, cy)

    hints = getattr(prim, "layout_hints", {}) or {}
    font_boost = float(hints.get("font_scale_factor", 1.0))
    adaptive_pill = bool(hints.get("node_fit_mode") == "adaptive_pill")
    f_lbl = pick_cjk_font(int(round(resolve_font_px(13.0 * font_boost, fh))))
    f_edge = pick_cjk_font(int(round(resolve_font_px(11.0 * font_boost, fh, is_tick=True))))
    rad = max(20.0, min(33.0 * fh / 720.0, (y1 - y0) / (3.05 * max(len(g) for g in layers.values()))))
    layer_step_x = (max(10.0, (x1 - x0) - 2 * pad_x)) / float(max(1, n_l - 1)) if n_l > 1 else (x1 - x0) * 0.7
    max_rect_w = max(rad * 2.3, min(layer_step_x * 0.68, (x1 - x0) * 0.34))

    # Pre-compute per-node box half-extents (rx, ry), wrapped lines, and shape ('rect'|'pill'|'circle')
    node_geom: dict[str, tuple[float, float, list[str], str]] = {}
    for nd in prim.nodes:
        nid = str(nd["id"])
        lbl = _norm_txt(nd.get("label", nid))
        single_w = draw.textlength(lbl, font=f_lbl)
        if str(nd.get("role")) == "act":
            if single_w + 22.0 <= max_rect_w:
                lines_n = [lbl]
                rx = max(rad * 1.15, single_w / 2.0 + 14.0)
            else:
                lines_n = _wrap_text(draw, lbl, f_lbl, max(60.0, max_rect_w - 20.0))[:2]
                max_lw = max((draw.textlength(ln, font=f_lbl) for ln in lines_n), default=rad * 2.0)
                rx = max(rad * 1.15, min(max_rect_w / 2.0, max_lw / 2.0 + 14.0))
            ry = max(rad * 0.95, (len(lines_n) * f_lbl.size * 1.25) / 2.0 + 10.0)
            node_geom[nid] = (rx, ry, lines_n, "rect")
        elif (adaptive_pill or bool(nd.get("auto_pill"))) and single_w > rad * 1.72:
            # Wrap cleanly before '(' (e.g. e1'(-1.2,0.8) -> ["e1'", "(-1.2,0.8)"]) and expand capsule width
            if "(" in lbl and lbl.index("(") >= 1:
                idx_p = lbl.index("(")
                lines_n = [lbl[:idx_p].strip(), lbl[idx_p:].strip()]
            else:
                lines_n = _wrap_text(draw, lbl, f_lbl, max(rad * 1.8, max_rect_w - 20.0))[:2]
            max_lw = max((draw.textlength(ln, font=f_lbl) for ln in lines_n), default=rad * 1.6)
            rx = max(rad * 1.08, min(max_rect_w * 0.56, max_lw / 2.0 + 16.0))
            ry = max(rad * 0.95, (len(lines_n) * f_lbl.size * 1.22) / 2.0 + 10.0)
            node_geom[nid] = (rx, ry, lines_n, "pill")
        else:
            node_geom[nid] = (rad, rad, [lbl], "circle")

    hi_edges = set(prim.highlighted_edges)
    for ed in prim.edges:
        src, dst = str(ed["src"]), str(ed["dst"])
        if src not in pos or dst not in pos:
            continue
        p0, p1 = pos[src], pos[dst]
        ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
        srx, sry, _, _ = node_geom.get(src, (rad, rad, [], "circle"))
        drx, dry, _, _ = node_geom.get(dst, (rad, rad, [], "circle"))
        s_off = srx if abs(math.cos(ang)) >= abs(math.sin(ang)) else sry
        d_off = drx if abs(math.cos(ang)) >= abs(math.sin(ang)) else dry
        s_pt = (p0[0] + s_off * math.cos(ang), p0[1] + s_off * math.sin(ang))
        e_pt = (p1[0] - (d_off + 4) * math.cos(ang), p1[1] - (d_off + 4) * math.sin(ang))
        is_hi = str(ed.get("id", "")) in hi_edges
        ec = pal["amber"] if is_hi else pal["ink"]
        _draw_arrow(draw, s_pt, e_pt, ec, width=3 if is_hi else 2, head_len=max(8.0, 10.0 * fh / 720.0))
        elbl = _norm_txt(ed.get("label", ""))
        if elbl:
            # Place downward-sloping / horizontal edge labels above the line, upward-sloping bottom edge below
            y_off = 6.0 if (p1[1] < p0[1] - 12.0) else -(f_edge.size + 4.0)
            mx, my = 0.56 * s_pt[0] + 0.44 * e_pt[0], 0.56 * s_pt[1] + 0.44 * e_pt[1] + y_off
            tw = draw.textlength(elbl, font=f_edge)
            draw.text((mx - tw / 2, my), elbl, font=f_edge, fill=pal["amber"] if is_hi else pal["ink"])

    hi_nodes = set(prim.highlighted_nodes)
    role_fill = {"input": pal["mint"], "sum": pal["lav"], "act": pal["ice"], "out": pal["mint"]}
    for nd in prim.nodes:
        nid = str(nd["id"])
        cx, cy = pos[nid]
        is_hi = nid in hi_nodes
        fill = pal["amber_bg"] if is_hi else role_fill.get(str(nd.get("role", "input")), pal["mint"])
        outline = pal["amber"] if is_hi else pal["ink"]
        rx, ry, lines_n, nshape = node_geom[nid]
        if nshape == "rect":
            draw.rectangle((cx - rx, cy - ry, cx + rx, cy + ry), fill=fill, outline=outline, width=3 if is_hi else 2)
        elif nshape == "pill":
            draw.rounded_rectangle((cx - rx, cy - ry, cx + rx, cy + ry), radius=min(rx, ry) * 0.85, fill=fill, outline=outline, width=3 if is_hi else 2)
        else:
            draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=fill, outline=outline, width=3 if is_hi else 2)
        lh = f_lbl.size * 1.22
        ty0 = cy - (len(lines_n) * lh) / 2.0 + (lh - f_lbl.size) * 0.3
        for li_n, ln in enumerate(lines_n):
            tw = draw.textlength(ln, font=f_lbl)
            draw.text((cx - tw / 2.0, ty0 + li_n * lh), ln, font=f_lbl, fill=pal["amber"] if is_hi else pal["ink"])


def _draw_plane_2d_plot(draw: ImageDraw.ImageDraw, prim: Plane2DPlot, inner: tuple[int, int, int, int], pal: dict[str, tuple[int, int, int]], fh: int) -> None:
    x0, y0, x1, y1 = inner
    f_tick = pick_cjk_font(int(round(resolve_font_px(11.0, fh, is_tick=True))))
    f_lbl = pick_cjk_font(int(round(resolve_font_px(13.0, fh))))
    pad_l = max(40.0, 48.0 * fh / 720.0)
    pad_b = max(34.0, 46.0 * fh / 720.0)
    pad_r = 18.0
    pad_t = max(14.0, 18.0 * fh / 720.0)
    px0, py0, px1, py1 = x0 + pad_l, y0 + pad_t, x1 - pad_r, y1 - pad_b
    if px1 <= px0 + 30 or py1 <= py0 + 30:
        return

    xmin, xmax = prim.x_range
    ymin, ymax = prim.y_range
    xspan = max(xmax - xmin, 1e-6)
    yspan = max(ymax - ymin, 1e-6)

    def to_px(xv: float, yv: float) -> tuple[float, float]:
        return (px0 + (xv - xmin) / xspan * (px1 - px0), py1 - (yv - ymin) / yspan * (py1 - py0))

    # Subtle textbook coordinate gridlines + y=0 horizontal axis when range crosses zero
    grid_col = (212, 218, 228)
    for frac in (0.25, 0.5, 0.75, 1.0):
        xp_g, _ = to_px(xmin + frac * xspan, ymin)
        draw.line([(xp_g, py0), (xp_g, py1)], fill=grid_col, width=1)
    y_lo_tick = ymin if ymin < -0.5 else max(0.0, ymin)
    yt_vals = (0.0, 1.0) if (ymin <= 0.0 and ymax <= 1.35 and ymin >= -0.5) else tuple(round(y_lo_tick + f * (ymax - y_lo_tick), 1) for f in (0.0, 0.33, 0.67, 1.0))
    for yv in yt_vals:
        if ymin - 1e-4 <= yv <= ymax + 1e-4:
            _, yp_g = to_px(xmin, yv)
            draw.line([(px0, yp_g), (px1, yp_g)], fill=grid_col, width=1)
    if ymin < -0.2 and ymax > 0.2:
        _, yz = to_px(xmin, 0.0)
        _draw_dashed_line(draw, (px0, yz), (px1, yz), (140, 150, 165), width=1, dash=6.0, gap=4.0)

    # Axes
    draw.line([(px0, py1), (px1, py1)], fill=pal["ink"], width=2)
    draw.line([(px0, py1), (px0, py0)], fill=pal["ink"], width=2)
    draw.text((px1 - draw.textlength(_norm_txt(prim.x_label), font=f_tick), py1 + int(round(22.0 * fh / 720.0))), _norm_txt(prim.x_label), font=f_tick, fill=pal["footer"])
    draw.text((px0 + 4, py0 - int(round(14.0 * fh / 720.0))), _norm_txt(prim.y_label), font=f_tick, fill=pal["footer"])

    # Ticks (generalized for arbitrary domain x_range and y_range)
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        xv = xmin + frac * xspan
        xp, _ = to_px(xv, ymin)
        draw.line([(xp, py1 - 3), (xp, py1 + 3)], fill=pal["ink"], width=1)
        tt = f"{xv:.1f}"
        draw.text((xp - draw.textlength(tt, font=f_tick) / 2.0, py1 + 4), tt, font=f_tick, fill=pal["ink"])
    for yv in yt_vals:
        if ymin - 1e-4 <= yv <= ymax + 1e-4:
            _, yp = to_px(xmin, yv)
            draw.line([(px0 - 3, yp), (px0 + 3, yp)], fill=pal["ink"], width=1)
            tt = f"{yv:g}"
            tw_y = draw.textlength(tt, font=f_tick)
            draw.text((px0 - tw_y - 7, yp - f_tick.size / 2.0), tt, font=f_tick, fill=pal["ink"])

    # Ghost reference curve (old state dashed gray)
    if prim.reference_curve_points and len(prim.reference_curve_points) >= 2:
        pts_old = [to_px(a, b) for a, b in prim.reference_curve_points]
        for i in range(len(pts_old) - 1):
            _draw_dashed_line(draw, pts_old[i], pts_old[i + 1], pal["ghost"], width=2)

    # Vertical threshold lines
    v_obs_x: list[float] = []
    for tl in prim.threshold_lines:
        val = float(tl["value"])
        if tl.get("prev") is not None:
            px_old, _ = to_px(float(tl["prev"]), ymin)
            _draw_dashed_line(draw, (px_old, py0), (px_old, py1), pal["ghost"], width=2)
        px_v, _ = to_px(val, ymin)
        v_obs_x.append(px_v)
        _draw_dashed_line(draw, (px_v, py0), (px_v, py1), pal["amber"], width=2)
        t_lbl = _norm_txt(tl.get("label", f"θ={val:.1f}"))
        tl_w = draw.textlength(t_lbl, font=f_tick)
        tx_l = min(px1 - tl_w - 4, max(px0 + 4, px_v - tl_w / 2.0))
        ty_l = max(y0 + 1, py0 - f_tick.size - 2)
        draw.text((tx_l, ty_l), t_lbl, font=f_tick, fill=pal["amber"])

    # Main active curve
    if len(prim.curve_points) >= 2:
        pts = [to_px(a, b) for a, b in prim.curve_points]
        draw.line(pts, fill=pal["accent"], width=3)

    # Scatter points + 8-direction collision-avoiding labels
    pts_for_labels: list[dict[str, Any]] = []
    for sp in prim.scatter_points:
        cx, cy = to_px(float(sp["x"]), float(sp["y"]))
        if sp.get("prev") is not None and sp.get("changed"):
            ox, oy = to_px(float(sp["prev"][0]), float(sp["prev"][1]))
            if math.hypot(cx - ox, cy - oy) > 2.0:
                draw.ellipse((ox - 5, oy - 5, ox + 5, oy + 5), outline=pal["ghost"], width=2)
                _draw_dashed_line(draw, (ox, oy), (cx, cy), pal["ghost"], width=1, dash=4, gap=4)
        col = pal["amber"] if sp.get("changed") else pal["accent"]
        r = max(5.0, 6.5 * fh / 720.0)
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col, outline=pal["ink"], width=1)
        lbl = _norm_txt(sp.get("label", ""))
        pts_for_labels.append(
            {
                "x_px": cx,
                "y_px": cy,
                "label": lbl,
                "label_w": draw.textlength(lbl, font=f_lbl) + 6.0,
                "label_h": f_lbl.size + 4.0,
                "changed": bool(sp.get("changed")),
            }
        )

    hints_p = getattr(prim, "layout_hints", {}) or {}
    axis_clear_px = float(hints_p.get("axis_label_clearance_px", 0.0))
    lbl_bounds = (px0 + 4.0, py0 + 2.0, px1 - 4.0, max(py0 + 40.0, py1 - axis_clear_px))
    placed = place_labels_8dir(pts_for_labels, lbl_bounds, vertical_obstacles_x=v_obs_x, pad=8.0)
    for pl, meta in zip(placed, pts_for_labels):
        lx0, ly0, lx1, ly1 = pl.bbox_px
        draw.text((lx0 + 2, ly0 + 1), pl.text, font=f_lbl, fill=pal["amber"] if meta["changed"] else pal["accent"])


def _draw_primitive(
    draw: ImageDraw.ImageDraw,
    prim: PrimitiveBase,
    box_px: tuple[int, int, int, int],
    pal: dict[str, tuple[int, int, int]],
    fh: int,
    contract: dict[str, Any] | None = None,
) -> None:
    inner = _draw_panel_shell(draw, box_px, prim, pal, fh, contract=contract)
    if isinstance(prim, StepTracePanel):
        _draw_step_panel(draw, prim, inner, pal, fh)
    elif isinstance(prim, StructuredTableMatrix):
        _draw_table_matrix(draw, prim, inner, pal, fh)
    elif isinstance(prim, DirectedComputeGraph):
        _draw_compute_graph(draw, prim, inner, pal, fh)
    elif isinstance(prim, Plane2DPlot):
        _draw_plane_2d_plot(draw, prim, inner, pal, fh)


def _extract_complete_sentence(text: str) -> str:
    """Return one complete Chinese/English sentence without ellipsis truncation."""
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return ""
    parts = [p.strip() for p in re.split(r"(?<=[。！？；])", clean) if p.strip()]
    return parts[0] if parts else clean


def build_subtitle_pill_overlay(
    subtitle: str,
    canvas_size: tuple[int, int],
    theme: DeckTheme | None = None,
) -> tuple[np.ndarray, int, int] | None:
    """Render subtitle pill strictly from DeckTheme.style_contract['subtitle_style']."""
    sentence = _norm_txt(_extract_complete_sentence(subtitle))
    if not sentence:
        return None
    w, h = canvas_size
    sc = theme.get_style_contract() if theme is not None else default_style_contract()
    sub_cfg = sc.get("subtitle_style") or {}
    bg_rgba = tuple(int(v) for v in sub_cfg.get("bg_rgba", [15, 23, 42, 178]))
    txt_rgba = tuple(int(v) for v in sub_cfg.get("text_rgba", [255, 255, 255, 248]))
    border_raw = sub_cfg.get("border_rgba")
    border_rgba = tuple(int(v) for v in border_raw) if isinstance(border_raw, (list, tuple)) and len(border_raw) == 4 else None
    radius = int(sub_cfg.get("radius", 10))
    font_1080 = int(sub_cfg.get("font_px_1080p", 26))
    min_x_ratio = float(sub_cfg.get("min_x_ratio", 0.20))

    scratch = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(scratch)
    max_w = w * 0.74
    base_px = font_1080 if w >= 1920 else max(15, int(round(font_1080 * h / 1080.0)))
    min_px = int(round(resolve_font_px(13.5, h)))
    font_px = base_px
    f_sub = pick_cjk_font(font_px, bold=False)
    while font_px > min_px and d.textlength(sentence, font=f_sub) > max_w:
        font_px -= 1
        f_sub = pick_cjk_font(font_px, bold=False)

    if d.textlength(sentence, font=f_sub) <= max_w:
        lines = [sentence]
    else:
        lines = _wrap_text(d, sentence, f_sub, w * 0.80)
        while len(lines) > 2 and font_px > max(14, min_px - 4):
            font_px -= 1
            f_sub = pick_cjk_font(font_px, bold=False)
            lines = _wrap_text(d, sentence, f_sub, w * 0.84)
        lines = lines[:2]
    line_h = int(round(f_sub.size * 1.30))
    tw = max(d.textlength(ln, font=f_sub) for ln in lines)
    pad_x = 26 if w >= 1920 else max(16, int(round(26.0 * h / 1080.0)))
    pad_y = 10 if w >= 1920 else max(6, int(round(10.0 * h / 1080.0)))
    box_w = int(math.ceil(tw + pad_x * 2))
    box_h = int(math.ceil(len(lines) * line_h + pad_y * 2))
    min_x = int(round(w * min_x_ratio))
    bx0 = max(min_x, (w - box_w) // 2)
    if bx0 + box_w > w - 24:
        bx0 = max(24, w - 24 - box_w)
    by1 = h - (26 if w >= 1920 else max(14, int(round(26.0 * h / 1080.0))))
    by0 = max(0, by1 - box_h)
    bx1 = min(w, bx0 + box_w)
    d.rounded_rectangle((bx0, by0, bx1 - 1, by1 - 1), radius=radius, fill=bg_rgba, outline=border_rgba, width=2 if border_rgba else 0)
    for li, ln in enumerate(lines):
        ltw = d.textlength(ln, font=f_sub)
        lx = bx0 + (box_w - ltw) / 2.0
        d.text((lx, by0 + pad_y - 1 + li * line_h), ln, font=f_sub, fill=txt_rgba)
    crop = np.array(scratch.crop((bx0, by0, bx1, by1)), dtype=np.uint8)
    return crop, bx0, by0


def _draw_subtitle_pill(img: Image.Image, subtitle: str, pal: dict[str, tuple[int, int, int]], theme: DeckTheme | None = None) -> Image.Image:
    res = build_subtitle_pill_overlay(subtitle, img.size, theme=theme)
    if res is None:
        return img
    rgba, bx0, by0 = res
    out = img.copy().convert("RGBA")
    ov = Image.fromarray(rgba, mode="RGBA")
    out.alpha_composite(ov, dest=(bx0, by0))
    return out.convert("RGB")


def render_question_card_frames(
    base_slide_png: Path | str | None,
    question_text: str,
    dur_s: float,
    theme: DeckTheme | None = None,
    canvas_size: tuple[int, int] = (1920, 1080),
    container_fps: int = 24,
) -> list[np.ndarray]:
    """Keep the current slide unobstructed above the subtitle band while displaying student question subtitle + subtle badge."""
    w, h = canvas_size
    pal = _palette(theme)
    sub_str = f"学生：{question_text.strip()}"
    pill_res = build_subtitle_pill_overlay(sub_str, (w, h), theme=theme)
    pill_top_y = pill_res[2] if pill_res is not None else None
    if base_slide_png and Path(base_slide_png).is_file():
        src_im = Image.open(base_slide_png).convert("RGB")
        if pill_top_y is not None:
            avail_h = max(int(round(h * 0.84)), min(h - 84, int(pill_top_y) - 10))
            arr = np.array(src_im, dtype=np.uint8)
            edge_s = np.concatenate([arr[-min(16, arr.shape[0]) :, :, :].reshape(-1, 3), arr[:, : min(16, arr.shape[1]), :].reshape(-1, 3)], axis=0)
            bg_rgb = tuple(int(round(v)) for v in np.median(edge_s, axis=0))
            ow, oh = src_im.size
            sc_f = min(w / float(max(1, ow)), avail_h / float(max(1, oh)))
            nw, nh = max(1, int(round(ow * sc_f))), max(1, int(round(oh * sc_f)))
            bg_im = Image.new("RGB", (w, h), bg_rgb)
            bg_im.paste(src_im.resize((nw, nh), Image.LANCZOS), ((w - nw) // 2, max(0, (avail_h - nh) // 2)))
        else:
            bg_im = src_im.resize((w, h), Image.LANCZOS)
    elif theme and Path(theme.blank_slide_png).is_file():
        bg_im = Image.open(theme.blank_slide_png).convert("RGB").resize((w, h), Image.LANCZOS)
    else:
        bg_im = Image.new("RGB", (w, h), pal["bg"])

    # Add small unobtrusive top-right indicator tucked into top margin + approved dark translucent bottom subtitle pill
    comp = bg_im.copy().convert("RGBA")
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    f_tag = pick_cjk_font(max(16, int(round(20 * h / 1080.0))), bold=False)
    tag = "学生追问"
    tw = od.textlength(tag, font=f_tag)
    tx1 = w - int(round(24 * w / 1920.0))
    tx0 = int(tx1 - tw - 28)
    ty0 = int(round(14 * h / 1080.0))
    ty1 = ty0 + int(round(f_tag.size * 1.55))
    od.rounded_rectangle((tx0, ty0, tx1, ty1), radius=8, fill=(15, 23, 42, 185))
    od.text((tx0 + 14, ty0 + int(round(f_tag.size * 0.22))), tag, font=f_tag, fill=(255, 255, 255, 245))
    comp.alpha_composite(ov)
    frame_rgb = np.array(_draw_subtitle_pill(comp.convert("RGB"), f"学生：{question_text.strip()}", pal), dtype=np.uint8)
    n_frames = max(1, int(round(dur_s * container_fps)))
    return [frame_rgb for _ in range(n_frames)]


def render_visual_plan_png(
    plan: VisualPlan,
    slide_title: str,
    out_png: Path | str,
    theme: DeckTheme | None = None,
    canvas_size: tuple[int, int] = (1280, 720),
    subtitle_text: str = "",
) -> Path:
    w, h = canvas_size
    pal = _palette(theme)
    if theme and Path(theme.blank_slide_png).is_file():
        base = Image.open(theme.blank_slide_png).convert("RGB").resize((w, h), Image.LANCZOS)
    else:
        base = Image.new("RGB", (w, h), pal["bg"])
    draw = ImageDraw.Draw(base)
    f_title = pick_cjk_font(int(round(resolve_font_px(28.0, h))), bold=True)
    tx = int((theme.safe_zone_norm[0] if theme else 0.055) * w)
    ty = int(0.068 * h)
    draw.text((tx, ty), _norm_txt(slide_title), font=f_title, fill=pal["title"])

    contract = theme.get_style_contract() if theme is not None else default_style_contract()
    for prim in plan.primitives:
        nb = plan.layout.boxes_norm.get(prim.element_id)
        if not nb:
            continue
        box_px = (
            int(round(nb[0] * w)),
            int(round(nb[1] * h)),
            int(round((nb[0] + nb[2]) * w)),
            int(round((nb[1] + nb[3]) * h)),
        )
        _draw_primitive(draw, prim, box_px, pal, h, contract=contract)

    if subtitle_text:
        base = _draw_subtitle_pill(base, subtitle_text, pal, theme=theme)

    out_p = Path(out_png)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    base.save(out_p)
    return out_p


def render_stepwise_frames(
    plan: VisualPlan,
    slide_title: str,
    total_dur_s: float,
    out_final_png: Path | str,
    theme: DeckTheme | None = None,
    canvas_size: tuple[int, int] = (1920, 1080),
    container_fps: int = 24,
    step_fps: int = 12,
    subtitle_text: str = "",
    beat_timings: list[dict[str, Any]] | None = None,
) -> tuple[list[np.ndarray], dict[str, Any]]:
    """Adaptive-FPS stepwise reveal frames for offline MP4 assembly."""
    w, h = canvas_size
    pal = _palette(theme)
    if theme and Path(theme.blank_slide_png).is_file():
        base_img = Image.open(theme.blank_slide_png).convert("RGBA").resize((w, h), Image.LANCZOS)
    else:
        base_img = Image.new("RGBA", (w, h), pal["bg"] + (255,))
    bd = ImageDraw.Draw(base_img)
    f_title = pick_cjk_font(int(round(resolve_font_px(28.0, h))), bold=True)
    bd.text((int((theme.safe_zone_norm[0] if theme else 0.055) * w), int(0.068 * h)), _norm_txt(slide_title), font=f_title, fill=pal["title"] + (255,))

    overlays: list[tuple[float, float, Image.Image]] = []
    contract = theme.get_style_contract() if theme is not None else default_style_contract()
    n_p = max(1, len(plan.primitives))
    reveal_window = min(max(1.2, total_dur_s * 0.45), 3.6)
    for idx, prim in enumerate(plan.primitives):
        nb = plan.layout.boxes_norm.get(prim.element_id)
        if not nb:
            continue
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        box_px = (int(round(nb[0] * w)), int(round(nb[1] * h)), int(round((nb[0] + nb[2]) * w)), int(round((nb[1] + nb[3]) * h)))
        _draw_primitive(od, prim, box_px, pal, h, contract=contract)
        t_start = idx * (reveal_window / float(n_p))
        overlays.append((t_start, 0.45, ov))

    def _active_sub(t_sec: float) -> str:
        if beat_timings:
            for b in beat_timings:
                if float(b.get("start_s", 0.0)) <= t_sec <= float(b.get("end_s", 0.0)) + 1e-6:
                    return str(b.get("subtitle_text", ""))
            return str(beat_timings[-1].get("subtitle_text", subtitle_text))
        return subtitle_text

    n_frames = max(1, int(round(total_dur_s * container_fps)))
    stride = max(1, int(round(container_fps / float(max(1, step_fps)))))
    last_anim_t = max((ts + td for ts, td, _ in overlays), default=0.0)
    frames: list[np.ndarray] = []
    unique_rendered = 0
    cached_rgb: np.ndarray | None = None
    last_sub_key: str | None = None

    for fi in range(n_frames):
        t = fi / float(container_fps)
        cur_sub = _active_sub(t)
        sub_changed = (cur_sub != last_sub_key)
        need_render = (
            (fi == 0)
            or sub_changed
            or (t <= last_anim_t + 0.05 and fi % stride == 0)
            or (cached_rgb is None)
            or (t > last_anim_t and t - 1.0 / container_fps <= last_anim_t)
        )
        if need_render:
            canvas = base_img.copy()
            for ts, td, ov in overlays:
                if t < ts:
                    continue
                u = min(1.0, (t - ts) / max(0.05, td))
                if u >= 1.0:
                    canvas.alpha_composite(ov)
                else:
                    e = 1.0 - (1.0 - u) ** 3
                    arr = np.array(ov, dtype=np.float32)
                    arr[:, :, 3] *= e
                    canvas.alpha_composite(Image.fromarray(arr.astype(np.uint8), "RGBA"))
            rgb_img = canvas.convert("RGB")
            if cur_sub:
                rgb_img = _draw_subtitle_pill(rgb_img, cur_sub, pal, theme=theme)
            cached_rgb = np.array(rgb_img, dtype=np.uint8)
            last_sub_key = cur_sub
            unique_rendered += 1
        assert cached_rgb is not None
        frames.append(cached_rgb)

    out_p = Path(out_final_png)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(frames[-1]).save(out_p)
    return frames, {
        "total_frames": n_frames,
        "unique_rendered": unique_rendered,
        "saved_ratio_pct": round(100.0 * (1.0 - unique_rendered / float(max(1, n_frames))), 1),
    }
