#!/usr/bin/env python3
"""1080p24 Sync-Enhanced Skia Film Renderer built on top of smartcourse_film_proto assets.

Reuses 100% of cached local assets from `smartcourse_film_proto/runs/<slug>/out_vidu/`
(438 CosyVoice 3 WAVs, 63 seamless Vidu S3 digital-human clips, 16 custom mechanism modules,
6 discipline themes, intro/outro bumpers) without modifying or overwriting any historical file!

Upgrades every template slide with:
- Sub-beat acoustic clause-synced progressive reveals (`speech_subbeat_aligner.py`).
- Zero-cropping 5+1 Visual Cues (`skia_visual_cues.py`, `sync_templates.py`), including
  ink-verified sequential `figure_module_lightup` replacing zoom-cropping & yellow brackets.
- Stage-1 reveal restraint (>= reveal_end + 120ms) & Stage-3 0.60s breathing release.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import skia as sk

REPO_ROOT = Path(__file__).resolve().parents[2]
PROTO_ROOT = REPO_ROOT / "smartcourse_film_proto"
PROTO_SRC = PROTO_ROOT / "src"
for _p in (str(REPO_ROOT), str(PROTO_SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from skia_primitives import (  # noqa: E402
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
from themes import H, THEMES, W, build_theme_backdrop  # noqa: E402

from dev.sync_film.speech_subbeat_aligner import compute_slide_sync_schedule  # noqa: E402
from dev.sync_film.sync_teacher_player import SyncTeacherStudioPlayer  # noqa: E402
from dev.sync_film.sync_templates import SYNC_TEMPLATE_DISPATCH  # noqa: E402

FPS = 24
INTRO_DUR = 3.2
OUTRO_DUR = 3.5


def _load_mechanism_fn(module_path: Path):
    spec = importlib.util.spec_from_file_location(module_path.stem, str(module_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to load mechanism spec: {module_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fn = getattr(mod, "render_mechanism", None)
    if not callable(fn):
        raise RuntimeError(f"Missing render_mechanism in {module_path}")
    return fn


def _is_teacher_slide(slide_spec: dict[str, Any]) -> bool:
    if "teacher_host" in slide_spec:
        return bool(slide_spec["teacher_host"])
    return slide_spec.get("template") == "hero_cover"


def _load_cached_vidu_clip_map(vidu_dir: Path) -> dict[int, dict[str, Any]]:
    """Load locally cached seamless Vidu S3 foreground/alpha clips without touching remote GPUs."""
    clip_map: dict[int, dict[str, Any]] = {}
    if not vidu_dir.is_dir():
        return clip_map
    for meta_p in sorted(vidu_dir.glob("vidu_s*_meta.json")):
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            stem = meta_p.stem.replace("_meta", "")
            page = int(stem.replace("vidu_s", ""))
            fgr = vidu_dir / f"{stem}_fgr.mp4"
            pha = vidu_dir / f"{stem}_pha.mp4"
            if fgr.is_file() and pha.is_file():
                clip_map[page] = {
                    "fgr_path": str(fgr),
                    "pha_path": str(pha),
                    "bbox": meta.get("bbox"),
                    "motion_mean": meta.get("motion_mean"),
                    "frames": meta.get("frames"),
                }
        except Exception:
            continue
    return clip_map


def _render_sync_slide_frame(
    canvas: sk.Canvas,
    bg_img: sk.Image,
    theme,
    course_slug: str,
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
    sync_sched: dict[str, Any],
    mech_cache: dict[str, Any],
    teacher_player: SyncTeacherStudioPlayer | None = None,
    off_content_surf: sk.Surface | None = None,
    draw_teacher: bool = True,
    teacher_presence_override: float | None = None,
) -> None:
    tpl = slide_spec["template"]
    use_teacher = bool(teacher_player and teacher_player.available and _is_teacher_slide(slide_spec))

    draw_bg_animated(canvas, bg_img, theme, gt)
    # Only slide the top-left chrome pill in on Slide 1; keep it anchored in-place on Slides 2..N so crossfades NEVER collide!
    t_chrome = t if slide_idx == 1 else max(t, 0.50)
    draw_chrome(
        canvas,
        theme,
        course_tag=course_tag,
        section_label=slide_spec.get("section", slide_spec.get("headline", "")[:14]),
        course_code=course_code,
        slide_idx=slide_idx,
        total_slides=total_slides,
        t=t_chrome,
        seg_dur=dur,
        teacher_on_screen=use_teacher,
    )

    if tpl == "custom_mechanism":
        mpath = Path(slide_spec["mechanism_module"])
        override_p = Path(__file__).resolve().parent / "mechanism_overrides" / mpath.name
        load_p = override_p if override_p.is_file() else mpath
        if str(load_p) not in mech_cache:
            mech_cache[str(load_p)] = _load_mechanism_fn(load_p)
        mech_cache[str(load_p)](canvas, theme, slide_spec, t, dur, beat_times, assets)
    elif use_teacher and tpl != "hero_cover":
        rfn = SYNC_TEMPLATE_DISPATCH[tpl]
        csurf = off_content_surf or sk.Surface(W, H)
        cc = csurf.getCanvas()
        cc.clear(sk.Color(0, 0, 0, 0))
        box(cc, 48, 134, W - 96, 804, 0, grad_paint(48, 134, W * 0.5, 938, [theme.dark_card, theme.dark_glass], 0.94))
        if tpl == "figure_focus":
            rfn(cc, theme, slide_spec, t, dur, beat_times, assets, sync_sched, course_slug=course_slug)
        else:
            rfn(cc, theme, slide_spec, t, dur, beat_times, assets, sync_sched)
        full_rgba = csurf.makeImageSnapshot().toarray(colorType=sk.ColorType.kRGBA_8888_ColorType)
        crop_rgba = np.ascontiguousarray(full_rgba[134:938, 48 : W - 48, :])
        a_sc = intro(t, 0.0, 0.55)
        # Preserve natural 1:1 proportions (source 1824x804 -> 1180x568 gives ~0.92x natural 3D foreshortening,
        # matching hero_cover's 0.91x and eliminating horizontal squish on embedded diagrams & fonts!)
        draw_curved_3d_screen(
            canvas,
            crop_rgba,
            theme,
            dst_x=64.0 - 30.0 * (1.0 - a_sc),
            dst_y=246.0,
            out_w=1180,
            out_h=568,
            a=a_sc,
            draw_reflection=False,
        )
    else:
        rfn = SYNC_TEMPLATE_DISPATCH[tpl]
        if tpl == "figure_focus":
            rfn(canvas, theme, slide_spec, t, dur, beat_times, assets, sync_sched, course_slug=course_slug)
        else:
            rfn(canvas, theme, slide_spec, t, dur, beat_times, assets, sync_sched)

    if draw_teacher and use_teacher and teacher_player is not None:
        t_in = intro(t, 0.0, 0.45)
        pres = teacher_presence_override if teacher_presence_override is not None else t_in
        if pres > 0.005:
            teacher_player.draw(
                canvas,
                theme,
                gt,
                presence=pres,
                slide_dx=34.0 * (1.0 - t_in) if teacher_presence_override is None else 0.0,
                page=int(slide_spec["page"]),
                t_loc=min(t, max(0.0, dur - 0.04)),
            )

    bi = active_beat_index(beat_times, t)
    if 0 <= bi < len(beat_texts):
        s0, e0 = beat_times[bi]
        sub_a = clamp((t - s0 + 0.15) / 0.25) * clamp((e0 - t + 0.25) / 0.25)
        b_prog = clamp((t - s0) / max(0.1, e0 - s0))
        draw_subtitle_pill(canvas, theme, beat_texts[bi], a=sub_a, teacher_on_screen=use_teacher, beat_prog=b_prog)


def _surface_to_rgb(surf: sk.Surface) -> np.ndarray:
    arr = surf.makeImageSnapshot().toarray(colorType=sk.ColorType.kRGBA_8888_ColorType)
    return np.ascontiguousarray(arr[:, :, :3])


def _save_png(surf: sk.Surface, path: Path) -> None:
    data = surf.makeImageSnapshot().encodeToData()
    path.write_bytes(bytes(data))


def render_synced_course(
    slug: str,
    *,
    dev_root: Path,
    verify_only: bool = False,
) -> dict[str, Any]:
    """Render one complete synced 1080p24 Vidu course using cached smartcourse_film_proto assets."""
    src_run = PROTO_ROOT / "runs" / slug
    src_vidu = src_run / "out_vidu"
    out_dir = dev_root / "runs" / slug
    tmp_dir = dev_root / "tmp" / f"render_{slug}"
    verify_dir = out_dir / "verify_frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    verify_dir.mkdir(parents=True, exist_ok=True)

    storyboard = json.loads((src_run / "storyboard.json").read_text(encoding="utf-8"))
    deck = json.loads((src_run / "extracted_deck.json").read_text(encoding="utf-8"))
    orig_tl = json.loads((src_vidu / "render_timeline.json").read_text(encoding="utf-8"))

    audio_dir = src_vidu / "audio"
    audio_override_dir = out_dir / "audio_overrides"
    render_wav = out_dir / "master_audio_fixed.wav"
    if not render_wav.is_file():
        render_wav = src_vidu / "master_audio_with_bumpers.wav"
    if not render_wav.is_file():
        render_wav = src_vidu / "master_audio.wav"

    vidu_clip_map = _load_cached_vidu_clip_map(src_vidu / "vidu_clips")
    deck_by_page = {int(s["visible_page"]): s for s in deck["slides"]}
    theme = THEMES[storyboard["theme_id"]]
    bg_img = build_theme_backdrop(theme)
    course_slug = storyboard["course_slug"]
    course_tag = storyboard["course_tag"]
    course_code = storyboard["course_code"]
    slides = storyboard["slides"]
    slide_timings = orig_tl["slides"]
    total_slides = len(slides)
    with_bumpers = bool(orig_tl.get("with_bumpers", True))
    intro_dur = float(orig_tl.get("intro_dur_s", INTRO_DUR if with_bumpers else 0.0))
    outro_dur = float(orig_tl.get("outro_dur_s", OUTRO_DUR if with_bumpers else 0.0))
    host_count = sum(1 for sl in slides if _is_teacher_slide(sl))
    mech_count = sum(1 for sl in slides if sl.get("template") == "custom_mechanism")
    cover_headline = slides[0].get("headline", course_tag) if slides else course_tag
    cover_subhead = slides[0].get("subhead", theme.name_zh) if slides else theme.name_zh

    # Build per-slide assets & speech-synchronized sub-beat schedules
    assets_by_page: dict[int, dict[str, str]] = {}
    sync_by_page: dict[int, dict[str, Any]] = {}
    total_sync_items = 0
    for sl, tm in zip(slides, slide_timings):
        pn = int(sl["page"])
        d_sl = deck_by_page.get(pn, {})
        amap: dict[str, str] = {}
        if d_sl.get("slide_png"):
            amap["slide_png"] = d_sl["slide_png"]
        for im in d_sl.get("embedded_images", []):
            amap[im["asset_key"]] = im["path"]
        assets_by_page[pn] = amap
        eff_audio_dir = audio_override_dir if (audio_override_dir.is_dir() and any(audio_override_dir.glob(f"s{pn:02d}_b*.wav"))) else audio_dir
        sched = compute_slide_sync_schedule(sl, tm, eff_audio_dir)
        sync_by_page[pn] = sched
        total_sync_items += len(sched.get("items", []))

    (out_dir / "sync_schedule.json").write_text(
        json.dumps(
            {
                "slug": slug,
                "course_slug": course_slug,
                "total_slides": total_slides,
                "total_sync_items": total_sync_items,
                "vidu_clips_reused": len(vidu_clip_map),
                "slides": [sync_by_page[int(sl["page"])] for sl in slides],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    surf = sk.Surface(W, H)
    off_content_surf = sk.Surface(W, H)
    teacher_player = SyncTeacherStudioPlayer(vidu_clip_map=vidu_clip_map, fps=float(FPS))
    mech_cache: dict[str, Any] = {}

    # Sample key verification PNGs across distinct templates (first 2 instances of each template)
    seen_tpl: dict[str, int] = {}
    saved_verify: list[str] = []
    for idx, (sl, tm) in enumerate(zip(slides, slide_timings), 1):
        tpl = sl["template"]
        seen_tpl[tpl] = seen_tpl.get(tpl, 0) + 1
        if seen_tpl[tpl] > 2:
            continue
        pn = int(sl["page"])
        dur = float(tm["dur_s"])
        bt = [(float(a), float(b)) for a, b in tm["beat_times"]]
        btxt = tm["beat_texts"]
        sched = sync_by_page[pn]
        items = sched.get("items", [])
        # Capture mid-cue of item 0 and last item (shows spotlight + highlight + underline progression!)
        sample_ts = []
        if items:
            sample_ts.append(("it0", min(dur - 0.15, float(items[0]["cue_start_s"]) + 0.6)))
            if len(items) >= 2:
                sample_ts.append((f"it{len(items)-1}", min(dur - 0.15, float(items[-1]["cue_start_s"]) + 0.6)))
        else:
            sample_ts.append(("mid", dur * 0.55))
        for tag_s, t_loc in sample_ts:
            _render_sync_slide_frame(
                surf.getCanvas(), bg_img, theme, course_slug, course_tag, course_code,
                sl, idx, total_slides, t_loc, intro_dur + float(tm["start_s"]) + t_loc, dur,
                bt, btxt, assets_by_page[pn], sched, mech_cache,
                teacher_player=teacher_player, off_content_surf=off_content_surf,
            )
            fp = verify_dir / f"s{pn:02d}_{tpl}_{tag_s}.png"
            _save_png(surf, fp)
            saved_verify.append(str(fp))

    if verify_only:
        return {"slug": slug, "status": "VERIFY_ONLY", "sync_items": total_sync_items, "verify_frames": saved_verify}

    # Full 1080p24 Render piped directly into FFmpeg (strictly persistent tmp_dir!)
    slides_total_dur = float(slide_timings[-1]["end_s"]) if slide_timings else 0.0
    total_dur = intro_dur + slides_total_dur + outro_dur
    total_frames = int(round(total_dur * FPS))
    out_mp4 = out_dir / f"{course_slug}_synced_vidu_1080p24.mp4"
    tmp_mp4 = out_dir / f".{course_slug}_synced_vidu_1080p24.rendering.mp4"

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
        str(tmp_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, env=env)
    surf_prev = sk.Surface(W, H)
    xfade_s = 0.35

    t0 = time.time()
    s_cursor = 0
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
            if ot < xfade_s and slides:
                lsl = slides[-1]
                ltm = slide_timings[-1]
                lpn = int(lsl["page"])
                _render_sync_slide_frame(
                    surf_prev.getCanvas(), bg_img, theme, course_slug, course_tag, course_code,
                    lsl, total_slides, total_slides, float(ltm["dur_s"]), gt, float(ltm["dur_s"]),
                    [(float(a), float(b)) for a, b in ltm["beat_times"]], ltm["beat_texts"],
                    assets_by_page[lpn], sync_by_page[lpn], mech_cache,
                    teacher_player=teacher_player, off_content_surf=off_content_surf,
                )
                prev_rgb = _surface_to_rgb(surf_prev)
                alpha = clamp(ot / xfade_s)
                rgb = (prev_rgb.astype(np.float32) * (1.0 - alpha) + rgb.astype(np.float32) * alpha).astype(np.uint8)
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

            if with_bumpers and s_cursor == 0 and t_loc < xfade_s:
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
                both_teacher = bool(teacher_player.available and _is_teacher_slide(psl) and _is_teacher_slide(sl))
                alpha = clamp(t_loc / xfade_s)
                if both_teacher:
                    # Avoid double-exposure ghost arms across two consecutive Vidu host slides:
                    # Crossfade the 3D screens & chrome cleanly without teacher, then dip-dissolve ONE crisp host pose!
                    _render_sync_slide_frame(
                        surf.getCanvas(), bg_img, theme, course_slug, course_tag, course_code,
                        sl, s_cursor + 1, total_slides, t_loc, gt, float(tm["dur_s"]),
                        bt, tm["beat_texts"], assets_by_page[pn], sync_by_page[pn], mech_cache,
                        teacher_player=teacher_player, off_content_surf=off_content_surf,
                        draw_teacher=False,
                    )
                    cur_no_t = _surface_to_rgb(surf)
                    _render_sync_slide_frame(
                        surf_prev.getCanvas(), bg_img, theme, course_slug, course_tag, course_code,
                        psl, s_cursor, total_slides, float(ptm["dur_s"]), gt, float(ptm["dur_s"]),
                        [(float(a), float(b)) for a, b in ptm["beat_times"]], ptm["beat_texts"],
                        assets_by_page[ppn], sync_by_page[ppn], mech_cache,
                        teacher_player=teacher_player, off_content_surf=off_content_surf,
                        draw_teacher=False,
                    )
                    prev_no_t = _surface_to_rgb(surf_prev)
                    blended = (prev_no_t.astype(np.float32) * (1.0 - alpha) + cur_no_t.astype(np.float32) * alpha).astype(np.uint8)
                    # Composite single crisp non-overlapping host pose on top of blended studio scene!
                    rgba_bg = np.dstack([blended, np.full((H, W), 255, dtype=np.uint8)])
                    bg_sk = sk.Image.fromarray(np.ascontiguousarray(rgba_bg), colorType=sk.ColorType.kRGBA_8888_ColorType, alphaType=sk.AlphaType.kOpaque_AlphaType)
                    c_mix = surf.getCanvas()
                    c_mix.drawImage(bg_sk, 0, 0)
                    if alpha < 0.48:
                        p_a = clamp(1.0 - alpha / 0.48)
                        teacher_player.draw(c_mix, theme, gt, presence=p_a, slide_dx=0.0, page=ppn, t_loc=max(0.0, float(ptm["dur_s"]) - 0.04))
                    elif alpha > 0.52:
                        c_a = clamp((alpha - 0.52) / 0.48)
                        teacher_player.draw(c_mix, theme, gt, presence=c_a, slide_dx=0.0, page=pn, t_loc=t_loc)
                    rgb = _surface_to_rgb(surf)
                else:
                    _render_sync_slide_frame(
                        surf_prev.getCanvas(), bg_img, theme, course_slug, course_tag, course_code,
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
            fps_now = (fidx + 1) / max(el, 1e-3)
            print(f"[SYNC_RENDER:{slug}] {fidx+1}/{total_frames} ({(fidx+1)/total_frames*100:.1f}%) | {fps_now:.1f} fps | {el:.1f}s", flush=True)

    assert proc.stdin is not None
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg encode failed for {slug} (rc={rc})")

    # Strict decode integrity check BEFORE atomic publish
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(tmp_mp4), "-f", "null", "-"], env=env, check=True)
    os.replace(tmp_mp4, out_mp4)
    probe = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration,size", "-of", "json", str(out_mp4)],
            env=env,
        ).decode("utf-8")
    )
    dur_out = float(probe["format"]["duration"])
    size_mb = int(probe["format"]["size"]) / 1048576.0
    el = time.time() - t0
    print(f"[SYNC_DONE:{slug}] {out_mp4.name} | {dur_out:.2f}s | {size_mb:.2f} MB | sync_items={total_sync_items} | {el:.1f}s", flush=True)
    return {
        "slug": slug,
        "course_slug": course_slug,
        "slides": total_slides,
        "sync_items": total_sync_items,
        "vidu_clips_reused": len(vidu_clip_map),
        "mp4_path": str(out_mp4),
        "dur_s": round(dur_out, 2),
        "size_mb": round(size_mb, 2),
        "elapsed_s": round(el, 1),
        "verify_frames": saved_verify,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", help="Course slug in smartcourse_film_proto/runs (e.g. 01_stanax)")
    ap.add_argument("--dev-root", type=Path, default=REPO_ROOT / "dev/sync_film")
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args()
    res = render_synced_course(args.slug, dev_root=args.dev_root, verify_only=args.verify_only)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
