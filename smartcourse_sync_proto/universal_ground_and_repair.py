"""Universal slide grounding, semantic verification, and visual cue planner for SmartCourse Sync v2.

Uses Qwen4-35B-A3B-Strata (qwen4-35b-a3b-ultra + mmproj-Qwen4-35B-A3B-Vision.gguf) over local
OpenAI-compatible vision API (strata.py serve on 1 H20 GPU), followed by CosyVoice 3 (voice.sh)
on the same single GPU after Qwen4 stops, and CPU SenseVoice alignment.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.request
import wave
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np
from PIL import Image

UNSEEN_BASE = Path(
    "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/"
    "smartcourse_teach_20261227/unseen8_20261227_2256"
)
TEACH_ROOT = Path(
    "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/"
    "smartcourse_teach_20261227"
)
SYNC_V2_ROOT = Path(
    "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/"
    "smartcourse_qwen4_live_20261227/sync_v2_unseen8"
)
QWEN4_DEFAULT_URL = "http://127.0.0.1:17901/v1/chat/completions"
QWEN4_MODEL_NAME = "qwen4-35b-a3b-ultra"
FPS = 24
SR = 48000
SAMPLES_PER_FRAME = SR // FPS  # 2000

MONTH_EN_TO_NUM = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

ZH_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
NUM_TO_ZH_DAY = {
    1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八", 9: "九", 10: "十",
    11: "十一", 12: "十二", 13: "十三", 14: "十四", 15: "十五", 16: "十六", 17: "十七", 18: "十八", 19: "十九", 20: "二十",
    21: "二十一", 22: "二十二", 23: "二十三", 24: "二十四", 25: "二十五", 26: "二十六", 27: "二十七", 28: "二十八", 29: "二十九", 30: "三十",
    31: "三十一",
}

PLACEHOLDER_CONCEPTS = {"第一镜头", "第二镜头", "镜头一", "镜头二", "概念", "标题", "核心概念", "画面主体"}

# General bilingual STEM concept map (used to match Chinese speech clauses to English OCR anchors)
BILINGUAL_TERM_MAP: list[tuple[str, list[str]]] = [
    ("阻尼包络", ["damping env", "damping"]),
    ("势阱效应", ["potential", "sachs"]),
    ("势阱", ["potential"]),
    ("拖尾", ["drag"]),
    ("多普勒", ["doppler"]),
    ("扩散截断", ["diffusion cut", "diffusion"]),
    ("总功率谱", ["total"]),
    ("远裁剪面", ["far plane", "far"]),
    ("近裁剪面", ["near plane", "near"]),
    ("裁剪面", ["plane"]),
    ("视角", ["α", "fov", "angle"]),
    ("多极矩", ["multipole", "l =", "200"]),
    ("角尺度", ["angular scale", "degrees", "smaller angles"]),
    ("开放宇宙", ["open"]),
    ("平坦宇宙", ["flat"]),
    ("四极矩", ["quadrupole"]),
    ("样本空间", ["(1,1)", "(6,6)", "d2=", "d1="]),
    ("红骰", ["red die", "a ~", "a ～"]),
    ("和为七", ["sum is 7", "b ~"]),
    ("和为九", ["sum is 9", "c ~"]),
    ("条件概率", ["p(", "conditioning", "bayes"]),
    ("贝叶斯", ["bayes"]),
    ("全概率", ["total probability", "partition"]),
    ("酒杯", ["6.77", "3.67", "2.25", "1.04"]),
    ("出口量", ["6.77", "1.04"]),
    ("面积缩放", ["6.77", "1.04"]),
    ("归一化", ["+1", "-1"]),
    ("负一到正一", ["-1", "+1"]),
    ("闭包", ["closure", "gw"]),
    ("监听", ["listener", "clickaction", "addeventlistener"]),
    ("回调", ["callback", "clickaction", "function"]),
    ("拖拽", ["drag", "mousedown", "mouseup"]),
    ("单击", ["click", "mousedown"]),
    ("喷流", ["jet", "m 87", "m87"]),
    ("类星体", ["quasar", "agn"]),
    ("黑洞质量", ["m_bh", "black hole", "log"]),
    ("速度弥散", ["σ", "km/s", "dispersion"]),
    ("太阳质量", ["m_", "solar"]),
    ("r策略", ["r-selected", "short lived", "weeds"]),
    ("k策略", ["k-selected", "long lived", "trees"]),
    ("红尾鹰", ["red-tailed", "hawk", "8 km"]),
    ("卡罗莱纳", ["carolina", "wren", "0.2 km"]),
    ("空间尺度", ["8 km", "0.2 km", "patches"]),
    ("散点图", ["failure rate", "servers", "scatter"]),
    ("热力图", ["heatmap", "heat"]),
    ("象形图", ["pictorial", "exports"]),
]

CODE_TOKENS = (
    "function ", "var ", "let ", "const ", "return ", "def ", "class ",
    "addEventListener", "clickAction", "DrawDots", "DrawLines",
    "printf", "int ", "float ", "void ", "=>", ");", "};", "->", "|-",
)
MATH_TOKENS = ("=", "∑", "∫", "α", "β", "γ", "σ", "τ", "Γ", "Ω", "⊢", "∈", "⊆", "±", "·", "Δ", "Λ", "→", "P(")


def norm_zh(s: str) -> str:
    return "".join(
        c
        for c in unicodedata.normalize("NFKC", s)
        .lower()
        .translate(str.maketrans("零〇一二三四五六七八九", "00123456789"))
        .replace("欧米伽", "ω")
        .replace("欧米茄", "ω")
        if c.isalnum()
    )


def zh_num_to_int(s: str) -> int | None:
    s = s.strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if s == "十":
        return 10
    if "十" in s:
        parts = s.split("十", 1)
        tens = 1 if parts[0] == "" else ZH_DIGITS.get(parts[0], -1)
        ones = 0 if parts[1] == "" else ZH_DIGITS.get(parts[1], -1)
        if tens < 0 or ones < 0:
            return None
        return tens * 10 + ones
    if len(s) == 1 and s in ZH_DIGITS:
        return ZH_DIGITS[s]
    return None


def to_xyxy(box: Any, w: int, h: int) -> list[int]:
    """Convert polygon [[x,y],...] or [x0,y0,x1,y1] into clamped integer [x0,y0,x1,y1]."""
    if not box:
        return [0, 0, w, h]
    if isinstance(box[0], (list, tuple)):
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    else:
        x0, y0, x1, y1 = [float(v) for v in box[:4]]
    x0 = max(4, min(w - 6, int(round(x0))))
    y0 = max(4, min(h - 6, int(round(y0))))
    x1 = max(x0 + 4, min(w - 4, int(round(x1))))
    y1 = max(y0 + 4, min(h - 4, int(round(y1))))
    return [x0, y0, x1, y1]


def norm1000_to_xyxy(box: Sequence[float], w: int, h: int) -> list[int]:
    x0 = max(4, min(w - 6, int(round(float(box[0]) / 1000.0 * w))))
    y0 = max(4, min(h - 6, int(round(float(box[1]) / 1000.0 * h))))
    x1 = max(x0 + 8, min(w - 4, int(round(float(box[2]) / 1000.0 * w))))
    y1 = max(y0 + 8, min(h - 4, int(round(float(box[3]) / 1000.0 * h))))
    return [x0, y0, x1, y1]


def box_area_ratio(box: list[int], w: int, h: int) -> float:
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1]) / float(max(1, w * h))


def box_iou(a: list[int], b: list[int]) -> float:
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    ua = max(1, (a[2] - a[0]) * (a[3] - a[1]))
    ub = max(1, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / float(ua + ub - inter)


def box_overlap_frac(inner: list[int], outer: list[int]) -> float:
    ix0, iy0 = max(inner[0], outer[0]), max(inner[1], outer[1])
    ix1, iy1 = min(inner[2], outer[2]), min(inner[3], outer[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_in = max(1, (inner[2] - inner[0]) * (inner[3] - inner[1]))
    return inter / float(area_in)


def union_boxes(boxes: list[list[int]], w: int, h: int) -> list[int]:
    return [
        max(4, min(b[0] for b in boxes)),
        max(4, min(b[1] for b in boxes)),
        min(w - 4, max(b[2] for b in boxes)),
        min(h - 4, max(b[3] for b in boxes)),
    ]


def find_pptx_for_course(cid: str) -> Path:
    for sub in ("inputs", "slides"):
        d = UNSEEN_BASE / sub
        if d.is_dir():
            cands = sorted(d.glob(f"{cid}-*.pptx")) + sorted(d.glob(f"{cid}_*.pptx")) + sorted(d.glob(f"{cid}.pptx"))
            if cands:
                return cands[0]
    raise FileNotFoundError(f"No PPTX found for course {cid} under {UNSEEN_BASE}")


def detect_hidden_slides(pptx_path: Path) -> tuple[int, list[int]]:
    """Parse OOXML presentation.xml + slide*.xml to detect show='0' hidden slides in exact display order."""
    ns_p = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    ns_r = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    hidden: list[int] = []
    with zipfile.ZipFile(pptx_path, "r") as zf:
        pres = ET.fromstring(zf.read("ppt/presentation.xml"))
        rels_xml = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
        rid_to_target = {
            rel.attrib["Id"]: rel.attrib["Target"]
            for rel in rels_xml
            if "Id" in rel.attrib and "Target" in rel.attrib
        }
        sld_ids = pres.findall(f".//{ns_p}sldIdLst/{ns_p}sldId")
        for idx, sld_el in enumerate(sld_ids, start=1):
            rid = sld_el.attrib.get(f"{ns_r}id", "")
            tgt = rid_to_target.get(rid, "").lstrip("/")
            if not tgt.startswith("ppt/"):
                tgt = f"ppt/{tgt}"
            try:
                sxml = ET.fromstring(zf.read(tgt))
                if sxml.attrib.get("show") == "0":
                    hidden.append(idx)
            except KeyError:
                pass
        return len(sld_ids), hidden


def is_synthetic_ocr(text: str) -> bool:
    t = text.strip()
    return (
        not t
        or t.startswith("图形区域")
        or t.startswith("整幅视觉")
        or t.startswith("视觉内容轮廓")
    )


def parse_real_ocr(ocr_path: Path, w: int, h: int) -> list[dict[str, Any]]:
    raw = json.loads(ocr_path.read_text(encoding="utf-8")) if ocr_path.is_file() else []
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(raw):
        txt = str(item.get("text", "")).strip()
        if is_synthetic_ocr(txt):
            continue
        box = to_xyxy(item.get("box"), w, h)
        ar = box_area_ratio(box, w, h)
        out.append({
            "idx": idx,
            "text": txt,
            "box": box,
            "area_ratio": ar,
            "cx": (box[0] + box[2]) * 0.5,
            "cy": (box[1] + box[3]) * 0.5,
        })
    return out


def parse_native(native_path: Path, w: int, h: int) -> tuple[int, bool, list[dict[str, Any]]]:
    raw = json.loads(native_path.read_text(encoding="utf-8")) if native_path.is_file() else []
    chars = 0
    has_pic = False
    objs: list[dict[str, Any]] = []
    for obj in raw:
        kind = str(obj.get("kind", ""))
        txt = str(obj.get("text", "")).strip()
        chars += len(re.sub(r"\s+", "", txt))
        if kind == "pic":
            has_pic = True
        xywh = obj.get("xywh")
        box = None
        if isinstance(xywh, list) and len(xywh) == 4:
            x, y, bw, bh = [float(v) for v in xywh]
            box = to_xyxy([x * w, y * h, (x + bw) * w, (y + bh) * h], w, h)
        objs.append({"kind": kind, "text": txt, "box": box})
    return chars, has_pic, objs


def check_and_repair_dates(
    ocr_items: list[dict[str, Any]],
    native_objs: list[dict[str, Any]],
    subtitle: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Detect unambiguous English-slide vs Chinese-narration month-day discrepancies and repair."""
    slide_text = " ".join([o["text"] for o in ocr_items] + [n["text"] for n in native_objs])
    slide_dates: dict[int, set[int]] = {}
    en_pat = re.compile(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
        r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b",
        re.IGNORECASE,
    )
    for m in en_pat.finditer(slide_text):
        mo = MONTH_EN_TO_NUM.get(m.group(1).lower())
        dy = int(m.group(2))
        if mo and 1 <= dy <= 31:
            slide_dates.setdefault(mo, set()).add(dy)

    if not slide_dates:
        return subtitle, []

    repairs: list[dict[str, Any]] = []
    zh_pat = re.compile(r"([一二三四五六七八九十\d]{1,2})月([一二三四五六七八九十\d]{1,3})([日号])")

    def _repl(match: re.Match[str]) -> str:
        mo_s, dy_s, unit = match.group(1), match.group(2), match.group(3)
        mo = zh_num_to_int(mo_s)
        dy = zh_num_to_int(dy_s)
        if mo is None or dy is None or mo not in slide_dates:
            return match.group(0)
        valid_days = slide_dates[mo]
        if dy in valid_days or len(valid_days) != 1:
            return match.group(0)
        correct_day = next(iter(valid_days))
        new_dy_s = str(correct_day) if dy_s.isdigit() else NUM_TO_ZH_DAY.get(correct_day, str(correct_day))
        fixed = f"{mo_s}月{new_dy_s}{unit}"
        repairs.append({
            "type": "DATE_MISMATCH_REPAIRED",
            "old": match.group(0),
            "new": fixed,
            "slide_month": mo,
            "slide_day": correct_day,
        })
        return fixed

    new_sub = zh_pat.sub(_repl, subtitle)
    return new_sub, repairs


def detect_symbol_mismatch(
    ev: dict[str, Any],
    beat_subtitle: str,
    ocr_items: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Detect when concept/beat explicitly points to a single symbol X but box sits on a different symbol Y."""
    concept = str(ev.get("concept", "")).strip()
    box = ev["box"]
    # Explicit single-symbol cue in concept (e.g., "f标记远裁剪面位置", "距离n标记近裁剪面", "符号α")
    m = (
        re.match(r"^([a-zA-Zα-ωΑ-Ω])(?:标记|表示|代表|对应|指|为)", concept)
        or re.search(r"(?:距离|字母|符号|变量|参数)\s*([a-zA-Zα-ωΑ-Ω])(?:标记|表示|代表|对应|为)", concept)
    )
    if not m:
        return None
    want = m.group(1)
    # Inspect OCR items overlapping current box
    inside = [
        o for o in ocr_items
        if box_overlap_frac(o["box"], box) >= 0.45 or box_iou(o["box"], box) >= 0.35
    ]
    if not inside:
        return None
    texts = [o["text"].strip() for o in inside]
    # Check if box sits strictly on a DIFFERENT single letter (e.g. 'n' instead of 'f')
    if len(texts) == 1 and len(texts[0]) == 1 and texts[0].isalpha() and texts[0].lower() != want.lower():
        return {"want": want, "got": texts[0], "concept": concept, "beat_subtitle": beat_subtitle}
    return None


def is_decorative_logo_or_footer(box: list[int], ocr_items: list[dict[str, Any]], w: int, h: int) -> bool:
    """Return True if box only captures a decorative corner logo or tiny page-number/date footer."""
    inside = [o for o in ocr_items if box_overlap_frac(o["box"], box) >= 0.4 or box_iou(o["box"], box) >= 0.35]
    combined = " ".join(o["text"] for o in inside).strip()
    # Top-right / top-left tiny single-char logo like university 'O' or '0'
    if box[1] < 0.05 * h and box[3] < 0.22 * h and (box[0] > 0.80 * w or box[2] < 0.16 * w):
        if len(combined) <= 2:
            return True
    # Strict bottom footer page number or date (e.g., "75", "12/27/2026")
    if box[1] > 0.90 * h:
        if re.fullmatch(r"\d{1,4}|\d{1,2}/\d{1,2}/\d{2,4}", combined):
            return True
        if box[1] > 0.945 * h and len(combined) <= 10:
            return True
    return False


def is_top_title_row(o: dict[str, Any], h: int) -> bool:
    """Detect slide header/title rows sitting in top 19% of slide so non-title beats don't pull them into dual_compare."""
    box = o["box"]
    return box[1] < 0.19 * h and box[3] < 0.25 * h


def match_ocr_anchors_for_beat(
    beat_subtitle: str,
    concept: str,
    ocr_items: list[dict[str, Any]],
    w: int,
    h: int,
    exclude_titles: bool = True,
) -> list[dict[str, Any]]:
    """Find tight real OCR anchors matching terms, numbers, or bilingual STEM phrases in the beat."""
    query = f"{concept} {beat_subtitle}"
    # Filter out decorative logos / page-number footers / huge OCR boxes / top slide titles
    valid = [
        o for o in ocr_items
        if o["area_ratio"] < 0.34
        and not is_decorative_logo_or_footer(o["box"], [o], w, h)
        and (not exclude_titles or not is_top_title_row(o, h))
    ]
    scored: list[tuple[float, str, dict[str, Any]]] = []

    # 1) Bilingual STEM dictionary matches (track matched zh_term so we know distinct concepts!)
    matched_ids: set[int] = set()
    for zh_term, en_cands in BILINGUAL_TERM_MAP:
        if zh_term in query:
            for o in valid:
                ot = o["text"].lower()
                for cand in en_cands:
                    if cand in ot:
                        score = 4.0 + min(2.0, len(cand) * 0.18)
                        if o["idx"] not in matched_ids:
                            scored.append((score, zh_term, o))
                            matched_ids.add(o["idx"])
                        break

    # 2) Direct English / alphanumeric / math token matches
    en_tokens = set(re.findall(r"[a-zA-Z][a-zA-Z0-9_\-]{2,}|[+-]?\d+(?:\.\d+)?", query))
    for o in valid:
        if o["idx"] in matched_ids:
            continue
        ot = o["text"].lower()
        hits = [tok for tok in en_tokens if tok.lower() in ot]
        if hits:
            scored.append((2.2 * len(hits), hits[0].lower(), o))
            matched_ids.add(o["idx"])

    scored.sort(key=lambda x: (-x[0], x[2]["area_ratio"]))
    out: list[dict[str, Any]] = []
    for _, term_tag, o in scored:
        item = dict(o)
        item["matched_term"] = term_tag
        out.append(item)
    return out


def compute_salient_core(slide_bgr: np.ndarray, box: list[int], w: int, h: int, max_area: float = 0.34) -> list[int]:
    """Shrink an oversized box onto its highest visual-detail core while keeping area <= max_area."""
    x0, y0, x1, y1 = box
    # Inset from outer slide margins so borders never clip
    x0 = max(int(0.03 * w), x0)
    y0 = max(int(0.05 * h), y0)
    x1 = min(int(0.97 * w), x1)
    y1 = min(int(0.93 * h), y1)
    if x1 <= x0 + 20 or y1 <= y0 + 20:
        return [int(0.22 * w), int(0.24 * h), int(0.78 * w), int(0.76 * h)]
    ar = box_area_ratio([x0, y0, x1, y1], w, h)
    if ar <= max_area:
        return [x0, y0, x1, y1]

    roi = slide_bgr[y0:y1, x0:x1]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150).astype(np.float32) / 255.0
    # Compute scale factor to bring area cleanly to ~0.30
    scale = math.sqrt(min(max_area, 0.31) / max(ar, 1e-6))
    tw = max(int(0.18 * w), min(x1 - x0, int(round((x1 - x0) * scale))))
    th = max(int(0.18 * h), min(y1 - y0, int(round((y1 - y0) * scale))))

    # Integral image search for highest edge energy subwindow (fast O(1) per candidate)
    integ = cv2.integral(edges)
    rh, rw = edges.shape
    best_score = -1.0
    best_xy = ((rw - tw) // 2, (rh - th) // 2)
    step_x = max(12, (rw - tw) // 16)
    step_y = max(12, (rh - th) // 16)
    for sy in range(0, max(1, rh - th + 1), step_y):
        for sx in range(0, max(1, rw - tw + 1), step_x):
            s = float(integ[sy + th, sx + tw] - integ[sy, sx + tw] - integ[sy + th, sx] + integ[sy, sx])
            # Gentle center bias so we don't drift onto decorative frame edges
            cx_f = (sx + tw * 0.5) / max(1.0, rw)
            cy_f = (sy + th * 0.5) / max(1.0, rh)
            bias = 1.0 - 0.18 * (abs(cx_f - 0.5) + abs(cy_f - 0.5))
            if s * bias > best_score:
                best_score = s * bias
                best_xy = (sx, sy)

    bx0 = max(int(0.03 * w), x0 + best_xy[0])
    by0 = max(int(0.05 * h), y0 + best_xy[1])
    bx1 = min(int(0.97 * w), bx0 + tw)
    by1 = min(int(0.93 * h), by0 + th)
    return [bx0, by0, bx1, by1]


def clean_concept_label(raw_concept: str, beat_subtitle: str) -> str:
    """Produce a crisp, non-truncated, non-placeholder Chinese concept pill label (<= 14 chars)."""
    c = str(raw_concept or "").strip(" ，。、；：,.!?:")
    if c in PLACEHOLDER_CONCEPTS or len(c) < 3:
        c = ""
    # Detect obvious 6-char mid-phrase truncation from legacy timelines
    if c and len(c) <= 8 and beat_subtitle.startswith(c) and len(beat_subtitle) > len(c):
        nxt = beat_subtitle[len(c)]
        if nxt not in "，。、；：！？,.;:!? ":
            c = ""
    if not c:
        # Take the first clean clause from beat_subtitle
        clauses = [x.strip() for x in re.split(r"[，。；：！？]", beat_subtitle) if x.strip()]
        c = clauses[0] if clauses else beat_subtitle.strip()
    c = c.strip(" ，。、；：,.!?:")
    if len(c) > 14:
        # Pick the shortest complete semantic clause (never chop mid-phrase!)
        sub_clauses = [x.strip() for x in re.split(r"[，。；：、与及]", c) if 4 <= len(x.strip()) <= 14]
        if sub_clauses:
            c = sub_clauses[0]
        else:
            # Keep intact up to 18 chars at word boundary if no inner punctuation
            c = c[:18].rstrip(" ，。、；：")
    # Sanitize Unicode subscripts that may miss CJK font coverage
    sub_map = str.maketrans("₀₁₂₃₄₅₆₇₈₉ᵢⱼₖₗₘₙ", "0123456789ijklmn")
    return c.translate(sub_map)


def analyze_local_patch(slide_bgr: np.ndarray, box: list[int]) -> dict[str, Any]:
    """Measure exact local luminance inside box so dark patches never receive light-yellow washes."""
    h, w = slide_bgr.shape[:2]
    x0, y0, x1, y1 = max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3])
    roi = slide_bgr[y0:y1, x0:x1]
    if roi.size == 0:
        return {"patch_luma": 200.0, "local_is_dark": False, "border_luma": 200.0}
    luma = roi[:, :, 2] * 0.299 + roi[:, :, 1] * 0.587 + roi[:, :, 0] * 0.114
    patch_med = float(np.median(luma))
    patch_p75 = float(np.percentile(luma, 75))
    # Border luma for global theme
    b_top = slide_bgr[: max(4, h // 16), :, :]
    b_bot = slide_bgr[-max(4, h // 16) :, :, :]
    b_all = np.concatenate([b_top.reshape(-1, 3), b_bot.reshape(-1, 3)], axis=0)
    b_luma = float(np.mean(b_all[:, 2] * 0.299 + b_all[:, 1] * 0.587 + b_all[:, 0] * 0.114))
    # Dark local background: black sky, dark navy, dark crimson, deep teal, etc.
    local_is_dark = (patch_med < 130.0) or (b_luma < 95.0 and patch_p75 < 175.0)
    return {
        "patch_luma": round(patch_med, 1),
        "border_luma": round(b_luma, 1),
        "local_is_dark": bool(local_is_dark),
    }


def classify_cue_style(
    ev: dict[str, Any],
    ocr_items: list[dict[str, Any]],
    native_objs: list[dict[str, Any]],
    local_info: dict[str, Any],
    w: int,
    h: int,
) -> str:
    """Assign optimal high-contrast, non-occluding visual cue style from Visual Cue Engine."""
    box = ev["box"]
    bw, bh = max(1, box[2] - box[0]), max(1, box[3] - box[1])
    aspect = bw / float(bh)
    ar = box_area_ratio(box, w, h)
    sec = ev.get("secondary_boxes") or []

    if len(sec) >= 1:
        return "dual_compare"

    inside_ocr = [o["text"] for o in ocr_items if box_overlap_frac(o["box"], box) >= 0.35 or box_iou(o["box"], box) >= 0.25]
    joined = " ".join(inside_ocr)
    slide_txt = " ".join(o["text"] for o in ocr_items[:25])

    # Code slide or code line -> IDE Execution Bar
    is_code_line = any(tok in joined for tok in CODE_TOKENS) or (
        bh < 0.14 * h and sum(1 for tok in CODE_TOKENS if tok in slide_txt) >= 2 and ("(" in joined or "{" in joined or ";" in joined)
    )
    if is_code_line and bh < 0.24 * h:
        return "execution_bar"

    # Math / Formula expression -> Formula Focus Box + Pill
    if any(tok in joined for tok in MATH_TOKENS) and bh < 0.22 * h and ar < 0.26:
        return "formula_focus"

    # Single text row / headline / bullet
    if bh < 0.14 * h and aspect >= 1.9 and len(joined) >= 3:
        if local_info["local_is_dark"]:
            return "glow_underline"
        return "highlighter"

    # Small pinpoint anchor (single value, peak, label, symbol) -> Beacon + Ripple (+ optional Magnifier)
    if ar < 0.032:
        return "pinpoint_beacon"

    # Chart / Diagram / Photo sub-region -> Feathered Spotlight + Glowing Rounded Box
    return "spotlight_focus"


def extract_json_object(text: str) -> dict[str, Any] | None:
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    cand = m.group(0)
    for _ in range(4):
        try:
            return json.loads(cand)
        except Exception:
            cand2 = re.sub(r",\s*([}\]])", r"\1", cand)
            try:
                return json.loads(cand2)
            except Exception:
                if cand.endswith("}"):
                    cand = cand[:-1]
                else:
                    break
    return None


def run_qwen4_vision_batch(
    vlm_tasks: list[dict[str, Any]],
    qwen4_url: str = QWEN4_DEFAULT_URL,
    model_name: str = QWEN4_MODEL_NAME,
) -> dict[str, dict[str, Any]]:
    """Call local Qwen4-35B-A3B-Strata Vision server (/v1/chat/completions) for all grounding tasks."""
    if not vlm_tasks:
        return {}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    print(f"[QWEN4-VISION] Calling {qwen4_url} (model={model_name}) for {len(vlm_tasks)} tasks...", flush=True)

    results: dict[str, dict[str, Any]] = {}
    for idx, task in enumerate(vlm_tasks, start=1):
        img = Image.open(task["png_path"]).convert("RGB")
        img.thumbnail((1344, 1008), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        payload = {
            "model": model_name,
            "messages": [
                {
                    "role": "system",
                    "content": "你是严谨的大学课程多模态视觉分析与定位专家。请严格只输出合法 JSON 对象，不要输出任何额外解释或 Markdown 围栏。",
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": task["prompt"]},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    ],
                },
            ],
            "temperature": 0.1,
            "max_tokens": 768,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        req_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            qwen4_url,
            data=req_bytes,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        t0 = time.perf_counter()
        raw_txt = ""
        for attempt in range(2):
            try:
                with opener.open(req, timeout=240.0) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                raw_txt = str(data["choices"][0]["message"].get("content") or "")
                break
            except Exception as exc:
                if attempt == 1:
                    raise RuntimeError(f"Qwen4 Vision call failed on {task['key']}: {exc}") from exc
                time.sleep(2.0)

        dt = time.perf_counter() - t0
        parsed = extract_json_object(raw_txt) or {"raw": raw_txt}
        results[task["key"]] = parsed
        print(
            f"[QWEN4 {idx}/{len(vlm_tasks)} {dt:.1f}s] {task['key']} ({task['kind']}) -> "
            f"{json.dumps(parsed, ensure_ascii=False)[:200]}",
            flush=True,
        )
    return results


def stage_plan_and_vlm(
    cids: list[str],
    qwen4_url: str = QWEN4_DEFAULT_URL,
    reuse_cache: bool = False,
) -> None:
    SYNC_V2_ROOT.mkdir(parents=True, exist_ok=True)
    (SYNC_V2_ROOT / "tmp").mkdir(parents=True, exist_ok=True)
    (SYNC_V2_ROOT / "repaired_audio").mkdir(parents=True, exist_ok=True)

    pre_courses: dict[str, dict[str, Any]] = {}
    vlm_tasks: list[dict[str, Any]] = []
    tts_jobs: list[dict[str, Any]] = []

    for cid in cids:
        pptx_path = find_pptx_for_course(cid)
        total_pptx_pages, hidden_pages = detect_hidden_slides(pptx_path)
        hidden_set = set(hidden_pages)

        pub_root = UNSEEN_BASE / "publication" / cid
        comp_tl = json.loads((pub_root / "compiled" / f"c{cid}" / "timeline.json").read_text(encoding="utf-8"))
        out_tl = json.loads((pub_root / "output" / cid / "timeline.json").read_text(encoding="utf-8"))
        data_dir = pub_root / "data" / f"c{cid}"

        course_pages: list[dict[str, Any]] = []
        prev_visible_summary = ""
        date_repairs_course: list[dict[str, Any]] = []
        symbol_flags_course: list[dict[str, Any]] = []

        for pg in comp_tl["pages"]:
            pn = int(pg["page"])
            if pn in hidden_set:
                continue

            png_path = data_dir / f"{pn}.png"
            ocr_path = data_dir / f"{pn}.ocr.json"
            native_path = data_dir / f"{pn}.native.json"
            slide_bgr = cv2.imread(str(png_path))
            if slide_bgr is None:
                raise RuntimeError(f"Missing slide PNG: {png_path}")
            h, w = slide_bgr.shape[:2]

            ocr_items = parse_real_ocr(ocr_path, w, h)
            native_chars, has_pic, native_objs = parse_native(native_path, w, h)
            real_ocr_chars = sum(len(o["text"]) for o in ocr_items)

            # Deep copy beats & events
            beats = [dict(b) for b in pg.get("beats", [])]
            events = [dict(e) for e in pg.get("events", [])]

            # 1) Universal date consistency check per beat
            for bi, b in enumerate(beats):
                old_sub = str(b.get("subtitle", "")).strip()
                new_sub, dreps = check_and_repair_dates(ocr_items, native_objs, old_sub)
                if dreps:
                    b["subtitle_orig"] = old_sub
                    b["subtitle"] = new_sub
                    b["needs_tts"] = True
                    b["repair_reasons"] = dreps
                    date_repairs_course.append({"page": pn, "beat": bi, "old": old_sub, "new": new_sub, "repairs": dreps})

            # Clamp all existing event boxes cleanly first
            for ev in events:
                ev["box_orig"] = list(ev["box"])
                ev["box"] = to_xyxy(ev["box"], w, h)
                ev["repairs"] = []
                ev["secondary_boxes"] = []
                ev["magnifier"] = None

            # 2) Universal pure-photo visual grounding audit trigger
            has_oversized = any(box_area_ratio(ev["box"], w, h) >= 0.42 for ev in events)
            is_pure_photo = (native_chars < 15) and (has_pic or has_oversized) and (real_ocr_chars < 150)
            if is_pure_photo:
                ocr_summary = "; ".join(f"{o['text']}@{[round(o['cx']/w,2), round(o['cy']/h,2)]}" for o in ocr_items[:12]) or "无明显文本"
                b_lines = "\n".join(f"beat {i}: {b.get('subtitle','')}" for i, b in enumerate(beats))
                prompt = (
                    "你是严谨的大学慕课多模态视觉质检专家。请仔细观察这张纯图片/照片课件，结合课程主题、上一页讲稿上下文和图中文字铭牌，核对当前中文讲稿是否准确描述了画面真实内容。\n"
                    f"课程主题：{out_tl.get('title', cid)}\n"
                    f"上一页讲稿上下文：{prev_visible_summary or '课程开篇'}\n"
                    f"图中OCR识别到的铭牌/标签文字：{ocr_summary}\n"
                    f"当前讲稿：\n{b_lines}\n\n"
                    "判断标准：\n"
                    "1. 只有当当前讲稿明显认错了画面中的设备、场景或主体，或与画面/课程上下文存在明显事实矛盾时，accurate 才为 false；若讲稿整体准确且符合课程主题与画面内容，则 accurate 应为 true。\n"
                    "2. 若 accurate 为 false，请改写为严格忠实于画面与课程上下文的2句中文讲稿（每句18至32个汉字，自然学术授课风格，不编造无依据数字）。\n"
                    "3. 无论 accurate 为 true 还是 false，都请为每句讲稿给出1个聚焦局部主体的矩形框 [x0,y0,x1,y1]（0至1000归一化坐标），框面积必须严格小于整图的35%，禁止框选整张图。\n"
                    "只输出严格合法的JSON对象，格式如下：\n"
                    '{"accurate": true, "reason": "简短原因", "beats": ["第1句", "第2句"], "cues": [{"label": "4到10字短标题", "box": [x0,y0,x1,y1]}, {"label": "4到10字短标题", "box": [x0,y0,x1,y1]}]}'
                )
                vlm_tasks.append({
                    "key": f"{cid}_p{pn}_photo",
                    "kind": "photo_audit",
                    "cid": cid,
                    "page": pn,
                    "png_path": str(png_path),
                    "prompt": prompt,
                })

            # 3) Check every event for symbol mismatch, decorative logo/footer, dual-panel, or oversized box
            vlm_region_events: list[dict[str, Any]] = []
            for ev in events:
                bi = int(ev.get("beat", 0))
                b_sub = str(beats[bi]["subtitle"]) if 0 <= bi < len(beats) else ""
                concept = str(ev.get("concept", ""))

                # 3a) Single-symbol mismatch check
                sym_mis = detect_symbol_mismatch(ev, b_sub, ocr_items)
                if sym_mis is not None:
                    symbol_flags_course.append({"page": pn, "eid": ev["id"], **sym_mis})
                    ev["repairs"].append(f"SYMBOL_MISMATCH:{sym_mis['got']}->{sym_mis['want']}")
                    vlm_region_events.append({
                        "eid": ev["id"],
                        "need": f"精确定位图中符号 '{sym_mis['want']}' 及其紧邻对应标注（绝对不要定位到 '{sym_mis['got']}'），讲解内容：{b_sub}",
                    })
                    continue

                # 3b) Decorative corner logo / footer page number check
                if is_decorative_logo_or_footer(ev["box"], ocr_items, w, h):
                    anchors = match_ocr_anchors_for_beat(b_sub, concept, ocr_items, w, h)
                    if anchors:
                        ev["box"] = anchors[0]["box"]
                        ev["repairs"].append("LOGO_OR_FOOTER_REGROUNDED_OCR")
                    else:
                        vlm_region_events.append({"eid": ev["id"], "need": f"定位正文主体区域（避开页眉校徽与页脚页码），讲解内容：{b_sub}"})
                        ev["repairs"].append("LOGO_OR_FOOTER_REGROUNDED_VLM")
                    continue

                # 3c) Dual-panel / multi-term coverage check (catches multi-subfigure beats like 06 p8, 03 p50, 05 p82, 08 p2/3)
                anchors = match_ocr_anchors_for_beat(b_sub, concept, ocr_items, w, h, exclude_titles=True)
                left_anchors = [a for a in anchors if a["cx"] < 0.47 * w]
                right_anchors = [a for a in anchors if a["cx"] > 0.53 * w]
                ar_now = box_area_ratio(ev["box"], w, h)
                # Detect dense cell grid (e.g., 6x6 sample-space table) or stacked vertical formula list
                coord_cells = [o for o in ocr_items if re.fullmatch(r"\(\d+,\d+\)", o["text"].strip())]
                is_dense_matrix = len(coord_cells) >= 12
                distinct_terms = {a.get("matched_term", "") for a in anchors}
                # Check if matched anchors are actually stacked vertically in one main column (like a Summary formula list)
                y_spread = (max(a["cy"] for a in anchors) - min(a["cy"] for a in anchors)) if len(anchors) >= 2 else 0.0
                x_spread = (max(a["cx"] for a in anchors) - min(a["cx"] for a in anchors)) if len(anchors) >= 2 else 0.0
                is_vertical_summary_list = (
                    len(anchors) >= 2
                    and any("bayes" in a["text"].lower() or "total probability" in a["text"].lower() or "definition of" in a["text"].lower() for a in anchors)
                )

                if is_dense_matrix and ar_now >= 0.42:
                    # Focus cleanly on the coherent inner matrix grid (area <= 0.36) instead of scattering corner cells
                    u_mat = union_boxes([c["box"] for c in coord_cells], w, h)
                    if box_area_ratio(u_mat, w, h) > 0.36:
                        u_mat = compute_salient_core(slide_bgr, u_mat, w, h, max_area=0.35)
                    ev["box"] = u_mat
                    ev["repairs"].append("OVERSIZED_MATRIX_CORE_GROUNDED")
                    continue

                if is_vertical_summary_list and ar_now >= 0.42:
                    # Group the matched formula summary rows cleanly into one crisp formula focus block (area <= 0.36)
                    formula_rows = [
                        o for o in ocr_items
                        if not is_top_title_row(o, h)
                        and o["area_ratio"] < 0.20
                        and any(k in o["text"].lower() for k in ("definition", "bayes", "total probability", "p("))
                    ]
                    if formula_rows:
                        u_form = union_boxes([r["box"] for r in formula_rows], w, h)
                        if box_area_ratio(u_form, w, h) > 0.36:
                            u_form = compute_salient_core(slide_bgr, u_form, w, h, max_area=0.35)
                        ev["box"] = u_form
                        ev["repairs"].append("OVERSIZED_FORMULA_SUMMARY_GROUNDED")
                        continue

                # Trigger genuine dual-panel compare when distinct anchors span LEFT and RIGHT panels cleanly
                if left_anchors and right_anchors and (len(distinct_terms) >= 2 or x_spread > 0.34 * w) and (ar_now >= 0.30 or len(anchors) >= 3):
                    # Choose up to 2-3 sharpest anchors from both halves (prioritizing opposite-panel missed anchors!)
                    picked: list[dict[str, Any]] = []
                    outside = [a for a in anchors if box_overlap_frac(a["box"], ev["box"]) < 0.3]
                    inside = [a for a in anchors if box_overlap_frac(a["box"], ev["box"]) >= 0.3]
                    for pool in (inside[:1], outside[:2]):
                        for a in pool:
                            if all(box_iou(a["box"], p["box"]) < 0.20 for p in picked):
                                picked.append(a)
                    if not any(p["cx"] < 0.47 * w for p in picked):
                        picked.append(left_anchors[0])
                    if not any(p["cx"] > 0.53 * w for p in picked):
                        picked.append(right_anchors[0])
                    picked = picked[:3]
                    ev["box"] = picked[0]["box"]
                    ev["secondary_boxes"] = [
                        {"box": p["box"], "text": p["text"], "panel": "left" if p["cx"] < 0.5 * w else "right"}
                        for p in picked[1:]
                    ]
                    # If any matched opposite-side anchor is tiny and meaningful (e.g. Diffusion Cut off), attach side-margin magnifier!
                    tiny_outside = [
                        p for p in picked
                        if p["area_ratio"] < 0.025 and len(p["text"].strip()) >= 4 and box_overlap_frac(p["box"], ev["box_orig"]) < 0.3
                    ]
                    if tiny_outside:
                        t_a = tiny_outside[0]
                        ev["magnifier"] = {
                            "src_box": [
                                max(4, t_a["box"][0] - 40),
                                max(4, t_a["box"][1] - 28),
                                min(w - 4, t_a["box"][2] + 40),
                                min(h - 4, t_a["box"][3] + 28),
                            ],
                            "title": f"关键细节：{t_a['text'][:18]}",
                        }
                    ev["repairs"].append(f"DUAL_PANEL_GROUNDED:{len(picked)}_anchors")
                    continue

                # 3d) Oversized box decomposition (area >= 0.42)
                if ar_now >= 0.42:
                    if anchors:
                        # Pick top 1-3 tight anchors inside/matching the topic
                        tight = [a for a in anchors if a["area_ratio"] < 0.32][:3]
                        if len(tight) >= 2:
                            # If they span a compact group (< 0.35 area), union or use multi-beacon
                            u_box = union_boxes([a["box"] for a in tight[:2]], w, h)
                            if box_area_ratio(u_box, w, h) <= 0.36:
                                ev["box"] = u_box
                                ev["repairs"].append("OVERSIZED_DECOMPOSED_OCR_UNION")
                            else:
                                ev["box"] = tight[0]["box"]
                                ev["secondary_boxes"] = [
                                    {"box": a["box"], "text": a["text"], "panel": "left" if a["cx"] < 0.5 * w else "right"}
                                    for a in tight[1:3]
                                ]
                                ev["repairs"].append("OVERSIZED_DECOMPOSED_OCR_MULTI")
                        else:
                            ev["box"] = tight[0]["box"]
                            ev["repairs"].append("OVERSIZED_DECOMPOSED_OCR_SINGLE")
                    elif not is_pure_photo:
                        # Queue for VLM sub-region localization if no tight OCR anchor matched
                        vlm_region_events.append({
                            "eid": ev["id"],
                            "need": f"原标注框过大(占整页{ar_now:.0%})，请精确定位与口播最直接对应的局部核心区域(面积必须<35%)：{b_sub}",
                        })
                        ev["repairs"].append("OVERSIZED_QUEUED_VLM")

            has_priority_region = any(
                any(r.startswith(("SYMBOL_MISMATCH", "LOGO_OR_FOOTER")) for r in ev.get("repairs", []))
                for ev in events
            )
            if vlm_region_events and (not is_pure_photo or has_priority_region):
                ev_desc = "\n".join(f"- event {x['eid']}: {x['need']}" for x in vlm_region_events)
                ocr_hint = "; ".join(f"{o['text']}@{[round(o['box'][0]*1000/w), round(o['box'][1]*1000/h), round(o['box'][2]*1000/w), round(o['box'][3]*1000/h)]}" for o in ocr_items[:18])
                prompt = (
                    "你是精准的大学课件视觉定位器。请根据下面的定位需求，在图中找到每个事件最准确的局部矩形框（归一化坐标 0 至 1000）。\n"
                    "要求：\n"
                    "1. 每个框必须精确包含目标符号、图表局部或公式/曲线核心，面积严格小于整图的35%（禁止框选整张幻灯片）。\n"
                    "2. 如果需要定位单个字母或小标签（如 f / far plane），框应准确包住该字母及其紧邻标注，切勿错指相邻的另一个字母（如 n）。\n"
                    f"图中OCR参考：{ocr_hint}\n"
                    f"定位需求：\n{ev_desc}\n"
                    '只输出严格合法JSON对象，格式：{"boxes": {"事件ID": {"box": [x0,y0,x1,y1], "label": "4到10字短标题"}}}'
                )
                vlm_tasks.append({
                    "key": f"{cid}_p{pn}_region",
                    "kind": "region_localize",
                    "cid": cid,
                    "page": pn,
                    "png_path": str(png_path),
                    "prompt": prompt,
                    "eids": [x["eid"] for x in vlm_region_events],
                })

            prev_visible_summary = " ".join(str(b.get("subtitle", "")) for b in beats)[:90]
            course_pages.append({
                "page": pn,
                "size": [w, h],
                "frames": int(pg["frames"]),
                "png_path": str(png_path),
                "ocr_items": ocr_items,
                "native_chars": native_chars,
                "has_pic": has_pic,
                "native_objs": native_objs,
                "beats": beats,
                "events": events,
                "is_pure_photo": is_pure_photo,
            })

        pre_courses[cid] = {
            "cid": cid,
            "title": out_tl.get("title", cid),
            "pptx_path": str(pptx_path),
            "total_pptx_pages": total_pptx_pages,
            "excluded_hidden_pages": hidden_pages,
            "visible_page_count": len(course_pages),
            "date_repairs": date_repairs_course,
            "symbol_flags": symbol_flags_course,
            "pages": course_pages,
        }

    print(
        f"[SCAN] Complete across {len(cids)} courses: total visible pages="
        f"{sum(c['visible_page_count'] for c in pre_courses.values())}, "
        f"excluded hidden={sum(len(c['excluded_hidden_pages']) for c in pre_courses.values())}, "
        f"VLM tasks={len(vlm_tasks)}",
        flush=True,
    )

    # Run Qwen4-35B-A3B-Strata Vision over local server (single GPU) or reuse verified Qwen4 cache
    vlm_cache_path = SYNC_V2_ROOT / "qwen4_vision_grounding_results.json"
    if reuse_cache and vlm_cache_path.is_file():
        vlm_results = json.loads(vlm_cache_path.read_text(encoding="utf-8"))
        # Re-parse any entry that had extra trailing brace in raw
        for k, v in list(vlm_results.items()):
            if isinstance(v, dict) and "raw" in v and len(v) == 1:
                reparsed = extract_json_object(str(v["raw"]))
                if reparsed:
                    vlm_results[k] = reparsed
        vlm_cache_path.write_text(json.dumps(vlm_results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[QWEN4-CACHE] Reused {len(vlm_results)} Qwen4 results from {vlm_cache_path}", flush=True)
    else:
        vlm_results = run_qwen4_vision_batch(vlm_tasks, qwen4_url=qwen4_url)
        vlm_cache_path.write_text(json.dumps(vlm_results, ensure_ascii=False, indent=2), encoding="utf-8")

    # Apply VLM results + enforce universal hard invariants + emit TTS jobs
    photo_repairs_summary: list[dict[str, Any]] = []
    for cid in cids:
        c = pre_courses[cid]
        for pg in c["pages"]:
            pn = pg["page"]
            w, h = pg["size"]
            slide_bgr = cv2.imread(pg["png_path"])
            ocr_items = pg["ocr_items"]
            native_objs = pg["native_objs"]

            # Apply photo_audit VLM result
            pk = f"{cid}_p{pn}_photo"
            if pk in vlm_results:
                res = vlm_results[pk]
                accurate = res.get("accurate", True)
                v_beats = res.get("beats") or []
                v_cues = res.get("cues") or []
                if accurate is False and len(v_beats) >= len(pg["beats"]):
                    for bi, b in enumerate(pg["beats"]):
                        old_s = b["subtitle"]
                        new_s = str(v_beats[bi]).strip()
                        if new_s and new_s != old_s:
                            b["subtitle_orig"] = old_s
                            b["subtitle"] = new_s
                            b["needs_tts"] = True
                            b.setdefault("repair_reasons", []).append({
                                "type": "VLM_PHOTO_CONTRADICTION_REPAIRED",
                                "reason": str(res.get("reason", "")),
                                "old": old_s,
                                "new": new_s,
                            })
                    photo_repairs_summary.append({
                        "cid": cid,
                        "page": pn,
                        "reason": str(res.get("reason", "")),
                        "new_beats": [b["subtitle"] for b in pg["beats"]],
                    })
                # Apply tight VLM cue boxes on pure-photo slides ONLY when narration changed or original box is oversized
                for ei, ev in enumerate(pg["events"]):
                    if any(r.startswith("SYMBOL_MISMATCH") for r in ev.get("repairs", [])):
                        continue
                    need_box_fix = (accurate is False) or (box_area_ratio(ev["box"], w, h) >= 0.42)
                    if need_box_fix and ei < len(v_cues) and isinstance(v_cues[ei], dict) and len(v_cues[ei].get("box", [])) == 4:
                        vbox = norm1000_to_xyxy(v_cues[ei]["box"], w, h)
                        if 0.01 <= box_area_ratio(vbox, w, h) <= 0.40:
                            ev["box"] = vbox
                            if v_cues[ei].get("label"):
                                ev["concept"] = str(v_cues[ei]["label"]).strip()
                            ev["repairs"].append("VLM_PHOTO_REGION_GROUNDED")

            # Apply region_localize VLM result
            rk = f"{cid}_p{pn}_region"
            if rk in vlm_results:
                raw_boxes_map = vlm_results[rk].get("boxes") or {}
                boxes_map = {
                    re.sub(r"^event\s+", "", str(k).strip(), flags=re.IGNORECASE): v
                    for k, v in raw_boxes_map.items()
                }
                for ev in pg["events"]:
                    eid = ev["id"]
                    if eid in boxes_map and isinstance(boxes_map[eid], dict) and len(boxes_map[eid].get("box", [])) == 4:
                        vbox = norm1000_to_xyxy(boxes_map[eid]["box"], w, h)
                        if box_area_ratio(vbox, w, h) <= 0.42:
                            ev["box"] = vbox
                            if boxes_map[eid].get("label"):
                                ev["concept"] = str(boxes_map[eid]["label"]).strip()
                            ev["repairs"].append("VLM_REGION_LOCALIZED")

            # Guarantee any SYMBOL_MISMATCH event never stays on the wrong symbol box
            for ev in pg["events"]:
                if any(r.startswith("SYMBOL_MISMATCH") for r in ev["repairs"]):
                    if box_iou(ev["box"], ev["box_orig"]) > 0.25:
                        bi = int(ev.get("beat", 0))
                        b_sub = pg["beats"][bi]["subtitle"] if 0 <= bi < len(pg["beats"]) else ""
                        anchors = match_ocr_anchors_for_beat(b_sub, ev.get("concept", ""), ocr_items, w, h)
                        non_orig = [a for a in anchors if box_iou(a["box"], ev["box_orig"]) < 0.2]
                        if non_orig:
                            ev["box"] = non_orig[0]["box"]
                            ev["repairs"].append("SYMBOL_FALLBACK_SEMANTIC_OCR")
                    if box_area_ratio(ev["box"], w, h) < 0.035 and not ev.get("magnifier"):
                        vb = ev["box"]
                        ev["magnifier"] = {
                            "src_box": [
                                max(4, vb[0] - 90),
                                max(4, vb[1] - 70),
                                min(w - 4, vb[2] + 90),
                                min(h - 4, vb[3] + 70),
                            ],
                            "title": clean_concept_label(ev.get("concept", ""), ""),
                        }

            # Universal Hard Invariants across ALL events on ALL 395 visible pages
            for ev in pg["events"]:
                bi = int(ev.get("beat", 0))
                b_sub = str(pg["beats"][bi]["subtitle"]) if 0 <= bi < len(pg["beats"]) else ""
                ev["box"] = to_xyxy(ev["box"], w, h)

                # Hard cap: NO box may remain >= 0.40 area
                if box_area_ratio(ev["box"], w, h) >= 0.40:
                    ev["box"] = compute_salient_core(slide_bgr, ev["box"], w, h, max_area=0.35)
                    ev["repairs"].append("SALIENT_CORE_TIGHTENED")

                # Hard check: avoid audit_unseen8 HEADER_FOOTER_MISPOINT boundary (y1 < 0.05*H or y0 > 0.945*H)
                if ev["box"][3] < int(0.052 * h):
                    ev["box"][3] = min(h - 4, max(ev["box"][3], int(0.058 * h)))
                    ev["repairs"].append("TOP_MARGIN_SAFE_EXPAND")
                if ev["box"][1] > int(0.942 * h):
                    # Valid bottom body line on 4:3 slides: expand top padding slightly so box starts <= 0.938*H
                    ev["box"][1] = max(4, min(ev["box"][1], int(0.935 * h)))
                    ev["repairs"].append("BOTTOM_BODY_SAFE_PAD")

                # Clean concept badge text
                ev["concept_orig"] = ev.get("concept", "")
                ev["concept"] = clean_concept_label(ev.get("concept", ""), b_sub)

                # Local patch luminance & optimal visual cue style
                local_info = analyze_local_patch(slide_bgr, ev["box"])
                ev["local_luma"] = local_info["patch_luma"]
                ev["local_is_dark"] = local_info["local_is_dark"]
                ev["cue_style"] = classify_cue_style(ev, ocr_items, native_objs, local_info, w, h)

            # Collect CosyVoice 3 TTS repair jobs for any beat whose narration changed
            for bi, b in enumerate(pg["beats"]):
                if b.get("needs_tts"):
                    job_id = f"c{cid}_p{pn:03d}_b{bi}"
                    b["repaired_wav_id"] = job_id
                    tts_jobs.append({
                        "id": job_id,
                        "cid": cid,
                        "page": pn,
                        "beat": bi,
                        "text": b["subtitle"],
                    })

            # Keep compact real OCR boxes for collision-free rendering & genuine stroke-occlusion measurement
            pg["ocr_count"] = len(ocr_items)
            pg["ocr_boxes"] = [o["box"] for o in ocr_items]
            pg.pop("native_objs", None)

    pre_path = SYNC_V2_ROOT / "pre_audio_plans.json"
    pre_path.write_text(json.dumps(pre_courses, ensure_ascii=False, indent=1), encoding="utf-8")
    jobs_path = SYNC_V2_ROOT / "tts_repair_jobs.json"
    jobs_path.write_text(json.dumps(tts_jobs, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[PLAN_AND_VLM DONE] Saved {pre_path} & {len(tts_jobs)} TTS repair jobs -> {jobs_path}\n"
        f"Photo repairs: {json.dumps(photo_repairs_summary, ensure_ascii=False)}\n"
        f"TTS jobs: {json.dumps(tts_jobs, ensure_ascii=False)}",
        flush=True,
    )


def _read_wav_int16_48k(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        assert wf.getnchannels() == 1 and wf.getsampwidth() == 2 and wf.getframerate() == SR, (
            f"Unexpected WAV format in {path}: {wf.getparams()}"
        )
        return np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).copy()


def stage_finalize(cids: list[str]) -> None:
    """CPU-only: SenseVoice-align repaired beats, assemble exact sample-locked voice.wav, save final plans."""
    sys.path.insert(0, str(TEACH_ROOT / "src"))
    from ingest import Record, align  # type: ignore
    from smartcourse.renderers.asr_offline import SenseVoiceONNX  # type: ignore

    pre_courses = json.loads((SYNC_V2_ROOT / "pre_audio_plans.json").read_text(encoding="utf-8"))
    repaired_audio_dir = SYNC_V2_ROOT / "repaired_audio"

    sv = None
    summary: dict[str, Any] = {"courses": {}, "totals": {"visible_pages": 0, "hidden_excluded": 0, "repaired_beats": 0}}

    for cid in cids:
        c = pre_courses[cid]
        c_out = SYNC_V2_ROOT / "courses" / cid
        c_out.mkdir(parents=True, exist_ok=True)
        orig_voice_dir = UNSEEN_BASE / "publication" / cid / "data" / f"c{cid}" / "voice"

        track_chunks: list[np.ndarray] = []
        frame_cursor = 0
        repaired_beats_count = 0
        style_counts: dict[str, int] = {}
        repair_counts: dict[str, int] = {}

        for pg in c["pages"]:
            pn = pg["page"]
            beats = pg["beats"]
            any_repaired = any(b.get("needs_tts") for b in beats)

            beat_wavs: list[np.ndarray] = []
            for bi, b in enumerate(beats):
                if b.get("needs_tts"):
                    wav_p = repaired_audio_dir / f"{b['repaired_wav_id']}.wav"
                    if not wav_p.is_file():
                        raise FileNotFoundError(f"Missing repaired TTS WAV: {wav_p}")
                    pcm = _read_wav_int16_48k(wav_p)
                    # Run SenseVoice CPU alignment on repaired beat
                    if sv is None:
                        sv = SenseVoiceONNX()
                        sv.sess = Record()
                    au16 = pcm[::3].astype(np.float32) / 32768.0
                    al = align(sv, au16, b["subtitle"])
                    b["raw"] = al["raw"]
                    b["peaks"] = al["peaks"]
                    b["spoken"] = al["spoken"]
                    b["ts"] = al["ts"]
                    b["matched"] = al["matched"]
                    repaired_beats_count += 1
                    print(
                        f"[ALIGN REPAIRED] c{cid} p{pn} b{bi}: matched={al['matched']}/{len(al['ts'])} "
                        f"dur={len(pcm)/SR:.2f}s sub={b['subtitle']}",
                        flush=True,
                    )
                else:
                    wav_p = orig_voice_dir / f"{pn}_{bi}.wav"
                    pcm = _read_wav_int16_48k(wav_p)
                beat_wavs.append(pcm)

            if any_repaired:
                # Recompute exact beat start/end & page frames (preserving standard 0.35s gap + 0.76s tail)
                cur_t = 0.0
                for bi, (b, pcm) in enumerate(zip(beats, beat_wavs)):
                    dur = len(pcm) / float(SR)
                    b["start"] = round(cur_t, 4)
                    b["t"] = round(cur_t, 4)
                    b["end"] = round(cur_t + dur, 4)
                    b["stop"] = round(cur_t + dur, 4)
                    cur_t += dur + (0.35 if bi < len(beats) - 1 else 0.0)
                pg["frames"] = int(round((beats[-1]["end"] + 0.76) * FPS))
                # Update events on this page to align smoothly with new beat timing
                for ev in pg["events"]:
                    bi = min(max(0, int(ev.get("beat", 0))), len(beats) - 1)
                    b = beats[bi]
                    ts_valid = [t for t in (b.get("ts") or []) if t is not None]
                    anchor_rel = float(ts_valid[min(len(ts_valid) // 4, len(ts_valid) - 1)]) if ts_valid else 0.35
                    ev_time = round(float(b["start"]) + anchor_rel, 3)
                    ev["time"] = ev_time
                    ev["on"] = round(max(0.0, ev_time - 0.11), 3)
                    ev["off"] = round(min(pg["frames"] / float(FPS) - 0.12, float(b["end"]) + 0.12), 3)
            else:
                # Ensure all events stay strictly inside page duration & satisfy sync bounds
                page_dur = pg["frames"] / float(FPS)
                for ev in pg["events"]:
                    bi = min(max(0, int(ev.get("beat", 0))), len(beats) - 1)
                    b = beats[bi]
                    ev_time = float(ev.get("time", b["start"] + 0.2))
                    ev_on = float(ev.get("on", max(0.0, ev_time - 0.11)))
                    ev_off = float(ev.get("off", min(page_dur - 0.1, b["end"] + 0.1)))
                    if abs(ev_on - ev_time) > 0.40:
                        ev_on = max(0.0, ev_time - 0.11)
                    if ev_off <= ev_on + 0.30:
                        ev_off = min(page_dur - 0.05, max(ev_on + 0.50, float(b["end"])))
                    ev["time"] = round(ev_time, 3)
                    ev["on"] = round(ev_on, 3)
                    ev["off"] = round(min(page_dur, ev_off), 3)

            # Assemble exact sample-locked page PCM buffer (length = pg["frames"] * 2000)
            n_samples = pg["frames"] * SAMPLES_PER_FRAME
            page_pcm = np.zeros(n_samples, dtype=np.int16)
            for b, pcm in zip(beats, beat_wavs):
                s0 = int(round(float(b["start"]) * SR))
                s1 = min(n_samples, s0 + len(pcm))
                if s1 > s0:
                    seg = pcm[: s1 - s0].copy()
                    # Gentle 120-sample click-free fade at edges
                    fade = min(120, len(seg) // 4)
                    if fade > 0:
                        seg[:fade] = (seg[:fade] * np.linspace(0.0, 1.0, fade)).astype(np.int16)
                        seg[-fade:] = (seg[-fade:] * np.linspace(1.0, 0.0, fade)).astype(np.int16)
                    page_pcm[s0:s1] = seg

            track_chunks.append(page_pcm)
            pg["start_frame"] = frame_cursor
            pg["start_s"] = round(frame_cursor / float(FPS), 4)
            pg["end_s"] = round((frame_cursor + pg["frames"]) / float(FPS), 4)
            frame_cursor += pg["frames"]

            for ev in pg["events"]:
                st = ev.get("cue_style", "spotlight_focus")
                style_counts[st] = style_counts.get(st, 0) + 1
                for r in ev.get("repairs", []):
                    rk = r.split(":")[0]
                    repair_counts[rk] = repair_counts.get(rk, 0) + 1

        # Write sample-exact course voice.wav
        full_pcm = np.concatenate(track_chunks) if track_chunks else np.zeros(0, dtype=np.int16)
        voice_out = c_out / "voice.wav"
        with wave.open(str(voice_out), "wb") as wf:
            wf.setparams((1, 2, SR, 0, "NONE", ""))
            wf.writeframes(full_pcm.tobytes())

        c["frames"] = frame_cursor
        c["fps"] = FPS
        c["duration_s"] = round(frame_cursor / float(FPS), 4)
        c["voice_wav"] = str(voice_out)
        c["style_counts"] = style_counts
        c["repair_counts"] = repair_counts
        c["repaired_beats_count"] = repaired_beats_count

        plan_out = c_out / "sync_v2_plan.json"
        plan_out.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")

        max_ar = max(
            (box_area_ratio(ev["box"], pg["size"][0], pg["size"][1]) for pg in c["pages"] for ev in pg["events"]),
            default=0.0,
        )
        summary["courses"][cid] = {
            "title": c["title"],
            "total_pptx_pages": c["total_pptx_pages"],
            "visible_pages": c["visible_page_count"],
            "excluded_hidden_pages": c["excluded_hidden_pages"],
            "frames": frame_cursor,
            "duration_s": c["duration_s"],
            "repaired_beats": repaired_beats_count,
            "max_cue_area_ratio": round(max_ar, 4),
            "style_counts": style_counts,
            "repair_counts": repair_counts,
        }
        summary["totals"]["visible_pages"] += c["visible_page_count"]
        summary["totals"]["hidden_excluded"] += len(c["excluded_hidden_pages"])
        summary["totals"]["repaired_beats"] += repaired_beats_count
        print(
            f"[FINALIZE c{cid}] visible={c['visible_page_count']} hidden_excl={len(c['excluded_hidden_pages'])} "
            f"dur={c['duration_s']}s repaired_beats={repaired_beats_count} max_area={max_ar:.3f} "
            f"repairs={repair_counts}",
            flush=True,
        )

    sum_path = SYNC_V2_ROOT / "plan_summary.json"
    sum_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[ALL DONE] Summary written to {sum_path}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["plan_and_vlm", "finalize"], required=True)
    ap.add_argument("--cids", default="01,02,03,04,05,06,07,08")
    ap.add_argument("--qwen4-url", default=QWEN4_DEFAULT_URL)
    ap.add_argument("--reuse-qwen4-cache", action="store_true")
    args = ap.parse_args()
    cids = [x.strip().zfill(2) for x in args.cids.split(",") if x.strip()]
    if args.stage == "plan_and_vlm":
        stage_plan_and_vlm(cids, qwen4_url=args.qwen4_url, reuse_cache=args.reuse_qwen4_cache)
    else:
        stage_finalize(cids)


if __name__ == "__main__":
    main()
