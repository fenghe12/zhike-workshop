#!/usr/bin/env python3
"""Content-adaptive multi-discipline visual themes for SmartCourse Film Engine.

Each theme provides broadcast-grade gradients, card palettes, contrast-safe ink
tokens, ribbon chrome colors, and a bespoke procedural studio backdrop generator.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

import skia as sk

W, H = 1920, 1080


def hex_color(h: str, alpha: float = 1.0) -> int:
    s = h.lstrip("#")
    r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    a = max(0, min(255, int(round(alpha * 255))))
    return sk.ColorSetARGB(a, r, g, b)


@dataclass(frozen=True)
class Theme:
    id: str
    name_zh: str
    domain_en: str
    # Studio gradient stops
    bg_stops: tuple[str, ...]
    glow_primary: str
    glow_secondary: str
    # Structural surfaces
    dark_card: str
    dark_glass: str
    paper: str
    paper_alt: str
    # Text inks
    ink: str
    ink_sub: str
    white: str
    ice: str
    # Accents
    primary: str
    secondary: str
    accent: str
    highlight: str
    amber: str
    # Chrome ribbon
    ribbon_main: str
    ribbon_stripe: str
    ribbon_pill_end: str
    # Backdrop style key
    backdrop_motif: str  # constellation | contour | starfield | grid | editorial
    # Prefer dark frosted cards over light paper cards on content-heavy dark-image slides
    prefer_dark_cards: bool = False


THEMES: dict[str, Theme] = {
    "tech_cyan": Theme(
        id="tech_cyan",
        name_zh="深海科技青蓝（计算机与工程）",
        domain_en="COMPUTER SCIENCE",
        bg_stops=("#05213f", "#074d70", "#055d78", "#0a3258"),
        glow_primary="#3ac1ce",
        glow_secondary="#0a91c5",
        dark_card="#08294a",
        dark_glass="#061d36",
        paper="#f2f9ff",
        paper_alt="#e5f3ff",
        ink="#0a3466",
        ink_sub="#31537a",
        white="#ffffff",
        ice="#c9e9ff",
        primary="#1063ae",
        secondary="#047887",
        accent="#5ff5dd",
        highlight="#ffda83",
        amber="#f59e0b",
        ribbon_main="#127ec9",
        ribbon_stripe="#43e5dc",
        ribbon_pill_end="#c8e6fc",
        backdrop_motif="constellation",
    ),
    "botanical_emerald": Theme(
        id="botanical_emerald",
        name_zh="森境生态青绿（生物与生命科学）",
        domain_en="LIFE SCIENCES & ECOLOGY",
        bg_stops=("#041e1b", "#083b33", "#0c4e41", "#062a25"),
        glow_primary="#2dd4bf",
        glow_secondary="#10b981",
        dark_card="#072c27",
        dark_glass="#05201c",
        paper="#f5fbf7",
        paper_alt="#e6f5ec",
        ink="#0b3b2e",
        ink_sub="#2f5e50",
        white="#ffffff",
        ice="#c7f2e3",
        primary="#0f766e",
        secondary="#15803d",
        accent="#4ade80",
        highlight="#fcd34d",
        amber="#d97706",
        ribbon_main="#0d856f",
        ribbon_stripe="#4ade80",
        ribbon_pill_end="#d1fae5",
        backdrop_motif="contour",
    ),
    "cosmos_indigo": Theme(
        id="cosmos_indigo",
        name_zh="深空星穹靛蓝（天文与宇宙学）",
        domain_en="ASTROPHYSICS & COSMOLOGY",
        bg_stops=("#040718", "#0b1436", "#131f4d", "#070c24"),
        glow_primary="#38bdf8",
        glow_secondary="#818cf8",
        dark_card="#0c1538",
        dark_glass="#080e28",
        paper="#f0f5ff",
        paper_alt="#e1ecff",
        ink="#0f1e4a",
        ink_sub="#384b7a",
        white="#ffffff",
        ice="#cde4ff",
        primary="#2563eb",
        secondary="#4f46e5",
        accent="#67e8f9",
        highlight="#fde047",
        amber="#f59e0b",
        ribbon_main="#274bdb",
        ribbon_stripe="#67e8f9",
        ribbon_pill_end="#dbeafe",
        backdrop_motif="starfield",
        prefer_dark_cards=True,
    ),
    "math_obsidian": Theme(
        id="math_obsidian",
        name_zh="曜石金箔（数学与形式逻辑）",
        domain_en="MATHEMATICS & LOGIC",
        bg_stops=("#101522", "#1a243b", "#202e4a", "#121929"),
        glow_primary="#60a5fa",
        glow_secondary="#f59e0b",
        dark_card="#151f33",
        dark_glass="#0e1524",
        paper="#fbf9f3",
        paper_alt="#f3eee2",
        ink="#16213e",
        ink_sub="#46526e",
        white="#ffffff",
        ice="#dbe7ff",
        primary="#1d4ed8",
        secondary="#b45309",
        accent="#fbbf24",
        highlight="#93c5fd",
        amber="#d97706",
        ribbon_main="#1e40af",
        ribbon_stripe="#fbbf24",
        ribbon_pill_end="#fef3c7",
        backdrop_motif="grid",
    ),
    "editorial_coral": Theme(
        id="editorial_coral",
        name_zh="刊印珊瑚蓝（数据可视化与设计）",
        domain_en="DATA & VISUAL DESIGN",
        bg_stops=("#0c192c", "#162d4b", "#1e3a5f", "#102138"),
        glow_primary="#2dd4bf",
        glow_secondary="#fb7185",
        dark_card="#122640",
        dark_glass="#0b182a",
        paper="#ffffff",
        paper_alt="#f1f5f9",
        ink="#0f172a",
        ink_sub="#475569",
        white="#ffffff",
        ice="#d8e6f5",
        primary="#0284c7",
        secondary="#e11d48",
        accent="#2dd4bf",
        highlight="#fb7185",
        amber="#f59e0b",
        ribbon_main="#0369a1",
        ribbon_stripe="#fb7185",
        ribbon_pill_end="#ffe4e6",
        backdrop_motif="editorial",
    ),
    "violet_logic": Theme(
        id="violet_logic",
        name_zh="紫晶形式逻辑（类型系统与理论计算）",
        domain_en="FORMAL TYPE SYSTEMS & PL",
        bg_stops=("#100a26", "#1d1345", "#291b5e", "#130d30"),
        glow_primary="#a78bfa",
        glow_secondary="#34d399",
        dark_card="#181038",
        dark_glass="#100b26",
        paper="#f7f5ff",
        paper_alt="#ede8ff",
        ink="#1e1348",
        ink_sub="#4a3d7a",
        white="#ffffff",
        ice="#e0d6ff",
        primary="#6d28d9",
        secondary="#059669",
        accent="#5eead4",
        highlight="#fde047",
        amber="#f59e0b",
        ribbon_main="#5b21b6",
        ribbon_stripe="#5eead4",
        ribbon_pill_end="#ede9fe",
        backdrop_motif="lattice",
    ),
}


def select_theme(title_and_text: str, override: str | None = None) -> Theme:
    """Auto-select a content-matched discipline theme from PPTX text & title."""
    if override and override in THEMES:
        return THEMES[override]
    low = title_and_text.lower()
    scores = {
        "cosmos_indigo": sum(
            low.count(k)
            for k in (
                "astronomy", "cmb", "cosmic", "galaxy", "black hole", "quasar",
                "planck", "wmap", "multipole", "hubble", "redshift", "star",
                "宇宙", "黑洞", "星系", "天文", "微波背景", "多极矩",
            )
        ),
        "botanical_emerald": sum(
            low.count(k)
            for k in (
                "biology", "ecology", "habitat", "species", "grain", "patches",
                "hawk", "wren", "r-selected", "k-selected", "organism", "cell",
                "生物", "生态", "物种", "种群", "景观", "粒度", "生境",
            )
        ),
        "math_obsidian": sum(
            low.count(k)
            for k in (
                "probability", "bayes", "theorem", "partition", "sample space",
                "type system", "derivation", "proof", "lemma", "axiom", "calculus",
                "概率", "定理", "推导", "证明", "类型系统", "矩阵",
            )
        ),
        "editorial_coral": sum(
            low.count(k)
            for k in (
                "present data", "chart", "scatter", "histogram", "bar graph",
                "heatmap", "visualization", "imgd", "export", "infographic",
                "图表", "数据展示", "散点图", "可视化", "柱状图",
            )
        ),
        "tech_cyan": sum(
            low.count(k)
            for k in (
                "graphics", "javascript", "canvas", "listener", "callback",
                "event", "mouse", "program", "shader", "camera", "pipeline",
                "neural", "algorithm", "function", "交互", "编程", "神经网络",
            )
        ),
    }
    best = max(scores.items(), key=lambda kv: kv[1])
    return THEMES[best[0]] if best[1] > 0 else THEMES["tech_cyan"]


def _paint(c: str, alpha: float = 1.0, stroke: float = 0.0) -> sk.Paint:
    p = sk.Paint(AntiAlias=True, Color=hex_color(c, alpha))
    if stroke > 0:
        p.setStyle(sk.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(sk.Paint.kRound_Cap)
        p.setStrokeJoin(sk.Paint.kRound_Join)
    return p


def _glow(canvas: sk.Canvas, x: float, y: float, r: float, c: str, alpha: float) -> None:
    p = sk.Paint(AntiAlias=True)
    p.setShader(
        sk.GradientShader.MakeRadial(
            (x, y),
            r,
            [hex_color(c, alpha), hex_color(c, alpha * 0.35), hex_color(c, 0.0)],
            [0.0, 0.45, 1.0],
        )
    )
    canvas.drawCircle(x, y, r, p)


def build_theme_backdrop(theme: Theme) -> sk.Image:
    """Render and snapshot the static procedural studio backdrop for a theme."""
    surf = sk.Surface(W, H)
    c = surf.getCanvas()

    # Base diagonal gradient
    gp = sk.Paint(AntiAlias=True)
    gp.setShader(
        sk.GradientShader.MakeLinear(
            [(90, 30), (1740, 1280)],
            [hex_color(s, 1.0) for s in theme.bg_stops],
        )
    )
    c.drawRect(sk.Rect.MakeXYWH(0, 0, W, H), gp)

    # Ambient volumetric studio glows
    _glow(c, 1520, 360, 960, theme.glow_primary, 0.21)
    _glow(c, 220, 240, 820, theme.glow_secondary, 0.14)
    _glow(c, 960, 1020, 760, theme.glow_primary, 0.10)

    rnd = random.Random(hash(theme.id) & 0xFFFF)

    if theme.backdrop_motif == "constellation":
        for side in (0, 1):
            pts = [
                (rnd.uniform(-90, 540) if side == 0 else rnd.uniform(1320, 2000), rnd.uniform(-60, 1140))
                for _ in range(36)
            ]
            for i, (x0, y0) in enumerate(pts):
                for x1, y1 in pts[i + 1 :]:
                    if (x1 - x0) ** 2 + (y1 - y0) ** 2 < 195**2:
                        c.drawLine(x0, y0, x1, y1, _paint(theme.accent, 0.095, 1.1))
                c.drawCircle(x0, y0, rnd.uniform(2.0, 5.0), _paint(theme.ice, 0.25))
        for j in range(28):
            pth = sk.Path()
            pth.moveTo(-20, 820 + 3.2 * j)
            pth.cubicTo(450, 1080 + 2 * j, 1270, 800 + 8 * j, 1950, 975 - 4 * j)
            c.drawPath(pth, _paint(theme.accent, max(0.02, 0.09 - j * 0.002), 1.0))

    elif theme.backdrop_motif == "contour":
        # Topographic ecological elevation contour ribbons
        for j in range(18):
            pth = sk.Path()
            y_base = 110 + j * 58
            pth.moveTo(-40, y_base)
            for step in range(1, 7):
                x = step * 340
                amp = 42 * math.sin(j * 0.45 + step * 0.9)
                pth.quadTo(x - 170, y_base + amp, x, y_base - amp * 0.45)
            c.drawPath(pth, _paint(theme.accent, 0.065 if j % 2 == 0 else 0.04, 1.25))
        for cx, cy, r0 in [(210, 880, 140), (1710, 240, 170)]:
            for k in range(5):
                r = r0 + k * 46
                rect = sk.Rect.MakeXYWH(cx - r * 1.35, cy - r * 0.8, r * 2.7, r * 1.6)
                c.drawOval(rect, _paint(theme.ice, 0.065 - k * 0.008, 1.2))

    elif theme.backdrop_motif == "starfield":
        # Deep-space starfield + subtle elliptical cosmology orbits
        for cx, cy, rx, ry, rot in [
            (960, 540, 880, 320, -14),
            (960, 540, 680, 240, 18),
            (1560, 280, 420, 180, -25),
        ]:
            c.save()
            c.translate(cx, cy)
            c.rotate(rot)
            c.drawOval(sk.Rect.MakeXYWH(-rx, -ry, rx * 2, ry * 2), _paint(theme.ice, 0.06, 1.15))
            c.restore()
        for _ in range(420):
            sx, sy = rnd.uniform(0, W), rnd.uniform(0, H)
            sr = rnd.uniform(0.5, 2.3)
            col = theme.white if rnd.random() > 0.25 else (theme.accent if rnd.random() > 0.5 else theme.highlight)
            c.drawCircle(sx, sy, sr, _paint(col, rnd.uniform(0.08, 0.48)))
        for _ in range(18):
            sx, sy = rnd.uniform(80, W - 80), rnd.uniform(80, H - 80)
            _glow(c, sx, sy, rnd.uniform(14, 34), theme.accent, 0.14)
            c.drawCircle(sx, sy, 2.2, _paint(theme.white, 0.72))

    elif theme.backdrop_motif == "grid":
        # Subtle Cartesian grid + golden arcs
        step = 64
        for gx in range(0, W + 1, step):
            c.drawLine(gx, 0, gx, H, _paint(theme.ice, 0.045, 1.0))
        for gy in range(0, H + 1, step):
            c.drawLine(0, gy, W, gy, _paint(theme.ice, 0.045, 1.0))
        for rad in (340, 520, 740):
            c.drawCircle(1720, 240, rad, _paint(theme.accent, 0.06, 1.2))
            c.drawCircle(180, 960, rad * 0.75, _paint(theme.highlight, 0.05, 1.2))

    elif theme.backdrop_motif == "lattice":
        # Formal proof-tree / abstract syntax diamond lattice + subtle corner arcs
        step_x, step_y = 96, 84
        for row in range(0, H // step_y + 2):
            for col in range(0, W // step_x + 2):
                px = col * step_x + (step_x * 0.5 if row % 2 else 0)
                py = row * step_y
                if px < 420 or px > 1480:
                    c.drawLine(px, py, px + step_x * 0.5, py + step_y, _paint(theme.glow_primary, 0.06, 1.0))
                    c.drawLine(px, py, px - step_x * 0.5, py + step_y, _paint(theme.accent, 0.045, 1.0))
                    c.drawCircle(px, py, 2.2, _paint(theme.ice, 0.16))
        for rad in (280, 440, 620):
            c.drawCircle(1680, 260, rad, _paint(theme.glow_primary, 0.065, 1.2))
            c.drawCircle(200, 880, rad * 0.7, _paint(theme.accent, 0.055, 1.2))

    else:  # editorial
        # Crisp editorial angled stripes + data dot matrix
        for k in range(8):
            x0 = 1320 + k * 78
            c.drawLine(x0, -40, x0 - 420, H + 40, _paint(theme.accent, 0.055, 1.4))
        for gx in range(96, 520, 36):
            for gy in range(740, 1020, 36):
                c.drawCircle(gx, gy, 1.6, _paint(theme.ice, 0.12))

    # Subtle ambient speckles across all themes for studio depth
    for _ in range(180):
        c.drawCircle(
            rnd.uniform(0, W),
            rnd.uniform(0, H),
            rnd.uniform(0.5, 1.7),
            _paint(theme.white, rnd.uniform(0.03, 0.18)),
        )

    return surf.makeImageSnapshot()
