#!/usr/bin/env python3
"""1080p24 Skia Film Renderer with strict NO-FALLBACK custom mechanism verification gate."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
import skia as sk

from skia_primitives import (
    TEMPLATE_DISPATCH,
    active_beat_index,
    box,
    clamp,
    draw_bg_animated,
    draw_chrome,
    draw_curved_3d_screen,
    draw_subtitle_pill,
    grad_paint,
    intro,
    render_intro_bumper,
    render_outro_bumper,
)
from teacher_compositor import TeacherStudioPlayer
from themes import H, THEMES, W, build_theme_backdrop
from tts_bridge import synthesize_tts_remote
from vidu_bridge import generate_vidu_clips_remote

FPS = 24
SR = 48000
INTRO_DUR = 3.2
OUTRO_DUR = 3.5


class MechanismAnimationError(RuntimeError):
    """Raised when a custom_mechanism animation fails import, render, or motion checks.

    By design, the engine NEVER degrades a mechanism slide back to a static image card;
    callers must regenerate or repair the mechanism module and re-verify.
    """


def _load_mechanism_fn(module_path: Path):
    if not module_path.is_file():
        raise MechanismAnimationError(f"Missing custom mechanism module: {module_path}")
    spec = importlib.util.spec_from_file_location(module_path.stem, str(module_path))
    if spec is None or spec.loader is None:
        raise MechanismAnimationError(f"Failed to load spec for: {module_path}")
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as exc:
        raise MechanismAnimationError(f"Syntax/import failure in {module_path}: {exc}") from exc
    fn = getattr(mod, "render_mechanism", None)
    if not callable(fn):
        raise MechanismAnimationError(f"{module_path} must define callable render_mechanism(...)")
    return fn


def _read_wav_mono_i16(wav_path: Path) -> np.ndarray:
    with wave.open(str(wav_path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if sw != 2:
        raise ValueError(f"Expected 16-bit PCM WAV, got {sw*8}-bit: {wav_path}")
    arr = np.frombuffer(raw, dtype=np.int16)
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1).astype(np.int16)
    if sr != SR:
        # Simple linear resample if ever needed
        n_out = int(round(len(arr) * SR / sr))
        idx = np.linspace(0, len(arr) - 1, n_out)
        arr = np.interp(idx, np.arange(len(arr)), arr.astype(np.float32)).astype(np.int16)
    return arr


def _build_stitched_audio_and_timings(
    storyboard: dict[str, Any],
    audio_dir: Path,
    out_wav: Path,
    gpu_id: str = "7",
) -> list[dict[str, Any]]:
    """Synthesize all narration beats on remote CosyVoice3 and build aligned slide timing table."""
    jobs: list[dict[str, str]] = []
    for sl in storyboard["slides"]:
        pn = int(sl["page"])
        for bi, beat in enumerate(sl["beats"]):
            jobs.append({"id": f"s{pn:02d}_b{bi:02d}", "text": beat["narration"].strip()})

    tts_map = synthesize_tts_remote(storyboard["course_slug"], jobs, audio_dir, gpu_id=gpu_id)

    pcm_parts: list[np.ndarray] = []
    cur_sample = 0
    slide_timings: list[dict[str, Any]] = []

    lead_in = np.zeros(int(0.30 * SR), dtype=np.int16)
    beat_gap = np.zeros(int(0.28 * SR), dtype=np.int16)
    slide_tail = np.zeros(int(0.45 * SR), dtype=np.int16)

    for sl in storyboard["slides"]:
        pn = int(sl["page"])
        slide_start_s = cur_sample / SR
        pcm_parts.append(lead_in)
        cur_sample += len(lead_in)

        beat_times: list[tuple[float, float]] = []
        beat_texts: list[str] = []
        for bi, beat in enumerate(sl["beats"]):
            bid = f"s{pn:02d}_b{bi:02d}"
            wav_arr = _read_wav_mono_i16(Path(tts_map[bid]["wav_path"]))
            b_start = (cur_sample / SR) - slide_start_s
            pcm_parts.append(wav_arr)
            cur_sample += len(wav_arr)
            b_end = (cur_sample / SR) - slide_start_s
            beat_times.append((round(b_start, 3), round(b_end, 3)))
            beat_texts.append(beat.get("subtitle") or beat["narration"].strip())
            if bi < len(sl["beats"]) - 1:
                pcm_parts.append(beat_gap)
                cur_sample += len(beat_gap)

        pcm_parts.append(slide_tail)
        cur_sample += len(slide_tail)
        slide_end_s = cur_sample / SR
        slide_timings.append(
            {
                "page": pn,
                "start_s": round(slide_start_s, 4),
                "end_s": round(slide_end_s, 4),
                "dur_s": round(slide_end_s - slide_start_s, 4),
                "beat_times": beat_times,
                "beat_texts": beat_texts,
            }
        )

    full_pcm = np.concatenate(pcm_parts) if pcm_parts else np.zeros(SR, dtype=np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setparams((1, 2, SR, 0, "NONE", ""))
        wf.writeframes(full_pcm.tobytes())
    return slide_timings


def _synth_intro_chime(dur_s: float = INTRO_DUR, sr: int = SR) -> np.ndarray:
    """Warm, unobtrusive academic studio major-9th chord chime for the opening bumper."""
    n = int(round(dur_s * sr))
    t = np.arange(n, dtype=np.float64) / sr
    sig = np.zeros(n, dtype=np.float64)
    # Soft staggered bell-like notes: C4, G4, D5, E5, B5
    notes = [(261.63, 0.08, 0.28), (392.00, 0.22, 0.24), (587.33, 0.36, 0.20), (659.25, 0.52, 0.18), (987.77, 0.72, 0.10)]
    for freq, onset, amp in notes:
        dt = np.maximum(0.0, t - onset)
        active = (t >= onset).astype(np.float64)
        env = active * (1.0 - np.exp(-dt * 28.0)) * np.exp(-dt * 1.15)
        sig += amp * env * (0.78 * np.sin(2.0 * np.pi * freq * dt) + 0.22 * np.sin(4.0 * np.pi * freq * dt))
    # Gentle low warmth pad + smooth tail fade
    pad_env = np.minimum(1.0, t / 0.45) * np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.65))
    sig += 0.14 * pad_env * np.sin(2.0 * np.pi * 130.81 * t)
    sig *= np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.40))
    peak = max(float(np.max(np.abs(sig))), 1e-6)
    sig = sig / peak * 0.26  # ~ -12 dBFS pleasant studio intro level
    return np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)


def _synth_outro_pad(dur_s: float = OUTRO_DUR, sr: int = SR) -> np.ndarray:
    """Gentle resolving studio chord pad for the closing bumper."""
    n = int(round(dur_s * sr))
    t = np.arange(n, dtype=np.float64) / sr
    sig = np.zeros(n, dtype=np.float64)
    notes = [(261.63, 0.10, 0.26), (329.63, 0.22, 0.22), (392.00, 0.36, 0.22), (523.25, 0.55, 0.18)]
    for freq, onset, amp in notes:
        dt = np.maximum(0.0, t - onset)
        active = (t >= onset).astype(np.float64)
        env = active * (1.0 - np.exp(-dt * 18.0)) * np.exp(-dt * 0.92)
        sig += amp * env * np.sin(2.0 * np.pi * freq * dt)
    fade = np.minimum(1.0, t / 0.35) * np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.85))
    sig *= fade
    peak = max(float(np.max(np.abs(sig))), 1e-6)
    sig = sig / peak * 0.22
    return np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)


def _write_wav_mono_i16(wav_path: Path, pcm: np.ndarray, sr: int = SR) -> None:
    with wave.open(str(wav_path), "wb") as wf:
        wf.setparams((1, 2, sr, 0, "NONE", ""))
        wf.writeframes(pcm.tobytes())


def _is_teacher_slide(slide_spec: dict[str, Any]) -> bool:
    if "teacher_host" in slide_spec:
        return bool(slide_spec["teacher_host"])
    return slide_spec.get("template") == "hero_cover"


def _render_single_slide_frame(
    canvas: sk.Canvas,
    bg_img: sk.Image,
    theme,
    course_tag: str,
    course_code: str,
    slide_spec: dict[str, Any],
    slide_idx: int,
    total_slides: int,
    t: float,
    gt: float,
    dur: float,
    beat_times: list[tuple[float, float]],
    beat_texts: list[str],
    assets: dict[str, str],
    mech_cache: dict[str, Any],
    teacher_player: TeacherStudioPlayer | None = None,
    off_content_surf: sk.Surface | None = None,
) -> None:
    tpl = slide_spec["template"]
    use_teacher = bool(teacher_player and teacher_player.available and _is_teacher_slide(slide_spec))

    draw_bg_animated(canvas, bg_img, theme, gt)
    draw_chrome(
        canvas,
        theme,
        course_tag=course_tag,
        section_label=slide_spec.get("section", slide_spec.get("headline", "")[:14]),
        course_code=course_code,
        slide_idx=slide_idx,
        total_slides=total_slides,
        t=t,
        seg_dur=dur,
        teacher_on_screen=use_teacher,
    )

    if tpl == "custom_mechanism":
        mpath = Path(slide_spec["mechanism_module"])
        if str(mpath) not in mech_cache:
            mech_cache[str(mpath)] = _load_mechanism_fn(mpath)
        fn = mech_cache[str(mpath)]
        try:
            fn(canvas, theme, slide_spec, t, dur, beat_times, assets)
        except Exception as exc:
            raise MechanismAnimationError(
                f"Runtime error rendering custom mechanism {mpath} at slide {slide_idx} t={t:.2f}s: {exc}"
            ) from exc
    elif use_teacher and tpl != "hero_cover":
        # Render any content template onto an off-screen studio glass canvas and warp into 3D tilted curved screen!
        rfn = TEMPLATE_DISPATCH.get(tpl)
        if rfn is None:
            raise ValueError(f"Unknown template: {tpl}")
        csurf = off_content_surf or sk.Surface(W, H)
        cc = csurf.getCanvas()
        cc.clear(sk.Color(0, 0, 0, 0))
        box(cc, 48, 134, W - 96, 804, 0, grad_paint(48, 134, W * 0.5, 938, [theme.dark_card, theme.dark_glass], 0.94))
        rfn(cc, theme, slide_spec, t, dur, beat_times, assets)
        full_rgba = csurf.makeImageSnapshot().toarray(colorType=sk.ColorType.kRGBA_8888_ColorType)
        # Crop active slide body (x=48..1872, y=134..938 -> 1824x804) into 3D tilted curved big screen!
        crop_rgba = np.ascontiguousarray(full_rgba[134:938, 48 : W - 48, :])
        a_sc = intro(t, 0.0, 0.55)
        draw_curved_3d_screen(canvas, crop_rgba, theme, dst_x=76.0 - 30.0 * (1.0 - a_sc), dst_y=158.0, out_w=1152, out_h=754, a=a_sc)
    else:
        rfn = TEMPLATE_DISPATCH.get(tpl)
        if rfn is None:
            raise ValueError(f"Unknown template: {tpl}")
        rfn(canvas, theme, slide_spec, t, dur, beat_times, assets)

    # Composite matted digital-human studio teacher smoothly on the right side (1:1 lip/gesture synced to t!)
    if use_teacher and teacher_player is not None:
        t_in = intro(t, 0.0, 0.45)
        t_out = clamp((dur - t) / 0.35) if dur > 0.5 else 1.0
        pres = min(t_in, t_out)
        teacher_player.draw(
            canvas,
            theme,
            gt,
            presence=pres,
            slide_dx=34.0 * (1.0 - t_in),
            page=int(slide_spec["page"]),
            t_loc=t,
        )

    bi = active_beat_index(beat_times, t)
    if 0 <= bi < len(beat_texts):
        s0, e0 = beat_times[bi]
        sub_a = clamp((t - s0 + 0.15) / 0.25) * clamp((e0 - t + 0.25) / 0.25)
        b_prog = clamp((t - s0) / max(0.1, e0 - s0))
        draw_subtitle_pill(canvas, theme, beat_texts[bi], a=sub_a, teacher_on_screen=use_teacher, beat_prog=b_prog)


def _surface_to_rgb(surf: sk.Surface) -> np.ndarray:
    img = surf.makeImageSnapshot()
    arr = img.toarray(colorType=sk.ColorType.kRGBA_8888_ColorType)
    return np.ascontiguousarray(arr[:, :, :3])


def _save_png(surf: sk.Surface, path: Path) -> np.ndarray:
    img = surf.makeImageSnapshot()
    data = img.encodeToData()
    path.write_bytes(bytes(data))
    arr = img.toarray(colorType=sk.ColorType.kRGBA_8888_ColorType)
    return arr[:, :, :3]


def verify_and_render_film(
    storyboard_path: Path,
    extracted_deck_path: Path,
    out_dir: Path,
    tmp_dir: Path,
    gpu_id: str = "7",
    verify_only: bool = False,
    use_vidu: bool = False,
    vidu_gpus: list[str] | None = None,
    enable_bumpers: bool | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    verify_dir = out_dir / "verify_frames"
    verify_dir.mkdir(parents=True, exist_ok=True)
    audio_dir = out_dir / "audio"

    storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
    deck = json.loads(extracted_deck_path.read_text(encoding="utf-8"))
    deck_by_page = {int(s["visible_page"]): s for s in deck["slides"]}

    theme = THEMES[storyboard["theme_id"]]
    bg_img = build_theme_backdrop(theme)
    course_tag = storyboard["course_tag"]
    course_code = storyboard["course_code"]
    slides = storyboard["slides"]
    total_slides = len(slides)
    with_bumpers = use_vidu if enable_bumpers is None else bool(enable_bumpers)
    intro_dur = INTRO_DUR if with_bumpers else 0.0
    outro_dur = OUTRO_DUR if with_bumpers else 0.0
    host_count = sum(1 for sl in slides if _is_teacher_slide(sl))
    mech_count = sum(1 for sl in slides if sl.get("template") == "custom_mechanism")
    cover_headline = slides[0].get("headline", course_tag) if slides else course_tag
    cover_subhead = slides[0].get("subhead", theme.name_zh) if slides else theme.name_zh

    # Map per-slide assets
    assets_by_page: dict[int, dict[str, str]] = {}
    for sl in slides:
        pn = int(sl["page"])
        d_sl = deck_by_page.get(pn, {})
        amap: dict[str, str] = {}
        if d_sl.get("slide_png"):
            amap["slide_png"] = d_sl["slide_png"]
        for im in d_sl.get("embedded_images", []):
            amap[im["asset_key"]] = im["path"]
        assets_by_page[pn] = amap

    # 1. Synthesize real CosyVoice3 audio & exact slide timings (master_audio.wav stays strictly slide-aligned!)
    master_wav = out_dir / "master_audio.wav"
    slide_timings = _build_stitched_audio_and_timings(storyboard, audio_dir, master_wav, gpu_id=gpu_id)

    # 1b. Optional real Vidu S3 lip-synced & gesture-synced avatar clips per teacher_host slide
    vidu_clip_map: dict[int, dict[str, Any]] = {}
    if use_vidu:
        vidu_dir = out_dir / "vidu_clips"
        vidu_clip_map = generate_vidu_clips_remote(
            storyboard["course_slug"],
            storyboard,
            slide_timings,
            master_wav,
            vidu_dir,
            gpu_ids=vidu_gpus or ["2", "3", "4", "5", "6", "7"],
        )

    # 1c. Build final audio track (intro chime + slides narration + outro resolve pad) when bumpers are enabled
    render_wav = master_wav
    if with_bumpers:
        slide_pcm = _read_wav_mono_i16(master_wav)
        intro_pcm = _synth_intro_chime(intro_dur, SR)
        outro_pcm = _synth_outro_pad(outro_dur, SR)
        render_wav = out_dir / "master_audio_with_bumpers.wav"
        _write_wav_mono_i16(render_wav, np.concatenate([intro_pcm, slide_pcm, outro_pcm]), SR)

    # 2. Pre-flight verification pass on EVERY slide + strict motion check on custom_mechanism slides (NO FALLBACK!)
    surf = sk.Surface(W, H)
    off_content_surf = sk.Surface(W, H)
    teacher_player = TeacherStudioPlayer(vidu_clip_map=vidu_clip_map if use_vidu else None, fps=float(FPS))
    mech_cache: dict[str, Any] = {}
    verify_report: list[dict[str, Any]] = []

    if with_bumpers:
        render_intro_bumper(
            surf.getCanvas(), bg_img, theme, course_tag, course_code,
            cover_headline, cover_subhead, total_slides, t=1.65, dur=intro_dur,
        )
        intro_png = verify_dir / "00_intro_1.6s.png"
        _save_png(surf, intro_png)
        render_outro_bumper(
            surf.getCanvas(), bg_img, theme, course_tag, course_code,
            cover_headline, total_slides, host_count, mech_count, t=1.65, dur=outro_dur,
        )
        outro_png = verify_dir / "99_outro_1.6s.png"
        _save_png(surf, outro_png)

    vidu_host_seen = 0
    for idx, (sl, tm) in enumerate(zip(slides, slide_timings), 1):
        pn = int(sl["page"])
        dur = tm["dur_s"]
        bt = tm["beat_times"]
        btxt = tm["beat_texts"]
        amap = assets_by_page[pn]

        if sl["template"] == "custom_mechanism":
            # Render 3 distinct temporal samples & verify genuine animation motion
            sample_fracs = [0.22, 0.55, 0.85]
            rgbs = []
            saved = []
            for frac in sample_fracs:
                t_loc = dur * frac
                _render_single_slide_frame(
                    surf.getCanvas(), bg_img, theme, course_tag, course_code,
                    sl, idx, total_slides, t_loc, intro_dur + tm["start_s"] + t_loc, dur, bt, btxt, amap, mech_cache,
                    teacher_player=teacher_player, off_content_surf=off_content_surf,
                )
                fp = verify_dir / f"s{pn:02d}_mech_{int(frac*100)}pct.png"
                rgbs.append(_save_png(surf, fp))
                saved.append(str(fp))
            diff12 = float(np.abs(rgbs[1].astype(np.float32) - rgbs[0].astype(np.float32)).mean())
            diff23 = float(np.abs(rgbs[2].astype(np.float32) - rgbs[1].astype(np.float32)).mean())
            max_diff = max(diff12, diff23)
            if max_diff < 0.8:
                raise MechanismAnimationError(
                    f"Custom mechanism slide {pn} ({sl['mechanism_module']}) failed motion check: "
                    f"mean pixel diff={max_diff:.3f} < 0.8. Must redesign/redo animation (no fallback)."
                )
            verify_report.append(
                {
                    "page": pn,
                    "template": "custom_mechanism",
                    "mechanism_module": sl["mechanism_module"],
                    "motion_diff_12": round(diff12, 3),
                    "motion_diff_23": round(diff23, 3),
                    "frames": saved,
                }
            )
        else:
            is_vidu_host = bool(use_vidu and _is_teacher_slide(sl) and pn in vidu_clip_map)
            saved = []
            if is_vidu_host and (vidu_host_seen < 3 or idx == total_slides):
                vidu_host_seen += 1
                for frac in (0.20, 0.55, 0.85):
                    t_loc = min(dur - 0.15, max(0.35, dur * frac))
                    _render_single_slide_frame(
                        surf.getCanvas(), bg_img, theme, course_tag, course_code,
                        sl, idx, total_slides, t_loc, intro_dur + tm["start_s"] + t_loc, dur, bt, btxt, amap, mech_cache,
                        teacher_player=teacher_player, off_content_surf=off_content_surf,
                    )
                    fp = verify_dir / f"s{pn:02d}_vidu_{int(frac*100)}pct.png"
                    _save_png(surf, fp)
                    saved.append(str(fp))
            else:
                sample_beats = [0, len(bt) - 1] if len(bt) > 1 else [0]
                for bi in sorted(set(sample_beats)):
                    s0, e0 = bt[bi]
                    t_loc = min(dur - 0.1, s0 + (e0 - s0) * 0.65)
                    _render_single_slide_frame(
                        surf.getCanvas(), bg_img, theme, course_tag, course_code,
                        sl, idx, total_slides, t_loc, intro_dur + tm["start_s"] + t_loc, dur, bt, btxt, amap, mech_cache,
                        teacher_player=teacher_player, off_content_surf=off_content_surf,
                    )
                    fp = verify_dir / f"s{pn:02d}_b{bi:02d}_{t_loc:.1f}s.png"
                    _save_png(surf, fp)
                    saved.append(str(fp))
            entry: dict[str, Any] = {"page": pn, "template": sl["template"], "teacher_host": _is_teacher_slide(sl), "frames": saved}
            if is_vidu_host:
                entry["vidu_motion_mean"] = vidu_clip_map[pn].get("motion_mean")
                entry["vidu_frames"] = vidu_clip_map[pn].get("frames")
            verify_report.append(entry)

    slides_total_dur = slide_timings[-1]["end_s"] if slide_timings else 0.0
    total_dur = intro_dur + slides_total_dur + outro_dur

    (out_dir / "render_timeline.json").write_text(
        json.dumps(
            {
                "course_slug": storyboard["course_slug"],
                "theme_id": theme.id,
                "theme_name": theme.name_zh,
                "use_vidu": use_vidu,
                "with_bumpers": with_bumpers,
                "intro_dur_s": intro_dur,
                "outro_dur_s": outro_dur,
                "slides_dur_s": round(slides_total_dur, 4),
                "total_dur_s": round(total_dur, 4),
                "host_slides": host_count,
                "slides": slide_timings,
                "verify_report": verify_report,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    if verify_only:
        return {"status": "VERIFIED_FRAMES_ONLY", "use_vidu": use_vidu, "with_bumpers": with_bumpers, "verify_report": verify_report}

    # 3. Full 1080p24 Render piped directly into FFmpeg (with intro/outro bumpers + smooth crossfades!)
    suffix = "vidu_1080p24" if use_vidu else "1080p24"
    out_mp4 = out_dir / f"{storyboard['course_slug']}_{suffix}.mp4"
    total_frames = int(round(total_dur * FPS))

    env = os.environ.copy()
    env["TMPDIR"] = str(tmp_dir)
    env["TEMP"] = str(tmp_dir)
    env["TMP"] = str(tmp_dir)

    cmd = [
        "ffmpeg",
        "-y",
        "-v", "error",
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}",
        "-r", str(FPS),
        "-i", "-",
        "-i", str(render_wav),
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, env=env)
    surf_prev = sk.Surface(W, H)
    xfade_s = 0.35

    t0 = time.time()
    s_cursor = 0
    for fidx in range(total_frames):
        gt = fidx / FPS
        if with_bumpers and gt < intro_dur:
            render_intro_bumper(
                surf.getCanvas(), bg_img, theme, course_tag, course_code,
                cover_headline, cover_subhead, total_slides, t=gt, dur=intro_dur,
            )
            rgb = _surface_to_rgb(surf)
        elif with_bumpers and gt >= intro_dur + slides_total_dur:
            ot = gt - (intro_dur + slides_total_dur)
            render_outro_bumper(
                surf.getCanvas(), bg_img, theme, course_tag, course_code,
                cover_headline, total_slides, host_count, mech_count, t=ot, dur=outro_dur,
            )
            rgb = _surface_to_rgb(surf)
            if ot < xfade_s and slides:
                lsl = slides[-1]
                ltm = slide_timings[-1]
                lpn = int(lsl["page"])
                _render_single_slide_frame(
                    surf_prev.getCanvas(), bg_img, theme, course_tag, course_code,
                    lsl, total_slides, total_slides, ltm["dur_s"], gt, ltm["dur_s"],
                    ltm["beat_times"], ltm["beat_texts"], assets_by_page[lpn], mech_cache,
                    teacher_player=teacher_player, off_content_surf=off_content_surf,
                )
                prev_rgb = _surface_to_rgb(surf_prev)
                alpha = clamp(ot / xfade_s)
                rgb = (prev_rgb.astype(np.float32) * (1.0 - alpha) + rgb.astype(np.float32) * alpha).astype(np.uint8)
        else:
            st_global = max(0.0, gt - intro_dur)
            while s_cursor < total_slides - 1 and st_global >= slide_timings[s_cursor]["end_s"]:
                s_cursor += 1
            sl = slides[s_cursor]
            tm = slide_timings[s_cursor]
            pn = int(sl["page"])
            t_loc = max(0.0, st_global - tm["start_s"])

            _render_single_slide_frame(
                surf.getCanvas(), bg_img, theme, course_tag, course_code,
                sl, s_cursor + 1, total_slides, t_loc, gt, tm["dur_s"],
                tm["beat_times"], tm["beat_texts"], assets_by_page[pn], mech_cache,
                teacher_player=teacher_player, off_content_surf=off_content_surf,
            )
            rgb = _surface_to_rgb(surf)

            # Smooth crossfade with Intro bumper on Slide 1 entry
            if with_bumpers and s_cursor == 0 and t_loc < xfade_s:
                render_intro_bumper(
                    surf_prev.getCanvas(), bg_img, theme, course_tag, course_code,
                    cover_headline, cover_subhead, total_slides, t=intro_dur, dur=intro_dur,
                )
                prev_rgb = _surface_to_rgb(surf_prev)
                alpha = clamp(t_loc / xfade_s)
                rgb = (prev_rgb.astype(np.float32) * (1.0 - alpha) + rgb.astype(np.float32) * alpha).astype(np.uint8)
            # Smooth crossfade with previous slide during first xfade_s seconds
            elif s_cursor > 0 and t_loc < xfade_s:
                psl = slides[s_cursor - 1]
                ptm = slide_timings[s_cursor - 1]
                ppn = int(psl["page"])
                _render_single_slide_frame(
                    surf_prev.getCanvas(), bg_img, theme, course_tag, course_code,
                    psl, s_cursor, total_slides, ptm["dur_s"], gt, ptm["dur_s"],
                    ptm["beat_times"], ptm["beat_texts"], assets_by_page[ppn], mech_cache,
                    teacher_player=teacher_player, off_content_surf=off_content_surf,
                )
                prev_rgb = _surface_to_rgb(surf_prev)
                alpha = clamp(t_loc / xfade_s)
                rgb = (prev_rgb.astype(np.float32) * (1.0 - alpha) + rgb.astype(np.float32) * alpha).astype(np.uint8)

        assert proc.stdin is not None
        proc.stdin.write(rgb.tobytes())

        if fidx % 240 == 0 or fidx == total_frames - 1:
            el = time.time() - t0
            fps_now = (fidx + 1) / max(el, 1e-3)
            print(f"[RENDER:{storyboard['course_slug']}] frame {fidx+1}/{total_frames} ({(fidx+1)/total_frames*100:.1f}%) | {fps_now:.1f} fps | {el:.1f}s", flush=True)

    assert proc.stdin is not None
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed with exit code {rc}")

    elapsed = time.time() - t0
    print(f"[DONE:{storyboard['course_slug']}] {out_mp4} ({out_mp4.stat().st_size / 1048576:.2f} MB) in {elapsed:.1f}s", flush=True)
    return {
        "status": "RENDERED",
        "mp4_path": str(out_mp4),
        "size_mb": round(out_mp4.stat().st_size / 1048576, 2),
        "total_dur_s": round(total_dur, 2),
        "total_frames": total_frames,
        "use_vidu": use_vidu,
        "with_bumpers": with_bumpers,
        "verify_report": verify_report,
    }


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("storyboard_json", type=Path)
    ap.add_argument("extracted_deck_json", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--tmp-dir", type=Path, default=None)
    ap.add_argument("--gpu", default="7")
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--use-vidu", action="store_true")
    ap.add_argument("--vidu-gpus", default="2,3,4,5,6,7")
    ap.add_argument("--no-bumpers", action="store_true")
    args = ap.parse_args()
    td = args.tmp_dir or (args.out_dir / "tmp")
    vgpus = [g.strip() for g in args.vidu_gpus.split(",") if g.strip()]
    res = verify_and_render_film(
        args.storyboard_json,
        args.extracted_deck_json,
        args.out_dir,
        td,
        gpu_id=args.gpu,
        verify_only=args.verify_only,
        use_vidu=args.use_vidu,
        vidu_gpus=vgpus,
        enable_bumpers=False if args.no_bumpers else None,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
