"""Review draft: import measured records with exact current owner/media binding."""
from pathlib import Path
import copy
import json
import math
from .mooc_media import _stamp
from .mooc_manim import write_json
from .mooc_acceptance import read_report, check_record, sync_check
from .mooc_execution_scope import course_lesson_ids

ALLOWED_IMPORTS = {'Q12', 'Q13', 'Q14', 'Q15_residual'}
EXCEPTION_CRITERION = 'avatar_lip_synchronization'


def _json(path):
    return json.loads(Path(path).read_text())


def _owned(app, root, url):
    if not isinstance(url, str) or not url.startswith('/artifacts/'):
        raise ValueError('实际检查输入须使用当前任务正常产物URL。')
    path = (app.settings.artifact_root / url.removeprefix('/artifacts/')).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError('实际检查输入不属于当前任务或文件缺失。')
    return path


def _same_version(record, video):
    if Path(record.get('video', '')).resolve() != video or record.get('videoVersion') != _stamp(video):
        raise ValueError('实际检查属于其他视频或旧文件版本。')


def _validate_actual_residual(record, video, versions):
    _same_version(record,video)
    if record.get('issues') != [] or record.get('allAvatarFramesDecoded') is not True:
        raise ValueError('人物残余检查缺少明确的问题列表或完整解码。')
    if record.get('blackIntervals') != [] or record.get('speakingFreezeIntervals') != []:
        raise ValueError('人物黑帧/说话冻结字段缺失或仍有区间。')
    if record.get('layoutInsideVideo') is not True or record.get('layoutRegionsDisjoint') is not True:
        raise ValueError('人物/教学/字幕布局检查未实际通过。')
    probe=Path(record['actualVideoProbe']).resolve()
    if str(probe)not in versions or versions[str(probe)] != _stamp(probe):
        raise ValueError('人物解码计数没有绑定Root审过的当前实际probe文件。')
    actual=_json(probe)
    _same_version(actual,video)
    count=actual.get('actualDecodedFrames')
    if isinstance(count,bool) or not isinstance(count,int) or count<=0 or record.get('actualAvatarDecodedFrames')!=count:
        raise ValueError('人物完整解码帧数与当前视频probe实际计数不一致。')
    if actual.get('actualFfprobeCountedFrames')!=count:
        raise ValueError('当前probe未明确记录FFprobe实际计数。')
    return True


def _actual_lesson_preselection(app, course, task, root, payload, versions,*,authorization_sources=None):
    from .mooc_incremental_sync import normal_sync_selection
    from .mooc_operation_checks import read_candidate_operation_authority, actual_candidate_task_authorization,actual_checked_baseline_release
    from .config import configured_persistent_storage_root
    lesson = task['inputs']['moocLessonId']
    row = next((row for row in course['lessons'] if row['id'] == lesson and row.get('taskId') == task['id']), None)
    if row is None:
        raise ValueError('同步实际记录只允许属于当前课程精确选中讲次任务。')
    formal=actual_checked_baseline_release(app,course,task['createdBy'],task['id'])
    if formal is None:
        authority_file = course.get('options', {}).get('candidateOperationAuthorization')
        if not authority_file:raise ValueError('实际两讲同步来源缺少明确的本次编辑授权。')
        authority_path, authority = read_candidate_operation_authority(course, authority_file)
        actual_candidate_task_authorization(app, course, task['createdBy'], row, authority, authority_path)
        versions[str(authority_path)] = _stamp(authority_path)
    else:
        for key in['actualServerReleaseBinding','actualBeforeSnapshot']:
            versions[str(Path(formal[key]).resolve())]=_stamp(formal[key])
        if authorization_sources is not None:
            authorization_sources.append({'actualCurrentAuthorizationStage':copy.deepcopy(formal),
                'actualIsCurrentStageAuthorizationNotOriginalMediaReview':True,
                'actualOriginalRootMediaVersionMatrixExpanded':False})
    qualified_file=None
    if task.get('inputs',{}).get('qualifiedComponentRevision')is not None:
        from .mooc_qualified_revision_sync import normal_qualified_sync_selection
        qualified_file=normal_qualified_sync_selection(task,root)
    if qualified_file is not None:
        record=_json(qualified_file)
        from .mooc_preselection_retention import consumed_preselection_source_versions
        versions.update(consumed_preselection_source_versions(task, root, record))
        versions[str(qualified_file)]=_stamp(qualified_file)
        return qualified_file,record['points']
    normal_file = normal_sync_selection(task, root)
    if normal_file is not None:
        record = _json(normal_file)
        original = Path(record['actualSourceSelection']).resolve()
        retained = Path(record['actualRetainedOriginalSelection']).resolve()
        if _stamp(original) != record['actualSourceSelectionVersion'] or original.read_bytes() != retained.read_bytes():
            raise ValueError('普通修订的原预选来源已改变。')
        for path in (normal_file, original, retained):
            versions[str(path)] = _stamp(path)
        return normal_file, record['points']
    if lesson != 'L02':
        raise ValueError('该讲没有已明确记录的原同步预选来源。')
    base = configured_persistent_storage_root() / 'smartcourse/reports/supervision-20261129'
    original_file = base / 'L02-first-two-lecture-final-sync-preselection.json'
    policy_file = base / 'course-sync-original-preselection-combination-20261203/course-group-policy.json'
    original, policy = _json(original_file), _json(policy_file)
    owned_copy = _owned(app, root, payload['originalLessonPreselection'])
    owned_policy = _owned(app, root, payload['courseOriginalCombinationPolicy'])
    if str(owned_copy) not in versions or str(owned_policy) not in versions:
        raise ValueError('原预选及现时组合政策副本未纳入Root实际审阅文件。')
    if original_file.read_bytes() != owned_copy.read_bytes() or policy_file.read_bytes() != owned_policy.read_bytes():
        raise ValueError('任务内副本与已明确保存的原预选或组合政策字节不同。')
    points = original['points']
    if (len(points) != 10 or policy.get('courseId') != course['id'] or policy.get('activeLessonIds') != ['L01', 'L02']
            or policy.get('historicalCourseGroupFilePreviouslyExisted') is not False
            or policy.get('recordedBeforeThisNewL02SyncViewingAndMeasurement') is not True
            or policy.get('allTwentyMustBeActuallyCheckedAndRetainedIncludingFailures') is not True
            or policy.get('allTwentySourcePointIds', {}).get('L02') != [p['id'] for p in points]):
        raise ValueError('原十点或现时两讲组合政策的真实范围不完整。')
    expected_ordinals = [('L01', n) for n in (1, 3, 5, 7, 9)] + [('L02', n) for n in (2, 4, 6, 8, 10)]
    if [(p['lessonId'], p['sourcePointOrdinal']) for p in policy['points']] != expected_ordinals:
        raise ValueError('固定课程组合发生变化，不能按结果更换原点。')
    for row in policy['points']:
        if row['lessonId'] == 'L02':
            selected = points[row['sourcePointOrdinal'] - 1]
            if (row['sourcePreselectionFullPoint'] != selected or row['sourcePointId'] != selected['id']
                    or row['sourcePreselectionFile'] != str(original_file)
                    or row['sourceSelectionRecordedAt'] != original['selectionRecordedAt']):
                raise ValueError('组合中的原L02选点或原记录时间不同。')
    joint = _json(root / 's1/mooc/joint-plan.json')
    for selected in points:
        page = next(p for p in joint['pages'] if p['unitId'] == selected['unitId'])
        action = next(a for a in page['actions'] if a['id'] == selected['id'])
        if any(selected[field] != action[field] for field in ('sentenceId', 'triggerText', 'objectIds', 'operation', 'before', 'after')):
            raise ValueError('本次L02动作与原预选的完整语义字段不同。')
    for path in (original_file, policy_file):
        versions[str(path)] = _stamp(path)
    return original_file, points


def validate_reviewed_final_import(app, course_id, owner, payload):
    """No writes. A real Root answer must approve these exact artifact versions."""
    from .authoring_gateway import independent_review_route, _verified_review_source
    from .mooc_caption_review import read_srt
    from .selected_media import selected_speech_paths
    course = app.mooc.course(course_id, owner)
    if list(course_lesson_ids(course)) != ['L01', 'L02']:
        raise ValueError('本次实际检查导入只允许明确授权的两讲范围。')
    task = app.studio.task(payload['taskId'], owner, 'edit')
    root = app.studio.root(task['id']).resolve()
    lesson = task['inputs']['moocLessonId']
    if course['createdBy'] != owner or task['createdBy'] != owner or lesson not in {'L01', 'L02'}:
        raise ValueError('当前课程、任务账户或讲次不匹配。')
    if task['inputs']['moocCourseId'] != course_id:
        raise ValueError('任务不属于当前课程。')
    code = payload['language']
    if code not in course['targetLanguages']:
        raise ValueError('实际检查的语言不属于当前课程。')
    output = task.get('outputs', {}).get('s5', {}).get('languages', {}).get(code, {})
    # Do not publish QA for another unselected quality movie under the current task.
    if payload['video'] != output.get('video'):
        raise ValueError('先通过已有明确版本选择流程关联真实同版视频，再导入该视频检查。')
    video = _owned(app, root, payload['video'])
    if payload['videoVersion'] != _stamp(video):
        raise ValueError('导入请求的视频版本与当前正常输出不同。')
    paths = selected_speech_paths(root, code)
    joint = _json(root / 's1/mooc/joint-plan.json')
    if payload['contentRevision'] != joint['contentRevision']:
        raise ValueError('实际检查属于其他共同稿版本。')
    supplied = payload['records']
    if not supplied or set(supplied) - ALLOWED_IMPORTS:
        raise ValueError('只允许导入明确的实际媒体检查，不接受Q21或任意检查编号。')
    files = {key: _owned(app, root, value) for key, value in supplied.items()}
    artifact_index=payload.get('recordArtifacts',{})
    if set(artifact_index)!=set(supplied)or any(not value for value in artifact_index.values()):
        raise ValueError('每项检查需要完整实际来源文件索引。')
    referenced={key:[_owned(app,root,url)for url in urls]for key,urls in artifact_index.items()}
    versions = {str(path): _stamp(path) for path in [video, paths['audio'], paths['timeline'], paths['words'], paths['subtitles'], *files.values(),*[p for group in referenced.values()for p in group]]}
    if 'Q15_residual' in supplied:
        from .config import configured_persistent_storage_root
        original_scope=configured_persistent_storage_root()/'smartcourse/reports/supervision-20261129'
        for original_source in [original_scope/'user-accepted-lip-standard-exception-20261130.json',
                                original_scope/'L01-final-actual-sensors/run-002/lips/lip-sync-review.json']:
            versions[str(original_source)]=_stamp(original_source)
    authorization_sources=[]
    preselection = _actual_lesson_preselection(app, course, task, root, payload, versions,
        authorization_sources=authorization_sources) if 'Q13' in supplied else None
    route = independent_review_route(app.pipeline_runner.mooc_gateway())
    verified = _verified_review_source(route, payload['independentReviewIdentity'], require_root=True)
    answer = _json(verified['sourceVersions']['answer']['path'])['review']
    expected_target = {'courseId': course_id, 'taskId': task['id'], 'lessonId': lesson,
                       'language': code, 'contentRevision': joint['contentRevision'], 'videoVersion': _stamp(video)}
    if (answer.get('actualFinalTarget') != expected_target or answer.get('actualReviewedFileVersions') != versions
            or set(answer.get('reviewedChecks', [])) != set(supplied)
            or answer.get('issues') != [] or answer.get('uncertainties') != []):
        raise ValueError('真实独立回答未完整绑定本次目标、全部文件版本及检查范围。')
    report = read_report(root / 'mooc-checks/acceptance.json', task['id'], joint['contentRevision'])
    validated = {}
    for key, file in files.items():
        record = _json(file)
        if record.get('issues') != []:raise ValueError('实际记录必须明确无问题，缺少issues字段不接受。')
        _same_version(record, video)
        if key == 'Q12':
            actions = [a for p in joint['pages'] for a in p['actions']]
            if (record.get('method') != 'actual_words_all_rendered_actions_and_reviewed_retiming'
                    or record.get('issues') != [] or record.get('actualActionIds') != [a['id'] for a in actions]
                    or record.get('allActualPcmWordBindingsValidated') is not True
                    or record.get('allActualRenderedEventsValidated') is not True):
                raise ValueError('全部真实词句、原动作及实际事件的检查记录不完整。')
            validated[key] = check_record(key, 'passed', method=record['method'], artifacts=[video, file, *referenced[key]],
                                           measurements={'actualReviewSource': verified, 'scope': 'all_current_actions'})
        elif key == 'Q13':
            selected_file, selected = preselection
            points = record['points']
            if len(points) != 10 or {p['id'] for p in points} != {p['id'] for p in selected}:
                raise ValueError('实际十点与当前明确预选编号不匹配。')
            for point in points:
                original = next(p for p in selected if p['id'] == point['id'])
                if point.get('originalPreselection') != original:
                    raise ValueError('实际测量缺少完整未改的原预选副本。')
                measurement_placeholders={'soundTimeSeconds','pictureTimeSeconds','absoluteOffsetSeconds','measurementUncertaintySeconds','accepted','audioSeconds','visualSeconds','uncertaintySeconds'}
                for field,value in original.items():
                    if field not in measurement_placeholders and point.get(field)!=value:
                        raise ValueError('原预选不可变字段发生变化：'+field)
                if point.get('finalVideoVersion') != _stamp(video) or Path(point.get('finalVideo', '')).resolve() != video:
                    raise ValueError('同步实际点不属于当前最终视频版本。')
                if str(Path(point.get('audioLocation','')).resolve())not in versions:
                    raise ValueError('实际声音测量文件未纳入完整同版输入。')
                if not point.get('independentMeaningReview'):
                    raise ValueError('实际点缺少独立语义审阅。')
            checked = sync_check(points, required_count=10, expected_lessons=[lesson])
            if not checked['passed']:
                raise ValueError('实际偏差连同不确定范围仍超过原同步标准。')
            # Q13 remains course-level: this imports a lesson's real measurements only.
            validated[key] = {'scope': 'one_actual_lecture_ten_points_only', 'result': checked,
                              'courseQ13Assigned': False, 'actualPreselection': str(selected_file)}
        elif key == 'Q14':
            from .mooc_alignment import normalized
            captions = read_srt(paths['subtitles'])
            actual_pages=_json(paths['timeline'])['pages']
            rows = record.get('records', [])
            if record.get('issues') != [] or len(rows) != len(captions) or record.get('checkedSubtitles') != len(captions):
                raise ValueError('完整字幕实际检查的数量或问题记录不符合当前源。')
            for caption, row in zip(captions, rows):
                if row.get('actualSrt') != caption or len(row.get('observations', [])) != 3:
                    raise ValueError('字幕实际起中末检查与原SRT不同。')
                if any(str(Path(ob.get('image','')).resolve())not in versions for ob in row['observations']):
                    raise ValueError('字幕实际画面未纳入同版独立阅读文件索引。')
                page=next((p for p in actual_pages if p['start_time']-.001<=caption['start'] and caption['end']<=p['end_time']+.001),None)
                if page is None or row.get('page')!=page['page_id']:
                    raise ValueError('当前字幕跨越实际页面或页面来源不匹配。')
                if any(normalized(ob.get('recognizedText',''))!=normalized(caption['text'])for ob in row['observations']):
                    raise ValueError('实际起中末字幕文字与当前原句不同。')
                if any(ob.get('unreadable') is not False for ob in row['observations']):
                    raise ValueError('仍有不可读字幕。')
                bounds=[row.get('independentSpokenStart'),row.get('independentSpokenEnd')]
                if any(isinstance(value,bool)or not isinstance(value,(int,float))or not math.isfinite(value)for value in bounds)or not 0<=bounds[0]<bounds[1]:
                    raise ValueError('字幕实际声学边界必须是有限、合法的数值。')
                if max(abs(caption['start']-bounds[0]),abs(caption['end']-bounds[1])) > .3:
                    raise ValueError('字幕语音边界未满足原.3秒标准。')
            validated[key] = check_record(key, 'passed', method=record['method'], artifacts=[video, file, paths['subtitles'], *referenced[key]],
                                           measurements={'actualReviewSource': verified, 'checkedSubtitles': len(rows)})
        else:
            _validate_actual_residual(record,video,versions)
            validated[key] = copy.deepcopy(record)
    return {'task': task, 'root': root, 'course': course, 'video': video, 'language': code,
            'checks': validated, 'recordFiles': files, 'reviewSource': verified, 'report': report,
            'allVersions': versions,'actualAuthorizationStageSources':authorization_sources}


def _actual_genuine_stage5_retry_output(task,root,code,receipt,owner):
    """Read an authentic imported output privately during the same normal stage5 retry."""
    import os
    root=Path(root).resolve();operation=task.get('inputs',{}).get('actualMoocOperationId')
    if(task.get('id')!=root.name or task.get('createdBy')!=owner or task.get('status')!='processing'or task.get('currentStage')!=5 or
       task.get('workerPid')!=os.getpid()or task.get('queue',{}).get('state')!='running'or
       not operation or receipt.get('taskId')!=task['id']or receipt.get('actualOperationId')!=operation or
       receipt.get('courseId')!=task['inputs']['moocCourseId']or receipt.get('Q21Changed')is not False):
        raise ValueError('缺少同一实际worker正在执行的精确stage5导入来源。')
    output=receipt.get('actualNormalS5OutputAtImport')
    if not isinstance(output,dict)or output.get('actualNormalCandidateGeneration')is not True:
        raise ValueError('真实Root导入未保存本次正常候选输出。')
    video=root/'runtime'/code/'s5_output/final_video.mp4'
    url='/artifacts/'+str(video.relative_to(root.parents[1]))
    production=receipt.get('actualProducerContractAtImport',{})
    if(output.get('languages',{}).get(code,{}).get('video')!=url or
       receipt.get('actualVideoVersion')!=_stamp(video)or production.get('actualTaskId')!=task['id']or
       production.get('actualOperationId')!=operation or
       production.get('actualRunnerResult',{}).get('output_path')!=str(video)):
        raise ValueError('真实导入输出、完整producer及当前视频版本不一致。')
    # retry_stage removes s5 before the executor saves executionHistory.
    # The authenticated import receipt retains the genuine published output.
    # Consume that exact receipt only after revalidating the complete actual
    # producer/checkpoint and every unchanged pre-stage output.
    for version in [production['actualProducer'],production['actualCheckpoint'],*production['actualFiles'].values()]:
        if _stamp(version['path'])!=version:
            raise ValueError('The genuine published output differs from a complete current producer source.')
    producer=_json(production['actualProducer']['path'])
    if producer['actualRunnerResult']!=production['actualRunnerResult'] or producer['actualFinalFile']!=_stamp(video):
        raise ValueError('The genuine current producer differs from its authenticated import receipt.')
    from datetime import datetime
    history=task.get('executionHistory',[])
    producer_seconds=production['actualProducer']['modifiedNs']/1_000_000_000
    matching=[i for i,row in enumerate(history)
        if datetime.fromisoformat(row['savedAt'].replace('Z','+00:00')).timestamp()>=producer_seconds]
    if not matching or history[-1].get('startStage')!=5:
        raise ValueError('The current S5 retry has no real queue snapshot after this actual producer.')
    index=matching[0];original=history[index]
    expected_outputs={key:original.get('outputs',{}).get(key)for key in['s1','s2','s3','s4']}
    if any(stage.get('status')!='completed' for stage in original.get('stages',[])[:4]):
        raise ValueError('The actual pre-stage snapshots are not complete.')
    if any(value is None for value in expected_outputs.values()):raise ValueError('原真实候选历史缺少完整前四阶段。')
    if any(task.get('outputs',{}).get(key)!=value for key,value in expected_outputs.items()):
        raise ValueError('本次stage5重试已改变原实际S1–S4输出。')
    for later in history[index:]:
        if(later.get('startStage')!=5 or later.get('stages',[])[:4]!=original.get('stages',[])[:4]or
           any(later.get('outputs',{}).get(key)!=value for key,value in expected_outputs.items())or
           later.get('outputs',{}).get('s5')not in[None,output]):
            raise ValueError('真实候选后的历史包含其他阶段、输出或不同媒体，不允许只读沿用。')
    return copy.deepcopy(output)


def consume_explicit_lip_exception_for_gate(root, report):
    """Read-only draft. Raw Q15 is retained; every residual component is mandatory."""
    from .config import configured_persistent_storage_root
    root = Path(root).resolve()
    binding = report.get('explicitUserLipExceptionBinding')
    if binding is None:
        return None
    # Confirmed current loader: latest-api-preview.py lines8/23/28 uses this exact RUN/app-data.
    actual_store=Path(binding['actualStorePath']).resolve()
    configured_store=configured_persistent_storage_root()/'smartcourse/reports/mooc-20261125/app-data/state.json'
    if actual_store!=configured_store.resolve():
        raise ValueError('口形例外的store与已核对的当前RUN配置不同。')
    if not root.is_relative_to(configured_store.parent.parent/'artifacts/tasks'):
        raise ValueError('任务根目录不属于该已核对store的产物根。')
    state = _json(actual_store)
    task = state['tasks'][root.name]
    course = state['moocCourses'][task['inputs']['moocCourseId']]
    if (course['createdBy'] != task['createdBy'] or binding['actualOwner'] != task['createdBy']
            or binding['actualCourseId'] != course['id'] or binding['actualTaskId'] != task['id']
            or list(course_lesson_ids(course)) != ['L01', 'L02']
            or task['inputs']['moocLessonId'] not in ['L01', 'L02']):
        raise ValueError('口形例外不属于当前同账户、两讲或精确任务。')
    original = configured_persistent_storage_root() / 'smartcourse/reports/supervision-20261129/user-accepted-lip-standard-exception-20261130.json'
    if binding['actualUserDecision'] != str(original) or binding['actualUserDecisionVersion'] != _stamp(original):
        raise ValueError('原用户口形决定缺失或版本不同。')
    decision = _json(original)
    if (decision.get('criterion') != EXCEPTION_CRITERION or decision.get('activeLessonIds') != ['L01', 'L02']
            or decision.get('userAllowsDeliveryWithKnownLimitation') is not True
            or decision.get('originalRawSensorResultsUnchanged') is not True or decision.get('otherCriteriaWaived') is not False
            or decision.get('Q21SignedByAgent') is not False):
        raise ValueError('用户例外范围或其他标准限制不匹配。')
    if report['checks']['Q15']['status']!=binding.get('actualRawQ15StatusBeforeImport')or report['checks']['Q15']['status']not in {'pending','failed'}:
        raise ValueError('原Q15状态不符合已明确保留的口形来源。')
    actual_output=task.get('outputs',{}).get('s5')
    if actual_output is None:
        actual_output=None
        for item in report.get('actualGenuineFinalReviewImportReceipts',[]):
            if(item.get('actualTaskId')!=task['id']or item.get('actualOperationId')!=task['inputs'].get('actualMoocOperationId')or
               item.get('actualVideoVersion')!=binding['actualVideoVersion']):continue
            path=Path(item['actualReceipt']['path']).resolve();payload=Path(item['actualPayload']['path']).resolve()
            if(not path.is_relative_to(root/'mooc-checks/reviewed-final-record-imports')or
               not payload.is_relative_to(path.parent)or _stamp(path)!=item['actualReceipt']or _stamp(payload)!=item['actualPayload']):
                raise ValueError('口形例外的本次真实导入收据或原payload版本不同。')
            receipt=_json(path)
            if('Q15_residual'not in receipt.get('actualImportedChecks',[])or
               receipt.get('actualIndependentReview')!=binding['actualRootReviewSource']):continue
            if receipt.get('actualOriginalPayloadVersion')!=item['actualPayload']:
                raise ValueError('口形例外的真实Root导入范围或来源不同。')
            current=_actual_genuine_stage5_retry_output(task,root,binding['language'],receipt,binding['actualOwner'])
            if actual_output is not None and actual_output!=current:raise ValueError('同一视频存在冲突的实际导入输出。')
            actual_output=current
        if actual_output is None:raise ValueError('S5输出缺失且没有同版真实Root导入及正常重试历史。')
    video_url = actual_output['languages'][binding['language']]['video']
    video = root.parents[1] / video_url.removeprefix('/artifacts/')
    if binding['actualVideoVersion'] != _stamp(video):
        raise ValueError('用户例外的残余检查属于旧视频。')
    residual = Path(binding['actualResidualReport']).resolve()
    if not residual.is_relative_to(root) or binding['actualResidualReportVersion'] != _stamp(residual):
        raise ValueError('当前人物残余检查文件无效。')
    record = _json(residual)
    _same_version(record, video.resolve())
    _validate_actual_residual(record,video.resolve(),binding['actualRootReviewedFileVersions'])
    raw = Path(binding['actualOriginalRawLipReport']).resolve()
    if not raw.is_relative_to(configured_persistent_storage_root()) or binding['actualOriginalRawLipVersion'] != _stamp(raw):
        raise ValueError('原始口形失败来源缺失或改变。')
    if binding.get('actualOriginalRawLipReferenceScope')!='historical_L01_179_window_background_only'or binding.get('actualOriginalRawLipReferenceLessonId')!='L01'or binding.get('actualCurrentTargetLessonId')!=task['inputs']['moocLessonId']or binding.get('actualCurrentVideoLipRemeasured')is not False:
        raise ValueError('原179窗仅作为L01历史背景，新片或L02不得标成已重测。')
    raw_record = _json(raw)
    if raw_record.get('passed') is not False and raw_record.get('sensorPassed') is not False:
        raise ValueError('没有明确的原始口形失败状态，不能推定豁免对象。')
    from .authoring_gateway import _verified_review_source
    reviewed = binding.get('actualRootReviewSource')
    if not isinstance(reviewed,dict):raise ValueError('当前例外绑定缺少实际独立复核来源。')
    verified = _verified_review_source(reviewed['route'],reviewed,require_root=True)
    answer = _json(verified['sourceVersions']['answer']['path'])['review']
    for name,version in binding['actualRootReviewedFileVersions'].items():
        actual_file=Path(name).resolve()
        if not actual_file.is_file() or _stamp(actual_file)!=version:
            raise ValueError('Root已读输入文件后来发生变化或缺失：'+str(actual_file))
    if answer.get('actualFinalTarget')!=binding.get('actualRootReviewedTarget') or answer.get('actualReviewedFileVersions')!=binding.get('actualRootReviewedFileVersions') or 'Q15_residual'not in answer.get('reviewedChecks',[]) or answer.get('issues') != [] or answer.get('uncertainties') != []:
        raise ValueError('当前口形例外没有绑定同一真实Root审阅与残余检查范围。')
    expected_raw = configured_persistent_storage_root()/'smartcourse/reports/supervision-20261129/L01-final-actual-sensors/run-002/lips/lip-sync-review.json'
    if raw!=expected_raw.resolve():raise ValueError('相关原始口形项不属于本次用户明确允许的179窗来源。')
    return {'disposition': 'user_approved_known_lip_limitation_residual_checks_passed',
            'rawQ15Status': report['checks']['Q15']['status'], 'rawLipResultChanged': False,
            'historicalRawLipReferenceLessonId':'L01','currentTargetLessonId':task['inputs']['moocLessonId'],
            'currentVideoLipRemeasured':False,
            'actualUserDecision': str(original), 'actualResidualReport': str(residual), 'Q21Changed': False}


def import_reviewed_final_records(app, course_id, owner, payload):
    """Proposed authenticated coordinator entry; no media/model/task-status writes."""
    from datetime import datetime, timezone
    from .config import configured_persistent_storage_root
    import shutil
    import uuid
    context = validate_reviewed_final_import(app, course_id, owner, payload)
    task, root, video = context['task'], context['root'], context['video']
    report = context['report']
    produced_contract=None
    if(task.get('inputs',{}).get('actualMoocOperationId')is not None and
       video==root/'runtime'/context['language']/'s5_output/final_video.mp4'):
        from .mooc_incremental_media import normal_revision_plan
        if normal_revision_plan(task,root)is not None or task['inputs'].get('qualifiedComponentRevision')is not None:
            produced_contract=_read_actual_worker_production(runner=app.pipeline_runner,task=task,root=root,code=context['language'])
    directory = root / 'mooc-checks/reviewed-final-record-imports' / uuid.uuid4().hex
    directory.mkdir(parents=True)
    shutil.copy2(root / 'mooc-checks/acceptance.json', directory / 'before-acceptance.json')
    payload_file=directory/'actual-original-normal-review-records-payload.json'
    write_json(payload_file,payload)
    for key in ['Q12', 'Q14']:
        if key in context['checks']:
            report['checks'][key] = context['checks'][key]
    pending_ten_point_write=None
    if 'Q13' in context['checks']:
        # The original current-scope course aggregation still checks both lessons.
        output = root / 'mooc-checks/final-sync' / context['language'] / 'independent-sync-points.json'
        pending_ten_point_write=(output,_json(context['recordFiles']['Q13'])['points'])
        report['actualImportedLectureTenPointResult'] = context['checks']['Q13']
    if 'Q15_residual' in context['checks']:
        base = configured_persistent_storage_root() / 'smartcourse/reports/supervision-20261129'
        decision = base / 'user-accepted-lip-standard-exception-20261130.json'
        raw = base / 'L01-final-actual-sensors/run-002/lips/lip-sync-review.json'
        binding = {'actualStorePath':str(app.store.path.resolve()),'actualOwner': owner, 'actualCourseId': course_id, 'actualTaskId': task['id'],
            'language': context['language'], 'actualVideoVersion': _stamp(video),
            'actualUserDecision': str(decision), 'actualUserDecisionVersion': _stamp(decision),
            'actualResidualReport': str(context['recordFiles']['Q15_residual']),
            'actualResidualReportVersion': _stamp(context['recordFiles']['Q15_residual']),
            'actualOriginalRawLipReport': str(raw), 'actualOriginalRawLipVersion': _stamp(raw),
            'actualRootReviewSource': context['reviewSource'],
            'actualRootReviewedTarget': {'courseId': course_id, 'taskId': task['id'],
                'lessonId': task['inputs']['moocLessonId'], 'language': context['language'],
                'contentRevision': report['revision'], 'videoVersion': _stamp(video)},
            'actualRootReviewedFileVersions': context['allVersions'],
            'actualRawQ15StatusBeforeImport': report['checks']['Q15']['status'],
            'actualOriginalRawLipReferenceScope':'historical_L01_179_window_background_only',
            'actualOriginalRawLipReferenceLessonId':'L01',
            'actualCurrentTargetLessonId':task['inputs']['moocLessonId'],
            'actualCurrentVideoLipRemeasured':False,
            'actualRawSensorStatusChanged': False, 'actualOtherCriteriaWaived': False, 'Q21Changed': False}
        report['explicitUserLipExceptionBinding'] = binding
        # Validate the effective exception before publishing this binding; raw Q15 stays identical.
        consume_explicit_lip_exception_for_gate(root, report)
    if pending_ten_point_write is not None:
        output,points=pending_ten_point_write
        if output.exists():shutil.copy2(output,directory/'before-independent-sync-points.json')
        write_json(output,points)
    receipt=directory/'actual-reviewed-import-source-binding.json'
    write_json(receipt, {
        'actualAt': datetime.now(timezone.utc).isoformat(), 'courseId': course_id, 'taskId': task['id'],
        'actualOperationId':task['inputs'].get('actualMoocOperationId'),
        'actualVideoVersion': _stamp(video), 'actualRecordFiles': {k: str(v) for k, v in context['recordFiles'].items()},
        'actualOriginalPayloadVersion':_stamp(payload_file),'actualImportedChecks':sorted(context['checks']),
        'actualNormalS5OutputAtImport':copy.deepcopy(task['outputs']['s5']),
        'actualProducerContractAtImport':produced_contract,
        'actualIndependentReview': context['reviewSource'], 'actualOtherQAndTeacherStatusTransferred': False,
        'actualAuthorizationStageSourcesAtImport':context['actualAuthorizationStageSources'],
        'actualOldRawQ15StatusRetained': report['checks']['Q15']['status'], 'Q21Changed': False})
    report.setdefault('actualGenuineFinalReviewImportReceipts',[]).append({
        'actualTaskId':task['id'],'actualOperationId':task['inputs'].get('actualMoocOperationId'),
        'actualVideoVersion':_stamp(video),'actualReceipt':_stamp(receipt),'actualPayload':_stamp(payload_file)})
    write_json(root / 'mooc-checks/acceptance.json', report)
    return {'actualImportedChecks': sorted(context['checks']), 'taskId': task['id'],
            'actualSourceBinding': app.pipeline_runner._url(directory / 'actual-reviewed-import-source-binding.json'),
            'actualTaskStatusChanged': False, 'actualFinalMediaSelectedChanged': False,
            'rawQ15Status': report['checks']['Q15']['status'], 'teacherAcceptance': 'pending_user', 'Q21Changed': False}


def reviewed_final_import_for_worker(runner,task,root,code,video):
    """Revalidate exact genuine normal imports before the existing worker packages output."""
    from types import SimpleNamespace
    from .mooc_acceptance import require_lecture_acceptance
    root=Path(root).resolve();video=Path(video).resolve()
    operation_id=task.get('inputs',{}).get('actualMoocOperationId')
    if operation_id is None:return None
    if root!=(Path(runner.settings.artifact_root)/'tasks'/task['id']).resolve()or not video.is_relative_to(root):
        raise ValueError('正常完成消费的任务或视频不属于当前持久化目录。')
    report=_json(root/'mooc-checks/acceptance.json');video_version=_stamp(video)
    receipts=[r for r in report.get('actualGenuineFinalReviewImportReceipts',[])
        if r.get('actualTaskId')==task['id']and r.get('actualOperationId')==operation_id and r.get('actualVideoVersion')==video_version]
    if not receipts:return None
    state=_json(Path(runner.settings.data_root)/'state.json');owner=task['createdBy'];course_id=task['inputs']['moocCourseId']
    current_receipt=None
    def actual_task(tid,requested_owner,access):
        value=state['tasks'][tid]
        if requested_owner!=owner or value['createdBy']!=owner:raise ValueError('正常完成消费的真实任务所属账户不同。')
        if tid==task['id']and not value.get('outputs',{}).get('s5'):
            actual_output=_actual_genuine_stage5_retry_output(value,root,code,current_receipt,owner)
            value=copy.deepcopy(value)
            value.setdefault('outputs',{})['s5']=actual_output
        return value
    def actual_course(cid,requested_owner):
        value=state['moocCourses'][cid]
        if cid!=course_id or requested_owner!=owner or value['createdBy']!=owner:raise ValueError('正常完成消费的课程所属账户不同。')
        return value
    view=SimpleNamespace(settings=runner.settings,pipeline_runner=runner,
        studio=SimpleNamespace(task=actual_task,root=lambda tid:Path(runner.settings.artifact_root)/'tasks'/tid),
        mooc=SimpleNamespace(course=actual_course,folder=lambda cid:Path(runner.settings.artifact_root)/'mooc'/cid))
    covered=set();consumed=[];authorization_stages=[]
    for item in receipts:
        for key in['actualReceipt','actualPayload']:
            path=Path(item[key]['path']).resolve()
            if not path.is_relative_to(root/'mooc-checks/reviewed-final-record-imports')or _stamp(path)!=item[key]:
                raise ValueError('正常导入收据或原HTTP payload版本不同。')
        receipt=_json(item['actualReceipt']['path']);payload=_json(item['actualPayload']['path'])
        current_receipt=receipt
        if(receipt.get('taskId')!=task['id']or receipt.get('courseId')!=course_id or receipt.get('actualOperationId')!=operation_id or
           receipt.get('actualVideoVersion')!=video_version or receipt.get('actualOriginalPayloadVersion')!=item['actualPayload']or
           payload.get('taskId')!=task['id']or payload.get('language')!=code or receipt.get('Q21Changed')is not False):
            raise ValueError('正常导入收据没有绑定当前同请求、同版任务。')
        context=validate_reviewed_final_import(view,course_id,owner,payload)
        if sorted(context['checks'])!=receipt['actualImportedChecks']or context['reviewSource']!=receipt['actualIndependentReview']:
            raise ValueError('正常导入的真实Root判断或完整检查范围发生变化。')
        production=_read_actual_worker_production(runner,task,root,code)
        if production!=receipt.get('actualProducerContractAtImport'):
            raise ValueError('本次真实producer/checkpoint/PPT/源版本与正常导入时不同。')
        covered.update(context['checks']);consumed.append(item)
        authorization_stages.extend(context['actualAuthorizationStageSources'])
    if covered!=ALLOWED_IMPORTS:raise ValueError('正常完成仍缺少同版Q12/Q13/Q14/Q15残余真实导入，保留待审状态。')
    require_lecture_acceptance(root,phase='final')
    points=_json(root/'mooc-checks/final-sync'/code/'independent-sync-points.json')
    q13=[_json(_owned(view,root,_json(item['actualPayload']['path'])['records']['Q13']))
        for item in consumed if 'Q13'in _json(item['actualPayload']['path'])['records']]
    if not q13 or any(points!=value['points']for value in q13):
        raise ValueError('正常完成的实际同步点与已导入Root同版原记录不同。')
    record={'passed':True,'bytes':video.stat().st_size,'modifiedNs':video.stat().st_mtime_ns,
        'actualTaskId':task['id'],'actualOperationId':operation_id,'actualVideoVersion':video_version,
        'actualChecks':sorted(covered),'actualGenuineRevalidatedImports':consumed,
        'actualCurrentAuthorizationStageSources':authorization_stages,
        'actualNoNewAsrSyncNetOrMediaExecuted':True,'actualRawLipAndTeacherUnchanged':True,'Q21Changed':False}
    completed=any(r['actualCurrentAuthorizationStage'].get('mode')=='actual_owned_server_bound_completed_checked_baseline_release'
        for r in authorization_stages)
    phase='completed_after_authorization'if completed else'pending_operation_authorization'
    target=root/'mooc-checks/reviewed-final-worker-consumption'/code/(operation_id+'-'+phase+'.json')
    if target.exists():
        if _json(target)!=record:raise ValueError('已有正常完成消费记录不能覆盖为其他来源。')
    else:write_json(target,record)
    return record


def _read_actual_worker_production(runner,task,root,code):
    """Read the existing producer contract without invoking any composer or rewriting files."""
    from .selected_media import selected_speech_paths
    from .mooc_incremental_media import normal_revision_plan
    root=Path(root).resolve();paths=selected_speech_paths(root,code)
    qualified=task.get('inputs',{}).get('qualifiedComponentRevision')is not None
    if qualified:
        from .mooc_qualified_revision_assets import qualified_component_revision_plan,_qpath
        plan=qualified_component_revision_plan(runner,task,root)
        work=_qpath(root,plan,Path('s5')/code/'qualified-component-revision');producer=work/'actual-produced-qualified-business.json'
        checkpoint=work/'actual-S5-component-input.json';actual=_json(producer);inputs=_json(checkpoint)
        if actual.get('actualOperationId')!=plan['actualOperationId']or inputs['actualPlan']!=plan:
            raise ValueError('实际qualified producer不属于当前完整来源计划。')
        versions={**inputs['actualSourceFileVersions'],**inputs['actualRecordVersions'],**actual['actualOwnedFileVersions']}
    else:
        plan=normal_revision_plan(task,root)
        if plan is None:raise ValueError('正常完成缺少本次真实增量计划。')
        work=root/'s5'/code/'normal-incremental-business';producer=work/'actual-produced-business-revision.json'
        actual=_json(producer);checkpoint=Path(actual.get('actualInputContract',str(work/'actual-composition-input.json'))).resolve()
        allowed=[(work/'actual-composition-input.json').resolve(),(work/'source-maintenance-role-correction-v1/actual-composition-input-new-approved-code.json').resolve()]
        if checkpoint not in allowed:raise ValueError('Normal producer input contract has an unknown current path.')
        inputs=_json(checkpoint)
        if(actual.get('actualTaskId')!=task['id']or actual.get('actualDirectBaseTaskId')!=task.get('baseTaskId')or
           inputs.get('taskId')!=task['id']or inputs.get('directBaseTaskId')!=task.get('baseTaskId')or inputs.get('actualPlan')!=plan):
            raise ValueError('实际normal producer不属于当前同请求直属版本。')
        versions={**inputs['actualPageSourceVersions'],
            **{v['path']:v for v in inputs['actualRuntimeCodeVersions']+inputs['actualCaptionFonts']},
            **{v['path']:v for v in inputs['currentSpeechFiles'].values()},
            inputs['currentPptx']['path']:inputs['currentPptx'],inputs['selectedPptx']['path']:inputs['selectedPptx']}
    result=copy.deepcopy(actual['actualRunnerResult']);video=Path(result['output_path']).resolve()
    if(video!=root/'runtime'/code/'s5_output/final_video.mp4'or actual['actualFinalFile']!=_stamp(video)or
       Path(result['mooc_manifest']).resolve()!=root/'s5'/code/'mooc-manim/mixed-course.json'):
        raise ValueError('实际producer的视频或manifest目标不同。')
    mixed=_json(result['mooc_manifest'])
    if mixed.get('taskId')!=task['id']or Path(mixed['video']).resolve()!=video:
        raise ValueError('实际mixed不属于当前normal任务及视频。')
    for name in['actualPptxUsed','actualBeforeCaptions']:
        path=Path(result[name]).resolve()
        if not path.is_relative_to(root)or not path.is_file():raise ValueError('实际producer返回了非当前任务文件。')
    if not qualified and(Path(actual['actualPptx']).resolve()!=Path(result['actualPptxUsed']).resolve()or
        Path(actual['actualFullAudio']).resolve()!=paths['audio']or Path(actual['actualSubtitles']).resolve()!=paths['subtitles']):
        raise ValueError('实际producer与当前PPT/WAV/SRT选择不同。')
    if not qualified:
        if _json(actual['actualBboxMap'])!=inputs['actualBboxPolicy']:raise ValueError('原实际布局合同已改变。')
        owned_math=actual.get('actualOwnedMathSourceRecord')
        if owned_math is not None:
            registry=Path(owned_math['path']).resolve()
            if not registry.is_relative_to(root)or _stamp(registry)!=owned_math:
                raise ValueError('本次normal数学owned来源登记版本改变。')
            sources=_json(registry)
            if(sources.get('actualTaskId')!=task['id']or sources.get('actualOperationId')!=task['inputs']['actualMoocOperationId']or
               sources.get('actualRendererReexecuted')is not False):
                raise ValueError('本次normal数学来源登记属于其他实际操作。')
            versions.update(sources['actualSourceFileVersions']);versions[str(registry)]=owned_math
    critical=[producer,checkpoint,video,Path(result['mooc_manifest']),Path(result['actualPptxUsed']),Path(result['actualBeforeCaptions']),
        *[paths[k]for k in['audio','timeline','words','subtitles','selection']]]
    for name,version in versions.items():
        if _stamp(name)!=version:raise ValueError('实际生成时的源/代码/PPT/字形版本已经改变。')
    versions.update({str(path):_stamp(path)for path in critical})
    return {'actualTaskId':task['id'],'actualOperationId':task['inputs']['actualMoocOperationId'],
        'actualProducer':_stamp(producer),'actualCheckpoint':_stamp(checkpoint),
        'actualFiles':versions,'actualRunnerResult':result,'actualNoComposerOrModelCalled':True}


def reviewed_final_runner_result_before_composition(runner,task,root,code):
    """Consume genuine QA before any S5 helper can rewrite already reviewed diagnostics."""
    root=Path(root).resolve();report=_json(root/'mooc-checks/acceptance.json')
    operation=task.get('inputs',{}).get('actualMoocOperationId')
    if not any(r.get('actualTaskId')==task['id']and r.get('actualOperationId')==operation
        for r in report.get('actualGenuineFinalReviewImportReceipts',[])):return None
    actual=_read_actual_worker_production(runner,task,root,code)
    reviewed=reviewed_final_import_for_worker(runner,task,root,code,actual['actualRunnerResult']['output_path'])
    if reviewed is None:raise ValueError('已有当前导入但缺少完整真实同版final审阅，不能仅据文件存在恢复。')
    result=copy.deepcopy(actual['actualRunnerResult']);result['independentFinalReview']=reviewed
    return result
