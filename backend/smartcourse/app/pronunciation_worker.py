"""Native CosyVoice 3 synthesis and independent faster-whisper transcription."""
import argparse,json,os,time,gc,functools
from pathlib import Path
from .compute_lease import pronunciation_compute_lease
from .pronunciation_lexicon import compile_utterance_tracks
from .mooc_spoken import verify_pronunciation_asr


def run_batch(request):
    import wetext.wetext as wetext_module
    from modelscope.hub.snapshot_download import snapshot_download
    wetext_module.snapshot_download=functools.partial(snapshot_download,cache_dir=os.environ['MODELSCOPE_CACHE'],local_files_only=True)
    from agents.cosyvoice_engine import CosyVoiceEngine
    runtime=Path(os.environ['SMARTCOURSE_M1_RUNTIME'])
    device=os.environ['SMARTCOURSE_PRONUNCIATION_DEVICE']
    records=[];started=time.monotonic()
    mode=request.get('mode','synthesize_and_asr')
    if mode not in {'synthesize_and_asr','asr_only'}:raise ValueError('Unknown native speech worker mode')
    with pronunciation_compute_lease(runtime,device):
        if mode=='synthesize_and_asr':
            engine=CosyVoiceEngine()
            try:
                engine._load()
                if engine._model.frontend.text_frontend not in {'wetext','ttsfrd'}:
                    raise RuntimeError('The configured real text frontend did not initialize from persistent local resources')
                for item in request['utterances']:
                    path=Path(item['output']);path.parent.mkdir(parents=True,exist_ok=True)
                    clock=time.monotonic()
                    duration=engine.synthesize(item['text'],request['reference'],str(path),item['language'],
                        _check_pacing=False,lexicon=item.get('lexicon',{'entries':[]}),context=item.get('context',{}))
                    tracks=json.loads(path.with_suffix('.utterance-tracks.json').read_text())
                    records.append({'id':item['id'],'audio':str(path),'durationSec':duration,'synthesisSeconds':time.monotonic()-clock,
                                    'tracks':tracks,'engine':'CosyVoice3','device':device,
                                    'nativeSynthesisSpeed':float(os.environ.get('SMARTCOURSE_COSYVOICE_SPEED','1.0'))})
            finally:engine.close();del engine;gc.collect()
        else:
            import soundfile as sf
            for item in request['utterances']:
                path=Path(item['output']);path.parent.mkdir(parents=True,exist_ok=True)
                records.append({'id':item['id'],'audio':str(path),'durationSec':sf.info(path).duration,
                    'tracks':compile_utterance_tracks(item['text'],item['language'],item.get('lexicon'),item.get('context')),
                    'engine':'asr_only_of_actual_pcm','device':device})
        from faster_whisper import WhisperModel
        model=WhisperModel(os.environ['SMARTCOURSE_ASR_MODEL'],device=device,compute_type='int8' if device=='cpu' else 'float16',cpu_threads=8,num_workers=1)
        try:
            for item,row in zip(request['utterances'],records):
                clock=time.monotonic()
                segments,info=model.transcribe(row['audio'],language=None,beam_size=5,word_timestamps=True,vad_filter=False)
                words=[];texts=[]
                for segment in segments:
                    texts.append(segment.text)
                    words.extend({'text':w.word,'start':w.start,'end':w.end,'probability':w.probability} for w in segment.words or [])
                row.update(asrText=''.join(texts),asrWords=words,asrModel=os.environ['SMARTCOURSE_ASR_MODEL'],asrSeconds=time.monotonic()-clock,
                           language=info.language,languageProbability=info.language_probability,languageMode='auto_detected_from_actual_audio')
                row['verification']=verify_pronunciation_asr(row['asrText'],row['tracks']['asrVerificationSpec'])
                Path(row['audio']).with_suffix('.asr.json').write_text(json.dumps(row,ensure_ascii=False,indent=2))
        finally:del model;gc.collect()
    return {'records':records,'totalSeconds':time.monotonic()-started,'reference':request['reference'],'device':device}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--request',required=True);parser.add_argument('--result',required=True)
    args=parser.parse_args();value=run_batch(json.loads(Path(args.request).read_text()))
    Path(args.result).write_text(json.dumps(value,ensure_ascii=False,indent=2))
