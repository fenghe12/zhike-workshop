"""Persistent, explicit local rendering jobs; supports all 5 v3 conversational repair operations."""
import copy,json,os,shutil,subprocess,sys,time
from pathlib import Path
from .time_range_repair import V3_STAGE_LAYOUTS,write_json,RepairValidationError


def enqueue_repair_job(app,base,owner,intent,language,history):
    if intent['operation'] not in ('timing_offset_patch','slide_text_or_animation_patch','avatar_expression_gesture_patch','avatar_identity_swap'):
        raise RepairValidationError('当前媒体引擎尚未提供该操作的时间段渲染接口，已保存失败记录',['rangeRenderer:'+intent['operation']])
    cpu_podium_previs=False
    if intent['operation'] in ('avatar_expression_gesture_patch','avatar_identity_swap'):
        from .avatar_local_inpaint import require_engine
        try:require_engine()
        except RuntimeError as error:
            allow_previs=(os.environ.get('SMARTCOURSE_ALLOW_CPU_PODIUM_PREVIS')=='1'
                          or intent.get('parameters',{}).get('previsMode')=='cpu_stage_split_previs')
            if allow_previs and intent['operation']=='avatar_expression_gesture_patch':
                cpu_podium_previs=True
            else:
                raise RepairValidationError(str(error),['qualifiedAvatarEngine']) from error
    video=base.get('outputs',{}).get('s5',{}).get('languages',{}).get(language,{}).get('video')
    if not video:raise RepairValidationError('当前讲次没有可修改的正式视频',['finalVideo'])
    source=app.pipeline_runner._task_root(base['id']);task=app.add_task({'name':base['name']+' · 时间段同步修改','mode':base['mode'],
        'inputs':{**copy.deepcopy(base['inputs']),'timeRangeRepair':intent},'sourceLanguage':base['sourceLanguage'],
        'targetLanguages':base['targetLanguages'],'voiceId':base.get('voiceId','default'),'autoExecute':False},owner)
    root=app.pipeline_runner._task_root(task['id']);shutil.copytree(source,root,dirs_exist_ok=True,copy_function=shutil.copy2)
    def remap(value):
        if isinstance(value,str):return value.replace('/tasks/'+base['id']+'/', '/tasks/'+task['id']+'/').replace(str(source),str(root))
        if isinstance(value,list):return [remap(x) for x in value]
        if isinstance(value,dict):return {k:remap(v) for k,v in value.items()}
        return value
    def bind(row,_):
        row.update(baseTaskId=base['id'],assets=copy.deepcopy(base['assets']),outputs=remap({k:v for k,v in base['outputs'].items() if k!='s5'}),status='queued',currentStage=5)
        return row
    app.mutate_task(task['id'],bind)
    if intent['operation'] in ('slide_text_or_animation_patch','avatar_expression_gesture_patch','avatar_identity_swap'):
        from .native_repair import repair
        video_path=(app.settings.artifact_root/video.removeprefix('/artifacts/')).resolve()
        if not video_path.is_relative_to(source.resolve()):raise ValueError('Source video outside current task')
        try:
            from .lesson_manifest import FILE as MANIFEST_FILE,load,commit,direct_avatar
            manifest=load(root) if (root/MANIFEST_FILE).exists() else {}
            cur_layout=manifest.get('layout','stage_split')
            m4_root=Path(os.environ.get('SMARTCOURSE_M4_RUNTIME','/root/fh2/smartcourse/v2-runtime/m4-avatar')).resolve()

            if intent['operation']=='avatar_identity_swap':
                from .v3_local_repairs_and_swap import execute_identity_swap_patch
                target_sp=intent.get('parameters',{}).get('targetSpeakerId','teacher_b')
                result=root/'m4'/history.name/'identity_swapped.mp4'
                wb_vid=Path(manifest.get('whiteboardVideo') or (m4_root/'studio_v3/courseware/whiteboard_courseware_1080p.mp4'))
                swap_wav=Path(manifest.get('teacherBSwapAudio') or (m4_root/'studio_v3/audio/corrected_swap_teacher_b_p3.wav'))
                slice_wav=Path(manifest.get('teacherBSliceAudio') or (m4_root/'studio_v3/audio/teacher_b_p3_20s.wav'))
                srt_p=Path(manifest.get('teacherBSwapSrt') or (m4_root/'studio_v3/audio/subtitles_swap_teacher_b_p3.srt'))
                eff_mode='stage_screen_embedded' if cur_layout=='stage_screen_embedded' else 'whiteboard_fusion'
                details=execute_identity_swap_patch(
                    runtime_root=m4_root,
                    base_composite_mp4=video_path,
                    whiteboard_mp4=wb_vid,
                    swapped_full_audio_wav=swap_wav,
                    new_speaker_slice_wav=slice_wav,
                    subtitles_srt=srt_p,
                    start_sec=intent['startSec'],
                    end_sec=intent['endSec'],
                    new_speaker_id=target_sp,
                    out_speaker_clip_16x9_mp4=result.parent/'speaker_16x9.mp4',
                    out_composite_mp4=result,
                    mode=eff_mode,
                )
                manifest['speakerId']=target_sp
                if (root/MANIFEST_FILE).exists():commit(root,manifest)
                write_json(result.with_suffix('.json'),details)
            elif intent['operation']=='avatar_expression_gesture_patch':
                from .podium_choreography import compile_choreography
                if cur_layout not in V3_STAGE_LAYOUTS:
                    raise RepairValidationError('需提供智慧白板或讲台原片',['layout'])
                result=root/'m4'/history.name/'repaired.mp4'
                if cur_layout in ('whiteboard_fusion','stage_screen_embedded','dual_stream') and (m4_root/'studio_v3/videos/lecturer_a_60s_16x9.mp4').is_file():
                    from .v3_local_repairs_and_swap import execute_expression_or_gesture_patch
                    kind='avatar_gesture_locomotion_patch' if any(w in intent['instruction'] for w in ('指向','手势','移步','转身','抬手')) else 'avatar_expression_patch'
                    eff_mode='stage_screen_embedded' if cur_layout=='stage_screen_embedded' else 'whiteboard_fusion'
                    details=execute_expression_or_gesture_patch(
                        runtime_root=m4_root,
                        base_composite_mp4=video_path,
                        base_avatar_16x9_mp4=Path(manifest.get('avatar16x9Video') or (m4_root/'studio_v3/videos/lecturer_a_60s_16x9.mp4')),
                        whiteboard_mp4=Path(manifest.get('whiteboardVideo') or (m4_root/'studio_v3/courseware/whiteboard_courseware_1080p.mp4')),
                        audio_wav=Path(manifest.get('cleanAudio') or (m4_root/'audio/corrected.wav')),
                        subtitles_srt=Path(manifest.get('subtitlesSrt') or (m4_root/'audio/subtitles.srt')),
                        start_sec=intent['startSec'],
                        end_sec=intent['endSec'],
                        patch_kind=kind,
                        out_composite_mp4=result,
                        speaker_id=manifest.get('speakerId','teacher_a'),
                        mode=eff_mode,
                    )
                    write_json(result.with_suffix('.json'),details)
                else:
                    updated=direct_avatar(manifest,'stage_split',intent)
                    updated['taskId']=task['id']
                    if cpu_podium_previs:
                        from .podium_stage_compositor import repair_stage_split_previs_interval
                        ref_img=base.get('assets',{}).get('referenceImage') or ''
                        ref_path=(app.settings.artifact_root/ref_img.removeprefix('/artifacts/')).resolve() if str(ref_img).startswith('/artifacts/') else Path(ref_img).resolve()
                        if not ref_img or not ref_path.is_file():
                            raise RepairValidationError('CPU 双画面局部预演缺少讲师正面参考图',['referenceImage'])
                        details=repair_stage_split_previs_interval(
                            video_path,ref_path,updated,result,result.parent/'previs-work',
                            intent['startSec'],intent['endSec'],director_overlay=True,
                        )
                    else:
                        from .avatar_local_inpaint import repair_video
                        details=repair_video(video_path,result,intent,[1304,48,584,984])
                    commit(root,updated)
                    write_json(root/'avatar-direction.json',dict(revision=updated['revision'],layout='stage_split',segments=updated['avatarStates']))
                    write_json(root/'podium-choreography.json',compile_choreography(updated,layout='stage_split',fps=30,include_frame_track=True))
                    write_json(result.with_suffix('.json'),details)
            elif intent['parameters'].get('restorePreviousFrames'):
                from .frame_restore import verified_reference,restore
                previous=verified_reference(app,base,owner,language,source)
                result=root/'restored-frames'/history.name/'repaired.mp4'
                details=restore(video_path,previous,result,intent['startSec'],intent['endSec'])
                write_json(result.with_suffix('.json'),details)
            elif intent['parameters'].get('deferredSlideEdit') and (manifest.get('editablePptx') or (m4_root/'studio_v3/v4_broad/courseware/ai_flashy_v4_editable.pptx').is_file() or (m4_root/'studio_v3/courseware/lesson_v3_editable.pptx').is_file()):
                from .v3_local_repairs_and_swap import execute_slide_arbitrary_pptx_patch
                result=root/'m4'/history.name/'slide_repaired.mp4'
                eff_mode='stage_screen_embedded' if cur_layout=='stage_screen_embedded' else 'whiteboard_fusion'
                ed_pptx=Path(manifest.get('editablePptx') or (m4_root/'studio_v3/v4_broad/courseware/ai_flashy_v4_editable.pptx' if (m4_root/'studio_v3/v4_broad/courseware/ai_flashy_v4_editable.pptx').is_file() else m4_root/'studio_v3/courseware/lesson_v3_editable.pptx'))
                old_txt=intent['parameters'].get('oldText') or '单位一致性校验'
                new_txt=intent['parameters'].get('newText') or '单位换算核验通过'
                details=execute_slide_arbitrary_pptx_patch(
                    runtime_root=m4_root,
                    base_composite_mp4=video_path,
                    base_avatar_16x9_mp4=Path(manifest.get('avatar16x9Video') or (m4_root/'studio_v3/videos/lecturer_a_60s_v3ipa_16x9.mp4')),
                    editable_pptx_path=ed_pptx,
                    audio_wav=Path(manifest.get('cleanAudio') or (m4_root/'studio_v3/audio/corrected_v3_ipa.wav')),
                    subtitles_srt=Path(manifest.get('subtitlesSrt') or (m4_root/'studio_v3/audio/subtitles_v3_nospoiler.srt')),
                    old_text_substr=old_txt,
                    new_text_substr=new_txt,
                    page_start_sec=float(intent['startSec']),
                    page_end_sec=float(intent['endSec']),
                    out_edited_pptx=result.parent/'edited.pptx',
                    out_composite_mp4=result,
                    mode=eff_mode,
                    framing=manifest.get('framing','fullbody'),
                )
                write_json(result.with_suffix('.json'),details)
            else:
                result=repair(video_path,root,intent,task['id'])
            from .lesson_risk_review import review_repair
            scan=review_repair(root,language,task['id'],result,'restore_source' if intent['parameters'].get('restorePreviousFrames') else intent['operation'])
            url='/artifacts/'+str(result.relative_to(app.settings.artifact_root))
            def publish(row,_):
                row['outputs']['s5']={'languages':{language:{'video':url,'riskReviewStatus':scan['status'] if scan else 'pending'}}}
                row.update(status='generated_pending_review',currentStage=5)
            app.mutate_task(task['id'],publish)
            return dict(taskId=task['id'],state='REVIEWED' if scan else 'RENDERED_PENDING_QA',video=url,operation=intent['operation'])
        except Exception as error:
            app.mutate_task(task['id'],lambda row,_:row.update(status='failed',error=str(error)))
            raise
    job={'taskId':task['id'],'baseTaskId':base['id'],'root':str(root),'sourceVideo':str(app.settings.artifact_root/video.removeprefix('/artifacts/')),
         'intent':intent,'language':language,'state':'QUEUED','dataRoot':str(app.settings.data_root),'artifactRoot':str(app.settings.artifact_root),
         'workspaceRoot':str(app.settings.workspace_root),'sourceRoot':str(app.settings.source_root)}
    path=root/'time-range-repair-job.json';write_json(path,job)
    with (history/'render-worker.log').open('w') as log:
        worker=subprocess.Popen([os.environ['SMARTCOURSE_M2_PYTHON'],'-B','-m','app.time_range_repair_job',str(path)],stdout=log,stderr=subprocess.STDOUT,env=dict(os.environ),start_new_session=True)
    return {'taskId':task['id'],'jobFile':str(path),'workerPid':worker.pid,'state':'QUEUED','operation':intent['operation'],'audioRegenerationCount':0}


def audio_realign_command(source,output,start,end,offset):
    import math
    from .mooc_risk_qa import probe_media
    stream=next(x for x in probe_media(source)['streams'] if x['codec_type']=='audio')
    rate=int(stream['sample_rate'])
    if not 0<=start<end<=float(stream['duration'])+.001 or not math.isfinite(offset) or abs(offset)>=end-start:
        raise RepairValidationError('音轨偏移或修改区间无效',['offsetSeconds'])
    n=round(abs(offset)*rate)
    shift=f'adelay={n}S:all=1' if offset>=0 else f'atrim=start_sample={n},asetpts=PTS-STARTPTS,apad=pad_len={n}'
    fade=min(.025,(end-start)/4)
    phase=f'min(1,max(0,min((t-{start})/{fade},({end}-t)/{fade})))'
    if end>=float(stream['duration'])-1/rate and offset<0:
        phase=f'min(1,max(0,(t-{start})/{fade}))'
    weight=f'(0.5-0.5*cos(PI*{phase}))'
    graph=(f"[0:a]asetnsamples=n=64:p=0,asplit=2[base][move];[move]{shift},volume='{weight}':eval=frame[m];"
           f"[base]volume='1-{weight}':eval=frame[b];[b][m]amix=inputs=2:normalize=0:duration=first,atrim=duration={stream['duration']}[out]")
    return [os.environ['SMARTCOURSE_FFMPEG'],'-nostdin','-y','-v','error','-i',str(source),'-filter_complex',graph,
            '-map','0:v:0','-map','[out]','-c:v','copy','-c:a','aac','-b:a','192k',str(output)]


def run(path):
    from .config import Settings
    from .server import SmartCourseApplication
    job=json.loads(path.read_text());settings=Settings(data_root=Path(job['dataRoot']),artifact_root=Path(job['artifactRoot']),workspace_root=Path(job['workspaceRoot']),
        source_root=Path(job['sourceRoot']),gateway_url='http://127.0.0.1:1',gateway_model='unused_cpu_timing_edit',gateway_token='',host='127.0.0.1',port=0)
    app=SmartCourseApplication(settings,start_background_services=False)
    try:
        if app.get_task(job['taskId'])['status']=='cancelled':job['state']='CANCELLED';write_json(path,job);return
        job['state']='RUNNING';write_json(path,job);source=Path(job['sourceVideo']);intent=job['intent'];a,b=intent['startSec'],intent['endSec'];offset=intent['parameters']['offsetSeconds']
        output=Path(job['root'])/'runtime'/job['language']/'time-range-repair.mp4'
        output.parent.mkdir(parents=True,exist_ok=True)
        command=audio_realign_command(source,output,a,b,offset)
        process=subprocess.Popen(command,stderr=path.with_suffix('.ffmpeg.log').open('w'))
        while process.poll() is None:
            if app.get_task(job['taskId'])['status']=='cancelled':process.terminate();process.wait();job['state']='CANCELLED';write_json(path,job);return
            time.sleep(.5)
        if process.returncode:raise RuntimeError('FFmpeg local timing render failed: '+str(process.returncode))
        if app.get_task(job['taskId'])['status']=='cancelled':job['state']='CANCELLED';write_json(path,job);return
        from .lesson_risk_review import review_repair
        scan=review_repair(job['root'],job['language'],job['taskId'],output,intent['operation'])
        url='/artifacts/'+str(output.relative_to(settings.artifact_root))
        def publish(row,_):row.setdefault('outputs',{})['s5']={'languages':{job['language']:{'video':url,'riskReviewStatus':scan['status'] if scan else 'pending'}}};row.update(status='completed',currentStage=5)
        app.mutate_task(job['taskId'],publish);job.update(state='REVIEWED' if scan else 'RENDERED_PENDING_QA',outputVideo=str(output),method='sample-aligned audio; video stream copied');write_json(path,job)
    except Exception as error:
        job.update(state='FAILED',error=str(error));write_json(path,job)
        app.mutate_task(job['taskId'],lambda row,_:row.update(status='failed',error=str(error)))
        raise

if __name__=='__main__':run(Path(sys.argv[1]))
