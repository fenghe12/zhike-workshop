"""Strict time-range intent parsing and retained, reversible revision dispatch.
Supports all 5 conversational local repair operations:
  1. pronunciation_patch (IPA / homophone_word / pinyin_inpaint / cmu_phoneme / alias_text + GPU mouth re-render)
  2. avatar_expression_gesture_patch (expression or step+turn+point+lower gesture)
  3. avatar_identity_swap ('把这个人换一个人进去', Lecturer A <-> Male Lecturer B)
  4. slide_text_or_animation_patch (editable PPTX / dynamic animation re-capture)
  5. timing_offset_patch (sample-accurate local audio realign)
"""
from __future__ import annotations
import copy,json,math,os,re,shutil,time,uuid
from pathlib import Path
try:
    from jsonschema import Draft202012Validator
except ImportError:  # pragma: no cover
    class _SimpleError:
        def __init__(self, message, path=()):
            self.message = message
            self.path = list(path)

    class Draft202012Validator:  # type: ignore[no-redef]
        def __init__(self, schema):
            self.schema = schema

        def _check(self, value, schema, path):
            t = schema.get("type")
            if t == "object":
                if not isinstance(value, dict):
                    yield _SimpleError(f"{value!r} is not of type 'object'", path)
                    return
                for req in schema.get("required", ()):
                    if req not in value:
                        yield _SimpleError(f"{req!r} is a required property", path)
                props = schema.get("properties", {})
                if schema.get("additionalProperties") is False:
                    for k in value:
                        if k not in props:
                            yield _SimpleError(f"Additional properties are not allowed ({k!r} was unexpected)", (*path, k))
                for k, sub in props.items():
                    if k in value:
                        yield from self._check(value[k], sub, (*path, k))
            elif t == "string":
                if not isinstance(value, str):
                    yield _SimpleError(f"{value!r} is not of type 'string'", path)
                elif "minLength" in schema and len(value) < schema["minLength"]:
                    yield _SimpleError(f"{value!r} is too short", path)
            elif t == "number":
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    yield _SimpleError(f"{value!r} is not of type 'number'", path)
                else:
                    if "minimum" in schema and value < schema["minimum"]:
                        yield _SimpleError(f"{value!r} is less than the minimum of {schema['minimum']}", path)
                    if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
                        yield _SimpleError(f"{value!r} is less than or equal to the minimum of {schema['exclusiveMinimum']}", path)
            elif t == "integer":
                if isinstance(value, bool) or not isinstance(value, int):
                    yield _SimpleError(f"{value!r} is not of type 'integer'", path)
            elif t == "array":
                if not isinstance(value, list):
                    yield _SimpleError(f"{value!r} is not of type 'array'", path)
                    return
                if "minItems" in schema and len(value) < schema["minItems"]:
                    yield _SimpleError(f"{value!r} is too short", path)
                if "maxItems" in schema and len(value) > schema["maxItems"]:
                    yield _SimpleError(f"{value!r} is too long", path)
                if "items" in schema:
                    for idx, item in enumerate(value):
                        yield from self._check(item, schema["items"], (*path, idx))
            if "enum" in schema and value not in schema["enum"]:
                yield _SimpleError(f"{value!r} is not one of {schema['enum']!r}", path)

        def iter_errors(self, value):
            yield from self._check(value, self.schema, ())

OPS=['pronunciation_patch','avatar_expression_gesture_patch','avatar_identity_swap','slide_text_or_animation_patch','timing_offset_patch']
V3_STAGE_LAYOUTS={'stage_split','whiteboard_fusion','stage_screen_embedded','dual_stream'}
REQUEST_SCHEMA={'type':'object','required':['lessonId','instruction'],'additionalProperties':False,'properties':{
    'lessonId':{'type':'string','minLength':1},'instruction':{'type':'string','minLength':1},
    'startSec':{'type':'number','minimum':0},'endSec':{'type':'number','exclusiveMinimum':0},
    'language':{'type':'string','minLength':1},'lexicon':{'type':'object'}}}
INTENT_SCHEMA={'type':'object','required':['lessonId','startSec','endSec','instruction','operation','pageIds','sentenceIds','audioSpan','avatarSpan','parameters'],
 'additionalProperties':False,'properties':{'lessonId':{'type':'string'},'startSec':{'type':'number','minimum':0},'endSec':{'type':'number'},
 'instruction':{'type':'string'},'operation':{'enum':OPS},'pageIds':{'type':'array','minItems':1,'items':{'type':'integer'}},
 'sentenceIds':{'type':'array','minItems':1,'items':{'type':'string'}},'audioSpan':{'type':'array','minItems':2,'maxItems':2,'items':{'type':'number'}},
 'avatarSpan':{'type':'array','minItems':2,'maxItems':2,'items':{'type':'number'}},'parameters':{'type':'object'}}}

class RepairValidationError(ValueError):
    status_code=422
    def __init__(self,message,missing=()):super().__init__(message);self.missing=list(missing)

def validate(value,schema):
    errors=list(Draft202012Validator(schema).iter_errors(value))
    if errors:raise RepairValidationError('; '.join(e.message for e in errors),['.'.join(map(str,e.path)) or 'request' for e in errors])

def _infer_pronunciation_mode(spoken_spec: str) -> str:
    s = spoken_spec.strip()
    if (s.startswith('/') and s.endswith('/')) or any(c in s for c in 'ˈˌɪɛæəʌɑɔʊθðʃʒŋɹ'):
        return 'ipa_phoneme'
    if re.search(r'\[[a-z]+\]\[[^\[\]]+\]', s):
        return 'pinyin_inpaint'
    if re.fullmatch(r'(?:\[[A-Z]+[012]?\]\s*)+', s) or re.fullmatch(r'(?:[A-Z]{1,2}[012]?\s+)+[A-Z]{1,2}[012]?', s):
        return 'cmu_phoneme'
    if re.search(r'([\u4e00-\u9fff]{2,6})的([\u4e00-\u9fff])', s) or s.startswith(('按', '像', '参考')):
        return 'homophone_word'
    return 'alias_text'

def parse_time_range(payload,timeline):
    validate(payload,REQUEST_SCHEMA);text=payload['instruction'].strip();start=payload.get('startSec');end=payload.get('endSec')
    stamp=re.search(r'(?<!\d)(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:\.(\d+))?\s*[-–—~～至到]\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:\.(\d+))?',text)
    if stamp:
        groups=stamp.groups()
        def seconds(values):
            hour,minute,second,fraction=values
            if int(second)>=60 or hour is not None and int(minute)>=60:raise RepairValidationError('时间格式无效',['startSec','endSec'])
            return int(hour or 0)*3600+int(minute)*60+int(second)+float('0.'+(fraction or '0'))
        parsed_start,parsed_end=seconds(groups[:4]),seconds(groups[4:])
        if start is not None and abs(start-parsed_start)>1e-6 or end is not None and abs(end-parsed_end)>1e-6:
            raise RepairValidationError('文字时间与结构化时间不一致',['startSec','endSec'])
        start,end=parsed_start,parsed_end
    if start is None or end is None:raise RepairValidationError('需要明确的起止时间',['startSec','endSec'])
    duration=max(float(p['end_time']) for p in timeline['pages'])
    if not all(math.isfinite(v) for v in (start,end)) or not 0<=start<end<=duration:
        raise RepairValidationError('时间区间超出实际课程时长',['validTimeRange'])
    signals={
        'pronunciation_patch':bool(re.search(r'读音|发音|误读|改音|读作|念成|念作|按.*音标|按.*读',text)),
        'avatar_identity_swap':bool(re.search(r'换人|换个?老师|换一?个人|换成.*(?:男|女)?(?:老师|讲师)|替换讲师|替换人物|讲师\s*[ABab]',text)),
        'avatar_expression_gesture_patch':bool(re.search(r'表情|微笑|眨眼|手势|上半脸|面部|僵硬|指向|双手|点头|移步|换位|重心|转身',text)),
        'slide_text_or_animation_patch':bool(re.search(r'课件|幻灯片|PPT|动画|公式|画布|标题|白板卡片',text,re.I)) or (bool(re.search(r'(?:把|将)[^“"「『\n]{0,16}[“"「『].+?[”"」』]\s*(?:改成|改为|替换为|换成)\s*[“"「『].+?[”"」』]',text)) and not bool(re.search(r'读音|发音|误读|改音|读作|念成|念作|音标',text))),
        'timing_offset_patch':bool(re.search(r'同步|唇形|音画|对齐|偏移|延后|提前|延迟',text))}
    if signals['avatar_identity_swap']:
        signals['avatar_expression_gesture_patch']=False
        signals['slide_text_or_animation_patch']=False
    if signals['avatar_expression_gesture_patch'] and re.search(r'指向|示意|抬手|转身',text) and not re.search('替换|改字|改成数字|修改公式|提前|延后|推迟',text):
        signals['slide_text_or_animation_patch']=False
    if signals['slide_text_or_animation_patch'] and not re.search('唇形|音画',text):
        signals['timing_offset_patch']=False
    candidates=[key for key,value in signals.items() if value]
    if len(candidates)!=1:raise RepairValidationError('需要一个明确的局部修改目标',['atomicOperation'])
    operation=candidates[0];parameters={}
    if operation=='avatar_identity_swap':
        parameters['targetSpeakerId']='teacher_b' if re.search(r'男|讲师\s*[Bb]|老师\s*[Bb]|陈老师',text) else 'teacher_a'
    elif operation=='slide_text_or_animation_patch' and '从上一版恢复这段课件画面' in text:
        parameters={'restorePreviousFrames':True}
    elif operation=='slide_text_or_animation_patch':
        from .native_repair import parse_slide
        try:
            parameters=parse_slide(text)
            for _k in ('oldText','newText'):
                if isinstance(parameters.get(_k),str):parameters[_k]=parameters[_k].strip('“”"\'「」『』《》 ')
        except ValueError as e:
            m_rep = re.search(r'(?:把|将)[^“"「『\n]{0,16}[“"「『](.+?)[”"」』]\s*(?:改成|改为|替换为|换成)\s*[“"「『](.+?)[”"」』]', text)
            if m_rep:
                parameters={'deferredSlideEdit':True,'requestedChange':text,'oldText':m_rep.group(1),'newText':m_rep.group(2)}
            elif re.search(r'字号|颜色|速度|重绘|动画|标题|公式|背景|布局|放大|缩小|加粗|增大|减慢|加快|改为|改成|替换',text):
                parameters={'deferredSlideEdit':True,'requestedChange':text}
            else:
                raise RepairValidationError(str(e),['slideTarget','change']) from e
    if operation=='timing_offset_patch':
        offset=re.search(r'(提前|延后|延迟|偏移)\s*([+\-]?\d+(?:\.\d+)?)\s*(毫秒|ms|秒|s)',text,re.I)
        if not offset:raise RepairValidationError('同步修改需要明确方向与偏移量',['offsetSeconds'])
        value=float(offset[2])/(1000 if offset[3] in {'毫秒','ms'} else 1)
        parameters['offsetSeconds']=-abs(value) if offset[1]=='提前' else value
    if operation=='pronunciation_patch':
        spec=re.search(r'[“"「](.+?)[”"」]\s*(?:读作|念作|念成|发音改为|按(?:音标)?)\s*[“"「](.+?)[”"」](?:读|发音)?',text)
        if spec:
            parameters.update(displayTerm=spec[1],spokenSpec=spec[2],mode=_infer_pronunciation_mode(spec[2]))
        elif not payload.get('lexicon'):raise RepairValidationError('改音需要原词与读法，或已校验词典',['displayTerm','spokenSpec'])
    pages=[int(p['page_id']) for p in timeline['pages'] if p['start_time']<end and p['end_time']>start]
    sentences=[s['id'] for s in timeline.get('subtitles',[]) if s['start']<end and s['end']>start]
    if not pages or not sentences:raise RepairValidationError('该时间段未关联到课程句子',['pageIds','sentenceIds'])
    value={'lessonId':payload['lessonId'],'startSec':start,'endSec':end,'instruction':text,'operation':operation,
        'pageIds':pages,'sentenceIds':list(dict.fromkeys(sentences)),'audioSpan':[start,end],'avatarSpan':[start,end],'parameters':parameters}
    validate(value,INTENT_SCHEMA);return value

def lesson_context(app,cid,owner,payload):
    course=app.mooc.course(cid,owner);lesson=next((x for x in course['lessons'] if x['id']==payload.get('lessonId')),None)
    if lesson is None:raise RepairValidationError('讲次不存在',['lessonId'])
    task=app.get_task(lesson['taskId']);root=app.pipeline_runner._task_root(task['id']);language=payload.get('language','zh-CN')
    speech=task.get('outputs',{}).get('s3',{}).get('languages',{}).get(language)
    if not speech or not speech.get('timeline'):raise RepairValidationError('当前讲次缺少真实音频时间轴',['timeline'])
    relative=speech['timeline'].removeprefix('/artifacts/');path=(app.settings.artifact_root/relative).resolve()
    if not path.is_relative_to(root.resolve()):raise RepairValidationError('时间轴未归属当前任务',['timeline'])
    return course,lesson,task,root,language,json.loads(path.read_text())

def write_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);pending=path.with_suffix('.pending.json')
    pending.write_text(json.dumps(value,ensure_ascii=False,indent=2));pending.replace(path)

def apply_time_range_repair(app,cid,owner,payload):
    import fcntl
    folder=app.mooc.folder(cid);folder.mkdir(parents=True,exist_ok=True)
    with (folder/'time-range-repair.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        course,lesson,task,root,language,timeline=lesson_context(app,cid,owner,payload)
        intent=parse_time_range(payload,timeline);rev='repair_'+uuid.uuid4().hex
        history=folder/'retained-history'/rev;history.mkdir(parents=True)
        dictionary=folder/'pronunciation-lexicon.json'
        write_json(history/'shared-files.json',{'pronunciation-lexicon.json':dictionary.exists()})
        if dictionary.exists():
            (history/'previous-shared').mkdir();shutil.copy2(dictionary,history/'previous-shared/pronunciation-lexicon.json')
        write_json(history/'previous-course.json',course);write_json(history/'request.json',payload);write_json(history/'intent.json',intent)
        originals=[]
        for path in root.rglob('*'):
            if path.is_file():originals.append({'relative':str(path.relative_to(root)),'bytes':path.stat().st_size,'mtimeNs':path.stat().st_mtime_ns})
        write_json(history/'original-files.json',originals)
        for name in ['mooc-checks','risk-report.json']:
            source=root/name
            if source.is_dir():shutil.copytree(source,history/'failed-records'/name,copy_function=shutil.copy2)
            elif source.is_file(): (history/'failed-records').mkdir(exist_ok=True);shutil.copy2(source,history/'failed-records'/name)
        record={'id':rev,'intent':intent,'previousTaskId':task['id'],'historyDirectory':str(history),'status':'DISPATCHING','createdNs':time.time_ns()}
        write_json(history/'revision.json',record)
        try:
            from .lesson_manifest import load as load_manifest,build as build_manifest,FILE as MANIFEST_FILE
            has_manifest=(root/MANIFEST_FILE).exists()
            cur_manifest=load_manifest(root) if has_manifest else None
            has_stage=bool(cur_manifest and cur_manifest.get('layout') in V3_STAGE_LAYOUTS)

            if intent['operation']=='avatar_expression_gesture_patch':
                manifest=cur_manifest or build_manifest(timeline,lesson['id'],task['id'])
                from .avatar_director import bind_gesture
                deck=(root/manifest['pptx']).resolve() if manifest.get('pptx') else root/'s2'/language/'translated.pptx'
                if not deck.resolve().is_relative_to(root.resolve()):raise RepairValidationError('课件超出当前任务',['deck'])
                eff_layout='stage_split' if manifest.get('layout') in V3_STAGE_LAYOUTS else manifest.get('layout','stage_split')
                gesture=bind_gesture(intent,deck if deck.is_file() else None,eff_layout)
                intent['parameters']['gesture']=gesture
                write_json(history/'intent.json',intent)
                jobs=[]
                for job in manifest['avatarJobs']:
                    left=max(job['start'],intent['startSec']);right=min(job['end'],intent['endSec'])
                    if right>left:jobs.append(dict({**job,**gesture},start=left,end=right,startFrame=round(left*30),endFrameExclusive=round(right*30),
                        sentenceIds=[sid for sid in job['sentenceIds'] if sid in intent['sentenceIds']],instruction=intent['instruction']))
                record.update(avatarJobs=jobs,executorMilestone='M4',courseId=cid,language=language,
                              mediaModified=False,sourceTaskId=task['id'])
            if intent['operation']=='pronunciation_patch':
                if len(intent['sentenceIds'])!=1:raise RepairValidationError('改音时间段需要精确定位一个句子',['singleSentenceRange'])
                lexicon=payload.get('lexicon')
                if lexicon is None:
                    from .pronunciation_lexicon import read_lexicon
                    lexicon=copy.deepcopy(read_lexicon(folder));p=intent['parameters']
                    mode=p.get('mode') or _infer_pronunciation_mode(p['spokenSpec'])
                    lexicon['entries'].append({'id':rev,'displayTerm':p['displayTerm'],'spokenSpec':p['spokenSpec'],'language':language,
                        'mode':mode,'asrExpectedForms':[p['displayTerm'],p['spokenSpec']],'forbiddenAsrForms':[],'scope':'sentence','lessonId':lesson['id'],
                        'sentenceId':intent['sentenceIds'][0],'caseSensitive':False,'enabled':True})
                from .pronunciation_service import pronunciation_apply
                result=pronunciation_apply(app,cid,owner,{'lessonId':lesson['id'],'language':language,'sentenceId':intent['sentenceIds'][0],'lexicon':lexicon,'composeVideo':has_stage})
                record.update(status='RENDERED_PENDING_QA' if result['videoCompositionJob'].get('video') else 'AUDIO_APPLIED_VIDEO_QUEUED',newTaskId=result['revisionTaskId'],result=result)
            elif intent['operation']=='slide_text_or_animation_patch' and intent['parameters'].get('deferredSlideEdit') and not has_manifest:
                record.update(status='PENDING_M4',executorMilestone='M4',courseId=cid,language=language,mediaModified=False,sourceTaskId=task['id'])
                write_json(folder/'pending-m4'/(rev+'.json'),record)
                write_json(history/'revision.json',record)
                return record
            else:
                from .time_range_repair_job import enqueue_repair_job
                if intent['operation'] in ('avatar_expression_gesture_patch','avatar_identity_swap'):
                    from .avatar_local_inpaint import require_engine
                    allow_previs=(os.environ.get('SMARTCOURSE_ALLOW_CPU_PODIUM_PREVIS')=='1'
                                  or intent.get('parameters',{}).get('previsMode')=='cpu_stage_split_previs')
                    engine_ok=True
                    try:require_engine()
                    except RuntimeError:engine_ok=False
                    if not (has_stage and (engine_ok or allow_previs)):
                        if payload.get('enqueueHdRedraw') or os.environ.get('SMARTCOURSE_LIVE_HD_GPU_QUEUE')=='1':
                            from .hd_redraw_queue import enqueue_hd_redraw_job
                            hd_mode = 'speaker_swap' if intent['operation']=='avatar_identity_swap' else 'expression_gesture'
                            hd_job = enqueue_hd_redraw_job(
                                course_id=cid, lesson_id=lesson['id'], mode=hd_mode,
                                start_sec=intent['startSec'], end_sec=intent['endSec'],
                                instruction=intent['instruction'],
                                artifact_root=app.settings.artifact_root,
                                voice_profile=str(payload.get('voiceProfile') or ('cctv_male_broadcast' if hd_mode=='speaker_swap' else 'anchor_warm_female')),
                            )
                            record.update(status='QUEUED_HD_GPU',executorMilestone='M4_HD_GPU_QUEUE',courseId=cid,language=language,
                                          mediaModified=False,sourceTaskId=task['id'],hdRedrawJobId=hd_job['jobId'],hdRedrawJob=hd_job)
                            write_json(history/'revision.json',record)
                            return record
                        record.update(status='PENDING_M4',executorMilestone='M4',courseId=cid,language=language,mediaModified=False,sourceTaskId=task['id'])
                        write_json(folder/'pending-m4'/(rev+'.json'),record)
                        write_json(history/'revision.json',record)
                        return record
                result=enqueue_repair_job(app,task,owner,intent,language,history)
                record.update(status=result['state'],newTaskId=result['taskId'],result=result)
                if intent['operation'] in ('avatar_expression_gesture_patch','avatar_identity_swap'):record['mediaModified']=True
            def bind(value):
                current=next(x for x in value['lessons'] if x['id']==lesson['id'])
                if current['taskId'] not in {task['id'],record['newTaskId']}:raise RepairValidationError('讲次版本已变化，请重新提交',['currentTaskId'])
                current['taskId']=record['newTaskId'];value.setdefault('timeRangeRevisions',[]).append({'id':rev,'lessonId':lesson['id'],'taskId':record['newTaskId']})
            app.mooc.update(cid,bind)
        except Exception as error:
            record.update(status='FAILED',error=str(error));write_json(history/'revision.json',record);raise
        write_json(history/'revision.json',record);return record

def rollback_time_range_repair(app,cid,owner,rev):
    import fcntl
    app.mooc.course(cid,owner)
    if not re.fullmatch(r'repair_[a-f0-9]{32}',rev):raise RepairValidationError('修订编号无效',['revId'])
    folder=app.mooc.folder(cid)
    with (folder/'time-range-repair.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX);history=folder/'retained-history'/rev
        record=json.loads((history/'revision.json').read_text());before=json.loads((history/'previous-course.json').read_text())
        current=app.mooc.course(cid,owner);lesson_id=record['intent']['lessonId'];lesson=next(x for x in current['lessons'] if x['id']==lesson_id)
        if lesson['taskId']!=record.get('newTaskId'):raise RepairValidationError('仅可回滚当前讲次所引用的修订',['currentRevision'])
        new_task=app.get_task(record['newTaskId'])
        if new_task.get('status') not in {'completed','failed','cancelled'}:app.mutate_task(new_task['id'],lambda row,_:row.update(status='cancelled',cancellationReason='time-range rollback'))
        root=app.pipeline_runner._task_root(record['previousTaskId']);proof=[]
        for item in json.loads((history/'original-files.json').read_text()):
            path=root/item['relative'];stat=path.stat()
            if stat.st_mtime_ns!=item['mtimeNs'] or stat.st_size!=item['bytes']:raise RuntimeError('Original media changed; pointer rollback cannot certify lossless restoration: '+str(path))
            proof.append(item)
        prior=next(x for x in before['lessons'] if x['id']==lesson_id)
        def restore(value):
            target=next(x for x in value['lessons'] if x['id']==lesson_id);target.clear();target.update(copy.deepcopy(prior))
        for name,existed in json.loads((history/'shared-files.json').read_text()).items():
            if existed:shutil.copy2(history/'previous-shared'/name,folder/name)
            else:(folder/name).unlink(missing_ok=True)
        app.mooc.update(cid,restore);record.update(status='ROLLED_BACK',rollbackNs=time.time_ns(),restoredTaskId=prior['taskId'],originalFilesUnmodified=len(proof))
        write_json(history/'revision.json',record);return record
