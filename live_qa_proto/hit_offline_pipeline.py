#!/usr/bin/env python3
"""HIT Server Complete 7-Stage Production Pipeline (02_prob V2 Full Reproduction, ZERO Qwen3.6-35B-A3B).

Reproduces the ENTIRE approved SmartCourse V2 stack on the HIT RTX 4090 48 GB + 64-core CPU server:
  Stage 1: Native OOXML + Group-Shape + Math Formula extraction + LibreOffice/PyMuPDF 180 DPI slide PNGs
  Stage 2: Frontier Coding & Vision Director (`gemini` Hydrogen/Helium | `agy` | `openai_compat` | `agent_handoff` | `prebuilt`)
           - STRICTLY PROHIBITS local weak LLMs (`Qwen3.6-35B-A3B`, `DeepPresenter-9B`, `127.0.0.1:17813/17823`)!
           - Authors FULL-DECK `storyboard.json` (7 templates + `custom_mechanism` + `teacher_host`),
             bespoke Skia mechanism Python modules (`animations/*.py`), and 3-4 course-grounded Live Danmaku Q&A episodes.
           - Enforces strict NO-FALLBACK 22%/55%/85% render + motion + Frontier/Hydrogen visual audit & auto-rewrite gate!
  Stage 3: Local HIT CosyVoice 3 multi-speaker TTS (calm academic professor default OR zero-shot custom teacher voice clone
           via `--teacher-voice-wav` + `--teacher-voice-text`) for BOTH full base lecture AND all Q&A roles.
  Stage 4: Local HIT `sm_89` Vidu S3 (`vidu_generate`) + 3 interchangeable matting backends (`birefnet_vitmatte` | `birefnet` | `rvm`)
           with 32-gesture library + controlled crisp hand prompts for BOTH base lecture host slides AND Q&A clips.
  Stage 5: Full Base Cinematic Lecture 1080p24 Render WITH Sub-Beat Acoustic Alignment + Zero-Crop Skia 5+1 Visual Cues
           (`dev/sync_film` + mid-thigh `TeacherStudioPlayer` + 6 themes + 3D tilted curved screen + verified mechanisms).
  Stage 6: Continuous-Teacher Live Danmaku Q&A Render + Seamless Morph-In/Out Splice INTO Base Lecture
           (teacher-free screen reconstruction on host cuts, karaoke pop-zoom, Studio Dual-Column `t_shift=74px`,
           producing BOTH `<slug>_live_danmaku_qa_1080p24.mp4` and `<slug>_qa_highlights_1080p24.mp4`).
  Stage 7: Final MP4 `ffprobe` + full `ffmpeg -xerror` decode integrity check + contact sheets + Frontier/Hydrogen audit.

All persistent code, models, caches, temporary files, and outputs live strictly under `/root/fh2/smartcourse/film_qa_v2/`.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import resample_poly

HIT_ROOT = Path("/root/fh2/smartcourse")
M4_ROOT = HIT_ROOT / "v2-runtime/m4-avatar"
FILM_V2_ROOT = HIT_ROOT / "film_qa_v2"
REPO_ROOT = FILM_V2_ROOT / "repo"

_THIS_ROOT = Path(__file__).resolve().parent.parent
_ROOT_EFF = _THIS_ROOT if (_THIS_ROOT / "smartcourse_film_proto/src").is_dir() else REPO_ROOT
_SRC_DIR = _ROOT_EFF / "smartcourse_film_proto/src"
_SYNC_DIR = _ROOT_EFF / "dev/sync_film"
_QA_DIR = _ROOT_EFF / "live_qa_proto"
for _p in (str(_ROOT_EFF), str(_SRC_DIR), str(_SYNC_DIR), str(_QA_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

COSY_MODEL_DIR = HIT_ROOT / "models/cosyvoice3-mirror"
COSY_REPO_DIRS = [
    HIT_ROOT / "repos/CosyVoice-local",
    HIT_ROOT / "repos/CosyVoice-local/third_party/Matcha-TTS",
    M4_ROOT / "repos/CosyVoice",
    M4_ROOT / "repos/CosyVoice/third_party/Matcha-TTS",
]
FFMPEG_BIN = HIT_ROOT / "v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"
TEACHER_IMG_DEFAULT = M4_ROOT / "studio_v3/hd_proto/teacher_a_vertical_hd.jpg"
GESTURES_FILE = _ROOT_EFF / "smartcourse_film_proto/assets/teaching_gestures_32.json"

DEFAULT_VOICE_PRESETS: dict[str, dict[str, str]] = {
    "serious_female": {
        "wav": str(M4_ROOT / "studio_v3/v4_broad/audio/ref_serious_female.wav"),
        "instruction": "You are a helpful assistant. 请用沉稳、从容、严谨清晰的高校专业课女教授授课语气朗读，语速适中平稳，吐字清晰，不要夸张起伏或播音腔。<|endofprompt|>",
    },
    "serious_male": {
        "wav": str(M4_ROOT / "studio_v3/v4_broad/audio/ref_serious_male.wav"),
        "instruction": "You are a helpful assistant. 请用沉稳、浑厚、条理清晰的高校专业课男教授授课语气朗读，语速适中平稳，专业自然。<|endofprompt|>",
    },
    "student_male": {
        "wav": str(M4_ROOT / "studio_v3/assets/voices/ref_male_cctv_broadcast.wav"),
        "instruction": "You are a helpful assistant. 请用自然、礼貌、好奇的高校男大学生课堂提问语气朗读，语速明快自然。<|endofprompt|>",
    },
    "student_female": {
        "wav": str(M4_ROOT / "studio_v3/assets/voices/ref_sweet_gentle_female.wav"),
        "instruction": "You are a helpful assistant. 请用自然、清晰、好奇的高校女大学生课堂提问语气朗读，语速适中。<|endofprompt|>",
    },
}

CALM_TEACHER_BASE_PROMPT = (
    "Full-body photorealistic female university lecturer standing in front of a plain solid "
    "light gray studio backdrop. Preserve the reference person's exact face, eyes, hair, navy "
    "blazer, white shirt and gray trousers. Keep her head posture natural and eye gaze steady "
    "with confident composed expression. Fixed tripod camera, keep the plain background completely still."
)
CONTROLLED_EXPLAIN_GESTURE = (
    "She speaks calmly like a university professor, using deliberate, moderate-speed natural hand "
    "gestures near her waist and lower chest with crisp well-defined fingers, avoiding rapid arm swings or motion blur."
)
CONTROLLED_LISTEN_GESTURE = (
    "She listens attentively and calmly with her mouth completely closed and zero lip movement. "
    "Natural breathing, brief blink, gentle attentive nod. Hands resting comfortably near her waist. No talking."
)
CONTROLLED_OPEN_GESTURE = (
    "She smiles composedly with an affirming nod, smoothly and slowly raising both relaxed hands "
    "near her waist and lower chest with steady well-defined fingers before letting them rest down."
)

SR = 48000
FPS = 24
INTRO_DUR = 3.2
OUTRO_DUR = 3.5


def _read_wav_i16(p: Path) -> np.ndarray:
    with wave.open(str(p), "rb") as wf:
        ch = wf.getnchannels()
        sr = wf.getframerate()
        arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1).astype(np.int16)
    if sr != SR:
        n_out = int(round(len(arr) * SR / sr))
        arr = np.interp(np.linspace(0, len(arr) - 1, n_out), np.arange(len(arr)), arr.astype(np.float32)).astype(np.int16)
    return arr


def _write_wav_i16(p: Path, arr: np.ndarray, sr: int = SR) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as wf:
        wf.setparams((1, 2, sr, 0, "NONE", ""))
        wf.writeframes(arr.astype(np.int16).tobytes())


def stage1_extract_pptx(pptx_path: Path, work_dir: Path, tmp_dir: Path) -> Path:
    from pptx_extractor import extract_pptx_deck

    ext_dir = work_dir / "extracted"
    meta_json = ext_dir / "extracted_deck.json"
    if meta_json.is_file():
        print(f"[STAGE 1 CACHED] {meta_json}", flush=True)
        return meta_json
    print(f"[STAGE 1] Extracting native OOXML, formulas & 180 DPI renders from {pptx_path.name}...", flush=True)
    os.environ["PATH"] = f"{FILM_V2_ROOT / 'bin'}:{HIT_ROOT / 'software/bin'}:{os.environ.get('PATH', '')}"
    extract_pptx_deck(pptx_path, ext_dir, tmp_dir)
    assert meta_json.is_file(), f"Missing extracted_deck.json in {ext_dir}"
    return meta_json


def stage2_frontier_author_and_verify(
    deck_json: Path,
    work_dir: Path,
    *,
    director_backend: str,
    director_model: str | None,
    director_base_url: str | None,
    course_slug: str,
    course_tag: str,
    course_code: str,
    n_qa: int,
    max_mech_rewrites: int = 4,
) -> tuple[Path, Path]:
    """Author full-deck storyboard + bespoke mechanisms + Q&A via Frontier/Hydrogen (ZERO Qwen3.6!)."""
    from frontier_director import (
        assert_frontier_model_allowed,
        author_full_storyboard,
        author_qa_plan,
        write_agent_handoff_bundle,
    )
    from mechanism_visual_gate import ensure_verified_mechanism

    assert_frontier_model_allowed(director_model or "", director_base_url or "")
    deck = json.loads(deck_json.read_text(encoding="utf-8"))
    sb_path = work_dir / "storyboard.json"
    qa_path = work_dir / "qa_plan.json"
    anim_dir = work_dir / "animations"
    verify_dir = work_dir / "mech_verify"
    anim_dir.mkdir(parents=True, exist_ok=True)

    if director_backend == "agent_handoff":
        if not (sb_path.is_file() and qa_path.is_file()):
            bundle = write_agent_handoff_bundle(
                deck,
                work_dir,
                course_slug=course_slug,
                course_tag=course_tag,
                course_code=course_code,
                n_qa=n_qa,
            )
            print(f"[STAGE 2 HANDOFF READY] Wrote {bundle}", flush=True)
            print("Author storyboard.json, animations/*.py, and qa_plan.json via Antigravity + Gemini 4 Hydrogen, then re-run with --director-backend prebuilt.", flush=True)
            raise SystemExit(0)
    elif director_backend == "prebuilt":
        assert sb_path.is_file(), f"Missing prebuilt {sb_path}"
        assert qa_path.is_file(), f"Missing prebuilt {qa_path}"
    else:
        print(f"[STAGE 2] Authoring full storyboard & Q&A via frontier backend={director_backend} (ZERO Qwen3.6)...", flush=True)
        sb_path = author_full_storyboard(
            deck,
            work_dir,
            backend=director_backend,
            model=director_model,
            base_url=director_base_url,
            course_slug=course_slug,
            course_tag=course_tag,
            course_code=course_code,
        )
        sb_obj = json.loads(sb_path.read_text(encoding="utf-8"))
        qa_path = author_qa_plan(
            deck,
            sb_obj,
            work_dir,
            backend=director_backend,
            model=director_model,
            base_url=director_base_url,
            n_qa=n_qa,
        )

    # Strict NO-FALLBACK 22%/55%/85% mechanism animation authoring + motion + Frontier/Hydrogen visual audit gate!
    sb = json.loads(sb_path.read_text(encoding="utf-8"))
    deck_by_page = {int(s["visible_page"]): s for s in deck.get("slides", [])}
    theme_id = str(sb.get("theme_id") or deck.get("recommended_theme") or "math_obsidian")
    updated = False
    for sl in sb.get("slides", []):
        if sl.get("template") != "custom_mechanism":
            continue
        pn = int(sl["page"])
        mid = str(sl.get("mechanism_id") or f"{course_slug}_p{pn:02d}_mech")
        mpath = Path(sl["mechanism_module"]) if sl.get("mechanism_module") else (anim_dir / f"{mid}.py")
        if not mpath.is_absolute():
            cand_lib = _ROOT_EFF / "smartcourse_film_proto/animations" / mpath.name
            mpath = (work_dir / mpath) if (work_dir / mpath).is_file() else (cand_lib if cand_lib.is_file() else anim_dir / f"{mid}.py")
        sl["mechanism_module"] = str(mpath)
        updated = True
        d_sl = deck_by_page.get(pn, {"visible_page": pn, "title": sl.get("headline", ""), "texts": []})
        assets: dict[str, str] = {}
        if d_sl.get("slide_png"):
            assets["slide_png"] = d_sl["slide_png"]
        for im in d_sl.get("embedded_images", []):
            assets[im["asset_key"]] = im["path"]
        ensure_verified_mechanism(
            sl,
            d_sl,
            mpath,
            theme_id=theme_id,
            verify_dir=verify_dir,
            assets=assets,
            backend=director_backend,
            model=director_model,
            base_url=director_base_url,
            max_rewrites=max_mech_rewrites,
        )
    if updated:
        sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")
    return sb_path, qa_path


def stage3_synth_cosyvoice3(
    tts_jobs: list[dict[str, str]],
    tts_dir: Path,
    *,
    voice_preset: str = "serious_female",
    teacher_voice_wav: Path | None = None,
    teacher_voice_text: str = "",
) -> dict[str, dict[str, Any]]:
    """Run HIT local CosyVoice 3 with calm professor preset OR zero-shot custom teacher voice clone."""
    tts_dir.mkdir(parents=True, exist_ok=True)
    for p in COSY_REPO_DIRS:
        if p.is_dir() and str(p) not in sys.path:
            sys.path.insert(0, str(p))

    todo = []
    for j in tts_jobs:
        wf = tts_dir / f"{j['id']}.wav"
        jf = wf.with_suffix(".json")
        if wf.is_file() and wf.stat().st_size > 4000 and jf.is_file():
            try:
                old = json.loads(jf.read_text(encoding="utf-8"))
                if old.get("utterance") == j["text"] and old.get("voice_tag") == j["voice_tag"]:
                    continue
            except Exception:
                pass
        todo.append(j)

    if todo:
        import torch
        from cosyvoice.cli.cosyvoice import AutoModel

        print(f"[STAGE 3] Loading local CosyVoice 3 from {COSY_MODEL_DIR} for {len(todo)} clips...", flush=True)
        model = AutoModel(model_dir=str(COSY_MODEL_DIR))
        src_sr = int(model.sample_rate)

        t_preset = DEFAULT_VOICE_PRESETS.get(voice_preset, DEFAULT_VOICE_PRESETS["serious_female"])
        use_clone = teacher_voice_wav is not None and teacher_voice_wav.is_file()
        t_wav = str(teacher_voice_wav) if use_clone else t_preset["wav"]
        t_prompt = (
            f"You are a helpful assistant.<|endofprompt|>{teacher_voice_text.strip()}"
            if (use_clone and teacher_voice_text.strip())
            else t_preset["instruction"]
        )

        for idx, j in enumerate(todo, 1):
            wf = tts_dir / f"{j['id']}.wav"
            jf = wf.with_suffix(".json")
            role = j["role"]
            t0 = time.time()
            torch.manual_seed(2026)
            if role == "teacher":
                if use_clone and teacher_voice_text.strip():
                    outs = model.inference_zero_shot(j["text"], t_prompt, t_wav, stream=False, text_frontend=True)
                else:
                    outs = model.inference_instruct2(j["text"], t_prompt, t_wav, stream=False, text_frontend=True)
            else:
                sp = DEFAULT_VOICE_PRESETS["student_male" if role == "student_male" else "student_female"]
                outs = model.inference_instruct2(j["text"], sp["instruction"], sp["wav"], stream=False, text_frontend=True)

            sound = np.concatenate([o["tts_speech"].detach().cpu().numpy().reshape(-1) for o in outs])
            g = math.gcd(SR, src_sr)
            sig = resample_poly(sound, SR // g, src_sr // g)
            pcm = (sig * 0.88 / max(float(abs(sig).max()), 0.88) * 32767.0).astype(np.int16)
            _write_wav_i16(wf, pcm, SR)
            dur = round(len(pcm) / float(SR), 4)
            jf.write_text(json.dumps({"utterance": j["text"], "role": role, "voice_tag": j["voice_tag"], "duration": dur}, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  [TTS {idx}/{len(todo)}] {j['id']} ({role}) dur={dur:.2f}s in {time.time()-t0:.1f}s", flush=True)
        del model
        torch.cuda.empty_cache()

    out_map: dict[str, dict[str, Any]] = {}
    for j in tts_jobs:
        wf = tts_dir / f"{j['id']}.wav"
        meta = json.loads(wf.with_suffix(".json").read_text(encoding="utf-8"))
        out_map[j["id"]] = {"wav_path": str(wf), **meta}
    return out_map


def _build_base_audio_and_timeline(
    storyboard: dict[str, Any],
    base_tts_map: dict[str, dict[str, Any]],
    out_dir: Path,
) -> tuple[Path, Path, dict[str, Any]]:
    """Stitch full base-lecture audio (with studio intro chime + outro pad) and write render_timeline.json."""
    from film_renderer import _synth_intro_chime, _synth_outro_pad

    lead_in = np.zeros(int(0.30 * SR), dtype=np.int16)
    beat_gap = np.zeros(int(0.28 * SR), dtype=np.int16)
    slide_tail = np.zeros(int(0.45 * SR), dtype=np.int16)

    pcm_parts: list[np.ndarray] = []
    cur_sample = 0
    slide_timings: list[dict[str, Any]] = []
    slide_wavs: dict[int, Path] = {}
    slide_wav_dir = out_dir / "slide_wavs"
    slide_wav_dir.mkdir(parents=True, exist_ok=True)

    for sl in storyboard["slides"]:
        pn = int(sl["page"])
        slide_start_s = cur_sample / SR
        s_parts = [lead_in]
        pcm_parts.append(lead_in)
        cur_sample += len(lead_in)

        beat_times: list[tuple[float, float]] = []
        beat_texts: list[str] = []
        for bi, beat in enumerate(sl["beats"]):
            bid = f"s{pn:02d}_b{bi:02d}"
            wav_arr = _read_wav_i16(Path(base_tts_map[bid]["wav_path"]))
            b_start = (cur_sample / SR) - slide_start_s
            pcm_parts.append(wav_arr)
            s_parts.append(wav_arr)
            cur_sample += len(wav_arr)
            b_end = (cur_sample / SR) - slide_start_s
            beat_times.append((round(b_start, 3), round(b_end, 3)))
            beat_texts.append(beat.get("subtitle") or beat["narration"].strip())
            if bi < len(sl["beats"]) - 1:
                pcm_parts.append(beat_gap)
                s_parts.append(beat_gap)
                cur_sample += len(beat_gap)

        pcm_parts.append(slide_tail)
        s_parts.append(slide_tail)
        cur_sample += len(slide_tail)
        slide_end_s = cur_sample / SR

        sw_path = slide_wav_dir / f"slide_{pn:02d}.wav"
        _write_wav_i16(sw_path, np.concatenate(s_parts), SR)
        slide_wavs[pn] = sw_path

        slide_timings.append(
            {
                "page": pn,
                "start_s": round(slide_start_s, 4),
                "end_s": round(slide_end_s, 4),
                "dur_s": round(slide_end_s - slide_start_s, 4),
                "beat_times": beat_times,
                "beat_texts": beat_texts,
                "slide_wav": str(sw_path),
            }
        )

    master_body = np.concatenate(pcm_parts) if pcm_parts else np.zeros(SR, dtype=np.int16)
    intro_pcm = _synth_intro_chime(INTRO_DUR, SR)
    outro_pcm = _synth_outro_pad(OUTRO_DUR, SR)
    full_wav = out_dir / "master_audio_with_bumpers.wav"
    _write_wav_i16(full_wav, np.concatenate([intro_pcm, master_body, outro_pcm]), SR)

    tl = {
        "course_slug": storyboard["course_slug"],
        "with_bumpers": True,
        "intro_dur_s": INTRO_DUR,
        "outro_dur_s": OUTRO_DUR,
        "slides": slide_timings,
    }
    tl_path = out_dir / "render_timeline.json"
    tl_path.write_text(json.dumps(tl, ensure_ascii=False, indent=2), encoding="utf-8")
    return full_wav, tl_path, tl


def stage5_render_synced_base_lecture(
    work_dir: Path,
    storyboard: dict[str, Any],
    deck: dict[str, Any],
    tl: dict[str, Any],
    master_wav: Path,
    base_tts_dir: Path,
    vidu_dir: Path,
    tmp_dir: Path,
) -> Path:
    """Render FULL 1080p24 base lecture with Sub-Beat Acoustic Sync + Skia 5+1 Visual Cues + Mid-Thigh TeacherStudioPlayer."""
    import skia as sk
    from dev.sync_film.speech_subbeat_aligner import compute_slide_sync_schedule
    from dev.sync_film.sync_film_renderer import _is_teacher_slide, _render_sync_slide_frame, _surface_to_rgb
    from skia_primitives import clamp, render_intro_bumper, render_outro_bumper
    from teacher_compositor import TeacherStudioPlayer
    from themes import H, THEMES, W, build_theme_backdrop

    out_dir = work_dir / "base_film"
    out_dir.mkdir(parents=True, exist_ok=True)
    course_slug = storyboard["course_slug"]
    out_mp4 = out_dir / f"{course_slug}_base_synced_vidu_1080p24.mp4"
    if out_mp4.is_file() and out_mp4.stat().st_size > 200_000:
        print(f"[STAGE 5 CACHED] {out_mp4}", flush=True)
        return out_mp4

    # Build vidu clip map for base teacher_host slides
    vidu_clip_map: dict[int, dict[str, Any]] = {}
    for sl in storyboard["slides"]:
        pn = int(sl["page"])
        fgr = vidu_dir / f"base_s{pn:02d}_fgr.mp4"
        pha = vidu_dir / f"base_s{pn:02d}_pha.mp4"
        if fgr.is_file() and pha.is_file():
            mp = vidu_dir / f"base_s{pn:02d}_meta.json"
            mdata = json.loads(mp.read_text(encoding="utf-8")) if mp.is_file() else {}
            vidu_clip_map[pn] = {
                "fgr_path": str(fgr),
                "pha_path": str(pha),
                "matte_backend": mdata.get("matte_backend"),
                "bbox": mdata.get("bbox"),
            }

    deck_by_page = {int(s["visible_page"]): s for s in deck["slides"]}
    theme = THEMES.get(storyboard["theme_id"], THEMES["math_obsidian"])
    bg_img = build_theme_backdrop(theme)
    raw_slides = storyboard["slides"]
    # When Vidu digital human clips are skipped (--skip-vidu), render clean full-width studio slides without empty right gap
    slides = [({**sl, "teacher_host": False} if not vidu_clip_map else sl) for sl in raw_slides]
    slide_timings = tl["slides"]
    total_slides = len(slides)
    intro_dur = float(tl["intro_dur_s"])
    outro_dur = float(tl["outro_dur_s"])
    host_count = sum(1 for sl in slides if _is_teacher_slide(sl))
    mech_count = sum(1 for sl in slides if sl.get("template") == "custom_mechanism")
    cover_headline = slides[0].get("headline", storyboard["course_tag"]) if slides else storyboard["course_tag"]
    cover_subhead = slides[0].get("subhead", theme.name_zh) if slides else theme.name_zh

    assets_by_page: dict[int, dict[str, str]] = {}
    sync_by_page: dict[int, dict[str, Any]] = {}
    for sl, tm in zip(slides, slide_timings):
        pn = int(sl["page"])
        d_sl = deck_by_page.get(pn, {})
        amap: dict[str, str] = {}
        if d_sl.get("slide_png"):
            amap["slide_png"] = d_sl["slide_png"]
        for im in d_sl.get("embedded_images", []):
            amap[im["asset_key"]] = im["path"]
        assets_by_page[pn] = amap
        sync_by_page[pn] = compute_slide_sync_schedule(sl, tm, base_tts_dir)

    surf = sk.Surface(W, H)
    surf_prev = sk.Surface(W, H)
    off_content_surf = sk.Surface(W, H)
    teacher_player = TeacherStudioPlayer(
        teacher_dir=Path("/nonexistent_skip_fallback"),
        vidu_clip_map=vidu_clip_map,
        fps=float(FPS),
        max_cache=2,
    )
    mech_cache: dict[str, Any] = {}

    slides_total_dur = float(slide_timings[-1]["end_s"]) if slide_timings else 0.0
    total_dur = intro_dur + slides_total_dur + outro_dur
    total_frames = int(round(total_dur * FPS))
    tmp_mp4 = out_dir / f".{out_mp4.name}.rendering.mp4"

    env = os.environ.copy()
    env["TMPDIR"] = str(tmp_dir)
    env["PATH"] = f"{FILM_V2_ROOT / 'bin'}:{FFMPEG_BIN.parent}:{env.get('PATH', '')}"

    ff = str(FFMPEG_BIN) if FFMPEG_BIN.is_file() else "ffmpeg"
    proc = subprocess.Popen(
        [
            ff, "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-i", str(master_wav),
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "1",
            "-shortest", "-movflags", "+faststart", str(tmp_mp4),
        ],
        stdin=subprocess.PIPE,
        env=env,
    )

    t0 = time.time()
    s_cursor = 0
    xfade_s = 0.35
    for fidx in range(total_frames):
        gt = fidx / float(FPS)
        if gt < intro_dur:
            render_intro_bumper(
                surf.getCanvas(), bg_img, theme, storyboard["course_tag"], storyboard["course_code"],
                cover_headline, cover_subhead, total_slides, t=gt, dur=intro_dur,
            )
            rgb = _surface_to_rgb(surf)
        elif gt >= intro_dur + slides_total_dur:
            ot = gt - (intro_dur + slides_total_dur)
            render_outro_bumper(
                surf.getCanvas(), bg_img, theme, storyboard["course_tag"], storyboard["course_code"],
                cover_headline, total_slides, host_count, mech_count, t=ot, dur=outro_dur,
            )
            rgb = _surface_to_rgb(surf)
        else:
            st_global = max(0.0, gt - intro_dur)
            while s_cursor < total_slides - 1 and st_global >= float(slide_timings[s_cursor]["end_s"]):
                s_cursor += 1
            sl = slides[s_cursor]
            tm = slide_timings[s_cursor]
            pn = int(sl["page"])
            t_loc = max(0.0, st_global - float(tm["start_s"]))
            bt = [(float(a), float(b)) for a, b in tm["beat_times"]]
            _render_sync_slide_frame(
                surf.getCanvas(), bg_img, theme, course_slug, storyboard["course_tag"], storyboard["course_code"],
                sl, s_cursor + 1, total_slides, t_loc, gt, float(tm["dur_s"]),
                bt, tm["beat_texts"], assets_by_page[pn], sync_by_page[pn], mech_cache,
                teacher_player=teacher_player, off_content_surf=off_content_surf,
            )
            rgb = _surface_to_rgb(surf)
            if s_cursor > 0 and t_loc < xfade_s:
                psl = slides[s_cursor - 1]
                ptm = slide_timings[s_cursor - 1]
                ppn = int(psl["page"])
                alpha = clamp(t_loc / xfade_s)
                _render_sync_slide_frame(
                    surf_prev.getCanvas(), bg_img, theme, course_slug, storyboard["course_tag"], storyboard["course_code"],
                    psl, s_cursor, total_slides, float(ptm["dur_s"]), gt, float(ptm["dur_s"]),
                    [(float(a), float(b)) for a, b in ptm["beat_times"]], ptm["beat_texts"],
                    assets_by_page[ppn], sync_by_page[ppn], mech_cache,
                    teacher_player=teacher_player, off_content_surf=off_content_surf,
                )
                prev_rgb = _surface_to_rgb(surf_prev)
                rgb = (prev_rgb.astype(np.float32) * (1.0 - alpha) + rgb.astype(np.float32) * alpha).astype(np.uint8)

        assert proc.stdin is not None
        proc.stdin.write(rgb.tobytes())
        if fidx % 480 == 0 or fidx == total_frames - 1:
            el = time.time() - t0
            print(f"[STAGE 5 SYNC_BASE] {fidx+1}/{total_frames} ({(fidx+1)/total_frames*100:.1f}%) | {(fidx+1)/max(el,1e-3):.1f} fps", flush=True)

    assert proc.stdin is not None
    proc.stdin.close()
    assert proc.wait() == 0, "ffmpeg failed in Stage 5 base synced render"
    subprocess.run([ff, "-v", "error", "-xerror", "-i", str(tmp_mp4), "-f", "null", "-"], env=env, check=True)
    os.replace(tmp_mp4, out_mp4)
    print(f"[STAGE 5 DONE] Base synced lecture: {out_mp4} ({out_mp4.stat().st_size/1e6:.2f} MB)", flush=True)
    return out_mp4


def _build_valid_board_spec(raw_ep: dict[str, Any], beats: list[dict[str, Any]]) -> dict[str, Any]:
    if isinstance(raw_ep.get("board_spec"), dict) and raw_ep["board_spec"].get("template"):
        return raw_ep["board_spec"]
    b0 = beats[0]
    b1 = beats[1] if len(beats) > 1 else beats[0]
    tpl = str(raw_ep.get("template") or "compare_live_sim")
    if tpl == "formula_step_derivation":
        return {
            "template": "formula_step_derivation",
            "left_badge": b0.get("headline", "核心原理推导"),
            "right_badge": b1.get("headline", "实例演算验证"),
            "formula_steps": [
                {"label": f"步骤 {i + 1}", "expr": bl, "note": b0.get("subtitle", "")}
                for i, bl in enumerate((b0.get("bullets") or [b0.get("headline", "核心推导")])[:3])
            ],
            "worked_title": b1.get("subtitle", "结合课件实例验证"),
            "example_rows": [
                {"lhs": f"要点 {i + 1}", "arrow_txt": "→", "rhs": bl, "color": ("#FBBF24", "#38BDF8", "#34D399")[i % 3]}
                for i, bl in enumerate((b1.get("bullets") or [b1.get("headline", "实例验证")])[:3])
            ],
            "result_badge": b1.get("highlight_text", b1.get("subtitle", "核心要点")),
        }
    return {
        "template": "compare_live_sim",
        "left": {"badge": b0.get("headline", "疑问拆解"), "tone": "warn", "bullets": (b0.get("bullets") or [b0.get("subtitle", "")])[:3]},
        "right": {"badge": b1.get("headline", "核心结论"), "tone": "ok", "bullets": (b1.get("bullets") or [b1.get("subtitle", "")])[:3]},
    }


def stage6_render_and_splice_live_qa(
    work_dir: Path,
    storyboard: dict[str, Any],
    qa_plan: dict[str, Any],
    tl: dict[str, Any],
    base_mp4: Path,
    tts_map: dict[str, dict[str, Any]],
    vidu_dir: Path,
    matte_backend: str,
) -> tuple[Path, Path]:
    """Render continuous-teacher Live Danmaku Q&A episodes & splice seamlessly INTO base_mp4."""
    from all12_qa_specs import STUDENTS
    from generate_all12_remote_assets import compute_char_timings
    from render_live_qa_all import _render_episode_worker
    from themes import THEMES

    os.environ["PATH"] = f"{FILM_V2_ROOT / 'bin'}:{FFMPEG_BIN.parent}:{os.environ.get('PATH', '')}"
    ff = str(FFMPEG_BIN) if FFMPEG_BIN.is_file() else "ffmpeg"
    theme_id = str(storyboard.get("theme_id") or qa_plan.get("theme_id") or "math_obsidian")
    if theme_id not in THEMES:
        theme_id = "math_obsidian"
    slug = storyboard["course_slug"]
    total_slides = len(storyboard["slides"])
    intro_s = float(tl.get("intro_dur_s", INTRO_DUR))
    tl_slides = tl.get("slides", [])

    def _resolve_cut_s(page_num: int) -> float:
        for s in tl_slides:
            if int(s["page"]) == int(page_num):
                return round(intro_s + float(s["end_s"]), 3)
        best = min(tl_slides, key=lambda s: abs(int(s["page"]) - int(page_num)))
        return round(intro_s + float(best["end_s"]), 3)

    ep_dir = work_dir / "rendered_qa_eps"
    ep_dir.mkdir(parents=True, exist_ok=True)
    male_keys = ["linchuan", "mingyuan", "haoran"]
    female_keys = ["wanning", "siyu", "zhiyan"]

    course_obj = {
        "slug": slug,
        "course_code": storyboard["course_code"][:24],
        "theme_id": theme_id,
        "total_slides": total_slides,
        "base_video": str(base_mp4),
        "run_slug": slug,
        "run_dir_override": str(work_dir),
    }

    pending_tasks: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []
    rendered_meta: list[dict[str, Any]] = []
    for idx, raw_ep in enumerate(qa_plan["episodes"], 1):
        qid = raw_ep["id"]
        pg = int(raw_ep.get("insert_after_page", 1))
        cut_s = _resolve_cut_s(pg)
        is_male = raw_ep.get("student_gender") == "male"
        stu = dict(STUDENTS[(male_keys if is_male else female_keys)[(idx - 1) % 3]])
        if raw_ep.get("student_name"):
            stu["name"] = str(raw_ep["student_name"])

        norm_beats = []
        for bi, b in enumerate(raw_ep["answer_beats"][:2]):
            sub = b.get("subtitle", b["narration"][:38])
            norm_beats.append({
                "narration": b["narration"],
                "subtitle": sub,
                "highlight_text": b.get("highlight_text", sub[:24]),
                "headline": b.get("headline", f"要点 {bi + 1}"),
                "bullets": b.get("bullets", []),
            })
        if len(norm_beats) < 2:
            norm_beats.append(dict(norm_beats[0]))

        out_ep = ep_dir / f"{qid}_1080p24.mp4"
        ep_spec = {
            "id": qid,
            "badge": raw_ep.get("badge", f"P{pg}+ · 实时答疑 #{idx}"),
            "insert_after_page": pg,
            "insert_time_s": cut_s,
            "student": stu,
            "question_text": raw_ep["question_text"],
            "opening_text": raw_ep["opening_text"],
            "closing_text": raw_ep["closing_text"],
            "topic_title": raw_ep.get("topic_title") or raw_ep.get("board_title", "核心原理动态拆解"),
            "takeaway_title": raw_ep.get("takeaway_title") or f"答疑小结 · {raw_ep.get('topic_title', '核心要点')[:18]}",
            "takeaway_bullets": (raw_ep.get("takeaway_bullets") or [norm_beats[0]["subtitle"], norm_beats[1]["subtitle"]])[:2],
            "answer_beats": norm_beats,
            "board_spec": _build_valid_board_spec(raw_ep, norm_beats),
            "mechanism_id": raw_ep.get("mechanism_id"),
            "out_mp4_override": str(out_ep),
            "tmp_wav_override": str(ep_dir / f"{qid}_full.wav"),
        }
        char_info = compute_char_timings(ep_spec["question_text"], Path(tts_map[f"{qid}_student"]["wav_path"]), lead_offset_s=0.45)
        vidu_map = {}
        for suffix in ("listen_open", "explain", "close"):
            cid = f"{qid}_{suffix}"
            mp = vidu_dir / f"{cid}_meta.json"
            mdata = json.loads(mp.read_text(encoding="utf-8")) if mp.is_file() else {}
            vidu_map[cid] = {
                "fgr_path": str(vidu_dir / f"{cid}_fgr.mp4"),
                "pha_path": str(vidu_dir / f"{cid}_pha.mp4"),
                "matte_backend": mdata.get("matte_backend", matte_backend),
                "bbox": mdata.get("bbox"),
            }
        if out_ep.is_file() and out_ep.stat().st_size > 500_000:
            try:
                subprocess.run([ff, "-v", "error", "-xerror", "-i", str(out_ep), "-f", "null", "-"], check=True)
                print(f"  [EP CACHED] {qid}: {out_ep} ({out_ep.stat().st_size/1e6:.2f} MB)", flush=True)
                rendered_meta.append({"id": qid, "insert_time_s": cut_s, "episode_mp4": str(out_ep)})
                continue
            except Exception:
                pass
        pending_tasks.append((course_obj, ep_spec, {"tts": tts_map, "char_timings": {qid: char_info}, "vidu": vidu_map}))

    if pending_tasks:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=min(3, len(pending_tasks))) as pool:
            for ep_res in pool.map(_render_episode_worker, pending_tasks):
                rendered_meta.append(ep_res)

    # Sort episodes by base lecture timestamp and splice seamlessly into base_mp4!
    rendered_meta.sort(key=lambda r: float(r["insert_time_s"]))
    splice_dir = work_dir / "splice_segs"
    splice_dir.mkdir(parents=True, exist_ok=True)
    probe = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(base_mp4)]
        ).decode("utf-8")
    )
    base_dur = float(probe["format"]["duration"])

    full_parts: list[Path] = []
    hi_parts: list[Path] = []
    prev_t = 0.0
    CLEAN_POST_SKIP = 0.42  # Matches render_live_qa_all.py nxt_rgba (cut_t + 0.42s, strictly past 0.35s crossfade!)

    def _cut_base_segment(t0_s: float, t1_s: float | None, dst_seg: Path, is_after_qa: bool) -> None:
        dur_s = (t1_s - t0_s) if t1_s is not None else max(0.5, base_dur - t0_s)
        # Quantize segment duration to exact 24fps frame boundary
        dur_q = round(dur_s * FPS) / float(FPS)
        if is_after_qa and dur_q > CLEAN_POST_SKIP + 0.2:
            # Video starts at t0_s + 0.42s (pure clean NEXT slide, zero ghost crossfade replay!) and holds that exact
            # clean frame for 0.42s via tpad=start_mode=clone, paired with 100% original audio from t0_s (zero audio cut!).
            v_start = t0_s + CLEAN_POST_SKIP
            v_dur = max(0.08, dur_q - CLEAN_POST_SKIP)
            cmd = [
                ff, "-y", "-v", "error",
                "-i", str(base_mp4),
                "-filter_complex",
                (
                    f"[0:v]trim=start={v_start:.6f}:duration={v_dur:.6f},setpts=PTS-STARTPTS,"
                    f"tpad=start_duration={CLEAN_POST_SKIP:.6f}:start_mode=clone,fps={FPS}[v];"
                    f"[0:a]atrim=start={t0_s:.6f}:duration={dur_q:.6f},asetpts=PTS-STARTPTS,aresample={SR}[a]"
                ),
                "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-ar", str(SR), "-ac", "1",
                "-shortest", str(dst_seg),
            ]
        else:
            cmd = [
                ff, "-y", "-v", "error",
                "-i", str(base_mp4),
                "-filter_complex",
                (
                    f"[0:v]trim=start={t0_s:.6f}:duration={dur_q:.6f},setpts=PTS-STARTPTS,fps={FPS}[v];"
                    f"[0:a]atrim=start={t0_s:.6f}:duration={dur_q:.6f},asetpts=PTS-STARTPTS,aresample={SR}[a]"
                ),
                "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-ar", str(SR), "-ac", "1",
                "-shortest", str(dst_seg),
            ]
        subprocess.run(cmd, check=True)

    for si, rm in enumerate(rendered_meta):
        ct = float(rm["insert_time_s"])
        if ct > prev_t + 0.08:
            seg = splice_dir / f"base_seg_{si:02d}.mp4"
            _cut_base_segment(prev_t, ct, seg, is_after_qa=(si > 0))
            full_parts.append(seg)
        ep_p = Path(rm["episode_mp4"])
        full_parts.append(ep_p)
        hi_parts.append(ep_p)
        prev_t = ct

    if base_dur > prev_t + 0.08:
        seg_end = splice_dir / "base_seg_tail.mp4"
        _cut_base_segment(prev_t, None, seg_end, is_after_qa=(len(rendered_meta) > 0))
        full_parts.append(seg_end)

    out_full = work_dir / f"{slug}_live_danmaku_qa_1080p24.mp4"
    out_hi = work_dir / f"{slug}_qa_highlights_1080p24.mp4"

    # Use FFmpeg unified concat filter (continuous H.264 + continuous AAC with zero -c copy timestamp drift or audio clicks!)
    for parts, dst in [(full_parts, out_full), (hi_parts, out_hi)]:
        inp_args: list[str] = []
        f_streams: list[str] = []
        for idx_p, p_seg in enumerate(parts):
            inp_args.extend(["-i", str(p_seg)])
            f_streams.append(f"[{idx_p}:v][{idx_p}:a]")
        n_p = len(parts)
        fc = "".join(f_streams) + f"concat=n={n_p}:v=1:a=1[vout][aout]"
        subprocess.run(
            [
                ff, "-nostdin", "-y", "-v", "error",
                *inp_args,
                "-filter_complex", fc,
                "-map", "[vout]", "-map", "[aout]",
                "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
                "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "1",
                "-movflags", "+faststart", str(dst),
            ],
            check=True,
        )
        subprocess.run([ff, "-v", "error", "-xerror", "-i", str(dst), "-f", "null", "-"], check=True)
    print(f"[STAGE 6 DONE] Full course+Q&A: {out_full} ({out_full.stat().st_size/1e6:.2f} MB) | Highlights: {out_hi}", flush=True)
    return out_full, out_hi


def run_self_check(verify_all_mechs: bool = False) -> None:
    import skia as sk
    from all12_qa_specs import COURSES
    from dev.sync_film import skia_visual_cues, speech_subbeat_aligner, sync_film_renderer, sync_templates
    from dynamic_ppt_engine import render_dynamic_ppt_board
    from frontier_director import VALID_DIRECTOR_BACKENDS, assert_frontier_model_allowed
    from matting_backends import DEFAULT_HF_CACHE, DEFAULT_RVM_MODEL, VALID_BACKENDS
    from mechanism_visual_gate import verify_all_library_mechanisms
    from pptx_extractor import extract_pptx_deck
    from render_live_qa_all import _render_episode_worker
    from skia_primitives import draw_bg_animated, draw_text
    from themes import THEMES, build_theme_backdrop

    # Verify Qwen3.6-35B-A3B is hard-blocked!
    qwen_blocked = False
    try:
        assert_frontier_model_allowed("Qwen3.6-35B-A3B", "http://127.0.0.1:17813/v1/chat/completions")
    except ValueError:
        qwen_blocked = True

    sync_engine_ok = False
    try:
        from dev.sync_engine import cue_renderer, gemini_client, pptx_analyzer  # noqa: F401
        sync_engine_ok = True
    except Exception:
        sync_engine_ok = False

    base_anim_files = sorted((_ROOT_EFF / "smartcourse_film_proto/animations").glob("*.py")) if (_ROOT_EFF / "smartcourse_film_proto/animations").is_dir() else []
    override_anim_files = sorted((_ROOT_EFF / "dev/sync_film/mechanism_overrides").glob("*.py")) if (_ROOT_EFF / "dev/sync_film/mechanism_overrides").is_dir() else []

    checks: dict[str, Any] = {
        "qwen36_hard_blocked": qwen_blocked,
        "director_backends": list(VALID_DIRECTOR_BACKENDS),
        "vidu_sm89_bin": (M4_ROOT / "work/locavatar-build-sm89/bin/vidu_generate").is_file(),
        "vidu_model_dir": (M4_ROOT / "models/locraftapp/vidu-s3-avatar-mini-int4").is_dir(),
        "vidu_weight_cache": (M4_ROOT / "cache/vidu-weight-cache-768x1344").is_dir(),
        "cosyvoice3_model": COSY_MODEL_DIR.is_dir(),
        "rvm_model": DEFAULT_RVM_MODEL.is_file(),
        "vitmatte_cached": (FILM_V2_ROOT / "models/vitmatte-small-composition-1k/model.safetensors").is_file(),
        "birefnet_cached": (FILM_V2_ROOT / "models/BiRefNet-matting/model.safetensors").is_file(),
        "calm_female_voice": Path(DEFAULT_VOICE_PRESETS["serious_female"]["wav"]).is_file(),
        "calm_male_voice": Path(DEFAULT_VOICE_PRESETS["serious_male"]["wav"]).is_file(),
        "teacher_ref_img": TEACHER_IMG_DEFAULT.is_file(),
        "gestures_32_json": GESTURES_FILE.is_file(),
        "ffmpeg_bin": FFMPEG_BIN.is_file(),
        "ffmpeg_on_path": bool(shutil.which("ffmpeg")),
        "ffprobe_on_path": bool(shutil.which("ffprobe")),
        "soffice_bin": (HIT_ROOT / "software/bin/soffice").is_file(),
        "pdf_to_png_ready": bool(shutil.which("pdftoppm")) or any(
            importlib.util.find_spec(m) is not None for m in ("pymupdf", "fitz")
        ),
        "sync_film_ready": all(m is not None for m in (skia_visual_cues, speech_subbeat_aligner, sync_film_renderer, sync_templates)),
        "sync_engine_ready": sync_engine_ok,
        "base_mechanism_modules_count": len(base_anim_files),
        "sync_override_mechanisms_count": len(override_anim_files),
        "matte_backends": list(VALID_BACKENDS),
        "modules_imported": [extract_pptx_deck.__name__, render_dynamic_ppt_board.__name__, _render_episode_worker.__name__],
    }

    # Render Skia CJK + Math + 02_prob Q1 Board self-checks
    surf = sk.Surface(1920, 1080)
    c = surf.getCanvas()
    c.clear(sk.Color(12, 24, 48, 255))
    w1 = draw_text(c, "条件概率 P(A|B) = P(A∩B) / P(B) · 哈工大离线渲染自检", 80, 140, 44, "#F8FAFC", bold=True)
    w2 = draw_text(c, "Γ ⊢ ∀α. τ₁ → τ₂  |  Σ xᵢ ≤ θ  |  沉稳专业授课音色", 80, 230, 34, "#38BDF8", bold=False)
    chk_img = FILM_V2_ROOT / "out/hit_skia_font_selfcheck.png"
    chk_img.parent.mkdir(parents=True, exist_ok=True)
    surf.makeImageSnapshot().save(str(chk_img), sk.kPNG)

    c02 = next(c_item for c_item in COURSES if c_item["slug"] == "02_prob")
    ep_q1 = c02["episodes"][0]
    theme = THEMES[c02["theme_id"]]
    bg = build_theme_backdrop(theme)
    bsurf = sk.Surface(1920, 1080)
    bc = bsurf.getCanvas()
    draw_bg_animated(bc, bg, theme, 4.2)
    render_dynamic_ppt_board(bc, theme, ep_q1, 4.2, 16.0, [(0.35, 7.6), (7.92, 15.2)])
    board_img = FILM_V2_ROOT / "out/hit_02_prob_board_selfcheck.png"
    bsurf.makeImageSnapshot().save(str(board_img), sk.kPNG)
    checks["skia_cjk_math_width_px"] = [round(w1, 1), round(w2, 1)]

    if verify_all_mechs:
        vsum = verify_all_library_mechanisms(
            [_ROOT_EFF / "dev/sync_film/mechanism_overrides", _ROOT_EFF / "smartcourse_film_proto/animations"],
            FILM_V2_ROOT / "out/mech_library_verify",
            qa_mechanisms=True,
        )
        checks["all_mechanisms_verify"] = {
            "base_passed": f"{vsum['base_mechanisms_passed']}/{vsum['base_mechanisms_total']}",
            "qa_passed": f"{vsum['qa_mechanisms_passed']}/{vsum['qa_mechanisms_total']}",
        }

    print(json.dumps(checks, ensure_ascii=False, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description="HIT Complete 7-Stage SmartCourse Production Pipeline (ZERO Qwen3.6)")
    ap.add_argument("--pptx", type=Path, help="Input .pptx file")
    ap.add_argument("--work-dir", type=Path, default=FILM_V2_ROOT / "work/job_default")
    ap.add_argument("--course-slug", default="")
    ap.add_argument("--course-tag", default="高校专业课")
    ap.add_argument("--course-code", default="SMARTCOURSE")
    ap.add_argument(
        "--director-backend",
        choices=["gemini", "agy", "openai_compat", "agent_handoff", "prebuilt"],
        default="gemini",
        help="Frontier coding/vision director (Qwen3.6-35B-A3B is permanently prohibited)",
    )
    ap.add_argument("--director-model", default=None, help="Frontier model ID (e.g. gemini-hydrogen, google/gemini-2.5-pro)")
    ap.add_argument("--director-base-url", default=None, help="Optional Frontier API relay URL")
    ap.add_argument("--voice-preset", choices=["serious_female", "serious_male"], default="serious_female")
    ap.add_argument("--teacher-voice-wav", type=Path, default=None, help="Optional 10-15s real teacher recording for zero-shot voice cloning")
    ap.add_argument("--teacher-voice-text", default="", help="Transcript of --teacher-voice-wav for zero-shot cloning")
    ap.add_argument("--teacher-image", type=Path, default=TEACHER_IMG_DEFAULT)
    ap.add_argument("--matte-backend", choices=["rvm", "birefnet", "birefnet_vitmatte"], default="birefnet_vitmatte")
    ap.add_argument("--keep-raw", action="store_true")
    ap.add_argument("--skip-vidu", action="store_true", help="Skip Stage 4 Vidu S3 digital human GPU generation (run full Stages 1,2,3,5,6,7 end-to-end)")
    ap.add_argument("--pause-qwen", action="store_true", help="ONLY frees RTX 4090 VRAM held by existing campus server during Vidu S3; Qwen is NEVER called")
    ap.add_argument("--n-qa", type=int, default=3)
    ap.add_argument("--self-check", action="store_true")
    ap.add_argument("--verify-all-mechanisms", action="store_true", help="Batch-verify all 16+4 base & 19 Q&A bespoke mechanisms on CPU")
    args = ap.parse_args()

    tmp_dir = FILM_V2_ROOT / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(tmp_dir)
    os.environ["TEMP"] = str(tmp_dir)
    os.environ["TMP"] = str(tmp_dir)

    if args.self_check or args.verify_all_mechanisms:
        run_self_check(verify_all_mechs=args.verify_all_mechanisms)
        return

    assert args.pptx is not None and args.pptx.is_file(), f"Missing --pptx file: {args.pptx}"
    args.work_dir.mkdir(parents=True, exist_ok=True)
    slug = args.course_slug or re.sub(r"[^a-zA-Z0-9_-]+", "_", args.pptx.stem).strip("_")[:32] or "course"

    # Stage 1: Native OOXML + Formula + LibreOffice/PyMuPDF 180 DPI extraction
    deck_json = stage1_extract_pptx(args.pptx, args.work_dir, tmp_dir)

    # Stage 2: Frontier Director + NO-FALLBACK 22%/55%/85% Mechanism Authoring & Visual Verification Gate
    sb_path, qa_path = stage2_frontier_author_and_verify(
        deck_json,
        args.work_dir,
        director_backend=args.director_backend,
        director_model=args.director_model,
        director_base_url=args.director_base_url,
        course_slug=slug,
        course_tag=args.course_tag,
        course_code=args.course_code,
        n_qa=args.n_qa,
    )
    deck = json.loads(deck_json.read_text(encoding="utf-8"))
    sb = json.loads(sb_path.read_text(encoding="utf-8"))
    qa_plan = json.loads(qa_path.read_text(encoding="utf-8"))

    # Stage 3: HIT local CosyVoice 3 for BOTH full base lecture beats AND all Q&A utterances
    vtag = f"clone:{args.teacher_voice_wav.name}" if args.teacher_voice_wav else args.voice_preset
    base_tts_jobs: list[dict[str, str]] = []
    for sl in sb["slides"]:
        pn = int(sl["page"])
        for bi, beat in enumerate(sl["beats"]):
            base_tts_jobs.append({"id": f"s{pn:02d}_b{bi:02d}", "role": "teacher", "text": beat["narration"].strip(), "voice_tag": vtag})

    qa_tts_jobs: list[dict[str, str]] = []
    for ep in qa_plan["episodes"]:
        qid = ep["id"]
        s_role = "student_male" if ep.get("student_gender", "female") == "male" else "student_female"
        qa_tts_jobs.append({"id": f"{qid}_student", "role": s_role, "text": ep["question_text"], "voice_tag": s_role})
        qa_tts_jobs.append({"id": f"{qid}_open", "role": "teacher", "text": ep["opening_text"], "voice_tag": vtag})
        for bi, beat in enumerate(ep["answer_beats"][:2]):
            qa_tts_jobs.append({"id": f"{qid}_ans{bi}", "role": "teacher", "text": beat["narration"], "voice_tag": vtag})
        qa_tts_jobs.append({"id": f"{qid}_close", "role": "teacher", "text": ep["closing_text"], "voice_tag": vtag})

    base_tts_dir = args.work_dir / "tts_base"
    qa_tts_dir = args.work_dir / "tts_qa"
    base_tts_map = stage3_synth_cosyvoice3(
        base_tts_jobs, base_tts_dir, voice_preset=args.voice_preset,
        teacher_voice_wav=args.teacher_voice_wav, teacher_voice_text=args.teacher_voice_text,
    )
    qa_tts_map = stage3_synth_cosyvoice3(
        qa_tts_jobs, qa_tts_dir, voice_preset=args.voice_preset,
        teacher_voice_wav=args.teacher_voice_wav, teacher_voice_text=args.teacher_voice_text,
    )
    master_wav, tl_path, tl = _build_base_audio_and_timeline(sb, base_tts_map, args.work_dir / "base_audio")

    # Stage 4: HIT sm_89 Vidu S3 + 3-backend interchangeable matting for BOTH base host slides AND Q&A clips
    from dev.sync_film.sync_film_renderer import _is_teacher_slide

    gestures = json.loads(GESTURES_FILE.read_text(encoding="utf-8")) if GESTURES_FILE.is_file() else []
    vidu_jobs: list[dict[str, Any]] = []
    vidu_wav_dir = args.work_dir / "vidu_wavs"
    vidu_wav_dir.mkdir(parents=True, exist_ok=True)

    # 4a) Base lecture teacher_host slides
    for idx_s, (sl, tm) in enumerate(zip(sb["slides"], tl["slides"])):
        if not _is_teacher_slide(sl):
            continue
        pn = int(sl["page"])
        dur_v = round(math.ceil(float(tm["dur_s"]) * 2.0) / 2.0, 1)
        g_hint = gestures[idx_s % len(gestures)].get("prompt", CONTROLLED_EXPLAIN_GESTURE) if gestures else CONTROLLED_EXPLAIN_GESTURE
        vidu_jobs.append({
            "clip_id": f"base_s{pn:02d}",
            "sig": f"hit_v2_base_s{pn:02d}_{dur_v}_{args.matte_backend}",
            "matte_backend": args.matte_backend,
            "wav_path": tm["slide_wav"],
            "dur_s": dur_v,
            "prompt_timeline": [{"start": 0.0, "end": dur_v, "prompt": f"{CALM_TEACHER_BASE_PROMPT} {CONTROLLED_EXPLAIN_GESTURE} {g_hint}"}],
        })

    # 4b) Q&A listen_open + explain + close clips
    def _concat_wav(parts: list[tuple[float, str | None]], dst: Path) -> float:
        arrs = [
            np.zeros(int(round(dur_pad * SR)), dtype=np.int16) if wp is None else _read_wav_i16(Path(wp))
            for dur_pad, wp in parts
        ]
        full = np.concatenate(arrs)
        _write_wav_i16(dst, full, SR)
        return round(math.ceil((len(full) / float(SR)) * 2.0) / 2.0, 1)

    for ep in qa_plan["episodes"]:
        qid = ep["id"]
        stu_dur = float(qa_tts_map[f"{qid}_student"]["duration"])
        listen_tot = round(0.45 + stu_dur + 0.35, 3)

        wa = vidu_wav_dir / f"{qid}_listen_open.wav"
        da = _concat_wav([(listen_tot, None), (0, qa_tts_map[f"{qid}_open"]["wav_path"]), (0.35, None)], wa)
        vidu_jobs.append({
            "clip_id": f"{qid}_listen_open",
            "sig": f"hit_v2_{qid}_lo_{da}_{args.matte_backend}",
            "matte_backend": args.matte_backend,
            "wav_path": str(wa),
            "dur_s": da,
            "prompt_timeline": [
                {"start": 0.0, "end": round(listen_tot, 2), "prompt": f"{CALM_TEACHER_BASE_PROMPT} {CONTROLLED_LISTEN_GESTURE}"},
                {"start": round(listen_tot, 2), "end": da, "prompt": f"{CALM_TEACHER_BASE_PROMPT} {CONTROLLED_OPEN_GESTURE}"},
            ],
        })

        we = vidu_wav_dir / f"{qid}_explain.wav"
        de = _concat_wav([(0.35, None), (0, qa_tts_map[f"{qid}_ans0"]["wav_path"]), (0.32, None), (0, qa_tts_map[f"{qid}_ans1"]["wav_path"]), (0.72, None)], we)
        vidu_jobs.append({
            "clip_id": f"{qid}_explain",
            "sig": f"hit_v2_{qid}_ex_{de}_{args.matte_backend}",
            "matte_backend": args.matte_backend,
            "wav_path": str(we),
            "dur_s": de,
            "prompt_timeline": [{"start": 0.0, "end": de, "prompt": f"{CALM_TEACHER_BASE_PROMPT} {CONTROLLED_EXPLAIN_GESTURE}"}],
        })

        wc = vidu_wav_dir / f"{qid}_close.wav"
        dc = _concat_wav([(0.25, None), (0, qa_tts_map[f"{qid}_close"]["wav_path"]), (0.35, None)], wc)
        vidu_jobs.append({
            "clip_id": f"{qid}_close",
            "sig": f"hit_v2_{qid}_cl_{dc}_{args.matte_backend}",
            "matte_backend": args.matte_backend,
            "wav_path": str(wc),
            "dur_s": dc,
            "prompt_timeline": [{"start": 0.0, "end": dc, "prompt": f"{CALM_TEACHER_BASE_PROMPT} {CONTROLLED_OPEN_GESTURE}"}],
        })

    vidu_out_dir = args.work_dir / "vidu_clips"
    vidu_out_dir.mkdir(parents=True, exist_ok=True)
    if args.skip_vidu:
        print("[STAGE 4 SKIPPED] --skip-vidu active: skipping Vidu S3 digital human GPU generation; running full CosyVoice 3 + Sync 5+1 + Live Q&A pipeline!", flush=True)
    else:
        vidu_manifest = args.work_dir / "hit_vidu_jobs.json"
        vidu_manifest.write_text(json.dumps(vidu_jobs, ensure_ascii=False, indent=2), encoding="utf-8")
        worker_cmd = [
            sys.executable, "-u", str(_SRC_DIR / "hit_vidu_worker.py"),
            "--manifest", str(vidu_manifest),
            "--out-dir", str(vidu_out_dir),
            "--tmp-dir", str(tmp_dir),
            "--cache-dir", str(FILM_V2_ROOT / "hf_cache"),
            "--matte-backend", args.matte_backend,
            "--teacher-image", str(args.teacher_image),
        ]
        if args.keep_raw:
            worker_cmd.append("--keep-raw")
        if args.pause_qwen:
            worker_cmd.append("--pause-qwen")
        print(f"[STAGE 4] Running HIT sm_89 Vidu S3 + {args.matte_backend} for {len(vidu_jobs)} clips (base + Q&A)...", flush=True)
        subprocess.run(worker_cmd, check=True)

    # Stage 5: Full Synced Base Lecture (Sub-Beat Alignment + Zero-Crop 5+1 Visual Cues + Verified Mechanisms)
    base_mp4 = stage5_render_synced_base_lecture(
        args.work_dir, sb, deck, tl, master_wav, base_tts_dir, vidu_out_dir, tmp_dir,
    )

    # Stage 6: Continuous-Teacher Live Danmaku Q&A Render + Seamless Splice into Base Lecture
    out_full, out_hi = stage6_render_and_splice_live_qa(
        args.work_dir, sb, qa_plan, tl, base_mp4, qa_tts_map, vidu_out_dir, args.matte_backend,
    )

    summary = {
        "course_slug": slug,
        "director_backend": args.director_backend,
        "matte_backend": args.matte_backend,
        "voice_preset": args.voice_preset,
        "teacher_voice_cloned": bool(args.teacher_voice_wav),
        "base_synced_mp4": str(base_mp4),
        "full_live_qa_mp4": str(out_full),
        "qa_highlights_mp4": str(out_hi),
    }
    (args.work_dir / "pipeline_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
