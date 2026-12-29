"""Revise actual final-video defects, then repeat independent final checks."""
from __future__ import annotations

from .selected_media import selected_speech_directory

import copy
import json
import os
import shutil
from pathlib import Path

from .mooc_acceptance import AcceptanceError,inspect_final_duration,read_report,check_record,sync_check,require_lecture_acceptance
from .mooc_manim import write_json
from .mooc_media import _stamp


def repair_actual_caption_times(root,code,video,directory):
    from .mooc_caption_review import read_srt
    from .mooc_subtitles import srt_time
    path=Path(root)/'mooc-checks/final-captions'/code/'caption-review.json'
    if not path.is_file():return None
    report=json.loads(path.read_text());issues=report.get('issues',[])
    if report.get('videoVersion')!=_stamp(video) or not any('字幕边界与最终音轨' in i.get('message','') for i in issues):return None
    subtitle=selected_speech_directory(root,code)/'subtitles.srt';rows=read_srt(subtitle)
    if len(rows)!=len(report['records']):raise ValueError('实际字幕版本与独立边界检查不一致。')
    timeline=json.loads((selected_speech_directory(root,code)/'timeline.json').read_text())
    pages={p['page_id']:p for p in timeline['pages']};updated=[];previous_end=0
    for row,record in zip(rows,report['records']):
        if record['actualSrt']!=row or record.get('page') not in pages:return None
        page=pages[record['page']]
        start=max(previous_end,float(page['start_time']),record['independentSpokenStart'])
        end=min(float(page['end_time']),record['independentSpokenEnd'])
        if not start<end:return None
        updated.append({**row,'start':start,'end':end});previous_end=end
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    shutil.copy2(subtitle,directory/'before-subtitles.srt')
    text='\n\n'.join(f'{i}\n{srt_time(row["start"])} --> {srt_time(row["end"])}\n{row["text"]}' for i,row in enumerate(updated,1))+'\n'
    subtitle.write_text(text,encoding='utf-8');shutil.copy2(subtitle,directory/'after-subtitles.srt')
    record={'type':'caption_boundaries','method':'actual_final_audio_word_boundaries_original_text_unchanged',
        'sourceReview':str(path),'changedSubtitles':[i for i,(a,b) in enumerate(zip(rows,updated),1) if a!=b],
        'acceptance':'pending_new_final_video_and_independent_review'}
    write_json(directory/'repair.json',record);return record


def repair_actual_manim_programs(runner,task,root,code,video,directory,sync_issues=()):
    from .mooc_animation import revise_program
    root=Path(root);path=root/'mooc-checks/final-visual'/code/'complete-final-visual-review.json'
    review=json.loads(path.read_text()) if path.is_file() else {}
    visual_issues=review.get('issues',[]) if review.get('videoVersion')==_stamp(video) else []
    joint=json.loads((root/'s1/mooc/joint-plan.json').read_text());pages={p['page_id']:p for p in joint['pages']}
    mixed=json.loads((root/'s5'/code/'mooc-manim/mixed-course.json').read_text());actual={p['page']:p for p in mixed['pages']}
    manifest_path=root/'s1/mooc/animation-manifest.json';manifest=json.loads(manifest_path.read_text())
    narrative_path=root/'s1/mooc/narrative.json';narrative=json.loads(narrative_path.read_text());changes=[]
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    for pid,page in pages.items():
        issues=[i for i in [*visual_issues,*sync_issues] if i.get('page')==pid and
                i.get('visualLayer')not in {'ppt_background','joint_teaching_content','unresolved'}]
        if not issues or page['visualKind']!='manim':continue
        folder=directory/f'page-{pid:03d}';folder.mkdir(exist_ok=True)
        selected_result=actual[pid]['render'].get('selectedMediaResult')
        if selected_result:
            request={'scope':'actual_selected_math_final_video_repair','page':pid,
                'originalJointPage':page,'actualSelectedResult':selected_result,
                'actualFinalVideo':str(video),'actualFinalIssues':issues,
                'actualFinalPageReview':next((p for p in review.get('pages',[])if p['page']==pid),{}),
                'sourceMathAuthor':'/root/codex_ppt_slide_01',
                'instruction':'Use the retained actual source and same selected audio/ASR; revise specific observed defects and rerender a new revision, then obtain independent review before selecting it.',
                'acceptance':'not_passed_new_actual_math_revision_required'}
            write_json(folder/'selected-math-final-video-repair-request.json',request)
            raise AcceptanceError('所选数学实际成片需要作者修订',[i.get('message',str(i))for i in issues])
        source=Path(actual[pid]['render']['scene']).resolve()
        if not source.is_relative_to(root.resolve()):raise ValueError('实际最终动画源文件不属于当前讲次。')
        before=json.loads(source.read_text());images=[]
        page_review=next((p for p in review.get('pages',[]) if p['page']==pid),{})
        failed_frames={i.get('frameId') for i in issues}
        for frame in page_review.get('frameCoverage',{}).get('frames',[]):
            if frame['id'] in failed_frames and Path(frame['image']).is_file():images.append(frame['image'])
        # Keep every defect in the written record; provide representative real
        # images in addition to the complete diagnostic text.
        if len(images)>8:images=[images[round(i*(len(images)-1)/7)] for i in range(8)]
        feedback={'type':'independent_actual_final_video_defects','issues':issues,'actualImages':images,
            'actualPptViewport':actual[pid].get('viewport'),
            'instruction':'修订实际成片中的对象、数值、动作和缩放后可读性，保留所有教学要求与原声词句定位，不得删除动作或改用静态页面。'}
        write_json(folder/'actual-defects.json',feedback);write_json(folder/'before-scene.json',before)
        revised=revise_program(before,page,task['inputs']['moocContext'],feedback,runner.mooc_gateway(),folder)
        write_json(folder/'after-scene.json',revised)
        manifest[str(pid)]['scene']=revised
        next(p for p in narrative['pages'] if p['page_id']==pid)['scene']=copy.deepcopy(revised)
        changes.append({'page':pid,'type':'manim_program','before':str(folder/'before-scene.json'),
            'after':str(folder/'after-scene.json'),'actualDefects':str(folder/'actual-defects.json')})
    if changes:
        narrative['mediaRevision']=narrative.get('mediaRevision',0)+1
        write_json(manifest_path,manifest);write_json(narrative_path,narrative)
    return changes


def repair_actual_caption_layout(root,code,video,directory):
    from .mooc_caption_review import read_srt
    from .mooc_subtitles import write_measured_subtitles
    root=Path(root);path=root/'mooc-checks/final-captions'/code/'caption-review.json'
    if not path.is_file():return None
    review=json.loads(path.read_text())
    visual=[issue for issue in review.get('issues',[])if '未显示完整、错字或不可读区域'in issue.get('message','')]
    if review.get('videoVersion')!=_stamp(video)or not visual:return None
    subtitle=selected_speech_directory(root,code)/'subtitles.srt';rows=read_srt(subtitle)
    joint=json.loads((root/'s1/mooc/joint-plan.json').read_text())
    expected=''.join(page['script_text']for page in joint['pages'])
    if ''.join(row['text']for row in rows)!=expected:
        return None
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    shutil.copy2(subtitle,directory/'before-subtitles.srt')
    style_file=subtitle.parent/'subtitle-style.json'
    old_style=json.loads(style_file.read_text())if style_file.is_file()else{'fontSize':40,'maximumDisplayWidth':84}
    if style_file.is_file():shutil.copy2(style_file,directory/'before-subtitle-style.json')
    new_style={'fontSize':min(56,int(old_style['fontSize'])+4),'maximumDisplayWidth':56,
               'maximumBlockCharacters':24,'maximumBlockSeconds':4,
               'reason':'actual_final_video_unreadable_or_incomplete_caption_regions'}
    timeline=json.loads((subtitle.parent/'timeline.json').read_text())
    write_measured_subtitles(root,code,timeline,{page['page_id']:page for page in joint['pages']},24,4)
    if ''.join(row['text']for row in read_srt(subtitle))!=expected:
        raise ValueError('字幕显示修订改变了实际口述内容，不能继续合成。')
    write_json(style_file,new_style);shutil.copy2(subtitle,directory/'after-subtitles.srt')
    record={'type':'actual_caption_reflow','actualIssues':visual,'beforeStyle':old_style,'afterStyle':new_style,
        'fullOriginalSpokenTextPreserved':True,'timingMethod':'actual_recognized_word_boundaries',
        'acceptance':'pending_new_final_video_actual_caption_images_and_independent_audio_review'}
    write_json(directory/'repair.json',record);return record


def repair_actual_avatar_pages(runner,task,root,code,video,directory,progress):
    """Regenerate only failed actual pages with the same model, photo and voice."""
    if task.get('inputs',{}).get('avatarEngine',os.environ.get('SMARTCOURSE_AVATAR_ENGINE','float'))!='flashhead':
        return None
    root=Path(root);timeline_path=selected_speech_directory(root,code)/'timeline.json'
    timeline=json.loads(timeline_path.read_text());failures=[]
    for name in ('final-avatar','final-lips'):
        filename='avatar-anomaly-review.json'if name=='final-avatar'else'lip-sync-review.json'
        path=root/'mooc-checks'/name/code/filename
        if path.is_file():
            review=json.loads(path.read_text())
            if review.get('videoVersion')==_stamp(video):failures.extend(review.get('issues',[]))
    affected=set()
    for issue in failures:
        if 'start'not in issue:continue
        start=float(issue['start']);measurement=issue.get('measurements',{})
        end=float(issue.get('end',start+float(issue.get('duration',measurement.get('duration',5)))))
        affected.update(page['page_id']for page in timeline['pages']
                        if max(start,float(page['start_time']))<min(end,float(page['end_time'])))
    if not affected:return None
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    output=root/'runtime'/code/'s4_output/avatars';before={}
    for page_id in sorted(affected):
        name=f'page_{page_id:03d}';folder=directory/f'page-{page_id:03d}';folder.mkdir()
        paths=[output/(name+'.mp4'),output/'raw'/(name+'.mp4'),output/(name+'.input.json'),output/(name+'.normalization.json')]
        before[str(page_id)]={}
        for index,path in enumerate(paths):
            if path.is_file():
                retained=folder/(str(index)+'-'+path.name);shutil.copy2(path,retained)
                before[str(page_id)][str(path)]={'originalVersion':_stamp(path),'retainedBefore':_stamp(retained)}
        # Only this input record is invalidated. Other pages retain their actual
        # byte-identical voice and original inference results.
        (output/(name+'.input.json')).unlink(missing_ok=True)
    from agents.flashhead_agent import FlashHeadAvatarAgent
    reference=runner._resolve_asset(task['assets'].get('referenceImage'))
    reference=runner._bind_reference(root,reference,'teacher')
    with runner.resources.acquire(runner.resources.STAGES['S4'][0]):
        result=FlashHeadAvatarAgent(str(root/'runtime'),str(reference)).run(code,str(timeline_path),
            progress_callback=lambda completed,total,page:progress(completed,total,page,'按最终唇形或异常检查重新生成相关数字人页面'))
    if result['success_pages']!=len(timeline['pages']):raise ValueError('原模型数字人修订没有生成全部必要页面。')
    regenerated={item['page_id']for item in result['pages']if not item.get('inferenceReused')}
    if regenerated!=affected:raise ValueError('数字人修订实际生成范围与失败页面不一致。')
    record={'type':'avatar_same_model_regeneration','sourceFinalVideo':_stamp(video),'actualIssues':failures,
        'affectedPages':sorted(affected),'actualRegeneratedPages':sorted(regenerated),'before':before,
        'sameReferenceImage':str(reference),'sameActualAudio':True,'modelAndPrecisionAndConfigurationUnchanged':True,
        'acceptance':'pending_new_final_video_and_independent_lip_and_anomaly_review'}
    write_json(directory/'repair.json',record);return record


def request_actual_native_content_repair(root,code,video):
    root=Path(root);path=root/'mooc-checks/final-visual'/code/'complete-final-visual-review.json'
    if not path.is_file():return None
    review=json.loads(path.read_text())
    if review.get('videoVersion')!=_stamp(video):return None
    joint=json.loads((root/'s1/mooc/joint-plan.json').read_text());pages={page['page_id']:page for page in joint['pages']}
    issues=[issue for issue in review.get('issues',[])if issue.get('page')in pages and
            (pages[issue['page']]['visualKind']=='static' or issue.get('visualLayer')in {'ppt_background','joint_teaching_content'})]
    if not issues:return None
    record={'scope':'actual_final_video_native_content_repair','language':code,'taskId':root.name,
        'actualFinalVideoVersion':_stamp(video),'actualIssues':issues,
        'affectedPages':sorted({issue['page']for issue in issues}),
        'instruction':'保留全部教学内容和原有模型；按实际成片中的布局、文字或语义问题建立独立版本，调用官方 Native 生成及完整内容审查，再检查实际配音与成片。',
        'acceptance':'not_passed_new_content_and_media_version_required'}
    write_json(root/'mooc-checks/final-content-repair-request.json',record);return record


def compose_reviewed_native_mooc(runner,task,root,code,compose_agent,progress):
    from .mooc_media_native import compose_native_mooc
    from .mooc_final_review import review_final_sync_points
    from .mooc_final_checks import review_complete_final_media
    root=Path(root);folder=root/'mooc-checks/final-repairs'/code;folder.mkdir(parents=True,exist_ok=True)
    prior_request=root/'mooc-checks/final-content-repair-request.json'
    if prior_request.is_file():
        shutil.copy2(prior_request,folder/('prior-content-request-'+str(len(list(folder.glob('prior-content-request-*.json')))+1)+'.json'))
        prior_request.unlink()
    history_path=folder/'repair-history.json';history=json.loads(history_path.read_text()) if history_path.is_file() else []
    selection=runner.artifact_root/'mooc'/task['inputs']['moocCourseId']/'selected-sync-points.json'
    if task['inputs'].get('moocAcceptanceScope')=='first_lecture':
        selection=selection.with_name('selected-lecture-sync-points-'+task['inputs']['moocLessonId']+'.json')
    from .mooc_incremental_sync import normal_sync_selection
    normal_selection=normal_sync_selection(task,root)
    if normal_selection is not None:selection=normal_selection
    if not selection.is_file():raise AcceptanceError('独立同步测量',['缺少生成前记录的十个同步对应点'])
    points=[p for p in json.loads(selection.read_text())['points'] if p['lessonId']==task['inputs']['moocLessonId']]
    if not points:raise AcceptanceError('独立同步测量',['本讲缺少生成前预选的实际对应点'])
    for attempt in range(4):
        result=compose_native_mooc(runner,task,root,code,compose_agent,progress);video=Path(result['output_path'])
        duration=inspect_final_duration(selected_speech_directory(root,code)/'full_audio.wav',video,float(task['inputs']['durationMinutes']))
        write_json(root/'mooc-checks'/f'final-duration-{code}.json',duration)
        if not duration['passed']:raise AcceptanceError('实际课程成片',duration['issues'])
        narrative=json.loads((root/'s1/mooc/narrative.json').read_text())
        report=read_report(root/'mooc-checks/acceptance.json',task['id'],narrative['revision'])
        report['checks']['Q16']=check_record('Q16','passed',method='independent_ffprobe_real_audio_and_final_video',
            artifacts=[video,selected_speech_directory(root,code)/'full_audio.wav',root/'mooc-checks'/f'final-duration-{code}.json'],measurements=duration['duration'])
        write_json(root/'mooc-checks/acceptance.json',report);failures=[];sync_issues=[]
        try:
            measured=review_final_sync_points(task,root,code,video,points,runner.mooc_gateway())
            sync=sync_check(measured,required_count=len(points),expected_lessons=[task['inputs']['moocLessonId']])
            write_json(root/'mooc-checks/final-sync'/code/'lecture-sync-review.json',sync)
            if not sync['passed']:
                failures.extend(sync['issues'])
                for point in sync['points']:
                    if point.get('errorUpperBoundSeconds',1)>.3:sync_issues.append({**point,'message':'实际成片同步偏差超过 0.3 秒。'})
        except (ValueError,RuntimeError) as error:
            failures.append(str(error))
            active=root/'mooc-checks/final-sync'/code/'active-point.json'
            if active.is_file():
                current=json.loads(active.read_text());stat=video.stat()
                if current.get('videoVersion')=={'bytes':stat.st_size,'modifiedNs':stat.st_mtime_ns}:
                    sync_issues.append({**current['point'],'message':str(error)})
        try:review_complete_final_media(task,root,code,video,runner.mooc_gateway())
        except (ValueError,RuntimeError) as error:failures.append(str(error))
        if not failures:
            require_lecture_acceptance(root,phase='final');stat=video.stat()
            for item in history:
                if item.get('status')=='pending_new_final_video_and_independent_review':
                    item.update(status='resolved_after_actual_final_video_reinspection',
                        currentFinalReview=str(root/'mooc-checks/acceptance.json'),
                        videoVersion={'bytes':stat.st_size,'modifiedNs':stat.st_mtime_ns})
            if history:write_json(history_path,history)
            result['independentFinalReview']={'passed':True,'bytes':stat.st_size,'modifiedNs':stat.st_mtime_ns,
                'sync':str(root/'mooc-checks/final-sync'/code/'lecture-sync-review.json')}
            return result
        run=folder/f'run-{len(history)+1:03d}';run.mkdir(exist_ok=True)
        write_json(run/'actual-failures.json',{'video':str(video),'issues':failures,'syncIssues':sync_issues})
        shutil.copy2(video,run/'before-final-video.mp4')
        content=request_actual_native_content_repair(root,code,video)
        if content:raise AcceptanceError('最终成片需要独立内容修订版本',[issue['message']for issue in content['actualIssues']])
        if attempt==3:raise AcceptanceError('最终成片自动修订',failures)
        changes=repair_actual_manim_programs(runner,task,root,code,video,run/'manim',sync_issues)
        captions=repair_actual_caption_times(root,code,video,run/'captions')
        if captions:changes.append(captions)
        layout=repair_actual_caption_layout(root,code,video,run/'caption-layout')
        if layout:changes.append(layout)
        avatar=repair_actual_avatar_pages(runner,task,root,code,video,run/'avatar',progress)
        if avatar:changes.append(avatar)
        history.append({'attempt':attempt+1,'actualFailures':failures,'repairs':changes,'directory':str(run),
            'status':'pending_new_final_video_and_independent_review'})
        write_json(history_path,history)
        if not changes:raise AcceptanceError('最终成片需要对应内容修订',failures)
    raise AcceptanceError('最终成片自动修订',['实际成片仍有未处理问题'])
