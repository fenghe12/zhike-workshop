"""Frozen shared data contracts aligned with ARCHITECTURE_SPEC.md section 5."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

MATH_LEVELS = ("novice", "intermediate", "advanced")
ENGINE_TYPES = ("manim", "pillow_stepwise", "browser_html_css", "vidu")
TEACHING_ACTIONS = (
    "opening",
    "define_concept",
    "ask_question",
    "guide_prediction",
    "show_counterexample",
    "derive_formula",
    "modify_parameter",
    "compare_results",
    "check_understanding",
    "resume_lecture",
    "summary",
)

MathLevel = Literal["novice", "intermediate", "advanced"]
EngineType = Literal["manim", "pillow_stepwise", "browser_html_css", "vidu"]


def _validate_unit_interval(name: str, value: float) -> float:
    fv = float(value)
    if not (0.0 <= fv <= 1.0):
        raise ValueError(f"{name} must be within [0.0, 1.0], got {value!r}")
    return fv


@dataclass
class StudentState:
    student_id: str
    math_level: MathLevel = "intermediate"
    mastery: dict[str, float] = field(default_factory=dict)
    misconceptions: list[str] = field(default_factory=list)
    history_turns: list[dict[str, Any]] = field(default_factory=list)
    concept_observations: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.math_level not in MATH_LEVELS:
            raise ValueError(f"Unsupported math_level: {self.math_level!r}")
        self.mastery = {
            str(k): _validate_unit_interval(f"mastery[{k!r}]", v)
            for k, v in self.mastery.items()
        }
        self.misconceptions = [str(m) for m in self.misconceptions]
        self.history_turns = [deepcopy(h) for h in self.history_turns]
        self.concept_observations = {str(k): deepcopy(v) for k, v in self.concept_observations.items()}

    def is_concept_observed(self, concept_id: str) -> bool:
        obs = self.concept_observations.get(concept_id)
        if isinstance(obs, dict):
            return int(obs.get("attempts", 0)) > 0 and obs.get("mastery_score") is not None
        return concept_id in self.mastery

    def get_mastery_for_scheduler(self, concept_id: str) -> tuple[float, str]:
        """Return (mastery_value, source_tag). Never treats unobserved concepts as measured."""
        obs = self.concept_observations.get(concept_id)
        if isinstance(obs, dict) and int(obs.get("attempts", 0)) > 0 and obs.get("mastery_score") is not None:
            return float(obs["mastery_score"]), str(obs.get("observation_source", "real_student_submission"))
        if concept_id in self.mastery:
            return float(self.mastery[concept_id]), "explicit_prior_mastery"
        return 0.50, "unobserved_neutral_prior"

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(asdict(self))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StudentState":
        return cls(
            student_id=str(data["student_id"]),
            math_level=data.get("math_level", "intermediate"),
            mastery=dict(data.get("mastery", {})),
            misconceptions=list(data.get("misconceptions", [])),
            history_turns=list(data.get("history_turns", [])),
            concept_observations=dict(data.get("concept_observations", {})),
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

    def __post_init__(self) -> None:
        if not self.slide_id.strip():
            raise ValueError("slide_id must be non-empty")
        if not self.domain.strip():
            raise ValueError("domain must be non-empty")
        self.params_schema = deepcopy(self.params_schema)
        self.initial_theta = deepcopy(self.initial_theta)
        self.predicates = [str(p) for p in self.predicates]
        self.bindings = {str(k): str(v) for k, v in self.bindings.items()}

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(asdict(self))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ExecutableStateModule":
        return cls(
            slide_id=str(data["slide_id"]),
            domain=str(data["domain"]),
            params_schema=dict(data["params_schema"]),
            initial_theta=dict(data["initial_theta"]),
            kernel_source=str(data["kernel_source"]),
            predicates=list(data.get("predicates", [])),
            bindings=dict(data.get("bindings", {})),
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
    engine: EngineType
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

    def __post_init__(self) -> None:
        if self.engine not in ENGINE_TYPES:
            raise ValueError(f"Unsupported engine: {self.engine!r}")
        if int(self.turn_idx) < 0:
            raise ValueError(f"turn_idx must be >= 0, got {self.turn_idx!r}")
        self.turn_idx = int(self.turn_idx)
        for el_id, box in self.visual_bboxes.items():
            if len(box) != 4:
                raise ValueError(f"visual_bboxes[{el_id!r}] must have 4 floats [x, y, w, h]")
            self.visual_bboxes[el_id] = [float(v) for v in box]
        self.metrics_runtime = {
            "prompt_tokens": float(self.metrics_runtime.get("prompt_tokens", 0.0)),
            "completion_tokens": float(self.metrics_runtime.get("completion_tokens", 0.0)),
            "wall_time_s": float(self.metrics_runtime.get("wall_time_s", 0.0)),
            "cache_hit_ratio": float(self.metrics_runtime.get("cache_hit_ratio", 0.0)),
            "fallback_used": float(self.metrics_runtime.get("fallback_used", 0.0)),
            **{
                str(k): float(v)
                for k, v in self.metrics_runtime.items()
                if k not in ("prompt_tokens", "completion_tokens", "wall_time_s", "cache_hit_ratio", "fallback_used")
            },
        }

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(asdict(self))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TurnExecutionArtifact":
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
            delta_d_keys=list(data["delta_d_keys"]),
            delta_r_keys=list(data["delta_r_keys"]),
            subtitle_text=str(data["subtitle_text"]),
            spoken_text=str(data["spoken_text"]),
            beat_timings=list(data["beat_timings"]),
            engine=data["engine"],
            visual_bboxes=dict(data["visual_bboxes"]),
            highlighted_elements=list(data["highlighted_elements"]),
            unchanged_elements=list(data["unchanged_elements"]),
            focus_cell=str(data["focus_cell"]),
            gesture_clips=list(data["gesture_clips"]),
            rendered_frame_paths=list(data["rendered_frame_paths"]),
            rendered_video_path=data.get("rendered_video_path"),
            audio_path=data.get("audio_path"),
            reference_slide_png=str(data["reference_slide_png"]),
            quiz_items=list(data["quiz_items"]),
            metrics_runtime=dict(data["metrics_runtime"]),
        )
