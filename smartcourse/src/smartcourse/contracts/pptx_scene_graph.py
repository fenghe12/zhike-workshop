"""Native PPTX Scene-Graph Parser & Beat-to-Object Alignment (Phase 2).

Parses editable PPTX XML directly in exact presentation order (``sldIdLst`` + rels),
preserving object IDs, cumulative group transforms (``grpSp``), z-order, fonts/sizes/colors,
absolute normalized bounding boxes, headers/footers, pictures, OMML & MathType equations,
tables, connectors, and figure-text relationships.

Explicitly defines the Phase-2 supported object scope and fails-stop on unknown/unsupported
objects (such as SmartArt diagrams, Charts, non-equation OLE embeds, media) instead of
silently falling back to static full-slide display.
"""
from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# Explicit Phase-2 supported scope (six STEM domains: neural_networks, optimization,
# linear_algebra, probability_stats, algorithms_dp, university_physics).
SUPPORTED_PPTX_OBJECT_TYPES: tuple[str, ...] = (
    "textbox",
    "shape",
    "group",
    "picture",
    "equation_omml",
    "equation_ole_mathtype",
    "table",
    "connector",
    "header_footer",
)

SUPPORTED_MATHTYPE_PROGIDS: frozenset[str] = frozenset({"Equation.3", "Equation.DSMT4", "Equation.2"})

_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def _decode_symbol_pua(text: str) -> str:
    """Decode legacy Windows Symbol-font Private Use Area glyphs into standard Unicode math symbols."""
    if not text:
        return text
    pua = {
        "\uf020": " ", "\uf028": "(", "\uf029": ")", "\uf02a": "*", "\uf02b": "+",
        "\uf02d": "−", "\uf02f": "/", "\uf03d": "=", "\uf044": "Δ", "\uf053": "Σ",
        "\uf061": "α", "\uf062": "β", "\uf064": "δ", "\uf067": "γ", "\uf068": "η",
        "\uf070": "π", "\uf071": "θ", "\uf077": "ω", "\uf0a3": "≤", "\uf0b3": "≥",
        "\uf0b4": "×", "\uf0b7": "·", "\uf0b9": "≠", "\uf0d6": "√", "\uf0ae": "→",
    }
    out = "".join(pua.get(ch, ch) for ch in text)
    return re.sub(r"[\uf000-\uf0ff]", "", out)


@dataclass
class TextRunStyle:
    text: str
    font_family: str = ""
    font_size_pt: float | None = None
    bold: bool = False
    italic: bool = False
    color_hex: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ParagraphBlock:
    text: str
    level: int = 0
    align: str = "l"
    has_bullet: bool = False
    runs: list[TextRunStyle] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["runs"] = [r.to_dict() for r in self.runs]
        return d


@dataclass
class SceneObject:
    object_id: str
    xml_id: str
    name: str
    obj_type: str  # one of SUPPORTED_PPTX_OBJECT_TYPES
    z_order: int
    bbox_norm: list[float]  # [x, y, w, h] in [0, 1]
    parent_group_id: str | None = None
    placeholder_type: str = ""
    is_header_footer: bool = False
    text: str = ""
    paragraphs: list[ParagraphBlock] = field(default_factory=list)
    font_family: str = ""
    font_size_pt: float | None = None
    fill_hex: str = ""
    stroke_hex: str = ""
    shape_preset: str = ""
    media_rel_path: str = ""
    extracted_media_path: str = ""
    table_rows: list[list[str]] = field(default_factory=list)
    equation_steps: list[str] = field(default_factory=list)
    connector_from_xml_id: str = ""
    connector_to_xml_id: str = ""
    reveal_mode: str = "line_reveal"  # char_reveal | line_reveal | row_reveal | equation_step_reveal | group_logical_reveal | fade_in | chrome_static
    group_child_ids: list[str] = field(default_factory=list)
    style_meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["paragraphs"] = [p.to_dict() for p in self.paragraphs]
        return d


@dataclass
class UnsupportedPptxObject:
    object_id: str
    xml_id: str
    name: str
    xml_tag: str
    reason: str
    bbox_norm: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SlideSceneGraph:
    slide_num: int
    slide_xml_path: str
    slide_w_emu: int
    slide_h_emu: int
    bg_hex: str = ""
    title_text: str = ""
    objects: list[SceneObject] = field(default_factory=list)
    unsupported_objects: list[UnsupportedPptxObject] = field(default_factory=list)
    figure_text_links: list[dict[str, Any]] = field(default_factory=list)
    logical_order_ids: list[str] = field(default_factory=list)
    progressive_supported: bool = True
    mc_fallback_skipped_count: int = 0
    ole_preview_deduped_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "slide_num": self.slide_num,
            "slide_xml_path": self.slide_xml_path,
            "slide_w_emu": self.slide_w_emu,
            "slide_h_emu": self.slide_h_emu,
            "bg_hex": self.bg_hex,
            "title_text": self.title_text,
            "object_count": len(self.objects),
            "unsupported_count": len(self.unsupported_objects),
            "progressive_supported": self.progressive_supported,
            "mc_fallback_skipped_count": self.mc_fallback_skipped_count,
            "ole_preview_deduped_count": self.ole_preview_deduped_count,
            "objects": [o.to_dict() for o in self.objects],
            "unsupported_objects": [u.to_dict() for u in self.unsupported_objects],
            "figure_text_links": list(self.figure_text_links),
            "logical_order_ids": list(self.logical_order_ids),
        }


@dataclass
class DeckSceneGraph:
    source_pptx: str
    slide_count: int
    cover_title: str
    cover_attribution: str
    cover_extraction_ok: bool
    supported_object_types: list[str]
    slides: list[SlideSceneGraph] = field(default_factory=list)
    total_objects: int = 0
    total_unsupported_objects: int = 0
    object_type_counts: dict[str, int] = field(default_factory=dict)
    total_mc_fallback_skipped: int = 0
    total_ole_preview_deduped: int = 0

    def media_and_formula_support_summary(self) -> dict[str, Any]:
        """Separately report native OMML equations, OLE embeds, standalone pictures, groups, and native a:tbl tables."""
        omml_slides: list[int] = []
        ole_slides: list[int] = []
        pic_slides: list[int] = []
        grp_slides: list[int] = []
        tbl_slides: list[int] = []
        unsup_ole = 0
        for s in self.slides:
            s_types = {o.obj_type for o in s.objects}
            if "equation_omml" in s_types:
                omml_slides.append(s.slide_num)
            if "equation_ole_mathtype" in s_types:
                ole_slides.append(s.slide_num)
            if "picture" in s_types:
                pic_slides.append(s.slide_num)
            if "group" in s_types:
                grp_slides.append(s.slide_num)
            if "table" in s_types:
                tbl_slides.append(s.slide_num)
            unsup_ole += sum(1 for u in s.unsupported_objects if "ole" in u.reason.lower())
        return {
            "native_office_equations_omml": {
                "count": int(self.object_type_counts.get("equation_omml", 0)),
                "slides": omml_slides,
                "supported": True,
                "reveal_modes": ["equation_step_reveal", "fade_in"],
            },
            "embedded_ole_objects": {
                "supported_mathtype_count": int(self.object_type_counts.get("equation_ole_mathtype", 0)),
                "supported_slides": ole_slides,
                "unsupported_ole_count": unsup_ole,
                "mc_fallback_skipped_count": self.total_mc_fallback_skipped,
                "ole_preview_deduped_count": self.total_ole_preview_deduped,
                "double_count_prevented": True,
                "supported_progIds": sorted(SUPPORTED_MATHTYPE_PROGIDS),
            },
            "standalone_pictures": {
                "count": int(self.object_type_counts.get("picture", 0)),
                "slides": pic_slides,
                "excludes_ole_previews": True,
                "supported": True,
            },
            "group_objects": {
                "count": int(self.object_type_counts.get("group", 0)),
                "slides": grp_slides,
                "cumulative_affine_supported": True,
            },
            "native_powerpoint_tables_a_tbl": {
                "count": int(self.object_type_counts.get("table", 0)),
                "slides": tbl_slides,
                "supported": True,
                "excludes_redrawn_tables_and_images": True,
            },
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_pptx": self.source_pptx,
            "slide_count": self.slide_count,
            "cover_title": self.cover_title,
            "cover_attribution": self.cover_attribution,
            "cover_extraction_ok": self.cover_extraction_ok,
            "supported_object_types": list(self.supported_object_types),
            "total_objects": self.total_objects,
            "total_unsupported_objects": self.total_unsupported_objects,
            "total_mc_fallback_skipped": self.total_mc_fallback_skipped,
            "total_ole_preview_deduped": self.total_ole_preview_deduped,
            "object_type_counts": dict(self.object_type_counts),
            "media_and_formula_support_summary": self.media_and_formula_support_summary(),
            "slides": [s.to_dict() for s in self.slides],
        }


def _parse_xfrm_emu(el: ET.Element) -> tuple[float, float, float, float] | None:
    """Read (x, y, cx, cy) in EMU from an element's direct xfrm (spPr/xfrm, grpSpPr/xfrm, or p:xfrm)."""
    xfrm = None
    for ch in el:
        lt = _local(ch.tag)
        if lt in ("spPr", "grpSpPr"):
            for sub in ch:
                if _local(sub.tag) == "xfrm":
                    xfrm = sub
                    break
        elif lt == "xfrm":
            xfrm = ch
        if xfrm is not None:
            break
    if xfrm is None:
        return None
    off = next((c for c in xfrm if _local(c.tag) == "off"), None)
    ext = next((c for c in xfrm if _local(c.tag) == "ext"), None)
    if off is None or ext is None:
        return None
    try:
        return (
            float(off.attrib.get("x", 0)),
            float(off.attrib.get("y", 0)),
            float(ext.attrib.get("cx", 0)),
            float(ext.attrib.get("cy", 0)),
        )
    except (TypeError, ValueError):
        return None


def _parse_grp_child_xfrm(grp_el: ET.Element) -> tuple[float, float, float, float, float, float, float, float] | None:
    """Return (off_x, off_y, ext_cx, ext_cy, ch_x, ch_y, ch_cx, ch_cy) for a group shape."""
    grp_pr = next((c for c in grp_el if _local(c.tag) == "grpSpPr"), None)
    if grp_pr is None:
        return None
    xfrm = next((c for c in grp_pr if _local(c.tag) == "xfrm"), None)
    if xfrm is None:
        return None
    off = next((c for c in xfrm if _local(c.tag) == "off"), None)
    ext = next((c for c in xfrm if _local(c.tag) == "ext"), None)
    ch_off = next((c for c in xfrm if _local(c.tag) == "chOff"), None)
    ch_ext = next((c for c in xfrm if _local(c.tag) == "chExt"), None)
    if off is None or ext is None:
        return None
    ox, oy = float(off.attrib.get("x", 0)), float(off.attrib.get("y", 0))
    ex, ey = float(ext.attrib.get("cx", 0)), float(ext.attrib.get("cy", 0))
    cx = float(ch_off.attrib.get("x", ox)) if ch_off is not None else ox
    cy = float(ch_off.attrib.get("y", oy)) if ch_off is not None else oy
    ccx = float(ch_ext.attrib.get("cx", ex)) if ch_ext is not None else ex
    ccy = float(ch_ext.attrib.get("cy", ey)) if ch_ext is not None else ey
    return ox, oy, ex, ey, cx, cy, max(1.0, ccx), max(1.0, ccy)


def _apply_affine(
    rect: tuple[float, float, float, float],
    affine: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """Map child (x, y, w, h) through cumulative affine (tx, ty, sx, sy)."""
    x, y, w, h = rect
    tx, ty, sx, sy = affine
    return (tx + x * sx, ty + y * sy, w * sx, h * sy)


def _compose_group_affine(
    parent_affine: tuple[float, float, float, float],
    grp_vals: tuple[float, float, float, float, float, float, float, float],
) -> tuple[float, float, float, float]:
    """Compose parent affine (tx, ty, sx, sy) with group's (off, ext, chOff, chExt)."""
    ox, oy, ex, ey, cx, cy, ccx, ccy = grp_vals
    ptx, pty, psx, psy = parent_affine
    gsx = ex / max(1.0, ccx)
    gsy = ey / max(1.0, ccy)
    # Child local u -> group parent space: ox + (u - cx) * gsx -> root space: ptx + psx * (ox + (u - cx) * gsx)
    new_sx = psx * gsx
    new_sy = psy * gsy
    new_tx = ptx + psx * (ox - cx * gsx)
    new_ty = pty + psy * (oy - cy * gsy)
    return (new_tx, new_ty, new_sx, new_sy)


def _extract_srgb(el: ET.Element | None) -> str:
    if el is None:
        return ""
    for node in el.iter():
        if _local(node.tag) == "srgbClr" and node.attrib.get("val"):
            return "#" + node.attrib["val"].upper()
    return ""


def _extract_omml_text(node: ET.Element) -> str:
    """Convert OOXML math (m:oMath / m:oMathPara) into clean human-readable math expression."""
    parts: list[str] = []

    def _walk(el: ET.Element) -> None:
        lt = _local(el.tag)
        if lt == "t" and el.text:
            parts.append(el.text)
            return
        if lt == "f":  # fraction: num / den
            num = next((c for c in el if _local(c.tag) == "num"), None)
            den = next((c for c in el if _local(c.tag) == "den"), None)
            parts.append("(")
            if num is not None:
                _walk(num)
            parts.append(")/(")
            if den is not None:
                _walk(den)
            parts.append(")")
            return
        if lt == "sSub":
            e = next((c for c in el if _local(c.tag) == "e"), None)
            sub = next((c for c in el if _local(c.tag) == "sub"), None)
            if e is not None:
                _walk(e)
            parts.append("_")
            if sub is not None:
                _walk(sub)
            return
        if lt == "sSup":
            e = next((c for c in el if _local(c.tag) == "e"), None)
            sup = next((c for c in el if _local(c.tag) == "sup"), None)
            if e is not None:
                _walk(e)
            parts.append("^")
            if sup is not None:
                _walk(sup)
            return
        if lt == "rad":
            e = next((c for c in el if _local(c.tag) == "e"), None)
            parts.append("√(")
            if e is not None:
                _walk(e)
            parts.append(")")
            return
        for ch in el:
            _walk(ch)

    _walk(node)
    return _decode_symbol_pua("".join(parts)).strip()


def _extract_paragraphs_and_omml(sp_el: ET.Element) -> tuple[list[ParagraphBlock], list[str], str, float | None]:
    """Extract paragraph list, OMML equation strings, dominant font family, and font size (pt) from a shape."""
    tx_body = next((c for c in sp_el if _local(c.tag) == "txBody"), None)
    if tx_body is None:
        return [], [], "", None

    paras: list[ParagraphBlock] = []
    omml_eqs: list[str] = []
    fonts_seen: list[str] = []
    sizes_seen: list[float] = []

    for p_el in tx_body:
        if _local(p_el.tag) != "p":
            continue
        p_pr = next((c for c in p_el if _local(c.tag) == "pPr"), None)
        lvl = int(p_pr.attrib.get("lvl", 0)) if (p_pr is not None and str(p_pr.attrib.get("lvl", "")).isdigit()) else 0
        algn = str(p_pr.attrib.get("algn", "l")) if p_pr is not None else "l"
        has_bu = False
        if p_pr is not None:
            for bc in p_pr:
                if _local(bc.tag) in ("buChar", "buAutoNum"):
                    has_bu = True
                elif _local(bc.tag) == "buNone":
                    has_bu = False

        runs: list[TextRunStyle] = []
        p_parts: list[str] = []
        for ch in p_el:
            lt = _local(ch.tag)
            if lt == "r":
                r_pr = next((c for c in ch if _local(c.tag) == "rPr"), None)
                t_el = next((c for c in ch if _local(c.tag) == "t"), None)
                txt = _decode_symbol_pua(t_el.text or "") if t_el is not None else ""
                if not txt:
                    continue
                ff = ""
                sz_pt: float | None = None
                bold = False
                italic = False
                col = ""
                if r_pr is not None:
                    if r_pr.attrib.get("sz") and str(r_pr.attrib["sz"]).isdigit():
                        sz_pt = round(int(r_pr.attrib["sz"]) / 100.0, 1)
                        sizes_seen.append(sz_pt)
                    bold = r_pr.attrib.get("b") in ("1", "true")
                    italic = r_pr.attrib.get("i") in ("1", "true")
                    for sub in r_pr:
                        slt = _local(sub.tag)
                        if slt in ("ea", "latin", "cs") and sub.attrib.get("typeface"):
                            if not ff:
                                ff = sub.attrib["typeface"]
                        elif slt == "solidFill":
                            col = _extract_srgb(sub)
                    if ff:
                        fonts_seen.append(ff)
                runs.append(TextRunStyle(text=txt, font_family=ff, font_size_pt=sz_pt, bold=bold, italic=italic, color_hex=col))
                p_parts.append(txt)
            elif lt == "fld":
                t_el = next((c for c in ch if _local(c.tag) == "t"), None)
                if t_el is not None and t_el.text:
                    txt = _decode_symbol_pua(t_el.text)
                    runs.append(TextRunStyle(text=txt))
                    p_parts.append(txt)
            elif lt == "br":
                p_parts.append("\n")
            elif lt == "AlternateContent":
                # Prefer mc:Choice if it contains OMML math, else fallback
                choice = next((c for c in ch if _local(c.tag) == "Choice"), None)
                math_el = None
                if choice is not None:
                    math_el = next((x for x in choice.iter() if _local(x.tag) in ("oMathPara", "oMath")), None)
                if math_el is not None:
                    eq_txt = _extract_omml_text(math_el)
                    if eq_txt:
                        omml_eqs.append(eq_txt)
                        p_parts.append(eq_txt)
                        runs.append(TextRunStyle(text=eq_txt))
                else:
                    fb = next((c for c in ch if _local(c.tag) == "Fallback"), None)
                    if fb is not None:
                        fb_txt = _decode_symbol_pua("".join(t.text or "" for t in fb.iter() if _local(t.tag) == "t")).strip()
                        if fb_txt:
                            p_parts.append(fb_txt)
                            runs.append(TextRunStyle(text=fb_txt))
            elif lt in ("oMath", "oMathPara", "m"):
                eq_txt = _extract_omml_text(ch)
                if eq_txt:
                    omml_eqs.append(eq_txt)
                    p_parts.append(eq_txt)
                    runs.append(TextRunStyle(text=eq_txt))

        full_p = "".join(p_parts).strip()
        if full_p:
            paras.append(ParagraphBlock(text=full_p, level=lvl, align=algn, has_bullet=has_bu, runs=runs))

    dom_font = fonts_seen[0] if fonts_seen else ""
    dom_sz = max(sizes_seen) if sizes_seen else None
    return paras, omml_eqs, dom_font, dom_sz


def _split_equation_steps(eq_text: str) -> list[str]:
    """Split multi-step chained equalities (e.g. 'v = Δx/Δt = 8 - 8t - 4Δt') into progressive reveal stages."""
    s = str(eq_text or "").strip()
    if not s:
        return []
    if s.count("=") >= 2:
        parts = [p.strip() for p in s.split("=") if p.strip()]
        if len(parts) >= 3:
            steps = [f"{parts[0]} = {parts[1]}"]
            acc = steps[0]
            for extra in parts[2:]:
                acc = f"{acc} = {extra}"
                steps.append(acc)
            return steps
    return [s]


def _classify_reveal_mode(obj_type: str, text: str, paragraphs: list[ParagraphBlock], eq_steps: list[str], is_hf: bool) -> str:
    if is_hf:
        return "chrome_static"
    if obj_type == "table":
        return "row_reveal"
    if obj_type in ("equation_omml", "equation_ole_mathtype"):
        return "equation_step_reveal" if len(eq_steps) >= 2 else "fade_in"
    if obj_type == "group":
        return "group_logical_reveal"
    if obj_type in ("picture", "connector"):
        return "fade_in"
    clean = re.sub(r"\s+", "", text)
    if len(paragraphs) <= 1 and 1 <= len(clean) <= 16:
        return "char_reveal"
    return "line_reveal"


def _read_slide_rels(zf: zipfile.ZipFile, slide_xml_path: str) -> dict[str, str]:
    """Return {rId: normalized_zip_path} for a slide XML."""
    p = Path(slide_xml_path)
    rels_path = f"{p.parent.as_posix()}/_rels/{p.name}.rels"
    if rels_path not in zf.namelist():
        return {}
    out: dict[str, str] = {}
    root = ET.fromstring(zf.read(rels_path))
    for rel in root:
        if _local(rel.tag) != "Relationship":
            continue
        rid = rel.attrib.get("Id", "")
        tgt = rel.attrib.get("Target", "")
        if not rid or not tgt:
            continue
        if tgt.startswith("http://") or tgt.startswith("https://"):
            out[rid] = tgt
        else:
            # Resolve relative '../media/image1.png' against ppt/slides/
            resolved = Path(p.parent.as_posix(), tgt)
            parts: list[str] = []
            for part in resolved.parts:
                if part == "..":
                    if parts:
                        parts.pop()
                elif part not in (".", "/"):
                    parts.append(part)
            out[rid] = "/".join(parts)
    return out


def extract_cover_title_and_attribution(slide1: SlideSceneGraph) -> tuple[str, str, bool]:
    """Order-invariant cover title & attribution parser modeled on layout geometry & placeholders.

    Never relies on XML shape list ordering; returns ``(title, attribution, ok)``.
    """
    candidates: list[tuple[float, str, list[str]]] = []
    footer_lines: list[str] = []
    for obj in slide1.objects:
        if obj.placeholder_type in ("dt", "sldNum", "ftr", "hdr"):
            continue
        lines = [
            p.text.strip()
            for p in obj.paragraphs
            if p.text.strip() and "@" not in p.text and not re.fullmatch(r"\d+[\d./\-]*", p.text.strip())
        ]
        if not lines and obj.text.strip():
            raw_l = obj.text.strip()
            if "@" not in raw_l and not re.fullmatch(r"\d+[\d./\-]*", raw_l):
                lines = [raw_l]
        if not lines:
            continue
        if obj.is_header_footer:
            footer_lines.extend(lines)
            continue
        candidates.append((float(obj.bbox_norm[1]), obj.placeholder_type, lines))

    if not candidates:
        return "", "", False

    # Sort deterministically by explicit title placeholder first, then top-to-bottom Y position
    candidates.sort(key=lambda item: (item[1] not in ("ctrTitle", "title"), round(item[0], 4), item[2][0]))
    title = re.sub(r"\s+", " ", " ".join(candidates[0][2])).strip()
    rest_lines = [ln for _, _, lns in candidates[1:] for ln in lns] + footer_lines

    # Attribution priority: explicit 课程组 -> explicit 讲师/主讲/教授 -> clean 2-4 char CJK person name -> institution line
    dept = [re.split(r"[·|｜/]", ln)[0].strip() for ln in rest_lines if "课程组" in ln]
    labeled_author: list[str] = []
    for ln in rest_lines:
        m = re.search(r"(?:主讲人|主讲教师|授课教师|讲师|教师|作者)[：:\s]*([\u4e00-\u9fff]{2,6})", ln)
        if m and not re.search(r"课程|内容|目录|目标|介绍", m.group(1)):
            labeled_author.append(m.group(1))
    person = [
        ln
        for ln in rest_lines
        if re.fullmatch(r"[\u4e00-\u9fff]{2,4}", ln) and not re.search(r"学院|学校|大学|系$|课程|基础|物理|力学|数学|算法", ln)
    ]
    inst = [
        ln
        for ln in rest_lines
        if re.search(r"(?:大学|学院|研究院|教研室|系)$", ln) or ("大学" in ln and len(ln) <= 24)
    ]
    attr_pool = dept + labeled_author + person + inst
    if attr_pool:
        return title, attr_pool[0], True
    return title, "", bool(title)


def _compute_figure_text_links(objects: list[SceneObject]) -> list[dict[str, Any]]:
    """Link pictures, equations, and groups to their nearest descriptive textboxes or explicit connectors."""
    links: list[dict[str, Any]] = []
    by_xml = {o.xml_id: o for o in objects if o.xml_id}

    # 1. Explicit connector links (p:cxnSp stCxn -> endCxn)
    for o in objects:
        if o.obj_type == "connector" and o.connector_from_xml_id and o.connector_to_xml_id:
            src = by_xml.get(o.connector_from_xml_id)
            dst = by_xml.get(o.connector_to_xml_id)
            if src is not None and dst is not None:
                links.append(
                    {
                        "relation": "connector_edge",
                        "source_id": src.object_id,
                        "target_id": dst.object_id,
                        "via_connector_id": o.object_id,
                    }
                )

    # 2. Spatial caption/label links between visual figures/equations and textboxes
    visuals = [o for o in objects if o.obj_type in ("picture", "equation_ole_mathtype", "equation_omml", "group") and not o.is_header_footer]
    texts = [o for o in objects if o.obj_type in ("textbox", "shape") and o.text.strip() and not o.is_header_footer]
    for v in visuals:
        vx, vy, vw, vh = v.bbox_norm
        vcx, vcy = vx + vw * 0.5, vy + vh * 0.5
        best_t: SceneObject | None = None
        best_dist = 0.42
        for t in texts:
            if t.parent_group_id and t.parent_group_id == v.object_id:
                links.append({"relation": "group_member_label", "figure_id": v.object_id, "text_id": t.object_id, "distance": 0.0})
                continue
            tx, ty, tw, th = t.bbox_norm
            tcx, tcy = tx + tw * 0.5, ty + th * 0.5
            dist = math.hypot(vcx - tcx, vcy - tcy)
            if dist < best_dist:
                best_dist = dist
                best_t = t
        if best_t is not None:
            links.append(
                {
                    "relation": "spatial_figure_text",
                    "figure_id": v.object_id,
                    "text_id": best_t.object_id,
                    "distance": round(best_dist, 4),
                }
            )
    return links


def parse_pptx_scene_graph(
    pptx_path: Path | str,
    *,
    media_out_dir: Path | str | None = None,
) -> DeckSceneGraph:
    """Parse an entire PPTX deck into an explicit, order-faithful, fail-fast DeckSceneGraph."""
    pp = Path(pptx_path)
    out_media = Path(media_out_dir) if media_out_dir else None
    if out_media is not None:
        out_media.mkdir(parents=True, exist_ok=True)

    slides_out: list[SlideSceneGraph] = []
    type_counts: dict[str, int] = {}

    with zipfile.ZipFile(pp, "r") as zf:
        pres = ET.fromstring(zf.read("ppt/presentation.xml"))
        pres_rels = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
        rid_to_tgt = {r.attrib["Id"]: r.attrib["Target"] for r in pres_rels if _local(r.tag) == "Relationship"}

        sld_sz = next((el for el in pres.iter() if _local(el.tag) == "sldSz"), None)
        sw = int(sld_sz.attrib.get("cx", 12192000)) if sld_sz is not None else 12192000
        sh = int(sld_sz.attrib.get("cy", 6858000)) if sld_sz is not None else 6858000

        sld_ids = [el.attrib.get(f"{_REL_NS}id", "") for el in pres.iter() if _local(el.tag) == "sldId"]

        for s_idx, rid in enumerate(sld_ids, start=1):
            tgt = rid_to_tgt.get(rid, "").lstrip("/")
            if not tgt:
                continue
            if not tgt.startswith("ppt/"):
                tgt = "ppt/" + tgt
            if tgt not in zf.namelist():
                continue
            root = ET.fromstring(zf.read(tgt))
            s_rels = _read_slide_rels(zf, tgt)

            bg_el = next((el for el in root.iter() if _local(el.tag) == "bg"), None)
            bg_hex = _extract_srgb(bg_el)

            sp_tree = next((el for el in root.iter() if _local(el.tag) == "spTree"), None)
            objs: list[SceneObject] = []
            unsup: list[UnsupportedPptxObject] = []
            z_counter = [0]
            mc_fb_skipped = [0]
            ole_prev_deduped = [0]

            def _norm_rect(rect: tuple[float, float, float, float]) -> list[float]:
                x, y, w, h = rect
                return [
                    round(max(0.0, min(1.0, x / max(1.0, float(sw)))), 4),
                    round(max(0.0, min(1.0, y / max(1.0, float(sh)))), 4),
                    round(max(0.0, min(1.0, w / max(1.0, float(sw)))), 4),
                    round(max(0.0, min(1.0, h / max(1.0, float(sh)))), 4),
                ]

            def _extract_media(embed_rid: str, slide_n: int, obj_id: str) -> tuple[str, str]:
                rel_p = s_rels.get(embed_rid, "")
                if not rel_p or rel_p not in zf.namelist():
                    return rel_p, ""
                if out_media is None:
                    return rel_p, ""
                ext = Path(rel_p).suffix.lower() or ".bin"
                dest = out_media / f"s{slide_n:02d}_{obj_id}{ext}"
                if not dest.is_file():
                    dest.write_bytes(zf.read(rel_p))
                return rel_p, str(dest)

            def _nv_info(el: ET.Element) -> tuple[str, str, str]:
                xml_id, name, ph_type = "", "", ""
                for c in el:
                    clt = _local(c.tag)
                    if clt.startswith("nv"):
                        for sub in c.iter():
                            slt = _local(sub.tag)
                            if slt == "cNvPr":
                                xml_id = sub.attrib.get("id", "")
                                name = sub.attrib.get("name", "")
                            elif slt == "ph":
                                ph_type = sub.attrib.get("type", "") or "body"
                        break
                return xml_id, name, ph_type

            def _visit_node(
                node: ET.Element,
                affine: tuple[float, float, float, float],
                parent_gid: str | None,
                fallback_preview_el: ET.Element | None = None,
            ) -> str | None:
                lt = _local(node.tag)
                if lt in ("nvGrpSpPr", "grpSpPr", "extLst"):
                    return None
                if lt == "AlternateContent":
                    # Strictly traverse mc:Choice when present and skip mc:Fallback so compatibility
                    # duplicates (especially OLE preview pictures) are NEVER double-counted or double-rendered.
                    choice = next((c for c in node if _local(c.tag) == "Choice"), None)
                    fb = next((c for c in node if _local(c.tag) == "Fallback"), None)
                    if choice is not None and len(list(choice)) > 0:
                        if fb is not None and len(list(fb)) > 0:
                            mc_fb_skipped[0] += 1
                        last_id = None
                        for ch_el in choice:
                            last_id = _visit_node(ch_el, affine, parent_gid, fallback_preview_el=fb)
                        return last_id
                    if fb is not None:
                        last_id = None
                        for ch_el in fb:
                            last_id = _visit_node(ch_el, affine, parent_gid)
                        return last_id
                    return None

                z_counter[0] += 1
                z_ord = z_counter[0]
                xml_id, name, ph_type = _nv_info(node)
                oid = f"s{s_idx:02d}_z{z_ord:03d}_id{xml_id or z_ord}"

                if lt == "sp":
                    raw_r = _parse_xfrm_emu(node)
                    # Some placeholder shapes inherit xfrm from slideLayout; still record clean fallback bbox if missing
                    abs_r = _apply_affine(raw_r, affine) if raw_r is not None else (0.0, 0.0, 0.0, 0.0)
                    bbox = _norm_rect(abs_r) if raw_r is not None else [0.06, 0.06 if ph_type in ("title", "ctrTitle") else 0.20, 0.88, 0.14 if ph_type in ("title", "ctrTitle") else 0.65]
                    paras, omml_eqs, dom_font, dom_sz = _extract_paragraphs_and_omml(node)
                    full_txt = "\n".join(p.text for p in paras).strip()

                    sp_pr = next((c for c in node if _local(c.tag) == "spPr"), None)
                    prst = ""
                    fill_hex = ""
                    stroke_hex = ""
                    has_cust_geom = False
                    if sp_pr is not None:
                        for sub in sp_pr:
                            slt = _local(sub.tag)
                            if slt == "prstGeom":
                                prst = sub.attrib.get("prst", "")
                            elif slt == "custGeom":
                                has_cust_geom = True
                            elif slt == "solidFill":
                                fill_hex = _extract_srgb(sub)
                            elif slt == "ln":
                                stroke_hex = _extract_srgb(sub)

                    # Detect unsupported embedded audio/video attached inside shape nvPr
                    has_media_av = any(_local(x.tag) in ("videoFile", "audioFile", "wavAudioFile") for x in node.iter())
                    if has_media_av:
                        unsup.append(UnsupportedPptxObject(oid, xml_id, name, lt, "embedded_audio_or_video_not_supported_in_phase2", bbox))
                        return None

                    is_hf = (ph_type in ("dt", "sldNum", "ftr", "hdr")) or (
                        bool(full_txt)
                        and (bbox[1] <= 0.055 or bbox[1] >= 0.925)
                        and bbox[3] <= 0.08
                        and len(full_txt) <= 32
                    )
                    if is_hf:
                        otype = "header_footer"
                    elif omml_eqs:
                        otype = "equation_omml"
                    elif full_txt:
                        otype = "textbox" if (prst in ("", "rect") and not fill_hex and not stroke_hex) else "shape"
                    else:
                        if has_cust_geom and not fill_hex and not stroke_hex:
                            return None
                        otype = "shape"

                    eq_steps = _split_equation_steps(omml_eqs[0]) if omml_eqs else []
                    rev_mode = _classify_reveal_mode(otype, full_txt, paras, eq_steps, is_hf)
                    so = SceneObject(
                        object_id=oid,
                        xml_id=xml_id,
                        name=name,
                        obj_type=otype,
                        z_order=z_ord,
                        bbox_norm=bbox,
                        parent_group_id=parent_gid,
                        placeholder_type=ph_type,
                        is_header_footer=is_hf,
                        text=full_txt,
                        paragraphs=paras,
                        font_family=dom_font,
                        font_size_pt=dom_sz,
                        fill_hex=fill_hex,
                        stroke_hex=stroke_hex,
                        shape_preset=prst,
                        equation_steps=eq_steps,
                        reveal_mode=rev_mode,
                        style_meta={"has_cust_geom": has_cust_geom, "omml_count": len(omml_eqs)},
                    )
                    objs.append(so)
                    type_counts[otype] = type_counts.get(otype, 0) + 1
                    return oid

                if lt == "pic":
                    raw_r = _parse_xfrm_emu(node)
                    abs_r = _apply_affine(raw_r, affine) if raw_r is not None else (0.0, 0.0, 0.0, 0.0)
                    bbox = _norm_rect(abs_r)
                    blip = next((x for x in node.iter() if _local(x.tag) == "blip"), None)
                    embed_id = blip.attrib.get(f"{_REL_NS}embed", "") if blip is not None else ""
                    rel_p, ext_p = _extract_media(embed_id, s_idx, oid)
                    so = SceneObject(
                        object_id=oid,
                        xml_id=xml_id,
                        name=name,
                        obj_type="picture",
                        z_order=z_ord,
                        bbox_norm=bbox,
                        parent_group_id=parent_gid,
                        media_rel_path=rel_p,
                        extracted_media_path=ext_p,
                        reveal_mode="fade_in",
                    )
                    objs.append(so)
                    type_counts["picture"] = type_counts.get("picture", 0) + 1
                    return oid

                if lt == "cxnSp":
                    raw_r = _parse_xfrm_emu(node)
                    abs_r = _apply_affine(raw_r, affine) if raw_r is not None else (0.0, 0.0, 0.0, 0.0)
                    bbox = _norm_rect(abs_r)
                    st_id, end_id = "", ""
                    for x in node.iter():
                        xlt = _local(x.tag)
                        if xlt == "stCxn":
                            st_id = x.attrib.get("id", "")
                        elif xlt == "endCxn":
                            end_id = x.attrib.get("id", "")
                    sp_pr = next((c for c in node if _local(c.tag) == "spPr"), None)
                    stroke_hex = _extract_srgb(sp_pr)
                    so = SceneObject(
                        object_id=oid,
                        xml_id=xml_id,
                        name=name,
                        obj_type="connector",
                        z_order=z_ord,
                        bbox_norm=bbox,
                        parent_group_id=parent_gid,
                        stroke_hex=stroke_hex,
                        connector_from_xml_id=st_id,
                        connector_to_xml_id=end_id,
                        reveal_mode="fade_in",
                    )
                    objs.append(so)
                    type_counts["connector"] = type_counts.get("connector", 0) + 1
                    return oid

                if lt == "grpSp":
                    grp_vals = _parse_grp_child_xfrm(node)
                    if grp_vals is not None:
                        ox, oy, ex, ey = grp_vals[:4]
                        abs_r = _apply_affine((ox, oy, ex, ey), affine)
                        bbox = _norm_rect(abs_r)
                        child_affine = _compose_group_affine(affine, grp_vals)
                    else:
                        bbox = [0.0, 0.0, 1.0, 1.0]
                        child_affine = affine
                    grp_obj = SceneObject(
                        object_id=oid,
                        xml_id=xml_id,
                        name=name,
                        obj_type="group",
                        z_order=z_ord,
                        bbox_norm=bbox,
                        parent_group_id=parent_gid,
                        reveal_mode="group_logical_reveal",
                    )
                    objs.append(grp_obj)
                    type_counts["group"] = type_counts.get("group", 0) + 1
                    for ch_el in node:
                        cid = _visit_node(ch_el, child_affine, oid)
                        if cid:
                            grp_obj.group_child_ids.append(cid)
                    return oid

                if lt == "graphicFrame":
                    raw_r = _parse_xfrm_emu(node)
                    abs_r = _apply_affine(raw_r, affine) if raw_r is not None else (0.0, 0.0, 0.0, 0.0)
                    bbox = _norm_rect(abs_r)
                    gdata = next((x for x in node.iter() if _local(x.tag) == "graphicData"), None)
                    uri = gdata.attrib.get("uri", "") if gdata is not None else ""
                    uri_short = uri.split("/")[-1] if uri else ""

                    # 1. Native PPTX Table (a:tbl)
                    tbl_el = next((x for x in node.iter() if _local(x.tag) == "tbl"), None)
                    if tbl_el is not None or uri_short == "table":
                        t_rows: list[list[str]] = []
                        if tbl_el is not None:
                            for tr in tbl_el:
                                if _local(tr.tag) != "tr":
                                    continue
                                row_cells: list[str] = []
                                for tc in tr:
                                    if _local(tc.tag) != "tc":
                                        continue
                                    cell_txt = _decode_symbol_pua("".join(t.text or "" for t in tc.iter() if _local(t.tag) == "t")).strip()
                                    row_cells.append(cell_txt)
                                if row_cells:
                                    t_rows.append(row_cells)
                        flat_txt = " | ".join(" ".join(r) for r in t_rows)
                        so = SceneObject(
                            object_id=oid,
                            xml_id=xml_id,
                            name=name,
                            obj_type="table",
                            z_order=z_ord,
                            bbox_norm=bbox,
                            parent_group_id=parent_gid,
                            text=flat_txt,
                            table_rows=t_rows,
                            reveal_mode="row_reveal",
                        )
                        objs.append(so)
                        type_counts["table"] = type_counts.get("table", 0) + 1
                        return oid

                    # 2. MathType / Equation Editor OLE equation with preview image (Equation.3 / Equation.DSMT4)
                    ole_els = [x for x in node.iter() if _local(x.tag) == "oleObj"]
                    if ole_els:
                        prog_ids = {o.attrib.get("progId", "") for o in ole_els if o.attrib.get("progId")}
                        # Count embedded/fallback preview pics bound to this single OLE object so they are never double-counted
                        embedded_pics = [x for x in node.iter() if _local(x.tag) == "pic"]
                        fb_pics = [x for x in fallback_preview_el.iter() if _local(x.tag) == "pic"] if fallback_preview_el is not None else []
                        if embedded_pics or fb_pics:
                            ole_prev_deduped[0] += 1
                        if prog_ids and prog_ids <= SUPPORTED_MATHTYPE_PROGIDS:
                            blip = next((x for x in node.iter() if _local(x.tag) == "blip"), None)
                            if blip is None and fallback_preview_el is not None:
                                blip = next((x for x in fallback_preview_el.iter() if _local(x.tag) == "blip"), None)
                            embed_id = blip.attrib.get(f"{_REL_NS}embed", "") if blip is not None else ""
                            rel_p, ext_p = _extract_media(embed_id, s_idx, oid)
                            so = SceneObject(
                                object_id=oid,
                                xml_id=xml_id,
                                name=name or sorted(prog_ids)[0],
                                obj_type="equation_ole_mathtype",
                                z_order=z_ord,
                                bbox_norm=bbox,
                                parent_group_id=parent_gid,
                                media_rel_path=rel_p,
                                extracted_media_path=ext_p,
                                reveal_mode="fade_in",
                                style_meta={
                                    "progIds": sorted(prog_ids),
                                    "preview_deduped": bool(embedded_pics or fb_pics),
                                },
                            )
                            objs.append(so)
                            type_counts["equation_ole_mathtype"] = type_counts.get("equation_ole_mathtype", 0) + 1
                            return oid
                        unsup.append(
                            UnsupportedPptxObject(
                                object_id=oid,
                                xml_id=xml_id,
                                name=name,
                                xml_tag=lt,
                                reason=f"unsupported_ole_progId:{','.join(sorted(prog_ids)) or 'unknown'}",
                                bbox_norm=bbox,
                            )
                        )
                        return None

                    # 3. Any other graphicFrame (SmartArt diagram, Chart, unknown) -> EXPLICIT FAIL-STOP!
                    unsup.append(
                        UnsupportedPptxObject(
                            object_id=oid,
                            xml_id=xml_id,
                            name=name,
                            xml_tag=lt,
                            reason=f"unsupported_graphicFrame_uri:{uri_short or 'unknown'}",
                            bbox_norm=bbox,
                        )
                    )
                    return None

                # Unknown XML element in spTree -> explicit unsupported record (never silently dropped!)
                unsup.append(
                    UnsupportedPptxObject(
                        object_id=oid,
                        xml_id=xml_id,
                        name=name,
                        xml_tag=lt,
                        reason=f"unsupported_sptree_element:{lt}",
                    )
                )
                return None

            if sp_tree is not None:
                for child in list(sp_tree):
                    _visit_node(child, (0.0, 0.0, 1.0, 1.0), None)

            # Determine logical reading/reveal order for top-level content objects (excluding header/footer & group children)
            top_content = [
                o for o in objs
                if (not o.is_header_footer)
                and (o.parent_group_id is None)
                and (o.bbox_norm[2] > 0.005 or o.bbox_norm[3] > 0.005 or bool(o.text))
            ]
            # Title first, then top-to-bottom bands (quantized 8% vertical rows), left-to-right inside band
            top_content.sort(
                key=lambda o: (
                    0 if o.placeholder_type in ("title", "ctrTitle") else 1,
                    int(round(o.bbox_norm[1] / 0.08)),
                    round(o.bbox_norm[0], 3),
                    o.z_order,
                )
            )
            title_obj = next((o for o in top_content if o.text.strip()), None)
            links = _compute_figure_text_links(objs)

            slides_out.append(
                SlideSceneGraph(
                    slide_num=s_idx,
                    slide_xml_path=tgt,
                    slide_w_emu=sw,
                    slide_h_emu=sh,
                    bg_hex=bg_hex,
                    title_text=(title_obj.text.splitlines()[0][:64] if title_obj else f"第 {s_idx} 页"),
                    objects=objs,
                    unsupported_objects=unsup,
                    figure_text_links=links,
                    logical_order_ids=[o.object_id for o in top_content],
                    progressive_supported=(len(unsup) == 0),
                    mc_fallback_skipped_count=mc_fb_skipped[0],
                    ole_preview_deduped_count=ole_prev_deduped[0],
                )
            )

    cover_title, cover_attr, cover_ok = ("", "", False)
    if slides_out:
        cover_title, cover_attr, cover_ok = extract_cover_title_and_attribution(slides_out[0])

    return DeckSceneGraph(
        source_pptx=str(pp),
        slide_count=len(slides_out),
        cover_title=cover_title,
        cover_attribution=cover_attr,
        cover_extraction_ok=cover_ok,
        supported_object_types=list(SUPPORTED_PPTX_OBJECT_TYPES),
        slides=slides_out,
        total_objects=sum(len(s.objects) for s in slides_out),
        total_unsupported_objects=sum(len(s.unsupported_objects) for s in slides_out),
        object_type_counts=type_counts,
        total_mc_fallback_skipped=sum(s.mc_fallback_skipped_count for s in slides_out),
        total_ole_preview_deduped=sum(s.ole_preview_deduped_count for s in slides_out),
    )


def align_beats_to_scene_objects(
    slide_graph: SlideSceneGraph,
    beat_timings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Align narration beats to progressive slide object reveal windows.

    Guarantees:
    - Header/footer chrome stays visible from t=0.
    - Title appears cleanly at beat 0 start.
    - Remaining objects map to narration beats by lexical/formula overlap + reading order.
    - Cumulative reveal: once an object is revealed, it stays visible until slide end.
    - Anti-spoiler: later-beat objects stay strictly hidden until their assigned beat starts.
    """
    if not slide_graph.progressive_supported:
        raise ValueError(
            f"Slide {slide_graph.slide_num} contains {len(slide_graph.unsupported_objects)} unsupported PPTX objects: "
            + ", ".join(f"{u.object_id}({u.reason})" for u in slide_graph.unsupported_objects)
        )

    by_id = {o.object_id: o for o in slide_graph.objects}
    raw_ordered = [by_id[oid] for oid in slide_graph.logical_order_ids if oid in by_id]

    def _is_decorative_edge_chrome(o: SceneObject) -> bool:
        if o.obj_type != "shape" or o.text.strip() or o.group_child_ids:
            return False
        bx, by, bw, bh = o.bbox_norm
        # Thin decorative top/bottom banner bar or full-width hairline divider stays static in backdrop from t=0
        if bh <= 0.06 and (by <= 0.08 or (by + bh) >= 0.90):
            return True
        if bw >= 0.85 and bh <= 0.025:
            return True
        return False

    ordered_objs = [o for o in raw_ordered if not _is_decorative_edge_chrome(o)]
    if not ordered_objs:
        ordered_objs = raw_ordered
    if not ordered_objs:
        return []
    if not beat_timings:
        beat_timings = [{"beat_id": "b1", "start_s": 0.0, "end_s": 4.0, "subtitle_text": ""}]

    n_beats = len(beat_timings)
    # Build token sets per beat for lexical alignment
    def _toks(s: str) -> set[str]:
        return set(re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]{2}", str(s or "").lower()))

    beat_toks = [_toks(b.get("subtitle_text", "")) for b in beat_timings]

    # Separate actual text title object (never an empty decorative shape!) from body/visual objects
    title_obj = next(
        (
            o
            for o in ordered_objs
            if o.text.strip() and (o.placeholder_type in ("title", "ctrTitle") or o.bbox_norm[1] < 0.22)
        ),
        None,
    )
    body_objs = [o for o in ordered_objs if o is not title_obj]

    # Assign each body object monotonically across beats so presentation order is respected without leaking later conclusions early
    assignments: dict[int, list[SceneObject]] = {i: [] for i in range(n_beats)}
    if title_obj is not None:
        assignments[0].append(title_obj)

    min_beat_idx = 0
    for idx_o, obj in enumerate(body_objs):
        # Gather text from object + any group children
        obj_txt = obj.text
        if obj.obj_type == "group" and obj.group_child_ids:
            obj_txt += " " + " ".join(by_id[cid].text for cid in obj.group_child_ids if cid in by_id)
        otoks = _toks(obj_txt)
        # Default proportional beat position (monotonic progression across the slide)
        prop_idx = min(n_beats - 1, int(idx_o * n_beats / max(1, len(body_objs))))
        best_b = max(min_beat_idx, prop_idx)
        if otoks:
            best_score = -1.0
            for bi in range(min_beat_idx, n_beats):
                overlap = len(otoks & beat_toks[bi])
                # Slight proximity bonus to proportional reading position so ties preserve order
                score = float(overlap) - 0.15 * abs(bi - prop_idx)
                if score > best_score and overlap > 0:
                    best_score = score
                    best_b = bi
        assignments[best_b].append(obj)
        min_beat_idx = min(best_b, n_beats - 1)

    # Rebalance when beat 0 holds only the title while beat 1 holds body content (prevents leaving the screen blank during beat 0!)
    if n_beats >= 2 and len(assignments[0]) <= 1 and len(assignments[1]) >= 1:
        b0_dur = max(0.4, float(beat_timings[0].get("end_s", 2.5)) - float(beat_timings[0].get("start_s", 0.0)))
        if len(assignments[1]) >= 6 and b0_dur >= 2.6:
            move_n = max(2, len(assignments[1]) // 3)
            moved = assignments[1][:move_n]
            assignments[0].extend(moved)
            assignments[1] = assignments[1][move_n:]
        elif len(body_objs) == 1 and len(assignments[1]) == 1 and b0_dur >= 2.5:
            # Single multi-line body textbox covers the whole slide: reveal it progressively across beat 0..end instead of hiding it for 6s
            assignments[0].append(assignments[1].pop(0))

    def _obj_time_weight(o: SceneObject) -> float:
        if o.obj_type == "table" or o.reveal_mode == "row_reveal":
            return max(3.6, 1.5 * float(max(2, len(o.table_rows))))
        if o.obj_type == "group":
            return 1.8
        if o.obj_type in ("equation", "ole_equation"):
            return 1.3
        if len(o.text.strip()) <= 6:
            return 0.45
        return 1.0

    slide_final_b_end = float(beat_timings[-1].get("end_s", 4.0))
    slide_final_eff_end = slide_final_b_end - min(0.75, 0.12 * max(0.0, slide_final_b_end))
    single_multiline_body = (
        len(body_objs) == 1
        and n_beats >= 2
        and body_objs[0].reveal_mode == "line_reveal"
        and len(body_objs[0].paragraphs) >= 2
    )
    schedule: list[dict[str, Any]] = []
    for bi, b in enumerate(beat_timings):
        b_start = float(b.get("start_s", 0.0))
        b_end = float(b.get("end_s", b_start + 2.5))
        # Leave a clean readable hold at the end of the final beat so all objects finish visibly before slide exit
        eff_end = b_end - min(0.75, 0.12 * max(0.0, b_end - b_start)) if bi == n_beats - 1 else b_end
        b_dur = max(0.4, eff_end - b_start)
        b_objs = assignments.get(bi, [])
        if not b_objs:
            continue
        weights = [_obj_time_weight(o) for o in b_objs]
        tot_w = max(1e-6, float(sum(weights)))
        cur_t = b_start
        for obj, w_o in zip(b_objs, weights):
            slot_dur = b_dur * (w_o / tot_w)
            t0 = round(cur_t, 3)
            cur_t += slot_dur
            if obj.obj_type == "table" or obj.reveal_mode == "row_reveal":
                n_rows = max(2, len(obj.table_rows))
                min_tbl_dur = min(b_dur * 0.65, max(1.35, 0.55 * n_rows))
                t1 = round(min(eff_end, t0 + max(min_tbl_dur, slot_dur * 0.92)), 3)
                row_span = max(0.15, (t1 - t0) / float(n_rows))
                row_windows = [
                    {
                        "row_idx": ri,
                        "start_s": round(t0 + ri * row_span, 3),
                        "end_s": round(min(t1, t0 + (ri + 1) * row_span), 3),
                    }
                    for ri in range(n_rows)
                ]
            elif single_multiline_body and obj is body_objs[0]:
                # Reveal single multi-bullet textbox smoothly across the whole narration so line 1 starts during beat 1
                # and final bullet finishes right before end-of-slide hold
                t0 = round(min(b_start + 1.5, max(b_start + 0.6, t0)), 3)
                t1 = round(max(t0 + 1.5, slide_final_eff_end), 3)
                row_windows = []
            else:
                t1 = round(min(eff_end, t0 + max(0.28, min(1.8, slot_dur * 0.82))), 3)
                row_windows = []
            entry: dict[str, Any] = {
                "object_id": obj.object_id,
                "obj_type": obj.obj_type,
                "reveal_mode": obj.reveal_mode,
                "beat_id": str(b.get("beat_id", f"b{bi + 1}")),
                "reveal_start_s": t0,
                "reveal_end_s": t1,
                "bbox_norm": list(obj.bbox_norm),
                "group_child_ids": list(obj.group_child_ids),
                "text_preview": obj.text[:48],
            }
            if row_windows:
                entry["table_rows_count"] = len(row_windows)
                entry["row_windows"] = row_windows
            schedule.append(entry)
    return schedule
