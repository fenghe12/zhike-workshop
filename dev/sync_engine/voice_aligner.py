"""Module 2: Qwen4 narration planner, CosyVoice3 TTS wrapper, and SenseVoice CTC monotonic DP fuzzy aligner.

Satisfies Requirement #2:
- Never relies on fragile exact keyword lookup for mixed CJK/English, code identifiers (gw, DrawDots),
  or math expressions (l≈200).
- Synthesizes per-sentence audio via CosyVoice 3 to establish exact ground-truth sentence boundary
  anchors [sent_start_s, sent_end_s] on the single continuous lecture WAV.
- Extracts frame-level CTC token timestamps from SenseVoice ONNX and runs monotonic fuzzy DP
  alignment (script ground-truth tokens vs SenseVoice CTC tokens) strictly inside each sentence's
  exact anchor window, linearly interpolating unmatched code/math tokens between left/right anchors
  so zero timing drift propagates across a slide.
"""
from __future__ import annotations

import base64
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path
from typing import Any

import numpy as np

from dev.sync_engine.contracts import NarrationSentence, SlideRevealPlan, SubElementBox, VisualCueSpec, WordTimestamp
from dev.sync_engine.gemini_client import call_gemini_json

SR = 16000
VALID_CUE_PRIMITIVES = frozenset(
    {
        "none",
        "multiply_highlight",
        "clean_underline",
        "hairline_frame",
        "figure_module_lightup",
        "soft_focus_zoom",
        "outer_frame_and_backref",
    }
)


def _strip_proxies_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _img_to_data_url(img_path: Path | str, max_side: int = 1024) -> str:
    from PIL import Image
    import io

    im = Image.open(img_path).convert("RGB")
    w, h = im.size
    scale = min(1.0, max_side / float(max(w, h)))
    if scale < 0.99:
        im = im.resize((max(2, int(round(w * scale))), max(2, int(round(h * scale)))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=88)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def call_qwen4_chat(
    *,
    base_url: str,
    model_name: str,
    messages: list[dict[str, Any]],
    max_tokens: int = 1800,
    temperature: float = 0.2,
    timeout_s: float = 180.0,
) -> str:
    """Call local Qwen4-35B-A3B-Strata OpenAI-compatible chat endpoint without proxy interference."""
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model_name,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener = _strip_proxies_opener()
    with opener.open(req, timeout=timeout_s) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    msg = body["choices"][0]["message"]
    content = str(msg.get("content") or "")
    # Strip any <think>...</think> reasoning wrapper cleanly
    content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
    return content


def _extract_json_payload(text: str) -> Any:
    s = str(text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", s, flags=re.DOTALL)
    if m:
        s = m.group(1).strip()
    # Locate outermost JSON object or array
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        i = s.find(open_ch)
        j = s.rfind(close_ch)
        if i != -1 and j > i:
            try:
                return json.loads(s[i : j + 1])
            except json.JSONDecodeError:
                pass
    return json.loads(s)


def normalize_tts_text(text: str) -> str:
    """Make spoken Chinese/mixed lecture text natural for CosyVoice 3 without altering subtitle meaning."""
    s = str(text or "").strip()
    s = re.sub(r"\s+", " ", s)
    # Split camelCase / PascalCase code identifiers ONLY in spoken tts_text so CosyVoice3 pronounces
    # e.g. addEventListener -> "add Event Listener", mousedown -> "mouse down" clearly!
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", s)
    s = re.sub(r"(?i)\bmousedown\b", "mouse down", s)
    s = re.sub(r"(?i)\bmouseup\b", "mouse up", s)
    s = re.sub(r"(?i)\bmousemove\b", "mouse move", s)
    # Convert standalone math symbols gently into speakable words
    repls = [
        ("≈", "约等于"),
        ("≥", "大于等于"),
        ("≤", "小于等于"),
        ("≠", "不等于"),
        ("→", "到"),
        ("×", "乘以"),
        ("±", "正负"),
        ("°", "度"),
    ]
    for k, v in repls:
        s = s.replace(k, v)
    return re.sub(r"\s+", " ", s).strip()


def _box_iou(a: list[float], b: list[float]) -> float:
    ax0, ay0, ax1, ay1 = a[0], a[1], a[0] + a[2], a[1] + a[3]
    bx0, by0, bx1, by1 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    union = max(1e-6, a[2] * a[3] + b[2] * b[3] - inter)
    return inter / union


def apply_figure_modules_to_plan(
    plan: SlideRevealPlan,
    raw_modules_by_step: dict[str, list[dict[str, Any]]],
) -> int:
    """Validate, ink-snap, and attach semantic `figure_module` SubElementBoxes onto a SlideRevealPlan.
    Accepts either figure-local `bbox_1000: [x0, y0, x1, y1]` (in 0..1000) or slide-normalized `bbox_norm: [x, y, w, h]`.
    """
    from PIL import Image
    from dev.sync_engine.cue_renderer import estimate_ink_mask

    if not raw_modules_by_step or not Path(plan.orig_ref_png).is_file():
        return 0
    orig_rgb = np.array(Image.open(plan.orig_ref_png).convert("RGB"), dtype=np.uint8)
    bg_rgb = np.array(Image.open(plan.state0_png).convert("RGB"), dtype=np.uint8) if Path(plan.state0_png).is_file() else None
    h, w = orig_rgb.shape[:2]

    crop_by_step = {str(fc.get("step_id", "")): fc for fc in (plan.figure_crops or [])}
    step_by_id = {st.step_id: st for st in plan.steps}
    added = 0

    for sid, mod_list in raw_modules_by_step.items():
        if not isinstance(mod_list, list) or not mod_list:
            continue
        fc = crop_by_step.get(sid)
        fig_bb = list(fc["bbox_norm"]) if fc else (list(step_by_id[sid].bbox_norm) if sid in step_by_id else [0.0, 0.0, 1.0, 1.0])
        ob_id = str(fc.get("outer_block_id", f"fig_{sid}")) if fc else f"fig_{sid}"

        verified: list[SubElementBox] = []
        for raw in mod_list[:6]:
            if not isinstance(raw, dict):
                continue
            label = str(raw.get("label") or raw.get("text") or "").strip()[:100]
            bb: list[float] | None = None
            if isinstance(raw.get("bbox_1000"), list) and len(raw["bbox_1000"]) == 4:
                x0n, y0n, x1n, y1n = [max(0.0, min(1000.0, float(v))) / 1000.0 for v in raw["bbox_1000"]]
                if x1n > x0n + 0.04 and y1n > y0n + 0.04:
                    bb = [
                        round(fig_bb[0] + x0n * fig_bb[2], 5),
                        round(fig_bb[1] + y0n * fig_bb[3], 5),
                        round((x1n - x0n) * fig_bb[2], 5),
                        round((y1n - y0n) * fig_bb[3], 5),
                    ]
            elif isinstance(raw.get("bbox_norm"), list) and len(raw["bbox_norm"]) == 4:
                bx, by, bw, bh = [float(v) for v in raw["bbox_norm"]]
                if bw > 0.03 and bh > 0.03:
                    bb = [round(max(0.0, bx), 5), round(max(0.0, by), 5), round(min(1.0 - max(0.0, bx), bw), 5), round(min(1.0 - max(0.0, by), bh), 5)]
            if bb is None:
                continue
            # Reject redundant full-figure boxes (> 84% of parent figure) or tiny specks
            fig_area = max(1e-5, fig_bb[2] * fig_bb[3])
            if (bb[2] * bb[3]) > 0.84 * fig_area or bb[2] < 0.035 or bb[3] < 0.035:
                continue
            # Deduplicate overlapping boxes
            if any(_box_iou(bb, v.bbox_norm) > 0.65 for v in verified):
                continue
            # Verify real ink density inside the box so Gemini never lights up empty whitespace!
            px0, py0 = max(0, int(bb[0] * w)), max(0, int(bb[1] * h))
            px1, py1 = min(w, int((bb[0] + bb[2]) * w)), min(h, int((bb[1] + bb[3]) * h))
            if px1 - px0 < 16 or py1 - py0 < 16:
                continue
            roi = orig_rgb[py0:py1, px0:px1]
            ink = estimate_ink_mask(roi, None)
            if float(np.mean(ink)) < 0.012:
                continue
            mi = len(verified) + 1
            verified.append(
                SubElementBox(
                    sub_id=f"{sid}_mod{mi:02d}",
                    kind="figure_module",
                    text=label or f"模块 {mi}",
                    bbox_norm=bb,
                    parent_step_id=sid,
                    outer_block_id=ob_id,
                    outer_block_bbox_norm=list(fig_bb),
                    bbox_source="gemini_helium_ink_snapped",
                )
            )
        if len(verified) >= 2:
            if sid == "step_00":
                plan.state0_sub_elements = [se for se in plan.state0_sub_elements if se.kind != "figure_module"] + verified
            elif sid in step_by_id:
                step_by_id[sid].sub_elements = [se for se in step_by_id[sid].sub_elements if se.kind != "figure_module"] + verified
            added += len(verified)
    return added


def extract_figure_modules_gemini(
    plan: SlideRevealPlan,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
) -> int:
    """Use `gemini-helium` Vision to localize 2-5 logical modules inside complex bitmap figures/flowcharts."""
    crops = [fc for fc in (plan.figure_crops or []) if not fc.get("has_native_group_modules") and Path(str(fc.get("crop_png", ""))).is_file()]
    if not crops:
        return 0
    raw_by_step: dict[str, list[dict[str, Any]]] = {}
    for fc in crops:
        prompt = (
            f"这是高校课件第 {plan.slide_num} 页（标题：{plan.title_text or '无标题'}）中的一张大图/流程图裁剪图。\n"
            "请判断它是否包含 2–5 个老师讲课时可以依次单独点亮讲解的独立视觉模块、步骤节点、子图或关键区域（例如流程图节点、系统架构模块、多子图面板、坐标图的关键峰区）。\n"
            "如果是，请按讲解顺序输出每个模块的简短中文名称 `label` 和在当前裁剪图中的精确矩形坐标 `bbox_1000: [x0, y0, x1, y1]`（整数范围 0–1000，紧贴模块边缘，避免重叠）。\n"
            "如果只是一张普通装饰图、单张照片或无法拆分的简单图标，请返回 `{\"modules\": []}`。\n"
            '只输出合法 JSON：{"modules": [{"label": "输入层", "bbox_1000": [50, 120, 260, 860]}]}'
        )
        try:
            parsed = call_gemini_json(
                prompt=prompt,
                image_paths=[fc["crop_png"]],
                api_key=api_key,
                base_url=base_url,
                model=model,
                temperature=0.1,
                max_output_tokens=900,
            )
            mods = parsed.get("modules", []) if isinstance(parsed, dict) else []
            if isinstance(mods, list) and mods:
                raw_by_step[str(fc["step_id"])] = mods
        except Exception:
            continue
    return apply_figure_modules_to_plan(plan, raw_by_step)


def _build_narration_prompt(plan: SlideRevealPlan, course_title: str) -> str:
    step_desc = []
    if plan.state0_sub_elements:
        step_desc.append(
            {
                "step_id": "step_00",
                "kind": "initial_visible_content",
                "text": " ".join(se.text for se in plan.state0_sub_elements[:8])[:220],
                "sub_elements": [
                    {"sub_id": se.sub_id, "kind": se.kind, "text": se.text[:100]}
                    for se in plan.state0_sub_elements[:16]
                ],
            }
        )
    for st in plan.steps:
        subs = [
            {"sub_id": se.sub_id, "kind": se.kind, "text": se.text[:100]}
            for se in st.sub_elements[:14]
        ]
        step_desc.append(
            {
                "step_id": st.step_id,
                "kind": st.kind,
                "text": st.text[:220],
                "sub_elements": subs,
            }
        )

    return (
        f"你是高校精品慕课讲师。请结合这页课件图片（第 {plan.slide_num} 页，标题：{plan.title_text or '无标题'}，"
        f"课程：{course_title or '大学课程'}）和下面提取出的逐步出现步骤与细粒度子元素清单，编写自然流畅的中文讲课逐句讲稿。\n"
        "严格要求：\n"
        "1. 必须覆盖所有非 step_00 步骤 step_id，并按步骤顺序推进（不能跳过任何一步，也不能提前剧透未出现的步骤）；step_00 表示开场已在屏幕上的常驻内容（如代码块、初始公式、大图模块），无需放入 reveal_step_ids，但讲解时应精准指定对应 sub_id。\n"
        "2. 每句话 16–45 个字，口语自然清晰，像真老师一边放 PPT 一边讲解；全页 4–8 句话。\n"
        "3. 每句话指定：\n"
        "   - reveal_step_ids: 本句触发新出现的 step_id 列表（不能填 step_00；若本句细讲已出现的代码行/表格行/图内模块，填 []）。\n"
        "   - cue_primitive: 采用“5+1 零裁切外稳内动”视觉提示，严格从 ['none', 'multiply_highlight', 'clean_underline', 'hairline_frame', 'figure_module_lightup'] 中选择：\n"
        "     * 'none'：开场引入句、承上启下的过渡句、或概括性收尾句，不提具体某一行或某模块时，必须选 'none'（画面保持干净不乱画）！\n"
        "     * 'multiply_highlight'：讲解具体代码行、表格行、或正文要点时使用（左向右正片叠底荧光扫亮，文字 100% 锐利），并精准填对应 sub_id；\n"
        "     * 'clean_underline'：讲解单行公式、单行短结论或核心定义时使用（墨迹下方 5px 手绘感下划线）；\n"
        "     * 'hairline_frame'：讲解独立子图、重点小卡片或局部框块时使用（2px 无底色手绘感极细圆角外框）；\n"
        "     * 'figure_module_lightup'：当子元素 kind=='figure_module'（复杂大图/流程图里的第 1/2/3 个模块）时使用，整图微暗，逐模块像开灯一样单独点亮！\n"
        "   - cue_target_sub_id: 精准填写与本句讲解内容完全匹配的 sub_id（严禁指错行！）；若 cue_primitive=='none' 填 ''。\n"
        "   - cue_backref_step_id: 仅当回看前面已出现的整个 step_id 且无更细 sub_id 时填写，否则 ''。\n"
        "   - cue_keyword: 本句中触发该提示的 2–6 字核心关键词（必须原样出现在 subtitle_text 中；cue_primitive=='none' 时填 ''）。\n"
        "4. 只输出合法 JSON，格式如下：\n"
        '{"sentences": [{"subtitle_text": "...", "reveal_step_ids": ["step_01"], '
        '"cue_primitive": "multiply_highlight", "cue_target_sub_id": "step_01_ln01", "cue_backref_step_id": "", "cue_keyword": "..."}]}\n\n'
        f"步骤与子元素清单 JSON：\n{json.dumps(step_desc, ensure_ascii=False)}"
    )


def plan_slide_narration_gemini(
    plan: SlideRevealPlan,
    *,
    course_title: str = "",
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
) -> list[NarrationSentence]:
    """Use `gemini-helium` Vision to plan lecture sentences bound to steps, fine lines, and figure modules."""
    prompt = _build_narration_prompt(plan, course_title)
    raw_sentences: list[dict[str, Any]] = []
    try:
        parsed = call_gemini_json(
            prompt=prompt,
            image_paths=[plan.orig_ref_png],
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=0.2,
            max_output_tokens=1800,
        )
        if isinstance(parsed, dict) and isinstance(parsed.get("sentences"), list):
            raw_sentences = parsed["sentences"]
        elif isinstance(parsed, list):
            raw_sentences = parsed
    except Exception:
        raw_sentences = []
    return _sanitize_and_bind_sentences(plan, raw_sentences)


def plan_slide_narration_qwen4(
    plan: SlideRevealPlan,
    *,
    qwen4_base_url: str,
    qwen4_model: str = "qwen4-35b-a3b-ultra",
    course_title: str = "",
) -> list[NarrationSentence]:
    """Legacy local OpenAI-compatible planner (kept only if explicitly requested via --qwen4-url)."""
    prompt = _build_narration_prompt(plan, course_title)
    raw_sentences: list[dict[str, Any]] = []
    try:
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": _img_to_data_url(plan.orig_ref_png, max_side=960)}},
                    {"type": "text", "text": prompt},
                ],
            }
        ]
        resp = call_qwen4_chat(
            base_url=qwen4_base_url,
            model_name=qwen4_model,
            messages=messages,
            max_tokens=1400,
            temperature=0.2,
        )
        parsed = _extract_json_payload(resp)
        if isinstance(parsed, dict) and isinstance(parsed.get("sentences"), list):
            raw_sentences = parsed["sentences"]
        elif isinstance(parsed, list):
            raw_sentences = parsed
    except Exception:
        raw_sentences = []

    return _sanitize_and_bind_sentences(plan, raw_sentences)


def _sanitize_and_bind_sentences(
    plan: SlideRevealPlan,
    raw_sentences: list[dict[str, Any]],
) -> list[NarrationSentence]:
    """Ensure every RevealStep is revealed strictly in order and every sub_id / backref is valid."""
    valid_step_ids = [s.step_id for s in plan.steps]
    valid_step_set = set(valid_step_ids)
    valid_sub_ids: dict[str, str] = {}
    for se in plan.state0_sub_elements:
        valid_sub_ids[se.sub_id] = "step_00"
    for st in plan.steps:
        for se in st.sub_elements:
            valid_sub_ids[se.sub_id] = st.step_id

    out: list[NarrationSentence] = []
    revealed: set[str] = {"step_00"}

    if not raw_sentences:
        # Deterministic structured fallback if LLM returns empty/malformed JSON
        if not plan.steps:
            txt = f"这一页我们来看{plan.title_text or '本节的核心内容'}。"
            return [
                NarrationSentence(
                    sentence_idx=0,
                    beat_id=f"s{plan.slide_num:02d}_b01",
                    subtitle_text=txt,
                    tts_text=normalize_tts_text(txt),
                    reveal_step_ids=[],
                    cue_primitive="none",
                )
            ]
        for idx, st in enumerate(plan.steps):
            snippet = re.sub(r"\s+", " ", st.text).strip()[:28]
            txt = f"接下来看这一部分内容，重点关注{snippet}。" if snippet else f"接下来看第{idx + 1}部分画面内容。"
            sub_id = st.sub_elements[0].sub_id if st.sub_elements else ""
            prim = "multiply_highlight" if st.kind in ("table", "code_block") else ("clean_underline" if st.kind == "text_block" else "soft_focus_zoom")
            out.append(
                NarrationSentence(
                    sentence_idx=idx,
                    beat_id=f"s{plan.slide_num:02d}_b{idx + 1:02d}",
                    subtitle_text=txt,
                    tts_text=normalize_tts_text(txt),
                    reveal_step_ids=[st.step_id],
                    cue_primitive=prim,
                    cue_target_sub_id=sub_id,
                    cue_keyword=snippet[:4] if snippet else "重点",
                )
            )
        return out

    for raw in raw_sentences:
        if not isinstance(raw, dict):
            continue
        sub_txt = str(raw.get("subtitle_text") or "").strip()
        if not sub_txt:
            continue
        req_steps = [str(x) for x in (raw.get("reveal_step_ids") or []) if str(x) in valid_step_set and str(x) not in revealed]
        for sid in req_steps:
            revealed.add(sid)

        prim = str(raw.get("cue_primitive") or "none").strip()
        if prim not in VALID_CUE_PRIMITIVES:
            prim = "clean_underline"

        sub_id = str(raw.get("cue_target_sub_id") or "").strip()
        if sub_id and sub_id not in valid_sub_ids:
            sub_id = ""
        # Ensure target sub_element belongs to an already-revealed step
        if sub_id and valid_sub_ids[sub_id] not in revealed:
            owner = valid_sub_ids[sub_id]
            if owner in valid_step_set:
                req_steps.append(owner)
                revealed.add(owner)

        backref = str(raw.get("cue_backref_step_id") or "").strip()
        if prim == "outer_frame_and_backref":
            if backref not in revealed or (req_steps and backref in req_steps):
                prim = "clean_underline"
                backref = ""
        else:
            backref = ""

        kw = str(raw.get("cue_keyword") or "").strip()
        if kw and kw not in sub_txt:
            kw = ""

        idx = len(out)
        out.append(
            NarrationSentence(
                sentence_idx=idx,
                beat_id=f"s{plan.slide_num:02d}_b{idx + 1:02d}",
                subtitle_text=sub_txt,
                tts_text=normalize_tts_text(sub_txt),
                reveal_step_ids=req_steps,
                cue_primitive=prim,
                cue_target_sub_id=sub_id,
                cue_backref_step_id=backref,
                cue_keyword=kw,
            )
        )

    # Guarantee 100% of steps are revealed before slide ends
    missing = [sid for sid in valid_step_ids if sid not in revealed]
    if missing:
        if not out:
            return _sanitize_and_bind_sentences(plan, [])
        for i, sid in enumerate(missing):
            target_idx = min(len(out) - 1, max(0, len(out) - len(missing) + i))
            out[target_idx].reveal_step_ids.append(sid)
            revealed.add(sid)

    # Prevent staring at a completely blank State 0 canvas on sentence 0 when no title/content is visible yet!
    if out and plan.steps and not out[0].reveal_step_ids and not plan.state0_sub_elements and Path(plan.state0_png).is_file():
        try:
            from PIL import Image
            s0_arr = np.array(Image.open(plan.state0_png).convert("RGB"), dtype=np.float32)
            if float(np.std(s0_arr)) < 6.0:
                first_sid = plan.steps[0].step_id
                # Pull first_sid forward onto sentence 0 so the slide never opens on 5s of pure blank screen
                for s_later in out[1:]:
                    if first_sid in s_later.reveal_step_ids:
                        s_later.reveal_step_ids.remove(first_sid)
                if first_sid not in out[0].reveal_step_ids:
                    out[0].reveal_step_ids.insert(0, first_sid)
        except Exception:
            pass

    # Ensure monotonic step ordering across sentences
    order_pos = {sid: idx for idx, sid in enumerate(valid_step_ids)}
    for s in out:
        s.reveal_step_ids.sort(key=lambda sid: order_pos.get(sid, 999))
    return out


# ---------------------------------------------------------------------------
# CosyVoice 3 per-sentence synthesis + exact ground-truth sentence anchors
# ---------------------------------------------------------------------------


def read_wav_duration_s(wav_path: Path | str) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        return round(wf.getnframes() / float(max(1, wf.getframerate())), 4)


def concat_sentence_wavs(
    sentences: list[NarrationSentence],
    out_wav: Path | str,
    sample_rate: int = SR,
) -> tuple[Path, float]:
    """Concatenate per-sentence WAVs into one continuous slide WAV while recording exact [start_s, end_s] anchors."""
    chunks: list[np.ndarray] = []
    cursor_samples = 0
    for idx, s in enumerate(sentences):
        wp = Path(s.wav_path)
        with wave.open(str(wp), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            sr_in = wf.getframerate()
            pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            if wf.getnchannels() > 1:
                pcm = pcm.reshape(-1, wf.getnchannels()).mean(axis=1)
        if sr_in != sample_rate and len(pcm) > 0:
            new_len = max(1, int(round(len(pcm) * sample_rate / float(sr_in))))
            x_old = np.linspace(0.0, 1.0, len(pcm))
            x_new = np.linspace(0.0, 1.0, new_len)
            pcm = np.interp(x_new, x_old, pcm).astype(np.float32)

        dur_s = len(pcm) / float(sample_rate)
        pause_s = float(s.pause_after_s) if idx < len(sentences) - 1 else max(0.30, float(s.pause_after_s))
        pause_samples = int(round(pause_s * sample_rate))

        s.start_s = round(cursor_samples / float(sample_rate), 4)
        s.audio_dur_s = round(dur_s, 4)
        s.end_s = round((cursor_samples + len(pcm) + pause_samples) / float(sample_rate), 4)

        chunks.append(pcm)
        if pause_samples > 0:
            chunks.append(np.zeros(pause_samples, dtype=np.float32))
        cursor_samples += len(pcm) + pause_samples

    full = np.concatenate(chunks, axis=0) if chunks else np.zeros(sample_rate // 2, dtype=np.float32)
    s16 = np.clip(full * 32767.0, -32768, 32767).astype(np.int16)
    out_p = Path(out_wav)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_p), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(s16.tobytes())
    return out_p, round(len(full) / float(sample_rate), 4)


def synthesize_course_sentences_cosyvoice3(
    jobs: list[dict[str, str]],
    *,
    work_dir: Path | str,
    assets_bundle_dir: Path | str,
    cosyvoice_python: Path | str,
    gpu_index: str,
    prompt_wav: Path | str | None = None,
    instruction: str = "You are a helpful assistant. 请用清晰、温和、自然平稳的高校女讲师中文授课语气朗读，避免夸张感叹。<|endofprompt|>",
    num_workers: int = 1,
) -> dict[str, dict[str, Any]]:
    """Batch-synthesize sentences on ONE single physical GPU with speaker embedding caching and optional same-GPU worker sharding."""
    work_p = Path(work_dir)
    work_p.mkdir(parents=True, exist_ok=True)
    ab = Path(assets_bundle_dir)
    cand_models = [
        ab / "models/Fun-CosyVoice3-0.5B-2512",
        ab / "models/CosyVoice/Fun-CosyVoice3-0.5B",
        ab / "models/Fun-CosyVoice3-0.5B",
    ]
    model_dir = next((p for p in cand_models if p.is_dir()), cand_models[0])
    if prompt_wav is None:
        cand_prompts = [
            ab / "assets/voices/FireRedTTS_prompt_1.wav",
            ab / "assets/voice/teacher_zh_ref.wav",
            ab / "repos/CosyVoice-local/asset/zero_shot_prompt.wav",
        ]
        prompt_p = next((p for p in cand_prompts if p.is_file()), cand_prompts[0])
    else:
        prompt_p = Path(prompt_wav)

    # Filter already cached WAVs so reruns are instantaneous
    pending = [j for j in jobs if not (Path(j["out"]).is_file() and Path(j["out"]).stat().st_size > 1600)]
    results: dict[str, dict[str, Any]] = {}
    for j in jobs:
        op = Path(j["out"])
        if op.is_file() and op.stat().st_size > 1600:
            results[j["id"]] = {"wav_path": str(op), "dur_s": read_wav_duration_s(op), "cached": True}

    if not pending:
        return results

    n_w = max(1, min(int(num_workers), 4, max(1, len(pending) // 40)))
    shards: list[list[dict[str, str]]] = [pending[i::n_w] for i in range(n_w)]
    procs: list[tuple[int, subprocess.Popen, Path, Path]] = []

    for wi, shard in enumerate(shards):
        if not shard:
            continue
        jobs_json = work_p / f"cosyvoice_batch_jobs_w{wi}.json"
        res_json = work_p / f"cosyvoice_batch_res_w{wi}.json"
        worker_py = work_p / f"_cosyvoice_batch_worker_w{wi}.py"
        log_p = work_p / f"cosyvoice_w{wi}.log"
        tmp_p = work_p / f"tmp_w{wi}"
        tmp_p.mkdir(parents=True, exist_ok=True)
        jobs_json.write_text(json.dumps(shard, ensure_ascii=False, indent=2), encoding="utf-8")

        worker_code = f'''
import json, os, sys, time, types, wave
from pathlib import Path
AB = Path({str(ab)!r})
TMP = Path({str(tmp_p)!r})
TMP.mkdir(parents=True, exist_ok=True)
os.environ.update({{
    "CUDA_VISIBLE_DEVICES": {str(gpu_index)!r},
    "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4", "OPENBLAS_NUM_THREADS": "4",
    "TMPDIR": str(TMP), "TEMP": str(TMP), "TMP": str(TMP),
    "XDG_CACHE_HOME": str(AB / "cache/xdg"),
    "MODELSCOPE_CACHE": str(AB / "cache/modelscope"),
    "HF_HOME": str(AB / "cache/hf"),
    "TORCH_HOME": str(AB / "cache/torch"),
    "MODELSCOPE_OFFLINE": "1", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
}})
for p in [str(AB / "repos/CosyVoice-local"), str(AB / "repos/CosyVoice-local/third_party/Matcha-TTS")]:
    if p not in sys.path:
        sys.path.insert(0, p)
for _u in ("wetext", "gdown", "wget", "pyworld"):
    if _u not in sys.modules:
        sys.modules[_u] = types.ModuleType(_u)
import torch
torch.set_num_threads(4)
import numpy as np
import scipy.signal
from cosyvoice.cli.cosyvoice import CosyVoice3

model = CosyVoice3({str(model_dir)!r}, load_trt=False, fp16=True)
spk_id = ""
try:
    model.add_zero_shot_spk({instruction!r}, {str(prompt_p)!r}, "lecturer_zh")
    spk_id = "lecturer_zh"
except Exception:
    spk_id = ""
jobs = json.loads(Path({str(jobs_json)!r}).read_text(encoding="utf-8"))
out_res = {{}}
for idx, j in enumerate(jobs):
    t0 = time.time()
    op = Path(j["out"])
    if op.is_file() and op.stat().st_size > 1600:
        continue
    gen = model.inference_instruct2(j["tts_text"], {instruction!r}, {str(prompt_p)!r}, zero_shot_spk_id=spk_id, stream=False)
    chunks = [r["tts_speech"].detach().cpu().numpy().reshape(-1) for r in gen]
    wav = np.concatenate(chunks, axis=0) if chunks else np.zeros(8000, dtype=np.float32)
    sr_in = int(getattr(model, "sample_rate", 24000))
    if sr_in != 16000:
        wav = scipy.signal.resample_poly(wav, 16000, sr_in).astype(np.float32)
    peak = float(np.max(np.abs(wav))) if len(wav) else 0.0
    if peak > 0.96:
        wav = wav * (0.94 / peak)
    s16 = np.clip(wav * 32767.0, -32768, 32767).astype(np.int16)
    op.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(op), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(s16.tobytes())
    dur = round(len(s16) / 16000.0, 4)
    out_res[j["id"]] = {{"wav_path": str(op), "dur_s": dur, "elapsed_s": round(time.time() - t0, 2)}}
    if (idx + 1) % 10 == 0 or idx + 1 == len(jobs):
        print(f"[CosyVoice3 w{wi}] {{idx + 1}}/{{len(jobs)}} done ({{dur:.2f}}s, {{time.time()-t0:.1f}}s/utt)", flush=True)
Path({str(res_json)!r}).write_text(json.dumps(out_res, ensure_ascii=False, indent=2), encoding="utf-8")
'''
        worker_py.write_text(worker_code, encoding="utf-8")
        env = os.environ.copy()
        env.pop("LD_LIBRARY_PATH", None)
        env["CUDA_VISIBLE_DEVICES"] = str(gpu_index)
        env["OMP_NUM_THREADS"] = "4"
        env["MKL_NUM_THREADS"] = "4"
        env["OPENBLAS_NUM_THREADS"] = "4"
        env["PYTHONPATH"] = str(ab / "envs/cosyvoice3/lib/python3.12/site-packages")
        lf = log_p.open("wb")
        proc = subprocess.Popen([str(cosyvoice_python), str(worker_py)], env=env, stdout=lf, stderr=subprocess.STDOUT)
        procs.append((wi, proc, res_json, log_p))

    for wi, proc, res_json, log_p in procs:
        rc = proc.wait(timeout=7200)
        if rc != 0 or not res_json.is_file():
            tail = log_p.read_text(encoding="utf-8", errors="ignore")[-1500:] if log_p.is_file() else ""
            raise RuntimeError(f"CosyVoice3 worker w{wi} failed (rc={rc}): {tail}")
        results.update(json.loads(res_json.read_text(encoding="utf-8")))
    return results


# ---------------------------------------------------------------------------
# SenseVoice ONNX CTC Frame-Level Timestamps + Monotonic Fuzzy DP Alignment
# ---------------------------------------------------------------------------


def _mel_filterbank(sr: int = 16000, n_fft: int = 512, n_mels: int = 80, f_min: float = 20.0, f_max: float = 8000.0) -> np.ndarray:
    h2m = lambda f: 1127.0 * np.log(1.0 + f / 700.0)
    m2h = lambda m: 700.0 * (np.exp(m / 1127.0) - 1.0)
    bins = np.floor((n_fft + 1) * m2h(np.linspace(h2m(f_min), h2m(f_max), n_mels + 2)) / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        fl, fc, fr = bins[m - 1], bins[m], bins[m + 1]
        if fc > fl:
            fb[m - 1, fl:fc] = (np.arange(fl, fc) - fl) / float(fc - fl)
        if fr > fc:
            fb[m - 1, fc:fr] = (fr - np.arange(fc, fr)) / float(fr - fc)
    return fb


class SenseVoiceCTCAligner:
    """CPU SenseVoice-Small-INT8 ONNX extracting real CTC frame-level token timestamps."""

    def __init__(self, model_dir: Path | str) -> None:
        import onnxruntime as ort  # type: ignore[import-untyped]

        mdir = Path(model_dir)
        self.sess = ort.InferenceSession(str(mdir / "model.int8.onnx"), providers=["CPUExecutionProvider"])
        meta = self.sess.get_modelmeta().custom_metadata_map
        self.lfr_m = int(meta.get("lfr_window_size", 7))
        self.lfr_n = int(meta.get("lfr_window_shift", 6))
        self.neg_mean = np.array([float(v) for v in meta["neg_mean"].split(",")], dtype=np.float32)
        self.inv_std = np.array([float(v) for v in meta["inv_stddev"].split(",")], dtype=np.float32)
        self.lang_zh = int(meta.get("lang_zh", 3))
        self.lang_auto = int(meta.get("lang_auto", 0))
        self.with_itn = int(meta.get("with_itn", 14))
        self.tokens: dict[int, str] = {}
        for line in (mdir / "tokens.txt").read_text(encoding="utf-8").splitlines():
            ps = line.strip().split()
            if len(ps) >= 2:
                self.tokens[int(ps[-1])] = ps[0]
        self.fb = _mel_filterbank()

    def _ctc_chunk(self, wav_f32: np.ndarray, offset_s: float, lang: str = "auto") -> list[tuple[str, float, float]]:
        x = wav_f32.astype(np.float32) * 32768.0
        if len(x) < 400:
            x = np.pad(x, (0, 400 - len(x)))
        nf = 1 + (len(x) - 400) // 160
        frs = np.lib.stride_tricks.sliding_window_view(x, 400)[::160][:nf].copy()
        frs -= frs.mean(axis=1, keepdims=True)
        frs[:, 1:] -= 0.97 * frs[:, :-1]
        frs[:, 0] *= 0.03
        frs *= ((0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(400) / 399.0)) ** 0.85).astype(np.float32)
        spec = np.fft.rfft(frs, n=512, axis=1)
        feat = np.log(np.maximum((spec.real ** 2 + spec.imag ** 2) @ self.fb.T, 1e-10)).astype(np.float32)
        n_t = feat.shape[0]
        t_lfr = int(np.ceil(n_t / float(self.lfr_n)))
        fp = np.concatenate([np.repeat(feat[0:1], (self.lfr_m - 1) // 2, axis=0), feat], axis=0)
        tp = fp.shape[0]
        lf = np.zeros((t_lfr, self.lfr_m * 80), dtype=np.float32)
        for i in range(t_lfr):
            if self.lfr_m <= tp - i * self.lfr_n:
                lf[i] = fp[i * self.lfr_n : i * self.lfr_n + self.lfr_m].reshape(-1)
            else:
                pad = self.lfr_m - (tp - i * self.lfr_n)
                lf[i] = np.concatenate([fp[i * self.lfr_n :], np.repeat(fp[-1:], pad, axis=0)], axis=0).reshape(-1)
        lf = ((lf + self.neg_mean) * self.inv_std)[None, :, :].astype(np.float32)
        lang_id = self.lang_auto if lang == "auto" else self.lang_zh
        logits = self.sess.run(
            None,
            {
                "x": lf,
                "x_length": np.array([lf.shape[1]], dtype=np.int32),
                "language": np.array([lang_id], dtype=np.int32),
                "text_norm": np.array([self.with_itn], dtype=np.int32),
            },
        )[0][0]
        ids = np.argmax(logits, axis=-1).tolist()
        # SenseVoice prepends 4 special header tokens in the encoder output; frame step is lfr_n * 0.01s = 0.06s
        frame_dur_s = self.lfr_n * 0.01
        header_skip = 4 if len(ids) > 4 else 0
        body_ids = ids[header_skip:]
        n_body = max(1, len(body_ids))
        audio_dur_s = len(wav_f32) / 16000.0
        scale = audio_dur_s / float(n_body * frame_dur_s) if n_body > 0 else 1.0
        # Keep scale bounded near 1.0 so frame timing maps cleanly across chunk duration
        eff_step = frame_dur_s * max(0.75, min(1.25, scale))

        out: list[tuple[str, float, float]] = []
        prev = -1
        for fi, tid in enumerate(body_ids):
            if tid != prev and tid != 0:
                tk = self.tokens.get(tid, "")
                if not (tk.startswith("<|") and tk.endswith("|>")):
                    clean = tk.replace("\u2581", "").strip()
                    if clean:
                        t0 = offset_s + fi * eff_step
                        t1 = min(offset_s + audio_dur_s, t0 + eff_step)
                        # Split multi-char CJK pieces into individual chars evenly
                        if len(clean) > 1 and any("\u4e00" <= c <= "\u9fff" for c in clean):
                            sub_dt = max(0.02, (t1 - t0) / len(clean))
                            for ci, ch in enumerate(clean):
                                out.append((ch, t0 + ci * sub_dt, t0 + (ci + 1) * sub_dt))
                        else:
                            out.append((clean, t0, t1))
            prev = tid
        return out

    def extract_ctc_tokens_wav(self, wav_path: Path | str, *, offset_s: float = 0.0, lang: str = "auto") -> list[tuple[str, float, float]]:
        with wave.open(str(wav_path), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            sr = wf.getframerate()
            pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            if wf.getnchannels() > 1:
                pcm = pcm.reshape(-1, wf.getnchannels()).mean(axis=1)
        if sr != 16000 and len(pcm) > 0:
            new_len = max(1, int(round(len(pcm) * 16000 / float(sr))))
            pcm = np.interp(np.linspace(0, 1, new_len), np.linspace(0, 1, len(pcm)), pcm).astype(np.float32)
        if len(pcm) <= 22 * 16000:
            return self._ctc_chunk(pcm, offset_s=offset_s, lang=lang)
        tokens: list[tuple[str, float, float]] = []
        pos = 0
        chunk_len = 20 * 16000
        while pos < len(pcm):
            seg = pcm[pos : pos + chunk_len]
            if len(seg) >= 400:
                tokens.extend(self._ctc_chunk(seg, offset_s=offset_s + pos / 16000.0, lang=lang))
            pos += chunk_len
        return tokens


_ZH_DIGIT_MAP = {"零": "0", "〇": "0", "一": "1", "二": "2", "两": "2", "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}


def tokenize_script_for_dp(text: str) -> list[str]:
    """Split mixed CJK / English / code / formula text into atomic alignment tokens."""
    # Keep CJK characters single, English words / numbers intact
    raw = re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9_]+", str(text or ""))
    return [tok for tok in raw if tok]


def _norm_tok(tok: str) -> str:
    t = tok.lower().strip()
    if len(t) == 1 and t in _ZH_DIGIT_MAP:
        return _ZH_DIGIT_MAP[t]
    return t


def _token_similarity(a: str, b: str) -> float:
    """Fuzzy similarity in [0, 1] handling CJK chars, digits, and English/code subwords."""
    na, nb = _norm_tok(a), _norm_tok(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    # Substring/prefix match for English code words split by BPE (e.g. 'drawdots' vs 'draw')
    if na.isascii() and nb.isascii():
        if na in nb or nb in na:
            return 0.72 * min(len(na), len(nb)) / float(max(len(na), len(nb))) + 0.25
        # Character-level bigram Jaccard
        sa = {na[i : i + 2] for i in range(max(1, len(na) - 1))}
        sb = {nb[i : i + 2] for i in range(max(1, len(nb) - 1))}
        inter = len(sa & sb)
        if inter > 0:
            return 0.65 * inter / float(len(sa | sb))
    return 0.0


def align_sentence_dp(
    script_text: str,
    ctc_tokens: list[tuple[str, float, float]],
    *,
    sent_start_s: float,
    sent_end_s: float,
    sentence_idx: int,
) -> list[WordTimestamp]:
    """Monotonic fuzzy DP alignment of ground-truth script tokens against SenseVoice CTC tokens,
    strictly bounded inside [sent_start_s, sent_end_s] with anchor interpolation for unmatched code/math tokens.
    """
    gt_tokens = tokenize_script_for_dp(script_text)
    if not gt_tokens:
        return []
    n = len(gt_tokens)
    dur = max(0.15, float(sent_end_s) - float(sent_start_s))

    # Filter CTC tokens inside sentence window
    obs = [(tk, max(sent_start_s, t0), min(sent_end_s, max(t0 + 0.02, t1))) for tk, t0, t1 in ctc_tokens if t1 >= sent_start_s - 0.08 and t0 <= sent_end_s + 0.08]
    m = len(obs)
    if m == 0:
        # Pure sentence-anchor linear fallback when CTC returned no tokens
        dt = dur / float(n)
        return [
            WordTimestamp(
                token=gt_tokens[i],
                start_s=round(sent_start_s + i * dt, 4),
                end_s=round(sent_start_s + (i + 1) * dt, 4),
                sentence_idx=sentence_idx,
                matched=False,
                confidence=0.25,
            )
            for i in range(n)
        ]

    # Needleman-Wunsch monotonic DP maximizing similarity - gap penalty
    gap_gt = -0.35
    gap_obs = -0.20
    dp = np.full((n + 1, m + 1), -1e9, dtype=np.float32)
    bt = np.zeros((n + 1, m + 1), dtype=np.int8)  # 1=diag, 2=up(skip gt), 3=left(skip obs)
    dp[0, 0] = 0.0
    for i in range(1, n + 1):
        dp[i, 0] = dp[i - 1, 0] + gap_gt
        bt[i, 0] = 2
    for j in range(1, m + 1):
        dp[0, j] = dp[0, j - 1] + gap_obs
        bt[0, j] = 3

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            sim = _token_similarity(gt_tokens[i - 1], obs[j - 1][0])
            # Encourage diagonal matching when similarity >= 0.45, otherwise mild mismatch cost
            sub_score = (1.25 * sim) if sim >= 0.45 else -0.55
            s_diag = dp[i - 1, j - 1] + sub_score
            s_up = dp[i - 1, j] + gap_gt
            s_left = dp[i, j - 1] + gap_obs
            if s_diag >= s_up and s_diag >= s_left:
                dp[i, j] = s_diag
                bt[i, j] = 1
            elif s_up >= s_left:
                dp[i, j] = s_up
                bt[i, j] = 2
            else:
                dp[i, j] = s_left
                bt[i, j] = 3

    # Backtrack to find anchored matches
    anchors: dict[int, tuple[float, float, float]] = {}
    i, j = n, m
    while i > 0 or j > 0:
        move = int(bt[i, j])
        if move == 1 and i > 0 and j > 0:
            sim = _token_similarity(gt_tokens[i - 1], obs[j - 1][0])
            if sim >= 0.45:
                anchors[i - 1] = (obs[j - 1][1], obs[j - 1][2], sim)
            i -= 1
            j -= 1
        elif move == 2 and i > 0:
            i -= 1
        elif j > 0:
            j -= 1
        else:
            break

    # Interpolate unmatched tokens strictly between nearest left and right anchors inside [sent_start_s, sent_end_s]
    matched_idx = sorted(anchors.keys())
    out: list[WordTimestamp] = []
    for k in range(n):
        if k in anchors:
            t0, t1, sim = anchors[k]
            out.append(
                WordTimestamp(
                    token=gt_tokens[k],
                    start_s=round(max(sent_start_s, min(sent_end_s, t0)), 4),
                    end_s=round(max(sent_start_s, min(sent_end_s, max(t0 + 0.02, t1))), 4),
                    sentence_idx=sentence_idx,
                    matched=True,
                    confidence=round(float(sim), 3),
                )
            )
            continue

        # Find nearest left & right matched anchors
        left_k = max([x for x in matched_idx if x < k], default=-1)
        right_k = min([x for x in matched_idx if x > k], default=n)
        t_left = anchors[left_k][1] if left_k >= 0 else sent_start_s
        t_right = anchors[right_k][0] if right_k < n else sent_end_s
        if t_right <= t_left + 0.02:
            t_right = min(sent_end_s, t_left + 0.06)
        span_count = max(1, right_k - left_k - 1)
        pos_in_span = k - left_k - 1
        seg_dt = (t_right - t_left) / float(span_count)
        t0 = t_left + pos_in_span * seg_dt
        t1 = t0 + max(0.03, seg_dt)
        out.append(
            WordTimestamp(
                token=gt_tokens[k],
                start_s=round(max(sent_start_s, min(sent_end_s, t0)), 4),
                end_s=round(max(sent_start_s, min(sent_end_s, t1)), 4),
                sentence_idx=sentence_idx,
                matched=False,
                confidence=0.4,
            )
        )
    # Enforce monotonic non-decreasing starts
    for k in range(1, len(out)):
        if out[k].start_s < out[k - 1].start_s:
            out[k].start_s = out[k - 1].start_s
            out[k].end_s = max(out[k].start_s + 0.02, out[k].end_s)
    return out


def align_sentences_to_timeline(
    sentences: list[NarrationSentence],
    aligner: SenseVoiceCTCAligner | None,
) -> tuple[list[WordTimestamp], str, float]:
    """Run per-sentence CTC DP alignment anchored to exact CosyVoice3 boundaries."""
    t0 = time.perf_counter()
    all_words: list[WordTimestamp] = []
    raw_texts: list[str] = []
    for s in sentences:
        ctc_toks: list[tuple[str, float, float]] = []
        if aligner is not None and s.wav_path and Path(s.wav_path).is_file():
            try:
                ctc_toks = aligner.extract_ctc_tokens_wav(s.wav_path, offset_s=s.start_s, lang="auto")
                raw_texts.append("".join(tk for tk, _, _ in ctc_toks))
            except Exception:
                ctc_toks = []
        words = align_sentence_dp(
            s.subtitle_text,
            ctc_toks,
            sent_start_s=s.start_s,
            sent_end_s=s.start_s + max(0.15, s.audio_dur_s),
            sentence_idx=s.sentence_idx,
        )
        all_words.extend(words)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return all_words, " ".join(t for t in raw_texts if t), elapsed_ms


def locate_keyword_time_s(
    sentence: NarrationSentence,
    word_timestamps: list[WordTimestamp],
    keyword: str,
    lead_s: float = 0.12,
) -> float:
    """Find trigger time for a keyword inside a sentence using DP-aligned ground-truth tokens."""
    sent_words = [w for w in word_timestamps if w.sentence_idx == sentence.sentence_idx]
    if not sent_words:
        return round(sentence.start_s, 4)
    kw_toks = tokenize_script_for_dp(keyword)
    if kw_toks:
        n_k = len(kw_toks)
        best_i = -1
        best_score = 0.0
        for i in range(max(1, len(sent_words) - n_k + 1)):
            score = sum(_token_similarity(kw_toks[j], sent_words[i + j].token) for j in range(min(n_k, len(sent_words) - i))) / float(n_k)
            if score > best_score:
                best_score = score
                best_i = i
        if best_i >= 0 and best_score >= 0.55:
            t_hit = sent_words[best_i].start_s - lead_s
            return round(max(sentence.start_s, min(sentence.start_s + sentence.audio_dur_s - 0.15, t_hit)), 4)
    # Default anchor: start of sentence speech
    return round(sentence.start_s, 4)


def build_synchronized_schedule(
    plan: SlideRevealPlan,
    sentences: list[NarrationSentence],
    word_timestamps: list[WordTimestamp],
) -> tuple[list[dict[str, Any]], list[VisualCueSpec]]:
    """Bind both progressive element reveals and universal visual cues to the single continuous speech timeline."""
    step_by_id = {st.step_id: st for st in plan.steps}
    sub_by_id: dict[str, tuple[str, Any]] = {}
    for se in plan.state0_sub_elements:
        sub_by_id[se.sub_id] = ("step_00", se)
    for st in plan.steps:
        for se in st.sub_elements:
            sub_by_id[se.sub_id] = (st.step_id, se)

    reveal_schedule: list[dict[str, Any]] = []
    cues: list[VisualCueSpec] = []
    cue_idx = 0

    for s in sentences:
        # 1. Reveal timing: synchronize step appearances inside sentence speech window
        n_rev = len(s.reveal_step_ids)
        speech_end = s.start_s + max(0.35, s.audio_dur_s)
        prev_rev_end = s.start_s
        prev_step_tokens: set[str] = set()
        _generic_en_stop = {
            "this", "that", "with", "from", "into", "when", "then", "each", "they", "them",
            "have", "will", "does", "were", "been", "also", "only", "some", "such", "more",
            "than", "very", "here", "what", "which", "their", "there", "these", "those",
        }
        for ri, sid in enumerate(s.reveal_step_ids):
            st = step_by_id.get(sid)
            if st is None:
                continue
            slot_span = (speech_end - s.start_s) / float(max(1, n_rev))
            # Stagger multiple small steps within one sentence briskly (<= 0.40s apart) by default;
            # however, if step `ri >= 1` introduces a NEW distinctive token (not present in earlier steps
            # of this sentence) spoken in the SECOND half of a multi-clause sentence, align its reveal
            # to that spoken clause so it never pops in several seconds early!
            stagger = min(0.40, slot_span * 0.35)
            t_start = s.start_s + ri * stagger
            if ri >= 1 and (speech_end - s.start_s) >= 4.0 and st.text:
                cand_toks = [
                    tok
                    for tok in re.findall(r"[A-Za-z][A-Za-z0-9_]{3,}", st.text)
                    if tok.lower() not in _generic_en_stop and tok.lower() not in prev_step_tokens
                ]
                # Prefer tokens appearing verbatim in the narration sentence, ranked by quoted/code-like distinctiveness & length
                spoken_cands = [tok for tok in cand_toks if tok.lower() in s.subtitle_text.lower()]
                if spoken_cands:
                    spoken_cands.sort(
                        key=lambda tok: (
                            1 if (f'"{tok}"' in st.text or f"'{tok}'" in st.text or any(c.isupper() for c in tok[1:]) or "_" in tok) else 0,
                            len(tok),
                        ),
                        reverse=True,
                    )
                    hit_tok = spoken_cands[0]
                    pos_idx = s.subtitle_text.lower().find(hit_tok.lower())
                    pos_frac = pos_idx / float(max(1, len(s.subtitle_text)))
                    if pos_frac >= 0.42:
                        # Prefer the start of the clause introducing `hit_tok` (right after `，` / `；` / `,`)
                        clause_kw = hit_tok
                        lead_use = 0.85
                        prefix = s.subtitle_text[:pos_idx]
                        sep_pos = max(prefix.rfind("，"), prefix.rfind("；"), prefix.rfind(","))
                        if sep_pos >= 0 and (sep_pos / float(max(1, len(s.subtitle_text)))) >= 0.30:
                            after_sep = s.subtitle_text[sep_pos + 1 :].strip()
                            clause_toks = tokenize_script_for_dp(after_sep)[:3]
                            if clause_toks:
                                clause_kw = "".join(clause_toks)
                                lead_use = 0.15
                        t_clause = locate_keyword_time_s(s, word_timestamps, clause_kw, lead_s=lead_use)
                        t_start = max(prev_rev_end + 0.15, min(speech_end - 0.60, t_clause))
            if st.text:
                prev_step_tokens.update(tok.lower() for tok in re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}", st.text))
            anim_dur = 0.28 if st.effect_type in ("wipe", "appear") else 0.32
            t_end = min(speech_end - 0.14, t_start + anim_dur)
            prev_rev_end = max(t_start + 0.12, t_end)
            reveal_schedule.append(
                {
                    "object_id": f"s{plan.slide_num:02d}_{sid}",
                    "step_id": sid,
                    "step_index": st.step_index,
                    "effect_type": st.effect_type,
                    "effect_direction": st.effect_direction,
                    "reveal_start_s": round(t_start, 4),
                    "reveal_end_s": round(prev_rev_end, 4),
                    "sentence_idx": s.sentence_idx,
                    "beat_id": s.beat_id,
                    "bbox_norm": list(st.bbox_norm),
                }
            )

        # 2. Inner Micro-Focus + Outer Spotlight / Sequential Module Light-Up binding.
        #    - Strictly honor `cue_primitive == "none"` for clean transition/intro/closing sentences (ZERO cues drawn!).
        #    - Strictly wait >= reveal_end + 100ms before triggering (Stage 1 restraint!).
        eff_req_prim = s.cue_primitive if (s.cue_primitive and s.cue_primitive != "none") else ""

        if eff_req_prim:
            target_step: str = ""
            target_sub: str = ""
            target_kind: str = ""
            target_bbox: list[float] = [0.0, 0.0, 0.0, 0.0]
            target_bboxes: list[list[float]] | None = None
            outer_bid: str = ""
            outer_bb: list[float] = [0.0, 0.0, 0.0, 0.0]

            # Multi-cell table highlight support: if sentence explicitly enumerates multiple `(r,c)` cells
            # highlight EACH matched cell individually with translucent multiply_highlight (inset slightly so
            # borders stay crisp and ZERO non-matching cells are enclosed!).
            cell_coords = re.findall(r"\(\s*(\d+)\s*,\s*(\d+)\s*\)", s.subtitle_text + " " + s.cue_keyword)
            if cell_coords and any(se.kind == "table_cell" for _, se in sub_by_id.values()):
                matched_cells = []
                wanted = {f"({a},{b})" for a, b in cell_coords}
                for o_sid, se in sub_by_id.values():
                    if se.kind == "table_cell":
                        norm_cell = re.sub(r"\s+", "", se.text)
                        if any(w_tok in norm_cell for w_tok in wanted):
                            matched_cells.append((o_sid, se))
                if matched_cells:
                    target_step = matched_cells[0][0]
                    target_sub = matched_cells[0][1].sub_id
                    target_kind = "table_cell_multi" if len(matched_cells) >= 2 else "table_cell_group"
                    # Inset each individual cell slightly inside its borders so highlight sits cleanly inside each cell!
                    indiv_boxes: list[list[float]] = []
                    for _, se in sorted(matched_cells, key=lambda x: (x[1].bbox_norm[1], x[1].bbox_norm[0])):
                        bx, by, bw, bh = se.bbox_norm
                        ix = min(0.005, bw * 0.07)
                        iy = min(0.006, bh * 0.08)
                        indiv_boxes.append([round(bx + ix, 5), round(by + iy, 5), round(max(0.01, bw - 2 * ix), 5), round(max(0.01, bh - 2 * iy), 5)])
                    if len(indiv_boxes) >= 2:
                        target_bboxes = indiv_boxes
                    cx0 = min(b[0] for b in indiv_boxes)
                    cy0 = min(b[1] for b in indiv_boxes)
                    cx1 = max(b[0] + b[2] for b in indiv_boxes)
                    cy1 = max(b[1] + b[3] for b in indiv_boxes)
                    target_bbox = [round(cx0, 5), round(cy0, 5), round(max(0.02, cx1 - cx0), 5), round(max(0.02, cy1 - cy0), 5)]
                    outer_bid = matched_cells[0][1].outer_block_id or target_step
                    outer_bb = list(matched_cells[0][1].outer_block_bbox_norm or target_bbox)
            if target_bbox[2] <= 0.008 and s.cue_target_sub_id and s.cue_target_sub_id in sub_by_id:
                owner_sid, se = sub_by_id[s.cue_target_sub_id]
                target_step = owner_sid
                target_sub = se.sub_id
                target_kind = se.kind
                target_bbox = list(se.bbox_norm)
                outer_bid = se.outer_block_id or owner_sid
                outer_bb = list(se.outer_block_bbox_norm or se.bbox_norm)
                # Guard: if narration talks about multi-cell table subsets ("所有格子/绿框/点数和") without specifying
                # a single row, frame the whole table block cleanly instead of misleadingly highlighting Row 1!
                if se.kind == "table_row" and any(k in s.subtitle_text for k in ("所有格子", "方框", "绿框", "对角")):
                    target_kind = "table_overview"
                    target_bbox = list(outer_bb)
                # Universal code-statement companion check: if a code_line constructs a variable (`let <v> = ...`)
                # and the immediately following code_line configures a property on that same `<v>` mentioned in speech
                # (e.g. `dot.setFilled(true)` when narration mentions `实心` / `fill`), include that companion line too!
                if se.kind == "code_line":
                    pool_subs = plan.state0_sub_elements if owner_sid == "step_00" else (step_by_id[owner_sid].sub_elements if owner_sid in step_by_id else [])
                    cur_i = next((idx for idx, item in enumerate(pool_subs) if item.sub_id == se.sub_id), -1)
                    if cur_i >= 0 and cur_i + 1 < len(pool_subs):
                        nxt_se = pool_subs[cur_i + 1]
                        m_decl = re.search(r"\b(?:let|const|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=", se.text)
                        if m_decl and nxt_se.kind == "code_line" and (f"{m_decl.group(1)}." in nxt_se.text):
                            sub_lower = (s.subtitle_text + " " + s.cue_keyword).lower()
                            nxt_lower = nxt_se.text.lower()
                            if (
                                ("setfilled" in nxt_lower and any(k in sub_lower for k in ("实心", "填充", "filled", "setfilled")))
                                or ("setcolor" in nxt_lower and any(k in sub_lower for k in ("颜色", "color", "setcolor")))
                            ):
                                bx0 = min(target_bbox[0], nxt_se.bbox_norm[0])
                                by0 = min(target_bbox[1], nxt_se.bbox_norm[1])
                                bx1 = max(target_bbox[0] + target_bbox[2], nxt_se.bbox_norm[0] + nxt_se.bbox_norm[2])
                                by1 = max(target_bbox[1] + target_bbox[3], nxt_se.bbox_norm[1] + nxt_se.bbox_norm[3])
                                target_bbox = [round(bx0, 5), round(by0, 5), round(bx1 - bx0, 5), round(by1 - by0, 5)]
                # Universal multi-definition paragraph check: when a sentence targets a `Let A / Let B / Let C`-style
                # definition block and explicitly mentions 2+ named definitions (e.g. Event A and Event B, omitting C),
                # include ONLY the mentioned definition lines (never leaving one out and never highlighting unmentioned C!).
                if se.kind == "paragraph" and owner_sid in step_by_id:
                    sibs = [x for x in step_by_id[owner_sid].sub_elements if x.kind == "paragraph"]
                    if len(sibs) >= 2 and all(re.match(r"^(?:Let|Event|Define)\s+[A-Z]", x.text.strip()) for x in sibs):
                        matched_defs = []
                        for x in sibs:
                            m_lbl = re.match(r"^(?:Let|Event|Define)\s+([A-Z])", x.text.strip())
                            if not m_lbl:
                                continue
                            lbl = m_lbl.group(1)
                            if re.search(rf"(?:事件\s*{lbl}|Event\s*{lbl}|\b{lbl}\b)", s.subtitle_text):
                                matched_defs.append(x)
                        if matched_defs and len(matched_defs) < len(sibs):
                            bx0 = min(x.bbox_norm[0] for x in matched_defs)
                            by0 = min(x.bbox_norm[1] for x in matched_defs)
                            bx1 = max(x.bbox_norm[0] + x.bbox_norm[2] for x in matched_defs)
                            by1 = max(x.bbox_norm[1] + x.bbox_norm[3] for x in matched_defs)
                            target_bbox = [round(bx0, 5), round(by0, 5), round(bx1 - bx0, 5), round(by1 - by0, 5)]
                            if len(matched_defs) >= 2:
                                target_bboxes = [list(x.bbox_norm) for x in matched_defs]
            elif s.reveal_step_ids and s.reveal_step_ids[0] in step_by_id:
                st_owner = step_by_id[s.reveal_step_ids[0]]
                target_step = st_owner.step_id
                best_se = _match_sub_element_for_sentence(st_owner, s.subtitle_text, s.cue_keyword)
                if best_se is not None:
                    target_sub = best_se.sub_id
                    target_kind = best_se.kind
                    target_bbox = list(best_se.bbox_norm)
                    outer_bid = best_se.outer_block_id or st_owner.step_id
                    outer_bb = list(best_se.outer_block_bbox_norm or st_owner.bbox_norm)
                else:
                    target_bbox = list(st_owner.bbox_norm)
                    outer_bid = (st_owner.sub_elements[0].outer_block_id if st_owner.sub_elements else st_owner.step_id)
                    outer_bb = list((st_owner.sub_elements[0].outer_block_bbox_norm if st_owner.sub_elements and st_owner.sub_elements[0].outer_block_bbox_norm else st_owner.bbox_norm))
            elif plan.state0_sub_elements:
                class _DummyStep:
                    sub_elements = plan.state0_sub_elements
                best_se = _match_sub_element_for_sentence(_DummyStep(), s.subtitle_text, s.cue_keyword)
                if best_se is not None:
                    target_step = "step_00"
                    target_sub = best_se.sub_id
                    target_kind = best_se.kind
                    target_bbox = list(best_se.bbox_norm)
                    outer_bid = best_se.outer_block_id or "block_s0"
                    outer_bb = list(best_se.outer_block_bbox_norm or best_se.bbox_norm)
            if target_bbox[2] <= 0.008 and reveal_schedule:
                last_sid = reveal_schedule[-1]["step_id"]
                st_owner = step_by_id[last_sid]
                target_step = st_owner.step_id
                best_se = _match_sub_element_for_sentence(st_owner, s.subtitle_text, s.cue_keyword)
                if best_se is not None:
                    target_sub = best_se.sub_id
                    target_kind = best_se.kind
                    target_bbox = list(best_se.bbox_norm)
                    outer_bid = best_se.outer_block_id or st_owner.step_id
                    outer_bb = list(best_se.outer_block_bbox_norm or st_owner.bbox_norm)
                else:
                    target_bbox = list(st_owner.bbox_norm)
                    outer_bid = st_owner.step_id
                    outer_bb = list(st_owner.bbox_norm)

            # Universal multi-step sentence spotlight union: if this sentence simultaneously reveals 2+ text_block steps
            # (e.g. a citation line like `Hostetler and Holling 2000` + bottom caption), keep BOTH revealed text steps
            # bright inside `outer_block_bbox_norm` when they are vertically close (so newly revealed citation is never dimmed!),
            # and if narration explicitly cites tokens (like a 4-digit year) from the sibling revealed text step,
            # include both steps cleanly in `target_bboxes_norm`!
            if len(s.reveal_step_ids) >= 2 and eff_req_prim != "figure_module_lightup":
                rev_txt_steps = [step_by_id[rsid] for rsid in s.reveal_step_ids if rsid in step_by_id and step_by_id[rsid].kind == "text_block"]
                if len(rev_txt_steps) >= 2:
                    all_bbs = [outer_bb] + [st_r.bbox_norm for st_r in rev_txt_steps if st_r.bbox_norm[2] > 0.02]
                    ux0 = min(b[0] for b in all_bbs)
                    uy0 = min(b[1] for b in all_bbs)
                    ux1 = max(b[0] + b[2] for b in all_bbs)
                    uy1 = max(b[1] + b[3] for b in all_bbs)
                    if (ux1 - ux0) * (uy1 - uy0) <= 0.45:
                        outer_bb = [round(ux0, 5), round(uy0, 5), round(ux1 - ux0, 5), round(uy1 - uy0, 5)]
                        if eff_req_prim == "multiply_highlight" and target_bboxes is None:
                            cited_sibs = []
                            for st_r in rev_txt_steps:
                                if st_r.step_id == target_step:
                                    continue
                                years = re.findall(r"\b(?:19|20)\d{2}\b", st_r.text)
                                if any(yr in s.subtitle_text for yr in years):
                                    cited_sibs.append(st_r.bbox_norm)
                            if cited_sibs:
                                target_bboxes = [list(b) for b in cited_sibs] + [list(target_bbox)]

            if target_bbox[2] > 0.008 and target_bbox[3] > 0.008:
                prim_eff = eff_req_prim
                backref_sid = ""
                if target_kind == "figure_module" and prim_eff not in ("hairline_frame",):
                    prim_eff = "figure_module_lightup"
                elif prim_eff == "outer_frame_and_backref":
                    if s.cue_backref_step_id in step_by_id:
                        b_st = step_by_id[s.cue_backref_step_id]
                        if b_st.bbox_norm[2] > 0.008 and b_st.bbox_norm[3] > 0.008:
                            target_step = b_st.step_id
                            target_bbox = list(b_st.bbox_norm)
                            outer_bid = (b_st.sub_elements[0].outer_block_id if b_st.sub_elements else b_st.step_id)
                            outer_bb = list((b_st.sub_elements[0].outer_block_bbox_norm if b_st.sub_elements and b_st.sub_elements[0].outer_block_bbox_norm else b_st.bbox_norm))
                            backref_sid = b_st.step_id
                    prim_eff = "multiply_highlight"
                elif prim_eff == "clean_underline" and target_bbox[3] > 0.11:
                    prim_eff = "multiply_highlight"
                elif target_kind in ("paragraph", "code_line") and prim_eff == "hairline_frame" and target_bbox[3] < 0.08:
                    prim_eff = "multiply_highlight"
                elif target_kind == "table_cell_multi":
                    prim_eff = "multiply_highlight"
                elif target_kind in ("table_cell_group", "table_overview"):
                    prim_eff = "hairline_frame"

                t_kw = locate_keyword_time_s(s, word_timestamps, s.cue_keyword, lead_s=0.08)
                # For module light-ups, activate promptly (<= 0.45s). For inner text/list highlights, stay prompt
                # (<= 1.25s) UNLESS this sentence enumerates multiple sibling items (`、` before the keyword) so
                # a late-named list item waits until it is actually spoken instead of lighting up over earlier items!
                if prim_eff == "figure_module_lightup":
                    t_trig = min(t_kw, s.start_s + 0.45)
                else:
                    kw_toks = tokenize_script_for_dp(s.cue_keyword)
                    sent_toks = tokenize_script_for_dp(s.subtitle_text)
                    kw_pos_ch = s.subtitle_text.find(s.cue_keyword) if s.cue_keyword else -1
                    has_prior_enum = (kw_pos_ch > 0) and ("、" in s.subtitle_text[:kw_pos_ch])
                    kw_in_sent = bool(kw_toks) and any(
                        all(_token_similarity(kw_toks[j], sent_toks[i + j]) >= 0.70 for j in range(len(kw_toks)))
                        for i in range(max(0, len(sent_toks) - len(kw_toks) + 1))
                    )
                    if has_prior_enum and kw_in_sent and (t_kw - s.start_s) > 1.25:
                        t_trig = max(s.start_s + 1.25, min(t_kw, speech_end - 1.15))
                    else:
                        t_trig = min(t_kw, s.start_s + 1.25)
                # Strict Stage 1 restraint: NEVER activate cue until target reveal (or any co-revealed early step
                # within <= 1.2s of sentence onset) finishes + 100ms!
                if target_step != "step_00":
                    for rs in reveal_schedule:
                        is_target_st = (rs["step_id"] == target_step)
                        is_early_same_sent = (rs.get("sentence_idx") == s.sentence_idx and float(rs["reveal_end_s"]) <= s.start_s + 1.2)
                        if is_target_st or is_early_same_sent:
                            t_trig = max(t_trig, float(rs["reveal_end_s"]) + 0.10)
                t_cue_end = max(t_trig + 0.65, min(s.end_s - 0.05, speech_end + 0.06))
                if t_trig >= t_cue_end - 0.20:
                    t_cue_end = min(s.end_s, t_trig + 0.55)

                # Universal two-clause sequential cue handoff: when a single sentence reveals a second distinct
                # text step late in the sentence (e.g. Clause 2 >= +2.0s after sentence onset), end Clause 1's cue
                # cleanly right before Clause 2's reveal and hand focus to Clause 2's primary text line after it reveals!
                delayed_next = None
                if len(s.reveal_step_ids) >= 2 and target_step == s.reveal_step_ids[0]:
                    for rs in reveal_schedule:
                        if rs.get("sentence_idx") == s.sentence_idx and rs["step_id"] != target_step and float(rs["reveal_start_s"]) >= s.start_s + 2.0:
                            delayed_next = rs
                            break
                if delayed_next is not None and float(delayed_next["reveal_start_s"]) > t_trig + 0.8:
                    t_cue1_end = round(float(delayed_next["reveal_start_s"]) - 0.10, 4)
                else:
                    t_cue1_end = round(t_cue_end, 4)

                cue_idx += 1
                cues.append(
                    VisualCueSpec(
                        cue_id=f"s{plan.slide_num:02d}_c{cue_idx:02d}",
                        primitive=prim_eff,
                        target_step_id=target_step,
                        target_sub_id=target_sub,
                        target_bbox_norm=target_bbox,
                        target_bboxes_norm=target_bboxes,
                        outer_block_id=outer_bid,
                        outer_block_bbox_norm=outer_bb,
                        backref_bbox_norm=None,
                        backref_step_id=backref_sid,
                        start_s=round(t_trig, 4),
                        end_s=t_cue1_end,
                        anchor_keyword=s.cue_keyword,
                        sentence_idx=s.sentence_idx,
                    )
                )
                if delayed_next is not None and float(delayed_next["reveal_start_s"]) > t_trig + 0.8:
                    st2 = step_by_id.get(str(delayed_next["step_id"]))
                    if st2 is not None and st2.sub_elements:
                        # Prefer the main paragraph/text sub-element of step 2
                        se2 = next((x for x in st2.sub_elements if x.kind in ("paragraph", "code_line") and len(x.text) >= 12), st2.sub_elements[0])
                        t2_start = round(float(delayed_next["reveal_end_s"]) + 0.12, 4)
                        if t_cue_end > t2_start + 0.55 and se2.bbox_norm[2] > 0.02:
                            cue_idx += 1
                            cues.append(
                                VisualCueSpec(
                                    cue_id=f"s{plan.slide_num:02d}_c{cue_idx:02d}",
                                    primitive="multiply_highlight",
                                    target_step_id=st2.step_id,
                                    target_sub_id=se2.sub_id,
                                    target_bbox_norm=list(se2.bbox_norm),
                                    target_bboxes_norm=None,
                                    outer_block_id=se2.outer_block_id or st2.step_id,
                                    outer_block_bbox_norm=list(se2.outer_block_bbox_norm or se2.bbox_norm),
                                    backref_bbox_norm=None,
                                    backref_step_id="",
                                    start_s=t2_start,
                                    end_s=round(t_cue_end, 4),
                                    anchor_keyword=se2.text[:24],
                                    sentence_idx=s.sentence_idx,
                                )
                            )

    return reveal_schedule, cues


def _match_sub_element_for_sentence(step: Any, subtitle_text: str, keyword: str) -> Any | None:
    """Pick the most relevant fine sub-element inside a coarse reveal step via token overlap."""
    if not step.sub_elements:
        return None
    if len(step.sub_elements) == 1:
        return step.sub_elements[0]
    query_toks = set(tokenize_script_for_dp(keyword + " " + subtitle_text))
    if not query_toks:
        return None
    best = None
    best_sc = 0.0
    for se in step.sub_elements:
        stoks = set(tokenize_script_for_dp(se.text))
        if not stoks:
            continue
        inter = sum(max((_token_similarity(q, s) for s in stoks), default=0.0) >= 0.7 for q in query_toks)
        sc = inter / float(max(1, min(len(query_toks), len(stoks))))
        if sc > best_sc:
            best_sc = sc
            best = se
    return best if best_sc >= 0.25 else None
