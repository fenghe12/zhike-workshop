"""Independent measurements taken from decoded final audio and video files."""
from __future__ import annotations

from .mooc_execution_scope import course_lesson_ids

import datetime
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .mooc_manim import write_json
from .mooc_alignment import measured_word_alignment,normalized
from .mooc_media import _stamp


FIRST_LECTURE_SYNC_POLICY='one_median_per_lecture_plus_two_fixed_first_lecture_points'


def _eligible_sync_points(root,lesson_id,language):
    root=Path(root);joint=json.loads((root/'s1/mooc/joint-plan.json').read_text());items=[]
    for page in joint['pages']:
        if page['visualKind']!='manim':continue
        measured=root/'mooc-checks/speech'/language/f'page-{page["page_id"]:03d}.json'
        if not measured.is_file():raise ValueError('预选对应点前需要实际配音的词级时间。')
        timing=json.loads(measured.read_text());steps=timing['steps'];by_id={step['id']:step for step in steps}
        for action in page['actions']:
            actual=by_id[action['id']];index=steps.index(actual)
            preceding=actual['start']-(steps[index-1]['start']if index else 0)
            following=(steps[index+1]['start']if index+1<len(steps)else timing['duration'])-actual['start']
            if actual['start']<1.5 or preceding<3 or following<3:continue
            items.append({'lessonId':lesson_id,'page':page['page_id'],'actionId':action['id'],'sentenceId':action['sentenceId'],
                'cue':action['triggerText'],'operation':action['operation'],'before':action['before'],'after':action['after'],
                'objectIds':action['objectIds'],'objects':[obj for obj in page['visualObjects']if obj['id']in action['objectIds']],
                'contentRevision':joint.get('contentRevision',0)})
    if not items:raise ValueError('本讲没有可独立测量的实际教学动作。')
    return items


def _retained_point(row,identifier,previous,root,now):
    canonical={key:value for key,value in row.items()if key!='contentRevision'}
    retained=next((point for point in previous if{key:value for key,value in point.items()
        if key not in {'id','selectionRecordedAt','contentRevision','retainedSelectionFromRevision'}}==canonical),None)
    if retained:return {**row,'id':identifier,'selectionRecordedAt':retained['selectionRecordedAt'],
        'retainedSelectionFromRevision':retained['contentRevision']}
    if any(Path(root).glob('runtime/*/s5_output/final_video.mp4')):
        raise ValueError('当前讲次成片已存在，不能事后新选同步点；需要保留原选点或生成明确的新内容／媒体版本。')
    return {**row,'id':identifier,'selectionRecordedAt':now}


def select_first_lecture_sync_points(folder,course,root):
    """Preselect ten local points and fix the first three whole-course points."""
    folder=Path(folder);first=course['plan']['lessons'][0]['id'];language=course['targetLanguages'][0]
    candidates=_eligible_sync_points(root,first,language)
    if len(candidates)<10:raise ValueError('第一讲必须有十个可独立测量的实际教学动作，不能以少量预览替代同步验收。')
    primary=candidates[len(candidates)//2];extra=[point for point in candidates if point!=primary][:2]
    fixed=[primary,*extra];identifiers=['sync-01','sync-09','sync-10']
    global_path=folder/'selected-sync-points.json';local_path=folder/f'selected-lecture-sync-points-{first}.json'
    previous_global=json.loads(global_path.read_text())if global_path.is_file()else{}
    if previous_global.get('points')and previous_global.get('selectionScope')!='first_lecture_preregistration':
        raise ValueError('已有整课预选记录，不能用首讲预选覆盖它。')
    previous_local=json.loads(local_path.read_text())if local_path.is_file()else{}
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    global_points=[_retained_point(point,identifier,previous_global.get('points',[]),root,now)
                   for point,identifier in zip(fixed,identifiers)]
    local_points=list(global_points)
    spread=[candidates[round(index*(len(candidates)-1)/9)]for index in range(10)]
    for point in [*spread,*candidates]:
        if any(row['actionId']==point['actionId']for row in local_points):continue
        identifier=f'lecture-{first}-{len(local_points)-2:02d}'
        local_points.append(_retained_point(point,identifier,previous_local.get('points',[]),root,now))
        if len(local_points)==10:break
    if global_path.is_file()and previous_global.get('points')!=global_points:
        archive=folder/'sync-selections';archive.mkdir(exist_ok=True)
        shutil.copy2(global_path,archive/f'first-lecture-before-{len(list(archive.glob("*.json")))+1:03d}.json')
    global_record={'courseRevision':course['revision'],'selectionScope':'first_lecture_preregistration',
        'selectionPolicy':FIRST_LECTURE_SYNC_POLICY,'wholeCourseAcceptance':'pending_remaining_seven_lectures',
        'method':'fixed_policy_and_actual_first_lecture_points_selected_before_its_final_video','points':global_points}
    local_record={'courseRevision':course['revision'],'lessonId':first,'selectionScope':'first_lecture_only',
        'method':'ten_actual_first_lecture_points_preselected_before_final_composition','points':local_points}
    write_json(global_path,global_record);write_json(local_path,local_record);return local_record


def select_course_sync_points(folder,course,task_roots):
    folder=Path(folder);destination=folder/'selected-sync-points.json'
    candidates=[]
    for lesson in course['lessons']:
        root=Path(task_roots[lesson['id']]);joint=json.loads((root/'s1/mooc/joint-plan.json').read_text())
        items=[];language=course['targetLanguages'][0]
        for page in joint['pages']:
            if page['visualKind']!='manim':continue
            measured=root/'mooc-checks/speech'/language/f'page-{page["page_id"]:03d}.json'
            if not measured.is_file():raise ValueError('预选对应点前需要实际配音的词级时间。')
            timing=json.loads(measured.read_text());steps=timing['steps'];by_id={s['id']:s for s in steps}
            for action in page['actions']:
                actual=by_id[action['id']];index=steps.index(actual)
                preceding=actual['start']-(steps[index-1]['start'] if index else 0)
                following=(steps[index+1]['start'] if index+1<len(steps) else timing['duration'])-actual['start']
                if actual['start']<1.5 or preceding<3 or following<3:continue
                items.append({'lessonId':lesson['id'],'page':page['page_id'],'actionId':action['id'],'sentenceId':action['sentenceId'],
                    'cue':action['triggerText'],'operation':action['operation'],'before':action['before'],'after':action['after'],
                    'objectIds':action['objectIds'],'objects':[o for o in page['visualObjects'] if o['id'] in action['objectIds']],
                    'contentRevision':joint.get('contentRevision',0)})
        if not items:raise ValueError('本讲没有可独立测量的实际教学动作。')
        candidates.append(items)
    if len(candidates)!=len(course_lesson_ids(course)):raise ValueError('正式同步预选需要当前范围全部实际分镜。')
    selection=[items[len(items)//2] for items in candidates]
    preregistered=json.loads(destination.read_text())if destination.is_file()else{}
    while len(selection)<10:
        added=False
        for items in candidates:
            if len(selection)==10:break
            extra=next((v for v in items if v not in selection),None)
            if extra is not None:selection.append(extra);added=True
        if not added:break
    if len(selection)!=10:raise ValueError('实际分镜不能形成十个不同且可明确定位的同步测量点。')
    previous=None
    if destination.is_file():
        previous=json.loads(destination.read_text())
        if previous.get('courseRevision')==course['revision'] and [{k:v for k,v in p.items() if k not in {'id','selectionRecordedAt','retainedSelectionFromRevision'}} for p in previous['points']]==selection:
            return previous
        archive=folder/'sync-selections';archive.mkdir(exist_ok=True)
        shutil.copy2(destination,archive/('selection-'+str(len(list(archive.glob('selection-*.json')))+1)+'.json'))
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    points=[]
    for number,row in enumerate(selection,1):
        canonical={k:v for k,v in row.items() if k!='contentRevision'}
        retained=next((p for p in (previous or {}).get('points',[]) if
            {k:v for k,v in p.items() if k not in {'id','selectionRecordedAt','contentRevision','retainedSelectionFromRevision'}}==canonical),None)
        if retained:
            point={**row,'id':f'sync-{number:02d}','selectionRecordedAt':retained['selectionRecordedAt'],
                   'retainedSelectionFromRevision':retained['contentRevision']}
        else:
            if any(Path(task_roots[row['lessonId']]).glob('runtime/*/s5_output/final_video.mp4')):
                raise ValueError('当前讲次的最终视频已存在，不能事后新选同步点。需要创建明确的新媒体版本。')
            point={**row,'id':f'sync-{number:02d}','selectionRecordedAt':now}
        points.append(point)
    result={'courseRevision':course['revision'],'method':'preselected_from_actual_storyboard_before_final_composition','points':points}
    if preregistered.get('selectionPolicy')==FIRST_LECTURE_SYNC_POLICY:result['selectionPolicy']=FIRST_LECTURE_SYNC_POLICY
    write_json(destination,result);return result


def transcribe_final_audio(video,output,language):
    """A new ASR pass on the decoded final soundtrack; no generator timing input."""
    from agents.s3_tts_agent import FasterWhisperAligner
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    ffmpeg=os.environ.get('SMARTCOURSE_FFMPEG') or shutil.which('ffmpeg')
    subprocess.run([ffmpeg,'-y','-v','error','-i',str(video),'-vn','-ac','1','-ar','16000',str(output)],
                   check=True,capture_output=True,timeout=600)
    aligner=FasterWhisperAligner()
    aligner.auto_detect_language=True
    try:aligner._transcribe_timestamps(str(output),language)
    finally:aligner.close()
    if not output.with_suffix('.words.json').is_file():raise ValueError('最终视频的独立语音识别没有提供词级时间。')
    return output


def measure_final_motion(video,audio_time,viewport,directory):
    """Find onset from actual decoded viewport pixels, independently of render logs."""
    import numpy as np
    from PIL import Image
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    ffmpeg=os.environ.get('SMARTCOURSE_FFMPEG') or shutil.which('ffmpeg')
    start=max(0,audio_time-1.5);length=3
    # Caller supplies the actual FINAL VIDEO rectangle from the current composition.
    # The original PPT-to-video transformation was already recorded in mixed-course.json.
    x=round(viewport['x']);y=round(viewport['y'])
    w=round(viewport['width']);h=round(viewport['height'])
    if min(x,y)<0 or min(w,h)<=0:raise ValueError('Actual final-video motion rectangle is invalid.')
    pattern=directory/'frame-%04d.png'
    subprocess.run([ffmpeg,'-y','-v','error','-ss',str(start),'-i',str(video),'-t',str(length),
        '-vf',f'crop={w}:{h}:{x}:{y},fps=30','-vsync','0',str(pattern)],check=True,capture_output=True,timeout=180)
    paths=sorted(directory.glob('frame-*.png'))
    if len(paths)<30:raise ValueError('最终成片没有提供足够的实际同步检查画面。')
    previous=None;changes=[]
    for index,path in enumerate(paths):
        with Image.open(path) as image:array=np.asarray(image.convert('RGB')).astype(np.int16)
        if previous is not None:
            amount=float((np.max(np.abs(array-previous),axis=2)>12).mean())
            changes.append({'time':start+index/30,'fractionChangedPixels':amount,'frame':str(path),'index':index})
        previous=array
    moving=[row for row in changes if row['fractionChangedPixels']>=.0004]
    if not moving:raise ValueError('最终成片指定区域没有可测量的教学动作。')
    bursts=[]
    for row in moving:
        if not bursts or row['index']-bursts[-1][-1]['index']>3:bursts.append([row])
        else:bursts[-1].append(row)
    if len(bursts)!=1:raise ValueError('最终画面测量窗口含多个动作，不能直接认定为预选教学动作。')
    onset=bursts[0][0]
    if onset['index']<3 or bursts[0][-1]['index']>=len(paths)-2:
        raise ValueError('动作超出实际测量窗口，需扩大检查范围并复核。')
    result={'visualSeconds':onset['time'],'frameLocation':onset['frame'],'beforeFrame':str(paths[onset['index']-2]),
        'afterFrame':str(paths[min(len(paths)-1,bursts[0][-1]['index']+2)]),'frames':changes,
        'method':'independently_decoded_final_video_pixel_changes_at_30fps','temporalResolutionSeconds':1/30,
        'uncertaintySeconds':1/30,'thresholdChangedPixelFraction':.0004}
    write_json(directory/'measured-motion.json',result);return result


def review_final_sync_points(task,root,code,video,points,gateway):
    from .authoring_gateway import independent_review_route,independent_response_identity
    route=independent_review_route(gateway)
    from .agent_request import checked_json
    root=Path(root);folder=root/'mooc-checks/final-sync'/code;folder.mkdir(parents=True,exist_ok=True)
    active=folder/'active-point.json';active.unlink(missing_ok=True)
    audio=transcribe_final_audio(video,folder/'independent-final-audio.wav',code)
    from .mooc_acceptance import inspect_media
    duration=inspect_media(audio)['durationSeconds']
    joint=json.loads((root/'s1/mooc/joint-plan.json').read_text())
    # Build complete lecture sentences against the new ASR pass. Their IDs remain
    # actual content IDs; no planned action times enter the alignment.
    complete={'sentences':[s for p in joint['pages'] for s in p['sentences']],
        'actions':[a for p in joint['pages'] for a in p['actions']]}
    alignment=measured_word_alignment(complete,audio,duration);write_json(folder/'independent-final-alignment.json',alignment)
    by_action={a['id']:a for a in alignment['steps']}
    bindings=json.loads((root/'s1/mooc/viewport-bindings.json').read_text());results=[]
    for point in points:
        stat=Path(video).stat()
        write_json(active,{'point':point,'video':str(video),'videoVersion':{'bytes':stat.st_size,'modifiedNs':stat.st_mtime_ns}})
        if point['contentRevision']!=joint.get('contentRevision',0):raise ValueError('预选对应点属于旧内容版本。')
        selection=datetime.datetime.fromisoformat(point['selectionRecordedAt']).timestamp()
        if selection>=Path(video).stat().st_mtime:raise ValueError('同步点预选时间晚于当前成片生成时间。')
        actual=by_action[point['actionId']];audio_time=actual['start']
        mixed=json.loads((root/'s5'/code/'mooc-manim/mixed-course.json').read_text())
        actual_page=next(row for row in mixed['pages']if row['page']==point['page'])
        if 'finalVideoViewport'not in actual_page:
            raise ValueError('Actual composed page has no recorded final-video teaching viewport; original PPT coordinates cannot locate final video motion.')
        actual_region=actual_page['finalVideoViewport']
        measured=measure_final_motion(video,audio_time,actual_region,folder/point['id'])
        def validate(value):
            if not isinstance(value,dict) or value.get('actionId')!=point['actionId'] or not isinstance(value.get('issues'),list):
                raise ValueError('独立画面审阅必须对应实际测量的教学动作。')
            if value.get('uncertainties') or value['issues'] or set(value.get('changedObjectIds',[]))!=set(point['objectIds']):
                raise ValueError('最终实际画面中的动作语义或对象尚未与预选动作对应。')
            return value
        review=checked_json(gateway,
            'Inspect actual BEFORE and AFTER crops from the FINAL composed course video. Confirm the changed teaching '
            'objects and semantic operation independently of the animation generator. Return JSON '
            '{"actionId":"exact ID","changedObjectIds":[],"observedBefore":"actual content",'
            '"observedAfter":"actual content","issues":[],"uncertainties":[]}. '
            'Report a wrong operation, wrong numerical result, absent object, unreadable label or ambiguous correspondence. '
            'Do not approve based on planned times or code records.\n'+json.dumps(point,ensure_ascii=False),
            validate,folder/point['id']/'independent-meaning-review',image_paths=[measured['beforeFrame'],measured['afterFrame']],max_output_tokens=3000)
        review['independentReviewRoute']=route
        review['independentReviewIdentity']=independent_response_identity(gateway,folder/point['id']/'independent-meaning-review',require_root=True)
        results.append({**point,'audioSeconds':audio_time,'visualSeconds':measured['visualSeconds'],
            'finalVideo':str(Path(video).resolve()),'finalVideoVersion':_stamp(video),
            'audioLocation':str(audio),'wordLocation':str(audio.with_suffix('.words.json')),
            'frameLocation':measured['frameLocation'],'measurementSource':'final_video_independent',
            'independentMeaningReview':review,'uncertaintySeconds':measured['uncertaintySeconds']+actual.get('uncertaintySeconds',0)})
    write_json(folder/'independent-sync-points.json',results);active.unlink(missing_ok=True);return results
