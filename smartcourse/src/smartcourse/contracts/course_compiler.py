"""Arbitrary PPTX Course Compiler (Phase 2 / F02 + F04).

Compiles any previously unseen ``.pptx`` without course-specific Python code:
1. Full structural XML extraction (titles, body text, tables, OMML equations,
   connectors, embedded media, speaker notes, animation steps, 3-tier style).
2. Slide rendering (LibreOffice + pdftoppm when available, else clean Pillow).
3. Multimodal Qwen4-VL visual + structural cross-checking per slide (reads
   image-only diagrams and formulas such as Slides 6/8/9 of HIT Ch.4).
4. Course Knowledge Graph linking prerequisite and downstream concepts.
5. Automatic sandbox-verified ``ExecutableStateModule`` synthesis for computable
   slides (with AST safety + property fuzzing) and conceptual relation models
   for non-computable slides.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image

if TYPE_CHECKING:
    from smartcourse.agents.base import LLMClient
from smartcourse.contracts.ast_sandbox import ASTSecurityError, compile_kernel_module
from smartcourse.contracts.dual_graph import DualGraphKernel
from smartcourse.contracts.pptx_theme import DeckTheme, extract_deck_theme, resolve_pptx_slide_xml_order
from smartcourse.contracts.property_fuzzer import fuzz_verify_module
from smartcourse.schemas.models import ExecutableStateModule

_NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}

SLIDE_TYPES = (
    "cover",
    "toc",
    "section",
    "definition",
    "formula",
    "diagram",
    "table",
    "algorithm",
    "example",
    "summary",
)


@dataclass
class SlideStyleOverride:
    slide_num: int
    layout_role: str
    bg_hex: str | None = None
    dominant_fills: list[str] = field(default_factory=list)
    dominant_text_colors: list[str] = field(default_factory=list)
    font_sizes_pt: list[float] = field(default_factory=list)
    card_area_ratio: float = 0.0
    has_embedded_images: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SlideCompilation:
    slide_num: int
    title: str
    body_texts: list[str] = field(default_factory=list)
    speaker_notes: str = ""
    tables: list[list[list[str]]] = field(default_factory=list)
    equations: list[str] = field(default_factory=list)
    connector_count: int = 0
    embedded_images: list[str] = field(default_factory=list)
    animation_count: int = 0
    rendered_png: str = ""
    slide_type: str = "definition"
    teaching_goal: str = ""
    core_concepts: list[str] = field(default_factory=list)
    modifiable_variables: list[str] = field(default_factory=list)
    common_misconceptions: list[str] = field(default_factory=list)
    visual_relationships: list[str] = field(default_factory=list)
    computable: bool = False
    suggested_animation_focus: str = ""
    unrecognized_warning: str = ""
    style_override: dict[str, Any] = field(default_factory=dict)
    vlm_verified: bool = False
    has_explicit_title_placeholder: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CompiledCourse:
    source_pptx: str
    course_title: str
    institution_credit: str
    domain_inferred: str
    slide_count: int
    theme: dict[str, Any]
    three_tier_style: dict[str, Any]
    allowed_course_corpus: str
    slides: list[SlideCompilation]
    knowledge_graph: dict[str, Any]
    executable_modules: dict[str, dict[str, Any]]  # slide_num str -> ExecutableStateModule.to_dict()
    conceptual_models: dict[str, dict[str, Any]]   # slide_num str -> conceptual graph/events/quotes
    unrecognized_slides: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_pptx": self.source_pptx,
            "course_title": self.course_title,
            "institution_credit": self.institution_credit,
            "domain_inferred": self.domain_inferred,
            "slide_count": self.slide_count,
            "theme": self.theme,
            "three_tier_style": self.three_tier_style,
            "allowed_course_corpus": self.allowed_course_corpus,
            "slides": [s.to_dict() for s in self.slides],
            "knowledge_graph": self.knowledge_graph,
            "executable_modules": self.executable_modules,
            "conceptual_models": self.conceptual_models,
            "unrecognized_slides": self.unrecognized_slides,
        }

    def save(self, out_path: Path | str) -> Path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: Path | str) -> "CompiledCourse":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        raw["slides"] = [SlideCompilation(**s) for s in raw.get("slides", [])]
        return cls(**raw)


_SYMBOL_PUA_MAP = {
    "\uf0ae": "→",
    "\uf0ac": "←",
    "\uf0ab": "↔",
    "\uf0de": "⇒",
    "\uf0b4": "×",
    "\uf0b1": "±",
    "\uf0a3": "≤",
    "\uf0b3": "≥",
    "\uf0b9": "≠",
    "\uf0bb": "≈",
    "\uf0b0": "°",
    "\uf044": "Δ",
    "\uf061": "α",
    "\uf062": "β",
    "\uf067": "γ",
    "\uf064": "δ",
    "\uf065": "ε",
    "\uf068": "η",
    "\uf071": "θ",
    "\uf06c": "λ",
    "\uf06d": "μ",
    "\uf070": "π",
    "\uf072": "ρ",
    "\uf073": "σ",
    "\uf074": "τ",
    "\uf066": "φ",
    "\uf077": "ω",
    "\uf053": "Σ",
    "\uf057": "Ω",
}

_NARROW_WIN_SERIF_FONTS = (
    "仿宋", "仿宋_GB2312", "FangSong", "楷体", "楷体_GB2312", "KaiTi", "华文楷体", "STKaiti",
)
_WIDE_WIN_SERIF_FONTS = (
    "宋体", "SimSun", "NSimSun", "新細明體", "PMingLiU", "MingLiU", "华文中宋",
)
_WIN_SERIF_FONTS = _NARROW_WIN_SERIF_FONTS + _WIDE_WIN_SERIF_FONTS
_WIN_SANS_FONTS = (
    "黑体", "SimHei", "微软雅黑", "Microsoft YaHei", "Microsoft YaHei UI",
    "等线", "等线 Light", "DengXian", "Calibri", "Calibri Light", "游ゴシック", "游ゴシック Light", "맑은 고딕",
)


def _decode_symbol_pua(text: str) -> str:
    s = str(text or "")
    for bad, good in _SYMBOL_PUA_MAP.items():
        if bad in s:
            s = s.replace(bad, good)
    return s


def _is_date_or_page_noise(text: str, slide_num: int) -> bool:
    t = str(text or "").strip()
    if not t:
        return True
    if t.isdigit() and (int(t) == slide_num or len(t) <= 3):
        return True
    if re.fullmatch(r"\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?", t):
        return True
    if re.fullmatch(r"\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}", t):
        return True
    return False


def _is_trivial_const_eq(eq: str) -> bool:
    s = str(eq or "").strip()
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,3}\s*=\s*-?\d+(?:\.\d+)?(?:[、，,\s]+-?\d+(?:\.\d+)?)*", s))


def _sort_equations_substantive_first(eqs: list[str]) -> list[str]:
    seen: list[str] = []
    for e in eqs:
        es = _decode_symbol_pua(str(e or "").strip())
        if es and es not in seen:
            seen.append(es)
    return sorted(seen, key=lambda s: (1 if _is_trivial_const_eq(s) else 0, 0 if ("=" in s) else 1))


def _detect_cjk_render_fonts() -> tuple[str, str]:
    """Detect installed (serif, sans) Simplified Chinese font families on macOS or Linux."""
    if os.uname().sysname == "Darwin":
        return ("STSong", "Heiti SC")
    try:
        out = subprocess.run(["fc-list", ":lang=zh", "family"], capture_output=True, text=True, timeout=5)
        fams = out.stdout
        serif = "Noto Serif CJK SC" if "Noto Serif CJK SC" in fams else ("Noto Sans CJK SC" if "Noto Sans CJK SC" in fams else "WenQuanYi Zen Hei")
        sans = "Noto Sans CJK SC" if "Noto Sans CJK SC" in fams else ("STHeiti" if "STHeiti" in fams else serif)
        return (serif, sans)
    except Exception:
        return ("Noto Serif CJK SC", "Noto Sans CJK SC")


def _write_fontconfig_for_render(tmp_env_dir: Path) -> Path:
    """Create a persistent Fontconfig file indexing system + user CJK font paths for LibreOffice headless export."""
    fc_cache = tmp_env_dir / "fc_cache"
    fc_cache.mkdir(parents=True, exist_ok=True)
    cand_dirs = [
        "/Applications/LibreOffice.app/Contents/Resources/fonts/truetype",
        "/System/Library/Fonts",
        "/System/Library/Fonts/Supplemental",
        "/Library/Fonts",
        str(Path.home() / "Library" / "Fonts"),
        "/usr/share/fonts",
        "/usr/local/share/fonts",
        str(Path.home() / ".local" / "share" / "fonts"),
    ]
    dir_lines = "\n".join(f"  <dir>{d}</dir>" for d in cand_dirs if Path(d).is_dir())
    fc_conf = tmp_env_dir / "fonts.conf"
    fc_conf.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
        "<fontconfig>\n"
        f"{dir_lines}\n"
        f"  <cachedir>{fc_cache.resolve()}</cachedir>\n"
        "</fontconfig>\n",
        encoding="utf-8",
    )
    return fc_conf


def _calibrate_narrow_serif_paragraphs(xml_txt: str, narrow_fonts: tuple[str, ...], target_serif: str) -> str:
    """Apply metric-based 0.94 calibration ONLY to runs originally set in narrower Windows KaiTi/FangSong fonts
    when substituted onto a wider serif font (STSong / Noto Serif CJK SC), while skipping paragraphs that use
    >= 3 consecutive spaces as floating-equation alignment slots.

    Standard-width fonts (SimSun, SimHei, Microsoft YaHei, DengXian, Calibri) remain at 1.00 scale so widescreen
    or standard decks are never needlessly shrunk.
    """
    def _adj_para(m: re.Match[str]) -> str:
        para = m.group(0)
        if not any(f'typeface="{wf}"' in para for wf in narrow_fonts):
            return para
        # Preserve paragraphs containing >= 3 consecutive spaces (floating equation alignment slots)
        if re.search(r"<a:t\b[^>]*>[^<]*[ \u00a0\u3000]{3,}[^<]*</a:t>", para):
            return para

        def _adj_rpr(rm: re.Match[str]) -> str:
            tag = rm.group(0)
            if any(f'typeface="{wf}"' in tag for wf in narrow_fonts):
                return re.sub(
                    r'sz="(\d+)"',
                    lambda sm: f'sz="{max(800, int(round(int(sm.group(1)) * 0.94)))}"',
                    tag,
                )
            return tag

        return re.sub(r"<a:rPr\b[^>]*>.*?</a:rPr>", _adj_rpr, para, flags=re.DOTALL)

    return re.sub(r"<a:p\b[^>]*>.*?</a:p>", _adj_para, xml_txt, flags=re.DOTALL)


def _prepare_font_substituted_pptx_for_render(pptx_p: Path, dst_pptx: Path) -> Path:
    """Create a render-only scratch copy substituting Windows-only CJK fonts with installed CJK fonts.

    Never modifies the original source .pptx file!
    """
    serif_f, sans_f = _detect_cjk_render_fonts()
    dst_pptx.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(pptx_p), "r") as zin, zipfile.ZipFile(str(dst_pptx), "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            raw = zin.read(item.filename)
            if item.filename.endswith(".xml") and (
                item.filename.startswith("ppt/slides/")
                or item.filename.startswith("ppt/slideLayouts/")
                or item.filename.startswith("ppt/slideMasters/")
                or item.filename.startswith("ppt/theme/")
                or item.filename == "ppt/presentation.xml"
            ):
                txt = raw.decode("utf-8", errors="ignore")
                # Decode legacy Windows Symbol PUA codepoints (e.g. U+F0B9 -> ≠, U+F044 -> Δ, U+F071 -> θ)
                # into standard Unicode and map typeface="Symbol" onto a Unicode-complete font so LibreOffice
                # never renders empty boxes for math symbols!
                txt_dec = _decode_symbol_pua(txt)
                if txt_dec != txt:
                    txt = txt_dec.replace('typeface="Symbol"', f'typeface="{serif_f}"')
                # Fill empty East Asian font declarations (<a:ea typeface=""/>) in theme/master/slides so
                # LibreOffice never renders CJK glyphs as tofu boxes when PPTX leaves <a:ea> blank.
                txt = txt.replace('<a:ea typeface=""/>', f'<a:ea typeface="{sans_f}"/>')
                # Map Linux-only Noto CJK font names onto installed local CJK fonts when rendering on macOS
                if os.uname().sysname == "Darwin":
                    txt = txt.replace('typeface="Noto Sans CJK SC"', f'typeface="{sans_f}"')
                    txt = txt.replace('typeface="Noto Serif CJK SC"', f'typeface="{serif_f}"')
                # Apply metric calibration BEFORE replacing narrow KaiTi/FangSong font names
                if item.filename.startswith("ppt/slides/") and any(f'typeface="{wf}"' in txt for wf in _NARROW_WIN_SERIF_FONTS):
                    txt = _calibrate_narrow_serif_paragraphs(txt, _NARROW_WIN_SERIF_FONTS, serif_f)
                for wf in _WIN_SERIF_FONTS:
                    if f'typeface="{wf}"' in txt:
                        txt = txt.replace(f'typeface="{wf}"', f'typeface="{serif_f}"')
                for wf in _WIN_SANS_FONTS:
                    if f'typeface="{wf}"' in txt:
                        txt = txt.replace(f'typeface="{wf}"', f'typeface="{sans_f}"')
                raw = txt.encode("utf-8")
            zout.writestr(item, raw)
    return dst_pptx


def _extract_srgb(el: ET.Element | None) -> str | None:
    if el is None:
        return None
    srgb = el.find(".//a:srgbClr", _NS)
    if srgb is not None and srgb.attrib.get("val"):
        return f"#{str(srgb.attrib['val']).strip().upper()}"
    return None


def render_all_pptx_slides(
    pptx_path: Path | str,
    out_dir: Path | str,
    canvas_size: tuple[int, int] = (1920, 1080),
    existing_slides_dir: Path | str | None = None,
) -> dict[int, Path]:
    """Render every slide of a PPTX into crisp 1080p PNGs (soffice+pdftoppm, else pre-rendered/Pillow)."""
    pptx_p = Path(pptx_path)
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    rendered: dict[int, Path] = {}

    if existing_slides_dir and Path(existing_slides_dir).is_dir():
        for png in sorted(Path(existing_slides_dir).glob("slide_*.png")):
            m = re.search(r"slide_0*(\d+)", png.stem)
            if m:
                rendered[int(m.group(1))] = png

    # Count slides in PPTX
    with zipfile.ZipFile(str(pptx_p), "r") as zf:
        slide_nums = sorted(
            int(Path(n).stem.replace("slide", ""))
            for n in zf.namelist()
            if n.startswith("ppt/slides/slide") and n.endswith(".xml") and Path(n).stem.replace("slide", "").isdigit()
        )
    if all(n in rendered for n in slide_nums) and slide_nums:
        # Fail-fast pixel audit on pre-rendered slides so un-fontprepped PNGs with Symbol/PUA crossed boxes (☒) never enter the cache or MP4!
        from smartcourse.runtime.visual_gate import check_missing_glyph_boxes_png

        bad_slides: list[str] = []
        for sn in slide_nums:
            ok_g, det_g, _ = check_missing_glyph_boxes_png(rendered[sn])
            if not ok_g:
                bad_slides.append(f"slide_{sn:02d}({rendered[sn].name},boxes={det_g.get('crossed_box_count')})")
        if bad_slides:
            raise RuntimeError(
                "Pre-rendered slides in --existing-slides-dir contain missing-glyph crossed boxes (☒); "
                "re-export PPTX through _prepare_font_substituted_pptx_for_render(): " + ", ".join(bad_slides)
            )
        return rendered

    # Attempt LibreOffice soffice -> PDF -> pdftoppm using a render-only font-mapped scratch copy (original .pptx stays untouched!)
    tmp_env_dir = out_p / "_soffice_tmp"
    lo_profile = tmp_env_dir / "lo_profile"
    tmp_env_dir.mkdir(parents=True, exist_ok=True)
    lo_profile.mkdir(parents=True, exist_ok=True)
    fc_conf = _write_fontconfig_for_render(tmp_env_dir)
    env = {
        **os.environ,
        "FONTCONFIG_FILE": str(fc_conf.resolve()),
        "TMPDIR": str(tmp_env_dir),
        "TEMP": str(tmp_env_dir),
        "TMP": str(tmp_env_dir),
    }
    try:
        render_pptx = _prepare_font_substituted_pptx_for_render(pptx_p, tmp_env_dir / f"_render_{pptx_p.name}")
        lo_uri = "file://" + urllib.parse.quote(str(lo_profile.resolve()))
        pdf_out = tmp_env_dir / f"{render_pptx.stem}.pdf"
        subprocess.run(
            ["soffice", f"-env:UserInstallation={lo_uri}", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_env_dir), str(render_pptx)],
            check=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=120,
            env=env,
        )
        if pdf_out.is_file():
            prefix = tmp_env_dir / "page"
            subprocess.run(
                ["pdftoppm", "-png", "-r", "150", str(pdf_out), str(prefix)],
                check=True,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=90,
                env=env,
            )
            for pg_png in sorted(tmp_env_dir.glob("page-*.png")):
                m = re.search(r"page-0*(\d+)$", pg_png.stem)
                if not m:
                    continue
                s_num = int(m.group(1))
                dst = out_p / f"slide_{s_num:02d}.png"
                im = Image.open(pg_png).convert("RGB").resize(canvas_size, Image.LANCZOS)
                im.save(dst)
                rendered[s_num] = dst
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        pass

    # For any still-unrendered slide (e.g. headless Linux without soffice), use export_slide_png Pillow preview
    from smartcourse.contracts.pptx_theme import export_slide_png

    for s_num in slide_nums:
        if s_num not in rendered:
            dst = out_p / f"slide_{s_num:02d}.png"
            export_slide_png(pptx_p, s_num, dst, tmp_env_dir, canvas_size=canvas_size)
            rendered[s_num] = dst
    return rendered


def parse_pptx_structure(pptx_path: Path | str, media_out_dir: Path | str | None = None) -> tuple[list[SlideCompilation], dict[str, Any]]:
    """Parse deep PPTX XML structure across all slides without requiring python-pptx."""
    pptx_p = Path(pptx_path)
    slides_out: list[SlideCompilation] = []
    layout_styles: dict[str, dict[str, Any]] = {}

    with zipfile.ZipFile(str(pptx_p), "r") as zf:
        names = set(zf.namelist())
        sw_emu, sh_emu = 12192000, 6858000
        if "ppt/presentation.xml" in names:
            p_root = ET.fromstring(zf.read("ppt/presentation.xml"))
            sz = p_root.find("p:sldSz", _NS)
            if sz is not None:
                sw_emu = int(sz.attrib.get("cx", sw_emu))
                sh_emu = int(sz.attrib.get("cy", sh_emu))
        slide_area = max(float(sw_emu * sh_emu), 1.0)

        slide_files = resolve_pptx_slide_xml_order(zf)

        for idx, sf in enumerate(slide_files, start=1):
            root = ET.fromstring(zf.read(sf))
            bg_el = root.find(".//p:cSld/p:bg", _NS)
            bg_hex = _extract_srgb(bg_el.find(".//a:solidFill", _NS)) if bg_el is not None else None

            texts: list[str] = []
            shape_candidates: list[tuple[str, str, float, float]] = []  # (ph_type, text, yn, max_pt)
            equations: list[str] = []
            tables: list[list[list[str]]] = []
            fills: Counter[str] = Counter()
            tcols: Counter[str] = Counter()
            fonts_pt: list[float] = []
            card_area = 0.0

            # Shapes & text boxes
            for sp in root.findall(".//p:spTree/p:sp", _NS):
                ph_el = sp.find("p:nvSpPr/p:nvPr/p:ph", _NS)
                ph_type = str(ph_el.attrib.get("type", "")).strip() if ph_el is not None else ""
                xfrm = sp.find("p:spPr/a:xfrm", _NS)
                ext = xfrm.find("a:ext", _NS) if xfrm is not None else None
                off = xfrm.find("a:off", _NS) if xfrm is not None else None
                yn = (int(off.attrib.get("y", 0)) / max(float(sh_emu), 1.0)) if off is not None else 0.5
                sp_pr = sp.find("p:spPr", _NS)
                fc = _extract_srgb(sp_pr.find("a:solidFill", _NS)) if sp_pr is not None else None
                if fc:
                    fills[fc] += 1
                    if ext is not None and off is not None:
                        ar = (int(ext.attrib.get("cx", 0)) * int(ext.attrib.get("cy", 0))) / slide_area
                        if 0.12 <= ar <= 0.78 and 0.12 <= yn <= 0.86 and fc != bg_hex:
                            card_area += ar

                tx = sp.find("p:txBody", _NS)
                if tx is not None:
                    # Extract OMML equations if present
                    for om in tx.findall(".//m:oMath", _NS):
                        eq_t = _decode_symbol_pua("".join(t.text or "" for t in om.findall(".//m:t", _NS)).strip())
                        if eq_t:
                            equations.append(eq_t)
                    paras = []
                    sp_max_pt = 0.0
                    for p_el in tx.findall("a:p", _NS):
                        run_parts: list[str] = []
                        for child in p_el:
                            tag = child.tag.split("}")[-1]
                            if tag == "r":
                                r_pr = child.find("a:rPr", _NS)
                                r_txt_el = child.find("a:t", _NS)
                                r_txt = _decode_symbol_pua(r_txt_el.text or "") if r_txt_el is not None else ""
                                base_val = 0
                                if r_pr is not None:
                                    if r_pr.attrib.get("sz"):
                                        try:
                                            pt_v = round(int(r_pr.attrib["sz"]) / 100.0, 1)
                                            fonts_pt.append(pt_v)
                                            sp_max_pt = max(sp_max_pt, pt_v)
                                        except ValueError:
                                            pass
                                    if r_pr.attrib.get("baseline"):
                                        try:
                                            base_val = int(r_pr.attrib["baseline"])
                                        except ValueError:
                                            base_val = 0
                                    rc = _extract_srgb(r_pr.find("a:solidFill", _NS))
                                    if rc:
                                        tcols[rc] += 1
                                if r_txt:
                                    if base_val >= 10000 and len(r_txt.strip()) <= 4 and run_parts and re.search(r"[A-Za-z0-9)\]]$", run_parts[-1].strip()):
                                        run_parts.append(f"^{r_txt.strip()}")
                                    elif base_val <= -10000 and len(r_txt.strip()) <= 4 and run_parts and re.search(r"[A-Za-z]$", run_parts[-1].strip()):
                                        run_parts.append(f"_{r_txt.strip()}")
                                    else:
                                        run_parts.append(r_txt)
                            elif tag == "fld":
                                fld_t = _decode_symbol_pua("".join(t.text or "" for t in child.findall(".//a:t", _NS)))
                                if fld_t:
                                    run_parts.append(fld_t)
                        p_txt = "".join(run_parts).strip()
                        if p_txt:
                            paras.append(p_txt)
                    if paras:
                        joined_p = " ".join(paras).strip()
                        # Drop footer/date/slide-number placeholders and pure date/page-number noise!
                        if ph_type in ("dt", "sldNum", "ftr") or _is_date_or_page_noise(joined_p, idx):
                            continue
                        texts.append(joined_p)
                        shape_candidates.append((ph_type, joined_p, yn, sp_max_pt))

            # Tables (a:tbl)
            for tbl in root.findall(".//a:tbl", _NS):
                t_rows: list[list[str]] = []
                for tr in tbl.findall("a:tr", _NS):
                    row = []
                    for tc in tr.findall("a:tc", _NS):
                        cell_t = " ".join(
                            "".join(t.text or "" for t in p_el.findall(".//a:t", _NS)).strip()
                            for p_el in tc.findall(".//a:p", _NS)
                        ).strip()
                        row.append(cell_t)
                    if any(row):
                        t_rows.append(row)
                if t_rows:
                    tables.append(t_rows)

            # Inline equations in plain text (lines containing '=' with mathematical symbols; stop before CJK prose)
            for tx_line in texts:
                for m_eq in re.findall(r"[A-Za-zθθηωΣ][A-Za-z0-9_()\s]*=\s*[^\u4e00-\u9fff，。；\n]{2,48}", tx_line):
                    eq_c = _decode_symbol_pua(m_eq.strip())
                    if eq_c and not _is_trivial_const_eq(eq_c) and eq_c not in equations:
                        equations.append(eq_c)
            equations = _sort_equations_substantive_first(equations)

            # Connectors & animations
            connectors = len(root.findall(".//p:spTree/p:cxnSp", _NS))
            anim_nodes = len(root.findall(".//p:timing//p:spTgt", _NS))

            # Relationships: embedded images & speaker notes
            rels_file = f"ppt/slides/_rels/{Path(sf).name}.rels"
            emb_imgs: list[str] = []
            notes_txt = ""
            if rels_file in names:
                rel_root = ET.fromstring(zf.read(rels_file))
                for rel in rel_root.findall("rel:Relationship", _NS):
                    rtype = rel.attrib.get("Type", "")
                    tgt = rel.attrib.get("Target", "")
                    if rtype.endswith("/image") and tgt:
                        norm_media = "ppt/" + tgt.lstrip("./").replace("../", "")
                        if norm_media in names:
                            if media_out_dir is not None:
                                mdir = Path(media_out_dir)
                                mdir.mkdir(parents=True, exist_ok=True)
                                out_m = mdir / f"s{idx:02d}_{Path(norm_media).name}"
                                out_m.write_bytes(zf.read(norm_media))
                                emb_imgs.append(str(out_m))
                            else:
                                emb_imgs.append(norm_media)
                    elif rtype.endswith("/notesSlide") and tgt:
                        norm_notes = "ppt/" + tgt.lstrip("./").replace("../", "")
                        if norm_notes in names:
                            n_root = ET.fromstring(zf.read(norm_notes))
                            notes_txt = " ".join(
                                (t.text or "").strip() for t in n_root.findall(".//a:t", _NS) if (t.text or "").strip()
                            )

            # Select genuine slide title: explicit title placeholder > top-half non-fragment largest heading
            title = ""
            title_idx = -1
            has_explicit_ph = False
            for ci, (pht, txt_c, yn_c, pt_c) in enumerate(shape_candidates):
                if pht in ("ctrTitle", "title") and not _is_date_or_page_noise(txt_c, idx):
                    title = txt_c[:80]
                    title_idx = ci
                    has_explicit_ph = True
                    break
            if not title and shape_candidates:
                def _is_weak_heading(t: str) -> bool:
                    ts = t.strip()
                    return (
                        len(ts) <= 4
                        or ts.endswith(("：", ":"))
                        or ts.startswith(("(", "（", "解：", "解:", "那么", "其中", "注："))
                        or (ts.endswith("。") and len(ts) > 22)
                    )

                top_cands = [
                    (ci, txt_c, yn_c, pt_c)
                    for ci, (_pht, txt_c, yn_c, pt_c) in enumerate(shape_candidates)
                    if not _is_date_or_page_noise(txt_c, idx) and len(txt_c) <= 80
                ]
                if top_cands:
                    best = min(
                        top_cands,
                        key=lambda it: (1 if _is_weak_heading(it[1]) else 0, 0 if it[2] < 0.45 else 1, -it[3], it[0]),
                    )
                    title_idx = best[0]
                    title = best[1][:80]
            if not title:
                title = texts[0][:80] if texts else f"第 {idx} 页"
                title_idx = 0 if texts else -1
            body = [t for ti, t in enumerate(texts) if ti != title_idx]
            s_type = _classify_slide_type_heuristic(idx, len(slide_files), title, body, tables, equations, emb_imgs)

            ov = SlideStyleOverride(
                slide_num=idx,
                layout_role=s_type,
                bg_hex=bg_hex,
                dominant_fills=[c for c, _ in fills.most_common(4)],
                dominant_text_colors=[c for c, _ in tcols.most_common(4)],
                font_sizes_pt=sorted(set(fonts_pt))[:8],
                card_area_ratio=round(min(1.0, card_area), 4),
                has_embedded_images=bool(emb_imgs),
            )
            layout_styles.setdefault(
                s_type,
                {
                    "card_container_mode": "card_panels" if card_area >= 0.22 else "open_canvas",
                    "typical_font_sizes_pt": ov.font_sizes_pt,
                    "sample_slides": [],
                },
            )
            layout_styles[s_type]["sample_slides"].append(idx)

            slides_out.append(
                SlideCompilation(
                    slide_num=idx,
                    title=title,
                    body_texts=body,
                    speaker_notes=notes_txt,
                    tables=tables,
                    equations=equations,
                    connector_count=connectors,
                    embedded_images=emb_imgs,
                    animation_count=anim_nodes,
                    slide_type=s_type,
                    teaching_goal=f"理解“{title}”的核心内容与关键机制",
                    core_concepts=_extract_concepts_heuristic(title, body),
                    computable=bool(equations or tables or any(k in (title + " " + " ".join(body)) for k in ("模型", "公式", "计算", "方程", "算法", "矩阵", "概率", "学习率", "背包", "工作流程"))),
                    style_override=ov.to_dict(),
                    has_explicit_title_placeholder=has_explicit_ph,
                )
            )

    # Second pass: filter repeated running headers / decorative banners shared by >= 3 slides on non-first occurrences
    title_freq: Counter[str] = Counter(s.title for s in slides_out if s.title and not s.has_explicit_title_placeholder)
    first_seen: dict[str, int] = {}
    for sl in slides_out:
        if sl.title and sl.title not in first_seen:
            first_seen[sl.title] = sl.slide_num
    for sl in slides_out:
        if (not sl.has_explicit_title_placeholder) and title_freq.get(sl.title, 0) >= 3 and sl.slide_num > first_seen.get(sl.title, 0):
            alt = next(
                (
                    b.strip()[:48]
                    for b in sl.body_texts
                    if b.strip()
                    and not _is_date_or_page_noise(b, sl.slide_num)
                    and title_freq.get(b.strip(), 0) < 3
                    and 3 <= len(b.strip()) <= 48
                ),
                "",
            )
            if alt:
                sl.title = alt
                sl.teaching_goal = f"理解“{alt}”的核心内容与关键机制"

    return slides_out, layout_styles


def _classify_slide_type_heuristic(
    idx: int,
    total: int,
    title: str,
    body: list[str],
    tables: list[Any],
    equations: list[str],
    emb_imgs: list[str],
) -> str:
    joined = (title + " " + " ".join(body)).lower()
    if idx == 1:
        return "cover"
    if any(k in title for k in ("目录", "本章内容", "提纲", "大纲")):
        return "toc"
    if any(k in title for k in ("总结", "小结", "回顾")):
        return "summary"
    if re.match(r"^\d+\.\d+", title.strip()) and len(" ".join(body)) < 40 and not emb_imgs:
        return "section"
    if tables:
        return "table"
    if any(k in joined for k in ("算法", "背包", "动态规划", "步骤", "迭代")):
        return "algorithm"
    if any(k in joined for k in ("工作流程", "示例", "例题", "案例")):
        return "example"
    if equations:
        return "formula"
    if emb_imgs and len(" ".join(body)) < 80:
        return "diagram"
    if idx == total and any(k in joined for k in ("小结", "总结", "作业")):
        return "summary"
    return "definition"


def _extract_concepts_heuristic(title: str, body: list[str]) -> list[str]:
    _EN_STOPWORDS = frozenset(
        {
            "on", "in", "of", "to", "is", "be", "at", "by", "or", "as", "an", "if", "so", "no", "up", "we", "it",
            "for", "the", "and", "are", "was", "can", "not", "has", "had", "but", "its", "all", "any", "may",
            "via", "our", "out", "now", "see", "use", "let", "how", "why", "who", "you", "two", "one", "set",
            "with", "from", "that", "this", "then", "than", "when", "what", "will", "have", "been", "into",
            "each", "more", "most", "some", "such", "only", "also", "over", "does", "used", "using", "given",
            "these", "those", "where", "which", "while", "about", "after", "under", "between",
        }
    )
    clean_title = re.sub(r"^\s*(?:§\s*)?\d+(?:\.\d+)*\s*", "", str(title or "")).strip()
    joined = f"{clean_title} " + " ".join(str(b) for b in body)
    # Remove raw matrix/array literals (e.g. [[a00, a01], [a10, a11]]) before splitting so fragments like "[[a00" never appear
    joined = re.sub(r"\[[^\]]*\]", " ", joined)
    tokens = [t.strip(" •·-—\"'“”[](){}") for t in re.split(r"[：:，,。；;、\s（）()]+", joined)]
    seen: list[str] = []
    for tk in tokens:
        if not (2 <= len(tk) <= 12):
            continue
        if tk.lower() in _EN_STOPWORDS:
            continue
        if tk.isdigit() or any(ch in tk for ch in "[]{}<>\\=∂⇒€∑∫√"):
            continue
        if tk.endswith((":", "：", "+", "-", "若", "将", "当")):
            continue
        if re.fullmatch(r"\d+(?:\.\d+)+", tk):
            continue
        # Avoid duplicating the slide title or repeating boundary 2-char suffix/prefix with previous concept
        if clean_title and (tk == clean_title or tk in clean_title):
            continue
        if any(tk == s or tk in s or s in tk for s in seen):
            continue
        if seen and len(seen[-1]) >= 2 and len(tk) >= 2 and seen[-1][-2:] == tk[:2]:
            continue
        seen.append(tk)
        if len(seen) >= 4:
            break
    return seen or ([clean_title[:12]] if clean_title else [str(title or "")[:12]])


def enrich_slide_with_vlm(
    slide: SlideCompilation,
    llm: LLMClient | None,
) -> SlideCompilation:
    """Cross-check PPTX XML structure against the actual rendered PNG using Qwen4 multimodal VLM."""
    if llm is None or not llm.enabled:
        return slide
    img_p = Path(slide.rendered_png) if slide.rendered_png else None
    if img_p is not None and not img_p.is_file():
        img_p = None

    sys_p = (
        "你是高校课件多模态编译器。同时结合 PPT 原始结构文本与页面截图理解每一页教学内容。"
        "特别注意：有些页面主体是图片形式的公式、流程图或结构图，请从截图中准确读取文字、公式、节点和连接关系。"
        "数学严谨性硬性要求：\n"
        "1. 必须忠实保留截图中的每一个正负号、等式移项方向以及几何边长对应关系（例如斜边与直角边关系、带负号的导数或变化率），绝不可调换变量位置或遗漏负号。\n"
        "2. 严格区分有限差分的平均量（如含 Δt 或 Δx 的平均变化率）与取极限/求导得到的瞬时量（如导数表达式，不含有限增量 Δ），并在公式列表中完整区分。\n"
        "3. 如果当前结构标题缺失、仅是页码/日期或过长，请在 slide_title 中提炼 6~22 字的准确中文页面标题。\n"
        "4. 如果截图无法辨认，必须在 unrecognized_warning 中明确说明，严禁编造无关内容。"
        "严格只输出单个合法 JSON 对象。"
    )
    usr_p = (
        f"第 {slide.slide_num} 页结构信息：\n"
        f"标题：{slide.title}\n"
        f"正文片段：{json.dumps(slide.body_texts[:8], ensure_ascii=False)}\n"
        f"已有公式：{json.dumps(slide.equations[:12], ensure_ascii=False)}\n"
        f"表格数量：{len(slide.tables)}，内嵌图片数：{len(slide.embedded_images)}，备注：{slide.speaker_notes[:120]}\n"
        f"请输出 JSON：\n"
        "{\n"
        '  "slide_title": "准确简洁的本页中文标题",\n'
        '  "slide_type": "cover|toc|section|definition|formula|diagram|table|algorithm|example|summary",\n'
        '  "teaching_goal": "一句话教学目标",\n'
        '  "core_concepts": ["核心概念1", "核心概念2"],\n'
        '  "extracted_equations": ["从图或文本读出的完整数学公式（保留正负号与平均/瞬时记号）"],\n'
        '  "modifiable_variables": ["可干预参数或变量名（不含正交单位基矢 i,j,k）"],\n'
        '  "common_misconceptions": ["学生容易产生的误解"],\n'
        '  "visual_relationships": ["图中节点、连线、几何约束或推导关系"],\n'
        '  "computable": true,\n'
        '  "suggested_animation_focus": "适合动态演示的视觉重点",\n'
        '  "unrecognized_warning": ""\n'
        "}"
    )
    try:
        from smartcourse.agents.base import extract_json_object

        raw, _ = llm.chat(sys_p, usr_p, image_path=img_p, temperature=0.1, max_tokens=2000)
        js = extract_json_object(raw)
        if not js:
            return slide
        vlm_title = _decode_symbol_pua(str(js.get("slide_title", "")).strip())
        if vlm_title and not _is_date_or_page_noise(vlm_title, slide.slide_num):
            cur_t = str(slide.title or "").strip()
            if (
                not slide.has_explicit_title_placeholder
                or not cur_t
                or cur_t.startswith("第 ")
                or _is_date_or_page_noise(cur_t, slide.slide_num)
                or len(cur_t) <= 4
                or len(cur_t) > 36
                or cur_t.endswith(("：", ":"))
                or cur_t.startswith(("(", "（"))
                or "=" in cur_t
            ):
                slide.title = vlm_title[:48]
        st = str(js.get("slide_type", slide.slide_type))
        if st in SLIDE_TYPES:
            slide.slide_type = st
        if js.get("teaching_goal"):
            slide.teaching_goal = str(js["teaching_goal"])[:120]
        if isinstance(js.get("core_concepts"), list) and js["core_concepts"]:
            slide.core_concepts = [str(x)[:24] for x in js["core_concepts"][:6]]
        if isinstance(js.get("extracted_equations"), list):
            for eq in js["extracted_equations"]:
                eq_s = _decode_symbol_pua(str(eq).strip())
                if eq_s and eq_s not in slide.equations:
                    slide.equations.append(eq_s)
            slide.equations = _sort_equations_substantive_first(slide.equations)
        if isinstance(js.get("modifiable_variables"), list):
            slide.modifiable_variables = [str(x)[:24] for x in js["modifiable_variables"][:6]]
        if isinstance(js.get("common_misconceptions"), list):
            slide.common_misconceptions = [str(x)[:60] for x in js["common_misconceptions"][:4]]
        if isinstance(js.get("visual_relationships"), list):
            slide.visual_relationships = [str(x)[:80] for x in js["visual_relationships"][:6]]
        if isinstance(js.get("computable"), bool):
            slide.computable = js["computable"]
        if js.get("suggested_animation_focus"):
            slide.suggested_animation_focus = str(js["suggested_animation_focus"])[:80]
        if js.get("unrecognized_warning"):
            slide.unrecognized_warning = str(js["unrecognized_warning"])[:160]
        slide.vlm_verified = True
    except Exception as exc:
        slide.unrecognized_warning = f"vlm_call_failed:{exc}"
    return slide


def build_course_knowledge_graph(slides: list[SlideCompilation]) -> dict[str, Any]:
    """Construct slide-linked course knowledge graph connecting prerequisites and downstream topics."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    concept_first_slide: dict[str, int] = {}

    for sl in slides:
        s_node_id = f"slide_{sl.slide_num:02d}"
        nodes.append(
            {
                "id": s_node_id,
                "slide_num": sl.slide_num,
                "title": sl.title,
                "slide_type": sl.slide_type,
                "concepts": sl.core_concepts,
                "computable": sl.computable,
            }
        )
        if sl.slide_num > 1:
            edges.append({"src": f"slide_{sl.slide_num - 1:02d}", "dst": s_node_id, "relation": "next_in_lecture"})
        for c in sl.core_concepts:
            if c in concept_first_slide and concept_first_slide[c] < sl.slide_num:
                edges.append(
                    {
                        "src": f"slide_{concept_first_slide[c]:02d}",
                        "dst": s_node_id,
                        "relation": "prerequisite_concept",
                        "concept": c,
                    }
                )
            else:
                concept_first_slide[c] = sl.slide_num
    return {"nodes": nodes, "edges": edges}


def _parse_cartesian_basis_terms(raw_eq: str) -> dict[str, Any] | None:
    """Parse ANY Cartesian unit-basis vector equation preserving exact component variable names and +/- signs.

    Supports arbitrary variable names (e.g. ``r_1 = x_1 i + y_1 j + z_1 k``, ``a = a_x î - a_y ĵ + a_z k̂``,
    ``v = v_x \\hat{i} - v_y \\hat{j}``). Returns None if the expression is not a pure linear basis expansion.
    """
    if "=" not in raw_eq:
        return None
    lhs_raw, rhs_raw = raw_eq.split("=", 1)
    # Normalize LaTeX/Unicode unit-vector hats without erasing signs
    norm_rhs = rhs_raw.strip()
    norm_rhs = re.sub(r"\\(?:hat|mathbf|boldsymbol|vec)\s*\{([ijk])\}", r"\1", norm_rhs)
    norm_rhs = norm_rhs.replace("î", "i").replace("ĵ", "j").replace("k̂", "k").replace("−", "-").replace("–", "-")
    norm_rhs = re.sub(r"\^", "", norm_rhs)
    # Reject compound parenthesized or cross/dot/differential terms (handled separately or flagged uncompiled)
    if any(sym in norm_rhs for sym in ("×", "\\times", "·", "\\cdot", "/", "(", ")")):
        return None

    # Tokenize signed terms like "+ x_1 i", "- y_1 j", "+ z_1 k"
    axis_map = {"i": "x", "j": "y", "k": "z"}
    term_pat = re.compile(r"([+\-]?)\s*([A-Za-z][A-Za-z0-9_]*)\s*\*?\s*([ijk])(?![A-Za-z0-9_])")
    matches = list(term_pat.finditer(norm_rhs))
    if len(matches) < 2:
        return None
    # Verify the matched terms cover the entire RHS (ignoring whitespace) so no dropped terms slip through!
    covered = "".join(m.group(0) for m in matches)
    if re.sub(r"\s+", "", covered) != re.sub(r"\s+", "", norm_rhs):
        return None

    axes: list[str] = []
    params: list[str] = []
    signs: list[int] = []
    for m in matches:
        sgn = -1 if m.group(1) == "-" else 1
        cname = m.group(2)
        ax = axis_map[m.group(3)]
        if cname in {"i", "j", "k"} or ax in axes:
            return None
        axes.append(ax)
        params.append(cname)
        signs.append(sgn)

    lhs_clean = re.sub(r"\\(?:vec|mathbf|boldsymbol)\s*\{([^}]+)\}", r"\1", lhs_raw.strip())
    lhs_clean = re.sub(r"[^A-Za-z0-9_]", "", lhs_clean) or "vec"
    if not lhs_clean[0].isalpha():
        lhs_clean = "vec"
    return {"name": lhs_clean, "axes": axes, "params": params, "signs": signs, "raw": raw_eq}


def _extract_slide_original_param_values(slide: SlideCompilation, param_names: list[str]) -> dict[str, float]:
    """Scan slide equations and body text for explicit numerical values assigned to any parameter name."""
    corpus = "\n".join(list(slide.equations) + list(slide.body_texts))
    found: dict[str, float] = {}
    for pname in param_names:
        m = re.search(rf"(?<![A-Za-z0-9_]){re.escape(pname)}\s*=\s*(-?\d+(?:\.\d+)?)(?![A-Za-z0-9_])", corpus)
        if m:
            try:
                found[pname] = round(float(m.group(1)), 4)
            except ValueError:
                pass
    return found


def _extract_paired_point_labels(slide: SlideCompilation) -> tuple[str, str]:
    """Extract geometric start/end point labels mentioned on the slide (e.g. '从点 P 指向点 Q' -> ('P', 'Q'))."""
    corpus = "\n".join(list(slide.visual_relationships) + list(slide.body_texts))
    m = re.search(r"(?:从|由)\s*点?\s*([A-Z])\s*点?\s*(?:指向|到|运动到|移至|至)\s*点?\s*([A-Z])", corpus)
    if m and m.group(1) != m.group(2):
        return m.group(1), m.group(2)
    return "", ""


def _semantic_aliases_for_vector_param(pname: str, axis: str, role: str, point_label: str = "") -> list[str]:
    """Generate semantic natural-language parameter aliases purely from coordinate axis, vector role, and slide point labels."""
    als = [pname]
    if "_" in pname:
        als.append(pname.replace("_", ""))
    if role == "start":
        als.extend([f"初位置{axis}", f"初位置{axis}坐标", f"起点{axis}", f"起点{axis}坐标", f"初点{axis}", f"第一个{axis}"])
    elif role == "end":
        als.extend([f"末位置{axis}", f"末位置{axis}坐标", f"终点{axis}", f"终点{axis}坐标", f"末点{axis}", f"末点{axis}坐标", f"第二个{axis}"])
    else:
        als.extend([f"{axis}坐标", f"{axis}分量", f"{axis}方向分量"])
    if point_label:
        pt = point_label.strip()
        als.extend([
            f"{pt}点的{axis}坐标",
            f"{pt}点{axis}坐标",
            f"点{pt}的{axis}坐标",
            f"{pt}点的{axis}分量",
            f"{pt}点{axis}分量",
            f"{pt}点的{axis}",
            f"{pt}点{axis}",
        ])
    return list(dict.fromkeys(als))


def _try_compile_vector_basis_module(raw_eq: str, slide: SlideCompilation, domain_tag: str) -> ExecutableStateModule | None:
    """General semantic compiler for Cartesian unit-basis vector equations (arbitrary variable names & signs).

    1. Parses ALL Cartesian basis expansions on the slide preserving exact +/- component signs.
    2. Automatically detects paired vectors (start -> end) when two expansions share axes and a difference equation
       exists on the slide (e.g. ``Δr = r_2 - r_1``, ``Δv = v_2 - v_1``, ``Δp = p_B - p_A``), with ZERO hardcoded names.
    3. Distinguishes original slide numerical data (``data_origin="slide_original"``) from symbolic-only slides
       (``data_origin="illustrative_example"``) and writes explicit ``vector_semantics`` into ``module.bindings``.
    4. Never treats orthogonal unit basis vectors i, j, k as free scalar parameters.
    """
    primary = _parse_cartesian_basis_terms(raw_eq)
    if primary is None:
        return None

    # Parse all distinct Cartesian basis expansions across the slide
    parsed_vecs: list[dict[str, Any]] = [primary]
    seen_names = {primary["name"]}
    for eq in _sort_equations_substantive_first(slide.equations):
        pv = _parse_cartesian_basis_terms(eq)
        if pv is not None and pv["name"] not in seen_names and pv["axes"] == primary["axes"]:
            if not (set(pv["params"]) & set(primary["params"])):
                parsed_vecs.append(pv)
                seen_names.add(pv["name"])

    # Detect paired difference relationship (e.g. Δr = r_2 - r_1 or v_b - v_a) directly from slide equations!
    pair_start: dict[str, Any] | None = None
    pair_end: dict[str, Any] | None = None
    diff_name = ""
    if len(parsed_vecs) >= 2:
        eq_blob = " ".join(slide.equations).replace("−", "-").replace("–", "-")
        for va in parsed_vecs:
            for vb in parsed_vecs:
                if va["name"] == vb["name"]:
                    continue
                m_diff = re.search(
                    rf"([Δδ]?[A-Za-z][A-Za-z0-9_]*)\s*=\s*{re.escape(vb['name'])}\s*-\s*{re.escape(va['name'])}(?![A-Za-z0-9_])",
                    eq_blob,
                )
                if m_diff:
                    pair_start, pair_end = va, vb
                    diff_name = m_diff.group(1)
                    break
            if pair_start is not None:
                break

    active_vecs: list[tuple[dict[str, Any], str]] = (
        [(pair_start, "start"), (pair_end, "end")]
        if (pair_start is not None and pair_end is not None)
        else [(primary, "single")]
    )
    all_param_names = [p for v, _ in active_vecs for p in v["params"]]
    orig_vals = _extract_slide_original_param_values(slide, all_param_names)
    data_origin = "slide_original" if len(orig_vals) == len(all_param_names) else "illustrative_example"

    param_schema: dict[str, dict[str, Any]] = {}
    init_theta: dict[str, Any] = {}
    param_lines: list[str] = []
    calc_lines: list[str] = []
    ret_items: list[str] = []
    sem_vectors: list[dict[str, Any]] = []

    start_pt_lbl, end_pt_lbl = _extract_paired_point_labels(slide)
    # Deterministic non-degenerate illustrative defaults ONLY when slide provides pure symbols without numbers
    for v_idx, (vec, role) in enumerate(active_vecs):
        vname = vec["name"]
        pt_lbl = start_pt_lbl if role == "start" else (end_pt_lbl if role == "end" else "")
        signed_exprs: list[str] = []
        dir_keys: list[str] = []
        for ax_i, (ax, pname, sgn) in enumerate(zip(vec["axes"], vec["params"], vec["signs"])):
            param_schema[pname] = {
                "type": "float",
                "min": -50.0,
                "max": 50.0,
                "step": 0.5,
                "axis": ax,
                "vec_role": role,
                "vec_name": vname,
                "sign": sgn,
                "aliases": _semantic_aliases_for_vector_param(pname, ax, role, point_label=pt_lbl),
            }
            if pname in orig_vals:
                init_theta[pname] = orig_vals[pname]
            else:
                # Non-degenerate illustrative coordinates: start=(2,4,6), end=(5,8,6) if paired else (2,4,6)
                base_vals = (2.0, 4.0, 6.0)
                end_vals = (5.0, 8.0, 6.0)
                init_theta[pname] = (end_vals[ax_i] if role == "end" else base_vals[ax_i]) if ax_i < 3 else float(ax_i + 1)
            param_lines.append(f'    {pname} = float(theta["{pname}"])')
            s_var = f"_s_{vname}_{ax}"
            calc_lines.append(f"    {s_var} = ({'-' if sgn < 0 else ''}{pname})")
            signed_exprs.append(s_var)
            ret_items.append(f'"{pname}": round({pname}, 4)')

        sq_sum = " + ".join(f"({se})**2" for se in signed_exprs)
        mag_var = f"_mag_{vname}"
        calc_lines.append(f"    {mag_var} = round(float(math.sqrt({sq_sum})), 4)")
        ret_items.append(f'"{vname}_mag": {mag_var}')
        for ax, se in zip(vec["axes"], signed_exprs):
            d_var = f"_dir_{vname}_{ax}"
            d_key = f"{vname}_dir_{ax}"
            calc_lines.append(f"    {d_var} = round({se} / {mag_var}, 4) if {mag_var} > 1e-9 else 0.0")
            ret_items.append(f'"{d_key}": {d_var}')
            dir_keys.append(f"eval.{d_key}")
        sem_vectors.append(
            {
                "name": vname,
                "role": role,
                "axes": list(vec["axes"]),
                "params": list(vec["params"]),
                "signs": list(vec["signs"]),
                "mag_key": f"eval.{vname}_mag",
                "dir_keys": dir_keys,
            }
        )

    disp_sem: dict[str, Any] | None = None
    primary_result_key = f"eval.{active_vecs[0][0]['name']}_mag"
    if len(active_vecs) == 2:
        v_a, v_b = active_vecs[0][0], active_vecs[1][0]
        d_vars: list[str] = []
        d_keys: list[str] = []
        for ax in v_a["axes"]:
            dv = f"d_{ax}"
            calc_lines.append(f"    {dv} = round(_s_{v_b['name']}_{ax} - _s_{v_a['name']}_{ax}, 4)")
            d_vars.append(dv)
            d_keys.append(f"eval.{dv}")
            ret_items.append(f'"{dv}": {dv}')
        d_sq = " + ".join(f"({dv})**2" for dv in d_vars)
        calc_lines.append(f"    delta_mag = round(float(math.sqrt({d_sq})), 4)")
        ret_items.append('"delta_mag": delta_mag')
        primary_result_key = "eval.delta_mag"
        disp_sem = {
            "name": diff_name or f"Δ{v_a['name']}",
            "from_vec": v_a["name"],
            "to_vec": v_b["name"],
            "axes": list(v_a["axes"]),
            "delta_keys": d_keys,
            "mag_key": "eval.delta_mag",
        }

    pred_key = primary_result_key
    source = (
        "import math\n\n"
        "def node_eval(theta, state):\n"
        + "\n".join(param_lines)
        + "\n"
        + "\n".join(calc_lines)
        + "\n    return {"
        + ", ".join(ret_items)
        + "}\n\n"
        "def pred_nonzero_vec(d):\n"
        f'    return float(d["{pred_key}"]) > 1e-6\n'
    )
    try:
        compile_kernel_module(source)
    except Exception:
        return None
    mod = ExecutableStateModule(
        slide_id=f"{domain_tag}_s{slide.slide_num:02d}",
        domain=domain_tag,
        params_schema=param_schema,
        initial_theta=init_theta,
        kernel_source=source,
        predicates=["nonzero_vec"],
        bindings={
            "formula_panel:result": primary_result_key,
            "state_table:values": "eval",
            "data_origin": data_origin,
            "data_origin_note": (
                "原课件给出数值参数"
                if data_origin == "slide_original"
                else "原页为纯符号公式，当前采用明确标注的扩展示例参数演示数值与方向关系"
            ),
            "vector_semantics": {
                "data_origin": data_origin,
                "vectors": sem_vectors,
                "displacement": disp_sem,
            },
        },
    )
    return mod if fuzz_verify_module(mod).passed else None


def _try_compile_formula_algebraic(slide: SlideCompilation, domain_tag: str) -> ExecutableStateModule | None:
    """General algebraic equation compiler for unseen STEM formulas (e.g., s = v0*t + 0.5*a*t^2)."""
    for raw_eq in _sort_equations_substantive_first(slide.equations):
        if "=" not in raw_eq or _is_trivial_const_eq(raw_eq):
            continue
        # Handle Cartesian unit basis vector expansions without treating i, j, k as scalar variables!
        vec_mod = _try_compile_vector_basis_module(raw_eq, slide, domain_tag)
        if vec_mod is not None:
            return vec_mod
        lhs, rhs = raw_eq.split("=", 1)
        if re.search(r"P\s*\([^)]*\|[^)]*\)", lhs):
            lhs_var = "posterior_prob"
        else:
            lhs_var = re.sub(r"[^A-Za-z0-9_]", "", lhs.strip())
        if not lhs_var or not lhs_var[0].isalpha():
            continue
        # Skip differential equations (e.g. dv = a dt, dx = v dt) which are not static algebraic scalar functions
        if lhs_var.lower() in {"dv", "dx", "dy", "dz", "dr", "ds", "du", "da", "dp", "dt"}:
            continue
        expr = rhs.strip()
        # Skip expressions that use orthogonal unit basis vectors i, j, k as vector notation
        if re.search(r"\bi\b", expr) and re.search(r"\bj\b", expr):
            continue
        # Normalize common math notation into clean Python arithmetic
        expr = expr.replace("×", "*").replace("·", "*").replace("−", "-").replace("^", "**")
        expr = expr.replace("²", "**2").replace("³", "**3").replace("½", "0.5")
        expr = re.sub(r"(\d)\s*([A-Za-z])", r"\1*\2", expr)
        expr = re.sub(r"([A-Za-z0-9_])\s*\(", r"\1*(", expr)
        # Support adjacent single/indexed identifiers separated by space or known physics pairs like v0t -> v0*t
        expr = re.sub(r"\bv0\s*t\b", "v0*t", expr)
        expr = re.sub(r"\ba\s*t\*\*2\b", "a*t**2", expr)
        expr = re.sub(r"\bm\s*g\s*h\b", "m*g*h", expr)
        expr = re.sub(r"\bI\s*R\b", "I*R", expr)
        # Extract variable identifiers
        reserved = {"math", "sin", "cos", "exp", "sqrt", "abs", "min", "max", "pi"}
        vars_found = []
        for tok in re.findall(r"\b[A-Za-z][A-Za-z0-9_]*\b", expr):
            if tok not in reserved and tok not in vars_found and tok != lhs_var:
                vars_found.append(tok)
        if not (1 <= len(vars_found) <= 6):
            continue
        if any(re.fullmatch(r"(?:[a-z]d[txrs]|d[txrsvu])", v.lower()) for v in vars_found):
            continue

        # Build safe sandboxed Python kernel source
        param_schema: dict[str, dict[str, Any]] = {}
        init_theta: dict[str, Any] = {}
        param_lines: list[str] = []
        for idx_v, vname in enumerate(vars_found):
            param_schema[vname] = {"type": "float", "min": -20.0, "max": 50.0, "step": 0.5}
            init_theta[vname] = round(2.0 + idx_v * 1.0, 2)
            param_lines.append(f'    {vname} = float(theta["{vname}"])')

        # Build clean arithmetic code
        expr_safe = re.sub(r"\b(sin|cos|exp|sqrt)\b", r"math.\1", expr)
        from smartcourse.contracts.math_semantics import infer_slide_units

        slide_units = infer_slide_units(slide.equations, slide.body_texts)
        slide_blob_rate = " ".join(list(slide.equations) + list(slide.body_texts))
        indep_var = vars_found[0] if len(vars_found) == 1 else ""
        has_rate_context = (
            len(vars_found) == 1
            and bool(indep_var)
            and bool(
                re.search(
                    rf"(?:Δ\s*{re.escape(indep_var)}|delta_{re.escape(indep_var)}|d{re.escape(lhs_var)}/d{re.escape(indep_var)}|平均速度|瞬时速度|平均变化率|瞬时变化率|导数|v̄|vbar)",
                    slide_blob_rate,
                    flags=re.IGNORECASE,
                )
            )
        )
        if has_rate_context:
            delta_var = f"delta_{indep_var}"
            rate_param_schema = {
                indep_var: {"type": "float", "min": -10.0, "max": 30.0, "step": 0.5, "aliases": [indep_var, "时刻", "自变量", f"时刻{indep_var}"]},
                delta_var: {"type": "float", "min": 0.001, "max": 10.0, "step": 0.1, "aliases": [delta_var, f"Δ{indep_var}", "时间间隔", "时间增量", "步长增量"]},
            }
            rate_init_theta = {indep_var: 2.0, delta_var: 1.0}
            expr_t_plus = re.sub(rf"\b{re.escape(indep_var)}\b", f"({indep_var} + {delta_var})", expr_safe)
            expr_t_eps_p = re.sub(rf"\b{re.escape(indep_var)}\b", f"({indep_var} + 1e-5)", expr_safe)
            expr_t_eps_m = re.sub(rf"\b{re.escape(indep_var)}\b", f"({indep_var} - 1e-5)", expr_safe)
            rate_source = (
                "import math\n\n"
                "def node_eval(theta, state):\n"
                f'    {indep_var} = float(theta["{indep_var}"])\n'
                f'    {delta_var} = float(theta["{delta_var}"])\n'
                f"    if abs({delta_var}) < 1e-9:\n"
                f"        {delta_var} = 1e-4\n"
                f"    val = round(float({expr_safe}), 6)\n"
                f"    val_next = round(float({expr_t_plus}), 6)\n"
                f"    avg_rate = round((val_next - val) / {delta_var}, 6)\n"
                f"    inst_rate = round((float({expr_t_eps_p}) - float({expr_t_eps_m})) / 2e-5, 6)\n"
                f'    return {{"{lhs_var}": val, "{lhs_var}_next": val_next, "avg_rate": avg_rate, "inst_rate": inst_rate, "{indep_var}": round({indep_var}, 4), "{delta_var}": round({delta_var}, 6)}}\n\n'
                "def pred_negative_inst_rate(d):\n"
                '    return float(d["eval.inst_rate"]) < 0.0\n\n'
                "def pred_negative_avg_rate(d):\n"
                '    return float(d["eval.avg_rate"]) < 0.0\n'
            )
            try:
                compile_kernel_module(rate_source)
                rate_mod = ExecutableStateModule(
                    slide_id=f"{domain_tag}_s{slide.slide_num:02d}",
                    domain=domain_tag,
                    params_schema=rate_param_schema,
                    initial_theta=rate_init_theta,
                    kernel_source=rate_source,
                    predicates=["negative_inst_rate", "negative_avg_rate"],
                    bindings={
                        "formula_panel:result": "eval.avg_rate",
                        "state_table:values": "eval",
                        "units": slide_units,
                        "dependencies": {lhs_var: [indep_var], "avg_rate": [indep_var, delta_var], "inst_rate": [indep_var]},
                        "rate_semantics": {
                            "pos_var": lhs_var,
                            "indep_var": indep_var,
                            "delta_var": delta_var,
                            "avg_key": "eval.avg_rate",
                            "inst_key": "eval.inst_rate",
                            "formula_expr": f"{lhs_var}({indep_var}) = {expr_safe}",
                        },
                    },
                )
                if fuzz_verify_module(rate_mod).passed:
                    return rate_mod
            except Exception:
                pass

        source = (
            "import math\n\n"
            "def node_eval(theta, state):\n"
            + "\n".join(param_lines)
            + f"\n    val = round(float({expr_safe}), 4)\n"
            + f'    return {{"{lhs_var}": val, '
            + ", ".join(f'"{v}": round({v}, 4)' for v in vars_found)
            + "}\n\n"
            f"def pred_positive_{lhs_var}(d):\n"
            f'    return float(d["eval.{lhs_var}"]) > 0.0\n'
        )
        try:
            compiled_k = compile_kernel_module(source)
        except Exception:
            continue
        # Domain-valid initial point for squared-LHS formulas (e.g. x^2 = l^2 - h^2 must yield x^2 > 0)
        is_squared_lhs = bool(re.search(r"(?:\^2|²)\s*$", lhs.strip()))
        if is_squared_lhs:
            init_candidates = [
                init_theta,
                {vname: round(5.0 - 2.0 * idx_v if idx_v == 1 else 5.0 + 2.0 * max(0, len(vars_found) - 1 - idx_v - 1), 2) for idx_v, vname in enumerate(vars_found)},
                {vname: round(max(1.0, 6.0 - 1.5 * idx_v), 2) for idx_v, vname in enumerate(vars_found)},
            ]
            chosen_init: dict[str, Any] | None = None
            for cand_th in init_candidates:
                try:
                    out_d = compiled_k.node_functions["eval"](cand_th, {})
                    if float(out_d.get(lhs_var, -1.0)) > 0.0:
                        chosen_init = cand_th
                        break
                except Exception:
                    continue
            if chosen_init is None:
                continue
            init_theta = chosen_init
        mod = ExecutableStateModule(
            slide_id=f"{domain_tag}_s{slide.slide_num:02d}",
            domain=domain_tag,
            params_schema=param_schema,
            initial_theta=init_theta,
            kernel_source=source,
            predicates=[f"positive_{lhs_var}"],
            bindings={
                "formula_panel:result": f"eval.{lhs_var}",
                "state_table:values": "eval",
                "units": slide_units,
                "dependencies": {lhs_var: list(vars_found)},
                "formula_expr": f"{lhs_var} = {expr_safe}",
            },
        )
        fuzz = fuzz_verify_module(mod)
        if fuzz.passed:
            return mod
    return None


def synthesize_executable_module(
    slide: SlideCompilation,
    domain_tag: str,
    llm: LLMClient | None = None,
) -> ExecutableStateModule | None:
    """Automatically synthesize and sandbox-verify an ExecutableStateModule for any computable slide."""
    if not slide.computable:
        return None

    # 1. Try live Qwen4 structured module synthesis first (supports arbitrary STEM models)
    if llm is not None and llm.enabled:
        sys_p = (
            "你是可执行教学数学内核编译器。根据当前幻灯片内容生成一个受限 Python 可执行模块。"
            "必须仅使用标准算术、math 或 numpy，定义 1~3 个 node_<name>(theta, state) 返回字典，"
            "以及 1~2 个 pred_<name>(d) 返回布尔值。严禁文件读写、网络、exec/eval 或未导入模块。"
            "重要数学约束：遇到直角坐标系单位基矢 i, j, k（如 r = x i + y j + z k）时，绝不可将 i, j, k 设为可调标量参数，"
            "必须仅以分量 x, y, z 为参数计算矢量模长 math.sqrt(x**2 + y**2 + z**2)。"
            "严格只输出单个合法 JSON 对象。"
        )
        usr_p = (
            f"学科标识：{domain_tag}\n第 {slide.slide_num} 页标题：{slide.title}\n"
            f"正文：{json.dumps(slide.body_texts[:6], ensure_ascii=False)}\n"
            f"公式：{json.dumps(_sort_equations_substantive_first(slide.equations)[:12], ensure_ascii=False)}\n"
            f"可视化关系：{json.dumps(slide.visual_relationships[:6], ensure_ascii=False)}\n"
            f"可调变量：{json.dumps(slide.modifiable_variables[:6], ensure_ascii=False)}\n"
            "输出 JSON：\n"
            "{\n"
            '  "params_schema": {"x": {"type": "float", "min": -10.0, "max": 20.0, "step": 0.5}},\n'
            '  "initial_theta": {"x": 2.0},\n'
            '  "kernel_source": "def node_calc(theta, state):\\n    ...\\ndef pred_flag(d):\\n    ...",\n'
            '  "predicates": ["flag"],\n'
            '  "bindings": {"main_plot:y": "calc.y"}\n'
            "}"
        )
        try:
            from smartcourse.agents.base import extract_json_object

            raw, _ = llm.chat(sys_p, usr_p, temperature=0.1, max_tokens=2000)
            js = extract_json_object(raw)
            src = str(js.get("kernel_source", "")).strip()
            ps_raw = js.get("params_schema")
            # Reject synthesized modules that falsely expose orthogonal unit basis vectors i, j, k as scalar parameters
            p_keys = set(ps_raw.keys()) if isinstance(ps_raw, dict) else set()
            is_bad_basis = (
                ({"i", "j"} <= p_keys)
                or ({"i_hat", "j_hat"} <= p_keys)
                or bool(re.search(r"\*\s*i\s*\+[^#\n]*\*\s*j\b", src))
            )
            if src and isinstance(ps_raw, dict) and not is_bad_basis and isinstance(js.get("initial_theta"), dict):
                compile_kernel_module(src)
                cand = ExecutableStateModule(
                    slide_id=f"{domain_tag}_s{slide.slide_num:02d}",
                    domain=domain_tag,
                    params_schema=js["params_schema"],
                    initial_theta=js["initial_theta"],
                    kernel_source=src,
                    predicates=[str(x) for x in js.get("predicates", [])],
                    bindings=dict(js.get("bindings") or {}),
                )
                fuzz = fuzz_verify_module(cand)
                if fuzz.passed:
                    # Double-check initial execution produces finite values
                    k = DualGraphKernel(cand)
                    d0 = k.initialize()
                    if d0.derived_d:
                        return cand
        except Exception:
            pass

    # 2. General algebraic / vector-basis formula compiler (works offline for any algebraic or Cartesian vector equation!)
    mod_fb = _try_compile_formula_algebraic(slide, domain_tag)
    if mod_fb is None:
        # Explicitly flag uncompiled unit-basis vector equations so callers stop instead of fabricating scalar math!
        has_basis_vec = any(
            (re.search(r"\bi\b", e) and re.search(r"\bj\b", e)) or ("î" in e and "ĵ" in e)
            for e in slide.equations
        )
        if has_basis_vec:
            slide.unrecognized_warning = "vector_basis_equation_uncompiled_stopped"
    return mod_fb


def _infer_domain_tag(course_title: str, slides: list[SlideCompilation]) -> str:
    corpus = course_title + " " + " ".join(s.title + " " + " ".join(s.body_texts[:2]) for s in slides[:6])
    low = corpus.lower()
    if any(k in low for k in ("m-p", "神经元", "感知机", "neural")):
        return "neural_networks_mp"
    if any(k in low for k in ("梯度下降", "学习率", "最优化", "optimization")):
        return "neural_networks_optimization"
    if any(k in low for k in ("矩阵", "行列式", "线性变换", "linear algebra")):
        return "linear_algebra"
    if any(k in low for k in ("贝叶斯", "后验", "先验", "概率", "bayes")):
        return "probability_statistics"
    if any(k in low for k in ("背包", "动态规划", "贪心", "knapsack")):
        return "algorithms_dp"
    slug = re.sub(r"[^a-z0-9]+", "_", course_title.lower()).strip("_")
    return slug[:24] if slug else "general_stem"


def compile_course_pptx(
    pptx_path: Path | str,
    out_dir: Path | str,
    *,
    llm: LLMClient | None = None,
    existing_slides_dir: Path | str | None = None,
    canvas_size: tuple[int, int] = (1920, 1080),
) -> CompiledCourse:
    """End-to-end arbitrary PPTX compiler producing CompiledCourse JSON + rendered slides + StyleContract."""
    pptx_p = Path(pptx_path)
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)

    # 1. Extract deck-level theme & StyleContract
    theme = extract_deck_theme(pptx_p, out_p / "theme", badge_text="1+", canvas_size=canvas_size)

    # 2. Parse deep per-slide XML structure & embedded media
    slides, layout_styles = parse_pptx_structure(pptx_p, media_out_dir=out_p / "media")

    # 3. Render every slide PNG (all slides, not just 4 hardcoded pages!)
    rendered_map = render_all_pptx_slides(
        pptx_p,
        out_p / "rendered_slides",
        canvas_size=canvas_size,
        existing_slides_dir=existing_slides_dir,
    )
    for sl in slides:
        if sl.slide_num in rendered_map:
            sl.rendered_png = str(rendered_map[sl.slide_num])

    # 4. Cross-check each slide visually via Qwen4-VL multimodal endpoint (when live)
    unrecognized: list[dict[str, Any]] = []
    for sl in slides:
        enrich_slide_with_vlm(sl, llm)
        if sl.unrecognized_warning:
            unrecognized.append({"slide_num": sl.slide_num, "title": sl.title, "warning": sl.unrecognized_warning})

    # 5. Extract course title, institution credit, and clean allowed_course_corpus
    course_title = slides[0].title if slides else pptx_p.stem
    inst_credit = " ".join(slides[0].body_texts[:2]) if (slides and slides[0].body_texts) else theme.ribbons.get("footer", "")
    domain_tag = _infer_domain_tag(course_title, slides)
    corpus_parts = [
        course_title,
        inst_credit,
        theme.ribbons.get("left", ""),
        theme.ribbons.get("right", ""),
        theme.ribbons.get("footer", ""),
    ]
    for sl in slides:
        corpus_parts.append(sl.title)
        corpus_parts.extend(sl.body_texts[:4])
        corpus_parts.extend(sl.core_concepts)
        corpus_parts.extend(sl.equations)
    allowed_corpus = " ".join(p for p in corpus_parts if p)

    # 6. Build 3-tier style hierarchy (Course -> Layout -> Slide)
    three_tier = {
        "tier1_course": {
            "course_title": course_title,
            "institution_credit": inst_credit,
            "ribbons": theme.ribbons,
            "native_style": theme.native_style,
            "style_contract": theme.get_style_contract(),
        },
        "tier2_layout": layout_styles,
        "tier3_slides": {str(sl.slide_num): sl.style_override for sl in slides},
    }

    # 7. Build course knowledge graph
    kg = build_course_knowledge_graph(slides)

    # 8. Compile executable math modules for computable slides & conceptual models for non-computable slides
    exec_mods: dict[str, dict[str, Any]] = {}
    conc_mods: dict[str, dict[str, Any]] = {}
    for sl in slides:
        if sl.computable:
            mod = synthesize_executable_module(sl, domain_tag, llm=llm)
            if mod is not None:
                exec_mods[str(sl.slide_num)] = mod.to_dict()
        if str(sl.slide_num) not in exec_mods:
            conc_mods[str(sl.slide_num)] = {
                "slide_num": sl.slide_num,
                "title": sl.title,
                "concepts": sl.core_concepts,
                "relationships": sl.visual_relationships,
                "source_quotes": sl.body_texts[:4],
                "teaching_goal": sl.teaching_goal,
            }

    compiled = CompiledCourse(
        source_pptx=str(pptx_p),
        course_title=course_title,
        institution_credit=inst_credit,
        domain_inferred=domain_tag,
        slide_count=len(slides),
        theme=theme.to_dict(),
        three_tier_style=three_tier,
        allowed_course_corpus=allowed_corpus,
        slides=slides,
        knowledge_graph=kg,
        executable_modules=exec_mods,
        conceptual_models=conc_mods,
        unrecognized_slides=unrecognized,
    )
    compiled.save(out_p / "compiled_course.json")
    return compiled
