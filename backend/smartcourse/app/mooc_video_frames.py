"""Decode every actual frame and retain bounded visually equivalent groups."""
from __future__ import annotations

import os
import io
import shutil
import subprocess
from pathlib import Path

from .mooc_manim import write_json


def select_required_visual_states(coverage,page,alignment,execution):
    """Cover every spoken sentence and each action's actual critical states."""
    import copy
    result=copy.deepcopy(coverage);groups=result['frames'];count=result['decodedFrames'];fps=result['fps'];targets=[]
    frame_groups=[None]*count
    for group in groups:frame_groups[group['startFrame']:group['endFrame']+1]=[group]*(group['endFrame']-group['startFrame']+1)
    def add(kind,identifier,state,second):
        frame=min(count-1,max(0,round(float(second)*fps)))
        group=frame_groups[frame]
        if group is None:raise ValueError('实际成片解码范围遗漏了必须检查的状态。')
        target={'id':kind+':'+identifier+':'+state,'kind':kind,'contentId':identifier,'state':state,
            'time':frame/fps,'frameNumber':frame,'visualGroupId':group['id']}
        group.setdefault('reviewTargets',[]).append(target);targets.append(target)
    add('page',page['unitId'],'begin',0);add('page',page['unitId'],'end',(count-1)/fps)
    sentences={row['id']:row for row in alignment['sentences']}
    for sentence in page['sentences']:
        if sentence['id'] not in sentences:raise ValueError('实际配音位置未覆盖本页全部口述语句。')
        row=sentences[sentence['id']];add('sentence',sentence['id'],'spoken_state',(row['start']+row['end'])/2)
    events={row['id']:row for row in execution.get('events',[])}
    for action in page['actions']:
        event=events.get(action['id'])
        if event is None:raise ValueError('最终动画执行记录遗漏了教学分镜动作。')
        a,b=event['actualStart'],event['actualEnd']
        for state,moment in [('before',a-1/fps),('begin',a+1/fps),('quarter',a+(b-a)*.25),
                ('middle',a+(b-a)*.5),('three_quarters',a+(b-a)*.75),('after',b+1/fps)]:add('action',action['id'],state,moment)
    anomaly_frames={row['frameNumber'] for row in coverage.get('meaningfulChanges',[]) if not any(
        event['actualStart']-.1<=row['time']<=event['actualEnd']+.1 for event in events.values())}
    anomaly_frames.update(coverage.get('blackFrames',[]));anomalies={}
    for frame in sorted(anomaly_frames):anomalies.setdefault(frame_groups[frame]['id'],frame)
    for group,frame in anomalies.items():add('anomaly',group,'actual_unexpected_change_or_black_frame',frame/fps)
    selected=[row for row in groups if row.get('reviewTargets')]
    result.update(reviewSelectionMethod='each_actual_spoken_sentence_and_each_rendered_action_critical_states',
        expectedPageId=page['unitId'],
        requiredVisualStateTargets=targets,expectedSentenceIds=[s['id'] for s in page['sentences']],
        expectedActionIds=[a['id'] for a in page['actions']],selectedReviewFrameIds=[row['id']for row in selected],
        expectedAnomalyIds=list(anomalies),
        selectedReviewGroups=len(selected),allRequiredVisualStatesReviewed=False)
    return result,selected


def require_visual_state_coverage(value):
    if not value.get('allFramesDecoded'):raise ValueError('实际视频没有完成全部帧读取。')
    if value.get('allVisualGroupsReviewed'):return
    if value.get('reviewSelectionMethod')!='each_actual_spoken_sentence_and_each_rendered_action_critical_states' or not value.get('allRequiredVisualStatesReviewed'):
        raise ValueError('实际成片尚未完成全部语句与动作状态检查。')
    targets=value.get('requiredVisualStateTargets',[]);expected={target['id'] for target in targets}
    if not targets or len(expected)!=len(targets) or expected!=set(value.get('reviewedTargetIds',[])):
        raise ValueError('实际画面审阅没有覆盖全部预定检查状态。')
    if {target['contentId']for target in targets if target['kind']=='sentence'}!=set(value['expectedSentenceIds']):
        raise ValueError('实际画面审阅遗漏了口述语句。')
    if len(targets)!=2+len(value['expectedSentenceIds'])+6*len(value['expectedActionIds'])+len(value.get('expectedAnomalyIds',[])):
        raise ValueError('实际画面审阅缺少页面边界或动作关键状态。')
    if {target['contentId']for target in targets if target['kind']=='anomaly'}!=set(value.get('expectedAnomalyIds',[])):
        raise ValueError('实际画面审阅遗漏了逐帧发现的异常变化。')
    if {target['state']for target in targets if target['kind']=='page' and target['contentId']==value['expectedPageId']}!={'begin','end'}:
        raise ValueError('实际画面审阅缺少页面开始或结束。')
    for identifier in value['expectedActionIds']:
        if {target['state']for target in targets if target['kind']=='action' and target['contentId']==identifier}!={'before','begin','quarter','middle','three_quarters','after'}:
            raise ValueError('实际画面审阅遗漏了动作的开始、中间、结束或关键状态。')


def decode_visual_groups(video,directory,*,start=0,duration=None,crop=None,fps=30,max_channel_delta=2):
    import numpy as np
    from PIL import Image
    from .mooc_acceptance import inspect_media
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    media=inspect_media(video);stream=next(s for s in media['streams'] if s['codec_type']=='video')
    width,height=int(stream['width']),int(stream['height'])
    if stream['avg_frame_rate']!=f'{fps}/1':raise ValueError('逐帧审阅需要与实际成片一致的恒定帧率。')
    ffmpeg=os.environ.get('SMARTCOURSE_FFMPEG') or shutil.which('ffmpeg')
    command=[ffmpeg,'-v','error','-threads','2']
    if start:command.extend(['-ss',str(start)])
    command.extend(['-i',str(video)])
    if duration is not None:command.extend(['-t',str(duration)])
    if crop:
        x,y,width,height=map(int,crop);command.extend(['-vf',f'format=rgb24,crop={width}:{height}:{x}:{y}'])
    command.extend(['-an','-sn','-pix_fmt','rgb24','-f','rawvideo','pipe:1'])
    frame_bytes=width*height*3;groups=[];reference=None;reference_array=None;last=None;previous_array=None;count=0
    meaningful_changes=[];black_frames=[]
    with (directory/'actual-frame-decode.log').open('ab') as log:
        process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=log)
        try:
            while True:
                raw=process.stdout.read(frame_bytes)
                if not raw:break
                if len(raw)!=frame_bytes:raise RuntimeError('实际视频解码返回不完整画面。')
                array=np.frombuffer(raw,dtype=np.uint8).reshape(height,width,3)
                if int(array.max())<=24:black_frames.append(count)
                if previous_array is not None and raw!=last:
                    changed_pixels=int((np.max(np.abs(array.astype(np.int16)-previous_array),axis=2)>12).sum())
                    if changed_pixels>=max(32,round(width*height*.00004)):
                        meaningful_changes.append({'frameNumber':count,'time':count/fps,'changedPixels':changed_pixels})
                same=reference is not None and raw==reference
                if reference is not None and not same and max_channel_delta:
                    same=bool(np.max(np.abs(array.astype(np.int16)-reference_array))<=max_channel_delta)
                if same:groups[-1]['endFrame']=count
                else:
                    identifier=f'v-{count:07d}';path=directory/(identifier+'.png')
                    encoded=io.BytesIO();Image.fromarray(array).save(encoded,format='PNG');content=encoded.getvalue()
                    if not path.is_file() or path.read_bytes()!=content:path.write_bytes(content)
                    groups.append({'id':identifier,'time':count/fps,'globalTime':start+count/fps,'image':str(path),
                        'startFrame':count,'endFrame':count})
                    reference=raw;reference_array=array.astype(np.int16)
                last=raw;previous_array=array.astype(np.int16);count+=1
                if count%3000==0:write_json(directory/'decode-progress.json',{'decodedFrames':count,'visualGroups':len(groups),'status':'decoding'})
            process.stdout.close()
            if process.wait():raise RuntimeError('最终视频实际逐帧解码失败。')
        finally:
            if process.poll() is None:
                from .deeppresenter_native import _verify_model_process
                _verify_model_process(process,command,log);process.terminate();process.wait()
    if not count or sum(g['endFrame']-g['startFrame']+1 for g in groups)!=count:
        raise RuntimeError('实际视频画面分组存在遗漏。')
    expected=round((duration if duration is not None else media['durationSeconds']-start)*fps)
    if abs(expected-count)>1:raise RuntimeError('实际解码帧数与检查区间的真实时长不一致。')
    Image.frombytes('RGB',(width,height),last).save(directory/'actual-last-frame.png')
    result={'method':'all_frames_decoded_and_grouped_by_bounded_pixel_difference','video':str(Path(video).resolve()),
        'startSeconds':start,'durationSeconds':duration if duration is not None else media['durationSeconds']-start,
        'decodedFrames':count,'visualGroups':len(groups),'frames':groups,'fps':fps,'crop':crop,
        'maximumChannelDifferenceWithinGroup':max_channel_delta,'allFramesDecoded':True,
        'meaningfulChanges':meaningful_changes,'blackFrames':black_frames,
        'allVisualGroupsReviewed':False,'status':'pending_independent_visual_review'}
    write_json(directory/'frame-coverage.json',result);return result
