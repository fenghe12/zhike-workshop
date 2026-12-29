"""Read explicit normal-revision mathematical copies without new rendering.

Author: /root/codex_ppt_slide_01, under the explicit Root assignment.
Original renderer and timing records remain unchanged. Current source association
does not grant final synchronization, course acceptance, or Q21.
"""
from pathlib import Path
from fractions import Fraction
import copy
import json
import math

from .config import Settings, configured_persistent_storage_root
from .mooc_media import _stamp
from .mooc_incremental_media import normal_revision_plan, _same
from .selected_media import selected_speech_paths


SCHEMA = 'actual-normal-retained-math-source-v1'
REGISTRY_SCHEMA = 'actual-normal-owned-math-copy-registry-v1'
ACTIVE_FILES = ('video', 'source', 'renderedTiming')


def _read(path):
    return json.loads(Path(path).read_text())


def _one(rows, key, value):
    matches = [row for row in rows if row[key] == value]
    if len(matches) != 1:
        raise ValueError('The retained mathematical source has no unique ' + key + ': ' + str(value))
    return matches[0]


def _file(path, root=None):
    value = Path(path).resolve()
    if not value.is_file() or not value.is_relative_to(configured_persistent_storage_root()):
        raise ValueError('A retained mathematical file is absent or outside persistent storage: ' + str(value))
    if root is not None and not value.is_relative_to(Path(root).resolve()):
        raise ValueError('A current mathematical file belongs to another task: ' + str(value))
    return value


def _version(path, expected):
    value = _file(path)
    if expected != _stamp(value):
        raise ValueError('A retained mathematical source version changed: ' + str(value))
    return value


def _versions(index, required):
    for path in required:
        resolved = str(Path(path).resolve())
        if resolved not in index:
            raise ValueError('A required retained mathematical dependency has no version: ' + resolved)
    for path, expected in index.items():
        if str(Path(path).resolve()) != path:
            raise ValueError('Retained mathematical dependency paths must be canonical absolute paths.')
        _version(path, expected)


def _equal_copy(source, destination, pair):
    source, destination = _file(source), _file(destination)
    if (pair.get('source') != _stamp(source) or pair.get('destination') != _stamp(destination)
            or pair.get('directBytesEqual') is not True or pair.get('modifiedNsEqual') is not True
            or source.stat().st_mtime_ns != destination.stat().st_mtime_ns
            or not _same(source, destination)):
        raise ValueError('The actual mathematical activity copy differs in source, bytes, or modification time.')


def _task_context(root, code):
    settings = Settings.from_env()
    root = Path(root).resolve()
    artifact_root = Path(settings.artifact_root).resolve()
    if root != artifact_root / 'tasks' / root.name:
        raise ValueError('The normal mathematical task root differs from configured task storage.')
    state = _read(Path(settings.data_root) / 'state.json')
    task = state['tasks'][root.name]
    if task['id'] != root.name:
        raise ValueError('The live normal mathematical task identifies another root.')
    plan = normal_revision_plan(task, root)
    if plan is None:
        raise ValueError('The explicit mathematical schema has no genuine normal revision plan.')
    owner = task['createdBy']
    course_id = task['inputs']['moocCourseId']
    lesson_id = task['inputs']['moocContext']['lesson']['id']
    course = state['moocCourses'][course_id]
    base = state['tasks'][task['baseTaskId']]
    if (course['createdBy'] != owner or base['createdBy'] != owner
            or base['inputs']['moocCourseId'] != course_id
            or base['inputs']['moocContext']['lesson']['id'] != lesson_id
            or task['inputs']['moocContext']['language'] != code):
        raise ValueError('The normal mathematical source owner, course, lesson, or language differs.')
    seen = set()
    ancestor = task
    while ancestor.get('baseTaskId'):
        if ancestor['id'] in seen:
            raise ValueError('The actual retained mathematical task ancestry contains a cycle.')
        seen.add(ancestor['id'])
        ancestor = state['tasks'][ancestor['baseTaskId']]
        if ancestor['createdBy'] != owner:
            raise ValueError('A retained mathematical ancestor belongs to another owner.')
    base_root = artifact_root / 'tasks' / base['id']
    origin = _read(root / 'revision-origin.json')
    if (Path(origin['retainedOriginalRoot']).resolve() != base_root
            or origin['baseTaskId'] != base['id'] or origin['currentTaskId'] != task['id']):
        raise ValueError('The retained mathematical origin is not the direct before task.')
    operation_id = task['inputs']['actualMoocOperationId']
    permission = plan['actualCandidateAuthorization']
    release_file = _file(permission['actualServerReleaseBinding'])
    release = _read(release_file)
    if (release.get('operationId') != operation_id or release.get('newTaskId') != task['id']
            or release.get('baseTaskId') != base['id'] or release.get('courseId') != course_id
            or release.get('lessonId') != lesson_id
            or release.get('baselineFinalAcceptanceTransferred') is not False):
        raise ValueError('The normal mathematical server release belongs to another owner operation.')
    pending = [row for row in course.get('pendingOperationChecks', []) if row['id'] == operation_id]
    completed = [row for row in course.get('operationValidations', []) if row['id'] == operation_id]
    if len(pending) + len(completed) != 1:
        raise ValueError('The normal mathematical source has no unique live or completed operation.')
    if pending:
        operation = pending[0]
        if str(release_file) not in operation.get('actualReleaseBindings', []):
            raise ValueError('The release file is not registered on the actual pending operation.')
        directory = Path(operation['directory']).resolve()
        request = _read(directory / 'request.json')
        if (request.get('id') != operation_id
                or request.get('requestedChange') != operation.get('requestedChange')
                or not request.get('requestedChange')
                or Path(release['actualOriginalBefore']).resolve() != Path(operation['beforeSnapshot']).resolve()):
            raise ValueError('The normal mathematical original HTTP request or before source differs.')
    else:
        operation = completed[0]
        report_file = _file(operation['report'])
        report = _read(report_file)
        after_file = _file(report_file.parent / 'after/snapshot.json')
        after = _read(after_file)
        if (operation.get('status') != 'passed_actual_operation_checks' or report.get('passed') is not True
                or report.get('issues') != [] or report.get('courseId') != course_id
                or after.get('courseId') != course_id
                or after['lessons'][lesson_id]['taskId'] != task['id']):
            raise ValueError('The retained completed operation does not identify its genuinely checked after task.')
        request_file = _file(report_file.parent / 'request.json')
        before_file = _file(release['actualOriginalBefore'])
        request = _read(request_file)
        if (request.get('id') != operation_id
                or Path(request['beforeSnapshot']).resolve() != before_file):
            raise ValueError('The completed normal operation has another original request or before source.')
        _versions(report['fileVersions'], [after_file, before_file, request_file])
    return settings, task, base, base_root, plan, operation_id


def _current_inputs(root, code, page, item, selection, paths):
    actual_paths = selected_speech_paths(root, code)
    for name in ('selection', 'directory', 'audio', 'timeline', 'words', 'subtitles'):
        if Path(paths[name]).resolve() != Path(actual_paths[name]).resolve():
            raise ValueError('The supplied normal mathematical speech paths are not actually selected.')
    if selection != _read(actual_paths['selection']):
        raise ValueError('The supplied normal mathematical selection differs from the actual selected file.')
    joint = _read(root / 's1/mooc/joint-plan.json')
    actual_page = _one(joint['pages'], 'page_id', page['page_id'])
    if page != actual_page or page['visualKind'] != 'manim':
        raise ValueError('The mathematical page differs from the complete current canonical page.')
    timeline = _read(actual_paths['timeline'])
    current_item = _one(timeline['pages'], 'page_id', page['page_id'])
    for key in ('page_id', 'wav_path', 'duration', 'start_time', 'end_time'):
        if item[key] != current_item[key]:
            raise ValueError('The requested mathematical page differs from the current PCM timeline: ' + key)
    wave = _file(item['wav_path'], root)
    words = _file(wave.with_suffix('.words.json'), root)
    if wave.parent != Path(actual_paths['directory']).resolve() / 'segments':
        raise ValueError('The current mathematical page WAV is outside its selected S3 directory.')
    return joint, timeline, wave, words


def _event_frames(event):
    if 'actualRendererStartFrame' in event and 'actualRendererEndFrame' in event:
        start, end = event['actualRendererStartFrame'], event['actualRendererEndFrame']
        if any(isinstance(value, bool) or not isinstance(value, int) for value in (start, end)):
            raise ValueError('The actual renderer frame interval is not an integer interval.')
    elif 'actualRenderStart' in event and 'actualRenderEnd' in event:
        values = [event['actualRenderStart'], event['actualRenderEnd']]
        if any(isinstance(value, bool) or not isinstance(value, (float, int))
               or not math.isfinite(value) for value in values):
            raise ValueError('The actual renderer time interval is invalid.')
        start, end = [round(Fraction(str(value)) * 30) for value in values]
    else:
        raise ValueError('The accepted actual renderer event has no supported real frame/time interval.')
    if start < 0 or end <= start:
        raise ValueError('The actual renderer event has an invalid local frame interval.')
    return start, end


def _binding_word(binding, words):
    names = [key for key in ('actualASRWordStart', 'actualWordStartSeconds') if key in binding]
    if not names:
        raise ValueError('The actual original binding has no recorded local ASR time.')
    value = binding[names[0]]
    if (isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value)
            or any(binding[key] != value for key in names)):
        raise ValueError('The actual binding contains inconsistent local word times.')
    if 'sourceWordIndex' in binding:
        index = binding['sourceWordIndex']
        method = 'retained_explicit_original_sourceWordIndex'
    elif 'rawWordIndices' in binding:
        if not binding['rawWordIndices']:
            raise ValueError('The actual original raw-word interval is empty.')
        index = binding['rawWordIndices'][0]
        method = 'retained_explicit_original_rawWordIndices_first'
    else:
        matches = [i for i, word in enumerate(words)
                   if isinstance(word.get('start'), (int, float))
                   and not isinstance(word['start'], bool) and abs(word['start'] - value) <= 1e-8]
        if len(matches) != 1:
            raise ValueError('The original ASR time has no unique actual raw word index.')
        index = matches[0]
        method = 'unique_actual_raw_start_for_original_binding_without_index'
    if (isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(words)
            or abs(words[index]['start'] - value) > 1e-8
            or not words[index]['start'] < words[index]['end']):
        raise ValueError('The current raw word does not match the actual original binding.')
    return value, index, method


def _alignment_view(base_root, code, before_page, before_item, original_render,
                    root, page, item, wave, words, owned_alignment):
    from .selected_native_components import selected_actual_alignment, global_pcm_frame_clock
    base_view = selected_actual_alignment(base_root, code, before_page, before_item, original_render)
    raw = _read(words)
    if base_view['words'] != raw['words']:
        raise ValueError('The current raw word rows differ from the independently reviewed original alignment.')
    current = _read(owned_alignment)
    ids = [action['id'] for action in page['actions']]
    if (Path(current['wordRecord']).resolve() != words or current['words'] != raw['words']
            or current.get('realSpeechMeasured') is not True
            or [step['id'] for step in current['steps']] != ids
            or [row['actionId'] for row in current.get('bindings', [])] != ids
            or [step['id'] for step in base_view['steps']] != ids
            or [row['actionId'] for row in base_view.get('bindings', [])] != ids):
        raise ValueError('The owned current mathematical alignment lacks the exact raw rows or complete actions.')
    selected = selected_speech_paths(root, code)
    clock = global_pcm_frame_clock(_read(selected['timeline']), selected['audio'])
    frame = _one(clock['pages'], 'page', page['page_id'])
    events = _read(original_render['renderedTiming'])['events']
    if [event['id'] for event in events] != ids:
        raise ValueError('The genuinely reviewed renderer event set differs from the unchanged actions.')
    steps, bindings = [], []
    for action, old_step, old_binding, saved_step, saved_binding, event in zip(
            page['actions'], base_view['steps'], base_view['bindings'],
            current['steps'], current['bindings'], events):
        local_start, local_end = _event_frames(event)
        if local_end > frame['frameCount']:
            raise ValueError('The retained renderer event exceeds the current actual PCM page allocation.')
        if old_binding['originalTriggerText'] != action['triggerText']:
            raise ValueError('The original raw binding identifies another unchanged action cue.')
        unchanged = (old_binding.get('originalASRUnchanged') is True
                     or old_binding.get('rawAsrUnmodified') is True)
        if not unchanged:
            raise ValueError('The original renderer binding does not retain its real unmodified ASR scope.')
        seconds, index, method = _binding_word(old_binding, raw['words'])
        current_global = frame['globalStartFrame'] + local_start
        if (saved_step.get('scheduledLocalCueFrame') != local_start
                or saved_step.get('scheduledGlobalCueFrame') != current_global
                or saved_binding.get('scheduledLocalCueFrame') != local_start
                or saved_binding.get('scheduledGlobalCueFrame') != current_global
                or Path(saved_binding['wordSource']).resolve() != words
                or saved_binding.get('originalTriggerText') != action['triggerText']):
            raise ValueError('The owned alignment does not use the actual reviewed renderer event/current PCM projection.')
        saved_seconds, saved_index, _ = _binding_word(saved_binding, raw['words'])
        if saved_seconds != seconds or saved_index != index:
            raise ValueError('The owned alignment changed the actual original ASR word mapping.')
        step = copy.deepcopy(saved_step)
        step.update(actualOriginalReviewedStep=copy.deepcopy(old_step),
                    scheduledLocalCueFrame=local_start, scheduledGlobalCueFrame=current_global,
                    actualRendererStartFrame=local_start, actualRendererEndFrame=local_end)
        binding = copy.deepcopy(saved_binding)
        binding.update(actualOriginalReviewedBinding=copy.deepcopy(old_binding), wordSource=str(words),
                       actualASRWordStart=seconds, actualSourceWordIndex=index,
                       actualSourceWordIndexMethod=method, scheduledLocalCueFrame=local_start,
                       scheduledGlobalCueFrame=current_global,
                       actualAudioGlobalWordSeconds=float(item['start_time']) + seconds)
        steps.append(step)
        bindings.append(binding)
    current.update(steps=steps, bindings=bindings, wordRecord=str(words), words=raw['words'],
                   actualCurrentWave=str(wave), actualNormalRetainedAlignmentFile=str(owned_alignment),
                   actualOriginalScheduleFieldsAreBaseHistory=True,
                   actualEffectiveLocalScheduleSource=original_render['renderedTiming'],
                   actualFinalPictureMeasurementAssigned=False, finalVideoSynchronizationAcceptance='pending')
    return current


def selected_normal_retained_math(root, code, page, item, selection, paths):
    """Consume one explicitly registered unchanged normal mathematical source."""
    mathematical = selection.get('math', {})
    if mathematical.get('resultSchema') != SCHEMA:
        return None
    root = Path(root).resolve()
    _, task, base, base_root, plan, operation_id = _task_context(root, code)
    _, timeline, wave, words = _current_inputs(root, code, page, item, selection, paths)
    unit = page['unitId']
    work = root / 's5' / code / 'normal-incremental-business'
    registry_file = _file(work / 'actual-current-owned-math-sources.json', root)
    producer_file = _file(work / 'actual-produced-business-revision.json', root)
    if (Path(mathematical['actualNormalPlan']).resolve()
            != root / 's3/normal-sentence-revision/actual-edit-plan.json'
            or mathematical['actualDirectBaseTaskId'] != base['id']
            or Path(mathematical['actualCurrentOwnedSourceRecord']).resolve() != registry_file
            or mathematical.get('actualFinalAcceptanceTransferred') is not False):
        raise ValueError('The explicit normal mathematical selection has another plan/base/registry or acceptance scope.')
    registry, producer = _read(registry_file), _read(producer_file)
    plan_file = root / 's3/normal-sentence-revision/actual-edit-plan.json'
    if (registry.get('schema') != REGISTRY_SCHEMA or registry.get('actualTaskId') != task['id']
            or registry.get('actualDirectBaseTaskId') != base['id']
            or registry.get('actualOperationId') != operation_id
            or registry.get('actualNormalPlanVersion') != _stamp(plan_file)
            or registry.get('actualCurrentSelectedSpeechVersion') != _stamp(paths['selection'])
            or registry.get('actualRendererReexecuted') is not False
            or registry.get('actualFinalAcceptanceTransferred') is not False
            or producer.get('actualTaskId') != task['id']
            or producer.get('actualDirectBaseTaskId') != base['id']
            or producer.get('actualOwnedMathSourceRecord') != _stamp(registry_file)
            or Path(producer['selectedVoice']).resolve() != Path(paths['directory']).resolve()):
        raise ValueError('The actual normal registry/producer does not identify this exact current task and speech version.')
    _version(producer['output'], producer['actualFinalFile'])
    if not Path(producer['output']).resolve().is_relative_to(root):
        raise ValueError('The actual normal producer output belongs to another task.')
    base_paths = selected_speech_paths(base_root, code)
    base_selection = _read(base_paths['selection'])
    base_math = base_selection['math']
    if (Path(mathematical['actualOriginalSelection']).resolve() != Path(base_paths['selection']).resolve()
            or mathematical['actualOriginalMathematicalSelection'] != base_math
            or mathematical['selectedFinalRenders'] != base_math['selectedFinalRenders']
            or mathematical['selectedFinalKeyframes'] != base_math['selectedFinalKeyframes']):
        raise ValueError('The retained original mathematical selection differs from the exact direct before selection.')
    before_joint = _read(base_root / 's1/mooc/joint-plan.json')
    before_page = _one(before_joint['pages'], 'page_id', page['page_id'])
    fields = ('unitId', 'title', 'purpose', 'visualKind', 'visualDescription', 'visualObjects',
              'actions', 'claims', 'sentences', 'script_text')
    if any(before_page.get(key) != page.get(key) for key in fields):
        raise ValueError('The supposedly retained mathematical page changed its teaching, visible, or sentence content.')
    before_item = _one(_read(base_paths['timeline'])['pages'], 'page_id', page['page_id'])
    base_wave = _file(before_item['wav_path'], base_root)
    base_words = _file(base_wave.with_suffix('.words.json'), base_root)
    if (not _same(base_wave, wave) or base_wave.stat().st_mtime_ns != wave.stat().st_mtime_ns
            or not _same(base_words, words) or base_words.stat().st_mtime_ns != words.stat().st_mtime_ns):
        raise ValueError('The current mathematical WAV/raw word record differs in bytes or original modification time.')
    from .selected_native_components import selected_math_render
    original = selected_math_render(base_root, code, before_page, before_item)
    if original is None:
        raise ValueError('The direct before task has no genuine independently reviewed mathematical source.')
    selected_result = _file(base_math['selectedFinalRenders'][unit])
    selected_keyframe = _file(base_math['selectedFinalKeyframes'][unit])
    if (Path(original['selectedMediaResult']).resolve() != selected_result
            or Path(original['keyframe']).resolve() != selected_keyframe
            or Path(original['sourceAudio']).resolve() != base_wave):
        raise ValueError('The independently reviewed original render belongs to another selected result/keyframe/PCM.')
    entry = registry['actualUnits'][unit]
    if (entry['page'] != page['page_id'] or entry['unitId'] != unit
            or entry['actualOriginalSelectedResult'] != _stamp(selected_result)
            or entry['actualOriginalReviewedRender'] != original
            or Path(entry['actualCurrentWave']).resolve() != wave
            or Path(entry['actualCurrentWords']).resolve() != words
            or entry.get('actualInheritedGlobalFieldsAreBaseHistory') is not True
            or entry.get('actualRendererReexecuted') is not False
            or set(entry['actualCopies']) != set(ACTIVE_FILES)):
        raise ValueError('The current unit registry is not the exact real direct-before mathematical relation.')
    alignment_file = _file(entry['actualCurrentWordAlignment'], root)
    if alignment_file != work / ('page-' + str(page['page_id']).zfill(3) + '-actual-word-alignment.json'):
        raise ValueError('The current mathematical alignment is not its normal S5 page record.')
    active = entry['actualCurrentRender']
    expected = copy.deepcopy(original)
    required = [plan_file, paths['selection'], base_paths['selection'], alignment_file,
                wave, words, selected_result]
    for name in ACTIVE_FILES:
        destination = _file(active[name], root)
        _equal_copy(original[name], destination, entry['actualCopies'][name])
        expected[name] = str(destination)
        required.extend([original[name], destination])
    expected.update(actualNormalRetainedMathSourceRegistry=str(registry_file),
                    actualWordAlignment=str(alignment_file), actualRendererReexecuted=False,
                    actualInheritedGlobalFieldsAreBaseHistory=True)
    if active != expected:
        raise ValueError('The current render changes fields beyond the three explicitly owned activity copies.')
    _versions(registry['actualSourceFileVersions'], required)
    _versions(entry['actualSourceFileVersions'], [alignment_file, wave, words, selected_result,
              *[name for pair in entry['actualCopies'].values()
                for name in (pair['source']['path'], pair['destination']['path'])]])
    current_view = _alignment_view(base_root, code, before_page, before_item, original,
                                   root, page, item, wave, words, alignment_file)
    value = copy.deepcopy(active)
    value.update(sourceAudio=str(wave), sourceWordTimings=str(words), sourceWords=str(words),
                 audio=str(wave), words=str(words), audioDuration=float(item['duration']),
                 actualNormalRetainedMathSourceRegistry=str(registry_file),
                 actualNormalRetainedMathProducerRecord=str(producer_file),
                 actualWordAlignment=str(alignment_file), actualCurrentAlignmentView=current_view,
                 actualOriginalSelectedMediaManifest=str(base_paths['selection']),
                 actualOriginalSelectedMediaResult=str(selected_result),
                 actualRendererReexecuted=False, actualFinalAcceptanceTransferred=False,
                 actualOriginalScheduleFieldsAreBaseHistory=True,
                 actualFinalSynchronizationMeasured=False, teacherAcceptance='pending_user')
    artifacts = {**original.get('artifactVersions', {}),
                 **registry['actualSourceFileVersions'],
                 str(registry_file): _stamp(registry_file),
                 str(producer_file): _stamp(producer_file)}
    value['artifactVersions'] = {
        path: {'bytes': version['bytes'], 'modifiedNs': version['modifiedNs']}
        for path, version in artifacts.items()
    }
    return value
