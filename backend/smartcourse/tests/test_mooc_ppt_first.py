"""Ordering fixtures only; no generated-course acceptance is established here."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.mooc_content import generate_reviewed_content


class PptBeforeAnimationChecks(unittest.TestCase):
    def test_native_deck_and_page_records_survive_a_later_animation_failure(self):
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            root=Path(temporary);folder=root/'s1/mooc';folder.mkdir(parents=True)
            context={'lesson':{'id':'fixture-L01','minutes':15},'planRevision':1,
                'sources':[],'previousLessons':[],'glossary':{},'visualTheme':{},'audience':'fixture','language':'zh-CN'}
            page={'page_id':1,'unitId':'fixture-U01','visualKind':'manim','targetSeconds':90,
                'script_text':'exact source sentence','sentences':[{'id':'fixture-S01','text':'exact source sentence'}],
                'actions':[{'id':'fixture-A01','sentenceId':'fixture-S01','triggerText':'exact source sentence'}]}
            joint={'lessonId':'fixture-L01','planRevision':1,'courseContext':context,
                'sourceMaterials':[{'id':'fixture-retrieved-source','text':'Actual retrieved teaching material.'}],
                'pages':[page],'courseAgreements':{'visualTheme':{}}}
            (folder/'joint-override.json').write_text(json.dumps(joint))
            task={'id':'fixture-task','inputs':{'moocContext':context,'topic':'fixture topic'}}
            calls=[]
            def native(topic,output,**kwargs):
                calls.append('native');self.assertNotIn('previewAsset',kwargs['teaching_plan']['pages'][0])
                self.assertEqual(kwargs['source_material'],joint['sourceMaterials'])
                self.assertNotEqual(kwargs['source_material'],context['sources'])
                Path(output).write_bytes(b'explicit fixture deck')
                return {'generator':'official-deeppresenter-agentloop','inspectionDirectory':'fixture-inspections'}
            def render(*args,**kwargs):calls.append('ppt-images');return [root/'fixture-page.png']
            def animation(*args,**kwargs):
                calls.append('animation');raise RuntimeError('explicit later animation failure')
            with patch.dict(os.environ,{'SMARTCOURSE_MANIM_PYTHON':__file__,'SMARTCOURSE_ROOT':str(root)}),\
                 patch('app.mooc_reference_review.refresh_reference_content',return_value=None),\
                 patch('app.mooc_review.review_joint_plan_before_media',return_value=joint),\
                 patch('app.deeppresenter_native.generate_native',side_effect=native),\
                 patch('app.mooc_ppt_binding.bind_actual_viewports',return_value={}),\
                 patch('app.pptx_render.render_pptx',side_effect=render),\
                 patch('app.mooc_content.page_context',return_value={}),\
                 patch('app.mooc_content.produce_reviewed_animation',side_effect=animation):
                with self.assertRaisesRegex(RuntimeError,'explicit later animation failure'):
                    generate_reviewed_content(task,root,None,lambda *args:None)
            self.assertEqual(calls,['native','ppt-images','animation'])
            saved=folder/'content-versions/version-01/native-before-animations.pptx'
            self.assertEqual(saved.read_bytes(),b'explicit fixture deck')
            record=json.loads((saved.parent/'native-ppt-stage.json').read_text())
            self.assertEqual(record['courseAcceptance'],'not_passed')
            self.assertFalse((root/'mooc-checks/acceptance.json').exists())


if __name__=='__main__':unittest.main()
