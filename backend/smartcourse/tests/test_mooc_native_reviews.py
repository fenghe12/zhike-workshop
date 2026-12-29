"""Explicit inspection-history fixtures, never actual course acceptance."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from app.native_ppt_inspections import require_current_inspections
from app.gateway import _file_as_data_url


class NativeReviewHistoryChecks(unittest.TestCase):
    def test_scientific_case_verification_reads_and_quotes_actual_parent_claim(self):
        from app.mooc_review import adjudicate_source_findings,share_joint_review_input
        parent={'id':'prior-case','statement':'The given hypothetical house has area 100, rooms 3 and prediction 500.',
            'conditions':['These are course-example assumptions'],'derivedFrom':[]}
        claim={'id':'current-case','statement':'This question uses the given area 100 and rooms 3.',
            'conditions':['Values carry over from the preceding hypothetical example'],'derivedFrom':['prior-case']}
        page={'page_id':7,'claims':[claim],'sentences':[],'visualObjects':[],'actions':[]}
        shared=share_joint_review_input({'actualTeachingUnits':[{'page_id':6,'claims':[parent]},page]})
        finding={'page':7,'checkId':'Q06','location':'current-case.statement','currentQuote':claim['statement'],
            'message':'The textbook does not contain the specific values 100 and 3.','correction':'Explain the course assumptions'}
        row={'caseId':0,'verdict':'supported_current_content','explanation':'The actual prior course example supplies these values and the current condition declares the carry-over.',
            'currentRecordSelections':[{'recordId':'current-case','field':'statement'},{'recordId':'prior-case','field':'statement'}],
            'sourceReferenceSelections':[]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value={'decisions':[row]}))
        folder=self.root/'actual-parent-verification'
        result=adjudicate_source_findings({'issues':[finding],'uncertainties':[]},page,shared,'Complete actual lecture',gateway,folder)
        self.assertEqual(result['issues'],[]);self.assertEqual(result['verificationKinds'],['scientific_claim_support'])
        decision=result['resolvedScientificFindings'][0]['actualIndependentDecision']
        self.assertIn(parent['statement'],decision['currentQuotes'])
        actual=json.loads((folder/'actual-input.json').read_text())['sourceFindingsToVerify'][0]
        self.assertEqual(actual['actualDirectParentClaimIds'],['prior-case'])
        gateway.respond_json.return_value={'decisions':[{**row,'currentRecordSelections':[{'recordId':'current-case','field':'conditions'}]}]}
        with self.assertRaises(ValueError):adjudicate_source_findings({'issues':[finding],'uncertainties':[]},page,shared,
            'Complete actual lecture',gateway,self.root/'missing-parent-reference')

    def test_annotation_consistency_verification_keeps_real_arithmetic_checks(self):
        from app.mooc_review import adjudicate_source_findings,share_joint_review_input
        claim={'id':'difference','statement':'The two given prices differ by 10 units.',
            'mathStatements':[{'id':'m1','left':'550-540','right':'10','bindings':{},'assumptions':{}}]}
        page={'page_id':8,'claims':[claim],'sentences':[{'id':'s1','text':'The given difference is ten.',
            'claimIds':['difference'],'objectIds':['o2']}],
            'visualObjects':[{'id':'o2','description':'Actual planned difference label: 10 units.',
                'semanticValues':{'difference':{'value':10,'unit':'units'}}}],'actions':[]}
        row={'caseId':0,'verdict':'supported_current_content','explanation':'The structured difference, planned label and actual arithmetic agree.',
            'currentRecordSelections':[{'recordId':'o2','field':'description'},{'recordId':'difference','field':'statement'}],
            'sourceReferenceSelections':[]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value={'decisions':[row]}))
        finding={'page':8,'checkId':'Q09','location':'o2.semanticValues','currentQuote':page['visualObjects'][0]['description'],
            'message':'The data is correct but a structural defect is suggested.','correction':'Verify actual values'}
        folder=self.root/'actual-annotation-verification'
        result=adjudicate_source_findings({'issues':[finding],'uncertainties':[]},page,
            share_joint_review_input({'actualTeachingUnits':[page]}),'Complete actual lecture',gateway,folder)
        self.assertEqual(result['issues'],[]);self.assertEqual(result['verificationKinds'],['current_annotation_consistency'])
        case=json.loads((folder/'actual-input.json').read_text())['sourceFindingsToVerify'][0]
        self.assertTrue(case['independentMathematicalChecks'][0]['passed'])

    def test_model_support_cannot_clear_an_actual_failed_mathematical_equality(self):
        from app.mooc_review import adjudicate_source_findings,share_joint_review_input
        claim={'id':'wrong','statement':'This example incorrectly states two plus two equals five.',
            'conditions':['A declared example does not make wrong arithmetic correct'],
            'mathStatements':[{'id':'m1','left':'2+2','right':'5','bindings':{},'assumptions':{}}]}
        page={'page_id':1,'claims':[claim],'sentences':[],'visualObjects':[],'actions':[]}
        row={'caseId':0,'verdict':'supported_current_content','explanation':'Invalid fixture model approval',
            'currentRecordSelections':[{'recordId':'wrong','field':'statement'},{'recordId':'wrong','field':'conditions'}],
            'sourceReferenceSelections':[]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value={'decisions':[row]}))
        finding={'page':1,'checkId':'Q06','location':'wrong.statement','currentQuote':claim['statement'],
            'message':'The equality is mathematically wrong.','correction':'Correct the arithmetic'}
        folder=self.root/'wrong-math-approval'
        with self.assertRaises(ValueError):adjudicate_source_findings({'issues':[finding],'uncertainties':[]},page,
            share_joint_review_input({'actualTeachingUnits':[page]}),'Complete actual lecture',gateway,folder)
        self.assertFalse((folder/'decisions.json').exists())

    def test_independent_source_selections_resolve_to_complete_original_text(self):
        from app.mooc_review import adjudicate_source_findings,share_joint_review_input
        reference={'sourceId':'actual-source','spanId':'S011','quote':'Original classiﬁcation definition.\n  Exact spaces retained.'}
        statement='The course chooses decimal classes 0 to 9'
        page={'page_id':5,'claims':[{'id':'c5','statement':statement,'conditions':['Declared course convention'],
            'sourceRefs':[reference]}],'sentences':[],'visualObjects':[],'actions':[]}
        shared=share_joint_review_input({'actualTeachingUnits':[page]})
        alias=next(iter(shared['sourceReferenceRegistry']))
        response={'decisions':[{'caseId':0,'verdict':'supported_current_content','explanation':'The definition and declared course condition support the claim.',
            'currentRecordSelections':[{'recordId':'c5','field':'statement'},{'recordId':'c5','field':'conditions'}],
            'sourceReferenceSelections':[alias]}]}
        original=json.loads(json.dumps(response));gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value=response))
        finding={'page':5,'checkId':'Q03','location':'c5.sourceRefs','currentQuote':statement,'message':'Actual source concern','correction':'Verify source scope'}
        result=adjudicate_source_findings({'issues':[finding],'uncertainties':[]},page,shared,'Complete actual lecture',gateway,self.root/'selected-source-quotes')
        decision=result['resolvedSourceFindings'][0]['actualIndependentDecision']
        self.assertEqual(decision['currentQuotes'],[statement,'Declared course convention'])
        self.assertEqual(decision['sourceQuotes'],[reference]);self.assertEqual(response,original)
        self.assertEqual(decision['actualCurrentQuoteBindings'][0]['recordId'],'c5')

    def test_coverage_selections_quote_actual_linked_narration_and_object_description(self):
        from app.mooc_review import adjudicate_source_findings,share_joint_review_input
        speech='An actual explanatory answer distinguishes the category from the amount.'
        visual='The planned question and answer explicitly show category versus amount.'
        page={'page_id':9,'claims':[{'id':'c9','statement':'Different output targets'}],
            'sentences':[{'id':'s8','text':speech,'claimIds':['c9'],'objectIds':['o1']}],
            'visualObjects':[{'id':'o1','description':visual}],'actions':[]}
        response={'decisions':[{'caseId':0,'verdict':'supported_current_content','explanation':'The linked explanation and planned comparison cover the claim.',
            'currentRecordSelections':[{'recordId':'s8','field':'text'},{'recordId':'o1','field':'description'}],
            'sourceReferenceSelections':[]}]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value=response))
        finding={'page':9,'checkId':'Q06','location':'c9.statement','currentQuote':'Different output targets',
            'message':'The comparison is not present','correction':'Explain the comparison'}
        result=adjudicate_source_findings({'issues':[finding],'uncertainties':[]},page,share_joint_review_input({'actualTeachingUnits':[page]}),
            'Complete actual lecture',gateway,self.root/'selected-coverage-quotes')
        self.assertEqual(result['issues'],[])
        self.assertEqual(result['resolvedClaimCoverageFindings'][0]['actualIndependentDecision']['currentQuotes'],[speech,visual])

    def test_record_identifier_itself_cannot_be_selected_as_original_teaching_text(self):
        from app.mooc_review import adjudicate_source_findings,share_joint_review_input
        page={'page_id':9,'claims':[{'id':'c9','statement':'Different targets'}],
            'sentences':[{'id':'s8','text':'Actual explanation','claimIds':['c9'],'objectIds':['o1']}],
            'visualObjects':[{'id':'o1','description':'Actual planned comparison'}],'actions':[]}
        response={'decisions':[{'caseId':0,'verdict':'supported_current_content','explanation':'Invalid identifier-only fixture',
            'currentRecordSelections':[{'recordId':'o1','field':'id'}],'sourceReferenceSelections':[]}]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value=response))
        finding={'page':9,'checkId':'Q06','location':'c9.statement','currentQuote':'Different targets','message':'The comparison is not present','correction':'Explain it'}
        folder=self.root/'invalid-id-selection'
        with self.assertRaises(ValueError):adjudicate_source_findings({'issues':[finding],'uncertainties':[]},page,
            share_joint_review_input({'actualTeachingUnits':[page]}),'Complete actual lecture',gateway,folder)
        self.assertFalse((folder/'decisions.json').exists())

    def test_claim_omission_review_reads_linked_narration_and_visual_specification(self):
        from app.mooc_review import adjudicate_source_findings,share_joint_review_input,source_verification_is_current,finding_requires_independent_verification
        claim={'id':'c5','statement':'Room type and house price are different output targets','sourceRefs':[]}
        question='Does choosing a room category have the same target as predicting a price?'
        answer='No. One selects a category and the other predicts a monetary amount.'
        visual='Two questions compare digit classes with prices and room category with house price.'
        page={'page_id':9,'claims':[claim],'sentences':[
            {'id':'s7','text':question,'claimIds':['c5'],'objectIds':['o1']},
            {'id':'s8','text':answer,'claimIds':['c5'],'objectIds':['o1']}],
            'visualObjects':[{'id':'o1','description':visual}],'actions':[]}
        finding={'page':9,'checkId':'Q06','location':'c5.statement','currentQuote':claim['statement'],
            'message':'The room-type comparison is not present in the narration or visual objects.',
            'correction':'Provide the missing comparison'}
        self.assertTrue(finding_requires_independent_verification(finding,page))
        self.assertTrue(finding_requires_independent_verification({**finding,'message':'The assertion incorrectly calculates 2+2=5.'},page))
        response={'decisions':[{'caseId':0,'verdict':'supported_current_content',
            'explanation':'The actual question and explanatory answer cover the target distinction and the planned comparison is explicit.',
            'currentQuotes':[question,answer,visual],'sourceQuotes':[]}]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value=response))
        folder=self.root/'actual-coverage-verification'
        review={'issues':[finding],'uncertainties':[]}
        result=adjudicate_source_findings(review,page,share_joint_review_input({'actualTeachingUnits':[page]}),
            'Complete actual current lecture',gateway,folder)
        self.assertEqual(result['issues'],[]);self.assertTrue(source_verification_is_current(result))
        self.assertEqual(result['verificationKinds'],['current_claim_coverage'])
        self.assertEqual(len(result['resolvedClaimCoverageFindings']),1)
        actual=json.loads((folder/'actual-input.json').read_text())['sourceFindingsToVerify'][0]
        self.assertEqual(actual['actualLinkedSentenceIds'],['s7','s8']);self.assertEqual(actual['actualLinkedObjectIds'],['o1'])
        self.assertEqual(review['issues'],[finding])

    def test_claim_metadata_alone_cannot_approve_a_reported_teaching_omission(self):
        from app.mooc_review import adjudicate_source_findings,share_joint_review_input
        statement='Room type and price have different targets'
        page={'page_id':9,'claims':[{'id':'c5','statement':statement,'sourceRefs':[]}],
            'sentences':[{'id':'s7','text':'Actual linked teaching explanation','claimIds':['c5'],'objectIds':['o1']}],
            'visualObjects':[{'id':'o1','description':'Actual planned comparison'}],'actions':[]}
        finding={'page':9,'checkId':'Q06','location':'c5.statement','currentQuote':statement,
            'message':'The comparison is not present','correction':'Explain it'}
        response={'decisions':[{'caseId':0,'verdict':'supported_current_content','explanation':'Unverifiable fixture assertion',
            'currentQuotes':[statement],'sourceQuotes':[]}]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value=response))
        folder=self.root/'missing-narration-proof'
        with self.assertRaises(ValueError):adjudicate_source_findings({'issues':[finding],'uncertainties':[]},page,
            share_joint_review_input({'actualTeachingUnits':[page]}),'Complete current lecture',gateway,folder)
        self.assertFalse((folder/'decisions.json').exists())

    def test_source_draft_recovery_needs_same_global_input_and_original_model_response(self):
        from app.mooc_review import recover_actual_source_decision
        root=self.root/'decision-recovery'
        old=root/'run-001/independent-review/unit-reviews/page-005/independent-source-verification';old.mkdir(parents=True)
        new=root/'run-002/independent-review/unit-reviews/page-005/independent-source-verification';new.mkdir(parents=True)
        shared={'completeReviewInput':{'actualTeachingUnits':['complete current lecture']},'sourceReferenceRegistry':{}}
        request={'actualCurrentPage':{'page_id':5,'text':'Complete actual current content'},
            'sourceFindingsToVerify':[{'actualReportedFinding':{'message':'Actual source report',
                'reviewReferenceResolution':{'registryFile':'older-path','mappings':{}}}}]}
        (old/'actual-input.json').write_text(json.dumps(request))
        (old.parents[3]/'shared-current-lecture-input.json').write_text(json.dumps(shared))
        value={'decisions':[{'caseId':0,'verdict':'supported_current_content','currentQuotes':['Invalid label: actual words']} ]}
        run=old/'model-requests/runs/run-1';run.mkdir(parents=True)
        source=run/'attempt-1-candidate.json';source.write_text(json.dumps(value))
        response=run/'attempt-1/attempt-1.json';response.parent.mkdir()
        response.write_text(json.dumps({'model':'fixture-model','rawText':json.dumps(value)}))
        newer=json.loads(json.dumps(request));newer['sourceFindingsToVerify'][0]['actualReportedFinding']['reviewReferenceResolution'].update(registryFile='newer-path',resolutionVersion=2)
        recovered,path=recover_actual_source_decision(new,newer,shared,'fixture-model')
        self.assertEqual(recovered,value);self.assertEqual(path,source)
        source.write_text(json.dumps({'decisions':[]}))
        self.assertEqual(recover_actual_source_decision(new,newer,shared,'fixture-model'),(None,None))
        source.write_text(json.dumps(value));changed={**shared,'completeReviewInput':{'actualTeachingUnits':['CHANGED current lecture']}}
        self.assertEqual(recover_actual_source_decision(new,newer,changed,'fixture-model'),(None,None))

    def test_preformatted_source_review_keeps_the_same_shared_context_prefix(self):
        from app.agent_request import checked_json,SHARED_COMPACT_JSON_HEADER
        prefix=SHARED_COMPACT_JSON_HEADER+'Complete ORIGINAL lecture context.\n'
        prompt=prefix+'Actual changing source verification request.'
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='Qwen3.6-fixture',
            gateway_url='http://127.0.0.1:17813/v1/chat/completions'),respond_json=Mock(return_value={'actual':'fixture'}))
        result=checked_json(gateway,prompt,lambda value:value,self.root/'shared-prefix-source-review',
            context_prefix_characters=len(prefix))
        self.assertEqual(result,{'actual':'fixture'})
        self.assertEqual(gateway.respond_json.call_args.args[0],prompt)
        self.assertEqual(gateway.respond_json.call_args.kwargs['context_prefix_characters'],len(prefix))
        self.assertEqual(gateway.respond_json.call_args.args[0].count(SHARED_COMPACT_JSON_HEADER),1)

    def test_short_sentence_references_are_not_misreported_as_source_citations(self):
        from app.mooc_review import resolve_review_source_aliases
        reference={'sourceId':'unrelated-source','spanId':'S017','quote':'Unrelated source paragraph'}
        shared={'sourceReferenceRegistry':{'S12':reference},'originalTextRegistry':{}}
        review={'issues':[{'message':'Combined with S12, the transition is abrupt','correction':'Improve the actual sentence transition',
            'reviewReferenceResolution':{'method':'older_transport','mappings':{'S12':reference}}}],'uncertainties':[]}
        page={'sentences':[{'id':'L01-P01-S12','text':'Actual current transition sentence'}]}
        result=resolve_review_source_aliases(review,shared,actual_page=page)
        resolution=result['issues'][0]['reviewReferenceResolution']
        self.assertEqual(resolution['mappings'],{})
        self.assertEqual(resolution['ambiguousAliases']['S12']['currentSentenceIds'],['L01-P01-S12'])
        self.assertEqual(resolution['resolutionVersion'],2)
        self.assertEqual(review['issues'][0]['reviewReferenceResolution']['mappings'],{'S12':reference})

    def test_source_findings_are_resolved_only_after_actual_independent_supported_decisions(self):
        from app.mooc_review import adjudicate_source_findings,source_verification_is_current,joint_source_verifications_are_current
        reference={'sourceId':'actual-source','spanId':'S011','quote':'Classification assigns a discrete category to an example.'}
        shared={'sourceReferenceRegistry':{'S17':reference},'originalTextRegistry':{}}
        page={'page_id':5,'claims':[{'id':'c5','statement':'This course chooses decimal classes 0 to 9',
            'conditions':['The example range is a course convention'],'sourceRefs':[reference]}],
            'sentences':[],'visualObjects':[],'actions':[]}
        finding={'page':5,'checkId':'Q03','location':'c5.sourceRefs','currentQuote':page['claims'][0]['statement'],
            'message':'Reported source scope concern','correction':'Verify the actual definition and course condition'}
        review={'issues':[finding],'uncertainties':[]}
        row={'caseId':0,'verdict':'supported_current_content','explanation':'The course condition supplies the example range.',
            'currentQuotes':[page['claims'][0]['statement']],'sourceQuotes':[reference]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value={'decisions':[row]}))
        folder=self.root/'source-verification'
        result=adjudicate_source_findings(review,page,shared,'Complete actual current lecture',gateway,folder)
        self.assertEqual(gateway.respond_json.call_count,1);self.assertEqual(result['issues'],[])
        self.assertEqual(review['issues'],[finding]);self.assertEqual(len(result['resolvedSourceFindings']),1)
        self.assertTrue(source_verification_is_current(result))
        unit=self.root/'unit-review.json';unit.write_text(json.dumps(result))
        self.assertTrue(joint_source_verifications_are_current({'unitReviewFiles':[str(unit)]}))
        (folder/'decisions.json').write_text('{"changed":"after review"}')
        self.assertFalse(source_verification_is_current(result))
        self.assertFalse(joint_source_verifications_are_current({'unitReviewFiles':[str(unit)]}))
        row={**row,'verdict':'actual_defect','explanation':'The actual reported defect remains unresolved.'}
        gateway.respond_json.return_value={'decisions':[row]}
        unresolved=adjudicate_source_findings(review,page,shared,'Complete actual current lecture',gateway,self.root/'unresolved-source')
        self.assertEqual(unresolved['issues'],[finding]);self.assertEqual(unresolved['resolvedSourceFindings'],[])

    def test_source_verification_cannot_accept_invented_source_quotations(self):
        from app.mooc_review import adjudicate_source_findings
        reference={'sourceId':'actual-source','spanId':'S011','quote':'The complete ACTUAL source text.'}
        page={'page_id':1,'claims':[{'id':'c1','statement':'Actual current assertion','sourceRefs':[reference]}],
            'sentences':[],'visualObjects':[],'actions':[]}
        review={'issues':[{'page':1,'checkId':'Q03','location':'c1.sourceRefs','currentQuote':'Actual current assertion',
            'message':'Actual source concern','correction':'Review the source'}],'uncertainties':[]}
        response={'decisions':[{'caseId':0,'verdict':'supported_current_content','explanation':'Unsupported fixture response',
            'currentQuotes':['Actual current assertion'],'sourceQuotes':[{**reference,'quote':'INVENTED source quotation'}]}]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value=response))
        folder=self.root/'invalid-source-verification'
        with self.assertRaises(ValueError):adjudicate_source_findings(review,page,
            {'sourceReferenceRegistry':{'S1':reference},'originalTextRegistry':{}},'Actual current context',gateway,folder)
        self.assertFalse((folder/'decisions.json').exists())

    def test_review_source_aliases_preserve_the_original_material_id_and_full_quote(self):
        from app.mooc_review import resolve_review_source_aliases
        reference={'sourceId':'actual-source','spanId':'S011','quote':'Complete original classification definition.'}
        shared={'sourceReferenceRegistry':{'S17':reference},'originalTextRegistry':{}}
        review={'issues':[{'message':'See S17','correction':'Use S17 for this clause'}],'uncertainties':[]}
        original=json.loads(json.dumps(review));result=resolve_review_source_aliases(review,shared)
        self.assertEqual(result['issues'][0]['reviewReferenceResolution']['mappings']['S17'],reference)
        self.assertEqual(review,original);self.assertEqual(result['issues'][0]['message'],original['issues'][0]['message'])

    def test_unknown_aliases_and_original_zero_padded_span_ids_are_not_guessed(self):
        from app.mooc_review import resolve_review_source_aliases
        shared={'sourceReferenceRegistry':{'S17':{'sourceId':'source','spanId':'S011','quote':'Original'}},'originalTextRegistry':{}}
        review={'issues':[{'message':'Original material S017 and unknown S99','correction':'Read their actual source.'}],'uncertainties':[]}
        self.assertEqual(resolve_review_source_aliases(review,shared),review)

    def test_cached_criticism_uses_its_own_original_source_registry(self):
        from app.mooc_review import review_current_joint_units,share_joint_review_input
        page={'page_id':1,'claims':[{'id':'c1','statement':'Actual current assertion'}],
            'sentences':[{'id':'s1','text':'Actual current narration'}],
            'visualObjects':[{'id':'o1','description':'Nonnumeric','semanticValues':{}}]}
        payload={'actualTeachingUnits':[page]};shared=share_joint_review_input(payload)
        shared['sourceReferenceRegistry']['S17']={'sourceId':'new-registry-source','spanId':'S002','quote':'New registry quotation'}
        old=self.root/'alias-history/run-001/independent-review/unit-reviews/page-001';old.mkdir(parents=True)
        (old/'actual-global-and-target-input.json').write_text(json.dumps({'completeActualGlobalInput':payload,'currentTargetPage':1}))
        review={'reviewedPages':[1],'reviewedClaimIds':['c1'],'reviewedSentenceIds':['s1'],
            'objectAssessments':[{'objectId':'o1','containsInstructionalNumericData':False,'observation':'Nonnumeric'}],
            'issues':[{'page':1,'checkId':'Q06','location':'c1.statement','currentQuote':'Actual current assertion',
                'message':'Compare S17','correction':'Explain the source condition'}],'uncertainties':[],
            'reviewModel':'fixture-model','independentModelReviewPerformed':True}
        (old/'review.json').write_text(json.dumps(review))
        reference={'sourceId':'original-registry-source','spanId':'S011','quote':'Complete ORIGINAL quotation'}
        (old.parents[2]/'shared-original-review-input.json').write_text(json.dumps({'sourceReferenceRegistry':{'S17':reference},'originalTextRegistry':{}}))
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock())
        with patch('app.mooc_review.adjudicate_source_findings',side_effect=lambda review,*args:review):
            result=review_current_joint_units({'pages':[page]},payload,shared,'Complete current lecture context',gateway,
                self.root/'alias-history/run-002/independent-review')
        self.assertEqual(gateway.respond_json.call_count,0)
        self.assertEqual(result['issues'][0]['reviewReferenceResolution']['mappings']['S17'],reference)

    def test_existing_source_findings_receive_fresh_clause_and_assumption_review(self):
        from app.mooc_review import review_current_joint_units,share_joint_review_input,SOURCE_SCOPE_POLICY
        page={'page_id':5,'claims':[{'id':'c5','statement':'This course chooses decimal classes 0 to 9',
            'conditions':['This is the declared course example, not a textbook quotation']}],
            'sentences':[{'id':'s5','text':'Actual complete current narration'}],
            'visualObjects':[{'id':'o5','description':'Declared class codes','semanticValues':{'classes':[0,1,2,3,4,5,6,7,8,9]}}]}
        payload={'actualTeachingUnits':[page]};shared=share_joint_review_input(payload)
        old=self.root/'source-history/run-001/independent-review/unit-reviews/page-005';old.mkdir(parents=True)
        identity={'completeActualGlobalInput':payload,'currentTargetPage':5}
        (old/'actual-global-and-target-input.json').write_text(json.dumps(identity))
        review={'reviewedPages':[5],'reviewedClaimIds':['c5'],'reviewedSentenceIds':['s5'],
            'objectAssessments':[{'objectId':'o5','containsInstructionalNumericData':True,'observation':'The ten declared class codes'}],
            'issues':[{'page':5,'checkId':'Q03','location':'c5.statement','currentQuote':page['claims'][0]['statement'],
                'message':'Old finding about whether textbook proves the course convention','correction':'Review source scope'}],
            'uncertainties':[],'reviewModel':'fixture-model','independentModelReviewPerformed':True}
        old_review=old/'review.json';old_review.write_text(json.dumps(review));before=old_review.read_bytes()
        fresh={**review,'issues':[]};gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value=fresh))
        current=self.root/'source-history/run-002/independent-review'
        result=review_current_joint_units({'pages':[page]},payload,shared,'Complete current lecture context',gateway,current)
        self.assertEqual(gateway.respond_json.call_count,1);self.assertEqual(result['issues'],[])
        self.assertEqual(old_review.read_bytes(),before)
        saved=json.loads((current/'unit-reviews/page-005/review.json').read_text())
        self.assertEqual(saved['sourceScopePolicy'],SOURCE_SCOPE_POLICY)

    def test_old_numeric_omission_cannot_be_reported_when_current_value_is_structured(self):
        from app.mooc_review import validate_joint_annotation_review
        page={'page_id':3,'claims':[{'id':'c3','statement':'The label is seven'}],
            'sentences':[{'id':'s3','text':'The label is seven'}],
            'visualObjects':[{'id':'o3','description':'Digit 7 label',
                'semanticValues':{'7':{'value':7,'description':'True Label y (Digit Class)'}}}]}
        review={'reviewedPages':[3],'reviewedClaimIds':['c3'],'reviewedSentenceIds':['s3'],
            'objectAssessments':[{'objectId':'o3','containsInstructionalNumericData':True,'observation':'Category seven'}],
            'issues':[{'page':3,'checkId':'Q09','location':'o3.semanticValues','currentQuote':'Digit 7 label',
                'message':'实际教学数值只存在于描述文字，缺少可关联修改的结构化数值。',
                'correction':'Fill the numeric value'}],'uncertainties':[]}
        with self.assertRaisesRegex(ValueError,'已有结构化数值'):validate_joint_annotation_review(review,{'pages':[page]})
        review['issues']=[]
        self.assertEqual(validate_joint_annotation_review(review,{'pages':[page]})['issues'],[])
        page['visualObjects'][0]['semanticValues']={}
        self.assertEqual(len(validate_joint_annotation_review(review,{'pages':[page]})['issues']),1)

    def test_all_historical_observations_and_joint_findings_keep_exact_values_and_owner(self):
        from app.mooc_review import assign_historical_review_units
        pages=[{'unitId':'u1','page_id':1},{'unitId':'u2','page_id':2}]
        observation={'unitId':'u1','historicalIndependentReview':{'oldText':'Full old wording and values 500/550'}}
        second={'unitId':'u2','historicalIndependentReview':{'oldText':'Entire second old review'}}
        payload={'historicalIndependentObservations':[observation,second,observation],
            'actualPriorJointFindings':[{'review':'original-review.json','issues':[
                {'page':2,'message':'Full second-page finding'},
                {'page':1,'message':'Complete first-page finding'}]}]}
        result=assign_historical_review_units({'pages':pages},payload,self.root/'history-assignment')
        self.assertEqual(result[1]['historicalIndependentObservations'],[observation,observation])
        self.assertEqual(result[2]['historicalIndependentObservations'],[second])
        self.assertEqual(result[1]['actualPriorJointFindings'][0]['issues'],[payload['actualPriorJointFindings'][0]['issues'][1]])
        self.assertEqual(result[2]['actualPriorJointFindings'][0]['issues'],[payload['actualPriorJointFindings'][0]['issues'][0]])
        manifest=json.loads((self.root/'history-assignment/complete-historical-review-assignment.json').read_text())
        self.assertEqual(len(manifest['assignments']),5)

    def test_unknown_historical_owner_stops_review_instead_of_omitting_a_finding(self):
        from app.mooc_review import assign_historical_review_units
        payload={'historicalIndependentObservations':[{'unitId':'missing','historicalIndependentReview':{'text':'Must retain'}}]}
        with self.assertRaisesRegex(ValueError,'不能遗漏'):
            assign_historical_review_units({'pages':[{'unitId':'u1','page_id':1}]},payload,self.root/'unknown-history')

    def test_no_change_observations_cannot_be_counted_as_defects(self):
        from app.mooc_review import validate_joint_annotation_review
        page={'page_id':1,'claims':[{'id':'c1','statement':'Actual correct claim'}],
            'sentences':[{'id':'s1','text':'Actual correct narration'}],
            'visualObjects':[{'id':'o1','description':'Nonnumeric object','semanticValues':{}}]}
        value={'reviewedPages':[1],'reviewedClaimIds':['c1'],'reviewedSentenceIds':['s1'],
            'objectAssessments':[{'objectId':'o1','containsInstructionalNumericData':False,'observation':'Nonnumeric'}],
            'issues':[{'page':1,'checkId':'Q06','location':'s1.text','currentQuote':'Actual correct narration',
                'message':'This narration is correct.','correction':'None required.'}],'uncertainties':[]}
        for correction in ('No correction needed.','None required. The actual values are correct.'):
            value['issues'][0]['correction']=correction
            with self.subTest(correction=correction):
                with self.assertRaisesRegex(ValueError,'无需修改'):validate_joint_annotation_review(value,{'pages':[page]})
        self.assertEqual(len(value['issues']),1)

    def test_delivery_source_projection_keeps_own_teaching_numbers_and_external_locations(self):
        from app.mooc_delivery import delivery_source_metadata
        source={'id':'external-unit','sourceId':'external-document','url':'https://example.org/book',
            'text':'External complete textbook paragraph','page':12,'paragraph':3}
        own={'id':'owned-unit','text':'Complete user-owned course words','status':'indexed_owned_course_content'}
        value={'sourceMaterials':[source,own],'pages':[{'script_text':'完整自有讲稿540与550万元。',
            'semanticValues':{'prediction':540,'reference':550},'claims':[{'sourceRefs':[{
                'sourceId':'external-unit','spanId':'S003','quote':'External complete textbook paragraph',
                'quoteStart':10,'quoteEnd':50}]}]}]}
        result=delivery_source_metadata(value,{'external-unit':'https://example.org/book'},
            {'external-document':'https://example.org/book'})
        self.assertNotIn('text',result['sourceMaterials'][0])
        self.assertEqual(result['sourceMaterials'][0]['page'],12)
        self.assertEqual(result['sourceMaterials'][1],own)
        self.assertEqual(result['pages'][0]['script_text'],value['pages'][0]['script_text'])
        self.assertEqual(result['pages'][0]['semanticValues'],{'prediction':540,'reference':550})
        ref=result['pages'][0]['claims'][0]['sourceRefs'][0]
        self.assertNotIn('quote',ref);self.assertEqual(ref['spanId'],'S003');self.assertEqual(ref['quoteStart'],10)

    def test_delivery_copy_preserves_original_audit_and_all_runtime_file_bytes(self):
        from app.mooc_delivery import delivery_audit_copies
        source=self.root/'s1/mooc/joint-plan.json';source.parent.mkdir(parents=True)
        joint={'sourceMaterials':[{'id':'external-unit','sourceId':'external-document','url':'https://example.org/book',
            'text':'External textbook body'}],'pages':[{'script_text':'完整课程自己的讲稿。'}]}
        source.write_text(json.dumps(joint));runtime=self.root/'s5/zh-CN/manim/scene.json';runtime.parent.mkdir(parents=True)
        runtime.write_text(json.dumps({'runtimeRequiredData':{'value':550},'sourceRefs':[{'sourceId':'external-unit','quote':'Runtime original input'}]}))
        before={str(path):(path.read_bytes(),path.stat().st_mtime_ns)for path in (source,runtime)}
        result=dict(delivery_audit_copies([('sources/s1/mooc/joint-plan.json',source),
            ('sources/s5/zh-CN/manim/scene.json',runtime)],self.root,'zh-CN',joint))
        self.assertEqual(result['sources/s5/zh-CN/manim/scene.json'],runtime)
        copy_file=result['sources/s1/mooc/joint-plan.json'];self.assertNotEqual(copy_file,source)
        copied=json.loads(copy_file.read_text());self.assertEqual(copied['pages'],joint['pages'])
        self.assertNotIn('text',copied['sourceMaterials'][0])
        for path in (source,runtime):self.assertEqual((path.read_bytes(),path.stat().st_mtime_ns),before[str(path)])
        manifest=json.loads(result['source-metadata-projections.json'].read_text())
        self.assertFalse(manifest['courseRuntimeArtifactsChanged']);self.assertEqual(len(manifest['projections']),1)

    def test_current_unit_reviews_retain_global_context_and_aggregate_actual_page_coverage(self):
        from app.mooc_review import review_current_joint_units,share_joint_review_input
        pages=[{'page_id':i,'claims':[{'id':f'c{i}','statement':f'Current claim {i}'}],
            'sentences':[{'id':f's{i}','text':f'Current narration {i}'}],
            'visualObjects':[{'id':f'o{i}','description':'Fixture object','semanticValues':{}}]}for i in (1,2)]
        joint={'pages':pages};payload={'actualTeachingUnits':pages};shared=share_joint_review_input(payload)
        common='Complete global context.\n'+json.dumps(shared)
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock())
        def reply(prompt,**options):
            self.assertIn('Current narration 1',prompt);self.assertIn('Current narration 2',prompt)
            target=json.JSONDecoder().raw_decode(prompt[prompt.rfind('\n{')+1:])[0]['currentTargetUnit'];number=target['page_id']
            return {'reviewedPages':[number],'reviewedClaimIds':[f'c{number}'],'reviewedSentenceIds':[f's{number}'],
                'objectAssessments':[{'objectId':f'o{number}','containsInstructionalNumericData':False,'observation':'Nonnumeric fixture'}],
                'issues':[],'uncertainties':[]}
        gateway.respond_json.side_effect=reply
        result=review_current_joint_units(joint,payload,shared,common,gateway,self.root/'unit-reviews-fixture')
        self.assertEqual(result['reviewedPages'],[1,2]);self.assertEqual(result['reviewedSentenceIds'],['s1','s2'])
        self.assertTrue(result['completeGlobalContextProvidedForEveryUnit']);self.assertEqual(gateway.respond_json.call_count,2)
        review_current_joint_units(joint,payload,shared,common,gateway,self.root/'unit-reviews-fixture')
        self.assertEqual(gateway.respond_json.call_count,2)

    def test_old_quote_is_rejected_and_invalid_response_is_not_repeated_as_current_input(self):
        from app.mooc_review import review_current_joint_units,share_joint_review_input
        import copy
        page={'page_id':1,'claims':[{'id':'c1','statement':'CURRENT exact assertion'}],
            'sentences':[{'id':'s1','text':'CURRENT exact narration'}],
            'visualObjects':[{'id':'o1','description':'Fixture object','semanticValues':{}}]}
        payload={'actualTeachingUnits':[page]};shared=share_joint_review_input(payload)
        passed={'reviewedPages':[1],'reviewedClaimIds':['c1'],'reviewedSentenceIds':['s1'],
            'objectAssessments':[{'objectId':'o1','containsInstructionalNumericData':False,'observation':'Nonnumeric'}],
            'issues':[],'uncertainties':[]}
        wrong=copy.deepcopy(passed);wrong['issues']=[{'page':1,'checkId':'Q06','location':'c1.statement',
            'currentQuote':'OBSOLETE invented quote','message':'Wrong old observation','correction':'Wrong correction'}]
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(side_effect=[wrong,passed]))
        result=review_current_joint_units({'pages':[page]},payload,shared,'Complete current input.\n'+json.dumps(shared),gateway,self.root/'old-quote-fixture')
        self.assertEqual(gateway.respond_json.call_count,2);self.assertEqual(result['issues'],[])
        self.assertNotIn('OBSOLETE invented quote',gateway.respond_json.call_args.args[0])
        self.assertIn('First actual validation defect',gateway.respond_json.call_args.args[0])
        self.assertIn('literal contiguous substring',gateway.respond_json.call_args.args[0])

    def test_actual_review_restored_from_another_run_has_its_own_existing_output(self):
        from app.mooc_review import review_current_joint_units,share_joint_review_input
        page={'page_id':1,'claims':[{'id':'c1','statement':'Actual current claim'}],
            'sentences':[{'id':'s1','text':'Actual current narration'}],
            'visualObjects':[{'id':'o1','description':'Actual current fixture','semanticValues':{}}]}
        payload={'actualTeachingUnits':[page]};shared=share_joint_review_input(payload)
        review={'reviewedPages':[1],'reviewedClaimIds':['c1'],'reviewedSentenceIds':['s1'],
            'objectAssessments':[{'objectId':'o1','containsInstructionalNumericData':False,'observation':'Nonnumeric fixture'}],
            'issues':[],'uncertainties':[]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='fixture-model'),respond_json=Mock(return_value=review))
        first=self.root/'review-history/run-001/independent-review'
        second=self.root/'review-history/run-002/independent-review'
        review_current_joint_units({'pages':[page]},payload,shared,'Complete original context',gateway,first)
        result=review_current_joint_units({'pages':[page]},payload,shared,'Complete original context',gateway,second)
        self.assertEqual(gateway.respond_json.call_count,1)
        self.assertTrue(all(Path(name).is_file()for name in result['unitReviewFiles']))
        restored=json.loads((second/'unit-reviews/page-001/restored-actual-unit-review.json').read_text())
        self.assertEqual(Path(restored['source']),first/'unit-reviews/page-001/review.json')

    def test_shared_review_input_keeps_complete_records_and_reconstructs_every_original_field(self):
        from app.mooc_review import share_joint_review_input,restore_joint_review_input
        ref={'sourceId':'actual-fixture-source','spanId':'S001','quote':'Original source words.\n  Preserve spaces.',
            'quoteStart':5,'quoteEnd':57,'matchMethod':'actual-fixture'}
        issue={'checkId':'Q06','location':'fixture-claim','message':'Actual fixture defect',
            'correction':'Complete actual correction, not an approval.'}
        payload={'actualTeachingUnits':[{'script_text':'完整原讲稿与数值一百。','sourceRefs':[ref,ref]}],
            'history':[{'sourceRefs':[ref],'issues':[issue,issue]}]}
        result=share_joint_review_input(payload)
        self.assertEqual(restore_joint_review_input(result),payload)
        self.assertEqual(len(result['sourceReferenceRegistry']),1)
        self.assertEqual(result['recordOccurrences']['sourceReferences'],3)
        self.assertEqual(len(result['reviewFindingRegistry']),1)
        self.assertEqual(next(iter(result['sourceReferenceRegistry'].values()))['quote'],ref['quote'])
        self.assertEqual(payload['actualTeachingUnits'][0]['sourceRefs'][0],ref)

    def test_shared_review_input_does_not_merge_different_source_positions(self):
        from app.mooc_review import share_joint_review_input,restore_joint_review_input
        first={'sourceId':'fixture','spanId':'S001','quote':'Actual original words','quoteStart':1}
        second={**first,'quoteStart':2}
        value={'sourceRefs':[first,second]};shared=share_joint_review_input(value)
        self.assertEqual(len(shared['sourceReferenceRegistry']),2)
        self.assertEqual(restore_joint_review_input(shared),value)

    def test_repeated_long_text_preserves_every_space_line_and_teaching_character(self):
        from app.mooc_review import share_joint_review_input,restore_joint_review_input
        text=('完整教学内容  保持两个空格、符号ŷ和数值一百二十。\n'*12)
        value={'actualTeachingUnits':[{'script_text':text}],'history':[{'quote':text},{'quote':text}]}
        shared=share_joint_review_input(value)
        self.assertEqual(list(shared['originalTextRegistry'].values()),[text])
        self.assertEqual(restore_joint_review_input(shared),value)

    def test_repeated_long_text_in_different_records_remains_exact_after_resolution(self):
        from app.mooc_review import share_joint_review_input,restore_joint_review_input
        text=('实际完整原文  Preserve original spaces.\n'*6)
        value={'script_text':text,'history':[{'quote':text,'correction':'Different actual context'}],
            'sourceRefs':[{'sourceId':'fixture','spanId':'S001','quote':text}]}
        shared=share_joint_review_input(value)
        self.assertEqual(restore_joint_review_input(shared),value)
        self.assertEqual(len(shared['originalTextRegistry']),1)
        self.assertEqual(next(iter(shared['originalTextRegistry'].values())),text)

    def test_original_input_cannot_be_mistaken_for_a_shared_reference_token(self):
        from app.mooc_review import share_joint_review_input
        with self.assertRaisesRegex(ValueError,'保留字段'):
            share_joint_review_input({'actualTeachingUnits':[{'$source':'S1'}]})

    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.root=Path(self.temporary.name)
        self.source=self.root/'page-01.html';self.source.write_text('actual fixture page')

    def tearDown(self):self.temporary.cleanup()

    def review(self,number,issues):
        folder=self.root/'reviews/page-001/runs'/f'run-{number:04d}';folder.mkdir(parents=True)
        snapshot=folder/'input.html';snapshot.write_bytes(self.source.read_bytes())
        (folder/'review.json').write_text(json.dumps({'pageId':1,'issues':issues,'inspectionStatus':'reviewed',
            'inspectedInputSnapshots':[{'original':str(self.source),'snapshot':str(snapshot)}]}))

    def test_repaired_page_uses_latest_review_and_retains_the_failure(self):
        self.review(1,['explicit fixture defect']);self.review(2,[])
        self.assertEqual(len(require_current_inspections(self.root/'reviews',1)),1)
        self.assertEqual(len(list((self.root/'reviews').rglob('review.json'))),2)

    def test_new_failure_cannot_reuse_an_old_pass(self):
        self.review(1,[]);self.review(2,['new explicit fixture defect'])
        with self.assertRaises(ValueError):require_current_inspections(self.root/'reviews',1)

    def test_changed_material_cannot_reuse_the_review(self):
        self.review(1,[]);self.source.write_text('changed actual input')
        with self.assertRaises(ValueError):require_current_inspections(self.root/'reviews',1)

    def test_string_and_path_image_inputs_read_the_same_real_file(self):
        image=self.root/'actual.png';image.write_bytes(b'explicit image transport fixture')
        self.assertEqual(_file_as_data_url(image),_file_as_data_url(str(image)))

    def test_missing_actual_numeric_parameters_block_pre_render_approval(self):
        from app.mooc_review import validate_joint_annotation_review
        joint={'pages':[{'page_id':1,'claims':[{'id':'fixture-claim'}],
            'sentences':[{'id':'fixture-sentence'}],'visualObjects':[{'id':'fixture-object',
            'description':'Explicit fixture area 100 and price 500','semanticValues':{}}]}]}
        review={'reviewedPages':[1],'reviewedClaimIds':['fixture-claim'],'reviewedSentenceIds':['fixture-sentence'],
            'objectAssessments':[{'objectId':'fixture-object','containsInstructionalNumericData':True,
                'observation':'Fixture instructional area 100 and price 500, not layout coordinates'}],'issues':[],'uncertainties':[]}
        result=validate_joint_annotation_review(review,joint)
        self.assertEqual(result['issues'][0]['location'],'fixture-object.semanticValues')
        self.assertEqual(review['issues'],[])
        joint['pages'][0]['visualObjects'][0]['semanticValues']={'areaSquareMeters':100,'priceWan':500}
        self.assertEqual(validate_joint_annotation_review(review,joint)['issues'],[])
        review['reviewedClaimIds']=[]
        with self.assertRaises(ValueError):validate_joint_annotation_review(review,joint)

    def test_changed_historical_findings_reopen_joint_review_with_current_values_preserved(self):
        from app.mooc_review import review_joint_plan_before_media
        joint={'teachingRequirements':{'scope':'explicit fixture'},'courseAgreements':{},'previousContent':[],
            'courseContext':{},'pages':[{'unitId':'fixture-U01','page_id':1,'claims':[{'id':'fixture-claim','statement':'Current value 510'}],
                'sentences':[{'id':'fixture-sentence','text':'The current approved example uses 510.'}],
                'visualObjects':[{'id':'fixture-object','semanticValues':{'price':510}}]}]}
        response={'reviewedPages':[1],'reviewedClaimIds':['fixture-claim'],'reviewedSentenceIds':['fixture-sentence'],
            'objectAssessments':[{'objectId':'fixture-object','containsInstructionalNumericData':True,
                'observation':'Current actual example value 510'}],'issues':[],'uncertainties':[]}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit-fixture-model'),respond_json=Mock(return_value=response))
        directory=self.root/'joint-cache-fixture'
        review_joint_plan_before_media(joint,gateway,directory)
        review_joint_plan_before_media(joint,gateway,directory)
        self.assertEqual(gateway.respond_json.call_count,1)
        old={'reviewedUnitId':'fixture-U01','reviewer':{'kind':'independent_agent'},'issues':[{
            'criterion':'source_scope','quote':'Old example value 500','location':'historical fixture',
            'message':'Explain the actual price assumption','correction':'Explain the assumption while keeping the old 500 example.'}]}
        path=self.root/'script-drafts/fixture-U01/independent-text-review/external-actual-spoken-review.json'
        path.parent.mkdir(parents=True);path.write_text(json.dumps(old))
        result=review_joint_plan_before_media(joint,gateway,directory)
        self.assertEqual(gateway.respond_json.call_count,2)
        self.assertEqual(result['pages'][0]['visualObjects'][0]['semanticValues']['price'],510)
        prompt=gateway.respond_json.call_args.args[0]
        self.assertIn('Latest approved requirements and current numerical examples take precedence',prompt)
        from app.mooc_review import restore_joint_review_input
        payload=restore_joint_review_input(json.JSONDecoder().raw_decode(prompt[prompt.index('\n{')+1:])[0])
        self.assertEqual(payload['actualTeachingUnits'][0]['visualObjects'][0]['semanticValues']['price'],510)
        target=json.JSONDecoder().raw_decode(prompt[prompt.rfind('\n{')+1:])[0]
        self.assertEqual(target['completeHistoryForCurrentUnit']['historicalIndependentObservations'][0]['historicalIndependentReview'],old)

    def test_real_plan_defect_goes_through_local_repair_and_new_independent_review(self):
        from app.mooc_review import review_joint_plan_before_media
        joint={'teachingRequirements':{'scope':'explicit fixture'},'courseAgreements':{},'previousContent':[],
            'courseContext':{},'pages':[{'unitId':'fixture-U01','page_id':1,'claims':[{'id':'fixture-claim','statement':'Original fixture assertion'}],
                'sentences':[{'id':'fixture-sentence','text':'Original fixture narration'}],
                'visualObjects':[{'id':'fixture-object','semanticValues':{}}]}]}
        review={'reviewedPages':[1],'reviewedClaimIds':['fixture-claim'],'reviewedSentenceIds':['fixture-sentence'],
            'objectAssessments':[{'objectId':'fixture-object','containsInstructionalNumericData':False,
                'observation':'Explicit nonnumeric fixture object'}],'issues':[{'page':1,'checkId':'Q06',
                'location':'fixture-claim.statement','currentQuote':'Original fixture assertion',
                'message':'Explicit fixture contradiction','correction':'Correct actual assertion'}],
            'uncertainties':[]}
        import copy
        repaired=copy.deepcopy(joint);repaired['pages'][0]['claims'][0]['statement']='Corrected fixture assertion'
        passed=copy.deepcopy(review);passed['issues']=[]
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit-fixture-model'),
            respond_json=Mock(side_effect=[review,passed]))
        with patch('app.mooc_joint_plan.repair_joint_plan',return_value=repaired)as repair, \
             patch('app.mooc_review.adjudicate_source_findings',side_effect=lambda review,*args:review):
            result=review_joint_plan_before_media(joint,gateway,self.root/'joint-fixture')
        self.assertEqual(result,repaired);self.assertEqual(gateway.respond_json.call_count,2)
        self.assertEqual(repair.call_args.args[1],review['issues'])
        self.assertTrue((self.root/'pre-render-joint-repair-history.json').is_file())
        self.assertEqual(joint['pages'][0]['claims'][0]['statement'],'Original fixture assertion')

    def test_joint_review_rejects_duplicate_coverage_and_reports_actual_missing_objects(self):
        from app.mooc_review import validate_joint_annotation_review
        joint={'pages':[{'page_id':1,'claims':[{'id':'c1'}],'sentences':[{'id':'s1'}],
            'visualObjects':[{'id':'o1','semanticValues':{}},{'id':'o2','semanticValues':{}}]}]}
        value={'reviewedPages':[1,1],'reviewedClaimIds':['c1'],'reviewedSentenceIds':['s1'],
            'objectAssessments':[{'objectId':'o1'}],'issues':[],'uncertainties':[]}
        with self.assertRaises(ValueError)as error:validate_joint_annotation_review(value,joint)
        self.assertIn('duplicateIds',str(error.exception));self.assertIn('o2',str(error.exception))

    def test_joint_review_rejects_old_quotation_and_accepts_actual_current_record(self):
        from app.mooc_review import validate_joint_annotation_review
        joint={'pages':[{'page_id':1,'claims':[{'id':'c1','statement':'Current actual assertion'}],
            'sentences':[{'id':'s1','text':'Current narration'}],
            'visualObjects':[{'id':'o1','semanticValues':{}}]}]}
        value={'reviewedPages':[1],'reviewedClaimIds':['c1'],'reviewedSentenceIds':['s1'],
            'objectAssessments':[{'objectId':'o1','containsInstructionalNumericData':False,'observation':'Nonnumeric'}],
            'issues':[{'page':1,'checkId':'Q06','location':'c1.statement','currentQuote':'Obsolete assertion',
                'message':'Actual defect','correction':'Actual correction'}],'uncertainties':[]}
        with self.assertRaisesRegex(ValueError,'历史旧句'):validate_joint_annotation_review(value,joint)
        value['issues'][0]['currentQuote']='Current actual assertion'
        self.assertEqual(validate_joint_annotation_review(value,joint)['issues'],value['issues'])

    def test_joint_review_schema_requires_all_actual_ids_without_prefilling_observations(self):
        from app.mooc_review import joint_annotation_review_schema
        schema=joint_annotation_review_schema({'pages':[{'page_id':1,'claims':[{'id':'c1'}],
            'sentences':[{'id':'s1'}],'visualObjects':[{'id':'o1'},{'id':'o2'}]}]})
        self.assertFalse(schema['additionalProperties'])
        self.assertEqual(schema['properties']['objectAssessments']['minItems'],2)
        self.assertEqual(schema['properties']['reviewedSentenceIds']['items']['enum'],['s1'])
        self.assertIn('currentQuote',schema['properties']['issues']['items']['required'])

    def test_additional_actual_review_keeps_its_source_and_does_not_apply_to_changed_content(self):
        from app.mooc_review import additional_joint_findings
        import copy
        joint={'lessonId':'fixture-L01','pages':[{'page_id':1,
            'claims':[{'id':'c1','statement':'Actual fixture assertion'}],
            'sentences':[{'id':'s1','text':'Actual fixture narration'}],
            'visualObjects':[{'id':'o1','semanticValues':{}}]}]}
        directory=self.root/'additional-fixture';folder=directory/'additional-reviews';folder.mkdir(parents=True)
        (folder/'actual-input.json').write_text(json.dumps(joint))
        review={'reviewedPages':[1],'reviewedClaimIds':['c1'],'reviewedSentenceIds':['s1'],
            'objectAssessments':[{'objectId':'o1','containsInstructionalNumericData':False,'observation':'Nonnumeric fixture'}],
            'issues':[{'page':1,'checkId':'Q06','location':'c1.statement','currentQuote':'Actual fixture assertion',
                'message':'Actual additional fixture defect','correction':'Correct the fixture'}],'uncertainties':[]}
        path=folder/'critic-review.json';path.write_text(json.dumps({'reviewer':{'kind':'authoring_agent'},
            'inputFile':'actual-input.json','review':review}))
        findings,reports=additional_joint_findings(joint,directory)
        self.assertEqual(findings[0]['additionalReviewFile'],str(path))
        self.assertEqual(reports,[str(path)])
        changed=copy.deepcopy(joint);changed['pages'][0]['claims'][0]['statement']='Revised fixture assertion'
        self.assertEqual(additional_joint_findings(changed,directory),([],[]))

    def test_additional_review_cannot_read_an_input_outside_its_review_directory(self):
        from app.mooc_review import additional_joint_findings
        directory=self.root/'additional-path-fixture';folder=directory/'additional-reviews';folder.mkdir(parents=True)
        (directory/'outside.json').write_text('{}')
        (folder/'critic-review.json').write_text(json.dumps({'inputFile':'../outside.json'}))
        with self.assertRaisesRegex(ValueError,'本目录内'):additional_joint_findings({},directory)

    def test_additional_defect_requires_actual_repair_and_new_independent_model_review(self):
        from app.mooc_review import review_joint_plan_before_media
        import copy
        joint={'teachingRequirements':{},'courseAgreements':{},'previousContent':[],
            'courseContext':{},'pages':[{'unitId':'fixture-U01','page_id':1,'claims':[{'id':'c1','statement':'Actual fixture assertion'}],
                'sentences':[{'id':'s1','text':'Actual narration'}],'visualObjects':[{'id':'o1','semanticValues':{}}]}]}
        passed={'reviewedPages':[1],'reviewedClaimIds':['c1'],'reviewedSentenceIds':['s1'],
            'objectAssessments':[{'objectId':'o1','containsInstructionalNumericData':False,'observation':'Nonnumeric'}],
            'issues':[],'uncertainties':[]}
        additional=copy.deepcopy(passed);additional['issues']=[{'page':1,'checkId':'Q06','location':'c1.statement',
            'currentQuote':'Actual fixture assertion','message':'Additional actual defect','correction':'Revise the assertion'}]
        directory=self.root/'additional-execution';folder=directory/'additional-reviews';folder.mkdir(parents=True)
        (folder/'input.json').write_text(json.dumps(joint))
        path=folder/'author-review.json';path.write_text(json.dumps({'inputFile':'input.json',
            'reviewer':{'kind':'authoring_agent'},'review':additional}))
        revised=copy.deepcopy(joint);revised['pages'][0]['claims'][0]['statement']='Revised actual assertion'
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit-fixture-model'),
            respond_json=Mock(side_effect=[passed,copy.deepcopy(passed)]))
        with patch('app.mooc_joint_plan.repair_joint_plan',return_value=revised)as repair:
            result=review_joint_plan_before_media(joint,gateway,directory)
        self.assertEqual(result,revised);self.assertEqual(gateway.respond_json.call_count,1)
        self.assertEqual(repair.call_args.args[1][0]['additionalReviewFile'],str(path))
        self.assertEqual(json.loads((directory/'accepted-input.json').read_text()),revised)
        initial=json.loads((directory/'run-001/review.json').read_text())
        self.assertFalse(initial['independentModelReviewPerformed'])
        self.assertTrue(json.loads((directory/'accepted-review.json').read_text())['independentModelReviewPerformed'])

    def test_frame_batches_retain_every_image_timing_source_and_teaching_target(self):
        from app.mooc_review import inspect_animation_frames
        frames=[]
        for index in range(6):
            image=self.root/f'explicit-fixture-{index}.png';image.write_bytes(b'Explicit transport fixture, not a reviewed teaching image')
            frames.append({'id':f'fixture-frame-{index}','time':float(index),'image':str(image),
                'reviewTargets':[{'id':f'fixture-target-{index}'}]})
        execution=self.root/'execution.json';execution.write_text(json.dumps({'events':[]}))
        timing={'duration':6,'source':'explicit_fixture','steps':[],'sentences':[{'text':'Keep every original explanation.'}],
            'realSpeechMeasured':False}
        timing_file=self.root/'timing.json';timing_file.write_text(json.dumps(timing))
        scene={'sceneId':'explicit-fixture-scene','objects':[{'id':'fixture-object','value':7}],
            'steps':[{'id':'fixture-action','before':'Explicit title fixture','after':'Explicit object fixture'}]}
        context={'actualSourceUnits':[{'text':'All original source words remain.'}],'scope':'explicit_software_fixture'}
        gateway=SimpleNamespace(settings=SimpleNamespace(gateway_url='http://127.0.0.1:17817/v1/chat/completions',
            gateway_model='codex-independent-supervisor'),respond_json=Mock())
        observed=[]
        def reply(prompt,**options):
            boundary=options['context_prefix_characters'];common=prompt[:boundary]
            shared,_=json.JSONDecoder().raw_decode(common[common.index('\n{')+1:])
            actual=json.loads(prompt[boundary:]);observed.append((common,actual,options['image_paths']))
            self.assertEqual(shared['teachingContext'],context)
            self.assertEqual(shared['storyboardObjects'],scene['objects'])
            self.assertEqual(shared['storyboardActions'],scene['steps'])
            self.assertEqual(shared['speechAlignmentOrExplicitProvisionalBudget'],timing)
            self.assertFalse(options['context_images_in_prefix'])
            return {'sceneId':scene['sceneId'],'frameAssessments':[{'frameId':frame['id'],'status':'passed',
                'observedState':'Explicit fixture response only','reviewedTargetIds':[target['id']for target in frame['reviewTargets']],
                'defects':[]}for frame in actual['actualFrames']]}
        gateway.respond_json.side_effect=reply
        # This transport-only fixture replaces identity verification explicitly;
        # no queue request or actual independent media review takes place here.
        with patch('app.authoring_gateway.independent_response_identity',return_value={
                'fixtureOnly':True,'actualTransportResponseVerified':False})as identity:
            result=inspect_animation_frames(scene,{'frames':frames,'renderedTiming':str(execution),'timing':str(timing_file)},
                context,gateway,self.root/'frame-fixture')
        self.assertEqual(identity.call_count,2)
        self.assertTrue(all(call.kwargs['require_root']for call in identity.call_args_list))
        self.assertEqual(result['reviewedVisualGroups'],6)
        self.assertEqual(observed[0][0],observed[1][0])
        self.assertEqual([path for _,_,paths in observed for path in paths],[frame['image']for frame in frames])
        self.assertEqual([frame['id']for _,actual,_ in observed for frame in actual['actualFrames']],
            [frame['id']for frame in frames])
