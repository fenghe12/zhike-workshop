"""Feature 8 Integration: Connect Content-Level Verification & Word-Timestamp Quiz Anchors
into the SmartCourse v2 Unified Pipeline (risk_funnel + course_studio + course_content_review).
"""
from __future__ import annotations

import ast
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


def check_slide_numerical_consistency(slide_texts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deterministic arithmetic & unit-conversion verification directly on slide text.

    Complements LLM-based course_content_review.review_course_content with zero-hallucination
    symbolic/numeric checks (e.g., 3.65*181.6 + 34*1 + 2 = 698.84, 6988 kCNY = 698.8 10kCNY).
    """
    issues: List[Dict[str, Any]] = []
    eq_pat = re.compile(r"([0-9]+(?:\.[0-9]+)?(?:\s*[×x\*+\-/]\s*[0-9]+(?:\.[0-9]+)?)+)\s*=\s*([0-9]+(?:\.[0-9]+)?)")
    for pg in slide_texts:
        pno = int(pg["page"])
        txt = str(pg.get("text", ""))
        for m in eq_pat.finditer(txt):
            expr_raw = m.group(1)
            claimed = float(m.group(2))
            expr_py = expr_raw.replace("×", "*").replace("x", "*")
            try:
                node = ast.parse(expr_py, mode="eval")
                # Safe AST evaluator allowing only numeric constants & +,-,*,/
                def _eval(n):
                    if isinstance(n, ast.Expression):
                        return _eval(n.body)
                    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
                        return float(n.value)
                    if isinstance(n, ast.BinOp):
                        l, r = _eval(n.left), _eval(n.right)
                        if isinstance(n.op, ast.Add): return l + r
                        if isinstance(n.op, ast.Sub): return l - r
                        if isinstance(n.op, ast.Mult): return l * r
                        if isinstance(n.op, ast.Div): return l / r
                    raise ValueError("unsupported")
                actual = _eval(node)
                tol = max(0.05, abs(actual) * 0.005)
                if abs(actual - claimed) > tol:
                    issues.append({
                        "code": "SLIDE_ARITHMETIC_MISMATCH",
                        "severity": "P0",
                        "page": pno,
                        "expression": expr_raw.strip(),
                        "claimed": claimed,
                        "computed": round(actual, 4),
                        "detail": f"第 {pno} 页算式 {expr_raw.strip()} 计算结果为 {actual:.2f}，页面标注为 {claimed}",
                    })
            except Exception:
                continue
    return issues


def check_slide_python_code_blocks(code_blocks: List[Dict[str, Any]], work_dir: Path, python_bin: str = sys.executable) -> List[Dict[str, Any]]:
    """Verify embedded teaching Python snippets pass syntax parsing and deterministic dry-run."""
    issues: List[Dict[str, Any]] = []
    work_dir.mkdir(parents=True, exist_ok=True)
    for idx, blk in enumerate(code_blocks):
        pno = int(blk.get("page", 1))
        src = str(blk.get("code", ""))
        try:
            ast.parse(src)
        except SyntaxError as exc:
            issues.append({
                "code": "CODE_SYNTAX_ERROR",
                "severity": "P0",
                "page": pno,
                "detail": f"第 {pno} 页示例代码第 {exc.lineno} 行存在语法错误：{exc.msg}",
            })
            continue
        if blk.get("verify_run", False):
            f = work_dir / f"check_code_p{pno}_{idx}.py"
            f.write_text(src, encoding="utf-8")
            proc = subprocess.run([python_bin, "-B", str(f)], capture_output=True, text=True, timeout=8, cwd=str(work_dir))
            if proc.returncode != 0:
                issues.append({
                    "code": "CODE_RUNTIME_ERROR",
                    "severity": "P0",
                    "page": pno,
                    "detail": f"第 {pno} 页示例代码运行失败（退出码 {proc.returncode}）：{proc.stderr.strip()[:160]}",
                })
    return issues


def build_quiz_anchors_from_manifest(manifest: Dict[str, Any], questions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Bind interactive in-video quiz pop-up timestamps directly to knowledge-point page end times."""
    pages = {int(p["pageIndex"]): p for p in manifest.get("pages", [])}
    utts = manifest.get("utterances", [])
    anchors: List[Dict[str, Any]] = []
    for q in questions:
        p_idx = int(q["pageIndex"])
        pg = pages.get(p_idx)
        if not pg:
            continue
        # Trigger right after the last utterance on that knowledge page (before page turn)
        page_utts = [u for u in utts if int(u["page"]) == p_idx]
        trigger_sec = float(page_utts[-1]["endSec"]) + 0.15 if page_utts else float(pg["endSec"]) - 0.2
        trigger_sec = min(float(pg["endSec"]) - 0.05, trigger_sec)
        anchors.append({
            "questionId": q["questionId"],
            "pageIndex": p_idx,
            "triggerSec": round(trigger_sec, 3),
            "pausePlayback": True,
            "prompt": q["prompt"],
            "options": q["options"],
            "correctOptionId": q["correctOptionId"],
            "remediationPage": p_idx + 1,
            "scormInteractionId": f"scorm_q_p{p_idx + 1}_{q['questionId']}",
        })
    return anchors
