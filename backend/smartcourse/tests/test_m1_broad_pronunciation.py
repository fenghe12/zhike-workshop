import os,json,shutil,pytest
from pathlib import Path
from .test_m1_pronunciation_lexicon import api_server,parse_time
from app.pronunciation_audio import read_pcm,SRT_TIME,subtitle_body,ffmpeg_loudness
from app.pronunciation_service import pronunciation_apply
R=Path(os.environ['SMARTCOURSE_M1_RUNTIME'])
out=R/'audio/m1_20cases'
@pytest.mark.parametrize('n,speed,term,spec',[(3,'.70','定义','定[y][ì]'),(4,'0.97','学习','学[x][í]')])
def test_bidirectional(api_server,n,speed,term,spec):
    api=api_server;app=api['app'];sid=f'L01-P01-S{n:02}'
    entry=dict(id='change',displayTerm=term,language='zh',mode='pinyin_inpaint',spokenSpec=spec,asrExpectedForms=[term,'定義' if n==3 else '學習'],forbiddenAsrForms=['定语' if n==3 else '学期'],scope='sentence',lessonId='L01',sentenceId=sid,enabled=True,caseSensitive=False)
    owner=app.get_task(api['root'].name)['createdBy']
    os.environ['SMARTCOURSE_COSYVOICE_SPEED']=speed
    result=pronunciation_apply(app,api['courseId'],owner,dict(lessonId='L01',sentenceId=sid,lexicon={'entries':[entry]}),compose_video=False)
    folder=out/('longer' if n==3 else 'shorter');folder.mkdir(exist_ok=True)
    shutil.copy2(result['newSentenceAudio'],out/f'{n+16}.wav')
    new=Path(result['fullAudio']).parent;old=api['audio']
    for root,label in [(old,'before'),(new,'after')]:
        for name in ['segments/page_001.wav','subtitles.srt']:
            shutil.copy2(root/name,folder/(label+Path(name).suffix))
    d=result['deltaSeconds'];end=result['oldEndSample']/result['sampleRate'];start=result['oldStartSample']/result['sampleRate']
    words=result['processedAudioAsr']['asrWords']
    before,after=[(folder/(name+'.srt')).read_text() for name in ('before','after')]
    assert subtitle_body(before)==subtitle_body(after)
    left,right=[[parse_time(m.groups()) for m in SRT_TIME.finditer(s)] for s in (before,after)]
    assert len(left)==len(right)
    expected=[t+(d if t>=end-.0005 else 0) for t in left]
    expected[2*n-2:2*n]=[start+words[0]['start'],start+words[-1]['end']]
    err=max(abs(x-y) for x,y in zip(expected,right))
    a,b=[json.loads((root/'anchors.json').read_text()) for root in [old,new]]
    assert len(a)==len(b)>0
    anchor=max(abs(y['timeSec']-x['timeSec']-(d if x['timeSec']>=end-1e-8 else 0)) for x,y in zip(a,b))
    result.update(maxSubtitleErrorSec=err,maxAnchorErrorSec=anchor,anchorCount=len(a),subtitleTimestampCount=len(left))
    (folder/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    assert err<=.000501 and anchor<1e-8
    assert result['reusedSentenceCount']==108 and result['reuseRate']==1
    assert max(result['loudnessAndSplice']['neighborDifferencesLufs'])<=1.5
    assert all(e['shortTimeEnergyJumpDb']<4 for e in result['loudnessAndSplice']['boundaries'])
    assert d>=.8 if n==3 else d<=-.5


@pytest.mark.parametrize('index',range(18))
def test_native_pronunciation_corpus(index):
    from app.pronunciation_lexicon import compile_utterance_tracks
    from app.mooc_spoken import verify_pronunciation_asr
    spec=json.loads(Path(__file__).with_name('strict_pronunciation_cases.json').read_text())[index]
    row=json.loads((out/'cases.json').read_text())[index]
    tracks=compile_utterance_tracks(spec['text'],spec['language'],spec['lexicon'],spec['context'])
    assert tracks==row['compiled'] and tracks['displayText']==row['displayText']
    assert '[' not in row['displayText'] and ']' not in row['displayText']
    assert row['engine']=='CosyVoice3' and row['asrWords']
    assert verify_pronunciation_asr(row['asrText'],tracks['asrVerificationSpec'])['passed']
    assert not row['verification']['forbiddenHitCount']
    samples,sr=read_pcm(out/row['audio'])
    assert sr==24000 and abs(len(samples)/sr-row['durationSec'])<.01
    assert abs(float(ffmpeg_loudness(out/row['audio'])['input_i'])-row['integratedLufs'])<.1
    if index<8:assert tracks['ttsInputText'].count('[')>=4
    if index==8:assert '[P][AY1][AE1][S][K]' in row['ttsInputText']
