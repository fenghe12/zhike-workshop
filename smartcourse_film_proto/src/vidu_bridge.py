#!/usr/bin/env python3
"""Remote Multi-GPU Vidu S3 Avatar + RVM Matting Bridge with Semantic Gesture Action Sync.

Generates real audio-driven, lip-synced, gesture-synced full-body digital human clips via
`vidu_generate_pipe_v4` (`vidu-s3-avatar-mini-int4`) on remote H20 GPUs (default GPUs 2..7),
mattes each clip with `rvm_resnet50_fp32.torchscript` on the same GPU, and caches compact
foreground RGB + alpha MP4 pairs locally per `teacher_host: true` slide.
"""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import os

REMOTE_HOST = os.environ.get("SMARTCOURSE_REMOTE_HOST", "root@10.48.44.96")
REMOTE_PORT = os.environ.get("SMARTCOURSE_REMOTE_PORT", "32233")
REMOTE_BASE = "/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_film_proto_20261228"
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
GESTURES_FILE = ASSETS_DIR / "teaching_gestures_32.json"

BASE_CHARACTER_PROMPT = (
    "Full-body photorealistic female university lecturer standing in front of a plain solid "
    "light gray studio backdrop. Preserve the reference person's exact face, eyes, hair, navy "
    "blazer, white shirt and gray trousers. Keep her head posture natural and eye gaze steady "
    "with confident warm expression. Fixed tripod camera, keep the plain background completely still."
)


def _load_gestures() -> dict[str, dict[str, Any]]:
    data = json.loads(GESTURES_FILE.read_text(encoding="utf-8"))
    return {g["code"]: g for g in data}


def _pick_gesture_code(
    slide_spec: dict[str, Any],
    beat_idx: int,
    total_beats: int,
    slide_idx: int,
    total_slides: int,
    narration: str,
) -> str:
    """Select semantically synchronized gesture code from teaching_gestures_32.json for each beat."""
    tpl = slide_spec.get("template", "")
    txt = narration or ""

    # Opening cover slide (page 1): warm greeting -> guide to 3D tilted screen on viewer's left
    if slide_idx == 1:
        if beat_idx == 0:
            return "S29"  # 温和舒展开场欢迎
        return "S10"  # 微侧身双手引介板书

    # Closing slide (final page): summarize -> warm calm arms-down closing posture
    if slide_idx == total_slides:
        if total_beats == 1 or beat_idx == total_beats - 1:
            return "S31"  # 自然收尾双臂垂落
        return "S26"  # 双手轻合稳重定调

    # Caution / pitfall keywords
    if any(k in txt for k in ("误区", "陷阱", "注意", "不要", "避免", "欺骗", "夸大", "错觉")):
        return "S27"  # 温和提醒避开误区

    # Comparison / contrast keywords
    if tpl in ("dual_mapping", "comparison_matrix") or any(k in txt for k in ("对比", "比较", "区别", "不同", "相反", "对照")):
        return "S12" if beat_idx % 2 == 0 else "S13"

    # Formula / equation / theorem keywords -> look & gesture toward upper formula zone on left screen
    if tpl == "formula_derivation" or any(k in txt for k in ("公式", "定理", "方程", "矩阵", "推导", "规则", "概率")):
        return "S7" if beat_idx == 0 else "S25"

    # Chart / map / trend / visual figure -> look & gesture toward left 3D tilted screen
    if tpl == "figure_focus" or any(k in txt for k in ("图", "曲线", "天图", "望远镜", "星系", "黑洞", "柱状", "散点", "分布", "看到")):
        if any(k in txt for k in ("趋势", "上升", "增长", "移动", "变化")):
            return "S9" if beat_idx == 0 else "S19"
        if any(k in txt for k in ("表", "下方", "底部")):
            return "S8"
        return "S6" if beat_idx == 0 else "S11"

    # Multi-point / step-by-step concept progression
    if tpl in ("concept_cards", "flow_pipeline") or any(k in txt for k in ("第一", "步骤", "依次", "三", "核心", "要点")):
        return "S18" if beat_idx == 0 else "S26"

    # Question / transition
    if "?" in txt or "？" in txt or any(k in txt for k in ("为什么", "如何", "怎样")):
        return "S4"
    if any(k in txt for k in ("接下来", "过渡", "进入", "下面")):
        return "S30"

    return "S6" if beat_idx == 0 else "S25"


def build_gesture_timeline(
    slide_spec: dict[str, Any],
    slide_timing: dict[str, Any],
    slide_idx: int,
    total_slides: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Build exact beat-synchronized Vidu prompt_timeline + human-readable gesture sync log."""
    gestures = _load_gestures()
    dur_s = round(math.ceil(max(1.5, float(slide_timing["dur_s"])) * 2.0) / 2.0, 1)
    beats = slide_spec.get("beats", [])
    beat_times = slide_timing.get("beat_times", [])

    # Build segments spanning [0.0, dur_s] cleanly, splitting single long beats (>7s) into 2 fluid gesture beats
    raw_segs: list[tuple[float, float, str, str]] = []
    if beat_times:
        for bi, (s0, e0) in enumerate(beat_times):
            nar = beats[bi]["narration"] if bi < len(beats) else ""
            code = _pick_gesture_code(slide_spec, bi, len(beat_times), slide_idx, total_slides, nar)
            seg_s = 0.0 if bi == 0 else float(s0)
            seg_e = dur_s if bi == len(beat_times) - 1 else float(e0)
            if len(beat_times) == 1 and (seg_e - seg_s) >= 7.0:
                mid = round((seg_s + seg_e) * 0.5, 2)
                code2 = "S31" if slide_idx == total_slides else ("S11" if code in ("S6", "S7", "S8", "S9", "S10") else "S26")
                raw_segs.append((seg_s, mid, code, nar))
                raw_segs.append((mid, seg_e, code2, nar))
            else:
                raw_segs.append((seg_s, seg_e, code, nar))
    else:
        raw_segs.append((0.0, dur_s, "S6", ""))

    prompt_timeline: list[dict[str, Any]] = []
    gesture_log: list[dict[str, Any]] = []
    for idx, (s0, e0, code, nar) in enumerate(raw_segs):
        s = round(0.0 if idx == 0 else max(0.0, s0), 3)
        e = round(dur_s if idx == len(raw_segs) - 1 else min(dur_s, e0), 3)
        if e <= s + 0.2:
            continue
        g = gestures.get(code, gestures["S6"])
        full_prompt = f"{BASE_CHARACTER_PROMPT} {g['prompt']}".strip()
        prompt_timeline.append({"start": s, "end": e, "prompt": full_prompt})
        gesture_log.append(
            {
                "start": s,
                "end": e,
                "gesture_code": code,
                "gesture_name_zh": g["name_zh"],
                "category": g["category"],
                "narration_excerpt": nar[:40],
            }
        )

    if not prompt_timeline:
        g = gestures["S6"]
        prompt_timeline = [{"start": 0.0, "end": dur_s, "prompt": f"{BASE_CHARACTER_PROMPT} {g['prompt']}"}]
    prompt_timeline[0]["start"] = 0.0
    prompt_timeline[-1]["end"] = dur_s
    return prompt_timeline, gesture_log


def _slice_wav_pcm(src_wav: Path, dst_wav: Path, start_s: float, end_s: float) -> float:
    """Extract exact sample-aligned PCM WAV slice [start_s, end_s] (+0.15s safety tail) for Vidu audio driving."""
    with wave.open(str(src_wav), "rb") as wf:
        params = wf.getparams()
        raw = wf.readframes(wf.getnframes())
    sr = params.framerate
    bpf = params.nchannels * params.sampwidth
    f0 = max(0, int(round(start_s * sr)))
    dur_aligned = round(math.ceil(max(1.5, end_s - start_s) * 2.0) / 2.0, 1)
    f1 = max(f0 + sr, int(math.ceil((start_s + dur_aligned + 0.15) * sr)))
    chunk = raw[f0 * bpf : f1 * bpf]
    need = (f1 - f0) * bpf
    if len(chunk) < need:
        chunk = chunk + bytes(need - len(chunk))
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst_wav), "wb") as wf:
        wf.setparams(params)
        wf.writeframes(chunk)
    return dur_aligned


_REMOTE_WORKER_PY = r'''#!/usr/bin/env python3
"""Remote single-GPU Vidu S3 Avatar + RVM Matting worker (persistent cache, auto-chunking >18s)."""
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

FH_ROOT = Path("/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh")
LIVE_ROOT = FH_ROOT / "smartcourse_qwen4_live_20261227"
ASSETS_ROOT = LIVE_ROOT / "assets_bundle"
VIDU_BIN = ASSETS_ROOT / "build/build-sm90-u22/bin/vidu_generate_pipe_v4"
VIDU_MODEL = ASSETS_ROOT / "models/locraftapp/vidu-s3-avatar-mini-int4"
RVM_MODEL = ASSETS_ROOT / "assets/m4-avatar/models/matting/rvm_resnet50_fp32.torchscript"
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
    # First make raw source timeline gap-free by expanding each segment across midpoints of any inter-beat silence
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
    # Enforce strict contiguity and drop/merge any segment < 1.0s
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
    """Save the exact final frame of chunk N-1 so chunk N continues seamlessly with zero pose jump or hand ghosting."""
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


def matte_and_save(raw_mp4s: list[Path], fgr_out: Path, pha_out: Path, device: torch.device) -> dict[str, Any]:
    # Decode all chunks into RGB frames; since chunk i>0 starts directly from chunk i-1's exact last frame,
    # drop only the duplicate starting frame to produce a 100% seamless zero-ghosting handoff!
    all_rgb: list[np.ndarray] = []
    for ci, mp4 in enumerate(raw_mp4s):
        cap = cv2.VideoCapture(str(mp4))
        c_frames = []
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            c_frames.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        cap.release()
        if not c_frames:
            raise RuntimeError(f"Zero frames decoded from {mp4}")
        if all_rgb and len(c_frames) >= 2:
            c_frames = c_frames[1:]
        all_rgb.extend(c_frames)

    h, w = all_rgb[0].shape[:2]
    # Run RVM ResNet50 matting on GPU
    rvm = torch.jit.load(str(RVM_MODEL), map_location=device).eval()
    rec = [None, None, None, None]

    # Output at crisp 576x1008 (3/4 of 768x1344, even dimensions, fast transfer & sharp 1080p full-body)
    ow, oh = 576, 1008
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

    sec_samples = []
    bbox_meta = None
    with torch.inference_mode():
        for fi, fr in enumerate(all_rgb):
            ten = torch.from_numpy(fr).to(device=device, dtype=torch.float32).permute(2, 0, 1).unsqueeze(0) / 255.0
            fgr, pha, *rec = rvm(ten, *rec, downsample_ratio=0.4)
            alpha = np.clip((pha[0, 0].clamp(0.0, 1.0).cpu().numpy() - 0.08) / 0.86, 0.0, 1.0)
            fg = (fgr[0].permute(1, 2, 0).clamp(0.0, 1.0).cpu().numpy() * 255.0 + 0.5).astype(np.uint8)
            al_u8 = (alpha * 255.0 + 0.5).astype(np.uint8)

            fg_s = cv2.resize(fg, (ow, oh), interpolation=cv2.INTER_AREA)
            al_s = cv2.resize(al_u8, (ow, oh), interpolation=cv2.INTER_AREA)
            assert enc_f.stdin is not None and enc_p.stdin is not None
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
    del rvm
    torch.cuda.empty_cache()

    diffs = [float(np.mean(np.abs(sec_samples[i] - sec_samples[i - 1]))) for i in range(1, len(sec_samples))]
    return {
        "frames": len(all_rgb),
        "fps": FPS,
        "w": ow,
        "h": oh,
        "bbox": bbox_meta,
        "motion_mean": round(float(np.mean(diffs)) if diffs else 0.0, 2),
        "motion_max": round(float(np.max(diffs)) if diffs else 0.0, 2),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--gpu", required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--tmp-dir", type=Path, required=True)
    ap.add_argument("--cache-dir", type=Path, required=True)
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.tmp_dir.mkdir(parents=True, exist_ok=True)
    (args.cache_dir / "xdg").mkdir(parents=True, exist_ok=True)
    (args.cache_dir / "nv_compute_cache").mkdir(parents=True, exist_ok=True)

    # Lock this specific GPU cleanly and verify >= 40000 MiB free VRAM (protects other users' jobs!)
    uuid = subprocess.check_output(
        ["nvidia-smi", "-i", str(args.gpu), "--query-gpu=uuid", "--format=csv,noheader"]
    ).decode().strip()
    lock_fh = (FH_ROOT / f".smartcourse_vidu_{uuid}.lock").open("a+", encoding="utf-8")
    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    free_mib = int(
        subprocess.check_output(
            ["nvidia-smi", "-i", str(args.gpu), "--query-gpu=memory.free", "--format=csv,noheader,nounits"]
        ).decode().strip()
    )
    if free_mib < 40000:
        raise RuntimeError(f"GPU {args.gpu} free VRAM {free_mib} MiB < 40000 MiB; refusing to disturb active job")

    jobs = json.loads(args.manifest.read_text(encoding="utf-8"))
    # Respect CUDA_VISIBLE_DEVICES set by launcher (maps physical args.gpu -> cuda:0 safely)
    if "CUDA_VISIBLE_DEVICES" not in os.environ:
        os.environ["CUDA_VISIBLE_DEVICES"] = str(args.gpu)
    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")

    for j in jobs:
        cid = j["clip_id"]
        sig = j["sig"]
        fgr_out = args.out_dir / f"{cid}_fgr.mp4"
        pha_out = args.out_dir / f"{cid}_pha.mp4"
        meta_out = args.out_dir / f"{cid}_meta.json"
        if fgr_out.is_file() and pha_out.is_file() and meta_out.is_file():
            try:
                old = json.loads(meta_out.read_text(encoding="utf-8"))
                if old.get("sig") == sig:
                    print(f"[GPU{args.gpu}] CACHED {cid}", flush=True)
                    continue
            except Exception:
                pass

        t_start = time.time()
        wav_p = Path(j["wav_path"])
        dur_s = float(j["dur_s"])
        tl = j["prompt_timeline"]
        print(f"[GPU{args.gpu}] START {cid} dur={dur_s:.1f}s chunks={'1' if dur_s <= MAX_CHUNK_S else '2'}", flush=True)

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

        stats = matte_and_save(raw_mp4s, fgr_out, pha_out, device)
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
        # Clean bulky raw intermediate MP4s on remote tmp once cleanly matted
        for rm in raw_mp4s:
            rm.unlink(missing_ok=True)
        print(f"[GPU{args.gpu}] DONE {cid} frames={stats['frames']} motion={stats['motion_mean']} in {el}s", flush=True)


if __name__ == "__main__":
    main()
'''


def generate_vidu_clips_remote(
    course_slug: str,
    storyboard: dict[str, Any],
    slide_timings: list[dict[str, Any]],
    master_wav: Path,
    local_vidu_dir: Path,
    gpu_ids: list[str] | None = None,
) -> dict[int, dict[str, Any]]:
    """Generate/fetch real Vidu S3 lip-synced & gesture-synced clips for all teacher_host slides."""
    local_vidu_dir.mkdir(parents=True, exist_ok=True)
    gpus = [g.strip() for g in (gpu_ids or ["2", "3", "4", "5", "6", "7"]) if g.strip()]
    slides = storyboard["slides"]
    total_slides = len(slides)

    jobs: list[dict[str, Any]] = []
    gesture_plan_out: list[dict[str, Any]] = []
    for idx, (sl, tm) in enumerate(zip(slides, slide_timings), 1):
        is_host = bool(sl["teacher_host"]) if "teacher_host" in sl else (sl.get("template") == "hero_cover")
        if not is_host:
            continue
        pn = int(sl["page"])
        cid = f"vidu_s{pn:03d}"
        local_wav = local_vidu_dir / f"{cid}_audio.wav"
        dur_s = _slice_wav_pcm(master_wav, local_wav, float(tm["start_s"]), float(tm["end_s"]))
        prompt_tl, glog = build_gesture_timeline(sl, tm, idx, total_slides)
        sig_payload = json.dumps({"dur_s": dur_s, "tl": prompt_tl, "beats": tm.get("beat_texts", [])}, sort_keys=True)
        sig = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()[:16]
        jobs.append(
            {
                "clip_id": cid,
                "page": pn,
                "dur_s": dur_s,
                "local_wav": str(local_wav),
                "prompt_timeline": prompt_tl,
                "gesture_log": glog,
                "sig": sig,
            }
        )
        gesture_plan_out.append({"page": pn, "clip_id": cid, "dur_s": dur_s, "gestures": glog})

    (local_vidu_dir / "gesture_sync_plan.json").write_text(
        json.dumps({"course_slug": course_slug, "host_clips": gesture_plan_out}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if not jobs:
        return {}

    # Check which clips are missing or stale locally
    pending: list[dict[str, Any]] = []
    for j in jobs:
        cid = j["clip_id"]
        fgr = local_vidu_dir / f"{cid}_fgr.mp4"
        pha = local_vidu_dir / f"{cid}_pha.mp4"
        mf = local_vidu_dir / f"{cid}_meta.json"
        if fgr.is_file() and pha.is_file() and mf.is_file():
            try:
                old = json.loads(mf.read_text(encoding="utf-8"))
                if old.get("sig") == j["sig"]:
                    continue
            except Exception:
                pass
        pending.append(j)

    if pending:
        r_job_dir = f"{REMOTE_BASE}/vidu_jobs/{course_slug}"
        r_out_dir = f"{REMOTE_BASE}/vidu_out/{course_slug}"
        r_worker = f"{REMOTE_BASE}/vidu_worker/remote_vidu_worker.py"
        ssh_base = ["ssh", "-p", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", REMOTE_HOST]
        subprocess.run(ssh_base + [f"mkdir -p '{r_job_dir}' '{r_out_dir}' '{REMOTE_BASE}/vidu_worker' '{REMOTE_BASE}/tmp' '{REMOTE_BASE}/cache'"], check=True)

        # Upload worker script + driving wavs
        local_worker = local_vidu_dir / "_remote_vidu_worker.py"
        local_worker.write_text(_REMOTE_WORKER_PY, encoding="utf-8")
        subprocess.run(
            ["scp", "-P", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", str(local_worker), f"{REMOTE_HOST}:{r_worker}"],
            check=True,
        )
        subprocess.run(
            [
                "rsync", "-az",
                "-e", f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
                "--include", "*_audio.wav", "--exclude", "*",
                f"{local_vidu_dir}/", f"{REMOTE_HOST}:{r_job_dir}/",
            ],
            check=True,
        )

        # Shard pending jobs cleanly across active free GPUs (LPT scheduling by duration)
        pending_sorted = sorted(pending, key=lambda x: -float(x["dur_s"]))
        use_gpus = gpus[: len(pending_sorted)]
        buckets: dict[str, list[dict[str, Any]]] = {g: [] for g in use_gpus}
        loads: dict[str, float] = {g: 0.0 for g in use_gpus}
        for j in pending_sorted:
            best_g = min(use_gpus, key=lambda g: loads[g])
            rj = dict(j)
            rj["wav_path"] = f"{r_job_dir}/{j['clip_id']}_audio.wav"
            rj.pop("local_wav", None)
            buckets[best_g].append(rj)
            loads[best_g] += float(j["dur_s"]) + 45.0

        def _run_gpu_shard(g: str, shard_jobs: list[dict[str, Any]]) -> None:
            m_local = local_vidu_dir / f"manifest_gpu{g}.json"
            m_local.write_text(json.dumps(shard_jobs, ensure_ascii=False, indent=2), encoding="utf-8")
            m_remote = f"{r_job_dir}/manifest_gpu{g}.json"
            subprocess.run(
                ["scp", "-P", REMOTE_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", str(m_local), f"{REMOTE_HOST}:{m_remote}"],
                check=True,
            )
            cmd = f"""
set -eo pipefail
F=/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh
L=$F/smartcourse_qwen4_live_20261227
D=$L/assets_bundle
export PATH="$D/build/build-sm90-u22/bin:$PATH"
export CUDA_VISIBLE_DEVICES='{g}'
export TMPDIR='{REMOTE_BASE}/tmp/vidu_g{g}' TEMP='{REMOTE_BASE}/tmp/vidu_g{g}' TMP='{REMOTE_BASE}/tmp/vidu_g{g}'
export XDG_CACHE_HOME='{REMOTE_BASE}/cache/xdg' TORCH_HOME='{REMOTE_BASE}/cache/torch'
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME" "$TORCH_HOME"
export PYTHONPATH="$D/envs/cosyvoice3/lib/python3.12/site-packages:$D/envs/smartcourse-u22-overlay"
export LD_LIBRARY_PATH="$D/envs/cuda-compat-12-9/usr/local/cuda-12.9/compat"
for lib in "$D"/envs/cosyvoice3/lib/python3.12/site-packages/nvidia/*/lib; do
  export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$lib"
done
"$L/envs/py312_conda/bin/python3.12" -u '{r_worker}' \
  --manifest '{m_remote}' \
  --gpu '{g}' \
  --out-dir '{r_out_dir}' \
  --tmp-dir "$TMPDIR" \
  --cache-dir '{REMOTE_BASE}/cache'
"""
            subprocess.run(ssh_base + [cmd], check=True)

        with ThreadPoolExecutor(max_workers=len(use_gpus)) as pool:
            futs = {pool.submit(_run_gpu_shard, g, buckets[g]): g for g in use_gpus if buckets[g]}
            for fut in as_completed(futs):
                fut.result()

        # Pull all matted foreground + alpha clips and metadata locally
        subprocess.run(
            [
                "rsync", "-az",
                "-e", f"ssh -p {REMOTE_PORT} -o BatchMode=yes -o StrictHostKeyChecking=no",
                f"{REMOTE_HOST}:{r_out_dir}/",
                f"{local_vidu_dir}/",
            ],
            check=True,
        )

    result: dict[int, dict[str, Any]] = {}
    for j in jobs:
        pn = int(j["page"])
        cid = j["clip_id"]
        mf = local_vidu_dir / f"{cid}_meta.json"
        meta = json.loads(mf.read_text(encoding="utf-8"))
        meta["fgr_path"] = str(local_vidu_dir / f"{cid}_fgr.mp4")
        meta["pha_path"] = str(local_vidu_dir / f"{cid}_pha.mp4")
        result[pn] = meta
    return result
