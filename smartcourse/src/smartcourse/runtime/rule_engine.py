"""Reels-RSI L0->L3 rule compiler for BOTH Manim code AND structured scene/content errors (Phase 7 / F09).

Safety invariant: Learned L0->L3 rules are additive checkers only and are strictly prevented
from weakening, disabling, or removing any built-in acceptance threshold or rule.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class RuleCheckResult:
    passed: bool
    violations: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CompiledRule:
    rule_id: str
    stage: str  # L0 | L1 | L2 | L3
    description: str
    pattern: str
    fix_hint: str
    must_fail_examples: list[str] = field(default_factory=list)
    must_pass_examples: list[str] = field(default_factory=list)
    held_out_fail_examples: list[str] = field(default_factory=list)
    held_out_pass_examples: list[str] = field(default_factory=list)
    enabled: bool = False
    kind: str = "code_regex"  # "code_regex" | "scene_predicate"
    predicate_spec: dict[str, Any] = field(default_factory=dict)
    immutable_builtin: bool = False
    provenance: list[dict[str, Any]] = field(default_factory=list)
    lifecycle_events: list[dict[str, Any]] = field(default_factory=list)
    revoked: bool = False
    revoke_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CompiledRule":
        allowed = {f.name for f in cls.__dataclass_fields__.values()}
        clean = {k: v for k, v in data.items() if k in allowed}
        return cls(**clean)

    def check(self, code: str) -> str | None:
        if self.kind != "code_regex" or not self.pattern:
            return None
        if re.search(self.pattern, code):
            return self.fix_hint
        return None

    def check_scene(self, scene_record: dict[str, Any]) -> str | None:
        """Evaluate generalizable structured scene/content rule (never page-specific)."""
        if self.kind != "scene_predicate":
            return None
        op = str(self.predicate_spec.get("op", ""))
        if op == "badge_matches_parent_page":
            pp = scene_record.get("parent_page")
            badge = str(scene_record.get("badge_text", "")).strip()
            if pp is not None and badge:
                digits = ""
                for ch in badge:
                    if ch.isdigit():
                        digits += ch
                    else:
                        break
                if digits != str(int(pp)):
                    return self.fix_hint
        elif op == "no_unauthorized_white_card":
            if scene_record.get("card_container_mode") == "open_canvas" and float(scene_record.get("white_card_ratio", 0.0)) > float(self.predicate_spec.get("max_ratio", 0.28)):
                return self.fix_hint
        elif op == "no_solid_amber_occlusion":
            if int(scene_record.get("amber_occluded_blocks", 0)) > 0:
                return self.fix_hint
        elif op == "no_cross_course_title_leak":
            corpus = str(scene_record.get("allowed_course_corpus", "")).lower()
            title = str(scene_record.get("slide_title", "")).lower()
            for term in self.predicate_spec.get("foreign_markers", []):
                tl = str(term).lower()
                if tl and tl in title and tl not in corpus:
                    return self.fix_hint
        elif op == "no_weight_misattributed_to_threshold":
            dt = scene_record.get("delta_theta") or {}
            txt = str(scene_record.get("subtitle_text", "")) + " " + str(scene_record.get("spoken_text", ""))
            if ("w" in dt) and ("theta" not in dt) and any(k in txt for k in ("阈值调到", "阈值降到", "阈值改为", "阈值降为")):
                return self.fix_hint
        elif op == "no_label_axis_tick_overlap":
            if float(scene_record.get("label_min_y_above_axis", 1.0)) < float(self.predicate_spec.get("min_clearance", 0.06)):
                return self.fix_hint
        elif op == "no_invalid_trace_to_stretch_decrease":
            area_b = scene_record.get("area_scale_before")
            area_a = scene_record.get("area_scale_after")
            txt = str(scene_record.get("subtitle_text", "")) + " " + str(scene_record.get("spoken_text", ""))
            if (
                isinstance(area_b, (int, float))
                and isinstance(area_a, (int, float))
                and float(area_a) > float(area_b) + 1e-6
                and re.search(r"迹[^。；]{0,28}(?:整体)?拉伸减弱|拉伸减弱", txt)
            ):
                return self.fix_hint
        elif op == "no_rounded_nonzero_claimed_exact_zero":
            exact_v = scene_record.get("exact_final_value")
            txt = str(scene_record.get("subtitle_text", "")) + " " + str(scene_record.get("spoken_text", ""))
            if (
                isinstance(exact_v, (int, float))
                and abs(float(exact_v)) > 1e-12
                and re.search(r"(?:精确|完全|直接)?(?:归零|降为\s*0(?:\.0+)?|等于\s*0(?:\.0+)?)", txt)
                and not re.search(r"(?:接近零|趋近于?零|尚未精确归零|区别于)", txt)
            ):
                return self.fix_hint
        elif op == "no_consecutive_duplicate_phrase":
            txt = str(scene_record.get("subtitle_text", "")) + " " + str(scene_record.get("spoken_text", ""))
            if re.search(r"([\u4e00-\u9fff]{2,4})\1", txt):
                return self.fix_hint
        elif op == "no_node_circle_text_overflow":
            if int(scene_record.get("node_text_overflow_count", 0)) > 0:
                return self.fix_hint
        return None


def default_builtin_rules() -> list[CompiledRule]:
    return [
        CompiledRule(
            rule_id="no_latex_tex",
            stage="L3",
            description="Disable Tex/MathTex to avoid missing LaTeX packages; use Text.",
            pattern=r"\b(?:MathTex|Tex)\s*\(",
            fix_hint="将 Tex/MathTex 替换为 Text(..., font='Noto Sans CJK SC')。",
            must_fail_examples=["eq = MathTex('x^2')", "t = Tex('abc')"],
            must_pass_examples=["eq = Text('x^2', font='Noto Sans CJK SC')"],
            enabled=True,
            immutable_builtin=True,
        ),
        CompiledRule(
            rule_id="no_rounded_rect",
            stage="L3",
            description="Enforce flat university slide geometry without RoundedRectangle.",
            pattern=r"\bRoundedRectangle\s*\(",
            fix_hint="使用 Rectangle 保持平直扁平课件风格。",
            must_fail_examples=["box = RoundedRectangle(corner_radius=0.2)"],
            must_pass_examples=["box = Rectangle(width=2.0, height=1.0)"],
            enabled=True,
            immutable_builtin=True,
        ),
        CompiledRule(
            rule_id="no_grid_overflow",
            stage="L3",
            description="Keep 6x6 grid indices strictly within A1..F6.",
            pattern=r"""['"](?:[G-Z][1-9]|[A-F][7-9])['"]""",
            fix_hint="网格坐标须限制在行 A-F、列 1-6 范围内。",
            must_fail_examples=["place_at_grid(mob, 'B7')", "place_at_grid(mob, 'G1')"],
            must_pass_examples=["place_at_grid(mob, 'B1:D3')", "place_at_grid(mob, 'F6')"],
            enabled=True,
            immutable_builtin=True,
        ),
        CompiledRule(
            rule_id="no_axes_get_axis_labels",
            stage="L3",
            description="Avoid Axes.get_axis_labels which invokes LaTeX internally in Manim.",
            pattern=r"\.get_axis_labels\s*\(",
            fix_hint="改用 Text 绘制坐标轴标签。",
            must_fail_examples=["labels = axes.get_axis_labels(x_label='x')"],
            must_pass_examples=["lx = Text('x', font_size=18)"],
            enabled=True,
            immutable_builtin=True,
        ),
        CompiledRule(
            rule_id="no_dark_bg_override",
            stage="L3",
            description="Keep slide background consistent with extracted PPTX light theme.",
            pattern=r"""background_color\s*=\s*['"]#0{3,6}['"]""",
            fix_hint="不要覆盖为纯黑背景，应继承原课件背景色。",
            must_fail_examples=["self.camera.background_color = '#000000'"],
            must_pass_examples=["self.camera.background_color = '#D6DFE8'"],
            enabled=True,
            immutable_builtin=True,
        ),
        CompiledRule(
            rule_id="no_raw_internal_identifier_on_slide",
            stage="L3",
            description="Block internal code variable names or banned labels inside slide Text().",
            pattern=r"""Text\([^)]*(?:a_activated|b_activated|same_decision|FALSE\s*->\s*TRUE|TRUE\s*->\s*FALSE|谓词翻转)""",
            fix_hint="画面文字只使用规范中文教学表述，禁止直接打印程序内部变量名或布尔箭号。",
            must_fail_examples=["t = Text('a_activated: FALSE -> TRUE')"],
            must_pass_examples=["t = Text('样本A由激活变为未激活', font='Noto Sans CJK SC')"],
            enabled=True,
            immutable_builtin=True,
        ),
    ]


# Generalized L1->L2 structured rule induction templates mapped from recurring error families
_ERROR_FAMILY_TEMPLATES: dict[str, dict[str, Any]] = {
    "insert_page_badge_mismatch": {
        "rule_id": "learned_insert_page_badge",
        "description": "动态插页编号必须由所属原页编号和插入次序决定，禁止复用固定页码",
        "fix_hint": "根据当前所属原页编号 parent_page 动态生成 badge_text（如 parent_page+）。",
        "predicate_spec": {"op": "badge_matches_parent_page"},
    },
    "unauthorized_white_cards_detected": {
        "rule_id": "learned_no_white_card_on_open_canvas",
        "description": "开放无卡片原课件风格中禁止出现大面积白底卡片外壳",
        "fix_hint": "读取 StyleContract 的 card_container_mode，保持原课件开放底色。",
        "predicate_spec": {"op": "no_unauthorized_white_card", "max_ratio": 0.28},
    },
    "solid_amber_occlusion_detected": {
        "rule_id": "learned_no_solid_amber_occlusion",
        "description": "高亮动效禁止用不透明纯橙色块覆盖节点或表格文字",
        "fix_hint": "使用 Circumscribe 外框脉冲或淡底深色文字替代不透明实心高亮。",
        "predicate_spec": {"op": "no_solid_amber_occlusion"},
    },
    "cross_course_contamination": {
        "rule_id": "learned_no_cross_course_title_leak",
        "description": "当前课程标题与装饰禁止混入其他课程的名称、教师或单位标识",
        "fix_hint": "标题与页眉严格来源于当前上传的 .pptx 解析结果。",
        "predicate_spec": {
            "op": "no_cross_course_title_leak",
            "foreign_markers": ["神经网络基础", "M-P神经元", "苏统华", "哈尔滨工业大学", "梯度下降", "0/1背包"],
        },
    },
    "weight_change_misattributed_to_threshold": {
        "rule_id": "learned_no_weight_misattributed_to_threshold",
        "description": "当仅修改权重 w 时，讲稿与字幕禁止错误宣称阈值发生变化",
        "fix_hint": "仅针对 delta_theta 中实际发生改变的参数生成讲解句子。",
        "predicate_spec": {"op": "no_weight_misattributed_to_threshold"},
    },
    "label_axis_tick_overlap": {
        "rule_id": "learned_no_label_axis_tick_overlap",
        "description": "散点或曲线标注必须与坐标轴刻度保持最小净空距离",
        "fix_hint": "将坐标轴附近点的标注偏移至坐标轴上方或侧上方避让刻度。",
        "predicate_spec": {"op": "no_label_axis_tick_overlap", "min_clearance": 0.06},
    },
    "invalid_inference_trace_to_stretch_decrease": {
        "rule_id": "learned_no_invalid_trace_to_stretch_decrease",
        "description": "面积缩放倍数 |det(A)| 增大时，禁止由乘积矩阵迹减小推断整体拉伸减弱",
        "fix_hint": "明确区分迹 tr(AB) 与面积缩放倍数 |det(A)|，禁止由迹减小推出拉伸减弱。",
        "predicate_spec": {"op": "no_invalid_trace_to_stretch_decrease"},
    },
    "rounded_nonzero_claimed_exact_zero": {
        "rule_id": "learned_no_rounded_nonzero_claimed_exact_zero",
        "description": "精确值非零的极小量（如 0.0001152）禁止宣称为精确归零",
        "fix_hint": "保留有效数字并表述为接近零或尚未精确归零，与一步归零情形区分。",
        "predicate_spec": {"op": "no_rounded_nonzero_claimed_exact_zero"},
    },
    "consecutive_duplicate_phrase": {
        "rule_id": "learned_no_consecutive_duplicate_phrase",
        "description": "字幕与口播稿禁止出现连续重复词组（如“稳定稳定”）",
        "fix_hint": "在模板与文本清洗阶段阻止同义词替换叠加导致的连续重词。",
        "predicate_spec": {"op": "no_consecutive_duplicate_phrase"},
    },
    "node_circle_text_overflow": {
        "rule_id": "learned_no_node_circle_text_overflow",
        "description": "计算图圆节点标签长度超出圆内弦宽时必须启用自适应胶囊包裹",
        "fix_hint": "通过视觉反馈排版优化将超宽节点标签按括号换行并改为自适应胶囊框。",
        "predicate_spec": {"op": "no_node_circle_text_overflow"},
    },
}


class RuleEngine:
    """Persistent L0->L3 rule compiler with zero-false-positive promotion & permission boundary."""

    def __init__(self, store_dir: Path | str | None = None) -> None:
        self.store_dir = Path(store_dir) if store_dir else None
        self.rules: dict[str, CompiledRule] = {r.rule_id: r for r in default_builtin_rules()}
        self.raw_traces: list[dict[str, Any]] = []
        self.verified_scene_repairs: list[dict[str, Any]] = []
        self.global_pass_corpus: list[str] = [
            "box = Rectangle(width=2.0, height=1.0)\ntxt = Text('示例', font='Noto Sans CJK SC')\nplace_at_grid(box, 'B1:D3')",
            "self.camera.background_color = '#D6DFE8'\nax = Axes(x_range=[0, 2, 0.5], y_range=[0, 1.2, 0.5])",
        ]
        self.scene_regression_corpus: list[dict[str, Any]] = [
            {"course": "01_neural_networks", "parent_page": 5, "badge_text": "5+", "card_container_mode": "open_canvas", "white_card_ratio": 0.05, "amber_occluded_blocks": 0, "slide_title": "M-P 神经元阈值变化", "allowed_course_corpus": "神经网络基础 M-P 神经元 苏统华", "delta_theta": {"theta": 0.4}, "subtitle_text": "阈值降到 0.4", "label_min_y_above_axis": 0.14},
            {"course": "02_optimization", "parent_page": 2, "badge_text": "2+", "card_container_mode": "card_panels", "white_card_ratio": 0.45, "amber_occluded_blocks": 0, "slide_title": "梯度下降学习率演练", "allowed_course_corpus": "最优化 梯度下降 学习率", "delta_theta": {"lr": 0.75}, "subtitle_text": "学习率调至 0.75", "label_min_y_above_axis": 0.12},
            {"course": "03_linear_algebra", "parent_page": 3, "badge_text": "3+", "card_container_mode": "card_panels", "white_card_ratio": 0.35, "amber_occluded_blocks": 0, "slide_title": "矩阵乘法与线性变换", "allowed_course_corpus": "线性代数 矩阵 行列式", "delta_theta": {"a00": 2.0}, "subtitle_text": "矩阵元素更新", "label_min_y_above_axis": 0.18},
            {"course": "04_probability_stats", "parent_page": 4, "badge_text": "4+", "card_container_mode": "card_panels", "white_card_ratio": 0.30, "amber_occluded_blocks": 0, "slide_title": "贝叶斯后验概率更新", "allowed_course_corpus": "概率统计 贝叶斯 先验 后验", "delta_theta": {"prior": 0.2}, "subtitle_text": "先验提升至 0.2", "label_min_y_above_axis": 0.15},
            {"course": "05_algorithms", "parent_page": 5, "badge_text": "5+", "card_container_mode": "card_panels", "white_card_ratio": 0.32, "amber_occluded_blocks": 0, "slide_title": "0/1 背包动态规划", "allowed_course_corpus": "算法 0/1背包 动态规划 贪心", "delta_theta": {"capacity": 5}, "subtitle_text": "容量增至 5", "label_min_y_above_axis": 0.16},
        ]
        if self.store_dir is not None:
            self.store_dir.mkdir(parents=True, exist_ok=True)
            self._load()

    def _rules_file(self) -> Path:
        assert self.store_dir is not None
        return self.store_dir / "compiled_rules.json"

    def _load(self) -> None:
        rf = self._rules_file()
        if rf.is_file():
            payload = json.loads(rf.read_text(encoding="utf-8"))
            for item in payload.get("rules", []):
                rule = CompiledRule.from_dict(item)
                # Immutable built-in rules cannot be weakened or disabled by persisted state
                existing = self.rules.get(rule.rule_id)
                if existing and existing.immutable_builtin:
                    continue
                self.rules[rule.rule_id] = rule
            self.global_pass_corpus.extend(payload.get("global_pass_corpus", []))
            self.verified_scene_repairs.extend(payload.get("verified_scene_repairs", []))

    def save(self) -> None:
        if self.store_dir is None:
            return
        self.store_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "rules": [r.to_dict() for r in self.rules.values()],
            "global_pass_corpus": self.global_pass_corpus[-200:],
            "verified_scene_repairs": self.verified_scene_repairs[-200:],
        }
        self._rules_file().write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def check_code(self, code: str, include_unpromoted: bool = False) -> RuleCheckResult:
        violations: list[dict[str, str]] = []
        for r in self.rules.values():
            if r.kind != "code_regex":
                continue
            if not r.enabled and not include_unpromoted:
                continue
            hint = r.check(code)
            if hint is not None:
                violations.append({"rule_id": r.rule_id, "stage": r.stage, "hint": hint})
        return RuleCheckResult(passed=(len(violations) == 0), violations=violations)

    def check_scene_record(self, scene_record: dict[str, Any], include_unpromoted: bool = False) -> RuleCheckResult:
        violations: list[dict[str, str]] = []
        for r in self.rules.values():
            if r.kind != "scene_predicate":
                continue
            if not r.enabled and not include_unpromoted:
                continue
            hint = r.check_scene(scene_record)
            if hint is not None:
                violations.append({"rule_id": r.rule_id, "stage": r.stage, "hint": hint})
        return RuleCheckResult(passed=(len(violations) == 0), violations=violations)

    def record_l0_pair(self, failed_code: str, passed_code: str, error_msg: str) -> dict[str, Any]:
        """L0: Log paired failure/pass code revision trace."""
        trace = {
            "stage": "L0",
            "failed_code": failed_code,
            "passed_code": passed_code,
            "error_msg": error_msg,
        }
        self.raw_traces.append(trace)
        if passed_code.strip() and passed_code not in self.global_pass_corpus:
            self.global_pass_corpus.append(passed_code)
        return trace

    def record_verified_scene_repair(
        self,
        *,
        error_family: str,
        failed_scene: dict[str, Any],
        repaired_scene: dict[str, Any],
        repaired_gate_passed: bool,
        course_id: str = "",
    ) -> dict[str, Any] | None:
        """L0: Only verified successful repairs (repaired_gate_passed=True) enter training samples."""
        if not repaired_gate_passed:
            return None
        rec = {
            "stage": "L0",
            "error_family": error_family,
            "course_id": course_id,
            "failed_scene": failed_scene,
            "repaired_scene": repaired_scene,
            "repaired_gate_passed": True,
        }
        self.verified_scene_repairs.append(rec)
        self.save()
        return rec

    def induce_and_compile_scene_rule(
        self,
        error_family: str,
        *,
        held_out_fail: list[dict[str, Any]] | None = None,
        held_out_pass: list[dict[str, Any]] | None = None,
    ) -> CompiledRule | None:
        """L1->L2: Generalize recurring verified L0 repairs into an executable structured rule."""
        tmpl = _ERROR_FAMILY_TEMPLATES.get(error_family)
        if tmpl is None:
            return None
        matches = [r for r in self.verified_scene_repairs if r.get("error_family") == error_family]
        if not matches:
            return None
        rule_id = str(tmpl["rule_id"])
        if rule_id in self.rules and self.rules[rule_id].immutable_builtin:
            raise PermissionError(f"Cannot overwrite immutable built-in rule {rule_id}")
        from datetime import datetime, timezone

        now_iso = datetime.now(timezone.utc).isoformat()
        prov = [
            {
                "course_id": str(m.get("course_id", "")),
                "error_family": error_family,
                "verified_repair": bool(m.get("repaired_gate_passed", False)),
            }
            for m in matches
        ]
        rule = CompiledRule(
            rule_id=rule_id,
            stage="L2",
            description=str(tmpl["description"]),
            pattern="",
            fix_hint=str(tmpl["fix_hint"]),
            must_fail_examples=[json.dumps(m["failed_scene"], ensure_ascii=False) for m in matches],
            must_pass_examples=[json.dumps(m["repaired_scene"], ensure_ascii=False) for m in matches],
            held_out_fail_examples=[json.dumps(x, ensure_ascii=False) for x in (held_out_fail or [])],
            held_out_pass_examples=[json.dumps(x, ensure_ascii=False) for x in (held_out_pass or [])],
            enabled=False,
            kind="scene_predicate",
            predicate_spec=dict(tmpl["predicate_spec"]),
            immutable_builtin=False,
            provenance=prov,
            lifecycle_events=[
                {
                    "event": "induced_l2",
                    "timestamp_utc": now_iso,
                    "source_repair_count": len(matches),
                    "held_out_fail_count": len(held_out_fail or []),
                    "held_out_pass_count": len(held_out_pass or []),
                }
            ],
        )
        self.rules[rule_id] = rule
        self.save()
        return rule

    def compile_l1_to_l2(
        self,
        rule_id: str,
        description: str,
        failed_code: str,
        passed_code: str,
        pattern: str,
        fix_hint: str,
    ) -> CompiledRule:
        """L1->L2: Compile a candidate regex rule paired with must-fail and must-pass unit tests."""
        if rule_id in self.rules and self.rules[rule_id].immutable_builtin:
            raise PermissionError(f"Cannot modify immutable built-in rule {rule_id}")
        re.compile(pattern)
        rule = CompiledRule(
            rule_id=rule_id,
            stage="L2",
            description=description,
            pattern=pattern,
            fix_hint=fix_hint,
            must_fail_examples=[failed_code],
            must_pass_examples=[passed_code],
            enabled=False,
            kind="code_regex",
        )
        self.rules[rule_id] = rule
        return rule

    def promote_l3(
        self,
        rule_id: str,
        extra_pass_corpus: list[Any] | None = None,
        *,
        require_holdout: bool = True,
    ) -> tuple[bool, list[str]]:
        """L3 Gate: Promote only when positive, negative, AND unseen cross-course holdout checks ALL pass with zero false positives."""
        from datetime import datetime, timezone

        if rule_id not in self.rules:
            return False, [f"Rule {rule_id!r} not found"]
        rule = self.rules[rule_id]
        errors: list[str] = []

        if not rule.must_fail_examples:
            errors.append(f"missing_validation:must_fail_examples_empty:{rule_id}")
        if not rule.must_pass_examples:
            errors.append(f"missing_validation:must_pass_examples_empty:{rule_id}")
        if require_holdout and not rule.immutable_builtin:
            if not rule.held_out_fail_examples:
                errors.append(f"missing_cross_course_holdout:held_out_fail_examples_empty:{rule_id}")
            if not rule.held_out_pass_examples:
                errors.append(f"missing_cross_course_holdout:held_out_pass_examples_empty:{rule_id}")

        if rule.kind == "scene_predicate":
            for idx, bad_s in enumerate(rule.must_fail_examples):
                if rule.check_scene(json.loads(bad_s)) is None:
                    errors.append(f"must_fail[{idx}] did not trigger scene rule {rule_id}")
            for idx, good_s in enumerate(rule.must_pass_examples):
                if rule.check_scene(json.loads(good_s)) is not None:
                    errors.append(f"must_pass[{idx}] false positive in scene rule {rule_id}")
            for idx, bad_h in enumerate(rule.held_out_fail_examples):
                if rule.check_scene(json.loads(bad_h)) is None:
                    errors.append(f"held_out_fail[{idx}] did not trigger scene rule {rule_id}")
            for idx, good_h in enumerate(rule.held_out_pass_examples):
                if rule.check_scene(json.loads(good_h)) is not None:
                    errors.append(f"held_out_pass[{idx}] false positive in scene rule {rule_id}")
            # Mandatory cross-course regression suite check
            reg_corpus = list(self.scene_regression_corpus) + [x for x in (extra_pass_corpus or []) if isinstance(x, dict)]
            for idx, rec in enumerate(reg_corpus):
                if rule.check_scene(rec) is not None:
                    errors.append(f"cross_course_regression[{idx}]({rec.get('course','')}) false positive in {rule_id}")
        else:
            for idx, bad in enumerate(rule.must_fail_examples):
                if rule.check(bad) is None:
                    errors.append(f"must_fail[{idx}] did not trigger rule {rule_id}")
            for idx, good in enumerate(rule.must_pass_examples):
                if rule.check(good) is not None:
                    errors.append(f"must_pass[{idx}] triggered false positive in rule {rule_id}")
            for idx, bad_h in enumerate(rule.held_out_fail_examples):
                if rule.check(bad_h) is None:
                    errors.append(f"held_out_fail[{idx}] did not trigger rule {rule_id}")
            for idx, good_h in enumerate(rule.held_out_pass_examples):
                if rule.check(good_h) is not None:
                    errors.append(f"held_out_pass[{idx}] false positive in rule {rule_id}")
            corpus = list(self.global_pass_corpus) + [x for x in (extra_pass_corpus or []) if isinstance(x, str)]
            for idx, sample in enumerate(corpus):
                if rule.check(sample) is not None:
                    errors.append(f"regression_pass[{idx}] triggered false positive in rule {rule_id}")

        now_iso = datetime.now(timezone.utc).isoformat()
        if not errors:
            rule.stage = "L3"
            rule.enabled = True
            rule.revoked = False
            rule.revoke_reason = ""
            rule.lifecycle_events.append({"event": "promoted_l3", "timestamp_utc": now_iso, "errors": []})
            self.save()
            return True, []
        rule.enabled = False
        rule.lifecycle_events.append({"event": "promotion_blocked", "timestamp_utc": now_iso, "errors": list(errors)})
        self.save()
        return False, errors

    def revoke_rule(self, rule_id: str, reason: str) -> tuple[bool, str]:
        """Disable a learned rule while preserving full audit trail; forbids weakening immutable built-in rules."""
        from datetime import datetime, timezone

        if rule_id not in self.rules:
            return False, f"Rule {rule_id!r} not found"
        rule = self.rules[rule_id]
        if rule.immutable_builtin:
            return False, f"Cannot revoke immutable built-in rule {rule_id!r}"
        rule.enabled = False
        rule.revoked = True
        rule.revoke_reason = str(reason).strip() or "manual_revocation"
        rule.lifecycle_events.append(
            {
                "event": "revoked",
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "reason": rule.revoke_reason,
            }
        )
        self.save()
        return True, f"Revoked learned rule {rule_id}"
