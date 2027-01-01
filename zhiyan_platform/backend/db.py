"""Persistent SQLite (WAL mode) storage layer for ZhiYan platform.

Stores all student/teacher accounts, courses, knowledge graphs, 5D learner states,
per-student timestamped interaction logs, Q&A turns, quiz records, pronunciation rules,
dual-priority GPU jobs, forgetting-curve schedules, and personalized exam review videos.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

ZHIYAN_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ZHIYAN_ROOT / "data" / "db" / "zhiyan.db"
STORYBOARD_CH04 = ZHIYAN_ROOT / "media_pipeline" / "storyboard_ch04.json"

_LOCAL = threading.local()
_INIT_LOCK = threading.Lock()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def hash_password(plain: str) -> str:
    """Create a salted PBKDF2-HMAC-SHA256 credential string (never store plaintext passwords)."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return f"pbkdf2_sha256${salt}${dk}"


def verify_password(plain: str, stored: str) -> bool:
    if stored.startswith("pbkdf2_sha256$"):
        parts = stored.split("$")
        if len(parts) != 3:
            return False
        _, salt, expected = parts
        dk = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
        return hmac.compare_digest(dk, expected)
    return hmac.compare_digest(plain, stored)


def get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    key = str(db_path)
    conns = getattr(_LOCAL, "conns", None)
    if conns is None:
        conns = {}
        _LOCAL.conns = conns
    conn = conns.get(key)
    if conn is None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=15000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conns[key] = conn
    return conn


@contextmanager
def tx(db_path: Path = DB_PATH) -> Iterator[sqlite3.Connection]:
    conn = get_conn(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    password TEXT NOT NULL,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('student', 'teacher')),
    persona_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_sessions (
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_active_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS courses (
    course_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    course_code TEXT NOT NULL,
    instructor TEXT NOT NULL,
    school TEXT NOT NULL,
    theme_id TEXT NOT NULL DEFAULT 'tech_cyan',
    source_pptx TEXT,
    master_video_path TEXT,
    timeline_path TEXT,
    storyboard_path TEXT,
    knowledge_graph_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'published',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS learner_states (
    student_id TEXT NOT NULL,
    course_id TEXT NOT NULL,
    concept_id TEXT NOT NULL,
    mastery REAL NOT NULL DEFAULT 0.48,
    attention REAL NOT NULL DEFAULT 0.80,
    engagement REAL NOT NULL DEFAULT 0.72,
    cognitive_load REAL NOT NULL DEFAULT 0.42,
    misconceptions_json TEXT NOT NULL DEFAULT '[]',
    last_practiced_at TEXT NOT NULL,
    simulated_days_elapsed REAL NOT NULL DEFAULT 0.0,
    retention_score REAL NOT NULL DEFAULT 0.48,
    review_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (student_id, course_id, concept_id)
);

CREATE TABLE IF NOT EXISTS interaction_logs (
    log_id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    course_id TEXT NOT NULL,
    slide_page INTEGER,
    concept_id TEXT,
    event_type TEXT NOT NULL,
    video_time_s REAL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_student_time ON interaction_logs(student_id, created_at);
CREATE INDEX IF NOT EXISTS idx_logs_course_page ON interaction_logs(course_id, slide_page, event_type);

CREATE TABLE IF NOT EXISTS qa_turns (
    turn_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    student_id TEXT NOT NULL,
    course_id TEXT NOT NULL,
    slide_page INTEGER NOT NULL,
    concept_id TEXT NOT NULL,
    pause_time_s REAL NOT NULL,
    resume_time_s REAL NOT NULL,
    lang TEXT NOT NULL DEFAULT 'zh',
    input_mode TEXT NOT NULL DEFAULT 'text',
    question_text TEXT NOT NULL,
    anti_cheat_triggered INTEGER NOT NULL DEFAULT 0,
    student_prediction TEXT,
    prereq_check_triggered INTEGER NOT NULL DEFAULT 0,
    prereq_concept_id TEXT,
    depth_tier TEXT NOT NULL DEFAULT 'standard',
    theta_json TEXT NOT NULL DEFAULT '{}',
    snapshot_json TEXT NOT NULL DEFAULT '{}',
    response_text TEXT NOT NULL,
    audio_url TEXT,
    hd_video_url TEXT,
    fast_latency_ms REAL NOT NULL DEFAULT 0.0,
    degraded_lightweight INTEGER NOT NULL DEFAULT 0,
    cache_layer_hit TEXT,
    cancelled INTEGER NOT NULL DEFAULT 0,
    completed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quiz_records (
    quiz_id TEXT PRIMARY KEY,
    turn_id TEXT,
    student_id TEXT NOT NULL,
    course_id TEXT NOT NULL,
    slide_page INTEGER NOT NULL,
    concept_id TEXT NOT NULL,
    category TEXT NOT NULL,
    question_text TEXT NOT NULL,
    options_json TEXT NOT NULL,
    ground_truth TEXT NOT NULL,
    student_answer TEXT,
    is_correct INTEGER,
    elapsed_ms INTEGER,
    error_type TEXT,
    remediation_branch TEXT,
    remediation_payload_json TEXT,
    retest_of_quiz_id TEXT,
    created_at TEXT NOT NULL,
    answered_at TEXT
);

CREATE TABLE IF NOT EXISTS pronunciation_rules (
    rule_id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL,
    slide_page INTEGER NOT NULL,
    beat_index INTEGER NOT NULL,
    display_word TEXT NOT NULL,
    spoken_override TEXT NOT NULL,
    original_text TEXT NOT NULL,
    spoken_sentence TEXT NOT NULL,
    audio_url TEXT NOT NULL,
    asr_verified_text TEXT,
    cer REAL,
    duration_s REAL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS gpu_jobs (
    job_id TEXT PRIMARY KEY,
    priority TEXT NOT NULL CHECK(priority IN ('high', 'low')),
    job_type TEXT NOT NULL,
    course_id TEXT,
    student_id TEXT,
    status TEXT NOT NULL,
    queue_wait_ms REAL NOT NULL DEFAULT 0.0,
    exec_ms REAL NOT NULL DEFAULT 0.0,
    degraded_lightweight INTEGER NOT NULL DEFAULT 0,
    cache_hit TEXT,
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS exam_reviews (
    review_id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    course_id TEXT NOT NULL,
    weak_concepts_json TEXT NOT NULL,
    video_url TEXT NOT NULL,
    duration_s REAL NOT NULL,
    quiz_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS heatmap_microcourses (
    mc_id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL,
    top_concepts_json TEXT NOT NULL,
    video_url TEXT NOT NULL,
    duration_s REAL NOT NULL,
    summary_text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def init_db(db_path: Path = DB_PATH) -> None:
    with _INIT_LOCK:
        with tx(db_path) as conn:
            conn.executescript(SCHEMA_SQL)
            # Non-destructive schema migrations for newly added observability & audio continuation columns
            for tbl, col, ddl in [
                ("quiz_records", "remediation_audio_url", "ALTER TABLE quiz_records ADD COLUMN remediation_audio_url TEXT"),
                ("qa_turns", "llm_used", "ALTER TABLE qa_turns ADD COLUMN llm_used INTEGER NOT NULL DEFAULT 0"),
                ("qa_turns", "hd_lipsync_status", "ALTER TABLE qa_turns ADD COLUMN hd_lipsync_status TEXT DEFAULT 'loop'"),
            ]:
                cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                if col not in cols:
                    conn.execute(ddl)
            now = utc_now_iso()
            # Seed default student (Hydrogen dummy student persona) + teacher
            student_persona = {
                "name": "林思远",
                "student_no": "20240101",
                "traits": "很聪明、知识基础一般、勤奋一般、记忆一般",
                "intelligence": "high",
                "prior_knowledge": "average",
                "diligence": "average",
                "memory": "average",
                "major": "人工智能（本科二年级）",
            }
            conn.execute(
                """INSERT OR IGNORE INTO users
                   (user_id, username, password, display_name, role, persona_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                ("20240101", "20240101", hash_password("hit2027"), "林思远 (20240101)", "student", json.dumps(student_persona, ensure_ascii=False), now),
            )
            conn.execute(
                """INSERT OR IGNORE INTO users
                   (user_id, username, password, display_name, role, persona_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                ("T001", "teacher_su", hash_password("hit2027"), "苏统华 教授", "teacher", json.dumps({"title": "计算学部教授"}, ensure_ascii=False), now),
            )
            # Upgrade any legacy plaintext password rows to salted PBKDF2-SHA256
            legacy_users = conn.execute("SELECT user_id, password FROM users WHERE password NOT LIKE 'pbkdf2_sha256$%'").fetchall()
            for lu in legacy_users:
                conn.execute("UPDATE users SET password=? WHERE user_id=?", (hash_password(lu["password"]), lu["user_id"]))

            # Seed flagship course: Ch04 M-P Neuron
            if STORYBOARD_CH04.is_file():
                sb = json.loads(STORYBOARD_CH04.read_text(encoding="utf-8"))
                cid = sb["course_id"]
                video_p = str(ZHIYAN_ROOT / "data" / "courses" / cid / "video" / "ai_ch04_mp_neuron_master_1080p24.mp4")
                tl_p = str(ZHIYAN_ROOT / "data" / "courses" / cid / "video" / "render_timeline.json")
                conn.execute(
                    """INSERT OR IGNORE INTO courses
                       (course_id, title, course_code, instructor, school, theme_id, source_pptx,
                        master_video_path, timeline_path, storyboard_path, knowledge_graph_json, status, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'published', ?, ?)""",
                    (
                        cid,
                        sb["title"],
                        sb["course_code"],
                        sb["instructor"],
                        sb["school"],
                        sb.get("theme_id", "tech_cyan"),
                        sb.get("source_pptx", ""),
                        video_p,
                        tl_p,
                        str(STORYBOARD_CH04),
                        json.dumps(sb.get("knowledge_graph", {}), ensure_ascii=False),
                        now,
                        now,
                    ),
                )
                # Seed initial 5D learner state for 20240101 across all 6 concepts
                # Reflecting "知识一般" (initial mastery 0.44 - 0.56)
                init_mastery = {
                    "bio_neuron": 0.58,
                    "mp_concept": 0.52,
                    "weighted_sum": 0.48,
                    "threshold_step": 0.44,
                    "bio_mapping": 0.50,
                    "mp_and_gate": 0.45,
                }
                for node in sb.get("knowledge_graph", {}).get("nodes", []):
                    nid = node["id"]
                    m0 = init_mastery.get(nid, 0.48)
                    conn.execute(
                        """INSERT OR IGNORE INTO learner_states
                           (student_id, course_id, concept_id, mastery, attention, engagement, cognitive_load,
                            misconceptions_json, last_practiced_at, simulated_days_elapsed, retention_score, review_count)
                           VALUES (?, ?, ?, ?, 0.80, 0.72, 0.42, '[]', ?, 0.0, ?, 0)""",
                        ("20240101", cid, nid, m0, now, m0),
                    )


def log_interaction(
    student_id: str,
    course_id: str,
    event_type: str,
    *,
    slide_page: int | None = None,
    concept_id: str | None = None,
    video_time_s: float | None = None,
    payload: dict[str, Any] | None = None,
    db_path: Path = DB_PATH,
) -> str:
    lid = f"log_{uuid.uuid4().hex[:14]}"
    with tx(db_path) as conn:
        conn.execute(
            """INSERT INTO interaction_logs
               (log_id, student_id, course_id, slide_page, concept_id, event_type, video_time_s, payload_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                lid,
                student_id,
                course_id,
                slide_page,
                concept_id,
                event_type,
                video_time_s,
                json.dumps(payload or {}, ensure_ascii=False),
                utc_now_iso(),
            ),
        )
    return lid
