#!/usr/bin/env python3
"""General-purpose PPTX -> Storyboard JSON generator (baseline structural director).

Produces a valid declarative storyboard for ANY extracted PPTX deck using content-matched
discipline themes and the 7 general templates; supports optional custom_mechanism overrides
for pages requiring dedicated scientific/algorithmic mechanism animations.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from themes import THEMES


def _clean(s: str, max_len: int = 120) -> str:
    s = re.sub(r"\s+", " ", (s or "")).strip()
    return s[:max_len] if len(s) > max_len else s


def generate_baseline_storyboard(
    extracted_deck: dict[str, Any],
    course_slug: str,
    course_tag: str,
    course_code: str,
    theme_override: str | None = None,
) -> dict[str, Any]:
    theme_id = theme_override or extracted_deck["recommended_theme"]
    if theme_id not in THEMES:
        theme_id = "tech_cyan"

    slides_out: list[dict[str, Any]] = []
    for sl in extracted_deck["slides"]:
        pn = int(sl["visible_page"])
        title = _clean(sl.get("title", "") or f"第 {pn} 页", 60)
        texts = [_clean(x, 140) for x in sl.get("texts", []) if x.strip()]
        tables = sl.get("tables", [])
        imgs = sl.get("embedded_images", [])

        if pn == 1:
            chips = [{"title": f"要点 {i+1}", "desc": t[:48]} for i, t in enumerate(texts[:3])]
            spec: dict[str, Any] = {
                "page": pn,
                "section": title[:12],
                "template": "hero_cover",
                "kicker": course_code,
                "headline": title,
                "subhead": texts[0] if texts else "",
                "tagline": texts[1] if len(texts) > 1 else "",
                "figure_asset": imgs[0]["asset_key"] if imgs else None,
                "chips": chips,
                "beats": [
                    {
                        "narration": f"欢迎进入本节课程，首先来看主题：{title}。",
                        "subtitle": f"本节主题：{title}",
                    }
                ],
            }
        elif tables:
            tbl = tables[0]
            cols = []
            for r in tbl[1:5]:
                cols.append({"title": r[0] if r else "", "items": [c for c in r[1:] if c]})
            spec = {
                "page": pn,
                "section": title[:12],
                "template": "comparison_matrix",
                "headline": title,
                "subhead": "STRUCTURED COMPARISON",
                "columns": cols or [{"title": title, "items": texts[:3]}],
                "beats": [{"narration": f"本页对{title}中的核心项进行结构对照。", "subtitle": f"{title}要点对照"}],
            }
        elif imgs and len(texts) <= 3:
            spec = {
                "page": pn,
                "section": title[:12],
                "template": "figure_focus",
                "headline": title,
                "subhead": "VISUAL ANALYSIS",
                "figure_asset": imgs[0]["asset_key"],
                "callouts": [
                    {"badge": f"观察 {i+1}", "title": title[:18], "desc": t}
                    for i, t in enumerate((texts or [title])[:2])
                ],
                "beats": [{"narration": f"请观察这幅关键图示，关注{title}的核心特征。", "subtitle": f"关键图示分析：{title}"}],
            }
        else:
            cards = [
                {"tag": f"要点 {i+1}", "title": t[:22], "desc": t}
                for i, t in enumerate((texts or [title])[:4])
            ]
            spec = {
                "page": pn,
                "section": title[:12],
                "template": "concept_cards",
                "headline": title,
                "subhead": "CONCEPT BREAKDOWN",
                "anchor_badge": "核心内容",
                "anchor_title": title,
                "anchor_summary": "；".join(texts[:2]) if texts else title,
                "figure_asset": imgs[0]["asset_key"] if imgs else None,
                "cards": cards,
                "beats": [
                    {"narration": f"接下来分解{title}的核心要点。", "subtitle": f"分解要点：{title}"}
                ],
            }
        slides_out.append(spec)

    return {
        "course_slug": course_slug,
        "course_tag": course_tag,
        "course_code": course_code,
        "theme_id": theme_id,
        "slides": slides_out,
    }


if __name__ == "__main__":
    import sys

    ext_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2])
    slug = sys.argv[3]
    tag = sys.argv[4]
    code = sys.argv[5]
    deck = json.loads(ext_path.read_text(encoding="utf-8"))
    sb = generate_baseline_storyboard(deck, slug, tag, code)
    out_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"WROTE_BASELINE_STORYBOARD {out_path} slides={len(sb['slides'])} theme={sb['theme_id']}")
