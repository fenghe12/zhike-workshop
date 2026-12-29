"""Compile-time property fuzz verification for ExecutableStateModule."""
from __future__ import annotations

import math
import random
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from typing import Any

from smartcourse.contracts.ast_sandbox import CompiledKernel, compile_kernel_module
from smartcourse.schemas.models import ExecutableStateModule


@dataclass
class FuzzReport:
    passed: bool
    samples_tested: int
    exceptions: list[dict[str, Any]] = field(default_factory=list)
    non_finite_values: list[dict[str, Any]] = field(default_factory=list)
    predicate_coverage: dict[str, dict[str, bool]] = field(default_factory=dict)
    unflipped_predicates: list[str] = field(default_factory=list)
    feedback_hints: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _check_finite(obj: Any, path: str = "D") -> list[str]:
    bad: list[str] = []
    if isinstance(obj, bool):
        return bad
    if isinstance(obj, (int, float)):
        if not math.isfinite(float(obj)):
            bad.append(f"{path}={obj!r}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            bad.extend(_check_finite(v, f"{path}.{k}"))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            bad.extend(_check_finite(v, f"{path}[{i}]"))
    return bad


def _sample_param(spec: dict[str, Any], rng: random.Random, mode: str) -> Any:
    ptype = spec.get("type", "float")
    if ptype == "list_float":
        lo = float(spec.get("min", -1.0))
        hi = float(spec.get("max", 1.0))
        length = int(spec.get("length", 3))
        if mode == "min":
            return [lo] * length
        if mode == "max":
            return [hi] * length
        if mode == "mid":
            return [round((lo + hi) / 2.0, 3)] * length
        return [round(rng.uniform(lo, hi), 3) for _ in range(length)]
    if ptype == "list_int":
        lo = int(spec.get("min", 0))
        hi = int(spec.get("max", 1))
        length = int(spec.get("length", 3))
        if mode == "min":
            return [lo] * length
        if mode == "max":
            return [hi] * length
        if mode == "mid":
            return [(lo + hi) // 2] * length
        return [rng.randint(lo, hi) for _ in range(length)]
    if ptype == "int":
        lo = int(spec.get("min", 0))
        hi = int(spec.get("max", 10))
        if mode == "min":
            return lo
        if mode == "max":
            return hi
        if mode == "mid":
            return (lo + hi) // 2
        return rng.randint(lo, hi)
    if ptype == "bool":
        if mode == "min":
            return False
        if mode == "max":
            return True
        return rng.choice([True, False])
    if ptype == "enum":
        choices = list(spec.get("choices", [0, 1]))
        if mode == "min":
            return choices[0]
        if mode == "max":
            return choices[-1]
        return rng.choice(choices)
    # float default
    lo = float(spec.get("min", 0.0))
    hi = float(spec.get("max", 1.0))
    if mode == "min":
        return lo
    if mode == "max":
        return hi
    if mode == "mid":
        return round((lo + hi) / 2.0, 4)
    return round(rng.uniform(lo, hi), 4)


def _flatten_dict(obj: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in obj.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            out.update(_flatten_dict(v, key))
        else:
            out[key] = v
    return out


def _eval_module_once(compiled: CompiledKernel, theta: dict[str, Any], predicates: list[str]) -> tuple[dict[str, Any], dict[str, bool]]:
    nested: dict[str, Any] = {}
    if compiled.entry_function is not None:
        res = compiled.entry_function(deepcopy(theta))
        if isinstance(res, dict):
            nested.update(res)
    else:
        for fn_name in compiled.topo_order:
            if fn_name.startswith("node_"):
                key = fn_name[len("node_"):]
                val = compiled.node_functions[key](deepcopy(theta), deepcopy(nested))
                nested[key] = deepcopy(val)

    flat_d = _flatten_dict(nested)
    regimes: dict[str, bool] = {}
    for pred_name in predicates:
        if pred_name in compiled.predicate_functions:
            regimes[pred_name] = bool(compiled.predicate_functions[pred_name](deepcopy(flat_d)))
    return flat_d, regimes


def fuzz_verify_module(
    module: ExecutableStateModule,
    compiled: CompiledKernel | None = None,
    n_random_samples: int = 32,
    seed: int = 42,
) -> FuzzReport:
    if compiled is None:
        compiled = compile_kernel_module(module.kernel_source)

    rng = random.Random(seed)
    test_thetas: list[dict[str, Any]] = [deepcopy(module.initial_theta)]

    for mode in ("min", "max", "mid"):
        sample = {k: _sample_param(spec, rng, mode) for k, spec in module.params_schema.items()}
        test_thetas.append(sample)

    # Coordinate extreme sweeps so single-parameter predicates flip easily
    for k, spec in module.params_schema.items():
        for mode in ("min", "max"):
            variant = deepcopy(module.initial_theta)
            variant[k] = _sample_param(spec, rng, mode)
            test_thetas.append(variant)

    for _ in range(n_random_samples):
        test_thetas.append({k: _sample_param(spec, rng, "rand") for k, spec in module.params_schema.items()})

    pred_names = module.predicates or sorted(compiled.predicate_functions.keys())
    coverage: dict[str, dict[str, bool]] = {p: {"true": False, "false": False} for p in pred_names}
    exceptions: list[dict[str, Any]] = []
    non_finite: list[dict[str, Any]] = []

    for idx, th in enumerate(test_thetas):
        try:
            derived, regimes = _eval_module_once(compiled, th, pred_names)
        except Exception as exc:
            exceptions.append({"sample_idx": idx, "theta": th, "error": f"{type(exc).__name__}: {exc}"})
            continue
        bad_vals = _check_finite(derived)
        if bad_vals:
            non_finite.append({"sample_idx": idx, "theta": th, "values": bad_vals[:6]})
        for p in pred_names:
            if p in regimes:
                if regimes[p]:
                    coverage[p]["true"] = True
                else:
                    coverage[p]["false"] = True

    unflipped = [p for p, seen in coverage.items() if not (seen["true"] and seen["false"])]
    hints: list[str] = []
    if exceptions:
        hints.append(f"Detected {len(exceptions)} runtime exceptions; guard division/domain operations.")
    if non_finite:
        hints.append(f"Detected {len(non_finite)} non-finite numeric outputs; clamp or constrain inputs.")
    if unflipped:
        hints.append(f"Predicates never flipped both states across samples: {unflipped}.")

    passed = (len(exceptions) == 0) and (len(non_finite) == 0) and (len(unflipped) == 0)
    return FuzzReport(
        passed=passed,
        samples_tested=len(test_thetas),
        exceptions=exceptions,
        non_finite_values=non_finite,
        predicate_coverage=coverage,
        unflipped_predicates=unflipped,
        feedback_hints=hints,
    )
