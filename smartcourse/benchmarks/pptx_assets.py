"""PPTX deck generation, reference PNG rendering, and style extraction utilities."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from smartcourse.eval.protocol import get_eval_runtime_dir, get_persistent_subprocess_env

FONT_SC = "Noto Sans CJK SC"
NOTO_CJK_TTC_PATH = Path("/Users/Apple/Library/Fonts/NotoSansCJK-Regular.ttc")
NOTO_CJK_SC_INDEX = 2


def _hex_to_rgb(hex_str: str) -> RGBColor:
    h = hex_str.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _rgb_to_hex(rgb: np.ndarray | list[int] | tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(int(rgb[0]), int(rgb[1]), int(rgb[2]))


def load_cjk_font(px_size: int) -> ImageFont.FreeTypeFont:
    if NOTO_CJK_TTC_PATH.is_file():
        return ImageFont.truetype(str(NOTO_CJK_TTC_PATH), px_size, index=NOTO_CJK_SC_INDEX)
    fallback = Path("/System/Library/Fonts/STHeiti Medium.ttc")
    if fallback.is_file():
        return ImageFont.truetype(str(fallback), px_size)
    return ImageFont.load_default()  # type: ignore[return-value]


def render_pptx_slide_to_png(pptx_path: Path, slide_index_1based: int, out_png: Path) -> None:
    rt = get_eval_runtime_dir()
    lo_profile = rt / "lo_profile"
    lo_tmp = rt / "lo_tmp"
    lo_profile.mkdir(parents=True, exist_ok=True)
    lo_tmp.mkdir(parents=True, exist_ok=True)
    env = get_persistent_subprocess_env(rt)
    env["TMPDIR"] = str(lo_tmp)
    env["TEMP"] = str(lo_tmp)
    env["TMP"] = str(lo_tmp)

    pdf_out = rt / f"{pptx_path.stem}.pdf"
    if pdf_out.exists():
        pdf_out.unlink()

    cmd_lo = [
        "soffice",
        "--headless",
        f"-env:UserInstallation={lo_profile.resolve().as_uri()}",
        "--convert-to",
        "pdf",
        "--outdir",
        str(rt),
        str(pptx_path),
    ]
    subprocess.run(cmd_lo, check=True, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if not pdf_out.is_file():
        raise FileNotFoundError(f"Expected converted PDF missing: {pdf_out}")

    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd_ppm = [
        "pdftoppm",
        "-png",
        "-scale-to-x",
        "1920",
        "-scale-to-y",
        "1080",
        "-f",
        str(slide_index_1based),
        "-l",
        str(slide_index_1based),
        "-singlefile",
        str(pdf_out),
        str(out_png.with_suffix("")),
    ]
    subprocess.run(cmd_ppm, check=True, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if not out_png.is_file():
        raise FileNotFoundError(f"Expected rendered PNG missing: {out_png}")


def _set_run_font(run: Any, size_pt: float, hex_color: str, bold: bool = False) -> None:
    run.font.name = FONT_SC
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.color.rgb = _hex_to_rgb(hex_color)
    rpr = run._r.get_or_add_rPr()
    rpr.set("lang", "zh-CN")
    rpr.set("altLang", "en-US")
    for tag in ("a:latin", "a:ea", "a:cs"):
        elem = rpr.find(qn(tag))
        if elem is None:
            elem = OxmlElement(tag)
            rpr.append(elem)
        elem.set("typeface", FONT_SC)


def create_themed_pptx(
    out_path: Path,
    theme: dict[str, str],
    course_label: str,
    chapter_label: str,
    footer_label: str,
    slide_title: str,
    bullets: list[str],
    formula_box_title: str,
    formula_lines: list[str],
    page_num: int = 2,
) -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333333)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    bg_fill = slide.background.fill
    bg_fill.solid()
    bg_fill.fore_color.rgb = _hex_to_rgb(theme["bg"])

    hdr = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333333), Inches(0.58))
    hdr.fill.solid()
    hdr.fill.fore_color.rgb = _hex_to_rgb(theme["header_bg"])
    hdr.line.fill.background()

    stripe = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0.58), Inches(13.333333), Inches(0.06))
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = _hex_to_rgb(theme["accent"])
    stripe.line.fill.background()

    hl = slide.shapes.add_textbox(Inches(0.45), Inches(0.11), Inches(6.0), Inches(0.36))
    r = hl.text_frame.paragraphs[0].add_run()
    r.text = chapter_label
    _set_run_font(r, 15, theme["header_fg"], bold=True)

    hr = slide.shapes.add_textbox(Inches(6.9), Inches(0.11), Inches(6.0), Inches(0.36))
    p = hr.text_frame.paragraphs[0]
    p.alignment = PP_ALIGN.RIGHT
    r = p.add_run()
    r.text = course_label
    _set_run_font(r, 15, theme["header_fg"], bold=False)

    ftr = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(6.98), Inches(13.333333), Inches(0.52))
    ftr.fill.solid()
    ftr.fill.fore_color.rgb = _hex_to_rgb(theme["footer_bg"])
    ftr.line.fill.background()

    fl = slide.shapes.add_textbox(Inches(0.45), Inches(7.08), Inches(9.5), Inches(0.32))
    r = fl.text_frame.paragraphs[0].add_run()
    r.text = footer_label
    _set_run_font(r, 12, theme["footer_fg"], bold=False)

    fp = slide.shapes.add_textbox(Inches(11.8), Inches(7.08), Inches(1.08), Inches(0.32))
    pp = fp.text_frame.paragraphs[0]
    pp.alignment = PP_ALIGN.RIGHT
    r = pp.add_run()
    r.text = str(page_num)
    _set_run_font(r, 12, theme["footer_fg"], bold=True)

    title_box = slide.shapes.add_textbox(Inches(0.62), Inches(0.92), Inches(12.1), Inches(0.75))
    tr = title_box.text_frame.paragraphs[0].add_run()
    tr.text = slide_title
    _set_run_font(tr, 29, theme["title"], bold=True)

    body_box = slide.shapes.add_textbox(Inches(0.68), Inches(1.90), Inches(6.1), Inches(4.5))
    btf = body_box.text_frame
    btf.word_wrap = True
    for i, line in enumerate(bullets):
        para = btf.paragraphs[0] if i == 0 else btf.add_paragraph()
        para.space_after = Pt(14)
        rr = para.add_run()
        rr.text = f"•  {line}"
        _set_run_font(rr, 19, theme["text"], bold=False)

    card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(7.15), Inches(1.92), Inches(5.5), Inches(4.3))
    card.adjustments[0] = 0.04
    card.fill.solid()
    card.fill.fore_color.rgb = _hex_to_rgb(theme["card_bg"])
    card.line.color.rgb = _hex_to_rgb(theme["accent"])
    card.line.width = Pt(2.0)

    ctitle = slide.shapes.add_textbox(Inches(7.5), Inches(2.22), Inches(4.8), Inches(0.5))
    cr = ctitle.text_frame.paragraphs[0].add_run()
    cr.text = formula_box_title
    _set_run_font(cr, 19, theme["accent"], bold=True)

    cbody = slide.shapes.add_textbox(Inches(7.5), Inches(2.85), Inches(4.8), Inches(3.1))
    ctf = cbody.text_frame
    ctf.word_wrap = True
    for i, line in enumerate(formula_lines):
        para = ctf.paragraphs[0] if i == 0 else ctf.add_paragraph()
        para.space_after = Pt(12)
        rr = para.add_run()
        rr.text = line
        _set_run_font(rr, 17, theme["text"], bold=(i == 0))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))


def render_themed_slide_png(
    out_png: Path,
    theme: dict[str, str],
    course_label: str,
    chapter_label: str,
    footer_label: str,
    slide_title: str,
    bullets: list[str],
    formula_box_title: str,
    formula_lines: list[str],
    page_num: int = 2,
) -> None:
    """Render 1920x1080 crisp reference slide PNG with Noto Sans CJK SC (index=2)."""
    w, h = 1920, 1080
    img = Image.new("RGB", (w, h), theme["bg"])
    draw = ImageDraw.Draw(img)

    hdr_h = int(round(0.078 * h))
    draw.rectangle([0, 0, w, hdr_h], fill=theme["header_bg"])
    draw.rectangle([0, hdr_h, w, hdr_h + 8], fill=theme["accent"])

    f_hdr = load_cjk_font(28)
    f_hdr_r = load_cjk_font(26)
    draw.text((64, 24), chapter_label, font=f_hdr, fill=theme["header_fg"])
    rw = draw.textlength(course_label, font=f_hdr_r)
    draw.text((w - 64 - rw, 26), course_label, font=f_hdr_r, fill=theme["header_fg"])

    ftr_y = int(round(0.93 * h))
    draw.rectangle([0, ftr_y, w, h], fill=theme["footer_bg"])
    f_ftr = load_cjk_font(22)
    draw.text((64, ftr_y + 22), footer_label, font=f_ftr, fill=theme["footer_fg"])
    p_str = str(page_num)
    draw.text((w - 64 - draw.textlength(p_str, font=f_ftr), ftr_y + 22), p_str, font=f_ftr, fill=theme["footer_fg"])

    draw.text((90, 134), slide_title, font=load_cjk_font(52), fill=theme["title"])
    draw.rectangle([90, 210, 260, 216], fill=theme["accent"])

    f_body = load_cjk_font(33)
    y_cursor = 278
    for line in bullets:
        draw.ellipse([96, y_cursor + 16, 108, y_cursor + 28], fill=theme["accent"])
        draw.text((128, y_cursor), line, font=f_body, fill=theme["text"])
        y_cursor += 96

    draw.rounded_rectangle([1030, 268, 1824, 882], radius=22, fill=theme["card_bg"], outline=theme["accent"], width=4)
    draw.text((1084, 316), formula_box_title, font=load_cjk_font(34), fill=theme["accent"])
    draw.line([(1084, 376), (1770, 376)], fill=theme["accent"], width=2)
    f_cline = load_cjk_font(29)
    yc = 414
    for idx, line in enumerate(formula_lines):
        draw.text((1084, yc), line, font=f_cline, fill=theme["title"] if idx == 0 else theme["text"])
        yc += 88

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)


def extract_style_spec_from_png(
    png_path: Path,
    theme_name: str,
    header_rect: list[float],
    footer_rect: list[float],
    safe_rect: list[float],
    declared_palette: dict[str, str],
) -> dict[str, Any]:
    arr = np.array(Image.open(png_path).convert("RGB"))
    h, w, _ = arr.shape
    hy0, hy1 = int(header_rect[1] * h), int((header_rect[1] + header_rect[3]) * h)
    fy0, fy1 = int(footer_rect[1] * h), int((footer_rect[1] + footer_rect[3]) * h)
    sy0, sy1 = int(safe_rect[1] * h), int((safe_rect[1] + safe_rect[3]) * h)
    sx0, sx1 = int(safe_rect[0] * w), int((safe_rect[0] + safe_rect[2]) * w)

    return {
        "theme_name": theme_name,
        "canvas_size": [w, h],
        "font_family": FONT_SC,
        "font_index_sc": 2,
        "header_rect": header_rect,
        "footer_rect": footer_rect,
        "safe_rect": safe_rect,
        "sampled_bg_hex": _rgb_to_hex(np.median(arr[sy0:sy1, sx0:sx1].reshape(-1, 3), axis=0).astype(int)),
        "sampled_header_hex": _rgb_to_hex(np.median(arr[hy0:hy1, :].reshape(-1, 3), axis=0).astype(int)),
        "sampled_footer_hex": _rgb_to_hex(np.median(arr[fy0:fy1, :].reshape(-1, 3), axis=0).astype(int)),
        "palette": declared_palette,
    }
