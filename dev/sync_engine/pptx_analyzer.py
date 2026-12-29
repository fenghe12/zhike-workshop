"""Module 1: Universal PPTX Analyzer (Native <p:timing> + Static Reading Order + Fine Sub-Elements + Ground-Truth SSIM Gate).

Satisfies Requirements #1 & #3:
- Works identically on 4:3, 16:9, and arbitrary slide aspect ratios (zero hardcoded 16:9 rejection).
- Parses native <p:timing> (including <p:set>, fade, wipe, split, fly, animMotion, <p:pRg>) without
  crashing on unsupported PowerPoint tags (degrades gracefully and logs in degraded_notes).
- For static slides without <p:timing>, decomposes content in universal reading order into 3-7 coarse
  progressive steps while preserving fine-grained line/paragraph/table-row SubElementBox coordinates
  verified against PyMuPDF PDF vector text geometry + real pixel diffs.
- Exports unmodified original PPTX directly through LibreOffice as ground truth (orig_ref.png) and
  runs a hard pixel/SSIM check comparing the final cumulative state frame against orig_ref.png!
"""
from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from dev.sync_engine.contracts import RevealStep, SlideRevealPlan, SubElementBox
from dev.sync_engine.feedback_loop import compute_ssim_and_mae
from dev.sync_engine.lo_renderer import (
    A_NS,
    P_NS,
    R_NS,
    _get_shape_xml_id,
    _local,
    build_batch_state_pptx,
    convert_pptx_to_pdf,
    expand_inline_omml_in_slide_xml,
    extract_dual_bg_rgba,
    mutate_slide_xml_for_state,
    parse_theme_color_map,
    render_pdf_pages_to_rgb,
    repair_singleline_textbox_overflow_in_slide_xml,
)


@dataclass
class _XmlShapeInfo:
    xml_id: str
    tag: str  # sp | pic | grpSp | graphicFrame | cxnSp
    name: str
    z_order: int
    bbox_norm: list[float]  # [x, y, w, h]
    placeholder_type: str
    is_chrome: bool
    text: str
    paragraphs: list[tuple[int, str]]  # (orig_p_idx, text)
    table_rows: list[tuple[int, str]]  # (orig_row_idx, row_text)
    child_ids: list[str]
    kind: str  # text_block | code_block | table | formula | figure | group
    child_sub_boxes: list[tuple[str, list[float], str]] | None = None  # (cid, bbox_norm, text)
    table_cells: list[tuple[int, int, list[float], str]] | None = None  # (row_idx, col_idx, bbox_norm, text)


def _emu_to_norm(x: float, y: float, cx: float, cy: float, sw: int, sh: int) -> list[float]:
    nx = max(0.0, min(1.0, x / float(max(1, sw))))
    ny = max(0.0, min(1.0, y / float(max(1, sh))))
    nw = max(0.0, min(1.0 - nx, cx / float(max(1, sw))))
    nh = max(0.0, min(1.0 - ny, cy / float(max(1, sh))))
    return [round(nx, 5), round(ny, 5), round(nw, 5), round(nh, 5)]


def _extract_xfrm_emu(el: ET.Element) -> tuple[float, float, float, float] | None:
    xfrm = el.find(f"{{{P_NS}}}spPr/{{{A_NS}}}xfrm")
    if xfrm is None:
        xfrm = el.find(f"{{{P_NS}}}grpSpPr/{{{A_NS}}}xfrm")
    if xfrm is None:
        xfrm = el.find(f"{{{P_NS}}}xfrm")
    if xfrm is None:
        return None
    off = xfrm.find(f"{{{A_NS}}}off")
    ext = xfrm.find(f"{{{A_NS}}}ext")
    if off is None or ext is None:
        return None
    try:
        return float(off.attrib.get("x", 0)), float(off.attrib.get("y", 0)), float(ext.attrib.get("cx", 0)), float(ext.attrib.get("cy", 0))
    except ValueError:
        return None


def _extract_text_of_el(el: ET.Element) -> str:
    parts: list[str] = []
    for t in el.iter():
        if _local(t.tag) == "t" and t.text:
            parts.append(t.text)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def _extract_paragraphs(sp_el: ET.Element) -> list[tuple[int, str]]:
    txBody = sp_el.find(f"{{{P_NS}}}txBody")
    if txBody is None:
        return []
    out: list[tuple[int, str]] = []
    for idx, p in enumerate(txBody.findall(f"{{{A_NS}}}p")):
        txt = _extract_text_of_el(p)
        if txt:
            out.append((idx, txt))
    return out


def _extract_table_rows(gf_el: ET.Element) -> list[tuple[int, str]]:
    tbl = gf_el.find(f".//{{{A_NS}}}tbl")
    if tbl is None:
        return []
    out: list[tuple[int, str]] = []
    for idx, tr in enumerate(tbl.findall(f"{{{A_NS}}}tr")):
        cells = [_extract_text_of_el(tc) for tc in tr.findall(f"{{{A_NS}}}tc")]
        row_txt = " | ".join(c for c in cells if c)
        out.append((idx, row_txt))
    return out


def _extract_table_cells_norm(
    gf_el: ET.Element,
    tbl_bbox: list[float],
) -> list[tuple[int, int, list[float], str]]:
    """Compute exact normalized [x, y, w, h] coordinates for every OOXML table cell from <a:gridCol> & <a:tr>."""
    tbl = gf_el.find(f".//{{{A_NS}}}tbl")
    if tbl is None or tbl_bbox[2] <= 0.01 or tbl_bbox[3] <= 0.01:
        return []
    cols = [max(1, int(gc.attrib.get("w", 1))) for gc in tbl.findall(f".//{{{A_NS}}}gridCol")]
    trs = tbl.findall(f"{{{A_NS}}}tr")
    row_hs = [max(1, int(tr.attrib.get("h", 1))) for tr in trs]
    if not cols or not row_hs:
        return []
    tot_w = float(sum(cols))
    tot_h = float(sum(row_hs))
    bx, by, bw, bh = tbl_bbox
    out: list[tuple[int, int, list[float], str]] = []
    cur_y = by
    for ri, (tr, rh_emu) in enumerate(zip(trs, row_hs)):
        ch = bh * (rh_emu / tot_h)
        cur_x = bx
        tcs = tr.findall(f"{{{A_NS}}}tc")
        for ci, tc in enumerate(tcs):
            if ci >= len(cols):
                break
            cw = bw * (cols[ci] / tot_w)
            txt = _extract_text_of_el(tc)
            if txt:
                out.append((ri, ci, [round(cur_x, 5), round(cur_y, 5), round(cw, 5), round(ch, 5)], txt[:80]))
            cur_x += cw
        cur_y += ch
    return out


def _looks_like_code(text: str, paras: list[tuple[int, str]]) -> bool:
    if len(paras) < 2:
        return False
    code_markers = ("function ", "def ", "let ", "const ", "var ", "return ", "for (", "if (", "};", ");", "import ", "class ", "=>")
    hits = sum(1 for _, pt in paras if any(m in pt for m in code_markers))
    return hits >= 2


def _load_layout_placeholder_bboxes(z: zipfile.ZipFile, slide_zip_path: str, sw: int, sh: int) -> dict[str, list[float]]:
    """Read inherited placeholder bboxes from the slide's linked slideLayout XML (handles body placeholders with no local xfrm)."""
    out: dict[str, list[float]] = {}
    try:
        rels_p = f"ppt/slides/_rels/{Path(slide_zip_path).name}.rels"
        if rels_p not in z.namelist():
            return out
        srels = ET.fromstring(z.read(rels_p))
        layout_target = ""
        for rel in srels:
            if rel.attrib.get("Type", "").endswith("/slideLayout"):
                layout_target = rel.attrib.get("Target", "")
                break
        if not layout_target:
            return out
        # Resolve relative target like ../slideLayouts/slideLayout2.xml
        norm_t = layout_target.replace("../", "ppt/").lstrip("/")
        if not norm_t.startswith("ppt/"):
            norm_t = f"ppt/slides/{norm_t}"
        if norm_t not in z.namelist():
            return out
        lroot = ET.fromstring(z.read(norm_t))
        for sp in lroot.iter(f"{{{P_NS}}}sp"):
            ph = sp.find(f"{{{P_NS}}}nvSpPr/{{{P_NS}}}nvPr/{{{P_NS}}}ph")
            if ph is None:
                continue
            xf = _extract_xfrm_emu(sp)
            if xf is None:
                continue
            bb = _emu_to_norm(*xf, sw, sh)
            pht = str(ph.attrib.get("type", "body"))
            idx = str(ph.attrib.get("idx", ""))
            if idx:
                out[f"idx:{idx}"] = bb
            out[f"type:{pht}"] = bb
    except Exception:
        pass
    return out


def _collect_top_level_shapes(
    slide_root: ET.Element,
    sw: int,
    sh: int,
    layout_ph_bboxes: dict[str, list[float]] | None = None,
) -> tuple[list[_XmlShapeInfo], dict[str, str]]:
    """Extract top-level <p:spTree> shapes plus child->top_parent mapping."""
    cSld = slide_root.find(f"{{{P_NS}}}cSld")
    spTree = cSld.find(f"{{{P_NS}}}spTree") if cSld is not None else None
    if spTree is None:
        return [], {}

    shapes: list[_XmlShapeInfo] = []
    child_to_top: dict[str, str] = {}
    z = 0
    lph = layout_ph_bboxes or {}

    for child in spTree:
        lt = _local(child.tag)
        if lt not in ("sp", "pic", "grpSp", "graphicFrame", "cxnSp"):
            continue
        z += 1
        xml_id = _get_shape_xml_id(child) or f"auto_{z}"
        name = ""
        ph_type = ""
        ph_idx = ""
        for nv_tag in ("nvSpPr", "nvPicPr", "nvGrpSpPr", "nvGraphicFramePr", "nvCxnSpPr"):
            nv = child.find(f"{{{P_NS}}}{nv_tag}")
            if nv is not None:
                cNvPr = nv.find(f"{{{P_NS}}}cNvPr")
                if cNvPr is not None:
                    name = str(cNvPr.attrib.get("name", ""))
                nvPr = nv.find(f"{{{P_NS}}}nvPr")
                if nvPr is not None:
                    ph = nvPr.find(f"{{{P_NS}}}ph")
                    if ph is not None:
                        ph_type = str(ph.attrib.get("type", "body"))
                        ph_idx = str(ph.attrib.get("idx", ""))

        xf = _extract_xfrm_emu(child)
        if xf is not None:
            bbox = _emu_to_norm(*xf, sw, sh)
        elif ph_idx and f"idx:{ph_idx}" in lph:
            bbox = list(lph[f"idx:{ph_idx}"])
        elif ph_type and f"type:{ph_type}" in lph:
            bbox = list(lph[f"type:{ph_type}"])
        else:
            bbox = [0.05, 0.22, 0.90, 0.68] if ph_type == "body" else [0.0, 0.0, 0.0, 0.0]

        paras = _extract_paragraphs(child) if lt == "sp" else []
        trows = _extract_table_rows(child) if lt == "graphicFrame" else []
        tcells = _extract_table_cells_norm(child, bbox) if lt == "graphicFrame" else []
        txt = _extract_text_of_el(child)
        has_math = any(_local(e.tag) == "oMath" for e in child.iter())

        cids: list[str] = []
        c_sub_boxes: list[tuple[str, list[float], str]] = []
        if lt == "grpSp":
            # Read group coordinate mapping (chOff/chExt -> off/ext) for exact vector child sub-boxes
            g_xf = child.find(f"{{{P_NS}}}grpSpPr/{{{A_NS}}}xfrm")
            gx, gy, gcx, gcy = xf if xf is not None else (0.0, 0.0, float(sw), float(sh))
            ch_x, ch_y, ch_cx, ch_cy = gx, gy, max(1.0, gcx), max(1.0, gcy)
            if g_xf is not None:
                c_off = g_xf.find(f"{{{A_NS}}}chOff")
                c_ext = g_xf.find(f"{{{A_NS}}}chExt")
                if c_off is not None and c_ext is not None:
                    try:
                        ch_x = float(c_off.attrib.get("x", gx))
                        ch_y = float(c_off.attrib.get("y", gy))
                        ch_cx = max(1.0, float(c_ext.attrib.get("cx", gcx)))
                        ch_cy = max(1.0, float(c_ext.attrib.get("cy", gcy)))
                    except ValueError:
                        pass
            for sub_el in child:
                slt = _local(sub_el.tag)
                if slt in ("sp", "pic", "grpSp", "graphicFrame"):
                    sxf = _extract_xfrm_emu(sub_el)
                    scid = _get_shape_xml_id(sub_el) or f"{xml_id}_ch{len(c_sub_boxes) + 1}"
                    if sxf is not None:
                        sx = gx + (sxf[0] - ch_x) * (gcx / ch_cx)
                        sy = gy + (sxf[1] - ch_y) * (gcy / ch_cy)
                        scx = sxf[2] * (gcx / ch_cx)
                        scy = sxf[3] * (gcy / ch_cy)
                        sbb = _emu_to_norm(sx, sy, scx, scy, sw, sh)
                        stxt = _extract_text_of_el(sub_el)
                        if sbb[2] >= 0.045 and sbb[3] >= 0.035 and (sbb[2] * sbb[3]) >= 0.004:
                            c_sub_boxes.append((scid, sbb, stxt[:120]))
            for desc in child.iter():
                if desc is child:
                    continue
                if _local(desc.tag) in ("sp", "pic", "grpSp", "graphicFrame", "cxnSp"):
                    cid = _get_shape_xml_id(desc)
                    if cid:
                        cids.append(cid)
                        child_to_top[cid] = xml_id
        child_to_top[xml_id] = xml_id

        # Classify kind
        if lt == "graphicFrame" and trows:
            kind = "table"
        elif lt == "pic":
            kind = "figure"
        elif lt == "grpSp":
            kind = "group"
        elif has_math and (len(txt) < 120 or len(paras) <= 2):
            kind = "formula"
        elif _looks_like_code(txt, paras):
            kind = "code_block"
        else:
            kind = "text_block"

        # Persistent chrome detection (State 0): title, footer/slide-num/date, full-bleed decorative bg shape,
        # OR low-z empty decorative horizontal backdrop band spanning >= 55% width behind foreground content!
        has_geom = (bbox[2] > 0.005 and bbox[3] > 0.005)
        is_full_bleed_bg = (bbox[2] >= 0.85 and bbox[3] >= 0.85 and not txt and lt == "sp")
        is_lowz_backdrop_band = (z <= 3 and lt == "sp" and not txt and bbox[2] >= 0.55 and bbox[3] >= 0.12)
        is_footer = (ph_type in ("ftr", "dt", "sldNum")) or (has_geom and bbox[1] >= 0.90 and bbox[3] <= 0.09 and len(txt) <= 40)
        is_title = ph_type in ("title", "ctrTitle")
        # Heuristic title ONLY when explicit geometry exists and NOT a body placeholder!
        if not is_title and ph_type != "body" and has_geom and lt == "sp" and txt and bbox[1] < 0.16 and bbox[3] < 0.18 and len(paras) <= 2 and len(txt) <= 95:
            if z <= 4:
                is_title = True

        shapes.append(
            _XmlShapeInfo(
                xml_id=xml_id,
                tag=lt,
                name=name,
                z_order=z,
                bbox_norm=bbox,
                placeholder_type=ph_type,
                is_chrome=(is_title or is_footer or is_full_bleed_bg or is_lowz_backdrop_band),
                text=txt,
                paragraphs=paras,
                table_rows=trows,
                child_ids=cids,
                kind=kind,
                child_sub_boxes=c_sub_boxes or None,
                table_cells=tcells or None,
            )
        )

    non_chrome = [s for s in shapes if not s.is_chrome]
    if not non_chrome and len(shapes) > 1:
        for s in shapes[1:]:
            s.is_chrome = False
    return shapes, child_to_top


# ---------------------------------------------------------------------------
# Universal Native <p:timing> Parser (Zero crashes on unknown effects!)
# ---------------------------------------------------------------------------


@dataclass
class _NativeAction:
    click_group: int
    spid: str
    p_range: tuple[int, int] | None
    preset_class: str  # entr | exit | emph | path
    effect_type: str  # appear | fade | wipe | split | fly | exit | degraded_fade
    direction: str
    degraded_note: str = ""


def _parse_native_timing(slide_root: ET.Element, child_to_top: dict[str, str]) -> tuple[list[_NativeAction], list[str]]:
    """Parse PowerPoint <p:timing> into ordered click actions without ever crashing on exotic tags."""
    timing = slide_root.find(f"{{{P_NS}}}timing")
    if timing is None:
        return [], []

    degraded_notes: list[str] = []
    actions: list[_NativeAction] = []

    # Locate mainSeq container
    main_seq = None
    for seq in timing.iter(f"{{{P_NS}}}seq"):
        cTn = seq.find(f"{{{P_NS}}}cTn")
        if cTn is not None and cTn.attrib.get("nodeType") == "mainSeq":
            main_seq = seq
            break
    if main_seq is None:
        # Fallback to first seq with childTnLst
        for seq in timing.iter(f"{{{P_NS}}}seq"):
            if seq.find(f"{{{P_NS}}}cTn/{{{P_NS}}}childTnLst") is not None:
                main_seq = seq
                break
    if main_seq is None:
        return [], []

    click_idx = 0

    def _walk(node: ET.Element, cur_click: int, cur_pclass: str) -> None:
        nonlocal click_idx
        cTn = node.find(f"{{{P_NS}}}cTn")
        node_type = cTn.attrib.get("nodeType", "") if cTn is not None else ""
        pclass = cTn.attrib.get("presetClass", cur_pclass) if cTn is not None else cur_pclass
        if node_type == "clickEffect":
            click_idx += 1
            cur_click = click_idx
        elif node_type == "afterEffect" and cur_click <= 0:
            # Top-level afterEffect before any click starts group 1; inside a click, it stays in the SAME click_idx!
            click_idx = max(1, click_idx)
            cur_click = click_idx
        elif click_idx > 0 and cur_click < click_idx and node_type in ("withEffect", "afterEffect", ""):
            # Propagate active click group to sibling withEffect/afterEffect animations in the same click step
            cur_click = click_idx

        # Inspect direct animation behavior nodes under childTnLst
        child_lst = cTn.find(f"{{{P_NS}}}childTnLst") if cTn is not None else None
        if child_lst is None:
            return

        # Collect behavior tags directly inside this effect container
        beh_tags = []
        for ch in child_lst:
            lt = _local(ch.tag)
            if lt in ("set", "animEffect", "animMotion", "anim", "animScale", "animRot", "animClr", "cmd"):
                beh_tags.append((lt, ch))
            elif lt in ("par", "seq", "excl"):
                _walk(ch, cur_click, pclass)

        if not beh_tags:
            return

        # Determine dominant effect & targets for this behavior bundle
        eff_type = "appear"
        direction = ""
        note = ""
        targets: list[tuple[str, tuple[int, int] | None]] = []

        for lt, ch in beh_tags:
            # Extract target spid + optional paragraph range
            spTgt = ch.find(f".//{{{P_NS}}}spTgt")
            if spTgt is not None and spTgt.attrib.get("spid"):
                spid = str(spTgt.attrib["spid"])
                pRg = spTgt.find(f".//{{{P_NS}}}pRg")
                pr = None
                if pRg is not None and "st" in pRg.attrib and "end" in pRg.attrib:
                    try:
                        pr = (int(pRg.attrib["st"]), int(pRg.attrib["end"]))
                    except ValueError:
                        pr = None
                if (spid, pr) not in targets:
                    targets.append((spid, pr))

            if lt == "set":
                to_val = ""
                strVal = ch.find(f".//{{{P_NS}}}to/{{{P_NS}}}strVal")
                if strVal is not None:
                    to_val = str(strVal.attrib.get("val", ""))
                if to_val == "hidden" or pclass == "exit":
                    eff_type = "exit"
                elif eff_type == "appear":
                    eff_type = "appear"
            elif lt == "animEffect":
                flt = str(ch.attrib.get("filter", "")).lower()
                trans = str(ch.attrib.get("transition", "in")).lower()
                if trans == "out" or pclass == "exit":
                    eff_type = "exit"
                elif "fade" in flt:
                    eff_type = "fade"
                elif "wipe" in flt:
                    eff_type = "wipe"
                    if "right" in flt:
                        direction = "r"
                    elif "left" in flt:
                        direction = "l"
                    elif "up" in flt:
                        direction = "u"
                    else:
                        direction = "d"
                elif "split" in flt or "barn" in flt:
                    eff_type = "split"
                elif "fly" in flt or "slide" in flt:
                    eff_type = "fly"
                else:
                    eff_type = "degraded_fade"
                    note = f"unsupported_animEffect_filter:{flt or 'unknown'}->fade"
            elif lt == "animMotion":
                eff_type = "fly"
                note = "animMotion_simplified_to_fly_entrance"
            elif lt == "anim":
                attr_el = ch.find(f".//{{{P_NS}}}attrName")
                attr = (attr_el.text or "").strip() if attr_el is not None else ""
                if attr in ("ppt_x", "ppt_y"):
                    eff_type = "fly"
                elif attr == "style.opacity":
                    eff_type = "fade"
                else:
                    if eff_type == "appear":
                        eff_type = "degraded_fade"
                    note = f"unsupported_anim_attr:{attr or 'unknown'}->fade"
            elif lt in ("animClr", "animScale", "animRot", "cmd"):
                note = f"unsupported_timing_tag:{lt}->degraded_fade"
                if eff_type == "appear":
                    eff_type = "degraded_fade"

        if note and note not in degraded_notes:
            degraded_notes.append(note)

        # Ignore pure emphasis actions on already-visible items (record note, don't break entrance state)
        if pclass == "emph":
            return

        eff_click = max(1, cur_click)
        for spid, pr in targets:
            # If target is a direct top-level shape or a child inside a group, keep its xml_id
            actions.append(
                _NativeAction(
                    click_group=eff_click,
                    spid=spid,
                    p_range=pr,
                    preset_class=pclass or ("exit" if eff_type == "exit" else "entr"),
                    effect_type="exit" if pclass == "exit" else eff_type,
                    direction=direction,
                    degraded_note=note,
                )
            )

        # Standard OOXML `<p:subTnLst>` "Hide After Animation" (`afterEffect="1"` setting `style.visibility = "hidden"`):
        # Transient shapes (e.g. a flying cursor replaced at end of the click) must exit cleanly after their animation!
        sub_lst = cTn.find(f"{{{P_NS}}}subTnLst") if cTn is not None else None
        if sub_lst is not None:
            for sub_set in sub_lst.findall(f".//{{{P_NS}}}set"):
                sub_ctn = sub_set.find(f"{{{P_NS}}}cBhvr/{{{P_NS}}}cTn")
                if sub_ctn is None or sub_ctn.attrib.get("afterEffect") != "1":
                    continue
                to_sv = sub_set.find(f"{{{P_NS}}}to/{{{P_NS}}}strVal")
                if to_sv is None or str(to_sv.attrib.get("val", "")) != "hidden":
                    continue
                sub_tgt = sub_set.find(f".//{{{P_NS}}}spTgt")
                if sub_tgt is not None and sub_tgt.attrib.get("spid"):
                    hide_spid = str(sub_tgt.attrib["spid"])
                    actions.append(
                        _NativeAction(
                            click_group=eff_click,
                            spid=hide_spid,
                            p_range=None,
                            preset_class="exit",
                            effect_type="exit",
                            direction="",
                            degraded_note="ooxml_afterEffect_hide",
                        )
                    )

    _walk(main_seq, 0, "entr")
    return actions, degraded_notes


# ---------------------------------------------------------------------------
# Reading Order Sorting & Coarse Step Grouping
# ---------------------------------------------------------------------------


def _sort_reading_order(shapes: list[_XmlShapeInfo]) -> list[_XmlShapeInfo]:
    """Universal reading-order sort supporting automatic 2-column vs 1-column layouts."""
    if len(shapes) <= 1:
        return list(shapes)
    left = [s for s in shapes if s.bbox_norm[0] + s.bbox_norm[2] <= 0.54]
    right = [s for s in shapes if s.bbox_norm[0] >= 0.44]
    # True 2-column layout: at least 2 items on left and 1+ on right with minimal overlap
    if len(left) >= 2 and len(right) >= 1 and len(left) + len(right) >= len(shapes) * 0.85:
        left_ids = {s.xml_id for s in left}
        right_only = [s for s in right if s.xml_id not in left_ids]
        others = [s for s in shapes if s.xml_id not in left_ids and s.xml_id not in {r.xml_id for r in right_only}]
        left.sort(key=lambda s: (round(s.bbox_norm[1] / 0.04), s.bbox_norm[0], s.z_order))
        right_only.sort(key=lambda s: (round(s.bbox_norm[1] / 0.04), s.bbox_norm[0], s.z_order))
        others.sort(key=lambda s: (round(s.bbox_norm[1] / 0.04), s.bbox_norm[0], s.z_order))
        # Put full-width top items first, then left column, then right column, then full-width bottom
        top_full = [s for s in others if s.bbox_norm[1] < 0.35]
        bot_full = [s for s in others if s.bbox_norm[1] >= 0.35]
        return top_full + left + right_only + bot_full

    return sorted(shapes, key=lambda s: (round(s.bbox_norm[1] / 0.045), s.bbox_norm[0], s.z_order))


def _bbox_from_diff_mask(diff_mask: np.ndarray, fallback: list[float]) -> tuple[list[float], int]:
    h, w = diff_mask.shape[:2]
    px = int(np.sum(diff_mask))
    if px < 16:
        return list(fallback), px
    # Suppress isolated 1-2px anti-aliasing specks far from real newly revealed content
    clean_mask = diff_mask
    if px >= 120:
        row_cnt = np.sum(diff_mask, axis=1)
        col_cnt = np.sum(diff_mask, axis=0)
        good_r = row_cnt >= 3
        good_c = col_cnt >= 3
        cand = diff_mask & good_r[:, None] & good_c[None, :]
        if int(np.sum(cand)) >= 40:
            clean_mask = cand
    ys, xs = np.where(clean_mask)
    if len(xs) < 12:
        ys, xs = np.where(diff_mask)
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    return [
        round(x0 / float(w), 5),
        round(y0 / float(h), 5),
        round(max(2, x1 - x0 + 1) / float(w), 5),
        round(max(2, y1 - y0 + 1) / float(h), 5),
    ], px


def _detect_figure_modules_cv(
    img_rgb: np.ndarray,
    fig_bbox_norm: list[float],
    step_id: str,
    outer_block_id: str,
) -> list[SubElementBox]:
    """Universal zero-hardcoding CV module proposal for complex diagrams/flowcharts/multi-panel figures.
    Separates visually distinct boxes/panels even when linked by thin 1-4px connecting arrows.
    """
    h, w = img_rgb.shape[:2]
    fx, fy, fw, fh = fig_bbox_norm
    if fw < 0.22 or fh < 0.20 or (fw * fh) < 0.075:
        return []
    x0 = max(0, int(math.floor(fx * w)))
    y0 = max(0, int(math.floor(fy * h)))
    x1 = min(w, int(math.ceil((fx + fw) * w)))
    y1 = min(h, int(math.ceil((fy + fh) * h)))
    rw, rh = x1 - x0, y1 - y0
    if rw < 120 or rh < 100:
        return []

    roi = img_rgb[y0:y1, x0:x1]
    border = np.concatenate(
        [roi[:6, :, :].reshape(-1, 3), roi[-6:, :, :].reshape(-1, 3), roi[:, :6, :].reshape(-1, 3), roi[:, -6:, :].reshape(-1, 3)],
        axis=0,
    )
    bg_med = np.median(border, axis=0).astype(np.float32)
    dist = np.max(np.abs(roi.astype(np.float32) - bg_med[None, None, :]), axis=2)
    fg = (dist > 22.0).astype(np.uint8)

    try:
        import cv2

        # Gentle opening breaks thin 1-4px flowchart arrows without erasing real boxes/modules!
        k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        opened = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k_open)
        k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
        closed = cv2.morphologyEx(opened, cv2.MORPH_CLOSE, k_close)
        num_l, _, stats, _ = cv2.connectedComponentsWithStats(closed, connectivity=8)
        cands: list[list[float]] = []
        fig_area = float(rw * rh)
        for li in range(1, num_l):
            cx, cy, cw, ch, area = [int(v) for v in stats[li]]
            box_area = float(cw * ch)
            if cw < max(36, int(0.09 * rw)) or ch < max(28, int(0.09 * rh)):
                continue
            if box_area < 0.025 * fig_area or box_area > 0.72 * fig_area:
                continue
            if area < 0.12 * box_area:
                continue
            cands.append(
                [
                    round((x0 + cx) / float(w), 5),
                    round((y0 + cy) / float(h), 5),
                    round(cw / float(w), 5),
                    round(ch / float(h), 5),
                ]
            )
    except Exception:
        return []

    if len(cands) < 2:
        return []
    # Sort in natural reading order (top-to-bottom, left-to-right) and cap to top 6 distinct modules
    cands.sort(key=lambda b: (round(b[1] / 0.08), b[0]))
    out: list[SubElementBox] = []
    for mi, bb in enumerate(cands[:6], start=1):
        out.append(
            SubElementBox(
                sub_id=f"{step_id}_mod{mi:02d}",
                kind="figure_module",
                text=f"图内模块 {mi}",
                bbox_norm=bb,
                parent_step_id=step_id,
                outer_block_id=outer_block_id,
                outer_block_bbox_norm=list(fig_bbox_norm),
                bbox_source="cv_figure_module",
            )
        )
    return out


def _build_fine_sub_elements(
    step_id: str,
    step_bbox: list[float],
    pdf_lines: list[dict[str, Any]],
    shapes_in_step: list[_XmlShapeInfo],
    table_row_slice: tuple[str, int, int] | None,
    orig_rgb: np.ndarray | None = None,
    diff_mask: np.ndarray | None = None,
) -> list[SubElementBox]:
    """Build exact line / paragraph / table-row SubElementBox entries inside a coarse step using PDF vector geometry,
    attaching each item's enclosing block (outer_block_id, outer_block_bbox_norm) for steady outer spotlighting.
    """
    sx0, sy0, sw, sh = step_bbox
    sx1, sy1 = sx0 + sw, sy0 + sh
    subs: list[SubElementBox] = []

    # Determine enclosing outer block (entire table / entire code box / parent shape) so outer spotlight stays motionless
    if shapes_in_step:
        ob_id = f"block_{shapes_in_step[0].xml_id}"
        valid_bbs = [s.bbox_norm for s in shapes_in_step if s.bbox_norm[2] > 0.02 and s.bbox_norm[3] > 0.02]
        if valid_bbs:
            ox0 = min(b[0] for b in valid_bbs)
            oy0 = min(b[1] for b in valid_bbs)
            ox1 = max(b[0] + b[2] for b in valid_bbs)
            oy1 = max(b[1] + b[3] for b in valid_bbs)
            ob_bbox = [round(ox0, 5), round(oy0, 5), round(max(0.02, ox1 - ox0), 5), round(max(0.02, oy1 - oy0), 5)]
        else:
            ob_bbox = list(step_bbox)
    else:
        ob_id = f"block_{step_id}"
        ob_bbox = list(step_bbox)

    # Filter PyMuPDF vector lines whose centers lie cleanly inside this step's rendered pixel bbox
    # AND (when diff_mask is provided) actually changed pixels in this step (prevents claiming unrevealed future lines!).
    # Also: if this step has primary text shape(s) paired with non-text graphic/group shapes (e.g. a native bullet +
    # animated window/starburst), restrict PDF lines to the text-bearing shapes so occluded graphic labels never leak in!
    text_shape_bbs = [s.bbox_norm for s in shapes_in_step if s.kind in ("text_block", "code_block", "formula") and len(s.text) >= 18 and s.bbox_norm[2] > 0.02]
    has_non_text_companion = any(s.kind in ("group", "figure") for s in shapes_in_step)
    matched_lines = []
    dm_h, dm_w = diff_mask.shape[:2] if diff_mask is not None else (0, 0)
    for ln in pdf_lines:
        lx, ly, lw, lh = ln["bbox_norm"]
        lcx = lx + 0.5 * lw
        lcy = ly + 0.5 * lh
        if (sx0 - 0.02) <= lcx <= (sx1 + 0.02) and (sy0 - 0.015) <= lcy <= (sy1 + 0.015):
            if text_shape_bbs and has_non_text_companion:
                in_txt_sh = any((tb[0] - 0.02) <= lcx <= (tb[0] + tb[2] + 0.02) and (tb[1] - 0.015) <= lcy <= (tb[1] + tb[3] + 0.015) for tb in text_shape_bbs)
                if not in_txt_sh:
                    continue
            if diff_mask is not None and dm_h > 0 and dm_w > 0:
                px0 = max(0, min(dm_w - 1, int(lx * dm_w)))
                py0 = max(0, min(dm_h - 1, int(ly * dm_h)))
                px1 = max(px0 + 1, min(dm_w, int((lx + lw) * dm_w)))
                py1 = max(py0 + 1, min(dm_h, int((ly + lh) * dm_h)))
                if int(np.sum(diff_mask[py0:py1, px0:px1])) < 10:
                    continue
            matched_lines.append(ln)

    # Group PDF lines on the same visual horizontal row AND expose exact OOXML cell bboxes (handles 6x6 tables cleanly!)
    is_table_step = any(s.kind == "table" for s in shapes_in_step) or (table_row_slice is not None)
    if is_table_step and matched_lines:
        matched_lines.sort(key=lambda d: (d["bbox_norm"][1], d["bbox_norm"][0]))
        rows: list[list[dict[str, Any]]] = []
        for ln in matched_lines:
            lcy = ln["bbox_norm"][1] + 0.5 * ln["bbox_norm"][3]
            if rows and abs(lcy - (rows[-1][0]["bbox_norm"][1] + 0.5 * rows[-1][0]["bbox_norm"][3])) <= 0.026:
                rows[-1].append(ln)
            else:
                rows.append([ln])
        for ri, r_items in enumerate(rows):
            r_sorted = sorted(r_items, key=lambda d: d["bbox_norm"][0])
            rx0 = min(it["bbox_norm"][0] for it in r_sorted)
            ry0 = min(it["bbox_norm"][1] for it in r_sorted)
            rx1 = max(it["bbox_norm"][0] + it["bbox_norm"][2] for it in r_sorted)
            ry1 = max(it["bbox_norm"][1] + it["bbox_norm"][3] for it in r_sorted)
            rtxt = " | ".join(it["text"] for it in r_sorted)
            subs.append(
                SubElementBox(
                    sub_id=f"{step_id}_row{ri + 1:02d}",
                    kind="table_row",
                    text=rtxt[:160],
                    bbox_norm=[round(rx0, 5), round(ry0, 5), round(max(0.01, rx1 - rx0), 5), round(max(0.01, ry1 - ry0), 5)],
                    parent_step_id=step_id,
                    outer_block_id=ob_id,
                    outer_block_bbox_norm=list(ob_bbox),
                    row_idx=ri,
                    bbox_source="pdf_line_pixel_verified",
                )
            )
        # Prefer exact OOXML table_cells when available (PyMuPDF often merges a whole table row into 1 wide text line!)
        xml_cells: list[tuple[int, int, list[float], str]] = []
        for sh_t in shapes_in_step:
            if sh_t.kind == "table" and sh_t.table_cells:
                xml_cells.extend(sh_t.table_cells)
        if xml_cells:
            r_lo, r_hi = (table_row_slice[1], table_row_slice[2]) if table_row_slice is not None else (0, 999)
            for ri, ci, cbb, ctxt in xml_cells:
                if r_lo <= ri <= r_hi:
                    subs.append(
                        SubElementBox(
                            sub_id=f"{step_id}_r{ri + 1:02d}_c{ci + 1:02d}",
                            kind="table_cell",
                            text=ctxt[:80],
                            bbox_norm=list(cbb),
                            parent_step_id=step_id,
                            outer_block_id=ob_id,
                            outer_block_bbox_norm=list(ob_bbox),
                            row_idx=ri,
                            bbox_source="xml_table_cell",
                        )
                    )
        return subs

    # Native vector group flowchart/diagram sub-modules (exact OOXML child coordinates!)
    # Skip when this step ALSO reveals a primary text bullet/sentence (e.g. Stanford p12 bullet + small drag starbursts),
    # so the spoken bullet line is always preserved as a clean `paragraph` sub-element!
    has_primary_text_shape = any(s.kind in ("text_block", "code_block", "formula") and len(s.text) >= 18 for s in shapes_in_step)
    group_children: list[tuple[str, list[float], str]] = []
    if not has_primary_text_shape:
        for s in shapes_in_step:
            if s.kind == "group" and s.child_sub_boxes:
                group_children.extend(s.child_sub_boxes)
    if len(group_children) >= 2 and step_bbox[2] * step_bbox[3] >= 0.07:
        # Filter out redundant full-group background boxes (> 78% of step) and sort in reading order
        st_area = max(1e-5, step_bbox[2] * step_bbox[3])
        distinct = [gc for gc in group_children if (gc[1][2] * gc[1][3]) <= 0.78 * st_area]
        distinct.sort(key=lambda gc: (round(gc[1][1] / 0.07), gc[1][0]))
        if len(distinct) >= 2:
            for mi, (cid, cbb, ctxt) in enumerate(distinct[:8], start=1):
                tight_bb = list(cbb)
                # For text-bearing vector group children (e.g. multi-column diagram labels), tighten OOXML box padding
                # to the actual rendered PDF text lines inside the child box so frames stay clear of column dividers!
                if ctxt.strip() and pdf_lines:
                    cx0, cy0, cw, ch = cbb
                    cx1, cy1 = cx0 + cw, cy0 + ch
                    in_child_lines = [
                        ln
                        for ln in pdf_lines
                        if (cx0 - 0.015) <= (ln["bbox_norm"][0] + 0.5 * ln["bbox_norm"][2]) <= (cx1 + 0.015)
                        and (cy0 - 0.015) <= (ln["bbox_norm"][1] + 0.5 * ln["bbox_norm"][3]) <= (cy1 + 0.015)
                    ]
                    if in_child_lines:
                        lx0 = min(ln["bbox_norm"][0] for ln in in_child_lines)
                        ly0 = min(ln["bbox_norm"][1] for ln in in_child_lines)
                        lx1 = max(ln["bbox_norm"][0] + ln["bbox_norm"][2] for ln in in_child_lines)
                        ly1 = max(ln["bbox_norm"][1] + ln["bbox_norm"][3] for ln in in_child_lines)
                        if (lx1 - lx0) >= 0.03 and (ly1 - ly0) >= 0.02:
                            tight_bb = [round(lx0, 5), round(ly0, 5), round(lx1 - lx0, 5), round(ly1 - ly0, 5)]
                subs.append(
                    SubElementBox(
                        sub_id=f"{step_id}_mod{mi:02d}",
                        kind="figure_module",
                        text=ctxt or f"流程图模块 {mi}",
                        bbox_norm=tight_bb,
                        parent_step_id=step_id,
                        outer_block_id=ob_id,
                        outer_block_bbox_norm=list(ob_bbox),
                        xml_sp_id=cid,
                        bbox_source="xml_group_child",
                    )
                )
            return subs

    # Complex raster/group diagram CV module fallback when few/no PDF vector text lines match
    is_complex_fig = (
        any(s.kind in ("figure", "group") for s in shapes_in_step)
        and step_bbox[2] >= 0.22
        and step_bbox[3] >= 0.20
        and (step_bbox[2] * step_bbox[3]) >= 0.075
    )
    if is_complex_fig and orig_rgb is not None and len(matched_lines) <= 2:
        cv_mods = _detect_figure_modules_cv(orig_rgb, step_bbox, step_id, ob_id)
        if len(cv_mods) >= 2:
            return cv_mods

    # Assign each line its OWN enclosing shape's outer block (fixes multi-shape steps like right column + bottom callout box!)
    def _owner_block_for_box(bb: list[float]) -> tuple[str, list[float]]:
        lcx = bb[0] + 0.5 * bb[2]
        lcy = bb[1] + 0.5 * bb[3]
        best_sh = None
        best_area = 10.0
        for sh in shapes_in_step:
            sb = sh.bbox_norm
            if sb[2] > 0.02 and sb[3] > 0.02:
                if (sb[0] - 0.025) <= lcx <= (sb[0] + sb[2] + 0.025) and (sb[1] - 0.025) <= lcy <= (sb[1] + sb[3] + 0.025):
                    ar = sb[2] * sb[3]
                    if ar < best_area:
                        best_area = ar
                        best_sh = sh
        if best_sh is not None:
            return f"block_{best_sh.xml_id}", list(best_sh.bbox_norm)
        return ob_id, list(ob_bbox)

    if matched_lines:
        is_code = any(s.kind == "code_block" for s in shapes_in_step)
        matched_lines.sort(key=lambda d: (round(d["bbox_norm"][1] / 0.012), d["bbox_norm"][0]))
        merged_lines: list[dict[str, Any]] = []
        for ln in matched_lines:
            lcy = ln["bbox_norm"][1] + 0.5 * ln["bbox_norm"][3]
            if merged_lines and abs(lcy - (merged_lines[-1]["bbox_norm"][1] + 0.5 * merged_lines[-1]["bbox_norm"][3])) <= 0.013:
                prev = merged_lines[-1]
                # Never merge horizontally separated columns or diagram labels with adjacent body text!
                # Use true symmetric horizontal gap between intervals (handles left-of-prev ordering too!).
                prev_x0 = prev["bbox_norm"][0]
                prev_x1 = prev_x0 + prev["bbox_norm"][2]
                ln_x0 = ln["bbox_norm"][0]
                ln_x1 = ln_x0 + ln["bbox_norm"][2]
                gap_x = max(ln_x0 - prev_x1, prev_x0 - ln_x1)
                if gap_x <= 0.045:
                    nx0 = min(prev["bbox_norm"][0], ln["bbox_norm"][0])
                    ny0 = min(prev["bbox_norm"][1], ln["bbox_norm"][1])
                    nx1 = max(prev_x1, ln["bbox_norm"][0] + ln["bbox_norm"][2])
                    ny1 = max(prev["bbox_norm"][1] + prev["bbox_norm"][3], ln["bbox_norm"][1] + ln["bbox_norm"][3])
                    prev["bbox_norm"] = [nx0, ny0, nx1 - nx0, ny1 - ny0]
                    prev["text"] = (prev["text"] + " " + ln["text"]).strip()
                    continue
            merged_lines.append({"text": ln["text"], "bbox_norm": list(ln["bbox_norm"])})

        if is_code and len(merged_lines) >= 2:
            # Universal multi-line code statement grouping: keep multi-line parenthesized/bracketed calls
            # (e.g. `let dot = GOval(x, \n y, \n w, h);`) intact as ONE complete statement instead of truncating line 1!
            grouped_code: list[dict[str, Any]] = []
            open_depth = 0
            for ml in merged_lines:
                txt_line = ml["text"]
                if grouped_code and open_depth > 0:
                    prev = grouped_code[-1]
                    px, py, pw, ph = prev["bbox_norm"]
                    cx, cy, cw, ch = ml["bbox_norm"]
                    v_gap = cy - (py + ph)
                    if -0.005 <= v_gap <= max(0.024, 0.90 * ch) and (ph + ch + max(0.0, v_gap) <= 0.22):
                        nx0 = min(px, cx)
                        ny0 = min(py, cy)
                        nx1 = max(px + pw, cx + cw)
                        ny1 = max(py + ph, cy + ch)
                        prev["bbox_norm"] = [nx0, ny0, nx1 - nx0, ny1 - ny0]
                        prev["text"] = (prev["text"] + " " + txt_line).strip()
                        open_depth = max(0, open_depth + (txt_line.count("(") - txt_line.count(")")) + (txt_line.count("[") - txt_line.count("]")))
                        continue
                grouped_code.append({"text": txt_line, "bbox_norm": list(ml["bbox_norm"])})
                open_depth = max(0, (txt_line.count("(") - txt_line.count(")")) + (txt_line.count("[") - txt_line.count("]")))
            merged_lines = grouped_code

        if not is_code and len(merged_lines) >= 2:
            bullet_re = re.compile(r"^(?:[•●▪▫■□✓✔\-–—\*]|[0-9]+[\.\)]|(?:Let|Event|Define)\s+[A-Z]|[A-Za-z]\s*[~:=]|P\()")
            grouped_paras: list[dict[str, Any]] = []
            for ml in merged_lines:
                if not grouped_paras:
                    grouped_paras.append({"text": ml["text"], "bbox_norm": list(ml["bbox_norm"])})
                    continue
                prev = grouped_paras[-1]
                px, py, pw, ph = prev["bbox_norm"]
                cx, cy, cw, ch = ml["bbox_norm"]
                v_gap = cy - (py + ph)
                prev_cx = px + 0.5 * pw
                cur_cx = cx + 0.5 * cw
                # Handle BOTH left-aligned wrapped lines (including hanging bullet indents) AND centered wrapped paragraphs!
                same_col = (abs(cx - px) <= 0.08) or (abs(cur_cx - prev_cx) <= 0.055)
                starts_new = bool(bullet_re.match(ml["text"].strip()))
                prev_ended_sentence = bool(re.search(r"[\.\!\?\。\！\？;；]\s*$", prev["text"].strip()))
                # Allow 3-5 line wrapped paragraphs (up to 0.32 height) so multi-line sentences NEVER truncate their last line!
                max_para_h = 0.16 if prev_ended_sentence else 0.32
                if (not starts_new) and same_col and (-0.005 <= v_gap <= max(0.016, 0.62 * ch)) and (ph + ch + max(0.0, v_gap) <= max_para_h):
                    nx0 = min(px, cx)
                    ny0 = min(py, cy)
                    nx1 = max(px + pw, cx + cw)
                    ny1 = max(py + ph, cy + ch)
                    prev["bbox_norm"] = [nx0, ny0, nx1 - nx0, ny1 - ny0]
                    prev["text"] = (prev["text"] + " " + ml["text"]).strip()
                else:
                    grouped_paras.append({"text": ml["text"], "bbox_norm": list(ml["bbox_norm"])})
            merged_lines = grouped_paras

        # For State 0 persistent content, preserve actual shape bounding box (e.g. full white code box border!)
        # or split spatially separate columns so left/right columns never bleed spotlight into adjacent figures!
        if step_id == "step_00" and merged_lines:
            # Cluster merged_lines by horizontal column (x_center < 0.48 vs >= 0.48) if clearly separated
            left_m = [m for m in merged_lines if m["bbox_norm"][0] + m["bbox_norm"][2] <= 0.54]
            right_m = [m for m in merged_lines if m["bbox_norm"][0] >= 0.46]
            is_two_col_s0 = len(left_m) >= 1 and len(right_m) >= 1 and (len(left_m) + len(right_m) == len(merged_lines))
            if is_two_col_s0:
                l_bb = [
                    round(min(m["bbox_norm"][0] for m in left_m), 5),
                    round(min(m["bbox_norm"][1] for m in left_m), 5),
                    round(max(m["bbox_norm"][0] + m["bbox_norm"][2] for m in left_m) - min(m["bbox_norm"][0] for m in left_m), 5),
                    round(max(m["bbox_norm"][1] + m["bbox_norm"][3] for m in left_m) - min(m["bbox_norm"][1] for m in left_m), 5),
                ]
                r_bb = [
                    round(min(m["bbox_norm"][0] for m in right_m), 5),
                    round(min(m["bbox_norm"][1] for m in right_m), 5),
                    round(max(m["bbox_norm"][0] + m["bbox_norm"][2] for m in right_m) - min(m["bbox_norm"][0] for m in right_m), 5),
                    round(max(m["bbox_norm"][1] + m["bbox_norm"][3] for m in right_m) - min(m["bbox_norm"][1] for m in right_m), 5),
                ]
                for li, ml in enumerate(merged_lines[:18]):
                    in_r = ml["bbox_norm"][0] >= 0.46
                    subs.append(
                        SubElementBox(
                            sub_id=f"{step_id}_ln{li + 1:02d}",
                            kind="code_line" if is_code else "paragraph",
                            text=ml["text"][:180],
                            bbox_norm=[round(v, 5) for v in ml["bbox_norm"]],
                            parent_step_id=step_id,
                            outer_block_id="block_s0_right" if in_r else "block_s0_left",
                            outer_block_bbox_norm=list(r_bb if in_r else l_bb),
                            paragraph_idx=li,
                            bbox_source="pdf_line_pixel_verified",
                        )
                    )
                return subs
            ox0 = min(m["bbox_norm"][0] for m in merged_lines)
            oy0 = min(m["bbox_norm"][1] for m in merged_lines)
            ox1 = max(m["bbox_norm"][0] + m["bbox_norm"][2] for m in merged_lines)
            oy1 = max(m["bbox_norm"][1] + m["bbox_norm"][3] for m in merged_lines)
            ob_bbox = [round(ox0, 5), round(oy0, 5), round(max(0.02, ox1 - ox0), 5), round(max(0.02, oy1 - oy0), 5)]

        for li, ml in enumerate(merged_lines[:18]):
            l_ob_id, l_ob_bb = (ob_id, list(ob_bbox)) if step_id == "step_00" else _owner_block_for_box(ml["bbox_norm"])
            subs.append(
                SubElementBox(
                    sub_id=f"{step_id}_ln{li + 1:02d}",
                    kind="code_line" if is_code else "paragraph",
                    text=ml["text"][:180],
                    bbox_norm=[round(v, 5) for v in ml["bbox_norm"]],
                    parent_step_id=step_id,
                    outer_block_id=l_ob_id,
                    outer_block_bbox_norm=l_ob_bb,
                    paragraph_idx=li,
                    bbox_source="pdf_line_pixel_verified",
                )
            )
        return subs

    return [
        SubElementBox(
            sub_id=f"{step_id}_main",
            kind=shapes_in_step[0].kind if shapes_in_step else "shape",
            text=" ".join(s.text for s in shapes_in_step if s.text)[:160],
            bbox_norm=list(step_bbox),
            parent_step_id=step_id,
            outer_block_id=ob_id,
            outer_block_bbox_norm=list(ob_bbox),
            bbox_source="pixel_diff",
        )
    ]


# ---------------------------------------------------------------------------
# Main Deck Analyzer (One Batch LibreOffice Pass + Ground-Truth SSIM Verification)
# ---------------------------------------------------------------------------


def analyze_and_render_deck_states(
    pptx_path: Path | str,
    *,
    out_dir: Path | str,
    dev_root: Path | str,
    max_slides: int | None = None,
    target_h: int = 1080,
) -> list[SlideRevealPlan]:
    """Analyze every visible slide (up to max_slides), batch-render real-BG cumulative states,
    extract exact sub-element bboxes, and enforce hard Ground-Truth SSIM verification per page.
    """
    src_p = Path(pptx_path)
    out_p = Path(out_dir)
    dev_p = Path(dev_root)
    states_dir = out_p / "states"
    states_dir.mkdir(parents=True, exist_ok=True)

    # 1. Read presentation slide order, dimensions, layout placeholders, and theme color map
    theme_map = parse_theme_color_map(src_p)
    visible_slides: list[tuple[int, str, bytes, dict[str, list[float]], int]] = []
    omml_patched_slides: dict[str, bytes] = {}
    with zipfile.ZipFile(src_p, "r") as z:
        pres = ET.fromstring(z.read("ppt/presentation.xml"))
        rels = ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
        rid_to_target = {r.attrib["Id"]: r.attrib["Target"] for r in rels if "Id" in r.attrib and "Target" in r.attrib}
        sz = pres.find(f"{{{P_NS}}}sldSz")
        sw = int(sz.attrib["cx"]) if sz is not None else 9144000
        sh = int(sz.attrib["cy"]) if sz is not None else 6858000

        sldIdLst = pres.find(f"{{{P_NS}}}sldIdLst")
        vis_idx = 0
        if sldIdLst is not None:
            for sldId in sldIdLst:
                rid = sldId.attrib.get(f"{{{R_NS}}}id", "")
                tgt = rid_to_target.get(rid, "").lstrip("/")
                if not tgt:
                    continue
                zip_path = tgt if tgt.startswith("ppt/") else f"ppt/{tgt}"
                if zip_path not in z.namelist():
                    continue
                raw_xml = z.read(zip_path)
                s_root = ET.fromstring(raw_xml)
                if s_root.attrib.get("show") == "0":
                    continue
                vis_idx += 1
                lph = _load_layout_placeholder_bboxes(z, zip_path, sw, sh)
                xml_bytes, omml_cnt = expand_inline_omml_in_slide_xml(raw_xml)
                xml_bytes, ovf_cnt = repair_singleline_textbox_overflow_in_slide_xml(xml_bytes, sw=sw)
                if omml_cnt > 0 or ovf_cnt > 0:
                    omml_patched_slides[zip_path] = xml_bytes
                visible_slides.append((vis_idx, zip_path, xml_bytes, lph, omml_cnt))
                if max_slides is not None and vis_idx >= max_slides:
                    break

    ar = sw / float(max(1, sh))
    canvas_h = int(target_h)
    canvas_w = int(round(canvas_h * ar))
    canvas_w += canvas_w % 2  # keep even for H.264

    # 2. Export original PPTX directly through LibreOffice as immutable Ground Truth!
    #    (Only when inline <a14:m> OMML tags exist that LibreOffice 7.3 drops, apply the read-only OMML display pass.)
    orig_pdf_dir = out_p / "orig_pdf"
    orig_copy = orig_pdf_dir / "source_unmodified.pptx"
    orig_pdf_dir.mkdir(parents=True, exist_ok=True)
    import shutil
    if omml_patched_slides:
        with zipfile.ZipFile(src_p, "r") as zin, zipfile.ZipFile(orig_copy, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                zout.writestr(item, omml_patched_slides.get(item.filename, zin.read(item.filename)))
    else:
        shutil.copy2(src_p, orig_copy)
    orig_pdf = convert_pptx_to_pdf(orig_copy, orig_pdf_dir, dev_p)

    orig_imgs, orig_pdf_lines = render_pdf_pages_to_rgb(orig_pdf, canvas_w, canvas_h, extract_text_lines=True)

    # 3. Plan cumulative states for every visible slide and pack ALL states into ONE batch PPTX!
    batch_specs: list[tuple[str, bytes]] = []
    slide_blueprints: list[dict[str, Any]] = []

    for slide_num, zip_path, xml_bytes, lph, omml_cnt in visible_slides:
        s_root = ET.fromstring(xml_bytes)
        shapes, child_to_top = _collect_top_level_shapes(s_root, sw, sh, layout_ph_bboxes=lph)
        shape_by_id = {s.xml_id: s for s in shapes}
        title_text = ""
        for s in shapes:
            if s.placeholder_type in ("title", "ctrTitle") and s.text:
                title_text = s.text
                break
        if not title_text:
            for s in shapes:
                if s.is_chrome and s.text and s.bbox_norm[1] < 0.25:
                    title_text = s.text
                    break
        if not title_text and shapes:
            title_text = next((s.text[:80] for s in shapes if s.text), f"Slide {slide_num}")

        # Determine light/dark theme from ground-truth orig_ref_png perimeter
        orig_rgb = orig_imgs[slide_num - 1] if (slide_num - 1) < len(orig_imgs) else np.full((canvas_h, canvas_w, 3), 255, dtype=np.uint8)
        perim = np.concatenate(
            [orig_rgb[:24, :, :].reshape(-1, 3), orig_rgb[-24:, :, :].reshape(-1, 3), orig_rgb[:, :24, :].reshape(-1, 3), orig_rgb[:, -24:, :].reshape(-1, 3)],
            axis=0,
        )
        med_luma = float(np.median(0.299 * perim[:, 0] + 0.587 * perim[:, 1] + 0.114 * perim[:, 2]))
        is_dark = med_luma < 115.0

        # Parse native <p:timing>
        native_acts, deg_notes = _parse_native_timing(s_root, child_to_top)
        if omml_cnt > 0:
            deg_notes.append(f"lo73_inline_omml_expanded:{omml_cnt}")
        entr_acts = [a for a in native_acts if a.preset_class != "exit"]
        has_native = len(entr_acts) > 0

        # Build cumulative state mutation plans
        step_defs: list[dict[str, Any]] = []
        state0_hide_shapes: set[str] = set()
        state0_vis_paras: dict[str, set[int]] = {}
        state0_vis_rows: dict[str, set[int]] = {}
        has_native_exit = any(a.preset_class == "exit" for a in native_acts)

        if has_native:
            # Identify every shape or paragraph controlled by native entrance animations
            animated_whole_shapes: set[str] = set()
            animated_para_shapes: dict[str, set[int]] = {}
            for a in entr_acts:
                if a.p_range is not None:
                    animated_para_shapes.setdefault(a.spid, set()).update(range(a.p_range[0], a.p_range[1] + 1))
                else:
                    animated_whole_shapes.add(a.spid)

            # State 0 hides all animated entrance targets (everything else is persistent backdrop!)
            state0_hide_shapes = set(animated_whole_shapes)
            for spid, anim_ps in animated_para_shapes.items():
                sh_info = shape_by_id.get(spid)
                if sh_info is not None:
                    all_p = {pi for pi, _ in sh_info.paragraphs}
                    state0_vis_paras[spid] = all_p - anim_ps

            # Group native actions by click_group (merging if > 10 clicks so pacing stays clean)
            grouped: list[list[_NativeAction]] = []
            for a in native_acts:
                if grouped and grouped[-1][0].click_group == a.click_group:
                    grouped[-1].append(a)
                else:
                    grouped.append([a])
            if len(grouped) > 10:
                # Merge adjacent small groups into <= 9 cumulative native steps while keeping exact order
                bucket_sz = math.ceil(len(grouped) / 9.0)
                merged_g: list[list[_NativeAction]] = []
                for i in range(0, len(grouped), bucket_sz):
                    flat: list[_NativeAction] = []
                    for g in grouped[i : i + bucket_sz]:
                        flat.extend(g)
                    merged_g.append(flat)
                grouped = merged_g

            # If a click step runs a motion-path (`path`) on shape X (which cannot be rendered mid-flight in static PDF)
            # AND the very next click immediately exits X to replace it with a completed line/shape Y, also reveal Y and
            # exit X cleanly at the path step so the viewer sees the completed stroke with a SINGLE cursor (no twin cursors!).
            for ci_g in range(len(grouped) - 1):
                path_spids = {a.spid for a in grouped[ci_g] if a.preset_class == "path"}
                if not path_spids:
                    continue
                nxt_g = grouped[ci_g + 1]
                exits_same = any(a.preset_class == "exit" and a.spid in path_spids for a in nxt_g)
                if exits_same:
                    # Collect entr shapes first, then exit path_spids LAST so exit is not undone by an earlier path action!
                    entr_adds = [
                        a_n
                        for a_n in nxt_g
                        if a_n.preset_class == "entr"
                        and (shape_by_id.get(child_to_top.get(a_n.spid, a_n.spid)) is not None)
                        and (not shape_by_id[child_to_top.get(a_n.spid, a_n.spid)].text)
                    ]
                    exit_adds = [a_n for a_n in nxt_g if a_n.preset_class == "exit" and a_n.spid in path_spids]
                    grouped[ci_g].extend(entr_adds)
                    grouped[ci_g].extend(exit_adds)

            cur_hide = set(state0_hide_shapes)
            cur_vis_p = {k: set(v) for k, v in state0_vis_paras.items()}
            for gi, g_acts in enumerate(grouped, start=1):
                touched_spids: list[str] = []
                touched_prgs: list[tuple[str, int, int]] = []
                dom_eff = g_acts[0].effect_type
                dom_dir = g_acts[0].direction
                g_deg = "; ".join(sorted({a.degraded_note for a in g_acts if a.degraded_note}))

                for a in g_acts:
                    if a.spid not in touched_spids:
                        touched_spids.append(a.spid)
                    if a.preset_class == "exit":
                        cur_hide.add(a.spid)
                        dom_eff = "exit"
                    elif a.preset_class == "path":
                        # Only keep visible if not explicitly exited later in the same click group!
                        if not any(x.preset_class == "exit" and x.spid == a.spid for x in g_acts):
                            cur_hide.discard(a.spid)
                    elif a.p_range is not None:
                        cur_vis_p.setdefault(a.spid, set()).update(range(a.p_range[0], a.p_range[1] + 1))
                        touched_prgs.append((a.spid, a.p_range[0], a.p_range[1]))
                    else:
                        # Respect OOXML `afterEffect="1"` exit in the same click group (transient entrance shape)
                        if not any(x.preset_class == "exit" and x.spid == a.spid for x in g_acts):
                            cur_hide.discard(a.spid)

                # Gather text & kind from touched shapes/paragraphs
                t_shapes = [shape_by_id[child_to_top.get(sid, sid)] for sid in touched_spids if child_to_top.get(sid, sid) in shape_by_id]
                texts: list[str] = []
                if touched_prgs:
                    for sid, pst, pend in touched_prgs:
                        si = shape_by_id.get(sid)
                        if si:
                            texts.extend(pt for pi, pt in si.paragraphs if pst <= pi <= pend)
                else:
                    texts.extend(s.text for s in t_shapes if s.text)
                step_kind = t_shapes[0].kind if t_shapes else "text_block"
                step_defs.append(
                    {
                        "step_index": gi,
                        "source_mode": "native_timing",
                        "effect_type": dom_eff,
                        "effect_direction": dom_dir,
                        "xml_sp_ids": touched_spids,
                        "paragraph_ranges": touched_prgs,
                        "table_row_ranges": [],
                        "hide_shapes": set(cur_hide),
                        "vis_paras": {k: set(v) for k, v in cur_vis_p.items()},
                        "vis_rows": {},
                        "text": " ".join(texts).strip(),
                        "kind": step_kind,
                        "shapes": t_shapes,
                        "degraded_reason": g_deg,
                    }
                )
        else:
            # Static slide: universal reading-order progressive decomposition (3-7 coarse steps)
            content_shapes = _sort_reading_order([s for s in shapes if not s.is_chrome])
            # Identify small empty overlay frames inside a table FIRST (e.g. green cell callout frames < 0.01 area!)
            # so they are NEVER left unhidden on State 0 floating over empty white space!
            all_table_shapes = [s for s in content_shapes if s.kind == "table"]
            table_overlay_ids: set[str] = set()
            attached_to_table: dict[str, list[_XmlShapeInfo]] = {}
            for sh_c in content_shapes:
                if sh_c.text or sh_c.kind in ("table", "figure", "group"):
                    continue
                bx, by, bw, bh = sh_c.bbox_norm
                if bw < 0.015 or bh < 0.015:
                    continue
                bcx, bcy = bx + 0.5 * bw, by + 0.5 * bh
                for ts in all_table_shapes:
                    tx, ty, tw, th = ts.bbox_norm
                    if (tx - 0.02) <= bcx <= (tx + tw + 0.02) and (ty - 0.02) <= bcy <= (ty + th + 0.02) and (bw * bh) < 0.25 * (tw * th):
                        attached_to_table.setdefault(ts.xml_id, []).append(sh_c)
                        table_overlay_ids.add(sh_c.xml_id)
                        break

            # Filter out tiny empty decorative lines/shapes (< 0.01 area and no text), EXCEPT table overlays we tracked!
            meaningful = [
                s
                for s in content_shapes
                if s.text
                or s.kind in ("figure", "table", "group", "formula")
                or (s.bbox_norm[2] * s.bbox_norm[3] >= 0.01)
                or (s.xml_id in table_overlay_ids)
            ]
            if not meaningful and content_shapes:
                meaningful = content_shapes

            # Also identify empty decorative backdrop rectangles enclosing a picture (e.g. Einstein card container in Texas p6)!
            pic_shapes = [s for s in meaningful if s.kind == "figure"]
            attached_to_pic: dict[str, list[_XmlShapeInfo]] = {}
            absorbed_ids: set[str] = set(table_overlay_ids)
            for sh_c in meaningful:
                if sh_c.xml_id in absorbed_ids or sh_c.text or sh_c.kind in ("table", "figure", "group"):
                    continue
                bx, by, bw, bh = sh_c.bbox_norm
                # Empty container rectangle enclosing a picture -> reveal WITH that picture (never pop in empty 8s early!)
                for ps in pic_shapes:
                    px, py, pw, ph = ps.bbox_norm
                    pcx, pcy = px + 0.5 * pw, py + 0.5 * ph
                    if (bx - 0.02) <= pcx <= (bx + bw + 0.02) and (by - 0.02) <= pcy <= (by + bh + 0.02) and (bw * bh) >= (pw * ph) * 1.1:
                        attached_to_pic.setdefault(ps.xml_id, []).append(sh_c)
                        absorbed_ids.add(sh_c.xml_id)
                        break

            # Build atomic reveal units: split big multi-paragraph textboxes & multi-row tables naturally
            atomic_units: list[dict[str, Any]] = []
            for sh_info in meaningful:
                if sh_info.xml_id in absorbed_ids:
                    continue
                if sh_info.kind == "table" and len(sh_info.table_rows) >= 4:
                    # If overlay highlight frames sit inside this table, reveal table + frames together in ONE clean step
                    # so callout boxes NEVER float over unrevealed blank rows!
                    if sh_info.xml_id in attached_to_table:
                        atomic_units.append({"type": "whole_shape", "shape": sh_info, "text": sh_info.text})
                        for ov_sh in attached_to_table[sh_info.xml_id]:
                            atomic_units.append({"type": "whole_shape", "shape": ov_sh, "text": ov_sh.text, "attach_prev": True})
                    else:
                        n_rows = len(sh_info.table_rows)
                        chunk_sz = max(2, math.ceil((n_rows - 1) / 3.0))
                        atomic_units.append(
                            {"type": "table_rows", "shape": sh_info, "rows": [0], "text": sh_info.table_rows[0][1]}
                        )
                        for r0 in range(1, n_rows, chunk_sz):
                            r_ids = list(range(r0, min(n_rows, r0 + chunk_sz)))
                            r_txt = " ; ".join(sh_info.table_rows[r][1] for r in r_ids if sh_info.table_rows[r][1])
                            atomic_units.append({"type": "table_rows", "shape": sh_info, "rows": r_ids, "text": r_txt})
                elif sh_info.kind in ("text_block", "code_block", "formula") and len(sh_info.paragraphs) >= 3 and len(meaningful) <= 6:
                    # Never split a narrow short multi-line label (e.g. "Red- / tailed / Hawk") into separate steps!
                    total_chars = sum(len(pt) for _, pt in sh_info.paragraphs)
                    if sh_info.bbox_norm[2] < 0.14 and total_chars <= 40:
                        atomic_units.append({"type": "whole_shape", "shape": sh_info, "text": sh_info.text})
                        continue
                    # First merge consecutive non-empty paragraphs that form ONE logical sentence/quote block
                    # (consecutive orig_p_idx with no empty-line gap OR trailing line without terminal punctuation)
                    logical_blocks: list[list[tuple[int, str]]] = []
                    for pi, pt in sh_info.paragraphs:
                        if not logical_blocks:
                            logical_blocks.append([(pi, pt)])
                            continue
                        prev_pi, prev_pt = logical_blocks[-1][-1]
                        no_blank_gap = (pi == prev_pi + 1)
                        prev_open_sentence = not bool(re.search(r"[\.\!\?\:\。\！\？\”\"']\s*$", prev_pt.strip()))
                        if no_blank_gap and (prev_open_sentence or (sh_info.kind == "text_block" and not re.match(r"^[•●\-–—\*0-9]", pt.strip()))):
                            logical_blocks[-1].append((pi, pt))
                        else:
                            logical_blocks.append([(pi, pt)])
                    n_b = len(logical_blocks)
                    n_chunks = min(4, max(2, math.ceil(n_b / 3.0))) if sh_info.kind == "code_block" else min(5, n_b)
                    b_sz = max(1, math.ceil(n_b / float(max(1, n_chunks))))
                    for i0 in range(0, n_b, b_sz):
                        sub_ps = [pair for blk in logical_blocks[i0 : i0 + b_sz] for pair in blk]
                        atomic_units.append(
                            {
                                "type": "para_chunk",
                                "shape": sh_info,
                                "para_indices": [pi for pi, _ in sub_ps],
                                "text": " ".join(pt for _, pt in sub_ps),
                            }
                        )
                else:
                    atomic_units.append({"type": "whole_shape", "shape": sh_info, "text": sh_info.text})
                    if sh_info.xml_id in attached_to_pic:
                        for bg_sh in attached_to_pic[sh_info.xml_id]:
                            atomic_units.append({"type": "whole_shape", "shape": bg_sh, "text": bg_sh.text, "attach_prev": True})

            # Group atomic units (honoring attach_prev bindings first, then balancing to <= 7 coarse steps)
            grouped_units: list[list[dict[str, Any]]] = []
            for u in atomic_units:
                if u.get("attach_prev") and grouped_units:
                    grouped_units[-1].append(u)
                else:
                    grouped_units.append([u])
            if len(grouped_units) > 7:
                b_sz = math.ceil(len(grouped_units) / 6.0)
                grouped_units = [
                    [u for sub in grouped_units[i : i + b_sz] for u in sub]
                    for i in range(0, len(grouped_units), b_sz)
                ]

            state0_hide_shapes = {s.xml_id for s in meaningful}
            cur_hide = set(state0_hide_shapes)
            cur_vis_p: dict[str, set[int]] = {}
            cur_vis_r: dict[str, set[int]] = {}

            for gi, ulist in enumerate(grouped_units, start=1):
                sp_ids: list[str] = []
                prgs: list[tuple[str, int, int]] = []
                trgs: list[tuple[str, int, int]] = []
                u_shapes: list[_XmlShapeInfo] = []
                texts: list[str] = []
                for u in ulist:
                    si: _XmlShapeInfo = u["shape"]
                    if si.xml_id not in sp_ids:
                        sp_ids.append(si.xml_id)
                        u_shapes.append(si)
                    if u["text"]:
                        texts.append(u["text"])
                    if u["type"] == "whole_shape":
                        cur_hide.discard(si.xml_id)
                    elif u["type"] == "para_chunk":
                        cur_hide.discard(si.xml_id)
                        cur_vis_p.setdefault(si.xml_id, set()).update(u["para_indices"])
                        prgs.append((si.xml_id, min(u["para_indices"]), max(u["para_indices"])))
                    elif u["type"] == "table_rows":
                        cur_hide.discard(si.xml_id)
                        cur_vis_r.setdefault(si.xml_id, set()).update(u["rows"])
                        trgs.append((si.xml_id, min(u["rows"]), max(u["rows"])))

                # Final step MUST have ZERO remaining hidden shapes or partial hides (guarantees State K == orig_ref!)
                if gi == len(grouped_units):
                    cur_hide = set()
                    cur_vis_p = {}
                    cur_vis_r = {}

                dom_kind = u_shapes[0].kind if u_shapes else "text_block"
                eff = "wipe" if dom_kind in ("text_block", "code_block", "table") else "fade"
                step_defs.append(
                    {
                        "step_index": gi,
                        "source_mode": "static_reading_order",
                        "effect_type": eff,
                        "effect_direction": "l" if eff == "wipe" else "",
                        "xml_sp_ids": sp_ids,
                        "paragraph_ranges": prgs,
                        "table_row_ranges": trgs,
                        "hide_shapes": set(cur_hide),
                        "vis_paras": {k: set(v) for k, v in cur_vis_p.items()},
                        "vis_rows": {k: set(v) for k, v in cur_vis_r.items()},
                        "text": " ".join(texts).strip(),
                        "kind": dom_kind,
                        "shapes": u_shapes,
                        "degraded_reason": "",
                    }
                )

        # Register State 0 and all Step states into the single deck-wide batch PPTX!
        s0_xml = mutate_slide_xml_for_state(
            xml_bytes,
            hide_shape_ids=state0_hide_shapes,
            visible_para_indices=state0_vis_paras or None,
            visible_table_rows=state0_vis_rows or None,
        )
        s0_pos = len(batch_specs)
        batch_specs.append((zip_path, s0_xml))

        step_positions: list[tuple[dict[str, Any], int, int | None, int | None]] = []
        all_shape_ids_on_slide = {s.xml_id for s in shapes}
        for sd in step_defs:
            st_xml = mutate_slide_xml_for_state(
                xml_bytes,
                hide_shape_ids=sd["hide_shapes"],
                visible_para_indices=sd["vis_paras"] or None,
                visible_table_rows=sd["vis_rows"] or None,
            )
            st_pos = len(batch_specs)
            batch_specs.append((zip_path, st_xml))

            # Dual-BG RGBA sprite fallback ONLY for native `fly` steps (with explicit theme color pinning!)
            b_pos = w_pos = None
            if sd["effect_type"] == "fly" and sd["xml_sp_ids"]:
                keep_set = {child_to_top.get(sid, sid) for sid in sd["xml_sp_ids"]}
                hide_others = all_shape_ids_on_slide - keep_set
                pin_map = dict(theme_map)
                if is_dark:
                    pin_map["default_tx"] = theme_map.get("lt1", "FFFFFF")
                b_xml = mutate_slide_xml_for_state(xml_bytes, hide_shape_ids=hide_others, force_bg_hex="000000", pin_text_hex_map=pin_map)
                w_xml = mutate_slide_xml_for_state(xml_bytes, hide_shape_ids=hide_others, force_bg_hex="FFFFFF", pin_text_hex_map=pin_map)
                b_pos = len(batch_specs)
                batch_specs.append((zip_path, b_xml))
                w_pos = len(batch_specs)
                batch_specs.append((zip_path, w_xml))

            step_positions.append((sd, st_pos, b_pos, w_pos))

        # For native slides with exit animations, also include a union-state (all entrances visible) to check ground truth!
        union_pos = None
        if has_native_exit:
            u_xml = mutate_slide_xml_for_state(xml_bytes, hide_shape_ids=set())
            union_pos = len(batch_specs)
            batch_specs.append((zip_path, u_xml))

        slide_blueprints.append(
            {
                "slide_num": slide_num,
                "zip_path": zip_path,
                "title_text": title_text,
                "is_dark": is_dark,
                "has_native": has_native,
                "degraded_notes": deg_notes,
                "s0_pos": s0_pos,
                "step_positions": step_positions,
                "union_pos": union_pos,
                "all_shapes": shapes,
                "state0_hide_shapes": state0_hide_shapes,
            }
        )

    # 4. Run ONE single LibreOffice conversion for the entire deck's cumulative states!
    batch_dir = out_p / "batch_states"
    batch_pptx = batch_dir / "deck_states_batch.pptx"
    build_batch_state_pptx(src_p, batch_specs, batch_pptx)
    batch_pdf = convert_pptx_to_pdf(batch_pptx, batch_dir, dev_p, timeout_s=600)
    batch_imgs, _ = render_pdf_pages_to_rgb(batch_pdf, canvas_w, canvas_h, extract_text_lines=False)

    # 5. Assemble SlideRevealPlans, measure exact pixel bboxes & fine sub-elements, enforce Ground-Truth SSIM Gate!
    plans: list[SlideRevealPlan] = []
    for bp in slide_blueprints:
        snum = bp["slide_num"]
        orig_rgb = orig_imgs[snum - 1]
        pdf_lines = orig_pdf_lines[snum - 1] if (snum - 1) < len(orig_pdf_lines) else []
        orig_ref_p = states_dir / f"slide_{snum:02d}_orig_ref.png"
        Image.fromarray(orig_rgb).save(orig_ref_p)

        s0_rgb = batch_imgs[bp["s0_pos"]]
        s0_p = states_dir / f"slide_{snum:02d}_state_00.png"
        Image.fromarray(s0_rgb).save(s0_p)

        steps_out: list[RevealStep] = []
        prev_rgb = s0_rgb
        # Extract step sub-elements: if a step contains BOTH a large picture/group AND an empty backdrop box
        # (e.g. Einstein portrait + container box), exclude pre-existing text lines from earlier steps so the
        # figure step exposes its figure/picture bbox cleanly!
        for sd, st_pos, b_pos, w_pos in bp["step_positions"]:
            si = sd["step_index"]
            st_rgb = batch_imgs[st_pos]
            diff_mask = np.max(np.abs(st_rgb.astype(np.int16) - prev_rgb.astype(np.int16)), axis=2) > 12
            fallback_bb = sd["shapes"][0].bbox_norm if sd["shapes"] else [0.05, 0.15, 0.90, 0.75]
            meas_bb, delta_px = _bbox_from_diff_mask(diff_mask, fallback_bb)

            # Skip pure no-op / sub-threshold empty steps (< 60px) whenever not an explicit exit animation
            if delta_px < 60 and sd["effect_type"] != "exit":
                continue

            step_id = f"step_{len(steps_out) + 1:02d}"
            st_p = states_dir / f"slide_{snum:02d}_{step_id}.png"
            Image.fromarray(st_rgb).save(st_p)

            sprite_p_str = ""
            if b_pos is not None and w_pos is not None:
                rgba = extract_dual_bg_rgba(batch_imgs[b_pos], batch_imgs[w_pos])
                sp_p = states_dir / f"slide_{snum:02d}_{step_id}_sprite.png"
                Image.fromarray(rgba).save(sp_p)
                sprite_p_str = str(sp_p)

            t_slice = sd["table_row_ranges"][0] if sd["table_row_ranges"] else None
            # For pure picture/figure steps (even with an attached empty backdrop box behind an earlier line of text),
            # expose the picture's own clean bbox instead of stealing an already-revealed text line!
            pic_only_shapes = [s for s in sd["shapes"] if s.kind == "figure"]
            if pic_only_shapes and all((s.kind == "figure" or not s.text) for s in sd["shapes"]):
                sub_els = [
                    SubElementBox(
                        sub_id=f"{step_id}_main",
                        kind="figure",
                        text="",
                        bbox_norm=list(pic_only_shapes[0].bbox_norm),
                        parent_step_id=step_id,
                        outer_block_id=f"block_{pic_only_shapes[0].xml_id}",
                        outer_block_bbox_norm=list(pic_only_shapes[0].bbox_norm),
                        bbox_source="xml_picture",
                    )
                ]
            else:
                sub_els = _build_fine_sub_elements(step_id, meas_bb, pdf_lines, sd["shapes"], t_slice, orig_rgb=orig_rgb, diff_mask=diff_mask)

            steps_out.append(
                RevealStep(
                    step_id=step_id,
                    step_index=len(steps_out) + 1,
                    source_mode=sd["source_mode"],
                    effect_type=sd["effect_type"],
                    effect_direction=sd["effect_direction"],
                    xml_sp_ids=sd["xml_sp_ids"],
                    paragraph_ranges=sd["paragraph_ranges"],
                    table_row_ranges=sd["table_row_ranges"],
                    text=sd["text"],
                    kind=sd["kind"],
                    bbox_norm=meas_bb,
                    sub_elements=sub_els,
                    state_png_path=str(st_p),
                    sprite_rgba_path=sprite_p_str,
                    degraded_reason=sd["degraded_reason"],
                    delta_pixels=delta_px,
                )
            )
            prev_rgb = st_rgb

        # Hard Ground-Truth SSIM / MAE Check: Final state (or union state for exit slides) vs unmodified orig_ref.png!
        if bp["union_pos"] is not None:
            check_rgb = batch_imgs[bp["union_pos"]]
        elif steps_out:
            check_rgb = np.array(Image.open(steps_out[-1].state_png_path).convert("RGB"), dtype=np.uint8)
        else:
            check_rgb = s0_rgb

        ssim_v, mae_v, ch_r = compute_ssim_and_mae(check_rgb, orig_rgb)
        base_viols: list[str] = []
        if ssim_v < 0.985:
            base_viols.append(f"base_final_vs_orig_ssim_low:{ssim_v:.4f}")
        if mae_v > 3.5:
            base_viols.append(f"base_final_vs_orig_mae_high:{mae_v:.2f}")
        if ch_r > 0.015:
            base_viols.append(f"base_final_vs_orig_changed_ratio_high:{ch_r:.4f}")

        # Extract fine-grained sub-elements on persistent State 0 content (e.g., code lines in Stanford p7,
        # or static event definitions in UW p15) so Visual Cues can highlight them accurately too!
        step_covered_y = [(st.bbox_norm[1], st.bbox_norm[1] + st.bbox_norm[3], st.bbox_norm[0], st.bbox_norm[0] + st.bbox_norm[2]) for st in steps_out]
        s0_pdf_lines = []
        for ln in pdf_lines:
            lx, ly, lw, lh = ln["bbox_norm"]
            lcx, lcy = lx + 0.5 * lw, ly + 0.5 * lh
            if lcy < 0.14 or lcy > 0.90:
                continue  # skip header/title/footer
            # Keep lines that are ALREADY visible on State 0 (outside later step bboxes or present in s0_rgb)
            x0p = max(0, min(canvas_w - 1, int(lx * canvas_w)))
            y0p = max(0, min(canvas_h - 1, int(ly * canvas_h)))
            x1p = max(x0p + 1, min(canvas_w, int((lx + lw) * canvas_w)))
            y1p = max(y0p + 1, min(canvas_h, int((ly + lh) * canvas_h)))
            s0_patch = s0_rgb[y0p:y1p, x0p:x1p]
            orig_patch = orig_rgb[y0p:y1p, x0p:x1p]
            # Verify the line is BOTH matching orig_ref AND actually has visible foreground ink on State 0
            # (prevents hidden shapes later covered by an opaque graphic from matching white==white as State 0 text!)
            s0_gray = 0.299 * s0_patch[:, :, 0] + 0.587 * s0_patch[:, :, 1] + 0.114 * s0_patch[:, :, 2]
            has_s0_ink = int(np.sum(np.abs(s0_gray - float(np.median(s0_gray))) > 32.0)) >= 12
            if has_s0_ink and float(np.mean(np.abs(s0_patch.astype(np.float32) - orig_patch.astype(np.float32)))) < 8.0:
                s0_pdf_lines.append(ln)
        s0_code_markers = ("function ", "def ", "let ", "const ", "var ", "return ", "};", ");", "add(", "Listener")
        s0_is_code = sum(1 for ln in s0_pdf_lines if any(m in ln["text"] for m in s0_code_markers)) >= 2
        s0_subs = _build_fine_sub_elements(
            "step_00",
            [0.02, 0.14, 0.96, 0.76],
            s0_pdf_lines,
            [_XmlShapeInfo("s0", "sp", "s0", 0, [0.02, 0.14, 0.96, 0.76], "", False, "", [], [], [], "code_block" if s0_is_code else "text_block")],
            None,
            orig_rgb=orig_rgb,
        ) if s0_pdf_lines else []

        # Collect complex figures/diagrams (both State 0 persistent figures and revealed figure steps)
        # so Gemini Helium can localize semantic sub-modules on bitmap flowcharts/diagrams cleanly!
        figure_crops: list[dict[str, Any]] = []
        s0_hidden = bp.get("state0_hide_shapes", set())
        for sh_i in bp.get("all_shapes", []):
            if sh_i.is_chrome or sh_i.xml_id in s0_hidden:
                continue
            if sh_i.kind in ("figure", "group") and sh_i.bbox_norm[2] >= 0.22 and sh_i.bbox_norm[3] >= 0.20 and (sh_i.bbox_norm[2] * sh_i.bbox_norm[3]) >= 0.075:
                fx0, fy0 = max(0, int(sh_i.bbox_norm[0] * canvas_w)), max(0, int(sh_i.bbox_norm[1] * canvas_h))
                fx1, fy1 = min(canvas_w, int((sh_i.bbox_norm[0] + sh_i.bbox_norm[2]) * canvas_w)), min(canvas_h, int((sh_i.bbox_norm[1] + sh_i.bbox_norm[3]) * canvas_h))
                if fx1 - fx0 >= 100 and fy1 - fy0 >= 80:
                    crop_p = states_dir / f"slide_{snum:02d}_fig_step_00_{sh_i.xml_id}.png"
                    Image.fromarray(orig_rgb[fy0:fy1, fx0:fx1]).save(crop_p)
                    # Add native group or CV modules immediately onto State 0 if present
                    s0_fig_mods = _build_fine_sub_elements("step_00", sh_i.bbox_norm, [], [sh_i], None, orig_rgb=orig_rgb)
                    has_nat = any(m.kind == "figure_module" for m in s0_fig_mods)
                    if has_nat:
                        for fm in s0_fig_mods:
                            if fm.kind == "figure_module" and fm.sub_id not in {x.sub_id for x in s0_subs}:
                                s0_subs.append(fm)
                    figure_crops.append(
                        {
                            "step_id": "step_00",
                            "outer_block_id": f"block_{sh_i.xml_id}",
                            "crop_png": str(crop_p),
                            "bbox_norm": list(sh_i.bbox_norm),
                            "kind": sh_i.kind,
                            "has_native_group_modules": any(m.bbox_source == "xml_group_child" for m in s0_fig_mods),
                        }
                    )
        for st_obj in steps_out:
            if st_obj.kind in ("figure", "group") and st_obj.bbox_norm[2] >= 0.22 and st_obj.bbox_norm[3] >= 0.20 and (st_obj.bbox_norm[2] * st_obj.bbox_norm[3]) >= 0.075:
                fx0, fy0 = max(0, int(st_obj.bbox_norm[0] * canvas_w)), max(0, int(st_obj.bbox_norm[1] * canvas_h))
                fx1, fy1 = min(canvas_w, int((st_obj.bbox_norm[0] + st_obj.bbox_norm[2]) * canvas_w)), min(canvas_h, int((st_obj.bbox_norm[1] + st_obj.bbox_norm[3]) * canvas_h))
                if fx1 - fx0 >= 100 and fy1 - fy0 >= 80:
                    crop_p = states_dir / f"slide_{snum:02d}_fig_{st_obj.step_id}.png"
                    Image.fromarray(orig_rgb[fy0:fy1, fx0:fx1]).save(crop_p)
                    figure_crops.append(
                        {
                            "step_id": st_obj.step_id,
                            "outer_block_id": f"block_{st_obj.step_id}",
                            "crop_png": str(crop_p),
                            "bbox_norm": list(st_obj.bbox_norm),
                            "kind": st_obj.kind,
                            "has_native_group_modules": any(m.bbox_source == "xml_group_child" for m in st_obj.sub_elements),
                        }
                    )

        plans.append(
            SlideRevealPlan(
                slide_num=snum,
                orig_slide_xml=bp["zip_path"],
                slide_w_emu=sw,
                slide_h_emu=sh,
                canvas_w=canvas_w,
                canvas_h=canvas_h,
                is_dark_theme=bp["is_dark"],
                has_native_timing=bp["has_native"],
                title_text=bp["title_text"],
                orig_ref_png=str(orig_ref_p),
                state0_png=str(s0_p),
                steps=steps_out,
                state0_sub_elements=s0_subs,
                figure_crops=figure_crops,
                degraded_notes=bp["degraded_notes"],
                final_vs_orig_ssim=round(ssim_v, 5),
                final_vs_orig_mae=round(mae_v, 3),
                final_vs_orig_changed_ratio=round(ch_r, 5),
                base_gate_passed=(len(base_viols) == 0),
                base_gate_violations=base_viols,
            )
        )

    # Persist plan manifest for full reproducibility
    (out_p / "deck_reveal_plans.json").write_text(
        json.dumps([p.to_dict() for p in plans], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return plans
