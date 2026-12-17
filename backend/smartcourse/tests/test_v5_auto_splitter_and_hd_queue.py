import os, numpy as np
from pathlib import Path
from app.pronunciation_auto_splitter import (
    load_cmudict,
    normalize_mixed_text_for_cosyvoice3,
    split_clauses_for_cosyvoice3,
    find_silence_boundaries,
)
from app.pronunciation_lexicon import compile_mixed_utterance_auto
from app.hd_redraw_queue import get_voice_catalog, enqueue_hd_redraw_job, get_job, list_jobs, _job_path


def test_cmudict_and_unseen_compound_brand_words():
    d = load_cmudict()
    assert len(d) > 100000
    cases = [
        ("请打开PyAsk查看结果", "[P][AY1] [AE1][S][K]"),
        ("对比DeepSeek与LangChain", "[D][IY1][P] [S][IY1][K]"),
        ("使用FastAPI部署PyTorch", "[F][AE1][S][T] [EY1] [P][IY1] [AY1]"),
        ("加速依赖TensorRT与NumPy", "[N][AH1][M] [P][AY1]"),
        ("本地存入SQLite并运行AutoML", "[EH1][S] [K][Y][UW1] [L][AY1][T]"),
        ("推荐vLLM结合GraphRAG检索", "[V][IY1] [EH1][L] [EH1][L] [EH1][M]"),
        ("接入HuggingFace与Midjourney", "[M][IH1][D] [JH][ER1][N][IY0]"),
    ]
    for raw, expect_frag in cases:
        res = normalize_mixed_text_for_cosyvoice3(raw)
        assert res["displayText"] == raw
        assert expect_frag in res["ttsText"], f"Expected {expect_frag} in {res}"


def test_manual_tags_and_lexicon_priority_preserved():
    raw = "我是李行，用户手动标注银行[h][áng]与PyAsk。"
    res = normalize_mixed_text_for_cosyvoice3(raw)
    assert "李[x][íng]" in res["ttsText"]
    assert "银[h][áng][h][áng]" not in res["ttsText"]

    custom_lex = {"entries": [{
        "id": "custom-1", "displayTerm": "DeepSeek", "spokenSpec": "深度求索",
        "language": "zh", "mode": "alias_text", "asrExpectedForms": ["深度求索"],
        "forbiddenAsrForms": [], "scope": "course", "caseSensitive": False, "enabled": True,
    }]}
    out = compile_mixed_utterance_auto("对比DeepSeek与FastAPI框架", "zh-CN", lexicon=custom_lex)
    assert "深度求索" in out["ttsInputText"]
    assert "[F][AE1][S][T] [EY1] [P][IY1] [AY1]" in out["ttsInputText"]


def test_silence_boundary_snap_and_clause_split():
    sr = 24000
    wav = (np.sin(2 * np.pi * 440 * np.arange(sr * 10) / sr) * 8000).astype(np.int16)
    # Put clean digital silence valleys at 2.10..2.30s and 6.20..6.40s
    wav[int(2.10 * sr):int(2.30 * sr)] = 0
    wav[int(6.20 * sr):int(6.40 * sr)] = 0
    s1, s2 = find_silence_boundaries(wav, sr, 2.35, 6.10)
    assert 2.05 <= s1 <= 2.32
    assert 6.18 <= s2 <= 6.42

    clauses = split_clauses_for_cosyvoice3("大家好，我是李[x][íng]，今天讲解线性回归原理，同时演示机器人连续起跳轨迹，课后请打开[P][AY1] [AE1][S][K]查看解析。")
    assert len(clauses) >= 2


def test_hd_redraw_queue_voice_catalog_and_dry_enqueue(tmp_path):
    voices = get_voice_catalog()
    ids = {v["id"] for v in voices}
    assert {"anchor_warm_female", "sweet_gentle_female", "cctv_male_broadcast"} <= ids

    old_dry = os.environ.get("SMARTCOURSE_HD_REDRAW_DRY_RUN")
    os.environ["SMARTCOURSE_HD_REDRAW_DRY_RUN"] = "1"
    try:
        job = enqueue_hd_redraw_job(
            course_id="test_course_v5",
            lesson_id="L01",
            mode="expression_gesture",
            start_sec=30.0,
            end_sec=35.5,
            instruction="改成自然温暖微笑",
            artifact_root=tmp_path,
            voice_profile="anchor_warm_female",
            auto_start=False,
        )
        assert job["status"] == "QUEUED"
        fetched = get_job(job["jobId"])
        assert fetched is not None and fetched["jobId"] == job["jobId"]
        listed = list_jobs("test_course_v5")
        assert any(j["jobId"] == job["jobId"] for j in listed)
    finally:
        if old_dry is None:
            os.environ.pop("SMARTCOURSE_HD_REDRAW_DRY_RUN", None)
        else:
            os.environ["SMARTCOURSE_HD_REDRAW_DRY_RUN"] = old_dry
        _job_path(job["jobId"]).unlink(missing_ok=True)
