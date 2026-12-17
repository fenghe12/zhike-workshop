"""Actual review-protocol regressions; these fixtures do not approve a course."""
import unittest

from app.mooc_outline_review import inspect_outline_calculation


class OutlineMathReviewChecks(unittest.TestCase):
    def test_unknown_prediction_and_label_are_not_a_demonstrated_numeric_error(self):
        with self.assertRaisesRegex(ValueError, '缺少实际变量条件'):
            inspect_outline_calculation({'left': 'y-yhat', 'right': '550-540'})

    def test_given_prediction_and_label_can_be_verified_with_their_actual_values(self):
        result = inspect_outline_calculation({'left': 'y-yhat', 'right': '10',
            'bindings': {'y': 550, 'yhat': 540}})
        self.assertTrue(result['passed'])

    def test_an_actual_incorrect_numeric_example_still_fails(self):
        result = inspect_outline_calculation({'left': '500+5*(120-100)', 'right': '550'})
        self.assertFalse(result['passed'])
        self.assertEqual(result['difference'], '50')
