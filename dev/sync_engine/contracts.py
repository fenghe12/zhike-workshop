"""Core data contracts and pipeline_v2 compatibility adapters for dev/sync_engine."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SubElementBox:
    """Fine-grained line, paragraph, table-row, or cell bounding box inside a coarse reveal step."""

    sub_id: str
    kind: str  # paragraph | code_line | table_row | table_cell | equation | figure_module | shape
    text: str
    bbox_norm: list[float]  # [x, y, w, h] in [0, 1], measured from real rendered pixels
    parent_step_id: str = ""
    outer_block_id: str = ""  # stable block id for outer spotlight (e.g. entire code box or table)
    outer_block_bbox_norm: list[float] = field(default_factory=list)  # [x, y, w, h] of enclosing block
    xml_sp_id: str = ""
    paragraph_idx: int | None = None
    row_idx: int | None = None
    col_idx: int | None = None
    bbox_source: str = "pixel_diff"  # pixel_diff | xml_fallback

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RevealStep:
    """One coarse progressive reveal state (State k) on a slide."""

    step_id: str
    step_index: int  # 1..K (State 0 is backdrop/persistent chrome)
    source_mode: str  # native_timing | static_reading_order
    effect_type: str  # appear | fade | wipe | split | fly | exit | degraded_fade
    effect_direction: str = ""  # l | r | u | d | ""
    xml_sp_ids: list[str] = field(default_factory=list)
    paragraph_ranges: list[tuple[str, int, int]] = field(default_factory=list)  # (sp_id, start_p, end_p)
    table_row_ranges: list[tuple[str, int, int]] = field(default_factory=list)  # (sp_id, start_r, end_r)
    text: str = ""
    kind: str = "text_block"  # text_block | code_block | table | formula | figure | mixed | group
    bbox_norm: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])
    sub_elements: list[SubElementBox] = field(default_factory=list)
    state_png_path: str = ""
    sprite_rgba_path: str = ""  # populated only for fly/motion fallback
    degraded_reason: str = ""
    delta_pixels: int = 0

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["sub_elements"] = [s.to_dict() for s in self.sub_elements]
        return d


@dataclass
class SlideRevealPlan:
    """Complete progressive reveal representation for one visible PPTX slide."""

    slide_num: int  # 1-based visible slide index
    orig_slide_xml: str
    slide_w_emu: int
    slide_h_emu: int
    canvas_w: int
    canvas_h: int
    is_dark_theme: bool
    has_native_timing: bool
    title_text: str
    orig_ref_png: str  # ground-truth unmodified LibreOffice export
    state0_png: str  # persistent backdrop + chrome/title
    steps: list[RevealStep] = field(default_factory=list)
    state0_sub_elements: list[SubElementBox] = field(default_factory=list)
    figure_crops: list[dict[str, Any]] = field(default_factory=list)
    degraded_notes: list[str] = field(default_factory=list)
    final_vs_orig_ssim: float = 0.0
    final_vs_orig_mae: float = 255.0
    final_vs_orig_changed_ratio: float = 1.0
    base_gate_passed: bool = False
    base_gate_violations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["steps"] = [s.to_dict() for s in self.steps]
        d["state0_sub_elements"] = [se.to_dict() for se in self.state0_sub_elements]
        return d


@dataclass
class WordTimestamp:
    """Single script token aligned to continuous WAV time via SenseVoice CTC DP + sentence anchor."""

    token: str
    start_s: float
    end_s: float
    sentence_idx: int
    matched: bool = True
    confidence: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VisualCueSpec:
    """One universal visual cue event synchronized to the same lecture speech timeline."""

    cue_id: str
    primitive: str  # multiply_highlight | clean_underline | hairline_frame | figure_module_lightup | soft_focus_zoom | safe_bar
    target_step_id: str
    target_sub_id: str = ""  # fine-grained sub-element id when targeting a specific line/row
    target_bbox_norm: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])
    target_bboxes_norm: list[list[float]] | None = None  # optional multi-region targets (e.g. diagonal cells or 2 lines)
    outer_block_id: str = ""  # stable block id so outer spotlight stays motionless within same block
    outer_block_bbox_norm: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])
    backref_bbox_norm: list[float] | None = None
    backref_step_id: str = ""
    start_s: float = 0.0
    end_s: float = 0.0
    anchor_keyword: str = ""
    sentence_idx: int = 0
    opacity: float = 0.50
    pad_px: int = 4
    zoom_scale: float = 1.0  # strictly 1.0 (zero cropping)
    downgraded_from: str = ""
    downgrade_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class NarrationSentence:
    """One spoken sentence with measured CosyVoice3 boundaries and bound reveal/cue actions."""

    sentence_idx: int
    beat_id: str
    subtitle_text: str
    tts_text: str
    reveal_step_ids: list[str] = field(default_factory=list)
    cue_primitive: str = "none"  # none | multiply_highlight | clean_underline | hairline_frame | figure_module_lightup | soft_focus_zoom
    cue_target_sub_id: str = ""
    cue_backref_step_id: str = ""
    cue_keyword: str = ""
    start_s: float = 0.0
    end_s: float = 0.0
    audio_dur_s: float = 0.0
    pause_after_s: float = 0.22
    wav_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SlideFeedbackRecord:
    """Transparent per-page audit and auto-repair log (never hides unresolved defects)."""

    slide_num: int
    title_text: str
    has_native_timing: bool
    step_count: int
    cue_count: int
    retries_used: int
    initial_programmatic_violations: list[str] = field(default_factory=list)
    initial_vlm_defects: list[str] = field(default_factory=list)
    repair_actions: list[str] = field(default_factory=list)
    final_programmatic_metrics: dict[str, Any] = field(default_factory=dict)
    final_programmatic_violations: list[str] = field(default_factory=list)
    final_vlm_scores: dict[str, Any] = field(default_factory=dict)
    final_vlm_defects: list[str] = field(default_factory=list)
    degraded_items: list[str] = field(default_factory=list)
    status: str = "pending"  # passed | passed_after_repair | degraded_passed | unresolved_failed
    keyframe_paths: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Four Interface Adapters matching smartcourse.pipeline_v2 read-only contracts
# ---------------------------------------------------------------------------


def to_pipeline_v2_scene_graph(plan: SlideRevealPlan) -> dict[str, Any]:
    """Adapter #1: Export SlideRevealPlan in exact SlideSceneGraph.to_dict() schema (pipeline_v2 L918)."""
    objects: list[dict[str, Any]] = []
    logical_order: list[str] = []
    z = 1
    for step in plan.steps:
        obj_id = f"s{plan.slide_num:02d}_{step.step_id}"
        logical_order.append(obj_id)
        obj_type = {
            "table": "table",
            "formula": "equation_omml",
            "figure": "picture",
            "group": "group",
        }.get(step.kind, "textbox")
        reveal_mode = {
            "table": "row_reveal",
            "formula": "equation_step_reveal",
            "figure": "fade_in",
            "group": "group_logical_reveal",
        }.get(step.kind, "line_reveal")
        paras = [
            {"text": sub.text, "level": 0, "align": "l", "has_bullet": False, "runs": []}
            for sub in step.sub_elements
            if sub.text.strip()
        ] or ([{"text": step.text, "level": 0, "align": "l", "has_bullet": False, "runs": []}] if step.text.strip() else [])
        objects.append(
            {
                "object_id": obj_id,
                "xml_id": step.xml_sp_ids[0] if step.xml_sp_ids else str(z),
                "name": step.step_id,
                "obj_type": obj_type,
                "z_order": z,
                "bbox_norm": list(step.bbox_norm),
                "parent_group_id": None,
                "placeholder_type": "",
                "is_header_footer": False,
                "text": step.text,
                "paragraphs": paras,
                "font_family": "",
                "font_size_pt": None,
                "fill_hex": "",
                "stroke_hex": "",
                "shape_preset": "",
                "media_rel_path": "",
                "extracted_media_path": step.state_png_path,
                "table_rows": [[sub.text] for sub in step.sub_elements if sub.kind == "table_row"],
                "equation_steps": [sub.text for sub in step.sub_elements if sub.kind == "equation"],
                "connector_from_xml_id": "",
                "connector_to_xml_id": "",
                "reveal_mode": reveal_mode,
                "group_child_ids": [sub.sub_id for sub in step.sub_elements],
                "style_meta": {
                    "source_mode": step.source_mode,
                    "effect_type": step.effect_type,
                    "sub_elements": [sub.to_dict() for sub in step.sub_elements],
                },
            }
        )
        z += 1
    return {
        "slide_num": plan.slide_num,
        "slide_xml_path": plan.orig_slide_xml,
        "slide_w_emu": plan.slide_w_emu,
        "slide_h_emu": plan.slide_h_emu,
        "bg_hex": "#101622" if plan.is_dark_theme else "#FFFFFF",
        "title_text": plan.title_text,
        "object_count": len(objects),
        "unsupported_count": 0,
        "progressive_supported": bool(plan.base_gate_passed),
        "mc_fallback_skipped_count": 0,
        "ole_preview_deduped_count": 0,
        "objects": objects,
        "unsupported_objects": [],
        "figure_text_links": [],
        "logical_order_ids": logical_order,
    }


def to_pipeline_v2_asr_and_beats(
    sentences: list[NarrationSentence],
    word_timestamps: list[WordTimestamp],
    asr_raw_text: str,
    asr_elapsed_ms: float = 0.0,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Adapter #2: Export ASR dict (asr_offline.py) and beat_timings list (BeatSegment.to_dict(), pipeline_v2 L1736)."""
    asr_result = {
        "ok": True,
        "raw_text": asr_raw_text,
        "text": asr_raw_text,
        "elapsed_ms": round(float(asr_elapsed_ms), 1),
        "backend": "sensevoice-small-int8-onnx-dp",
        "word_timestamps": [w.to_dict() for w in word_timestamps],
    }
    beat_timings: list[dict[str, Any]] = []
    for s in sentences:
        dur = round(max(0.4, float(s.audio_dur_s)), 3)
        pause = round(max(0.0, float(s.pause_after_s)), 3)
        beat_timings.append(
            {
                "beat_id": s.beat_id,
                "target": s.reveal_step_ids[0] if s.reveal_step_ids else "board",
                "intent": s.cue_primitive if s.cue_primitive != "none" else "explain",
                "raw_template": s.subtitle_text,
                "subtitle_text": s.subtitle_text,
                "tts_text": s.tts_text,
                "is_qualitative_flip": False,
                "audio_dur_s": dur,
                "pause_after_s": pause,
                "start_s": round(float(s.start_s), 3),
                "end_s": round(float(s.end_s), 3),
                "manim_run_time_s": round(max(0.4, min(dur * 0.72, 2.8)), 3),
                "html_keyframe": {
                    "beat_id": s.beat_id,
                    "target": s.reveal_step_ids[0] if s.reveal_step_ids else "board",
                    "start_s": round(float(s.start_s), 3),
                    "active_end_s": round(float(s.start_s) + dur, 3),
                    "hold_end_s": round(float(s.end_s), 3),
                    "highlight": s.cue_primitive != "none",
                },
            }
        )
    return asr_result, beat_timings


def to_pipeline_v2_progressive_meta(
    plan: SlideRevealPlan,
    feedback: SlideFeedbackRecord,
    reveal_schedule: list[dict[str, Any]],
    total_frames: int,
    unique_frames: int,
    pixel_maes: dict[str, float],
) -> dict[str, Any]:
    """Adapter #3: Export progressive render metadata matching render_progressive_orig_slide() (pipeline_v2 L2947)."""
    return {
        "slide_num": plan.slide_num,
        "progressive_mode": "dev_sync_cumulative_state_plus_cue",
        "object_count": len(plan.steps),
        "scheduled_object_count": len(reveal_schedule),
        "unsupported_object_count": 0,
        "unique_rendered_frames": int(unique_frames),
        "total_frames": int(total_frames),
        "pixel_mae_start_to_mid": round(float(pixel_maes.get("start_to_mid", 0.0)), 3),
        "pixel_mae_mid_to_end": round(float(pixel_maes.get("mid_to_end", 0.0)), 3),
        "pixel_mae_start_to_end": round(float(pixel_maes.get("start_to_end", 0.0)), 3),
        "keyframes": {
            "start": feedback.keyframe_paths.get("start", ""),
            "mid": feedback.keyframe_paths.get("mid", ""),
            "end": feedback.keyframe_paths.get("end", ""),
        },
        "reveal_schedule": reveal_schedule,
        "feedback_report": feedback.to_dict(),
    }


def to_pipeline_v2_vidu_kwargs(
    *,
    wav_path: Path | str,
    board_png: Path | str,
    board_video_mp4: Path | str,
    out_mp4: Path | str,
    sentences: list[NarrationSentence],
    board_video_start_frame: int = 0,
    fps: int = 24,
) -> dict[str, Any]:
    """Adapter #4: Export exact kwargs accepted by smartcourse.renderers.avatar_vidu.render_vidu_clip()."""
    subtitle_beats = [
        {
            "start": round(float(s.start_s), 3),
            "end": round(float(s.end_s), 3),
            "subtitle": s.subtitle_text,
        }
        for s in sentences
        if s.subtitle_text.strip()
    ]
    return {
        "wav_path": str(wav_path),
        "board_png": str(board_png),
        "board_video_mp4": str(board_video_mp4),
        "board_video_start_frame": int(board_video_start_frame),
        "out_mp4": str(out_mp4),
        "fps": int(fps),
        "subtitle_beats": subtitle_beats,
    }
