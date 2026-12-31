#!/usr/bin/env python3
"""Broadcast-grade Skia drawing primitives & 7 general motion templates for SmartCourse Film Engine.

Zero per-course hardcoding: every template renders strictly from a declarative JSON slide spec
and adapts automatically to the selected discipline Theme.
"""
from __future__ import annotations

import functools
import math
import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import skia as sk

from themes import H, Theme, W, hex_color


# ---------------------------------------------------------------------------
# Easing & Math Helpers
# ---------------------------------------------------------------------------
def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def mix(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smooth(x: float) -> float:
    x = clamp(x)
    return x * x * (3.0 - 2.0 * x)


def ease_out_cubic(x: float) -> float:
    x = clamp(x)
    return 1.0 - (1.0 - x) ** 3


def intro(t: float, start: float, dur: float = 0.50) -> float:
    return ease_out_cubic((t - start) / max(dur, 1e-3))


def paint(c: str, a: float = 1.0, stroke: float = 0.0) -> sk.Paint:
    p = sk.Paint(AntiAlias=True, Color=hex_color(c, a))
    if stroke > 0:
        p.setStyle(sk.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(sk.Paint.kRound_Cap)
        p.setStrokeJoin(sk.Paint.kRound_Join)
    return p


def grad_paint(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    cols: list[str],
    a: float = 1.0,
    pos: list[float] | None = None,
) -> sk.Paint:
    p = sk.Paint(AntiAlias=True)
    ci = [hex_color(c, a) for c in cols]
    if pos is not None:
        p.setShader(sk.GradientShader.MakeLinear([(x1, y1), (x2, y2)], ci, pos))
    else:
        p.setShader(sk.GradientShader.MakeLinear([(x1, y1), (x2, y2)], ci))
    return p


import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Typography, Per-Char Fallback & Baseline Math Sub/Superscript Renderer
# ---------------------------------------------------------------------------
FM = sk.FontMgr.RefDefault()
_FALLBACK_FAMILIES = [
    "PingFang SC",
    "Hiragino Sans GB",
    "Noto Sans CJK SC",
    "WenQuanYi Micro Hei",
    "STIXGeneral",
    "DejaVu Sans",
    "Times New Roman",
    "Arial Unicode MS",
    "Apple Symbols",
]
_NO_LINE_START = set("，。、；：！？）》】”’,.!?;:)]}")

# Direct font-file fallbacks for headless Linux servers (e.g. HIT Ubuntu 22.04 without fontconfig)
_LINUX_FONT_CANDIDATES: dict[str, list[str]] = {
    "cjk_regular": [
        os.environ.get("SMARTCOURSE_FONT_CJK", ""),
        "/root/fh2/smartcourse/film_qa_v2/fonts/NotoSansCJKsc-Regular.otf",
        "/root/fh2/smartcourse/film_qa_v2/fonts/cjk_regular.otf",
        "/root/fh2/smartcourse/v2-runtime/m4-avatar/fonts/cjk.otf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ],
    "cjk_bold": [
        os.environ.get("SMARTCOURSE_FONT_CJK_BOLD", ""),
        "/root/fh2/smartcourse/film_qa_v2/fonts/NotoSansCJKsc-Bold.otf",
        "/root/fh2/smartcourse/film_qa_v2/fonts/cjk_bold.otf",
        "/root/fh2/smartcourse/film_qa_v2/fonts/NotoSansCJKsc-Regular.otf",
        "/root/fh2/smartcourse/v2-runtime/m4-avatar/fonts/cjk.otf",
    ],
    "math": [
        os.environ.get("SMARTCOURSE_FONT_MATH", ""),
        "/root/fh2/smartcourse/film_qa_v2/fonts/math_sans.ttf",
        "/root/fh2/smartcourse/film_qa_v2/fonts/DejaVuSans.ttf",
        "/root/fh2/smartcourse/envs/manim/fonts/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ],
    "mono_regular": [
        "/root/fh2/smartcourse/envs/manim/fonts/SourceCodePro-Regular.ttf",
        "/root/fh2/smartcourse/envs/manim/fonts/DejaVuSans.ttf",
    ],
    "mono_bold": [
        "/root/fh2/smartcourse/envs/manim/fonts/SourceCodePro-Bold.ttf",
        "/root/fh2/smartcourse/envs/manim/fonts/SourceCodePro-Semibold.ttf",
    ],
}


@functools.lru_cache(None)
def _load_file_tf(role: str) -> sk.Typeface | None:
    for p in _LINUX_FONT_CANDIDATES.get(role, []):
        if p and Path(p).is_file():
            tf = sk.Typeface.MakeFromFile(p)
            if tf is not None:
                return tf
    return None


@functools.lru_cache(None)
def _linux_fallback_tfs(bold: bool = False) -> tuple[sk.Typeface, ...]:
    roles = ["cjk_bold", "cjk_regular", "math", "mono_bold"] if bold else ["cjk_regular", "cjk_bold", "math", "mono_regular"]
    seen: list[sk.Typeface] = []
    for r in roles:
        tf = _load_file_tf(r)
        if tf is not None:
            seen.append(tf)
    return tuple(seen)


@functools.lru_cache(None)
def get_tf(family: str, bold: bool = False, italic: bool = False) -> sk.Typeface:
    slant = sk.FontStyle.kItalic_Slant if italic else sk.FontStyle.kUpright_Slant
    weight = sk.FontStyle.kBold_Weight if bold else sk.FontStyle.kNormal_Weight
    style = sk.FontStyle(weight, sk.FontStyle.kNormal_Width, slant)
    # Handle explicit file-role keys used by Linux per-char fallback
    if family.startswith("__file__:"):
        tf_f = _load_file_tf(family.split(":", 1)[1])
        if tf_f is not None:
            return tf_f
    tf = FM.matchFamilyStyle(family, style)
    if tf is not None:
        return tf
    # Cross-platform fallback when system fontconfig has no matching family (e.g. headless Linux)
    fam_l = family.lower()
    if any(k in fam_l for k in ("mono", "menlo", "courier", "code", "consolas")):
        tf = _load_file_tf("mono_bold" if bold else "mono_regular")
    elif any(k in fam_l for k in ("stix", "times", "symbol", "dejavu", "math")):
        tf = _load_file_tf("math")
    if tf is None:
        tf = _load_file_tf("cjk_bold" if bold else "cjk_regular") or _load_file_tf("cjk_regular") or _load_file_tf("math")
    if tf is None:
        tf = FM.matchFamilyStyle("PingFang SC", sk.FontStyle.Normal()) or sk.Typeface.MakeDefault()
    return tf


@functools.lru_cache(None)
def get_font(family: str, size: float, bold: bool = False, italic: bool = False) -> sk.Font:
    tf = get_tf(family, bold, italic)
    f = sk.Font(tf, float(size))
    f.setSubpixel(True)
    f.setEdging(sk.Font.Edging.kAntiAlias)
    f.setHinting(sk.FontHinting.kNone)
    # Synthesize faux bold when Linux fallback typeface has only a single regular weight
    if bold and tf is not None and tf.fontStyle().weight() < sk.FontStyle.kSemiBold_Weight:
        f.setEmbolden(True)
    return f


@functools.lru_cache(8192)
def layout_runs(s: str, sz: float, bold: bool, family: str, italic: bool = False):
    out: list[list[Any]] = []
    file_roles = ["__file__:cjk_bold", "__file__:cjk_regular", "__file__:math", "__file__:mono_bold"] if bold else ["__file__:cjk_regular", "__file__:math", "__file__:mono_regular"]
    for ch in s:
        tf0 = get_tf(family, bold, italic)
        if tf0 and tf0.unicharToGlyph(ord(ch)):
            fn = family
        else:
            fn = family
            matched = False
            for cand in _FALLBACK_FAMILIES:
                tfc = FM.matchFamilyStyle(cand, sk.FontStyle.Normal())
                if tfc and tfc.unicharToGlyph(ord(ch)):
                    fn = cand
                    matched = True
                    break
            if not matched:
                for fr in file_roles:
                    tfc = get_tf(fr, bold, italic)
                    if tfc and tfc.unicharToGlyph(ord(ch)):
                        fn = fr
                        break
        if not out or out[-1][0] != fn:
            out.append([fn, ch])
        else:
            out[-1][1] += ch
    drawn = []
    x = 0.0
    for fn, seg in out:
        font = get_font(fn, sz, bold, italic)
        w = float(font.measureText(seg))
        drawn.append((seg, font, x))
        x += w
    return drawn, x


def draw_text(
    canvas: sk.Canvas,
    s: str,
    x: float,
    y: float,
    sz: float = 36,
    c: str = "#ffffff",
    bold: bool = False,
    align: float = 0.0,
    a: float = 1.0,
    family: str = "PingFang SC",
    maxw: float | None = None,
    italic: bool = False,
) -> float:
    if not s or a <= 0.002:
        return 0.0
    runs_d, w = layout_runs(s, sz, bold, family, italic)
    sc = min(1.0, maxw / max(w, 1e-3)) if maxw else 1.0
    canvas.save()
    canvas.translate(x - w * sc * align, y)
    canvas.scale(sc, sc)
    pt = paint(c, a)
    for seg, font, xx in runs_d:
        canvas.drawString(seg, xx, 0, font, pt)
    canvas.restore()
    return w * sc


def draw_en(
    canvas: sk.Canvas,
    s: str,
    x: float,
    y: float,
    sz: float = 22,
    c: str = "#c9e9ff",
    a: float = 1.0,
    align: float = 0.0,
    maxw: float | None = None,
) -> float:
    return draw_text(canvas, s, x, y, sz, c, True, align, a, "Avenir Next", maxw)


_MATH_BASE = r"[A-Za-zωθΣσℓαβγδλΩΓτΘΨφμ]"
_MATH_SUB = r"[A-Za-z0-9☉•·ℓΛΩΘΨθφσμπαβγδλ]+"
_MATH_TOKEN_RE = re.compile(
    rf"({_MATH_BASE}{{1,2}})_(\{{[^}}]+\}}|{_MATH_SUB})"
    rf"|([A-Za-z0-9ωθΣσℓαβΩΘΨφμ|\)\]]{{1,3}})\^(\{{[^}}]+\}}|[\-+]?[A-Za-z0-9ℓ]+)"
    r"|([A-Za-z]+_[A-Za-z0-9_]+)"
    r"|([A-Za-zωθΣσℓαβγδλΩΓτΘΨφμ]+)"
    r"|([≥≤±≈≠→←·+=<>,()/\[\]|0-9.\-%]+)"
    r"|([^\sA-Za-zωθΣσℓαβγδλΩΓτΘΨφμ≥≤±≈≠→←·+=<>,()/\[\]|0-9.\-%_^\u0000]+)"
    r"|(\s+)"
)


def _measure_math_parts(expr: str, sz: float, bold: bool):
    parts = []
    pos = 0
    for m in _MATH_TOKEN_RE.finditer(expr):
        if m.start() > pos:
            raw = expr[pos : m.start()]
            _, w = layout_runs(raw, sz, bold, "PingFang SC", False)
            parts.append((raw, "PingFang SC", sz, bold, False, 0.0, w))
        pos = m.end()
        if m.group(1) is not None:
            base, sub = m.group(1), m.group(2).strip("{}")
            is_ital = base not in ("Σ", "Ω", "Γ", "Θ", "Ψ", "Λ") and len(base) <= 2
            _, wb = layout_runs(base, sz * 1.04, bold, "STIXGeneral", is_ital)
            parts.append((base, "STIXGeneral", sz * 1.04, bold, is_ital, 0.0, wb))
            sub_sz = sz * 0.66
            sub_ital = sub.isalpha() and len(sub) <= 2 and sub not in ("Λ", "Ω", "Σ", "Γ")
            _, ws = layout_runs(sub, sub_sz, bold, "STIXGeneral", sub_ital)
            parts.append((sub, "STIXGeneral", sub_sz, bold, sub_ital, sz * 0.22, ws + sz * 0.04))
        elif m.group(3) is not None:
            base, sup = m.group(3), m.group(4).strip("{}")
            is_ital = base.isalpha() and len(base) <= 2 and base not in ("Σ", "Ω", "Γ", "Θ", "Ψ", "Λ")
            _, wb = layout_runs(base, sz * 1.04, bold, "STIXGeneral", is_ital)
            parts.append((base, "STIXGeneral", sz * 1.04, bold, is_ital, 0.0, wb))
            sup_sz = sz * 0.64
            _, ws = layout_runs(sup, sup_sz, bold, "STIXGeneral", sup.isalpha())
            parts.append((sup, "STIXGeneral", sup_sz, bold, sup.isalpha(), -sz * 0.35, ws + sz * 0.04))
        elif m.group(5) is not None:
            # Multi-char snake_case or UPPER_SNAKE_CASE code identifier (preserve literal underscore!)
            tok = m.group(5)
            _, w = layout_runs(tok, sz * 0.94, bold, "Avenir Next", False)
            parts.append((tok, "Avenir Next", sz * 0.94, bold, False, 0.0, w))
        elif m.group(6) is not None:
            tok = m.group(6)
            if tok in ("x", "y", "z", "w", "ω", "θ", "φ", "i", "m", "n", "f", "r", "K", "ℓ", "σ", "α", "β", "μ"):
                fam, ital, tsz = "STIXGeneral", True, sz * 1.04
            elif tok in ("Σ", "Ω", "Γ", "Θ", "Ψ", "Λ"):
                fam, ital, tsz = "STIXGeneral", False, sz * 1.04
            else:
                fam, ital, tsz = "Avenir Next", False, sz * 0.96
            _, w = layout_runs(tok, tsz, bold, fam, ital)
            parts.append((tok, fam, tsz, bold, ital, 0.0, w))
        elif m.group(7) is not None:
            tok = m.group(7)
            _, w = layout_runs(tok, sz * 1.0, bold, "STIXGeneral", False)
            parts.append((tok, "STIXGeneral", sz * 1.0, bold, False, 0.0, w))
        elif m.group(8) is not None:
            tok = m.group(8)
            _, w = layout_runs(tok, sz, bold, "PingFang SC", False)
            parts.append((tok, "PingFang SC", sz, bold, False, 0.0, w))
        elif m.group(9) is not None:
            tok = m.group(9)
            _, w = layout_runs(tok, sz, bold, "PingFang SC", False)
            parts.append((tok, "PingFang SC", sz, bold, False, 0.0, w))
    if pos < len(expr):
        raw = expr[pos:]
        _, w = layout_runs(raw, sz, bold, "PingFang SC", False)
        parts.append((raw, "PingFang SC", sz, bold, False, 0.0, w))
    return parts, sum(p[6] for p in parts)


def draw_math(
    canvas: sk.Canvas,
    expr: str,
    x: float,
    y: float,
    sz: float = 34,
    c: str = "#ffffff",
    bold: bool = False,
    align: float = 0.0,
    a: float = 1.0,
    maxw: float | None = None,
) -> float:
    if not expr or a <= 0.002:
        return 0.0
    parts, total_w = _measure_math_parts(expr, sz, bold)
    sc = min(1.0, maxw / max(total_w, 1e-3)) if maxw else 1.0
    canvas.save()
    canvas.translate(x - total_w * sc * align, y)
    canvas.scale(sc, sc)
    cur_x = 0.0
    pt = paint(c, a)
    for tok, fam, tsz, bld, ital, dy, w in parts:
        runs_d, _ = layout_runs(tok, tsz, bld, fam, ital)
        for seg, font, rx in runs_d:
            canvas.drawString(seg, cur_x + rx, dy, font, pt)
        cur_x += w
    canvas.restore()
    return total_w * sc


def wrap_text_clean(text: str, max_w: float, sz: float, bold: bool = False) -> list[str]:
    """Wrap mixed CJK + English cleanly: never split ASCII/math tokens, prevent hanging punctuation & 1-2 char CJK widow lines."""
    tokens = re.findall(r"[A-Za-z0-9ωθΣσℓαβγδλΩΓτΘΨφμΛ_.\-+/:^|()]+|\s+|.", text)
    lines: list[str] = []
    cur = ""
    no_line_end = set("（(《“‘【[")
    for tok in tokens:
        if tok == "\n":
            lines.append(cur.rstrip())
            cur = ""
            continue
        cand = cur + tok
        _, cw = _measure_math_parts(cand, sz, bold)
        if cw <= max_w or not cur:
            cur = cand
        else:
            if len(tok) == 1 and tok in _NO_LINE_START:
                cur = cand
            elif cur and cur[-1] in no_line_end:
                lines.append(cur[:-1].rstrip())
                cur = cur[-1] + tok.lstrip()
            else:
                lines.append(cur.rstrip())
                cur = tok.lstrip()
    if cur.strip():
        lines.append(cur.rstrip())
    if not lines:
        return [""]
    # Widow prevention: if the final line is a tiny 1-2 CJK char orphan (like "分" or "渲染"), rebalance 2 chars from previous line
    if len(lines) >= 2:
        last = lines[-1].strip()
        prev = lines[-2].rstrip()
        is_tiny_cjk = 1 <= len(last) <= 2 and all(ord(ch) > 127 for ch in last)
        if is_tiny_cjk and len(prev) >= 6:
            pull = 2
            while pull < min(4, len(prev) - 3) and prev[-pull] in _NO_LINE_START:
                pull += 1
            cand_prev = prev[:-pull].rstrip()
            cand_last = prev[-pull:] + last
            _, w_last = _measure_math_parts(cand_last, sz, bold)
            if cand_prev and cand_prev[-1] not in no_line_end and w_last <= max_w:
                lines[-2] = cand_prev
                lines[-1] = cand_last
    return lines


def draw_wrapped_math(
    canvas: sk.Canvas,
    text: str,
    x: float,
    y: float,
    max_w: float,
    sz: float = 28,
    c: str = "#ffffff",
    bold: bool = False,
    a: float = 1.0,
    line_h: float | None = None,
    max_lines: int = 4,
    align: float = 0.0,
) -> int:
    if not text or a <= 0.002:
        return 0
    lines = wrap_text_clean(text, max_w, sz, bold)[:max_lines]
    lh = line_h or (sz * 1.44)
    for i, ln in enumerate(lines):
        draw_math(canvas, ln, x, y + i * lh, sz=sz, c=c, bold=bold, align=align, a=a, maxw=max_w)
    return len(lines)


# ---------------------------------------------------------------------------
# Vector Primitives
# ---------------------------------------------------------------------------
def box(
    canvas: sk.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    r: float = 0.0,
    c: str | sk.Paint = "#ffffff",
    a: float = 1.0,
    stroke: float = 0.0,
) -> None:
    if w <= 0 or h <= 0 or a <= 0.002:
        return
    pt = c if isinstance(c, sk.Paint) else paint(c, a, stroke)
    canvas.drawRoundRect(sk.Rect.MakeXYWH(x, y, w, h), r, r, pt)


def dot(canvas: sk.Canvas, x: float, y: float, r: float, c: str, a: float = 1.0, stroke: float = 0.0) -> None:
    if r > 0 and a > 0.002:
        canvas.drawCircle(x, y, r, paint(c, a, stroke))


def line(canvas: sk.Canvas, x1: float, y1: float, x2: float, y2: float, c: str, a: float = 1.0, w: float = 2.0) -> None:
    if a > 0.002:
        canvas.drawLine(x1, y1, x2, y2, paint(c, a, w))


def polygon(canvas: sk.Canvas, pts: list[tuple[float, float]], c: str, a: float = 1.0) -> None:
    if a <= 0.002 or len(pts) < 3:
        return
    q = sk.Path()
    q.moveTo(*pts[0])
    for pt in pts[1:]:
        q.lineTo(*pt)
    q.close()
    canvas.drawPath(q, paint(c, a))


def glow(canvas: sk.Canvas, x: float, y: float, r: float, c: str, a: float) -> None:
    if a <= 0.002 or r <= 0:
        return
    g = sk.Paint(AntiAlias=True)
    g.setShader(
        sk.GradientShader.MakeRadial(
            (x, y),
            r,
            [hex_color(c, a), hex_color(c, a * 0.36), hex_color(c, 0.0)],
            [0.0, 0.44, 1.0],
        )
    )
    canvas.drawCircle(x, y, r, g)


def panel(
    canvas: sk.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    theme: Theme,
    r: float = 22.0,
    light: bool = True,
    active: bool = False,
    a: float = 1.0,
) -> None:
    if a <= 0.002:
        return
    # Soft layered drop shadows
    box(canvas, x, y + 12, w, h, r, "#020c1b", 0.28 * a)
    box(canvas, x, y + 4, w, h, r, "#010814", 0.18 * a)
    if active:
        glow(canvas, x + w * 0.5, y + h * 0.5, max(w, h) * 0.62, theme.highlight, 0.14 * a)
    if light:
        cols = [theme.white, theme.paper_alt] if not active else [theme.white, "#fff8e6"]
        box(canvas, x, y, w, h, r, grad_paint(x, y, x + w * 0.45, y + h, cols, a))
        bc = theme.amber if active else theme.white
        box(canvas, x, y, w, h, r, bc, (0.92 if active else 0.72) * a, 3.0 if active else 1.8)
    else:
        cols = [theme.dark_card, theme.dark_glass]
        box(canvas, x, y, w, h, r, grad_paint(x, y, x + w * 0.35, y + h, cols, 0.90 * a))
        bc = theme.accent if active else theme.ice
        box(canvas, x, y, w, h, r, bc, (0.85 if active else 0.28) * a, 2.6 if active else 1.6)


def pop_begin(canvas: sk.Canvas, cx: float, cy: float, z: float, dx: float = 0.0, dy: float = 24.0, s: float = 0.96) -> None:
    canvas.save()
    canvas.translate(cx + (1.0 - z) * dx, cy + (1.0 - z) * dy)
    sc = mix(s, 1.0, z)
    canvas.scale(sc, sc)
    canvas.translate(-cx, -cy)
    if z < 0.999:
        canvas.saveLayerAlpha(None, int(clamp(z) * 255))


def pop_end(canvas: sk.Canvas, z: float) -> None:
    if z < 0.999:
        canvas.restore()
    canvas.restore()


def arrow(
    canvas: sk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    prog: float,
    c: str,
    w: float = 3.8,
    head: float = 15.0,
    a: float = 1.0,
) -> None:
    q = clamp(prog)
    if q <= 0.01 or a <= 0.002:
        return
    ux, uy = mix(x1, x2, q), mix(y1, y2, q)
    line(canvas, x1, y1, ux, uy, c, a, w)
    if q > 0.85:
        ha = a * clamp((q - 0.85) / 0.15)
        th = math.atan2(y2 - y1, x2 - x1)
        polygon(
            canvas,
            [
                (ux, uy),
                (ux - head * math.cos(th - 0.42), uy - head * math.sin(th - 0.42)),
                (ux - head * math.cos(th + 0.42), uy - head * math.sin(th + 0.42)),
            ],
            c,
            ha,
        )


def traveling_pulse(
    canvas: sk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    t: float,
    c: str,
    speed: float = 0.65,
    phase: float = 0.0,
    a: float = 1.0,
) -> None:
    if a <= 0.01:
        return
    u = (t * speed + phase) % 1.0
    px, py = mix(x1, x2, u), mix(y1, y2, u)
    glow(canvas, px, py, 16, c, 0.55 * a)
    dot(canvas, px, py, 5.2, "#ffffff", a)


def draw_corner_brackets(
    canvas: sk.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    c: str,
    a: float = 1.0,
    arm: float = 28.0,
    stroke: float = 4.5,
) -> None:
    """Clean non-occluding perimeter corner brackets (never slices across slide text)."""
    if a <= 0.01 or w <= 0 or h <= 0:
        return
    al = min(arm, w * 0.25, h * 0.25)
    # Top-left
    line(canvas, x, y, x + al, y, c, a, stroke)
    line(canvas, x, y, x, y + al, c, a, stroke)
    # Top-right
    line(canvas, x + w - al, y, x + w, y, c, a, stroke)
    line(canvas, x + w, y, x + w, y + al, c, a, stroke)
    # Bottom-left
    line(canvas, x, y + h, x + al, y + h, c, a, stroke)
    line(canvas, x, y + h - al, x, y + h, c, a, stroke)
    # Bottom-right
    line(canvas, x + w - al, y + h, x + w, y + h, c, a, stroke)
    line(canvas, x + w, y + h - al, x + w, y + h, c, a, stroke)


@functools.lru_cache(128)
def load_skia_image(img_path: str) -> sk.Image | None:
    p = Path(img_path)
    if not p.is_file():
        return None
    bgr = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
    if bgr is None:
        return None
    if bgr.ndim == 2:
        rgba = cv2.cvtColor(bgr, cv2.COLOR_GRAY2RGBA)
    elif bgr.shape[2] == 3:
        rgba = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGBA)
    else:
        rgba = cv2.cvtColor(bgr, cv2.COLOR_BGRA2RGBA)
    rgba = np.ascontiguousarray(rgba)
    info = sk.ImageInfo.Make(rgba.shape[1], rgba.shape[0], sk.ColorType.kRGBA_8888_ColorType, sk.AlphaType.kUnpremul_AlphaType)
    return sk.Image.fromarray(rgba, colorType=sk.ColorType.kRGBA_8888_ColorType, alphaType=sk.AlphaType.kUnpremul_AlphaType) if hasattr(sk.Image, "fromarray") else sk.Image.frombytes(rgba.tobytes(), (rgba.shape[1], rgba.shape[0]), sk.ColorType.kRGBA_8888_ColorType, sk.AlphaType.kUnpremul_AlphaType)


def draw_image_fit(
    canvas: sk.Canvas,
    img: sk.Image,
    x: float,
    y: float,
    w: float,
    h: float,
    r: float = 16.0,
    zoom: float = 1.0,
    focus_xy: tuple[float, float] = (0.5, 0.5),
    a: float = 1.0,
    bg_fill: str | None = None,
) -> tuple[float, float, float, float]:
    """Draw image inside rounded clip rect with optional smooth Ken Burns zoom/focus."""
    if img is None or a <= 0.01:
        return (x, y, w, h)
    iw, ih = float(img.width()), float(img.height())
    scale = min(w / max(iw, 1.0), h / max(ih, 1.0)) * zoom
    dw, dh = iw * scale, ih * scale
    fx, fy = focus_xy
    cx = x + w * 0.5
    cy = y + h * 0.5
    dx = cx - dw * fx
    dy = cy - dh * fy
    # Clamp pan so zoomed image doesn't expose empty margins unnecessarily
    if dw >= w:
        dx = clamp(dx, x + w - dw, x)
    else:
        dx = x + (w - dw) * 0.5
    if dh >= h:
        dy = clamp(dy, y + h - dh, y)
    else:
        dy = y + (h - dh) * 0.5

    canvas.save()
    rr = sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(x, y, w, h), r, r)
    canvas.clipRRect(rr, doAntiAlias=True)
    if bg_fill:
        box(canvas, x, y, w, h, 0, bg_fill, a)
    pt = sk.Paint(AntiAlias=True)
    pt.setAlphaf(clamp(a))
    canvas.drawImageRect(
        img,
        sk.Rect.MakeXYWH(0, 0, iw, ih),
        sk.Rect.MakeXYWH(dx, dy, dw, dh),
        sk.SamplingOptions(sk.FilterMode.kLinear, sk.MipmapMode.kLinear),
        pt,
    )
    canvas.restore()
    return (dx, dy, dw, dh)


# ---------------------------------------------------------------------------
# Persistent Studio Chrome, Floating Motes, Subtitles & Summary Pill
# ---------------------------------------------------------------------------
def draw_bg_animated(canvas: sk.Canvas, bg_img: sk.Image, theme: Theme, gt: float) -> None:
    canvas.drawImage(bg_img, 0, 0)
    for i in range(14):
        x = (i * 521 + gt * 7.5) % W
        y = 970 - ((i * 181 + gt * 13.0) % 880)
        glow(canvas, x, y, 8 + (i % 3) * 5, theme.accent, 0.085)
        dot(canvas, x, y, 1.7, theme.ice, 0.22)


def draw_chrome(
    canvas: sk.Canvas,
    theme: Theme,
    course_tag: str,
    section_label: str,
    course_code: str,
    slide_idx: int,
    total_slides: int,
    t: float,
    seg_dur: float,
    teacher_on_screen: bool = False,
) -> None:
    a = intro(t, -0.04, 0.42)
    canvas.save()
    canvas.translate(-680 * (1.0 - a), 0)
    # Drop shadow
    box(canvas, 0, 48, 660, 82, 12, "#020c1b", 0.32)
    # Slanted subject badge
    polygon(canvas, [(0, 44), (206, 44), (182, 124), (0, 124)], theme.ribbon_main)
    polygon(canvas, [(0, 44), (30, 44), (8, 124), (0, 124)], theme.ribbon_stripe)
    # White frost section pill
    box(canvas, 206, 45, 444, 78, 10, grad_paint(190, 40, 650, 128, [theme.white, theme.ribbon_pill_end]))
    polygon(canvas, [(196, 45), (228, 45), (228, 123), (176, 123)], theme.white)
    draw_text(canvas, course_tag, 102, 95, 27, theme.white, True, align=0.5, maxw=160)
    draw_math(canvas, section_label, 224, 97, sz=32, c=theme.ink, bold=True, align=0.0, maxw=412)
    line(canvas, 0, 125, 636, 125, theme.accent, 0.85, 2.2)
    canvas.restore()

    # Right course code + domain
    draw_en(canvas, f"SMARTCOURSE  /  {course_code}", 1852, 76, 20, theme.ice, 0.88, align=1.0)
    draw_en(canvas, theme.domain_en, 1852, 102, 14, theme.accent, 0.72, align=1.0)

    # Sleek bottom progress bar (stays cleanly left of teacher & fits 3-digit page counts like 141 / 141)
    if teacher_on_screen:
        bar_x0, bar_w = 84, 1000
        num_x = 1226
    else:
        bar_x0, bar_w = 96, 1590
        num_x = 1852
    draw_en(canvas, f"{slide_idx:02d}  /  {total_slides:02d}", num_x, 952, 22, theme.ice, 0.88, align=1.0)
    line(canvas, bar_x0, 946, bar_x0 + bar_w, 946, theme.ice, 0.22, 2.5)
    frac = clamp((slide_idx - 1 + clamp(t / max(seg_dur, 0.5))) / max(total_slides, 1))
    line(canvas, bar_x0, 946, bar_x0 + bar_w * frac, 946, theme.accent, 0.92, 3.6)

    # AI synthesis subtle badge
    bx, by, bw, bh = 1756, 1016, 114, 34
    box(canvas, bx, by, bw, bh, 17, theme.dark_glass, 0.64)
    box(canvas, bx, by, bw, bh, 17, theme.ice, 0.28, 1.1)
    draw_text(canvas, "AI 合成" if teacher_on_screen else "AI 动效", bx + bw * 0.5, by + 23, 18, theme.ice, False, align=0.5, a=0.92)


def draw_subtitle_pill(
    canvas: sk.Canvas,
    theme: Theme,
    text: str,
    a: float = 1.0,
    teacher_on_screen: bool = False,
    beat_prog: float = 0.0,
) -> None:
    """Broadcast-grade balanced 1–2 line subtitle pill with subtle beat progress bar."""
    if not text or a <= 0.02:
        return
    if teacher_on_screen:
        x = 76.0
        w = 1152.0
        cx = x + w * 0.5
        sz_single = 27.0
        sz_double = 23.0
    else:
        w = 1520.0
        x = (W - w) * 0.5
        cx = W * 0.5
        sz_single = 30.0
        sz_double = 25.0

    inner_w = w - 76.0
    _, single_w = _measure_math_parts(text, sz_single, False)
    if single_w <= inner_w * 1.04:
        lines = [text]
        sz = sz_single
        y = 974.0
        h = 74.0
    else:
        # Always split long subtitles into 2 visually balanced lines (never a 1-2 char orphan on line 2!)
        tokens = re.findall(r"[A-Za-z0-9ωθΣσℓαβγδλΩΓτΘΨφμΛ_.\-+/:^|()]+|\s+|.", text)
        best_split = None
        best_score = 1e18
        no_end = set("（(《“‘【[")
        pref_break = set("：，、；。！？→⇒|,:;")
        prefix = ""
        for idx_t in range(1, len(tokens)):
            prefix += tokens[idx_t - 1]
            left = prefix.strip()
            right = "".join(tokens[idx_t:]).strip()
            if not left or not right:
                continue
            if left[-1] in no_end or right[0] in _NO_LINE_START:
                continue
            _, wl = _measure_math_parts(left, sz_double, False)
            _, wr = _measure_math_parts(right, sz_double, False)
            # Penalize imbalance, overflow, and splitting inside parentheses; reward clause punctuation near center
            overflow = max(0.0, wl - inner_w) * 4.0 + max(0.0, wr - inner_w) * 4.0
            imbalance = abs(wl - wr)
            open_p = (left.count("（") + left.count("(")) - (left.count("）") + left.count(")"))
            paren_pen = 240.0 if open_p > 0 else 0.0
            if left[-1] in pref_break:
                bonus = -260.0
            elif tokens[idx_t - 1].isspace():
                bonus = -40.0
            else:
                bonus = 0.0
            score = imbalance + overflow + paren_pen + bonus
            if score < best_score:
                best_score = score
                best_split = (left, right)
        lines = list(best_split) if best_split else wrap_text_clean(text, inner_w * 0.94, sz_double, False)[:2]
        sz = sz_double
        y = 966.0
        h = 88.0

    # Deep frosted backdrop + subtle crisp border
    box(canvas, x, y + 6, w, h, 20, "#010814", 0.36 * a)
    box(canvas, x, y, w, h, 20, "#020b18", 0.82 * a)
    box(canvas, x, y, w, h, 20, theme.ice, 0.24 * a, 1.3)
    box(canvas, x + 20, y + 16, 5, h - 32, 2.5, theme.accent, 0.92 * a)

    # Subtle synced progress accent along bottom rim of pill
    bp = clamp(beat_prog)
    if bp > 0.01:
        px0 = x + 36.0
        pw_tot = w - 72.0
        line(canvas, px0, y + h - 4.0, px0 + pw_tot, y + h - 4.0, theme.ice, 0.14 * a, 2.0)
        line(canvas, px0, y + h - 4.0, px0 + pw_tot * bp, y + h - 4.0, theme.accent, 0.78 * a, 2.6)

    if len(lines) == 1:
        draw_math(canvas, lines[0], cx + 8, y + 48, sz=sz, c=theme.white, bold=False, align=0.5, a=a, maxw=inner_w)
    else:
        draw_math(canvas, lines[0], cx + 8, y + 36, sz=sz, c=theme.white, bold=False, align=0.5, a=a, maxw=inner_w)
        draw_math(canvas, lines[1], cx + 8, y + 69, sz=sz, c=theme.ice, bold=False, align=0.5, a=a, maxw=inner_w)


def render_intro_bumper(
    canvas: sk.Canvas,
    bg_img: sk.Image,
    theme: Theme,
    course_tag: str,
    course_code: str,
    headline: str,
    subhead: str,
    total_slides: int,
    t: float,
    dur: float = 3.2,
) -> None:
    """Theme-matched cinematic opening bumper animation (3.2s) before Slide 1."""
    draw_bg_animated(canvas, bg_img, theme, t * 1.4)
    p = clamp(t / max(dur, 0.5))
    a_in = intro(t, 0.05, 0.55)
    a_out = clamp((dur - t) / 0.45)
    env_a = min(a_in, a_out)

    cx, cy = W * 0.5, H * 0.50

    # 1. Volumetric studio bloom & subtle animated architectural grid
    bloom_r = mix(220.0, 620.0, ease_out_cubic(clamp(p * 1.35)))
    glow(canvas, cx, cy - 36, bloom_r, theme.accent, 0.24 * env_a)
    glow(canvas, cx, cy - 36, bloom_r * 0.55, theme.highlight, 0.12 * env_a)

    # Expanding orbital concentric studio rings
    for idx, (base_r, spd, alp) in enumerate([(260.0, 0.45, 0.24), (350.0, -0.32, 0.16), (445.0, 0.22, 0.10)]):
        r_now = base_r * mix(0.76, 1.04, ease_out_cubic(clamp((t - idx * 0.12) / 1.1)))
        dot(canvas, cx, cy - 36, r_now, theme.accent if idx == 0 else theme.ice, alp * env_a, stroke=1.6)
        ang = t * spd + idx * 1.9
        ox = cx + math.cos(ang) * r_now
        oy = (cy - 36) + math.sin(ang) * r_now
        glow(canvas, ox, oy, 18.0, theme.highlight if idx == 0 else theme.accent, 0.45 * env_a)
        dot(canvas, ox, oy, 4.5, theme.white, 0.90 * env_a)

    # 2. Luminous center sweep bars (top & bottom cinematic frame lines)
    bar_w = 1360.0 * ease_out_cubic(clamp((t - 0.12) / 0.72))
    line(canvas, cx - bar_w * 0.5, 224, cx + bar_w * 0.5, 224, theme.accent, 0.52 * env_a, 2.0)
    line(canvas, cx - bar_w * 0.5, 846, cx + bar_w * 0.5, 846, theme.accent, 0.52 * env_a, 2.0)
    if bar_w > 40:
        traveling_pulse(canvas, cx - bar_w * 0.5, 224, cx + bar_w * 0.5, 224, t, theme.highlight, speed=0.55, a=env_a)
        traveling_pulse(canvas, cx + bar_w * 0.5, 846, cx - bar_w * 0.5, 846, t, theme.accent, speed=0.55, a=env_a)

    # 3. Animated geometric emblem above course title
    a_emb = intro(t, 0.10, 0.60) * a_out
    _draw_hero_emblem(canvas, theme, cx, 336, t * 1.4, a_emb)

    # 4. Studio kicker & discipline pill
    a_kick = intro(t, 0.28, 0.52) * a_out
    if a_kick > 0.01:
        draw_en(canvas, f"SMARTCOURSE STUDIO   ·   {theme.domain_en}", cx, 452, sz=22, c=theme.accent, a=0.92 * a_kick, align=0.5, maxw=1380)

    # 5. Bold course title reveal with subtle upward lift
    a_ttl = intro(t, 0.42, 0.62) * a_out
    if a_ttl > 0.01:
        dy_t = 28.0 * (1.0 - a_ttl)
        draw_math(canvas, headline, cx, 554 + dy_t, sz=72, c=theme.white, bold=True, align=0.5, a=a_ttl, maxw=1480)
        if subhead:
            draw_math(canvas, subhead, cx, 624 + dy_t * 0.7, sz=30, c=theme.ice, bold=False, align=0.5, a=0.92 * a_ttl, maxw=1380)

    # 6. Discipline theme + specs badge bar
    a_meta = intro(t, 0.75, 0.55) * a_out
    if a_meta > 0.01:
        pw, ph = 860.0, 58.0
        px, py = cx - pw * 0.5, 694.0 + 18.0 * (1.0 - a_meta)
        box(canvas, px, py, pw, ph, 29, theme.dark_card, 0.86 * a_meta)
        box(canvas, px, py, pw, ph, 29, theme.accent, 0.55 * a_meta, 1.6)
        box(canvas, px + 16, py + 11, 146, 36, 18, theme.ribbon_main, a_meta)
        draw_text(canvas, course_tag, px + 89, py + 36, 20, theme.white, True, align=0.5, maxw=132, a=a_meta)
        meta_txt = f"{course_code}   ·   {theme.name_zh}主题   ·   全课 {total_slides} 页数字人精讲"
        draw_math(canvas, meta_txt, px + 184, py + 37, sz=22, c=theme.ice, bold=False, align=0.0, a=a_meta, maxw=pw - 210)

    # Smooth black curtain reveal at very start (0..0.38s)
    if t < 0.38:
        box(canvas, 0, 0, W, H, 0, "#01060f", clamp(1.0 - t / 0.38))


def render_outro_bumper(
    canvas: sk.Canvas,
    bg_img: sk.Image,
    theme: Theme,
    course_tag: str,
    course_code: str,
    headline: str,
    total_slides: int,
    host_count: int,
    mech_count: int,
    t: float,
    dur: float = 3.5,
) -> None:
    """Theme-matched cinematic closing bumper animation (3.5s) after the final slide."""
    draw_bg_animated(canvas, bg_img, theme, t * 1.2 + 20.0)
    a_in = intro(t, 0.06, 0.58)
    a_fade = clamp((dur - t) / 0.65)
    env_a = min(a_in, a_fade)
    cx, cy = W * 0.5, H * 0.48

    # Ambient halo & gentle contracting rings
    glow(canvas, cx, cy, 520.0, theme.accent, 0.20 * env_a)
    glow(canvas, cx, cy, 290.0, theme.highlight, 0.10 * env_a)
    for idx, base_r in enumerate([250.0, 355.0, 455.0]):
        r_now = base_r * mix(1.06, 0.96, clamp(t / max(dur, 1.0)))
        dot(canvas, cx, cy, r_now, theme.ice if idx > 0 else theme.accent, (0.22 - idx * 0.05) * env_a, stroke=1.5)

    # Central frosted summary glass card
    cw, ch = 1220.0, 468.0
    x0, y0 = cx - cw * 0.5, cy - ch * 0.5
    pop_begin(canvas, cx, cy, a_in, 0.0, 26.0, 0.95)
    panel(canvas, x0, y0, cw, ch, theme, r=28, light=False, active=True, a=env_a)

    # Top glowing rail
    line(canvas, x0 + 48, y0 + 4, x0 + cw - 48, y0 + 4, theme.accent, 0.85 * env_a, 3.0)
    draw_en(canvas, f"COURSE COMPLETED   ·   {course_code}", cx, y0 + 76, sz=22, c=theme.accent, a=0.92 * env_a, align=0.5)
    draw_math(canvas, headline, cx, y0 + 150, sz=52, c=theme.white, bold=True, align=0.5, a=env_a, maxw=cw - 120)

    lw = 680.0 * ease_out_cubic(clamp((t - 0.25) / 0.65))
    line(canvas, cx - lw * 0.5, y0 + 186, cx + lw * 0.5, y0 + 186, theme.highlight, 0.72 * env_a, 2.2)

    # 3 crisp summary stat tiles
    stats = [
        (f"{total_slides} 页", "完整课件精讲覆盖"),
        (f"{host_count} 节", "Vidu 动作同步数字人"),
        (f"{mech_count} 段" if mech_count > 0 else theme.name_zh, "学科机理定制动画" if mech_count > 0 else "专属学科视觉主题"),
    ]
    tw, th_b, gap = 336.0, 122.0, 28.0
    tx0 = cx - (tw * 3 + gap * 2) * 0.5
    ty0 = y0 + 224.0
    for i, (val, lbl) in enumerate(stats):
        ai = intro(t, 0.35 + i * 0.14, 0.45) * a_fade
        if ai <= 0.01:
            continue
        tx = tx0 + i * (tw + gap)
        box(canvas, tx, ty0, tw, th_b, 18, "#051428", 0.84 * ai)
        box(canvas, tx, ty0, tw, th_b, 18, theme.accent if i == 1 else theme.ice, (0.58 if i == 1 else 0.24) * ai, 1.5)
        draw_math(canvas, val, tx + tw * 0.5, ty0 + 58, sz=38, c=theme.highlight if i == 1 else theme.accent, bold=True, align=0.5, a=ai, maxw=tw - 28)
        draw_text(canvas, lbl, tx + tw * 0.5, ty0 + 96, 20, theme.ice, False, align=0.5, a=0.90 * ai, maxw=tw - 28)

    # Sign-off footer inside card
    a_sign = intro(t, 0.75, 0.50) * a_fade
    draw_text(canvas, "感谢观看   ·   智课工坊 SMARTCOURSE STUDIO", cx, y0 + 412, 26, theme.white, True, align=0.5, a=0.92 * a_sign)
    pop_end(canvas, a_in)

    # Graceful cinematic fade-to-black at end (last 0.65s)
    if t > dur - 0.65:
        box(canvas, 0, 0, W, H, 0, "#01060f", clamp((t - (dur - 0.65)) / 0.65))


@functools.lru_cache(8)
def _curved_screen_maps(
    sw: int,
    sh: int,
    out_w: int,
    out_h: int,
    top_l: float = 24.0,
    top_r: float = 74.0,
    bot_l: float = 14.0,
    bot_r: float = 68.0,
    curve_top: float = 24.0,
    curve_bot: float = 10.0,
    persp_k: float = 0.16,
    corner_r: float = 22.0,
):
    """Precompute exact float32 remap coordinates & smooth anti-aliased alpha mask for a 3D tilted curved studio big screen."""
    xs = np.arange(out_w, dtype=np.float32)
    ys = np.arange(out_h, dtype=np.float32)
    u = xs / max(1.0, float(out_w - 1))  # 0..1
    arc = np.sin(np.pi * u)

    y_top = (top_l * (1.0 - u) + top_r * u) - curve_top * arc
    y_bot = ((out_h - bot_l) * (1.0 - u) + (out_h - bot_r) * u) - curve_bot * arc

    # Projective foreshortening along horizontal axis (left closer, right slightly receding)
    u_src = (u * (1.0 + persp_k)) / (1.0 + persp_k * u)
    map_x = np.broadcast_to((u_src * (sw - 1))[None, :], (out_h, out_w)).astype(np.float32).copy()

    yy = ys[:, None]
    span = np.maximum(y_bot - y_top, 1.0)[None, :]
    v_src = (yy - y_top[None, :]) / span
    map_y = (v_src * (sh - 1)).astype(np.float32)

    # Anti-aliased SDF rounded-rectangle alpha mask in source pixel coordinates
    sx = map_x
    sy = map_y
    qx = np.maximum(np.abs(sx - (sw - 1) * 0.5) - ((sw - 1) * 0.5 - corner_r), 0.0)
    qy = np.maximum(np.abs(sy - (sh - 1) * 0.5) - ((sh - 1) * 0.5 - corner_r), 0.0)
    dist = np.sqrt(qx * qx + qy * qy) - corner_r
    alpha = np.clip(0.5 - dist * 0.65, 0.0, 1.0).astype(np.float32)
    # Also ensure clean outside-edge mask
    alpha *= ((xs[None, :] >= 0) & (xs[None, :] < out_w)).astype(np.float32)
    return map_x, map_y, alpha, y_top, y_bot


def draw_curved_3d_screen(
    canvas: sk.Canvas,
    offscreen_rgba: np.ndarray,
    theme: Theme,
    dst_x: float = 76.0,
    dst_y: float = 158.0,
    out_w: int = 1152,
    out_h: int = 754,
    a: float = 1.0,
    draw_reflection: bool = True,
) -> None:
    """Warp an off-screen RGBA Skia render onto a 3D tilted panoramic curved studio screen with glowing rails."""
    if a <= 0.01:
        return
    sh, sw = offscreen_rgba.shape[:2]
    map_x, map_y, mask_a, y_top, y_bot = _curved_screen_maps(sw, sh, out_w, out_h)

    warped = cv2.remap(
        offscreen_rgba,
        map_x,
        map_y,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    # Combine warped alpha with crisp SDF rounded-rect mask
    w_a = (warped[:, :, 3].astype(np.float32) / 255.0) * mask_a * clamp(a)
    warped[:, :, 3] = np.clip(w_a * 255.0 + 0.5, 0, 255).astype(np.uint8)
    warped = np.ascontiguousarray(warped)

    # 1. Subtle holographic mirrored glass reflection floating softly behind the teacher on the right (like ref_25s!)
    if draw_reflection:
        small = cv2.resize(offscreen_rgba, (320, 200), interpolation=cv2.INTER_AREA)
        refl = cv2.flip(small, 1)
        refl = cv2.GaussianBlur(refl, (9, 9), 2.5)
        refl_a = (refl[:, :, 3].astype(np.float32) * (0.075 * a)).astype(np.uint8)
        refl[:, :, 3] = refl_a
        refl = np.ascontiguousarray(refl)
        r_img = sk.Image.fromarray(refl, colorType=sk.ColorType.kRGBA_8888_ColorType, alphaType=sk.AlphaType.kUnpremul_AlphaType)
        canvas.drawImageRect(
            r_img,
            sk.Rect.MakeXYWH(0, 0, 320, 200),
            sk.Rect.MakeXYWH(dst_x + out_w + 18, dst_y + 112, 480, 310),
            sk.SamplingOptions(sk.FilterMode.kLinear, sk.MipmapMode.kLinear),
            sk.Paint(AntiAlias=True),
        )

    # 2. Soft 3D curved drop shadow underneath
    sh_path = sk.Path()
    for i in range(0, out_w, 24):
        px, py = dst_x + i + 10, dst_y + float(y_top[i]) + 18
        if i == 0:
            sh_path.moveTo(px, py)
        else:
            sh_path.lineTo(px, py)
    sh_path.lineTo(dst_x + out_w - 1 + 10, dst_y + float(y_top[-1]) + 18)
    for i in range(out_w - 1, -1, -24):
        sh_path.lineTo(dst_x + i + 10, dst_y + float(y_bot[i]) + 22)
    sh_path.close()
    sp = paint("#010814", 0.36 * a)
    sp.setMaskFilter(sk.MaskFilter.MakeBlur(sk.kNormal_BlurStyle, 14.0))
    canvas.drawPath(sh_path, sp)

    # 3. Draw the 3D tilted curved screen surface
    w_img = sk.Image.fromarray(warped, colorType=sk.ColorType.kRGBA_8888_ColorType, alphaType=sk.AlphaType.kUnpremul_AlphaType)
    canvas.drawImage(w_img, dst_x, dst_y)

    # 4. Crisp glowing curved top & bottom LED studio screen rails (signature look of ref_04s & ref_25s!)
    top_p = sk.Path()
    bot_p = sk.Path()
    for i in range(0, out_w, 16):
        tx = dst_x + i
        if i == 0:
            top_p.moveTo(tx - 6, dst_y + float(y_top[0]) - 2)
            bot_p.moveTo(tx - 6, dst_y + float(y_bot[0]) + 3)
        else:
            top_p.lineTo(tx, dst_y + float(y_top[i]) - 2)
            bot_p.lineTo(tx, dst_y + float(y_bot[i]) + 3)
    top_p.lineTo(dst_x + out_w + 4, dst_y + float(y_top[-1]) - 2)
    bot_p.lineTo(dst_x + out_w + 4, dst_y + float(y_bot[-1]) + 3)
    canvas.drawPath(top_p, paint(theme.accent, 0.85 * a, 2.4))
    canvas.drawPath(bot_p, paint(theme.accent, 0.65 * a, 2.0))


def draw_curved_3d_screen_morph(
    canvas: sk.Canvas,
    offscreen_rgba: np.ndarray,
    theme: Theme,
    morph_u: float,
    dst_x_end: float = 76.0,
    dst_y_end: float = 158.0,
    out_w_end: int = 1152,
    out_h_end: int = 754,
    a: float = 1.0,
) -> None:
    """Single-pass continuous perspective warp from flat full-screen (u=0) to tilted 3D curved screen (u=1).

    Eliminates double-exposure text ghosting caused by overlapping a shrinking flat frame with a curved screen.
    """
    u = clamp(morph_u)
    if u >= 0.995:
        draw_curved_3d_screen(canvas, offscreen_rgba, theme, dst_x=dst_x_end, dst_y=dst_y_end, out_w=out_w_end, out_h=out_h_end, a=a)
        return
    if u <= 0.005:
        img = sk.Image.fromarray(np.ascontiguousarray(offscreen_rgba), colorType=sk.ColorType.kRGBA_8888_ColorType, alphaType=sk.AlphaType.kUnpremul_AlphaType)
        pt = sk.Paint(AntiAlias=True)
        pt.setAlphaf(clamp(a))
        canvas.drawImage(img, 0, 0, sk.SamplingOptions(sk.FilterMode.kLinear), pt)
        return

    sh, sw = offscreen_rgba.shape[:2]
    dst_x = mix(0.0, dst_x_end, u)
    dst_y = mix(0.0, dst_y_end, u)
    out_w = max(64, int(round(mix(float(W), float(out_w_end), u))))
    out_h = max(64, int(round(mix(float(H), float(out_h_end), u))))

    map_x, map_y, mask_a, y_top, y_bot = _curved_screen_maps(
        sw, sh, out_w, out_h,
        top_l=24.0 * u,
        top_r=74.0 * u,
        bot_l=14.0 * u,
        bot_r=68.0 * u,
        curve_top=24.0 * u,
        curve_bot=10.0 * u,
        persp_k=0.16 * u,
        corner_r=22.0 * u,
    )
    warped = cv2.remap(
        offscreen_rgba, map_x, map_y,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    w_a = (warped[:, :, 3].astype(np.float32) / 255.0) * mask_a * clamp(a)
    warped[:, :, 3] = np.clip(w_a * 255.0 + 0.5, 0, 255).astype(np.uint8)
    w_img = sk.Image.fromarray(np.ascontiguousarray(warped), colorType=sk.ColorType.kRGBA_8888_ColorType, alphaType=sk.AlphaType.kUnpremul_AlphaType)
    canvas.drawImage(w_img, dst_x, dst_y)

    rail_a = clamp((u - 0.35) / 0.65) * a
    if rail_a > 0.02:
        top_p = sk.Path()
        bot_p = sk.Path()
        for i in range(0, out_w, 16):
            tx = dst_x + i
            if i == 0:
                top_p.moveTo(tx - 6, dst_y + float(y_top[0]) - 2)
                bot_p.moveTo(tx - 6, dst_y + float(y_bot[0]) + 3)
            else:
                top_p.lineTo(tx, dst_y + float(y_top[i]) - 2)
                bot_p.lineTo(tx, dst_y + float(y_bot[i]) + 3)
        top_p.lineTo(dst_x + out_w + 4, dst_y + float(y_top[-1]) - 2)
        bot_p.lineTo(dst_x + out_w + 4, dst_y + float(y_bot[-1]) + 3)
        canvas.drawPath(top_p, paint(theme.accent, 0.85 * rail_a, 2.4))
        canvas.drawPath(bot_p, paint(theme.accent, 0.65 * rail_a, 2.0))


def draw_slide_heading(canvas: sk.Canvas, theme: Theme, headline: str, subhead: str, t: float) -> None:
    a = intro(t, 0.05, 0.45)
    if a <= 0.01:
        return
    draw_math(canvas, headline, 96, 198, sz=46, c=theme.white, bold=True, align=0.0, a=a, maxw=1720)
    if subhead:
        draw_en(canvas, subhead, 96, 234, sz=21, c=theme.accent, a=0.88 * a, align=0.0, maxw=1720)


# ---------------------------------------------------------------------------
# 7 General Data-Driven Motion Templates (Zero Per-Course Hardcoding)
# ---------------------------------------------------------------------------
def active_beat_index(beat_times: list[tuple[float, float]], t: float) -> int:
    for i, (s, e) in enumerate(beat_times):
        if s <= t < e:
            return i
    return max(0, len(beat_times) - 1)


def _draw_hero_emblem(canvas: sk.Canvas, theme: Theme, cx: float, cy: float, t: float, a: float) -> None:
    """Subtle animated discipline geometric emblem inside the 3D tilted hero screen (like Dec 26 neural mesh)."""
    pts = [
        (cx - 120, cy - 52), (cx - 120, cy), (cx - 120, cy + 52),
        (cx, cy - 72), (cx, cy - 22), (cx, cy + 28), (cx, cy + 72),
        (cx + 120, cy - 36), (cx + 120, cy + 36),
    ]
    for i in range(3):
        for j in range(3, 7):
            line(canvas, pts[i][0], pts[i][1], pts[j][0], pts[j][1], theme.ice, 0.22 * a, 1.2)
    for j in range(3, 7):
        for k in range(7, 9):
            line(canvas, pts[j][0], pts[j][1], pts[k][0], pts[k][1], theme.accent, 0.28 * a, 1.2)
    for idx, (px, py) in enumerate(pts):
        col = theme.highlight if idx >= 7 else theme.accent
        pulse = 0.72 + 0.28 * math.sin(t * 2.2 + idx * 0.6)
        glow(canvas, px, py, 16, col, 0.26 * pulse * a)
        dot(canvas, px, py, 9.5, col, 0.85 * a, stroke=2.0)
        dot(canvas, px, py, 4.0, theme.white, a)


def render_hero_cover(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
) -> None:
    """Template 1: 3D tilted panoramic curved big screen (left, beside teacher) or full-width showcase."""
    a_stage = intro(t, 0.0, 0.65)
    teacher_mode = bool(spec.get("teacher_host", True))

    if teacher_mode:
        # Render full crisp hero stage onto off-screen 1280x760 canvas, then warp onto 3D tilted curved studio big screen!
        sw, sh = 1280, 760
        off = sk.Surface(sw, sh)
        oc = off.getCanvas()
        oc.clear(sk.Color(0, 0, 0, 0))

        # Deep glass screen fill + subtle tech grid inside screen (echoes ref_04s & ref_25s!)
        box(oc, 0, 0, sw, sh, 0, grad_paint(0, 0, sw * 0.4, sh, [theme.dark_card, theme.dark_glass], 0.94))
        for gx in range(80, sw, 110):
            line(oc, gx, 0, gx, sh, theme.ice, 0.055, 1.0)
        for gy in range(80, sh, 110):
            line(oc, 0, gy, sw, gy, theme.ice, 0.055, 1.0)
        glow(oc, sw * 0.50, sh * 0.42, 420, theme.accent, 0.14)

        # Top navigation chapter tabs inside the tilted big screen (just like ref_04s!)
        chips = spec.get("chips", [])[:3]
        bi = active_beat_index(beat_times, t)
        if chips:
            tab_w = (sw - 140) / max(1, len(chips))
            for i, ch_item in enumerate(chips):
                tx = 70 + i * tab_w
                is_act = (bi == i) or (bi >= len(chips) and i == len(chips) - 1)
                line(oc, tx, 56, tx + tab_w - 36, 56, theme.accent if is_act else theme.ice, 0.92 if is_act else 0.22, 3.2 if is_act else 1.5)
                draw_math(oc, f"{i + 1:02d}  {ch_item.get('title', '')}", tx, 94, sz=24, c=theme.accent if is_act else theme.ice, bold=is_act, maxw=tab_w - 40, a=0.95 if is_act else 0.60)

        fig_key = spec.get("figure_asset")
        has_fig = bool(fig_key and fig_key in assets)
        if has_fig:
            img = load_skia_image(assets[fig_key])
            # Left title block + right embedded figure inside the tilted screen (like ref_25s!)
            text_x = 74
            text_maxw = 680
            draw_en(oc, spec.get("kicker", "COURSE OVERVIEW"), text_x, 194, sz=22, c=theme.accent, a=0.95, align=0.0, maxw=text_maxw)
            line(oc, text_x, 214, text_x + 320 * a_stage, 214, theme.accent, 0.78, 2.4)
            draw_wrapped_math(oc, spec.get("headline", ""), text_x, 294, text_maxw, sz=58, c=theme.white, bold=True, a=1.0, max_lines=2)
            sub = spec.get("subhead", "")
            if sub:
                draw_math(oc, sub, text_x, 424, sz=26, c=theme.ice, bold=False, align=0.0, maxw=text_maxw)
            if img is not None:
                fx, fy, fw, fh = 786, 152, 424, 316
                panel(oc, fx - 8, fy - 8, fw + 16, fh + 16, theme, r=18, light=False, active=True, a=1.0)
                draw_image_fit(oc, img, fx, fy, fw, fh, r=12, zoom=1.0 + 0.04 * clamp(t / max(dur, 1.0)), a=1.0)
        else:
            # Center-focused cinematic cover with subtle animated emblem above headline (like ref_04s!)
            _draw_hero_emblem(oc, theme, sw * 0.5, 224, t, a_stage)
            draw_en(oc, spec.get("kicker", "COURSE OVERVIEW"), sw * 0.5, 352, sz=22, c=theme.accent, a=0.94, align=0.5, maxw=sw - 140)
            draw_math(oc, spec.get("headline", ""), sw * 0.5, 438, sz=66, c=theme.white, bold=True, align=0.5, maxw=sw - 140)
            lw = 640 * a_stage
            line(oc, sw * 0.5 - lw * 0.5, 474, sw * 0.5 + lw * 0.5, 474, theme.accent, 0.80, 2.6)
            traveling_pulse(oc, sw * 0.5 - lw * 0.5, 474, sw * 0.5 + lw * 0.5, 474, t, theme.accent, speed=0.35)
            sub = spec.get("subhead", "")
            if sub:
                draw_math(oc, sub, sw * 0.5, 526, sz=28, c=theme.ice, bold=False, align=0.5, maxw=sw - 140)

        # Bottom highlight roadmap pill inside tilted screen (like ref_25s amber pill!)
        tagline = spec.get("tagline", "")
        if tagline:
            ty = 576 if not has_fig else 522
            box(oc, 74, ty, sw - 148, 66, 33, "#041224", 0.84)
            box(oc, 74, ty, sw - 148, 66, 33, theme.highlight, 0.45, 1.5)
            box(oc, 96, ty + 18, 6, 30, 3, theme.highlight, 1.0)
            draw_math(oc, tagline, sw * 0.5 + 8, ty + 43, sz=25, c=theme.highlight, bold=True, align=0.5, maxw=sw - 210)

        # Compact bottom 3-column takeaway strip inside tilted screen
        if chips:
            n = len(chips)
            gap = 18
            cw = (sw - 148 - gap * (n - 1)) / n
            cy_c = 660 if not has_fig else 618
            for i, ch_item in enumerate(chips):
                cx_c = 74 + i * (cw + gap)
                is_act = (bi == i)
                box(oc, cx_c, cy_c, cw, 74, 14, "#06192e" if not is_act else theme.primary, 0.78 if not is_act else 0.48)
                box(oc, cx_c, cy_c, cw, 74, 14, theme.highlight if is_act else theme.ice, 0.72 if is_act else 0.22, 1.6 if is_act else 1.0)
                draw_math(oc, ch_item.get("desc", ""), cx_c + 16, cy_c + 44, sz=19, c=theme.white if is_act else theme.ice, bold=is_act, maxw=cw - 32)

        off_rgba = np.ascontiguousarray(off.makeImageSnapshot().toarray(colorType=sk.ColorType.kRGBA_8888_ColorType))
        # Subtle entry glide from left into 3D studio angle
        dx_in = -38.0 * (1.0 - a_stage)
        draw_curved_3d_screen(canvas, off_rgba, theme, dst_x=76.0 + dx_in, dst_y=158.0, out_w=1152, out_h=754, a=a_stage)
        return

    # Full-width non-teacher cover fallback (if teacher_host explicitly set to False)
    sx, sy, sw, sh = 128, 174, 1664, 520
    pop_begin(canvas, sx + sw * 0.5, sy + sh * 0.5, a_stage, 0, 26, 0.96)
    panel(canvas, sx, sy, sw, sh, theme, r=30, light=False, a=0.96)
    arc = sk.Path()
    arc.moveTo(sx + 26, sy + 6)
    arc.quadTo(sx + sw * 0.5, sy - 22, sx + sw - 26, sy + 6)
    canvas.drawPath(arc, paint(theme.accent, 0.68 * a_stage, 2.8))

    fig_key = spec.get("figure_asset")
    has_fig = bool(fig_key and fig_key in assets)
    text_cx = sx + (sw * 0.305 if has_fig else sw * 0.5)
    text_maxw = sw * (0.54 if has_fig else 0.82)

    if has_fig:
        img = load_skia_image(assets[fig_key])
        if img is not None:
            fx, fy, fw, fh = sx + sw * 0.62, sy + 46, sw * 0.34, sh - 92
            panel(canvas, fx - 8, fy - 8, fw + 16, fh + 16, theme, r=20, light=False, active=True, a=a_stage)
            draw_image_fit(canvas, img, fx, fy, fw, fh, r=14, zoom=1.0 + 0.04 * clamp(t / max(dur, 1.0)), a=a_stage)

    kicker = spec.get("kicker", "COURSE OVERVIEW")
    draw_en(canvas, kicker, text_cx, sy + 96, sz=22, c=theme.accent, a=0.92 * a_stage, align=0.5, maxw=text_maxw)
    draw_math(canvas, spec.get("headline", ""), text_cx, sy + 206, sz=66, c=theme.white, bold=True, align=0.5, a=a_stage, maxw=text_maxw)
    lw = min(620, text_maxw * 0.72) * a_stage
    line(canvas, text_cx - lw * 0.5, sy + 244, text_cx + lw * 0.5, sy + 244, theme.accent, 0.75 * a_stage, 2.4)
    traveling_pulse(canvas, text_cx - lw * 0.5, sy + 244, text_cx + lw * 0.5, sy + 244, t, theme.accent, speed=0.35, a=a_stage)

    sub = spec.get("subhead", "")
    if sub:
        draw_math(canvas, sub, text_cx, sy + 306, sz=32, c=theme.ice, bold=False, align=0.5, a=a_stage, maxw=text_maxw)

    tagline = spec.get("tagline", "")
    if tagline:
        tw = min(1100, text_maxw)
        tx = text_cx - tw * 0.5
        box(canvas, tx, sy + 362, tw, 66, 16, theme.dark_glass, 0.82 * a_stage)
        box(canvas, tx + 18, sy + 378, 6, 34, 3, theme.highlight, a_stage)
        draw_math(canvas, tagline, text_cx + 8, sy + 406, sz=26, c=theme.white, bold=False, align=0.5, a=a_stage, maxw=tw - 60)
    pop_end(canvas, a_stage)

    chips = spec.get("chips", [])[:4]
    if chips:
        n = len(chips)
        gap = 28
        cw = (1664 - gap * (n - 1)) / n
        cy = 724
        ch = 178
        bi = active_beat_index(beat_times, t)
        for i, ch_item in enumerate(chips):
            st = beat_times[min(i, len(beat_times) - 1)][0] if beat_times else (0.35 + i * 0.45)
            ai = intro(t, max(0.25, st - 0.15), 0.52)
            if ai <= 0.01:
                continue
            cx = 128 + i * (cw + gap)
            is_act = (bi == i)
            pop_begin(canvas, cx + cw * 0.5, cy + ch * 0.5, ai, 0, 26)
            panel(canvas, cx, cy, cw, ch, theme, r=20, light=not theme.prefer_dark_cards, active=is_act, a=1.0)
            box(canvas, cx + 22, cy + 20, 56, 32, 16, theme.amber if is_act else theme.primary, 1.0)
            draw_en(canvas, f"{i + 1:02d}", cx + 50, cy + 43, sz=18, c=theme.white, a=1.0, align=0.5)
            fg = theme.white if theme.prefer_dark_cards else theme.ink
            fg_sub = theme.ice if theme.prefer_dark_cards else theme.ink_sub
            draw_math(canvas, ch_item.get("title", ""), cx + 22, cy + 92, sz=30, c=fg, bold=True, maxw=cw - 44, a=1.0)
            draw_wrapped_math(canvas, ch_item.get("desc", ""), cx + 22, cy + 128, cw - 44, sz=22, c=fg_sub, a=1.0, max_lines=2)
            pop_end(canvas, ai)


def render_concept_cards(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
) -> None:
    """Template 2: Prof. Su 2:42 style — anchor concept card glides left, right detail cards expand sequentially."""
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    cards = spec.get("cards", [])[:4]
    bi = active_beat_index(beat_times, t)

    # Left anchor concept card (slides smoothly from slightly right to left like 2:42 reference!)
    glide = intro(t, 0.35, 0.70)
    lx = mix(580, 96, glide)
    ly, lw, lh = 264, 520, 622
    a_left = intro(t, 0.05, 0.45)
    pop_begin(canvas, lx + lw * 0.5, ly + lh * 0.5, a_left, 0, 20)
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, active=True, a=1.0)
    box(canvas, lx + 28, ly + 28, 128, 36, 18, theme.primary, 1.0)
    draw_text(canvas, spec.get("anchor_badge", "核心概念"), lx + 92, ly + 53, 20, theme.white, True, align=0.5, a=1.0)
    draw_wrapped_math(canvas, spec.get("anchor_title", spec.get("headline", "")), lx + 28, ly + 112, lw - 56, sz=36, c=theme.white, bold=True, a=1.0, max_lines=3)
    line(canvas, lx + 28, ly + 238, lx + lw - 28, ly + 238, theme.accent, 0.55, 2.0)

    # Optional code snippet or figure or summary inside left anchor
    fig_key = spec.get("figure_asset")
    if fig_key and fig_key in assets:
        img = load_skia_image(assets[fig_key])
        if img is not None:
            draw_image_fit(canvas, img, lx + 28, ly + 260, lw - 56, 220, r=14, a=1.0, bg_fill=theme.paper)
            draw_wrapped_math(canvas, spec.get("anchor_summary", ""), lx + 28, ly + 516, lw - 56, sz=23, c=theme.ice, a=1.0, max_lines=3)
    else:
        draw_wrapped_math(canvas, spec.get("anchor_summary", ""), lx + 28, ly + 280, lw - 56, sz=26, c=theme.ice, a=1.0, line_h=40, max_lines=7)
    pop_end(canvas, a_left)

    # Right stacked sequential cards
    n = max(1, len(cards))
    rx, rw = 656, 1168
    gap = 20
    ch = (622 - gap * (n - 1)) / n
    light_mode = not theme.prefer_dark_cards
    fg = theme.ink if light_mode else theme.white
    fg_sub = theme.ink_sub if light_mode else theme.ice

    for i, card in enumerate(cards):
        st = beat_times[min(i, len(beat_times) - 1)][0] if beat_times else (0.55 + i * 0.55)
        ai = intro(t, st, 0.50)
        if ai <= 0.01:
            continue
        cy = 264 + i * (ch + gap)
        is_act = (bi == i)
        pop_begin(canvas, rx + rw * 0.5, cy + ch * 0.5, ai, 42, 0)
        panel(canvas, rx, cy, rw, ch, theme, r=20, light=light_mode, active=is_act, a=1.0)
        # Left colored bar + tag pill
        box(canvas, rx + 18, cy + 18, 7, ch - 36, 3.5, theme.amber if is_act else theme.accent, 1.0)
        tag = card.get("tag", f"要点 {i + 1}")
        box(canvas, rx + 42, cy + 20, 152, 34, 17, theme.amber if is_act else theme.primary, 1.0)
        draw_text(canvas, tag, rx + 118, cy + 44, 20, theme.white, True, align=0.5, maxw=138, a=1.0)
        # Title & description
        draw_math(canvas, card.get("title", ""), rx + 214, cy + 47, sz=30, c=fg, bold=True, maxw=rw - 244, a=1.0)
        draw_wrapped_math(canvas, card.get("desc", ""), rx + 44, cy + 88, rw - 76, sz=24, c=fg_sub, a=1.0, max_lines=3 if n <= 3 else 2)
        # Connector arrow from left card
        arrow(canvas, lx + lw + 6, cy + ch * 0.5, rx - 8, cy + ch * 0.5, ai, theme.amber if is_act else theme.accent, w=3.2, head=13, a=0.85)
        pop_end(canvas, ai)


def render_dual_mapping(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
) -> None:
    """Template 3: Left-to-right correspondence mapping rows with glowing arrows & pulse dots (Dec 26 slide 7 style)."""
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    rows = spec.get("rows", [])[:4]
    bi = active_beat_index(beat_times, t)

    col_lx, col_rx, col_w = 96, 1024, 800
    # Column headers
    a0 = intro(t, 0.08, 0.42)
    box(canvas, col_lx, 256, col_w, 56, 28, theme.dark_card, 0.88 * a0)
    box(canvas, col_lx, 256, col_w, 56, 28, theme.accent, 0.65 * a0, 1.8)
    draw_text(canvas, spec.get("left_header", "原件概念 / 现象"), col_lx + col_w * 0.5, 294, 27, theme.accent, True, align=0.5, a=a0)

    box(canvas, col_rx, 256, col_w, 56, 28, theme.primary, 0.90 * a0)
    box(canvas, col_rx, 256, col_w, 56, 28, theme.ice, 0.55 * a0, 1.8)
    draw_text(canvas, spec.get("right_header", "核心原理 / 数学对应"), col_rx + col_w * 0.5, 294, 27, theme.white, True, align=0.5, a=a0)

    n = max(1, len(rows))
    gap = 20
    rh = (560 - gap * (n - 1)) / n
    for i, row in enumerate(rows):
        st = beat_times[min(i, len(beat_times) - 1)][0] if beat_times else (0.35 + i * 0.55)
        ai = intro(t, st, 0.48)
        if ai <= 0.01:
            continue
        ry = 334 + i * (rh + gap)
        is_act = (bi == i)
        light_row = is_act and (not theme.prefer_dark_cards)
        fg = theme.ink if light_row else theme.white
        fg_sub = theme.ink_sub if light_row else theme.ice

        # Left card
        pop_begin(canvas, col_lx + col_w * 0.5, ry + rh * 0.5, ai, -28, 0)
        panel(canvas, col_lx, ry, col_w, rh, theme, r=20, light=light_row, active=is_act, a=1.0)
        box(canvas, col_lx + 20, ry + 20, 7, rh - 40, 3.5, theme.accent if not is_act else theme.amber, 1.0)
        draw_math(canvas, row.get("left_title", ""), col_lx + 44, ry + 50, sz=31, c=fg, bold=True, maxw=col_w - 68, a=1.0)
        draw_wrapped_math(canvas, row.get("left_desc", ""), col_lx + 44, ry + 88, col_w - 68, sz=23, c=fg_sub, a=1.0, max_lines=2)
        pop_end(canvas, ai)

        # Center animated glowing arrow + traveling pulse
        ax1, ax2, ay = col_lx + col_w + 14, col_rx - 14, ry + rh * 0.5
        arrow(canvas, ax1, ay, ax2, ay, ai, theme.amber if is_act else theme.accent, w=4.2, head=16, a=ai)
        if is_act:
            traveling_pulse(canvas, ax1, ay, ax2, ay, t, theme.highlight, speed=0.9, phase=i * 0.25, a=ai)

        # Right card
        pop_begin(canvas, col_rx + col_w * 0.5, ry + rh * 0.5, ai, 28, 0)
        panel(canvas, col_rx, ry, col_w, rh, theme, r=20, light=light_row, active=is_act, a=1.0)
        box(canvas, col_rx + 20, ry + 20, 7, rh - 40, 3.5, theme.primary if not is_act else theme.amber, 1.0)
        draw_math(canvas, row.get("right_title", ""), col_rx + 44, ry + 50, sz=31, c=fg, bold=True, maxw=col_w - 68, a=1.0)
        draw_wrapped_math(canvas, row.get("right_desc", ""), col_rx + 44, ry + 88, col_w - 68, sz=23, c=fg_sub, a=1.0, max_lines=2)
        pop_end(canvas, ai)


def render_flow_pipeline(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
) -> None:
    """Template 4: Multi-node glowing pipeline stage with traveling luminous signal particles (Dec 26 slide 5 style)."""
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    steps = spec.get("steps", [])[:5]
    bi = active_beat_index(beat_times, t)

    # Central dark-glass stage enclosure
    a_bg = intro(t, 0.05, 0.45)
    sx, sy, sw, sh = 96, 266, 1728, 456
    panel(canvas, sx, sy, sw, sh, theme, r=28, light=False, a=a_bg)

    n = max(1, len(steps))
    margin_x = 120
    usable_w = sw - margin_x * 2
    gap_x = usable_w / max(1, n - 1) if n > 1 else 0
    cy = sy + 204

    centers = [(sx + margin_x + i * gap_x if n > 1 else sx + sw * 0.5, cy) for i in range(n)]

    # Draw connecting luminous pipes + pulses
    for i in range(n - 1):
        st = beat_times[min(i, len(beat_times) - 1)][0] if beat_times else (0.35 + i * 0.45)
        ai = intro(t, st + 0.12, 0.48)
        x1, y1 = centers[i][0] + 92, centers[i][1]
        x2, y2 = centers[i + 1][0] - 92, centers[i + 1][1]
        is_hot = (bi >= i)
        arrow(canvas, x1, y1, x2, y2, ai, theme.highlight if is_hot else theme.accent, w=4.5, head=17, a=ai)
        if ai > 0.8:
            traveling_pulse(canvas, x1, y1, x2, y2, t, theme.accent, speed=0.75, phase=i * 0.3, a=ai)

    # Draw glowing circular/rounded nodes + stage labels
    for i, st_item in enumerate(steps):
        st = beat_times[min(i, len(beat_times) - 1)][0] if beat_times else (0.20 + i * 0.45)
        ai = intro(t, st, 0.48)
        if ai <= 0.01:
            continue
        nx, ny = centers[i]
        is_act = (bi == i)
        pop_begin(canvas, nx, ny, ai, 0, 18, 0.92)
        if is_act:
            glow(canvas, nx, ny, 128, theme.highlight, 0.28)
        else:
            glow(canvas, nx, ny, 92, theme.accent, 0.16)
        nw, nh = 180, 136
        panel(canvas, nx - nw * 0.5, ny - nh * 0.5, nw, nh, theme, r=24, light=True, active=is_act, a=1.0)
        box(canvas, nx - 36, ny - nh * 0.5 - 16, 72, 30, 15, theme.amber if is_act else theme.primary, 1.0)
        draw_en(canvas, f"0{i + 1}", nx, ny - nh * 0.5 + 5, sz=17, c=theme.white, a=1.0, align=0.5)
        draw_math(canvas, st_item.get("node", ""), nx, ny + 6, sz=30, c=theme.ink, bold=True, align=0.5, maxw=nw - 24, a=1.0)
        draw_math(canvas, st_item.get("sub", ""), nx, ny + 42, sz=20, c=theme.ink_sub, bold=False, align=0.5, maxw=nw - 24, a=1.0)
        # Bottom caption under node
        draw_wrapped_math(canvas, st_item.get("caption", ""), nx, ny + nh * 0.5 + 40, min(300, gap_x - 20 if n > 1 else 600), sz=23, c=theme.highlight if is_act else theme.ice, bold=is_act, a=1.0, align=0.5, max_lines=2)
        pop_end(canvas, ai)

    # Bottom takeaway pill bar
    takeaway = spec.get("takeaway", "")
    if takeaway:
        at = intro(t, 0.5, 0.55)
        bx, by, bw, bh = 160, 764, 1600, 96
        panel(canvas, bx, by, bw, bh, theme, r=24, light=False, active=True, a=at)
        box(canvas, bx + 26, by + 24, 7, bh - 48, 3.5, theme.accent, at)
        draw_math(canvas, takeaway, bx + bw * 0.5 + 12, by + 60, sz=30, c=theme.white, bold=True, align=0.5, a=at, maxw=bw - 90)


def render_formula_derivation(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
) -> None:
    """Template 5: Left variable/symbol legend + right step-by-step formula boxes (Dec 26 slide 8 style)."""
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    bi = active_beat_index(beat_times, t)

    # Left symbol legend card
    a_left = intro(t, 0.08, 0.48)
    lx, ly, lw, lh = 96, 262, 540, 560
    panel(canvas, lx, ly, lw, lh, theme, r=24, light=False, a=a_left)
    draw_text(canvas, spec.get("legend_title", "关键符号与物理量"), lx + lw * 0.5, ly + 52, 28, theme.accent, True, align=0.5, a=a_left)
    line(canvas, lx + 28, ly + 74, lx + lw - 28, ly + 74, theme.ice, 0.25 * a_left, 1.5)

    # Optional figure inside top of left card
    fig_key = spec.get("figure_asset")
    y_sym = ly + 102
    if fig_key and fig_key in assets:
        img = load_skia_image(assets[fig_key])
        if img is not None:
            draw_image_fit(canvas, img, lx + 28, ly + 92, lw - 56, 200, r=14, a=a_left, bg_fill=theme.paper)
            y_sym = ly + 314

    symbols = spec.get("symbols", [])[:5]
    for i, sym in enumerate(symbols):
        sy = y_sym + i * 52
        if sy + 42 > ly + lh - 12:
            break
        box(canvas, lx + 28, sy, lw - 56, 42, 12, theme.dark_glass, 0.85 * a_left)
        draw_text(canvas, sym.get("label", ""), lx + 46, sy + 29, 22, theme.ice, True, maxw=160, a=a_left)
        draw_math(canvas, sym.get("expr", ""), lx + 218, sy + 29, sz=24, c=theme.highlight, bold=True, maxw=lw - 260, a=a_left)

    # Right sequential formula derivation steps
    steps = spec.get("formula_steps", [])[:3]
    rx, rw = 674, 1150
    n = max(1, len(steps))
    gap = 24
    sh = (560 - gap * (n - 1)) / n
    for i, fst in enumerate(steps):
        st = beat_times[min(i, len(beat_times) - 1)][0] if beat_times else (0.35 + i * 0.6)
        ai = intro(t, st, 0.52)
        if ai <= 0.01:
            continue
        sy = 262 + i * (sh + gap)
        is_act = (bi == i)
        pop_begin(canvas, rx + rw * 0.5, sy + sh * 0.5, ai, 0, 24)
        panel(canvas, rx, sy, rw, sh, theme, r=22, light=True, active=is_act, a=1.0)
        box(canvas, rx + 26, sy + 22, 134, 34, 17, theme.amber if is_act else theme.primary, 1.0)
        draw_text(canvas, fst.get("badge", f"第 {i + 1} 步"), rx + 93, sy + 46, 20, theme.white, True, align=0.5, a=1.0)
        draw_math(canvas, fst.get("title", ""), rx + 180, sy + 48, sz=28, c=theme.ink, bold=True, maxw=rw - 210, a=1.0)
        # Inner frosted formula plate
        box(canvas, rx + 26, sy + 72, rw - 52, sh - 96, 16, theme.paper_alt, 0.95)
        box(canvas, rx + 26, sy + 72, rw - 52, sh - 96, 16, theme.primary if not is_act else theme.amber, 0.35, 1.6)
        draw_math(canvas, fst.get("formula", ""), rx + rw * 0.5, sy + 72 + (sh - 96) * 0.5 + 14, sz=40, c=theme.ink, bold=True, align=0.5, maxw=rw - 104, a=1.0)
        pop_end(canvas, ai)

    # Bottom rule pill
    takeaway = spec.get("takeaway", "")
    if takeaway:
        at = intro(t, 0.55, 0.5)
        box(canvas, 160, 846, 1600, 68, 34, theme.dark_card, 0.90 * at)
        box(canvas, 160, 846, 1600, 68, 34, theme.accent, 0.55 * at, 1.8)
        box(canvas, 188, 862, 6, 36, 3, theme.accent, at)
        draw_math(canvas, takeaway, 968, 891, sz=28, c=theme.white, bold=True, align=0.5, maxw=1510, a=at)


def render_comparison_matrix(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
) -> None:
    """Template 6: Multi-column comparative tiles / case table with active highlight (Dec 26 slide 9 style)."""
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    cols = spec.get("columns", [])[:4]
    bi = active_beat_index(beat_times, t)

    n = max(1, len(cols))
    gap = 26
    total_w = 1728
    cw = (total_w - gap * (n - 1)) / n
    cy, ch = 268, 560

    for i, col in enumerate(cols):
        st = beat_times[min(i, len(beat_times) - 1)][0] if beat_times else (0.25 + i * 0.45)
        ai = intro(t, st, 0.50)
        if ai <= 0.01:
            continue
        cx = 96 + i * (cw + gap)
        is_act = (bi == i)
        light_card = not theme.prefer_dark_cards
        fg = theme.ink if light_card else theme.white
        fg_sub = theme.ink_sub if light_card else theme.ice
        pop_begin(canvas, cx + cw * 0.5, cy + ch * 0.5, ai, 0, 26)
        panel(canvas, cx, cy, cw, ch, theme, r=24, light=light_card, active=is_act, a=1.0)
        # Header band inside column
        box(canvas, cx + 20, cy + 20, cw - 40, 66, 16, theme.amber if is_act else theme.primary, 1.0)
        draw_math(canvas, col.get("title", ""), cx + cw * 0.5, cy + 63, sz=30, c=theme.white, bold=True, align=0.5, maxw=cw - 64, a=1.0)
        # Key metric / badge if present
        metric = col.get("metric", "")
        y_cur = cy + 124
        if metric:
            draw_math(canvas, metric, cx + cw * 0.5, y_cur + 14, sz=36, c=theme.amber if is_act else theme.primary if light_card else theme.accent, bold=True, align=0.5, maxw=cw - 48, a=1.0)
            y_cur += 54
            line(canvas, cx + 28, y_cur - 12, cx + cw - 28, y_cur - 12, fg_sub, 0.25, 1.5)
        # Bullet rows
        items = col.get("items", [])[:5]
        for j, it in enumerate(items):
            iy = y_cur + j * 66
            if iy + 40 > cy + ch - 20:
                break
            dot(canvas, cx + 36, iy + 14, 5.0, theme.amber if is_act else theme.accent, 1.0)
            draw_wrapped_math(canvas, it, cx + 54, iy + 22, cw - 78, sz=23, c=fg if j == 0 else fg_sub, bold=(j == 0), a=1.0, max_lines=2)
        pop_end(canvas, ai)

    takeaway = spec.get("takeaway", "")
    if takeaway:
        at = intro(t, 0.5, 0.5)
        box(canvas, 160, 852, 1600, 64, 32, theme.dark_card, 0.90 * at)
        box(canvas, 160, 852, 1600, 64, 32, theme.accent, 0.55 * at, 1.6)
        draw_math(canvas, takeaway, 960, 894, sz=27, c=theme.white, bold=True, align=0.5, maxw=1520, a=at)


def render_figure_focus(
    canvas: sk.Canvas,
    theme: Theme,
    spec: dict[str, Any],
    t: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    assets: dict[str, str],
) -> None:
    """Template 7: Embed high-res original scientific figure/photo inside theme-matched glass frame + callout cards + clean corner brackets."""
    draw_slide_heading(canvas, theme, spec.get("headline", ""), spec.get("subhead", ""), t)
    bi = active_beat_index(beat_times, t)
    callouts = spec.get("callouts", [])[:3]

    # Left/Center large figure stage
    a_fig = intro(t, 0.06, 0.48)
    fx, fy, fw, fh = 96, 262, 1110, 636
    panel(canvas, fx, fy, fw, fh, theme, r=24, light=False, active=True, a=a_fig)

    fig_key = spec.get("figure_asset", "slide_png")
    img_path = assets.get(fig_key) or assets.get("slide_png", "")
    img = load_skia_image(img_path)

    # Smooth zoom/focus toward active callout region if specified
    cur_c = callouts[min(bi, len(callouts) - 1)] if callouts else {}
    target_zoom = float(cur_c.get("zoom", 1.0))
    target_xy = tuple(cur_c.get("focus_xy", [0.5, 0.5]))
    # Smoothly interpolate zoom within beat
    bt_start = beat_times[min(bi, len(beat_times) - 1)][0] if beat_times else 0.0
    z_prog = intro(t, bt_start, 0.65)
    eff_zoom = mix(1.0, target_zoom, z_prog)
    eff_xy = (mix(0.5, target_xy[0], z_prog), mix(0.5, target_xy[1], z_prog))

    img_rect = (fx + 18, fy + 18, fw - 36, fh - 36)
    if img is not None:
        img_rect = draw_image_fit(
            canvas,
            img,
            fx + 18,
            fy + 18,
            fw - 36,
            fh - 36,
            r=16,
            zoom=eff_zoom,
            focus_xy=eff_xy,
            a=a_fig,
            bg_fill=spec.get("figure_bg", "#050a18"),
        )
        # Non-occluding perimeter corner brackets around target ROI (normalized [x1,y1,x2,y2] inside drawn image!)
        roi = cur_c.get("roi_norm")
        if roi and len(roi) == 4:
            rx0, ry0, rw0, rh0 = img_rect
            bx = rx0 + roi[0] * rw0
            by = ry0 + roi[1] * rh0
            bw = (roi[2] - roi[0]) * rw0
            bh = (roi[3] - roi[1]) * rh0
            # Clip brackets to stage interior
            canvas.save()
            canvas.clipRect(sk.Rect.MakeXYWH(fx + 16, fy + 16, fw - 32, fh - 32))
            draw_corner_brackets(canvas, bx, by, bw, bh, theme.highlight, a=z_prog, arm=30, stroke=4.5)
            canvas.restore()

    # Right callout explanation stack
    rx, rw = 1236, 588
    n = max(1, len(callouts))
    gap = 20
    ch = (636 - gap * (n - 1)) / n
    light_card = not theme.prefer_dark_cards
    fg = theme.ink if light_card else theme.white
    fg_sub = theme.ink_sub if light_card else theme.ice

    for i, co_item in enumerate(callouts):
        st = beat_times[min(i, len(beat_times) - 1)][0] if beat_times else (0.25 + i * 0.5)
        ai = intro(t, st, 0.48)
        if ai <= 0.01:
            continue
        cy = 262 + i * (ch + gap)
        is_act = (bi == i)
        pop_begin(canvas, rx + rw * 0.5, cy + ch * 0.5, ai, 30, 0)
        panel(canvas, rx, cy, rw, ch, theme, r=20, light=light_card, active=is_act, a=1.0)
        badge_txt = co_item.get("badge", f"焦点 {i + 1}")
        _, bw_txt = layout_runs(badge_txt, 19, True, "PingFang SC", False)
        pill_w = max(124.0, bw_txt + 36.0)
        box(canvas, rx + 20, cy + 20, pill_w, 32, 16, theme.amber if is_act else theme.primary, 1.0)
        draw_text(canvas, badge_txt, rx + 20 + pill_w * 0.5, cy + 43, 19, theme.white, True, align=0.5, a=1.0)
        draw_math(canvas, co_item.get("title", ""), rx + 20, cy + 90, sz=29, c=fg, bold=True, maxw=rw - 40, a=1.0)
        draw_wrapped_math(canvas, co_item.get("desc", ""), rx + 20, cy + 128, rw - 40, sz=23, c=fg_sub, a=1.0, max_lines=3 if n <= 2 else 2)
        pop_end(canvas, ai)


TEMPLATE_DISPATCH = {
    "hero_cover": render_hero_cover,
    "concept_cards": render_concept_cards,
    "dual_mapping": render_dual_mapping,
    "flow_pipeline": render_flow_pipeline,
    "formula_derivation": render_formula_derivation,
    "comparison_matrix": render_comparison_matrix,
    "figure_focus": render_figure_focus,
}
