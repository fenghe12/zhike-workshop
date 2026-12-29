"""Actual selected mathematical and voice inputs for the canonical native composer."""
from pathlib import Path
import json
from .config import configured_persistent_storage_root
from .selected_media import selected_speech_paths


def selected_math_render(root,code,page,images):
    from .mooc_qualified_revision_assets import selected_qualified_component_math
    qualified=selected_qualified_component_math(root,code,page,images)
    if qualified is not None:return qualified
    paths=selected_speech_paths(root,code)
    selection=json.loads(paths['selection'].read_text());math=selection.get('math',{})
    if math.get('resultSchema')=='actual-normal-retained-math-source-v1':
        from .mooc_normal_retained_math import selected_normal_retained_math
        return selected_normal_retained_math(root,code,page,images,selection,paths)
    if math.get('requiresNewBackgroundBinding')is True:
        raise RuntimeError('实际数学前景和词时已保留；最新模板的背景绑定尚待完成，不能选择旧背景成品。')
    if math.get('resultSchema')=='parameterized-current-codex-math-v1':
        from .selected_parameterized_math import selected_parameterized_math
        return selected_parameterized_math(root,code,page,images,selection,paths)
    if math.get('independentAcceptance')!='passed':
        raise RuntimeError('所选最终数学动画尚未完成真实独立审查；禁止重新生成旧场景或选用阶段版本。')
    unit=page['unitId'];selected=math.get('selectedFinalRenders') or {};keyframes=math.get('selectedFinalKeyframes') or {};checks=math.get('independentChecks') or {}
    if unit not in selected or unit not in keyframes or unit not in checks:
        raise RuntimeError('当前单元缺少明确选用的数学视频、关键帧或独立检查文件。')
    record=Path(selected[unit]);review=Path(checks[unit]);value=json.loads(record.read_text());judgment=json.loads(review.read_text())
    if value.get('localLayoutRevision') == 'v2_root_white_window_and_input_x_roles' or value.get('revision') in {'selected-template-version02-three-measured-sync-corrections', 'selected-template-version03-actual-object-signal-delays'}:
        from .selected_template_math import select_template_math
        return select_template_math(root, code, page, images, selection, record, value)
    if judgment.get('actualReviewerAgent')!='/root' or judgment.get('mathSubcheckAcceptance')!='passed' or judgment.get('issues'):
        raise RuntimeError('最终数学来源未获指定独立审阅者实际通过。')
    if Path(judgment['actualResultRecord']).resolve()!=record.resolve():raise RuntimeError('数学独立检查对应其他实际版本。')
    if value.get('status')!='rendered_actual_frame_clock_verified':raise RuntimeError('所选数学结果不是当前已实际验证的全局PCM帧版本。')
    if Path(value['sourceAudio']).resolve()!=Path(images['wav_path']).resolve():raise RuntimeError('数学视频对应其他页音频。')
    if Path(value['sourceWordTimings']).resolve()!=Path(images['wav_path']).with_suffix('.words.json').resolve():raise RuntimeError('数学视频对应其他词时版本。')
    keyframe=Path(keyframes[unit]);timing=Path(value['timing']);events=record.parent/'rendered-events.json';input_file=Path(value['input']);data=json.loads(input_file.read_text());source=Path(value['source'])
    if keyframe.resolve()!=Path(value['keyframe']).resolve():raise RuntimeError('数学关键帧与实际视频版本不一致。')
    required=[record,review,source,input_file,timing,events,Path(value['video']),keyframe,Path(value['frameManifest']),Path(value['sourceAudio']),Path(value['sourceWordTimings']),Path(data['background'])]
    persistent=configured_persistent_storage_root()
    if any(not p.is_file() or not p.resolve().is_relative_to(persistent) for p in required):raise RuntimeError('所选数学实际文件缺失或不属于持久化目录。')
    if abs(float(value['actualAudioSeconds'])-float(images['duration']))>1e-6:raise RuntimeError('数学实际音频时长不同于当前配音。')
    result={**value,'actualInputSchema':'blue-math-parameterized-current-v1','scene':str(input_file),'renderedTiming':str(events),'review':str(review),
        'audio':value['sourceAudio'],'words':value['sourceWordTimings'],'audioDuration':value['actualAudioSeconds'],
        'actualComposerAdapter':'explicit rendered_actual_frame_clock_verified schema; original selected result is unchanged',
        'selectedMediaResult':str(record),'selectedMediaManifest':str(paths['selection']),
        'artifactVersions':{str(p):{'bytes':p.stat().st_size,'modifiedNs':p.stat().st_mtime_ns}for p in required}}
    return result


def selected_actual_alignment(root,code,page,item,rendered=None):
    from .mooc_caption_review import read_srt
    paths=selected_speech_paths(root,code)
    audio=Path(item['wav_path']).resolve();words=audio.with_suffix('.words.json')
    if audio.parent!=paths['directory']/'segments':raise RuntimeError('实际页音频不属于所选语音目录。')
    raw=json.loads(words.read_text());captions=read_srt(paths['subtitles']);start=float(item['start_time']);end=float(item['end_time']);duration=float(item['duration'])
    rows=[row for row in captions if row['start']>=start-1e-6 and row['end']<=end+1e-6]
    if [row['text']for row in rows]!=[s['text']for s in page['sentences']]:raise RuntimeError('所选实际字幕与当前单元逐句原文不一致。')
    sentence_times=[{'id':s['id'],'text':s['text'],'start':r['start']-start,'end':r['end']-start,
        'actualGlobalStart':r['start'],'actualGlobalEnd':r['end']}for s,r in zip(page['sentences'],rows)]
    alignment={'duration':duration,'steps':[],'sentences':sentence_times,'words':raw['words'],
        'source':raw['method'],'wordRecord':str(words),'realSpeechMeasured':True,
        'actualSelectedMediaManifest':str(paths['selection']),
        'independentVoiceChecks':json.loads(paths['selection'].read_text())['audioIndependentChecks'],
        'method':'actual_original_ASR_words_and_independently_verified_caption_times_not_estimated_storyboard',
        'finalVideoSynchronizationAcceptance':'pending'}
    if page['visualKind']=='manim':
        if rendered is None:raise RuntimeError('动态单元缺少明确选用并通过独立检查的真实数学视频。')
        if rendered.get('actualQualifiedCurrentMathematicalRecord'):
            from .mooc_qualified_revision_assets import selected_qualified_component_math
            current=selected_qualified_component_math(root,code,page,item)
            if(current is None or current['actualQualifiedCurrentMathematicalRecord']!=rendered['actualQualifiedCurrentMathematicalRecord']or
               current['actualWordAlignment']!=rendered['actualWordAlignment']or
               Path(current['sourceAudio']).resolve()!=audio or Path(current['sourceWordTimings']).resolve()!=words):
                raise RuntimeError('明确qualified数学来源与本次真实Root审阅的当前音频/词时不一致。')
            retained=current['actualCurrentAlignmentView']
            if retained['words']!=raw['words']or retained['sentences']!=sentence_times:
                raise RuntimeError('本次qualified真实逐句/词时映射与当前字幕和PCM页区间不一致。')
            alignment.update(steps=retained['steps'],bindings=retained['bindings'],
                actualMathematicalTiming=current['timing'],actualQualifiedCurrentAlignment=current['actualWordAlignment'],
                actualQualifiedCurrentMathematicalRecord=current['actualQualifiedCurrentMathematicalRecord'],
                actualOriginalTimingAndRendererRetainedAsHistory=True)
            return alignment
        if rendered.get('actualNormalRetainedMathSourceRegistry'):
            retained=rendered.get('actualCurrentAlignmentView')
            if not isinstance(retained,dict):raise RuntimeError('明确normal数学来源缺少真实已审timing/events的当前只读词时视图。')
            if Path(retained['wordRecord']).resolve()!=words or retained['words']!=raw['words']or [s['id']for s in retained['steps']]!=[a['id']for a in page['actions']]:
                raise RuntimeError('本次普通数学词时与真实当前页raw/全部原动作不一致。')
            alignment.update(steps=retained['steps'],bindings=retained.get('bindings',[]),
                actualMathematicalTiming=rendered['timing'],actualRetainedNormalAlignment=rendered['actualWordAlignment'],
                actualOriginalGlobalScheduleFieldsAreHistorical=True)
            return alignment
        actual=json.loads(Path(rendered['timing']).read_text())
        if Path(actual['audioSource']).resolve()!=audio or Path(actual['wordSource']).resolve()!=words or actual.get('realSpeechMeasured')is not True:
            raise RuntimeError('数学词时来源不属于当前明确选用的实际音频。')
        if [a['id']for a in page['actions']]!=[s['id']for s in actual['steps']]:raise RuntimeError('数学动作与原动作编号不一致。')
        bindings=actual['bindings']
        for action,binding in zip(page['actions'],bindings):
            raw_unchanged=(binding.get('rawAsrUnmodified')if rendered.get('actualInputSchema')=='parameterized-current-codex-math-v1'else binding.get('originalASRUnchanged'))
            if action['id']!=binding['actionId']or action['triggerText']!=binding['originalTriggerText']or raw_unchanged is not True:
                raise RuntimeError('实际数学定位记录改变原动作或原ASR。')
        alignment.update(steps=actual['steps'],bindings=bindings,actualMathematicalTiming=str(rendered['timing']))
    return alignment


def global_pcm_frame_clock(timeline,full_audio):
    from fractions import Fraction
    import wave
    with wave.open(str(full_audio))as pcm:
        sample_rate=pcm.getframerate();full_samples=pcm.getnframes()
    total=0;previous=0;rows=[]
    for item in timeline['pages']:
        with wave.open(str(item['wav_path']))as pcm:
            if pcm.getframerate()!=sample_rate:raise RuntimeError('Global PCM clock needs the actual same sample rate for all pages.')
            frames=pcm.getnframes()
        start=total;total+=frames;end=round(Fraction(total*30,sample_rate))
        if abs(start/sample_rate-float(item['start_time']))>1e-6 or abs(total/sample_rate-float(item['end_time']))>1e-6:
            raise RuntimeError('Actual PCM page boundaries differ from the selected timeline.')
        rows.append({'page':item['page_id'],'actualPcmStartSample':start,'actualPcmEndSample':total,
            'sampleRate':sample_rate,'globalStartFrame':previous,'globalEndFrameExclusive':end,
            'frameCount':end-previous,'videoSeconds':(end-previous)/30,'audioSeconds':frames/sample_rate,
            'startBoundaryMinusAudioSeconds':previous/30-start/sample_rate,
            'endBoundaryMinusAudioSeconds':end/30-total/sample_rate})
        previous=end
    if total!=full_samples:raise RuntimeError('Actual page PCM counts differ from selected full audio.')
    return {'method':'nearest global30fps frame boundaries derived from actual integer PCM samples',
        'pages':rows,'totalFrames':previous,'fullAudio':str(full_audio),'actualAudioSamples':full_samples,
        'sampleRate':sample_rate,'actualAudioSeconds':full_samples/sample_rate,
        'targetVideoSeconds':previous/30,'actualFinalMovieMeasured':False}


def verify_global_video_frame_clock(video,clock,ffmpeg,directory):
    import subprocess
    directory=Path(directory);packets=directory/'actual-final-video-frame-packets.json'
    import os
    probe=os.environ.get('SMARTCOURSE_FFPROBE')
    if not probe or not Path(probe).is_file():raise RuntimeError('Actual final frame verification needs explicitly configured FFprobe.')
    command=[probe,'-v','error','-select_streams','v:0',
        '-show_entries','packet=pts_time','-show_packets','-of','json',str(video)]
    result=subprocess.run(command,capture_output=True,text=True,check=True)
    packets.write_text(result.stdout)
    timestamps=sorted(float(p['pts_time'])for p in json.loads(result.stdout)['packets'])
    if len(timestamps)!=clock['totalFrames']or any(abs(t-index/30)>.00001 for index,t in enumerate(timestamps)):
        raise RuntimeError('Actual final encoded frame timestamps/count do not match the absolute PCM global30fps frame clock.')
    actual=[]
    for row in clock['pages']:
        first=timestamps[row['globalStartFrame']];last=timestamps[row['globalEndFrameExclusive']-1]+1/30
        actual.append({**row,'actualFinalVideoStartSeconds':first,'actualFinalVideoEndExclusiveSeconds':last,
            'actualStartMinusPcmSeconds':first-row['actualPcmStartSample']/row['sampleRate'],
            'actualEndMinusPcmSeconds':last-row['actualPcmEndSample']/row['sampleRate']})
    report={'method':'actual final MP4 video packet PTS/count compared with selected integer PCM boundaries',
        'video':str(video),'actualFrames':len(timestamps),'pages':actual,'rawActualPacketTimes':str(packets),
        'final10PointIndependentSyncAcceptance':'pending','teacherAcceptance':'pending_user'}
    (directory/'actual-final-global-frame-clock.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return report
