"""CosyVoice 3 adapter using explicit per-task reference audio."""
from __future__ import annotations

import os
import sys
import re
import json
import uuid
import unicodedata
from pathlib import Path


MATH_WORDS = {
    'de': ['gleich', 'plus', 'minus', 'mal', 'geteilt durch', 'Klammer auf', 'Klammer zu'],
    'en': ['equals', 'plus', 'minus', 'times', 'divided by', 'open parenthesis', 'close parenthesis'],
    'fr': ['égale', 'plus', 'moins', 'fois', 'divisé par', 'parenthèse ouvrante', 'parenthèse fermante'],
    'ja': ['イコール', 'プラス', 'マイナス', 'かける', '割る', 'かっこ', 'かっことじ'],
    'ko': ['같다', '더하기', '빼기', '곱하기', '나누기', '괄호 열기', '괄호 닫기'],
    'zh': ['等于', '加', '减', '乘以', '除以', '左括号', '右括号'],
    'ru': ['равно', 'плюс', 'минус', 'умножить на', 'разделить на', 'открывающая скобка', 'закрывающая скобка'],
    'es': ['igual a', 'más', 'menos', 'por', 'dividido entre', 'abre paréntesis', 'cierra paréntesis'],
}

LANGUAGE_INSTRUCTIONS = {
    'zh': 'You are a helpful assistant. 请使用自然、清晰、适合高校课堂的普通话讲解，语速稳定，句末适当停顿。<|endofprompt|>',
    'ja': 'You are a helpful assistant. 请用日语表达。<|endofprompt|>',
    'ko': 'You are a helpful assistant. 请用韩语表达。<|endofprompt|>',
}
CJK_MATH_LETTER_POLICY='ascii_math_identifier_spacing_and_explicit_y_hat_name_v2'


def prepare_spoken_text(text, language):
    text = unicodedata.normalize('NFKC', text)
    words = dict(zip(['=', '+', '-', '*', '/', '(', ')'], MATH_WORDS[language]))
    # Expand operators on formula lines only; preserve hyphens in ordinary words.
    return '\n'.join(''.join(' '+words[c]+' ' if c in words else c for c in line)
                     if '=' in line else line for line in text.splitlines())


def speech_chunks(text, maximum=180):
    """Bound utterance length without dropping sentences or paragraph endings."""
    sentences = re.split(r'(?<=[。！？!?;；\n])|(?<=[.!?])\s+', text)
    result = []
    for sentence in sentences:
        remaining = sentence.strip()
        while len(remaining) > maximum:
            phrase = remaining.rfind('、', maximum//2, maximum+1)
            boundary = phrase+1 if phrase >= 0 else remaining.rfind(' ', 0, maximum+1)
            if boundary <= 0:
                boundary = maximum
            part = remaining[:boundary].strip()
            remaining = remaining[boundary:].strip()
            # Keep closing punctuation with the preceding phrase before synthesis.
            while remaining and remaining[0] in '、，,。.!?！？；;：:':
                part += remaining[0]
                remaining = remaining[1:].lstrip()
            result.append(part)
        if remaining:
            result.append(remaining)
    return result


def pause_seconds_for_utterance(text: str, language: str) -> float:
    """Use punctuation-aware pauses for CJK speech; keep legacy English timing stable."""
    if language not in {'zh', 'ja', 'ko'}:
        return 0.12
    value = text.strip()
    if value.endswith(('。', '！', '？', '!', '?', '\n')):
        return 0.18
    if value.endswith(('；', ';')):
        return 0.14
    if value.endswith(('，', '、', ',', '：', ':')):
        return 0.08
    return 0.1


def normalize_language(language):
    if not isinstance(language, str):
        raise ValueError("目标语言格式无效")
    code = language.replace("_", "-").split("-")[0].lower()
    if code not in {"zh", "en", "ja", "ko", "de", "fr", "ru", "es"}:
        raise ValueError("未配置该目标语言")
    return code


def pronunciation_text(text, language, lexicon=None, context=None):
    from app.pronunciation_lexicon import compile_utterance_tracks
    tracks = compile_utterance_tracks(text, language, lexicon, context)
    spoken_text = prepare_spoken_text(tracks['ttsInputText'], language)
    if language == 'zh':
        pieces=re.split(r'(\[[^\]]+\])',spoken_text)
        spoken_text=''.join(piece if i%2 else re.sub(r'(?<![A-Za-z0-9_])([xXyYfF])(?![A-Za-z0-9_])',
                             lambda match: ' '+match.group()+' ',piece) for i,piece in enumerate(pieces))
        spoken_text = re.sub(r'(?i)\bM[-–]P\b', 'M P', spoken_text)
        spoken_text = re.sub(r'(?i)\bAND(?!\s*门)\b', 'AND 门', spoken_text)
    if language == 'ja':
        import fugashi
        import pykakasi
        letter_names = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ',
            ['エー','ビー','シー','ディー','イー','エフ','ジー','エイチ','アイ','ジェー','ケー','エル','エム',
             'エヌ','オー','ピー','キュー','アール','エス','ティー','ユー','ブイ','ダブリュー','エックス','ワイ','ゼット']))
        spoken_text = re.sub(r'(?<![A-Za-z])[A-Z](?:[- ]?[A-Z]){0,4}(?![A-Za-z])',
                             lambda match: ' '.join(letter_names[c] for c in match.group() if c in letter_names), spoken_text)
        tagger, converter = fugashi.Tagger(), pykakasi.kakasi()
        lines = []
        for line in spoken_text.splitlines():
            pronunciations = []
            for word in tagger(line):
                pronunciation = getattr(word.feature, 'pron', None)
                if not pronunciation or pronunciation == '*':
                    pronunciation = ''.join(part['kana'] for part in converter.convert(word.surface))
                pronunciations.append(pronunciation)
            lines.append(' '.join(pronunciations))
        spoken_text = '\n'.join(lines)
    return spoken_text


class CosyVoiceEngine:
    def __init__(self):
        self._model = None
        self._remote_session = None
        self._local_session = None
        self._speaker_keys = {}
        self._speaker_reference = None
        self._conversion_reference = None
        self._conversion_conditioning = None

    def close(self):
        if self._local_session is not None:
            self._local_session.close()
            self._local_session = None
        if self._remote_session is not None:
            self._remote_session.close()
            self._remote_session = None
        if self._model is not None:
            self._model = None
            self._speaker_keys.clear()
            self._speaker_reference = None
            self._conversion_reference = None
            self._conversion_conditioning = None
            import gc
            gc.collect()
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def _load(self):
        if self._model is not None:
            return
        root = Path(os.environ["SMARTCOURSE_COSYVOICE_ROOT"]).resolve()
        model_dir = Path(os.environ["SMARTCOURSE_COSYVOICE_MODEL"]).resolve()
        if not (model_dir / "cosyvoice3.yaml").is_file():
            raise RuntimeError("未配置有效的 CosyVoice 3 模型目录")
        sys.path.insert(0, str(root))
        sys.path.insert(0, str(root / "third_party" / "Matcha-TTS"))
        import transformers
        if transformers.__version__ != '4.51.3':
            raise RuntimeError('CosyVoice3 requires its dedicated transformers 4.51.3 environment; '
                               'loaded '+transformers.__version__)
        from cosyvoice.cli.cosyvoice import AutoModel
        self._model = AutoModel(model_dir=str(model_dir))
        tokenizer = self._model.frontend.speech_tokenizer_session
        if tokenizer.get_providers() == ['CPUExecutionProvider']:
            import onnxruntime as ort
            options = tokenizer.get_session_options()
            options.intra_op_num_threads = int(os.environ.get('SMARTCOURSE_COSYVOICE_TOKENIZER_THREADS', '4'))
            self._model.frontend.speech_tokenizer_session = ort.InferenceSession(
                tokenizer._model_path, sess_options=options, providers=['CPUExecutionProvider'])

    def convert_voice(self, guide_path, timing_path, speaker_prompt, output_path):
        """Convert complete guide spans while respecting the 30-second tokenizer limit."""
        import numpy as np
        import soundfile as sf
        self._load()
        reference_bytes = Path(speaker_prompt).read_bytes()
        if reference_bytes != self._conversion_reference:
            self._conversion_reference = reference_bytes
            self._conversion_conditioning = None
        source, source_rate = sf.read(str(guide_path), dtype='float32')
        metadata = json.loads(Path(timing_path).read_text())
        sentences = metadata['sentences']
        groups = []
        for sentence in sentences:
            if sentence['end'] - sentence['start'] > 29:
                raise ValueError('日语单句超过声音转换支持的长度')
            if not groups or sentence['end'] - groups[-1][0]['start'] > 27:
                groups.append([])
            groups[-1].append(sentence)
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        work = destination.parent / (destination.stem + '-guide-spans')
        work.mkdir(exist_ok=True)
        parts, timings, cursor, prior_end = [], [], 0, 0.0
        reference_computations, reference_cache_uses = 0, 0
        sample_rate = self._model.sample_rate
        for index, group in enumerate(groups):
            start, end = group[0]['start'], group[-1]['end']
            guide = work / (str(index) + '.wav')
            sf.write(guide, source[round(start*source_rate):round(end*source_rate)], source_rate)
            converted = []
            if self._conversion_conditioning is None:
                reference_computations += 1
                model_input = self._model.frontend.frontend_vc(str(guide),str(speaker_prompt),sample_rate)
                self._conversion_conditioning = {key:value for key,value in model_input.items()
                    if key not in {'source_speech_token','source_speech_token_len'}}
            else:
                reference_cache_uses += 1
                tokens,length = self._model.frontend._extract_speech_token(str(guide))
                model_input = {**self._conversion_conditioning,'source_speech_token':tokens,'source_speech_token_len':length}
            for result in self._model.model.tts(**model_input,stream=False,speed=1.0):
                converted.append(result['tts_speech'].detach().cpu().numpy().reshape(-1))
            if not converted:
                raise RuntimeError('日语声音转换未返回完整语音')
            if parts:
                pause = np.zeros(round((start-prior_end)*sample_rate), dtype=np.float32)
                parts.append(pause); cursor += len(pause)
            first, count = cursor, sum(len(part) for part in converted)
            scale = (count/sample_rate)/(end-start)
            for sentence in group:
                begin = first/sample_rate + (sentence['start']-start)*scale
                finish = first/sample_rate + (sentence['end']-start)*scale
                timings.append({'text':sentence['text'],'start':begin,'end':finish,
                    'startSample':round(begin*sample_rate),'endSample':round(finish*sample_rate)})
            parts.extend(converted); cursor += count; prior_end = end
        if not parts:
            raise ValueError('日语读音文件没有有效语句')
        audio = np.concatenate(parts)
        if not np.isfinite(audio).all() or np.max(np.abs(audio)) < .001:
            raise RuntimeError('日语声音转换产生了无效音频')
        sf.write(destination, audio, sample_rate, subtype='PCM_16')
        destination.with_suffix('.timing.json').write_text(json.dumps({
            'source':'japanese_phoneme_guide_cosyvoice3_voice_conversion',
            'inputText':metadata['inputText'],'sampleRate':sample_rate,'totalSamples':len(audio),
            'sentences':timings,'guideGenerationSeconds':metadata.get('generationSeconds'),
            'conversionGroups':len(groups),'referenceFeatureComputations':reference_computations,
            'referenceCacheUses':reference_cache_uses},ensure_ascii=False,indent=2))
        return len(audio)/sample_rate

    def synthesize(self, text: str, speaker_prompt: str, output_path: str, language: str = "en", _check_pacing: bool = True, *, lexicon=None, context=None) -> float:
        language = normalize_language(language)
        from app.pronunciation_lexicon import compile_utterance_tracks
        if lexicon is None:
            for ancestor in Path(output_path).resolve().parents:
                lexicon_path=ancestor/'pronunciation-lexicon.json'
                if lexicon_path.is_file():
                    lexicon=json.loads(lexicon_path.read_text())
                    context={**{'sentenceId':Path(output_path).stem,'lessonId':Path(output_path).stem.split('-P')[0]},**(context or {})}
                    break
        tracks=compile_utterance_tracks(text,language,lexicon,context)
        track_path=Path(output_path).with_suffix('.utterance-tracks.json')
        track_path.parent.mkdir(parents=True,exist_ok=True)
        tracks['ttsInputText']=pronunciation_text(text,language,lexicon,context)
        track_path.write_text(json.dumps(tracks,ensure_ascii=False,indent=2))
        per_sentence=Path(output_path).parent/Path(output_path).stem/'utterance-tracks.json'
        per_sentence.parent.mkdir(parents=True,exist_ok=True)
        per_sentence.write_text(json.dumps(tracks,ensure_ascii=False,indent=2))
        if lexicon is not None and (os.environ.get('SMARTCOURSE_REMOTE_MEDIA')=='1' or os.environ.get('SMARTCOURSE_COSYVOICE_EXECUTION')=='cpu_process'):
            raise RuntimeError('Pronunciation controls use the native configured pronunciation worker; this legacy transport has no lexicon contract')
        reference = Path(speaker_prompt)
        if not reference.is_file():
            raise ValueError("当前任务缺少有效参考音频")
        if not text.strip():
            raise ValueError("待合成文本为空")
        if os.environ.get("SMARTCOURSE_REMOTE_MEDIA") == "1":
            from app.remote_speech import RemoteSpeechSession
            if self._remote_session is None:
                self._remote_session = RemoteSpeechSession(speaker_prompt)
            if self._remote_session.reference_bytes != reference.read_bytes():
                raise ValueError('参考声音在执行期间发生变化，请重新启动当前阶段')
            return self._remote_session.synthesize(text, output_path, language)
        from app.local_speech import LocalSpeechSession, needs_cpu_speech
        if self._local_session is not None or needs_cpu_speech():
            if lexicon is not None:
                raise RuntimeError('The legacy CPU speech transport has no lexicon contract; use the configured native pronunciation worker')
            if self._local_session is None:
                self._local_session = LocalSpeechSession(reference)
            return self._local_session.synthesize(text, output_path, language)
        import soundfile as sf
        import numpy as np
        samples, rate = sf.read(str(reference), always_2d=True)
        if len(samples) / rate < 3 or not np.isfinite(samples).all():
            raise ValueError("参考音频须为至少 3 秒的有效语音")
        if float(np.max(np.abs(samples))) < 0.001:
            raise ValueError("参考音频没有可用声音")
        self._load()
        content=reference.read_bytes()
        if content!=self._speaker_reference:
            for key in self._speaker_keys.values():
                self._model.frontend.spk2info.pop(key,None)
            self._speaker_keys.clear()
            self._speaker_reference=content
        speaker_options={}
        if hasattr(self._model,'add_zero_shot_spk'):
            mode=language if language in LANGUAGE_INSTRUCTIONS else 'cross'
            if mode not in self._speaker_keys:
                key=uuid.uuid4().hex
                prompt=LANGUAGE_INSTRUCTIONS.get(mode, '')
                self._model.add_zero_shot_spk(prompt,str(reference),key)
                self._speaker_keys[mode]=key
            speaker_options={'zero_shot_spk_id':self._speaker_keys[mode]}
        chunks, timings = [], []
        actual_input_utterances=[]
        cursor = 0
        sample_rate = self._model.sample_rate
        for source_unit in speech_chunks(text, 100000):
            first_sample = None
            spoken_text = pronunciation_text(source_unit, language, lexicon, context)
            for utterance in speech_chunks(spoken_text, 120 if language in {'ja','ko','zh'} else 180):
                actual_input_utterances.append(utterance)
                outputs = []
                if language in LANGUAGE_INSTRUCTIONS:
                    stream = self._model.inference_instruct2(
                        utterance, LANGUAGE_INSTRUCTIONS[language],
                        str(reference), stream=False, text_frontend=False,
                        speed=float(os.environ.get('SMARTCOURSE_COSYVOICE_SPEED','1.0')), **speaker_options)
                else:
                    stream = self._model.inference_cross_lingual(
                        "You are a helpful assistant.<|endofprompt|>" + utterance,
                        str(reference), stream=False, text_frontend=False,
                        speed=float(os.environ.get('SMARTCOURSE_COSYVOICE_SPEED','1.0')), **speaker_options)
                for output in stream:
                    outputs.append(output["tts_speech"].detach().cpu().numpy().reshape(-1))
                if not outputs:
                    raise RuntimeError("CosyVoice 3 未返回当前语句的音频")
                if chunks:
                    pause = np.zeros(round(sample_rate * pause_seconds_for_utterance(utterance, language)), dtype=np.float32)
                    chunks.append(pause)
                    cursor += len(pause)
                if first_sample is None:
                    first_sample = cursor
                chunks.extend(outputs)
                cursor += sum(len(part) for part in outputs)
            if first_sample is not None:
                timings.append({'text':source_unit,'startSample':first_sample,'endSample':cursor,
                                'start':first_sample/sample_rate,'end':cursor/sample_rate})
        if not chunks:
            raise RuntimeError("CosyVoice 3 未返回语音")
        speech = np.concatenate(chunks)
        if not len(speech) or not np.isfinite(speech).all() or np.max(np.abs(speech)) < 0.001:
            raise RuntimeError("CosyVoice 3 返回的语音无效或静音")
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(destination), speech, self._model.sample_rate, subtype="PCM_16")
        destination.with_suffix('.timing.json').write_text(json.dumps({
            'source':'cosyvoice3_generated_pcm','inputText':text,'sampleRate':sample_rate,
            'actualTtsInputUtterances':actual_input_utterances,
            'actualChineseMathLetterPolicyVersion':CJK_MATH_LETTER_POLICY if language=='zh'else None,
            'actualChineseMathLetterPolicy':('Expand exact ŷ as 带帽号的 y and separate standalone x/y/f identifiers; canonical inputText stays unchanged and actual submitted utterances retain this explicit version.'if language=='zh'else None),
            'totalSamples':len(speech),'sentences':timings},ensure_ascii=False,indent=2))
        if _check_pacing and language == 'en':
            self.stabilize_file(destination, reference, language)
            return sf.info(str(destination)).duration
        return len(speech) / self._model.sample_rate

    def stabilize_file(self, audio_path, speaker_prompt, language='en'):
        import soundfile as sf
        from app.speech_pacing import stabilize_pcm
        audio_path=Path(audio_path);timing_path=audio_path.with_suffix('.timing.json')
        metadata=json.loads(timing_path.read_text());audio,sample_rate=sf.read(str(audio_path),dtype='float32')
        if sample_rate!=metadata['sampleRate'] or audio.ndim!=1:
            raise ValueError('语速检查要求与采样记录一致的单声道音频')
        retries=audio_path.parent/'pacing-retries'/audio_path.stem/uuid.uuid4().hex
        def regenerate(text):
            retries.mkdir(parents=True,exist_ok=True)
            target=retries/(uuid.uuid4().hex+'.wav')
            self.synthesize(text,str(speaker_prompt),str(target),language,_check_pacing=False)
            data,rate=sf.read(str(target),dtype='float32')
            if rate!=sample_rate:raise ValueError('重新生成语句的采样率发生变化')
            return data
        corrected,sentences,report=stabilize_pcm(audio,sample_rate,metadata['sentences'],language,regenerate)
        metadata.update(sentences=sentences,pacingReview=report)
        if report['repairs']:
            metadata['totalSamples']=sentences[-1]['endSample']
            sf.write(str(audio_path),corrected,sample_rate,subtype='PCM_16')
        timing_path.write_text(json.dumps(metadata,ensure_ascii=False,indent=2))
        return report
