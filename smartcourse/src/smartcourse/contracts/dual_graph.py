"""Dual-graph semantic diff (Delta-D / Delta-R), dependency-closure cache, and counterexample search."""
from __future__ import annotations

import json
import math
import time
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from typing import Any

from smartcourse.contracts.ast_sandbox import CompiledKernel, compile_kernel_module
from smartcourse.schemas.models import ExecutableStateModule


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _flatten_dict(obj: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in obj.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            out.update(_flatten_dict(v, key))
        else:
            out[key] = v
    return out


def _values_differ(a: Any, b: Any, eps: float = 1e-6) -> bool:
    if _is_number(a) and _is_number(b):
        return abs(float(a) - float(b)) > eps
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return any(_values_differ(x, y, eps) for x, y in zip(a, b))
    return a != b


def _stable_key(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


@dataclass
class TurnDiffResult:
    theta_before: dict[str, Any]
    theta_after: dict[str, Any]
    delta_theta: dict[str, Any]
    derived_d: dict[str, Any]
    regimes_r: dict[str, bool]
    delta_d_keys: list[str]
    delta_r_keys: list[str]
    dirty_nodes: list[str]
    cached_nodes: list[str]
    cache_hit_ratio: float
    highlighted_elements: list[str]
    unchanged_elements: list[str]
    compute_ms: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CounterexampleResult:
    found: bool
    target_predicate: str | None
    flipped_predicates: list[str]
    theta_base: dict[str, Any]
    theta_counterexample: dict[str, Any]
    delta_theta: dict[str, Any]
    normalized_l1_cost: float
    search_ms: float
    candidates_evaluated: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DualGraphKernel:
    """Executes ExecutableStateModule with node-level dependency-closure caching."""

    def __init__(self, module: ExecutableStateModule, default_eps: float = 1e-6) -> None:
        self.module = module
        self.default_eps = default_eps
        self.compiled: CompiledKernel = compile_kernel_module(module.kernel_source)
        self.pred_names: list[str] = module.predicates or sorted(self.compiled.predicate_functions.keys())

        # Node cache: node_name -> (input_signature, output_value)
        self._node_cache: dict[str, tuple[str, Any]] = {}
        self.current_theta: dict[str, Any] = deepcopy(module.initial_theta)
        self.current_d: dict[str, Any] = {}
        self.current_r: dict[str, bool] = {}

        # Build transitive dependency map for node functions
        self._node_names: list[str] = [
            fn[len("node_"):]
            for fn in self.compiled.topo_order
            if fn.startswith("node_")
        ]
        self._transitive_param_deps: dict[str, set[str]] = self._build_transitive_param_deps()
        self._reverse_node_deps: dict[str, set[str]] = self._build_reverse_node_deps()

        # Element -> set of D/R keys this visual element depends on
        self._element_deps: dict[str, set[str]] = {}
        for slot_key, target_key in module.bindings.items():
            # Allow slot format "element_id:prop" or bare slot key
            el_id = slot_key.split(":", 1)[0]
            self._element_deps.setdefault(el_id, set()).add(target_key)

    def _build_transitive_param_deps(self) -> dict[str, set[str]]:
        memo: dict[str, set[str]] = {}
        for fn in self.compiled.topo_order:
            keys = set(self.compiled.param_deps.get(fn, set()))
            for cal in self.compiled.function_deps.get(fn, []):
                keys.update(memo.get(cal, set()))
            memo[fn] = keys
        return {fn[len("node_"):]: memo[fn] for fn in self.compiled.topo_order if fn.startswith("node_")}

    def _build_reverse_node_deps(self) -> dict[str, set[str]]:
        rev: dict[str, set[str]] = {n: set() for n in self._node_names}
        for fn in self.compiled.topo_order:
            if not fn.startswith("node_"):
                continue
            dst = fn[len("node_"):]
            for cal in self.compiled.function_deps.get(fn, []):
                if cal.startswith("node_"):
                    rev.setdefault(cal[len("node_"):], set()).add(dst)
        return rev

    def _evaluate_raw(
        self,
        theta: dict[str, Any],
        use_cache: bool = True,
    ) -> tuple[dict[str, Any], dict[str, bool], list[str], list[str]]:
        dirty_nodes: list[str] = []
        cached_nodes: list[str] = []
        derived: dict[str, Any] = {}

        if self._node_names:
            invalidated: set[str] = set()
            for node_name in self._node_names:
                dep_keys = self._transitive_param_deps.get(node_name, set())
                sig_payload = (
                    {k: theta.get(k) for k in sorted(dep_keys)}
                    if dep_keys
                    else theta
                )
                # Include upstream node outputs to preserve DAG purity
                fn_name = f"node_{node_name}"
                upstream_keys = [
                    c[len("node_"):]
                    for c in self.compiled.function_deps.get(fn_name, [])
                    if c.startswith("node_")
                ]
                upstream_sig = {u: derived.get(u) for u in upstream_keys if u in derived}
                sig = _stable_key({"p": sig_payload, "u": upstream_sig})

                can_reuse = (
                    use_cache
                    and (node_name not in invalidated)
                    and (node_name in self._node_cache)
                    and (self._node_cache[node_name][0] == sig)
                )
                if can_reuse:
                    val = deepcopy(self._node_cache[node_name][1])
                    cached_nodes.append(node_name)
                else:
                    fn = self.compiled.node_functions[node_name]
                    val = fn(deepcopy(theta), deepcopy(derived))
                    if use_cache:
                        self._node_cache[node_name] = (sig, deepcopy(val))
                    dirty_nodes.append(node_name)
                    # Propagate dirty closure downstream
                    invalidated.update(self._reverse_node_deps.get(node_name, set()))

                if isinstance(val, dict):
                    derived[node_name] = deepcopy(val)
                else:
                    derived[node_name] = val
        elif self.compiled.entry_function is not None:
            sig = _stable_key(theta)
            if use_cache and "compute" in self._node_cache and self._node_cache["compute"][0] == sig:
                derived = deepcopy(self._node_cache["compute"][1])
                cached_nodes.append("compute")
            else:
                res = self.compiled.entry_function(deepcopy(theta))
                derived = deepcopy(res) if isinstance(res, dict) else {"value": res}
                if use_cache:
                    self._node_cache["compute"] = (sig, deepcopy(derived))
                dirty_nodes.append("compute")

        flat_d = _flatten_dict(derived)
        regimes: dict[str, bool] = {}
        for pname in self.pred_names:
            pfn = self.compiled.predicate_functions.get(pname)
            if pfn is not None:
                regimes[pname] = bool(pfn(deepcopy(flat_d)))

        return flat_d, regimes, dirty_nodes, cached_nodes

    def register_element_bindings(self, element_deps: dict[str, list[str]]) -> None:
        self._element_deps = {k: set(v) for k, v in element_deps.items()}

    def initialize(self) -> TurnDiffResult:
        t0 = time.perf_counter()
        self._node_cache.clear()
        flat_d, regimes, dirty_nodes, cached_nodes = self._evaluate_raw(self.current_theta, use_cache=True)
        self.current_d = deepcopy(flat_d)
        self.current_r = deepcopy(regimes)
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        all_els = sorted(self._element_deps.keys())
        return TurnDiffResult(
            theta_before=deepcopy(self.current_theta),
            theta_after=deepcopy(self.current_theta),
            delta_theta={},
            derived_d=deepcopy(flat_d),
            regimes_r=deepcopy(regimes),
            delta_d_keys=sorted(flat_d.keys()),
            delta_r_keys=sorted(regimes.keys()),
            dirty_nodes=dirty_nodes,
            cached_nodes=cached_nodes,
            cache_hit_ratio=0.0,
            highlighted_elements=all_els,
            unchanged_elements=[],
            compute_ms=dt_ms,
        )

    def apply_patch(
        self,
        delta_theta: dict[str, Any],
        eps_map: dict[str, float] | None = None,
    ) -> TurnDiffResult:
        if not self.current_d:
            self.initialize()

        t0 = time.perf_counter()
        theta_before = deepcopy(self.current_theta)
        theta_after = deepcopy(self.current_theta)
        real_delta: dict[str, Any] = {}
        for k, v in delta_theta.items():
            if _values_differ(theta_before.get(k), v, self.default_eps):
                real_delta[k] = deepcopy(v)
            theta_after[k] = deepcopy(v)

        flat_d, regimes, dirty_nodes, cached_nodes = self._evaluate_raw(theta_after, use_cache=True)

        eps_lookup = eps_map or {}
        delta_d_keys = sorted(
            k
            for k in (set(self.current_d.keys()) | set(flat_d.keys()))
            if _values_differ(
                self.current_d.get(k),
                flat_d.get(k),
                eps_lookup.get(k, self.default_eps),
            )
        )
        delta_r_keys = sorted(
            p
            for p in (set(self.current_r.keys()) | set(regimes.keys()))
            if self.current_r.get(p) != regimes.get(p)
        )

        changed_all = set(delta_d_keys) | set(delta_r_keys) | set(real_delta.keys())
        highlighted: list[str] = []
        unchanged: list[str] = []
        for el_id in sorted(self._element_deps.keys()):
            deps = self._element_deps[el_id]
            if any(
                (dep in changed_all) or any(ck.startswith(dep + ".") for ck in changed_all)
                for dep in deps
            ):
                highlighted.append(el_id)
            else:
                unchanged.append(el_id)

        tot_nodes = len(dirty_nodes) + len(cached_nodes)
        cache_hit = round(len(cached_nodes) / float(tot_nodes), 4) if tot_nodes else 0.0

        self.current_theta = theta_after
        self.current_d = deepcopy(flat_d)
        self.current_r = deepcopy(regimes)
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        return TurnDiffResult(
            theta_before=theta_before,
            theta_after=deepcopy(theta_after),
            delta_theta=real_delta,
            derived_d=deepcopy(flat_d),
            regimes_r=deepcopy(regimes),
            delta_d_keys=delta_d_keys,
            delta_r_keys=delta_r_keys,
            dirty_nodes=dirty_nodes,
            cached_nodes=cached_nodes,
            cache_hit_ratio=cache_hit,
            highlighted_elements=highlighted,
            unchanged_elements=unchanged,
            compute_ms=dt_ms,
        )

    def evaluate_pure(self, theta: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bool]]:
        flat_d, regimes, _, _ = self._evaluate_raw(theta, use_cache=False)
        return flat_d, regimes

    def _param_span(self, key: str) -> float:
        spec = self.module.params_schema.get(key, {})
        lo = float(spec.get("min", 0.0))
        hi = float(spec.get("max", 1.0))
        return max(hi - lo, 1e-6)

    def _normalized_l1(self, base: dict[str, Any], cand: dict[str, Any]) -> float:
        cost = 0.0
        for k in set(base.keys()) | set(cand.keys()):
            a, b = base.get(k), cand.get(k)
            if _is_number(a) and _is_number(b):
                cost += abs(float(b) - float(a)) / self._param_span(k)
            elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
                span = self._param_span(k)
                cost += sum(abs(float(y) - float(x)) / span for x, y in zip(a, b))
            elif a != b:
                cost += 1.0
        return round(cost, 6)

    def search_minimal_counterexample(
        self,
        theta_base: dict[str, Any] | None = None,
        target_predicate: str | None = None,
        max_steps_per_param: int = 24,
    ) -> CounterexampleResult:
        """Find minimal L1 perturbation ΔTheta that flips Phi(f(Theta ⊕ ΔTheta))."""
        t0 = time.perf_counter()
        base = deepcopy(theta_base if theta_base is not None else self.current_theta)
        _, base_r = self.evaluate_pure(base)
        evaluated = 1

        def is_flipped(reg: dict[str, bool]) -> list[str]:
            if target_predicate is not None:
                return [target_predicate] if reg.get(target_predicate) != base_r.get(target_predicate) else []
            return sorted(p for p in self.pred_names if reg.get(p) != base_r.get(p))

        best_cost = math.inf
        best_theta: dict[str, Any] | None = None
        best_flips: list[str] = []

        def consider(cand: dict[str, Any]) -> bool:
            nonlocal best_cost, best_theta, best_flips, evaluated
            evaluated += 1
            _, reg = self.evaluate_pure(cand)
            flips = is_flipped(reg)
            if not flips:
                return False
            cost = self._normalized_l1(base, cand)
            if cost < best_cost:
                best_cost = cost
                best_theta = deepcopy(cand)
                best_flips = flips
            return True

        # 1D single-coordinate scan with binary refinement for continuous params
        for key, spec in self.module.params_schema.items():
            if not spec.get("counterfactual_mutable", True):
                continue
            ptype = spec.get("type", "float")
            if ptype == "float":
                lo = float(spec.get("min", 0.0))
                hi = float(spec.get("max", 1.0))
                step = float(spec.get("step", (hi - lo) / float(max_steps_per_param)))
                cur = float(base.get(key, (lo + hi) / 2.0))
                for direction in (-1.0, 1.0):
                    val = cur
                    prev_val = cur
                    for _ in range(max_steps_per_param):
                        val = round(min(hi, max(lo, val + direction * step)), 6)
                        if val == prev_val:
                            break
                        cand = deepcopy(base)
                        cand[key] = val
                        if consider(cand):
                            # Binary refine between prev_val and val
                            a_v, b_v = prev_val, val
                            for _ in range(6):
                                mid = round((a_v + b_v) / 2.0, 4)
                                cm = deepcopy(base)
                                cm[key] = mid
                                if consider(cm):
                                    b_v = mid
                                else:
                                    a_v = mid
                            break
                        prev_val = val
            elif ptype == "list_float":
                lo = float(spec.get("min", -1.0))
                hi = float(spec.get("max", 1.0))
                step = float(spec.get("step", (hi - lo) / 16.0))
                vec = list(base.get(key, []))
                for idx in range(len(vec)):
                    cur = float(vec[idx])
                    for direction in (-1.0, 1.0):
                        val = cur
                        prev_val = cur
                        for _ in range(max_steps_per_param):
                            val = round(min(hi, max(lo, val + direction * step)), 6)
                            if val == prev_val:
                                break
                            cand = deepcopy(base)
                            new_vec = list(vec)
                            new_vec[idx] = val
                            cand[key] = new_vec
                            if consider(cand):
                                break
                            prev_val = val
            elif ptype == "int":
                lo = int(spec.get("min", 0))
                hi = int(spec.get("max", 10))
                cur = int(base.get(key, lo))
                for v in range(lo, hi + 1):
                    if v == cur:
                        continue
                    cand = deepcopy(base)
                    cand[key] = v
                    consider(cand)
            elif ptype == "bool":
                cand = deepcopy(base)
                cand[key] = not bool(base.get(key, False))
                consider(cand)
            elif ptype == "enum":
                for ch in spec.get("choices", []):
                    if ch == base.get(key):
                        continue
                    cand = deepcopy(base)
                    cand[key] = ch
                    consider(cand)

        ms = round((time.perf_counter() - t0) * 1000.0, 3)
        if best_theta is None:
            return CounterexampleResult(
                found=False,
                target_predicate=target_predicate,
                flipped_predicates=[],
                theta_base=base,
                theta_counterexample=base,
                delta_theta={},
                normalized_l1_cost=0.0,
                search_ms=ms,
                candidates_evaluated=evaluated,
            )
        delta = {k: best_theta[k] for k in best_theta if _values_differ(base.get(k), best_theta[k], self.default_eps)}
        return CounterexampleResult(
            found=True,
            target_predicate=target_predicate,
            flipped_predicates=best_flips,
            theta_base=base,
            theta_counterexample=best_theta,
            delta_theta=delta,
            normalized_l1_cost=best_cost,
            search_ms=ms,
            candidates_evaluated=evaluated,
        )
