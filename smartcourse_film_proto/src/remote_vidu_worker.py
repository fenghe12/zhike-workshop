#!/usr/bin/env python3
"""Remote single-GPU Vidu S3 Avatar + Pluggable Matting worker (persistent cache, auto-chunking >18s).

Supports 3 interchangeable matting backends selectable via `--matte-backend` (or per-job `matte_backend`):
- ``rvm``               : Legacy RVM ResNet50 (0.4x -> 576x1008; fastest)
- ``birefnet``          : BiRefNet-matting (1024x1024 -> native 768x1344)
- ``birefnet_vitmatte`` : BiRefNet-matting auto-trimap + ViTMatte-Small (native 768x1344; best quality)

Also supports standalone re-matting of any existing raw Vidu MP4 (`--rematte-input`).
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
import torch

# Allow importing sibling matting_backends.py
sys.path.insert(0, str(Path(__file__).resolve().parent))
from matting_backends import BaseVideoMattingBackend, VALID_BACKENDS, create_matting_backend

FH_ROOT = Path("/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh")
LIVE_ROOT = FH_ROOT / "smartcourse_qwen4_live_20261227"
ASSETS_ROOT = LIVE_ROOT / "assets_bundle"
VIDU_BIN = ASSETS_ROOT / "build/build-sm90-u22/bin/vidu_generate_pipe_v4"
VIDU_MODEL = ASSETS_ROOT / "models/locraftapp/vidu-s3-avatar-mini-int4"
TEACHER_IMG = ASSETS_ROOT / "assets/m4-avatar/studio_v3/hd_proto/teacher_a_vertical_hd.jpg"

MAX_CHUNK_S = 17.5
FPS = 24


def slice_wav(src: Path, dst: Path, t0: float, t1: float) -> None:
    with wave.open(str(src), "rb") as wf:
        params = wf.getparams()
        raw = wf.readframes(wf.getnframes())
    sr = params.framerate
    bpf = params.nchannels * params.sampwidth
    f0 = max(0, int(round(t0 * sr)))
    f1 = max(f0 + sr, int(math.ceil((t1 + 0.15) * sr)))
    data = raw[f0 * bpf : f1 * bpf]
    need = (f1 - f0) * bpf
    if len(data) < need:
        data = data + bytes(need - len(data))
    with wave.open(str(dst), "wb") as wf:
        wf.setparams(params)
        wf.writeframes(data)


def normalize_prompt_timeline(tl: list[dict[str, Any]], t0: float, t1: float) -> list[dict[str, Any]]:
    """Slice [t0, t1] and enforce strictly gap-free, 0.5s-aligned, >=1.0s contiguous segments for Vidu S3."""
    cdur = round(max(1.0, t1 - t0), 1)
    src = [dict(x) for x in tl]
    for i in range(len(src) - 1):
        mid = (float(src[i]["end"]) + float(src[i + 1]["start"])) * 0.5
        src[i]["end"] = mid
        src[i + 1]["start"] = mid
    if src:
        src[0]["start"] = min(0.0, float(src[0]["start"]))
        src[-1]["end"] = max(t1, float(src[-1]["end"]))

    out: list[dict[str, Any]] = []
    for item in src:
        s = max(t0, float(item["start"]))
        e = min(t1, float(item["end"]))
        if e <= s + 0.05:
            continue
        out.append({"start": round((s - t0) * 2.0) / 2.0, "end": round((e - t0) * 2.0) / 2.0, "prompt": item["prompt"]})

    if not out:
        return [{"start": 0.0, "end": cdur, "prompt": tl[0]["prompt"]}]

    out[0]["start"] = 0.0
    out[-1]["end"] = cdur
    merged: list[dict[str, Any]] = []
    for seg in out:
        if merged:
            seg["start"] = merged[-1]["end"]
        if seg["end"] - seg["start"] < 1.0:
            if merged:
                merged[-1]["end"] = seg["end"]
            else:
                merged.append(seg)
        else:
            if merged and (merged[-1]["end"] - merged[-1]["start"]) < 1.0:
                seg["start"] = merged[-1]["start"]
                merged[-1] = seg
            else:
                merged.append(seg)
    merged[0]["start"] = 0.0
    merged[-1]["end"] = cdur
    for k in range(len(merged) - 1):
        merged[k + 1]["start"] = merged[k]["end"]
    return [m for m in merged if m["end"] > m["start"] + 0.01] or [{"start": 0.0, "end": cdur, "prompt": tl[0]["prompt"]}]


def run_vidu_chunk(
    wav_path: Path,
    prompt_file: Path,
    dur_s: float,
    out_raw: Path,
    gpu_str: str,
    tmp_dir: Path,
    cache_dir: Path,
    init_image: Path | None = None,
) -> None:
    for p in out_raw.parent.glob(f"{out_raw.stem}.*"):
        p.unlink(missing_ok=True)
    env = os.environ.copy()
    env.pop("LOCAVATAR_PIPELINE_GPUS", None)
    env.pop("VIDU_LIVE_PIPE", None)
    env.pop("LD_LIBRARY_PATH", None)
    env.update(
        {
            "CUDA_VISIBLE_DEVICES": gpu_str,
            "TMPDIR": str(tmp_dir),
            "TEMP": str(tmp_dir),
            "TMP": str(tmp_dir),
            "XDG_CACHE_HOME": str(cache_dir / "xdg"),
            "CUDA_CACHE_PATH": str(cache_dir / "nv_compute_cache"),
        }
    )
    img_arg = init_image if (init_image is not None and init_image.is_file()) else TEACHER_IMG
    cmd = [
        str(VIDU_BIN),
        "--no-pipeline",
        "--model-root", str(VIDU_MODEL),
        "--image", str(img_arg),
        "--audio", str(wav_path),
        "--duration", f"{dur_s:.1f}",
        "--exact-duration",
        "--avatar-size", "768", "1344",
        "--sage-attention", "all",
        "--prompt-file", str(prompt_file),
        "--output", str(out_raw),
    ]
    pr = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=960)
    if pr.returncode != 0 or not out_raw.is_file():
        raise RuntimeError(f"Vidu failed rc={pr.returncode}: {(pr.stderr or pr.stdout)[-1200:]}")


def _extract_last_frame_jpg(mp4_path: Path, dst_jpg: Path) -> Path:
    cap = cv2.VideoCapture(str(mp4_path))
    last_bgr = None
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        last_bgr = bgr
    cap.release()
    if last_bgr is None:
        raise RuntimeError(f"Cannot extract last frame from {mp4_path}")
    cv2.imwrite(str(dst_jpg), last_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 97])
    return dst_jpg


def _decode_raw_chunks(raw_mp4s: list[Path], max_frames: int = 0) -> list[np.ndarray]:
    all_rgb: list[np.ndarray] = []
    for mp4 in raw_mp4s:
        cap = cv2.VideoCapture(str(mp4))
        c_frames = []
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            c_frames.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            if max_frames > 0 and len(all_rgb) + len(c_frames) >= max_frames + (1 if all_rgb else 0):
                break
        cap.release()
        if not c_frames:
            raise RuntimeError(f"Zero frames decoded from {mp4}")
        if all_rgb and len(c_frames) >= 2:
            c_frames = c_frames[1:]
        all_rgb.extend(c_frames)
        if max_frames > 0 and len(all_rgb) >= max_frames:
            all_rgb = all_rgb[:max_frames]
            break
    return all_rgb


def matte_and_save(
    raw_mp4s: list[Path],
    fgr_out: Path,
    pha_out: Path,
    backend: BaseVideoMattingBackend,
    max_frames: int = 0,
) -> dict[str, Any]:
    """Decode raw chunks, run selected interchangeable matting backend, and write lossless-grade fgr/pha MP4s."""
    all_rgb = _decode_raw_chunks(raw_mp4s, max_frames=max_frames)
    fgr_frames, pha_frames = backend.matte_frames(all_rgb)
    oh, ow = fgr_frames[0].shape[:2]

    enc_f = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{ow}x{oh}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p", str(fgr_out),
        ],
        stdin=subprocess.PIPE,
    )
    enc_p = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray",
            "-s", f"{ow}x{oh}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-preset", "fast", "-crf", "13", "-pix_fmt", "yuv420p", str(pha_out),
        ],
        stdin=subprocess.PIPE,
    )
    assert enc_f.stdin is not None and enc_p.stdin is not None

    sec_samples = []
    bbox_meta = None
    for fi, (fg_s, al_s) in enumerate(zip(fgr_frames, pha_frames)):
        enc_f.stdin.write(fg_s.tobytes())
        enc_p.stdin.write(al_s.tobytes())
        if bbox_meta is None:
            ys, xs = np.where(al_s > 100)
            if len(ys) > 300:
                y_top, y_bot = int(ys.min()), int(ys.max())
                ph = max(1, y_bot - y_top)
                head_cx = float(np.median(xs[ys <= y_top + int(0.18 * ph)]))
                bbox_meta = {"w": ow, "h": oh, "y_top": y_top, "y_bot": y_bot, "head_cx": round(head_cx, 1)}
        if fi % FPS == 0:
            sec_samples.append(fg_s.astype(np.float32))

    enc_f.stdin.close(); enc_f.wait()
    enc_p.stdin.close(); enc_p.wait()

    diffs = [float(np.mean(np.abs(sec_samples[i] - sec_samples[i - 1]))) for i in range(1, len(sec_samples))]
    return {
        "matte_backend": backend.name,
        "frames": len(fgr_frames),
        "fps": FPS,
        "w": ow,
        "h": oh,
        "bbox": bbox_meta,
        "motion_mean": round(float(np.mean(diffs)) if diffs else 0.0, 2),
        "motion_max": round(float(np.max(diffs)) if diffs else 0.0, 2),
    }


def _acquire_gpu_lock(gpu_id: str, min_free_mib: int = 40000) -> Any:
    uuid = subprocess.check_output(
        ["nvidia-smi", "-i", str(gpu_id), "--query-gpu=uuid", "--format=csv,noheader"]
    ).decode().strip()
    lock_fh = (FH_ROOT / f".smartcourse_vidu_{uuid}.lock").open("a+", encoding="utf-8")
    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    free_mib = int(
        subprocess.check_output(
            ["nvidia-smi", "-i", str(gpu_id), "--query-gpu=memory.free", "--format=csv,noheader,nounits"]
        ).decode().strip()
    )
    if free_mib < min_free_mib:
        raise RuntimeError(f"GPU {gpu_id} free VRAM {free_mib} MiB < {min_free_mib} MiB; refusing to disturb active job")
    return lock_fh


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, help="Job manifest JSON for full Vidu + matting runs")
    ap.add_argument("--gpu", required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--tmp-dir", type=Path, required=True)
    ap.add_argument("--cache-dir", type=Path, required=True)
    ap.add_argument(
        "--matte-backend",
        choices=list(VALID_BACKENDS),
        default="birefnet_vitmatte",
        help="Interchangeable matting backend: rvm | birefnet | birefnet_vitmatte",
    )
    ap.add_argument("--keep-raw", action="store_true", help="Keep raw Vidu MP4s under out-dir/raw for future re-matting")
    ap.add_argument("--rematte-input", type=Path, help="Standalone mode: re-matte an existing raw MP4 without running Vidu")
    ap.add_argument("--rematte-id", default="", help="Clip ID prefix for --rematte-input mode")
    ap.add_argument("--max-frames", type=int, default=0, help="Optional frame cap for quick smoke tests (0 = full video)")
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.tmp_dir.mkdir(parents=True, exist_ok=True)
    (args.cache_dir / "xdg").mkdir(parents=True, exist_ok=True)
    (args.cache_dir / "nv_compute_cache").mkdir(parents=True, exist_ok=True)

    # Standalone re-matting needs much less VRAM (~8-12 GB) than Vidu S3 (~40 GB)
    min_vram = 16000 if args.rematte_input else 40000
    _lock_fh = _acquire_gpu_lock(str(args.gpu), min_free_mib=min_vram)

    if "CUDA_VISIBLE_DEVICES" not in os.environ:
        os.environ["CUDA_VISIBLE_DEVICES"] = str(args.gpu)
    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")

    backend_pool: dict[str, BaseVideoMattingBackend] = {}

    def _get_backend(name: str) -> BaseVideoMattingBackend:
        if name not in backend_pool:
            backend_pool[name] = create_matting_backend(name, device=device)
        b = backend_pool[name]
        b.move_to_device()
        return b

    # Mode 1: Standalone re-matting of an existing raw MP4 with any interchangeable backend
    if args.rematte_input is not None:
        cid = args.rematte_id or f"{args.rematte_input.stem}_{args.matte_backend}"
        fgr_out = args.out_dir / f"{cid}_fgr.mp4"
        pha_out = args.out_dir / f"{cid}_pha.mp4"
        meta_out = args.out_dir / f"{cid}_meta.json"
        t0 = time.time()
        backend = _get_backend(args.matte_backend)
        stats = matte_and_save([args.rematte_input], fgr_out, pha_out, backend, max_frames=args.max_frames)
        el = round(time.time() - t0, 1)
        meta = {"clip_id": cid, "source_raw": str(args.rematte_input), "gpu": str(args.gpu), "elapsed_s": el, **stats}
        meta_out.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[GPU{args.gpu}] REMATTE OK {cid} backend={args.matte_backend} size={stats['w']}x{stats['h']} frames={stats['frames']} in {el}s", flush=True)
        return

    # Mode 2: Full Vidu S3 + Pluggable Matting manifest mode
    assert args.manifest is not None, "--manifest is required unless --rematte-input is set"
    jobs = json.loads(args.manifest.read_text(encoding="utf-8"))

    for j in jobs:
        cid = j["clip_id"]
        bname = str(j.get("matte_backend", args.matte_backend))
        sig = j["sig"]
        fgr_out = args.out_dir / f"{cid}_fgr.mp4"
        pha_out = args.out_dir / f"{cid}_pha.mp4"
        meta_out = args.out_dir / f"{cid}_meta.json"
        if fgr_out.is_file() and pha_out.is_file() and meta_out.is_file():
            try:
                old = json.loads(meta_out.read_text(encoding="utf-8"))
                if old.get("sig") == sig and old.get("matte_backend", "rvm") == bname:
                    print(f"[GPU{args.gpu}] CACHED {cid} ({bname})", flush=True)
                    continue
            except Exception:
                pass

        t_start = time.time()
        wav_p = Path(j["wav_path"])
        dur_s = float(j["dur_s"])
        tl = j["prompt_timeline"]
        print(f"[GPU{args.gpu}] START {cid} dur={dur_s:.1f}s backend={bname}", flush=True)

        # Offload any loaded matting models to CPU while Vidu S3 uses the GPU
        for b in backend_pool.values():
            b.offload_to_cpu()

        windows: list[tuple[float, float]] = []
        if dur_s <= MAX_CHUNK_S + 0.5:
            windows = [(0.0, dur_s)]
        else:
            n_ch = max(2, int(math.ceil(dur_s / 15.0)))
            step = round((dur_s / n_ch) * 2.0) / 2.0
            cur = 0.0
            for ci in range(n_ch):
                nxt = dur_s if ci == n_ch - 1 else round(min(dur_s - 2.0, cur + step), 1)
                if nxt > cur + 0.5:
                    windows.append((round(cur, 1), round(nxt, 1)))
                    cur = nxt

        raw_mp4s: list[Path] = []
        cont_img: Path | None = None
        for ci, (w0, w1) in enumerate(windows):
            cdur = round(max(1.0, w1 - w0), 1)
            cwav = wav_p if len(windows) == 1 else (args.tmp_dir / f"{cid}_c{ci}.wav")
            if len(windows) > 1:
                slice_wav(wav_p, cwav, w0, w1)
            ctl = normalize_prompt_timeline(tl, w0, w1)
            cpf = args.tmp_dir / f"{cid}_c{ci}_prompt.json"
            cpf.write_text(json.dumps(ctl, ensure_ascii=False, indent=2), encoding="utf-8")
            craw = args.tmp_dir / f"{cid}_c{ci}_raw.mp4"
            run_vidu_chunk(cwav, cpf, cdur, craw, str(args.gpu), args.tmp_dir, args.cache_dir, init_image=cont_img)
            raw_mp4s.append(craw)
            if ci + 1 < len(windows):
                cont_img = _extract_last_frame_jpg(craw, args.tmp_dir / f"{cid}_c{ci}_last.jpg")

        backend = _get_backend(bname)
        stats = matte_and_save(raw_mp4s, fgr_out, pha_out, backend, max_frames=args.max_frames)
        el = round(time.time() - t_start, 1)
        meta = {
            "clip_id": cid,
            "page": j["page"],
            "sig": sig,
            "dur_s": dur_s,
            "gpu": str(args.gpu),
            "elapsed_s": el,
            "gesture_log": j.get("gesture_log", []),
            **stats,
        }
        meta_out.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        if args.keep_raw:
            raw_dir = args.out_dir / "raw"
            raw_dir.mkdir(parents=True, exist_ok=True)
            for ci, rm in enumerate(raw_mp4s):
                rm.replace(raw_dir / f"{cid}_c{ci}_raw.mp4")
        else:
            for rm in raw_mp4s:
                rm.unlink(missing_ok=True)
        print(f"[GPU{args.gpu}] DONE {cid} backend={bname} size={stats['w']}x{stats['h']} frames={stats['frames']} in {el}s", flush=True)


if __name__ == "__main__":
    main()
