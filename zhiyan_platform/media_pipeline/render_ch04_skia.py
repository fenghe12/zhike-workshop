#!/usr/bin/env python3
"""Reusable 1080p24 Skia Studio Renderer for ZhiYan Platform (run inside smartcourse_film_proto/.venv).

Produces videos visually identical to `01_stanax_tech_synced_vidu_1080p24.mp4`:
  1. Main course lecture MP4 (`render_storyboard_to_mp4`) with curved 3D screen, Vidu S3 teacher,
     5+1 visual cues, acoustic sub-beat sync, intro/outro bumpers, and exact slide/beat timeline JSON.
  2. Standalone interactive Q&A Vidu S3 studio teacher loops (`render_qa_studio_loops`) composited
     on the exact tech_cyan backdrop so the browser can seamlessly play listening/opening/closing video loops.
"""
from __future__ import annotations

import argparse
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

REPO_ROOT = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125")
PROTO_SRC = REPO_ROOT / "smartcourse_film_proto" / "src"
for _p in (str(REPO_ROOT), str(PROTO_SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from skia_primitives import (  # noqa: E402
    clamp,
    draw_bg_animated,
    draw_text,
    render_intro_bumper,
    render_outro_bumper,
)
from themes import H, THEMES, W, build_theme_backdrop  # noqa: E402
from dev.sync_film.speech_subbeat_aligner import compute_slide_sync_schedule  # noqa: E402
from dev.sync_film.sync_film_renderer import (  # noqa: E402
    FPS,
    INTRO_DUR,
    OUTRO_DUR,
    _is_teacher_slide,
    _load_cached_vidu_clip_map,
    _render_sync_slide_frame,
    _save_png,
    _surface_to_rgb,
)
from dev.sync_film.sync_teacher_player import SyncTeacherStudioPlayer  # noqa: E402

ZHIYAN = REPO_ROOT / "zhiyan_platform"
SR = 48000


def _read_wav_i16(p: Path) -> np.ndarray:
    with wave.open(str(p), "rb") as wf:
        ch = wf.getnchannels()
        arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1).astype(np.int16)
    return arr


def _write_wav_i16(p: Path, arr: np.ndarray, sr: int = SR) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as wf:
        wf.setparams((1, 2, sr, 0, "NONE", ""))
        wf.writeframes(arr.astype(np.int16).tobytes())


def render_storyboard_to_mp4(
    storyboard_path: Path,
    audio_dir: Path,
    slides_dir: Path,
    vidu_dir: Path | None,
    out_mp4: Path,
    out_timeline: Path,
    *,
    with_bumpers: bool = True,
    verify_dir: Path | None = None,
) -> dict[str, Any]:
    sb = json.loads(storyboard_path.read_text(encoding="utf-8"))
    theme_id = str(sb.get("theme_id", "tech_cyan"))
    theme = THEMES.get(theme_id, THEMES["tech_cyan"])
    l1_dir = ZHIYAN / "data" / "cache" / "l1_theme"
    l1_dir.mkdir(parents=True, exist_ok=True)
    l1_png = l1_dir / f"{theme_id}_{W}x{H}.png"
    l1_meta = l1_dir / f"{theme_id}_{W}x{H}.json"
    if l1_png.is_file():
        bg_img = sk.Image.open(str(l1_png))
        print(f"[L1_THEME_CACHE] HIT {l1_png.name}", flush=True)
    else:
        bg_img = build_theme_backdrop(theme)
        bg_data = bg_img.encodeToData(sk.kPNG, 100)
        if bg_data is not None:
            l1_png.write_bytes(bytes(bg_data))
            l1_meta.write_text(
                json.dumps({"theme_id": theme_id, "width": W, "height": H, "name_zh": theme.name_zh, "png_path": str(l1_png)}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"[L1_THEME_CACHE] SAVED {l1_png.name}", flush=True)

    course_slug = sb.get("course_slug", "zhiyan_course")
    course_tag = sb.get("course_tag", "智演微课")
    course_code = sb.get("course_code", "HIT · AI-101")
    slides = sb["slides"]
    total_slides = len(slides)

    # Assemble slide timings + concatenated master audio WAV
    intro_dur = INTRO_DUR if with_bumpers else 0.0
    outro_dur = OUTRO_DUR if with_bumpers else 0.0
    audio_chunks: list[np.ndarray] = []
    if intro_dur > 0:
        audio_chunks.append(np.zeros(int(round(intro_dur * SR)), dtype=np.int16))

    slide_timings: list[dict[str, Any]] = []
    cur_s = 0.0
    for idx, sl in enumerate(slides):
        pn = int(sl["page"])
        lead_s = 0.35
        gap_s = 0.25
        tail_s = 0.45
        sl_chunks = [np.zeros(int(round(lead_s * SR)), dtype=np.int16)]
        t_loc = lead_s
        beat_times: list[list[float]] = []
        beat_texts: list[str] = []
        beat_wavs: list[str] = []
        pause_points_global: list[float] = []

        for bi, beat in enumerate(sl["beats"]):
            wav_p = audio_dir / f"s{pn:02d}_b{bi:02d}.wav"
            arr = _read_wav_i16(wav_p)
            bdur = len(arr) / float(SR)
            beat_times.append([round(t_loc, 4), round(t_loc + bdur, 4)])
            beat_texts.append(beat.get("subtitle") or beat["narration"])
            beat_wavs.append(str(wav_p))
            sl_chunks.append(arr)
            t_loc += bdur
            pause_points_global.append(round(intro_dur + cur_s + t_loc + 0.08, 3))
            if bi < len(sl["beats"]) - 1:
                sl_chunks.append(np.zeros(int(round(gap_s * SR)), dtype=np.int16))
                t_loc += gap_s

        sl_chunks.append(np.zeros(int(round(tail_s * SR)), dtype=np.int16))
        t_loc += tail_s
        sl_audio = np.concatenate(sl_chunks)
        dur_s = len(sl_audio) / float(SR)
        audio_chunks.append(sl_audio)

        slide_timings.append({
            "page": pn,
            "concept_id": sl.get("concept_id", "mp_concept"),
            "section": sl.get("section", ""),
            "headline": sl.get("headline", ""),
            "template": sl["template"],
            "teacher_host": bool(sl.get("teacher_host", False)),
            "start_s": round(cur_s, 4),
            "end_s": round(cur_s + dur_s, 4),
            "global_start_s": round(intro_dur + cur_s, 4),
            "global_end_s": round(intro_dur + cur_s + dur_s, 4),
            "dur_s": round(dur_s, 4),
            "beat_times": beat_times,
            "beat_texts": beat_texts,
            "beat_narrations": [b["narration"] for b in sl["beats"]],
            "beat_wavs": beat_wavs,
            "pause_points_global": pause_points_global,
        })
        cur_s += dur_s

    if outro_dur > 0:
        audio_chunks.append(np.zeros(int(round(outro_dur * SR)), dtype=np.int16))

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = ZHIYAN / "tmp" / f"skia_render_{course_slug}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    master_wav = out_mp4.with_suffix(".wav")
    _write_wav_i16(master_wav, np.concatenate(audio_chunks), SR)

    vidu_clip_map = _load_cached_vidu_clip_map(vidu_dir) if (vidu_dir and vidu_dir.is_dir()) else {}
    teacher_player = SyncTeacherStudioPlayer(vidu_clip_map=vidu_clip_map, fps=float(FPS))

    assets_by_page: dict[int, dict[str, str]] = {}
    sync_by_page: dict[int, dict[str, Any]] = {}
    for sl, tm in zip(slides, slide_timings):
        pn = int(sl["page"])
        amap: dict[str, str] = {}
        spng = slides_dir / f"page_{pn:03d}.png"
        if spng.is_file():
            amap["slide_png"] = str(spng)
        assets_by_page[pn] = amap
        sync_by_page[pn] = compute_slide_sync_schedule(sl, tm, audio_dir)

    host_count = sum(1 for sl in slides if _is_teacher_slide(sl))
    mech_count = sum(1 for sl in slides if sl.get("template") == "custom_mechanism")
    cover_headline = slides[0].get("headline", course_tag) if slides else course_tag
    cover_subhead = slides[0].get("subhead", theme.name_zh) if slides else theme.name_zh

    surf = sk.Surface(W, H)
    off_content_surf = sk.Surface(W, H)
    surf_prev = sk.Surface(W, H)
    mech_cache: dict[str, Any] = {}

    if verify_dir:
        verify_dir.mkdir(parents=True, exist_ok=True)
        for idx, (sl, tm) in enumerate(zip(slides, slide_timings), 1):
            pn = int(sl["page"])
            dur = float(tm["dur_s"])
            bt = [(float(a), float(b)) for a, b in tm["beat_times"]]
            t_mid = min(dur - 0.3, dur * 0.52)
            _render_sync_slide_frame(
                surf.getCanvas(), bg_img, theme, course_slug, course_tag, course_code,
                sl, idx, total_slides, t_mid, intro_dur + float(tm["start_s"]) + t_mid, dur,
                bt, tm["beat_texts"], assets_by_page[pn], sync_by_page[pn], mech_cache,
                teacher_player=teacher_player, off_content_surf=off_content_surf,
            )
            _save_png(surf, verify_dir / f"s{pn:02d}_{sl['template']}.png")

    slides_total_dur = float(slide_timings[-1]["end_s"]) if slide_timings else 0.0
    total_dur = intro_dur + slides_total_dur + outro_dur
    total_frames = int(round(total_dur * FPS))
    tmp_mp4 = out_mp4.parent / f".{out_mp4.name}.rendering.mp4"

    env = os.environ.copy()
    env["TMPDIR"] = str(tmp_dir)
    env["TEMP"] = str(tmp_dir)
    env["TMP"] = str(tmp_dir)

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(master_wav),
        "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
        str(tmp_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, env=env)
    xfade_s = 0.35
    s_cursor = 0
    t0 = time.time()

    for fidx in range(total_frames):
        gt = fidx / float(FPS)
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
                surf.getCanvas(), bg_img, theme, course_slug, course_tag, course_code,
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
                    surf_prev.getCanvas(), bg_img, theme, course_slug, course_tag, course_code,
                    psl, s_cursor, total_slides, float(ptm["dur_s"]), gt, float(ptm["dur_s"]),
                    [(float(a), float(b)) for a, b in ptm["beat_times"]], ptm["beat_texts"],
                    assets_by_page[ppn], sync_by_page[ppn], mech_cache,
                    teacher_player=teacher_player, off_content_surf=off_content_surf,
                    draw_teacher=not (_is_teacher_slide(psl) and _is_teacher_slide(sl)),
                )
                prev_rgb = _surface_to_rgb(surf_prev)
                rgb = (prev_rgb.astype(np.float32) * (1.0 - alpha) + rgb.astype(np.float32) * alpha).astype(np.uint8)

        assert proc.stdin is not None
        proc.stdin.write(rgb.tobytes())
        if fidx % 360 == 0 or fidx == total_frames - 1:
            el = time.time() - t0
            print(f"[SKIA_RENDER:{course_slug}] {fidx+1}/{total_frames} ({(fidx+1)/total_frames*100:.1f}%) | {(fidx+1)/max(el,0.01):.1f} fps", flush=True)

    assert proc.stdin is not None
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for {course_slug}")

    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(tmp_mp4), "-f", "null", "-"], env=env, check=True)
    os.replace(tmp_mp4, out_mp4)

    probe = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration,size", "-of", "json", str(out_mp4)], env=env).decode("utf-8")
    )
    tl_doc = {
        "course_slug": course_slug,
        "course_id": sb.get("course_id", course_slug),
        "title": sb.get("title", course_tag),
        "theme_id": sb.get("theme_id", "tech_cyan"),
        "with_bumpers": with_bumpers,
        "intro_dur_s": intro_dur,
        "outro_dur_s": outro_dur,
        "duration_s": round(float(probe["format"]["duration"]), 3),
        "size_bytes": int(probe["format"]["size"]),
        "vidu_teacher_pages": sorted(vidu_clip_map.keys()),
        "mp4_path": str(out_mp4),
        "slides": slide_timings,
    }
    out_timeline.write_text(json.dumps(tl_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[RENDER_DONE:{course_slug}] {out_mp4.name} dur={tl_doc['duration_s']}s size={tl_doc['size_bytes']/1048576:.2f}MB", flush=True)
    return tl_doc


def render_qa_studio_loops(sb: dict[str, Any], audio_dir: Path, vidu_dir: Path, out_dir: Path) -> list[dict[str, Any]]:
    """Composite standalone 640x960 portrait studio MP4 clips for live interactive Q&A (listening/open/close/EN)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    theme = THEMES.get(sb.get("theme_id", "tech_cyan"), THEMES["tech_cyan"])
    bg_img = build_theme_backdrop(theme)
    tmp_dir = ZHIYAN / "tmp" / "qa_loops_render"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    # Crop right-hand studio teacher region (x=1240..1920 -> 680x960) so it matches the main lecture seamlessly!
    CX, CY, CW, CH = 1240, 80, 640, 960
    results = []
    for qv in sb.get("qa_vidu_loops", []):
        cid = qv["clip_id"]
        fgr = vidu_dir / f"{cid}_fgr.mp4"
        pha = vidu_dir / f"{cid}_pha.mp4"
        meta_p = vidu_dir / f"{cid}_meta.json"
        if not (fgr.is_file() and pha.is_file()):
            continue
        meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.is_file() else {}
        clip_map = {1: {"fgr_path": str(fgr), "pha_path": str(pha), "bbox": meta.get("bbox"), "frames": meta.get("frames")}}
        tp = SyncTeacherStudioPlayer(vidu_clip_map=clip_map, fps=float(FPS))

        wav_p = ZHIYAN / "tmp" / "ch04_build" / f"{cid}_audio.wav"
        dur_s = float(qv.get("dur_s", 6.0))
        if wav_p.is_file():
            arr = _read_wav_i16(wav_p)
            dur_s = min(dur_s + 0.5, len(arr) / float(SR))
        if meta.get("frames"):
            dur_s = min(dur_s, int(meta["frames"]) / float(FPS))
        n_frames = max(24, int(round(dur_s * FPS)))

        out_mp4 = out_dir / f"{cid}.mp4"
        tmp_mp4 = out_dir / f".{cid}.rendering.mp4"
        surf = sk.Surface(W, H)
        env = os.environ.copy()
        env["TMPDIR"] = str(tmp_dir)
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{CW}x{CH}", "-r", str(FPS), "-i", "-",
        ]
        if wav_p.is_file():
            cmd += ["-i", str(wav_p), "-c:a", "aac", "-b:a", "160k", "-shortest"]
        cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp_mp4)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, env=env)
        for fi in range(n_frames):
            gt = fi / float(FPS)
            c = surf.getCanvas()
            draw_bg_animated(c, bg_img, theme, gt)
            tp.draw(c, theme, gt, presence=1.0, slide_dx=0.0, page=1, t_loc=gt)
            full_rgb = _surface_to_rgb(surf)
            crop = np.ascontiguousarray(full_rgb[CY : CY + CH, CX : CX + CW, :])
            assert proc.stdin is not None
            proc.stdin.write(crop.tobytes())
        assert proc.stdin is not None
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed for Q&A loop {cid}")
        os.replace(tmp_mp4, out_mp4)
        results.append({"clip_id": cid, "kind": qv["kind"], "lang": qv.get("lang", "zh"), "mp4_path": str(out_mp4), "dur_s": round(n_frames / float(FPS), 2)})
        print(f"[QA_LOOP_DONE] {out_mp4.name} ({n_frames} frames)", flush=True)
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", type=Path, default=ZHIYAN / "media_pipeline" / "storyboard_ch04.json")
    ap.add_argument("--audio-dir", type=Path, default=ZHIYAN / "data" / "courses" / "ai_ch04_mp_neuron" / "audio")
    ap.add_argument("--slides-dir", type=Path, default=ZHIYAN / "data" / "courses" / "ai_ch04_mp_neuron" / "slides")
    ap.add_argument("--vidu-dir", type=Path, default=ZHIYAN / "data" / "courses" / "ai_ch04_mp_neuron" / "vidu")
    ap.add_argument("--out-mp4", type=Path, default=ZHIYAN / "data" / "courses" / "ai_ch04_mp_neuron" / "video" / "ai_ch04_mp_neuron_master_1080p24.mp4")
    ap.add_argument("--out-timeline", type=Path, default=ZHIYAN / "data" / "courses" / "ai_ch04_mp_neuron" / "video" / "render_timeline.json")
    ap.add_argument("--no-bumpers", action="store_true")
    ap.add_argument("--skip-qa-loops", action="store_true")
    args = ap.parse_args()

    verify_dir = args.out_mp4.parent / "verify_frames"
    tl = render_storyboard_to_mp4(
        args.storyboard,
        args.audio_dir,
        args.slides_dir,
        args.vidu_dir,
        args.out_mp4,
        args.out_timeline,
        with_bumpers=not args.no_bumpers,
        verify_dir=verify_dir,
    )
    if not args.skip_qa_loops:
        sb = json.loads(args.storyboard.read_text(encoding="utf-8"))
        loops = render_qa_studio_loops(sb, args.audio_dir, args.vidu_dir, args.out_mp4.parent / "qa_loops")
        tl["qa_loops"] = loops
        args.out_timeline.write_text(json.dumps(tl, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
