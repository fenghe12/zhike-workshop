"""Saved-input fixtures only; no actual course or content approval."""
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

from app.mooc_joint_plan import validate_outline,recorded_page_value,draft_unit_script
from app.mooc_outline_review import apply_outline_revision,validate_outline_issue_sources,active_external_outline_review,locate_field_fragment


class TeachingInputRestoreChecks(unittest.TestCase):
    def test_missing_page_field_keeps_matching_spoken_response_for_repair_but_rejects_other_sentences(self):
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            root=Path(temporary);run=root/'runs/run-1';(run/'attempt-1').mkdir(parents=True)
            request={'courseContext':{},'currentPage':{'page_id':2},'entireLectureOutline':[],
                'actualSourceUnits':[],'previousPageClaims':[],'acceptedSpokenScript':'Actual fixed narration.',
                'speechSentences':[{'id':'L01-P02-S01','text':'Actual fixed narration.'}]}
            (run/'input.json').write_text(json.dumps({'prompt':'Explicit fixture request\n'+json.dumps(request)}))
            response={'/page_id':2,'claims':[],'visualObjects':[],
                'sentences':[{'id':'L01-P02-S01'}],'actions':[]}
            file=run/'attempt-1/attempt-1.json';file.write_text(json.dumps({'rawText':json.dumps(response)}))
            self.assertEqual(recorded_page_value(root,request),(response,file))
            response['sentences'][0]['id']='L01-P03-S01'
            file.write_text(json.dumps({'rawText':json.dumps(response)}))
            self.assertEqual(recorded_page_value(root,request),(None,None))

    def test_interrupted_review_keeps_actual_draft_but_review_is_still_mandatory_on_resume(self):
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        script='这是固定输入的教学说明，用于检查中断后的正文恢复。'
        request={'courseContext':{'language':'zh-CN','previousLessons':[]},
            'currentPage':{'unitId':'fixture-U01','purpose':'解释固定概念'},
            'narrationBudget':{'minimumCharacters':1,'maximumCharacters':200,'estimatedCharacters':50,'targetSeconds':20},
            'withinLecturePosition':{'subsequentUnits':[]}}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit fixture model',
            gateway_url='http://127.0.0.1/v1/chat/completions'),respond_json=Mock(return_value={'script_text':script}))
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            root=Path(temporary)
            with patch('app.mooc_script_review.review_and_revise_spoken_unit',
                       side_effect=[ValueError('explicit interrupted review'),{'script_text':script}])as review:
                with self.assertRaisesRegex(ValueError,'explicit interrupted review'):
                    draft_unit_script(request,gateway,root)
                cached=json.loads((root/'spoken-script.json').read_text())
                self.assertEqual(cached['script_text'],script)
                self.assertEqual(cached['reviewStatus'],'pending_independent_teaching_and_visual_review')
                self.assertEqual(draft_unit_script(request,gateway,root),script)
                self.assertEqual(gateway.respond_json.call_count,1)
                self.assertEqual(review.call_count,2)

    def test_quote_glyph_mapping_preserves_actual_words_and_rejects_changed_numbers(self):
        text='左侧“面积”数值变为120平米，右侧价格为550万。'
        found=locate_field_fragment(text,"左侧'面积'数值变为120平米")
        self.assertEqual(found['quote'],'左侧“面积”数值变为120平米')
        self.assertEqual(text[found['start']:found['end']],found['quote'])
        self.assertIsNone(locate_field_fragment(text,"左侧'面积'数值变为130平米"))

    def test_real_field_fragments_can_be_located_even_when_a_review_lists_them_in_reverse_order(self):
        units=[{'page_id':1,'visualDescription':'First actual fact. Second actual fact.'}]
        issue={'sourceQuotes':[{'page':1,'field':'visualDescription','quote':'Second actual fact.…First actual fact.'}]}
        validate_outline_issue_sources(issue,units,{})
        fragments=issue['sourceQuotes'][0]['actualFieldFragments']
        self.assertEqual([row['quote']for row in fragments],['First actual fact.','Second actual fact.'])
        field_only={'sourceQuotes':[{'page':1,'field':'visualDescription'}]}
        validate_outline_issue_sources(field_only,units,{})
        self.assertEqual(field_only['sourceQuotes'][0]['quote'],units[0]['visualDescription'])

    def test_outline_defect_cannot_quote_another_unit_or_claim_different_visuals_are_identical(self):
        units=[{'page_id':1,'purpose':'Explain regression.','visualDescription':'Actual regression case.'},
               {'page_id':2,'purpose':'Answer a vector question.','visualDescription':'Actual vector question.'}]
        issue={'sourceQuotes':[{'page':2,'field':'visualDescription','quote':'Actual regression case.'}]}
        with self.assertRaises(ValueError):validate_outline_issue_sources(issue,units,{})
        issue={'sourceQuotes':[{'page':1,'field':'visualDescription','quote':'Actual regression case.'},
                               {'page':2,'field':'visualDescription','quote':'Actual vector question.'}],
               'duplicatePair':{'firstPage':1,'secondPage':2,'relation':'identical_visual_description'}}
        with self.assertRaises(ValueError):validate_outline_issue_sources(issue,units,{})

    def test_actual_external_defect_survives_unrelated_changes_until_its_source_field_changes(self):
        lesson={'id':'L01'};record={'reviewer':{'kind':'independent_agent'},'lecture':lesson,
            'issues':[{'pages':[1],'message':'Actual numeric defect','correction':'Correct the actual relation',
                       'sourceQuotes':[{'page':1,'field':'visualDescription','quote':'Actual contradictory arithmetic.'}]}]}
        units=[{'page_id':1,'visualDescription':'Actual contradictory arithmetic.'},{'page_id':2,'visualDescription':'Unrelated changed unit.'}]
        self.assertEqual(len(active_external_outline_review(record,units,lesson)['issues']),1)
        units[0]['visualDescription']='Actual corrected arithmetic.'
        self.assertIsNone(active_external_outline_review(record,units,lesson))

    def test_duplicate_visual_merge_keeps_all_distinct_teaching_and_full_lecture_budget(self):
        context={'lesson':{'id':'L01','minutes':15,'introduces':['输入特征'],'uses':[]},'reservedFutureConcepts':[]}
        pages=[{'page_id':i,'title':'Explicit fixture '+str(i),'purpose':'Explicit source-supported learning purpose '+str(i),
            'concepts':['输入特征'],'visualKind':'manim','visualDescription':'Distinct actual fixture visual step '+str(i),
            'targetSeconds':90,'materialQuery':'Explicit fixture source'}for i in range(1,11)]
        pages[6]['visualDescription']=pages[5]['visualDescription']
        original=validate_outline({'pages':pages},context)
        instruction={'pageEdits':[],'newOrder':[i for i in range(1,11)if i!=7]}
        revised,merges,_=apply_outline_revision(original,instruction,context,validate_outline)
        self.assertEqual(len(revised),9)
        self.assertEqual({p['visualDescription']for p in original},{p['visualDescription']for p in revised})
        self.assertAlmostEqual(sum(page['targetSeconds']for page in revised),900,places=3)
        self.assertEqual(len(merges),1)
        with self.assertRaisesRegex(ValueError,'已指定课件页数'):
            apply_outline_revision(original,instruction,context,validate_outline,10)
        unique=copy.deepcopy(original);unique[6]['visualDescription']='A genuinely different required teaching step'
        with self.assertRaisesRegex(ValueError,'全部视觉教学步骤'):
            apply_outline_revision(unique,instruction,context,validate_outline)

    def test_revalidation_preserves_time_proposals_and_canonical_concepts(self):
        context={'lesson':{'id':'L01','minutes':15,'introduces':['输入特征'],'uses':[]},'reservedFutureConcepts':[]}
        raw={'pages':[{'page_id':i,'title':'explicit fixture unit '+str(i),'purpose':'explicit fixture learning purpose',
            'concepts':['输入特征','输入特征 (x)'],'visualKind':'manim' if i==1 else 'static',
            'visualDescription':'explicit fixture diagram','targetSeconds':60 if i<3 else 90,'materialQuery':'explicit fixture source'}for i in range(1,11)]}
        first=validate_outline(raw,context);second=validate_outline({'pages':first},context)
        self.assertEqual(first,second)
        self.assertEqual(first[0]['modelProposedSeconds'],60)
        self.assertEqual(first[0]['concepts'],['输入特征'])
        self.assertAlmostEqual(sum(page['targetSeconds']for page in first),900,places=3)

    def test_time_proposal_metadata_does_not_discard_the_same_actual_input(self):
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as temporary:
            root=Path(temporary);run=root/'runs/run-1';(run/'attempt-1').mkdir(parents=True)
            request={'courseContext':{'lesson':'explicit fixture lesson'},'currentPage':{'page_id':1,'targetSeconds':90,'modelProposedSeconds':60},
                'entireLectureOutline':[],'actualSourceUnits':[],'previousPageClaims':[]}
            (run/'input.json').write_text(json.dumps({'prompt':'Explicit fixture request\n'+json.dumps(request)}))
            value={'page_id':1,'sentences':[]};(run/'attempt-1/attempt-1.json').write_text(json.dumps({'rawText':json.dumps(value)}))
            changed=copy.deepcopy(request);changed['currentPage']['modelProposedSeconds']=90
            restored,source=recorded_page_value(root,changed)
            self.assertEqual(restored,value)
            changed['courseContext']['lesson']='different actual teaching requirement'
            self.assertEqual(recorded_page_value(root,changed),(None,None))
