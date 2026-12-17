#!/usr/bin/env python3
"""Remote Batch 1:
  - F1 Case 3: Male Aerospace Hohmann Transfer Live Board Annotation (23s, Modern Auditorium)
  - F2 Case 2: C++ QuickSort real g++ -O2 compile+run + 1080p 30fps IDE/Terminal/BarChart + female narration
  - F2 Case 3: Python PID Controller parameter tuning real execution + 1080p 30fps IDE/Terminal/StepPlot + male narration
All computed strictly on remote CPU under persistent /root/fh2/smartcourse/v2-runtime/v6_extensions/.
"""
from __future__ import annotations

import html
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
PREV = V6 / "previews"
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
from app.live_board_annotation import extract_pointing_signal_from_avatar, render_annotated_courseware
import app.temporal_video_matting as _tvm
from app.temporal_video_matting import composite_whiteboard_and_stage_videos

torch.set_num_threads(16)
FF = str(R_M3 / "bin/ffmpeg-7.0.2")
t0 = time.time()

# ============================================================================
# PART A: F1 Case 3 — Male Aerospace Hohmann Transfer Live Board Annotation (23s)
# ============================================================================
print("=== [PART A] F1 Case 3: Male Aerospace Live Board Annotation ===", flush=True)
AERO = B / "studio_v3/hd_proto/v5_male_aerospace"
F1_OUT = V6 / "outputs/f1_live_board"
F1_OUT.mkdir(parents=True, exist_ok=True)

aero_avatar = AERO / "vidu_male_aerospace_768x1344_30fps.mp4"
aero_cw = AERO / "aerospace_hohmann_courseware_1080p.mp4"
aero_bg = AERO / "modern_auditorium_1080p.png"
rect_d = json.loads((AERO / "modern_auditorium_rect.json").read_text(encoding="utf-8"))
aero_rect = [int(rect_d["x"]), int(rect_d["y"]), int(rect_d["w"]), int(rect_d["h"])]
aero_wav = AERO / "male_aerospace_master_24k.wav"
aero_srt = AERO / "male_aerospace_master.srt"

pt_aero = extract_pointing_signal_from_avatar(aero_avatar, fps=30.0)
print("[F1-C3] Male pointing intervals:", pt_aero["pointing_intervals_sec"], flush=True)

# Pixel-calibrated cues against 1920x1080 aerospace_hohmann_courseware_1080p.mp4
aero_cues = [
    # Page 1 (0 - 11.1s): First tangential burn -> elliptical Hohmann transfer arc -> GEO apogee + Vis-Viva
    {"kind": "oval", "startSec": 4.6, "drawDurSec": 0.9, "endSec": 10.9,
     "cx": 310, "cy": 605, "rx": 145, "ry": 54,
     "colorBGR": [40, 195, 255], "thickness": 8},
    {"kind": "path", "startSec": 6.1, "drawDurSec": 1.6, "endSec": 10.9,
     "points": [[505, 598], [568, 480], [728, 396], [906, 458], [1006, 588]],
     "colorBGR": [46, 72, 255], "thickness": 9, "arrowhead": True},
    {"kind": "oval", "startSec": 8.0, "drawDurSec": 0.8, "endSec": 10.9,
     "cx": 1005, "cy": 616, "rx": 88, "ry": 44,
     "colorBGR": [60, 235, 120], "thickness": 7},
    {"kind": "underline", "startSec": 9.1, "drawDurSec": 0.9, "endSec": 10.9,
     "x0": 1205, "y0": 914, "x1": 1605, "y1": 914, "double": True,
     "colorBGR": [40, 195, 255], "thickness": 6},
    # Page 2 (11.1 - 23.0s): Second burn -> circularize GEO -> 38.6% fuel savings -> PyAsk simulator
    {"kind": "underline", "startSec": 11.6, "drawDurSec": 1.0, "endSec": 22.8,
     "x0": 95, "y0": 255, "x1": 698, "y1": 255, "double": True,
     "colorBGR": [60, 235, 160], "thickness": 6},
    {"kind": "oval", "startSec": 14.2, "drawDurSec": 1.0, "endSec": 22.8,
     "cx": 1432, "cy": 738, "rx": 385, "ry": 64,
     "colorBGR": [46, 72, 255], "thickness": 9},
    {"kind": "oval", "startSec": 17.8, "drawDurSec": 0.9, "endSec": 22.8,
     "cx": 1432, "cy": 886, "rx": 376, "ry": 58,
     "colorBGR": [40, 195, 255], "thickness": 7},
]

aero_cw_ann = F1_OUT / "f1_case3_aerospace_cw_ann.mp4"
res_f1_c3_ann = render_annotated_courseware(aero_cw, aero_cw_ann, aero_cues, pointing_signal=pt_aero["signal"], ffmpeg_bin=FF)
print("[F1-C3] Annotated aerospace CW:", res_f1_c3_ann, flush=True)

# Full-frame screen fit for modern auditorium (no default white-border crop)
_orig_fit = _tvm.fit_slide_into_screen
_tvm.fit_slide_into_screen = lambda wb_fr, sw, sh, crop_box=(0, 0, 1920, 1080): _orig_fit(
    wb_fr, sw, sh, crop_box=(0, 0, wb_fr.shape[1], wb_fr.shape[0])
)

f1_c3_stage = F1_OUT / "f1_case3_aerospace_male_23s_stage.mp4"
f1_c3_wb = F1_OUT / "f1_case3_aerospace_male_23s_wb.mp4"
composite_whiteboard_and_stage_videos(
    whiteboard_video=aero_cw_ann,
    avatar_video_16x9=aero_avatar,
    stage_bg_png=aero_bg,
    stage_screen_rect=aero_rect,
    audio_wav=aero_wav,
    subtitles_srt=aero_srt,
    out_whiteboard_fusion_mp4=f1_c3_wb,
    out_stage_embedded_mp4=f1_c3_stage,
    out_panorama_lecturer_mp4=None,
    models_dir=B / "models/matting",
    fps=30,
    framing="fullbody",
    src_person_cx_ratio=0.50,
)
_tvm.fit_slide_into_screen = _orig_fit
print(f"[F1-C3] Stage done: {f1_c3_stage} ({time.time()-t0:.1f}s)", flush=True)

# Extract 6-frame audit strip for F1 Case 3
cap = cv2.VideoCapture(str(f1_c3_stage))
tiles = []
for ts in [5.5, 7.6, 10.0, 12.8, 15.8, 19.6]:
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(ts * 30))
    ok, fr = cap.read()
    fr = cv2.resize(fr, (640, 360))
    cv2.rectangle(fr, (0, 0), (195, 28), (15, 23, 42), -1)
    cv2.putText(fr, f"F1-C3 t={ts:.1f}s", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 255, 255), 1, cv2.LINE_AA)
    tiles.append(fr)
cap.release()
cv2.imwrite(str(PREV / "f1_case3_aerospace_6f_audit.jpg"), np.vstack([np.hstack(tiles[:3]), np.hstack(tiles[3:])]), [int(cv2.IMWRITE_JPEG_QUALITY), 90])

# ============================================================================
# PART B: Real C++ QuickSort (g++ -O2) + Real Python PID Simulation Execution
# ============================================================================
print("=== [PART B] F2 Case 2 (C++ QuickSort) & Case 3 (PID Simulation) ===", flush=True)
F2_OUT = V6 / "outputs/f2_code_demo"
F2_OUT.mkdir(parents=True, exist_ok=True)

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
c_res = subprocess.run(["/usr/bin/g++", "-O2", "-std=c++17", str(cpp_src), "-o", str(cpp_bin)], capture_output=True, text=True, check=True)
r_res = subprocess.run([str(cpp_bin)], capture_output=True, text=True, check=True)
cpp_stdout = [ln for ln in r_res.stdout.splitlines() if ln.strip()]
print("[F2-C2] C++ g++ -O2 real stdout:", cpp_stdout, flush=True)

# Parse array states from real stdout for live animated bar chart
cpp_states = [[42, 17, 89, 25, 63, 11, 74, 38]]
cpp_pivots = [-1]
for ln in cpp_stdout:
    if ln.startswith("pivot="):
        pv = int(ln.split("pivot=")[1].split(" ")[0])
        arr_s = ln.split("[")[1].split("]")[0]
        cpp_states.append([int(x.strip()) for x in arr_s.split(",")])
        cpp_pivots.append(pv)

def build_cpp_quicksort_html(code_text: str, stdout_lines: list[str], states: list[list[int]], pivots: list[int], dur: float = 15.0) -> str:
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

function render(t) {{
  const totalChars = CODE.reduce((a, b) => a + b.length, 0);
  const typeEnd = 6.2;
  const hiStart = 6.2, hiEnd = 8.4;
  const runStart = 8.4;
  let shownChars = t >= typeEnd ? totalChars : Math.floor((t / typeEnd) * totalChars);

  let htmlCode = '';
  let rem = shownChars;
  let lastLine = 1;
  for (let i = 0; i < CODE.length; i++) {{
    const ln = CODE[i];
    let text = '';
    if (rem > 0) {{
      text = ln.slice(0, rem);
      rem -= ln.length;
      lastLine = i + 1;
    }}
    const isHi = (t >= hiStart && t < runStart + 2.5) && (i >= 4 && i <= 8);
    const cur = (t < typeEnd && rem <= 0 && i + 1 === lastLine) ? '<span style="background:#38bdf8;color:#0f172a;"> </span>' : '';
    htmlCode += `<div class="cline ${{isHi ? 'hi' : ''}}"><span class="lnum">${{String(i+1).padStart(2,' ')}}</span><span>${{esc(text)}}${{cur}}</span></div>`;
  }}
  codeEl.innerHTML = htmlCode;
  cstatEl.textContent = `Line ${{lastLine}} / ${{CODE.length}}`;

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

  // Draw bar chart for current state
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
    ctx.beginPath();
    ctx.roundRect(x, y, bw, bh, [8, 8, 2, 2]);
    ctx.fill();
    ctx.fillStyle = '#f8fafc';
    ctx.font = '700 22px DejaVu Sans, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(String(val), x + bw / 2, y - 12);
    ctx.fillStyle = '#94a3b8';
    ctx.font = '600 16px DejaVu Sans Mono, monospace';
    ctx.fillText('a[' + i + ']', x + bw / 2, baseY + 26);
  }}
}}

let curT = 0;
function loop(ts) {{
  render(curT);
  curT = Math.min(DUR, curT + 1/30);
  requestAnimationFrame(loop);
}}
window.__smartcourseSeek = function(sec) {{ curT = sec; render(sec); }};
render(0);
window.__smartcourseReady = true;
</script>
</body>
</html>"""

cpp_html = F2_OUT / "cpp_quicksort_scene.html"
cpp_html.write_text(build_cpp_quicksort_html(CPP_CODE, cpp_stdout, cpp_states, cpp_pivots, 15.0), encoding="utf-8")
cpp_raw_mp4 = F2_OUT / "f2_case2_cpp_quicksort_raw.mp4"
res_cpp_cap = capture_dynamic_slide(cpp_html.as_uri(), 15.0, [], cpp_raw_mp4, F2_OUT / "f2_case2_cpp_tel.json")
print("[F2-C2] C++ capture done:", res_cpp_cap.get("frameCount"), "dropped:", res_cpp_cap.get("droppedFrames", 0), flush=True)

# --- Case 3: Real Python PID Controller Multi-Parameter Tuning Simulation ---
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
print("[F2-C3] Real PID stdout:", pid_stdout, flush=True)

# Also compute exact trajectories using the same function to feed the canvas plot
ns = {}
exec(PID_CODE, ns)
pid_curves = []
for name, kp, ki, kd in ns["configs"]:
    tr, ov = ns["sim_pid"](kp, ki, kd)
    pid_curves.append({"name": name, "traj": tr, "overshoot": round(ov, 1)})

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
const DUR = {dur:.2f};
const codeEl = document.getElementById('codeArea');
const termEl = document.getElementById('termBody');
const badgeEl = document.getElementById('pBadge');
const cstatEl = document.getElementById('cStat');
const curveEl = document.getElementById('curveStat');
const subEl = document.getElementById('subBar');
const ctx = document.getElementById('pidCanvas').getContext('2d');
function esc(s) {{ return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }}

function render(t) {{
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
  cstatEl.textContent = `Line ${{lastLine}} / ${{CODE.length}}`;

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
  // Grid & axes
  ctx.strokeStyle = '#1e3a5f'; ctx.lineWidth = 1;
  for (let g = 0; g <= 5; g++) {{
    const y = padT + H - (g / 5) * H;
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + W, y); ctx.stroke();
    ctx.fillStyle = '#94a3b8'; ctx.font = '600 15px DejaVu Sans Mono'; ctx.textAlign = 'right';
    ctx.fillText((g * 0.3).toFixed(1), padL - 10, y + 5);
  }}
  // Target y = 1.0 dashed line
  const yTarget = padT + H - (1.0 / 1.5) * H;
  ctx.save(); ctx.setLineDash([8, 6]); ctx.strokeStyle = '#94a3b8'; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(padL, yTarget); ctx.lineTo(padL + W, yTarget); ctx.stroke(); ctx.restore();
  ctx.fillStyle = '#cbd5e1'; ctx.font = '700 15px Noto Sans CJK SC'; ctx.textAlign = 'left';
  ctx.fillText('目标设定值 y = 1.0', padL + 10, yTarget - 8);

  const starts = [6.4, 9.2, 11.8];
  const durs = [2.4, 2.3, 2.4];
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
  // Legend
  for (let c = 0; c < 3; c++) {{
    const lx = padL + 16 + c * 238, ly = 524;
    ctx.fillStyle = COLORS[c]; ctx.fillRect(lx, ly - 10, 20, 6);
    ctx.fillStyle = '#e2e8f0'; ctx.font = '600 14.5px Noto Sans CJK SC'; ctx.textAlign = 'left';
    ctx.fillText(CURVES[c].name, lx + 26, ly - 3);
  }}
}}

let curT = 0;
window.__smartcourseSeek = function(sec) {{ curT = sec; render(sec); }};
render(0);
window.__smartcourseReady = true;
</script>
</body>
</html>"""

pid_html = F2_OUT / "pid_tuning_scene.html"
pid_html.write_text(build_pid_html(PID_CODE, pid_stdout, pid_curves, 15.0), encoding="utf-8")
pid_raw_mp4 = F2_OUT / "f2_case3_pid_tuning_raw.mp4"
res_pid_cap = capture_dynamic_slide(pid_html.as_uri(), 15.0, [], pid_raw_mp4, F2_OUT / "f2_case3_pid_tel.json")
print("[F2-C3] PID capture done:", res_pid_cap.get("frameCount"), "dropped:", res_pid_cap.get("droppedFrames", 0), flush=True)

# ============================================================================
# PART C: Synthesize matched real human voiceover for F2 Case 2 (female) & Case 3 (male)
# ============================================================================
print("=== [PART C] CosyVoice 3 narration for F2 Case 2 & Case 3 ===", flush=True)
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
    # Pad or gently fit to target_dur
    n_tgt = int(round(target_dur * sr))
    if len(raw) < n_tgt:
        raw = np.concatenate([raw, np.zeros(n_tgt - len(raw), dtype=np.float32)])
    else:
        raw = raw[:n_tgt]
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

# Audit contact sheets for F2 Case 2 & Case 3
for vid, tag, out_img in [
    (f2_c2_final, "F2-C2-CPP", PREV / "f2_case2_cpp_6f_audit.jpg"),
    (f2_c3_final, "F2-C3-PID", PREV / "f2_case3_pid_6f_audit.jpg"),
]:
    cap = cv2.VideoCapture(str(vid))
    ts_list = [2.5, 5.5, 7.5, 9.8, 12.2, 14.4]
    ts_imgs = []
    for ts in ts_list:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(ts * 30))
        ok, fr = cap.read()
        fr = cv2.resize(fr, (640, 360))
        cv2.rectangle(fr, (0, 0), (210, 28), (15, 23, 42), -1)
        cv2.putText(fr, f"{tag} t={ts:.1f}s", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (255, 255, 255), 1, cv2.LINE_AA)
        ts_imgs.append(fr)
    cap.release()
    cv2.imwrite(str(out_img), np.vstack([np.hstack(ts_imgs[:3]), np.hstack(ts_imgs[3:])]), [int(cv2.IMWRITE_JPEG_QUALITY), 90])

(F2_OUT / "f2_extra_summary.json").write_text(json.dumps({
    "case2_cpp_stdout": cpp_stdout,
    "case2_mp4": str(f2_c2_final),
    "case3_pid_stdout": pid_stdout,
    "case3_mp4": str(f2_c3_final),
}, ensure_ascii=False, indent=2), encoding="utf-8")

print(f"BATCH1_F1_F2_ALL_DONE elapsed={time.time()-t0:.1f}s", flush=True)
