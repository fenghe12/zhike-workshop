"""CPU-executable tests for podium choreography, 3D-VAE 4k+1 scheduling,
classroom foreground/background decoupling, 1920x1080 stage_split dual-screen
previs rendering, and avatar-direction HTTP route persistence.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import pytest

from app.course_api import risk_repair_route
from app.lesson_manifest import FILE as MANIFEST_FILE, build as manifest_build, commit as manifest_commit, load as manifest_load, rollback as manifest_rollback
from app.podium_choreography import (
    ENGINES,
    MAX_ACC_CM_S2,
    MAX_SHIFT_CM,
    MAX_VEL_CM_S,
    build_vae_chunks,
    compile_choreography,
    solve_pointing_kinematics,
)
from app.podium_stage_compositor import decouple_podium_lecturer, render_stage_split_previs


def _resolve_m4_root() -> Optional[Path]:
    candidates = [
        os.environ.get("SMARTCOURSE_M4_RUNTIME"),
        "/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/v2-runtime/m4-avatar",
        "/root/fh2/smartcourse/v2-runtime/m4-avatar",
    ]
    for c in candidates:
        if c and Path(c).is_dir():
            return Path(c)
    return None


def _sample_manifest(duration: float = 60.0) -> dict:
    return {
        "schemaVersion": 2,
        "lessonId": "L01",
        "taskId": "podium-cpu-test",
        "revision": "rev0001",
        "previousRevision": None,
        "duration": duration,
        "subtitleTrackDuration": duration,
        "pages": [
            {"pageId": 1, "start": 0.0, "end": round(duration / 3.0, 4)},
            {"pageId": 2, "start": round(duration / 3.0, 4), "end": round(2.0 * duration / 3.0, 4)},
            {"pageId": 3, "start": round(2.0 * duration / 3.0, 4), "end": duration},
        ],
        "sentences": [
            {"sentence_id": "s0", "pageId": 1, "text": "大家好，我是李行。", "start": 0.3, "end": 5.9, "words": []},
            {"sentence_id": "s1", "pageId": 2, "text": "请看左侧课件公式。", "start": round(duration / 3.0 + 0.5, 4), "end": round(duration / 3.0 + 5.0, 4), "words": []},
            {"sentence_id": "s2", "pageId": 3, "text": "请使用PyAsk提问。", "start": round(2.0 * duration / 3.0 + 0.5, 4), "end": round(duration - 1.0, 4), "words": []},
        ],
        "subtitles": [
            {"sentence_id": "s0", "pageId": 1, "text": "大家好，我是李行。", "start": 0.3, "end": 5.9},
            {"sentence_id": "s1", "pageId": 2, "text": "请看左侧课件公式。", "start": round(duration / 3.0 + 0.5, 4), "end": round(duration / 3.0 + 5.0, 4)},
            {"sentence_id": "s2", "pageId": 3, "text": "请使用PyAsk提问。", "start": round(2.0 * duration / 3.0 + 0.5, 4), "end": round(duration - 1.0, 4)},
        ],
        "avatarStates": [
            {"start": 0.0, "end": 6.0, "pageId": 1, "state": "Idle_Center", "expression": "warm_smile", "shiftCm": 0},
            {"start": 6.0, "end": 12.0, "pageId": 1, "state": "Step_Shift", "expression": "warm_smile", "shiftCm": 45},
            {"start": 12.0, "end": round(duration / 3.0, 4), "pageId": 1, "state": "Idle_Center", "expression": "neutral", "shiftCm": 0},
            {"start": round(duration / 3.0, 4), "end": round(duration / 3.0 + 6.0, 4), "pageId": 2, "state": "Point_Left_Slide", "expression": "serious_focused", "shiftCm": -12, "target": {"box": [120, 430, 560, 140]}},
            {"start": round(duration / 3.0 + 6.0, 4), "end": round(duration / 3.0 + 12.0, 4), "pageId": 2, "state": "Emphasis_TwoHands", "expression": "serious_focused", "shiftCm": 0},
            {"start": round(duration / 3.0 + 12.0, 4), "end": round(2.0 * duration / 3.0, 4), "pageId": 2, "state": "Idle_Center", "expression": "neutral", "shiftCm": 0},
            {"start": round(2.0 * duration / 3.0, 4), "end": round(2.0 * duration / 3.0 + 8.0, 4), "pageId": 3, "state": "Step_Shift", "expression": "warm_smile", "shiftCm": -28},
            {"start": round(2.0 * duration / 3.0 + 8.0, 4), "end": duration, "pageId": 3, "state": "Idle_Center", "expression": "warm_smile", "shiftCm": 0},
        ],
    }


def test_choreography_minimum_jerk_bounds_and_page_turn_reset():
    manifest = _sample_manifest(60.0)
    choreo = compile_choreography(manifest, layout="stage_split", fps=30, include_frame_track=True)

    assert choreo["zones"]["overlapPixels"] == 0
    assert choreo["zones"]["slideRect"] == [32, 120, 1248, 702]
    assert choreo["zones"]["avatarRect"] == [1304, 48, 584, 984]
    assert choreo["zones"]["captionRect"] == [32, 856, 1248, 176]

    # Over-limit 45cm input must be strictly clamped to MAX_SHIFT_CM (35cm)
    assert choreo["bounds"]["observedMaxShiftCm"] <= MAX_SHIFT_CM + 1e-6
    assert choreo["bounds"]["observedMaxShiftCm"] >= 34.5
    assert choreo["bounds"]["maxVelocityCmS"] <= MAX_VEL_CM_S
    assert choreo["bounds"]["maxAccelerationCmS2"] <= MAX_ACC_CM_S2
    assert choreo["bounds"]["withinEnvelope"] is True
    assert len(choreo["frames"]) == 1800

    # Near page 2 transition (t=20.0s), xCm must be centered near 0
    turn_frame = choreo["frames"][round(19.95 * 30)]
    assert abs(turn_frame["xCm"]) <= 0.5


def test_pointing_kinematics_anatomical_hand_and_bounds():
    kin = solve_pointing_kinematics([140, 420, 520, 130], layout="stage_split", x_cm=-12.0)
    assert kin["hand"] == "right"
    assert kin["viewerSide"] == "left"
    assert kin["vectorPx"][0] < 0  # pointing leftward from right podium toward left slide
    assert -65.0 <= kin["armYawDeg"] <= -25.0
    assert 0.15 <= kin["reachIntensity"] <= 1.0

    # Target outside visible slide rect must be rejected
    with pytest.raises(ValueError):
        solve_pointing_kinematics([1500, 300, 100, 100], layout="stage_split")


def test_vae_4k_plus_1_chunks_60s_and_15min_and_4_engine_prompts():
    manifest_60 = _sample_manifest(60.0)
    choreo_60 = compile_choreography(manifest_60, layout="stage_split", fps=30, include_frame_track=False)
    assert choreo_60["vaeAllAligned"] is True
    assert all((c["vaeFrameCount"] - 1) % 4 == 0 for c in choreo_60["vaeChunks"])
    assert len(choreo_60["vaeChunks"]) >= 16

    for seg in choreo_60["segments"]:
        assert set(seg["enginePrompts"].keys()) == set(ENGINES)
        for eng, prompt in seg["enginePrompts"].items():
            assert len(prompt["positivePrompt"]) > 60
            assert len(prompt["negativePrompt"]) > 30
            assert prompt["conditioningHint"]

    # 15-minute (900s) long lecture scheduling check
    chunks_900 = build_vae_chunks(900.0, choreo_60["segments"], fps=30)
    assert len(chunks_900) > 200
    assert all((c["vaeFrameCount"] - 1) % 4 == 0 for c in chunks_900)
    assert chunks_900[-1]["endFrameExclusive"] == 27000


def test_avatar_direction_api_segment_edit_and_rollback():
    m4_root = _resolve_m4_root()
    base_dir = (m4_root / "cpu-stage-previs" / "api-test-sandbox") if m4_root else (Path(__file__).resolve().parent / ".podium_api_test_sandbox")
    if base_dir.exists():
        shutil.rmtree(base_dir)
    task_root = base_dir / "tasks" / "t_podium"
    (task_root / "s3" / "zh-CN").mkdir(parents=True, exist_ok=True)

    timeline = {
        "pages": [
            {"page_id": 1, "start_time": 0.0, "end_time": 10.0},
            {"page_id": 2, "start_time": 10.0, "end_time": 20.0},
        ],
        "subtitles": [
            {"id": "s0", "text": "大家好，这是测试。", "start": 0.2, "end": 4.8, "words": [{"text": "大家好", "start": 0.2, "end": 1.0}]},
            {"id": "s1", "text": "请看左侧课件内容。", "start": 10.5, "end": 15.0, "words": [{"text": "请看", "start": 10.5, "end": 11.2}]},
        ],
    }
    tl_path = task_root / "s3" / "zh-CN" / "timeline.json"
    tl_path.write_text(json.dumps(timeline, ensure_ascii=False), encoding="utf-8")

    task = {
        "id": "t_podium",
        "outputs": {
            "s3": {"languages": {"zh-CN": {"timeline": "/artifacts/tasks/t_podium/s3/zh-CN/timeline.json"}}},
            "s5": {"languages": {"zh-CN": {"video": ""}}},
        },
        "assets": {},
    }
    course = {"id": "c1", "lessons": [{"id": "L01", "taskId": "t_podium"}]}

    class FakeMooc:
        def course(self, cid, owner):
            return course

        def folder(self, cid):
            return base_dir / "courses" / cid

    class FakeRunner:
        def _task_root(self, tid):
            return task_root

    class FakeStore:
        def get(self, tid):
            return task

    app_obj = SimpleNamespace(
        mooc=FakeMooc(),
        pipeline_runner=FakeRunner(),
        task_store=FakeStore(),
        get_task=lambda tid: task,
        settings=SimpleNamespace(artifact_root=base_dir),
    )

    responses = []

    class FakeHandler:
        def __init__(self, path):
            self.path = path

        def _user_id(self, required=True):
            return "u1"

        def _agreement_user(self):
            return "u1"

        def _json(self, code, body):
            responses.append((code, body))

    # 1. GET returns choreography summary + 0 overlap
    h_get = FakeHandler("/v1/mooc/courses/c1/avatar-direction?lessonId=L01")
    assert risk_repair_route(app_obj, h_get, "/v1/mooc/courses/c1/avatar-direction", "GET") is True
    code, body = responses[-1]
    assert code == 200
    assert body["choreography"]["zones"]["overlapPixels"] == 0
    rev0 = body["revision"]

    # 2. POST edits segments directly, writes podium-choreography.json & updates revision
    edited_segments = [
        {"start": 0.0, "end": 10.0, "pageId": 1, "state": "Step_Shift", "expression": "warm_smile", "shiftCm": 28},
        {"start": 10.0, "end": 20.0, "pageId": 2, "state": "Point_Left_Slide", "expression": "serious_focused", "shiftCm": -12, "hand": "right"},
    ]
    h_post = FakeHandler("/v1/mooc/courses/c1/avatar-direction")
    assert risk_repair_route(
        app_obj,
        h_post,
        "/v1/mooc/courses/c1/avatar-direction",
        "POST",
        {"lessonId": "L01", "layout": "stage_split", "revision": rev0, "segments": edited_segments},
    ) is True
    code2, body2 = responses[-1]
    assert code2 == 200
    assert body2["revision"] != rev0
    assert body2["segments"][0]["state"] == "Step_Shift"
    assert body2["segments"][0]["shiftCm"] == 28.0
    assert (task_root / "podium-choreography.json").is_file()
    assert (task_root / "avatar-direction.json").is_file()

    # 3. Stale revision must be rejected with 422
    assert risk_repair_route(
        app_obj,
        h_post,
        "/v1/mooc/courses/c1/avatar-direction",
        "POST",
        {"lessonId": "L01", "layout": "stage_split", "revision": rev0, "segments": edited_segments},
    ) is True
    assert responses[-1][0] == 422

    # 4. Second edit using active revision creates rev3; rollback restores exact body2 revision
    edited_segments_2 = [
        {"start": 0.0, "end": 10.0, "pageId": 1, "state": "Idle_Center", "expression": "neutral", "shiftCm": 0},
        {"start": 10.0, "end": 20.0, "pageId": 2, "state": "Emphasis_TwoHands", "expression": "warm_smile", "shiftCm": 0},
    ]
    assert risk_repair_route(
        app_obj,
        h_post,
        "/v1/mooc/courses/c1/avatar-direction",
        "POST",
        {"lessonId": "L01", "layout": "stage_split", "revision": body2["revision"], "segments": edited_segments_2},
    ) is True
    code3, body3 = responses[-1]
    assert code3 == 200
    assert body3["revision"] != body2["revision"]

    rolled = manifest_rollback(task_root, body3["revision"])
    assert rolled["revision"] == body2["revision"]
    assert rolled["avatarStates"][0]["state"] == "Step_Shift"

    shutil.rmtree(base_dir)


def test_real_60s_stage_split_previs_render_and_decoupling():
    m4_root = _resolve_m4_root()
    if m4_root is None:
        pytest.skip("Real M4 runtime assets not mounted in this environment")
    lecturer_img = m4_root / "visuals" / "lecturer.png"
    page_videos = [
        m4_root / "preview" / "intro-active.mp4",
        m4_root / "preview" / "native.mp4",
        m4_root / "preview" / "loss-active.mp4",
    ]
    audio_wav = m4_root / "audio" / "corrected-natural-pyask.wav"
    if not audio_wav.is_file():
        audio_wav = m4_root / "audio" / "corrected.wav"
    subtitles_srt = m4_root / "audio" / "subtitles.srt"
    manifest_file = m4_root / "audio" / "lesson-manifest.json"
    if not (lecturer_img.is_file() and all(p.is_file() for p in page_videos) and manifest_file.is_file()):
        pytest.skip("Required real M4 preview assets missing")

    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    # Enrich segments across all 3 pages to demonstrate all 4 podium states cleanly on the 60s lesson
    manifest["avatarStates"] = [
        {"start": 0.0, "end": 6.2975, "pageId": 1, "source": "script", "state": "Idle_Center", "expression": "warm_smile", "shiftCm": 0.0},
        {"start": 6.2975, "end": 12.1019, "pageId": 1, "source": "script", "state": "Step_Shift", "expression": "warm_smile", "shiftCm": 30.0},
        {"start": 12.1019, "end": 19.1745, "pageId": 1, "source": "script", "state": "Idle_Center", "expression": "neutral", "shiftCm": 0.0},
        {"start": 19.1745, "end": 25.2, "pageId": 2, "source": "script", "state": "Point_Left_Slide", "expression": "serious_focused", "shiftCm": -12.0, "hand": "right", "target": {"box": [115, 444, 570, 102]}},
        {"start": 25.2, "end": 33.247, "pageId": 2, "source": "script", "state": "Emphasis_TwoHands", "expression": "serious_focused", "shiftCm": 0.0},
        {"start": 33.247, "end": 39.9533, "pageId": 2, "source": "script", "state": "Idle_Center", "expression": "neutral", "shiftCm": 0.0},
        {"start": 39.9533, "end": 49.0, "pageId": 3, "source": "script", "state": "Step_Shift", "expression": "warm_smile", "shiftCm": -28.0},
        {"start": 49.0, "end": 54.6, "pageId": 3, "source": "script", "state": "Point_Left_Slide", "expression": "warm_smile", "shiftCm": -10.0, "hand": "right", "target": {"box": [145, 386, 636, 304]}},
        {"start": 54.6, "end": 60.0, "pageId": 3, "source": "script", "state": "Idle_Center", "expression": "warm_smile", "shiftCm": 0.0},
    ]

    out_dir = m4_root / "cpu-stage-previs"
    out_video = out_dir / "stage_split_podium_previs.mp4"
    result = render_stage_split_previs(
        None,
        lecturer_img,
        manifest,
        out_video,
        out_dir,
        page_videos=page_videos,
        subtitles_srt=subtitles_srt,
        audio_path=audio_wav,
        director_overlay=True,
    )

    assert Path(result["outputVideo"]).is_file()
    assert Path(result["contactSheetPath"]).is_file()
    assert Path(result["decoupled"]["checkImagePath"]).is_file()
    assert result["resolution"] == [1920, 1080]
    assert result["fps"] == "30/1"
    assert result["frames"] == 1800
    assert result["avDurationDiffSec"] <= 0.0333
    assert result["overlapPixels"] == 0
    assert result["bounds"]["withinEnvelope"] is True
    assert result["vaeAllAligned"] is True
    assert result["meanPaneMotionMad"] > 0.2

    receipt = {
        "milestone": "M4-CPU-StageSplit-Podium",
        "status": "PASSED_CPU_SCOPE",
        "gpuBlockedScope": [
            "14B 神经口型与关节手势扩散视频生成（受远端 48GB GPU #2 驱动 NV_ERR_TIMEOUT 阻塞）",
            "嘴部与潜空间双锚点局部重绘（待 GPU 恢复后接入已就绪的 4k+1 分块与提示词）",
        ],
        "render": result,
    }
    (out_dir / "CPU_STAGE_PREVIS_RECEIPT.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def test_local_time_range_podium_repair_before_after_and_rollback():
    """Verify natural-language time-range podium edit on the real 60s stage_split video
    (00:06-00:12 向左移步 + 专注讲解), exact raw pixel preservation outside edited span,
    before/after visual contact sheet generation, and lossless manifest rollback.
    """
    from app.lesson_manifest import direct_avatar
    from app.podium_stage_compositor import repair_stage_split_previs_interval
    from app.time_range_repair import parse_time_range

    m4_root = _resolve_m4_root()
    if m4_root is None:
        pytest.skip("Real M4 runtime assets not mounted in this environment")
    out_dir = m4_root / "cpu-stage-previs"
    src_video = out_dir / "stage_split_podium_previs.mp4"
    lecturer_img = m4_root / "visuals" / "lecturer.png"
    manifest_file = m4_root / "audio" / "lesson-manifest.json"
    timeline_file = m4_root / "audio" / "timeline.json"
    if not (src_video.is_file() and lecturer_img.is_file() and manifest_file.is_file() and timeline_file.is_file()):
        pytest.skip("Prerequisite 60s stage_split previs or manifest missing")

    timeline = json.loads(timeline_file.read_text(encoding="utf-8"))
    intent = parse_time_range({"lessonId": "L01", "instruction": "00:06-00:12 表情专注，向左移步"}, timeline)
    assert intent["operation"] == "avatar_expression_gesture_patch"

    # Build committed initial manifest with the same 60s choreography used to render src_video
    base_manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    base_manifest["layout"] = "stage_split"
    base_manifest["avatarStates"] = [
        {"start": 0.0, "end": 6.2975, "pageId": 1, "source": "script", "state": "Idle_Center", "expression": "warm_smile", "shiftCm": 0.0},
        {"start": 6.2975, "end": 12.1019, "pageId": 1, "source": "script", "state": "Step_Shift", "expression": "warm_smile", "shiftCm": 30.0},
        {"start": 12.1019, "end": 19.1745, "pageId": 1, "source": "script", "state": "Idle_Center", "expression": "neutral", "shiftCm": 0.0},
        {"start": 19.1745, "end": 25.2, "pageId": 2, "source": "script", "state": "Point_Left_Slide", "expression": "serious_focused", "shiftCm": -12.0, "hand": "right", "target": {"box": [115, 444, 570, 102]}},
        {"start": 25.2, "end": 33.247, "pageId": 2, "source": "script", "state": "Emphasis_TwoHands", "expression": "serious_focused", "shiftCm": 0.0},
        {"start": 33.247, "end": 39.9533, "pageId": 2, "source": "script", "state": "Idle_Center", "expression": "neutral", "shiftCm": 0.0},
        {"start": 39.9533, "end": 49.0, "pageId": 3, "source": "script", "state": "Step_Shift", "expression": "warm_smile", "shiftCm": -28.0},
        {"start": 49.0, "end": 54.6, "pageId": 3, "source": "script", "state": "Point_Left_Slide", "expression": "warm_smile", "shiftCm": -10.0, "hand": "right", "target": {"box": [145, 386, 636, 304]}},
        {"start": 54.6, "end": 60.0, "pageId": 3, "source": "script", "state": "Idle_Center", "expression": "warm_smile", "shiftCm": 0.0},
    ]

    repair_sandbox = out_dir / "local-repair-demo"
    if repair_sandbox.exists():
        shutil.rmtree(repair_sandbox)
    repair_sandbox.mkdir(parents=True, exist_ok=True)
    base_manifest["previousRevision"] = None
    manifest_commit(repair_sandbox, base_manifest)

    updated = direct_avatar(base_manifest, "stage_split", intent)
    manifest_commit(repair_sandbox, updated)

    edited_span = next(s for s in updated["avatarStates"] if abs(s["start"] - 6.0) < 0.05)
    assert edited_span["state"] == "Step_Shift"
    assert edited_span["expression"] == "serious_focused"
    assert edited_span["shiftCm"] == -30

    repaired_mp4 = out_dir / "stage_split_local_repaired.mp4"
    rep = repair_stage_split_previs_interval(
        src_video,
        lecturer_img,
        updated,
        repaired_mp4,
        repair_sandbox,
        intent["startSec"],
        intent["endSec"],
        director_overlay=True,
    )
    assert Path(rep["outputVideo"]).is_file()
    assert Path(rep["compareImagePath"]).is_file()
    assert rep["outsideRawMaxPixelDiff"] == 0
    assert rep["insidePaneMeanMad"] > 3.0
    assert rep["overlapPixels"] == 0
    assert rep["bounds"]["withinEnvelope"] is True

    # Copy compare image cleanly to out_dir for portal & visual inspection
    shutil.copy2(rep["compareImagePath"], out_dir / "local_podium_repair_before_after.jpg")

    # Verify lossless rollback restores exact original revision and +30cm right-step segment
    rolled = manifest_rollback(repair_sandbox, updated["revision"])
    assert rolled["revision"] == base_manifest["revision"]
    assert rolled["avatarStates"][1]["shiftCm"] == 30.0
    rep["rollbackVerified"] = True
    rep["instruction"] = intent["instruction"]
    (out_dir / "LOCAL_PODIUM_REPAIR_RECEIPT.json").write_text(
        json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8"
    )
