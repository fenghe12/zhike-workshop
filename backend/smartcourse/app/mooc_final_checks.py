"""Mandatory actual final-frame, caption, avatar and motion review orchestration."""
from __future__ import annotations

from .selected_media import selected_speech_directory

import copy
import json
import os
import re
import subprocess
from pathlib import Path

from .mooc_manim import write_json
from .mooc_acceptance import check_record,read_report,AcceptanceError
from .mooc_media import _stamp
from .mooc_business_layout import actual_final_business_layout


def inspect_final_teaching_frames(root,code,video,gateway):
    from .authoring_gateway import independent_review_route
    route=independent_review_route(gateway)
    from .mooc_video_frames import decode_visual_groups,select_required_visual_states
    from .mooc_review import inspect_animation_frames
    from .mooc_context import page_context
    root=Path(root);directory=root/'mooc-checks/final-visual'/code;directory.mkdir(parents=True,exist_ok=True)
    joint=json.loads((root/'s1/mooc/joint-plan.json').read_text())
    timeline=json.loads((selected_speech_directory(root,code)/'timeline.json').read_text())
    mixed=json.loads((root/'s5'/code/'mooc-manim/mixed-course.json').read_text())
    records={p['page']:p for p in mixed['pages']};results=[];issues=[]
    layout=actual_final_business_layout(root,code);board=layout['nativePptRegion'];board_w,board_h=board[2:]
    for page in joint['pages']:
        pid=page['page_id'];actual=next(p for p in timeline['pages'] if p['page_id']==pid)
        folder=directory/f'page-{pid:03d}';folder.mkdir(parents=True,exist_ok=True)
        coverage=decode_visual_groups(video,folder/'all-actual-frames',start=float(actual['start_time']),
            duration=float(actual['duration']),crop=tuple(board))
        if page['visualKind']=='manim':
            source=records[pid]['render'];execution=source['renderedTiming']
            if source.get('actualInputSchema')in {'parameterized-current-codex-math-v1','blue-math-parameterized-current-v1'}:
                actual_input=json.loads(Path(source['input']).read_text())
                canonical=(actual_input['canonicalPage']if source['actualInputSchema']=='parameterized-current-codex-math-v1'else page)
                scene={'sceneId':page['unitId'],'title':canonical['title'],'objects':canonical['visualObjects'],'steps':canonical['actions'],
                    'actualRuntimeInput':source['input'],'declarationScope':'Actual canonical object/action map retained inside the executed parameterized input; no fake executed scene file.'}
            else:scene=json.loads(Path(source['scene']).read_text())
        else:
            scene={'sceneId':page['unitId'],'title':page['title'],'objects':page['visualObjects'],'steps':[]}
            execution=folder/'actual-static-playback.json'
            write_json(execution,{'events':[],'source':'actual_final_video_static_native_ppt_region',
                'actualFramesDecoded':coverage['decodedFrames'],'duration':actual['duration']})
        actual_speech=Path(records[pid]['alignment'])
        if not actual_speech.is_file():raise ValueError('The current actual composition lacks its original measured voice/state alignment record.')
        coverage,selected=select_required_visual_states(coverage,page,json.loads(actual_speech.read_text()),json.loads(Path(execution).read_text()))
        rendered={'frames':selected,'frameCoverage':coverage,'renderedTiming':str(execution),'timing':str(actual_speech)}
        teaching_context=page_context(joint,pid)
        teaching_context['actualFinalLayout']={'frameScope':'actual_final_native_ppt_region','boardPixels':[board_w,board_h],
            'unitVisualKind':page['visualKind'],'manimViewportInNativePpt':records[pid].get('viewport'),
            'actualStateSelectionTimingSource':str(actual_speech),'independentFinal10PointSyncScope':'separate fresh final-video audio/pixel measurements',
            'instruction':'该实际画面包含课件背景及其中的动画区域。将具体问题分别定位到动画、课件背景或共同教学内容。'}
        viewport=records[pid].get('viewport')
        if viewport:
            teaching_context['actualFinalLayout']['actualManimViewportInBoard']={
                'x':viewport['x']/1920*board_w,'y':viewport['y']/1080*board_h,
                'width':viewport['width']/1920*board_w,'height':viewport['height']/1080*board_h}
        review=inspect_animation_frames(scene,rendered,teaching_context,gateway,folder/'independent-visual-review')
        issues.extend({**issue,'page':pid,'globalTime':float(actual['start_time'])+issue['time']} for issue in review['issues'])
        black_intervals=[]
        for frame in coverage.get('blackFrames',[]):
            if black_intervals and frame==black_intervals[-1][1]+1:black_intervals[-1][1]=frame
            else:black_intervals.append([frame,frame])
        for first,last in black_intervals:
            group=next(row for row in coverage['frames']if row['startFrame']<=first<=row['endFrame'])
            issues.append({'page':pid,'time':first/30,'endTime':(last+1)/30,'blackFrameCount':last-first+1,
                'globalTime':float(actual['start_time'])+first/30,
                'frameId':group['id'],'message':'实际教学区域出现完整黑帧，需修订并重新检查。','correction':'检查对应真实片段的画面来源、渲染和合成。'})
        results.append({'page':pid,'kind':page['visualKind'],'sourceVideo':str(video),'frameCoverage':review['frameCoverage'],
            'review':str(folder/'independent-visual-review/visual-review.json'),'status':review['status']})
        write_json(directory/'progress.json',{'reviewedPages':len(results),'actualPages':len(joint['pages']),'issues':issues})
    result={'method':'all_frames_decoded_and_all_sentence_action_states_independently_reviewed',
        'independentReviewRoute':route,'video':str(video),'videoVersion':_stamp(video),
        'actualPages':len(joint['pages']),'pages':results,'issues':issues,'passed':not issues,
        'allFramesDecoded':all(p['frameCoverage'].get('allFramesDecoded') for p in results),
        'allVisualGroupsReviewed':all(p['frameCoverage'].get('allVisualGroupsReviewed') for p in results),
        'allRequiredVisualStatesReviewed':all(p['frameCoverage'].get('allRequiredVisualStatesReviewed') for p in results)}
    write_json(directory/'complete-final-visual-review.json',result);return result


def inspect_avatar_anomalies(root,code,video):
    root=Path(root);directory=root/'mooc-checks/final-avatar'/code;directory.mkdir(parents=True,exist_ok=True)
    ffmpeg=os.environ.get('SMARTCOURSE_FFMPEG','ffmpeg')
    log=directory/'actual-avatar-decode.log'
    layout=actual_final_business_layout(root,code);x,y,w,h=layout['avatarRegion']
    with log.open('w') as stream:
        completed=subprocess.run([ffmpeg,'-v','info','-threads','2','-i',str(video),'-an','-vf',
            f'crop={w}:{h}:{x}:{y},blackdetect=d=0.03:pic_th=0.98:pix_th=0.1,freezedetect=n=-60dB:d=2',
            '-f','null','-'],stdout=subprocess.DEVNULL,stderr=stream)
    if completed.returncode:raise RuntimeError('实际人物区域完整解码失败。')
    text=log.read_text();issues=[]
    for match in re.finditer(r'black_start:([\d.]+) black_end:([\d.]+) black_duration:([\d.]+)',text):
        issues.append({'start':float(match[1]),'end':float(match[2]),'message':'实际人物区域出现黑帧。'})
    frozen=[];active=None
    for line in text.splitlines():
        start=re.search(r'freeze_start: ([\d.]+)',line);end=re.search(r'freeze_end: ([\d.]+)',line)
        if start:active=float(start[1])
        if end and active is not None:frozen.append((active,float(end[1])));active=None
    if active is not None:
        from .mooc_acceptance import inspect_media
        frozen.append((active,inspect_media(video)['durationSeconds']))
    alignment=json.loads((root/'mooc-checks/final-sync'/code/'independent-final-alignment.json').read_text())
    for start,end in frozen:
        spoken=sum(max(0,min(end,w['end'])-max(start,w['start'])) for w in alignment['words'])
        if spoken>.4:issues.append({'start':start,'end':end,'recognizedSpeechSeconds':spoken,'message':'实际说话期间人物区域持续停帧。'})
    from .mooc_acceptance import inspect_media
    stream=next(s for s in inspect_media(video)['streams'] if s['codec_type']=='video')
    board=layout['nativePptRegion'];avatar=layout['avatarRegion'];captions=layout['captionRegion']
    def intersects(a,b):return max(a[0],b[0])<min(a[0]+a[2],b[0]+b[2]) and max(a[1],b[1])<min(a[1]+a[3],b[1]+b[3])
    inside=all(x>=0 and y>=0 and x+w<=stream['width'] and y+h<=stream['height'] for x,y,w,h in (board,avatar,captions))
    disjoint=not intersects(board,avatar) and not intersects(board,captions) and not intersects(avatar,captions)
    if not inside or not disjoint:issues.append({'message':'实际视频尺寸中的教学、人物或字幕区域超出边界或相互覆盖。'})
    result={'method':'actual_avatar_region_all_frames_black_and_freeze_detection','video':str(video),
        'videoVersion':_stamp(video),'issues':issues,'passed':not issues,'layout':{'nativePptRegion':board,
            'avatarRegion':avatar,'captionRegion':captions,
            'regionsInsideActualVideo':inside,'actualTeachingRegionAndAvatarRegionDoNotOverlap':disjoint,
            'actualVideoDimensions':[stream['width'],stream['height']]},'decodedLog':str(log)}
    write_json(directory/'avatar-anomaly-review.json',result);return result


def independent_lip_review(root,code,video):
    root=Path(root);directory=root/'mooc-checks/final-lips'/code;directory.mkdir(parents=True,exist_ok=True)
    project=Path(os.environ['SMARTCOURSE_ROOT']);python=project/'envs/flashhead/bin/python'
    env=os.environ.copy();env.update(CUDA_VISIBLE_DEVICES='',PYTHONDONTWRITEBYTECODE='1',
        PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    for key in ('TMPDIR','TMP','TEMP'):env[key]=str(directory/'tmp')
    (directory/'tmp').mkdir(exist_ok=True)
    command=[str(python),'-B','-m','app.mooc_lip_sync','--video',str(video),'--directory',str(directory),
        '--avatar-region',*map(str,actual_final_business_layout(root,code)['avatarRegion'])]
    with (directory/'execution.log').open('ab') as log:
        completed=subprocess.run(command,env=env,stdout=log,stderr=log)
    path=directory/'lip-sync-review.json'
    if not path.is_file():raise RuntimeError('独立唇形检查未返回实际测量记录，请查看该讲 execution.log。')
    result=json.loads(path.read_text())
    if result.get('scope')!='actual_final_video_all_windows' or Path(result.get('source','')).resolve()!=Path(video).resolve():
        raise ValueError('唇形检查范围或实际视频版本不一致。')
    if result.get('videoVersion')!=_stamp(video):raise ValueError('唇形检查没有读取当前最终视频版本。')
    if completed.returncode and result.get('passed'):raise ValueError('唇形检查进程失败，不能填写通过。')
    return result


def review_complete_final_media(task,root,code,video,gateway):
    from .authoring_gateway import independent_review_route
    route=independent_review_route(gateway)
    from .mooc_caption_review import inspect_final_captions
    root=Path(root);narrative=json.loads((root/'s1/mooc/narrative.json').read_text())
    report=read_report(root/'mooc-checks/acceptance.json',task['id'],narrative['revision']);failures=[]
    for identifier,function,filename in [('Q14',lambda:inspect_final_captions(root,code,video,gateway),root/'mooc-checks/final-captions'/code/'caption-review.json'),
            ('Q09',lambda:inspect_final_teaching_frames(root,code,video,gateway),root/'mooc-checks/final-visual'/code/'complete-final-visual-review.json')]:
        try:
            result=function();issues=result['issues']
            artifacts=[video,filename]
            if identifier=='Q14':
                artifacts.extend([selected_speech_directory(root,code)/'subtitles.srt',
                                  root/'runtime'/code/'s5_output/actual-subtitles.ass'])
                style=selected_speech_directory(root,code)/'subtitle-style.json'
                if style.is_file():artifacts.append(style)
            report['checks'][identifier]=check_record(identifier,'failed' if issues else 'passed',method=result['method'],
                artifacts=artifacts,issues=issues,measurements={k:v for k,v in result.items() if k not in {'pages','records','issues'}})
            failures.extend(issues)
        except Exception as error:
            issue={'checkId':identifier,'message':str(error)};failures.append(issue)
            report['checks'][identifier]=check_record(identifier,'failed',method='actual_final_media_review_failed',artifacts=[video],issues=[issue])
        write_json(root/'mooc-checks/acceptance.json',report)
    try:
        anomalies=inspect_avatar_anomalies(root,code,video);lips=independent_lip_review(root,code,video)
        issues=anomalies['issues']+lips['issues'];failures.extend(issues)
        report['checks']['Q15']=check_record('Q15','failed' if issues else 'passed',
            method='actual_all_window_syncnet_all_avatar_frames_and_disjoint_final_layout',
            artifacts=[video,root/'mooc-checks/final-avatar'/code/'avatar-anomaly-review.json',root/'mooc-checks/final-lips'/code/'lip-sync-review.json'],
            issues=issues,measurements={'syncWindows':len(lips['windows']),'allAvatarFramesDecoded':True,'layout':anomalies['layout']})
    except Exception as error:
        issue={'checkId':'Q15','message':str(error)};failures.append(issue)
        report['checks']['Q15']=check_record('Q15','failed',method='actual_avatar_final_review_failed',artifacts=[video],issues=[issue])
    report['status']='lecture_final_checks_failed' if failures else 'all_lecture_automatic_checks_passed'
    write_json(root/'mooc-checks/acceptance.json',report)
    write_json(root/'mooc-checks'/f'final-review-issues-{code}.json',{'video':str(video),'issues':failures,'revision':narrative['revision']})
    if failures:raise AcceptanceError('最终成片独立检查',[str(i.get('message',i)) for i in failures[:12]])
    return report
