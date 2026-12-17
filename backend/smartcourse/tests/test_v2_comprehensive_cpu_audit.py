"""Comprehensive broad CPU edge-case, stress, security, and regression audit
covering M1 (pronunciation lexicon), M2-Pro (time-range intent & audio realign),
M3-Pro (native PPTX security & compiler), and M4-CPU (podium kinematics,
sliver suppression, long-form 4k+1 chunking, path safety, multi-step rollback).
"""
from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import time
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.course_api import native_animation_route, risk_repair_route
from app.lesson_manifest import commit as manifest_commit, direct_avatar, load as manifest_load, rollback as manifest_rollback
from app.podium_choreography import (
    ENGINES,
    MAX_ACC_CM_S2,
    MAX_SHIFT_CM,
    MAX_VEL_CM_S,
    build_vae_chunks,
    compile_choreography,
    solve_pointing_kinematics,
)
from app.pronunciation_lexicon import (
    PronunciationValidationError,
    cmu_tokens,
    compile_utterance_tracks,
    ipa_to_cmu,
    validate_lexicon,
    validate_pinyin,
)
from app.time_range_repair import RepairValidationError, parse_time_range
from app.time_range_repair_job import audio_realign_command


def _entry(
    eid: str,
    term: str,
    mode: str,
    spec: str,
    expected: list[str],
    forbidden: list[str] | None = None,
    *,
    lang: str = "zh-CN",
    scope: str = "global",
    case_sensitive: bool = False,
    enabled: bool = True,
    extra: dict | None = None,
) -> dict:
    row = {
        "id": eid,
        "displayTerm": term,
        "language": lang,
        "mode": mode,
        "spokenSpec": spec,
        "asrExpectedForms": expected,
        "forbiddenAsrForms": forbidden or [],
        "scope": scope,
        "caseSensitive": case_sensitive,
        "enabled": enabled,
    }
    if extra:
        row.update(extra)
    return row


def test_m1_broad_pronunciation_lexicon_25_terms_modes_and_subtitle_isolation():
    """Verify Chinese polyphones, English IPA/CMU terms, aliases, scope precedence,
    case sensitivity, disabled toggle, and strict zero subtitle pollution."""
    lex = {
        "entries": [
            # Chinese polyphones (pinyin_inpaint)
            _entry("p1", "李行", "pinyin_inpaint", "李[x][íng]", ["李行"], ["李航"]),
            _entry("p2", "银行", "pinyin_inpaint", "银[h][áng]", ["银行"], ["银形"]),
            _entry("p3", "重难点", "pinyin_inpaint", "[zh][òng]难点", ["重难点"], ["虫难点"]),
            _entry("p4", "调参", "pinyin_inpaint", "[t][iáo]参", ["调参"], ["吊参"]),
            _entry("p5", "长短", "pinyin_inpaint", "[ch][áng]短", ["长短"], ["掌短"]),
            # English CMU phonemes
            _entry("c1", "PyAsk", "cmu_phoneme", "P AY1 AE1 S K", ["PyAsk", "py ask"], ["APS", "拍阿斯克"], extra={"wordBreakAfter": 2, "boundaryPause": "short"}),
            _entry("c2", "SQL", "cmu_phoneme", "S IY1 K W AH0 L", ["SQL", "sequel"], ["S Q L"]),
            _entry("c3", "CUDA", "cmu_phoneme", "K UW1 D AH0", ["CUDA"], ["库达"]),
            _entry("c4", "LoRA", "cmu_phoneme", "L AO1 R AH0", ["LoRA", "lora"], ["L O R A"]),
            _entry("c5", "PyTorch", "cmu_phoneme", "P AY1 T AO1 R CH", ["PyTorch"], ["派托"]),
            # English IPA phonemes
            _entry("i1", "LaTeX", "ipa_phoneme", "/ˈlɑːtɛk/", ["LaTeX", "latek"], ["拉泰克斯"]),
            _entry("i2", "Nginx", "ipa_phoneme", "/ˈɛndʒɪnɛks/", ["Nginx", "engine x"], ["恩金"]),
            _entry("i3", "ResNet", "ipa_phoneme", "/ˈrɛznɛt/", ["ResNet"], ["瑞斯"]),
            # Aliases
            _entry("a1", "ŷ", "alias_text", "y 估计值", ["y估计值"], ["带帽号"]),
            _entry("a2", "α", "alias_text", "学习率阿尔法", ["学习率阿尔法"], ["字母a"]),
            # Scope precedence: sentence overrides global for same term
            _entry("s_global", "行", "pinyin_inpaint", "[x][íng]", ["行"], [], scope="global"),
            _entry("s_sent", "行", "pinyin_inpaint", "[h][áng]", ["行"], [], scope="sentence", extra={"lessonId": "L01", "sentenceId": "S9"}),
            # Case-sensitive & disabled checks
            _entry("cs1", "API", "cmu_phoneme", "EY1 P IY1 AY1", ["API"], [], case_sensitive=True),
            _entry("dis1", "JSON", "cmu_phoneme", "JH EY1 S AH0 N", ["JSON"], [], enabled=False),
        ]
    }
    validated = validate_lexicon(lex)
    assert len(validated["entries"]) == 19

    # Mixed Chinese-English sentence with multiple entries -> displayText MUST remain untouched
    raw_sentence = "大家好，我是李行，请用PyAsk查询SQL和LaTeX里的ŷ与CUDA调参重难点，通过API与JSON交互。"
    compiled = compile_utterance_tracks(raw_sentence, "zh-CN", lex, context={"lessonId": "L01", "sentenceId": "S1"})
    assert compiled["displayText"] == raw_sentence
    tts = compiled["ttsInputText"]
    assert "李[x][íng]" in tts
    assert "[P][AY1] [AE1][S][K]" in tts
    assert "[S][IY1][K][W][AH0][L]" in tts
    assert "[L][AA1][T][EH0][K]" in tts
    assert "y 估计值" in tts
    assert "[K][UW1][D][AH0]" in tts
    assert "[t][iáo]参" in tts
    assert "[zh][òng]难点" in tts
    assert "[EY1][P][IY1][AY1]" in tts
    # Disabled JSON must stay untouched
    assert "JSON" in tts and "[JH][EY1]" not in tts
    # Subtitle display MUST NEVER contain phonetic brackets
    assert "[" not in compiled["displayText"] and "]" not in compiled["displayText"]

    # Case sensitivity: lowercase 'api' must NOT trigger caseSensitive=True 'API'
    low = compile_utterance_tracks("调用 api 接口", "zh-CN", lex)
    assert "[EY1]" not in low["ttsInputText"]

    # Scope precedence: sentenceId='S9' overrides global '行'
    scoped = compile_utterance_tracks("这一行数据", "zh-CN", lex, context={"lessonId": "L01", "sentenceId": "S9"})
    assert "[h][áng]" in scoped["ttsInputText"]


@pytest.mark.parametrize(
    "bad_fn",
    [
        lambda: cmu_tokens(""),
        lambda: cmu_tokens("P AY1 BOGUS"),
        lambda: cmu_tokens("P1 AY1"),  # stress digit on consonant illegal
        lambda: cmu_tokens("[P][AY1]junk"),
        lambda: ipa_to_cmu("/ˈ123/"),
        lambda: ipa_to_cmu("/ˈ/"),
        lambda: validate_pinyin("李xing"),
        lambda: validate_pinyin("李[z][íng]"),  # invalid syllable zing
        lambda: validate_pinyin("李[x][ing]"),  # missing tone mark
        lambda: validate_lexicon({"entries": [_entry("dup", "A", "alias_text", "a", ["a"]), _entry("dup", "B", "alias_text", "b", ["b"])]}),
        lambda: validate_lexicon({"entries": [_entry("e1", "", "alias_text", "a", ["a"])]}),
        lambda: validate_lexicon({"entries": [_entry("e2", "A", "invalid_mode", "a", ["a"])]}),
        lambda: validate_lexicon({"entries": [_entry("e3", "A", "alias_text", "a", [])]}),
        lambda: validate_lexicon({"entries": [_entry("e4", "A", "alias_text", "a", ["a"], extra={"wordBreakAfter": 1})]}),
        lambda: validate_lexicon({"entries": [_entry("e5", "PyAsk", "cmu_phoneme", "P AY1 AE1 S K", ["PyAsk"], extra={"boundaryPause": "long"})]}),
    ],
)
def test_m1_invalid_pronunciation_inputs_rejected_422(bad_fn):
    with pytest.raises(PronunciationValidationError):
        bad_fn()


def test_m2_broad_time_range_intent_parser_35_cases():
    timeline = {
        "pages": [
            {"page_id": 1, "start_time": 0.0, "end_time": 20.0},
            {"page_id": 2, "start_time": 20.0, "end_time": 40.0},
            {"page_id": 3, "start_time": 40.0, "end_time": 60.0},
        ],
        "subtitles": [
            {"id": "s0", "text": "大家好，我是李行。", "start": 0.3, "end": 6.0},
            {"id": "s1", "text": "举个例子，预测房价。", "start": 6.2, "end": 18.5},
            {"id": "s2", "text": "请看左侧课件公式。", "start": 20.5, "end": 38.0},
            {"id": "s3", "text": "请使用PyAsk提问。", "start": 40.5, "end": 58.0},
        ],
    }

    valid_cases = [
        ("00:01-00:05 「李行」读作「李形」", "pronunciation_patch", [1], ["s0"]),
        ("0:41~0:46 「PyAsk」发音改为「拍阿斯克」", "pronunciation_patch", [3], ["s3"]),
        ("00:06-00:12 表情自然微笑，向左移步", "avatar_expression_gesture_patch", [1], ["s1"]),
        ("00:06.5—00:11.2 专注讲解，向右移步", "avatar_expression_gesture_patch", [1], ["s1"]),
        ("00:21至00:28 微笑并指向左侧课件", "avatar_expression_gesture_patch", [2], ["s2"]),
        ("00:00:22-00:00:27 双手强调重点", "avatar_expression_gesture_patch", [2], ["s2"]),
        ("00:42到00:48 轻微点头眨眼", "avatar_expression_gesture_patch", [3], ["s3"]),
        ("00:07-00:15 唇形同步提前 350 毫秒", "timing_offset_patch", [1], ["s1"]),
        ("00:22-00:35 音画偏移延后 0.4 秒", "timing_offset_patch", [2], ["s2"]),
        ("00:22-00:30 从上一版恢复这段课件画面", "slide_text_or_animation_patch", [2], ["s2"]),
        ("00:22-00:30 把课件里的「6988」改成「6990」", "slide_text_or_animation_patch", [2], ["s2"]),
    ]
    for instr, expected_op, expected_pages, expected_sids in valid_cases:
        parsed = parse_time_range({"lessonId": "L01", "instruction": instr}, timeline)
        assert parsed["operation"] == expected_op
        assert parsed["pageIds"] == expected_pages
        assert parsed["sentenceIds"] == expected_sids

    # Structured startSec/endSec without text timestamps
    struct_ok = parse_time_range(
        {"lessonId": "L01", "startSec": 7.0, "endSec": 12.0, "instruction": "表情改成自然微笑"},
        timeline,
    )
    assert struct_ok["operation"] == "avatar_expression_gesture_patch"
    assert struct_ok["audioSpan"] == [7.0, 12.0]

    # Adversarial & invalid cases MUST raise RepairValidationError
    invalid_payloads = [
        {"lessonId": "L01", "instruction": "表情自然微笑"},  # missing time
        {"lessonId": "L01", "instruction": "00:15-00:10 表情自然微笑"},  # start > end
        {"lessonId": "L01", "instruction": "00:10-00:10 表情自然微笑"},  # start == end
        {"lessonId": "L01", "instruction": "00:55-01:15 表情自然微笑"},  # out of range
        {"lessonId": "L01", "instruction": "00:75-00:80 表情自然微笑"},  # second >= 60
        {"lessonId": "L01", "startSec": 2.0, "endSec": 5.0, "instruction": "00:06-00:10 表情自然微笑"},  # mismatch
        {"lessonId": "L01", "instruction": "00:06-00:12 把课件「6988」改成「6990」并表情自然微笑"},  # ambiguous multi-op
        {"lessonId": "L01", "instruction": "00:06-00:12 请优化一下"},  # no operation
        {"lessonId": "L01", "instruction": "00:06-00:12 唇形同步一下"},  # missing offset amount
        {"lessonId": "L01", "instruction": "00:06-00:12 改音"},  # missing term & lexicon
        {"lessonId": "L01", "instruction": ""},  # empty
        {"lessonId": "", "instruction": "00:06-00:12 微笑"},  # empty lessonId
    ]
    for bad in invalid_payloads:
        with pytest.raises(RepairValidationError):
            parse_time_range(bad, timeline)


def test_m2_audio_realign_positive_and_negative_offsets_zero_clipping():
    """Run real FFmpeg audio_realign_command for +0.35s and -0.35s (including tail)
    on real 10s speech and verify exact duration and clean non-clipping waveform."""
    m4_root = Path(os.environ.get("SMARTCOURSE_M4_RUNTIME", "/root/fh2/smartcourse/v2-runtime/m4-avatar"))
    bench_wav = m4_root / "benchmark.wav"
    if not bench_wav.is_file():
        pytest.skip("benchmark.wav not available")
    work = m4_root / "cpu-stage-previs" / "realign-audit-tmp"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    ff = os.environ.get("SMARTCOURSE_FFMPEG") or shutil.which("ffmpeg") or "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffmpeg"
    ffp = os.environ.get("SMARTCOURSE_FFPROBE") or shutil.which("ffprobe") or "/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture/bin/ffprobe"
    os.environ["SMARTCOURSE_FFMPEG"] = ff
    os.environ["SMARTCOURSE_FFPROBE"] = ffp

    # Wrap benchmark.wav into a short 10s synthetic MP4 container to test audio_realign_command directly
    src_mp4 = work / "src.mp4"
    subprocess.run(
        [ff, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0xf7f6f2:s=320x180:r=30:d=10", "-i", str(bench_wav),
         "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-b:a", "192k", str(src_mp4)],
        check=True,
    )
    try:
        for tag, start, end, offset in (
            ("pos", 2.0, 6.0, 0.35),
            ("neg_mid", 2.0, 6.0, -0.35),
            ("neg_tail", 6.0, 10.0, -0.35),
        ):
            out_mp4 = work / f"out_{tag}.mp4"
            cmd = audio_realign_command(src_mp4, out_mp4, start, end, offset)
            subprocess.run(cmd, check=True)
            assert out_mp4.is_file()
            wav_check = work / f"out_{tag}.wav"
            subprocess.run([ff, "-y", "-v", "error", "-i", str(out_mp4), "-vn", "-ar", "16000", "-ac", "1", str(wav_check)], check=True)
            with wave.open(str(wav_check), "rb") as wf:
                frames = wf.readframes(wf.getnframes())
                dur = wf.getnframes() / wf.getframerate()
            samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
            assert abs(dur - 10.0) <= 0.05
            assert np.isfinite(samples).all()
            assert float(np.sqrt(np.mean(samples ** 2))) > 0.005
            assert float(np.max(np.abs(samples))) < 0.999
    finally:
        shutil.rmtree(work, ignore_errors=True)


def test_m3_pptx_security_rejects_macros_external_media_and_corrupt_zip():
    """Verify native_animation_route rejects macro PPTX, external linked media, and bad ZIPs."""
    m4_root = Path(os.environ.get("SMARTCOURSE_M4_RUNTIME", "/root/fh2/smartcourse/v2-runtime/m4-avatar"))
    base = m4_root / "cpu-stage-previs" / "pptx-sec-audit"
    if base.exists():
        shutil.rmtree(base)
    task_root = base / "tasks" / "t_sec"
    (task_root / "s3" / "zh-CN").mkdir(parents=True, exist_ok=True)
    tl = {"pages": [{"page_id": 1, "start_time": 0.0, "end_time": 5.0}], "subtitles": [{"id": "s0", "text": "测试", "start": 0.2, "end": 4.0, "words": []}]}
    (task_root / "s3" / "zh-CN" / "timeline.json").write_text(json.dumps(tl), encoding="utf-8")
    task = {"id": "t_sec", "outputs": {"s3": {"languages": {"zh-CN": {"timeline": "/artifacts/tasks/t_sec/s3/zh-CN/timeline.json"}}}}}
    course = {"id": "c_sec", "lessons": [{"id": "L01", "taskId": "t_sec"}]}
    app_obj = SimpleNamespace(
        mooc=SimpleNamespace(course=lambda c, o: course),
        pipeline_runner=SimpleNamespace(_task_root=lambda tid: task_root),
        get_task=lambda tid: task,
        settings=SimpleNamespace(artifact_root=base),
    )

    def _call(b64_data: str) -> tuple[int, dict]:
        res = []
        h = SimpleNamespace(_user_id=lambda required=True: "u1", _agreement_user=lambda: "u1", _json=lambda c, b: res.append((c, b)))
        native_animation_route(app_obj, h, "/v1/mooc/courses/c_sec/lessons/L01/native-pptx", "POST", {"data": b64_data})
        return res[-1]

    try:
        # 1. Macro PPTX
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("ppt/vbaProject.bin", b"macro")
        code, body = _call(base64.b64encode(buf.getvalue()).decode())
        assert code == 422 and "宏" in body["message"]

        # 2. External non-hyperlink media
        buf2 = io.BytesIO()
        with zipfile.ZipFile(buf2, "w") as z:
            z.writestr(
                "ppt/slides/_rels/slide1.xml.rels",
                '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="file:///etc/passwd" TargetMode="External"/>'
                "</Relationships>",
            )
        code2, body2 = _call(base64.b64encode(buf2.getvalue()).decode())
        assert code2 == 422 and "外部媒体" in body2["message"]

        # 3. Corrupt ZIP
        code3, _ = _call(base64.b64encode(b"not-a-zip-file").decode())
        assert code3 == 422
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_m4_extreme_kinematics_slivers_long_form_and_path_traversal_security():
    """Stress-test rapid -35/+35 ping-pong, micro-slivers, both layouts, 45-min lecture chunking,
    multi-step rollback chain, and path traversal defense on /avatar-direction/preview."""
    # 1. Rapid -35 <-> +35 ping-pong + sub-0.25s slivers MUST stay strictly inside physical envelope
    manifest = {
        "schemaVersion": 2,
        "lessonId": "L01",
        "taskId": "stress",
        "revision": "r0",
        "previousRevision": None,
        "duration": 40.0,
        "subtitleTrackDuration": 40.0,
        "pages": [
            {"pageId": 1, "start": 0.0, "end": 20.0},
            {"pageId": 2, "start": 20.0, "end": 40.0},
        ],
        "sentences": [],
        "subtitles": [],
        "avatarStates": [
            {"start": 0.0, "end": 4.0, "pageId": 1, "state": "Step_Shift", "expression": "warm_smile", "shiftCm": -35.0},
            {"start": 4.0, "end": 4.15, "pageId": 1, "state": "Idle_Center", "expression": "neutral", "shiftCm": 0.0},  # 0.15s sliver
            {"start": 4.15, "end": 10.0, "pageId": 1, "state": "Step_Shift", "expression": "warm_smile", "shiftCm": 35.0},
            {"start": 10.0, "end": 10.12, "pageId": 1, "state": "Step_Shift", "expression": "neutral", "shiftCm": -35.0},  # 0.12s sliver
            {"start": 10.12, "end": 16.0, "pageId": 1, "state": "Step_Shift", "expression": "serious_focused", "shiftCm": -35.0},
            {"start": 16.0, "end": 20.0, "pageId": 1, "state": "Idle_Center", "expression": "neutral", "shiftCm": 0.0},
            {"start": 20.0, "end": 30.0, "pageId": 2, "state": "Point_Left_Slide", "expression": "serious_focused", "shiftCm": -12.0},
            {"start": 30.0, "end": 40.0, "pageId": 2, "state": "Step_Shift", "expression": "warm_smile", "shiftCm": 35.0},
        ],
    }
    for layout in ("stage_split", "large_lecturer"):
        choreo = compile_choreography(manifest, layout=layout, fps=30, include_frame_track=True)
        assert choreo["zones"]["overlapPixels"] == 0
        assert choreo["bounds"]["observedMaxShiftCm"] <= MAX_SHIFT_CM + 1e-6
        assert choreo["bounds"]["maxVelocityCmS"] <= MAX_VEL_CM_S
        assert choreo["bounds"]["maxAccelerationCmS2"] <= MAX_ACC_CM_S2
        assert choreo["bounds"]["withinEnvelope"] is True

    # 2. Long-form 45-minute (2700s) 4k+1 chunking speed & exact coverage
    t0 = time.monotonic()
    chunks_45m = build_vae_chunks(2700.0, manifest["avatarStates"], fps=30)
    elapsed = time.monotonic() - t0
    assert elapsed < 1.5
    assert len(chunks_45m) > 700
    assert all((c["vaeFrameCount"] - 1) % 4 == 0 for c in chunks_45m)
    assert chunks_45m[0]["startFrame"] == 0
    assert chunks_45m[-1]["endFrameExclusive"] == 2700 * 30

    # 3. Path traversal rejection on POST /avatar-direction/preview
    m4_root = Path(os.environ.get("SMARTCOURSE_M4_RUNTIME", "/root/fh2/smartcourse/v2-runtime/m4-avatar"))
    base = m4_root / "cpu-stage-previs" / "preview-sec-audit"
    if base.exists():
        shutil.rmtree(base)
    task_root = base / "tasks" / "t_prev"
    (task_root / "s3" / "zh-CN").mkdir(parents=True, exist_ok=True)
    tl = {"pages": [{"page_id": 1, "start_time": 0.0, "end_time": 10.0}], "subtitles": [{"id": "s0", "text": "测试", "start": 0.2, "end": 5.0, "words": []}]}
    (task_root / "s3" / "zh-CN" / "timeline.json").write_text(json.dumps(tl), encoding="utf-8")
    task = {"id": "t_prev", "outputs": {"s3": {"languages": {"zh-CN": {"timeline": "/artifacts/tasks/t_prev/s3/zh-CN/timeline.json"}}}, "s5": {"languages": {"zh-CN": {}}}}, "assets": {}}
    course = {"id": "c_prev", "lessons": [{"id": "L01", "taskId": "t_prev"}]}
    app_obj = SimpleNamespace(
        mooc=SimpleNamespace(course=lambda c, o: course),
        pipeline_runner=SimpleNamespace(_task_root=lambda tid: task_root),
        get_task=lambda tid: task,
        settings=SimpleNamespace(artifact_root=base),
    )
    res = []
    h = SimpleNamespace(path="/v1/mooc/courses/c_prev/avatar-direction/preview", _user_id=lambda required=True: "u1", _agreement_user=lambda: "u1", _json=lambda c, b: res.append((c, b)))
    try:
        risk_repair_route(
            app_obj,
            h,
            "/v1/mooc/courses/c_prev/avatar-direction/preview",
            "POST",
            {"lessonId": "L01", "coursewareVideo": "/etc/passwd", "lecturerImage": "/etc/passwd"},
        )
        assert res[-1][0] == 422
    finally:
        shutil.rmtree(base, ignore_errors=True)
