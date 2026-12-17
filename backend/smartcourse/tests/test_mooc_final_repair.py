"""Caption-repair fixtures only; no real-media or course acceptance."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from app.mooc_final_repair import repair_actual_caption_times,request_actual_native_content_repair
from app.mooc_caption_review import read_srt
from app.mooc_media import _stamp


class FinalCaptionRepairChecks(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']);self.root=Path(self.temporary.name)
        self.video=self.root/'explicit-non-media-fixture.mp4';self.video.write_bytes(b'not actual media')
        self.subtitle=self.root/'runtime/zh-CN/s3_output/subtitles.srt';self.subtitle.parent.mkdir(parents=True)
        self.subtitle.write_text('1\n00:00:00,100 --> 00:00:00,900\n输入二和三。\n')
        (self.subtitle.parent/'timeline.json').write_text(json.dumps({'pages':[{'page_id':1,'start_time':0,'end_time':10}]}))
        self.review=self.root/'mooc-checks/final-captions/zh-CN/caption-review.json';self.review.parent.mkdir(parents=True)
        self.value={'videoVersion':_stamp(self.video),'issues':[{'message':'实际字幕边界与最终音轨偏差超过 0.3 秒。'}],
            'records':[{'actualSrt':read_srt(self.subtitle)[0],'page':1,'independentSpokenStart':.5,'independentSpokenEnd':1.3}]}
        self.review.write_text(json.dumps(self.value))

    def tearDown(self):self.temporary.cleanup()

    def test_boundary_repair_preserves_exact_text_and_does_not_approve_the_video(self):
        result=repair_actual_caption_times(self.root,'zh-CN',self.video,self.root/'revision')
        self.assertEqual(read_srt(self.subtitle),[{'start':.5,'end':1.3,'text':'输入二和三。'}])
        self.assertEqual(result['acceptance'],'pending_new_final_video_and_independent_review')

    def test_old_video_review_cannot_change_current_subtitles(self):
        before=self.subtitle.read_bytes();self.video.write_bytes(b'changed explicit non-media fixture')
        self.assertIsNone(repair_actual_caption_times(self.root,'zh-CN',self.video,self.root/'revision'))
        self.assertEqual(self.subtitle.read_bytes(),before)

    def test_visual_text_error_cannot_be_replaced_with_a_timing_adjustment(self):
        self.value['issues']=[{'message':'最终字幕存在错字或不可读区域。'}];self.review.write_text(json.dumps(self.value))
        before=self.subtitle.read_bytes()
        self.assertIsNone(repair_actual_caption_times(self.root,'zh-CN',self.video,self.root/'revision'))
        self.assertEqual(self.subtitle.read_bytes(),before)

    def test_only_current_video_static_layout_requests_a_new_native_content_version(self):
        joint=self.root/'s1/mooc/joint-plan.json';joint.parent.mkdir(parents=True)
        joint.write_text(json.dumps({'pages':[{'page_id':1,'visualKind':'static'}]}))
        visual=self.root/'mooc-checks/final-visual/zh-CN/complete-final-visual-review.json';visual.parent.mkdir(parents=True)
        visual.write_text(json.dumps({'videoVersion':_stamp(self.video),'issues':[{
            'page':1,'visualLayer':'ppt_background','message':'Explicit fixture unreadable label','correction':'Increase actual label size'}]}))
        record=request_actual_native_content_repair(self.root,'zh-CN',self.video)
        self.assertEqual(record['affectedPages'],[1])
        self.assertEqual(record['acceptance'],'not_passed_new_content_and_media_version_required')
        self.video.write_bytes(b'changed explicitly non-media fixture')
        self.assertIsNone(request_actual_native_content_repair(self.root,'zh-CN',self.video))
