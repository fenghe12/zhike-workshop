"""Evaluation runner orchestrating multi-domain benchmarks and report outputs."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Sequence

SMARTCOURSE_ROOT = Path(__file__).resolve().parents[3]
if str(SMARTCOURSE_ROOT) not in sys.path:
    sys.path.insert(0, str(SMARTCOURSE_ROOT))

from benchmarks.verifiers import compute_deltas, deep_merge_theta, get_verifier
from smartcourse.eval.baselines import (
    BaselineAdapter,
    SyntheticPipelineAdapter,
    build_default_baseline_specs,
)
from smartcourse.eval.metrics import (
    compute_cmnc,
    compute_efficiency,
    compute_odsf,
    compute_teachquiz,
    compute_vcaf,
    compute_visualtalk,
)
from smartcourse.eval.protocol import (
    BaselineSpec,
    BenchmarkChapter,
    EvaluationRunResult,
    MetricScoreBundle,
    RuntimeFairnessConfig,
    TurnExecutionArtifact,
    get_eval_runtime_dir,
    inspect_miyun_gpu_status,
    validate_fairness_comparison,
)
from smartcourse.eval.report_builder import write_reports

DEFAULT_BENCHMARKS_DIR = SMARTCOURSE_ROOT / "benchmarks"
DEFAULT_REPORT_DIR = SMARTCOURSE_ROOT / "docs" / "eval_report"


def load_benchmark_suite(benchmarks_dir: str | Path | None = None) -> list[BenchmarkChapter]:
    base = Path(benchmarks_dir) if benchmarks_dir is not None else DEFAULT_BENCHMARKS_DIR
    suite_path = base / "benchmark_suite.json"
    suite = json.loads(suite_path.read_text(encoding="utf-8"))
    chapters: list[BenchmarkChapter] = []
    for entry in suite["chapters"]:
        bm_data = json.loads(Path(entry["benchmark_json"]).read_text(encoding="utf-8"))
        chapters.append(BenchmarkChapter.from_dict(bm_data))
    return chapters


class EvalRunner:
    """Coordinate fairness validation, 6-metric scoring, and HTML/MD report output."""

    def __init__(
        self,
        config: RuntimeFairnessConfig | None = None,
        *,
        benchmarks_dir: str | Path | None = None,
        runtime_dir: str | Path | None = None,
        report_dir: str | Path | None = None,
        ocr_fn: Callable[[str | Path], str] | None = None,
        asr_fn: Callable[[str | Path], str] | None = None,
    ) -> None:
        self.config = config or RuntimeFairnessConfig()
        self.benchmarks_dir = Path(benchmarks_dir) if benchmarks_dir else DEFAULT_BENCHMARKS_DIR
        self.runtime_dir = get_eval_runtime_dir(runtime_dir)
        self.report_dir = Path(report_dir) if report_dir else DEFAULT_REPORT_DIR
        self.ocr_fn = ocr_fn
        self.asr_fn = asr_fn

    def run(
        self,
        adapters: Sequence[BaselineAdapter],
        *,
        execution_mode: str = "synthetic_pipeline_check",
        chapter_ids: Sequence[str] | None = None,
        profile_levels: Sequence[str] | None = None,
        write_report_files: bool = True,
        gpu_status_path: str | Path | None = None,
    ) -> EvaluationRunResult:
        gpu_status = inspect_miyun_gpu_status(gpu_status_path)
        if execution_mode == "miyun_gpu_real_inference" and not gpu_status["released_for_eval"]:
            raise RuntimeError(
                "Miyun GPU has not been released in smartcourse/.runtime/miyun_gpu_status.json; "
                "refusing to launch GPU evaluation."
            )

        specs: list[BaselineSpec] = [a.spec for a in adapters]
        fairness_notes = validate_fairness_comparison(specs, self.config)

        chapters = load_benchmark_suite(self.benchmarks_dir)
        if chapter_ids:
            allowed = set(chapter_ids)
            chapters = [c for c in chapters if c.chapter_id in allowed]

        per_turn_records: list[dict[str, object]] = []
        run_id = datetime.now(timezone.utc).strftime("eval_%Y%m%d_%H%M%S")

        for adapter in adapters:
            sid = adapter.spec.system_id
            for chapter in chapters:
                verifier = get_verifier(chapter.verifier_id)
                style_spec = json.loads(Path(chapter.style_spec_path).read_text(encoding="utf-8"))
                profiles = chapter.student_profiles
                if profile_levels:
                    lv_set = set(profile_levels)
                    profiles = [p for p in profiles if p.math_level in lv_set]

                for profile in profiles:
                    theta_curr = dict(chapter.initial_theta)
                    prev_artifact: TurnExecutionArtifact | None = None
                    for turn in chapter.turns:
                        d_prev, r_prev = verifier.compute(theta_curr)
                        theta_next = deep_merge_theta(theta_curr, turn.delta_theta)
                        d_true, r_true = verifier.compute(theta_next)
                        delta_d, delta_r = compute_deltas(d_prev, d_true, r_prev, r_true)
                        changed_keys = set(delta_d) | set(delta_r)
                        expected_changed_elems = [
                            eid for eid, bind_keys in turn.visual_element_bindings.items()
                            if any(k in changed_keys for k in bind_keys)
                        ]
                        expected_numbers = verifier.extract_key_numbers(d_true, turn.key_numeric_keys)
                        # Allowed context numbers: all numeric values in derived_d and theta_next
                        context_vals: list[float] = [
                            float(turn.turn_idx),
                            *[float(v) for v in d_true.values() if isinstance(v, (int, float)) and not isinstance(v, bool)],
                        ]
                        ref_quiz = verifier.build_quiz_items(theta_next, profile.math_level)

                        artifact, avatar_frames = adapter.generate_turn(
                            chapter=chapter,
                            turn=turn,
                            profile=profile,
                            theta_before=theta_curr,
                            prev_artifact=prev_artifact,
                            verifier=verifier,
                            runtime_dir=self.runtime_dir,
                        )

                        cmnc = compute_cmnc(
                            artifact,
                            expected_numbers,
                            allowed_context_numbers=context_vals,
                            tolerance=self.config.numeric_tolerance,
                            ocr_fn=self.ocr_fn,
                            asr_fn=self.asr_fn,
                            runtime_dir=self.runtime_dir,
                            safe_rect=style_spec.get("safe_rect"),
                        )
                        vcaf = compute_vcaf(
                            artifact,
                            prev_artifact,
                            expected_changed_elements=expected_changed_elems,
                        )
                        odsf = compute_odsf(artifact, style_spec)
                        eff = compute_efficiency(artifact)
                        vt = compute_visualtalk(
                            artifact,
                            avatar_frame_paths=avatar_frames or None,
                        )
                        tq = compute_teachquiz(
                            artifact,
                            profile.math_level,
                            reference_quiz_items=ref_quiz,
                        )

                        bundle = MetricScoreBundle(
                            system_id=sid,
                            chapter_id=chapter.chapter_id,
                            turn_idx=turn.turn_idx,
                            math_level=profile.math_level,
                            cmnc_score=cmnc["score"],
                            vcaf_score=vcaf["score"],
                            odsf_score=odsf["score"],
                            efficiency_score=eff["score"],
                            visualtalk_score=vt["score"],
                            teachquiz_score=tq["score"],
                            details={
                                "cmnc": cmnc,
                                "vcaf": vcaf,
                                "odsf": odsf,
                                "efficiency": eff,
                                "visualtalk": vt,
                                "teachquiz": tq,
                            },
                        )
                        per_turn_records.append(bundle.to_dict())
                        theta_curr = theta_next
                        prev_artifact = artifact

        summary_by_system = _aggregate_by_system(per_turn_records)
        summary_by_chapter = _aggregate_by_chapter(per_turn_records)

        result = EvaluationRunResult(
            run_id=run_id,
            execution_mode=execution_mode,
            created_at_iso=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            fairness_config=self.config.to_dict(),
            gpu_status=gpu_status,
            baselines=[s.to_dict() for s in specs],
            fairness_notes=fairness_notes,
            per_turn_scores=per_turn_records,
            summary_by_system=summary_by_system,
            summary_by_chapter=summary_by_chapter,
        )

        # Persist run JSON + JSONL in persistent runtime directory
        out_run_dir = self.runtime_dir / "runs" / run_id
        out_run_dir.mkdir(parents=True, exist_ok=True)
        (out_run_dir / "eval_results.json").write_text(
            json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with (out_run_dir / "per_turn_scores.jsonl").open("w", encoding="utf-8") as fh:
            for row in per_turn_records:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

        if write_report_files:
            write_reports(result, self.report_dir)

        return result


_METRIC_KEYS = (
    "cmnc_score",
    "vcaf_score",
    "odsf_score",
    "efficiency_score",
    "visualtalk_score",
    "teachquiz_score",
)


def _aggregate_by_system(records: Sequence[dict[str, object]]) -> dict[str, dict[str, object]]:
    grouped: dict[str, list[dict[str, object]]] = {}
    for r in records:
        grouped.setdefault(str(r["system_id"]), []).append(r)
    out: dict[str, dict[str, object]] = {}
    for sid, items in grouped.items():
        avg_map = {
            k: round(sum(float(x[k]) for x in items) / len(items), 4)
            for k in _METRIC_KEYS
        }
        avg_map["macro_avg"] = round(sum(avg_map[k] for k in _METRIC_KEYS) / len(_METRIC_KEYS), 4)
        out[sid] = {**avg_map, "n_turns": len(items)}
    return out


def _aggregate_by_chapter(
    records: Sequence[dict[str, object]],
) -> dict[str, dict[str, dict[str, float]]]:
    grouped: dict[str, dict[str, list[dict[str, object]]]] = {}
    for r in records:
        ch = str(r["chapter_id"])
        sid = str(r["system_id"])
        grouped.setdefault(ch, {}).setdefault(sid, []).append(r)
    out: dict[str, dict[str, dict[str, float]]] = {}
    for ch, sys_map in grouped.items():
        out[ch] = {}
        for sid, items in sys_map.items():
            out[ch][sid] = {
                k: round(sum(float(x[k]) for x in items) / len(items), 4)
                for k in _METRIC_KEYS
            }
    return out


def main() -> None:
    cfg = RuntimeFairnessConfig()
    specs = build_default_baseline_specs(cfg)
    adapters = [SyntheticPipelineAdapter(s, cfg) for s in specs]
    runner = EvalRunner(cfg)
    result = runner.run(
        adapters,
        execution_mode="synthetic_pipeline_check",
        profile_levels=["intermediate"],
        write_report_files=True,
    )
    print(f"Completed {result.run_id} ({result.execution_mode})")
    print(json.dumps(result.summary_by_system, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
