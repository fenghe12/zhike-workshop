#!/usr/bin/env python3
"""Upgrade natural interruption deliverable (v2):
  1. Generate 3 style-matched dynamic HTML pages mirroring ai_page1_flashy.html CSS
     and deterministically capture them at 1920x1080 @ 30fps via SmartCourse's
     native capture_dynamic_slide (headless Chromium virtual clock).
  2. Build a TRUE native editable 3-slide .pptx (native shapes, editable text boxes,
     native 6x4 PowerPoint table on Slide 2, standalone Matplotlib chart PNGs only
     inside chart slots), verify shape editability programmatically, and render
     pptx_slides_3f.jpg via LibreOffice + PyMuPDF.
  3. Reuse all 15 cached CosyVoice 3 TTS WAVs & verified continuous MOOC BGM track
     (full_lecture_24k.wav, exact 6656 frames = 221.87s, zero re-synthesis).
  4. Center main courseware active board on matching background canvas and compose
     ONE complete continuous 1080p MP4 with zero card/row/subtitle overlaps.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["OMP_NUM_THREADS"] = "8"

V6 = Path("/root/fh2/smartcourse/v2-runtime/v6_extensions")
B = Path("/root/fh2/smartcourse/v2-runtime/m4-avatar")
P = B / "studio_v3/hd_proto"
V4 = B / "studio_v3/v4_broad"
R_M3 = Path("/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture")
APP_ROOT = Path("/root/fh2/smartcourse/reports/mooc-20261125/source/backend/smartcourse")

V1_OUT = V6 / "natural_ppt_lecture"
TTS_DIR = V1_OUT / "tts_cache"
FULL_AUDIO_WAV = V1_OUT / "full_lecture_24k.wav"

OUT = V6 / "natural_ppt_lecture_v2"
HTML_DIR = OUT / "html"
LO_HOME = OUT / "lo_home"
TMP_M3 = R_M3 / "cache/tmp_nat"
for d in (OUT, HTML_DIR, LO_HOME, TMP_M3, R_M3 / "tmp", R_M3 / "cache/npm", V6 / "cache/mpl"):
    d.mkdir(parents=True, exist_ok=True)

# Exact environment contract required by app.dynamic_slide_capture.persistent_capture_env()
os.environ.update({
    "SMARTCOURSE_M3_RUNTIME": str(R_M3),
    "TMPDIR": str(R_M3 / "tmp"),
    "TEMP": str(R_M3 / "tmp"),
    "TMP": str(R_M3 / "tmp"),
    "PLAYWRIGHT_BROWSERS_PATH": str(R_M3 / "browsers"),
    "npm_config_cache": str(R_M3 / "cache/npm"),
    "FONTCONFIG_FILE": str(R_M3 / "fonts/fonts.conf"),
    "SMARTCOURSE_NODE": str(R_M3 / "bin/node"),
    "SMARTCOURSE_FFMPEG": str(R_M3 / "bin/ffmpeg-7.0.2"),
    "SMARTCOURSE_FFPROBE": str(R_M3 / "bin/ffprobe"),
    "SMARTCOURSE_CHROMIUM": str(R_M3 / "browsers/chromium_headless_shell-1200/chrome-headless-shell-linux64/chrome-headless-shell"),
    "SMARTCOURSE_CJK_FONT": str(R_M3 / "fonts/cjk.otf"),
    "XDG_CACHE_HOME": str(R_M3 / "cache/xdg"),
    "XDG_CONFIG_HOME": str(R_M3 / "cache/config"),
    "XDG_DATA_HOME": str(R_M3 / "cache/data"),
    "MPLCONFIGDIR": str(V6 / "cache/mpl"),
    "PATH": f"{R_M3 / 'bin'}:" + os.environ.get("PATH", ""),
    "LD_LIBRARY_PATH": f"{R_M3 / 'lib'}:{R_M3 / 'browser-libs/usr/lib/x86_64-linux-gnu'}:" + os.environ.get("LD_LIBRARY_PATH", ""),
})

for p in [
    str(APP_ROOT),
    "/root/fh2/smartcourse/v2-runtime/m2-risk-qa/lib",
    str(V6 / "functional_qa_full/pylibs"),
]:
    if p not in sys.path:
        sys.path.insert(0, p)

import cv2
import fitz  # pymupdf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

from app.code_demo_capture import execute_sandboxed_workload
from app.dynamic_slide_capture import capture_dynamic_slide
from app.temporal_video_matting import parse_srt

W, H = 1920, 1080
FPS = 30
SR = 24000
FF = str(R_M3 / "bin/ffmpeg-7.0.2")
FFPROBE = str(R_M3 / "bin/ffprobe")
SOFFICE = "/root/fh2/smartcourse/software/bin/soffice"
CW_SRC = V4 / "courseware/ai_flashy_courseware_1080p.mp4"
MASTER_SRT = P / "v5_audio/anchor_female_ai_74s_master.srt"
CJK_FONT = "/root/fh2/smartcourse/system/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

font_manager.fontManager.addfont(CJK_FONT)
CJK_PROP = font_manager.FontProperties(fname=CJK_FONT)
plt.rcParams["axes.unicode_minus"] = False

INTERRUPTIONS = [
    {
        "id": "i1",
        "page": 1,
        "anchor_sec": 15.65,
        "kicker": "人工智能导论 · 第 01 页插问 / 曲线特征扩展",
        "title": "大户型单价变低时，线性回归还能用吗？",
        "pill": "y = w1·x1 + w2·x1² + b",
        "student": "老师，暂停一下。要是大户型单价慢慢变低，房价和面积画出来是一条弯线，线性回归还能用吗？",
        "teacher_beats": [
            "可以继续用。咱们先在这儿停一下，看看画面左侧这组带弯曲趋势的房价样本。",
            "如果只放面积本身，直线在两头都会偏离真实点，均方根误差，也就是平均预测偏差，会达到二十七万元。",
            "解决办法是把面积的平方当成一个新输入特征加进来。参数之间依然是简单相加的线性组合，所以旧公式照样能算，平均偏差一下子降到十三点三万元。",
            "记住这个扩展思路之后，咱们先回到主课件的第一条直线，看看面积连续增大时，权重具体怎么起作用。",
        ],
    },
    {
        "id": "i2",
        "page": 2,
        "anchor_sec": 47.98,
        "kicker": "人工智能导论 · 第 02 页插问 / 批量矩阵计算",
        "title": "用 Python 矩阵乘法一次预测五套房",
        "pill": "pred = X @ w + b",
        "student": "老师，刚才算的是一套房。如果要一次算出五套不同面积和房间数的房子，Python 里用矩阵怎么写，结果是多少？",
        "teacher_beats": [
            "正好趁第二页算完单套房，咱们用矩阵乘法一次算五套。矩阵乘法就是把五套房的数据排成一张表，让电脑一口气算完。",
            "左侧代码里，先把五套房的面积和房间数写进五行两列的输入矩阵 X，再写好权重向量 w 和偏置 b，最后一行 X 乘 w 加 b 就完成了批量计算。",
            "右侧是程序现场算出的五组结果：六十八平方米一间房对应二百八十四点二万元，一百八十一点六平方米那套正好是刚才的六百九十八点八四万元，五套平均五百二十四点五万元。",
            "算完前向批量预测，接下来咱们翻到第三页，看看模型怎么通过损失函数和机器人仿真去调整这些参数。",
        ],
    },
    {
        "id": "i3",
        "page": 3,
        "anchor_sec": 65.65,
        "kicker": "人工智能导论 · 第 03 页插问 / 步长与发散对比",
        "title": "学习率太大时，为什么机器人越跳越远？",
        "pill": "w_new = (1 - 2·lr)·w",
        "student": "老师，那要是把学习率步长设得太大，参数会怎么动？为什么机器人反而会越跳越远？",
        "teacher_beats": [
            "咱们用画面上左右两条动态轨迹对比一下。学习率就是每次改参数时迈出的步子大小。",
            "左边把学习率设成零点一五，每次沿着斜坡往下走一小步，参数很快就能平稳停在谷底零点附近，机器人落点也越来越准。",
            "右边把学习率放大到一点零八，第一步直接跨过谷底跳到对面更高的斜坡上，下一次反弹得更远，误差越滚越大，这就是发散。",
            "所以调参时通常先选较小的学习率观察下降趋势。看明白步长的影响后，咱们回到主课件做最后总结。",
        ],
    },
]

_FONT_CACHE: Dict[int, ImageFont.FreeTypeFont] = {}


def get_font(sz: int) -> ImageFont.FreeTypeFont:
    f = _FONT_CACHE.get(sz)
    if f is None:
        f = ImageFont.truetype(CJK_FONT, sz)
        _FONT_CACHE[sz] = f
    return f


def ease_out_cubic(t: float) -> float:
    x = max(0.0, min(1.0, float(t)))
    return 1.0 - (1.0 - x) ** 3


def ease_in_out_cubic(t: float) -> float:
    x = max(0.0, min(1.0, float(t)))
    return 4.0 * x * x * x if x < 0.5 else 1.0 - ((-2.0 * x + 2.0) ** 3) / 2.0


def sec_to_frames(s: float) -> int:
    return max(1, int(round(s * FPS)))


def get_q1_data() -> Dict[str, Any]:
    rng = np.random.default_rng(2026)
    x = np.linspace(55, 220, 26)
    y_true = -0.0115 * (x - 140) ** 2 + 5.1 * x + 15.0
    y = y_true + rng.normal(0, 18.0, size=x.shape)
    c1 = np.polyfit(x, y, 1)
    c2 = np.polyfit(x, y, 2)
    xg = np.linspace(50, 225, 160)
    y1 = np.polyval(c1, xg)
    y2 = np.polyval(c2, xg)
    rmse1 = float(np.sqrt(np.mean((y - np.polyval(c1, x)) ** 2)))
    rmse2 = float(np.sqrt(np.mean((y - np.polyval(c2, x)) ** 2)))
    return {
        "x": [round(float(v), 2) for v in x],
        "y": [round(float(v), 2) for v in y],
        "xg": [round(float(v), 2) for v in xg],
        "y1": [round(float(v), 2) for v in y1],
        "y2": [round(float(v), 2) for v in y2],
        "y1_pts": [round(float(np.polyval(c1, v)), 2) for v in x],
        "rmse1": round(rmse1, 1),
        "rmse2": round(rmse2, 1),
    }


def run_iq2_sandbox() -> Tuple[str, List[List[str]], float]:
    code = """import numpy as np
X = np.array([
    [68.0, 1.0],
    [92.0, 2.0],
    [125.0, 3.0],
    [156.0, 3.0],
    [181.6, 1.0],
])
w = np.array([3.65, 34.0])
b = 2.0
pred = X @ w + b
for i, (row, p) in enumerate(zip(X, pred), 1):
    print(f"APT{i}: {row[0]:.1f} {int(row[1])} {p:.2f}")
print(f"MEAN: {pred.mean():.2f}")
"""
    res = execute_sandboxed_workload(
        code,
        work_dir=OUT / "sandbox_i2",
        language="python",
        cpu_limit_sec=15,
        wall_timeout_sec=25,
        mem_limit_mb=1536,
    )
    assert res["status"] == "PASS", f"Sandbox failed: {res}"
    rows: List[List[str]] = []
    mean_v = 524.50
    for ln in res["stdout"].splitlines():
        if ln.startswith("APT"):
            p = ln.split()
            rows.append([p[0].rstrip(":"), f"{p[1]} ㎡", f"{p[2]} 间", f"{p[3]} 万元"])
        elif ln.startswith("MEAN:"):
            mean_v = float(ln.split()[1])
    print(f"[SANDBOX] PASS rows={len(rows)} mean={mean_v:.2f}", flush=True)
    return code.strip(), rows, mean_v


# ---------------- Shared CSS matching ai_page1_flashy.html ----------------
SHARED_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  width: 1920px; height: 1080px; overflow: hidden;
  background: radial-gradient(circle at 18% 12%, #eef6ff 0%, #f4f7fb 50%, #edf2f8 100%);
  font-family: "Noto Sans CJK SC", "PingFang SC", sans-serif; color: #0f172a;
}
.bg-orb1 { position:absolute; left:-80px; top:-90px; width:460px; height:460px; border-radius:50%; background:radial-gradient(circle, rgba(14,165,233,0.16), transparent 70%); }
.bg-orb2 { position:absolute; right:-60px; bottom:40px; width:440px; height:440px; border-radius:50%; background:radial-gradient(circle, rgba(20,184,166,0.15), transparent 70%); }
.stage {
  position: relative; width: 1920px; height: 1080px;
  padding: 28px 52px 132px 52px;
  display: flex; flex-direction: column; gap: 16px;
}
.hero-bar {
  background: linear-gradient(120deg, #0f172a 0%, #1e3a5f 55%, #0f766e 100%);
  border-radius: 22px; padding: 18px 28px; color: #fff;
  box-shadow: 0 16px 36px rgba(15, 23, 42, 0.14);
  display: flex; align-items: center; justify-content: space-between;
  position: relative; overflow: hidden; flex: none;
}
.hero-bar .shimmer {
  position:absolute; top:0; bottom:0; width:140px;
  background: linear-gradient(105deg, transparent 0%, rgba(255,255,255,0.20) 50%, transparent 100%);
}
.kicker { font-size: 16px; font-weight: 700; color: #5eead4; letter-spacing: 0.06em; margin-bottom: 4px; }
.hero-bar h1 { font-size: 33px; font-weight: 800; letter-spacing: -0.01em; }
.hero-right { display:flex; align-items:center; gap:14px; }
.formula-pill {
  background: rgba(255,255,255,0.12); border: 1.5px solid rgba(94,234,212,0.55);
  border-radius: 14px; padding: 9px 18px; font-size: 19px; font-weight: 700; color: #f0fdfa;
}
.steps { display:flex; gap:8px; }
.step-pill {
  padding: 7px 14px; border-radius: 999px; font-size: 15px; font-weight: 700;
  background: rgba(255,255,255,0.12); color: #cbd5e1; border: 1px solid rgba(255,255,255,0.18);
}
.step-pill.on { background: #14b8a6; color: #fff; border-color: #5eead4; }
.q-strip {
  background: rgba(239, 246, 255, 0.95); border: 1.5px solid #93c5fd;
  border-radius: 14px; padding: 11px 22px; font-size: 21px; color: #1e3a8a; font-weight: 600;
  display: flex; align-items: center; gap: 12px; flex: none;
}
.q-tag {
  background: #1d4ed8; color: #fff; font-size: 14px; font-weight: 700;
  padding: 4px 12px; border-radius: 999px; flex: none;
}
.grid { flex: 1; display: flex; gap: 22px; min-height: 0; }
.chart-card {
  background: rgba(255,255,255,0.94); border: 1.5px solid #cbd5e1;
  border-radius: 22px; padding: 18px 22px; box-shadow: 0 12px 30px rgba(15, 23, 42, 0.06);
  display: flex; flex-direction: column; min-height: 0;
}
.card-hdr { display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; flex:none; }
.card-hdr span { font-size:21px; font-weight:800; color:#0f172a; }
.live-badge { background: linear-gradient(90deg, #0d9488, #0284c7); color:#fff; padding:5px 14px; border-radius:999px; font-size:14px; font-weight:700; }
.kpi-card {
  border-radius: 20px; padding: 18px 22px; color: #fff;
  box-shadow: 0 12px 26px rgba(15, 23, 42, 0.12);
  transition: transform 0.25s ease;
}
.kpi-1 { background: linear-gradient(135deg, #1d4ed8 0%, #0284c7 100%); }
.kpi-2 { background: linear-gradient(135deg, #0f766e 0%, #059669 100%); }
.kpi-3 { background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%); border: 2px solid #2dd4bf; flex: 1; display:flex; flex-direction:column; justify-content:center; gap:12px; }
.kpi-lbl { font-size:15px; opacity:0.88; font-weight:600; }
.kpi-val { font-size:40px; font-weight:850; margin-top:4px; font-variant-numeric: tabular-nums; }
.kpi-sub { font-size:15px; margin-top:6px; color:#e2e8f0; line-height:1.45; }
"""


def write_q1_html(dst: Path, item: Dict[str, Any], beats: List[Dict[str, float]], data: Dict[str, Any]) -> None:
    html = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>{SHARED_CSS}
.chart-col {{ flex: 1.55; }}
.side-col {{ flex: 0.72; display:flex; flex-direction:column; gap:16px; }}
canvas {{ width: 100%; height: 100%; display:block; }}
.bullet {{ font-size:19px; line-height:1.5; color:#f1f5f9; padding-left:14px; border-left:4px solid #2dd4bf; }}
</style></head><body>
<div class="bg-orb1"></div><div class="bg-orb2"></div>
<div class="stage">
  <div class="hero-bar">
    <div class="shimmer" id="shimmer"></div>
    <div>
      <div class="kicker">{item['kicker']}</div>
      <h1>{item['title']}</h1>
    </div>
    <div class="hero-right">
      <div class="formula-pill">{item['pill']}</div>
      <div class="steps">
        <div class="step-pill" id="st0">引入</div>
        <div class="step-pill" id="st1">对比</div>
        <div class="step-pill" id="st2">展开</div>
        <div class="step-pill" id="st3">回扣</div>
      </div>
    </div>
  </div>
  <div class="q-strip"><span class="q-tag">学生提问</span><span>{item['student']}</span></div>
  <div class="grid">
    <div class="chart-card chart-col">
      <div class="card-hdr">
        <span>弯曲房价样本：纯直线拟合 与 平方特征曲线对比</span>
        <span class="live-badge" id="phaseBadge">样本载入中</span>
      </div>
      <div style="flex:1;min-height:0;position:relative;">
        <canvas id="cv" width="1140" height="630"></canvas>
      </div>
    </div>
    <div class="side-col">
      <div class="kpi-card kpi-1" id="k1">
        <div class="kpi-lbl">纯直线拟合平均偏差（RMSE）</div>
        <div class="kpi-val" id="v1">-- 万元</div>
        <div class="kpi-sub">只用面积 x1，大户型两头偏离真实点</div>
      </div>
      <div class="kpi-card kpi-2" id="k2">
        <div class="kpi-lbl">加入平方特征 x1² 后（RMSE）</div>
        <div class="kpi-val" id="v2">-- 万元</div>
        <div class="kpi-sub">参数之间依然相加，误差大幅减小</div>
      </div>
      <div class="kpi-card kpi-3" id="k3">
        <div class="bullet" id="b1">1. 大户型单价放缓，散点呈现先升后缓的弯线。</div>
        <div class="bullet" id="b2">2. 把面积平方 x1² 当作新输入列加入公式。</div>
        <div class="bullet" id="b3">3. 随后回到第 1 页主课件，继续观察直线权重。</div>
      </div>
    </div>
  </div>
</div>
<script>
const BEATS = {json.dumps(beats)};
const D = {json.dumps(data)};
const cv = document.getElementById('cv');
const ctx = cv.getContext('2d');
const easeOut = t => 1 - Math.pow(1 - Math.max(0, Math.min(1, t)), 3);
const px0 = 86, py0 = 36, px1 = 1104, py1 = 562;
const mapX = v => px0 + (v - 45) / (230 - 45) * (px1 - px0);
const mapY = v => py1 - (v - 120) / (1140 - 120) * (py1 - py0);

function activeBeat(t) {{
  let idx = 0;
  for (let i = 0; i < BEATS.length; i++) if (t >= BEATS[i].start) idx = i;
  const b = BEATS[idx];
  const p = Math.max(0, Math.min(1, (t - b.start) / Math.max(0.2, b.end - b.start)));
  return [idx, p];
}}

function render() {{
  const t = performance.now() / 1000;
  const [bi, bp] = activeBeat(t);
  document.getElementById('shimmer').style.left = (((t * 220) % 2100) - 200) + 'px';
  for (let i = 0; i < 4; i++) document.getElementById('st' + i).classList.toggle('on', i <= bi);
  const tags = ['1/4 样本散点载入', '2/4 纯直线误差展开', '3/4 平方特征曲线拟合', '4/4 回到第 1 页主课件'];
  document.getElementById('phaseBadge').textContent = tags[bi];

  ctx.clearRect(0, 0, cv.width, cv.height);
  // Grid & axes
  ctx.font = '17px "Noto Sans CJK SC", sans-serif';
  for (let yv = 200; yv <= 1100; yv += 200) {{
    const yy = mapY(yv);
    ctx.strokeStyle = '#e2e8f0'; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(px0, yy); ctx.lineTo(px1, yy); ctx.stroke();
    ctx.fillStyle = '#64748b'; ctx.textAlign = 'right'; ctx.fillText(String(yv), px0 - 12, yy + 6);
  }}
  for (let xv = 60; xv <= 220; xv += 40) {{
    const xx = mapX(xv);
    ctx.strokeStyle = '#e2e8f0'; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(xx, py0); ctx.lineTo(xx, py1); ctx.stroke();
    ctx.fillStyle = '#64748b'; ctx.textAlign = 'center'; ctx.fillText(String(xv), xx, py1 + 26);
  }}
  ctx.strokeStyle = '#334155'; ctx.lineWidth = 2.6;
  ctx.beginPath(); ctx.moveTo(px0, py0); ctx.lineTo(px0, py1); ctx.lineTo(px1, py1); ctx.stroke();
  ctx.fillStyle = '#334155'; ctx.font = 'bold 19px "Noto Sans CJK SC", sans-serif';
  ctx.textAlign = 'center'; ctx.fillText('房屋面积 x1（平方米）', (px0 + px1) / 2, py1 + 56);
  ctx.textAlign = 'left'; ctx.fillText('总价（万元）', px0 - 38, py0 - 14);

  // Beat 0: scatter pop in
  const nPts = bi > 0 ? D.x.length : Math.max(1, Math.round(easeOut(bp) * D.x.length));
  for (let i = 0; i < nPts; i++) {{
    ctx.fillStyle = '#334155'; ctx.beginPath();
    ctx.arc(mapX(D.x[i]), mapY(D.y[i]), 6.8, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = '#fff'; ctx.lineWidth = 2; ctx.stroke();
  }}

  // Beat 1: linear red line & residual bars
  if (bi >= 1) {{
    const lp = bi > 1 ? 1 : easeOut(bp);
    const k = Math.max(2, Math.round(lp * D.xg.length));
    const lastX = mapX(D.xg[k - 1]);
    if (bi === 1) {{
      ctx.strokeStyle = 'rgba(220,38,38,0.45)'; ctx.lineWidth = 2.2;
      for (let i = 0; i < D.x.length; i++) {{
        const xx = mapX(D.x[i]);
        if (xx <= lastX) {{
          ctx.beginPath(); ctx.moveTo(xx, mapY(D.y[i])); ctx.lineTo(xx, mapY(D.y1_pts[i])); ctx.stroke();
        }}
      }}
    }}
    ctx.strokeStyle = '#dc2626'; ctx.lineWidth = 4.6;
    ctx.beginPath(); ctx.moveTo(mapX(D.xg[0]), mapY(D.y1[0]));
    for (let i = 1; i < k; i++) ctx.lineTo(mapX(D.xg[i]), mapY(D.y1[i]));
    ctx.stroke();
    document.getElementById('v1').textContent = (D.rmse1 * (0.4 + 0.6 * lp)).toFixed(1) + ' 万元';
    if (bi === 1 && lp < 0.99) {{
      ctx.fillStyle = '#dc2626'; ctx.beginPath(); ctx.arc(lastX, mapY(D.y1[k - 1]), 8, 0, Math.PI * 2); ctx.fill();
    }}
  }}

  // Beat 2: quadratic teal curve
  if (bi >= 2) {{
    const qp = bi > 2 ? 1 : easeOut(bp);
    const k = Math.max(2, Math.round(qp * D.xg.length));
    ctx.strokeStyle = '#0f766e'; ctx.lineWidth = 5.4;
    ctx.beginPath(); ctx.moveTo(mapX(D.xg[0]), mapY(D.y2[0]));
    for (let i = 1; i < k; i++) ctx.lineTo(mapX(D.xg[i]), mapY(D.y2[i]));
    ctx.stroke();
    document.getElementById('v2').textContent = (D.rmse2 * (0.4 + 0.6 * qp)).toFixed(1) + ' 万元';
    const px = mapX(D.xg[k - 1]), py = mapY(D.y2[k - 1]);
    if (bi === 2) {{
      ctx.fillStyle = 'rgba(234,88,12,0.22)'; ctx.beginPath(); ctx.arc(px, py, 16 + 4 * Math.sin(t * 5), 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#ea580c'; ctx.beginPath(); ctx.arc(px, py, 8, 0, Math.PI * 2); ctx.fill();
    }}
  }}

  // Legend badges top-left inside plot
  if (bi >= 1) {{
    ctx.fillStyle = '#fef2f2'; ctx.strokeStyle = '#dc2626'; ctx.lineWidth = 2;
    ctx.fillRect(px0 + 18, py0 + 14, 300, 40); ctx.strokeRect(px0 + 18, py0 + 14, 300, 40);
    ctx.fillStyle = '#b91c1c'; ctx.font = 'bold 18px "Noto Sans CJK SC", sans-serif'; ctx.textAlign = 'left';
    ctx.fillText('纯直线 RMSE = ' + D.rmse1.toFixed(1) + ' 万元', px0 + 34, py0 + 41);
  }}
  if (bi >= 2) {{
    ctx.fillStyle = '#f0fdfa'; ctx.strokeStyle = '#0f766e'; ctx.lineWidth = 2;
    ctx.fillRect(px0 + 18, py0 + 62, 340, 40); ctx.strokeRect(px0 + 18, py0 + 62, 340, 40);
    ctx.fillStyle = '#0f766e'; ctx.fillText('加入 x1² 后 RMSE = ' + D.rmse2.toFixed(1) + ' 万元', px0 + 34, py0 + 89);
  }}

  document.getElementById('k1').style.opacity = bi >= 1 ? '1' : '0.42';
  document.getElementById('k2').style.opacity = bi >= 2 ? '1' : '0.35';
  document.getElementById('b1').style.opacity = bi >= 0 ? '1' : '0.25';
  document.getElementById('b2').style.opacity = bi >= 2 ? '1' : '0.30';
  document.getElementById('b3').style.opacity = bi >= 3 ? '1' : '0.30';
  requestAnimationFrame(render);
}}
window.__SC_READY = true;
requestAnimationFrame(render);
</script></body></html>"""
    dst.write_text(html, encoding="utf-8")


def write_q2_html(dst: Path, item: Dict[str, Any], beats: List[Dict[str, float]], code_str: str, rows: List[List[str]], mean_v: float) -> None:
    code_lines = code_str.splitlines()
    code_html = "\n".join(
        f'<div class="cl" id="cl{idx}"><span class="ln">{idx+1:02d}</span><span class="tx">{ln.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")}</span></div>'
        for idx, ln in enumerate(code_lines)
    )
    rows_html = "\n".join(
        f'<tr id="tr{idx}" class="{"match" if idx==4 else ""}"><td>{r[0]}</td><td>{r[1]}</td><td>{r[2]}</td><td class="num">{r[3]}</td></tr>'
        for idx, r in enumerate(rows)
    )
    html = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>{SHARED_CSS}
.code-card {{
  flex: 1.08; background: linear-gradient(160deg, #0f172a 0%, #162336 100%);
  border: 2px solid #334155; border-radius: 22px; padding: 18px 22px;
  display: flex; flex-direction: column; box-shadow: 0 14px 32px rgba(15, 23, 42, 0.16);
}}
.dots {{ display:flex; align-items:center; gap:9px; padding-bottom:14px; border-bottom:1.5px solid #334155; margin-bottom:14px; }}
.dot {{ width:14px; height:14px; border-radius:50%; }}
.code-title {{ margin-left:10px; color:#94a3b8; font-size:17px; font-weight:600; }}
.code-body {{ flex:1; display:flex; flex-direction:column; justify-content:space-between; font-family:"DejaVu Sans Mono", monospace; font-size:20px; }}
.cl {{ display:flex; gap:18px; padding:6px 12px; border-radius:8px; color:#e2e8f0; border:1px solid transparent; transition: background 0.15s ease; }}
.cl.hi {{ background: rgba(20, 184, 166, 0.25); border-color: #2dd4bf; color:#ffffff; }}
.ln {{ color:#64748b; user-select:none; width:30px; flex:none; }}
.dim-box {{
  margin-top:14px; background: rgba(15, 118, 110, 0.22); border: 1.5px solid #2dd4bf;
  border-radius:12px; padding:12px 18px; color:#5eead4; font-size:20px; font-weight:700; text-align:center;
}}
.tbl-card {{ flex: 1.05; justify-content: space-between; }}
table.res-tbl {{ width:100%; border-collapse:separate; border-spacing:0 10px; font-size:22px; }}
table.res-tbl thead th {{
  background:#0f766e; color:#fff; padding:12px 16px; text-align:left; font-size:20px; font-weight:700;
}}
table.res-tbl thead th:first-child {{ border-radius:10px 0 0 10px; }}
table.res-tbl thead th:last-child {{ border-radius:0 10px 10px 0; }}
table.res-tbl tbody tr {{ background:#f8fafc; transition: opacity 0.2s ease, transform 0.2s ease; }}
table.res-tbl tbody tr:nth-child(even) {{ background:#f1f5f9; }}
table.res-tbl tbody tr.match {{ background:#fef3c7; }}
table.res-tbl tbody tr.match td {{ border-top:2.5px solid #d97706; border-bottom:2.5px solid #d97706; font-weight:700; color:#92400e; }}
table.res-tbl tbody tr.match td:first-child {{ border-left:2.5px solid #d97706; border-radius:10px 0 0 10px; }}
table.res-tbl tbody tr.match td:last-child {{ border-right:2.5px solid #d97706; border-radius:0 10px 10px 0; }}
table.res-tbl tbody td {{ padding:13px 16px; color:#0f172a; font-variant-numeric: tabular-nums; }}
table.res-tbl td.num {{ font-weight:700; color:#0f766e; }}
table.res-tbl tbody tr.match td.num {{ color:#b45309; }}
.mean-card {{
  margin-top: 8px; background: linear-gradient(135deg, #0f766e 0%, #059669 100%);
  color:#fff; border-radius:14px; padding:14px 20px; display:flex; justify-content:space-between; align-items:center;
}}
.mean-card strong {{ font-size:26px; font-variant-numeric: tabular-nums; }}
.next-card {{
  margin-top: 10px; background:#eff6ff; border:2px solid #93c5fd; border-radius:14px;
  padding:12px 18px; font-size:19px; color:#1e3a8a; font-weight:600;
}}
</style></head><body>
<div class="bg-orb1"></div><div class="bg-orb2"></div>
<div class="stage">
  <div class="hero-bar">
    <div class="shimmer" id="shimmer"></div>
    <div>
      <div class="kicker">{item['kicker']}</div>
      <h1>{item['title']}</h1>
    </div>
    <div class="hero-right">
      <div class="formula-pill">{item['pill']}</div>
      <div class="steps">
        <div class="step-pill" id="st0">引入</div>
        <div class="step-pill" id="st1">对比</div>
        <div class="step-pill" id="st2">展开</div>
        <div class="step-pill" id="st3">回扣</div>
      </div>
    </div>
  </div>
  <div class="q-strip"><span class="q-tag">学生提问</span><span>{item['student']}</span></div>
  <div class="grid">
    <div class="code-card">
      <div class="dots">
        <span class="dot" style="background:#ef4444"></span>
        <span class="dot" style="background:#f59e0b"></span>
        <span class="dot" style="background:#22c55e"></span>
        <span class="code-title">batch_predict.py · 隔离沙箱真实运行</span>
      </div>
      <div class="code-body">{code_html}</div>
      <div class="dim-box" id="dimBox">维度对应：X (5 行 × 2 列) @ w (2,) + b → 预测结果 (5,)</div>
    </div>
    <div class="chart-card tbl-card">
      <div class="card-hdr">
        <span>沙箱实算结果（5 套房产批量预测）</span>
        <span class="live-badge" id="phaseBadge">代码载入中</span>
      </div>
      <div style="flex:1;display:flex;flex-direction:column;justify-content:center;">
        <table class="res-tbl">
          <thead><tr><th>编号</th><th>面积 x1</th><th>房间数 x2</th><th>预测总价</th></tr></thead>
          <tbody>{rows_html}</tbody>
        </table>
      </div>
      <div class="mean-card" id="meanCard">
        <span>五套房屋平均预测总价（APT5 与主课 698.8 万元一致）</span>
        <strong>{mean_v:.2f} 万元</strong>
      </div>
      <div class="next-card" id="nextCard">接下来翻到第 3 页主课件：观察损失函数如何带动机器人仿真调整参数。</div>
    </div>
  </div>
</div>
<script>
const BEATS = {json.dumps(beats)};
const N_LINES = {len(code_lines)};
function activeBeat(t) {{
  let idx = 0;
  for (let i = 0; i < BEATS.length; i++) if (t >= BEATS[i].start) idx = i;
  const b = BEATS[idx];
  const p = Math.max(0, Math.min(1, (t - b.start) / Math.max(0.2, b.end - b.start)));
  return [idx, p];
}}
function render() {{
  const t = performance.now() / 1000;
  const [bi, bp] = activeBeat(t);
  document.getElementById('shimmer').style.left = (((t * 220) % 2100) - 200) + 'px';
  for (let i = 0; i < 4; i++) document.getElementById('st' + i).classList.toggle('on', i <= bi);
  const tags = ['1/4 批量计算思路', '2/4 逐行解析矩阵代码', '3/4 沙箱实算逐行弹出', '4/4 衔接第 3 页仿真'];
  document.getElementById('phaseBadge').textContent = tags[bi];

  const hi = bi === 1 ? Math.min(N_LINES - 1, Math.floor(bp * N_LINES)) : (bi === 2 ? 10 : -1);
  for (let i = 0; i < N_LINES; i++) document.getElementById('cl' + i).classList.toggle('hi', i === hi);
  document.getElementById('dimBox').style.opacity = bi >= 1 ? '1' : '0.35';

  const nRows = bi > 2 ? 5 : (bi === 2 ? Math.max(1, Math.ceil(bp * 5)) : 0);
  for (let i = 0; i < 5; i++) {{
    const el = document.getElementById('tr' + i);
    el.style.opacity = i < nRows ? '1' : '0.12';
    el.style.transform = i < nRows ? 'translateX(0px)' : 'translateX(14px)';
  }}
  document.getElementById('meanCard').style.opacity = bi >= 2 && bp > 0.72 || bi > 2 ? '1' : '0.28';
  document.getElementById('nextCard').style.opacity = bi >= 3 ? '1' : '0.35';
  requestAnimationFrame(render);
}}
window.__SC_READY = true;
requestAnimationFrame(render);
</script></body></html>"""
    dst.write_text(html, encoding="utf-8")


def write_q3_html(dst: Path, item: Dict[str, Any], beats: List[Dict[str, float]]) -> None:
    html = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>{SHARED_CSS}
.pair {{ flex: 1; display: flex; gap: 22px; min-height: 0; }}
.pair .chart-card {{ flex: 1; }}
canvas {{ width: 100%; height: 100%; display: block; }}
.rule-bar {{
  flex: none; background: #eff6ff; border: 2px solid #93c5fd; border-radius: 16px;
  padding: 13px 24px; display: flex; justify-content: space-between; align-items: center;
  font-size: 20px; color: #1e3a8a; font-weight: 600;
}}
.rule-bar strong {{ color: #0f766e; }}
</style></head><body>
<div class="bg-orb1"></div><div class="bg-orb2"></div>
<div class="stage">
  <div class="hero-bar">
    <div class="shimmer" id="shimmer"></div>
    <div>
      <div class="kicker">{item['kicker']}</div>
      <h1>{item['title']}</h1>
    </div>
    <div class="hero-right">
      <div class="formula-pill">{item['pill']}</div>
      <div class="steps">
        <div class="step-pill" id="st0">引入</div>
        <div class="step-pill" id="st1">对比</div>
        <div class="step-pill" id="st2">展开</div>
        <div class="step-pill" id="st3">回扣</div>
      </div>
    </div>
  </div>
  <div class="q-strip"><span class="q-tag">学生提问</span><span>{item['student']}</span></div>
  <div class="pair">
    <div class="chart-card" id="cLeft">
      <div class="card-hdr">
        <span style="color:#0f766e;">左图：适中学习率 lr = 0.15（稳步接近谷底）</span>
        <span class="live-badge" id="lStat">准备就绪</span>
      </div>
      <div style="flex:1;min-height:0;"><canvas id="cvL" width="840" height="490"></canvas></div>
    </div>
    <div class="chart-card" id="cRight">
      <div class="card-hdr">
        <span style="color:#dc2626;">右图：过大学习率 lr = 1.08（反复跨越并放大）</span>
        <span class="live-badge" style="background:linear-gradient(90deg,#dc2626,#ea580c);" id="rStat">准备就绪</span>
      </div>
      <div style="flex:1;min-height:0;"><canvas id="cvR" width="840" height="490"></canvas></div>
    </div>
  </div>
  <div class="rule-bar" id="ruleBar">
    <span><strong>调参经验：</strong>先选较小的学习率观察误差平稳下降；步子太大容易反复跨过谷底，误差越滚越大。</span>
    <span>接下来回到第 3 页主课件总结</span>
  </div>
</div>
<script>
const BEATS = {json.dumps(beats)};
const easeOut = t => 1 - Math.pow(1 - Math.max(0, Math.min(1, t)), 3);
const easeIO = t => t < 0.5 ? 4*t*t*t : 1 - Math.pow(-2*t+2, 3)/2;

function activeBeat(t) {{
  let idx = 0;
  for (let i = 0; i < BEATS.length; i++) if (t >= BEATS[i].start) idx = i;
  const b = BEATS[idx];
  return [idx, Math.max(0, Math.min(1, (t - b.start) / Math.max(0.2, b.end - b.start)))];
}}

function makePath(lr, w0, n) {{
  const arr = [w0];
  let w = w0;
  for (let i = 0; i < n; i++) {{
    w = Math.max(-2.28, Math.min(2.28, w * (1 - 2 * lr)));
    arr.push(w);
  }}
  return arr;
}}

const pathL = makePath(0.15, -2.2, 7);
const pathR = makePath(1.08, -0.80, 6);

function drawPanel(cv, path, color, active, bi, bp, triggerB, statId) {{
  const ctx = cv.getContext('2d');
  ctx.clearRect(0, 0, cv.width, cv.height);
  const px0 = 60, py0 = 26, px1 = 795, py1 = 428;
  const tw = w => px0 + (w + 2.4) / 4.8 * (px1 - px0);
  const tl = l => py1 - l / 5.6 * (py1 - py0);

  // Subtle horizontal grid
  for (let lv = 1; lv <= 5; lv++) {{
    ctx.strokeStyle = '#e2e8f0'; ctx.lineWidth = 1.4;
    ctx.beginPath(); ctx.moveTo(px0, tl(lv)); ctx.lineTo(px1, tl(lv)); ctx.stroke();
  }}
  ctx.strokeStyle = '#475569'; ctx.lineWidth = 2.4;
  ctx.beginPath(); ctx.moveTo(px0, py1); ctx.lineTo(px1, py1); ctx.stroke();
  ctx.strokeStyle = '#94a3b8'; ctx.lineWidth = 1.8;
  ctx.beginPath(); ctx.moveTo(tw(0), py0); ctx.lineTo(tw(0), py1); ctx.stroke();
  ctx.fillStyle = '#475569'; ctx.font = 'bold 18px "Noto Sans CJK SC", sans-serif'; ctx.textAlign = 'center';
  ctx.fillText('目标谷底 w = 0', tw(0), py1 + 30);

  // Parabola
  const frac = bi === 0 ? easeOut(bp) : 1;
  const nSeg = Math.max(2, Math.round(frac * 120));
  ctx.strokeStyle = '#334155'; ctx.lineWidth = 3.6;
  ctx.beginPath();
  for (let i = 0; i <= nSeg; i++) {{
    const w = -2.3 + (i / 120) * 4.6;
    if (i === 0) ctx.moveTo(tw(w), tl(w * w)); else ctx.lineTo(tw(w), tl(w * w));
  }}
  ctx.stroke();

  if (bi >= triggerB) {{
    const sp = bi > triggerB ? 1 : bp;
    const f = sp * (path.length - 1);
    const si = Math.min(path.length - 2, Math.floor(f));
    const local = easeIO(f - si);
    for (let k = 0; k < si; k++) {{
      const a = path[k], b = path[k + 1];
      ctx.strokeStyle = color; ctx.lineWidth = 3.6;
      ctx.beginPath(); ctx.moveTo(tw(a), tl(a*a)); ctx.lineTo(tw(b), tl(b*b)); ctx.stroke();
      ctx.fillStyle = color; ctx.beginPath(); ctx.arc(tw(a), tl(a*a), 5.5, 0, Math.PI*2); ctx.fill();
    }}
    const wa = path[si], wb = path[si + 1];
    const wc = wa + (wb - wa) * local;
    ctx.strokeStyle = color; ctx.lineWidth = 4.4;
    ctx.beginPath(); ctx.moveTo(tw(wa), tl(wa*wa)); ctx.lineTo(tw(wc), tl(wc*wc)); ctx.stroke();
    const bx = tw(wc), by = tl(wc * wc);
    if (active) {{
      ctx.fillStyle = color === '#0f766e' ? 'rgba(15,118,110,0.22)' : 'rgba(220,38,38,0.24)';
      ctx.beginPath(); ctx.arc(bx, by, 22, 0, Math.PI*2); ctx.fill();
    }}
    ctx.fillStyle = color; ctx.beginPath(); ctx.arc(bx, by, 12, 0, Math.PI*2); ctx.fill();
    ctx.strokeStyle = '#fff'; ctx.lineWidth = 3; ctx.stroke();
    document.getElementById(statId).textContent = `第 ${{si+1}} 步 · w=${{wc >= 0 ? '+' : ''}}${{wc.toFixed(2)}} · L=${{(wc*wc).toFixed(2)}}`;
  }} else {{
    document.getElementById(statId).textContent = '等待演示';
  }}
}}

function render() {{
  const t = performance.now() / 1000;
  const [bi, bp] = activeBeat(t);
  document.getElementById('shimmer').style.left = (((t * 220) % 2100) - 200) + 'px';
  for (let i = 0; i < 4; i++) document.getElementById('st' + i).classList.toggle('on', i <= bi);
  document.getElementById('cLeft').style.borderColor = bi === 1 ? '#0f766e' : '#cbd5e1';
  document.getElementById('cRight').style.borderColor = bi === 2 ? '#dc2626' : '#cbd5e1';
  document.getElementById('ruleBar').style.borderColor = bi >= 3 ? '#1d4ed8' : '#93c5fd';
  drawPanel(document.getElementById('cvL'), pathL, '#0f766e', bi === 1, bi, bp, 1, 'lStat');
  drawPanel(document.getElementById('cvR'), pathR, '#dc2626', bi === 2, bi, bp, 2, 'rStat');
  requestAnimationFrame(render);
}}
window.__SC_READY = true;
requestAnimationFrame(render);
</script></body></html>"""
    dst.write_text(html, encoding="utf-8")


# ---------------- Standalone Matplotlib Charts for Native PPTX ----------------
def make_q1_chart_png(dst: Path, data: Dict[str, Any]) -> None:
    fig, ax = plt.subplots(figsize=(7.4, 4.7), dpi=160)
    ax.scatter(data["x"], data["y"], color="#334155", s=34, alpha=0.88, label="历史样本房价", zorder=3)
    ax.plot(data["xg"], data["y1"], color="#DC2626", lw=2.6, label=f"纯直线拟合 (RMSE={data['rmse1']:.1f})")
    ax.plot(data["xg"], data["y2"], color="#0F766E", lw=3.0, label=f"加入 x1² 曲线 (RMSE={data['rmse2']:.1f})")
    ax.set_title("弯曲房价样本：纯直线 与 平方特征曲线对比", fontproperties=CJK_PROP, fontsize=13.5, fontweight="bold", color="#0F172A", pad=10)
    ax.set_xlabel("房屋面积 x1（平方米）", fontproperties=CJK_PROP, fontsize=11)
    ax.set_ylabel("预测总价（万元）", fontproperties=CJK_PROP, fontsize=11)
    ax.grid(True, linestyle="--", alpha=0.35)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(prop=CJK_PROP, fontsize=10, loc="upper left")
    plt.tight_layout()
    fig.savefig(str(dst), dpi=160, facecolor="white")
    plt.close(fig)


def make_q3_chart_png(dst: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.8, 3.65), dpi=160)
    wg = np.linspace(-2.3, 2.3, 200)
    for ax, lr, w0, n, col, ttl in (
        (axes[0], 0.15, -2.2, 7, "#0F766E", "左图：适中学习率 lr = 0.15（稳步下降）"),
        (axes[1], 1.08, -0.80, 6, "#DC2626", "右图：过大学习率 lr = 1.08（越跳越远）"),
    ):
        ax.plot(wg, wg ** 2, color="#334155", lw=2.3, label="损失抛物线 L(w)=w²")
        pts = [w0]
        w = w0
        for _ in range(n):
            w = max(-2.28, min(2.28, w * (1.0 - 2.0 * lr)))
            pts.append(w)
        pts_a = np.array(pts)
        ax.plot(pts_a, pts_a ** 2, color=col, lw=2.2, marker="o", markersize=6.5, label="参数更新轨迹")
        ax.axvline(0, color="#94A3B8", lw=1.0, linestyle="--")
        ax.set_title(ttl, fontproperties=CJK_PROP, fontsize=12.5, fontweight="bold", color=col, pad=8)
        ax.set_xlabel("参数 w", fontproperties=CJK_PROP, fontsize=10.5)
        ax.set_ylabel("损失 L(w)", fontproperties=CJK_PROP, fontsize=10.5)
        ax.set_ylim(-0.2, 5.6)
        ax.grid(True, linestyle="--", alpha=0.35)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.legend(prop=CJK_PROP, fontsize=9.5, loc="upper center")
    plt.tight_layout()
    fig.savefig(str(dst), dpi=160, facecolor="white")
    plt.close(fig)


def build_native_editable_pptx(
    out_pptx: Path,
    q1_chart_png: Path,
    q3_chart_png: Path,
    q1_data: Dict[str, Any],
    q2_code: str,
    q2_rows: List[List[str]],
    q2_mean: float,
) -> Dict[str, Any]:
    """Create a 100% native editable 3-slide PPTX matching ai_page1_flashy.html colors."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    from pptx.util import Inches, Pt

    FONT_CN = "Noto Sans CJK SC"
    C_BG = RGBColor(0xF4, 0xF7, 0xFB)
    C_NAVY = RGBColor(0x0F, 0x17, 0x2A)
    C_TEAL = RGBColor(0x0F, 0x76, 0x6E)
    C_TEAL_LT = RGBColor(0x5E, 0xEA, 0xD4)
    C_BLUE = RGBColor(0x1D, 0x4E, 0xD8)
    C_RED = RGBColor(0xDC, 0x26, 0x26)
    C_WHITE = RGBColor(0xFF, 0xFF, 0xFF)
    C_INK = RGBColor(0x0F, 0x17, 0x2A)
    C_MUTED = RGBColor(0x33, 0x41, 0x55)
    C_BORDER = RGBColor(0xCB, 0xD5, 0xE1)

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    def _set_bg(slide) -> None:
        bg = slide.background
        bg.fill.solid()
        bg.fill.fore_color.rgb = C_BG

    def _add_header(slide, item: Dict[str, Any]) -> None:
        # Native navy header banner + teal left accent strip
        bar = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.42), Inches(0.28), Inches(12.49), Inches(0.95))
        bar.adjustments[0] = 0.08
        bar.fill.solid()
        bar.fill.fore_color.rgb = C_NAVY
        bar.line.fill.background()

        acc = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.42), Inches(0.28), Inches(0.11), Inches(0.95))
        acc.fill.solid()
        acc.fill.fore_color.rgb = RGBColor(0x14, 0xB8, 0xA6)
        acc.line.fill.background()

        kt = slide.shapes.add_textbox(Inches(0.68), Inches(0.36), Inches(8.6), Inches(0.28))
        kp = kt.text_frame.paragraphs[0]
        kp.text = item["kicker"]
        kp.font.name = FONT_CN
        kp.font.size = Pt(11)
        kp.font.bold = True
        kp.font.color.rgb = C_TEAL_LT

        tt = slide.shapes.add_textbox(Inches(0.68), Inches(0.64), Inches(8.9), Inches(0.48))
        tp = tt.text_frame.paragraphs[0]
        tp.text = item["title"]
        tp.font.name = FONT_CN
        tp.font.size = Pt(22)
        tp.font.bold = True
        tp.font.color.rgb = C_WHITE

        # Right formula pill (native editable rounded rect)
        fp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(9.68), Inches(0.50), Inches(3.00), Inches(0.52))
        fp.adjustments[0] = 0.20
        fp.fill.solid()
        fp.fill.fore_color.rgb = RGBColor(0x1E, 0x3A, 0x5F)
        fp.line.color.rgb = C_TEAL_LT
        fp.line.width = Pt(1.25)
        fpt = fp.text_frame
        fpt.paragraphs[0].text = item["pill"]
        fpt.paragraphs[0].alignment = PP_ALIGN.CENTER
        fpt.paragraphs[0].font.name = FONT_CN
        fpt.paragraphs[0].font.size = Pt(13)
        fpt.paragraphs[0].font.bold = True
        fpt.paragraphs[0].font.color.rgb = C_WHITE
        fpt.vertical_anchor = MSO_ANCHOR.MIDDLE

        # Student question strip
        qs = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.42), Inches(1.32), Inches(12.49), Inches(0.46))
        qs.adjustments[0] = 0.14
        qs.fill.solid()
        qs.fill.fore_color.rgb = RGBColor(0xEF, 0xF6, 0xFF)
        qs.line.color.rgb = RGBColor(0x93, 0xC5, 0xFD)
        qs.line.width = Pt(1.2)
        qtf = qs.text_frame
        qtf.word_wrap = True
        qtf.vertical_anchor = MSO_ANCHOR.MIDDLE
        qtf.paragraphs[0].text = f"学生提问：{item['student']}"
        qtf.paragraphs[0].font.name = FONT_CN
        qtf.paragraphs[0].font.size = Pt(12.5)
        qtf.paragraphs[0].font.bold = True
        qtf.paragraphs[0].font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)

        # Speaker notes carrying full Hydrogen script
        slide.notes_slide.notes_text_frame.text = (
            f"学生提问：{item['student']}\n\n讲师回复：\n" + "\n".join(item["teacher_beats"])
        )

    def _add_card(slide, x, y, w, h, fill_rgb, border_rgb=C_BORDER, lw=1.2):
        shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        shp.adjustments[0] = 0.04
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill_rgb
        shp.line.color.rgb = border_rgb
        shp.line.width = Pt(lw)
        return shp

    # -------- Slide 1: Q1 Curve Fit --------
    s1 = prs.slides.add_slide(prs.slide_layouts[6])
    _set_bg(s1)
    _add_header(s1, INTERRUPTIONS[0])
    _add_card(s1, 0.42, 1.94, 7.80, 5.14, C_WHITE, C_BORDER)
    s1.shapes.add_picture(str(q1_chart_png), Inches(0.58), Inches(2.08), width=Inches(7.48))

    # Right 3 stacked native editable KPI cards
    c_rmse1 = _add_card(s1, 8.46, 1.94, 4.45, 1.42, C_BLUE, C_BLUE)
    tf1 = c_rmse1.text_frame
    tf1.word_wrap = True
    tf1.margin_left = Inches(0.22)
    tf1.margin_top = Inches(0.14)
    p = tf1.paragraphs[0]
    p.text = "纯直线拟合平均偏差（RMSE）"
    p.font.name = FONT_CN; p.font.size = Pt(12); p.font.color.rgb = RGBColor(0xDB, 0xEA, 0xFE)
    p = tf1.add_paragraph()
    p.text = f"{q1_data['rmse1']:.1f} 万元"
    p.font.name = FONT_CN; p.font.size = Pt(28); p.font.bold = True; p.font.color.rgb = C_WHITE
    p = tf1.add_paragraph()
    p.text = "只放面积 x1，大户型两头偏离真实点"
    p.font.name = FONT_CN; p.font.size = Pt(11); p.font.color.rgb = RGBColor(0xE2, 0xE8, 0xF0)

    c_rmse2 = _add_card(s1, 8.46, 3.52, 4.45, 1.42, C_TEAL, C_TEAL)
    tf2 = c_rmse2.text_frame
    tf2.word_wrap = True
    tf2.margin_left = Inches(0.22)
    tf2.margin_top = Inches(0.14)
    p = tf2.paragraphs[0]
    p.text = "加入平方特征 x1² 后（RMSE）"
    p.font.name = FONT_CN; p.font.size = Pt(12); p.font.color.rgb = RGBColor(0xCC, 0xFB, 0xF1)
    p = tf2.add_paragraph()
    p.text = f"{q1_data['rmse2']:.1f} 万元"
    p.font.name = FONT_CN; p.font.size = Pt(28); p.font.bold = True; p.font.color.rgb = C_WHITE
    p = tf2.add_paragraph()
    p.text = "参数依然线性相加，拟合偏差明显降低"
    p.font.name = FONT_CN; p.font.size = Pt(11); p.font.color.rgb = RGBColor(0xF0, 0xFD, 0xFA)

    c_take = _add_card(s1, 8.46, 5.10, 4.45, 1.98, C_NAVY, RGBColor(0x2D, 0xD4, 0xBF), lw=1.8)
    tf3 = c_take.text_frame
    tf3.word_wrap = True
    tf3.margin_left = Inches(0.22)
    tf3.margin_top = Inches(0.16)
    for idx, line in enumerate([
        "关键结论（可直接在 PowerPoint 编辑）：",
        "• 大户型单价放缓时，散点呈弯曲趋势。",
        "• 新增 x1² 列后，旧公式照样能算。",
        "• 回到第 1 页主课件继续看直线权重。",
    ]):
        p = tf3.paragraphs[0] if idx == 0 else tf3.add_paragraph()
        p.text = line
        p.font.name = FONT_CN
        p.font.size = Pt(12.5 if idx == 0 else 12)
        p.font.bold = idx == 0
        p.font.color.rgb = C_TEAL_LT if idx == 0 else C_WHITE
        p.space_after = Pt(6)

    # -------- Slide 2: Q2 Python Matrix + Native Editable Table --------
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    _set_bg(s2)
    _add_header(s2, INTERRUPTIONS[1])

    _add_card(s2, 0.42, 1.94, 5.95, 5.14, C_NAVY, RGBColor(0x33, 0x41, 0x55), lw=1.5)
    ctitle = s2.shapes.add_textbox(Inches(0.68), Inches(2.08), Inches(5.4), Inches(0.35))
    cp = ctitle.text_frame.paragraphs[0]
    cp.text = "batch_predict.py · 隔离沙箱真实运行"
    cp.font.name = FONT_CN; cp.font.size = Pt(12); cp.font.bold = True; cp.font.color.rgb = C_TEAL_LT

    code_box = s2.shapes.add_textbox(Inches(0.68), Inches(2.48), Inches(5.45), Inches(3.80))
    ctf = code_box.text_frame
    ctf.word_wrap = False
    for li, ln in enumerate(q2_code.splitlines()):
        p = ctf.paragraphs[0] if li == 0 else ctf.add_paragraph()
        p.text = ln
        p.font.name = "DejaVu Sans Mono"
        p.font.size = Pt(12)
        p.font.color.rgb = RGBColor(0x86, 0xEF, 0xAC) if "X @ w + b" in ln else RGBColor(0xE2, 0xE8, 0xF0)
        p.space_after = Pt(2)

    dim_box = _add_card(s2, 0.68, 6.32, 5.45, 0.56, RGBColor(0x1E, 0x29, 0x3B), RGBColor(0x2D, 0xD4, 0xBF), lw=1.5)
    dtf = dim_box.text_frame
    dtf.vertical_anchor = MSO_ANCHOR.MIDDLE
    dtf.paragraphs[0].text = "维度对应：X (5×2) @ w (2,) + b  →  预测结果 (5,)"
    dtf.paragraphs[0].alignment = PP_ALIGN.CENTER
    dtf.paragraphs[0].font.name = FONT_CN; dtf.paragraphs[0].font.size = Pt(12); dtf.paragraphs[0].font.bold = True; dtf.paragraphs[0].font.color.rgb = C_TEAL_LT

    # Right white card with native editable PowerPoint Table (6 rows x 4 cols)
    _add_card(s2, 6.62, 1.94, 6.29, 5.14, C_WHITE, C_BORDER)
    rt = s2.shapes.add_textbox(Inches(6.90), Inches(2.10), Inches(5.7), Inches(0.36))
    rtp = rt.text_frame.paragraphs[0]
    rtp.text = "沙箱现场计算输出（原生可编辑表格）"
    rtp.font.name = FONT_CN; rtp.font.size = Pt(14); rtp.font.bold = True; rtp.font.color.rgb = C_INK

    tbl_shape = s2.shapes.add_table(6, 4, Inches(6.90), Inches(2.58), Inches(5.73), Inches(2.96))
    tbl = tbl_shape.table
    col_widths = [1.15, 1.50, 1.38, 1.70]
    for ci, cw in enumerate(col_widths):
        tbl.columns[ci].width = Inches(cw)
    headers = ["编号", "面积 x1", "房间数 x2", "预测总价"]
    for ci, hd in enumerate(headers):
        cell = tbl.cell(0, ci)
        cell.fill.solid()
        cell.fill.fore_color.rgb = C_TEAL
        cell.text = hd
        p = cell.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        p.font.name = FONT_CN; p.font.size = Pt(12.5); p.font.bold = True; p.font.color.rgb = C_WHITE
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    for ri, row in enumerate(q2_rows, start=1):
        is_match = ri == 5
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            cell.fill.solid()
            if is_match:
                cell.fill.fore_color.rgb = RGBColor(0xFE, 0xF3, 0xC7)
            else:
                cell.fill.fore_color.rgb = RGBColor(0xF1, 0xF5, 0xF9) if ri % 2 == 0 else C_WHITE
            cell.text = val
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            p.font.name = FONT_CN; p.font.size = Pt(12.5)
            p.font.bold = is_match or ci == 3
            p.font.color.rgb = RGBColor(0x92, 0x40, 0x0E) if is_match else (C_TEAL if ci == 3 else C_INK)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE

    mean_card = _add_card(s2, 6.90, 5.76, 5.73, 0.56, C_TEAL, C_TEAL)
    mtf = mean_card.text_frame
    mtf.vertical_anchor = MSO_ANCHOR.MIDDLE
    mtf.paragraphs[0].text = f"五套房屋预测均值 = {q2_mean:.2f} 万元（APT5 与主课 698.8 万元一致）"
    mtf.paragraphs[0].alignment = PP_ALIGN.CENTER
    mtf.paragraphs[0].font.name = FONT_CN; mtf.paragraphs[0].font.size = Pt(12.5); mtf.paragraphs[0].font.bold = True; mtf.paragraphs[0].font.color.rgb = C_WHITE

    nxt_card = _add_card(s2, 6.90, 6.42, 5.73, 0.48, RGBColor(0xEF, 0xF6, 0xFF), RGBColor(0x93, 0xC5, 0xFD), lw=1.2)
    ntf = nxt_card.text_frame
    ntf.vertical_anchor = MSO_ANCHOR.MIDDLE
    ntf.paragraphs[0].text = "接下来进入第 3 页：查看损失函数与机器人仿真如何调参。"
    ntf.paragraphs[0].alignment = PP_ALIGN.CENTER
    ntf.paragraphs[0].font.name = FONT_CN; ntf.paragraphs[0].font.size = Pt(11.5); ntf.paragraphs[0].font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)

    # -------- Slide 3: Q3 Learning Rate Comparison --------
    s3 = prs.slides.add_slide(prs.slide_layouts[6])
    _set_bg(s3)
    _add_header(s3, INTERRUPTIONS[2])
    _add_card(s3, 0.42, 1.94, 12.49, 3.88, C_WHITE, C_BORDER)
    s3.shapes.add_picture(str(q3_chart_png), Inches(0.66), Inches(2.04), width=Inches(12.00))

    c_l = _add_card(s3, 0.42, 5.96, 6.12, 1.12, RGBColor(0xF0, 0xFD, 0xFA), C_TEAL, lw=1.5)
    tfl = c_l.text_frame
    tfl.word_wrap = True
    tfl.margin_left = Inches(0.22); tfl.margin_top = Inches(0.14)
    p = tfl.paragraphs[0]
    p.text = "适中学习率 lr = 0.15（稳步接近谷底）"
    p.font.name = FONT_CN; p.font.size = Pt(14); p.font.bold = True; p.font.color.rgb = C_TEAL
    p = tfl.add_paragraph()
    p.text = "每次沿着斜坡往下走一小步，参数平稳逼近 w = 0，机器人落点逐步准确。"
    p.font.name = FONT_CN; p.font.size = Pt(12); p.font.color.rgb = C_MUTED

    c_r = _add_card(s3, 6.79, 5.96, 6.12, 1.12, RGBColor(0xFE, 0xF2, 0xF2), C_RED, lw=1.5)
    tfr = c_r.text_frame
    tfr.word_wrap = True
    tfr.margin_left = Inches(0.22); tfr.margin_top = Inches(0.14)
    p = tfr.paragraphs[0]
    p.text = "过大学习率 lr = 1.08（越跳越远 / 发散）"
    p.font.name = FONT_CN; p.font.size = Pt(14); p.font.bold = True; p.font.color.rgb = C_RED
    p = tfr.add_paragraph()
    p.text = "第一步就跨过谷底跳到对面更高位置，每次反弹更远，误差持续放大。"
    p.font.name = FONT_CN; p.font.size = Pt(12); p.font.color.rgb = C_MUTED

    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_pptx))

    # Programmatic native-editability verification
    check_prs = Presentation(str(out_pptx))
    assert len(check_prs.slides) == 3, "Expected 3 slides"
    audit_info = []
    slide_area = float(check_prs.slide_width * check_prs.slide_height)
    for si, sl in enumerate(check_prs.slides, 1):
        n_txt = sum(1 for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip())
        n_tbl = sum(1 for sh in sl.shapes if sh.has_table)
        max_pic_ratio = max(
            (float(sh.width * sh.height) / slide_area for sh in sl.shapes if sh.shape_type == 13),
            default=0.0,
        )
        assert n_txt >= 5, f"Slide {si} has too few editable text shapes: {n_txt}"
        assert max_pic_ratio < 0.70, f"Slide {si} has oversized picture: {max_pic_ratio:.2f}"
        audit_info.append({"slide": si, "editable_text_shapes": n_txt, "native_tables": n_tbl, "max_pic_area_ratio": round(max_pic_ratio, 3)})
    s2_tbls = [sh.table for sh in check_prs.slides[1].shapes if sh.has_table]
    assert len(s2_tbls) == 1 and len(s2_tbls[0].rows) == 6 and len(s2_tbls[0].columns) == 4
    assert "698.84 万元" in s2_tbls[0].cell(5, 3).text, f"Unexpected APT5 cell: {s2_tbls[0].cell(5,3).text}"
    print("[PPTX] Native editability verified:", audit_info, flush=True)
    return {"slides": audit_info}


def render_pptx_preview_3f(pptx_path: Path, out_jpg: Path) -> None:
    env = dict(os.environ)
    env["HOME"] = str(LO_HOME)
    env["TMPDIR"] = str(TMP_M3)
    env["TEMP"] = str(TMP_M3)
    env["TMP"] = str(TMP_M3)
    subprocess.run([
        SOFFICE, "--headless", "--convert-to", "pdf",
        "--outdir", str(OUT), str(pptx_path),
    ], env=env, check=True)
    pdf_path = OUT / pptx_path.with_suffix(".pdf").name
    doc = fitz.open(str(pdf_path))
    assert len(doc) == 3, f"Expected 3 PDF pages, got {len(doc)}"
    tiles = []
    for i in range(3):
        pix = doc[i].get_pixmap(dpi=150, alpha=False)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        sm = cv2.resize(bgr, (640, 360), interpolation=cv2.INTER_AREA)
        cv2.rectangle(sm, (6, 6), (250, 34), (15, 23, 42), -1)
        cv2.putText(sm, f"Native PPTX Slide {i+1}", (14, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(sm)
    doc.close()
    cv2.imwrite(str(out_jpg), np.hstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 93])
    print(f"[PPTX] Rendered LibreOffice 3-slide preview -> {out_jpg}", flush=True)


# ---------------- Main Video Compositing Helpers ----------------
def make_matching_bg() -> np.ndarray:
    """Create the matching radial light-slate background matching ai_page1_flashy.html."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dist = np.sqrt(((xx - W * 0.18) / (W * 0.85)) ** 2 + ((yy - H * 0.12) / (H * 0.95)) ** 2)
    d = np.clip(dist, 0.0, 1.0)
    # BGR: #eef6ff (255,246,238) -> #edf2f8 (248,242,237)
    b = 255.0 * (1.0 - d) + 248.0 * d
    g = 246.0 * (1.0 - d) + 242.0 * d
    r = 238.0 * (1.0 - d) + 237.0 * d
    return np.stack([b, g, r], axis=-1).astype(np.uint8)


MATCHING_BG = make_matching_bg()


def center_main_board(raw_bgr: np.ndarray) -> np.ndarray:
    """Crop the active board [20, 14, 1356, 1006] of ai_flashy_courseware_1080p.mp4
    and center it cleanly on MATCHING_BG so the right side is never empty."""
    crop = raw_bgr[14:1006, 20:1356]
    ch, cw = crop.shape[:2]
    max_w, max_h = 1780, 916  # Leaves clean top margin and bottom 124px subtitle safe zone
    sc = min(max_w / float(cw), max_h / float(ch))
    nw, nh = int(round(cw * sc)), int(round(ch * sc))
    rs = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA)
    out = MATCHING_BG.copy()
    ox = (W - nw) // 2
    oy = 26 + (max_h - nh) // 2
    out[oy : oy + nh, ox : ox + nw] = rs
    return out


def wrap_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> List[str]:
    out: List[str] = []
    for para in str(text).splitlines():
        if not para:
            continue
        cur = ""
        for ch in para:
            cand = cur + ch
            if (draw.textbbox((0, 0), cand, font=font)[2]) <= max_w or not cur:
                cur = cand
            else:
                out.append(cur)
                cur = ch
        if cur:
            out.append(cur)
    return out


def draw_subtitle_pill(frame_bgr: np.ndarray, text: str, role: str = "teacher") -> np.ndarray:
    """Draw crisp subtitle pill strictly inside bottom safe zone y=966..1060."""
    if not text:
        return frame_bgr
    img = Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
    dr = ImageDraw.Draw(img, "RGBA")
    fnt = get_font(28)
    lines = wrap_lines(dr, text, fnt, 1580)[:2]
    if not lines:
        return frame_bgr
    max_lw = 0
    lhs = []
    for ln in lines:
        bb = dr.textbbox((0, 0), ln, font=fnt)
        max_lw = max(max_lw, bb[2] - bb[0])
        lhs.append(bb[3] - bb[1])
    total_h = sum(lhs) + (len(lines) - 1) * 8
    pw = max_lw + 60
    ph = total_h + 22
    x0 = (W - pw) // 2
    y0 = H - ph - 20
    bg = (29, 78, 216, 226) if role == "student" else (15, 23, 42, 218)
    dr.rounded_rectangle((x0, y0, x0 + pw, y0 + ph), radius=16, fill=bg)
    cy = y0 + 11
    for ln, lh in zip(lines, lhs):
        bb = dr.textbbox((0, 0), ln, font=fnt)
        lx = x0 + (pw - (bb[2] - bb[0])) // 2
        dr.text((lx - bb[0], cy - bb[1]), ln, font=fnt, fill=(248, 250, 252, 255))
        cy += lh + 8
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def overlay_student_banner(frame_bgr: np.ndarray, question: str, env_amp: float, enter_p: float, frame_idx: int) -> np.ndarray:
    p = ease_out_cubic(enter_p)
    base = np.clip(frame_bgr.astype(np.float32) * (1.0 - 0.14 * p), 0, 255).astype(np.uint8)
    img = Image.fromarray(cv2.cvtColor(base, cv2.COLOR_BGR2RGB))
    dr = ImageDraw.Draw(img, "RGBA")
    bx0, bx1 = 96, W - 96
    bh = 112
    by0 = int(round(-bh + (bh + 28) * p))
    dr.rounded_rectangle((bx0, by0, bx1, by0 + bh), radius=18, fill=(255, 255, 255, 248), outline=(29, 78, 216, 228), width=3)
    dr.rounded_rectangle((bx0 + 18, by0 + 22, bx0 + 168, by0 + 62), radius=10, fill=(29, 78, 216, 255))
    dr.text((bx0 + 34, by0 + 29), "学生举手提问", font=get_font(21), fill=(255, 255, 255, 255))
    qf = get_font(25)
    qlines = wrap_lines(dr, question, qf, 1260)[:2]
    ty = by0 + (34 if len(qlines) == 1 else 20)
    for ln in qlines:
        dr.text((bx0 + 188, ty), ln, font=qf, fill=(15, 23, 42, 255))
        ty += 37
    wx0 = bx1 - 216
    wcy = by0 + bh // 2
    for bi in range(12):
        phase = math.sin(frame_idx * 0.48 + bi * 0.72) * 0.5 + 0.5
        amp = min(1.0, max(0.08, env_amp * (0.55 + 0.9 * phase)))
        bar_h = int(round(8 + amp * 52))
        lx = wx0 + bi * 15
        dr.rounded_rectangle((lx, wcy - bar_h // 2, lx + 9, wcy + bar_h // 2), radius=4, fill=(15, 118, 110, 235))
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def blend_transition(frame_a: np.ndarray, frame_b: np.ndarray, t: float, mode: str = "enter") -> np.ndarray:
    e = ease_in_out_cubic(t)
    if mode == "enter":
        s_a = 1.0 - 0.04 * e
        dy_b = int(round(44 * (1.0 - e)))
        w_b = e
    else:
        s_a = 0.96 + 0.04 * e
        dy_b = int(round(44 * e))
        w_b = 1.0 - e
    main_fr = frame_a if mode == "enter" else frame_b
    ans_fr = frame_b if mode == "enter" else frame_a
    nw, nh = int(round(W * s_a)), int(round(H * s_a))
    scaled_m = cv2.resize(main_fr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    bg_m = MATCHING_BG.copy()
    ox, oy = (W - nw) // 2, (H - nh) // 2
    bg_m[oy : oy + nh, ox : ox + nw] = scaled_m
    shifted_a = MATCHING_BG.copy()
    if dy_b < H:
        shifted_a[dy_b:, :] = ans_fr[: H - dy_b, :]
    return cv2.addWeighted(bg_m, 1.0 - w_b, shifted_a, w_b, 0.0)


def main() -> None:
    t_start = time.time()
    assert FULL_AUDIO_WAV.is_file(), f"Missing reused master audio: {FULL_AUDIO_WAV}"
    full_audio, sr_chk = sf.read(str(FULL_AUDIO_WAV), dtype="float32")
    if full_audio.ndim > 1:
        full_audio = full_audio.mean(axis=1)
    assert sr_chk == SR
    total_audio_dur = len(full_audio) / float(SR)
    print(f"[AUDIO] Reusing verified full_lecture_24k.wav ({total_audio_dur:.2f}s)", flush=True)

    # 1. Compute exact beat intervals from cached TTS WAVs matching v1 frame timeline strictly
    q1_data = get_q1_data()
    q2_code, q2_rows, q2_mean = run_iq2_sandbox()

    trans_frames = 14
    chime_frames = 10
    react_frames = 8
    beat_gap_frames = 5

    anchors = [item["anchor_sec"] for item in INTERRUPTIONS]
    main_spans = [(0.0, anchors[0]), (anchors[0], anchors[1]), (anchors[1], anchors[2]), (anchors[2], 74.0)]

    html_mp4s: Dict[str, Path] = {}
    inter_meta: List[Dict[str, Any]] = []
    cur_f = 0
    for m_idx, (t0, t1) in enumerate(main_spans):
        cur_f += sec_to_frames(t1 - t0)
        if m_idx >= len(INTERRUPTIONS):
            continue
        item = INTERRUPTIONS[m_idx]
        iid = item["id"]
        i_start_f = cur_f
        sw, _ = sf.read(str(TTS_DIR / f"{iid}_student.wav"), dtype="float32")
        if sw.ndim > 1:
            sw = sw.mean(axis=1)
        st_n_f = sec_to_frames(len(sw) / float(SR))
        cur_f += chime_frames + st_n_f + react_frames + trans_frames

        beats_local: List[Dict[str, Any]] = []
        rel_f = 0
        for bi in range(1, 5):
            bw, _ = sf.read(str(TTS_DIR / f"{iid}_b{bi}.wav"), dtype="float32")
            nb = sec_to_frames(len(bw) / float(SR))
            beats_local.append({
                "bi": bi,
                "start": round(rel_f / float(FPS), 4),
                "end": round((rel_f + nb) / float(FPS), 4),
                "start_f": rel_f,
                "n_f": nb,
                "text": item["teacher_beats"][bi - 1],
            })
            rel_f += nb
            if bi < 4:
                rel_f += beat_gap_frames
        ans_total_f = rel_f
        ans_dur_sec = ans_total_f / float(FPS)
        cur_f += ans_total_f + trans_frames

        # 2. Write dynamic HTML and capture deterministically via headless Chromium
        html_path = HTML_DIR / f"{iid}.html"
        mp4_path = OUT / f"{iid}_html.mp4"
        tel_path = OUT / f"{iid}_html.telemetry.json"
        if iid == "i1":
            write_q1_html(html_path, item, beats_local, q1_data)
        elif iid == "i2":
            write_q2_html(html_path, item, beats_local, q2_code, q2_rows, q2_mean)
        else:
            write_q3_html(html_path, item, beats_local)

        print(f"[CAPTURE] Recording {html_path.name} ({ans_dur_sec:.2f}s / {ans_total_f}f)...", flush=True)
        capture_dynamic_slide(html_path.as_uri(), ans_dur_sec, [], mp4_path, tel_path)
        html_mp4s[iid] = mp4_path
        inter_meta.append({
            "item": item,
            "anchor_sec": t1,
            "video_start_sec": round(i_start_f / FPS, 2),
            "video_end_sec": round(cur_f / FPS, 2),
            "duration_sec": round((cur_f - i_start_f) / FPS, 2),
            "student_wav": sw,
            "st_n_f": st_n_f,
            "beats_local": beats_local,
            "ans_total_f": ans_total_f,
            "mp4": mp4_path,
        })

    assert cur_f == 6656, f"Expected 6656 total frames matching v1 audio, got {cur_f}"
    print(f"[TIMELINE] Verified exact frame parity: {cur_f} frames ({cur_f/FPS:.2f}s)", flush=True)

    # 3. Build TRUE native editable 3-slide PPTX + render LibreOffice preview
    q1_chart_png = OUT / "q1_chart_native.png"
    q3_chart_png = OUT / "q3_chart_native.png"
    make_q1_chart_png(q1_chart_png, q1_data)
    make_q3_chart_png(q3_chart_png)
    pptx_path = OUT / "smartcourse_interruption_answer_slides.pptx"
    pptx_audit = build_native_editable_pptx(pptx_path, q1_chart_png, q3_chart_png, q1_data, q2_code, q2_rows, q2_mean)
    pptx_preview = OUT / "pptx_slides_3f.jpg"
    render_pptx_preview_3f(pptx_path, pptx_preview)

    # 4. Composite ONE complete continuous 1080p MP4 combining centered main course + browser-recorded HTML slides
    out_mp4 = OUT / "smartcourse_natural_interruption_ppt_audio_1080p.mp4"
    enc = subprocess.Popen(
        [
            FF, "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
            "-i", str(FULL_AUDIO_WAV), "-map", "0:v:0", "-map", "1:a:0", "-shortest",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )

    cw_cap = cv2.VideoCapture(str(CW_SRC))
    subs = parse_srt(MASTER_SRT)
    target_rms = float(np.sqrt(np.mean(full_audio[np.abs(full_audio) > 0.012] ** 2) + 1e-12))

    def main_sub_at(t_abs: float) -> str:
        for s in subs:
            if s["start"] <= t_abs <= s["end"]:
                return s["text"]
        return ""

    snaps: Dict[str, np.ndarray] = {}
    last_main_centered: Optional[np.ndarray] = None
    f_global = 0

    for m_idx, (t0, t1) in enumerate(main_spans):
        n_m = sec_to_frames(t1 - t0)
        cw_cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(t0 * FPS)))
        for i in range(n_m):
            ok, raw = cw_cap.read()
            if ok and raw is not None:
                last_main_centered = center_main_board(raw)
            elif last_main_centered is None:
                last_main_centered = MATCHING_BG.copy()
            t_abs = t0 + i / float(FPS)
            fr = draw_subtitle_pill(last_main_centered, main_sub_at(t_abs), role="teacher")
            enc.stdin.write(fr.tobytes())
            if abs(t_abs - 14.5) < 0.02 and "main_p1" not in snaps:
                snaps["main_p1"] = fr.copy()
            elif abs(t_abs - 46.5) < 0.02 and "main_p2" not in snaps:
                snaps["main_p2"] = fr.copy()
            elif abs(t_abs - 64.5) < 0.02 and "main_p3" not in snaps:
                snaps["main_p3"] = fr.copy()
            elif abs(t_abs - 71.0) < 0.02 and "main_end" not in snaps:
                snaps["main_end"] = fr.copy()
            f_global += 1

        if m_idx >= len(inter_meta):
            continue
        im = inter_meta[m_idx]
        item = im["item"]
        iid = item["id"]
        paused_main = last_main_centered.copy()

        # Pre-open browser-recorded HTML MP4
        ans_cap = cv2.VideoCapture(str(im["mp4"]))
        ok0, first_ans = ans_cap.read()
        assert ok0 and first_ans is not None, f"Empty captured MP4: {im['mp4']}"
        ans_cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

        # Chime breath
        for i in range(chime_frames):
            fr = overlay_student_banner(paused_main, item["student"], 0.12, (i + 1) / chime_frames * 0.6, f_global)
            enc.stdin.write(fr.tobytes())
            f_global += 1

        # Student speaking with live audio-reactive waveform
        sw = im["student_wav"]
        st_n_f = im["st_n_f"]
        for i in range(st_n_f):
            s0 = int(round(i * SR / FPS))
            s1 = min(len(sw), int(round((i + 1) * SR / FPS)))
            rms = float(np.sqrt(np.mean(sw[s0:s1] ** 2) + 1e-12)) if s1 > s0 else 0.0
            env_amp = min(1.0, rms / max(0.08, target_rms * 1.45))
            enter_p = min(1.0, 0.6 + (i + 1) / 8.0)
            fr = overlay_student_banner(paused_main, item["student"], env_amp, enter_p, f_global)
            fr = draw_subtitle_pill(fr, item["student"], role="student")
            enc.stdin.write(fr.tobytes())
            if iid == "i1" and i == st_n_f // 2:
                snaps["q1_student"] = fr.copy()
            f_global += 1

        # Short listening reaction pause
        for _ in range(react_frames):
            fr = overlay_student_banner(paused_main, item["student"], 0.06, 1.0, f_global)
            enc.stdin.write(fr.tobytes())
            f_global += 1

        # Smooth 0.47s glide-in transition
        for i in range(trans_frames):
            fr = blend_transition(paused_main, first_ans, (i + 1) / trans_frames, mode="enter")
            enc.stdin.write(fr.tobytes())
            f_global += 1

        # Browser-recorded HTML animation frames + synced subtitles
        beats_local = im["beats_local"]
        last_ans = first_ans
        for rf in range(im["ans_total_f"]):
            ok_a, afr = ans_cap.read()
            if ok_a and afr is not None:
                last_ans = afr
            sub_txt = ""
            for bl in beats_local:
                if bl["start_f"] <= rf < bl["start_f"] + bl["n_f"]:
                    sub_txt = bl["text"]
                    break
            fr = draw_subtitle_pill(last_ans, sub_txt, role="teacher")
            enc.stdin.write(fr.tobytes())
            if iid == "i1" and rf == beats_local[2]["start_f"] + int(beats_local[2]["n_f"] * 0.85):
                snaps["q1_anim"] = fr.copy()
            elif iid == "i2" and rf == beats_local[2]["start_f"] + int(beats_local[2]["n_f"] * 0.90):
                snaps["q2_anim"] = fr.copy()
            elif iid == "i3" and rf == beats_local[2]["start_f"] + int(beats_local[2]["n_f"] * 0.72):
                snaps["q3_anim"] = fr.copy()
            f_global += 1
        ans_cap.release()

        # Smooth 0.47s glide-out transition back to exact paused main frame
        for i in range(trans_frames):
            fr = blend_transition(last_ans, paused_main, (i + 1) / trans_frames, mode="exit")
            enc.stdin.write(fr.tobytes())
            if iid == "i3" and i == trans_frames // 2:
                snaps["q3_return"] = fr.copy()
            f_global += 1

    cw_cap.release()
    enc.stdin.close()
    rc = enc.wait()
    assert rc == 0, f"FFmpeg exited {rc}"

    # 5. Export 9-panel animation & transition audit sheet
    order = [
        ("main_p1", "1. 主课第 1 页 (居中优化)"),
        ("q1_student", "2. Q1 学生提问 + 实时波形"),
        ("q1_anim", "3. Q1 HTML 浏览器录制曲线动画"),
        ("main_p2", "4. 主课第 2 页 (居中优化)"),
        ("q2_anim", "5. Q2 HTML 代码与完整 5 行表格"),
        ("main_p3", "6. 主课第 3 页 (居中优化)"),
        ("q3_anim", "7. Q3 HTML 学习率双轨动画"),
        ("q3_return", "8. Q3 平滑回到主课 (50%)"),
        ("main_end", "9. 主课第 3 页结尾总结"),
    ]
    tiles = []
    for k, lbl in order:
        raw_t = snaps.get(k, MATCHING_BG.copy())
        sm = cv2.resize(raw_t, (640, 360), interpolation=cv2.INTER_AREA)
        pil_t = Image.fromarray(cv2.cvtColor(sm, cv2.COLOR_BGR2RGB))
        tdr = ImageDraw.Draw(pil_t, "RGBA")
        tdr.rounded_rectangle((10, 10, 405, 44), radius=8, fill=(15, 23, 42, 222))
        tdr.text((20, 16), lbl, font=get_font(19), fill=(248, 250, 252, 255))
        tiles.append(cv2.cvtColor(np.array(pil_t), cv2.COLOR_RGB2BGR))
    sheet_path = OUT / "natural_ppt_lecture_9f.jpg"
    cv2.imwrite(str(sheet_path), np.vstack([np.hstack(tiles[0:3]), np.hstack(tiles[3:6]), np.hstack(tiles[6:9])]), [cv2.IMWRITE_JPEG_QUALITY, 92])

    meta = json.loads(subprocess.check_output([
        FFPROBE, "-v", "error", "-show_entries", "stream=codec_type,width,height,duration,r_frame_rate",
        "-of", "json", str(out_mp4),
    ], text=True))
    summary = {
        "video_mp4": str(out_mp4),
        "pptx": str(pptx_path),
        "pptx_audit": pptx_audit,
        "pptx_preview": str(pptx_preview),
        "audit_sheet": str(sheet_path),
        "total_frames": f_global,
        "total_duration_sec": round(f_global / float(FPS), 2),
        "interruptions": [
            {
                "id": im["item"]["id"],
                "page": im["item"]["page"],
                "anchor_sec": im["anchor_sec"],
                "video_start_sec": im["video_start_sec"],
                "video_end_sec": im["video_end_sec"],
                "duration_sec": im["duration_sec"],
                "title": im["item"]["title"],
            }
            for im in inter_meta
        ],
        "ffprobe": meta,
        "elapsed_sec": round(time.time() - t_start, 1),
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
