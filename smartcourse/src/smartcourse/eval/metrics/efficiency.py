"""Efficiency: Token/time ratios relative to full regeneration and cache hit rate."""

from __future__ import annotations

from typing import Any

from smartcourse.eval.metrics.common import clamp01
from smartcourse.eval.protocol import TurnExecutionArtifact


def compute_efficiency(
    artifact: TurnExecutionArtifact,
    *,
    ref_total_tokens: float = 3200.0,
    ref_wall_time_s: float = 28.0,
) -> dict[str, Any]:
    """Compute token/time efficiency ratios relative to full regeneration baseline."""
    rt = artifact.metrics_runtime
    prompt_tok = max(0.0, float(rt.get("prompt_tokens", 0.0)))
    comp_tok = max(0.0, float(rt.get("completion_tokens", 0.0)))
    total_tok = prompt_tok + comp_tok
    elapsed = max(0.0, float(rt.get("wall_time_s", 0.0)))
    cache_hit = clamp01(float(rt.get("cache_hit_ratio", 0.0)))
    fallback_used = 1.0 if float(rt.get("fallback_used", 0.0)) > 0.0 else 0.0

    token_ratio = total_tok / max(1.0, ref_total_tokens)
    time_ratio = elapsed / max(1e-3, ref_wall_time_s)
    tok_comp = clamp01(1.0 - 0.5 * token_ratio)
    time_comp = clamp01(1.0 - 0.5 * time_ratio)
    overall = clamp01(0.40 * tok_comp + 0.35 * time_comp + 0.25 * cache_hit - 0.05 * fallback_used)

    return {
        "score": round(overall, 4),
        "total_tokens": round(total_tok, 1),
        "prompt_tokens": round(prompt_tok, 1),
        "completion_tokens": round(comp_tok, 1),
        "wall_time_s": round(elapsed, 3),
        "token_ratio": round(token_ratio, 4),
        "time_ratio": round(time_ratio, 4),
        "token_savings_pct": round((1.0 - token_ratio) * 100.0, 1),
        "time_savings_pct": round((1.0 - time_ratio) * 100.0, 1),
        "cache_hit_ratio": round(cache_hit, 4),
        "fallback_used": int(fallback_used),
    }
