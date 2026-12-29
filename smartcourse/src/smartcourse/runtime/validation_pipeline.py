"""Five-stage fail-fast validation pipeline (Phase 1 / F08).

Enforces hard stopping guarantees across all five lifecycle stages:
1. ``run_input_gate``: PPTX, fonts, persistent storage, and required runtimes.
2. ``run_content_gate``: Math/text consistency, badge/page binding, cross-course
   contamination guard, and false-premise flag checks.
3. ``run_pre_render_gate_v2``: Keyframe pixel fidelity, geometry/overlap/font-size
   bounds, L3 Manim rules + syntax, and Vidu embodiment prompt checks.
4. ``run_post_render_gate``: Engine execution fidelity (no silent fallback),
   rendered visual check, real audio RMS + real ASR verification (never raw
   script substitution), and Vidu gaze stability + direction + motion check.
5. ``run_final_package_gate``: Final 1080p MP4 A/V sync, slide coverage with
   real narration, mandatory non-empty gate files per turn, and HTML integrity.
"""
from __future__ import annotations

import ast
import json
import math
import re
import subprocess
import wave
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from smartcourse.contracts.pptx_theme import DeckTheme, default_style_contract, hex_to_rgb
from smartcourse.runtime.rule_engine import RuleEngine
from smartcourse.runtime.visual_gate import run_pre_render_gate, run_vidu_post_gate

# Known domain/course signatures used to detect cross-course contamination
KNOWN_COURSE_SIGNATURES: tuple[str, ...] = (
    "神经网络基础",
    "M-P神经元",
    "M-P模型",
    "苏统华",
    "哈尔滨工业大学",
    "梯度下降",
    "收缩因子",
    "最优化方法",
    "0/1背包",
    "动态规划状态表",
    "贝叶斯后验",
    "行列式与面积",
    "A组加权和",
    "B组加权和",
    "A组输出",
    "B组输出",
)


@dataclass
class StageGateReport:
    stage: str
    passed: bool
    checks: dict[str, Any] = field(default_factory=dict)
    violations: list[str] = field(default_factory=list)
    artifact_refs: dict[str, str] = field(default_factory=dict)
    timestamp_utc: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    schema_version: str = "2.0"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save(self, path: Path | str) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return p


class ValidationGateError(RuntimeError):
    """Hard fail-fast error raised whenever a mandatory gate fails."""

    def __init__(self, report: StageGateReport, failure_report_path: Path | None = None) -> None:
        self.report = report
        self.failure_report_path = failure_report_path
        msg = f"[{report.stage}] Validation gate blocked execution: {'; '.join(report.violations)}"
        super().__init__(msg)


def enforce_gate_or_stop(
    report: StageGateReport,
    save_path: Path | str | None = None,
    failure_dir: Path | str | None = None,
) -> StageGateReport:
    """Persist gate result and raise ``ValidationGateError`` immediately if failed."""
    if save_path is not None:
        report.save(save_path)
    if not report.passed:
        fail_p: Path | None = None
        if failure_dir is not None:
            fd = Path(failure_dir)
            fd.mkdir(parents=True, exist_ok=True)
            fail_p = report.save(fd / f"failure_{report.stage}.json")
        elif save_path is not None:
            fail_p = Path(save_path)
        raise ValidationGateError(report, failure_report_path=fail_p)
    return report


def check_cross_course_contamination(
    texts_to_check: dict[str, str],
    allowed_course_corpus: str,
    extra_forbidden_terms: list[str] | None = None,
) -> tuple[bool, list[str]]:
    """Block foreign course titles, lecturer names, or concepts absent from current course source."""
    corpus_compact = re.sub(r"\s+", "", str(allowed_course_corpus or "").lower())
    viols: list[str] = []
    candidates = list(KNOWN_COURSE_SIGNATURES) + list(extra_forbidden_terms or [])
    for sig in candidates:
        sig_clean = str(sig).strip()
        sig_compact = re.sub(r"\s+", "", sig_clean.lower())
        if not sig_compact:
            continue
        if sig_compact in corpus_compact:
            continue  # Legitimately belongs to current course (whitespace-insensitive match)
        # Allow compound domain phrasing when constituent domain concepts legitimately belong to current course
        if sig_compact == "m-p神经元" and ("m-p" in corpus_compact and "神经元" in corpus_compact):
            continue
        if sig_compact in ("a组加权和", "b组加权和", "a组输出", "b组输出") and (
            "神经元" in corpus_compact and ("阈值" in corpus_compact or "加权" in corpus_compact or "m-p" in corpus_compact)
        ):
            continue
        for field_name, txt in texts_to_check.items():
            if sig_compact in re.sub(r"\s+", "", str(txt or "").lower()):
                viols.append(f"cross_course_contamination:{field_name}_contains_{sig_clean}")
    return len(viols) == 0, viols


def validate_insert_page_badge(parent_page: int | None, badge_text: str | None) -> tuple[bool, str | None]:
    """Ensure insert page badge strictly inherits its parent slide number (e.g., 8 -> 8+ or 8+1)."""
    if parent_page is None:
        return True, None
    b = str(badge_text or "").strip()
    expected_prefix = str(int(parent_page))
    if not b:
        return False, f"missing_page_badge:expected_prefix={expected_prefix}"
    digits = ""
    for ch in b:
        if ch.isdigit():
            digits += ch
        else:
            break
    if digits != expected_prefix:
        return False, f"insert_page_badge_mismatch:parent_page={expected_prefix},badge={b}"
    return True, None


_ZH_DIGIT_MAP = {
    "零": "0", "〇": "0", "一": "1", "二": "2", "两": "2",
    "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9",
}


def normalize_spoken_zh_numbers(text: str) -> str:
    """Convert Chinese spoken decimals/signed digits (e.g. 负零点二 -> -0.2, 一点零 -> 1.0) into ASCII numbers."""
    s = str(text or "")

    def _conv_zh_int_tok(tok: str) -> str:
        if tok == "十":
            return "10"
        if tok.startswith("十") and len(tok) == 2 and tok[1] in _ZH_DIGIT_MAP:
            return "1" + _ZH_DIGIT_MAP[tok[1]]
        if len(tok) == 2 and tok[0] in _ZH_DIGIT_MAP and tok[1] == "十":
            return _ZH_DIGIT_MAP[tok[0]] + "0"
        if len(tok) == 3 and tok[0] in _ZH_DIGIT_MAP and tok[1] == "十" and tok[2] in _ZH_DIGIT_MAP:
            return _ZH_DIGIT_MAP[tok[0]] + _ZH_DIGIT_MAP[tok[2]]
        if all(ch in _ZH_DIGIT_MAP for ch in tok):
            return "".join(_ZH_DIGIT_MAP[ch] for ch in tok)
        return tok

    def _conv_dec(m: re.Match[str]) -> str:
        sign = "-" if m.group(1) else ""
        int_part = _conv_zh_int_tok(m.group(2))
        frac_part = "".join(_ZH_DIGIT_MAP.get(ch, ch) for ch in m.group(3))
        return f"{sign}{int_part}.{frac_part}"

    s = re.sub(r"(负)?([二三四五六七八九]?十[一二三四五六七八九]?|[零〇一二两三四五六七八九]+)点([零〇一二三四五六七八九]+)", _conv_dec, s)
    # Signed integers including tens (e.g. 负一 -> -1, 负十二 -> -12, 负八 -> -8)
    s = re.sub(r"负([二三四五六七八九]?十[一二三四五六七八九]?|[零〇一二两三四五六七八九])", lambda m: "-" + _conv_zh_int_tok(m.group(1)), s)

    s = re.sub(
        r"([二三四五六七八九]?十[一二三四五六七八九]?|[零〇一二两三四五六七八九])\s*(加上?|减去?|乘以?|除以?|的?\s*平方|的?\s*立方)",
        lambda m: _conv_zh_int_tok(m.group(1)) + " " + m.group(2),
        s,
    )
    s = re.sub(
        r"(输出为?|结果为?|等于|变为|保持为?|加上?|减去?|乘以?|除以?|可得|得|即)\s*([二三四五六七八九]?十[一二三四五六七八九]?|[零〇一二三四五六七八九])(?![点百千万个组次步项层页])",
        lambda m: m.group(1) + " " + _conv_zh_int_tok(m.group(2)),
        s,
    )
    return s


def _split_clauses(text: str) -> list[str]:
    return [c.strip() for c in re.split(r"[。！？；;\n]+", str(text or "")) if c.strip()]


def _extract_subject_pairs(
    derived_before: dict[str, Any] | None,
    derived_after: dict[str, Any] | None,
    theta_before: dict[str, Any] | None,
    theta_after: dict[str, Any] | None,
) -> list[tuple[tuple[str, ...], str, float, float]]:
    """Build general (subject_aliases, key_name, val_before, val_after) pairs from any computed state diff."""
    db = derived_before or {}
    da = derived_after or {}
    tb = theta_before or {}
    ta = theta_after or {}
    pairs: list[tuple[tuple[str, ...], str, float, float]] = []

    alias_rules: dict[str, tuple[str, ...]] = {
        "sample_a.z": ("样本a", "a组", "样本A", "A组"),
        "sample_b.z": ("样本b", "b组", "样本B", "B组"),
        "activate_a.th": ("阈值", "theta", "θ"),
        "activate_b.th": ("阈值", "theta", "θ"),
        "stability.contraction": ("收缩因子",),
        "stability.lr": ("学习率", "步长", "η", "lr"),
        "trajectory.final_loss": ("损失", "终点损失"),
        "trajectory.final_w": ("终点参数", "最终参数"),
        "det_a.det": ("行列式", "det"),
        "det_a.area_scale": ("面积倍数", "面积缩放", "面积缩放倍数", "绝对值"),
        "stability.signed_factor": ("带符号因子", "带符号收缩因子", "1-2η", "1-2eta"),
        "product.c00": ("c00", "左上角"),
        "product.c01": ("c01", "右上角"),
        "product.c10": ("c10", "左下角"),
        "product.c11": ("c11", "右下角"),
        "product.trace": ("迹", "trace"),
        "joint.tp": ("真阳性联合概率", "真阳性概率", "真阳性", "tp"),
        "joint.fp": ("假阳性联合概率", "假阳性概率", "假阳性", "fp"),
        "joint.p_pos": ("阳性总概率", "总阳性概率", "阳性概率", "p_pos"),
        "posterior.posterior": ("后验", "后验概率"),
        "eval.posterior_prob": ("后验", "后验概率"),
        "eval.PD": ("后验", "后验概率"),
        "dp_opt.dp_value": ("动态规划", "dp最优", "最优总价值"),
        "greedy.greedy_value": ("贪心",),
    }
    for k, v_after in da.items():
        if isinstance(v_after, (int, float)) and not isinstance(v_after, bool):
            v_before = db.get(k)
            if isinstance(v_before, (int, float)) and not isinstance(v_before, bool):
                aliases = alias_rules.get(k, (k.lower(), k.split(".")[-1].lower()))
                pairs.append((aliases, k, float(v_before), float(v_after)))
    for k, v_after in ta.items():
        if isinstance(v_after, (int, float)) and not isinstance(v_after, bool):
            v_before = tb.get(k)
            if isinstance(v_before, (int, float)) and not isinstance(v_before, bool):
                aliases = alias_rules.get(k, (k.lower(),))
                pairs.append((aliases, f"theta.{k}", float(v_before), float(v_after)))
    return pairs


def verify_quantitative_semantics(
    *,
    text: str,
    field_name: str = "subtitle_text",
    question: str = "",
    extra_computed_facts: dict[str, Any] | None = None,
    theta_before: dict[str, Any] | None = None,
    theta_after: dict[str, Any] | None = None,
    derived_before: dict[str, Any] | None = None,
    derived_after: dict[str, Any] | None = None,
    regimes_before: dict[str, bool] | None = None,
    regimes_after: dict[str, bool] | None = None,
    requested_interventions: list[dict[str, Any]] | None = None,
    evaluated_scenarios: list[dict[str, Any]] | None = None,
    params_schema: dict[str, Any] | None = None,
) -> tuple[bool, dict[str, Any], list[str]]:
    """General domain-agnostic verifier for comparison relations, change directions, state subjects, and composite coverage."""
    # Separate glued consecutive decimals produced when ASR drops inter-sentence punctuation (e.g., "0.50.5" -> "0.5，0.5")
    norm = re.sub(r"(\d+\.\d+)(?=\d+\.\d+)", r"\1，", normalize_spoken_zh_numbers(text))
    viols: list[str] = []
    details: dict[str, Any] = {"field": field_name, "checked_clauses": 0}

    clauses = _split_clauses(norm)
    details["checked_clauses"] = len(clauses)
    num_pat = r"(-?\d+(?:\.\d+)?)"

    # 0. Block negative-zero display artifact ("-0.0" / "负零点零") without flagging valid small negatives like "-0.003"
    _neg_zero_ascii = re.compile(r"(?<![\d.])-\s*0\.0+(?!\d)")
    _neg_zero_zh = re.compile(r"负零点零+(?![零〇一二三四五六七八九0-9])")
    if _neg_zero_ascii.search(str(text or "")) or _neg_zero_ascii.search(norm) or _neg_zero_zh.search(str(text or "")):
        viols.append(f"negative_zero_display_artifact:{field_name}")

    from smartcourse.contracts.projector import format_slot_value

    def _check_display_precision_state(sd: dict[str, Any] | None, tag: str) -> None:
        if not sd:
            return
        for z_k, th_k, y_k in (
            ("sample_a.z", "activate_a.th", "activate_a.y"),
            ("sample_b.z", "activate_b.th", "activate_b.y"),
        ):
            if z_k in sd and th_k in sd and y_k in sd:
                zf, thf, yi = float(sd[z_k]), float(sd[th_k]), int(sd[y_k])
                zd = float(format_slot_value(zf))
                thd = float(format_slot_value(thf))
                if (zd >= thd) != (yi == 1):
                    viols.append(f"display_rounding_contradicts_decision:{tag}:{z_k}={zd},th={thd},y={yi}")

    _check_display_precision_state(derived_after, field_name)
    for si, sc in enumerate(evaluated_scenarios or [], start=1):
        _check_display_precision_state(sc.get("derived_d"), f"{field_name}_sc{si}")

    # Build scenario-signature lookup for strict per-scenario subject-value binding in composite questions
    scenario_sigs: list[tuple[int, list[str], dict[str, Any]]] = []
    if evaluated_scenarios and len(evaluated_scenarios) >= 2:
        for s_idx, sc in enumerate(evaluated_scenarios, start=1):
            st_a = sc.get("theta_after") or {}
            sp_a = sc.get("patch") or {}
            sigs: list[str] = [f"情形{s_idx}", f"第{s_idx}种", f"第{s_idx}组"]
            if s_idx == 1:
                sigs.extend(["第一种", "第一组"])
            elif s_idx == 2:
                sigs.extend(["第二种", "第二组"])
            for k, v in (sp_a or st_a).items():
                if isinstance(v, list):
                    compact = "[" + ",".join(f"{float(x):g}" for x in v) + "]"
                    sigs.append(f"{k}={compact}")
                    sigs.append(compact)
                elif isinstance(v, (int, float)) and not isinstance(v, bool):
                    sigs.append(f"{k}={float(v):g}")
            scenario_sigs.append((s_idx, sigs, sc))

    active_subject: str | None = None
    subject_key_aliases: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("sample_a.z", ("样本a", "a组")),
        ("sample_b.z", ("样本b", "b组")),
        ("stability.contraction", ("收缩因子",)),
        ("trajectory.final_loss", ("终点损失", "损失")),
        ("det_a.det", ("行列式", "det")),
        ("joint.tp", ("真阳性联合概率", "真阳性概率", "真阳性")),
        ("joint.fp", ("假阳性联合概率", "假阳性概率", "假阳性")),
        ("joint.p_pos", ("阳性总概率", "总阳性概率")),
        ("posterior.posterior", ("后验概率", "后验")),
        ("eval.posterior_prob", ("后验概率", "后验")),
        ("eval.PD", ("后验概率", "后验")),
    )

    # 0d. Scientific quantity-definition conflation & uncomputable quantity guard (catches prob_bayes/turn_02!)
    if re.search(
        r"(?:后验概率|P\s*\(\s*D\s*\|\s*\+\s*\)|TP\s*/\s*\(\s*TP\s*\+\s*FP\s*\))[^。；]{0,36}(?:即|就是|也就是|等于)\s*(?:灵敏度|敏感度)",
        norm,
        flags=re.IGNORECASE,
    ) or re.search(
        r"(?:灵敏度|敏感度)\s*(?:PD|P\s*\(\s*D\s*\|\s*\+\s*\))\s*(?:=|等于|为)",
        norm,
        flags=re.IGNORECASE,
    ):
        viols.append(f"quantity_definition_conflation:{field_name}:posterior_equated_with_sensitivity")

    _ta = theta_after or {}
    _da = derived_after or {}
    if (
        ("TP" in _ta and "FP" in _ta)
        and ("sensitivity" not in _ta and "FN" not in _ta and "sensitivity" not in _da)
    ):
        for cl_chk in clauses:
            if any(dis in cl_chk for dis in ("无法计算", "不能计算", "缺少假阴性", "缺少FN", "缺少 fn", "不能直接计算", "无法由")):
                continue
            if re.search(
                r"(?:灵敏度|敏感度)\s*(?:PD)?\s*(?:=|等于|为|升至|降至|提高至|变为|显著上升|显著提高|明显上升)\s*(?:-?\d+(?:\.\d+)?)?",
                cl_chk,
                flags=re.IGNORECASE,
            ):
                if re.search(r"(?:灵敏度|敏感度)\s*(?:PD)?\s*(?:=|等于|为|升至|降至|提高至|变为)\s*-?\d|灵敏度(?:显著|明显)(?:上升|提高|增加|增大)", cl_chk, flags=re.IGNORECASE):
                    viols.append(f"uncomputable_quantity_claimed:{field_name}:sensitivity_requires_FN")
                    break

    # 0e. Explicit question baseline direction guard (catches su_ch4/turn_12 claiming 0.4->0.5 increase when student asked 1.0->0.5 decrease!)
    if question and params_schema:
        from smartcourse.contracts.state_history import extract_question_explicit_baselines

        _alias_chk = {
            "theta": ("阈值", "theta", "θ"),
            "lr": ("学习率", "步长", "eta", "η", "lr"),
            "prior": ("先验", "prior"),
            "sensitivity": ("灵敏度", "敏感度", "sensitivity"),
            "specificity": ("特异度", "特异性", "specificity"),
            "capacity": ("容量", "capacity"),
        }
        for bl in extract_question_explicit_baselines(question, params_schema):
            pk, vf, vt = bl["param"], float(bl["from_val"]), float(bl["to_val"])
            p_als = _alias_chk.get(pk, (pk.lower(),))
            for cl_b in clauses:
                cl_bl = cl_b.lower()
                if not any(a.lower() in cl_bl for a in p_als):
                    continue
                if vf > vt + 1e-6:
                    m_opp = re.search(rf"从\s*{num_pat}[^0-9\-。；]{{0,8}}?(?:增大到|增加到|提高到|升至|升到|上调至|上调到)\s*{num_pat}", cl_b)
                    if m_opp and abs(float(m_opp.group(2)) - vt) <= 1e-2 and abs(float(m_opp.group(1)) - vf) > 1e-2:
                        viols.append(f"explicit_question_baseline_contradiction:{field_name}:{pk}_question_{vf}_to_{vt}_claimed_{m_opp.group(1)}_up_to_{m_opp.group(2)}")
                elif vf < vt - 1e-6:
                    m_opp = re.search(rf"从\s*{num_pat}[^0-9\-。；]{{0,8}}?(?:减小到|减少到|降低到|降至|降到|下调至|下调到)\s*{num_pat}", cl_b)
                    if m_opp and abs(float(m_opp.group(2)) - vt) <= 1e-2 and abs(float(m_opp.group(1)) - vf) > 1e-2:
                        viols.append(f"explicit_question_baseline_contradiction:{field_name}:{pk}_question_{vf}_to_{vt}_claimed_{m_opp.group(1)}_down_to_{m_opp.group(2)}")

    for clause in clauses:
        cl_low = clause.lower()
        cl_compact = re.sub(r"\s+", "", cl_low)

        # Update paragraph-local active subject when explicitly named (e.g. "再看样本B，输入[0,1,0]。")
        named_in_clause = [k for k, als in subject_key_aliases if any(a in cl_low for a in als)]
        if len(named_in_clause) == 1:
            active_subject = named_in_clause[0]

        # 0b. Catch explicit equal-display contradiction in prose: e.g. "z=0.5 ... 阈值 ... 0.5 ... 输出从1变为0 / 未激活"
        m_eq_z = re.search(r"(?:加权和|z)\s*(?:为|等于|=)\s*(-?\d+(?:\.\d+)?)", clause, flags=re.IGNORECASE)
        m_eq_th = re.search(r"(?:阈值|θ|theta)[^0-9\-。；]{0,12}?(?:到|至|为|等于|=)\s*(-?\d+(?:\.\d+)?)", clause, flags=re.IGNORECASE)
        if m_eq_z and m_eq_th:
            zv_t, thv_t = float(m_eq_z.group(1)), float(m_eq_th.group(1))
            tail_start = max(m_eq_z.end(), m_eq_th.end())
            tail_win = re.split(r"(?:但|而|其余|另外|样本[ABab]|[ABab]组|输入\s*\()", clause[tail_start:])[0][:40]
            if abs(zv_t - thv_t) < 1e-6 and any(nk in tail_win for nk in ("未激活", "不激活", "变为0", "输出为0", "输出0", "翻转为0", "降至0")):
                viols.append(f"displayed_equality_contradicts_inactive_claim:{field_name}:z={zv_t},th={thv_t}")

        # 0c. Composite scenario-bound subject-value consistency check (catches V4 turn_06: binding B=0.2 to w=[0.6,0.5,0.4]!)
        if scenario_sigs:
            active_sc: tuple[int, dict[str, Any]] | None = None
            local_subj = active_subject
            sc_split_pat = r"[，,]|(?=(?:情形|情况|方案)[一二三四1234]|第[一二三四1234](?:种|组)|样本[ABab]|[ABab]组)"
            for sub_seg in re.split(sc_split_pat, clause):
                if not sub_seg.strip():
                    continue
                seg_low = sub_seg.lower()
                seg_compact = re.sub(r"\s+", "", seg_low)
                seg_named = [k for k, als in subject_key_aliases if any(a in seg_low for a in als)]
                if len(seg_named) == 1:
                    local_subj = seg_named[0]
                elif len(seg_named) > 1:
                    local_subj = None
                cur_subj = local_subj
                matched_scs = [
                    (si, sc)
                    for si, sigs, sc in scenario_sigs
                    if any(sg.lower() in seg_compact for sg in sigs)
                ]
                if len(matched_scs) == 1:
                    active_sc = matched_scs[0]
                elif len(matched_scs) > 1 or any(tok in seg_compact for tok in ("两种情形", "两组情形", "两种情况", "全部情形")):
                    active_sc = None
                if not cur_subj or active_sc is None:
                    continue
                si, sc = active_sc
                actual_v = (sc.get("derived_d") or {}).get(cur_subj)
                if isinstance(actual_v, (int, float)) and not isinstance(actual_v, bool):
                    for mv in re.finditer(r"(?:加权和|z|差值|损失|行列式|后验)[^0-9\-]{0,6}?(?:为|等于|=|降为|降至|升为|升至|变为)\s*(-?\d+(?:\.\d+)?)", sub_seg, flags=re.IGNORECASE):
                        if "差值" in mv.group(0):
                            continue
                        claimed_v = float(mv.group(1))
                        if abs(claimed_v - float(actual_v)) > 1e-2:
                            viols.append(f"scenario_subject_value_mismatch:{field_name}:sc{si}_{cur_subj}_actual_{actual_v}_claimed_{claimed_v}")

        # 1. Universal mathematical inequality check: "<n1> ... (仍高于|高于|大于|超过|不低于|大于等于) ... <n2>"
        # Left gap disallows introducing a new variable/condition (z/θ/当/若/满足/要求/仅当/输出) so "0.0，当z大于等于0.5" never pairs 0.0 with 0.5,
        # while "加权和为0.8，仍高于阈值1.0" STILL triggers!
        _left_gap = r"(?:(?![zZθxywη当若满足条件仅当其余输出激活如果则时稳散而但否])[^0-9\-。；]){0,16}?"
        _gap_pat = r"(?:(?!输出|结果|状态|保持|变为|翻转|仍为|说明|差值|差距|相差|加权和|损失|权重|输入|样本|收缩|行列式|后验)[^0-9\-。；，,]){0,10}?"
        for m in re.finditer(
            rf"{num_pat}{_left_gap}(?<!不再)(?<!未)(?<!不)(仍高于|高于|大于等于|大于|超过|不低于){_gap_pat}{num_pat}",
            clause,
        ):
            n1, op, n2 = float(m.group(1)), m.group(2), float(m.group(3))
            if op in ("大于等于", "不低于"):
                if n1 < n2 - 1e-6:
                    viols.append(f"comparison_contradiction:{field_name}:{n1}{op}{n2}")
            else:
                if n1 <= n2 + 1e-6:
                    viols.append(f"comparison_contradiction:{field_name}:{n1}{op}{n2}")

        for m in re.finditer(
            rf"{num_pat}{_left_gap}(?<!不再)(?<!不)(低于|小于等于|小于|不足|未达到){_gap_pat}{num_pat}",
            clause,
        ):
            n1, op, n2 = float(m.group(1)), m.group(2), float(m.group(3))
            if op == "小于等于":
                if n1 > n2 + 1e-6:
                    viols.append(f"comparison_contradiction:{field_name}:{n1}{op}{n2}")
            else:
                if n1 >= n2 - 1e-6:
                    viols.append(f"comparison_contradiction:{field_name}:{n1}{op}{n2}")

        # 2. Explicit "从 <old> ... 降至/升至 ... <new>" directional consistency
        for m in re.finditer(
            rf"从\s*{num_pat}[^0-9\-。；]{{0,10}}?(降至|降到|下降至|下降到|减小到|减少到|下调至|调低到|调低至)\s*{num_pat}",
            clause,
        ):
            v_old, op, v_new = float(m.group(1)), m.group(2), float(m.group(3))
            if v_new >= v_old - 1e-6:
                viols.append(f"explicit_direction_contradiction:{field_name}:from_{v_old}_{op}_{v_new}")

        for m in re.finditer(
            rf"从\s*{num_pat}[^0-9\-。；]{{0,10}}?(升至|升到|上升至|上升到|提高到|增大到|增加到|上调至|调高到|调高至)\s*{num_pat}",
            clause,
        ):
            v_old, op, v_new = float(m.group(1)), m.group(2), float(m.group(3))
            if v_new <= v_old + 1e-6:
                viols.append(f"explicit_direction_contradiction:{field_name}:from_{v_old}_{op}_{v_new}")

        # 3. Subject-bound implicit before -> after direction check (catches "样本B加权和降至0.5" when B went 0.2 -> 0.5,
        # AND catches V4 turn_06 claiming B "升至0.5" between two compared scenarios where B stayed 0.5 -> 0.5!)
        step_pairs: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]] = []
        if evaluated_scenarios and len(evaluated_scenarios) >= 2:
            for i_sc in range(len(evaluated_scenarios) - 1):
                s_cur = evaluated_scenarios[i_sc]
                s_nxt = evaluated_scenarios[i_sc + 1]
                step_pairs.append(
                    (
                        s_cur.get("derived_d") or {},
                        s_nxt.get("derived_d") or {},
                        s_cur.get("theta_after") or {},
                        s_nxt.get("theta_after") or {},
                    )
                )
        else:
            step_pairs.append((derived_before or {}, derived_after or {}, theta_before or {}, theta_after or {}))

        # Aggregate allowed (vb, va) transitions per (aliases, key_name)
        transitions_by_key: dict[str, tuple[tuple[str, ...], list[tuple[float, float]]]] = {}
        for sd_b, sd_a, st_b, st_a in step_pairs:
            for aliases, k_name, vb, va in _extract_subject_pairs(sd_b, sd_a, st_b, st_a):
                if k_name not in transitions_by_key:
                    transitions_by_key[k_name] = (aliases, [])
                transitions_by_key[k_name][1].append((vb, va))

        for k_name, (aliases, trans_list) in transitions_by_key.items():
            for sub_seg in re.split(r"[，,]", clause):
                seg_low = sub_seg.lower()
                subj_matches_seg = any(al.lower() in seg_low for al in aliases) or (
                    active_subject == k_name and not any(a in seg_low for sk, als in subject_key_aliases if sk != k_name for a in als)
                )
                if not subj_matches_seg:
                    continue
                # Check explicit start value ONLY when "从 <v_start> <verb>" appears immediately after an alias of this subject
                # (prevents unpunctuated ASR like "后验概率公式为...TP从2.0增大到5.0" from binding TP's 2.0 to posterior_prob!)
                for _al in aliases:
                    _al_pat = re.escape(_al.lower())
                    for m_start in re.finditer(
                        rf"{_al_pat}[^。；，,0-9\-]{{0,8}}?从\s*{num_pat}\s*(?:增大|提高|上升|升至|升到|升高|增加|减小|降低|下降|降至|降到|缩小|变为|转为|翻转|跳变)",
                        seg_low,
                    ):
                        claimed_start = float(m_start.group(1))
                        changed_trans = [(vb, va) for vb, va in trans_list if abs(va - vb) > 1e-6]
                        if changed_trans and not any(
                            abs(claimed_start - vb) <= min(1e-2, max(1e-5, abs(va - vb) * 0.35))
                            for vb, va in changed_trans
                        ):
                            vb0, va0 = changed_trans[-1]
                            viols.append(
                                f"start_value_contradiction:{field_name}:{k_name}_before_{vb0}_after_{va0}_claimed_from_{claimed_start}"
                            )
                if "从" in sub_seg:
                    continue  # Direction of explicit From->To already checked by check #2 above
                m_dec = re.search(rf"(降至|降到|下降至|下降到|减小到|减少到|跌至)\s*{num_pat}", sub_seg)
                if m_dec:
                    claimed = float(m_dec.group(2))
                    matching = [(vb, va) for vb, va in trans_list if abs(claimed - va) <= 1e-2]
                    if matching and not any(va < vb - 1e-6 for vb, va in matching):
                        vb0, va0 = matching[-1]
                        viols.append(f"implicit_direction_contradiction:{field_name}:{k_name}_went_{vb0}_to_{va0}_claimed_{m_dec.group(1)}{claimed}")
                m_inc = re.search(rf"(升至|升到|上升至|上升到|提高到|增大到|增加到|跃升至)\s*{num_pat}", sub_seg)
                if m_inc:
                    claimed = float(m_inc.group(2))
                    matching = [(vb, va) for vb, va in trans_list if abs(claimed - va) <= 1e-2]
                    if matching and not any(va > vb + 1e-6 for vb, va in matching):
                        vb0, va0 = matching[-1]
                        viols.append(f"implicit_direction_contradiction:{field_name}:{k_name}_went_{vb0}_to_{va0}_claimed_{m_inc.group(1)}{claimed}")

        # 4. Subject-bound activation / binary output present-tense & transition check (single final scenario)
        if derived_after and not (evaluated_scenarios and len(evaluated_scenarios) >= 2):
            _neg_toks = (
                "不激活", "未激活", "未被激活", "不再被激活", "不再激活", "均未激活", "均未被激活", "都不激活",
                "非激活", "失去激活", "脱离激活", "退出激活", "不再处于激活", "停止激活", "处于抑制", "转为抑制", "变为抑制",
            )
            _pos_toks = (
                "被激活", "仍激活", "保持激活", "发生激活", "达到激活", "为激活", "成激活", "至激活",
                "处于激活状态", "保持激活状态", "进入激活状态", "转为激活状态", "变为激活状态",
            )
            for subj_toks, y_key in ((("样本a", "a组"), "activate_a.y"), (("样本b", "b组"), "activate_b.y")):
                if y_key not in derived_after:
                    continue
                actual_y = int(derived_after[y_key])
                prev_y = int(derived_before[y_key]) if (derived_before and y_key in derived_before) else None
                for sub_seg in re.split(r"[，,]|(?=样本[ABab]|[ABab]组)", clause):
                    s_low = sub_seg.lower()
                    if not any(t in s_low for t in subj_toks):
                        continue
                    # Skip explicitly past-tense references ("此前样本A被激活", "原本A激活")
                    if any(pt in sub_seg for pt in ("此前", "原本", "之前", "原先", "原来", "上一轮")):
                        continue
                    # Parse explicit transition ("由未激活变为激活", "从0翻转为1"): verify prior on left & final on right!
                    m_trans = re.search(
                        r"(?:从|由)(?P<prev>[^，。；]{0,16}?)(?:变为|转为|翻转为|更新为|变成|跳变为)(?P<curr>[^，。；]+)",
                        sub_seg,
                    )
                    if m_trans:
                        prev_seg = m_trans.group("prev")
                        curr_seg = m_trans.group("curr")
                        m_co = re.search(r"([01])(?![.\d])", curr_seg)
                        if m_co and int(m_co.group(1)) != actual_y:
                            viols.append(f"subject_output_contradiction:{field_name}:{y_key}_actual_{actual_y}_claimed_{m_co.group(1)}")
                        m_po = re.search(r"([01])(?![.\d])", prev_seg)
                        if m_po and prev_y is not None and int(m_po.group(1)) != prev_y:
                            viols.append(f"subject_prior_output_contradiction:{field_name}:{y_key}_prior_{prev_y}_claimed_{m_po.group(1)}")
                        curr_neg = any(nk in curr_seg for nk in _neg_toks)
                        curr_pos = (not curr_neg) and ("激活" in curr_seg)
                        if actual_y == 0 and curr_pos:
                            viols.append(f"subject_state_contradiction:{field_name}:{y_key}_is_0_claimed_activated")
                        if actual_y == 1 and curr_neg:
                            viols.append(f"subject_state_contradiction:{field_name}:{y_key}_is_1_claimed_not_activated")
                        if prev_y is not None:
                            prev_neg = any(nk in prev_seg for nk in _neg_toks)
                            prev_pos = (not prev_neg) and ("激活" in prev_seg)
                            if prev_y == 0 and prev_pos:
                                viols.append(f"subject_prior_state_contradiction:{field_name}:{y_key}_prior_0_claimed_activated")
                            if prev_y == 1 and prev_neg:
                                viols.append(f"subject_prior_state_contradiction:{field_name}:{y_key}_prior_1_claimed_not_activated")
                        continue
                    # Explicit output numeral check
                    m_out = re.search(r"输出(?:为|变为|翻转为|更新为|保持为?)?\s*([01])(?![.\d])", sub_seg)
                    if m_out and int(m_out.group(1)) != actual_y:
                        viols.append(f"subject_output_contradiction:{field_name}:{y_key}_actual_{actual_y}_claimed_{m_out.group(1)}")
                    # Present-tense activation polarity check
                    neg_act = any(nk in sub_seg for nk in _neg_toks)
                    pos_act = (not neg_act) and any(pk in sub_seg for pk in _pos_toks)
                    if actual_y == 0 and pos_act:
                        viols.append(f"subject_state_contradiction:{field_name}:{y_key}_is_0_claimed_activated")
                    if actual_y == 1 and neg_act:
                        viols.append(f"subject_state_contradiction:{field_name}:{y_key}_is_1_claimed_not_activated")

    # 5. Composite multi-scenario completeness verification (catches dropped second parameter config like turn_06!)
    req_list = requested_interventions or []
    eval_list = evaluated_scenarios or []
    if len(req_list) >= 2:
        details["composite_requested"] = len(req_list)
        details["composite_evaluated"] = len(eval_list)
        if len(eval_list) < len(req_list):
            viols.append(f"composite_question_incomplete_evaluation:requested={len(req_list)},evaluated={len(eval_list)}")
        else:
            # Verify each requested parameter patch actually matched an evaluated scenario
            for r_idx, req_p in enumerate(req_list):
                matched = False
                for ev in eval_list:
                    th_a = ev.get("theta_after") or {}
                    if all(th_a.get(k) == v for k, v in req_p.items()):
                        matched = True
                        # Also verify scenario's distinctive derived values are mentioned in text
                        ev_d = ev.get("derived_d") or {}
                        scalar_vals = [
                            f"{float(v):g}"
                            for k, v in ev_d.items()
                            if isinstance(v, (int, float)) and not isinstance(v, bool) and not k.endswith(".th") and not k.endswith(".margin")
                        ]
                        if scalar_vals and not any(sv in norm for sv in scalar_vals):
                            viols.append(f"composite_scenario_{r_idx + 1}_outcome_missing_in_{field_name}")
                        break
                if not matched:
                    viols.append(f"composite_requested_target_{r_idx + 1}_not_executed:{req_p}")

    # 6. Range / interval sub-question completeness (catches turn_12 omitting valid AND threshold range!)
    q_str = str(question or "")
    asks_range = bool(re.search(r"(有效.*范围|什么范围|取值范围|阈值.*范围|合理范围|范围.*才|区间)", q_str))
    if asks_range:
        has_interval_expr = bool(re.search(r"([<≤]|<=|到|至|之间|区间|~|大于.*小于|高于.*不超过)", norm))
        if not has_interval_expr:
            viols.append(f"range_subquestion_missing_interval_in_{field_name}")
        lg = (extra_computed_facts or {}).get("logic_gate_analysis")
        if isinstance(lg, dict) and ("and" in q_str.lower() or "与门" in q_str):
            lo_s = f"{float(lg['and_theta_min_open']):g}"
            hi_s = f"{float(lg['and_theta_max_closed']):g}"
            if lo_s not in norm or hi_s not in norm:
                viols.append(f"and_valid_threshold_range_missing_bounds_in_{field_name}:expected=({lo_s},{hi_s}]")

    # Deduplicate violations preserving order
    dedup_viols = list(dict.fromkeys(viols))
    details["passed"] = (len(dedup_viols) == 0)
    details["violation_count"] = len(dedup_viols)
    return len(dedup_viols) == 0, details, dedup_viols


def humanize_math_key(key: str) -> str:
    """Convert internal derived_d key (e.g. 'eval.r_1_mag', 'r1.mag', 'dr.mag') into clean user-facing math notation."""
    raw = str(key or "").strip()
    node_prefix = ""
    if "." in raw:
        node_prefix, raw = raw.split(".", 1)
    special = {
        "dir_cos_x": "方向余弦 cosα",
        "dir_cos_y": "方向余弦 cosβ",
        "dir_cos_z": "方向余弦 cosγ",
        "delta_r_mag": "|Δr|（位移模长）",
        "delta_mag": "差矢量模长 |Δ|",
        "dx": "Δx（x分量差）",
        "dy": "Δy（y分量差）",
        "dz": "Δz（z分量差）",
        "d_x": "Δx（x分量差）",
        "d_y": "Δy（y分量差）",
        "d_z": "Δz（z分量差）",
        "posterior_prob": "后验概率 P(D|+)",
        "posterior": "后验概率 P(D|+)",
        "det_a": "行列式 det(A)",
        "det": "行列式 det(A)",
        "det_ab": "乘积行列式 det(AB)",
        "trace": "乘积矩阵迹 tr(AB)",
        "area_scale": "面积缩放倍数 |det(A)|",
        "area_scale_ab": "乘积面积倍数 |det(AB)|",
        "orientation_sign": "定向符号",
        "orientation_flipped": "定向翻转标记",
        "c00": "乘积矩阵元素 c00",
        "c01": "乘积矩阵元素 c01",
        "c10": "乘积矩阵元素 c10",
        "c11": "乘积矩阵元素 c11",
        "signed_factor": "带符号收缩因子 1-2η",
        "contraction": "幅值收缩比 |1-2η|",
        "avg_rate": "平均速度 v̄",
        "inst_rate": "瞬时速度 v",
        "delta_t": "时间间隔 Δt",
        "dp_value": "最优价值 DP",
        "greedy_value": "贪心价值",
        "final_w": "终点 w",
        "final_w_exact": "终点精确值 w",
        "final_loss": "终点损失 L",
        "final_loss_exact": "终点精确损失 L",
    }
    if raw in special:
        return special[raw]
    m_dir = re.fullmatch(r"([A-Za-z][A-Za-z0-9_]*)_dir_([xyz])", raw)
    if m_dir:
        ang = {"x": "cosα", "y": "cosβ", "z": "cosγ"}[m_dir.group(2)]
        return f"{m_dir.group(1)} 方向余弦 {ang}"
    m_mag = re.fullmatch(r"([A-Za-z][A-Za-z0-9_]*)_mag", raw)
    if m_mag:
        return f"|{m_mag.group(1)}|（模长）"
    # Preserve semantic node prefix (e.g. r1.mag -> |r1|（模长）, dr.mag -> |Δr|（位移模长）, r1.x -> r1 的 x)
    if node_prefix and node_prefix not in ("eval", "calc") and not node_prefix.startswith("node_"):
        pretty_node = "Δr" if node_prefix.lower() == "dr" else node_prefix
        if raw == "mag":
            return f"|{pretty_node}|（位移模长）" if pretty_node == "Δr" else f"|{pretty_node}|（模长）"
        if raw in ("x", "y", "z"):
            return f"{pretty_node} 分量 {raw}"
        return f"{pretty_node}.{raw}"
    return raw


def strip_markdown_and_internal_tokens(text: str) -> str:
    """Remove raw Markdown/LaTeX delimiters, tofu-risk combining hats, forbidden labels, and internal prefixes."""
    s = str(text or "")
    s = re.sub(r"\*\*([^*\n]{1,60})\*\*", r"\1", s)
    s = re.sub(r"`([^`\n]{1,40})`", r"\1", s)
    s = re.sub(r"\$([^$\n]{1,40})\$", r"\1", s).replace("$", "")
    s = s.translate(str.maketrans("îĵĉĝĥŝŵŷ", "ijcghswy")).replace("\u0302", "").replace("\u20d7", "")
    s = re.sub(r"\u7ed3\u8bba[\uff1a:]\s*", "", s)
    s = re.sub(r"\b(?:eval|calc|node_[a-z]+)\.([A-Za-z][A-Za-z0-9_]*)", lambda m: humanize_math_key(m.group(1)), s)
    return s


_INTERNAL_LEAK_RE = re.compile(
    r"(?:@beat\[|"
    r"\{\{[^}]{1,48}\}\}|"
    r"[\$\u0134\u0135\u0302\u20d7\uf000-\uf0ff]|"
    r"(?<![A-Za-z0-9_])(?:intent|target)\s*=|"
    r"(?<![A-Za-z0-9_])(?:eval|calc|node_[a-z]+|sample_[ab]|activate_[ab]|trajectory|posterior|dp_opt|greedy|product)\.[A-Za-z_][A-Za-z0-9_]*|"
    r"(?<![A-Za-z0-9_])(?:same_decision|a_activated|b_activated|delta_theta|delta_r_keys|margin|True|False|TRUE|FALSE)(?![A-Za-z0-9_])|"
    r"\*\*[^*\n]{1,48}\*\*|"
    r"\u7ed3\u8bba[\uff1a:])"
)


def check_inline_radical_and_unexecuted_results(
    *,
    text: str,
    field_name: str,
    question: str = "",
    delta_theta: dict[str, Any] | None = None,
    theta_before: dict[str, Any] | None = None,
    theta_after: dict[str, Any] | None = None,
    derived_before: dict[str, Any] | None = None,
    derived_after: dict[str, Any] | None = None,
    evaluated_scenarios: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Universal arithmetic & kernel-grounding verifier catching mental-math hallucinations (e.g. √41 ≈ 6.16)
    and unexecuted hypothetical result claims when no Python parameter patch was applied.
    """
    viols: list[str] = []
    norm = normalize_spoken_zh_numbers(str(text or ""))

    # 1. Evaluate inline square-root / radical calculations directly in Python (100% domain-agnostic!)
    rad_pat = re.compile(
        r"(?:根号下?|√)\s*\(?([0-9.\s+\-−×*²³^()加减乘的平方立方]{1,44})\)?\s*[，,。]?\s*(?:约?等于|约为|≈|=|为)\s*(?:约)?\s*(-?\d+(?:\.\d+)?)"
    )
    for m in rad_pat.finditer(norm):
        raw_inner = m.group(1).strip()
        try:
            claimed = float(m.group(2))
        except ValueError:
            continue
        expr = raw_inner.replace("−", "-").replace("×", "*").replace("²", "**2").replace("³", "**3").replace("^", "**")
        expr = re.sub(r"的?\s*平方", "**2", expr)
        expr = re.sub(r"的?\s*立方", "**3", expr)
        expr = expr.replace("加上", "+").replace("加", "+").replace("减去", "-").replace("减", "-").replace("乘以", "*").replace("乘", "*")
        expr = re.sub(r"\s+", "", expr)
        if not expr or re.search(r"[^0-9.+\-*/()]", expr):
            continue
        try:
            inner_ast = ast.parse(expr, mode="eval")
            inner_v = _safe_eval_math_ast(inner_ast, {})
            if inner_v >= 0.0:
                exp_v = math.sqrt(inner_v)
                if abs(exp_v - claimed) > max(0.05, 0.015 * max(1.0, abs(exp_v))):
                    viols.append(f"inline_radical_arithmetic_error:{field_name}:sqrt({expr})={exp_v:.4f}_claimed_{claimed}")
        except Exception:
            pass

    # 1B. Evaluate inline pure-numeric arithmetic equalities directly in Python (catches e.g. "8 - 8×2.0 = -6" vs -8)
    arith_txt = norm
    # Mask radical subexpressions already verified above so sqrt(9+16)=5 is not misread as 9+16=5
    arith_txt = re.sub(r"(?:根号下?|√|sqrt)\s*\([^)]{1,44}\)|(?:根号下?|√)\s*\d+(?:\.\d+)?", " RADICAL ", arith_txt)
    arith_txt = arith_txt.replace("−", "-").replace("×", "*").replace("·", "*").replace("÷", "/")
    arith_txt = arith_txt.replace("²", "**2").replace("³", "**3").replace("^", "**")
    arith_txt = re.sub(r"的?\s*平方", "**2", arith_txt)
    arith_txt = re.sub(r"的?\s*立方", "**3", arith_txt)
    arith_txt = re.sub(r"(?:加上|加)", "+", arith_txt)
    arith_txt = re.sub(r"(?:减去|减)", "-", arith_txt)
    arith_txt = re.sub(r"(?:乘以|乘)", "*", arith_txt)
    arith_txt = re.sub(r"(?:除以)", "/", arith_txt)
    arith_txt = re.sub(r"(?:约等于|约为|等于|≈)", "=", arith_txt)
    # Match pure arithmetic chains like "8 - 8*2.0 = -6" not touching algebraic variables or homework IDs
    for m_chain in re.finditer(r"(?<![A-Za-z0-9_])[0-9.(][0-9.+\-*/()=\s]{2,56}[0-9](?![A-Za-z0-9_])", arith_txt):
        span_s = m_chain.group(0)
        if "=" not in span_s:
            continue
        prefix_ctx = arith_txt[max(0, m_chain.start() - 6) : m_chain.start()]
        if re.search(r"(?:作业|习题|例题|第)\s*$", prefix_ctx):
            continue
        parts_a = [p.strip() for p in span_s.split("=")]
        for pi in range(len(parts_a) - 1):
            lhs_a = re.sub(r"\s+", "", parts_a[pi])
            rhs_a = re.sub(r"\s+", "", parts_a[pi + 1])
            if not lhs_a or not rhs_a:
                continue
            # LHS must contain at least one binary operator (not just a single signed number)
            if not re.search(r"[+\-*/]", lhs_a.lstrip("+-")):
                continue
            if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?", rhs_a):
                continue
            if re.search(r"[^0-9.+\-*/()]", lhs_a):
                continue
            try:
                exp_val = _safe_eval_math_ast(ast.parse(lhs_a, mode="eval"), {})
                claimed_val = float(rhs_a)
                if abs(exp_val - claimed_val) > max(0.05, 0.015 * max(1.0, abs(exp_val))):
                    viols.append(f"inline_arithmetic_error:{field_name}:{lhs_a}={exp_val:.4f}_claimed_{claimed_val}")
            except Exception:
                pass

    # 2. If a Python kernel produced derived_after, yet NO parameter patch/scenario was executed,
    #    block claiming new computed outcome values that do not exist in kernel state or question text!
    if derived_after and not delta_theta and not evaluated_scenarios:
        grounded: list[float] = []

        def _collect_nums(obj: Any) -> None:
            if isinstance(obj, bool):
                return
            if isinstance(obj, (int, float)):
                grounded.append(float(obj))
            elif isinstance(obj, dict):
                for vv in obj.values():
                    _collect_nums(vv)
            elif isinstance(obj, (list, tuple)):
                for vv in obj:
                    _collect_nums(vv)

        _collect_nums(theta_before)
        _collect_nums(theta_after)
        _collect_nums(derived_before)
        _collect_nums(derived_after)
        for qn in re.findall(r"-?\d+(?:\.\d+)?", str(question or "")):
            try:
                grounded.append(float(qn))
            except ValueError:
                pass
        for m_out in re.finditer(
            r"(?:(?:模长|大小|结果|输出|加权和|损失|行列式|后验|价值)[^。；]{0,28}?(?:将|会)?(?:增大为|增大至|减小为|减小至|变为|变成|约等于|约为|等于|为)|(?:增大至|增大为|减小至|减小为|约等于|约为))\s*(?:约)?\s*(-?\d+(?:\.\d+)?)",
            norm,
        ):
            try:
                cv = float(m_out.group(1))
            except ValueError:
                continue
            if not any(abs(cv - gv) <= max(0.02, 0.01 * abs(gv)) for gv in grounded):
                viols.append(f"ungrounded_result_without_kernel_execution:{field_name}:claimed_{cv}")

    return list(dict.fromkeys(viols))


def _is_non_persistent_path(p: Path) -> bool:
    s = str(p.resolve()) if p.exists() else str(p)
    return s == "/tmp" or s.startswith("/tmp/") or s == "/var/tmp" or s.startswith("/var/tmp/") or s.startswith("/private/tmp/")


# ---------------------------------------------------------------------------
# Stage 1: Input & Environment Gate
# ---------------------------------------------------------------------------
def run_input_gate(
    *,
    runtime_dir: Path | str,
    pptx_path: Path | str | None = None,
    required_executables: dict[str, str | Path] | None = None,
    min_disk_free_mb: float = 200.0,
) -> StageGateReport:
    checks: dict[str, Any] = {}
    viols: list[str] = []
    refs: dict[str, str] = {}

    rt = Path(runtime_dir)
    non_pers = _is_non_persistent_path(rt)
    checks["persistent_storage"] = {"path": str(rt), "non_persistent": non_pers}
    if non_pers:
        viols.append(f"non_persistent_runtime_dir_forbidden:{rt}")
    else:
        try:
            rt.mkdir(parents=True, exist_ok=True)
            probe_f = rt / ".writable_check"
            probe_f.write_text("ok", encoding="utf-8")
            probe_f.unlink(missing_ok=True)
            checks["persistent_storage"]["writable"] = True
        except OSError as exc:
            checks["persistent_storage"]["writable"] = False
            viols.append(f"runtime_dir_not_writable:{exc}")

    if pptx_path is not None:
        pp = Path(pptx_path)
        refs["pptx_path"] = str(pp)
        ok_zip = pp.is_file() and zipfile.is_zipfile(pp)
        checks["pptx_input"] = {"exists": pp.is_file(), "valid_zip": ok_zip}
        if not ok_zip:
            viols.append(f"invalid_or_missing_pptx:{pp}")

    if required_executables:
        exec_chk: dict[str, Any] = {}
        for name, target in required_executables.items():
            tp = Path(target)
            ok_ex = tp.is_file()
            exec_chk[name] = {"path": str(tp), "exists": ok_ex}
            if not ok_ex:
                viols.append(f"missing_required_runtime:{name}={tp}")
        checks["required_executables"] = exec_chk

    try:
        import shutil

        free_mb = shutil.disk_usage(rt if rt.exists() else Path.cwd()).free / (1024.0 * 1024.0)
        checks["disk_space_mb"] = round(free_mb, 1)
        if free_mb < min_disk_free_mb:
            viols.append(f"insufficient_disk_space:{free_mb:.1f}MB<{min_disk_free_mb:.1f}MB")
    except OSError:
        pass

    return StageGateReport(stage="input_gate", passed=(len(viols) == 0), checks=checks, violations=viols, artifact_refs=refs)


def _safe_eval_math_ast(node: ast.AST, env: dict[str, float]) -> float:
    """Safely evaluate a pure arithmetic AST node (+, -, *, /, **, sqrt, abs) with zero arbitrary code execution."""
    if isinstance(node, ast.Expression):
        return _safe_eval_math_ast(node.body, env)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise ValueError(f"unknown_var:{node.id}")
        return float(env[node.id])
    if isinstance(node, ast.UnaryOp):
        v = _safe_eval_math_ast(node.operand, env)
        if isinstance(node.op, ast.UAdd):
            return +v
        if isinstance(node.op, ast.USub):
            return -v
        raise ValueError("unsupported_unary")
    if isinstance(node, ast.BinOp):
        a = _safe_eval_math_ast(node.left, env)
        b = _safe_eval_math_ast(node.right, env)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.Div):
            if abs(b) < 1e-12:
                raise ZeroDivisionError("div_zero")
            return a / b
        if isinstance(node.op, ast.Pow):
            if abs(b) > 8:
                raise ValueError("exp_too_large")
            return float(a ** b)
        raise ValueError("unsupported_binop")
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) == 1:
        arg_v = _safe_eval_math_ast(node.args[0], env)
        if node.func.id == "sqrt":
            if arg_v < 0:
                raise ValueError("neg_sqrt")
            return math.sqrt(arg_v)
        if node.func.id == "abs":
            return abs(arg_v)
    raise ValueError("unsupported_ast")


def _normalize_algebra_expr(raw: str) -> str:
    """Normalize Unicode/LaTeX/spoken-Chinese algebraic fragment into clean Python arithmetic syntax."""
    s = str(raw or "").strip()
    # Preserve average-bar notation (including spoken "平均 vx" from tts_normalize) before stripping combining marks
    s = re.sub(r"\\bar\{([A-Za-z])\}|([A-Za-z])\u0304|平均\s*([A-Za-z])", lambda m: f"{m.group(1) or m.group(2) or m.group(3)}bar", s)
    s = s.replace("∴", " ").replace("∵", " ").replace("（", "(").replace("）", ")")
    s = s.replace("−", "-").replace("–", "-").replace("—", "-").replace("×", "*").replace("·", "*").replace("÷", "/")
    s = s.replace("²", "**2").replace("³", "**3").replace("^", "**")
    s = re.sub(r"\\sqrt\s*\{([^}]+)\}|√\s*\(([^)]+)\)", lambda m: f"sqrt({m.group(1) or m.group(2)})", s)
    s = re.sub(r"(?:\\Delta|Δ|德尔塔|delta)\s*([A-Za-z])", r"delta_\1", s, flags=re.IGNORECASE)
    # Strip trailing unit annotations like "(m/s)" or "[m]"
    s = re.sub(r"\s*\([A-Za-z/]+\)\s*$", "", s)
    # Convert spoken Chinese algebraic ops when adjacent to math tokens
    s = re.sub(r"([A-Za-z0-9_)\]]+)\s*的?\s*平方", r"\1**2", s)
    s = re.sub(r"([A-Za-z0-9_)\]]+)\s*的?\s*立方", r"\1**3", s)
    s = re.sub(r"([A-Za-z0-9_)\]]+(?:\*\*\d+)?)\s*等于\s*([A-Za-z0-9_(\-+])", r"\1 = \2", s)
    s = re.sub(r"([A-Za-z0-9_)\]]+(?:\*\*\d+)?)\s*加上?\s*([A-Za-z0-9_(])", r"\1 + \2", s)
    s = re.sub(r"([A-Za-z0-9_)\]]+(?:\*\*\d+)?)\s*减去?\s*([A-Za-z0-9_(])", r"\1 - \2", s)
    # Implicit multiplication: 4t -> 4*t, 4delta_t -> 4*delta_t, 2x -> 2*x, 2(a+b) -> 2*(a+b)
    s = re.sub(r"(\d)\s*([A-Za-z])", r"\1*\2", s)
    s = re.sub(r"(\d)\s*\(", r"\1*(", s)
    s = re.sub(r"\)\s*\(", r")*(", s)
    s = re.sub(r"\)\s*([A-Za-z])", r")*\1", s)
    return s.strip()


def _parse_expr_ast(expr: str) -> tuple[ast.Expression, set[str]] | None:
    s = expr.strip()
    if not s or len(s) > 90:
        return None
    # Skip differential operator notation like dx/dt, d/dt(...), lim(...)
    if re.search(r"(?:^|[^A-Za-z_])d[A-Za-z]?\s*/\s*dt|\blim\b|\\frac|\\cdot", s):
        return None
    if re.search(r"[\u4e00-\u9fff]", s):
        return None
    try:
        tree = ast.parse(s, mode="eval")
    except SyntaxError:
        return None
    vars_set: set[str] = set()
    allowed_funcs = {"sqrt", "abs"}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            if n.id not in allowed_funcs:
                vars_set.add(n.id)
        elif isinstance(n, ast.Call):
            if not (isinstance(n.func, ast.Name) and n.func.id in allowed_funcs):
                return None
        elif isinstance(n, (ast.Attribute, ast.Subscript, ast.Compare, ast.BoolOp, ast.List, ast.Tuple, ast.Dict)):
            return None
    return tree, vars_set


def _extract_algebraic_equations(text: str) -> list[tuple[str, str, str]]:
    """Extract (raw_eq, lhs_norm, rhs_norm) pairs from prose, slide equations, or spoken transcripts."""
    pre = re.sub(r"(?:\\Delta|Δ|德尔塔|delta)\s*([A-Za-z])", r" delta_\1", str(text or ""), flags=re.IGNORECASE)
    norm_txt = _normalize_algebra_expr(normalize_spoken_zh_numbers(pre))
    # Isolate math equation spans containing '=' (excluding Chinese prose characters)
    spans = re.findall(r"[A-Za-z0-9_()*+\-/.\s]{1,48}=\s*[A-Za-z0-9_()*+\-/.\s=]{1,64}", norm_txt)
    out: list[tuple[str, str, str]] = []
    for sp in spans:
        raw_sp = sp.strip(" .,;:")
        parts = [p.strip() for p in raw_sp.split("=") if p.strip()]
        if len(parts) < 2:
            continue
        lhs0 = parts[0]
        # Pair outer LHS with each algebraic RHS in a chain (e.g. v_x = dx/dt = 8 - 8t -> (v_x, 8 - 8t))
        for rhs_k in parts[1:]:
            if lhs0 and rhs_k:
                out.append((f"{lhs0} = {rhs_k}", lhs0, rhs_k))
    return out


def _deterministic_env(vars_sorted: list[str], seed_idx: int) -> dict[str, float]:
    primes = (1.37, 2.11, 2.83, 3.59, 4.19, 5.23, 6.17, 7.33)
    return {
        v: round(primes[(i + seed_idx) % len(primes)] + 0.19 * seed_idx + 0.07 * i, 4)
        for i, v in enumerate(vars_sorted)
    }


def _residuals_proportional(
    ast_a: ast.Expression,
    ast_b: ast.Expression,
    vars_sorted: list[str],
) -> bool:
    """Return True iff ast_a(p) == c * ast_b(p) for a single nonzero constant c across 6 test points."""
    ratios: list[float] = []
    for s_idx in range(6):
        env = _deterministic_env(vars_sorted, s_idx)
        try:
            va = _safe_eval_math_ast(ast_a, env)
            vb = _safe_eval_math_ast(ast_b, env)
        except Exception:
            continue
        if abs(vb) < 1e-4:
            if abs(va) > 1e-3:
                return False
            continue
        ratios.append(va / vb)
    if len(ratios) < 3:
        return True  # Insufficient evaluable points: avoid false positive
    r0 = ratios[0]
    if abs(r0) < 1e-5:
        return False
    return all(abs(r - r0) <= max(1e-3, 1e-3 * abs(r0)) for r in ratios[1:])


def verify_slide_formula_fidelity(
    *,
    text: str,
    slide_equations: list[str] | None,
    slide_visual_relationships: list[str] | None = None,
    slide_body_texts: list[str] | None = None,
    field_name: str = "subtitle_text",
) -> tuple[bool, dict[str, Any], list[str]]:
    """General domain-agnostic verifier checking narration equations, calculus terms & scalar/vector definitions against original slide.

    Catches:
    1. Finite-increment expressions (containing Δt/Δx/Δr) mislabelled as instantaneous derivatives without a limit.
    1B. Scalar/vector concept polarity contradictions (e.g., claiming 速率 or 路程 is a 矢量, or claiming a vector itself is a 标量).
    2. Multi-variable algebraic constraint contradictions (e.g. x^2+l^2=h^2 vs x^2=l^2-h^2 / x^2+h^2=l^2).
    3. Same-LHS explicit formula mismatches (e.g. v_x = 8-8t-4Δt vs slide's v_x = 8-8t).
    4. Numerical derivative contradictions when a slide defines a polynomial x(t) and narration claims d/dt(x) = rhs.
    """
    viols: list[str] = []
    raw_txt = str(text or "")
    norm_txt = normalize_spoken_zh_numbers(raw_txt)
    clauses = _split_clauses(norm_txt)

    # 1. Finite-increment vs instantaneous derivative check (works even without slide_equations!)
    inst_re = re.compile(r"(?:瞬时速度|瞬时加速度|瞬时变化率|速度方程|加速度方程|求导[^，。；]{0,14}(?:得到|可得|为|即)|一阶导数[^，。；]{0,8}(?:为|等于|=))")
    avg_re = re.compile(r"(?:平均速度|平均加速度|平均变化率|有限时间间隔|时间段内|Δx\s*/\s*Δt|v̄|vbar)")
    fin_inc_re = re.compile(r"(?:Δ|delta_|\\Delta\s*|德尔塔\s*|delta\s+)(?:t|x|r|s|v)\b", flags=re.IGNORECASE)
    lim_re = re.compile(r"(?:\blim\b|趋于\s*[0零]|趋近于\s*[0零]|→\s*[0零]|->\s*[0零]|无限趋近|取极限)")
    for cl in clauses:
        if inst_re.search(cl) and not avg_re.search(cl) and not lim_re.search(cl):
            if fin_inc_re.search(cl):
                viols.append(f"finite_increment_claimed_as_instantaneous_derivative:{field_name}:{cl[:48]}")

    # 1B. General Scalar vs Vector concept polarity check (universal physics invariants + slide-declared definitions)
    scalar_terms: set[str] = {"速率", "平均速率", "瞬时速率", "路程", "质量", "动能", "势能", "温度"}
    vector_terms: set[str] = {"位移", "位矢", "位置矢量", "平均速度", "瞬时速度", "加速度", "平均加速度", "瞬时加速度", "动量", "冲量"}
    body_blob = " ; ".join(str(x) for x in (slide_body_texts or []))
    for m_sd in re.finditer(r"([\u4e00-\u9fff]{2,6})(?:是表示[^—\-:：]{0,20}|[^，。；—\-:：]{0,6})[—\-:：]\s*(标量|矢量)", body_blob):
        term_s, pol_s = m_sd.group(1), m_sd.group(2)
        if pol_s == "标量":
            scalar_terms.add(term_s)
            vector_terms.discard(term_s)
        else:
            vector_terms.add(term_s)
            scalar_terms.discard(term_s)

    for cl in clauses:
        # Check if any scalar quantity is erroneously claimed to be a vector (e.g. "速度与速率均为矢量概念")
        for sc_t in sorted(scalar_terms, key=len, reverse=True):
            if sc_t not in cl:
                continue
            m_bad_vec = re.search(rf"{re.escape(sc_t)}[^，。；]{{0,12}}(?:均为|都是|同为|属于|是|为)[^，。；]{{0,4}}矢量", cl)
            if m_bad_vec:
                seg_v = m_bad_vec.group(0)
                if not re.search(r"(?:并非|\u4e0d\u662f|不为|不属于|非矢量|区别于)", seg_v):
                    viols.append(f"concept_polarity_contradiction:scalar_called_vector:{field_name}:{sc_t}:{cl[:44]}")
                    break
        # Check if any vector quantity (excluding its magnitude/norm) is erroneously claimed to be a scalar
        for vc_t in sorted(vector_terms, key=len, reverse=True):
            if vc_t not in cl:
                continue
            if re.search(rf"{re.escape(vc_t)}[^，。；]{{0,6}}(?:的大小|的模|模长|绝对值|长度|大小)", cl):
                continue
            m_bad_sc = re.search(rf"{re.escape(vc_t)}[^，。；]{{0,8}}(?:均为|都是|同为|属于|是|为)[^，。；]{{0,4}}标量", cl)
            if m_bad_sc:
                seg_s = m_bad_sc.group(0)
                if not re.search(r"(?:并非|\u4e0d\u662f|不为|不属于|非标量|区别于|路程|速率)", seg_s):
                    viols.append(f"concept_polarity_contradiction:vector_called_scalar:{field_name}:{vc_t}:{cl[:44]}")
                    break

    # Cross-comma sentence check: catch "速度与速率概念不同，两者均为矢量" where pronoun "两者/二者" inherits a scalar subject
    for sent in re.split(r"[。！？!?;\n]+", norm_txt):
        s_clean = sent.strip()
        if not s_clean:
            continue
        for sc_t in sorted(scalar_terms, key=len, reverse=True):
            if sc_t not in s_clean:
                continue
            m_cross = re.search(
                rf"{re.escape(sc_t)}[^。！？]{{0,16}}(?:两者|二者|它们|二者均|两者均)[^，。；]{{0,6}}(?:均为|都是|同为|均是)[^，。；]{{0,4}}矢量",
                s_clean,
            )
            if m_cross and not re.search(r"(?:平均速度|瞬时速度)[^，。；]{0,6}(?:和|与)[^，。；]{0,6}(?:平均速度|瞬时速度)", m_cross.group(0)):
                viols.append(f"concept_polarity_contradiction:cross_comma_scalar_in_both_vectors:{field_name}:{sc_t}:{s_clean[:48]}")
                break

    ref_pool = list(slide_equations or []) + list(slide_visual_relationships or [])
    if not ref_pool:
        return len(viols) == 0, {"checked_ref_equations": 0, "checked_nar_equations": 0, "violations": viols}, viols

    # Parse all reference algebraic equations on the slide
    ref_residuals: list[tuple[str, ast.Expression, set[str]]] = []
    ref_by_lhs: dict[str, list[tuple[str, ast.Expression, set[str]]]] = {}
    ref_single_t_funcs: list[tuple[str, ast.Expression]] = []

    for ref_item in ref_pool:
        for raw_eq, l_str, r_str in _extract_algebraic_equations(ref_item):
            pl = _parse_expr_ast(l_str)
            pr = _parse_expr_ast(r_str)
            if pl is None or pr is None:
                continue
            l_ast, l_vars = pl
            r_ast, r_vars = pr
            all_vars = l_vars | r_vars
            res_parsed = _parse_expr_ast(f"({l_str}) - ({r_str})")
            if res_parsed is not None and len(all_vars) >= 2:
                ref_residuals.append((raw_eq, res_parsed[0], all_vars))
            # Index explicit single-identifier LHS definitions (e.g. v_x = 8 - 8*t)
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", l_str) and len(r_vars) >= 1:
                ref_by_lhs.setdefault(l_str, []).append((raw_eq, r_ast, r_vars))
                if r_vars == {"t"} and l_str in {"x", "y", "z", "s", "r"}:
                    ref_single_t_funcs.append((l_str, r_ast))

    nar_eqs = _extract_algebraic_equations(raw_txt)
    # Extract explicit numeric variable substitutions mentioned in narration or slide (e.g., t=2, t=2s, x=0)
    scalar_subs: dict[str, list[float]] = {}
    combined_for_subs = _normalize_algebra_expr(normalize_spoken_zh_numbers(raw_txt + " ; " + " ; ".join(ref_pool)))
    for m_sub in re.finditer(r"(?<![A-Za-z0-9_])([A-Za-z][A-Za-z0-9_]*)\s*=\s*([-+]?\d+(?:\.\d+)?)(?![A-Za-z0-9_*])", combined_for_subs):
        sv_name = m_sub.group(1)
        try:
            sv_val = float(m_sub.group(2))
        except ValueError:
            continue
        bucket = scalar_subs.setdefault(sv_name, [])
        if all(abs(sv_val - prev) > 1e-6 for prev in bucket) and len(bucket) < 4:
            bucket.append(sv_val)

    for raw_eq, l_str, r_str in nar_eqs:
        pl = _parse_expr_ast(l_str)
        pr = _parse_expr_ast(r_str)
        if pl is None or pr is None:
            continue
        l_ast, l_vars = pl
        r_ast, r_vars = pr
        all_vars = l_vars | r_vars

        # 2A. Implicit multi-variable constraint check (e.g., x^2+l^2=h^2 vs x^2=l^2-h^2)
        if len(all_vars) >= 2:
            same_var_refs = [rr for rr in ref_residuals if rr[2] == all_vars]
            res_nar = _parse_expr_ast(f"({l_str}) - ({r_str})")
            if same_var_refs and res_nar is not None:
                vars_sorted = sorted(all_vars)
                if not any(_residuals_proportional(res_nar[0], rr[1], vars_sorted) for rr in same_var_refs):
                    ref_preview = "; ".join(rr[0] for rr in same_var_refs[:2])
                    viols.append(f"slide_equation_algebraic_contradiction:{field_name}:nar='{raw_eq}'_vs_slide='{ref_preview}'")

        # 2B. Explicit same-LHS formula check (e.g., v_x = 8 - 8*t - 4*delta_t vs v_x = 8 - 8*t),
        #     allowing exact worked-example scalar instantiations (e.g., t=2 -> vbar_x = -8 - 4*delta_t).
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", l_str) and len(r_vars) >= 1 and l_str in ref_by_lhs:
            import itertools as _it

            lhs_refs = ref_by_lhs[l_str]
            matched_any = False
            for _req, ref_r_ast, ref_r_vars in lhs_refs:
                union_vars = sorted(r_vars | ref_r_vars)
                ok_pts = True
                eval_cnt = 0
                for s_idx in range(4):
                    env = _deterministic_env(union_vars, s_idx)
                    try:
                        vn = _safe_eval_math_ast(r_ast, env)
                        vr = _safe_eval_math_ast(ref_r_ast, env)
                    except Exception:
                        continue
                    eval_cnt += 1
                    if abs(vn - vr) > max(1e-3, 1e-3 * abs(vr)):
                        ok_pts = False
                        break
                if ok_pts and eval_cnt >= 2:
                    matched_any = True
                    break
                # General parameter instantiation check: narration substituted explicit numeric values from slide/narration
                if r_vars < ref_r_vars:
                    missing_vars = sorted(ref_r_vars - r_vars)
                    if all(mv in scalar_subs for mv in missing_vars) and len(missing_vars) <= 3:
                        free_vars = sorted(r_vars)
                        for combo in _it.islice(_it.product(*(scalar_subs[mv] for mv in missing_vars)), 16):
                            sub_map = dict(zip(missing_vars, combo))
                            sub_ok = True
                            sub_cnt = 0
                            for s_idx in range(4):
                                env_f = _deterministic_env(free_vars, s_idx)
                                env_r = {**env_f, **sub_map}
                                try:
                                    vn = _safe_eval_math_ast(r_ast, env_f)
                                    vr = _safe_eval_math_ast(ref_r_ast, env_r)
                                except Exception:
                                    continue
                                sub_cnt += 1
                                if abs(vn - vr) > max(1e-3, 1e-3 * abs(vr)):
                                    sub_ok = False
                                    break
                            if sub_ok and sub_cnt >= 2:
                                matched_any = True
                                break
                        if matched_any:
                            break
            if not matched_any:
                ref_preview = "; ".join(x[0] for x in lhs_refs[:2])
                viols.append(f"slide_lhs_formula_mismatch:{field_name}:nar='{raw_eq}'_vs_slide='{ref_preview}'")

        # 2B-scalar. Concrete numeric substitution check (e.g. slide has v_x = 8 - 8*t or vbar_x = 8 - 8*t - 4*delta_t,
        #            narration says t = 2.0, delta_t = 1 -> vbar = -4 instead of -12!)
        matched_lhs_key: str | None = None
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", l_str) and len(r_vars) == 0:
            if l_str in ref_by_lhs:
                matched_lhs_key = l_str
            else:
                # General component-base match: e.g. 'vbar' -> unique 'vbar_x', 'v' -> unique 'v_x', 'a' -> unique 'a_x'
                comp_cands = [rk for rk in ref_by_lhs if rk.startswith(f"{l_str}_") and len(rk) == len(l_str) + 2]
                if len(comp_cands) == 1:
                    matched_lhs_key = comp_cands[0]
        if matched_lhs_key is not None:
            import itertools as _it

            try:
                claimed_sc = _safe_eval_math_ast(r_ast, {})
            except Exception:
                claimed_sc = None
            if claimed_sc is not None:
                lhs_refs = ref_by_lhs[matched_lhs_key]
                # Collect numeric bindings from clauses mentioning this LHS, PLUS session-wide bindings (e.g. t=2.0 set in prior sentence!)
                local_subs: dict[str, list[float]] = {}
                for cl in clauses:
                    cl_norm = _normalize_algebra_expr(cl)
                    is_this_cl = (l_str in cl_norm) or (matched_lhs_key in cl_norm) or (l_str.replace("bar", "") in cl_norm)
                    for m_ls in re.finditer(r"(?<![A-Za-z0-9_])([A-Za-z][A-Za-z0-9_]*)\s*=\s*([-+]?\d+(?:\.\d+)?)(?![A-Za-z0-9_*])", cl_norm):
                        vn_k = m_ls.group(1)
                        if vn_k in (l_str, matched_lhs_key):
                            continue
                        try:
                            v_f = float(m_ls.group(2))
                        except ValueError:
                            continue
                        if is_this_cl or vn_k in ("t", "x", "y", "z", "theta", "lr", "v0", "a"):
                            bkt = local_subs.setdefault(vn_k, [])
                            if all(abs(v_f - p0) > 1e-6 for p0 in bkt) and len(bkt) < 4:
                                bkt.append(v_f)
                # Also scope each concrete clause individually so e.g. "取Δt=1得v̄=-4" checks against delta_t=1 specifically!
                cl_exact_subs: dict[str, list[float]] = {}
                for cl in clauses:
                    cl_norm = _normalize_algebra_expr(cl)
                    if re.search(rf"(?<![A-Za-z0-9_]){re.escape(l_str)}\s*=\s*{re.escape(r_str)}", cl_norm):
                        for m_ls in re.finditer(r"(?<![A-Za-z0-9_])([A-Za-z][A-Za-z0-9_]*)\s*=\s*([-+]?\d+(?:\.\d+)?)(?![A-Za-z0-9_*])", cl_norm):
                            vn_k = m_ls.group(1)
                            if vn_k in (l_str, matched_lhs_key):
                                continue
                            try:
                                v_f = float(m_ls.group(2))
                            except ValueError:
                                continue
                            bkt = cl_exact_subs.setdefault(vn_k, [])
                            if all(abs(v_f - p0) > 1e-6 for p0 in bkt) and len(bkt) < 4:
                                bkt.append(v_f)
                eff_subs = {**local_subs, **cl_exact_subs}
                evaluable_refs = [
                    (req_s, ref_r_ast, ref_r_vars)
                    for req_s, ref_r_ast, ref_r_vars in lhs_refs
                    if ref_r_vars and all(rv in eff_subs for rv in ref_r_vars) and len(ref_r_vars) <= 3
                ]
                if evaluable_refs:
                    matched_sc = False
                    first_exp: tuple[dict[str, float], float] | None = None
                    for _req_s, ref_r_ast, ref_r_vars in evaluable_refs:
                        rv_sorted = sorted(ref_r_vars)
                        for combo in _it.islice(_it.product(*(eff_subs[rv] for rv in rv_sorted)), 16):
                            sub_env = dict(zip(rv_sorted, combo))
                            try:
                                exp_sc = _safe_eval_math_ast(ref_r_ast, sub_env)
                            except Exception:
                                continue
                            if first_exp is None:
                                first_exp = (sub_env, exp_sc)
                            if abs(exp_sc - claimed_sc) <= max(0.05, 0.015 * max(1.0, abs(exp_sc))):
                                matched_sc = True
                                break
                        if matched_sc:
                            break
                    if not matched_sc and first_exp is not None:
                        sub_e0, exp_v0 = first_exp
                        viols.append(
                            f"slide_formula_substitution_mismatch:{field_name}:{matched_lhs_key}({sub_e0})={exp_v0:.4f}_claimed_{claimed_sc}"
                        )

        # 2C. Numerical derivative verification for unique single-variable position function x(t)
        if len(ref_single_t_funcs) == 1 and "t" in r_vars and l_str.lower().startswith("v") and "bar" not in l_str.lower():
            if any((raw_eq.split("=")[0].strip() in cl or l_str in cl) and inst_re.search(cl) and not avg_re.search(cl) for cl in clauses):
                _fn_name, pos_ast = ref_single_t_funcs[0]
                eps = 1e-4
                deriv_ok = True
                for s_idx in range(3):
                    env = _deterministic_env(sorted(r_vars), s_idx)
                    t0 = env["t"]
                    try:
                        d_num = (_safe_eval_math_ast(pos_ast, {"t": t0 + eps}) - _safe_eval_math_ast(pos_ast, {"t": t0 - eps})) / (2.0 * eps)
                        v_nar = _safe_eval_math_ast(r_ast, env)
                    except Exception:
                        continue
                    if abs(v_nar - d_num) > max(1e-2, 1e-2 * abs(d_num)):
                        deriv_ok = False
                        break
                if not deriv_ok:
                    viols.append(f"derivative_calculus_mismatch:{field_name}:nar='{raw_eq}'")

    # 2D. Differential rate sign preservation (e.g. slide defines v = -dl/dt while narration omits the minus sign as v = dl/dt)
    ref_neg_derivs: dict[str, set[str]] = {}
    for ref_item in ref_pool:
        ref_n = _normalize_algebra_expr(str(ref_item))
        for m_nd in re.finditer(r"\b([A-Za-z][A-Za-z0-9_]*)\s*=\s*-\s*(d[A-Za-z]\s*/\s*dt)\b", ref_n):
            lhs_k = m_nd.group(1)
            rhs_k = re.sub(r"\s+", "", m_nd.group(2))
            ref_neg_derivs.setdefault(lhs_k, set()).add(rhs_k)
    if ref_neg_derivs:
        nar_n = _normalize_algebra_expr(norm_txt)
        for lhs_k, rhs_set in ref_neg_derivs.items():
            for rhs_k in rhs_set:
                rhs_pat = rhs_k.replace("/", r"\s*/\s*")
                if re.search(rf"\b{re.escape(lhs_k)}\s*=\s*(?!-){rhs_pat}\b", nar_n):
                    viols.append(f"derivative_sign_omitted:{field_name}:expected_{lhs_k}=-{rhs_k}")

    # 2E. Same-sign velocity & acceleration kinematics guard (when both v/u and a share negative sign, motion speeds up along -axis, never decelerates)
    ref_blob = " ".join(str(x) for x in ref_pool)
    has_neg_vel = False
    has_neg_acc = False
    for ref_item in ref_pool:
        rn = _normalize_algebra_expr(str(ref_item))
        parts = [p.strip() for p in rn.split("=") if p.strip()]
        if len(parts) < 2:
            continue
        lhs0 = parts[0]
        rhs_last = parts[-1]
        if lhs0 in {"u", "v_x", "v_y", "v_z", "vx", "vy", "vz"} and rhs_last.startswith("-"):
            has_neg_vel = True
        if lhs0 in {"a", "a_x", "a_y", "a_z", "ax", "ay", "az"} and rhs_last.startswith("-"):
            has_neg_acc = True
    if has_neg_vel and has_neg_acc and ("减速" not in ref_blob):
        for cl in clauses:
            if "减速" in cl and not re.search(r"(?:并非|不做|非)减速", cl):
                viols.append(f"kinematics_same_sign_va_mislabelled_deceleration:{field_name}:{cl[:48]}")

    # 2F. Scalar speed vs vector displacement / position-derivative guard
    if ("速率" in ref_blob) and any(tok in ref_blob for tok in ("Δs", "ds/dt", "路程", "均为标量")):
        for cl in clauses:
            if re.search(r"平均速率[^，。；]{0,10}(?:是|为|等于|=|定义为)[^，。；]{0,6}位移", cl) and ("路程" not in cl):
                viols.append(f"scalar_speed_confused_with_displacement:{field_name}:{cl[:48]}")
            if re.search(r"瞬时速率[^，。；]{0,10}(?:是|为|等于|=|定义为)[^，。；]{0,8}位(?:矢|置矢量)[^，。；]{0,10}导数", cl):
                if not any(tok in cl for tok in ("大小", "模长", "绝对值", "模", "路程")):
                    viols.append(f"scalar_speed_confused_with_vector_derivative:{field_name}:{cl[:48]}")

    # 2G. Logical tautology guard (e.g. "非零即零" instead of "为 1 或 0")
    for taut in ("非零即零", "非正即正", "非负即负"):
        if taut in raw_txt or taut in norm_txt:
            viols.append(f"logical_tautology_in_narration:{field_name}:{taut}")

    # 2H. Velocity magnitude vs rate-of-change-of-speed dimension mismatch (missing "加" in "瞬时加速度的大小不等于速率的变化率")
    if re.search(r"瞬时速度的大小[^，。；]{0,6}(?:不等于|等于|≠|=)[^，。；]{0,6}速率的变化率", raw_txt):
        viols.append(f"velocity_confused_with_acceleration_magnitude:{field_name}")

    viols = list(dict.fromkeys(viols))
    return (
        len(viols) == 0,
        {
            "checked_ref_equations": len(ref_residuals),
            "checked_nar_equations": len(nar_eqs),
            "violations": viols,
        },
        viols,
    )


_VALID_ZH_REDUPLICATIONS: frozenset[str] = frozenset(
    {
        "一步", "一点", "一次", "一个", "一组", "一行", "一列",
        "慢慢", "渐渐", "常常", "往往", "仅仅", "刚刚", "处处", "层层",
        "步步", "逐一", "微微", "轻轻", "悄悄", "紧紧", "牢牢", "好好",
        "看看", "试试", "算算", "想想", "说说", "听听", "画画",
    }
)


def _find_duplicate_zh_phrases(text: str) -> list[str]:
    """Detect accidental consecutive duplicated Chinese phrases (e.g. '稳定稳定', '增大增大')."""
    s = str(text or "")
    hits: list[str] = []
    for m in re.finditer(r"([\u4e00-\u9fff]{2,4})\1", s):
        phrase = m.group(1)
        if phrase in _VALID_ZH_REDUPLICATIONS:
            continue
        hits.append(m.group(0))
    return list(dict.fromkeys(hits))


def verify_semantic_inferences_and_targets(
    *,
    text: str,
    field_name: str,
    semantic_report: Any | None = None,
    subtitle_text_for_tts: str = "",
    domain: str = "",
    is_asr: bool = False,
) -> tuple[bool, dict[str, Any], list[str]]:
    """Domain-agnostic verifier for mathematical inference validity, exact-vs-rounded zero,
    signed factor polarity, target computation coverage, duplicate phrases, and TTS/ASR symbol pronunciation.
    """
    raw = str(text or "")
    norm = normalize_spoken_zh_numbers(raw)
    clauses = _split_clauses(norm)
    viols: list[str] = []
    details: dict[str, Any] = {"field": field_name, "is_asr": is_asr}

    # 1. Duplicate consecutive Chinese phrase guard (catches '仍稳定稳定' BEFORE render!)
    dup_hits = _find_duplicate_zh_phrases(raw)
    if dup_hits:
        hard_dups: list[str] = []
        asr_homophone_dups: list[str] = []
        ref_spk = str(subtitle_text_for_tts or "")
        for dh in dup_hits:
            half = dh[: len(dh) // 2]
            if (
                is_asr
                and ref_spk
                and dh not in ref_spk
                and len(half) >= 2
                and bool(re.search(rf"[\u4e00-\u9fff]{{{len(half)}}}{re.escape(half)}", ref_spk))
            ):
                asr_homophone_dups.append(dh)
            else:
                hard_dups.append(dh)
        if asr_homophone_dups:
            details["asr_homophone_duplicate_warnings"] = asr_homophone_dups
        if hard_dups:
            details["duplicate_phrases"] = hard_dups
            for dh in hard_dups:
                viols.append(f"consecutive_duplicate_phrase:{field_name}:{dh}")

    # 2. Pre-TTS pronunciation risk audit on spoken_text, and ASR symbol-misreading audit on real ASR
    if field_name == "spoken_text":
        from smartcourse.contracts.projector import audit_tts_pronunciation_risks

        tts_ok, tts_issues = audit_tts_pronunciation_risks(raw, subtitle_text=subtitle_text_for_tts, domain=domain)
        details["tts_pronunciation_audit"] = {"passed": tts_ok, "issues": tts_issues}
        for ti in tts_issues:
            viols.append(f"tts_pronunciation_risk:{field_name}:{ti}")

    if is_asr:
        asr_misread_patterns: list[tuple[str, str]] = [
            (r"[wW]\s*乘(?:\s*(?:等于|为|是|零|0))", "asr_misread_w_star_as_w_multiply"),
            (r"(?:也达|白叶塔|二1它|二一它)", "asr_misread_eta_symbol"),
        ]
        for pat, code in asr_misread_patterns:
            if re.search(pat, raw):
                viols.append(f"{code}:{field_name}")
        if domain and domain not in ("neural_networks", "neural_networks_mp") and "偏置权重" in raw:
            viols.append(f"asr_cross_domain_bias_weight_misread:{field_name}")

    # Unpack semantic report (supports SemanticMathReport dataclass or serialized dict)
    rep_dict: dict[str, Any] | None = None
    if semantic_report is not None:
        if hasattr(semantic_report, "to_dict"):
            rep_dict = semantic_report.to_dict()
        elif isinstance(semantic_report, dict):
            rep_dict = semantic_report

    if rep_dict:
        forbidden = list(rep_dict.get("forbidden_inferences") or [])
        target_evals = list(rep_dict.get("target_evaluations") or [])
        missing_targets = list(rep_dict.get("missing_targets") or [])
        for mt in missing_targets:
            viols.append(f"missing_required_math_target:{field_name}:{mt}")

        for fi in forbidden:
            code = str(fi.get("code") or "")
            if code == "trace_decrease_claimed_as_stretch_decrease":
                # Block inferring weaker geometric stretch / smaller area when |det(A)| actually increased!
                area_b = fi.get("area_before")
                area_a = fi.get("area_after")
                for cl in clauses:
                    if re.search(r"(?:整体拉伸减弱|拉伸减弱|整体拉伸减小|拉伸变弱|面积缩小|面积减小|缩放减弱|面积变小)", cl):
                        if not re.search(r"(?:并非|\u4e0d\u662f|不能|严禁|不可|不代表|不意味着|没有)", cl):
                            viols.append(
                                f"invalid_inference_trace_to_stretch_decrease:{field_name}:area_{area_b}_to_{area_a}:{cl[:44]}"
                            )
                            break
                    if ("迹" in cl or "trace" in cl.lower()) and re.search(r"(?:说明|表明|意味着|因此|所以|可见)[^。；]{0,20}(?:拉伸|缩放|面积)[^。；]{0,8}(?:减弱|减小|缩小|变小)", cl):
                        if not re.search(r"(?:并非|\u4e0d\u662f|不能|严禁|不代表)", cl):
                            viols.append(
                                f"invalid_inference_trace_to_stretch_decrease:{field_name}:area_{area_b}_to_{area_a}:{cl[:44]}"
                            )
                            break

            elif code == "trace_causal_stretch_inference":
                area_b = fi.get("area_before")
                area_a = fi.get("area_after")
                for cl in clauses:
                    if ("迹" in cl or "trace" in cl.lower()) and re.search(
                        r"(?:说明|表明|意味着|因此|所以|可见|由此(?:推出|判断|可知))[^。；]{0,24}(?:拉伸|缩放|面积)[^。；]{0,10}(?:减弱|减小|缩小|变小|增强|放大)",
                        cl,
                    ):
                        if not re.search(r"(?:并非|\u4e0d\u662f|不能|严禁|不代表|无法|不可)", cl):
                            viols.append(
                                f"invalid_causal_inference_trace_to_stretch:{field_name}:area_{area_b}_to_{area_a}:{cl[:44]}"
                            )
                            break

            elif code == "rounded_nonzero_claimed_exact_zero":
                exact_v = fi.get("exact_value")
                # When auditing noisy ASR output, if the verified source spoken text explicitly negates exact zero
                # or contrasts with η=0.5 (e.g. "但未精确归零，η=0.5时一步归零" misheard by ASR as "代位精确归0，0.50一步归0"),
                # avoid false-blocking clean speech while still requiring the actual non-zero numeric value to be present.
                ref_spk = str(subtitle_text_for_tts or "")
                asr_ref_negated = (
                    is_asr
                    and bool(ref_spk)
                    and bool(
                        re.search(
                            r"(?:但未|尚未精确|尚未归零|未精确|并非精确|不等于零|区别于|不同于|零点五\s*时|0\.5\s*时)",
                            ref_spk,
                        )
                    )
                )
                # Block claiming exact zero / rounded 0.0 for a non-zero quantity without approximation or contrast context
                for cl in clauses:
                    if asr_ref_negated:
                        details["asr_exact_zero_contrast_verified_from_source"] = True
                        break
                    # Allow explicit contrast sentences discussing η=0.5 exact one-step zero or negating exact zero
                    if re.search(r"(?:区别于|不同于|不同|对比|相比|若学习率|当学习率\s*(?:为|等于|=)?\s*0\.5|0\.5\s*时|0\.50|与\s*(?:学习率|η|eta)\s*(?:=|为|等于)?\s*0\.5|并非精确|\u4e0d\u662f精确|并非真正|尚未精确|尚未归零|未精确归零|未真正归零|不等于零)", cl, flags=re.IGNORECASE):
                        continue
                    # Allow explicit approximation phrasing in the same clause
                    has_approx = bool(re.search(r"(?:接近|趋近|近似|逼近|几乎|约等于|约为|非常小|极小)", cl))
                    if re.search(r"(?:参数归零|彻底归零|精确归零|已归零|直接归零|精确等于\s*0|精确为\s*0|精准归零)", cl):
                        viols.append(
                            f"rounded_nonzero_claimed_exact_zero:{field_name}:exact={exact_v}:{cl[:44]}"
                        )
                        break
                    if (not has_approx) and re.search(r"(?:参数|终点|损失|最终|结果|w_?\d|w6)[^。；，,]{0,12}(?:降为|降至|变为|等于|为)\s*0(?:\.0+)?(?![.\d])", cl):
                        # Ignore target optimum reference like "极小值 w*=0" or "极小值点为 0"
                        if not re.search(r"(?:极小值|最小值|最优解|目标|w\*|w星)[^。；，,]{0,8}(?:为|等于|=)\s*0", cl):
                            viols.append(
                                f"rounded_nonzero_claimed_exact_zero:{field_name}:exact={exact_v}:{cl[:44]}"
                            )
                            break

            elif code == "signed_contraction_factor_sign_omitted":
                s_val = float(fi.get("signed_factor", 0.0))
                m_val = float(fi.get("magnitude", 0.0))
                m_str = f"{m_val:g}"
                neg_str = f"-{m_val:g}"
                # 1. Explicit equation 1-2η = +0.2 (wrong sign; ignore absolute value |1-2η| = 0.2 or 绝对值!)
                if re.search(rf"(?<!\|)(?:1\s*[-−减]\s*2\s*(?:倍)?\s*(?:η|eta|伊塔|学习率))(?![^。；，,]{{0,6}}(?:\||绝对值))[^0-9\-。；|]{{0,4}}(?:=|等于|为)\s*(?!-)(?!负){re.escape(m_str)}(?![.\d])", norm, flags=re.IGNORECASE):
                    viols.append(f"signed_factor_wrong_sign:{field_name}:expected={neg_str}_claimed={m_str}")
                # 2. Mentioning '带符号因子' with positive magnitude
                if re.search(rf"带符号[^。；，,]{{0,12}}(?:=|等于|为)\s*(?!-)(?!负){re.escape(m_str)}(?![.\d])", norm):
                    viols.append(f"signed_factor_wrong_sign:{field_name}:expected={neg_str}_claimed={m_str}")
                # 3. Calling unsigned positive value '收缩因子' without mentioning magnitude/abs or the negative signed value
                mentions_neg = (neg_str in norm) or (f"-{m_val:.1f}" in norm) or ("负值" in raw) or ("为负" in raw)
                mentions_abs = bool(re.search(r"(?:幅值|绝对值|\|1\s*[-−]\s*2)", raw))
                if (not mentions_neg) and (not mentions_abs):
                    if re.search(rf"收缩因子[^。；，,]{{0,10}}(?:=|等于|为|降至|降到|变为)\s*{re.escape(m_str)}(?![.\d])", norm):
                        viols.append(f"signed_contraction_factor_sign_omitted:{field_name}:signed={neg_str},mag={m_str}")

        # Verify target evaluations (e.g. concrete finite-difference intervals Δt=1 -> -12, Δt=0.1 -> -8.4, inst -> -8)
        # Enforce completeness on actual Q&A / interactive turns (not generic "讲解第 N 页" slide overviews)
        is_overview_turn = str(rep_dict.get("question") or "").strip().startswith("讲解第")
        if target_evals and not is_overview_turn:
            norm_nums: list[float] = []
            for nm in re.findall(r"-?\d+(?:\.\d+)?", norm):
                try:
                    norm_nums.append(float(nm))
                except ValueError:
                    pass
            te_missing: list[str] = []
            for te in target_evals:
                lbl = str(te.get("label") or "")
                ev = float(te.get("exact_value", 0.0))
                # Require concrete finite-difference average velocity & instantaneous velocity values to be grounded!
                is_rate_target = ("平均速度" in lbl) or ("瞬时速度" in lbl) or ("平均变化率" in lbl) or ("瞬时变化率" in lbl)
                if not is_rate_target:
                    continue
                tol = max(0.06, 0.015 * abs(ev))
                if not any(abs(nv - ev) <= tol for nv in norm_nums):
                    te_missing.append(f"{lbl}={te.get('display_value')}")
            if te_missing:
                details["missing_target_evaluations"] = te_missing
                for tm in te_missing:
                    viols.append(f"missing_target_evaluation_value:{field_name}:{tm}")

    dedup = list(dict.fromkeys(viols))
    details["passed"] = (len(dedup) == 0)
    details["violations"] = dedup
    return len(dedup) == 0, details, dedup


def validate_question_bridge_gate(
    *,
    director_need_bridge: bool,
    bridge_text: str,
    measured_dur_s: float,
    target_dur_s: float = 3.0,
    min_dur_s: float = 2.0,
    max_dur_s: float = 4.0,
    question: str = "",
    answer_preview_text: str = "",
    asr_text: str = "",
    domain: str = "",
) -> StageGateReport:
    """Strict gate for agent-decided teacher question-acknowledgement bridges (measured duration 2-4s, no filler/spoilers)."""
    if not director_need_bridge:
        return StageGateReport(
            stage="question_bridge_gate",
            passed=True,
            checks={"director_need_bridge": False, "skipped": True},
            violations=[],
        )

    viols: list[str] = []
    txt = str(bridge_text or "").strip()
    checks: dict[str, Any] = {
        "director_need_bridge": True,
        "bridge_text": txt,
        "measured_dur_s": round(float(measured_dur_s), 3),
        "target_dur_s": round(float(target_dur_s), 3),
        "allowed_range_s": [min_dur_s, max_dur_s],
    }

    if not txt:
        viols.append("empty_question_bridge_text")
    if measured_dur_s < min_dur_s - 0.05:
        viols.append(f"question_bridge_too_short:{measured_dur_s:.2f}s<{min_dur_s:.1f}s")
    if measured_dur_s > max_dur_s + 0.05:
        viols.append(f"question_bridge_too_long:{measured_dur_s:.2f}s>{max_dur_s:.1f}s")

    # Block empty filler / flattery openers
    filler_pats = ("好问题", "这个问题很好", "问得很好", "问到了核心", "非常好的问题", "非常棒的问题")
    for fp in filler_pats:
        if fp in txt:
            viols.append(f"question_bridge_filler:{fp}")
    if re.match(r"^(?:好[，,。!！]|行[，,。!！]|嗯[，,。!！])", txt):
        viols.append("question_bridge_filler_opener")

    # Block consecutive duplicate phrases
    for dh in _find_duplicate_zh_phrases(txt):
        viols.append(f"question_bridge_duplicate_phrase:{dh}")

    # Block premature answer spoilers (giving away conclusions or new computed results before the board runs)
    spoiler_pats = (
        r"(?:定向(?:已经|发生)?(?:了)?(?:反转|翻转)|保持定向|依然可逆|变为奇异)",
        r"(?:面积(?:放大|缩小|增大|减小)(?:到|至|了)?\s*\d)",
        r"(?:最终|最后)?(?:会|将|已经|仍)(?:稳定|发散|归零|激活|不激活)",
        r"(?:等于|结果为|变为|算得|算出)\s*-?\d+(?:\.\d+)?",
    )
    for sp in spoiler_pats:
        if re.search(sp, txt):
            viols.append(f"question_bridge_premature_spoiler:{sp[:36]}")
            break

    # Block numbers from the answer that were NOT present in the student's question
    q_nums = set(re.findall(r"-?\d+(?:\.\d+)?", str(question or "")))
    b_nums = re.findall(r"-?\d+(?:\.\d+)?", txt)
    a_nums = set(re.findall(r"-?\d+(?:\.\d+)?", str(answer_preview_text or "")))
    leaked_ans_nums = [n for n in b_nums if (n in a_nums) and (n not in q_nums)]
    if leaked_ans_nums:
        viols.append(f"question_bridge_leaks_answer_numbers:{','.join(leaked_ans_nums)}")

    # Pre-TTS symbol pronunciation hygiene
    from smartcourse.contracts.projector import audit_tts_pronunciation_risks, tts_normalize

    br_tts = tts_normalize(txt)
    tts_ok, tts_issues = audit_tts_pronunciation_risks(br_tts, subtitle_text=txt, domain=domain)
    checks["tts_pronunciation"] = {"passed": tts_ok, "tts_text": br_tts, "issues": tts_issues}
    for ti in tts_issues:
        viols.append(f"question_bridge_tts_risk:{ti}")

    if asr_text.strip():
        checks["asr_text"] = asr_text.strip()[:120]
        if re.search(r"(?:[wW]\s*乘|也达|白叶塔|二1它)", asr_text):
            viols.append("question_bridge_asr_symbol_misread")

    return StageGateReport(
        stage="question_bridge_gate",
        passed=(len(viols) == 0),
        checks=checks,
        violations=list(dict.fromkeys(viols)),
    )


# ---------------------------------------------------------------------------
# Stage 2: Pedagogical & Mathematical Content Gate
# ---------------------------------------------------------------------------
def run_content_gate(
    *,
    question: str,
    slide_title: str,
    subtitle_text: str,
    spoken_text: str,
    projected_consistent: bool,
    parent_page: int | None = None,
    badge_text: str | None = None,
    allowed_course_corpus: str = "",
    extra_texts: dict[str, str] | None = None,
    delta_theta: dict[str, Any] | None = None,
    false_premise_detected: bool = False,
    false_premise_addressed: bool = True,
    theta_before: dict[str, Any] | None = None,
    theta_after: dict[str, Any] | None = None,
    derived_before: dict[str, Any] | None = None,
    derived_after: dict[str, Any] | None = None,
    regimes_before: dict[str, bool] | None = None,
    regimes_after: dict[str, bool] | None = None,
    requested_interventions: list[dict[str, Any]] | None = None,
    evaluated_scenarios: list[dict[str, Any]] | None = None,
    extra_computed_facts: dict[str, Any] | None = None,
    params_schema: dict[str, Any] | None = None,
    slide_equations: list[str] | None = None,
    slide_visual_relationships: list[str] | None = None,
    slide_body_texts: list[str] | None = None,
    semantic_report: Any | None = None,
    domain: str = "",
) -> StageGateReport:
    checks: dict[str, Any] = {}
    viols: list[str] = []

    q_ok = bool(str(question or "").strip())
    sub_ok = bool(str(subtitle_text or "").strip())
    spk_ok = bool(str(spoken_text or "").strip())
    checks["text_completeness"] = {"question": q_ok, "subtitle": sub_ok, "spoken": spk_ok}
    if not q_ok:
        viols.append("empty_question")
    if not sub_ok:
        viols.append("empty_subtitle_text")
    if not spk_ok:
        viols.append("empty_spoken_text")

    # Block raw internal markup, eval./dotted field names, or raw Markdown ** leaking into visible/audible outputs
    extra_blob = " ".join(str(v) for v in (extra_texts or {}).values())
    scan_blob = f"{question} {slide_title} {subtitle_text} {spoken_text} {extra_blob}"
    leaked_tokens = sorted(set(_INTERNAL_LEAK_RE.findall(scan_blob)))
    checks["no_internal_code_leak_in_speech"] = {"passed": len(leaked_tokens) == 0, "leaked_tokens": leaked_tokens}
    if leaked_tokens:
        viols.append(f"internal_code_token_leaked_in_speech:{','.join(leaked_tokens)}")

    checks["single_source_numeric_consistency"] = {"passed": bool(projected_consistent)}
    if not projected_consistent:
        viols.append("cross_modal_numeric_inconsistency")

    ok_badge, err_badge = validate_insert_page_badge(parent_page, badge_text)
    checks["insert_page_badge"] = {"passed": ok_badge, "parent_page": parent_page, "badge_text": badge_text}
    if not ok_badge and err_badge:
        viols.append(err_badge)

    if allowed_course_corpus:
        to_scan = {
            "slide_title": slide_title,
            "subtitle_text": subtitle_text,
            "spoken_text": spoken_text,
            **(extra_texts or {}),
        }
        ok_cc, cc_viols = check_cross_course_contamination(to_scan, allowed_course_corpus)
        checks["cross_course_contamination"] = {"passed": ok_cc, "hits": cc_viols}
        viols.extend(cc_viols)

    # Guard conceptual question against unrelated parameter mutation (catches V4 turn_08!)
    if delta_theta:
        from smartcourse.contracts.state_history import question_requests_parameter_intervention

        ok_pi, pi_reason = question_requests_parameter_intervention(question, params_schema, delta_theta)
        checks["conceptual_question_param_relevance"] = {"passed": ok_pi, "reason": pi_reason, "delta_theta": delta_theta}
        if not ok_pi:
            viols.append(f"unrelated_parameter_mutation_on_conceptual_question:{pi_reason}")

    # Guard weight-only change misattributed to threshold change
    if delta_theta and ("w" in delta_theta) and ("theta" not in delta_theta):
        bad_th_claim = any(k in subtitle_text or k in spoken_text for k in ("阈值调到", "阈值降到", "阈值改为", "阈值降为"))
        checks["delta_theta_attribution"] = {"passed": not bad_th_claim}
        if bad_th_claim:
            viols.append("weight_change_misattributed_to_threshold")

    if false_premise_detected and not false_premise_addressed:
        checks["false_premise_handling"] = {"passed": False}
        viols.append("false_premise_not_addressed_in_explanation")

    # Guard question-stated parameter targets against actual executed theta_after / evaluated_scenarios
    # (catches linalg a00=-2.2 vs -1.0, unexecuted x3=1 with delta_theta={}, unexecuted z_2=10 with delta_theta={}, and unexecuted TP=5!)
    if params_schema and theta_before is not None and theta_after is not None and question and not str(question).startswith("讲解第"):
        from smartcourse.contracts.state_history import (
            parse_composite_interventions,
            question_contains_numeric_intervention_request,
        )

        exp_targets = parse_composite_interventions(question, theta_before, params_schema)
        asks_num_change, asked_nums = question_contains_numeric_intervention_request(question)
        eff_delta = delta_theta or {k: theta_after[k] for k in theta_after if theta_before.get(k) != theta_after[k]}
        if asks_num_change and not eff_delta and not evaluated_scenarios:
            checks["numeric_intervention_executed"] = {"passed": False, "asked_targets": asked_nums, "delta_theta": eff_delta}
            viols.append(f"unexecuted_numeric_intervention_in_question:targets={asked_nums}")
        if exp_targets:
            exec_thetas: list[dict[str, Any]] = [
                sc.get("theta_after") or {} for sc in (evaluated_scenarios or []) if isinstance(sc, dict)
            ]
            if theta_after:
                exec_thetas.append(theta_after)

            def _vals_eq(v1: Any, v2: Any) -> bool:
                if isinstance(v1, list) and isinstance(v2, list) and len(v1) == len(v2):
                    return all(_vals_eq(a, b) for a, b in zip(v1, v2))
                if isinstance(v1, (int, float)) and isinstance(v2, (int, float)) and not isinstance(v1, bool) and not isinstance(v2, bool):
                    return abs(float(v1) - float(v2)) <= 1e-3
                return v1 == v2

            target_mismatches: list[str] = []
            for et in exp_targets:
                if not any(all(k in th_e and _vals_eq(th_e[k], v) for k, v in et.items()) for th_e in exec_thetas):
                    for k, v in et.items():
                        act_v = theta_after.get(k)
                        if not _vals_eq(act_v, v):
                            target_mismatches.append(f"{k}_expected_{v}_actual_{act_v}")
            checks["question_target_execution_alignment"] = {
                "passed": (len(target_mismatches) == 0),
                "expected_targets": exp_targets,
                "actual_theta_after": theta_after,
                "mismatches": target_mismatches,
            }
            for mm in target_mismatches:
                viols.append(f"question_target_param_mismatch:{mm}")

        # Guard stale live-state citations in question ("当前参数下...阈值1.0" when live theta_before is 0.4!)
        if "theta" in theta_before:
            m_cur_th = re.search(r"当前[^。？?]{0,36}?(?:阈值|θ|theta)\s*(?:为|等于|=|是)?\s*(-?\d+(?:\.\d+)?)", str(question), flags=re.IGNORECASE)
            if m_cur_th:
                q_th = float(m_cur_th.group(1))
                live_th = float(theta_before["theta"])
                if abs(q_th - live_th) > 1e-2:
                    checks["question_live_state_alignment"] = {"passed": False, "question_theta": q_th, "live_theta": live_th}
                    viols.append(f"question_stale_state_mismatch:theta_question_{q_th}_live_{live_th}")

    # Quantitative semantics verification on BOTH subtitle_text and spoken_text (inequalities, directions, state subjects, composite coverage)
    sem_sub_ok, sem_sub_det, sem_sub_v = verify_quantitative_semantics(
        text=subtitle_text,
        field_name="subtitle_text",
        question=question,
        extra_computed_facts=extra_computed_facts,
        theta_before=theta_before,
        theta_after=theta_after,
        derived_before=derived_before,
        derived_after=derived_after,
        regimes_before=regimes_before,
        regimes_after=regimes_after,
        requested_interventions=requested_interventions,
        evaluated_scenarios=evaluated_scenarios,
        params_schema=params_schema,
    )
    sem_spk_ok, sem_spk_det, sem_spk_v = verify_quantitative_semantics(
        text=spoken_text,
        field_name="spoken_text",
        question=question,
        extra_computed_facts=extra_computed_facts,
        theta_before=theta_before,
        theta_after=theta_after,
        derived_before=derived_before,
        derived_after=derived_after,
        regimes_before=regimes_before,
        regimes_after=regimes_after,
        requested_interventions=requested_interventions,
        evaluated_scenarios=evaluated_scenarios,
        params_schema=params_schema,
    )
    checks["quantitative_semantics_subtitle"] = sem_sub_det
    checks["quantitative_semantics_spoken"] = sem_spk_det
    viols.extend(sem_sub_v)
    viols.extend(sem_spk_v)

    # Original-slide formula algebraic equivalence, scalar/vector polarity & finite-increment vs derivative fidelity check (F08)
    ff_sub_ok, ff_sub_det, ff_sub_v = verify_slide_formula_fidelity(
        text=subtitle_text,
        slide_equations=slide_equations,
        slide_visual_relationships=slide_visual_relationships,
        slide_body_texts=slide_body_texts,
        field_name="subtitle_text",
    )
    ff_spk_ok, ff_spk_det, ff_spk_v = verify_slide_formula_fidelity(
        text=spoken_text,
        slide_equations=slide_equations,
        slide_visual_relationships=slide_visual_relationships,
        slide_body_texts=slide_body_texts,
        field_name="spoken_text",
    )
    checks["slide_formula_fidelity_subtitle"] = ff_sub_det
    checks["slide_formula_fidelity_spoken"] = ff_spk_det
    viols.extend(ff_sub_v)
    viols.extend(ff_spk_v)

    # Verify inline radical arithmetic & single-source kernel grounding on subtitle, spoken text, and bullets!
    eff_delta_cg = delta_theta or (
        {k: theta_after[k] for k in theta_after if (theta_before or {}).get(k) != theta_after[k]}
        if (theta_before and theta_after)
        else None
    )
    arith_viols = check_inline_radical_and_unexecuted_results(
        text=f"{subtitle_text} {extra_blob}",
        field_name="subtitle_text",
        question=question,
        delta_theta=eff_delta_cg,
        theta_before=theta_before,
        theta_after=theta_after,
        derived_before=derived_before,
        derived_after=derived_after,
        evaluated_scenarios=evaluated_scenarios,
    ) + check_inline_radical_and_unexecuted_results(
        text=spoken_text,
        field_name="spoken_text",
        question=question,
        delta_theta=eff_delta_cg,
        theta_before=theta_before,
        theta_after=theta_after,
        derived_before=derived_before,
        derived_after=derived_after,
        evaluated_scenarios=evaluated_scenarios,
    )
    checks["inline_arithmetic_and_execution_grounding"] = {"passed": len(arith_viols) == 0, "violations": arith_viols}
    viols.extend(arith_viols)

    # Structured semantic inference, rounding-vs-exact zero, target coverage, duplicate phrase & TTS pronunciation check
    si_sub_ok, si_sub_det, si_sub_v = verify_semantic_inferences_and_targets(
        text=f"{subtitle_text} {extra_blob}".strip(),
        field_name="subtitle_text",
        semantic_report=semantic_report,
        domain=domain,
        is_asr=False,
    )
    si_spk_ok, si_spk_det, si_spk_v = verify_semantic_inferences_and_targets(
        text=spoken_text,
        field_name="spoken_text",
        semantic_report=semantic_report,
        subtitle_text_for_tts=subtitle_text,
        domain=domain,
        is_asr=False,
    )
    checks["semantic_inferences_subtitle"] = si_sub_det
    checks["semantic_inferences_spoken"] = si_spk_det
    viols.extend(si_sub_v)
    viols.extend(si_spk_v)

    return StageGateReport(stage="content_gate", passed=(len(viols) == 0), checks=checks, violations=list(dict.fromkeys(viols)))


# ---------------------------------------------------------------------------
# Stage 3: Pre-Render Geometry, Style, Code & Prompt Gate
# ---------------------------------------------------------------------------
def _check_geometry_boxes(
    boxes_norm: dict[str, list[float]] | None,
    min_font_px: float | None = None,
    min_allowed_font_px: float = 13.0,
) -> tuple[bool, dict[str, Any], list[str]]:
    if not boxes_norm:
        return True, {"skipped": True}, []
    viols: list[str] = []
    overlaps: list[str] = []
    out_of_bounds: list[str] = []
    subtitle_overlap: list[str] = []

    items = list(boxes_norm.items())
    for eid, b in items:
        if len(b) != 4:
            viols.append(f"invalid_bbox_format:{eid}")
            continue
        x, y, w, h = [float(v) for v in b]
        if x < -0.005 or y < -0.005 or x + w > 1.005 or y + h > 1.005 or w <= 0.01 or h <= 0.01:
            out_of_bounds.append(eid)
        if y + h > 0.915:
            subtitle_overlap.append(eid)

    for i in range(len(items)):
        id1, b1 = items[i]
        if len(b1) != 4:
            continue
        x1, y1, w1, h1 = [float(v) for v in b1]
        for j in range(i + 1, len(items)):
            id2, b2 = items[j]
            if len(b2) != 4:
                continue
            x2, y2, w2, h2 = [float(v) for v in b2]
            ix = max(0.0, min(x1 + w1, x2 + w2) - max(x1, x2))
            iy = max(0.0, min(y1 + h1, y2 + h2) - max(y1, y2))
            inter = ix * iy
            min_area = max(1e-6, min(w1 * h1, w2 * h2))
            if inter / min_area > 0.04:
                overlaps.append(f"{id1}<->{id2}({inter/min_area:.2f})")

    if out_of_bounds:
        viols.append(f"geometry_out_of_bounds:{','.join(out_of_bounds)}")
    if subtitle_overlap:
        viols.append(f"geometry_overlaps_subtitle_band:{','.join(subtitle_overlap)}")
    if overlaps:
        viols.append(f"geometry_element_overlap:{','.join(overlaps)}")
    if min_font_px is not None and float(min_font_px) < min_allowed_font_px:
        viols.append(f"font_size_below_minimum:{min_font_px:.1f}px<{min_allowed_font_px:.1f}px")

    return (
        len(viols) == 0,
        {
            "element_count": len(items),
            "out_of_bounds": out_of_bounds,
            "subtitle_overlap": subtitle_overlap,
            "overlaps": overlaps,
            "min_font_px": min_font_px,
        },
        viols,
    )


def run_pre_render_gate_v2(
    *,
    frame_pngs: list[Path | str] | None = None,
    theme: DeckTheme | None = None,
    expect_subtitle: bool = False,
    boxes_norm: dict[str, list[float]] | None = None,
    min_font_px: float | None = None,
    manim_source: str | None = None,
    rule_engine: RuleEngine | None = None,
    gesture_phrases: list[dict[str, Any]] | None = None,
    gesture_dur_s: float = 0.0,
    student_prompt_text: str | None = None,
    screen_side: str = "viewer_left",
) -> StageGateReport:
    checks: dict[str, Any] = {}
    viols: list[str] = []
    refs: dict[str, str] = {}

    frames = [Path(p) for p in (frame_pngs or [])]
    if frames:
        for idx, fp in enumerate(frames):
            refs[f"keyframe_{idx}"] = str(fp)
            if not fp.is_file():
                viols.append(f"missing_pre_render_keyframe:{fp}")
                continue
            vg = run_pre_render_gate(
                frame_png=fp,
                theme=theme,
                expect_subtitle=expect_subtitle,
                manim_source=manim_source if idx == 0 else None,
                gesture_phrases=gesture_phrases if idx == 0 else None,
                gesture_dur_s=gesture_dur_s,
                student_prompt_text=student_prompt_text if idx == 0 else None,
                screen_side=screen_side,
            )
            checks[f"pixel_keyframe_{idx}"] = vg.checks
            viols.extend(vg.violations)
    else:
        # Still check manim/gesture/student prompt even when no frame provided
        vg = run_pre_render_gate(
            frame_png=None,
            theme=theme,
            expect_subtitle=False,
            manim_source=manim_source,
            gesture_phrases=gesture_phrases,
            gesture_dur_s=gesture_dur_s,
            student_prompt_text=student_prompt_text,
            screen_side=screen_side,
        )
        checks.update(vg.checks)
        viols.extend(vg.violations)

    ok_geo, geo_info, geo_viols = _check_geometry_boxes(boxes_norm, min_font_px=min_font_px)
    checks["geometry_and_typography"] = {"passed": ok_geo, **geo_info}
    viols.extend(geo_viols)

    if manim_source:
        syntax_ok = True
        syntax_err = ""
        try:
            ast.parse(manim_source)
        except SyntaxError as exc:
            syntax_ok = False
            syntax_err = f"line {exc.lineno}: {exc.msg}"
            viols.append(f"manim_syntax_error:{syntax_err}")
        re_eng = rule_engine or RuleEngine()
        rc = re_eng.check_code(manim_source)
        checks["manim_l3_rules"] = {"passed": syntax_ok and rc.passed, "syntax_err": syntax_err, "violations": rc.violations}
        for v in rc.violations:
            viols.append(f"rule_l3_{v['rule_id']}:{v['hint']}")

    return StageGateReport(stage="pre_render_gate", passed=(len(viols) == 0), checks=checks, violations=viols, artifact_refs=refs)


# ---------------------------------------------------------------------------
# Stage 4: Post-Render Actual Output Gate (Engine + Audio/ASR + Visual + Avatar)
# ---------------------------------------------------------------------------
def inspect_wav_energy(wav_path: Path | str) -> dict[str, Any]:
    wp = Path(wav_path)
    if not wp.is_file() or wp.stat().st_size <= 44:
        return {"exists": False, "duration_s": 0.0, "rms": 0.0, "audible": False}
    try:
        with wave.open(str(wp), "rb") as wf:
            n = wf.getnframes()
            sr = wf.getframerate()
            raw = wf.readframes(n)
        pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        dur = n / float(max(1, sr))
        rms = float(np.sqrt(np.mean(pcm * pcm))) if len(pcm) else 0.0
        return {"exists": True, "duration_s": round(dur, 3), "rms": round(rms, 5), "audible": (dur >= 0.30 and rms >= 0.002)}
    except Exception as exc:
        return {"exists": True, "duration_s": 0.0, "rms": 0.0, "audible": False, "error": str(exc)}


def run_post_render_gate(
    *,
    selected_engine: str,
    executed_engine: str,
    execution_status: str = "passed",
    scene_source: str = "primitive_template",
    rendered_frame_png: Path | str | None = None,
    rendered_video_mp4: Path | str | None = None,
    audio_wav: Path | str | None = None,
    expected_spoken_text: str = "",
    asr_result: dict[str, Any] | None = None,
    require_real_asr: bool = False,
    max_asr_cer: float = 0.55,
    vidu_result: dict[str, Any] | None = None,
    theme: DeckTheme | None = None,
    expect_subtitle_on_frame: bool = False,
    theta_before: dict[str, Any] | None = None,
    theta_after: dict[str, Any] | None = None,
    derived_before: dict[str, Any] | None = None,
    derived_after: dict[str, Any] | None = None,
    regimes_before: dict[str, bool] | None = None,
    regimes_after: dict[str, bool] | None = None,
    requested_interventions: list[dict[str, Any]] | None = None,
    evaluated_scenarios: list[dict[str, Any]] | None = None,
    manim_script_path: Path | str | None = None,
    question: str = "",
    extra_computed_facts: dict[str, Any] | None = None,
    student_audio_wav: Path | str | None = None,
    student_question_text: str = "",
    student_asr_result: dict[str, Any] | None = None,
    manim_layout_report: dict[str, Any] | None = None,
    rendered_extra_keyframes: list[Path | str] | None = None,
    is_orig_slide: bool = False,
    slide_equations: list[str] | None = None,
    slide_visual_relationships: list[str] | None = None,
    slide_body_texts: list[str] | None = None,
    semantic_report: Any | None = None,
    domain: str = "",
) -> StageGateReport:
    checks: dict[str, Any] = {}
    viols: list[str] = []
    refs: dict[str, str] = {}

    # 1. Strict engine fidelity — NEVER allow silent substitution!
    eng_match = (str(selected_engine) == str(executed_engine)) and (str(execution_status) == "passed")
    checks["engine_execution_fidelity"] = {
        "passed": eng_match,
        "selected_engine": selected_engine,
        "executed_engine": executed_engine,
        "scene_source": scene_source,
        "execution_status": execution_status,
    }
    if str(selected_engine) != str(executed_engine):
        viols.append(f"silent_engine_substitution_blocked:selected={selected_engine},executed={executed_engine}")
    if str(execution_status) != "passed":
        viols.append(f"engine_execution_failed:{selected_engine}:{execution_status}")

    # 2. Rendered visual output existence, actual ffprobe FPS/duration telemetry & pixel check
    if rendered_video_mp4 is not None:
        vp = Path(rendered_video_mp4)
        refs["rendered_video_mp4"] = str(vp)
        ok_v = vp.is_file() and vp.stat().st_size > 1024
        v_probe: dict[str, Any] = {"passed": ok_v, "size_bytes": vp.stat().st_size if vp.is_file() else 0}
        if ok_v:
            try:
                pr_v = subprocess.run(
                    ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,duration", "-of", "json", str(vp)],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                st_list = json.loads(pr_v.stdout).get("streams") or []
                if st_list:
                    st0 = st_list[0]
                    rf = str(st0.get("avg_frame_rate") or st0.get("r_frame_rate") or "0/1")
                    if "/" in rf:
                        num_s, den_s = rf.split("/", 1)
                        actual_fps = round(float(num_s) / max(1.0, float(den_s)), 2)
                    else:
                        actual_fps = round(float(rf), 2)
                    actual_vdur = round(float(st0.get("duration") or 0.0), 3)
                    v_probe.update(
                        {
                            "width": st0.get("width"),
                            "height": st0.get("height"),
                            "actual_fps": actual_fps,
                            "actual_dur_s": actual_vdur,
                        }
                    )
                    if actual_fps < 10.0:
                        viols.append(f"rendered_video_fps_too_low:{actual_fps}")
                    if actual_vdur < 0.8:
                        viols.append(f"rendered_video_duration_too_short:{actual_vdur}s")
            except Exception as exc_vp:
                v_probe["probe_error"] = str(exc_vp)
        checks["rendered_video_exists"] = v_probe
        if not ok_v:
            viols.append(f"missing_or_empty_rendered_video:{vp}")

    if rendered_frame_png is not None:
        fp = Path(rendered_frame_png)
        refs["rendered_frame_png"] = str(fp)
        if not fp.is_file():
            viols.append(f"missing_rendered_frame_png:{fp}")
        else:
            vg = run_pre_render_gate(
                frame_png=fp,
                theme=theme,
                expect_subtitle=expect_subtitle_on_frame,
                is_orig_slide=is_orig_slide,
            )
            checks["rendered_frame_pixel_audit"] = vg.checks
            viols.extend(vg.violations)

    if rendered_extra_keyframes:
        extra_audits: list[dict[str, Any]] = []
        for ek in rendered_extra_keyframes:
            ekp = Path(ek)
            if not ekp.is_file():
                viols.append(f"missing_extra_keyframe_png:{ekp}")
                continue
            vg_e = run_pre_render_gate(frame_png=ekp, theme=theme, expect_subtitle=False, is_orig_slide=is_orig_slide)
            # Intermediate buildup frames (start_frame / mid_frame) intentionally reveal primitives progressively,
            # so only flag completely blank frames (bg_ratio >= 0.998) while strictly enforcing missing-glyph tofu, occlusion, and clipping!
            bg_r = float((vg_e.checks.get("open_canvas_fidelity") or {}).get("bg_ratio", 0.0))
            eff_viols = [
                v for v in vg_e.violations
                if not (v.startswith("underpopulated_nearly_empty_slide:") and bg_r < 0.998)
            ]
            extra_audits.append({"frame": ekp.name, "passed": len(eff_viols) == 0, "bg_ratio": bg_r, "violations": eff_viols})
            for ev in eff_viols:
                viols.append(f"extra_keyframe({ekp.name}):{ev}")
        checks["rendered_extra_keyframes_audit"] = {
            "count": len(extra_audits),
            "passed": all(a["passed"] for a in extra_audits) if extra_audits else True,
            "frames": extra_audits,
        }

    # 3. Actual audio track & REAL ASR verification (no raw script substitution!)
    if audio_wav is not None:
        refs["audio_wav"] = str(audio_wav)
        aud = inspect_wav_energy(audio_wav)
        checks["audio_energy"] = aud
        if not aud.get("audible"):
            viols.append(f"audio_missing_or_silent:exists={aud.get('exists')},dur={aud.get('duration_s')},rms={aud.get('rms')}")

    if require_real_asr or asr_result is not None:
        ar = asr_result or {}
        backend = str(ar.get("backend", "missing"))
        asr_ok = bool(ar.get("ok", False))
        asr_text = str(ar.get("text", "")).strip()
        is_fake = backend in ("missing", "unavailable", "raw_script_stub", "script_copy")
        cer = None
        if asr_ok and expected_spoken_text.strip():
            from smartcourse.renderers.asr_offline import char_error_rate

            cer = char_error_rate(expected_spoken_text, asr_text)
        checks["real_asr_audit"] = {
            "passed": (asr_ok and not is_fake and (cer is None or cer <= max_asr_cer)),
            "backend": backend,
            "asr_text": asr_text[:120],
            "cer": cer,
            "max_asr_cer": max_asr_cer,
        }
        if not asr_ok or is_fake or not asr_text:
            viols.append(f"real_asr_unavailable_or_failed:backend={backend}")
        else:
            if cer is not None and cer > max_asr_cer:
                viols.append(f"asr_cer_too_high:{cer:.3f}>{max_asr_cer:.2f}")
            # Verify quantitative semantics directly on ACTUAL transcribed audio (SenseVoice ASR)!
            asr_sem_ok, asr_sem_det, asr_sem_v = verify_quantitative_semantics(
                text=asr_text,
                field_name="asr_text",
                question=question,
                extra_computed_facts=extra_computed_facts,
                theta_before=theta_before,
                theta_after=theta_after,
                derived_before=derived_before,
                derived_after=derived_after,
                regimes_before=regimes_before,
                regimes_after=regimes_after,
                requested_interventions=requested_interventions,
                evaluated_scenarios=evaluated_scenarios,
            )
            checks["asr_quantitative_semantics"] = asr_sem_det
            viols.extend(asr_sem_v)
            if slide_equations or slide_visual_relationships or slide_body_texts:
                asr_ff_ok, asr_ff_det, asr_ff_v = verify_slide_formula_fidelity(
                    text=asr_text,
                    slide_equations=slide_equations,
                    slide_visual_relationships=slide_visual_relationships,
                    slide_body_texts=slide_body_texts,
                    field_name="asr_text",
                )
                checks["asr_slide_formula_fidelity"] = asr_ff_det
                viols.extend(asr_ff_v)
            asr_leaks = sorted(set(_INTERNAL_LEAK_RE.findall(asr_text)))
            if asr_leaks:
                checks["asr_no_internal_leak"] = {"passed": False, "leaked_tokens": asr_leaks}
                viols.append(f"internal_code_token_leaked_in_asr:{','.join(asr_leaks)}")
            eff_dth = (
                {k: theta_after[k] for k in (theta_after or {}) if (theta_before or {}).get(k) != theta_after[k]}
                if (theta_before and theta_after)
                else None
            )
            asr_arith_v = check_inline_radical_and_unexecuted_results(
                text=asr_text,
                field_name="asr_text",
                question=question,
                delta_theta=eff_dth,
                theta_before=theta_before,
                theta_after=theta_after,
                derived_before=derived_before,
                derived_after=derived_after,
                evaluated_scenarios=evaluated_scenarios,
            )
            if asr_arith_v:
                checks["asr_inline_arithmetic_and_grounding"] = {"passed": False, "violations": asr_arith_v}
                viols.extend(asr_arith_v)
            asr_si_ok, asr_si_det, asr_si_v = verify_semantic_inferences_and_targets(
                text=asr_text,
                field_name="asr_text",
                semantic_report=semantic_report,
                subtitle_text_for_tts=expected_spoken_text,
                domain=domain,
                is_asr=True,
            )
            checks["asr_semantic_inferences_and_pronunciation"] = asr_si_det
            viols.extend(asr_si_v)

    # 3a. Student question audio completeness audit (when follow-up question voice was synthesized)
    if student_audio_wav is not None:
        refs["student_audio_wav"] = str(student_audio_wav)
        s_aud = inspect_wav_energy(student_audio_wav)
        checks["student_audio_energy"] = s_aud
        if not s_aud.get("audible"):
            viols.append(f"student_audio_missing_or_silent:{student_audio_wav}")
        if require_real_asr or student_asr_result is not None:
            sar = student_asr_result or {}
            s_ok = bool(sar.get("ok", False))
            s_txt = str(sar.get("text", "")).strip()
            s_bk = str(sar.get("backend", "missing"))
            s_cer = None
            if s_ok and student_question_text.strip():
                from smartcourse.renderers.asr_offline import char_error_rate

                s_cer = char_error_rate(student_question_text, s_txt)
            checks["student_real_asr_audit"] = {
                "passed": (s_ok and bool(s_txt) and (s_cer is None or s_cer <= max_asr_cer)),
                "backend": s_bk,
                "asr_text": s_txt[:120],
                "cer": s_cer,
            }
            if not s_ok or not s_txt:
                viols.append(f"student_real_asr_failed:backend={s_bk}")
            elif s_cer is not None and s_cer > max_asr_cer:
                viols.append(f"student_asr_cer_too_high:{s_cer:.3f}>{max_asr_cer:.2f}")

    # 3b. Verify custom Manim script text (when executed) has no quantitative contradiction & embeds actual computed values
    if manim_script_path and Path(manim_script_path).is_file():
        msrc = Path(manim_script_path).read_text(encoding="utf-8", errors="ignore")
        # Extract literal strings from Manim Text(...) calls for semantic verification
        manim_literals = "。".join(re.findall(r"Text\(\s*[rf]?['\"]([^'\"]{3,140})['\"]", msrc))
        if manim_literals:
            m_sem_ok, m_sem_det, m_sem_v = verify_quantitative_semantics(
                text=manim_literals,
                field_name="manim_animation_text",
                theta_before=theta_before,
                theta_after=theta_after,
                derived_before=derived_before,
                derived_after=derived_after,
                regimes_before=regimes_before,
                regimes_after=regimes_after,
                requested_interventions=requested_interventions,
                evaluated_scenarios=evaluated_scenarios,
            )
            eff_dth_m = (
                {k: theta_after[k] for k in (theta_after or {}) if (theta_before or {}).get(k) != theta_after[k]}
                if (theta_before and theta_after)
                else None
            )
            m_arith_v = check_inline_radical_and_unexecuted_results(
                text=manim_literals,
                field_name="manim_animation_text",
                question=question,
                delta_theta=eff_dth_m,
                theta_before=theta_before,
                theta_after=theta_after,
                derived_before=derived_before,
                derived_after=derived_after,
                evaluated_scenarios=evaluated_scenarios,
            )
            checks["manim_quantitative_semantics"] = {**m_sem_det, "arith_violations": m_arith_v}
            viols.extend(m_sem_v + m_arith_v)

    # 3c. Manim runtime leaf-mobject geometry, clipping, chrome, axes & raw-code audit
    if selected_engine == "manim" and manim_layout_report is not None:
        l_ok = bool(manim_layout_report.get("passed", False))
        checks["manim_leaf_layout_audit"] = manim_layout_report
        if not l_ok:
            for lv in manim_layout_report.get("violations", []) or ["manim_leaf_layout_audit_failed"]:
                viols.append(f"manim_layout:{lv}")

    # 4. Vidu post-render avatar gaze stability + direction + anti-stiffness
    if selected_engine == "vidu":
        if not vidu_result or not vidu_result.get("ok", False):
            viols.append("vidu_generation_failed_or_missing")
            checks["vidu_post_audit"] = {"passed": False}
        else:
            vpg = run_vidu_post_gate(vidu_result)
            checks["vidu_post_audit"] = vpg.to_dict()
            viols.extend(vpg.violations)

    return StageGateReport(stage="post_render_gate", passed=(len(viols) == 0), checks=checks, violations=viols, artifact_refs=refs)


# ---------------------------------------------------------------------------
# Stage 5: Final Package & Completeness Gate
# ---------------------------------------------------------------------------
def run_final_package_gate(
    *,
    session_dir: Path | str,
    expected_turn_count: int | None = None,
    expected_slide_numbers: list[int] | None = None,
    require_mp4: bool = True,
    require_html: bool = True,
    allowed_course_corpus: str = "",
    required_turn_gates: tuple[str, ...] = ("content_gate.json", "pre_render_gate.json", "post_render_gate.json"),
    forbid_fallback: bool = False,
) -> StageGateReport:
    sdir = Path(session_dir)
    checks: dict[str, Any] = {}
    viols: list[str] = []
    refs: dict[str, str] = {"session_dir": str(sdir)}

    if not sdir.is_dir():
        viols.append(f"missing_session_dir:{sdir}")
        return StageGateReport(stage="final_package_gate", passed=False, checks=checks, violations=viols, artifact_refs=refs)

    turn_dirs = sorted(p for p in sdir.glob("turn_*") if p.is_dir())
    checks["turn_directories"] = {"count": len(turn_dirs), "expected": expected_turn_count}
    if not turn_dirs:
        viols.append("empty_session_no_turn_directories")
    if expected_turn_count is not None and len(turn_dirs) < expected_turn_count:
        viols.append(f"incomplete_turn_count:{len(turn_dirs)}<{expected_turn_count}")

    covered_slides: set[int] = set()
    main_slide_sequence: list[int] = []
    seen_subtitles_by_question: dict[str, tuple[str, str]] = {}
    per_turn_gate_ok: dict[str, Any] = {}
    for td in turn_dirs:
        t_issues: list[str] = []
        art_p = td / "artifact.json"
        if not art_p.is_file() or art_p.stat().st_size < 10:
            t_issues.append("missing_artifact_json")
        else:
            art = json.loads(art_p.read_text(encoding="utf-8"))
            pg = art.get("parent_page")
            is_ins = bool(art.get("is_insert", False))
            if isinstance(pg, int):
                covered_slides.add(pg)
                if not is_ins:
                    if not main_slide_sequence or main_slide_sequence[-1] != pg:
                        main_slide_sequence.append(pg)
            for p_extra in art.get("covered_pages", []) or []:
                if isinstance(p_extra, int):
                    covered_slides.add(p_extra)
            sub_txt = str(art.get("subtitle_text", "")).strip()
            q_txt = str(art.get("question", "")).strip()
            if not sub_txt:
                t_issues.append("empty_turn_subtitle")
            elif len(sub_txt) >= 18:
                prev_pair = seen_subtitles_by_question.get(sub_txt)
                if prev_pair is not None and prev_pair[1] != q_txt:
                    t_issues.append(f"duplicate_verbatim_subtitle_for_distinct_questions:same_as_{prev_pair[0]}")
                else:
                    seen_subtitles_by_question[sub_txt] = (td.name, q_txt)
            rframes = art.get("rendered_frame_paths") or []
            if not rframes or not any(Path(str(fp)).is_file() for fp in rframes):
                t_issues.append("missing_rendered_frame_output")
            if forbid_fallback and float((art.get("metrics_runtime") or {}).get("fallback_used", 0.0)) > 0.0:
                t_issues.append("unauthorized_fallback_used")

        for gf in required_turn_gates:
            gp = td / gf
            if not gp.is_file() or gp.stat().st_size < 10:
                t_issues.append(f"missing_or_empty_{gf}")
            else:
                try:
                    gd = json.loads(gp.read_text(encoding="utf-8"))
                    if not isinstance(gd, dict) or not gd.get("passed", False):
                        t_issues.append(f"failed_{gf}")
                except json.JSONDecodeError:
                    t_issues.append(f"corrupt_{gf}")

        per_turn_gate_ok[td.name] = {"passed": len(t_issues) == 0, "issues": t_issues}
        for iss in t_issues:
            viols.append(f"{td.name}:{iss}")

    checks["turn_gates"] = per_turn_gate_ok

    if expected_slide_numbers:
        missing_slides = sorted(set(expected_slide_numbers) - covered_slides)
        order_ok = (main_slide_sequence == list(expected_slide_numbers)) or (not main_slide_sequence and not missing_slides)
        checks["slide_coverage"] = {
            "expected": list(expected_slide_numbers),
            "covered": sorted(covered_slides),
            "main_slide_sequence": main_slide_sequence,
            "order_matches_pptx": order_ok,
            "missing": missing_slides,
        }
        if missing_slides:
            viols.append(f"missing_slide_coverage:{missing_slides}")
        if main_slide_sequence and main_slide_sequence != list(expected_slide_numbers):
            viols.append(f"slide_presentation_order_mismatch:actual={main_slide_sequence},expected={list(expected_slide_numbers)}")

    if require_mp4:
        mp4 = sdir / "final_lecture.mp4"
        refs["final_mp4"] = str(mp4)
        if not mp4.is_file() or mp4.stat().st_size < 10000:
            viols.append(f"missing_or_tiny_final_mp4:{mp4}")
            checks["final_mp4"] = {"passed": False}
        else:
            try:
                pr = subprocess.run(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate,avg_frame_rate,duration", "-of", "json", str(mp4)],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                pd = json.loads(pr.stdout)
                v_st = next((s for s in pd.get("streams", []) if s.get("codec_type") == "video"), {})
                a_st = next((s for s in pd.get("streams", []) if s.get("codec_type") == "audio"), {})
                vd = float(v_st.get("duration") or pd.get("format", {}).get("duration") or 0.0)
                ad = float(a_st.get("duration") or 0.0)
                av_diff = abs(vd - ad)
                rf_m = str(v_st.get("avg_frame_rate") or v_st.get("r_frame_rate") or "0/1")
                if "/" in rf_m:
                    nm, dm = rf_m.split("/", 1)
                    actual_mp4_fps = round(float(nm) / max(1.0, float(dm)), 2)
                else:
                    actual_mp4_fps = round(float(rf_m), 2)
                ok_mp4 = (vd >= 2.0 and ad >= 2.0 and av_diff <= 0.65 and actual_mp4_fps >= 12.0)
                checks["final_mp4"] = {
                    "passed": ok_mp4,
                    "width": v_st.get("width"),
                    "height": v_st.get("height"),
                    "actual_fps": actual_mp4_fps,
                    "video_dur_s": round(vd, 2),
                    "audio_dur_s": round(ad, 2),
                    "av_diff_s": round(av_diff, 3),
                }
                if not ok_mp4:
                    viols.append(f"final_mp4_av_invalid:v={vd:.2f}s,a={ad:.2f}s,diff={av_diff:.3f}s,fps={actual_mp4_fps}")
            except Exception as exc:
                checks["final_mp4"] = {"passed": False, "error": str(exc)}
                viols.append(f"ffprobe_failed:{exc}")
            # Verify actual composed MP4 timeline covers every expected original slide in presentation order with audio!
            tl_p = sdir / "final_lecture_timeline.json"
            if tl_p.is_file():
                try:
                    tl_d_all = json.loads(tl_p.read_text(encoding="utf-8"))
                    segs_all = tl_d_all.get("segments") or []
                    studio_dur = round(sum(float(s.get("dur_s", 0.0)) for s in segs_all if s.get("kind") == "studio"), 3)
                    studio_cnt = sum(1 for s in segs_all if s.get("kind") == "studio")
                    tot_tl_dur = round(
                        float(checks.get("final_mp4", {}).get("video_dur_s") or sum(float(s.get("dur_s", 0.0)) for s in segs_all)),
                        3,
                    )
                    checks["actual_video_avatar_telemetry"] = {
                        "actual_video_dur_s": tot_tl_dur,
                        "actual_studio_avatar_dur_s": studio_dur,
                        "actual_studio_segment_count": studio_cnt,
                        "actual_avatar_ratio_pct": round(100.0 * studio_dur / max(tot_tl_dur, 1e-6), 2),
                    }
                except Exception:
                    pass
            if expected_slide_numbers:
                if not tl_p.is_file():
                    checks["mp4_slide_timeline"] = {"passed": False, "reason": "missing_final_lecture_timeline_json"}
                    viols.append("missing_final_lecture_timeline_json")
                else:
                    tl_d = json.loads(tl_p.read_text(encoding="utf-8"))
                    tl_main_seq: list[int] = []
                    short_slides: list[int] = []
                    for seg in tl_d.get("segments", []):
                        pg_s = seg.get("parent_page")
                        if isinstance(pg_s, int) and not seg.get("is_insert", False) and seg.get("kind") in ("slide", "studio"):
                            if not tl_main_seq or tl_main_seq[-1] != pg_s:
                                tl_main_seq.append(pg_s)
                            if float(seg.get("dur_s", 0.0)) < 1.5 or not seg.get("has_audio", False):
                                short_slides.append(pg_s)
                    tl_ok = (tl_main_seq == list(expected_slide_numbers)) and (len(short_slides) == 0)
                    checks["mp4_slide_timeline"] = {
                        "passed": tl_ok,
                        "expected_order": list(expected_slide_numbers),
                        "mp4_main_slide_order": tl_main_seq,
                        "short_or_silent_slides": short_slides,
                    }
                    if tl_main_seq != list(expected_slide_numbers):
                        viols.append(f"mp4_timeline_order_mismatch:actual={tl_main_seq},expected={list(expected_slide_numbers)}")
                    if short_slides:
                        viols.append(f"mp4_timeline_short_or_silent_slides:{short_slides}")
            # Sample actual final encoded MP4 pixels across every slide segment and block any crossed-box missing glyph (☒)!
            if tl_p.is_file() and mp4.is_file():
                try:
                    from smartcourse.runtime.visual_gate import check_missing_glyph_boxes_png

                    tl_d_g = json.loads(tl_p.read_text(encoding="utf-8"))
                    audit_dir = sdir / "_final_mp4_glyph_audit"
                    audit_dir.mkdir(parents=True, exist_ok=True)
                    checked_segs = 0
                    total_boxes = 0
                    failed_segs: list[dict[str, Any]] = []
                    for seg in tl_d_g.get("segments", []):
                        if seg.get("kind") != "slide":
                            continue
                        t0_s = float(seg.get("start_s", 0.0))
                        dur_s = float(seg.get("dur_s", 0.0))
                        if dur_s < 0.5:
                            continue
                        sample_ts = max(t0_s, t0_s + dur_s - min(0.35, 0.10 * dur_s))
                        f_out = audit_dir / f"seg_{int(seg.get('seg_idx', checked_segs)):02d}_p{str(seg.get('badge_text', '')).replace('+', 'p')}.png"
                        subprocess.run(
                            ["ffmpeg", "-y", "-v", "error", "-ss", f"{sample_ts:.2f}", "-i", str(mp4), "-frames:v", "1", str(f_out)],
                            check=True,
                            stdin=subprocess.DEVNULL,
                        )
                        checked_segs += 1
                        ok_g, det_g, _ = check_missing_glyph_boxes_png(f_out)
                        if not ok_g:
                            cnt_g = int(det_g.get("crossed_box_count", 0))
                            total_boxes += cnt_g
                            failed_segs.append(
                                {
                                    "seg_idx": seg.get("seg_idx"),
                                    "badge": seg.get("badge_text"),
                                    "ts_s": round(sample_ts, 2),
                                    "crossed_box_count": cnt_g,
                                    "boxes": det_g.get("boxes", [])[:4],
                                }
                            )
                            viols.append(
                                f"final_mp4_missing_glyph_boxes:seg_{seg.get('seg_idx')}(badge={seg.get('badge_text')},ts={sample_ts:.2f}s):count={cnt_g}"
                            )
                    checks["final_mp4_missing_glyph_audit"] = {
                        "passed": len(failed_segs) == 0,
                        "checked_segments": checked_segs,
                        "total_crossed_boxes": total_boxes,
                        "failed_segments": failed_segs,
                    }
                except Exception as exc_g:
                    checks["final_mp4_missing_glyph_audit"] = {"passed": False, "error": str(exc_g)}
                    viols.append(f"final_mp4_glyph_audit_failed:{exc_g}")

    if require_html:
        hp = sdir / "interactive_deck.html"
        refs["interactive_html"] = str(hp)
        ok_h = hp.is_file() and hp.stat().st_size > 1000
        checks["interactive_html"] = {"passed": ok_h, "size_bytes": hp.stat().st_size if hp.is_file() else 0}
        if not ok_h:
            viols.append(f"missing_or_empty_interactive_html:{hp}")
        elif allowed_course_corpus:
            h_txt = hp.read_text(encoding="utf-8", errors="ignore")
            ok_cc, cc_v = check_cross_course_contamination({"interactive_html": h_txt}, allowed_course_corpus)
            checks["html_cross_course_clean"] = {"passed": ok_cc, "hits": cc_v}
            viols.extend(cc_v)

    return StageGateReport(stage="final_package_gate", passed=(len(viols) == 0), checks=checks, violations=viols, artifact_refs=refs)
