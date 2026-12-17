"""10/10 Kill-Proof Calibration Suite for whiteboard_stage_validator.

Proves the validator rejects all 4 real historical bad videos AND all 6 adversarial cheat mutations.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.whiteboard_stage_validator import _ffmpeg_bin, validate_whiteboard_lecture_video

B = Path(os.environ.get("SMARTCOURSE_M4_RUNTIME", "/root/fh2/smartcourse/v2-runtime/m4-avatar"))
CAL_DIR = B / "work" / "validator_calibration"


def _encode_frames_mp4(frames, out_mp4: Path, fps: int = 30, audio_src: Path | None = None) -> Path:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    h, w = frames[0].shape[:2]
    cmd = [_ffmpeg_bin(), "-nostdin", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "pipe:0"]
    if audio_src is not None and audio_src.is_file():
        cmd += ["-i", str(audio_src), "-map", "0:v:0", "-map", "1:a:0", "-shortest", "-c:a", "aac", "-b:a", "128k"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p", str(out_mp4)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for fr in frames:
        proc.stdin.write(fr.tobytes())
    proc.stdin.close()
    assert proc.wait() == 0
    return out_mp4


def _read_n_frames(video_path: Path, max_frames: int) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(video_path))
    out = []
    while len(out) < max_frames:
        ok, fr = cap.read()
        if not ok:
            break
        out.append(fr)
    cap.release()
    return out


def test_kill_01_historical_lecturer_60s_wooden_mannequin():
    rep = validate_whiteboard_lecture_video(
        B / "videos/lecturer_60s_podium.mp4",
        CAL_DIR / "kill_01",
        require_full_stage_fusion=False,
    )
    assert rep["passed"] is False
    assert "wooden_mannequin_wrist_stagnation" in rep["failureCodes"]
    assert "insufficient_stage_locomotion_or_turn" in rep["failureCodes"]


def test_kill_02_historical_warm_smile_9s_frozen_raised_arm():
    rep = validate_whiteboard_lecture_video(
        B / "videos/warm_smile_point_left.mp4",
        CAL_DIR / "kill_02",
        require_full_stage_fusion=False,
    )
    assert rep["passed"] is False
    assert "frozen_raised_arm_hold" in rep["failureCodes"]


def test_kill_03_historical_final_demo_4_simultaneous_defects():
    dash = CAL_DIR / "qa_proof_legacy_final_demo.png"
    rep = validate_whiteboard_lecture_video(
        B / "videos/smartcourse_v2_final_demo.mp4",
        CAL_DIR / "kill_03",
        person_roi=[1304, 48, 584, 984],
        whiteboard_roi=[32, 120, 1248, 702],
        expected_reveals=[{"token": "6988", "pageStartSec": 19.2, "spokenSec": 26.81}],
        expected_deictics=[{"timeSec": 21.3, "phrase": "请看左侧课件", "targetXy": [240, 480]}],
        require_full_stage_fusion=True,
        dashboard_path=dash,
    )
    assert rep["passed"] is False
    for expected_code in (
        "split_box_and_blank_chalkboard",
        "deictic_gaze_gesture_mismatch",
        "premature_answer_spoiler",
        "debug_overlay_contamination",
    ):
        assert expected_code in rep["failureCodes"], f"Missed {expected_code} in {rep['failureCodes']}"
    assert dash.is_file() and dash.stat().st_size > 50_000


def test_kill_04_historical_cpu_previs_rigid_sliding_cutout():
    rep = validate_whiteboard_lecture_video(
        B / "cpu-stage-previs/stage_split_podium_previs.mp4",
        CAL_DIR / "kill_04",
        person_roi=[1240, 48, 660, 984],
        require_full_stage_fusion=False,
    )
    assert rep["passed"] is False
    assert "rigid_cutout_sliding_cheat" in rep["failureCodes"]


def test_kill_05_mutation_talking_cutout_horizontal_sliding_cheat():
    # Take first 10s of talking wooden lecturer (mouth moves!) and translate horizontally +-70px to fake walking
    src_frames = _read_n_frames(B / "videos/lecturer_60s_podium.mp4", 300)
    # Loop to 30s (900 frames) with smooth horizontal rigid shift
    mut_frames = []
    for i in range(900):
        base = src_frames[i % len(src_frames)]
        dx = int(round(65.0 * math.sin(2 * math.pi * i / 300.0)))
        M = np.float32([[1, 0, dx], [0, 1, 0]])
        shifted = cv2.warpAffine(base, M, (base.shape[1], base.shape[0]), borderMode=cv2.BORDER_REPLICATE)
        mut_frames.append(shifted)
    vid = _encode_frames_mp4(mut_frames, CAL_DIR / "mut_05_sliding.mp4", audio_src=B / "audio/corrected.wav")
    rep = validate_whiteboard_lecture_video(vid, CAL_DIR / "kill_05", require_full_stage_fusion=False)
    assert rep["passed"] is False
    assert "rigid_cutout_sliding_cheat" in rep["failureCodes"]


def test_kill_06_mutation_high_freq_wrist_jitter_cheat():
    # Inject +-18px 15Hz jitter into lower torso/hand region of wooden clip to try gaming pixel-diff motion checks
    src_frames = _read_n_frames(B / "videos/lecturer_60s_podium.mp4", 900)
    mut_frames = []
    for i, fr in enumerate(src_frames):
        cp = fr.copy()
        jitter = 16 if (i % 2 == 0) else -16
        h, w = cp.shape[:2]
        y0, y1 = int(h * 0.42), int(h * 0.75)
        cp[y0:y1] = np.roll(cp[y0:y1], jitter, axis=1)
        mut_frames.append(cp)
    vid = _encode_frames_mp4(mut_frames, CAL_DIR / "mut_06_jitter.mp4")
    rep = validate_whiteboard_lecture_video(vid, CAL_DIR / "kill_06", require_full_stage_fusion=False)
    assert rep["passed"] is False
    assert "wooden_mannequin_wrist_stagnation" in rep["failureCodes"]


def test_kill_07_mutation_wrong_direction_deictic_pointing_cheat():
    # Lecturer gestures slightly leftward-down, but deictic target is upper-right / wrong target with zero head turn
    rep = validate_whiteboard_lecture_video(
        B / "videos/serious_focused_emphasis_two_hands.mp4",
        CAL_DIR / "kill_07",
        require_full_stage_fusion=False,
        expected_deictics=[{"timeSec": 3.0, "phrase": "请看左上角公式", "targetXy": [40, 60]}],
    )
    assert rep["passed"] is False
    assert "deictic_gaze_gesture_mismatch" in rep["failureCodes"]


def test_kill_08_mutation_unregenerated_lips_audio_swap_cheat():
    # Audio replaced with corrected.wav, while video frames remain unmodified lecturer_60s_podium.mp4
    src_frames = _read_n_frames(B / "videos/lecturer_60s_podium.mp4", 1800)
    vid = _encode_frames_mp4(src_frames, CAL_DIR / "mut_08_fake_lip_edit.mp4", audio_src=B / "audio/corrected.wav")
    rep = validate_whiteboard_lecture_video(
        vid,
        CAL_DIR / "kill_08",
        require_full_stage_fusion=False,
        pre_edit_video=B / "videos/lecturer_60s_podium.mp4",
        lip_edit_span_sec=(39.95, 42.71),
    )
    assert rep["passed"] is False
    assert "unregenerated_or_timewarped_lips" in rep["failureCodes"]


def test_kill_09_mutation_person_occluding_whiteboard_text_cheat():
    # Paste lecturer directly over whiteboard text area (x=420..900) on 1920x1080 canvas
    demo_frames = _read_n_frames(B / "videos/smartcourse_v2_final_demo.mp4", 180)
    person_frames = _read_n_frames(B / "videos/warm_smile_point_left.mp4", 180)
    mut_frames = []
    for df, pf in zip(demo_frames, person_frames):
        cp = df.copy()
        resized_p = cv2.resize(pf, (460, 760))
        cp[160:920, 360:820] = resized_p
        mut_frames.append(cp)
    vid = _encode_frames_mp4(mut_frames, CAL_DIR / "mut_09_text_occlusion.mp4")
    rep = validate_whiteboard_lecture_video(
        vid,
        CAL_DIR / "kill_09",
        person_roi=[360, 160, 460, 760],
        whiteboard_roi=[32, 120, 1248, 702],
        require_full_stage_fusion=True,
    )
    assert rep["passed"] is False
    assert "whiteboard_text_occlusion" in rep["failureCodes"]


def test_kill_10_mutation_fake_identity_swap_same_person_cheat():
    # Create a distinct synthetic target identity face card (or different lecturer face) and assert identity swap fails
    other_face = None
    for cand in (
        Path("/root/fh2/smartcourse/v2-runtime/m2-risk-qa/fault-videos/swap-source.png"),
        Path("/root/fh2/smartcourse/data/inference-check-20261027/lecturer-sample.png"),
    ):
        if cand.is_file():
            other_face = cand
            break
    if other_face is None:
        # Horizontal + contrast/geometry transformed distinct face fallback? No, check m2-risk-qa face swap video frame!
        swap_vid = Path("/root/fh2/smartcourse/v2-runtime/m2-risk-qa/fault-videos/face-swap.mp4")
        assert swap_vid.is_file(), "Expected real second-person face from m2-risk-qa"
        cap = cv2.VideoCapture(str(swap_vid))
        cap.set(cv2.CAP_PROP_POS_MSEC, 15500)
        ok, fr = cap.read()
        cap.release()
        assert ok
        other_face = CAL_DIR / "other_person_ref.png"
        other_face.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(other_face), fr)

    rep = validate_whiteboard_lecture_video(
        B / "videos/warm_smile_point_left.mp4",
        CAL_DIR / "kill_10",
        require_full_stage_fusion=False,
        expected_identity_image=other_face,
        previous_identity_image=B / "visuals/lecturer.png",
    )
    assert rep["passed"] is False
    assert "identity_swap_unverified" in rep["failureCodes"]
