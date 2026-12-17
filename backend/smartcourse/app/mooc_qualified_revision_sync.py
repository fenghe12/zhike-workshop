"""Preserve fixed action targets for a real current component revision.

This module records preselection and measured input mappings. It does not
measure final video, choose replacement points, or grant quality acceptance.
The current mathematical input binding must be produced before this step.
"""
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import copy
import json
import math

from .mooc_manim import write_json
from .mooc_media import _stamp
from .selected_native_components import global_pcm_frame_clock


PROTOCOL = 'fixed_original_actions_current_component_preselection_v1'


def _read(path):
    return json.loads(Path(path).read_text())


def _one(rows, key, value):
    matches = [row for row in rows if row[key] == value]
    if len(matches) != 1:
        raise ValueError('The current fixed target has no unique ' + key + ': ' + str(value))
    return matches[0]


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _path(root, operation_id, *, pronunciation=False):
    if (not isinstance(operation_id, str) or not operation_id or operation_id in ('.', '..')
            or Path(operation_id).name != operation_id):
        raise ValueError('The actual server operation ID is absent or invalid.')
    if pronunciation:
        return root/'mooc-checks/qualified-sync-preselection'/operation_id/'p6-pronunciation-v2/selected-sync-points.json'
    return root / 'mooc-checks/qualified-sync-preselection' / operation_id / 'selected-sync-points.json'


def _original_source(folder, course_id, lesson_id):
    group_file = folder / 'selected-sync-points.json'
    group = _read(group_file)
    if 'actualSourceCombinationPolicy' in group:
        policy_file = Path(group['actualSourceCombinationPolicy']).resolve()
        policy = _read(policy_file)
        if policy['courseId'] != course_id or lesson_id not in policy['activeLessonIds']:
            raise ValueError('The explicit original source policy belongs to another course scope.')
        rows = [row for row in policy['points'] if row['lessonId'] == lesson_id]
        paths = {row['sourcePreselectionFile'] for row in rows}
        if len(paths) != 1:
            raise ValueError('The fixed combination policy has no unique declared source for this lesson.')
        source = Path(next(iter(paths))).resolve()
        raw = _read(source)
        if [p['id'] for p in raw['points']] != policy['allTwentySourcePointIds'][lesson_id]:
            raise ValueError('The full ten original source targets differ from their explicit policy.')
        for row in rows:
            if (row['sourcePointOrdinal'] < 1 or row['sourcePointOrdinal'] > len(raw['points'])
                    or raw['points'][row['sourcePointOrdinal'] - 1] != row['sourcePreselectionFullPoint']
                    or row['sourcePointId'] != row['sourcePreselectionFullPoint']['id']):
                raise ValueError('An explicit fixed group ordinal differs from the real raw original point.')
        return source, [policy_file], group_file
    if group.get('selectionScope') == 'first_lecture_preregistration':
        source = folder / ('selected-lecture-sync-points-' + lesson_id + '.json')
        if not source.is_file():
            raise ValueError('The declared first-lecture preselection file is absent.')
        return source, [], group_file
    raise ValueError('The actual source selection protocol is undeclared; no replacement points are chosen.')


def _canonical_original(raw, lesson_id, before):
    result = copy.deepcopy(raw)
    adapted = []
    for point in raw['points']:
        current = copy.deepcopy(point)
        canonical = {'lessonId', 'page', 'actionId', 'cue'} <= point.keys()
        if canonical:
            if point['lessonId'] != lesson_id:
                raise ValueError('The canonical original point belongs to another lesson.')
        else:
            if not {'id', 'unitId', 'sentenceId', 'triggerText', 'objectIds'} <= point.keys():
                raise ValueError('The actual raw original point schema is unknown.')
            page = _one(before['pages'], 'unitId', point['unitId'])
            action = _one(page['actions'], 'id', point['id'])
            if action['sentenceId'] != point['sentenceId'] or action['objectIds'] != point['objectIds']:
                raise ValueError('The explicit original action ID does not map to the same sentence/object identity.')
            sentence = _one(page['sentences'], 'id', point['sentenceId'])
            current.update(lessonId=lesson_id, page=page['page_id'], actionId=point['id'],
                           cue=point['triggerText'], sentenceText=sentence['text'],
                           actualSentenceTextSource='immutable_direct_before_joint_not_present_in_original_raw_point')
        current['actualRawPreselectionPoint'] = copy.deepcopy(point)
        adapted.append(current)
    result['points'] = adapted
    result['actualSchemaAdapter'] = 'canonical_original_or_explicit_action_id_trigger_text_schema'
    return result


def _context(runner, task, root):
    if task.get('inputs', {}).get('qualifiedComponentRevision') is None:
        return None
    from .mooc_qualified_revision_assets import qualified_component_revision_plan, validate_qualified_current_math
    plan = qualified_component_revision_plan(runner, task, root)
    if plan is None:
        return None
    code = plan['language']
    from .mooc_qualified_revision_assets import _qpath
    speech_file = _qpath(root,plan,'s3/qualified-component-revision/actual-produced-speech.json')
    speech = _read(speech_file)
    if (speech['actualCurrentTaskId'] != task['id']
            or speech['actualOperationId'] != plan['actualOperationId']):
        raise ValueError('Preselection refers to another actual speech operation.')
    timeline_file = Path(speech['actualTimeline']).resolve()
    wave = Path(speech['actualFullWave']).resolve()
    clock_file = Path(speech['actualGlobalPcmFrameClock']).resolve()
    if any(not file.is_relative_to(root) for file in (timeline_file, wave, clock_file)):
        raise ValueError('The actual speech inputs are not owned by this task.')
    timeline = _read(timeline_file)
    clock = global_pcm_frame_clock(timeline, wave)
    if clock != _read(clock_file):
        raise ValueError('Current speech and its measured integer PCM frame clock differ.')
    math_file = _qpath(root,plan,Path('s5')/code/'qualified-component-revision/actual-produced-current-math.json')
    if not math_file.is_file():
        raise ValueError('Produce the actual current mathematical word binding before fixed preselection.')
    current_math = validate_qualified_current_math(runner, task, root, plan, _read(math_file))
    return plan, speech, timeline, clock, current_math, [speech_file, timeline_file, wave, clock_file, math_file]


def _seed(parent, base, original):
    inputs = parent['inputs']
    pointers = [(key, inputs[key]) for key in
                ('actualQualifiedSyncSelection', 'actualNormalSyncSelection') if key in inputs]
    if len(pointers) > 1:
        raise ValueError('The direct before task has two ambiguous active sync selections.')
    if not pointers:
        return original
    key, value = pointers[0]
    path = Path(value).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        raise ValueError('The direct before preselection is absent or not owned by its task.')
    record = _read(path)
    if key == 'actualQualifiedSyncSelection':
        if record.get('protocol') != PROTOCOL or record.get('actualCurrentTaskId') != parent['id']:
            raise ValueError('The direct before qualified selection identifies another task.')
    elif record.get('actualTaskId') != parent['id']:
        raise ValueError('The direct before sentence-revision selection identifies another task.')
    return path


def _source_roles(runner, task, plan):
    artifact_root = Path(runner.settings.artifact_root).resolve()
    state = _read(Path(runner.settings.data_root) / 'state.json')
    course = state['moocCourses'][plan['courseId']]
    parent = state['tasks'][task['baseTaskId']]
    if course['createdBy'] != task['createdBy'] or parent['createdBy'] != task['createdBy']:
        raise ValueError('The original selection or direct before task belongs to another owner.')
    base = artifact_root / 'tasks' / parent['id']
    original, policies, group = _original_source(artifact_root / 'mooc' / plan['courseId'],
                                                plan['courseId'], plan['lessonId'])
    return original, _seed(parent, base, original), policies, group


def _point(original, seed, before, after, frame, item, actual_math, alignment, now, revision):
    if (seed['id'] != original['id'] or seed['actionId'] != original['actionId']
            or seed['sentenceId'] != original['sentenceId']
            or seed['objectIds'] != original['objectIds'] or seed['page'] != original['page']):
        raise ValueError('A direct before selection changed the fixed original target identity.')
    old_action = _one(before['actions'], 'id', original['actionId'])
    action = _one(after['actions'], 'id', original['actionId'])
    old_sentence = _one(before['sentences'], 'id', original['sentenceId'])
    sentence = _one(after['sentences'], 'id', original['sentenceId'])
    if (action['sentenceId'] != original['sentenceId'] or action['objectIds'] != original['objectIds']
            or before['unitId'] != after['unitId']):
        raise ValueError('Current content changes the original action, sentence or object target identity.')
    if (seed['cue'] != old_action['triggerText'] or seed['before'] != old_action['before']
            or seed['after'] != old_action['after'] or seed['operation'] != old_action['operation']):
        raise ValueError('The retained preselection is not the actual direct before action.')
    if 'sentenceText' in seed and seed['sentenceText'] != old_sentence['text']:
        raise ValueError('The retained preselection has stale direct before sentence text.')
    if seed.get('speechAnchorText', seed['cue']) != old_action['triggerText']:
        raise ValueError('This fixed sound anchor differs from the canonical cue; explicit source planning is needed.')
    if sentence['text'].count(action['triggerText']) != 1 or not action['triggerText']:
        raise ValueError('The same fixed cue has no unique occurrence in its actual current sentence.')
    binding = _one(alignment['bindings'], 'actionId', action['id'])
    if binding['originalTriggerText'] != action['triggerText']:
        raise ValueError('The actual word binding belongs to another current trigger.')
    local = binding['actualASRWordStart']
    cue_frame = binding['scheduledLocalCueFrame']
    if (not _finite(local) or not 0 <= local < item['duration']
            or isinstance(cue_frame, bool) or not isinstance(cue_frame, int)
            or not 0 <= cue_frame < frame['frameCount']):
        raise ValueError('The actual source word time or scheduled local frame is invalid.')
    if (Path(actual_math['actualCurrentWave']).resolve() != Path(item['wav_path']).resolve()
            or Path(actual_math['actualCurrentWords']).resolve() != Path(item['wav_path']).with_suffix('.words.json').resolve()
            or Path(binding['wordSource']).resolve() != Path(actual_math['actualCurrentWords']).resolve()):
        raise ValueError('The actual mathematical binding refers to another current PCM or raw word source.')
    raw = _read(actual_math['actualCurrentWords'])
    if not any(_finite(word.get('start')) and abs(word['start'] - local) <= 1e-8 for word in raw['words']):
        raise ValueError('The bound local word time is absent from the actual raw recognition rows.')
    objects = [_one(after['visualObjects'], 'id', name) for name in action['objectIds']]
    old_objects = [_one(before['visualObjects'], 'id', name) for name in action['objectIds']]
    changed = {'sentence': old_sentence['text'] != sentence['text'],
               'actionDescription': old_action != action,
               'objects': old_objects != objects,
               'numericSemantics': [obj.get('semanticValues') for obj in old_objects]
               != [obj.get('semanticValues') for obj in objects]}
    point = copy.deepcopy(original)
    point.update(lessonId=original['lessonId'], unitId=after['unitId'], page=after['page_id'],
                 sentenceText=sentence['text'], cue=action['triggerText'], speechAnchorText=action['triggerText'],
                 anchorCharacterStart=sentence['text'].index(action['triggerText']),
                 operation=action['operation'], before=action['before'], after=action['after'],
                 objects=objects, objectIds=action['objectIds'], contentRevision=revision, selectionRecordedAt=now,
                 actualRawOriginalPreselectionPoint=copy.deepcopy(original['actualRawPreselectionPoint']),
                 actualCanonicalOriginalSelectionPoint=copy.deepcopy(original),
                 actualDirectBeforeSelectionPoint=copy.deepcopy(seed),
                 actualDirectBeforeSentenceText=old_sentence['text'], actualCurrentTargetChanges=changed,
                 actualSourceTiming=actual_math['timing'], actualCurrentWordAlignment=actual_math['actualWordAlignment'],
                 actualSourceRawWordRecord=actual_math['actualCurrentWords'],
                 actualCurrentRawWordRecord=actual_math['actualCurrentWords'],
                 actualCurrentAsrLocalSeconds=local,
                 actualCurrentAsrGlobalSeconds=frame['actualPcmStartSample'] / frame['sampleRate'] + local,
                 actualCurrentPagePcmClock=copy.deepcopy(frame),
                 actualCurrentScheduledGlobalFrame=frame['globalStartFrame'] + cue_frame,
                 actualScheduledFrameIsFinalPictureMeasurement=False,
                 actualFinalSynchronizationMeasured=False, accepted=False)
    for key in ('soundTimeSeconds', 'pictureTimeSeconds', 'absoluteOffsetSeconds', 'measurementUncertaintySeconds'):
        point[key] = None
    return point


def _validate_selection(task, root, plan, record, context, runner):
    if (record.get('protocol') != PROTOCOL or record.get('actualCurrentTaskId') != task['id']
            or record.get('actualBaseTaskId') != task['baseTaskId']
            or record.get('actualOperationId') != plan['actualOperationId']
            or record.get('actualCourseId') != plan['courseId'] or record.get('language') != plan['language']
            or record.get('actualFinalSynchronizationMeasured') is not False
            or record.get('actualOriginalPointIdsAndActionsRetained') is not True):
        raise ValueError('The current fixed preselection identifies another real operation or scope.')
    actual_original, actual_seed, policies, _ = _source_roles(runner, task, plan)
    if (Path(record['actualSourceSelection']).resolve() != actual_original.resolve()
            or Path(record['actualDirectBeforeSelection']).resolve() != actual_seed.resolve()
            or record.get('actualSourcePolicyFiles') != list(map(str, policies))):
        raise ValueError('The stored source roles differ from the real course policy/direct before task inputs.')
    mandatory = [actual_original, actual_seed, *policies, *context[-1]]
    if any(str(Path(path).resolve()) not in record['actualSourceFileVersions'] for path in mandatory):
        raise ValueError('A mandatory original/current preselection source role has no bound version.')
    raw_original = _read(record['actualSourceSelection'])
    if record.get('originalPreselection') != raw_original:
        raise ValueError('The complete immutable original preselection differs.')
    before = _read(plan['actualBeforeJointVersion']['path'])
    original = _canonical_original(raw_original, plan['lessonId'], before)
    if record.get('actualCanonicalOriginalSelection') != original:
        raise ValueError('The explicit original point schema mapping differs from its actual source.')
    points = record['points']
    if len(points) != 10 or [p['id'] for p in points] != [p['id'] for p in original['points']]:
        raise ValueError('The ten fixed original point IDs/order differ.')
    for point, old in zip(points, original['points']):
        if (point.get('actualRawOriginalPreselectionPoint') != old['actualRawPreselectionPoint']
                or point['actionId'] != old['actionId']
                or point['sentenceId'] != old['sentenceId'] or point['objectIds'] != old['objectIds']
                or point.get('accepted') is not False or point.get('actualFinalSynchronizationMeasured') is not False
                or any(point.get(k) is not None for k in ('soundTimeSeconds', 'pictureTimeSeconds',
                                                         'absoluteOffsetSeconds', 'measurementUncertaintySeconds'))):
            raise ValueError('A fixed target changed or has a pre-filled final measurement.')
    for name, version in record['actualSourceFileVersions'].items():
        if _stamp(name) != version:
            raise ValueError('An actual preselection input changed: ' + name)
    if record['actualPlanVersion'] != _stamp(root / 's1/mooc/qualified-component-revision/actual-revision-plan.json'):
        raise ValueError('The complete source plan changed after this preselection.')
    _, _, timeline, clock, current_math, _ = context
    after = _read(root / 's1/mooc/joint-plan.json')
    seed = (original if Path(record['actualDirectBeforeSelection']).resolve() == Path(record['actualSourceSelection']).resolve()
            else _read(record['actualDirectBeforeSelection']))
    if len(seed['points']) != 10 or [p['id'] for p in seed['points']] != [p['id'] for p in original['points']]:
        raise ValueError('The direct before fixed target set/order differs.')
    for point, old, prior in zip(points, original['points'], seed['points']):
        page = _one(after['pages'], 'page_id', old['page'])
        prior_page = _one(before['pages'], 'page_id', old['page'])
        frame = _one(clock['pages'], 'page', old['page'])
        item = _one(timeline['pages'], 'page_id', old['page'])
        actual = _one(current_math['actualPerPageSources'], 'page', old['page'])['actualMath']
        expected = _point(old, prior, prior_page, page, frame, item, actual,
                          _read(actual['actualWordAlignment']), record['actualRecordedAt'], after['contentRevision'])
        if point != expected:
            raise ValueError('A stored current target differs from its actual canonical/PCM/word mapping.')
    final = root / 'runtime' / plan['language'] / 's5_output/final_video.mp4'
    path = _path(root, plan['actualOperationId'],pronunciation=plan.get('actualDerivedPronunciationVersion')=='p6-pronunciation-v2')
    if path.exists() and final.exists() and path.stat().st_mtime_ns > final.stat().st_mtime_ns:
        raise ValueError('The preselection file was written after the current final movie.')
    return record


def _validate_declared_selection(task, root, plan, record, context, runner):
    from .mooc_preselection_retention import original_material_validation_view, validate_current_target_meanings
    retained = original_material_validation_view(task, root, record, context, runner)
    if retained is None:
        return _validate_selection(task, root, plan, record, context, runner)
    original_view, original_context = retained
    _validate_selection(task, root, plan, original_view, original_context, runner)
    validate_current_target_meanings(record, context, root, _point, _canonical_original)
    return record


def prepare_qualified_sync_selections(coordinator, course_id, owner):
    from .mooc_qualified_revision_assets import _copy
    course = coordinator.course(course_id, owner)
    runner = coordinator.app.pipeline_runner
    prepared = []
    selected = course['lessons'][:1] if course.get('executionScope') == 'first_lecture' else course['lessons']
    for row in selected:
        task = coordinator.app.studio.task(row['taskId'], owner, 'edit')
        root = coordinator.app.studio.root(task['id']).resolve()
        context = _context(runner, task, root)
        if context is None:
            continue
        plan, speech, timeline, clock, current_math, dependencies = context
        if plan['courseId'] != course_id or plan['lessonId'] != row['id']:
            raise ValueError('The current fixed selection belongs to another actual course lesson.')
        path = _path(root, plan['actualOperationId'],pronunciation=plan.get('actualDerivedPronunciationVersion')=='p6-pronunciation-v2')
        if path.exists():
            _validate_declared_selection(task, root, plan, _read(path), context, runner)
        else:
            if (root / 'runtime' / plan['language'] / 's5_output/final_video.mp4').exists():
                raise ValueError('The actual final movie exists; a new preselection cannot be created afterwards.')
            original_path, seed_path, policy_files, group_file = _source_roles(runner, task, plan)
            before_root = coordinator.app.studio.root(task['baseTaskId']).resolve()
            before_file = before_root / 's1/mooc/joint-plan.json'
            after_file = root / 's1/mooc/joint-plan.json'
            before, after = _read(before_file), _read(after_file)
            raw_original = _read(original_path)
            original = _canonical_original(raw_original, row['id'], before)
            seed = original if seed_path.resolve() == original_path.resolve() else _read(seed_path)
            if (len(original['points']) != 10 or len(seed['points']) != 10
                    or len({p['id'] for p in original['points']}) != 10
                    or [p['id'] for p in seed['points']] != [p['id'] for p in original['points']]
                    or any(p['lessonId'] != row['id'] for p in original['points'])):
                raise ValueError('The actual direct before source does not retain the same ten original targets.')
            now = datetime.now(timezone.utc).isoformat()
            points = []
            for old, prior in zip(original['points'], seed['points']):
                page = _one(after['pages'], 'page_id', old['page'])
                prior_page = _one(before['pages'], 'page_id', old['page'])
                frame = _one(clock['pages'], 'page', old['page'])
                item = _one(timeline['pages'], 'page_id', old['page'])
                actual = _one(current_math['actualPerPageSources'], 'page', old['page'])['actualMath']
                alignment_file = Path(actual['actualWordAlignment']).resolve()
                points.append(_point(old, prior, prior_page, page, frame, item, actual,
                                     _read(alignment_file), now, after['contentRevision']))
                dependencies.extend([alignment_file, Path(actual['actualCurrentWave']), Path(actual['actualCurrentWords']),
                                     Path(actual['timing'])])
            path.parent.mkdir(parents=True, exist_ok=True)
            _copy(original_path, path.parent / 'retained-original-preselection.json')
            _copy(seed_path, path.parent / 'retained-direct-before-preselection.json')
            group_copy = path.parent / 'actual-course-source-group-at-resolution.json'
            _copy(group_file, group_copy)
            plan_file = root / 's1/mooc/qualified-component-revision/actual-revision-plan.json'
            dependencies.extend([original_path, seed_path, before_file, after_file, plan_file, group_copy, *policy_files])
            versions = {str(Path(f).resolve()): _stamp(f) for f in dependencies}
            record = {'protocol': PROTOCOL, 'actualRecordedAt': now, 'selectionRecordedAt': now,
                      'actualCurrentTaskId': task['id'], 'actualTaskId': task['id'],
                      'actualBaseTaskId': task['baseTaskId'], 'actualOperationId': plan['actualOperationId'],
                      'actualCourseId': course_id, 'lessonId': row['id'], 'language': plan['language'],
                      'actualPlanVersion': _stamp(plan_file), 'actualSourceSelection': str(original_path),
                      'originalPreselection': raw_original, 'actualCanonicalOriginalSelection': original,
                      'actualDirectBeforeSelection': str(seed_path),
                      'actualSourcePolicyFiles': list(map(str, policy_files)),
                      'actualCourseGroupVersionAtResolution': _stamp(group_file),
                      'actualRetainedCourseGroupAtResolution': str(group_copy),
                      'actualCourseGroupLiveVersionRequiredUnchangedAfterAggregation': False,
                      'actualSourceFileVersions': versions, 'actualOriginalPointIdsAndActionsRetained': True,
                      'actualOriginalPointsReselected': False, 'actualOriginalCourseSelectionsChanged': False,
                      'actualFinalMovieExistedAtSelection': False,
                      'actualFinalSynchronizationMeasured': False, 'teacherAcceptance': 'pending_user',
                      'method': 'fixed_original_actions_with_actual_current_PCM_word_bindings_before_final_composition',
                      'points': points}
            _validate_selection(task, root, plan, record, context, runner)
            write_json(path, record)
        pointer = task['inputs'].get('actualQualifiedSyncSelection')
        if pointer is not None and pointer != str(path):
            raise ValueError('The current task is already bound to another explicit preselection.')
        def bind(value, data):
            live = data['moocCourses'][course_id]
            live_row = _one(live['lessons'], 'id', row['id'])
            if (value['createdBy'] != owner or live['createdBy'] != owner
                    or live_row['taskId'] != value['id']
                    or value['inputs'].get('actualMoocOperationId') != plan['actualOperationId']):
                raise ValueError('The actual owner/current task/operation changed before preselection binding.')
            previous = value['inputs'].get('actualQualifiedSyncSelection')
            if previous is not None and previous != str(path):
                raise ValueError('The current task has a different explicit preselection pointer.')
            value['inputs']['actualQualifiedSyncSelection'] = str(path)
        coordinator.app.mutate_task(task['id'], bind)
        prepared.append(str(path))
    return prepared


def normal_qualified_sync_selection(task, root):
    if task.get('inputs', {}).get('qualifiedComponentRevision') is None:
        return None
    from .config import Settings
    settings = Settings.from_env()
    root = Path(root).resolve()
    artifact_root = Path(settings.artifact_root).resolve()
    if root != artifact_root / 'tasks' / task['id']:
        raise ValueError('The current sync selection is outside its configured task root.')
    def resolve(value):
        if isinstance(value, dict):
            if 'path' in value:
                if 'url' in value and value['url'] != value['path']:
                    raise ValueError('The actual asset metadata path and URL disagree.')
                value = value['path']
            elif 'url' in value:
                value = value['url']
            else:
                raise ValueError('The actual asset metadata lacks its artifact path.')
        if not isinstance(value, str) or not value.startswith('/artifacts/'):
            raise ValueError('The actual reference must be an artifact URL.')
        path = (artifact_root / value.removeprefix('/artifacts/')).resolve()
        if not path.is_relative_to(artifact_root) or not path.is_file():
            raise ValueError('The actual reference artifact is absent or outside configured storage.')
        return path
    runner = SimpleNamespace(settings=settings, _resolve_asset=resolve)
    context = _context(runner, task, root)
    plan = context[0]
    path = _path(root, plan['actualOperationId'],pronunciation=plan.get('actualDerivedPronunciationVersion')=='p6-pronunciation-v2')
    if task['inputs'].get('actualQualifiedSyncSelection') != str(path) or not path.is_file():
        raise ValueError('The exact current task has no owned preselection binding.')
    _validate_declared_selection(task, root, plan, _read(path), context, runner)
    return path


def current_fixed_course_sync_bindings(folder, course, root, lesson_id, code, actual_points):
    """Bind the immutable original group to genuine current per-task preselection.

    The caller retains the existing single-lecture final gate and course sync
    calculation. No point, selection time, measurement, or QA record is written.
    """
    from .config import Settings
    from .mooc_execution_scope import course_lesson_ids
    from .mooc_incremental_sync import normal_sync_selection
    from .mooc_acceptance import sync_check
    settings = Settings.from_env()
    artifact_root = Path(settings.artifact_root).resolve()
    folder, root = Path(folder).resolve(), Path(root).resolve()
    if folder != artifact_root / 'mooc' / course['id']:
        raise ValueError('The actual fixed group belongs to another configured course folder.')
    state = _read(Path(settings.data_root) / 'state.json')
    live = state['moocCourses'][course['id']]
    row = _one(live['lessons'], 'id', lesson_id)
    declared = _one(course['lessons'], 'id', lesson_id)
    task = state['tasks'][row['taskId']]
    if (root != artifact_root / 'tasks' / task['id'] or declared['taskId'] != task['id']
            or task['createdBy'] != live['createdBy'] or course['createdBy'] != live['createdBy']
            or task['inputs']['moocCourseId'] != course['id']
            or task['inputs']['moocLessonId'] != lesson_id or code not in live['targetLanguages']):
        raise ValueError('The fixed group task/owner/lesson/language is not the current actual course selection.')
    group_file = folder / 'selected-sync-points.json'
    group = _read(group_file)
    if 'actualSourceCombinationPolicy' not in group:
        raise ValueError('The current two-lecture fixed group has no explicit original combination policy.')
    policy_file = Path(group['actualSourceCombinationPolicy']).resolve()
    policy = _read(policy_file)
    if (policy['courseId'] != course['id'] or policy['activeLessonIds'] != list(course_lesson_ids(course))
            or policy.get('allTwentyMustBeActuallyCheckedAndRetainedIncludingFailures') is not True):
        raise ValueError('The real fixed course policy does not preserve the complete current original point sets.')
    identifiers = [point['sourcePointId'] for point in policy['points']]
    expected_ordinals = [('L01', n) for n in (1, 3, 5, 7, 9)] + [('L02', n) for n in (2, 4, 6, 8, 10)]
    if (len(identifiers) != 10 or len(set(identifiers)) != 10
            or [(p['lessonId'], p['sourcePointOrdinal']) for p in policy['points']] != expected_ordinals
            or [(p['id'], p['lessonId']) for p in group['points']]
            != [(p['sourcePointId'], p['lessonId']) for p in policy['points']]):
        raise ValueError('The actual course group changed the original fixed point IDs/order/lesson membership.')
    original_path, _, _ = _original_source(folder, course['id'], lesson_id)
    raw = _read(original_path)
    joint_file = root / 's1/mooc/joint-plan.json'
    joint = _read(joint_file)
    original = _canonical_original(raw, lesson_id, joint)
    selected_file = normal_qualified_sync_selection(task, root)
    artifacts = [policy_file, original_path, joint_file]
    if selected_file is not None:
        selected_record = _read(selected_file)
        if selected_record['originalPreselection'] != raw:
            raise ValueError('The current qualified selection has another complete raw original point set.')
        current = selected_record['points']
        mode = 'exact_genuine_qualified_current_task_preselection'
        from .mooc_preselection_retention import consumed_preselection_source_versions
        artifacts.extend(Path(name) for name in consumed_preselection_source_versions(task, root, selected_record))
    else:
        selected_file = normal_sync_selection(task, root)
        if selected_file is not None:
            selected_record = _read(selected_file)
            if (Path(selected_record['actualSourceSelection']).resolve() != original_path.resolve()
                    or selected_record['actualSourceSelectionVersion'] != _stamp(original_path)
                    or Path(selected_record['actualRetainedOriginalSelection']).read_bytes() != original_path.read_bytes()):
                raise ValueError('The current normal selection does not retain the actual fixed original raw source.')
            current = selected_record['points']
            if any(point.get('actualOriginalSelectionPoint') != old for point, old in zip(current, raw['points'])):
                raise ValueError('A normal current point replaced its complete original source point.')
            mode = 'exact_genuine_normal_current_task_preselection'
            artifacts.append(Path(selected_record['actualRetainedOriginalSelection']))
        else:
            selected_file = original_path
            current = raw['points']
            mode = 'unchanged_original_raw_preselection_current_canonical_identity_verified'
    artifacts.append(selected_file)
    if (len(current) != 10 or [p['id'] for p in current] != [p['id'] for p in raw['points']]
            or len(actual_points) != 10 or {p['id'] for p in actual_points} != {p['id'] for p in raw['points']}):
        raise ValueError('All ten original current lesson points must be retained, including points outside the fixed group.')
    excluded = {'soundTimeSeconds', 'pictureTimeSeconds', 'absoluteOffsetSeconds',
                'measurementUncertaintySeconds', 'accepted', 'audioSeconds', 'visualSeconds', 'uncertaintySeconds'}
    for selected, canonical in zip(current, original['points']):
        selected_identity = _canonical_original({'points': [selected]}, lesson_id, joint)['points'][0]
        if any(selected_identity[key] != canonical[key] for key in
               ('lessonId', 'page', 'unitId', 'actionId', 'sentenceId', 'objectIds')):
            raise ValueError('A current selected point changed its original lesson/page/unit/action/sentence/object identity.')
        measured = _one(actual_points, 'id', selected['id'])
        if measured.get('originalPreselection') != selected:
            raise ValueError('A real final measurement does not preserve the whole current selected point.')
        if any(measured.get(key) != value for key, value in selected.items() if key not in excluded):
            raise ValueError('A final measurement changed an immutable current preselected field.')
        page = _one(joint['pages'], 'page_id', canonical['page'])
        action = _one(page['actions'], 'id', canonical['actionId'])
        if action['sentenceId'] != canonical['sentenceId'] or action['objectIds'] != canonical['objectIds']:
            raise ValueError('A current fixed target changed the original sentence/action/object identity.')
        cue = selected['cue'] if 'cue' in selected else selected['triggerText']
        if (cue != action['triggerText'] or selected['before'] != action['before']
                or selected['after'] != action['after'] or selected['operation'] != action['operation']):
            raise ValueError('A measured current target differs from the complete current canonical action semantics.')
        if 'sentenceText' in selected and selected['sentenceText'] != _one(page['sentences'], 'id', action['sentenceId'])['text']:
            raise ValueError('The current selected sentence differs from the current actual joint text.')
    checked = sync_check(actual_points, required_count=10, expected_lessons=[lesson_id])
    if not checked['passed']:
        raise ValueError('At least one of the ten real original lesson points fails the unchanged sync criteria.')
    required = [point['sourcePointId'] for point in policy['points'] if point['lessonId'] == lesson_id]
    return {'actualMappingRecordedAt': datetime.now(timezone.utc).isoformat(),
            'actualTaskId': task['id'], 'actualLessonId': lesson_id, 'actualLanguage': code,
            'actualSourceMode': mode, 'actualSourcePolicyVersion': _stamp(policy_file),
            'actualOriginalRawVersion': _stamp(original_path), 'actualCurrentSelectionVersion': _stamp(selected_file),
            'actualRequiredGroupPointIds': required,
            'actualCurrentPreselectionById': {point['id']: point for point in current},
            'actualAllTenOriginalLessonPointsChecked': True,
            'actualSourceArtifacts': list(dict.fromkeys(str(Path(path).resolve()) for path in artifacts)),
            'actualOriginalCourseGroupOrPreselectionModified': False,
            'actualNewPreselectionTimeOrFinalQaAssigned': False}
