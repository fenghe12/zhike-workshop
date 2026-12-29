"""Persistent, explicit local rendering jobs; failures remain visible."""
import copy,json,os,shutil,subprocess,sys,time
from pathlib import Path
from .time_range_repair import write_json,RepairValidationError


def enqueue_repair_job(app,base,owner,intent,language,history):
    if intent['operation'] not in ('timing_offset_patch','slide_text_or_animation_patch','avatar_expression_gesture_patch'):
        raise RepairValidationError('当前媒体引擎尚未提供该操作的时间段渲染接口，已保存失败记录',['rangeRenderer:'+intent['operation']])
    cpu_podium_previs=False
    if intent['operation']=='avatar_expression_gesture_patch':
        from .avatar_local_inpaint import require_engine
        try:require_engine()
        except RuntimeError as error:
            allow_previs=(os.environ.get('SMARTCOURSE_ALLOW_CPU_PODIUM_PREVIS')=='1'
                          or intent.get('parameters',{}).get('previsMode')=='cpu_stage_split_previs')
            if allow_previs:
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
    if intent['operation'] in ('slide_text_or_animation_patch','avatar_expression_gesture_patch'):
        from .native_repair import repair
        video_path=(app.settings.artifact_root/video.removeprefix('/artifacts/')).resolve()
        if not video_path.is_relative_to(source.resolve()):raise ValueError('Source video outside current task')
        try:
            if intent['operation']=='avatar_expression_gesture_patch':
                from .lesson_manifest import load,commit,direct_avatar
                from .podium_choreography import compile_choreography
                manifest=load(root)
                if manifest.get('layout')!='stage_split':
                    raise RepairValidationError('需提供双画面讲台原片',['stage_split'])
                result=root/'m4'/history.name/'repaired.mp4'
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
    # Positive offset delays sound. Both input branches retain the original sample clock.
    n=round(abs(offset)*rate)
    shift=f'adelay={n}S:all=1' if offset>=0 else f'atrim=start_sample={n},asetpts=PTS-STARTPTS,apad=pad_len={n}'
    fade=min(.025,(end-start)/4)
    phase=f'min(1,max(0,min((t-{start})/{fade},({end}-t)/{fade})))'
    if end>=float(stream['duration'])-1/rate and offset<0:
        # No old speech may re-enter after the advanced final syllable.
        phase=f'min(1,max(0,(t-{start})/{fade}))'
    weight=f'(0.5-0.5*cos(PI*{phase}))'
    graph=(f"[0:a]asetnsamples=n=64:p=0,asplit=2[base][move];[move]{shift},volume='{weight}':eval=frame[m];"
           f"[base]volume='1-{weight}':eval=frame[b];[b][m]amix=inputs=2:normalize=0:duration=first,atrim=duration={stream['duration']}[out]")
    return [os.environ['SMARTCOURSE_FFMPEG'],'-y','-v','error','-i',str(source),'-filter_complex',graph,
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
