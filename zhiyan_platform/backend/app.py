#!/usr/bin/env python3
"""ZhiYan ("智演") FastAPI Platform Server.

Serves:
- Student online main learning workflow (login -> 1080p24 studio lecture -> voice/text interrupt ->
  <3s fast-path interactive slider + CosyVoice3 speech -> anti-cheat / prereq check ->
  same-parameter quiz + 4-type error diagnosis & 4 remediation branches -> return to pause point).
- After-class forgetting-curve delayed review & personalized weak-point exam review MP4 generator.
- Multilingual same-speaker Q&A (Chinese / English / Japanese / etc.).
- Teacher workbench (PPTX upload -> course build, topic micro-course, word-level pronunciation
  re-synthesis + ASR check, class difficulty heatmap + common-error MP4, SCORM 1.2 export).
- Dual-priority GPU queue scheduler with high-load lightweight degradation & 5-layer cache.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel

from backend.analytics_review import (
    FORGETTING_SCHEDULER_STATUS,
    advance_forgetting_curve,
    export_scorm_12_package,
    generate_heatmap_common_error_microcourse,
    generate_personalized_exam_review,
    get_class_heatmap,
    get_forgetting_review_queue,
    recompute_all_forgetting_retentions,
)
from backend.course_builder import (
    apply_pronunciation_override,
    build_course_from_uploaded_pptx,
    generate_topic_microcourse,
)
from backend.course_sandboxes import (
    build_course_specific_quiz,
    compute_course_sandbox,
    default_params_for_sandbox,
    detect_sandbox_type,
    extract_params_for_sandbox,
)
from backend.db import DB_PATH, ZHIYAN_ROOT, init_db, log_interaction, tx, utc_now_iso, verify_password
from backend.diagnosis_engine import (
    build_single_source_quiz,
    choose_depth_tier,
    compose_teacher_reply,
    detect_anti_cheat_request,
    detect_language,
    detect_vague_question,
    diagnose_quiz_answer,
    find_weakest_prerequisite,
    get_learner_states,
    update_learner_state_after_quiz,
)
from backend.gpu_scheduler import CACHE, CANCEL_MGR, GPU_SCHEDULER, RemoteGPUUnavailableError, _cache_key
from backend.llm_client import generate_llm_course_quiz, generate_llm_teacher_reply, llm_health
from backend.mp_sandbox import (
    DEFAULT_THETA,
    compute_mp_snapshot,
    extract_delta_theta_from_question,
    normalize_theta,
)

FRONTEND_DIR = ZHIYAN_ROOT / "frontend"
DATA_DIR = ZHIYAN_ROOT / "data"

app = FastAPI(title="智演 (ZhiYan) 实时交互式微课生成智能体平台", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


_FORGETTING_THREAD_STARTED = False


def _start_forgetting_scheduler_daemon() -> None:
    global _FORGETTING_THREAD_STARTED
    if _FORGETTING_THREAD_STARTED:
        return
    _FORGETTING_THREAD_STARTED = True
    FORGETTING_SCHEDULER_STATUS["running"] = True

    def _loop() -> None:
        while True:
            try:
                recompute_all_forgetting_retentions()
            except Exception:
                pass
            time.sleep(int(FORGETTING_SCHEDULER_STATUS.get("interval_s", 60)))

    threading.Thread(target=_loop, name="forgetting-curve-scheduler", daemon=True).start()


def _extract_auth_token(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return (request.headers.get("x-auth-token") or request.query_params.get("token") or "").strip()


def require_teacher(request: Request) -> dict[str, Any]:
    """Enforce teacher role RBAC on all Teacher Workbench & GPU simulation APIs."""
    token = _extract_auth_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="请先使用教师账号登录（缺少身份认证令牌）")
    with tx(DB_PATH) as conn:
        row = conn.execute(
            "SELECT u.user_id, u.username, u.display_name, u.role FROM auth_sessions s JOIN users u ON s.user_id = u.user_id WHERE s.token=?",
            (token,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="登录会话已失效，请重新登录")
    if row["role"] != "teacher":
        raise HTTPException(status_code=403, detail="权限不足：仅教师账号有权访问教师工作台接口")
    return dict(row)


@app.on_event("startup")
def _on_startup() -> None:
    init_db(DB_PATH)
    _start_forgetting_scheduler_daemon()


@app.exception_handler(RemoteGPUUnavailableError)
async def _handle_remote_gpu_unavailable(request: Request, exc: RemoteGPUUnavailableError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc), "remote_gpu_offline": True})


def _safe_under(root: Path, rel: str) -> Path:
    cand = (root / rel.lstrip("/")).resolve()
    root_r = root.resolve()
    if cand != root_r and root_r not in cand.parents:
        raise HTTPException(status_code=403, detail="Forbidden path")
    if not cand.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return cand


def _stream_file_range(file_path: Path, request: Request) -> Response:
    size = file_path.stat().st_size
    ctype, _ = mimetypes.guess_type(str(file_path))
    if not ctype:
        ctype = "application/octet-stream"
    range_hdr = request.headers.get("range")
    if range_hdr and range_hdr.startswith("bytes="):
        m = re.match(r"bytes=(\d*)-(\d*)", range_hdr.strip())
        if not m or (m.group(1) == "" and m.group(2) == ""):
            raise HTTPException(status_code=416, detail="Invalid range")
        if m.group(1) == "":
            start = max(0, size - int(m.group(2)))
            end = size - 1
        else:
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else size - 1
        if start >= size or end < start:
            raise HTTPException(status_code=416, detail="Range not satisfiable")
        end = min(end, size - 1)
        length = end - start + 1

        def _iter() -> Iterator[bytes]:
            with open(file_path, "rb") as fh:
                fh.seek(start)
                rem = length
                while rem > 0:
                    chunk = fh.read(min(65536, rem))
                    if not chunk:
                        break
                    rem -= len(chunk)
                    yield chunk

        return StreamingResponse(
            _iter(),
            status_code=206,
            media_type=ctype,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Range": f"bytes {start}-{end}/{size}",
                "Content-Length": str(length),
                "Cache-Control": "no-store",
            },
        )
    return FileResponse(str(file_path), media_type=ctype, headers={"Accept-Ranges": "bytes", "Cache-Control": "no-store"})


# -------------------- Request Schemas --------------------
class LoginReq(BaseModel):
    username: str
    password: str = "hit2027"


class EventReq(BaseModel):
    student_id: str = "20240101"
    course_id: str = "ai_ch04_mp_neuron"
    event_type: str
    slide_page: int | None = None
    concept_id: str | None = None
    video_time_s: float | None = None
    payload: dict[str, Any] = {}


class SandboxReq(BaseModel):
    student_id: str = "20240101"
    course_id: str = "ai_ch04_mp_neuron"
    slide_page: int = 5
    theta: dict[str, Any] = {}
    prev_theta: dict[str, Any] | None = None
    log_event: bool = True
    source: str = "ui"


class InterruptReq(BaseModel):
    student_id: str = "20240101"
    course_id: str = "ai_ch04_mp_neuron"
    session_id: str = "default_session"
    slide_page: int = 5
    concept_id: str | None = None
    pause_time_s: float = 0.0
    question_text: str
    input_mode: str = "text"
    lang: str | None = None
    current_theta: dict[str, Any] | None = None
    student_prediction: str | None = None
    prereq_answer: str | None = None
    prereq_concept_id: str | None = None
    prereq_expected: str | None = None
    skip_gates: bool = False
    quiz_category: str | None = None


class QuizSubmitReq(BaseModel):
    quiz_id: str
    student_id: str = "20240101"
    student_answer: str
    elapsed_ms: int = 5000
    lang: str = "zh"


class ResumeReq(BaseModel):
    turn_id: str
    student_id: str = "20240101"
    course_id: str = "ai_ch04_mp_neuron"
    resume_time_s: float


class ForgettingAdvanceReq(BaseModel):
    student_id: str = "20240101"
    course_id: str = "ai_ch04_mp_neuron"
    delta_days: float = 15.0


class ForgettingSubmitReq(BaseModel):
    student_id: str = "20240101"
    course_id: str = "ai_ch04_mp_neuron"
    concept_id: str
    question_text: str
    ground_truth: str
    student_answer: str
    elapsed_ms: int = 6000
    theta: dict[str, Any] = {}


class ExamReviewReq(BaseModel):
    student_id: str = "20240101"
    course_id: str = "ai_ch04_mp_neuron"


class ExamQuizSubmitReq(BaseModel):
    student_id: str = "20240101"
    course_id: str = "ai_ch04_mp_neuron"
    review_id: str = ""
    concept_id: str
    question_text: str
    ground_truth: str
    student_answer: str
    elapsed_ms: int = 5000


class TopicCourseReq(BaseModel):
    topic: str
    instructor: str = "苏统华"


class PronunciationReq(BaseModel):
    course_id: str = "ai_ch04_mp_neuron"
    slide_page: int = 5
    beat_index: int = 0
    display_word: str
    spoken_override: str
    original_text: str | None = None


class SimulateLoadReq(BaseModel):
    force_high_load: bool


class AsrBase64Req(BaseModel):
    audio_b64: str
    ext: str = "wav"
    lang: str = "auto"
    student_id: str = "20240101"
    course_id: str = "ai_ch04_mp_neuron"


# -------------------- Health & Auth --------------------
@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return {
        "status": "ok",
        "platform": "智演 (ZhiYan)",
        "remote_gpu": GPU_SCHEDULER.remote_health(),
        "llm": llm_health(),
        "scheduler": GPU_SCHEDULER.status(),
        "forgetting_scheduler": dict(FORGETTING_SCHEDULER_STATUS),
        "db_exists": DB_PATH.is_file(),
    }


@app.post("/api/auth/login")
def api_login(req: LoginReq) -> dict[str, Any]:
    with tx(DB_PATH) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username=?",
            (req.username.strip(),),
        ).fetchone()
        if row is None or not verify_password(req.password, row["password"]):
            raise HTTPException(status_code=401, detail="用户名或密码错误")
        token = f"tok_{uuid.uuid4().hex}"
        now = utc_now_iso()
        conn.execute(
            "INSERT INTO auth_sessions (token, user_id, role, created_at, last_active_at) VALUES (?, ?, ?, ?, ?)",
            (token, row["user_id"], row["role"], now, now),
        )
    if row["role"] == "student":
        log_interaction(row["user_id"], "ai_ch04_mp_neuron", "login", payload={"username": row["username"]})
    return {
        "token": token,
        "user": {
            "user_id": row["user_id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": row["role"],
            "persona": json.loads(row["persona_json"] or "{}"),
        },
    }


@app.get("/api/auth/me")
def api_me(token: str = "") -> dict[str, Any]:
    if not token:
        raise HTTPException(status_code=401, detail="Missing token")
    with tx(DB_PATH) as conn:
        row = conn.execute(
            """SELECT u.* FROM auth_sessions s JOIN users u ON s.user_id = u.user_id WHERE s.token=?""",
            (token,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid token")
    return {
        "user_id": row["user_id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "role": row["role"],
        "persona": json.loads(row["persona_json"] or "{}"),
    }


# -------------------- Courses & Media --------------------
@app.get("/api/courses")
def api_list_courses() -> dict[str, Any]:
    with tx(DB_PATH) as conn:
        rows = conn.execute("SELECT * FROM courses ORDER BY created_at ASC").fetchall()
    out = []
    for r in rows:
        vp = Path(r["master_video_path"]) if r["master_video_path"] else None
        rel_v = None
        if vp and vp.is_file():
            rel_v = "/media/" + str(vp.resolve().relative_to(DATA_DIR.resolve())).replace("\\", "/")
        out.append({
            "course_id": r["course_id"],
            "title": r["title"],
            "course_code": r["course_code"],
            "instructor": r["instructor"],
            "school": r["school"],
            "status": r["status"],
            "video_ready": bool(rel_v),
            "video_url": rel_v,
            "created_at": r["created_at"],
        })
    return {"courses": out}


@app.get("/api/courses/{course_id}")
def api_get_course(course_id: str) -> dict[str, Any]:
    with tx(DB_PATH) as conn:
        r = conn.execute("SELECT * FROM courses WHERE course_id=?", (course_id,)).fetchone()
        if r is None:
            raise HTTPException(status_code=404, detail="Course not found")
        prons = conn.execute(
            "SELECT * FROM pronunciation_rules WHERE course_id=? ORDER BY created_at DESC",
            (course_id,),
        ).fetchall()

    vp = Path(r["master_video_path"]) if r["master_video_path"] else None
    video_url = (
        "/media/" + str(vp.resolve().relative_to(DATA_DIR.resolve())).replace("\\", "/")
        if (vp and vp.is_file()) else None
    )
    tl = json.loads(Path(r["timeline_path"]).read_text(encoding="utf-8")) if (r["timeline_path"] and Path(r["timeline_path"]).is_file()) else None
    sb = json.loads(Path(r["storyboard_path"]).read_text(encoding="utf-8")) if (r["storyboard_path"] and Path(r["storyboard_path"]).is_file()) else None

    # Attach slide PNG URLs & Q&A Vidu loop URLs
    slides_dir = DATA_DIR / "courses" / course_id / "slides"
    slide_pngs = {}
    if slides_dir.is_dir():
        for p in sorted(slides_dir.glob("page_*.png")):
            m = re.search(r"page_(\d+)\.png", p.name)
            if m:
                slide_pngs[int(m.group(1))] = f"/media/courses/{course_id}/slides/{p.name}"

    qa_loops_dir = DATA_DIR / "courses" / "ai_ch04_mp_neuron" / "video" / "qa_loops"
    qa_loops = {}
    if qa_loops_dir.is_dir():
        for mp in sorted(qa_loops_dir.glob("*.mp4")):
            qa_loops[mp.stem] = f"/media/courses/ai_ch04_mp_neuron/video/qa_loops/{mp.name}"

    sb_type = detect_sandbox_type(r["course_id"], r["title"])
    theme_id = str(r["theme_id"] or "tech_cyan")
    l1_theme_meta = CACHE.get_json("l1_theme", f"{theme_id}_1920x1080")
    return {
        "course_id": r["course_id"],
        "title": r["title"],
        "course_code": r["course_code"],
        "instructor": r["instructor"],
        "school": r["school"],
        "theme_id": theme_id,
        "l1_theme_cached": bool(l1_theme_meta),
        "sandbox_type": sb_type,
        "default_sandbox_params": default_params_for_sandbox(sb_type),
        "video_url": video_url,
        "video_ready": bool(video_url),
        "timeline": tl,
        "storyboard_slides": (sb or {}).get("slides", []),
        "slide_pngs": slide_pngs,
        "qa_loops": qa_loops,
        "knowledge_graph": json.loads(r["knowledge_graph_json"] or "{}"),
        "pronunciation_rules": [dict(x) for x in prons],
    }


@app.get("/media/{rel_path:path}")
def api_media(rel_path: str, request: Request) -> Response:
    fp = _safe_under(DATA_DIR, rel_path)
    return _stream_file_range(fp, request)


# -------------------- Student Core Learning, Sandbox, ASR & Fast-Path Q&A --------------------
@app.post("/api/student/event")
def api_student_event(req: EventReq) -> dict[str, Any]:
    lid = log_interaction(
        req.student_id, req.course_id, req.event_type,
        slide_page=req.slide_page, concept_id=req.concept_id,
        video_time_s=req.video_time_s, payload=req.payload,
    )
    return {"ok": True, "log_id": lid}


def _get_course_meta(course_id: str, slide_page: int) -> tuple[str, str, str]:
    """Return (course_title, sandbox_type, slide_context_text) for grounded LLM & multi-course sandboxes."""
    with tx(DB_PATH) as conn:
        r = conn.execute("SELECT title, storyboard_path FROM courses WHERE course_id=?", (course_id,)).fetchone()
    title = r["title"] if r else "《人工智能：原理与应用》第四章：M-P 神经元"
    sb_type = detect_sandbox_type(course_id, title)
    ctx_parts = []
    if r and r["storyboard_path"] and Path(r["storyboard_path"]).is_file():
        sb = json.loads(Path(r["storyboard_path"]).read_text(encoding="utf-8"))
        for sl in sb.get("slides", []):
            if int(sl.get("page", -1)) == int(slide_page):
                ctx_parts.append(str(sl.get("headline") or ""))
                ctx_parts.append(str(sl.get("subhead") or ""))
                for b in sl.get("beats", [])[:2]:
                    ctx_parts.append(str(b.get("narration") or ""))
                break
    return title, sb_type, "；".join([p for p in ctx_parts if p])


@app.post("/api/sandbox/compute")
def api_sandbox_compute(req: SandboxReq) -> dict[str, Any]:
    t0 = time.perf_counter()
    _, sb_type, _ = _get_course_meta(req.course_id, req.slide_page)
    norm = normalize_theta(req.theta) if sb_type == "mp_neuron" else (req.theta or default_params_for_sandbox(sb_type))
    ck = _cache_key("sb_snap_v2", sb_type, json.dumps(norm, sort_keys=True), json.dumps(req.prev_theta or {}, sort_keys=True))
    snap = CACHE.get_json("l2_kernel", ck)
    cache_hit = "l2_kernel" if snap is not None else None
    if snap is None:
        snap = compute_course_sandbox(sb_type, norm, req.prev_theta)
        CACHE.put_json("l2_kernel", ck, snap)
    if req.log_event:
        log_interaction(
            req.student_id, req.course_id, "slider_adjust",
            slide_page=req.slide_page, concept_id="threshold_step" if sb_type == "mp_neuron" else sb_type,
            payload={"sandbox_type": sb_type, "theta": norm, "source": req.source},
        )
    return {
        "sandbox_type": sb_type,
        "snapshot": snap,
        "cache_hit": cache_hit,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


@app.post("/api/asr/transcribe")
async def api_asr_upload(
    file: UploadFile = File(...),
    lang: str = Form("auto"),
    student_id: str = Form("20240101"),
    course_id: str = Form("ai_ch04_mp_neuron"),
) -> dict[str, Any]:
    raw = await file.read()
    ext = Path(file.filename or "audio.webm").suffix.lstrip(".") or "webm"
    res = GPU_SCHEDULER.transcribe_asr(raw, ext=ext, lang=lang, student_id=student_id, course_id=course_id)
    log_interaction(student_id, course_id, "voice_asr", payload={"text": res.get("text", ""), "elapsed_ms": res.get("exec_ms")})
    return res


@app.post("/api/asr/transcribe-b64")
def api_asr_b64(req: AsrBase64Req) -> dict[str, Any]:
    raw = base64.b64decode(req.audio_b64)
    res = GPU_SCHEDULER.transcribe_asr(raw, ext=req.ext, lang=req.lang, student_id=req.student_id, course_id=req.course_id)
    log_interaction(req.student_id, req.course_id, "voice_asr", payload={"text": res.get("text", ""), "elapsed_ms": res.get("exec_ms")})
    return res


def _page_to_concept(course_id: str, slide_page: int, fallback: str = "threshold_step") -> str:
    with tx(DB_PATH) as conn:
        r = conn.execute("SELECT storyboard_path FROM courses WHERE course_id=?", (course_id,)).fetchone()
    if r and r["storyboard_path"] and Path(r["storyboard_path"]).is_file():
        sb = json.loads(Path(r["storyboard_path"]).read_text(encoding="utf-8"))
        for sl in sb.get("slides", []):
            if int(sl["page"]) == int(slide_page):
                return sl.get("concept_id", fallback)
    return fallback


def _snap_pause_point(course_id: str, pause_time_s: float) -> float:
    """Snap to nearest clause pause point within +/-1.5s if timeline exists, else exact pause_time_s."""
    with tx(DB_PATH) as conn:
        r = conn.execute("SELECT timeline_path FROM courses WHERE course_id=?", (course_id,)).fetchone()
    if r and r["timeline_path"] and Path(r["timeline_path"]).is_file():
        tl = json.loads(Path(r["timeline_path"]).read_text(encoding="utf-8"))
        pts = []
        for sl in tl.get("slides", []):
            pts.extend(sl.get("pause_points_global", []))
        if pts:
            nearest = min(pts, key=lambda p: abs(p - pause_time_s))
            if abs(nearest - pause_time_s) <= 1.5:
                return float(nearest)
    return round(float(pause_time_s), 3)


@app.post("/api/qa/interrupt")
def api_qa_interrupt(req: InterruptReq) -> dict[str, Any]:
    """Core fast-path (<3s) live interrupt Q&A endpoint with anti-cheat gate, prereq back-tracing,
    deterministic Python sandbox, 3-tier depth adaptation, same-speaker multilingual TTS, and same-parameter quiz!
    """
    t0 = time.perf_counter()
    cancel_token = CANCEL_MGR.next_token(req.session_id)
    # Mark any previous incomplete turn in same session as cancelled if rapid re-interrupt happened
    with tx(DB_PATH) as conn:
        conn.execute(
            "UPDATE qa_turns SET cancelled=1 WHERE session_id=? AND completed=0",
            (req.session_id,),
        )

    lang = detect_language(req.question_text, req.lang)
    course_title, sb_type, slide_ctx = _get_course_meta(req.course_id, req.slide_page)
    concept_id = req.concept_id or _page_to_concept(req.course_id, req.slide_page)
    resume_time_s = _snap_pause_point(req.course_id, req.pause_time_s)
    states = get_learner_states(req.student_id, req.course_id)
    st_cur = states.get(concept_id, {"mastery": 0.48, "cognitive_load": 0.42})

    prev_theta = normalize_theta(req.current_theta) if sb_type == "mp_neuron" else (req.current_theta or default_params_for_sandbox(sb_type))
    new_theta = extract_params_for_sandbox(sb_type, req.question_text, prev_theta)

    # Deterministic Python sandbox (with L2 cache, supports mp_neuron / gradient_descent / activation_fn)
    ck = _cache_key("sb_snap_v2", sb_type, json.dumps(new_theta, sort_keys=True), json.dumps(prev_theta, sort_keys=True))
    snap = CACHE.get_json("l2_kernel", ck)
    l2_hit = "l2_kernel" if snap is not None else None
    if snap is None:
        snap = compute_course_sandbox(sb_type, new_theta, prev_theta)
        CACHE.put_json("l2_kernel", ck, snap)

    log_interaction(
        req.student_id, req.course_id, "qa_interrupt",
        slide_page=req.slide_page, concept_id=concept_id, video_time_s=req.pause_time_s,
        payload={"question": req.question_text, "lang": lang, "input_mode": req.input_mode, "theta": new_theta},
    )

    # Gate 1: Anti-Direct-Answer Socratic Gate
    if not req.skip_gates and detect_anti_cheat_request(req.question_text, has_prediction=bool(req.student_prediction)):
        hint_prompt = (
            "别急着要最终答案，先自己动一下脑筋：在当前参数下，你先拖动滑块或选一下，样本 B 到底会不会激活（输出 1 还是 0）？提交你的预测后，我立刻给你精确演算并对照。"
            if lang == "zh"
            else "Hold on—before I show the final result, predict whether sample B activates (1 or 0) under these parameters, then we will compare against the exact sandbox computation!"
        )
        tts_gate = GPU_SCHEDULER.synthesize_tts(
            hint_prompt, speaker="teacher", lang=lang, priority="high",
            course_id=req.course_id, student_id=req.student_id,
        )
        fast_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        turn_id = f"turn_{uuid.uuid4().hex[:12]}"
        with tx(DB_PATH) as conn:
            conn.execute(
                """INSERT INTO qa_turns
                   (turn_id, session_id, student_id, course_id, slide_page, concept_id, pause_time_s, resume_time_s,
                    lang, input_mode, question_text, anti_cheat_triggered, depth_tier, theta_json, snapshot_json,
                    response_text, audio_url, fast_latency_ms, degraded_lightweight, cache_layer_hit, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'foundation', ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    turn_id, req.session_id, req.student_id, req.course_id, req.slide_page, concept_id,
                    req.pause_time_s, resume_time_s, lang, req.input_mode, req.question_text,
                    json.dumps(new_theta), json.dumps(snap, ensure_ascii=False), hint_prompt,
                    tts_gate.get("audio_url"), fast_ms, 1 if tts_gate.get("degraded_lightweight") else 0,
                    tts_gate.get("cache_hit") or l2_hit, utc_now_iso(),
                ),
            )
        return {
            "turn_id": turn_id,
            "gate_type": "anti_cheat_prediction",
            "anti_cheat_triggered": True,
            "message": hint_prompt,
            "prediction_options": ["预测输出 1（激活）", "预测输出 0（静息）"],
            "theta": new_theta,
            "audio_url": tts_gate.get("audio_url"),
            "teacher_loop_url": "/media/courses/ai_ch04_mp_neuron/video/qa_loops/qa_listen_loop.mp4",
            "resume_time_s": resume_time_s,
            "fast_latency_ms": fast_ms,
            "degraded_lightweight": bool(tts_gate.get("degraded_lightweight")),
        }

    # Record prerequisite quick-check result if student answered one
    prereq_feedback: str | None = None
    if req.prereq_answer and req.prereq_concept_id:
        p_correct = (req.prereq_answer.strip() == (req.prereq_expected or "").strip()) if req.prereq_expected else True
        update_learner_state_after_quiz(
            req.student_id, req.course_id, req.prereq_concept_id,
            is_correct=p_correct, elapsed_ms=4000,
            error_type=None if p_correct else "recall_failure",
            theta=prev_theta,
        )
        pq_id = f"pquiz_{uuid.uuid4().hex[:10]}"
        p_now = utc_now_iso()
        with tx(DB_PATH) as conn:
            conn.execute(
                """INSERT INTO quiz_records
                   (quiz_id, turn_id, student_id, course_id, slide_page, concept_id, category,
                    question_text, options_json, ground_truth, student_answer, is_correct, elapsed_ms,
                    error_type, remediation_branch, created_at, answered_at)
                   VALUES (?, NULL, ?, ?, ?, ?, 'prereq_check', ?, '[]', ?, ?, ?, 4000, ?, ?, ?, ?)""",
                (
                    pq_id, req.student_id, req.course_id, req.slide_page, req.prereq_concept_id,
                    f"先修前置概念快测 ({req.prereq_concept_id})",
                    req.prereq_expected or req.prereq_answer, req.prereq_answer,
                    1 if p_correct else 0, None if p_correct else "recall_failure",
                    None if p_correct else "key_point_recap", p_now, p_now,
                ),
            )
        prereq_feedback = (
            "前置概念快测答对了！基础很清晰，下面我们直接用你当前参数一步步拆解。"
            if p_correct
            else f"前置概念这里刚好抓到卡点了（正确答案应为：{req.prereq_expected}）。下面我用最直观的基础档位，沿着你当前参数带你一步步看懂。"
        )
        states = get_learner_states(req.student_id, req.course_id)
        st_cur = states.get(concept_id, st_cur)

    # Gate 2: Vague Question -> Prerequisite Knowledge Graph Back-Tracing
    if not req.skip_gates and not req.prereq_answer and detect_vague_question(req.question_text):
        with tx(DB_PATH) as conn:
            crow = conn.execute("SELECT knowledge_graph_json FROM courses WHERE course_id=?", (req.course_id,)).fetchone()
        kg = json.loads(crow["knowledge_graph_json"]) if crow else {}
        weak_pre = find_weakest_prerequisite(kg, concept_id, states)
        if weak_pre:
            pre_msg = f"你问得比较宽泛，我查了你的学习档案，先沿着先修知识图谱回溯前置概念【{weak_pre['name']}】做一道 10 秒快测，帮你精准定位卡点。"
            pre_lead = "已沿着先修知识图谱定位你的前置卡点，先做一道十秒快测。"
            tts_pre = GPU_SCHEDULER.synthesize_tts(
                pre_lead, speaker="teacher", lang="zh", speed_hint="fast", priority="high",
                course_id=req.course_id, student_id=req.student_id,
            )
            fast_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            turn_id = f"turn_{uuid.uuid4().hex[:12]}"
            with tx(DB_PATH) as conn:
                conn.execute(
                    """INSERT INTO qa_turns
                       (turn_id, session_id, student_id, course_id, slide_page, concept_id, pause_time_s, resume_time_s,
                        lang, input_mode, question_text, prereq_check_triggered, prereq_concept_id, depth_tier,
                        theta_json, snapshot_json, response_text, audio_url, fast_latency_ms, degraded_lightweight, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, 'foundation', ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        turn_id, req.session_id, req.student_id, req.course_id, req.slide_page, concept_id,
                        req.pause_time_s, resume_time_s, lang, req.input_mode, req.question_text,
                        weak_pre["concept_id"], json.dumps(new_theta), json.dumps(snap, ensure_ascii=False),
                        pre_msg, tts_pre.get("audio_url"), fast_ms, 1 if tts_pre.get("degraded_lightweight") else 0,
                        utc_now_iso(),
                    ),
                )
            return {
                "turn_id": turn_id,
                "gate_type": "prereq_check",
                "prereq_check_triggered": True,
                "message": pre_msg,
                "weakest_prerequisite": weak_pre,
                "audio_url": tts_pre.get("audio_url"),
                "teacher_loop_url": "/media/courses/ai_ch04_mp_neuron/video/qa_loops/qa_listen_loop.mp4",
                "resume_time_s": resume_time_s,
                "fast_latency_ms": fast_ms,
                "degraded_lightweight": bool(tts_pre.get("degraded_lightweight")),
            }

    # Main Fast-Path Answer (< 3s): 3-tier depth + real Qwen4 LLM grounded on D_t + two-stage CosyVoice3 TTS + course quiz!
    depth_tier = "foundation" if prereq_feedback else choose_depth_tier(st_cur["mastery"], st_cur["cognitive_load"], req.question_text)
    is_stress = str(req.session_id or "").startswith("stress_")
    llm_used = False

    # Call live Qwen4-35B-A3B-Ultra for real student questions (skip during synthetic burst stress tests & degraded bursts)
    degrade_now, _ = GPU_SCHEDULER.should_degrade_lightweight()
    llm_reply = None
    if not is_stress and not degrade_now:
        llm_reply = generate_llm_teacher_reply(
            question=req.question_text,
            course_title=course_title,
            slide_page=req.slide_page,
            slide_context=slide_ctx,
            sandbox_type=sb_type,
            snapshot=snap,
            depth_tier=depth_tier,
            lang=lang,
            student_prediction=req.student_prediction,
            prereq_feedback=prereq_feedback,
            timeout_s=10.0,
        )

    if llm_reply is not None:
        display_text, spoken_text, llm_used = llm_reply
    elif sb_type == "mp_neuron":
        display_text, spoken_text = compose_teacher_reply(
            req.question_text, snap, depth_tier, lang, student_prediction=req.student_prediction,
        )
        if prereq_feedback and lang == "zh":
            display_text = f"{prereq_feedback}{display_text}"
            spoken_text = f"{prereq_feedback}{spoken_text}"
    elif sb_type == "gradient_descent":
        d_g = snap["d"]
        display_text = (
            f"在目标函数 L(w)=w² 上，当前学习率 η={d_g['learning_rate']}、初值 w₀={d_g['w0']}，"
            f"收缩因子 |1-2η|={d_g['contraction_factor']}，经过 {d_g['steps']} 步后 w={d_g['w_final']}（损失 {d_g['loss_final']}），"
            f"表现为【{d_g['regime_zh']}】。可拖动左侧 η 滑块观察临界点 η=0.5 与 η=1.0。"
        )
        spoken_text = f"当前学习率 {d_g['learning_rate']}，收缩因子 {d_g['contraction_factor']}，迭代表现为{d_g['regime_zh']}，你可以拖动滑块对比不同步长。"
    elif sb_type == "activation_fn":
        d_a = snap["d"]
        display_text = (
            f"在输入 z={d_a['z']}、LeakyReLU 斜率 α={d_a['alpha']} 下：Sigmoid(z)={d_a['sigmoid']}（导数 {d_a['sigmoid_grad']}），"
            f"ReLU(z)={d_a['relu']}（导数 {d_a['relu_grad']}），LeakyReLU(z)={d_a['leaky_relu']}（导数 {d_a['leaky_relu_grad']}）。"
            f"当前区间特征：{d_a['status_zh']}。"
        )
        spoken_text = f"当前输入 z 为 {d_a['z']}，ReLU 输出 {d_a['relu']}、导数 {d_a['relu_grad']}，Sigmoid 导数为 {d_a['sigmoid_grad']}，{d_a['status_zh']}。"
    else:  # generic_concept
        display_text = (
            f"结合《{course_title}》第 {req.slide_page} 页要点：{slide_ctx or course_title}。"
            f"针对你的问题“{req.question_text[:48]}”，建议先梳理本节公式中的变量定义与边界假设，再完成下方概念确认题。"
        )
        spoken_text = f"结合本节{course_title}的核心要点，我们先理清公式中的变量定义和边界条件，再做一道确认题巩固一下。"

    if sb_type == "generic_concept":
        snap.setdefault("d", {})["course_title"] = course_title
        snap["d"]["slide_context"] = slide_ctx[:180]

    speed_hint = "slow" if depth_tier == "foundation" else ("fast" if depth_tier == "advanced" else "normal")

    full_ck = _cache_key("tts_v1", "teacher", lang, speed_hint, spoken_text)
    full_cached = CACHE.get_audio(full_ck)
    turn_id = f"turn_{uuid.uuid4().hex[:12]}"
    full_audio_url: str | None = None
    full_audio_status = "ready"

    if full_cached is not None:
        tts_res = GPU_SCHEDULER.synthesize_tts(
            spoken_text, speaker="teacher", lang=lang, speed_hint=speed_hint,
            priority="high", course_id=req.course_id, student_id=req.student_id, allow_degrade=True,
        )
        full_audio_url = tts_res.get("audio_url")
    else:
        if sb_type == "mp_neuron":
            d_now = snap["d"]
            sp_zh = snap["spoken_zh"]
            if lang == "en":
                lead_clause = f"Output A is {d_now['y_a']}, B is {d_now['y_b']}."
            elif lang == "ja":
                lead_clause = f"出力はAが{d_now['y_a']}、Bが{d_now['y_b']}です。"
            else:
                lead_clause = f"演算结果：A输出{sp_zh['y_a']}，B输出{sp_zh['y_b']}。"
        elif sb_type == "gradient_descent":
            lead_clause = (
                "Let's inspect the gradient descent contraction factor and trajectory." if lang == "en"
                else ("勾配降下法の収束係数と軌跡を見てみましょう。" if lang == "ja" else "我们来直接看梯度下降收缩因子与迭代轨迹。")
            )
        elif sb_type == "activation_fn":
            lead_clause = (
                "Let's compare the activation outputs and derivatives at this input." if lang == "en"
                else ("現在の入力に対する活性化関数の出力と微分を比較しましょう。" if lang == "ja" else "我们来对比当前输入下的激活函数数值与导数。")
            )
        else:
            lead_clause = (
                "Let's break down this concept step by step from the current slide." if lang == "en"
                else ("現在のスライドの要点に沿って順を追って解説します。" if lang == "ja" else "我们来结合当前课件要点逐层拆解这个问题。")
            )

        tts_res = GPU_SCHEDULER.synthesize_tts(
            lead_clause, speaker="teacher", lang=lang, speed_hint="fast",
            priority="high", course_id=req.course_id, student_id=req.student_id, allow_degrade=True,
        )
        if not tts_res.get("degraded_lightweight"):
            full_audio_status = "generating"
            def _bg_full_tts(tid: str, sid_sess: str, ctok: int, txt: str, lg: str, sh: str, cid: str, sid: str) -> None:
                try:
                    if not CANCEL_MGR.is_current(sid_sess, ctok):
                        return
                    res_f = GPU_SCHEDULER.synthesize_tts(
                        txt, speaker="teacher", lang=lg, speed_hint=sh,
                        priority="low", course_id=cid, student_id=sid, allow_degrade=False,
                    )
                    with tx(DB_PATH) as c2:
                        c2.execute("UPDATE qa_turns SET audio_url=? WHERE turn_id=?", (res_f.get("audio_url"), tid))
                except Exception:
                    pass
            threading.Thread(
                target=_bg_full_tts,
                args=(turn_id, req.session_id, cancel_token, spoken_text, lang, speed_hint, req.course_id, req.student_id),
                daemon=True,
            ).start()
        else:
            full_audio_url = tts_res.get("audio_url")

    if not CANCEL_MGR.is_current(req.session_id, cancel_token):
        return {"cancelled": True, "message": "Superseded by newer student interruption"}

    # Generate course-specific diagnostic quiz
    q_cat = req.quiz_category or ("transfer" if depth_tier == "advanced" else "concept")
    if sb_type == "mp_neuron":
        quiz_spec = build_single_source_quiz(snap, concept_id, category=q_cat, lang=lang)
    else:
        quiz_spec = build_course_specific_quiz(sb_type, snap, concept_id, lang=lang) or (
            generate_llm_course_quiz(
                course_title=course_title, slide_context=slide_ctx,
                question_context=req.question_text, concept_id=concept_id, lang=lang,
            )
            if not is_stress else None
        ) or {
            "category": "concept",
            "concept_id": concept_id,
            "question": f"【本节概念确认】结合《{course_title}》第 {req.slide_page} 页内容，分析该主题时首要关注的核心要素是？",
            "options": [
                (slide_ctx[:42] if slide_ctx else f"明确《{course_title}》的核心公式与边界条件"),
                "跳过数学推导直接凭感觉猜测结果",
                "忽略输入维度与梯度传播方向",
                "将所有学习参数固定置零",
            ],
            "ground_truth": (slide_ctx[:42] if slide_ctx else f"明确《{course_title}》的核心公式与边界条件"),
        }
    quiz_id = f"quiz_{uuid.uuid4().hex[:12]}"
    fast_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    now = utc_now_iso()

    ja_loop_file = DATA_DIR / "courses" / "ai_ch04_mp_neuron" / "video" / "qa_loops" / "qa_open_warm_ja.mp4"
    if lang == "en":
        qa_open_loop = "/media/courses/ai_ch04_mp_neuron/video/qa_loops/qa_open_warm_en.mp4"
        hd_loop = qa_open_loop
    elif lang == "ja" and ja_loop_file.is_file():
        qa_open_loop = "/media/courses/ai_ch04_mp_neuron/video/qa_loops/qa_open_warm_ja.mp4"
        hd_loop = qa_open_loop
    else:
        qa_open_loop = "/media/courses/ai_ch04_mp_neuron/video/qa_loops/qa_open_warm_zh.mp4"
        hd_loop = "/media/courses/ai_ch04_mp_neuron/video/qa_loops/qa_close_return_zh.mp4"

    with tx(DB_PATH) as conn:
        conn.execute(
            """INSERT INTO qa_turns
               (turn_id, session_id, student_id, course_id, slide_page, concept_id, pause_time_s, resume_time_s,
                lang, input_mode, question_text, anti_cheat_triggered, student_prediction, depth_tier,
                theta_json, snapshot_json, response_text, audio_url, hd_video_url, fast_latency_ms,
                degraded_lightweight, cache_layer_hit, llm_used, hd_lipsync_status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'loop', ?)""",
            (
                turn_id, req.session_id, req.student_id, req.course_id, req.slide_page, concept_id,
                req.pause_time_s, resume_time_s, lang, req.input_mode, req.question_text,
                1 if req.student_prediction else 0, req.student_prediction, depth_tier,
                json.dumps(new_theta), json.dumps(snap, ensure_ascii=False), display_text,
                tts_res.get("audio_url"), hd_loop, fast_ms,
                1 if tts_res.get("degraded_lightweight") else 0,
                tts_res.get("cache_hit") or l2_hit, 1 if llm_used else 0, now,
            ),
        )
        conn.execute(
            """INSERT INTO quiz_records
               (quiz_id, turn_id, student_id, course_id, slide_page, concept_id, category,
                question_text, options_json, ground_truth, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                quiz_id, turn_id, req.student_id, req.course_id, req.slide_page, concept_id,
                quiz_spec["category"], quiz_spec["question"],
                json.dumps(quiz_spec["options"], ensure_ascii=False),
                quiz_spec["ground_truth"], now,
            ),
        )

    return {
        "turn_id": turn_id,
        "gate_type": None,
        "sandbox_type": sb_type,
        "llm_used": llm_used,
        "lang": lang,
        "concept_id": concept_id,
        "depth_tier": depth_tier,
        "display_text": display_text,
        "spoken_text": spoken_text,
        "audio_url": tts_res.get("audio_url"),
        "audio_duration_s": tts_res.get("duration_s"),
        "full_audio_url": full_audio_url,
        "full_audio_status": full_audio_status,
        "hd_lipsync_status": "loop",
        "teacher_open_loop_url": qa_open_loop,
        "teacher_close_loop_url": hd_loop,
        "teacher_listen_loop_url": "/media/courses/ai_ch04_mp_neuron/video/qa_loops/qa_listen_loop.mp4",
        "snapshot": snap,
        "quiz": {
            "quiz_id": quiz_id,
            **quiz_spec,
        },
        "resume_time_s": resume_time_s,
        "fast_latency_ms": fast_ms,
        "degraded_lightweight": bool(tts_res.get("degraded_lightweight")),
        "cache_hit": tts_res.get("cache_hit") or l2_hit,
        "learner_state": st_cur,
    }


@app.get("/api/qa/turn/{turn_id}/audio")
def api_qa_turn_audio(turn_id: str) -> dict[str, Any]:
    with tx(DB_PATH) as conn:
        row = conn.execute("SELECT turn_id, audio_url, degraded_lightweight FROM qa_turns WHERE turn_id=?", (turn_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Turn not found")
    return {"turn_id": turn_id, "audio_url": row["audio_url"], "degraded_lightweight": bool(row["degraded_lightweight"])}


@app.post("/api/qa/turn/{turn_id}/lipsync")
def api_qa_turn_trigger_lipsync(turn_id: str) -> dict[str, Any]:
    """Slow-path HD upgrade: synthesize a REAL audio-driven Vidu S3 lip-synced MP4 on remote GPU 0 for this Q&A turn."""
    with tx(DB_PATH) as conn:
        row = conn.execute(
            "SELECT turn_id, course_id, student_id, lang, audio_url, hd_video_url, hd_lipsync_status FROM qa_turns WHERE turn_id=?",
            (turn_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Turn not found")
    if row["hd_lipsync_status"] == "ready" and row["hd_video_url"] and "/l5_video/" in row["hd_video_url"]:
        return {"turn_id": turn_id, "status": "ready", "hd_video_url": row["hd_video_url"]}
    if not row["audio_url"]:
        raise HTTPException(status_code=400, detail="Turn has no audio yet")

    audio_rel = str(row["audio_url"]).removeprefix("/media/")
    wav_path = DATA_DIR / audio_rel
    if not wav_path.is_file():
        raise HTTPException(status_code=404, detail="Turn audio WAV not found")

    with tx(DB_PATH) as conn:
        conn.execute("UPDATE qa_turns SET hd_lipsync_status='generating' WHERE turn_id=?", (turn_id,))

    def _bg_lipsync(tid: str, wp: Path, lg: str, cid: str, sid: str) -> None:
        try:
            res = GPU_SCHEDULER.synthesize_lipsync(
                wp.read_bytes(), clip_id=tid, lang=lg, max_dur_s=6.0, course_id=cid, student_id=sid,
            )
            with tx(DB_PATH) as c2:
                c2.execute(
                    "UPDATE qa_turns SET hd_video_url=?, hd_lipsync_status='ready' WHERE turn_id=?",
                    (res["video_url"], tid),
                )
        except Exception:
            with tx(DB_PATH) as c2:
                c2.execute("UPDATE qa_turns SET hd_lipsync_status='failed' WHERE turn_id=?", (tid,))

    threading.Thread(
        target=_bg_lipsync,
        args=(turn_id, wav_path, row["lang"] or "zh", row["course_id"], row["student_id"]),
        daemon=True,
    ).start()
    return {"turn_id": turn_id, "status": "generating", "message": "已进入远端 GPU 低优先级队列生成 Vidu S3 实时口型同步视频"}


@app.get("/api/qa/turn/{turn_id}/hd-video")
def api_qa_turn_hd_video(turn_id: str) -> dict[str, Any]:
    with tx(DB_PATH) as conn:
        row = conn.execute(
            "SELECT turn_id, hd_video_url, hd_lipsync_status FROM qa_turns WHERE turn_id=?",
            (turn_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Turn not found")
    return {
        "turn_id": turn_id,
        "status": row["hd_lipsync_status"] or "loop",
        "hd_video_url": row["hd_video_url"],
    }


@app.get("/api/qa/quiz/{quiz_id}/audio")
def api_quiz_remediation_audio(quiz_id: str) -> dict[str, Any]:
    """Poll endpoint for seamless continuation of full tailored CosyVoice 3 remediation narration."""
    with tx(DB_PATH) as conn:
        row = conn.execute(
            "SELECT quiz_id, remediation_audio_url FROM quiz_records WHERE quiz_id=?",
            (quiz_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Quiz not found")
    return {"quiz_id": quiz_id, "audio_url": row["remediation_audio_url"]}


@app.post("/api/qa/quiz/submit")
def api_quiz_submit(req: QuizSubmitReq) -> dict[str, Any]:
    """Grade same-parameter quiz -> diagnose 1 of 4 cognitive error types -> synthesize targeted remediation
    branch (要点回顾 / 反例辨析 / 分步解析 / 变式训练) + immediate retest OR unlock return to main lecture!
    """
    t0 = time.perf_counter()
    with tx(DB_PATH) as conn:
        qrow = conn.execute("SELECT * FROM quiz_records WHERE quiz_id=?", (req.quiz_id,)).fetchone()
        if qrow is None:
            raise HTTPException(status_code=404, detail="Quiz not found")
        trow = conn.execute("SELECT * FROM qa_turns WHERE turn_id=?", (qrow["turn_id"],)).fetchone() if qrow["turn_id"] else None

    snap = json.loads(trow["snapshot_json"]) if (trow and trow["snapshot_json"]) else compute_mp_snapshot(DEFAULT_THETA)
    lang = req.lang or (trow["lang"] if trow else "zh")
    diag = diagnose_quiz_answer(dict(qrow), req.student_answer, req.elapsed_ms, snap, lang=lang)

    updated_state = update_learner_state_after_quiz(
        req.student_id,
        qrow["course_id"],
        qrow["concept_id"],
        is_correct=diag["is_correct"],
        elapsed_ms=req.elapsed_ms,
        error_type=diag["error_type"],
        theta=snap["theta"],
    )

    remed = diag["remediation"]
    tts_lang = lang if (lang in ("en", "ja") and f"spoken_{lang}" in remed) else "zh"
    spoken_full = remed.get(f"spoken_{tts_lang}") or remed["spoken_zh"]
    spoken_lead = remed.get(f"lead_spoken_{tts_lang}") or spoken_full

    # Fast-path two-stage audio for quiz diagnosis & remediation with seamless DB-backed continuation!
    rem_full_ck = _cache_key("tts_v1", "teacher", tts_lang, "normal", spoken_full)
    rem_full_status = "ready"
    if CACHE.get_audio(rem_full_ck) is not None:
        rem_audio = GPU_SCHEDULER.synthesize_tts(
            spoken_full, speaker="teacher", lang=tts_lang, priority="high",
            course_id=qrow["course_id"], student_id=req.student_id,
        )
    else:
        rem_audio = GPU_SCHEDULER.synthesize_tts(
            spoken_lead, speaker="teacher", lang=tts_lang, speed_hint="fast", priority="high",
            course_id=qrow["course_id"], student_id=req.student_id,
        )
        if spoken_lead != spoken_full and not rem_audio.get("degraded_lightweight"):
            rem_full_status = "generating"
            def _bg_rem_tts(qid_bg: str, txt: str, lg: str, cid: str, sid: str) -> None:
                try:
                    res_full = GPU_SCHEDULER.synthesize_tts(
                        txt, speaker="teacher", lang=lg, priority="low",
                        course_id=cid, student_id=sid, allow_degrade=False,
                    )
                    with tx(DB_PATH) as c2:
                        c2.execute(
                            "UPDATE quiz_records SET remediation_audio_url=? WHERE quiz_id=?",
                            (res_full.get("audio_url"), qid_bg),
                        )
                except Exception:
                    pass
            threading.Thread(
                target=_bg_rem_tts,
                args=(req.quiz_id, spoken_full, tts_lang, qrow["course_id"], req.student_id),
                daemon=True,
            ).start()

    now = utc_now_iso()
    retest_quiz = None
    with tx(DB_PATH) as conn:
        conn.execute(
            """UPDATE quiz_records
               SET student_answer=?, is_correct=?, elapsed_ms=?, error_type=?, remediation_branch=?,
                   remediation_payload_json=?, remediation_audio_url=?, answered_at=?
               WHERE quiz_id=?""",
            (
                req.student_answer, 1 if diag["is_correct"] else 0, req.elapsed_ms,
                diag["error_type"], diag["remediation_branch"],
                json.dumps(remed, ensure_ascii=False), rem_audio.get("audio_url"), now, req.quiz_id,
            ),
        )
        if not diag["is_correct"]:
            retest_cat = remed.get("retest_category", "concept")
            sb_type_q = snap.get("sandbox_type", "mp_neuron")
            if sb_type_q == "mp_neuron":
                retest_spec = build_single_source_quiz(snap, qrow["concept_id"], category=retest_cat, lang=lang)
            else:
                retest_spec = build_course_specific_quiz(sb_type_q, snap, qrow["concept_id"], lang=lang) or build_single_source_quiz(compute_mp_snapshot(DEFAULT_THETA), qrow["concept_id"], category="concept", lang=lang)
            retest_id = f"quiz_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """INSERT INTO quiz_records
                   (quiz_id, turn_id, student_id, course_id, slide_page, concept_id, category,
                    question_text, options_json, ground_truth, retest_of_quiz_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    retest_id, qrow["turn_id"], req.student_id, qrow["course_id"],
                    qrow["slide_page"], qrow["concept_id"], retest_spec["category"],
                    retest_spec["question"], json.dumps(retest_spec["options"], ensure_ascii=False),
                    retest_spec["ground_truth"], req.quiz_id, now,
                ),
            )
            retest_quiz = {"quiz_id": retest_id, **retest_spec}

    log_interaction(
        req.student_id, qrow["course_id"], "quiz_submit",
        slide_page=qrow["slide_page"], concept_id=qrow["concept_id"],
        payload={"quiz_id": req.quiz_id, "is_correct": diag["is_correct"], "error_type": diag["error_type"], "branch": diag["remediation_branch"]},
    )

    ja_loop_file = DATA_DIR / "courses" / "ai_ch04_mp_neuron" / "video" / "qa_loops" / "qa_open_warm_ja.mp4"
    close_loop_url = (
        "/media/courses/ai_ch04_mp_neuron/video/qa_loops/qa_open_warm_en.mp4"
        if lang == "en"
        else (
            "/media/courses/ai_ch04_mp_neuron/video/qa_loops/qa_open_warm_ja.mp4"
            if (lang == "ja" and ja_loop_file.is_file())
            else "/media/courses/ai_ch04_mp_neuron/video/qa_loops/qa_close_return_zh.mp4"
        )
    )
    return {
        "quiz_id": req.quiz_id,
        "is_correct": diag["is_correct"],
        "error_type": diag["error_type"],
        "error_name_zh": diag.get("error_name_zh"),
        "remediation_branch": diag["remediation_branch"],
        "remediation_branch_zh": diag.get("remediation_branch_zh"),
        "remediation": remed,
        "audio_url": rem_audio.get("audio_url"),
        "remediation_full_audio_status": rem_full_status,
        "retest_quiz": retest_quiz,
        "can_resume_main": bool(diag["is_correct"]),
        "resume_time_s": float(trow["resume_time_s"]) if trow else 0.0,
        "teacher_close_loop_url": close_loop_url,
        "updated_state": updated_state,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }


@app.post("/api/qa/resume")
def api_qa_resume(req: ResumeReq) -> dict[str, Any]:
    with tx(DB_PATH) as conn:
        conn.execute("UPDATE qa_turns SET completed=1 WHERE turn_id=?", (req.turn_id,))
    log_interaction(req.student_id, req.course_id, "resume_main_lecture", video_time_s=req.resume_time_s, payload={"turn_id": req.turn_id})
    return {"ok": True, "turn_id": req.turn_id, "resume_time_s": req.resume_time_s}


@app.get("/api/student/{student_id}/profile")
def api_student_profile(student_id: str, course_id: str = "ai_ch04_mp_neuron") -> dict[str, Any]:
    states = get_learner_states(student_id, course_id)
    with tx(DB_PATH) as conn:
        user = conn.execute("SELECT user_id, username, display_name, persona_json FROM users WHERE user_id=?", (student_id,)).fetchone()
        turns = conn.execute(
            "SELECT turn_id, slide_page, concept_id, lang, question_text, depth_tier, fast_latency_ms, degraded_lightweight, completed, created_at FROM qa_turns WHERE student_id=? AND course_id=? ORDER BY created_at DESC LIMIT 20",
            (student_id, course_id),
        ).fetchall()
        quizzes = conn.execute(
            "SELECT quiz_id, concept_id, category, is_correct, error_type, remediation_branch, created_at, answered_at FROM quiz_records WHERE student_id=? AND course_id=? ORDER BY created_at DESC LIMIT 30",
            (student_id, course_id),
        ).fetchall()
        log_count = conn.execute(
            "SELECT COUNT(*) AS c FROM interaction_logs WHERE student_id=? AND course_id=?",
            (student_id, course_id),
        ).fetchone()["c"]
    return {
        "user": {
            "user_id": user["user_id"],
            "display_name": user["display_name"],
            "persona": json.loads(user["persona_json"] or "{}"),
        } if user else None,
        "states": states,
        "recent_turns": [dict(t) for t in turns],
        "recent_quizzes": [dict(q) for q in quizzes],
        "interaction_log_count": log_count,
    }


# -------------------- Forgetting Curve & Exam Review MP4 --------------------
@app.get("/api/review/forgetting/scheduler")
def api_forgetting_scheduler_status() -> dict[str, Any]:
    return dict(FORGETTING_SCHEDULER_STATUS)


@app.get("/api/review/forgetting/{student_id}/{course_id}")
def api_forgetting_queue(student_id: str, course_id: str) -> dict[str, Any]:
    return get_forgetting_review_queue(student_id, course_id)


@app.post("/api/review/forgetting/advance")
def api_forgetting_advance(req: ForgettingAdvanceReq) -> dict[str, Any]:
    return advance_forgetting_curve(req.student_id, req.course_id, req.delta_days)


@app.post("/api/review/forgetting/submit")
def api_forgetting_submit(req: ForgettingSubmitReq) -> dict[str, Any]:
    is_correct = req.student_answer.strip() == req.ground_truth.strip()
    norm_th = normalize_theta(req.theta)
    if is_correct:
        err_type = None
        branch = None
    else:
        snap_f = compute_mp_snapshot(norm_th)
        cat_f = "transfer" if req.concept_id == "mp_and_gate" else ("procedural" if req.concept_id == "weighted_sum" else "concept")
        diag_f = diagnose_quiz_answer(
            {"ground_truth": req.ground_truth, "category": cat_f},
            req.student_answer, req.elapsed_ms, snap_f, lang="zh",
        )
        err_type = diag_f["error_type"] or "recall_failure"
        branch = diag_f["remediation_branch"] or "key_point_recap"
    updated = update_learner_state_after_quiz(
        req.student_id, req.course_id, req.concept_id,
        is_correct=is_correct, elapsed_ms=req.elapsed_ms,
        error_type=err_type, theta=norm_th,
    )
    now = utc_now_iso()
    qid = f"fsub_{uuid.uuid4().hex[:10]}"
    with tx(DB_PATH) as conn:
        conn.execute(
            """INSERT INTO quiz_records
               (quiz_id, turn_id, student_id, course_id, slide_page, concept_id, category,
                question_text, options_json, ground_truth, student_answer, is_correct, elapsed_ms,
                error_type, remediation_branch, created_at, answered_at)
               VALUES (?, NULL, ?, ?, 5, ?, 'forgetting_retest', ?, '[]', ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                qid, req.student_id, req.course_id, req.concept_id, req.question_text,
                req.ground_truth, req.student_answer, 1 if is_correct else 0, req.elapsed_ms,
                err_type, branch, now, now,
            ),
        )
    log_interaction(req.student_id, req.course_id, "forgetting_retest_submit", concept_id=req.concept_id, payload={"is_correct": is_correct, "error_type": err_type})
    spoken = "延迟复测回答正确！该知识点记忆已经重新加固。" if is_correct else "这一题触发了遗忘回顾，建议点开下方要点回顾或生成考前个人串讲微课巩固一遍。"
    tts_res = GPU_SCHEDULER.synthesize_tts(spoken, speaker="teacher", lang="zh", priority="high", course_id=req.course_id, student_id=req.student_id)
    return {
        "quiz_id": qid,
        "is_correct": is_correct,
        "error_type": err_type,
        "remediation_branch": branch,
        "updated_state": updated,
        "message": spoken,
        "audio_url": tts_res.get("audio_url"),
        "queue": get_forgetting_review_queue(req.student_id, req.course_id),
    }


@app.post("/api/review/exam/generate")
def api_exam_review_generate(req: ExamReviewReq) -> dict[str, Any]:
    return generate_personalized_exam_review(req.student_id, req.course_id)


@app.post("/api/review/exam/quiz/submit")
def api_exam_quiz_submit(req: ExamQuizSubmitReq) -> dict[str, Any]:
    """Persist exam consolidation quiz answers into SQLite quiz_records and update learner mastery/retention."""
    is_correct = req.student_answer.strip() == req.ground_truth.strip()
    err_type = None if is_correct else "recall_failure"
    branch = None if is_correct else "key_point_recap"
    updated = update_learner_state_after_quiz(
        req.student_id, req.course_id, req.concept_id,
        is_correct=is_correct, elapsed_ms=req.elapsed_ms,
        error_type=err_type, theta=DEFAULT_THETA,
    )
    now = utc_now_iso()
    qid = f"equiz_{uuid.uuid4().hex[:10]}"
    with tx(DB_PATH) as conn:
        conn.execute(
            """INSERT INTO quiz_records
               (quiz_id, turn_id, student_id, course_id, slide_page, concept_id, category,
                question_text, options_json, ground_truth, student_answer, is_correct, elapsed_ms,
                error_type, remediation_branch, created_at, answered_at)
               VALUES (?, NULL, ?, ?, 5, ?, 'exam_consolidation', ?, '[]', ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                qid, req.student_id, req.course_id, req.concept_id, req.question_text,
                req.ground_truth, req.student_answer, 1 if is_correct else 0, req.elapsed_ms,
                err_type, branch, now, now,
            ),
        )
    log_interaction(
        req.student_id, req.course_id, "exam_quiz_submit",
        concept_id=req.concept_id,
        payload={"review_id": req.review_id, "quiz_id": qid, "is_correct": is_correct},
    )
    return {
        "quiz_id": qid,
        "is_correct": is_correct,
        "updated_state": updated,
        "message": (
            f"回答正确！概念掌握度已更新至 {round(updated['mastery']*100)}% 并已写入档案。"
            if is_correct
            else f"回答有误（标准答案：{req.ground_truth}），已记录薄弱项并同步更新掌握度。"
        ),
    }


@app.get("/api/review/exam/list/{student_id}/{course_id}")
def api_exam_review_list(student_id: str, course_id: str) -> dict[str, Any]:
    with tx(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT * FROM exam_reviews WHERE student_id=? AND course_id=? ORDER BY created_at DESC LIMIT 10",
            (student_id, course_id),
        ).fetchall()
    return {
        "reviews": [
            {
                "review_id": r["review_id"],
                "weak_concepts": json.loads(r["weak_concepts_json"]),
                "video_url": r["video_url"],
                "duration_s": r["duration_s"],
                "consolidation_quiz": json.loads(r["quiz_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


# -------------------- Teacher Workbench (Teacher RBAC Protected) --------------------
@app.post("/api/teacher/pptx/upload")
async def api_teacher_pptx_upload(
    file: UploadFile = File(...),
    title: str = Form(""),
    course_code: str = Form("HIT · UPLOAD"),
    max_slides: int = Form(4),
    _teacher: dict[str, Any] = Depends(require_teacher),
) -> dict[str, Any]:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty PPTX file")
    return build_course_from_uploaded_pptx(
        raw, file.filename or "deck.pptx",
        title=title.strip() or None,
        course_code=course_code,
        max_slides=max(1, min(8, int(max_slides))),
    )


@app.post("/api/teacher/topic/generate")
def api_teacher_topic_generate(req: TopicCourseReq, _teacher: dict[str, Any] = Depends(require_teacher)) -> dict[str, Any]:
    return generate_topic_microcourse(req.topic, instructor=req.instructor)


@app.post("/api/teacher/pronunciation/override")
def api_teacher_pronunciation(req: PronunciationReq, _teacher: dict[str, Any] = Depends(require_teacher)) -> dict[str, Any]:
    return apply_pronunciation_override(
        req.course_id, req.slide_page, req.beat_index,
        req.display_word, req.spoken_override, req.original_text,
    )


@app.get("/api/teacher/pronunciation/{course_id}")
def api_teacher_pronunciation_list(course_id: str, _teacher: dict[str, Any] = Depends(require_teacher)) -> dict[str, Any]:
    with tx(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT * FROM pronunciation_rules WHERE course_id=? ORDER BY created_at DESC LIMIT 30",
            (course_id,),
        ).fetchall()
    return {"rules": [dict(r) for r in rows]}


@app.get("/api/teacher/heatmap/{course_id}")
def api_teacher_heatmap(course_id: str, _teacher: dict[str, Any] = Depends(require_teacher)) -> dict[str, Any]:
    return get_class_heatmap(course_id)


@app.post("/api/teacher/heatmap/{course_id}/microcourse")
def api_teacher_heatmap_mc(course_id: str, _teacher: dict[str, Any] = Depends(require_teacher)) -> dict[str, Any]:
    return generate_heatmap_common_error_microcourse(course_id)


@app.post("/api/teacher/scorm/{course_id}/export")
def api_teacher_scorm_export(course_id: str, _teacher: dict[str, Any] = Depends(require_teacher)) -> dict[str, Any]:
    return export_scorm_12_package(course_id)


# -------------------- Dual-Priority GPU Queue API --------------------
@app.get("/api/gpu/status")
def api_gpu_status() -> dict[str, Any]:
    with tx(DB_PATH) as conn:
        recent = conn.execute("SELECT * FROM gpu_jobs ORDER BY created_at DESC LIMIT 25").fetchall()
    return {
        "scheduler": GPU_SCHEDULER.status(),
        "remote": GPU_SCHEDULER.remote_health(),
        "recent_jobs": [dict(r) for r in recent],
    }


@app.post("/api/gpu/simulate-load")
def api_gpu_simulate_load(req: SimulateLoadReq, _teacher: dict[str, Any] = Depends(require_teacher)) -> dict[str, Any]:
    GPU_SCHEDULER.force_high_load = bool(req.force_high_load)
    return {"force_high_load": GPU_SCHEDULER.force_high_load, "scheduler": GPU_SCHEDULER.status()}


# -------------------- Frontend Static Files --------------------
@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "index.html"), headers={"Cache-Control": "no-store"})


@app.get("/{asset_path:path}")
def serve_frontend_asset(asset_path: str) -> FileResponse:
    fp = _safe_under(FRONTEND_DIR, asset_path)
    return FileResponse(str(fp), headers={"Cache-Control": "no-store"})
