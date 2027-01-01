#!/usr/bin/env python3
"""Pre-warm L4 CosyVoice 3 audio cache with lead outcome clauses (zh/en/ja), Socratic prompts,
and generate real student male/female test voice WAVs for end-to-end SenseVoice ASR voice-interrupt testing.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ZHIYAN = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/zhiyan_platform")
sys.path.insert(0, str(ZHIYAN))

from backend.db import init_db
from backend.gpu_scheduler import GPU_SCHEDULER

init_db()

# 1. Pre-warm all 12 fast-path lead outcome clauses (zh / en / ja) so cold Q&A responds in < 300ms!
zh_bits = {0: "零", 1: "一"}
for ya in (0, 1):
    for yb in (0, 1):
        GPU_SCHEDULER.synthesize_tts(f"演算结果：A输出{zh_bits[ya]}，B输出{zh_bits[yb]}。", speaker="teacher", lang="zh", speed_hint="fast", priority="low", allow_degrade=False)
        GPU_SCHEDULER.synthesize_tts(f"Output A is {ya}, B is {yb}.", speaker="teacher", lang="en", speed_hint="fast", priority="low", allow_degrade=False)
        GPU_SCHEDULER.synthesize_tts(f"出力はAが{ya}、Bが{yb}です。", speaker="teacher", lang="ja", speed_hint="fast", priority="low", allow_degrade=False)

# 2. Pre-warm Socratic anti-cheat, prereq lead, 4 remediation branch leads (zh/en), & pass prompts
for text, lang, sh in [
    ("别急着要最终答案，先自己动一下脑筋：在当前参数下，你先拖动滑块或选一下，样本 B 到底会不会激活（输出 1 还是 0）？提交你的预测后，我立刻给你精确演算并对照。", "zh", "normal"),
    ("Hold on—before I show the final result, predict whether sample B activates (1 or 0) under these parameters, then we will compare against the exact sandbox computation!", "en", "normal"),
    ("已沿着先修知识图谱定位你的前置卡点，先做一道十秒快测。", "zh", "fast"),
    ("这里属于知识点遗忘，记住 M-P 输出只能是零或一，先看要点回顾。", "zh", "fast"),
    ("这里出现概念混淆，阈值越低越容易激活，请看最小反例对比。", "zh", "fast"),
    ("这里属于推导步骤出错，我们按三步逐项乘积累加重新核对。", "zh", "fast"),
    ("这里属于知识迁移不足，换入新样本法则不变，先看变式演练。", "zh", "fast"),
    ("This is a recall gap. Remember an M-P neuron always outputs binary zero or one.", "en", "fast"),
    ("This is a conceptual gap. A lower threshold makes activation easier. Check the minimal counterexample.", "en", "fast"),
    ("This is a procedural error. Let us walk through each weight-input product step by step.", "en", "fast"),
    ("This is a transfer deficit. The exact same rule applies to the new input vector C.", "en", "fast"),
    ("定義の確認です。M-P ニューロンの出力は必ず 0 か 1 になります。", "ja", "fast"),
    ("概念の混同があります。しきい値が低いほど発火しやすくなります。", "ja", "fast"),
    ("計算手順を三つのステップに分けて一緒に確認しましょう。", "ja", "fast"),
    ("新しい入力ベクトル C でも計算のルールはまったく同じです。", "ja", "fast"),
    ("正解です。理解度が上がりました。講義の一時停止位置に戻りましょう。", "ja", "fast"),
    ("回答完全正确！你的掌握度已经提升，我们可以继续挑战一道变式题，或者直接回到刚才暂停的主课画面。", "zh", "normal"),
    ("Correct! Your mastery score has been updated. You can try a transfer challenge or return smoothly to the lecture.", "en", "normal"),
    ("延迟复测回答正确！该知识点记忆已经重新加固。", "zh", "normal"),
    ("这一题触发了遗忘回顾，建议点开下方要点回顾或生成考前个人串讲微课巩固一遍。", "zh", "normal"),
]:
    GPU_SCHEDULER.synthesize_tts(text, speaker="teacher", lang=lang, speed_hint=sh, priority="low", allow_degrade=False)

# 3. Synthesize real student voice WAV samples for voice-interruption ASR testing!
sample_dir = ZHIYAN / "data" / "voice_samples"
sample_dir.mkdir(parents=True, exist_ok=True)
for fname, spk, lang, text in [
    ("student_q_threshold_zh.wav", "student_male", "zh", "老师，把阈值从一点零降到零点四，样本 B 的输出会变吗？"),
    ("student_q_weight_zh.wav", "student_male", "zh", "老师，如果把第二个权重改成负零点六，样本 B 还能激活吗？"),
    ("student_q_en.wav", "student_male", "en", "What happens if I lower threshold theta to zero point four and set w2 to minus zero point six?"),
]:
    res = GPU_SCHEDULER.synthesize_tts(text, speaker=spk, lang=lang, priority="low", allow_degrade=False)
    dst = sample_dir / fname
    shutil.copy2(res["wav_path"], dst)
    print(f"[PREWARM_VOICE] {dst.name} dur={res['duration_s']}s", flush=True)

print("PREWARM_L4_AUDIO_COMPLETE", flush=True)
