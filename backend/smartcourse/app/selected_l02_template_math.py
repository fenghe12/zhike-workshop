"""Use actual L02 new-template math with the retained process and new layout decisions."""
from pathlib import Path
from copy import deepcopy
import json
from .config import configured_persistent_storage_root

def select_l02_template_math(root,code,page,item,selection,paths,result_file,value):
    root=Path(root);unit=page['unitId'];result_file=Path(result_file)
    if selection['ppt'].get('generator')!='user-selected-builtin-imagegen-codex-ppt-original-image-assembly':
        raise ValueError('The new L02 mathematics requires its explicitly selected real image-assembly route.')
    if value.get('revision')!='L02-selected-template-revision-01':
        raise ValueError('The actual L02 new mathematical result has another schema or revision.')
    original_file=Path(value['legacyOriginalMathResult']);original=json.loads(original_file.read_text())
    original_review=Path(value['legacyIndependentMathReview']);decision=json.loads(original_review.read_text())
    if decision.get('issues')or not decision['status'].startswith('passed'):
        raise ValueError('The original mathematical process subcheck is not accepted.')
    old_selection=deepcopy(selection)
    old_selection['math']['selectedFinalRenders'][unit]=str(original_file)
    old_selection['math']['independentChecks'][unit]=str(original_review)
    from .selected_parameterized_math import selected_parameterized_math
    prior=selected_parameterized_math(root,code,page,item,old_selection,paths)
    review=Path(selection['math']['actualNewLayoutIndependentCheck']);layout=json.loads(review.read_text())
    if(layout.get('actualIndependentReviewer')!='/root/codex_ppt_slide_03' or
       layout.get('actualMathematicalForegroundAuthor')!=value['actualAuthorAgent'] or
       layout.get('actualIndependentReviewer')==value['actualAuthorAgent'] or
       layout.get('status')!='passed_independent_new_template_math_foreground_layout_subcheck' or
       layout.get('issues')or layout.get('uncertainties')):
        raise ValueError('The actual new foreground layout lacks its separate independent decision.')
    if not any(row['unitId']==unit and row['outcome']=='passed_new_foreground_layout_only'and not row['issues']for row in layout['units']):
        raise ValueError('The actual new-layout decision does not cover this unit.')
    new_input_file=Path(value['input']);new_input=json.loads(new_input_file.read_text())
    old_input=json.loads(Path(original['input']).read_text())
    if(new_input['canonicalPage']!=old_input['canonicalPage']or
       new_input['sourceSpeechDirectory']!=old_input['sourceSpeechDirectory']or
       Path(value['timing']).read_bytes()!=Path(original['timing']).read_bytes()):
        raise ValueError('The new background changed original canonical teaching content or actual word timing.')
    new_events=json.loads(Path(value['renderEvents']).read_text());old_events=json.loads(Path(original['renderEvents']).read_text())
    fields=['id','sourceWordIndex','sourceWordEndIndex','actualASRWordStart','actualASRWordEnd',
            'originalTriggerText','scheduledGlobalCueFrame','scheduledLocalCueFrame',
            'actualRendererStartFrame','actualRendererEndFrame']
    if([[event[key]for key in fields]for event in new_events['events']]!=
       [[event[key]for key in fields]for event in old_events['events']]):
        raise ValueError('The actual new video changed the independently checked action or frame intervals.')
    for key in ['sourceAudio','sourceWords','actualDecodedFrameCount','targetGlobalStartFrame','targetGlobalEndFrameExclusive']:
        if value[key]!=original[key]:raise ValueError('The actual retained same-version mathematics input differs: '+key)
    keyframe=Path(value['keyframe'])
    if Path(selection['math']['selectedFinalKeyframes'][unit]).resolve()!=keyframe.resolve():
        raise ValueError('The selected mathematical keyframe belongs to another revision.')
    if not any(Path(path).name==unit+'-actual-manim-keyframe-v1.png'for path in layout['actualViewedImages']):
        raise ValueError('The new-layout reviewer did not identify the current full mathematical end frame.')
    from pptx import Presentation
    deck=Presentation(selection['ppt']['actualSourcePptx']);picture=deck.slides[int(page['page_id'])-1].shapes[-1]
    if picture.name!='MANIM_VIEWPORT_'+unit or picture.image.blob!=keyframe.read_bytes():
        raise ValueError('The actual current PPT does not contain the new mathematical frame.')
    frames=json.loads(Path(value['stateFrames']).read_text())
    required=[result_file,original_file,original_review,review,Path(value['source']),new_input_file,
              Path(value['timing']),Path(value['renderEvents']),Path(value['video']),keyframe,
              Path(value['stateFrames']),Path(value['sourceAudio']),Path(value['sourceWords']),
              Path(new_input['actualBackground'])]
    persistent=configured_persistent_storage_root()
    if any(not path.is_file()or not path.resolve().is_relative_to(persistent)for path in required):
        raise ValueError('An actual current mathematical source or original record is absent from persistent storage.')
    return{**value,'actualInputSchema':'parameterized-current-codex-math-v1',
           'renderedTiming':value['renderEvents'],'frames':frames,'frameManifest':value['stateFrames'],
           'review':str(review),'actualIndependentDecisionChain':[str(original_review),str(review)],
           'originalApprovedMathResult':str(original_file),'sourceWordTimings':value['sourceWords'],
           'sourcePptBackground':value['sourceBackground'],'audio':value['sourceAudio'],
           'words':value['sourceWords'],'audioDuration':value['actualAudioSeconds'],
           'selectedMediaResult':str(result_file),'selectedMediaManifest':str(paths['selection']),
           'artifactVersions':{str(path):{'bytes':path.stat().st_size,'modifiedNs':path.stat().st_mtime_ns}for path in required},
           'actualComposerAdapter':'Explicit L02 new-template result mapping; original process and new foreground-layout decisions remain separate and unchanged.'}
