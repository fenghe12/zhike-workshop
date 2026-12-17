"""Persistent Single-GPU Async Job Queue for HD 768x1344 In-Place Local Redraw & Broadcast Voice Synthesis.

Integrates verified V5 native 768x1344 BF16 Vidu-S3 in-place redraw, CosyVoice 3 real-human broadcast
voice synthesis, automatic mixed-CJK compound brand-word splitting, silence-valley WAV splicing,
RVM temporal matting + per-shoe contact AO grounding, and automatic blindspot QA into the live web backend.

All queue state, logs, caches, and output artifacts live strictly inside persistent directories.
"""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_M4_ROOT = Path(os.environ.get("SMARTCOURSE_M4_RUNTIME", "/root/fh2/smartcourse/v2-runtime/m4-avatar"))
QUEUE_DIR = DEFAULT_M4_ROOT / "gpu_redraw_queue"
JOBS_DIR = QUEUE_DIR / "jobs"
LOGS_DIR = QUEUE_DIR / "logs"
LOCK_FILE = QUEUE_DIR / "gpu_worker.lock"

VOICE_CATALOG: List[Dict[str, str]] = [
    {
        "id": "anchor_warm_female",
        "speakerId": "teacher_a_fullbody",
        "label": "播音级温暖知性女声（李行老师 · 默认）",
        "style": "专业新闻/高校精品课播音风格，真人自然度 9.0/10，中英专词准确清晰",
        "refWavRel": "studio_v3/assets/voices/FireRedTTS_prompt_1.wav",
        "promptText": "You are a helpful assistant.<|endofprompt|>这还是香凝儿第一次听丁兰唱曲，她觉得很奇妙。",
        "portraitRel": "studio_v3/hd_proto/teacher_a_vertical_hd.jpg",
    },
    {
        "id": "sweet_gentle_female",
        "speakerId": "teacher_a_sweet_fullbody",
        "label": "甜美温柔青年女声（李行老师 · 亲和版）",
        "style": "柔和甜美、亲切耐听的青年女声，真人自然度 9.2/10，适合互动答疑与人文通识课",
        "refWavRel": "studio_v3/assets/voices/ref_sweet_gentle_female.wav",
        "promptText": "You are a helpful assistant.<|endofprompt|>其实是和你聊天，才让我变得更厉害了呢。",
        "portraitRel": "studio_v3/hd_proto/teacher_a_vertical_hd.jpg",
    },
    {
        "id": "cctv_male_broadcast",
        "speakerId": "teacher_b_fullbody",
        "label": "央视级沉稳播音男声（陈老师 · 男）",
        "style": "标准央视广播男声，咬字浑厚大气，适合金融、工科与主题报告课程",
        "refWavRel": "studio_v3/assets/voices/ref_male_cctv_broadcast.wav",
        "promptText": "You are a helpful assistant.<|endofprompt|>吃燕窝就选燕之屋，本节目由二十六年专注高品质燕窝的燕之屋冠名播出。",
        "portraitRel": "studio_v3/hd_proto/teacher_b_vertical_hd.jpg",
    },
]

_VOICE_MAP = {v["id"]: v for v in VOICE_CATALOG}
_WORKER_LOCK = threading.Lock()
_WORKER_THREAD: Optional[threading.Thread] = None


def _ensure_dirs() -> None:
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    (DEFAULT_M4_ROOT / "cache/tmp").mkdir(parents=True, exist_ok=True)


def _job_path(job_id: str) -> Path:
    return JOBS_DIR / f"{job_id}.json"


def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".pending")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def get_voice_catalog() -> List[Dict[str, str]]:
    return [dict(v) for v in VOICE_CATALOG]


def get_job(job_id: str) -> Optional[Dict[str, Any]]:
    p = _job_path(job_id)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def list_jobs(course_id: Optional[str] = None, limit: int = 30) -> List[Dict[str, Any]]:
    _ensure_dirs()
    rows: List[Dict[str, Any]] = []
    for p in JOBS_DIR.glob("hdr_*.json"):
        try:
            row = json.loads(p.read_text(encoding="utf-8"))
            if course_id and row.get("courseId") != course_id:
                continue
            rows.append(row)
        except Exception:
            continue
    rows.sort(key=lambda r: r.get("createdAt", 0.0), reverse=True)
    return rows[:limit]


def update_job(job_id: str, **updates: Any) -> Optional[Dict[str, Any]]:
    p = _job_path(job_id)
    if not p.is_file():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    data.update(updates)
    data["updatedAt"] = round(time.time(), 3)
    _atomic_write_json(p, data)
    return data


def _resolve_default_base_media(mode: str) -> Dict[str, str]:
    hd_dir = DEFAULT_M4_ROOT / "studio_v3/hd_proto"
    v5_audio = hd_dir / "v5_audio/anchor_female_ai_74s_master.wav"
    v5_srt = hd_dir / "v5_audio/anchor_female_ai_74s_master.srt"
    v5_stage = hd_dir / "v5_deliverables/hd_ai_sweet_broadcast_74s_stage.mp4"
    v5_studio = hd_dir / "v5_deliverables/vidu_768x1344_sweet_74s_30fps.mp4"

    base_studio = v5_studio if v5_studio.is_file() else (hd_dir / "hd_ai_female_74s/vidu_768x1344_74s_30fps.mp4")
    base_stage = v5_stage if v5_stage.is_file() else (hd_dir / "hd_ai_female_74s/hd_ai_female_74s_stage.mp4")
    base_cw = DEFAULT_M4_ROOT / "studio_v3/v4_broad/courseware/ai_flashy_courseware_1080p.mp4"
    base_wav = v5_audio if v5_audio.is_file() else (DEFAULT_M4_ROOT / "studio_v3/v4_broad/audio/serious_female_ai_master.wav")
    base_srt = v5_srt if v5_srt.is_file() else (DEFAULT_M4_ROOT / "studio_v3/v4_broad/audio/serious_female_ai_master.srt")
    return {
        "baseStudioVideo": str(base_studio),
        "baseStageVideo": str(base_stage),
        "baseCoursewareVideo": str(base_cw),
        "baseAudioWav": str(base_wav),
        "baseSubtitlesSrt": str(base_srt),
    }


def _execute_single_job(job_id: str) -> None:
    job = get_job(job_id)
    if not job or job.get("status") != "QUEUED":
        return

    with LOCK_FILE.open("a") as lock_fh:
        fcntl.flock(lock_fh, fcntl.LOCK_EX)
        job = get_job(job_id)
        if not job or job.get("status") != "QUEUED":
            return
        update_job(
            job_id,
            status="RUNNING",
            startedAt=round(time.time(), 3),
            progressPct=8,
            stageMessage="已获取独占显卡资源，正在启动 768×1344 原位重绘子进程",
        )
        log_path = LOGS_DIR / f"{job_id}.log"
        worker_py = Path(__file__).resolve().with_name("hd_redraw_worker_cli.py")
        py_bin = os.environ.get("SMARTCOURSE_PRONUNCIATION_PYTHON", "/root/fh2/smartcourse/envs/backend/bin/python")
        env = dict(os.environ)
        env["CUDA_VISIBLE_DEVICES"] = "0"
        env["TMPDIR"] = str(DEFAULT_M4_ROOT / "cache/tmp")
        env["TEMP"] = env["TMPDIR"]
        env["TMP"] = env["TMPDIR"]
        env["MODELSCOPE_CACHE"] = "/root/fh2/smartcourse/cache/modelscope"
        env["MODELSCOPE_OFFLINE"] = "1"
        env["HF_HUB_OFFLINE"] = "1"
        env["TRANSFORMERS_OFFLINE"] = "1"
        src_root = str(Path(__file__).resolve().parent.parent)
        extra_py = [
            src_root,
            "/root/fh2/smartcourse/v2-runtime/m2-risk-qa/lib",
            "/root/fh2/smartcourse/repos/CosyVoice-local",
            "/root/fh2/smartcourse/repos/CosyVoice-local/third_party/Matcha-TTS",
        ]
        if env.get("PYTHONPATH"):
            extra_py.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(extra_py)

        try:
            with log_path.open("w", encoding="utf-8") as log_fh:
                proc = subprocess.run(
                    [py_bin, "-u", str(worker_py), "--job-json", str(_job_path(job_id))],
                    env=env,
                    stdout=log_fh,
                    stderr=subprocess.STDOUT,
                    timeout=900,
                )
            fresh = get_job(job_id) or {}
            if proc.returncode != 0:
                tail = log_path.read_text(encoding="utf-8", errors="ignore")[-1200:]
                update_job(
                    job_id,
                    status="FAILED",
                    finishedAt=round(time.time(), 3),
                    stageMessage="GPU 重绘子进程执行失败",
                    error=f"exit={proc.returncode}: {tail}",
                )
            elif fresh.get("status") != "COMPLETED":
                update_job(
                    job_id,
                    status="FAILED",
                    finishedAt=round(time.time(), 3),
                    stageMessage="重绘进程提前退出，未生成验收成片",
                )
        except Exception as exc:
            update_job(
                job_id,
                status="FAILED",
                finishedAt=round(time.time(), 3),
                stageMessage="GPU 队列执行异常",
                error=str(exc),
            )


def _worker_loop() -> None:
    while True:
        _ensure_dirs()
        queued: List[Dict[str, Any]] = []
        for p in JOBS_DIR.glob("hdr_*.json"):
            try:
                row = json.loads(p.read_text(encoding="utf-8"))
                if row.get("status") == "QUEUED":
                    queued.append(row)
            except Exception:
                continue
        if not queued:
            time.sleep(1.0)
            # Exit thread cleanly when idle so restarts stay clean
            with _WORKER_LOCK:
                global _WORKER_THREAD
                still = [
                    p for p in JOBS_DIR.glob("hdr_*.json")
                    if '"status": "QUEUED"' in p.read_text(encoding="utf-8", errors="ignore")
                ]
                if not still:
                    _WORKER_THREAD = None
                    return
            continue
        queued.sort(key=lambda r: r.get("createdAt", 0.0))
        _execute_single_job(queued[0]["jobId"])


def ensure_worker_running() -> None:
    global _WORKER_THREAD
    with _WORKER_LOCK:
        if _WORKER_THREAD is None or not _WORKER_THREAD.is_alive():
            _WORKER_THREAD = threading.Thread(target=_worker_loop, name="hd-redraw-gpu-worker", daemon=True)
            _WORKER_THREAD.start()


def enqueue_hd_redraw_job(
    *,
    course_id: str,
    lesson_id: str,
    mode: str,
    start_sec: float,
    end_sec: float,
    instruction: str,
    artifact_root: Path,
    voice_profile: str = "anchor_warm_female",
    display_text: Optional[str] = None,
    spoken_override: Optional[str] = None,
    layout: str = "stage_screen_embedded",
    auto_start: bool = True,
) -> Dict[str, Any]:
    """Validate parameters, persist a QUEUED HD 768x1344 GPU job, and wake the single-GPU worker."""
    _ensure_dirs()
    valid_modes = {"expression_gesture", "pronunciation_lip_redraw", "speaker_swap", "stage_walk_render"}
    if mode not in valid_modes:
        raise ValueError(f"Unsupported HD redraw mode: {mode}")
    t1 = max(0.0, round(float(start_sec), 3))
    t2 = round(float(end_sec), 3)
    if t2 <= t1 + 0.5:
        raise ValueError("局部重绘时间窗口至少需要 0.5 秒")
    if t2 - t1 > 16.0:
        raise ValueError("单次原位局部重绘窗口上限为 16 秒，请拆分为多段提交")
    if voice_profile not in _VOICE_MAP:
        voice_profile = "anchor_warm_female"

    job_id = "hdr_" + uuid.uuid4().hex[:16]
    media = _resolve_default_base_media(mode)
    out_art_dir = artifact_root.resolve() / "hd-redraw-jobs" / job_id
    out_art_dir.mkdir(parents=True, exist_ok=True)

    # Stage before-edit reference clip (or link/copy) for instant side-by-side comparison in Vue UI
    before_url = None
    base_stage = Path(media["baseStageVideo"])
    if base_stage.is_file():
        dst_before = out_art_dir / "before.mp4"
        try:
            os.link(base_stage, dst_before)
        except OSError:
            shutil.copy2(base_stage, dst_before)
        before_url = "/artifacts/" + str(dst_before.resolve().relative_to(artifact_root.resolve()))

    job: Dict[str, Any] = {
        "jobId": job_id,
        "courseId": course_id,
        "lessonId": lesson_id,
        "mode": mode,
        "status": "QUEUED",
        "progressPct": 0,
        "stageMessage": "已进入单卡 GPU 排队队列，等待执行",
        "startSec": t1,
        "endSec": t2,
        "instruction": instruction.strip(),
        "displayText": (display_text or "").strip(),
        "spokenOverride": (spoken_override or "").strip(),
        "voiceProfile": voice_profile,
        "voiceLabel": _VOICE_MAP[voice_profile]["label"],
        "layout": layout,
        "artifactRoot": str(artifact_root.resolve()),
        "artifactDir": str(out_art_dir),
        "beforeVideoUrl": before_url,
        "afterVideoUrl": None,
        "afterClipUrl": None,
        "metrics": {},
        "error": None,
        "createdAt": round(time.time(), 3),
        "updatedAt": round(time.time(), 3),
        "startedAt": None,
        "finishedAt": None,
        **media,
    }
    _atomic_write_json(_job_path(job_id), job)
    if auto_start and os.environ.get("SMARTCOURSE_HD_REDRAW_DRY_RUN") != "1":
        ensure_worker_running()
    return job
