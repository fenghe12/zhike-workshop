"""Regression tests for bugs uncovered during the exhaustive non-GPU full-stack audit."""
from __future__ import annotations

import json
import os
import re
import sys
import unittest
from pathlib import Path
from lxml import etree as ET

from app.pronunciation_lexicon import compile_utterance_tracks
from app.time_range_repair import parse_time_range
from app import pptx_animation_compiler as compiler


class AuditFixesRegressionTests(unittest.TestCase):
    def test_custom_case_sensitive_rule_not_shadowed_by_default_global_entry(self):
        lex = {
            "entries": [
                {
                    "id": "custom-pyask",
                    "displayTerm": "PyAsk",
                    "spokenSpec": "pie ask",
                    "language": "zh-CN",
                    "mode": "alias_text",
                    "asrExpectedForms": ["pie ask"],
                    "forbiddenAsrForms": ["APS"],
                    "scope": "course",
                    "caseSensitive": True,
                    "enabled": True,
                }
            ]
        }
        out = compile_utterance_tracks("介绍 PyAsk 与小写 pyask 变量。", "zh-CN", lex, {})
        self.assertIn("pie ask", out["ttsInputText"])
        self.assertIn("pyask", out["ttsInputText"])

    def test_fullwidth_chinese_tilde_time_range_parses(self):
        tl = {
            "duration": 120.0,
            "pages": [{"page_id": 1, "start_time": 0.0, "end_time": 120.0, "duration": 120.0}],
            "subtitles": [{"id": "P1-S1", "start": 0.0, "end": 120.0, "text": "示例讲稿"}],
        }
        res = parse_time_range({"lessonId": "L01", "instruction": "01:05～01:15 加上指向左侧课件的手势"}, tl)
        self.assertEqual(res["startSec"], 65.0)
        self.assertEqual(res["endSec"], 75.0)
        self.assertEqual(res["operation"], "avatar_expression_gesture_patch")

    def test_pptx_repeat_count_indefinite_and_dur_indefinite(self):
        spin = ET.fromstring('''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
          <p:timing><p:tnLst><p:par><p:cTn id="1" dur="indefinite" nodeType="tmRoot"><p:childTnLst>
            <p:seq><p:cTn id="2" nodeType="mainSeq"><p:childTnLst>
              <p:par><p:cTn id="3" nodeType="clickEffect"><p:childTnLst>
                <p:animRot by="21600000"><p:cBhvr><p:cTn id="4" dur="1000" repeatCount="indefinite"/><p:tgtEl><p:spTgt spid="2"/></p:tgtEl></p:cBhvr></p:animRot>
              </p:childTnLst></p:cTn></p:par>
            </p:childTnLst></p:cTn></p:seq>
          </p:childTnLst></p:cTn></p:par></p:tnLst></p:timing></p:sld>''')
        fx = compiler.compile_tree(spin, [{"word": "spin", "timeSec": 1.0}], 1)
        self.assertEqual(len(fx), 1)
        self.assertEqual(fx[0]["type"], "rotate")
        self.assertGreaterEqual(fx[0]["repeat"], 100.0)

        bad_dur = ET.fromstring('''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
          <p:timing><p:tnLst><p:par><p:cTn id="1" dur="indefinite" nodeType="tmRoot"><p:childTnLst>
            <p:seq><p:cTn id="2" nodeType="mainSeq"><p:childTnLst>
              <p:par><p:cTn id="3" nodeType="clickEffect"><p:childTnLst>
                <p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="4" dur="indefinite"/><p:tgtEl><p:spTgt spid="2"/></p:tgtEl></p:cBhvr></p:animEffect>
              </p:childTnLst></p:cTn></p:par>
            </p:childTnLst></p:cTn></p:seq>
          </p:childTnLst></p:cTn></p:par></p:tnLst></p:timing></p:sld>''')
        with self.assertRaisesRegex(ValueError, "Invalid or indefinite animation duration"):
            compiler.compile_tree(bad_dur, [{"word": "x", "timeSec": 1.0}], 1)

    def test_academic_scene_gradient_clamps_x_within_490px_plot(self):
        html = (Path(__file__).resolve().parents[1] / "app" / "academic_scene.html").read_text(encoding="utf-8")
        self.assertIn("Math.min(16,490/steps)", html)
        self.assertIn("Math.max(535,Math.min(812", html)

    def test_pptx_player_does_not_hide_emphasis_scale_before_start(self):
        html = (Path(__file__).resolve().parents[1] / "app" / "pptx_player.html").read_text(encoding="utf-8")
        self.assertIn("scaleEntrance=e.type==='scale'&&Math.min(...(e.initial||[1,1]))<0.05", html)
        self.assertIn("ctx.globalAlpha*=p", html)


if __name__ == "__main__":
    unittest.main()
