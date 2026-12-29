"""Real task-owned speech material for independently recorded local quality repairs."""
from pathlib import Path
from fractions import Fraction
import copy,json,math,os,unicodedata,wave

from .mooc_media import _stamp
from .mooc_manim import write_json
from .selected_media import selected_speech_paths

PROTOCOL='actual_task_owned_independent_quality_material_v1'


def _read(path):return json.loads(Path(path).read_text())


def _pcm(path):
    with wave.open(str(path))as stream:
        if(stream.getnchannels(),stream.getsampwidth(),stream.getcomptype())!=(1,2,'NONE'):
            raise ValueError('Quality speech sources must be actual mono PCM16 WAV files.')
        return stream.readframes(stream.getnframes()),stream.getframerate()


def _same(left,right):
    with Path(left).open('rb')as a,Path(right).open('rb')as b:
        while True:
            x,y=a.read(1048576),b.read(1048576)
            if x!=y:return False
            if not x:return True


def _bound(request,path):
    path=Path(path).resolve();version=request['actualSourceFileVersions'].get(str(path))
    if version is None or _stamp(path)!=version:raise ValueError('An actual quality-material source version is absent or changed: '+str(path))
    return path


def resume_accepted_quality_joint(runner,task,root,joint):
    """Retain an exact already accepted local QC repair across same-operation maintenance."""
    root=Path(root).resolve();directory=root/'s1/mooc';history_file=directory/'pre-render-joint-repair-history.json'
    accepted_file=directory/'independent-joint-review/accepted-input.json'
    review_file=directory/'independent-joint-review/accepted-review.json';current_file=directory/'joint-plan.json'
    if not all(path.is_file()for path in[history_file,accepted_file,review_file,current_file]):return joint
    accepted=_read(accepted_file);history=_read(history_file)
    if accepted==joint:return joint
    matches=[row for row in history if row.get('before')==joint and row.get('after')==accepted]
    if not matches:return joint
    if len(matches)!=1or _read(current_file)!=accepted:raise ValueError('The exact accepted QC resume history/current joint is ambiguous or changed.')
    state=_read(Path(runner.settings.data_root)/'state.json');course=state['moocCourses'][task['inputs']['moocCourseId']]
    operation_id=task['inputs']['actualMoocOperationId'];operations=[r for r in course.get('pendingOperationChecks',[])if r['id']==operation_id]
    lessons=[row for row in course['lessons']if row['id']==task['inputs']['moocLessonId']]
    if(len(operations)!=1or len(lessons)!=1or lessons[0].get('taskId')!=task['id']or
       course['createdBy']!=task['createdBy']or state['tasks'][task['id']]['createdBy']!=task['createdBy']or
       _read(directory/'joint-override.json')!=joint):
        raise ValueError('Accepted local QC resume lacks the exact current owner/request/task binding.')
    operation=operations[0];request_file=Path(operation['directory'])/'request.json';before_file=Path(operation['beforeSnapshot'])
    request=_read(request_file);before=_read(before_file)
    if(request['id']!=operation_id or request['requestedChange']!=operation['requestedChange']or
       before['lessons'][task['inputs']['moocLessonId']]['taskId']!=task['baseTaskId']):
        raise ValueError('Accepted local QC resume differs from the original normal request/before.')
    if len(joint['pages'])!=len(accepted['pages']):raise ValueError('Accepted local QC resume changed the actual page set.')
    old_meta={k:v for k,v in joint.items()if k not in{'pages','contentRevision'}}
    new_meta={k:v for k,v in accepted.items()if k not in{'pages','contentRevision'}}
    if old_meta!=new_meta:raise ValueError('Accepted local QC resume changed unrelated global context.')
    corrections=[]
    for old,new in zip(joint['pages'],accepted['pages']):
        if old==new:continue
        if old['page_id']!=new['page_id']or old['visualKind']!='static'or new['visualKind']!='static':
            raise ValueError('Accepted local QC resume is outside the actual static sentence repair type.')
        if [s['id']for s in old['sentences']]!=[s['id']for s in new['sentences']]:raise ValueError('Accepted local QC resume changed sentence identities.')
        edits=[{'id':a['id'],'oldText':a['text'],'text':b['text']}for a,b in zip(old['sentences'],new['sentences'])if a['text']!=b['text']]
        expected=copy.deepcopy(old)
        for sentence in expected['sentences']:
            for edit in edits:
                if sentence['id']==edit['id']:sentence['text']=edit['text']
        expected['script_text']=''.join(s['text']for s in expected['sentences'])
        if old.get('actions')==[]and new.get('actions')==[]:expected['reverseActionLinks']=copy.deepcopy(new.get('reverseActionLinks'))
        if len(edits)!=1or expected!=new:raise ValueError('Accepted local QC resume changed fields outside its exact sentence/script normalization.')
        corrections.append({'page':new['page_id'],'actualSentenceEdits':edits})
    if len(corrections)!=1:raise ValueError('Accepted local QC resume is not the single independently recorded quality correction.')
    from .mooc_review import validate_joint_annotation_review,joint_source_verifications_are_current
    checked=validate_joint_annotation_review(_read(review_file),accepted)
    if(checked.get('issues')!=[]or checked.get('uncertainties')!=[]or
       checked.get('independentModelReviewPerformed')is not True or not joint_source_verifications_are_current(checked)):
        raise ValueError('The exact repaired joint no longer has its genuine current independent accepted review.')
    record={'actualTaskId':task['id'],'actualOperationId':operation_id,'actualBaseTaskId':task['baseTaskId'],
        'actualOriginalOwnerRequest':_stamp(request_file),'actualOriginalBeforeSnapshot':_stamp(before_file),
        'actualOriginalOwnerAfter':_stamp(directory/'joint-override.json'),'actualAcceptedInput':_stamp(accepted_file),
        'actualAcceptedReview':_stamp(review_file),'actualRepairHistory':_stamp(history_file),
        'actualCorrections':corrections,'actualOriginalOwnerInputUnchanged':True,'actualNewReviewOrMediaApprovalGranted':False}
    output=directory/'independent-qc-materialization/actual-accepted-QC-joint-resume.json'
    if output.exists():
        if _read(output)!=record:raise ValueError('The original accepted-QC resume source binding changed; preserve it.')
    else:write_json(output,record)
    return accepted


def prepare_quality_material_request(runner,task,root,joint,spec):
    """Bind the actual author's necessary-new-material inputs to genuine independent QC."""
    from .authoring_gateway import independent_review_route,_verified_review_source
    from .mooc_acceptance import require_lecture_acceptance
    root=Path(root).resolve();base=root.parent/task['baseTaskId'];code=task['inputs']['moocContext']['language']
    state=_read(Path(runner.settings.data_root)/'state.json');course=state['moocCourses'][task['inputs']['moocCourseId']]
    operations=[row for row in course.get('pendingOperationChecks',[])if row['id']==task['inputs']['actualMoocOperationId']]
    if len(operations)!=1:raise ValueError('The exact normal QC material operation is absent or duplicated.')
    operation=operations[0];page=spec['page'];history_file=root/'s1/mooc/pre-render-joint-repair-history.json'
    history=_read(history_file);owner_file=root/'s1/mooc/joint-override.json';owner_joint=_read(owner_file)
    original=next(p for p in owner_joint['pages']if p['page_id']==page);current=next(p for p in joint['pages']if p['page_id']==page)
    if [s['id']for s in original['sentences']]!=[s['id']for s in current['sentences']]:
        raise ValueError('Independent local QC cannot change the original owner-after sentence set/order.')
    edits=[{'id':a['id'],'oldText':a['text'],'text':b['text']}for a,b in zip(original['sentences'],current['sentences'])if a['text']!=b['text']]
    if len(edits)!=1or edits!=spec['actualSentenceEdits']or current['visualKind']!='static':
        raise ValueError('The necessary actual QC material is not one explicit independently changed static-page sentence.')
    relevant=[]
    for item in history:
        a=next((p for p in item.get('before',{}).get('pages',[])if p['page_id']==page),None)
        b=next((p for p in item.get('after',{}).get('pages',[])if p['page_id']==page),None)
        if(a is not None and b is not None and
           next((s['text']for s in a['sentences']if s['id']==edits[0]['id']),None)==edits[0]['oldText']and
           next((s['text']for s in b['sentences']if s['id']==edits[0]['id']),None)==edits[0]['text']):relevant.append(item)
    if not relevant:raise ValueError('No genuine normal independent-QC history records the exact new sentence material.')
    route=independent_review_route(runner.mooc_gateway());identities=[];extra=[]
    for item in relevant:
        combined_file=Path(item['actualIndependentReview']).resolve()
        if not combined_file.is_relative_to(root/'s1/mooc/independent-joint-review'):raise ValueError('QC history points outside this actual current task.')
        combined=_read(combined_file);extra.append(combined_file)
        for unit_file in combined.get('unitReviewFiles',[]):
            unit_file=Path(unit_file).resolve()
            if not unit_file.is_relative_to(combined_file.parent):raise ValueError('Actual QC unit review belongs to another run.')
            unit=_read(unit_file)
            if page not in unit.get('reviewedPages',[]):continue
            for gateway_file in sorted(unit_file.parent.glob('attempt-*/attempt-1.json')):
                raw=_read(gateway_file);provenance=raw.get('generationProvenance',{})
                candidate={'route':route,'actualReviewerAgent':provenance.get('actualReviewerAgent'),
                    'actualRequestNumber':provenance.get('actualRequestNumber'),'gatewayResponse':str(gateway_file)}
                verified=_verified_review_source(route,candidate,require_root=True)
                answer=_read(verified['sourceVersions']['answer']['path'])['review']
                if any(row.get('page')==page and edits[0]['id']in row.get('location','')and row.get('currentQuote')==edits[0]['oldText']for row in answer.get('issues',[])):
                    identities.append(verified);extra.extend(Path(v['path'])for v in verified['sourceVersions'].values())
    identities={row['actualRequestNumber']:row for row in identities}
    if len(identities)!=1:raise ValueError('The exact current necessary QC material has no unique genuine Root issue/source binding.')
    before_file=Path(operation['beforeSnapshot']).resolve();before=_read(before_file)
    if before['lessons'][task['inputs']['moocLessonId']]['taskId']!=task['baseTaskId']:
        raise ValueError('The necessary QC material changes the exact original normal before task.')
    require_lecture_acceptance(base,phase='final');paths=selected_speech_paths(base,code)
    raw_path=paths['directory']/'segments'/f'page_{page:03d}.words.json';raw=_read(raw_path)
    if raw.get('method')!='independent actual full-page turbo ASR under the fixed per-page policy':
        raise ValueError('This necessary QC material needs an explicit original full-page raw-ASR source adapter.')
    fixed=Path(raw['fixedAsrPolicy']).resolve();policy=_read(fixed)
    if policy['conditionOnPreviousText']is not False or policy['pages'][str(page)]['vad_filter']is not False or raw['vad_filter']is not False:
        raise ValueError('Original actual quality-page ASR policy is not the explicitly fixed no-VAD/no-previous-text source.')
    if(policy['model']!=raw['model']or policy['device']!=raw['device']or policy['beamSize']!=5or
       policy['wordTimestamps']is not True or policy['model']!=os.environ.get('SMARTCOURSE_WHISPER_MODEL_PATH')or
       policy['device']!=os.environ.get('SMARTCOURSE_WHISPER_DEVICE')or
       policy['computeType']!=os.environ.get('SMARTCOURSE_WHISPER_COMPUTE_TYPE')):
        raise ValueError('The actual configured ASR model/device/compute/word policy differs from the original fixed source.')
    reference=runner._resolve_asset(task['assets']['referenceAudio']);before_task=state['tasks'][task['baseTaskId']]
    old_reference=runner._resolve_asset(before_task['assets']['referenceAudio']);image=runner._resolve_asset(task['assets']['referenceImage'])
    old_image=runner._resolve_asset(before_task['assets']['referenceImage'])
    if not _same(reference,old_reference)or not _same(image,old_image):raise ValueError('Original actual QC speaker/actor reference changed.')
    source_versions=copy.deepcopy(spec['actualSourceFileVersions'])
    mandatory=[Path(operation['directory'])/'request.json',before_file,owner_file,root/'s1/mooc/joint-plan.json',history_file,
        root/'s1/mooc/independent-joint-review/accepted-input.json',root/'s1/mooc/independent-joint-review/accepted-review.json',
        base/'s1/mooc/joint-plan.json',paths['selection'],paths['timeline'],paths['audio'],paths['words'],paths['subtitles'],raw_path,fixed,
        reference,old_reference,image,old_image,Path(spec['actualNativeSpeedSource']['record']),*extra]
    resume_record=root/'s1/mooc/independent-qc-materialization/actual-accepted-QC-joint-resume.json'
    if resume_record.exists():mandatory.append(resume_record)
    native_roles=['actualOriginalNativeVideo','actualOriginalNativeAudioSnapshot','actualOriginalNativeInputRecord',
        'actualOriginalNormalizationRecord','actualOriginalNativeGenerationRecord']
    for name in native_roles:
        version=spec[name];path=Path(version['path']).resolve()
        if _stamp(path)!=version:raise ValueError('An explicitly declared original native source version differs: '+name)
        mandatory.append(path)
    normalization=_read(spec['actualOriginalNormalizationRecord']['path'])
    mandatory.extend(Path(normalization['input'][key]['path'])for key in ['rawVideo','audio'])
    native_input=_read(spec['actualOriginalNativeInputRecord']['path'])
    if native_input.get('actualGenerationProgress'):
        progress_file=Path(native_input['actualGenerationProgress']).resolve();mandatory.append(progress_file)
        generation=_read(progress_file)
        original_row=next(row for row in generation['pages']if row['pageId']==page)
        mandatory.extend(Path(original_row[key])for key in ['actualAudio','rawVideo'])
        mandatory.extend([Path(generation['originalNativeConfig']),Path(native_input['actualInferenceSource'])])
    for folder in ['sentence-audio','segments']:
        mandatory.extend(path for path in (paths['directory']/folder).iterdir()if path.is_file()and path.suffix in{'.wav','.json'})
    for file in mandatory:source_versions[str(Path(file).resolve())]=_stamp(file)
    request={'protocol':PROTOCOL,'actualCurrentTaskId':task['id'],'actualOperationId':operation['id'],
        'actualBaseTaskId':task['baseTaskId'],'courseId':course['id'],'lessonId':task['inputs']['moocLessonId'],'language':code,
        'page':page,'actualSentenceEdits':edits,'actualOriginalOwnerRequest':_stamp(Path(operation['directory'])/'request.json'),
        'actualOriginalBeforeSnapshot':_stamp(before_file),'actualOwnerAfterJoint':_stamp(owner_file),
        'actualCurrentAcceptedJoint':_stamp(root/'s1/mooc/joint-plan.json'),
        'actualIndependentQualityIssueIdentity':next(iter(identities.values())),
        'actualIndependentQualityRepairHistory':_stamp(history_file),
        'actualReferenceAudio':_stamp(reference),'actualOriginalReferenceAudio':_stamp(old_reference),
        'actualReferenceImage':_stamp(image),'actualOriginalReferenceImage':_stamp(old_image),
        'actualOriginalRawWords':_stamp(raw_path),
        'actualTranscriptionOptions':{'initial_prompt':raw['prompt'],'condition_on_previous_text':False,'vad_filter':False},
        'actualNativeSpeed':spec['actualNativeSpeed'],'actualNativeSpeedSource':spec['actualNativeSpeedSource'],
        'actualNativeSpeedSelectionScope':{
            'actualSelection':'Explicit parameter choice for the newly synthesized QC sentence, reused from the referenced actual earlier call.',
            'actualSourceRecordedSentenceIds':[row['id']for row in _read(spec['actualNativeSpeedSource']['record']).get('requestedEdits',[])],
            'actualCurrentNewSentenceId':edits[0]['id'],
            'actualOriginalPageSynthesisSpeedEstablishedByThisSource':False,
            'actualNewSentencePcmRateMustMeetOriginalStandard':'NFKC original sentence isalnum characters / real PCM seconds within2.5..6.5'},
        'actualExpectedAvatarConfiguration':spec['actualExpectedAvatarConfiguration'],
        'actualOriginalNativeVideo':spec['actualOriginalNativeVideo'],
        'actualOriginalNativeAudioSnapshot':spec['actualOriginalNativeAudioSnapshot'],
        'actualOriginalNativeInputRecord':spec['actualOriginalNativeInputRecord'],
        'actualOriginalNormalizationRecord':spec['actualOriginalNormalizationRecord'],
        'actualOriginalNativeGenerationRecord':spec['actualOriginalNativeGenerationRecord'],
        'actualAvatarProductionMode':'single_native_segment_splice','actualSourceFileVersions':source_versions,
        'actualIndependentQualityCorrectionNotOwnerParameterDependency':True,'actualNoFutureOutputVersionsOrAcceptedResultDeclared':True}
    validate_quality_material_request(runner,task,root,request)
    directory=root/'s1/mooc/independent-qc-materialization'/('page-'+str(page).zfill(3));directory.mkdir(parents=True,exist_ok=True)
    output=directory/'actual-quality-material-request.json'
    if output.exists():
        if _read(output)!=request:raise ValueError('The existing exact QC material request differs; preserve it.')
    else:write_json(output,request)
    return output,request


def _validate_original_quality_native(request,base,code,page):
    """Reject missing/mismatched retained native input before any new model call."""
    paths=selected_speech_paths(base,code);wave_path=_bound(request,paths['directory']/'segments'/f'page_{page:03d}.wav')
    roles={name:_bound(request,request[name]['path'])for name in['actualOriginalNativeVideo','actualOriginalNativeAudioSnapshot',
        'actualOriginalNativeInputRecord','actualOriginalNormalizationRecord','actualOriginalNativeGenerationRecord']}
    for name,path in roles.items():
        if _stamp(path)!=request[name]:raise ValueError('The original quality native role has another actual version.')
    if not _same(roles['actualOriginalNativeAudioSnapshot'],wave_path):
        raise ValueError('The old native input snapshot is not the exact original selected page audio.')
    before_page=next(p for p in _read(_bound(request,Path(base)/'s1/mooc/joint-plan.json'))['pages']if p['page_id']==page)
    parts=[]
    for sentence in before_page['sentences']:
        clip=_bound(request,paths['directory']/'sentence-audio'/(sentence['id']+'.wav'))
        _bound(request,clip.with_suffix('.timing.json'));samples,rate=_pcm(clip)
        if rate!=24000:raise ValueError('An actual original QC sentence uses another sample rate.')
        parts.append(samples)
    whole,rate=_pcm(wave_path)
    if rate!=24000or b''.join(parts)!=whole:raise ValueError('Original QC sentence PCM does not exactly compose the selected complete page.')
    norm=_read(roles['actualOriginalNormalizationRecord']);native=_bound(request,norm['input']['rawVideo']['path'])
    original_audio=_bound(request,norm['input']['audio']['path'])
    if(not _same(native,roles['actualOriginalNativeVideo'])or not _same(original_audio,wave_path)or
       any(norm['input'][name][key]!=_stamp(path)[key]for name,path in [('rawVideo',native),('audio',original_audio)]for key in ['bytes','modifiedNs'])):
        raise ValueError('Original normalization records identify another real native movie or actual page PCM.')
    original=_read(roles['actualOriginalNativeInputRecord'])
    if original.get('actualGenerationProgress'):
        progress=_bound(request,original['actualGenerationProgress'])
        if progress!=roles['actualOriginalNativeGenerationRecord']:raise ValueError('The actual batch native source role was reassigned.')
        generation=_read(progress);row=next(r for r in generation['pages']if r['pageId']==page)
        driver=_bound(request,row['actualAudio']);output=_bound(request,row['rawVideo']);inference=_bound(request,original['actualInferenceSource'])
        _bound(request,generation['originalNativeConfig'])
        if(not _same(driver,wave_path)or not _same(output,roles['actualOriginalNativeVideo'])or not _same(inference,output)or
           generation.get('model')!='same FlashHead Lite bfloat16'or generation.get('mode')!='explicit sequential CPU offload'):
            raise ValueError('Actual original batch driver/model/output do not match this current retained page.')
    else:
        raise ValueError('This first actual QC-native type requires the explicit original batch input/progress schema.')
    from .mooc_acceptance import inspect_media
    probe=inspect_media(roles['actualOriginalNativeVideo'])
    streams=[s for s in probe['streams']if s['codec_type']=='video']
    if len(streams)!=1 or streams[0]['width']!=512or streams[0]['height']!=512or streams[0]['avg_frame_rate']!='25/1':
        raise ValueError('The actually retained native source is not the declared512x512/25fps original.')
    return roles


def validate_quality_material_request(runner,task,root,request):
    """Admit only this exact live normal operation and an actual independent QC correction."""
    from .authoring_gateway import _verified_review_source
    root=Path(root).resolve();state=_read(Path(runner.settings.data_root)/'state.json')
    course=state['moocCourses'][task['inputs']['moocCourseId']]
    operation_id=task['inputs']['actualMoocOperationId'];lesson=task['inputs']['moocLessonId']
    if(request.get('protocol')!=PROTOCOL or request.get('actualCurrentTaskId')!=task['id']or
       request.get('actualOperationId')!=operation_id or request.get('courseId')!=course['id']or
       request.get('lessonId')!=lesson or request.get('language')!=task['inputs']['moocContext']['language']or
       course['createdBy']!=task['createdBy']or state['tasks'][task['id']]['createdBy']!=task['createdBy']):
        raise ValueError('Quality material request is not the exact live owner/task/operation/lesson.')
    from .mooc_qualified_revision_assets import _actual_component_operation_context
    operation,_=_actual_component_operation_context(course,task,{'actualOperationId':operation_id,'lessonId':lesson,
        'actualAfterJointVersion':request['actualCurrentAcceptedJoint'],
        'actualOriginalBeforeSnapshot':request['actualOriginalBeforeSnapshot']['path']})
    source_request=_bound(request,Path(operation['directory'])/'request.json')
    before_file=_bound(request,operation['beforeSnapshot']);before=_read(before_file)
    if(request['actualOriginalOwnerRequest']!=_stamp(source_request)or
       request['actualOriginalBeforeSnapshot']!=_stamp(before_file)or
       request['actualBaseTaskId']!=task['baseTaskId']or before['lessons'][lesson]['taskId']!=task['baseTaskId']):
        raise ValueError('The independent QC request changes or misidentifies the original owner request/before.')
    current=_bound(request,root/'s1/mooc/joint-plan.json');owner_joint=_bound(request,root/'s1/mooc/joint-override.json')
    if request['actualCurrentAcceptedJoint']!=_stamp(current)or request['actualOwnerAfterJoint']!=_stamp(owner_joint):
        raise ValueError('The actual independently repaired/current or original owner-after joint changed.')
    accepted_input=_bound(request,root/'s1/mooc/independent-joint-review/accepted-input.json')
    accepted=_read(_bound(request,root/'s1/mooc/independent-joint-review/accepted-review.json'))
    if _read(accepted_input)!=_read(current)or accepted.get('issues')!=[]or accepted.get('independentModelReviewPerformed')is not True:
        raise ValueError('The actual repaired joint has not completed its real current independent pre-render review.')
    identity=request['actualIndependentQualityIssueIdentity']
    verified=_verified_review_source(identity['route'],identity,require_root=True)
    issue_review=_read(verified['sourceVersions']['answer']['path'])['review']
    history=_read(_bound(request,request['actualIndependentQualityRepairHistory']['path']))
    page=request['page'];edits=request['actualSentenceEdits']
    if len(edits)!=1 or len({row['id']for row in edits})!=len(edits):
        raise ValueError('The actual native-segment QC material protocol needs exactly one explicit quality sentence.')
    original_page=next(p for p in _read(owner_joint)['pages']if p['page_id']==page)
    repaired_page=next(p for p in _read(current)['pages']if p['page_id']==page)
    if repaired_page['visualKind']!='static':raise ValueError('This explicit first QC material type requires an actual static page.')
    original={s['id']:s for s in original_page['sentences']};repaired={s['id']:s for s in repaired_page['sentences']}
    actual_edits=[{'id':sid,'oldText':original[sid]['text'],'text':repaired[sid]['text']}for sid in original if original[sid]['text']!=repaired[sid]['text']]
    if actual_edits!=edits:raise ValueError('The true original-owner/current QC sentence difference differs from the exact request.')
    _validate_original_quality_native(request,Path(root).parent/task['baseTaskId'],request['language'],page)
    for edit in edits:
        if not any(row.get('page')==page and edit['id']in row.get('location','')and row.get('currentQuote')==edit['oldText']
                   for row in issue_review.get('issues',[])):
            raise ValueError('An actual quality sentence lacks the matching genuine independent issue/source quote.')
        if not any(next((s['text']for p in row.get('before',{}).get('pages',[])for s in p['sentences']if s['id']==edit['id']),None)==edit['oldText']and
                   next((s['text']for p in row.get('after',{}).get('pages',[])for s in p['sentences']if s['id']==edit['id']),None)==edit['text']for row in history):
            raise ValueError('The actual pre-render repair history does not contain this exact quality correction.')
    for name,version in request['actualSourceFileVersions'].items():
        if _stamp(name)!=version:raise ValueError('A current quality-request input/source file changed.')
    return repaired_page


def materialize_quality_speech(runner,task,root,request,progress=None,recovery=None):
    """Execute the existing real sentence TTS/page ASR; preserve all other original PCM."""
    root=Path(root).resolve();page=validate_quality_material_request(runner,task,root,request)
    code=request['language'];base=root.parent/task['baseTaskId'];paths=selected_speech_paths(base,code)
    before=_read(_bound(request,base/'s1/mooc/joint-plan.json'));after=copy.deepcopy(before)
    target=next(p for p in after['pages']if p['page_id']==page['page_id'])
    edits=request['actualSentenceEdits'];by_id={row['id']:row for row in edits}
    for sentence in target['sentences']:
        if sentence['id']in by_id:
            edit=by_id[sentence['id']]
            if sentence['text']!=edit['oldText']:raise ValueError('The actual original before WAV text differs from this QC old sentence.')
            sentence['text']=edit['text']
    target['script_text']=''.join(s['text']for s in target['sentences'])
    if [(s['id'],s['text'])for s in target['sentences']]!=[(s['id'],s['text'])for s in page['sentences']]:
        raise ValueError('The requested real quality speech is not the current complete canonical page.')
    after['contentRevision']=before.get('contentRevision',0)+1
    reference=_bound(request,request['actualReferenceAudio']['path']);original=_bound(request,request['actualOriginalReferenceAudio']['path'])
    if not reference.is_relative_to(root/'references')or not original.is_relative_to(base/'references')or not _same(reference,original):
        raise ValueError('The current real quality speaker reference differs from the accepted direct before.')
    options=copy.deepcopy(request['actualTranscriptionOptions']);raw=_read(_bound(request,request['actualOriginalRawWords']['path']))
    actual_fixed=_read(_bound(request,raw['fixedAsrPolicy']))
    if(raw.get('method')!='independent actual full-page turbo ASR under the fixed per-page policy'or
       options!={'initial_prompt':raw['prompt'],'condition_on_previous_text':False,'vad_filter':raw['vad_filter']}or
       actual_fixed['pages'][str(page['page_id'])]['vad_filter']!=raw['vad_filter']or
       actual_fixed['conditionOnPreviousText']is not False or actual_fixed['model']!=os.environ.get('SMARTCOURSE_WHISPER_MODEL_PATH')or
       actual_fixed['device']!=os.environ.get('SMARTCOURSE_WHISPER_DEVICE')or
       actual_fixed['computeType']!=os.environ.get('SMARTCOURSE_WHISPER_COMPUTE_TYPE')or
       options['vad_filter']is not False):
        raise ValueError('Quality speech must retain the actual original full-page ASR input policy.')
    speed_source=request['actualNativeSpeedSource'];actual_speed=_read(_bound(request,speed_source['record']))
    for key in speed_source['fieldPath']:actual_speed=actual_speed[key]
    if isinstance(actual_speed,bool)or not isinstance(actual_speed,(int,float))or not math.isfinite(actual_speed)or actual_speed!=request['actualNativeSpeed']:
        raise ValueError('The explicitly selected new-QC-utterance synthesis parameter is not bound to its actual earlier-call source.')
    folder=root/'runtime'/code/('s3_output-qc-material-'+request['actualOperationId']+'-page-'+str(page['page_id']).zfill(3))
    recovery_info=None
    if recovery is not None:
        from .mooc_actual_quality_recovery import prepare_existing_asr_recovery
        recovery_info=prepare_existing_asr_recovery(runner,task,root,code,request,recovery,folder,before,after)
        folder=Path(recovery_info['outputDirectory']).resolve()
    from .config import configured_persistent_storage_root
    persistent=configured_persistent_storage_root()
    if not folder.resolve().is_relative_to(persistent)or not Path(os.environ['SMARTCOURSE_WHISPER_MODEL_PATH']).resolve().is_relative_to(persistent):
        raise ValueError('Necessary quality material/model storage is outside the confirmed persistent root.')
    report_file=folder/'sentence-revision-report.json';receipt_file=folder/'actual-qc-page-speech-material.json'
    if receipt_file.exists():
        saved=_read(receipt_file)
        if saved['actualQualityRequest']!=request:raise ValueError('The existing actual QC material has another immutable request.')
        for name,version in saved['actualSourceFileVersions'].items():
            if _stamp(name)!=version:raise ValueError('An existing actual QC speech material changed.')
        return saved
    call_file=root/'s1/mooc/independent-qc-materialization'/('page-'+str(page['page_id']).zfill(3))/('actual-speech-call-input-recovered-source-002.json'if recovery_info else'actual-speech-call-input.json')
    call={'actualQualityRequest':request,'actualIntermediateMaterialBefore':before,'actualIntermediateMaterialAfter':after,
        'actualOutputDirectory':str(folder),'actualTranscriptionOptions':options,'actualNativeSpeed':actual_speed,
        'actualNativeSpeedSelectionScope':copy.deepcopy(request['actualNativeSpeedSelectionScope']),
        'actualReferenceAudio':_stamp(reference),'actualNotSelectedAsCourseOutput':True}
    if recovery_info is not None:call['actualExistingProducedSpeechAndIndependentAsrRecovery']=recovery_info
    if call_file.exists():
        if _read(call_file)!=call:raise ValueError('An original actual QC speech call has different inputs; preserve it.')
    else:write_json(call_file,call)
    if folder.exists():
        if not report_file.is_file():raise ValueError('Retain the incomplete actual QC voice output with no completed report.')
        report=_read(report_file)
        if(report.get('status')!='candidate_ready_for_independent_scope_review'or report.get('requestedEdits')!=edits or
           Path(report['baseDirectory']).resolve()!=paths['directory']or report['nativeSynthesisSpeed']!=actual_speed):
            raise ValueError('Retain the partial/failed QC voice attempt; do not repeat its real model calls implicitly.')
    else:
        TTSAgent,*_=runner._agent_modules();agent=TTSAgent(workspace_root=str(root/'runtime'),speaker_prompt=str(reference),tts_speed=1.0,silence_sec=0)
        from s3_tts_agent import FasterWhisperAligner
        agent.aligner=FasterWhisperAligner()
        if progress:progress(0,1,page['page_id'],('复用本请求已生成WAV和实际独立词时完成恢复包装，不新增模型调用'if recovery_info else'依据独立质量修订实际生成必要新句声音与页词时'))
        report=agent.revise_sentences(paths,before,after,edits,folder,native_speed=float(actual_speed),transcription_options=options,
            reuse_produced_revision=(recovery_info['reuseProducedRevision']if recovery_info else None))
    if(report.get('status')!='candidate_ready_for_independent_scope_review'or report.get('requestedEdits')!=edits or
       report.get('newTtsSentenceCalls')!=(0 if recovery_info else len(edits))or report.get('newPageAsrCalls')!=(0 if recovery_info else 1)or
       report.get('fullPcmEqualsActualPageConcatenation')is not True):
        raise ValueError('The real quality TTS/page-ASR production did not complete its exact requested scope.')
    pid=page['page_id'];sid=edits[0]['id'];original_page=next(p for p in before['pages']if p['page_id']==pid)
    from .mooc_alignment import measured_word_alignment
    from .mooc_spoken import canonical_spoken
    from difflib import SequenceMatcher
    import re
    actual_alignment=_read(folder/f'page_{pid:03d}-actual-alignment.json')
    actual_page_wave=folder/'segments'/f'page_{pid:03d}.wav'
    actual_page_pcm,actual_rate=_pcm(actual_page_wave)
    measured=measured_word_alignment(page,actual_page_wave,len(actual_page_pcm)/2/actual_rate)
    for key in ['coverage','recognizedPrecision','sentences','words','sourceNumbers','recognizedNumbers']:
        if measured[key]!=actual_alignment[key]:raise ValueError('Saved QC ASR measurements differ from the actual current raw/WAV.')
    if(actual_alignment['coverage']<.97or actual_alignment['recognizedPrecision']<.95or
       actual_alignment.get('language')!='zh'or actual_alignment.get('languageProbability',0)<.8or
       actual_alignment.get('languageMode')!='auto_detected_from_actual_audio'or actual_alignment.get('audioVersionValidated')is not True):
        raise ValueError('The actual QC page ASR coverage/precision/language/source version did not meet the original standard.')
    actual_sentence=next(row for row in actual_alignment['sentences']if row['id']==sid)
    position=next(i for i,row in enumerate(actual_alignment['sentences'])if row['id']==sid)
    first_complete=(actual_alignment['sentences'][position-1]['lastWord']+1 if position else 0)
    last_complete=(actual_alignment['sentences'][position+1]['firstWord']-1 if position+1<len(actual_alignment['sentences'])else len(actual_alignment['words'])-1)
    complete_recognized=''.join(word['text']for word in actual_alignment['words'][first_complete:last_complete+1])
    expected_spoken=canonical_spoken(edits[0]['text']);recognized_spoken=canonical_spoken(complete_recognized)
    matches=sum(row.size for row in SequenceMatcher(None,expected_spoken['text'],recognized_spoken['text'],autojunk=False).get_matching_blocks())
    coverage=matches/max(1,len(expected_spoken['text']));precision=matches/max(1,len(recognized_spoken['text']))
    expected_numbers=[row['value']for row in expected_spoken['numbers']];actual_numbers=[row['value']for row in recognized_spoken['numbers']]
    expected_symbols=re.findall(r'[a-zŷ]+|[+\-*/×÷=^]',expected_spoken['text'])
    actual_symbols=re.findall(r'[a-zŷ]+|[+\-*/×÷=^]',recognized_spoken['text'])
    changed_pcm,changed_rate=_pcm(folder/'sentence-audio'/(sid+'.wav'))
    actual_seconds=len(changed_pcm)/2/changed_rate
    actual_rate_character_count=sum(character.isalnum()for character in unicodedata.normalize('NFKC',edits[0]['text']))
    actual_rate_chars=actual_rate_character_count/actual_seconds
    if coverage<.95or precision<.95or expected_numbers!=actual_numbers or expected_symbols!=actual_symbols or not 2.5<=actual_rate_chars<=6.5:
        raise ValueError('The real new QC sentence ASR/number/symbol/rate conditions fail the unchanged original standard.')
    new_voice_checks={'sentenceId':sid,'actualRecognizedText':complete_recognized,'coverage':coverage,
        'actualCoreMatchedSpanUnchanged':actual_sentence,'actualCompleteNeighborBoundedRawWordRange':[first_complete,last_complete],
        'precision':precision,'expectedNumbers':expected_numbers,'actualNumbers':actual_numbers,
        'expectedSymbolSequence':expected_symbols,'actualSymbolSequence':actual_symbols,
        'actualCharactersPerSecond':actual_rate_chars,'actualRateCharacterCount':actual_rate_character_count,
        'actualRateDefinition':'NFKC original sentence isalnum character count / actual PCM seconds, identical to TTSAgent.revise_sentences',
        'actualWaveSeconds':actual_seconds,
        'actualOriginalAsrOptionsRetained':options,'actualSourceAlignment':str(folder/f'page_{pid:03d}-actual-alignment.json'),
        'actualNativeSpeedSelectionScope':copy.deepcopy(request['actualNativeSpeedSelectionScope']),
        'actualNewWholeCourseAsrOrFinalQaClaimed':False}
    write_json(folder/'actual-new-quality-sentence-voice-measurements.json',new_voice_checks)
    offset=0;relations=[]
    for sentence in original_page['sentences']:
        old_clip=paths['directory']/'sentence-audio'/(sentence['id']+'.wav');new_clip=folder/'sentence-audio'/(sentence['id']+'.wav')
        pcm,rate=_pcm(old_clip);new_pcm,new_rate=_pcm(new_clip)
        if rate!=24000or new_rate!=rate:raise ValueError('Original/current quality PCM sample rates differ.')
        if sentence['id']==sid:old_start,old_end,new_count=offset,offset+len(pcm)//2,len(new_pcm)//2
        elif pcm!=new_pcm or old_clip.stat().st_mtime_ns!=new_clip.stat().st_mtime_ns:
            raise ValueError('An unchanged actual quality-page utterance changed PCM or original modification time.')
        else:relations.append({'id':sentence['id'],'actualOriginal':_stamp(old_clip),'actualCurrent':_stamp(new_clip),'actualPcmDirectBytesAndNsEqual':True})
        offset+=len(pcm)//2
    wave_path=folder/'segments'/f'page_{pid:03d}.wav';old_wave=paths['directory']/'segments'/wave_path.name
    old_pcm,rate=_pcm(old_wave);new_pcm,_=_pcm(wave_path);new_sentence=folder/'sentence-audio'/(sid+'.wav');piece,_=_pcm(new_sentence)
    if new_pcm!=old_pcm[:old_start*2]+piece+old_pcm[old_end*2:]:raise ValueError('The actual quality page is not exact original prefix/new PCM/original suffix.')
    versions={**request['actualSourceFileVersions'],**(recovery_info['actualSourceFileVersions']if recovery_info else{}),str(call_file):_stamp(call_file)}
    for path in folder.rglob('*'):
        if path.is_file():versions[str(path.resolve())]=_stamp(path)
    result={'protocol':PROTOCOL,'actualStatus':'actual_qc_page_speech_ready_pending_independent_review',
        'actualCurrentTaskId':task['id'],'actualOperationId':request['actualOperationId'],'language':code,'page':pid,'sentenceId':sid,
        'actualQualityRequest':copy.deepcopy(request),'actualCurrentMaterialPage':copy.deepcopy(page),
        'actualBeforePageWave':_stamp(old_wave),'actualAfterPageWave':_stamp(wave_path),
        'actualNativeSpeedSelectionScope':copy.deepcopy(request['actualNativeSpeedSelectionScope']),
        'actualOldSentenceWave':_stamp(paths['directory']/'sentence-audio'/(sid+'.wav')),'actualNewSentenceWave':_stamp(new_sentence),
        'actualSourceSampleRate':rate,'actualOldStartSample':old_start,'actualOldEndSample':old_end,
        'actualNewStartSample':old_start,'actualNewEndSample':old_start+new_count,
        'actualBeforePageSamples':len(old_pcm)//2,'actualAfterPageSamples':len(new_pcm)//2,
        'actualVoiceRevisionReport':_stamp(report_file),'actualRawWords':_stamp(wave_path.with_suffix('.words.json')),
        'actualPageTiming':_stamp(wave_path.with_suffix('.timing.json')),'actualUnchangedSentencePcmRelations':relations,
        'actualActualNewTtsCalls':report['newTtsSentenceCalls']+(recovery_info['priorActualTtsCalls']if recovery_info else 0),
        'actualActualNewPageAsrCalls':report['newPageAsrCalls']+(recovery_info['priorActualPageAsrCalls']if recovery_info else 0),
        'actualIndependentSentenceAsrCalls':(recovery_info['independentSentenceAsrCalls']if recovery_info else 0),
        'actualNewCallsDuringThisRecovery':{'TTS':report['newTtsSentenceCalls'],'pageASR':report['newPageAsrCalls']},
        'actualExistingOutputRecovery':recovery_info,
        'actualNewSentenceVoiceMeasurements':new_voice_checks,
        'actualOriginalNativeVideo':request['actualOriginalNativeVideo'],'actualOriginalNativeAudioSnapshot':request['actualOriginalNativeAudioSnapshot'],
        'actualOriginalNativeInputRecord':request['actualOriginalNativeInputRecord'],'actualOriginalNormalizationRecord':request['actualOriginalNormalizationRecord'],
        'actualOriginalNativeGenerationRecord':request['actualOriginalNativeGenerationRecord'],
        'actualReferenceImage':request['actualReferenceImage'],'actualExpectedAvatarConfiguration':request['actualExpectedAvatarConfiguration'],
        'actualSourceFileVersions':versions,'actualNoTaskOutputsOrSelectedManifestOrFinalQaWritten':True}
    write_json(receipt_file,result)
    return result


def validate_quality_component_source(runner,task,root,path):
    """Validate a physically complete same-task QC source without selecting it as a lecture."""
    root=Path(root).resolve();path=Path(path).resolve()
    if not path.is_relative_to(root/'s1/mooc/independent-qc-materialization')or not path.is_file():
        raise ValueError('An actual fresh quality source receipt is absent or outside this task.')
    source=_read(path)
    if(source.get('protocol')!=PROTOCOL or source.get('actualStatus')!='actual_quality_component_source_ready_pending_independent_source_review'or
       source.get('actualCurrentTaskId')!=task['id']or source.get('actualOperationId')!=task['inputs']['actualMoocOperationId']):
        raise ValueError('The actual fresh quality source receipt belongs to another operation or is incomplete.')
    page=validate_quality_material_request(runner,task,root,source['actualQualityRequest'])
    speech=source['actualSpeechMaterial'];avatar=source['actualAvatarMaterial']
    if page!=source['actualCurrentMaterialPage']or speech['actualCurrentMaterialPage']!=page:
        raise ValueError('The physically complete QC material does not match the current full canonical page.')
    for name,version in source['actualSourceFileVersions'].items():
        if _stamp(name)!=version:raise ValueError('A physically materialized QC dependency changed: '+name)
    if(avatar['actualNativeAudioDriveScope']!='qualified_composite_native_page'or
       avatar['actualNormalizedPageAudio']!=speech['actualAfterPageWave']or
       avatar['actualNewNativeDriver']!=speech['actualNewSentenceWave']or
       avatar.get('actualActualNewNativeCalls')!=1):
        raise ValueError('The actual quality avatar is not bound to the real new utterance and exact current page PCM.')
    return source


def materialize_quality_component_source(runner,task,root,joint,spec,progress=None):
    """Acquire necessary real material inside this worker, then expose its actual source versions."""
    from .mooc_actual_quality_avatar import materialize_quality_avatar
    root=Path(root).resolve();request_file,request=prepare_quality_material_request(runner,task,root,joint,spec)
    output=request_file.parent/'actual-materialized-quality-component-source.json'
    if output.exists():return output,validate_quality_component_source(runner,task,root,output)
    with runner.resources.acquire_media('speech'):
        speech=materialize_quality_speech(runner,task,root,request,progress,recovery=spec.get('actualExistingSpeechRecovery'))
    with runner.resources.acquire_media('avatar'):
        avatar=materialize_quality_avatar(runner,task,root,request['language'],request,speech,progress,
            existing_native=spec.get('actualExistingNativePostprocessing'))
    avatar_file=request_file.parent/'actual-materialized-avatar-return.json'
    if avatar_file.exists():
        if _read(avatar_file)!=avatar:raise ValueError('The prior actual QC avatar return belongs to another input.')
    else:write_json(avatar_file,avatar)
    speech_file=Path(speech['actualAfterPageWave']['path']).parents[1]/'actual-qc-page-speech-material.json'
    versions={**speech['actualSourceFileVersions'],**avatar['actualSourceFileVersions'],
        str(request_file):_stamp(request_file),str(speech_file):_stamp(speech_file),str(avatar_file):_stamp(avatar_file)}
    result={'protocol':PROTOCOL,'actualStatus':'actual_quality_component_source_ready_pending_independent_source_review',
        'actualCurrentTaskId':task['id'],'actualOperationId':request['actualOperationId'],'actualLanguage':request['language'],
        'page':request['page'],'actualQualityRequest':request,'actualCurrentMaterialPage':speech['actualCurrentMaterialPage'],
        'actualSpeechMaterial':speech,'actualAvatarMaterial':avatar,'actualSourceFileVersions':versions,
        'actualGenerationCallCounts':{'TTS':speech['actualActualNewTtsCalls'],'pageASR':speech['actualActualNewPageAsrCalls'],
            'independentSentenceASR':speech['actualIndependentSentenceAsrCalls'],
            'FlashHeadLiteNative':avatar['actualActualNewNativeCalls']},
        'actualNoSelectedMediaStageOutputTaskStatusOrQ21Written':True}
    write_json(output,result)
    return output,validate_quality_component_source(runner,task,root,output)


def quality_component_source_paths(runner,task,root,item,code):
    """Explicit fresh-material lookup; a material receipt is never an invented selected manifest."""
    marker=item.get('actualTaskOwnedQualityMaterialReceipt')
    if marker is None:return None
    state=_read(Path(runner.settings.data_root)/'state.json');source_task=state['tasks'][item['actualSourceTaskId']]
    source_root=Path(runner.settings.artifact_root)/'tasks'/source_task['id']
    if(source_task['createdBy']!=task['createdBy']or source_task['inputs'].get('moocCourseId')!=task['inputs']['moocCourseId']or
       source_task['inputs'].get('moocLessonId')!=task['inputs']['moocLessonId']):
        raise ValueError('The explicit real QC material belongs to another actual owner/course/lesson.')
    source=validate_quality_component_source(runner,source_task,source_root,marker)
    if item['page']!=source['page']or code!=source['actualLanguage']:
        raise ValueError('The explicitly selected fresh quality source identifies another task/page/language.')
    speech=source['actualSpeechMaterial'];directory=Path(speech['actualAfterPageWave']['path']).parents[1]
    expected={'actualSourceWave':speech['actualAfterPageWave']['path'],'actualSourceRawWordRecord':speech['actualRawWords']['path'],
        'actualSourcePageTiming':speech['actualPageTiming']['path'],
        'actualSourceNormalizedAvatar':source['actualAvatarMaterial']['actualNormalizedPageVideo']['path']}
    for name,path in expected.items():
        if Path(item[name]).resolve()!=Path(path).resolve():raise ValueError('A fresh quality source role has been reassigned.')
    return {'directory':directory,'selection':Path(marker).resolve(),'timeline':directory/'timeline.json',
        'audio':directory/'full_audio.wav','words':directory/'words.json','subtitles':directory/'subtitles.srt',
        'actualMaterialReceipt':Path(marker).resolve(),'actualMaterial':source,
        'actualLookupScope':'actual_quality_material_package_not_selected_lecture_manifest'}
