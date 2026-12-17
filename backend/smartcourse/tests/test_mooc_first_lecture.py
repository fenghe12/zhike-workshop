"""Execution and preselection fixtures only; no real lecture acceptance."""
import copy
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from app.mooc_courses import MoocCourses
from app.mooc_final_review import select_first_lecture_sync_points,select_course_sync_points,FIRST_LECTURE_SYNC_POLICY
from app.mooc_lecture_acceptance import LECTURE_SPECIFICATION,FEATURES,require_first_lecture_checks,read_first_lecture_report
from app.mooc_acceptance import AcceptanceError
from app.mooc_media import _stamp
from app.mooc_joint_plan import pending_joint_spoken_observations


class FirstLectureScopeChecks(unittest.TestCase):
    def test_first_parameter_operation_chooses_given_comparison_not_unsupported_price_function(self):
        from app.mooc_operation_run import _first_parameter_comparison_candidates
        unknown={'lessonId':'fixture-L01','page':1,'actualUnit':{'title':'房价预测（回归）',
            'purpose':'两组教学假设，未给模型函数','claims':[]}}
        comparison={'lessonId':'fixture-L01','page':2,'actualUnit':{'title':'预测值与真实标签',
            'purpose':'比较已知参考与给定预测，明确差值','claims':[{'mathStatements':[{
                'left':'550-540','right':'10','location':'actual teaching example, unit 万元'}]}]}}
        self.assertEqual(_first_parameter_comparison_candidates([unknown,comparison]),[comparison])
        self.assertEqual(_first_parameter_comparison_candidates([unknown]),[])
        comparison['actualUnit']['claims'][0]['mathStatements'][0]['right']='11'
        self.assertEqual(_first_parameter_comparison_candidates([comparison]),[])

    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.root=Path(self.temporary.name);self.folder=self.root/'course';self.folder.mkdir()
        self.course={'revision':1,'targetLanguages':['zh-CN'],
            'plan':{'lessons':[{'id':f'L{i:02d}','minutes':15}for i in range(1,9)]},
            'lessons':[{'id':f'L{i:02d}'}for i in range(1,9)]}
        self.roots={}
        for lesson in self.course['lessons']:
            lid=lesson['id'];root=self.root/lid;self.roots[lid]=root
            actions=[{'id':f'{lid}-A{i:02d}','sentenceId':f'{lid}-S{i:02d}','triggerText':'Explicit fixture cue '+str(i),
                'operation':'Explicit fixture change','before':'Fixture before','after':'Fixture after',
                'objectIds':[lid+'-O01']}for i in range(1,13)]
            joint={'contentRevision':0,'pages':[{'page_id':1,'visualKind':'manim','actions':actions,
                'visualObjects':[{'id':lid+'-O01','description':'Explicit selector fixture, not real teaching'}]}]}
            path=root/'s1/mooc/joint-plan.json';path.parent.mkdir(parents=True)
            path.write_text(json.dumps(joint))
            path=root/'mooc-checks/speech/zh-CN/page-001.json';path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'duration':80,'steps':[{'id':action['id'],'start':4+index*5}
                for index,action in enumerate(actions)]}))

    def tearDown(self):self.temporary.cleanup()

    def test_first_lecture_ten_points_do_not_claim_whole_course_pass(self):
        local=select_first_lecture_sync_points(self.folder,self.course,self.roots['L01'])
        global_record=json.loads((self.folder/'selected-sync-points.json').read_text())
        self.assertEqual(len(local['points']),10)
        self.assertEqual(len({point['actionId']for point in local['points']}),10)
        self.assertEqual(global_record['selectionPolicy'],FIRST_LECTURE_SYNC_POLICY)
        self.assertEqual({point['id']for point in global_record['points']},{'sync-01','sync-09','sync-10'})
        self.assertEqual(global_record['wholeCourseAcceptance'],'pending_remaining_seven_lectures')
        self.assertFalse((self.folder/'course-acceptance.json').exists())

    def test_whole_course_keeps_first_preselected_points_after_its_video_exists(self):
        local=select_first_lecture_sync_points(self.folder,self.course,self.roots['L01'])
        video=self.roots['L01']/'runtime/zh-CN/s5_output/final_video.mp4'
        video.parent.mkdir(parents=True);video.write_bytes(b'Explicit selector fixture, not an actual video')
        result=select_course_sync_points(self.folder,self.course,self.roots)
        self.assertEqual(len(result['points']),10)
        self.assertEqual({point['lessonId']for point in result['points']},set(self.roots))
        old={point['id']:point for point in local['points']}
        for point in result['points']:
            if point['lessonId']=='L01':
                self.assertEqual(point['actionId'],old[point['id']]['actionId'])
                self.assertEqual(point['selectionRecordedAt'],old[point['id']]['selectionRecordedAt'])

    def test_new_points_cannot_be_chosen_after_the_first_video(self):
        video=self.roots['L01']/'runtime/zh-CN/s5_output/final_video.mp4'
        video.parent.mkdir(parents=True);video.write_bytes(b'Explicit selector fixture only')
        with self.assertRaisesRegex(ValueError,'事后新选'):
            select_first_lecture_sync_points(self.folder,self.course,self.roots['L01'])

    def test_default_launch_still_runs_the_whole_course_and_first_mode_is_explicit(self):
        app=MoocCourses.__new__(MoocCourses);app._lock=threading.RLock();app._threads={}
        row=copy.deepcopy(self.course);app.course=lambda cid,owner:row
        app.update=lambda cid,fn:fn(row)
        with patch('app.mooc_courses.threading.Thread')as constructor:
            constructor.return_value.is_alive.return_value=False
            app.launch('explicit-fixture-course','fixture-owner',{'phase':'all'})
            self.assertFalse(constructor.call_args.kwargs['args'][-1])
            self.assertEqual(row['executionScope'],'course')
            app.launch('explicit-fixture-course','fixture-owner',{'phase':'all','firstLecture':True})
            self.assertTrue(constructor.call_args.kwargs['args'][-1])
            self.assertEqual(row['executionScope'],'first_lecture')
        with self.assertRaises(ValueError):
            app.launch('explicit-fixture-course','fixture-owner',{'firstLecture':'true'})

    def test_first_report_never_substitutes_for_course_and_rejects_changed_files(self):
        course={**self.course,'id':'explicit-fixture-course'}
        course['lessons'][0]['taskId']='explicit-fixture-task'
        artifact=self.root/'explicit-not-real-teaching.txt';artifact.write_text('Fixture for report version guard only')
        report={'specification':LECTURE_SPECIFICATION,'scope':'first_lecture_only','courseId':course['id'],
            'courseRevision':course['revision'],'lessonId':'L01','taskId':'explicit-fixture-task',
            'features':{key:{'status':'passed','issues':[],'artifacts':[str(artifact)],
                'artifactVersions':{str(artifact):_stamp(artifact)}}for key in FEATURES}}
        require_first_lecture_checks(report,course,include_edits=True,include_delivery=True)
        wrong=copy.deepcopy(report);wrong['scope']='course'
        with self.assertRaises(AcceptanceError):require_first_lecture_checks(wrong,course)
        artifact.write_text('Different fixture content invalidates all previous inspections')
        with self.assertRaises(AcceptanceError):require_first_lecture_checks(report,course)
        (self.folder/'first-lecture-acceptance.json').write_text(json.dumps(report))
        stale=read_first_lecture_report(self.folder,course)
        self.assertFalse(stale['currentVersionValid'])
        self.assertTrue(all(row['status']=='pending'for row in stale['features'].values()))

    def test_export_guard_requires_real_edits_and_delivery_checks(self):
        course={**self.course,'id':'explicit-fixture-course'};course['lessons'][0]['taskId']='explicit-fixture-task'
        artifact=self.root/'guard-fixture.txt';artifact.write_text('Not a course acceptance')
        report={'specification':LECTURE_SPECIFICATION,'scope':'first_lecture_only','courseId':course['id'],
            'courseRevision':1,'lessonId':'L01','taskId':'explicit-fixture-task',
            'features':{key:{'status':'passed'if key not in {'F06','F07'}else'pending','issues':[],
                'artifacts':[str(artifact)],'artifactVersions':{str(artifact):_stamp(artifact)}}for key in FEATURES}}
        require_first_lecture_checks(report,course)
        with self.assertRaises(AcceptanceError):require_first_lecture_checks(report,course,include_edits=True)
        report['features']['F06']['status']='passed'
        require_first_lecture_checks(report,course,include_edits=True)
        with self.assertRaises(AcceptanceError):
            require_first_lecture_checks(report,course,include_edits=True,include_delivery=True)

    def test_saved_joint_plan_cannot_hide_new_actual_spoken_observations(self):
        folder=self.root/'script-drafts/fixture-U01';review=folder/'independent-text-review'
        review.mkdir(parents=True)
        (folder/'actual-input.json').write_text(json.dumps({'currentPage':{'unitId':'fixture-U01'}}))
        observation={'reviewedUnitId':'fixture-U01','reviewer':{'kind':'independent_agent'},
            'issues':[{'criterion':'source_scope','quote':'original wrong assertion','location':'fixture passage',
                'message':'explicit fixture factual issue','correction':'revise actual assertion'}]}
        (review/'external-actual-spoken-review.json').write_text(json.dumps(observation))
        joint={'pages':[{'unitId':'fixture-U01','script_text':'An original wrong assertion in the actual fixture.'}]}
        self.assertEqual(len(pending_joint_spoken_observations(joint,self.root)),1)
        joint['pages'][0]['script_text']='A corrected assertion in the actual fixture.'
        self.assertEqual(pending_joint_spoken_observations(joint,self.root),[])
