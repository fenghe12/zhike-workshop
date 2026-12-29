"""Phase 2 (F02 + F04) tests: arbitrary unseen PPTX compilation, formula synthesis, 3-tier style, and 9-slide Su deck."""
from __future__ import annotations

from pathlib import Path

from smartcourse.contracts import DualGraphKernel
from smartcourse.contracts.course_compiler import compile_course_pptx
from smartcourse.runtime.validation_pipeline import check_cross_course_contamination
from smartcourse.schemas.models import ExecutableStateModule

SC_ROOT = Path(__file__).resolve().parents[2]
TMP_P2 = SC_ROOT / ".runtime" / "test_phase2_compiler"


def _make_unseen_physics_pptx(path: Path) -> Path:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    path.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # Slide 1: Cover
    s1 = prs.slides.add_slide(blank)
    s1.background.fill.solid()
    s1.background.fill.fore_color.rgb = RGBColor(246, 244, 238)
    tb1 = s1.shapes.add_textbox(Inches(1.0), Inches(1.8), Inches(11.0), Inches(1.2))
    tb1.text_frame.text = "大学物理 · 匀变速直线运动"
    tb1.text_frame.paragraphs[0].runs[0].font.size = Pt(36)
    tb1.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(122, 46, 29)
    tb1b = s1.shapes.add_textbox(Inches(1.0), Inches(3.2), Inches(11.0), Inches(0.8))
    tb1b.text_frame.text = "物理学院 · 经典力学教研室"

    # Slide 2: Kinematics formula (completely unseen, zero pre-written Python module!)
    s2 = prs.slides.add_slide(blank)
    s2.background.fill.solid()
    s2.background.fill.fore_color.rgb = RGBColor(246, 244, 238)
    tb2 = s2.shapes.add_textbox(Inches(0.8), Inches(0.6), Inches(11.0), Inches(0.9))
    tb2.text_frame.text = "位移与时间公式"
    tb2b = s2.shapes.add_textbox(Inches(0.8), Inches(2.0), Inches(11.0), Inches(2.4))
    tb2b.text_frame.text = "物体做匀变速直线运动时满足位移公式：\ns = v0*t + 0.5*a*t^2\n其中 v0 为初速度，a 为加速度，t 为运动时间。"

    # Slide 3: Conceptual history slide (non-computable)
    s3 = prs.slides.add_slide(blank)
    s3.background.fill.solid()
    s3.background.fill.fore_color.rgb = RGBColor(246, 244, 238)
    tb3 = s3.shapes.add_textbox(Inches(0.8), Inches(0.6), Inches(11.0), Inches(0.9))
    tb3.text_frame.text = "伽利略斜面实验历史背景"
    tb3b = s3.shapes.add_textbox(Inches(0.8), Inches(2.0), Inches(11.0), Inches(2.0))
    tb3b.text_frame.text = "伽利略通过斜面滚球冲淡重力，首次提出落体位移与时间平方成正比。"

    prs.save(str(path))
    return path


def test_compile_unseen_physics_pptx_synthesizes_verified_math_kernel_without_course_code() -> None:
    pptx_p = _make_unseen_physics_pptx(TMP_P2 / "unseen_kinematics.pptx")
    compiled = compile_course_pptx(pptx_p, TMP_P2 / "out_physics")

    assert compiled.slide_count == 3
    assert "匀变速直线运动" in compiled.course_title
    assert compiled.three_tier_style["tier1_course"]["style_contract"]["bg_hex"] == "#F6F4EE"
    assert len(compiled.knowledge_graph["nodes"]) == 3
    assert len(compiled.knowledge_graph["edges"]) >= 2

    # Slide 2 automatically compiled into a sandbox-verified ExecutableStateModule!
    assert "2" in compiled.executable_modules, f"Expected formula on slide 2 to compile: {compiled.slides[1].equations}"
    mod = ExecutableStateModule.from_dict(compiled.executable_modules["2"])
    k = DualGraphKernel(mod)
    k.initialize()
    diff = k.apply_patch({"v0": 2.0, "a": 4.0, "t": 3.0})
    # s = 2*3 + 0.5*4*9 = 6 + 18 = 24.0
    assert abs(float(diff.derived_d["eval.s"]) - 24.0) < 1e-3

    # Slide 3 (history/concept) compiles to conceptual model rather than fake math
    assert "3" in compiled.conceptual_models

    # Cross-course contamination guard MUST block HIT/Su terms in this physics course
    ok_clean, _ = check_cross_course_contamination(
        {"title": compiled.course_title, "slide": compiled.slides[1].title},
        compiled.allowed_course_corpus,
    )
    assert ok_clean
    ok_dirty, viols = check_cross_course_contamination(
        {"title": "第四章 神经网络基础 · 苏统华"},
        compiled.allowed_course_corpus,
    )
    assert not ok_dirty and viols


def test_compile_prof_su_9_slide_pptx_covers_all_9_pages_and_renders_pngs() -> None:
    su_pptx = SC_ROOT / "benchmarks" / "01_neural_networks" / "source_deck.pptx"
    assert su_pptx.is_file(), "Expected Prof. Su 9-slide ch4.pptx in benchmarks/01_neural_networks/source_deck.pptx"
    compiled = compile_course_pptx(su_pptx, TMP_P2 / "out_su_9slides")
    assert compiled.slide_count == 9
    assert len(compiled.slides) == 9
    assert compiled.slides[0].slide_type == "cover"
    assert compiled.slides[1].slide_type == "toc"
    for sl in compiled.slides:
        assert Path(sl.rendered_png).is_file(), f"Slide {sl.slide_num} PNG missing"
