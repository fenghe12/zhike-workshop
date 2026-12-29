"""Explicit edit-intent fixtures; these do not approve any actual course media."""
import copy
import unittest
from app.mooc_edit_intent import CRITERIA, validate_intent_review


class RequestedEditIntentChecks(unittest.TestCase):
    def setUp(self):
        self.before={'visualObjects':[{'id':'fixture-O01','semanticValues':{'weights':[.5,1]}}]}
        self.after=copy.deepcopy(self.before)
        self.request={'instruction':'将 fixture-O01 的第一个权重从0.5改为1。','changeKind':'parameter'}
        self.review={'reviewedInstruction':self.request['instruction'],
            'assessments':[{'criterion':criterion,'status':'passed','observation':'explicit fixture comparison',
                'defects':[]}for criterion in CRITERIA],
            'numericChecks':[{'objectId':'fixture-O01','beforePath':['weights',0],
                'afterPath':['weights',0],'requestedAfter':1}]}

    def test_a_changed_but_wrong_value_cannot_pass_even_when_the_model_grades_it_passed(self):
        self.after['visualObjects'][0]['semanticValues']['weights'][0]=.6
        result=validate_intent_review(self.review,self.before,self.after,self.request,'parameter')
        self.assertFalse(result['passed'])
        self.assertEqual(result['numericComparisons'][0]['actualBefore'],.5)
        self.assertEqual(result['numericComparisons'][0]['actualAfter'],.6)
        self.assertEqual(result['numericComparisons'][0]['requestedAfter'],1)
        self.assertTrue(result['issues'])

    def test_the_actual_requested_target_is_read_from_the_real_object_field(self):
        self.after['visualObjects'][0]['semanticValues']['weights'][0]=1
        result=validate_intent_review(self.review,self.before,self.after,self.request,'parameter')
        self.assertTrue(result['passed'])
        self.assertEqual(result['humanAcceptance'],'not_performed')

    def test_a_nonexistent_field_or_an_unrelated_unchanged_number_cannot_replace_the_requested_parameter(self):
        self.after['visualObjects'][0]['semanticValues']['weights'][0]=.6
        self.review['numericChecks'][0]['afterPath']=['unknown']
        with self.assertRaisesRegex(ValueError,'不存在'):validate_intent_review(self.review,self.before,self.after,self.request,'parameter')
        self.review['numericChecks'][0].update(beforePath=['weights',1],afterPath=['weights',1])
        result=validate_intent_review(self.review,self.before,self.after,self.request,'parameter')
        self.assertFalse(result['passed'])
        self.assertIn('真正改变',result['issues'][0]['message'])

    def test_another_instruction_cannot_be_graded_in_place_of_the_actual_owner_request(self):
        self.review['reviewedInstruction']='a different fixture instruction'
        with self.assertRaisesRegex(ValueError,'实际修改要求'):
            validate_intent_review(self.review,self.before,self.after,self.request,'parameter')

    def test_manual_script_preservation_is_checked_directly_even_after_a_model_pass(self):
        self.after['visualObjects'][0]['semanticValues']['weights'][0]=1
        self.request['pageContent']={'script_text':'用户要求保留的实际讲稿。'}
        self.after['script_text']='模型自行改写了这份讲稿。'
        result=validate_intent_review(self.review,self.before,self.after,self.request,'parameter')
        self.assertFalse(result['passed'])
        self.assertTrue(any(issue['location']=='script_text'for issue in result['issues']))

    def test_a_small_requested_parameter_is_not_treated_as_zero(self):
        self.request['instruction']='将 fixture-O01 的第一个权重从0.5改为0.0000000001。'
        self.review['reviewedInstruction']=self.request['instruction']
        self.after['visualObjects'][0]['semanticValues']['weights'][0]=0
        self.review['numericChecks'][0]['requestedAfter']=1e-10
        result=validate_intent_review(self.review,self.before,self.after,self.request,'parameter')
        self.assertFalse(result['passed'])
