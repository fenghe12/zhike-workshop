"""Interactive offline-playable SVG/Canvas browser courseware sharing the unified scene model (Phase 6 / F10).

Emits ONLY the active course domain's live JS calculator, SVG/table renderer, and parameter sliders
(preventing cross-course contamination), with play/pause/scrub/prev/next/replay/undo/reset/return-to-main,
branching history inspection, and explicit offline unavailable status for freeform questions.
"""
from __future__ import annotations

import base64
import html
import json
from pathlib import Path
from typing import Any

from smartcourse.schemas.models import TurnExecutionArtifact


def _maybe_data_uri(file_path: str | Path | None, mime: str, max_bytes: int = 1_500_000) -> str:
    if not file_path:
        return ""
    p = Path(file_path)
    if not p.is_file():
        return ""
    # Compress WAV speech to compact 24kbps MP3 via ffmpeg for lightweight self-contained offline HTML playback
    if mime == "audio/wav" and p.suffix.lower() == ".wav":
        import subprocess

        try:
            pr = subprocess.run(
                ["ffmpeg", "-nostdin", "-v", "error", "-i", str(p), "-ac", "1", "-ar", "16000", "-b:a", "24k", "-f", "mp3", "pipe:1"],
                capture_output=True,
                timeout=20,
            )
            if pr.returncode == 0 and pr.stdout and len(pr.stdout) <= max_bytes:
                return f"data:audio/mpeg;base64,{base64.b64encode(pr.stdout).decode('ascii')}"
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            pass
    if p.stat().st_size > max_bytes:
        return ""
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _infer_domain_from_artifacts(artifacts: list[TurnExecutionArtifact]) -> str:
    for a in artifacts:
        d = a.derived_d or {}
        if "activate_b.y" in d or "sample_a.z" in d or "sum_a.z" in d:
            return "neural_networks_mp"
        if "trajectory.ws" in d or "stability.contraction" in d:
            return "neural_networks_optimization"
        if "det_a.det" in d or "product.c00" in d:
            return "linear_algebra"
        if "posterior.posterior" in d or "joint.tp" in d:
            return "probability_statistics"
        if "dp_opt.dp_value" in d or "dp_value" in d:
            return "algorithms_dp"
    return "general_stem"


def _domain_js_bundle(domain: str) -> str:
    """Return domain-isolated JS (computeDomain, renderInteractiveScene, sliderSpecs) with zero cross-course text."""
    if domain == "neural_networks_mp":
        return r"""
function computeDomain(th) {
  const w = (th.w || [0.6, 0.5, 0.4]).map(Number);
  const xa = (th.x_a || [1, 1, 0]).map(Number);
  const xb = (th.x_b || [0, 1, 0]).map(Number);
  const theta = Number(th.theta ?? 1.0);
  const za = roundN(w[0]*xa[0] + w[1]*xa[1] + w[2]*xa[2], 3);
  const zb = roundN(w[0]*xb[0] + w[1]*xb[1] + w[2]*xb[2], 3);
  const ya = za >= theta ? 1 : 0;
  const yb = zb >= theta ? 1 : 0;
  return { w, xa, xb, theta, za, zb, ya, yb };
}
function sliderSpecsFor(th) {
  return [
    { key: 'theta', label: '阈值 θ', min: 0.0, max: 2.0, step: 0.1, get: t => Number(t.theta ?? 1.0), set: (t, v) => { t.theta = v; } },
    { key: 'w2', label: '权重 w2', min: -1.0, max: 1.5, step: 0.1, get: t => Number((t.w || [0.6,0.5,0.4])[1]), set: (t, v) => { t.w = [...(t.w || [0.6,0.5,0.4])]; t.w[1] = v; } },
  ];
}
function renderInteractiveScene(th, prevTh) {
  const res = computeDomain(th);
  const prevRes = prevTh ? computeDomain(prevTh) : res;
  const fBar = document.getElementById('formulaBar');
  const lSvg = document.getElementById('leftSvg');
  const rSvg = document.getElementById('rightSvg');
  const tWrap = document.getElementById('tableWrap');
  const lPane = document.getElementById('leftPane');
  const rPane = document.getElementById('rightPane');
  const tPane = document.getElementById('tablePane');
  fBar.className = 'formula-bar'; lPane.className = 'viz-pane'; rPane.className = 'viz-pane'; tPane.className = 'viz-pane';
  const bFlip = res.yb !== prevRes.yb;
  const thChanged = res.theta !== prevRes.theta;
  const wChanged = JSON.stringify(res.w) !== JSON.stringify(prevRes.w);
  if (bFlip) { rPane.classList.add('hi'); tPane.classList.add('hi'); }
  if (wChanged) lPane.classList.add('hi');
  document.getElementById('leftPaneTitle').textContent = 'M-P 模型结构（B组示例）';
  document.getElementById('rightPaneTitle').textContent = '阶跃激活函数曲线';
  document.getElementById('tablePaneTitle').textContent = '样本对比与逻辑门真值判定';
  fBar.textContent = `加权和 z = w·x，w=[${res.w.join(', ')}]，阈值 θ=${res.theta}；A组 z=${res.za} → y=${res.ya}，B组 z=${res.zb} → y=${res.yb}`;

  const colW2 = wChanged ? CFG.colors.amber : CFG.colors.ink;
  const colOut = bFlip ? CFG.colors.amber : CFG.colors.ink;
  const fillOut = bFlip ? '#FEF3C7' : CFG.colors.mint;
  lSvg.innerHTML = `
    <defs><marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="${CFG.colors.ink}"/></marker></defs>
    <line x1="92" y1="55" x2="185" y2="120" stroke="${CFG.colors.ink}" stroke-width="2" marker-end="url(#arr)"/>
    <line x1="92" y1="130" x2="185" y2="130" stroke="${colW2}" stroke-width="${wChanged ? 3.5 : 2}" marker-end="url(#arr)"/>
    <line x1="92" y1="205" x2="185" y2="140" stroke="${CFG.colors.ink}" stroke-width="2" marker-end="url(#arr)"/>
    <line x1="255" y1="130" x2="310" y2="130" stroke="${CFG.colors.ink}" stroke-width="2" marker-end="url(#arr)"/>
    <line x1="400" y1="130" x2="445" y2="130" stroke="${colOut}" stroke-width="2.2" marker-end="url(#arr)"/>
    <circle cx="62" cy="55" r="28" fill="${CFG.colors.mint}" stroke="${CFG.colors.ink}" stroke-width="2"/><text x="62" y="60" text-anchor="middle" font-size="14">x1=${res.xb[0]}</text>
    <circle cx="62" cy="130" r="28" fill="${CFG.colors.mint}" stroke="${CFG.colors.ink}" stroke-width="2"/><text x="62" y="135" text-anchor="middle" font-size="14">x2=${res.xb[1]}</text>
    <circle cx="62" cy="205" r="28" fill="${CFG.colors.mint}" stroke="${CFG.colors.ink}" stroke-width="2"/><text x="62" y="210" text-anchor="middle" font-size="14">x3=${res.xb[2]}</text>
    <text x="132" y="74" font-size="13" fill="${CFG.colors.ink}">w1=${res.w[0]}</text>
    <text x="132" y="122" font-size="13" font-weight="${wChanged ? 700 : 400}" fill="${colW2}">w2=${res.w[1]}</text>
    <text x="132" y="186" font-size="13" fill="${CFG.colors.ink}">w3=${res.w[2]}</text>
    <circle cx="220" cy="130" r="34" fill="${wChanged ? '#FEF3C7' : CFG.colors.lav}" stroke="${wChanged ? CFG.colors.amber : CFG.colors.ink}" stroke-width="2.4"/><text x="220" y="135" text-anchor="middle" font-size="14" font-weight="700">Σ=${res.zb}</text>
    <rect x="315" y="98" width="82" height="64" rx="4" fill="${thChanged ? '#FEF3C7' : '#F0F4FD'}" stroke="${thChanged ? CFG.colors.amber : CFG.colors.ink}" stroke-width="2.4"/><text x="356" y="135" text-anchor="middle" font-size="15" font-weight="700">θ=${res.theta}</text>
    <circle cx="480" cy="130" r="30" fill="${fillOut}" stroke="${colOut}" stroke-width="2.5"/><text x="480" y="135" text-anchor="middle" font-size="15" font-weight="700" fill="${colOut}">y=${res.yb}</text>
  `;

  const xMap = v => 55 + ((Math.max(-0.5, Math.min(2.1, v)) + 0.5) / 2.6) * 440;
  const yMap = v => 210 - v * 145;
  const tx = xMap(res.theta), ptx = xMap(prevRes.theta);
  const ax = xMap(res.za), ay = yMap(res.ya);
  const bx = xMap(res.zb), by = yMap(res.yb);
  rSvg.innerHTML = `
    <line x1="55" y1="210" x2="505" y2="210" stroke="${CFG.colors.ink}" stroke-width="2"/>
    <line x1="55" y1="40" x2="55" y2="210" stroke="${CFG.colors.ink}" stroke-width="2"/>
    ${[-0.5, 0.0, 0.5, 1.0, 1.5, 2.0].map(tk => `<line x1="${xMap(tk)}" y1="206" x2="${xMap(tk)}" y2="215" stroke="${CFG.colors.ink}"/><text x="${xMap(tk)}" y="232" text-anchor="middle" font-size="12">${tk.toFixed(1)}</text>`).join('')}
    <text x="42" y="214" text-anchor="end" font-size="12">0</text><text x="42" y="70" text-anchor="end" font-size="12">1</text>
    ${thChanged ? `<line x1="${ptx}" y1="45" x2="${ptx}" y2="210" stroke="#94A3B8" stroke-dasharray="5,4" stroke-width="1.8"/>` : ''}
    <polyline points="55,210 ${tx},210 ${tx},65 505,65" fill="none" stroke="${CFG.colors.accent}" stroke-width="3"/>
    <line x1="${tx}" y1="42" x2="${tx}" y2="210" stroke="${CFG.colors.amber}" stroke-dasharray="6,4" stroke-width="2.4"/>
    <text x="${tx}" y="32" text-anchor="middle" font-size="13" font-weight="700" fill="${CFG.colors.amber}">θ=${res.theta}</text>
    <circle cx="${ax}" cy="${ay}" r="7" fill="${CFG.colors.accent}"/><text x="${Math.min(450, ax + 12)}" y="${ay - 12}" font-size="13" font-weight="700" fill="${CFG.colors.accent}">A(${res.za},${res.ya})</text>
    <circle cx="${bx}" cy="${by}" r="${bFlip ? 12 : 7}" fill="none" stroke="${CFG.colors.amber}" stroke-width="${bFlip ? 2.5 : 0}"/>
    <circle cx="${bx}" cy="${by}" r="7" fill="${bFlip ? CFG.colors.amber : CFG.colors.accent}"/><text x="${Math.max(70, bx - 10)}" y="${by - 15}" font-size="13" font-weight="700" fill="${bFlip ? CFG.colors.amber : CFG.colors.accent}">B(${res.zb},${res.yb})</text>
  `;

  const curTurnObj = (typeof TURNS !== 'undefined' && typeof curTurn !== 'undefined') ? (TURNS[curTurn] || {}) : {};
  const scList = Array.isArray(curTurnObj.evaluated_scenarios) ? curTurnObj.evaluated_scenarios : [];
  if (scList.length >= 2 && JSON.stringify(th) === JSON.stringify(curTurnObj.theta_after || {})) {
    tWrap.innerHTML = `<table class="data-tbl">
      <tr><th>情形</th><th>参数配置</th><th>样本A (z → y)</th><th>样本B (z → y)</th><th>激活状态</th></tr>
      ${scList.map((sc, i) => {
        const sRes = computeDomain(sc.theta_after || th);
        return `<tr class="row-hi"><td>情形${i + 1}</td><td>w=[${sRes.w.join(', ')}], θ=${sRes.theta}</td><td>A: ${sRes.za} → ${sRes.ya}</td><td>B: ${sRes.zb} → ${sRes.yb}</td><td>A${sRes.ya ? '激活' : '未激活'}/B${sRes.yb ? '激活' : '未激活'}</td></tr>`;
      }).join('')}
    </table>`;
  } else {
    tWrap.innerHTML = `<table class="data-tbl">
      <tr><th>样本</th><th>输入 x</th><th>加权和 z</th><th>与阈值 θ=${res.theta} 比较</th><th>输出 y</th></tr>
      <tr><td>A组</td><td>[${res.xa.join(', ')}]</td><td>${res.za}</td><td>${res.za} ${res.za >= res.theta ? '≥' : '<'} ${res.theta}</td><td>${res.ya}</td></tr>
      <tr class="${bFlip ? 'row-hi' : ''}"><td>B组</td><td>[${res.xb.join(', ')}]</td><td>${res.zb}</td><td>${res.zb} ${res.zb >= res.theta ? '≥' : '<'} ${res.theta}</td><td class="${bFlip ? 'cell-hi' : ''}">${res.yb}</td></tr>
    </table>`;
  }
}
"""

    if domain == "neural_networks_optimization":
        return r"""
function computeDomain(th) {
  const w0 = Number(th.w0 ?? 1.8), lr = Number(th.lr ?? 0.15), steps = Number(th.steps ?? 6);
  const ws = [roundN(w0, 3)], losses = [roundN(w0*w0, 3)];
  let w = w0;
  for (let i = 0; i < steps; i++) {
    w = Math.max(-50, Math.min(50, w - lr * 2 * w));
    ws.push(roundN(w, 3)); losses.push(roundN(w*w, 3));
  }
  const contraction = roundN(Math.abs(1 - 2 * lr), 3);
  return { w0, lr, steps, ws, losses, contraction, stable: contraction < 1.0, oscillates: lr > 0.5, final_w: ws[ws.length-1], final_loss: losses[losses.length-1] };
}
function sliderSpecsFor(th) {
  return [
    { key: 'lr', label: '学习率 η', min: 0.05, max: 1.25, step: 0.05, get: t => Number(t.lr ?? 0.15), set: (t, v) => { t.lr = v; } },
    { key: 'w0', label: '初始参数 w0', min: -2.2, max: 2.2, step: 0.2, get: t => Number(t.w0 ?? 1.8), set: (t, v) => { t.w0 = v; } },
  ];
}
function renderInteractiveScene(th, prevTh) {
  const res = computeDomain(th);
  const fBar = document.getElementById('formulaBar'), lSvg = document.getElementById('leftSvg'), rSvg = document.getElementById('rightSvg'), tWrap = document.getElementById('tableWrap');
  const lPane = document.getElementById('leftPane'), rPane = document.getElementById('rightPane'), tPane = document.getElementById('tablePane');
  fBar.className = 'formula-bar'; lPane.className = 'viz-pane'; rPane.className = 'viz-pane'; tPane.className = 'viz-pane';
  const reg = !res.stable ? '发散增大' : (res.oscillates ? '震荡趋稳' : '单调平稳下降');
  if (!res.stable || res.oscillates) { rPane.classList.add('hi'); fBar.classList.add('alert'); }
  document.getElementById('leftPaneTitle').textContent = '单步梯度更新计算图';
  document.getElementById('rightPaneTitle').textContent = `损失抛物线与迭代轨迹（${reg}）`;
  document.getElementById('tablePaneTitle').textContent = '迭代步数值表';
  fBar.textContent = `L(w)=w²，学习率 η=${res.lr}，收缩因子 |1-2η|=${res.contraction}（${reg}），终点 w=${res.final_w}，L=${res.final_loss}`;
  const g0 = roundN(2 * res.w0, 2), w1 = res.ws[1] ?? res.w0;
  lSvg.innerHTML = `
    <circle cx="72" cy="130" r="32" fill="${CFG.colors.mint}" stroke="${CFG.colors.ink}" stroke-width="2"/><text x="72" y="135" text-anchor="middle" font-size="13">w0=${res.w0}</text>
    <line x1="106" y1="130" x2="165" y2="130" stroke="${CFG.colors.ink}" stroke-width="2"/>
    <circle cx="202" cy="130" r="34" fill="${CFG.colors.lav}" stroke="${CFG.colors.ink}" stroke-width="2"/><text x="202" y="135" text-anchor="middle" font-size="13">g=${g0}</text>
    <line x1="238" y1="130" x2="296" y2="130" stroke="${CFG.colors.amber}" stroke-width="3"/>
    <rect x="300" y="96" width="84" height="68" rx="4" fill="#FEF3C7" stroke="${CFG.colors.amber}" stroke-width="2.5"/><text x="342" y="135" text-anchor="middle" font-size="14" font-weight="700">η=${res.lr}</text>
    <line x1="386" y1="130" x2="436" y2="130" stroke="${CFG.colors.ink}" stroke-width="2"/>
    <circle cx="472" cy="130" r="34" fill="#FEF3C7" stroke="${CFG.colors.amber}" stroke-width="2.5"/><text x="472" y="135" text-anchor="middle" font-size="13" font-weight="700">w1=${w1}</text>
  `;
  const xMap = v => 55 + ((Math.max(-2.6, Math.min(2.6, v)) + 2.6) / 5.2) * 440;
  const yMap = v => 212 - (Math.min(6.2, Math.max(0, v)) / 6.2) * 165;
  let paraPts = [];
  for (let i = -26; i <= 26; i++) { const x = i * 0.1; paraPts.push(`${xMap(x)},${yMap(x*x)}`); }
  const trajPts = res.ws.slice(0, 6).map((w, i) => `${xMap(w)},${yMap(res.losses[i])}`).join(' ');
  rSvg.innerHTML = `
    <line x1="55" y1="212" x2="500" y2="212" stroke="${CFG.colors.ink}" stroke-width="2"/>
    <line x1="${xMap(0)}" y1="36" x2="${xMap(0)}" y2="212" stroke="${CFG.colors.amber}" stroke-dasharray="5,4" stroke-width="1.8"/>
    <polyline points="${paraPts.join(' ')}" fill="none" stroke="#94A3B8" stroke-dasharray="5,4" stroke-width="2"/>
    <polyline points="${trajPts}" fill="none" stroke="${CFG.colors.primary}" stroke-width="2.8"/>
    ${res.ws.slice(0, 5).map((w, i) => `<circle cx="${xMap(w)}" cy="${yMap(res.losses[i])}" r="6" fill="${i === 0 ? CFG.colors.primary : CFG.colors.amber}"/><text x="${xMap(w)}" y="${Math.max(24, yMap(res.losses[i]) - 11)}" text-anchor="middle" font-size="11" fill="${CFG.colors.ink}">w${i}=${w}</text>`).join('')}
  `;
  tWrap.innerHTML = `<table class="data-tbl">
    <tr><th>步数</th><th>参数 w_t</th><th>损失 L(w_t)</th><th>收缩因子 |1-2η|</th><th>稳定状态</th></tr>
    ${[0, 1, 2, res.ws.length - 1].map(i => `<tr class="${i === res.ws.length - 1 ? 'row-hi' : ''}"><td>t=${i}</td><td>${res.ws[i]}</td><td>${res.losses[i]}</td><td>${res.contraction}</td><td class="${i === res.ws.length - 1 && !res.stable ? 'cell-hi' : ''}">${reg}</td></tr>`).join('')}
  </table>`;
}
"""

    if domain == "linear_algebra":
        return r"""
function computeDomain(th) {
  const a00 = Number(th.a00 ?? 1.2), a01 = Number(th.a01 ?? 0.5), a10 = Number(th.a10 ?? 0.8), a11 = Number(th.a11 ?? 1.5);
  const b00 = Number(th.b00 ?? 2.0), b01 = Number(th.b01 ?? 1.0), b10 = Number(th.b10 ?? 0.0), b11 = Number(th.b11 ?? 3.0);
  const det = roundN(a00*a11 - a01*a10, 3);
  const c00 = roundN(a00*b00 + a01*b10, 2), c01 = roundN(a00*b01 + a01*b11, 2);
  const c10 = roundN(a10*b00 + a11*b10, 2), c11 = roundN(a10*b01 + a11*b11, 2);
  return { a00, a01, a10, a11, det, invertible: Math.abs(det) > 0.05, c00, c01, c10, c11, trace: roundN(c00 + c11, 2) };
}
function sliderSpecsFor(th) {
  return [
    { key: 'a00', label: 'a00', min: -2.0, max: 2.5, step: 0.1, get: t => Number(t.a00 ?? 1.2), set: (t, v) => { t.a00 = v; } },
    { key: 'a01', label: 'a01', min: -2.0, max: 2.5, step: 0.1, get: t => Number(t.a01 ?? 0.5), set: (t, v) => { t.a01 = v; } },
    { key: 'a10', label: 'a10', min: -2.0, max: 2.5, step: 0.1, get: t => Number(t.a10 ?? 0.8), set: (t, v) => { t.a10 = v; } },
    { key: 'a11', label: 'a11', min: -2.0, max: 2.5, step: 0.1, get: t => Number(t.a11 ?? 1.5), set: (t, v) => { t.a11 = v; } },
  ];
}
function renderInteractiveScene(th, prevTh) {
  const res = computeDomain(th);
  const fBar = document.getElementById('formulaBar'), lSvg = document.getElementById('leftSvg'), rSvg = document.getElementById('rightSvg'), tWrap = document.getElementById('tableWrap');
  const lPane = document.getElementById('leftPane'), rPane = document.getElementById('rightPane'), tPane = document.getElementById('tablePane');
  fBar.className = 'formula-bar'; lPane.className = 'viz-pane'; rPane.className = 'viz-pane hi'; tPane.className = 'viz-pane';
  const orient = !res.invertible ? '奇异退化（面积=0）' : (res.det < 0 ? '反射翻转定向' : '保持定向');
  document.getElementById('leftPaneTitle').textContent = '基向量变换映射';
  document.getElementById('rightPaneTitle').textContent = `单位正方形几何变换（${orient}）`;
  document.getElementById('tablePaneTitle').textContent = '矩阵乘积 C = A × B 与行列式';
  fBar.textContent = `A = [[${res.a00}, ${res.a01}], [${res.a10}, ${res.a11}]]，行列式 det(A) = ${res.det}，面积缩放 |det| = ${roundN(Math.abs(res.det), 3)}（${orient}）`;
  lSvg.innerHTML = `
    <circle cx="80" cy="80" r="30" fill="${CFG.colors.mint}" stroke="${CFG.colors.ink}" stroke-width="2"/><text x="80" y="85" text-anchor="middle" font-size="13">e1(1,0)</text>
    <circle cx="80" cy="180" r="30" fill="${CFG.colors.mint}" stroke="${CFG.colors.ink}" stroke-width="2"/><text x="80" y="185" text-anchor="middle" font-size="13">e2(0,1)</text>
    <rect x="210" y="95" width="110" height="70" rx="5" fill="#FEF3C7" stroke="${CFG.colors.amber}" stroke-width="2.4"/><text x="265" y="135" text-anchor="middle" font-size="14" font-weight="700">det=${res.det}</text>
    <circle cx="445" cy="80" r="36" fill="${CFG.colors.lav}" stroke="${CFG.colors.primary}" stroke-width="2.2"/><text x="445" y="85" text-anchor="middle" font-size="12" font-weight="700">(${res.a00},${res.a10})</text>
    <circle cx="445" cy="180" r="36" fill="${CFG.colors.lav}" stroke="${CFG.colors.amber}" stroke-width="2.2"/><text x="445" y="185" text-anchor="middle" font-size="12" font-weight="700">(${res.a01},${res.a11})</text>
    <line x1="112" y1="85" x2="208" y2="120" stroke="${CFG.colors.ink}" stroke-width="2"/>
    <line x1="112" y1="175" x2="208" y2="140" stroke="${CFG.colors.ink}" stroke-width="2"/>
    <line x1="322" y1="120" x2="408" y2="85" stroke="${CFG.colors.primary}" stroke-width="2.5"/>
    <line x1="322" y1="140" x2="408" y2="175" stroke="${CFG.colors.amber}" stroke-width="2.5"/>
  `;
  const xMap = v => 180 + v * 72, yMap = v => 175 - v * 58;
  const unitPts = [[0,0],[1,0],[1,1],[0,1]].map(p => `${xMap(p[0])},${yMap(p[1])}`).join(' ');
  const transPts = [[0,0],[res.a00,res.a10],[res.a00+res.a01,res.a10+res.a11],[res.a01,res.a11]].map(p => `${xMap(p[0])},${yMap(p[1])}`).join(' ');
  rSvg.innerHTML = `
    <line x1="30" y1="${yMap(0)}" x2="510" y2="${yMap(0)}" stroke="#94A3B8" stroke-width="1.5"/>
    <line x1="${xMap(0)}" y1="18" x2="${xMap(0)}" y2="245" stroke="#94A3B8" stroke-width="1.5"/>
    <polygon points="${unitPts}" fill="rgba(148,163,184,0.18)" stroke="#64748B" stroke-dasharray="5,4" stroke-width="2"/>
    <polygon points="${transPts}" fill="${res.det < 0 ? 'rgba(217,119,6,0.22)' : 'rgba(0,102,179,0.22)'}" stroke="${res.det < 0 ? CFG.colors.amber : CFG.colors.primary}" stroke-width="2.8"/>
    <line x1="${xMap(0)}" y1="${yMap(0)}" x2="${xMap(res.a00)}" y2="${yMap(res.a10)}" stroke="${CFG.colors.primary}" stroke-width="3.2"/>
    <line x1="${xMap(0)}" y1="${yMap(0)}" x2="${xMap(res.a01)}" y2="${yMap(res.a11)}" stroke="${CFG.colors.amber}" stroke-width="3.2"/>
    <text x="${xMap(res.a00)+8}" y="${yMap(res.a10)-6}" font-size="12" font-weight="700" fill="${CFG.colors.primary}">e1'(${res.a00},${res.a10})</text>
    <text x="${xMap(res.a01)+8}" y="${yMap(res.a11)-6}" font-size="12" font-weight="700" fill="${CFG.colors.amber}">e2'(${res.a01},${res.a11})</text>
  `;
  tWrap.innerHTML = `<table class="data-tbl">
    <tr><th>矩阵行</th><th>列 1</th><th>列 2</th><th>行列式 det(A)</th><th>几何性质</th></tr>
    <tr class="row-hi"><td>C 第1行</td><td>${res.c00}</td><td>${res.c01}</td><td class="cell-hi">${res.det}</td><td>${orient}</td></tr>
    <tr><td>C 第2行</td><td>${res.c10}</td><td>${res.c11}</td><td>tr(AB)=${res.trace}</td><td>${res.invertible ? '可逆' : '奇异不可逆'}</td></tr>
  </table>`;
}
"""

    if domain == "probability_statistics":
        return r"""
function computeDomain(th) {
  const prior = Number(th.prior ?? 0.05), sens = Number(th.sensitivity ?? 0.90), spec = Number(th.specificity ?? 0.90);
  const tp = roundN(prior * sens, 4), fp = roundN((1 - prior) * (1 - spec), 4), p_pos = roundN(tp + fp, 4);
  const posterior = roundN(tp / Math.max(p_pos, 1e-6), 4);
  return { prior, sens, spec, tp, fp, p_pos, posterior, majority: posterior >= 0.5 };
}
function sliderSpecsFor(th) {
  return [
    { key: 'prior', label: '先验 P(D)', min: 0.02, max: 0.60, step: 0.02, get: t => Number(t.prior ?? 0.05), set: (t, v) => { t.prior = v; } },
    { key: 'sensitivity', label: '灵敏度', min: 0.50, max: 0.99, step: 0.01, get: t => Number(t.sensitivity ?? 0.90), set: (t, v) => { t.sensitivity = v; } },
    { key: 'specificity', label: '特异度', min: 0.50, max: 0.99, step: 0.01, get: t => Number(t.specificity ?? 0.90), set: (t, v) => { t.specificity = v; } },
  ];
}
function renderInteractiveScene(th, prevTh) {
  const res = computeDomain(th);
  const fBar = document.getElementById('formulaBar'), lSvg = document.getElementById('leftSvg'), rSvg = document.getElementById('rightSvg'), tWrap = document.getElementById('tableWrap');
  const lPane = document.getElementById('leftPane'), rPane = document.getElementById('rightPane'), tPane = document.getElementById('tablePane');
  fBar.className = 'formula-bar'; lPane.className = 'viz-pane'; rPane.className = 'viz-pane'; tPane.className = 'viz-pane';
  if (res.majority) { rPane.classList.add('hi'); tPane.classList.add('hi'); }
  document.getElementById('leftPaneTitle').textContent = '贝叶斯概率树（先验 → TP / FP）';
  document.getElementById('rightPaneTitle').textContent = '先验与后验概率曲线';
  document.getElementById('tablePaneTitle').textContent = '条件概率归一化结果';
  fBar.textContent = `先验 P(D)=${res.prior}，真阳性 TP=${res.tp}，假阳性 FP=${res.fp}，后验 P(D|+)=${res.posterior}（${res.majority ? '超过 0.5' : '低于 0.5'}）`;
  lSvg.innerHTML = `
    <circle cx="75" cy="130" r="34" fill="${CFG.colors.mint}" stroke="${CFG.colors.ink}" stroke-width="2"/><text x="75" y="135" text-anchor="middle" font-size="12">先验=${res.prior}</text>
    <line x1="110" y1="118" x2="215" y2="75" stroke="${CFG.colors.primary}" stroke-width="2.5"/>
    <line x1="110" y1="142" x2="215" y2="185" stroke="${CFG.colors.ink}" stroke-width="2"/>
    <circle cx="255" cy="70" r="36" fill="${CFG.colors.lav}" stroke="${CFG.colors.primary}" stroke-width="2"/><text x="255" y="75" text-anchor="middle" font-size="12">TP=${res.tp}</text>
    <circle cx="255" cy="190" r="36" fill="${CFG.colors.lav}" stroke="${CFG.colors.ink}" stroke-width="2"/><text x="255" y="195" text-anchor="middle" font-size="12">FP=${res.fp}</text>
    <line x1="292" y1="78" x2="412" y2="122" stroke="${CFG.colors.primary}" stroke-width="2.5"/>
    <line x1="292" y1="182" x2="412" y2="138" stroke="${CFG.colors.ink}" stroke-width="2"/>
    <circle cx="452" cy="130" r="40" fill="${res.majority ? '#FEF3C7' : CFG.colors.mint}" stroke="${res.majority ? CFG.colors.amber : CFG.colors.primary}" stroke-width="2.6"/><text x="452" y="135" text-anchor="middle" font-size="13" font-weight="700">后验=${res.posterior}</text>
  `;
  const xMap = v => 55 + (v / 0.62) * 440, yMap = v => 212 - v * 165;
  let pts = [];
  for (let i = 1; i <= 30; i++) {
    const p = i * 0.02, post = (p * res.sens) / Math.max(p * res.sens + (1 - p) * (1 - res.spec), 1e-6);
    pts.push(`${xMap(p)},${yMap(post)}`);
  }
  rSvg.innerHTML = `
    <line x1="55" y1="212" x2="500" y2="212" stroke="${CFG.colors.ink}" stroke-width="2"/>
    <line x1="55" y1="38" x2="55" y2="212" stroke="${CFG.colors.ink}" stroke-width="2"/>
    <line x1="55" y1="${yMap(0.5)}" x2="500" y2="${yMap(0.5)}" stroke="#94A3B8" stroke-dasharray="5,4"/>
    <polyline points="${pts.join(' ')}" fill="none" stroke="${CFG.colors.primary}" stroke-width="2.8"/>
    <line x1="${xMap(res.prior)}" y1="40" x2="${xMap(res.prior)}" y2="212" stroke="${CFG.colors.amber}" stroke-dasharray="5,4" stroke-width="2.2"/>
    <circle cx="${xMap(res.prior)}" cy="${yMap(res.posterior)}" r="8" fill="${CFG.colors.amber}"/>
    <text x="${Math.min(420, xMap(res.prior)+12)}" y="${Math.max(30, yMap(res.posterior)-10)}" font-size="13" font-weight="700" fill="${CFG.colors.amber}">P(D|+)=${res.posterior}</text>
  `;
  tWrap.innerHTML = `<table class="data-tbl">
    <tr><th>先验 P(D)</th><th>灵敏度</th><th>特异度</th><th>真阳性 TP</th><th>假阳性 FP</th><th>后验 P(D|+)</th></tr>
    <tr class="row-hi"><td>${res.prior}</td><td>${res.sens}</td><td>${res.spec}</td><td>${res.tp}</td><td>${res.fp}</td><td class="cell-hi">${res.posterior}</td></tr>
  </table>`;
}
"""

    if domain == "algorithms_dp":
        return r"""
function computeDomain(th) {
  const cap = Math.max(1, Math.round(Number(th.capacity ?? 4)));
  const ws = (th.weights || [1, 3, 4]).map(Number), vs = (th.values || [12, 24, 28]).map(Number);
  const n = Math.min(ws.length, vs.length);
  const dp = Array.from({length: n + 1}, () => Array(cap + 1).fill(0));
  for (let i = 1; i <= n; i++) {
    for (let c = 0; c <= cap; c++) {
      dp[i][c] = dp[i-1][c];
      if (ws[i-1] <= c && dp[i-1][c - ws[i-1]] + vs[i-1] > dp[i][c]) dp[i][c] = dp[i-1][c - ws[i-1]] + vs[i-1];
    }
  }
  let c = cap, chosen = [];
  for (let i = n; i >= 1; i--) { if (dp[i][c] !== dp[i-1][c]) { chosen.push(i); c -= ws[i-1]; } }
  chosen.reverse();
  const ord = Array.from({length: n}, (_, i) => i).sort((a, b) => (vs[b]/ws[b] - vs[a]/ws[a]) || (vs[b] - vs[a]));
  let rem = cap, gVal = 0, gItems = [];
  for (const i of ord) { if (ws[i] <= rem) { rem -= ws[i]; gVal += vs[i]; gItems.push(i + 1); } }
  return { cap, ws, vs, dp, dp_value: dp[n][cap], chosen, greedy_value: gVal, greedy_items: gItems.sort((a,b)=>a-b), gap: dp[n][cap] - gVal };
}
function sliderSpecsFor(th) {
  return [
    { key: 'capacity', label: '背包容量 W', min: 2, max: 8, step: 1, get: t => Number(t.capacity ?? 4), set: (t, v) => { t.capacity = Math.round(v); } },
  ];
}
function renderInteractiveScene(th, prevTh) {
  const res = computeDomain(th);
  const fBar = document.getElementById('formulaBar'), lSvg = document.getElementById('leftSvg'), rSvg = document.getElementById('rightSvg'), tWrap = document.getElementById('tableWrap');
  const lPane = document.getElementById('leftPane'), rPane = document.getElementById('rightPane'), tPane = document.getElementById('tablePane');
  fBar.className = 'formula-bar'; lPane.className = 'viz-pane'; rPane.className = 'viz-pane'; tPane.className = 'viz-pane hi';
  if (res.gap === 0) fBar.classList.add('alert');
  document.getElementById('leftPaneTitle').textContent = '物品选择与最优组合回溯';
  document.getElementById('rightPaneTitle').textContent = '动态规划 vs 贪心价值对比';
  document.getElementById('tablePaneTitle').textContent = '0/1 背包二维 DP 状态表 dp[i][w]';
  fBar.textContent = res.gap === 0
    ? `容量 W=${res.cap}：动态规划最优=${res.dp_value}（选物品[${res.chosen.join(',')}]），贪心=${res.greedy_value}（选物品[${res.greedy_items.join(',')}]）——两者结果相等！`
    : `容量 W=${res.cap}：动态规划最优=${res.dp_value}（选物品[${res.chosen.join(',')}]）高于贪心=${res.greedy_value}（选物品[${res.greedy_items.join(',')}]），领先 ${res.gap}`;
  lSvg.innerHTML = res.ws.map((w, i) => {
    const y = 48 + i * 78, sel = res.chosen.includes(i + 1);
    return `<rect x="28" y="${y - 22}" width="170" height="44" rx="6" fill="${sel ? '#FEF3C7' : CFG.colors.mint}" stroke="${sel ? CFG.colors.amber : CFG.colors.ink}" stroke-width="${sel ? 2.6 : 1.6}"/>
      <text x="113" y="${y + 5}" text-anchor="middle" font-size="13" font-weight="${sel ? 700 : 400}">物品${i+1}：w=${w}, v=${res.vs[i]}</text>
      <line x1="200" y1="${y}" x2="355" y2="128" stroke="${sel ? CFG.colors.amber : '#94A3B8'}" stroke-width="${sel ? 3 : 1.5}"/>`;
  }).join('') + `
    <circle cx="420" cy="128" r="56" fill="${CFG.colors.lav}" stroke="${CFG.colors.primary}" stroke-width="2.8"/>
    <text x="420" y="122" text-anchor="middle" font-size="14" font-weight="700">DP最优</text>
    <text x="420" y="146" text-anchor="middle" font-size="20" font-weight="700" fill="${CFG.colors.primary}">${res.dp_value}</text>
  `;
  const maxV = Math.max(res.dp_value, res.greedy_value, 10);
  const hDp = (res.dp_value / maxV) * 155, hGr = (res.greedy_value / maxV) * 155;
  rSvg.innerHTML = `
    <line x1="60" y1="210" x2="480" y2="210" stroke="${CFG.colors.ink}" stroke-width="2"/>
    <rect x="135" y="${210 - hDp}" width="95" height="${hDp}" fill="${CFG.colors.primary}" rx="4"/>
    <text x="182" y="${200 - hDp}" text-anchor="middle" font-size="16" font-weight="700" fill="${CFG.colors.primary}">DP = ${res.dp_value}</text>
    <text x="182" y="232" text-anchor="middle" font-size="13">动态规划</text>
    <rect x="305" y="${210 - hGr}" width="95" height="${hGr}" fill="${res.gap === 0 ? CFG.colors.primary : CFG.colors.amber}" rx="4"/>
    <text x="352" y="${200 - hGr}" text-anchor="middle" font-size="16" font-weight="700" fill="${res.gap === 0 ? CFG.colors.primary : CFG.colors.amber}">贪心 = ${res.greedy_value}</text>
    <text x="352" y="232" text-anchor="middle" font-size="13">单位价值贪心</text>
  `;
  let hdr = '<tr><th>阶段\\容量</th>' + Array.from({length: res.cap + 1}, (_, c) => `<th>w=${c}</th>`).join('') + '</tr>';
  let rowsHtml = res.dp.map((row, ri) => {
    const lbl = ri === 0 ? '初始(0)' : `物${ri}(w=${res.ws[ri-1]},v=${res.vs[ri-1]})`;
    return `<tr class="${ri === res.dp.length - 1 ? 'row-hi' : ''}"><td>${lbl}</td>` +
      row.map((v, ci) => `<td class="${(ri === res.dp.length - 1 && ci === res.cap) ? 'cell-hi' : ''}">${v}</td>`).join('') + '</tr>';
  }).join('');
  tWrap.innerHTML = `<table class="data-tbl">${hdr}${rowsHtml}</table>`;
}
"""

    # Generic STEM fallback dynamically exposing any numeric keys in theta (reads semantic vector_semantics — ZERO hardcoded names!)
    return r"""
function stripMd(s) {
  return String(s || '').replace(/\*\*([^*\n]{1,60})\*\*/g, '$1').replace(/`([^`\n]{1,40})`/g, '$1').replace(/\b(?:eval|calc|node_[a-z]+)\./g, '');
}
function humanizeKey(k) {
  const raw = String(k || '').includes('.') ? String(k).split('.').slice(-1)[0] : String(k || '');
  const m = {
    dir_cos_x: '方向余弦 cosα', dir_cos_y: '方向余弦 cosβ', dir_cos_z: '方向余弦 cosγ',
    delta_r_mag: '|Δr|（位移模长）', delta_mag: '差矢量模长 |Δ|',
    dx: 'Δx（x分量差）', dy: 'Δy（y分量差）', dz: 'Δz（z分量差）',
    d_x: 'Δx（x分量差）', d_y: 'Δy（y分量差）', d_z: 'Δz（z分量差）',
  };
  if (m[raw]) return m[raw];
  const md = raw.match(/^([A-Za-z][A-Za-z0-9_]*)_dir_([xyz])$/);
  if (md) { const ang = {x:'cosα',y:'cosβ',z:'cosγ'}[md[2]]; return `${md[1]} 方向余弦 ${ang}`; }
  const mm = raw.match(/^([A-Za-z][A-Za-z0-9_]*)_mag$/);
  if (mm) return `|${mm[1]}|（模长）`;
  return raw;
}
function computeDomain(th) {
  const t = th || {};
  const turnObj = (typeof TURNS !== 'undefined' && TURNS[curTurn]) ? TURNS[curTurn] : {};
  const vs = turnObj.vector_semantics;
  if (vs && Array.isArray(vs.vectors) && vs.vectors.length >= 1) {
    const vecResults = vs.vectors.map(vm => {
      const comps = vm.params.map((p, i) => roundN((vm.signs?.[i] ?? 1) * Number(t[p] ?? 0), 4));
      const sq = comps.reduce((acc, v) => acc + v * v, 0);
      const mag = roundN(Math.sqrt(sq), 4);
      const dirs = comps.map(v => mag > 1e-9 ? roundN(v / mag, 4) : 0);
      return { name: vm.name, role: vm.role, axes: vm.axes || ['x','y','z'], params: vm.params, comps, mag, dirs };
    });
    let disp = null;
    if (vs.displacement && vecResults.length >= 2) {
      const va = vecResults[0], vb = vecResults[1];
      const dComps = va.comps.map((c0, i) => roundN((vb.comps[i] ?? 0) - c0, 4));
      const dMag = roundN(Math.sqrt(dComps.reduce((a, v) => a + v * v, 0)), 4);
      disp = { name: vs.displacement.name || 'Δ', comps: dComps, mag: dMag };
    }
    return { isVec: true, dataOrigin: vs.data_origin || 'illustrative_example', vecs: vecResults, disp };
  }
  return { isVec: false, raw: t };
}
function sliderSpecsFor(th) {
  return Object.entries(th || {}).filter(([k, v]) => typeof v === 'number').map(([k, v]) => ({
    key: k, label: humanizeKey(k), min: roundN(Math.min(-15, v - 8), 2), max: roundN(Math.max(15, v + 8), 2), step: 0.5,
    get: t => Number(t[k] ?? v), set: (t, nv) => { t[k] = nv; }
  }));
}
function renderInteractiveScene(th, prevTh) {
  const fBar = document.getElementById('formulaBar'), lSvg = document.getElementById('leftSvg'), rSvg = document.getElementById('rightSvg'), tWrap = document.getElementById('tableWrap');
  fBar.className = 'formula-bar';
  const pairs = Object.entries(th || {});
  const res = computeDomain(th);
  if (res.isVec) {
    const tag = res.dataOrigin === 'slide_original' ? '【原题数据】' : '【扩展示例参数】';
    const v0 = res.vecs[0];
    document.getElementById('leftPaneTitle').textContent = `矢量分量与单位基矢展开 ${tag}`;
    document.getElementById('rightPaneTitle').textContent = `矢量 ${v0.axes[0] || 'x'}${v0.axes[1] || 'y'} 平面投影与方向`;
    document.getElementById('tablePaneTitle').textContent = `模长、方向余弦与差矢量实算表 ${tag}`;
    fBar.textContent = `${tag} |${v0.name}| = √(${v0.comps.map(c => `(${c})²`).join('+')}) = ${v0.mag}，方向余弦 (${v0.dirs.join(', ')})`
      + (res.disp ? `；|${res.disp.name}| = √(${res.disp.comps.map(c => `(${c})²`).join('+')}) = ${res.disp.mag}` : '');
    lSvg.innerHTML = pairs.slice(0, 6).map(([k, v], i) => {
      const col = i < 3 ? 0 : 1, row = i % 3;
      return `<rect x="${20 + col * 255}" y="${28 + row * 68}" width="240" height="48" rx="6" fill="${CFG.colors.mint}" stroke="${CFG.colors.primary}" stroke-width="1.8"/><text x="${140 + col * 255}" y="${58 + row * 68}" text-anchor="middle" font-size="14" font-weight="700">${humanizeKey(k)} = ${JSON.stringify(v)}</text>`;
    }).join('');
    const x0 = v0.comps[0] ?? 0, y0 = v0.comps[1] ?? 0;
    const v1 = res.vecs[1];
    const x1 = v1 ? (v1.comps[0] ?? 0) : 0, y1 = v1 ? (v1.comps[1] ?? 0) : 0;
    const lim = Math.max(6, Math.abs(x0) + 2, Math.abs(y0) + 2, Math.abs(x1) + 2, Math.abs(y1) + 2);
    const ox = 270, oy = 140, sx = 200 / lim, sy = 105 / lim;
    const px = ox + x0 * sx, py = oy - y0 * sy;
    let extraSvg = '';
    if (v1 && res.disp) {
      const qx = ox + x1 * sx, qy = oy - y1 * sy;
      extraSvg = `<line x1="${ox}" y1="${oy}" x2="${qx}" y2="${qy}" stroke="${CFG.colors.amber}" stroke-width="2.6" stroke-dasharray="5,3"/><circle cx="${qx}" cy="${qy}" r="6" fill="${CFG.colors.amber}"/><text x="${Math.min(430, Math.max(16, qx+8))}" y="${Math.max(22, qy-6)}" font-size="13" font-weight="700" fill="${CFG.colors.amber}">${v1.name}(|${res.disp.name}|=${res.disp.mag})</text>`;
    }
    rSvg.innerHTML = `<line x1="30" y1="${oy}" x2="510" y2="${oy}" stroke="${CFG.colors.ink}" stroke-width="1.6"/><line x1="${ox}" y1="18" x2="${ox}" y2="246" stroke="${CFG.colors.ink}" stroke-width="1.6"/><line x1="${ox}" y1="${oy}" x2="${px}" y2="${py}" stroke="${CFG.colors.primary}" stroke-width="3.0"/><circle cx="${px}" cy="${py}" r="6" fill="${CFG.colors.primary}"/><text x="${Math.min(430, Math.max(16, px+8))}" y="${Math.max(22, py-6)}" font-size="13" font-weight="700" fill="${CFG.colors.primary}">|${v0.name}|=${v0.mag}</text>${extraSvg}`;
    const angs = ['cosα', 'cosβ', 'cosγ'];
    const rows = [[`模长 |${v0.name}|`, v0.mag]];
    v0.dirs.forEach((dv, idx) => rows.push([`${v0.name} 方向余弦 ${angs[idx] || idx}`, dv]));
    if (res.disp) {
      rows.push([`差矢量分量 (${res.disp.name})`, `(${res.disp.comps.join(', ')})`], [`差矢量模长 |${res.disp.name}|`, res.disp.mag]);
    }
    tWrap.innerHTML = `<table class="data-tbl"><tr><th>物理量</th><th>数值</th></tr>` + rows.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join('') + `</table>`;
    return;
  }
  fBar.textContent = pairs.length ? (`当前参数：` + pairs.map(([k, v]) => `${humanizeKey(k)}=${JSON.stringify(v)}`).join('，')) : stripMd((TURNS[curTurn] || {}).slide_title || (TURNS[curTurn] || {}).question || CFG.title);
  lSvg.innerHTML = pairs.slice(0, 4).map(([k, v], i) => `<rect x="40" y="${28 + i * 54}" width="450" height="42" rx="6" fill="${CFG.colors.mint}" stroke="${CFG.colors.primary}" stroke-width="1.8"/><text x="265" y="${54 + i * 54}" text-anchor="middle" font-size="15" font-weight="700">${humanizeKey(k)} = ${JSON.stringify(v)}</text>`).join('');
  const entries = Object.entries((TURNS[curTurn] || {}).derived_d || {}).slice(0, 8);
  rSvg.innerHTML = entries.slice(0, 4).map(([k, v], i) => `<rect x="40" y="${28 + i * 54}" width="450" height="42" rx="6" fill="${CFG.colors.lav}" stroke="${CFG.colors.amber}" stroke-width="1.8"/><text x="265" y="${54 + i * 54}" text-anchor="middle" font-size="15" font-weight="700">${humanizeKey(k)} = ${JSON.stringify(v)}</text>`).join('');
  tWrap.innerHTML = `<table class="data-tbl"><tr><th>物理量</th><th>数值</th></tr>` + entries.map(([k, v]) => `<tr><td>${humanizeKey(k)}</td><td>${JSON.stringify(v)}</td></tr>`).join('') + `</table>`;
}
"""


def export_interactive_html_deck(
    artifacts: list[TurnExecutionArtifact],
    out_html: Path | str,
    title: str = "SmartCourse 交互式动态课件",
    theme_style: dict[str, str] | None = None,
    *,
    domain: str | None = None,
    course_meta: dict[str, Any] | None = None,
    embed_audio: bool = False,
    service_endpoint: str = "http://127.0.0.1:17900/v1/chat/completions",
    turn_overrides: list[dict[str, Any]] | None = None,
) -> Path:
    ns = theme_style or {}
    bg = ns.get("bg", "#D6DFE8")
    primary = ns.get("chrome_primary", "#0066B3")
    title_c = ns.get("title", "#145396")
    accent = ns.get("accent", primary)
    amber = ns.get("highlight_amber", "#D97706")
    mint = ns.get("node_mint", "#DFF6E6")
    lav = ns.get("sum_lavender", "#EBE2FF")
    ink = ns.get("ink", "#111111")
    muted = ns.get("footer_gray", "#535353")

    resolved_domain = domain or _infer_domain_from_artifacts(artifacts)
    cmeta = course_meta or {}
    rib_left = str(cmeta.get("ribbon_left") or title[:18])
    rib_right = str(cmeta.get("ribbon_right") or "智课工坊 · 交互式动态课件")
    footer_txt = str(cmeta.get("footer") or "")

    turns_payload: list[dict[str, Any]] = []
    for idx, a in enumerate(artifacts):
        ad = dict(turn_overrides[idx]) if (turn_overrides and idx < len(turn_overrides)) else a.to_dict()
        ad["turn_index"] = idx
        ad["audio_data_uri"] = _maybe_data_uri(a.audio_path, "audio/wav", max_bytes=900_000) if embed_audio else ""
        turns_payload.append(ad)

    turns_json = json.dumps(turns_payload, ensure_ascii=False)
    config_json = json.dumps(
        {
            "domain": resolved_domain,
            "title": title,
            "ribbon_left": rib_left,
            "ribbon_right": rib_right,
            "footer": footer_txt,
            "service_endpoint": service_endpoint,
            "colors": {
                "bg": bg,
                "primary": primary,
                "title": title_c,
                "accent": accent,
                "amber": amber,
                "mint": mint,
                "lav": lav,
                "ink": ink,
                "muted": muted,
            },
        },
        ensure_ascii=False,
    )
    domain_js = _domain_js_bundle(resolved_domain)

    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<style>
  :root {{
    --bg: {bg}; --primary: {primary}; --title: {title_c}; --accent: {accent};
    --amber: {amber}; --mint: {mint}; --lav: {lav}; --ink: {ink}; --muted: {muted};
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: "Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--ink); }}
  .topbar {{ display: flex; justify-content: space-between; align-items: center; background: var(--bg); border-bottom: 1px solid rgba(0,0,0,0.08); }}
  .ribbon {{ background: var(--primary); color: #fff; font-weight: 700; font-size: 14px; padding: 8px 26px; }}
  .badge-circle {{ width: 38px; height: 38px; border-radius: 50%; background: var(--primary); color: #fff; display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: 14px; margin: 4px 0; }}
  .app {{ max-width: 1380px; margin: 14px auto; padding: 0 18px 24px; display: grid; grid-template-columns: 1fr 370px; gap: 18px; }}
  @media (max-width: 980px) {{ .app {{ grid-template-columns: 1fr; }} }}
  .stage-wrap {{ background: var(--bg); border: 1px solid rgba(15,23,42,0.16); border-radius: 8px; padding: 16px 20px 14px; box-shadow: 0 4px 18px rgba(15,23,42,0.08); }}
  .slide-heading {{ font-size: 26px; font-weight: 700; color: var(--title); margin: 0 0 10px; display: flex; justify-content: space-between; align-items: center; }}
  .mode-pill {{ font-size: 12px; font-weight: 600; background: rgba(15,23,42,0.08); color: var(--title); padding: 3px 10px; border-radius: 999px; }}
  .formula-bar {{ font-size: 15px; padding: 8px 12px; margin-bottom: 12px; border-left: 4px solid var(--primary); background: rgba(255,255,255,0.55); border-radius: 0 6px 6px 0; }}
  .formula-bar.alert {{ border-left-color: var(--amber); background: #FEF3C7; }}
  .viz-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 12px; }}
  @media (max-width: 720px) {{ .viz-grid {{ grid-template-columns: 1fr; }} }}
  .viz-pane {{ background: rgba(255,255,255,0.35); border: 1px solid rgba(15,23,42,0.12); border-radius: 6px; padding: 10px; }}
  .viz-pane.hi {{ border: 2px solid var(--amber); background: rgba(254,243,199,0.28); }}
  .pane-title {{ font-size: 14px; font-weight: 700; color: var(--title); margin-bottom: 6px; display: flex; align-items: center; gap: 6px; }}
  .sq-mark {{ display: inline-block; width: 10px; height: 10px; border: 2px solid var(--primary); }}
  .viz-pane.hi .sq-mark {{ border-color: var(--amber); }}
  svg.interactive-svg {{ width: 100%; height: 245px; display: block; }}
  table.data-tbl {{ width: 100%; border-collapse: collapse; background: #fff; font-size: 14px; }}
  table.data-tbl th {{ background: #DCE9F7; color: var(--title); font-weight: 700; padding: 7px 10px; border: 1px solid #94A3B8; text-align: center; }}
  table.data-tbl td {{ padding: 7px 10px; border: 1px solid #94A3B8; text-align: center; transition: background 0.25s; }}
  table.data-tbl tr.row-hi td {{ background: var(--mint); }}
  table.data-tbl td.cell-hi {{ background: #FEF3C7 !important; color: #B45309; font-weight: 700; border: 2px solid var(--amber); }}
  .subtitle-bar {{ margin-top: 12px; text-align: center; }}
  .subtitle-pill {{ display: inline-block; background: rgba(15,23,42,0.82); color: #fff; padding: 8px 20px; border-radius: 10px; font-size: 16px; line-height: 1.4; max-width: 92%; }}
  .controls-bar {{ margin-top: 12px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding-top: 10px; border-top: 1px solid rgba(15,23,42,0.12); }}
  button {{ border: 1px solid var(--primary); background: #fff; color: var(--primary); padding: 6px 12px; border-radius: 5px; cursor: pointer; font-size: 13px; font-weight: 600; }}
  button.primary, button.active {{ background: var(--primary); color: #fff; }}
  input[type=range] {{ accent-color: var(--primary); cursor: pointer; }}
  .scrub-wrap {{ flex: 1; min-width: 140px; display: flex; align-items: center; gap: 8px; font-size: 12px; color: var(--muted); }}
  .scrub-wrap input {{ flex: 1; }}
  .side {{ display: flex; flex-direction: column; gap: 12px; }}
  .panel {{ background: rgba(255,255,255,0.88); border: 1px solid rgba(15,23,42,0.12); border-radius: 8px; padding: 12px 14px; }}
  .panel h3 {{ margin: 0 0 8px; font-size: 14px; color: var(--title); border-bottom: 1px solid #e2e8f0; padding-bottom: 5px; }}
  .slider-row {{ display: grid; grid-template-columns: 92px 1fr 52px; align-items: center; gap: 8px; margin-bottom: 8px; font-size: 13px; }}
  .slider-val {{ font-family: monospace; font-weight: 700; color: var(--title); text-align: right; }}
  .nav-pills {{ display: flex; flex-wrap: wrap; gap: 6px; }}
  .hist-item {{ font-size: 12px; padding: 5px 8px; border-left: 3px solid var(--primary); background: #f8fafc; margin-bottom: 5px; cursor: pointer; border-radius: 0 4px 4px 0; }}
  .hist-item.active {{ border-left-color: var(--amber); background: #fffbeb; font-weight: 600; }}
  .qa-row {{ display: flex; gap: 6px; }}
  .qa-row input {{ flex: 1; padding: 7px 10px; border: 1px solid #cbd5e1; border-radius: 5px; font-size: 13px; }}
  .status-box {{ margin-top: 8px; font-size: 12px; padding: 7px 9px; border-radius: 5px; background: #f1f5f9; color: #334155; display: none; }}
  .status-box.warn {{ display: block; background: #FEF3C7; color: #92400E; border: 1px solid #F59E0B; }}
  .status-box.ok {{ display: block; background: #DCFCE7; color: #166534; border: 1px solid #22C55E; }}
  .beat-list {{ max-height: 150px; overflow-y: auto; }}
  .beat-item {{ font-size: 12px; padding: 4px 7px; border-radius: 4px; margin-bottom: 4px; border: 1px solid #e2e8f0; cursor: pointer; }}
  .beat-item.active {{ background: #e0f2fe; border-color: var(--primary); font-weight: 600; }}
  .beat-item.flip {{ border-left: 4px solid var(--amber); }}
  .footer-note {{ text-align: center; font-size: 12px; color: var(--muted); padding: 6px 0 12px; }}
</style>
</head>
<body>
<div class="topbar">
  <div class="ribbon" id="ribLeft"></div>
  <div class="badge-circle" id="pageBadge">1</div>
  <div class="ribbon" id="ribRight"></div>
</div>
<div class="app">
  <section class="stage-wrap">
    <div class="slide-heading">
      <span id="slideTitle">{html.escape(title)}</span>
      <span class="mode-pill" id="engineTag">SVG 实时交互</span>
    </div>
    <div class="formula-bar" id="formulaBar">正在加载课程状态...</div>
    <div class="viz-grid">
      <div class="viz-pane" id="leftPane">
        <div class="pane-title"><span class="sq-mark"></span><span id="leftPaneTitle">结构与计算图</span></div>
        <svg id="leftSvg" class="interactive-svg" viewBox="0 0 540 260"></svg>
      </div>
      <div class="viz-pane" id="rightPane">
        <div class="pane-title"><span class="sq-mark"></span><span id="rightPaneTitle">函数曲线与几何视图</span></div>
        <svg id="rightSvg" class="interactive-svg" viewBox="0 0 540 260"></svg>
      </div>
    </div>
    <div class="viz-pane" id="tablePane">
      <div class="pane-title"><span class="sq-mark"></span><span id="tablePaneTitle">实时计算对照表</span></div>
      <div id="tableWrap"></div>
    </div>
    <div class="subtitle-bar"><span class="subtitle-pill" id="subtitlePill"></span></div>
    <div class="controls-bar">
      <button id="btnPlay" class="primary">▶ 播放</button>
      <button id="btnPrev">上一步</button>
      <button id="btnNext">下一步</button>
      <button id="btnReplay">重播本段</button>
      <button id="btnUndo">撤销参数</button>
      <button id="btnReset">恢复原值</button>
      <button id="btnReturnMain">返回主课</button>
      <div class="scrub-wrap">
        <span id="timeNow">0.0s</span>
        <input id="progressScrub" type="range" min="0" max="100" value="0" step="1">
        <span id="timeTotal">0.0s</span>
      </div>
    </div>
    <audio id="turnAudio" style="display:none"></audio>
  </section>
  <aside class="side">
    <div class="panel"><h3>实时参数调节（浏览器本地计算）</h3><div id="slidersWrap"></div></div>
    <div class="panel"><h3>原课件页与动态插页导航</h3><div class="nav-pills" id="turnNav"></div></div>
    <div class="panel"><h3>教学节拍与语音同步</h3><div class="beat-list" id="beatList"></div></div>
    <div class="panel"><h3>历史参数与分支记录</h3><div id="historyList" style="max-height:130px;overflow-y:auto;"></div></div>
    <div class="panel">
      <h3>课堂自由追问</h3>
      <div class="qa-row">
        <input id="freeQuestion" type="text" placeholder="输入新的自由问题...">
        <button id="btnAsk" class="primary">提问</button>
      </div>
      <div id="askStatus" class="status-box"></div>
    </div>
  </aside>
</div>
<div class="footer-note" id="footerNote"></div>
<script>
const CFG = {config_json};
const TURNS = {turns_json};
document.getElementById('ribLeft').textContent = CFG.ribbon_left;
document.getElementById('ribRight').textContent = CFG.ribbon_right;
document.getElementById('footerNote').textContent = (CFG.footer ? CFG.footer + '  ·  ' : '') + '智课工坊 SmartCourse 离线可交互课件';
let curTurn = 0, curBeat = 0, playTimer = null, isPlaying = false, mainTurnCursor = 0;
let historyStack = [], activeHistoryIdx = -1, liveTheta = {{}}, initialTheta = {{}};
function roundN(v, n = 3) {{ const p = Math.pow(10, n); return Math.round(v * p) / p; }}
{domain_js}
function buildSliders(th) {{
  const wrap = document.getElementById('slidersWrap');
  wrap.innerHTML = '';
  const specs = sliderSpecsFor(th);
  specs.forEach(sp => {{
    const row = document.createElement('div');
    row.className = 'slider-row';
    const vNow = sp.get(th);
    row.innerHTML = `<label>${{sp.label}}</label><input type="range" id="sl_${{sp.key}}" min="${{sp.min}}" max="${{sp.max}}" step="${{sp.step}}" value="${{vNow}}"><span class="slider-val" id="sv_${{sp.key}}">${{vNow}}</span>`;
    wrap.appendChild(row);
    const inp = row.querySelector('input'), valSpan = row.querySelector('.slider-val');
    inp.addEventListener('input', () => {{
      const prevCopy = JSON.parse(JSON.stringify(liveTheta));
      const nv = roundN(parseFloat(inp.value), 3);
      valSpan.textContent = nv;
      sp.set(liveTheta, nv);
      pushHistory(`调整 ${{sp.label}} = ${{nv}}`, liveTheta);
      renderInteractiveScene(liveTheta, prevCopy);
    }});
  }});
}}
function pushHistory(label, thetaObj) {{
  historyStack.push({{ label, theta: JSON.parse(JSON.stringify(thetaObj)) }});
  activeHistoryIdx = historyStack.length - 1;
  renderHistoryList();
}}
function renderHistoryList() {{
  const box = document.getElementById('historyList');
  box.innerHTML = '';
  historyStack.forEach((h, idx) => {{
    const d = document.createElement('div');
    d.className = 'hist-item' + (idx === activeHistoryIdx ? ' active' : '');
    d.textContent = `#${{idx}} ${{h.label}}`;
    d.onclick = () => {{
      const prevCopy = JSON.parse(JSON.stringify(liveTheta));
      activeHistoryIdx = idx;
      liveTheta = JSON.parse(JSON.stringify(h.theta));
      buildSliders(liveTheta);
      renderInteractiveScene(liveTheta, prevCopy);
      renderHistoryList();
    }};
    box.appendChild(d);
  }});
}}
function selectTurn(idx, saveMainCursor = true) {{
  if (!TURNS.length) return;
  curTurn = Math.max(0, Math.min(TURNS.length - 1, idx));
  curBeat = 0;
  const t = TURNS[curTurn];
  if (saveMainCursor && !t.is_insert) mainTurnCursor = curTurn;
  liveTheta = JSON.parse(JSON.stringify(t.theta_after || {{}}));
  if (curTurn === 0 && !Object.keys(initialTheta).length) initialTheta = JSON.parse(JSON.stringify(liveTheta));
  document.getElementById('pageBadge').textContent = t.badge_text || String(curTurn + 1);
  const rawHead = t.slide_title || t.question || CFG.title;
  document.getElementById('slideTitle').textContent = String(rawHead).replace(/\\*\\*([^*\\n]{{1,60}})\\*\\*/g, '$1').replace(/\\b(?:eval|calc)\\./g, '');
  document.getElementById('engineTag').textContent = `${{t.engine || 'svg'}} · 浏览器交互`;
  buildSliders(liveTheta);
  renderInteractiveScene(liveTheta, t.theta_before || liveTheta);
  pushHistory(`进入第 ${{curTurn + 1}} 段 (${{t.badge_text || (curTurn + 1)}})`, liveTheta);
  renderBeats(t);
  updateBeatUI(t, 0);
  document.querySelectorAll('#turnNav button').forEach((b, i) => b.classList.toggle('active', i === curTurn));
  const aud = document.getElementById('turnAudio');
  if (t.audio_data_uri) {{ aud.src = t.audio_data_uri; }} else {{ aud.removeAttribute('src'); }}
}}
function renderBeats(t) {{
  const bl = document.getElementById('beatList');
  bl.innerHTML = '';
  const beats = t.beat_timings || [];
  const tot = beats.length ? Number(beats[beats.length - 1].end_s || 4) : 4;
  document.getElementById('timeTotal').textContent = tot.toFixed(1) + 's';
  document.getElementById('progressScrub').max = Math.max(1, Math.round(tot * 10));
  beats.forEach((b, bi) => {{
    const div = document.createElement('div');
    div.className = 'beat-item' + (b.is_qualitative_flip ? ' flip' : '') + (bi === curBeat ? ' active' : '');
    div.textContent = `[${{b.beat_id}}] ${{Number(b.start_s||0).toFixed(1)}}s-${{Number(b.end_s||0).toFixed(1)}}s ${{b.subtitle_text}}`;
    div.onclick = () => {{ curBeat = bi; updateBeatUI(t, bi); }};
    bl.appendChild(div);
  }});
}}
function updateBeatUI(t, bi) {{
  const beats = t.beat_timings || [], b = beats[bi];
  document.getElementById('subtitlePill').textContent = b ? b.subtitle_text : (t.subtitle_text || '');
  const nowS = b ? Number(b.start_s || 0) : 0;
  document.getElementById('timeNow').textContent = nowS.toFixed(1) + 's';
  document.getElementById('progressScrub').value = Math.round(nowS * 10);
  document.querySelectorAll('.beat-item').forEach((el, idx) => el.classList.toggle('active', idx === bi));
}}
function stopPlay() {{
  isPlaying = false;
  document.getElementById('btnPlay').textContent = '▶ 播放';
  if (playTimer) {{ clearInterval(playTimer); playTimer = null; }}
  const aud = document.getElementById('turnAudio');
  if (aud && !aud.paused) aud.pause();
}}
document.getElementById('btnPlay').onclick = () => {{
  if (isPlaying) {{ stopPlay(); return; }}
  isPlaying = true;
  document.getElementById('btnPlay').textContent = '⏸ 暂停';
  const aud = document.getElementById('turnAudio');
  if (aud && aud.src) {{ aud.play().catch(() => {{}}); }}
  playTimer = setInterval(() => {{
    const curT = TURNS[curTurn], beats = curT.beat_timings || [];
    if (curBeat + 1 < beats.length) {{ curBeat += 1; updateBeatUI(curT, curBeat); }}
    else if (curTurn + 1 < TURNS.length) {{ selectTurn(curTurn + 1); }}
    else {{ stopPlay(); }}
  }}, 1600);
}};
document.getElementById('btnPrev').onclick = () => {{ stopPlay(); selectTurn(curTurn - 1); }};
document.getElementById('btnNext').onclick = () => {{ stopPlay(); selectTurn(curTurn + 1); }};
document.getElementById('btnReplay').onclick = () => {{ stopPlay(); curBeat = 0; updateBeatUI(TURNS[curTurn], 0); }};
document.getElementById('btnUndo').onclick = () => {{
  if (activeHistoryIdx > 0) {{
    const prevCopy = JSON.parse(JSON.stringify(liveTheta));
    activeHistoryIdx -= 1;
    liveTheta = JSON.parse(JSON.stringify(historyStack[activeHistoryIdx].theta));
    buildSliders(liveTheta);
    renderInteractiveScene(liveTheta, prevCopy);
    renderHistoryList();
  }}
}};
document.getElementById('btnReset').onclick = () => {{
  const prevCopy = JSON.parse(JSON.stringify(liveTheta));
  liveTheta = JSON.parse(JSON.stringify(initialTheta));
  buildSliders(liveTheta);
  pushHistory('恢复初始原值', liveTheta);
  renderInteractiveScene(liveTheta, prevCopy);
}};
document.getElementById('btnReturnMain').onclick = () => {{ stopPlay(); selectTurn(mainTurnCursor, false); }};
document.getElementById('progressScrub').addEventListener('input', e => {{
  const sec = parseFloat(e.target.value) / 10.0, t = TURNS[curTurn], beats = t.beat_timings || [];
  let bi = 0;
  for (let i = 0; i < beats.length; i++) {{ if (sec >= Number(beats[i].start_s || 0)) bi = i; }}
  curBeat = bi;
  updateBeatUI(t, bi);
}});
document.getElementById('btnAsk').onclick = async () => {{
  const q = document.getElementById('freeQuestion').value.trim(), st = document.getElementById('askStatus');
  if (!q) return;
  st.className = 'status-box warn';
  st.textContent = '正在请求 SmartCourse 在线服务处理自由追问...';
  try {{
    const resp = await fetch(CFG.service_endpoint, {{
      method: 'POST', headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{
        model: 'qwen4-35b-a3b-ultra',
        messages: [
          {{ role: 'system', content: '你是高校课程授课教师，基于当前参数简要回答学生追问（不超过80字）。' }},
          {{ role: 'user', content: `课程=${{CFG.title}}，当前参数=${{JSON.stringify(liveTheta)}}，学生提问=${{q}}` }}
        ],
        max_tokens: 240, temperature: 0.2
      }})
    }});
    if (!resp.ok) throw new Error('HTTP ' + resp.status);
    const js = await resp.json(), ans = js.choices?.[0]?.message?.content || '';
    st.className = 'status-box ok';
    st.textContent = '服务实时回答：' + ans;
    document.getElementById('subtitlePill').textContent = ans;
  }} catch (err) {{
    st.className = 'status-box warn';
    st.textContent = '当前处于离线模式或 SmartCourse 后端服务不可用，无法生成新的自由追问回答（不会使用预设文本冒充）。已生成的课程内容与本地参数滑块仍可离线使用。';
  }}
}};
const nav = document.getElementById('turnNav');
TURNS.forEach((t, idx) => {{
  const b = document.createElement('button');
  const pgTag = t.badge_text ? `P${{t.badge_text}}` : `第${{idx + 1}}段`;
  const shortTtl = String(t.slide_title || '').replace(/\\*\\*([^*\\n]{{1,60}})\\*\\*/g, '$1').slice(0, 10);
  b.textContent = shortTtl ? `${{pgTag}} ${{shortTtl}}` : pgTag;
  b.title = String(t.slide_title || t.question || pgTag);
  b.onclick = () => {{ stopPlay(); selectTurn(idx); }};
  nav.appendChild(b);
}});
if (TURNS.length > 0) selectTurn(0);
</script>
</body>
</html>
"""
    out_p = Path(out_html)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(html_doc, encoding="utf-8")
    return out_p
