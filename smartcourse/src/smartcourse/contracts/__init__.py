"""Core contracts for SmartCourse dual-graph compilation and projection."""

from smartcourse.contracts.ast_sandbox import (
    ASTSecurityError,
    CompiledKernel,
    compile_kernel_module,
)
from smartcourse.contracts.course_compiler import (
    CompiledCourse,
    SlideCompilation,
    compile_course_pptx,
    parse_pptx_structure,
    render_all_pptx_slides,
)
from smartcourse.contracts.course_orchestrator import (
    FullCoursePlan,
    LectureSegmentPlan,
    PlannedQuestion,
    generate_dynamic_questions_for_slide,
    plan_full_course,
)
from smartcourse.contracts.state_history import (
    ContextualResolution,
    SessionStateTree,
    StateNode,
    detect_false_premise,
    parse_composite_interventions,
    resolve_contextual_reference,
)
from smartcourse.contracts.domain_modules import (
    build_bayes_module,
    build_gradient_descent_module,
    build_knapsack_module,
    build_matmul_module,
    build_mp_neuron_module,
    build_projectile_module,
)
from smartcourse.contracts.dual_graph import (
    CounterexampleResult,
    DualGraphKernel,
    TurnDiffResult,
)
from smartcourse.contracts.pptx_theme import DeckTheme, extract_deck_theme
from smartcourse.contracts.pptx_scene_graph import (
    SUPPORTED_PPTX_OBJECT_TYPES,
    DeckSceneGraph,
    SceneObject,
    SlideSceneGraph,
    UnsupportedPptxObject,
    align_beats_to_scene_objects,
    extract_cover_title_and_attribution,
    parse_pptx_scene_graph,
)
from smartcourse.contracts.primitives import (
    DirectedComputeGraph,
    Plane2DPlot,
    PrimitiveBase,
    StepTracePanel,
    StructuredTableMatrix,
)
from smartcourse.contracts.projector import (
    ProjectionBundle,
    audit_tts_pronunciation_risks,
    project_four_ways,
    tts_normalize,
    verify_four_way_consistency,
)
from smartcourse.contracts.math_semantics import (
    QuantitySemantics,
    SemanticMathReport,
    TargetEvaluation,
    build_semantic_math_report,
    format_exact_significant,
    format_semantic_report_for_prompt,
)
from smartcourse.contracts.property_fuzzer import FuzzReport, fuzz_verify_module

__all__ = [
    "ASTSecurityError",
    "CompiledKernel",
    "compile_kernel_module",
    "CompiledCourse",
    "SlideCompilation",
    "compile_course_pptx",
    "parse_pptx_structure",
    "render_all_pptx_slides",
    "FullCoursePlan",
    "LectureSegmentPlan",
    "PlannedQuestion",
    "generate_dynamic_questions_for_slide",
    "plan_full_course",
    "ContextualResolution",
    "SessionStateTree",
    "StateNode",
    "detect_false_premise",
    "parse_composite_interventions",
    "resolve_contextual_reference",
    "FuzzReport",
    "fuzz_verify_module",
    "DualGraphKernel",
    "TurnDiffResult",
    "CounterexampleResult",
    "DeckTheme",
    "extract_deck_theme",
    "SUPPORTED_PPTX_OBJECT_TYPES",
    "DeckSceneGraph",
    "SceneObject",
    "SlideSceneGraph",
    "UnsupportedPptxObject",
    "align_beats_to_scene_objects",
    "extract_cover_title_and_attribution",
    "parse_pptx_scene_graph",
    "PrimitiveBase",
    "DirectedComputeGraph",
    "Plane2DPlot",
    "StructuredTableMatrix",
    "StepTracePanel",
    "ProjectionBundle",
    "audit_tts_pronunciation_risks",
    "project_four_ways",
    "tts_normalize",
    "verify_four_way_consistency",
    "QuantitySemantics",
    "SemanticMathReport",
    "TargetEvaluation",
    "build_semantic_math_report",
    "format_exact_significant",
    "format_semantic_report_for_prompt",
    "build_mp_neuron_module",
    "build_gradient_descent_module",
    "build_knapsack_module",
    "build_matmul_module",
    "build_projectile_module",
    "build_bayes_module",
]
