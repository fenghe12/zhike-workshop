"""Real single-sentence preview and immutable audio revisions."""
import base64,copy,json,os,re,shutil,subprocess,time,uuid
from pathlib import Path
from .pronunciation_lexicon import PronunciationValidationError,compile_utterance_tracks,read_lexicon,validate_lexicon
from .pronunciation_audio import read_pcm,write_pcm,locate_sentences,prepare_replacement,retime_subtitles,subtitle_body,shift_anchors


def native_speech(text,language,lexicon,context,reference,directory):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=False)
    request={'reference':str(reference),'utterances':[{'id':context.get('sentenceId','preview'),'text':text,
        'language':language,'lexicon':lexicon,'context':context,'output':str(directory/'speech.wav')}]}
    (directory/'request.json').write_text(json.dumps(request,ensure_ascii=False,indent=2))
    result=directory/'result.json';started=time.monotonic()
    with (directory/'worker.log').open('w') as log:
        subprocess.run([os.environ['SMARTCOURSE_PRONUNCIATION_PYTHON'],'-B','-m','app.pronunciation_worker',
            '--request',str(directory/'request.json'),'--result',str(result)],env=dict(os.environ),check=True,stdout=log,stderr=subprocess.STDOUT)
    row=json.loads(result.read_text())['records'][0];row['elapsedSeconds']=time.monotonic()-started
    return row


def recognize_processed_audio(audio,text,language,lexicon,context,directory):
    request={'mode':'asr_only','reference':None,'utterances':[{'id':context['sentenceId'],'text':text,
        'language':language,'lexicon':lexicon,'context':context,'output':str(audio)}]}
    path=Path(directory)/'processed-asr-request.json';result=Path(directory)/'processed-asr-result.json'
    path.write_text(json.dumps(request,ensure_ascii=False,indent=2))
    with (Path(directory)/'processed-asr.log').open('w') as log:
        subprocess.run([os.environ['SMARTCOURSE_PRONUNCIATION_PYTHON'],'-B','-m','app.pronunciation_worker',
            '--request',str(path),'--result',str(result)],check=True,env=dict(os.environ),stdout=log,stderr=subprocess.STDOUT)
    value=json.loads(result.read_text())['records'][0]
    if not value['verification']['passed']:raise PronunciationValidationError('处理后的单句 ASR 校验未通过：'+value['asrText'])
    return value


def resolve_pronunciation_lesson(app,course_id,owner,payload,require_audio=True):
    course=app.mooc.course(course_id,owner)
    lesson=next((row for row in course['lessons'] if row['id']==payload.get('lessonId')),None)
    if lesson is None:raise PronunciationValidationError('请选择课程中的讲次')
    task=app.get_task(lesson['taskId']);root=app.pipeline_runner._task_root(task['id'])
    language=payload.get('language','zh-CN')
    speech=task.get('outputs',{}).get('s3',{}).get('languages',{}).get(language)
    if speech is None and require_audio:raise PronunciationValidationError('所选讲次没有该语种的真实音轨')
    def artifact(value):
        if not isinstance(value,str) or not value.startswith('/artifacts/'):raise PronunciationValidationError('课程音轨地址无效')
        path=(app.settings.artifact_root/value.removeprefix('/artifacts/')).resolve()
        if not path.is_relative_to(app.settings.artifact_root.resolve()):raise PronunciationValidationError('课程音轨超出已授权目录')
        return path
    audio=artifact(speech['fullAudio']) if speech and speech.get('fullAudio') else None
    ref_entry=(task.get('assets') or {}).get('referenceAudio')
    if isinstance(ref_entry,dict) and ref_entry.get('path'):reference=artifact(ref_entry['path'])
    elif isinstance(ref_entry,str) and ref_entry:reference=artifact(ref_entry)
    elif require_audio:raise PronunciationValidationError('当前讲次缺少讲者参考声音')
    else:reference=None
    narrative_path=root/'s1/mooc/narrative.json'
    narrative=json.loads(narrative_path.read_text()) if narrative_path.is_file() else (lesson.get('narrative') or {'pages':[]})
    sentence=None;page=None
    joint_path=root/'s1/mooc/joint-plan.json'
    sentence_pages=json.loads(joint_path.read_text())['pages'] if joint_path.is_file() else narrative['pages']
    for item in sentence_pages:
        for row in item.get('sentences',[]):
            if row['id']==payload.get('sentenceId'):sentence=row;page=item
    lexicon=validate_lexicon(payload['lexicon']) if 'lexicon' in payload else read_lexicon(app.mooc.folder(course_id))
    context={'courseId':course_id,'lessonId':lesson['id'],'sentenceId':payload.get('sentenceId')}
    return {'course':course,'lesson':lesson,'task':task,'root':root,'language':language,'audio':audio,
            'reference':reference,'narrative':narrative,'sentence':sentence,'page':page,'lexicon':lexicon,'context':context}


def _preview_context(info,owner,text):
    return dict(owner=owner,taskId=info['task']['id'],context=info['context'],language=info['language'],
                text=text,lexicon=info['lexicon'])


def _retain_preview(info,owner,text,directory,result):
    # Keep the original preview independent of revision directories and task URLs.
    shutil.copyfile(info['reference'],directory/'voice-reference.wav')
    (directory/'binding.json').write_text(json.dumps(_preview_context(info,owner,text),ensure_ascii=False))
    (directory/'preview-record.json').write_text(json.dumps(result,ensure_ascii=False))


def _application_speech(info,owner,text,directory,preview_id):
    if preview_id is None:
        return native_speech(text,info['language'],info['lexicon'],info['context'],info['reference'],directory)
    if not isinstance(preview_id,str) or not re.fullmatch('[a-f0-9]{32}',preview_id):
        raise PronunciationValidationError('试听编号无效')
    root=Path(os.environ['SMARTCOURSE_M1_RUNTIME'])/'artifacts/previews'
    source=root/preview_id
    if source.is_symlink() or not (source/'binding.json').is_file():
        raise PronunciationValidationError('找不到当前试听记录，请重新试听')
    if (json.loads((source/'binding.json').read_text())!=_preview_context(info,owner,text)
            or (source/'voice-reference.wav').read_bytes()!=Path(info['reference']).read_bytes()):
        raise PronunciationValidationError('讲次、句子、词典或参考声音已变化，请重新试听')
    row=json.loads((source/'preview-record.json').read_text())
    if row['verification']['passed'] is not True or row['verification']['forbiddenHitCount']:
        raise PronunciationValidationError('试听未通过发音校验')
    directory.mkdir(parents=True,exist_ok=False)
    for name in ('speech.wav','speech.timing.json','speech.utterance-tracks.json','speech.asr.json'):
        shutil.copyfile(source/name,directory/name)
    row.update(audio=str(directory/'speech.wav'),previewId=preview_id,reusedPreview=True)
    return row


def pronunciation_preview(app,course_id,owner,payload):
    info=resolve_pronunciation_lesson(app,course_id,owner,payload,require_audio=False)
    text=info['sentence']['text'] if info['sentence'] else payload.get('text')
    if not isinstance(text,str) or not text.strip():raise PronunciationValidationError('请选择单句或提供单句试听文本')
    compile_utterance_tracks(text,info['language'],info['lexicon'],info['context'])
    directory=Path(os.environ['SMARTCOURSE_M1_RUNTIME'])/'artifacts/previews'/uuid.uuid4().hex
    result=native_speech(text,info['language'],info['lexicon'],info['context'],info['reference'],directory)
    _retain_preview(info,owner,text,directory,result)
    result.update(previewId=directory.name,displayText=text,formalTaskModified=False,
                  audioUrl='data:audio/wav;base64,'+base64.b64encode(Path(result['audio']).read_bytes()).decode())
    return result


def pronunciation_apply(app,course_id,owner,payload,*,compose_video=True):
    from .course_revisions import create_pronunciation_revision
    info=resolve_pronunciation_lesson(app,course_id,owner,payload)
    from .lesson_manifest import FILE,load
    if compose_video and (payload.get('videoMode') in ('retime_recorded_avatar','avatar_inpaint') or
                          ((info['root']/FILE).exists() and load(info['root']).get('layout')=='stage_split')):
        from .avatar_local_inpaint import require_engine
        try:require_engine()
        except RuntimeError as error:raise PronunciationValidationError(str(error)) from error
    sentence=info['sentence']
    if sentence is None:raise PronunciationValidationError('局部应用必须指定已存在的单句')
    tracks=compile_utterance_tracks(sentence['text'],info['language'],info['lexicon'],info['context'])
    if not tracks['asrVerificationSpec']['terms']:raise PronunciationValidationError('词典未命中所选单句')
    directory=Path(os.environ['SMARTCOURSE_M1_RUNTIME'])/'artifacts/applications'/uuid.uuid4().hex
    generated=_application_speech(info,owner,sentence['text'],directory,payload.get('previewId'))
    if not generated['verification']['passed']:
        raise PronunciationValidationError('新单句 ASR 校验未通过：'+json.dumps(generated['verification'],ensure_ascii=False))
    rows,old,rate=locate_sentences(info['audio'],info['audio'].parent/'sentence-audio')
    target=next(row for row in rows if row['id']==sentence['id'])
    index=rows.index(target)
    if index==0 or index==len(rows)-1:raise PronunciationValidationError('请选择有前后相邻句的局部位置')
    replacement,measurement=prepare_replacement(generated['audio'],directory/'replacement.wav',old,target['startSample'],target['endSample'],rate,sentence_paths=[r['path'] for r in rows[index-1:index+2]])
    for edge in measurement['boundaries']:
        if (edge['loudnessDifferenceLufs'] is None or edge['loudnessDifferenceLufs']>1 or
            edge['shortTimeEnergyJumpDb'] is None or edge['shortTimeEnergyJumpDb']>=4 or edge['amplitudeStep']>=.02):
            raise PronunciationValidationError('拼接处实测未通过：'+json.dumps(edge))
    processed_asr=recognize_processed_audio(directory/'replacement.wav',sentence['text'],info['language'],info['lexicon'],info['context'],directory)
    revision=create_pronunciation_revision(app,info,owner)
    new_root=revision['root'];new_audio=new_root/info['audio'].relative_to(info['root'])
    a,b=target['startSample'],target['endSample'];delta_samples=len(replacement)-(b-a);delta=delta_samples/rate
    import numpy as np
    full=np.concatenate([old[:a],replacement,old[b:]])
    write_pcm(new_audio,full,rate)
    new_sentence=new_audio.parent/'sentence-audio'/Path(target['path']).name
    shutil.copy2(directory/'replacement.wav',new_sentence)
    sentence_timing=json.loads(Path(generated['audio']).with_suffix('.timing.json').read_text())
    sentence_timing.update(totalSamples=len(replacement),sampleRate=rate,source='cosyvoice3_generated_pcm_with_measured_loudness_and_edge_crossfade',
        sourceRawAudio=generated['audio'],postprocessing=measurement,
        sentences=[{'id':sentence['id'],'text':sentence['text'],'startSample':0,'endSample':len(replacement),'start':0,'end':len(replacement)/rate}])
    new_sentence.with_suffix('.timing.json').write_text(json.dumps(sentence_timing,ensure_ascii=False,indent=2))
    new_sentence.with_suffix('.utterance-tracks.json').write_text(json.dumps(generated['tracks'],ensure_ascii=False,indent=2))
    new_sentence.with_suffix('.asr.json').write_text(json.dumps({**processed_asr,'identicalPcmCopy':str(new_sentence)},ensure_ascii=False,indent=2))
    new_sentence.with_suffix('.words.json').write_text(json.dumps({'method':'faster_whisper_actual_word_timestamps',
        'audio':str(new_sentence),'identicalSourceAudio':str(directory/'replacement.wav'),'sourceAsrRecord':str(Path(directory/'replacement.wav').with_suffix('.asr.json')),
        'audioVersion':{'bytes':new_sentence.stat().st_size,'modifiedNs':new_sentence.stat().st_mtime_ns},
        'words':processed_asr['asrWords'],'language':processed_asr['language'],'languageProbability':processed_asr['languageProbability'],
        'languageMode':processed_asr['languageMode'],'asrVerificationSpec':tracks['asrVerificationSpec']},ensure_ascii=False,indent=2))
    timeline_path=new_audio.parent/'timeline.json';timeline=json.loads(timeline_path.read_text())
    page_id=info['page']['page_id'];page=next(p for p in timeline['pages'] if p['page_id']==page_id)
    old_page_start=float(page['start_time']);old_page_end=float(page['end_time'])
    page_first=round(old_page_start*rate);page_last=round(old_page_end*rate)
    relative_a=a-page_first;relative_b=b-page_first
    page_file=new_root/Path(page['wav_path']).relative_to(info['root'])
    write_pcm(page_file,full[page_first:page_last+delta_samples],rate)
    timeline=shift_anchors(timeline,b/rate,delta,rate)
    changed=next(p for p in timeline['pages'] if p['page_id']==page_id);changed['duration']+=delta
    for item in timeline['pages']:
        item['wav_path']=str(new_root/Path(item['wav_path']).relative_to(info['root']))
        if item.get('words_path'):item['words_path']=str(new_root/Path(item['words_path']).relative_to(info['root']))
    if 'total_duration' in timeline:timeline['total_duration']=len(full)/rate
    timeline_path.write_text(json.dumps(timeline,ensure_ascii=False,indent=2))
    srt=new_audio.parent/'subtitles.srt';before_srt=(info['audio'].parent/'subtitles.srt').read_bytes().decode('utf-8')
    replacement_interval=(a/rate+processed_asr['asrWords'][0]['start'],a/rate+processed_asr['asrWords'][-1]['end'])
    after_srt=retime_subtitles(before_srt,a/rate,b/rate,delta,canonical_sentence=sentence['text'],replacement_interval=replacement_interval)
    if subtitle_body(before_srt)!=subtitle_body(after_srt):raise RuntimeError('Canonical subtitle text changed')
    srt.write_bytes(after_srt.encode('utf-8'))
    subtitle_rows=[row for row in timeline.get('subtitles',[]) if row.get('id')==sentence['id']]
    if len(subtitle_rows)!=1:raise RuntimeError('Selected sentence must identify one timeline subtitle row')
    source_indices=subtitle_rows[0]['actualWordIndices']
    subtitle_rows[0].update(start=replacement_interval[0],end=replacement_interval[1],
        actualAsrPath=str(new_sentence.with_suffix('.words.json')),actualWordIndices=list(range(len(processed_asr['asrWords']))),
        actualAsrOffsetSeconds=a/rate)
    timeline_path.write_text(json.dumps(timeline,ensure_ascii=False,indent=2))
    shifted_files=[]
    for filename in ['words.json','anchors.json']:
        path=new_audio.parent/filename
        if path.is_file():
            path.write_text(json.dumps(shift_anchors(json.loads(path.read_text()),b/rate,delta,rate),ensure_ascii=False,indent=2));shifted_files.append(str(path))
    timing=page_file.with_suffix('.timing.json')
    if timing.exists():
        content=shift_anchors(json.loads(timing.read_text()),relative_b/rate,delta,rate)
        for item in content.get('sentences',[]):
            if item.get('id')==sentence['id']:item['endSample']=item['startSample']+len(replacement);item['end']=item['endSample']/rate
        content['totalSamples']=page_last-page_first+delta_samples;timing.write_text(json.dumps(content,ensure_ascii=False,indent=2))
    # New page ASR policy records are separate from canonical lesson text.
    page_file.with_suffix('.utterance-tracks.json').write_text(json.dumps({'displayText':info['page']['script_text'],
        'ttsInputText':None,'asrVerificationSpec':tracks['asrVerificationSpec'],'changedSentence':sentence['id']},ensure_ascii=False,indent=2))
    from .pronunciation_projection import write_sentence_projection
    write_sentence_projection(info['root']/Path(page['wav_path']).relative_to(info['root']),page_file,
                              relative_a,relative_b,directory/'replacement.wav',processed_asr,rate,sentence['text'],source_indices)
    proof=[]
    for row in rows:
        if row['id']==sentence['id']:continue
        old_pcm,sr=read_pcm(row['path']);new_sentence=new_audio.parent/'sentence-audio'/Path(row['path']).name
        copied,new_rate=read_pcm(new_sentence)
        offset=row['startSample']+(delta_samples if row['startSample']>=b else 0)
        equal=old_pcm.tobytes()==copied.tobytes()==full[offset:offset+len(old_pcm)].tobytes()
        proof.append({'sentenceId':row['id'],'pcmSamples':len(old_pcm),'pcmBytes':old_pcm.nbytes,'byteIdentical':equal,
                      'originalStartSample':row['startSample'],'revisedStartSample':offset,'audioFileBytesIdentical':Path(row['path']).read_bytes()==new_sentence.read_bytes()})
    if not all(row['byteIdentical'] and row['audioFileBytesIdentical'] for row in proof):raise RuntimeError('Unchanged sentence PCM was modified')
    protected=['s1/mooc/narrative.json']
    protected+=[str(p.relative_to(info['root'])) for p in info['root'].rglob('*.pptx')]
    preserved={name:(info['root']/name).read_bytes()==(new_root/name).read_bytes() for name in protected}
    if not all(preserved.values()):raise RuntimeError('Canonical narrative or slide canvas changed')
    from .pronunciation_lexicon import write_lexicon
    write_lexicon(app.mooc.folder(course_id),info['lexicon']);write_lexicon(new_root,info['lexicon'])
    result={'revisionTaskId':revision['task']['id'],'changedSentenceId':sentence['id'],'changedPage':page_id,
        'displayText':sentence['text'],'newSentenceAudio':str(directory/'replacement.wav'),'fullAudio':str(new_audio),
        'subtitles':str(srt),'originalSubtitles':str(info['audio'].parent/'subtitles.srt'),
        'deltaSamples':delta_samples,'deltaSeconds':delta,'sampleRate':rate,'oldStartSample':a,'oldEndSample':b,
        'oldSentenceSamples':b-a,'newSentenceSamples':len(replacement),'reusedSentenceCount':len(proof),
        'reuseRate':sum(row['byteIdentical'] for row in proof)/len(proof),'reuseProof':proof,
        'canonicalFilesPreserved':preserved,'subtitleTextUnchanged':True,'loudnessAndSplice':measurement,
        'realSynthesis':generated,'processedAudioAsr':processed_asr,'retimedFiles':shifted_files,'ttsRegeneratedSentenceCount':0 if generated.get('reusedPreview') else 1,'previewId':generated.get('previewId')}
    from .lesson_manifest import build,commit,load,retime,FILE
    if (info['root']/FILE).is_file():
        previous=load(info['root'])
    else:
        previous=build(json.loads((info['audio'].parent/'timeline.json').read_text()),info['lesson']['id'],info['task']['id'],lexicon=info['lexicon'])
        commit(new_root,previous)
    clock=retime(previous,sentence['id'],a/rate,b/rate,len(replacement)/rate,processed_asr['asrWords'],task_id=revision['task']['id'])
    clock['lexicon']=info['lexicon']
    commit(new_root,clock)
    result['manifestRevision']=clock['revision']
    from .course_revisions import enqueue_pronunciation_video
    status='audio_verified_only'
    v3_layouts=('whiteboard_fusion','stage_screen_embedded','dual_stream')
    if compose_video and (clock.get('layout') in ('stage_split',*v3_layouts) or payload.get('videoMode') in ('retime_recorded_avatar','avatar_inpaint')):
        language=info['language']
        original=info['task']['outputs']['s5']['languages'][language]['video']
        video=(app.settings.artifact_root/original.removeprefix('/artifacts/')).resolve()
        if not video.is_relative_to(info['root'].resolve()):
            raise PronunciationValidationError('需要当前任务的原始成片')
        destination=new_root/'runtime'/language/'inpaint-video'/directory.name
        destination.mkdir(parents=True,exist_ok=False)
        shutil.copy2(new_audio,destination/'lecture.wav')
        if clock.get('layout') in v3_layouts:
            from .v3_local_repairs_and_swap import execute_pronunciation_mouth_patch
            m4_root=Path(os.environ.get('SMARTCOURSE_M4_RUNTIME','/root/fh2/smartcourse/v2-runtime/m4-avatar')).resolve()
            eff_mode='stage_screen_embedded' if clock.get('layout')=='stage_screen_embedded' else 'whiteboard_fusion'
            alignment=execute_pronunciation_mouth_patch(
                runtime_root=m4_root,
                base_composite_mp4=video,
                base_avatar_16x9_mp4=Path(clock.get('avatar16x9Video') or (m4_root/'studio_v3/videos/lecturer_a_60s_16x9.mp4')),
                whiteboard_mp4=Path(clock.get('whiteboardVideo') or (m4_root/'studio_v3/courseware/whiteboard_courseware_1080p.mp4')),
                repaired_audio_wav=new_audio,
                subtitles_srt=srt,
                start_sec=a/rate,
                end_sec=b/rate,
                out_avatar_16x9_mp4=destination/'avatar_16x9.mp4',
                out_composite_mp4=destination/'course.mp4',
                speaker_id=clock.get('speakerId','teacher_a'),
                mode=eff_mode,
            )
        else:
            from .avatar_local_inpaint import repair_video
            box=[1304,48,584,984] if clock.get('layout')=='stage_split' else payload.get('avatarBox')
            if not isinstance(box,list) or len(box)!=4 or not all(type(v) is int for v in box):
                raise PronunciationValidationError('需要原片讲师区域的四个整数坐标')
            action=dict(operation='pronunciation_patch',startSec=a/rate,endSec=b/rate,
                        instruction='Keep the original head pose and expression. Articulate the supplied narration clearly.')
            alignment=repair_video(video,destination/'course.mp4',action,box,audio=new_audio,delta=delta)
        if (destination/'lecture.wav').read_bytes()!=new_audio.read_bytes():
            raise RuntimeError('Rendered audio and revision do not match')
        url='/artifacts/'+str((destination/'course.mp4').relative_to(app.settings.artifact_root))
        from .lesson_risk_review import review_repair
        scan=review_repair(new_root,language,revision['task']['id'],destination/'course.mp4','pronunciation_patch')
        status='reviewed' if scan else 'rendered_pending_review'
        result['videoCompositionJob']={'state':status,'video':url,'alignment':alignment}
        def publish_video(row,_):
            row['outputs']['s5']={'languages':{language:{'video':url,'riskReviewStatus':scan['status'] if scan else 'pending'}}}
            row.update(status='generated_pending_review',currentStage=5)
        app.mutate_task(revision['task']['id'],publish_video)
    elif compose_video:
        result['videoCompositionJob']=enqueue_pronunciation_video(app,revision['task']['id'],new_root,page_id,info['language'])
        status='audio_verified_video_queued' 
    (directory/'application-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    (new_root/'pronunciation-revision.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    app.mooc.update(course_id,lambda row:row.setdefault('pronunciationRevisions',[]).append({
        'beforeTaskId':info['task']['id'],'afterTaskId':revision['task']['id'],'lessonId':info['lesson']['id'],
        'sentenceId':sentence['id'],'page':page_id,'deltaSeconds':delta,'status':status}))
    return result
