"""Single-GPU Volcano Vidu S3 Full-Body Studio Renderer with Live Animated Sync-v2 PPT Screen.

Consumes a verified course plan from ``sync_v2_unseen8/courses/{cid}/sync_v2_plan.json``, renders a
clean edge-to-edge ``no_subtitle=True`` 1080p24 animated PPT video + exact sample-aligned 48 kHz WAV
slice, runs Volcano's migrated single-GPU Vidu S3 binary + RVM studio compositor via the upgraded
``avatar_vidu.render_vidu_clip(..., board_video_mp4=..., tv_power_on=True)``, burns crisp 1080p
broadcast subtitles along the bottom strip (``y=1004..1074``), muxes the exact CosyVoice 3 audio
into ``studio_vidu_animated_master.mp4``, verifies AV sync / decode / motion / gaze stability, and
exports ``studio_vidu_qa_6frames.jpg`` + ``studio_vidu_report.json``.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import math
import os
import subprocess
import sys
import time
import wave
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

FH_ROOT = Path("/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh")
LIVE_ROOT = FH_ROOT / "smartcourse_qwen4_live_20261227"
SYNC_V2_ROOT = LIVE_ROOT / "sync_v2_unseen8"

FPS = 24
SR = 48000
SAMPLES_PER_FRAME = SR // FPS  # 2000 samples per 24fps frame
OUT_W, OUT_H = 1920, 1080
SUBTITLE_BAND_TOP = 1004
SUBTITLE_BAND_BOTTOM = 1074
MAX_AV_STREAM_DIFF_MS = 41.67


def _bootstrap_smartcourse_path(explicit_src: str = "") -> Path | None:
    """Add smartcourse/src to sys.path across Volcano and local repository layouts."""
    candidates: list[Path] = []
    if explicit_src.strip():
        candidates.append(Path(explicit_src.strip()))
    candidates.extend(
        [
            SRC_DIR.parent / "smartcourse" / "src",
            LIVE_ROOT / "smartcourse" / "src",
            FH_ROOT / "smartcourse" / "src",
        ]
    )
    for cand in candidates:
        if (cand / "smartcourse" / "renderers" / "avatar_vidu.py").is_file():
            if str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
            return cand
    return None


def resolve_vidu_base_dir(explicit_base_dir: str = "") -> Path:
    """Resolve persistent Volcano $D directory containing Vidu S3 binary, RVM model, and studio stage."""
    candidates: list[Path] = []
    if explicit_base_dir.strip():
        candidates.append(Path(explicit_base_dir.strip()))
    for env_key in ("VIDU_BASE_DIR", "D"):
        val = os.environ.get(env_key, "").strip()
        if val:
            candidates.append(Path(val))
    candidates.extend(
        [
            LIVE_ROOT / "assets_bundle",
            FH_ROOT / "smartcourse-digital-human-20261221",
            Path(
                "/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/"
                "repos/mindworld/fh/smartcourse-digital-human-20261221"
            ),
        ]
    )
    checked: list[str] = []
    for cand in candidates:
        checked.append(str(cand))
        if (cand / "build/build-sm90-u22/bin/vidu_generate_pipe_v4").is_file():
            return cand
    raise FileNotFoundError(
        "Unable to locate Vidu S3 base directory ($D) containing "
        "build/build-sm90-u22/bin/vidu_generate_pipe_v4. Checked: " + ", ".join(checked)
    )


def validate_vidu_assets(base_dir: Path) -> dict[str, Path]:
    """Confirm every required Vidu S3, RVM, and studio stage asset exists on persistent storage."""
    assets = {
        "vidu_bin": base_dir / "build/build-sm90-u22/bin/vidu_generate_pipe_v4",
        "vidu_model_root": base_dir / "models/locraftapp/vidu-s3-avatar-mini-int4",
        "rvm_model": base_dir / "assets/m4-avatar/models/matting/rvm_resnet50_fp32.torchscript",
        "stage_bg": base_dir / "assets/m4-avatar/studio_v3/assets/lecture_hall_fullbody_stage_1080p.png",
        "stage_geom": base_dir / "assets/m4-avatar/studio_v3/assets/stage_fullbody_geometry.json",
        "teacher_img": base_dir / "assets/m4-avatar/studio_v3/hd_proto/teacher_a_vertical_hd.jpg",
    }
    missing = [f"{k}={p}" for k, p in assets.items() if not p.exists()]
    if missing:
        raise FileNotFoundError("Missing required Vidu studio assets: " + "; ".join(missing))
    return assets


def configure_persistent_runtime_env(tmp_dir: Path, cache_dir: Path, base_dir: Path) -> None:
    """Configure all temp/cache directories to persistent volume paths (never /tmp or /var/tmp)."""
    xdg_dir = cache_dir / "xdg"
    nv_cache_dir = cache_dir / "nv_compute_cache"
    mpl_dir = cache_dir / "mpl"
    for d in (tmp_dir, cache_dir, xdg_dir, nv_cache_dir, mpl_dir):
        d.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(tmp_dir)
    os.environ["TEMP"] = str(tmp_dir)
    os.environ["TMP"] = str(tmp_dir)
    os.environ["XDG_CACHE_HOME"] = str(xdg_dir)
    os.environ["CUDA_CACHE_PATH"] = str(nv_cache_dir)
    os.environ["MPLCONFIGDIR"] = str(mpl_dir)
    os.environ["SMARTCOURSE_ASSETS_ROOT"] = str(base_dir)


def configure_linux_cjk_fonts(base_dir: Path) -> None:
    """Prepend persistent Volcano/Linux CJK fonts into visual_cue_engine so pills render crisp Chinese."""
    import visual_cue_engine as vce

    extra_fonts = [
        str(base_dir / "assets/fonts/STHeiti-Medium.ttc"),
        str(base_dir / "assets/fonts/NotoSansCJK-Regular.ttc"),
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    ]
    existing = [fp for fp in extra_fonts if Path(fp).is_file()]
    if existing:
        vce.FONT_CANDIDATES = existing + [fp for fp in vce.FONT_CANDIDATES if fp not in existing]
        vce._FONT_CACHE.clear()


def acquire_single_gpu_lock(lock_path: Path) -> Any:
    """Acquire non-blocking exclusive process lock enforcing the single-GPU-per-machine rule."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        fh.seek(0)
        holder = fh.read().strip()
        fh.close()
        raise RuntimeError(
            f"Single-GPU studio lock already held ({lock_path}): {holder or 'active process'}"
        ) from exc
    fh.seek(0)
    fh.truncate()
    fh.write(json.dumps({"pid": os.getpid(), "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}))
    fh.flush()
    return fh


def select_single_h20_gpu(
    *,
    min_free_mib: int,
    clip_dur_s: float,
    requested_gpu: str = "",
    allow_shared_gpu: bool = False,
    save_report_path: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    """Pick ONE free H20 GPU (memory.free >= min_free_mib, lowest util) and verify via gpu_guard."""
    from smartcourse.runtime.gpu_guard import admit_single_gpu_workload, query_gpu_telemetry

    snaps = query_gpu_telemetry()
    by_idx = {s.index: s for s in snaps}

    if requested_gpu.strip():
        idx = int(requested_gpu.strip().split(",")[0])
        if idx not in by_idx:
            raise RuntimeError(f"Requested GPU {idx} not found in nvidia-smi indices {sorted(by_idx)}")
        snap = by_idx[idx]
        if snap.mem_free_mib < min_free_mib:
            raise RuntimeError(
                f"Requested GPU {idx} has free VRAM {snap.mem_free_mib} MiB < required {min_free_mib} MiB"
            )
        selected_idx = idx
    else:
        eligible = [s for s in snaps if s.mem_free_mib >= min_free_mib]
        if not eligible:
            summary = "; ".join(
                f"gpu{s.index}: free={s.mem_free_mib}MiB util={s.util_gpu_pct}% apps={len(s.compute_apps)}"
                for s in snaps
            )
            raise RuntimeError(f"No GPU satisfies memory.free >= {min_free_mib} MiB: {summary}")
        idle = [
            s
            for s in eligible
            if (not [a for a in s.compute_apps if not a.is_own_process])
            and s.util_gpu_pct <= 10
            and s.mem_used_mib <= 1500
        ]
        pool = idle if idle else (eligible if allow_shared_gpu else [])
        if not pool:
            summary = "; ".join(
                f"gpu{s.index}: free={s.mem_free_mib}MiB used={s.mem_used_mib}MiB "
                f"util={s.util_gpu_pct}% ext_apps={len([a for a in s.compute_apps if not a.is_own_process])}"
                for s in eligible
            )
            raise RuntimeError(
                "No strictly idle GPU available (pass --allow-shared-gpu only if co-residence is approved): "
                + summary
            )
        pool.sort(key=lambda s: (s.util_gpu_pct, -s.mem_free_mib, s.index))
        selected_idx = pool[0].index

    decision = admit_single_gpu_workload(
        requested_gpu=str(selected_idx),
        workload="vidu_s3",
        clip_dur_s=min(float(clip_dur_s), 18.0),
        allow_gpu_switch=False,
        allow_shared_gpu=bool(allow_shared_gpu),
        save_report_path=save_report_path,
    )
    return selected_idx, decision.to_dict()


def select_course_pages(plan: dict[str, Any], pages_arg: str) -> list[dict[str, Any]]:
    """Select requested course pages in display order, or auto-pick ~20-35s showcase subset."""
    all_pages = plan.get("pages") or []
    by_num = {int(pg["page"]): pg for pg in all_pages}
    raw = str(pages_arg or "").strip()
    if raw and raw.lower() != "auto":
        req_nums = [int(tok.strip()) for tok in raw.split(",") if tok.strip()]
        missing = [p for p in req_nums if p not in by_num]
        if missing:
            raise ValueError(f"Requested page(s) {missing} not in plan pages {sorted(by_num)[:20]}...")
        return [by_num[p] for p in req_nums]

    # Auto-pick up to 3 visually diverse pages totaling ~20-35s
    picked: list[dict[str, Any]] = []
    picked_nums: set[int] = set()
    total_s = 0.0
    preferred_styles = ("glow_underline", "spotlight_focus", "dual_compare")
    for want_style in preferred_styles:
        for pg in all_pages:
            pn = int(pg["page"])
            if pn in picked_nums:
                continue
            styles = {str(ev.get("cue_style", "")) for ev in (pg.get("events") or [])}
            dur = int(pg["frames"]) / float(FPS)
            if want_style in styles and total_s + dur <= 36.0:
                picked.append(pg)
                picked_nums.add(pn)
                total_s += dur
                break
    for pg in all_pages:
        if total_s >= 20.0 or len(picked) >= 4:
            break
        pn = int(pg["page"])
        if pn in picked_nums:
            continue
        dur = int(pg["frames"]) / float(FPS)
        if total_s + dur <= 36.0 or not picked:
            picked.append(pg)
            picked_nums.add(pn)
            total_s += dur
    picked.sort(key=lambda pg: int(pg["page"]))
    if not picked:
        raise ValueError("No pages available in sync_v2_plan.json")
    return picked


def render_clean_board_and_audio(
    plan: dict[str, Any],
    selected_pages: list[dict[str, Any]],
    out_dir: Path,
    cid: str,
    sync_root: Path,
) -> dict[str, Any]:
    """Render no_subtitle=True animated PPT video + exact sample-aligned 48 kHz WAV + shifted beats."""
    from render_sync_v2 import render_single_page_worker

    pages_dir = out_dir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)

    voice_wav = Path(str(plan.get("voice_wav") or ""))
    if not voice_wav.is_file():
        alt_wav = sync_root / "courses" / cid / "voice.wav"
        if alt_wav.is_file():
            voice_wav = alt_wav
        else:
            raise FileNotFoundError(f"Course voice.wav not found: {voice_wav}")

    with wave.open(str(voice_wav), "rb") as wf:
        if wf.getframerate() != SR or wf.getsampwidth() != 2 or wf.getnchannels() != 1:
            raise RuntimeError(
                f"Expected mono 16-bit {SR}Hz WAV for {voice_wav}, got "
                f"ch={wf.getnchannels()} sw={wf.getsampwidth()} sr={wf.getframerate()}"
            )
        full_pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)

    page_mp4s: list[Path] = []
    audio_chunks: list[np.ndarray] = []
    subtitle_beats: list[dict[str, Any]] = []
    page_timeline: list[dict[str, Any]] = []
    frame_cursor = 0

    for idx, pg in enumerate(selected_pages):
        pn = int(pg["page"])
        n_frames = int(pg["frames"])
        page_mp4 = pages_dir / f"p{pn:03d}_clean.mp4"
        res = render_single_page_worker(
            {
                "page_idx": idx,
                "total_pages": len(selected_pages),
                "page_data": pg,
                "out_mp4": str(page_mp4),
                "no_subtitle": True,
            }
        )
        page_mp4s.append(Path(res["out_mp4"]))

        # Extract exact sample-locked slice for this page from voice.wav
        src_start_f = int(pg.get("start_frame", round(float(pg.get("start_s", 0.0)) * FPS)))
        s0 = max(0, src_start_f * SAMPLES_PER_FRAME)
        need_samples = n_frames * SAMPLES_PER_FRAME
        seg = full_pcm[s0 : s0 + need_samples].copy()
        if len(seg) < need_samples:
            padded = np.zeros(need_samples, dtype=np.int16)
            padded[: len(seg)] = seg
            seg = padded
        fade = min(60, len(seg) // 8)
        if fade > 0:
            seg[:fade] = (seg[:fade] * np.linspace(0.0, 1.0, fade)).astype(np.int16)
            seg[-fade:] = (seg[-fade:] * np.linspace(1.0, 0.0, fade)).astype(np.int16)
        audio_chunks.append(seg)

        offset_s = frame_cursor / float(FPS)
        for b in pg.get("beats") or []:
            subtitle_beats.append(
                {
                    "page": pn,
                    "start": round(offset_s + float(b["start"]), 4),
                    "end": round(offset_s + float(b["end"]), 4),
                    "subtitle": str(b.get("subtitle", "")),
                }
            )

        shifted_events = []
        cue_styles: list[str] = []
        for ev in sorted(pg.get("events") or [], key=lambda x: float(x.get("on", 0.0))):
            st = str(ev.get("cue_style", "spotlight_focus"))
            if st not in cue_styles:
                cue_styles.append(st)
            shifted_events.append(
                {
                    "id": str(ev.get("id", "")),
                    "concept": str(ev.get("concept", "")),
                    "cue_style": st,
                    "on": round(offset_s + float(ev.get("on", 0.0)), 3),
                    "off": round(offset_s + float(ev.get("off", 0.0)), 3),
                    "box": list(ev.get("box", [0, 0, 100, 100])),
                    "has_magnifier": bool(ev.get("magnifier")),
                    "has_secondary_boxes": bool(ev.get("secondary_boxes")),
                }
            )

        page_timeline.append(
            {
                "page": pn,
                "png_path": str(pg.get("png_path", "")),
                "size": list(pg.get("size", [1920, 1080])),
                "demo_start_frame": frame_cursor,
                "demo_end_frame": frame_cursor + n_frames,
                "demo_start_s": round(offset_s, 4),
                "demo_end_s": round((frame_cursor + n_frames) / float(FPS), 4),
                "frames": n_frames,
                "cue_styles": cue_styles,
                "events": shifted_events,
            }
        )
        frame_cursor += n_frames

    # Concatenate per-page clean MP4s into board_animated.mp4
    concat_txt = out_dir / "concat_board.txt"
    concat_txt.write_text("\n".join(f"file '{p}'" for p in page_mp4s) + "\n", encoding="utf-8")
    board_animated_mp4 = out_dir / "board_animated.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
            "-c:v",
            "copy",
            "-movflags",
            "+faststart",
            str(board_animated_mp4),
        ],
        check=True,
        timeout=180,
    )

    # Save frame 0 of board_animated.mp4 as clean fallback board_png
    board_first_png = out_dir / "board_first_frame.png"
    cap = cv2.VideoCapture(str(board_animated_mp4))
    ok, first_bgr = cap.read()
    cap.release()
    if ok and first_bgr is not None:
        cv2.imwrite(str(board_first_png), first_bgr)
    else:
        src_png = Path(str(selected_pages[0].get("png_path", "")))
        if src_png.is_file():
            img = cv2.imread(str(src_png))
            if img is not None:
                cv2.imwrite(str(board_first_png), img)

    # Write exact sample-aligned 48 kHz studio_audio.wav
    studio_pcm = np.concatenate(audio_chunks) if audio_chunks else np.zeros(0, dtype=np.int16)
    studio_audio_wav = out_dir / "studio_audio.wav"
    with wave.open(str(studio_audio_wav), "wb") as wf:
        wf.setparams((1, 2, SR, 0, "NONE", ""))
        wf.writeframes(studio_pcm.tobytes())

    return {
        "board_animated_mp4": board_animated_mp4,
        "board_first_png": board_first_png,
        "studio_audio_wav": studio_audio_wav,
        "total_frames": frame_cursor,
        "duration_s": round(frame_cursor / float(FPS), 4),
        "subtitle_beats": subtitle_beats,
        "page_timeline": page_timeline,
    }


def _box_to_focus_cell(box: list[float], slide_size: list[int]) -> str:
    sw = max(1.0, float(slide_size[0]))
    sh = max(1.0, float(slide_size[1]))
    cx = ((float(box[0]) + float(box[2])) * 0.5) / sw
    cy = ((float(box[1]) + float(box[3])) * 0.5) / sh
    row_idx = max(0, min(5, int(cy * 6.0)))
    col_idx = max(1, min(6, int(cx * 6.0) + 1))
    return f"{'ABCDEF'[row_idx]}{col_idx}"


def build_synced_gesture_clip(
    cid: str,
    page_timeline: list[dict[str, Any]],
    total_dur_s: float,
) -> Any:
    """Build calm, camera-locked GestureClip phrases synced to selected pages and visual cues."""
    from smartcourse.agents.gesture_embodiment import GestureClip
    from smartcourse.runtime.embodiment_guard import enforce_vidu_physical_constraints

    first_ev = (page_timeline[0].get("events") or [None])[0] if page_timeline else None
    focus_cell = (
        _box_to_focus_cell(first_ev["box"], page_timeline[0]["size"])
        if first_ev is not None
        else "C3"
    )

    # Keep <= 4 macro phrases (EmbodimentGuard splits any >4.6s phrase into smooth sub-phrases)
    t_open = min(4.2, max(3.0, total_dur_s * 0.16))
    t_close = min(4.2, max(2.8, total_dur_s * 0.16))
    t_mid = max(3.0, total_dur_s - t_open - t_close)

    if len(page_timeline) >= 3:
        split_pt = page_timeline[1]["demo_end_s"]
        d1 = max(2.8, min(t_mid - 2.8, split_pt - t_open))
        d2 = max(2.8, t_mid - d1)
        raw_phrases = [
            {
                "dur_s": round(t_open, 2),
                "style": 5,
                "prompt": (
                    "The female lecturer stands warmly facing the camera with steady, focused eye contact, "
                    "gives a calm welcoming smile, and smoothly extends her right open palm outward toward "
                    "her right (viewer's left) as the large lecture screen powers on and illuminates."
                ),
            },
            {
                "dur_s": round(d1, 2),
                "style": 3,
                "prompt": (
                    "The female lecturer maintains steady, warm eye contact directly with the camera while "
                    "smoothly guiding her right open palm at chest height toward her right (viewer's left) "
                    "to highlight the illuminated cue on the lecture screen, speaking clearly with calm posture."
                ),
            },
            {
                "dur_s": round(d2, 2),
                "style": 2,
                "prompt": (
                    "The female lecturer keeps steady, natural eye contact directly with the camera while "
                    "making a composed open-hand explanatory gesture and gently indicating her right "
                    "(viewer's left) toward the comparison callout and magnifier on the screen."
                ),
            },
            {
                "dur_s": round(t_close, 2),
                "style": 0,
                "prompt": (
                    "The female lecturer maintains calm, steady eye contact directly with the camera, "
                    "nods gently while concluding the explanation, and smoothly lowers both arms down to "
                    "her sides with balanced, relaxed posture."
                ),
            },
        ]
    elif len(page_timeline) == 2:
        raw_phrases = [
            {
                "dur_s": round(t_open, 2),
                "style": 5,
                "prompt": (
                    "The female lecturer stands warmly facing the camera with steady, focused eye contact, "
                    "gives a calm welcoming smile, and smoothly extends her right open palm outward toward "
                    "her right (viewer's left) as the lecture screen powers on."
                ),
            },
            {
                "dur_s": round(t_mid, 2),
                "style": 3,
                "prompt": (
                    "The female lecturer maintains steady, warm eye contact directly with the camera while "
                    "smoothly gesturing with her right open palm toward her right (viewer's left) to guide "
                    "attention across the animated visual cues on the screen."
                ),
            },
            {
                "dur_s": round(t_close, 2),
                "style": 0,
                "prompt": (
                    "The female lecturer maintains calm, steady eye contact directly with the camera, "
                    "nods gently while finishing the point, and lowers both arms smoothly to her sides."
                ),
            },
        ]
    else:
        raw_phrases = [
            {
                "dur_s": round(total_dur_s * 0.55, 2),
                "style": 5,
                "prompt": (
                    "The female lecturer stands warmly facing the camera with steady, focused eye contact "
                    "and smoothly extends her right open palm outward toward her right (viewer's left) "
                    "as the animated presentation slide illuminates on the screen."
                ),
            },
            {
                "dur_s": round(total_dur_s * 0.45, 2),
                "style": 2,
                "prompt": (
                    "The female lecturer keeps calm, steady eye contact directly with the camera, "
                    "makes a gentle explanatory hand motion, and lowers both arms smoothly to her sides."
                ),
            },
        ]

    # Normalize exact sum on the <=4 macro phrases so render_vidu_clip's single EmbodimentGuard pass
    # preserves every page-synced macro phrase before splitting into <=4.6s motion windows.
    acc = 0.0
    for i, ph in enumerate(raw_phrases):
        if i == len(raw_phrases) - 1:
            ph["dur_s"] = round(max(1.0, total_dur_s - acc), 2)
        else:
            ph["dur_s"] = round(float(ph["dur_s"]), 2)
            acc += ph["dur_s"]

    guard_rep = enforce_vidu_physical_constraints(
        raw_phrases,
        total_dur_s=total_dur_s,
        screen_side="viewer_left",
        lecturer_gender="female",
    )
    if not guard_rep.passed:
        raise RuntimeError(f"EmbodimentGuard rejected studio gesture phrases: {guard_rep.violations}")

    return GestureClip(
        seg_id=f"c{cid}_studio_animated",
        focus_cell=focus_cell,
        gaze_target="camera",
        total_dur_s=round(total_dur_s, 2),
        action_phrases=raw_phrases,
    )


def burn_subtitles_and_mux_master(
    vidu_studio_mp4: Path,
    studio_audio_wav: Path,
    subtitle_beats: list[dict[str, Any]],
    total_frames: int,
    out_master_mp4: Path,
    anchor_x_frac: float,
    screen_side: str,
) -> dict[str, Any]:
    """Align Vidu studio stream to exact total_frames, measure motion/gaze, burn bottom subtitles, and mux WAV."""
    from smartcourse.renderers.avatar_vidu import (
        active_studio_subtitle,
        compute_person_motion_score,
        draw_studio_subtitle_ribbon,
    )
    from smartcourse.runtime.embodiment_guard import compute_avatar_gaze_stability

    cap = cv2.VideoCapture(str(vidu_studio_mp4))
    frames_bgr: list[np.ndarray] = []
    while True:
        ok, fr = cap.read()
        if not ok or fr is None:
            break
        if fr.shape[1] != OUT_W or fr.shape[0] != OUT_H:
            fr = cv2.resize(fr, (OUT_W, OUT_H), interpolation=cv2.INTER_AREA)
        frames_bgr.append(fr)
    cap.release()
    if not frames_bgr:
        raise RuntimeError(f"No frames decoded from Vidu studio MP4: {vidu_studio_mp4}")

    raw_frame_count = len(frames_bgr)
    trimmed_tail_frames = 0
    padded_tail_frames = 0
    if len(frames_bgr) > total_frames:
        trimmed_tail_frames = len(frames_bgr) - total_frames
        frames_bgr = frames_bgr[:total_frames]
    elif len(frames_bgr) < total_frames:
        padded_tail_frames = total_frames - len(frames_bgr)
        last_fr = frames_bgr[-1]
        for _ in range(padded_tail_frames):
            frames_bgr.append(last_fr.copy())

    # Measure motion & gaze stability on aligned studio frames prior to subtitle overlay
    motion_score = compute_person_motion_score(
        frames_bgr,
        fps=FPS,
        lecturer_anchor_x_frac=anchor_x_frac,
    )
    gaze_stability = compute_avatar_gaze_stability(
        frames_bgr,
        fps=FPS,
        lecturer_anchor_x_frac=anchor_x_frac,
        screen_side=screen_side,
    )

    out_master_mp4.parent.mkdir(parents=True, exist_ok=True)
    ff_cmd = [
        "ffmpeg",
        "-nostdin",
        "-y",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{OUT_W}x{OUT_H}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-i",
        str(studio_audio_wav),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        str(SR),
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(out_master_mp4),
    ]
    ff = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert ff.stdin is not None
    for fi, fr_bgr in enumerate(frames_bgr):
        t_sec = fi / float(FPS)
        sub_txt, sub_a = active_studio_subtitle(t_sec, subtitle_beats)
        if sub_txt and sub_a > 0.02:
            draw_studio_subtitle_ribbon(
                fr_bgr,
                sub_txt,
                alpha=sub_a,
                is_bgr=True,
                band_top=SUBTITLE_BAND_TOP,
                band_bottom=SUBTITLE_BAND_BOTTOM,
            )
        ff.stdin.write(fr_bgr.tobytes())
    ff.stdin.close()
    err = ff.stderr.read().decode("utf-8", errors="replace") if ff.stderr else ""
    if ff.wait(timeout=300) != 0:
        raise RuntimeError(f"Final studio master mux failed: {err[:600]}")

    return {
        "vidu_raw_frames": raw_frame_count,
        "final_frames": len(frames_bgr),
        "trimmed_tail_frames": trimmed_tail_frames,
        "padded_tail_frames": padded_tail_frames,
        "motion_score": motion_score,
        "gaze_stability": gaze_stability,
    }


def ffprobe_master(mp4_path: Path) -> dict[str, Any]:
    """Run ffprobe on master MP4 and return structured video/audio stream telemetry."""
    pr = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,pix_fmt,width,height,nb_frames,r_frame_rate,avg_frame_rate,sample_rate,channels,duration",
            "-of",
            "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    data = json.loads(pr.stdout)
    vst = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    ast = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    vdur = float(vst.get("duration") or data.get("format", {}).get("duration") or 0.0)
    adur = float(ast.get("duration") or 0.0)
    return {
        "width": int(vst.get("width") or 0),
        "height": int(vst.get("height") or 0),
        "video_codec": str(vst.get("codec_name") or ""),
        "pix_fmt": str(vst.get("pix_fmt") or ""),
        "r_frame_rate": str(vst.get("r_frame_rate") or ""),
        "nb_frames": int(vst.get("nb_frames") or 0),
        "audio_codec": str(ast.get("codec_name") or ""),
        "sample_rate": int(ast.get("sample_rate") or 0),
        "channels": int(ast.get("channels") or 0),
        "video_dur_s": round(vdur, 4),
        "audio_dur_s": round(adur, 4),
        "av_stream_diff_ms": round(abs(vdur - adur) * 1000.0, 2),
        "size_mb": round(int(data.get("format", {}).get("size") or 0) / (1024 * 1024), 2),
    }


def verify_full_decode(mp4_path: Path) -> tuple[bool, str]:
    """Run strict full-stream ffmpeg -xerror decode verification."""
    pr = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(mp4_path), "-f", "null", "-"],
        capture_output=True,
        text=True,
        timeout=240,
    )
    return pr.returncode == 0, pr.stderr.strip()[:500]


def _pick_6_qa_timestamps(page_timeline: list[dict[str, Any]], total_frames: int) -> list[tuple[int, str]]:
    """Choose 6 informative timestamps: TV boot-in + cue midpoints across selected pages + closing pose."""
    max_fi = max(0, total_frames - 1)
    picks: list[tuple[int, str]] = []

    # 1. TV power-on transition frame (~1.9s)
    fi_boot = min(max_fi, int(round(1.90 * FPS)))
    picks.append((fi_boot, "TV Power-On Boot"))

    # 2..5. Pick cue midpoints spanning every selected page (prioritizing dual_compare / magnifier / glow_underline)
    cue_candidates: list[tuple[int, int, str]] = []
    for pt in page_timeline:
        pn = int(pt["page"])
        evs = pt.get("events") or []
        if evs:
            # Prefer highest-signal visual cue on each page, then remaining cues
            ranked = sorted(
                evs,
                key=lambda e: (
                    0
                    if (e.get("cue_style") == "dual_compare" or e.get("has_magnifier"))
                    else (1 if e.get("cue_style") == "glow_underline" else 2),
                    float(e.get("on", 0.0)),
                ),
            )
            for rank_i, ev in enumerate(ranked):
                mid_t = (float(ev["on"]) + float(ev["off"])) * 0.5
                if mid_t < 2.6:
                    mid_t = min(float(ev["off"]) - 0.15, max(mid_t, 3.2))
                fi = max(0, min(max_fi, int(round(mid_t * FPS))))
                label = f"p{pn} · {ev.get('cue_style', 'cue')}"
                if ev.get("has_magnifier"):
                    label += "+mag"
                cue_candidates.append((rank_i, fi, label))
        else:
            mid_t = (float(pt["demo_start_s"]) + float(pt["demo_end_s"])) * 0.5
            cue_candidates.append((1, max(0, min(max_fi, int(round(mid_t * FPS)))), f"p{pn} · slide"))

    cue_candidates.sort(key=lambda item: (item[0], item[1]))
    used_frames = {fi_boot}
    for _, fi, label in cue_candidates:
        if len(picks) >= 5:
            break
        if all(abs(fi - u) >= FPS for u in used_frames):
            picks.append((fi, label))
            used_frames.add(fi)

    # Fill any remaining slots evenly across timeline
    for frac in (0.22, 0.42, 0.62, 0.78, 0.90):
        if len(picks) >= 6:
            break
        fi = min(max_fi, int(round(frac * max_fi)))
        if all(abs(fi - u) >= max(8, FPS // 2) for u in used_frames):
            picks.append((fi, f"t={fi / float(FPS):.1f}s"))
            used_frames.add(fi)

    # Ensure exactly 6 entries sorted chronologically
    while len(picks) < 6:
        fi = min(max_fi, int(round((len(picks) / 6.0) * max_fi)))
        picks.append((fi, f"t={fi / float(FPS):.1f}s"))
    picks = sorted(picks[:6], key=lambda item: item[0])
    return picks


def export_qa_6frames_sheet(
    master_mp4: Path,
    out_jpg: Path,
    *,
    cid: str,
    course_title: str,
    page_timeline: list[dict[str, Any]],
    total_frames: int,
    probe: dict[str, Any],
    decode_ok: bool,
    motion_score: dict[str, Any],
    gaze_stability: dict[str, Any],
) -> list[dict[str, Any]]:
    """Export an exact 1920x1080 6-frame visual QA contact sheet (3x2 distortion-free 16:9 tiles)."""
    from smartcourse.contracts.pptx_theme import pick_cjk_font

    picks = _pick_6_qa_timestamps(page_timeline, total_frames)
    cap = cv2.VideoCapture(str(master_mp4))
    extracted: list[tuple[int, str, np.ndarray]] = []
    for fi, label in picks:
        cap.set(cv2.CAP_PROP_POS_FRAMES, float(fi))
        ok, fr_bgr = cap.read()
        if not ok or fr_bgr is None:
            fr_bgr = np.zeros((OUT_H, OUT_W, 3), dtype=np.uint8)
        extracted.append((fi, label, cv2.cvtColor(fr_bgr, cv2.COLOR_BGR2RGB)))
    cap.release()

    sheet = Image.new("RGB", (OUT_W, OUT_H), (12, 18, 30))
    dr = ImageDraw.Draw(sheet)
    f_title = pick_cjk_font(26, bold=True)
    f_meta = pick_cjk_font(18, bold=False)
    f_cap = pick_cjk_font(17, bold=True)

    pages_str = ",".join(str(pt["page"]) for pt in page_timeline)
    dr.rectangle((0, 0, OUT_W, 74), fill=(18, 28, 46))
    dr.text(
        (24, 14),
        f"SmartCourse Vidu S3 Animated Studio QA | Course c{cid} ({course_title[:24]}) | Pages [{pages_str}]",
        font=f_title,
        fill=(241, 245, 249),
    )
    dr.text(
        (24, 46),
        (
            f"{probe['width']}x{probe['height']} @ {probe['r_frame_rate']} ({probe['pix_fmt']}) | "
            f"dur={probe['video_dur_s']:.2f}s | AV diff={probe['av_stream_diff_ms']:.2f}ms | "
            f"xerror={'PASS' if decode_ok else 'FAIL'} | motion={motion_score.get('mean_diff', 0.0)} | "
            f"gaze_stable={gaze_stability.get('gaze_stable')}"
        ),
        font=f_meta,
        fill=(148, 197, 248),
    )

    tile_w, tile_h = 616, 346
    cap_h = 38
    gap_x = 24
    margin_x = (OUT_W - 3 * tile_w - 2 * gap_x) // 2
    row_ys = (94, 514)

    sampled_meta: list[dict[str, Any]] = []
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
    for idx, (fi, label, rgb) in enumerate(extracted):
        r = idx // 3
        c = idx % 3
        x0 = margin_x + c * (tile_w + gap_x)
        y0 = row_ys[r]
        tile_im = Image.fromarray(rgb).resize((tile_w, tile_h), resample=resample)
        sheet.paste(tile_im, (x0, y0))
        dr.rectangle((x0, y0, x0 + tile_w - 1, y0 + tile_h - 1), outline=(56, 189, 248), width=2)
        dr.rectangle((x0, y0 + tile_h, x0 + tile_w - 1, y0 + tile_h + cap_h), fill=(22, 34, 54))
        t_s = fi / float(FPS)
        dr.text(
            (x0 + 12, y0 + tile_h + 9),
            f"#{idx + 1}  t={t_s:05.2f}s (f={fi})  |  {label}",
            font=f_cap,
            fill=(226, 232, 240),
        )
        sampled_meta.append({"slot": idx + 1, "frame": fi, "time_s": round(t_s, 3), "label": label})

    # Footer bar with concise page cue breakdown
    dr.rectangle((0, 932, OUT_W, OUT_H), fill=(18, 28, 46))
    cue_summary = "   |   ".join(
        f"p{pt['page']} [{pt['demo_start_s']:.1f}s-{pt['demo_end_s']:.1f}s]: {','.join(pt['cue_styles']) or 'slide'}"
        for pt in page_timeline
    )
    dr.text((24, 954), f"Animated Board Timeline: {cue_summary[:130]}", font=f_meta, fill=(203, 213, 225))
    dr.text(
        (24, 992),
        (
            f"Audio: {probe['audio_codec']} {probe['sample_rate']}Hz {probe['channels']}ch ({probe['audio_dur_s']:.3f}s) | "
            f"Frames: {probe['nb_frames']}/{total_frames} | Size: {probe['size_mb']} MB | "
            f"Head X std: {gaze_stability.get('head_x_std_px', 0.0)}px | "
            f"Gaze dir: {gaze_stability.get('gaze_direction', 'unknown')}"
        ),
        font=f_meta,
        fill=(148, 163, 184),
    )

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out_jpg), format="JPEG", quality=94)
    return sampled_meta


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Render single-GPU Volcano Vidu S3 studio broadcast demo with live animated Sync-v2 PPT screen."
    )
    ap.add_argument("--cid", default="06", help="Course ID in sync_v2_unseen8/courses/{cid} (default: 06)")
    ap.add_argument(
        "--pages",
        default="1,3,8",
        help="Comma-separated page numbers from sync_v2_plan.json (default: 1,3,8; use 'auto' to auto-select)",
    )
    ap.add_argument("--sync-root", default=str(SYNC_V2_ROOT), help="Path to sync_v2_unseen8 directory")
    ap.add_argument("--base-dir", default="", help="Optional Vidu $D base directory override")
    ap.add_argument("--smartcourse-src", default="", help="Optional smartcourse/src directory override")
    ap.add_argument("--out-dir", default="", help="Optional output directory under persistent storage")
    ap.add_argument("--gpu", default="", help="Optional explicit H20 GPU index (default: auto-pick free GPU)")
    ap.add_argument("--min-free-mib", type=int, default=45000, help="Minimum free VRAM MiB required (default: 45000)")
    ap.add_argument("--allow-shared-gpu", action="store_true", help="Allow co-resident GPU if headroom passes gpu_guard")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    t0 = time.time()
    args = parse_args(argv)
    cid = str(args.cid).strip().zfill(2)
    sync_root = Path(args.sync_root)

    sc_src = _bootstrap_smartcourse_path(args.smartcourse_src)
    if sc_src is None:
        raise ImportError("Could not locate smartcourse/src containing smartcourse.renderers.avatar_vidu")

    base_dir = resolve_vidu_base_dir(args.base_dir)
    assets = validate_vidu_assets(base_dir)

    demo_root = sync_root / "studio_vidu_demo"
    tmp_dir = demo_root / "tmp"
    cache_dir = demo_root / "cache"
    configure_persistent_runtime_env(tmp_dir, cache_dir, base_dir)
    configure_linux_cjk_fonts(base_dir)

    # Step (a): Read sync_v2_plan.json for selected pages
    plan_path = sync_root / "courses" / cid / "sync_v2_plan.json"
    if not plan_path.is_file():
        raise FileNotFoundError(f"Missing course plan: {plan_path}")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    course_title = str(plan.get("title") or f"课程 {cid}")
    selected_pages = select_course_pages(plan, args.pages)
    selected_page_nums = [int(pg["page"]) for pg in selected_pages]

    out_dir = (
        Path(args.out_dir)
        if args.out_dir.strip()
        else (demo_root / f"c{cid}_p{'_'.join(str(p) for p in selected_page_nums)}")
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    vidu_tmp_dir = out_dir / "vidu_tmp"
    vidu_tmp_dir.mkdir(parents=True, exist_ok=True)

    print(
        f"[STEP A] Course c{cid} ({course_title}) | pages={selected_page_nums} | base_dir={base_dir}",
        flush=True,
    )

    # Step (b): Render clean no_subtitle=True animated PPT + exact 48 kHz WAV slice + shifted subtitle_beats
    board_bundle = render_clean_board_and_audio(plan, selected_pages, out_dir, cid, sync_root)
    total_frames = int(board_bundle["total_frames"])
    duration_s = float(board_bundle["duration_s"])
    subtitle_beats = board_bundle["subtitle_beats"]
    page_timeline = board_bundle["page_timeline"]
    board_animated_mp4: Path = board_bundle["board_animated_mp4"]
    board_first_png: Path = board_bundle["board_first_png"]
    studio_audio_wav: Path = board_bundle["studio_audio_wav"]

    (out_dir / "subtitle_beats.json").write_text(
        json.dumps(subtitle_beats, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        f"[STEP B] board_animated.mp4 ready | frames={total_frames} ({duration_s:.2f}s) | "
        f"beats={len(subtitle_beats)} | wav={studio_audio_wav.name}",
        flush=True,
    )

    # Step (c): Acquire single-GPU lock, pick ONE free H20 GPU, build cue-synced GestureClip
    from smartcourse.contracts.studio_profile import load_studio_profile
    from smartcourse.renderers.avatar_vidu import render_vidu_clip
    from visual_cue_engine import detect_slide_palette

    lock_fh = acquire_single_gpu_lock(tmp_dir / "vidu_single_gpu.lock")
    try:
        selected_gpu, gpu_admission = select_single_h20_gpu(
            min_free_mib=int(args.min_free_mib),
            clip_dur_s=duration_s,
            requested_gpu=args.gpu,
            allow_shared_gpu=bool(args.allow_shared_gpu),
            save_report_path=out_dir / "gpu_admission.json",
        )
        gesture_clip = build_synced_gesture_clip(cid, page_timeline, duration_s)
        print(
            f"[STEP C] Selected single GPU {selected_gpu} | gesture_phrases={len(gesture_clip.action_phrases)} | "
            f"focus_cell={gesture_clip.focus_cell}",
            flush=True,
        )

        # Load studio stage geometry & primary TV palette
        studio_profile = load_studio_profile(
            None,
            sc_root=sc_src.parent,
            base_dir=base_dir,
        )
        first_slide_bgr = cv2.imread(str(board_first_png))
        tv_primary_rgb = (
            detect_slide_palette(first_slide_bgr).primary_rgb
            if first_slide_bgr is not None
            else (0, 102, 179)
        )

        # Step (d): Render single-GPU Vidu S3 + RVM full-body studio with live animated PPT TV
        vidu_raw_studio_mp4 = out_dir / "vidu_studio_animated_nosub.mp4"
        vidu_res = render_vidu_clip(
            gesture_clip=gesture_clip,
            wav_path=studio_audio_wav,
            board_png=board_first_png,
            out_mp4=vidu_raw_studio_mp4,
            worker_script=str(assets["vidu_bin"]),
            runtime_tmp_dir=vidu_tmp_dir,
            cache_dir=cache_dir,
            gpu_ids=str(selected_gpu),
            fps=FPS,
            req_id=int(cid) * 100 + 1,
            tv_power_on=True,
            tv_standby_label=f"智课工坊 · 正在启动《{course_title[:16]}》",
            tv_standby_badge="SmartCourse",
            tv_primary_rgb=tv_primary_rgb,
            studio_profile=studio_profile,
            allow_shared_gpu=bool(args.allow_shared_gpu),
            board_video_mp4=board_animated_mp4,
            board_video_start_frame=0,
            subtitle_beats=None,
        )
        if not vidu_res.get("ok"):
            raise RuntimeError(f"render_vidu_clip failed: {vidu_res.get('error', 'unknown error')}")
        print(
            f"[STEP D] Vidu S3 studio composite done | chunks={vidu_res.get('chunks_rendered')} | "
            f"frames={vidu_res.get('frames')}",
            flush=True,
        )
    finally:
        try:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        finally:
            lock_fh.close()

    # Step (e): Frame-exact alignment + full-screen bottom broadcast subtitles (y=1004..1074) + exact WAV mux
    master_mp4 = out_dir / "studio_vidu_animated_master.mp4"
    anchor_x_frac = float(studio_profile.lecturer_anchor_x) / float(OUT_W)
    mux_meta = burn_subtitles_and_mux_master(
        vidu_studio_mp4=vidu_raw_studio_mp4,
        studio_audio_wav=studio_audio_wav,
        subtitle_beats=subtitle_beats,
        total_frames=total_frames,
        out_master_mp4=master_mp4,
        anchor_x_frac=anchor_x_frac,
        screen_side=studio_profile.screen_side,
    )
    print(
        f"[STEP E] Master muxed: {master_mp4} | frames={mux_meta['final_frames']} "
        f"(raw={mux_meta['vidu_raw_frames']}, trim={mux_meta['trimmed_tail_frames']}, pad={mux_meta['padded_tail_frames']})",
        flush=True,
    )

    # Step (f): Verify ffprobe, ffmpeg -xerror decode, AV sync, motion, gaze + export 6-frame QA JPG & report
    probe = ffprobe_master(master_mp4)
    decode_ok, decode_err = verify_full_decode(master_mp4)
    motion_score = mux_meta["motion_score"]
    gaze_stability = mux_meta["gaze_stability"]

    qa_jpg = out_dir / "studio_vidu_qa_6frames.jpg"
    qa_samples = export_qa_6frames_sheet(
        master_mp4=master_mp4,
        out_jpg=qa_jpg,
        cid=cid,
        course_title=course_title,
        page_timeline=page_timeline,
        total_frames=total_frames,
        probe=probe,
        decode_ok=decode_ok,
        motion_score=motion_score,
        gaze_stability=gaze_stability,
    )

    checks = {
        "resolution_1080p": (probe["width"] == OUT_W and probe["height"] == OUT_H),
        "fps_24": (probe["r_frame_rate"] == "24/1"),
        "pix_fmt_yuv420p": (probe["pix_fmt"] == "yuv420p"),
        "audio_aac_48k": (probe["audio_codec"] == "aac" and probe["sample_rate"] == SR),
        "frame_count_exact": (probe["nb_frames"] == total_frames),
        "av_stream_diff_le_41_67ms": (probe["av_stream_diff_ms"] <= MAX_AV_STREAM_DIFF_MS),
        "ffmpeg_xerror_decode_ok": bool(decode_ok),
        "motion_active": (float(motion_score.get("mean_diff", 0.0)) > 0.25),
        "gaze_stable": bool(gaze_stability.get("gaze_stable", False)),
        "qa_contact_sheet_exists": qa_jpg.is_file(),
    }
    passed = all(checks.values())

    report = {
        "passed": passed,
        "cid": cid,
        "course_title": course_title,
        "selected_pages": selected_page_nums,
        "total_frames": total_frames,
        "duration_s": duration_s,
        "gpu_used": selected_gpu,
        "gpu_admission": gpu_admission,
        "base_dir": str(base_dir),
        "paths": {
            "board_animated_mp4": str(board_animated_mp4),
            "studio_audio_wav": str(studio_audio_wav),
            "vidu_raw_studio_mp4": str(vidu_raw_studio_mp4),
            "master_mp4": str(master_mp4),
            "qa_6frames_jpg": str(qa_jpg),
        },
        "ffprobe": probe,
        "decode_ok": decode_ok,
        "decode_error": decode_err,
        "av_stream_diff_ms": probe["av_stream_diff_ms"],
        "motion_score": motion_score,
        "gaze_stability": gaze_stability,
        "frame_alignment": {
            "vidu_raw_frames": mux_meta["vidu_raw_frames"],
            "final_frames": mux_meta["final_frames"],
            "trimmed_tail_frames": mux_meta["trimmed_tail_frames"],
            "padded_tail_frames": mux_meta["padded_tail_frames"],
        },
        "checks": checks,
        "qa_6frames_samples": qa_samples,
        "page_timeline": page_timeline,
        "subtitle_beats_count": len(subtitle_beats),
        "vidu_result": vidu_res,
        "elapsed_s": round(time.time() - t0, 2),
    }
    report_path = out_dir / "studio_vidu_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[STEP F] passed={passed} | av_diff={probe['av_stream_diff_ms']}ms | "
        f"decode_ok={decode_ok} | motion={motion_score.get('mean_diff')} | "
        f"gaze_stable={gaze_stability.get('gaze_stable')} | report={report_path}",
        flush=True,
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
