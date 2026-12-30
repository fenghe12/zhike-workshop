#!/usr/bin/env python3
"""HIT RTX 4090 (sm_89, 48 GB) Single-GPU Vidu S3 Avatar + Interchangeable 3-Backend Matting Worker.

Wraps HIT server's native compiled sm_89 binary:
  /root/fh2/smartcourse/v2-runtime/m4-avatar/work/locavatar-build-sm89/bin/vidu_generate
and plugs directly into our 3 interchangeable matting backends (`rvm`, `birefnet`, `birefnet_vitmatte`)
from `matting_backends.py`.

Features:
- Persistent cache & temp dirs strictly under `/root/fh2/smartcourse/film_qa_v2/` (never `/tmp`).
- Exact tested RTX 4090 LD_LIBRARY_PATH, `--cache-backbone-bf16`, `--weight-cache`, `--sage-attention all`.
- Seamless >17.5s chunking with exact last-frame handoff.
- Exclusive GPU lock + VRAM check; optional `--pause-qwen` pauses local `17813` Qwen3.6 during
  Vidu S3 generation (~22.5 GB VRAM) and automatically restores it via `start-campus-qwen.sh` on exit.
- Supports `--rematte-input` for re-matting any saved raw MP4 across all 3 backends without regenerating.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import math
import os
import signal
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from matting_backends import BaseVideoMattingBackend, VALID_BACKENDS, create_matting_backend

HIT_ROOT = Path("/root/fh2/smartcourse")
M4_ROOT = HIT_ROOT / "v2-runtime/m4-avatar"
FILM_V2_ROOT = HIT_ROOT / "film_qa_v2"

VIDU_BIN = M4_ROOT / "work/locavatar-build-sm89/bin/vidu_generate"
VIDU_MODEL = M4_ROOT / "models/locraftapp/vidu-s3-avatar-mini-int4"
VIDU_WCACHE = M4_ROOT / "cache/vidu-weight-cache-768x1344"
TEACHER_IMG = M4_ROOT / "studio_v3/hd_proto/teacher_a_vertical_hd.jpg"
FFMPEG_BIN = HIT_ROOT / "v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"
START_QWEN_SH = HIT_ROOT / "scripts/start-campus-qwen.sh"
QWEN_PID_FILE = HIT_ROOT / "reports/qwen-campus.pid"

MAX_CHUNK_S = 17.5
FPS = 24


def _vidu_ld_library_path() -> str:
    tr = Path(torch.__file__).parent
    nv = tr.parent / "nvidia"
    parts = [
        str(tr / "lib"),
        str(nv / "cudnn/lib"),
        str(nv / "cuda_nvrtc/lib"),
        str(nv / "nvjitlink/lib"),
        str(nv / "cuda_runtime/lib"),
        str(nv / "cublas/lib"),
        str(nv / "nccl/lib"),
        str(HIT_ROOT / "envs/manim/lib"),
    ]
    existing = os.environ.get("LD_LIBRARY_PATH", "")
    if existing:
        parts.append(existing)
    return os.pathsep.join(parts)


def _find_qwen_17813_pids() -> list[int]:
    out = subprocess.check_output(["ps", "-eo", "pid,args"], text=True)
    pids: list[int] = []
    for ln in out.splitlines():
        if "llama-server" in ln and "--port 17813" in ln:
            parts = ln.strip().split(None, 1)
            if parts and parts[0].isdigit():
                pids.append(int(parts[0]))
    return pids


def _pause_qwen_17813() -> bool:
    pids = _find_qwen_17813_pids()
    if not pids:
        return False
    print(f"[HIT GPU] Pausing Qwen3.6 (17813, pids={pids}) to free 48 GB RTX 4090 VRAM for Vidu S3...", flush=True)
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    for _ in range(30):
        if not _find_qwen_17813_pids():
            time.sleep(1.5)
            return True
        time.sleep(0.5)
    return True


def _restore_qwen_17813() -> None:
    if _find_qwen_17813_pids():
        return
    if not START_QWEN_SH.is_file():
        print(f"[HIT GPU] Warning: {START_QWEN_SH} not found; cannot auto-restore Qwen 17813", flush=True)
        return
    print("[HIT GPU] Restoring Qwen3.6 (17813) via start-campus-qwen.sh...", flush=True)
    subprocess.run(["bash", str(START_QWEN_SH)], check=False)
    for _ in range(60):
        try:
            with urllib.request.urlopen("http://127.0.0.1:17813/v1/models", timeout=2) as r:
                if r.status == 200:
                    print("[HIT GPU] Qwen3.6 (17813) restored and healthy!", flush=True)
                    return
        except Exception:
            time.sleep(1.5)
    print("[HIT GPU] Qwen3.6 (17813) started; still warming weights in background.", flush=True)


def _resample_wav_16k(src_wav: Path, dst_16k: Path) -> Path:
    ff = str(FFMPEG_BIN) if FFMPEG_BIN.is_file() else "ffmpeg"
    subprocess.run(
        [ff, "-nostdin", "-y", "-v", "error", "-i", str(src_wav), "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst_16k)],
        check=True,
    )
    return dst_16k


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


def run_hit_vidu_chunk(
    wav_path: Path,
    prompt_file: Path,
    dur_s: float,
    out_raw: Path,
    tmp_dir: Path,
    cache_dir: Path,
    init_image: Path | None = None,
    seed: int = 42,
) -> None:
    for p in out_raw.parent.glob(f"{out_raw.stem}.*"):
        p.unlink(missing_ok=True)
    wav_16k = _resample_wav_16k(wav_path, tmp_dir / f"{out_raw.stem}_16k.wav")
    env = os.environ.copy()
    env.update(
        {
            "CUDA_VISIBLE_DEVICES": "0",
            "LD_LIBRARY_PATH": _vidu_ld_library_path(),
            "OMP_NUM_THREADS": "8",
            "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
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
        "--model-root", str(VIDU_MODEL),
        "--image", str(img_arg),
        "--audio", str(wav_16k),
        "--prompt-file", str(prompt_file),
        "--duration", f"{dur_s:.1f}",
        "--exact-duration",
        "--avatar-size", "768", "1344",
        "--cache-backbone-bf16",
        "--seed", str(seed),
        "--cpu-threads", "8",
        "--weight-cache", str(VIDU_WCACHE),
        "--sage-attention", "all",
        "--output", str(out_raw),
    ]
    pr = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=960)
    if pr.returncode != 0 or not out_raw.is_file():
        raise RuntimeError(f"HIT vidu_generate failed rc={pr.returncode}: {(pr.stderr or pr.stdout)[-1200:]}")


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
    all_rgb = _decode_raw_chunks(raw_mp4s, max_frames=max_frames)
    fgr_frames, pha_frames = backend.matte_frames(all_rgb)
    oh, ow = fgr_frames[0].shape[:2]
    ff = str(FFMPEG_BIN) if FFMPEG_BIN.is_file() else "ffmpeg"

    enc_f = subprocess.Popen(
        [
            ff, "-nostdin", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{ow}x{oh}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p", str(fgr_out),
        ],
        stdin=subprocess.PIPE,
    )
    enc_p = subprocess.Popen(
        [
            ff, "-nostdin", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray",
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


def _check_vram_free_mib() -> int:
    return int(
        subprocess.check_output(
            ["nvidia-smi", "-i", "0", "--query-gpu=memory.free", "--format=csv,noheader,nounits"]
        ).decode().strip()
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--tmp-dir", type=Path, default=FILM_V2_ROOT / "tmp")
    ap.add_argument("--cache-dir", type=Path, default=FILM_V2_ROOT / "hf_cache")
    ap.add_argument("--matte-backend", choices=list(VALID_BACKENDS), default="birefnet_vitmatte")
    ap.add_argument("--teacher-image", type=Path, default=TEACHER_IMG)
    ap.add_argument("--keep-raw", action="store_true")
    ap.add_argument("--pause-qwen", action="store_true", help="Temporarily stop Qwen 17813 during Vidu S3 and restore on exit")
    ap.add_argument("--rematte-input", type=Path)
    ap.add_argument("--rematte-id", default="")
    ap.add_argument("--max-frames", type=int, default=0)
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.tmp_dir.mkdir(parents=True, exist_ok=True)
    (args.cache_dir / "xdg").mkdir(parents=True, exist_ok=True)
    (args.cache_dir / "nv_compute_cache").mkdir(parents=True, exist_ok=True)

    lock_p = HIT_ROOT / "locks/film_qa_v2_gpu0.lock"
    lock_p.parent.mkdir(parents=True, exist_ok=True)
    lock_fh = lock_p.open("a+", encoding="utf-8")
    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    min_vram = 10000 if args.rematte_input else 25000
    paused_qwen = False
    try:
        if _check_vram_free_mib() < min_vram and args.pause_qwen:
            paused_qwen = _pause_qwen_17813()
        free_mib = _check_vram_free_mib()
        if free_mib < min_vram:
            raise RuntimeError(
                f"RTX 4090 free VRAM {free_mib} MiB < {min_vram} MiB required "
                f"(pass --pause-qwen or wait for active GPU job to finish)"
            )

        os.environ["CUDA_VISIBLE_DEVICES"] = "0"
        device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
        backend_pool: dict[str, BaseVideoMattingBackend] = {}

        def _get_backend(name: str) -> BaseVideoMattingBackend:
            if name not in backend_pool:
                backend_pool[name] = create_matting_backend(name, device=device, cache_dir=args.cache_dir, local_files_only=True)
            b = backend_pool[name]
            b.move_to_device()
            return b

        if args.rematte_input is not None:
            cid = args.rematte_id or f"{args.rematte_input.stem}_{args.matte_backend}"
            fgr_out = args.out_dir / f"{cid}_fgr.mp4"
            pha_out = args.out_dir / f"{cid}_pha.mp4"
            meta_out = args.out_dir / f"{cid}_meta.json"
            t0 = time.time()
            stats = matte_and_save([args.rematte_input], fgr_out, pha_out, _get_backend(args.matte_backend), max_frames=args.max_frames)
            el = round(time.time() - t0, 1)
            meta = {"clip_id": cid, "source_raw": str(args.rematte_input), "elapsed_s": el, **stats}
            meta_out.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[HIT GPU0] REMATTE OK {cid} backend={args.matte_backend} size={stats['w']}x{stats['h']} frames={stats['frames']} in {el}s", flush=True)
            return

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
                        print(f"[HIT GPU0] CACHED {cid} ({bname})", flush=True)
                        continue
                except Exception:
                    pass

            t_start = time.time()
            wav_p = Path(j["wav_path"])
            dur_s = float(j["dur_s"])
            tl = j["prompt_timeline"]
            print(f"[HIT GPU0] START {cid} dur={dur_s:.1f}s backend={bname}", flush=True)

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
            cont_img: Path | None = args.teacher_image
            for ci, (w0, w1) in enumerate(windows):
                cdur = round(max(1.0, w1 - w0), 1)
                cwav = wav_p if len(windows) == 1 else (args.tmp_dir / f"{cid}_c{ci}.wav")
                if len(windows) > 1:
                    slice_wav(wav_p, cwav, w0, w1)
                ctl = normalize_prompt_timeline(tl, w0, w1)
                cpf = args.tmp_dir / f"{cid}_c{ci}_prompt.json"
                cpf.write_text(json.dumps(ctl, ensure_ascii=False, indent=2), encoding="utf-8")
                craw = args.tmp_dir / f"{cid}_c{ci}_raw.mp4"
                run_hit_vidu_chunk(cwav, cpf, cdur, craw, args.tmp_dir, args.cache_dir, init_image=cont_img)
                raw_mp4s.append(craw)
                if ci + 1 < len(windows):
                    cont_img = _extract_last_frame_jpg(craw, args.tmp_dir / f"{cid}_c{ci}_last.jpg")

            stats = matte_and_save(raw_mp4s, fgr_out, pha_out, _get_backend(bname), max_frames=args.max_frames)
            el = round(time.time() - t_start, 1)
            meta = {"clip_id": cid, "page": j.get("page", 1), "sig": sig, "dur_s": dur_s, "elapsed_s": el, **stats}
            meta_out.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

            if args.keep_raw:
                raw_dir = args.out_dir / "raw"
                raw_dir.mkdir(parents=True, exist_ok=True)
                for ci, rm in enumerate(raw_mp4s):
                    rm.replace(raw_dir / f"{cid}_c{ci}_raw.mp4")
            else:
                for rm in raw_mp4s:
                    rm.unlink(missing_ok=True)
            print(f"[HIT GPU0] DONE {cid} backend={bname} size={stats['w']}x{stats['h']} frames={stats['frames']} in {el}s", flush=True)
    finally:
        if paused_qwen:
            _restore_qwen_17813()


if __name__ == "__main__":
    main()
