#!/usr/bin/env python3
"""Universal Semantic-Gated Sub-Beat & Clause-Level Speech Alignment (v2).

Zero GPU, 100% offline using cached local 48kHz beat WAVs:
1. Splits each narration beat into natural spoken clauses and snaps clause boundaries to real
   short-time RMS acoustic pause valleys inside the beat WAV (+-0.42s).
2. Enumeration keyword-offset sub-splitting: when a single spoken clause enumerates 2+ items
   in order (e.g. "条件概率定义、贝叶斯定理与全概率公式" or "定性分类变量分为有序和无序两类"),
   sub-splits the clause cleanly at each matched keyword's proportional acoustic position!
3. Semantic-gated monotonic alignment with IDF-weighted ASCII identifiers + CJK bigrams:
   - Leading greeting/framing intro clauses stay NEUTRAL (no premature highlight!).
   - Never steals a clause with strong exact match to Item A and forces it onto unmentioned Item B!
   - Unmentioned items still reveal gracefully on screen with `has_cue=False` (clean, zero false highlight).
4. Dual-mapping side awareness (`active_side`: "both" | "left" | "right") so column-first narrations
   never prematurely underline unspoken right-side cards!
5. Spoken-clause-weighted + step-discriminative `formula_derivation` symbol cross-linking!
"""
from __future__ import annotations

import math
import re
import wave
from pathlib import Path
from typing import Any

import numpy as np

CLAUSE_SPLIT_RE = re.compile(r"(?<=[，。；！？、：,;!?])\s*")

_CJK_STOPWORDS = {
    "我们", "一个", "可以", "通过", "进行", "以及", "这个", "这种", "这些", "那些",
    "就是", "不是", "如何", "什么", "为什么", "因为", "所以", "如果", "那么", "其中",
    "同时", "并且", "但是", "虽然", "主要", "核心", "关键", "重要", "常见", "基本",
    "方法", "方式", "过程", "系统", "内容", "问题", "结构", "概念", "原理", "机制",
    "具有", "包含", "表示", "用于", "用来", "作为", "成为", "形成", "产生", "实现",
    "能够", "需要", "必须", "应该", "非常", "十分", "逐渐", "逐步", "一步", "本讲",
    "本节", "这一", "这里", "画面", "图中", "右侧", "左侧", "下方", "上方", "接下来",
}

_INTRO_PREFIXES = (
    "欢迎", "接下来", "先看", "下面", "这一页", "本页", "首先看", "我们来看",
    "进入", "选对", "先来", "回到", "回顾", "总结一下",
)


def _extract_weighted_tokens(text: str) -> dict[str, float]:
    """Extract weighted semantic tokens: ASCII/math identifiers (high weight) + CJK bigrams/trigrams."""
    if not text:
        return {}
    toks: dict[str, float] = {}
    # Normalize spaced alphanumerics like "M 87" -> "m87", "1 E" -> "1e" and common bilateral synonyms
    norm_txt = re.sub(r"\b([A-Za-z])\s+([0-9]+)\b", r"\1\2", text)
    norm_txt = re.sub(r"\b([0-9]+)\s+([A-Za-z])\b", r"\1\2", norm_txt)
    norm_txt = norm_txt.replace("两侧", "双侧").replace("射电辐射瓣", "射电瓣")
    low = norm_txt.lower()

    # Exact ASCII identifiers, numbers, Greek/math symbols
    for m in re.finditer(r"[a-z][a-z0-9_]{1,}|[0-9]+[a-z]+|[0-9]+(?:\.[0-9]+)?|[ωθσℓαβγδλγτψφμ]", low):
        tok = m.group(0)
        if tok in ("the", "and", "for", "with", "from", "that", "this", "are", "into"):
            continue
        w = 3.8 if (len(tok) >= 3 and any(c.isalpha() for c in tok)) else 2.2
        toks[tok] = max(toks.get(tok, 0.0), w)

    # CJK bigrams & trigrams (filtering generic stopwords)
    for run in re.findall(r"[\u4e00-\u9fff]+", norm_txt):
        if len(run) == 1:
            continue
        for i in range(len(run) - 1):
            bg = run[i : i + 2]
            if bg in _CJK_STOPWORDS:
                continue
            toks[bg] = max(toks.get(bg, 0.0), 1.35)
        for i in range(len(run) - 2):
            tg = run[i : i + 3]
            if tg[:2] in _CJK_STOPWORDS and tg[1:] in _CJK_STOPWORDS:
                continue
            toks[tg] = max(toks.get(tg, 0.0), 1.9)
    return toks


def _speak_weight(s: str) -> float:
    w = 0.0
    for ch in s:
        if "\u4e00" <= ch <= "\u9fff":
            w += 1.0
        elif ch.isalnum():
            w += 0.52
        elif ch in "，。；！？、：,;!?":
            w += 0.9
        else:
            w += 0.2
    return max(0.5, w)


def _read_wav_rms_envelope(wav_path: Path, hop_s: float = 0.025) -> tuple[np.ndarray, float]:
    if not wav_path.is_file():
        return np.zeros(0, dtype=np.float32), hop_s
    try:
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            raw = wf.readframes(wf.getnframes())
        if sw != 2 or not raw:
            return np.zeros(0, dtype=np.float32), hop_s
        pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if ch > 1:
            pcm = pcm.reshape(-1, ch).mean(axis=1)
        hop = max(1, int(round(sr * hop_s)))
        n_frames = max(1, len(pcm) // hop)
        trimmed = pcm[: n_frames * hop].reshape(n_frames, hop)
        rms = np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-10).astype(np.float32)
        return rms, hop_s
    except Exception:
        return np.zeros(0, dtype=np.float32), hop_s


def _split_beat_into_clauses(
    narration: str,
    b_start: float,
    b_end: float,
    wav_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Split a beat into spoken clauses with timestamps snapped to actual WAV acoustic pause valleys."""
    txt = (narration or "").strip()
    dur = max(0.25, b_end - b_start)
    if not txt:
        return [{"text": "", "start_s": b_start, "end_s": b_end, "tokens": {}}]

    raw_parts = [p.strip() for p in CLAUSE_SPLIT_RE.split(txt) if p.strip()]
    parts: list[str] = []
    for p in raw_parts:
        # Keep meaningful enumerated nouns (>= 3 chars if separated by '、') instead of over-merging!
        min_len = 3 if p.endswith("、") else 5
        if parts and len(p) < min_len:
            parts[-1] = parts[-1] + p
        else:
            parts.append(p)
    if len(parts) <= 1:
        if len(txt) >= 34 and dur >= 4.2:
            mid = len(txt) // 2
            parts = [txt[:mid], txt[mid:]]
        else:
            return [{"text": txt, "start_s": b_start, "end_s": b_end, "tokens": _extract_weighted_tokens(txt)}]

    weights = [_speak_weight(p) for p in parts]
    tot_w = sum(weights)
    cum = 0.0
    raw_bounds = [b_start]
    for wv in weights[:-1]:
        cum += wv
        raw_bounds.append(b_start + dur * (cum / tot_w))
    raw_bounds.append(b_end)

    rms, hop_s = _read_wav_rms_envelope(wav_path) if wav_path else (np.zeros(0, dtype=np.float32), 0.025)
    snapped = list(raw_bounds)
    if len(rms) >= 12:
        for bi in range(1, len(raw_bounds) - 1):
            rel_t = raw_bounds[bi] - b_start
            lo_t = max(snapped[bi - 1] - b_start + 0.30, rel_t - 0.40)
            hi_t = min(raw_bounds[bi + 1] - b_start - 0.30, rel_t + 0.40)
            if hi_t <= lo_t:
                continue
            i0 = max(0, int(math.floor(lo_t / hop_s)))
            i1 = min(len(rms) - 1, int(math.ceil(hi_t / hop_s)))
            if i1 > i0:
                seg = rms[i0 : i1 + 1]
                idxs = np.arange(i0, i1 + 1, dtype=np.float32)
                dist_pen = np.abs(idxs * hop_s - rel_t) / 0.40
                norm_rms = seg / (float(np.percentile(rms, 85)) + 1e-6)
                score = norm_rms + 0.24 * dist_pen
                best_i = i0 + int(np.argmin(score))
                snapped[bi] = round(b_start + best_i * hop_s, 3)

    clauses: list[dict[str, Any]] = []
    for i, p in enumerate(parts):
        clauses.append(
            {
                "text": p,
                "start_s": round(snapped[i], 3),
                "end_s": round(snapped[i + 1], 3),
                "tokens": _extract_weighted_tokens(p),
            }
        )
    return clauses


def _subsplit_enumeration_clauses(
    clauses: list[dict[str, Any]],
    item_toks: list[dict[str, float]],
    idf: dict[str, float],
    title_toks: list[dict[str, float]] | None = None,
) -> list[dict[str, Any]]:
    """Split any single clause that enumerates 2+ distinct items in order using strictly item-unique multi-char tokens."""
    if len(item_toks) < 2:
        return clauses
    # Prefer tokens unique across ITEM TITLES (e.g. 'const' vs 'exp' even if Row 2's desc mentions 'ConstExp of const'!),
    # falling back to full item tokens. Require len(tok) >= 2 so single digits ('3', '6') never split a phrase!
    df_full: dict[str, int] = {}
    for it_d in item_toks:
        for tok in it_d:
            df_full[tok] = df_full.get(tok, 0) + 1
    df_title: dict[str, int] = {}
    if title_toks:
        for td in title_toks:
            for tok in td:
                df_title[tok] = df_title.get(tok, 0) + 1

    out: list[dict[str, Any]] = []
    for cl in clauses:
        txt = cl["text"]
        dur = float(cl["end_s"]) - float(cl["start_s"])
        if len(txt) < 8 or dur < 1.3:
            out.append(cl)
            continue

        norm_low = re.sub(r"\b([A-Za-z])\s+([0-9]+)\b", r"\1\2", txt).lower()
        hits: list[tuple[int, int]] = []
        for i, it_d in enumerate(item_toks):
            t_d = title_toks[i] if (title_toks and i < len(title_toks)) else {}
            best_pos = None
            best_score = 0.0
            for tok, w in it_d.items():
                if len(tok) < 2:
                    continue
                is_unique_title = (tok in t_d) and (df_title.get(tok, 99) == 1)
                is_unique_full = df_full.get(tok, 99) == 1
                if not (is_unique_title or is_unique_full):
                    continue
                pos = norm_low.find(tok)
                if pos >= 0:
                    sc = w * idf.get(tok, 1.0) * (1.5 if is_unique_title else 1.0)
                    if sc > best_score or (sc == best_score and (best_pos is None or pos < best_pos)):
                        best_score = sc
                        best_pos = pos
            if best_pos is not None and best_score >= 1.8:
                hits.append((best_pos, i))

        # Keep strictly monotonic item hits separated by >= 2 chars
        hits.sort(key=lambda x: x[0])
        mono: list[tuple[int, int]] = []
        for pos, idx in hits:
            if not mono:
                mono.append((pos, idx))
            elif idx > mono[-1][1] and pos >= mono[-1][0] + 2:
                mono.append((pos, idx))

        if len(mono) < 2:
            out.append(cl)
            continue

        # Build clean cut points ONLY when an explicit enumeration conjunction ('和/与/及/、/或') separates the two items!
        cuts = [0]
        for k in range(1, len(mono)):
            p_prev = mono[k - 1][0]
            p_k = mono[k][0]
            between = txt[p_prev:p_k]
            conj_pos = -1
            for sep in ("以及", "和", "与", "及", "、", "或"):
                idx_s = between.rfind(sep)
                if idx_s >= 1:
                    cand_p = p_prev + idx_s
                    if cand_p > conj_pos:
                        conj_pos = cand_p
            if conj_pos < 0:
                continue  # Single predicate phrase (e.g. "左子树再分出叶节点 3 和 6") -> DO NOT split!
            if conj_pos > cuts[-1] + 2 and conj_pos < len(txt) - 1:
                cuts.append(conj_pos)
        cuts.append(len(txt))

        if len(cuts) <= 2:
            out.append(cl)
            continue

        sub_parts = [txt[cuts[k] : cuts[k + 1]] for k in range(len(cuts) - 1)]
        ws = [_speak_weight(sp) for sp in sub_parts]
        tot_w = sum(ws)
        cur_t = float(cl["start_s"])
        for sp, wv in zip(sub_parts, ws):
            nxt_t = cur_t + dur * (wv / tot_w)
            out.append(
                {
                    "text": sp,
                    "start_s": round(cur_t, 3),
                    "end_s": round(nxt_t, 3),
                    "tokens": _extract_weighted_tokens(sp),
                    "beat_idx": cl.get("beat_idx", 0),
                }
            )
            cur_t = nxt_t
    return out


def _item_title_texts_for_slide(slide_spec: dict[str, Any]) -> list[str]:
    tpl = slide_spec.get("template", "")
    if tpl == "hero_cover":
        return [c.get("title", "") for c in slide_spec.get("chips", [])[:4]]
    if tpl == "concept_cards":
        return [f"{c.get('tag', '')} {c.get('title', '')}" for c in slide_spec.get("cards", [])[:4]]
    if tpl == "dual_mapping":
        return [f"{r.get('left_title', '')} {r.get('right_title', '')}" for r in slide_spec.get("rows", [])[:4]]
    if tpl == "flow_pipeline":
        return [f"{s.get('node', '')} {s.get('sub', '')}" for s in slide_spec.get("steps", [])[:5]]
    if tpl == "formula_derivation":
        return [f"{s.get('badge', '')} {s.get('title', '')}" for s in slide_spec.get("formula_steps", [])[:3]]
    if tpl == "comparison_matrix":
        return [f"{c.get('title', '')} {c.get('metric', '')}" for c in slide_spec.get("columns", [])[:4]]
    if tpl == "figure_focus":
        return [f"{c.get('badge', '')} {c.get('title', '')}" for c in slide_spec.get("callouts", [])[:3]]
    return []


def _item_texts_for_slide(slide_spec: dict[str, Any]) -> list[str]:
    tpl = slide_spec.get("template", "")
    if tpl == "hero_cover":
        return [f"{c.get('title', '')} {c.get('desc', '')}" for c in slide_spec.get("chips", [])[:4]]
    if tpl == "concept_cards":
        return [f"{c.get('tag', '')} {c.get('title', '')} {c.get('desc', '')}" for c in slide_spec.get("cards", [])[:4]]
    if tpl == "dual_mapping":
        return [
            f"{r.get('left_title', '')} {r.get('left_desc', '')} {r.get('right_title', '')} {r.get('right_desc', '')}"
            for r in slide_spec.get("rows", [])[:4]
        ]
    if tpl == "flow_pipeline":
        return [f"{s.get('node', '')} {s.get('sub', '')} {s.get('caption', '')}" for s in slide_spec.get("steps", [])[:5]]
    if tpl == "formula_derivation":
        return [f"{s.get('badge', '')} {s.get('title', '')} {s.get('formula', '')}" for s in slide_spec.get("formula_steps", [])[:3]]
    if tpl == "comparison_matrix":
        return [
            f"{c.get('title', '')} {c.get('metric', '')} {' '.join(c.get('items', [])[:5])}"
            for c in slide_spec.get("columns", [])[:4]
        ]
    if tpl == "figure_focus":
        return [f"{c.get('badge', '')} {c.get('title', '')} {c.get('desc', '')}" for c in slide_spec.get("callouts", [])[:3]]
    return []


def _compute_item_idf(item_toks: list[dict[str, float]]) -> dict[str, float]:
    n = max(1, len(item_toks))
    df: dict[str, int] = {}
    for d in item_toks:
        for tok in d:
            df[tok] = df.get(tok, 0) + 1
    return {tok: 1.0 + math.log((n + 0.5) / (cnt + 0.5)) for tok, cnt in df.items()}


def _sem_overlap(a: dict[str, float], b: dict[str, float], idf: dict[str, float]) -> float:
    sc = 0.0
    for tok, wa in a.items():
        if tok in b:
            sc += wa * idf.get(tok, 1.0)
    return sc


def compute_slide_sync_schedule(
    slide_spec: dict[str, Any],
    slide_timing: dict[str, Any],
    audio_dir: Path,
) -> dict[str, Any]:
    """Build exact semantic-gated speech-synchronized reveal + 5+1 Visual Cue schedule for ANY slide."""
    pn = int(slide_spec["page"])
    tpl = slide_spec.get("template", "")
    dur_s = float(slide_timing["dur_s"])
    beat_times: list[tuple[float, float]] = [(float(a), float(b)) for a, b in slide_timing.get("beat_times", [])]
    beats = slide_spec.get("beats", [])

    # 1. Build acoustic clause timeline spanning all beats on this slide
    clauses: list[dict[str, Any]] = []
    for bi, (bs, be) in enumerate(beat_times):
        nar = beats[bi].get("narration", "") if bi < len(beats) else ""
        wav_p = audio_dir / f"s{pn:02d}_b{bi:02d}.wav"
        # Trim trailing silence from beat end using real RMS envelope so clauses NEVER spill into post-speech silence!
        eff_be = be
        rms_b, hop_b = _read_wav_rms_envelope(wav_p)
        if len(rms_b) >= 12:
            peak_rms = float(np.percentile(rms_b, 90))
            if peak_rms > 1e-4:
                voiced = np.where(rms_b > peak_rms * 0.08)[0]
                if len(voiced) > 0:
                    voiced_end_s = bs + float(voiced[-1] + 2) * hop_b
                    if voiced_end_s > bs + 0.5 and voiced_end_s < be - 0.15:
                        eff_be = round(voiced_end_s, 3)
        beat_clauses = _split_beat_into_clauses(nar, bs, eff_be, wav_p)
        for c in beat_clauses:
            c["beat_idx"] = bi
            clauses.append(c)
    if not clauses:
        clauses = [{"text": "", "start_s": 0.30, "end_s": max(0.8, dur_s - 0.45), "tokens": {}, "beat_idx": 0}]

    release_dur_s = min(0.62, max(0.38, dur_s * 0.085))
    release_start_s = max(0.6, dur_s - release_dur_s)

    item_texts = _item_texts_for_slide(slide_spec)
    n_items = len(item_texts)
    if n_items == 0:
        return {
            "page": pn,
            "dur_s": dur_s,
            "release_start_s": round(release_start_s, 3),
            "release_dur_s": round(release_dur_s, 3),
            "clauses": [{k: v for k, v in c.items() if k != "tokens"} for c in clauses],
            "items": [],
            "symbol_links": [],
        }

    item_toks = [_extract_weighted_tokens(t) for t in item_texts]
    title_toks = [_extract_weighted_tokens(t) for t in _item_title_texts_for_slide(slide_spec)]
    # Downweight slide-wide topic tokens (appearing in headline/anchor_title) when they are NOT in an item's own title,
    # so generic intro sentences ("构建抽象语法树 exp") stay neutral instead of falsely pulling to Card 2/3!
    slide_topic_toks = _extract_weighted_tokens(f"{slide_spec.get('headline', '')} {slide_spec.get('anchor_title', '')}")
    for i in range(len(item_toks)):
        td = title_toks[i] if i < len(title_toks) else {}
        for tok in list(item_toks[i].keys()):
            if tok in slide_topic_toks and tok not in td:
                item_toks[i][tok] *= 0.08
    # Boost item title tokens 1.85x so headline concepts beat secondary mentions in descriptions!
    for i in range(len(item_toks)):
        if i < len(title_toks):
            for tok, w in title_toks[i].items():
                item_toks[i][tok] = max(item_toks[i].get(tok, 0.0), w * 1.85)
    idf = _compute_item_idf(item_toks)

    # Sub-split enumeration clauses ONLY when items > beats OR on hero_cover (never slice a 1:1 beat/item pair!)
    if tpl == "hero_cover" or n_items > len(beat_times):
        clauses = _subsplit_enumeration_clauses(clauses, item_toks, idf, title_toks=title_toks)
    m_cl = len(clauses)

    # Semantic affinity matrix sem[i, j]
    sem = np.zeros((n_items, m_cl), dtype=np.float64)
    for i in range(n_items):
        for j in range(m_cl):
            sem[i, j] = _sem_overlap(item_toks[i], clauses[j]["tokens"], idf)

    # Check if this is a column-first dual_mapping narration (e.g. "上次课...; 今天聚焦...")
    dual_side_mode: str = "row"
    dual_split_idx: int = -1
    if tpl == "dual_mapping":
        rows = slide_spec.get("rows", [])[:4]
        left_raw: dict[str, float] = {}
        right_raw: dict[str, float] = {}
        for r in rows:
            for k, v in _extract_weighted_tokens(f"{r.get('left_title','')} {r.get('left_desc','')}").items():
                left_raw[k] = max(left_raw.get(k, 0.0), v)
            for k, v in _extract_weighted_tokens(f"{r.get('right_title','')} {r.get('right_desc','')}").items():
                right_raw[k] = max(right_raw.get(k, 0.0), v)
        # Keep ONLY column-exclusive tokens so shared domain words ("概率") don't mask a clear Left->Right split!
        left_only = {k: v for k, v in left_raw.items() if k not in right_raw}
        right_only = {k: v for k, v in right_raw.items() if k not in left_raw}
        l_scores = [_sem_overlap(left_only, c["tokens"], {}) for c in clauses]
        r_scores = [_sem_overlap(right_only, c["tokens"], {}) for c in clauses]
        for sp in range(1, m_cl):
            l_pre = sum(l_scores[:sp])
            r_pre = sum(r_scores[:sp])
            l_post = sum(l_scores[sp:])
            r_post = sum(r_scores[sp:])
            if l_pre >= 2.5 and r_pre <= 0.5 and r_post >= 2.5 and l_post <= 0.5:
                dual_side_mode = "column_first"
                dual_split_idx = sp
                break

    # 2. Semantic-Gated Monotonic Assignment of clauses j -> item state s in {-1 (neutral), 0..n_items-1}
    clause_state: list[int] = [-1] * m_cl
    total_strong_sem = float(np.sum(np.max(sem, axis=0)))
    is_hero = (tpl == "hero_cover")

    # Fast exact beat-lock for formula_derivation when beats == steps (e.g. 2 beats for 2 derivation steps!)
    # or when consecutive steps share nearly identical formula text (e.g. OCaml type declaration + compiler confirm).
    fsteps_same_formula = False
    if tpl == "formula_derivation" and n_items >= 2:
        f_list = [(s.get("formula") or "").strip().rstrip(";") for s in slide_spec.get("formula_steps", [])[:3]]
        if len(f_list) >= 2 and f_list[0] and f_list[0] == f_list[1]:
            fsteps_same_formula = True

    if dual_side_mode == "column_first":
        pass
    elif tpl == "formula_derivation" and len(beat_times) == n_items:
        # 1:1 beat-to-step correspondence -> lock each step cleanly to its own beat!
        for j, c in enumerate(clauses):
            clause_state[j] = min(n_items - 1, int(c.get("beat_idx", 0)))
    elif fsteps_same_formula and m_cl >= n_items:
        # Sequential single-beat multi-step derivation with identical formula text -> clean monotonic clause split
        for j in range(m_cl):
            clause_state[j] = min(n_items - 1, int((j * n_items) / m_cl))
    elif total_strong_sem >= 2.2:
        S = n_items + 1
        NEG = -1e9
        dp = np.full((m_cl, S), NEG, dtype=np.float64)
        parent = np.full((m_cl, S), -1, dtype=np.int32)

        # On a multi-beat hero_cover, check if Beat 1+ explicitly enumerates >= 2 roadmap chips!
        b1_matched_chips = 0
        if is_hero and len(beat_times) >= 2:
            b1_js = [k for k in range(m_cl) if clauses[k].get("beat_idx", 0) >= 1]
            if b1_js:
                b1_matched_chips = sum(1 for i in range(n_items) if float(np.max(sem[i, b1_js])) >= 1.5)

        def _is_intro_clause(j: int) -> bool:
            txt_j = clauses[j]["text"]
            return any(txt_j.startswith(pfx) for pfx in _INTRO_PREFIXES) or ("欢迎" in txt_j) or ("主讲" in txt_j)

        def _state_emission(j: int, s: int) -> float:
            if s == 0:
                max_s = float(np.max(sem[:, j]))
                # On multi-beat hero_cover where Beat 1+ lists >= 2 roadmap chips, keep Beat 0 greeting/comic intro quiet!
                if is_hero and clauses[j].get("beat_idx", 0) == 0 and b1_matched_chips >= 2:
                    return 12.0
                if _is_intro_clause(j):
                    return 4.5 if (is_hero or max_s < 4.5) else 0.8
                return 1.35 if max_s < 1.2 else -1.5
            i = s - 1
            sc = float(sem[i, j])
            exp_j = (i / float(max(1, n_items - 1))) * (m_cl - 1) if n_items > 1 else 0.0
            pos_b = 0.28 * max(0.0, 1.0 - abs(j - exp_j) / max(1.5, float(m_cl)))
            if is_hero:
                if clauses[j].get("beat_idx", 0) == 0 and b1_matched_chips >= 2:
                    return -8.0
                return (sc + pos_b) if sc >= 1.3 else (-2.5 + pos_b)
            # Strong mismatch penalty when clause has ZERO overlap with item i while another item clearly matches!
            if sc > 0.0:
                return sc + pos_b
            max_other = float(np.max(sem[:, j]))
            return (-2.8 + pos_b) if max_other >= 2.5 else (-0.45 + pos_b)

        for s in range(S):
            dp[0, s] = _state_emission(0, s)

        for j in range(1, m_cl):
            for s in range(S):
                em = _state_emission(j, s)
                best_v = NEG
                best_p = -1
                # Monotonic transitions: from any prev_s <= s (can skip unmentioned items cleanly!)
                for prev_s in range(0, s + 1):
                    if dp[j - 1, prev_s] <= NEG / 2:
                        continue
                    trans_pen = 0.0
                    if prev_s == s and s > 0:
                        # Slight bonus to stay on the current item if the clause still semantically belongs to it
                        trans_pen = 0.25 if sem[s - 1, j] > 0.0 else 0.05
                    elif prev_s == 0 and s > 1:
                        # Slight penalty for skipping Item 0 from neutral unless Item s-1 clearly matches
                        trans_pen = -0.35
                    elif prev_s > 0 and s > prev_s:
                        # Switching to a new item requires positive semantic support when another item matched better!
                        best_other = float(np.max(sem[:, j]))
                        if sem[s - 1, j] < 0.5 and best_other >= 2.0:
                            trans_pen = -3.0
                        elif sem[s - 1, j] < 0.5:
                            trans_pen = -0.85
                    val = dp[j - 1, prev_s] + em + trans_pen
                    if val > best_v:
                        best_v = val
                        best_p = prev_s
                dp[j, s] = best_v
                parent[j, s] = best_p

        best_last = int(np.argmax(dp[m_cl - 1]))
        seq_s = [0] * m_cl
        seq_s[m_cl - 1] = best_last
        for j in range(m_cl - 1, 0, -1):
            seq_s[j - 1] = int(parent[j, seq_s[j]])
        clause_state = [s - 1 for s in seq_s]

        # Safety check: if every single clause stayed neutral (-1) on a non-hero template, fall back to balanced pacing
        if (not is_hero) and all(st == -1 for st in clause_state):
            start_c = 1 if (m_cl > n_items and any(clauses[0]["text"].startswith(p) for p in _INTRO_PREFIXES)) else 0
            eff_n = m_cl - start_c
            for k in range(eff_n):
                clause_state[start_c + k] = min(n_items - 1, int((k * n_items) / max(1, eff_n)))
    else:
        # Low-overlap conceptual slide -> balanced monotonic progression after any obvious greeting/intro clause
        start_c = 0
        if m_cl > 1 and (any(clauses[0]["text"].startswith(p) for p in _INTRO_PREFIXES) or "欢迎" in clauses[0]["text"]):
            start_c = 1
        if is_hero and len(beat_times) >= 2:
            # Skip Beat 0 intro on hero_cover if low overlap
            b1_idxs = [j for j, c in enumerate(clauses) if c.get("beat_idx", 0) >= 1]
            if b1_idxs:
                start_c = b1_idxs[0]
        eff_n = max(1, m_cl - start_c)
        for k in range(eff_n):
            clause_state[start_c + k] = min(n_items - 1, int((k * n_items) / max(1, eff_n)))

    # 3. Convert clause assignments into per-item reveal + visual cue schedules
    speak_start = max(0.25, float(clauses[0]["start_s"]))
    speak_end = max(speak_start + 0.8, min(release_start_s, float(clauses[-1]["end_s"])))
    reveal_dur_s = 0.34
    items_out: list[dict[str, Any]] = []

    if dual_side_mode == "column_first":
        sp_idx = max(1, dual_split_idx)
        left_start = float(clauses[0]["start_s"])
        left_end = float(clauses[sp_idx - 1]["end_s"])
        right_start = float(clauses[sp_idx]["start_s"])
        right_end = min(release_start_s, float(clauses[-1]["end_s"]))
        for i in range(n_items):
            rs = round(0.14 + i * 0.22, 3)
            items_out.append(
                {
                    "idx": i,
                    "reveal_start_s": rs,
                    "reveal_end_s": round(rs + reveal_dur_s, 3),
                    "has_cue": False,
                    "cue_start_s": -1.0,
                    "cue_end_s": -1.0,
                    "matched_clause": "",
                }
            )
        return {
            "page": pn,
            "dur_s": round(dur_s, 3),
            "release_start_s": round(release_start_s, 3),
            "release_dur_s": round(release_dur_s, 3),
            "clauses": [{k: v for k, v in c.items() if k != "tokens"} for c in clauses],
            "items": items_out,
            "dual_column_mode": {
                "left_start_s": round(max(0.14 + n_items * 0.22 + 0.14, left_start + 0.08), 3),
                "left_end_s": round(max(left_start + 0.6, left_end - 0.06), 3),
                "right_start_s": round(right_start + 0.08, 3),
                "right_end_s": round(min(release_start_s, right_end - 0.06), 3),
            },
            "symbol_links": [],
        }

    # Prevent a weak (<7.5 sem) short (<1.55s) tail clause on a single-beat slide from flashing an unrelated card right before exit
    if (not is_hero) and len(beat_times) == 1 and m_cl >= 2:
        last_st = clause_state[-1]
        prev_st = clause_state[-2]
        if last_st > prev_st >= 0:
            last_dur = float(clauses[-1]["end_s"]) - float(clauses[-1]["start_s"])
            if last_dur < 1.55 and float(sem[last_st, -1]) < 7.5 and float(sem[prev_st, -1]) > 0.0:
                clause_state[-1] = prev_st

    # Build spoken window per item [0..n_items-1] from clause_state
    item_windows: list[tuple[float, float, str] | None] = [None] * n_items
    for i in range(n_items):
        js = [j for j, st in enumerate(clause_state) if st == i]
        if js:
            ws = float(clauses[js[0]]["start_s"])
            we = min(release_start_s, float(clauses[js[-1]]["end_s"]))
            mtxt = "".join(clauses[j]["text"] for j in js)
            item_windows[i] = (ws, we, mtxt)

    # Edge case: if there were fewer clauses than items AND all clauses collapsed onto 1 item while other items had weak ties
    active_count = sum(1 for w in item_windows if w is not None)
    if (not is_hero) and m_cl < n_items and active_count == 1 and total_strong_sem < 3.5:
        span_dur = max(1.0, speak_end - speak_start)
        step_d = span_dur / float(n_items)
        for i in range(n_items):
            ws = speak_start + i * step_d
            we = min(release_start_s, speak_start + (i + 1) * step_d)
            item_windows[i] = (ws, we, clauses[min(i, m_cl - 1)]["text"])

    # Assign reveal times cleanly for ALL items (including unmentioned items so they still appear gracefully!)
    prev_rev_s = 0.0
    prev_cue_e = 0.0
    for i in range(n_items):
        win = item_windows[i]
        if win is not None:
            ws, we, mtxt = win
            # Reveal Item 0 promptly at 0.16s on content slides (never blank), and pre-reveal subsequent cards
            # ~0.44s before their spoken clause so Stage-1 restraint (+0.12s post-reveal) lands RIGHT on `ws`!
            if i == 0 and (not is_hero) and ws > 0.55:
                rev_s = 0.16
            else:
                rev_s = max(0.12 if i == 0 else prev_rev_s + 0.34, ws - 0.44)
            rev_e = rev_s + reveal_dur_s
            cue_s = max(rev_e + 0.12, ws + 0.04, prev_cue_e + 0.04 if prev_cue_e > 0.0 else 0.0)
            if i > 0 and cue_s > rev_e + 0.16:
                rev_s = max(rev_s, cue_s - reveal_dur_s - 0.12)
                rev_e = rev_s + reveal_dur_s
            # Ensure short enumerated middle items (e.g. '运算、') get at least a legible ~0.62s cue hold
            cue_e = min(release_start_s, max(cue_s + 0.62, we - 0.04))
            for nxt_i in range(i + 1, n_items):
                if item_windows[nxt_i] is not None:
                    nxt_ws = item_windows[nxt_i][0]
                    cue_e = min(cue_e, max(cue_s + 0.62, nxt_ws - 0.04))
                    break
            cue_e = min(cue_e, release_start_s)
            has_cue = cue_e > cue_s + 0.12
            prev_rev_s = rev_s
            if has_cue:
                prev_cue_e = cue_e
            items_out.append(
                {
                    "idx": i,
                    "reveal_start_s": round(rev_s, 3),
                    "reveal_end_s": round(rev_e, 3),
                    "has_cue": has_cue,
                    "cue_start_s": round(cue_s, 3) if has_cue else -1.0,
                    "cue_end_s": round(cue_e, 3) if has_cue else -1.0,
                    "matched_clause": mtxt[:120],
                }
            )
        else:
            # Unmentioned item: reveal quietly on screen (in natural order between neighbors) with has_cue=False!
            nxt_ws = None
            for nxt_i in range(i + 1, n_items):
                if item_windows[nxt_i] is not None:
                    nxt_ws = item_windows[nxt_i][0]
                    break
            if nxt_ws is not None:
                rev_s = max(0.14 if i == 0 else prev_rev_s + 0.34, min(nxt_ws - 0.45, prev_rev_s + 0.42))
            else:
                rev_s = max(0.14 if i == 0 else prev_rev_s + 0.38, min(release_start_s - 0.65, prev_rev_s + 0.45))
            rev_s = max(0.12, min(max(0.2, dur_s - 0.9), rev_s))
            prev_rev_s = rev_s
            items_out.append(
                {
                    "idx": i,
                    "reveal_start_s": round(rev_s, 3),
                    "reveal_end_s": round(rev_s + reveal_dur_s, 3),
                    "has_cue": False,
                    "cue_start_s": -1.0,
                    "cue_end_s": -1.0,
                    "matched_clause": "",
                }
            )

    # 4. Spoken-clause-weighted + step-discriminative left-symbol cross-linking on `formula_derivation`!
    symbol_links: list[list[int]] = []
    if tpl == "formula_derivation":
        syms = slide_spec.get("symbols", [])[:5]
        fsteps = slide_spec.get("formula_steps", [])[:3]
        # Build step-level token IDF across steps so slide-wide tokens (e.g. int_Bin_Tree appearing in every step)
        # get down-weighted compared to discriminative tokens (Leaf vs Node, function vs let/分号)!
        step_badge_expr_toks = [
            _extract_weighted_tokens(f"{fst.get('badge', '')} {fst.get('formula', '')}")
            for fst in fsteps
        ]
        step_idf = _compute_item_idf(step_badge_expr_toks) if step_badge_expr_toks else {}
        sym_toks = [
            _extract_weighted_tokens(f"{sym.get('label', '')} {sym.get('expr', '')}")
            for sym in syms
        ]
        sym_idf = _compute_item_idf(sym_toks) if sym_toks else {}

        for i, fst in enumerate(fsteps):
            spoken_txt = items_out[i]["matched_clause"] if i < len(items_out) else ""
            f_expr = (fst.get("formula") or "").strip()
            f_badge = (fst.get("badge") or "").strip()
            f_title = (fst.get("title") or "").strip()

            tok_spoken = _extract_weighted_tokens(spoken_txt)
            tok_badge = _extract_weighted_tokens(f_badge)
            tok_expr = _extract_weighted_tokens(f_expr)
            tok_title = _extract_weighted_tokens(f_title)

            scored: list[tuple[float, int]] = []
            for si, sym in enumerate(syms):
                sexpr = (sym.get("expr") or "").strip()
                slabel = (sym.get("label") or "").strip()
                st = sym_toks[si]
                # 1) Spoken clause match (highest priority — literally what teacher is saying!)
                sc_spoken = _sem_overlap(st, tok_spoken, sym_idf) * 2.4
                # 2) Badge + formula expression match (step-discriminative IDF!)
                sc_badge = _sem_overlap(st, tok_badge, sym_idf) * 2.6
                sc_expr = _sem_overlap(st, tok_expr, step_idf) * 1.6
                # 3) Direct primary math/code leading keyword match (e.g., C_ℓ, θ, ρ(orbit i), function vs let)
                primary_var = re.split(r"[=≈(]", sexpr)[0].strip()
                sc_var = 0.0
                lead_sym = re.match(r"([A-Za-z_][A-Za-z0-9_]*)", sexpr)
                lead_f = re.match(r"([A-Za-z_][A-Za-z0-9_]*)", f_expr)
                absent_other_lead = False
                if lead_sym:
                    ls_tok = lead_sym.group(1).lower()
                    in_this = bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(ls_tok)}(?![A-Za-z0-9_])", f_expr.lower()))
                    in_other = any(
                        bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(ls_tok)}(?![A-Za-z0-9_])", (st_x.get("formula") or "").lower()))
                        for k_x, st_x in enumerate(fsteps)
                        if k_x != i
                    )
                    if (not in_this) and in_other:
                        absent_other_lead = True
                    if lead_f and ls_tok == lead_f.group(1).lower():
                        in_all_lead = len(fsteps) > 1 and all(
                            bool(re.match(r"([A-Za-z_][A-Za-z0-9_]*)", (st_x.get("formula") or "").strip()))
                            and re.match(r"([A-Za-z_][A-Za-z0-9_]*)", (st_x.get("formula") or "").strip()).group(1).lower() == ls_tok
                            for st_x in fsteps
                        )
                        if not in_all_lead:
                            sc_var += 10.0
                if primary_var and len(primary_var) >= 2 and primary_var in f_expr:
                    in_all = len(fsteps) > 1 and all(primary_var in (st_x.get("formula") or "") for st_x in fsteps)
                    sc_var += 0.5 if in_all else 4.2
                elif primary_var and len(primary_var) == 1 and re.search(rf"(?<![A-Za-z0-9_]){re.escape(primary_var)}(?![A-Za-z0-9_])", f_expr):
                    in_all = len(fsteps) > 1 and all(primary_var in (st_x.get("formula") or "") for st_x in fsteps)
                    sc_var += 0.4 if in_all else 3.2
                # 4) Explicit punctuation-focused legend row (e.g. slabel mentions '分号')
                if "分号" in slabel and ";" in f_expr and ("分号" in spoken_txt or "分号" in f_title):
                    sc_var += 24.0
                # 5) Title overlap (gentle tie-breaker)
                sc_title = _sem_overlap(st, tok_title, sym_idf) * 0.35

                tot = sc_spoken + sc_badge + sc_expr + sc_var + sc_title
                if absent_other_lead:
                    tot *= 0.25
                if tot >= 2.2:
                    scored.append((tot, si))

            scored.sort(key=lambda x: (-x[0], x[1]))
            if scored:
                top_sc = scored[0][0]
                picked = [si for sc_v, si in scored if sc_v >= max(2.2, top_sc * 0.50)][:2]
                symbol_links.append(sorted(picked))
            else:
                symbol_links.append([])

    return {
        "page": pn,
        "dur_s": round(dur_s, 3),
        "release_start_s": round(release_start_s, 3),
        "release_dur_s": round(release_dur_s, 3),
        "clauses": [{k: v for k, v in c.items() if k != "tokens"} for c in clauses],
        "items": items_out,
        "symbol_links": symbol_links,
    }
