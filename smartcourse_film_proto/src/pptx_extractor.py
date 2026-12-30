#!/usr/bin/env python3
"""Native PPTX OOXML + LibreOffice asset extractor for SmartCourse Film Engine.

Filters out hidden slides (show="0"), extracts native text/math/tables/embedded images
as primary grounding data, and exports crisp full-slide PNG references.
"""
from __future__ import annotations

import json
import os
import subprocess
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from themes import select_theme

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def _hidden_slide_indices(pptx_path: Path) -> set[int]:
    """Return 1-based slide indices marked show='0' in raw PPTX XML."""
    hidden: set[int] = set()
    with zipfile.ZipFile(pptx_path, "r") as z:
        pres = ET.fromstring(z.read("ppt/presentation.xml"))
        rels = ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
        rid_to_target = {r.attrib["Id"]: r.attrib["Target"] for r in rels}
        sld_ids = pres.findall(".//p:sldIdLst/p:sldId", NS)
        for idx, sld in enumerate(sld_ids, 1):
            rid = sld.attrib.get(f"{{{NS['r']}}}id", "")
            target = rid_to_target.get(rid, "")
            xml_path = "ppt/" + target.lstrip("/") if not target.startswith("ppt/") else target
            if xml_path in z.namelist():
                root = ET.fromstring(z.read(xml_path))
                if root.attrib.get("show") == "0":
                    hidden.add(idx)
    return hidden


def _page_sort_key(p: Path) -> int:
    try:
        return int(p.stem.split("-")[-1])
    except Exception:
        return 0


def _render_slides_pdf_png(pptx_path: Path, out_dir: Path, tmp_dir: Path) -> list[Path]:
    """Render visible PPTX slides to high-res PNGs via LibreOffice + pdftoppm inside persistent tmp_dir."""
    ref_dir = out_dir / "slide_pngs"
    ref_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(ref_dir.glob("page-*.png"), key=_page_sort_key)
    if existing:
        return existing

    lo_profile = tmp_dir / "lo_profile"
    lo_profile.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.pop("LD_LIBRARY_PATH", None)
    env["TMPDIR"] = str(tmp_dir)
    env["TEMP"] = str(tmp_dir)
    env["TMP"] = str(tmp_dir)
    env["HOME"] = str(tmp_dir)

    subprocess.run(
        [
            "soffice",
            f"-env:UserInstallation={lo_profile.as_uri()}",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(ref_dir),
            str(pptx_path),
        ],
        check=True,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    pdf_path = ref_dir / f"{pptx_path.stem}.pdf"
    import shutil
    if shutil.which("pdftoppm"):
        subprocess.run(
            ["pdftoppm", "-png", "-r", "180", str(pdf_path), str(ref_dir / "page")],
            check=True,
            env=env,
        )
    else:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz  # type: ignore[no-redef]
        doc = fitz.open(str(pdf_path))
        zoom = 180.0 / 72.0
        mat = fitz.Matrix(zoom, zoom)
        for pi, page in enumerate(doc, 1):
            pix = page.get_pixmap(matrix=mat, alpha=False)
            pix.save(str(ref_dir / f"page-{pi}.png"))
        doc.close()
    return sorted(ref_dir.glob("page-*.png"), key=_page_sort_key)


def _iter_all_shapes(shapes):
    """Recursively yield all leaf shapes including those nested inside GROUP shapes."""
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _iter_all_shapes(sh.shapes)
        else:
            yield sh


def _extract_shape_paragraphs(sh) -> list[str]:
    """Extract paragraph strings including Office Math (<m:t>) inline equations."""
    lines: list[str] = []
    p_tag = f"{{{NS['a']}}}p"
    for p_el in sh._element.iter(p_tag):
        parts = [el.text for el in p_el.iter() if el.tag.endswith("}t") and el.text]
        txt = "".join(parts).strip()
        if txt:
            lines.append(txt)
    if not lines and sh.has_text_frame:
        lines = [p.text.strip() for p in sh.text_frame.paragraphs if p.text and p.text.strip()]
    return lines


def extract_pptx_deck(
    pptx_path: Path,
    out_dir: Path,
    tmp_dir: Path,
    theme_override: str | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    img_dir = out_dir / "embedded_images"
    img_dir.mkdir(parents=True, exist_ok=True)

    hidden_set = _hidden_slide_indices(pptx_path)
    pngs = _render_slides_pdf_png(pptx_path, out_dir, tmp_dir)

    prs = Presentation(str(pptx_path))
    slide_w = float(prs.slide_width or 1)
    slide_h = float(prs.slide_height or 1)

    visible_slides: list[dict[str, Any]] = []
    all_text_chunks: list[str] = [pptx_path.stem]
    vis_idx = 0

    for orig_idx, slide in enumerate(prs.slides, 1):
        if orig_idx in hidden_set:
            continue
        vis_idx += 1
        title = ""
        texts: list[str] = []
        tables: list[list[list[str]]] = []
        embedded_imgs: list[dict[str, Any]] = []

        img_counter = 0
        title_sh = slide.shapes.title
        for sh in _iter_all_shapes(slide.shapes):
            lines = _extract_shape_paragraphs(sh)
            if lines:
                if title_sh is not None and sh._element is title_sh._element and not title:
                    title = " ".join(lines)
                else:
                    texts.extend(lines)
            if sh.has_table:
                tbl_rows = []
                for r in sh.table.rows:
                    tbl_rows.append([c.text.strip().replace("\n", " ") for c in r.cells])
                tables.append(tbl_rows)
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    blob = sh.image.blob
                    ext = sh.image.ext or "png"
                    img_counter += 1
                    fname = f"s{vis_idx:02d}_img{img_counter}.{ext}"
                    fpath = img_dir / fname
                    fpath.write_bytes(blob)
                    embedded_imgs.append(
                        {
                            "asset_key": f"img_{img_counter}",
                            "path": str(fpath),
                            "ext": ext,
                            "norm_box": [
                                round(float(sh.left) / slide_w, 4),
                                round(float(sh.top) / slide_h, 4),
                                round(float(sh.left + sh.width) / slide_w, 4),
                                round(float(sh.top + sh.height) / slide_h, 4),
                            ],
                        }
                    )
                except Exception:
                    pass

        if not title and texts:
            title = texts[0]
            texts = texts[1:]

        notes = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()

        slide_png = str(pngs[vis_idx - 1]) if vis_idx - 1 < len(pngs) else ""
        all_text_chunks.extend([title] + texts[:6])

        visible_slides.append(
            {
                "visible_page": vis_idx,
                "orig_page": orig_idx,
                "title": title,
                "texts": texts,
                "tables": tables,
                "notes": notes,
                "embedded_images": embedded_imgs,
                "slide_png": slide_png,
            }
        )

    theme = select_theme(" ".join(all_text_chunks), override=theme_override)
    deck = {
        "pptx_path": str(pptx_path),
        "filename": pptx_path.name,
        "total_orig_slides": len(prs.slides),
        "hidden_slides_filtered": sorted(hidden_set),
        "visible_slide_count": len(visible_slides),
        "recommended_theme": theme.id,
        "recommended_theme_name": theme.name_zh,
        "slides": visible_slides,
    }
    (out_dir / "extracted_deck.json").write_text(json.dumps(deck, ensure_ascii=False, indent=2), encoding="utf-8")
    return deck


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        raise SystemExit("Usage: pptx_extractor.py <input.pptx> <out_dir>")
    p = Path(sys.argv[1])
    o = Path(sys.argv[2])
    res = extract_pptx_deck(p, o, o / "tmp")
    print(f"EXTRACTED {res['filename']}: visible={res['visible_slide_count']} (filtered hidden={len(res['hidden_slides_filtered'])}) theme={res['recommended_theme']}")
