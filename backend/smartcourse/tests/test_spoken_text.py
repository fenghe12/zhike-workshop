import unittest
from app.narration import validate_spoken_text,normalize_generated_spoken_aliases


class SpokenTextTests(unittest.TestCase):
    def test_generated_alias_uses_its_declared_spoken_name_and_retains_numbers(self):
        text='输出预测 y_hat 属于类别三。y_hat 为三，不表示三比四接近。'
        glossary=[{'term':'输出预测','symbol':'ŷ','aliases':['输出预测 (y_hat)']}]
        spoken,changes=normalize_generated_spoken_aliases(text,glossary)
        self.assertEqual(spoken,'输出预测 属于类别三。输出预测 为三，不表示三比四接近。')
        self.assertEqual(changes[0]['occurrences'],2)
        self.assertTrue(changes[0]['allSpokenNumbersPreserved'])
        self.assertEqual(validate_spoken_text(spoken),spoken)

    def test_unknown_ambiguous_and_number_losing_aliases_remain_rejected(self):
        for text,glossary in [
            ('结果 y_hat 为三。',[]),
            ('结果 y_hat 为三。',[{'term':'输出预测','aliases':['y_hat']},{'term':'真实标签','aliases':['y_hat']}]),
            ('权重 w_1 为零点五。',[{'term':'权重','aliases':['w_1']}])]:
            spoken,changes=normalize_generated_spoken_aliases(text,glossary)
            self.assertEqual(spoken,text);self.assertEqual(changes,[])
            with self.assertRaises(ValueError):validate_spoken_text(spoken)

    def test_rejected_identifier_is_located_without_accepting_its_formula_source(self):
        import json
        text='输出预测 y_hat 表示模型的结果。'
        with self.assertRaises(ValueError)as caught:validate_spoken_text(text)
        detail=json.loads(str(caught.exception).split('：',1)[1])
        self.assertEqual(detail['path'],['script_text'])
        fragment=detail['actualInvalidFragments'][0]
        self.assertEqual(fragment['text'],'y_hat')
        self.assertEqual(text[fragment['start']:fragment['end']],'y_hat')
        self.assertEqual(validate_spoken_text('输出预测表示模型的结果。'),'输出预测表示模型的结果。')

    def test_plain_korean_is_accepted(self):
        text = '입력과 가중치를 곱한 뒤 편향을 더합니다.'
        self.assertEqual(validate_spoken_text(text), text)

    def test_formatting_and_formula_source_are_rejected(self):
        for text in ['**강조**', '$x_i$', r'\sum x', '```json', '<tool_call>', 'x_i', 'net = 2', 'net ≥ 0', '']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                validate_spoken_text(text)
