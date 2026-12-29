"""End-to-End Dev-Zone Course Orchestrator, Report Builder & Blind-Test Code Freeze Utility.

Strictly isolated in dev/sync_engine/ (zero modifications to smartcourse/src/smartcourse/).
Supports single-GPU staged execution (`analyze`, `plan`, `tts_align`, `audit_render`, `compose`, or `all`)
so Qwen4-35B-A3B-Strata, CosyVoice 3, and Vidu S3 NEVER occupy >1 physical GPU simultaneously.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from dev.sync_engine.contracts import (
    NarrationSentence,
    RevealStep,
    SlideFeedbackRecord,
    SlideRevealPlan,
    SubElementBox,
    VisualCueSpec,
    WordTimestamp,
    to_pipeline_v2_asr_and_beats,
    to_pipeline_v2_progressive_meta,
    to_pipeline_v2_scene_graph,
)
from dev.sync_engine.feedback_loop import audit_rendered_mp4_gemini, render_with_feedback_loop
from dev.sync_engine.gemini_client import get_gemini_config
from dev.sync_engine.pptx_analyzer import analyze_and_render_deck_states
from dev.sync_engine.studio_composer import (
    concat_slide_mp4s,
    render_fullscreen_slide_mp4_with_subtitles,
    render_studio_vidu_slide_mp4,
)
from dev.sync_engine.voice_aligner import (
    SenseVoiceCTCAligner,
    align_sentences_to_timeline,
    apply_figure_modules_to_plan,
    build_synchronized_schedule,
    concat_sentence_wavs,
    extract_figure_modules_gemini,
    plan_slide_narration_gemini,
    plan_slide_narration_qwen4,
    synthesize_course_sentences_cosyvoice3,
)

ENGINE_VERSION = "v4_5plus1_helium_r3"


def _load_plans(course_dir: Path) -> list[SlideRevealPlan]:
    raw = json.loads((course_dir / "deck_reveal_plans.json").read_text(encoding="utf-8"))
    plans: list[SlideRevealPlan] = []
    for d in raw:
        steps = []
        for sd in d.get("steps", []):
            subs = [SubElementBox(**se) for se in sd.get("sub_elements", [])]
            sd2 = dict(sd)
            sd2["sub_elements"] = subs
            sd2["paragraph_ranges"] = [tuple(x) for x in sd2.get("paragraph_ranges", [])]
            sd2["table_row_ranges"] = [tuple(x) for x in sd2.get("table_row_ranges", [])]
            steps.append(RevealStep(**sd2))
        d2 = dict(d)
        d2["steps"] = steps
        d2["state0_sub_elements"] = [SubElementBox(**se) for se in d.get("state0_sub_elements", [])]
        d2.setdefault("figure_crops", [])
        plans.append(SlideRevealPlan(**d2))
    return plans


def _save_scripts(course_dir: Path, scripts: dict[int, list[NarrationSentence]]) -> None:
    payload = {str(k): [s.to_dict() for s in v] for k, v in scripts.items()}
    (course_dir / "narration_scripts.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_scripts(course_dir: Path) -> dict[int, list[NarrationSentence]]:
    raw = json.loads((course_dir / "narration_scripts.json").read_text(encoding="utf-8"))
    return {int(k): [NarrationSentence(**x) for x in v] for k, v in raw.items()}


def _save_aligned(course_dir: Path, aligned: dict[int, dict[str, Any]]) -> None:
    (course_dir / "aligned_timelines.json").write_text(json.dumps(aligned, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_aligned(course_dir: Path) -> dict[int, dict[str, Any]]:
    raw = json.loads((course_dir / "aligned_timelines.json").read_text(encoding="utf-8"))
    return {int(k): v for k, v in raw.items()}


def stage_analyze(
    pptx_path: Path,
    course_dir: Path,
    dev_root: Path,
    *,
    max_slides: int | None = None,
) -> list[SlideRevealPlan]:
    print(f"[Stage 1: Analyze] {pptx_path.name} (max_slides={max_slides})", flush=True)
    plans = analyze_and_render_deck_states(pptx_path, out_dir=course_dir, dev_root=dev_root, max_slides=max_slides)
    passed = sum(1 for p in plans if p.base_gate_passed)
    min_ssim = min((p.final_vs_orig_ssim for p in plans), default=1.0)
    print(f"  -> {len(plans)} visible slides analyzed | Base Ground-Truth SSIM gate passed: {passed}/{len(plans)} (min SSIM={min_ssim:.4f})", flush=True)
    return plans


def stage_plan_scripts(
    course_dir: Path,
    *,
    course_title: str,
    planner: str = "gemini",
    gemini_model: str = "gemini-helium",
    qwen4_base_url: str = "",
    qwen4_model: str = "qwen4-35b-a3b-ultra",
) -> dict[int, list[NarrationSentence]]:
    plans = _load_plans(course_dir)
    # Apply any pre-authored figure_modules.json (from Antigravity Gemini 4 Agent) cleanly before narration planning
    fm_path = course_dir / "figure_modules.json"
    plans_dirty = False
    if fm_path.is_file():
        fm_raw = json.loads(fm_path.read_text(encoding="utf-8"))
        for p in plans:
            raw_m = fm_raw.get(str(p.slide_num))
            if isinstance(raw_m, dict) and raw_m:
                if apply_figure_modules_to_plan(p, raw_m) > 0:
                    plans_dirty = True

    scripts: dict[int, list[NarrationSentence]] = {}
    existing_p = course_dir / "narration_scripts.json"
    if existing_p.is_file():
        scripts = _load_scripts(course_dir)
    for p in plans:
        if p.slide_num in scripts and scripts[p.slide_num]:
            continue
        t0 = time.time()
        if planner == "gemini":
            if extract_figure_modules_gemini(p, model=gemini_model) > 0:
                plans_dirty = True
            sents = plan_slide_narration_gemini(p, course_title=course_title, model=gemini_model)
            tag = f"Gemini-Helium({gemini_model})"
        else:
            sents = plan_slide_narration_qwen4(
                p,
                qwen4_base_url=qwen4_base_url,
                qwen4_model=qwen4_model,
                course_title=course_title,
            )
            tag = "Qwen4-Legacy"
        scripts[p.slide_num] = sents
        _save_scripts(course_dir, scripts)
        print(f"  [{tag} Plan] slide {p.slide_num:02d}: {len(sents)} sentences, {len(p.steps)} steps ({time.time() - t0:.1f}s)", flush=True)
    if plans_dirty:
        (course_dir / "deck_reveal_plans.json").write_text(
            json.dumps([p.to_dict() for p in plans], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return scripts


def stage_tts_and_align(
    course_dir: Path,
    *,
    assets_bundle_dir: Path,
    cosyvoice_python: Path,
    gpu_index: str,
) -> dict[int, dict[str, Any]]:
    plans = _load_plans(course_dir)
    scripts = _load_scripts(course_dir)
    tts_dir = course_dir / "tts"
    tts_dir.mkdir(parents=True, exist_ok=True)

    # Gather all sentence TTS jobs across the whole course for 1 single CosyVoice3 GPU batch
    jobs: list[dict[str, str]] = []
    for p in plans:
        for s in scripts.get(p.slide_num, []):
            wav_p = tts_dir / f"s{p.slide_num:02d}_{s.beat_id}.wav"
            s.wav_path = str(wav_p)
            jobs.append({"id": f"s{p.slide_num:02d}_{s.beat_id}", "tts_text": s.tts_text, "out": str(wav_p)})

    print(f"[Stage 3: CosyVoice3 + SenseVoice DP] Synthesizing {len(jobs)} sentences on GPU {gpu_index}...", flush=True)
    synthesize_course_sentences_cosyvoice3(
        jobs,
        work_dir=tts_dir,
        assets_bundle_dir=assets_bundle_dir,
        cosyvoice_python=cosyvoice_python,
        gpu_index=gpu_index,
    )

    sv_dir = assets_bundle_dir / "models/locraftapp/vidu-s3-avatar-mini-int4/asr/sensevoice-small-int8"
    aligner = SenseVoiceCTCAligner(sv_dir) if (sv_dir / "model.int8.onnx").is_file() else None
    if aligner is None:
        print("  [WARN] SenseVoice model not found; falling back to sentence-anchor timing!", flush=True)

    aligned: dict[int, dict[str, Any]] = {}
    for p in plans:
        sents = scripts.get(p.slide_num, [])
        slide_wav = tts_dir / f"slide_{p.slide_num:02d}_full.wav"
        _, total_dur = concat_sentence_wavs(sents, slide_wav)
        words, asr_raw, elapsed_ms = align_sentences_to_timeline(sents, aligner)
        reveal_sched, cues = build_synchronized_schedule(p, sents, words)
        asr_v2, beats_v2 = to_pipeline_v2_asr_and_beats(sents, words, asr_raw, elapsed_ms)

        matched_cnt = sum(1 for w in words if w.matched)
        aligned[p.slide_num] = {
            "slide_wav": str(slide_wav),
            "total_dur_s": total_dur,
            "asr_raw_text": asr_raw,
            "word_count": len(words),
            "matched_word_count": matched_cnt,
            "word_timestamps": [w.to_dict() for w in words],
            "reveal_schedule": reveal_sched,
            "cues": [c.to_dict() for c in cues],
            "pipeline_v2_asr": asr_v2,
            "pipeline_v2_beats": beats_v2,
            "pipeline_v2_scene_graph": to_pipeline_v2_scene_graph(p),
        }
    _save_scripts(course_dir, scripts)
    _save_aligned(course_dir, aligned)
    print(f"  -> Aligned all {len(plans)} slides cleanly.", flush=True)
    return aligned


def stage_audit_and_render_slides(
    course_dir: Path,
    *,
    smartcourse_src_dir: Path,
    gemini_model: str = "gemini-helium",
    use_gemini_mp4_audit: bool = True,
    qwen4_base_url: str | None = None,
    qwen4_model: str = "qwen4-35b-a3b-ultra",
    fps: int = 24,
) -> list[SlideFeedbackRecord]:
    plans = _load_plans(course_dir)
    scripts = _load_scripts(course_dir)
    aligned = _load_aligned(course_dir)
    renders_dir = course_dir / "slides_rendered"
    renders_dir.mkdir(parents=True, exist_ok=True)
    has_gemini_key = bool(get_gemini_config().get("api_key"))

    records: list[SlideFeedbackRecord] = []
    for p in plans:
        al = aligned[p.slide_num]
        sents = scripts[p.slide_num]
        words = [WordTimestamp(**w) for w in al["word_timestamps"]]
        cues = [VisualCueSpec(**c) for c in al["cues"]]
        total_dur = float(al["total_dur_s"])
        slide_wav = Path(al["slide_wav"])

        fs_mp4 = renders_dir / f"slide_{p.slide_num:02d}_fullscreen.mp4"
        meta_p = renders_dir / f"slide_{p.slide_num:02d}_meta.json"
        raw_board_mp4 = renders_dir / f"slide_{p.slide_num:02d}_board_raw.mp4"
        need_raw = p.slide_num in (1, len(plans))
        if meta_p.is_file() and fs_mp4.is_file() and fs_mp4.stat().st_size > 20000 and ((not need_raw) or (raw_board_mp4.is_file() and raw_board_mp4.stat().st_size > 10000)):
            cached_meta = json.loads(meta_p.read_text(encoding="utf-8"))
            fb_d = cached_meta.get("feedback_report")
            if cached_meta.get("engine_version") == ENGINE_VERSION and isinstance(fb_d, dict):
                rec = SlideFeedbackRecord(**fb_d)
                records.append(rec)
                print(f"  [Audit+Render CACHED] slide {p.slide_num:02d}/{len(plans):02d}: status={rec.status}", flush=True)
                continue

        t0 = time.time()
        frames, final_cues, rec, stats = render_with_feedback_loop(
            p,
            sents,
            words,
            al["reveal_schedule"],
            cues,
            total_dur,
            out_dir=renders_dir / f"slide_{p.slide_num:02d}",
            qwen4_base_url=qwen4_base_url if (not use_gemini_mp4_audit) else None,
            qwen4_model=qwen4_model,
            fps=fps,
            max_retries=2,
        )
        # Render crisp 1080p full-screen dynamic slide MP4 (with subtitles + audio)
        render_fullscreen_slide_mp4_with_subtitles(
            frames, sents, slide_wav, fs_mp4, smartcourse_src_dir=smartcourse_src_dir, fps=fps
        )
        # Direct final-MP4 video+audio+subtitle audit via `gemini-helium` API when key is configured
        if use_gemini_mp4_audit and has_gemini_key:
            g_ok, g_defects, g_info = audit_rendered_mp4_gemini(
                fs_mp4,
                slide_num=p.slide_num,
                sentences=sents,
                cues=final_cues,
                model=gemini_model,
            )
            rec.final_vlm_scores = g_info
            rec.final_vlm_defects = g_defects
            if not g_ok:
                rec.initial_vlm_defects = list(g_defects)
                rec.status = "unresolved_failed"
        # Save clean un-subtitled animated slide video ONLY for Vidu S3 Studio anchor slides (first & last)
        if need_raw:
            from dev.sync_engine.studio_composer import encode_rgb_frames_to_mp4, fit_slide_to_16x9_no_pillarbox

            fc: dict[int, np.ndarray] = {}
            board_16x9 = []
            for fr in frames:
                fid = id(fr)
                if fid not in fc:
                    fc[fid] = fit_slide_to_16x9_no_pillarbox(fr, 1920, 1080)
                board_16x9.append(fc[fid])
            encode_rgb_frames_to_mp4(board_16x9, raw_board_mp4, fps=fps, wav_path=None, crf=18)
        # Save progressive meta contract with engine_version stamp
        prog_meta = to_pipeline_v2_progressive_meta(
            p, rec, al["reveal_schedule"], stats["total_frames"], stats["unique_frames"], {}
        )
        prog_meta["engine_version"] = ENGINE_VERSION
        meta_p.write_text(
            json.dumps(prog_meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        records.append(rec)
        print(
            f"  [Audit+Render] slide {p.slide_num:02d}/{len(plans):02d}: status={rec.status} "
            f"retries={rec.retries_used} ssim={rec.final_programmatic_metrics.get('final_vs_orig_ssim')} "
            f"vlm_defects={len(rec.final_vlm_defects)} ({time.time() - t0:.1f}s)",
            flush=True,
        )

    (course_dir / "feedback_records.json").write_text(
        json.dumps([r.to_dict() for r in records], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return records


def stage_compose_master(
    course_dir: Path,
    *,
    course_name: str,
    smartcourse_src_dir: Path,
    assets_bundle_dir: Path,
    gpu_index: str | None = None,
    use_vidu_studio: bool = True,
    fps: int = 24,
) -> Path:
    """Compose final master MP4 combining Vidu S3 Studio anchor slides + Full-Screen dynamic PPT slides."""
    plans = _load_plans(course_dir)
    scripts = _load_scripts(course_dir)
    aligned = _load_aligned(course_dir)
    renders_dir = course_dir / "slides_rendered"
    studio_dir = course_dir / "studio_vidu"
    studio_dir.mkdir(parents=True, exist_ok=True)

    # Use opening Slide 1 as real Vidu S3 Studio anchor (keeps every course featuring full-body live studio + crisp fullscreen dynamic slides)
    studio_slide_nums = {1} if (use_vidu_studio and gpu_index is not None and len(plans) >= 1) else set()

    segment_mp4s: list[Path] = []
    studio_log: list[dict[str, Any]] = []
    for p in plans:
        fs_mp4 = renders_dir / f"slide_{p.slide_num:02d}_fullscreen.mp4"
        if p.slide_num in studio_slide_nums:
            out_studio_mp4 = studio_dir / f"slide_{p.slide_num:02d}_studio_vidu.mp4"
            studio_stamp = studio_dir / f"slide_{p.slide_num:02d}_studio_vidu.version"
            cur_ver = studio_stamp.read_text(encoding="utf-8").strip() if studio_stamp.is_file() else ""
            if out_studio_mp4.is_file() and out_studio_mp4.stat().st_size > 100000 and cur_ver.startswith("v4_5plus1_helium"):
                print(f"  [Studio Vidu CACHED] slide {p.slide_num:02d} ({out_studio_mp4.name})", flush=True)
                studio_log.append({"slide_num": p.slide_num, "ok": True, "cached": True})
                segment_mp4s.append(out_studio_mp4)
                continue
            # Render real Vidu S3 full-body studio clip with live animated PPT board!
            raw_board = renders_dir / f"slide_{p.slide_num:02d}_board_raw.mp4"
            al = aligned[p.slide_num]
            sents = scripts[p.slide_num]
            slide_wav = Path(al["slide_wav"])

            # Re-read frames from raw_board for adapter compatibility or invoke avatar_vidu directly with board_video_mp4
            import cv2

            cap = cv2.VideoCapture(str(raw_board))
            board_frames_rgb: list[np.ndarray] = []
            while True:
                ok, fr = cap.read()
                if not ok:
                    break
                board_frames_rgb.append(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
            cap.release()

            t0 = time.time()
            res = render_studio_vidu_slide_mp4(
                board_frames_rgb,
                sents,
                slide_wav,
                out_studio_mp4,
                smartcourse_src_dir=smartcourse_src_dir,
                assets_bundle_dir=assets_bundle_dir,
                work_dir=studio_dir / f"s{p.slide_num:02d}_work",
                gpu_index=str(gpu_index),
                slide_num=p.slide_num,
                fps=fps,
            )
            studio_log.append({"slide_num": p.slide_num, "ok": res.get("ok"), "elapsed_s": round(time.time() - t0, 1), "error": res.get("error", "")})
            if res.get("ok") and out_studio_mp4.is_file():
                studio_stamp.write_text(ENGINE_VERSION, encoding="utf-8")
                print(f"  [Studio Vidu] slide {p.slide_num:02d} OK ({time.time() - t0:.1f}s)", flush=True)
                segment_mp4s.append(out_studio_mp4)
                continue
            print(f"  [Studio Vidu WARN] slide {p.slide_num:02d} failed ({res.get('error')}); keeping fullscreen dynamic slide", flush=True)
        segment_mp4s.append(fs_mp4)

    master_mp4 = course_dir / f"{course_name}_master.mp4"
    concat_slide_mp4s(segment_mp4s, master_mp4)
    (course_dir / "studio_compose_log.json").write_text(json.dumps(studio_log, ensure_ascii=False, indent=2), encoding="utf-8")
    write_course_report(course_dir, course_name, master_mp4)
    print(f"[Master Ready] {master_mp4}", flush=True)
    return master_mp4


def write_course_report(course_dir: Path, course_name: str, master_mp4: Path) -> Path:
    """Generate transparent per-page Markdown + HTML feedback-loop report (never hides failures)."""
    records_raw = json.loads((course_dir / "feedback_records.json").read_text(encoding="utf-8"))
    total = len(records_raw)
    cnt_pass = sum(1 for r in records_raw if r["status"] == "passed")
    cnt_repaired = sum(1 for r in records_raw if r["status"] == "passed_after_repair")
    cnt_degraded = sum(1 for r in records_raw if r["status"] == "degraded_passed")
    cnt_failed = sum(1 for r in records_raw if r["status"] == "unresolved_failed")

    lines = [
        f"# 课件质检与反馈循环报告：{course_name}",
        "",
        f"- 成片路径：`{master_mp4}`",
        f"- 总页数：**{total}** 页（首次直接通过 `{cnt_pass}` / 自动修复后通过 `{cnt_repaired}` / 安全降级后通过 `{cnt_degraded}` / **未修复异常页 `{cnt_failed}`**）",
        "",
        "| 页码 | 标题 | 原生动画 | 步骤/Cue | 终态SSIM | 首次检出问题 | 自动修正动作 | 降级项 | 最终状态 |",
        "|---:|---|:---:|:---:|---:|---|---|---|---:|",
    ]
    for r in records_raw:
        ssim = r.get("final_programmatic_metrics", {}).get("final_vs_orig_ssim", 0.0)
        init_p = "; ".join(r.get("initial_programmatic_violations", []) + r.get("initial_vlm_defects", [])) or "无"
        rep_a = "; ".join(r.get("repair_actions", [])) or "无"
        deg_i = "; ".join(r.get("degraded_items", [])) or "无"
        title_clean = str(r.get("title_text", "")).replace("|", "/")[:36]
        lines.append(
            f"| {r['slide_num']} | {title_clean} | {'是' if r['has_native_timing'] else '否'} | "
            f"{r['step_count']}/{r['cue_count']} | {ssim:.4f} | {init_p} | {rep_a} | {deg_i} | **{r['status']}** |"
        )

    unresolved = [r for r in records_raw if r["status"] == "unresolved_failed"]
    lines.append("")
    lines.append("## 未修复异常页明细（零隐瞒）")
    if not unresolved:
        lines.append("本课件当前无未修复异常页。")
    else:
        for r in unresolved:
            lines.append(f"- **第 {r['slide_num']} 页**（{r['title_text']}）：")
            lines.append(f"  - 最终程序违规：`{r.get('final_programmatic_violations')}`")
            lines.append(f"  - 最终 VLM 缺陷：`{r.get('final_vlm_defects')}`")
            lines.append(f"  - VLM 说明：{r.get('final_vlm_scores', {}).get('note', '')}")

    md_p = course_dir / "feedback_report.md"
    md_p.write_text("\n".join(lines), encoding="utf-8")

    # Also write lightweight HTML summary
    html_rows = []
    for r in records_raw:
        ssim = r.get("final_programmatic_metrics", {}).get("final_vs_orig_ssim", 0.0)
        init_p = "; ".join(r.get("initial_programmatic_violations", []) + r.get("initial_vlm_defects", [])) or "无"
        rep_a = "; ".join(r.get("repair_actions", [])) or "无"
        deg_i = "; ".join(r.get("degraded_items", [])) or "无"
        color = {"passed": "#e8f7ee", "passed_after_repair": "#eaf3ff", "degraded_passed": "#fff6e0", "unresolved_failed": "#fdeaea"}.get(r["status"], "#ffffff")
        html_rows.append(
            f"<tr style='background:{color}'><td>{r['slide_num']}</td><td>{html.escape(str(r.get('title_text',''))[:45])}</td>"
            f"<td>{'Native' if r['has_native_timing'] else 'Static'}</td><td>{r['step_count']}/{r['cue_count']}</td>"
            f"<td>{ssim:.4f}</td><td>{html.escape(init_p)}</td><td>{html.escape(rep_a)}</td>"
            f"<td>{html.escape(deg_i)}</td><td><b>{html.escape(r['status'])}</b></td></tr>"
        )
    html_doc = (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(course_name)}</title>"
        "<style>body{font-family:sans-serif;padding:20px}table{border-collapse:collapse;width:100%;font-size:13px}"
        "th,td{border:1px solid #ccc;padding:6px;text-align:left}th{background:#222;color:#fff}</style></head><body>"
        f"<h2>{html.escape(course_name)} — Feedback Loop Report</h2>"
        f"<p>Total={total} | Passed={cnt_pass} | Repaired={cnt_repaired} | Degraded={cnt_degraded} | Unresolved={cnt_failed}</p>"
        "<table><tr><th>Slide</th><th>Title</th><th>Mode</th><th>Steps/Cues</th><th>Final SSIM</th>"
        "<th>Initial Defects</th><th>Auto Repairs</th><th>Degraded</th><th>Status</th></tr>"
        + "".join(html_rows)
        + "</table></body></html>"
    )
    (course_dir / "feedback_report.html").write_text(html_doc, encoding="utf-8")
    return md_p


def write_code_freeze_manifest(src_dir: Path, out_path: Path) -> dict[str, Any]:
    """Record frozen file inventory (paths, byte sizes, mtimes) prior to blind-test execution."""
    files = []
    for pyf in sorted(src_dir.rglob("*.py")):
        st = pyf.stat()
        files.append({"path": str(pyf.relative_to(src_dir)), "size_bytes": st.st_size, "mtime_ns": st.st_mtime_ns})
    manifest = {
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "src_dir": str(src_dir),
        "file_count": len(files),
        "files": files,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser(description="Dev-Zone Universal Sync Engine Runner")
    ap.add_argument("--stage", choices=["analyze", "plan", "tts_align", "audit_render", "compose", "all"], required=True)
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--course-name", required=True)
    ap.add_argument("--course-title", default="")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--dev-root", required=True)
    ap.add_argument("--smartcourse-src", required=True)
    ap.add_argument("--assets-bundle", required=True)
    ap.add_argument("--cosyvoice-python", required=True)
    ap.add_argument("--max-slides", type=int, default=None)
    ap.add_argument("--planner", choices=["gemini", "qwen4"], default="gemini")
    ap.add_argument("--gemini-model", default="gemini-helium")
    ap.add_argument("--qwen4-url", default="")
    ap.add_argument("--qwen4-model", default="qwen4-35b-a3b-ultra")
    ap.add_argument("--gpu", default="1")
    ap.add_argument("--no-vidu", action="store_true")
    args = ap.parse_args()

    course_dir = Path(args.out_dir)
    dev_root = Path(args.dev_root)
    pptx_p = Path(args.pptx)
    sc_src = Path(args.smartcourse_src)
    ab_dir = Path(args.assets_bundle)
    cv_py = Path(args.cosyvoice_python)

    if args.stage in ("analyze", "all"):
        stage_analyze(pptx_p, course_dir, dev_root, max_slides=args.max_slides)
    if args.stage in ("plan", "all"):
        stage_plan_scripts(
            course_dir,
            course_title=args.course_title or args.course_name,
            planner=args.planner,
            gemini_model=args.gemini_model,
            qwen4_base_url=args.qwen4_url,
            qwen4_model=args.qwen4_model,
        )
    if args.stage in ("tts_align", "all"):
        stage_tts_and_align(course_dir, assets_bundle_dir=ab_dir, cosyvoice_python=cv_py, gpu_index=args.gpu)
    if args.stage in ("audit_render", "all"):
        stage_audit_and_render_slides(
            course_dir,
            smartcourse_src_dir=sc_src,
            gemini_model=args.gemini_model,
            use_gemini_mp4_audit=(args.planner == "gemini"),
            qwen4_base_url=args.qwen4_url or None,
            qwen4_model=args.qwen4_model,
        )
    if args.stage in ("compose", "all"):
        stage_compose_master(
            course_dir,
            course_name=args.course_name,
            smartcourse_src_dir=sc_src,
            assets_bundle_dir=ab_dir,
            gpu_index=None if args.no_vidu else args.gpu,
            use_vidu_studio=(not args.no_vidu),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
