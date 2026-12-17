"""Owned whole-course jobs using the existing model gateway and task pipeline."""
from __future__ import annotations

from .mooc_execution_scope import course_lesson_ids,execution_scope_for_run,operation_scope_name,snapshot_scope_name

from .authoring_gateway import authoring_gateway

import copy
import fcntl
import json
import os
import re
import shutil
import threading
import uuid
import zipfile
from pathlib import Path

from .account_security import AuthSecurityError
from .agent_request import checked_json
from .config import SUPPORTED_LANGUAGES
from .mooc_plan import planner_prompt, validate_plan, lesson_context, _text
from .mooc_manim import validate_scene, render_scene, visual_spec, write_json
from .mooc_acceptance import (SPECIFICATION, AcceptanceError, pending_report, read_report,
    require_lecture_acceptance, require_course_acceptance, check_record)
from .mooc_sources import discover_and_refine_sources
from .mooc_reference_review import same_own_teaching_context
from .mooc_plan_repair import repair_recorded_plan
from .gateway import extract_json
from .task_model import utc_now


class MoocCourses:
    def __init__(self, app, *, recover_existing=True):
        self.app = app
        self._lock = threading.RLock()
        self._threads = {}
        def recover(data):
            for row in data.get('moocCourses', {}).values():
                if row.get('status') not in {'planning', 'running'} or not row.get('workerPid'):
                    continue
                try:
                    os.kill(row['workerPid'], 0)
                except ProcessLookupError:
                    row.update(status='interrupted', error={'message': '上次执行已中断，可读取已有结果后继续。'})
                except PermissionError:
                    pass
        if recover_existing:
            self.app.store.transact(recover)

    def records(self):
        return self.app.store.snapshot().get('moocCourses', {})

    def course(self, course_id, owner):
        row = self.records().get(course_id)
        if not row or row.get('createdBy') != owner:
            raise AuthSecurityError('当前账号无权访问此整课任务。', 403)
        return row

    def folder(self, course_id):
        if not isinstance(course_id, str) or not re.fullmatch(r'mooc_[a-f0-9]{16}', course_id):
            raise ValueError('整课编号无效。')
        return self.app.settings.artifact_root/'mooc'/course_id

    def update(self, course_id, fn):
        def operation(data):
            row = data.setdefault('moocCourses', {}).get(course_id)
            if row is None:
                raise ValueError('整课任务不存在。')
            result = fn(row)
            row['updatedAt'] = utc_now()
            return copy.deepcopy(row if result is None else result)
        return self.app.store.transact(operation)

    def _sources(self, owner, ids):
        if not isinstance(ids, list) or len(ids) > 5 or any(not isinstance(i, str) for i in ids):
            raise ValueError('参考课程最多选择 5 门。')
        sources = []
        for course_id in dict.fromkeys(ids):
            task = self.app.studio.task(course_id, owner, 'edit')
            for page in self.app.studio.pages(task):
                sources.append({'id': course_id+':'+str(page['page_id']), 'courseId': course_id,
                                'courseName': task['name'], 'page': page['page_id'],
                                'title': page.get('title'), 'keyPoints': page.get('key_points', []),
                                'text': page.get('script_text', '')})
        if ids and not sources:
            raise ValueError('所选参考课程尚无可读取的内容。')
        return sources

    def create(self, owner, payload):
        request = _text(payload.get('request'), 6000, '课程要求')
        options = payload.get('options', {})
        if not isinstance(options, dict):
            raise ValueError('课程设置格式无效。')
        count = options.get('lessonCount')
        if count is None:
            found = re.search(r'(\d{1,2})\s*(?:讲|课时|节课)', request)
            if found:
                count = int(found[1])
        if count is not None and (isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 12):
            raise ValueError('课程讲数须为 1 至 12。')
        minutes=options.get('minutesPerLesson')
        if minutes is None:
            match=re.search(r'每(?:讲|节课|课时|课)\s*(?:约|大约)?\s*(\d+)\s*分钟',request)
            if match:minutes=int(match[1])
        if minutes is not None and (isinstance(minutes,bool) or not isinstance(minutes,int) or not 1<=minutes<=180):
            raise ValueError('每讲目标时长须为 1 至 180 分钟。')
        pages = options.get('pagesPerLesson')
        if pages is not None and (isinstance(pages, bool) or not isinstance(pages, int) or not 1 <= pages <= 30):
            raise ValueError('每讲页数须为 1 至 30。')
        sources = self._sources(owner, payload.get('sourceCourseIds', []))
        course_id = 'mooc_'+uuid.uuid4().hex[:16]
        root = self.folder(course_id)
        languages = payload.get('targetLanguages', [])
        if not isinstance(languages, list) or any(code not in SUPPORTED_LANGUAGES for code in languages):
            raise ValueError('目标语种无效。')
        record = {'id': course_id, 'createdBy': owner, 'createdAt': utc_now(), 'updatedAt': utc_now(),
                  'request': request, 'options': options, 'revision': 1, 'status': 'planning',
                  'workerPid': os.getpid(), 'requestedLessonCount': count,
                  'requestedMinutesPerLesson':minutes,
                  'plan': {'title': request[:120], 'audience': '生成中', 'language': 'zh-CN',
                           'requirements': request, 'glossary': [], 'lessons': []},
                  'pagesPerLesson': pages, 'targetLanguages': list(dict.fromkeys(languages)),
                  'sourceCourseIds': payload.get('sourceCourseIds', []), 'sources': sources,
                  'templateId': payload.get('templateId'), 'lessons': [],
                  'acceptanceProfile': SPECIFICATION,
                  'history': [], 'teacherAcceptance': 'pending'}
        def save(data):
            data.setdefault('moocCourses', {})[course_id] = record
            return record
        self.app.store.transact(save)
        def generate_plan():
            self._generate_plan(course_id,raise_errors=payload.get('background') is not True)
        if payload.get('background') is True:
            thread = threading.Thread(target=generate_plan, daemon=True)
            with self._lock:
                self._threads[course_id] = thread
            thread.start()
        else:
            generate_plan()
        return self.detail(course_id, owner)

    def _generate_plan(self, course_id, *, raise_errors=True):
        row=self.records()[course_id];root=self.folder(course_id)
        owner=row['createdBy'];count=row.get('requestedLessonCount');minutes=row.get('requestedMinutesPerLesson')
        supplied=self._sources(owner,row.get('sourceCourseIds',[]))
        try:
            self.update(course_id,lambda r:r.update(status='planning',workerPid=os.getpid(),error=None))
            gateway=self.app.pipeline_runner.mooc_gateway()
            with self.app.pipeline_runner.resources.acquire('language'):
                raw=row.get('draftPlan')
                if raw is None:
                    for path in sorted((root/'planning').glob('attempt-*/*.json'),key=lambda p:p.stat().st_mtime,reverse=True):
                        try:
                            candidate=extract_json(json.loads(path.read_text()).get('rawText',''))
                            if isinstance(candidate,dict) and candidate.get('lessons'):
                                raw=candidate;break
                        except (ValueError,TypeError):continue
                if raw is None:
                    def received(value):
                        if not isinstance(value,dict) or not isinstance(value.get('lessons'),list) or not value['lessons']:
                            raise ValueError('课程规划必须返回完整的讲次列表。')
                        return value
                    raw=checked_json(authoring_gateway(gateway),planner_prompt(row['request'],row['options'],supplied),received,
                        root/'planning/raw',reasoning_effort='high',max_output_tokens=16000)
                plan=repair_recorded_plan(raw,gateway,root/'planning/structural-repair',
                    count=count,minutes=minutes,source_ids=[s['id'] for s in supplied])
                self.update(course_id,lambda r:r.update(draftPlan=plan,currentStep='读取实际教学材料并检查来源覆盖'))
                plan,source_units=discover_and_refine_sources(plan,supplied,gateway,root/'source-material')
                plan=validate_plan(plan,count,[s['id'] for s in source_units],minutes)
            self.update(course_id,lambda r:r.update(plan=plan,status='planned',sources=source_units,
                targetLanguages=r.get('targetLanguages') or [plan['language']],lessons=[
                    {'id':l['id'],'taskId':None,'status':'planned','content':None} for l in plan['lessons']]))
            write_json(root/'course-plan.json',{'request':row['request'],'revision':row['revision'],'plan':plan})
        except Exception as error:
            self.update(course_id,lambda r:r.update(status='failed',error={'message':str(error)[:2000]}))
            if raise_errors:raise

    def resume_plan(self, course_id, owner):
        row=self.course(course_id,owner)
        if row['plan']['lessons'] or row['status'] in {'planning','running'}:
            raise ValueError('当前课程已有完整方案或仍在执行。')
        thread=threading.Thread(target=self._generate_plan,args=(course_id,),kwargs={'raise_errors':False},daemon=True)
        with self._lock:
            self._threads[course_id]=thread
            self.update(course_id,lambda r:r.update(status='planning',workerPid=os.getpid(),error=None))
            thread.start()
        return self.detail(course_id,owner)

    def save_plan(self, course_id, owner, payload):
        previous = self.course(course_id, owner)
        if previous['status'] in {'planning', 'running', 'preparing'}:
            raise ValueError('整课正在执行，完成当前阶段后可以修改方案。')
        old_review=self.folder(course_id)/'course-acceptance.json'
        if old_review.is_file():
            archive=self.folder(course_id)/'course-review-versions'/f'revision-{previous["revision"]:03d}'
            archive.mkdir(parents=True,exist_ok=True)
            shutil.copy2(old_review,archive/('review-'+str(len(list(archive.glob('review-*.json')))+1)+'.json'))
        plan = validate_plan(payload.get('plan'), source_ids=[s['id'] for s in previous['sources']])
        old_specs = {l['id']: l for l in previous['plan']['lessons']}
        affected = {l['id'] for l in plan['lessons'] if old_specs.get(l['id']) != l}
        if any(plan.get(k) != previous['plan'].get(k) for k in ('audience', 'language', 'requirements', 'globalRequirements', 'prerequisites', 'visualTheme')):
            affected.update(l['id'] for l in plan['lessons'])
        old_terms = {g['term']: g for g in previous['plan']['glossary']}
        new_terms = {g['term']: g for g in plan['glossary']}
        changed_terms = {name for name in old_terms.keys() | new_terms.keys() if old_terms.get(name) != new_terms.get(name)}
        operation=(self._capture_actual_operation(course_id,owner,'definition',previous['lessons'][0]['id'],1,
                    requested_change={'expectedPlan':copy.deepcopy(plan)})
            if changed_terms and previous['lessons'] else None)
        for lesson in plan['lessons']:
            if changed_terms.intersection(lesson['introduces']+lesson['uses']):
                affected.add(lesson['id'])
        while True:
            expanded = affected | {l['id'] for l in plan['lessons'] if set(l['dependsOn']) & affected}
            if expanded == affected:
                break
            affected = expanded
        def update(row):
            if payload.get('revision') != row['revision']:
                raise ValueError('课程方案已更新，请刷新后再保存。')
            if operation:
                row.setdefault('pendingOperationChecks',[]).append(operation)
                row['actualScheduledOperationId']=operation['id']
            row['history'].append({'revision': row['revision'], 'plan': row['plan'],
                                   'lessons': row['lessons'], 'savedAt': utc_now()})
            old_lessons = {l['id']: l for l in row['lessons']}
            lessons = []
            for lesson in plan['lessons']:
                if lesson['id'] not in affected and lesson['id'] in old_lessons:
                    kept = copy.deepcopy(old_lessons[lesson['id']])
                    kept['reusedFromRevision'] = row['revision']
                    lessons.append(kept)
                else:
                    # Keep the accepted version until its actual references and
                    # teaching are rechecked. _work creates a separate version
                    # only when the changed requirements affect this lecture.
                    old=old_lessons.get(lesson['id'])
                    if old and old.get('taskId') and old.get('content'):
                        retained=copy.deepcopy(old);retained['status']='waiting_reference_review'
                        lessons.append(retained)
                    else:lessons.append({'id': lesson['id'], 'taskId': None, 'status': 'planned', 'content': None})
            row.update(plan=plan, revision=row['revision']+1, status='planned', lessons=lessons,
                       affectedLessons=sorted(affected))
            previous_export = row.pop('export', None)
            if previous_export:
                row.setdefault('exportHistory', []).append(previous_export)
            row.pop('error', None)
        self.update(course_id, update)
        row = self.course(course_id, owner)
        write_json(self.folder(course_id)/'course-plan.json', {'revision': row['revision'], 'plan': row['plan']})
        return self.detail(course_id, owner)

    def detail(self, course_id, owner):
        course = self.course(course_id, owner)
        lessons = []
        for row in course['lessons']:
            spec = next(l for l in course['plan']['lessons'] if l['id'] == row['id'])
            value = {**row, 'spec': spec}
            if row.get('taskId'):
                task = self.app.get_task(row['taskId'])
                self.app.studio.task(task['id'], owner)
                value['task'] = {k: task.get(k) for k in ('id', 'status', 'stages', 'outputs', 'error', 'currentStage')}
                path = self.app.studio.root(task['id'])/'s1/mooc/narrative.json'
                build_progress=path.parent/'joint-progress.json'
                if build_progress.is_file():value['contentBuildProgress']=json.loads(build_progress.read_text())
                if path.is_file():
                    value['narrative'] = json.loads(path.read_text())
                revision=value.get('narrative',{}).get('revision',0)
                value['acceptance']=read_report(self.app.studio.root(task['id'])/'mooc-checks/acceptance.json',task['id'],revision)
                value['contentAccepted']=False;value['finalAccepted']=False
                try:
                    require_lecture_acceptance(self.app.studio.root(task['id']));value['contentAccepted']=True
                    final_report=require_lecture_acceptance(self.app.studio.root(task['id']),phase='final')
                    exception=final_report.get('effectiveDeliveryWithUserException')
                    value['finalAccepted']=not bool(exception)
                    value['finalDeliveryWithUserKnownLipLimitation']=bool(exception)
                    if exception:value['actualFinalDeliveryException']=exception
                except AcceptanceError:pass
                if row.get('status')=='waiting_reference_review':value.update(contentAccepted=False,finalAccepted=False)
                previews = self.app.studio.root(task['id'])/'s1/mooc/previews'
                value['previews'] = []
                if previews.is_dir():
                    for result_path in sorted(previews.glob('page-*/result.json')):
                        result = json.loads(result_path.read_text())
                        if result.get('status') != 'rendered':
                            continue
                        number = int(result_path.parent.name.split('-')[-1])
                        current = next((p for p in value.get('narrative', {}).get('pages', []) if p['page_id'] == number), None)
                        scene_path = Path(result.get('scene', ''))
                        if not current or current['kind'] != 'manim' or not scene_path.is_file():
                            continue
                        if visual_spec(json.loads(scene_path.read_text())) != visual_spec(current['scene']):
                            continue
                        value['previews'].append({**result, **{k: self.app.pipeline_runner._url(result[k]) for k in
                            ('video', 'keyframe', 'source', 'scene', 'timing', 'renderedTiming') if k in result},
                            'page': number})
            lessons.append(value)
        from .mooc_lecture_acceptance import read_first_lecture_report
        return {**course, 'lessons': lessons,
                'firstLectureAcceptance':read_first_lecture_report(self.folder(course_id),course),
                'acceptance': read_report(self.folder(course_id)/'course-acceptance.json', course_id, course['revision']),
                'requestedLessonCount':course.get('options',{}).get('lessonCount',len(course['plan']['lessons'])),
                'generatedContentCount':sum(bool(l.get('narrative')) for l in lessons),
                'contentCount': sum(bool(l.get('contentAccepted')) for l in lessons),
                'completedCount': sum(bool(l.get('finalAccepted')) for l in lessons)}

    def launch(self, course_id, owner, payload):
        row = self.course(course_id, owner)
        if not row['plan']['lessons']:
            raise ValueError('请先完成课程方案生成。')
        phase = payload.get('phase', 'all')
        if phase not in {'content', 'media', 'all'}:
            raise ValueError('执行范围须为内容、媒体或全部。')
        first_only=payload.get('firstLecture',False)
        if not isinstance(first_only,bool):raise ValueError('首讲执行设置须为布尔值。')
        if first_only and (len(row['plan']['lessons'])!=len(course_lesson_ids(row)) or row['plan']['lessons'][0]['minutes']!=15):
            raise ValueError('本次首讲交付验收使用当前明确范围中目标十五分钟的第一讲。')
        with self._lock:
            thread = self._threads.get(course_id)
            if thread and thread.is_alive():
                return {'accepted': True, 'alreadyRunning': True, 'courseId': course_id}
            self.update(course_id, lambda r: r.update(status='running', phase=phase, error=None, workerPid=os.getpid(),
                executionScope=execution_scope_for_run(r,first_only)))
            thread = threading.Thread(target=self._work, args=(course_id, owner, phase,first_only,row.get('actualScheduledOperationId')), daemon=True)
            self._threads[course_id] = thread
            thread.start()
        return {'accepted': True, 'courseId': course_id, 'phase': phase,'executionScope':'first_lecture'if first_only else'course'}

    def _lesson_update(self, course_id, lesson_id, **changes):
        def update(row):
            next(l for l in row['lessons'] if l['id'] == lesson_id).update(changes)
        self.update(course_id, update)

    def _select_actual_sync_points(self,course_id,owner):
        course=self.course(course_id,owner)
        from .mooc_qualified_revision_assets import qualified_component_revision_plan,prepare_qualified_composition_contract
        from .mooc_current_math_reuse import bind_qualified_current_math_after_speech
        rows=course['lessons'][:1]if course.get('executionScope')=='first_lecture'else course['lessons']
        for row in rows:
            task=self.app.studio.task(row['taskId'],owner,'edit');root=self.app.studio.root(task['id']).resolve()
            plan=qualified_component_revision_plan(self.app.pipeline_runner,task,root)
            if plan is not None:
                bind_qualified_current_math_after_speech(self.app.pipeline_runner,task,root,plan['language'],plan,
                    self.app.pipeline_runner.mooc_gateway())
                prepare_qualified_composition_contract(self.app.pipeline_runner,task,root,plan['language'],plan)
        from .mooc_qualified_revision_sync import prepare_qualified_sync_selections
        actual_qualified=prepare_qualified_sync_selections(self,course_id,owner)
        from .mooc_incremental_sync import prepare_normal_sync_selections
        actual_normal=prepare_normal_sync_selections(self,course_id,owner)
        if actual_normal or actual_qualified:return {'actualNormalCandidateSelections':actual_normal,
            'actualQualifiedComponentSelections':actual_qualified,'actualOriginalCourseSelectionsChanged':False}
        if course.get('executionScope')=='first_lecture':
            from .mooc_final_review import select_first_lecture_sync_points
            first=course['lessons'][0]
            return select_first_lecture_sync_points(self.folder(course_id),course,self.app.studio.root(first['taskId']))
        from .mooc_final_review import select_course_sync_points
        return select_course_sync_points(self.folder(course_id),course,
            {row['id']:self.app.studio.root(row['taskId'])for row in course['lessons']})

    def _capture_actual_operation(self,course_id,owner,kind,lesson_id,page,requested_change=None):
        course=self.course(course_id,owner)
        first_only=course.get('executionScope')=='first_lecture'
        selected=course['lessons'][:1]if first_only else course['lessons']
        if len(course['lessons'])!=len(course_lesson_ids(course)) or any(not value.get('taskId')for value in selected):return None
        from .mooc_operation_checks import snapshot_actual_course
        directory=self.folder(course_id)/'actual-operations'/uuid.uuid4().hex[:12]
        candidate_authorization=course.get('options',{}).get('candidateOperationAuthorization')
        try:before=snapshot_actual_course(self.app,course_id,owner,directory/'before',first_lecture=first_only,
            candidate_authorization=candidate_authorization)
        except AcceptanceError as error:
            write_json(directory/'actual-before-capture-failure.json',{
                'actualCourseId':course_id,'actualKind':kind,'actualLessonId':lesson_id,
                'actualPage':page,'actualError':str(error),
                'actualCandidateAuthorizationConfigured':candidate_authorization is not None,
                'actualBeforeSnapshotCreated':False,'actualOperationPassed':False})
            raise
        record={'id':directory.name,'kind':kind,'lessonId':lesson_id,'page':page,'directory':str(directory),
            'beforeSnapshot':str(directory/'before/snapshot.json'),'beforeCourseRevision':before['courseRevision'],
            'requestedChange':copy.deepcopy(requested_change)}
        write_json(directory/'request.json',record);return record

    def _bind_server_operation_id(self,task_id,operation_id):
        def record(value,data):
            previous=value['inputs'].get('actualMoocOperationId')
            if previous is not None and previous!=operation_id:raise ValueError('实际release已有其他operationId，不能覆盖。')
            value['inputs']['actualMoocOperationId']=operation_id
        self.app.mutate_task(task_id,record)

    def _bind_actual_candidate_release(self,course_id,owner,lesson_id,base,release,operation=None,operation_id=None):
        """Bind only this actual server-created release to its current real candidate edit."""
        course=self.course(course_id,owner);authority_path=course.get('options',{}).get('candidateOperationAuthorization')
        if operation_id is not None:
            matches=[r for r in course.get('pendingOperationChecks',[])if r['id']==operation_id]
            if len(matches)!=1 or (operation is not None and operation['id']!=operation_id):
                raise ValueError('当前真实执行的operationId与原请求不同。')
            operation=matches[0]
        from .mooc_execution_scope import snapshot_scope_name
        for current_operation in ([operation]if operation is not None else []):
            before_file=Path(current_operation['beforeSnapshot']).resolve();before=json.loads(before_file.read_text())
            old=before.get('lessons',{}).get(lesson_id,{})
            first=before.get('actualFirstLecture')is True or before.get('scope')==snapshot_scope_name(course,True)
            if before.get('scope')!=snapshot_scope_name(course,first)or before.get('candidateOperationAuthorization')is not None:continue
            expected_ids={course['lessons'][0]['id']}if first else set(course_lesson_ids(course))
            if set(before.get('lessons',{}))!=expected_ids or old.get('taskId')!=base['id']:
                raise ValueError('本次标准before的完整范围或直接基线任务不同。')
            directory=Path(current_operation['directory']).resolve()
            if not directory.is_relative_to(self.folder(course_id).resolve()/'actual-operations')or not before_file.is_relative_to(directory/'before'):
                raise ValueError('实际检查通过基线的修改记录不属于本课程。')
            request=json.loads((directory/'request.json').read_text())
            if before.get('courseId')!=course_id or request.get('id')!=current_operation['id']or request.get('requestedChange')!=current_operation.get('requestedChange')or not request.get('requestedChange'):
                raise ValueError('实际基线修改缺少同一用户请求。')
            child=self.app.studio.task(release['id'],owner,'edit');origin_file=self.app.studio.root(child['id'])/'revision-origin.json';origin=json.loads(origin_file.read_text())
            if(course.get('createdBy')!=owner or child.get('createdBy')!=owner or child.get('baseTaskId')!=base['id']or
               origin.get('baseTaskId')!=base['id']or origin.get('currentTaskId')!=child['id']or
               Path(origin.get('retainedOriginalRoot','')).resolve()!=self.app.studio.root(base['id']).resolve()or
               child.get('inputs',{}).get('moocContext',{}).get('lesson',{}).get('id')!=lesson_id):
                raise ValueError('新实际版本与当前请求的所属账户、直接基线或讲次不同。')
            from .mooc_media import _stamp
            for entry in before['lessons'].values():
                require_lecture_acceptance(entry['root'],phase='final')
                if _stamp(entry['actualBaselineFinalReport']['path'])!=entry['actualBaselineFinalReport']or _stamp(entry['jointFile']['path'])!=entry['jointFile']:
                    raise ValueError('本次修改的原检查通过版本已变化。')
            binding_file=directory/'release-bindings'/(child['id']+'.json')
            binding={'mode':'actual_checked_baseline_revision','actualServerMethod':'MoocCourses._bind_actual_candidate_release',
                'courseId':course_id,'lessonId':lesson_id,'operationId':current_operation['id'],'baseTaskId':base['id'],
                'newTaskId':child['id'],'actualRevisionOrigin':str(origin_file),'actualOriginalBefore':str(before_file),
                'baselineFinalAcceptanceTransferred':False}
            if binding_file.exists():
                if json.loads(binding_file.read_text())!=binding:raise ValueError('原实际基线release记录不能覆盖。')
            else:write_json(binding_file,binding)
            self._bind_server_operation_id(child['id'],current_operation['id'])
            updated=copy.deepcopy(current_operation);updated.setdefault('actualReleaseBindings',[])
            if str(binding_file)not in updated['actualReleaseBindings']:updated['actualReleaseBindings'].append(str(binding_file))
            if operation is not None:return updated
            self.update(course_id,lambda value:next(r for r in value['pendingOperationChecks']if r['id']==updated['id']).update(actualReleaseBindings=updated['actualReleaseBindings']))
            return updated
        if authority_path is None:return operation
        from .mooc_operation_checks import read_candidate_operation_authority,actual_candidate_task_authorization
        authority_path,authority=read_candidate_operation_authority(course,authority_path)
        row=next(row for row in course['lessons']if row['id']==lesson_id)
        if row.get('taskId')!=base['id']:raise ValueError('候选release的直接来源不是当前实际讲次任务。')
        actual_candidate_task_authorization(self.app,course,owner,row,authority,authority_path)
        child=self.app.studio.task(release['id'],owner,'edit');root=self.app.studio.root(child['id']).resolve();origin_file=root/'revision-origin.json';origin=json.loads(origin_file.read_text())
        if(child.get('createdBy')!=owner or child.get('baseTaskId')!=base['id']or
           origin.get('baseTaskId')!=base['id']or origin.get('currentTaskId')!=child['id']or
           Path(origin.get('retainedOriginalRoot','')).resolve()!=self.app.studio.root(base['id']).resolve()or
           child.get('inputs',{}).get('moocContext',{}).get('lesson',{}).get('id')!=lesson_id):
            raise ValueError('server实际创建的release与所属账户、直接来源或讲次不一致。')
        ancestors={base['id']};parent=base;visited=set()
        while parent['id']not in authority.get('actualTaskIds',[]):
            if parent['id']in visited:raise ValueError('候选直接来源链包含循环。')
            visited.add(parent['id']);parent=self.app.studio.task(parent['baseTaskId'],owner,'edit');ancestors.add(parent['id'])
        if operation is None:raise ValueError('实际release缺少本次精确operationId，不能从旧pending请求推断。')
        candidates=[operation]
        selected=None
        for candidate in candidates:
            snapshot=json.loads(Path(candidate['beforeSnapshot']).read_text())
            if(snapshot.get('courseId')==course_id and snapshot.get('scope')=='actual_produced_candidate_current_scope_artifacts'and
               snapshot.get('lessons',{}).get(lesson_id,{}).get('taskId')in ancestors and
               Path(snapshot.get('candidateOperationAuthorization','')).resolve()==authority_path):selected=candidate;break
        if selected is None:raise ValueError('当前候选release没有本次实际编辑的before来源，不能继承授权。')
        directory=Path(selected['directory']).resolve();before=Path(selected['beforeSnapshot']).resolve();request_file=directory/'request.json'
        if not directory.is_relative_to(self.folder(course_id).resolve()/'actual-operations')or not before.is_relative_to(directory/'before'):
            raise ValueError('实际release绑定目录不属于本课程操作。')
        request=json.loads(request_file.read_text())
        if request.get('id')!=selected.get('id')or request.get('requestedChange')!=selected.get('requestedChange')or not request.get('requestedChange'):
            raise ValueError('实际release绑定缺少同一原始编辑请求。')
        binding_file=directory/'release-bindings'/(child['id']+'.json')
        binding={'actualServerMethod':'MoocCourses._bind_actual_candidate_release','courseId':course_id,'lessonId':lesson_id,
            'operationId':selected['id'],'baseTaskId':base['id'],'newTaskId':child['id'],
            'actualRevisionOrigin':str(origin_file),'actualOriginalBefore':str(before),
            'originalAuthorization':str(authority_path),'baselineFinalAcceptanceTransferred':False}
        if binding_file.exists():
            if json.loads(binding_file.read_text())!=binding:raise ValueError('已有实际release绑定不能覆盖。')
        else:write_json(binding_file,binding)
        self._bind_server_operation_id(child['id'],selected['id'])
        updated=copy.deepcopy(selected);updated.setdefault('actualReleaseBindings',[])
        if str(binding_file)not in updated['actualReleaseBindings']:updated['actualReleaseBindings'].append(str(binding_file))
        if operation is not None:return updated
        def bind(value):
            current=next(record for record in value['pendingOperationChecks']if record['id']==updated['id'])
            current['actualReleaseBindings']=copy.deepcopy(updated['actualReleaseBindings'])
        self.update(course_id,bind);return updated

    def _record_completed_candidate_release(self,course_id,owner,record,result,directory):
        current=self.course(course_id,owner)
        before=json.loads(Path(record['beforeSnapshot']).read_text())
        first=before.get('actualFirstLecture')is True or before.get('scope')==snapshot_scope_name(current,True)
        if result.get('scope')==operation_scope_name(current,first):
            from .mooc_media import _stamp
            from .mooc_operation_checks import actual_checked_baseline_release
            review_file=Path(directory)/'operation-review.json';after_file=Path(directory)/'after/snapshot.json'
            if json.loads(review_file.read_text())!=result or result.get('passed')is not True or result.get('issues')!=[]:
                raise ValueError('正式完成授权需要同一次真实normal verifier通过记录。')
            after=json.loads(after_file.read_text())
            for name in record.get('actualReleaseBindings',[]):
                binding_file=Path(name);binding=json.loads(binding_file.read_text());tid=binding['newTaskId']
                if binding.get('operationId')!=record['id']or binding.get('mode')!='actual_checked_baseline_revision':
                    raise ValueError('正式完成来源没有精确本次server release。')
                task=self.app.studio.task(tid,owner,'edit');root=self.app.studio.root(tid)
                entry=after['lessons'][binding['lessonId']]
                if task['createdBy']!=owner or entry['taskId']!=tid or task['inputs'].get('actualMoocOperationId')!=record['id']:
                    raise ValueError('正式完成after与真实同账户release不一致。')
                pending=actual_checked_baseline_release(self.app,current,owner,tid)
                if pending is None or Path(pending['actualServerReleaseBinding']).resolve()!=binding_file.resolve():
                    raise ValueError('正式完成来源尚未通过本次真实pending release校验。')
                require_lecture_acceptance(root,phase='final')
                files=[review_file,after_file,Path(record['beforeSnapshot']),binding_file,Path(directory)/'request.json',root/'revision-origin.json',root/'mooc-checks/acceptance.json']
                receipt={'mode':'actual_completed_server_checked_baseline_release',
                    'actualCourseId':course_id,'actualTaskId':tid,'actualOwner':owner,'actualOperationId':record['id'],
                    'actualOperationReview':str(review_file),'actualAfterSnapshot':str(after_file),
                    'actualBeforeSnapshot':record['beforeSnapshot'],'actualServerReleaseBinding':str(binding_file),
                    'actualFileVersions':{str(p.resolve()):_stamp(p)for p in files},
                    'baselineFinalAcceptanceTransferred':False,'teacherAcceptance':'pending_user','Q21Changed':False}
                target=self.folder(course_id)/'checked-baseline-task-authorizations'/(tid+'.json')
                if target.exists()and json.loads(target.read_text())!=receipt:raise ValueError('已完成正式版本授权不能覆盖为其他来源。')
                if not target.exists():write_json(target,receipt)
            return
        if result.get('scope')!='actual_candidate_edit_and_media_reuse':return
        from .mooc_operation_checks import read_candidate_operation_authority,actual_candidate_task_authorization
        course=self.course(course_id,owner);before=json.loads(Path(record['beforeSnapshot']).read_text());authority_path,authority=read_candidate_operation_authority(course,before['candidateOperationAuthorization'])
        review_file=Path(directory)/'operation-review.json';after_file=Path(directory)/'after/snapshot.json';review=json.loads(review_file.read_text());after=json.loads(after_file.read_text())
        if review!=result or result.get('passed')is not True or after.get('courseId')!=course_id:
            raise ValueError('完成候选授权必须来自同一次真实normal verifier和after快照。')
        for row in course['lessons']:
            if row['taskId']in authority.get('actualTaskIds',[]):continue
            entry=after['lessons'].get(row['id'],{})
            if entry.get('taskId')!=row['taskId']:raise ValueError('完成候选授权的after任务与当前讲次不一致。')
            pending=actual_candidate_task_authorization(self.app,course,owner,row,authority,authority_path)
            receipt={'mode':'completed_actual_candidate_edit_not_final_accepted','actualCourseId':course_id,
                'taskId':row['taskId'],'lessonId':row['id'],'originalAuthorization':str(authority_path),
                'actualRevisionOrigins':pending['actualRevisionOrigins'],'actualCompletedOperationReview':str(review_file.resolve()),
                'actualCompletedAfterSnapshot':str(after_file.resolve()),'actualSourceServerBinding':pending.get('actualServerReleaseBinding'),
                'baselineFinalAcceptanceTransferred':False,'teacherAcceptance':'pending_user'}
            target=self.folder(course_id)/'candidate-task-authorizations'/(row['taskId']+'.json')
            if target.exists():
                # The exact current task may already have its immutable completed record.
                actual_candidate_task_authorization(self.app,course,owner,row,authority,authority_path)
            else:write_json(target,receipt)

    def _finish_actual_operations(self,course_id,owner,operation_id=None):
        from .mooc_operation_checks import verify_actual_operation,aggregate_actual_operations
        pending=self.course(course_id,owner).get('pendingOperationChecks',[])
        selected=[record for record in pending if record['id']==operation_id]if operation_id is not None else pending
        if operation_id is not None and len(selected)!=1:raise ValueError('当前实际修改的精确operationId不存在或重复。')
        for record in selected:
            directory=Path(record['directory']).resolve()
            if not directory.is_relative_to(self.folder(course_id).resolve()):raise ValueError('实际修改检查目录不属于当前课程。')
            before=json.loads(Path(record['beforeSnapshot']).read_text())
            result=verify_actual_operation(self.app,course_id,owner,before,record['kind'],record['lessonId'],record['page'],directory)
            self._record_completed_candidate_release(course_id,owner,record,result,directory)
            summary={'id':record['id'],'kind':record['kind'],'lessonId':record['lessonId'],'page':record['page'],
                'scope':result['scope'],
                'courseRevision':result['courseRevision'],'changedPages':result['changedPages'],
                'reusedMediaCount':len(result['reusedMedia']),'report':str(directory/'operation-review.json'),
                'reviewUrl':self.app.pipeline_runner._url(directory/'operation-review.json'),'status':'passed_actual_operation_checks'}
            def register(value):
                value.setdefault('operationValidations',[]).append(summary)
                value['pendingOperationChecks']=[item for item in value.get('pendingOperationChecks',[]) if item['id']!=record['id']]
                if value.get('actualScheduledOperationId')==record['id']:value.pop('actualScheduledOperationId')
            self.update(course_id,register)
        course=self.course(course_id,owner);records=[record for record in course.get('operationValidations',[])
            if record.get('scope')==operation_scope_name(course)]
        if {'script','parameter','layout','definition'}<={record['kind']for record in records}:
            aggregate_actual_operations(self.folder(course_id),course,[record['report']for record in records])

    def _prepare_lecture_speech(self,course_id,spec,task,*,candidate_reuse=None):
        from .mooc_joint_plan import repair_joint_duration
        root=self.app.studio.root(task['id'])
        if candidate_reuse is not None:
            from .mooc_media import _stamp
            if candidate_reuse.get('taskId')!=task['id']or candidate_reuse.get('actualKeepExistingPendingMedia')is not True:
                raise ValueError('候选语音保留记录不属于当前任务。')
            if any(_stamp(path)!=version for path,version in candidate_reuse['actualMediaVersions'].items()):
                raise ValueError('候选语音或其真实版本关系已变化，不能使用旧保留记录。')
            self._lesson_update(course_id,spec['id'],status='generated_pending_review',actualRetainedCandidateMedia=candidate_reuse['actualRecord'])
            return task
        if task.get('status')=='completed' and task.get('outputs',{}).get('s3',{}).get('languages'):
            from .mooc_acceptance import require_checks,read_report,require_speech_duration
            narrative=json.loads((root/'s1/mooc/narrative.json').read_text())
            try:
                require_checks(read_report(root/'mooc-checks/acceptance.json',task['id'],narrative['revision']),['Q10'],'已生成语音复用',revision=narrative['revision'])
                for language,output in task['outputs']['s3']['languages'].items():
                    require_speech_duration(self.app.pipeline_runner._resolve_asset(output['fullAudio']),spec['minutes'])
                return task
            except (ValueError,KeyError,FileNotFoundError):pass
        qualified=task.get('inputs',{}).get('qualifiedComponentRevisionChoices')is not None
        if qualified:
            from .mooc_qualified_revision_assets import existing_qualified_component_speech_ready
            ready=existing_qualified_component_speech_ready(self.app.pipeline_runner,task,root,task['inputs']['moocContext']['language'])
        else:
            from .mooc_incremental_content import prepare_normal_sentence_revision
            task=prepare_normal_sentence_revision(self,course_id,spec,task)
            from .mooc_incremental_media import existing_normal_speech_ready
            ready=existing_normal_speech_ready(task,root)
        if ready:
            self._lesson_update(course_id,spec['id'],status='speech_ready')
            return task
        for attempt in range(4):
            self.app.mutate_task(task['id'],lambda value,data:value['inputs'].update(moocSpeechPause=True))
            self.update(course_id,lambda row:row.update(currentLesson=spec['id'],currentStep='真实配音、逐句覆盖与实际时长检查'))
            task=self.app.execute_task(task['id'],start_stage=2,asynchronous=False)
            if task['status']=='content_ready':
                from .mooc_acceptance import read_report,require_checks
                narrative=json.loads((root/'s1/mooc/narrative.json').read_text())
                require_checks(read_report(root/'mooc-checks/acceptance.json',task['id'],narrative['revision']),
                    ['Q10'],'真实配音审查',revision=narrative['revision'])
                self._lesson_update(course_id,spec['id'],status='speech_ready')
                return task
            failures=sorted((root/'mooc-checks').glob('speech-duration-failure-*.json'))
            narrative=json.loads((root/'s1/mooc/narrative.json').read_text())
            failures=[json.loads(path.read_text()) for path in failures]
            failures=[item for item in failures if item['contentRevision']==narrative['revision']]
            if not failures or attempt==3:
                raise ValueError(task.get('error',{}).get('message') or '实际配音与讲稿尚未通过检查。')
            # The formal course uses its original Chinese narration for capacity;
            # each requested translated output still receives its own duration check.
            failure=next((v for v in failures if v['language']==task['inputs']['moocContext']['language']),failures[0])
            if failure['language']!=task['inputs']['moocContext']['language']:
                raise ValueError('译文实际时长需要独立修订，不能通过改动原语种讲稿掩盖差异。')
            joint=json.loads((root/'s1/mooc/joint-plan.json').read_text())
            timeline=json.loads(Path(failure['timeline']).read_text())
            dest=root/'s1/mooc/real-duration-revisions'/f'version-{narrative["revision"]+1:03d}'
            with self.app.pipeline_runner.resources.acquire('language'):
                revised=repair_joint_duration(joint,timeline,self.app.pipeline_runner.mooc_gateway(),dest)
            write_json(root/'s1/mooc/joint-override.json',revised)
            write_json(root/'s1/mooc/pending-content-repair.json',{'checkId':'Q16','actualFailure':failure,
                'instruction':'按真实配音时长修订充分解释，保持正常语速，并重新审查实际课件、讲稿和动画。'})
            task=self.app.execute_task(task['id'],start_stage=1,asynchronous=False)
            if task['status']!='content_ready':raise ValueError(task.get('error',{}).get('message') or '实际时长修订后的教学内容未通过检查。')
            require_lecture_acceptance(root)
        raise ValueError('实际时长修订尚未通过。')

    def _regenerate_actual_final_content(self,course_id,owner,spec,task,media_completed,operation_id=None):
        from .mooc_media import _stamp
        root=self.app.studio.root(task['id']);request_path=root/'mooc-checks/final-content-repair-request.json'
        if not request_path.is_file():return None
        request=json.loads(request_path.read_text())
        if request.get('scope')!='actual_final_video_native_content_repair' or request.get('taskId')!=task['id']:
            raise ValueError('最终内容修订请求不属于当前实际讲次。')
        video=root/'runtime'/request['language']/'s5_output/final_video.mp4'
        if not video.is_file()or request.get('actualFinalVideoVersion')!=_stamp(video):
            raise ValueError('最终内容修订请求属于其他视频版本。')
        from .mooc_revision import clone_task
        release,new_root=clone_task(self.app,task,owner)
        self._bind_actual_candidate_release(course_id,owner,spec['id'],task,release,operation_id=operation_id)
        from .mooc_dependencies import reference_ids
        course=self.course(course_id,owner)
        context=lesson_context(course['plan'],spec['id'],media_completed,course['revision'],course['sources'],
            reference_ids=reference_ids(root))
        joint=json.loads((root/'s1/mooc/joint-plan.json').read_text())
        content_issues=[issue for issue in request['actualIssues']if issue.get('visualLayer')=='joint_teaching_content']
        if content_issues:
            from .mooc_joint_plan import repair_joint_plan
            with self.app.pipeline_runner.resources.acquire('language'):
                joint=repair_joint_plan(joint,content_issues,self.app.pipeline_runner.mooc_gateway(),new_root/'s1/mooc/final-content-source-repair')
        write_json(new_root/'s1/mooc/joint-override.json',joint)
        write_json(new_root/'s1/mooc/pending-content-repair.json',{
            'actualFinalVideoDefects':request['actualIssues'],'originalVideo':request['actualFinalVideoVersion'],
            'instruction':'根据实际成片中的具体问题修订官方 Native 页面。按最终 1500×844 教学区域检查字体与布局，保留全部有效讲解、数值及动态教学，不删除对象或修改验收状态。'})
        history_file=new_root/'s1/mooc/final-content-repair-history.json'
        history=json.loads(history_file.read_text())if history_file.is_file()else[]
        history.append({'baseTaskId':task['id'],'newTaskId':release['id'],'actualRequest':request,
            'acceptance':'pending_new_content_speech_and_full_final_video_review'})
        write_json(history_file,history)
        self.app.mutate_task(release['id'],lambda value,data:value['inputs'].update(moocContext=context))
        def retain(value):
            row=next(row for row in value['lessons']if row['id']==spec['id'])
            value.setdefault('retainedLessons',[]).append(copy.deepcopy(row))
            row.update(taskId=release['id'],content=None,status='generating_content',resumeStage=1)
            value.update(currentLesson=spec['id'],currentStep='保留原视频并修订最终画面中的具体课件问题')
        self.update(course_id,retain)
        release=self.app.execute_task(release['id'],start_stage=1,asynchronous=False)
        if release['status']!='content_ready':raise ValueError(release.get('error',{}).get('message')or'最终画面问题的 Native 内容修订尚未通过。')
        require_lecture_acceptance(new_root)
        release=self._prepare_lecture_speech(course_id,spec,release)
        from .mooc_history import lecture_content_record
        narrative=json.loads((new_root/'s1/mooc/narrative.json').read_text())
        self._lesson_update(course_id,spec['id'],content=lecture_content_record(new_root,release['id'],narrative),status='speech_ready',resumeStage=4)
        self._select_actual_sync_points(course_id,owner)
        return release

    def _prepare_existing_reference_candidates(self,course_id,owner,course,selected_ids):
        """Read only explicitly authorized existing candidates as pending reference material."""
        from .mooc_operation_checks import read_candidate_operation_authority,actual_candidate_task_authorization
        from .mooc_history import lecture_content_record
        authorization=course.get('options',{}).get('candidateOperationAuthorization');authority=None
        if authorization is not None:authorization,authority=read_candidate_operation_authority(course,authorization)
        directory=self.folder(course_id)/'candidate-reference-admissions'/uuid.uuid4().hex[:12];admissions=[]
        for row in course['lessons']:
            if row['id']not in selected_ids or not row.get('content')or not row.get('taskId'):continue
            root=self.app.studio.root(row['taskId']).resolve()
            if authority is None:
                require_lecture_acceptance(root);continue
            self.app.studio.task(row['taskId'],owner,'edit')
            try:
                require_lecture_acceptance(root,phase='final')
            except AcceptanceError:
                pass
            else:
                from .mooc_media import _stamp
                admissions.append({'lessonId':row['id'],'taskId':row['taskId'],
                    'actualFinalAcceptanceReport':_stamp(root/'mooc-checks/acceptance.json'),
                    'referenceDisposition':'actual_current_final_checked_reference',
                    'actualOriginalReportsChanged':False,'teacherAcceptance':'pending_user'})
                continue
            decision=actual_candidate_task_authorization(self.app,course,owner,row,authority,authorization)
            joint_file=root/'s1/mooc/joint-plan.json';narrative_file=root/'s1/mooc/narrative.json';narrative=json.loads(narrative_file.read_text());actual=lecture_content_record(root,row['taskId'],narrative)
            if narrative.get('schemaVersion')!=2 or actual.get('sourceTaskId')!=row['taskId']:
                raise ValueError('待审候选引用缺少真实同版schema2共同讲稿来源。')
            # Candidate permission does not change any original content or final check.
            original_error=None
            try:require_lecture_acceptance(root)
            except AcceptanceError as error:original_error={'phase':error.phase,'problems':error.problems,'message':str(error)}
            report_file=root/'mooc-checks/acceptance.json';report=json.loads(report_file.read_text())
            record={'lessonId':row['id'],'taskId':row['taskId'],'actualJointPlan':str(joint_file),'actualNarrative':str(narrative_file),
                'actualNarrationAndJointVersionMatched':actual.get('sourceTaskId')==row['taskId'],
                'actualCandidateAuthorization':decision,'actualOriginalAcceptanceReport':str(report_file),
                'actualOriginalCheckStates':{key:value.get('status')for key,value in report.get('checks',{}).items()},
                'actualOriginalAcceptanceFailure':original_error,'referenceDisposition':'produced_candidate_pending_review_reference_only',
                'actualOriginalReportsChanged':False,'actualNewContentMediaAndFinalRequirementsUnchanged':True,
                'baselineFinalAcceptanceTransferred':False,'teacherAcceptance':'pending_user'}
            write_json(directory/(row['id']+'.json'),record);admissions.append(record)
        if authority is not None:write_json(directory/'actual-existing-candidate-reference-preparation.json',{'actualCourseId':course_id,'admissions':admissions,'actualPublicationAndNewGenerationChecksChanged':False})
        return admissions

    def _existing_task_reuse_decision(self,course_id,owner,course,spec,existing,context,comparison,first_only):
        from .mooc_execution_scope import project_recorded_context_to_current_scope
        from .mooc_reference_review import OWN_CONTEXT_KEYS
        original=existing['inputs'].get('moocContext');target='first_lecture'if first_only else'course';raw_scope=existing['inputs'].get('moocAcceptanceScope','course');same_scope=raw_scope==target
        raw_same_own=same_own_teaching_context(original,context);view=original;scope_record=None
        if not raw_same_own:view,scope_record=project_recorded_context_to_current_scope(original,context)
        same_current_own=same_own_teaching_context(view,context);candidate_scope_reuse=False;decision=None
        if(not same_scope and raw_scope=='first_lecture'and target=='course'and scope_record is not None and
           spec['id']==course['plan']['lessons'][0]['id']and same_current_own):
            path=course.get('options',{}).get('candidateOperationAuthorization')
            try:
                require_lecture_acceptance(self.app.studio.root(existing['id']),phase='final')
                decision={'mode':'actual_current_final_checked_scope_view','taskId':existing['id'],'baselineFinalAcceptanceTransferred':False};candidate_scope_reuse=True
            except AcceptanceError:
                pass
            if not candidate_scope_reuse and path is not None:
                from .mooc_operation_checks import read_candidate_operation_authority,actual_candidate_task_authorization
                path,authority=read_candidate_operation_authority(course,path);row=next(row for row in course['lessons']if row['id']==spec['id'])
                if row.get('taskId')!=existing['id']:raise ValueError('当前复用判定的实际任务与课程讲次不一致。')
                decision=actual_candidate_task_authorization(self.app,course,owner,row,authority,path);candidate_scope_reuse=True
        reference_scope=None
        if same_current_own and not comparison['unchanged']:
            from .mooc_reference_scope_admission import read_consumption_admission
            reference_scope=read_consumption_admission(course,existing,self.app.studio.root(existing['id']),context,comparison)
        reusable_references=comparison['unchanged'] or (reference_scope is not None and reference_scope['actualConsumedMeaningAndValuesUnchanged']is True)
        return {'lessonId':spec['id'],'taskId':existing['id'],'same_scope':same_scope,
            'same_own_teaching_context':raw_same_own,'originalAcceptanceScope':raw_scope,'currentTargetScope':target,
            'sameOwnAfterRecordedScopeView':same_current_own,'actualRecordedScopeView':scope_record,
            'rawDifferentOwnKeys':[key for key in OWN_CONTEXT_KEYS if(original or{}).get(key)!=context.get(key)],
            'actualCandidateOldFirstLectureBodyReuseAuthorized':candidate_scope_reuse,'actualCandidateAuthorization':decision,
            'actualReferencesUnchanged':comparison['unchanged'],
            'actualConsumedReferenceScopeReview':reference_scope,
            'reuseActualBody':(same_scope or candidate_scope_reuse)and same_current_own and reusable_references,
            'actualOriginalInputOrGenerationScopeChanged':False,'baselineFinalAcceptanceTransferred':False}

    def _retained_candidate_media(self,course_id,owner,course,spec,task,context,comparison,first_only):
        """Retain only an unchanged, explicitly authorized existing produced candidate."""
        decision=self._existing_task_reuse_decision(course_id,owner,course,spec,task,context,comparison,first_only)
        if not decision['reuseActualBody']:return None
        authorization=course.get('options',{}).get('candidateOperationAuthorization')
        checked_final=None
        try:checked_final=require_lecture_acceptance(self.app.studio.root(task['id']),phase='final')
        except AcceptanceError:
            if authorization is None:return None
        if checked_final is not None and task.get('status')!='completed' and task.get('outputs',{}).get('s5',{}).get('actualNormalCandidateGeneration')is True:
            from .mooc_operation_checks import actual_checked_baseline_release
            if actual_checked_baseline_release(self.app,course,owner,task['id'])is not None:return None
        from .mooc_operation_checks import read_candidate_operation_authority,actual_candidate_task_authorization
        from .selected_media import selected_speech_paths
        from .selected_native_components import global_pcm_frame_clock
        from .mooc_caption_review import read_srt
        from .mooc_media import _stamp
        from pptx import Presentation
        if checked_final is not None:
            from .config import configured_persistent_storage_root
            authority={'actualPersistentRoot':str(configured_persistent_storage_root())}
            permission={'mode':'actual_current_final_checked_existing_media','taskId':task['id'],
                'actualUserLipException':copy.deepcopy(checked_final.get('effectiveDeliveryWithUserException'))}
        else:
            authorization,authority=read_candidate_operation_authority(course,authorization);row=next(r for r in course['lessons']if r['id']==spec['id'])
            permission=actual_candidate_task_authorization(self.app,course,owner,row,authority,authorization)
        if permission['mode']in {'actual_owned_server_bound_pending_candidate_release','actual_owned_server_bound_pending_checked_baseline_release'}:
            # New releases retain all actual new-content and new-media checks.
            return None
        root=self.app.studio.root(task['id']).resolve();joint_file=root/'s1/mooc/joint-plan.json';narrative_file=root/'s1/mooc/narrative.json';joint=json.loads(joint_file.read_text());narrative=json.loads(narrative_file.read_text())
        if(joint.get('schemaVersion')!=2 or narrative.get('schemaVersion')!=2 or
           [(p['page_id'],p['script_text'])for p in joint['pages']]!=[(p['page_id'],p['script_text'])for p in narrative['pages']]):
            raise ValueError('原候选媒体与当前同版共同讲稿不一致。')
        versions={};languages={}
        def owned(value):
            path=Path(value).resolve()
            if not path.is_relative_to(root)or not path.is_file():raise ValueError('原候选的当前媒体不存在或不属于实际任务。')
            return path
        for code in course['targetLanguages']:
            output=task.get('outputs',{}).get('s5',{}).get('languages',{}).get(code)
            if not output:raise ValueError('明确已有候选缺少真实普通媒体输出，不能据此跳过生成。')
            paths=selected_speech_paths(root,code);selection=json.loads(paths['selection'].read_text());composition=selection.get('composition',{})
            video=owned(composition['actualSelectedOutput']);mixed_file=owned(composition['actualManifest']);mixed=json.loads(mixed_file.read_text())
            if not output.get('video','').startswith('/artifacts/')or(self.app.settings.artifact_root/output['video'].removeprefix('/artifacts/')).resolve()!=video:
                raise ValueError('普通输出与实际选用候选视频不一致。')
            if Path(mixed['video']).resolve()!=video or mixed.get('taskId')!=task['id']or mixed.get('contentRevision')!=joint.get('contentRevision'):
                raise ValueError('当前候选合成记录对应其他视频、任务或正文版本。')
            if not output.get('coursePptx','').startswith('/artifacts/'):raise ValueError('实际候选PPT输出缺失。')
            ppt=owned(self.app.settings.artifact_root/output['coursePptx'].removeprefix('/artifacts/'))
            if [slide.notes_slide.notes_text_frame.text for slide in Presentation(ppt).slides]!=[p['script_text']for p in joint['pages']]:
                raise ValueError('当前候选PPT原备注不对应同版完整讲稿。')
            captions=read_srt(paths['subtitles'])
            if [r['text']for r in captions]!=[q['text']for p in joint['pages']for q in p['sentences']]:raise ValueError('原候选SRT不对应当前完整原文。')
            timeline=json.loads(paths['timeline'].read_text());clock=global_pcm_frame_clock(timeline,paths['audio'])
            from .selected_parameterized_math import _reviewed_owned_quality_context
            quality=_reviewed_owned_quality_context(root,code,selection,paths)
            frame_source_method='legacy_explicit_selected_packet_clock'
            if quality is not None:
                prepared=quality[0]
                candidates=[Path(name)for name in prepared['actualFileVersions']
                    if Path(name).parent==Path(prepared['actualComposition']['video']).parent and
                    Path(name).name=='actual-final-global-frame-clock.json']
                if len(candidates)!=1:raise ValueError('当前严格Root质量来源缺少唯一同目录已审actual packet clock角色。')
                frame_file=candidates[0]
                if _stamp(frame_file)!=prepared['actualFileVersions'][str(frame_file)]:raise ValueError('当前Root已审packet clock版本改变。')
                frame_source_method='exact_Root_reviewed_owned_quality_composition_packet_clock_role'
            else:frame_file=Path(composition['actualPacketFrameClock'])
            actual=json.loads(frame_file.read_text())
            if actual.get('actualFrames')!=clock['totalFrames']:raise ValueError('原候选的实际视频帧记录与选用PCM全局帧钟不一致。')
            declared=Path(actual['video']).resolve()
            if not declared.is_file()or not declared.is_relative_to(Path(authority['actualPersistentRoot']).resolve()):raise ValueError('候选实际帧记录的原视频缺失或不在声明持久目录。')
            with declared.open('rb')as a,video.open('rb')as b:
                while True:
                    one,two=a.read(1048576),b.read(1048576)
                    if one!=two:raise ValueError('当前候选视频与实际已测帧源不是同一文件内容。')
                    if not one:break
            files=[joint_file,narrative_file,ppt,video,mixed_file,paths['selection'],paths['audio'],paths['subtitles'],paths['timeline'],paths['words'],frame_file]
            for path in files:
                if not Path(path).is_file():raise FileNotFoundError(path)
                versions[str(path)]=_stamp(path)
            languages[code]={'actualVideo':str(video),'actualPptx':str(ppt),'actualFullWave':str(paths['audio']),'actualSrt':str(paths['subtitles']),'actualFrameClock':str(frame_file),'actualFrameClockSourceMethod':frame_source_method,'actualRetainedHistoricalClockPointer':composition.get('actualPacketFrameClock'),'actualFrames':clock['totalFrames'],'actualPcmSeconds':clock['actualAudioSeconds'],'actualSrtAndPptLiteralBodyMatched':True,'voiceSubcheckAcceptance':selection.get('voiceSubcheckAcceptance'),'actualUnresolvedVoiceItems':selection.get('unresolvedVoiceItems',[])}
        record={'taskId':task['id'],'lessonId':spec['id'],'actualContextDecision':decision,'actualPermission':permission,
            'actualKeepExistingPendingMedia':True,'actualLanguages':languages,'actualMediaVersions':versions,
            'disposition':'existing_produced_candidate_pending_review_media_retained','baselineFinalAcceptanceTransferred':False,
            'actualNewContentOrMediaChecksSkipped':False,'teacherAcceptance':'pending_user'}
        directory=self.folder(course_id)/'retained-candidate-media'/uuid.uuid4().hex[:12];path=directory/(spec['id']+'.json');write_json(path,record);record['actualRecord']=str(path);return record

    def _work(self, course_id, owner, phase,first_only=False,operation_id=None):
        lock_dir = self.app.settings.data_root/'mooc-locks'
        lock_dir.mkdir(parents=True, exist_ok=True)
        try:
            with (lock_dir/(course_id+'.lock')).open('a+') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                course = self.course(course_id, owner)
                if operation_id is None:operation_id=course.get('actualScheduledOperationId')
                if operation_id is not None:
                    operations=[r for r in course.get('pendingOperationChecks',[])if r['id']==operation_id]
                    if len(operations)!=1:raise ValueError('当前请求没有唯一的实际operationId。')
                    actual_request=json.loads((Path(operations[0]['directory'])/'request.json').read_text())
                    if actual_request.get('requestedChange')!=operations[0].get('requestedChange')or not actual_request.get('requestedChange'):
                        raise ValueError('当前operationId与原始实际修改请求不一致。')
                specs=course['plan']['lessons'][:1]if first_only else course['plan']['lessons']
                selected_ids={spec['id']for spec in specs}
                from .mooc_course_checks import mark_course_plan
                if len(course['plan']['lessons'])==len(course_lesson_ids(course)) and all(l['minutes']==15 for l in course['plan']['lessons']):
                    mark_course_plan(self.folder(course_id),course)
                completed = {}
                self._prepare_existing_reference_candidates(course_id,owner,course,selected_ids)
                if phase in {'content', 'all'}:
                    for spec in specs:
                        row = next(l for l in self.course(course_id, owner)['lessons'] if l['id'] == spec['id'])
                        from .mooc_dependencies import reference_ids,compare_references
                        refs=reference_ids(self.app.studio.root(row['taskId'])) if row.get('taskId') else []
                        context = lesson_context(course['plan'], spec['id'], completed, course['revision'], course['sources'],reference_ids=refs)
                        if row.get('content'):
                            existing=self.app.get_task(row['taskId']);comparison=compare_references(self.app.studio.root(existing['id']),context)
                            reuse=self._existing_task_reuse_decision(course_id,owner,self.course(course_id,owner),spec,existing,context,comparison,first_only)
                            write_json(self.folder(course_id)/'reference-validation'/(spec['id']+'-actual-context-reuse.json'),reuse)
                            if reuse['reuseActualBody']:
                                from .mooc_history import lecture_content_record
                                existing_root=self.app.studio.root(existing['id'])
                                completed[spec['id']]=lecture_content_record(existing_root,existing['id'],
                                    json.loads((existing_root/'s1/mooc/narrative.json').read_text()))
                                self._lesson_update(course_id,spec['id'],content=completed[spec['id']])
                                write_json(self.folder(course_id)/'reference-validation'/(spec['id']+'.json'),comparison)
                                self._lesson_update(course_id,spec['id'],status='completed' if existing['status']=='completed' else 'content_ready')
                                continue
                            from .mooc_revision import clone_task
                            release,_=clone_task(self.app,existing,owner)
                            self._bind_actual_candidate_release(course_id,owner,spec['id'],existing,release,operation_id=operation_id)
                            self._lesson_update(course_id,spec['id'],taskId=release['id'],content=None,status='generating_content')
                            row={**row,'taskId':release['id'],'content':None}
                        if not row.get('taskId'):
                            inputs = {'topic': spec['title'], 'totalPages': course['pagesPerLesson'] or spec['minutes'],
                                      'autoPageCount':course['pagesPerLesson'] is None,
                                      'durationMinutes': spec['minutes'], 'targetLearners': course['plan']['audience'],
                                      'requirements': '\n'.join([*course['plan'].get('globalRequirements', []),
                                                                 spec['objective'], spec['requirements'], *spec['examples']]),
                                      'moocCourseId': course_id, 'moocLessonId': spec['id'], 'moocContext': context,
                                      'moocContentPause': True, 'enableManim': True,
                                      'moocAcceptanceScope':'first_lecture'if first_only else'course',
                                      'pptGenerator': 'deeppresenter-native'}
                            task = self.app.add_task({'name': spec['title'], 'mode': 'topic', 'inputs': inputs,
                                'sourceLanguage': course['plan']['language'], 'targetLanguages': course['targetLanguages'],
                                'templateId': course.get('templateId'), 'autoExecute': False}, owner)
                            self.app.mutate_task(task['id'], lambda t, d: t.update(sourceLanguage=SUPPORTED_LANGUAGES[course['plan']['language']]))
                            self._lesson_update(course_id, spec['id'], taskId=task['id'], status='generating_content')
                        else:
                            task = self.app.get_task(row['taskId'])
                            def refresh_context(value, data):
                                value['inputs'].update(moocContext=context,
                                    moocAcceptanceScope='first_lecture'if first_only else'course',
                                    requirements='\n'.join([*course['plan'].get('globalRequirements', []),
                                                            spec['objective'], spec['requirements'], *spec['examples']]),
                                    pptGenerator='deeppresenter-native')
                            self.app.mutate_task(task['id'], refresh_context)
                        self.update(course_id, lambda r: r.update(currentLesson=spec['id'], currentStep='课件、讲稿与分镜'))
                        task = self.app.execute_task(task['id'], start_stage=1, asynchronous=False)
                        if task['status'] != 'content_ready':
                            raise ValueError(task.get('error', {}).get('message') or '本讲内容尚未完成：'+task['status'])
                        require_lecture_acceptance(self.app.studio.root(task['id']))
                        if phase=='all':task=self._prepare_lecture_speech(course_id,spec,task)
                        narrative = self.app.studio.root(task['id'])/'s1/mooc/narrative.json'
                        data = json.loads(narrative.read_text())
                        from .mooc_history import lecture_content_record
                        content = lecture_content_record(self.app.studio.root(task['id']),task['id'],data)
                        completed[spec['id']] = content
                        self._lesson_update(course_id, spec['id'], content=content, status='content_ready')
                course = self.course(course_id, owner)
                if any(not row.get('content')for row in course['lessons']if row['id']in selected_ids):
                    raise ValueError('本次执行的讲次内容尚未全部生成，不能开始完整媒体生成。')
                if phase in {'media', 'all'}:
                    # Finish real speech for every lecture before the GPU stage.
                    # Actual revised predecessor content is propagated in order.
                    actual_completed={}
                    for spec in specs:
                        row=next(v for v in self.course(course_id,owner)['lessons'] if v['id']==spec['id'])
                        task=self.app.get_task(row['taskId'])
                        from .mooc_dependencies import reference_ids,compare_references
                        context=lesson_context(course['plan'],spec['id'],actual_completed,course['revision'],course['sources'],
                            reference_ids=reference_ids(self.app.studio.root(task['id'])))
                        comparison=compare_references(self.app.studio.root(task['id']),context)
                        reuse=self._existing_task_reuse_decision(course_id,owner,self.course(course_id,owner),spec,task,context,comparison,first_only)
                        candidate_reuse=None
                        if not reuse['reuseActualBody']:
                            from .mooc_revision import clone_task
                            base_task=task;task,_=clone_task(self.app,task,owner)
                            self._bind_actual_candidate_release(course_id,owner,spec['id'],base_task,task,operation_id=operation_id)
                            self.app.mutate_task(task['id'],lambda value,data:value['inputs'].update(moocContext=context))
                            self._lesson_update(course_id,spec['id'],taskId=task['id'],content=None,status='waiting_reference_review')
                            task=self.app.execute_task(task['id'],start_stage=1,asynchronous=False)
                            if task['status']!='content_ready':raise ValueError('前置内容变更后的教学修订未通过。')
                        if reuse['reuseActualBody']:candidate_reuse=self._retained_candidate_media(course_id,owner,self.course(course_id,owner),spec,task,context,comparison,first_only)
                        task=self._prepare_lecture_speech(course_id,spec,task,candidate_reuse=candidate_reuse)
                        narrative=json.loads((self.app.studio.root(task['id'])/'s1/mooc/narrative.json').read_text())
                        from .mooc_history import lecture_content_record
                        content=lecture_content_record(self.app.studio.root(task['id']),task['id'],narrative)
                        actual_completed[spec['id']]=content
                        self._lesson_update(course_id,spec['id'],content=content)
                    course=self.course(course_id,owner)
                    self._select_actual_sync_points(course_id,owner)
                    media_completed={}
                    for original_row in course['lessons']:
                        if original_row['id']not in selected_ids:continue
                        row=next(value for value in self.course(course_id,owner)['lessons'] if value['id']==original_row['id'])
                        task = self.app.get_task(row['taskId']);spec=next(value for value in course['plan']['lessons'] if value['id']==row['id'])
                        from .mooc_dependencies import reference_ids,compare_references
                        latest_context=lesson_context(course['plan'],row['id'],media_completed,course['revision'],course['sources'],
                            reference_ids=reference_ids(self.app.studio.root(task['id'])))
                        comparison=compare_references(self.app.studio.root(task['id']),latest_context)
                        reuse=self._existing_task_reuse_decision(course_id,owner,self.course(course_id,owner),spec,task,latest_context,comparison,first_only)
                        if not reuse['reuseActualBody']:
                            from .mooc_revision import clone_task
                            base_task=task;task,_=clone_task(self.app,task,owner)
                            self._bind_actual_candidate_release(course_id,owner,row['id'],base_task,task,operation_id=operation_id)
                            self.app.mutate_task(task['id'],lambda value,data:value['inputs'].update(moocContext=latest_context))
                            self._lesson_update(course_id,row['id'],taskId=task['id'],content=None,status='waiting_reference_review')
                            task=self.app.execute_task(task['id'],start_stage=1,asynchronous=False)
                            if task['status']!='content_ready':raise ValueError('前置实际成片中的对象或布局改变后，本讲引用尚未通过重新审查。')
                            task=self._prepare_lecture_speech(course_id,spec,task)
                            narrative=json.loads((self.app.studio.root(task['id'])/'s1/mooc/narrative.json').read_text())
                            from .mooc_history import lecture_content_record
                            self._lesson_update(course_id,row['id'],content=lecture_content_record(self.app.studio.root(task['id']),task['id'],narrative),status='speech_ready')
                            self._select_actual_sync_points(course_id,owner)
                        candidate_reuse=self._retained_candidate_media(course_id,owner,self.course(course_id,owner),spec,task,latest_context,comparison,first_only)if reuse['reuseActualBody']else None
                        if candidate_reuse is not None:
                            from .mooc_history import lecture_content_record
                            narrative=json.loads((self.app.studio.root(task['id'])/'s1/mooc/narrative.json').read_text())
                            content=lecture_content_record(self.app.studio.root(task['id']),task['id'],narrative)
                            media_completed[row['id']]=content;self._lesson_update(course_id,row['id'],content=content,status='generated_pending_review',actualRetainedCandidateMedia=candidate_reuse['actualRecord'])
                            continue
                        if task['status'] == 'completed':
                            require_lecture_acceptance(self.app.studio.root(task['id']),phase='final')
                            narrative=json.loads((self.app.studio.root(task['id'])/'s1/mooc/narrative.json').read_text())
                            from .mooc_history import lecture_content_record
                            content=lecture_content_record(self.app.studio.root(task['id']),task['id'],narrative)
                            media_completed[row['id']]=content;self._lesson_update(course_id,row['id'],content=content)
                            continue
                        self._lesson_update(course_id, row['id'], status='generating_media')
                        self.update(course_id, lambda r: r.update(currentLesson=row['id'], currentStep='翻译、配音、动画与视频'))
                        for final_attempt in range(4):
                            resume_stage=max(4,row.get('resumeStage',4))
                            if task.get('outputs',{}).get('s5',{}).get('actualNormalCandidateGeneration')is True:
                                from .mooc_reviewed_final_records import reviewed_final_import_for_worker
                                output=task['outputs']['s5']['languages'][task['inputs']['moocContext']['language']]
                                consumed=reviewed_final_import_for_worker(self.app.pipeline_runner,task,self.app.studio.root(task['id']),
                                    task['inputs']['moocContext']['language'],self.app.pipeline_runner._resolve_asset(output['video']))
                                if consumed is not None:resume_stage=5
                            self.app.mutate_task(task['id'],lambda value,data:value['inputs'].update(moocSpeechPause=False))
                            task = self.app.execute_task(task['id'], start_stage=resume_stage, asynchronous=False)
                            if task['status']=='completed' or final_attempt==3:break
                            if task.get('outputs',{}).get('s5',{}).get('actualNormalCandidateGeneration')is True:
                                # This real candidate retains its explicit final gate result.
                                break
                            revised=self._regenerate_actual_final_content(course_id,owner,spec,task,media_completed,operation_id=operation_id)
                            if revised is None:break
                            task=revised;row=next(value for value in self.course(course_id,owner)['lessons']if value['id']==spec['id'])
                        self._lesson_update(course_id, row['id'], status=task['status'])
                        if task['status'] != 'completed':
                            self.update(course_id, lambda r: r.update(status=task['status'], error=task.get('error')))
                            return
                        require_lecture_acceptance(self.app.studio.root(task['id']), phase='final')
                        final_history=self.app.studio.root(task['id'])/'s1/mooc/final-content-repair-history.json'
                        if final_history.is_file():
                            history=json.loads(final_history.read_text())
                            for record in history:
                                if record.get('acceptance')=='pending_new_content_speech_and_full_final_video_review':
                                    record.update(acceptance='resolved_after_new_actual_full_video_checks',
                                        actualFinalReview=str(self.app.studio.root(task['id'])/'mooc-checks/acceptance.json'))
                            write_json(final_history,history)
                        narrative=json.loads((self.app.studio.root(task['id'])/'s1/mooc/narrative.json').read_text())
                        from .mooc_history import lecture_content_record
                        content=lecture_content_record(self.app.studio.root(task['id']),task['id'],narrative)
                        media_completed[row['id']]=content;self._lesson_update(course_id,row['id'],content=content)
                    if first_only:
                        self._finish_actual_operations(course_id,owner,operation_id=operation_id)
                        from .mooc_lecture_acceptance import aggregate_first_lecture_checks
                        aggregate_first_lecture_checks(self.app,course_id,owner)
                        self.update(course_id,lambda value:value.update(status='first_lecture_ready',
                            currentStep='第一讲成片检查通过，继续进行真实修改与交付验收',teacherAcceptance='pending'))
                        return
                    current=self.course(course_id,owner)
                    candidate_mode=current.get('options',{}).get('candidateOperationAuthorization')is not None
                    if candidate_mode:self._finish_actual_operations(course_id,owner,operation_id=operation_id)
                    from .mooc_course_checks import aggregate_course_checks
                    aggregate_course_checks(self.folder(course_id),current,
                        {l['id']:self.app.studio.root(l['taskId']) for l in current['lessons']},self.app.pipeline_runner.gateway.settings.gateway_model)
                    if not candidate_mode:self._finish_actual_operations(course_id,owner,operation_id=operation_id)
                    require_course_acceptance(self.folder(course_id), self.course(course_id, owner))
                    self.update(course_id, lambda r: r.update(status='waiting_review', currentStep='逐讲成片审查通过，等待整课交付检查',
                                                              teacherAcceptance='pending'))
                else:
                    self.update(course_id, lambda r: r.update(status='content_ready',
                        currentStep='第一讲课件与讲稿已完成'if first_only else'课件与讲稿已完成'))
        except BlockingIOError:
            return
        except AcceptanceError as error:
            self.update(course_id, lambda r: r.update(status='waiting_review', error={'message': str(error)[:2000]},
                                                      currentStep='课程审查尚未通过'))
        except Exception as error:
            self.update(course_id, lambda r: r.update(status='failed', error={'message': str(error)[:1000]},
                                                      currentStep='需要处理后继续'))

    def preview(self, course_id, owner, payload):
        course = self.course(course_id, owner)
        row = next((l for l in course['lessons'] if l['id'] == payload.get('lessonId')), None)
        if not row or not row.get('taskId'):
            raise ValueError('请先完成本讲内容。')
        task = self.app.studio.task(row['taskId'], owner, 'edit')
        root = self.app.studio.root(task['id'])
        narrative = json.loads((root/'s1/mooc/narrative.json').read_text())
        page = next((p for p in narrative['pages'] if p['page_id'] == payload.get('page')), None)
        if not page or page['kind'] != 'manim':
            raise ValueError('此页尚未设置 Manim 动画。')
        result = render_scene(page['scene'], root/'s1/mooc/previews'/f"page-{page['page_id']:03d}")
        return {**result, **{k: self.app.pipeline_runner._url(result[k]) for k in
                ('video', 'keyframe', 'source', 'scene', 'timing', 'renderedTiming')}}

    def edit_page(self, course_id, owner, payload):
        course = self.course(course_id, owner)
        if course['status'] == 'running':
            raise ValueError('课程正在执行，完成当前阶段后再修改。')
        row = next((l for l in course['lessons'] if l['id'] == payload.get('lessonId')), None)
        if not row or not row.get('taskId'):
            raise ValueError('本讲尚未生成内容。')
        task = self.app.studio.task(row['taskId'], owner, 'edit')
        root = self.app.studio.root(task['id'])
        narrative_path = root/'s1/mooc/narrative.json'
        old = json.loads(narrative_path.read_text())
        page = next((p for p in old['pages'] if p['page_id'] == payload.get('page')), None)
        if not page:
            raise ValueError('修改页码不存在。')
        if payload.get('revision') != old.get('revision', 0):
            raise ValueError('页面内容已更新，请刷新。')
        if old.get('schemaVersion')==2:
            return self._schedule_joint_edit(course_id,owner,course,row,task,payload)
        revised = copy.deepcopy(old)
        target = next(p for p in revised['pages'] if p['page_id'] == page['page_id'])
        supplied = payload.get('pageContent')
        if payload.get('instruction'):
            instruction = _text(payload['instruction'], 4000, '页面修改要求')
            from .mooc_narrative import validate_narrative
            def validate_edit(value):
                for item in value.get('pages', []):
                    if item.get('page_id') != page['page_id']:
                        original = next((p for p in old['pages'] if p['page_id'] == item.get('page_id')), None)
                        for field in ('kind', 'purpose', 'script_text', 'concepts', 'scene'):
                            before, after = original.get(field) if original else None, item.get(field)
                            if field == 'scene' and before is not None and after is not None:
                                before, after = validate_scene(before), validate_scene(after)
                            if original is None or before != after:
                                raise ValueError('局部修改更改了其他页面。')
                source = json.loads((root/'s1/course_structure.json').read_text())
                return validate_narrative(value, source['pages'], task['inputs']['moocContext'])
            with self.app.pipeline_runner.resources.acquire('language'):
                revised = checked_json(authoring_gateway(self.app.pipeline_runner.mooc_gateway()),
                    'Revise exactly the selected teaching page according to the owner instruction. '
                    'Return the entire narrative JSON with the same page IDs and preserve all other pages. '
                    'Update narration, mathematical parameters, visual steps and affected exact concept quotes together. '
                    'Every animation cue must occur at the beginning of a separate spoken sentence. '
                    'For visual-only layout changes use scene.layout fontScale, offsetX, offsetY or accent; '
                    'preserve the narration and mathematical parameters when the instruction does not change them. '
                    'Preserve shared definitions and source conditions.\n'+json.dumps({'instruction': instruction,
                        'selectedPage': page['page_id'], 'narrative': old,
                        'courseContext': task['inputs']['moocContext']}, ensure_ascii=False),
                    validate_edit, root/'s1/mooc/edits'/uuid.uuid4().hex[:12],
                    reasoning_effort='high', max_output_tokens=24000)
            supplied = next(p for p in revised['pages'] if p['page_id'] == page['page_id'])
            target = supplied
        if not isinstance(supplied, dict):
            raise ValueError('请提供页面修改内容。')
        for name in ('kind', 'purpose', 'script_text', 'concepts', 'scene'):
            if name in supplied:
                target[name] = copy.deepcopy(supplied[name])
        from .mooc_narrative import validate_narrative, apply_narrative
        structure_path = root/'s1/course_structure.json'
        structure = json.loads(structure_path.read_text())
        supplied_summary = payload.get('contentSummary')
        if supplied_summary is not None:
            supplied_summary = _text(supplied_summary, 4000, '本讲内容摘要')
        if (target['script_text'] != page['script_text'] or supplied_summary is not None) and not payload.get('instruction'):
            from .mooc_plan import validate_coverage
            updated_pages = [{**p, 'script_text': target['script_text'] if p['page_id'] == page['page_id'] else p['script_text']}
                             for p in structure['pages']]
            def validate_updated_coverage(value):
                return validate_coverage(value, updated_pages, task['inputs']['moocContext']['lesson'])
            coverage = None
            if supplied_summary is not None:
                try:
                    coverage = validate_updated_coverage({'summary': supplied_summary,
                        'conceptReferences': old['conceptReferences']})
                except ValueError:
                    pass
            if coverage is None:
                with self.app.pipeline_runner.resources.acquire('language'):
                    coverage = checked_json(self.app.pipeline_runner.mooc_gateway(),
                    'Read the owner-edited lecture without rewriting it. Return JSON {"summary":"actual content",'
                    '"conceptReferences":[{"concept":"planned name","page":1,"quote":"exact original text"}]}. '
                    'Cover the newly introduced lecture concepts using exact quotations from actual page text.\n'
                    +json.dumps({'pages': updated_pages, 'lesson': task['inputs']['moocContext']['lesson']}, ensure_ascii=False),
                    validate_updated_coverage, root/'s1/mooc/coverage-edits'/uuid.uuid4().hex[:12],
                        reasoning_effort='high', max_output_tokens=4000)
                if supplied_summary is not None:
                    coverage['summary'] = supplied_summary
            revised.update(coverage)
        revised = validate_narrative(revised, structure['pages'], task['inputs']['moocContext'])
        revised['revision'] = old.get('revision', 0)+1
        script_changed = page['script_text'] != target['script_text']
        before_scene = validate_scene(page['scene']) if page.get('scene') else {}
        after_scene = validate_scene(target['scene']) if target.get('scene') else {}
        display_labels = {'inputLabels', 'weightLabels', 'outputSymbol'}
        before_math = {k: v for k, v in before_scene.get('parameters', {}).items() if k not in display_labels}
        after_math = {k: v for k, v in after_scene.get('parameters', {}).items() if k not in display_labels}
        context_fields = ('summary', 'coveredConcepts', 'conceptReferences')
        content_changed = before_math != after_math or any(old.get(k) != revised.get(k) for k in context_fields)
        original_task_id = task['id']
        if task.get('status') == 'completed':
            from .course_revisions import create_revision
            change = {'page': page['page_id'], 'language': 'source',
                      'kind': 'script' if script_changed else 'layout'}
            if script_changed:
                change['text'] = target['script_text']
            revision = create_revision(self.app, task, owner, [change], execute=False)
            task = self.app.get_task(revision['task']['id'])
            root = self.app.studio.root(task['id'])
            structure_path = root/'s1/course_structure.json'
            narrative_path = root/'s1/mooc/narrative.json'
            structure = json.loads(structure_path.read_text())
        version_dir = root/'s1/mooc/versions'/str(revised['revision'])
        preview_folder = root/'s1/mooc/previews'/f"page-{page['page_id']:03d}"
        if preview_folder.is_dir():
            shutil.copytree(preview_folder, version_dir/'before-preview', dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns('tmp', 'cache'))
        write_json(version_dir/'before.json', old)
        write_json(version_dir/'after.json', revised)
        write_json(narrative_path, revised)
        updated = apply_narrative(structure, revised)
        write_json(structure_path, updated)
        from .narration import export_lecture_text
        from .pptx_notes import write_speaker_notes
        export_lecture_text(updated, root/'s1/lecture.txt')
        write_speaker_notes(root/'s1/generated.pptx', updated['pages'])
        start_stage = 5 if not script_changed and all(task.get('outputs', {}).get('s'+str(i)) for i in range(1, 5)) else 2
        def invalidate(value, data):
            value.setdefault('revisionHistory', []).append({'savedAt': utc_now(), 'page': page['page_id'],
                         'beforeRevision': old.get('revision', 0), 'afterRevision': revised['revision'],
                         'startStage': start_stage, 'scope': 'narration_and_media' if script_changed else 'visual_composition'})
            value['status'] = 'content_ready' if script_changed else 'needs_regeneration'
            value['inputs']['moocResumeStage'] = start_stage
            for stage in range(start_stage, 6):
                value.get('outputs', {}).pop('s'+str(stage), None)
                value['stages'][stage-1].update(status='waiting', progress=0)
            value.get('outputs', {}).pop('result', None)
        self.app.mutate_task(task['id'], invalidate)
        content = {k: revised[k] for k in ('summary', 'coveredConcepts', 'conceptReferences', 'reviewMode')}
        self._lesson_update(course_id, row['id'], taskId=task['id'], content=content, status='content_ready', resumeStage=start_stage)
        affected = set()
        if content_changed:
            affected = {l['id'] for l in course['plan']['lessons'] if row['id'] in l['dependsOn']}
            while True:
                expanded = affected | {l['id'] for l in course['plan']['lessons'] if set(l['dependsOn']) & affected}
                if expanded == affected:
                    break
                affected = expanded
        def update_course(value):
            value.setdefault('pageRevisions', []).append({'lessonId': row['id'], 'page': page['page_id'],
                'beforeTaskId': original_task_id, 'afterTaskId': task['id'], 'revision': revised['revision'],
                'affectedLessons': sorted(affected), 'savedAt': utc_now()})
            for dependent in value['lessons']:
                if dependent['id'] in affected:
                    value.setdefault('retainedLessons', []).append(copy.deepcopy(dependent))
                    dependent.update(taskId=None, content=None, status='waiting_dependency_update')
            value.update(status='planned' if affected else 'content_ready', teacherAcceptance='pending',
                         affectedLessons=sorted(affected))
            previous_export = value.pop('export', None)
            if previous_export:
                value.setdefault('exportHistory', []).append(previous_export)
        self.update(course_id, update_course)
        return {'revision': revised['revision'], 'startStage': start_stage, 'updatedPage': page['page_id'],
                'preservedStages': ['S'+str(s) for s in range(1, start_stage)], 'affectedLessons': sorted(affected),
                'taskId': task['id']}

    def _schedule_joint_edit(self,course_id,owner,course,row,task,payload):
        from .mooc_revision import edit_joint,clone_task
        directory=self.folder(course_id)/'page-edits'/uuid.uuid4().hex[:12]
        write_json(directory/'request.json',payload)
        def worker():
            try:
                original=json.loads((self.app.studio.root(task['id'])/'s1/mooc/joint-plan.json').read_text())
                from .mooc_execution_scope import joint_current_scope_requirement_view
                original,scope_view=joint_current_scope_requirement_view(original,course['plan'])
                if scope_view:write_json(directory/'actual-current-user-scope-requirement-view.json',scope_view)
                with self.app.pipeline_runner.resources.acquire('language'):
                    revised,changes=edit_joint(original,payload['page'],payload,self.app.pipeline_runner.mooc_gateway(),directory)
                from .mooc_operation_checks import _numeric_values
                before_page=next(page for page in original['pages']if page['page_id']==payload['page'])
                after_page=next(page for page in revised['pages']if page['page_id']==payload['page'])
                parameter_change=_numeric_values([obj.get('semanticValues')for obj in before_page['visualObjects']])!=_numeric_values([obj.get('semanticValues')for obj in after_page['visualObjects']])
                kind='parameter' if parameter_change else 'script' if before_page['script_text']!=after_page['script_text'] else 'layout'
                operation=self._capture_actual_operation(course_id,owner,kind,row['id'],payload['page'],
                    requested_change={key:copy.deepcopy(payload[key])for key in ('instruction','pageContent','contentSummary','changeKind')if key in payload})
                release,root=clone_task(self.app,task,owner)
                operation=self._bind_actual_candidate_release(course_id,owner,row['id'],task,release,operation)
                write_json(root/'s1/mooc/joint-override.json',revised)
                write_json(root/'s1/mooc/pending-content-repair.json',{'ownerRequest':payload,'actualChanges':changes})
                write_json(root/'mooc-checks/acceptance.json',pending_report(release['id'],revised['contentRevision']))
                before={p['page_id']:p for p in original['pages']};scope=[]
                for page in revised['pages']:
                    if page['page_id'] in changes['changedPages']:
                        scope.append({'page':page['page_id'],'language':'source',
                            'kind':'script' if page['script_text']!=before[page['page_id']]['script_text'] else 'layout'})
                self.app.mutate_task(release['id'],lambda value,data:value['inputs'].update(repairScope=scope))
                semantic=any(p['script_text']!=before[p['page_id']]['script_text'] or p['claims']!=before[p['page_id']]['claims'] for p in revised['pages'])
                affected=set()
                if semantic:
                    affected={l['id'] for l in course['plan']['lessons'] if row['id'] in l['dependsOn']}
                    while True:
                        more=affected|{l['id'] for l in course['plan']['lessons'] if set(l['dependsOn'])&affected}
                        if more==affected:break
                        affected=more
                def update(value):
                    if operation:
                        value.setdefault('pendingOperationChecks',[]).append(operation)
                        value['actualScheduledOperationId']=operation['id']
                    value.setdefault('retainedLessons',[]).append(copy.deepcopy(row))
                    current=next(l for l in value['lessons'] if l['id']==row['id'])
                    current.update(taskId=release['id'],content=None,status='needs_regeneration',resumeStage=1)
                    for dependent in value['lessons']:
                        if dependent['id'] in affected:
                            value['retainedLessons'].append(copy.deepcopy(dependent))
                            dependent.update(status='waiting_reference_review')
                    value.setdefault('pageRevisions',[]).append({**changes,'kind':kind,'lessonId':row['id'],'beforeTaskId':task['id'],
                        'afterTaskId':release['id'],'affectedLessons':sorted(affected),'savedAt':utc_now()})
                    if value.get('export'):value.setdefault('exportHistory',[]).append(value.pop('export'))
                    value.update(teacherAcceptance='pending',currentStep='按实际引用更新课件、讲稿与相关媒体')
                self.update(course_id,update)
                write_json(self.folder(course_id)/'course-acceptance.json',pending_report(course_id,course['revision']))
                self._work(course_id,owner,'all',course.get('executionScope')=='first_lecture',operation['id']if operation is not None else None)
            except Exception as error:
                write_json(directory/'failure.json',{'message':str(error)})
                self.update(course_id,lambda value:value.update(status='failed',error={'message':str(error)},currentStep='局部修改尚未通过重新生成与检查'))
        with self._lock:
            active=self._threads.get(course_id)
            if active and active.is_alive():raise ValueError('课程正在执行，不能同时修改共同教学内容。')
            self.update(course_id,lambda value:value.update(status='running',workerPid=os.getpid(),phase='revision',
                currentLesson=row['id'],currentStep='分析具体教学引用与修改范围',error=None))
            thread=threading.Thread(target=worker,daemon=True);self._threads[course_id]=thread;thread.start()
        return {'accepted':True,'status':'revision_scheduled','startStage':1,'updatedPage':payload['page'],
                'retainedTaskId':task['id'],'courseId':course_id}

    def export(self, course_id, owner, *, allow_unresolved_p0=False):
        course = self.course(course_id, owner)
        if not course['lessons']:
            raise ValueError('课程方案尚未生成完成。')
        from .risk_publication import publication_check
        gate = publication_check(self.app, self.course(course_id, owner), first_only=False, allow_unresolved_p0=allow_unresolved_p0)
        if gate['blocked']:
            return gate
        course_review = require_course_acceptance(self.folder(course_id), course)
        files = []
        catalog = []
        for row in course['lessons']:
            if not row.get('taskId'):
                raise ValueError('整课尚有未生成讲次。')
            task = self.app.studio.task(row['taskId'], owner, 'edit')
            if task['status'] != 'completed':
                raise ValueError('请先完成所有讲次的视频，再导出整课。')
            owned = self.app.studio.root(task['id']).resolve()
            require_lecture_acceptance(owned, phase='final')
            for code in course['targetLanguages']:
                output = task.get('outputs', {}).get('s5', {}).get('languages', {}).get(code, {})
                lesson_files = {}
                for key, name in [('video', 'course.mp4'), ('coursePptx', 'course.pptx'),
                                  ('lectureScript', 'lecture.txt'), ('srt', 'subtitles.srt'), ('audio', 'audio.wav')]:
                    url = (task.get('outputs', {}).get('s3', {}).get('languages', {}).get(code, {}).get('fullAudio')
                           if key == 'audio' else output.get(key))
                    if not isinstance(url, str) or not url.startswith('/artifacts/'):
                        raise ValueError('讲次交付文件不完整：'+row['id']+' '+name)
                    path = (self.app.settings.artifact_root/url.removeprefix('/artifacts/')).resolve()
                    if owned not in path.parents or not path.is_file() or not path.stat().st_size:
                        raise ValueError('交付文件不属于当前讲次或已不存在。')
                    relative = row['id']+'/'+code+'/'+name
                    files.append((relative, path))
                    lesson_files[key] = relative
                for folder in [owned/'s1/mooc', owned/'s5'/code/'mooc-manim']:
                    joint_path=owned/'s1/mooc/joint-plan.json'
                    if joint_path.is_file() and json.loads(joint_path.read_text()).get('schemaVersion')==2:
                        break
                    if folder.is_dir():
                        for path in folder.rglob('*'):
                            if path.is_file() and path.suffix in {'.py', '.json', '.png', '.mp4'} and not any(
                                    x in {'model-requests', 'alignment-requests', 'edits', 'coverage-edits', 'tmp', 'cache'} for x in path.relative_to(folder).parts):
                                resolved = path.resolve()
                                if owned not in resolved.parents:
                                    raise ValueError('动画源文件越出当前讲次目录。')
                                relative = row['id']+'/'+code+'/sources/'+str(path.relative_to(owned))
                                files.append((relative, resolved))
                if joint_path.is_file() and json.loads(joint_path.read_text()).get('schemaVersion')==2:
                    from .mooc_delivery import native_source_files
                    files.extend((row['id']+'/'+code+'/'+name,path) for name,path in native_source_files(owned,code))
                spec=next(value for value in course['plan']['lessons'] if value['id']==row['id'])
                duration_file=owned/'mooc-checks'/f'final-duration-{code}.json'
                actual_duration=json.loads(duration_file.read_text()) if duration_file.is_file() else None
                catalog.append({'lesson': row['id'], 'title': task['name'], 'language': code, 'files': lesson_files,
                    'objective':spec['objective'],'prerequisites':spec['dependsOn'],'sourceTaskId':task['id'],
                    'actualDurationReview':actual_duration,'acceptance':'all_lecture_automatic_checks_passed',
                    'humanAcceptance':course['teacherAcceptance']})
        root = self.folder(course_id)
        root.mkdir(parents=True, exist_ok=True)
        destination = root/f"whole-course-r{course['revision']}-{uuid.uuid4().hex[:8]}.zip"
        inspection = root/(destination.stem+'-inspection.json')
        from .mooc_delivery import course_delivery_records
        files.extend(course_delivery_records(root,course,course_review,root/'delivery-records'/destination.stem,
            self.app.pipeline_runner._url(inspection)))
        pending = destination.with_suffix('.pending.zip')
        with zipfile.ZipFile(pending, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('course.json', json.dumps({'title': course['plan']['title'], 'revision': course['revision'],
                                'plan': course['plan'], 'lessons': catalog, 'teacherAcceptance': course['teacherAcceptance']},
                                ensure_ascii=False, indent=2))
            for name, path in dict(files).items():
                archive.write(path, name)
        pending.replace(destination)
        from .mooc_delivery import inspect_extracted_archive
        opened=inspect_extracted_archive(destination,files,root/'extracted-deliveries'/destination.stem,catalog)
        write_json(inspection,opened)
        course_review['checks']['Q20'] = check_record('Q20', 'passed', method=opened['method'],
                                                     artifacts=[destination, inspection])
        write_json(root/'course-acceptance.json', course_review)
        require_course_acceptance(root, course, include_delivery=True)
        result = {'download': self.app.pipeline_runner._url(destination), 'bytes': destination.stat().st_size,
                  'inspection':self.app.pipeline_runner._url(inspection),
                  'acceptanceReport':self.app.pipeline_runner._url(root/'course-acceptance.json'),
                  'lessonCount': len(course['lessons']), 'revision': course['revision'],
                  'createdAt': utc_now(), 'teacherAcceptance': course['teacherAcceptance']}
        def remember(row):
            if row.get('export'):
                row.setdefault('exportHistory', []).append(row['export'])
            row['export'] = result
        self.update(course_id, remember)
        return result

    def get(self, handler, path, query):
        if not path.startswith('/v1/mooc/'):
            return False
        owner = handler._user_id(required=True)
        if path == '/v1/mooc/courses':
            rows = self.records().values()
            result = [{k: r[k] for k in ('id', 'request', 'plan', 'revision', 'status', 'updatedAt')}
                      for r in rows if r['createdBy'] == owner]
        elif match := re.fullmatch(r'/v1/mooc/courses/([^/]+)', path):
            result = self.detail(match[1], owner)
        else:
            return False
        handler._json(200, result)
        return True

    def post(self, handler, path, payload):
        if not path.startswith('/v1/mooc/'):
            return False
        owner = handler._agreement_user()
        if path == '/v1/mooc/courses':
            result = self.create(owner, payload)
        elif match := re.fullmatch(r'/v1/mooc/courses/([^/]+)/(plan|launch|preview|page|export|export-first-lecture|resume-plan|review-records)', path):
            cid, action = match.groups()
            override = payload.get('allowUnresolvedP0',False)
            if action in {'export','export-first-lecture'} and type(override) is not bool:
                handler._json(422,{'error':'allowUnresolvedP0 必须是布尔值'})
                return True
            result = (self.import_reviewed_final_records(cid,owner,payload)if action=='review-records'else
                      self.resume_plan(cid,owner) if action=='resume-plan' else
                      self.save_plan(cid, owner, payload) if action == 'plan' else
                      self.launch(cid, owner, payload) if action == 'launch' else
                      self.preview(cid, owner, payload) if action == 'preview' else
                      self.edit_page(cid, owner, payload) if action == 'page' else
                      self.export_first_lecture(cid,owner,allow_unresolved_p0=override)if action=='export-first-lecture'else self.export(cid, owner,allow_unresolved_p0=override))
            if action in {'export','export-first-lecture'} and result.get('blocked'):
                handler._json(409,dict(result,error='当前讲次含未处理的 P0 风险，导出已拦截'))
                return True
        else:
            return False
        handler._json(200, result)
        return True

    def import_reviewed_final_records(self,course_id,owner,payload):
        from .mooc_reviewed_final_records import import_reviewed_final_records
        return import_reviewed_final_records(self.app,course_id,owner,payload)

    def export_first_lecture(self,course_id,owner,*,allow_unresolved_p0=False):
        from .risk_publication import publication_check
        gate = publication_check(self.app, self.course(course_id, owner), first_only=True, allow_unresolved_p0=allow_unresolved_p0)
        if gate['blocked']:
            return gate

        from .mooc_lecture_delivery import export_first_lecture
        return export_first_lecture(self.app,course_id,owner)
