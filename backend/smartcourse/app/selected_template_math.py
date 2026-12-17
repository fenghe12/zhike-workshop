"""Explicit adapter for actual new-template math using retained independent decisions."""
from pathlib import Path
import json
from .config import configured_persistent_storage_root
import wave

def select_template_math(root, code, page, item, selection, result_file, value):
    root=Path(root);result_file=Path(result_file);unit=page['unitId']
    if value.get('revision')=='selected-template-version03-actual-object-signal-delays':
        return select_actual_object_delay_quality(root,code,page,item,selection,result_file,value)
    if value.get('revision')=='selected-template-version02-three-measured-sync-corrections':
        return select_measured_three_cue_correction(root,code,page,item,selection,result_file,value)
    if selection['ppt'].get('generator')!='user-selected-builtin-imagegen-codex-ppt-original-image-assembly':
        raise RuntimeError('The actual new-template mathematics requires its explicitly selected image-assembly route.')
    if value.get('localLayoutRevision')!='v2_root_white_window_and_input_x_roles':
        raise RuntimeError('The new-template mathematical revision is not the actually reviewed local revision.')
    original_file=Path(value['originalApprovedMathResult']);original=json.loads(original_file.read_text())
    original_review=Path(value['originalMathSubcheck']);original_judgment=json.loads(original_review.read_text())
    if(original_judgment.get('actualReviewerAgent')!='/root' or
       original_judgment.get('mathSubcheckAcceptance')!='passed' or original_judgment.get('issues') or
       Path(original_judgment['actualResultRecord']).resolve()!=original_file.resolve()):
        raise RuntimeError('The retained mathematical data and process do not match the original independent decision.')
    layout_review=Path(selection['math']['actualNewLayoutIndependentCheck'])
    layout=json.loads(layout_review.read_text())
    if(layout.get('reviewer')!='/root' or layout.get('newLocalLayoutAccepted')is not True or
       not any(row.get('unitId')==unit and row.get('localRevisionAccepted')is True for row in layout['checks'])):
        raise RuntimeError('The new-template layout lacks its actual independent local decision.')
    if not any(Path(path).name==unit+'-actual-manim-keyframe-v2.png' for path in layout['reviewedActualFiles']):
        raise RuntimeError('The actual layout decision does not identify the selected mathematical keyframe revision.')
    new_input_file=Path(value['sceneInput']);new_input=json.loads(new_input_file.read_text())
    old_input=json.loads(Path(original['input']).read_text())
    for key in ['unit','digitImage','page','selectedSpeechVersion','mediaSelection']:
        if new_input[key]!=old_input[key]:
            raise RuntimeError('The explicitly retained mathematical input or original teaching page changed: '+key)
    timing=Path(value['timing'])
    if timing.read_bytes()!=Path(original['timing']).read_bytes():
        raise RuntimeError('The actual new background changed the independently checked original word timing.')
    audio=Path(value['sourceAudio']);words=Path(value['sourceWords'])
    if audio.resolve()!=Path(item['wav_path']).resolve() or words.resolve()!=audio.with_suffix('.words.json').resolve():
        raise RuntimeError('The new mathematical video refers to another actual audio or word-timing version.')
    if Path(original['sourceAudio']).resolve()!=audio.resolve() or Path(original['sourceWordTimings']).resolve()!=words.resolve():
        raise RuntimeError('The retained mathematical decision used another actual audio version.')
    with wave.open(str(audio))as wav:seconds=wav.getnframes()/wav.getframerate()
    if abs(seconds-float(item['duration']))>1e-6:
        raise RuntimeError('The current actual page PCM duration differs from the mathematical input.')
    if(value['actualDecodedFrameCount']!=original['actualDecodedFrameCount'] or
       value['actualGlobalFrameInterval']!=original['actualGlobalFrameInterval']):
        raise RuntimeError('The actual new mathematical video changed the verified global frame allocation.')
    events=result_file.parent/'rendered-events.json'
    old_events=json.loads((original_file.parent/'rendered-events.json').read_text())
    new_events=json.loads(events.read_text())
    if new_events!=old_events:
        raise RuntimeError('The actual new mathematical action-frame records differ from the independently checked timing.')
    if unit=='L01-U02':
        old_pixels=original_file.parent/'actual-pixel-values.json'
        if Path(new_input['pixelDataSource']).read_bytes()!=old_pixels.read_bytes():
            raise RuntimeError('The original saved 64-pixel data changed.')
    keyframe=Path(selection['math']['selectedFinalKeyframes'][unit])
    if keyframe.resolve()!=Path(value['keyframe']).resolve():
        raise RuntimeError('The current selected mathematical keyframe belongs to another result.')
    from pptx import Presentation
    actual_deck=Presentation(selection['ppt']['actualSourcePptx'])
    picture=actual_deck.slides[int(page['page_id'])-1].shapes[-1]
    if picture.name!='MANIM_VIEWPORT_'+unit or picture.image.blob!=keyframe.read_bytes():
        raise RuntimeError('The actual reviewed PPT no longer contains this true mathematical frame.')
    required=[result_file,original_file,original_review,layout_review,new_input_file,Path(original['input']),
              Path(value['source']),timing,events,Path(value['video']),keyframe,Path(value['frames']),
              audio,words,Path(new_input['background'])]
    persistent=configured_persistent_storage_root()
    if any(not p.is_file() or not p.resolve().is_relative_to(persistent)for p in required):
        raise RuntimeError('An actual new-template mathematical source or independent record is absent from persistent storage.')
    return {**value,'actualInputSchema':'blue-math-parameterized-current-v1',
            'input':str(new_input_file),'scene':str(new_input_file),'renderedTiming':str(events),
            'frames':json.loads(Path(value['frames']).read_text()),
            'frameManifest':value['frames'],'review':str(layout_review),
            'retainedOriginalResult':str(original_file),
            'actualIndependentDecisionChain':[str(original_review),str(layout_review)],
            'sourceWordTimings':str(words),'audio':str(audio),'words':str(words),
            'actualAudioSeconds':seconds,'audioDuration':seconds,
            'actualComposerAdapter':'explicit selected-template-revision-01 v2; original producer and review files unchanged',
            'selectedMediaResult':str(result_file),
            'selectedMediaManifest':str(root/'runtime'/code/'selected-media-version.json'),
            'artifactVersions':{str(p):{'bytes':p.stat().st_size,'modifiedNs':p.stat().st_mtime_ns}for p in required}}

def select_measured_three_cue_correction(root,code,page,item,selection,result_file,value):
    """Consume the exact supervisor-requested delta while leaving final sync pending."""
    from copy import deepcopy
    from PIL import Image,ImageChops
    if page['unitId']!='L01-U06':raise RuntimeError('The measured three-cue correction covers only L01-U06.')
    authority=Path(selection['math']['actualRetimingAuthorization'])
    instruction=json.loads(authority.read_text())
    expected={'L01-P06-A01':-14,'L01-P06-A02':-16,'L01-P06-A03':0,'L01-P06-A04':-9,'L01-P06-A05':0}
    if instruction.get('actualAuthorizingSupervisor')!='/root' or instruction.get('actualAuthorizedStartFrameDeltas')!=expected:
        raise RuntimeError('The actual supervisor rendering correction differs from the selected revision.')
    previous_file=Path(value['previousResult']);previous=json.loads(previous_file.read_text())
    previous_selection=deepcopy(selection)
    previous_selection['math']['selectedFinalRenders'][page['unitId']]=str(previous_file)
    previous_selection['math']['selectedFinalKeyframes'][page['unitId']]=previous['keyframe']
    retained=select_template_math(root,code,page,item,previous_selection,previous_file,previous)
    source=Path(value['source']);scene=Path(value['sceneInput']);timing=Path(value['timing'])
    if source.read_bytes()!=Path(previous['source']).read_bytes()or scene.read_bytes()!=Path(previous['sceneInput']).read_bytes():
        raise RuntimeError('The measured correction changed source code or mathematical input.')
    old_timing=json.loads(Path(previous['timing']).read_text());new_timing=json.loads(timing.read_text())
    if value['sourceAudio']!=previous['sourceAudio']or value['sourceWords']!=previous['sourceWords']:
        raise RuntimeError('The measured correction changed the actual selected audio/ASR source.')
    unchanged=['duration','audioSource','wordSource','actualPcmStartSample','actualSampleRate','targetFrameCount','targetGlobalStartFrame','targetGlobalEndFrameExclusive']
    if any(new_timing[key]!=old_timing[key]for key in unchanged):
        raise RuntimeError('The measured correction changed actual PCM timing or global frame allocation.')
    fields=['actionId','originalTriggerText','actualRecognizedAnchor','actualASRWordStart','wordSource','originalASRUnchanged','actualAudioGlobalWordSeconds']
    if [[b[key]for key in fields]for b in new_timing['bindings']]!=[[b[key]for key in fields]for b in old_timing['bindings']]:
        raise RuntimeError('The measured correction changed the original trigger or actual raw-ASR binding.')
    old_events=json.loads((previous_file.parent/'rendered-events.json').read_text())['events']
    events_file=Path(value['renderedEvents']);new_events=json.loads(events_file.read_text())['events']
    if [e['id']for e in old_events]!=list(expected)or[e['id']for e in new_events]!=list(expected):
        raise RuntimeError('The actual mathematical action sequence changed.')
    measured=[]
    for before,after in zip(old_events,new_events):
        old_interval=[round(before[key]*30)for key in ['actualRenderStart','actualRenderEnd']]
        interval=[round(after[key]*30)for key in ['actualRenderStart','actualRenderEnd']]
        delta=expected[before['id']]
        if interval!=[n+delta for n in old_interval]:
            raise RuntimeError('The actual rendered action interval differs from the precise authorized frame delta.')
        measured.append({'actionId':before['id'],'originalRenderFrameInterval':old_interval,'actualRenderFrameInterval':interval,'actualFrameDelta':delta})
    if value['actualDecodedFrameCount']!=previous['actualDecodedFrameCount']or value['actualGlobalFrameInterval']!=previous['actualGlobalFrameInterval']:
        raise RuntimeError('The corrected actual video changed the previously verified total frame count.')
    from pptx import Presentation
    deck=Presentation(selection['ppt']['actualSourcePptx']);picture=deck.slides[int(page['page_id'])-1].shapes[-1]
    import io
    pixels=Image.open(io.BytesIO(picture.image.blob)).convert('RGB');keyframe=Path(value['keyframe']);corrected=Image.open(keyframe).convert('RGB')
    if picture.name!='MANIM_VIEWPORT_'+page['unitId']or pixels.size!=corrected.size or ImageChops.difference(pixels,corrected).getbbox()is not None:
        raise RuntimeError('The actual unchanged PPT mathematical terminal pixels differ from the new video.')
    required=[Path(result_file),source,scene,timing,events_file,Path(value['video']),keyframe,Path(value['frames']),authority,Path(value['actualFinalMovieMeasuredCorrectionRequest'])]
    persistent=configured_persistent_storage_root()
    if any(not path.is_file()or not path.resolve().is_relative_to(persistent)for path in required):
        raise RuntimeError('An actual measured-correction source is missing from persistent storage.')
    frame_record=json.loads(Path(value['frames']).read_text())
    if not isinstance(frame_record,dict)or not isinstance(frame_record.get('states'),list)or Path(frame_record['video']).resolve()!=Path(value['video']).resolve():
        raise RuntimeError('The actual version02 frame manifest has another declared video or state schema.')
    return{**retained,**value,'input':str(scene),'scene':str(scene),'renderedTiming':str(events_file),
           'frames':frame_record['states'],'frameManifest':value['frames'],
           'sourceWordTimings':value['sourceWords'],'audio':value['sourceAudio'],'words':value['sourceWords'],
           'audioDuration':value['actualAudioSeconds'],'selectedMediaResult':str(result_file),
           'actualRetimingAuthorization':str(authority),'actualRenderedFrameDeltaVerification':measured,
           'actualTerminalPptPixelsUnchanged':True,'finalWholeLectureSyncAcceptance':'pending_actual_corrected_final_MP4_measurement',
           'actualComposerAdapter':'Explicit three-cue measured correction. Original mathematical/layout decisions retained; corrected final-video synchronization is not marked passed.',
           'artifactVersions':{**retained['artifactVersions'],**{str(path):{'bytes':path.stat().st_size,'modifiedNs':path.stat().st_mtime_ns}for path in required}}}


def select_actual_object_delay_quality(root,code,page,item,selection,result_file,value):
    """Validate the recorded version03 mathematical delta without accepting the whole lecture."""
    from copy import deepcopy
    if page['unitId']!='L01-U06':raise RuntimeError('The actual object-delay quality revision covers only L01-U06.')
    review_file=Path(selection['math']['actualQualityRetimingVisualReview'])
    review=json.loads(review_file.read_text())
    expected={'L01-P06-A01':14,'L01-P06-A02':14,'L01-P06-A03':0,'L01-P06-A04':0,'L01-P06-A05':13}
    reviewed={row['actionId']:row['actualDelayFrames']for row in review.get('actualDelayFrames',[])}
    if(review.get('actualReviewer')!='/root' or review.get('visualSubcheck')!='passed' or
       reviewed!=expected or review.get('originalAudioWordAndWholeFrameClockUnchanged')is not True or
       review.get('actualRecordedFrameCount')!=2975):
        raise RuntimeError('The actual independent visual decision does not authorize this exact mathematical delta.')
    previous_file=Path(value['previousResult']);previous=json.loads(previous_file.read_text())
    if previous.get('revision')!='selected-template-version02-three-measured-sync-corrections':
        raise RuntimeError('The object-delay quality revision does not retain the exact previous actual math version.')
    old_selection=deepcopy(selection)
    old_selection['math']['selectedFinalRenders'][page['unitId']]=str(previous_file)
    old_selection['math']['selectedFinalKeyframes'][page['unitId']]=previous['keyframe']
    retained=select_measured_three_cue_correction(root,code,page,item,old_selection,previous_file,previous)
    source=Path(value['source']);scene=Path(value['sceneInput']);timing=Path(value['timing']);events_file=Path(value['renderedEvents']);keyframe=Path(value['keyframe'])
    if source.read_bytes()!=Path(previous['source']).read_bytes()or scene.read_bytes()!=Path(previous['sceneInput']).read_bytes():
        raise RuntimeError('The new object-delay quality revision changed mathematical source or input.')
    if keyframe.read_bytes()!=Path(previous['keyframe']).read_bytes():
        raise RuntimeError('The exact retained static mathematical PPT keyframe changed.')
    if value['sourceAudio']!=previous['sourceAudio']or value['sourceWords']!=previous['sourceWords']:
        raise RuntimeError('The mathematical quality revision changed the actual selected audio or original ASR.')
    old_timing=json.loads(Path(previous['timing']).read_text());new_timing=json.loads(timing.read_text())
    stable=['duration','audioSource','wordSource','actualPcmStartSample','actualSampleRate','targetFrameCount','targetGlobalStartFrame','targetGlobalEndFrameExclusive']
    if any(new_timing[k]!=old_timing[k]for k in stable):
        raise RuntimeError('The mathematical quality revision changed the actual PCM duration or global frame clock.')
    binding_keys=['actionId','originalTriggerText','actualRecognizedAnchor','actualASRWordStart','wordSource','originalASRUnchanged','actualAudioGlobalWordSeconds']
    if [[b[k]for k in binding_keys]for b in new_timing['bindings']]!=[[b[k]for k in binding_keys]for b in old_timing['bindings']]:
        raise RuntimeError('The mathematical quality revision changed an original cue or actual ASR anchor.')
    before=json.loads(Path(previous['renderedEvents']).read_text())['events'];after=json.loads(events_file.read_text())['events']
    if [e['id']for e in before]!=list(expected)or[e['id']for e in after]!=list(expected):
        raise RuntimeError('The mathematical quality revision changed the actual action sequence.')
    measured=[]
    for a,b in zip(before,after):
        old_interval=[round(a[k]*30)for k in ['actualRenderStart','actualRenderEnd']]
        new_interval=[round(b[k]*30)for k in ['actualRenderStart','actualRenderEnd']]
        if new_interval!=[n+expected[a['id']]for n in old_interval]:
            raise RuntimeError('An actual rendered action interval differs from its approved exact frame change.')
        measured.append({'actionId':a['id'],'actualPreviousInterval':old_interval,'actualNewInterval':new_interval,'actualFrameDelta':expected[a['id']]})
    if value['actualDecodedFrameCount']!=previous['actualDecodedFrameCount']or value['actualGlobalFrameInterval']!=previous['actualGlobalFrameInterval']:
        raise RuntimeError('The actual mathematical quality video has another whole-frame allocation.')
    frames_file=Path(value['frames']);frames=json.loads(frames_file.read_text())
    if not isinstance(frames.get('states'),list)or Path(frames['video']).resolve()!=Path(value['video']).resolve():
        raise RuntimeError('The actual mathematical quality frames identify another video.')
    required=[Path(result_file),review_file,source,scene,timing,events_file,keyframe,frames_file,Path(value['video']),Path(value['actualFinalMovieMeasuredCorrectionRequest']),Path(value['actualNewDecodedFinalFrame'])]
    persistent=configured_persistent_storage_root()
    if any(not p.is_file()or not p.resolve().is_relative_to(persistent)for p in required):
        raise RuntimeError('An actual mathematical quality source or independent decision is absent from persistent storage.')
    return {**retained,**value,'input':str(scene),'scene':str(scene),'renderedTiming':str(events_file),
        'frames':frames['states'],'frameManifest':str(frames_file),'audio':value['sourceAudio'],'words':value['sourceWords'],
        'sourceWordTimings':value['sourceWords'],'audioDuration':value['actualAudioSeconds'],
        'selectedMediaResult':str(result_file),'actualQualityRetimingVisualReview':str(review_file),
        'actualRenderedFrameDeltaVerification':measured,'actualRetainedStaticKeyframeBytesUnchanged':True,
        'actualNewDecodedTerminalPixelsClaimedIdentical':False,
        'finalWholeLectureSyncAcceptance':'pending_separate_complete_ten_point_measurement',
        'actualComposerAdapter':'Explicit actual-object-delay quality revision03; original independent data/layout chain and unchanged audio retained.',
        'artifactVersions':{**retained['artifactVersions'],**{str(p):{'bytes':p.stat().st_size,'modifiedNs':p.stat().st_mtime_ns}for p in required}}}
