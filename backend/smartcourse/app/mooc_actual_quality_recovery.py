"""Explicit reuse of actual failed speech and an independent full-utterance ASR."""
from pathlib import Path
from fractions import Fraction
from difflib import SequenceMatcher
import copy
import json
import math
import shutil
import wave

from .mooc_media import _stamp
from .mooc_manim import write_json
from .mooc_spoken import canonical_spoken

METHOD = 'actual_pcm_bound_single_sentence_asr_projection'


def _read(path):
    return json.loads(Path(path).read_text())


def _same(left, right):
    with Path(left).open('rb') as a, Path(right).open('rb') as b:
        while True:
            x, y = a.read(1048576), b.read(1048576)
            if x != y:
                return False
            if not x:
                return True


def _pcm(path):
    with wave.open(str(path)) as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype()) != (1, 2, 24000, 'NONE'):
            raise ValueError('Actual ASR recovery needs mono PCM16/24kHz.')
        return audio.readframes(audio.getnframes())


def _bound(versions, value):
    path = Path(value['path'] if isinstance(value, dict) else value).resolve()
    expected = versions.get(str(path))
    if expected is None or _stamp(path) != expected or (isinstance(value, dict) and value != expected):
        raise ValueError('A real ASR-recovery source version is absent or changed: ' + str(path))
    return path


def _copy(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if not _same(source, destination) or source.stat().st_mtime_ns != destination.stat().st_mtime_ns:
            raise ValueError('An existing recovery-input copy differs; retain it.')
    else:
        shutil.copy2(source, destination)
    if not _same(source, destination) or source.stat().st_mtime_ns != destination.stat().st_mtime_ns:
        raise ValueError('The real recovery-input copy differs in bytes or ns.')
    return _stamp(destination)


def _sentence_word_spans(page, words):
    """Bind original raw rows to the complete canonical sequence without rewriting."""
    raw = ''.join(word['text'] for word in words)
    owners = [index for index, word in enumerate(words) for _ in word['text']]
    normalized_raw = canonical_spoken(raw)
    first_owners = [owners[a] for a, b in normalized_raw['ranges']]
    last_owners = [owners[b - 1] for a, b in normalized_raw['ranges']]
    full = ''.join(sentence['text'] for sentence in page['sentences'])
    expected = canonical_spoken(full)
    positions = {}
    for block in SequenceMatcher(None, expected['text'], normalized_raw['text'], autojunk=False).get_matching_blocks():
        positions.update({block.a + i: block.b + i for i in range(block.size)})
    rows, offset = [], 0
    for sentence in page['sentences']:
        end = offset + len(sentence['text'])
        indices = [i for i, (a, b) in enumerate(expected['ranges']) if offset <= a and b <= end]
        matched = [positions[i] for i in indices if i in positions]
        if not matched:
            raise ValueError('The actual full-page raw has no sequence correspondence for: ' + sentence['id'])
        rows.append({'id': sentence['id'], 'firstWord': first_owners[min(matched)],
                     'lastWord': last_owners[max(matched)],
                     'literalCoverage': len(matched) / len(indices), 'sourceCanonicalCharacterRange': [offset, end]})
        offset = end
    return rows


def _build_projection(context):
    """Re-read all actual files and reconstruct the one permitted ASR-row projection."""
    request, recovery = context['request'], context['recovery']
    versions = context['actualOriginalSourceFileVersions']
    for name in versions:
        _bound(versions, name)
    failed_file = _bound(versions, recovery['failedRevisionReport'])
    original = Path(context['originalFolder']).resolve()
    if failed_file != original / 'sentence-revision-report.json':
        raise ValueError('The actual failed report differs from the exact original speech folder.')
    report = _read(failed_file)
    if (report['status'] != 'failed' or Path(report['outputDirectory']).resolve() != original
            or report['requestedEdits'] != request['actualSentenceEdits']
            or report['nativeSynthesisSpeed'] != request['actualNativeSpeed']
            or report['newTtsSentenceCalls'] != 1 or report['newPageAsrCalls'] != 1
            or report['actualChangedSentenceIds'] != sorted(row['id'] for row in request['actualSentenceEdits'])
            or report.get('postSynthesisTimeStretch') is not False or report.get('insertedSilenceSamples') != 0):
        raise ValueError('The existing failed report does not match this exact actual one-call revision.')
    base = Path(report['baseDirectory']).resolve()
    if base != Path(request['actualOriginalRawWords']['path']).resolve().parent.parent:
        raise ValueError('The actual failed report changed the original selected before speech directory.')
    page_id = request['page']
    call_file = _bound(versions, Path(context['root']) / 's1/mooc/independent-qc-materialization' /
                       ('page-' + str(page_id).zfill(3)) / 'actual-speech-call-input.json')
    call = _read(call_file)
    if call['actualQualityRequest'] != request or call['actualNativeSpeed'] != request['actualNativeSpeed']:
        raise ValueError('The existing true speech call belongs to another request or native speed.')
    before = call['actualIntermediateMaterialBefore']
    after = call['actualIntermediateMaterialAfter']
    before_page = next(p for p in before['pages'] if p['page_id'] == page_id)
    page = next(p for p in after['pages'] if p['page_id'] == page_id)
    current = _read(_bound(versions, request['actualCurrentAcceptedJoint']))
    accepted_page = next(p for p in current['pages'] if p['page_id'] == page_id)
    fields = ['page_id', 'title', 'purpose', 'visualKind', 'visualDescription', 'visualObjects',
              'claims', 'actions', 'sentences', 'script_text']
    differences = [key for key in set(accepted_page) | set(page) if accepted_page.get(key) != page.get(key)]
    if (any(accepted_page.get(key) != page.get(key) for key in fields)
            or any(key != 'reverseActionLinks' for key in differences)
            or (differences and (accepted_page['actions'] or page['actions']))):
        raise ValueError('The produced speech page differs beyond its declared empty-action metadata history.')
    if [s['id'] for s in before_page['sentences']] != [s['id'] for s in page['sentences']]:
        raise ValueError('The actual unchanged sentence set/order differs.')
    sid = recovery['failedSentenceId']
    sentence = next(s for s in page['sentences'] if s['id'] == sid)
    prior_sentence = next(s for s in before_page['sentences'] if s['id'] == sid)
    if sentence != prior_sentence or sid in report['actualChangedSentenceIds'] or sid not in report['error']:
        raise ValueError('The explicitly measured failed sentence was itself changed or is not the true failed item.')
    page_wave = _bound(versions, original / 'segments' / f'page_{page_id:03d}.wav')
    page_raw = _bound(versions, page_wave.with_suffix('.words.json'))
    timing_file = _bound(versions, page_wave.with_suffix('.timing.json'))
    source_raw, timing = _read(page_raw), _read(timing_file)
    timing_row = next(s for s in timing['sentences'] if s['id'] == sid)
    if timing_row['text'] != sentence['text'] or timing['sampleRate'] != 24000:
        raise ValueError('The actual current sentence PCM timing refers to another full text/rate.')
    current_sentence = _bound(versions, original / 'sentence-audio' / (sid + '.wav'))
    old_sentence = _bound(versions, base / 'sentence-audio' / (sid + '.wav'))
    independent_wave = _bound(versions, recovery['independentWave'])
    independent_raw = _bound(versions, recovery['independentRaw'])
    independent_call = _read(_bound(versions, recovery['independentCallInput']))
    if (not _same(old_sentence, current_sentence) or not _same(current_sentence, independent_wave)
            or old_sentence.stat().st_mtime_ns != current_sentence.stat().st_mtime_ns
            or current_sentence.stat().st_mtime_ns != independent_wave.stat().st_mtime_ns
            or independent_call['actualOriginalSourceWave'] != _stamp(current_sentence)
            or Path(independent_call['actualMeasurementInput']).resolve() != independent_wave
            or Path(independent_call['actualCurrentFullPageRawSource']).resolve() != page_raw
            or independent_call['actualSingleSentenceAsrCallCount'] != 1 or independent_call['actualTtsCalls'] != 0):
        raise ValueError('Independent actual ASR did not use the exact unchanged full failed sentence PCM.')
    ind = _read(independent_raw)
    probability = ind.get('languageProbability')
    if (ind.get('language') != 'zh' or ind.get('languageMode') != 'auto_detected_from_actual_audio'
            or isinstance(probability, bool) or not isinstance(probability, (int, float))
            or not math.isfinite(probability) or probability < .8):
        raise ValueError('Independent full-sentence ASR did not actually auto-detect Chinese at the original threshold.')
    if (ind['method'] != 'faster_whisper_actual_word_timestamps'
            or source_raw['method'] != 'faster_whisper_actual_word_timestamps'
            or Path(ind['audio']).resolve() != independent_wave
            or Path(source_raw['audio']).resolve() != page_wave
            or ind['audioVersion'] != {k: _stamp(independent_wave)[k] for k in ['bytes', 'modifiedNs']}
            or source_raw['audioVersion'] != {k: _stamp(page_wave)[k] for k in ['bytes', 'modifiedNs']}
            or ind['transcriptionOptions'] != request['actualTranscriptionOptions']
            or source_raw['transcriptionOptions'] != request['actualTranscriptionOptions']
            or independent_call['actualTranscriptionOptions'] != request['actualTranscriptionOptions']):
        raise ValueError('Actual original/independent ASR audio or fixed decoding options differ.')
    old_raw = _read(_bound(versions, request['actualOriginalRawWords']))
    policy = _read(_bound(versions, old_raw['fixedAsrPolicy']))
    if (independent_call['actualModelPath'] != policy['model'] or independent_call['actualDevice'] != policy['device']
            or independent_call['actualComputeType'] != policy['computeType']):
        raise ValueError('Independent full-sentence ASR changed the actual original model/device/compute policy.')
    page_pcm = _pcm(page_wave)
    offset, parts, selected_offset = 0, [], None
    for item in page['sentences']:
        clip = _bound(versions, original / 'sentence-audio' / (item['id'] + '.wav'))
        _bound(versions, clip.with_suffix('.timing.json'))
        pcm = _pcm(clip)
        if item['id'] == sid:
            selected_offset = offset
        if item['id'] not in report['actualChangedSentenceIds']:
            old_clip = _bound(versions, base / 'sentence-audio' / (item['id'] + '.wav'))
            if not _same(clip, old_clip) or clip.stat().st_mtime_ns != old_clip.stat().st_mtime_ns:
                raise ValueError('An originally unchanged actual sentence differs from its direct before.')
        parts.append(pcm)
        offset += len(pcm) // 2
    if b''.join(parts) != page_pcm or timing['totalSamples'] != len(page_pcm) // 2:
        raise ValueError('The actual complete revised page does not equal its true complete-sentence PCM sequence.')
    piece = _pcm(current_sentence)
    if (selected_offset != timing_row['startSample'] or selected_offset + len(piece) // 2 != timing_row['endSample']
            or page_pcm[selected_offset * 2:(selected_offset + len(piece) // 2) * 2] != piece):
        raise ValueError('Actual full failed-sentence PCM is not the exact integer region of the produced page.')
    spans = _sentence_word_spans(page, source_raw['words'])
    position = next(i for i, row in enumerate(spans) if row['id'] == sid)
    if position == 0 or position == len(spans) - 1:
        raise ValueError('This explicit recovery needs both real adjacent sentence bindings.')
    previous, target, following = spans[position - 1:position + 2]
    first = previous['lastWord'] + 1
    end = following['firstWord']
    if not (first <= target['firstWord'] <= target['lastWord'] < end and previous['lastWord'] < first
            and target['lastWord'] + 1 == end):
        raise ValueError('Original full-page raw has no disjoint complete target interval between its actual neighbors.')
    words = copy.deepcopy(source_raw['words'][:first])
    origins = [{'actualSourceRaw': str(page_raw), 'actualSourceWordIndex': i,
                'actualSourceWord': copy.deepcopy(w), 'actualOriginalStart': w['start'], 'actualOriginalEnd': w['end'],
                'actualPcmOffsetSamples': 0, 'actualPcmSampleRate': 24000} for i, w in enumerate(source_raw['words'][:first])]
    prior_end = -1
    for index, word in enumerate(ind['words']):
        a, b = word['start'], word['end']
        if (any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in [a, b])
                or not 0 <= a < b <= len(piece) / 2 / 24000 or a < prior_end):
            raise ValueError('Actual independent full-sentence words are not positive ordered local intervals.')
        mapped = copy.deepcopy(word)
        mapped['start'] = float(Fraction(selected_offset, 24000) + Fraction(str(a)))
        mapped['end'] = float(Fraction(selected_offset, 24000) + Fraction(str(b)))
        words.append(mapped)
        origins.append({'actualSourceRaw': str(independent_raw), 'actualSourceWordIndex': index,
                        'actualSourceWord': copy.deepcopy(word), 'actualOriginalStart': a, 'actualOriginalEnd': b,
                        'actualPcmOffsetSamples': selected_offset, 'actualPcmSampleRate': 24000})
        prior_end = b
    prefix_end = source_raw['words'][first - 1]['end']
    suffix_start = source_raw['words'][end]['start']
    if words[first]['start'] < prefix_end or words[-1]['end'] > suffix_start:
        raise ValueError('The real independent ASR would overlap an adjacent original word; no times are clipped.')
    words.extend(copy.deepcopy(source_raw['words'][end:]))
    origins.extend({'actualSourceRaw': str(page_raw), 'actualSourceWordIndex': i,
                    'actualSourceWord': copy.deepcopy(w), 'actualOriginalStart': w['start'], 'actualOriginalEnd': w['end'],
                    'actualPcmOffsetSamples': 0, 'actualPcmSampleRate': 24000}
                   for i, w in enumerate(source_raw['words']) if i >= end)
    projection = {'failedSentenceId': sid, 'actualCanonicalCompleteText': sentence['text'],
                  'actualOriginalRawSpan': [first, end], 'actualSpanEndExclusive': True,
                  'actualAcceptedVersusProducedEmptyActionMetadataHistory': {key: {'accepted': accepted_page.get(key), 'produced': page.get(key)} for key in differences},
                  'actualRawSpanDerivation': {'previous': previous, 'target': target, 'following': following,
                                             'method': 'complete-page actual character sequence correspondence; previous last+1 through next first-1'},
                  'actualCurrentSentencePcmRange': [selected_offset, selected_offset + len(piece) // 2],
                  'actualOriginalRawRowsReplaced': copy.deepcopy(source_raw['words'][first:end]),
                  'actualIndependentRawWordsUnmodified': copy.deepcopy(ind['words']),
                  'actualWordOrigins': origins, 'actualOriginalFullPageRaw': _stamp(page_raw),
                  'actualIndependentFullSentenceRaw': _stamp(independent_raw),
                  'actualAllOtherOriginalWordRowsUnchanged': words[:first] == source_raw['words'][:first]
                      and words[first + len(ind['words']):] == source_raw['words'][end:],
                  'actualNoWordInterpolationClippingOrCanonicalTextSubstitution': True}
    return source_raw, words, projection, page_wave


def _projection_record(context, audio):
    raw, words, projection, original_audio = _build_projection(context)
    audio = Path(audio).resolve(strict=True)
    if not _same(audio, original_audio) or audio.stat().st_mtime_ns != original_audio.stat().st_mtime_ns or _pcm(audio) != _pcm(original_audio):
        raise ValueError('Projected ASR cannot be relocated to different actual page bytes/ns/PCM.')
    value = copy.deepcopy(raw)
    value.update(method=METHOD, audio=str(audio), audioVersion={k: _stamp(audio)[k] for k in ['bytes', 'modifiedNs']},
                 words=words, text=''.join(word['text'] for word in words),
                 actualRecoveryInputs=copy.deepcopy(context), actualWordProjection=projection,
                 actualOriginalFullPageRawPreserved=True, actualIndependentSentenceAsrCalls=1,
                 actualNewModelOrMediaCallsByProjection=0)
    return value


def _validate_live_projection_context(context, audio):
    from types import SimpleNamespace
    from .config import Settings
    from .mooc_actual_quality_materials import validate_quality_material_request
    settings = Settings.from_env()
    state = _read(Path(settings.data_root) / 'state.json')
    request = context['request']
    source_task = state['tasks'][request['actualCurrentTaskId']]
    source_root = (Path(settings.artifact_root) / 'tasks' / source_task['id']).resolve()
    if source_root != Path(context['root']).resolve():
        raise ValueError('The typed projection source is not its actual configured current task.')
    page = validate_quality_material_request(SimpleNamespace(settings=settings), source_task, source_root, request)
    tasks_root = (Path(settings.artifact_root) / 'tasks').resolve()
    audio = Path(audio).resolve(strict=True)
    if not audio.is_relative_to(tasks_root):
        raise ValueError('The projected actual audio is not owned by configured task storage.')
    audio_task_id = audio.relative_to(tasks_root).parts[0]
    target_task = state['tasks'][audio_task_id]
    if (target_task['createdBy'] != source_task['createdBy']
            or target_task['inputs']['moocCourseId'] != source_task['inputs']['moocCourseId']
            or target_task['inputs']['moocLessonId'] != source_task['inputs']['moocLessonId']):
        raise ValueError('A copied actual projection belongs to another account/course/lesson.')
    target_joint = _read(tasks_root / audio_task_id / 's1/mooc/joint-plan.json')
    target_page = next(p for p in target_joint['pages'] if p['page_id'] == request['page'])
    if [(s['id'], s['text']) for s in target_page['sentences']] != [(s['id'], s['text']) for s in page['sentences']]:
        raise ValueError('The copied actual audio has another current canonical full-page text.')


def _validate_projection_record(record, audio, seen):
    if record.get('method') != METHOD:
        raise ValueError('Unknown actual ASR projection protocol.')
    if Path(record['audio']).resolve() != Path(audio).resolve():
        raise ValueError('The typed record audio declaration differs from the actual supplied audio.')
    context = record['actualRecoveryInputs']
    _validate_live_projection_context(context, audio)
    expected = _projection_record(context, audio)
    actual = copy.deepcopy(record)
    relocated = actual.pop('actualOriginalRecognitionRecord', None)
    unchanged = actual.pop('actualRawWordRowsUnchanged', None)
    if relocated is not None:
        path = Path(relocated).resolve(strict=True)
        if path in seen:
            raise ValueError('An actual retained projection source contains a cycle.')
        prior = _read(path)
        if prior.get('actualRecoveryInputs') != context or unchanged is not True:
            raise ValueError('A relocated typed source belongs to another actual recovery context.')
        _validate_projection_record(prior, prior['audio'], seen | {path})
    elif unchanged is not None:
        raise ValueError('A relocated projection flag lacks its actual retained recognition source.')
    if actual != expected:
        raise ValueError('The typed ASR projection differs from the exact reconstructed real source rows/options/times.')


def validate_actual_word_projection(record, audio):
    """Re-read live source qualification and every word; allow real owned copy2 relocation."""
    _validate_projection_record(record, audio, set())


def _expected_recovery_copies(context, actual_audio, folder):
    """Derive every required INPUT copy from verified current source context."""
    request, recovery = context['request'], context['recovery']
    versions = context['actualOriginalSourceFileVersions']
    original = Path(context['originalFolder'])
    pairs = [(_bound(versions, recovery['failedRevisionReport']), folder / 'sentence-revision-report.json')]
    for edit in request['actualSentenceEdits']:
        wave_file = _bound(versions, original / 'sentence-audio' / (edit['id'] + '.wav'))
        pairs.extend((value, folder / 'sentence-audio' / value.name)
                     for value in [wave_file, _bound(versions, wave_file.with_suffix('.timing.json'))])
    page_audio = folder / 'segments' / actual_audio.name
    pairs.extend([(actual_audio, page_audio),
                  (_bound(versions, actual_audio.with_suffix('.timing.json')), page_audio.with_suffix('.timing.json'))])
    for role in ['independentCallInput', 'independentRaw', 'independentWave']:
        value = _bound(versions, recovery[role])
        pairs.append((value, folder / 'retained-independent-source' / value.name))
    pairs.append((_bound(versions, actual_audio.with_suffix('.words.json')), folder / 'retained-original-page-raw.json'))
    if len({str(destination) for _, destination in pairs}) != len(pairs):
        raise ValueError('The exact required recovery INPUT roles share a destination.')
    return pairs, page_audio


def _reconstruct_recovery_return(context, actual_audio, folder, receipt):
    """Read-only complete reconstruction; missing files are never copied here."""
    request = context['request']
    pairs, page_audio = _expected_recovery_copies(context, actual_audio, folder)
    copies = {}
    for source, destination in pairs:
        if not destination.is_file():
            raise FileNotFoundError('A completed recovery INPUT is missing a mandatory real copy: ' + str(destination))
        if not _same(source, destination) or source.stat().st_mtime_ns != destination.stat().st_mtime_ns:
            raise ValueError('A mandatory completed recovery INPUT copy differs from its actual source.')
        copies[str(destination)] = _stamp(destination)
    projection_file = page_audio.with_suffix('.words.json')
    if not projection_file.is_file():
        raise FileNotFoundError('The completed recovery INPUT has no actual typed projection.')
    projected = _read(projection_file)
    expected_projection = _projection_record(context, page_audio)
    if projected != expected_projection:
        raise ValueError('The completed INPUT projection is not the exact reconstructed original-source record.')
    validate_actual_word_projection(projected, page_audio)
    copies[str(projection_file)] = _stamp(projection_file)
    actual_files = {str(path.resolve()) for path in folder.rglob('*') if path.is_file()}
    permitted = set(copies) | {str(receipt)}
    if actual_files - permitted:
        raise ValueError('The completed recovery INPUT contains an undeclared file; preserve it.')
    return {'reuseProducedRevision': {'directory': str(folder),
                'sentenceIds': [row['id'] for row in request['actualSentenceEdits']], 'pageAsrIds': [request['page']]},
            'outputDirectory': str(Path(context['originalFolder'] + '-source-recovery-attempt002')),
            'inputRecord': str(receipt), 'priorActualTtsCalls': 1, 'priorActualPageAsrCalls': 1,
            'independentSentenceAsrCalls': 1,
            'actualSourceFileVersions': {**context['actualOriginalSourceFileVersions'], **copies},
            'actualOriginalFailureReportUnmodified': True, 'actualNewModelMediaOrQaCalls': 0}


def _expected_recovery_receipt(context, result):
    return {'actualCurrentTaskId': context['request']['actualCurrentTaskId'],
            'actualOperationId': context['request']['actualOperationId'],
            'actualRecoveryInputs': context, 'actualRecoveryReturn': result,
            'actualRawFullPageAndIndependentRecordsUnmodified': True}


def prepare_existing_asr_recovery(runner, task, root, code, request, recovery,
                                  original_folder, before, after):
    """Create only explicit current-task recovery inputs; never call a model."""
    from .config import configured_persistent_storage_root
    from .mooc_actual_quality_materials import validate_quality_material_request
    root = Path(root).resolve()
    page = validate_quality_material_request(runner, task, root, request)
    if (code != request['language'] or task['id'] != request['actualCurrentTaskId']
            or task['inputs']['actualMoocOperationId'] != request['actualOperationId']):
        raise ValueError('Existing ASR recovery belongs to another actual task/operation/language.')
    original_folder = Path(original_folder).resolve()
    if not original_folder.is_relative_to(root / 'runtime' / code):
        raise ValueError('The actual failed revision folder belongs to another task.')
    versions = copy.deepcopy(request['actualSourceFileVersions'])
    for name, version in recovery['sourceFileVersions'].items():
        if name in versions and versions[name] != version:
            raise ValueError('An author-selected recovery version conflicts with the original immutable request.')
        versions[name] = copy.deepcopy(version)
    for name in versions:
        _bound(versions, name)
    failed = _bound(versions, recovery['failedRevisionReport'])
    report = _read(failed)
    base = Path(report['baseDirectory']).resolve()
    call_file = root / 's1/mooc/independent-qc-materialization' / ('page-' + str(page['page_id']).zfill(3)) / 'actual-speech-call-input.json'
    actual_page_wave = original_folder / 'segments' / f'page_{page["page_id"]:03d}.wav'
    mandatory = [call_file, failed, actual_page_wave, actual_page_wave.with_suffix('.words.json'),
                 actual_page_wave.with_suffix('.timing.json')]
    for sentence in page['sentences']:
        for directory in [original_folder, base]:
            wave_file = directory / 'sentence-audio' / (sentence['id'] + '.wav')
            mandatory.extend([wave_file, wave_file.with_suffix('.timing.json')])
    for path in mandatory:
        path = Path(path).resolve(strict=True)
        observed = _stamp(path)
        if str(path) in versions and versions[str(path)] != observed:
            raise ValueError('A mandatory actual recovery file differs from its previously bound version.')
        versions[str(path)] = observed
    call = _read(_bound(versions, call_file))
    if call['actualIntermediateMaterialBefore'] != before or call['actualIntermediateMaterialAfter'] != after:
        raise ValueError('Actual before/after input differs from the real failed TTS/ASR call.')
    context = {'request': copy.deepcopy(request), 'recovery': copy.deepcopy(recovery),
               'root': str(root), 'originalFolder': str(original_folder),
               'actualOriginalSourceFileVersions': versions}
    _, _, _, actual_audio = _build_projection(context)
    folder = root / 's3/independent-qc-asr-recovery' / request['actualOperationId'] / recovery['failedSentenceId']
    if not folder.resolve().is_relative_to(configured_persistent_storage_root().resolve()):
        raise ValueError('Actual recovery inputs leave the persistent root.')
    receipt = folder / 'actual-existing-ASR-recovery-input.json'
    if folder.exists():
        if not receipt.is_file():
            raise FileExistsError('Retain an incomplete ASR-recovery input set with no complete receipt.')
        result = _reconstruct_recovery_return(context, actual_audio, folder, receipt)
        if _read(receipt) != _expected_recovery_receipt(context, result):
            raise ValueError('The completed receipt differs from its fully reconstructed exact return/copy set.')
    else:
        (folder / 'segments').mkdir(parents=True)
        (folder / 'sentence-audio').mkdir()
        pairs, page_audio = _expected_recovery_copies(context, actual_audio, folder)
        for source, destination in pairs:
            _copy(source, destination)
        projection_file = page_audio.with_suffix('.words.json')
        write_json(projection_file, _projection_record(context, page_audio))
        result = _reconstruct_recovery_return(context, actual_audio, folder, receipt)
        write_json(receipt, _expected_recovery_receipt(context, result))
    result['actualSourceFileVersions'][str(receipt)] = _stamp(receipt)
    result['inputRecordVersion'] = _stamp(receipt)
    return result
