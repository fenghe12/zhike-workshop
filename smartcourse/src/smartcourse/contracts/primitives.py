"""Four domain-agnostic visual primitives with font-size decoupling."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

MIN_BODY_PX_720P = 13.0
MIN_TICK_PX_720P = 10.5


def resolve_font_px(base_px_720p: float, frame_height_px: int, is_tick: bool = False) -> float:
    """Enforce readable lower bounds scaled linearly from 720p without uniform text shrinking."""
    floor_720 = MIN_TICK_PX_720P if is_tick else MIN_BODY_PX_720P
    effective_720 = max(float(base_px_720p), floor_720)
    return round(effective_720 * (float(frame_height_px) / 720.0), 2)


@dataclass
class PrimitiveBase:
    element_id: str
    title: str
    depends_on_keys: list[str] = field(default_factory=list)
    preferred_aspect: float = 1.6
    min_size_norm: tuple[float, float] = (0.24, 0.22)
    priority: int = 1
    highlighted: bool = False
    ghost_previous: dict[str, Any] | None = None
    layout_hints: dict[str, Any] = field(default_factory=dict)

    @property
    def kind(self) -> str:
        return type(self).__name__

    def font_metrics(self, frame_height_px: int = 720) -> dict[str, float]:
        return {
            "body_px": resolve_font_px(15.0, frame_height_px, is_tick=False),
            "title_px": resolve_font_px(18.0, frame_height_px, is_tick=False),
            "tick_px": resolve_font_px(11.5, frame_height_px, is_tick=True),
        }

    def to_spec(self, box_px: tuple[int, int, int, int] = (0, 0, 480, 300), frame_height_px: int = 720) -> dict[str, Any]:
        data = asdict(self)
        data["kind"] = self.kind
        data["box_px"] = list(box_px)
        data["font_metrics"] = self.font_metrics(frame_height_px)
        return data


@dataclass
class DirectedComputeGraph(PrimitiveBase):
    """Generic directed graph (M-P neuron, backprop flow, Bayes net, FSM, shortest path)."""

    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)
    highlighted_nodes: list[str] = field(default_factory=list)
    highlighted_edges: list[str] = field(default_factory=list)
    subtitle: str = ""
    preferred_aspect: float = 1.9
    min_size_norm: tuple[float, float] = (0.36, 0.26)


@dataclass
class Plane2DPlot(PrimitiveBase):
    """Generic 2D plot (step curve, GD trajectory, calculus tangent/area, kinematics)."""

    x_range: tuple[float, float] = (0.0, 2.0)
    y_range: tuple[float, float] = (0.0, 1.2)
    x_label: str = "x"
    y_label: str = "y"
    curve_points: list[tuple[float, float]] = field(default_factory=list)
    reference_curve_points: list[tuple[float, float]] = field(default_factory=list)
    threshold_lines: list[dict[str, Any]] = field(default_factory=list)
    scatter_points: list[dict[str, Any]] = field(default_factory=list)
    preferred_aspect: float = 1.45
    min_size_norm: tuple[float, float] = (0.30, 0.28)


@dataclass
class StructuredTableMatrix(PrimitiveBase):
    """Generic table/matrix (truth table, matmul, DP grid, confusion matrix)."""

    headers: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    highlighted_rows: list[int] = field(default_factory=list)
    highlighted_cols: list[int] = field(default_factory=list)
    highlighted_cells: list[tuple[int, int]] = field(default_factory=list)
    preferred_aspect: float = 1.75
    min_size_norm: tuple[float, float] = (0.28, 0.20)


@dataclass
class StepTracePanel(PrimitiveBase):
    """Generic ordered derivation/code/state trace panel."""

    steps: list[str] = field(default_factory=list)
    active_step_indices: list[int] = field(default_factory=list)
    badge_text: str = ""
    preferred_aspect: float = 2.8
    min_size_norm: tuple[float, float] = (0.32, 0.14)
