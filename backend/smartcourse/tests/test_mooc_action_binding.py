"""Exact spoken-anchor fixtures only; not actual course acceptance."""
import copy
import json
import unittest

from app.mooc_joint_plan import validate_joint_page,bind_spoken_annotation
from app.mooc_script_review import check_spoken_unit_language,locate_review_fragments,validate_unit_review_scope


class ExactActionAnchorChecks(unittest.TestCase):
    def test_all_invalid_source_spans_are_located_without_rewriting_valid_references(self):
        self.page['claims'][0]['sourceRefs']=[{'sourceId':'fixture-source','spanId':'S999'}]
        self.page['sentences'][1]['sourceRefs']=[{'sourceId':'fixture-source','spanId':'S888'}]
        original=copy.deepcopy(self.page)
        with self.assertRaises(ValueError)as failure:validate_joint_page(self.page,self.outline,self.context,self.material)
        message=str(failure.exception);record=json.loads(message[message.index('{'):])
        self.assertEqual([field['path']for field in record['fields']],
            [['claims',0,'sourceRefs',0],['sentences',1,'sourceRefs',0]])
        self.assertEqual(record['availableMaterialSpans'],{'fixture-source':['S001']})
        self.assertEqual(record['fields'][0]['before'],{'sourceId':'fixture-source','spanId':'S999'})
        self.assertEqual(self.page,original)

    def test_each_missing_claim_reference_has_its_own_actual_field_and_preceding_options(self):
        self.page['claims'][0]['sourceRefs']=[]
        self.page['claims'].append({'id':'L01-P01-C02','statement':'Another explicit fixture assertion.',
            'sourceRefs':[],'derivedFrom':[]})
        with self.assertRaises(ValueError)as failure:validate_joint_page(self.page,self.outline,self.context,self.material)
        message=str(failure.exception);record=json.loads(message[message.index('{'):])
        self.assertEqual([field['claimId']for field in record['fields']],['L01-P01-C01','L01-P01-C02'])
        self.assertEqual(record['fields'][1]['alternativePath'],['claims',1,'derivedFrom'])
        self.assertEqual(record['fields'][1]['availableActualPrecedingClaimIds'],['L01-P01-C01'])

    def test_task_page_identity_preserves_actual_response_and_does_not_approve_bad_action_links(self):
        self.page['/page_id']=2;self.page.pop('page_id')
        original=copy.deepcopy(self.page)
        speech=[{key:s[key]for key in ('id','text')}for s in self.page['sentences']]
        actual,binding=bind_spoken_annotation(self.page,speech,1)
        self.assertEqual(self.page,original)
        self.assertEqual(actual['page_id'],1)
        self.assertEqual(actual['sentences'],original['sentences'])
        self.assertEqual(binding['matchedSentenceIds'],[s['id']for s in speech])
        self.assertEqual(validate_joint_page(actual,self.outline,self.context,self.material)['page_id'],1)
        actual['actions'][0]['objectIds']=[]
        with self.assertRaises(ValueError):validate_joint_page(actual,self.outline,self.context,self.material)

    def test_task_page_identity_cannot_replace_other_spoken_ids_or_changed_original_words(self):
        speech=[{key:s[key]for key in ('id','text')}for s in self.page['sentences']]
        wrong=copy.deepcopy(self.page);wrong['sentences'][0]['id']='L02-P01-S01'
        with self.assertRaises(ValueError):bind_spoken_annotation(wrong,speech,1)
        wrong=copy.deepcopy(self.page);wrong['sentences'][0]['text']='Different actual spoken instruction.'
        with self.assertRaisesRegex(ValueError,'不得改写'):bind_spoken_annotation(wrong,speech,1)

    def setUp(self):
        self.context={'lesson':{'id':'L01','introduces':['fixture concept'],'uses':[]},'previousLessons':[],'language':'en-US'}
        self.outline={'page_id':1,'unitId':'L01-U01','concepts':['fixture concept'],'visualKind':'manim','targetSeconds':5}
        self.material=[{'id':'fixture-source','text':'An actual fixture source statement.'}]
        self.page={'page_id':1,'claims':[{'id':'L01-P01-C01','statement':'An actual fixture source statement.',
            'sourceRefs':[{'sourceId':'fixture-source','quote':'An actual fixture source statement.'}],'derivedFrom':[]}],
            'visualObjects':[{'id':'L01-P01-O01','description':'Explicit fixture blue dot','expectedLabels':['A']}],
            'sentences':[{'id':'L01-P01-S01','text':'Observe the blue dot.','claimIds':['L01-P01-C01'],'objectIds':['L01-P01-O01'],
                'actionIds':['L01-P01-A01'],'role':'explanation','expectedVisualState':'A visible blue dot.'},
                {'id':'L01-P01-S02','text':'The dot moves to the right.','claimIds':['L01-P01-C01'],'objectIds':['L01-P01-O01'],
                'actionIds':[],'role':'explanation','expectedVisualState':'The same dot moves right.'}],
            'actions':[{'id':'L01-P01-A01','sentenceId':'L01-P01-S01','triggerText':'dot moves',
                'objectIds':['L01-P01-O01'],'operation':'Move the dot right','before':'The dot is left.',
                'after':'The dot is right.','teachingPurpose':'Explicit fixture position change.'}]}

    def test_unique_real_phrase_repairs_both_directions_without_changing_source_input(self):
        original=copy.deepcopy(self.page);result=validate_joint_page(self.page,self.outline,self.context,self.material)
        self.assertEqual(result['actions'][0]['sentenceId'],'L01-P01-S02')
        self.assertEqual(result['sentences'][0]['actionIds'],[])
        self.assertEqual(result['sentences'][1]['actionIds'],['L01-P01-A01'])
        self.assertEqual(self.page,original)

    def test_undeclared_teaching_action_is_not_silently_discarded(self):
        self.page['sentences'][0]['actionIds'].append('L01-P01-A02')
        with self.assertRaises(ValueError):validate_joint_page(self.page,self.outline,self.context,self.material)

    def test_a_missing_action_object_link_identifies_its_actual_field_without_replacing_the_action(self):
        self.page['actions'][0]['objectIds']=[]
        with self.assertRaises(ValueError)as failure:
            validate_joint_page(self.page,self.outline,self.context,self.material)
        text=str(failure.exception);record=json.loads(text[text.index('{'):])
        field=record['fields'][0]
        self.assertEqual(field['path'],['actions',0,'objectIds'])
        self.assertEqual(field['before'],[])
        self.assertEqual(field['actionId'],'L01-P01-A01')
        self.assertEqual(record['availableActualObjectIds'],['L01-P01-O01'])
        self.assertEqual(len(self.page['actions']),1)

    def test_cross_sentence_anchor_requires_an_actual_phrase_revision(self):
        self.page['actions'][0]['triggerText']='Observe the blue dot.The dot moves'
        with self.assertRaisesRegex(ValueError,'实际动作词句'):validate_joint_page(self.page,self.outline,self.context,self.material)

    def test_same_lecture_is_not_claimed_as_an_existing_predecessor(self):
        request={'courseContext':{'previousLessons':[]}}
        with self.assertRaisesRegex(ValueError,'前置讲次'):check_spoken_unit_language('上一讲我们介绍了数据。',request)
        with self.assertRaisesRegex(ValueError,'JSON'):check_spoken_unit_language('真实正文。" }',request)

    def test_a_full_previous_unit_cannot_replace_a_different_unit_but_shared_terms_are_allowed(self):
        request={'courseContext':{'previousLessons':[]},'currentPage':{'purpose':'解释输入特征及向量表示'},
            'withinLecturePosition':{'precedingActualUnits':[{'page':1,'script_text':'任务与学习是不同概念。学习可以改善任务表现。'}]}}
        with self.assertRaisesRegex(ValueError,'完全重复'):
            check_spoken_unit_language('任务与学习是不同概念。\n学习可以改善任务表现。',request)
        check_spoken_unit_language('前面区分了任务与学习。这里将输入像素表示为特征向量。',request)

    def test_omitted_quote_sections_still_map_to_exact_actual_words(self):
        script='先解释任务。然后说明学习如何改善表现。最后介绍下一单元。'
        fragments=locate_review_fragments(script,'先解释任务。...最后介绍下一单元。')
        self.assertEqual([row['quote']for row in fragments],['先解释任务。','最后介绍下一单元。'])
        for row in fragments:self.assertEqual(script[row['start']:row['end']],row['quote'])
        with self.assertRaises(ValueError):locate_review_fragments(script,'先解释任务。...实际不存在的内容。')

    def test_whole_lecture_objective_cannot_replace_the_actual_unit_scope(self):
        contract={'unitId':'L01-U01','purpose':'区分任务与学习。'}
        review={'reviewedUnitId':'L01-U01','reviewedUnitPurpose':'定义输入、标签和预测。','assessments':[]}
        with self.assertRaisesRegex(ValueError,'本单元编号与教学目的'):validate_unit_review_scope(review,contract)
        review['reviewedUnitPurpose']=contract['purpose']
        review['assessments']=[{'criterion':'current_unit_coverage','defects':[{'requiredPurposeQuote':'定义输入特征'}]}]
        with self.assertRaisesRegex(ValueError,'实际.*目的'):validate_unit_review_scope(review,contract)
        with self.assertRaisesRegex(ValueError,'未完成的句子'):
            check_spoken_unit_language('如果预测值和',{'courseContext':{'previousLessons':[]}})
