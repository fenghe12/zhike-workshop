"""Configurable studio, screen geometry, lecturer persona, and voice profile loader."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_BASE_CHARACTER_PROMPT = (
    "Full-body photorealistic female university lecturer standing in front of a plain solid "
    "light gray studio backdrop. Preserve the reference person's exact face, eyes, hair, navy "
    "blazer, white shirt and gray trousers. Keep her head posture natural and eye gaze steady "
    "directly toward the camera without darting or wandering eyes. Fixed tripod camera, keep the plain background completely still."
)


@dataclass
class StudioProfile:
    studio_id: str = "default_legacy_studio_v3"
    stage_bg_path: str = ""
    stage_geometry_path: str = ""
    teacher_image_path: str = ""
    lecturer_gender: str = "female"  # female | male
    lecturer_side: str = "viewer_right"  # viewer_right | viewer_left
    screen_side: str = "viewer_left"  # viewer_left | viewer_right
    base_character_prompt: str = DEFAULT_BASE_CHARACTER_PROMPT
    lecturer_persona_zh: str = "温和、严谨、表达清楚的高校女讲师"
    teacher_prompt_wav: str = ""
    teacher_tts_instruction: str = (
        "You are a helpful assistant. 请用清晰、温和、自然平稳的高校女讲师中文授课语气朗读，避免夸张感叹。<|endofprompt|>"
    )
    teacher_zero_shot_prompt_text: str = ""
    student_prompt_wav: str = ""
    student_prompt_text: str = ""
    student_tts_instruction: str = (
        "You are a helpful assistant. 请用清晰、自然、年轻男大学生的课堂提问语气朗读。<|endofprompt|>"
    )
    screen_inner_rect: list[int] = field(default_factory=lambda: [118, 183, 1029, 563])
    floor_y: int = 999
    lecturer_anchor_x: int = 1544
    target_height: int = 774

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _resolve_asset_path(raw: str, *, sc_root: Path, base_dir: Path) -> str:
    if not raw:
        return ""
    p = Path(raw)
    if p.is_absolute():
        return str(p)
    c1 = sc_root / p
    if c1.exists():
        return str(c1.resolve())
    c2 = base_dir / p
    if c2.exists():
        return str(c2.resolve())
    return str(c1)


def load_studio_profile(
    profile_path: Path | str | None,
    *,
    sc_root: Path,
    base_dir: Path,
    miyun_cfg: dict[str, Any] | None = None,
) -> StudioProfile:
    """Load a configurable studio/screen/avatar/voice profile, or fall back cleanly to legacy defaults."""
    mc = miyun_cfg or {}
    default_stage_bg = str(base_dir / "assets/m4-avatar/studio_v3/assets/lecture_hall_fullbody_stage_1080p.png")
    default_stage_geom = str(base_dir / "assets/m4-avatar/studio_v3/assets/stage_fullbody_geometry.json")
    default_teacher_img = str(base_dir / "assets/m4-avatar/studio_v3/hd_proto/teacher_a_vertical_hd.jpg")

    prof = StudioProfile(
        stage_bg_path=default_stage_bg,
        stage_geometry_path=default_stage_geom,
        teacher_image_path=default_teacher_img,
        teacher_prompt_wav=str(mc.get("teacher_prompt_wav", "")),
        student_prompt_wav=str(mc.get("student_prompt_wav", mc.get("teacher_prompt_wav", ""))),
        student_prompt_text=str(mc.get("student_prompt_text", "")),
    )

    if profile_path:
        pp = Path(profile_path)
        if not pp.is_file() and not pp.is_absolute():
            alt = sc_root / pp
            if alt.is_file():
                pp = alt
        if not pp.is_file():
            raise FileNotFoundError(f"Studio profile not found: {profile_path}")
        raw = json.loads(pp.read_text(encoding="utf-8"))
        prof.studio_id = str(raw.get("studio_id") or pp.stem)
        if raw.get("stage_bg_path"):
            prof.stage_bg_path = _resolve_asset_path(str(raw["stage_bg_path"]), sc_root=sc_root, base_dir=base_dir)
        if raw.get("stage_geometry_path"):
            prof.stage_geometry_path = _resolve_asset_path(str(raw["stage_geometry_path"]), sc_root=sc_root, base_dir=base_dir)
        if raw.get("teacher_image_path"):
            prof.teacher_image_path = _resolve_asset_path(str(raw["teacher_image_path"]), sc_root=sc_root, base_dir=base_dir)
        if raw.get("lecturer_gender"):
            prof.lecturer_gender = str(raw["lecturer_gender"]).strip().lower()
        if raw.get("lecturer_side"):
            prof.lecturer_side = str(raw["lecturer_side"]).strip().lower()
        if raw.get("screen_side"):
            prof.screen_side = str(raw["screen_side"]).strip().lower()
        if raw.get("base_character_prompt"):
            prof.base_character_prompt = str(raw["base_character_prompt"]).strip()
        if raw.get("lecturer_persona_zh"):
            prof.lecturer_persona_zh = str(raw["lecturer_persona_zh"]).strip()
        if raw.get("teacher_prompt_wav"):
            prof.teacher_prompt_wav = _resolve_asset_path(str(raw["teacher_prompt_wav"]), sc_root=sc_root, base_dir=base_dir)
        if raw.get("teacher_tts_instruction"):
            prof.teacher_tts_instruction = str(raw["teacher_tts_instruction"]).strip()
        if raw.get("teacher_zero_shot_prompt_text") is not None:
            prof.teacher_zero_shot_prompt_text = str(raw["teacher_zero_shot_prompt_text"]).strip()
        if raw.get("student_prompt_wav"):
            prof.student_prompt_wav = _resolve_asset_path(str(raw["student_prompt_wav"]), sc_root=sc_root, base_dir=base_dir)
        if raw.get("student_prompt_text") is not None:
            prof.student_prompt_text = str(raw["student_prompt_text"]).strip()
        if raw.get("student_tts_instruction"):
            prof.student_tts_instruction = str(raw["student_tts_instruction"]).strip()

    # Load exact pixel geometry from stage_geometry_path if available
    geom_p = Path(prof.stage_geometry_path)
    if geom_p.is_file():
        geom = json.loads(geom_p.read_text(encoding="utf-8"))
        if isinstance(geom.get("screenInnerRect"), list) and len(geom["screenInnerRect"]) == 4:
            prof.screen_inner_rect = [int(v) for v in geom["screenInnerRect"]]
        if geom.get("floorY") is not None:
            prof.floor_y = int(geom["floorY"])
        if geom.get("lecturerAnchorX") is not None:
            prof.lecturer_anchor_x = int(geom["lecturerAnchorX"])
        if geom.get("targetHeight") is not None:
            prof.target_height = int(geom["targetHeight"])
        if geom.get("lecturerSide"):
            prof.lecturer_side = str(geom["lecturerSide"]).strip().lower()
        if geom.get("screenSide"):
            prof.screen_side = str(geom["screenSide"]).strip().lower()

    return prof
