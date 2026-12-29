"""PPTX theme, header/footer chrome mask, and safe zone extractor."""
from __future__ import annotations

import json
import os
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

DEFAULT_W, DEFAULT_H = 1280, 720


def pick_cjk_font(size: int, bold: bool = False, sc_index: int = 2) -> ImageFont.FreeTypeFont:
    assets_root = os.environ.get("SMARTCOURSE_ASSETS_ROOT", "").strip()
    env_fonts = (
        [
            f"{assets_root}/assets/fonts/NotoSansCJK-Regular.ttc",
            f"{assets_root}/assets/fonts/STHeiti-Medium.ttc",
        ]
        if assets_root
        else []
    )
    candidates = env_fonts + (
        [
            "/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-digital-human-20261221/assets/fonts/NotoSansCJK-Regular.ttc",
            "/Users/Apple/Library/Fonts/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
            "/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-runtime/assets/fonts/STHeiti-Medium.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/PingFang.ttc",
        ]
        if bold
        else [
            "/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-digital-human-20261221/assets/fonts/NotoSansCJK-Regular.ttc",
            "/Users/Apple/Library/Fonts/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            "/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-runtime/assets/fonts/STHeiti-Medium.ttc",
            "/System/Library/Fonts/STHeiti Light.ttc",
            "/System/Library/Fonts/PingFang.ttc",
        ]
    )
    for path_str in candidates:
        p = Path(path_str)
        if p.is_file():
            idx = sc_index if "NotoSansCJK" in path_str else 0
            try:
                return ImageFont.truetype(str(p), size, index=idx)
            except OSError:
                return ImageFont.truetype(str(p), size, index=0)
    return ImageFont.load_default()


def hex_to_rgb(hex_color: str, default: tuple[int, int, int] = (0, 102, 179)) -> tuple[int, int, int]:
    cleaned = str(hex_color or "").strip().lstrip("#")
    if len(cleaned) != 6:
        return default
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return default


def _rgb_brightness(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    return 0.299 * r + 0.587 * g + 0.114 * b


def default_style_contract(
    bg_hex: str = "#D6DFE8",
    primary_hex: str = "#0066B3",
    card_container_mode: str = "open_canvas",
    card_fill_hex: str = "#FFFFFF",
    card_border_hex: str = "#0066B3",
    section_marker: str = "hollow_square",
    bullet_marker: str = "check",
) -> dict[str, Any]:
    """Single source of truth for visual styling across Pillow, Manim, Composer, and HTML."""
    is_dark = _rgb_brightness(bg_hex) < 110.0
    return {
        "card_container_mode": card_container_mode,  # "open_canvas" | "card_panels"
        "card_fill_hex": card_fill_hex,
        "card_border_hex": card_border_hex,
        "section_marker": section_marker,  # "hollow_square" | "header_bar"
        "bullet_marker": bullet_marker,  # "check" | "dot"
        "question_overlay_mode": "unobtrusive_badge_and_subtitle",
        "subtitle_style": {
            "bg_rgba": [30, 41, 59, 210] if is_dark else [15, 23, 42, 178],
            "text_rgba": [248, 250, 252, 250] if is_dark else [255, 255, 255, 248],
            "border_rgba": None,
            "radius": 10,
            "font_px_1080p": 26,
            "min_x_ratio": 0.20,
        },
        "fidelity_thresholds": {
            "min_bg_pixel_ratio": 0.34 if card_container_mode == "open_canvas" else 0.14,
            "max_white_card_ratio": 0.28 if card_container_mode == "open_canvas" else 0.78,
        },
        "primary_hex": primary_hex,
        "bg_hex": bg_hex,
    }


@dataclass
class DeckTheme:
    source_pptx: str
    slide_count: int
    slide_size_in: list[float]
    mapped_font_linux: str
    blank_slide_png: str
    safe_zone_norm: list[float]  # [x, y, w, h] in [0, 1]
    safe_zone_manim: list[float]  # [x_min, y_min, x_max, y_max] in 14.22 x 8.0 frame
    header_mask_norm: list[float]
    footer_mask_norm: list[float]
    native_style: dict[str, str]
    ribbons: dict[str, str]
    dominant_fills: list[list[Any]] = field(default_factory=list)
    dominant_text_colors: list[list[Any]] = field(default_factory=list)
    sample_slides: list[dict[str, Any]] = field(default_factory=list)
    style_contract: dict[str, Any] = field(default_factory=default_style_contract)

    def get_style_contract(self) -> dict[str, Any]:
        base = default_style_contract(
            bg_hex=self.native_style.get("bg", "#D6DFE8"),
            primary_hex=self.native_style.get("chrome_primary", "#0066B3"),
        )
        if isinstance(self.style_contract, dict):
            merged = dict(base)
            for k, v in self.style_contract.items():
                if isinstance(v, dict) and isinstance(merged.get(k), dict):
                    merged[k] = {**merged[k], **v}
                else:
                    merged[k] = v
            return merged
        return base

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DeckTheme":
        clean = dict(data)
        if "style_contract" not in clean or not isinstance(clean["style_contract"], dict):
            ns = clean.get("native_style") or {}
            clean["style_contract"] = default_style_contract(
                bg_hex=str(ns.get("bg", "#D6DFE8")),
                primary_hex=str(ns.get("chrome_primary", "#0066B3")),
            )
        return cls(**clean)


def _compute_safe_zones(
    master_shapes: list[Any],
    sw_in: float,
    sh_in: float,
) -> tuple[list[float], list[float], list[float]]:
    header_bottom = 0.08
    footer_top = 0.93
    for shp in master_shapes:
        if shp.is_placeholder:
            continue
        y0 = shp.top.inches / max(sh_in, 1e-3)
        y1 = (shp.top.inches + shp.height.inches) / max(sh_in, 1e-3)
        if y1 <= 0.16:
            header_bottom = max(header_bottom, y1)
        if y0 >= 0.85:
            footer_top = min(footer_top, y0)
    # Reserve space below slide title text band and above university footer
    safe_x = 0.055
    safe_w = 0.89
    safe_y = min(0.24, max(0.165, header_bottom + 0.115))
    safe_bottom = max(0.84, min(0.925, footer_top - 0.025))
    safe_h = max(0.45, safe_bottom - safe_y)
    return (
        [round(safe_x, 4), round(safe_y, 4), round(safe_w, 4), round(safe_h, 4)],
        [0.0, 0.0, 1.0, round(header_bottom + 0.01, 4)],
        [0.0, round(footer_top - 0.01, 4), 1.0, round(1.0 - footer_top + 0.01, 4)],
    )


def _norm_to_manim_box(norm_box: list[float], frame_w: float = 14.222, frame_h: float = 8.0) -> list[float]:
    x, y, w, h = norm_box
    x_min = -frame_w / 2.0 + x * frame_w
    x_max = x_min + w * frame_w
    y_max = frame_h / 2.0 - y * frame_h
    y_min = y_max - h * frame_h
    return [round(x_min, 3), round(y_min, 3), round(x_max, 3), round(y_max, 3)]


class _EmuLen:
    def __init__(self, emu: int) -> None:
        self._emu = int(emu)

    @property
    def inches(self) -> float:
        return self._emu / 914400.0


class _XmlColor:
    def __init__(self, rgb_hex: str | None) -> None:
        self.type = 1 if rgb_hex else None
        self.rgb = rgb_hex.lstrip("#").upper() if rgb_hex else None


class _XmlFill:
    def __init__(self, rgb_hex: str | None) -> None:
        self.type = 1 if rgb_hex else None
        self.fore_color = _XmlColor(rgb_hex)


class _XmlFont:
    def __init__(self, rgb_hex: str | None) -> None:
        self.color = _XmlColor(rgb_hex)


class _XmlRun:
    def __init__(self, text: str, rgb_hex: str | None) -> None:
        self.text = text
        self.font = _XmlFont(rgb_hex)


class _XmlParagraph:
    def __init__(self, runs: list[_XmlRun]) -> None:
        self.runs = runs


class _XmlTextFrame:
    def __init__(self, paragraphs: list[_XmlParagraph]) -> None:
        self.paragraphs = paragraphs


class _XmlShape:
    def __init__(
        self,
        name: str,
        is_placeholder: bool,
        left_emu: int,
        top_emu: int,
        width_emu: int,
        height_emu: int,
        fill_hex: str | None,
        paragraphs: list[_XmlParagraph],
    ) -> None:
        self.name = name
        self.is_placeholder = is_placeholder
        self.left = _EmuLen(left_emu)
        self.top = _EmuLen(top_emu)
        self.width = _EmuLen(width_emu)
        self.height = _EmuLen(height_emu)
        self.fill = _XmlFill(fill_hex)
        self.has_text_frame = bool(paragraphs)
        self.text_frame = _XmlTextFrame(paragraphs)
        self.text = "\n".join("".join(r.text for r in p.runs) for p in paragraphs)


class _XmlBackground:
    def __init__(self, fill_hex: str | None) -> None:
        self.fill = _XmlFill(fill_hex)


class _XmlSlideLike:
    def __init__(self, bg_hex: str | None, shapes: list[_XmlShape]) -> None:
        self.background = _XmlBackground(bg_hex)
        self.shapes = shapes


def resolve_pptx_slide_xml_order(zf: zipfile.ZipFile) -> list[str]:
    """Resolve true PowerPoint presentation slide order via ppt/presentation.xml <p:sldIdLst> + .rels.

    Never assumes slide filenames (slide1.xml, slide2.xml, ...) match presentation order, because
    reordering slides inside PowerPoint updates <p:sldIdLst> without renaming XML files.
    """
    names = set(zf.namelist())
    ordered: list[str] = []
    if "ppt/presentation.xml" in names and "ppt/_rels/presentation.xml.rels" in names:
        try:
            rels_root = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
            rid_to_target: dict[str, str] = {}
            for rel in rels_root:
                if rel.tag.endswith("Relationship"):
                    rid = rel.attrib.get("Id", "")
                    tgt = rel.attrib.get("Target", "").strip()
                    if rid and tgt:
                        norm_t = tgt.lstrip("/")
                        if not norm_t.startswith("ppt/"):
                            norm_t = f"ppt/{norm_t.lstrip('./')}"
                        rid_to_target[rid] = norm_t

            pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
            ns_p = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
            r_id_attr = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
            sld_list = pres_root.find("p:sldIdLst", ns_p)
            if sld_list is not None:
                for sld_id in sld_list.findall("p:sldId", ns_p):
                    rid = sld_id.attrib.get(r_id_attr, "")
                    tgt = rid_to_target.get(rid, "")
                    if tgt in names and tgt not in ordered:
                        ordered.append(tgt)
        except ET.ParseError:
            ordered = []
    if ordered:
        return ordered

    def _slide_num(path_s: str) -> int:
        stem = Path(path_s).stem.replace("slide", "")
        return int(stem) if stem.isdigit() else 9999

    return sorted(
        (n for n in names if n.startswith("ppt/slides/slide") and n.endswith(".xml")),
        key=_slide_num,
    )


class _XmlPresentation:
    """Zero-dependency stdlib zipfile+XML PPTX reader matching python-pptx surface used by extract_deck_theme."""

    _NS = {
        "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
        "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    }

    def __init__(self, pptx_path: Path | str) -> None:
        self.slide_width = _EmuLen(12192000)  # 13.333 in default
        self.slide_height = _EmuLen(6858000)  # 7.5 in default
        self.slide_masters: list[_XmlSlideLike] = []
        self.slides: list[_XmlSlideLike] = []

        with zipfile.ZipFile(str(pptx_path), "r") as zf:
            names = set(zf.namelist())
            if "ppt/presentation.xml" in names:
                root = ET.fromstring(zf.read("ppt/presentation.xml"))
                sld_sz = root.find("p:sldSz", self._NS)
                if sld_sz is not None:
                    self.slide_width = _EmuLen(int(sld_sz.attrib.get("cx", 12192000)))
                    self.slide_height = _EmuLen(int(sld_sz.attrib.get("cy", 6858000)))

            master_files = sorted(n for n in names if n.startswith("ppt/slideMasters/slideMaster") and n.endswith(".xml"))
            for mf in master_files:
                self.slide_masters.append(self._parse_slide_xml(zf.read(mf)))
            if not self.slide_masters:
                self.slide_masters.append(_XmlSlideLike(None, []))

            slide_files = resolve_pptx_slide_xml_order(zf)
            for sf in slide_files:
                self.slides.append(self._parse_slide_xml(zf.read(sf)))

    def _srgb(self, parent: ET.Element | None) -> str | None:
        if parent is None:
            return None
        el = parent.find(".//a:srgbClr", self._NS)
        if el is not None and el.attrib.get("val"):
            return str(el.attrib["val"]).strip().upper()
        return None

    def _parse_slide_xml(self, xml_bytes: bytes) -> _XmlSlideLike:
        root = ET.fromstring(xml_bytes)
        bg_el = root.find(".//p:cSld/p:bg", self._NS)
        bg_hex = self._srgb(bg_el.find(".//a:solidFill", self._NS)) if bg_el is not None else None
        shapes: list[_XmlShape] = []
        for sp in root.findall(".//p:spTree/p:sp", self._NS):
            c_nv = sp.find("p:nvSpPr/p:cNvPr", self._NS)
            name = str(c_nv.attrib.get("name", "")) if c_nv is not None else ""
            is_ph = sp.find("p:nvSpPr/p:nvPr/p:ph", self._NS) is not None
            xfrm = sp.find("p:spPr/a:xfrm", self._NS)
            off = xfrm.find("a:off", self._NS) if xfrm is not None else None
            ext = xfrm.find("a:ext", self._NS) if xfrm is not None else None
            lx = int(off.attrib.get("x", 0)) if off is not None else 0
            ty = int(off.attrib.get("y", 0)) if off is not None else 0
            wx = int(ext.attrib.get("cx", 0)) if ext is not None else 0
            hy = int(ext.attrib.get("cy", 0)) if ext is not None else 0
            sp_pr = sp.find("p:spPr", self._NS)
            fill_el = sp_pr.find("a:solidFill", self._NS) if sp_pr is not None else None
            fill_hex = self._srgb(fill_el)
            paragraphs: list[_XmlParagraph] = []
            tx_body = sp.find("p:txBody", self._NS)
            if tx_body is not None:
                for p_el in tx_body.findall("a:p", self._NS):
                    runs: list[_XmlRun] = []
                    for r_el in p_el.findall("a:r", self._NS):
                        t_el = r_el.find("a:t", self._NS)
                        txt = t_el.text if (t_el is not None and t_el.text) else ""
                        r_pr = r_el.find("a:rPr", self._NS)
                        r_col = self._srgb(r_pr.find("a:solidFill", self._NS)) if r_pr is not None else None
                        runs.append(_XmlRun(txt, r_col))
                    paragraphs.append(_XmlParagraph(runs))
            shapes.append(_XmlShape(name, is_ph, lx, ty, wx, hy, fill_hex, paragraphs))
        return _XmlSlideLike(bg_hex, shapes)


def _open_presentation(pptx_path: Path | str) -> Any:
    try:
        from pptx import Presentation  # type: ignore[import-untyped]

        return Presentation(str(pptx_path))
    except ImportError:
        return _XmlPresentation(pptx_path)


def extract_deck_theme(
    pptx_path: Path | str,
    out_dir: Path | str,
    badge_text: str = "5+",
    canvas_size: tuple[int, int] = (DEFAULT_W, DEFAULT_H),
) -> DeckTheme:
    pptx_p = Path(pptx_path)
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    w, h = canvas_size

    prs = _open_presentation(pptx_p)
    sw = prs.slide_width.inches
    sh = prs.slide_height.inches
    sx, sy = w / sw, h / sh

    fill_counter: Counter[str] = Counter()
    text_col_counter: Counter[str] = Counter()
    bg_hex = "#FFFFFF"
    ribbons = {"left": "", "right": "", "footer": ""}

    master = prs.slide_masters[0]
    try:
        if master.background.fill.type == 1:
            bg_hex = f"#{str(master.background.fill.fore_color.rgb).upper()}"
    except (AttributeError, ValueError, TypeError):
        pass

    for shp in master.shapes:
        if shp.is_placeholder:
            continue
        try:
            if shp.fill.type == 1:
                c = f"#{str(shp.fill.fore_color.rgb).upper()}"
                fill_counter[c] += 2
        except (AttributeError, ValueError, TypeError):
            pass
        if shp.has_text_frame and shp.text.strip():
            x_in, y_in = shp.left.inches, shp.top.inches
            txt = shp.text.strip().replace("\n", " ")
            if y_in < 0.7 and x_in < sw * 0.35:
                ribbons["left"] = txt
            elif y_in < 0.7 and x_in > sw * 0.50:
                ribbons["right"] = txt
            elif y_in > sh - 1.0:
                ribbons["footer"] = txt

    sample_slides: list[dict[str, Any]] = []
    slide_area = max(sw * sh, 1e-3)
    card_area_ratios: list[float] = []
    card_fill_counter: Counter[str] = Counter()
    bullet_check_hits = 0
    bullet_dot_hits = 0
    for idx, sl in enumerate(list(prs.slides)[:12], start=1):
        try:
            if sl.background.fill.type == 1 and bg_hex == "#FFFFFF":
                bg_hex = f"#{str(sl.background.fill.fore_color.rgb).upper()}"
        except (AttributeError, ValueError, TypeError):
            pass
        texts: list[str] = []
        slide_card_area = 0.0
        for shp in sl.shapes:
            if shp.has_text_frame and shp.text.strip():
                clean_t = shp.text.strip().replace("\n", " ")
                texts.append(clean_t)
                if "✓" in clean_t or "√" in clean_t:
                    bullet_check_hits += 1
                if "•" in clean_t or "▪" in clean_t:
                    bullet_dot_hits += 1
                for p in shp.text_frame.paragraphs:
                    for r in p.runs:
                        try:
                            if r.font.color and r.font.color.type == 1:
                                text_col_counter[f"#{str(r.font.color.rgb).upper()}"] += 1
                        except (AttributeError, ValueError, TypeError):
                            pass
            try:
                if shp.fill.type == 1:
                    c_hex = f"#{str(shp.fill.fore_color.rgb).upper()}"
                    fill_counter[c_hex] += 1
                    area_ratio = (shp.width.inches * shp.height.inches) / slide_area
                    y_norm = shp.top.inches / max(sh, 1e-3)
                    # Content-zone large card rectangle distinct from background
                    if 0.12 <= area_ratio <= 0.78 and 0.12 <= y_norm <= 0.86 and c_hex != bg_hex:
                        slide_card_area += area_ratio
                        card_fill_counter[c_hex] += 1
            except (AttributeError, ValueError, TypeError):
                pass
        card_area_ratios.append(min(1.0, slide_card_area))
        sample_slides.append(
            {
                "slide_num": idx,
                "title": texts[0][:60] if texts else f"Slide {idx}",
                "excerpt": " ".join(texts)[:220],
            }
        )

    title_cands = [
        c for c, _ in text_col_counter.most_common() if c not in ("#FFFFFF", "#000000", "#111111")
    ]
    primary_cands = [
        c for c, _ in fill_counter.most_common() if c not in ("#FFFFFF", "#000000", "#F2F2F2", bg_hex)
    ]
    primary_hex = primary_cands[0] if primary_cands else (title_cands[0] if title_cands else "#1E3A8A")
    title_hex = title_cands[0] if title_cands else primary_hex
    is_dark = _rgb_brightness(bg_hex) < 110.0
    ink_hex = "#F5F7FA" if is_dark else "#111111"
    footer_hex = "#CBD5E1" if is_dark else "#535353"

    safe_norm, header_mask, footer_mask = _compute_safe_zones(list(master.shapes), sw, sh)
    safe_manim = _norm_to_manim_box(safe_norm)

    # Render clean blank canvas inheriting slide master header/footer geometry
    img = Image.new("RGB", (w, h), hex_to_rgb(bg_hex, (214, 223, 232)))
    draw = ImageDraw.Draw(img)
    scale = w / 1280.0
    f_rib = pick_cjk_font(max(12, int(round(15 * scale))), bold=True)
    f_num = pick_cjk_font(max(13, int(round(17 * scale))), bold=True)
    f_foot = pick_cjk_font(max(11, int(round(14 * scale))), bold=False)

    drew_chrome = False
    for shp in master.shapes:
        if shp.is_placeholder:
            continue
        x0 = shp.left.inches * sx
        y0 = shp.top.inches * sy
        x1 = x0 + shp.width.inches * sx
        y1 = y0 + shp.height.inches * sy
        fc = None
        try:
            if shp.fill.type == 1:
                fc = hex_to_rgb(str(shp.fill.fore_color.rgb))
        except (AttributeError, ValueError, TypeError):
            pass
        if fc is not None and (y1 <= 96 * scale or y0 >= h - 96 * scale or (x1 - x0) * (y1 - y0) < w * h * 0.25):
            drew_chrome = True
            if "圆" in shp.name or (abs((x1 - x0) - (y1 - y0)) < 10 * scale and (x1 - x0) < 96 * scale):
                draw.ellipse((x0, y0, x1, y1), fill=fc)
                tw = draw.textlength(badge_text, font=f_num)
                draw.text((x0 + (x1 - x0 - tw) / 2.0, y0 + (y1 - y0 - 20 * scale) / 2.0), badge_text, font=f_num, fill=(255, 255, 255))
            else:
                draw.rectangle((x0, y0, x1, y1), fill=fc)
        if shp.has_text_frame and shp.text.strip():
            txt = shp.text.strip().replace("\n", " ")
            if y0 < 64 * scale:
                tw = draw.textlength(txt, font=f_rib)
                draw.text((x0 + (x1 - x0 - tw) / 2.0, y0 + max(3 * scale, (y1 - y0 - 18 * scale) / 2.0)), txt, font=f_rib, fill=(255, 255, 255))
            elif y0 > h - 96 * scale:
                draw.text((x0 + 4 * scale, y0 + 2 * scale), txt, font=f_foot, fill=hex_to_rgb(footer_hex, (83, 83, 83)))

    if not drew_chrome:
        bar_h = max(8, int(round(14 * scale)))
        draw.rectangle((0, 0, w, bar_h), fill=hex_to_rgb(primary_hex))
        cx, cy, r = w - int(48 * scale), int(42 * scale), int(21 * scale)
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=hex_to_rgb(primary_hex))
        tw = draw.textlength(badge_text, font=f_num)
        draw.text((cx - tw / 2.0, cy - 10 * scale), badge_text, font=f_num, fill=(255, 255, 255))

    blank_png = out_p / f"blank_chrome_{badge_text.replace('+', 'plus')}.png"
    img.save(blank_png)

    avg_card_ratio = sum(card_area_ratios) / float(max(1, len(card_area_ratios)))
    inferred_card_mode = "card_panels" if avg_card_ratio >= 0.22 else "open_canvas"
    inferred_card_fill = card_fill_counter.most_common(1)[0][0] if card_fill_counter else "#FFFFFF"
    inferred_sec_marker = "header_bar" if inferred_card_mode == "card_panels" else "hollow_square"
    inferred_bullet_marker = "dot" if (bullet_dot_hits > bullet_check_hits and bullet_dot_hits >= 2) else "check"
    style_contract = default_style_contract(
        bg_hex=bg_hex,
        primary_hex=primary_hex,
        card_container_mode=inferred_card_mode,
        card_fill_hex=inferred_card_fill,
        card_border_hex=primary_hex,
        section_marker=inferred_sec_marker,
        bullet_marker=inferred_bullet_marker,
    )
    style_contract["pptx_measured_card_ratio"] = round(avg_card_ratio, 4)
    style_contract["has_dual_top_ribbons"] = bool(
        drew_chrome and (bool(ribbons.get("left")) and bool(ribbons.get("right")))
    )

    theme = DeckTheme(
        source_pptx=str(pptx_p),
        slide_count=len(prs.slides),
        slide_size_in=[round(sw, 3), round(sh, 3)],
        mapped_font_linux="Noto Sans CJK SC",
        blank_slide_png=str(blank_png),
        safe_zone_norm=safe_norm,
        safe_zone_manim=safe_manim,
        header_mask_norm=header_mask,
        footer_mask_norm=footer_mask,
        native_style={
            "bg": bg_hex,
            "chrome_primary": primary_hex,
            "title": title_hex,
            "accent": "#0000FF" if primary_hex == "#0066B3" else primary_hex,
            "highlight_amber": "#D97706",
            "highlight_amber_bg": "#FEF3C7",
            "ghost_gray": "#94A3B8",
            "ink": ink_hex,
            "footer_gray": footer_hex,
            "node_mint": "#DFF6E6" if not is_dark else "#1E3A2F",
            "sum_lavender": "#EBE2FF" if not is_dark else "#2D2546",
            "act_ice": "#F0F4FD" if not is_dark else "#1E293B",
            "header_pale": "#DCE9F7" if not is_dark else "#243447",
        },
        ribbons=ribbons,
        dominant_fills=[[c, n] for c, n in fill_counter.most_common(6)],
        dominant_text_colors=[[c, n] for c, n in text_col_counter.most_common(6)],
        sample_slides=sample_slides,
        style_contract=style_contract,
    )
    (out_p / "theme.json").write_text(json.dumps(theme.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return theme


def export_slide_png(
    pptx_path: Path | str,
    slide_index_1based: int,
    out_png: Path | str,
    runtime_tmp_dir: Path | str,
    canvas_size: tuple[int, int] = (DEFAULT_W, DEFAULT_H),
    *,
    prefer_pillow: bool = False,
) -> Path:
    """Export one slide PNG using soffice when available, or Pillow fallback card (no /tmp writes)."""
    out_p = Path(out_png)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = Path(runtime_tmp_dir)
    tmp_p.mkdir(parents=True, exist_ok=True)
    pptx_p = Path(pptx_path)

    # Attempt soffice -> pdf -> pdftoppm if installed (unless caller requested Pillow CJK render)
    if not prefer_pillow:
        env = {**os.environ, "HOME": str(tmp_p), "TMPDIR": str(tmp_p), "TEMP": str(tmp_p), "TMP": str(tmp_p)}
        try:
            pdf_out = tmp_p / f"{pptx_p.stem}.pdf"
            if not pdf_out.is_file():
                subprocess.run(
                    ["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_p), str(pptx_p)],
                    check=True,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=45,
                    env=env,
                )
            if pdf_out.is_file():
                prefix = tmp_p / f"slide_render_{slide_index_1based}"
                subprocess.run(
                    [
                        "pdftoppm",
                        "-png",
                        "-r",
                        "150",
                        "-f",
                        str(slide_index_1based),
                        "-l",
                        str(slide_index_1based),
                        str(pdf_out),
                        str(prefix),
                    ],
                    check=True,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=30,
                    env=env,
                )
                cands = sorted(tmp_p.glob(f"slide_render_{slide_index_1based}*.png"))
                if cands:
                    im = Image.open(cands[0]).convert("RGB").resize(canvas_size, Image.LANCZOS)
                    im.save(out_p)
                    return out_p
        except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            pass

    # Clean CJK Pillow render from PPTX paragraphs & extracted native theme
    theme = extract_deck_theme(pptx_p, tmp_p / "theme_preview", badge_text=str(slide_index_1based), canvas_size=canvas_size)
    prs = _open_presentation(pptx_p)
    idx = max(0, min(len(prs.slides) - 1, slide_index_1based - 1))
    sl = prs.slides[idx]
    img = Image.open(theme.blank_slide_png).convert("RGB")
    draw = ImageDraw.Draw(img)
    shape_blocks: list[list[str]] = []
    for sh in sl.shapes:
        if sh.has_text_frame and sh.text.strip():
            lines = [ln.strip() for ln in sh.text.splitlines() if ln.strip()]
            if lines:
                shape_blocks.append(lines)
    scale = canvas_size[0] / 1280.0
    f_title = pick_cjk_font(int(34 * scale), bold=True)
    f_body = pick_cjk_font(int(24 * scale), bold=False)
    f_foot = pick_cjk_font(int(15 * scale), bold=False)
    x0 = int(theme.safe_zone_norm[0] * canvas_size[0])
    max_w = int(0.84 * canvas_size[0])

    def _wrap_px(text: str, font_obj: Any, lim_w: int) -> list[str]:
        out_lns: list[str] = []
        cur = ""
        for ch in text:
            cand = cur + ch
            bb = draw.textbbox((0, 0), cand, font=font_obj)
            if cur and (bb[2] - bb[0]) > lim_w:
                out_lns.append(cur)
                cur = ch
            else:
                cur = cand
        if cur:
            out_lns.append(cur)
        return out_lns

    footer_line = ""
    if len(shape_blocks) >= 2 and len(shape_blocks[-1]) == 1 and ("第" in shape_blocks[-1][0] and "页" in shape_blocks[-1][0]):
        footer_line = shape_blocks.pop()[0]

    if shape_blocks:
        ttl_lines = _wrap_px(" ".join(shape_blocks[0]), f_title, max_w)
        y_t = int(0.085 * canvas_size[1])
        for tl in ttl_lines[:2]:
            draw.text((x0, y_t), tl, font=f_title, fill=hex_to_rgb(theme.native_style["title"]))
            y_t += int(48 * scale)

    y_cur = int(0.24 * canvas_size[1])
    for blk in shape_blocks[1:]:
        for para in blk:
            for wl in _wrap_px(para, f_body, max_w - 20):
                if y_cur > int(0.84 * canvas_size[1]):
                    break
                draw.text((x0 + 10, y_cur), wl, font=f_body, fill=hex_to_rgb(theme.native_style["ink"]))
                y_cur += int(42 * scale)
            y_cur += int(14 * scale)

    if footer_line:
        draw.text((x0, int(0.92 * canvas_size[1])), footer_line, font=f_foot, fill=hex_to_rgb(theme.native_style.get("muted", "#5A6577")))
    img.save(out_p)
    return out_p
