"""Run against real CosyVoice output and its independent transcripts."""
from pathlib import Path
import json,os,uuid,shutil
import pytest
from app.pronunciation_service import _retain_preview,_application_speech
from app.pronunciation_lexicon import validate_lexicon,PronunciationValidationError

@pytest.mark.parametrize('key',['s1-pauses','s3-pauses'])
def test_reviewed_voice(key):
    root=Path(os.environ['SMARTCOURSE_M1_RUNTIME'])
    d=root/'pyask'
    req=json.loads((d/'request.json').read_text())
    row=next(x for x in req['utterances'] if x['id']==key)
    result=next(x for x in json.loads((d/'result.json').read_text())['records'] if x['id']==key)
    assert result['engine']=='CosyVoice3' and result['verification']['passed']
    assert result['tracks']['displayText']==row['text'] and 'PyAsk' in row['text']
    assert '派阿斯克' in result['asrText'] and not result['verification']['forbiddenHits']
    info=dict(reference=Path(req['reference']),language=row['language'],task={'id':'pyask-demo'},
              context=dict(courseId='m4',lessonId='preview',sentenceId=key),lexicon=validate_lexicon(row['lexicon']))
    preview=root/'artifacts/previews'/uuid.uuid4().hex
    preview.mkdir(parents=True)
    for ext in ['.wav','.timing.json','.utterance-tracks.json','.asr.json']:
        shutil.copyfile(d/(key+ext),preview/('speech'+ext))
    _retain_preview(info,'reviewer',row['text'],preview,result)
    target=root/'artifacts/applications'/uuid.uuid4().hex
    applied=_application_speech(info,'reviewer',row['text'],target,preview.name)
    assert applied['reusedPreview'] and Path(applied['audio']).read_bytes()==Path(row['output']).read_bytes()
    for context,user,text in [(info,'another',row['text']),(info,'reviewer','修改了原文'),
                              (dict(info,lexicon={'entries':[]}),'reviewer',row['text']),
                              (dict(info,task={'id':'new-version'}),'reviewer',row['text'])]:
        with pytest.raises(PronunciationValidationError):
            _application_speech(context,user,text,target,preview.name)
    with pytest.raises(PronunciationValidationError):
        _application_speech(info,'reviewer',row['text'],target,'../invalid')
