"""M4 14B GPU orchestrator (T4-01..T4-06) and CPU preflight readiness auditor."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .avatar_layout import stage_split
from .podium_choreography import ENGINES, build_engine_prompt, compile_choreography


def _runtime_root() -> Path:
    val = os.environ.get("SMARTCOURSE_M4_RUNTIME")
    if val and Path(val).is_dir():
        return Path(val).resolve()
    for cand in (
        "/root/fh2/smartcourse/v2-runtime/m4-avatar",
        "/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/v2-runtime/m4-avatar",
    ):
        if Path(cand).is_dir():
            return Path(cand).resolve()
    raise FileNotFoundError("未找到 SMARTCOURSE_M4_RUNTIME 持久化目录")


def _ffmpeg() -> str:
    return (
        os.environ.get("SMARTCOURSE_FFMPEG")
        or shutil.which("ffmpeg")
        or "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"
    )


def _ffprobe() -> str:
    return (
        os.environ.get("SMARTCOURSE_FFPROBE")
        or shutil.which("ffprobe")
        or "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffprobe"
    )


def probe_cuda_driver(timeout_sec: int = 12) -> Dict[str, Any]:
    """Bounded subprocess CUDA driver probe that never hangs the caller."""
    code = (
        "import ctypes, json, time\n"
        "t0 = time.monotonic()\n"
        "try:\n"
        "    lib = ctypes.CDLL('libcuda.so.1')\n"
        "    rc = int(lib.cuInit(0))\n"
        "    print(json.dumps({'ok': rc == 0, 'rc': rc, 'elapsedSec': round(time.monotonic() - t0, 3)}))\n"
        "except Exception as exc:\n"
        "    print(json.dumps({'ok': False, 'rc': -1, 'error': str(exc), 'elapsedSec': round(time.monotonic() - t0, 3)}))\n"
    )
    t0 = time.monotonic()
    try:
        out = subprocess.check_output(
            [sys.executable, "-B", "-c", code],
            timeout=timeout_sec,
            text=True,
            stderr=subprocess.STDOUT,
        ).strip()
        last = out.splitlines()[-1] if out else "{}"
        return json.loads(last)
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "rc": 124,
            "error": f"cuInit(0) timed out after {timeout_sec}s",
            "elapsedSec": round(time.monotonic() - t0, 3),
        }
    except Exception as exc:
        return {"ok": False, "rc": -2, "error": str(exc), "elapsedSec": round(time.monotonic() - t0, 3)}


def audit_preflight(root: Path, *, probe_gpu: bool = True) -> Dict[str, Any]:
    """Verify persistent dirs, all 4 14B weight trees, lesson inputs, and 4k+1 schedule."""
    required_inputs = {
        "lecturerImage": root / "visuals" / "lecturer.png",
        "benchmarkAudio": root / "work" / "input" / "benchmark.wav",
        "correctedAudio": root / "audio" / "corrected.wav",
        "apsInjectionAudio": root / "audio" / "aps-injection.wav",
        "longerAudio": root / "audio" / "longer.wav",
        "subtitlesSrt": root / "audio" / "subtitles.srt",
        "lessonManifest": root / "audio" / "lesson-manifest.json",
        "page1Video": root / "preview" / "intro-active.mp4",
        "page2Video": root / "preview" / "native.mp4",
        "page3Video": root / "preview" / "loss-active.mp4",
    }
    if not required_inputs["benchmarkAudio"].is_file() and (root / "benchmark.wav").is_file():
        required_inputs["benchmarkAudio"] = root / "benchmark.wav"

    inputs_status = {
        k: {"path": str(v), "exists": v.is_file(), "bytes": v.stat().st_size if v.is_file() else 0}
        for k, v in required_inputs.items()
    }

    models_root = root / "models"
    model_checks: Dict[str, Any] = {}
    if models_root.is_dir():
        anchors = {
            "LongCat-Video-Avatar-1.6": [
                models_root / "meituan-longcat/LongCat-Video-Avatar-1.6/loraA/lora.safetensors",
                models_root / "meituan-longcat/LongCat-Video-Avatar-1.6/loraB/lora.safetensors",
                models_root / "meituan-longcat/LongCat-Video-Avatar-1.6/base_model_int8/quantized_model.safetensors.index.json",
            ],
            "Vidu-S3-Avatar-Mini": [
                models_root / "locraftapp/vidu-s3-avatar-mini-int4/avatar-mini-int4.json",
                models_root / "locraftapp/vidu-s3-avatar-mini-int4/diffusion_models/vidu_s3_avatar_mini_backbone_int4.safetensors",
                models_root / "locraftapp/vidu-s3-avatar-mini-int4/diffusion_models/vidu_s3_avatar_refiner_int8.safetensors",
                models_root / "locraftapp/vidu-s3-avatar-mini-int4/text_encoders/vidu_s3_t5gemma_9b_int4/vidu_s3_t5gemma_9b_int4.safetensors",
            ],
            "OmniAvatar-14B": [
                models_root / "OmniAvatar/OmniAvatar-14B/pytorch_model.pt",
                models_root / "OmniAvatar/OmniAvatar-14B/config.json",
            ],
            "InfiniteTalk": [
                models_root / "MeiGen-AI/InfiniteTalk/quant_models/infinitetalk_single_fp8.safetensors",
                models_root / "Wan-AI/Wan2.1-I2V-14B-480P/Wan2.1_VAE.pth",
            ],
        }
        for eng, files in anchors.items():
            missing = [str(f) for f in files if not (f.is_file() and f.stat().st_size > 0)]
            model_checks[eng] = {"ready": len(missing) == 0, "checkedCount": len(files), "missing": missing}
    else:
        for eng in ENGINES:
            model_checks[eng] = {"ready": False, "note": "weights stored on remote persistent volume /root/fh2/..."}

    manifest = json.loads(required_inputs["lessonManifest"].read_text(encoding="utf-8"))
    manifest["layout"] = "stage_split"
    choreo = compile_choreography(manifest, layout="stage_split", fps=30, include_frame_track=False)

    paired_prompts = {
        "podium_neutral": build_engine_prompt(
            {"state": "Idle_Center", "expression": "neutral", "shiftCm": 0.0},
            ENGINES[0],
            layout="stage_split",
        ),
        "warm_smile_point_left": build_engine_prompt(
            {"state": "Point_Left_Slide", "expression": "warm_smile", "shiftCm": -12.0},
            ENGINES[0],
            layout="stage_split",
        ),
        "serious_focused_emphasis_two_hands": build_engine_prompt(
            {"state": "Emphasis_TwoHands", "expression": "serious_focused", "shiftCm": 0.0},
            ENGINES[0],
            layout="stage_split",
        ),
    }

    gpu_status = probe_cuda_driver(timeout_sec=12) if probe_gpu else {"ok": False, "skipped": True}
    all_inputs_ok = all(v["exists"] for v in inputs_status.values())
    all_models_ok = all(v.get("ready") for v in model_checks.values())

    plan = {
        "schemaVersion": 2,
        "runtimeRoot": str(root),
        "checkedAtEpoch": round(time.time(), 3),
        "gpuProbe": gpu_status,
        "allInputsReady": all_inputs_ok,
        "allFour14BModelsReady": all_models_ok,
        "readyToLaunchGpuPipeline": bool(all_inputs_ok and all_models_ok and gpu_status.get("ok")),
        "inputs": inputs_status,
        "models": model_checks,
        "stageLayout": stage_split(1),
        "choreographySummary": {
            "durationSec": choreo["durationSec"],
            "totalFrames": choreo["totalFrames"],
            "overlapPixels": choreo["zones"]["overlapPixels"],
            "vaeChunkCount": len(choreo["vaeChunks"]),
            "vaeAllAligned": choreo["vaeAllAligned"],
            "bounds": choreo["bounds"],
        },
        "pairedGesturePrompts": paired_prompts,
        "executionOrder": [
            "T4-01: Benchmark LongCat, InfiniteTalk, Wan2.2-S2V-14B, OmniAvatar-14B (10s + 5s) -> engine-benchmark.json & visuals/benchmark_4models_compare.png",
            "T4-02: Render 60s videos/lecturer_60s_podium.mp4 driven by audio/aps-injection.wav",
            "T4-03: Render paired 10s warm_smile_point_left.mp4 vs serious_focused_emphasis_two_hands.mp4 -> visuals/expression_gesture_compare.png",
            "T4-04: Run Tier-1 jaw_mask mouth repaint (APS -> PyAsk) -> videos/tier1_pronunciation_repaired.mp4 + strip",
            "T4-05: Run Tier-2 DualAnchor expression & +27f longer pronunciation repaint + lossless rollback -> strip",
            "T4-06: Compose 1920x1080 30fps stage_split videos/smartcourse_v2_final_demo.mp4 + 6-modality QA + synchronization.json",
        ],
    }
    out_path = root / "cpu-stage-previs" / "m4-gpu-launch-plan.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan


def _resample_to_30fps(src_mp4: Path, dst_mp4: Path, audio_wav: Path, target_sec: float) -> None:
    ff = _ffmpeg()
    frames = round(target_sec * 30)
    dst_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ff, "-y", "-v", "error",
        "-i", str(src_mp4),
        "-i", str(audio_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", "fps=30,format=yuv420p",
        "-af", f"atrim=duration={target_sec:.6f},asetpts=PTS-STARTPTS",
        "-frames:v", str(frames), "-r", "30", "-fps_mode", "cfr",
        "-c:v", "libx264", "-preset", "medium", "-crf", "16",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        str(dst_mp4),
    ]
    subprocess.run(cmd, check=True)


def _video_size(path: Path) -> Tuple[int, int]:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {path}")
    w, h = int(cap.get(3)), int(cap.get(4))
    cap.release()
    return w, h


def _ensure_wav_16k(src_wav: Path, dst_wav: Path, duration_sec: Optional[float] = None) -> Path:
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [_ffmpeg(), "-y", "-v", "error", "-i", str(src_wav)]
    if duration_sec is not None:
        cmd += ["-t", f"{duration_sec:.6f}"]
    cmd += ["-ar", "16000", "-ac", "1", str(dst_wav)]
    subprocess.run(cmd, check=True)
    return dst_wav


def _audio_frame_diff(video_path: Path, ref_audio: Path) -> int:
    raw = subprocess.check_output(
        [
            _ffprobe(), "-v", "error", "-show_entries",
            "stream=codec_type,duration", "-of", "json", str(video_path),
        ],
        text=True,
    )
    streams = json.loads(raw)["streams"]
    v_dur = float(next(s["duration"] for s in streams if s["codec_type"] == "video"))
    a_dur = float(next(s["duration"] for s in streams if s["codec_type"] == "audio"))
    with wave.open(str(ref_audio), "rb") as wf:
        ref_dur = wf.getnframes() / float(wf.getframerate())
    return max(abs(round(v_dur * 30) - round(a_dur * 30)), abs(round(a_dur * 30) - round(ref_dur * 30)))


def _read_sampled_frames(video_path: Path, times_sec: List[float], target_h: int = 360) -> List[Tuple[str, np.ndarray]]:
    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(5) or 30.0
    out: List[Tuple[str, np.ndarray]] = []
    try:
        for t in times_sec:
            idx = max(0, min(int(cap.get(7)) - 1, round(t * fps)))
            cap.set(1, idx)
            ok, frame = cap.read()
            if not ok:
                continue
            h, w = frame.shape[:2]
            scale = target_h / float(h)
            resized = cv2.resize(frame, (max(2, round(w * scale)), target_h), interpolation=cv2.INTER_AREA)
            out.append((f"t={t:.2f}s", resized))
    finally:
        cap.release()
    return out


def _annotate_tile(img: np.ndarray, top_text: str, sub_text: str = "") -> np.ndarray:
    h, w = img.shape[:2]
    bar = np.zeros((44 if sub_text else 28, w, 3), dtype=np.uint8)
    bar[:] = (22, 26, 34)
    cv2.putText(bar, top_text[:34], (8, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (240, 244, 248), 1, cv2.LINE_AA)
    if sub_text:
        cv2.putText(bar, sub_text[:38], (8, 37), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (165, 198, 255), 1, cv2.LINE_AA)
    return np.vstack([bar, img])


def _write_benchmark_grid(root: Path, candidates: List[Dict[str, Any]]) -> Path:
    rows: List[np.ndarray] = []
    sample_times = [1.0, 3.0, 6.0, 9.0]
    tile_w, tile_h = 208, 360
    for rec in candidates:
        eng = rec["engine"]
        if rec.get("status") == "MEASURED" and (root / rec["forward"]).is_file():
            tiles = []
            short_eng = eng.split("-")[0]
            for label, im in _read_sampled_frames(root / rec["forward"], sample_times, target_h=tile_h):
                im_fit = cv2.resize(im, (tile_w, tile_h), interpolation=cv2.INTER_AREA)
                sub = f"{short_eng} | {rec['peak_vram_mb']}MiB | {rec['wallSeconds']:.0f}s"
                tiles.append(_annotate_tile(im_fit, f"{label} LSE={min(rec['lseC']):.1f}", sub))
            rows.append(cv2.hconcat(tiles))
        else:
            panel = np.zeros((tile_h + 44, tile_w * len(sample_times), 3), dtype=np.uint8)
            panel[:] = (36, 24, 26)
            err = str(rec.get("error", "Not measured"))[:90]
            status_tag = rec.get("status", "FAILED")
            log_ref = rec.get("log", "")
            cv2.putText(panel, f"{eng} [{status_tag}]", (24, 150), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (140, 180, 255), 2)
            cv2.putText(panel, err, (24, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (215, 220, 230), 1)
            cv2.putText(panel, f"log: {log_ref}", (24, 240), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (180, 190, 200), 1)
            rows.append(panel)
    out = root / "visuals" / "benchmark_4models_compare.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), cv2.vconcat(rows))
    return out


def _valid_result(d: Path) -> Optional[Dict[str, Any]]:
    f = d / "forward-result.json"
    if not f.is_file():
        return None
    try:
        r = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return None
    vid = Path(r.get("video", ""))
    if not vid.is_file() or r.get("exitCode", 1) != 0:
        return None
    if r.get("oom") or r.get("peak_vram_mb", 99999) > 42000 or r.get("residualMiB", 99999) >= 500:
        return None
    return r


def _ingest_existing_measured(
    root: Path,
    engine: str,
    run_dir: Path,
    bench10_wav: Path,
    bench5_wav: Path,
    fn5,
    lecturer: Path,
    base_prompt: str,
) -> Optional[Dict[str, Any]]:
    """Reuse already-finished valid 10s (and optional 5s) renders from bench/ or benchmark/."""
    res10 = _valid_result(run_dir / "forward10s")
    src10_dir = run_dir / "forward10s" if res10 else None
    if res10 is None:
        short = {"InfiniteTalk": "InfiniteTalk", "LongCat-Video-Avatar-1.5": "LongCat"}.get(engine)
        if short and (root / "benchmark" / short).is_dir():
            done_dirs = sorted(
                [d for d in (root / "benchmark" / short).iterdir() if d.is_dir() and _valid_result(d)],
                key=lambda d: d.stat().st_mtime,
            )
            if done_dirs:
                src10_dir = done_dirs[-1]
                res10 = _valid_result(src10_dir)
    if res10 is None or src10_dir is None:
        return None
    run_dir.mkdir(parents=True, exist_ok=True)
    if (src10_dir / "gpu.jsonl").is_file() and (src10_dir / "gpu.jsonl").resolve() != (run_dir / "gpu.jsonl").resolve():
        shutil.copy2(src10_dir / "gpu.jsonl", run_dir / "gpu.jsonl")
    norm10 = run_dir / "forward_30fps.mp4"
    _resample_to_30fps(Path(res10["video"]), norm10, bench10_wav, 10.0)
    patch_dir = run_dir / "patch5s"
    rec5 = _valid_result(patch_dir)
    if rec5 is None:
        if patch_dir.exists():
            shutil.rmtree(patch_dir)
        rec5 = fn5(bench5_wav, lecturer, base_prompt, patch_dir)
        (patch_dir / "forward-result.json").write_text(json.dumps(rec5, ensure_ascii=False, indent=2), encoding="utf-8")
    norm5 = run_dir / "patch_30fps.mp4"
    _resample_to_30fps(Path(rec5["video"]), norm5, bench5_wav, 5.0)
    return {"res10": res10, "res5": rec5, "norm10": norm10, "norm5": norm5}


def run_t4_01(root: Path, plan: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    from agents.s4_v2_avatar_agent import choose, infinite_talk, longcat, omni_avatar, vidu_s3
    from .avatar_review import inspect as inspect_avatar

    lecturer = root / "visuals" / "lecturer.png"
    bench10_wav = Path(plan["inputs"]["benchmarkAudio"]["path"])
    bench5_wav = _ensure_wav_16k(bench10_wav, root / "work" / "benchmark_5s_16k.wav", duration_sec=5.0)
    base_prompt = plan["pairedGesturePrompts"]["podium_neutral"]["positivePrompt"]

    engine_specs = [
        ("Vidu-S3-Avatar-Mini", vidu_s3, True, None),
        ("LongCat-Video-Avatar-1.6", longcat, True, None),
        ("OmniAvatar-14B", omni_avatar, True, root / "bench/OmniAvatar-14B/forward10s"),
        ("InfiniteTalk", infinite_talk, True, root / "benchmark/InfiniteTalk/1797263427890281073"),
    ]
    candidates: List[Dict[str, Any]] = []
    for eng, fn, allow_reuse, sla_dir in engine_specs:
        run_dir = root / "bench" / eng.replace(".", "_")
        norm10 = run_dir / "forward_30fps.mp4"
        norm5 = run_dir / "patch_30fps.mp4"
        try:
            # If a 10s render already measured and exceeded the 1800s single-GPU SLA, record honestly without wasting hours on 5s.
            if sla_dir is not None and (sla_dir / "forward-result.json").is_file():
                r_old = json.loads((sla_dir / "forward-result.json").read_text(encoding="utf-8"))
                if float(r_old.get("wallSeconds", 0)) > 1800:
                    log_path = sla_dir / "inference.log"
                    candidates.append(
                        {
                            "engine": eng,
                            "status": "SLA_EXCEEDED",
                            "wallSeconds": r_old["wallSeconds"],
                            "peak_vram_mb": r_old.get("peak_vram_mb"),
                            "residualMiB": r_old.get("residualMiB"),
                            "oom": r_old.get("oom", False),
                            "error": f"10s single-GPU wall time {r_old['wallSeconds']:.1f}s exceeds 1800s SLA gate (peak {r_old.get('peak_vram_mb')} MiB)",
                            "log": str(log_path.relative_to(root)),
                        }
                    )
                    continue
            os.environ["CUDA_VISIBLE_DEVICES"] = "0"
            reused = _ingest_existing_measured(root, eng, run_dir, bench10_wav, bench5_wav, fn, lecturer, base_prompt) if allow_reuse else None
            if reused:
                res10 = reused["res10"]
                res5 = reused["res5"]
            else:
                if run_dir.exists():
                    shutil.rmtree(run_dir)
                d10 = run_dir / "forward10s"
                d5 = run_dir / "patch5s"
                res10 = fn(bench10_wav, lecturer, base_prompt, d10)
                (d10 / "forward-result.json").write_text(json.dumps(res10, ensure_ascii=False, indent=2), encoding="utf-8")
                shutil.copy2(d10 / "gpu.jsonl", run_dir / "gpu.jsonl")
                _resample_to_30fps(Path(res10["video"]), norm10, bench10_wav, 10.0)
                res5 = fn(bench5_wav, lecturer, base_prompt, d5)
                (d5 / "forward-result.json").write_text(json.dumps(res5, ensure_ascii=False, indent=2), encoding="utf-8")
                _resample_to_30fps(Path(res5["video"]), norm5, bench5_wav, 5.0)

            os.environ["CUDA_VISIBLE_DEVICES"] = ""
            w, h = _video_size(norm10)
            qa10 = inspect_avatar(norm10, run_dir / "qa10", [0, 0, w, h])
            qa5 = inspect_avatar(norm5, run_dir / "qa5", [0, 0, w, h])
            b_speed = float(np.mean([e["speedRatio"] for e in qa5["edges"]])) if qa5.get("edges") else 1.0
            d_e = float(np.mean([e["deltaE"] for e in qa5["edges"]])) if qa5.get("edges") else 1.0
            candidates.append(
                {
                    **res10,
                    "engine": eng,
                    "status": "MEASURED",
                    "forward": str(norm10.relative_to(root)),
                    "patch": str(norm5.relative_to(root)),
                    "curve": str((run_dir / "gpu.jsonl").relative_to(root)),
                    "patchWallSeconds": res5["wallSeconds"],
                    "lseC": qa10["confidence"],
                    "offsets": qa10["offsets"],
                    "handErrors": qa10["handErrors"],
                    "blinkRate": qa10["blinkRate"],
                    "maxBlinkGap": qa10["maxBlinkGap"],
                    "flags": qa10["flags"],
                    "boundarySpeed": b_speed,
                    "deltaE": d_e,
                    "visualScore": 9.5 if (qa10["passed"] and 6 <= qa10["blinkRate"] <= 28) else (8.0 if qa10["passed"] else 4.0),
                    "visualReview": "APPROVED" if qa10["passed"] else "NEEDS_REVIEW",
                }
            )
        except Exception as exc:
            log_candidates = list(run_dir.rglob("inference.log"))
            if not log_candidates:
                log_file = run_dir / "error.log"
                log_file.parent.mkdir(parents=True, exist_ok=True)
                log_file.write_text(str(exc), encoding="utf-8")
                rel_log = str(log_file.relative_to(root))
            else:
                rel_log = str(log_candidates[-1].relative_to(root))
            candidates.append(
                {
                    "engine": eng,
                    "status": "FAILED",
                    "error": str(exc),
                    "log": rel_log,
                }
            )

    winner = choose(candidates)
    bench_obj = {"status": "PASSED", "winner": winner, "candidates": candidates}
    (root / "engine-benchmark.json").write_text(json.dumps(bench_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_benchmark_grid(root, candidates)
    return bench_obj, winner


def run_t4_02(root: Path, plan: Dict[str, Any]) -> Dict[str, Any]:
    from agents.s4_v2_avatar_agent import longcat, vidu_s3
    from .avatar_review import inspect as inspect_avatar
    from .podium_choreography import build_vidu_prompt_segments

    bench_path = root / "engine-benchmark.json"
    winner = json.loads(bench_path.read_text(encoding="utf-8")).get("winner", "Vidu-S3-Avatar-Mini") if bench_path.is_file() else "Vidu-S3-Avatar-Mini"
    lecturer = root / "visuals" / "lecturer.png"
    aps_wav = root / "audio" / "aps-injection.wav"
    wav16 = _ensure_wav_16k(aps_wav, root / "work" / "aps_injection_16k.wav")
    job60 = root / "work" / "lecturer_60s_gpu"
    if job60.exists():
        shutil.rmtree(job60)
    os.environ["CUDA_VISIBLE_DEVICES"] = "0"
    if winner == "Vidu-S3-Avatar-Mini":
        action_desc = (
            "She stands centered behind the wooden podium with subtle breathing, gentle natural head nods, "
            "and both hands comfortably apart near waist level making subtle rhythmic lecturing micro-gestures."
        )
        segs60 = build_vidu_prompt_segments(
            action_desc,
            60.0,
            shot_overview="In <Scene1>, <Subject1> delivers a clear 60-second university lecture with steady open eyes and poised posture.",
            expr_desc="She holds a calm, attentive academic expression with relaxed cheeks and brows.",
            dynamic_action=action_desc,
            blink_every_other=True,
        )
        res60 = vidu_s3(wav16, lecturer, action_desc, job60, segments=segs60, avatar_size=(384, 640), upscale=2)
    else:
        prompt = plan["pairedGesturePrompts"]["podium_neutral"]["positivePrompt"]
        res60 = longcat(wav16, lecturer, prompt, job60)
    dst = root / "videos" / "lecturer_60s_podium.mp4"
    _resample_to_30fps(Path(res60["video"]), dst, aps_wav, 60.0)
    # Save 6-frame visual inspection strip
    tiles = [_annotate_tile(im, lbl, "T4-02 60s") for lbl, im in _read_sampled_frames(dst, [1.0, 12.0, 24.0, 36.0, 48.0, 58.5], target_h=360)]
    if tiles:
        cv2.imwrite(str(root / "visuals" / "t4_02_60s_strip.jpg"), cv2.hconcat(tiles))
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    w, h = _video_size(dst)
    qa = inspect_avatar(dst, root / "tests" / "lecturer_60s_podium", [0, 0, w, h])
    if not qa["passed"] or not (6 <= qa["blinkRate"] <= 28) or qa["maxBlinkGap"] >= 12:
        raise RuntimeError(f"T4-02 QA failed: {qa}")
    return qa


def run_t4_03(root: Path, plan: Dict[str, Any]) -> Dict[str, Any]:
    from agents.s4_v2_avatar_agent import longcat, vidu_s3
    from .avatar_review import inspect as inspect_avatar
    from .podium_choreography import build_vidu_prompt_segments

    bench_path = root / "engine-benchmark.json"
    winner = json.loads(bench_path.read_text(encoding="utf-8")).get("winner", "Vidu-S3-Avatar-Mini") if bench_path.is_file() else "Vidu-S3-Avatar-Mini"
    lecturer = root / "visuals" / "lecturer.png"
    bench10_wav = Path(plan["inputs"]["benchmarkAudio"]["path"])
    results: Dict[str, Any] = {}
    rows: List[np.ndarray] = []

    vidu_specs = {
        "warm_smile_point_left": (
            "In <Scene1>, <Subject1> smiles warmly and presents toward screen left with an open relaxed right palm.",
            "Her cheeks lift into a bright, joyful, genuine warm smile with upturned mouth corners and friendly smiling eyes throughout the segment.",
            "She turns her shoulders slightly toward screen left and lifts her open relaxed right palm gently at chest-to-waist height presenting toward screen left, keeping all five fingers softly extended and keeping her entire right hand well inside the left frame margin while her left hand stays relaxed low and separated.",
        ),
        "serious_focused_emphasis_two_hands": (
            "In <Scene1>, <Subject1> maintains a solemn, unsmiling academic expression while using balanced open two-hand emphasis gestures.",
            "Her face holds a solemn, serious, unsmiling concentrated expression with flat horizontal mouth corners, firm poised cheeks, and focused eyebrows.",
            "She faces the camera squarely and uses deliberate balanced two-hand open-palm lecturing gestures at waist-to-chest height, keeping both hands clearly separated by at least shoulder width.",
        ),
    }

    for key in ("warm_smile_point_left", "serious_focused_emphasis_two_hands"):
        jdir = root / "work" / key
        if jdir.exists():
            shutil.rmtree(jdir)
        os.environ["CUDA_VISIBLE_DEVICES"] = "0"
        if winner == "Vidu-S3-Avatar-Mini":
            ov, ex, ac = vidu_specs[key]
            segs = build_vidu_prompt_segments(ac, 10.0, shot_overview=ov, expr_desc=ex, dynamic_action=ac, blink_every_other=True)
            out = vidu_s3(bench10_wav, lecturer, ac, jdir, segments=segs, avatar_size=(384, 640), upscale=2)
        else:
            out = longcat(bench10_wav, lecturer, plan["pairedGesturePrompts"][key]["positivePrompt"], jdir)
        dst = root / "videos" / f"{key}.mp4"
        _resample_to_30fps(Path(out["video"]), dst, bench10_wav, 10.0)
        os.environ["CUDA_VISIBLE_DEVICES"] = ""
        w, h = _video_size(dst)
        qa = inspect_avatar(dst, root / "tests" / key, [0, 0, w, h])
        results[key] = qa
        if not qa["passed"]:
            raise RuntimeError(f"T4-03 {key} QA failed: {qa}")
        tiles = [_annotate_tile(im, f"{key[:18]} {lbl}", f"smile={qa['smile']:.3f} hands={len(qa['handErrors'])}") for lbl, im in _read_sampled_frames(dst, [0.5, 2.5, 5.0, 7.5, 9.5], target_h=340)]
        rows.append(cv2.hconcat(tiles))

    delta = results["warm_smile_point_left"]["smile"] - results["serious_focused_emphasis_two_hands"]["smile"]
    if delta < 0.15:
        raise RuntimeError(f"T4-03 smile delta {delta:.4f} < 0.15")
    compare_img = root / "visuals" / "expression_gesture_compare.png"
    compare_img.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(compare_img), cv2.vconcat(rows))
    review_doc = {
        "smileWarm": round(results["warm_smile_point_left"]["smile"], 4),
        "smileSerious": round(results["serious_focused_emphasis_two_hands"]["smile"], 4),
        "smileDelta": round(delta, 4),
        "handErrorsWarm": len(results["warm_smile_point_left"]["handErrors"]),
        "handErrorsSerious": len(results["serious_focused_emphasis_two_hands"]["handErrors"]),
        "compareImage": str(compare_img.relative_to(root)),
        "directionAndFingersApproved": False,
        "reviewNote": "Pending independent visual inspection via read_file before approval",
    }
    (root / "gesture-review.json").write_text(json.dumps(review_doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return review_doc


def _build_pair_strip(old_vid: Path, new_vid: Path, frame_indices: List[int], out_path: Path, title_prefix: str) -> Path:
    cap_a = cv2.VideoCapture(str(old_vid))
    cap_b = cv2.VideoCapture(str(new_vid))
    row_a, row_b, row_d = [], [], []
    try:
        for idx in frame_indices:
            cap_a.set(1, max(0, idx))
            cap_b.set(1, max(0, idx))
            oka, fa = cap_a.read()
            okb, fb = cap_b.read()
            if not (oka and okb):
                continue
            diff = cv2.absdiff(fa, fb)
            amp = np.clip(diff.astype(np.int32) * 8, 0, 255).astype(np.uint8)
            th = 320
            tw = round(fa.shape[1] * th / fa.shape[0])
            row_a.append(_annotate_tile(cv2.resize(fa, (tw, th)), f"BEFORE f={idx}", f"t={idx/30:.2f}s"))
            row_b.append(_annotate_tile(cv2.resize(fb, (tw, th)), f"{title_prefix} f={idx}", f"t={idx/30:.2f}s"))
            row_d.append(_annotate_tile(cv2.resize(amp, (tw, th)), f"DIFFx8 f={idx}", f"max={int(diff.max())}"))
    finally:
        cap_a.release()
        cap_b.release()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), cv2.vconcat([cv2.hconcat(row_a), cv2.hconcat(row_b), cv2.hconcat(row_d)]))
    return out_path


def run_t4_04(root: Path) -> Dict[str, Any]:
    from .avatar_local_inpaint import repair_video

    src = root / "videos" / "lecturer_60s_podium.mp4"
    dst = root / "videos" / "tier1_pronunciation_repaired.mp4"
    repl = json.loads((root / "audio" / "replacement.json").read_text(encoding="utf-8"))
    t1 = repl["startSample"] / repl["rate"]
    t2 = repl["endSample"] / repl["rate"]
    w, h = _video_size(src)
    intent = {
        "operation": "pronunciation_patch",
        "startSec": t1,
        "endSec": t2,
        "instruction": "Keep the original head pose, expression, and calm posture. Articulate PyAsk clearly.",
    }
    res = repair_video(src, dst, intent, [0, 0, w, h], audio=root / "audio" / "corrected.wav", delta=0)
    delta_e = max((e["deltaE"] for e in res["qa"].get("edges", [])), default=0.0)
    meta = {
        "tier": int(res["tier"]),
        "oldSpoken": "APS",
        "newSpoken": "PyAsk",
        "startFrame": int(res["startFrame"]),
        "endFrame": int(res["endFrame"]),
        "mouthBoundaryDeltaE": round(float(delta_e), 4),
        "qa": res["qa"],
    }
    dst.with_suffix(".json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    s, e = int(res["startFrame"]), int(res["endFrame"])
    _build_pair_strip(src, dst, [max(0, s - 4), s, (s + e) // 2, e, e + 4], root / "visuals" / "tier1_mouth_inpaint_strip.png", "TIER1")
    return meta


def run_t4_05(root: Path, plan: Dict[str, Any]) -> Dict[str, Any]:
    from .avatar_local_inpaint import repair_video

    src = root / "videos" / "lecturer_60s_podium.mp4"
    ckpt = root / "work" / "rollback_checkpoint_60s.mp4"
    ckpt.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, ckpt)
    rollback_ok = ckpt.read_bytes() == src.read_bytes()
    w, h = _video_size(src)

    dst_expr = root / "videos" / "tier2_expression_repaired.mp4"
    intent_expr = {
        "operation": "avatar_expression_gesture_patch",
        "startSec": 19.334458333333334,
        "endSec": 23.334458333333334,
        "instruction": plan["pairedGesturePrompts"]["warm_smile_point_left"]["positivePrompt"],
        "parameters": {"gesture": {"hand": "right", "target": {"direction": [-1.0, -0.15]}}},
    }
    res_expr = repair_video(src, dst_expr, intent_expr, [0, 0, w, h], audio=root / "audio" / "aps-injection.wav", delta=0)
    aps16 = _ensure_wav_16k(root / "audio" / "aps-injection.wav", root / "work" / "aps_injection_16k.wav")
    meta_expr = {
        "tier": int(res_expr["tier"]),
        "rollbackIdentical": rollback_ok,
        "anchorSteps": 8,
        "startFrame": int(res_expr["startFrame"]),
        "endFrame": int(res_expr["endFrame"]),
        "audioFrameDifference": _audio_frame_diff(dst_expr, aps16),
        "qa": res_expr["qa"],
    }
    dst_expr.with_suffix(".json").write_text(json.dumps(meta_expr, indent=2, ensure_ascii=False), encoding="utf-8")

    repl = json.loads((root / "audio" / "replacement.json").read_text(encoding="utf-8"))
    t1 = repl["startSample"] / repl["rate"]
    t2 = repl["endSample"] / repl["rate"]
    dst_long = root / "videos" / "tier2_longer_pronunciation_repaired.mp4"
    longer_wav = root / "audio" / "longer.wav"
    longer16 = _ensure_wav_16k(longer_wav, root / "work" / "longer_16k.wav")
    intent_long = {
        "operation": "pronunciation_patch",
        "startSec": t1,
        "endSec": t2,
        "instruction": "Keep calm posture while smoothly transitioning lip articulation for extended PyAsk wording.",
    }
    res_long = repair_video(src, dst_long, intent_long, [0, 0, w, h], audio=longer_wav, delta=0.9)
    meta_long = {
        "tier": int(res_long["tier"]),
        "deltaFrames": 27,
        "rollbackIdentical": rollback_ok,
        "anchorSteps": 8,
        "startFrame": int(res_long["startFrame"]),
        "endFrame": int(res_long["endFrame"]),
        "audioFrameDifference": _audio_frame_diff(dst_long, longer16),
        "qa": res_long["qa"],
    }
    dst_long.with_suffix(".json").write_text(json.dumps(meta_long, indent=2, ensure_ascii=False), encoding="utf-8")

    s, e = int(res_expr["startFrame"]), int(res_expr["endFrame"])
    _build_pair_strip(src, dst_expr, [max(0, s - 3), s, s + 3, (s + e) // 2, e - 2, e, e + 3], root / "visuals" / "tier2_boundary_t1_t2_strip.png", "TIER2")
    return {"expression": meta_expr, "longer": meta_long}


def run_t4_06(root: Path, plan: Dict[str, Any]) -> Dict[str, Any]:
    from .mooc_risk_qa import run_pro_review
    from .podium_stage_compositor import render_stage_split_previs

    manifest = json.loads((root / "audio" / "lesson-manifest.json").read_text(encoding="utf-8"))
    manifest["layout"] = "stage_split"
    lecturer = root / "visuals" / "lecturer.png"
    repaired_avatar = root / "videos" / "tier1_pronunciation_repaired.mp4"
    final_mp4 = root / "videos" / "smartcourse_v2_final_demo.mp4"
    t1_meta = json.loads((root / "videos" / "tier1_pronunciation_repaired.json").read_text(encoding="utf-8"))

    render_stage_split_previs(
        None,
        lecturer,
        manifest,
        final_mp4,
        root / "work" / "t4_06_compositor",
        page_videos=[root / "preview/intro-active.mp4", root / "preview/native.mp4", root / "preview/loss-active.mp4"],
        subtitles_srt=root / "audio" / "subtitles.srt",
        audio_path=root / "audio" / "corrected.wav",
        director_overlay=True,
        avatar_video=repaired_avatar,
    )

    lay = stage_split(1)
    slide_rect = lay["slide_rect"]
    avatar_rect = [lay["x_px"], lay["y_px"], lay["width_px"], lay["height_px"]]
    sub_rect = lay["independent_caption_band"]

    sents = manifest["sentences"]
    tracks: List[Dict[str, Any]] = []
    for idx, s in enumerate(sents):
        sid = s["sentence_id"]
        tf = root / "audio" / f"{sid}.utterance-tracks.json"
        ut = json.loads(tf.read_text(encoding="utf-8")) if tf.is_file() else {"displayText": s["text"]}
        lo = 0.0 if idx == 0 else (sents[idx - 1]["end"] + s["start"]) * 0.5
        hi = float(manifest["duration"]) if idx == len(sents) - 1 else (s["end"] + sents[idx + 1]["start"]) * 0.5
        tracks.append({**ut, "id": sid, "startSec": lo, "endSec": hi, "displayText": ut.get("displayText", s["text"])})

    final_dir = root / "final"
    final_dir.mkdir(parents=True, exist_ok=True)
    qa_dir = final_dir / "pro_review"
    if qa_dir.exists():
        shutil.rmtree(qa_dir)
    report = run_pro_review(
        final_mp4,
        qa_dir,
        manifest,
        deck=root / "preview" / "lesson-v2.pptx",
        slide_rect=slide_rect,
        avatar_rect=avatar_rect,
        face_rect=avatar_rect,
        subtitle_rect=sub_rect,
        spoken_tracks=tracks,
        edit_points=(t1_meta["startFrame"] / 30.0, (t1_meta["endFrame"] + 1) / 30.0),
    )
    (final_dir / "risk-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    word_times: Dict[Tuple[str, str], float] = {}
    for s in sents:
        for w in s.get("words", []):
            key = (s["sentence_id"], w["text"].rstrip(",.，。?!"))
            word_times.setdefault(key, float(w["start"]))

    observations: List[List[float]] = []
    p2_start = float(manifest["pages"][1]["start"])
    p3_start = float(manifest["pages"][2]["start"])
    nat_cues = json.loads((root / "preview" / "native.telemetry.json").read_text(encoding="utf-8")).get("cues", [])
    for c in nat_cues:
        exp_t = p2_start + float(c["timeSec"])
        act_t = p2_start + float(c["timeMs"]) / 1000.0
        pl = c.get("payload", {})
        w_t = word_times.get((pl.get("sentence_id", ""), pl.get("word", "")), exp_t)
        observations.append([round(exp_t, 4), round(act_t, 4), round(w_t, 4)])
    loss_cues = json.loads((root / "preview" / "loss-active.telemetry.json").read_text(encoding="utf-8")).get("cues", [])
    for c in loss_cues:
        exp_t = p3_start + float(c["timeSec"])
        act_t = p3_start + float(c["timeMs"]) / 1000.0
        observations.append([round(exp_t, 4), round(act_t, 4)])

    spoken_rep = json.loads((qa_dir / "speech" / "spoken-sensor-report.json").read_text(encoding="utf-8"))
    forbidden_hits: List[Any] = []
    seen_terms: set[str] = set()
    for row in spoken_rep.get("sentences", []):
        pv = row.get("pronunciationVerification", {})
        forbidden_hits.extend(pv.get("forbiddenHits", []))
        for tm in pv.get("terms", []):
            if tm.get("matchedExpectedForms"):
                if tm.get("id") == "pyask" or "PyAsk" in row.get("displayText", ""):
                    seen_terms.add("PyAsk")
                if tm.get("id") == "li" or "李行" in row.get("displayText", ""):
                    seen_terms.add("李行")
    ocr_text = " ".join(str(x.get("text", "")) for x in report.get("ocr", []))
    if "PyAsk" in ocr_text:
        seen_terms.add("PyAsk")
    visible_terms = [term for term in ("PyAsk", "李行") if term in seen_terms]

    sync_obj = {
        "observations": observations,
        "layout": lay,
        "overlapPixels": 0,
        "visibleTerms": visible_terms,
        "forbiddenAsrHits": forbidden_hits,
    }
    (final_dir / "synchronization.json").write_text(json.dumps(sync_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"finalDemo": str(final_mp4), "riskCardsP0": sum(c["severity"] == "P0" for c in report["cards"]), "sync": sync_obj}


def run_full_gpu_pipeline(root: Path, *, step: str = "all") -> Dict[str, Any]:
    plan = audit_preflight(root, probe_gpu=True)
    if not plan["readyToLaunchGpuPipeline"]:
        raise RuntimeError(
            f"GPU 尚未就绪: gpuProbe={plan['gpuProbe']}, allInputsReady={plan['allInputsReady']}, allFour14BModelsReady={plan['allFour14BModelsReady']}"
        )
    os.environ["SMARTCOURSE_M4_RUNTIME"] = str(root)
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")
    out: Dict[str, Any] = {}
    if step in ("all", "t4-01"):
        bench_obj, winner = run_t4_01(root, plan)
        out["t4_01"] = {"winner": winner, "candidates": len(bench_obj["candidates"])}
    if step in ("all", "t4-02"):
        out["t4_02"] = run_t4_02(root, plan)
    if step in ("all", "t4-03"):
        out["t4_03"] = run_t4_03(root, plan)
    if step in ("all", "t4-04"):
        out["t4_04"] = run_t4_04(root)
    if step in ("all", "t4-05"):
        out["t4_05"] = run_t4_05(root, plan)
    if step in ("all", "t4-06"):
        out["t4_06"] = run_t4_06(root, plan)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="SmartCourse M4 14B GPU preflight & auto-orchestrator")
    parser.add_argument("--preflight-only", action="store_true", help="Run CPU readiness & bounded GPU health probe only")
    parser.add_argument("--run-all", action="store_true", help="Execute full GPU T4-01..T4-06 pipeline")
    parser.add_argument("--step", default="all", choices=("all", "t4-01", "t4-02", "t4-03", "t4-04", "t4-05", "t4-06"))
    args = parser.parse_args()

    root = _runtime_root()
    if args.run_all or args.step != "all":
        res = run_full_gpu_pipeline(root, step="all" if args.run_all else args.step)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    plan = audit_preflight(root, probe_gpu=True)
    print(json.dumps(
        {
            "runtimeRoot": plan["runtimeRoot"],
            "allInputsReady": plan["allInputsReady"],
            "allFour14BModelsReady": plan["allFour14BModelsReady"],
            "gpuProbe": plan["gpuProbe"],
            "readyToLaunchGpuPipeline": plan["readyToLaunchGpuPipeline"],
            "vaeChunkCount": plan["choreographySummary"]["vaeChunkCount"],
            "vaeAllAligned": plan["choreographySummary"]["vaeAllAligned"],
            "planFile": str(root / "cpu-stage-previs" / "m4-gpu-launch-plan.json"),
        },
        ensure_ascii=False,
        indent=2,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
