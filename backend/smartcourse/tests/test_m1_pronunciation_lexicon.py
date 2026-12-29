"""Real M1 remote acceptance: native TTS, ASR, HTTP APIs and L01 PCM reuse."""
import base64,copy,http.server,json,os,re,shutil,subprocess,sys,threading,time,urllib.request,wave
from pathlib import Path
import pytest
from http.server import ThreadingHTTPServer
from app.pronunciation_lexicon import compile_utterance_tracks,PronunciationValidationError
from app.pronunciation_audio import read_pcm,subtitle_body,SRT_TIME,short_level,boundary_metrics
from app.mooc_spoken import verify_pronunciation_asr

R=Path(os.environ['SMARTCOURSE_M1_RUNTIME'])
A=Path(os.environ['SMARTCOURSE_M1_ACCEPTANCE_DIR'])
ORIGINAL=Path('/root/fh2/smartcourse/reports/mooc-20261125/artifacts/tasks/task_dbe9b55dd528')
SPEECH=ORIGINAL/'runtime/zh-CN/s3_output-classroom-v4-reviewed'


def record(test_id,**values):
    directory=A/'results';directory.mkdir(parents=True,exist_ok=True)
    (directory/(test_id+'.json')).write_text(json.dumps(values,ensure_ascii=False,indent=2))


@pytest.fixture(scope='session')
def real_cases():
    A.mkdir(parents=True,exist_ok=True)
    request=json.loads((R/'real-cases.request.json').read_text())
    for item in request['utterances']:item['output']=str(A/'cases'/f"{item['id']}.wav")
    path=A/'cases-request.json';result=A/'cases-result.json'
    path.write_text(json.dumps(request,ensure_ascii=False,indent=2))
    with (A/'cases-worker.log').open('w') as log:
        subprocess.run([sys.executable,'-B','-m','app.pronunciation_worker','--request',str(path),'--result',str(result)],
            env=dict(os.environ),check=True,stdout=log,stderr=subprocess.STDOUT)
    return {row['id']:row for row in json.loads(result.read_text())['records']}


def check_case(id,cases):
    value=cases[id];record(id,**value)
    assert value['engine']=='CosyVoice3'
    pcm,sr=read_pcm(value['audio']);assert len(pcm)>0 and sr==24000
    assert value['verification']['passed'],value['verification']
    assert value['verification']['forbiddenHitCount']==0
    assert value['tracks']['displayText'] not in {'','[S][IY1]'}
    return value


def test_T1_01_pinyin_names_and_bank(real_cases):
    value=check_case('T1-01',real_cases)
    assert '李[x][íng]' in value['tracks']['ttsInputText'] and '银[h][áng]' in value['tracks']['ttsInputText']
    assert '李行' in value['tracks']['displayText'] and '[' not in value['tracks']['displayText']


def test_T1_02_alias_and_forbidden_aps(real_cases):
    value=check_case('T1-02',real_cases)
    assert 'PyAsk' in value['tracks']['displayText'] and '拍阿斯克' in value['tracks']['ttsInputText']
    forbidden=verify_pronunciation_asr(value['asrText']+' APS',value['tracks']['asrVerificationSpec'])
    assert not forbidden['passed'] and forbidden['forbiddenHitCount']==1
    assert verify_pronunciation_asr(value['asrText']+' gaps',value['tracks']['asrVerificationSpec'])['forbiddenHitCount']==0


def test_T1_03_ipa(real_cases):
    value=check_case('T1-03',real_cases)
    assert '[S][IY1][K][W][AH0][L]' in value['tracks']['ttsInputText']


def test_T1_04_cmu(real_cases):
    value=check_case('T1-04',real_cases)
    assert '[S][IY1][K][W][AH0][L]' in value['tracks']['ttsInputText']


def test_T1_05_math_y_hat(real_cases):
    value=check_case('T1-05',real_cases)
    assert 'ŷ' in value['tracks']['displayText'] and '带帽号的' in value['tracks']['ttsInputText']


@pytest.fixture(scope='session')
def api_server():
    from app.config import Settings
    from app.server import SmartCourseApplication,make_handler
    from app.account_policy import POLICY_VERSION
    settings=Settings(data_root=A/'app-data',artifact_root=A/'media',workspace_root=A/'media/tasks',
        source_root=Path('/root/fh2/smartcourse/reports/mooc-20261125/source'),gateway_url='http://127.0.0.1:1',
        gateway_model='unused_for_real_local_speech',gateway_token='',host='127.0.0.1',port=0)
    app=SmartCourseApplication(settings,start_background_services=False)
    registered=app.store.register('m1-acceptance-'+str(time.time_ns()),'m1-local-test-password','M1验收',policy_consent={
        'version':POLICY_VERSION,'termsAccepted':True,'privacyAccepted':True})
    owner=registered['user']['id'];token=registered['accessToken']
    task=app.add_task({'name':'真实 L01 发音测试','mode':'topic','inputs':{'topic':'人工智能入门','totalPages':10,'durationMinutes':15},
        'sourceLanguage':'中文','targetLanguages':['中文'],'autoExecute':False},owner)
    root=app.pipeline_runner._task_root(task['id']);root.mkdir(parents=True,exist_ok=True)
    audio=root/'runtime/zh-CN/s3_output';shutil.copytree(SPEECH,audio)
    (root/'s1/mooc').mkdir(parents=True,exist_ok=True)
    for name in ['narrative.json','joint-plan.json']:shutil.copy2(ORIGINAL/'s1/mooc'/name,root/'s1/mooc'/name)
    shutil.copy2(ORIGINAL/'s1/generated.pptx',root/'s1/generated.pptx')
    (root/'references').mkdir(exist_ok=True)
    for name in ['referenceAudio.wav','referenceImage.png']:shutil.copy2(ORIGINAL/'references'/name,root/'references'/name)
    timeline=json.loads((audio/'timeline.json').read_text())
    for row in timeline['pages']:
        for key in ['wav_path','words_path']:
            if key in row:row[key]=str(audio/Path(row[key]).relative_to(SPEECH))
    (audio/'timeline.json').write_text(json.dumps(timeline,ensure_ascii=False,indent=2))
    anchors=[]
    for row in timeline['pages']:
        words=json.loads((audio/'segments'/f"page_{row['page_id']:03d}.words.json").read_text())['words']
        anchors.extend({'id':f"P{row['page_id']}-word-{i}",'timeSec':row['start_time']+word['start'],'cueText':word['text']}
                       for i,word in enumerate(words))
    (audio/'anchors.json').write_text(json.dumps(anchors,ensure_ascii=False,indent=2))
    def url(path):return '/artifacts/'+str(Path(path).relative_to(settings.artifact_root))
    def bind(row,_):
        row.update(status='completed',currentStage=5)
        row['assets']={'referenceAudio':{'path':url(root/'references/referenceAudio.wav')},
                       'referenceImage':{'path':url(root/'references/referenceImage.png')}}
        row['outputs']={'s1':{'coursePptx':url(root/'s1/generated.pptx')},'s2':{'languages':{'zh-CN':{'coursePptx':url(root/'s1/generated.pptx')}}},
            's3':{'languages':{'zh-CN':{'fullAudio':url(audio/'full_audio.wav'),'srt':url(audio/'subtitles.srt'),'timeline':url(audio/'timeline.json')}}}}
        for stage in row['stages']:stage.update(status='completed',progress=100)
    app.mutate_task(task['id'],bind)
    cid='mooc_0123456789abcdef'
    app.store.transact(lambda data:data.setdefault('moocCourses',{}).update({cid:{'id':cid,'createdBy':owner,'revision':1,
        'status':'completed','lessons':[{'id':'L01','taskId':task['id']}],'plan':{'title':'人工智能入门'}}}))
    server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(app));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    result={'app':app,'courseId':cid,'root':root,'audio':audio,'token':token,'baseUrl':f'http://127.0.0.1:{server.server_port}',
            'canonicalBefore':{str(p.relative_to(root)):p.read_bytes() for p in [root/'s1/mooc/narrative.json',root/'s1/generated.pptx',audio/'subtitles.srt']}}
    try:yield result
    finally:
        for task_path in root.parent.glob('*/pronunciation-video-job.json'):
            job=json.loads(task_path.read_text())
            if job.get('dataRoot')==str(settings.data_root):
                app.mutate_task(job['taskId'],lambda row,_:row.update(status='cancelled',testCleanupReason='Integration verification complete'))
        server.shutdown();server.server_close();thread.join()


def http(api,method,path,payload=None):
    data=None if payload is None else json.dumps(payload,ensure_ascii=False).encode()
    request=urllib.request.Request(api['baseUrl']+'/v1/mooc/courses/'+api['courseId']+path,data=data,method=method,
        headers={'Content-Type':'application/json','Authorization':'Bearer '+api['token']})
    try:
        with urllib.request.urlopen(request,timeout=600) as response:return response.status,json.load(response)
    except urllib.error.HTTPError as error:return error.code,json.loads(error.read())


def test_T1_06_priority_escaping_validation_422(real_cases,api_server):
    value=check_case('T1-06',real_cases)
    base=json.loads((R/'real-cases.request.json').read_text())['utterances'][-1]['lexicon']['entries']
    template=next(entry for entry in base if entry['displayTerm']=='C++' and entry['scope']=='sentence')
    others=[entry for entry in base if entry['displayTerm']!='C++']
    priorities=[]
    for scope,spec in [('global','全局'),('course','课程'),('lesson','讲次'),('sentence','本句')]:
        entry=copy.deepcopy(template);entry.pop('sentenceId',None);entry.update(id=scope,scope=scope,spokenSpec=spec);priorities.append(entry)
    result=compile_utterance_tracks('C++ A/B $x^2$','zh',{'entries':priorities+others},{'lessonId':'L01','sentenceId':'s1'})
    assert result['ttsInputText']=='本句 A除以B x的平方'
    long=copy.deepcopy(template);long.update(id='long',scope='course',displayTerm='PyAskPlus',spokenSpec='PyAsk扩展读法');long.pop('sentenceId',None)
    short=copy.deepcopy(long);short.update(id='short',displayTerm='PyAsk',spokenSpec='短词读法')
    assert compile_utterance_tracks('PyAskPlus PyAsk','zh',{'entries':[short,long]}, {})['ttsInputText']=='PyAsk扩展读法 短词读法'
    rejected=[]
    for mode,spec in [('pinyin_inpaint','李[x][ing]'),('pinyin_inpaint','李[zzz][íng]'),('pinyin_inpaint','李[x][áng]'),('cmu_phoneme','S INVALID9'),('ipa_phoneme','/ɬ/')] :
        entry=copy.deepcopy(base[0]);entry.update(id='invalid',mode=mode,spokenSpec=spec)
        status,body=http(api_server,'PUT','/pronunciation-lexicon',{'entries':[entry]})
        rejected.append({'mode':mode,'spokenSpec':spec,'httpStatus':status,'response':body});assert status==422
    status,saved=http(api_server,'PUT','/pronunciation-lexicon',{'entries':base})
    assert status==200
    status,loaded=http(api_server,'GET','/pronunciation-lexicon')
    assert status==200 and saved==loaded
    record('T1-06',**value,priorityCompiled=result,invalidRequests=rejected,lexiconPersistence=True)


def test_T1_07_real_preview_api(api_server):
    source=json.loads((R/'real-cases.request.json').read_text())['utterances'][1]['lexicon']
    canonical='请使用PyAsk提问，接着查看回答。'
    status,result=http(api_server,'POST','/pronunciation/preview',{'lessonId':'L01','language':'zh-CN','text':canonical,'lexicon':source})
    assert status==200,result
    record('T1-07',**{k:v for k,v in result.items() if k!='audioUrl'},httpStatus=status)
    assert result['verification']['passed'] and result['displayText']==canonical and result['formalTaskModified'] is False
    assert base64.b64decode(result['audioUrl'].split(',',1)[1])==Path(result['audio']).read_bytes()
    for relative,before in api_server['canonicalBefore'].items():assert (api_server['root']/relative).read_bytes()==before


@pytest.fixture(scope='session')
def applied(api_server):
    entry={'id':'definition','displayTerm':'定义','language':'zh','mode':'pinyin_inpaint','spokenSpec':'定[y][ì]',
        'asrExpectedForms':['定义','定義'],'forbiddenAsrForms':['定语'],'scope':'sentence','sentenceId':'L01-P01-S03','lessonId':'L01','caseSensitive':False,'enabled':True}
    previous=os.environ['SMARTCOURSE_COSYVOICE_SPEED'];os.environ['SMARTCOURSE_COSYVOICE_SPEED']='0.70'
    try:
        status,result=http(api_server,'POST','/pronunciation/apply',{'lessonId':'L01','language':'zh-CN','sentenceId':'L01-P01-S03','lexicon':{'entries':[entry]}})
    finally:os.environ['SMARTCOURSE_COSYVOICE_SPEED']=previous
    (A/'apply-http-result.json').write_text(json.dumps({'httpStatus':status,'result':result},ensure_ascii=False,indent=2))
    assert status==202,result
    return result


def test_T1_08_108_sentences_exact_pcm_reuse(applied,api_server):
    result=applied
    old,rate=read_pcm(api_server['audio']/'full_audio.wav');new,newrate=read_pcm(result['fullAudio'])
    a,b=result['oldStartSample'],result['oldEndSample'];d=result['deltaSamples']
    assert new[:a].tobytes()==old[:a].tobytes() and new[b+d:].tobytes()==old[b:].tobytes()
    assert result['reusedSentenceCount']==108 and result['reuseRate']==1 and result['ttsRegeneratedSentenceCount']==1
    assert all(row['byteIdentical'] and row['audioFileBytesIdentical'] for row in result['reuseProof'])
    sentence=Path(result['fullAudio']).parent/'sentence-audio'/f"{result['changedSentenceId']}.wav"
    timing=json.loads(sentence.with_suffix('.timing.json').read_text());pcm,sr=read_pcm(sentence)
    assert timing['totalSamples']==len(pcm)==result['newSentenceSamples']
    assert json.loads(sentence.with_suffix('.utterance-tracks.json').read_text())['displayText']==result['displayText']
    timeline=json.loads((Path(result['fullAudio']).parent/'timeline.json').read_text())
    assert all(Path(page['words_path']).parent==Path(page['wav_path']).parent for page in timeline['pages'])
    job=Path(result['videoCompositionJob']['jobFile']);state=json.loads(job.read_text())
    record('T1-08',**result,actualVideoWorkerState=state)
    assert state['state'] in {'QUEUED','WAITING_GPU','RUNNING','COMPLETED'}


def test_T1_09_loudness_splice_and_display_unchanged(applied,api_server):
    from app.pronunciation_audio import ffmpeg_loudness
    result=applied;old,rate=read_pcm(api_server['audio']/'full_audio.wav');new,_=read_pcm(result['fullAudio'])
    a,b=result['oldStartSample'],result['oldEndSample'];end=b+result['deltaSamples'];n=round(.05*rate)
    edges=[boundary_metrics(new[a-n:a],new[a:a+n],rate),boundary_metrics(new[end-n:end],new[end:end+n],rate)]
    loudness=ffmpeg_loudness(result['newSentenceAudio'])
    before=Path(result['originalSubtitles']).read_text();after=Path(result['subtitles']).read_text()
    assert subtitle_body(before)==subtitle_body(after)
    assert not re.search(r'\[[a-zA-Z]+\]|拍阿斯克|李\[',after)
    assert abs(float(loudness['input_i'])+16)<=.5
    assert all(edge['loudnessDifferenceLufs'] is not None and edge['loudnessDifferenceLufs']<=1 and
               edge['shortTimeEnergyJumpDb'] is not None and edge['shortTimeEnergyJumpDb']<6 and edge['amplitudeStep']<.02 for edge in edges)
    for relative,original in api_server['canonicalBefore'].items():assert (api_server['root']/relative).read_bytes()==original
    record('T1-09',independentFfmpegLoudness=loudness,independentBoundaries=edges,G01=True,
           canonicalFilesPreserved=result['canonicalFilesPreserved'],subtitleBodyEqual=True)


def parse_time(value):
    h,m,s,ms=map(int,value);return h*3600+m*60+s+ms/1000


def test_T1_10_all_timestamps_and_duration(applied,api_server):
    result=applied;delta=result['deltaSeconds'];old_end=result['oldEndSample']/result['sampleRate']
    assert delta>0, 'The required extension test must use a genuinely longer native TTS sentence'
    before=Path(result['originalSubtitles']).read_text();after=Path(result['subtitles']).read_text()
    original=list(SRT_TIME.finditer(before));revised=list(SRT_TIME.finditer(after));errors=[];shifted=0
    assert len(original)==len(revised)
    blocks=re.split(r'\n\s*\n',before.strip());target_cue=next(i for i,block in enumerate(blocks) if ''.join(''.join(block.splitlines()[2:]).split())==''.join(result['displayText'].split()))
    actual_asr=result['processedAudioAsr']['asrWords'];actual_start=result['oldStartSample']/result['sampleRate']+actual_asr[0]['start'];actual_end=result['oldStartSample']/result['sampleRate']+actual_asr[-1]['end']
    for index,(old,new) in enumerate(zip(original,revised)):
        first,last=parse_time(old.groups()),parse_time(new.groups())
        expected=(actual_start if index%2==0 else actual_end) if index//2==target_cue else first+(delta if first>=old_end-.0005 else 0)
        errors.append(abs(last-expected));shifted+=first>=old_end-.0005
    new_root=Path(result['fullAudio']).parent
    anchors_before=json.loads((api_server['audio']/'anchors.json').read_text());anchors_after=json.loads((new_root/'anchors.json').read_text())
    anchor_errors=[abs(row['timeSec']-(old['timeSec']+(delta if old['timeSec']>=old_end-1e-8 else 0))) for old,row in zip(anchors_before,anchors_after)]
    old_pcm,rate=read_pcm(api_server['audio']/'full_audio.wav');new_pcm,nrate=read_pcm(result['fullAudio'])
    timeline=json.loads((new_root/'timeline.json').read_text());difference=abs(len(new_pcm)/rate-timeline['total_duration'])
    modified_caption=next(row for row in timeline['subtitles'] if row['id']==result['changedSentenceId'])
    assert abs(modified_caption['start']-actual_start)<1e-9 and abs(modified_caption['end']-actual_end)<1e-9
    assert max(errors)<=.000501 and max(anchor_errors)<=1e-9
    assert len(new_pcm)-len(old_pcm)==result['deltaSamples'] and difference<=.0333
    record('T1-10',deltaSeconds=delta,deltaSamples=result['deltaSamples'],shiftedSubtitleTimestampCount=shifted,
        maxSubtitleShiftErrorSec=max(errors),anchorCount=len(anchor_errors),maxAnchorShiftErrorSec=max(anchor_errors),
        audioTimelineDurationDifferenceSec=difference,oldDurationSec=len(old_pcm)/rate,newDurationSec=len(new_pcm)/rate)
    stored=json.loads((A/'results/T1-10.json').read_text());stored['changedSentenceSubtitleAsrTimes']={'start':actual_start,'end':actual_end,'source':'actual replacement PCM ASR'}
    (A/'results/T1-10.json').write_text(json.dumps(stored,ensure_ascii=False,indent=2))
