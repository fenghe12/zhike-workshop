"""Course-context and HTTP behavior checks using explicit model fixtures."""
import copy
import json
import os
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib import request, error
from unittest.mock import Mock, patch

from app.account_policy import POLICY_VERSION
from app.config import Settings
from app.full_pipeline import StageContentReady
from app.mooc_manim import validate_scene, align_to_speech, preview_timing, scene_source
from app.mooc_plan import validate_plan, lesson_context, validate_coverage, canonical_concept
from app.mooc_scope import inspect_scope
from app.mooc_narrative import validate_narrative
from app.server import SmartCourseApplication, make_handler


def plan_fixture():
    return {'title': '神经网络入门', 'audience': '大一学生', 'language': 'zh-CN',
            'requirements': '保留数值与计算过程', 'prerequisites': [],
            'glossary': [{'term': '权重', 'definition': '输入的贡献系数', 'symbol': 'w'}],
            'lessons': [
                {'id': 'L01', 'title': '特征与权重', 'objective': '解释特征与权重', 'minutes': 5,
                 'dependsOn': [], 'introduces': ['特征', '权重'], 'uses': [], 'examples': ['加权求和']},
                {'id': 'L02', 'title': '参数学习', 'objective': '解释误差与参数更新', 'minutes': 5,
                 'dependsOn': ['L01'], 'introduces': ['误差'], 'uses': ['特征', '权重'], 'examples': ['梯度下降']}]}


def scene_fixture(kind='weighted_sum'):
    ids = ['curve', 'initial', 'update1', 'update2'] if kind == 'gradient_descent' else (
        ['inputs', 'products', 'sum', 'change'] if kind == 'parameter_change' else ['inputs', 'products', 'sum'])
    return {'kind': kind, 'title': '教学过程',
            'parameters': {'initial': 0, 'center': 3, 'rate': .2} if kind == 'gradient_descent' else
                          {'inputs': [2, 3], 'weights': [.5, 1], 'bias': 1, 'weightTo': 1},
            'steps': [{'id': name, 'cue': name} for name in ids]}


class CourseContextTests(unittest.TestCase):
    def test_explicit_english_annotation_maps_to_existing_canonical_name(self):
        self.assertEqual(canonical_concept('权重 (Weight)', {'权重'}), '权重')
        self.assertEqual(canonical_concept('权重（Weight）', {'权重'}), '权重')
        with self.assertRaises(ValueError):canonical_concept('误差 (Error)', {'权重'})

    def test_current_context_does_not_copy_other_lecture_requirements(self):
        raw=plan_fixture();raw['requirements']='第1讲解释权重，第2讲解释误差'
        raw['globalRequirements']=['保留计算步骤']
        raw['glossary'].append({'term':'误差','definition':'预测与目标的差异'})
        plan=validate_plan(raw)
        context=lesson_context(plan,'L01',{},1)
        self.assertEqual(context['courseRequirements'],'保留计算步骤')
        self.assertEqual([g['term'] for g in context['glossary']],['权重'])
        self.assertIn('误差',context['reservedFutureConcepts'])
        report=inspect_scope({'pages':[{'page_id':1,'title':'误差的计算','key_points':['详细解释误差']}]},context)
        self.assertFalse(report['passed'])
        preview=inspect_scope({'pages':[{'page_id':1,'title':'下一讲预告','key_points':['下一讲介绍误差']}]},context)
        self.assertTrue(preview['passed'])

    def test_annotated_glossary_retains_shared_symbol_in_current_context(self):
        raw = plan_fixture()
        raw['glossary'][0]['term'] = '权重 (Weight)'
        context = lesson_context(validate_plan(raw), 'L01', {}, 1)
        self.assertEqual(context['glossary'][0]['term'], '权重')
        self.assertEqual(context['glossary'][0]['symbol'], 'w')

    def test_animation_uses_output_symbol_from_shared_formula(self):
        context = {'planRevision': 1, 'lesson': {'minutes': 1, 'introduces': ['加权求和'], 'uses': []},
            'glossary': [{'term': '加权求和', 'definition': '输入乘以权重后相加', 'symbol': 'z = sum(x*w)+b'}]}
        source = [{'page_id': 1, 'title': '加权求和', 'key_points': []}]
        result = validate_narrative({'pages': [{'page_id': 1, 'kind': 'manim', 'purpose': '计算输出',
            'script_text': 'inputs products sum', 'concepts': ['加权求和'], 'scene': scene_fixture()}],
            'summary': '显式固定测试文本', 'conceptReferences': [{'concept': '加权求和', 'page': 1, 'quote': '加权求和'}]},
            source, context)
        self.assertEqual(result['pages'][0]['scene']['parameters']['outputSymbol'], 'z')

    def test_planned_concepts_are_not_treated_as_already_generated(self):
        plan = validate_plan(plan_fixture(), 2)
        with self.assertRaisesRegex(ValueError, '等待前置'):
            lesson_context(plan, 'L02', {}, 1)
        with self.assertRaisesRegex(ValueError, '尚未实际覆盖'):
            lesson_context(plan, 'L02', {'L01': {'coveredConcepts': ['特征']}}, 1)
        context = lesson_context(plan, 'L02', {'L01': {'coveredConcepts': ['特征', '权重'],
                          'summary': '实际讲稿解释了两个概念', 'conceptReferences': []}}, 1)
        self.assertEqual(context['previousLessons'][0]['coveredConcepts'], ['特征', '权重'])
        self.assertEqual(context['planRevision'], 1)

    def test_invalid_dependencies_duplicate_introductions_and_sources_are_rejected(self):
        for field, value in [('dependsOn', []), ('introduces', ['特征'])]:
            plan = plan_fixture();plan['lessons'][1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):validate_plan(plan)
        plan = plan_fixture();plan['lessons'][0]['sourceIds'] = ['invented-book']
        with self.assertRaises(ValueError):validate_plan(plan)

    def test_coverage_quotes_must_exist_on_the_actual_page(self):
        plan = validate_plan(plan_fixture())
        pages = [{'page_id': 1, 'title': '特征', 'script_text': '特征作为输入，权重表示其贡献。'}]
        value = {'summary': '解释了特征和权重', 'conceptReferences': [
            {'concept': c, 'page': 1, 'quote': pages[0]['script_text']} for c in ['特征', '权重']]}
        self.assertEqual(validate_coverage(value, pages, plan['lessons'][0])['teacherAcceptance'], 'pending')
        value['conceptReferences'][0]['quote'] = '原文不存在的句子'
        with self.assertRaises(ValueError):validate_coverage(value, pages, plan['lessons'][0])

    def test_numerical_parameters_compute_reference_results(self):
        actual = validate_scene(scene_fixture('parameter_change'))['expected']
        self.assertEqual((actual['products'], actual['output'], actual['updatedOutput']), ([1, 3], 5, 6))
        states = validate_scene(scene_fixture('gradient_descent'))['expected']['states']
        self.assertAlmostEqual(states[1]['parameter'], 1.2)
        self.assertAlmostEqual(states[1]['loss'], 3.24)
        self.assertAlmostEqual(states[2]['parameter'], 1.92)
        self.assertAlmostEqual(states[2]['loss'], 1.1664)

    def test_single_update_page_does_not_animate_an_extra_update(self):
        scene = scene_fixture('gradient_descent')
        scene['parameters'].update(initial=1.2, iterations=1)
        scene['steps'].pop()
        actual = validate_scene(scene)
        self.assertEqual(len(actual['expected']['states']), 2)
        self.assertAlmostEqual(actual['expected']['states'][-1]['parameter'], 1.92)
        self.assertAlmostEqual(actual['expected']['states'][-1]['loss'], 1.1664)
        compile(scene_source(scene, preview_timing(scene)), '<single-update-fixture>', 'exec')

    def test_generated_manim_source_is_portable_and_compiles(self):
        for kind in ['weighted_sum', 'parameter_change', 'gradient_descent']:
            scene = scene_fixture(kind)
            source = scene_source(scene, preview_timing(scene))
            compile(source, '<test-generated-scene>', 'exec')
            self.assertIn('class TeachingScene', source)
            self.assertNotIn('from app.', source)

    def test_actual_sentence_times_are_preserved_and_missing_cues_fail(self):
        scene = scene_fixture()
        sentences = [{'text': name, 'start': index*2+.2, 'end': index*2+1.5}
                     for index, name in enumerate(['inputs', 'products', 'sum'])]
        timing = align_to_speech(scene, 7, sentences)
        self.assertEqual([s['start'] for s in timing['steps']], [.2, 2.2, 4.2])
        self.assertEqual(timing['acceptance'], 'not_measured_from_final_video')
        scene['steps'][1]['cue'] = 'nonexistent cue'
        with self.assertRaises(ValueError):align_to_speech(scene, 7, sentences)


class MoocHTTPTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])
        root = Path(self.directory.name)
        self.app = SmartCourseApplication(Settings(root/'app', root/'artifacts', 'http://127.0.0.1:1',
                                'fixture-model', '', '127.0.0.1', 0))
        consent = {'version': POLICY_VERSION, 'termsAccepted': True, 'privacyAccepted': True}
        self.users = {name: self.app.store.register('mooc-test-'+name, 'fixture-password', name, policy_consent=consent)
                      for name in ['owner', 'other']}
        self.app.pipeline_runner.gateway.respond_json = Mock(return_value=plan_fixture())
        # This suite isolates ownership, HTTP and archive behavior. Real source
        # retrieval and complete-course acceptance are exercised separately.
        self.source_patch=patch('app.mooc_courses.discover_and_refine_sources',
            side_effect=lambda plan,supplied,gateway,directory:(plan,supplied))
        self.source_patch.start()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(self.app))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True);self.thread.start()
        self.base = 'http://127.0.0.1:'+str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
        self.app.task_queue.close();self.directory.cleanup()
        self.source_patch.stop()

    def call(self, path, body=None, user='owner'):
        headers = {'Content-Type': 'application/json'}
        if user:headers['Authorization'] = 'Bearer '+self.users[user]['accessToken']
        req = request.Request(self.base+path, headers=headers,
                              data=json.dumps(body).encode() if body is not None else None)
        try:
            with request.build_opener(request.ProxyHandler({})).open(req, timeout=10) as response:
                return response.status, json.load(response)
        except error.HTTPError as exc:return exc.code, json.load(exc)

    def create(self):
        status, value = self.call('/v1/mooc/courses', {'request': '生成2讲神经网络课程', 'options': {'pagesPerLesson': 6}})
        self.assertEqual(status, 200, value)
        return value

    def test_creation_requires_authentication_and_preserves_owner_scope(self):
        self.assertEqual(self.call('/v1/mooc/courses', user=None)[0], 401)
        row = self.create()
        self.assertEqual(len(row['lessons']), 2)
        self.assertEqual((row['contentCount'], row['completedCount']), (0, 0))
        self.assertEqual(self.call('/v1/mooc/courses/'+row['id'], user='other')[0], 403)
        path = self.app.mooc.folder(row['id'])/'private.json';path.write_text('{}')
        self.assertEqual(self.call('/artifacts/mooc/'+row['id']+'/private.json', user='other')[0], 403)
        self.assertEqual(self.call('/v1/mooc/courses', user='other')[1], [])

    def test_explicit_lecture_count_is_checked_against_model_output(self):
        status, value = self.call('/v1/mooc/courses', {'request': '生成8讲课程'})
        self.assertEqual(status, 400, value)
        records = list(self.app.mooc.records().values())
        self.assertEqual((len(records), records[0]['status'], records[0]['lessons']), (1, 'failed', []))

    def test_plan_revision_conflicts_and_export_of_incomplete_courses(self):
        row = self.create();path = '/v1/mooc/courses/'+row['id']
        self.assertEqual(self.call(path+'/plan', {'revision': 0, 'plan': row['plan']})[0], 400)
        status, updated = self.call(path+'/plan', {'revision': 1, 'plan': row['plan']})
        self.assertEqual((status, updated['revision']), (200, 2))
        self.assertEqual(self.call(path+'/export', {})[0], 400)

    @patch('app.mooc_courses.require_lecture_acceptance')
    def test_whole_course_worker_transfers_actual_content_to_next_lecture(self,fixture_acceptance):
        row = self.create();contexts = []
        def execute(task_id, start_stage=1, asynchronous=False):
            task = self.app.get_task(task_id);context = task['inputs']['moocContext'];contexts.append(context)
            root = self.app.studio.root(task_id)/'s1/mooc';root.mkdir(parents=True)
            (root/'narrative.json').write_text(json.dumps({'summary': 'fixture narration, not model inference',
                'coveredConcepts': context['lesson']['introduces'], 'conceptReferences': [], 'reviewMode': 'test_fixture'}))
            self.app.mutate_task(task_id, lambda t, d:t.update(status='content_ready'))
            return self.app.get_task(task_id)
        self.app.execute_task = Mock(side_effect=execute)
        status, response = self.call('/v1/mooc/courses/'+row['id']+'/launch', {'phase': 'content'})
        self.assertEqual(status, 200, response)
        for _ in range(100):
            result = self.app.mooc.course(row['id'], self.users['owner']['user']['id'])
            if result['status'] != 'running':break
            time.sleep(.01)
        self.assertEqual(result['status'], 'content_ready', result)
        self.assertEqual(len(contexts), 2)
        self.assertEqual(contexts[1]['previousLessons'][0]['coveredConcepts'], ['特征', '权重'])
        self.assertEqual(result['teacherAcceptance'], 'pending')

    def test_background_planning_is_visible_before_model_reply(self):
        entered, release = threading.Event(), threading.Event()
        def respond(*args, **kwargs):
            entered.set();release.wait(3);return plan_fixture()
        self.app.pipeline_runner.gateway.respond_json = Mock(side_effect=respond)
        try:
            status, course = self.call('/v1/mooc/courses', {'request': '生成2讲课程', 'background': True})
            self.assertEqual((status, course['status'], course['lessons']), (200, 'planning', []))
            self.assertTrue(entered.wait(1))
            self.assertEqual(self.call('/v1/mooc/courses/'+course['id'])[1]['status'], 'planning')
            self.assertEqual(self.call('/v1/mooc/courses/'+course['id']+'/launch', {'phase': 'all'})[0], 400)
            self.assertEqual(self.call('/v1/mooc/courses/'+course['id']+'/export', {})[0], 400)
        finally:release.set()
        for _ in range(100):
            row = self.app.mooc.course(course['id'], self.users['owner']['user']['id'])
            if row['status'] != 'planning':break
            time.sleep(.01)
        self.assertEqual(row['status'], 'planned')

    def test_unreviewed_generated_content_cannot_feed_the_next_lecture(self):
        course=self.create();calls=[]
        def generated_without_review(task_id,start_stage=1,asynchronous=False):
            calls.append(task_id);task=self.app.get_task(task_id)
            folder=self.app.studio.root(task_id)/'s1/mooc';folder.mkdir(parents=True)
            (folder/'narrative.json').write_text(json.dumps({'revision':0,'summary':'explicit unreviewed fixture',
                'pages':[],'coveredConcepts':task['inputs']['moocContext']['lesson']['introduces'],'conceptReferences':[]}))
            self.app.mutate_task(task_id,lambda value,data:value.update(status='content_ready'))
            return self.app.get_task(task_id)
        self.app.execute_task=Mock(side_effect=generated_without_review)
        self.app.mooc._work(course['id'],self.users['owner']['user']['id'],'content')
        result=self.app.mooc.course(course['id'],self.users['owner']['user']['id'])
        self.assertEqual(len(calls),1)
        self.assertEqual(result['status'],'waiting_review')
        self.assertFalse(any(row.get('content') for row in result['lessons']))

    def test_plan_edit_preserves_unrelated_generated_lecture(self):
        course = self.create();owner = self.users['owner']['user']['id']
        task_ids = []
        for spec in course['plan']['lessons']:
            task = self.app.add_task({'name': spec['title'], 'mode': 'topic',
                'inputs': {'topic': spec['title']}, 'targetLanguages': ['zh-CN'], 'autoExecute': False}, owner)
            task_ids.append(task['id'])
        def attach(row):
            for lesson, task_id in zip(row['lessons'], task_ids):
                lesson.update(taskId=task_id, status='content_ready', content={'coveredConcepts': []})
        self.app.mooc.update(course['id'], attach)
        plan = copy.deepcopy(course['plan']);plan['lessons'][1]['minutes'] = 8
        status, result = self.call('/v1/mooc/courses/'+course['id']+'/plan', {'revision': 1, 'plan': plan})
        self.assertEqual(status, 200, result)
        self.assertEqual(result['affectedLessons'], ['L02'])
        self.assertEqual(result['lessons'][0]['taskId'], task_ids[0])
        self.assertEqual(result['lessons'][1]['taskId'],task_ids[1])
        self.assertEqual(result['lessons'][1]['status'],'waiting_reference_review')
        self.assertEqual(result['history'][0]['lessons'][1]['taskId'], task_ids[1])

    def test_shared_definition_edit_updates_its_dependent_lectures(self):
        course = self.create();plan = copy.deepcopy(course['plan'])
        plan['glossary'][0]['definition'] = '输入参与加权求和时所乘的系数'
        status, result = self.call('/v1/mooc/courses/'+course['id']+'/plan', {'revision': 1, 'plan': plan})
        self.assertEqual(status, 200, result)
        self.assertEqual(result['affectedLessons'], ['L01', 'L02'])

    def test_preview_from_previous_mathematical_parameters_is_not_shown(self):
        course = self.create();owner = self.users['owner']['user']['id']
        task = self.app.add_task({'name': '固定动画检查', 'mode': 'topic', 'inputs': {'topic': '加权求和'},
            'targetLanguages': ['zh-CN'], 'autoExecute': False}, owner)
        root = self.app.studio.root(task['id'])/'s1/mooc'
        preview = root/'previews/page-001';preview.mkdir(parents=True)
        scene = scene_fixture()
        (root/'narrative.json').write_text(json.dumps({'pages': [{'page_id': 1, 'kind': 'manim', 'scene': scene}]}))
        (preview/'scene.json').write_text(json.dumps(scene))
        (preview/'result.json').write_text(json.dumps({'status': 'rendered', 'scene': str(preview/'scene.json'),
            'video': str(preview/'video.mp4'), 'source': str(preview/'teaching_scene.py')}))
        self.app.mooc._lesson_update(course['id'], 'L01', taskId=task['id'])
        self.assertEqual(len(self.app.mooc.detail(course['id'], owner)['lessons'][0]['previews']), 1)
        scene['parameters']['weights'][0] = 1
        (root/'narrative.json').write_text(json.dumps({'pages': [{'page_id': 1, 'kind': 'manim', 'scene': scene}]}))
        self.assertEqual(self.app.mooc.detail(course['id'], owner)['lessons'][0]['previews'], [])

    @patch('app.mooc_courses.require_lecture_acceptance')
    @patch('app.mooc_courses.require_course_acceptance')
    @patch('app.mooc_delivery.inspect_extracted_archive',return_value={'method':'explicit_archive_protocol_fixture_not_actual_media_review'})
    def test_export_has_all_lecture_files_and_preserves_previous_archive(self,fixture_archive_open,fixture_course_acceptance,fixture_lecture_acceptance):
        from app.mooc_acceptance import pending_report
        fixture_course_acceptance.side_effect=lambda folder,course,**options:pending_report(course['id'],course['revision'])
        course = self.create();owner = self.users['owner']['user']['id']
        course_folder=self.app.mooc.folder(course['id']);course_folder.mkdir(parents=True,exist_ok=True)
        for name in ('selected-sync-points.json','actual-ten-point-sync-review.json','actual-complete-review-scope.json'):
            (course_folder/name).write_text(json.dumps({'scope':'explicit_archive_protocol_fixture_not_actual_course_acceptance'}))
        for spec in course['plan']['lessons']:
            task = self.app.add_task({'name': spec['title'], 'mode': 'topic', 'inputs': {'topic': spec['title']},
                'targetLanguages': ['zh-CN'], 'autoExecute': False}, owner)
            root = self.app.studio.root(task['id']);delivery = root/'delivery/zh-CN';delivery.mkdir(parents=True)
            outputs = {}
            for key, name in [('video', 'course.mp4'), ('coursePptx', 'course.pptx'),
                              ('lectureScript', 'lecture.txt'), ('srt', 'subtitles.srt')]:
                path = delivery/name;path.write_bytes(b'explicit archive fixture, not actual media')
                outputs[key] = self.app.pipeline_runner._url(path)
            animation = root/'s1/mooc';animation.mkdir(parents=True)
            (animation/'teaching_scene.py').write_text('# explicit archive fixture')
            requests = animation/'model-requests';requests.mkdir();(requests/'response.json').write_text('{}')
            audio=delivery/'audio.wav';audio.write_bytes(b'explicit archive fixture, not actual audio')
            self.app.mutate_task(task['id'], lambda t,d:t.update(status='completed', outputs={
                's5': {'languages': {'zh-CN': outputs}},'s3':{'languages':{'zh-CN':{'fullAudio':self.app.pipeline_runner._url(audio)}}}}))
            self.app.mooc._lesson_update(course['id'], spec['id'], taskId=task['id'], status='completed', content={'summary': 'fixture'})
        path = '/v1/mooc/courses/'+course['id']
        status, first = self.call(path+'/export', {})
        self.assertEqual(status, 200, first)
        first_file = self.app.settings.artifact_root/first['download'].removeprefix('/artifacts/')
        with zipfile.ZipFile(first_file) as archive:
            names = set(archive.namelist())
            for spec in course['plan']['lessons']:
                for name in ['course.mp4', 'course.pptx', 'lecture.txt', 'subtitles.srt','audio.wav']:
                    self.assertIn(spec['id']+'/zh-CN/'+name, names)
            self.assertTrue(any(n.endswith('teaching_scene.py') for n in names))
            self.assertIn('course-records/course-version-history.json',names)
            self.assertIn('course-records/checks-before-archive.json',names)
            self.assertFalse(any('model-requests' in n for n in names))
        self.assertEqual(self.call(first['download'], user='other')[0], 403)
        status, updated = self.call(path+'/plan', {'revision': 1, 'plan': course['plan']})
        self.assertEqual(status, 200, updated)
        self.assertNotIn('export', updated)
        self.assertEqual(updated['exportHistory'][-1]['download'], first['download'])
        status, second = self.call(path+'/export', {})
        self.assertEqual(status, 200, second)
        self.assertNotEqual(first['download'], second['download'])
        self.assertTrue(first_file.is_file())

    def test_page_revision_reuses_unchanged_context_and_invalidates_changed_math(self):
        from pptx import Presentation
        course = self.create();owner = self.users['owner']['user']['id'];tasks = []
        for spec in course['plan']['lessons']:
            task = self.app.add_task({'name': spec['title'], 'mode': 'topic',
                'inputs': {'topic': spec['title']}, 'targetLanguages': ['zh-CN'], 'autoExecute': False}, owner)
            tasks.append(task)
            self.app.mooc._lesson_update(course['id'], spec['id'], taskId=task['id'],
                status='content_ready', content={'summary': '固定测试摘要'})
        task = tasks[0];root = self.app.studio.root(task['id'])
        context = lesson_context(course['plan'], 'L01', {}, 1)
        self.app.mutate_task(task['id'], lambda t,d:t['inputs'].update(moocContext=context))
        source = {'pages': [{'page_id': 1, 'title': '特征与权重', 'key_points': [],
            'script_text': '特征代表输入。权重是对应的乘法系数。inputs products sum'}]}
        narrative = validate_narrative({'pages': [{'page_id': 1, 'kind': 'manim', 'purpose': '固定页面检查',
            'script_text': source['pages'][0]['script_text'], 'concepts': ['特征', '权重'], 'scene': scene_fixture()}],
            'summary': '固定摘要：说明特征与权重', 'conceptReferences': [
                {'concept': '特征', 'page': 1, 'quote': '特征代表输入'},
                {'concept': '权重', 'page': 1, 'quote': '权重是对应的乘法系数'}]}, source['pages'], context)
        folder = root/'s1/mooc';folder.mkdir(parents=True)
        (folder/'narrative.json').write_text(json.dumps(narrative))
        (root/'s1/course_structure.json').write_text(json.dumps(source))
        deck = Presentation();deck.slides.add_slide(deck.slide_layouts[1]);deck.save(root/'s1/generated.pptx')
        self.app.pipeline_runner.gateway.respond_json.reset_mock()
        path = '/v1/mooc/courses/'+course['id']+'/page'
        scene = scene_fixture();scene['parameters']['outputSymbol'] = 'z'
        status, changed = self.call(path, {'lessonId': 'L01', 'page': 1, 'revision': 0,
            'contentSummary': narrative['summary'], 'pageContent': {'scene': scene,
                'script_text': source['pages'][0]['script_text']+' 保留已有定义并增加一句说明。'}})
        self.assertEqual(status, 200, changed)
        self.assertEqual(changed['affectedLessons'], [])
        self.app.pipeline_runner.gateway.respond_json.assert_not_called()
        self.assertEqual(self.app.mooc.course(course['id'], owner)['lessons'][1]['taskId'], tasks[1]['id'])
        self.assertTrue((folder/'versions/1/before.json').is_file())
        scene['parameters']['weights'][0] = 1
        status, changed = self.call(path, {'lessonId': 'L01', 'page': 1, 'revision': 1,
            'contentSummary': narrative['summary'], 'pageContent': {'scene': scene}})
        self.assertEqual(status, 200, changed)
        self.assertEqual(changed['affectedLessons'], ['L02'])
        self.assertIsNone(self.app.mooc.course(course['id'], owner)['lessons'][1]['taskId'])


if __name__ == '__main__':unittest.main()
