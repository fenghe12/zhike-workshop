"""Planning repair tests with explicit non-course fixtures."""
import copy
import unittest
from app.mooc_plan import validate_plan
from app.mooc_plan_repair import apply_plan_edits


def fixture():
    return {'title':'结构检查固定内容','audience':'检查用途','language':'zh-CN','prerequisites':[],
        'glossary':[{'term':'特征 (x)','definition':'输入属性','symbol':'x'},
                    {'term':'模型评估','definition':'检查预测表现','symbol':None}],
        'lessons':[{'id':'L01','title':'输入','objective':'解释输入和评价','minutes':15,
                    'introduces':['特征 (x)'],'uses':[],'dependsOn':[],'examples':[]},
                   {'id':'L02','title':'应用','objective':'沿用输入和评价','minutes':15,
                    'introduces':[],'uses':['特征 (x)','模型评估'],'dependsOn':['L01'],'examples':[]}]}


class PlanRepairTests(unittest.TestCase):
    def test_named_lecture_edit_preserves_existing_concepts_and_duration(self):
        raw=fixture()
        with self.assertRaisesRegex(ValueError,'L02.*模型评估'):validate_plan(raw,2,requested_minutes=15)
        changed=apply_plan_edits(raw,[{'lessonId':'L01','field':'introduces','value':['特征 (x)','模型评估']}])
        result=validate_plan(changed,2,requested_minutes=15)
        self.assertEqual(result['lessons'][0]['introduces'],['特征','模型评估'])
        self.assertEqual(result['glossary'][1]['symbol'],'')
        self.assertEqual([l['minutes'] for l in result['lessons']],[15,15])
        self.assertEqual(raw['lessons'][0]['introduces'],['特征 (x)'])

    def test_repair_cannot_replace_concepts_or_delete_reused_goals(self):
        for edit in [{'lessonId':'L01','field':'introduces','value':['模型评估']},
                     {'lessonId':'L02','field':'uses','value':['特征 (x)']},
                     {'lessonId':'L01','field':'minutes','value':5}]:
            with self.subTest(edit=edit),self.assertRaises(ValueError):apply_plan_edits(fixture(),[edit])

    def test_duplicate_error_identifies_concept_and_lectures(self):
        raw=fixture();raw['lessons'][1]['introduces']=['特征'];raw['lessons'][1]['uses']=[]
        with self.assertRaisesRegex(ValueError,'L02.*特征.*L01'):validate_plan(raw)

    def test_current_introduction_cannot_be_claimed_as_previous_knowledge(self):
        raw=fixture();raw['lessons'][1]['introduces']=['模型评估']
        with self.assertRaisesRegex(ValueError,'L02.*首次介绍.*此前已学.*模型评估'):validate_plan(raw)


if __name__=='__main__':unittest.main()
