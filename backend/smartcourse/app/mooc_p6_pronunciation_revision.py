"""Same-task P6S03 pronunciation material; old source reviews remain immutable."""
from pathlib import Path
import copy
import json
import math
import os
import subprocess
import wave

SID='L01-P06-S03'
VERSION='p6-pronunciation-v2'


def read(path):return json.loads(Path(path).read_text())


def stamp(path):
    path=Path(path).resolve();s=path.stat()
    return {'path':str(path),'bytes':s.st_size,'modifiedNs':s.st_mtime_ns}


def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if read(path)!=value:raise ValueError('Retain the existing pronunciation record with different inputs: '+str(path))
    else:path.write_text(json.dumps(value,ensure_ascii=False,indent=2))


def versions(mapping):
    for path,version in mapping.items():
        if stamp(path)!=version:raise ValueError('An actual pronunciation dependency changed: '+path)


def pcm(path):
    with wave.open(str(path))as f:
        if(f.getnchannels(),f.getsampwidth(),f.getframerate())!=(1,2,24000):raise ValueError('Expected actual 24kHz mono PCM16.')
        return f.readframes(f.getnframes())


def enabled(task):return task.get('inputs',{}).get('actualP6PronunciationRequest')is not None


def location(root):return Path(root)/'pronunciation-versions'/VERSION


def stage_path(root,plan,relative):
    """Only new S3/S4/S5 records get a new location; original159/163 stay put."""
    relative=Path(relative)
    if plan.get('actualDerivedPronunciationVersion')is None:return Path(root)/relative
    if plan['actualDerivedPronunciationVersion']!=VERSION:raise ValueError('Unknown explicit pronunciation version.')
    if relative.parts[0]=='s1':return Path(root)/relative
    if relative.parts[0]not in {'s3','s4','s5'}:raise ValueError('Unknown explicit pronunciation stage path.')
    return location(root)/relative


def _review(runner,root,phase,target,file_versions):
    from .agent_request import checked_json
    from .authoring_gateway import independent_review_route,independent_response_identity,_verified_review_source
    versions(file_versions);folder=location(root)/'reviews'/phase
    schema={'type':'object','additionalProperties':False,'required':['actualTarget','actualReviewedFileVersions',
        'actualSourceScopeApproved','issues','uncertainties','actualQ10FinalOrQ21Granted'],
        'properties':{'actualTarget':{'type':'object'},'actualReviewedFileVersions':{'type':'object'},
        'actualSourceScopeApproved':{'type':'boolean'},'issues':{'type':'array'},'uncertainties':{'type':'array'},
        'actualQ10FinalOrQ21Granted':{'const':False}}}
    def validate(answer):
        if(answer.get('actualTarget')!=target or answer.get('actualReviewedFileVersions')!=file_versions or
           answer.get('actualQ10FinalOrQ21Granted')is not False):raise ValueError('The real pronunciation source review has another target or version.')
        if answer.get('actualSourceScopeApproved')is not True or answer.get('issues')!=[]or answer.get('uncertainties')!=[]:
            raise ValueError('The real pronunciation source review has unresolved findings.')
        return answer
    gateway=runner.mooc_gateway();independent_review_route(gateway)
    prompt=('ACTUAL_SINGLE_P6_PRONUNCIATION_SOURCE_REVIEW_V1\n'
        'Read the actual source files, raw recognitions, literal measures, explicit new notation policy and exact PCM relations. '
        'Only explicit positive 带帽号的y or y hat may represent ŷ; do not map prediction phrases or homophones. '
        'Old P4 and all other old ASR cohorts retain original normalization. Canonical text and original159/163 stay unchanged. '
        'candidate phase: verify the actual new complete P6S03 submission and recognition under unchanged numeric/symbol/rate thresholds. '
        'page-source phase: verify only S03 PCM changed among eleven P6 clips, real page ASR and scoped word mapping; '
        'authorize the exact existing Cairo source/new timing and one whole-page original Lite invocation as production inputs. '
        'The future render/avatar outputs have not been observed and cannot be approved as produced. '
        'P5 must receive no new model call. This is source approval only, not Q10/final/lip or user acceptance.\n'
        +json.dumps({'actualTarget':target,'actualReviewedFileVersions':file_versions},ensure_ascii=False))
    answer=checked_json(gateway,prompt,validate,folder,response_schema=schema,max_output_tokens=262144)
    identity=independent_response_identity(gateway,folder,require_root=True)
    verified=_verified_review_source(identity['route'],identity,require_root=True)
    versions(file_versions)
    return {'actualTarget':target,'actualReviewedFileVersions':file_versions,'actualIdentity':identity,
        'actualVerifiedIdentity':verified,'actualAnswer':answer}


def request_path(task,root):
    path=Path(task['inputs']['actualP6PronunciationRequest']).resolve()
    if path!=location(root)/'request.json':raise ValueError('The pronunciation request is not the exact current-task owned input.')
    return path


def _base_request(task,root,base):
    path=request_path(task,root);request=read(path)
    if(request['protocol']!='actual-P6S03-explicit-pronunciation-request-v1'or request['actualTaskId']!=task['id']or
       request['actualOperationId']!=base['actualOperationId']or request['actualSentenceId']!=SID or
       request['actualOriginalPlanVersion']!=stamp(Path(root)/'s1/mooc/qualified-component-revision/actual-revision-plan.json')):
        raise ValueError('The explicit pronunciation request differs from the same task/operation/original159 plan.')
    versions(request['actualSourceFileVersions'])
    candidate_path=Path(request['actualCandidateMeasurement']);candidate=read(candidate_path)
    call=read(candidate['actualInputRecord'])
    required=[candidate_path,Path(candidate['actualInputRecord']),*[Path(candidate[k]['path'])for k in['actualWave','actualTiming','actualRawRecord']]]
    for p in required:
        if request['actualSourceFileVersions'].get(str(p.resolve()))!=stamp(p):raise ValueError('A real candidate source is absent from the request.')
    if(call['actualTaskId']!=task['id']or call['actualOperationId']!=base['actualOperationId']or call['actualSentenceId']!=SID or
       call['actualPronunciationPolicyVersion']!='ascii_math_identifier_spacing_and_explicit_y_hat_name_v2'or
       call['actualMathematicalNotationNormalizationPolicy']!='explicit_y_hat_name_v2'or
       candidate['actualMechanicalChecks']!={k:True for k in['coverageAtLeast095','precisionAtLeast095','exactNumericOrder',
        'exactSymbolOrder','actualNotationNameRecognized','normalSpeechRate','actualChineseDetected']}):
        raise ValueError('The actual new candidate does not meet the explicit source policy and unchanged criteria.')
    for key in ['actualWave','actualTiming','actualRawRecord']:
        if stamp(candidate[key]['path'])!=candidate[key]:raise ValueError('The completed candidate changed.')
    prior=request['actualPriorUnchangedP6SentenceMeasurement']
    for value in prior.values():
        if request['actualSourceFileVersions'].get(value['path'])!=value or stamp(value['path'])!=value:
            raise ValueError('An earlier actual P6 symbol measurement is absent or changed.')
    prior_call=read(prior['callInput']['path']);prior_raw=read(prior['raw']['path'])
    if(prior_call['actualTaskId']!=task['id']or prior_call['actualOperationId']!=base['actualOperationId']or
       prior_call['actualIndependentCompleteSentenceAsrCalls']!=1 or prior_call['actualTtsCalls']!=0 or
       Path(prior_raw['audio']).resolve()!=Path(prior['wave']['path']).resolve()or
       pcm(prior['wave']['path'])!=pcm(prior_call['actualOriginalSourceWave']['path'])):
        raise ValueError('The retained original-symbol measurement has another real input or call scope.')
    versions(call['actualSourceFileVersions'])
    if any(request['actualSourceFileVersions'].get(p)!=v for p,v in call['actualSourceFileVersions'].items()):
        raise ValueError('The actual candidate call dependencies are incomplete.')
    return request,candidate,call


def prepare(runner,task,root,code):
    """S3 preflight: consume the existing single new WAV; call page ASR once."""
    if not enabled(task):return None
    from .mooc_qualified_revision_assets import qualified_component_revision_plan,_actual_component_speech_paths,_copy
    from .mooc_alignment import measured_word_alignment
    from .mooc_spoken import canonical_spoken
    root=Path(root).resolve();base=qualified_component_revision_plan(runner,task,root,include_pronunciation=False)
    if code!='zh-CN'or base['language']!=code:raise ValueError('This explicit P6 pronunciation is Chinese only.')
    request,candidate,call=_base_request(task,root,base);folder=location(root);receipt=folder/'actual-approved-derived-source.json'
    if receipt.exists():return approved_plan(runner,task,root,base)
    target={'phase':'candidate','actualTaskId':task['id'],'actualOperationId':base['actualOperationId'],
        'actualCandidateMeasurement':stamp(request['actualCandidateMeasurement'])}
    source_versions={**request['actualSourceFileVersions'],str(request_path(task,root)):stamp(request_path(task,root))}
    candidate_review=_review(runner,root,'candidate',target,source_versions)
    item=next(x for x in base['pages']if x['page']==6);page=item['actualCurrentJointPage']
    if next(s['text']for s in page['sentences']if s['id']==SID)!=candidate['actualCanonicalText']:
        raise ValueError('The candidate changes the canonical sentence.')
    original=_actual_component_speech_paths(runner,task,root,item,code)
    output=root/'runtime'/code/('s3_output-'+VERSION);output.mkdir(parents=True,exist_ok=True)
    for key in ['TMPDIR','TMP','TEMP','XDG_CACHE_HOME']:
        value=output/('cache'if key=='XDG_CACHE_HOME'else'tmp');value.mkdir(exist_ok=True);os.environ[key]=str(value)
    sentences=output/'sentence-audio';segments=output/'segments';sentences.mkdir(exist_ok=True);segments.mkdir(exist_ok=True)
    input_file=output/'actual-page-call-input.json';save(input_file,{'actualRequest':stamp(request_path(task,root)),
        'actualCandidate':stamp(request['actualCandidateMeasurement']),'actualOriginalPage':stamp(item['actualSourceWave']),
        'actualCandidateReview':candidate_review,'actualPageAsrOptions':call['actualTranscriptionOptions']})
    parts=[];timings=[];cursor=0;copies=[]
    for sentence in page['sentences']:
        sid=sentence['id'];source=Path(candidate['actualWave']['path'])if sid==SID else original['directory']/'sentence-audio'/(sid+'.wav')
        dest=sentences/(sid+'.wav');copies.extend([_copy(source,dest),_copy(source.with_suffix('.timing.json'),dest.with_suffix('.timing.json'))])
        data=pcm(dest);n=len(data)//2;parts.append(data);timings.append({'id':sid,'text':sentence['text'],
            'spokenText':read(dest.with_suffix('.timing.json'))['inputText'],'startSample':cursor,'endSample':cursor+n,
            'start':cursor/24000,'end':(cursor+n)/24000});cursor+=n
    page_wave=segments/'page_006.wav';data=b''.join(parts)
    if page_wave.exists():
        if pcm(page_wave)!=data:raise ValueError('The existing new P6 PCM differs; retain the attempt.')
    else:
        with wave.open(str(page_wave),'wb')as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(24000);f.writeframes(data)
    page_timing=page_wave.with_suffix('.timing.json');save(page_timing,{'source':'actual_single_pronunciation_name_revision',
        'inputText':page['script_text'],'sampleRate':24000,'totalSamples':cursor,'sentences':timings})
    raw_path=page_wave.with_suffix('.words.json');count_file=output/'actual-page-ASR-call-count.json'
    if not raw_path.exists():
        if count_file.exists():raise ValueError('A prior page ASR call has no completed raw record; do not repeat it implicitly.')
        if os.environ['SMARTCOURSE_WHISPER_DEVICE']!='cpu'or os.environ.get('CUDA_VISIBLE_DEVICES')!='':
            raise ValueError('The actual original CPU ASR environment is not active.')
        if any(os.environ[key]!=call[field]for key,field in [('SMARTCOURSE_WHISPER_MODEL_PATH','actualAsrModel'),
            ('SMARTCOURSE_WHISPER_DEVICE','actualAsrDevice'),('SMARTCOURSE_WHISPER_COMPUTE_TYPE','actualAsrComputeType')]):
            raise ValueError('The actual page ASR model/device/precision differs from the real candidate protocol.')
        save(count_file,{'actualPageAsrCalls':1,'actualTtsCalls':0,'actualP5Calls':0,'actualInput':stamp(page_wave)})
        from s3_tts_agent import FasterWhisperAligner
        aligner=FasterWhisperAligner();aligner.auto_detect_language=True;aligner.transcription_options=call['actualTranscriptionOptions']
        try:aligner.get_sentence_timestamps(str(page_wave),code)
        finally:
            if hasattr(aligner,'close'):aligner.close()
    raw=read(raw_path)
    if not count_file.is_file()or read(count_file)!={'actualPageAsrCalls':1,'actualTtsCalls':0,'actualP5Calls':0,'actualInput':stamp(page_wave)}:
        raise ValueError('The completed page ASR lacks its exact actual call/input journal.')
    if(Path(raw['audio']).resolve()!=page_wave.resolve()or raw['audioVersion']!={k:stamp(page_wave)[k]for k in['bytes','modifiedNs']}or
       raw['transcriptionOptions']!=call['actualTranscriptionOptions']):raise ValueError('The new full-page ASR is paired to other PCM/options.')
    actual=''.join(w['text']for w in raw['words']);owners=[i for i,w in enumerate(raw['words'])for c in w['text']]
    sentence_time=next(r for r in timings if r['id']==SID);matches=[]
    for match in canonical_spoken(actual,mathematical_notation_names=True)['mathematicalNotationAliasMatches']:
        a,b=match['start'],match['end'];first,last=owners[a],owners[b-1]
        if raw['words'][first]['start']>=sentence_time['start']and raw['words'][last]['end']<=sentence_time['end']:matches.append([a,b])
    if len(matches)!=1:raise ValueError('The new page ASR does not contain exactly one explicit name inside real S03 PCM.')
    packet=output/'actual-P6S03-notation-source.json'
    mandatory=[Path(request['actualCandidateMeasurement']),Path(candidate['actualInputRecord']),page_wave,page_timing,raw_path,
        *[Path(candidate[k]['path'])for k in['actualWave','actualTiming','actualRawRecord']]]
    import inspect
    policy_sources=[Path(__file__).resolve(),Path(inspect.getsourcefile(measured_word_alignment)).resolve()]
    v={**source_versions,**{str(p.resolve()):stamp(p)for p in mandatory+policy_sources}}
    save(packet,{'protocol':'actual-explicit-P6S03-notation-scope-v1','actualCandidateMeasurement':request['actualCandidateMeasurement'],
        'actualPageWave':str(page_wave),'actualPageWordRecord':str(raw_path),'actualPageTiming':str(page_timing),
        'actualNotationRawCharacterRange':matches[0],'actualSourceFileVersions':v})
    aligned=measured_word_alignment(page,page_wave,cursor/24000,explicit_notation_source=packet)
    from fractions import Fraction
    prior_samples=sum(len(pcm(row['actualSourceWave']))//2 for row in base['pages']if row['page']<6)
    global_start=round(Fraction(prior_samples*30,24000));global_end=round(Fraction((prior_samples+cursor)*30,24000))
    timing_math=output/'actual-new-P6-renderer-timing.json';bindings=[]
    for step in aligned['steps']:
        word=raw['words'][step['actualWordIndex']]
        global_cue=round(Fraction(prior_samples*30,24000)+Fraction(str(word['start']))*30)
        step.update(scheduledLocalCueFrame=global_cue-global_start,scheduledGlobalCueFrame=global_cue)
        bindings.append({'actionId':step['id'],'actualASRWordStart':word['start'],
            'sourceWordIndex':step['actualWordIndex'],'wordSource':str(raw_path),'actualRawWord':copy.deepcopy(word),
            'scheduledLocalCueFrame':global_cue-global_start,'scheduledGlobalCueFrame':global_cue,
            'actualFinalSynchronizationMeasured':False})
    aligned.update(bindings=bindings,actualMathematicalTiming=str(timing_math));alignment_file=output/'actual-new-P6-word-alignment.json';save(alignment_file,aligned)
    save(timing_math,{'duration':cursor/24000,'steps':aligned['steps'],'bindings':bindings,'words':raw['words'],
        'targetFrameCount':global_end-global_start,'source':'actual new P6 full-page CPU ASR with explicit S03 notation source and integer PCM frame allocation',
        'audioSource':str(page_wave),'wordSource':str(raw_path),'actualExplicitSentenceNotationSource':str(packet)})
    caps=[{'id':r['id'],'text':r['text'],'start':r['start'],'end':r['end']}for r in aligned['sentences']]
    timeline=output/'timeline.json';save(timeline,{'pages':[{'page_id':6,'script_text':page['script_text'],'wav_path':str(page_wave),
        'start_time':0,'end_time':cursor/24000,'duration':cursor/24000,'actualExplicitSentenceNotationSource':str(packet)}],
        'subtitles':caps,'duration':cursor/24000})
    save(output/'material-selection.json',{'actualTaskId':task['id'],'actualOperationId':base['actualOperationId'],
        'actualSourceMaterialOnly':True,'actualCanonicalTextChanged':False,'actualNoCurrentStageOrQaCompleted':True})
    material={'actualCurrentTaskId':task['id'],'actualOperationId':base['actualOperationId'],'actualPage':6,
        'actualOutputDirectory':str(output),'actualSourceWave':str(page_wave),'actualSourceRawWordRecord':str(raw_path),
        'actualSourcePageTiming':str(page_timing),'actualWordAlignment':str(alignment_file),'actualRendererTiming':str(timing_math),
        'actualSourcePaths':{'directory':str(output),'selection':str(output/'material-selection.json'),'timeline':str(timeline)},
        'actualExplicitSentenceNotationSource':str(packet),'actualCopies':copies,
        'actualModelCalls':{'TTS':candidate['actualModelCalls']['actualNewSentenceTtsCalls'],'pageASR':1,
            'independentSentenceASR':candidate['actualModelCalls']['actualNewCompleteSentenceAsrCalls']+1,'FlashHeadLiteNative':0},
        'actualIndependentMeasurementRoles':{'actualEarlierUnchangedSymbolProbe':request['actualPriorUnchangedP6SentenceMeasurement'],
            'actualNewCandidateCompleteSentenceAsr':candidate['actualRawRecord'],
            'actualFreshPageAsrDuringThisS3Preparation':str(count_file)},
        'actualTtsExecutionRole':'Earlier same-operation explicit single-candidate process; not this page-ASR worker.'}
    all_files=[p for p in output.rglob('*')if p.is_file()];v.update({str(p):stamp(p)for p in all_files})
    proposed=copy.deepcopy(base);new=next(x for x in proposed['pages']if x['page']==6)
    for key in['actualSourceWave','actualSourceRawWordRecord','actualSourcePageTiming']:new[key]=material[key]
    new.update(actualSourceTaskId=task['id'],actualReuseMode='actual_new_render',actualPronunciationSourceMaterial=material,
        actualGenerateWholePageAvatar=True,actualHistoricalAvatarSource=copy.deepcopy(item['actualAvatarAudioBinding']))
    recipe=copy.deepcopy(item['actualMathSource']);recipe.update(mode='execute_actual_cairo_program',
        timing=str(timing_math),actualWordAlignment=str(alignment_file));new['actualMathSource']=recipe
    proposed['actualDerivedPronunciationVersion']=VERSION;proposed['actualSourceAssetVersions'].update(v)
    proposed['actualChangedPages']=sorted(set(proposed['actualChangedPages'])|{6})
    review_target={'phase':'page-source','actualTaskId':task['id'],'actualOperationId':base['actualOperationId'],
        'actualOriginalPlanVersion':stamp(root/'s1/mooc/qualified-component-revision/actual-revision-plan.json'),
        'actualProposedDerivedPlan':proposed,'actualNewAvatarAndRendererOutputsExist':False}
    reviewed=_review(runner,root,'page-source',review_target,proposed['actualSourceAssetVersions'])
    save(receipt,{'actualOriginalPlanVersion':review_target['actualOriginalPlanVersion'],'actualRequestVersion':stamp(request_path(task,root)),
        'actualDerivedPlan':proposed,'actualReview':reviewed,'actualSourceMaterial':material})
    return approved_plan(runner,task,root,base)


def approved_plan(runner,task,root,base):
    if not enabled(task):return base
    from .authoring_gateway import _verified_review_source
    request,candidate,call=_base_request(task,root,base);file=location(root)/'actual-approved-derived-source.json';record=read(file)
    if(record['actualOriginalPlanVersion']!=stamp(Path(root)/'s1/mooc/qualified-component-revision/actual-revision-plan.json')or
       record['actualRequestVersion']!=stamp(request_path(task,root))):raise ValueError('The derived source belongs to another original plan/request.')
    reviewed=record['actualReview'];identity=reviewed['actualIdentity'];verified=_verified_review_source(identity['route'],identity,require_root=True)
    answer=read(verified['sourceVersions']['answer']['path'])['review'];plan=record['actualDerivedPlan']
    if(answer!=reviewed['actualAnswer']or answer['actualTarget']!=reviewed['actualTarget']or
       answer['actualReviewedFileVersions']!=plan['actualSourceAssetVersions']or answer['actualSourceScopeApproved']is not True or
       answer['issues']!=[]or answer['uncertainties']!=[]or answer['actualQ10FinalOrQ21Granted']is not False or
       reviewed['actualTarget']['actualProposedDerivedPlan']!=plan):raise ValueError('The actual Root source response does not approve this exact derived mapping.')
    versions(plan['actualSourceAssetVersions'])
    for old,new in zip(base['pages'],plan['pages']):
        if old['page']!=6 and new!=old:raise ValueError('A pronunciation source changes an unrelated page.')
        if old['page']==6:
            allowed={'actualSourceTaskId','actualSourceWave','actualSourceRawWordRecord','actualSourcePageTiming',
                'actualReuseMode','actualMathSource','actualPronunciationSourceMaterial','actualGenerateWholePageAvatar','actualHistoricalAvatarSource'}
            for key in set(old)|set(new):
                if key not in allowed and new.get(key)!=old.get(key):raise ValueError('The derived P6 changes another original page role.')
            expected_recipe=copy.deepcopy(old['actualMathSource']);material=record['actualSourceMaterial']
            expected_recipe.update(mode='execute_actual_cairo_program',timing=material['actualRendererTiming'],actualWordAlignment=material['actualWordAlignment'])
            if (new['actualMathSource']!=expected_recipe or new['actualCurrentJointPage']!=old['actualCurrentJointPage']or
                new['actualSourceTaskId']!=task['id']or new['actualGenerateWholePageAvatar']is not True or
                new['actualPronunciationSourceMaterial']!=material):raise ValueError('The new P6 generation recipe differs from the exact necessary timing/voice revision.')
    for path,version in base['actualSourceAssetVersions'].items():
        if plan['actualSourceAssetVersions'].get(path)!=version:raise ValueError('The derivative alters an original159 source version.')
    for key in base:
        if key not in {'pages','actualSourceAssetVersions','actualChangedPages'}and plan[key]!=base[key]:
            raise ValueError('The derived source changes an original plan identity or source role.')
    plan=copy.deepcopy(plan);plan['actualDerivedPronunciationReceipt']=str(file)
    plan['actualSourceAssetVersions'][str(file)]=stamp(file)
    return plan


def material_paths(item):
    record=item['actualPronunciationSourceMaterial'];return {k:Path(v).resolve()for k,v in record['actualSourcePaths'].items()}


def project_assembled_page(item,wav):
    """Relocate actual same-PCM raw metadata; original recognition remains intact."""
    wav=Path(wav).resolve();material=item['actualPronunciationSourceMaterial']
    original=Path(material['actualSourceRawWordRecord']).resolve();raw=read(original)
    if pcm(raw['audio'])!=pcm(wav):raise ValueError('The current P6 assembly differs from its actual recognized page PCM.')
    packet=wav.with_suffix('.notation-source.json');word_record=wav.with_suffix('.words.json')
    projection=copy.deepcopy(raw);projection.update(audio=str(wav),audioVersion={k:stamp(wav)[k]for k in ['bytes','modifiedNs']},
        actualNotationProjection={'actualOriginalRecognitionRecord':stamp(original),'actualNotationSource':str(packet),
            'actualRawWordsTimesProbabilitiesChanged':False,'actualNewRecognitionCalls':0})
    save(word_record,projection)
    source=Path(material['actualExplicitSentenceNotationSource']);value=copy.deepcopy(read(source))
    value.update(actualPageWave=str(wav),actualPageWordRecord=str(word_record),actualPageTiming=str(wav.with_suffix('.timing.json')))
    value['actualSourceFileVersions'].update({str(p):stamp(p)for p in [source,original,wav,word_record,wav.with_suffix('.timing.json')]})
    save(packet,value);return str(packet)


def validate_assembled_projection(record,audio):
    marker=record['actualNotationProjection'];version=marker['actualOriginalRecognitionRecord'];original=Path(version['path'])
    if stamp(original)!=version or marker['actualRawWordsTimesProbabilitiesChanged']is not False or marker['actualNewRecognitionCalls']!=0:
        raise ValueError('The current explicit notation projection has an invalid original recognition source.')
    expected=copy.deepcopy(read(original));expected.update(audio=str(Path(audio).resolve()),
        audioVersion={k:stamp(audio)[k]for k in ['bytes','modifiedNs']},actualNotationProjection=marker)
    if record!=expected or pcm(read(original)['audio'])!=pcm(audio):raise ValueError('The current notation projection changed actual raw words or page PCM.')
    return Path(marker['actualNotationSource']).resolve()


def generate_avatar(runner,task,root,code,plan,item):
    """One whole new P6 audio driver, original Lite launcher; no P5 call."""
    from .mooc_qualified_revision_assets import _copy
    from flashhead_agent import FlashHeadAvatarAgent
    root=Path(root);folder=location(root)/'avatar';file=folder/'actual-avatar-source.json'
    if item['page']!=6 or not item['actualGenerateWholePageAvatar']:raise ValueError('Unknown explicit new avatar page.')
    if file.exists():
        record=read(file);versions(record['actualSourceFileVersions']);return record
    folder.mkdir(parents=True,exist_ok=True);material=item['actualPronunciationSourceMaterial'];wav=Path(material['actualSourceWave'])
    ref=runner._resolve_asset(task['assets']['referenceImage']);timeline=folder/'timeline.json';duration=len(pcm(wav))/48000
    save(timeline,{'pages':[{'page_id':6,'wav_path':str(wav),'duration':duration}]})
    if os.environ.get('SMARTCOURSE_FLASHHEAD_EXECUTION_MODE')!='cpu-offload':raise ValueError('The original Lite CPU-offload launcher must remain explicit.')
    for key in ['TMPDIR','TMP','TEMP','XDG_CACHE_HOME']:
        directory=folder/('cache'if key=='XDG_CACHE_HOME'else'tmp');directory.mkdir(exist_ok=True);os.environ[key]=str(directory)
    agent=FlashHeadAvatarAgent(folder/'workspace',ref)
    raw=folder/'workspace'/code/'s4_output/avatars/raw/page_006.mp4'
    cached=agent.cache_ready(code,timeline)
    if raw.exists()and not cached:raise ValueError('Retain the existing P6 native partial and continue CPU handling explicitly; do not repeat Lite.')
    from .mooc_actual_quality_avatar import _actual_launcher_configuration
    from .config import configured_persistent_storage_root
    launcher=Path(os.environ['SMARTCOURSE_FLASHHEAD_OFFLOAD_COMMAND']).resolve()
    config_file,config,config_sources=_actual_launcher_configuration(launcher,wav.resolve(),raw.resolve(),ref.resolve(),folder,
        dict(os.environ),configured_persistent_storage_root().resolve())
    if config['actualParsedConfiguration']!={k:plan['actualExpectedAvatarConfiguration'][k]for k in ['weights','faceCrop']}:
        raise ValueError('The real expanded native weights/crop configuration differs from the approved original Lite source.')
    lock_file=Path(os.environ['SMARTCOURSE_ROOT'])/'locks/actual-P6-pronunciation-media.lock';lock_file.parent.mkdir(exist_ok=True)
    import fcntl
    with lock_file.open('a')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        command=['nvidia-smi','-i','0','--query-compute-apps=pid,process_name,used_memory','--format=csv,noheader']
        active=subprocess.check_output(command,text=True)
        if active.strip()and not cached:raise ValueError('GPU0 has a compute process; preserve it and do not start another.')
        previous_fps=os.environ.get('SMARTCOURSE_VIDEO_FPS');os.environ['SMARTCOURSE_VIDEO_FPS']='30'
        try:result=agent.run(code,timeline)
        finally:
            if previous_fps is None:os.environ.pop('SMARTCOURSE_VIDEO_FPS',None)
            else:os.environ['SMARTCOURSE_VIDEO_FPS']=previous_fps
    avatar=Path(result['avatars_dir'])/'page_006.mp4';raw=avatar.parent/'raw/page_006.mp4';snapshot=raw.with_suffix('.audio.wav')
    if not snapshot.is_file()or pcm(snapshot)!=pcm(wav):raise ValueError('The new P6 native input snapshot differs from the actual new page PCM.')
    completion=read(raw.with_name('page_006-actual-generation.json'))
    if(completion['success']is not True or completion['sameModel']!='FlashHead Lite'or completion['parameterDtype']!='bfloat16'or
       completion['nativeFps']!=25 or completion['width']!=512 or completion['height']!=512):
        raise ValueError('The actual new native completion differs from the original Lite precision/geometry.')
    files=[p for p in folder.rglob('*')if p.is_file()];v={**plan['actualSourceAssetVersions'],**{str(p):stamp(p)for p in files}}
    record={'actualPage':6,'actualNormalizedAvatar':str(avatar),'actualNormalizedPageAudio':str(wav),
        'actualWholePageNativeAudioSnapshot':str(snapshot),'actualNativeAudioDriveScope':'whole_page_native',
        'actualOriginalNativeAvatar':str(raw),'actualNativeGenerationSourceRecords':[str(p)for p in files],
        'actualInputAudioBytesEqual':True,'actualNewModelCalls':1,'actualNewModelCallsDuringThisCopy':0,
        'actualSourceFileVersions':{**v,**{str(p):stamp(p)for p in config_sources}},
        'actualActualLauncherConfiguration':str(config_file),'actualAgentResult':result,'actualFinalOrQ21Granted':False}
    save(file,record);return record
