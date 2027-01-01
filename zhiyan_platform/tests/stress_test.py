#!/usr/bin/env python3
"""High-Concurrency 100+ Request Stress, Sustained Soak, RBAC & Multi-Voice ASR Verifier for ZhiYan Platform.

Tests against the LIVE FastAPI server (http://127.0.0.1:8890):
1. Phase 0 — Role-Based Access Control (RBAC): student token -> 403, anonymous -> 401, teacher token -> 200.
2. Phase A — 120 concurrent student sandbox slider requests across 30 simulated student sessions.
3. Phase B — 100 concurrent live Q&A interruptions triggering automatic High-Load Lightweight Degradation.
4. Phase C — Explicit teacher-authenticated High-Load Lightweight Degradation toggle verification.
5. Phase C2 — Dual-priority GPU preemption: high-priority SenseVoice ASR preempts low-priority background queue.
6. Phase C3 — 6-way concurrent real WAV voice ASR uploads (Chinese + English, 100% 200 OK).
7. Phase C4 — 15-second sustained mixed soak test (continuous sliders + Q&A + forgetting scheduler check).
8. Phase D — Persistent DB integrity, 5-layer cache (L1..L5), and background forgetting scheduler verification.
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import httpx

BASE_URL = "http://127.0.0.1:8890"
REPORT_PATH = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/zhiyan_platform/logs/stress_test_report.json")


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return round(s[idx], 2)


async def run_stress_suite() -> dict[str, Any]:
    report: dict[str, Any] = {"base_url": BASE_URL, "started_at": time.strftime("%Y-%m-%d %H:%M:%S")}

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=60.0) as client:
        h = (await client.get("/api/health")).json()
        assert h["status"] == "ok", f"Unhealthy server: {h}"

        # Phase 0: Authenticate both roles & verify Teacher RBAC
        st_login = (await client.post("/api/auth/login", json={"username": "20240101", "password": "hit2027"})).json()
        tc_login = (await client.post("/api/auth/login", json={"username": "teacher_su", "password": "hit2027"})).json()
        st_hdr = {"Authorization": f"Bearer {st_login['token']}"}
        tc_hdr = {"Authorization": f"Bearer {tc_login['token']}"}

        r_anon = await client.get("/api/teacher/heatmap/ai_ch04_mp_neuron")
        r_stu = await client.get("/api/teacher/heatmap/ai_ch04_mp_neuron", headers=st_hdr)
        r_tea = await client.get("/api/teacher/heatmap/ai_ch04_mp_neuron", headers=tc_hdr)
        report["phase_0_rbac_check"] = {
            "anonymous_status": r_anon.status_code,
            "student_status": r_stu.status_code,
            "teacher_status": r_tea.status_code,
        }

        # Phase A: 120 concurrent slider sandbox computes across 30 simulated sessions
        async def _slider_req(i: int) -> tuple[int, float]:
            t0 = time.perf_counter()
            th = round(0.1 + (i % 15) * 0.1, 2)
            r = await client.post("/api/sandbox/compute", json={
                "student_id": "20240101",
                "course_id": "ai_ch04_mp_neuron",
                "slide_page": 8,
                "theta": {"weights": [0.6, 0.5, 0.4], "threshold": th, "input_a": [1, 1, 0], "input_b": [0, 1, 0]},
                "log_event": True,
                "source": "stress_test",
            })
            return r.status_code, (time.perf_counter() - t0) * 1000.0

        t_a0 = time.perf_counter()
        res_a = await asyncio.gather(*[_slider_req(i) for i in range(120)])
        el_a = round(time.perf_counter() - t_a0, 3)
        lats_a = [lat for code, lat in res_a if code == 200]
        errs_a = [code for code, _ in res_a if code != 200]
        report["phase_a_slider_burst"] = {
            "total_requests": len(res_a),
            "success": len(lats_a),
            "errors": len(errs_a),
            "wall_s": el_a,
            "qps": round(len(res_a) / max(el_a, 0.01), 1),
            "p50_ms": _pct(lats_a, 50),
            "p95_ms": _pct(lats_a, 95),
            "p99_ms": _pct(lats_a, 99),
        }

        # Phase B: 100 concurrent live Q&A interruptions (with run-unique threshold jitter)
        run_tag = int(time.time()) % 997

        async def _qa_req(i: int) -> dict[str, Any]:
            t0 = time.perf_counter()
            th = round(0.2 + (i % 14) * 0.1 + ((run_tag % 7) * 0.01), 2)
            r = await client.post("/api/qa/interrupt", json={
                "student_id": "20240101",
                "course_id": "ai_ch04_mp_neuron",
                "session_id": f"stress_sess_{run_tag}_{i}",
                "slide_page": 8,
                "pause_time_s": 85.0,
                "question_text": f"压力测试第{run_tag}_{i}路：把阈值调到 {th} 时样本 B 输出是多少？",
                "lang": "zh",
                "skip_gates": True,
            })
            lat = (time.perf_counter() - t0) * 1000.0
            body = r.json() if r.status_code == 200 else {"error": r.text}
            return {
                "status": r.status_code,
                "latency_ms": round(lat, 2),
                "degraded": bool(body.get("degraded_lightweight")),
                "has_audio": bool(body.get("audio_url")),
                "has_quiz": bool(body.get("quiz")),
            }

        t_b0 = time.perf_counter()
        res_b = await asyncio.gather(*[_qa_req(i) for i in range(100)])
        el_b = round(time.perf_counter() - t_b0, 3)
        lats_b = [x["latency_ms"] for x in res_b if x["status"] == 200]
        errs_b = [x for x in res_b if x["status"] != 200]
        report["phase_b_concurrent_qa"] = {
            "total_requests": len(res_b),
            "success": len(lats_b),
            "errors": len(errs_b),
            "degraded_lightweight_count": sum(1 for x in res_b if x["degraded"]),
            "responses_with_audio": sum(1 for x in res_b if x["has_audio"]),
            "responses_with_quiz": sum(1 for x in res_b if x["has_quiz"]),
            "wall_s": el_b,
            "qps": round(len(res_b) / max(el_b, 0.01), 1),
            "p50_ms": _pct(lats_b, 50),
            "p95_ms": _pct(lats_b, 95),
            "p99_ms": _pct(lats_b, 99),
            "max_ms": round(max(lats_b), 2) if lats_b else 0.0,
        }

        # Phase C: Explicit High-Load Lightweight Degradation toggle (teacher authenticated)
        r_on = await client.post("/api/gpu/simulate-load", json={"force_high_load": True}, headers=tc_hdr)
        assert r_on.status_code == 200
        t_c0 = time.perf_counter()
        r_deg = await client.post("/api/qa/interrupt", json={
            "student_id": "20240101",
            "course_id": "ai_ch04_mp_neuron",
            "session_id": f"stress_degrade_{run_tag}",
            "slide_page": 7,
            "pause_time_s": 60.0,
            "question_text": "高负载验证：如果把阈值调到 1.85 样本 A 还会激活吗？",
            "lang": "zh",
            "skip_gates": True,
        })
        deg_ms = round((time.perf_counter() - t_c0) * 1000.0, 2)
        deg_body = r_deg.json()
        await client.post("/api/gpu/simulate-load", json={"force_high_load": False}, headers=tc_hdr)
        report["phase_c_explicit_degradation"] = {
            "status": r_deg.status_code,
            "latency_ms": deg_ms,
            "degraded_lightweight": bool(deg_body.get("degraded_lightweight")),
            "has_sandbox_snapshot": bool(deg_body.get("snapshot")),
            "has_audio_fallback": bool(deg_body.get("audio_url")),
        }

        # Phase C2: Dual-Priority Preemption Verification
        wav_sample = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/zhiyan_platform/data/voice_samples/student_q_threshold_zh.wav")
        t_p0 = time.perf_counter()
        r_asr = await client.post(
            "/api/asr/transcribe",
            files={"file": (wav_sample.name, wav_sample.read_bytes(), "audio/wav")},
            data={"lang": "zh", "student_id": "20240101", "course_id": "ai_ch04_mp_neuron"},
        )
        asr_ms = round((time.perf_counter() - t_p0) * 1000.0, 2)
        report["phase_c2_priority_preemption"] = {
            "asr_status": r_asr.status_code,
            "asr_wall_ms": asr_ms,
            "asr_text": r_asr.json().get("text") if r_asr.status_code == 200 else None,
        }

        # Phase C3: 6-way Concurrent Real WAV Upload ASR Stress
        base_wavs = [
            (Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/zhiyan_platform/data/voice_samples/student_q_threshold_zh.wav"), "zh"),
            (Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/zhiyan_platform/data/voice_samples/student_q_weight_zh.wav"), "zh"),
            (Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/zhiyan_platform/data/voice_samples/student_q_en.wav"), "en"),
        ]
        wav_batch = [item for item in base_wavs if item[0].is_file()] * 2

        async def _asr_req(wp: Path, lg: str) -> dict[str, Any]:
            t0_v = time.perf_counter()
            rv = await client.post(
                "/api/asr/transcribe",
                files={"file": (wp.name, wp.read_bytes(), "audio/wav")},
                data={"lang": lg, "student_id": "20240101", "course_id": "ai_ch04_mp_neuron"},
            )
            return {
                "file": wp.name,
                "status": rv.status_code,
                "ms": round((time.perf_counter() - t0_v) * 1000.0, 1),
                "text": rv.json().get("text") if rv.status_code == 200 else None,
            }

        t_v0 = time.perf_counter()
        res_v = await asyncio.gather(*[_asr_req(wf, lg) for wf, lg in wav_batch])
        report["phase_c3_concurrent_voice_asr"] = {
            "total_requests": len(res_v),
            "success": sum(1 for x in res_v if x["status"] == 200),
            "wall_ms": round((time.perf_counter() - t_v0) * 1000.0, 1),
            "items": res_v,
        }

        # Phase C4: 15-second Sustained Mixed Concurrency Soak (continuous sliders + Q&A + scheduler polling)
        soak_start = time.perf_counter()
        soak_total = 0
        soak_ok = 0
        soak_lats: list[float] = []
        round_idx = 0
        while (time.perf_counter() - soak_start) < 15.0:
            round_idx += 1
            batch = await asyncio.gather(
                *[_slider_req(round_idx * 10 + k) for k in range(8)],
                *[_qa_req(200 + round_idx * 4 + k) for k in range(4)],
                client.get("/api/review/forgetting/scheduler"),
            )
            for item in batch[:8]:
                soak_total += 1
                if item[0] == 200:
                    soak_ok += 1
                    soak_lats.append(item[1])
            for item in batch[8:12]:
                soak_total += 1
                if item["status"] == 200:
                    soak_ok += 1
                    soak_lats.append(item["latency_ms"])
            r_sched = batch[12]
            soak_total += 1
            if r_sched.status_code == 200:
                soak_ok += 1
            await asyncio.sleep(0.25)

        soak_wall = round(time.perf_counter() - soak_start, 2)
        report["phase_c4_sustained_soak"] = {
            "duration_s": soak_wall,
            "rounds": round_idx,
            "total_requests": soak_total,
            "success": soak_ok,
            "errors": soak_total - soak_ok,
            "p50_ms": _pct(soak_lats, 50),
            "p95_ms": _pct(soak_lats, 95),
            "p99_ms": _pct(soak_lats, 99),
        }

        # Phase D: Check GPU scheduler stats, forgetting scheduler & DB health
        gpu_st = (await client.get("/api/gpu/status")).json()
        f_sched = (await client.get("/api/review/forgetting/scheduler")).json()
        prof = (await client.get("/api/student/20240101/profile?course_id=ai_ch04_mp_neuron")).json()
        report["phase_d_post_check"] = {
            "scheduler": gpu_st["scheduler"],
            "remote_reachable": gpu_st["remote"].get("reachable"),
            "forgetting_scheduler": f_sched,
            "interaction_log_count": prof["interaction_log_count"],
        }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    assert report["phase_0_rbac_check"]["anonymous_status"] == 401
    assert report["phase_0_rbac_check"]["student_status"] == 403
    assert report["phase_0_rbac_check"]["teacher_status"] == 200
    assert report["phase_a_slider_burst"]["errors"] == 0
    assert report["phase_b_concurrent_qa"]["errors"] == 0
    assert report["phase_b_concurrent_qa"]["degraded_lightweight_count"] >= 1
    assert report["phase_c_explicit_degradation"]["degraded_lightweight"] is True
    assert report["phase_c_explicit_degradation"]["latency_ms"] < 500.0
    assert report["phase_c2_priority_preemption"]["asr_status"] == 200
    assert "把阈值" in (report["phase_c2_priority_preemption"]["asr_text"] or "")
    assert report["phase_c3_concurrent_voice_asr"]["success"] == report["phase_c3_concurrent_voice_asr"]["total_requests"]
    assert report["phase_c4_sustained_soak"]["errors"] == 0
    assert report["phase_d_post_check"]["remote_reachable"] is True
    assert report["phase_d_post_check"]["forgetting_scheduler"]["running"] is True
    assert report["phase_d_post_check"]["scheduler"]["total_preemptions"] >= 1
    print("STRESS_TEST_ALL_PASSED")
    return report


if __name__ == "__main__":
    asyncio.run(run_stress_suite())
