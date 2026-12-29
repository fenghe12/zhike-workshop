"""Orchestrator generating the 5-domain STEM benchmark suite from modular specs."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

SMARTCOURSE_ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS_DIR = Path(__file__).resolve().parent
for p in (str(SMARTCOURSE_ROOT / "src"), str(SMARTCOURSE_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from benchmarks.domain_specs import get_domain_configs
from benchmarks.pptx_assets import (
    create_themed_pptx,
    extract_style_spec_from_png,
    render_pptx_slide_to_png,
    render_themed_slide_png,
)
from benchmarks.verifiers import compute_deltas, deep_merge_theta, get_verifier


def _build_turns_with_verified_deltas(
    verifier_id: str,
    initial_theta: dict[str, Any],
    turn_specs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    verifier = get_verifier(verifier_id)
    theta_curr = dict(initial_theta)
    d_prev, r_prev = verifier.compute(theta_curr)
    turns: list[dict[str, Any]] = []
    for spec in turn_specs:
        delta_theta = spec["delta_theta"]
        theta_next = deep_merge_theta(theta_curr, delta_theta)
        d_curr, r_curr = verifier.compute(theta_next)
        delta_d, delta_r = compute_deltas(d_prev, d_curr, r_prev, r_curr)
        turns.append(
            {
                "turn_idx": spec["turn_idx"],
                "question": spec["question"],
                "delta_theta": delta_theta,
                "expected_action": spec["expected_action"],
                "expected_focus_cell": spec["expected_focus_cell"],
                "expected_delta_d_keys": delta_d,
                "expected_delta_r_keys": delta_r,
                "visual_element_bindings": spec["visual_element_bindings"],
                "key_numeric_keys": spec["key_numeric_keys"],
                "teach_quiz_templates": verifier.build_quiz_items(theta_next, "intermediate"),
                "verified_preview_d": {k: d_curr[k] for k in spec["key_numeric_keys"] if k in d_curr},
                "verified_preview_r": r_curr,
            }
        )
        theta_curr, d_prev, r_prev = theta_next, d_curr, r_curr
    return turns


def build_all() -> dict[str, Any]:
    chapters_meta: list[dict[str, Any]] = []
    for cfg in get_domain_configs():
        ch_dir = BENCHMARKS_DIR / cfg["chapter_id"]
        ch_dir.mkdir(parents=True, exist_ok=True)
        src_pptx = Path(cfg["source_pptx"])
        ref_png = ch_dir / "reference_slide.png"

        if cfg["generate_pptx"]:
            pc = cfg["pptx_content"]
            create_themed_pptx(
                out_path=src_pptx,
                theme=cfg["theme"],
                course_label=pc["course_label"],
                chapter_label=pc["chapter_label"],
                footer_label=pc["footer_label"],
                slide_title=pc["slide_title"],
                bullets=pc["bullets"],
                formula_box_title=pc["formula_box_title"],
                formula_lines=pc["formula_lines"],
            )
            render_themed_slide_png(
                out_png=ref_png,
                theme=cfg["theme"],
                course_label=pc["course_label"],
                chapter_label=pc["chapter_label"],
                footer_label=pc["footer_label"],
                slide_title=pc["slide_title"],
                bullets=pc["bullets"],
                formula_box_title=pc["formula_box_title"],
                formula_lines=pc["formula_lines"],
            )
        else:
            if not src_pptx.is_file():
                raise FileNotFoundError(f"Read-only reference PPTX not found: {src_pptx}")
            render_pptx_slide_to_png(src_pptx, cfg["source_slide_index"], ref_png)

        style_spec = extract_style_spec_from_png(
            png_path=ref_png,
            theme_name=cfg["theme"]["name"],
            header_rect=cfg["header_rect"],
            footer_rect=cfg["footer_rect"],
            safe_rect=cfg["safe_rect"],
            declared_palette=cfg["theme"],
        )
        style_spec_path = ch_dir / "style_spec.json"
        style_spec_path.write_text(json.dumps(style_spec, ensure_ascii=False, indent=2), encoding="utf-8")

        turns = _build_turns_with_verified_deltas(
            verifier_id=cfg["verifier_id"],
            initial_theta=cfg["initial_theta"],
            turn_specs=cfg["turns"],
        )
        benchmark_doc = {
            "chapter_id": cfg["chapter_id"],
            "domain": cfg["domain"],
            "title_zh": cfg["title_zh"],
            "source_pptx": str(src_pptx),
            "source_slide_index": cfg["source_slide_index"],
            "reference_slide_png": str(ref_png),
            "style_spec_path": str(style_spec_path),
            "initial_theta": cfg["initial_theta"],
            "params_schema": cfg["params_schema"],
            "predicates": cfg["predicates"],
            "turns": turns,
            "student_profiles": cfg["profiles"],
            "verifier_id": cfg["verifier_id"],
            "notes": (
                "Read-only original PPTX reference"
                if not cfg["generate_pptx"]
                else "Standalone themed PPTX generated by build_benchmarks.py"
            ),
        }
        bm_path = ch_dir / "benchmark.json"
        bm_path.write_text(json.dumps(benchmark_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        (ch_dir / "student_profiles.json").write_text(
            json.dumps(cfg["profiles"], ensure_ascii=False, indent=2), encoding="utf-8"
        )
        chapters_meta.append(
            {
                "chapter_id": cfg["chapter_id"],
                "domain": cfg["domain"],
                "title_zh": cfg["title_zh"],
                "benchmark_json": str(bm_path),
                "reference_slide_png": str(ref_png),
                "style_spec_json": str(style_spec_path),
                "num_turns": len(turns),
                "num_profiles": len(cfg["profiles"]),
            }
        )

    suite_index = {
        "suite_version": "1.0",
        "chapter_count": len(chapters_meta),
        "total_turns": sum(x["num_turns"] for x in chapters_meta),
        "chapters": chapters_meta,
    }
    (BENCHMARKS_DIR / "benchmark_suite.json").write_text(
        json.dumps(suite_index, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return suite_index


if __name__ == "__main__":
    print(json.dumps(build_all(), ensure_ascii=False, indent=2))
