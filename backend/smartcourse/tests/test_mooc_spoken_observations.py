"""Explicit review-input fixtures, never actual course acceptance."""
import json
import copy
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from app.mooc_script_review import CRITERIA, CRITERION_MEANINGS, active_spoken_observations, review_and_revise_spoken_unit, unit_review_contract, validate_unit_review_scope,recorded_spoken_revision


class SpokenObservationChecks(unittest.TestCase):
    def test_refiner_gets_real_case_guidance_and_cannot_accept_unchanged_text(self):
        request={'currentPage':{'unitId':'fixture-U01','title':'固定内容','purpose':'解释固定概念','concepts':[]},
            'withinLecturePosition':{'subsequentUnits':[]}}
        original='原稿仍有旧的解释问题。';revised='根据实际案例明确解释当前关系。'
        record=self.record();record['advisoryForReviewers']=[{'guidance':'Use the actual fixture case 120 and 4, prediction 540 versus truth 550.'}]
        passed={'reviewedUnitId':'fixture-U01','reviewedUnitPurpose':request['currentPage']['purpose'],
            'assessments':[{'criterion':criterion,'status':'passed','observation':'Explicit fixture observation','defects':[]}
                for criterion in sorted(CRITERIA)]}
        failed=copy.deepcopy(passed);row=next(r for r in failed['assessments']if r['criterion']=='substantive_explanation')
        row.update(status='failed',defects=[{'location':'fixture passage','quote':original,'message':'Missing concrete explanation.',
            'correction':'Use the supplied actual case.','requiredPurposeQuote':request['currentPage']['purpose']}])
        patch_value={'replacements':[{'path':['script_text'],'before':original,'after':revised}]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit fixture model',gateway_url='http://127.0.0.1/v1/chat/completions'),
            respond_json=Mock(side_effect=[failed,{'script_text':original},patch_value,passed]))
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            directory=Path(temporary);(directory/'external-actual-spoken-review.json').write_text(json.dumps(record))
            result=review_and_revise_spoken_unit(request,original,gateway,directory,lambda value:value,{})
        self.assertEqual(result['script_text'],revised)
        revision_prompt=gateway.respond_json.call_args_list[1].args[0]
        payload=json.loads(revision_prompt[revision_prompt.index('\n{')+1:])
        self.assertEqual(payload['historicalIndependentActualReview']['advisoryForReviewers'],record['advisoryForReviewers'])
        retry_prompt=gateway.respond_json.call_args_list[2].args[0]
        self.assertIn('修订后的实际全文与原稿完全相同',retry_prompt)

    def test_wrong_excerpt_order_identifies_only_its_real_quote_field(self):
        request={'currentPage':{'unitId':'fixture-U01','title':'回顾固定内容','purpose':'回顾固定概念','concepts':[]},
            'withinLecturePosition':{'subsequentUnits':[]}}
        original='先回顾核心。最后介绍下一单元。';revised='先回顾核心。最后连接已经学过的概念。'
        passed={'reviewedUnitId':'fixture-U01','reviewedUnitPurpose':request['currentPage']['purpose'],
            'assessments':[{'criterion':criterion,'status':'passed','observation':'Preserved fixture observation','defects':[]}
                for criterion in sorted(CRITERIA)]}
        bad=copy.deepcopy(passed);index=next(i for i,row in enumerate(bad['assessments'])if row['criterion']=='within_lecture_continuity')
        wrong='最后介绍下一单元。...先回顾核心。'
        bad['assessments'][index].update(status='failed',defects=[{'location':'fixture ending','quote':wrong,
            'message':'Keep the summary connected to actual prior content.','correction':'Clarify the ending.'}])
        field=['assessments',index,'defects',0,'quote']
        repair={'replacements':[{'path':field,'before':wrong,'after':'最后介绍下一单元。'}]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit fixture model',
            gateway_url='http://127.0.0.1/v1/chat/completions'),respond_json=Mock(side_effect=[bad,repair,{'script_text':revised},passed]))
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            result=review_and_revise_spoken_unit(request,original,gateway,Path(temporary),lambda value:value,{})
        self.assertEqual(result['script_text'],revised)
        self.assertEqual(bad['assessments'][index]['defects'][0]['quote'],wrong)
        feedback_prompt=gateway.respond_json.call_args_list[1].args[0]
        feedback=json.loads(feedback_prompt[feedback_prompt.rindex('\n{')+1:])
        message=feedback['actualValidationFailure'];diagnostic=json.loads(message[message.index('{'):])
        self.assertEqual(diagnostic['fields'][0]['path'],field)
        self.assertEqual(diagnostic['fields'][0]['before'],wrong)
        self.assertEqual(diagnostic['actualCurrentScript'],original)

    def test_failed_actual_revision_is_restored_only_for_its_complete_input(self):
        request={'request':{'currentPage':{'unitId':'fixture-U05'}},'actualPreviousScript':'Original actual words.',
            'actualIndependentDefects':[{'message':'Explain the actual category example.'}]}
        value={'script_text':'Actual revised explanation retaining y_hat for a later pronunciation repair.'}
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            root=Path(temporary);run=root/'runs/run-001/version-01/spoken-revision/runs/run-1';run.mkdir(parents=True)
            (run/'input.json').write_text(json.dumps({'prompt':'Explicit fixture request\n'+json.dumps(request)}))
            source=run/'attempt-4-candidate.json';source.write_text(json.dumps(value));before=source.read_bytes()
            self.assertEqual(recorded_spoken_revision(root,request),(value,source))
            self.assertEqual(source.read_bytes(),before)
            different=copy.deepcopy(request);different['actualPreviousScript']='Different actual words.'
            self.assertEqual(recorded_spoken_revision(root,different),(None,None))
            source.write_text(json.dumps({'script_text':request['actualPreviousScript']}))
            self.assertEqual(recorded_spoken_revision(root,request),(None,None))

    def test_a_saved_actual_review_repairs_only_its_wrong_purpose_field_before_actual_revision(self):
        request={'currentPage':{'unitId':'fixture-U01','title':'固定内容','purpose':'解释固定概念','concepts':[]},
            'withinLecturePosition':{'subsequentUnits':[]}}
        original='这是固定概念的讲稿。';revised='这是有解释的固定概念讲稿。'
        review={'reviewedUnitId':'fixture-U01','reviewedUnitPurpose':'解释固定概念',
            'assessments':[{'criterion':criterion,'status':'passed','observation':'explicit fixture observation',
                'defects':[]}for criterion in sorted(CRITERIA)]}
        raw=copy.deepcopy(review)
        index=next(i for i,row in enumerate(raw['assessments'])if row['criterion']=='substantive_explanation')
        raw['assessments'][index].update(status='failed',defects=[{'quote':'固定概念','location':'fixture words',
            'message':'explicit fixture missing reasoning','correction':'explain the actual concept',
            'requiredPurposeQuote':'a different lecture purpose'}])
        patch={'replacements':[{'path':['assessments',index,'defects',0,'requiredPurposeQuote'],
            'before':'a different lecture purpose','after':'解释固定概念'}]}
        payload={'unitAssessmentScope':unit_review_contract(request),'reviewProtocolVersion':4,
            'criterionDefinitions':CRITERION_MEANINGS,'requiredCriteria':sorted(CRITERIA),
            'additionalIndependentActualReview':None,'request':request,'script_text':original}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit fixture model',
            gateway_url='http://127.0.0.1/v1/chat/completions'),respond_json=Mock())
        gateway.respond_json.side_effect=[patch,{'script_text':revised},review]
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            directory=Path(temporary);prior=directory/'runs/run-001/version-01/independent-review/runs/run-1'
            prior.mkdir(parents=True)
            (prior/'input.json').write_text(json.dumps({'prompt':'Explicit fixture input\n'+json.dumps(payload)}))
            saved=prior/'attempt-1-candidate.json';saved.write_text(json.dumps(raw));before=saved.read_bytes()
            result=review_and_revise_spoken_unit(request,original,gateway,directory,lambda value:value,{})
            self.assertEqual(result['script_text'],revised)
            self.assertEqual(saved.read_bytes(),before)
            self.assertEqual(gateway.respond_json.call_count,3)
            self.assertIn('actualPreviousValue',gateway.respond_json.call_args_list[0].args[0])

    def test_missing_purpose_metadata_is_derived_only_after_exact_actual_unit_identity_matches(self):
        contract={'unitId':'fixture-U01','purpose':'解释固定概念'}
        raw={'reviewedUnitId':'fixture-U01','reviewedUnitPurpose':'解释固定概念',
            'assessments':[{'criterion':'substantive_explanation','defects':[{'message':'explicit unresolved defect'}]}]}
        value=copy.deepcopy(raw);validate_unit_review_scope(value,contract)
        defect=value['assessments'][0]['defects'][0]
        self.assertEqual(defect['requiredPurposeQuote'],contract['purpose'])
        self.assertEqual(defect['message'],'explicit unresolved defect')
        self.assertIn('program_copied',defect['purposeQuoteResolution'])
        self.assertNotIn('requiredPurposeQuote',raw['assessments'][0]['defects'][0])
        value['reviewedUnitId']='another unit'
        with self.assertRaises(ValueError):validate_unit_review_scope(value,contract)

    def record(self):
        return {'reviewedUnitId':'fixture-U01','reviewer':{'kind':'independent_agent','name':'fixture reviewer'},
            'issues':[{'criterion':'spoken_language','quote':'这是一段没有教学内容的开场语。',
                'location':'fixture sentence','message':'explicit fixture filler','correction':'explain the actual concept'}]}

    def test_actual_independent_defect_is_preserved_separately_from_the_model_grade(self):
        result=active_spoken_observations(self.record(),{'currentPage':{'unitId':'fixture-U01'}},
            '前文。这是一段没有教学内容的开场语。后文。')
        self.assertEqual(len(result['issues']),1)
        self.assertEqual(result['issues'][0]['actualQuoteFragments'][0]['start'],3)
        self.assertEqual(result['humanAcceptance'],'not_performed')

    def test_an_old_quote_cannot_be_applied_to_a_revised_script_or_another_unit(self):
        self.assertIsNone(active_spoken_observations(self.record(),{'currentPage':{'unitId':'fixture-U01'}},'已经重新解释的内容。'))
        self.assertIsNone(active_spoken_observations(self.record(),{'currentPage':{'unitId':'fixture-U02'}},'这是一段没有教学内容的开场语。'))

    def test_rewording_does_not_hide_an_unresolved_historical_explanation_request(self):
        request={'currentPage':{'unitId':'fixture-U01','title':'固定内容','purpose':'解释固定概念并回答问题','concepts':[]},
            'withinLecturePosition':{'subsequentUnits':[]}}
        original='改换措辞后仍然没有具体解释。';revised='这是具体解释，并给出了问题的答案。'
        record=self.record();record['issues'][0]['correction']='Provide the concrete explanation and question answer.'
        passed={'reviewedUnitId':'fixture-U01','reviewedUnitPurpose':request['currentPage']['purpose'],
            'assessments':[{'criterion':criterion,'status':'passed','observation':'Explicit fixture observation','defects':[]}
                for criterion in sorted(CRITERIA)]}
        failed=copy.deepcopy(passed);row=next(r for r in failed['assessments']if r['criterion']=='substantive_explanation')
        row.update(status='failed',defects=[{'location':'current fixture passage','quote':original,
            'requiredPurposeQuote':request['currentPage']['purpose'],'message':'The requested answer is still absent.',
            'correction':'Actually explain and answer; a wording change is insufficient.'}])
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit fixture model',gateway_url='http://127.0.0.1/v1/chat/completions'),respond_json=Mock())
        calls=[]
        def respond(prompt,**options):
            calls.append(prompt)
            if prompt.startswith('Revise the ACTUAL'):return {'script_text':revised}
            payload=json.loads(prompt[prompt.index('\n{')+1:])
            self.assertIsNone(payload['additionalIndependentActualReview'])
            self.assertEqual(payload['historicalIndependentActualReview']['issues'],record['issues'])
            return failed if payload['script_text']==original else passed
        gateway.respond_json.side_effect=respond
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            directory=Path(temporary);(directory/'external-actual-spoken-review.json').write_text(json.dumps(record))
            result=review_and_revise_spoken_unit(request,original,gateway,directory,lambda value:value,{})
            self.assertEqual(result['script_text'],revised)
            self.assertEqual(len(calls),3)
            self.assertTrue((directory/'actual-script-repair-history.json').is_file())

    def test_actual_latest_revision_is_restored_only_as_a_draft_and_not_over_a_new_approval(self):
        from app.mooc_script_review import recorded_spoken_candidate
        request={'currentPage':{'unitId':'fixture-U10'},'actualFacts':['unchanged fixture source']}
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            directory=Path(temporary);review=directory/'independent-text-review';path=review/'runs/run-002/version-03/actual-spoken-input.json'
            path.parent.mkdir(parents=True);path.write_text(json.dumps({'request':request,'script_text':'Actual corrected fixture draft.'}))
            history=[{'version':2,'before':'Older incorrect fixture draft.','after':'Actual corrected fixture draft.',
                'issues':[{'message':'Correct the actual explanation'}]}]
            (review/'actual-script-repair-history.json').write_text(json.dumps(history))
            self.assertEqual(recorded_spoken_candidate(directory,request),({'script_text':'Actual corrected fixture draft.'},path))
            different=copy.deepcopy(request);different['actualFacts']=['Different source facts']
            self.assertEqual(recorded_spoken_candidate(directory,different),(None,None))
            (review/'accepted-preliminary-review.json').write_text(json.dumps({'input':{'request':request,
                'script_text':'Newer approved fixture draft.'},'review':{'issues':[]}}))
            self.assertEqual(recorded_spoken_candidate(directory,request,'Newer approved fixture draft.'),(None,None))

    def test_internal_validated_defects_are_carried_to_the_next_actual_review(self):
        from app.mooc_script_review import historical_spoken_review
        request={'currentPage':{'unitId':'fixture-U01','title':'固定内容','purpose':'解释固定概念','concepts':[]},
            'withinLecturePosition':{'subsequentUnits':[]}}
        original='原始说明缺少解释。';revised='修订后的说明提供了具体解释。'
        passed={'reviewedUnitId':'fixture-U01','reviewedUnitPurpose':request['currentPage']['purpose'],
            'assessments':[{'criterion':criterion,'status':'passed','observation':'Explicit fixture observation','defects':[]}
                for criterion in sorted(CRITERIA)]}
        failed=copy.deepcopy(passed);row=next(r for r in failed['assessments']if r['criterion']=='substantive_explanation')
        row.update(status='failed',defects=[{'location':'fixture passage','quote':original,'message':'Actual reasoning is absent.',
            'correction':'Provide concrete reasoning.','requiredPurposeQuote':request['currentPage']['purpose']}])
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit fixture model',gateway_url='http://127.0.0.1/v1/chat/completions'),
            respond_json=Mock(side_effect=[failed,{'script_text':revised},passed]))
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            directory=Path(temporary)
            result=review_and_revise_spoken_unit(request,original,gateway,directory,lambda value:value,{})
            self.assertEqual(result['script_text'],revised)
            prompt=gateway.respond_json.call_args_list[2].args[0];payload=json.loads(prompt[prompt.index('\n{')+1:])
            stored=payload['historicalIndependentActualReview']['validatedTextReviewHistory']
            self.assertEqual(stored[0]['issues'][0]['message'],'Actual reasoning is absent.')
            history=historical_spoken_review(directory/'external-actual-spoken-review.json','fixture-U01')
            self.assertEqual(len(history['validatedTextReviewHistory']),1)

    def test_an_agent_record_cannot_claim_human_acceptance(self):
        record=self.record();record['reviewer']['kind']='human'
        with self.assertRaises(ValueError):active_spoken_observations(record,{'currentPage':{'unitId':'fixture-U01'}},'实际文字。')

    def test_a_models_pass_cannot_skip_a_located_independent_defect_or_its_actual_revision(self):
        request={'currentPage':{'unitId':'fixture-U01','title':'检查固定内容','purpose':'解释固定概念',
            'concepts':[]},'withinLecturePosition':{'subsequentUnits':[]}}
        review={'reviewedUnitId':'fixture-U01','reviewedUnitPurpose':'解释固定概念',
            'assessments':[{'criterion':criterion,'status':'passed','observation':'explicit fixture observation',
                'defects':[]}for criterion in sorted(CRITERIA)]}
        original='前文。这是一段没有教学内容的开场语。后文。'
        revised='前文。这是解释实际概念的句子。后文。'
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit fixture model',
            gateway_url='http://127.0.0.1/v1/chat/completions'),respond_json=Mock())
        gateway.respond_json.side_effect=[review,{'script_text':revised},review]
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            directory=Path(temporary)
            (directory/'external-actual-spoken-review.json').write_text(json.dumps(self.record()))
            result=review_and_revise_spoken_unit(request,original,gateway,directory,
                lambda value:value,{})
            self.assertEqual(result['script_text'],revised)
            self.assertEqual(gateway.respond_json.call_count,3)
            history=json.loads((directory/'actual-script-repair-history.json').read_text())
            self.assertEqual(history[0]['before'],original)
            self.assertEqual(history[0]['after'],revised)
            first=json.loads((directory/'runs/run-001/version-01/review.json').read_text())
            self.assertEqual(len(first['issues']),1)
            self.assertTrue(all(row['status']=='passed'for row in first['assessments']))
            self.assertEqual(first['additionalIndependentReview']['reviewer']['name'],'fixture reviewer')
