"""Studio & Fullscreen Shot Composer bridging animated slides into read-only smartcourse avatar_vidu.py.

Key visual guarantees:
- Eliminates ugly black pillarboxes when displaying 4:3 slides inside 16:9 (1920x1080) by seamlessly
  extending the slide's own sampled edge color onto the 16:9 canvas.
- Uses ONE continuous course audio track across all slides and shots.
- Alternates naturally between:
    * Studio Vidu S3 shots (real full-body lecturer standing beside the LIVE animated slide TV screen)
    * Full-screen crisp dynamic PPT shots (for dense code/tables/charts/equations so every pixel is sharp)
  with clean frosted broadcast subtitle ribbons in both views.
"""
from __future__ import annotations

import os
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from dev.sync_engine.contracts import NarrationSentence, to_pipeline_v2_vidu_kwargs


def fit_slide_to_16x9_no_pillarbox(
    frame_rgb: np.ndarray,
    out_w: int = 1920,
    out_h: int = 1080,
    *,
    reserve_bottom_px: int = 0,
) -> np.ndarray:
    """Fit any 4:3 or 16:9 slide cleanly into 1920x1080 above the optional bottom subtitle band
    using theme-matched edge extension (zero black bars, zero subtitle-on-slide overlap!).
    """
    sh, sw = frame_rgb.shape[:2]
    avail_h = max(200, int(out_h) - max(0, int(reserve_bottom_px)))
    if sw == out_w and sh == avail_h and reserve_bottom_px == 0:
        return frame_rgb
    edges = np.concatenate(
        [
            frame_rgb[:, : min(12, sw)].reshape(-1, 3),
            frame_rgb[:, -min(12, sw) :].reshape(-1, 3),
            frame_rgb[: min(12, sh), :].reshape(-1, 3),
            frame_rgb[-min(12, sh) :, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_rgb = tuple(int(round(v)) for v in np.median(edges, axis=0))
    scale = min(out_w / float(sw), avail_h / float(sh))
    nw = max(2, int(round(sw * scale)))
    nh = max(2, int(round(sh * scale)))
    resized = Image.fromarray(frame_rgb).resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGB", (out_w, out_h), bg_rgb)
    x0 = (out_w - nw) // 2
    y0 = max(0, (avail_h - nh) // 2)
    canvas.paste(resized, (x0, y0))
    return np.array(canvas, dtype=np.uint8)


def encode_rgb_frames_to_mp4(
    frames_rgb: list[np.ndarray],
    out_mp4: Path,
    *,
    fps: int = 24,
    wav_path: Path | None = None,
    crf: int = 20,
) -> Path:
    """Pipe RGB frames cleanly to ffmpeg H.264 MP4 (optionally muxing audio)."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    h, w = frames_rgb[0].shape[:2]
    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-nostats",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{w}x{h}",
        "-r",
        str(fps),
        "-i",
        "-",
    ]
    if wav_path is not None and wav_path.is_file():
        cmd += ["-i", str(wav_path), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "128k", "-shortest"]
    cmd += [
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    err_log = out_mp4.with_suffix(".ffmpeg.err.log")
    with err_log.open("wb") as ef:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=ef)
        assert proc.stdin is not None
        for fr in frames_rgb:
            proc.stdin.write(np.ascontiguousarray(fr).tobytes())
        proc.stdin.close()
        rc = proc.wait()
    err = err_log.read_text(encoding="utf-8", errors="ignore") if err_log.is_file() else ""
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"ffmpeg encode failed (rc={rc}): {err[-800:]}")
    err_log.unlink(missing_ok=True)
    return out_mp4


def _sanitize_subtitle_glyphs(txt: str) -> str:
    """Replace rare Unicode superscript/subscript digits missing from CJK subtitle fonts (prevents 10☒⁴ tofu!)."""
    import re as _re

    sup_map = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
    return _re.sub(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)", lambda m: "^" + m.group(1).translate(sup_map), txt)


def _ensure_cjk_subtitle_font(
    smartcourse_src_dir: Path | str,
    assets_bundle_dir: Path | str | None = None,
) -> None:
    """Guarantee `SMARTCOURSE_ASSETS_ROOT` points to a real NotoSansCJK/STHeiti font before drawing any subtitle.
    Raises immediately if PIL would fall back to its microscopic ASCII-only bitmap default font!
    """
    sc_p = Path(smartcourse_src_dir).resolve()
    if not os.environ.get("SMARTCOURSE_ASSETS_ROOT", "").strip():
        cands = []
        if assets_bundle_dir is not None:
            cands.append(Path(assets_bundle_dir))
        if len(sc_p.parents) >= 2:
            cands.append(sc_p.parents[1] / "assets_bundle")
        if len(sc_p.parents) >= 3:
            cands.append(sc_p.parents[2] / "assets_bundle")
        for cand in cands:
            if (cand / "assets/fonts/NotoSansCJK-Regular.ttc").is_file() or (cand / "assets/fonts/STHeiti-Medium.ttc").is_file():
                os.environ["SMARTCOURSE_ASSETS_ROOT"] = str(cand)
                break
    sc_str = str(sc_p)
    if sc_str not in sys.path:
        sys.path.insert(0, sc_str)
    from smartcourse.contracts.pptx_theme import pick_cjk_font

    font = pick_cjk_font(52, bold=False)
    fpath = getattr(font, "path", None)
    if not isinstance(fpath, (str, bytes, os.PathLike)) or not str(fpath).strip():
        raise RuntimeError(
            "CJK subtitle font failed to load (PIL fell back to ASCII-only default bitmap font). "
            f"Set SMARTCOURSE_ASSETS_ROOT to directory containing assets/fonts/NotoSansCJK-Regular.ttc (current={os.environ.get('SMARTCOURSE_ASSETS_ROOT')!r})."
        )


def render_fullscreen_slide_mp4_with_subtitles(
    frames_rgb: list[np.ndarray],
    sentences: list[NarrationSentence],
    wav_path: Path,
    out_mp4: Path,
    *,
    smartcourse_src_dir: Path | str,
    fps: int = 24,
) -> Path:
    """Render 1920x1080 full-screen dynamic slide MP4 reusing avatar_vidu's crisp broadcast subtitle ribbon."""
    sc_str = str(smartcourse_src_dir)
    if sc_str not in sys.path:
        sys.path.insert(0, sc_str)
    _ensure_cjk_subtitle_font(smartcourse_src_dir)
    from smartcourse.renderers.avatar_vidu import active_studio_subtitle, draw_studio_subtitle_ribbon

    sub_beats = [
        {"start": s.start_s, "end": s.end_s, "subtitle": _sanitize_subtitle_glyphs(s.subtitle_text)}
        for s in sentences
        if s.subtitle_text.strip()
    ]
    out_frames: list[np.ndarray] = []
    fit_cache: dict[int, np.ndarray] = {}
    sub_cache: dict[tuple[int, str, int], np.ndarray] = {}
    # Reserve dedicated 88px bottom subtitle band (y=992..1080) so subtitles NEVER cover slide text or tables!
    for fi, fr in enumerate(frames_rgb):
        fid = id(fr)
        base_16x9 = fit_cache.get(fid)
        if base_16x9 is None:
            base_16x9 = fit_slide_to_16x9_no_pillarbox(fr, 1920, 1080, reserve_bottom_px=88)
            fit_cache[fid] = base_16x9
        t_s = fi / float(max(1, fps))
        sub_txt, sub_a = active_studio_subtitle(t_s, sub_beats)
        if sub_txt and sub_a > 0.02:
            aq = int(round(sub_a * 16))
            skey = (fid, sub_txt, aq)
            cached = sub_cache.get(skey)
            if cached is None:
                canvas = base_16x9.copy()
                draw_studio_subtitle_ribbon(canvas, sub_txt, alpha=aq / 16.0, is_bgr=False, band_top=1000, band_bottom=1074)
                sub_cache[skey] = canvas
                cached = canvas
            out_frames.append(cached)
        else:
            out_frames.append(base_16x9)
    return encode_rgb_frames_to_mp4(out_frames, out_mp4, fps=fps, wav_path=wav_path)


def render_studio_vidu_slide_mp4(
    frames_rgb: list[np.ndarray],
    sentences: list[NarrationSentence],
    wav_path: Path,
    out_mp4: Path,
    *,
    smartcourse_src_dir: Path | str,
    assets_bundle_dir: Path | str,
    work_dir: Path,
    gpu_index: str,
    slide_num: int,
    fps: int = 24,
) -> dict[str, Any]:
    """Invoke existing read-only smartcourse.renderers.avatar_vidu.render_vidu_clip with LIVE board_video_mp4."""
    sc_str = str(smartcourse_src_dir)
    if sc_str not in sys.path:
        sys.path.insert(0, sc_str)
    _ensure_cjk_subtitle_font(smartcourse_src_dir, assets_bundle_dir=assets_bundle_dir)
    from smartcourse.agents.gesture_embodiment import GestureClip
    from smartcourse.renderers.avatar_vidu import render_vidu_clip

    work_dir.mkdir(parents=True, exist_ok=True)
    # Build seamless 16:9 animated board video (zero black pillarboxes inside studio TV!)
    board_16x9 = [fit_slide_to_16x9_no_pillarbox(fr, 1920, 1080) for fr in frames_rgb]
    board_video = work_dir / f"slide_{slide_num:02d}_board_16x9.mp4"
    encode_rgb_frames_to_mp4(board_16x9, board_video, fps=fps, wav_path=None, crf=18)
    board_png = work_dir / f"slide_{slide_num:02d}_board_poster.png"
    Image.fromarray(board_16x9[-1]).save(board_png)

    dur_s = len(board_16x9) / float(max(1, fps))
    # Enforce single-chunk seamless Vidu S3 rendering (<= 15.0s) to completely eliminate multi-chunk double-arm ghosting!
    max_single_s = 15.0
    studio_cut_s = dur_s
    if dur_s > max_single_s:
        # Cut cleanly at the last sentence boundary <= 15.0s (or clamp at 14.5s)
        cand_ends = [float(s.end_s) for s in sentences if 2.0 <= float(s.end_s) <= max_single_s]
        studio_cut_s = max(cand_ends) if cand_ends else 14.5

    n_studio_frames = max(24, min(len(board_16x9), int(round(studio_cut_s * fps))))
    studio_board_video = work_dir / f"slide_{slide_num:02d}_board_studio_16x9.mp4"
    encode_rgb_frames_to_mp4(board_16x9[:n_studio_frames], studio_board_video, fps=fps, wav_path=None, crf=18)

    # Slice WAV cleanly to [0, studio_cut_s] for single-chunk Vidu generation
    studio_wav = work_dir / f"slide_{slide_num:02d}_studio_part.wav"
    if studio_cut_s < dur_s - 0.15:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav_path), "-t", f"{studio_cut_s:.3f}", "-c:a", "pcm_s16le", str(studio_wav)],
            check=True,
        )
    else:
        studio_wav = Path(wav_path)

    studio_sents = [s for s in sentences if float(s.start_s) < studio_cut_s - 0.05]
    clip = GestureClip(
        seg_id=f"dev_sync_s{slide_num:02d}",
        focus_cell="slide_board",
        gaze_target="camera",
        total_dur_s=min(dur_s, studio_cut_s),
        action_phrases=[
            "Maintaining steady eye contact with the camera, speaking clearly with calm natural hand gestures beside the lecture screen.",
            "Standing composed beside the slide screen, gesturing gently with open palm while explaining the highlighted content.",
        ],
    )
    ab = Path(assets_bundle_dir)
    vidu_bin = ab / "build/build-sm90-u22/bin/vidu_generate_pipe_v4"
    part1_mp4 = work_dir / f"slide_{slide_num:02d}_studio_part1.mp4" if studio_cut_s < dur_s - 0.15 else out_mp4
    kwargs = to_pipeline_v2_vidu_kwargs(
        wav_path=studio_wav,
        board_png=board_png,
        board_video_mp4=studio_board_video,
        out_mp4=part1_mp4,
        sentences=studio_sents,
        board_video_start_frame=0,
        fps=fps,
    )
    res = render_vidu_clip(
        gesture_clip=clip,
        worker_script=str(vidu_bin),
        runtime_tmp_dir=work_dir / "vidu_tmp",
        cache_dir=work_dir / "vidu_cache",
        gpu_ids=str(gpu_index),
        req_id=slide_num,
        tv_power_on=False,  # Instant bright TV screen — eliminates black top/bottom power-on bars!
        allow_shared_gpu=True,
        **kwargs,
    )
    if res.get("ok"):
        # Mux exact audio onto single-chunk Vidu clip
        muxed1 = part1_mp4.with_name(part1_mp4.stem + "_av.mp4")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(part1_mp4),
                "-i",
                str(studio_wav),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-shortest",
                "-movflags",
                "+faststart",
                str(muxed1),
            ],
            check=True,
        )
        muxed1.replace(part1_mp4)

        if studio_cut_s < dur_s - 0.15:
            # Smooth cut on sentence boundary to crisp fullscreen dynamic slide for remaining duration [studio_cut_s, dur_s]
            tail_wav = work_dir / f"slide_{slide_num:02d}_tail_part.wav"
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav_path), "-ss", f"{studio_cut_s:.3f}", "-c:a", "pcm_s16le", str(tail_wav)],
                check=True,
            )
            tail_sents = []
            for s in sentences:
                if float(s.end_s) > studio_cut_s + 0.05:
                    from dataclasses import replace

                    tail_sents.append(
                        replace(
                            s,
                            start_s=max(0.0, round(float(s.start_s) - studio_cut_s, 4)),
                            end_s=max(0.1, round(float(s.end_s) - studio_cut_s, 4)),
                        )
                    )
            part2_mp4 = work_dir / f"slide_{slide_num:02d}_tail_fullscreen.mp4"
            render_fullscreen_slide_mp4_with_subtitles(
                frames_rgb[n_studio_frames:],
                tail_sents,
                tail_wav,
                part2_mp4,
                smartcourse_src_dir=smartcourse_src_dir,
                fps=fps,
            )
            concat_slide_mp4s([part1_mp4, part2_mp4], out_mp4)
    return res


def concat_slide_mp4s(slide_mp4s: list[Path], master_mp4: Path) -> Path:
    """Concatenate per-slide AV MP4 segments cleanly into a single continuous master course MP4."""
    master_mp4.parent.mkdir(parents=True, exist_ok=True)
    lst = master_mp4.with_suffix(".concat.txt")
    lst.write_text("\n".join(f"file '{p.resolve()}'" for p in slide_mp4s), encoding="utf-8")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(lst),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "16000",
            "-ac",
            "1",
            "-movflags",
            "+faststart",
            str(master_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return master_mp4
