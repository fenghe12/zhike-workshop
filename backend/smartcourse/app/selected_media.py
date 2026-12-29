"""Explicit selected speech version; no baseline or model substitution."""
from pathlib import Path
import json
import wave
import os


def selected_speech_paths(root,code):
    root=Path(root)
    selection=root/'runtime'/code/'selected-media-version.json'
    if not selection.is_file():raise RuntimeError('缺少显式媒体版本清单，禁止默认使用s3_output旧基线。')
    value=json.loads(selection.read_text())
    production_candidate=value.get('speechSelectionMode')=='explicit-produced-candidate'
    if not production_candidate and value.get('voiceSubcheckAcceptance')!='passed':
        raise RuntimeError('当前所选语音尚未通过真实独立语音检查，且未明确声明实际生产候选模式。')
    if production_candidate:
        authority=Path(value['actualProductionAuthorization'])
        production=Path(value['actualProductionRecord'])
        if not authority.is_file() or not production.is_file():raise RuntimeError('显式生产候选缺少实际授权或真实产物记录。')
        actual_production=json.loads(production.read_text())
        if actual_production.get('unresolved')!=value.get('unresolvedVoiceItems'):
            raise RuntimeError('生产候选未保留原始未解决语音项目。')
        expected_file_roles={'audio':'wav','timeline':'timeline','words':'words','subtitles':'srt'}
    directory=Path(value['selectedS3Directory']).resolve()
    alignment=value['alignment']
    paths={'directory':directory,'audio':Path(value['selectedAudio']['path']).resolve(),
        'timeline':Path(alignment['selectedFinalTimeline']).resolve(),
        'words':Path(alignment['selectedFinalWords']).resolve(),
        'subtitles':Path(alignment['selectedSubtitles']).resolve(),'selection':selection}
    for key in ('audio','timeline','words','subtitles'):
        if not paths[key].is_file():raise RuntimeError('当前明确选择的媒体文件不存在：'+str(paths[key]))
        if paths[key].parent!=directory:raise RuntimeError('当前音频、词时、时间表或字幕不属于同一所选语音目录。')
    checks=value.get('audioIndependentChecks',[])
    if production_candidate:
        for name,role in expected_file_roles.items():
            if Path(actual_production['files'][role]['path']).resolve()!=paths[name]:
                raise RuntimeError('生产候选文件与实际产物记录不同。')
        if value.get('voiceSubcheckAcceptance')=='passed':
            raise RuntimeError('待验生产候选不能同时声明独立语音检查已通过。')
    elif not checks or any(not Path(p).is_file()for p in checks):
        raise RuntimeError('所选语音缺少真实独立检查记录。')
    with wave.open(str(paths['audio']))as audio:
        expected=value['selectedAudio']
        if audio.getnframes()!=expected['frames']or audio.getframerate()!=expected['sampleRate']:
            raise RuntimeError('实际所选音频与独立验收的帧数/采样率不一致，不能继续合成。')
    return paths


def selected_speech_directory(root,code):
    return selected_speech_paths(root,code)['directory']


def reuse_selected_speech(runner,task,root,codes,progress):
    """Reuse explicitly selected real speech while retaining its actual acceptance scope."""
    from .narrated_document import prepare_narrated_document
    from .narration import export_lecture_text
    root=Path(root);outputs={}
    joint=json.loads((root/'s1/mooc/joint-plan.json').read_text())
    expected={p['page_id']:p['script_text'] for p in joint['pages']}
    for code in codes:
        paths=selected_speech_paths(root,code)
        selection_scope=json.loads(paths['selection'].read_text())
        actual_voice_accepted=selection_scope.get('voiceSubcheckAcceptance')=='passed'
        timeline=json.loads(paths['timeline'].read_text())
        if {p['page_id']:p['script_text'] for p in timeline['pages']}!=expected:
            raise RuntimeError('所选实际配音页面/原文与当前joint-plan不一致，禁止复用。')
        source=root/'s2'/code/'translated_structure.json'
        structure=json.loads(source.read_text())
        if {p['page_id']:p['script_text'] for p in structure['pages']}!=expected:
            raise RuntimeError('主线实际课件讲稿与所选配音原文不一致。')
        destination=root/'s3'/code;destination.mkdir(parents=True,exist_ok=True)
        target=destination/'narration_structure.json';target.write_text(json.dumps(structure,ensure_ascii=False,indent=2))
        lecture=export_lecture_text(structure,destination/'lecture.txt')
        document=prepare_narrated_document(source.parent,destination,structure,code,preserve_native_layout=True)
        import wave
        with wave.open(str(paths['audio'])) as audio:seconds=audio.getnframes()/audio.getframerate()
        outputs[code]={'timeline':runner._url(paths['timeline']),'fullAudio':runner._url(paths['audio']),
            'srt':runner._url(paths['subtitles']),'durationSeconds':seconds,'pageCount':len(timeline['pages']),
            'narrationStructure':runner._url(target),'lectureScript':runner._url(lecture),
            'coursePptx':runner._url(document),'source':('explicit_actual_independently_accepted_selected_speech'if actual_voice_accepted else'explicit_actual_produced_candidate_speech'),
            'voiceSubcheckAcceptance':selection_scope.get('voiceSubcheckAcceptance'),'unresolvedVoiceItems':selection_scope.get('unresolvedVoiceItems',{}),
            'selectedMediaManifest':runner._url(paths['selection']),'newTtsModelCalls':0,
            'finalVideoAcceptance':'pending'}
        record={'actualSelectedPaths':{k:str(v)for k,v in paths.items()},'actualOriginalPageTextsMatch':True,
            'actualPcmSeconds':seconds,'newTtsModelCalls':0,'finalCompositionExecuted':False,
            'teacherAcceptance':'pending_user','courseAcceptance':'not_passed'}
        (destination/'actual-selected-speech-reuse.json').write_text(json.dumps(record,ensure_ascii=False,indent=2))
    result={'languageCount':len(outputs),'languages':outputs}
    progress(3,'completed',100,result)
    return result


def revise_selected_speech(runner,task,root,codes,progress):
    """Explicit independent sentence revision; never replace the accepted base selection."""
    import copy
    from .narration import export_lecture_text
    root=Path(root).resolve()
    options=task.get('inputs',{}).get('speechSentenceRevision')
    if not isinstance(options,dict):raise ValueError('缺少明确句级修订配置。')
    if codes!=['zh-CN']:raise ValueError('当前句级修订入口只支持中文单语版本。')
    mode=options.get('revisionMode','sentence_text_only')
    if mode not in {'sentence_text_only','independent_candidate_edit'}:
        raise ValueError('句级修订模式没有明确配置。')
    base_root=Path(options['baseTaskRoot']).resolve()
    if base_root==root:raise ValueError('句级验收必须使用独立任务目录。')
    before=json.loads((base_root/'s1/mooc/joint-plan.json').read_text())
    after=json.loads((root/'s1/mooc/joint-plan.json').read_text())
    scopes=task['inputs'].get('repairScope',[])
    if not scopes or any(s.get('kind')!='script' or not s.get('sentenceEdits') for s in scopes):
        raise ValueError('句级修订必须显式列出讲稿修改及完整句子差异。')
    edits=[e for scope in scopes for e in scope['sentenceEdits']]
    declared={e['id']:e for e in edits}
    expected=copy.deepcopy(before)
    for page in expected['pages']:
        page_edits={sid:e for sid,e in declared.items() if any(s['id']==sid for s in page['sentences'])}
        for sentence in page['sentences']:
            if sentence['id'] in page_edits:
                edit=page_edits[sentence['id']]
                if sentence['text']!=edit['oldText']:raise ValueError('明确原句与原任务不同。')
                sentence['text']=edit['text']
        page['script_text']=''.join(s['text'] for s in page['sentences'])
    expected['contentRevision']=before.get('contentRevision',0)+1
    if mode=='independent_candidate_edit':
        plan_path=Path(options['actualEditPlan']).resolve()
        if not plan_path.is_relative_to(root)or not plan_path.is_file():
            raise ValueError('独立候选修订需要本任务内的实际编辑计划。')
        plan=json.loads(plan_path.read_text())
        if (plan.get('activeLessonIds')!=['L01','L02']or plan.get('baseTaskId')!=base_root.name
                or plan.get('revisionTaskId')!=root.name or plan.get('kind')not in {'script','parameter','definition'}
                or plan.get('allowProducedCandidateEditing')is not True
                or plan.get('baselineFinalAcceptanceTransferred')is not False
                or plan.get('actualAfterJoint')!=after):
            raise ValueError('独立候选编辑计划与实际前后任务、范围或联合稿不同。')
        old_rows=[(s['id'],s['text'])for p in expected['pages']for s in p['sentences']]
        new_rows=[(s['id'],s['text'])for p in after['pages']for s in p['sentences']]
        if old_rows!=new_rows or [p['page_id']for p in expected['pages']]!=[p['page_id']for p in after['pages']]:
            raise ValueError('实际口述、句子顺序或页面范围超出明确句级编辑。')
    elif expected!=after:
        raise ValueError('当前联合计划存在明确句子修改范围以外的变化。')
    code=codes[0];paths=selected_speech_paths(base_root,code)
    base_selection=json.loads(paths['selection'].read_text())
    if base_selection.get('voiceSubcheckAcceptance')!='passed'and mode!='independent_candidate_edit':
        raise ValueError('句级修订验收的基线必须是已真实独立验收的语音，生产候选不能充当已验基线。')
    if Path(options['baseS3Directory']).resolve()!=paths['directory']:
        raise ValueError('明确原始语音目录与父任务实际选用版本不同。')
    structure_path=root/'s2'/code/'translated_structure.json'
    structure=json.loads(structure_path.read_text())
    if {p['page_id']:p['script_text']for p in structure['pages']}!={p['page_id']:p['script_text']for p in after['pages']}:
        raise ValueError('修订后的实际课件讲稿与当前联合计划不同。')
    policy=json.loads(Path(options['fixedAsrPolicy']).read_text())
    domain=json.loads(Path(options['domainAsrSettings']).read_text())
    source_parameters=options.get('actualOriginalAsrParameterSources')
    if source_parameters is not None:
        expected_pages={str(scope['page'])for scope in scopes}
        if not isinstance(source_parameters,list)or len(source_parameters)!=len(scopes)or set(policy['pages'])!=expected_pages:
            raise ValueError('本次实际源识别参数或真实受影响页集合不同。')
        for record in source_parameters:
            for role in['actualRawWordRecord','actualFixedPolicy']:
                value=record[role];actual=Path(value['path'])
                if not actual.is_file()or {'path':str(actual.resolve()),'bytes':actual.stat().st_size,'modifiedNs':actual.stat().st_mtime_ns}!=value:
                    raise ValueError('本次识别原始参数来源版本已经改变。')
        invalid_policy=any(policy['pages'][page]['vad_filter']for page in expected_pages)
    else:
        # Original sentence-revision protocols used their explicit virtual ASR page1.
        invalid_policy=policy['pages']['1']['vad_filter']
    if invalid_policy or policy['conditionOnPreviousText']:
        raise ValueError('本次修改页不符合已固定的实际识别设置。')
    if domain['model']!=os.environ.get('SMARTCOURSE_WHISPER_MODEL_PATH'):
        raise ValueError('识别模型与明确固定配置不同。')
    transcription={'initial_prompt':domain['prompt'],'condition_on_previous_text':False,'vad_filter':False}
    if 'hotwords'in domain:transcription['hotwords']=domain['hotwords']
    TTSAgent,*_=runner._agent_modules()
    reference=(Path(options['referenceAudio']).resolve()if mode=='independent_candidate_edit'
               else root/'references/speaker.wav')
    original_reference=(Path(options['baseReferenceAudio']).resolve()if mode=='independent_candidate_edit'
                        else base_root/'references/speaker.wav')
    if not reference.resolve().is_relative_to(root/'references')or not original_reference.resolve().is_relative_to(base_root/'references'):
        raise ValueError('修订声音参考文件不属于明确的当前任务与原任务。')
    if not reference.is_file():raise ValueError('独立修订缺少原声音参考文件。')
    if reference.read_bytes()!=original_reference.read_bytes():
        raise ValueError('修订参考声音与父任务不同。')
    output_name=options.get('outputName','s3_output-f06-first-sentence')
    if not isinstance(output_name,str)or Path(output_name).name!=output_name or not output_name.startswith('s3_output-'):
        raise ValueError('句级修订输出必须是明确的独立S3目录名。')
    output=root/'runtime'/code/output_name
    agent=TTSAgent(workspace_root=str(root/'runtime'),speaker_prompt=str(reference),tts_speed=1.0,silence_sec=0)
    from s3_tts_agent import FasterWhisperAligner
    agent.aligner=FasterWhisperAligner()
    progress(3,'running',1,{'step':'actual_explicit_sentence_revision','requestedEdits':edits,'courseAcceptance':'pending'})
    retained=options.get('reuseProducedRevision')
    if retained is not None:
        if not isinstance(retained,dict)or not Path(retained['directory']).resolve().is_relative_to(root/'runtime'):
            raise ValueError('明确复用的已生成修订素材必须位于本独立任务的持久化运行目录。')
    from .mooc_incremental_media import normal_revision_plan
    actual_normal_plan=normal_revision_plan(task,root)
    existing_report=output/'sentence-revision-report.json'
    if actual_normal_plan is not None and existing_report.is_file():
        report=json.loads(existing_report.read_text())
        if (report.get('status')!='candidate_ready_for_independent_scope_review'
                or report.get('requestedEdits')!=edits or Path(report['baseDirectory']).resolve()!=paths['directory']
                or float(report['nativeSynthesisSpeed'])!=float(options['nativeSpeed'])):
            raise ValueError('原普通增量声音未完成或输入已改变，保留原件并显式返回。')
    else:
        report=agent.revise_sentences(paths,before,after,edits,output,native_speed=float(options['nativeSpeed']),
                                      transcription_options=transcription,reuse_produced_revision=retained)
    destination=root/'s3'/code;destination.mkdir(parents=True,exist_ok=True)
    target=destination/'narration_structure.json';target.write_text(json.dumps(structure,ensure_ascii=False,indent=2))
    lecture=export_lecture_text(structure,destination/'lecture.txt')
    from .narrated_document import prepare_narrated_document
    document=prepare_narrated_document(structure_path.parent,destination,structure,code,preserve_native_layout=True)
    normal_speech=None
    if actual_normal_plan is not None:
        from .mooc_incremental_media import complete_normal_revision_speech
        normal_speech=complete_normal_revision_speech(runner,task,root,code,report)
    candidate={'voiceSubcheckAcceptance':'pending_independent_scope_review','directory':str(output),
        'audio':str(output/'full_audio.wav'),'timeline':str(output/'timeline.json'),
        'words':str(output/'words.json'),'subtitles':str(output/'subtitles.srt'),
        'baseSelection':str(paths['selection']),'revisionReport':str(output/'sentence-revision-report.json'),
        'baseAcceptanceNotTransferred':True,'baselineVoiceSubcheckAcceptance':base_selection.get('voiceSubcheckAcceptance'),
        'baselineUnresolvedVoiceItems':base_selection.get('unresolvedVoiceItems',[]),
        'revisionMode':mode,'courseAcceptance':'pending','avatarReuseAcceptance':'pending'}
    candidate.update(actionAlignmentPending=report['actionAlignmentPending'],
        deferredOriginalActionIds=report['deferredOriginalActionIds'])
    (destination/'sentence-revision-candidate.json').write_text(json.dumps(candidate,ensure_ascii=False,indent=2))
    outputs={code:{'timeline':runner._url(output/'timeline.json'),'fullAudio':runner._url(output/'full_audio.wav'),
        'srt':runner._url(output/'subtitles.srt'),'durationSeconds':report['actualSeconds'],'pageCount':len(after['pages']),
        'narrationStructure':runner._url(target),'lectureScript':runner._url(lecture),
        'source':'explicit_actual_sentence_revision_pending_independent_review',
        'newTtsModelCalls':report['newTtsSentenceCalls'],'reusedSentenceCount':report['reusedSentenceCount'],
        'newActualPageAsrCalls':report['newPageAsrCalls'],'voiceSubcheckAcceptance':'pending',
        'coursePptx':runner._url(document),'actualNormalSpeechScope':normal_speech,
        'finalVideoAcceptance':'pending'}}
    result={'languageCount':1,'languages':outputs,'candidate':candidate}
    progress(3,'completed',100,result)
    return result
