"""Fair baseline adapters, ablation registry, and CPU synthetic frame renderer.

Fixes the unfair comparison flaws from legacy run_v5_four_agents.py:
- Every adapter receives the exact same RuntimeFairnessConfig (model, font, resolution, timeout).
- ``code2video_python_tool`` receives the identical deterministic Python verifier output
  as ``smartcourse_full``; ``code2video_orig`` is isolated in the ``unassisted`` group.
- No adapter is allowed to inject precomputed ``style_compliant`` or numeric booleans.
"""

from __future__ import annotations

import json
import math
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from benchmarks.verifiers import DomainVerifier, compute_deltas, deep_merge_theta
from smartcourse.eval.protocol import (
    BaselineSpec,
    BenchmarkChapter,
    BenchmarkTurn,
    RuntimeFairnessConfig,
    StudentProfile,
    TurnExecutionArtifact,
    coerce_turn_artifact,
    get_eval_runtime_dir,
)

NOTO_CJK_TTC_PATH = Path("/Users/Apple/Library/Fonts/NotoSansCJK-Regular.ttc")
NOTO_CJK_SC_INDEX = 2


def _load_font(px_size: int) -> ImageFont.FreeTypeFont:
    if NOTO_CJK_TTC_PATH.is_file():
        return ImageFont.truetype(str(NOTO_CJK_TTC_PATH), px_size, index=NOTO_CJK_SC_INDEX)
    fallback = Path("/System/Library/Fonts/STHeiti Medium.ttc")
    if fallback.is_file():
        return ImageFont.truetype(str(fallback), px_size)
    return ImageFont.load_default()  # type: ignore[return-value]


def _num_to_spoken_zh(val: float) -> str:
    """Simple deterministic Chinese numeral formatter for spoken-track testing."""
    digit_map = {
        "0": "零", "1": "一", "2": "二", "3": "三", "4": "四",
        "5": "五", "6": "六", "7": "七", "8": "八", "9": "九",
    }
    rounded = round(float(val), 2)
    s = f"{rounded:.2f}".rstrip("0").rstrip(".")
    neg = ""
    if s.startswith("-"):
        neg = "负"
        s = s[1:]
    if "." in s:
        ip, fp = s.split(".", 1)
        ip_zh = "".join(digit_map.get(ch, ch) for ch in ip)
        fp_zh = "".join(digit_map.get(ch, ch) for ch in fp)
        return f"{neg}{ip_zh}点{fp_zh}"
    return f"{neg}{''.join(digit_map.get(ch, ch) for ch in s)}"


def build_default_baseline_specs(config: RuntimeFairnessConfig) -> list[BaselineSpec]:
    """Build the 10 standard baseline and ablation specifications under uniform config."""
    common = dict(
        model_name=config.model_name,
        font_family=config.font_family,
        resolution=config.resolution,
        timeout_s=config.timeout_s,
    )
    return [
        # Matched-tool fair comparison group
        BaselineSpec(
            system_id="smartcourse_full",
            display_name="SmartCourse（完整 4 智能体双图）",
            comparison_group="matched_tool",
            has_python_tool=True,
            has_style_context=True,
            has_dual_graph=True,
            has_stability_penalty=True,
            has_gesture_grammar=True,
            has_bkt_personalization=True,
            description="双图可执行契约 + 跨轮矩形稳定惩罚 + 演播厅动作文法 + BKT 分层讲解",
            **common,
        ),
        BaselineSpec(
            system_id="code2video_python_tool",
            display_name="Code2Video + 同等 Python 工具",
            comparison_group="matched_tool",
            has_python_tool=True,
            has_style_context=True,
            has_dual_graph=False,
            has_stability_penalty=False,
            has_gesture_grammar=False,
            has_bkt_personalization=False,
            description="showlab/Code2Video 三阶段流程，提供相同 Python 计算结果与参考配色",
            **common,
        ),
        BaselineSpec(
            system_id="papercontract_doc",
            display_name="PaperContract 文档依赖基线",
            comparison_group="matched_tool",
            has_python_tool=True,
            has_style_context=True,
            has_dual_graph=False,
            has_stability_penalty=True,
            has_gesture_grammar=False,
            has_bkt_personalization=False,
            description="文本与文档依赖差分缓存，缺少视觉图元与四路同步投影",
            **common,
        ),
        BaselineSpec(
            system_id="ecovid_timing",
            display_name="EcoVid 确定性时序检查基线",
            comparison_group="matched_tool",
            has_python_tool=True,
            has_style_context=True,
            has_dual_graph=False,
            has_stability_penalty=False,
            has_gesture_grammar=True,
            has_bkt_personalization=False,
            description="具备节拍级语音时长检查与基础动作，缺少双图计算关联与坐标稳定项",
            **common,
        ),
        # Unassisted baseline group (kept separate from matched_tool table)
        BaselineSpec(
            system_id="code2video_orig",
            display_name="Code2Video 原版（无 Python 工具）",
            comparison_group="unassisted",
            has_python_tool=False,
            has_style_context=False,
            has_dual_graph=False,
            has_stability_penalty=False,
            has_gesture_grammar=False,
            has_bkt_personalization=False,
            description="原版无计算工具与默认深色背景配置，单独列示作参考",
            **common,
        ),
        # Internal ablation group (retaining Python tool parity)
        BaselineSpec(
            system_id="smartcourse_no_dual_graph",
            display_name="消融：移除双图单源投影",
            comparison_group="ablation",
            has_python_tool=True,
            has_style_context=True,
            has_dual_graph=False,
            has_stability_penalty=True,
            has_gesture_grammar=True,
            has_bkt_personalization=True,
            ablation_of="smartcourse_full",
            removed_component="dual_graph_projection",
            **common,
        ),
        BaselineSpec(
            system_id="smartcourse_no_stability_penalty",
            display_name="消融：移除跨轮位置稳定惩罚",
            comparison_group="ablation",
            has_python_tool=True,
            has_style_context=True,
            has_dual_graph=True,
            has_stability_penalty=False,
            has_gesture_grammar=True,
            has_bkt_personalization=True,
            ablation_of="smartcourse_full",
            removed_component="stability_penalty",
            **common,
        ),
        BaselineSpec(
            system_id="smartcourse_no_style_extract",
            display_name="消融：移除原课件风格提取",
            comparison_group="ablation",
            has_python_tool=True,
            has_style_context=False,
            has_dual_graph=True,
            has_stability_penalty=True,
            has_gesture_grammar=True,
            has_bkt_personalization=True,
            ablation_of="smartcourse_full",
            removed_component="pptx_style_extraction",
            **common,
        ),
        BaselineSpec(
            system_id="smartcourse_no_gesture_grammar",
            display_name="消融：移除动作文法与象限映射",
            comparison_group="ablation",
            has_python_tool=True,
            has_style_context=True,
            has_dual_graph=True,
            has_stability_penalty=True,
            has_gesture_grammar=False,
            has_bkt_personalization=True,
            ablation_of="smartcourse_full",
            removed_component="gesture_grammar",
            **common,
        ),
        BaselineSpec(
            system_id="smartcourse_no_bkt_personalization",
            display_name="消融：移除 BKT 个性化测验适配",
            comparison_group="ablation",
            has_python_tool=True,
            has_style_context=True,
            has_dual_graph=True,
            has_stability_penalty=True,
            has_gesture_grammar=True,
            has_bkt_personalization=False,
            ablation_of="smartcourse_full",
            removed_component="bkt_personalization",
            **common,
        ),
    ]


def render_synthetic_slide_frame(
    out_path: Path,
    reference_slide_png: Path,
    style_spec: dict[str, Any],
    *,
    title: str,
    visual_bboxes: dict[str, list[float]],
    element_texts: dict[str, list[str]],
    highlighted_elements: Sequence[str],
    preserve_style: bool = True,
    resolution: tuple[int, int] = (1920, 1080),
) -> Path:
    """Render a crisp CPU test slide frame inheriting header/footer masks when preserve_style=True."""
    w, h = resolution
    if preserve_style and reference_slide_png.is_file():
        ref = Image.open(reference_slide_png).convert("RGB")
        if ref.size != (w, h):
            ref = ref.resize((w, h), Image.Resampling.BILINEAR)
        canvas = ref.copy()
        draw = ImageDraw.Draw(canvas)
        safe = style_spec.get("safe_rect", [0.04, 0.10, 0.92, 0.81])
        sx0, sy0 = int(safe[0] * w), int(safe[1] * h)
        sx1, sy1 = int((safe[0] + safe[2]) * w), int((safe[1] + safe[3]) * h)
        bg_hex = style_spec.get("sampled_bg_hex") or style_spec.get("palette", {}).get("bg", "#F4F7F6")
        draw.rectangle([sx0, sy0, sx1, sy1], fill=bg_hex)
        text_col = style_spec.get("palette", {}).get("text", "#0F172A")
        card_bg = style_spec.get("palette", {}).get("card_bg", "#FFFFFF")
        accent_col = style_spec.get("palette", {}).get("accent", "#0F4C5C")
    else:
        bg_hex = "#111827"
        canvas = Image.new("RGB", (w, h), bg_hex)
        draw = ImageDraw.Draw(canvas)
        text_col = "#F8FAFC"
        card_bg = "#1F2937"
        accent_col = "#38BDF8"

    f_title = _load_font(38)
    f_card_t = _load_font(28)
    f_body = _load_font(30)
    draw.text((int(0.05 * w), int(0.11 * h)), title, font=f_title, fill=accent_col)

    hi_set = set(highlighted_elements)
    for elem_id, box in visual_bboxes.items():
        x0 = int(box[0] * w)
        y0 = int(box[1] * h)
        x1 = int((box[0] + box[2]) * w)
        y1 = int((box[1] + box[3]) * h)
        outline = "#D97706" if elem_id in hi_set else accent_col
        width = 6 if elem_id in hi_set else 3
        draw.rounded_rectangle([x0, y0, x1, y1], radius=14, fill=card_bg, outline=outline, width=width)
        draw.text((x0 + 24, y0 + 18), elem_id, font=f_card_t, fill=outline)
        lines = element_texts.get(elem_id, [])
        box_h = y1 - y0
        box_w = x1 - x0
        line_step = 44
        max_rows = max(1, (box_h - 82) // line_step)
        use_two_cols = len(lines) > max_rows and box_w >= int(0.60 * w)
        if use_two_cols:
            col_w = (box_w - 48) // 2
            for idx_l, line in enumerate(lines):
                col = idx_l // max_rows
                row = idx_l % max_rows
                if col >= 2:
                    break
                draw.text((x0 + 24 + col * col_w, y0 + 66 + row * line_step), line, font=f_body, fill=text_col)
        else:
            yc = y0 + 66
            for line in lines[:max_rows]:
                draw.text((x0 + 24, yc), line, font=f_body, fill=text_col)
                yc += line_step

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return out_path


def render_synthetic_avatar_frames(
    out_dir: Path,
    focus_cell: str,
    *,
    num_frames: int = 4,
    resolution: tuple[int, int] = (640, 360),
    static_frozen: bool = False,
) -> list[str]:
    """Generate clean presenter silhouette keyframes encoding arm height and natural motion."""
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h = resolution
    arm_y_ratio = {
        "left_top": 0.34,
        "left_mid": 0.54,
        "left_bottom": 0.74,
        "center_camera": 0.56,
    }.get(focus_cell, 0.56)

    paths: list[str] = []
    for i in range(num_frames):
        img = Image.new("RGB", (w, h), "#E2E8F0")
        draw = ImageDraw.Draw(img)
        # Slide preview area on left half
        draw.rectangle([20, 30, int(w * 0.50), h - 30], fill="#CBD5E1", outline="#64748B", width=2)
        # Presenter body on right half
        dx = 0 if static_frozen else (i % 2) * 14 - 7
        dy = 0 if static_frozen else int(round(6 * math.sin(i * 1.4)))
        cx = int(w * 0.80) + dx
        head_y = int(h * 0.28) + dy
        # Torso
        draw.rounded_rectangle([cx - 34, head_y + 38, cx + 34, int(h * 0.90)], radius=18, fill="#1E293B")
        # Head
        draw.ellipse([cx - 24, head_y - 24, cx + 24, head_y + 24], fill="#334155")
        # Pointing arm extended left when focus_cell is left_*
        if focus_cell.startswith("left_"):
            ay = int(h * arm_y_ratio) + dy
            draw.line([(cx - 26, head_y + 62), (int(w * 0.58) + dx, ay)], fill="#1E293B", width=18)
            draw.ellipse([int(w * 0.56) + dx, ay - 11, int(w * 0.60) + dx, ay + 11], fill="#0F4C5C")
        else:
            # Neutral arms down near torso
            draw.line([(cx - 26, head_y + 62), (cx - 42, head_y + 135)], fill="#1E293B", width=16)
            draw.line([(cx + 26, head_y + 62), (cx + 42, head_y + 135)], fill="#1E293B", width=16)

        fp = out_dir / f"avatar_{focus_cell}_{i:02d}.png"
        img.save(fp)
        paths.append(str(fp))
    return paths


class BaselineAdapter(ABC):
    """Abstract interface for all evaluated generation systems."""

    def __init__(self, spec: BaselineSpec, config: RuntimeFairnessConfig) -> None:
        self.spec = spec
        self.config = config

    @abstractmethod
    def generate_turn(
        self,
        chapter: BenchmarkChapter,
        turn: BenchmarkTurn,
        profile: StudentProfile,
        theta_before: dict[str, Any],
        prev_artifact: TurnExecutionArtifact | None,
        verifier: DomainVerifier,
        runtime_dir: Path,
    ) -> tuple[TurnExecutionArtifact, list[str]]:
        """Generate a TurnExecutionArtifact and optional avatar frame paths."""


class ArtifactLoaderAdapter(BaselineAdapter):
    """Ingest pre-generated TurnExecutionArtifact JSON outputs (e.g., from Dialogue 1)."""

    def __init__(
        self,
        spec: BaselineSpec,
        config: RuntimeFairnessConfig,
        artifacts_index: dict[tuple[str, int, str], str | Path | dict[str, Any]],
        *,
        local_asset_root: str | Path | None = None,
    ) -> None:
        super().__init__(spec, config)
        self.artifacts_index = artifacts_index
        self.local_asset_root = Path(local_asset_root) if local_asset_root is not None else None

    def _resolve_local_media(self, payload: dict[str, Any], source_json: Path | None, chapter: BenchmarkChapter) -> dict[str, Any]:
        """Re-map remote Miyun paths in rendered_frame_paths/reference_slide_png to local mirrors when available."""
        out = dict(payload)
        fixed_frames: list[str] = []
        for raw_p in out.get("rendered_frame_paths", []):
            p = Path(str(raw_p))
            if p.is_file():
                fixed_frames.append(str(p))
            elif source_json is not None and (source_json.parent / p.name).is_file():
                fixed_frames.append(str(source_json.parent / p.name))
            elif source_json is not None and (source_json.parent / p.parent.name / p.name).is_file():
                fixed_frames.append(str(source_json.parent / p.parent.name / p.name))
            elif self.local_asset_root is not None and (self.local_asset_root / p.name).is_file():
                fixed_frames.append(str(self.local_asset_root / p.name))
            else:
                fixed_frames.append(str(p))
        out["rendered_frame_paths"] = fixed_frames

        ref_p = Path(str(out.get("reference_slide_png", "")))
        if not ref_p.is_file() and Path(chapter.reference_slide_png).is_file():
            out["reference_slide_png"] = chapter.reference_slide_png
        return out

    def generate_turn(
        self,
        chapter: BenchmarkChapter,
        turn: BenchmarkTurn,
        profile: StudentProfile,
        theta_before: dict[str, Any],
        prev_artifact: TurnExecutionArtifact | None,
        verifier: DomainVerifier,
        runtime_dir: Path,
    ) -> tuple[TurnExecutionArtifact, list[str]]:
        key = (chapter.chapter_id, turn.turn_idx, profile.student_id)
        if key not in self.artifacts_index:
            raise KeyError(f"{self.spec.system_id}: missing pre-generated artifact for {key}")
        entry = self.artifacts_index[key]
        if isinstance(entry, dict):
            artifact = coerce_turn_artifact(self._resolve_local_media(entry, None, chapter))
        else:
            src_path = Path(entry)
            payload = json.loads(src_path.read_text(encoding="utf-8"))
            artifact = coerce_turn_artifact(self._resolve_local_media(payload, src_path, chapter))
        return artifact, []


class SyntheticPipelineAdapter(BaselineAdapter):
    """Deterministic local CPU harness to verify all 6 evaluation metrics end-to-end.

    Outputs produced by this adapter are always flagged with
    ``execution_mode='synthetic_pipeline_check'`` by EvalRunner so they are never
    confused with real LLM/GPU benchmark scores.
    """

    def generate_turn(
        self,
        chapter: BenchmarkChapter,
        turn: BenchmarkTurn,
        profile: StudentProfile,
        theta_before: dict[str, Any],
        prev_artifact: TurnExecutionArtifact | None,
        verifier: DomainVerifier,
        runtime_dir: Path,
    ) -> tuple[TurnExecutionArtifact, list[str]]:
        style_spec = json.loads(Path(chapter.style_spec_path).read_text(encoding="utf-8"))
        theta_after = deep_merge_theta(theta_before, turn.delta_theta)
        d_prev, r_prev = verifier.compute(theta_before)
        d_true, r_true = verifier.compute(theta_after)
        delta_d, delta_r = compute_deltas(d_prev, d_true, r_prev, r_true)

        # Layout boxes inside safe_rect
        base_boxes = {
            elem_id: box
            for elem_id, box in zip(
                list(turn.visual_element_bindings.keys()),
                [
                    [0.06, 0.21, 0.42, 0.34],
                    [0.52, 0.21, 0.42, 0.34],
                    [0.06, 0.59, 0.88, 0.26],
                ],
            )
        }
        changed_set = set(delta_d) | set(delta_r)
        expected_changed_elems = [
            eid for eid, keys in turn.visual_element_bindings.items()
            if any(k in changed_set for k in keys)
        ]
        unchanged_elems = [eid for eid in base_boxes.keys() if eid not in expected_changed_elems]

        # Shift boxes when stability penalty is disabled (models real layout drift)
        visual_bboxes = {k: list(v) for k, v in base_boxes.items()}
        if not self.spec.has_stability_penalty and prev_artifact is not None:
            for idx, eid in enumerate(visual_bboxes.keys()):
                b = visual_bboxes[eid]
                shift = 0.045 if idx % 2 == 0 else -0.035
                visual_bboxes[eid] = [
                    max(0.05, min(0.95 - b[2], b[0] + shift)),
                    max(0.11, min(0.90 - b[3], b[1] + 0.025)),
                    b[2],
                    b[3],
                ]

        # Highlight selection
        if self.spec.has_dual_graph:
            highlighted = list(expected_changed_elems)
        else:
            highlighted = list(base_boxes.keys())[:1]

        # Numeric values emitted (models single-source vs unassisted vs partial-drift behavior)
        numeric_map = verifier.extract_key_numbers(d_true, turn.key_numeric_keys)
        if not self.spec.has_python_tool:
            # Without Python tool, approximate errors occur on non-trivial derived outputs
            vis_map = {k: round(v * 1.18 + 0.15, 2) if idx >= 1 else v for idx, (k, v) in enumerate(numeric_map.items())}
            sub_map = {k: round(v * 1.18 + 0.15, 2) if idx >= 1 else v for idx, (k, v) in enumerate(numeric_map.items())}
            spk_map = dict(sub_map)
        elif not self.spec.has_dual_graph:
            # With Python tool but without single-source dual-graph projection, minor cross-modal drift may occur
            vis_map = dict(numeric_map)
            sub_map = dict(numeric_map)
            spk_map = dict(numeric_map)
            first_key = next(iter(numeric_map.keys()), None)
            if first_key is not None and turn.turn_idx % 2 == 0:
                sub_map[first_key] = round(numeric_map[first_key] + 0.2, 2)
        else:
            vis_map = dict(numeric_map)
            sub_map = dict(numeric_map)
            spk_map = dict(numeric_map)

        # Build element text lines cleanly formatted for Tesseract OCR
        vis_pairs = [f"{k} = {v:g}" for k, v in vis_map.items()]
        elem_texts: dict[str, list[str]] = {}
        elem_ids = list(visual_bboxes.keys())
        for idx, eid in enumerate(elem_ids):
            if idx == 0:
                elem_texts[eid] = vis_pairs[:3]
            elif idx == 1:
                elem_texts[eid] = vis_pairs[3:] or vis_pairs[:2]
            else:
                elem_texts[eid] = vis_pairs

        sub_parts = [f"{k}={v:g}" for k, v in sub_map.items()]
        subtitle_text = f"本步计算结果：{'，'.join(sub_parts)}。"
        spk_parts = [f"{k}为{_num_to_spoken_zh(v)}" for k, v in spk_map.items()]
        spoken_text = f"同学们看计算结果，{'，'.join(spk_parts)}。"

        # Render actual PNG slide frame
        run_dir = get_eval_runtime_dir(runtime_dir) / "runs" / self.spec.system_id / chapter.chapter_id / profile.student_id
        frame_path = run_dir / f"turn_{turn.turn_idx:02d}.png"
        render_synthetic_slide_frame(
            out_path=frame_path,
            reference_slide_png=Path(chapter.reference_slide_png),
            style_spec=style_spec,
            title=f"{chapter.title_zh} · 第{turn.turn_idx}轮",
            visual_bboxes=visual_bboxes,
            element_texts=elem_texts,
            highlighted_elements=highlighted,
            preserve_style=self.spec.has_style_context,
            resolution=self.config.resolution,
        )

        # Gesture clips and avatar frames
        if self.spec.has_gesture_grammar:
            focus_cell = turn.expected_focus_cell
            gesture_clips = [
                {"action_id": "point_enter", "focus_cell": focus_cell, "duration_s": 2.1},
                {"action_id": "explain_hold", "focus_cell": focus_cell, "duration_s": 2.4},
            ]
            avatar_frames = render_synthetic_avatar_frames(
                run_dir / "avatar", focus_cell, num_frames=4, static_frozen=False
            )
        else:
            focus_cell = "center_camera" if turn.expected_focus_cell.startswith("left_") else turn.expected_focus_cell
            gesture_clips = [
                {"action_id": "idle", "focus_cell": "center_camera", "duration_s": 4.2},
                {"action_id": "idle", "focus_cell": "center_camera", "duration_s": 4.0},
            ]
            avatar_frames = render_synthetic_avatar_frames(
                run_dir / "avatar_static", "center_camera", num_frames=4, static_frozen=True
            )

        # Quiz items
        quiz_level = profile.math_level if self.spec.has_bkt_personalization else "intermediate"
        quiz_items = verifier.build_quiz_items(theta_after, quiz_level)
        if not self.spec.has_bkt_personalization:
            for q in quiz_items:
                q.pop("target_misconception", None)
        if not self.spec.has_python_tool and quiz_items:
            # Corrupt first quiz answer key slightly to reflect hallucinated unassisted derivation
            quiz_items[0]["ground_truth_answer"] = str(quiz_items[0]["options"][-1])

        # Runtime token/time profiles reflecting incremental caching vs full regen
        if self.spec.has_dual_graph:
            rt_metrics = {
                "prompt_tokens": 780.0,
                "completion_tokens": 360.0,
                "wall_time_s": 6.4,
                "cache_hit_ratio": 0.68,
                "fallback_used": 0.0,
            }
        elif self.spec.has_stability_penalty:
            rt_metrics = {
                "prompt_tokens": 1150.0,
                "completion_tokens": 620.0,
                "wall_time_s": 11.2,
                "cache_hit_ratio": 0.42,
                "fallback_used": 0.0,
            }
        else:
            rt_metrics = {
                "prompt_tokens": 2100.0,
                "completion_tokens": 1100.0,
                "wall_time_s": 24.5,
                "cache_hit_ratio": 0.05,
                "fallback_used": 0.0,
            }

        artifact = TurnExecutionArtifact(
            session_id=f"{self.spec.system_id}_{chapter.chapter_id}_{profile.student_id}",
            turn_idx=turn.turn_idx,
            question=turn.question,
            student_state_before=profile.to_student_state().to_dict(),
            student_state_after=profile.to_student_state().to_dict(),
            teaching_action=turn.expected_action,
            theta_before=theta_before,
            theta_after=theta_after,
            delta_theta=turn.delta_theta,
            derived_d=d_true,
            regimes_r=r_true,
            delta_d_keys=delta_d,
            delta_r_keys=delta_r,
            subtitle_text=subtitle_text,
            spoken_text=spoken_text,
            beat_timings=[
                {"beat_id": f"b{turn.turn_idx}_1", "duration_s": 2.1, "focus_cell": focus_cell},
                {"beat_id": f"b{turn.turn_idx}_2", "duration_s": 2.4, "focus_cell": focus_cell},
            ],
            engine="manim" if self.spec.has_dual_graph else "pillow_stepwise",
            visual_bboxes=visual_bboxes,
            highlighted_elements=highlighted,
            unchanged_elements=unchanged_elems,
            focus_cell=turn.expected_focus_cell,
            gesture_clips=gesture_clips,
            rendered_frame_paths=[str(frame_path)],
            rendered_video_path=None,
            audio_path=None,
            reference_slide_png=chapter.reference_slide_png,
            quiz_items=quiz_items,
            metrics_runtime=rt_metrics,
        )
        return artifact, avatar_frames


class RemoteBackendAdapter(BaselineAdapter):
    """Hook for Miyun GPU real inference via Qwen4-35B-A3B-Ultra once GPU is released."""

    def __init__(
        self,
        spec: BaselineSpec,
        config: RuntimeFairnessConfig,
        generator_fn: Callable[..., TurnExecutionArtifact],
    ) -> None:
        super().__init__(spec, config)
        self.generator_fn = generator_fn

    def generate_turn(
        self,
        chapter: BenchmarkChapter,
        turn: BenchmarkTurn,
        profile: StudentProfile,
        theta_before: dict[str, Any],
        prev_artifact: TurnExecutionArtifact | None,
        verifier: DomainVerifier,
        runtime_dir: Path,
    ) -> tuple[TurnExecutionArtifact, list[str]]:
        out = self.generator_fn(
            spec=self.spec,
            config=self.config,
            chapter=chapter,
            turn=turn,
            profile=profile,
            theta_before=theta_before,
            prev_artifact=prev_artifact,
            verifier=verifier,
            runtime_dir=runtime_dir,
        )
        if isinstance(out, tuple) and len(out) == 2:
            art, avatar_frames = out
            return coerce_turn_artifact(art), list(avatar_frames)
        return coerce_turn_artifact(out), []
