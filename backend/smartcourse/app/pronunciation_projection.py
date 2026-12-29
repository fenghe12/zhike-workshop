"""Reuse actual unchanged-PCM ASR spans and insert real ASR of the replacement."""
import copy,json,re
from pathlib import Path
from .pronunciation_audio import read_pcm


def projected_words(original,recognized,start,end,rate,new_samples,canonical_sentence,word_indices=None):
    from .mooc_spoken import canonical_spoken
    a,b=start/rate,end/rate;delta=(new_samples-(end-start))/rate
    text=''.join(w['text'] for w in original);owners=[i for i,w in enumerate(original) for _ in w['text']]
    normalized=canonical_spoken(text);target=canonical_spoken(canonical_sentence)['text'];matches=[]
    for match in re.finditer(re.escape(target),normalized['text']):
        first=owners[normalized['ranges'][match.start()][0]];last=owners[normalized['ranges'][match.end()-1][1]-1]
        if abs(original[first]['start']-a)<=.3 and abs(original[last]['end']-b)<=.3:matches.append((first,last))
    if word_indices is not None:
        if not word_indices or word_indices!=list(range(word_indices[0],word_indices[-1]+1)) or word_indices[0]<0 or word_indices[-1]>=len(original):
            raise ValueError('Invalid source word range')
        first,last=word_indices[0],word_indices[-1]
        if abs(original[first]['start']-a)>.3 or abs(original[last]['end']-b)>.3:
            raise ValueError('Source subtitle and PCM span disagree')
        matches=[(first,last)]
    if len(matches)!=1:raise ValueError('Original actual ASR does not uniquely identify the selected canonical sentence')
    first,last=matches[0]
    before=copy.deepcopy(original[:first])
    after=[{**w,'start':w['start']+delta,'end':w['end']+delta} for w in original[last+1:]]
    current=[{**w,'start':w['start']+a,'end':w['end']+a} for w in recognized]
    return before+current+after


def write_sentence_projection(original_page,new_page,start,end,replacement,asr,rate,canonical_sentence,word_indices=None):
    original_record=Path(original_page).with_suffix('.words.json')
    source=json.loads(original_record.read_text());old,sr=read_pcm(original_page);new,nr=read_pcm(new_page);changed,cr=read_pcm(replacement)
    if not sr==nr==cr==rate:raise ValueError('Projection PCM sample rates differ')
    if new.tobytes()!=old[:start].tobytes()+changed.tobytes()+old[end:].tobytes():raise ValueError('Page PCM projection does not match the actual substitution')
    words=projected_words(source['words'],asr['asrWords'],start,end,rate,len(changed),canonical_sentence,word_indices)
    source.update(method='m1_local_pronunciation_pcm_projection',audio=str(new_page),words=words,
        audioVersion={'bytes':Path(new_page).stat().st_size,'modifiedNs':Path(new_page).stat().st_mtime_ns},
        asrVerificationSpec=asr['tracks']['asrVerificationSpec'],
        pronunciationProjection={'originalPage':str(original_page),'originalWords':str(original_record),'replacement':str(replacement),
            'replacementAsr':str(Path(replacement).with_suffix('.asr.json')),'startSample':start,'endSample':end,'sampleRate':rate,
            'sourceWordIndices':word_indices,'canonicalSentence':canonical_sentence})
    Path(new_page).with_suffix('.words.json').write_text(json.dumps(source,ensure_ascii=False,indent=2))


def validate_sentence_projection(record,audio):
    proof=record['pronunciationProjection'];old,rate=read_pcm(proof['originalPage']);new,nr=read_pcm(audio);replacement,rr=read_pcm(proof['replacement'])
    if not rate==nr==rr==proof['sampleRate']:raise ValueError('Projection sample rates changed')
    a,b=proof['startSample'],proof['endSample']
    if new.tobytes()!=old[:a].tobytes()+replacement.tobytes()+old[b:].tobytes():raise ValueError('Actual page PCM changed after local projection')
    source=json.loads(Path(proof['originalWords']).read_text());recognized=json.loads(Path(proof['replacementAsr']).read_text())
    if Path(recognized['audio']).resolve()!=Path(proof['replacement']).resolve() or not recognized['verification']['passed']:
        raise ValueError('Replacement ASR is not bound to the actual replacement audio')
    expected=projected_words(source['words'],recognized['asrWords'],a,b,rate,len(replacement),proof['canonicalSentence'],proof.get('sourceWordIndices'))
    if record['words']!=expected:raise ValueError('Word projection differs from real source ASR observations')
