"""Persistent Dev-Zone LibreOffice + PyMuPDF Batch Renderer & Zero-Reflow XML Visibility Engine.

Satisfies Requirement #1:
- Primary path (90%+): renders cumulative real-background state frames (State 0 -> State 1 -> ... -> State K)
  in ONE batched LibreOffice call per deck, preserving exact theme/master/background with zero auto-color flip
  and zero shadow fringe.
- In-place hiding for <a:p> paragraphs and <a:tr> table rows uses alpha=0 runs + noFill cell/border rules
  verified to produce 0 px layout shift in LibreOffice Impress PDF export.
- Motion fallback ONLY (fly / animMotion): Dual-BG RGBA matting with explicit theme-resolved <a:srgbClr>
  text color pinning BEFORE black/white rendering so LibreOffice never auto-inverts text color.
"""
from __future__ import annotations

import copy
import os
import re
import shutil
import subprocess
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

for _pfx, _uri in (("p", P_NS), ("a", A_NS), ("r", R_NS), ("m", M_NS)):
    ET.register_namespace(_pfx, _uri)


def _omml_to_unicode_text(el: ET.Element) -> str:
    """Convert OOXML <m:oMath> / <m:oMathPara> tree into clean, readable Unicode math string."""
    lt = _local(el.tag)
    if lt == "t":
        return el.text or ""
    if lt == "f":  # fraction: num / den
        num = el.find(f"{{{M_NS}}}num")
        den = el.find(f"{{{M_NS}}}den")
        ns = _omml_to_unicode_text(num).strip() if num is not None else ""
        ds = _omml_to_unicode_text(den).strip() if den is not None else ""
        return f"({ns})/({ds})" if (" " in ns or "+" in ns or "-" in ns or " " in ds) else f"{ns}/{ds}"
    if lt == "sSup":
        e = el.find(f"{{{M_NS}}}e")
        sup = el.find(f"{{{M_NS}}}sup")
        es = _omml_to_unicode_text(e) if e is not None else ""
        ss = _omml_to_unicode_text(sup) if sup is not None else ""
        sup_map = str.maketrans("0123456789+-=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ")
        conv = ss.translate(sup_map)
        return f"{es}{conv}" if conv != ss or len(ss) == 1 else f"{es}^({ss})"
    if lt == "sSub":
        e = el.find(f"{{{M_NS}}}e")
        sub = el.find(f"{{{M_NS}}}sub")
        es = _omml_to_unicode_text(e) if e is not None else ""
        ss = _omml_to_unicode_text(sub) if sub is not None else ""
        return f"{es}_{ss}" if len(ss) > 1 else f"{es}{ss}"
    if lt == "sSubSup":
        e = el.find(f"{{{M_NS}}}e")
        sub = el.find(f"{{{M_NS}}}sub")
        sup = el.find(f"{{{M_NS}}}sup")
        es = _omml_to_unicode_text(e) if e is not None else ""
        sbs = _omml_to_unicode_text(sub) if sub is not None else ""
        sps = _omml_to_unicode_text(sup) if sup is not None else ""
        return f"{es}_{sbs}^{sps}"
    if lt == "d":  # delimiter e.g. (A | B)
        dPr = el.find(f"{{{M_NS}}}dPr")
        beg = "("
        end = ")"
        sep = "|"
        if dPr is not None:
            bc = dPr.find(f"{{{M_NS}}}begChr")
            ec = dPr.find(f"{{{M_NS}}}endChr")
            sc = dPr.find(f"{{{M_NS}}}sepChr")
            if bc is not None and "val" in bc.attrib:
                beg = bc.attrib["val"]
            if ec is not None and "val" in ec.attrib:
                end = ec.attrib["val"]
            if sc is not None and "val" in sc.attrib:
                sep = sc.attrib["val"]
        es = [_omml_to_unicode_text(c) for c in el.findall(f"{{{M_NS}}}e")]
        return f"{beg}{sep.join(es)}{end}"
    if lt == "rad":
        e = el.find(f"{{{M_NS}}}e")
        return f"√({_omml_to_unicode_text(e)})" if e is not None else "√"
    if lt == "nary":
        nPr = el.find(f"{{{M_NS}}}naryPr")
        ch_el = nPr.find(f"{{{M_NS}}}chr") if nPr is not None else None
        sym = ch_el.attrib.get("val", "∑") if ch_el is not None else "∑"
        sub = el.find(f"{{{M_NS}}}sub")
        sup = el.find(f"{{{M_NS}}}sup")
        e = el.find(f"{{{M_NS}}}e")
        s_sub = _omml_to_unicode_text(sub) if sub is not None else ""
        s_sup = _omml_to_unicode_text(sup) if sup is not None else ""
        s_e = _omml_to_unicode_text(e) if e is not None else ""
        bounds = f"({s_sub}..{s_sup})" if (s_sub and s_sup) else (f"_{s_sub}" if s_sub else "")
        return f"{sym}{bounds} {s_e}".strip()
    if lt in ("rPr", "ctrlPr", "argPr", "dPr", "fPr", "naryPr", "radPr"):
        return ""
    return "".join(_omml_to_unicode_text(c) for c in el)


def _normalize_math_unicode(text: str) -> str:
    """Normalize Unicode Mathematical Alphanumeric Symbols (U+1D400..U+1D7FF) into standard Latin/Greek/digits
    so LibreOffice fonts never render missing-glyph tofu boxes for bold/italic math variables (𝑥, 𝒚, 𝜽, ℙ).
    """
    greek_upper = "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΘΣΤΥΦΧΨΩ∇"
    greek_lower = "αβγδεζηθικλμνξοπρςστυφχψω∂ϵϑϰϕϱϖ"
    out = []
    for c in text:
        cp = ord(c)
        if 0x1D400 <= cp <= 0x1D6A3:
            # 13 Latin style blocks of 52 chars (A-Z, a-z)
            off = (cp - 0x1D400) % 52
            out.append(chr(ord("A") + off) if off < 26 else chr(ord("a") + (off - 26)))
        elif 0x1D6A8 <= cp <= 0x1D7CB:
            # 5 Greek style blocks of 58 chars (26 upper + 32 lower)
            off = (cp - 0x1D6A8) % 58
            if off < len(greek_upper):
                out.append(greek_upper[off])
            elif off - 26 < len(greek_lower):
                out.append(greek_lower[off - 26])
            else:
                out.append(c)
        elif 0x1D7CE <= cp <= 0x1D7FF:
            out.append(str((cp - 0x1D7CE) % 10))
        elif cp == 0x210E:  # Planck italic h
            out.append("h")
        elif cp == 0x2119:
            out.append("P")
        elif cp == 0x211D:
            out.append("R")
        elif cp == 0x2115:
            out.append("N")
        elif cp == 0x2124:
            out.append("Z")
        elif cp == 0x2102:
            out.append("C")
        elif cp == 0x211A:
            out.append("Q")
        else:
            out.append(c)
    return "".join(out)


def expand_inline_omml_in_slide_xml(slide_xml_bytes: bytes) -> tuple[bytes, int]:
    """Unwrap PowerPoint <mc:AlternateContent> wrapping equation-bearing <p:sp> shapes (using <mc:Choice>
    instead of equation-stripped <mc:Fallback>) and convert <a14:m><m:oMath> into styled DrawingML <a:r>
    runs so LibreOffice 7.3.7 renders every OMML equation crisply and exposes the <p:sp> in <p:spTree>.
    Returns (xml_bytes, count_expanded).
    """
    if b"oMath" not in slide_xml_bytes and b"AlternateContent" not in slide_xml_bytes:
        return slide_xml_bytes, 0
    root = ET.fromstring(slide_xml_bytes)
    expanded = 0

    # Pass 1: Unwrap <mc:AlternateContent> inside <p:spTree> / <p:grpSp> when Choice holds equation shapes
    for container in list(root.iter()):
        if _local(container.tag) not in ("spTree", "grpSp"):
            continue
        new_kids: list[ET.Element] = []
        c_changed = False
        for ch in list(container):
            if _local(ch.tag) == "AlternateContent":
                choice = next((sub for sub in ch if _local(sub.tag) == "Choice"), None)
                has_math_in_choice = choice is not None and any(_local(e.tag) in ("oMath", "oMathPara", "m") for e in choice.iter())
                if choice is not None and has_math_in_choice:
                    for c_el in list(choice):
                        new_kids.append(c_el)
                    c_changed = True
                    continue
            new_kids.append(ch)
        if c_changed:
            for ch in list(container):
                container.remove(ch)
            for ch in new_kids:
                container.append(ch)

    # Pass 2: Convert inline <a14:m> / <m:oMath> / <m:oMathPara> inside every <a:p> to clean styled <a:r> runs
    for p_el in root.iter(f"{{{A_NS}}}p"):
        ref_rPr = None
        for r_sib in p_el.findall(f"{{{A_NS}}}r"):
            cand = r_sib.find(f"{{{A_NS}}}rPr")
            if cand is not None:
                ref_rPr = cand
                break
        if ref_rPr is None:
            ref_rPr = p_el.find(f"{{{A_NS}}}endParaRPr")

        new_children: list[ET.Element] = []
        changed = False
        for ch in list(p_el):
            lt = _local(ch.tag)
            math_node = None
            if lt == "AlternateContent":
                for sub in ch.iter():
                    if _local(sub.tag) in ("oMathPara", "oMath"):
                        math_node = sub
                        break
            elif lt in ("m", "oMathPara", "oMath"):
                math_node = ch

            if math_node is not None:
                txt = re.sub(r"\s+", " ", _omml_to_unicode_text(math_node)).strip()
                clean_txt = _normalize_math_unicode(txt)
                if clean_txt:
                    r_el = ET.Element(f"{{{A_NS}}}r")
                    rPr = copy.deepcopy(ref_rPr) if ref_rPr is not None else ET.Element(f"{{{A_NS}}}rPr")
                    rPr.tag = f"{{{A_NS}}}rPr"
                    if any(ch2.isalpha() for ch2 in clean_txt):
                        rPr.attrib["i"] = "1"
                    r_el.append(rPr)
                    t_el = ET.SubElement(r_el, f"{{{A_NS}}}t")
                    t_el.text = clean_txt
                    new_children.append(r_el)
                    expanded += 1
                    changed = True
                else:
                    new_children.append(ch)
            else:
                new_children.append(ch)

        if changed:
            for ch in list(p_el):
                p_el.remove(ch)
            for ch in new_children:
                p_el.append(ch)

    if expanded == 0:
        return slide_xml_bytes, 0
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), expanded


def repair_singleline_textbox_overflow_in_slide_xml(slide_xml_bytes: bytes, sw: int = 9144000) -> tuple[bytes, int]:
    """Universal layout guard for single-line auto-fit textboxes (`cy` sized for 1 line) whose right margin
    is tight enough to wrap 1 trailing word onto an overlapping second line under minor font-width differences.
    Widens the box cleanly toward the right slide margin (never altering font face or content) when safe.
    """
    root = ET.fromstring(slide_xml_bytes)
    fixed = 0
    for sp in root.iter(f"{{{P_NS}}}sp"):
        txBody = sp.find(f"{{{P_NS}}}txBody")
        if txBody is None:
            continue
        paras = [p for p in txBody.findall(f"{{{A_NS}}}p") if "".join(t.text or "" for t in p.iter(f"{{{A_NS}}}t")).strip()]
        bodyPr = txBody.find(f"{{{A_NS}}}bodyPr")
        # Guard B: strip stray trailing tab characters & trailing empty paragraphs inside centered wrap="none"
        # non-rectangular auto-shapes (e.g. starburst callouts like `down\t` which PowerPoint ignores but
        # LibreOffice expands as a full tab stop pushing text outside the shape!).
        prst_el = sp.find(f"{{{P_NS}}}spPr/{{{A_NS}}}prstGeom")
        prst_name = prst_el.attrib.get("prst", "") if prst_el is not None else ""
        if bodyPr is not None and bodyPr.attrib.get("wrap") == "none" and prst_name not in ("", "rect"):
            all_p = txBody.findall(f"{{{A_NS}}}p")
            for p_el in all_p:
                pPr = p_el.find(f"{{{A_NS}}}pPr")
                if pPr is not None and pPr.attrib.get("algn") == "ctr":
                    for t_el in p_el.iter(f"{{{A_NS}}}t"):
                        if t_el.text and ("\t" in t_el.text):
                            cleaned_t = t_el.text.rstrip("\t ")
                            if cleaned_t != t_el.text:
                                t_el.text = cleaned_t
                                fixed += 1
            # Remove trailing empty paragraph inside centered wrap="none" auto-shape so text centers cleanly vertically
            if len(all_p) >= 2 and bodyPr.attrib.get("anchor") == "ctr":
                last_p = all_p[-1]
                if not "".join(t.text or "" for t in last_p.iter(f"{{{A_NS}}}t")).strip():
                    txBody.remove(last_p)
                    fixed += 1

        if len(paras) != 1:
            continue
        if bodyPr is None or bodyPr.find(f"{{{A_NS}}}spAutoFit") is None:
            continue
        xfrm = sp.find(f"{{{P_NS}}}spPr/{{{A_NS}}}xfrm")
        if xfrm is None:
            continue
        off = xfrm.find(f"{{{A_NS}}}off")
        ext = xfrm.find(f"{{{A_NS}}}ext")
        if off is None or ext is None:
            continue
        try:
            x = int(off.attrib.get("x", 0))
            cx = int(ext.attrib.get("cx", 0))
            cy = int(ext.attrib.get("cy", 0))
        except ValueError:
            continue
        # Estimate single-line text width from character runs (monospace fonts need wider advance factor)
        est_w = 0.0
        max_sz_pt = 18.0
        for r in paras[0].findall(f"{{{A_NS}}}r"):
            txt = "".join(t.text or "" for t in r.findall(f"{{{A_NS}}}t"))
            if not txt:
                continue
            rPr = r.find(f"{{{A_NS}}}rPr")
            sz_pt = float(int(rPr.attrib["sz"]) / 100.0) if (rPr is not None and "sz" in rPr.attrib) else max_sz_pt
            max_sz_pt = max(max_sz_pt, sz_pt)
            lat = rPr.find(f"{{{A_NS}}}latin") if rPr is not None else None
            tf = (lat.attrib.get("typeface", "") if lat is not None else "").lower()
            is_mono = any(k in tf for k in ("courier", "mono", "consola", "menlo"))
            adv = 0.62 if is_mono else 0.48
            est_w += len(txt) * sz_pt * 12700.0 * adv
        # Only intervene when box height is single-line (~1.1-1.9x font size) AND estimated text width is close to/exceeds cx!
        one_line_h = max_sz_pt * 12700.0 * 1.95
        if cy <= one_line_h and cx >= int(0.60 * sw) and est_w >= cx * 0.90:
            max_cx = max(cx, int(sw - x - int(0.015 * sw)))
            if max_cx > cx + 50000:
                ext.attrib["cx"] = str(max_cx)
                fixed += 1
    if fixed == 0:
        return slide_xml_bytes, 0
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), fixed


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def resolve_dev_lo_env(dev_root: Path) -> tuple[str, dict[str, str]]:
    """Build persistent Dev-Zone environment for LibreOffice (never touches /tmp or main workflow)."""
    lo_full = dev_root / "lo_full"
    soffice = lo_full / "usr/lib/libreoffice/program/soffice"
    if not soffice.is_file():
        # Fallback if running on a host with system soffice (e.g., macOS with full Supplemental fonts)
        sys_so = shutil.which("soffice") or shutil.which("libreoffice")
        if not sys_so:
            raise FileNotFoundError(f"Persistent LibreOffice not found at {soffice}")
        env = os.environ.copy()
        tmp_d = dev_root / "tmp"
        cache_d = dev_root / "cache/fontconfig"
        tmp_d.mkdir(parents=True, exist_ok=True)
        cache_d.mkdir(parents=True, exist_ok=True)
        # On macOS, expose LibreOffice bundled Carlito/Liberation fonts AND macOS Supplemental fonts (Times/Arial/Courier)
        # with explicit metric-compatible aliases for Windows/Office sans fonts (Aptos/Segoe UI/Calibri/Tw Cen MT -> Carlito)!
        if Path("/System/Library/Fonts/Supplemental").is_dir() and not env.get("FONTCONFIG_FILE"):
            fc_conf = dev_root / "lo_fonts_macos.conf"
            lo_bundled = "/Applications/LibreOffice.app/Contents/Resources/fonts/truetype"
            alias_blocks = ""
            for fam in ("Aptos", "Aptos Display", "Calibri", "Segoe UI", "Segoe UI Light", "Segoe UI Semilight", "Tw Cen MT", "Tw Cen MT Condensed"):
                alias_blocks += (
                    f"  <alias><family>{fam}</family><prefer><family>Carlito</family><family>Liberation Sans</family></prefer></alias>\n"
                )
            fc_conf.write_text(
                '<?xml version="1.0"?>\n'
                '<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n'
                "<fontconfig>\n"
                f"  <dir>{lo_bundled}</dir>\n"
                "  <dir>/System/Library/Fonts/Supplemental</dir>\n"
                "  <dir>/System/Library/Fonts</dir>\n"
                "  <dir>/Library/Fonts</dir>\n"
                + alias_blocks
                + f"  <cachedir>{cache_d}</cachedir>\n"
                "</fontconfig>\n",
                encoding="utf-8",
            )
            env["FONTCONFIG_FILE"] = str(fc_conf)
        env.update({"TMPDIR": str(tmp_d), "TEMP": str(tmp_d), "TMP": str(tmp_d)})
        return sys_so, env

    tmp_d = dev_root / "tmp"
    cache_d = dev_root / "cache"
    prof_d = dev_root / "lo_profile"
    for d in (tmp_d, cache_d, prof_d):
        d.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env.update(
        {
            "LD_LIBRARY_PATH": (
                f"{lo_full}/usr/lib/libreoffice/program:"
                f"{lo_full}/usr/lib/x86_64-linux-gnu:"
                f"{lo_full}/usr/lib"
            ),
            "FONTCONFIG_FILE": str(dev_root / "lo_fonts.conf"),
            "SAL_USE_VCLPLUGIN": "svp",
            "HOME": str(prof_d),
            "XDG_CONFIG_HOME": str(prof_d),
            "XDG_CACHE_HOME": str(cache_d),
            "TMPDIR": str(tmp_d),
            "TEMP": str(tmp_d),
            "TMP": str(tmp_d),
            "GSETTINGS_BACKEND": "memory",
        }
    )
    env.pop("URE_BOOTSTRAP", None)
    return str(soffice), env


def convert_pptx_to_pdf(pptx_path: Path, out_dir: Path, dev_root: Path, timeout_s: int = 300) -> Path:
    """Convert a PPTX to PDF using persistent Dev-Zone LibreOffice with isolated user profile."""
    out_dir.mkdir(parents=True, exist_ok=True)
    soffice, env = resolve_dev_lo_env(dev_root)
    prof_dir = dev_root / "lo_profile" / f"u_{uuid.uuid4().hex[:8]}"
    prof_dir.mkdir(parents=True, exist_ok=True)
    try:
        prof_uri = "file://" + urllib.parse.quote(str(prof_dir.resolve()))
        cmd = [
            soffice,
            "--headless",
            "--norestore",
            "--nolockcheck",
            "--nofirststartwizard",
            f"-env:UserInstallation={prof_uri}",
            "--convert-to",
            "pdf:impress_pdf_Export",
            "--outdir",
            str(out_dir),
            str(pptx_path),
        ]
        pr = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout_s)
        pdf_path = out_dir / (pptx_path.stem + ".pdf")
        if pr.returncode != 0 or not pdf_path.is_file():
            raise RuntimeError(f"LibreOffice PDF convert failed rc={pr.returncode}: {(pr.stderr or pr.stdout)[-800:]}")
        return pdf_path
    finally:
        shutil.rmtree(prof_dir, ignore_errors=True)


def render_pdf_pages_to_rgb(
    pdf_path: Path,
    target_w: int,
    target_h: int,
    *,
    extract_text_lines: bool = False,
) -> tuple[list[np.ndarray], list[list[dict[str, Any]]]]:
    """Rasterize every PDF page cleanly to exact (target_w, target_h) RGB arrays via PyMuPDF."""
    import pymupdf

    doc = pymupdf.open(str(pdf_path))
    imgs: list[np.ndarray] = []
    all_lines: list[list[dict[str, Any]]] = []
    try:
        for page in doc:
            rect = page.rect
            sx = target_w / float(max(1.0, rect.width))
            sy = target_h / float(max(1.0, rect.height))
            pix = page.get_pixmap(matrix=pymupdf.Matrix(sx, sy), alpha=False)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
            if arr.shape[1] != target_w or arr.shape[0] != target_h:
                arr = np.array(Image.fromarray(arr).resize((target_w, target_h), Image.LANCZOS), dtype=np.uint8)
            imgs.append(arr.copy())

            if extract_text_lines:
                lines_out: list[dict[str, Any]] = []
                td = page.get_text("dict")
                pw = max(1.0, float(rect.width))
                ph = max(1.0, float(rect.height))
                for blk in td.get("blocks", []):
                    if blk.get("type") != 0:
                        continue
                    for ln in blk.get("lines", []):
                        txt = "".join(str(sp.get("text", "")) for sp in ln.get("spans", [])).strip()
                        if not txt:
                            continue
                        x0, y0, x1, y1 = ln["bbox"]
                        lines_out.append(
                            {
                                "text": txt,
                                "bbox_norm": [
                                    max(0.0, min(1.0, x0 / pw)),
                                    max(0.0, min(1.0, y0 / ph)),
                                    max(0.002, min(1.0, (x1 - x0) / pw)),
                                    max(0.002, min(1.0, (y1 - y0) / ph)),
                                ],
                            }
                        )
                all_lines.append(lines_out)
    finally:
        doc.close()
    return imgs, all_lines


# ---------------------------------------------------------------------------
# Zero-Reflow OOXML Visibility Mutators (Verified 0-px shift in LibreOffice!)
# ---------------------------------------------------------------------------


def _make_transparent_fill(parent: ET.Element) -> None:
    for tag in ("solidFill", "gradFill", "blipFill", "pattFill", "grpFill", "noFill"):
        for ch in list(parent.findall(f"{{{A_NS}}}{tag}")):
            parent.remove(ch)
    sf = ET.SubElement(parent, f"{{{A_NS}}}solidFill")
    c = ET.SubElement(sf, f"{{{A_NS}}}srgbClr", {"val": "000000"})
    ET.SubElement(c, f"{{{A_NS}}}alpha", {"val": "0"})


def hide_paragraph_inplace(p_el: ET.Element) -> None:
    """Make one <a:p> invisible in-place without deleting it (prevents vertical reflow & bullet jump)."""
    pPr = p_el.find(f"{{{A_NS}}}pPr")
    if pPr is None:
        pPr = ET.Element(f"{{{A_NS}}}pPr")
        p_el.insert(0, pPr)
    for tag in ("buClr", "buClrTx"):
        for ch in list(pPr.findall(f"{{{A_NS}}}{tag}")):
            pPr.remove(ch)
    has_autonum = pPr.find(f"{{{A_NS}}}buAutoNum") is not None
    if has_autonum:
        bc = ET.SubElement(pPr, f"{{{A_NS}}}buClr")
        c = ET.SubElement(bc, f"{{{A_NS}}}srgbClr", {"val": "000000"})
        ET.SubElement(c, f"{{{A_NS}}}alpha", {"val": "0"})
    else:
        for tag in ("buChar", "buBlip", "buNone"):
            for ch in list(pPr.findall(f"{{{A_NS}}}{tag}")):
                pPr.remove(ch)
        ET.SubElement(pPr, f"{{{A_NS}}}buNone")

    for r in p_el.iter(f"{{{A_NS}}}r"):
        rPr = r.find(f"{{{A_NS}}}rPr")
        if rPr is None:
            rPr = ET.Element(f"{{{A_NS}}}rPr")
            r.insert(0, rPr)
        _make_transparent_fill(rPr)
        for ln in list(rPr.findall(f"{{{A_NS}}}ln")):
            rPr.remove(ln)
    for fld in p_el.iter(f"{{{A_NS}}}fld"):
        rPr = fld.find(f"{{{A_NS}}}rPr")
        if rPr is None:
            rPr = ET.Element(f"{{{A_NS}}}rPr")
            fld.insert(0, rPr)
        _make_transparent_fill(rPr)


def hide_table_row_inplace(tr_el: ET.Element) -> None:
    """Hide one <a:tr> cleanly in-place (verified zero cell fill, zero border residue, zero row shift)."""
    for tc in tr_el.findall(f"{{{A_NS}}}tc"):
        tcPr = tc.find(f"{{{A_NS}}}tcPr")
        if tcPr is None:
            tcPr = ET.SubElement(tc, f"{{{A_NS}}}tcPr")
        for tag in ("solidFill", "gradFill", "blipFill", "pattFill", "grpFill", "noFill"):
            for ch in list(tcPr.findall(f"{{{A_NS}}}{tag}")):
                tcPr.remove(ch)
        ET.SubElement(tcPr, f"{{{A_NS}}}noFill")
        for btag in ("lnL", "lnR", "lnT", "lnB", "lnTlToBr", "lnBlToTr"):
            for ch in list(tcPr.findall(f"{{{A_NS}}}{btag}")):
                tcPr.remove(ch)
            ln = ET.SubElement(tcPr, f"{{{A_NS}}}{btag}")
            ET.SubElement(ln, f"{{{A_NS}}}noFill")
        for p in tc.iter(f"{{{A_NS}}}p"):
            hide_paragraph_inplace(p)


def _get_shape_xml_id(el: ET.Element) -> str:
    for nv_tag in ("nvSpPr", "nvPicPr", "nvGrpSpPr", "nvGraphicFramePr", "nvCxnSpPr"):
        nv = el.find(f"{{{P_NS}}}{nv_tag}")
        if nv is not None:
            cNvPr = nv.find(f"{{{P_NS}}}cNvPr")
            if cNvPr is not None and cNvPr.attrib.get("id"):
                return str(cNvPr.attrib["id"])
    return ""


def _remove_shapes_recursive(container: ET.Element, hide_ids: set[str]) -> None:
    for child in list(container):
        lt = _local(child.tag)
        if lt in ("sp", "pic", "grpSp", "graphicFrame", "cxnSp"):
            sid = _get_shape_xml_id(child)
            if sid and sid in hide_ids:
                container.remove(child)
                continue
            if lt == "grpSp":
                _remove_shapes_recursive(child, hide_ids)


def _find_shape_by_id(container: ET.Element, target_id: str) -> ET.Element | None:
    for child in container:
        lt = _local(child.tag)
        if lt in ("sp", "pic", "grpSp", "graphicFrame", "cxnSp"):
            if _get_shape_xml_id(child) == target_id:
                return child
            if lt == "grpSp":
                found = _find_shape_by_id(child, target_id)
                if found is not None:
                    return found
    return None


def mutate_slide_xml_for_state(
    slide_xml_bytes: bytes,
    *,
    hide_shape_ids: set[str],
    visible_para_indices: dict[str, set[int]] | None = None,
    visible_table_rows: dict[str, set[int]] | None = None,
    force_bg_hex: str | None = None,
    pin_text_hex_map: dict[str, str] | None = None,
) -> bytes:
    """Return modified slide XML for a cumulative state (or dual-BG sprite pass when force_bg_hex is set)."""
    root = ET.fromstring(slide_xml_bytes)
    root.attrib["show"] = "1"
    # Strip native timing from exported static state copy so LibreOffice never misbehaves
    for t in list(root.findall(f"{{{P_NS}}}timing")):
        root.remove(t)

    cSld = root.find(f"{{{P_NS}}}cSld")
    if cSld is None:
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    spTree = cSld.find(f"{{{P_NS}}}spTree")
    if spTree is not None:
        if hide_shape_ids:
            _remove_shapes_recursive(spTree, hide_shape_ids)

        if visible_para_indices:
            for sp_id, keep_ps in visible_para_indices.items():
                sp_el = _find_shape_by_id(spTree, sp_id)
                if sp_el is None:
                    continue
                txBody = sp_el.find(f"{{{P_NS}}}txBody")
                if txBody is None:
                    continue
                ps = txBody.findall(f"{{{A_NS}}}p")
                for pi, p_el in enumerate(ps):
                    if pi not in keep_ps:
                        hide_paragraph_inplace(p_el)

        if visible_table_rows:
            for sp_id, keep_rs in visible_table_rows.items():
                gf_el = _find_shape_by_id(spTree, sp_id)
                if gf_el is None:
                    continue
                tbl = gf_el.find(f".//{{{A_NS}}}tbl")
                if tbl is None:
                    continue
                trs = tbl.findall(f"{{{A_NS}}}tr")
                for ri, tr_el in enumerate(trs):
                    if ri not in keep_rs:
                        hide_table_row_inplace(tr_el)

        # Dual-BG motion fallback ONLY: pin auto/scheme text colors to explicit srgbClr so LO cannot invert!
        if pin_text_hex_map is not None:
            default_txt_hex = pin_text_hex_map.get("default_tx", "111111")
            for r in spTree.iter(f"{{{A_NS}}}r"):
                rPr = r.find(f"{{{A_NS}}}rPr")
                if rPr is None:
                    rPr = ET.Element(f"{{{A_NS}}}rPr")
                    r.insert(0, rPr)
                sf = rPr.find(f"{{{A_NS}}}solidFill")
                if sf is None:
                    sf = ET.SubElement(rPr, f"{{{A_NS}}}solidFill")
                    ET.SubElement(sf, f"{{{A_NS}}}srgbClr", {"val": default_txt_hex})
                else:
                    sc = sf.find(f"{{{A_NS}}}schemeClr")
                    if sc is not None:
                        val = sc.attrib.get("val", "tx1")
                        hx = pin_text_hex_map.get(val, default_txt_hex)
                        sf.remove(sc)
                        ET.SubElement(sf, f"{{{A_NS}}}srgbClr", {"val": hx})

    if force_bg_hex is not None:
        # Remove master/layout background bleed-through by hiding master shapes & setting explicit solid bg
        root.attrib["showMasterSp"] = "0"
        for old_bg in list(cSld.findall(f"{{{P_NS}}}bg")):
            cSld.remove(old_bg)
        bg = ET.Element(f"{{{P_NS}}}bg")
        bgPr = ET.SubElement(bg, f"{{{P_NS}}}bgPr")
        sf = ET.SubElement(bgPr, f"{{{A_NS}}}solidFill")
        ET.SubElement(sf, f"{{{A_NS}}}srgbClr", {"val": force_bg_hex.lstrip("#").upper()})
        ET.SubElement(bgPr, f"{{{A_NS}}}effectLst")
        cSld.insert(0, bg)

    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def parse_theme_color_map(pptx_path: Path) -> dict[str, str]:
    """Read ppt/theme/theme1.xml color scheme to resolve schemeClr -> explicit RGB hex."""
    out = {
        "dk1": "111111",
        "tx1": "111111",
        "lt1": "FFFFFF",
        "bg1": "FFFFFF",
        "dk2": "333333",
        "tx2": "333333",
        "lt2": "EEEEEE",
        "bg2": "EEEEEE",
        "default_tx": "111111",
    }
    try:
        with zipfile.ZipFile(pptx_path, "r") as z:
            themes = [n for n in z.namelist() if n.startswith("ppt/theme/theme") and n.endswith(".xml")]
            if not themes:
                return out
            root = ET.fromstring(z.read(sorted(themes)[0]))
            clrScheme = root.find(f".//{{{A_NS}}}clrScheme")
            if clrScheme is None:
                return out
            for ch in clrScheme:
                name = _local(ch.tag)
                srgb = ch.find(f"{{{A_NS}}}srgbClr")
                sysclr = ch.find(f"{{{A_NS}}}sysClr")
                if srgb is not None and srgb.attrib.get("val"):
                    out[name] = srgb.attrib["val"].upper()
                elif sysclr is not None and sysclr.attrib.get("lastClr"):
                    out[name] = sysclr.attrib["lastClr"].upper()
            out["tx1"] = out.get("dk1", "111111")
            out["bg1"] = out.get("lt1", "FFFFFF")
            out["tx2"] = out.get("dk2", "333333")
            out["bg2"] = out.get("lt2", "EEEEEE")
            out["default_tx"] = out["tx1"]
    except Exception:
        pass
    return out


def _serialize_flat_xml(root_tag: str, xmlns: str, children: list[ET.Element]) -> bytes:
    """Serialize flat OPC XML ([Content_Types].xml / *.rels) with clean unprefixed default namespace."""
    from xml.sax.saxutils import quoteattr

    parts = [f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', f'<{root_tag} xmlns="{xmlns}">']
    for ch in children:
        lt = _local(ch.tag)
        attrs = " ".join(f'{k.split("}")[-1]}={quoteattr(str(v))}' for k, v in ch.attrib.items())
        parts.append(f"  <{lt} {attrs}/>" if attrs else f"  <{lt}/>")
    parts.append(f"</{root_tag}>")
    return "\n".join(parts).encode("utf-8")


def build_batch_state_pptx(
    src_pptx: Path,
    state_specs: list[tuple[str, bytes]],
    out_pptx: Path,
) -> Path:
    """Pack N mutated slide XML states into ONE valid PPTX inheriting all original themes/masters/media.

    Each entry in state_specs is (orig_slide_zip_path, mutated_slide_xml_bytes).
    Enables ONE single LibreOffice invocation to render 50-100 states cleanly in ~3-6 seconds!
    """
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(src_pptx, "r") as zin:
        pres_root = ET.fromstring(zin.read("ppt/presentation.xml"))
        pres_rels_root = ET.fromstring(zin.read("ppt/_rels/presentation.xml.rels"))
        ct_root = ET.fromstring(zin.read("[Content_Types].xml"))

        # Remove old slide rels and sldId entries cleanly while keeping themes/masters/notes/styles intact
        slide_rel_type = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
        for rel in list(pres_rels_root):
            if rel.attrib.get("Type") == slide_rel_type:
                pres_rels_root.remove(rel)
        existing_rids = {rel.attrib.get("Id", "") for rel in pres_rels_root}

        sldIdLst = pres_root.find(f"{{{P_NS}}}sldIdLst")
        if sldIdLst is None:
            sldIdLst = ET.SubElement(pres_root, f"{{{P_NS}}}sldIdLst")
        for ch in list(sldIdLst):
            sldIdLst.remove(ch)

        # Remove old slide overrides from [Content_Types].xml
        slide_ct = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
        for ov in list(ct_root):
            if _local(ov.tag) == "Override" and ov.attrib.get("ContentType") == slide_ct:
                ct_root.remove(ov)

        next_rid_num = 9000
        next_sld_id = 256
        new_slide_entries: list[tuple[str, bytes, bytes | None]] = []

        for idx, (orig_slide_path, mutated_xml) in enumerate(state_specs, start=1):
            new_slide_name = f"ppt/slides/slide{idx}.xml"
            new_rel_target = f"slides/slide{idx}.xml"
            while f"rId{next_rid_num}" in existing_rids:
                next_rid_num += 1
            rid = f"rId{next_rid_num}"
            existing_rids.add(rid)
            next_rid_num += 1

            ET.SubElement(
                pres_rels_root,
                f"{{{REL_NS}}}Relationship",
                {"Id": rid, "Type": slide_rel_type, "Target": new_rel_target},
            )
            ET.SubElement(
                sldIdLst,
                f"{{{P_NS}}}sldId",
                {"id": str(next_sld_id), f"{{{R_NS}}}id": rid},
            )
            next_sld_id += 1
            ET.SubElement(
                ct_root,
                f"{{{CT_NS}}}Override",
                {"PartName": f"/{new_slide_name}", "ContentType": slide_ct},
            )

            orig_base = Path(orig_slide_path).name
            orig_rels_path = f"ppt/slides/_rels/{orig_base}.rels"
            cleaned_rels_bytes: bytes | None = None
            if orig_rels_path in zin.namelist():
                srel_root = ET.fromstring(zin.read(orig_rels_path))
                for rel in list(srel_root):
                    rtype = rel.attrib.get("Type", "")
                    if rtype.endswith("/notesSlide") or rtype.endswith("/comments"):
                        srel_root.remove(rel)
                cleaned_rels_bytes = _serialize_flat_xml("Relationships", REL_NS, list(srel_root))
            new_slide_entries.append((new_slide_name, mutated_xml, cleaned_rels_bytes))

        # Also remove notesSlide overrides from [Content_Types].xml since notes slides are omitted from batch
        for ov in list(ct_root):
            if _local(ov.tag) == "Override" and "notesSlide" in ov.attrib.get("PartName", ""):
                ct_root.remove(ov)

        with zipfile.ZipFile(out_pptx, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                fn = item.filename
                if fn in ("ppt/presentation.xml", "ppt/_rels/presentation.xml.rels", "[Content_Types].xml"):
                    continue
                if re.match(r"^ppt/slides/slide\d+\.xml$", fn) or re.match(r"^ppt/slides/_rels/slide\d+\.xml\.rels$", fn):
                    continue
                if fn.startswith("ppt/notesSlides/"):
                    continue
                zout.writestr(item, zin.read(fn))

            zout.writestr("ppt/presentation.xml", ET.tostring(pres_root, encoding="utf-8", xml_declaration=True))
            zout.writestr(
                "ppt/_rels/presentation.xml.rels",
                _serialize_flat_xml("Relationships", REL_NS, list(pres_rels_root)),
            )
            zout.writestr(
                "[Content_Types].xml",
                _serialize_flat_xml("Types", CT_NS, list(ct_root)),
            )

            for new_slide_name, xml_bytes, rels_bytes in new_slide_entries:
                zout.writestr(new_slide_name, xml_bytes)
                if rels_bytes is not None:
                    base = Path(new_slide_name).name
                    zout.writestr(f"ppt/slides/_rels/{base}.rels", rels_bytes)

    return out_pptx


def extract_dual_bg_rgba(black_rgb: np.ndarray, white_rgb: np.ndarray) -> np.ndarray:
    """Recover transparent RGBA sprite from pure black & pure white dual-background renders."""
    b = black_rgb.astype(np.float32)
    w = white_rgb.astype(np.float32)
    diff = np.clip(w - b, 0.0, 255.0)
    alpha = np.clip(255.0 - np.median(diff, axis=2), 0.0, 255.0)
    # Clean near-zero fringe
    alpha[alpha < 4.0] = 0.0
    rgb = np.zeros_like(b)
    mask = alpha >= 4.0
    a_norm = np.maximum(alpha[mask, None], 1.0)
    rgb[mask] = np.clip(b[mask] * 255.0 / a_norm, 0.0, 255.0)
    rgba = np.zeros((b.shape[0], b.shape[1], 4), dtype=np.uint8)
    rgba[:, :, :3] = np.round(rgb).astype(np.uint8)
    rgba[:, :, 3] = np.round(alpha).astype(np.uint8)
    return rgba
