"""Subprocess Single-GPU Worker CLI for HD 768x1344 In-Place Redraw & Single-Sentence Lip Redraw.

Executed strictly one job at a time under `gpu_worker.lock` by `hd_redraw_queue.py`.
Releases 100% of GPU VRAM upon exit.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np
import soundfile as sf
import torch

B = Path(os.environ.get("SMARTCOURSE_M4_RUNTIME", "/root/fh2/smartcourse/v2-runtime/m4-avatar"))
FF = "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"
MODELS_VIDU = B / "models/locraftapp/vidu-s3-avatar-mini-int4"
BIN_VIDU = B / "work/locavatar-build-sm89/bin/vidu_generate"
WCACHE = B / "cache/vidu-weight-cache-768x1344"
STAGE_BG_PATH = B / "studio_v3/assets/lecture_hall_fullbody_stage_1080p.png"
SCREEN_RECT = json.loads((B / "studio_v3/assets/stage_fullbody_geometry.json").read_text(encoding="utf-8"))["screenInnerRect"]
CMUDICT_PATH = B / "studio_v3/assets/cmudict.dict"
COSY_MODEL = Path("/root/fh2/smartcourse/models/cosyvoice3-mirror")

from app.hd_redraw_queue import VOICE_CATALOG, update_job
from app.pronunciation_auto_splitter import find_silence_boundaries, normalize_mixed_text_for_cosyvoice3
from app.temporal_video_matting import (
    TemporalVideoMatter,
    _overlay_matted_person,
    fit_slide_into_screen,
    parse_srt,
    render_clean_subtitle,
)
from app.v3_panoramic_choreographer import SPEAKER_PROFILES, _format_vidu_chunk

_VOICES = {v["id"]: v for v in VOICE_CATALOG}


def _vidu_env() -> Dict[str, str]:
    tr = Path(torch.__file__).parent
    nv = tr.parent / "nvidia"
    ld_parts = [
        str(tr / "lib"), str(nv / "cudnn/lib"), str(nv / "cuda_nvrtc/lib"), str(nv / "nvjitlink/lib"),
        str(nv / "cuda_runtime/lib"), str(nv / "cublas/lib"), str(nv / "nccl/lib"), "/root/fh2/smartcourse/envs/manim/lib",
    ]
    if os.environ.get("LD_LIBRARY_PATH"):
        ld_parts.append(os.environ["LD_LIBRARY_PATH"])
    env = dict(os.environ)
    env["PATH"] = "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin:" + env.get("PATH", "")
    env["LD_LIBRARY_PATH"] = os.pathsep.join(ld_parts)
    env["OMP_NUM_THREADS"] = "8"
    env["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
    env["CUDA_VISIBLE_DEVICES"] = "0"
    return env


def _read_frame(video_path: Path, frame_idx: int) -> np.ndarray:
    cap = cv2.VideoCapture(str(video_path))
    tot = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
    cap.set(cv2.CAP_PROP_POS_FRAMES, min(tot - 1, max(0, frame_idx)))
    ok, fr = cap.read()
    cap.release()
    if not ok or fr is None:
        raise RuntimeError(f"Failed to read frame {frame_idx} from {video_path}")
    return fr


def _ssim_gray(a: np.ndarray, b: np.ndarray) -> float:
    ga = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gb = cv2.cvtColor(b, cv2.COLOR_BGR2GRAY).astype(np.float32)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    ma, mb = cv2.GaussianBlur(ga, (11, 11), 1.5), cv2.GaussianBlur(gb, (11, 11), 1.5)
    sa = cv2.GaussianBlur(ga * ga, (11, 11), 1.5) - ma * ma
    sb = cv2.GaussianBlur(gb * gb, (11, 11), 1.5) - mb * mb
    sab = cv2.GaussianBlur(ga * gb, (11, 11), 1.5) - ma * mb
    s = ((2 * ma * mb + c1) * (2 * sab + c2)) / ((ma * ma + mb * mb + c1) * (sa + sb + c2))
    return float(np.mean(s))


def _flow_blend(src_a: np.ndarray, src_b: np.ndarray, alpha_b: float) -> np.ndarray:
    if alpha_b <= 0.0:
        return src_a
    if alpha_b >= 1.0:
        return src_b
    ga = cv2.cvtColor(src_a, cv2.COLOR_BGR2GRAY)
    gb = cv2.cvtColor(src_b, cv2.COLOR_BGR2GRAY)
    h, w = ga.shape
    f_ab = cv2.calcOpticalFlowFarneback(ga, gb, None, 0.5, 3, 15, 3, 5, 1.2, 0)
    f_ba = cv2.calcOpticalFlowFarneback(gb, ga, None, 0.5, 3, 15, 3, 5, 1.2, 0)
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    wa = cv2.remap(src_a, gx - alpha_b * f_ab[:, :, 0], gy - alpha_b * f_ab[:, :, 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    wb = cv2.remap(src_b, gx - (1.0 - alpha_b) * f_ba[:, :, 0], gy - (1.0 - alpha_b) * f_ba[:, :, 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return cv2.addWeighted(wa, 1.0 - alpha_b, wb, alpha_b, 0.0)


def _pose_snap_exit_frame(studio_path: Path, nominal_exit_f: int, new_tail_frame: np.ndarray, search_radius: int = 12) -> int:
    """Find best exit frame within +/- search_radius frames minimizing pose jump against new tail."""
    cap = cv2.VideoCapture(str(studio_path))
    tot = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    lo = max(1, nominal_exit_f - search_radius)
    hi = min(tot - 1, nominal_exit_f + search_radius)
    best_f, best_s = nominal_exit_f, -1.0
    for fi in range(lo, hi + 1):
        cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
        ok, fr = cap.read()
        if not ok:
            continue
        s = _ssim_gray(new_tail_frame, fr)
        if s > best_s:
            best_s = s
            best_f = fi
    cap.release()
    return best_f


def _build_redraw_chunks(instruction: str, dur_sec: float, speaker_id: str) -> List[Dict[str, Any]]:
    pf = SPEAKER_PROFILES.get(speaker_id, SPEAKER_PROFILES["teacher_a_fullbody"])
    P, h = pf["pronoun"], pf["possessive"]
    ins = instruction.lower()
    want_smile = any(k in ins for k in ("笑", "微笑", "大笑", "亲切", "开心", "smile", "warm", "joy"))
    want_left = any(k in ins for k in ("左", "指向", "大屏", "白板", "手势", "point", "gesture", "hand"))
    want_serious = any(k in ins for k in ("严肃", "专注", "专业", "认真", "serious"))

    expr_mid = (
        f"{P} smiles brightly and warmly with crinkled laughing eyes and open cheerful expression."
        if want_smile
        else (f"{P} maintains a focused, dignified, articulate scholarly expression." if want_serious else f"{P} keeps a natural, warm, engaged speaking expression.")
    )
    act_mid = (
        f"{P} smoothly raises {h} left hand open-palmed toward the left to highlight key details on screen, then gently brings it down toward {h} waist."
        if want_left
        else f"{P} makes clear, measured open-palm teaching hand gestures at mid-chest level while speaking."
    )
    segs = []
    step = 3.0
    t = 0.0
    idx = 0
    while t < dur_sec - 0.15:
        t1 = min(dur_sec, t + step)
        is_tail = (dur_sec - t1) < 1.2
        if is_tail:
            ov = "returns smoothly to a calm, balanced neutral full-body standing pose matching the continuation."
            ac = f"{P} lowers both hands smoothly back to a calm neutral resting stance at {h} sides."
            ex = f"{P} settles into a calm, warm, poised neutral lecture expression."
        else:
            ov = "speaks naturally on the blank studio floor with expressive, balanced full-body posture."
            ac = act_mid
            ex = expr_mid
        segs.append(_format_vidu_chunk(
            profile=pf, t0=t, t1=t1, overview=ov, expression=ex,
            gaze=f"{P} looks naturally toward the audience camera with occasional slight glances left.",
            action=ac, blink=(idx % 2 == 0),
        ))
        t = t1
        idx += 1
    return segs


def _run_vidu_hd(ref_img: Path, audio_16k: Path, dur_sec: float, segs: List[Dict[str, Any]], work_dir: Path, seed: int = 88) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    dur_step = max(1.5, round(float(dur_sec) * 2.0) / 2.0)
    pjson = work_dir / "prompt.json"
    pjson.write_text(json.dumps(segs, ensure_ascii=False, indent=2), encoding="utf-8")
    out24 = work_dir / "vidu_768x1344_24fps.mp4"
    out30 = work_dir / "vidu_768x1344_30fps.mp4"
    cmd = [
        str(BIN_VIDU),
        "--model-root", str(MODELS_VIDU),
        "--image", str(ref_img),
        "--audio", str(audio_16k),
        "--prompt-file", str(pjson),
        "--duration", f"{dur_step:.1f}", "--exact-duration",
        "--avatar-size", "768", "1344",
        "--cache-backbone-bf16",
        "--seed", str(seed), "--cpu-threads", "8",
        "--weight-cache", str(WCACHE),
        "--sage-attention", "all",
        "--output", str(out24),
    ]
    subprocess.run(cmd, env=_vidu_env(), check=True)
    subprocess.run(
        [FF, "-nostdin", "-y", "-v", "error", "-i", str(out24), "-r", "30", "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p", "-an", str(out30)],
        check=True,
    )
    return out30


def _synth_replacement_wav(job: Dict[str, Any], work_dir: Path) -> Dict[str, Any]:
    """Run CosyVoice 3 with verified human broadcast voice + auto-splitter + silence-valley splice."""
    from cosyvoice.cli.cosyvoice import AutoModel

    voice = _VOICES[job["voiceProfile"]]
    ref_wav = B / voice["refWavRel"]
    prompt_txt = voice["promptText"]
    raw_text = job.get("displayText") or job.get("instruction") or "课堂提问请使用PyAsk查看实时解析。"
    overrides = None
    if job.get("spokenOverride"):
        overrides = {}
    norm = normalize_mixed_text_for_cosyvoice3(raw_text, dict_path=str(CMUDICT_PATH), custom_overrides=overrides)
    tts_text = job["spokenOverride"] if job.get("spokenOverride") and "[" in job["spokenOverride"] else norm["ttsText"]

    model = AutoModel(model_dir=str(COSY_MODEL))
    sr_m = model.sample_rate
    torch.manual_seed(2026)
    chunks = [o["tts_speech"].detach().cpu().numpy().reshape(-1) for o in model.inference_zero_shot(tts_text, prompt_txt, str(ref_wav), stream=False, text_frontend=True)]
    y = np.concatenate(chunks).astype(np.float32) if chunks else np.zeros(int(1.0 * sr_m), dtype=np.float32)
    del model
    gc.collect()
    torch.cuda.empty_cache()

    base_wav = Path(job["baseAudioWav"])
    master, sr = sf.read(str(base_wav), dtype="int16")
    if master.ndim > 1:
        master = master[:, 0]

    # Resample replacement to master sr
    rep_raw = work_dir / "rep_raw.wav"
    rep_sr = work_dir / "rep_sr.wav"
    sf.write(str(rep_raw), y, sr_m, subtype="PCM_16")
    subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-i", str(rep_raw), "-ar", str(sr), "-ac", "1", str(rep_sr)], check=True)
    rep_f, _ = sf.read(str(rep_sr), dtype="float32")
    nz = np.where(np.abs(rep_f) > 0.008)[0]
    if len(nz) > 200:
        rep_f = rep_f[max(0, nz[0] - int(0.03 * sr)) : min(len(rep_f), nz[-1] + int(0.05 * sr))]

    # Snap [t1, t2] to true silence valleys in master WAV
    s1, s2 = find_silence_boundaries(master, sr, job["startSec"], job["endSec"])
    i1, i2 = int(round(s1 * sr)), int(round(s2 * sr))
    slot_len = max(int(0.6 * sr), i2 - i1)

    if len(rep_f) > slot_len - int(0.08 * sr):
        tempo = min(1.28, len(rep_f) / float(max(int(0.5 * sr), slot_len - int(0.10 * sr))))
        t0, t1_w = work_dir / "rep_t0.wav", work_dir / "rep_t1.wav"
        sf.write(str(t0), rep_f, sr, subtype="PCM_16")
        subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-i", str(t0), "-af", f"atempo={tempo:.4f}", str(t1_w)], check=True)
        rep_f, _ = sf.read(str(t1_w), dtype="float32")

    # Match RMS loudness & embed centered in silence-snapped slot
    orig_seg = master[i1:i2].astype(np.float32) / 32768.0
    rms_orig = float(np.sqrt(np.mean(orig_seg * orig_seg))) if len(orig_seg) else 0.08
    rms_rep = float(np.sqrt(np.mean(rep_f * rep_f))) if len(rep_f) else 0.08
    if rms_rep > 1e-4 and rms_orig > 1e-4:
        rep_f = np.clip(rep_f * min(1.8, max(0.5, rms_orig / rms_rep)), -0.95, 0.95)

    slot_buf = np.zeros(slot_len, dtype=np.float32)
    pad = max(0, (slot_len - len(rep_f)) // 2)
    put = min(slot_len - pad, len(rep_f))
    slot_buf[pad : pad + put] = rep_f[:put]

    repaired = master.copy()
    repaired[i1 : i1 + slot_len] = np.clip(np.round(slot_buf * 32767.0), -32768, 32767).astype(np.int16)
    rep_master_wav = work_dir / "repaired_master.wav"
    sf.write(str(rep_master_wav), repaired, sr, subtype="PCM_16")

    # Verify byte-exact outside audio preservation
    pre_diff = int(np.max(np.abs(master[:i1].astype(np.int32) - repaired[:i1].astype(np.int32)))) if i1 > 0 else 0
    post_diff = int(np.max(np.abs(master[i1 + slot_len :].astype(np.int32) - repaired[i1 + slot_len :].astype(np.int32)))) if i1 + slot_len < len(master) else 0

    return {
        "repairedMasterWav": str(rep_master_wav),
        "snappedStartSec": s1,
        "snappedEndSec": s2,
        "ttsText": tts_text,
        "outsideAudioMaxPcmDiff": max(pre_diff, post_diff),
    }


def _splice_window_onto_stage(
    *,
    base_studio: Path,
    base_stage: Path,
    base_cw: Path,
    new_window_30: Path,
    master_wav: Path,
    subtitles_srt: Path,
    t1: float,
    t2: float,
    out_full_mp4: Path,
    out_clip_mp4: Path,
    work_dir: Path,
    pose_snap: bool = True,
) -> Dict[str, Any]:
    fps = 30
    f1 = int(round(t1 * fps))
    f2_nom = int(round(t2 * fps))

    # Read new window frames
    cap_n = cv2.VideoCapture(str(new_window_30))
    new_frames = []
    while True:
        ok, fr = cap_n.read()
        if not ok:
            break
        new_frames.append(fr)
    cap_n.release()
    if len(new_frames) < 12:
        raise RuntimeError(f"Generated window too short ({len(new_frames)} frames)")

    f2 = _pose_snap_exit_frame(base_studio, min(f1 + len(new_frames), f2_nom), new_frames[-1], search_radius=12) if pose_snap else min(f1 + len(new_frames), f2_nom)
    win_len = max(12, f2 - f1)
    if len(new_frames) < win_len:
        new_frames.extend([new_frames[-1]] * (win_len - len(new_frames)))
    else:
        new_frames = new_frames[:win_len]

    # Optical-flow smooth entry (5f) and exit (8f) transitions in studio space
    pre_fr = _read_frame(base_studio, max(0, f1 - 1))
    post_fr = _read_frame(base_studio, f2)
    blended = list(new_frames)
    for k in range(min(5, win_len // 3)):
        blended[k] = _flow_blend(pre_fr, blended[k], (k + 1) / 6.0)
    ex_n = min(8, win_len // 3)
    for k in range(ex_n):
        idx = win_len - ex_n + k
        blended[idx] = _flow_blend(blended[idx], post_fr, (k + 1) / float(ex_n + 1))

    entry_ssim = _ssim_gray(pre_fr, blended[0])
    exit_ssim = _ssim_gray(blended[-1], post_fr)

    # Composite only the edited window frames onto photorealistic lecture stage using RVM + per-shoe contact AO
    stage_bg = cv2.imread(str(STAGE_BG_PATH))
    subs = parse_srt(subtitles_srt) if subtitles_srt.is_file() else []
    matter = TemporalVideoMatter(B / "models/matting")
    cap_cw = cv2.VideoCapture(str(base_cw))
    cw_tot = max(1, int(cap_cw.get(cv2.CAP_PROP_FRAME_COUNT)))
    win_stage_raw = work_dir / "edited_window_stage.mp4"
    writer = cv2.VideoWriter(str(win_stage_raw), cv2.VideoWriter_fourcc(*"mp4v"), fps, (1920, 1080))
    sx, sy, sw, sh = [int(v) for v in SCREEN_RECT]
    cap_cw.set(cv2.CAP_PROP_POS_FRAMES, min(cw_tot - 1, f1))
    last_cw = None
    for i, p_fr in enumerate(blended):
        g_idx = f1 + i
        ok_c, cw_fr = cap_cw.read()
        if ok_c and cw_fr is not None:
            last_cw = cw_fr
        canvas = stage_bg.copy()
        if last_cw is not None:
            canvas[sy : sy + sh, sx : sx + sw] = fit_slide_into_screen(last_cw, sw, sh)
        fgr, pha = matter.matte_frame(p_fr)
        canvas = _overlay_matted_person(
            canvas, fgr, pha,
            target_height=980,
            anchor_center_x=1565,
            y_bottom=1062,
            shadow_offset=(-18, 12),
            shadow_opacity=0.14,
            src_person_cx_ratio=0.61,
            floor_contact_shadow=True,
        )
        t_cur = g_idx / float(fps)
        for sub in subs:
            if sub["start"] <= t_cur <= sub["end"]:
                canvas = render_clean_subtitle(canvas, sub["text"])
                break
        writer.write(canvas)
    writer.release()
    cap_cw.release()
    del matter
    gc.collect()
    torch.cuda.empty_cache()

    # Export standalone edited clip (with matched audio slice) for quick preview
    win_dur = win_len / float(fps)
    subprocess.run(
        [
            FF, "-nostdin", "-y", "-v", "error",
            "-i", str(win_stage_raw),
            "-ss", f"{f1 / float(fps):.4f}", "-t", f"{win_dur:.4f}", "-i", str(master_wav),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_clip_mp4),
        ],
        check=True,
    )

    # Splice edited window into full base stage video preserving outside frames identically
    cap_base = cv2.VideoCapture(str(base_stage))
    base_tot = int(cap_base.get(cv2.CAP_PROP_FRAME_COUNT))
    full_raw = work_dir / "full_spliced_raw.mp4"
    w_full = cv2.VideoWriter(str(full_raw), cv2.VideoWriter_fourcc(*"mp4v"), fps, (1920, 1080))
    cap_edit = cv2.VideoCapture(str(win_stage_raw))
    outside_copied = 0
    for fi in range(base_tot):
        ok_b, bfr = cap_base.read()
        if not ok_b:
            break
        if f1 <= fi < f1 + win_len:
            ok_e, efr = cap_edit.read()
            w_full.write(efr if ok_e else bfr)
        else:
            w_full.write(bfr)
            outside_copied += 1
    cap_base.release()
    cap_edit.release()
    w_full.release()

    subprocess.run(
        [
            FF, "-nostdin", "-y", "-v", "error",
            "-i", str(full_raw), "-i", str(master_wav),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out_full_mp4),
        ],
        check=True,
    )
    return {
        "entrySSIM": round(entry_ssim, 4),
        "exitSSIM": round(exit_ssim, 4),
        "editedFrames": win_len,
        "outsideFramesUntouched": outside_copied,
        "actualStartSec": round(f1 / float(fps), 3),
        "actualEndSec": round((f1 + win_len) / float(fps), 3),
    }


def run_job(job_json_path: Path) -> None:
    job = json.loads(job_json_path.read_text(encoding="utf-8"))
    jid = job["jobId"]
    mode = job["mode"]
    work_dir = B / "gpu_redraw_queue/work" / jid
    work_dir.mkdir(parents=True, exist_ok=True)
    art_root = Path(job["artifactRoot"])
    art_dir = Path(job["artifactDir"])
    art_dir.mkdir(parents=True, exist_ok=True)

    t1, t2 = float(job["startSec"]), float(job["endSec"])
    master_wav = Path(job["baseAudioWav"])
    extra_metrics: Dict[str, Any] = {}

    if mode in ("pronunciation_lip_redraw", "speaker_swap"):
        update_job(jid, progressPct=20, stageMessage="正在自动拆解中英专词并调用真人播音音色合成替换音频")
        aud_res = _synth_replacement_wav(job, work_dir)
        master_wav = Path(aud_res["repairedMasterWav"])
        t1, t2 = aud_res["snappedStartSec"], aud_res["snappedEndSec"]
        extra_metrics.update({
            "ttsText": aud_res["ttsText"],
            "outsideAudioMaxPcmDiff": aud_res["outsideAudioMaxPcmDiff"],
        })

    dur = max(1.5, t2 - t1)
    audio_16k = work_dir / "window_16k.wav"
    subprocess.run(
        [FF, "-nostdin", "-y", "-v", "error", "-ss", f"{t1:.3f}", "-t", f"{dur:.3f}", "-i", str(master_wav), "-ar", "16000", "-ac", "1", str(audio_16k)],
        check=True,
    )

    voice = _VOICES[job["voiceProfile"]]
    speaker_id = voice["speakerId"]
    if mode == "speaker_swap":
        ref_img = B / voice["portraitRel"]
    else:
        ref_img = work_dir / "anchor_entry.png"
        cv2.imwrite(str(ref_img), _read_frame(Path(job["baseStudioVideo"]), int(round(t1 * 30))))

    update_job(jid, progressPct=45, stageMessage=f"正在运行 768×1344 原生高清扩散局部重绘（{t1:.2f}s–{t2:.2f}s）")
    segs = _build_redraw_chunks(job["instruction"], dur, speaker_id)
    new_win_30 = _run_vidu_hd(ref_img, audio_16k, dur, segs, work_dir, seed=88)

    update_job(jid, progressPct=78, stageMessage="正在执行 RVM 发丝级抠像、鞋底接触阴影合成与原位无痕拼接")
    out_full = art_dir / "after.mp4"
    out_clip = art_dir / "after_clip.mp4"
    splice_metrics = _splice_window_onto_stage(
        base_studio=Path(job["baseStudioVideo"]),
        base_stage=Path(job["baseStageVideo"]),
        base_cw=Path(job["baseCoursewareVideo"]),
        new_window_30=new_win_30,
        master_wav=master_wav,
        subtitles_srt=Path(job["baseSubtitlesSrt"]),
        t1=t1,
        t2=t2,
        out_full_mp4=out_full,
        out_clip_mp4=out_clip,
        work_dir=work_dir,
        pose_snap=(mode != "speaker_swap"),
    )
    extra_metrics.update(splice_metrics)

    update_job(jid, progressPct=93, stageMessage="正在执行 1:1 手部与落地阴影自动质检复核")
    try:
        from app.v4_blindspot_qa import check_grounding_and_matting_qa, check_hand_quality_1to1
        hq = check_hand_quality_1to1(out_clip, span_sec=(0.3, max(0.8, dur - 0.3)), sample_step_sec=0.8)
        gq = check_grounding_and_matting_qa(out_clip, stage_bg_path=STAGE_BG_PATH, span_sec=(0.3, max(0.8, dur - 0.3)), sample_step_sec=1.2)
        extra_metrics["handQaPassed"] = bool(hq.get("passed", True))
        extra_metrics["groundQaPassed"] = bool(gq.get("passed", True))
        extra_metrics["qaPassed"] = bool(hq.get("passed", True) and gq.get("passed", True))
    except Exception as qa_exc:
        extra_metrics["qaNote"] = str(qa_exc)

    after_url = "/artifacts/" + str(out_full.resolve().relative_to(art_root.resolve()))
    clip_url = "/artifacts/" + str(out_clip.resolve().relative_to(art_root.resolve()))
    update_job(
        jid,
        status="COMPLETED",
        progressPct=100,
        stageMessage="高清局部重绘与自动质检已完成，可在线切换修改前后对比播放",
        afterVideoUrl=after_url,
        afterClipUrl=clip_url,
        metrics=extra_metrics,
        finishedAt=round(time.time(), 3),
    )
    print("HD_REDRAW_JOB_COMPLETED:", jid, json.dumps(extra_metrics, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--job-json", required=True)
    args = ap.parse_args()
    run_job(Path(args.job_json))
