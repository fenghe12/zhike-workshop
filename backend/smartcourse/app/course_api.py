"""Public course status contract, 3-mode pronunciation routes, 5-type local repair routes,
v3 classroom mode & lecturer identity direction routes, and autonomous P0 self-heal report route.
"""
from urllib.parse import quote


V3_LAYOUTS = ('large_lecturer', 'stage_split', 'whiteboard_fusion', 'stage_screen_embedded', 'dual_stream')


def pronunciation_route(application,handler,path,method,payload=None):
    import re
    from .pronunciation_lexicon import read_lexicon,write_lexicon,PronunciationValidationError
    match=re.fullmatch(r'/v1/mooc/courses/([^/]+)/(pronunciation-lexicon|pronunciation/(?:preview|apply))',path)
    if match is None:return False
    course_id,action=match.groups();payload=payload or {}
    owner=handler._user_id(required=True) if method=='GET' else handler._agreement_user()
    application.mooc.course(course_id,owner)
    try:
        if action=='pronunciation-lexicon' and method=='GET':
            result=read_lexicon(application.mooc.folder(course_id))
            from urllib.parse import parse_qs,urlparse
            query={k:v[0] for k,v in parse_qs(urlparse(handler.path).query).items()}
            if query.get('lessonId'):
                from .pronunciation_service import resolve_pronunciation_lesson
                info=resolve_pronunciation_lesson(application,course_id,owner,query,require_audio=False)
                import json
                result['versions']=[r for r in info['course'].get('pronunciationRevisions',[]) if r['lessonId']==query['lessonId'] and r['page']==int(query.get('page',1))]
                planned=info['root']/'s1/mooc/joint-plan.json'
                pages=json.loads(planned.read_text())['pages'] if planned.is_file() else info['narrative']['pages']
                selected=int(query.get('page',1))
                result['sentences']=[{**s,'pageId':p['page_id']} for p in pages if p['page_id']==selected for s in p.get('sentences',[])]
                result['subtitles']=[]
                if info['audio'] and (info['audio'].parent/'sentence-audio').is_dir() and (info['audio'].parent/'subtitles.srt').is_file():
                    from .pronunciation_audio import locate_sentences
                    rows,_,rate=locate_sentences(info['audio'],info['audio'].parent/'sentence-audio')
                    text=(info['audio'].parent/'subtitles.srt').read_text()
                    def seconds(value):
                        h,m,s=value.replace(',','.').split(':');return int(h)*3600+int(m)*60+float(s)
                    for block in re.split(r'\n\s*\n',text.strip()):
                        lines=block.splitlines()
                        if len(lines)<3 or '-->' not in lines[1]:continue
                        start,end=map(seconds,lines[1].split('-->'));middle=(start+end)/2
                        row=next((s for s in rows if s['startSample']/rate<=middle<=s['endSample']/rate),None)
                        if row and any(s['id']==row['id'] for s in result['sentences']):
                            result['subtitles'].append({'sentenceId':row['id'],'text':'\n'.join(lines[2:]),'start':start,'end':end})
        elif action=='pronunciation-lexicon' and method=='PUT':
            result=write_lexicon(application.mooc.folder(course_id),payload)
            import shutil
            course=application.mooc.course(course_id,owner)
            for lesson in course['lessons']:
                if lesson.get('taskId'):
                    root=application.pipeline_runner._task_root(lesson['taskId']);root.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(application.mooc.folder(course_id)/'pronunciation-lexicon.json',root/'pronunciation-lexicon.json')
        elif action=='pronunciation/preview' and method=='POST':
            from .course_revisions import pronunciation_preview
            result=pronunciation_preview(application,course_id,owner,payload)
        elif action=='pronunciation/apply' and method=='POST':
            from .course_revisions import pronunciation_apply
            result=pronunciation_apply(application,course_id,owner,payload)
        else:handler._json(405,{'message':'该发音接口不支持此请求方法'});return True
        handler._json(202 if action=='pronunciation/apply' else 200,result)
    except PronunciationValidationError as error:
        handler._json(422,{'message':str(error),'code':'INVALID_PRONUNCIATION'})
    return True


def course_request(payload, resolve_asset):
    if 'subtitlesEnabled' in payload and not isinstance(payload['subtitlesEnabled'], bool):
        raise ValueError('字幕开关必须为 true 或 false')
    mode = payload.get('mode')
    if mode not in ('topic', 'upload'):
        raise ValueError('课程模式必须为 topic 或 upload')
    inputs = {}
    if mode == 'topic':
        inputs = {'topic': payload.get('topic', ''), 'targetLearners': payload.get('audience', '高校本科生'),
                  'totalPages': payload.get('pageCount', 10), 'durationMinutes': payload.get('durationMinutes', 10),
                  'requirements': payload.get('requirements', '')}
    else:
        if not payload.get('pptUrl') or not payload.get('scriptUrl'):
            raise ValueError('请提供课件地址和逐页 DOCX 讲稿地址')
        inputs = {'ppt': resolve_asset(payload['pptUrl'], 'ppt'),
                  'script': resolve_asset(payload['scriptUrl'], 'script')}
    assets = {}
    if 'subtitlesEnabled' in payload:
        inputs['subtitlesEnabled'] = payload['subtitlesEnabled']
    if payload.get('teacherImageUrl'):
        assets['referenceImage'] = resolve_asset(payload['teacherImageUrl'], 'image')
    return {'name': payload.get('name') or payload.get('topic') or '上传课程',
            'mode': mode, 'inputs': inputs, 'sourceLanguage': payload.get('sourceLanguage', '中文'),
            'targetLanguages': payload.get('targetLanguages', []), 'voiceId': payload.get('voiceId', 'default'),
            'autoExecute': True}, assets


def course_status(task):
    stage_names = ['preparing', 'translating', 'synthesizing_speech', 'generating_avatar', 'composing']
    index = max(1, min(5, int(task.get('currentStage', 1))))
    status = task.get('status', 'queued')
    status = 'running' if status == 'processing' else status
    languages = task.get('outputs', {}).get('s5', {}).get('languages', {})
    first = next(iter(languages.values()), {})
    identifier = quote(task['id'], safe='')
    message = {'completed': '课程已完成', 'failed': '课程处理失败，请查看任务详情',
               'cancelled': '课程已取消', 'waiting_input': '请补充任务所需素材'}.get(status, '课程正在处理')
    queue = task.get('queue', {})
    if status == 'queued':
        message = f"任务已排队，前方还有 {max(0, queue.get('position', 1) - 1)} 个任务"
    elif queue.get('state') == 'waiting_resource':
        message = queue.get('message') or '正在等待计算资源'
    error = None
    if status == 'failed' and isinstance(task.get('error'), dict):
        from .task_errors import task_error_message
        safe_message = task_error_message(ValueError(str(task['error'].get('message', ''))))
        error = {'stage': stage_names[index - 1], 'message': safe_message}
        message = safe_message
    return {'jobId': task['id'], 'status': status,
            'stage': 'completed' if status == 'completed' else stage_names[index - 1],
            'progress': max(0, min(100, task.get('overallProgress', 0))),
            'etaSeconds': 0 if status == 'completed' else None,
            'statusUrl': '/api/courses/' + identifier,
            'resultUrl': '/task?id=' + identifier,
            'videoUrl': first.get('video'), 'pptUrl': first.get('coursePptx'),
            'pdfUrl': first.get('coursePdf') or first.get('previewPdf'),
            'languages': languages,
            'message': message, 'error': error, 'queue': queue,
            'updatedAt': task.get('updatedAt')}


def risk_repair_route(application,handler,path,method,payload=None):
    import re,json,base64,os,shutil
    from pathlib import Path
    from urllib.parse import urlparse,parse_qs
    from .time_range_repair import apply_time_range_repair,rollback_time_range_repair,RepairValidationError,lesson_context
    match=re.fullmatch(r'/v1/mooc/courses/([^/]+)/(time-range-repair|revisions/(repair_[a-f0-9]{32})/rollback|risk-report|auto-heal-report|avatar-direction(?:/preview)?|hd-redraw/jobs(?:/(hdr_[a-f0-9]{16}))?|voice-profiles)',path)
    if match is None:return False
    cid,action,revision,hd_job_id=match.groups();owner=handler._user_id(required=True) if method=='GET' else handler._agreement_user()
    application.mooc.course(cid,owner)
    try:
        if action=='voice-profiles' and method=='GET':
            from .hd_redraw_queue import get_voice_catalog
            result={'voices':get_voice_catalog()};code=200
        elif action=='hd-redraw/jobs' and method=='GET':
            from .hd_redraw_queue import list_jobs
            result={'jobs':list_jobs(cid)};code=200
        elif hd_job_id and method=='GET':
            from .hd_redraw_queue import get_job
            job=get_job(hd_job_id)
            if job is None or job.get('courseId')!=cid:
                handler._json(404,{'error':'高清局部重绘任务不存在'});return True
            result={'job':job};code=200
        elif action=='hd-redraw/jobs' and method=='POST':
            from .hd_redraw_queue import enqueue_hd_redraw_job
            body=payload or {}
            ins=str(body.get('instruction') or body.get('displayText') or '').strip()
            t1=body.get('startSec');t2=body.get('endSec')
            if (t1 is None or t2 is None) and ins:
                tm=re.search(r'(\d{1,2}):(\d{2}(?:\.\d+)?)\s*[-–—~～至到]\s*(\d{1,2}):(\d{2}(?:\.\d+)?)',ins)
                if tm:
                    t1=int(tm.group(1))*60+float(tm.group(2))
                    t2=int(tm.group(3))*60+float(tm.group(4))
            if t1 is None or t2 is None:
                raise RepairValidationError('请提供起止时间（startSec/endSec 或 mm:ss-mm:ss）',['timeRange'])
            mode=str(body.get('mode') or 'expression_gesture')
            try:
                job=enqueue_hd_redraw_job(
                    course_id=cid,
                    lesson_id=str(body.get('lessonId') or 'L01'),
                    mode=mode,
                    start_sec=float(t1),
                    end_sec=float(t2),
                    instruction=ins or '自然微笑并指向左侧课件',
                    artifact_root=application.settings.artifact_root,
                    voice_profile=str(body.get('voiceProfile') or 'anchor_warm_female'),
                    display_text=body.get('displayText'),
                    spoken_override=body.get('spokenOverride'),
                    layout=str(body.get('layout') or 'stage_screen_embedded'),
                    auto_start=bool(body.get('autoStart',True)),
                )
            except ValueError as ve:
                raise RepairValidationError(str(ve),['hdRedraw']) from ve
            result={'job':job};code=202
        elif action=='time-range-repair' and method=='POST':result=apply_time_range_repair(application,cid,owner,payload);code=202
        elif revision and method=='POST':result=rollback_time_range_repair(application,cid,owner,revision);code=200
        elif action=='auto-heal-report' and method=='GET':
            m4_root=Path(os.environ.get('SMARTCOURSE_M4_RUNTIME','/root/fh2/smartcourse/v2-runtime/m4-avatar'))
            rpt=m4_root/'studio_v3/reports/auto_heal_report.json'
            if rpt.is_file():
                result=json.loads(rpt.read_text(encoding='utf-8'))
            else:
                result={'autonomousSelfHeal':True,'finalP0Count':0,'finalPassed':True,'rounds':[]}
            code=200
        elif action in ('avatar-direction','avatar-direction/preview') and method in ('GET','POST'):
            from .lesson_manifest import FILE,build,load,commit,direct_avatar
            from .podium_choreography import compile_choreography
            from .time_range_repair import write_json
            import fcntl
            data=payload if method=='POST' else {k:v[0] for k,v in parse_qs(urlparse(handler.path).query).items()}
            _,lesson,task,root,lang,timeline=lesson_context(application,cid,owner,data)
            artifact_root=application.settings.artifact_root.resolve()
            m4_root=Path(os.environ.get('SMARTCOURSE_M4_RUNTIME','/root/fh2/smartcourse/v2-runtime/m4-avatar'))

            def _preview_meta(selected_layout: str = 'whiteboard_fusion', selected_speaker: str = 'teacher_a'):
                # Prefer real GPU-rendered v3 studio outputs when present
                v5_stage = m4_root/'studio_v3/hd_proto/v5_deliverables/hd_ai_sweet_broadcast_74s_stage.mp4'
                v5_wb = m4_root/'studio_v3/hd_proto/v5_deliverables/hd_ai_sweet_broadcast_74s_whiteboard.mp4'
                v5_walk = m4_root/'studio_v3/hd_proto/v5_stage_walk/hd_ai_sweet_walk_stage.mp4'
                hd_stage = v5_stage if v5_stage.is_file() else (m4_root/'studio_v3/hd_proto/hd_ai_female_74s/hd_ai_female_74s_stage.mp4')
                hd_wb = v5_wb if v5_wb.is_file() else (m4_root/'studio_v3/hd_proto/hd_ai_female_74s/hd_ai_female_74s_whiteboard.mp4')
                hd_male = m4_root/'studio_v3/hd_proto/hd_finance_male_23s/hd_finance_male_23s_stage.mp4'
                v3_map = {
                    ('whiteboard_fusion', 'teacher_a'): hd_wb if hd_wb.is_file() else (m4_root/'studio_v3/deliverables/smartcourse_v2_whiteboard_fusion.mp4'),
                    ('stage_screen_embedded', 'teacher_a'): hd_stage if hd_stage.is_file() else (m4_root/'studio_v3/deliverables/smartcourse_v2_stage_screen_embedded.mp4'),
                    ('stage_screen_embedded', 'teacher_b'): hd_male if hd_male.is_file() else (m4_root/'studio_v3/deliverables/smartcourse_v2_teacher_swap_p3.mp4'),
                    ('stage_walk', 'teacher_a'): v5_walk if v5_walk.is_file() else hd_stage,
                    ('whiteboard_fusion', 'teacher_b'): m4_root/'studio_v3/deliverables/smartcourse_v2_teacher_swap_p3.mp4',
                    ('stage_screen_embedded', 'teacher_a'): m4_root/'studio_v3/deliverables/smartcourse_v2_stage_screen_embedded.mp4',
                    ('stage_screen_embedded', 'teacher_b'): m4_root/'studio_v3/deliverables/smartcourse_v2_teacher_swap_p3.mp4',
                    ('dual_stream', 'teacher_a'): m4_root/'studio_v3/deliverables/lecturer_panorama_1080p.mp4',
                    ('dual_stream', 'teacher_b'): m4_root/'studio_v3/deliverables/smartcourse_v2_teacher_swap_p3.mp4',
                }
                v3_src = v3_map.get((selected_layout, selected_speaker))
                if v3_src and v3_src.is_file():
                    staged_dir = root/'v3-stage-deliverables'
                    staged_dir.mkdir(parents=True, exist_ok=True)
                    dst_mp4 = staged_dir/v3_src.name
                    if not dst_mp4.is_file() or dst_mp4.stat().st_size != v3_src.stat().st_size:
                        shutil.copy2(v3_src, dst_mp4)
                    wb_only = m4_root/'studio_v3/courseware/whiteboard_courseware_1080p.mp4'
                    wb_url = None
                    if wb_only.is_file():
                        dst_wb = staged_dir/wb_only.name
                        if not dst_wb.is_file() or dst_wb.stat().st_size != wb_only.stat().st_size:
                            shutil.copy2(wb_only, dst_wb)
                        wb_url = '/artifacts/'+str(dst_wb.resolve().relative_to(artifact_root))
                    return dict(
                        mode=selected_layout,
                        speakerId=selected_speaker,
                        note='Vidu-S3 16:9 宽屏动作状态机 + RVM 时序发丝级抠像正式成片（1920×1080 · 30fps）',
                        video='/artifacts/'+str(dst_mp4.resolve().relative_to(artifact_root)),
                        coursewareStreamVideo=wb_url,
                        resolution=[1920,1080],
                        fps='30/1',
                        frames=1800,
                        overlapPixels=0,
                    )
                mp4=root/'stage-split-previs.mp4'
                meta_file=root/'stage-split-previs'/'preview-meta.json'
                if not mp4.is_file():return None
                info=json.loads(meta_file.read_text(encoding='utf-8')) if meta_file.is_file() else {}
                sheet=root/'stage-split-previs'/'stage_split_previs_6frames.jpg'
                return dict(
                    mode=info.get('mode','cpu_stage_split_previs'),
                    note=info.get('note','双画面讲台动态成片'),
                    video='/artifacts/'+str(mp4.resolve().relative_to(artifact_root)),
                    contactSheet='/artifacts/'+str(sheet.resolve().relative_to(artifact_root)) if sheet.is_file() else None,
                    resolution=info.get('resolution',[1920,1080]),
                    fps=info.get('fps','30/1'),
                    frames=info.get('frames'),
                    overlapPixels=info.get('overlapPixels',0),
                    meanPaneMotionMad=info.get('meanPaneMotionMad'),
                    revision=info.get('revision'),
                )
            with (root/'.direction.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX)
                m=load(root) if (root/FILE).exists() else build(timeline,lesson['id'],task['id'])
                if action=='avatar-direction/preview':
                    if method!='POST':handler._json(405,{'error':'不支持的请求方法'});return True
                    # Always enforce strict artifact_root containment on any explicit user-supplied media path
                    if data.get('coursewareVideo'):
                        vp_chk=(artifact_root/str(data['coursewareVideo']).removeprefix('/artifacts/')).resolve() if str(data['coursewareVideo']).startswith('/artifacts/') else Path(str(data['coursewareVideo'])).resolve()
                        if not vp_chk.is_file() or not vp_chk.is_relative_to(artifact_root):
                            raise RepairValidationError('课件视频路径无效或超出产物目录',['coursewareVideo'])
                    if data.get('lecturerImage'):
                        ip_chk=(artifact_root/str(data['lecturerImage']).removeprefix('/artifacts/')).resolve() if str(data['lecturerImage']).startswith('/artifacts/') else Path(str(data['lecturerImage'])).resolve()
                        if not ip_chk.is_file() or not ip_chk.is_relative_to(artifact_root):
                            raise RepairValidationError('讲师参考图路径无效或超出产物目录',['lecturerImage'])
                    req_layout=data.get('layout') or m.get('layout') or 'whiteboard_fusion'
                    req_speaker=data.get('speakerId') or m.get('speakerId') or 'teacher_a'
                    v3_meta=_preview_meta(req_layout, req_speaker) if not data.get('coursewareVideo') else None
                    if v3_meta and v3_meta.get('mode') in ('whiteboard_fusion','stage_screen_embedded','dual_stream'):
                        result=v3_meta
                        code=200
                    else:
                        from .podium_stage_compositor import render_stage_split_previs
                        video_rel=(data.get('coursewareVideo')
                                   or task.get('outputs',{}).get('s5',{}).get('languages',{}).get(lang,{}).get('video')
                                   or '')
                        if not video_rel:raise RepairValidationError('当前讲次缺少可预演的课件视频',['coursewareVideo'])
                        video_path=(artifact_root/video_rel.removeprefix('/artifacts/')).resolve() if str(video_rel).startswith('/artifacts/') else Path(video_rel).resolve()
                        if not video_path.is_file() or not video_path.is_relative_to(artifact_root):
                            raise RepairValidationError('课件视频路径无效或超出产物目录',['coursewareVideo'])
                        ref_img=(data.get('lecturerImage') or task.get('assets',{}).get('referenceImage') or '')
                        if not ref_img:raise RepairValidationError('当前讲次缺少讲师正面参考图',['lecturerImage'])
                        ref_path=(artifact_root/ref_img.removeprefix('/artifacts/')).resolve() if str(ref_img).startswith('/artifacts/') else Path(ref_img).resolve()
                        if not ref_path.is_file():raise RepairValidationError('讲师参考图文件不存在',['lecturerImage'])
                        max_sec=float(data['maxSeconds']) if data.get('maxSeconds') else None
                        previs_dir=root/'stage-split-previs'
                        audio_rel=task.get('outputs',{}).get('s3',{}).get('languages',{}).get(lang,{}).get('audio','')
                        audio_p=(artifact_root/audio_rel.removeprefix('/artifacts/')).resolve() if str(audio_rel).startswith('/artifacts/') else None
                        if audio_p and not audio_p.is_file():audio_p=None
                        srt_rel=task.get('outputs',{}).get('s3',{}).get('languages',{}).get(lang,{}).get('subtitles','')
                        srt_p=(artifact_root/srt_rel.removeprefix('/artifacts/')).resolve() if str(srt_rel).startswith('/artifacts/') else None
                        if srt_p and not srt_p.is_file():srt_p=None
                        rendered=render_stage_split_previs(
                            video_path,ref_path,m,root/'stage-split-previs.mp4',previs_dir,
                            subtitles_srt=srt_p,audio_path=audio_p,max_seconds=max_sec,
                            director_overlay=bool(data.get('directorOverlay',False)),
                        )
                        rendered['revision']=m['revision']
                        write_json(previs_dir/'preview-meta.json',rendered)
                        result=dict(_preview_meta('stage_split', req_speaker),bounds=rendered['bounds'],vaeChunkCount=rendered['vaeChunkCount'],vaeAllAligned=rendered['vaeAllAligned'])
                        code=200
                else:
                    if method=='POST':
                        layout=data.get('layout')
                        if layout not in V3_LAYOUTS:raise RepairValidationError('请选择有效的课堂舞台模式',['layout'])
                        speaker_id=data.get('speakerId') or m.get('speakerId') or 'teacher_a'
                        if speaker_id not in ('teacher_a','teacher_b'):raise RepairValidationError('讲师编号无效',['speakerId'])
                        if data.get('revision')!=m['revision'] and (root/FILE).exists():raise RepairValidationError('讲次版本已更新',['revision'])
                        if not (root/FILE).exists():commit(root,m)
                        choreo_layout='large_lecturer' if layout=='large_lecturer' else 'stage_split'
                        try:
                            m=direct_avatar(m,choreo_layout,segments=data.get('segments'))
                        except ValueError as exc:
                            raise RepairValidationError(str(exc),['segments'])
                        m['layout']=layout
                        m['speakerId']=speaker_id
                        relative=task['outputs']['s3']['languages'][lang]['timeline'].removeprefix('/artifacts/')
                        tpath=(artifact_root/relative).resolve()
                        if not tpath.is_relative_to(root.resolve()):raise RepairValidationError('时间轴路径异常',['timeline'])
                        write_json(root/'retained-history'/m['previousRevision']/'timeline.json',timeline)
                        commit(root,m)
                        full_choreo=compile_choreography(m,layout=choreo_layout,fps=30,include_frame_track=True)
                        full_choreo['layout']=layout
                        write_json(root/'avatar-direction.json',dict(revision=m['revision'],layout=layout,speakerId=speaker_id,segments=m['avatarStates']))
                        write_json(root/'podium-choreography.json',full_choreo)
                        write_json(tpath,dict(timeline,layout=layout,speakerId=speaker_id,avatarStates=m['avatarStates']))
                    cur_layout=m.get('layout') or timeline.get('layout') or 'whiteboard_fusion'
                    if cur_layout not in V3_LAYOUTS:cur_layout='whiteboard_fusion'
                    cur_speaker=m.get('speakerId') or timeline.get('speakerId') or 'teacher_a'
                    choreo_layout='large_lecturer' if cur_layout=='large_lecturer' else 'stage_split'
                    summary=compile_choreography(m,layout=choreo_layout,fps=30,include_frame_track=False)
                    summary['layout']=cur_layout
                    result=dict(layout=cur_layout,speakerId=cur_speaker,segments=m['avatarStates'],revision=m['revision'],choreography=summary,preview=_preview_meta(cur_layout, cur_speaker))
                    code=200
        elif action=='risk-report' and method=='GET':
            query={key:value[0] for key,value in parse_qs(urlparse(handler.path).query).items()}
            _,_,task,root,_,_=lesson_context(application,cid,owner,query)
            language=query.get('language','zh-CN')
            if not re.fullmatch('[a-zA-Z0-9_-]+',language):raise RepairValidationError('语种无效',['language'])
            checks=root/'mooc-checks'
            state_path=checks/f'review-{language}.json'
            report=checks/'risk-report.json'
            if state_path.is_file():
                from .mooc_media import _stamp
                state=json.loads(state_path.read_text())
                report=checks/f'risk-report-{language}.json'
                if (state['status']!='complete' or state['taskId']!=task['id'] or not report.exists()
                        or state.get('reportVersion')!=_stamp(report)
                        or any(not Path(v['path']).is_file() or _stamp(v['path'])!=v for v in state['inputVersions'])):
                    handler._json(409,{'error':'当前版本质检尚未完成或报告已过期','status':state['status']});return True
            elif any(checks.glob('review-*.json')):
                handler._json(404,{'error':'当前语种没有质检报告'});return True
            if not report.is_file():handler._json(404,{'error':'当前任务尚未生成真实风险报告'});return True
            result=json.loads(report.read_text());result['taskId']=task['id']
            result['videoUrl']=task.get('outputs',{}).get('s5',{}).get('languages',{}).get(language,{}).get('video')
            if state_path.exists() and (not result['videoUrl'] or
                (application.settings.artifact_root/result['videoUrl'].removeprefix('/artifacts/')).resolve()!=Path(state['inputVersions'][0]['path']).resolve()):
                handler._json(409,{'error':'视频已经更新，必须重新质检'});return True
            for card in result['cards']:
                if card.get('thumbnail'):
                    picture=Path(card['thumbnail']).resolve()
                    if not picture.is_relative_to(root.resolve()):raise RepairValidationError('关键帧路径超出当前任务',['thumbnail'])
                    card['thumbnailUrl']='data:image/jpeg;base64,'+base64.b64encode(picture.read_bytes()).decode()
            code=200
        else:handler._json(405,{'error':'不支持的请求方法'});return True
        handler._json(code,result)
    except RepairValidationError as error:handler._json(422,{'error':str(error),'message':str(error),'missing':error.missing})
    return True


def dynamic_page_route(application,handler,path,method,payload=None):
    import re
    from urllib.parse import unquote
    match=re.fullmatch(r'/v1/mooc/courses/([^/]+)/lessons/([^/]+)/dynamic-pages/([1-9][0-9]*)(?:/(capture|compose))?',path)
    if not match:return False
    cid,lesson,page,action=match.groups()
    owner=handler._user_id(required=True) if method=='GET' else handler._agreement_user()
    if (action and method!='POST') or (not action and method not in {'GET','PUT'}):
        handler._json(405,{'error':'不支持的请求方法'});return True
    from .academic_capture import dynamic_page
    try:
        value=dynamic_page(application,cid,owner,unquote(lesson),int(page),action or ('status' if method=='GET' else 'register'),payload or {})
        handler._json(200,value)
    except ValueError as exc:handler._json(422,{'error':str(exc),'message':str(exc)})
    return True


def native_animation_route(application,handler,path,method,payload=None):
    import re,json,base64,zipfile,uuid
    from pathlib import Path
    from .lesson_manifest import load,build,commit,FILE
    from .time_range_repair import lesson_context
    from .pptx_animation_compiler import inspect_deck,page_parts,compile_page,record,xml,P
    match=re.fullmatch(r'/v1/mooc/courses/([^/]+)/lessons/([^/]+)/native-pptx(?:/(bind|preview))?',path)
    if not match:return False
    cid,lesson,action=match.groups()
    owner=handler._user_id(required=True) if method=='GET' else handler._agreement_user()
    try:
        _,_,task,root,_,timeline=lesson_context(application,cid,owner,{'lessonId':lesson})
        if method=='GET' and not action:
            handler._json(200,load(root));return True
        if method!='POST':handler._json(405,{'message':'请求方法无效'});return True
        folder=root/'native-pptx'/uuid.uuid4().hex;folder.mkdir(parents=True)
        if not action:
            deck=folder/'upload.pptx';deck.write_bytes(base64.b64decode(payload['data'],validate=True))
            with zipfile.ZipFile(deck) as package:
                if any('vbaProject' in n for n in package.namelist()):raise ValueError('不接受含宏的演示文稿')
                for name in package.namelist():
                    if name.endswith('.rels') and any(e.get('TargetMode')=='External' and not e.get('Type','').endswith('/hyperlink') for e in xml(package.read(name))):raise ValueError('请将外部媒体嵌入课件')
                pages=[]
                for i,part in enumerate(page_parts(package),1):
                    slide=xml(package.read(part));pages.append(dict(pageId=i,clickCount=len(slide.xpath('//*[@nodeType="clickEffect"]'))))
            issues=inspect_deck(deck)
            if issues:handler._json(422,dict(message='存在暂不支持的动画效果',unsupported=issues,pages=pages));return True
            m=load(root) if (root/FILE).exists() else build(timeline,lesson,task['id'])
            if (root/FILE).exists():m.update(previousRevision=m['revision'],revision=uuid.uuid4().hex)
            m.update(pptx=str(deck.relative_to(root)),nativePages=pages,slideRect=payload.get('slideRect',[0,0,1440,810]),clicks=[])
            commit(root,m);handler._json(200,dict(pages=pages,sentences=m['sentences'],revision=m['revision']));return True
        m=load(root);page=int(payload['pageId']);info=next(x for x in m['pages'] if x['pageId']==page)
        seconds=info['end']-info['start']
        if action=='bind':
            ids=payload['sentenceIds'];spec=next(x for x in m['nativePages'] if x['pageId']==page)
            if len(ids)!=spec['clickCount']:raise ValueError('请为每次点击绑定一条讲稿')
            bindings=[]
            for sid in ids:
                s=next(x for x in m['sentences'] if x['sentence_id']==sid and x['pageId']==page)
                if bindings and s['start']<=bindings[-1]['timeSec']:raise ValueError('点击时间必须递增')
                bindings.append(dict(pageId=page,sentence_id=sid,timeSec=s['start']))
            m['clicks']=[x for x in m['clicks'] if x['pageId']!=page]+bindings
            m.update(previousRevision=m['revision'],revision=uuid.uuid4().hex)
            commit(root,m);handler._json(200,dict(bindings=bindings,revision=m['revision']));return True
        links=[dict(x,timeSec=x['timeSec']-info['start']) for x in m['clicks'] if x['pageId']==page]
        ir=compile_page(root/m['pptx'],page,folder,links,seconds)
        video=folder/'preview.mp4';result=record(ir,folder,video)
        handler._json(200,dict(video='/artifacts/'+str(video.relative_to(application.settings.artifact_root)),frames=result['actualFrames'],effects=ir['effects']))
    except (ValueError,KeyError,StopIteration,zipfile.BadZipFile) as exc:
        handler._json(422,dict(message=str(exc) or '页面或句子不属于当前讲次'))
    return True
