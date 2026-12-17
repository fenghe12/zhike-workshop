"""Map real recognized words to the complete jointly planned spoken text."""
from __future__ import annotations

import json
import math
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

from .mooc_manim import write_json
from .mooc_spoken import canonical_spoken,canonical_asr_projection,verify_pronunciation_asr


def normalized(text):
    return canonical_spoken(text)['text']


def _explicit_sentence_notation_spoken(page, audio, record, actual_text, raw_owners, source_file):
    """Normalize one actual P6S03 name span, bound to its real new PCM and ASR."""
    import wave
    packet_path=Path(source_file).resolve();packet=json.loads(packet_path.read_text())
    if packet.get('protocol')!='actual-explicit-P6S03-notation-scope-v1':
        raise ValueError('Unknown explicit mathematical notation source schema.')
    versions=packet['actualSourceFileVersions']
    def stamp(path):
        path=Path(path).resolve();stat=path.stat()
        return {'path':str(path),'bytes':stat.st_size,'modifiedNs':stat.st_mtime_ns}
    def bound(path):
        path=Path(path).resolve()
        if versions.get(str(path))!=stamp(path):raise ValueError('An explicit notation source is missing or changed: '+str(path))
        return path
    def read(path):return json.loads(bound(path).read_text())
    def pcm(path):
        with wave.open(str(bound(path)))as value:
            if (value.getnchannels(),value.getsampwidth(),value.getframerate())!=(1,2,24000):
                raise ValueError('Explicit notation requires actual 24kHz mono PCM16.')
            return value.readframes(value.getnframes())
    for path in versions:bound(path)
    measurement=read(packet['actualCandidateMeasurement'])
    request=read(measurement['actualInputRecord'])
    if measurement['actualMechanicalChecks']!={key:True for key in ['coverageAtLeast095','precisionAtLeast095',
        'exactNumericOrder','exactSymbolOrder','actualNotationNameRecognized','normalSpeechRate','actualChineseDetected']}:
        raise ValueError('The real complete-sentence pronunciation candidate has unresolved measured findings.')
    if (measurement['actualSentenceId']!='L01-P06-S03'or
        request.get('actualSentenceId')!='L01-P06-S03'or page['page_id']!=6 or
        request.get('actualPronunciationPolicyVersion')!='ascii_math_identifier_spacing_and_explicit_y_hat_name_v2'or
        request.get('actualMathematicalNotationNormalizationPolicy')!='explicit_y_hat_name_v2'):
        raise ValueError('The explicit notation policy is limited to this actual new P6S03 source.')
    sentence=next(s for s in page['sentences']if s['id']==request['actualSentenceId'])
    if sentence['text']!=request['actualCanonicalText']or measurement['actualCanonicalText']!=sentence['text']:
        raise ValueError('The unchanged canonical sentence differs from its real synthesis request.')
    audio=Path(audio).resolve();task_root=next((p for p in audio.parents if p.name==request['actualTaskId']and p.parent.name=='tasks'),None)
    if task_root is None:raise ValueError('The new page audio does not belong to the actual current task.')
    if not packet_path.is_relative_to(task_root):raise ValueError('The explicit page notation source must be owned by the current task.')
    role=read(task_root/'s1/mooc/qualified-component-revision/actual-complete-source-role-binding.json')
    joint=read(task_root/'s1/mooc/joint-plan.json')
    current=next(p for p in joint['pages']if p['page_id']==6)
    if (role['currentTaskId']!=request['actualTaskId']or role['actualOperationId']!=request['actualOperationId']or
        [(s['id'],s['text'])for s in page['sentences']]!=[(s['id'],s['text'])for s in current['sentences']]):
        raise ValueError('The notation source differs from the live owner operation or canonical page.')
    for path,version in request['actualSourceFileVersions'].items():
        if versions.get(path)!=version:raise ValueError('A real candidate call dependency is absent or differs.')
    for key in ['actualWave','actualTiming','actualRawRecord']:
        value=measurement[key]
        if stamp(bound(value['path']))!=value:raise ValueError('The new complete-sentence candidate version differs.')
    timing=read(measurement['actualTiming']['path']);independent=read(measurement['actualRawRecord']['path'])
    sentence_pcm=pcm(measurement['actualWave']['path'])
    wave_version=measurement['actualWave']
    if (timing['inputText']!=sentence['text']or
        timing['actualChineseMathLetterPolicyVersion']!=request['actualPronunciationPolicyVersion']or
        Path(independent['audio']).resolve()!=Path(measurement['actualWave']['path']).resolve()or
        independent['method']!='faster_whisper_actual_word_timestamps'or
        independent['audioVersion']!={k:wave_version[k]for k in ['bytes','modifiedNs']}or
        independent['language']!='zh'or independent['languageMode']!='auto_detected_from_actual_audio'or
        isinstance(independent['languageProbability'],bool)or not isinstance(independent['languageProbability'],(int,float))or
        not math.isfinite(independent['languageProbability']) or independent['languageProbability'] < 0.8 or
        independent['transcriptionOptions']!=record['transcriptionOptions']or record['transcriptionOptions']!=request['actualTranscriptionOptions']):
        raise ValueError('The actual TTS alias, complete sentence ASR and current page ASR are not paired.')
    submitted=canonical_spoken(''.join(timing['actualTtsInputUtterances']),mathematical_notation_names=True)
    independently_recognized=canonical_spoken(''.join(w['text']for w in independent['words']),mathematical_notation_names=True)
    if (submitted['text']!=canonical_spoken(sentence['text'])['text']or
        not submitted['mathematicalNotationAliasMatches']or not independently_recognized['mathematicalNotationAliasMatches']):
        raise ValueError('The explicit notation name is absent from the real model submission or complete-sentence ASR.')
    if (bound(packet['actualPageWave'])!=audio or
        bound(packet['actualPageWordRecord'])!=audio.with_suffix('.words.json')or
        read(packet['actualPageWordRecord'])!=record):
        raise ValueError('The scoped notation record belongs to another page WAV or raw ASR.')
    page_timing=read(packet['actualPageTiming']);row=next(r for r in page_timing['sentences']if r['id']==sentence['id'])
    a,b=row['startSample'],row['endSample'];page_pcm=pcm(audio)
    if (any(isinstance(v,bool)or not isinstance(v,int)for v in[a,b])or not 0<=a<b<=len(page_pcm)//2 or
        page_pcm[a*2:b*2]!=sentence_pcm or row['text']!=sentence['text']or
        page_timing['inputText']!=current['script_text']or page_timing['totalSamples']!=len(page_pcm)//2):
        raise ValueError('The actual new sentence PCM is not the declared unchanged-text page interval.')
    left,right=packet['actualNotationRawCharacterRange']
    if any(isinstance(v,bool)or not isinstance(v,int)for v in[left,right])or not 0<=left<right<=len(actual_text):
        raise ValueError('The actual raw notation character range is invalid.')
    if left and actual_text[left-1]=='不':raise ValueError('An explicit negative notation name cannot be mapped to ŷ.')
    alias=canonical_spoken(actual_text[left:right],mathematical_notation_names=True)
    if (alias['text']!='ŷ'or len(alias['mathematicalNotationAliasMatches'])!=1 or
        alias['ranges']!=[(0,right-left)]):raise ValueError('The exact current raw span is not an explicit positive notation name.')
    first,last=raw_owners[left],raw_owners[right-1]
    if record['words'][first]['start']<a/24000 or record['words'][last]['end']>b/24000:
        raise ValueError('The explicit raw name is outside the real new sentence PCM interval; retain the measured times.')
    transformed=actual_text[:left]+'ŷ'+actual_text[right:]
    origins=[(i,i+1)for i in range(left)]+[(left,right)]+[(i,i+1)for i in range(right,len(actual_text))]
    normalized=canonical_spoken(transformed)
    def original_range(a,b):return origins[a][0],origins[b-1][1]
    result={'text':normalized['text'],'ranges':[original_range(a,b)for a,b in normalized['ranges']],
        'numbers':[{**n,'start':original_range(n['start'],n['end'])[0],'end':original_range(n['start'],n['end'])[1],
            'original':actual_text[slice(*original_range(n['start'],n['end']))]}for n in normalized['numbers']]}
    literal=canonical_spoken(actual_text)
    if result['numbers']!=literal['numbers']:raise ValueError('The explicit notation mapping changed a numeric source span.')
    return result,{'actualSourceRecord':str(packet_path),'actualSourceRecordVersion':stamp(packet_path),
        'actualSentenceId':sentence['id'],'actualPolicyVersion':'explicit_y_hat_name_v2',
        'actualRawCharacterRange':[left,right],'actualRawWordRange':[first,last],
        'actualRawTextUnchanged':actual_text,'actualLiteralCanonicalText':literal['text'],
        'actualOnlyThisRawNameSpanMapped':True,'actualSourceFileVersions':versions}


def measured_word_alignment(page, audio, duration, *, explicit_notation_source=None):
    path=Path(audio).with_suffix('.words.json')
    if not path.is_file():raise ValueError('缺少从本页真实配音识别的词级时间，句级字幕不能替代。')
    record=json.loads(path.read_text())
    if record.get('method')=='m1_local_pronunciation_pcm_projection':
        from .pronunciation_projection import validate_sentence_projection
        validate_sentence_projection(record,audio)
    if record.get('actualNotationProjection')is not None:
        from .mooc_p6_pronunciation_revision import validate_assembled_projection
        declared=validate_assembled_projection(record,audio)
        if explicit_notation_source is not None and Path(explicit_notation_source).resolve()!=declared:
            raise ValueError('The explicit caller and actual same-PCM notation projection declare different source records.')
        explicit_notation_source=declared
    selected_policy_record=record.get('method')=='independent actual full-page turbo ASR under the fixed per-page policy'
    if selected_policy_record:
        from .selected_media import selected_speech_paths
        audio_path=Path(audio).resolve()
        paths=selected_speech_paths(audio_path.parents[4],audio_path.parents[2].name)
        selected=json.loads(paths['selection'].read_text())
        timeline=json.loads(paths['timeline'].read_text())
        row=next((p for p in timeline['pages'] if Path(p['wav_path']).resolve()==audio_path),None)
        audits=[json.loads(Path(p).read_text()) for p in selected['audioIndependentChecks']]
        accepted=next((v for v in audits if v.get('actualReviewerAgent')=='/root' and
            v.get('voiceSubcheckAcceptance')=='passed' and not v.get('issues') and
            Path(v.get('mediaVersion','')).resolve()==paths['directory'] and
            v.get('rawAsrExcerptsDirectlyMatchActualWordSubsequences') is True and
            v.get('exactSentencePageFullPcmConcatenation') is True),None)
        if (row is None or abs(float(row['duration'])-duration)>1e-6 or accepted is None or
            path.parent!=paths['directory']/'segments' or record.get('rawAudioUnmodified') is not True or
            not Path(record.get('fixedAsrPolicy','')).is_file()):
            raise ValueError('新ASR协议必须对应同一显式选用语音、原始页音频及真实独立审查，不能更换来源。')
    elif record.get('method')=='actual_pcm_bound_single_sentence_asr_projection':
        from .mooc_actual_quality_recovery import validate_actual_word_projection
        validate_actual_word_projection(record,audio)
    else:
        if record.get('method') not in {'whisper_actual_word_timestamps','faster_whisper_actual_word_timestamps','m1_local_pronunciation_pcm_projection'}:
            raise ValueError('词级时间来源必须是实际音频识别。')
        if Path(record.get('audio','')).resolve()!=Path(audio).resolve():raise ValueError('词级识别记录属于其他音频。')
    validated_version=False
    if record.get('audioVersion') is not None:
        stat=Path(audio).stat();actual_version={'bytes':stat.st_size,'modifiedNs':stat.st_mtime_ns}
        if record['audioVersion']!=actual_version:raise ValueError('实际音频在词级识别后发生变化，需要重新识别当前版本。')
        validated_version=True
    words=record.get('words',[]);actual_text='';raw_owners=[];previous=-1
    for index,word in enumerate(words):
        a,b=word.get('start'),word.get('end')
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in (a,b)) or not 0<=a<b<=duration+.05 or a<previous-.03:
            raise ValueError('真实词级时间无效、重叠过多或超出本页音频。')
        actual_text+=word['text'];raw_owners.extend([index]*len(word['text']));previous=b
    notation_scope=None
    pronunciation_spec=record.get('asrVerificationSpec') or page.get('asrVerificationSpec')
    sidecar=Path(audio).with_suffix('.utterance-tracks.json')
    if pronunciation_spec is None and sidecar.is_file():pronunciation_spec=json.loads(sidecar.read_text()).get('asrVerificationSpec')
    if pronunciation_spec:
        review=verify_pronunciation_asr(actual_text,pronunciation_spec)
        if not review['passed']:raise ValueError('Q10 pronunciation ASR failed: '+str(review))
    if explicit_notation_source is None and pronunciation_spec:
        projected,origin=canonical_asr_projection(actual_text,pronunciation_spec)
        spoken=canonical_spoken(projected)
        spoken['ranges']=[(origin[a][0],origin[b-1][1]) for a,b in spoken['ranges']]
    elif explicit_notation_source is None:spoken=canonical_spoken(actual_text)
    else:spoken,notation_scope=_explicit_sentence_notation_spoken(page,audio,record,actual_text,raw_owners,explicit_notation_source)
    recognized=spoken['text'];owners=[];last_owners=[]
    for a,b in spoken['ranges']:
        owners.append(raw_owners[a]);last_owners.append(raw_owners[b-1])
    source_text=''.join(s['text'] for s in page['sentences']);source=canonical_spoken(source_text);expected=source['text']
    if [n['value'] for n in source['numbers']]!=[n['value'] for n in spoken['numbers']]:
        raise ValueError('实际识别语音中的数值、正负号、小数或顺序与讲稿不一致，需要复核实际发音与识别结果。')
    matcher=SequenceMatcher(None,expected,recognized,autojunk=False);positions={}
    for block in matcher.get_matching_blocks():
        positions.update({block.a+i:block.b+i for i in range(block.size)})
    coverage=len(positions)/max(1,len(expected));precision=len(positions)/max(1,len(recognized))
    if coverage<.97 or precision<.95:
        raise ValueError(f'本页真实语音与共同讲稿对应不足：覆盖率 {coverage:.3f}，对应比例 {precision:.3f}；需处理漏读、错读或识别问题。')
    sentence_rows=[];original_offset=0
    for sentence in page['sentences']:
        end_original=original_offset+len(sentence['text'])
        indices=[i for i,(a,b) in enumerate(source['ranges']) if original_offset<=a and b<=end_original]
        matched=[positions[i] for i in indices if i in positions]
        if not matched or len(matched)/max(1,len(indices))<.95:raise ValueError('实际语音没有充分覆盖句子：'+sentence['id'])
        first,last=owners[min(matched)],last_owners[max(matched)]
        sentence_rows.append({'id':sentence['id'],'start':words[first]['start'],'end':words[last]['end'],
            'recognizedText':''.join(w['text'] for w in words[first:last+1]),'firstWord':first,'lastWord':last,'text':sentence['text']})
        original_offset=end_original
    steps=[]
    for action in page.get('actions',[]):
        sentence=next(s for s in page['sentences'] if s['id']==action['sentenceId'])
        before=''.join(s['text'] for s in page['sentences'][:page['sentences'].index(sentence)])
        local=sentence['text'].index(action['triggerText']);start=len(before)+local;end=start+len(action['triggerText'])
        cue_positions=[i for i,(a,b) in enumerate(source['ranges']) if start<=a and b<=end]
        if any(a<start<b or a<end<b for a,b in source['ranges']):raise ValueError('动作定位词句不能从数值或运算词内部开始或结束。')
        mapped=[positions.get(p) for p in cue_positions]
        if not mapped or any(p is None for p in mapped) or mapped!=list(range(mapped[0],mapped[0]+len(mapped))):
            raise ValueError('动作定位词句没有在真实语音中连续识别：'+action['id'])
        word_index=owners[mapped[0]];word=words[word_index]
        is_boundary=mapped[0]==0 or owners[mapped[0]-1]!=word_index
        uncertainty=0 if is_boundary else word['end']-word['start']
        if uncertainty>.3:raise ValueError('动作定位处的实际语音识别粒度不足，需进一步对齐：'+action['id'])
        moment=word['start']
        if steps and moment<=steps[-1]['start']+1/30:raise ValueError('实际语音中的连续动作没有足够时间间隔。')
        if steps:steps[-1]['end']=moment
        steps.append({'id':action['id'],'start':moment,'end':duration,'sentenceId':sentence['id'],
            'cue':action['triggerText'],'actualWordIndex':word_index,'wordBoundary':is_boundary,'uncertaintySeconds':uncertainty})
    result={'duration':duration,'steps':steps,'sentences':sentence_rows,'words':words,'source':record['method'],
        'sourceCharacterWordMap':{str(index):owners[position] for index,position in positions.items()},
        'sourceCharacterWordRanges':{str(index):[owners[position],last_owners[position]] for index,position in positions.items()},
        'sourceCharacterRanges':source['ranges'],'sourceNumbers':source['numbers'],'recognizedNumbers':spoken['numbers'],
        'realSpeechMeasured':True,'coverage':coverage,'recognizedPrecision':precision,'wordRecord':str(path),
        'language':record.get('language'),'languageProbability':record.get('languageProbability'),
        'languageMode':record.get('languageMode'),
        'audioVersionValidated':validated_version,
        'note':'Measured speech alignment; final independent video synchronization still mandatory.'}
    if notation_scope is not None:
        literal=canonical_spoken(actual_text)['text'];raw_matches=sum(b.size for b in SequenceMatcher(None,expected,literal,autojunk=False).get_matching_blocks())
        result['actualExplicitSentenceNotationSource']=notation_scope
        result['actualOriginalLiteralMetrics']={'coverage':raw_matches/max(1,len(expected)),
            'recognizedPrecision':raw_matches/max(1,len(literal)),'actualRawWordsChanged':False}
    return result


def inspect_lecture_speech(task,root,code,timeline):
    from .mooc_acceptance import check_record,read_report
    root=Path(root);narrative=json.loads((root/'s1/mooc/narrative.json').read_text());planned={p['page_id']:p for p in narrative['pages']}
    directory=root/'mooc-checks/speech'/code;directory.mkdir(parents=True,exist_ok=True)
    rows=[];artifacts=[]
    for item in timeline['pages']:
        pid=item['page_id'];page=planned[pid]
        alignment=measured_word_alignment(page,item['wav_path'],float(item['duration']),
            explicit_notation_source=item.get('actualExplicitSentenceNotationSource'))
        if not alignment['audioVersionValidated']:raise ValueError('实际语音的词级识别记录缺少对应的音频版本。')
        if code.split('-')[0]!=str(alignment['language']).split('-')[0]:raise ValueError('真实语音识别语种与本讲目标语种不一致。')
        if alignment['languageMode']!='auto_detected_from_actual_audio':raise ValueError('尚未从实际音频独立识别语种。')
        if alignment['languageProbability'] is not None and alignment['languageProbability']<.8:raise ValueError('实际语音语种识别置信度不足，需要复核。')
        count=sum(c.isalnum() for c in unicodedata.normalize('NFKC',page['script_text']));rate=count/float(item['duration'])
        if code.startswith('zh') and not 2.5<=rate<=6.5:raise ValueError(f'第 {pid} 页实际语速 {rate:.2f} 字/秒，需要修订教学容量或语音生成。')
        output=directory/f'page-{pid:03d}.json';write_json(output,alignment)
        rows.append({'page':pid,'charactersPerSecond':rate,'alignment':str(output),'actions':len(alignment['steps'])})
        artifacts.extend([output,item['wav_path'],alignment['wordRecord']])
    write_json(directory/'speech-review.json',{'pages':rows,'method':'actual_audio_word_alignment_and_full_sentence_coverage'})
    report=read_report(root/'mooc-checks/acceptance.json',task['id'],narrative['revision'])
    report['checks']['Q10']=check_record('Q10','passed',method='actual_audio_word_coverage_language_and_speaking_rate',
        artifacts=artifacts,measurements={'pages':rows,'minimumFullTextCoverage':.97,'minimumRecognizedPrecision':.95})
    write_json(root/'mooc-checks/acceptance.json',report)
    from .mooc_subtitles import write_measured_subtitles
    write_measured_subtitles(root,code,timeline,planned)
    return rows
