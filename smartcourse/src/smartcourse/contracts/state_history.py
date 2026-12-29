"""Multi-turn state history tree, contextual reference resolution, and false-premise detection (Phase 3 / F01)."""
from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from smartcourse.contracts.dual_graph import DualGraphKernel, TurnDiffResult


@dataclass
class StateNode:
    node_id: str
    turn_idx: int
    parent_id: str | None
    slide_num: int
    question: str
    question_source: str  # "auto_generated" | "user_input" | "lecture_main"
    theta: dict[str, Any]
    derived_d: dict[str, Any]
    regimes_r: dict[str, bool]
    delta_theta: dict[str, Any] = field(default_factory=dict)
    delta_d_keys: list[str] = field(default_factory=list)
    delta_r_keys: list[str] = field(default_factory=list)
    operation: str = "init"  # init | modify | undo | checkout | branch | compare | resume
    created_at_utc: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContextualResolution:
    operation: str  # modify | undo | checkout | branch | compare | resume | noop
    patch: dict[str, Any] = field(default_factory=dict)
    target_node_id: str | None = None
    compare_pair: tuple[str, str] | None = None
    explanation: str = ""
    false_premise_detected: bool = False
    false_premise_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SessionStateTree:
    """Persistent branching history tree supporting modify, undo, checkout, branch, compare, and lecture resume."""

    def __init__(self, kernel: DualGraphKernel, initial_slide_num: int = 1) -> None:
        self.kernel = kernel
        self.nodes: dict[str, StateNode] = {}
        self.order: list[str] = []
        self.active_node_id: str = ""
        self.last_modified_param: str | None = None
        self.last_modified_index: int | None = None
        self.lecture_cursor: dict[str, Any] = {"slide_num": initial_slide_num, "step_idx": 0}
        self._init_root(initial_slide_num)

    def _init_root(self, slide_num: int) -> None:
        d0 = self.kernel.initialize()
        root = StateNode(
            node_id="n0",
            turn_idx=0,
            parent_id=None,
            slide_num=slide_num,
            question="初始状态",
            question_source="lecture_main",
            theta=deepcopy(d0.theta_after),
            derived_d=deepcopy(d0.derived_d),
            regimes_r=deepcopy(d0.regimes_r),
            operation="init",
        )
        self.nodes[root.node_id] = root
        self.order.append(root.node_id)
        self.active_node_id = root.node_id

    @property
    def current(self) -> StateNode:
        return self.nodes[self.active_node_id]

    def _next_id(self) -> tuple[str, int]:
        idx = len(self.order)
        return f"n{idx}", idx

    def _sync_kernel_to_theta(self, target_theta: dict[str, Any]) -> TurnDiffResult:
        # Reset kernel to exact target_theta cleanly via full patch
        return self.kernel.apply_patch(deepcopy(target_theta))

    def save_lecture_cursor(self, slide_num: int, step_idx: int = 0) -> None:
        self.lecture_cursor = {"slide_num": int(slide_num), "step_idx": int(step_idx)}

    def apply_cached_result(
        self,
        patch: dict[str, Any],
        cached_result: dict[str, Any],
        *,
        slide_num: int,
        question: str,
        question_source: str = "user_input",
    ) -> tuple[StateNode, TurnDiffResult]:
        """Advance state tree & kernel state directly from a verified Layer 2 math cache hit without recomputing."""
        parent = self.current
        theta_before = deepcopy(parent.theta)
        theta_after = deepcopy(parent.theta)
        for k, v in patch.items():
            theta_after[k] = deepcopy(v)
        derived_d = deepcopy(cached_result["derived_d"])
        regimes_r = deepcopy(cached_result["regimes_r"])
        delta_d_keys = list(cached_result.get("delta_d_keys") or [])
        delta_r_keys = list(cached_result.get("delta_r_keys") or [])
        dirty_nodes = list(cached_result.get("dirty_nodes") or [])

        # Sync kernel internal snapshot directly without re-running Python compute functions
        self.kernel.current_theta = deepcopy(theta_after)
        self.kernel.current_d = deepcopy(derived_d)
        self.kernel.current_r = deepcopy(regimes_r)

        diff = TurnDiffResult(
            theta_before=theta_before,
            theta_after=deepcopy(theta_after),
            delta_theta=deepcopy(patch),
            derived_d=deepcopy(derived_d),
            regimes_r=deepcopy(regimes_r),
            delta_d_keys=delta_d_keys,
            delta_r_keys=delta_r_keys,
            dirty_nodes=dirty_nodes,
            cached_nodes=list(cached_result.get("cached_nodes") or []),
            highlighted_elements=list(cached_result.get("highlighted_elements") or []),
            unchanged_elements=list(cached_result.get("unchanged_elements") or []),
            compute_ms=0.0,
            cache_hit_ratio=1.0,
        )
        nid, tidx = self._next_id()
        node = StateNode(
            node_id=nid,
            turn_idx=tidx,
            parent_id=parent.node_id,
            slide_num=slide_num,
            question=question,
            question_source=question_source,
            theta=deepcopy(theta_after),
            derived_d=deepcopy(derived_d),
            regimes_r=deepcopy(regimes_r),
            delta_theta=deepcopy(patch),
            delta_d_keys=delta_d_keys,
            delta_r_keys=delta_r_keys,
            operation="modify",
        )
        self.nodes[nid] = node
        self.order.append(nid)
        self.active_node_id = nid
        self._track_last_param(theta_before, theta_after, patch)
        return node, diff

    def apply_modification(
        self,
        patch: dict[str, Any],
        *,
        slide_num: int,
        question: str,
        question_source: str = "user_input",
        operation: str = "modify",
    ) -> tuple[StateNode, TurnDiffResult]:
        base = self.current
        self._sync_kernel_to_theta(base.theta)
        diff = self.kernel.apply_patch(patch)
        nid, tidx = self._next_id()
        node = StateNode(
            node_id=nid,
            turn_idx=tidx,
            parent_id=base.node_id,
            slide_num=slide_num,
            question=question,
            question_source=question_source,
            theta=deepcopy(diff.theta_after),
            derived_d=deepcopy(diff.derived_d),
            regimes_r=deepcopy(diff.regimes_r),
            delta_theta=deepcopy(patch),
            delta_d_keys=list(diff.delta_d_keys),
            delta_r_keys=list(diff.delta_r_keys),
            operation=operation,
        )
        self.nodes[nid] = node
        self.order.append(nid)
        self.active_node_id = nid
        self._track_last_param(base.theta, diff.theta_after, patch)
        return node, diff

    def _track_last_param(self, before: dict[str, Any], after: dict[str, Any], patch: dict[str, Any]) -> None:
        for k, v in patch.items():
            self.last_modified_param = k
            if isinstance(v, list) and isinstance(before.get(k), list):
                b_list = before[k]
                for i, (bv, av) in enumerate(zip(b_list, v)):
                    if bv != av:
                        self.last_modified_index = i
                        break
            else:
                self.last_modified_index = None

    def undo(self, *, slide_num: int, question: str = "撤销上一步修改", question_source: str = "user_input") -> tuple[StateNode, TurnDiffResult]:
        cur = self.current
        parent_id = cur.parent_id or cur.node_id
        return self.checkout(parent_id, slide_num=slide_num, question=question, question_source=question_source, operation="undo")

    def checkout(
        self,
        node_id_or_turn: str | int,
        *,
        slide_num: int,
        question: str = "恢复历史状态",
        question_source: str = "user_input",
        operation: str = "checkout",
    ) -> tuple[StateNode, TurnDiffResult]:
        if isinstance(node_id_or_turn, int):
            target_id = f"n{max(0, min(len(self.order) - 1, node_id_or_turn))}"
        else:
            target_id = node_id_or_turn if node_id_or_turn in self.nodes else self.order[0]
        target = self.nodes[target_id]
        prev = self.current
        self._sync_kernel_to_theta(prev.theta)
        diff = self.kernel.apply_patch(deepcopy(target.theta))
        nid, tidx = self._next_id()
        node = StateNode(
            node_id=nid,
            turn_idx=tidx,
            parent_id=target.node_id,
            slide_num=slide_num,
            question=question,
            question_source=question_source,
            theta=deepcopy(target.theta),
            derived_d=deepcopy(diff.derived_d),
            regimes_r=deepcopy(diff.regimes_r),
            delta_theta=deepcopy(diff.delta_theta),
            delta_d_keys=list(diff.delta_d_keys),
            delta_r_keys=list(diff.delta_r_keys),
            operation=operation,
        )
        self.nodes[nid] = node
        self.order.append(nid)
        self.active_node_id = nid
        return node, diff

    def branch_from(
        self,
        base_node_id: str | int,
        patch: dict[str, Any],
        *,
        slide_num: int,
        question: str,
        question_source: str = "user_input",
    ) -> tuple[StateNode, TurnDiffResult]:
        if isinstance(base_node_id, int):
            tid = f"n{max(0, min(len(self.order) - 1, base_node_id))}"
        else:
            tid = base_node_id if base_node_id in self.nodes else self.active_node_id
        self.active_node_id = tid
        return self.apply_modification(
            patch,
            slide_num=slide_num,
            question=question,
            question_source=question_source,
            operation="branch",
        )

    def compare_states(self, id_a: str | int, id_b: str | int) -> dict[str, Any]:
        na = self.nodes[f"n{id_a}" if isinstance(id_a, int) else id_a]
        nb = self.nodes[f"n{id_b}" if isinstance(id_b, int) else id_b]
        theta_diffs = {k: {"before": na.theta.get(k), "after": nb.theta.get(k)} for k in set(na.theta) | set(nb.theta) if na.theta.get(k) != nb.theta.get(k)}
        d_diffs = {k: {"before": na.derived_d.get(k), "after": nb.derived_d.get(k)} for k in set(na.derived_d) | set(nb.derived_d) if na.derived_d.get(k) != nb.derived_d.get(k)}
        r_diffs = {k: {"before": na.regimes_r.get(k), "after": nb.regimes_r.get(k)} for k in set(na.regimes_r) | set(nb.regimes_r) if na.regimes_r.get(k) != nb.regimes_r.get(k)}
        return {
            "node_a": na.node_id,
            "node_b": nb.node_id,
            "theta_diffs": theta_diffs,
            "derived_d_diffs": d_diffs,
            "regime_diffs": r_diffs,
        }

    def return_to_lecture_cursor(self) -> dict[str, Any]:
        return deepcopy(self.lecture_cursor)

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_node_id": self.active_node_id,
            "last_modified_param": self.last_modified_param,
            "last_modified_index": self.last_modified_index,
            "lecture_cursor": self.lecture_cursor,
            "nodes": [self.nodes[nid].to_dict() for nid in self.order],
        }


def detect_false_premise(question: str, derived_d: dict[str, Any], regimes_r: dict[str, bool], domain: str) -> tuple[bool, str]:
    """Deterministically verify whether the student's question contains a mathematically false premise."""
    q = str(question or "")
    # 1. 0/1 Knapsack classic false premise: asking why greedy is worse when greedy == DP!
    if "贪心" in q and any(k in q for k in ("更差", "比动态规划差", "比DP差", "低于动态规划", "较差", "不如", "失败", "错", "非最优", "未达最优", "没拿到最优")):
        dp_v = derived_d.get("dp_opt.dp_value") or derived_d.get("dp_value")
        gr_v = derived_d.get("greedy.greedy_value") or derived_d.get("greedy_value")
        if dp_v is not None and gr_v is not None and abs(float(dp_v) - float(gr_v)) < 1e-6:
            return True, f"当前参数下贪心总价值（{gr_v:g}）与动态规划最优总价值（{dp_v:g}）相等，贪心在此例中并未表现更差。"
    # 2. Neuron activation false premise: assuming higher input/weight ALWAYS increases output or always activates
    if any(k in q for k in ("一定激活", "肯定激活", "必然输出1", "输出一定为1")):
        y_b = derived_d.get("activate_b.y")
        y_a = derived_d.get("activate_a.y")
        if y_b == 0 or y_a == 0:
            return True, f"当前计算显示仍有样本未达到阈值（A输出={y_a}, B输出={y_b}），提高输入或权重并不必然导致全部样本激活。"
    # 3. Gradient descent false premise: assuming higher learning rate always descends faster
    if any(k in q for k in ("越快", "更快下降")) and ("学习率" in q or "步长" in q):
        if regimes_r.get("stable_decay") is False:
            cf = derived_d.get("stability.contraction")
            return True, f"当前收缩因子 |1-2η|={cf} 大于 1，增大步长会导致迭代发散，无法更快下降。"
    # 4. Linear algebra invertibility false premise
    if any(k in q for k in ("可逆", "面积不变")) and regimes_r.get("a_invertible") is False:
        det_v = derived_d.get("det_a.det")
        return True, f"当前矩阵行列式为 {det_v}，矩阵奇异不可逆，二维图形已退化压扁。"
    return False, ""


def resolve_contextual_reference(question: str, state_tree: SessionStateTree) -> ContextualResolution:
    """Resolve multi-turn Chinese contextual references ('刚才', '那个', '改成负数', '恢复第二次修改之前', '撤销', '对比')."""
    q = str(question or "").strip()
    cur = state_tree.current
    schema = state_tree.kernel.module.params_schema
    fp_det, fp_reason = detect_false_premise(q, cur.derived_d, cur.regimes_r, state_tree.kernel.module.domain)

    # 1. Resume main lecture
    if any(k in q for k in ("回到主线", "继续讲原课件", "返回原课件", "回到刚才那一页")):
        return ContextualResolution(
            operation="resume",
            explanation=f"返回原课件第 {state_tree.lecture_cursor['slide_num']} 页继续主线讲解",
            false_premise_detected=fp_det,
            false_premise_reason=fp_reason,
        )

    # 2. Compare two historical turns
    m_cmp = re.search(r"(?:对比|比较).*?第\s*([0-9一二三四五])\s*[轮次].*?第\s*([0-9一二三四五])\s*[轮次]", q)
    if m_cmp:
        zh = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5}
        ia = int(m_cmp.group(1)) if m_cmp.group(1).isdigit() else zh[m_cmp.group(1)]
        ib = int(m_cmp.group(2)) if m_cmp.group(2).isdigit() else zh[m_cmp.group(2)]
        na = f"n{max(0, min(len(state_tree.order) - 1, ia))}"
        nb = f"n{max(0, min(len(state_tree.order) - 1, ib))}"
        return ContextualResolution(
            operation="compare",
            compare_pair=(na, nb),
            explanation=f"对比历史节点 {na} 与 {nb}",
            false_premise_detected=fp_det,
            false_premise_reason=fp_reason,
        )

    # 3. Restore before k-th modification ("恢复刚才第二次修改之前" -> node k-1)
    m_before = re.search(r"(?:恢复|回到|退回).*?第\s*([0-9一二三四五])\s*[轮次]修改之前", q)
    if m_before:
        zh = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5}
        k = int(m_before.group(1)) if m_before.group(1).isdigit() else zh[m_before.group(1)]
        target_idx = max(0, min(len(state_tree.order) - 1, k - 1))
        return ContextualResolution(
            operation="checkout",
            target_node_id=f"n{target_idx}",
            explanation=f"恢复至第 {k} 次修改之前的状态节点 n{target_idx}",
            false_premise_detected=fp_det,
            false_premise_reason=fp_reason,
        )

    # 4. Restore initial state / undo last step
    if any(k in q for k in ("恢复原值", "恢复初始", "重置参数", "回到最初")):
        return ContextualResolution(operation="checkout", target_node_id="n0", explanation="恢复初始参数状态 n0")
    if any(k in q for k in ("撤销", "撤回", "退回上一步", "恢复刚才")):
        return ContextualResolution(
            operation="undo",
            target_node_id=cur.parent_id or "n0",
            explanation=f"撤销当前修改并返回父状态 {cur.parent_id or 'n0'}",
        )

    # 5. Implicit reference to last modified parameter ("那改成负数呢？", "再降低一点", "再增大一点", "翻倍", "减半")
    last_p = state_tree.last_modified_param
    if last_p and last_p in cur.theta:
        spec = schema.get(last_p, {})
        step = float(spec.get("step", 0.2))
        lo = float(spec.get("min", -10.0))
        hi = float(spec.get("max", 10.0))
        val = deepcopy(cur.theta[last_p])
        idx = state_tree.last_modified_index

        def _get_scalar() -> float | None:
            if isinstance(val, list):
                if idx is not None and 0 <= idx < len(val):
                    return float(val[idx])
                return float(val[0]) if val else None
            if isinstance(val, (int, float)):
                return float(val)
            return None

        def _set_scalar(nv: float) -> dict[str, Any]:
            nv_c = round(max(lo, min(hi, nv)), 3)
            if isinstance(val, list):
                target_i = idx if (idx is not None and 0 <= idx < len(val)) else 0
                out_l = list(val)
                if 0 <= target_i < len(out_l):
                    out_l[target_i] = nv_c
                return {last_p: out_l}
            return {last_p: int(round(nv_c)) if spec.get("type") == "int" else nv_c}

        sc = _get_scalar()
        if sc is None:
            return ContextualResolution(operation="noop", false_premise_detected=fp_det, false_premise_reason=fp_reason)
        if any(k in q for k in ("改成负数", "变成负数", "设为负数", "取负")):
            new_v = -abs(sc) if abs(sc) > 1e-4 else -abs(step)
            return ContextualResolution(operation="modify", patch=_set_scalar(new_v), explanation=f"将上次修改的参数 {last_p} 设为负值 {new_v}")
        if any(k in q for k in ("再降低", "再减小", "再降一点", "再调低")):
            new_v = sc - max(step, 0.2)
            return ContextualResolution(operation="modify", patch=_set_scalar(new_v), explanation=f"继续降低参数 {last_p} 至 {new_v}")
        if any(k in q for k in ("再增大", "再提高", "再调高", "再加一点")):
            new_v = sc + max(step, 0.2)
            return ContextualResolution(operation="modify", patch=_set_scalar(new_v), explanation=f"继续提高参数 {last_p} 至 {new_v}")
        if any(k in q for k in ("减半", "降一半", "降低一半")):
            new_v = sc * 0.5
            return ContextualResolution(operation="modify", patch=_set_scalar(new_v), explanation=f"将参数 {last_p} 减半至 {new_v}")
        if any(k in q for k in ("翻倍", "加倍")):
            new_v = sc * 2.0
            return ContextualResolution(operation="modify", patch=_set_scalar(new_v), explanation=f"将参数 {last_p} 翻倍至 {new_v}")

    return ContextualResolution(
        operation="noop",
        false_premise_detected=fp_det,
        false_premise_reason=fp_reason,
    )


_BASE_SCALAR_ALIASES: dict[str, str] = {
    "theta": r"(?:阈值|theta|θ)",
    "lr": r"(?:学习率|步长|eta|η|lr)",
    "prior": r"(?:先验概率|先验|prior)",
    "sensitivity": r"(?:灵敏度|敏感度|sensitivity)",
    "specificity": r"(?:特异度|特异性|specificity)",
    "capacity": r"(?:背包容量|容量|capacity|W)",
}


def _build_param_alias_regex(k: str, spec: dict[str, Any], params_schema: dict[str, Any]) -> str:
    """Build a general domain-agnostic regex matching literal key, schema-declared aliases, and indexed role phrases.

    For example, for ANY indexed key ``<base>_2`` / ``<base>2`` / ``<base>_b`` (such as ``z_2``, ``y_B``, ``v_2``),
    automatically matches natural-language role expressions like ``末位置z坐标``, ``终点z``, ``末点z``, ``第二个z``
    without hardcoding any specific course or variable name.
    """
    parts: list[str] = []
    if k in _BASE_SCALAR_ALIASES:
        parts.append(_BASE_SCALAR_ALIASES[k])
    parts.append(rf"(?<![Δ△A-Za-z0-9_]){re.escape(k)}(?![A-Za-z0-9_])")
    # Support delta_<var> keys generically (e.g. delta_t -> Δt, △t, 时间间隔; delta_tau -> Δtau)
    if k.startswith("delta_") and len(k) > 6:
        sub_v = k[6:]
        parts.append(rf"[Δ△]\s*{re.escape(sub_v)}(?![A-Za-z0-9_])")
        if sub_v in ("t", "tau"):
            parts.append(r"(?:时间间隔|时间差|间隔)")
    # Support underscore-dropped form (e.g. z_2 -> z2)
    if "_" in k:
        compact = k.replace("_", "")
        if compact and compact != k:
            parts.append(rf"(?<![A-Za-z0-9_]){re.escape(compact)}(?![A-Za-z0-9_])")
    # Include semantic aliases attached by course_compiler (e.g. from vector role & axis metadata)
    for al in (spec.get("aliases") or []):
        al_s = str(al).strip()
        if al_s:
            if re.fullmatch(r"[A-Za-z0-9_]+", al_s):
                parts.append(rf"(?<![Δ△A-Za-z0-9_]){re.escape(al_s)}(?![A-Za-z0-9_])")
            else:
                parts.append(re.escape(al_s))

    # Infer general matrix entry position aliases for ANY 2x2 matrix key (<mat>00, <mat>01, <mat>10, <mat>11)
    m_mat = re.fullmatch(r"([A-Za-z])([01])([01])", k)
    if m_mat:
        mat_ch, r_i, c_i = m_mat.group(1).upper(), m_mat.group(2), m_mat.group(3)
        pos_map = {
            ("0", "0"): r"(?:左上角元素|左上角|第[1一]行第[1一]列)",
            ("0", "1"): r"(?:右上角元素|右上角|第[1一]行第[2二]列)",
            ("1", "0"): r"(?:左下角元素|左下角|第[2二]行第[1一]列)",
            ("1", "1"): r"(?:右下角元素|右下角|第[2二]行第[2二]列)",
        }
        pos_pat = pos_map[(r_i, c_i)]
        same_cell_keys = [ok for ok in params_schema if re.fullmatch(rf"[A-Za-z]{r_i}{c_i}", ok)]
        parts.append(rf"(?:矩阵\s*{mat_ch}\s*的?\s*|(?<![A-Za-z0-9_]){mat_ch}\s*的\s*){pos_pat}")
        if len(same_cell_keys) == 1:
            parts.append(pos_pat)
        parts.append(rf"(?<![A-Za-z0-9_]){m_mat.group(1)}_{{{r_i}{c_i}}}(?![A-Za-z0-9_])")
        parts.append(rf"(?<![A-Za-z0-9_]){m_mat.group(1)}_{r_i}{c_i}(?![A-Za-z0-9_])")

    # Infer general role-indexed phrases from key structure (<base>_<idx> or <base><idx>)
    m_idx = re.fullmatch(r"([A-Za-z])_?([0-9]+|[AaBb])", k)
    if m_idx:
        base_ch = m_idx.group(1)
        idx_tok = m_idx.group(2).lower()
        base_esc = re.escape(base_ch)
        if idx_tok in ("1", "0", "a"):
            parts.append(
                rf"(?:初|初始|起|首|第[一1])(?:位置|位矢|点|状态|时刻|个)?\s*{base_esc}(?:\s*(?:坐标|分量|轴|方向|值))?"
            )
            parts.append(
                rf"{base_esc}\s*(?:坐标|分量)?(?:初|初始|起|首|第[一1])(?:位置|点|值)"
            )
        elif idx_tok in ("2", "b"):
            parts.append(
                rf"(?:末|终|结束|第[二2])(?:位置|位矢|点|状态|时刻|个)?\s*{base_esc}(?:\s*(?:坐标|分量|轴|方向|值))?"
            )
            parts.append(
                rf"{base_esc}\s*(?:坐标|分量)?(?:末|终|第[二2])(?:位置|点|值)"
            )
        elif idx_tok == "3":
            parts.append(rf"第[三3](?:位置|位矢|点|状态|时刻|个)?\s*{base_esc}(?:\s*(?:坐标|分量|轴|方向|值))?")
    else:
        # Unindexed axis/component key (e.g. a_x, v_y, x): allow optional Chinese suffix (坐标/分量/值)
        m_ax = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*)_([xyz])", k, flags=re.IGNORECASE)
        if m_ax:
            ax = re.escape(m_ax.group(2))
            same_ax_keys = [ok for ok in params_schema if ok.lower().endswith(f"_{ax.lower()}")]
            if len(same_ax_keys) == 1:
                parts.append(rf"{ax}\s*(?:坐标|分量|方向分量|轴分量)")
        elif re.fullmatch(r"[A-Za-z]", k):
            same_pref = [ok for ok in params_schema if ok != k and ok.lower().startswith(f"{k.lower()}_")]
            if not same_pref:
                parts.append(rf"(?<![Δ△A-Za-z0-9_]){re.escape(k)}\s*(?:坐标|分量|轴|值)")

    return "(?:" + "|".join(dict.fromkeys(parts)) + ")"


def question_contains_numeric_intervention_request(question: str) -> tuple[bool, list[float]]:
    """Detect whether ANY student question explicitly asks to modify/set a numeric parameter value (including hypotheticals)."""
    q = str(question or "").strip()
    if not q or q.startswith("讲解第"):
        return False, []
    verbs = (
        r"(?:降到|降至|降低到|降低至|减小到|减小至|减少到|减少至|下调到|下调至|"
        r"提高到|提高至|增大到|增大至|增加到|增加至|升到|升至|上调到|上调至|"
        r"调到|调至|调回|改为|改成|换成|改到|调整为|调整到|修改为|修改成|更新为|更新成|设为|变成|变为)"
    )
    nums: list[float] = []
    for m in re.finditer(
        rf"(?:把|将|若|如果|假设|当)[^，。？！]{{0,24}}?(?:从\s*-?\d+(?:\.\d+)?\s*)?{verbs}\s*(-?\d+(?:\.\d+)?)",
        q,
    ):
        try:
            nums.append(float(m.group(1)))
        except ValueError:
            pass
    if not nums:
        # Also catch bare "<param/phrase> 从 <x> 改为/降到/升至 <y>" without leading 把/若
        for m in re.finditer(
            rf"从\s*-?\d+(?:\.\d+)?\s*{verbs}\s*(-?\d+(?:\.\d+)?)",
            q,
        ):
            try:
                nums.append(float(m.group(1)))
            except ValueError:
                pass
    return bool(nums), nums


def extract_question_explicit_baselines(
    question: str,
    params_schema: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Extract explicit '从 <from_v> <change_verb> <to_v>' baseline->target clauses stated in the question."""
    q = str(question or "").strip()
    if not q or not params_schema:
        return []
    verbs = (
        r"(?:降到|降至|降低到|降低至|减小到|减小至|减少到|减少至|下调到|下调至|"
        r"提高到|提高至|增大到|增大至|增加到|增加至|升到|升至|上调到|上调至|"
        r"调到|调至|调回|改为|改成|换成|改到|调整为|调整到|修改为|修改成|更新为|更新成|设为|变成|变为)"
    )
    out: list[dict[str, Any]] = []
    for k, spec in params_schema.items():
        ptype = str(spec.get("type", "float"))
        if ptype not in ("float", "int"):
            continue
        pat_name = _build_param_alias_regex(k, spec, params_schema)
        for m in re.finditer(
            rf"{pat_name}[^0-9\-\n]{{0,14}}?从\s*(-?\d+(?:\.\d+)?)\s*{verbs}\s*(-?\d+(?:\.\d+)?)",
            q,
            flags=re.IGNORECASE,
        ):
            try:
                vf, vt = float(m.group(1)), float(m.group(2))
                out.append(
                    {
                        "param": k,
                        "from_val": int(round(vf)) if ptype == "int" else round(vf, 4),
                        "to_val": int(round(vt)) if ptype == "int" else round(vt, 4),
                    }
                )
            except ValueError:
                pass
    return out


def parse_composite_interventions(
    question: str,
    current_theta: dict[str, Any],
    params_schema: dict[str, Any],
) -> list[dict[str, Any]]:
    """Extract ALL distinct explicit parameter target configurations from a simple or composite question.

    Handles:
    - Vector targets (``w=[0.6,0.5,0.4] 与 [0.3,0.5,0.4]``, ``把第二个权重降到 0.2``, ``把 x3 从 0 改成 1``).
    - Absolute scalar targets (``把 a00 从 1.2 改成 -1.0`` -> ``-1.0``, NEVER relative ``-2.2``!).
    - Explicit relative deltas (``把 a00 减少 0.5`` without ``到/至/为/成`` -> ``cur - 0.5``).
    - Explicit question baselines that differ from inherited state (``把阈值从 1.0 降到 0.5`` when inherited
      ``theta=0.4`` -> evaluates BOTH explicit baseline ``theta=1.0`` AND target ``theta=0.5``!).
    """
    q = str(question or "").strip()
    if not q or not params_schema:
        return []

    found_per_param: dict[str, list[tuple[int, Any]]] = {}
    is_comparative_q = any(ck in q for ck in ("比较", "对比", "vs", "相比"))
    abs_verbs = (
        r"(?:降到|降至|降低到|降低至|减小到|减小至|减少到|减少至|下调到|下调至|"
        r"提高到|提高至|增大到|增大至|增加到|增加至|升到|升至|上调到|上调至|"
        r"调到|调至|调回|改为|改成|换成|改到|调整为|调整到|修改为|修改成|更新为|更新成|设为|变成|变为|恰好等于|等于|分别取|取|=|为)"
    )
    # Mask function-definition expressions like x(t)=10+8t-4t^2 so t)=10 is never misparsed as t=10
    q_sc = re.sub(
        r"[A-Za-z_]\s*\(\s*[A-Za-z_][A-Za-z0-9_,\s]*\)\s*=\s*[^，,。；;？?!]+",
        lambda m: " " * len(m.group(0)),
        q,
    )

    # 1. Vector assignments like w=[0.6,0.5,0.4], ordinal weight edits, and input element edits (x1/x2/x3 -> x_a/x_b)
    zh_idx = {"一": 1, "二": 2, "三": 3, "四": 4}
    for k, spec in params_schema.items():
        ptype = str(spec.get("type", "float"))
        if ptype in ("list_float", "list_int"):
            expected_len = int(spec.get("length", len(current_theta.get(k, [])) if isinstance(current_theta.get(k), list) else 0))
            if expected_len <= 0:
                continue
            matches_vec: list[tuple[int, Any]] = []
            # Explicit key=[...] (Unicode-safe ASCII identifier boundary!)
            for m in re.finditer(rf"(?<![A-Za-z0-9_]){re.escape(k)}\s*=\s*\[\s*([^\]]+)\]", q, flags=re.IGNORECASE):
                # Skip "当前 x_a=[1,1,0]" read-only state citation unless it's a comparative question
                prefix_ctx = q[max(0, m.start() - 10):m.start()]
                if any(st in prefix_ctx for st in ("当前", "初始", "原本", "目前")) and not is_comparative_q:
                    continue
                parts = [x.strip() for x in m.group(1).split(",") if x.strip()]
                if len(parts) == expected_len:
                    try:
                        vals = [int(float(x)) if ptype == "list_int" else round(float(x), 4) for x in parts]
                        matches_vec.append((m.start(), vals))
                    except ValueError:
                        pass
            # Implicit comparative second vector like "w=[0.6,0.5,0.4] 与 [0.3,0.5,0.4]"
            if matches_vec:
                seen_spans = {pos for pos, _ in matches_vec}
                for m in re.finditer(r"(?:与|和|对比|比较|变为|改为|改成|换成|vs\.?)\s*\[\s*([^\]]+)\]", q, flags=re.IGNORECASE):
                    if any(abs(m.start() - sp) < 4 for sp in seen_spans):
                        continue
                    parts = [x.strip() for x in m.group(1).split(",") if x.strip()]
                    if len(parts) == expected_len:
                        try:
                            vals = [int(float(x)) if ptype == "list_int" else round(float(x), 4) for x in parts]
                            matches_vec.append((m.start(), vals))
                        except ValueError:
                            pass
            # Chinese ordinal / x_i-associated edits on weight vector w ("第二个权重降到 0.2", "把 w2/ω2 从 0.5 改成 0.2", "把 x1 的权重从 0.6 降到 0.5")
            if k == "w" and isinstance(current_theta.get("w"), list):
                for m in re.finditer(
                    rf"(?:(?<![A-Za-z0-9_])[wω]([1-4])(?![A-Za-z0-9_])|第([一二三四1-4])个?权重|(?<![A-Za-z0-9_])x([1-4])(?![A-Za-z0-9_])\s*的?\s*(?:对应)?权重)[^0-9\-\n]{{0,12}}?(?:从\s*(-?\d+(?:\.\d+)?)\s*)?{abs_verbs}\s*(-?\d+(?:\.\d+)?)",
                    q,
                    flags=re.IGNORECASE,
                ):
                    raw_i = m.group(1) or m.group(2) or m.group(3)
                    idx = (int(raw_i) if raw_i.isdigit() else zh_idx[raw_i]) - 1
                    w_base = list(current_theta["w"])
                    if 0 <= idx < len(w_base):
                        if m.group(4) is not None:
                            wf = round(float(m.group(4)), 4)
                            if abs(wf - float(w_base[idx])) > 1e-6:
                                w_from = list(w_base)
                                w_from[idx] = wf
                                matches_vec.append((m.start(), w_from))
                        w_to = list(w_base)
                        w_to[idx] = round(float(m.group(5)), 4)
                        matches_vec.append((m.start() + 1, w_to))
            # Input-vector element edits ("若把 x3 从 0 改成 1", "把第三个输入改为 1") -> x_a or x_b!
            # Guard negative-lookahead so "x1的权重从0.6降到0.5" NEVER mutates input vector x_a/x_b!
            if k in ("x_a", "x_b") and isinstance(current_theta.get(k), list):
                q_low = q.lower()
                mentions_b = any(t in q_low for t in ("x_b", "样本b", "b组"))
                mentions_a = any(t in q_low for t in ("x_a", "样本a", "a组"))
                target_is_k = (k == "x_b" and mentions_b and not mentions_a) or (k == "x_a" and (mentions_a or not mentions_b))
                if target_is_k:
                    for m in re.finditer(
                        rf"(?:(?<![A-Za-z0-9_])x([1-4])(?![A-Za-z0-9_])(?!\s*的?\s*(?:对应)?权重)|第([一二三四1-4])个?输入)[^0-9\-\n]{{0,12}}?(?:从\s*(-?\d+(?:\.\d+)?)\s*)?{abs_verbs}\s*(-?\d+(?:\.\d+)?)",
                        q,
                        flags=re.IGNORECASE,
                    ):
                        raw_i = m.group(1) or m.group(2)
                        idx = (int(raw_i) if raw_i.isdigit() else zh_idx[raw_i]) - 1
                        x_base = list(current_theta[k])
                        if 0 <= idx < len(x_base):
                            nv = int(round(float(m.group(4)))) if ptype == "list_int" else round(float(m.group(4)), 4)
                            x_to = list(x_base)
                            x_to[idx] = nv
                            matches_vec.append((m.start(), x_to))
            if matches_vec:
                matches_vec.sort(key=lambda t: t[0])
                found_per_param[k] = matches_vec

    # 2. Scalar assignments (theta/θ, lr/η, prior, sensitivity, specificity, capacity, or ANY schema scalar key + semantic role aliases!)
    for k, spec in params_schema.items():
        ptype = str(spec.get("type", "float"))
        if ptype not in ("float", "int"):
            continue
        pat_name = _build_param_alias_regex(k, spec, params_schema)
        cur_val = current_theta.get(k)
        cur_f = float(cur_val) if isinstance(cur_val, (int, float)) and not isinstance(cur_val, bool) else None
        matches_sc: list[tuple[int, Any]] = []
        matched_spans: list[tuple[int, int]] = []

        # 2a. Explicit absolute assignments (optionally with explicit "从 <from_v>"; never cross clause punctuation!)
        for m in re.finditer(
            rf"{pat_name}[^0-9\-\n，,。；;]{{0,14}}?(?:从\s*(-?\d+(?:\.\d+)?)\s*)?{abs_verbs}\s*(-?\d+(?:\.\d+)?)",
            q_sc,
            flags=re.IGNORECASE,
        ):
            # Ignore read-only current-state statement ("当前 TP=2、FP=3" or "在 P(D)=0.05 时" when value already equals cur)
            prefix_ctx = q_sc[max(0, m.start() - 10):m.start()]
            has_from = m.group(1) is not None
            try:
                num_to = float(m.group(2))
                val_to = int(round(num_to)) if ptype == "int" else round(num_to, 4)
            except ValueError:
                continue
            is_readonly_eq = (
                (not has_from)
                and any(tok in m.group(0) for tok in ("=", "为", "等于"))
                and not any(v in m.group(0) for v in ("改为", "改成", "设为", "变为", "调为", "降到", "降至", "提高到", "增大到", "增加到", "调到", "调至", "恰好等于", "分别取", "取"))
                and any(st in prefix_ctx for st in ("当前", "初始", "原本", "目前", "已知"))
                and (cur_f is not None and abs(num_to - cur_f) < 1e-6)
                and not is_comparative_q
            )
            if is_readonly_eq:
                matched_spans.append((m.start(), m.end()))
                continue
            matched_spans.append((m.start(), m.end()))
            if has_from:
                try:
                    num_from = float(m.group(1))
                    val_from = int(round(num_from)) if ptype == "int" else round(num_from, 4)
                    if cur_f is not None and abs(num_from - cur_f) > 1e-6:
                        matches_sc.append((m.start(), val_from))
                except ValueError:
                    pass
            matches_sc.append((m.start() + 1, val_to))
            # Capture additional values in multi-value lists like "Δt 分别取 1 秒和 0.1 秒" / "分别取 0.5、0.6"
            tail_pos = m.end()
            while True:
                m_more = re.match(
                    r"\s*(?:秒|米|m/s|m|s|kg|次|步)?\s*(?:和|与|及|、)\s*(-?\d+(?:\.\d+)?)",
                    q_sc[tail_pos:],
                )
                if not m_more:
                    break
                try:
                    nv_more = float(m_more.group(1))
                    val_more = int(round(nv_more)) if ptype == "int" else round(nv_more, 4)
                    matches_sc.append((tail_pos + m_more.start(1), val_more))
                    matched_spans.append((tail_pos, tail_pos + m_more.end()))
                    tail_pos += m_more.end()
                except ValueError:
                    break

        # 2b. Explicit relative delta ("把 a00 增加 0.5" / "把阈值降低 0.2" WITHOUT 到/至/成/为/=)
        if cur_f is not None:
            for m in re.finditer(
                rf"{pat_name}[^0-9\-\n]{{0,10}}?(增加|提高|增大|加上|减少|降低|减小|减去)(?!到|至|成|为|=)\s*(-?\d+(?:\.\d+)?)",
                q_sc,
                flags=re.IGNORECASE,
            ):
                if any(s0 <= m.start() < s1 for s0, s1 in matched_spans):
                    continue
                try:
                    delta_v = float(m.group(2))
                    op = m.group(1)
                    nv = cur_f + delta_v if op in ("增加", "提高", "增大", "加上") else cur_f - delta_v
                    val_rel = int(round(nv)) if ptype == "int" else round(nv, 4)
                    matches_sc.append((m.start(), val_rel))
                except ValueError:
                    pass

        # 2c. Sign-flip / negation phrase ("把左上角元素从 1.2 改成负值" / "把 a00 改为负数/相反数" -> -abs(val))
        if cur_f is not None and not matches_sc:
            for m_neg in re.finditer(
                rf"{pat_name}[^0-9\-\n，,。；;]{{0,14}}?(?:从\s*(-?\d+(?:\.\d+)?)\s*)?(?:改为|改成|变为|变成|调为|调成|设为|取)\s*(?:负值|负数|相反数)",
                q_sc,
                flags=re.IGNORECASE,
            ):
                base_v = float(m_neg.group(1)) if m_neg.group(1) is not None else cur_f
                if abs(base_v) > 1e-9:
                    val_neg = -abs(base_v)
                    matches_sc.append((m_neg.start(), int(round(val_neg)) if ptype == "int" else round(val_neg, 4)))

        # 2d. Direct juxtaposition ("学习率 0.6 时", "阈值 0.4 时", "先验 0.2 时") without explicit verb
        if not matches_sc and (k in _BASE_SCALAR_ALIASES or len(k) >= 2):
            for m_jux in re.finditer(
                rf"{pat_name}\s+(-?\d+(?:\.\d+)?)",
                q_sc,
                flags=re.IGNORECASE,
            ):
                if any(s0 <= m_jux.start() < s1 for s0, s1 in matched_spans):
                    continue
                try:
                    nv_j = float(m_jux.group(1))
                    val_j = int(round(nv_j)) if ptype == "int" else round(nv_j, 4)
                    matches_sc.append((m_jux.start(), val_j))
                except ValueError:
                    pass

        if matches_sc:
            matches_sc.sort(key=lambda t: t[0])
            # Deduplicate identical consecutive values
            dedup_sc: list[tuple[int, Any]] = []
            for item in matches_sc:
                if not dedup_sc or dedup_sc[-1][1] != item[1]:
                    dedup_sc.append(item)
            found_per_param[k] = dedup_sc

    if not found_per_param:
        return []

    # Build ordered distinct scenario patches:
    # - Parameters with 1 mentioned value act as shared context across scenarios.
    # - Parameters with >=2 mentioned values define the sequence of compared / baseline->target scenarios!
    multi_keys = [k for k, vals in found_per_param.items() if len(vals) >= 2]
    shared_patch: dict[str, Any] = {
        k: vals[0][1]
        for k, vals in found_per_param.items()
        if len(vals) == 1
    }

    scenarios: list[dict[str, Any]] = []
    if not multi_keys:
        scenarios.append(shared_patch)
    else:
        max_len = max(len(found_per_param[k]) for k in multi_keys)
        for i in range(max_len):
            sc = deepcopy(shared_patch)
            for k in multi_keys:
                vals = found_per_param[k]
                sc[k] = deepcopy(vals[min(i, len(vals) - 1)][1])
            if sc not in scenarios:
                scenarios.append(sc)
    return scenarios


def question_requests_parameter_intervention(
    question: str,
    params_schema: dict[str, Any] | None = None,
    delta_theta: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    """Return whether ``question`` legitimately asks for parameter intervention rather than being purely conceptual."""
    q = str(question or "").strip()
    if not q:
        return False, "empty_question"

    # Explicit parameter-level aliases (general across domains + any schema key names)
    param_alias_groups: dict[str, tuple[str, ...]] = {
        "theta": ("阈值", "theta", "θ"),
        "w": ("权重", "w=", "w1", "w2", "w3", "w4", "ω1", "ω2", "ω3", "ω4", "权值", "权系数", "加权系数", "连接权", "连接强度"),
        "x_a": ("x_a", "x1", "x2", "x3", "样本a", "a组", "输入"),
        "x_b": ("x_b", "x1", "x2", "x3", "样本b", "b组", "输入"),
        "lr": ("学习率", "步长", "eta", "η", "lr"),
        "w0": ("初始参数", "初始值", "w0"),
        "prior": ("先验", "先验概率", "prior"),
        "sensitivity": ("灵敏度", "敏感度", "sensitivity"),
        "specificity": ("特异度", "特异性", "specificity"),
        "capacity": ("背包容量", "容量", "capacity"),
        "a00": ("矩阵", "a00", "元素", "变换"),
        "a01": ("矩阵", "a01", "元素", "变换"),
        "a10": ("矩阵", "a10", "元素", "变换"),
        "a11": ("矩阵", "a11", "元素", "变换"),
    }
    schema = params_schema or {}
    q_low = q.lower()
    # Explicit contextual parameter operations (undo / restore / relative adjustment)
    if any(t in q for t in ("撤销", "撤回", "恢复原值", "恢复初始", "恢复刚才", "退回上一步", "改成负数", "再降低", "再增大", "减半", "翻倍")):
        return True, "contextual_parameter_op"

    # Check if question explicitly includes a numeric intervention or asks for critical/flip parameter variation
    has_num = bool(re.search(r"-?\d+(?:\.\d+)?", q))
    has_change_verb = any(
        v in q
        for v in ("降到", "降至", "降低", "提高", "增大", "减小", "调到", "调至", "改为", "改成", "换成", "改到", "变为", "设为", "变成", "调整", "修改", "变化", "比较", "对比", "临界", "翻转", "反例", "范围", "多少时")
    )
    # Strip differential/increment tokens (Δt, Δx, Δr, Δv, dt, dx) when detecting scalar parameter mentions
    q_no_delta = re.sub(r"(?:Δ|\\Delta\s*|delta\s*)[A-Za-z]|(?<![A-Za-z])d[A-Za-z](?![A-Za-z])", " ", q, flags=re.IGNORECASE)
    mentioned_keys: set[str] = set()
    for k, aliases in param_alias_groups.items():
        if any(a.lower() in q_low for a in aliases):
            mentioned_keys.add(k)
    for k, spec in schema.items():
        if k in mentioned_keys:
            continue
        pat_k = _build_param_alias_regex(k, spec if isinstance(spec, dict) else {}, schema)
        if re.search(pat_k, q_no_delta, flags=re.IGNORECASE):
            mentioned_keys.add(k)

    # Purely conceptual/structural/limit questions without asking for an explicit numeric parameter change
    # MUST NOT attach unrelated parameter mutations (e.g. "当Δt趋近于零时-4Δt项会消失吗？" must NOT set t=0.5!).
    conceptual_markers = (
        "去掉激活函数", "没有激活函数", "取消激活函数", "删去激活函数",
        "为什么需要", "有什么区别", "有何区别", "什么是", "如何理解",
        "如何过渡", "有什么作用", "为什么单个", "异或门", "线性可分",
        "趋近于零", "趋近于0", "趋于零", "趋于0", "会消失吗", "有什么关系",
    )
    if delta_theta:
        mutated_keys = set(delta_theta.keys())
        # Every mutated parameter key must either be referenced in the question OR the question must explicitly ask for a general critical counterexample
        asks_general_ce = any(c in q for c in ("最小改动", "最小扰动", "反例", "临界条件", "发生翻转", "输出翻转", "结果翻转", "状态翻转", "如何翻转", "怎样翻转", "会导致翻转"))
        key_mentioned = bool(mutated_keys & mentioned_keys)
        # Check if the question explicitly specifies an evaluation point "<param> = <num>" matching delta_theta (e.g. "当t=2.0时...")
        explicit_eval_binding = False
        if key_mentioned and has_num:
            all_bound = True
            for mk, mv in delta_theta.items():
                if not isinstance(mv, (int, float)) or isinstance(mv, bool):
                    all_bound = False
                    break
                pat_mk = _build_param_alias_regex(mk, schema.get(mk, {}) if isinstance(schema.get(mk), dict) else {}, schema)
                m_vals = [
                    float(m.group(1))
                    for m in re.finditer(rf"{pat_mk}\s*(?:=|为|取|等于)\s*(-?\d+(?:\.\d+)?)", q_no_delta, flags=re.IGNORECASE)
                ]
                if not any(abs(v - float(mv)) <= 1e-3 for v in m_vals):
                    all_bound = False
                    break
            explicit_eval_binding = all_bound
        if explicit_eval_binding:
            return True, "explicit_numeric_evaluation_binding"
        if any(cm in q for cm in conceptual_markers) and not (key_mentioned and has_change_verb and has_num):
            return False, f"conceptual_question_forbids_param_mutation:{sorted(mutated_keys)}"
        if not key_mentioned and not asks_general_ce:
            return False, f"unmentioned_param_mutation:{sorted(mutated_keys)}"
        if not (has_change_verb or has_num or asks_general_ce):
            return False, f"no_intervention_intent_in_question:{sorted(mutated_keys)}"
        # Also reject arbitrary invented numeric targets not mentioned anywhere in a question without relative-change verbs
        rel_verbs = ("降低", "提高", "增大", "减小", "减半", "翻倍", "负数", "变化", "调整", "修改", "最小改动", "最小扰动", "反例", "临界")
        if not any(rv in q for rv in rel_verbs):
            q_nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", q)]
            for mk, mv in delta_theta.items():
                if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                    if not any(abs(float(mv) - qn) <= 1e-2 for qn in q_nums):
                        return False, f"unrequested_numeric_target:{mk}={mv}"
        return True, "explicit_param_intervention"

    if any(cm in q for cm in conceptual_markers) and not (mentioned_keys and has_change_verb and has_num):
        return False, "pure_conceptual_question"
    return bool(mentioned_keys and (has_change_verb or has_num)), "general_check"
