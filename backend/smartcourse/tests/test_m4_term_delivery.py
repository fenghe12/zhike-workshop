"""Verify the delivered bilingual recordings and two independent ASR observations."""
from pathlib import Path
import os,json
import pytest
import numpy as np
import soundfile as sf
from app.pronunciation_lexicon import compile_utterance_tracks,PronunciationValidationError
from app.mooc_spoken import verify_pronunciation_asr

D=Path(os.environ['SMARTCOURSE_M4_RUNTIME'])
def load(name):return json.loads((D/name).read_text())

@pytest.mark.parametrize('sid',['s1','s3'])
def test_demo_english_term(sid):
    q=load('M4_ACCEPTANCE_RECEIPT.json')
    r=next(o for o in q['speech'] if o['id']==sid)
    original=next(o for o in load('audio/request.json')['utterances'] if o['id']==sid)
    tracks=load('audio/'+sid+'-approved.utterance-tracks.json')
    assert tracks['displayText']==original['text']==r['displayText']
    assert '[P][AY1] [AE1][S][K]' in tracks['ttsInputText']
    assert 'PyAsk' in tracks['displayText'] and '[' not in tracks['displayText']
    spec=tracks['asrVerificationSpec']
    result=verify_pronunciation_asr(r['asr'],spec)
    assert result==r['verification'] and result['passed'] and 'pyask' in r['asr'].casefold()
    assert not verify_pronunciation_asr('请使用帕拉斯克',spec)['passed']
    assert not verify_pronunciation_asr('PyAsk APS',spec)['passed']
    assert not r['secondary']['verification']['forbiddenHitCount']
    data,sr=sf.read(D/r['audio'],dtype='int16')
    clip,rate=sf.read(D/'audio/PyAsk-english.wav',dtype='int16')
    j=tracks['termInsertion']
    pos=j['termStartSample']
    assert np.array_equal(data[pos:pos+len(clip)],clip) and sr==rate==24000
    assert not data[pos-2160:pos].any() and not data[pos+len(clip):pos+len(clip)+2640].any()
    assert (D/r['audio']).read_bytes()==(D/'phonetic'/(r['recipe']+'.wav')).read_bytes()

def test_comparison_and_ipa():
    wave,sr=sf.read(D/'audio/comparison.wav',dtype='int16')
    rows=load('audio/comparison.segments.json')
    assert [Path(r['source']).name for r in rows]==['s1.wav','s1-approved.wav','s3.wav','s3-approved.wav']
    for row in rows:
        x,rate=sf.read(D/'audio'/row['source'],dtype='int16')
        assert sr==rate and np.array_equal(wave[round(row['startSec']*sr):round(row['endSec']*sr)],x)
    lex=load('audio/PyAsk-lexicon.json')
    term=lex['entries'][0]
    term.update(mode='ipa_phoneme',spokenSpec='/ˈpaɪˈæsk/')
    assert compile_utterance_tracks('请使用PyAsk提问。','zh',lex)['ttsInputText']=='请使用，[P][AY1] [AE1][S][K]，提问。'
    term['wordBreakAfter']=30
    with pytest.raises(PronunciationValidationError):compile_utterance_tracks('PyAsk','zh',lex)
