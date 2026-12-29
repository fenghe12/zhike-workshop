"""Integration test for M3 offline end-to-end session orchestration and Manim codegen checks."""
from __future__ import annotations

import json
from pathlib import Path

from smartcourse.cli import run_offline_session
from smartcourse.renderers import generate_manim_scene_source
from smartcourse.runtime import RuleEngine
from smartcourse.schemas import TurnExecutionArtifact
from smartcourse.agents import VisualCodeAgent
from smartcourse.contracts import DualGraphKernel, build_mp_neuron_module

SC_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_INT = SC_ROOT / ".runtime" / "test_m3"
SU_PPTX = Path("/Users/Apple/Downloads/ch4-神经网络基础-前10页-中文翻译版.pptx")


def test_generated_manim_scene_passes_rule_engine() -> None:
    mod = build_mp_neuron_module()
    kernel = DualGraphKernel(mod)
    kernel.initialize()
    d1 = kernel.apply_patch({"theta": 0.4})
    vis = VisualCodeAgent()
    plan = vis.plan_visual(mod, d1, bullets=["θ=0.4"])
    src = generate_manim_scene_source(plan, slide_title="阈值降低对输出的影响", duration_s=4.0)
    reng = RuleEngine()
    chk = reng.check_code(src)
    assert chk.passed, f"Generated Manim code violated rules: {chk.violations}"
    assert "class SmartScene(Scene):" in src
    assert "Noto Sans CJK SC" in src


def test_offline_multi_turn_session_end_to_end() -> None:
    summary = run_offline_session(
        session_id="int_ch4_local",
        questions=[
            "开场介绍本章 M-P 神经元示例",
            "把阈值降到 0.4 会怎样？",
            "再把第二个权重降到 0.2",
            "请总结本节参数变化规律",
        ],
        pptx_path=SU_PPTX if SU_PPTX.is_file() else None,
        runtime_dir=RUNTIME_INT,
        use_live_llm=False,
        tts_mode="local_say",
        enable_manim=False,
        enable_vidu=False,
        compose_mp4=True,
    )
    assert summary["turn_count"] == 4
    assert len(summary["agents"]) == 4
    assert Path(summary["interactive_html"]).is_file()
    assert summary["final_mp4"] is not None
    assert Path(summary["final_mp4"]["mp4_path"]).is_file()
    assert summary["final_mp4"]["resolution"] == [1920, 1080]
    assert summary["final_mp4"]["duration_s"] > 5.0

    # Verify every turn produced a schema-compliant TurnExecutionArtifact
    from PIL import Image

    sess_dir = Path(summary["artifacts_dir"])
    for idx in range(4):
        ap = sess_dir / f"turn_{idx:02d}" / "artifact.json"
        assert ap.is_file()
        art = TurnExecutionArtifact.from_dict(json.loads(ap.read_text(encoding="utf-8")))
        assert len(art.rendered_frame_paths) >= 1
        fp = Path(art.rendered_frame_paths[0])
        assert fp.is_file()
        with Image.open(fp) as im:
            assert im.size == (1920, 1080)
        assert art.audio_path and Path(art.audio_path).is_file()
        assert len(art.quiz_items) >= 2
        assert not any(ch.isdigit() for ch in art.spoken_text)
        assert len(art.unchanged_elements) >= 1
        if idx == 1:
            assert "b_activated" in art.delta_r_keys
            assert "neuron_graph" in art.unchanged_elements
            assert "step_curve" in art.highlighted_elements
        if idx == 2:
            assert "b_activated" in art.delta_r_keys
            assert "第二个权重调到 0.2" in art.subtitle_text
            assert "阈值调到" not in art.subtitle_text
            assert "summary_panel" in art.unchanged_elements
            assert "neuron_graph" in art.highlighted_elements
