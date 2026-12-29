"""Shared numeric parsing, Chinese numeral normalization, and OCR glyph cleanup."""

from __future__ import annotations

import re

_NUMBER_RE = re.compile(
    r"(?<![A-Za-z_])([+\-−–]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+\-−–]?\d+)?)(%)?(?![A-Za-z_])"
)

_CN_DIGITS = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}
_CN_MIXED_PCT_RE = re.compile(r"百分之\s*([+\-−–]?\d+(?:\.\d+)?)")
_CN_MIXED_NEG_RE = re.compile(r"负\s*(\d+(?:\.\d+)?)")


def clamp01(val: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(val)))


def _cn_int_to_int(text: str) -> int | None:
    if not text:
        return None
    if all(ch in _CN_DIGITS for ch in text):
        acc = 0
        for ch in text:
            acc = acc * 10 + _CN_DIGITS[ch]
        return acc
    total = 0
    section = 0
    number = 0
    seen_any = False
    for ch in text:
        if ch in _CN_DIGITS:
            number = _CN_DIGITS[ch]
            seen_any = True
        elif ch in _CN_UNITS:
            unit = _CN_UNITS[ch]
            if number == 0:
                number = 1
            section += number * unit
            number = 0
            seen_any = True
        elif ch == "万":
            section = (section + number) * 10000
            total += section
            section = 0
            number = 0
            seen_any = True
        else:
            return None
    if not seen_any:
        return None
    return total + section + number


def _cn_token_to_float(token: str) -> float | None:
    if "点" in token:
        int_part, frac_part = token.split("点", 1)
        iv = _cn_int_to_int(int_part) if int_part else 0
        if iv is None:
            return None
        frac_digits = []
        for ch in frac_part:
            if ch not in _CN_DIGITS:
                return None
            frac_digits.append(str(_CN_DIGITS[ch]))
        return float(f"{iv}.{''.join(frac_digits)}" if frac_digits else str(iv))
    iv = _cn_int_to_int(token)
    return float(iv) if iv is not None else None


def normalize_spoken_numbers(text: str) -> str:
    """Convert Chinese spoken numerals in TTS/ASR text into Arabic numeric strings."""
    out = _CN_MIXED_PCT_RE.sub(lambda m: f" {m.group(1)}% ", text)
    out = _CN_MIXED_NEG_RE.sub(lambda m: f" -{m.group(1)} ", out)
    parts: list[str] = []
    pos = 0
    pattern = re.compile(
        r"(负)?(百分之)?([零〇一二两三四五六七八九十百千万]+(?:点[零〇一二两三四五六七八九]+)?)"
    )
    for m in pattern.finditer(out):
        start, end = m.span()
        parts.append(out[pos:start])
        neg, pct, core = m.group(1), m.group(2), m.group(3)
        following = out[end : end + 1]
        if core == "一" and not neg and not pct and following in ("下", "定", "般", "直", "起", "致", "个", "共"):
            parts.append(m.group(0))
        else:
            val = _cn_token_to_float(core)
            if val is None:
                parts.append(m.group(0))
            else:
                if neg:
                    val = -val
                rendered = f"{int(val)}" if abs(val - round(val)) < 1e-9 and "点" not in core else f"{val:g}"
                parts.append(f" {rendered}% " if pct else f" {rendered} ")
        pos = end
    parts.append(out[pos:])
    return "".join(parts)


def repair_ocr_numeric_glyphs(text: str) -> str:
    """Repair narrow sans-serif OCR confusions (l/I -> 1) strictly in numeric assignments/decimals."""
    def _fix_decimal(m: re.Match[str]) -> str:
        tok = m.group(1)
        if not any(ch.isdigit() or ch == "." for ch in tok):
            return m.group(0)
        return m.group(0).replace(tok, tok.replace("l", "1").replace("I", "1"))

    def _fix_assigned(m: re.Match[str]) -> str:
        prefix, tok = m.group(1), m.group(2)
        fixed = tok.replace("l", "1").replace("I", "1")
        return f"{prefix}{fixed}"

    out = re.sub(r"([+\-−–]?[0-9lI]+\.[0-9lI]+)", _fix_decimal, text)
    out = re.sub(
        r"(=\s*)([+\-−–]?[0-9lI]+(?:\.[0-9lI]+)?)(?=\s|$|[,;，。)）\]])",
        _fix_assigned,
        out,
    )
    return out


def extract_numbers(
    text: str,
    normalize_chinese: bool = False,
    ocr_cleanup: bool = False,
) -> list[float]:
    """Parse numeric values from subtitle, OCR, or spoken Chinese text."""
    working = normalize_spoken_numbers(text) if normalize_chinese else text
    if ocr_cleanup:
        working = repair_ocr_numeric_glyphs(working)
    working = working.replace("−", "-").replace("–", "-").replace("—", " ")
    working = re.sub(r"([\u4e00-\u9fff])", r" \1 ", working)
    working = re.sub(r"([=,:;()\[\]{}/])", r" \1 ", working)
    vals: list[float] = []
    for m in _NUMBER_RE.finditer(working):
        try:
            vals.append(float(m.group(1)))
        except ValueError:
            continue
    return vals


def num_matches(target: float, candidate: float, tol: float) -> bool:
    if abs(candidate - target) <= tol:
        return True
    if abs(target) >= 1.0 and abs(candidate - target) / max(1.0, abs(target)) <= tol * 0.5:
        return True
    return False
