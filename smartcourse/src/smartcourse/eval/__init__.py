"""SmartCourse multi-domain fair evaluation package."""

from smartcourse.eval.protocol import (
    BaselineSpec,
    BenchmarkChapter,
    BenchmarkTurn,
    EvaluationRunResult,
    ExecutableStateModule,
    MetricScoreBundle,
    RuntimeFairnessConfig,
    StudentProfile,
    StudentState,
    TurnExecutionArtifact,
    coerce_turn_artifact,
    get_eval_runtime_dir,
    inspect_miyun_gpu_status,
    validate_fairness_comparison,
)

__all__ = [
    "BaselineSpec",
    "BenchmarkChapter",
    "BenchmarkTurn",
    "EvaluationRunResult",
    "ExecutableStateModule",
    "MetricScoreBundle",
    "RuntimeFairnessConfig",
    "StudentProfile",
    "StudentState",
    "TurnExecutionArtifact",
    "coerce_turn_artifact",
    "get_eval_runtime_dir",
    "inspect_miyun_gpu_status",
    "validate_fairness_comparison",
]
