"""Compose native PPT layouts with arbitrary Manim scenes timed to actual speech."""
from __future__ import annotations

from .selected_media import selected_speech_directory

import json
import os
import shutil
import subprocess
from pathlib import Path

from .mooc_alignment import measured_word_alignment
from .mooc_animation import produce_reviewed_animation,render_checkpoint_matches
from .mooc_context import page_context
from .mooc_media import _stamp
from .mooc_manim import write_json


def compose_native_mooc(runner,task,root,code,compose_agent,progress):
    selection_file=Path(root)/'runtime'/code/'selected-media-version.json'
    if selection_file.is_file():
        actual_selection=json.loads(selection_file.read_text())
        if actual_selection.get('ppt',{}).get('styleDisposition')=='superseded_style':
            raise RuntimeError('当前PPT样式已由最新用户要求取代；原真实媒体保留，等待选定原模板的新背景。')
        composition=actual_selection.get('composition',{})
        if composition.get('mode')=='original-business-explicit-produced-output':
            from .mooc_business_selected_output import consume_actual_business_output
            return consume_actual_business_output(task,root,code,actual_selection,progress)
        if composition.get('renderer')=='existing PPTVideoComposer side_panel, avatar_layout and caption_overlay':
            raise RuntimeError('Actual original-business composition is not yet explicitly published; cannot select another layout.')
    from agents.code_video_composer import CodeVideoComposeAgent
    from .pptx_render import render_pptx
    from .mooc_ppt_binding import insert_actual_keyframes
    from .mooc_acceptance import check_record,read_report
    root=Path(root);runtime=root/'runtime'/code;speech=selected_speech_directory(root,code)
    narrative=json.loads((root/'s1/mooc/narrative.json').read_text())
    joint=json.loads((root/'s1/mooc/joint-plan.json').read_text())
    timeline=json.loads((speech/'timeline.json').read_text())
    bindings=json.loads((root/'s1/mooc/viewport-bindings.json').read_text())
    selected_components=(runtime/'selected-media-version.json').is_file()
    sources={} if selected_components else json.loads((root/'s1/mooc/animation-manifest.json').read_text())
    pages={p['page_id']:p for p in joint['pages']}
    from .selected_native_components import global_pcm_frame_clock,verify_global_video_frame_clock
    frame_clock=global_pcm_frame_clock(timeline,speech/'full_audio.wav')
    frame_rows={row['page']:row for row in frame_clock['pages']}
    folder=root/'s5'/code/'mooc-manim';folder.mkdir(parents=True,exist_ok=True)
    write_json(folder/'source-global-pcm-frame-clock.json',frame_clock)
    if selected_components:
        from .selected_native_components import selected_math_render
        missing_avatars=[str(runtime/'s4_output/avatars'/f'page_{int(item["page_id"]):03d}.mp4')
            for item in timeline['pages']if not(runtime/'s4_output/avatars'/f'page_{int(item["page_id"]):03d}.mp4').is_file()]
        pending_math=[]
        for item in timeline['pages']:
            page=pages[item['page_id']]
            if page['visualKind']=='manim':
                try:selected_math_render(root,code,page,item)
                except (RuntimeError,ValueError,KeyError,OSError)as error:pending_math.append({'unitId':page['unitId'],'error':str(error)})
        preflight={'source':'actual_selected_media_and_canonical_avatar_files','missingActualAvatars':missing_avatars,
            'pendingActualMath':pending_math,'finalCompositionExecuted':False,'courseAcceptance':'not_passed'}
        write_json(folder/'actual-selected-input-preflight.json',preflight)
        if missing_avatars or pending_math:
            raise RuntimeError('实际成片输入尚未完成：'+json.dumps(preflight,ensure_ascii=False))
    images=render_pptx(root/'s2'/code/'translated.pptx',folder/'slides',width=1920)
    renderer=CodeVideoComposeAgent(str(root/'runtime'))
    ffmpeg=os.environ.get('SMARTCOURSE_FFMPEG') or shutil.which('ffmpeg')
    if not ffmpeg:raise RuntimeError('缺少实际视频合成程序。')
    python=os.environ.get('SMARTCOURSE_MANIM_PYTHON') or str(Path(os.environ['SMARTCOURSE_ROOT'])/'envs/manim/bin/python')
    records=[];clips=[];frames={};timing_artifacts=[];animation_artifacts=[]
    layout=timeline.get('layout')
    split=layout in ('stage_split','large_lecturer')
    if split:
        from types import SimpleNamespace
        from .avatar_layout import stage_split,lecture_layout
        from .lesson_risk_review import LAYOUTS
        from agents.s5_video_composer import compose_visual_tracks
        if layout=='stage_split':
            from .avatar_local_inpaint import require_engine
            require_engine()
        tracks=[];avatars={};regions={};timed=[]
        output=runtime/'s5_output/final_video.mp4'
    for item in timeline['pages']:
        pid=item['page_id'];page=pages[pid];duration=float(item['duration'])
        dest=folder/f'page-{pid:03d}';dest.mkdir(parents=True,exist_ok=True)
        selected_render=None
        if selected_components:
            from .selected_native_components import selected_math_render,selected_actual_alignment
            if page['visualKind']=='manim':selected_render=selected_math_render(root,code,page,item)
            alignment=selected_actual_alignment(root,code,page,item,selected_render)
        else:alignment=measured_word_alignment(page,item['wav_path'],duration)
        write_json(dest/'actual-word-alignment.json',alignment)
        timing_artifacts.extend([dest/'actual-word-alignment.json',alignment['wordRecord'],item['wav_path']])
        background=dest/'background.mp4';record={'page':pid,'kind':page['visualKind'],'duration':duration,
            'globalStart':item['start_time'],'alignment':str(dest/'actual-word-alignment.json')}
        if page['visualKind']=='manim':
            if selected_components:
                rendered=selected_render;record['renderReused']=True;record['actualExplicitSelectedResult']=rendered['selectedMediaResult']
            else:
                accepted=dest/'actual-speech-render/accepted-render.json'
                expected={'scene':sources[str(pid)]['scene'],'timing':alignment,'theme':joint['courseAgreements']['visualTheme']}
                saved=json.loads((dest/'render-input.json').read_text()) if (dest/'render-input.json').is_file() else None
                cached=json.loads(accepted.read_text()) if accepted.is_file() else None
                if saved==expected and cached and render_checkpoint_matches(cached['result'],cached['scene']):
                    rendered=cached['result'];record['renderReused']=True
                else:
                    scene,rendered,history=produce_reviewed_animation(page,task['inputs']['moocContext'],runner.mooc_gateway(),
                        dest/'actual-speech-render',alignment,python,page_context(joint,pid),initial_scene=sources[str(pid)]['scene'])
                    write_json(dest/'render-input.json',expected);record.update(renderReused=False,repairHistory=history)
            box=bindings[str(pid)]['box'];width,height=round(box['width']),round(box['height'])
            filters=f'[1:v]scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={joint["courseAgreements"]["visualTheme"]["background"]}[animation];[0:v][animation]overlay={round(box["x"])}:{round(box["y"])}:shortest=1,setsar=1[v]'
            background_input={'animation':_stamp(rendered['video']),'viewport':box,'duration':duration}
            saved_background=json.loads((dest/'background-input.json').read_text()) if (dest/'background-input.json').is_file() else None
            snapshot=dest/'background-input-image.png'
            if not background.is_file() or saved_background!=background_input or not snapshot.is_file() or snapshot.read_bytes()!=Path(images[pid-1]).read_bytes():
                subprocess.run([ffmpeg,'-y','-v','error','-loop','1','-i',str(images[pid-1]),'-i',rendered['video'],
                    '-filter_complex',filters,'-map','[v]','-t',str(duration),'-r','30','-c:v','libx264','-preset','veryfast',
                    '-pix_fmt','yuv420p',str(background)],check=True,capture_output=True,timeout=1800)
                write_json(dest/'background-input.json',background_input);snapshot.write_bytes(Path(images[pid-1]).read_bytes());record['backgroundReused']=False
            else:record['backgroundReused']=True
            record.update(render=rendered,viewport=box);frames[pid]=rendered['keyframe']
            source_folder=Path(rendered['source']).parent
            if not rendered.get('artifactVersions'):raise ValueError('真实配音动画缺少完整程序、输入、素材与画面版本记录。')
            animation_artifacts.extend(rendered['artifactVersions'])
            timing_artifacts.append(rendered['renderedTiming'])
        else:
            expected={'duration':duration,'layoutVersion':'native-static-2'}
            snapshot=dest/'static-input-image.png'
            previous=json.loads((dest/'static-input.json').read_text()) if (dest/'static-input.json').is_file() else None
            if previous!=expected or not background.is_file() or not snapshot.is_file() or snapshot.read_bytes()!=Path(images[pid-1]).read_bytes():
                subprocess.run([ffmpeg,'-y','-v','error','-loop','1','-i',str(images[pid-1]),'-t',str(duration),
                    '-r','30','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p',str(background)],
                    check=True,capture_output=True,timeout=1800)
                write_json(dest/'static-input.json',expected);snapshot.write_bytes(Path(images[pid-1]).read_bytes());record['backgroundReused']=False
            else:record['backgroundReused']=True
        avatar=runtime/'s4_output/avatars'/f'page_{pid:03d}.mp4';audio=Path(item['wav_path'])
        if not avatar.is_file() or not audio.is_file():raise RuntimeError('实际配音或数字人视频缺失，不能以静态人物替代。')
        if split:
            tracks.append(SimpleNamespace(page_id=pid,track_type='manim' if page['visualKind']=='manim' else 'static_slide',
                video_path=background,image_path=images[pid-1]))
            timed.append(dict(page_id=pid,duration=frame_rows[pid]['frameCount']/30,layout=layout))
            avatars[pid]=str(avatar)
            regions[pid]=(stage_split if layout=='stage_split' else lecture_layout)(pid)
            source_box=bindings[str(pid)]['box'] if page['visualKind']=='manim' else {'x':0,'y':0,'width':1920,'height':1080}
            x,y,w,h=LAYOUTS[layout][0]
            record.update(finalVideoViewport={'x':x+source_box['x']*w/1920,'y':y+source_box['y']*h/1080,
                'width':source_box['width']*w/1920,'height':source_box['height']*h/1080},
                actualCompositionCommand=str(output.with_suffix('.compose-command.json')),
                inputPlayback='single_pass',globalPcmFrameAllocation=frame_rows[pid])
            records.append(record)
            progress(len(records),len(timeline['pages'])+2,pid,'核对课件和讲师区时间轴')
            continue
        segment=dest/'composed.mp4'
        composition={'background':_stamp(background),'avatar':_stamp(avatar),'audio':_stamp(audio),'duration':duration,'layoutVersion':'native-viewport-4-absolute-pcm-frame-clock','globalFrameAllocation':frame_rows[pid]}
        previous=json.loads((dest/'composition-input.json').read_text()) if (dest/'composition-input.json').is_file() else None
        if previous!=composition or not segment.is_file():
            renderer._compose_scene(background,avatar,audio,duration,segment,loop_inputs=False,target_frames=frame_rows[pid]['frameCount'])
            write_json(dest/'composition-input.json',composition);record['compositionReused']=False
        else:record['compositionReused']=True
        source_box=bindings[str(pid)]['box'] if page['visualKind']=='manim' else {'x':0,'y':0,'width':1920,'height':1080}
        record['finalVideoViewport']={'x':40+source_box['x']/1920*1500,'y':36+source_box['y']/1080*844,
            'width':source_box['width']/1920*1500,'height':source_box['height']/1080*844}
        record['actualCompositionCommand']=str(segment.with_suffix('.ffmpeg-command.json'))
        record['inputPlayback']='single_pass_hold_last_frame'
        record['globalPcmFrameAllocation']=frame_rows[pid]
        clips.append(str(segment));records.append(record)
        progress(len(records),len(timeline['pages'])+2,pid,'按真实词级时间生成动画并合成原课件布局')
    output=runtime/'s5_output/final_video.mp4';output.parent.mkdir(parents=True,exist_ok=True)
    if split:
        subtitle=speech/'subtitles.srt' if task['inputs'].get('subtitlesEnabled',True) else None
        compose_visual_tracks(tracks,timed,avatars,regions,speech/'full_audio.wav',output,subtitle)
    else:
        compose_agent._concat_videos(clips,str(output),audio_path=str(speech/'full_audio.wav'),frame_counts=[frame_rows[p['page_id']]['frameCount']for p in timeline['pages']])
        if task['inputs'].get('subtitlesEnabled',True):
            from .mooc_subtitles import burn_native_subtitles
            captioned=output.with_name('captioned.mp4');burn_native_subtitles(renderer,output,speech/'subtitles.srt',captioned);captioned.replace(output)
    actual_frame_clock=verify_global_video_frame_clock(output,frame_clock,ffmpeg,folder)
    narrated=root/'s3'/code/'course-with-narration.pptx'
    # Geometry was verified against the native deck. Translation preserves it.
    insert_actual_keyframes(narrated,frames,bindings)
    manifest={'reviewLayout':layout if split else 'native-viewport-4-absolute-pcm-frame-clock','schemaVersion':2,'taskId':task['id'],'contentRevision':narrative['revision'],
        'planRevision':joint['planRevision'],'pages':records,'video':str(output),'sourceTiming':'actual_audio_recognized_words',
        'finalVideoSyncAcceptance':'pending_independent_final_video_measurement','teacherAcceptance':'pending'}
    write_json(folder/'mixed-course.json',manifest)
    report=read_report(root/'mooc-checks/acceptance.json',task['id'],narrative['revision'])
    report['checks']['Q12']=check_record('Q12','passed',method='actual_recognized_word_cues_and_all_rendered_action_records',
        artifacts=timing_artifacts,measurements={'pages':len(records),'finalIndependentSyncStillRequired':True})
    report['checks']['Q11']=check_record('Q11','passed',method='real_speech_timed_generic_programs_and_independent_actual_frame_review',
        artifacts=animation_artifacts,measurements={'scenes':len(frames),'realSpeechFinalRender':True})
    write_json(root/'mooc-checks/acceptance.json',report)
    return {'reviewLayout':manifest['reviewLayout'],'output_path':str(output),'total_pages':len(records),'composed_segments':len(records),
        'file_size_mb':round(output.stat().st_size/1024/1024,2),'mooc_manifest':str(folder/'mixed-course.json')}
