"""Explicit coverage fixtures; these are not actual video or course approval."""
import copy
import unittest

from app.mooc_video_frames import select_required_visual_states,require_visual_state_coverage


class RequiredVisualStateChecks(unittest.TestCase):
    def setUp(self):
        self.coverage={'decodedFrames':120,'fps':30,'allFramesDecoded':True,'allVisualGroupsReviewed':False,
            'visualGroups':12,'frames':[{'id':'g'+str(i),'startFrame':i*10,'endFrame':i*10+9,'time':i/3,'image':'explicit fixture'}for i in range(12)],
            'meaningfulChanges':[{'frameNumber':100,'time':100/30}],'blackFrames':[100,101]}
        self.page={'unitId':'fixture-unit','sentences':[{'id':'s1'},{'id':'s2'}],'actions':[{'id':'a1'}]}
        self.alignment={'sentences':[{'id':'s1','start':0,'end':1.4},{'id':'s2','start':1.4,'end':4}]}
        self.execution={'events':[{'id':'a1','actualStart':1,'actualEnd':2}]}

    def observed(self):
        result,frames=select_required_visual_states(self.coverage,self.page,self.alignment,self.execution)
        result.update(allRequiredVisualStatesReviewed=True,reviewedTargetIds=[row['id']for row in result['requiredVisualStateTargets']])
        return result

    def test_every_sentence_action_state_and_detected_anomaly_has_an_actual_frame(self):
        result=self.observed();require_visual_state_coverage(result)
        self.assertEqual(result['expectedAnomalyIds'],['g10'])
        self.assertEqual({row['contentId']for row in result['requiredVisualStateTargets']if row['kind']=='sentence'},{'s1','s2'})
        self.assertFalse(result['allVisualGroupsReviewed'])

    def test_removing_a_middle_state_cannot_approve_the_remaining_frames(self):
        result=self.observed();result['requiredVisualStateTargets']=[row for row in result['requiredVisualStateTargets']if row['id']!='action:a1:middle']
        result['reviewedTargetIds']=[row['id']for row in result['requiredVisualStateTargets']]
        with self.assertRaises(ValueError):require_visual_state_coverage(result)

    def test_missing_actual_action_execution_is_rejected(self):
        with self.assertRaises(ValueError):select_required_visual_states(self.coverage,self.page,self.alignment,{'events':[]})
