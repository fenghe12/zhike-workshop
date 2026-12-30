#!/usr/bin/env python3
"""Strict NO-FALLBACK 22%/55%/85% Mechanism Animation Verification & Auto-Rewrite Gate.

Guarantees that EVERY custom scientific/math/algorithmic animation:
  1. Compiles and imports cleanly without errors.
  2. Renders full 1080p keyframes at 22%, 55%, and 85% of duration inside persistent `verify_dir/`.
  3. Passes quantitative non-blank & dynamic motion checks (`|F55-F22|` / `|F85-F55|`).
  4. Passes Frontier / Gemini 4 Hydrogen visual inspection (when vision backend enabled).
  5. Rewrites and re-verifies automatically on ANY failure (up to `max_rewrites=4`);
     NEVER degrades a custom mechanism slide back to a static image card.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import skia as sk

from frontier_director import author_mechanism_code, inspect_mechanism_keyframes_vision
from skia_primitives import draw_bg_animated, draw_chrome
from themes import H, THEMES, W, build_theme_backdrop


class MechanismVerificationError(RuntimeError):
    """Raised when a custom mechanism animation fails verification after all allowed rewrites."""


def _load_render_fn(module_path: Path):
    spec = importlib.util.spec_from_file_location(f"mech_{module_path.stem}", str(module_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to create module spec for {module_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fn = getattr(mod, "render_mechanism", None)
    if not callable(fn):
        raise RuntimeError(f"{module_path.name} missing callable render_mechanism(canvas, theme, spec, t, dur, beat_times, assets)")
    return fn


def verify_mechanism_module(
    module_path: Path,
    slide_spec: dict[str, Any],
    *,
    theme_id: str,
    verify_dir: Path,
    assets: dict[str, str] | None = None,
    dur: float = 12.0,
    min_motion_delta: float = 0.85,
) -> dict[str, Any]:
    """Render 22%, 55%, 85% 1080p keyframes on CPU and enforce quantitative motion/non-blank gates."""
    verify_dir.mkdir(parents=True, exist_ok=True)
    fn = _load_render_fn(module_path)
    theme = THEMES.get(theme_id, THEMES["math_obsidian"])
    bg = build_theme_backdrop(theme)
    beat_times = [(0.3, dur * 0.48), (dur * 0.52, dur - 0.35)]
    assets_map = assets or {}

    fracs = [(0.22, "22"), (0.55, "55"), (0.85, "85")]
    frames_rgb: list[np.ndarray] = []
    png_paths: list[Path] = []
    surf = sk.Surface(W, H)

    for frac, tag in fracs:
        t = round(dur * frac, 3)
        c = surf.getCanvas()
        draw_bg_animated(c, bg, theme, t)
        draw_chrome(
            c,
            theme,
            course_tag="机理复核",
            section_label=str(slide_spec.get("section", "机理动画"))[:14],
            course_code=str(slide_spec.get("course_code", "AI-101 / HIT"))[:18],
            slide_idx=int(slide_spec.get("page", 1)),
            total_slides=max(int(slide_spec.get("total_slides", 24)), int(slide_spec.get("page", 1))),
            t=t,
            seg_dur=dur,
            teacher_on_screen=False,
        )
        fn(c, theme, slide_spec, t, dur, beat_times, assets_map)
        arr = surf.makeImageSnapshot().toarray(colorType=sk.ColorType.kRGBA_8888_ColorType)
        rgb = np.ascontiguousarray(arr[:, :, :3])
        frames_rgb.append(rgb)
        out_p = verify_dir / f"{module_path.stem}_f{tag}.png"
        cv2.imwrite(str(out_p), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        png_paths.append(out_p)

    stds = [float(fr.std()) for fr in frames_rgb]
    d_22_55 = float(np.mean(np.abs(frames_rgb[1].astype(np.float32) - frames_rgb[0].astype(np.float32))))
    d_55_85 = float(np.mean(np.abs(frames_rgb[2].astype(np.float32) - frames_rgb[1].astype(np.float32))))
    d_22_85 = float(np.mean(np.abs(frames_rgb[2].astype(np.float32) - frames_rgb[0].astype(np.float32))))
    max_delta = max(d_22_55, d_55_85, d_22_85)

    # Save 3-panel contact sheet for rapid human / Gemini 4 Hydrogen inspection
    thumbs = [cv2.resize(cv2.cvtColor(fr, cv2.COLOR_RGB2BGR), (640, 360), interpolation=cv2.INTER_AREA) for fr in frames_rgb]
    for ti, label in enumerate(("22%", "55%", "85%")):
        cv2.rectangle(thumbs[ti], (8, 8), (110, 42), (10, 18, 36), -1)
        cv2.putText(thumbs[ti], label, (22, 33), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (56, 189, 248), 2, cv2.LINE_AA)
    sheet_path = verify_dir / f"{module_path.stem}_22_55_85_sheet.jpg"
    cv2.imwrite(str(sheet_path), np.hstack(thumbs), [cv2.IMWRITE_JPEG_QUALITY, 92])

    issues: list[str] = []
    if min(stds) < 10.0:
        issues.append(f"Frame appears blank/flat (min_std={min(stds):.2f} < 10.0)")
    if max_delta < min_motion_delta:
        issues.append(
            f"Insufficient animation motion across 22%/55%/85% (d22_55={d_22_55:.2f}, d55_85={d_55_85:.2f}, d22_85={d_22_85:.2f} < {min_motion_delta})"
        )

    return {
        "module": str(module_path),
        "passed_quant": len(issues) == 0,
        "issues": issues,
        "stds": [round(x, 2) for x in stds],
        "motion_deltas": {"22_55": round(d_22_55, 3), "55_85": round(d_55_85, 3), "22_85": round(d_22_85, 3)},
        "keyframe_pngs": [str(p) for p in png_paths],
        "sheet_jpg": str(sheet_path),
    }


def ensure_verified_mechanism(
    slide_spec: dict[str, Any],
    slide_meta: dict[str, Any],
    module_path: Path,
    *,
    theme_id: str,
    verify_dir: Path,
    assets: dict[str, str] | None = None,
    backend: str = "prebuilt",
    model: str | None = None,
    base_url: str | None = None,
    max_rewrites: int = 4,
) -> dict[str, Any]:
    """Enforce strict NO-FALLBACK mechanism authoring + 3-frame motion + Frontier/Hydrogen visual audit."""
    interactive_vision = backend in ("gemini", "agy", "openai_compat")
    pass_stamp = verify_dir / f"{module_path.stem}_verified.json"
    if module_path.is_file() and pass_stamp.is_file():
        try:
            old = json.loads(pass_stamp.read_text(encoding="utf-8"))
            if old.get("passed_quant") and (not interactive_vision or old.get("vision_audit", {}).get("passed")):
                print(f"  [MECH CACHED PASS] {module_path.name} (verified by Hydrogen/gate)", flush=True)
                return old
        except Exception:
            pass
    feedback = ""
    last_pngs: list[Path] = []

    for attempt in range(1, max_rewrites + 1):
        if (not module_path.is_file()) or feedback:
            if not interactive_vision:
                raise MechanismVerificationError(
                    f"Custom mechanism {module_path} missing or failed ({feedback}) in non-interactive backend={backend!r}. "
                    "NO-FALLBACK policy forbids degrading to static slide; fix or author code via Frontier/Antigravity agent."
                )
            print(f"[MECH AUTHOR attempt {attempt}/{max_rewrites}] Generating/rewriting {module_path.name} via {backend}...", flush=True)
            author_mechanism_code(
                slide_spec,
                slide_meta,
                module_path,
                backend=backend,
                model=model,
                base_url=base_url,
                feedback_errors=feedback,
                keyframe_pngs=last_pngs,
            )

        try:
            qres = verify_mechanism_module(
                module_path,
                slide_spec,
                theme_id=theme_id,
                verify_dir=verify_dir,
                assets=assets,
            )
        except Exception as exc:
            feedback = f"Python syntax/runtime error while rendering {module_path.name}: {exc}"
            print(f"  [MECH FAIL attempt {attempt}] {feedback}", flush=True)
            continue

        last_pngs = [Path(p) for p in qres["keyframe_pngs"]]
        if not qres["passed_quant"]:
            feedback = "Quantitative render check failed: " + "; ".join(qres["issues"])
            print(f"  [MECH FAIL attempt {attempt}] {feedback}", flush=True)
            continue

        if interactive_vision:
            vres = inspect_mechanism_keyframes_vision(
                slide_spec,
                slide_meta,
                last_pngs,
                backend=backend,
                model=model,
                base_url=base_url,
            )
            qres["vision_audit"] = vres
            if not vres["passed"]:
                feedback = (
                    f"Vision inspector rejected keyframes: defects={vres['defects']} | "
                    f"fix_instructions={vres['fix_instructions']}"
                )
                print(f"  [HYDROGEN/VLM REJECT attempt {attempt}] {feedback}", flush=True)
                continue

        pass_stamp.write_text(json.dumps(qres, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"  [MECH PASS] {module_path.name} | deltas={qres['motion_deltas']} | sheet={qres['sheet_jpg']}",
            flush=True,
        )
        return qres

    raise MechanismVerificationError(
        f"NO-FALLBACK GATE BLOCKED: {module_path.name} failed after {max_rewrites} attempts. Last error: {feedback}"
    )


def verify_all_library_mechanisms(
    anim_dirs: list[Path],
    verify_dir: Path,
    *,
    qa_mechanisms: bool = True,
) -> dict[str, Any]:
    """Batch-verify all 16+4 base mechanisms and all 19 Q&A bespoke mechanisms on CPU (22%/55%/85%)."""
    results: list[dict[str, Any]] = []
    seen_stems: set[str] = set()
    for d in anim_dirs:
        if not d.is_dir():
            continue
        for py_f in sorted(d.glob("*.py")):
            if py_f.name.startswith(("_", ".")) or py_f.stem in seen_stems:
                continue
            seen_stems.add(py_f.stem)
            r = verify_mechanism_module(
                py_f,
                {"page": 1, "section": py_f.stem[:14], "headline": py_f.stem},
                theme_id="math_obsidian",
                verify_dir=verify_dir / "base_mechanisms",
            )
            results.append(r)

    qa_results: list[dict[str, Any]] = []
    if qa_mechanisms:
        from all12_qa_specs import COURSES
        from custom_qa_animations import CUSTOM_MECHANISMS, render_custom_mechanism

        ep_by_mech: dict[str, tuple[dict[str, Any], str]] = {}
        for c_item in COURSES:
            for ep in c_item["episodes"]:
                mid = ep.get("mechanism_id")
                if mid and mid not in ep_by_mech:
                    ep_by_mech[mid] = (ep, c_item["theme_id"])

        qdir = verify_dir / "qa_mechanisms"
        qdir.mkdir(parents=True, exist_ok=True)
        surf = sk.Surface(W, H)
        for mid in sorted(CUSTOM_MECHANISMS.keys()):
            ep, tid = ep_by_mech.get(
                mid,
                (
                    {
                        "id": mid,
                        "badge": mid,
                        "question_text": mid,
                        "topic_title": mid,
                        "student": {"name": "同学", "accent": "#38BDF8"},
                        "answer_beats": [
                            {"narration": "要点一", "subtitle": "要点一", "highlight_text": "要点一"},
                            {"narration": "要点二", "subtitle": "要点二", "highlight_text": "要点二"},
                        ],
                    },
                    "math_obsidian",
                ),
            )
            theme = THEMES.get(tid, THEMES["math_obsidian"])
            bg = build_theme_backdrop(theme)
            dur = 16.0
            bt = [(0.35, 7.6), (7.92, 15.2)]
            frs = []
            for frac in (0.22, 0.55, 0.85):
                t = round(dur * frac, 3)
                cv = surf.getCanvas()
                draw_bg_animated(cv, bg, theme, t)
                ok = render_custom_mechanism(cv, theme, ep, mid, t, dur, bt)
                assert ok, f"render_custom_mechanism returned False for {mid}"
                arr = surf.makeImageSnapshot().toarray(colorType=sk.ColorType.kRGBA_8888_ColorType)
                frs.append(np.ascontiguousarray(arr[:, :, :3]))
            dmax = max(
                float(np.mean(np.abs(frs[1].astype(np.float32) - frs[0].astype(np.float32)))),
                float(np.mean(np.abs(frs[2].astype(np.float32) - frs[1].astype(np.float32)))),
                float(np.mean(np.abs(frs[2].astype(np.float32) - frs[0].astype(np.float32)))),
            )
            qa_results.append({"mechanism_id": mid, "passed_quant": dmax >= 0.85, "max_motion_delta": round(dmax, 3)})

    summary = {
        "base_mechanisms_total": len(results),
        "base_mechanisms_passed": sum(1 for r in results if r["passed_quant"]),
        "qa_mechanisms_total": len(qa_results),
        "qa_mechanisms_passed": sum(1 for r in qa_results if r["passed_quant"]),
        "base_results": results,
        "qa_results": qa_results,
    }
    (verify_dir / "all_mechanisms_verify_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary
