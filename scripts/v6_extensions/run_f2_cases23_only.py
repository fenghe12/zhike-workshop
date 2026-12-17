#!/usr/bin/env python3
"""Remote F2 Cases 2 & 3 only (F1 Case 3 already completed & visually verified):
  - F2 Case 2: C++17 QuickSort real g++ -O2 compile+run + 1080p 30fps virtual-clock capture + female narration
  - F2 Case 3: Python PID Controller 3-config tuning real execution + 1080p 30fps virtual-clock capture + male narration
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["OMP_NUM_THREADS"] = "16"

V6 = Path("/root/fh2/smartcourse/v2-runtime/v6_extensions")
B = Path("/root/fh2/smartcourse/v2-runtime/m4-avatar")
R_M3 = Path("/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture")
APP_ROOT = Path("/root/fh2/smartcourse/reports/mooc-20261125/source/backend/smartcourse")
F2_OUT = V6 / "outputs/f2_code_demo"
PREV = V6 / "previews"
F2_OUT.mkdir(parents=True, exist_ok=True)
PREV.mkdir(parents=True, exist_ok=True)

os.environ.update({
    "SMARTCOURSE_M3_RUNTIME": str(R_M3),
    "TMPDIR": str(R_M3 / "tmp"),
    "TEMP": str(R_M3 / "tmp"),
    "TMP": str(R_M3 / "tmp"),
    "PLAYWRIGHT_BROWSERS_PATH": str(R_M3 / "browsers"),
    "npm_config_cache": str(R_M3 / "cache/npm"),
    "XDG_CACHE_HOME": str(R_M3 / "cache/xdg"),
    "SMARTCOURSE_FFMPEG": str(R_M3 / "bin/ffmpeg-7.0.2"),
    "SMARTCOURSE_FFPROBE": str(R_M3 / "bin/ffprobe"),
    "SMARTCOURSE_NODE": str(R_M3 / "bin/node"),
    "NODE_PATH": str(R_M3 / "node/node_modules"),
    "SMARTCOURSE_CHROMIUM": str(R_M3 / "browsers/chromium_headless_shell-1200/chrome-headless-shell-linux64/chrome-headless-shell"),
    "FONTCONFIG_FILE": str(B / "work/fonts.conf"),
    "MODELSCOPE_OFFLINE": "1",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "MODELSCOPE_CACHE": str(B / "cache/modelscope"),
    "PATH": f"{R_M3 / 'bin'}:" + os.environ.get("PATH", ""),
    "LD_LIBRARY_PATH": f"{R_M3}/lib:{R_M3}/browser-libs/usr/lib/x86_64-linux-gnu",
})

for p in [
    str(APP_ROOT),
    str(B / "envs/speech"),
    "/root/fh2/smartcourse/repos/CosyVoice-local",
    "/root/fh2/smartcourse/repos/CosyVoice-local/third_party/Matcha-TTS",
]:
    if p not in sys.path:
        sys.path.insert(0, p)

sys.modules["wetext"] = None  # type: ignore

import cv2
import numpy as np
import soundfile as sf
import torch
from cosyvoice.cli.cosyvoice import AutoModel
from app.dynamic_slide_capture import capture_dynamic_slide

torch.set_num_threads(16)
FF = str(R_M3 / "bin/ffmpeg-7.0.2")
t0 = time.time()

# --- Case 2: Real C++17 QuickSort compiled with g++ -O2 ---
CPP_CODE = r"""#include <iostream>
#include <vector>
using namespace std;

int partition(vector<int>& a, int l, int r) {
    int pivot = a[r], i = l - 1;
    for (int j = l; j < r; ++j)
        if (a[j] <= pivot) swap(a[++i], a[j]);
    swap(a[i + 1], a[r]);
    cout << "pivot=" << pivot << " -> [";
    for (int k = 0; k < (int)a.size(); ++k)
        cout << a[k] << (k + 1 < (int)a.size() ? ", " : "]\n");
    return i + 1;
}

void quicksort(vector<int>& a, int l, int r) {
    if (l >= r) return;
    int p = partition(a, l, r);
    quicksort(a, l, p - 1);
    quicksort(a, p + 1, r);
}

int main() {
    vector<int> a = {42, 17, 89, 25, 63, 11, 74, 38};
    quicksort(a, 0, (int)a.size() - 1);
    cout << "DONE: sorted 8 elements in O(n log n)\n";
}
"""
cpp_dir = F2_OUT / "cpp_sandbox"
cpp_dir.mkdir(parents=True, exist_ok=True)
cpp_src = cpp_dir / "quicksort.cpp"
cpp_bin = cpp_dir / "quicksort"
cpp_src.write_text(CPP_CODE, encoding="utf-8")
subprocess.run(["/usr/bin/g++", "-O2", "-std=c++17", str(cpp_src), "-o", str(cpp_bin)], capture_output=True, text=True, check=True)
r_res = subprocess.run([str(cpp_bin)], capture_output=True, text=True, check=True)
cpp_stdout = [ln for ln in r_res.stdout.splitlines() if ln.strip()]

cpp_states = [[42, 17, 89, 25, 63, 11, 74, 38]]
cpp_pivots = [-1]
for ln in cpp_stdout:
    if ln.startswith("pivot="):
        pv = int(ln.split("pivot=")[1].split(" ")[0])
        arr_s = ln.split("[")[1].split("]")[0]
        cpp_states.append([int(x.strip()) for x in arr_s.split(",")])
        cpp_pivots.append(pv)

def build_cpp_html(code_text: str, stdout_lines: list[str], states: list[list[int]], pivots: list[int], dur: float = 15.0) -> str:
    code_lines = code_text.strip("\n").splitlines()
    code_json = json.dumps(code_lines, ensure_ascii=False)
    out_json = json.dumps(["$ g++ -O2 -std=c++17 quicksort.cpp -o quicksort", "$ ./quicksort"] + stdout_lines, ensure_ascii=False)
    st_json = json.dumps(states)
    pv_json = json.dumps(pivots)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ width: 1920px; height: 1080px; overflow: hidden; background: #0b1120; color: #e2e8f0;
         font-family: "Noto Sans CJK SC", "PingFang SC", "DejaVu Sans", sans-serif; }}
  .topbar {{ height: 74px; background: linear-gradient(90deg, #0f172a, #1e293b); border-bottom: 1px solid #334155;
             display: flex; align-items: center; justify-content: space-between; padding: 0 36px; }}
  .title {{ font-size: 27px; font-weight: 700; color: #f8fafc; }}
  .badge {{ background: #1d4ed8; color: #fff; font-size: 17px; font-weight: 700; padding: 7px 16px; border-radius: 999px; }}
  .main {{ display: grid; grid-template-columns: 1.12fr 0.88fr; gap: 22px; padding: 22px 32px; height: 936px; }}
  .panel {{ background: #111827; border: 1px solid #334155; border-radius: 14px; display: flex; flex-direction: column; overflow: hidden; }}
  .phdr {{ height: 46px; background: #1e293b; border-bottom: 1px solid #334155; padding: 0 18px;
           display: flex; align-items: center; justify-content: space-between; font-size: 16px; font-weight: 700; color: #93c5fd; }}
  .code-area {{ flex: 1; padding: 14px 18px; font-family: "DejaVu Sans Mono", Menlo, Consolas, monospace; font-size: 19px; line-height: 1.54; }}
  .cline {{ display: flex; padding: 1px 8px; border-radius: 5px; white-space: pre; }}
  .cline.hi {{ background: rgba(245, 158, 11, 0.22); border-left: 4px solid #f59e0b; }}
  .lnum {{ width: 38px; color: #64748b; user-select: none; }}
  .right-col {{ display: flex; flex-direction: column; gap: 20px; }}
  .term-box {{ height: 375px; }}
  .term-body {{ flex: 1; padding: 14px 18px; font-family: "DejaVu Sans Mono", monospace; font-size: 17.5px; line-height: 1.52; color: #86efac; }}
  .cmd {{ color: #38bdf8; font-weight: 700; }}
  .chart-box {{ flex: 1; }}
  canvas {{ width: 100%; height: 100%; display: block; }}
  .subbar {{ height: 70px; background: #0f172a; border-top: 1px solid #1e293b; display: flex; align-items: center; justify-content: center;
             font-size: 26px; font-weight: 600; color: #f8fafc; letter-spacing: 0.02em; }}
</style>
</head>
<body>
  <div class="topbar">
    <div class="title">数据结构与算法 · C++17 快速排序编译执行与原位分区可视化</div>
    <div class="badge" id="phaseBadge">阶段 1 · 编写 C++ 分区代码</div>
  </div>
  <div class="main">
    <div class="panel">
      <div class="phdr"><span>quicksort.cpp (C++17 · g++ -O2)</span><span id="cursorStat">Line 1</span></div>
      <div class="code-area" id="codeArea"></div>
    </div>
    <div class="right-col">
      <div class="panel term-box">
        <div class="phdr"><span>Linux 终端真实编译运行输出</span><span style="color:#4ade80;">exit 0</span></div>
        <div class="term-body" id="termBody"></div>
      </div>
      <div class="panel chart-box">
        <div class="phdr"><span>数组原位分区实时演化（8 个元素）</span><span id="pivotLabel">初始数组</span></div>
        <canvas id="barCanvas" width="760" height="440"></canvas>
      </div>
    </div>
  </div>
  <div class="subbar" id="subBar">逐行编写 C++ 快速排序函数，使用末尾元素作为基准值执行原位分区。</div>
<script>
const CODE = {code_json};
const OUT = {out_json};
const STATES = {st_json};
const PIVOTS = {pv_json};
const DUR = {dur:.2f};
const codeEl = document.getElementById('codeArea');
const termEl = document.getElementById('termBody');
const badgeEl = document.getElementById('phaseBadge');
const pivotEl = document.getElementById('pivotLabel');
const subEl = document.getElementById('subBar');
const cstatEl = document.getElementById('cursorStat');
const ctx = document.getElementById('barCanvas').getContext('2d');
function esc(s) {{ return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }}

function render(ms) {{
  const t = (typeof ms === 'number' ? ms : 0) / 1000.0;
  const totalChars = CODE.reduce((a, b) => a + b.length, 0);
  const typeEnd = 6.2, hiStart = 6.2, runStart = 8.4;
  let shownChars = t >= typeEnd ? totalChars : Math.floor((t / typeEnd) * totalChars);

  let htmlCode = '', rem = shownChars, lastLine = 1;
  for (let i = 0; i < CODE.length; i++) {{
    const ln = CODE[i];
    let text = '';
    if (rem > 0) {{ text = ln.slice(0, rem); rem -= ln.length; lastLine = i + 1; }}
    const isHi = (t >= hiStart && t < runStart + 2.5) && (i >= 4 && i <= 8);
    const cur = (t < typeEnd && rem <= 0 && i + 1 === lastLine) ? '<span style="background:#38bdf8;color:#0f172a;"> </span>' : '';
    htmlCode += `<div class="cline ${{isHi ? 'hi' : ''}}"><span class="lnum">${{String(i+1).padStart(2,' ')}}</span><span>${{esc(text)}}${{cur}}</span></div>`;
  }}
  codeEl.innerHTML = htmlCode;
  cstatEl.textContent = `Line ${{lastLine}} / ${{CODE.length}} · t=${{t.toFixed(2)}}s`;

  if (t < hiStart) {{
    badgeEl.textContent = '阶段 1 · 逐行编写 C++ 分区函数';
    badgeEl.style.background = '#1d4ed8';
    subEl.textContent = '逐行编写 C++ 快速排序函数，使用末尾元素作为基准值执行原位分区。';
  }} else if (t < runStart) {{
    badgeEl.textContent = '阶段 2 · 高亮 partition 核心双指针循环';
    badgeEl.style.background = '#d97706';
    subEl.textContent = '高亮第 5 至 9 行核心分区逻辑：小于等于基准的元素依次交换至左侧。';
  }} else {{
    badgeEl.textContent = '阶段 3 · g++ -O2 真实编译运行并同步排序动画';
    badgeEl.style.background = '#059669';
    subEl.textContent = '终端执行 g++ -O2 编译运行，右侧柱状图按每次基准分割实时展示排序过程。';
  }}

  let outLines = 0;
  if (t >= runStart) {{
    outLines = Math.min(OUT.length, 1 + Math.floor(((t - runStart) / (DUR - runStart - 0.6)) * OUT.length));
  }}
  termEl.innerHTML = OUT.slice(0, outLines).map(l => `<div class="${{l.startsWith('$') ? 'cmd' : ''}}">${{esc(l)}}</div>`).join('');

  const sIdx = Math.min(STATES.length - 1, Math.max(0, outLines - 2));
  const arr = STATES[sIdx];
  const pv = PIVOTS[sIdx];
  pivotEl.textContent = sIdx === 0 ? '初始数组' : (sIdx === STATES.length - 1 ? '全部有序完成' : `第 ${{sIdx}} 次分区 · pivot = ${{pv}}`);

  ctx.clearRect(0, 0, 760, 440);
  const bw = 66, gap = 20, x0 = 48, baseY = 385;
  for (let i = 0; i < arr.length; i++) {{
    const val = arr[i];
    const bh = Math.round((val / 95) * 290);
    const x = x0 + i * (bw + gap);
    const y = baseY - bh;
    const isSorted = (sIdx === STATES.length - 1);
    const isPiv = (!isSorted && val === pv);
    ctx.fillStyle = isSorted ? '#10b981' : (isPiv ? '#f59e0b' : '#3b82f6');
    ctx.fillRect(x, y, bw, bh);
    ctx.fillStyle = '#f8fafc';
    ctx.font = '700 22px DejaVu Sans, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(String(val), x + bw / 2, y - 12);
    ctx.fillStyle = '#94a3b8';
    ctx.font = '600 16px DejaVu Sans Mono, monospace';
    ctx.fillText('a[' + i + ']', x + bw / 2, baseY + 26);
  }}
  requestAnimationFrame(render);
}}
window.__SC_READY = true;
requestAnimationFrame(render);
</script>
</body>
</html>"""

cpp_html = F2_OUT / "cpp_quicksort_scene.html"
cpp_html.write_text(build_cpp_html(CPP_CODE, cpp_stdout, cpp_states, cpp_pivots, 15.0), encoding="utf-8")
cpp_raw_mp4 = F2_OUT / "f2_case2_cpp_quicksort_raw.mp4"
res_cpp_cap = capture_dynamic_slide(cpp_html.as_uri(), 15.0, [], cpp_raw_mp4, F2_OUT / "f2_case2_cpp_tel.json")
print("[F2-C2] C++ capture done:", res_cpp_cap, flush=True)

# --- Case 3: Real Python PID Controller Multi-Parameter Tuning ---
PID_CODE = r"""import numpy as np

def sim_pid(kp, ki, kd, steps=60, dt=0.1):
    y, v, integ, prev_e, traj = 0.0, 0.0, 0.0, 1.0, []
    for _ in range(steps):
        e = 1.0 - y
        integ += e * dt
        u = kp * e + ki * integ + kd * (e - prev_e) / dt
        v += (u - 0.5 * v) * dt
        y += v * dt
        prev_e = e
        traj.append(round(y, 4))
    overshoot = max(0.0, (max(traj) - 1.0) * 100.0)
    return traj, overshoot

configs = [
    ("欠阻尼 Kp=1.8 Kd=0.1", 1.8, 0.35, 0.10),
    ("过阻尼 Kp=0.4 Kd=0.8", 0.4, 0.08, 0.80),
    ("最优组 Kp=2.2 Kd=1.3", 2.2, 0.25, 1.30),
]
for name, kp, ki, kd in configs:
    tr, ov = sim_pid(kp, ki, kd)
    print(f"{name} | overshoot={ov:5.1f}% | final={tr[-1]:.3f}")
"""
pid_dir = F2_OUT / "pid_sandbox"
pid_dir.mkdir(parents=True, exist_ok=True)
pid_src = pid_dir / "pid_tuning.py"
pid_src.write_text(PID_CODE, encoding="utf-8")
p_res = subprocess.run([sys.executable, str(pid_src)], capture_output=True, text=True, check=True)
pid_stdout = [ln for ln in p_res.stdout.splitlines() if ln.strip()]
ns = {}
exec(PID_CODE, ns)
pid_curves = [{"name": n, "traj": ns["sim_pid"](kp, ki, kd)[0], "overshoot": round(ns["sim_pid"](kp, ki, kd)[1], 1)} for n, kp, ki, kd in ns["configs"]]

def build_pid_html(code_text: str, stdout_lines: list[str], curves: list[dict], dur: float = 15.0) -> str:
    code_lines = code_text.strip("\n").splitlines()
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ width: 1920px; height: 1080px; overflow: hidden; background: #091221; color: #e2e8f0;
         font-family: "Noto Sans CJK SC", "PingFang SC", "DejaVu Sans", sans-serif; }}
  .topbar {{ height: 74px; background: linear-gradient(90deg, #0c192c, #172a45); border-bottom: 1px solid #2b456b;
             display: flex; align-items: center; justify-content: space-between; padding: 0 36px; }}
  .title {{ font-size: 27px; font-weight: 700; color: #f8fafc; }}
  .badge {{ background: #0f766e; color: #fff; font-size: 17px; font-weight: 700; padding: 7px 16px; border-radius: 999px; }}
  .main {{ display: grid; grid-template-columns: 1.05fr 0.95fr; gap: 22px; padding: 22px 32px; height: 936px; }}
  .panel {{ background: #0f1b2e; border: 1px solid #2a4365; border-radius: 14px; display: flex; flex-direction: column; overflow: hidden; }}
  .phdr {{ height: 46px; background: #16263f; border-bottom: 1px solid #2a4365; padding: 0 18px;
           display: flex; align-items: center; justify-content: space-between; font-size: 16px; font-weight: 700; color: #7dd3fc; }}
  .code-area {{ flex: 1; padding: 14px 18px; font-family: "DejaVu Sans Mono", Menlo, monospace; font-size: 18.5px; line-height: 1.54; }}
  .cline {{ display: flex; padding: 1px 8px; border-radius: 5px; white-space: pre; }}
  .cline.hi {{ background: rgba(16, 185, 129, 0.22); border-left: 4px solid #10b981; }}
  .lnum {{ width: 36px; color: #64748b; }}
  .right-col {{ display: flex; flex-direction: column; gap: 20px; }}
  .term-box {{ height: 270px; }}
  .term-body {{ flex: 1; padding: 14px 18px; font-family: "DejaVu Sans Mono", monospace; font-size: 17.5px; line-height: 1.65; color: #fde68a; }}
  .chart-box {{ flex: 1; }}
  canvas {{ width: 100%; height: 100%; display: block; }}
  .subbar {{ height: 70px; background: #0b1526; border-top: 1px solid #1e3352; display: flex; align-items: center; justify-content: center;
             font-size: 26px; font-weight: 600; color: #f8fafc; }}
</style>
</head>
<body>
  <div class="topbar">
    <div class="title">自动控制原理实验 · PID 控制器多组阻尼参数交互仿真与阶跃响应对比</div>
    <div class="badge" id="pBadge">步骤 1 · 构建离散 PID 仿真模型</div>
  </div>
  <div class="main">
    <div class="panel">
      <div class="phdr"><span>pid_tuning.py (Python 3.11 + NumPy)</span><span id="cStat">Line 1</span></div>
      <div class="code-area" id="codeArea"></div>
    </div>
    <div class="right-col">
      <div class="panel term-box">
        <div class="phdr"><span>实验参数扫描终端输出</span><span style="color:#4ade80;">3 组参数实测</span></div>
        <div class="term-body" id="termBody"></div>
      </div>
      <div class="panel chart-box">
        <div class="phdr"><span>单位阶跃响应曲线 y(t) 实时对比（目标值 = 1.0）</span><span id="curveStat">等待仿真</span></div>
        <canvas id="pidCanvas" width="820" height="545"></canvas>
      </div>
    </div>
  </div>
  <div class="subbar" id="subBar">依次测试欠阻尼、过阻尼与最优三组 PID 参数，观察系统超调量与稳态响应。</div>
<script>
const CODE = {json.dumps(code_lines, ensure_ascii=False)};
const OUT = {json.dumps(["$ python3 pid_tuning.py"] + stdout_lines, ensure_ascii=False)};
const CURVES = {json.dumps(curves, ensure_ascii=False)};
const COLORS = ['#f87171', '#60a5fa', '#34d399'];
const codeEl = document.getElementById('codeArea');
const termEl = document.getElementById('termBody');
const badgeEl = document.getElementById('pBadge');
const cstatEl = document.getElementById('cStat');
const curveEl = document.getElementById('curveStat');
const subEl = document.getElementById('subBar');
const ctx = document.getElementById('pidCanvas').getContext('2d');
function esc(s) {{ return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }}

function render(ms) {{
  const t = (typeof ms === 'number' ? ms : 0) / 1000.0;
  const totalChars = CODE.reduce((a, b) => a + b.length, 0);
  const typeEnd = 5.4;
  let shownChars = t >= typeEnd ? totalChars : Math.floor((t / typeEnd) * totalChars);
  let htmlCode = '', rem = shownChars, lastLine = 1;
  const activeCfg = t < 6.4 ? -1 : (t < 9.2 ? 0 : (t < 11.8 ? 1 : 2));
  for (let i = 0; i < CODE.length; i++) {{
    const ln = CODE[i];
    let txt = '';
    if (rem > 0) {{ txt = ln.slice(0, rem); rem -= ln.length; lastLine = i + 1; }}
    const isHi = (activeCfg === 0 && i === 15) || (activeCfg === 1 && i === 16) || (activeCfg === 2 && i === 17);
    htmlCode += `<div class="cline ${{isHi ? 'hi' : ''}}"><span class="lnum">${{String(i+1).padStart(2,' ')}}</span><span>${{esc(txt)}}</span></div>`;
  }}
  codeEl.innerHTML = htmlCode;
  cstatEl.textContent = `Line ${{lastLine}} / ${{CODE.length}} · t=${{t.toFixed(2)}}s`;

  if (t < 6.4) {{
    badgeEl.textContent = '步骤 1 · 编写离散 PID 控制方程';
    subEl.textContent = '定义比例、积分、微分三项控制律，设定三组对比参数准备扫描实验。';
  }} else if (t < 9.2) {{
    badgeEl.textContent = '步骤 2 · 实测第 1 组：欠阻尼震荡 (Kp=1.8, Kd=0.1)';
    subEl.textContent = '微分阻尼偏小导致系统出现明显超调震荡，红线反复越过目标线 1.0。';
  }} else if (t < 11.8) {{
    badgeEl.textContent = '步骤 3 · 实测第 2 组：过阻尼迟缓 (Kp=0.4, Kd=0.8)';
    subEl.textContent = '降低比例增益并增大阻尼后震荡消失，但蓝线上升过程明显缓慢。';
  }} else {{
    badgeEl.textContent = '步骤 4 · 实测第 3 组：最优平衡 (Kp=2.2, Kd=1.3)';
    subEl.textContent = '绿线兼顾快速上升与低超调，平稳贴合目标值 1.0，完成三组对照实验。';
  }}

  const nOut = t < 6.4 ? 0 : (t < 9.2 ? 2 : (t < 11.8 ? 3 : 4));
  termEl.innerHTML = OUT.slice(0, nOut).map((l, idx) => `<div style="color:${{idx===0?'#38bdf8':COLORS[idx-1]}}">${{esc(l)}}</div>`).join('');

  ctx.clearRect(0, 0, 820, 545);
  const padL = 72, padR = 32, padT = 36, padB = 56, W = 820 - padL - padR, H = 545 - padT - padB;
  ctx.strokeStyle = '#1e3a5f'; ctx.lineWidth = 1;
  for (let g = 0; g <= 5; g++) {{
    const y = padT + H - (g / 5) * H;
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + W, y); ctx.stroke();
    ctx.fillStyle = '#94a3b8'; ctx.font = '600 15px DejaVu Sans Mono'; ctx.textAlign = 'right';
    ctx.fillText((g * 0.3).toFixed(1), padL - 10, y + 5);
  }}
  const yTarget = padT + H - (1.0 / 1.5) * H;
  ctx.save(); ctx.setLineDash([8, 6]); ctx.strokeStyle = '#94a3b8'; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(padL, yTarget); ctx.lineTo(padL + W, yTarget); ctx.stroke(); ctx.restore();
  ctx.fillStyle = '#cbd5e1'; ctx.font = '700 15px Noto Sans CJK SC'; ctx.textAlign = 'left';
  ctx.fillText('目标设定值 y = 1.0', padL + 10, yTarget - 8);

  const starts = [6.4, 9.2, 11.8], durs = [2.4, 2.3, 2.4];
  let activeLabels = [];
  for (let c = 0; c < 3; c++) {{
    if (t < starts[c]) continue;
    const prog = Math.min(1.0, (t - starts[c]) / durs[c]);
    const tr = CURVES[c].traj;
    const nPts = Math.max(2, Math.floor(prog * tr.length));
    ctx.strokeStyle = COLORS[c]; ctx.lineWidth = (c === 2 ? 4.5 : 3.2);
    ctx.beginPath();
    for (let k = 0; k < nPts; k++) {{
      const px = padL + (k / (tr.length - 1)) * W;
      const py = padT + H - (Math.min(1.5, Math.max(0, tr[k])) / 1.5) * H;
      if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    }}
    ctx.stroke();
    activeLabels.push(CURVES[c].name);
  }}
  curveEl.textContent = activeLabels.length ? activeLabels[activeLabels.length - 1] : '等待参数扫描';
  for (let c = 0; c < 3; c++) {{
    const lx = padL + 16 + c * 238, ly = 524;
    ctx.fillStyle = COLORS[c]; ctx.fillRect(lx, ly - 10, 20, 6);
    ctx.fillStyle = '#e2e8f0'; ctx.font = '600 14.5px Noto Sans CJK SC'; ctx.textAlign = 'left';
    ctx.fillText(CURVES[c].name, lx + 26, ly - 3);
  }}
  requestAnimationFrame(render);
}}
window.__SC_READY = true;
requestAnimationFrame(render);
</script>
</body>
</html>"""

pid_html = F2_OUT / "pid_tuning_scene.html"
pid_html.write_text(build_pid_html(PID_CODE, pid_stdout, pid_curves, 15.0), encoding="utf-8")
pid_raw_mp4 = F2_OUT / "f2_case3_pid_tuning_raw.mp4"
res_pid_cap = capture_dynamic_slide(pid_html.as_uri(), 15.0, [], pid_raw_mp4, F2_OUT / "f2_case3_pid_tel.json")
print("[F2-C3] PID capture done:", res_pid_cap, flush=True)

# Synthesize matched female (C++) & male (PID) narration via CosyVoice 3
cosy = AutoModel(model_dir="/root/fh2/smartcourse/models/cosyvoice3-mirror")
sr = cosy.sample_rate
REF_F = str(B / "studio_v3/assets/voices/FireRedTTS_prompt_1.wav")
REF_M = str(B / "studio_v3/assets/voices/ref_male_cctv_broadcast.wav")
ZH_INST = "You are a helpful assistant. 请使用自然、清晰、适合高校课堂的普通话讲解，语速稳定，句末适当停顿。<|endofprompt|>"

def synth_narration(sentences: list[str], ref_wav: str, target_dur: float, out_wav: Path, seed_base: int) -> None:
    parts = [np.zeros(int(0.35 * sr), dtype=np.float32)]
    for i, s in enumerate(sentences):
        torch.manual_seed(seed_base + i)
        segs = [o["tts_speech"].detach().cpu().numpy().reshape(-1)
                for o in cosy.inference_instruct2(s, ZH_INST, ref_wav, stream=False, speed=1.02, text_frontend=False)]
        y = np.concatenate(segs).astype(np.float32)
        nz = np.where(np.abs(y) > 0.008)[0]
        if len(nz) > 200:
            y = y[max(0, nz[0] - int(0.02 * sr)) : min(len(y), nz[-1] + int(0.05 * sr))]
        parts.append(y)
        parts.append(np.zeros(int(0.45 * sr), dtype=np.float32))
    raw = np.concatenate(parts)
    n_tgt = int(round(target_dur * sr))
    raw = np.concatenate([raw, np.zeros(n_tgt - len(raw), dtype=np.float32)]) if len(raw) < n_tgt else raw[:n_tgt]
    tmp_w = out_wav.with_suffix(".raw.wav")
    sf.write(str(tmp_w), raw, sr, subtype="PCM_16")
    subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-i", str(tmp_w),
                    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(out_wav)], check=True)

cpp_wav = F2_OUT / "f2_case2_cpp_narration_24k.wav"
synth_narration([
    "下面演示 C 加加快速排序代码，我们以末尾元素作为基准值执行原位分区。",
    "编译运行后，右侧柱状图会随每次基准分割实时更新，直到八个元素全部有序。",
], REF_F, 15.0, cpp_wav, 6100)

pid_wav = F2_OUT / "f2_case3_pid_narration_24k.wav"
synth_narration([
    "在自动控制实验中，我们依次扫描欠阻尼、过阻尼与最优三组控制器参数。",
    "可以看到绿色最优曲线既能快速上升，又能抑制超调并平稳贴合目标值。",
], REF_M, 15.0, pid_wav, 6200)

f2_c2_final = F2_OUT / "f2_case2_cpp_quicksort_1080p_15s.mp4"
f2_c3_final = F2_OUT / "f2_case3_pid_tuning_1080p_15s.mp4"
for raw_v, wav_a, dst_v in [(cpp_raw_mp4, cpp_wav, f2_c2_final), (pid_raw_mp4, pid_wav, f2_c3_final)]:
    subprocess.run([FF, "-nostdin", "-y", "-v", "error", "-i", str(raw_v), "-i", str(wav_a),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(dst_v)], check=True)

for vid, tag, out_img in [
    (f2_c2_final, "F2-C2-CPP", PREV / "f2_case2_cpp_6f_audit.jpg"),
    (f2_c3_final, "F2-C3-PID", PREV / "f2_case3_pid_6f_audit.jpg"),
]:
    cap = cv2.VideoCapture(str(vid))
    ts_imgs = []
    for ts in [2.5, 5.5, 7.5, 9.8, 12.2, 14.4]:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(ts * 30))
        ok, fr = cap.read()
        fr = cv2.resize(fr, (640, 360))
        cv2.rectangle(fr, (0, 0), (210, 28), (15, 23, 42), -1)
        cv2.putText(fr, f"{tag} t={ts:.1f}s", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (255, 255, 255), 1, cv2.LINE_AA)
        ts_imgs.append(fr)
    cap.release()
    cv2.imwrite(str(out_img), np.vstack([np.hstack(ts_imgs[:3]), np.hstack(ts_imgs[3:])]), [int(cv2.IMWRITE_JPEG_QUALITY), 90])

(F2_OUT / "f2_extra_summary.json").write_text(json.dumps({
    "case2_cpp_stdout": cpp_stdout, "case2_mp4": str(f2_c2_final),
    "case3_pid_stdout": pid_stdout, "case3_mp4": str(f2_c3_final),
}, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"F2_CASES23_DONE elapsed={time.time()-t0:.1f}s", flush=True)
