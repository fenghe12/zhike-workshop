"""Deterministic single-source 4-way projection: vis, sub, tts, and quiz."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from smartcourse.schemas.models import ExecutableStateModule, MathLevel

_DIGIT_ZH = {
    "0": "零",
    "1": "一",
    "2": "二",
    "3": "三",
    "4": "四",
    "5": "五",
    "6": "六",
    "7": "七",
    "8": "八",
    "9": "九",
}


def format_slot_value(value: Any, precision: int = 2) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if abs(value) < 1e-12:
            return "0.0"
        if abs(value - round(value)) < 1e-9:
            return f"{0.0 if abs(value) < 1e-9 else value:.1f}"
        if abs(value) < 1e-6:
            return f"{value:.3e}"
        # Preserve critical significant digits up to 8 decimals so small non-zero results
        # (e.g. 0.0001152 or 0.5015 or -0.0015) NEVER round silently to 0.0 or contradict >= decisions!
        eff_p = max(1, int(precision))
        formatted = f"{value:.{eff_p}f}"
        while eff_p < 8 and (abs(value - float(formatted)) > max(1e-9, 1e-5 * abs(value)) or float(formatted) == 0.0):
            eff_p += 1
            formatted = f"{value:.{eff_p}f}"
        formatted = formatted.rstrip("0").rstrip(".")
        if formatted in ("-0", "-0.0", "0"):
            return "0.0"
        return formatted if "." in formatted else f"{formatted}.0"
    if isinstance(value, list):
        return "[" + ", ".join(format_slot_value(x, precision) for x in value) + "]"
    return str(value)


def resolve_template(template: str, derived_d: dict[str, Any], regimes_r: dict[str, Any]) -> str:
    """Substitute {{D.key}}, {{R.key}}, and shorthand {{key}} placeholders deterministically."""
    def _repl(match: re.Match[str]) -> str:
        ns, key = match.group(1), match.group(2)
        if ns == "D":
            if key not in derived_d:
                raise KeyError(f"Template slot D.{key} missing from derived_d")
            return format_slot_value(derived_d[key])
        if ns == "R":
            if key not in regimes_r:
                raise KeyError(f"Template slot R.{key} missing from regimes_r")
            return format_slot_value(regimes_r[key])
        raise KeyError(f"Unsupported template namespace: {ns}")

    out = re.sub(r"\{\{\s*(D|R)\.([A-Za-z0-9_.\-]+)\s*\}\}", _repl, template)

    # Also expand shorthand {{key}} when LLM omits the D./R. prefix for a valid state key
    def _repl_short(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in derived_d:
            return format_slot_value(derived_d[key])
        if f"eval.{key}" in derived_d:
            return format_slot_value(derived_d[f"eval.{key}"])
        if key in regimes_r:
            return format_slot_value(regimes_r[key])
        return match.group(0)

    return re.sub(r"\{\{\s*([A-Za-z0-9_.\-]+)\s*\}\}", _repl_short, out)


def _int_to_zh(num: int) -> str:
    """Convert non-negative integer into natural Chinese spoken numeral."""
    if num == 0:
        return "零"
    if num < 10:
        return _DIGIT_ZH[str(num)]
    if num < 20:
        return "十" if num == 10 else "十" + _DIGIT_ZH[str(num - 10)]
    if num < 100:
        tens, ones = divmod(num, 10)
        return _DIGIT_ZH[str(tens)] + "十" + (_DIGIT_ZH[str(ones)] if ones else "")
    if num < 1000:
        h, rem = divmod(num, 100)
        if rem == 0:
            return _DIGIT_ZH[str(h)] + "百"
        if rem < 10:
            return _DIGIT_ZH[str(h)] + "百零" + _DIGIT_ZH[str(rem)]
        if rem < 20:
            return _DIGIT_ZH[str(h)] + "百一" + _int_to_zh(rem)
        return _DIGIT_ZH[str(h)] + "百" + _int_to_zh(rem)
    return "".join(_DIGIT_ZH.get(c, c) for c in str(num))


def _zh_int_to_val(zh: str) -> int | None:
    rev = {v: int(k) for k, v in _DIGIT_ZH.items()}
    s = zh.strip()
    if not s:
        return None
    if all(ch in rev for ch in s):
        val = 0
        for ch in s:
            val = val * 10 + rev[ch]
        return val
    total = 0
    cur = 0
    units = {"十": 10, "百": 100, "千": 1000}
    for ch in s:
        if ch in rev:
            cur = rev[ch]
        elif ch in units:
            u = units[ch]
            total += (cur if cur != 0 else 1) * u
            cur = 0
        else:
            return None
    return total + cur


def tts_normalize(text: str) -> str:
    """Convert formula symbols, units, differentials, binary subtraction, decimals, and integers into natural Chinese TTS text."""
    t = str(text or "")
    # Strip raw LaTeX dollar wrappers and normalize Unicode subscript digits before symbol expansion
    t = re.sub(r"\$([^$\n]{1,40})\$", r"\1", t).replace("$", "")
    t = t.translate(str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789"))
    # Expand combining macrons (e.g. v̄_x -> 平均 vx, v̄ -> 平均 v) and strip unsupported vector hats
    t = re.sub(r"([A-Za-z])\u0304(?:_([A-Za-z0-9]+))?", lambda m: f"平均 {m.group(1)}{m.group(2) or ''}", t)
    t = t.replace("\u0304", "")
    t = t.translate(str.maketrans("îĵĉĝĥŝŵŷ", "ijcghswy")).replace("\u0302", "").replace("\u20d7", "")
    t = t.replace("M-P", "M P")
    t = re.sub(
        r"(?:作业|习题|例题|第)[^，。；]{0,24}",
        lambda m: re.sub(r"(\d+)\s*[-－]\s*(\d+)", r"\1杠\2", m.group(0)),
        t,
    )
    # Optimal-point star notation (e.g. w*, x*, θ*) MUST be handled BEFORE '*' -> '乘' so w* never reads as 'w乘'!
    t = re.sub(r"([A-Za-zθω])\s*\^\s*\{?\*\}?|([A-Za-zθω])\*(?![A-Za-z0-9])", lambda m: f"{m.group(1) or m.group(2)}星", t)
    # Determinant & function-call idioms before generic parenthesis replacement
    t = re.sub(r"\|\s*det\s*\(\s*([A-Za-z]+)\s*\)\s*\|", r"矩阵 \1 的行列式绝对值", t, flags=re.IGNORECASE)
    t = re.sub(r"(?<![A-Za-z])det\s*\(\s*([A-Za-z]+)\s*\)", r"矩阵 \1 的行列式", t, flags=re.IGNORECASE)
    t = re.sub(r"(?<![A-Za-z])tr\s*\(\s*([A-Za-z]+)\s*\)", r"矩阵 \1 的迹", t, flags=re.IGNORECASE)
    # Conditional probability bar P(A | B) BEFORE absolute value bars |expr|
    t = re.sub(r"([Pp]\s*\([^()\n|]{1,48}?)\s*\|\s*([^()\n|]{1,48}?\))", r"\1 给定 \2", t)
    # General absolute value bars |expr| -> "{expr}的绝对值" (catches |1 - 2η|, |-0.2|, |0|, |Δr|)
    t = re.sub(r"\|\s*([^|\n。；，,]{1,36}?)\s*\|", r"\1的绝对值", t)
    # Remaining single conditional bar '|' -> '给定'
    t = t.replace("|", " 给定 ")
    # Indexed subscript notation like w_(t+1), w_{t+1}, w_t, θ_1, θ_i, μ_j, x_1, a_00
    t = re.sub(r"([A-Za-zθΘηωαβγλμσφΣΔ])_[\(\{]([^)\}\n]{1,12})[\)\}]", r"\1下标\2", t)
    t = re.sub(r"([A-Za-zθΘηωαβγλμσφΣΔ])_([A-Za-z0-9]+)", lambda m: f"{m.group(1)} {m.group(2)}", t)
    # Any remaining stray underscore in math/identifiers -> space (never read literally as '_')
    t = t.replace("_", " ")
    # Scientific notation (e.g. 1.33e-8 -> 1.33乘10的负8次方)
    t = re.sub(
        r"(-?\d+(?:\.\d+)?)[eE]([+\-]?)(\d+)",
        lambda m: f"{m.group(1)}乘10的{'负' if m.group(2) == '-' else ''}{_int_to_zh(int(m.group(3)))}次方",
        t,
    )
    # Greek letters -> unambiguous Chinese spoken names (prevent CosyVoice misreading η as '也达'/'白叶塔'!)
    t = re.sub(r"阈值\s*θ", "阈值", t)
    t = re.sub(r"学习率\s*η", "学习率伊塔", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*η", r"\1倍伊塔", t)
    for _grk, _grk_zh in (
        ("η", "伊塔"),
        ("θ", "阈值 "),
        ("Σ", "加权求和 "),
        ("Δ", "德尔塔 "),
        ("ω", "欧米伽"),
        ("α", "阿尔法"),
        ("β", "贝塔"),
        ("γ", "伽马"),
        ("λ", "拉姆达"),
        ("μ", "缪"),
        ("σ", "西格玛"),
        ("π", "派"),
        ("φ", "菲"),
    ):
        t = t.replace(_grk, _grk_zh)
    t = t.replace("≥", "大于等于").replace(">=", "大于等于")
    t = t.replace("≤", "小于等于").replace("<=", "小于等于")
    t = t.replace("≠", "不等于").replace("!=", "不等于")
    t = t.replace("≈", "约等于")
    t = t.replace("<", "小于").replace(">", "大于")
    # Limit arrows (e.g. Δt→0, t→∞) read naturally as "趋近于" rather than "得到"
    t = re.sub(r"(?:→|->)\s*(?=0(?![.\d])|∞|无穷)", "趋近于", t)
    t = t.replace("∞", "无穷大")
    t = t.replace("→", "得到").replace("->", "得到")
    t = re.sub(r"(?<![A-Za-z])m\s*/\s*s(?:\^2|²)", "米每二次方秒", t)
    t = re.sub(r"(?<![A-Za-z])m\s*/\s*s(?![A-Za-z0-9²^])", "米每秒", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s+m(?![A-Za-z/²^])", r"\1米", t)
    t = re.sub(r"(?<![A-Za-z])d([A-Za-z])\s*/\s*d([A-Za-z])(?![A-Za-z])", r"d\1比d\2", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*°\s*(\d+(?:\.\d+)?)\s*['′]", r"\1度\2分", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*°", r"\1度", t)
    # Binary algebraic subtraction FIRST (between valid algebraic operands, e.g. l² - h², -8 - 4Δt, 1 - 2倍伊塔) -> " 减 "
    t = re.sub(r"(?<=[A-Za-z0-9_)²³塔伽法玛派菲星])\s*[-−]\s*(?=[A-Za-z0-9_(Δ√德伊欧阿贝拉])", " 减 ", t)
    # Unary minus directly before an algebraic variable (e.g., "= -v^2", "为 -x") -> "负 "
    t = re.sub(r"(?:^|(?<=[=＝为得是，,、：:；;（(\s]))[-−]\s*(?=[A-Za-z])", "负 ", t)
    # ASCII and Unicode exponents (e.g. t**2, v^2h^2/x^3 -> t的平方, v的平方 h的平方 除以 x的立方)
    t = re.sub(r"\*\*2(?![0-9])", "的平方 ", t)
    t = re.sub(r"\*\*3(?![0-9])", "的立方 ", t)
    t = re.sub(r"\*\*(\d+)", lambda m: f"的{_int_to_zh(int(m.group(1)))}次方 ", t)
    t = re.sub(r"\^2(?![0-9])", "的平方 ", t)
    t = re.sub(r"\^3(?![0-9])", "的立方 ", t)
    t = re.sub(r"\^(\d+)", lambda m: f"的{_int_to_zh(int(m.group(1)))}次方 ", t)
    t = re.sub(r"\^\{([^}\n]{1,12})\}", r"的\1次方 ", t)
    t = re.sub(r"\^([A-Za-z])", r"的\1次方 ", t)
    t = t.replace("^", "次方 ")
    t = t.replace("²", "的平方").replace("³", "的立方").replace("⁰", "零次方").replace("¹", "一次方")
    # Natural prose slash between multi-letter English words (e.g. Red/green, input/output) -> '或' BEFORE algebraic division
    t = re.sub(r"(?<![A-Za-z])([A-Za-z]{2,})\s*/\s*([A-Za-z]{2,})(?![A-Za-z])", lambda m: f"{m.group(1)}或{m.group(2)}" if m.group(1).lower() not in ("dx", "dy", "dr", "dv", "dt", "km") else m.group(0), t)
    # Algebraic division bar after units and differentials are already handled
    t = re.sub(r"(?<=[A-Za-z0-9_)方])\s*/\s*(?=[A-Za-z0-9_(Δ√德])", " 除以 ", t)
    t = t.replace("√", "根号下 ")
    t = t.replace("∫", "积分 ")
    t = t.replace("×", "乘").replace("·", "乘").replace("*", "乘")
    t = t.replace("+", "加")
    t = t.replace("=", "等于")
    # Domain-safe symbol readings (NO cross-domain 'w0 -> 偏置权重' corruption!)
    for _tok_pat, _tok_zh in (
        ("w0", "w零"),
        ("w1", "w一"),
        ("w2", "w二"),
        ("w3", "w三"),
        ("x0", "x零"),
        ("x1", "x一"),
        ("x2", "x二"),
        ("x3", "x三"),
        ("a00", "a零零"),
        ("a01", "a零一"),
        ("a10", "a一零"),
        ("a11", "a一一"),
        ("b00", "b零零"),
        ("b01", "b零一"),
        ("b10", "b一零"),
        ("b11", "b一一"),
        ("c00", "c零零"),
        ("c01", "c零一"),
        ("c10", "c一零"),
        ("c11", "c一一"),
        ("zA", "A组加权和"),
        ("zB", "B组加权和"),
        ("yA", "A组输出"),
        ("yB", "B组输出"),
    ):
        t = re.sub(rf"(?<![A-Za-z0-9_]){_tok_pat}(?![A-Za-z0-9_])", _tok_zh, t)
    # Remove lingering underscores in identifiers for smooth TTS reading
    t = re.sub(r"([A-Za-z])_([A-Za-z0-9]+)", r"\1\2", t)
    t = t.replace("M-P", "M P")

    def _dec_repl(m: re.Match[str]) -> str:
        neg = "负" if m.group(1) else ""
        left = _int_to_zh(int(m.group(2)))
        right = "".join(_DIGIT_ZH.get(c, c) for c in m.group(3))
        return f"{neg}{left}点{right}"

    def _int_repl(m: re.Match[str]) -> str:
        neg = "负" if m.group(1) else ""
        return f"{neg}{_int_to_zh(int(m.group(2)))}"

    t = re.sub(r"(-?)(\d+)\.(\d+)", _dec_repl, t)
    t = re.sub(r"(?<![A-Za-z0-9_.])(-?)(\d+)(?![A-Za-z0-9_.])", _int_repl, t)
    t = t.replace("（", "，").replace("）", "，").replace("(", "，").replace(")", "，")
    t = re.sub(r"[，]{2,}", "，", t)
    return re.sub(r"\s+", " ", t).strip()


def audit_tts_pronunciation_risks(
    tts_text: str,
    *,
    subtitle_text: str = "",
    domain: str = "",
) -> tuple[bool, list[str]]:
    """Pre-synthesis pronunciation safety gate catching raw math glyphs, misread symbols, and duplicate tokens."""
    viols: list[str] = []
    t = str(tts_text or "")
    sub = str(subtitle_text or "")
    # 1. Raw Greek or math notation that TTS engines misread aloud
    raw_greek = re.findall(r"[ηθαβγλμσωΔΣπφ]", t)
    if raw_greek:
        viols.append(f"raw_greek_symbol_in_tts:{''.join(sorted(set(raw_greek)))}")
    raw_ops = re.findall(r"[|_^²³\u0304\$]", t)
    if raw_ops:
        viols.append(f"raw_math_operator_in_tts:{''.join(sorted(set(raw_ops)))}")
    if re.search(r"[A-Za-z]\s*乘\s*(?:等于|为|是|零|0)", t):
        viols.append("star_symbol_misread_as_multiply_in_tts")
    if "偏置权重" in t and domain and domain not in ("neural_networks", "neural_networks_mp"):
        viols.append(f"cross_domain_w0_bias_weight_misread_in_tts:{domain}")
    # 2. Consecutive duplicated Chinese 2..4 char words (e.g., "仍稳定稳定") in subtitle or TTS
    for fname, blob in (("subtitle_text", sub), ("spoken_text", t)):
        if not blob:
            continue
        m_dup = re.search(r"([\u4e00-\u9fff]{2,4})\1", blob)
        if m_dup:
            viols.append(f"duplicate_consecutive_phrase:{fname}:{m_dup.group(0)}")
    dedup = list(dict.fromkeys(viols))
    return len(dedup) == 0, dedup


def extract_numeric_tokens(text: str) -> list[float]:
    """Extract numeric tokens (supporting Arabic numbers, Chinese decimals, and Chinese integers)."""
    norm = str(text or "")
    rev_map = {v: k for k, v in _DIGIT_ZH.items()}

    def _zh_dec(m: re.Match[str]) -> str:
        neg = "-" if m.group(1) == "负" else ""
        left_val = _zh_int_to_val(m.group(2))
        if left_val is None:
            return m.group(0)
        right = "".join(rev_map[c] for c in m.group(3))
        return f" {neg}{left_val}.{right} "

    def _zh_int(m: re.Match[str]) -> str:
        neg = "-" if m.group(1) == "负" else ""
        val = _zh_int_to_val(m.group(2))
        if val is None:
            return m.group(0)
        return f" {neg}{val} "

    norm = re.sub(r"(负?)([零一二三四五六七八九十百千]+)点([零一二三四五六七八九]+)", _zh_dec, norm)
    norm = re.sub(r"(负?)([零一二三四五六七八九十百千]+)", _zh_int, norm)
    # Collapse Chinese spoken scientific notation ("1.327 乘 10 的 -8 次方" -> "1.327e-8") before numeric extraction
    norm = re.sub(
        r"(-?\d+(?:\.\d+)?)\s*乘\s*10\s*的\s*(-?\d+)\s*次方",
        lambda m: f" {m.group(1)}e{m.group(2)} ",
        norm,
    )
    nums: list[float] = []
    for tok in re.findall(r"(?<![A-Za-z_])-?\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?", norm):
        try:
            nums.append(float(tok))
        except ValueError:
            continue
    return nums


@dataclass
class ProjectionBundle:
    vis_values: dict[str, str]
    subtitle_text: str
    spoken_text: str
    quiz_items: list[dict[str, Any]] = field(default_factory=list)
    consistent: bool = True
    mismatches: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_default_quiz(
    module: ExecutableStateModule,
    derived_d: dict[str, Any],
    regimes_r: dict[str, Any],
    math_level: MathLevel = "intermediate",
) -> list[dict[str, Any]]:
    """Build 3 stratified quiz items (understanding, prediction, transfer) from D_t / R_t with clean user-facing labels."""
    from smartcourse.runtime.validation_pipeline import humanize_math_key

    _pred_labels = {
        "a_invertible": "矩阵 A 可逆",
        "orientation_flipped": "二维变换发生定向翻转",
        "positive_trace": "乘积矩阵迹为正",
        "stable_decay": "梯度下降迭代稳定趋近极小值",
        "oscillating": "梯度下降发生正负交替震荡",
        "exact_zero_reached": "迭代精确到达零点",
        "a_activated": "样本 A 激活（输出为 1）",
        "b_activated": "样本 B 激活（输出为 1）",
        "majority_positive": "后验概率不低于 0.5",
        "dp_beats_greedy": "动态规划优于贪心策略",
        "negative_inst_rate": "瞬时速度为负",
        "avg_differs_from_inst": "有限间隔平均速度与瞬时速度不同",
    }
    items: list[dict[str, Any]] = []
    numeric_keys = [
        k for k, v in derived_d.items()
        if isinstance(v, (int, float)) and not isinstance(v, bool)
    ]
    if numeric_keys:
        primary_key = numeric_keys[0]
        p_label = humanize_math_key(primary_key)
        val = float(derived_d[primary_key])
        gt_str = format_slot_value(val)
        delta_small = 0.5 if abs(val) < 10 else max(1.0, round(abs(val) * 0.25, 1))
        items.append(
            {
                "question": f"在当前参数下，指标“{p_label}”的计算结果是多少？",
                "options": [
                    gt_str,
                    format_slot_value(val + delta_small),
                    format_slot_value(val - delta_small),
                    format_slot_value(val + 2.0 * delta_small),
                ],
                "ground_truth_answer": gt_str,
                "category": "concept_understanding",
                "difficulty": math_level,
            }
        )

    if regimes_r:
        pkey = sorted(regimes_r.keys())[0]
        p_zh = _pred_labels.get(pkey, pkey.replace("_", " "))
        pval = bool(regimes_r[pkey])
        gt_bool = "成立" if pval else "不成立"
        items.append(
            {
                "question": f"基于当前计算状态，结论“{p_zh}”是否成立？",
                "options": ["成立", "不成立"],
                "ground_truth_answer": gt_bool,
                "category": "prediction",
                "difficulty": math_level,
            }
        )

    if len(numeric_keys) >= 2:
        sec_key = numeric_keys[1]
        s_label = humanize_math_key(sec_key)
        sval = float(derived_d[sec_key])
        sgt = format_slot_value(sval)
        step = 0.4 if abs(sval) < 5 else round(max(1.0, abs(sval) * 0.2), 1)
        items.append(
            {
                "question": f"若迁移到同构新样本并保持当前规则，关键量“{s_label}”的对应取值是哪一项？",
                "options": [
                    format_slot_value(sval - step),
                    sgt,
                    format_slot_value(sval + step),
                    format_slot_value(round(sval * 2.0, 2)),
                ],
                "ground_truth_answer": sgt,
                "category": "transfer",
                "difficulty": math_level,
            }
        )
    return items


def verify_four_way_consistency(
    vis_values: dict[str, str],
    subtitle_text: str,
    spoken_text: str,
    quiz_items: list[dict[str, Any]],
    derived_d: dict[str, Any],
    tol: float = 1e-2,
) -> tuple[bool, list[str]]:
    """Verify vis, subtitle, TTS reading text, and quiz ground-truth share exact values from D_t."""
    mismatches: list[str] = []
    sub_nums = extract_numeric_tokens(subtitle_text)
    tts_nums = extract_numeric_tokens(spoken_text)

    for slot, val_str in vis_values.items():
        v_nums = extract_numeric_tokens(val_str)
        for num in v_nums:
            if not any(abs(num - sn) <= tol for sn in sub_nums):
                mismatches.append(f"vis slot {slot}={num} missing in subtitle")
            if not any(abs(num - tn) <= tol for tn in tts_nums):
                mismatches.append(f"vis slot {slot}={num} missing in spoken TTS text")

    for qi in quiz_items:
        if qi.get("category") in ("concept_understanding", "transfer"):
            gt_nums = extract_numeric_tokens(str(qi.get("ground_truth_answer", "")))
            if gt_nums:
                g = gt_nums[0]
                if not any(
                    isinstance(v, (int, float)) and not isinstance(v, bool) and abs(float(v) - g) <= tol
                    for v in derived_d.values()
                ):
                    mismatches.append(f"quiz ground_truth {g} not found in derived_d")

    return (len(mismatches) == 0), mismatches


def project_four_ways(
    module: ExecutableStateModule,
    derived_d: dict[str, Any],
    regimes_r: dict[str, Any],
    subtitle_template: str,
    spoken_template: str | None = None,
    vis_slot_keys: list[str] | None = None,
    quiz_items: list[dict[str, Any]] | None = None,
    math_level: MathLevel = "intermediate",
) -> ProjectionBundle:
    """Single-source deterministic projection from immutable (derived_d, regimes_r)."""
    sub_text = resolve_template(subtitle_template, derived_d, regimes_r)
    raw_spoken = resolve_template(spoken_template or subtitle_template, derived_d, regimes_r)
    spoken_text = tts_normalize(raw_spoken)

    keys = vis_slot_keys if vis_slot_keys is not None else [k for k in sorted(derived_d.keys()) if isinstance(derived_d[k], (int, float)) and not isinstance(derived_d[k], bool)]
    vis_values = {k: format_slot_value(derived_d[k]) for k in keys if k in derived_d}

    quizzes = quiz_items if quiz_items is not None else build_default_quiz(module, derived_d, regimes_r, math_level=math_level)
    ok, mismatches = verify_four_way_consistency(vis_values, sub_text, spoken_text, quizzes, derived_d)
    return ProjectionBundle(
        vis_values=vis_values,
        subtitle_text=sub_text,
        spoken_text=spoken_text,
        quiz_items=quizzes,
        consistent=ok,
        mismatches=mismatches,
    )
