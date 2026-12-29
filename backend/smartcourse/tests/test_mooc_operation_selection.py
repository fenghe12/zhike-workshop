"""Selection fixtures only; actual media edits still have to be performed and checked."""
import unittest

from app.mooc_operation_run import _actual_candidates,_first_parameter_comparison_candidates


class OperationSelectionChecks(unittest.TestCase):
    def test_static_given_value_comparison_remains_eligible_after_visual_scope_changes(self):
        page={'page_id':8,'visualKind':'static','title':'预测值与真实标签','purpose':'比较给定金额',
            'claims':[{'id':'fixture-C01','statement':'Explicit given-value fixture',
                'mathStatements':[{'id':'fixture-M01','left':'550-540','right':'10','bindings':{}}]}],
            'visualObjects':[{'id':'fixture-O01','semanticValues':{'prediction':540,'reference':550,'unit':'万元'}}],
            'sentences':[]}
        snapshot={'lessons':{'L01':{'pages':[page]}}}
        candidates=_actual_candidates(snapshot,first_lecture=True)
        self.assertEqual(_first_parameter_comparison_candidates(candidates)[0]['page'],8)

    def test_static_classification_examples_are_available_for_script_edits(self):
        page={'page_id':5,'visualKind':'static','title':'手写数字分类','purpose':'解释离散类别',
            'claims':[],'visualObjects':[{'id':'fixture-O01','semanticValues':{'exampleClass':3}}],'sentences':[]}
        snapshot={'lessons':{'L01':{'pages':[page]}}}
        selected=_actual_candidates(snapshot,first_lecture=True)
        self.assertEqual(selected[0]['actualUnit']['visualKind'],'static')
        self.assertEqual(selected[0]['page'],5)


if __name__=='__main__':unittest.main()
