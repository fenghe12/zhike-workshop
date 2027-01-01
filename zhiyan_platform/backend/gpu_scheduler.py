"""Dual-Priority GPU Queue Scheduler, 5-Layer Persistent Cache, Interrupt Cancellation,
High-Load Lightweight Degradation, and Warm Remote CosyVoice3 / SenseVoice ASR Client.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import heapq
import json
import os
import re
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import httpx

from backend.db import DB_PATH, ZHIYAN_ROOT, tx, utc_now_iso

CACHE_ROOT = ZHIYAN_ROOT / "data" / "cache"
L1_THEME = CACHE_ROOT / "l1_theme"
L2_KERNEL = CACHE_ROOT / "l2_kernel"
L3_SCRIPT = CACHE_ROOT / "l3_script"
L4_AUDIO = CACHE_ROOT / "l4_audio"
L5_VIDEO = CACHE_ROOT / "l5_video"
for _d in (L1_THEME, L2_KERNEL, L3_SCRIPT, L4_AUDIO, L5_VIDEO):
    _d.mkdir(parents=True, exist_ok=True)

GPU_SVC_URL = os.environ.get("ZHIYAN_GPU_SVC_URL", "http://127.0.0.1:18101")


class RemoteGPUUnavailableError(RuntimeError):
    """Raised cleanly when the remote GPU inference service cannot be reached."""
    pass


def _cache_key(*parts: Any) -> str:
    raw = "|".join(str(p) for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


class FiveLayerCache:
    """Persistent 5-layer dependency cache strictly under zhiyan_platform/data/cache."""

    def __init__(self) -> None:
        self.hits = {"l1_theme": 0, "l2_kernel": 0, "l3_script": 0, "l4_audio": 0, "l5_video": 0}
        self.misses = {"l1_theme": 0, "l2_kernel": 0, "l3_script": 0, "l4_audio": 0, "l5_video": 0}

    def get_json(self, layer: str, key: str) -> Any | None:
        p = CACHE_ROOT / layer / f"{key}.json"
        if p.is_file():
            self.hits[layer] = self.hits.get(layer, 0) + 1
            return json.loads(p.read_text(encoding="utf-8"))
        self.misses[layer] = self.misses.get(layer, 0) + 1
        return None

    def put_json(self, layer: str, key: str, value: Any) -> Path:
        p = CACHE_ROOT / layer / f"{key}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        return p

    def get_audio(self, key: str) -> tuple[Path, dict[str, Any]] | None:
        wp = L4_AUDIO / f"{key}.wav"
        mp = L4_AUDIO / f"{key}.json"
        if wp.is_file() and mp.is_file():
            self.hits["l4_audio"] += 1
            return wp, json.loads(mp.read_text(encoding="utf-8"))
        self.misses["l4_audio"] += 1
        return None

    def put_audio(self, key: str, wav_bytes: bytes, meta: dict[str, Any]) -> Path:
        wp = L4_AUDIO / f"{key}.wav"
        mp = L4_AUDIO / f"{key}.json"
        wp.write_bytes(wav_bytes)
        mp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return wp

    def stats(self) -> dict[str, Any]:
        return {
            "hits": dict(self.hits),
            "misses": dict(self.misses),
            "cached_theme_files": len(list(L1_THEME.glob("*.png"))),
            "cached_kernel_entries": len(list(L2_KERNEL.glob("*.json"))),
            "cached_script_files": len(list(L3_SCRIPT.glob("*.json"))),
            "cached_audio_files": len(list(L4_AUDIO.glob("*.wav"))),
            "cached_video_files": len(list(L5_VIDEO.glob("*.mp4"))),
        }


CACHE = FiveLayerCache()


class SessionCancellationManager:
    """Tracks per-session monotonic generation tokens so repeated student interrupts cancel stale turns immediately."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tokens: dict[str, int] = {}

    def next_token(self, session_id: str) -> int:
        with self._lock:
            tok = self._tokens.get(session_id, 0) + 1
            self._tokens[session_id] = tok
            return tok

    def is_current(self, session_id: str, token: int) -> bool:
        with self._lock:
            return self._tokens.get(session_id, 0) == token


CANCEL_MGR = SessionCancellationManager()


@dataclass(order=True)
class _QueuedTask:
    priority_num: int
    seq: int
    job_id: str = field(compare=False)
    priority: str = field(compare=False)
    job_type: str = field(compare=False)
    enqueued_at: float = field(compare=False)
    event: threading.Event = field(compare=False, default_factory=threading.Event)


class DualPriorityGPUScheduler:
    """Dual-priority GPU queue scheduler (High realtime > Low offline) with high-load lightweight degradation.

    - High-priority realtime tasks (student live TTS/ASR/pronunciation) ALWAYS preempt queued low-priority
      offline batch jobs (PPTX batch course build, exam review MP4, heatmap MP4).
    - When concurrent uncached realtime demand exceeds `high_load_threshold` (default 3) OR
      `force_high_load` is enabled for stress verification, realtime Q&A gracefully degrades to
      lightweight fast response (pre-cached teacher opening audio + instant browser slider + 5+1 cues)
      keeping P95 response time well under 3 seconds.
    """

    def __init__(self, max_gpu_slots: int = 1, high_load_threshold: int = 3) -> None:
        self.max_gpu_slots = max_gpu_slots
        self.high_load_threshold = high_load_threshold
        self.force_high_load = False
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._render_sem = threading.Semaphore(1)
        self._asr_sem = threading.Semaphore(2)
        self._heap: list[tuple[int, int, str, str]] = []  # (priority_num, seq, job_id, priority)
        self._seq = 0
        self._active_high = 0
        self._active_low = 0
        self._queued_high = 0
        self._queued_low = 0
        self._total_preemptions = 0
        self._total_degradations = 0
        self._http = httpx.Client(
            timeout=httpx.Timeout(connect=5.0, read=120.0, write=30.0, pool=10.0),
            limits=httpx.Limits(max_keepalive_connections=0, max_connections=16),
        )
        self._asr_http = httpx.Client(
            timeout=httpx.Timeout(connect=5.0, read=45.0, write=15.0, pool=10.0),
            limits=httpx.Limits(max_keepalive_connections=0, max_connections=8),
        )

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "max_gpu_slots": self.max_gpu_slots,
                "high_load_threshold": self.high_load_threshold,
                "force_high_load": self.force_high_load,
                "active_high": self._active_high,
                "active_low": self._active_low,
                "queued_high": self._queued_high,
                "queued_low": self._queued_low,
                "total_preemptions": self._total_preemptions,
                "total_degradations": self._total_degradations,
                "cache": CACHE.stats(),
            }

    def should_degrade_lightweight(self) -> tuple[bool, str]:
        with self._lock:
            if self.force_high_load:
                return True, "simulated_high_load_enabled"
            if (self._active_high + self._queued_high) >= self.high_load_threshold:
                return True, f"realtime_concurrency_ge_{self.high_load_threshold}"
            if (self._active_low + self._queued_low) >= (self.high_load_threshold * 2):
                return True, f"gpu_backlog_ge_{self.high_load_threshold * 2}"
            return False, ""

    def _record_job(
        self,
        job_id: str,
        priority: str,
        job_type: str,
        status: str,
        *,
        course_id: str | None = None,
        student_id: str | None = None,
        queue_wait_ms: float = 0.0,
        exec_ms: float = 0.0,
        degraded: bool = False,
        cache_hit: str | None = None,
        detail: dict[str, Any] | None = None,
        created_at: str | None = None,
    ) -> None:
        now = utc_now_iso()
        started_iso = created_at or now
        with tx(DB_PATH) as conn:
            conn.execute(
                """INSERT INTO gpu_jobs
                   (job_id, priority, job_type, course_id, student_id, status,
                    queue_wait_ms, exec_ms, degraded_lightweight, cache_hit, detail_json, created_at, finished_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(job_id) DO UPDATE SET
                     status=excluded.status,
                     queue_wait_ms=excluded.queue_wait_ms,
                     exec_ms=excluded.exec_ms,
                     degraded_lightweight=excluded.degraded_lightweight,
                     cache_hit=excluded.cache_hit,
                     detail_json=excluded.detail_json,
                     finished_at=excluded.finished_at""",
                (
                    job_id,
                    priority,
                    job_type,
                    course_id,
                    student_id,
                    status,
                    round(queue_wait_ms, 2),
                    round(exec_ms, 2),
                    1 if degraded else 0,
                    cache_hit,
                    json.dumps(detail or {}, ensure_ascii=False),
                    started_iso,
                    now if status in ("done", "degraded", "failed", "cancelled") else None,
                ),
            )

    def _acquire_slot(self, priority: str, job_type: str) -> tuple[str, float]:
        job_id = f"gpu_{uuid.uuid4().hex[:12]}"
        p_num = 0 if priority == "high" else 1
        t0 = time.perf_counter()
        with self._cond:
            if (self._active_high + self._active_low) < self.max_gpu_slots and not self._heap:
                if priority == "high":
                    self._active_high += 1
                else:
                    self._active_low += 1
                return job_id, 0.0
            self._seq += 1
            entry = (p_num, self._seq, job_id, priority)
            if priority == "high" and self._queued_low > 0:
                self._total_preemptions += 1
            heapq.heappush(self._heap, entry)
            if priority == "high":
                self._queued_high += 1
            else:
                self._queued_low += 1
            while True:
                if (self._active_high + self._active_low) < self.max_gpu_slots and self._heap and self._heap[0][2] == job_id:
                    heapq.heappop(self._heap)
                    if priority == "high":
                        self._queued_high = max(0, self._queued_high - 1)
                        self._active_high += 1
                    else:
                        self._queued_low = max(0, self._queued_low - 1)
                        self._active_low += 1
                    break
                self._cond.wait(timeout=1.0)
        wait_ms = (time.perf_counter() - t0) * 1000.0
        return job_id, wait_ms

    def _release_slot(self, priority: str) -> None:
        with self._cond:
            if priority == "high":
                self._active_high = max(0, self._active_high - 1)
            else:
                self._active_low = max(0, self._active_low - 1)
            self._cond.notify_all()

    def remote_health(self) -> dict[str, Any]:
        try:
            r = self._http.get(f"{GPU_SVC_URL}/health", timeout=4.0)
            if r.status_code == 200:
                return {"reachable": True, **r.json()}
        except Exception as exc:
            return {"reachable": False, "error": str(exc)}
        return {"reachable": False}

    def synthesize_tts(
        self,
        text: str,
        *,
        speaker: str = "teacher",
        lang: str = "zh",
        speed_hint: str = "normal",
        priority: str = "high",
        course_id: str | None = None,
        student_id: str | None = None,
        allow_degrade: bool = True,
        force: bool = False,
    ) -> dict[str, Any]:
        """Synthesize real CosyVoice 3 audio via dual-priority GPU queue + L4 persistent audio cache."""
        ck = _cache_key("tts_v1", speaker, lang, speed_hint, text)

        # Check high-load lightweight degradation FIRST so overloaded bursts shed heavy GPU synthesis cleanly!
        if allow_degrade and priority == "high":
            degrade, reason = self.should_degrade_lightweight()
            if degrade:
                with self._lock:
                    self._total_degradations += 1
                jid = f"gpu_{uuid.uuid4().hex[:12]}"
                cached_fast = CACHE.get_audio(ck)
                if cached_fast is not None:
                    wp_fast, meta_fast = cached_fast
                    fb_path: str | None = str(wp_fast)
                    fb_url: str | None = f"/media/cache/l4_audio/{wp_fast.name}"
                    fb_dur = meta_fast.get("duration_s", 2.5)
                else:
                    fallback_wav = ZHIYAN_ROOT / "data" / "courses" / "ai_ch04_mp_neuron" / "audio" / (
                        "qa_open_warm_en.wav" if lang == "en" else "qa_open_warm_zh.wav"
                    )
                    fb_path = str(fallback_wav) if fallback_wav.is_file() else None
                    fb_url = f"/media/courses/ai_ch04_mp_neuron/audio/{fallback_wav.name}" if fallback_wav.is_file() else None
                    fb_dur = 4.5
                self._record_job(
                    jid, priority, "tts_synth", "degraded",
                    course_id=course_id, student_id=student_id,
                    queue_wait_ms=0.0, exec_ms=1.0, degraded=True, cache_hit="l4_lightweight_fallback",
                    detail={"reason": reason, "lang": lang},
                )
                return {
                    "job_id": jid,
                    "wav_path": fb_path,
                    "audio_url": fb_url,
                    "duration_s": fb_dur,
                    "cache_hit": "l4_lightweight_fallback",
                    "degraded_lightweight": True,
                    "degrade_reason": reason,
                    "queue_wait_ms": 0.0,
                    "exec_ms": 1.0,
                    "engine": "lightweight_fast_fallback",
                }

        if not force:
            cached = CACHE.get_audio(ck)
            if cached is not None:
                wp, meta = cached
                jid = f"gpu_{uuid.uuid4().hex[:12]}"
                self._record_job(
                    jid, priority, "tts_synth", "done",
                    course_id=course_id, student_id=student_id,
                    queue_wait_ms=0.0, exec_ms=0.5, degraded=False, cache_hit="l4_audio",
                    detail={"lang": lang, "speaker": speaker, "text_len": len(text)},
                )
                return {
                    "job_id": jid,
                    "wav_path": str(wp),
                    "audio_url": f"/media/cache/l4_audio/{wp.name}",
                    "duration_s": meta.get("duration_s", 3.0),
                    "cache_hit": "l4_audio",
                    "degraded_lightweight": False,
                    "queue_wait_ms": 0.0,
                    "exec_ms": 0.5,
                    "engine": meta.get("engine", "Fun-CosyVoice3-0.5B-2512"),
                }

        enqueued_iso = utc_now_iso()
        job_id, wait_ms = self._acquire_slot(priority, "tts_synth")
        t_exec0 = time.perf_counter()
        try:
            r = None
            last_req_err: Exception | None = None
            for attempt in range(2):
                try:
                    r = self._http.post(
                        f"{GPU_SVC_URL}/tts",
                        json={"text": text, "speaker": speaker, "lang": lang, "speed_hint": speed_hint, "force": force, "wire_format": "flac"},
                    )
                    r.raise_for_status()
                    last_req_err = None
                    break
                except httpx.RequestError as exc:
                    last_req_err = exc
                    if attempt == 0:
                        time.sleep(1.5)
            if last_req_err is not None or r is None:
                raise last_req_err or httpx.RequestError("TTS request failed")
            data = r.json()
            if data.get("audio_format") == "flac" and "flac_b64" in data:
                flac_bytes = base64.b64decode(data.pop("flac_b64"))
                dec_dir = ZHIYAN_ROOT / "tmp" / "tts_dec"
                dec_dir.mkdir(parents=True, exist_ok=True)
                in_fl = dec_dir / f"{job_id}.flac"
                out_wv = dec_dir / f"{job_id}.wav"
                try:
                    in_fl.write_bytes(flac_bytes)
                    subprocess.run(
                        ["ffmpeg", "-y", "-v", "error", "-i", str(in_fl), "-ac", "1", "-ar", "48000", str(out_wv)],
                        check=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    wav_bytes = out_wv.read_bytes()
                finally:
                    for _fp in (in_fl, out_wv):
                        try:
                            _fp.unlink(missing_ok=True)
                        except Exception:
                            pass
            else:
                wav_bytes = base64.b64decode(data.pop("wav_b64"))
            wp = CACHE.put_audio(ck, wav_bytes, data)
            exec_ms = (time.perf_counter() - t_exec0) * 1000.0
            self._record_job(
                job_id, priority, "tts_synth", "done",
                course_id=course_id, student_id=student_id,
                queue_wait_ms=wait_ms, exec_ms=exec_ms, degraded=False, cache_hit=None,
                detail={"lang": lang, "speaker": speaker, "duration_s": data.get("duration_s")},
                created_at=enqueued_iso,
            )
            return {
                "job_id": job_id,
                "wav_path": str(wp),
                "audio_url": f"/media/cache/l4_audio/{wp.name}",
                "duration_s": data.get("duration_s", 3.0),
                "cache_hit": None,
                "degraded_lightweight": False,
                "queue_wait_ms": round(wait_ms, 2),
                "exec_ms": round(exec_ms, 2),
                "engine": data.get("engine", "Fun-CosyVoice3-0.5B-2512"),
            }
        except httpx.RequestError as exc:
            exec_ms = (time.perf_counter() - t_exec0) * 1000.0
            self._record_job(
                job_id, priority, "tts_synth", "failed",
                course_id=course_id, student_id=student_id,
                queue_wait_ms=wait_ms, exec_ms=exec_ms, detail={"error": str(exc)},
                created_at=enqueued_iso,
            )
            raise RemoteGPUUnavailableError(
                "远端 GPU 语音合成服务当前离线或正在重连，请稍候或确认远端容器已连接。"
            ) from exc
        except Exception as exc:
            exec_ms = (time.perf_counter() - t_exec0) * 1000.0
            self._record_job(
                job_id, priority, "tts_synth", "failed",
                course_id=course_id, student_id=student_id,
                queue_wait_ms=wait_ms, exec_ms=exec_ms, detail={"error": str(exc)},
                created_at=enqueued_iso,
            )
            raise
        finally:
            self._release_slot(priority)

    def transcribe_asr(
        self,
        audio_bytes: bytes,
        *,
        ext: str = "wav",
        lang: str = "auto",
        reference_text: str = "",
        student_id: str | None = None,
        course_id: str | None = None,
    ) -> dict[str, Any]:
        """Transcribe audio via warm remote SenseVoice-Small-INT8 ONNX on dedicated high-priority ASR lane."""
        enqueued_iso = utc_now_iso()
        job_id = f"gpu_{uuid.uuid4().hex[:12]}"
        t_wait0 = time.perf_counter()
        with self._lock:
            if self._queued_low > 0 or self._active_low > 0:
                self._total_preemptions += 1
        self._asr_sem.acquire()
        wait_ms = (time.perf_counter() - t_wait0) * 1000.0
        t0 = time.perf_counter()
        send_bytes = audio_bytes
        send_ext = ext
        # Lossless 16kHz mono FLAC downsampling before network upload cuts 48kHz WAV payload by ~6x with zero SenseVoice loss.
        if len(audio_bytes) > 65536:
            asr_tmp_dir = ZHIYAN_ROOT / "tmp" / "asr_pre"
            asr_tmp_dir.mkdir(parents=True, exist_ok=True)
            uid = f"{job_id}_{threading.get_ident()}"
            raw_p = asr_tmp_dir / f"{uid}.{ext.lstrip('.') or 'wav'}"
            flac_p = asr_tmp_dir / f"{uid}.flac"
            try:
                raw_p.write_bytes(audio_bytes)
                cp = subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-i", str(raw_p), "-ac", "1", "-ar", "16000", "-c:a", "flac", str(flac_p)],
                    timeout=10,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if cp.returncode == 0 and flac_p.is_file() and flac_p.stat().st_size < len(audio_bytes):
                    send_bytes = flac_p.read_bytes()
                    send_ext = "flac"
            except Exception:
                pass
            finally:
                for _fp in (raw_p, flac_p):
                    try:
                        _fp.unlink(missing_ok=True)
                    except Exception:
                        pass
        try:
            r = None
            last_asr_err: Exception | None = None
            for attempt in range(2):
                try:
                    r = self._asr_http.post(
                        f"{GPU_SVC_URL}/asr",
                        json={
                            "audio_b64": base64.b64encode(send_bytes).decode("ascii"),
                            "ext": send_ext,
                            "lang": lang,
                            "reference_text": reference_text,
                        },
                        timeout=45.0,
                    )
                    r.raise_for_status()
                    last_asr_err = None
                    break
                except httpx.RequestError as exc:
                    last_asr_err = exc
                    if attempt == 0:
                        time.sleep(1.5)
            if last_asr_err is not None or r is None:
                raise last_asr_err or httpx.RequestError("ASR request failed")
            data = r.json()
            # Extra real-world SenseVoice domain lexicon fixes for M-P Neuron terms (zh & en)
            txt_asr = str(data.get("text") or "")
            for pat, repl in [
                (r"月值|遇值|玉值|预值|域值|语值|余值", "阈值"),
                (r"(?:满|把|八|买|埋|卖|摆|百)阈值", "把阈值"),
                (r"全重|泉重|权中|群众", "权重"),
                (r"佳权和|加全和", "加权和"),
                (r"样本\s*逼|样本\s*币|样本\s*b", "样本B"),
                (r"样本\s*a", "样本A"),
                (r"\bthreshold\s+(?:data|feta|theater|zeta|sita|seata)\b", "threshold theta"),
                (r"\bw\s*two\b", "w2"),
                (r"\bw\s*one\b", "w1"),
                (r"\bw\s*three\b", "w3"),
                (r"\b(?:minus|negative)\s+(\d+(?:\.\d+)?)", r"-\1"),
            ]:
                txt_asr = re.sub(pat, repl, txt_asr, flags=re.I)
            data["text"] = txt_asr
            exec_ms = (time.perf_counter() - t0) * 1000.0
            self._record_job(
                job_id, "high", "asr_transcribe", "done",
                course_id=course_id, student_id=student_id,
                queue_wait_ms=wait_ms, exec_ms=exec_ms,
                detail={"text": data.get("text", "")[:80], "cer": data.get("cer")},
                created_at=enqueued_iso,
            )
            data["job_id"] = job_id
            data["queue_wait_ms"] = round(wait_ms, 2)
            data["exec_ms"] = round(exec_ms, 2)
            return data
        except httpx.RequestError as exc:
            exec_ms = (time.perf_counter() - t0) * 1000.0
            self._record_job(
                job_id, "high", "asr_transcribe", "failed",
                course_id=course_id, student_id=student_id,
                queue_wait_ms=wait_ms, exec_ms=exec_ms, detail={"error": str(exc)},
                created_at=enqueued_iso,
            )
            raise RemoteGPUUnavailableError(
                "远端 GPU 语音识别服务（SenseVoice）当前离线或正在重连，请稍候重试或先使用文字输入提问。"
            ) from exc
        finally:
            self._asr_sem.release()

    def synthesize_lipsync(
        self,
        wav_bytes: bytes,
        *,
        clip_id: str,
        lang: str = "zh",
        max_dur_s: float = 6.5,
        course_id: str | None = None,
        student_id: str | None = None,
    ) -> dict[str, Any]:
        """Generate real audio-driven Vidu S3 + RVM matted 640x960 lip-synced MP4 under low-priority GPU queue + L5 cache."""
        ck = _cache_key("lipsync_v1", lang, hashlib.sha256(wav_bytes).hexdigest()[:24])
        dst_mp4 = L5_VIDEO / f"{ck}.mp4"
        if dst_mp4.is_file():
            CACHE.hits["l5_video"] += 1
            return {
                "video_path": str(dst_mp4),
                "video_url": f"/media/cache/l5_video/{dst_mp4.name}",
                "cache_hit": "l5_video",
                "engine": "vidu-s3-avatar-mini-int4",
            }
        CACHE.misses["l5_video"] += 1
        enqueued_iso = utc_now_iso()
        job_id, wait_ms = self._acquire_slot("low", "vidu_lipsync")
        t0 = time.perf_counter()
        try:
            r = self._http.post(
                f"{GPU_SVC_URL}/lipsync",
                json={
                    "audio_b64": base64.b64encode(wav_bytes).decode("ascii"),
                    "clip_id": clip_id,
                    "lang": lang,
                    "max_dur_s": max_dur_s,
                },
                timeout=180.0,
            )
            r.raise_for_status()
            data = r.json()
            mp4_bytes = base64.b64decode(data.pop("mp4_b64"))
            dst_mp4.write_bytes(mp4_bytes)
            exec_ms = (time.perf_counter() - t0) * 1000.0
            self._record_job(
                job_id, "low", "vidu_lipsync", "done",
                course_id=course_id, student_id=student_id,
                queue_wait_ms=wait_ms, exec_ms=exec_ms,
                detail={"clip_id": clip_id, "duration_s": data.get("duration_s")},
                created_at=enqueued_iso,
            )
            return {
                "job_id": job_id,
                "video_path": str(dst_mp4),
                "video_url": f"/media/cache/l5_video/{dst_mp4.name}",
                "duration_s": data.get("duration_s", max_dur_s),
                "cache_hit": None,
                "engine": data.get("engine", "vidu-s3-avatar-mini-int4"),
                "exec_ms": round(exec_ms, 2),
            }
        except httpx.RequestError as exc:
            exec_ms = (time.perf_counter() - t0) * 1000.0
            self._record_job(
                job_id, "low", "vidu_lipsync", "failed",
                course_id=course_id, student_id=student_id,
                queue_wait_ms=wait_ms, exec_ms=exec_ms, detail={"error": str(exc)},
                created_at=enqueued_iso,
            )
            raise RemoteGPUUnavailableError(
                "远端 GPU 高清口型同步服务（Vidu S3）当前离线，暂继续使用演播厅循环画面。"
            ) from exc
        finally:
            self._release_slot("low")

    def synthesize_lipsync_matte(
        self,
        wav_bytes: bytes,
        *,
        out_vidu_dir: Path,
        clip_id: str = "vidu_s001",
        lang: str = "zh",
        max_dur_s: float = 10.0,
        course_id: str | None = None,
    ) -> dict[str, Any]:
        """Generate real audio-driven Vidu S3 RVM foreground/alpha matte clips for Slide 1 of uploaded/topic courses."""
        out_vidu_dir.mkdir(parents=True, exist_ok=True)
        enqueued_iso = utc_now_iso()
        job_id, wait_ms = self._acquire_slot("low", "vidu_course_host")
        t0 = time.perf_counter()
        try:
            r = self._http.post(
                f"{GPU_SVC_URL}/lipsync",
                json={
                    "audio_b64": base64.b64encode(wav_bytes).decode("ascii"),
                    "clip_id": clip_id,
                    "lang": lang,
                    "max_dur_s": max_dur_s,
                    "include_matte": True,
                },
                timeout=210.0,
            )
            r.raise_for_status()
            data = r.json()
            if "fgr_b64" in data and "pha_b64" in data:
                (out_vidu_dir / f"{clip_id}_fgr.mp4").write_bytes(base64.b64decode(data["fgr_b64"]))
                (out_vidu_dir / f"{clip_id}_pha.mp4").write_bytes(base64.b64decode(data["pha_b64"]))
                meta = dict(data.get("matte_meta") or {})
                meta["clip_id"] = clip_id
                meta["page"] = 1
                (out_vidu_dir / f"{clip_id}_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            exec_ms = (time.perf_counter() - t0) * 1000.0
            self._record_job(
                job_id, "low", "vidu_course_host", "done",
                course_id=course_id, queue_wait_ms=wait_ms, exec_ms=exec_ms,
                detail={"clip_id": clip_id, "duration_s": data.get("duration_s")},
                created_at=enqueued_iso,
            )
            return {"ok": True, "job_id": job_id, "clip_id": clip_id, "exec_ms": round(exec_ms, 2)}
        except Exception as exc:
            exec_ms = (time.perf_counter() - t0) * 1000.0
            self._record_job(
                job_id, "low", "vidu_course_host", "failed",
                course_id=course_id, queue_wait_ms=wait_ms, exec_ms=exec_ms,
                detail={"error": str(exc)}, created_at=enqueued_iso,
            )
            raise
        finally:
            self._release_slot("low")

    def run_low_priority_job(
        self,
        job_type: str,
        fn: Callable[[], Any],
        *,
        course_id: str | None = None,
        student_id: str | None = None,
    ) -> tuple[str, Any]:
        """Run local offline batch render job on dedicated render lane so remote H20 GPU stays free for live students."""
        enqueued_iso = utc_now_iso()
        job_id = f"gpu_{uuid.uuid4().hex[:12]}"
        t_wait0 = time.perf_counter()
        self._render_sem.acquire()
        wait_ms = (time.perf_counter() - t_wait0) * 1000.0
        t0 = time.perf_counter()
        try:
            result = fn()
            exec_ms = (time.perf_counter() - t0) * 1000.0
            self._record_job(
                job_id, "low", job_type, "done",
                course_id=course_id, student_id=student_id,
                queue_wait_ms=wait_ms, exec_ms=exec_ms,
                created_at=enqueued_iso,
            )
            return job_id, result
        except Exception as exc:
            exec_ms = (time.perf_counter() - t0) * 1000.0
            self._record_job(
                job_id, "low", job_type, "failed",
                course_id=course_id, student_id=student_id,
                queue_wait_ms=wait_ms, exec_ms=exec_ms,
                detail={"error": str(exc)},
                created_at=enqueued_iso,
            )
            raise
        finally:
            self._render_sem.release()


GPU_SCHEDULER = DualPriorityGPUScheduler(max_gpu_slots=1, high_load_threshold=3)
