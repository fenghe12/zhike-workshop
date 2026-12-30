#!/usr/bin/env python3
"""Frontier Coding & Vision Director for SmartCourse (ZERO weak local LLMs).

Explicitly PROHIBITS local weak models (Qwen3.6-35B-A3B, DeepPresenter-9B, localhost:17813/17823).
Supports four high-intelligence authoring / code-generation / visual-inspection modes:
  1. `gemini`        : Gemini / Hydrogen / Helium Multimodal API (`gemini-hydrogen` / `gemini-helium` / `gemini-2.5-pro`)
  2. `agy`           : Antigravity CLI (`agy -p --model ...`) — direct agentic authoring, Skia coding & vision audit
  3. `openai_compat` : Frontier OpenAI-compatible Cloud API (e.g. OpenRouter `google/gemini-2.5-pro`, `anthropic/claude-sonnet-4`)
  4. `agent_handoff` : Clean workspace bundle export so an active Antigravity + Gemini 4 Hydrogen session authors
                       `storyboard.json`, bespoke `animations/*.py`, and `qa_plan.json` directly with zero downgrade.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BANNED_MODEL_PATTERNS = (
    "qwen3.6",
    "qwen-3.6",
    "qwen3_6",
    "qwen3-",
    "qwen2.5",
    "deeppresenter",
    "llama-server",
    "127.0.0.1:17813",
    "localhost:17813",
    "127.0.0.1:17823",
    "localhost:17823",
)

VALID_DIRECTOR_BACKENDS = ("gemini", "agy", "openai_compat", "agent_handoff", "prebuilt")


def assert_frontier_model_allowed(model: str = "", base_url: str = "") -> None:
    """Hard guardrail: reject Qwen3.6-35B-A3B or any local weak server LLM immediately."""
    combined = f"{model} {base_url}".lower()
    for pat in BANNED_MODEL_PATTERNS:
        if pat in combined:
            raise ValueError(
                f"PROHIBITED WEAK MODEL/ENDPOINT DETECTED ({pat!r} in model={model!r}, base_url={base_url!r}). "
                "Local Qwen3.6-35B-A3B / DeepPresenter is strictly forbidden for storyboarding, animation coding, "
                "and visual inspection. Use --director-backend gemini | agy | openai_compat | agent_handoff | prebuilt."
            )


def _extract_json_block(text: str) -> Any:
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    raw = m.group(1).strip() if m else text.strip()
    idx_obj = raw.find("{")
    idx_arr = raw.find("[")
    starts = [i for i in (idx_obj, idx_arr) if i >= 0]
    start = min(starts) if starts else 0
    return json.loads(raw[start:])


def _extract_python_block(text: str) -> str:
    m = re.search(r"```(?:python|py)?\s*([\s\S]*?)```", text)
    return (m.group(1) if m else text).strip() + "\n"


def _encode_image_b64(path: Path) -> tuple[str, str]:
    ext = path.suffix.lower()
    mime = "image/jpeg" if ext in (".jpg", ".jpeg") else "image/png"
    return mime, base64.b64encode(path.read_bytes()).decode("ascii")


def call_frontier_llm(
    *,
    backend: str,
    system_prompt: str,
    user_prompt: str,
    image_paths: list[Path] | None = None,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    agent: str | None = None,
    temperature: float = 0.25,
    max_tokens: int = 8192,
    timeout_s: float = 240.0,
) -> str:
    """Invoke a verified frontier coding/vision backend (NEVER local Qwen3.6-35B-A3B)."""
    b = backend.strip().lower()
    imgs = [p for p in (image_paths or []) if p and Path(p).is_file()]

    if b == "gemini":
        key = (api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
        url_root = (base_url or os.environ.get("GEMINI_API_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta").strip().rstrip("/")
        mdl = (model or os.environ.get("GEMINI_MODEL") or "gemini-hydrogen").strip()
        assert_frontier_model_allowed(mdl, url_root)
        if not key:
            raise RuntimeError(
                "GEMINI_API_KEY is not set for --director-backend gemini. "
                "Export GEMINI_API_KEY (and optional GEMINI_API_BASE_URL / GEMINI_MODEL), "
                "or use --director-backend agy | openai_compat | agent_handoff."
            )
        parts: list[dict[str, Any]] = []
        for ip in imgs:
            mime, b64 = _encode_image_b64(ip)
            parts.append({"inlineData": {"mimeType": mime, "data": b64}})
        parts.append({"text": f"{system_prompt}\n\n{user_prompt}"})
        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        req = urllib.request.Request(
            f"{url_root}/models/{mdl}:generateContent?key={key}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        cand = body.get("candidates", [{}])[0]
        out_parts = cand.get("content", {}).get("parts", [])
        return "".join(str(p.get("text", "")) for p in out_parts).strip()

    if b == "openai_compat":
        key = (api_key or os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENROUTER_API_KEY") or "").strip()
        url_root = (base_url or os.environ.get("OPENAI_BASE_URL") or "https://openrouter.ai/api/v1").strip().rstrip("/")
        mdl = (model or os.environ.get("OPENAI_MODEL") or "google/gemini-2.5-pro").strip()
        assert_frontier_model_allowed(mdl, url_root)
        if not key:
            raise RuntimeError(
                "OPENAI_API_KEY / OPENROUTER_API_KEY is not set for --director-backend openai_compat. "
                "Export OPENAI_API_KEY (and optional OPENAI_BASE_URL / OPENAI_MODEL)."
            )
        content: list[dict[str, Any]] = []
        for ip in imgs:
            mime, b64 = _encode_image_b64(ip)
            content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
        content.append({"type": "text", "text": user_prompt})
        payload = {
            "model": mdl,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": content if imgs else user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        req = urllib.request.Request(
            f"{url_root}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return str(body["choices"][0]["message"]["content"]).strip()

    if b == "agy":
        agy_bin = shutil.which("agy") or "/Users/Apple/.local/bin/agy"
        if not Path(agy_bin).is_file():
            raise RuntimeError(
                "Antigravity CLI (`agy`) not found on this host. Run via `live_qa_proto/hit_agy_orchestrator.py` "
                "from your Mac workstation (which has `agy` + SSH to HIT) or use --director-backend gemini | openai_compat."
            )
        mdl = (model or os.environ.get("AGY_MODEL") or "").strip()
        assert_frontier_model_allowed(mdl, "agy")
        img_note = ""
        if imgs:
            img_note = "\n\nPlease inspect these local image files directly using your file/image reading tool before answering:\n" + "\n".join(
                f"- {p.resolve()}" for p in imgs
            )
        full_prompt = f"{system_prompt}\n\n{user_prompt}{img_note}"
        cmd = [agy_bin, "--output-format", "text", "--mode", "auto", "--effort", "medium", "--print-timeout", f"{int(timeout_s)}s"]
        if agent:
            cmd.extend(["--agent", agent])
        if mdl:
            cmd.extend(["--model", mdl])
        added_dirs: set[str] = set()
        for ip in imgs:
            d_str = str(ip.resolve().parent)
            if d_str not in added_dirs:
                cmd.extend(["--add-dir", d_str])
                added_dirs.add(d_str)
        cmd.extend(["-p", full_prompt])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=int(timeout_s) + 45)
        if proc.returncode != 0:
            raise RuntimeError(
                f"agy exited with code {proc.returncode} (agent={agent or 'default'}). "
                f"stderr={proc.stderr.strip()[:500]!r} stdout_tail={proc.stdout.strip()[-300:]!r}"
            )
        return proc.stdout.strip()

    raise ValueError(f"Unsupported interactive LLM backend {backend!r}; expected one of {VALID_DIRECTOR_BACKENDS}")


def author_full_storyboard(
    extracted_deck: dict[str, Any],
    work_dir: Path,
    *,
    backend: str,
    model: str | None = None,
    base_url: str | None = None,
    course_slug: str,
    course_tag: str,
    course_code: str,
) -> Path:
    """Author a complete multi-template + custom_mechanism storyboard.json for EVERY visible PPT slide."""
    sb_path = work_dir / "storyboard.json"
    if sb_path.is_file():
        return sb_path

    slides = extracted_deck.get("slides", [])
    compact = []
    for sl in slides:
        pn = sl["visible_page"]
        txts = " | ".join(sl.get("texts", []))[:300]
        n_imgs = len(sl.get("embedded_images", []))
        n_tbls = len(sl.get("tables", []))
        compact.append(f"P{pn}: title={sl.get('title','')!r} | imgs={n_imgs} tbls={n_tbls} | {txts}")

    sys_p = (
        "You are a senior university course film director and Skia visual designer. "
        "Convert ALL visible slides of the extracted PPTX into a broadcast-grade declarative `storyboard.json` "
        "strictly preserving every original number, date, formula, and domain term with ZERO hallucination. "
        "Use a calm, rigorous, authoritative Chinese university professor narration tone (never bubbly/anime). "
        "Return STRICT valid JSON only."
    )
    usr_p = (
        f"Course metadata: slug={course_slug}, tag={course_tag}, code={course_code}, "
        f"recommended_theme={extracted_deck.get('recommended_theme', 'tech_cyan')}.\n"
        "EXACT 7 GENERAL TEMPLATES & REQUIRED SUB-KEYS (must match strictly, NEVER invent alternate key names):\n"
        "1) 'hero_cover': kicker, headline, subhead, tagline, chips: [{title, desc}] (2-3 items)\n"
        "2) 'concept_cards': anchor_badge, anchor_title, anchor_summary, cards: [{tag, title, desc}] (3-4 items)\n"
        "3) 'dual_mapping': left_header, right_header, rows: [{left_title, left_desc, right_title, right_desc}] (3-4 items)\n"
        "4) 'flow_pipeline': steps: [{node, sub, caption}] (3-5 items), takeaway\n"
        "5) 'formula_derivation': legend_title, symbols: [{label, expr}] (3-5 items), formula_steps: [{badge, title, formula, note}] (2-3 items), takeaway\n"
        "6) 'comparison_matrix': columns: [{title, metric, items: [str, ...]}] (2-3 items), takeaway\n"
        "7) 'figure_focus': figure_asset ('slide_png'), callouts: [{badge, title, desc}] (2-3 items)\n"
        "PLUS:\n"
        "8) 'custom_mechanism': pick EXACTLY 2 slides that genuinely benefit most from bespoke live animated "
        "scientific/math/algorithmic visualization (e.g., XOR nonlinear boundary / 2D sliding convolution kernel / pooling), "
        "and set `mechanism_id` (snake_case ASCII e.g. 'mech_p15_conv_kernel') and `mechanism_brief` detailing the animation.\n"
        "Set `teacher_host: true` ONLY on page 1, 1-2 chapter transitions, and the final summary slide.\n"
        "Each slide MUST have `page` (int matching visible_page), `section` (<=10 chars), `template`, `headline`, `subhead`, "
        "`teacher_host` (bool), template payload fields above, and `beats` (EXACTLY 2 items per slide for tight brisk pacing; "
        "each beat has `narration` 28-55 Chinese chars in calm professor tone and `subtitle` <=36 chars).\n\n"
        "Extracted slides:\n" + "\n".join(compact) + "\n\n"
        "Output ONLY valid JSON inside ```json ... ``` matching:\n"
        '{"course_slug": ..., "course_tag": ..., "course_code": ..., "theme_id": ..., "slides": [...]}\n'
    )
    raw = call_frontier_llm(
        backend=backend,
        system_prompt=sys_p,
        user_prompt=usr_p,
        model=model,
        base_url=base_url,
        max_tokens=16000,
    )
    sb = _extract_json_block(raw)
    sb.setdefault("course_slug", course_slug)
    sb.setdefault("course_tag", course_tag)
    sb.setdefault("course_code", course_code)
    sb.setdefault("theme_id", extracted_deck.get("recommended_theme", "math_obsidian"))
    sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")
    return sb_path


def author_mechanism_code(
    slide_spec: dict[str, Any],
    slide_meta: dict[str, Any],
    out_py: Path,
    *,
    backend: str,
    model: str | None = None,
    base_url: str | None = None,
    feedback_errors: str = "",
    keyframe_pngs: list[Path] | None = None,
) -> Path:
    """Author or rewrite a standalone 1080p Skia custom mechanism Python module (ZERO fallback)."""
    sys_p = (
        "You are an expert Python Skia scientific visualization engineer. "
        "Do NOT call shell commands or browse unrelated repo files; immediately output ONLY one ```python ... ``` block "
        "defining a complete, self-contained Python module with:\n"
        "  `def render_mechanism(canvas: sk.Canvas, theme: Theme, spec: dict[str, Any], "
        "t: float, dur: float, beat_times: list[tuple[float, float]], assets: dict[str, str]) -> None:`\n"
        "EXACT AVAILABLE SIGNATURES from `skia_primitives` (import directly, use positional args or EXACT keyword names below):\n"
        "- `draw_slide_heading(canvas, theme, headline, subhead, t)`\n"
        "- `panel(canvas, x, y, w, h, theme, r=22.0, light=False, active=False, a=1.0)`\n"
        "- `box(canvas, x, y, w, h, r=0.0, c='#ffffff', a=1.0, stroke=0.0)`\n"
        "- `draw_text(canvas, s, x, y, sz=36, c='#ffffff', bold=False, align=0.0, a=1.0, maxw=0.0)`  (align: 0=left, 0.5=center, 1.0=right)\n"
        "- `draw_math(canvas, expr, x, y, sz=34, c='#ffffff', bold=False, align=0.0, a=1.0, maxw=0.0)`\n"
        "- `draw_en(canvas, s, x, y, sz=22, c='#c9e9ff', a=1.0, align=0.0, maxw=0.0)`\n"
        "- `line(canvas, x1, y1, x2, y2, c, a=1.0, w=2.0)`\n"
        "- `arrow(canvas, x1, y1, x2, y2, prog, c, w=2.5, head=11.0, a=1.0)`\n"
        "- `dot(canvas, x, y, r, c, a=1.0, stroke=0.0)`\n"
        "- `glow(canvas, x, y, r, c, a=0.25)`\n"
        "- `polygon(canvas, pts, c, a=1.0)`  (NO stroke arg; pass 4 args max)\n"
        "- `paint(c, a=1.0, stroke=0.0)` -> `sk.Paint`\n"
        "- `intro(t, start, dur=0.5)`, `clamp(v, lo=0.0, hi=1.0)`, `mix(a, b, u)`, `smooth(x)`, `active_beat_index(beat_times, t)`\n"
        "- `traveling_pulse(canvas, x1, y1, x2, y2, t, c, speed=1.0, phase=0.0, a=1.0)`\n"
        "- `theme` fields: `theme.accent`, `theme.secondary`, `theme.primary`, `theme.highlight`, `theme.white`, `theme.ice`, `theme.ink`, `theme.dark_card`\n"
        "STRICT VISUAL STANDARDS:\n"
        "- Canvas is 1920x1080. Top chrome occupies y < 90, heading occupies y in [100, 225], bottom subtitle occupies y > 930. "
        "Keep all panels/artwork strictly inside x in [64, 1856], y in [238, 912].\n"
        "- Exhibit clear, rich, pedagogically meaningful continuous animation across 22%, 55%, and 85% of `dur` driven by `beat_times`.\n"
        "- Keep the module concise, clean, and well-structured (~180-260 lines max; avoid redundant boilerplate).\n"
        "- Use dark cards (`light=False` in `panel(...)`) with crisp high-contrast white/cyan/gold labels, and clean sequential fade-out/fade-in transitions (never overlap two phase texts simultaneously).\n"
        "- ZERO overlapping labels, ZERO clipped text, ZERO external image dependencies.\n"
        "Output ONLY valid Python code inside a ```python ... ``` fence."
    )
    usr_p = (
        f"Slide spec JSON:\n{json.dumps(slide_spec, ensure_ascii=False, indent=2)}\n\n"
        f"Original PPT extracted content:\n{json.dumps({k: slide_meta.get(k) for k in ('visible_page', 'title', 'texts', 'tables')}, ensure_ascii=False, indent=2)}\n"
    )
    if feedback_errors:
        usr_p += (
            "\nPREVIOUS ATTEMPT FAILED VERIFICATION! Fix EVERY defect listed below and rewrite the complete module:\n"
            f"{feedback_errors}\n"
        )
    imgs: list[Path] = []
    if keyframe_pngs:
        imgs.extend(keyframe_pngs)

    raw = call_frontier_llm(
        backend=backend,
        system_prompt=sys_p,
        user_prompt=usr_p,
        image_paths=imgs,
        model=model,
        base_url=base_url,
        max_tokens=8192,
        timeout_s=600.0,
    )
    code = _extract_python_block(raw)
    out_py.parent.mkdir(parents=True, exist_ok=True)
    out_py.write_text(code, encoding="utf-8")
    return out_py


def inspect_mechanism_keyframes_vision(
    slide_spec: dict[str, Any],
    slide_meta: dict[str, Any],
    keyframe_pngs: list[Path],
    *,
    backend: str,
    model: str | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Audit rendered 22% / 55% / 85% mechanism keyframes with Gemini 4 Hydrogen / Frontier VLM."""
    sys_p = (
        "You are a strict Code-Video visual quality inspector (Gemini 4 Hydrogen standard). "
        "Inspect the 3 rendered 1080p animation keyframes (at 22%, 55%, 85% duration) using read_file directly. "
        "Check 6 dimensions: (1) zero text/label overlap or collisions, (2) zero out-of-bounds or subtitle-zone (y>930) clipping, "
        "(3) math/formula/number accuracy matching the original PPT, (4) clean Chinese + symbol rendering with zero tofu boxes, "
        "(5) clear visual progression and meaningful motion from 22% -> 55% -> 85%, (6) readable academic aesthetics. "
        "Return STRICT JSON ONLY: {\"passed\": true/false, \"defects\": [...], \"fix_instructions\": \"...\"}."
    )
    usr_p = (
        f"Slide headline: {slide_spec.get('headline', '')}\n"
        f"Mechanism brief: {slide_spec.get('mechanism_brief', '')}\n"
        f"Original PPT texts: {slide_meta.get('texts', [])[:8]}\n"
        "Attached images: 22%, 55%, and 85% rendered 1080p keyframes."
    )
    imgs: list[Path] = list(keyframe_pngs)
    raw = call_frontier_llm(
        backend=backend,
        system_prompt=sys_p,
        user_prompt=usr_p,
        image_paths=imgs,
        model=model,
        base_url=base_url,
        agent="codevideo_hydrogen_inspector" if backend == "agy" else None,
        temperature=0.1,
        max_tokens=2048,
        timeout_s=300.0,
    )
    res = _extract_json_block(raw)
    return {
        "passed": bool(res.get("passed", False)),
        "defects": list(res.get("defects") or []),
        "fix_instructions": str(res.get("fix_instructions") or ""),
    }


def author_qa_plan(
    extracted_deck: dict[str, Any],
    storyboard: dict[str, Any],
    work_dir: Path,
    *,
    backend: str,
    model: str | None = None,
    base_url: str | None = None,
    n_qa: int = 3,
) -> Path:
    """Author 3-4 course-grounded Live Danmaku Q&A episodes matching render_live_qa_all.py schema."""
    qa_path = work_dir / "qa_plan.json"
    if qa_path.is_file():
        return qa_path

    slides = extracted_deck.get("slides", [])
    compact = [
        f"P{s['visible_page']}: {s.get('title','')} :: {' | '.join(s.get('texts', []))[:260]}"
        for s in slides[:60]
    ]
    sys_p = (
        "You are a senior university professor and interactive MOOC producer. "
        f"Design {n_qa} deeply course-grounded live classroom danmaku Q&A episodes strictly faithful to the PPT content. "
        "Teacher tone must be calm, rigorous, and professorial (never jumpy or cartoonish). "
        "Return STRICT valid JSON only."
    )
    usr_p = (
        "Slides:\n" + "\n".join(compact) + "\n\n"
        "Output a JSON object `{\"episodes\": [...]}` where each episode contains:\n"
        "- `id` (e.g. 'qa_01'), `insert_after_page` (int page), `badge` (e.g. 'P6+ · 实时答疑 #1'),\n"
        "- `student_name` (Chinese name), `student_gender` ('male'|'female'),\n"
        "- `question_text` (25-45 chars realistic student question),\n"
        "- `opening_text` (18-32 chars calm professor acknowledgement & transition),\n"
        "- `closing_text` (18-30 chars calm summary returning to main lecture),\n"
        "- `topic_title` (<=24 chars), `takeaway_title` (<=20 chars), `takeaway_bullets` (list of 2 strings <=32 chars),\n"
        "- `answer_beats` (length 2; each has `narration` 45-75 chars, `subtitle` <=38 chars, `highlight_text` <=24 chars),\n"
        "- `board_spec` (matching `formula_step_derivation` or `compare_live_sim` schema with rich structured steps/examples/bullets)."
    )
    raw = call_frontier_llm(
        backend=backend,
        system_prompt=sys_p,
        user_prompt=usr_p,
        model=model,
        base_url=base_url,
        max_tokens=8192,
    )
    parsed = _extract_json_block(raw)
    plan_obj = parsed if isinstance(parsed, dict) and "episodes" in parsed else {"episodes": parsed}
    plan_obj.setdefault("theme_id", storyboard.get("theme_id", extracted_deck.get("recommended_theme", "math_obsidian")))
    qa_path.write_text(json.dumps(plan_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return qa_path


def write_agent_handoff_bundle(
    extracted_deck: dict[str, Any],
    work_dir: Path,
    *,
    course_slug: str,
    course_tag: str,
    course_code: str,
    n_qa: int = 3,
) -> Path:
    """Write structured handoff request for Antigravity + Gemini 4 Hydrogen direct authoring."""
    bundle = {
        "mode": "agent_handoff",
        "policy": "ZERO weak local LLM (Qwen3.6-35B-A3B prohibited). Author via Antigravity / Frontier Coding Agent + Gemini 4 Hydrogen visual inspection.",
        "course_slug": course_slug,
        "course_tag": course_tag,
        "course_code": course_code,
        "recommended_theme": extracted_deck.get("recommended_theme"),
        "visible_slide_count": extracted_deck.get("visible_slide_count"),
        "extracted_deck_json": str(work_dir / "extracted/extracted_deck.json"),
        "expected_outputs": {
            "storyboard_json": str(work_dir / "storyboard.json"),
            "animations_dir": str(work_dir / "animations"),
            "qa_plan_json": str(work_dir / "qa_plan.json"),
        },
        "n_qa_requested": n_qa,
        "resume_command": (
            f"source /root/fh2/smartcourse/film_qa_v2/env.sh && "
            f"\"$FILM_V2_PYTHON\" \"$FILM_V2_ROOT/repo/live_qa_proto/hit_offline_pipeline.py\" "
            f"--pptx {extracted_deck.get('pptx_path')} --work-dir {work_dir} "
            f"--director-backend prebuilt --matte-backend birefnet_vitmatte --pause-qwen --keep-raw"
        ),
    }
    out = work_dir / "agent_handoff_request.json"
    out.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return out
