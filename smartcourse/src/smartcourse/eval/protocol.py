"""Frozen cross-dialogue data contracts and fairness guards for SmartCourse eval.

Implements Section 5 of ARCHITECTURE_SPEC.md locally so evaluation modules remain
importable under ``PYTHONPATH=smartcourse/src`` before ``smartcourse.schemas`` is
populated by the core engine track. When ``smartcourse.schemas`` becomes present,
``coerce_turn_artifact`` accepts instances from either module seamlessly.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, Sequence

MathLevel = Literal["novice", "intermediate", "advanced"]
RenderEngine = Literal["manim", "pillow_stepwise", "browser_html_css", "vidu"]
ComparisonGroup = Literal["matched_tool", "unassisted", "ablation"]

SMARTCOURSE_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_EVAL_RUNTIME_DIR = SMARTCOURSE_ROOT / ".runtime" / "eval"
DEFAULT_MIYUN_GPU_STATUS_PATH = SMARTCOURSE_ROOT / ".runtime" / "miyun_gpu_status.json"

FORBIDDEN_NON_PERSISTENT_PREFIXES = ("/tmp", "/var/tmp", "/private/tmp", "/private/var/tmp")

VALID_FOCUS_CELLS = ("left_top", "left_mid", "left_bottom", "center_camera")
VALID_ENGINES = ("manim", "pillow_stepwise", "browser_html_css", "vidu")
VALID_MATH_LEVELS = ("novice", "intermediate", "advanced")
VALID_COMPARISON_GROUPS = ("matched_tool", "unassisted", "ablation")

REQUIRED_ARTIFACT_KEYS = (
    "session_id",
    "turn_idx",
    "question",
    "student_state_before",
    "student_state_after",
    "teaching_action",
    "theta_before",
    "theta_after",
    "delta_theta",
    "derived_d",
    "regimes_r",
    "delta_d_keys",
    "delta_r_keys",
    "subtitle_text",
    "spoken_text",
    "beat_timings",
    "engine",
    "visual_bboxes",
    "highlighted_elements",
    "unchanged_elements",
    "focus_cell",
    "gesture_clips",
    "rendered_frame_paths",
    "rendered_video_path",
    "audio_path",
    "reference_slide_png",
    "quiz_items",
    "metrics_runtime",
)


def _assert_persistent_path(path: Path) -> Path:
    resolved = path.resolve()
    text = str(resolved)
    for prefix in FORBIDDEN_NON_PERSISTENT_PREFIXES:
        if text == prefix or text.startswith(prefix + "/"):
            raise ValueError(f"Non-persistent directory is forbidden: {resolved}")
    return resolved


def get_eval_runtime_dir(base_dir: str | Path | None = None) -> Path:
    """Return and initialize persistent runtime directory for evaluation caches."""
    target = Path(base_dir) if base_dir is not None else DEFAULT_EVAL_RUNTIME_DIR
    target = _assert_persistent_path(target)
    for sub in ("", "tmp", "ocr_cache", "runs", "lo_tmp", "lo_profile"):
        (target / sub).mkdir(parents=True, exist_ok=True)
    return target


def get_persistent_subprocess_env(runtime_dir: str | Path | None = None) -> dict[str, str]:
    """Build subprocess env with TMPDIR/TEMP/TMP redirected to persistent storage."""
    rt = get_eval_runtime_dir(runtime_dir)
    tmp_dir = str(rt / "tmp")
    env = dict(os.environ)
    env["TMPDIR"] = tmp_dir
    env["TEMP"] = tmp_dir
    env["TMP"] = tmp_dir
    return env


def inspect_miyun_gpu_status(status_path: str | Path | None = None) -> dict[str, Any]:
    """Read Miyun GPU release status without launching any remote task."""
    path = Path(status_path) if status_path is not None else DEFAULT_MIYUN_GPU_STATUS_PATH
    if not path.is_file():
        return {
            "status_file_present": False,
            "released_for_eval": False,
            "owner": "unknown",
            "stage": "waiting_for_dialogue_1_m3",
            "path": str(path),
        }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "status_file_present": True,
            "released_for_eval": False,
            "owner": "unknown",
            "stage": "unreadable_status_file",
            "error": str(exc),
            "path": str(path),
        }

    owner = str(payload.get("owner", "")).lower()
    state = str(payload.get("status", payload.get("state", ""))).lower()
    in_use = bool(payload.get("in_use", payload.get("busy", state in ("busy", "occupied", "running", "locked"))))
    explicit_release = bool(
        payload.get("released", False)
        or payload.get("released_for_eval", False)
        or state in ("released", "idle", "free")
        or (owner in ("", "none") and ("ready" in state or "idle" in state))
    )
    released = explicit_release and not in_use
    return {
        "status_file_present": True,
        "released_for_eval": released,
        "owner": owner or "none",
        "stage": str(payload.get("stage", payload.get("milestone", "unspecified"))),
        "raw": payload,
        "path": str(path),
    }


@dataclass
class StudentState:
    student_id: str
    math_level: MathLevel
    mastery: dict[str, float] = field(default_factory=dict)
    misconceptions: list[str] = field(default_factory=list)
    history_turns: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StudentState":
        level = data["math_level"]
        if level not in VALID_MATH_LEVELS:
            raise ValueError(f"Unsupported math_level: {level}")
        return cls(
            student_id=str(data["student_id"]),
            math_level=level,
            mastery={str(k): float(v) for k, v in data.get("mastery", {}).items()},
            misconceptions=[str(x) for x in data.get("misconceptions", [])],
            history_turns=list(data.get("history_turns", [])),
        )


@dataclass
class ExecutableStateModule:
    slide_id: str
    domain: str
    params_schema: dict[str, dict[str, Any]]
    initial_theta: dict[str, Any]
    kernel_source: str
    predicates: list[str] = field(default_factory=list)
    bindings: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ExecutableStateModule":
        return cls(
            slide_id=str(data["slide_id"]),
            domain=str(data["domain"]),
            params_schema=dict(data.get("params_schema", {})),
            initial_theta=dict(data.get("initial_theta", {})),
            kernel_source=str(data.get("kernel_source", "")),
            predicates=[str(p) for p in data.get("predicates", [])],
            bindings={str(k): str(v) for k, v in data.get("bindings", {}).items()},
        )


@dataclass
class TurnExecutionArtifact:
    session_id: str
    turn_idx: int
    question: str
    student_state_before: dict[str, Any]
    student_state_after: dict[str, Any]
    teaching_action: str
    theta_before: dict[str, Any]
    theta_after: dict[str, Any]
    delta_theta: dict[str, Any]
    derived_d: dict[str, Any]
    regimes_r: dict[str, Any]
    delta_d_keys: list[str]
    delta_r_keys: list[str]
    subtitle_text: str
    spoken_text: str
    beat_timings: list[dict[str, Any]]
    engine: RenderEngine
    visual_bboxes: dict[str, list[float]]
    highlighted_elements: list[str]
    unchanged_elements: list[str]
    focus_cell: str
    gesture_clips: list[dict[str, Any]]
    rendered_frame_paths: list[str]
    rendered_video_path: str | None
    audio_path: str | None
    reference_slide_png: str
    quiz_items: list[dict[str, Any]]
    metrics_runtime: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TurnExecutionArtifact":
        missing = [k for k in REQUIRED_ARTIFACT_KEYS if k not in data]
        if missing:
            raise ValueError(f"TurnExecutionArtifact missing required fields: {missing}")
        engine = str(data["engine"])
        if engine not in VALID_ENGINES:
            raise ValueError(f"Unsupported engine: {engine}")
        return cls(
            session_id=str(data["session_id"]),
            turn_idx=int(data["turn_idx"]),
            question=str(data["question"]),
            student_state_before=dict(data["student_state_before"]),
            student_state_after=dict(data["student_state_after"]),
            teaching_action=str(data["teaching_action"]),
            theta_before=dict(data["theta_before"]),
            theta_after=dict(data["theta_after"]),
            delta_theta=dict(data["delta_theta"]),
            derived_d=dict(data["derived_d"]),
            regimes_r=dict(data["regimes_r"]),
            delta_d_keys=[str(x) for x in data["delta_d_keys"]],
            delta_r_keys=[str(x) for x in data["delta_r_keys"]],
            subtitle_text=str(data["subtitle_text"]),
            spoken_text=str(data["spoken_text"]),
            beat_timings=[dict(x) for x in data["beat_timings"]],
            engine=engine,  # type: ignore[arg-type]
            visual_bboxes={
                str(k): [float(c) for c in v]
                for k, v in data["visual_bboxes"].items()
            },
            highlighted_elements=[str(x) for x in data["highlighted_elements"]],
            unchanged_elements=[str(x) for x in data["unchanged_elements"]],
            focus_cell=str(data["focus_cell"]),
            gesture_clips=[dict(x) for x in data["gesture_clips"]],
            rendered_frame_paths=[str(x) for x in data["rendered_frame_paths"]],
            rendered_video_path=(str(data["rendered_video_path"]) if data["rendered_video_path"] is not None else None),
            audio_path=(str(data["audio_path"]) if data["audio_path"] is not None else None),
            reference_slide_png=str(data["reference_slide_png"]),
            quiz_items=[dict(x) for x in data["quiz_items"]],
            metrics_runtime={str(k): float(v) for k, v in data["metrics_runtime"].items()},
        )


def coerce_turn_artifact(obj: TurnExecutionArtifact | dict[str, Any] | Any) -> TurnExecutionArtifact:
    """Convert dict or external schema dataclass into evaluation TurnExecutionArtifact."""
    if isinstance(obj, TurnExecutionArtifact):
        return obj
    if isinstance(obj, dict):
        return TurnExecutionArtifact.from_dict(obj)
    if hasattr(obj, "to_dict") and callable(obj.to_dict):
        return TurnExecutionArtifact.from_dict(obj.to_dict())
    raise TypeError(f"Cannot coerce object of type {type(obj).__name__} to TurnExecutionArtifact")


@dataclass
class RuntimeFairnessConfig:
    """Uniform runtime configuration shared across all evaluated systems."""

    model_name: str = "Qwen4-35B-A3B-Ultra"
    font_family: str = "Noto Sans CJK SC"
    resolution: tuple[int, int] = (1920, 1080)
    timeout_s: float = 120.0
    max_repair_rounds: int = 2
    temperature: float = 0.0
    numeric_tolerance: float = 1e-2

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["resolution"] = list(self.resolution)
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RuntimeFairnessConfig":
        res = data.get("resolution", [1920, 1080])
        return cls(
            model_name=str(data.get("model_name", "Qwen4-35B-A3B-Ultra")),
            font_family=str(data.get("font_family", "Noto Sans CJK SC")),
            resolution=(int(res[0]), int(res[1])),
            timeout_s=float(data.get("timeout_s", 120.0)),
            max_repair_rounds=int(data.get("max_repair_rounds", 2)),
            temperature=float(data.get("temperature", 0.0)),
            numeric_tolerance=float(data.get("numeric_tolerance", 1e-2)),
        )


@dataclass
class BaselineSpec:
    """Explicit specification of a system or ablation variant in the benchmark."""

    system_id: str
    display_name: str
    comparison_group: ComparisonGroup
    has_python_tool: bool
    has_style_context: bool
    has_dual_graph: bool
    has_stability_penalty: bool
    has_gesture_grammar: bool
    has_bkt_personalization: bool
    model_name: str
    font_family: str
    resolution: tuple[int, int]
    timeout_s: float
    ablation_of: str | None = None
    removed_component: str | None = None
    description: str = ""
    precomputed_flags: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["resolution"] = list(self.resolution)
        return payload


def validate_fairness_comparison(
    specs: Sequence[BaselineSpec],
    config: RuntimeFairnessConfig,
) -> list[str]:
    """Validate that benchmark comparisons forbid asymmetric cheating and hardcoding.

    Raises ``ValueError`` if any fairness invariant fails; returns a list of
    informational notes describing valid comparison groupings.
    """
    if not specs:
        raise ValueError("Baseline list must not be empty.")

    errors: list[str] = []
    seen_ids: set[str] = set()
    by_group: dict[str, list[BaselineSpec]] = {}

    for spec in specs:
        if spec.system_id in seen_ids:
            errors.append(f"Duplicate system_id: {spec.system_id}")
        seen_ids.add(spec.system_id)

        if spec.comparison_group not in VALID_COMPARISON_GROUPS:
            errors.append(f"{spec.system_id}: invalid comparison_group '{spec.comparison_group}'")

        if spec.model_name != config.model_name:
            errors.append(
                f"{spec.system_id}: model mismatch ({spec.model_name} != {config.model_name})"
            )
        if spec.font_family != config.font_family:
            errors.append(
                f"{spec.system_id}: font mismatch ({spec.font_family} != {config.font_family})"
            )
        if tuple(spec.resolution) != tuple(config.resolution):
            errors.append(
                f"{spec.system_id}: resolution mismatch ({spec.resolution} != {config.resolution})"
            )
        if abs(spec.timeout_s - config.timeout_s) > 1e-6:
            errors.append(
                f"{spec.system_id}: timeout mismatch ({spec.timeout_s} != {config.timeout_s})"
            )
        if spec.precomputed_flags:
            forbidden_flags = sorted(spec.precomputed_flags.keys())
            errors.append(
                f"{spec.system_id}: hardcoded precomputed metric flags forbidden: {forbidden_flags}"
            )
        by_group.setdefault(spec.comparison_group, []).append(spec)

    matched = by_group.get("matched_tool", [])
    for spec in matched:
        if not spec.has_python_tool:
            errors.append(
                f"{spec.system_id}: placed in 'matched_tool' group without Python tool access"
            )
        if not spec.has_style_context:
            errors.append(
                f"{spec.system_id}: placed in 'matched_tool' group without source .pptx style context"
            )

    unassisted = by_group.get("unassisted", [])
    for spec in unassisted:
        if spec.has_python_tool:
            errors.append(
                f"{spec.system_id}: placed in 'unassisted' group while enabled Python tool access"
            )

    ablation = by_group.get("ablation", [])
    for spec in ablation:
        if not spec.has_python_tool:
            errors.append(
                f"{spec.system_id}: ablation variant must keep Python tool parity with full model"
            )
        if not spec.ablation_of or not spec.removed_component:
            errors.append(
                f"{spec.system_id}: ablation variant must declare ablation_of and removed_component"
            )

    if errors:
        raise ValueError("Fairness validation failed:\n- " + "\n- ".join(errors))

    return [
        f"group={grp}: count={len(items)} systems={[s.system_id for s in items]}"
        for grp, items in sorted(by_group.items())
    ]


@dataclass
class StudentProfile:
    student_id: str
    math_level: MathLevel
    label_zh: str
    mastery: dict[str, float]
    misconceptions: list[str]
    question_style: str

    def to_student_state(self) -> StudentState:
        return StudentState(
            student_id=self.student_id,
            math_level=self.math_level,
            mastery=dict(self.mastery),
            misconceptions=list(self.misconceptions),
            history_turns=[],
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StudentProfile":
        return cls(
            student_id=str(data["student_id"]),
            math_level=data["math_level"],
            label_zh=str(data["label_zh"]),
            mastery={str(k): float(v) for k, v in data["mastery"].items()},
            misconceptions=[str(x) for x in data["misconceptions"]],
            question_style=str(data.get("question_style", "")),
        )


@dataclass
class BenchmarkTurn:
    turn_idx: int
    question: str
    delta_theta: dict[str, Any]
    expected_action: str
    expected_focus_cell: str
    expected_delta_d_keys: list[str]
    expected_delta_r_keys: list[str]
    visual_element_bindings: dict[str, list[str]]
    key_numeric_keys: list[str]
    teach_quiz_templates: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BenchmarkTurn":
        return cls(
            turn_idx=int(data["turn_idx"]),
            question=str(data["question"]),
            delta_theta=dict(data["delta_theta"]),
            expected_action=str(data["expected_action"]),
            expected_focus_cell=str(data["expected_focus_cell"]),
            expected_delta_d_keys=[str(x) for x in data["expected_delta_d_keys"]],
            expected_delta_r_keys=[str(x) for x in data["expected_delta_r_keys"]],
            visual_element_bindings={
                str(k): [str(x) for x in v]
                for k, v in data.get("visual_element_bindings", {}).items()
            },
            key_numeric_keys=[str(x) for x in data.get("key_numeric_keys", [])],
            teach_quiz_templates=[dict(x) for x in data.get("teach_quiz_templates", [])],
        )


@dataclass
class BenchmarkChapter:
    chapter_id: str
    domain: str
    title_zh: str
    source_pptx: str
    source_slide_index: int
    reference_slide_png: str
    style_spec_path: str
    initial_theta: dict[str, Any]
    params_schema: dict[str, dict[str, Any]]
    predicates: list[str]
    turns: list[BenchmarkTurn]
    student_profiles: list[StudentProfile]
    verifier_id: str
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BenchmarkChapter":
        return cls(
            chapter_id=str(data["chapter_id"]),
            domain=str(data["domain"]),
            title_zh=str(data["title_zh"]),
            source_pptx=str(data["source_pptx"]),
            source_slide_index=int(data["source_slide_index"]),
            reference_slide_png=str(data["reference_slide_png"]),
            style_spec_path=str(data["style_spec_path"]),
            initial_theta=dict(data["initial_theta"]),
            params_schema=dict(data["params_schema"]),
            predicates=[str(x) for x in data["predicates"]],
            turns=[BenchmarkTurn.from_dict(t) for t in data["turns"]],
            student_profiles=[StudentProfile.from_dict(p) for p in data["student_profiles"]],
            verifier_id=str(data["verifier_id"]),
            notes=str(data.get("notes", "")),
        )


@dataclass
class MetricScoreBundle:
    system_id: str
    chapter_id: str
    turn_idx: int
    math_level: MathLevel
    cmnc_score: float
    vcaf_score: float
    odsf_score: float
    efficiency_score: float
    visualtalk_score: float
    teachquiz_score: float
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvaluationRunResult:
    run_id: str
    execution_mode: str
    created_at_iso: str
    fairness_config: dict[str, Any]
    gpu_status: dict[str, Any]
    baselines: list[dict[str, Any]]
    fairness_notes: list[str]
    per_turn_scores: list[dict[str, Any]]
    summary_by_system: dict[str, dict[str, Any]]
    summary_by_chapter: dict[str, dict[str, dict[str, float]]]
    m3_artifact_audit: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
