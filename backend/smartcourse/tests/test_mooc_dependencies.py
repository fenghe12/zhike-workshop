"""Explicit reference-index fixtures; no actual course or media acceptance."""
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

from app.mooc_dependencies import compare_references
from app.mooc_source_coverage import indexed_spans


class ReferenceUpdateChecks(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']);self.root=Path(self.directory.name)
        parent={'lessonId':'L01','sourceTaskId':'explicit-original-fixture','contentRevision':0,
            'actualContentPath':'explicit-fixture-only','actualPages':[],'actualObjects':[],
            'actualClaims':[{'id':'L01-P01-C01','page':1,'statement':'输入为二，权重为零点五。','conditions':[],
                'derivedFrom':[],'sourceRefs':[],'mathStatements':[]},
                {'id':'L01-P02-C01','page':2,'statement':'另一个独立案例。','conditions':[],'derivedFrom':[],'sourceRefs':[],'mathStatements':[]}]}
        self.context={'lesson':{'id':'L02','uses':['权重']},'previousLessons':[parent]}
        joint={'courseContext':self.context,'pages':[{'page_id':1,
            'claims':[{'id':'L02-P01-C01','derivedFrom':['L01-P01-C01']}],'sentences':[]}]}
        path=self.root/'s1/mooc/joint-plan.json';path.parent.mkdir(parents=True);path.write_text(json.dumps(joint))

    def tearDown(self):self.directory.cleanup()

    def test_unreferenced_case_change_does_not_regenerate_the_lecture(self):
        changed=copy.deepcopy(self.context);changed['previousLessons'][0]['actualClaims'][1]['statement']='独立案例有新的数值。'
        self.assertTrue(compare_references(self.root,changed)['unchanged'])

    def test_actual_referenced_value_change_reports_the_consumer_page(self):
        changed=copy.deepcopy(self.context);changed['previousLessons'][0]['actualClaims'][0]['statement']='输入为二，权重为一。'
        result=compare_references(self.root,changed)
        self.assertFalse(result['unchanged']);self.assertEqual(result['affectedPages'],[1])

    def test_origin_version_change_alone_preserves_valid_media(self):
        changed=copy.deepcopy(self.context);changed['previousLessons'][0].update(sourceTaskId='explicit-new-fixture',contentRevision=1)
        self.assertTrue(compare_references(self.root,changed)['unchanged'])

    def test_actual_layout_change_only_invalidates_a_layout_reference(self):
        context=copy.deepcopy(self.context)
        context['previousLessons'][0]['actualObjects']=[{'id':'L01-P01-O01','page':1,'description':'explicit fixture input marker',
            'expectedLabels':['x'],'semanticValues':{'x':2},'observedLayout':{'center':[0,0,0],'width':1,'height':1}}]
        path=self.root/'s1/mooc/joint-plan.json';joint=json.loads(path.read_text());joint['courseContext']=context
        joint['pages'][0]['sentences']=[{'previousReferences':[{'lessonId':'L01','claimIds':[],
            'objectIds':['L01-P01-O01'],'sentenceIds':[],'aspects':['layout']}]}]
        path.write_text(json.dumps(joint))
        changed=copy.deepcopy(context);changed['previousLessons'][0]['actualObjects'][0]['observedLayout']['center']=[1,0,0]
        self.assertFalse(compare_references(self.root,changed)['unchanged'])
        joint['pages'][0]['sentences'][0]['previousReferences'][0]['aspects']=['values'];path.write_text(json.dumps(joint))
        self.assertTrue(compare_references(self.root,changed)['unchanged'])

    def test_source_spans_preserve_every_original_character_and_location(self):
        text='First actual sentence.\nAn actual numerical condition: x=0.5. '+('Long source clause without omitted words '*60)
        spans=indexed_spans(text)
        self.assertEqual(''.join(s['text'] for s in spans),text)
        for span in spans:self.assertEqual(text[span['start']:span['end']],span['text'])
