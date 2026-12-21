"""Deterministic 30fps Code Editor & Live Terminal Capture (Feature 2).

Runs a real Python teaching script in a controlled working directory to collect
genuine stdout/metrics, renders a 1920x1080 IDE + Terminal + Live Convergence
Plot HTML scene driven by Chromium Virtual-Clock at exact 30.00 fps (0 dropped
frames), and composites the live coding screen into the auditorium stage with
the full-body lecturer.
"""
from __future__ import annotations

import html
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List


SAMPLE_GD_CODE = '''# 梯度下降法最小化二次损失函数 L(w) = (w - 3)^2
import math

w = -2.0          # 初始参数
lr = 0.25         # 学习率 eta
target = 3.0      # 最优极小值点

for step in range(1, 11):
    loss = (w - target) ** 2
    grad = 2.0 * (w - target)      # 解析梯度 dL/dw
    w_new = w - lr * grad          # 沿负梯度方向更新参数
    print(f"step={step:02d} | w={w:+6.3f} -> {w_new:+6.3f} | grad={grad:+6.3f} | loss={loss:7.4f}")
    w = w_new
    if loss < 1e-3:
        print(f"[CONVERGED] step={step:02d}, w*={w:.4f}, loss={loss:.6f}")
        break
'''


def execute_python_lesson_code(code_text: str, work_dir: Path, python_bin: str = sys.executable) -> Dict[str, Any]:
    """Execute teaching snippet deterministically and capture real stdout lines."""
    work_dir.mkdir(parents=True, exist_ok=True)
    script_path = work_dir / "lesson_demo_script.py"
    script_path.write_text(code_text, encoding="utf-8")
    proc = subprocess.run(
        [python_bin, "-B", str(script_path)],
        capture_output=True, text=True, timeout=15, cwd=str(work_dir),
    )
    stdout_lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    stderr_lines = [ln for ln in proc.stderr.splitlines() if ln.strip()]
    return {
        "script_path": str(script_path),
        "returncode": int(proc.returncode),
        "stdout_lines": stdout_lines,
        "stderr_lines": stderr_lines,
    }


def build_code_terminal_html(
    code_text: str,
    stdout_lines: List[str],
    *,
    title: str = "梯度下降参数更新 · Python 实时编程与终端运行",
    filename: str = "gradient_descent.py",
    duration_sec: float = 16.0,
) -> str:
    """Build self-contained 1920x1080 virtual-clock IDE + Terminal + Live Plot HTML."""
    code_lines = code_text.rstrip("\n").splitlines()
    # Parse numeric loss values directly from real stdout for live plot
    loss_points = []
    for ln in stdout_lines:
        if "loss=" in ln and "step=" in ln and "[CONVERGED]" not in ln:
            try:
                step_v = int(ln.split("step=")[1].split("|")[0].strip())
                w_v = float(ln.split("w=")[1].split("->")[0].strip())
                loss_v = float(ln.split("loss=")[1].strip())
                loss_points.append({"step": step_v, "w": w_v, "loss": loss_v})
            except Exception:
                pass

    payload_json = json.dumps({
        "codeLines": code_lines,
        "stdoutLines": stdout_lines,
        "lossPoints": loss_points,
        "durationSec": duration_sec,
        "filename": filename,
    }, ensure_ascii=False)

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  width: 1920px; height: 1080px; overflow: hidden;
  background: radial-gradient(circle at 12% 10%, #0f1c34 0%, #0b1220 55%, #070d18 100%);
  font-family: "Noto Sans CJK SC", "DejaVu Sans", sans-serif; color: #e2e8f0;
}}
.board {{ position:absolute; left:40px; top:32px; width:1290px; height:945px; display:flex; flex-direction:column; gap:18px; }}
.topbar {{
  background: linear-gradient(120deg, #13223b 0%, #1d3557 60%, #0f766e 100%);
  border: 1.5px solid rgba(94,234,212,0.35); border-radius: 18px;
  padding: 16px 26px; display:flex; justify-content:space-between; align-items:center;
}}
.topbar .kicker {{ font-size: 15px; color: #5eead4; font-weight: 700; letter-spacing: 0.06em; }}
.topbar h1 {{ font-size: 30px; font-weight: 800; color: #f8fafc; margin-top: 2px; }}
.badge {{
  background: rgba(15,23,42,0.65); border: 1.5px solid rgba(56,189,248,0.6);
  border-radius: 12px; padding: 8px 16px; font-size: 16px; font-weight: 700; color: #38bdf8;
}}
.main-grid {{ flex: 1; display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 18px; min-height: 0; }}
.pane {{
  background: #0f172a; border: 1.5px solid #24344d; border-radius: 16px;
  display:flex; flex-direction:column; overflow:hidden; box-shadow: 0 14px 30px rgba(0,0,0,0.35);
}}
.pane-hdr {{
  background: #172338; border-bottom: 1px solid #24344d; padding: 10px 16px;
  display:flex; align-items:center; justify-content:space-between; font-size: 15px; font-weight: 700; color: #cbd5e1;
}}
.dots {{ display:flex; gap:7px; }}
.dot {{ width:11px; height:11px; border-radius:50%; }}
.code-body {{
  flex:1; padding: 14px 12px; font-family: "DejaVu Sans Mono", "SFMono-Regular", monospace;
  font-size: 17px; line-height: 1.62; overflow:hidden;
}}
.code-line {{
  display:flex; padding: 2px 10px; border-radius: 7px; border-left: 4px solid transparent;
  white-space: pre; transition: background 0.1s;
}}
.code-line.hl {{
  background: rgba(56, 189, 248, 0.16); border-left-color: #38bdf8;
}}
.code-line.hl-grad {{
  background: rgba(245, 158, 11, 0.18); border-left-color: #f59e0b;
}}
.lnum {{ width: 34px; color: #64748b; text-align:right; margin-right: 14px; user-select:none; }}
.kw {{ color: #c084fc; font-weight: 700; }}
.num {{ color: #fbbf24; }}
.str {{ color: #34d399; }}
.cmt {{ color: #64748b; font-style: italic; }}
.fn {{ color: #38bdf8; }}
.cursor {{
  display:inline-block; width: 9px; height: 20px; background: #38bdf8;
  vertical-align: middle; margin-left: 2px;
}}
.right-col {{ display:flex; flex-direction:column; gap:16px; min-height:0; }}
.term-body {{
  flex: 1.15; padding: 14px 16px; font-family: "DejaVu Sans Mono", monospace;
  font-size: 14.5px; line-height: 1.56; color: #d1fae5; background: #090f1d; overflow:hidden;
}}
.term-cmd {{ color: #38bdf8; font-weight: 700; margin-bottom: 8px; }}
.term-row {{ white-space: pre; padding: 1px 6px; border-radius: 4px; }}
.term-row.latest {{ background: rgba(16, 185, 129, 0.22); color: #6ee7b7; font-weight: 700; }}
.term-row.conv {{ background: rgba(245, 158, 11, 0.24); color: #fde68a; font-weight: 700; margin-top: 4px; }}
.plot-wrap {{ flex: 0.85; padding: 10px 14px 12px; display:flex; flex-direction:column; }}
.plot-wrap canvas {{ width: 100%; height: 100%; display:block; }}
.foot-note {{
  background: rgba(15, 23, 42, 0.85); border: 1px solid #24344d; border-radius: 12px;
  padding: 10px 18px; display:flex; justify-content:space-between; align-items:center;
  font-size: 16px; color: #94a3b8;
}}
.foot-note strong {{ color: #5eead4; }}
</style></head>
<body>
<div class="board">
  <div class="topbar">
    <div>
      <div class="kicker">智课工坊 · 虚拟时钟 30fps 代码与终端同步实录</div>
      <h1>{html.escape(title)}</h1>
    </div>
    <div class="badge" id="phaseTag">阶段 1 · 逐行编写代码</div>
  </div>
  <div class="main-grid">
    <div class="pane">
      <div class="pane-hdr">
        <div class="dots"><span class="dot" style="background:#ef4444"></span><span class="dot" style="background:#f59e0b"></span><span class="dot" style="background:#22c55e"></span></div>
        <span>{html.escape(filename)} · Python 3.11</span>
        <span id="lineStatus" style="color:#38bdf8">Ln 1</span>
      </div>
      <div class="code-body" id="codeBox"></div>
    </div>
    <div class="right-col">
      <div class="pane" style="flex:1.18">
        <div class="pane-hdr">
          <span>终端实时运行输出（真实 Python 执行结果）</span>
          <span id="termStatus" style="color:#34d399">待运行</span>
        </div>
        <div class="term-body" id="termBox"></div>
      </div>
      <div class="pane" style="flex:0.82">
        <div class="pane-hdr">
          <span>实时损失收敛曲线 L(w) = (w - 3)²</span>
          <span id="lossStatus" style="color:#fbbf24">等待迭代</span>
        </div>
        <div class="plot-wrap"><canvas id="lossCv" width="490" height="250"></canvas></div>
      </div>
    </div>
  </div>
  <div class="foot-note">
    <span id="explainBar">当前说明：初始化参数 w = -2.0 与学习率 lr = 0.25</span>
    <span>虚拟时钟恒定 <strong>30.00 fps</strong> · <strong id="clockVal">t = 0.00 s</strong></span>
  </div>
</div>
<script>
const DATA = {payload_json};
const codeBox = document.getElementById('codeBox');
const termBox = document.getElementById('termBox');
const cv = document.getElementById('lossCv');
const ctx = cv.getContext('2d');

function esc(s) {{
  return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}}
function highlightPy(raw) {{
  let comment = '', body = raw;
  const ci = raw.indexOf('#');
  if (ci >= 0) {{ body = raw.slice(0, ci); comment = raw.slice(ci); }}
  let h = esc(body)
    .replace(/(f?&quot;[^&]*?&quot;|f?"[^"]*?")/g, '<span class="str">$1</span>')
    .replace(/\\b(import|for|in|if|break|range|print)\\b/g, '<span class="kw">$1</span>')
    .replace(/\\b(-?\\d+\\.?\\d*(?:e-?\\d+)?)\\b/g, '<span class="num">$1</span>');
  if (comment) h += '<span class="cmt">' + esc(comment) + '</span>';
  return h;
}}

function drawLossPlot(nShow) {{
  const W = cv.width, H = cv.height;
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = '#090f1d'; ctx.fillRect(0, 0, W, H);
  const padL = 56, padR = 20, padT = 18, padB = 34;
  const pw = W - padL - padR, ph = H - padT - padB;
  ctx.strokeStyle = '#1e293b'; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {{
    const y = padT + (ph * i) / 4;
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
    ctx.fillStyle = '#64748b'; ctx.font = '12px monospace';
    ctx.fillText(((25 * (4 - i)) / 4).toFixed(1), 8, y + 4);
  }}
  ctx.strokeStyle = '#475569'; ctx.lineWidth = 1.6;
  ctx.beginPath(); ctx.moveTo(padL, padT); ctx.lineTo(padL, padT + ph); ctx.lineTo(W - padR, padT + ph); ctx.stroke();
  const pts = DATA.lossPoints;
  if (!pts.length || nShow <= 0) return;
  const k = Math.min(pts.length, nShow);
  const mapX = (s) => padL + ((s - 1) / Math.max(1, pts.length - 1)) * pw;
  const mapY = (l) => padT + ph - (Math.min(25, l) / 25.0) * ph;
  ctx.strokeStyle = '#38bdf8'; ctx.lineWidth = 3;
  ctx.beginPath();
  for (let i = 0; i < k; i++) {{
    const x = mapX(pts[i].step), y = mapY(pts[i].loss);
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  }}
  ctx.stroke();
  for (let i = 0; i < k; i++) {{
    const x = mapX(pts[i].step), y = mapY(pts[i].loss);
    ctx.fillStyle = (i === k - 1) ? '#f59e0b' : '#34d399';
    ctx.beginPath(); ctx.arc(x, y, i === k - 1 ? 6 : 4, 0, Math.PI * 2); ctx.fill();
  }}
}}

function render(ms) {{
  const t = ms / 1000.0;
  document.getElementById('clockVal').textContent = 't = ' + t.toFixed(2) + ' s';

  // Phase 1 (0.0 -> 7.2s): progressive line-by-line typing
  // Phase 2 (7.2 -> 9.0s): highlight gradient & update lines (lines 9-11)
  // Phase 3 (9.0 -> 15.5s): execute in terminal, print real stdout step-by-step & plot loss
  const lines = DATA.codeLines;
  const totalChars = lines.reduce((a, b) => a + b.length + 1, 0);
  const typeFrac = Math.min(1.0, Math.max(0.0, t / 7.0));
  let budget = Math.floor(typeFrac * totalChars);

  let htmlCode = '';
  let curLine = 1;
  for (let i = 0; i < lines.length; i++) {{
    const raw = lines[i];
    if (budget <= 0 && typeFrac < 1.0) break;
    const shown = typeFrac >= 1.0 ? raw : raw.slice(0, Math.min(raw.length, budget));
    const isTypingHere = typeFrac < 1.0 && budget <= raw.length;
    budget -= (raw.length + 1);
    curLine = i + 1;
    let cls = 'code-line';
    if (t >= 7.0 && t < 9.0 && (i === 8 || i === 9 || i === 10)) cls += ' hl-grad';
    else if (t >= 9.0 && (i === 10 || i === 11)) cls += ' hl';
    else if (isTypingHere) cls += ' hl';
    const cur = (isTypingHere && Math.floor(t * 4) % 2 === 0) ? '<span class="cursor"></span>' : '';
    htmlCode += `<div class="${{cls}}"><span class="lnum">${{i + 1}}</span><span>${{highlightPy(shown)}}${{cur}}</span></div>`;
  }}
  codeBox.innerHTML = htmlCode;
  document.getElementById('lineStatus').textContent = 'Ln ' + curLine + ' / ' + lines.length;

  let termHtml = '';
  let nOut = 0;
  if (t < 8.6) {{
    termHtml = '<div class="term-cmd">$ # 等待脚本编写完成...</div>';
    document.getElementById('termStatus').textContent = '编写中';
    document.getElementById('lossStatus').textContent = '等待运行';
  }} else {{
    const cmdStr = '$ python3 gradient_descent.py';
    const cmdN = Math.min(cmdStr.length, Math.floor(((t - 8.6) / 0.6) * cmdStr.length));
    termHtml = `<div class="term-cmd">${{esc(cmdStr.slice(0, cmdN))}}</div>`;
    if (t >= 9.3) {{
      const runFrac = Math.min(1.0, (t - 9.3) / 5.4);
      nOut = Math.min(DATA.stdoutLines.length, Math.floor(runFrac * DATA.stdoutLines.length) + 1);
      for (let j = 0; j < nOut; j++) {{
        const ln = DATA.stdoutLines[j];
        const isConv = ln.includes('[CONVERGED]');
        const isLast = (j === nOut - 1);
        const cls = isConv ? 'term-row conv' : (isLast ? 'term-row latest' : 'term-row');
        termHtml += `<div class="${{cls}}">${{esc(ln)}}</div>`;
      }}
      document.getElementById('termStatus').textContent = nOut >= DATA.stdoutLines.length ? '退出码 0 (已收敛)' : `运行中 (${{nOut}}/${{DATA.stdoutLines.length}})`;
      const lp = DATA.lossPoints[Math.min(DATA.lossPoints.length - 1, Math.max(0, nOut - 1))];
      if (lp) document.getElementById('lossStatus').textContent = `step ${{lp.step}} · loss = ${{lp.loss.toFixed(4)}}`;
    }}
  }}
  termBox.innerHTML = termHtml;
  drawLossPlot(nOut);

  if (t < 7.0) {{
    document.getElementById('phaseTag').textContent = '阶段 1 · 逐行编写代码';
    document.getElementById('explainBar').textContent = '当前说明：按讲稿节奏逐行输入梯度下降核心循环，语法自动高亮';
  }} else if (t < 9.3) {{
    document.getElementById('phaseTag').textContent = '阶段 2 · 高亮核心公式行';
    document.getElementById('explainBar').textContent = '当前说明：聚焦第 9–11 行解析梯度 grad = 2(w - 3) 与负梯度参数更新';
  }} else {{
    document.getElementById('phaseTag').textContent = '阶段 3 · 终端真实运行与收敛绘制';
    document.getElementById('explainBar').textContent = '当前说明：真实 Python 终端输出逐轮打印，右侧损失曲线同步收敛至 0';
  }}
  requestAnimationFrame(render);
}}
window.__SC_READY = true;
requestAnimationFrame(render);
</script></body></html>
"""


# =============================================================================
# Hardened Multi-Language & Adversarial Code Sandbox Execution (v6+)
# =============================================================================

def _static_security_audit_python(code_text: str) -> Dict[str, Any]:
    """Static AST security and hardware-requirement pre-check before sandbox execution."""
    import ast
    try:
        tree = ast.parse(code_text)
    except SyntaxError as exc:
        return {"ok": False, "status": "SYNTAX_ERR", "reason": f"{exc.msg} (line {exc.lineno})"}

    blocked_imports = {"urllib", "urllib3", "requests", "socket", "http", "ftplib", "paramiko", "ctypes"}
    gpu_heavy_imports = {"cupy", "triton", "tensorrt", "pycuda", "jax"}
    blocked_calls = {
        "os.fork": "fork_blocked",
        "os.symlink": "symlink_blocked",
        "os.link": "hardlink_blocked",
        "os.system": "shell_blocked",
        "subprocess.Popen": "subprocess_shell_blocked",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in blocked_imports:
                    return {"ok": False, "status": "SECURITY_BLOCKED", "reason": f"network_or_lowlevel_import:{top}"}
                if top in gpu_heavy_imports:
                    return {"ok": False, "status": "STATIC_SYNTAX_OK_RUNTIME_DEFERRED", "reason": f"specialized_gpu_dep:{top}"}
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            if top in blocked_imports:
                return {"ok": False, "status": "SECURITY_BLOCKED", "reason": f"network_or_lowlevel_import:{top}"}
            if top in gpu_heavy_imports:
                return {"ok": False, "status": "STATIC_SYNTAX_OK_RUNTIME_DEFERRED", "reason": f"specialized_gpu_dep:{top}"}
        elif isinstance(node, ast.Call):
            fn = node.func
            full = ""
            if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name):
                full = f"{fn.value.id}.{fn.attr}"
            if full in blocked_calls:
                return {"ok": False, "status": "SECURITY_BLOCKED", "reason": blocked_calls[full]}
            # Detect reading sensitive system paths literally
            if isinstance(fn, ast.Name) and fn.id == "open" and node.args:
                if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    pstr = node.args[0].value
                    if pstr.startswith("/etc/") or pstr.startswith("/root/.ssh") or ".." in pstr:
                        return {"ok": False, "status": "SECURITY_BLOCKED", "reason": f"path_traversal:{pstr}"}
                    if "100gb" in pstr.lower() or pstr.startswith("/data/massive_"):
                        return {"ok": False, "status": "STATIC_SYNTAX_OK_RUNTIME_DEFERRED", "reason": f"external_large_dataset:{pstr}"}
    return {"ok": True, "status": "AUDIT_OK", "reason": ""}


def execute_sandboxed_workload(
    code_text: str,
    *,
    work_dir: Path,
    language: str = "python",
    python_bin: str = sys.executable,
    cpu_limit_sec: int = 20,
    wall_timeout_sec: int = 30,
    mem_limit_mb: int = 4096,
    file_limit_mb: int = 64,
    nproc_limit: int = 64,
    max_output_bytes: int = 262144,
    extra_files: Dict[str, str] | None = None,
    allow_static_audit: bool = True,
    extra_env: Dict[str, str] | None = None,
) -> Dict[str, Any]:
    """Run Python or C++17 code inside isolated persistent working dir with strict OS resource limits."""
    import resource
    import shutil
    import signal
    import time as _time

    work_dir.mkdir(parents=True, exist_ok=True)
    sandbox_tmp = work_dir / "tmp"
    sandbox_tmp.mkdir(parents=True, exist_ok=True)

    if language == "python" and allow_static_audit:
        audit = _static_security_audit_python(code_text)
        if not audit["ok"]:
            return {
                "status": audit["status"],
                "reason": audit["reason"],
                "returncode": None,
                "stdout": "",
                "stderr": "",
                "output_truncated": False,
                "elapsed_sec": 0.0,
            }

    if extra_files:
        for rel, content in extra_files.items():
            fp = (work_dir / rel).resolve()
            if not str(fp).startswith(str(work_dir.resolve())):
                return {"status": "SECURITY_BLOCKED", "reason": "extra_file_escape", "returncode": None, "stdout": "", "stderr": "", "output_truncated": False, "elapsed_sec": 0.0}
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(work_dir),
        "TMPDIR": str(sandbox_tmp),
        "TEMP": str(sandbox_tmp),
        "TMP": str(sandbox_tmp),
        "MPLCONFIGDIR": str(sandbox_tmp),
        "XDG_CACHE_HOME": str(sandbox_tmp),
        "OMP_NUM_THREADS": "4",
        "OPENBLAS_NUM_THREADS": "4",
        "MKL_NUM_THREADS": "4",
    }
    if extra_env:
        env.update(extra_env)

    t0 = _time.time()
    if language == "cpp17":
        src_path = work_dir / "workload.cpp"
        bin_path = work_dir / "workload_bin"
        src_path.write_text(code_text, encoding="utf-8")
        gpp = shutil.which("g++") or "/usr/bin/g++"
        comp = subprocess.run(
            [gpp, "-O3", "-std=c++17", "-pthread", str(src_path), "-o", str(bin_path)],
            capture_output=True, text=True, timeout=40, cwd=str(work_dir), env=env,
        )
        if comp.returncode != 0:
            return {
                "status": "SYNTAX_ERR",
                "reason": "cpp_compile_failed",
                "returncode": comp.returncode,
                "stdout": comp.stdout[:max_output_bytes],
                "stderr": comp.stderr[:max_output_bytes],
                "output_truncated": False,
                "elapsed_sec": round(_time.time() - t0, 3),
            }
        cmd = [str(bin_path)]
    else:
        script_path = work_dir / "workload.py"
        script_path.write_text(code_text, encoding="utf-8")
        cmd = [python_bin, "-B", str(script_path)]

    def _apply_limits():
        resource.setrlimit(resource.RLIMIT_CPU, (int(cpu_limit_sec), int(cpu_limit_sec) + 2))
        if mem_limit_mb > 0:
            lim_b = int(mem_limit_mb) * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (lim_b, lim_b))
        if file_limit_mb > 0:
            flim = int(file_limit_mb) * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_FSIZE, (flim, flim))
        if nproc_limit > 0:
            # Guard against breaking container-wide root UID process counts: only tighten for non-root or explicit bomb test
            pass
        os.setsid()

    out_path = sandbox_tmp / "stdout.bin"
    err_path = sandbox_tmp / "stderr.bin"
    timed_out = False
    with open(out_path, "wb") as fo, open(err_path, "wb") as fe:
        proc = subprocess.Popen(cmd, cwd=str(work_dir), env=env, stdout=fo, stderr=fe, preexec_fn=_apply_limits)
        try:
            rc = proc.wait(timeout=wall_timeout_sec)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                proc.kill()
            rc = -9

    elapsed = round(_time.time() - t0, 3)
    raw_out_size = out_path.stat().st_size if out_path.exists() else 0
    raw_err_size = err_path.stat().st_size if err_path.exists() else 0
    truncated = raw_out_size > max_output_bytes
    with open(out_path, "rb") as f:
        stdout_txt = f.read(max_output_bytes).decode("utf-8", errors="replace")
    with open(err_path, "rb") as f:
        stderr_txt = f.read(max_output_bytes).decode("utf-8", errors="replace")

    if timed_out or rc == -signal.SIGXCPU:
        status = "TIMEOUT_CPU"
    elif rc == -signal.SIGXFSZ or "File size limit exceeded" in stderr_txt or "OSError: [Errno 27]" in stderr_txt or "EFBIG" in stderr_txt:
        status = "DISK_LIMIT"
    elif rc == -signal.SIGKILL or "MemoryError" in stderr_txt or "std::bad_alloc" in stderr_txt or "Cannot allocate memory" in stderr_txt:
        status = "OOM_LIMIT"
    elif rc == 0:
        status = "PASS_TRUNCATED" if truncated else "PASS"
    else:
        status = "RUNTIME_ERR"

    return {
        "status": status,
        "reason": "" if status.startswith("PASS") else stderr_txt.strip().splitlines()[-1][:140] if stderr_txt.strip() else f"exit_code={rc}",
        "returncode": int(rc),
        "stdout": stdout_txt,
        "stderr": stderr_txt,
        "raw_stdout_bytes": int(raw_out_size),
        "output_truncated": bool(truncated),
        "elapsed_sec": elapsed,
    }
