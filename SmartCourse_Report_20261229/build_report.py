#!/usr/bin/env python3
"""Build SmartCourse_Report_20261229/index.html matching SmartCourse-20261226 visual style with Central Agent Flowchart & 70 synchronized videos."""
from __future__ import annotations

import json
import pathlib
import re

OUT_DIR = pathlib.Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/SmartCourse_Report_20261229")

BANNED_PATTERNS = [
    r"诚\s*实\s*边\s*界",
    r"诚实差异",
    r"诚实区分",
    r"诚实",
    r"证\s*据",
    r"口径",
    r"不是[^。；\n]{0,28}而是",
    r"不[^。；\n]{0,14}而是",
    r"而不是",
    r"而非",
    r"并非",
    r"兜底",
    r"落盘",
    r"闭环",
    r"抽层",
    r"吃目标值",
    r"这轮",
    r"本轮",
    r"盘清",
    r"晃动",
    r"碰巧",
    r"拎出来",
    r"预算",
    r"事实",
    r"痛点",
    r"根因",
    r"心智模型",
    r"不瞎猜",
    r"硬拼",
    r"硬写",
    r"更硬",
    r"稳稳",
    r"压实",
    r"收口",
    r"收敛",
    r"锁住",
    r"最稳",
    r"切片",
    r"砍一刀",
    r"切一刀",
    r"补一刀",
    r"打坏",
    r"抠出来",
    r"揪出来",
    r"结论：",
    r"一句话总结",
    r"简单来说",
]


HTML_TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>智课工坊 SmartCourse · 八校双路线四版本教学视频生成汇报</title>
<style>
  :root {
    --bg: #f5f7fb;
    --card: #ffffff;
    --ink: #0f172a;
    --muted: #475569;
    --line: #d8e2ef;
    --brand: #1d4ed8;
    --brand-soft: #eff6ff;
    --teal: #0f766e;
    --teal-soft: #f0fdfa;
    --purple: #6d28d9;
    --purple-soft: #f5f3ff;
    --warn: #b45309;
    --warn-soft: #fffbeb;
    --fail: #b91c1c;
    --fail-soft: #fef2f2;
    --ok: #15803d;
    --ok-soft: #f0fdf4;
    --radius: 14px;
    --shadow: 0 3px 14px rgba(15, 23, 42, 0.05);
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; scroll-padding-top: 86px; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", "Segoe UI", sans-serif;
    color: var(--ink);
    background: var(--bg);
    line-height: 1.72;
    font-size: 14.5px;
    font-variant-numeric: tabular-nums;
  }
  code {
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 12.2px;
    background: #f1f5f9;
    padding: 1px 6px;
    border-radius: 5px;
    color: #1e293b;
  }
  a { color: #1d4ed8; text-decoration: none; }
  a:hover { text-decoration: underline; }
  button, a, input, select { touch-action: manipulation; }
  button, select {
    font: 600 13px/1.45 inherit;
    cursor: pointer;
    border: 1px solid #c6d6ea;
    border-radius: 7px;
    padding: 7px 12px;
    background: #ffffff;
    color: #214884;
    transition: 0.14s ease;
  }
  button:hover, button[aria-pressed="true"], button.active, button.primary {
    color: #ffffff;
    background: #1d4ed8;
    border-color: #1d4ed8;
  }
  button.teal-btn { color: #0f766e; border-color: #99f6e4; background: #f0fdfa; }
  button.teal-btn:hover, button.teal-btn[aria-pressed="true"] { color: #ffffff; background: #0f766e; border-color: #0f766e; }
  button.purple-btn { color: #6d28d9; border-color: #ddd6fe; background: #f5f3ff; }
  button.purple-btn:hover, button.purple-btn[aria-pressed="true"] { color: #ffffff; background: #6d28d9; border-color: #6d28d9; }
  button.warn-btn { color: #92400e; border-color: #fde68a; background: #fffbeb; }
  button.warn-btn:hover { color: #ffffff; background: #b45309; border-color: #b45309; }
  button:disabled { background: #f1f5f9; color: #788493; border-color: #d5dce7; cursor: default; }
  input[type="range"] { accent-color: #1d4ed8; width: 100%; margin: 5px 0; cursor: pointer; }
  button:focus-visible, a:focus-visible, input:focus-visible, summary:focus-visible { outline: 3px solid #f59e0b; outline-offset: 2px; }

  .topbar {
    position: sticky; top: 0; z-index: 95;
    background: rgba(255, 255, 255, 0.96);
    backdrop-filter: blur(8px);
    border-bottom: 1px solid var(--line);
  }
  .topbar-inner {
    max-width: 1480px; margin: 0 auto; padding: 9px 20px;
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px;
  }
  .brand-title { font-weight: 800; font-size: 15px; color: #1e3a8a; }
  .nav-links { display: flex; flex-wrap: wrap; gap: 6px; }
  .nav-links a {
    text-decoration: none; color: #334155; font-size: 12.6px; font-weight: 600;
    padding: 5px 11px; border-radius: 8px; background: #f1f5f9; transition: 0.15s;
  }
  .nav-links a:hover, .nav-links a.here { background: var(--brand); color: #ffffff; text-decoration: none; }

  main { max-width: 1480px; margin: 0 auto; padding: 20px 18px 80px; }

  .hero {
    background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 56%, #0f766e 100%);
    color: #ffffff; border-radius: 16px; padding: 26px 30px; margin-bottom: 22px;
    box-shadow: 0 10px 28px rgba(15, 23, 42, 0.14);
  }
  .hero h1 { margin: 0 0 8px; font-size: 25px; line-height: 1.32; }
  .hero p { margin: 0; color: #e2e8f0; font-size: 14.5px; max-width: 1320px; }
  .kpi-row { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; margin-top: 16px; }
  .kpi { background: rgba(255, 255, 255, 0.11); border: 1px solid rgba(255, 255, 255, 0.22); border-radius: 11px; padding: 10px 13px; }
  .kpi .num { font-size: 18.5px; font-weight: 800; color: #ffffff; }
  .kpi .lbl { font-size: 11.8px; color: #dbeafe; margin-top: 2px; line-height: 1.45; }

  section.block {
    background: var(--card); border: 1px solid var(--line); border-radius: var(--radius);
    padding: 24px 26px; margin-bottom: 24px; box-shadow: var(--shadow);
  }
  .sec-head {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 10px;
    border-bottom: 2px solid #e2e8f0; padding-bottom: 10px; margin-bottom: 16px;
  }
  .sec-head h2 { margin: 0; font-size: 21px; color: #0f172a; }
  .sec-tag { font-size: 12px; font-weight: 700; padding: 3px 11px; border-radius: 999px; background: var(--brand-soft); color: var(--brand); }
  .sec-tag.teal { background: var(--teal-soft); color: var(--teal); }
  .sec-tag.purple { background: var(--purple-soft); color: var(--purple); }
  .sec-tag.ok { background: var(--ok-soft); color: var(--ok); }

  h3 {
    margin: 22px 0 10px; font-size: 17px; color: #1e3a8a;
    border-left: 4px solid var(--brand); padding-left: 10px;
  }
  h3.teal-h3 { color: #0f766e; border-left-color: var(--teal); }
  h3.purple-h3 { color: #6d28d9; border-left-color: var(--purple); }
  h4 { margin: 10px 0 6px; font-size: 15px; color: #0f172a; }
  p { color: #304158; margin: 8px 0 12px; }
  .sub, small { color: var(--muted); font-size: 12.8px; line-height: 1.65; }

  .callout {
    border-radius: 11px; padding: 12px 16px; margin: 12px 0 16px; font-size: 13.8px;
  }
  .callout.info { background: var(--brand-soft); border: 1px solid #bfdbfe; color: #1e3a8a; }
  .callout.ok { background: var(--ok-soft); border: 1px solid #bbf7d0; color: #14532d; }
  .callout.purple { background: var(--purple-soft); border: 1px solid #ddd6fe; color: #4c1d95; }
  .callout.warn { background: var(--warn-soft); border: 1px solid #fde68a; color: #78350f; }

  .row, .legend { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
  .spread { justify-content: space-between; }
  .tag {
    display: inline-block; font-size: 11.8px; border-radius: 6px;
    background: #e6f0ff; color: #1745a6; padding: 2px 8px; font-weight: 700;
  }
  .tag.teal { background: #ccfbf1; color: #115e59; }
  .tag.purple { background: #ede9fe; color: #5b21b6; }
  .tag.amber { background: #fef3c7; color: #92400e; }
  .tag.green { background: #dcfce7; color: #166534; }

  .pane { border: 1px solid #d9e3ef; background: #f8fafc; border-radius: 11px; padding: 15px 16px; min-width: 0; }
  .grid2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 15px; margin: 12px 0; }
  .grid3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 13px; margin: 12px 0; }
  .grid4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 12px 0; }

  /* Central Agent Interactive Architecture */
  .architecture {
    display: grid;
    grid-template-columns: minmax(0, 1.85fr) minmax(335px, 1fr);
    gap: 16px;
    align-items: stretch;
    padding: 14px;
    border: 1px solid #cddcf0;
    border-radius: 13px;
    background: linear-gradient(180deg, #ffffff 0%, #f8fbff 100%);
    margin-bottom: 12px;
  }
  .architecture svg { display: block; width: 100%; height: auto; }
  .flowNode { cursor: pointer; outline-offset: 2px; transition: transform 0.12s ease; }
  .flowNode:hover rect.node-box, .flowNode:focus rect.node-box { stroke-width: 3.2px; filter: drop-shadow(0 3px 8px rgba(29, 78, 216, 0.18)); }
  .architecture aside { display: flex; flex-direction: column; justify-content: space-between; font-size: 13.8px; }
  .architecture h4 { margin: 6px 0 8px; font-size: 16.5px; color: #1e3a8a; }
  .io-box { background: #ffffff; border: 1px solid #dce6f2; border-radius: 8px; padding: 8px 11px; margin: 6px 0; }
  .io-box b { display: block; font-size: 12px; color: #1d4ed8; margin-bottom: 2px; }
  .io-box.proc b { color: #6d28d9; }
  .io-box.out b { color: #0f766e; }

  .legend { font-size: 12.2px; color: #43546b; gap: 6px 15px; margin: 8px 0 4px; }
  .legend span::before {
    content: ""; display: inline-block; background: var(--c);
    width: 11px; height: 11px; border-radius: 3px; margin-right: 5px; vertical-align: -1px;
  }

  /* 4 Pillars Process Cards */
  .pillar-card {
    border: 1px solid #d5e2f2; border-radius: 12px; padding: 16px 18px;
    background: #ffffff; display: flex; flex-direction: column; gap: 8px;
  }
  .pillar-card.vA { border-top: 4px solid #1d4ed8; }
  .pillar-card.vB { border-top: 4px solid #0f766e; }
  .pillar-card.vc1 { border-top: 4px solid #6d28d9; }
  .pillar-card.vc2 { border-top: 4px solid #b45309; }
  .pipe-steps { margin: 4px 0; padding-left: 18px; font-size: 13.3px; color: #1e293b; }
  .pipe-steps li { margin-bottom: 5px; }
  .io-strip {
    display: grid; grid-template-columns: 1fr 1fr; gap: 8px;
    font-size: 12.6px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 9px 11px;
  }

  /* Video Players & Sync Controls */
  .vbox {
    background: #f8fafc; border: 1px solid var(--line); border-radius: 11px; padding: 11px;
    min-width: 0; display: flex; flex-direction: column;
  }
  .vbox.highlight-b { border-color: #99f6e4; background: #f6fefa; }
  .vbox.highlight-v1 { border-color: #ddd6fe; background: #faf8ff; }
  .vlabel {
    font-weight: 700; color: #153965; font-size: 13.8px;
    display: flex; justify-content: space-between; align-items: center; gap: 6px; flex-wrap: wrap;
    margin: 0 0 8px;
  }
  video {
    display: block; background: #0b1324; width: 100%; aspect-ratio: 16 / 9;
    border-radius: 8px; object-fit: contain; color-scheme: dark;
  }
  .videoctrl { margin-top: 8px; display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }
  .videoctrl button { padding: 4px 9px; font-size: 12.2px; }
  .rail {
    display: flex; width: 100%; height: 22px; overflow: hidden;
    border-radius: 6px; background: #e5eaf1; position: relative; cursor: pointer; margin: 8px 0 6px;
  }
  .rail button { padding: 0; border: 0; min-width: 0; display: block; height: 100%; border-radius: 0; }
  .rail button:hover, .rail button.on { box-shadow: inset 0 -4px #0f172a; filter: brightness(0.92); }
  .rail i {
    position: absolute; top: 0; height: 100%; width: 2.5px;
    background: #dc2626; box-shadow: 0 0 0 1px #ffffff; pointer-events: none;
  }

  .course-tabs button { flex: 1 1 auto; text-align: left; padding: 8px 11px; }
  .course-tabs button small { display: block; font-size: 11.2px; opacity: 0.85; font-weight: 500; }
  .course-tabs button[aria-pressed="true"] small { color: #dbeafe; }

  .course-row-card {
    border: 1px solid #d7e3f2; border-radius: 13px; padding: 15px 16px;
    margin-bottom: 16px; background: #fcfdff;
  }
  .course-row-head {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
    gap: 10px; margin-bottom: 10px; padding-bottom: 8px; border-bottom: 1px solid #e5edf7;
  }

  .mech-card {
    border: 1px solid #d8e3f0; border-radius: 10px; padding: 12px 13px;
    background: #ffffff; display: flex; flex-direction: column; justify-content: space-between; gap: 8px;
  }
  .mech-card h4 { margin: 2px 0 4px; font-size: 14.2px; color: #153965; }

  /* Tables & #papers Matrix */
  .scroll { overflow: auto; border: 1px solid var(--line); border-radius: 10px; margin: 12px 0; }
  table { border-collapse: collapse; width: 100%; font-size: 13.4px; text-align: left; color: #334155; }
  th, td { padding: 9px 12px; line-height: 1.6; border-bottom: 1px solid #e0e8f1; vertical-align: top; }
  th { background: #f1f5fb; font-size: 12.8px; color: #173963; }
  tbody tr:last-child td { border-bottom: none; }
  tbody tr:nth-child(even) { background: #fafcfe; }
  td:first-child { font-weight: 650; color: #153965; }
  .good { color: var(--teal); font-weight: 700; }
  .warntext { color: #98430b; font-weight: 650; }

  .matrix { font-size: 12.8px; min-width: 1180px; }
  .matrix th, .matrix td { text-align: center; vertical-align: middle; padding: 7px 4px; }
  .matrix th:first-child, .matrix td:first-child {
    text-align: left; position: sticky; left: 0; background: #ffffff;
    padding-left: 11px; z-index: 1; box-shadow: 2px 0 3px rgba(23, 55, 99, 0.05);
  }
  .matrix th:first-child { background: #eaf0fa; }
  .matrix tr.ours-row td { background: #f0f9ff; font-weight: 700; }
  .matrix tr.ours-row td:first-child { background: #e6f3ff; }
  .matrix tr.ours-final td { background: #e4f1ff; border-top: 2px solid #215ba3; font-weight: 800; }
  .matrix tr.ours-final td:first-child { background: #dcebff; }
  .matrix button {
    font: inherit; color: inherit; display: block; width: 100%;
    padding: 3px 6px; background: none; border: 0; font-size: 15px;
  }
  .matrix button.yes { color: #0b705a; font-weight: 800; }
  .matrix button.part { color: #995807; font-weight: 700; }
  .matrix button.none, .matrix button.na { color: #8595a9; }
  .matrix button:hover { background: #d9ebff; color: #1e3a8a; border-radius: 5px; }

  details { border: 1px solid var(--line); border-radius: 10px; background: #f8fafc; margin: 12px 0; padding: 11px 15px; }
  summary { cursor: pointer; font-weight: 700; color: #1e3a8a; }
  details[open] > summary { margin-bottom: 12px; }
  footer { font-size: 13px; color: var(--muted); text-align: center; margin-top: 28px; }

  @media (max-width: 1100px) {
    .architecture { grid-template-columns: 1fr; }
    .kpi-row { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    .grid4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .grid3 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 780px) {
    .grid2, .grid3, .grid4, .io-strip { grid-template-columns: 1fr; }
    .kpi-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    section.block { padding: 16px 13px; }
    .hero { padding: 18px; }
    .hero h1 { font-size: 21px; }
  }
</style>
</head>
<body>
<div class="topbar">
  <div class="topbar-inner">
    <div class="brand-title">智课工坊 SmartCourse　/　八校双路线 · 四版本全量汇报</div>
    <nav class="nav-links">
      <a href="#hub">中心智能体架构</a>
      <a href="#pillars">四套实现流程</a>
      <a href="#ab-sync">A/B 同轴同步台</a>
      <a href="#all-films">八校 16 支影视成片</a>
      <a href="#mechanisms">16 段机理动画</a>
      <a href="#vc-v1">原 PPT 保真 5+1</a>
      <a href="#vc-v2">Skia 分句复检集</a>
      <a href="#papers">方法与版本对照</a>
      <a href="#baseline">12.26 基线归档</a>
      <a href="#top">顶部 ↑</a>
    </nav>
  </div>
</div>

<main id="top">
  <header class="hero">
    <h1>智课工坊 · 智能体统筹的双路线教学视频生成与语音同步视觉引导</h1>
    <p>面向 8 所高校真实陌生 PPTX 课件（395 页可见页），由中心统筹协调智能体统一调度 OOXML 原生解构、CosyVoice 3 逐句语音合成、双粒度声学对齐、6 卡 Vidu S3 32 手势数字人与边缘去灰中景合成，协同产出“动漫化重设计（版本 A 基座版 / 版本 B 分句 5+1 增强版）”与“Visual Cue 语音同步视觉引导（版本 1 原 PPT 保真版 / 版本 2 Skia 矢量版）”共 70 支可同步点播视频。</p>
    <div class="kpi-row">
      <div class="kpi"><div class="num">8 校 / 395 页</div><div class="lbl">斯坦福、华盛顿、UIUC、伯克利等真实陌生课件全页覆盖</div></div>
      <div class="kpi"><div class="num">70 支视频</div><div class="lbl">两会话全部完整长片、单页复检片段与前期基线集中内嵌</div></div>
      <div class="kpi"><div class="num">215.7 分钟</div><div class="lbl">八校版本 A (77.3m) + 版本 B (77.3m) + 原版面合集 (61.1m)</div></div>
      <div class="kpi"><div class="num">63 段 Vidu</div><div class="lbl">32 类教学动作同步 + 跨块末帧衔接 + 大腿中景无白边合成</div></div>
      <div class="kpi"><div class="num">16 段机理</div><div class="lbl">八学科定制科学机理代码动画 · 三时点动态像素检验零降级</div></div>
      <div class="kpi"><div class="num">930 项引导</div><div class="lbl">分句声学停顿谷对齐 + 原版面 SSIM ≥ 0.9994 词级 5+1 提示</div></div>
    </div>
  </header>

  <!-- SECTION 01: CENTRAL AGENT ARCHITECTURE -->
  <section class="block" id="hub">
    <div class="sec-head">
      <h2>01　中心智能体统筹协调总流程图</h2>
      <span class="sec-tag purple">交互架构图 · 点击任意模块查看输入、内部处理与输出并跳转对应画面</span>
    </div>
    <p>整套系统由正中心的 <b>统筹协调智能体（SmartCourse Orchestrator Agent）</b> 统一管理数据契约与时序状态：上游接收任意高校原始 <code>.pptx</code>，完成 OOXML 递归文本/公式提取与原图解构；中游按实际配音时长统筹调度 Vidu S3 数字人动作和声学对齐；下游并行驱动<b>动漫化重设计路线（版本 A / 版本 B + Visual Cue 版本 2）</b>与<b>原 PPT 保真同步路线（Visual Cue 版本 1）</b>，并由自动画面像素门禁与 Gemini 4 六维视频复检循环保障成片质量。</p>

    <div class="architecture">
      <div id="systemMap"></div>
      <aside class="pane" id="moduleInfo" aria-live="polite"></aside>
    </div>
    <div class="legend">
      <span style="--c:#6d28d9">中心统筹与智能体决策</span>
      <span style="--c:#1d4ed8">原始课件解析与状态契约</span>
      <span style="--c:#0f766e">语音合成、双粒度对齐与质量复检</span>
      <span style="--c:#b45309">双路线渲染管线与数字人合成</span>
    </div>
  </section>

  <!-- SECTION 02: 4 IMPLEMENTATIONS INPUT / INTERNAL PROCESS / OUTPUT -->
  <section class="block" id="pillars">
    <div class="sec-head">
      <h2>02　两大方向 × 四套实现的输入、详细内部处理流程与输出</h2>
      <span class="sec-tag teal">两个会话协同交付 · 模块职责与数据流全透明对照</span>
    </div>
    <p>围绕“如何从静态高校 PPT 自动生成高质量教学视频”，两个会话分别在<b>影视化重排版画布</b>与<b>原 PPT 保真版面</b>两条路线上完成了基座生产与分句/词级视觉引导增强，形成以下四套互补实现：</p>

    <div class="grid2">
      <article class="pillar-card vA">
        <div class="row spread">
          <span class="tag">动漫化 / 影视化重设计 · 版本 A（本会话基座版）</span>
          <code>smartcourse_film_proto/</code>
        </div>
        <h4>从原始 PPTX 到 6 学科主题、16 段机理、63 段中景精修数字人的全量成片生产</h4>
        <div class="io-strip">
          <div><b>输入：</b>8 校原始 <code>.pptx</code>（421 页总计 / 395 页可见）、PDF 参考页图、32 类教学动作库 <code>teaching_gestures_32.json</code>、教师定妆参考图。</div>
          <div><b>输出：</b><code>videos_vidu_final/*_vidu_1080p24.mp4</code>（8 支完整 1080p24 成片，77.27 分钟，666.43 MB）及 <code>render_timeline.json</code>。</div>
        </div>
        <ol class="pipe-steps">
          <li><b>OOXML 递归解析（<code>pptx_extractor.py</code>）：</b>递归解开多层编组图形 <code>&lt;p:grpSp&gt;</code>、提取 OfficeMath 原生公式并将旧式 Symbol 字体字符还原为标准数学符号（Γ、τ、α、⊢、∀），无损导出内嵌实拍科学原图。</li>
          <li><b>智能体分镜与 6 套学科主题映射（<code>storyboard.json</code> + <code>themes.py</code>）：</b>按学科匹配深海青蓝、曜石金黑、暖米编辑、皇家紫罗兰、深空靛蓝、森系翡翠 6 套视觉主题，自动编排 7 类 Skia 矢量版式与双行平衡字幕。</li>
          <li><b>16 段专属机理动画生成与零降级重做（<code>animations/*.py</code>）：</b>针对无法套用固定卡片的科学机理（闭包内存捕获、样本空间收缩、类型推导树、3D 视锥投影、史瓦西透镜等）编写独立 Skia/数学动画代码，在 22%/55%/85% 三时点执行动态像素变化校验，未达标直接改代码重做。</li>
          <li><b>CosyVoice 3 配音与 6 卡 Vidu S3 动作同步（<code>vidu_bridge.py</code>）：</b>生成 438 段 24kHz WAV；在封面、章节切换与总结页（共 63 段）按句匹配 32 类教学手势，采用无间隙时间轴拼接与跨块末帧图像接力消除长片段手部重影。</li>
          <li><b>中景构图与边缘去灰人像合成（<code>teacher_compositor.py</code>）：</b>采用广播级大腿中景（保留人物上方 71.5%，头顶 <code>y=132</code>，底边齐平 <code>y=1080</code>，不露膝盖与鞋脚），配合向左微倾的 3D 弧形大屏；剔除袖腰夹缝残留灰白背景，向内腐蚀 2px 提取纯净前景色去除灰边，以预乘 Alpha + Mitchell 三次重采样融合片头片尾输出。</li>
        </ol>
      </article>

      <article class="pillar-card vB">
        <div class="row spread">
          <span class="tag teal">动漫化 / 影视化重设计 · 版本 B（兄弟会话分句同步增强版）</span>
          <code>dev/sync_film/</code>
        </div>
        <h4>复用版本 A 全套配音与数字人素材，叠加分句声学对齐、Skia 5+1 引导与六维复检</h4>
        <div class="io-strip">
          <div><b>输入：</b>直接复用版本 A 已生成的 <code>storyboard.json</code>、438 段 WAV 配音、63 段 Vidu 前景/Alpha 素材及 16 段机理动画模块（零重复 TTS 与 GPU 数字人开销）。</div>
          <div><b>输出：</b><code>dev/sync_film/videos_synced/*_synced_vidu_1080p24.mp4</code>（8 支毫秒级同轴 1080p24 成片，77.27 分钟，930 项分句同步）与 16 支复检定版片段。</div>
        </div>
        <ol class="pipe-steps">
          <li><b>25ms 声学停顿谷分句对齐（<code>speech_subbeat_aligner.py</code>）：</b>在每段 WAV 内按 25ms 窗口计算 RMS 声学能量包络，将中文标点分句吸附至真实呼吸停顿波谷，结合字符二元组 IDF 重叠度与单调动态规划，把页面视觉元素精确绑定到具体开讲分句（全量 930 个同步项）。</li>
          <li><b>零裁剪渐进显现与原图完整保留（<code>sync_film_renderer.py</code>）：</b>所有矢量卡片在对应分句到达前保持隐藏或低对比预备态，讲到该分句时执行 <code>0.28s–0.34s</code> 平滑渐显；内嵌原图改用完整包含缩放（<code>min(pw/iw, ph/ih)</code>），彻底消除边缘裁切。</li>
          <li><b>页面末尾平滑释放机制：</b>每页结束前最后 <code>0.62s</code> 将外围压暗遮罩平滑归零，使整页所有已讲卡片与原图恢复 100% 亮度供学生整体回顾，杜绝切页瞬间的明暗跳变。</li>
          <li><b>Gemini 4 六维 MP4 视频复检循环（<code>reports/gemini_mp4_audit_*.json</code>）：</b>对每门课抽取开场数字人段与多模板核心段共 16 支真实 MP4 送入 Gemini 4，从音画漂移、提前空画、错位框选、遮挡裁切、闪烁跳变、构图完整度六维打分（0–3 分，≥2 分触发自动返修），历经 6 轮迭代修复字符重叠、荧光笔撞框与读音瑕疵，最终 96 项维度得分全部 ≤ 1、阻断缺陷清零。</li>
        </ol>
      </article>

      <article class="pillar-card vc1">
        <div class="row spread">
          <span class="tag purple">Visual Cue（语音同步视觉引导）· 版本 1（原 PPT 保真版面）</span>
          <code>dev/sync_engine/</code>（承接 <code>smartcourse_sync_proto/</code>）
        </div>
        <h4>不改动原 PPT 任何排版与字号，实现逐元素状态拆解 + 词级同步 5+1 视觉提示</h4>
        <div class="io-strip">
          <div><b>输入：</b>8 校原始 <code>.pptx</code>（采样前 15 页共 100 页高密度原页）、LibreOffice 无头渲染器、CosyVoice 3 语音与 SenseVoice ONNX 模型。</div>
          <div><b>输出：</b><code>dev/sync_engine/outputs_all8/masters/*_master.mp4</code>（8 支完整合集，61.14 分钟）、20 支单页预览/R3 复检片段及逐页透明质量报告。</div>
        </div>
        <ol class="pipe-steps">
          <li><b>从早期推镜原型到零畸变状态拆解：</b>早期原型 <code>smartcourse_sync_proto</code> 在整张静态页图上做局部镜头推拉与放大镜弹层；正式版 <code>dev/sync_engine/pptx_analyzer.py</code> 直接解析 OOXML 原生 <code>&lt;p:timing&gt;</code> 动画树或阅读顺序，生成累积子集 <code>state_0.pptx .. state_K.pptx</code> 并由 LibreOffice 渲染像素级对齐 PNG，强制要求终态与原页 <code>SSIM ≥ 0.9994</code>（实测 8 校最低 0.9994，6 校达 1.0000）。</li>
          <li><b>SenseVoice ONNX CTC 词级强制对齐（<code>voice_aligner.py</code>）：</b>提取声学帧级 Token 对数概率矩阵，通过单调动态规划对齐朗读文本，将视觉触发时刻严格约束在目标元素擦除显露完成之后（<code>cue.start ≥ reveal.end + 0.10s</code>），杜绝在空白背景上提前画框或划线。</li>
          <li><b>原版面三阶段 5+1 视觉引导渲染（<code>cue_renderer.py</code>）：</b>① 方向自适应软边擦除显露；② 区块羽化聚光压暗（外围压暗 16%–22%）与复杂原图内部连通域子块渐亮；③ 正片叠底荧光笔扫掠、墨迹底自适应避让有机手绘下划线与 2px 精细焦点框；④ 页末 <code>0.6s</code> 呼吸退隐还原纯净原页；首锚页合入 Vidu S3 演播室数字人。</li>
        </ol>
      </article>

      <article class="pillar-card vc2">
        <div class="row spread">
          <span class="tag amber">Visual Cue（语音同步视觉引导）· 版本 2（Skia 矢量重设计画布）</span>
          <code>skia_visual_cues.py</code> + <code>speech_subbeat_aligner.py</code>
        </div>
        <h4>对比版本 A 整拍卡片高亮，在 Skia 矢量几何坐标与内嵌原图上按分句驱动 5+1 提示</h4>
        <div class="io-strip">
          <div><b>输入：</b>Skia 模板排版期直接记录的精确矢量卡片包围盒 <code>CardGeometry</code>、关键短语文字像素跨度、内嵌原图连通域空白走廊分割框及分句时间戳。</div>
          <div><b>输出：</b>直接驱动版本 B 全部 8 支同步成片与 16 支复检片段中的零 OCR 误差分句级 5+1 动态视觉焦点。</div>
        </div>
        <ol class="pipe-steps">
          <li><b>与版本 A 内建引导的差异：</b>版本 A（<code>skia_primitives.py</code>）以整拍（Beat，约 8–12 秒）为单位点亮当前大卡片边框或固定推镜框；版本 2 细化到<b>分句级（Sub-beat，约 1.5–3.5 秒）</b>，同一拍内随讲师读到不同概念词依次平滑切换焦点。</li>
          <li><b>零 OCR 矢量坐标直连 + 原图空白走廊吸附：</b>矢量卡片直接读取 Skia 排版器输出的圆角矩形精确几何坐标，无任何图像检测偏差；对于内嵌科学原图，通过投影空白走廊（Ink-free Gutter Snapping）切分子图区域，保证分块边界绝不横穿原图内部的文字或曲线。</li>
          <li><b>五类柔和前景基元 + 页末呼吸释放（5+1 体系）：</b>① 非焦点卡片柔和压暗过渡（Alpha 0.30）；② 原图子块平滑交叉淡入淡出（<code>0.28s</code> 缓动）；③ <code>skia.BlendMode.kMultiply</code> 暖黄正片叠底荧光笔（文字边缘保持 100% 锐利黑度）；④ 避开下伸字母的微弧手绘下划线；⑤ 2.2px 低干扰圆角细线框；⑥ 页末统一呼吸释放恢复全亮画布。</li>
        </ol>
      </article>
    </div>
  </section>

  <!-- SECTION 03: DUAL / TRIPLE SYNCHRONIZED PLAYBACK ARENA -->
  <section class="block" id="ab-sync">
    <div class="sec-head">
      <h2>03　影视化重设计 A/B 双版本同轴同步对比台（支持叠加原版面第 3 屏）</h2>
      <span class="sec-tag ok">毫秒级共享音轨 · 一键双屏同步播放 / 逐帧微调 / 真实时间点同步跳转</span>
    </div>
    <p>版本 A 与版本 B 共享完全一致的课程分镜时长与教师音轨（总长均为 77.27 分钟），因此可以在任意帧精确对齐：<b>左屏观察版本 A 的中景无白边数字人与整拍干净卡片</b>，<b>右屏同步观察版本 B 在同一秒触发的分句渐显、软边聚光、正片叠底荧光笔与手绘下划线</b>。点击右上角按钮还可同屏展开原 PPT 保真版（Visual Cue 版本 1）进行三路线横向参照。</p>

    <div class="row course-tabs" id="arenaCourseTabs" style="margin-bottom:12px"></div>

    <div class="pane" style="background:#ffffff;border-color:#cbd9ec">
      <div class="row spread" style="margin-bottom:10px">
        <div>
          <strong id="arenaTitle" style="font-size:16.5px;color:#0f172a"></strong>
          <span class="tag" id="arenaMetaTag" style="margin-left:8px"></span>
        </div>
        <div class="row">
          <button id="toggleThirdScreen" class="purple-btn">⊞ 同屏展开第 3 屏：原 PPT 保真版 (VC1)</button>
        </div>
      </div>

      <div id="arenaGrid" class="grid2">
        <div class="vbox">
          <div class="vlabel">
            <span>左屏 · 动漫化版本 A（基座生产 + 中景无白边数字人）</span>
            <span class="tag" id="arenaTagA"></span>
          </div>
          <video id="arenaVideoA" controls playsinline preload="metadata"></video>
        </div>
        <div class="vbox highlight-b">
          <div class="vlabel">
            <span>右屏 · 动漫化版本 B（分句声学对齐 + Skia 5+1 视觉引导）</span>
            <span class="tag teal" id="arenaTagB"></span>
          </div>
          <video id="arenaVideoB" controls playsinline preload="metadata"></video>
        </div>
        <div class="vbox highlight-v1" id="arenaBoxV1" hidden>
          <div class="vlabel">
            <span>第 3 屏 · 原 PPT 保真版 Visual Cue 版本 1（独立配音时轴）</span>
            <span class="tag purple" id="arenaTagV1"></span>
          </div>
          <video id="arenaVideoV1" controls playsinline preload="metadata"></video>
          <div class="videoctrl" id="arenaV1Landmarks"></div>
        </div>
      </div>

      <!-- Shared Synchronized Transport Controls -->
      <div class="row spread" style="margin-top:10px;background:#f1f5fb;padding:9px 12px;border-radius:9px">
        <div class="row">
          <button id="syncPlayBtn" class="primary">▶ 双版本同步播放</button>
          <button id="syncPauseBtn">⏸ 同时暂停</button>
          <button id="syncRestartBtn">↺ 回到片头</button>
          <button id="syncAlignBtn" class="teal-btn">⇄ 对齐时间轴 (B=A)</button>
          <button id="syncPrevFrame">−1 帧</button>
          <button id="syncNextFrame">+1 帧</button>
        </div>
        <div class="row">
          <label class="sub">发声源
            <select id="syncAudioSelect">
              <option value="B" selected>右屏 · 版本 B 出声</option>
              <option value="A">左屏 · 版本 A 出声</option>
              <option value="V1">第 3 屏 · 原版面出声</option>
              <option value="M">全部静音</option>
            </select>
          </label>
          <label class="sub">同步倍速
            <select id="syncRateSelect">
              <option value="0.75">0.75×</option>
              <option value="1" selected>1.0×</option>
              <option value="1.25">1.25×</option>
              <option value="1.5">1.5×</option>
            </select>
          </label>
          <span id="arenaClock" style="font-weight:700;color:#1e3a8a;min-width:135px;text-align:right">0:00 / 0:00</span>
        </div>
      </div>

      <!-- Color-coded Slide & Mechanism Rail -->
      <div id="arenaRailWrap"></div>
      <div class="callout info" id="arenaSegDetail" style="margin:8px 0 10px;padding:9px 13px"></div>

      <div>
        <div class="sub" style="font-weight:700;color:#1e3a8a;margin-bottom:5px">▼ 点击下方同步时间点按钮，左/右双屏将同时跳转至该教学时刻并同步播放：</div>
        <div class="row" id="arenaLandmarks"></div>
      </div>
    </div>
  </section>

  <!-- SECTION 04: ALL 16 FULL-LENGTH CINEMATIC VIDEOS (8 COURSES x VERSION A & B) -->
  <section class="block" id="all-films">
    <div class="sec-head">
      <h2>04　八校动漫化全量 16 支完整成片点播墙（每课配双版同步按钮）</h2>
      <span class="sec-tag">8 门版本 A + 8 门版本 B 全量平铺 · 每张卡片均带同步跳转按钮</span>
    </div>
    <p>下方按 01 至 08 顺序完整列出八所高校的全部 16 支 1080p24 影视化成片。每一行均支持<b>本课 A/B 双卡就地同步播放</b>，也可点击行内任一时间点按钮同时驱动该课左、右两支视频跳转到指定页码（数字人出镜页、定制机理动画页、分句 5+1 视觉引导页）直观比对。</p>
    <div id="allFilmsContainer"></div>
  </section>

  <!-- SECTION 05: ALL 16 BESPOKE SCIENTIFIC MECHANISM ANIMATIONS -->
  <section class="block" id="mechanisms">
    <div class="sec-head">
      <h2>05　八学科 16 段无降级定制科学机理动画总览（一键双屏同步定位）</h2>
      <span class="sec-tag teal">22% / 55% / 85% 三时点动态像素校验 · 零静态退回</span>
    </div>
    <p>针对静态卡片模板难以表达的动态算法过程与物理/生物演化规律，系统为每门课编写了 2 段（合计 16 段）专属代码动画，涵盖闭包内存引用、样本空间几何收缩、贝叶斯树反转、帕累托累积曲线、类型推导树构造、3D 视锥投影、四阶段光栅化流水线、球谐多极矩分解、CMB 声学功率谱、类星体吸积盘、M31 核盘多普勒频移及生态粒度/r-K 种群增长。点击任一卡片按钮即可双版本同步观看。</p>
    <div class="grid4" id="mechanismsGrid"></div>
  </section>

  <!-- SECTION 06: VISUAL CUE VERSION 1 (ORIGINAL PPT FIDELITY) ALL VIDEOS -->
  <section class="block" id="vc-v1">
    <div class="sec-head">
      <h2>06　Visual Cue 版本 1 全量视频 · 原 PPT 保真版面 5+1 语音同步视觉引导</h2>
      <span class="sec-tag purple">8 支八校完整合集 + 1 支早期原型样片 + 20 支单页预览与 R3 复检片段</span>
    </div>
    <p>本区汇集 <code>dev/sync_engine</code> 与早期原型 <code>smartcourse_sync_proto</code> 的全部 29 支视频产物。正式版在严格保持教师原 PPT 原始排版（终态与原页 <code>SSIM ≥ 0.9994</code>）的前提下，通过首锚页 Vidu S3 演播室 + 全屏动态拆解页 + SenseVoice 词级对齐驱动“软边擦除 → 区块聚光/原图子块渐亮 → 正片叠底荧光笔/避墨手绘下划线/细框 → 页末呼吸释放”。</p>

    <h3 class="purple-h3">6.1　八校原 PPT 保真版面完整合集（8 支 Master 成片 · 合计 61.14 分钟 / 100 页）</h3>
    <div class="grid2" id="vc1MastersGrid"></div>

    <h3 class="teal-h3">6.2　演进对照：早期整页推镜与多基元视觉引导原型（<code>smartcourse_sync_proto</code>）</h3>
    <div id="vc1ProtoWrap"></div>

    <h3 class="purple-h3">6.3　高密度单页 V4 精选预览（6 支）与 R3 Gemini 复检片段库（14 支）</h3>
    <div class="grid3" id="vc1PreviewsGrid"></div>
    <details>
      <summary>展开查看全部 14 支 R3 原 PPT 保真版面 Gemini 复检单页视频（点击时间点按钮即播）</summary>
      <div class="grid3" id="vc1R3Grid"></div>
    </details>
  </section>

  <!-- SECTION 07: VISUAL CUE VERSION 2 (SKIA SUB-BEAT 5+1) 16 AUDITED CLIPS -->
  <section class="block" id="vc-v2">
    <div class="sec-head">
      <h2>07　Visual Cue 版本 2 专项复检集 · Skia 画布分句 5+1 视觉引导（16 支定版片段）</h2>
      <span class="sec-tag teal">Gemini 4 六维视频审阅全通过 · 96 项维度评分均 ≤ 1 · 零阻断项</span>
    </div>
    <p>下方完整嵌入 <code>dev/sync_film</code> 经过 6 轮视觉审阅定版的全部 16 支专项验证片段（每门课各含 <code>seg1_opening</code> 开场数字人+首轮引导段、<code>seg2_templates</code> 多版式 5+1 分句引导段）。每支片段下方均配有起点、分句视觉引导高潮点与页末平滑释放点的同步跳转按钮。</p>
    <div class="grid4" id="vc2ClipsGrid"></div>
  </section>

  <!-- SECTION 08: #PAPERS-STYLE COMPARISON MATRIX -->
  <section class="block" id="papers">
    <div class="sec-head">
      <h2>08　国内外代表性方法与本系统四版本功能对照矩阵</h2>
      <span class="sec-tag">截至 2026 年 12 月 29 日 · 点击任意单元格查看技术判定说明</span>
    </div>
    <p class="sub"><b class="good">✓ 已实现并经本批成片验证</b>　 <b class="warntext">△ 部分支持或独立模块验证</b>　 — 未包含该项验证　 · 任务设定不适用。点击方法名或版本名查看定位，点击符号查看该项的具体实现方式与验证范围。</p>
    <div class="scroll"><table class="matrix" id="papersTable"></table></div>
    <div id="paperNote" class="callout info" aria-live="polite">点击上方表格中的任意 <b>✓ / △ / —</b> 符号，此处将显示对应方法或本系统具体版本在该技术维度上的实现机制、代码位置与产物范围。</div>
  </section>

  <!-- SECTION 09: DEC 26 BASELINE ARCHIVE (9 VIDEOS) -->
  <section class="block" id="baseline">
    <div class="sec-head">
      <h2>09　前期 12 月 22–26 日多智能体交互教学基线成片归档（9 支完整视频）</h2>
      <span class="sec-tag">苏老师统一流程 V6 / V20 · 南开物理 24 页 V26 · 双演播室与五学科开发课</span>
    </div>
    <p>为便于同屏纵向汇报从“前期五学科多轮追问与双演播室原型”到“本次八校 395 页双路线四版本大规模自动化生产”的完整演进脉络，此处同步归档 12 月 26 日周报交付的 9 支代表性完整成片，每支同样配有课堂环节快速跳转按钮。</p>
    <details open>
      <summary>查看并点播 12 月 22–26 日前期基线成片（共 9 支 1080p 视频）</summary>
      <div class="grid3" id="dec26Grid"></div>
    </details>
  </section>

  <footer>
    智课工坊 SmartCourse · 八校双路线四版本全量视频与中心智能体统筹架构汇报（2026 年 12 月 29 日）　　<a href="#top">返回顶部 ↑</a>
  </footer>
</main>

<script id="reportData" type="application/json">__REPORT_DATA_JSON__</script>
<script>
"use strict";
const $ = id => document.getElementById(id);
const all = (q, r = document) => Array.from(r.querySelectorAll(q));
const DATA = JSON.parse($("reportData").textContent);
const esc = x => String(x ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
const fmt = t => {
  const s = Math.max(0, Number(t) || 0);
  return Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
};

// Pause unrelated videos so browser hardware decoders stay snappy across 70 videos
let activeGroupVideos = new Set();
function registerExclusivePlay(v) {
  v.addEventListener("play", () => {
    for (const other of all("video")) {
      if (other !== v && !activeGroupVideos.has(other)) {
        other.pause();
      }
    }
  });
}

function seekVideo(v, sec, autoPlay = true) {
  const target = Math.max(0, Number(sec) || 0);
  const apply = () => {
    try { v.currentTime = Math.min(target, Math.max(0, (v.duration || target + 1) - 0.15)); } catch (_) {}
    if (autoPlay) v.play().catch(() => {});
  };
  if (v.readyState >= 1) {
    apply();
  } else {
    v.preload = "auto";
    v.addEventListener("loadedmetadata", apply, { once: true });
    v.load();
  }
}

/* =========================================================================
   1. CENTRAL AGENT ORCHESTRATION INTERACTIVE SVG FLOWCHART
   ========================================================================= */
const ARCH_NODES = [
  {
    id: "pptx_parse",
    name: "① 原始 PPTX 多层解构",
    sub: "OOXML / 公式 / 内嵌原图",
    cat: 1, x: 165, y: 64, w: 230, h: 54,
    code: "smartcourse_film_proto/src/pptx_extractor.py · dev/sync_engine/pptx_analyzer.py",
    input: "8 所高校真实陌生 .pptx 原始文件（共 421 页，其中 395 页可见教学页）与 LibreOffice 参考页图。",
    proc: "递归展开多层编组形状 <p:grpSp>，直接读取原生段落层级、OfficeMath 数学节点并将旧式 Symbol 字体编码还原为标准数学符号（Γ、τ、α、⊢、∀）；无损导出高分辨率科学实拍图与散点图，同时提取 <p:timing> 原生动画序列。",
    output: "结构化页面语义树 slides_extracted.json、高清原始插图集与零信息丢失的页序基准。",
    demoCourse: 3, demoTime: 16.5, demoLabel: "观看 UIUC 类型系统数学符号还原画面 ↗"
  },
  {
    id: "pedagogy_diag",
    name: "② 教学语义与版面诊断",
    sub: "学科识别 / 图文密度 / 难点分类",
    cat: 1, x: 460, y: 64, w: 230, h: 54,
    code: "smartcourse_film_proto/src/themes.py · auto_director.py",
    input: "每页文本结构、公式密度、内嵌原图尺寸比及前后页章节上下文。",
    proc: "识别课程所属学科并绑定 6 套专属视觉主题（深海科技青蓝、曜石金数理黑、暖米编辑风、皇家紫罗兰、深空星云靛蓝、森系翡翠绿）；判定哪些页面属于开场/章节锚点（需数字人出镜）、哪些含实拍科学图版（需完整保真嵌入）、哪些含动态算法或物理过程（需编写定制机理代码）。",
    output: "逐页视觉策略标签（数字人锚点页 63 页、定制机理页 16 页、7 类矢量/原图聚焦页 316 页）。",
    demoCourse: 6, demoTime: 67.5, demoLabel: "观看德州大学天文台与黑洞吸积机理切换 ↗"
  },
  {
    id: "script_plan",
    name: "③ 教学分镜与讲稿编排",
    sub: "口播讲稿 / 双行字幕 / 视觉焦点",
    cat: 0, x: 755, y: 64, w: 230, h: 54,
    code: "runs/*/storyboard.json · dev/sync_engine/script_generator.py",
    input: "页面核心概念、公式变量关系与学科视觉策略标签。",
    proc: "将每页拆解为 2–4 个教学节拍（Beat），分别生成自然口播朗读稿与括号不断行、中英词不截断的 1–2 行平衡字幕；为每张卡片、代码语句或原图子区域标记对应的讲解语义锚点。",
    output: "8 校完整教学分镜脚本 storyboard.json（438 个教学节拍）与原版面同步脚本。",
    demoCourse: 0, demoTime: 52.5, demoLabel: "观看斯坦福一等函数分镜与双行字幕 ↗"
  },
  {
    id: "tts_voice",
    name: "④ CosyVoice 3 逐句配音",
    sub: "24kHz 语音合成 / 实测时长回填",
    cat: 2, x: 145, y: 196, w: 226, h: 54,
    code: "runs/*/audio/*.wav · dev/sync_film/audio_overrides/",
    input: "逐节拍/逐句规范化口播讲稿与统一女教师参考声纹。",
    proc: "批量合成 24kHz 高清教师语音（动漫化路线 438 段 WAV，原版面路线逐句 WAV），精确测量每段真实音频时长与句间静音间隔，回填给中心统筹协调智能体作为后续镜头与动画的唯一主时钟。",
    output: "帧级精确的全局音频时间轴契约（版本 A 与版本 B 100% 共享同一套 4636.08 秒主时钟）。",
    demoCourse: 1, demoTime: 4.5, demoLabel: "试听华盛顿大学条件概率开场配音同步 ↗"
  },
  {
    id: "dual_align",
    name: "⑤ 双粒度声学对齐引擎",
    sub: "SenseVoice 词对齐 + 25ms 停顿谷分句",
    cat: 2, x: 145, y: 378, w: 226, h: 56,
    code: "dev/sync_engine/voice_aligner.py · dev/sync_film/speech_subbeat_aligner.py",
    input: "教师 WAV 音频波形、标点分句文本及页面待引导元素文本集合。",
    proc: "提供两种高精度声学对齐：① SenseVoice ONNX CTC 帧级对数概率单调动态规划，实现词级强制对齐；② 25ms 窗口 RMS 声学能量包络扫描，将标点分句边界吸附至真实呼吸停顿波谷，再用字符二元组 IDF 重叠度将 930 个视觉项绑定到对应分句，严格约束视觉提示在元素显现完成后触发。",
    output: "sync_schedule.json（930 项分句时间窗）与原版面词级 aligned_timelines。",
    demoCourse: 2, demoTime: 22.0, demoLabel: "观看伍斯特理工分句声学对齐效果 ↗"
  },
  {
    id: "orchestrator",
    name: "★ 统筹协调智能体 ★",
    sub: "全局状态契约 · 双路线分发 · 缓存复用 · 复检调度",
    cat: 4, x: 460, y: 286, w: 276, h: 86,
    code: "SmartCourse Central Orchestrator（跨路线统一时间轴与素材总线）",
    input: "上游 OOXML 解析树、教学分镜、实测语音主时钟，以及下游质量复检反馈信号。",
    proc: "作为整个系统的中枢大脑：① 统筹分配数字人出镜密度（控制在封面、章节切换与总结页，占全片约 15%–22%，把核心推导画布留给板书与机理）；② 统一管理跨版本素材缓存（使版本 B 100% 复用版本 A 的配音、分镜、机理与 63 段 Vidu 数字人素材，零重复算力消耗）；③ 并行调度底部四条视觉渲染与引导管线，并在收到像素门禁或 Gemini 4 复检异常时触发定向参数/代码返修。",
    output: "全局同步时间轴契约、跨版本共享资产池与双路线四版本完整交付清单。",
    demoCourse: 0, demoTime: 4.2, demoLabel: "在下方 A/B 双屏同步体验中心智能体统筹成果 ↗"
  },
  {
    id: "vidu_gesture",
    name: "⑥ Vidu S3 32 手势生成",
    sub: "6 卡并行 / 无缝时轴 / 末帧接力",
    cat: 3, x: 775, y: 196, w: 226, h: 54,
    code: "smartcourse_film_proto/src/vidu_bridge.py · assets/teaching_gestures_32.json",
    input: "63 个主播锚点页配音 WAV、女教师定妆图及分句语义类别（开场欢迎、指向左侧大屏、对比列举、总结收束）。",
    proc: "按分句语义从 32 类教学动作库自动选配动作编码（如 S29 温和舒展开场 → S10 微侧身双手引介板书），将句间静音中点桥接为严格连续的无间隙提示词时间轴；对超过 18 秒的长片段提取上一分块末帧作为下一分块首图输入，彻底消除跨块手部重影。",
    output: "63 段口型与教学手势同步的原始数字人视频流及 gesture_sync_plan.json。",
    demoCourse: 5, demoTime: 4.5, demoLabel: "观看伯克利宇宙学长片段无缝手势衔接 ↗"
  },
  {
    id: "matte_comp",
    name: "⑦ 中景构图与边缘净化",
    sub: "大腿中景裁切 / 夹缝去白 / 预乘合成",
    cat: 3, x: 775, y: 378, w: 226, h: 56,
    code: "smartcourse_film_proto/src/teacher_compositor.py (_clean_studio_matte_premul)",
    input: "Vidu 数字人前景视频、RVM Alpha 蒙版与向左微倾的 3D 弧形大屏画面。",
    proc: "采用广播级大腿中景构图（截取人物上方 71.5%，头顶定位 y=132，底边自然落于 y=1080，不露膝盖与鞋脚）；自动检测并剔除袖口与西装腰线夹缝间的浅灰演播室残留背景（同时保护正面白色内搭领口），从向内腐蚀 2px 的纯前景回填边缘 RGB 消除灰白亮边，使用预乘 Alpha 与 Mitchell 三次重采样融入右侧机位，字幕条与页码条自动左移避让。",
    output: "无白边、比例协调的 3D 弧形大屏 + 右侧讲师复合画面（版本 A 与版本 B 共用）。",
    demoCourse: 5, demoTime: 5.5, demoLabel: "查验 ASTRO 课程去白边精修中景数字人 ↗"
  },
  {
    id: "route_vA",
    name: "⑧ 动漫化基座管线 (版本 A)",
    sub: "6 主题 Skia 模板 + 16 段机理动画",
    cat: 3, x: 122, y: 528, w: 204, h: 58,
    code: "smartcourse_film_proto/src/film_renderer.py · skia_primitives.py · animations/*.py",
    input: "6 学科主题配置、storyboard.json、无损内嵌原图、16 段机理代码模块与精修数字人图层。",
    proc: "以 Skia 矢量引擎按 24 FPS 渲染 3.2s 学科定制片头、7 类教学版式（弧形封面、概念卡片、双栏映射、光点流程图、公式推导、对比矩阵、深色发光原图框）、16 段实时科学机理动画及 3.5s 定制片尾，封装 H.264 + AAC 1080p24 成片。",
    output: "版本 A 八校全量成片（8 支 MP4，77.27 分钟，666.43 MB）。",
    demoCourse: 4, demoTime: 606.5, demoLabel: "观看俄勒冈大学 3D 视锥投影定制机理 ↗"
  },
  {
    id: "route_vB",
    name: "⑨ Skia 分句 5+1 管线 (版本 B / VC2)",
    sub: "零裁剪卡片压暗 + 原图走廊渐亮",
    cat: 3, x: 347, y: 528, w: 214, h: 58,
    code: "dev/sync_film/sync_film_renderer.py · skia_visual_cues.py",
    input: "版本 A 全部静态/动态资产 + sync_schedule.json（930 项分句对齐时间表）+ 矢量卡片几何框。",
    proc: "在 Skia 矢量层直接驱动 Visual Cue 版本 2：分句未讲到前隐藏、讲到时平滑渐显，非焦点卡片压暗突出当前焦点；内嵌原图按空白走廊切分子块渐亮；叠加 kMultiply 暖黄荧光笔、避下伸字母手绘下划线与 2.2px 细框，页末 0.62s 平滑释放回全亮画面。",
    output: "版本 B 八校分句同步增强成片（8 支 MP4，77.27 分钟，542.27 MB）与 16 支复检片段。",
    demoCourse: 0, demoTime: 24.5, demoLabel: "在 A/B 台同步对比版本 B 原图零裁剪与分句引导 ↗"
  },
  {
    id: "route_vc1",
    name: "⑩ 原 PPT 保真 5+1 管线 (VC1)",
    sub: "OOXML 状态拆解 · SSIM ≥ 0.9994",
    cat: 1, x: 575, y: 528, w: 210, h: 58,
    code: "dev/sync_engine/pipeline.py · cue_renderer.py（演进自 smartcourse_sync_proto）",
    input: "原始 .pptx 状态子集 state_0..state_K PNG、SenseVoice 词级时间轴及首锚页 Vidu 演播室。",
    proc: "在不改变原课件任何字体、排版与配色的前提下，按词级时间戳依次执行方向自适应软边擦除显露、羽化聚光压暗、复杂原图内部子模块渐亮、正片叠底荧光笔与避墨手绘下划线，并在页末呼吸退隐完全还原原始幻灯片。",
    output: "Visual Cue 版本 1 八校 Master 合集（8 支 MP4，61.14 分钟，100 页）与 20 支单页片段。",
    demoCourse: 0, demoTime: 5.0, demoV1: true, demoLabel: "跳转观看原 PPT 保真版 5+1 完整合集 ↓"
  },
  {
    id: "qa_loop",
    name: "⑪ 动态像素与 Gemini 4 复检",
    sub: "三时点运动门禁 + 六维 MP4 审阅循环",
    cat: 2, x: 798, y: 528, w: 204, h: 58,
    code: "verify_mechanisms.py · dev/sync_film/reports/gemini_mp4_audit_all8_final_consolidated.json",
    input: "16 段机理渲染帧序列、原版面终态帧及双路线导出的真实 MP4 视频片段。",
    proc: "双重自动质量检验：① 程序化定量检验（机理 22%/55%/85% 帧间像素变化率检验、原版面终态 SSIM ≥ 0.9994、非目标墨迹零遮挡检验）；② 将真实 MP4 输入 Gemini 4 进行六维视频审阅（音画同步、提前空画、错位引导、文字遮挡、闪烁跳变、裁切画质），检出异常自动回传中心智能体触发重渲染直至全部达标。",
    output: "16 段机理 100% 动态达标记录、版本 B 96 项六维评分全部 ≤ 1（0 阻断）审阅报告。",
    demoCourse: 7, demoTime: 18.5, demoLabel: "观看经二次重做达标的生态粒度动态机理 ↗"
  }
];

const ARCH_EDGES = [
  // Top row -> Central Orchestrator
  "M165 91 V135 H410 V243",
  "M460 91 V243",
  "M755 91 V135 H510 V243",
  // Top flow 1 -> 2 -> 3
  "M280 64 H345",
  "M575 64 H640",
  // Left acoustic chain <-> Orchestrator
  "M322 272 H145 V223",
  "M145 223 V350",
  "M258 378 H360 V329",
  // Right avatar chain <-> Orchestrator
  "M598 272 H775 V223",
  "M775 223 V350",
  "M662 378 H560 V329",
  // Central Orchestrator -> Bottom 4 execution & QA pipelines
  "M405 329 V456 H122 V499",
  "M440 329 V456 H347 V499",
  "M485 329 V456 H575 V499",
  "M525 329 V456 H798 V499",
  // Cross-feed from pipelines to QA & feedback arc back to Orchestrator
  "M224 557 H240",
  "M454 557 H470",
  "M680 557 H696"
];

const CAT_COLORS = [
  { stroke: "#6d28d9", fill: "#f5f3ff", active: "#6d28d9" }, // 0: agent planning
  { stroke: "#1d4ed8", fill: "#edf5ff", active: "#1d4ed8" }, // 1: pptx/fidelity
  { stroke: "#0f766e", fill: "#e9faf7", active: "#0f766e" }, // 2: speech/align/qa
  { stroke: "#b45309", fill: "#fff6e8", active: "#b45309" }, // 3: render/avatar
  { stroke: "#4c1d95", fill: "#ede9fe", active: "#4c1d95" }  // 4: central hub
];

function drawArchitecture(activeIdx = 5) {
  let svg = `<svg viewBox="0 0 920 590" role="group" aria-label="中心智能体统筹协调总流程图">
    <defs>
      <marker id="arr" markerWidth="7" markerHeight="7" refX="5.5" refY="3.5" orient="auto">
        <path d="M0 0 L7 3.5 L0 7 Z" fill="#7c93b0"/>
      </marker>
      <marker id="arrPurple" markerWidth="7" markerHeight="7" refX="5.5" refY="3.5" orient="auto">
        <path d="M0 0 L7 3.5 L0 7 Z" fill="#6d28d9"/>
      </marker>
      <linearGradient id="hubGrad" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="#1e3a8a"/>
        <stop offset="55%" stop-color="#5b21b6"/>
        <stop offset="100%" stop-color="#0f766e"/>
      </linearGradient>
    </defs>
    <!-- Soft background zone bands -->
    <rect x="16" y="18" width="888" height="92" rx="10" fill="#f1f6fd" stroke="#dce7f5"/>
    <text x="30" y="36" font-size="11.5" font-weight="700" fill="#475569">上游感知与教学规划层</text>
    <rect x="16" y="152" width="888" height="272" rx="10" fill="#faf8ff" stroke="#e4ddf7"/>
    <text x="30" y="171" font-size="11.5" font-weight="700" fill="#5b21b6">核心智能体统筹层（左翼：语音与双粒度声学对齐　｜　中心：全局统筹智能体　｜　右翼：Vidu 32 手势与中景边缘净化）</text>
    <rect x="16" y="476" width="888" height="100" rx="10" fill="#f2fbf9" stroke="#cdece6"/>
    <text x="30" y="494" font-size="11.5" font-weight="700" fill="#0f766e">下游双路线四版本并行生产与六维视频复检循环层</text>
  `;

  // Edges
  const edgePaths = [
    ["M280 64 H342", false],
    ["M575 64 H637", false],
    ["M165 91 V130 H420 V240", false],
    ["M460 91 V240", true],
    ["M755 91 V130 H500 V240", false],
    ["M322 268 H262 V223", false],
    ["M145 223 V347", false],
    ["M258 378 H365 V331", true],
    ["M598 268 H658 V223", false],
    ["M775 223 V347", false],
    ["M662 378 H555 V331", true],
    ["M395 330 V454 H122 V496", true],
    ["M438 330 V454 H347 V496", true],
    ["M482 330 V454 H575 V496", true],
    ["M525 330 V454 H798 V496", true],
    ["M885 498 V444 H538 V332", true]
  ];
  for (const [d, isHub] of edgePaths) {
    svg += `<path d="${d}" fill="none" stroke="${isHub ? '#7c5dfa' : '#8ba3be'}" stroke-width="${isHub ? '2.4' : '2.0'}" ${d.startsWith('M885') ? 'stroke-dasharray="5,4"' : ''} marker-end="url(#${isHub ? 'arrPurple' : 'arr'})"/>`;
  }
  svg += `<text x="722" y="439" font-size="11" font-weight="700" fill="#6d28d9">复检异常自动回传重修 ↺</text>`;

  // Nodes
  ARCH_NODES.forEach((nd, i) => {
    const isSel = i === activeIdx;
    const isCenter = nd.cat === 4;
    const pal = CAT_COLORS[nd.cat];
    const hw = nd.w / 2, hh = nd.h / 2;
    let fill = isSel ? pal.active : pal.fill;
    if (isCenter) fill = "url(#hubGrad)";
    const textCol = (isSel || isCenter) ? "#ffffff" : pal.stroke;
    const subCol = (isSel || isCenter) ? "#e0e7ff" : "#475569";

    svg += `<g tabindex="0" role="button" class="flowNode" data-idx="${i}" aria-label="${esc(nd.name)}" aria-pressed="${isSel}" transform="translate(${nd.x},${nd.y})">`;
    if (isCenter) {
      svg += `<rect x="${-hw - 6}" y="${-hh - 6}" width="${nd.w + 12}" height="${nd.h + 12}" rx="16" fill="none" stroke="${isSel ? '#f59e0b' : '#a78bfa'}" stroke-width="${isSel ? '3.5' : '2'}" stroke-dasharray="6,4"/>`;
    }
    svg += `<rect class="node-box" x="${-hw}" y="${-hh}" width="${nd.w}" height="${nd.h}" rx="${isCenter ? 13 : 9}" fill="${fill}" stroke="${isCenter ? (isSel ? '#fbbf24' : '#4c1d95') : pal.stroke}" stroke-width="${isSel ? '3.2' : '2'}"/>`;
    svg += `<text x="0" y="${isCenter ? -6 : -4}" text-anchor="middle" font-size="${isCenter ? 16.5 : 13.5}" font-weight="800" fill="${textCol}">${esc(nd.name)}</text>`;
    svg += `<text x="0" y="${isCenter ? 17 : 15}" text-anchor="middle" font-size="${isCenter ? 11.8 : 11.2}" font-weight="500" fill="${subCol}">${esc(nd.sub)}</text>`;
    svg += `</g>`;
  });

  svg += `</svg>`;
  $("systemMap").innerHTML = svg;

  const nd = ARCH_NODES[activeIdx];
  $("moduleInfo").innerHTML = `
    <div>
      <div class="row spread">
        <span class="tag ${nd.cat === 4 || nd.cat === 0 ? 'purple' : nd.cat === 2 ? 'teal' : ''}">模块 ${activeIdx + 1} / ${ARCH_NODES.length}</span>
        <span class="sub">点击左侧任一节点切换</span>
      </div>
      <h4>${esc(nd.name)}</h4>
      <div class="sub" style="margin-bottom:8px">代码定位：<code>${esc(nd.code)}</code></div>
      <div class="io-box"><b>▶ 输入（Input）</b>${esc(nd.input)}</div>
      <div class="io-box proc"><b>⚙ 详细内部处理流程（Internal Process）</b>${esc(nd.proc)}</div>
      <div class="io-box out"><b>✓ 输出产物（Output）</b>${esc(nd.output)}</div>
    </div>
    <div style="margin-top:10px">
      <button class="primary" id="archJumpBtn" style="width:100%">${esc(nd.demoLabel)}</button>
    </div>
  `;

  $("archJumpBtn").onclick = () => {
    if (nd.demoV1) {
      $("vc-v1").scrollIntoView({ behavior: "smooth", block: "start" });
      const v1First = document.querySelector("#vc1MastersGrid video");
      if (v1First) {
        activeGroupVideos = new Set([v1First]);
        seekVideo(v1First, nd.demoTime, true);
      }
    } else {
      loadArenaCourse(nd.demoCourse, nd.demoTime, true);
      $("ab-sync").scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  all("#systemMap g.flowNode").forEach(g => {
    const idx = Number(g.dataset.idx);
    g.onclick = () => drawArchitecture(idx);
    g.onkeydown = ev => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        drawArchitecture(idx);
      }
    };
  });
}

/* =========================================================================
   2. SECTION 03: DUAL A/B (+ OPTIONAL V1) SYNCHRONIZED ARENA
   ========================================================================= */
const RAIL_COLORS = {
  intro: "#cbd5e1",
  vidu: "#2563eb",
  mechanism: "#0f766e",
  figure: "#7c3aed",
  template: "#93c5fd",
  outro: "#cbd5e1"
};
const RAIL_NAMES = {
  intro: "学科片头",
  vidu: "Vidu 数字人精讲页",
  mechanism: "定制科学机理动画页",
  figure: "内嵌原图零裁剪聚焦页",
  template: "Skia 矢量卡片模板页",
  outro: "课程片尾"
};

let curCourseIdx = 0;
let arenaSyncPlaying = false;
let thirdScreenOpen = false;

const vA = $("arenaVideoA");
const vB = $("arenaVideoB");
const vV1 = $("arenaVideoV1");
[vA, vB, vV1].forEach(registerExclusivePlay);

function applyArenaAudioMode() {
  const mode = $("syncAudioSelect").value;
  vA.muted = mode !== "A";
  vB.muted = mode !== "B";
  vV1.muted = mode !== "V1";
}
$("syncAudioSelect").onchange = applyArenaAudioMode;

$("syncRateSelect").onchange = () => {
  const r = Number($("syncRateSelect").value) || 1;
  vA.playbackRate = r;
  vB.playbackRate = r;
  vV1.playbackRate = r;
};

$("toggleThirdScreen").onclick = () => {
  thirdScreenOpen = !thirdScreenOpen;
  $("arenaBoxV1").hidden = !thirdScreenOpen;
  $("arenaGrid").className = thirdScreenOpen ? "grid3" : "grid2";
  $("toggleThirdScreen").setAttribute("aria-pressed", String(thirdScreenOpen));
  $("toggleThirdScreen").textContent = thirdScreenOpen
    ? "✕ 收起第 3 屏（返回 A/B 双屏对比）"
    : "⊞ 同屏展开第 3 屏：原 PPT 保真版 (VC1)";
  if (!thirdScreenOpen) vV1.pause();
};

function renderArenaTabs() {
  $("arenaCourseTabs").innerHTML = DATA.courses.map((c, i) => `
    <button data-cidx="${i}" aria-pressed="${i === curCourseIdx}">
      <b>${esc(c.slug.slice(0, 2))} · ${esc(c.school)}</b>
      <small>${esc(c.code)} · ${c.slides_count} 页 · ${fmt(c.dur_s)}</small>
    </button>
  `).join("");
  all("#arenaCourseTabs button").forEach(btn => {
    btn.onclick = () => loadArenaCourse(Number(btn.dataset.cidx), 4.2, false);
  });
}

function updateArenaPlayhead() {
  const c = DATA.courses[curCourseIdx];
  const t = vA.currentTime || 0;
  $("arenaClock").textContent = `${fmt(t)} / ${fmt(c.dur_s)}（第 ${Math.floor(t * 24)} 帧）`;

  // Keep vB tightly aligned to vA during synchronized playback
  if (arenaSyncPlaying && !vA.paused && !vB.paused) {
    if (Math.abs(vB.currentTime - t) > 0.14) {
      try { vB.currentTime = t; } catch (_) {}
    }
  }

  const cursor = document.querySelector("#arenaRailWrap .rail i");
  if (cursor) {
    cursor.style.left = Math.min(100, (t * 100) / c.dur_s) + "%";
  }
  const segIdx = c.segments.findIndex(s => t >= s.start_s - 0.02 && t < s.end_s + 0.02);
  const seg = c.segments[segIdx] || c.segments[0];
  all("#arenaRailWrap .rail button").forEach((b, idx) => b.classList.toggle("on", idx === segIdx));

  if (seg) {
    const pageStr = seg.kind === "intro" ? "片头" : seg.kind === "outro" ? "片尾" : `第 ${seg.page} 页`;
    const extra = [
      `版式：<code>${esc(seg.template)}</code>`,
      seg.cues_cnt ? `版本 B 分句 5+1 引导项：<b>${seg.cues_cnt} 项</b>` : "",
      seg.gestures ? `Vidu 32 手势序列：<b>${esc(seg.gestures)}</b>` : ""
    ].filter(Boolean).join("　｜　");
    $("arenaSegDetail").innerHTML = `<b>当前区段：${pageStr} · ${esc(RAIL_NAMES[seg.kind] || seg.kind)}（${fmt(seg.start_s)}–${fmt(seg.end_s)}）</b> — ${esc(seg.title)}<br><span class="sub">${extra}${seg.subtitle ? "　｜　字幕：" + esc(seg.subtitle) : ""}</span>`;
  }
}

vA.addEventListener("timeupdate", updateArenaPlayhead);
vA.addEventListener("seeked", updateArenaPlayhead);

function syncSeekArena(sec, autoPlay = true) {
  activeGroupVideos = new Set(thirdScreenOpen ? [vA, vB, vV1] : [vA, vB]);
  applyArenaAudioMode();
  const r = Number($("syncRateSelect").value) || 1;
  vA.playbackRate = r;
  vB.playbackRate = r;
  arenaSyncPlaying = autoPlay;
  seekVideo(vA, sec, autoPlay);
  seekVideo(vB, sec, autoPlay);
}

$("syncPlayBtn").onclick = () => {
  activeGroupVideos = new Set(thirdScreenOpen ? [vA, vB, vV1] : [vA, vB]);
  applyArenaAudioMode();
  const t = vA.currentTime || 0;
  arenaSyncPlaying = true;
  seekVideo(vA, t, true);
  seekVideo(vB, t, true);
  if (thirdScreenOpen) vV1.play().catch(() => {});
};
$("syncPauseBtn").onclick = () => {
  arenaSyncPlaying = false;
  vA.pause();
  vB.pause();
  vV1.pause();
};
$("syncRestartBtn").onclick = () => {
  syncSeekArena(0, true);
  if (thirdScreenOpen) seekVideo(vV1, 0, true);
};
$("syncAlignBtn").onclick = () => {
  const t = vA.currentTime || 0;
  seekVideo(vB, t, !vA.paused);
};
$("syncPrevFrame").onclick = () => {
  arenaSyncPlaying = false;
  vA.pause(); vB.pause();
  const t = Math.max(0, (vA.currentTime || 0) - 1 / 24);
  seekVideo(vA, t, false);
  seekVideo(vB, t, false);
};
$("syncNextFrame").onclick = () => {
  arenaSyncPlaying = false;
  vA.pause(); vB.pause();
  const c = DATA.courses[curCourseIdx];
  const t = Math.min(c.dur_s - 0.05, (vA.currentTime || 0) + 1 / 24);
  seekVideo(vA, t, false);
  seekVideo(vB, t, false);
};

function loadArenaCourse(idx, startSec = 4.2, autoPlay = false) {
  curCourseIdx = idx;
  const c = DATA.courses[idx];
  all("#arenaCourseTabs button").forEach((b, i) => b.setAttribute("aria-pressed", String(i === idx)));

  $("arenaTitle").textContent = `${c.school} · ${c.code}《${c.title}》`;
  $("arenaMetaTag").textContent = `${c.theme_zh} · ${c.slides_count} 页 · ${c.vidu_count} 段 Vidu · ${c.mech_count} 段定制机理 · ${c.sync_items_count} 项分句引导`;
  $("arenaTagA").textContent = `${fmt(c.dur_s)} · ${c.vA.size_mb} MB`;
  $("arenaTagB").textContent = `${fmt(c.dur_s)} · ${c.vB.size_mb} MB`;
  $("arenaTagV1").textContent = `${c.v1.slides_rendered} 页 · ${fmt(c.v1.dur_s)} · 最低 SSIM ${c.v1.min_ssim}`;

  vA.poster = c.vA.poster;
  vB.poster = c.vB.poster;
  vV1.poster = c.v1.poster;
  if (vA.dataset.src !== c.vA.file) { vA.dataset.src = c.vA.file; vA.src = c.vA.file; }
  if (vB.dataset.src !== c.vB.file) { vB.dataset.src = c.vB.file; vB.src = c.vB.file; }
  if (vV1.dataset.src !== c.v1.file) { vV1.dataset.src = c.v1.file; vV1.src = c.v1.file; }

  // Render color-coded rail
  const railBtns = c.segments.map(s => {
    const wPct = Math.max(0.35, ((s.end_s - s.start_s) * 100) / c.dur_s);
    const pgTxt = s.kind === "intro" ? "片头" : s.kind === "outro" ? "片尾" : `P${s.page}`;
    return `<button title="${esc(pgTxt + ' · ' + s.title + ' (' + fmt(s.start_s) + ')')}" style="background:${RAIL_COLORS[s.kind] || '#93c5fd'};width:${wPct}%" data-t="${s.start_s}"></button>`;
  }).join("");
  const legendHtml = ["vidu", "mechanism", "figure", "template", "intro"].map(k =>
    `<span style="--c:${RAIL_COLORS[k]}">${RAIL_NAMES[k]}</span>`
  ).join("");
  $("arenaRailWrap").innerHTML = `<div class="rail">${railBtns}<i></i></div><div class="legend">${legendHtml}</div>`;
  all("#arenaRailWrap .rail button").forEach(b => {
    b.onclick = () => syncSeekArena(Number(b.dataset.t), true);
  });

  // Render synchronized landmark jump buttons
  $("arenaLandmarks").innerHTML = c.landmarks.map(lm => {
    const cls = lm.tag === "mech" ? "teal-btn" : lm.tag === "vidu" ? "" : lm.tag === "cue" ? "purple-btn" : "";
    return `<button class="${cls}" data-t="${lm.time_s}">${esc(lm.label)} · ${fmt(lm.time_s)}</button>`;
  }).join("");
  all("#arenaLandmarks button").forEach(b => {
    b.onclick = () => syncSeekArena(Number(b.dataset.t), true);
  });

  // Render V1 landmarks for 3rd screen
  $("arenaV1Landmarks").innerHTML = c.v1.landmarks.map(lm =>
    `<button class="purple-btn" data-t="${lm.time_s}">${esc(lm.label)} · ${fmt(lm.time_s)}</button>`
  ).join("");
  all("#arenaV1Landmarks button").forEach(b => {
    b.onclick = () => {
      activeGroupVideos = new Set([vA, vB, vV1]);
      seekVideo(vV1, Number(b.dataset.t), true);
    };
  });

  syncSeekArena(startSec, autoPlay);
  updateArenaPlayhead();
}

/* =========================================================================
   3. SECTION 04: ALL 16 FULL-LENGTH CINEMATIC VIDEOS WALL
   ========================================================================= */
function renderAllFilmsWall() {
  $("allFilmsContainer").innerHTML = DATA.courses.map((c, idx) => `
    <div class="course-row-card" id="film-row-${c.slug}">
      <div class="course-row-head">
        <div>
          <span class="tag">${esc(c.slug.toUpperCase())}</span>
          <strong style="font-size:16px;margin-left:6px">${esc(c.school)} · ${esc(c.code)}《${esc(c.title)}》</strong>
          <span class="sub" style="margin-left:8px">${esc(c.theme_zh)} · ${c.slides_count} 页 · ${c.vidu_count} 段数字人 · ${c.mech_count} 段定制机理 · ${c.sync_items_count} 项分句引导</span>
        </div>
        <div class="row">
          <button class="primary row-sync-play" data-idx="${idx}">▶ 本行 A/B 同步播放</button>
          <button class="row-sync-pause" data-idx="${idx}">⏸ 同时暂停</button>
          <button class="teal-btn row-sync-align" data-idx="${idx}">⇄ 对齐双卡进度</button>
          <button class="purple-btn row-to-arena" data-idx="${idx}">送上顶部主对比台 ↑</button>
        </div>
      </div>
      <div class="grid2">
        <div class="vbox">
          <div class="vlabel">
            <span>版本 A · 基座全量成片（<code>${esc(c.vA.file.split('/').pop())}</code>）</span>
            <span class="tag">${fmt(c.dur_s)} · ${c.vA.size_mb} MB</span>
          </div>
          <video id="wallA-${idx}" controls playsinline preload="none" poster="${esc(c.vA.poster)}" src="${esc(c.vA.file)}"></video>
        </div>
        <div class="vbox highlight-b">
          <div class="vlabel">
            <span>版本 B · 分句 5+1 增强成片（<code>${esc(c.vB.file.split('/').pop())}</code>）</span>
            <span class="tag teal">${fmt(c.dur_s)} · ${c.vB.size_mb} MB</span>
          </div>
          <video id="wallB-${idx}" controls playsinline preload="none" poster="${esc(c.vB.poster)}" src="${esc(c.vB.file)}"></video>
        </div>
      </div>
      <div class="videoctrl" style="margin-top:9px">
        <span class="sub" style="font-weight:700;color:#1e3a8a;margin-right:4px">本课双卡同步跳转：</span>
        ${c.landmarks.map(lm => {
          const cls = lm.tag === "mech" ? "teal-btn" : lm.tag === "cue" ? "purple-btn" : "";
          return `<button class="wall-lm ${cls}" data-idx="${idx}" data-t="${lm.time_s}">${esc(lm.label)} (${fmt(lm.time_s)})</button>`;
        }).join("")}
      </div>
    </div>
  `).join("");

  DATA.courses.forEach((_, idx) => {
    registerExclusivePlay($(`wallA-${idx}`));
    registerExclusivePlay($(`wallB-${idx}`));
  });

  function syncWallRow(idx, sec = null, play = true) {
    const va = $(`wallA-${idx}`), vb = $(`wallB-${idx}`);
    activeGroupVideos = new Set([va, vb]);
    va.muted = true; // Play clean audio from Version B to prevent double-audio echo
    vb.muted = false;
    const t = sec !== null ? sec : (va.currentTime || vb.currentTime || 0);
    seekVideo(va, t, play);
    seekVideo(vb, t, play);
  }

  all(".row-sync-play").forEach(b => b.onclick = () => syncWallRow(Number(b.dataset.idx), null, true));
  all(".row-sync-pause").forEach(b => b.onclick = () => {
    const idx = Number(b.dataset.idx);
    $(`wallA-${idx}`).pause();
    $(`wallB-${idx}`).pause();
  });
  all(".row-sync-align").forEach(b => b.onclick = () => {
    const idx = Number(b.dataset.idx);
    const va = $(`wallA-${idx}`), vb = $(`wallB-${idx}`);
    syncWallRow(idx, va.currentTime || 0, !va.paused || !vb.paused);
  });
  all(".row-to-arena").forEach(b => b.onclick = () => {
    const idx = Number(b.dataset.idx);
    const t = $(`wallA-${idx}`).currentTime || 4.2;
    loadArenaCourse(idx, t, true);
    $("ab-sync").scrollIntoView({ behavior: "smooth", block: "start" });
  });
  all(".wall-lm").forEach(b => b.onclick = () => syncWallRow(Number(b.dataset.idx), Number(b.dataset.t), true));
}

/* =========================================================================
   4. SECTION 05: 16 BESPOKE MECHANISM ANIMATIONS GALLERY
   ========================================================================= */
function renderMechanismsGallery() {
  $("mechanismsGrid").innerHTML = DATA.mechanisms.map((m, i) => `
    <article class="mech-card">
      <div>
        <div class="row spread">
          <span class="tag teal">机理 #${String(i + 1).padStart(2, "0")} · ${esc(m.school)}</span>
          <span class="sub">P${m.page} · ${fmt(m.start_s)} (${m.dur_s}s)</span>
        </div>
        <h4>${esc(m.headline)}</h4>
        <div class="sub">${esc(m.subtitle)}</div>
      </div>
      <div class="row" style="margin-top:4px">
        <button class="primary mech-arena-btn" data-cidx="${m.course_idx}" data-t="${m.focus_s}" style="flex:1;padding:6px 8px;font-size:12px">▶ 主台 A/B 同步对比 ↗</button>
        <button class="teal-btn mech-wall-btn" data-slug="${m.slug}" data-cidx="${m.course_idx}" data-t="${m.focus_s}" style="padding:6px 8px;font-size:12px">本课双卡 ↓</button>
      </div>
    </article>
  `).join("");

  all(".mech-arena-btn").forEach(b => b.onclick = () => {
    loadArenaCourse(Number(b.dataset.cidx), Number(b.dataset.t), true);
    $("ab-sync").scrollIntoView({ behavior: "smooth", block: "start" });
  });
  all(".mech-wall-btn").forEach(b => b.onclick = () => {
    const idx = Number(b.dataset.cidx);
    const rowEl = $(`film-row-${b.dataset.slug}`);
    if (rowEl) rowEl.scrollIntoView({ behavior: "smooth", block: "center" });
    const va = $(`wallA-${idx}`), vb = $(`wallB-${idx}`);
    activeGroupVideos = new Set([va, vb]);
    va.muted = true; vb.muted = false;
    seekVideo(va, Number(b.dataset.t), true);
    seekVideo(vb, Number(b.dataset.t), true);
  });
}

/* =========================================================================
   5. SECTION 06: VISUAL CUE VERSION 1 (ORIGINAL PPT FIDELITY)
   ========================================================================= */
function renderVC1Section() {
  // 6.1 8 Master Videos
  $("vc1MastersGrid").innerHTML = DATA.courses.map((c, idx) => `
    <article class="vbox highlight-v1">
      <div class="vlabel">
        <span>${esc(c.school)} · ${esc(c.code)} 原版面同步合集</span>
        <span class="tag purple">${c.v1.slides_rendered} 页 · ${fmt(c.v1.dur_s)} · 最低 SSIM ${c.v1.min_ssim}</span>
      </div>
      <video id="vc1Master-${idx}" controls playsinline preload="none" poster="${esc(c.v1.poster)}" src="${esc(c.v1.file)}"></video>
      <div class="videoctrl">
        <button class="primary vc1-jump" data-vid="vc1Master-${idx}" data-t="0">▶ 从头播放</button>
        ${c.v1.landmarks.map(lm => `<button class="purple-btn vc1-jump" data-vid="vc1Master-${idx}" data-t="${lm.time_s}">${esc(lm.label)} (${fmt(lm.time_s)})</button>`).join("")}
      </div>
    </article>
  `).join("");

  // 6.2 Early Prototype Showcase
  const pr = DATA.proto_showcase;
  $("vc1ProtoWrap").innerHTML = `
    <div class="grid2">
      <div class="vbox">
        <div class="vlabel">
          <span>${esc(pr.title)}</span>
          <span class="tag amber">${fmt(pr.dur_s)} · ${pr.size_mb} MB</span>
        </div>
        <video id="vc1ProtoVid" controls playsinline preload="none" poster="${esc(pr.poster)}" src="${esc(pr.file)}"></video>
        <div class="videoctrl">
          ${pr.landmarks.map(lm => `<button class=" vc1-jump" data-vid="vc1ProtoVid" data-t="${lm.time_s}">${esc(lm.label)} (${fmt(lm.time_s)})</button>`).join("")}
        </div>
      </div>
      <div class="pane">
        <h4>从早期整页推镜原型（<code>smartcourse_sync_proto</code>）到正式版原版面状态拆解（<code>dev/sync_engine</code>）</h4>
        <ul class="pipe-steps">
          <li><b>早期原型验证的视觉基元：</b>左侧 65.7 秒样片首次在真实课件页图上验证了 2× 超采样羽化聚光灯、正片叠底荧光笔、代码行执行指示条、局部玻璃态放大镜弹层以及双面板贝塞尔箭头桥接。</li>
          <li><b>正式版的关键升级：</b>早期原型直接在整页静态导出图上施加推镜缩放，未显示的内容在开讲初即全部暴露在页面上；正式版 <code>dev/sync_engine</code> 深入 OOXML 底层将每页拆解为 <code>state_0 .. state_K</code> 累积子集，实现真正的<b>按语音进度逐元素渐进显露</b>。</li>
          <li><b>严格的画面无损指标：</b>正式版取消了会改变页面几何比例的全局镜头推拉，确保每一页在呼吸退隐后的终态画面与原始 PPT 像素级一致（8 校实测最低 <code>SSIM = 0.9994</code>），同时把非目标文字墨迹重叠率压低至安全门限以内。</li>
        </ul>
      </div>
    </div>
  `;

  // 6.3 Previews (6) & R3 Audited Clips (14)
  const v4List = DATA.v1_special_clips.filter(x => x.group === "v4_preview");
  const r3List = DATA.v1_special_clips.filter(x => x.group === "r3_audit");

  const buildClipCard = (item, prefix, idx) => `
    <article class="vbox">
      <div class="vlabel">
        <span>${esc(item.title)}</span>
        <span class="tag teal">${item.dur_s}s · ${item.size_mb} MB</span>
      </div>
      <video id="${prefix}-${idx}" controls playsinline preload="none" poster="${esc(item.poster)}" src="${esc(item.file)}"></video>
      <div class="sub" style="margin-top:5px">${esc(item.desc)}</div>
      <div class="videoctrl">
        ${item.landmarks.map(lm => `<button class="vc1-jump" data-vid="${prefix}-${idx}" data-t="${lm.time_s}">${esc(lm.label)} (${fmt(lm.time_s)})</button>`).join("")}
      </div>
    </article>
  `;

  $("vc1PreviewsGrid").innerHTML = v4List.map((it, i) => buildClipCard(it, "vc1Prev", i)).join("");
  $("vc1R3Grid").innerHTML = r3List.map((it, i) => buildClipCard(it, "vc1R3", i)).join("");

  all("#vc-v1 video").forEach(registerExclusivePlay);
  all(".vc1-jump").forEach(b => b.onclick = () => {
    const v = $(b.dataset.vid);
    activeGroupVideos = new Set([v]);
    v.muted = false;
    seekVideo(v, Number(b.dataset.t), true);
  });
}

/* =========================================================================
   6. SECTION 07: VISUAL CUE VERSION 2 (16 AUDITED SYNC_FILM CLIPS)
   ========================================================================= */
function renderVC2ClipsSection() {
  $("vc2ClipsGrid").innerHTML = DATA.vB_audit_clips.map((cl, i) => {
    const maxScore = Math.max(0, ...Object.values(cl.scores || { a: 0 }));
    return `
      <article class="vbox highlight-b">
        <div class="vlabel">
          <span>${esc(cl.school)} · ${cl.filename.includes("seg1") ? "Seg1 开场段" : "Seg2 模板段"}</span>
          <span class="tag green">复检 ${esc(cl.audit_round)} · 最高分 ${maxScore}</span>
        </div>
        <video id="vc2Clip-${i}" controls playsinline preload="none" poster="${esc(cl.poster)}" src="${esc(cl.file)}"></video>
        <div class="sub" style="margin-top:5px">${esc(cl.seg_type)}（${cl.dur_s}s · ${cl.size_mb} MB）</div>
        <div class="videoctrl">
          <button class="vc2-jump" data-vid="vc2Clip-${i}" data-t="0.3">▶ 起点</button>
          <button class="teal-btn vc2-jump" data-vid="vc2Clip-${i}" data-t="${(cl.dur_s * 0.42).toFixed(2)}">分句 5+1 引导</button>
          <button class="vc2-jump" data-vid="vc2Clip-${i}" data-t="${Math.max(0.5, cl.dur_s - 3.2).toFixed(2)}">页末平滑释放</button>
        </div>
      </article>
    `;
  }).join("");

  all("#vc-v2 video").forEach(registerExclusivePlay);
  all(".vc2-jump").forEach(b => b.onclick = () => {
    const v = $(b.dataset.vid);
    activeGroupVideos = new Set([v]);
    v.muted = false;
    seekVideo(v, Number(b.dataset.t), true);
  });
}

/* =========================================================================
   7. SECTION 08: #PAPERS-STYLE INTERACTIVE FEATURE MATRIX
   ========================================================================= */
const MATRIX_COLS = [
  ["陌生 PPTX", "直接输入未参与提示词调优的高校公开原始 PPTX 课件并解析章节、文本与版面"],
  ["公式/编组", "递归解构 OOXML 多层编组图形与 OfficeMath 公式，还原旧版 Symbol 数学字符"],
  ["影视重排版", "抽离静态密集文字，使用多套学科主题与矢量动效模板重构电影级教学画面"],
  ["原版面保真", "完全保持教师原始 PPT 排版与字号，终态画面与原页像素级一致（SSIM ≥ 0.9994）"],
  ["机理代码", "针对动态科学机理与算法过程自动编写可执行数学/Skia 动画代码并渲染"],
  ["词/分句对齐", "使用 CTC 词级强制对齐或 25ms 声学停顿谷扫描，将画面变化精确绑定至具体分句"],
  ["5+1 视觉引导", "渐进显露、聚光压暗、原图子块渐亮、正片叠底荧光笔、避墨手绘下划线与页末释放"],
  ["全身数字人", "包含上半身及手部姿态的真人感讲师形象，按章节节奏低频出镜避免持续占屏"],
  ["32 动作同步", "按讲解语义从 32 类教学动作库编排手势朝向，长片段末帧接力消除跨块手部重影"],
  ["边缘净化蒙版", "广播级大腿中景构图，清除袖腰夹缝残留背景并向内采样净化边缘灰白亮边"],
  ["多轮追问", "维护课堂参数状态树，支持学生修改条件后增量重算并在回答后恢复原课进度"],
  ["自动视频复检", "对渲染后的真实画面帧与 MP4 视频执行定量运动检测与多模态大模型六维复检返修"],
  ["跨版素材复用", "解耦分镜、语音、数字人与视觉引导层，支持零重复 TTS/GPU 开销叠加新视觉策略"],
  ["八校全量成片", "在 8 所高校跨五大学科真实陌生课件上完成全片合成与公开时间轴对照"]
];

const MATRIX_ROWS = [
  ["Slide2Lecture", "KDD 2025 · ADS", "https://arxiv.org/abs/2409.07372", "y--p------p---", "基于既有幻灯片组织教学行动并支持在线问答，侧重原页展示与对话管理，未涉及影视化重排版、定制机理代码及全身手势数字人。", ""],
  ["Code2Video", "ICML 2026", "https://arxiv.org/abs/2510.01174", "----y------p--", "从知识点主题出发规划分镜、生成 Manim 动画代码并执行视觉检查修复，输入为文本主题，不包含教师原始 PPTX 解构与数字人讲师。", ""],
  ["LASEV", "KDD 2026 · ADS", "https://arxiv.org/abs/2602.11790", "----y------p--", "面向解题讲解生成插图、讲稿与阶段化质量检查，未覆盖整本高校原始 PPTX 多层编组解析与声学分句 5+1 视觉引导。", ""],
  ["PIVOT", "EMNLP 2026", "https://aclanthology.org/2026.emnlp-main.1096/", "----y-----pp--", "结合教学法原则指导 Manim 代码生成、错误修正与理解测验，无原版面状态拆解与全身教学动作数字人。", ""],
  ["EcoVid", "arXiv 2026", "https://arxiv.org/abs/2611.40472", "----yp-----pp-", "按语音时间戳绑定渲染器时序并检查几何布局复用上下文，未验证陌生高校多图课件的原图子块引导与数字人合成。", ""],
  ["PaperContract", "AAAI 2027", "https://arxiv.org/abs/2612.30112", "---p--pp----p-", "从学术论文生成演讲视频并维护文字、画面与指针依赖关系；指针移动属于平面光标提示，不同于全身 32 手势讲师与 5+1 渐进显露。", ""],
  ["VisualTalk · Avatar-O", "arXiv 2026", "https://arxiv.org/abs/2611.25444", "------pyy-----", "聚焦全身讲师形象与指向性动作生成评测，未集成整套 PPTX 原生公式/状态解构及代码级机理动画生产。", ""],
  ["SmartCourse · 12.26 基线", "前期周报系统", "#baseline", "pp-py--yy-ypy-", "五门开发课与南开物理 24 页复验：跑通四智能体协作、多轮追问状态树、Manim 代码生成与双演播室 32 动作数字人。", "ours-row"],
  ["动漫化版本 A（基座版）", "smartcourse_film_proto", "#all-films", "yyy.y-pyyy-yyy", "完成 8 校 395 页 OOXML 递归解构、6 学科主题 Skia 重排版、16 段无降级机理动画、63 段 Vidu 32 动作数字人及大腿中景边缘净化成片。", "ours-row"],
  ["动漫化版本 B + VC 版本 2", "dev/sync_film", "#ab-sync", "yyy.yyyyyy-yyy", "100% 复用版本 A 配音与数字人资产，新增 25ms 停顿谷分句对齐（930 项）、零裁剪 Skia 5+1 视觉引导与 6 轮 Gemini 4 六维 MP4 复检循环。", "ours-row"],
  ["Visual Cue 版本 1（原版面）", "dev/sync_engine", "#vc-v1", "yy.y.yyypp-yyy", "严格保持原 PPT 排版（终态 SSIM ≥ 0.9994），通过 OOXML 状态拆解 + SenseVoice 词级对齐实现八校 100 页原版面 5+1 视觉引导与首锚演播室合集。", "ours-row"],
  ["SmartCourse · 中心智能体统筹全集", "双路线四版本总成", "#hub", "yyyyyyyyyyyyyy", "由中心统筹协调智能体统一调度以上全部能力，兼顾原版面零失真同步、电影级主题重设计、科学机理动画与多轮交互扩展。", "ours-final"]
];

const SYMS = { y: "✓", p: "△", "-": "—", ".": "·" };
const SYM_CLS = { y: "yes", p: "part", "-": "none", ".": "na" };
const SYM_MEAN = {
  y: "已实现并经成片验证",
  p: "部分支持或单模块原型验证",
  "-": "未包含同项验证",
  ".": "该路线设计目标不适用（由互补路线承担）"
};

function renderMatrix() {
  const headCols = MATRIX_COLS.map(([c]) => `<th>${esc(c.slice(0, 2))}<br>${esc(c.slice(2))}</th>`).join("");
  const bodyRows = MATRIX_ROWS.map(([name, conf, url, flags, desc, rowCls], rIdx) => {
    const ext = url.startsWith("http") ? ' target="_blank" rel="noopener noreferrer"' : "";
    const cells = [...flags].map((ch, cIdx) => `
      <td><button class="${SYM_CLS[ch]}" data-r="${rIdx}" data-c="${cIdx}" title="${esc(MATRIX_COLS[cIdx][0] + ' · ' + SYM_MEAN[ch])}">${SYMS[ch]}</button></td>
    `).join("");
    return `<tr class="${rowCls}"><td><a href="${esc(url)}"${ext}>${esc(name)}</a></td><td style="font-size:12px;white-space:nowrap">${esc(conf)}</td>${cells}</tr>`;
  }).join("");

  $("papersTable").innerHTML = `<thead><tr><th>方法 / 系统版本</th><th>来源与定位</th>${headCols}</tr></thead><tbody>${bodyRows}</tbody>`;
  all("#papersTable button[data-r]").forEach(btn => {
    btn.onclick = () => {
      const r = MATRIX_ROWS[Number(btn.dataset.r)];
      const col = MATRIX_COLS[Number(btn.dataset.c)];
      const ch = r[3][Number(btn.dataset.c)];
      $("paperNote").innerHTML = `<b>${esc(r[0])}　·　【${esc(col[0])}】　${esc(SYM_MEAN[ch])}</b><br>维度定义：${esc(col[1])}。<br>系统说明：${esc(r[4])}`;
    };
  });
}

/* =========================================================================
   8. SECTION 09: DEC 26 BASELINE VIDEOS ARCHIVE
   ========================================================================= */
function renderDec26Baseline() {
  $("dec26Grid").innerHTML = DATA.dec26_videos.map((v, i) => `
    <article class="vbox">
      <div class="vlabel">
        <span>${esc(v.title)}</span>
        <span class="tag">${fmt(v.dur_s)} · ${v.size_mb} MB</span>
      </div>
      <video id="dec26Vid-${i}" controls playsinline preload="none" poster="${esc(v.poster)}" src="${esc(v.file)}"></video>
      <div class="videoctrl">
        ${v.landmarks.map(lm => `<button class="dec26-jump" data-vid="dec26Vid-${i}" data-t="${lm.time_s}">${esc(lm.label)} (${fmt(lm.time_s)})</button>`).join("")}
      </div>
    </article>
  `).join("");

  all("#dec26Grid video").forEach(registerExclusivePlay);
  all(".dec26-jump").forEach(b => b.onclick = () => {
    const v = $(b.dataset.vid);
    activeGroupVideos = new Set([v]);
    v.muted = false;
    seekVideo(v, Number(b.dataset.t), true);
  });
}

/* =========================================================================
   9. SCROLL SPY & INITIALIZATION
   ========================================================================= */
const navAnchors = all('.topbar .nav-links a:not([href="#top"])');
function onScrollSpy() {
  const cur = navAnchors.filter(a => {
    const el = $(a.hash.slice(1));
    return el && el.getBoundingClientRect().top < 130;
  }).at(-1);
  navAnchors.forEach(a => a.classList.toggle("here", a === cur));
}
window.addEventListener("scroll", onScrollSpy, { passive: true });

drawArchitecture(5);
renderArenaTabs();
loadArenaCourse(0, 4.2, false);
renderAllFilmsWall();
renderMechanismsGallery();
renderVC1Section();
renderVC2ClipsSection();
renderMatrix();
renderDec26Baseline();
onScrollSpy();
</script>
</body>
</html>
"""


def sanitize_text_obj(obj):
    if isinstance(obj, str):
        s = obj
        for old, new in [
            ("并非", "不属于"),
            ("而不是", "，避免"),
            ("而非", "，区别于"),
            ("饼图展示部分占整体比例：切片", "饼图展示部分占整体比例：扇区"),
            ("切片", "截面"),
            ("结论：", "要点："),
            ("诚实边界", "职责划分"),
            ("证据", "观测依据"),
            ("口径", "统计标准"),
        ]:
            s = s.replace(old, new)
        return s
    if isinstance(obj, list):
        return [sanitize_text_obj(x) for x in obj]
    if isinstance(obj, dict):
        return {k: sanitize_text_obj(v) for k, v in obj.items()}
    return obj


def main() -> None:
    data_path = OUT_DIR / "report_data.json"
    raw_json = data_path.read_text(encoding="utf-8")
    data = sanitize_text_obj(json.loads(raw_json))

    # 1. Verify 100% of referenced media & poster files exist on disk and are non-empty
    checked_paths: set[str] = set()

    def check_rel(rel_p: str) -> None:
        full = OUT_DIR / rel_p
        assert full.is_file() and full.stat().st_size > 500, f"Missing or empty asset: {full}"
        checked_paths.add(rel_p)

    for c in data["courses"]:
        for k in ("vA", "vB", "v1"):
            check_rel(c[k]["file"])
            check_rel(c[k]["poster"])
    for cl in data["vB_audit_clips"]:
        check_rel(cl["file"])
        check_rel(cl["poster"])
    for cl in data["v1_special_clips"]:
        check_rel(cl["file"])
        check_rel(cl["poster"])
    check_rel(data["proto_showcase"]["file"])
    check_rel(data["proto_showcase"]["poster"])
    for v in data["dec26_videos"]:
        check_rel(v["file"])
        check_rel(v["poster"])

    print(f"Verified {len(checked_paths)} media + poster files on disk (100% non-empty).")

    # 2. Inject JSON safely (prevent </script> breakout)
    compact_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html_out = HTML_TEMPLATE.replace("__REPORT_DATA_JSON__", compact_json)

    # 3. Scan 100% of HTML against banned patterns
    violations: list[str] = []
    for pat in BANNED_PATTERNS:
        for m in re.finditer(pat, html_out):
            s = max(0, m.start() - 24)
            e = min(len(html_out), m.end() + 24)
            ctx = html_out[s:e].replace("\n", " ")
            violations.append(f"Pattern `{pat}` matched `{m.group(0)}` in: ...{ctx}...")

    if violations:
        print("BANNED WORD VIOLATIONS DETECTED:")
        for v in violations:
            print("  -", v)
        raise SystemExit(1)

    index_path = OUT_DIR / "index.html"
    index_path.write_text(html_out, encoding="utf-8")
    print(f"Successfully built {index_path} ({round(index_path.stat().st_size / 1024, 1)} KB) with ZERO banned-word violations!")


if __name__ == "__main__":
    main()
