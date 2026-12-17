"""Retain explicitly selected real graphics when a normal edit changes only speech."""
from pathlib import Path
import copy
import json
import shutil
import zipfile

from .mooc_manim import write_json
from .mooc_acceptance import CONTENT_CHECKS, check_record, pending_report, require_checks


VISUAL_FIELDS = ('page_id', 'unitId', 'title', 'purpose', 'visualKind',
                 'visualDescription', 'visualObjects', 'actions', 'claims')


def _read(path):
    return json.loads(Path(path).read_text())


def _version(path):
    path = Path(path)
    stat = path.stat()
    return {'path': str(path), 'bytes': stat.st_size, 'modifiedNs': stat.st_mtime_ns}


def _same_parts(before, after, *, allow_notes=False):
    with zipfile.ZipFile(before) as a, zipfile.ZipFile(after) as b:
        if set(a.namelist()) != set(b.namelist()):
            return False
        return all(a.read(name) == b.read(name) for name in a.namelist()
                   if not (allow_notes and name.startswith('ppt/notesSlides/')))


def actual_current_ppt_review_images(root,ppt,joint,retained_images,scenes):
    """Use genuine current embedded full-page viewport images, preserving backgrounds separately."""
    from pptx import Presentation
    root=Path(root);ppt=Path(ppt);deck=Presentation(ppt)
    if len(deck.slides)!=len(joint['pages'])or len(retained_images)!=len(joint['pages']):
        raise ValueError('实际当前PPT/图稿/共同页数不同。')
    images=list(map(Path,retained_images));rows=[];partial=False
    for page in joint['pages']:
        if page['visualKind']!='manim':
            rows.append({'page':page['page_id'],'actualMethod':'unchanged_original_native_PPT_page_export',
                'actualReviewImage':_version(images[page['page_id']-1])});continue
        shape=[s for s in deck.slides[page['page_id']-1].shapes if s.name=='MANIM_VIEWPORT_'+page['unitId']]
        keyframe=Path(scenes[str(page['page_id'])]['result']['keyframe'])
        if len(shape)!=1 or shape[0].image.blob!=keyframe.read_bytes():
            raise ValueError('实际当前PPT视口图片与明确选用的真实数学关键帧不同。')
        full=(shape[0].left,shape[0].top,shape[0].width,shape[0].height)==(0,0,deck.slide_width,deck.slide_height)
        if full:images[page['page_id']-1]=keyframe
        else:partial=True
        rows.append({'page':page['page_id'],'actualMethod':'current_full_page_PPT_viewport_exact_embedded_bytes'if full else'requires_actual_current_full_PPT_export',
            'actualEmbeddedKeyframe':_version(keyframe),'actualViewportEmu':[shape[0].left,shape[0].top,shape[0].width,shape[0].height],
            'actualCanvasEmu':[deck.slide_width,deck.slide_height]})
    directory=root/'s1/mooc/no-visual-change-revision/current-ppt-review'/('ppt-version-'+str(ppt.stat().st_mtime_ns));directory.mkdir(parents=True,exist_ok=True)
    record_file=directory/'actual-current-ppt-review-images.json'
    if partial:
        from .pptx_render import render_pptx
        images=list(render_pptx(ppt,directory/('native-images-'+str(ppt.stat().st_mtime_ns)),width=1920))
        if len(images)!=len(joint['pages']):raise ValueError('当前PPT真实完整导出页数不足。')
    record={'actualPpt':_version(ppt),'actualReviewImages':[_version(p)for p in images],
        'actualOriginalBackgroundImagesRetainedForComposition':list(map(str,retained_images)),
        'actualCurrentMathematicalImageMethods':rows,'actualFullPptNativeExportExecuted':partial,
        'actualNewImageOrMathematicalModelCalls':0}
    if record_file.exists():
        if _read(record_file)!=record:raise ValueError('已有实际当前PPT图像审阅来源变化，保留原件并停止。')
    else:write_json(record_file,record)
    return images


def prepare_normal_sentence_revision(coordinator, course_id, spec, task):
    """Derive explicit sentence inputs from this server-created, reviewed visual reuse."""
    import os
    root = coordinator.app.studio.root(task['id']).resolve()
    directory = root / 's1/mooc/no-visual-change-revision'
    reuse_file = directory / 'actual-visual-reuse.json'
    if not reuse_file.is_file():
        return task
    origin = _read(root / 'revision-origin.json')
    base_id = task.get('baseTaskId')
    base = coordinator.app.studio.root(base_id).resolve()
    reuse = _read(reuse_file)
    if (origin.get('currentTaskId') != task['id'] or origin.get('baseTaskId') != base_id
            or Path(origin['retainedOriginalRoot']).resolve() != base
            or reuse.get('actualBeforeTaskId') != base_id
            or reuse.get('actualCurrentTaskId') != task['id']
            or reuse.get('actualAllVisualFieldsEqual') is not True
            or reuse.get('actualPptBodyPartsBytesEqual') is not True):
        raise ValueError('普通语音增量缺少本次真实直属图稿复用记录。')
    course = coordinator.course(course_id, task['createdBy'])
    from .mooc_operation_checks import read_candidate_operation_authority, actual_candidate_task_authorization, actual_checked_baseline_release
    from .mooc_execution_scope import course_lesson_ids
    row = next(r for r in course['lessons'] if r['id'] == spec['id'])
    if row['taskId'] != task['id']:
        raise ValueError('普通增量语音的当前课程任务不一致。')
    decision = actual_checked_baseline_release(coordinator.app, course, task['createdBy'], task['id'])
    if decision is not None:
        active_lesson_ids = list(course_lesson_ids(course))
        active_lesson_ids_source = 'actual_checked_formal_before_course_lesson_ids'
    else:
        authority_path = course.get('options', {}).get('candidateOperationAuthorization')
        if authority_path is None:raise ValueError('普通语音修订没有本次严格before release或明确候选授权。')
        authorization, authority = read_candidate_operation_authority(course, authority_path)
        decision = actual_candidate_task_authorization(coordinator.app, course, task['createdBy'], row, authority, authorization)
        active_lesson_ids = authority['activeLessonIds']
        active_lesson_ids_source = 'explicit_original_candidate_authority'
    before = _read(base / 's1/mooc/joint-plan.json')
    after = _read(root / 's1/mooc/joint-plan.json')
    if len(before['pages']) != len(after['pages']):
        raise ValueError('普通语音增量不能改变实际页面数量。')
    scopes, edits = [], []
    for old, new in zip(before['pages'], after['pages']):
        if any(old.get(k) != new.get(k) for k in VISUAL_FIELDS):
            raise ValueError('普通无视觉语音增量存在图形或数学内容变化。')
        if [s['id'] for s in old['sentences']] != [s['id'] for s in new['sentences']]:
            raise ValueError('普通语音增量不能改变句子编号或顺序。')
        current = [{'id': a['id'], 'oldText': a['text'], 'text': b['text']}
                   for a, b in zip(old['sentences'], new['sentences']) if a['text'] != b['text']]
        if current:
            if new['visualKind'] != 'static':
                raise ValueError('实际动态页语音变化需要独立的新动作词时绑定。')
            edits.extend(current)
            scopes.append({'page': new['page_id'], 'language': 'source', 'kind': 'script',
                           'sentenceEdits': current})
    graphics = _read(root / 's1/mooc/narrative.json').get('actualGraphicsReuse', {})
    if not edits or [s['page'] for s in scopes] != graphics.get('actualChangedSpokenPages'):
        raise ValueError('实际句子变化与已审图稿复用页面不一致。')
    owner_file = directory / 'actual-owner-change-request.json'
    owner_request = _read(owner_file)
    if not owner_request.get('ownerRequest'):
        raise ValueError('普通增量缺少原始HTTP用户请求。')
    from .selected_media import selected_speech_paths
    code = task['inputs']['moocContext']['language']
    paths = selected_speech_paths(base, code)
    options = None
    raw_sources = []
    raw_policy_sources = []
    for scope in scopes:
        pid = scope['page']
        source = paths['directory'] / 'segments' / f'page_{pid:03d}.words.json'
        raw = _read(source)
        method = raw.get('method')
        domain_source = None
        if method == 'independent actual full-page turbo ASR under the fixed per-page policy':
            policy_source = Path(raw['fixedAsrPolicy']).resolve()
            fixed = _read(policy_source)
            if fixed['pages'][str(pid)]['vad_filter'] != raw['vad_filter']:
                raise ValueError('实际原始识别页面与其固定VAD设置不一致。')
            actual = {'initial_prompt': raw['prompt'], 'condition_on_previous_text': fixed['conditionOnPreviousText'],
                      'vad_filter': raw['vad_filter']}
        elif method == 'faster_whisper_actual_word_timestamps':
            actual = copy.deepcopy(raw['transcriptionOptions'])
            if not isinstance(actual, dict) or any(key not in actual for key in ('initial_prompt', 'condition_on_previous_text', 'vad_filter')):
                raise ValueError('真实faster-whisper原记录未完整保存调用参数。')
            if raw.get('fixedAsrPolicy'):
                policy_source = Path(raw['fixedAsrPolicy']).resolve()
                fixed = _read(policy_source)
                if fixed['transcribe'] != actual:
                    raise ValueError('原记录与其真实fixed transcribe参数不同。')
            else:
                base_task = coordinator.app.studio.task(base_id, task['createdBy'], 'edit')
                executed = base_task['inputs'].get('speechSentenceRevision')
                if not isinstance(executed, dict) or base / 'runtime' / code / executed['outputName'] != paths['directory']:
                    raise ValueError('真实faster-whisper记录缺少同一所选输出的原执行输入。')
                policy_source = Path(executed['fixedAsrPolicy']).resolve()
                domain_source = Path(executed['domainAsrSettings']).resolve()
                if not policy_source.is_relative_to(base) or not domain_source.is_relative_to(base):
                    raise ValueError('原识别执行设置不属于实际直属任务。')
                fixed = _read(policy_source);original_domain = _read(domain_source)
                if (fixed['actualParentOptions'] != actual or original_domain['prompt'] != actual['initial_prompt']
                        or ('hotwords' in actual) != ('hotwords' in original_domain)
                        or ('hotwords' in actual and actual['hotwords'] != original_domain['hotwords'])):
                    raise ValueError('原实际transcriptionOptions与原执行fixed/domain参数不同。')
                if original_domain['model'] != os.environ['SMARTCOURSE_WHISPER_MODEL_PATH']:
                    raise ValueError('当前显式识别模型与原真实调用设置不同。')
        else:
            raise ValueError('普通增量缺少明确支持的原始识别设置。')
        raw_policy_sources.append({'actualRawWordRecord': _version(source), 'actualSourceMethod': method,
            'actualRecordedTranscriptionOptions': copy.deepcopy(actual), 'actualFixedPolicy': _version(policy_source),
            'actualExecutedDomainSettings': (_version(domain_source) if domain_source is not None else None)})
        if actual.get('vad_filter') or actual.get('condition_on_previous_text'):
            raise ValueError('普通增量须保持已实际选用的无VAD、无前文识别设置。')
        if options is not None and actual != options:
            raise ValueError('实际受影响页面的原始识别设置不同。')
        options = actual
        raw_sources.append(str(source))
    domain = {'model': os.environ['SMARTCOURSE_WHISPER_MODEL_PATH'],
              'prompt': options.get('initial_prompt', ''), 'actualParentRawWordRecords': raw_sources}
    if 'hotwords' in options:
        domain['hotwords'] = options['hotwords']
    output = root / 's3/normal-sentence-revision'
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / 'actual-fixed-asr-policy.json', {'pages': {str(scope['page']): {'vad_filter': False} for scope in scopes},
        'conditionOnPreviousText': False, 'actualParentOptions': options, 'actualParentRawWordRecords': raw_sources})
    write_json(output / 'actual-domain-asr-settings.json', domain)
    reference = coordinator.app.pipeline_runner._resolve_asset(task['assets']['referenceAudio'])
    original_task = coordinator.app.studio.task(base_id, task['createdBy'], 'edit')
    original_reference = coordinator.app.pipeline_runner._resolve_asset(original_task['assets']['referenceAudio'])
    if reference.read_bytes() != original_reference.read_bytes():
        raise ValueError('当前版本参考音与真实直属版本不同。')
    plan = {'activeLessonIds': active_lesson_ids, 'actualActiveLessonIdsSource': active_lesson_ids_source,
        'actualAuthorizationMode': decision['mode'], 'baseTaskId': base_id,
        'revisionTaskId': task['id'], 'kind': 'script', 'allowProducedCandidateEditing': True,
        'baselineFinalAcceptanceTransferred': False, 'actualAfterJoint': after,
        'actualChangedSentenceRecords': edits, 'actualOriginalOwnerRequest': str(owner_file),
        'actualCandidateAuthorization': decision, 'actualNoVisualChangeReview': str(reuse_file),
        'teacherAcceptance': 'pending_user'}
    write_json(output / 'actual-edit-plan.json', plan)
    settings = {'revisionMode': 'independent_candidate_edit', 'actualEditPlan': str(output / 'actual-edit-plan.json'),
        'baseTaskRoot': str(base), 'baseS3Directory': str(paths['directory']),
        'referenceAudio': str(reference), 'baseReferenceAudio': str(original_reference),
        'fixedAsrPolicy': str(output / 'actual-fixed-asr-policy.json'),
        'domainAsrSettings': str(output / 'actual-domain-asr-settings.json'),
        'actualOriginalAsrParameterSources': raw_policy_sources,
        'nativeSpeed': .85, 'outputName': 's3_output-normal-sentence-revision-'+task['inputs']['actualMoocOperationId']}
    previous = task['inputs'].get('speechSentenceRevision')
    if previous is not None:
        if (previous.get('baseTaskRoot') != str(base)
                or previous.get('actualEditPlan') != settings['actualEditPlan']):
            raise ValueError('既有普通语音配置属于其他直属版本或编辑计划。')
        settings['outputName'] = previous['outputName']
        actual_previous = root / 'runtime' / task['inputs']['moocContext']['language'] / previous['outputName']
        previous_report = actual_previous / 'sentence-revision-report.json'
        if previous_report.is_file():
            recorded = _read(previous_report)
            if recorded.get('requestedEdits') != edits or Path(recorded['baseDirectory']).resolve() != paths['directory']:
                raise ValueError('既有实际语音运行的原始输入与当前编辑不同。')
            if recorded.get('status') == 'failed':
                if (recorded.get('newTtsSentenceCalls') != 0 or recorded.get('newPageAsrCalls') != 0
                        or recorded.get('error') != '句级修订须显式使用现有CPU原模型路径。'):
                    raise ValueError('已生成或识别的失败语音需单独处理，禁止普通恢复重复生成。')
                runs = list(actual_previous.parent.glob('s3_output-normal-sentence-revision*/sentence-revision-report.json'))
                settings['outputName'] = 's3_output-normal-sentence-revision-attempt' + f'{len(runs)+1:03d}'
                write_json(output / 'actual-zero-model-call-failure-continuation.json', {
                    'actualOriginalFailure': str(previous_report), 'actualPreviousNewTtsCalls': 0,
                    'actualPreviousNewAsrCalls': 0, 'actualIndependentNextDirectory': settings['outputName'],
                    'actualOriginalFailureFilesRetained': True})
    coordinator.app.mutate_task(task['id'], lambda value, data: value['inputs'].update(
        repairScope=scopes, speechSentenceRevision=settings))
    return coordinator.app.studio.task(task['id'], task['createdBy'], 'edit')


def reuse_selected_no_visual_change_content(task, root, joint, gateway, progress):
    """An explicit unchanged-graphics branch; failures never trigger another generator."""
    root = Path(root).resolve()
    origin_file = root / 'revision-origin.json'
    request_file = root / 's1/mooc/pending-content-repair.json'
    retained_request = root / 's1/mooc/no-visual-change-revision/actual-owner-change-request.json'
    resume_reviewed = not request_file.is_file() and retained_request.is_file()
    if not task.get('baseTaskId') or not origin_file.is_file() or not (request_file.is_file() or resume_reviewed):
        return None
    origin, request = _read(origin_file), _read(retained_request if resume_reviewed else request_file)
    if not request.get('ownerRequest'):
        return None
    base = Path(origin['retainedOriginalRoot']).resolve()
    if (origin.get('currentTaskId') != task['id'] or origin.get('baseTaskId') != task['baseTaskId']
            or base.name != task['baseTaskId'] or base.parent != root.parent):
        raise ValueError('实际增量版本的直属来源与revision-origin不一致。')
    before = _read(base / 's1/mooc/joint-plan.json')
    if len(before['pages']) != len(joint['pages']):
        return None
    changed = []
    for old, new in zip(before['pages'], joint['pages']):
        if any(old.get(key) != new.get(key) for key in VISUAL_FIELDS):
            return None
        old_ids, new_ids = [s['id'] for s in old['sentences']], [s['id'] for s in new['sentences']]
        if old_ids != new_ids:
            return None
        if old['script_text'] != new['script_text']:
            changed.append(new['page_id'])
    if not changed:
        return None
    if resume_reviewed:
        directory = retained_request.parent
        saved = _read(directory / 'actual-visual-reuse.json')
        narrative = _read(root / 's1/mooc/narrative.json')
        report = _read(root / 'mooc-checks/acceptance.json')
        structure = _read(root / 's1/course_structure.json')
        if (saved.get('actualBeforeTaskId') != base.name or saved.get('actualCurrentTaskId') != task['id']
                or narrative.get('actualGraphicsReuse', {}).get('actualChangedSpokenPages') != changed
                or saved.get('actualAllVisualFieldsEqual') is not True
                or saved.get('actualPptBodyPartsBytesEqual') is not True
                or narrative.get('revision') != joint['contentRevision']
                or [(p['page_id'], p['script_text']) for p in narrative['pages']]
                != [(p['page_id'], p['script_text']) for p in joint['pages']]
                or structure.get('task_id') != task['id']):
            raise ValueError('已审无视觉修改恢复记录与当前实际任务或讲稿不同。')
        for version in saved['actualOriginalVersions']:
            if _version(version['path']) != version:
                raise ValueError('恢复所用原图稿或语音来源实际版本已改变。')
        output = root / 's1/generated.pptx'
        source_marker = saved.get('actualPptSourceSelectionMethod')
        if source_marker is None:
            resume_source = base / 's1/generated.pptx'
        elif source_marker == 'actual_Root_reviewed_owned_quality_PPT_and_normal_outputs':
            from .selected_media import selected_speech_paths
            from .selected_parameterized_math import _reviewed_owned_quality_context
            resume_paths = selected_speech_paths(base, task['inputs']['moocContext']['language'])
            resume_selection = _read(resume_paths['selection'])
            resume_context = _reviewed_owned_quality_context(base, task['inputs']['moocContext']['language'], resume_selection, resume_paths)
            version = saved.get('actualCurrentReviewedPpt')
            if resume_context is None or not isinstance(version, dict) or _version(version['path']) != version:
                raise ValueError('恢复缺少同一严格已审质量PPT或当前精确版本。')
            resume_source = Path(resume_context[0]['actualComposition']['ppt']).resolve()
            if resume_source != Path(version['path']).resolve():
                raise ValueError('恢复所用PPT不是原保存的同一已审质量来源。')
        elif source_marker == 'legacy_selected_PPT_with_original_body_validation':
            version = saved.get('actualCurrentReviewedPpt')
            if not isinstance(version, dict) or _version(version['path']) != version:
                raise ValueError('恢复所用legacy PPT来源版本缺失或改变。')
            resume_source = Path(version['path']).resolve()
            if not resume_source.is_relative_to(base):raise ValueError('恢复的legacy PPT不属于实际直属来源。')
        else:
            raise ValueError('未知的PPT来源恢复标记，不能使用旧版或任意文件。')
        if not _same_parts(resume_source, output, allow_notes=True):
            raise ValueError('恢复所用当前PPT主体与实际原版不同。')
        from pptx import Presentation
        if [s.notes_slide.notes_text_frame.text for s in Presentation(output).slides] != [p['script_text'] for p in joint['pages']]:
            raise ValueError('恢复所用PPT备注未对应当前共同讲稿。')
        # The production reviewer validates its complete captured input before
        # reusing an existing actual independent answer. Changed input is reviewed.
        from .mooc_review import review_lecture_content
        measured_gateway = copy.copy(gateway)
        review_calls = []
        original_respond = gateway.respond
        def actual_counted_respond(*args, **kwargs):
            review_calls.append({'responseRecord': str(kwargs.get('response_record_path') or ''),
                'model': measured_gateway.settings.gateway_model})
            return original_respond(*args, **kwargs)
        measured_gateway.respond = actual_counted_respond
        review_images=actual_current_ppt_review_images(root,output,joint,saved['actualImagesRetained'],
            _read(root/'s1/mooc/animation-manifest.json'))
        refreshed = review_lecture_content(joint, structure,
            review_images, measured_gateway, root, narrative['revision'])
        if refreshed['issues']:
            raise ValueError('恢复后的实际内容检查仍有问题：' + json.dumps(refreshed['issues'], ensure_ascii=False))
        before_review = directory / 'actual-content-review-before-resume-version-check.json'
        if not before_review.exists():
            shutil.copy2(root / 'mooc-checks/acceptance.json', before_review)
        report['checks'].update({key: value for key, value in refreshed['checks'].items()
                                 if key in CONTENT_CHECKS and key != 'Q11'})
        require_checks(report, CONTENT_CHECKS, '同版已审内容阶段恢复', revision=narrative['revision'])
        write_json(root / 'mooc-checks/acceptance.json', report)
        write_json(directory / 'actual-reviewed-content-stage-resume.json', {
            'actualTaskId': task['id'], 'actualJointPlan': str(root / 's1/mooc/joint-plan.json'),
            'actualOriginalOwnerRequest': str(retained_request), 'actualCurrentContentReview': str(root / 'mooc-checks/acceptance.json'),
            'actualContentChecksAndVersionsRevalidated': True, 'actualNewImageCalls': 0,
            'actualReviewGatewayRespondInvocations': len(review_calls), 'actualReviewGatewayCalls': review_calls,
            'actualReviewCallCountingMethod': 'count actual respond invocations of this copied reviewer gateway; cached prior answers cause no invocation',
            'actualFinalAcceptanceTransferred': False})
        from .mooc_revision import media_repair_scope
        return {'pageCount': len(joint['pages']), 'courseStructure': str(root / 's1/course_structure.json'),
            'lectureScript': str(root / 's1/lecture.txt'), 'pptx': str(output), 'inputMode': 'topic',
            'reviewStatus': report['status'], 'contentAcceptance': str(root / 'mooc-checks/acceptance.json'),
            'repairScope': media_repair_scope(before, joint)}
    code = task['inputs']['moocContext']['language']
    from .selected_media import selected_speech_paths
    paths = selected_speech_paths(base, code)
    selection = _read(paths['selection'])
    ppt = selection.get('ppt', {})
    if ppt.get('styleDisposition') != 'current_user_selected_original_template_diagrams':
        return None
    from .selected_parameterized_math import _reviewed_owned_quality_context
    quality_context = _reviewed_owned_quality_context(base, code, selection, paths)
    source_mode = 'legacy_selected_PPT_with_original_body_validation'
    legacy_source = Path(ppt['selectedPptx']).resolve()
    if quality_context is not None:
        source = Path(quality_context[0]['actualComposition']['ppt']).resolve()
        source_mode = 'actual_Root_reviewed_owned_quality_PPT_and_normal_outputs'
    else:
        source = legacy_source
    if not source.is_file() or not source.is_relative_to(base):
        raise ValueError('当前选定原课件不存在或不属于实际直属版本。')
    producer_ppt = Path(ppt['actualSourcePptx']).resolve()
    if not producer_ppt.is_file() or not _same_parts(source, producer_ppt, allow_notes=True):
        raise ValueError('当前原课件主体与实际选定生成来源不一致。')
    images = [Path(ppt['actualImages']) / f'slide_{i:03d}.png' for i in range(1, len(joint['pages']) + 1)]
    if any(not p.is_file() for p in images):
        raise ValueError('当前选定原课件缺少真实页面图。')
    directory = root / 's1/mooc/no-visual-change-revision'
    directory.mkdir(parents=True, exist_ok=True)
    protected = [_version(p) for p in (source, producer_ppt, *images, paths['selection'],
                                      paths['audio'], paths['timeline'], paths['words'], paths['subtitles'])]
    if legacy_source != source and legacy_source.is_file():protected.append(_version(legacy_source))
    output = root / 's1/generated.pptx'
    if output.exists() and not (directory / 'retained-cloned-ppt-before-notes.pptx').exists():
        shutil.copy2(output, directory / 'retained-cloned-ppt-before-notes.pptx')
    from .pptx_notes import write_speaker_notes
    from pptx import Presentation
    already_current=(output.is_file()and _same_parts(source,output,allow_notes=True)and
        [s.notes_slide.notes_text_frame.text for s in Presentation(output).slides]==[p['script_text']for p in joint['pages']])
    if not already_current:
        shutil.copy2(source, output)
        write_speaker_notes(output, joint['pages'])
    if not _same_parts(source, output, allow_notes=True):
        raise ValueError('无视觉修改分支改变了原课件主体。')
    narrative = copy.deepcopy(_read(base / 's1/mooc/narrative.json'))
    by_id = {p['page_id']: p for p in joint['pages']}
    from .selected_native_components import selected_math_render
    timeline = _read(paths['timeline'])
    animation_versions, scenes = [], {}
    for page in narrative['pages']:
        current = by_id[page['page_id']]
        for key in ('script_text', 'purpose', 'sentences', 'visualObjects', 'claims', 'actions', 'sourceIds', 'concepts'):
            if key in current:
                page[key] = copy.deepcopy(current[key])
        if current['visualKind'] == 'manim':
            original = before['pages'][page['page_id'] - 1]
            if original['script_text'] != current['script_text']:
                raise ValueError('动态页讲稿已修改，须按实际新词时明确绑定，不能使用此静态语音增量分支。')
            item = next(p for p in timeline['pages'] if p['page_id'] == current['page_id'])
            rendered = selected_math_render(base, code, original, item)
            declaration = {'externalActualResult': rendered['selectedMediaResult'],
                'source': rendered['source'], 'input': rendered['scene'], 'timing': rendered['timing'],
                'independentMathReview': rendered.get('actualQualityRetimingVisualReview', rendered['review']),
                'executableByGenericProgramGenerator': False}
            page['scene'] = declaration
            scenes[str(page['page_id'])] = {'scene': declaration, 'result': rendered,
                'actualSelectedUnchangedSourceReused': True, 'actualNewProgramExecution': False}
            animation_versions.extend(rendered['artifactVersions'])
    narrative.update(revision=joint['contentRevision'], planRevision=joint['planRevision'],
        jointPlan=str(root / 's1/mooc/joint-plan.json'),
        mediaSelection=str(root / 'runtime' / code / 'selected-media-version.json'),
        actualGraphicsReuse={'actualBaseTaskId': base.name, 'actualBaseSelection': str(paths['selection']),
            'actualComparedFields': list(VISUAL_FIELDS), 'actualPptBodyPartsByteIdentical': True,
            'actualChangedSpokenPages': changed, 'actualNewImageOrMathematicalGeneration': False})
    # Coverage quotations remain exact current teaching text; a greeting cannot add coverage.
    for ref in narrative.get('conceptReferences', []):
        if ref['quote'] not in by_id[ref['page']]['script_text']:
            raise ValueError('原覆盖引用未出现在当前讲稿中，须重新进行实际覆盖检查。')
    from .mooc_narrative import apply_narrative
    from .course_agent import save_structure
    from .narration import export_lecture_text
    structure = apply_narrative(_read(base / 's1/course_structure.json'), narrative)
    old_generation = copy.deepcopy(structure.get('generation'))
    generation = {'generator': 'actual-selected-ppt-no-visual-change-speech-revision',
        'actualOriginalImageGeneration': ppt, 'actualRetainedOriginalGenerationRecord': old_generation,
        'selection': str(root / 'runtime' / code / 'selected-media-version.json'),
        'currentSelection': str(root / 'runtime' / code / 'selected-media-version.json'),
        'actualOriginalSelection': str(paths['selection']),
        'actualNoNewPptImageOrAnimationGeneration': True, 'actualEligibility': str(directory / 'actual-visual-reuse.json')}
    structure.update(task_id=task['id'], generated_pptx=str(output), generation=generation,
        language_code=code, total_pages=len(joint['pages']))
    write_json(directory / 'actual-visual-reuse.json', {'actualBeforeTaskId': base.name,
        'actualCurrentTaskId': task['id'], 'actualBeforeSelection': str(paths['selection']),
        'actualPptSourceSelectionMethod': source_mode, 'actualRetainedLegacyPptPointer': str(legacy_source),
        'actualCurrentReviewedPpt': _version(source),
        'actualQualityReceipt': (selection['math']['actualReviewedQualityReceipt'] if quality_context is not None else None),
        'actualComparedVisualFields': list(VISUAL_FIELDS), 'actualAllVisualFieldsEqual': True,
        'actualPptBodyPartsBytesEqual': True, 'actualImagesRetained': list(map(str, images)),
        'actualOriginalVersions': protected, 'actualNewGenericSceneOrImageGenerated': False})
    manifest = root / 's1/generation-manifest.json'
    if manifest.exists() and not (directory / 'retained-original-generation-manifest.json').exists():
        shutil.copy2(manifest, directory / 'retained-original-generation-manifest.json')
    write_json(manifest, generation)
    save_structure(structure, root / 's1/course_structure.json')
    write_json(root / 's1/mooc/narrative.json', narrative)
    write_json(root / 's1/mooc/animation-manifest.json', scenes)
    progress(1, 'running', 76, {'step': '原图稿与实际数学来源保持，仅写新讲稿备注并检查当前内容', 'changedSpokenPages': changed})
    from .mooc_review import review_lecture_content
    review_images=actual_current_ppt_review_images(root,output,joint,images,scenes)
    review = review_lecture_content(joint, structure, review_images, gateway, root, narrative['revision'])
    if review['issues']:
        raise ValueError('无视觉修改版本仍有真实内容问题：' + json.dumps(review['issues'], ensure_ascii=False))
    report = pending_report(task['id'], narrative['revision'])
    report['checks'].update({k: v for k, v in review['checks'].items() if k in CONTENT_CHECKS})
    report['checks']['Q11'] = check_record('Q11', 'passed',
        method='unchanged_selected_actual_programs_and_recorded_independent_frame_decisions_reused',
        artifacts=animation_versions, measurements={'actualScenes': len(scenes),
            'actualNewAnimationExecution': False, 'actualFinalSpeechSynchronizationTransferred': False})
    require_checks(report, CONTENT_CHECKS, '当前无视觉修改内容实际审查', revision=narrative['revision'])
    report['status'] = 'content_checks_passed_final_media_pending'
    write_json(root / 'mooc-checks/acceptance.json', report)
    narrative['visualAcceptance'] = 'current_content_reviewed_with_byte_identical_selected_graphics'
    write_json(root / 's1/mooc/narrative.json', narrative)
    for version in protected:
        if _version(version['path']) != version:
            raise ValueError('实际直属版本的原选定文件在增量内容处理期间发生变化。')
    retained_request = directory / 'actual-owner-change-request.json'
    if retained_request.exists() and retained_request.read_bytes() != request_file.read_bytes():
        original_prior=base/'s1/mooc/no-visual-change-revision/actual-owner-change-request.json'
        def declared_clone(value):
            if isinstance(value,str):
                if value==base.name:return task['id']
                return value.replace(str(base),str(root)).replace('/tasks/'+base.name+'/', '/tasks/'+task['id']+'/')
            if isinstance(value,list):return [declared_clone(v)for v in value]
            if isinstance(value,dict):return {declared_clone(k):declared_clone(v)for k,v in value.items()}
            return value
        if not original_prior.is_file()or declared_clone(_read(original_prior))!=_read(retained_request):
            raise ValueError('已保存的实际请求不同且并非直属原版本声明复制，不能覆盖。')
        archived=directory/'retained-prior-owner-change-requests'/(base.name+'.json');archived.parent.mkdir(parents=True,exist_ok=True)
        if archived.exists():
            if archived.read_bytes()!=retained_request.read_bytes()or archived.stat().st_mtime_ns!=retained_request.stat().st_mtime_ns:
                raise ValueError('既有原请求归档不同，不能覆盖。')
        else:shutil.copy2(retained_request,archived)
        write_json(archived.with_suffix('.source.json'),{'actualOriginalBeforeTaskRequest':_version(original_prior),
            'actualRetainedPriorCloneRequest':_version(archived),'actualDeclaredClonePathRelocationOnly':True,
            'actualCurrentPendingRequest':_version(request_file),'actualUnknownRequestReplacementAllowed':False})
        retained_request.unlink()
    if not retained_request.exists():
        shutil.copy2(request_file, retained_request)
    request_file.unlink(missing_ok=True)
    from .mooc_revision import media_repair_scope
    scope = media_repair_scope(before, joint)
    write_json(root / 's1/mooc/actual-media-update-scope.json', {'repairScope': scope,
        'actualOriginalGraphicsAndMathUnchanged': True, 'actualNoFinalAcceptanceTransferred': True})
    return {'pageCount': len(joint['pages']), 'courseStructure': str(root / 's1/course_structure.json'),
        'lectureScript': str(export_lecture_text(structure, root / 's1/lecture.txt')), 'pptx': str(output),
        'inputMode': 'topic', 'reviewStatus': report['status'],
        'contentAcceptance': str(root / 'mooc-checks/acceptance.json'), 'repairScope': scope}
