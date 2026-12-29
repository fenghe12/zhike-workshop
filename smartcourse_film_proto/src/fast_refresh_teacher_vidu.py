#!/usr/bin/env python3
"""Fast lossless-sync refresher for teacher_host frames across all 8 Vidu final MP4s.

Re-renders every frame where the digital-human teacher is visible (including 0.35s crossfade
boundaries into/out of teacher slides) directly from Skia with the upgraded decontaminated
TeacherStudioPlayer, while streaming non-teacher frames 1:1 frame-locked from the existing
verified MP4 into a single continuous H.264 (CRF 17) + original PCM-master AAC encode.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
import skia as sk

from film_renderer import (
    FPS,
    INTRO_DUR,
    OUTRO_DUR,
    _is_teacher_slide,
    _render_single_slide_frame,
    _save_png,
    _surface_to_rgb,
)
from skia_primitives import clamp, render_intro_bumper, render_outro_bumper
from teacher_compositor import TeacherStudioPlayer
from themes import H, THEMES, W, build_theme_backdrop

COURSES = [
    ("08_bio", "08_bio_emerald_vidu_1080p24.mp4"),
    ("06_astro", "06_astro_cosmos_vidu_1080p24.mp4"),
    ("01_stanax", "01_stanax_tech_vidu_1080p24.mp4"),
    ("07_texas", "07_texas_cosmos_vidu_1080p24.mp4"),
    ("03_wpi", "03_wpi_editorial_vidu_1080p24.mp4"),
    ("02_prob", "02_prob_obsidian_vidu_1080p24.mp4"),
    ("04_ill", "04_ill_violet_vidu_1080p24.mp4"),
    ("05_oregon", "05_oregon_tech_vidu_1080p24.mp4"),
]
FRAME_BYTES = W * H * 3


def refresh_course(proto_root: Path, slug: str, out_name: str) -> dict[str, Any]:
    t0 = time.time()
    cdir = proto_root / "runs" / slug
    out_vidu = cdir / "out_vidu"
    verify_dir = out_vidu / "verify_frames"
    final_dir = proto_root / "videos_vidu_final"

    sb = json.loads((cdir / "storyboard.json").read_text(encoding="utf-8"))
    deck = json.loads((cdir / "extracted_deck.json").read_text(encoding="utf-8"))
    tl = json.loads((out_vidu / "render_timeline.json").read_text(encoding="utf-8"))
    deck_by_page = {int(s["visible_page"]): s for s in deck["slides"]}

    theme = THEMES[sb["theme_id"]]
    bg_img = build_theme_backdrop(theme)
    course_tag = sb["course_tag"]
    course_code = sb["course_code"]
    slides = sb["slides"]
    slide_timings = tl["slides"]
    total_slides = len(slides)
    intro_dur = float(tl.get("intro_dur_s", INTRO_DUR))
    outro_dur = float(tl.get("outro_dur_s", OUTRO_DUR))
    slides_total_dur = float(tl["slides_dur_s"])
    total_dur = float(tl["total_dur_s"])
    total_frames = int(round(total_dur * FPS))
    host_count = sum(1 for sl in slides if _is_teacher_slide(sl))
    mech_count = sum(1 for sl in slides if sl.get("template") == "custom_mechanism")
    cover_headline = slides[0].get("headline", course_tag) if slides else course_tag
    cover_subhead = slides[0].get("subhead", theme.name_zh) if slides else theme.name_zh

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

    vidu_dir = out_vidu / "vidu_clips"
    vidu_clip_map: dict[int, dict[str, Any]] = {}
    for sl in slides:
        if _is_teacher_slide(sl):
            pn = int(sl["page"])
            cid = f"vidu_s{pn:03d}"
            meta = json.loads((vidu_dir / f"{cid}_meta.json").read_text(encoding="utf-8"))
            meta["fgr_path"] = str(vidu_dir / f"{cid}_fgr.mp4")
            meta["pha_path"] = str(vidu_dir / f"{cid}_pha.mp4")
            vidu_clip_map[pn] = meta

    teacher_player = TeacherStudioPlayer(vidu_clip_map=vidu_clip_map, fps=float(FPS))
    surf = sk.Surface(W, H)
    surf_prev = sk.Surface(W, H)
    off_content_surf = sk.Surface(W, H)
    mech_cache: dict[str, Any] = {}

    # Also refresh Vidu verify_frames PNGs on disk so verify_frames reflect clean matting!
    vidu_seen = 0
    for idx, (sl, tm) in enumerate(zip(slides, slide_timings), 1):
        pn = int(sl["page"])
        if _is_teacher_slide(sl) and pn in vidu_clip_map and (vidu_seen < 3 or idx == total_slides):
            vidu_seen += 1
            dur = float(tm["dur_s"])
            for frac in (0.20, 0.55, 0.85):
                t_loc = min(dur - 0.15, max(0.35, dur * frac))
                _render_single_slide_frame(
                    surf.getCanvas(), bg_img, theme, course_tag, course_code,
                    sl, idx, total_slides, t_loc, intro_dur + float(tm["start_s"]) + t_loc,
                    dur, tm["beat_times"], tm["beat_texts"], assets_by_page[pn], mech_cache,
                    teacher_player=teacher_player, off_content_surf=off_content_surf,
                )
                _save_png(surf, verify_dir / f"s{pn:02d}_vidu_{int(frac*100)}pct.png")

    src_mp4 = out_vidu / f"{sb['course_slug']}_vidu_1080p24.mp4"
    render_wav = out_vidu / "master_audio_with_bumpers.wav"
    tmp_out = proto_root / "tmp" / f"{sb['course_slug']}_matte_clean.mp4"
    tmp_out.parent.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["TMPDIR"] = str(proto_root / "tmp")
    env["TEMP"] = str(proto_root / "tmp")
    env["TMP"] = str(proto_root / "tmp")

    dec_proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", str(src_mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE,
        env=env,
    )
    enc_proc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-i", str(render_wav),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
            str(tmp_out),
        ],
        stdin=subprocess.PIPE,
        env=env,
    )

    xfade_s = 0.35
    s_cursor = 0
    rerendered = 0

    assert dec_proc.stdout is not None and enc_proc.stdin is not None
    for fidx in range(total_frames):
        old_bytes = dec_proc.stdout.read(FRAME_BYTES)
        gt = fidx / FPS

        if gt < intro_dur:
            # Pure intro bumper (no teacher)
            if len(old_bytes) == FRAME_BYTES:
                enc_proc.stdin.write(old_bytes)
            else:
                render_intro_bumper(
                    surf.getCanvas(), bg_img, theme, course_tag, course_code,
                    cover_headline, cover_subhead, total_slides, t=gt, dur=intro_dur,
                )
                enc_proc.stdin.write(_surface_to_rgb(surf).tobytes())
        elif gt >= intro_dur + slides_total_dur:
            ot = gt - (intro_dur + slides_total_dur)
            need_xfade_teacher = bool(ot < xfade_s and slides and _is_teacher_slide(slides[-1]))
            if not need_xfade_teacher and len(old_bytes) == FRAME_BYTES:
                enc_proc.stdin.write(old_bytes)
            else:
                rerendered += 1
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
                        lsl, total_slides, total_slides, float(ltm["dur_s"]), gt, float(ltm["dur_s"]),
                        ltm["beat_times"], ltm["beat_texts"], assets_by_page[lpn], mech_cache,
                        teacher_player=teacher_player, off_content_surf=off_content_surf,
                    )
                    prev_rgb = _surface_to_rgb(surf_prev)
                    alpha = clamp(ot / xfade_s)
                    rgb = (prev_rgb.astype(np.float32) * (1.0 - alpha) + rgb.astype(np.float32) * alpha).astype(np.uint8)
                enc_proc.stdin.write(rgb.tobytes())
        else:
            st_global = max(0.0, gt - intro_dur)
            while s_cursor < total_slides - 1 and st_global >= float(slide_timings[s_cursor]["end_s"]):
                s_cursor += 1
            sl = slides[s_cursor]
            tm = slide_timings[s_cursor]
            t_loc = max(0.0, st_global - float(tm["start_s"]))

            cur_has_teacher = _is_teacher_slide(sl)
            prev_has_teacher = bool(s_cursor > 0 and t_loc < xfade_s and _is_teacher_slide(slides[s_cursor - 1]))
            if not (cur_has_teacher or prev_has_teacher) and len(old_bytes) == FRAME_BYTES:
                enc_proc.stdin.write(old_bytes)
            else:
                rerendered += 1
                pn = int(sl["page"])
                _render_single_slide_frame(
                    surf.getCanvas(), bg_img, theme, course_tag, course_code,
                    sl, s_cursor + 1, total_slides, t_loc, gt, float(tm["dur_s"]),
                    tm["beat_times"], tm["beat_texts"], assets_by_page[pn], mech_cache,
                    teacher_player=teacher_player, off_content_surf=off_content_surf,
                )
                rgb = _surface_to_rgb(surf)
                if s_cursor == 0 and t_loc < xfade_s:
                    render_intro_bumper(
                        surf_prev.getCanvas(), bg_img, theme, course_tag, course_code,
                        cover_headline, cover_subhead, total_slides, t=intro_dur, dur=intro_dur,
                    )
                    prev_rgb = _surface_to_rgb(surf_prev)
                    alpha = clamp(t_loc / xfade_s)
                    rgb = (prev_rgb.astype(np.float32) * (1.0 - alpha) + rgb.astype(np.float32) * alpha).astype(np.uint8)
                elif s_cursor > 0 and t_loc < xfade_s:
                    psl = slides[s_cursor - 1]
                    ptm = slide_timings[s_cursor - 1]
                    ppn = int(psl["page"])
                    _render_single_slide_frame(
                        surf_prev.getCanvas(), bg_img, theme, course_tag, course_code,
                        psl, s_cursor, total_slides, float(ptm["dur_s"]), gt, float(ptm["dur_s"]),
                        ptm["beat_times"], ptm["beat_texts"], assets_by_page[ppn], mech_cache,
                        teacher_player=teacher_player, off_content_surf=off_content_surf,
                    )
                    prev_rgb = _surface_to_rgb(surf_prev)
                    alpha = clamp(t_loc / xfade_s)
                    rgb = (prev_rgb.astype(np.float32) * (1.0 - alpha) + rgb.astype(np.float32) * alpha).astype(np.uint8)
                enc_proc.stdin.write(rgb.tobytes())

        if fidx % 1200 == 0 or fidx == total_frames - 1:
            el = time.time() - t0
            print(f"[REFRESH:{slug}] {fidx+1}/{total_frames} (rerendered={rerendered}) | {(fidx+1)/max(el,1e-3):.1f} fps", flush=True)

    # Drain any trailing byte and close cleanly
    dec_proc.stdout.close()
    dec_proc.wait()
    enc_proc.stdin.close()
    rc = enc_proc.wait()
    if rc != 0:
        raise RuntimeError(f"enc_proc failed on {slug} rc={rc}")

    # Atomically replace out_vidu MP4 + hardlink in videos_vidu_final/
    shutil.move(str(tmp_out), str(src_mp4))
    dst_mp4 = final_dir / out_name
    if dst_mp4.exists():
        dst_mp4.unlink()
    os.link(src_mp4, dst_mp4)

    # Verify full decode integrity
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(dst_mp4), "-f", "null", "-"], env=env, check=True)
    probe = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration,size", "-of", "json", str(dst_mp4)],
            env=env,
        ).decode("utf-8")
    )
    dur = float(probe["format"]["duration"])
    mb = int(probe["format"]["size"]) / 1048576.0
    el = time.time() - t0
    print(f"[DONE_CLEAN:{slug}] {dst_mp4.name} | {dur:.2f}s | {mb:.2f} MB | teacher_frames={rerendered}/{total_frames} | {el:.1f}s", flush=True)
    return {"slug": slug, "file": str(dst_mp4), "dur_s": round(dur, 2), "size_mb": round(mb, 2), "teacher_frames": rerendered}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--courses", default=",".join(c[0] for c in COURSES))
    args = ap.parse_args()

    proto_root = Path(__file__).resolve().parent.parent
    wanted = [c.strip() for c in args.courses.split(",") if c.strip()]
    cmap = dict(COURSES)
    selected = [(s, cmap[s]) for s in wanted if s in cmap]

    results = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(refresh_course, proto_root, s, fn): s for s, fn in selected}
        for fut in as_completed(futs):
            results.append(fut.result())

    results.sort(key=lambda r: r["slug"])
    print(json.dumps(results, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
