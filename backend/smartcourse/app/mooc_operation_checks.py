"""Verify edits against the real accepted current-scope media and references."""
from __future__ import annotations

from .mooc_execution_scope import course_lesson_ids,operation_scope_name,snapshot_scope_name

from .selected_media import selected_speech_paths

import copy
import json
from pathlib import Path

from .mooc_acceptance import require_lecture_acceptance,check_record,read_report,AcceptanceError
from .mooc_media import _stamp
from .mooc_manim import write_json


def read_candidate_operation_authority(course,path):
    path=Path(path).resolve();authority=json.loads(path.read_text())
    if(authority.get('mode')!='explicit_independent_candidate_operation'or
       authority.get('activeLessonIds')!=list(course_lesson_ids(course))or
       authority.get('allowProducedCandidateEditing')is not True or
       authority.get('baselineFinalAcceptanceTransferred')is not False or
       not authority.get('actualUserInstruction')or
       not isinstance(authority.get('actualExternalSourceMappings'),dict)):
        raise ValueError('候选修改快照缺少明确的实际授权、当前范围或外置来源映射。')
    return path,authority


def actual_candidate_task_authorization(app,course,owner,row,authority,authority_path):
    """Authorize only the exact server-bound pending release or its completed candidate record."""
    tid=row['taskId'];lesson=row['id'];authority_path=Path(authority_path).resolve()
    if course.get('createdBy')!=owner or lesson not in course_lesson_ids(course):
        raise ValueError('候选版本的所属账户或当前讲次范围不匹配。')
    task=app.studio.task(tid,owner,'edit')
    if task.get('createdBy')!=owner:raise ValueError('候选任务不属于当前实际账户。')
    checked_release=actual_checked_baseline_release(app,course,owner,tid)
    if checked_release is not None:return checked_release
    allowed=set(authority.get('actualTaskIds',[]))
    if tid in allowed:return {'mode':'explicit_original_task','taskId':tid,'originalAuthorization':str(authority_path)}
    chain=[];visited=set();current=task
    while current['id']not in allowed:
        cid=current['id']
        if cid in visited:raise ValueError('候选修订来源包含循环。')
        visited.add(cid);root=app.studio.root(cid).resolve();origin_file=root/'revision-origin.json'
        if not origin_file.is_file():raise ValueError('新候选任务缺少真实revision-origin记录。')
        origin=json.loads(origin_file.read_text());base_id=current.get('baseTaskId')
        if not base_id or origin.get('baseTaskId')!=base_id or origin.get('currentTaskId')!=cid:
            raise ValueError('真实clone任务与revision-origin的来源任务不一致。')
        base=app.studio.task(base_id,owner,'edit');base_root=app.studio.root(base_id).resolve()
        if base.get('createdBy')!=owner or current.get('createdBy')!=owner or Path(origin.get('retainedOriginalRoot','')).resolve()!=base_root:
            raise ValueError('候选修订链的所属账户或真实原目录不一致。')
        if current.get('rootTaskId')!=base.get('rootTaskId',base['id']):raise ValueError('候选修订链的实际rootTaskId不一致。')
        if current.get('inputs',{}).get('moocContext',{}).get('lesson',{}).get('id')!=lesson:
            raise ValueError('新候选任务的实际讲次与本次课程讲次不一致。')
        chain.append({'taskId':cid,'baseTaskId':base_id,'actualOrigin':str(origin_file)});current=base
    course_folder=app.mooc.folder(course['id']).resolve();receipt_file=course_folder/'candidate-task-authorizations'/(tid+'.json')
    if receipt_file.is_file():
        receipt=json.loads(receipt_file.read_text());review_file=Path(receipt['actualCompletedOperationReview']).resolve();after_file=Path(receipt['actualCompletedAfterSnapshot']).resolve()
        if(receipt.get('mode')!='completed_actual_candidate_edit_not_final_accepted'or
           receipt.get('actualCourseId')!=course['id']or receipt.get('taskId')!=tid or receipt.get('lessonId')!=lesson or
           receipt.get('originalAuthorization')!=str(authority_path)or receipt.get('actualRevisionOrigins')!=chain or
           receipt.get('baselineFinalAcceptanceTransferred')is not False or
           not review_file.is_relative_to(course_folder/'actual-operations')or
           not after_file.is_relative_to(review_file.parent/'after')):
            raise ValueError('已完成候选操作记录与当前精确任务及来源不一致。')
        review=json.loads(review_file.read_text());after=json.loads(after_file.read_text());entry=after.get('lessons',{}).get(lesson,{})
        if(review.get('passed')is not True or review.get('scope')!='actual_candidate_edit_and_media_reuse'or
           review.get('courseId')!=course['id']or after.get('courseId')!=course['id']or entry.get('taskId')!=tid or
           entry.get('root')!=str(app.studio.root(tid).resolve())or _stamp(entry['jointFile']['path'])!=entry['jointFile']):
            raise ValueError('只有实际完成操作的同一after任务可以继续使用其候选授权。')
        return {**receipt,'actualValidatedCompletedCandidateRecord':str(receipt_file),'finalAcceptanceTransferred':False}
    ancestors={value['baseTaskId']for value in chain}
    pending=course.get('pendingOperationChecks',[]);operation_id=task.get('inputs',{}).get('actualMoocOperationId')
    if operation_id is not None:
        pending=[r for r in pending if r['id']==operation_id]
        if len(pending)!=1:raise ValueError('候选release没有唯一的原server operationId。')
    for operation in pending:
        directory=Path(operation['directory']).resolve();snapshot_file=Path(operation['beforeSnapshot']).resolve()
        if not directory.is_relative_to(course_folder/'actual-operations')or not snapshot_file.is_relative_to(directory/'before'):
            raise ValueError('候选编辑的原before记录不属于当前课程的实际操作目录。')
        request_file=directory/'request.json'
        if not request_file.is_file()or not snapshot_file.is_file():raise ValueError('候选编辑缺少真实请求或原before快照。')
        request=json.loads(request_file.read_text());original=json.loads(snapshot_file.read_text())
        if request.get('id')!=operation.get('id')or request.get('requestedChange')!=operation.get('requestedChange')or not isinstance(request.get('requestedChange'),dict)or not request['requestedChange']:
            raise ValueError('候选编辑请求与真实pendingOperationChecks不一致。')
        old=original.get('lessons',{}).get(lesson)
        if old is None or old.get('taskId')not in ancestors:continue
        if(original.get('courseId')!=course['id']or original.get('scope')!='actual_produced_candidate_current_scope_artifacts'or
           original.get('baselineAcceptance')!='produced_candidate_not_transferred_as_final_accepted'or
           Path(original.get('candidateOperationAuthorization','')).resolve()!=authority_path or
           set(original.get('lessons',{}))!=set(course_lesson_ids(course))or
           old.get('root')!=str(app.studio.root(old['taskId']).resolve())):
            raise ValueError('候选修订不能继承其他课程、范围或授权的before记录。')
        for location in operation.get('actualReleaseBindings',[]):
            binding_file=Path(location).resolve()
            if not binding_file.is_relative_to(directory/'release-bindings'):raise ValueError('候选release绑定不属于本次实际编辑。')
            binding=json.loads(binding_file.read_text())
            if binding.get('newTaskId')!=tid:continue
            if(binding.get('actualServerMethod')!='MoocCourses._bind_actual_candidate_release'or
               binding.get('courseId')!=course['id']or binding.get('lessonId')!=lesson or
               binding.get('operationId')!=operation['id']or binding.get('baseTaskId')!=chain[0]['baseTaskId']or
               Path(binding.get('actualRevisionOrigin','')).resolve()!=Path(chain[0]['actualOrigin']).resolve()or
               Path(binding.get('actualOriginalBefore','')).resolve()!=snapshot_file or
               Path(binding.get('originalAuthorization','')).resolve()!=authority_path):
                raise ValueError('候选release必须精确对应server本次创建的TaskID及直接来源。')
            return {'mode':'actual_owned_server_bound_pending_candidate_release','taskId':tid,'lessonId':lesson,
                'actualCourseId':course['id'],'originalAuthorization':str(authority_path),
                'actualAuthorizedAncestor':current['id'],'actualRevisionOrigins':chain,
                'actualMatchingEdit':{'actualOperationId':operation['id'],'actualRequest':str(request_file),'actualBeforeSnapshot':str(snapshot_file),'actualOriginalTaskId':old['taskId']},
                'actualServerReleaseBinding':str(binding_file),'globalTaskAllowlistChanged':False,
                'baselineFinalAcceptanceTransferred':False,'teacherAcceptance':'pending_user'}
    raise ValueError('新候选任务缺少本课程本次真实请求、精确server release绑定或已完成after记录。')


def actual_checked_baseline_release(app,course,owner,task_id):
    """Identify only an exact server release from a genuinely checked before snapshot."""
    folder=app.mooc.folder(course['id']).resolve()
    task=app.studio.task(task_id,owner,'edit')
    if course.get('createdBy')!=owner or task.get('createdBy')!=owner:
        raise ValueError('实际修改任务与课程所属账户不同。')
    operation_id=task.get('inputs',{}).get('actualMoocOperationId')
    if operation_id is None:return None
    matching=[r for r in course.get('pendingOperationChecks',[])if r['id']==operation_id]
    if not matching:
        receipt_file=folder/'checked-baseline-task-authorizations'/(task_id+'.json')
        if not receipt_file.is_file():return None
        receipt=json.loads(receipt_file.read_text());review_file=Path(receipt['actualOperationReview']).resolve()
        after_file=Path(receipt['actualAfterSnapshot']).resolve();before_file=Path(receipt['actualBeforeSnapshot']).resolve()
        review=json.loads(review_file.read_text());after=json.loads(after_file.read_text())
        summary=[r for r in course.get('operationValidations',[])if r['id']==operation_id]
        lesson=task['inputs']['moocLessonId'];entry=after.get('lessons',{}).get(lesson,{})
        first=after.get('actualFirstLecture')is True or after.get('scope')==snapshot_scope_name(course,True)
        if(len(summary)!=1 or summary[0].get('status')!='passed_actual_operation_checks'or
           Path(summary[0]['report']).resolve()!=review_file or review.get('scope')!=operation_scope_name(course,first)or
           review.get('courseId')!=course['id']or review.get('passed')is not True or review.get('issues')!=[]or
           receipt.get('mode')!='actual_completed_server_checked_baseline_release'or
           receipt.get('actualCourseId')!=course['id']or receipt.get('actualTaskId')!=task_id or
           receipt.get('actualOperationId')!=operation_id or receipt.get('actualOwner')!=owner or
           receipt.get('baselineFinalAcceptanceTransferred')is not False or entry.get('taskId')!=task_id or
           entry.get('root')!=str(app.studio.root(task_id).resolve())or
           not review_file.is_relative_to(folder/'actual-operations')or not after_file.is_relative_to(review_file.parent/'after')or
           not before_file.is_relative_to(review_file.parent/'before')):
            raise ValueError('已完成正式版本授权与同一次真实操作after记录不一致。')
        for name,version in receipt['actualFileVersions'].items():
            if _stamp(name)!=version:raise ValueError('已完成正式操作的真实来源版本改变。')
        for name,version in review['fileVersions'].items():
            if _stamp(name)!=version:raise ValueError('已完成正式修改验证的真实文件版本改变。')
        binding=json.loads(Path(receipt['actualServerReleaseBinding']).read_text())
        request=json.loads((review_file.parent/'request.json').read_text())
        origin=json.loads((app.studio.root(task_id)/'revision-origin.json').read_text())
        if(binding.get('newTaskId')!=task_id or binding.get('baseTaskId')!=task.get('baseTaskId')or
           binding.get('operationId')!=operation_id or binding.get('mode')!='actual_checked_baseline_revision'or
           binding.get('courseId')!=course['id']or binding.get('lessonId')!=lesson or
           request.get('id')!=operation_id or request.get('requestedChange')!=review.get('originalRequestedChange')or
           origin.get('currentTaskId')!=task_id or origin.get('baseTaskId')!=task.get('baseTaskId')):
            raise ValueError('已完成正式版本不是原请求server创建的精确after任务。')
        return {'mode':'actual_owned_server_bound_completed_checked_baseline_release','taskId':task_id,
            'lessonId':lesson,'actualCourseId':course['id'],'actualServerReleaseBinding':receipt['actualServerReleaseBinding'],
            'actualBeforeSnapshot':str(before_file),'actualCompletedReleaseReceipt':str(receipt_file),
            'baselineFinalAcceptanceTransferred':False,'teacherAcceptance':'pending_user'}
    if len(matching)!=1:raise ValueError('实际release没有唯一的原server operationId。')
    for operation in matching:
        directory=Path(operation['directory']).resolve();before_file=Path(operation['beforeSnapshot']).resolve()
        if not directory.is_relative_to(folder/'actual-operations')or not before_file.is_relative_to(directory/'before'):
            raise ValueError('实际修改before记录不属于当前课程。')
        before=json.loads(before_file.read_text())
        first=before.get('actualFirstLecture')is True or before.get('scope')==snapshot_scope_name(course,True)
        if before.get('scope')!=snapshot_scope_name(course,first)or before.get('candidateOperationAuthorization')is not None:continue
        expected_ids={course['lessons'][0]['id']}if first else set(course_lesson_ids(course))
        if set(before.get('lessons',{}))!=expected_ids:raise ValueError('实际基线快照的完整讲次集合与声明范围不同。')
        for name in operation.get('actualReleaseBindings',[]):
            binding_file=Path(name).resolve()
            if not binding_file.is_relative_to(directory/'release-bindings'):raise ValueError('实际release记录不属于本次修改。')
            binding=json.loads(binding_file.read_text())
            if binding.get('newTaskId')!=task_id or binding.get('mode')!='actual_checked_baseline_revision':continue
            request=json.loads((directory/'request.json').read_text());lesson=binding.get('lessonId');entry=before.get('lessons',{}).get(lesson,{})
            origin_file=app.studio.root(task_id)/'revision-origin.json';origin=json.loads(origin_file.read_text())
            if(binding.get('actualServerMethod')!='MoocCourses._bind_actual_candidate_release'or
               binding.get('courseId')!=course['id']or binding.get('operationId')!=operation['id']or request.get('id')!=operation['id']or
               Path(binding.get('actualOriginalBefore','')).resolve()!=before_file or
               Path(binding.get('actualRevisionOrigin','')).resolve()!=origin_file.resolve()or
               request.get('requestedChange')!=operation.get('requestedChange')or not request.get('requestedChange')or
               binding.get('baseTaskId')!=entry.get('taskId')or task.get('baseTaskId')!=entry.get('taskId')or
               origin.get('baseTaskId')!=entry.get('taskId')or origin.get('currentTaskId')!=task_id or
               Path(origin.get('retainedOriginalRoot','')).resolve()!=Path(entry.get('root','')).resolve()or
               task.get('rootTaskId')!=app.studio.task(entry['taskId'],owner,'edit').get('rootTaskId',entry['taskId'])or
               task.get('inputs',{}).get('moocContext',{}).get('lesson',{}).get('id')!=lesson):
                raise ValueError('实际release与同账户当前请求、before和revision-origin不一致。')
            for old in before['lessons'].values():
                require_lecture_acceptance(old['root'],phase='final')
                if _stamp(old['actualBaselineFinalReport']['path'])!=old['actualBaselineFinalReport']or _stamp(old['jointFile']['path'])!=old['jointFile']:
                    raise ValueError('原实际检查通过版本在修改期间变化。')
            return {'mode':'actual_owned_server_bound_pending_checked_baseline_release','taskId':task_id,
                'lessonId':lesson,'actualCourseId':course['id'],'actualServerReleaseBinding':str(binding_file),
                'actualBeforeSnapshot':str(before_file),'baselineFinalAcceptanceTransferred':False,'teacherAcceptance':'pending_user'}
    return None


def snapshot_actual_course(app,course_id,owner,directory,*,first_lecture=False,candidate_authorization=None,retain_candidate_scope=False):
    course=app.mooc.course(course_id,owner)
    course_lesson_ids(course)
    authority=None;checked_baselines={};baseline_failure=None
    selected=course['lessons'][:1]if first_lecture else course['lessons']
    # An old candidate permission does not replace genuinely successful final checks.
    for row in selected:
        try:
            checked_baselines[row['id']]=require_lecture_acceptance(app.studio.root(row['taskId']),phase='final')
        except AcceptanceError as error:
            baseline_failure=error;break
    if candidate_authorization is not None:
        if baseline_failure is not None or retain_candidate_scope:
            authority_path,authority=read_candidate_operation_authority(course,candidate_authorization)
    elif baseline_failure is not None:raise baseline_failure
    def actual_path(value,root):
        path=Path(value).resolve()
        if not path.is_relative_to(root):
            if authority is None:raise ValueError('实际修改验证不能读取讲次目录外的媒体。')
            mapped=authority['actualExternalSourceMappings'].get(str(path))
            if mapped is None:raise ValueError('实际候选修改使用了未明确映射的任务外来源：'+str(path))
            path=Path(mapped).resolve()
            if not path.is_relative_to(Path(authority['actualPersistentRoot']).resolve()):
                raise ValueError('实际候选外置来源未处于明确的持久化目录。')
        if not path.is_file():raise FileNotFoundError(path)
        return path
    lessons={};selected=course['lessons'][:1]if first_lecture else course['lessons']
    for row in selected:
        if not row.get('taskId'):raise ValueError('本讲尚无实际产物。')
        app.studio.task(row['taskId'],owner,'edit');root=app.studio.root(row['taskId']).resolve()
        if authority is None:require_lecture_acceptance(root,phase='final')
        if authority is not None:
            derived_authorization=actual_candidate_task_authorization(app,course,owner,row,authority,authority_path)
            write_json(Path(directory)/'actual-task-authorizations'/(row['id']+'.json'),derived_authorization)
        joint_path=root/'s1/mooc/joint-plan.json';joint=json.loads(joint_path.read_text())
        entry={'taskId':row['taskId'],'root':str(root),'jointFile':_stamp(joint_path),'pages':copy.deepcopy(joint['pages']),'languages':{}}
        if authority is None:
            entry.update(actualBaselineFinalReport=_stamp(root/'mooc-checks/acceptance.json'),
                actualBaselineUserLipException=copy.deepcopy(checked_baselines[row['id']].get('effectiveDeliveryWithUserException')),
                actualHumanAcceptanceTransferred=False)
        for code in course['targetLanguages']:
            speech_paths=selected_speech_paths(root,code)
            timeline=json.loads(speech_paths['timeline'].read_text())
            selection=json.loads(speech_paths['selection'].read_text())
            composition=selection.get('composition',{})
            if composition.get('actualQualityRevision'):
                mixed_path=actual_path(composition['actualManifest'],root)
                final_video=actual_path(composition['actualSelectedOutput'],root)
            else:
                mixed_path=root/'s5'/code/'mooc-manim/mixed-course.json'
                final_video=root/'runtime'/code/'s5_output/final_video.mp4'
            mixed=json.loads(mixed_path.read_text());rendered={p['page']:p for p in mixed['pages']}
            if composition.get('actualQualityRevision')and Path(mixed['video']).resolve()!=final_video.resolve():
                raise ValueError('当前明确质量版本的合成清单与实际选用视频不一致。')
            media={}
            for page in timeline['pages']:
                pid=page['page_id'];paths={'audio':page['wav_path'],'avatar':root/'runtime'/code/'s4_output/avatars'/f'page_{pid:03d}.mp4'}
                scene=rendered[pid].get('render');observed={}
                if scene:
                    paths.update(animation=scene['video'],program=scene['source'],layoutRecord=scene['renderedTiming'])
                    if app.studio.task(row['taskId'],owner,'edit').get('inputs',{}).get('qualifiedComponentRevision')is not None:
                        from .mooc_qualified_revision_assets import qualified_unchanged_animation_source
                        stable=qualified_unchanged_animation_source(app.pipeline_runner,
                            app.studio.task(row['taskId'],owner,'edit'),root,code,pid,scene)
                        if stable is not None:
                            paths.update(animation=stable,presentationAnimation=scene['video'])
                    actual=json.loads(actual_path(scene['renderedTiming'],root).read_text())
                    observed={'finalObjects':actual.get('finalObjects',{}),'events':actual.get('events',[])}
                paths={name:actual_path(path,root)for name,path in paths.items()}
                media[str(pid)]={'files':{name:_stamp(path) for name,path in paths.items()},'actualLayout':observed,
                    'viewport':rendered[pid].get('viewport'),'start':page['start_time'],'duration':page['duration'],'end':page['end_time']}
            entry['languages'][code]={'pages':media,'finalVideo':_stamp(final_video)}
            if authority is not None:
                selection=json.loads(speech_paths['selection'].read_text())
                entry['languages'][code].update(actualSelectedMediaRecord=_stamp(speech_paths['selection']),
                    actualVoiceSubcheckAcceptance=selection.get('voiceSubcheckAcceptance'),
                    actualUnresolvedVoiceItems=copy.deepcopy(selection.get('unresolvedVoiceItems',[])),
                    actualUserApprovedExceptions=copy.deepcopy(selection.get('userApprovedDeliveryExceptions',[])))
        lessons[row['id']]=entry
    result={'scope':('actual_produced_candidate_current_scope_artifacts'if authority is not None else snapshot_scope_name(course,first_lecture)),
        'courseId':course_id,'courseRevision':course['revision'],
        'plan':copy.deepcopy(course['plan']),'lessons':lessons,'automaticAndHumanReviewSeparate':True}
    if authority is not None:
        result.update(candidateOperationAuthorization=str(authority_path),actualFirstLecture=first_lecture,
            baselineAcceptance='produced_candidate_not_transferred_as_final_accepted',
            actualBaselineFinalGateFailure=({'phase':baseline_failure.phase,'problems':baseline_failure.problems,'message':str(baseline_failure)}if baseline_failure is not None else None),
            teacherAcceptance='pending_user',actualExternalSourceMappings=copy.deepcopy(authority['actualExternalSourceMappings']))
    write_json(Path(directory)/'snapshot.json',result);return result


def _same_file(first,second):
    a,b=Path(first['path']),Path(second['path'])
    if _stamp(a)!=first or _stamp(b)!=second:raise ValueError('修改检查的实际文件已变化，需要重新记录当前版本。')
    if a.resolve()==b.resolve():return True
    if a.stat().st_size!=b.stat().st_size:return False
    with a.open('rb') as x,b.open('rb') as y:
        while True:
            left,right=x.read(1024*1024),y.read(1024*1024)
            if left!=right:return False
            if not left:return True


def _actual_geometry(value):
    def objects(items):return {key:{name:obj.get(name) for name in ('center','width','height')} for key,obj in items.items()}
    return {'final':objects(value.get('finalObjects',{})),
        'events':[{'before':objects(event.get('before',{})),'after':objects(event.get('after',{}))}for event in value.get('events',[])]}


def _numeric_values(value,path=()):
    from .mooc_spoken import canonical_spoken
    if isinstance(value,dict):return {key:number for name,part in value.items() for key,number in _numeric_values(part,path+(name,)).items()}
    if isinstance(value,list):return {key:number for index,part in enumerate(value) for key,number in _numeric_values(part,path+(index,)).items()}
    if isinstance(value,(float,int)) and not isinstance(value,bool):return {str(path):str(value)}
    if isinstance(value,str):return {str(path)+':'+str(i):number['value'] for i,number in enumerate(canonical_spoken(value)['numbers'])}
    return {}


def verify_actual_operation(app,course_id,owner,before,kind,lesson_id,page_id,directory):
    if kind not in {'script','parameter','layout','definition'}:raise ValueError('修改验证类型无效。')
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    first_lecture=before.get('scope')=='actual_accepted_first_lecture_artifacts'or before.get('actualFirstLecture')is True
    candidate_authorization=before.get('candidateOperationAuthorization')
    if first_lecture and list(before['lessons'])!=[app.mooc.course(course_id,owner)['lessons'][0]['id']]:
        raise ValueError('首讲修改验收只能使用当前正式方案的第一讲。')
    after=snapshot_actual_course(app,course_id,owner,directory/'after',first_lecture=first_lecture,
        candidate_authorization=candidate_authorization,retain_candidate_scope=candidate_authorization is not None)
    if before.get('scope')!=after['scope'] or before.get('courseId')!=course_id or set(before['lessons'])!=set(after['lessons']):
        raise ValueError('修改前后的实际课程范围或讲次集合不同。')
    write_json(directory/'before-snapshot.json',before);issues=[];reused=[];changed=[];artifacts=[]
    content_fields=('title','purpose','visualKind','visualDescription','script_text','claims','visualObjects','actions')
    for lid,old in before['lessons'].items():
        new=after['lessons'][lid]
        if _stamp(old['jointFile']['path'])!=old['jointFile']:raise ValueError('原始通过版本已被覆盖，不能据此验证修改。')
        artifacts.extend([old['jointFile']['path'],new['jointFile']['path']])
        original={p['page_id']:p for p in old['pages']};current={p['page_id']:p for p in new['pages']}
        if set(original)!=set(current):issues.append(f'{lid}：局部修改改变了整讲页面编号。');continue
        for pid,page in current.items():
            unchanged=all(page.get(key)==original[pid].get(key) for key in content_fields)
            if not unchanged:changed.append({'lesson':lid,'page':pid})
            for code,language in new['languages'].items():
                a=old['languages'][code]['pages'][str(pid)];b=language['pages'][str(pid)]
                for key in ('audio','avatar'):
                    equal=_same_file(a['files'][key],b['files'][key])
                    copied=equal and a['files'][key]['modifiedNs']==b['files'][key]['modifiedNs']
                    if unchanged and not copied:issues.append(f'{lid} 第 {pid} 页：无关的实际 {key} 结果没有保留复用。')
                    if copied:reused.append({'lesson':lid,'page':pid,'language':code,'kind':key,'before':a['files'][key],'after':b['files'][key]})
                if 'animation' in a['files'] and 'animation' in b['files'] and unchanged:
                    if _same_file(a['files']['animation'],b['files']['animation']) and a['files']['animation']['modifiedNs']==b['files']['animation']['modifiedNs']:
                        reused.append({'lesson':lid,'page':pid,'language':code,'kind':'animation','before':a['files']['animation'],'after':b['files']['animation']})
                    else:issues.append(f'{lid} 第 {pid} 页：未变化的实际动画原片段没有保留复用。')
                if abs(b['end']-b['start']-b['duration'])>.002:issues.append(f'{lid} 第 {pid} 页：页面绝对时间没有按实际时长更新。')
        for code,language in new['languages'].items():
            rows=list(language['pages'].values())
            if any(abs(a['end']-b['start'])>.002 for a,b in zip(rows,rows[1:])):issues.append(f'{lid}：修改后实际页面时间存在空缺或重叠。')
    selected_before=before['lessons'][lesson_id];selected_after=after['lessons'][lesson_id]
    old=next(p for p in selected_before['pages'] if p['page_id']==page_id);new=next(p for p in selected_after['pages'] if p['page_id']==page_id)
    request_file=directory/'request.json'
    if not request_file.is_file():raise ValueError('缺少原始实际修改要求，不能验收修改结果。')
    request=json.loads(request_file.read_text()).get('requestedChange')
    if not isinstance(request,dict):raise ValueError('修改记录没有保留原始要求，不能仅凭数值变化计为通过。')
    if kind=='definition':
        expected=request.get('expectedPlan')
        intent={'scope':'actual_requested_plan_comparison','passed':expected==after['plan'],
                'actualRequestedPlan':expected,'actualCurrentPlan':after['plan'],'humanAcceptance':'not_performed'}
        if not intent['passed']:issues.append('实际统一方案与原始请求保存的方案不同。')
    else:
        from .mooc_edit_intent import review_requested_edit
        with app.pipeline_runner.resources.acquire('language'):
            intent=review_requested_edit(old,new,request,app.pipeline_runner.mooc_gateway(),directory/'intent-review',kind)
        issues.extend('原始修改要求未满足：'+str(issue['message'])for issue in intent['issues'])
    if kind!='definition' and selected_before['taskId']==selected_after['taskId']:issues.append('局部修改没有建立保留原产物的独立版本。')
    if kind=='script' and old['script_text']==new['script_text']:issues.append('讲稿修改没有改变实际口述内容。')
    if kind=='parameter' and [o.get('semanticValues') for o in old['visualObjects']]==[o.get('semanticValues') for o in new['visualObjects']]:
        issues.append('参数修改没有改变实际教学对象中的数值。')
    if kind=='parameter' and _numeric_values([o.get('semanticValues') for o in old['visualObjects']])==_numeric_values([o.get('semanticValues') for o in new['visualObjects']]):
        issues.append('参数验证需要改变实际数值，不能只改标签或说明文字。')
    for code,language in selected_after['languages'].items():
        a=selected_before['languages'][code]['pages'][str(page_id)];b=language['pages'][str(page_id)]
        if kind in {'script','parameter'} and old['script_text']!=new['script_text'] and _same_file(a['files']['audio'],b['files']['audio']):
            issues.append('口述内容改变后仍然使用旧配音。')
        if kind=='layout':
            if old['script_text']!=new['script_text'] or [o.get('semanticValues') for o in old['visualObjects']]!=[o.get('semanticValues') for o in new['visualObjects']]:
                issues.append('布局修改改变了应保留的讲稿或教学数值。')
            if _actual_geometry(a['actualLayout'])==_actual_geometry(b['actualLayout']) and a['viewport']==b['viewport']:issues.append('实际渲染位置、尺寸和 PPT 区域没有发生布局变化。')
        if kind in {'script','parameter','layout'} and _same_file(selected_before['languages'][code]['finalVideo'],language['finalVideo']):
            issues.append('实际修改后最终视频内容未发生变化。')
        artifacts.extend([a['files']['audio']['path'],b['files']['audio']['path'],selected_before['languages'][code]['finalVideo']['path'],language['finalVideo']['path']])
    from .mooc_plan import lesson_context
    from .mooc_history import lecture_content_record
    from .mooc_dependencies import compare_references,reference_ids
    current_course=app.mooc.course(course_id,owner);completed={};references=[];changed_references=[];reference_versions={}
    for spec in current_course['plan']['lessons']:
        if spec['id']not in after['lessons']:continue
        row=next(value for value in current_course['lessons'] if value['id']==spec['id']);root=app.studio.root(row['taskId'])
        context=lesson_context(current_course['plan'],spec['id'],completed,current_course['revision'],current_course['sources'],reference_ids=reference_ids(root))
        comparison=compare_references(root,context)
        previous=compare_references(before['lessons'][spec['id']]['root'],context)
        changed_references.extend({'consumerLesson':spec['id'],**record} for record in previous.get('comparisons',[]) if not record['unchanged'])
        admission=None
        if not comparison['unchanged']:
            from .mooc_reference_scope_admission import read_consumption_admission
            current_task=app.studio.task(row['taskId'],owner,'edit')
            admission=read_consumption_admission(current_course,current_task,root,context,comparison)
            if admission is None or admission['actualConsumedMeaningAndValuesUnchanged'] is not True:
                issues.append(spec['id']+'：修改后仍有前置实际引用未更新。')
            else:
                admission_path=Path(admission['actualRecord'])
                declared=json.loads(admission_path.read_text())
                reference_versions[str(admission_path)]=_stamp(admission_path)
                reference_versions.update(declared['actualSourceFileVersions'])
        references.append({'lesson':spec['id'],'currentReferenceComparison':comparison,
            'actualLiteralComparisonRetainedUnchanged':True,'actualConsumedReferenceScopeReview':admission})
        completed[spec['id']]=lecture_content_record(root,row['taskId'],json.loads((root/'s1/mooc/narrative.json').read_text()))
    if kind=='definition' and before['plan']['glossary']==after['plan']['glossary']:issues.append('全课定义修改没有更新实际统一术语表。')
    if kind=='definition':
        from .mooc_plan import allowed_lesson_glossary
        for lid,entry in after['lessons'].items():
            actual=json.loads(Path(entry['jointFile']['path']).read_text())
            spec=next(r for r in after['plan']['lessons']if r['id']==lid)
            expected_glossary=allowed_lesson_glossary(after['plan'],spec)
            if (actual['courseAgreements']['glossary']!=expected_glossary
                    or actual['courseContext']['glossary']!=expected_glossary):
                issues.append(lid+'：实际使用的共享术语缺项、含义或字段与当前方案允许词表不一致。')
    if not reused:issues.append('没有实际保留并复用任何未变化的媒体结果。')
    versions={}
    for snapshot in (before,after):
        for entry in snapshot['lessons'].values():
            values=[entry['jointFile'],*[language['finalVideo'] for language in entry['languages'].values()],
                *[file for language in entry['languages'].values() for page in language['pages'].values() for file in page['files'].values()]]
            for value in values:
                if _stamp(value['path'])!=value:issues.append('修改期间原始或当前文件版本发生了未记录变化：'+value['path'])
                versions[value['path']]=value
    for name,version in reference_versions.items():
        if _stamp(name)!=version:raise ValueError('The actual consumed reference review source changed during formal verification.')
    versions.update(reference_versions)
    versions[str(request_file)]=_stamp(request_file)
    original_before=Path(json.loads(request_file.read_text())['beforeSnapshot']).resolve()
    for snapshot_file in[original_before,(directory/'after/snapshot.json').resolve()]:
        versions[str(snapshot_file)]=_stamp(snapshot_file)
    quality_corrections=[]
    for lid,entry in after['lessons'].items():
        root=Path(entry['root']);current_task=app.studio.task(entry['taskId'],owner,'edit')
        for material_file in sorted(root.glob('s1/mooc/independent-qc-materialization/page-*/actual-materialized-quality-component-source.json')):
            from .mooc_actual_quality_materials import validate_quality_component_source
            material=validate_quality_component_source(app.pipeline_runner,current_task,root,material_file)
            quality_request=material['actualQualityRequest']
            quality_corrections.append({'lesson':lid,'page':material['page'],
                'actualQualityMaterialSource':_stamp(material_file),
                'actualIndependentQualityIssueIdentity':quality_request['actualIndependentQualityIssueIdentity'],
                'actualExactSentenceEdits':quality_request['actualSentenceEdits'],
                'actualOriginalOwnerRequestUnchanged':quality_request['actualOriginalOwnerRequest'],
                'actualOriginalBeforeSnapshotUnchanged':quality_request['actualOriginalBeforeSnapshot'],
                'actualIndependentQualityCorrectionNotOwnerNumericDependency':True,
                'actualGenerationCallCounts':material['actualGenerationCallCounts']})
            versions[str(material_file)]=_stamp(material_file)
            versions.update(material['actualSourceFileVersions'])
    current_course=app.mooc.course(course_id,owner)
    result={'scope':('actual_candidate_edit_and_media_reuse'if candidate_authorization is not None else operation_scope_name(current_course,first_lecture)),
        'kind':kind,'courseId':course_id,'courseRevision':after['courseRevision'],
        'selectedLesson':lesson_id,'selectedPage':page_id,'changedPages':changed,'reusedMedia':reused,'actualReferenceChecks':references,
        'originalRequestedChange':request,'actualRequestedEditReview':intent,
        'changedActualPredecessorReferences':changed_references,'fileVersions':versions,
        'actualAdditionalIndependentQualityCorrections':quality_corrections,
        'issues':issues,'passed':not issues,'artifacts':list(versions)}
    if candidate_authorization is not None:
        result.update(candidateOperationAuthorization=candidate_authorization,
            baselineAcceptance='produced_candidate_not_transferred_as_final_accepted',
            actualOriginalBeforeFinalGateFailure=copy.deepcopy(before.get('actualBaselineFinalGateFailure')),
            actualHistoricalBeforeFailureReasonWasNotRecorded='actualBaselineFinalGateFailure'not in before,
            formalPublicationAcceptance='not_granted',teacherAcceptance='pending_user')
    write_json(directory/'operation-review.json',result)
    if issues:raise AcceptanceError('实际修改与媒体复用',issues)
    return result


def aggregate_actual_operations(folder,course,reports):
    folder=Path(folder);records=[json.loads(Path(path).read_text()) for path in reports]
    if any(row.get('scope')!=operation_scope_name(course) or row.get('courseId')!=course['id'] or row.get('issues') or not row.get('passed') for row in records):
        raise ValueError('实际修改验证记录不完整或仍有未处理问题。')
    if any(not row.get('actualRequestedEditReview',{}).get('passed')for row in records):
        raise ValueError('实际修改尚未按原始要求验收，不能只根据参数变化或版本数量填写通过。')
    if not {'script','parameter','layout','definition'}<={row['kind'] for row in records}:raise ValueError('仍缺少讲稿、参数、布局或全课定义的真实修改操作。')
    for row in records:
        references=row.get('actualReferenceChecks',[])
        if(len(references)!=len(course_lesson_ids(course))or
           {r.get('lesson')for r in references}!=set(course_lesson_ids(course))or
           any(r.get('currentReferenceComparison',{}).get('unchanged')is not True for r in references)):
            raise ValueError('实际修改必须逐讲比较全部实际前置引用；无关参数保持原含义，受影响引用须完成更新。')
    for row in records:
        if not row.get('fileVersions'):raise ValueError('实际修改报告缺少被检查的文件版本。')
        if any(_stamp(path)!=version for path,version in row['fileVersions'].items()):raise ValueError('实际修改报告的文件已改变，不能复用旧通过状态。')
    report=read_report(folder/'course-acceptance.json',course['id'],course['revision'])
    artifacts=[*map(Path,reports),*[Path(path)for row in records for path in row['artifacts']]]
    report['checks']['Q18']=check_record('Q18','passed',method='actual_script_parameter_layout_edits_full_media_reinspection_and_direct_reuse_comparison',
        artifacts=artifacts,measurements={'operationKinds':[row['kind']for row in records],'actualUnchangedMediaReused':sum(len(row['reusedMedia'])for row in records)})
    report['checks']['Q19']=check_record('Q19','passed',method='actual_global_definition_case_edits_and_all_actual_predecessor_reference_comparisons',
        artifacts=artifacts,measurements={'allCurrentReferencesRechecked':True,'operationKinds':[row['kind']for row in records]})
    write_json(folder/'course-acceptance.json',report);return report
