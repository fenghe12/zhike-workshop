"""Measured timing context controls only; no actual media is approved here."""
import unittest
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from app.mooc_review import actual_frame_action_context,animation_frame_response_schema


class FrameActionTimingChecks(unittest.TestCase):
    def setUp(self):
        self.scene={'steps':[{'id':'a1','before':'course title','after':'input and model'},
                             {'id':'a2','before':'input and model','after':'prediction and reference'}]}
        self.execution={'events':[{'id':'a1','actualStart':2.,'actualEnd':3.},
                                  {'id':'a2','actualStart':7.,'actualEnd':8.}]}

    def test_title_before_the_first_action_does_not_require_future_objects(self):
        value=actual_frame_action_context(self.scene,self.execution,0.)
        self.assertEqual(value['lastSettledStoryboardState'],'course title')
        self.assertEqual(value['completedActions'],[])
        self.assertEqual(value['inProgressActions'],[])
        self.assertEqual([row['id']for row in value['notStartedActions']],['a1','a2'])
        self.assertEqual(value['judgement'],'pending_independent_actual_image_inspection')

    def test_exact_start_and_midpoint_remain_transitions_until_actual_end(self):
        start=actual_frame_action_context(self.scene,self.execution,2.)
        middle=actual_frame_action_context(self.scene,self.execution,2.5)
        self.assertEqual(start['inProgressActions'][0]['progressFraction'],0.)
        self.assertEqual(middle['inProgressActions'][0]['progressFraction'],.5)
        self.assertEqual(middle['lastSettledStoryboardState'],'course title')
        self.assertEqual(middle['inProgressActions'][0]['after'],'input and model')

    def test_settled_frames_and_later_action_use_the_actual_recorded_boundaries(self):
        between=actual_frame_action_context(self.scene,self.execution,3.)
        during=actual_frame_action_context(self.scene,self.execution,7.5)
        after=actual_frame_action_context(self.scene,self.execution,8.)
        self.assertEqual(between['lastSettledStoryboardState'],'input and model')
        self.assertEqual(between['inProgressActions'],[])
        self.assertEqual(during['inProgressActions'][0]['id'],'a2')
        self.assertEqual(during['lastSettledStoryboardState'],'input and model')
        self.assertEqual(after['lastSettledStoryboardState'],'prediction and reference')
        self.assertEqual(after['notStartedActions'],[])
        self.assertEqual(after['judgement'],'pending_independent_actual_image_inspection')

    def test_structured_response_keeps_all_frames_and_all_independent_verdicts(self):
        schema=animation_frame_response_schema('real-scene',['f1','f2','f3'])
        self.assertEqual(schema['properties']['sceneId'],{'const':'real-scene'})
        rows=schema['properties']['frameAssessments']
        self.assertEqual((rows['minItems'],rows['maxItems']),(3,3))
        self.assertEqual(rows['items']['properties']['status']['enum'],['passed','failed','uncertain'])

    def test_first_actual_defect_stops_old_version_review_without_claiming_full_coverage(self):
        from app.mooc_review import inspect_animation_frames
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as directory:
            root=Path(directory);frames=[]
            for index in range(6):
                image=root/f'explicit-software-fixture-{index}.png'
                image.write_bytes(b'Explicit software fixture, not a teaching image')
                frames.append({'id':f'f{index}','time':float(index),'image':str(image)})
            execution=root/'execution.json';execution.write_text(json.dumps(self.execution))
            timing=root/'timing.json';timing.write_text(json.dumps({'duration':10,'source':'software-fixture','steps':[]}))
            scene={**self.scene,'sceneId':'software-fixture','objects':[]}
            response={'sceneId':'software-fixture','frameAssessments':[
                {'frameId':f'f{i}','status':'failed'if i==0 else'passed',
                 'observedState':'Explicit software fixture observation','reviewedTargetIds':[],
                 'defects':[{'objectIds':[],'actionId':'a1','visualLayer':'animation_canvas',
                             'message':'Explicit fixture defect','correction':'Correct fixture object'}]if i==0 else[]}
                for i in range(3)]}
            def reply(gateway,prompt,validate,*args,**options):return validate(response)
            with patch('app.mooc_review.checked_json',side_effect=reply)as call:
                result=inspect_animation_frames(scene,{'frames':frames,'renderedTiming':str(execution),
                    'timing':str(timing)}, {},object(),root/'review')
            self.assertEqual(call.call_count,1)
            self.assertEqual(result['status'],'failed')
            self.assertEqual(result['reviewedVisualGroups'],3)
            self.assertEqual(result['totalVisualGroups'],6)
            self.assertEqual(result['unreviewedFrameIds'],['f3','f4','f5'])
