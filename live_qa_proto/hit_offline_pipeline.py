#!/usr/bin/env python3
"""HIT Server Fully-Offline End-to-End Pipeline: Any .pptx -> 02_prob V2 Cinematic + Live Danmaku Q&A 1080p24.

Runs 100% locally on the HIT RTX 4090 48 GB server (zero Volcano / external cloud dependency):
  Stage 1: Native OOXML PPTX extraction (text, formulas, images, LibreOffice reference renders)
  Stage 2: Local Qwen3.6-35B (127.0.0.1:17813) auto-directors storyboard + 3-4 student Q&A episodes
  Stage 3: Local CosyVoice 3 multi-speaker TTS with calm academic lecturer default OR zero-shot custom
           teacher voice cloning (`--teacher-voice-wav` + `--teacher-voice-text`)
  Stage 4: Local HIT sm_89 Vidu S3 (`vidu_generate`) + interchangeable matting backend
           (`birefnet_vitmatte` | `birefnet` | `rvm`) with controlled crisp hand gestures
  Stage 5: 64-core CPU Skia rendering of base cinematic course + continuous-teacher live danmaku Q&A

All temp files, caches, logs, intermediate assets, and outputs stay under `/root/fh2/smartcourse/film_qa_v2/`.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import resample_poly

HIT_ROOT = Path("/root/fh2/smartcourse")
M4_ROOT = HIT_ROOT / "v2-runtime/m4-avatar"
FILM_V2_ROOT = HIT_ROOT / "film_qa_v2"
REPO_ROOT = FILM_V2_ROOT / "repo"

# Add repo modules cleanly when executed on HIT or local dev tree
_THIS_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = (_THIS_ROOT / "smartcourse_film_proto/src") if (_THIS_ROOT / "smartcourse_film_proto/src").is_dir() else (REPO_ROOT / "smartcourse_film_proto/src")
_SYNC_DIR = (_THIS_ROOT / "dev/sync_film") if (_THIS_ROOT / "dev/sync_film").is_dir() else (REPO_ROOT / "dev/sync_film")
_QA_DIR = (_THIS_ROOT / "live_qa_proto") if (_THIS_ROOT / "live_qa_proto").is_dir() else (REPO_ROOT / "live_qa_proto")
for _p in (str(_SRC_DIR), str(_SYNC_DIR), str(_QA_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

COSY_MODEL_DIR = HIT_ROOT / "models/cosyvoice3-mirror"
COSY_REPO_DIRS = [
    HIT_ROOT / "repos/CosyVoice-local",
    HIT_ROOT / "repos/CosyVoice-local/third_party/Matcha-TTS",
    M4_ROOT / "repos/CosyVoice",
    M4_ROOT / "repos/CosyVoice/third_party/Matcha-TTS",
]
FFMPEG_BIN = HIT_ROOT / "v2-runtime/m3-dynamic-capture/bin/ffmpeg-7.0.2"
TEACHER_IMG_DEFAULT = M4_ROOT / "studio_v3/hd_proto/teacher_a_vertical_hd.jpg"

# Calm, authoritative university lecturer voices on HIT disk (addressing Su's request for non-jumpy tone)
DEFAULT_VOICE_PRESETS: dict[str, dict[str, str]] = {
    "serious_female": {
        "wav": str(M4_ROOT / "studio_v3/v4_broad/audio/ref_serious_female.wav"),
        "instruction": "You are a helpful assistant. 请用沉稳、从容、严谨清晰的高校专业课女教授授课语气朗读，语速适中平稳，吐字清晰，不要夸张起伏或播音腔。<|endofprompt|>",
    },
    "serious_male": {
        "wav": str(M4_ROOT / "studio_v3/v4_broad/audio/ref_serious_male.wav"),
        "instruction": "You are a helpful assistant. 请用沉稳、浑厚、条理清晰的高校专业课男教授授课语气朗读，语速适中平稳，专业自然。<|endofprompt|>",
    },
    "student_male": {
        "wav": str(M4_ROOT / "studio_v3/assets/voices/ref_male_cctv_broadcast.wav"),
        "instruction": "You are a helpful assistant. 请用自然、礼貌、好奇的高校男大学生课堂提问语气朗读，语速明快自然。<|endofprompt|>",
    },
    "student_female": {
        "wav": str(M4_ROOT / "studio_v3/assets/voices/ref_sweet_gentle_female.wav"),
        "instruction": "You are a helpful assistant. 请用自然、清晰、好奇的高校女大学生课堂提问语气朗读，语速适中。<|endofprompt|>",
    },
}

CALM_TEACHER_BASE_PROMPT = (
    "Full-body photorealistic female university lecturer standing in front of a plain solid "
    "light gray studio backdrop. Preserve the reference person's exact face, eyes, hair, navy "
    "blazer, white shirt and gray trousers. Keep her head posture natural and eye gaze steady "
    "with confident composed expression. Fixed tripod camera, keep the plain background completely still."
)
CONTROLLED_EXPLAIN_GESTURE = (
    "She speaks calmly like a university professor, using deliberate, moderate-speed natural hand "
    "gestures near her waist and lower chest with crisp well-defined fingers, avoiding rapid arm swings or motion blur."
)
CONTROLLED_LISTEN_GESTURE = (
    "She listens attentively and calmly with her mouth completely closed and zero lip movement. "
    "Natural breathing, brief blink, gentle attentive nod. Hands resting comfortably near her waist. No talking."
)
CONTROLLED_OPEN_GESTURE = (
    "She smiles composedly with an affirming nod, smoothly and slowly raising both relaxed hands "
    "near her waist and lower chest with steady well-defined fingers before letting them rest down."
)

SR = 48000


def _call_local_qwen(system_prompt: str, user_prompt: str, endpoint: str = "http://127.0.0.1:17813/v1/chat/completions", max_tokens: int = 4096) -> str:
    payload = {
        "model": "Qwen3.6-35B-A3B",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.25,
        "max_tokens": max_tokens,
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=240) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data["choices"][0]["message"]["content"])


def _extract_json_block(text: str) -> Any:
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    raw = m.group(1).strip() if m else text.strip()
    start = min((i for i in (raw.find("{"), raw.find("[")) if i >= 0), default=0)
    return json.loads(raw[start:])


def stage1_extract_pptx(pptx_path: Path, work_dir: Path, tmp_dir: Path) -> Path:
    from pptx_extractor import extract_pptx_deck

    ext_dir = work_dir / "extracted"
    meta_json = ext_dir / "extracted_deck.json"
    if meta_json.is_file():
        print(f"[STAGE 1 CACHED] {meta_json}", flush=True)
        return meta_json
    print(f"[STAGE 1] Extracting native OOXML & reference renders from {pptx_path.name}...", flush=True)
    # Ensure HIT LibreOffice and ffmpeg wrappers are on PATH
    os.environ["PATH"] = f"{FILM_V2_ROOT / 'bin'}:{HIT_ROOT / 'software/bin'}:{os.environ.get('PATH', '')}"
    extract_pptx_deck(pptx_path, ext_dir, tmp_dir)
    assert meta_json.is_file(), f"Missing extracted_deck.json in {ext_dir}"
    return meta_json


def stage2_author_qa_and_storyboard(slides_json: Path, work_dir: Path, qwen_url: str, n_qa: int = 3) -> Path:
    """Use HIT local Qwen3.6-35B to generate strictly grounded Q&A specs for any PPTX."""
    qa_plan_path = work_dir / "auto_qa_plan.json"
    if qa_plan_path.is_file():
        print(f"[STAGE 2 CACHED] {qa_plan_path}", flush=True)
        return qa_plan_path

    slides_data = json.loads(slides_json.read_text(encoding="utf-8"))
    slides = slides_data.get("slides", [])
    compact_slides = []
    for s in slides[:40]:
        txt = " | ".join(s.get("texts", []))[:260]
        compact_slides.append(f"P{s.get('visible_page', s.get('page', 0))}: {s.get('title', '')} :: {txt}")

    sys_p = (
        "你是高校专业课智能导演。根据给定的真实 PPT 每页原文，严格忠于原文数值、公式与术语，"
        f"挑选 {n_qa} 个最容易产生理解疑问的关键页，设计 {n_qa} 轮课堂实时弹幕答疑。"
        "只输出严格合法的 JSON 数组，不要多余解释。"
    )
    usr_p = (
        "课件各页摘录：\n"
        + "\n".join(compact_slides)
        + "\n\n请输出 JSON 数组，每项包含字段：\n"
        "id (如 auto_q1), insert_after_page (整数页码), badge (如 'P3+ · 实时答疑 #1'), "
        "student_name (中文姓名), student_gender ('male'|'female'), "
        "question_text (25-45字真实专业课提问), "
        "opening_text (18-32字沉稳教授肯定与切入语), "
        "closing_text (18-30字沉稳过渡回主课语), "
        "topic_title (<=24字画板主标题), "
        "takeaway_title (<=20字答疑小结标题), "
        "takeaway_bullets (长度2的字符串数组，每条<=32字), "
        "template (从 'compare_live_sim','formula_step_derivation' 选一), "
        "answer_beats (长度固定为 2 的数组，每项含 narration (40-75字沉稳教授讲解), subtitle (<=38字精炼字幕), highlight_text (<=24字高亮核心结论), headline (<=14字卡片标题), bullets (2-3条<=22字要点))。"
    )
    print(f"[STAGE 2] Querying local Qwen3.6 ({qwen_url}) for {n_qa} grounded Q&A episodes...", flush=True)
    raw = _call_local_qwen(sys_p, usr_p, endpoint=qwen_url)
    episodes = _extract_json_block(raw)
    plan_obj = {
        "theme_id": slides_data.get("recommended_theme", "math_obsidian"),
        "episodes": episodes,
    }
    qa_plan_path.write_text(json.dumps(plan_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[STAGE 2 OK] Authored {len(episodes)} Q&A episodes -> {qa_plan_path}", flush=True)
    return qa_plan_path


def stage3_synth_cosyvoice3(
    tts_jobs: list[dict[str, str]],
    tts_dir: Path,
    voice_preset: str = "serious_female",
    teacher_voice_wav: Path | None = None,
    teacher_voice_text: str = "",
) -> dict[str, dict[str, Any]]:
    """Run HIT local CosyVoice 3 with calm professor preset OR zero-shot custom teacher voice clone."""
    tts_dir.mkdir(parents=True, exist_ok=True)
    for p in COSY_REPO_DIRS:
        if p.is_dir() and str(p) not in sys.path:
            sys.path.insert(0, str(p))

    todo = []
    for j in tts_jobs:
        wf = tts_dir / f"{j['id']}.wav"
        jf = wf.with_suffix(".json")
        if wf.is_file() and wf.stat().st_size > 4000 and jf.is_file():
            try:
                old = json.loads(jf.read_text(encoding="utf-8"))
                if old.get("utterance") == j["text"] and old.get("voice_tag") == j["voice_tag"]:
                    continue
            except Exception:
                pass
        todo.append(j)

    if todo:
        import torch
        from cosyvoice.cli.cosyvoice import AutoModel

        print(f"[STAGE 3] Loading local CosyVoice 3 from {COSY_MODEL_DIR} for {len(todo)} clips...", flush=True)
        model = AutoModel(model_dir=str(COSY_MODEL_DIR))
        src_sr = int(model.sample_rate)

        t_preset = DEFAULT_VOICE_PRESETS.get(voice_preset, DEFAULT_VOICE_PRESETS["serious_female"])
        use_clone = teacher_voice_wav is not None and teacher_voice_wav.is_file()
        t_wav = str(teacher_voice_wav) if use_clone else t_preset["wav"]
        t_prompt = (
            f"You are a helpful assistant.<|endofprompt|>{teacher_voice_text.strip()}"
            if (use_clone and teacher_voice_text.strip())
            else t_preset["instruction"]
        )

        for idx, j in enumerate(todo, 1):
            wf = tts_dir / f"{j['id']}.wav"
            jf = wf.with_suffix(".json")
            role = j["role"]
            t0 = time.time()
            torch.manual_seed(2026)
            if role == "teacher":
                if use_clone and teacher_voice_text.strip():
                    outs = model.inference_zero_shot(j["text"], t_prompt, t_wav, stream=False, text_frontend=True)
                else:
                    outs = model.inference_instruct2(j["text"], t_prompt, t_wav, stream=False, text_frontend=True)
            else:
                sp = DEFAULT_VOICE_PRESETS["student_male" if role == "student_male" else "student_female"]
                outs = model.inference_instruct2(j["text"], sp["instruction"], sp["wav"], stream=False, text_frontend=True)

            sound = np.concatenate([o["tts_speech"].detach().cpu().numpy().reshape(-1) for o in outs])
            g = math.gcd(SR, src_sr)
            sig = resample_poly(sound, SR // g, src_sr // g)
            pcm = (sig * 0.88 / max(float(abs(sig).max()), 0.88) * 32767.0).astype(np.int16)
            with wave.open(str(wf), "wb") as wfh:
                wfh.setparams((1, 2, SR, 0, "NONE", ""))
                wfh.writeframes(pcm.tobytes())
            dur = round(len(pcm) / float(SR), 4)
            jf.write_text(json.dumps({"utterance": j["text"], "role": role, "voice_tag": j["voice_tag"], "duration": dur}, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  [TTS {idx}/{len(todo)}] {j['id']} ({role}) dur={dur:.2f}s in {time.time()-t0:.1f}s", flush=True)
        del model
        torch.cuda.empty_cache()

    out_map: dict[str, dict[str, Any]] = {}
    for j in tts_jobs:
        wf = tts_dir / f"{j['id']}.wav"
        meta = json.loads(wf.with_suffix(".json").read_text(encoding="utf-8"))
        out_map[j["id"]] = {"wav_path": str(wf), **meta}
    return out_map


def main() -> None:
    ap = argparse.ArgumentParser(description="HIT Server Offline Cinematic + Live Q&A Pipeline")
    ap.add_argument("--pptx", type=Path, help="Input .pptx file")
    ap.add_argument("--work-dir", type=Path, default=FILM_V2_ROOT / "work/job_default")
    ap.add_argument("--qwen-url", default="http://127.0.0.1:17813/v1/chat/completions")
    ap.add_argument("--voice-preset", choices=["serious_female", "serious_male"], default="serious_female")
    ap.add_argument("--teacher-voice-wav", type=Path, default=None, help="Optional 10-15s real teacher recording for zero-shot voice cloning")
    ap.add_argument("--teacher-voice-text", default="", help="Transcript of --teacher-voice-wav for high-fidelity zero-shot cloning")
    ap.add_argument("--teacher-image", type=Path, default=TEACHER_IMG_DEFAULT)
    ap.add_argument("--matte-backend", choices=["rvm", "birefnet", "birefnet_vitmatte"], default="birefnet_vitmatte")
    ap.add_argument("--keep-raw", action="store_true")
    ap.add_argument("--pause-qwen", action="store_true")
    ap.add_argument("--n-qa", type=int, default=3)
    ap.add_argument("--self-check", action="store_true", help="Verify all HIT paths, imports, models, and Skia font rendering without using GPU")
    args = ap.parse_args()

    # Enforce persistent temp/cache dirs strictly under FILM_V2_ROOT
    tmp_dir = FILM_V2_ROOT / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(tmp_dir)
    os.environ["TEMP"] = str(tmp_dir)
    os.environ["TMP"] = str(tmp_dir)

    if args.self_check:
        import shutil
        import skia as sk
        from all12_qa_specs import COURSES
        from dynamic_ppt_engine import render_dynamic_ppt_board
        from matting_backends import VALID_BACKENDS, DEFAULT_RVM_MODEL, DEFAULT_HF_CACHE
        from pptx_extractor import extract_pptx_deck
        from render_live_qa_all import _render_episode_worker
        from skia_primitives import draw_bg_animated, draw_text
        import skia_visual_cues
        from themes import THEMES, build_theme_backdrop

        checks = {
            "vidu_sm89_bin": (M4_ROOT / "work/locavatar-build-sm89/bin/vidu_generate").is_file(),
            "vidu_model_dir": (M4_ROOT / "models/locraftapp/vidu-s3-avatar-mini-int4").is_dir(),
            "vidu_weight_cache": (M4_ROOT / "cache/vidu-weight-cache-768x1344").is_dir(),
            "cosyvoice3_model": COSY_MODEL_DIR.is_dir(),
            "rvm_model": DEFAULT_RVM_MODEL.is_file(),
            "hf_cache_dir": DEFAULT_HF_CACHE.is_dir(),
            "vitmatte_cached": (FILM_V2_ROOT / "models/vitmatte-small-composition-1k/model.safetensors").is_file()
            or any(DEFAULT_HF_CACHE.glob("hub/models--hustvl--vitmatte-small-composition-1k/snapshots/*/model.safetensors")),
            "birefnet_cached": (FILM_V2_ROOT / "models/BiRefNet-matting/model.safetensors").is_file()
            or any(DEFAULT_HF_CACHE.glob("hub/models--ZhengPeng7--BiRefNet-matting/snapshots/*/model.safetensors")),
            "calm_female_voice": Path(DEFAULT_VOICE_PRESETS["serious_female"]["wav"]).is_file(),
            "calm_male_voice": Path(DEFAULT_VOICE_PRESETS["serious_male"]["wav"]).is_file(),
            "teacher_ref_img": TEACHER_IMG_DEFAULT.is_file(),
            "ffmpeg_bin": FFMPEG_BIN.is_file(),
            "ffmpeg_on_path": bool(shutil.which("ffmpeg")),
            "soffice_bin": (HIT_ROOT / "software/bin/soffice").is_file(),
            "pdf_to_png_ready": bool(shutil.which("pdftoppm")) or any(
                __import__("importlib.util").util.find_spec(m) is not None for m in ("pymupdf", "fitz")
            ),
            "modules_imported": [
                extract_pptx_deck.__name__,
                skia_visual_cues.__name__,
                render_dynamic_ppt_board.__name__,
                _render_episode_worker.__name__,
            ],
            "matte_backends": list(VALID_BACKENDS),
        }
        # 1) Test Skia 1080p Chinese + Math glyph rendering (CPU-only)
        surf = sk.Surface(1920, 1080)
        c = surf.getCanvas()
        c.clear(sk.Color(12, 24, 48, 255))
        w1 = draw_text(c, "条件概率 P(A|B) = P(A∩B) / P(B) · 哈工大离线渲染自检", 80, 140, 44, "#F8FAFC", bold=True)
        w2 = draw_text(c, "Γ ⊢ ∀α. τ₁ → τ₂  |  Σ xᵢ ≤ θ  |  沉稳专业授课音色", 80, 230, 34, "#38BDF8", bold=False)
        chk_img = FILM_V2_ROOT / "out/hit_skia_font_selfcheck.png"
        chk_img.parent.mkdir(parents=True, exist_ok=True)
        surf.makeImageSnapshot().save(str(chk_img), sk.kPNG)

        # 2) Test actual 02_prob Q1 Dynamic PPT Board + 5+1 Visual Cues on HIT CPU!
        c02 = next(c_item for c_item in COURSES if c_item["slug"] == "02_prob")
        ep_q1 = c02["episodes"][0]
        theme = THEMES[c02["theme_id"]]
        bg = build_theme_backdrop(theme)
        bsurf = sk.Surface(1920, 1080)
        bc = bsurf.getCanvas()
        draw_bg_animated(bc, bg, theme, 4.2)
        render_dynamic_ppt_board(bc, theme, ep_q1, 4.2, 16.0, [(0.35, 7.6), (7.92, 15.2)])
        board_img = FILM_V2_ROOT / "out/hit_02_prob_board_selfcheck.png"
        bsurf.makeImageSnapshot().save(str(board_img), sk.kPNG)

        checks["skia_cjk_math_width_px"] = [round(w1, 1), round(w2, 1)]
        checks["skia_selfcheck_png"] = str(chk_img)
        checks["board_selfcheck_png"] = str(board_img)
        print(json.dumps(checks, ensure_ascii=False, indent=2))
        return

    assert args.pptx is not None and args.pptx.is_file(), f"Missing --pptx file: {args.pptx}"
    args.work_dir.mkdir(parents=True, exist_ok=True)
    slides_json = stage1_extract_pptx(args.pptx, args.work_dir, tmp_dir)
    qa_plan_json = stage2_author_qa_and_storyboard(slides_json, args.work_dir, args.qwen_url, n_qa=args.n_qa)
    plan = json.loads(qa_plan_json.read_text(encoding="utf-8"))

    # Build Stage 3 TTS jobs (student + opening + 2 answer beats + closing)
    vtag = f"clone:{args.teacher_voice_wav.name}" if args.teacher_voice_wav else args.voice_preset
    tts_jobs: list[dict[str, str]] = []
    for ep in plan["episodes"]:
        qid = ep["id"]
        s_role = "student_male" if ep.get("student_gender", "female") == "male" else "student_female"
        tts_jobs.append({"id": f"{qid}_student", "role": s_role, "text": ep["question_text"], "voice_tag": s_role})
        tts_jobs.append({"id": f"{qid}_open", "role": "teacher", "text": ep["opening_text"], "voice_tag": vtag})
        for bi, beat in enumerate(ep["answer_beats"][:2]):
            tts_jobs.append({"id": f"{qid}_ans{bi}", "role": "teacher", "text": beat["narration"], "voice_tag": vtag})
        tts_jobs.append({"id": f"{qid}_close", "role": "teacher", "text": ep["closing_text"], "voice_tag": vtag})

    tts_map = stage3_synth_cosyvoice3(
        tts_jobs,
        args.work_dir / "tts",
        voice_preset=args.voice_preset,
        teacher_voice_wav=args.teacher_voice_wav,
        teacher_voice_text=args.teacher_voice_text,
    )

    # Build Stage 4 Vidu S3 sm_89 manifest (controlled gestures + selected interchangeable matte backend)
    vidu_jobs = []
    wav_dir = args.work_dir / "vidu_wavs"
    wav_dir.mkdir(parents=True, exist_ok=True)
    for ep in plan["episodes"]:
        qid = ep["id"]
        stu_dur = float(tts_map[f"{qid}_student"]["duration"])
        op_dur = float(tts_map[f"{qid}_open"]["duration"])
        a0_dur = float(tts_map[f"{qid}_ans0"]["duration"])
        a1_dur = float(tts_map[f"{qid}_ans1"]["duration"])
        cl_dur = float(tts_map[f"{qid}_close"]["duration"])
        listen_tot = round(0.45 + stu_dur + 0.35, 3)

        def _concat(parts: list[tuple[float, str | None]], dst: Path) -> float:
            arrs = []
            for dur_pad, wp in parts:
                if wp is None:
                    arrs.append(np.zeros(int(round(dur_pad * SR)), dtype=np.int16))
                else:
                    with wave.open(wp, "rb") as wf:
                        arrs.append(np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16))
            full = np.concatenate(arrs)
            with wave.open(str(dst), "wb") as wf:
                wf.setparams((1, 2, SR, 0, "NONE", ""))
                wf.writeframes(full.tobytes())
            return round(math.ceil((len(full) / float(SR)) * 2.0) / 2.0, 1)

        wa = wav_dir / f"{qid}_listen_open.wav"
        da = _concat([(listen_tot, None), (0, tts_map[f"{qid}_open"]["wav_path"]), (0.35, None)], wa)
        vidu_jobs.append({
            "clip_id": f"{qid}_listen_open",
            "sig": f"hit_v2_{qid}_lo_{da}_{args.matte_backend}",
            "matte_backend": args.matte_backend,
            "wav_path": str(wa),
            "dur_s": da,
            "prompt_timeline": [
                {"start": 0.0, "end": round(listen_tot, 2), "prompt": f"{CALM_TEACHER_BASE_PROMPT} {CONTROLLED_LISTEN_GESTURE}"},
                {"start": round(listen_tot, 2), "end": da, "prompt": f"{CALM_TEACHER_BASE_PROMPT} {CONTROLLED_OPEN_GESTURE}"},
            ],
        })

        we = wav_dir / f"{qid}_explain.wav"
        de = _concat([(0.35, None), (0, tts_map[f"{qid}_ans0"]["wav_path"]), (0.32, None), (0, tts_map[f"{qid}_ans1"]["wav_path"]), (0.72, None)], we)
        vidu_jobs.append({
            "clip_id": f"{qid}_explain",
            "sig": f"hit_v2_{qid}_ex_{de}_{args.matte_backend}",
            "matte_backend": args.matte_backend,
            "wav_path": str(we),
            "dur_s": de,
            "prompt_timeline": [{"start": 0.0, "end": de, "prompt": f"{CALM_TEACHER_BASE_PROMPT} {CONTROLLED_EXPLAIN_GESTURE}"}],
        })

        wc = wav_dir / f"{qid}_close.wav"
        dc = _concat([(0.25, None), (0, tts_map[f"{qid}_close"]["wav_path"]), (0.35, None)], wc)
        vidu_jobs.append({
            "clip_id": f"{qid}_close",
            "sig": f"hit_v2_{qid}_cl_{dc}_{args.matte_backend}",
            "matte_backend": args.matte_backend,
            "wav_path": str(wc),
            "dur_s": dc,
            "prompt_timeline": [{"start": 0.0, "end": dc, "prompt": f"{CALM_TEACHER_BASE_PROMPT} {CONTROLLED_OPEN_GESTURE}"}],
        })

    vidu_manifest = args.work_dir / "hit_vidu_jobs.json"
    vidu_manifest.write_text(json.dumps(vidu_jobs, ensure_ascii=False, indent=2), encoding="utf-8")
    worker_cmd = [
        sys.executable, "-u", str(_SRC_DIR / "hit_vidu_worker.py"),
        "--manifest", str(vidu_manifest),
        "--out-dir", str(args.work_dir / "vidu_clips"),
        "--tmp-dir", str(tmp_dir),
        "--cache-dir", str(FILM_V2_ROOT / "hf_cache"),
        "--matte-backend", args.matte_backend,
        "--teacher-image", str(args.teacher_image),
    ]
    if args.keep_raw:
        worker_cmd.append("--keep-raw")
    if args.pause_qwen:
        worker_cmd.append("--pause-qwen")
    print(f"[STAGE 4] Running HIT Vidu S3 sm_89 + {args.matte_backend} for {len(vidu_jobs)} clips...", flush=True)
    subprocess.run(worker_cmd, check=True)

    # Stage 5: Render each Q&A episode in 1080p24 via Skia (64-core CPU) & concatenate Q&A showcase MP4
    stage5_render_qa_episodes(args.work_dir, plan, tts_map, slides_json, args.matte_backend)


def _build_valid_board_spec(raw_ep: dict[str, Any], beats: list[dict[str, Any]]) -> dict[str, Any]:
    """Normalize LLM-authored episode into a schema-valid dynamic_ppt_engine board_spec."""
    if isinstance(raw_ep.get("board_spec"), dict) and raw_ep["board_spec"].get("template"):
        return raw_ep["board_spec"]
    b0 = beats[0]
    b1 = beats[1] if len(beats) > 1 else beats[0]
    tpl = str(raw_ep.get("template") or "compare_live_sim")
    if tpl == "formula_step_derivation":
        steps = [
            {"label": f"步骤 {i + 1}", "expr": bl, "note": b0.get("subtitle", "")}
            for i, bl in enumerate((b0.get("bullets") or [b0.get("headline", "核心推导")])[:3])
        ]
        ex_rows = [
            {"lhs": f"要点 {i + 1}", "arrow_txt": "→", "rhs": bl, "color": ("#FBBF24", "#38BDF8", "#34D399")[i % 3]}
            for i, bl in enumerate((b1.get("bullets") or [b1.get("headline", "实例验证")])[:3])
        ]
        return {
            "template": "formula_step_derivation",
            "left_badge": b0.get("headline", "核心原理推导"),
            "right_badge": b1.get("headline", "实例演算验证"),
            "formula_steps": steps,
            "worked_title": b1.get("subtitle", "结合课件实例验证"),
            "example_rows": ex_rows,
            "result_badge": b1.get("highlight_text", b1.get("subtitle", "核心要点")),
        }
    return {
        "template": "compare_live_sim",
        "left": {
            "badge": b0.get("headline", "常见疑问拆解"),
            "tone": "warn",
            "bullets": (b0.get("bullets") or [b0.get("subtitle", "")])[:3],
        },
        "right": {
            "badge": b1.get("headline", "核心原理与结论"),
            "tone": "ok",
            "bullets": (b1.get("bullets") or [b1.get("subtitle", "")])[:3],
        },
    }


def stage5_render_qa_episodes(
    work_dir: Path,
    plan: dict[str, Any],
    tts_map: dict[str, dict[str, Any]],
    slides_json: Path,
    matte_backend: str,
) -> Path:
    """Render all authored Q&A episodes at 1080p24 on HIT CPU using our verified V2 Studio Dual-Column renderer."""
    import cv2
    import skia as sk
    from all12_qa_specs import STUDENTS
    from generate_all12_remote_assets import compute_char_timings
    from render_live_qa_all import _render_episode_worker
    from themes import THEMES

    slides_meta = json.loads(slides_json.read_text(encoding="utf-8"))
    slides_list = slides_meta.get("slides", [])
    ref_imgs = {
        int(s.get("visible_page", s.get("page", idx + 1))): s.get("slide_png", s.get("ref_png", ""))
        for idx, s in enumerate(slides_list)
    }
    course_title = str(slides_meta.get("filename") or slides_meta.get("title") or work_dir.name)
    theme_id = str(plan.get("theme_id") or slides_meta.get("recommended_theme") or "math_obsidian")
    if theme_id not in THEMES:
        theme_id = "math_obsidian"

    ep_dir = work_dir / "rendered_eps"
    ep_dir.mkdir(parents=True, exist_ok=True)
    vidu_dir = work_dir / "vidu_clips"
    ff = str(FFMPEG_BIN) if FFMPEG_BIN.is_file() else "ffmpeg"
    # Ensure render_live_qa_all finds HIT ffmpeg wrapper on PATH
    os.environ["PATH"] = f"{FILM_V2_ROOT / 'bin'}:{FFMPEG_BIN.parent}:{os.environ.get('PATH', '')}"

    male_keys = ["linchuan", "mingyuan", "haoran"]
    female_keys = ["wanning", "siyu", "zhiyan"]

    # Build a clean 1080p base slide frame per episode from extracted reference slide PNG (teacher-free!)
    ep_mp4s: list[Path] = []
    for idx, raw_ep in enumerate(plan["episodes"], 1):
        qid = raw_ep["id"]
        pg = int(raw_ep.get("insert_after_page", 1))
        ctx_png = work_dir / f"{qid}_ctx_1080p.png"
        src_ref = ref_imgs.get(pg, "")
        if src_ref and Path(src_ref).is_file():
            im = cv2.imread(src_ref)
            if im is not None:
                im1080 = cv2.resize(im, (1920, 1080), interpolation=cv2.INTER_AREA)
                cv2.imwrite(str(ctx_png), im1080)
        if not ctx_png.is_file():
            surf = sk.Surface(1920, 1080)
            surf.getCanvas().clear(sk.Color(12, 24, 48, 255))
            surf.makeImageSnapshot().save(str(ctx_png), sk.kPNG)

        is_male = raw_ep.get("student_gender") == "male"
        base_stu = dict(STUDENTS[(male_keys if is_male else female_keys)[(idx - 1) % 3]])
        if raw_ep.get("student_name"):
            base_stu["name"] = str(raw_ep["student_name"])

        norm_beats = []
        for bi, b in enumerate(raw_ep["answer_beats"][:2]):
            sub = b.get("subtitle", b["narration"][:38])
            norm_beats.append({
                "narration": b["narration"],
                "subtitle": sub,
                "highlight_text": b.get("highlight_text", sub[:24]),
                "headline": b.get("headline", f"要点 {bi + 1}"),
                "bullets": b.get("bullets", []),
            })
        if len(norm_beats) < 2:
            norm_beats.append(dict(norm_beats[0]))

        out_ep = ep_dir / f"{qid}_1080p24.mp4"
        ep_spec = {
            "id": qid,
            "badge": raw_ep.get("badge", f"P{pg}+ · 实时答疑 #{idx}"),
            "insert_after_page": pg,
            "insert_time_s": 0.0,
            "student": base_stu,
            "question_text": raw_ep["question_text"],
            "opening_text": raw_ep["opening_text"],
            "closing_text": raw_ep["closing_text"],
            "topic_title": raw_ep.get("topic_title") or raw_ep.get("board_title", "核心原理动态拆解"),
            "takeaway_title": raw_ep.get("takeaway_title") or f"答疑小结 · {raw_ep.get('topic_title', raw_ep.get('board_title', '核心要点'))[:18]}",
            "takeaway_bullets": (raw_ep.get("takeaway_bullets") or [norm_beats[0]["subtitle"], norm_beats[1]["subtitle"]])[:2],
            "answer_beats": norm_beats,
            "board_spec": _build_valid_board_spec(raw_ep, norm_beats),
            "static_ctx_png": str(ctx_png),
            "out_mp4_override": str(out_ep),
            "tmp_wav_override": str(work_dir / f"{qid}_full.wav"),
        }
        char_info = compute_char_timings(ep_spec["question_text"], Path(tts_map[f"{qid}_student"]["wav_path"]), lead_offset_s=0.45)
        vidu_map = {}
        for suffix in ("listen_open", "explain", "close"):
            cid = f"{qid}_{suffix}"
            mp = vidu_dir / f"{cid}_meta.json"
            mdata = json.loads(mp.read_text(encoding="utf-8")) if mp.is_file() else {}
            vidu_map[cid] = {
                "fgr_path": str(vidu_dir / f"{cid}_fgr.mp4"),
                "pha_path": str(vidu_dir / f"{cid}_pha.mp4"),
                "matte_backend": mdata.get("matte_backend", matte_backend),
                "bbox": mdata.get("bbox"),
            }
        course_stub = {
            "slug": work_dir.name,
            "course_code": course_title[:24],
            "theme_id": theme_id,
            "total_slides": max(len(slides_list), pg),
            "static_ctx_png": str(ctx_png),
        }
        manifest_stub = {
            "tts": tts_map,
            "char_timings": {qid: char_info},
            "vidu": vidu_map,
        }
        _render_episode_worker((course_stub, ep_spec, manifest_stub))
        ep_mp4s.append(out_ep)

    out_all = work_dir / f"{work_dir.name}_live_danmaku_qa_1080p24.mp4"
    concat_txt = work_dir / "concat_eps.txt"
    concat_txt.write_text("\n".join(f"file '{p}'" for p in ep_mp4s) + "\n", encoding="utf-8")
    subprocess.run(
        [ff, "-nostdin", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(out_all)],
        check=True,
    )
    print(f"[STAGE 5 DONE] Final HIT offline Q&A video: {out_all} ({out_all.stat().st_size/1e6:.2f} MB)", flush=True)
    return out_all


if __name__ == "__main__":
    main()
