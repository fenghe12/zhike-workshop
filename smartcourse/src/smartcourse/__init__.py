"""SmartCourse offline dual-graph instructional engine."""

from smartcourse.schemas.models import (
    ExecutableStateModule,
    StudentState,
    TurnExecutionArtifact,
)

__version__ = "0.1.0"
__all__ = [
    "StudentState",
    "ExecutableStateModule",
    "TurnExecutionArtifact",
    "__version__",
]
