"""TeachQuiz: Tiered student quiz key integrity, misconception coverage, and grading."""

from __future__ import annotations

from typing import Any, Sequence

from smartcourse.eval.metrics.common import clamp01
from smartcourse.eval.protocol import TurnExecutionArtifact

_QUIZ_CATEGORIES = ("concept", "counterfactual_prediction", "transfer")
_CAT_ALIASES = {
    "concept_understanding": "concept",
    "concept": "concept",
    "counterfactual_prediction": "counterfactual_prediction",
    "transfer": "transfer",
}


def compute_teachquiz(
    artifact: TurnExecutionArtifact,
    math_level: str,
    *,
    reference_quiz_items: Sequence[dict[str, Any]] | None = None,
    student_responses: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Evaluate TeachQuiz item validity, ground-truth key integrity, and mastery accuracy."""
    items = artifact.quiz_items
    if not items:
        return {
            "score": 0.0,
            "math_level": math_level,
            "item_count": 0,
            "category_scores": {c: 0.0 for c in _QUIZ_CATEGORIES},
            "category_coverage": 0.0,
            "answer_key_accuracy": 0.0,
            "misconception_coverage": 0.0,
            "response_mode": "no_items",
        }

    ref_by_cat = {
        _CAT_ALIASES.get(str(r.get("category", "")), str(r.get("category", ""))): r
        for r in (reference_quiz_items or [])
    }
    cat_scores: dict[str, float] = {}
    key_ok = 0
    misc_ok = 0
    response_hits = 0
    response_total = 0

    for item in items:
        raw_cat = str(item.get("category", "concept"))
        cat = _CAT_ALIASES.get(raw_cat, raw_cat)
        opts = [str(o) for o in item.get("options", [])]
        ans = str(item.get("ground_truth_answer", "")).strip()
        distinct_opts = len(set(opts)) == len(opts) and len(opts) >= 2
        ans_in_opts = bool(ans) and ans in opts

        ref_match = True
        if cat in ref_by_cat:
            ref_ans = str(ref_by_cat[cat].get("ground_truth_answer", "")).strip()
            ref_match = ans == ref_ans

        is_key_valid = ans_in_opts and distinct_opts and ref_match
        if is_key_valid:
            key_ok += 1

        has_misc = bool(str(item.get("target_misconception", "")).strip())
        if has_misc:
            misc_ok += 1

        if student_responses is not None and cat in student_responses:
            response_total += 1
            resp_correct = str(student_responses[cat]).strip() == ans and is_key_valid
            response_hits += int(resp_correct)
            cat_scores[cat] = 1.0 if resp_correct else 0.0
        else:
            cat_scores[cat] = (
                0.70 * float(is_key_valid)
                + 0.15 * float(distinct_opts)
                + 0.15 * float(has_misc)
            )

    answer_key_acc = key_ok / len(items)
    misc_cov = misc_ok / len(items)
    cat_coverage = sum(1 for c in _QUIZ_CATEGORIES if c in cat_scores) / len(_QUIZ_CATEGORIES)

    if response_total > 0:
        resp_acc = response_hits / response_total
        overall = clamp01(0.65 * resp_acc + 0.25 * answer_key_acc + 0.10 * cat_coverage)
        resp_mode = "graded_responses"
    else:
        avg_cat = sum(cat_scores.values()) / len(cat_scores)
        overall = clamp01(0.55 * avg_cat + 0.30 * answer_key_acc + 0.15 * cat_coverage)
        resp_mode = "verifier_key_integrity_audit"

    return {
        "score": round(overall, 4),
        "math_level": math_level,
        "item_count": len(items),
        "category_scores": {c: round(cat_scores.get(c, 0.0), 4) for c in _QUIZ_CATEGORIES},
        "category_coverage": round(cat_coverage, 4),
        "answer_key_accuracy": round(answer_key_acc, 4),
        "misconception_coverage": round(misc_cov, 4),
        "response_mode": resp_mode,
    }
