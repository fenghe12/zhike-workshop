"""Temporal arbitration and reproducible excerpts from measured signals."""
import json,re
from pathlib import Path
import numpy as np
from difflib import SequenceMatcher
from .mooc_spoken import canonical_spoken

def homophones(a,b):
    """Compare entire utterances, preserving lexical tone, numbers and Latin spelling."""
    from pypinyin import lazy_pinyin,Style
    def syllables(text):
        return lazy_pinyin(text,style=Style.TONE3,neutral_tone_with_five=True,
                           errors=lambda value:list(value.casefold()))
    return syllables(a)==syllables(b)


def page_confirmation(signal,page_words):
    """Only a complete contiguous tonal match can confirm a disputed sentence."""
    from pypinyin import lazy_pinyin,Style
    m=signal['metrics']
    if not m['pronunciationVerification']['passed'] or not page_words:return None
    a=signal['startSec'];b=signal['endSec']
    nearby=[w for w in page_words if a-1<=(w['start']+w['end'])/2<=b+1]
    def tokens(text):
        return lazy_pinyin(canonical_spoken(text)['text'],style=Style.TONE3,neutral_tone_with_five=True,
                           errors=lambda value:list(value.casefold()))
    target=tokens(m['displayText'])
    if len(target)<4:return None
    # Do not discard added words in the interior of the sentence.
    for i,word in enumerate(nearby):
        if not a-.95<=word['start']<=a+.45:continue
        for j in range(len(nearby),i,-1):
            if not b-.85<=nearby[j-1]['end']<=b+.55:continue
            text=''.join(w['text'] for w in nearby[i:j])
            if tokens(text)!=target:continue
            if any(w['start']>=a+.2 and w['end']<=b-.2 and w['text'].strip() for w in nearby[:i]+nearby[j:]):continue
            return dict(recognized=text,start=word['start'],end=nearby[j-1]['end'],method='page_context_exact_tonal_and_numeric_match')
    return None


def verify_signals(observations,primary,second,shifted,face_trace,blink_reviews=()):
    decisions=[];kept=[]
    z=np.load(face_trace)
    times=z['times'];pts=z['landmarks']
    def magnitude(i,j):return np.linalg.norm(pts[:,i,:2]-pts[:,j,:2],axis=1)
    aperture=(magnitude(159,145)/magnitude(33,133)+magnitude(386,374)/magnitude(362,263))/2
    for raw in observations:
        a=raw.copy();code=a['code'];m=a['metrics'];start,end=a['startSec'],a['endSec']
        if code=='lip_sync':
            adjacent=[w for w in shifted['windows'] if abs(w['start']+shifted['origin']-start)<2.51 and 'confidence' in w]
            a['repeatWindows']=[dict(confidence=w['confidence'],offset=w['absoluteOffsetSeconds']) for w in adjacent]
            three=[m['confidence'],*[v['confidence'] for v in adjacent]]
            offsets=[m['offset'],*[v['offsetFramesAt25Fps']/25 for v in adjacent]]
            # Reject isolated low confidence only when the alternate windows and lag agree.
            if (len(adjacent)==2 and all(abs(x)<=.08 for x in offsets) and np.ptp(offsets)<=.08
                    and sum(x>=3 for x in three)>=2 and min(three)>=2
                    and (min(three)>=3 or max(three)>=4)):
                decisions.append(dict(a,decision='offset_within_limit_in_three_overlapping_windows'));continue
        if code=='no_blink_12s':
            movement=[event for review in blink_reviews for event in review.get('lidMovements',[])
                      if start+.4<event['timeSec']<end-.4]
            a['lidMovements']=movement
            sustained=any(r['code'] in ('upper_face_pixel_freeze','upper_face_low_activity','face_unmeasurable')
                          and r['startSec']<end and r['endSec']>start for r in observations)
            # Preserve the 12 s no-blink observation. Dismiss stiffness only when independent
            # bilateral closing/reopening is repeated, with no corroborating freeze.
            marked=any(min(e['relativeClosure'])>=.45 and e['blinkScore']>=.4 for e in movement)
            if not sustained and (len(movement)>=2 or marked) and max(np.diff([start,*sorted(e['timeSec'] for e in movement),end]))<12:
                decisions.append(dict(a,decision='bilateral_activity_without_stiffness',fullBlinkConfirmed=False))
                continue
        if code=='speech_misreading':
            confirmation=page_confirmation(a,second.get('pageWords',[]))
            if confirmation:
                decisions.append(dict(a,decision='page_context_confirmed',pageConfirmation=confirmation));continue
            second_row=next(v for v in second['records'] if v['sentence']==m['sentenceId'])
            actual=canonical_spoken(second_row['text']);expected=canonical_spoken(m['displayText'])
            a['secondASR']=second_row['text']
            if (m['pronunciationVerification']['passed'] and
                    m['expectedNumbers']==m['recognizedNumbers'] and
                    homophones(expected['text'],canonical_spoken(m['recognizedText'])['text'])):
                decisions.append(dict(a,decision='identical_tonal_pronunciation_and_numbers'));continue
            if actual['text']==expected['text'] and m['pronunciationVerification']['passed']:
                decisions.append(dict(a,decision='independent_turbo_transcript_matches'));continue
            if (m['pronunciationVerification']['passed'] and min(m['coverage'],m['precision'])>.72
                    and (m['expectedNumbers']==m['recognizedNumbers'] or
                         [n['value'] for n in actual['numbers']]==m['expectedNumbers'])):
                a['severity']='P1'
        kept.append(a)
    return kept,decisions


def rescan(video,folder,speech,avatar_rect):
    import os,subprocess
    from .mooc_lip_sync import evaluate_final_lips
    from .pronunciation_audio import read_pcm
    from faster_whisper import WhisperModel
    root=Path(folder);records=[]
    candidates=[x['metrics'] for x in speech['alarms'] if x['code']=='speech_misreading']
    if candidates:
        pcm,sr=read_pcm(root/'speech/decoded-16k.wav')
        model=WhisperModel(str(Path(os.environ['SMARTCOURSE_ASR_MODEL']).with_name('faster-whisper-large-v3-turbo')),device='cpu',compute_type='int8',cpu_threads=6)
        for item in candidates:
            a=max(0,item['startSec']-.2);b=item['endSec']+.18
            samples=pcm[round(a*sr):round(b*sr)].astype('float32')/32768
            segments,_=model.transcribe(samples,language=speech['language'] if speech['language']!='multilingual' else None,beam_size=5,word_timestamps=True,vad_filter=False)
            records.append(dict(sentence=item['sentenceId'],text=''.join(s.text for s in segments)))
        del model
    original=json.loads((root/'lip-sync/lip-sync-review.json').read_text())
    starts=secondary_starts(original)
    windows=[]
    if starts:
        windows=evaluate_final_lips(video,root/'secondary-sync',avatar_region=avatar_rect,review_starts=starts)['windows']
    return {'records':records},{'origin':0.,'windows':windows}


def secondary_starts(original):
    # Only windows used by the existing three-window decision can affect its outcome.
    candidates=[w['start'] for w in original['windows'] if w.get('severity') in ('P0','P1')]
    count=max(0,int((original['durationSeconds']-2.5)//5))
    return [2.5+5*i for i in range(count) if any(abs(2.5+5*i-t)<2.51 for t in candidates)]


def page_dictation(audio,rate,manifest,alerts):
    from faster_whisper import WhisperModel
    import os
    affected={z['metrics']['sentenceId'] for z in alerts if z['code']=='speech_misreading'}
    page_ids={s['pageId'] for s in manifest['sentences'] if s['sentence_id'] in affected}
    if not page_ids:return []
    model=WhisperModel(os.environ['SMARTCOURSE_ASR_MODEL'],device='cpu',compute_type='int8',cpu_threads=6)
    words=[]
    for p in manifest['pages']:
        if p['pageId'] not in page_ids:continue
        a=p['start'];b=p['end']
        segments,_=model.transcribe(audio[round(a*rate):round(b*rate)],language=manifest.get('asrLanguage','zh'),
            word_timestamps=True,beam_size=5,vad_filter=False,condition_on_previous_text=False)
        words.extend(dict(text=w.word,start=a+w.start,end=a+w.end) for s in segments for w in s.words or [])
    return words
