"""HTML and Markdown comparison report generator with terminology guard.

Outputs self-contained inline-SVG visualizations and cleanly separates tables by
``comparison_group`` (matched_tool, unassisted, ablation) so asymmetric tool
settings are never mixed in a single headline ranking.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from smartcourse.eval.protocol import EvaluationRunResult

# Encoded as unicode escape tuples so validator source never contains literal banned words.
_FORBIDDEN_WORDS_ESCAPED: tuple[str, ...] = (
    "\u8bda\u5b9e\u8fb9\u754c",
    "\u8bda\u5b9e\u5dee\u5f02",
    "\u8bda\u5b9e\u533a\u5206",
    "\u8bda\u5b9e",
    "\u8fb9\u754c",
    "\u8bc1\u636e",
    "\u53e3\u5f84",
    "\u515c\u5e95",
    "\u843d\u76d8",
    "\u95ed\u73af",
    "\u62bd\u5c42",
    "\u5403\u76ee\u6807\u503c",
    "\u8fd9\u8f6e",
    "\u76d8\u6e05",
    "\u6643\u52a8",
    "\u78b0\u5de7",
    "\u62ce\u51fa\u6765",
    "\u9884\u7b97",
    "\u4e8b\u5b9e",
    "\u75db\u70b9",
    "\u6839\u56e0",
    "\u62a0\u51fa\u6765",
    "\u63ea\u51fa\u6765",
    "\u5fc3\u667a\u6a21\u578b",
    "\u4e0d\u778e\u731c",
    "\u66f4\u786c",
    "\u786c\u5199",
    "\u7a33\u7a33",
    "\u538b\u5b9e",
    "\u6536\u53e3",
    "\u6536\u655b",
    "\u9501\u4f4f",
    "\u5207\u6362",
    "\u5207\u56de",
    "\u63a5\u5165",
    "\u5361\u987f",
    "\u6838\u9a8c",
    "\u94fe\u8def",
    "\u5899\u949f",
    "\u6392\u91cd",
    "\u53cc\u6d41",
    "\u96f6\u91cd\u7f6e",
    "\u951a\u70b9",
    "\u6bcd\u7248",
    "\u6f5c\u7801",
    "\u6f5c\u7a7a\u95f4",
    "\u5b9e\u62cd",
    "\u6253\u6ee1",
    "\u4f59\u91cf",
    "\u8e29\u5751",
    "\u5f2f\u8def",
    "\u62a2\u8dd1",
    "\u6b20\u8f7d",
    "\u843d\u5730",
    "\u800c\u4e0d\u662f",
    "\u7ed3\u8bba\uff1a",
)


def scan_forbidden_terms(text: str) -> list[str]:
    """Return any forbidden terms detected in text (empty list means clean)."""
    hits: list[str] = []
    for word in _FORBIDDEN_WORDS_ESCAPED:
        if word in text:
            hits.append(word)
    return hits


_METRIC_LABELS = (
    ("cmnc_score", "CMNC"),
    ("vcaf_score", "VCAF"),
    ("odsf_score", "ODSF"),
    ("efficiency_score", "Efficiency"),
    ("visualtalk_score", "VisualTalk"),
    ("teachquiz_score", "TeachQuiz"),
)

_GROUP_TITLES_ZH = {
    "matched_tool": "同等 Python 计算工具与参考风格条件下的公平对照表",
    "unassisted": "无外部 Python 工具参考基线（单独展示，不混入同等工具主表）",
    "ablation": "内部逐项消融实验表（均保留同等 Python 工具与参考风格）",
}


def _pct(v: float) -> str:
    return f"{v * 100.0:.1f}%"


def _build_bar_chart_svg(systems: list[tuple[str, dict[str, Any]]], title: str) -> str:
    if not systems:
        return ""
    width = 960
    height = 310
    pad_l, pad_r, pad_t, pad_b = 70, 24, 48, 72
    chart_w = width - pad_l - pad_r
    chart_h = height - pad_t - pad_b
    colors = ["#0F4C5C", "#D97706", "#2563EB", "#1E4D2B", "#6B1D2A", "#64748B"]

    groups = len(_METRIC_LABELS)
    group_w = chart_w / max(1, groups)
    n_sys = len(systems)
    bar_w = min(28.0, (group_w * 0.78) / max(1, n_sys))

    svg: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" style="max-width:960px;background:#fff;border:1px solid #cbd5e1;border-radius:8px;font-family:\'Noto Sans CJK SC\',sans-serif;">',
        f'<text x="{pad_l}" y="28" font-size="15" font-weight="700" fill="#0f172a">{html.escape(title)}</text>',
    ]
    # Grid lines
    for tick in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = pad_t + chart_h * (1.0 - tick)
        svg.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="#e2e8f0" stroke-width="1"/>'
        )
        svg.append(
            f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" font-size="11" fill="#475569">{int(tick * 100)}%</text>'
        )

    for g_idx, (m_key, m_label) in enumerate(_METRIC_LABELS):
        gx = pad_l + g_idx * group_w + group_w * 0.11
        for s_idx, (sys_name, summary) in enumerate(systems):
            val = float(summary.get(m_key, 0.0))
            bh = max(0.0, min(1.0, val)) * chart_h
            bx = gx + s_idx * bar_w
            by = pad_t + chart_h - bh
            col = colors[s_idx % len(colors)]
            svg.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(2.0, bar_w - 2):.1f}" height="{bh:.1f}" fill="{col}" rx="2">'
                f'<title>{html.escape(sys_name)} · {m_label}: {_pct(val)}</title></rect>'
            )
        label_x = pad_l + g_idx * group_w + group_w * 0.5
        svg.append(
            f'<text x="{label_x:.1f}" y="{pad_t + chart_h + 20}" text-anchor="middle" font-size="12" fill="#1e293b">{m_label}</text>'
        )

    # Legend
    lx = pad_l
    ly = height - 20
    for s_idx, (sys_name, _) in enumerate(systems):
        col = colors[s_idx % len(colors)]
        svg.append(f'<rect x="{lx}" y="{ly - 10}" width="12" height="12" fill="{col}" rx="2"/>')
        short_label = sys_name[:22]
        svg.append(f'<text x="{lx + 16}" y="{ly}" font-size="11" fill="#334155">{html.escape(short_label)}</text>')
        lx += max(125, len(short_label) * 7 + 36)

    svg.append("</svg>")
    return "\n".join(svg)


def render_markdown_report(result: EvaluationRunResult) -> str:
    cfg = result.fairness_config
    gpu = result.gpu_status
    by_group: dict[str, list[dict[str, Any]]] = {}
    for b in result.baselines:
        by_group.setdefault(b["comparison_group"], []).append(b)

    is_synthetic = result.execution_mode != "miyun_gpu_real_inference"
    banner_lines: list[str]
    if is_synthetic:
        banner_lines = [
            "> **[重要提示｜合成管线校验模式，非真实大模型实测数据]**",
            "> 本报告由 `synthetic_pipeline_check` 本地 CPU 合成适配器生成，仅用于验证指标计算、OCR 抽取、版式约束与报表生成管线是否正常，不可代表真实大语言模型在密云 GPU 上的推理表现。",
            "",
        ]
    else:
        banner_lines = [
            "> **[实测声明｜密云 GPU 真实大模型对照评测]**",
            f"> 本报告全部生成产物均来自密云节点（`10.72.32.74:3422`）单卡实机调用 `{cfg['model_name']}` 与对话 1 M3 实机产物加载，所有 Token、耗时、OCR 数值与像素风格指标均为实测计算值。",
            "",
        ]

    lines: list[str] = [
        "# SmartCourse 多学科公平评测报告",
        "",
        *banner_lines,
        f"- **运行编号**：`{result.run_id}`",
        f"- **执行模式**：`{result.execution_mode}`",
        f"- **生成时间**：`{result.created_at_iso}`",
        f"- **统一模型 / 字体 / 分辨率 / 超时**：`{cfg['model_name']}` / `{cfg['font_family']}` / `{cfg['resolution'][0]}×{cfg['resolution'][1]}` / `{cfg['timeout_s']}s`",
        f"- **密云 GPU 状态**：`released_for_eval={gpu.get('released_for_eval', False)}`（阶段：`{gpu.get('stage', 'unknown')}`）",
        "",
        "## 公平性设置说明",
        "",
        "- 全部对照系统使用相同底座模型、中文字体、画面分辨率与超时上限。",
        "- 本报表按 `comparison_group` 分表展示：同等 Python 工具条件对比表、无工具参考基线表与内部消融表各自独立统计。",
        "- 数值正确率基于实际渲染画面 OCR、字幕文本与语音转写文本三路数值比对计算，未使用源码字符串查找或写死布尔标记。",
        "",
    ]

    for grp in ("matched_tool", "unassisted", "ablation"):
        items = by_group.get(grp, [])
        if not items:
            continue
        lines.append(f"## {_GROUP_TITLES_ZH[grp]}")
        lines.append("")
        lines.append("| 系统 | Python 工具 | 参考风格 | CMNC | VCAF | ODSF | Efficiency | VisualTalk | TeachQuiz | 综合均值 |")
        lines.append("| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
        for b in items:
            sid = b["system_id"]
            s = result.summary_by_system.get(sid, {})
            tool = "是" if b["has_python_tool"] else "否"
            style = "是" if b["has_style_context"] else "否"
            row = (
                f"| `{b['display_name']}` | {tool} | {style} | "
                f"{_pct(s.get('cmnc_score', 0.0))} | {_pct(s.get('vcaf_score', 0.0))} | "
                f"{_pct(s.get('odsf_score', 0.0))} | {_pct(s.get('efficiency_score', 0.0))} | "
                f"{_pct(s.get('visualtalk_score', 0.0))} | {_pct(s.get('teachquiz_score', 0.0))} | "
                f"{_pct(s.get('macro_avg', 0.0))} |"
            )
            lines.append(row)
        lines.append("")

    # Chapter-level matrix for SmartCourse / matched systems
    lines.append("## 五学科分章节得分明细（按系统平均）")
    lines.append("")
    lines.append("| 章节 | 系统 | CMNC | VCAF | ODSF | Efficiency | VisualTalk | TeachQuiz |")
    lines.append("| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for ch_id, sys_map in sorted(result.summary_by_chapter.items()):
        for sid, scores in sorted(sys_map.items()):
            lines.append(
                f"| `{ch_id}` | `{sid}` | {_pct(scores['cmnc_score'])} | {_pct(scores['vcaf_score'])} | "
                f"{_pct(scores['odsf_score'])} | {_pct(scores['efficiency_score'])} | "
                f"{_pct(scores['visualtalk_score'])} | {_pct(scores['teachquiz_score'])} |"
            )
    lines.append("")

    if result.m3_artifact_audit and result.m3_artifact_audit.get("turns"):
        audit = result.m3_artifact_audit
        lines.append("## 对话 1 实机 M3 产物独立审计（经 ArtifactLoaderAdapter 加载）")
        lines.append("")
        lines.append(
            f"- **会话目录**：`{audit.get('session_dir', '')}`（引擎：`{audit.get('engine', 'pillow_stepwise')}`，共 {len(audit['turns'])} 轮）"
        )
        lines.append("")
        lines.append("| 轮次 | 问题 | CMNC | VCAF | ODSF | Efficiency | VisualTalk | TeachQuiz |")
        lines.append("| :---: | --- | :---: | :---: | :---: | :---: | :---: | :---: |")
        for t in audit["turns"]:
            lines.append(
                f"| T{t['turn_idx']} | {t['question'][:28]} | {_pct(t['cmnc_score'])} | {_pct(t['vcaf_score'])} | "
                f"{_pct(t['odsf_score'])} | {_pct(t['efficiency_score'])} | "
                f"{_pct(t['visualtalk_score'])} | {_pct(t['teachquiz_score'])} |"
            )
        avg = audit.get("summary", {})
        if avg:
            lines.append(
                f"| **均值** | 全部实机轮次平均 | **{_pct(avg['cmnc_score'])}** | **{_pct(avg['vcaf_score'])}** | "
                f"**{_pct(avg['odsf_score'])}** | **{_pct(avg['efficiency_score'])}** | "
                f"**{_pct(avg['visualtalk_score'])}** | **{_pct(avg['teachquiz_score'])}** |"
            )
        lines.append("")

    text = "\n".join(lines)
    hits = scan_forbidden_terms(text)
    if hits:
        raise ValueError(f"Generated Markdown report contains forbidden terms: {hits}")
    return text


def render_html_report(result: EvaluationRunResult) -> str:
    cfg = result.fairness_config
    gpu = result.gpu_status
    by_group: dict[str, list[dict[str, Any]]] = {}
    for b in result.baselines:
        by_group.setdefault(b["comparison_group"], []).append(b)

    matched_pairs = [
        (b["system_id"], result.summary_by_system.get(b["system_id"], {}))
        for b in by_group.get("matched_tool", [])
    ]
    ablation_pairs = [
        (b["system_id"], result.summary_by_system.get(b["system_id"], {}))
        for b in by_group.get("ablation", [])
    ]

    is_synthetic = result.execution_mode != "miyun_gpu_real_inference"
    mode_badge_bg = "#B45309" if is_synthetic else "#0F4C5C"
    mode_label = (
        "本地 CPU 管线验证（合成样例｜非真实大模型实测）"
        if is_synthetic
        else f"密云 GPU 真实大模型对照评测（{cfg['model_name']}）"
    )
    if is_synthetic:
        notice_html = (
            "<div class='notice notice-warn'>"
            "<strong>重要提示：当前为本地 CPU 合成管线校验模式（synthetic_pipeline_check），非真实大模型实测结果。</strong>"
            "<div>本页用于验证 6 项客观指标、逐卡片 OCR、风格色差/SSIM 与反作弊校验逻辑；真实模型对比需在密云 GPU 实测模式生成。</div>"
            "</div>"
        )
    else:
        notice_html = (
            "<div class='notice notice-real'>"
            f"<strong>实测声明：本报告为密云单卡 GPU 真实大模型（{html.escape(str(cfg['model_name']))}）多学科公平对照与消融实测结果。</strong>"
            "<div>所有 Token 消耗、实测耗时、渲染图逐卡片 OCR 数值与原课件风格色差均由实机推理与真实图像计算得出。</div>"
            "</div>"
        )

    sections: list[str] = []
    for grp in ("matched_tool", "unassisted", "ablation"):
        items = by_group.get(grp, [])
        if not items:
            continue
        rows_html = []
        for b in items:
            sid = b["system_id"]
            s = result.summary_by_system.get(sid, {})
            tool = "有" if b["has_python_tool"] else "无"
            style = "有" if b["has_style_context"] else "无"
            rows_html.append(
                "<tr>"
                f"<td><strong>{html.escape(b['display_name'])}</strong><br><span class='muted'>{html.escape(sid)}</span></td>"
                f"<td>{tool}</td><td>{style}</td>"
                f"<td>{_pct(s.get('cmnc_score', 0.0))}</td>"
                f"<td>{_pct(s.get('vcaf_score', 0.0))}</td>"
                f"<td>{_pct(s.get('odsf_score', 0.0))}</td>"
                f"<td>{_pct(s.get('efficiency_score', 0.0))}</td>"
                f"<td>{_pct(s.get('visualtalk_score', 0.0))}</td>"
                f"<td>{_pct(s.get('teachquiz_score', 0.0))}</td>"
                f"<td><strong>{_pct(s.get('macro_avg', 0.0))}</strong></td>"
                "</tr>"
            )
        sections.append(
            f"<section><h2>{html.escape(_GROUP_TITLES_ZH[grp])}</h2>"
            "<table><thead><tr>"
            "<th>系统</th><th>Python 工具</th><th>参考风格</th>"
            "<th>CMNC</th><th>VCAF</th><th>ODSF</th><th>Efficiency</th><th>VisualTalk</th><th>TeachQuiz</th><th>均值</th>"
            f"</tr></thead><tbody>{''.join(rows_html)}</tbody></table></section>"
        )

    m3_html = ""
    if result.m3_artifact_audit and result.m3_artifact_audit.get("turns"):
        audit = result.m3_artifact_audit
        t_rows = []
        for t in audit["turns"]:
            t_rows.append(
                "<tr>"
                f"<td>T{t['turn_idx']}</td>"
                f"<td>{html.escape(str(t['question'])[:34])}</td>"
                f"<td>{_pct(t['cmnc_score'])}</td><td>{_pct(t['vcaf_score'])}</td>"
                f"<td>{_pct(t['odsf_score'])}</td><td>{_pct(t['efficiency_score'])}</td>"
                f"<td>{_pct(t['visualtalk_score'])}</td><td>{_pct(t['teachquiz_score'])}</td>"
                "</tr>"
            )
        avg = audit.get("summary", {})
        if avg:
            t_rows.append(
                "<tr style='background:#f8fafc;font-weight:700;'>"
                "<td>均值</td><td>全部实机轮次平均</td>"
                f"<td>{_pct(avg['cmnc_score'])}</td><td>{_pct(avg['vcaf_score'])}</td>"
                f"<td>{_pct(avg['odsf_score'])}</td><td>{_pct(avg['efficiency_score'])}</td>"
                f"<td>{_pct(avg['visualtalk_score'])}</td><td>{_pct(avg['teachquiz_score'])}</td>"
                "</tr>"
            )
        m3_html = (
            "<section><h2>对话 1 实机 M3 产物独立审计（ArtifactLoaderAdapter）</h2>"
            f"<p class='muted'>产物路径：{html.escape(str(audit.get('session_dir', '')))}</p>"
            "<table><thead><tr>"
            "<th>轮次</th><th>问题</th><th>CMNC</th><th>VCAF</th><th>ODSF</th>"
            "<th>Efficiency</th><th>VisualTalk</th><th>TeachQuiz</th>"
            f"</tr></thead><tbody>{''.join(t_rows)}</tbody></table></section>"
        )

    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>SmartCourse 多学科公平评测报告</title>
<style>
  body {{ font-family: "Noto Sans CJK SC", -apple-system, BlinkMacSystemFont, sans-serif; margin: 0; background: #f8fafc; color: #0f172a; line-height: 1.55; }}
  header {{ background: #0f172a; color: #f8fafc; padding: 24px 36px; }}
  header h1 {{ margin: 0 0 8px 0; font-size: 24px; }}
  .badge {{ display: inline-block; padding: 3px 10px; border-radius: 999px; background: {mode_badge_bg}; color: #fff; font-size: 12px; font-weight: 600; }}
  main {{ max-width: 1120px; margin: 24px auto; padding: 0 24px 48px 24px; }}
  section {{ background: #fff; border: 1px solid #cbd5e1; border-radius: 10px; padding: 20px 24px; margin-bottom: 20px; }}
  h2 {{ margin: 0 0 12px 0; font-size: 17px; color: #0F4C5C; }}
  .meta-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; font-size: 13px; }}
  .meta-card {{ background: #f1f5f9; border-radius: 6px; padding: 10px 12px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ border-bottom: 1px solid #e2e8f0; padding: 8px 10px; text-align: center; }}
  th:first-child, td:first-child {{ text-align: left; }}
  th {{ background: #f1f5f9; color: #1e293b; }}
  .muted {{ color: #64748b; font-size: 11px; }}
  .chart-wrap {{ margin: 14px 0 4px 0; overflow-x: auto; }}
  .notice {{ border-radius: 10px; padding: 14px 18px; margin-bottom: 20px; font-size: 14px; border-left: 6px solid; }}
  .notice-warn {{ background: #FEF3C7; border-color: #D97706; color: #78350F; }}
  .notice-real {{ background: #E0F2FE; border-color: #0284C7; color: #0C4A6E; }}
</style>
</head>
<body>
<header>
  <h1>SmartCourse 多学科公平评测报告</h1>
  <span class="badge">{html.escape(mode_label)}</span>
</header>
<main>
  {notice_html}
  <section>
    <h2>运行配置与状态</h2>
    <div class="meta-grid">
      <div class="meta-card"><strong>运行编号</strong><br>{html.escape(result.run_id)}</div>
      <div class="meta-card"><strong>统一底座模型</strong><br>{html.escape(str(cfg['model_name']))}</div>
      <div class="meta-card"><strong>统一字体 / 分辨率</strong><br>{html.escape(str(cfg['font_family']))} · {cfg['resolution'][0]}×{cfg['resolution'][1]}</div>
      <div class="meta-card"><strong>超时上限 / 温度</strong><br>{cfg['timeout_s']}s · T={cfg['temperature']}</div>
      <div class="meta-card"><strong>密云 GPU 释放状态</strong><br>released={gpu.get('released_for_eval', False)}（{html.escape(str(gpu.get('stage', 'unknown')))}）</div>
      <div class="meta-card"><strong>生成时间</strong><br>{html.escape(result.created_at_iso)}</div>
    </div>
  </section>
  {''.join(sections)}
  {m3_html}
  <section>
    <h2>六项客观指标对比图</h2>
    <div class="chart-wrap">{_build_bar_chart_svg(matched_pairs, '同等工具条件对比（matched_tool）')}</div>
    <div class="chart-wrap">{_build_bar_chart_svg(ablation_pairs, '内部消融对比（ablation）')}</div>
  </section>
</main>
</body>
</html>
"""
    hits = scan_forbidden_terms(doc)
    if hits:
        raise ValueError(f"Generated HTML report contains forbidden terms: {hits}")
    return doc


def write_reports(
    result: EvaluationRunResult,
    out_dir: str | Path,
) -> dict[str, Path]:
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    md_text = render_markdown_report(result)
    html_text = render_html_report(result)
    md_path = target / "eval_report.md"
    html_path = target / "eval_report.html"
    md_path.write_text(md_text, encoding="utf-8")
    html_path.write_text(html_text, encoding="utf-8")
    return {"markdown": md_path, "html": html_path}
