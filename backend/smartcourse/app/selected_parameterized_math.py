"""Adapt the actual parameterized result schema without changing its original records."""
from pathlib import Path
import json
from .config import configured_persistent_storage_root
def selected_parameterized_math(root,code,page,item,selection,paths):
    quality=_selected_owned_quality_math(root,code,page,item,selection,paths)
    if quality is not None:return quality
    math=selection['math'];unit=page['unitId']
    if math.get('independentAcceptance')!='passed':raise ValueError('Actual mathematical subcheck is not accepted.')
    path=Path(math['selectedFinalRenders'][unit]);value=json.loads(path.read_text())
    if value.get('revision')=='L02-selected-template-revision-01':
        from .selected_l02_template_math import select_l02_template_math
        return select_l02_template_math(root,code,page,item,selection,paths,path,value)
    review=Path(math['independentChecks'][unit]);judgment=json.loads(review.read_text())
    author=value['actualAuthorAgent'];reviewer=judgment['actualIndependentReviewer']
    if author!=judgment['actualMathematicalAuthor'] or reviewer==author or reviewer not in {'/root','/root/codex_ppt_slide_03'}:
        raise ValueError('The declared actual mathematical author/reviewer identities are inconsistent.')
    if reviewer!=math['actualIndependentReviewers'][unit] or judgment.get('issues') or not str(judgment.get('status','')).startswith('passed'):
        raise ValueError('Actual current mathematical review has unresolved issues or another reviewer.')
    if Path(judgment['actualVideo']).resolve()!=Path(value['video']).resolve():raise ValueError('Actual review belongs to another video.')
    if Path(value['sourceAudio']).resolve()!=Path(item['wav_path']).resolve() or Path(value['sourceWords']).resolve()!=Path(item['wav_path']).with_suffix('.words.json').resolve():
        raise ValueError('Actual mathematical audio/word version differs.')
    if abs(value['actualAudioSeconds']-item['duration'])>1e-6 or value['actualWidth']!=1920 or value['actualHeight']!=1080 or value['actualFps']!='30/1':
        raise ValueError('Actual mathematical media specification differs.')
    frames_record=Path(value['stateFrames']);raw_frames=json.loads(frames_record.read_text())
    frames=[{'name':f['state'],'time':f['localSeconds'],'path':f['actualImagePath'],'image':f['actualImagePath'],'actualFrame':f['frame']}for f in raw_frames]
    required=[path,review,Path(value['source']),Path(value['input']),Path(value['timing']),Path(value['renderEvents']),Path(value['video']),Path(value['keyframe']),frames_record,Path(value['sourceAudio']),Path(value['sourceWords']),Path(value['sourceBackground'])]
    persistent=configured_persistent_storage_root()
    if any(not p.is_file() or not p.resolve().is_relative_to(persistent)for p in required):raise ValueError('Actual mathematical source is absent or outside persistent storage.')
    timing=json.loads(Path(value['timing']).read_text())
    if value['actualDecodedFrameCount']!=timing['targetFrameCount'] or value['targetGlobalStartFrame']!=timing['targetGlobalStartFrame'] or value['targetGlobalEndFrameExclusive']!=timing['targetGlobalEndFrameExclusive']:
        raise ValueError('Actual mathematical frame-clock records disagree.')
    return {**value,'actualInputSchema':'parameterized-current-codex-math-v1','scene':value['input'],
      'frames':frames,'frameManifest':str(frames_record),'renderedTiming':value['renderEvents'],
      'sourceWordTimings':value['sourceWords'],'sourcePptBackground':value['sourceBackground'],
      'review':str(review),'selectedMediaResult':str(path),'selectedMediaManifest':str(paths['selection']),
      'artifactVersions':{str(p):{'bytes':p.stat().st_size,'modifiedNs':p.stat().st_mtime_ns}for p in required},
      'actualComposerAdapter':'Explicit parameterized result field mapping; original author/review/timing records unchanged.'}


def _reviewed_owned_quality_context(root,code,selection,paths):
    """Read only the exact owned quality version approved by the real Root transport."""
    from .mooc_media import _stamp
    from .authoring_gateway import _verified_review_source
    from .mooc_execution_scope import course_lesson_ids
    from .selected_native_components import global_pcm_frame_clock
    from .mooc_native_editable_versions import consumed_native_format_version
    native_format=consumed_native_format_version(root,code,selection,paths)
    if native_format is not None:
        selection=native_format['originalSelection']
    root=Path(root).resolve();composition=selection.get('composition',{})
    tag=composition.get('actualQualityRevision');math=selection.get('math',{})
    has_new_marker=('actualReviewedQualityReceipt'in math or 'actualQualityMathematicalSelectionStillPending'in selection or 'actualQualitySourceReceipt'in composition)
    historical_tags={None,'two-clarity-sentences-v1','explicit-latin-glyph-v1','definition-letter-name-v1','actual-object-delay-version03'}
    if tag!='actual_final_signal_sync_refinement_20261203_v1':
        if has_new_marker or not isinstance(tag,(str,type(None)))or tag not in historical_tags:
            raise ValueError('Unknown quality receipt/revision marker; legacy source reuse is forbidden.')
        return None
    if not isinstance(math.get('actualReviewedQualityReceipt'),str)or not math['actualReviewedQualityReceipt']:
        raise ValueError('This current quality revision requires its exact actual Root receipt.')
    receipt_file=Path(selection['math']['actualReviewedQualityReceipt']).resolve()
    if not receipt_file.is_relative_to(root):raise ValueError('Quality receipt belongs to another task.')
    if not receipt_file.is_file():raise ValueError('The actual approved quality receipt is missing; pending preparation is not selected.')
    receipt=json.loads(receipt_file.read_text())
    prepared_file=Path(receipt['actualPreparedReceipt']).resolve()
    if not prepared_file.is_relative_to(root)or receipt.get('mode')!='selected_actual_owned_quality_candidate':
        raise ValueError('The prepared quality receipt is not selected for this exact task.')
    prepared=json.loads(prepared_file.read_text());identity=receipt['actualRootReviewIdentity']
    reviewed=_verified_review_source(identity['route'],identity,require_root=True)
    answer=json.loads(Path(reviewed['sourceVersions']['answer']['path']).read_text())['review']
    if(answer.get('actualQualityTarget')!=prepared['actualQualityTarget']or
       answer.get('actualPreparedReceiptVersion')!=_stamp(prepared_file)or
       answer.get('actualReviewedFileVersions')!=prepared['actualFileVersions']or
       answer.get('actualQualitySelectionApproved')is not True or
       answer.get('actualFinalAcceptanceGranted')is not False or answer.get('Q21Changed')is not False or
       answer.get('issues')!=[]or answer.get('uncertainties')!=[]):
        raise ValueError('The actual Root response does not approve this exact pending quality selection.')
    expected_units={'L01':{'L01-U02','L01-U06'},'L02':{'L02-U04','L02-U06'}}[prepared['actualQualityTarget']['lessonId']]
    if set(prepared['actualMathematicalUnits'])!=expected_units:
        raise ValueError('The quality receipt does not explicitly cover both actual mathematical units of this lesson.')
    if selection['math'].get('resultSchema')!='parameterized-current-codex-math-v1' or selection['math'].get('independentAcceptance')!='passed':
        raise ValueError('The exact mathematical quality selection is not explicitly accepted in its limited source scope.')
    for unit,mapping in prepared['actualMathematicalUnits'].items():
        result=json.loads(Path(mapping['actualNormalizedResult']).read_text())
        if(selection['math']['selectedFinalRenders'].get(unit)!=mapping['actualNormalizedResult']or
           selection['math']['selectedFinalKeyframes'].get(unit)!=result['keyframe']or
           selection['math']['independentChecks'].get(unit)!=str(receipt_file)):
            raise ValueError('Explicit mathematical pointers differ from their actual reviewed quality receipt.')
    persistent=configured_persistent_storage_root()
    actual_store=Path(prepared['actualStorePath']).resolve()
    if actual_store!=(persistent/'smartcourse/reports/mooc-20261125/app-data/state.json').resolve():
        raise ValueError('Quality selection belongs to another actual store.')
    state=json.loads(actual_store.read_text());task=state['tasks'][root.name]
    course=state['moocCourses'][task['inputs']['moocCourseId']];target=prepared['actualQualityTarget']
    if(task['createdBy']!=course['createdBy']or target['courseId']!=course['id']or target['taskId']!=root.name or
       target['lessonId']!=task['inputs']['moocLessonId']or target['language']!=code or
       list(course_lesson_ids(course))!=['L01','L02']or
       root!=(persistent/'smartcourse/reports/mooc-20261125/artifacts/tasks'/task['id']).resolve()):
        raise ValueError('The actual quality owner, task, language or two-lecture scope differs.')
    joint_file=root/'s1/mooc/joint-plan.json';joint=json.loads(joint_file.read_text())
    if target['contentRevision']!=joint['contentRevision']or prepared['actualCanonicalJointVersion']!=_stamp(joint_file):
        raise ValueError('The approved mathematical quality belongs to another canonical version.')
    for name,version in prepared['actualFileVersions'].items():
        path=Path(name).resolve()
        if not path.is_relative_to(persistent)or not path.is_file()or _stamp(path)!=version:
            raise ValueError('A real approved quality source is absent or changed: '+str(path))
    video=Path(prepared['actualComposition']['video']).resolve();manifest=Path(prepared['actualComposition']['manifest']).resolve()
    ppt=Path(prepared['actualComposition']['ppt']).resolve()
    if any(not p.is_relative_to(root)for p in[video,manifest,ppt]):raise ValueError('Quality outputs are not owned by this task.')
    if(composition.get('actualSelectedOutput')!=str(video)or composition.get('actualManifest')!=str(manifest)or
       selection['ppt'].get('actualSourcePptx')!=str(ppt)or
       target['videoVersion']!=_stamp(video)or target['pptVersion']!=_stamp(ppt)):
        raise ValueError('The active quality video, manifest or PPT differs from the actual reviewed version.')
    current_output=(native_format['actualOriginalS5Output'] if native_format is not None else task['outputs']['s5'])['languages'][code]
    def owned_url(path):return '/artifacts/'+str(path.relative_to(persistent/'smartcourse/reports/mooc-20261125/artifacts'))
    if current_output['video']!=owned_url(video)or current_output['coursePptx']!=owned_url(ppt)or current_output['moocManifest']!=owned_url(manifest):
        raise ValueError('Normal outputs and explicit selected quality refer to different versions.')
    mixed=json.loads(manifest.read_text())
    if Path(mixed['video']).resolve()!=video or mixed['taskId']!=root.name:
        raise ValueError('The actual owned mixed manifest identifies another final video or task.')
    for role in ['audio','timeline','words','subtitles']:
        if prepared['actualSpeechFileVersions'][role]!=_stamp(paths[role]):
            raise ValueError('Quality selection changed the explicitly retained actual speech source.')
    clock=global_pcm_frame_clock(json.loads(paths['timeline'].read_text()),paths['audio'])
    return prepared,reviewed,clock


def _selected_owned_quality_math(root,code,page,item,selection,paths):
    context=_reviewed_owned_quality_context(root,code,selection,paths)
    if context is None:return None
    prepared,reviewed,clock=context;unit=page['unitId'];units=prepared['actualMathematicalUnits']
    if unit not in units:return None
    from .mooc_media import _stamp
    import wave
    value=json.loads(Path(units[unit]['actualNormalizedResult']).read_text());mapping=units[unit]
    if value['unitId']!=unit:raise ValueError('The owned normalized mathematical result has another unit.')
    actual_input=json.loads(Path(value['input']).read_text())
    key='page'if unit.startswith('L01-')else'canonicalPage'
    retained_hold=mapping.get('actualConsumptionScope')=='retained_renderer_with_exact_PCM_derivative_end_hold'
    if retained_hold:
        _validate_l02_u06_retained_pcm_derivative(root,page,item,value,mapping,clock)
    elif actual_input.get(key)!=page:raise ValueError('The executed input contains another full canonical teaching page.')
    audio=Path(item['wav_path']).resolve();words=audio.with_suffix('.words.json')
    if Path(value['sourceAudio']).resolve()!=audio or Path(value['sourceWords']).resolve()!=words:
        raise ValueError('The mathematical quality source refers to another actual page audio or word record.')
    with wave.open(str(audio))as pcm:seconds=pcm.getnframes()/pcm.getframerate()
    if abs(seconds-item['duration'])>1e-6 or value['actualAudioSeconds']!=seconds:
        raise ValueError('The actual mathematical page PCM duration differs.')
    allocation=next(row for row in clock['pages']if row['page']==page['page_id'])
    if(value['actualDecodedFrameCount']!=allocation['frameCount']or
       value['targetGlobalStartFrame']!=allocation['globalStartFrame']or
       value['targetGlobalEndFrameExclusive']!=allocation['globalEndFrameExclusive']or
       [value['actualWidth'],value['actualHeight'],value['actualFps']]!=[1920,1080,'30/1']):
        raise ValueError('The real mathematical probe or exact current PCM frame allocation differs.')
    executed=json.loads(Path(mapping['actualCurrentDerivedTiming']if retained_hold else mapping['actualExecutedTiming']).read_text());relocated=json.loads(Path(value['timing']).read_text())
    if any(executed[key]!=allocation[source]for key,source in [('targetFrameCount','frameCount'),('targetGlobalStartFrame','globalStartFrame'),('targetGlobalEndFrameExclusive','globalEndFrameExclusive')]):
        raise ValueError('Executed mathematical timing differs from the exact current PCM frame allocation.')
    expected={**executed,'audioSource':str(audio),'wordSource':str(words)}
    if relocated!=expected:raise ValueError('Normalized timing changed fields beyond explicit identical-PCM source relocation.')
    def same(a,b):
        a,b=Path(a),Path(b)
        if a.stat().st_mtime_ns!=b.stat().st_mtime_ns:return False
        with a.open('rb')as x,b.open('rb')as y:
            while True:
                aa,bb=x.read(1048576),y.read(1048576)
                if aa!=bb:return False
                if not aa:return True
    if not same(audio,executed['audioSource'])or not same(words,executed['wordSource']):
        raise ValueError('The relocated actual audio/raw words differ in bytes or ns from their executed sources.')
    before=json.loads(Path(mapping['actualBeforeEvents']).read_text())['events']
    actual_execution=json.loads(Path(value['renderEvents']).read_text())
    actual_count=actual_execution.get('rendererFrameCount',actual_execution.get('actualRendererFrames'))
    expected_renderer=3177 if retained_hold else allocation['frameCount']
    if actual_count!=expected_renderer:raise ValueError('Actual original renderer count differs from its declared rendering/PCM-derivative scope.')
    after=actual_execution['events']
    expected_deltas={'L01-U02':[0,10,5,5,0,0],'L01-U06':[0,0,0,7,0],'L02-U04':[0,0,0,0,10,0],'L02-U06':[0,0,0,0,0,0,0,0,0]}[unit]
    if not len(before)==len(after)==len(expected_deltas)==len(page['actions']):
        raise ValueError('The exact mathematical action count differs from this authorized quality policy.')
    if [row['id']for row in before]!=[a['id']for a in page['actions']]or[row['id']for row in after]!=[a['id']for a in page['actions']]:
        raise ValueError('The quality revision changed the actual action IDs or order.')
    def interval(row):
        return [round(row[key]*30)for key in['actualRenderStart','actualRenderEnd']]if'actualRenderStart'in row else[row[key]for key in['actualRendererStartFrame','actualRendererEndFrame']]
    for a,b,delta in zip(before,after,expected_deltas):
        if interval(b)!=[n+delta for n in interval(a)]:raise ValueError('An actual rendered interval differs from the exact authorized local frame delta.')
    from pptx import Presentation
    deck=Presentation(prepared['actualComposition']['ppt']);pictures=[s for s in deck.slides[page['page_id']-1].shapes if s.name=='MANIM_VIEWPORT_'+unit]
    if(len(pictures)!=1 or pictures[0].image.blob!=Path(value['keyframe']).read_bytes()or
       [pictures[0].left,pictures[0].top,pictures[0].width,pictures[0].height]!=[0,0,deck.slide_width,deck.slide_height]):
        raise ValueError('The current genuine PPT viewport does not contain its actual decoded mathematical keyframe.')
    frames=json.loads(Path(value['stateFrames']).read_text())
    return {**value,'actualInputSchema':'blue-math-parameterized-current-v1'if key=='page'else'parameterized-current-codex-math-v1',
        'scene':value['input'],'frames':[{'name':f['state'],'time':f['localSeconds'],'path':f['actualImagePath'],'image':f['actualImagePath'],'actualFrame':f['frame']}for f in frames],
        'frameManifest':value['stateFrames'],'renderedTiming':value['renderEvents'],'audio':str(audio),'words':str(words),'sourceWordTimings':str(words),'audioDuration':seconds,
        'selectedMediaResult':units[unit]['actualNormalizedResult'],'selectedMediaManifest':str(paths['selection']),
        'review':selection['math']['actualReviewedQualityReceipt'],'actualRootQualitySelectionSource':reviewed,'actualComposerAdapter':'Exact Root-approved owned quality copies, canonical input, original raw word/PCM sources and authorized actual frame deltas; final QA remains separate.',
        'finalWholeLectureSyncAcceptance':'separate_normal_Q13_import_required','teacherAcceptance':'pending_user',
        'artifactVersions':prepared['actualFileVersions']}


def _validate_l02_u06_retained_pcm_derivative(root,page,item,value,mapping,clock):
    """Reuse the real3177-frame renderer and its existing3192-frame end-hold derivative."""
    from copy import deepcopy
    import wave
    if page['unitId']!='L02-U06':raise ValueError('This exact retained renderer/PCM derivative covers only L02-U06.')
    derivative=json.loads(Path(mapping['actualPcmDerivativeResult']).read_text())
    allocation=next(p for p in clock['pages']if p['page']==6)
    if(derivative.get('actualOriginalFrameCount')!=3177 or derivative.get('actualNewFrameCount')!=3192 or
       derivative.get('actualTerminalFrameDelta')!=15 or allocation['frameCount']!=3192 or
       derivative.get('actualGlobalPcmEmbedding')!=allocation or derivative.get('actualNewAudioSeconds')!=item['duration']or
       derivative.get('actualRootManimProgramNewlyExecuted')is not False or
       derivative.get('actualMathematicalDataActionsAndLocalIntervalsUnchanged')is not True or
       derivative.get('actualOriginalTriggerAndRawWordIndicesUnchanged')is not True or
       derivative.get('actualNewCurrentClaritySentenceTriggersAnyMathAction')is not False):
        raise ValueError('The retained original renderer/current CFR/terminal-hold sources differ.')
    command=derivative['actualCommand'];expected_filter='fps=30,tpad=stop_mode=clone:stop_duration=0.500001000,trim=end_frame=3192,setpts=N/(30*TB)'
    if(Path(command[command.index('-i')+1]).resolve()!=Path(mapping['actualOriginalRendererVideoOrigin']).resolve()or command[command.index('-vf')+1]!=expected_filter or command[command.index('-frames:v')+1]!='3192'or
       command[command.index('-fps_mode')+1]!='cfr' or Path(command[-1]).resolve()!=Path(derivative['video']).resolve()):
        raise ValueError('The actual mathematical derivative was not the exact recorded single-playback end hold.')
    before_input=json.loads(Path(value['input']).read_text())['canonicalPage'];expected=deepcopy(before_input);changed='L02-P06-S12'
    old_sentence=next(s for s in expected['sentences']if s['id']==changed)
    new_sentence=next(s for s in page['sentences']if s['id']==changed)
    for field in set(old_sentence)|set(new_sentence):
        if field!='text' and old_sentence.get(field)!=new_sentence.get(field):raise ValueError('Retained mathematical input changed sentence structure.')
    old_sentence['text']=new_sentence['text'];expected['script_text']=''.join(s['text']for s in expected['sentences'])
    if expected!=page or any(a['sentenceId']==changed for a in page['actions']):
        raise ValueError('The current canonical change affects mathematical content/actions or another sentence.')
    original_audio=Path(mapping['actualOriginalPageAudio']);current_audio=Path(item['wav_path'])
    original_timing=json.loads(Path(mapping['actualOriginalPagePcmTiming']).read_text());current_timing=json.loads(Path(mapping['actualCurrentPagePcmTiming']).read_text())
    with wave.open(str(original_audio))as a,wave.open(str(current_audio))as b:
        old_format=(a.getframerate(),a.getnchannels(),a.getsampwidth());new_format=(b.getframerate(),b.getnchannels(),b.getsampwidth())
        old_pcm=a.readframes(a.getnframes());new_pcm=b.readframes(b.getnframes())
    if old_format!=new_format:raise ValueError('Retained/current actual sentence PCM formats differ.')
    unit_bytes=old_format[1]*old_format[2];unchanged=0
    for old in original_timing['sentences']:
        new=next(s for s in current_timing['sentences']if s['id']==old['id'])
        if old['id']==changed:continue
        if old_pcm[old['startSample']*unit_bytes:old['endSample']*unit_bytes]!=new_pcm[new['startSample']*unit_bytes:new['endSample']*unit_bytes]:
            raise ValueError('An unchanged mathematical-page sentence has different actual PCM.')
        unchanged+=1
    if unchanged!=13 or len(page['sentences'])!=14:raise ValueError('The exact retained page does not contain13 unchanged sentences.')
    original_words=json.loads(Path(mapping['actualOriginalPageWords']).read_text())['words']
    current_words=json.loads(current_audio.with_suffix('.words.json').read_text())['words']
    original_events=json.loads(Path(mapping['actualBeforeEvents']).read_text())['events']
    original_word_origin=Path(mapping['actualOriginalWordRecordOrigin']).resolve()
    extra={'actualSourceAsr','actualSourceWordIndex','actualOriginalSourceStart','actualOriginalSourceEnd','actualExactPcmShiftSeconds','actualNewQualifiedSentence'}
    for action in page['actions']:
        if next(s for s in before_input['sentences']if s['id']==action['sentenceId'])!=next(s for s in page['sentences']if s['id']==action['sentenceId']):
            raise ValueError('An actual mathematical action depends on a changed sentence.')
        event=next(e for e in original_events if e['id']==action['id']);first,last=event['sourceWordIndex'],event['sourceWordEndIndex']
        for index in range(first,last+1):
            old,new=original_words[index],current_words[index]
            if(any(new.get(k)!=v for k,v in old.items())or set(new)-set(old)-extra or
               new.get('actualSourceWordIndex')!=index or new.get('actualOriginalSourceStart')!=old['start']or
               new.get('actualOriginalSourceEnd')!=old['end']or new.get('actualExactPcmShiftSeconds')!=0 or
               new.get('actualNewQualifiedSentence')is not False or Path(new['actualSourceAsr']).resolve()!=original_word_origin):
                raise ValueError('A retained mathematical trigger changed its original raw word, index, probability or timing.')
    if value.get('actualOriginalRendererFrameCount')!=3177 or value.get('actualTerminalHoldFrames')!=15 or value.get('actualManimRendererReexecuted')is not False:
        raise ValueError('Current CFR frames were incorrectly declared as a new renderer execution.')


def selected_owned_quality_final_video(root,code):
    from .selected_media import selected_speech_paths
    paths=selected_speech_paths(root,code);selection=json.loads(paths['selection'].read_text())
    from .mooc_native_editable_versions import consumed_native_format_version
    native_format=consumed_native_format_version(root,code,selection,paths)
    if native_format is not None:
        return Path(native_format['composition']['video']).resolve()
    context=_reviewed_owned_quality_context(root,code,selection,paths)
    return Path(context[0]['actualComposition']['video']).resolve()if context is not None else None
