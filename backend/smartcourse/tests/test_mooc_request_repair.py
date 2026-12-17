"""Model-response repair fixtures only; no actual teaching or media approval."""
import os
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from app.agent_request import checked_json


class LocalResponseRepairChecks(unittest.TestCase):
    def test_blank_repaired_sentence_reports_all_core_fields_together(self):
        from app.mooc_joint_plan import require_complete_repaired_records
        original={'sentences':[{'id':'s13','text':'Valid explanation','role':'explanation','expectedVisualState':'Actual visible diagram'}]}
        candidate={'sentences':[{'id':'s13','text':'','role':'','expectedVisualState':''}]}
        with self.assertRaises(ValueError)as captured:require_complete_repaired_records(candidate,original)
        self.assertIn('text',str(captured.exception));self.assertIn('role',str(captured.exception))
        self.assertIn('expectedVisualState',str(captured.exception))
        self.assertEqual(original['sentences'][0]['text'],'Valid explanation')

    def test_malformed_blank_draft_does_not_contaminate_a_later_valid_local_edit(self):
        from app.mooc_joint_plan import repair_joint_plan
        page={'page_id':1,'unitId':'fixture-unit','title':'Fixture','purpose':'Fixture purpose','concepts':[],
            'visualKind':'manim','visualDescription':'Fixture description','targetSeconds':60,'materialQuery':'fixture',
            'claims':[{'id':'c1','statement':'Original scientific claim','sourceRefs':[]}],
            'visualObjects':[{'id':'o1','description':'Actual diagram','semanticValues':{}}],
            'sentences':[{'id':'s12','text':'Original transition','role':'transition','expectedVisualState':'Actual diagram'},
                {'id':'s13','text':'Valid neighboring explanation','role':'explanation','expectedVisualState':'Actual diagram'}],
            'actions':[]}
        joint={'courseContext':{},'sourceMaterials':[],'pages':[page]}
        edit={'path':['sentences',0,'text'],'targetId':'s12','beforeSource':'actualPage','after':'Meaningful corrected transition'}
        bad={'replacements':[edit,*[{'path':['sentences',1,field],'targetId':'s13','beforeSource':'actualPage','after':''}
            for field in ('text','role','expectedVisualState')]]}
        good={'replacements':[edit]};self.gateway.respond_json.side_effect=[bad,good]
        with patch('app.mooc_context.page_context',return_value={'scope':'explicit control-flow fixture'}), \
             patch('app.mooc_joint_plan.validate_joint_page',side_effect=lambda candidate,*args:candidate):
            result=repair_joint_plan(joint,[{'page':1,'message':'Improve transition'}],self.gateway,self.root/'blank-record-repair')
        self.assertEqual(self.gateway.respond_json.call_count,2)
        self.assertEqual(result['pages'][0]['sentences'][0]['text'],'Meaningful corrected transition')
        self.assertEqual(result['pages'][0]['sentences'][1],page['sentences'][1])
        saved=json.loads((self.root/'blank-record-repair/page-001/actual-working-edit-program.json').read_text())
        self.assertEqual(len(saved['program']['replacements']),1)

    def test_joint_repair_retry_keeps_actual_earlier_fields_after_source_validation_failure(self):
        from app.mooc_joint_plan import repair_joint_plan
        page={'page_id':1,'unitId':'fixture-unit','title':'Fixture','purpose':'Fixture purpose','concepts':[],
            'visualKind':'manim','visualDescription':'Fixture description','targetSeconds':60,'materialQuery':'fixture',
            'claims':[{'id':'c1','statement':'Original','sourceRefs':[]}],
            'visualObjects':[{'id':'o1','semanticValues':{}}],'sentences':[{'id':'s1','text':'Original narration'}],
            'actions':[]}
        joint={'courseContext':{},'sourceMaterials':[],'pages':[page]}
        first={'replacements':[{'path':['claims',0,'statement'],'targetId':'c1','beforeSource':'actualPage','after':'Revised'},
            {'path':['visualObjects',0,'semanticValues'],'targetId':'o1','beforeSource':'actualPage','after':{'actualValue':100}}]}
        later={'replacements':[{'path':['claims',0,'sourceRefs'],'targetId':'c1','beforeSource':'actualPage',
            'after':[{'sourceId':'actual-fixture-source'}]}]}
        self.gateway.respond_json.side_effect=[first,later]
        def actual_fixture_validation(candidate,*args):
            if not candidate['claims'][0]['sourceRefs']:raise ValueError('Actual fixture source support is still missing.')
            return candidate
        with patch('app.mooc_context.page_context',return_value={'scope':'explicit-control-flow-fixture'}), \
             patch('app.mooc_joint_plan.validate_joint_page',side_effect=actual_fixture_validation):
            result=repair_joint_plan(joint,[{'page':1,'message':'Actual fixture defects'}],self.gateway,self.root/'joint-repair')
        self.assertEqual(self.gateway.respond_json.call_count,2)
        self.assertEqual(result['pages'][0]['claims'][0]['statement'],'Revised')
        self.assertEqual(result['pages'][0]['visualObjects'][0]['semanticValues'],{'actualValue':100})
        self.assertEqual(page['claims'][0]['statement'],'Original')
        saved=json.loads((self.root/'joint-repair/page-001/actual-working-edit-program.json').read_text())
        self.assertEqual(len(saved['program']['replacements']),3)

    def test_retry_source_fix_retains_earlier_actual_numeric_and_claim_edits(self):
        from app.mooc_joint_plan import merge_page_edit_programs
        from app.agent_request import _apply_field_repairs
        original={'unitId':'fixture-unit','claims':[{'id':'c1','statement':'Overbroad original','sourceRefs':[]}],
            'visualObjects':[{'id':'o1','semanticValues':{}}]}
        first={'replacements':[{'path':['claims',0,'statement'],'targetId':'c1','beforeSource':'actualPage',
            'after':'Precisely scoped revision'},{'path':['visualObjects',0,'semanticValues'],'targetId':'o1',
             'beforeSource':'actualPage','after':{'actualValue':100,'unit':'square metres'}}]}
        later={'replacements':[{'path':['claims',0,'sourceRefs'],'targetId':'c1','beforeSource':'actualPage',
            'after':[{'sourceId':'actual-fixture-source'}]}]}
        working=merge_page_edit_programs({'replacements':[]},first,original)
        combined=merge_page_edit_programs(working,later,original);result=_apply_field_repairs(original,combined)
        self.assertEqual(result['claims'][0]['statement'],'Precisely scoped revision')
        self.assertEqual(result['visualObjects'][0]['semanticValues']['actualValue'],100)
        self.assertEqual(result['claims'][0]['sourceRefs'],[{'sourceId':'actual-fixture-source'}])
        self.assertEqual(original['visualObjects'][0]['semanticValues'],{})

    def test_explicit_later_parent_edit_supersedes_children_and_conflicting_child_is_rejected(self):
        from app.mooc_joint_plan import merge_page_edit_programs
        from app.agent_request import _apply_field_repairs
        original={'unitId':'fixture-unit','claims':[{'id':'c1','statement':'Original','sourceRefs':[]}]}
        child={'replacements':[{'path':['claims',0,'statement'],'targetId':'c1','beforeSource':'actualPage','after':'Earlier revision'}]}
        working=merge_page_edit_programs({'replacements':[]},child,original)
        parent={'replacements':[{'path':['claims'],'targetId':'fixture-unit','beforeSource':'actualPage',
            'after':[{'id':'c1','statement':'Complete later revision','sourceRefs':[]}]}]}
        combined=merge_page_edit_programs(working,parent,original)
        self.assertEqual(len(combined['replacements']),1)
        self.assertEqual(_apply_field_repairs(original,combined)['claims'][0]['statement'],'Complete later revision')
        with self.assertRaisesRegex(ValueError,'父字段'):merge_page_edit_programs(combined,child,original)

    def test_original_binding_requires_matching_record_id_and_keeps_exact_typed_values(self):
        from app.mooc_joint_plan import bind_page_edit_program
        from app.agent_request import _apply_field_repairs
        original={'unitId':'fixture-unit','visualDescription':'Original literal period.',
            'visualObjects':[{'id':'fixture-object','semanticValues':{'original':7}}]}
        response={'replacements':[{'path':['actualPage','visualDescription'],'targetId':'fixture-unit',
            'beforeSource':'actualPage','after':'Corrected literal period.'},
            {'path':['visualObjects',0,'semanticValues'],'targetId':'fixture-object',
             'beforeSource':'actualPage','after':{'original':7,'actualNewValue':8}}]}
        bound=bind_page_edit_program(response,original)
        self.assertEqual(bound['replacements'][0]['before'],'Original literal period.')
        self.assertEqual(bound['replacements'][1]['before'],{'original':7})
        self.assertNotIn('before',response['replacements'][0])
        self.assertEqual(_apply_field_repairs(original,bound)['visualObjects'][0]['semanticValues']['actualNewValue'],8)
        response['replacements'][1]['targetId']='fixture-unit'
        with self.assertRaisesRegex(ValueError,'所属对象不一致'):bind_page_edit_program(response,original)
        legacy={'replacements':[{'path':['visualDescription'],'before':'Original literal period。','after':'New description'}]}
        with self.assertRaises(ValueError):_apply_field_repairs(original,bind_page_edit_program(legacy,original))
        response['replacements'][0]['before']='Conflicting claimed original'
        with self.assertRaises(ValueError):bind_page_edit_program(response,original)
        self.assertEqual(original['visualObjects'][0]['semanticValues'],{'original':7})

    def test_model_edit_schema_uses_supplied_original_references_and_actual_target_ids(self):
        from app.mooc_joint_plan import page_edit_schema
        schema=page_edit_schema({'unitId':'fixture-unit','claims':[{'id':'fixture-claim'}],
            'visualObjects':[{'id':'fixture-object'}],'sentences':[],'actions':[]})
        item=schema['properties']['replacements']['items']
        self.assertEqual(item['properties']['beforeSource'],{'const':'actualPage'})
        self.assertEqual(item['properties']['targetId']['enum'],['fixture-unit','fixture-claim','fixture-object'])
        self.assertNotIn('before',item['properties']);self.assertFalse(item['additionalProperties'])

    def test_explicit_page_anchor_keeps_values_and_strict_original_preconditions(self):
        from app.mooc_joint_plan import page_edit_program
        from app.agent_request import _apply_field_repairs
        original={'visualObjects':[{'semanticValues':{'pixelBrightness':'numeric value'}}]}
        response={'replacements':[{'path':['actualPage','visualObjects',0,'semanticValues'],
            'before':{'pixelBrightness':'numeric value'},'after':{'pixelBrightness':{'range':'0-255'}}}]}
        canonical=page_edit_program(response)
        self.assertEqual(response['replacements'][0]['path'][0],'actualPage')
        self.assertEqual(canonical['replacements'][0]['path'],['visualObjects',0,'semanticValues'])
        self.assertEqual(canonical['replacements'][0]['after'],response['replacements'][0]['after'])
        self.assertEqual(_apply_field_repairs(original,canonical)['visualObjects'][0]['semanticValues'],
            {'pixelBrightness':{'range':'0-255'}})
        canonical['replacements'][0]['before']={'pixelBrightness':'wrong original value'}
        with self.assertRaises(ValueError):_apply_field_repairs(original,canonical)
        unknown={'replacements':[{'path':['context','visualObjects'], 'before':[], 'after':[]}]}
        with self.assertRaises(ValueError):_apply_field_repairs(original,page_edit_program(unknown))

    def test_complete_edit_retry_receives_failed_program_and_uses_original_page_paths(self):
        from app.agent_request import _apply_field_repairs,FIELD_REPAIR_SCHEMA
        original={'sentences':[{'text':'Original exact cue'}],'actions':[{'triggerText':'Original exact cue'}]}
        draft={'replacements':[{'path':['sentences',0,'text'],'before':'Original exact cue','after':'Revised exact cue'}]}
        complete={'replacements':[*draft['replacements'],{'path':['actions',0,'triggerText'],
            'before':'Original exact cue','after':'Revised exact cue'}]}
        source=self.root/'actual-complete-program-fixture.json';source.write_text(json.dumps(draft))
        self.gateway.respond_json.return_value=complete
        def validate(value):
            page=_apply_field_repairs(original,value)
            if page['actions'][0]['triggerText']not in page['sentences'][0]['text']:
                raise ValueError('The actual linked action cue also needs an update.')
            return page
        result=checked_json(self.gateway,'Complete current page and source context',validate,self.root/'complete-program',
            local_repair=False,initial_value=draft,initial_source=source,response_schema=FIELD_REPAIR_SCHEMA)
        self.assertEqual(result['actions'][0]['triggerText'],'Revised exact cue')
        self.assertEqual(self.gateway.respond_json.call_count,1)
        prompt=self.gateway.respond_json.call_args.args[0]
        self.assertIn('The actual linked action cue also needs an update.',prompt)
        self.assertIn(json.dumps(draft,ensure_ascii=False),prompt)
        self.assertNotIn('Repair ONLY incorrect fields',prompt)
        self.assertEqual(original['sentences'][0]['text'],'Original exact cue')

    def test_actual_edit_program_can_append_a_missing_linked_action_edit(self):
        from app.agent_request import _apply_field_repairs,FIELD_REPAIR_SCHEMA
        original={'sentences':[{'text':'Original exact cue'}],'actions':[{'triggerText':'Original exact cue'}]}
        draft={'replacements':[{'path':['sentences',0,'text'],'before':'Original exact cue','after':'Revised exact cue'}]}
        source=self.root/'actual-fixture-draft.json';source.write_text(json.dumps(draft))
        patch={'replacements':[{'path':['replacements'],'operation':'append','beforeLength':1,
            'after':{'path':['actions',0,'triggerText'],'before':'Original exact cue','after':'Revised exact cue'}}]}
        self.gateway.respond_json.return_value=patch
        def validate(value):
            page=_apply_field_repairs(original,value)
            if page['actions'][0]['triggerText']not in page['sentences'][0]['text']:
                raise ValueError('The changed sentence also needs its actual linked action cue updated.')
            return page
        result=checked_json(self.gateway,'Complete current page and source context',validate,self.root/'nested-program',
            local_repair=True,initial_value=draft,initial_source=source,response_schema=FIELD_REPAIR_SCHEMA)
        self.assertEqual(result['actions'][0]['triggerText'],'Revised exact cue')
        self.assertEqual(self.gateway.respond_json.call_count,1)
        self.assertEqual(original['sentences'][0]['text'],'Original exact cue')

    def test_recorded_joint_edit_recovery_requires_all_actual_input_fields_to_match(self):
        import json,copy
        from app.mooc_joint_plan import recorded_joint_repair_value
        directory=self.root/'independent/run-002/localized-repair'
        run=self.root/'independent/run-001/localized-repair/page-001/runs/run-1';run.mkdir(parents=True)
        payload={'actualPage':{'page_id':1,'unitId':'fixture-unit','title':'Old fixture'},'specificIssues':[{'message':'Actual fixture defect'}],
            'context':{'relevantPriorClaims':[{'id':'c2'},{'id':'c1'}]},
            'currentActualSourceUnits':[{'id':'source1','text':'Complete original source words'}]}
        (run/'input.json').write_text(json.dumps({'prompt':'Original full instructions.\n'+json.dumps(payload)}))
        draft={'replacements':[{'path':['title'],'before':'Old fixture','after':'Revised fixture'}]}
        source=run/'attempt-1-candidate.json';source.write_text(json.dumps(draft))
        current=copy.deepcopy(payload);current['context']['relevantPriorClaims'].reverse()
        value,location=recorded_joint_repair_value(directory,1,current)
        self.assertEqual(value,draft);self.assertIn(str(source),json.loads(location.read_text())['actualResponseFiles'])
        source.unlink();raw=run/'attempt-1/attempt-1.json';raw.parent.mkdir()
        raw.write_text(json.dumps({'rawText':json.dumps(draft)}))
        value,location=recorded_joint_repair_value(directory,1,current)
        self.assertEqual(value,draft);self.assertIn(str(raw),json.loads(location.read_text())['actualResponseFiles'])
        current['currentActualSourceUnits'][0]['text']='Different actual source'
        self.assertEqual(recorded_joint_repair_value(directory,1,current),(None,None))
        current['currentActualSourceUnits'][0]['text']='Complete original source words'
        (run/'attempt-1-input.json').write_text(json.dumps({'prompt':
            'Repair ONLY incorrect fields of your actual previous JSON response'}))
        self.assertEqual(recorded_joint_repair_value(directory,1,current),(None,None))

    def test_visual_context_prefix_includes_format_instruction_and_stays_fixed_during_repair(self):
        url='http://127.0.0.1:17813/v1/chat/completions'
        self.gateway.settings.gateway_url=url;self.gateway.settings.gateway_model='Qwen3.6-fixture'
        self.gateway.respond_json.side_effect=[self.original,self.patch]
        common='Complete teaching context.\n';specific='All actual frame locations and targets.'
        with patch.dict(os.environ,{'SMARTCOURSE_LLAMA_CONTEXT_MESSAGES_URL':url}):
            checked_json(self.gateway,common+specific,self.validate,self.root/'visual-context',local_repair=True,
                context_prefix_characters=len(common),context_images_in_prefix=False,image_paths=['explicit-fixture.png'])
        first,last=self.gateway.respond_json.call_args_list
        boundary=first.kwargs['context_prefix_characters']
        self.assertTrue(first.args[0][:boundary].endswith(common))
        self.assertEqual(first.args[0][boundary:],specific)
        self.assertEqual(last.kwargs['context_prefix_characters'],boundary)
        self.assertEqual(first.args[0][:boundary],last.args[0][:boundary])
        self.assertIn('actualPreviousValue',last.args[0][boundary:])
        self.assertFalse(last.kwargs['context_images_in_prefix'])
        self.assertEqual(last.kwargs['image_paths'],['explicit-fixture.png'])

    def test_verified_local_repair_keeps_original_prompt_as_a_complete_context(self):
        url='http://127.0.0.1:17813/v1/chat/completions'
        self.gateway.settings.gateway_url=url;self.gateway.settings.gateway_model='Qwen3.6-fixture'
        self.gateway.respond_json.side_effect=[self.original,self.patch]
        with patch.dict(os.environ,{'SMARTCOURSE_LLAMA_CONTEXT_MESSAGES_URL':url}):
            result=checked_json(self.gateway,'Keep this entire actual context.\n',self.validate,self.root/'context',local_repair=True)
        first,last=self.gateway.respond_json.call_args_list
        self.assertNotIn('context_prefix_characters',first.kwargs)
        boundary=last.kwargs['context_prefix_characters']
        self.assertEqual(last.args[0][:boundary],first.args[0])
        self.assertIn('actualPreviousValue',last.args[0][boundary:])
        self.assertEqual(result['conditions'],self.original['conditions'])

    def test_a_missing_object_field_can_be_added_without_overwriting_an_existing_value(self):
        from app.agent_request import _apply_field_repairs
        raw={'calculation':{'right':'2.5'}}
        result=_apply_field_repairs(raw,{'replacements':[{'path':['calculation','rationale'],
            'operation':'add','beforePresent':False,'after':'explicit fixture explanation'}]})
        self.assertEqual(result['calculation']['right'],'2.5')
        self.assertNotIn('rationale',raw['calculation'])
        with self.assertRaises(ValueError):_apply_field_repairs(raw,{'replacements':[{
            'path':['calculation','right'],'operation':'add','beforePresent':False,'after':'9'}]})

    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']);self.root=Path(self.temporary.name)
        self.original={'sentences':[{'text':'explicit unchanged fixture explanation','previousReferences':['invalid fixture reference']}],
            'conditions':{'x':2,'coefficient':.5}}
        self.patch={'replacements':[{'path':['sentences',0,'previousReferences'],'before':['invalid fixture reference'],'after':[]}]}
        self.gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit-fixture-model'),respond_json=Mock())

    def tearDown(self):self.temporary.cleanup()

    def validate(self,value):
        if value['sentences'][0]['previousReferences']:raise ValueError('There are no actual predecessor lectures; previousReferences must be empty')
        return value

    def test_actual_bad_field_is_repaired_without_replacing_valid_teaching(self):
        self.gateway.respond_json.side_effect=[self.original,self.patch]
        result=checked_json(self.gateway,'explicit fixture request',self.validate,self.root/'request',local_repair=True)
        self.assertEqual(result['conditions'],self.original['conditions'])
        self.assertEqual(result['sentences'][0]['text'],self.original['sentences'][0]['text'])
        self.assertEqual(self.gateway.respond_json.call_count,2)
        self.assertIn('actualPreviousValue',self.gateway.respond_json.call_args.args[0])

    def test_saved_actual_response_can_be_repaired_without_another_full_generation(self):
        self.gateway.respond_json.return_value=self.patch
        result=checked_json(self.gateway,'explicit fixture request',self.validate,self.root/'request',local_repair=True,
            initial_value=self.original,initial_source=self.root/'explicit-recorded-fixture.json')
        self.assertEqual(result['sentences'][0]['previousReferences'],[])
        self.assertEqual(self.gateway.respond_json.call_count,1)

    def test_incorrect_original_value_cannot_modify_a_different_field_version(self):
        bad={'replacements':[{'path':['sentences',0,'previousReferences'],'before':['different actual value'],'after':[]}]}
        self.gateway.respond_json.side_effect=[self.original,bad,self.patch]
        result=checked_json(self.gateway,'explicit fixture request',self.validate,self.root/'request',local_repair=True)
        self.assertEqual(result['conditions'],self.original['conditions'])
        self.assertEqual(self.gateway.respond_json.call_count,3)

    def test_validator_annotations_do_not_change_the_actual_model_value_used_by_field_repairs(self):
        raw={'sourceQuotes':[{'page':1}]}
        repair={'replacements':[{'path':['sourceQuotes'],'before':[{'page':1}],'after':[{'page':2}]}]}
        def annotate_and_validate(value):
            value['sourceQuotes'][0]['originalText']='actual field copied by validation'
            if value['sourceQuotes'][0]['page']!=2:raise ValueError('Repair the actual sourceQuotes page reference.')
            return value
        self.gateway.respond_json.side_effect=[raw,repair]
        result=checked_json(self.gateway,'explicit annotation-isolation fixture',annotate_and_validate,self.root/'request',local_repair=True)
        self.assertEqual(raw,{'sourceQuotes':[{'page':1}]})
        self.assertEqual(result['sourceQuotes'],[{'page':2,'originalText':'actual field copied by validation'}])
        self.assertEqual(self.gateway.respond_json.call_count,2)
