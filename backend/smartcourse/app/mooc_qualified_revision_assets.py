import os
"""Explicit same-request reuse of actual qualified page components.

This module has no model substitution or exception-triggered production branch.
An absent plan uses the original generation flow. A mismatching explicit plan fails.
"""
from pathlib import Path
from datetime import datetime, timezone
import copy
import json
import shutil
import wave

from .mooc_media import _stamp
from .mooc_manim import write_json
from .mooc_acceptance import require_lecture_acceptance
from .mooc_execution_scope import course_lesson_ids, snapshot_scope_name
from .selected_media import selected_speech_paths

PROTOCOL='actual_same_request_qualified_component_revision_v1'

def component_choice_contract():
    """Describe the complete real role mapping submitted by the current author."""
    pointer={'record':'absolute actual JSON path','fieldPath':['exact','JSON','keys','or integer list indices']}
    return {'protocol':PROTOCOL,'actualSourceAssetVersions':{'absolute resolved path':{'path':'same absolute path','bytes':'integer','modifiedNs':'integer'}},
        'actualExpectedAvatarConfiguration':{'engine':'flashhead','modelType':'Lite','weights':'actual original persistent weights path',
            'precision':'bf16','generationFps':25,'frameSize':[512,512],'faceCrop':False},
        'actualVersionRule':'Include every file actually consumed, including complete source joint/selection/timeline, all page WAV/raw/timing/sentence sidecars, reference photo/audio, native generation records/inputs/output, source PPT and actual images/math programs, review and dependency records. Never alter old files.',
        'pages':'One complete row for every current canonical page in exact order. Return actual paths from the catalog and inspect their original provenance; no fixed case authorization.',
        'pageFields':{'page':'actual page_id integer','actualReuseMode':'base_exact | qualified_exact | actual_new_render',
            'actualSourceTaskId':'actual same-owner source whose complete sentence ID/text/order matches this current page',
            'actualTaskOwnedQualityMaterialReceipt':'optional actual same-owner/course/lesson independently requested QC material receipt from this pending task or an exact genuinely completed prior after task; only after real speech/avatar outputs physically exist',
            'actualSourceWave':'actual selected page WAV','actualSourceRawWordRecord':'paired original .words.json',
            'actualSourcePageTiming':'paired original .timing.json','actualSourceNormalizedAvatar':'actual complete normalized original page movie',
            'actualOriginalFileVersions':'same complete path-to-version dictionary for actually read sources on this page',
            'actualPageWordProjectionBinding':{'mode':'direct_native_or_composite_page_projection | retained_original_fixed_full_page_ASR',
                'actualOriginalWordRecord':'required for retained original mode','actualOriginalRecognitionWave':'required for retained original mode',
                'actualOriginalAsrPolicy':'required for retained original mode','actualOriginalIndependentVoiceScopeRecords':['actual source checks; required for retained original mode']},
            'actualAvatarGenerationSourceRecords':['complete actual original input/launch/progress/generation/normalization/segment records'],
            'actualAvatarReferenceImage':pointer,
            'actualAvatarConfigurationFields':'one actual JSON pointer per exact actualExpectedAvatarConfiguration key',
            'actualAvatarAudioBinding':{'mode':'whole_page_native | whole_page_native_recorded_input | qualified_composite_native_page',
                'normalizationOutput':pointer,'normalizationAudio':pointer,'nativeAudioSnapshot':'pointer only for genuine whole_page_native',
                'actualExecutedNativeAudio':'pointer for whole_page_native_recorded_input','actualCompletedNativeOutput':'pointer for recorded-input mode',
                'actualNormalizationRawInput':'pointer for recorded-input mode','actualExecutedNativeLauncher':'actual original path for recorded-input mode',
                'actualOriginalNativeInputs':'actual original path for recorded-input mode','actualExecutedSegmentMap':'actual original path for composite mode',
                'actualNativeSourceRecords':['complete actual composite source records'],
                'actualPcmSegments':[{'actualTargetStartSample':'integer','actualTargetEndSample':'integer exclusive',
                    'actualSourceStartSample':'integer','actualSourceEndSample':'integer exclusive','actualOriginalInputAudio':'actual original WAV',
                    'actualOriginalNativeVideo':'actual original native movie','actualGenerationSourceRecords':['actual original input/configuration records'],
                    'actualOriginalNativeFrameRange':'actual integer [start,endExclusive]','actualOutputFrameRange':'actual integer [start,endExclusive]'}]},
            'actualPptSource':{'actualSourcePptx':'actual current reviewed PPT path; catalog actualSelectedPptx.path overrides stale legacy metadata',
                'actualSourcePage':'integer','actualCompositionImage':'actual already used page PNG'},
            'actualMathSource':{'mode':'reuse_actual_render | execute_actual_cairo_program',
                'source':'actual reviewed source program; backend-materialized current Codex source for actualAuthoredProgramPage when newly authored',
                'input':'actual source input JSON','timing':'actual source timing JSON','renderedTiming':'actual source renderer events',
                'result':'actual original real result record','actualWordAlignment':'actual full current source page words/actions alignment JSON',
                'actualIndependentVisualReviews':['actual original review paths'],'className':'actual native Cairo class identifier',
                'environment':'only actual UNIT/MATH_UNIT values','sourceSize':'actual source probe width/height',
                'viewport':'actual PPT canvas box/sourceSize','video':'actual source CFR presentation; required for reuse',
                'actualOriginalRendererVideo':'actual original renderer movie; required for reuse, retain separate count',
                'actualAuthoredProgramPage':'actual current page integer only for genuinely new Codex source text'}},
        'actualGeneratedMathPrograms':[{'page':'actual current mathematical page','sourceText':'complete actual current Codex-authored Cairo program',
            'className':'exact declared class','actualTemplateSourceVersion':'actual original template path/bytes/modifiedNs present in version map'}],
        'actualConfigurationDerivations':{'actual_completion_FlashHead_Lite_family':'exact original sameModel string -> engine/modelType only',
            'actual_completion_bfloat16_dtype':'exact original bfloat16 -> bf16 protocol representation',
            'actual_completion_frame_dimensions':'actualWidthFieldPath and actualHeightFieldPath -> frameSize',
            'actual_native_lite_command_value':'exact original model_type=lite -> Lite',
            'actual_native_command_option':'read one unique --option from actual recorded argv or PID/PPID/full command; no default value'},
        'actualRootReviewRule':'Backend binds the complete language/pages/roles/configuration/versions JSON immutably; Root must actually answer before production. Source compatibility grants no after QA, final synchronization or Q21.'}

def _qpath(root,plan,relative):
    from .mooc_p6_pronunciation_revision import stage_path
    return stage_path(root,plan,relative)


def _read(path):return json.loads(Path(path).read_text())


def _actual_component_speech_paths(runner,task,root,item,code):
    if item.get('actualPronunciationSourceMaterial')is not None:
        from .mooc_p6_pronunciation_revision import material_paths
        return material_paths(item)
    if item.get('actualTaskOwnedQualityMaterialReceipt')is not None:
        from .mooc_actual_quality_materials import quality_component_source_paths
        return quality_component_source_paths(runner,task,root,item,code)
    source_root=(Path(runner.settings.artifact_root)/'tasks'/item['actualSourceTaskId']).resolve()
    return selected_speech_paths(source_root,code)


def _actual_quality_material_calls(runner,task,root,plan):
    result={'TTS':0,'pageASR':0,'independentSentenceASR':0,'FlashHeadLiteNative':0};seen=set();measurements=[]
    for item in plan['pages']:
        marker=item.get('actualTaskOwnedQualityMaterialReceipt')
        if marker is None or marker in seen:continue
        from .mooc_actual_quality_materials import quality_component_source_paths
        record=quality_component_source_paths(runner,task,root,item,plan['language'])['actualMaterial'];seen.add(marker)
        if record['actualCurrentTaskId']!=task['id']or record['actualOperationId']!=plan['actualOperationId']:continue
        for key in result:result[key]+=record['actualGenerationCallCounts'][key]
        independent=record['actualGenerationCallCounts']['independentSentenceASR']
        if independent:
            recovery=record['actualSpeechMaterial']['actualExistingOutputRecovery']
            input_file=Path(recovery['inputRecord']).resolve();versions=record['actualSourceFileVersions']
            if versions.get(str(input_file))!=_stamp(input_file):raise ValueError('The actual independent measurement recovery receipt changed.')
            source=_read(input_file)['actualRecoveryInputs']['recovery']
            rows={name:source[name]for name in ['independentCallInput','independentRaw','independentWave']}
            for version in rows.values():
                if versions.get(version['path'])!=version or _stamp(version['path'])!=version:
                    raise ValueError('An actual external sentence-ASR measurement source changed.')
            call=_read(rows['independentCallInput']['path'])
            if independent!=recovery['independentSentenceAsrCalls']or call['actualSingleSentenceAsrCallCount']!=independent:
                raise ValueError('The actual independent sentence-ASR call count differs from its real call input.')
            measurements.append({'actualCurrentTaskId':task['id'],'actualOperationId':plan['actualOperationId'],
                'actualSentenceId':source['failedSentenceId'],'actualIndependentSentenceAsrCalls':independent,
                'actualExecutionRole':'same-operation independent complete-sentence ASR in a separate measurement process',
                'actualRecoveryInputRecord':_stamp(input_file),'actualSources':rows})
    result['actualIndependentMeasurementSources']=measurements
    return result


def _same_worker_materialization_calls(counts):
    return {key:counts[key]for key in ['TTS','pageASR','FlashHeadLiteNative']}


def _same_operation_independent_measurements(counts):
    return {'independentSentenceASR':counts['independentSentenceASR'],
        'actualMeasurementSources':counts['actualIndependentMeasurementSources']}

def _same(a,b):
    with Path(a).open('rb')as x,Path(b).open('rb')as y:
        while True:
            one,two=x.read(1048576),y.read(1048576)
            if one!=two:return False
            if not one:return True

def _copy(source,destination):
    source,destination=Path(source).resolve(),Path(destination).resolve()
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():
        if not _same(source,destination)or source.stat().st_mtime_ns!=destination.stat().st_mtime_ns:
            raise ValueError('Existing component differs from the explicit actual source: '+str(destination))
    else:shutil.copy2(source,destination)
    if not _same(source,destination)or source.stat().st_mtime_ns!=destination.stat().st_mtime_ns:
        raise ValueError('Actual component copy differs in bytes or modification time.')
    return {'source':_stamp(source),'destination':_stamp(destination),'directBytesEqual':True,'modifiedNsEqual':True}

def _owned(root,value):
    path=Path(value).resolve()
    if not path.is_relative_to(root)or not path.is_file():raise ValueError('Actual component is absent or belongs to another task: '+str(path))
    return path

def _pcm(path):
    with wave.open(str(path),'rb')as audio:
        if(audio.getnchannels(),audio.getsampwidth(),audio.getframerate())!=(1,2,24000):
            raise ValueError('Qualified page reuse currently requires actual mono PCM16/24kHz.')
        return audio.readframes(audio.getnframes())

def _bound(plan,path):
    path=Path(path).resolve();expected=plan['actualSourceAssetVersions'].get(str(path))
    from .config import configured_persistent_storage_root
    if not path.is_relative_to(configured_persistent_storage_root()):raise ValueError('Actual qualified source is outside the persistent volume.')
    if expected is None or _stamp(path)!=expected:raise ValueError('An actually used source has no unchanged explicit version: '+str(path))
    return path

def _pointer(record,path):
    value=record
    for key in path:value=value[key]
    return value

def _record_value(plan,reference):
    record=_read(_bound(plan,reference['record']))
    value=_pointer(record,reference['fieldPath'])
    derivation=reference.get('actualDerivation')
    if derivation is None:return value
    if derivation=='actual_native_command_option':
        import shlex
        if isinstance(value,str):
            lines=[line.strip()for line in value.splitlines()if line.strip()]
            if len(lines)!=2 or lines[0].split()[:2]!=['PID','PPID']:
                raise ValueError('The actual recorded native command/process format is unknown.')
            value=shlex.split(lines[1])
            if not value[0].isdigit()or not value[1].isdigit():raise ValueError('Actual native process identifiers are missing.')
            value=value[2:]
        if not isinstance(value,list)or any(not isinstance(v,str)for v in value):
            raise ValueError('The actual native command is not a recorded argument list.')
        option=reference['actualOption']
        if not isinstance(option,str)or not option.startswith('--')or value.count(option)!=1:
            raise ValueError('The actual native command option is absent or duplicated.')
        index=value.index(option)
        if index+1>=len(value)or value[index+1].startswith('--'):raise ValueError('The actual native command option has no value.')
        return value[index+1]
    raise ValueError('Unknown actual recorded-value derivation; no configuration default is allowed.')

def _actual_avatar_config_value(plan,key,reference):
    derivation=reference.get('actualConfigurationDerivation')
    if derivation=='actual_completion_frame_dimensions':
        if key!='frameSize':raise ValueError('Actual frame dimensions cannot describe another configuration field.')
        record=_read(_bound(plan,reference['record']))
        values=[_pointer(record,reference[k])for k in['actualWidthFieldPath','actualHeightFieldPath']]
        if any(isinstance(v,bool)or not isinstance(v,int)or v<=0 for v in values):raise ValueError('Actual completion frame dimensions are invalid.')
        return values
    value=_record_value(plan,reference)
    if derivation is None:return value
    if derivation=='actual_completion_FlashHead_Lite_family':
        if value!='FlashHead Lite'or key not in {'engine','modelType'}:raise ValueError('The actual completion model family is not FlashHead Lite.')
        return {'engine':'flashhead','modelType':'Lite'}[key]
    if derivation=='actual_completion_bfloat16_dtype':
        if value!='bfloat16'or key!='precision':raise ValueError('The actual completion dtype is not bfloat16.')
        return 'bf16'
    if derivation=='actual_native_lite_command_value':
        if value!='lite'or key!='modelType':raise ValueError('The actual native command model_type is not lite.')
        return 'Lite'
    raise ValueError('Unknown actual native configuration derivation; no planned literal replaces original input.')

def _record_file(plan,reference):
    value=_record_value(plan,reference)
    return _bound(plan,value['path']if isinstance(value,dict)else value)

def _source_binding_payload(plan):
    excluded={'actualQualifiedSourceReviewIdentity','actualReviewedSourceBindingFile','actualReviewedSourceBindingVersion'}
    return {key:copy.deepcopy(value)for key,value in plan.items()if key not in excluded}

def request_qualified_component_source_review(runner,task,root,plan,gateway):
    """Obtain a real independent answer for one immutable complete source-role mapping."""
    from .agent_request import checked_json
    from .authoring_gateway import independent_review_route,independent_response_identity
    root=Path(root);directory=root/'s1/mooc/qualified-component-revision';directory.mkdir(parents=True,exist_ok=True)
    binding_file=directory/'actual-complete-source-role-binding.json';payload=_source_binding_payload(plan)
    if binding_file.exists():
        if _read(binding_file)!=payload:raise ValueError('Preserve the already submitted actual full source-role mapping.')
    else:write_json(binding_file,payload)
    plan['actualReviewedSourceBindingFile']=str(binding_file)
    plan['actualReviewedSourceBindingVersion']=_stamp(binding_file)
    expected={key:plan[key]for key in['actualOperationId','courseId','lessonId','baseTaskId','currentTaskId',
        'actualBeforeJointVersion','actualAfterJointVersion','actualReviewedSourceBindingVersion']}
    schema={'type':'object','additionalProperties':False,'required':['actualQualifiedComponentSourcesApproved',
        'actualQualifiedComponentBinding','issues','uncertainties','actualAfterFinalAcceptanceGranted'],
        'properties':{'actualQualifiedComponentSourcesApproved':{'type':'boolean'},'actualQualifiedComponentBinding':{'type':'object'},
        'issues':{'type':'array'},'uncertainties':{'type':'array'},'actualAfterFinalAcceptanceGranted':{'const':False}}}
    prompt=('ACTUAL_QUALIFIED_COMPONENT_SOURCE_ROLE_REVIEW_V1\n'
        'Review this exact immutable full per-page component plan for the actual server-created operation. '
        'Read all language/page/role/configuration/real source/native or composite audio mappings and actual files, '
        'including genuine original generation commands, complete page PCM/raw words/sentence records and required source versions. '
        'Confirm same owner/current request/direct checked before, exact complete requested after text, actual photo/model/configuration '
        'and physical audio/word/native source bindings. A complete normalization wave is not a whole-page native input snapshot. '
        'Composite pages retain and physically map every old/new actual native piece. File presence or generator scores are insufficient. '
        'Approval covers only source compatibility for actual normal production; new current content/speech/final checks remain separate. '
        'Do not transfer before QA, lip scores, final synchronization or Q21. Return the exact binding and actual findings.\n'
        +json.dumps({'actualImmutableFullRoleBinding':str(binding_file),'actualBindingFileVersion':_stamp(binding_file),
            'actualExpectedResponseBinding':expected},ensure_ascii=False))
    independent_review_route(gateway)
    def validate(value):
        if value.get('actualQualifiedComponentBinding')!=expected or value.get('actualAfterFinalAcceptanceGranted')is not False:
            raise ValueError('The actual source review target or scope differs.')
        if not isinstance(value.get('issues'),list)or not isinstance(value.get('uncertainties'),list):raise ValueError('Actual source findings are missing.')
        return value
    response=checked_json(gateway,prompt,validate,directory/'actual-independent-source-review',response_schema=schema,max_output_tokens=12000)
    identity=independent_response_identity(gateway,directory/'actual-independent-source-review',require_root=True)
    if response['actualQualifiedComponentSourcesApproved']is not True or response['issues']!=[]or response['uncertainties']!=[]:
        raise ValueError('Actual independent source compatibility has unresolved findings.')
    plan['actualQualifiedSourceReviewIdentity']=identity
    write_json(directory/'actual-revision-plan.json',plan)
    return plan

def prepare_explicit_qualified_component_plan(runner,task,root,joint,gateway):
    """Compile only an explicit source choice tied to this actual ordinary request."""
    choice_file=task.get('inputs',{}).get('qualifiedComponentRevisionChoices')
    if choice_file is None:return None
    root=Path(root).resolve();choices=_read(choice_file)
    state=_read(Path(runner.settings.data_root)/'state.json');course=state['moocCourses'][task['inputs']['moocCourseId']]
    operation_id=task['inputs']['actualMoocOperationId'];matches=[r for r in course.get('pendingOperationChecks',[])if r['id']==operation_id]
    if len(matches)!=1:raise ValueError('The explicit actual source choices have no unique current server operation.')
    operation=matches[0];before_file=Path(operation['beforeSnapshot']).resolve();before=_read(before_file)
    if(choices.get('actualCourseId')!=course['id']or choices.get('actualKind')!=operation['kind']or
       choices.get('actualRequestedChange')!=operation.get('requestedChange')or
       choices.get('actualBeforeTaskIds')!={lid:row['taskId']for lid,row in before['lessons'].items()}):
        raise ValueError('The explicit source choice file belongs to another real request or before version.')
    lesson=task['inputs']['moocContext']['lesson']['id'];source=copy.deepcopy(choices['actualLessonSources'][lesson])
    base_root=root.parent/task['baseTaskId'];base_paths=selected_speech_paths(base_root,choices['language'])
    selected=_read(base_paths['selection']);base_mixed=Path(selected['composition']['actualManifest']).resolve()
    from .selected_parameterized_math import _reviewed_owned_quality_context
    before_quality=_reviewed_owned_quality_context(base_root,choices['language'],selected,base_paths)
    base_ppt=(before_quality[0]['actualComposition']['ppt']if before_quality is not None else selected['ppt']['selectedPptx'])
    baseline=_read(base_root/'s1/mooc/joint-plan.json')
    if(len(source['pages'])!=len(joint['pages'])or [r['page']for r in source['pages']]!=[p['page_id']for p in joint['pages']]):
        raise ValueError('The explicit requested source choices do not cover the exact current page set/order.')
    bindings=[Path(p)for p in operation.get('actualReleaseBindings',[])if _read(p).get('newTaskId')==task['id']]
    if len(bindings)!=1:raise ValueError('The actual new task has no unique exact current server release binding.')
    visual=('title','purpose','visualKind','visualDescription','visualObjects','actions','claims','script_text')
    changed=[]
    if len(baseline['pages'])!=len(joint['pages']):raise ValueError('The direct before/current complete page counts differ.')
    for item,page,old in zip(source['pages'],joint['pages'],baseline['pages']):
        if old['page_id']!=page['page_id']:raise ValueError('The real before/current page order differs.')
        item['actualCurrentJointPage']=copy.deepcopy(page)
        same=all(old.get(key)==page.get(key)for key in visual)
        if item['actualReuseMode']=='base_exact'and not same:
            raise ValueError('A declared unchanged page has actual teaching/visible/spoken differences.')
        if item['actualReuseMode']!='base_exact':changed.append(page['page_id'])
    versions=copy.deepcopy(source['actualSourceAssetVersions'])
    mixed_value=_read(base_mixed)
    required=[choice_file,before_file,bindings[0],base_paths['selection'],base_mixed,base_ppt,
        mixed_value['actualFinalLayout']['sourceBboxes'],base_root/'s1/mooc/joint-plan.json',root/'s1/mooc/joint-plan.json']
    for row in mixed_value['pages']:
        required.extend(row[name]for name in['actualSourceSegment','actualSourceSlide','actualSourceAudio','actualSourceAvatar'])
    required.extend(runner._resolve_asset(task['assets'][name])for name in['referenceAudio','referenceImage'])
    for item in source['pages']:
        source_task=state['tasks'][item['actualSourceTaskId']]
        required.extend(runner._resolve_asset(source_task['assets'][name])for name in['referenceAudio','referenceImage'])
        if item.get('actualTaskOwnedQualityMaterialReceipt')is not None:
            from .mooc_actual_quality_materials import quality_component_source_paths
            material=quality_component_source_paths(runner,task,root,item,choices['language'])['actualMaterial']
            required.extend([item['actualTaskOwnedQualityMaterialReceipt'],*material['actualSourceFileVersions']])
    for page in before['lessons'][lesson]['languages'][choices['language']]['pages'].values():
        required.extend(version['path']for version in page['files'].values())
    for path in required:versions[str(Path(path).resolve())]=_stamp(path)
    plan={'protocol':PROTOCOL,'actualOperationId':operation_id,'courseId':course['id'],'lessonId':lesson,
        'baseTaskId':task['baseTaskId'],'currentTaskId':task['id'],'language':choices['language'],
        'actualOriginalBeforeSnapshot':str(before_file),'actualServerReleaseBinding':str(bindings[0]),
        'actualBeforeJointVersion':_stamp(base_root/'s1/mooc/joint-plan.json'),'actualAfterJointVersion':_stamp(root/'s1/mooc/joint-plan.json'),
        'actualBaseSelection':str(base_paths['selection']),'actualBaseMixed':str(base_mixed),
        'actualBasePptx':base_ppt,'actualSourceAssetVersions':versions,
        'actualExpectedAvatarConfiguration':source['actualExpectedAvatarConfiguration'],
        'actualChangedPages':changed,'pages':source['pages'],'actualChoiceFile':str(Path(choice_file).resolve()),
        'actualBeforeAcceptanceTransferred':False,'actualAfterContentSpeechFinalAndQ21Granted':False}
    for path,version in versions.items():
        if _stamp(path)!=version:raise ValueError('An explicit qualified source changed before actual source review.')
    return request_qualified_component_source_review(runner,task,root,plan,gateway)

def _existing_stage(root,relative,task,plan):
    path=_qpath(root,plan,relative)
    if not path.exists():return None
    record=_read(path)
    if record.get('actualCurrentTaskId')==task['id']and record.get('actualOperationId')==plan['actualOperationId']:
        for name,version in record['actualProductionFileVersions'].items():
            if _stamp(name)!=version:raise ValueError('A previous actual stage output changed; preserve the attempt.')
        return record
    before_root=Path(_read(Path(root)/'revision-origin.json')['retainedOriginalRoot']).resolve()
    original=before_root/relative
    def relocated(value):
        if isinstance(value,str):
            if value==task['baseTaskId']:return task['id']
            return value.replace(str(before_root),str(Path(root).resolve())).replace('/tasks/'+task['baseTaskId']+'/', '/tasks/'+task['id']+'/')
        if isinstance(value,list):return [relocated(v)for v in value]
        if isinstance(value,dict):return {relocated(k):relocated(v)for k,v in value.items()}
        return value
    if not original.is_file()or relocated(_read(original))!=record:
        raise ValueError('An existing stage record is not the unchanged actual cloned before source.')
    _copy(path,Path(root)/'qualified-component-retained-cloned-stage-records'/relative)
    path.unlink()
    return None

def _actual_component_operation_context(course,task,plan):
    operation_id=plan['actualOperationId']
    pending=[r for r in course.get('pendingOperationChecks',[])if r['id']==operation_id]
    if len(pending)>1:raise ValueError('The real component operation ID is duplicated.')
    if pending:
        rows=[r for r in course['lessons']if r['id']==plan['lessonId']]
        if len(rows)!=1 or rows[0].get('taskId')!=task['id']:
            raise ValueError('The pending component task is not the actual currently selected course lesson release.')
        return pending[0],'exact_current_pending_operation'
    completed=[r for r in course.get('operationValidations',[])if r['id']==operation_id]
    if len(completed)!=1:raise ValueError('The actual component sources lack their exact pending or completed operation.')
    summary=completed[0];review_file=Path(summary['report']).resolve();review=_read(review_file)
    directory=review_file.parent;request=_read(directory/'request.json');after_file=directory/'after/snapshot.json';after=_read(after_file)
    entry=after.get('lessons',{}).get(plan['lessonId'],{})
    from .mooc_execution_scope import operation_scope_name
    first=after.get('actualFirstLecture')is True or after.get('scope')==snapshot_scope_name(course,True)
    if(summary.get('status')!='passed_actual_operation_checks'or review.get('passed')is not True or review.get('issues')!=[]or
       review.get('scope')!=operation_scope_name(course,first)or review.get('courseId')!=course['id']or
       request.get('id')!=operation_id or after.get('courseId')!=course['id']or entry.get('taskId')!=task['id']or
       entry.get('root')!=str(Path(plan['actualAfterJointVersion']['path']).resolve().parents[2])):
        raise ValueError('Completed component access is not the exact genuinely checked after task.')
    for required in[after_file,Path(plan['actualOriginalBeforeSnapshot']).resolve(),directory/'request.json']:
        if review.get('fileVersions',{}).get(str(required))!=_stamp(required):
            raise ValueError('The completed component after/before/request binding is not covered by its actual check record.')
    for name,version in review['fileVersions'].items():
        if _stamp(name)!=version:raise ValueError('A completed actual operation source version changed.')
    before_file=Path(plan['actualOriginalBeforeSnapshot']).resolve()
    if before_file!=Path(request['beforeSnapshot']).resolve():raise ValueError('Completed component operation before source differs.')
    record={**request,'directory':str(directory),'beforeSnapshot':str(before_file),
        'actualReleaseBindings':[str(p)for p in(directory/'release-bindings').glob('*.json')]}
    return record,'exact_completed_operation_after_task'

def qualified_component_revision_plan(runner,task,root,*,include_pronunciation=True):
    root=Path(root).resolve();options=task.get('inputs',{}).get('qualifiedComponentRevision')
    if options is None:return None
    if root!=(Path(runner.settings.artifact_root)/'tasks'/task['id']).resolve():
        raise ValueError('The actual qualified task root differs from configured owned storage.')
    path=Path(options['plan']).resolve()
    if path!=root/'s1/mooc/qualified-component-revision/actual-revision-plan.json':
        raise ValueError('The explicit component plan does not belong to the current task.')
    plan=_read(path)
    if(plan.get('protocol')!=PROTOCOL or plan.get('currentTaskId')!=task['id']or
       plan.get('baseTaskId')!=task.get('baseTaskId')or plan.get('actualOperationId')!=task['inputs'].get('actualMoocOperationId')):
        raise ValueError('Actual component plan/task/server operation binding differs.')
    from .authoring_gateway import _verified_review_source
    identity=plan['actualQualifiedSourceReviewIdentity']
    verified=_verified_review_source(identity['route'],identity,require_root=True)
    source_answer=_read(verified['sourceVersions']['answer']['path'])['review']
    binding_file=_owned(root,plan['actualReviewedSourceBindingFile'])
    if _stamp(binding_file)!=plan['actualReviewedSourceBindingVersion']or _read(binding_file)!=_source_binding_payload(plan):
        raise ValueError('The current complete language/page/role/configuration mapping differs from the genuinely reviewed immutable source file.')
    expected_binding={key:plan[key]for key in['actualOperationId','courseId','lessonId','baseTaskId','currentTaskId',
        'actualBeforeJointVersion','actualAfterJointVersion','actualReviewedSourceBindingVersion']}
    if(source_answer.get('actualQualifiedComponentSourcesApproved')is not True or
       source_answer.get('actualQualifiedComponentBinding')!=expected_binding or
       source_answer.get('issues')!=[]or source_answer.get('uncertainties')!=[]or
       source_answer.get('actualAfterFinalAcceptanceGranted')is not False):
        raise ValueError('Actual independent source approval does not match this exact component plan.')
    state=_read(Path(runner.settings.data_root)/'state.json');current=state['tasks'][task['id']]
    course=state['moocCourses'][plan['courseId']];owner=course['createdBy']
    if current['createdBy']!=owner or current['inputs'].get('actualMoocOperationId')!=plan['actualOperationId']:
        raise ValueError('Actual component task owner or current server operation differs.')
    if task['inputs'].get('moocCourseId')!=plan['courseId']or task['inputs']['moocContext']['lesson']['id']!=plan['lessonId']:
        raise ValueError('The component plan is not the actual course lesson/task.')
    required_config={'engine','modelType','weights','precision','generationFps','frameSize','faceCrop'}
    if not required_config<=set(plan['actualExpectedAvatarConfiguration']):raise ValueError('The explicit actual avatar configuration is incomplete.')
    config=plan['actualExpectedAvatarConfiguration']
    if(config['engine']!='flashhead'or config['modelType']!='Lite'or config['precision']!='bf16'or
       config['generationFps']!=25 or config['frameSize']!=[512,512]or config['faceCrop']is not False or
       not Path(config['weights']).resolve().exists()):
        raise ValueError('The actual source configuration differs from the specifically authorized original Lite setup.')
    operation,operation_mode=_actual_component_operation_context(course,task,plan)
    before_file=Path(operation['beforeSnapshot']).resolve();before=_read(before_file)
    course_folder=(Path(runner.settings.artifact_root)/'mooc'/course['id']).resolve()
    operation_directory=Path(operation['directory']).resolve()
    if(not operation_directory.is_relative_to(course_folder/'actual-operations')or
       not before_file.is_relative_to(operation_directory/'before')or before.get('courseId')!=course['id']):
        raise ValueError('The exact component before/request directory belongs to another course.')
    first=before.get('actualFirstLecture')is True or before.get('scope')==snapshot_scope_name(course,True)
    expected={course['lessons'][0]['id']}if first else set(course_lesson_ids(course))
    if before.get('scope')!=snapshot_scope_name(course,first)or set(before.get('lessons',{}))!=expected:
        raise ValueError('Qualified formal component reuse requires the complete actually checked before scope.')
    request=_read(Path(operation['directory'])/'request.json')
    if request.get('id')!=operation['id']or request.get('requestedChange')!=operation.get('requestedChange')or not request.get('requestedChange'):
        raise ValueError('The explicit component sources belong to another actual request.')
    binding_file=Path(plan['actualServerReleaseBinding']).resolve();binding=_read(binding_file)
    if(str(binding_file)not in operation.get('actualReleaseBindings',[])or
       binding.get('operationId')!=operation['id']or binding.get('newTaskId')!=task['id']or
       binding.get('baseTaskId')!=task['baseTaskId']or binding.get('courseId')!=plan['courseId']or
       binding.get('mode')!='actual_checked_baseline_revision'or
       Path(binding.get('actualOriginalBefore','')).resolve()!=before_file):
        raise ValueError('The component plan lacks the exact actual server release binding.')
    origin=_read(root/'revision-origin.json');base_root=Path(origin['retainedOriginalRoot']).resolve()
    if origin.get('currentTaskId')!=task['id']or origin.get('baseTaskId')!=task['baseTaskId']or before['lessons'][plan['lessonId']]['taskId']!=task['baseTaskId']:
        raise ValueError('The actual current component revision is not the direct before task.')
    for entry in before['lessons'].values():
        require_lecture_acceptance(entry['root'],phase='final')
        if _stamp(entry['actualBaselineFinalReport']['path'])!=entry['actualBaselineFinalReport']or _stamp(entry['jointFile']['path'])!=entry['jointFile']:
            raise ValueError('The genuinely checked before files changed.')
    joint=root/'s1/mooc/joint-plan.json'
    if _stamp(joint)!=plan['actualAfterJointVersion']or _stamp(base_root/'s1/mooc/joint-plan.json')!=plan['actualBeforeJointVersion']:
        raise ValueError('The current or direct before canonical joint differs from the explicit plan.')
    pages=_read(joint)['pages']
    if [r['page']for r in plan['pages']]!=[p['page_id']for p in pages]:raise ValueError('The explicit component plan does not cover all actual pages in order.')
    for item,page in zip(plan['pages'],pages):
        if item['actualCurrentJointPage']!=page:raise ValueError('A qualified component page differs from the full actual current canonical page.')
        source_id=item['actualSourceTaskId'];source_task=state['tasks'][source_id]
        if(source_task['createdBy']!=owner or source_task.get('inputs',{}).get('moocLessonId')!=plan['lessonId']):
            raise ValueError('A qualified component source belongs to another owner or lesson.')
        source_root=(Path(runner.settings.artifact_root)/'tasks'/source_id).resolve()
        source_page=next(p for p in _read(_bound(plan,source_root/'s1/mooc/joint-plan.json'))['pages']if p['page_id']==item['page'])
        if [(s['id'],s['text'])for s in source_page['sentences']]!=[(s['id'],s['text'])for s in page['sentences']]:
            raise ValueError('The declared qualified audio has different complete sentence text/order.')
        for name in['actualSourceWave','actualSourceRawWordRecord','actualSourcePageTiming','actualSourceNormalizedAvatar']:
            actual=_owned(source_root,item[name])
            if str(actual)not in plan['actualSourceAssetVersions']:raise ValueError('A mandatory real source file has no bound version.')
        if source_id==task['id']and item.get('actualTaskOwnedQualityMaterialReceipt')is None:
            raise ValueError('Same-task source material requires its explicit actual independent-QC material receipt.')
        source_speech=_actual_component_speech_paths(runner,task,root,item,plan['language'])
        _bound(plan,source_speech['selection']);_bound(plan,source_speech['timeline'])
        if Path(item['actualSourceWave']).resolve()!=source_speech['directory']/'segments'/f'page_{item["page"]:03d}.wav':
            raise ValueError('The declared qualified wave is not the actual selected source page.')
        source_wave=Path(item['actualSourceWave']).resolve()
        if(Path(item['actualSourceRawWordRecord']).resolve()!=source_wave.with_suffix('.words.json')or
           Path(item['actualSourcePageTiming']).resolve()!=source_wave.with_suffix('.timing.json')):
            raise ValueError('The qualified raw words/timing are not the actual selected WAV sidecars.')
        raw=_read(item['actualSourceRawWordRecord']);timing=_read(item['actualSourcePageTiming'])
        word_binding=item['actualPageWordProjectionBinding']
        if word_binding['mode']=='direct_native_or_composite_page_projection':
            if not raw.get('audio')or not _same(_bound(plan,raw['audio']),source_wave):
                raise ValueError('The paired current-page word projection audio differs; do not relabel a composite projection as a new whole-page recognition.')
            version=raw.get('audioVersion',{});actual=_stamp(source_wave)
            if any(version.get(k)!=actual[k]for k in['bytes','modifiedNs']):raise ValueError('The actual current projection/audio version differs.')
        elif word_binding['mode']=='retained_original_fixed_full_page_ASR':
            if raw.get('method')!='independent actual full-page turbo ASR under the fixed per-page policy':
                raise ValueError('The original fixed full-page ASR schema differs from its explicit typed binding.')
            original_words=_bound(plan,word_binding['actualOriginalWordRecord']);original_wave=_bound(plan,word_binding['actualOriginalRecognitionWave'])
            if(not _same(original_words,item['actualSourceRawWordRecord'])or
               original_words.stat().st_mtime_ns!=Path(item['actualSourceRawWordRecord']).stat().st_mtime_ns or
               not _same(original_wave,source_wave)or original_wave.stat().st_mtime_ns!=source_wave.stat().st_mtime_ns):
                raise ValueError('The actual retained original ASR/WAV is not identical in bytes and modification time.')
            policy=_bound(plan,word_binding['actualOriginalAsrPolicy'])
            if Path(raw['fixedAsrPolicy']).resolve()!=policy or raw.get('rawAudioUnmodified')is not True:
                raise ValueError('The actual original fixed-ASR policy or unmodified audio binding differs.')
            for record in word_binding['actualOriginalIndependentVoiceScopeRecords']:_bound(plan,record)
            if not word_binding['actualOriginalIndependentVoiceScopeRecords']:raise ValueError('The real original ASR scope review is absent.')
        else:raise ValueError('The current page-word projection/actual original recognition binding type is unknown.')
        if timing.get('totalSamples')!=len(_pcm(source_wave))//2:
            raise ValueError('The paired real page timing has another PCM sample count.')
        for sentence in page['sentences']:
            clip=_bound(plan,source_speech['directory']/'sentence-audio'/(sentence['id']+'.wav'))
            _bound(plan,clip.with_suffix('.timing.json'))
        if runner._resolve_asset(task['assets']['referenceAudio']).read_bytes()!=runner._resolve_asset(source_task['assets']['referenceAudio']).read_bytes():
            raise ValueError('The qualified source speaker reference differs.')
        if runner._resolve_asset(task['assets']['referenceImage']).read_bytes()!=runner._resolve_asset(source_task['assets']['referenceImage']).read_bytes():
            raise ValueError('The qualified source teacher photograph differs.')
        if not _same(_record_file(plan,item['actualAvatarReferenceImage']),runner._resolve_asset(task['assets']['referenceImage'])):
            raise ValueError('The actual original native input used another teacher photograph.')
        # Actual engine/precision/weights/photo/audio configuration is separately
        # bound in original generation records and reviewed in source_answer.
        for name in item['actualAvatarGenerationSourceRecords']:
            if str(Path(name).resolve())not in plan['actualSourceAssetVersions']:
                raise ValueError('An actual model-generation input/configuration record has no bound version.')
        audio_binding=item['actualAvatarAudioBinding']
        if audio_binding['mode']not in {'whole_page_native','whole_page_native_recorded_input','qualified_composite_native_page'}:
            raise ValueError('The actual avatar audio binding type is unknown.')
        normalized=_record_file(plan,audio_binding['normalizationOutput'])
        normalization_audio=_record_file(plan,audio_binding['normalizationAudio'])
        if not _same(normalized,item['actualSourceNormalizedAvatar'])or not _same(normalization_audio,source_wave):
            raise ValueError('The actual normalized avatar/WAV record points to different media.')
        if audio_binding['mode']=='whole_page_native':
            if not _same(_record_file(plan,audio_binding['nativeAudioSnapshot']),source_wave):
                raise ValueError('The native output was driven by different page audio.')
        elif audio_binding['mode']=='whole_page_native_recorded_input':
            if not _same(_record_file(plan,audio_binding['actualExecutedNativeAudio']),source_wave):
                raise ValueError('The real native launch/progress input references another page wave.')
            generated=_record_file(plan,audio_binding['actualCompletedNativeOutput'])
            normalized_raw=_record_file(plan,audio_binding['actualNormalizationRawInput'])
            if not _same(generated,normalized_raw):raise ValueError('Actual completed native output differs from the normalized raw input.')
            _bound(plan,audio_binding['actualExecutedNativeLauncher'])
            _bound(plan,audio_binding['actualOriginalNativeInputs'])
        else:
            # Composite pages keep the actual old/new native segment provenance.
            _bound(plan,audio_binding['actualExecutedSegmentMap'])
            if not audio_binding.get('actualNativeSourceRecords'):raise ValueError('Actual composite native source records are missing.')
            for source in audio_binding['actualNativeSourceRecords']:_bound(plan,source)
            target_pcm=_pcm(source_wave);cursor=0
            for segment in audio_binding['actualPcmSegments']:
                a,b=segment['actualTargetStartSample'],segment['actualTargetEndSample']
                x,y=segment['actualSourceStartSample'],segment['actualSourceEndSample']
                if any(isinstance(v,bool)or not isinstance(v,int)for v in[a,b,x,y])or a!=cursor or b<=a or y-x!=b-a:
                    raise ValueError('The actual composite native PCM map has a gap, overlap or another sample count.')
                source_pcm=_pcm(_bound(plan,segment['actualOriginalInputAudio']))
                if source_pcm[x*2:y*2]!=target_pcm[a*2:b*2]:
                    raise ValueError('A composite native segment was driven by different actual audio.')
                _bound(plan,segment['actualOriginalNativeVideo'])
                for name in segment['actualGenerationSourceRecords']:_bound(plan,name)
                if not segment['actualOriginalNativeFrameRange']or not segment['actualOutputFrameRange']:
                    raise ValueError('The actual composite native frame mapping is missing.')
                cursor=b
            if cursor*2!=len(target_pcm):raise ValueError('The real composite native source map does not cover the complete current page PCM.')
        config=item['actualAvatarConfigurationFields']
        if set(config)!=set(plan['actualExpectedAvatarConfiguration']):raise ValueError('The actual avatar configuration fields are incomplete.')
        for key,field in config.items():
            if _actual_avatar_config_value(plan,key,field)!=plan['actualExpectedAvatarConfiguration'][key]:
                raise ValueError('Actual native model/photo/configuration differs: '+key)
    for name,version in plan['actualSourceAssetVersions'].items():
        if _stamp(name)!=version:raise ValueError('A declared real qualified component version changed: '+name)
    if include_pronunciation:
        from .mooc_p6_pronunciation_revision import approved_plan
        return approved_plan(runner,task,root,plan)
    return plan

def produce_qualified_component_speech(runner,task,root,code,progress=None):
    plan=qualified_component_revision_plan(runner,task,root)
    if plan is None:return None
    if code!=plan['language']:raise ValueError('The component speech language differs.')
    root=Path(root);relative=Path('s3/qualified-component-revision/actual-produced-speech.json')
    previous=_existing_stage(root,relative,task,plan)
    if previous is not None:return previous
    directory=root/'runtime'/code/('s3_output-qualified-component-revision-'+plan['actualOperationId']+('-'+plan['actualDerivedPronunciationVersion']if plan.get('actualDerivedPronunciationVersion')else''))
    if directory.exists():raise FileExistsError('Preserve existing qualified speech output and its actual attempt.')
    directory.mkdir(parents=True);(directory/'segments').mkdir();(directory/'sentence-audio').mkdir()
    pages=[];captions=[];global_words=[];copies=[];full_pcm=[];samples=0
    for item in plan['pages']:
        pid=item['page'];page=item['actualCurrentJointPage']
        source_root=(Path(runner.settings.artifact_root)/'tasks'/item['actualSourceTaskId']).resolve()
        source_paths=_actual_component_speech_paths(runner,task,root,item,code);old_timeline=_read(source_paths['timeline'])
        old_page=next(p for p in old_timeline['pages']if p['page_id']==pid);wave_path=directory/'segments'/f'page_{pid:03d}.wav'
        copies.append(_copy(item['actualSourceWave'],wave_path))
        pronunciation=item.get('actualPronunciationSourceMaterial')
        word_destination=(directory/'original-page-ASR'/f'page_{pid:03d}.words.json'if pronunciation else wave_path.with_suffix('.words.json'))
        copies.append(_copy(item['actualSourceRawWordRecord'],word_destination))
        copies.append(_copy(item['actualSourcePageTiming'],wave_path.with_suffix('.timing.json')))
        notation_source=None
        if pronunciation:
            from .mooc_p6_pronunciation_revision import project_assembled_page
            notation_source=project_assembled_page(item,wave_path)
        pcm=_pcm(wave_path);count=len(pcm)//2;duration=count/24000;offset=samples/24000
        if abs(duration-float(old_page['duration']))>1/24000:raise ValueError('Actual source page PCM and recorded source duration differ.')
        raw=_read(item['actualSourceRawWordRecord']);words=raw['words']
        for index,word in enumerate(words):
            if not 0<=word['start']<word['end']<=duration+.05:raise ValueError('The qualified raw word time is invalid.')
            current_word=copy.deepcopy(word)
            original_asr=(item['actualPageWordProjectionBinding']['actualOriginalWordRecord']
                if item['actualPageWordProjectionBinding']['mode']=='retained_original_fixed_full_page_ASR'else item['actualSourceRawWordRecord'])
            current_word.setdefault('actualSourceAsr',original_asr)
            current_word.setdefault('actualSourceWordIndex',index)
            current_word.update(start=offset+word['start'],end=offset+word['end'],page_id=pid,
                actualQualifiedPageProjectionRecord=item['actualSourceRawWordRecord'],actualPageProjectionWordIndex=index,
                actualCurrentPageGlobalPcmOffsetSeconds=offset,actualNoNewRecognition=True)
            global_words.append(current_word)
        sentence_ids=[s['id']for s in page['sentences']];source_caps=[r for r in old_timeline['subtitles']if r['id']in sentence_ids]
        if [(r['id'],r['text'])for r in source_caps]!=[(s['id'],s['text'])for s in page['sentences']]:
            raise ValueError('The actual source captions do not match the current complete page text.')
        for caption in source_caps:
            row=copy.deepcopy(caption);row.update(start=offset+caption['start']-old_page['start_time'],end=offset+caption['end']-old_page['start_time'],
                actualRetainedSourceCaption=copy.deepcopy(caption),actualRetainedSourceTimeline=str(source_paths['timeline']),
                actualCurrentPageRawWordRecord=str(wave_path.with_suffix('.words.json')))
            captions.append(row)
        for sentence in page['sentences']:
            source=source_paths['directory']/'sentence-audio'/(sentence['id']+'.wav')
            copies.append(_copy(source,directory/'sentence-audio'/source.name))
            copies.append(_copy(source.with_suffix('.timing.json'),(directory/'sentence-audio'/source.name).with_suffix('.timing.json')))
        pages.append({**copy.deepcopy(old_page),'page':pid,'page_id':pid,'script_text':page['script_text'],'wav_path':str(wave_path),
            'words_path':str(wave_path.with_suffix('.words.json')),'start_time':offset,'end_time':offset+duration,'duration':duration,
            'actualSourceTaskId':item['actualSourceTaskId'],'actualSourcePageRecord':old_page,
            'actualPcmStartSample':samples,'actualPcmEndSample':samples+count,
            **({'actualExplicitSentenceNotationSource':notation_source}if notation_source else{})})
        full_pcm.append(pcm);samples+=count
    full=directory/'full_audio.wav'
    with wave.open(str(full),'wb')as audio:
        audio.setnchannels(1);audio.setsampwidth(2);audio.setframerate(24000);audio.writeframes(b''.join(full_pcm))
    if any(a['end']>b['start']+.000001 for a,b in zip(captions,captions[1:])):raise ValueError('Actual retained caption intervals overlap.')
    actual_material_calls=_actual_quality_material_calls(runner,task,root,plan)
    timeline={'pages':pages,'subtitles':captions,'duration':samples/24000,'actualOperationId':plan['actualOperationId'],
        'actualPcmSampleCount':samples,'actualNoNewTtsOrAsr':not(actual_material_calls['TTS']or actual_material_calls['pageASR']or actual_material_calls['independentSentenceASR']),
        'actualNoNewTtsOrAsrDuringThisAssembly':True,'actualEarlierSameWorkerMaterializationCalls':_same_worker_materialization_calls(actual_material_calls),
        'actualSameOperationIndependentMeasurements':_same_operation_independent_measurements(actual_material_calls)}
    write_json(directory/'timeline.json',timeline);write_json(directory/'words.json',{
        'method':'exact_current_PCM_reassembly_with_retained_actual_ASR_cohorts_and_word_provenance',
        'words':global_words,'actualNoNewRecognition':True})
    def timestamp(seconds):
        ms=round(seconds*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
        return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'
    (directory/'subtitles.srt').write_text(''.join(f'{i}\n{timestamp(r["start"])} --> {timestamp(r["end"])}\n{r["text"]}\n\n'for i,r in enumerate(captions,1)))
    from .selected_native_components import global_pcm_frame_clock
    clock=global_pcm_frame_clock(timeline,full);clock_file=directory/'actual-global-pcm-frame-clock.json';write_json(clock_file,clock)
    for page,frame in zip(pages,clock['pages']):
        if page['page_id']!=frame['page']:raise ValueError('Actual PCM clock/page IDs differ.')
        page.update(actualWave=page['wav_path'],actualRawWordRecord=page['words_path'],
            actualGlobalStartFrame=frame['globalStartFrame'],actualGlobalEndFrameExclusive=frame['globalEndFrameExclusive'],
            actualFrames=frame['frameCount'])
    write_json(directory/'timeline.json',timeline)
    produced_versions={str(p):_stamp(p)for p in directory.rglob('*')if p.is_file()}
    record={'actualOperationId':plan['actualOperationId'],'actualCurrentTaskId':task['id'],'actualBaseTaskId':task['baseTaskId'],
        'actualCode':code,'actualOutputDirectory':str(directory),'actualFullWave':str(full),'actualTimeline':str(directory/'timeline.json'),
        'actualWords':str(directory/'words.json'),'actualSubtitles':str(directory/'subtitles.srt'),'actualGlobalPcmFrameClock':str(clock_file),
        'actualPerPageSources':pages,'actualCopies':copies,'actualNoNewAsrOrTtsClaimUnlessCalled':True,
        'actualNewTtsCalls':actual_material_calls['TTS'],
        'actualNewAsrCalls':actual_material_calls['pageASR']+actual_material_calls['independentSentenceASR'],
        'actualNewPageAsrCalls':actual_material_calls['pageASR'],
        'actualIndependentSentenceAsrCalls':actual_material_calls['independentSentenceASR'],
        'actualNewCallsDuringThisAssembly':0,'actualEarlierSameWorkerMaterializationCalls':_same_worker_materialization_calls(actual_material_calls),
        'actualSameOperationIndependentMeasurements':_same_operation_independent_measurements(actual_material_calls),
        'actualSourceFileVersions':{**{name:_stamp(name)for name in plan['actualSourceAssetVersions']},**produced_versions},
        'actualProductionFileVersions':produced_versions,
        'actualQ10Acceptance':'pending_actual_same_version_independent_speech_review','Q21':'not_executed'}
    if plan.get('actualDerivedPronunciationVersion')is not None:
        material=next(r['actualPronunciationSourceMaterial']for r in plan['pages']if r['page']==6)
        calls=material['actualModelCalls'];record['actualEarlierSameOperationPronunciationMaterialization']=material
        for key,extra in [('actualNewTtsCalls',calls['TTS']),('actualNewPageAsrCalls',calls['pageASR']),('actualIndependentSentenceAsrCalls',calls['independentSentenceASR']),('actualNewAsrCalls',calls['pageASR']+calls['independentSentenceASR'])]:record[key]+=extra
    destination=_qpath(root,plan,'s3/qualified-component-revision/actual-produced-speech.json');write_json(destination,record)
    return record

def existing_qualified_component_speech_ready(runner,task,root,code):
    plan=qualified_component_revision_plan(runner,task,root)
    if plan is None:return False
    root=Path(root);record_file=_qpath(root,plan,'s3/qualified-component-revision/actual-produced-speech.json')
    if not record_file.is_file():return False
    record=_read(record_file)
    if record.get('actualCurrentTaskId')!=task['id']or record.get('actualOperationId')!=plan['actualOperationId']:return False
    if not task.get('outputs',{}).get('s3',{}).get('languages'):return False
    from .mooc_acceptance import read_report,require_checks
    narrative=_read(root/'s1/mooc/narrative.json')
    report=read_report(root/'mooc-checks/acceptance.json',task['id'],narrative['revision'])
    require_checks(report,['Q10'],'当前明确组件声音恢复',revision=narrative['revision'])
    paths=selected_speech_paths(root,code)
    if paths['directory']!=Path(record['actualOutputDirectory']).resolve():raise ValueError('The current qualified speech selection belongs to another output.')
    for name,version in record['actualProductionFileVersions'].items():
        if _stamp(name)!=version:raise ValueError('An actual completed qualified speech output changed.')
    joint=_read(root/'s1/mooc/joint-plan.json');timeline=_read(paths['timeline'])
    if [p['script_text']for p in timeline['pages']]!=[p['script_text']for p in joint['pages']]:raise ValueError('The completed actual speech differs from current canonical content.')
    return True

def produce_qualified_component_avatars(runner,task,root,code,progress=None):
    plan=qualified_component_revision_plan(runner,task,root)
    if plan is None:return None
    root=Path(root);relative=Path('s4/qualified-component-revision/actual-produced-avatar-sources.json')
    previous=_existing_stage(root,relative,task,plan)
    if previous is not None:return previous
    speech=_read(_qpath(root,plan,'s3/qualified-component-revision/actual-produced-speech.json'))
    if speech['actualOperationId']!=plan['actualOperationId']or speech['actualCurrentTaskId']!=task['id']:
        raise ValueError('Qualified actual speech belongs to another operation/task.')
    result=[]
    if(len(plan['pages'])!=len(speech['actualPerPageSources'])or
       [r['page']for r in plan['pages']]!=[r['page']for r in speech['actualPerPageSources']]):
        raise ValueError('The actual speech/avatar page sets or order differ.')
    for name,version in speech['actualProductionFileVersions'].items():
        if _stamp(name)!=version:raise ValueError('An actual current produced speech file changed.')
    for item,current in zip(plan['pages'],speech['actualPerPageSources']):
        if item.get('actualGenerateWholePageAvatar')is True:
            from .mooc_p6_avatar_producer import generate_avatar
            actual=generate_avatar(runner,task,root,code,plan,item)
            actual.update(page=item['page'],actualWave=current['wav_path'],actualCopy=None,actualOriginalNativeSegmentMap=None)
            if not _same(actual['actualNormalizedPageAudio'],current['wav_path']):raise ValueError('The new native P6 drive differs from current S3 PCM.')
            result.append(actual);continue
        if item['page']!=current['page_id']or not _same(item['actualSourceWave'],current['wav_path']):
            raise ValueError('The qualified avatar page audio differs from the exact current PCM.')
        audio_binding=item['actualAvatarAudioBinding']
        snapshot=_record_file(plan,audio_binding['normalizationAudio'])
        if not _same(snapshot,current['wav_path']):raise ValueError('The actual source normalized avatar used different complete page audio.')
        for p in item['actualAvatarGenerationSourceRecords']:
            if str(Path(p).resolve())not in plan['actualSourceAssetVersions']:raise ValueError('Actual native generation provenance is not bound.')
        source=Path(item['actualSourceNormalizedAvatar']);output=root/'runtime'/code/'s4_output/avatars'/f'page_{item["page"]:03d}.mp4'
        if output.exists()and(not _same(source,output)or source.stat().st_mtime_ns!=output.stat().st_mtime_ns):
            before=_read(plan['actualOriginalBeforeSnapshot'])
            old=before['lessons'][plan['lessonId']]['languages'][code]['pages'][str(item['page'])]['files']['avatar']
            if _stamp(old['path'])!=old or not _same(output,old['path'])or output.stat().st_mtime_ns!=old['modifiedNs']:
                raise ValueError('Existing avatar is not the preserved direct before media; do not overwrite an unknown attempt.')
            _copy(output,_qpath(root,plan,'s4/qualified-component-revision/retained-cloned-before-avatars')/output.name);output.unlink()
        copy_record=_copy(source,output)
        material_current=False
        if item.get('actualTaskOwnedQualityMaterialReceipt')is not None:
            from .mooc_actual_quality_materials import quality_component_source_paths
            material=quality_component_source_paths(runner,task,root,item,code)['actualMaterial']
            material_current=material['actualCurrentTaskId']==task['id']and material['actualOperationId']==plan['actualOperationId']
        result.append({'page':item['page'],'actualWave':current['wav_path'],'actualNormalizedAvatar':str(output),
            'actualOriginalNativeAvatar':item.get('actualOriginalNativeAvatar'),'actualNormalizedPageAudio':str(snapshot),
            'actualWholePageNativeAudioSnapshot':(str(_record_file(plan,audio_binding['nativeAudioSnapshot']))if audio_binding['mode']=='whole_page_native'else None),
            'actualNativeGenerationSourceRecords':item['actualAvatarGenerationSourceRecords'],
            'actualNativeAudioDriveScope':audio_binding['mode'],'actualOriginalNativeSegmentMap':audio_binding.get('actualExecutedSegmentMap'),
            'actualInputAudioBytesEqual':True,'actualCopy':copy_record,'actualNewModelCallsDuringThisCopy':0,
            'actualNewModelCalls':(1 if material_current else 0),
            'actualEarlierSameWorkerMaterialReceipt':item.get('actualTaskOwnedQualityMaterialReceipt')})
    material_calls=_actual_quality_material_calls(runner,task,root,plan)
    record={'actualOperationId':plan['actualOperationId'],'actualCurrentTaskId':task['id'],'actualCode':code,
        'actualPerPageSources':result,'actualSourceFileVersions':{**speech['actualSourceFileVersions'],
            **{name:version for row in result for name,version in row.get('actualSourceFileVersions',{}).items()},
            **{r['actualNormalizedAvatar']:_stamp(r['actualNormalizedAvatar'])for r in result}},
        'actualProductionFileVersions':{r['actualNormalizedAvatar']:_stamp(r['actualNormalizedAvatar'])for r in result},
        'actualNewModelCalls':material_calls['FlashHeadLiteNative']+sum(r['actualNewModelCalls']for r in result if r.get('actualAgentResult')is not None),'actualNewModelCallsDuringThisCopy':0,
        'actualEarlierSameWorkerMaterializationCalls':_same_worker_materialization_calls(material_calls),
        'actualSameOperationIndependentMeasurements':_same_operation_independent_measurements(material_calls),
        'actualNoClaimExistingFramesWereRegenerated':True,'actualFinalAcceptance':'pending','Q21':'not_executed'}
    write_json(_qpath(root,plan,'s4/qualified-component-revision/actual-produced-avatar-sources.json'),record)
    return record

def generate_qualified_component_avatars(runner,task,root,codes,progress):
    if task.get('inputs',{}).get('qualifiedComponentRevisionChoices')is None:return None
    plan=qualified_component_revision_plan(runner,task,root)
    if codes!=[plan['language']]:raise ValueError('The explicit qualified components do not provide all requested languages.')
    outputs={}
    for code in codes:
        record=produce_qualified_component_avatars(runner,task,root,code,progress)
        mixed=_read(plan['actualBaseMixed']);bbox_source=_bound(plan,mixed['actualFinalLayout']['sourceBboxes'])
        bbox=Path(root)/'runtime'/code/'s4_output/bbox.json'
        if bbox.exists()and not _same(bbox,bbox_source):raise ValueError('The existing clone bbox differs from the explicit actual current base policy.')
        _copy(bbox_source,bbox)
        outputs[code]={'bbox':runner._url(bbox),'avatarDirectory':runner._url(Path(record['actualPerPageSources'][0]['actualNormalizedAvatar']).parent),
            'pageCount':len(record['actualPerPageSources']),'successPages':len(record['actualPerPageSources']),
            'referenceImage':task['assets']['referenceImage'],'avatarEngine':'flashhead',
            'generationPages':[{'page_id':r['page'],'video_path':r['actualNormalizedAvatar'],'previewUrl':runner._url(r['actualNormalizedAvatar']),
                'inferenceReused':r.get('actualNewModelCalls',0)==0,'normalizationReused':True,
                'actualNewModelCalls':r.get('actualNewModelCalls',0),'actualNewModelCallsDuringThisCopy':0,
                'actualEarlierSameWorkerMaterialReceipt':r.get('actualEarlierSameWorkerMaterialReceipt'),
                'actualOriginalDriveScope':r['actualNativeAudioDriveScope']}for r in record['actualPerPageSources']],
            'actualQualifiedAvatarSourceRecord':runner._url(_qpath(root,plan,'s4/qualified-component-revision/actual-produced-avatar-sources.json'))}
    result={'languageCount':len(outputs),'languages':outputs}
    progress(4,'completed',100,result);return result

def review_and_select_qualified_component_speech(runner,task,root,code,progress=None):
    """Use a genuine same-version Q10 answer; do not transfer the before status."""
    from .agent_request import checked_json
    from .authoring_gateway import independent_review_route,independent_response_identity,_verified_review_source
    from .mooc_acceptance import read_report,check_record,require_speech_duration
    from .narration import export_lecture_text
    from .narrated_document import prepare_narrated_document
    root=Path(root);plan=qualified_component_revision_plan(runner,task,root)
    if plan is None:return None
    speech=produce_qualified_component_speech(runner,task,root,code,progress)
    joint=_read(root/'s1/mooc/joint-plan.json');narrative=_read(root/'s1/mooc/narrative.json')
    expected_ids=[s['id']for p in joint['pages']for s in p['sentences']]
    record_file=_qpath(root,plan,'s3/qualified-component-revision/actual-produced-speech.json')
    versions={**speech['actualSourceFileVersions'],str(record_file):_stamp(record_file),
        str(root/'s1/mooc/joint-plan.json'):_stamp(root/'s1/mooc/joint-plan.json')}
    semantic_references={}
    exact_retained=next((sentence for page in joint['pages']for sentence in page['sentences']
        if sentence['id']=='L01-P10-S09'and sentence['text']=='这些关系构成了本讲的完整框架。'),None)
    if exact_retained is not None:
        base_root=Path(root).parent/task['baseTaskId']
        base_acceptance=_read(base_root/'mooc-checks/acceptance.json');before_q14=base_acceptance['checks']['Q14']
        semantic_candidates=[Path(name).resolve()for name in before_q14['inspectedArtifacts']
            if Path(name).name=='root-actual-two-caption-boundary-and-asr-semantic-review.json']
        if len(semantic_candidates)!=1:raise ValueError('This exact retained utterance lacks its unique original Root Q14 semantic reference.')
        semantic=semantic_candidates[0];prior_version=before_q14['artifactVersions'][str(semantic)]
        if any(_stamp(semantic)[key]!=prior_version[key]for key in ['bytes','modifiedNs']):
            raise ValueError('The original Root semantic reference changed since its actual prior Q14 source binding.')
        from .config import configured_persistent_storage_root
        original_audit=Path(os.environ['SMARTCOURSE_ROOT'])/'reports/supervision-20261129/L01-Q14-two-complete-sentence-audit-20261203'
        raw=original_audit/'outputs/L01-Q14-C109.actual-native-large-v3.json'
        old_wave=original_audit/'inputs/L01-P10-S09.wav'
        current_wave=Path(speech['actualOutputDirectory'])/'sentence-audio/L01-P10-S09.wav'
        if _pcm(old_wave)!=_pcm(current_wave):raise ValueError('This exact historical semantic reference belongs to different current complete-sentence PCM.')
        semantic_references={str(path.resolve()):_stamp(path)for path in [semantic,raw,old_wave]}
        versions.update(semantic_references)
    target={'actualOperationId':plan['actualOperationId'],'courseId':plan['courseId'],'lessonId':plan['lessonId'],
        'taskId':task['id'],'language':code,'actualFullWave':_stamp(speech['actualFullWave'])}
    directory=_qpath(root,plan,'s3/qualified-component-revision/actual-independent-speech-review')
    schema={'type':'object','required':['actualSpeechTarget','actualReviewedFileVersions','actualRows',
        'actualAggregateCoverage','actualAggregatePrecision','actualLanguage','actualLanguageProbability',
        'actualLanguageMeasurementSource','issues','uncertainties','Q21Changed'],
        'properties':{'actualSpeechTarget':{'type':'object'},'actualReviewedFileVersions':{'type':'object'},
        'actualRows':{'type':'array'},'actualAggregateCoverage':{'type':'number'},'actualAggregatePrecision':{'type':'number'},
        'actualLanguage':{'type':'string'},'actualLanguageProbability':{'type':'number'},'actualLanguageMeasurementSource':{'type':'object'},
        'issues':{'type':'array'},'uncertainties':{'type':'array'},'Q21Changed':{'const':False}}}
    prompt=('ACTUAL_QUALIFIED_COMPONENT_CURRENT_SPEECH_Q10_REVIEW_V1\n'
        'Review this real current full speech assembly, exact same-PCM source rows, complete original raw ASR and original qualified metrics. '
        'This assembly itself does not call ASR/TTS; earlier worker TTS/page-ASR/Lite counts and separately executed same-operation independent sentence-ASR sources are supplied below. '
        'A genuinely new independently corrected quality sentence has its real TTS/page-ASR record, while other source cohorts remain unchanged. '
        'Do not use expected/SRT text as a recognition transcript or claim one fresh full-track transcription. '
        +('Use original normalization for historical cohorts and the exact explicit_y_hat_name_v2 policy only for the new physically bound P6S03 name; retain all original literal metrics and raw limitations. 'if plan.get('actualDerivedPronunciationVersion')else'Use the actual original unchanged normalization/metric policy, retaining raw spelling and source limitations. ')
        +        'For EVERY current sentence return id, coverage, precision, expectedNumbers, actualNumbers, expectedSymbols, actualSymbols, '
        'charactersPerSecond and actualSourceBinding. Bind the actual same sentence PCM to its true recognition source. '
        'Full coverage>=.97, precision>=.95; every sentence coverage and precision>=.95; exact signed/decimal/numeric/symbol order; '
        'each Chinese sentence2.5..6.5 characters/sec. Do not add homophone rules or change text/thresholds. '
        'Retain original raw coverage/precision in every row. For the already documented exact L01-P10-S09 '
        'utterance only, a separately stated actualSamePcmSemanticVoiceJudgment may cite the original real Root '
        'complete-sentence jiang lexical interpretation plus identical original24k PCM and actual raw ASR. '
        'It must preserve raw13/14 and needs your NEW current Q10 voice judgment; a Q14 boundary pass is insufficient. '
        'The separately supplied original semantic/raw/WAV files are current Q10 reference inputs, not a prior Q10 approval or production-source-plan amendment. '
        'Do not use this exact retained source observation as a general homophone matcher or revise any raw word. '
        'Use a real auto-detected Chinese probability from the identical current first30sec/source detection input, >=.8; forced zh is not detection. '
        'Old already checked same-PCM sources can be cited with their exact actual scope, not inherited as new Task passed without reviewing these bindings. '
        'List every real issue/uncertainty, retain original false/history, no listening claim and no Q21/final acceptance.\n'
        +json.dumps({'actualCurrentTarget':target,'actualProducedSpeechRecord':str(record_file),
            'actualCurrentJoint':str(root/'s1/mooc/joint-plan.json'),'actualExpectedSentenceIds':expected_ids,
            'actualCompleteFileVersions':versions,'actualExactExistingSemanticReferenceVersions':semantic_references,
            'actualPriorReferenceScope':'Original Root Q14 boundary/semantic observation only; original before Q10 has no such semantic approval.',
            'actualSourceRoleBinding':plan['actualReviewedSourceBindingFile']},ensure_ascii=False))
    import math
    def finite(value):return isinstance(value,(int,float))and not isinstance(value,bool)and math.isfinite(value)
    def validate(value):
        if value.get('actualSpeechTarget')!=target or value.get('actualReviewedFileVersions')!=versions or value.get('Q21Changed')is not False:
            raise ValueError('The genuine current Q10 target/source versions differ.')
        rows=value.get('actualRows',[])
        if [r.get('id')for r in rows]!=expected_ids:raise ValueError('The current speech review does not cover every exact sentence in order.')
        if value.get('issues')!=[]or value.get('uncertainties')!=[]:raise ValueError('The real current Q10 review has unresolved findings.')
        for row in rows:
            if any(not finite(row.get(k))for k in['coverage','precision','charactersPerSecond']):
                raise ValueError('Actual current raw speech metrics are invalid: '+row['id'])
            coverage,precision=row['coverage'],row['precision']
            if min(coverage,precision)<.95:
                judgment=row.get('actualSamePcmSemanticVoiceJudgment')
                sentence=next(s for p in joint['pages']for s in p['sentences']if s['id']==row['id'])
                if(row['id']!='L01-P10-S09'or sentence['text']!='这些关系构成了本讲的完整框架。'or
                   not isinstance(judgment,dict)or judgment.get('actualCurrentQ10SpeechJudgmentConfirmed')is not True or
                   judgment.get('actualMethod')!='exact_previously_reviewed_complete_utterance_same_PCM_jiang_lexical_interpretation_current_Q10_review'or
                   judgment.get('actualCurrentQ10SamePcmSemanticOriginConfirmed')is not True or
                   judgment.get('actualRawMetricsChanged')is not False):
                    raise ValueError('A current raw mismatch lacks this exact retained source observation and a new genuine Q10 decision.')
                semantic=_bound({'actualSourceAssetVersions':versions},judgment['actualOriginalRootSemanticRecord'])
                raw_file=_bound({'actualSourceAssetVersions':versions},judgment['actualOriginalRawRecognitionRecord'])
                old_wave=_bound({'actualSourceAssetVersions':versions},judgment['actualOriginalCompleteSentenceWave'])
                original=_read(semantic);raw=_read(raw_file)
                original_row=next(r for r in original['actualRows']if r['sentenceId']==row['id'])
                lexical=original['actualLiteralAsrDiscrepancyInterpretation']['109']
                current_wave=Path(speech['actualOutputDirectory'])/'sentence-audio'/(row['id']+'.wav')
                if(original.get('actualReviewerAgent')!='/root'or original.get('actualRawRecognitionOrOldFailedRecordsModified')is not False or
                   original_row['actualOriginalCaption']['text']!=sentence['text']or
                   judgment.get('actualOriginalSemanticWaveLocalSource')!=original_row['actualOriginalCompleteWave']or
                   lexical.get('expectedCharacter')!='讲'or lexical.get('actualTwoRecognizerCharacter')!='奖'or
                   lexical.get('actualSharedMandarinPronunciation')!='jiǎng'or
                   lexical.get('actualRawLiteralCorrectCharacters')!=13 or lexical.get('actualRawLiteralTotalCharacters')!=14 or
                   raw.get('sentenceId')!=row['id']or raw.get('actualRawText')!=original_row['actualRawAsrTextUnchanged']or
                   Path(raw.get('actualInputWave','')).resolve()!=old_wave or
                   _pcm(old_wave)!=_pcm(current_wave)or
                   abs(coverage-13/14)>1e-12 or abs(precision-13/14)>1e-12):
                    raise ValueError('The exact original jiang raw/Root/complete PCM source binding differs.')
                coverage,precision=judgment.get('actualVoiceCoverage'),judgment.get('actualVoicePrecision')
                if not finite(coverage)or not finite(precision):raise ValueError('The current separate Q10 voice judgment lacks explicit actual measures.')
            if(min(coverage,precision)<.95 or not 2.5<=row['charactersPerSecond']<=6.5 or
               row['expectedNumbers']!=row['actualNumbers']or row['expectedSymbols']!=row['actualSymbols']or not row.get('actualSourceBinding')):
                raise ValueError('A real current sentence did not meet the original criteria: '+row['id'])
            with wave.open(str(Path(speech['actualOutputDirectory'])/'sentence-audio'/(row['id']+'.wav')))as audio:
                seconds=audio.getnframes()/audio.getframerate()
            import unicodedata
            sentence=next(s for p in joint['pages']for s in p['sentences']if s['id']==row['id'])
            rate=sum(c.isalnum()for c in unicodedata.normalize('NFKC',sentence['text']))/seconds
            if abs(rate-row['charactersPerSecond'])>1e-8:raise ValueError('Actual returned rate differs from the current sentence PCM.')
        if(not finite(value['actualAggregateCoverage'])or value['actualAggregateCoverage']<.97 or
           not finite(value['actualAggregatePrecision'])or value['actualAggregatePrecision']<.95 or
           value['actualLanguage']!='zh'or not finite(value['actualLanguageProbability'])or value['actualLanguageProbability']<.8 or
           not value.get('actualLanguageMeasurementSource')):
            raise ValueError('Actual complete speech metrics or true Chinese detection did not meet the original criteria.')
        detection=value['actualLanguageMeasurementSource']
        if detection.get('actualAutomaticDetectionMethod')not in {'auto_detected_from_actual_audio','real_detect_language_only_no_transcription'}:
            raise ValueError('A forced language parameter is not a real language detection result.')
        language_record=str(Path(detection['actualSourceRecord']).resolve())
        if language_record not in versions:raise ValueError('The real language measurement source version is absent.')
        raw_language=_pointer(_read(language_record),detection['actualLanguageFieldPath'])
        raw_probability=_pointer(_read(language_record),detection['actualProbabilityFieldPath'])
        if raw_language!=value['actualLanguage']or raw_probability!=value['actualLanguageProbability']:
            raise ValueError('The stated real language/probability differs from the actual original detection record.')
        detection_audio=str(Path(detection['actualDetectionInputWave']).resolve())
        if detection_audio not in versions:raise ValueError('The actual language detection input is not bound.')
        source_pcm=_pcm(detection_audio);current_pcm=_pcm(speech['actualFullWave'])
        a,b=detection['actualDetectionInputSampleRange'];x,y=detection['actualCurrentInputSampleRange']
        if any(isinstance(v,bool)or not isinstance(v,int)for v in[a,b,x,y])or x!=0 or y!=min(720000,len(current_pcm)//2)or b-a!=y-x or source_pcm[a*2:b*2]!=current_pcm[x*2:y*2]:
            raise ValueError('The real language detection input is not the unchanged current first30sec PCM.')
        for name,version in versions.items():
            if _stamp(name)!=version:raise ValueError('An actually reviewed speech source changed.')
        return value
    if plan.get('actualDerivedPronunciationVersion')is not None:
        prompt+='\nEXPLICIT CURRENT POLICY: Only new P6S03 uses explicit_y_hat_name_v2 and its physically bound raw-name span. All older cohorts use original normalization. Read actualPronunciationSourceMaterial, new call counts and original literal metrics separately. Do not claim the original policy was unchanged for this new sentence.\n'
    gateway=runner.mooc_gateway();independent_review_route(gateway)
    review_file=directory/'actual-genuine-current-Q10-source.json'
    if review_file.exists():
        cached=_read(review_file)
        answer=validate(cached['actualResponse'])
        verified=_verified_review_source(independent_review_route(gateway),cached['actualIdentity'],require_root=True)
        if verified!=cached['actualIdentity']:
            raise ValueError('The existing current Q10 response identity or physical versions changed.')
    else:
        answer=checked_json(gateway,prompt,validate,directory,response_schema=schema,max_output_tokens=262144)
        identity=independent_response_identity(gateway,directory,require_root=True)
        verified=_verified_review_source(identity['route'],identity,require_root=True)
        write_json(review_file,{'actualResponse':answer,'actualIdentity':verified,
            'actualNoNewAsrOrTtsDuringThisAssembly':True,'actualEarlierSameWorkerMaterializationCalls':speech['actualEarlierSameWorkerMaterializationCalls'],
            'actualSameOperationIndependentMeasurements':speech['actualSameOperationIndependentMeasurements'],
            'actualAuditoryListeningNotClaimedByAssembler':True})
    source=root/'s2'/code/'translated_structure.json';structure=_read(source)
    if [p['script_text']for p in structure['pages']]!=[p['script_text']for p in joint['pages']]:raise ValueError('The actual S2/narrated speech differs from the current joint.')
    destination=root/'s3'/code;destination.mkdir(parents=True,exist_ok=True)
    target_structure=destination/'narration_structure.json';write_json(target_structure,structure)
    lecture=export_lecture_text(structure,destination/'lecture.txt')
    ppt=prepare_narrated_document(source.parent,destination,structure,code,preserve_native_layout=True)
    base_root=root.parent/task['baseTaskId'];base_paths=selected_speech_paths(base_root,code);old=_read(base_paths['selection'])
    selection_file=root/'runtime'/code/'selected-media-version.json'
    if selection_file.exists():_copy(selection_file,_qpath(root,plan,Path('s3/qualified-component-revision')/('retained-selection-before-current-speech-'+str(selection_file.stat().st_mtime_ns)+'.json')))
    unresolved={'actualCurrentFailedSentenceIds':[],
        'actualCurrentRawRecognitionDiscrepancies':[{'id':r['id'],'rawCoverage':r['coverage'],'rawPrecision':r['precision'],
            'actualSeparateCurrentQ10VoiceJudgment':r.get('actualSamePcmSemanticVoiceJudgment'),
            'actualRawRecognitionChanged':False}for r in answer['actualRows']if min(r['coverage'],r['precision'])<.95],
        'actualHistoricalSourceVoiceItems':copy.deepcopy(old.get('unresolvedVoiceItems'))}
    production=_qpath(root,plan,'s3/qualified-component-revision/actual-current-voice-production-binding.json')
    write_json(production,{'actualTaskId':task['id'],'actualOperationId':plan['actualOperationId'],'unresolved':unresolved,
        'actualIndependentQ10Review':str(review_file),'files':{role:{'path':speech[key]}for role,key in
            [('wav','actualFullWave'),('timeline','actualTimeline'),('words','actualWords'),('srt','actualSubtitles')]}})
    selected=copy.deepcopy(old);selected.update(taskId=task['id'],selectionId=task['id']+'-qualified-component-revision',
        selectedS3Directory=speech['actualOutputDirectory'],speechSelectionMode='explicit-produced-candidate',
        actualProductionAuthorization=str(root/'s1/mooc/qualified-component-revision/actual-revision-plan.json'),
        actualProductionRecord=str(production),voiceSubcheckAcceptance='pending_full_final_media_review',
        unresolvedVoiceItems=unresolved,audioIndependentChecks=[str(review_file)],baselineFinalAcceptanceTransferred=False)
    with wave.open(speech['actualFullWave'])as audio:samples=audio.getnframes();rate=audio.getframerate()
    selected['selectedAudio']={**selected['selectedAudio'],'path':speech['actualFullWave'],'frames':samples,'sampleRate':rate,'seconds':samples/rate}
    selected['alignment']={**selected['alignment'],'selectedFinalTimeline':speech['actualTimeline'],
        'selectedFinalWords':speech['actualWords'],'selectedSubtitles':speech['actualSubtitles']}
    selected['ppt']={**selected['ppt'],'selectedPptx':str(root/'s1/generated.pptx')}
    selected['composition']={'mode':'actual-qualified-component-revision-pending',
        'actualSourceComposition':copy.deepcopy(old.get('composition')),
        'actualManifest':str(root/'s5'/code/'mooc-manim/mixed-course.json'),
        'actualSelectedOutput':str(root/'runtime'/code/'s5_output/final_video.mp4'),
        'actualThisContractDoesNotAssertOutputExistence':True,'actualFinalAcceptance':'pending'}
    write_json(selection_file,selected)
    require_speech_duration(speech['actualFullWave'],float(task['inputs']['durationMinutes']))
    report=read_report(root/'mooc-checks/acceptance.json',task['id'],narrative['revision'])
    empty_auxiliary_logs={name:version for name,version in versions.items()if Path(name).stat().st_size==0}
    if any(Path(name).suffix!='.log'for name in empty_auxiliary_logs):
        raise ValueError('A required actual non-log source is empty; retain the failure.')
    report['checks']['Q10']=check_record('Q10','passed',method='actual_same_version_genuine_independent_component_PCM_raw_ASR_and_speech_criteria_review',
        artifacts=[record_file,review_file,production,*[Path(name)for name in versions if name not in empty_auxiliary_logs]],
        measurements={**answer,'actualRetainedEmptyAuxiliaryLogs':empty_auxiliary_logs,
            'actualEmptyLogsNotMediaOrMissingOutputs':True},reviewer=verified)
    write_json(root/'mooc-checks/acceptance.json',report)
    return {code:{'timeline':runner._url(speech['actualTimeline']),'fullAudio':runner._url(speech['actualFullWave']),
        'srt':runner._url(speech['actualSubtitles']),'durationSeconds':samples/rate,'pageCount':len(joint['pages']),
        'narrationStructure':runner._url(target_structure),'lectureScript':runner._url(lecture),'coursePptx':runner._url(ppt),
        'actualSource':'exact_qualified_components_reassembled_by_this_normal_worker',
        'newTtsModelCalls':speech['actualNewTtsCalls'],'newActualPageAsrCalls':speech['actualNewPageAsrCalls'],
        'newActualAsrCalls':speech['actualNewAsrCalls'],'actualIndependentSentenceAsrCalls':speech['actualIndependentSentenceAsrCalls'],
        'actualNewModelCallsDuringThisS3Assembly':0,'actualEarlierSameWorkerMaterializationCalls':speech['actualEarlierSameWorkerMaterializationCalls'],
        'actualSameOperationIndependentMeasurements':speech['actualSameOperationIndependentMeasurements'],
        'actualNormalSpeechScope':runner._url(review_file),'finalVideoAcceptance':'pending'}}

def prepare_qualified_composition_contract(runner,task,root,code,plan):
    """Bind known owned destinations and genuine current math before the S5 checkpoint."""
    root=Path(root).resolve()
    if qualified_component_revision_plan(runner,task,root)!=plan:raise ValueError('The live component plan changed before composition binding.')
    math_file=_qpath(root,plan,Path('s5')/code/'qualified-component-revision/actual-produced-current-math.json')
    actual=validate_qualified_current_math(runner,task,root,plan,_read(math_file))
    if actual['actualReviewPhase']!='current_selected_speech':raise ValueError('A preview cannot define current composition sources.')
    selection=root/'runtime'/code/'selected-media-version.json';selected=_read(selection)
    if selected.get('taskId')!=task['id']or selected.get('actualProductionAuthorization')!=str(root/'s1/mooc/qualified-component-revision/actual-revision-plan.json'):
        raise ValueError('The current selected speech belongs to another actual component production.')
    rendered={r['actualMath']['unitId'] if 'unitId'in r.get('actualMath',{})else
        next(p['actualCurrentJointPage']['unitId']for p in plan['pages']if p['page']==r['page']):r['actualMath']
        for r in actual['actualPerPageSources']if r.get('actualMath')is not None}
    current_math={'resultSchema':'actual-qualified-component-source-v1','actualCurrentRecord':str(math_file),
        'selectedFinalRenders':{unit:row['result']for unit,row in rendered.items()},
        'selectedFinalKeyframes':{unit:row['keyframe']for unit,row in rendered.items()},
        'independentChecks':{unit:str(math_file)for unit in rendered},
        'actualSourceDisplayIdentity':actual['actualIndependentVisualReviewIdentity'],
        'actualFinalSynchronizationGranted':False}
    expected={'actualTaskId':task['id'],'actualOperationId':plan['actualOperationId'],
        'actualCurrentMathRecord':_stamp(math_file),'actualMathematicalSelection':current_math,
        'actualFinalMovieDestination':str(root/'runtime'/code/'s5_output/final_video.mp4'),
        'actualMixedDestination':str(root/'s5'/code/'mooc-manim/mixed-course.json'),
        'actualMediaProducedOrAcceptedByThisContract':False,'Q21Changed':False}
    contract=_qpath(root,plan,Path('s5')/code/'qualified-component-revision/actual-precomposition-selection-contract.json')
    if contract.exists():
        if _read(contract)!=expected or selected.get('math')!=current_math:
            raise ValueError('The existing same-request composition source contract differs.')
        return contract
    final=Path(expected['actualFinalMovieDestination'])
    if final.exists():raise ValueError('The actual final movie already exists; do not create a source contract after production.')
    _copy(selection,contract.parent/'actual-selected-speech-before-composition-contract.json')
    selected['math']=current_math
    selected['composition'].update(actualManifest=expected['actualMixedDestination'],
        actualSelectedOutput=expected['actualFinalMovieDestination'],actualCurrentMathematicalRecord=str(math_file),
        actualPrecompositionSelectionContract=str(contract),actualThisContractDoesNotAssertOutputExistence=True)
    write_json(selection,selected);write_json(contract,expected)
    return contract

def validate_qualified_current_math(runner,task,root,plan,math_record):
    """Consume only a genuine independent review bound to the complete current math mapping."""
    from .authoring_gateway import _verified_review_source
    if(math_record.get('actualOperationId')!=plan['actualOperationId']or
       math_record.get('actualCurrentTaskId')!=task['id']or math_record.get('actualCode')!=plan['language']):
        raise ValueError('The actual produced math record belongs to another operation/task/language.')
    phase=math_record.get('actualReviewPhase')
    if phase not in {'before_speech_source_preview','current_selected_speech'}:
        raise ValueError('The actual mathematical review phase is missing or unknown.')
    rows=math_record['actualPerPageSources']
    if len(rows)!=len(plan['pages'])or [r['page']for r in rows]!=[r['page']for r in plan['pages']]:
        raise ValueError('The complete actual mathematical page set/order differs.')
    units=[];all_versions=math_record['actualSourceFileVersions']
    for row,page in zip(rows,plan['pages']):
        actual=row.get('actualMath')
        if page['actualCurrentJointPage']['visualKind']!='manim':
            if actual is not None:raise ValueError('A static page unexpectedly declares actual mathematical output.')
            continue
        if not isinstance(actual,dict):raise ValueError('An actual current mathematical page is missing.')
        names=['result','source','input','timing','renderedTiming','video','actualCurrentWave','actualCurrentWords','actualWordAlignment']
        versions=actual['actualSourceFileVersions']
        for name in names:
            path=str(Path(actual[name]).resolve())
            if path not in versions or path not in all_versions or versions[path]!=all_versions[path]or _stamp(path)!=versions[path]:
                raise ValueError('A required actual mathematical input/output version is missing or changed: '+name)
        for name in['video','source','renderedTiming']:_owned(Path(root).resolve(),actual[name])
        reviews=actual['actualIndependentVisualReviews']
        if not reviews:raise ValueError('Original mathematical review/source records are absent.')
        for name in reviews:
            path=str(Path(name).resolve())
            if path not in versions or _stamp(path)!=versions[path]:raise ValueError('An actual mathematical review source version differs.')
        for name in['actualOriginalRendererVideo','actualDerivationRecord']:
            path=str(Path(actual[name]).resolve())
            if path not in versions or _stamp(path)!=versions[path]:raise ValueError('The real renderer/CFR derivation source is absent or changed.')
        if actual['actualOriginalRendererFrames']<=0 or actual['actualDerivedCfrFrames']<=0:
            raise ValueError('Actual renderer/CFR frame counts are invalid.')
        retained=actual.get('actualRetainedUnchangedAnimationSource')
        if retained is not None:
            stable=_owned(Path(root).resolve(),retained)
            if page['actualReuseMode']!='base_exact' or versions.get(str(stable))!=_stamp(stable):
                raise ValueError('A retained original animation lacks the exact unchanged-page source/version binding.')
            before=_read(plan['actualOriginalBeforeSnapshot'])['lessons'][plan['lessonId']]
            old_page=next(p for p in before['pages']if p['page_id']==row['page'])
            fields=('title','purpose','visualKind','visualDescription','claims','visualObjects','actions','script_text')
            if any(page['actualCurrentJointPage'].get(k)!=old_page.get(k)for k in fields):
                raise ValueError('A retained original animation is attached to changed actual teaching/visual content.')
            prior=before['languages'][plan['language']]['pages'][str(row['page'])]['files']
            if(_stamp(prior['animation']['path'])!=prior['animation']or not _same(stable,prior['animation']['path'])or
               stable.stat().st_mtime_ns!=prior['animation']['modifiedNs']or
               _stamp(prior['audio']['path'])!=prior['audio']or not _same(actual['actualCurrentWave'],prior['audio']['path'])):
                raise ValueError('The original actual animation/PCM bytes or original modification time were not retained.')
        binding=copy.deepcopy(actual);binding.pop('actualIndependentVisualReviewIdentity',None)
        units.append({'page':row['page'],'unitId':page['actualCurrentJointPage']['unitId'],
            'actualCurrentCanonicalPage':page['actualCurrentJointPage'],'actualMath':binding})
    target={'courseId':plan['courseId'],'lessonId':plan['lessonId'],'actualOperationId':plan['actualOperationId'],
        'baseTaskId':task['baseTaskId'],'currentTaskId':task['id'],'language':plan['language'],'actualReviewPhase':phase,'actualUnits':units}
    identity=math_record['actualIndependentVisualReviewIdentity']
    verified=_verified_review_source(identity['route'],identity,require_root=True)
    answer=_read(verified['sourceVersions']['answer']['path'])['review']
    if(answer.get('actualCurrentMathTarget')!=target or answer.get('actualReviewedMathFileVersions')!=all_versions or
       answer.get('actualSourceAndVisualScopeApproved')is not True or answer.get('issues')!=[]or
       answer.get('uncertainties')!=[]or answer.get('actualFinalSynchronizationOrQ21Granted')is not False):
        raise ValueError('The actual independent mathematical source/display response differs from the complete real current binding.')
    for path,version in all_versions.items():
        if _stamp(path)!=version:raise ValueError('An actually reviewed current math dependency changed.')
    return math_record

def qualified_unchanged_animation_source(runner,task,root,code,page_id,scene):
    """Expose the verified original source separately from a current CFR derivative."""
    plan=qualified_component_revision_plan(runner,task,root)
    if plan is None:return None
    path=_qpath(root,plan,Path('s5')/code/'qualified-component-revision/actual-produced-current-math.json')
    record=validate_qualified_current_math(runner,task,root,plan,_read(path))
    actual=next(r for r in record['actualPerPageSources']if r['page']==page_id)['actualMath']
    if not actual:raise ValueError('A declared mathematical scene lacks its actual current producer row.')
    for name in['video','source','renderedTiming']:
        if Path(scene[name]).resolve()!=Path(actual[name]).resolve():
            raise ValueError('The actual snapshot scene differs from its genuine reviewed mathematical output.')
    retained=actual.get('actualRetainedUnchangedAnimationSource')
    return _owned(Path(root).resolve(),retained)if retained is not None else None

def request_qualified_current_math_review(runner,task,root,plan,math_record,gateway,*,phase='current_selected_speech'):
    """Request actual Root source/display review; no final synchronization/Q21 decision."""
    from .agent_request import checked_json
    from .authoring_gateway import independent_review_route,independent_response_identity
    if phase not in {'before_speech_source_preview','current_selected_speech'}:raise ValueError('The actual mathematical review phase is unknown.')
    math_record['actualReviewPhase']=phase
    if phase=='current_selected_speech':
        from .mooc_current_math_records import complete_current_review_record
        math_record=complete_current_review_record(root,plan,math_record)
    root=Path(root);units=[]
    for row,page in zip(math_record['actualPerPageSources'],plan['pages']):
        actual=row.get('actualMath')
        if actual is None:continue
        binding=copy.deepcopy(actual);binding.pop('actualIndependentVisualReviewIdentity',None)
        units.append({'page':row['page'],'unitId':page['actualCurrentJointPage']['unitId'],
            'actualCurrentCanonicalPage':page['actualCurrentJointPage'],'actualMath':binding})
    target={'courseId':plan['courseId'],'lessonId':plan['lessonId'],'actualOperationId':plan['actualOperationId'],
        'baseTaskId':task['baseTaskId'],'currentTaskId':task['id'],'language':plan['language'],'actualReviewPhase':phase,'actualUnits':units}
    versions=math_record['actualSourceFileVersions']
    for name,version in versions.items():
        if _stamp(name)!=version:raise ValueError('An actual current mathematical file changed before independent review.')
    schema={'type':'object','additionalProperties':False,'required':['actualCurrentMathTarget','actualReviewedMathFileVersions',
        'actualSourceAndVisualScopeApproved','issues','uncertainties','actualFinalSynchronizationOrQ21Granted'],
        'properties':{'actualCurrentMathTarget':{'type':'object'},'actualReviewedMathFileVersions':{'type':'object'},
        'actualSourceAndVisualScopeApproved':{'type':'boolean'},'issues':{'type':'array'},'uncertainties':{'type':'array'},
        'actualFinalSynchronizationOrQ21Granted':{'const':False}}}
    prompt=('ACTUAL_CURRENT_QUALIFIED_MATH_SOURCE_AND_DISPLAY_REVIEW_V1\n'
        'Review these exact actual normal-operation mathematical units and all source/actual output versions. '
        'Read actual current canonical data, real code/input, original raw speech/word and timing records, all action mappings, '
        'actual videos/events/key states and the real independent original observations. '
        'Retain original true renderer counts separately from current CFR and actual final-state hold/trim; '
        'a copy or one-frame presentation derivative is not a new renderer execution. '
        'Verify every original/current physical copy and all inherited source semantics/geometry/PCM/actions. '
        'For newly executed layout code actually view beginning/middle/end and required states. '
        'Only same-source observations with exact declared physical relations may retain bounded prior scope. '
        'Do not infer quality from status booleans or file presence and do not sign final movie synchronization/lip/Q21. '
        'Return this complete exact target/version matrix and actual issues/uncertainties.\n'
        +json.dumps({'actualCurrentMathTarget':target,'actualReviewedMathFileVersions':versions},ensure_ascii=False))
    def validate(value):
        if value.get('actualCurrentMathTarget')!=target or value.get('actualReviewedMathFileVersions')!=versions or value.get('actualFinalSynchronizationOrQ21Granted')is not False:
            raise ValueError('The actual independent mathematical review target/scope differs.')
        if not isinstance(value.get('issues'),list)or not isinstance(value.get('uncertainties'),list):raise ValueError('Actual mathematical findings are missing.')
        return value
    independent_review_route(gateway)
    directory=(root/'s1/mooc/qualified-component-revision/actual-independent-preview-math-review'if phase=='before_speech_source_preview'
        else _qpath(root,plan,Path('s5')/plan['language']/'qualified-component-revision/actual-independent-current-math-review'))
    answer=checked_json(gateway,prompt,validate,directory,response_schema=schema,max_output_tokens=262144)
    identity=independent_response_identity(gateway,directory,require_root=True)
    if answer['actualSourceAndVisualScopeApproved']is not True or answer['issues']!=[]or answer['uncertainties']!=[]:
        raise ValueError('Actual mathematical source/display review has unresolved findings.')
    math_record['actualIndependentVisualReviewIdentity']=identity
    for row in math_record['actualPerPageSources']:
        if row.get('actualMath')is not None:row['actualMath']['actualIndependentVisualReviewIdentity']=identity
    validate_qualified_current_math(runner,task,root,plan,math_record)
    output=(root/'s1/mooc/qualified-component-revision/actual-produced-preview-math.json'if phase=='before_speech_source_preview'
        else _qpath(root,plan,Path('s5')/plan['language']/'qualified-component-revision/actual-produced-current-math.json'))
    write_json(output,math_record)
    return math_record

def selected_qualified_component_math(root,code,page,item):
    """Expose the actual reviewed current producer record without changing its original result."""
    from types import SimpleNamespace
    from .config import Settings
    root=Path(root).resolve();settings=Settings.from_env()
    if root.parent!=(Path(settings.artifact_root)/'tasks').resolve():raise ValueError('Actual selected math root differs from configured task storage.')
    state=_read(Path(settings.data_root)/'state.json');task=state['tasks'][root.name]
    if task.get('inputs',{}).get('qualifiedComponentRevision')is None:return None
    def resolve(value):
        if not isinstance(value,str)or not value.startswith('/artifacts/'):raise ValueError('Actual reference is not an owned artifact URL.')
        path=(Path(settings.artifact_root)/value.removeprefix('/artifacts/')).resolve()
        if not path.is_relative_to(Path(settings.artifact_root).resolve())or not path.is_file():raise ValueError('Actual selected reference artifact is absent.')
        return path
    reader=SimpleNamespace(settings=settings,_resolve_asset=resolve)
    plan=qualified_component_revision_plan(reader,task,root)
    record_path=_qpath(root,plan,Path('s5')/code/'qualified-component-revision/actual-produced-current-math.json')
    if not record_path.is_file():raise ValueError('The explicitly planned current mathematical output is not ready; do not select older media.')
    record=validate_qualified_current_math(reader,task,root,plan,_read(record_path))
    if record['actualReviewPhase']!='current_selected_speech':raise ValueError('A source preview cannot be selected as current speech-bound mathematical media.')
    row=next(r for r in record['actualPerPageSources']if r['page']==page['page_id']);actual=row['actualMath']
    if actual is None:raise ValueError('The current actual mathematical unit is absent.')
    for name in['video','source','renderedTiming']:_owned(root,actual[name])
    if Path(actual['actualCurrentWave']).resolve()!=Path(item['wav_path']).resolve()or Path(actual['actualCurrentWords']).resolve()!=Path(item['wav_path']).with_suffix('.words.json').resolve():
        raise ValueError('The actual reviewed mathematical wave/raw projection differs from this current selected page.')
    value=copy.deepcopy(_read(actual['result']))
    value.update(video=actual['video'],source=actual['source'],input=actual['input'],timing=actual['timing'],
        renderedTiming=actual['renderedTiming'],keyframe=actual['keyframe'],duration=float(item['duration']),fps=30,
        sourceAudio=actual['actualCurrentWave'],sourceWordTimings=actual['actualCurrentWords'],
        sourceWords=actual['actualCurrentWords'],actualDecodedFrameCount=actual['actualDerivedCfrFrames'],
        actualOriginalRendererFrameCount=actual['actualOriginalRendererFrames'],
        actualTerminalHoldFrames=actual['actualTerminalHoldOrTrimFrames'],
        actualManimRendererReexecuted=actual['actualRendererNewlyExecuted'],viewport=actual['viewport'],
        actualQualifiedCurrentMathematicalRecord=str(record_path),
        actualOriginalResultRecord=actual['result'],actualOriginalResultNotRewritten=True,
        actualWordAlignment=actual['actualWordAlignment'],
        actualCurrentAlignmentView=_qualified_current_alignment_view(root,code,page,item,actual))
    if actual.get('actualRetainedUnchangedAnimationSource')is not None:
        value['actualRetainedUnchangedAnimationSource']=actual['actualRetainedUnchangedAnimationSource']
    return value


def _qualified_current_alignment_view(root,code,page,item,actual):
    """Read genuine current ASR/PCM/event bindings while retaining original timing history."""
    from fractions import Fraction
    from .mooc_normal_retained_math import _binding_word,_event_frames
    from .selected_native_components import global_pcm_frame_clock
    paths=selected_speech_paths(root,code)
    clock=global_pcm_frame_clock(_read(paths['timeline']),paths['audio'])
    frame=next(row for row in clock['pages']if row['page']==page['page_id'])
    if frame!=actual['actualCurrentGlobalPcmFrameClock']:
        raise ValueError('The reviewed current mathematical mapping differs from actual current integer PCM allocation.')
    current_words=Path(item['wav_path']).with_suffix('.words.json').resolve()
    raw=_read(current_words);view=_read(actual['actualWordAlignment'])
    if(Path(view['wordRecord']).resolve()!=current_words or view['words']!=raw['words']or
       abs(float(view['duration'])-float(item['duration']))>1e-7):
        raise ValueError('The genuine current mathematical alignment differs from this selected page WAV/raw words.')
    actions=page['actions'];steps=view['steps'];bindings=view['bindings']
    events=_read(actual['renderedTiming'])['events']
    if([row['id']for row in steps]!=[a['id']for a in actions]or
       [row['actionId']for row in bindings]!=[a['id']for a in actions]or
       [row['id']for row in events]!=[a['id']for a in actions]):
        raise ValueError('The current actions, ASR bindings and actual renderer events differ in identity/order.')
    for action,step,binding,event in zip(actions,steps,bindings,events):
        local,index,_=_binding_word(binding,raw['words']);start,end=_event_frames(event)
        expected_global=frame['globalStartFrame']+start
        expected_sample=frame['actualPcmStartSample']+round(Fraction(str(local))*frame['sampleRate'])
        if(binding['originalTriggerText']!=action['triggerText']or
           binding.get('rawAsrUnmodified')is not True or
           Path(binding['wordSource']).resolve()!=current_words or
           Path(step['wordSource']).resolve()!=current_words or
           binding['scheduledLocalCueFrame']!=start or binding['scheduledGlobalCueFrame']!=expected_global or
           binding['actualCurrentAudioWordSample']!=expected_sample or
           step['sourceWordIndex']!=index or step['actualASRWordStart']!=local or
           step['scheduledLocalCueFrame']!=start or step['scheduledGlobalCueFrame']!=expected_global or
           step['actualRendererStartFrame']!=start or step['actualRendererEndFrame']!=end or
           Fraction(str(step['start']))!=Fraction(str(start/30))or
           Fraction(str(step['end']))!=Fraction(str(end/30))or
           not isinstance(binding.get('actualOriginalBinding'),dict)or
           not isinstance(step.get('actualOriginalStep'),dict)):
            raise ValueError('Current mathematical ASR/PCM/event projection differs from its actual reviewed binding.')
    if [row['id']for row in view['sentences']]!=[s['id']for s in page['sentences']]:
        raise ValueError('The current mathematical sentence mapping differs from the current canonical page.')
    return copy.deepcopy(view)
