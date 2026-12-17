"""Explicit checker fixtures, never course or speech acceptance."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from app.mooc_alignment import measured_word_alignment


class WordAlignmentChecks(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.audio=Path(self.directory.name)/'explicit-non-audio-fixture.wav'
        self.page={'sentences':[{'id':'s1','text':'输入两个数。'},{'id':'s2','text':'结果等于五。'}],
            'actions':[{'id':'a1','sentenceId':'s2','triggerText':'结果'}]}

    def tearDown(self):self.directory.cleanup()

    def words(self,words):
        self.audio.with_suffix('.words.json').write_text(json.dumps({'method':'faster_whisper_actual_word_timestamps',
            'audio':str(self.audio),'language':'zh','words':words},ensure_ascii=False))

    def test_sentence_srt_is_not_word_alignment(self):
        with self.assertRaises(ValueError):measured_word_alignment(self.page,self.audio,4)

    def test_word_cues_use_measured_words_not_equal_page_budgets(self):
        self.words([{'text':'输入两个数。','start':.1,'end':1.2},{'text':'结果','start':2.3,'end':2.6},{'text':'等于五。','start':2.7,'end':3.2}])
        result=measured_word_alignment(self.page,self.audio,4)
        self.assertEqual(result['steps'][0]['start'],2.3)
        self.assertTrue(result['steps'][0]['wordBoundary'])
        self.assertEqual(result['coverage'],1)

    def test_missing_spoken_sentence_cannot_pass(self):
        self.words([{'text':'输入两个数。','start':.1,'end':1.2}])
        with self.assertRaises(ValueError):measured_word_alignment(self.page,self.audio,4)

    def test_large_word_interval_cannot_claim_point_three_second_precision(self):
        self.words([{'text':'输入两个数结果等于五','start':.1,'end':3.2}])
        with self.assertRaises(ValueError):measured_word_alignment(self.page,self.audio,4)

    def test_chinese_numerals_and_recognized_digits_preserve_values_and_timing(self):
        from app.mooc_subtitles import subtitle_blocks
        page={'page_id':1,'sentences':[{'id':'s1','text':'输入二和三。'},{'id':'s2','text':'输出为负零点五。'}],
            'actions':[{'id':'a1','sentenceId':'s2','triggerText':'输出'}]}
        self.words([{'text':'输入','start':.1,'end':.4},{'text':'2','start':.4,'end':.7},
            {'text':'和','start':.7,'end':.9},{'text':'3。','start':.9,'end':1.2},
            {'text':'输出','start':2.0,'end':2.3},{'text':'为','start':2.3,'end':2.5},
            {'text':'-0.5。','start':2.5,'end':3.1}])
        aligned=measured_word_alignment(page,self.audio,4)
        rows=subtitle_blocks(page,aligned,10)
        self.assertEqual(''.join(r['text'] for r in rows),'输入二和三。输出为负零点五。')
        self.assertEqual(rows[1]['start'],12)
        self.assertEqual(rows[1]['end'],13.1)
        self.assertEqual(aligned['steps'][0]['start'],2)

    def test_decimal_and_negative_errors_cannot_be_hidden_by_high_text_coverage(self):
        for expected,actual in [('二点三','23'),('负二','2')]:
            page={'sentences':[{'id':'s1','text':'现在讨论输入特征与模型计算。'*8+'输入为'+expected+'。'}],'actions':[]}
            text='现在讨论输入特征与模型计算。'*8+'输入为'+actual+'。'
            self.words([{'text':text,'start':.1,'end':30}])
            with self.subTest(expected=expected),self.assertRaises(ValueError):measured_word_alignment(page,self.audio,31)
