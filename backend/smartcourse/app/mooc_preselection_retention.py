"""Consume the exact original preselection material after an explicit metadata revision."""
from pathlib import Path
import copy
import json

FIELD = 'actualQualifiedSyncOriginalInputRetention'
PROTOCOL = 'explicit_original_preselection_material_retention_v1'


def read(path): return json.loads(Path(path).read_text())
def stamp(path):
    path = Path(path).resolve(); s = path.stat()
    return {'path': str(path), 'bytes': s.st_size, 'modifiedNs': s.st_mtime_ns}


def _declaration(task, root, record):
    root = Path(root).resolve()
    value = task.get('inputs', {}).get(FIELD)
    if value is None:
        return None
    file = Path(value).resolve()
    if not file.is_relative_to(root) or not file.is_file():
        raise ValueError('The explicit original-material declaration is not owned by this task.')
    contract = read(file)
    if (contract.get('protocol') != PROTOCOL or contract.get('actualTaskId') != task['id']
            or contract.get('actualOperationId') != record['actualOperationId']
            or contract.get('actualOriginalPreselectionChanged') is not False
            or contract.get('actualOriginalPointsReselected') is not False):
        raise ValueError('The explicit original-material declaration identifies another scope.')
    selection = Path(task['inputs']['actualQualifiedSyncSelection']).resolve()
    if contract['actualOriginalPreselectionVersion'] != stamp(selection) or read(selection) != record:
        raise ValueError('The complete original preselection or its recorded version changed.')
    for path, version in contract['actualProtectedFileVersions'].items():
        if stamp(path) != version:
            raise ValueError('An explicitly declared original/current source changed: ' + path)
    roles = contract['actualOriginalMaterialRoles']
    if set(roles) != {'speech', 'math'}:
        raise ValueError('Only the two explicitly versioned wrapper records can use retained material.')
    checkpoint_path = Path(contract['actualOriginalWorkerInput']['path']).resolve()
    if (not checkpoint_path.is_relative_to(root)
            or stamp(checkpoint_path) != contract['actualOriginalWorkerInput']):
        raise ValueError('The genuine original worker checkpoint changed or is not owned.')
    checkpoint = read(checkpoint_path)
    mappings = {}
    for role in ['speech', 'math']:
        binding = roles[role]
        original = str(Path(binding['actualOriginalLogicalPath']).resolve())
        retained = Path(binding['actualRetainedFile']['path']).resolve()
        if (not retained.is_relative_to(root)
                or binding['actualOriginalExpectedVersion'] != record['actualSourceFileVersions'].get(original)
                or stamp(retained) != binding['actualRetainedFile']):
            raise ValueError('A retained wrapper does not bind the exact recorded original input.')
        expected = binding['actualOriginalExpectedVersion']
        if any(stamp(retained)[key] != expected[key] for key in ['bytes', 'modifiedNs']):
            raise ValueError('The actual retained wrapper differs from its original recorded version.')
        if read(retained) != checkpoint['actualStageRecords'][role]:
            raise ValueError('The retained wrapper content differs from the genuine original worker input.')
        mappings[original] = retained
    return file, contract, mappings


def consumed_preselection_source_versions(task, root, record):
    declaration = _declaration(task, root, record)
    if declaration is None:
        result = copy.deepcopy(record['actualSourceFileVersions'])
        for path, version in result.items():
            if stamp(path) != version:
                raise ValueError('An original preselection source changed: ' + path)
        return result
    file, contract, mappings = declaration
    result = {}
    for path, version in record['actualSourceFileVersions'].items():
        if path in mappings:
            retained = mappings[path]
            result[str(retained)] = stamp(retained)
            result[path] = contract['actualCurrentWrapperVersions'][path]
        else:
            if stamp(path) != version:
                raise ValueError('An unversioned original preselection source changed: ' + path)
            result[path] = version
    result[str(file)] = stamp(file)
    result.update(contract['actualProtectedFileVersions'])
    return result


def original_material_validation_view(task, root, record, current_context, runner):
    declaration = _declaration(task, root, record)
    if declaration is None:
        return None
    file, contract, mappings = declaration
    plan, current_speech, timeline, clock, current_math, dependencies = current_context
    speech_role = contract['actualOriginalMaterialRoles']['speech']
    math_role = contract['actualOriginalMaterialRoles']['math']
    speech = read(speech_role['actualRetainedFile']['path'])
    mathematics = read(math_role['actualRetainedFile']['path'])
    from .mooc_qualified_revision_assets import validate_qualified_current_math
    validate_qualified_current_math(runner, task, root, plan, mathematics)
    validate_qualified_current_math(runner, task, root, plan, current_math)
    caption_metadata = {'actualSubtitles', 'actualSourceFileVersions',
                        'actualOriginalSubtitleTimingVersion', 'actualSubtitleTimingRevision'}
    if ({k: v for k, v in speech.items() if k not in caption_metadata}
            != {k: v for k, v in current_speech.items() if k not in caption_metadata}):
        raise ValueError('A retained speech wrapper has changed PCM, words, page source or original model calls.')
    for path, version in speech['actualSourceFileVersions'].items():
        if current_speech['actualSourceFileVersions'].get(path) != version or stamp(path) != version:
            raise ValueError('An original complete speech source changed after fixed selection.')
    if (read(speech['actualTimeline']) != timeline or read(speech['actualGlobalPcmFrameClock']) != clock):
        raise ValueError('The true complete PCM sequence or frame allocation changed after fixed selection.')
    if len(mathematics['actualPerPageSources']) != len(current_math['actualPerPageSources']):
        raise ValueError('The current mathematical page count differs from its original source.')
    for old, current in zip(mathematics['actualPerPageSources'], current_math['actualPerPageSources']):
        if old['page'] != current['page']:
            raise ValueError('The original/current mathematical page order differs.')
        a, b = old['actualMath'], current['actualMath']
        if a is None or b is None:
            if a != b:
                raise ValueError('A current mathematical unit changed identity.')
            continue
        if (a['actualCanonicalPage'] != b['actualCanonicalPage']
                or a['actualCurrentGlobalPcmFrameClock'] != b['actualCurrentGlobalPcmFrameClock']):
            raise ValueError('Original/current canonical data or PCM allocation differs.')
        for role in ['source', 'input', 'actualCurrentWave', 'actualCurrentWords']:
            if Path(a[role]).read_bytes() != Path(b[role]).read_bytes():
                raise ValueError('A current declared source differs from the retained original meaning: ' + role)
    view = copy.deepcopy(record)
    versions = copy.deepcopy(record['actualSourceFileVersions'])
    for path, retained in mappings.items():
        versions.pop(path)
        versions[str(retained)] = stamp(retained)
    view['actualSourceFileVersions'] = versions
    original_dependencies = [mappings.get(str(Path(path).resolve()), path) for path in dependencies]
    original_context = (plan, speech, timeline, clock, mathematics, original_dependencies)
    return view, original_context


def validate_current_target_meanings(record, current_context, root, point_builder, canonical_builder):
    plan, _, timeline, clock, current_math, _ = current_context
    before = read(plan['actualBeforeJointVersion']['path'])
    after = read(Path(root) / 's1/mooc/joint-plan.json')
    raw = read(record['actualSourceSelection'])
    original = canonical_builder(raw, plan['lessonId'], before)
    seed = original if Path(record['actualDirectBeforeSelection']).resolve() == Path(record['actualSourceSelection']).resolve() else read(record['actualDirectBeforeSelection'])
    provenance_fields = {'actualSourceTiming', 'actualCurrentWordAlignment', 'actualCurrentScheduledGlobalFrame'}
    def one(rows, key, value):
        found = [r for r in rows if r[key] == value]
        if len(found) != 1:
            raise ValueError('The current fixed point context is ambiguous.')
        return found[0]
    for selected, original_point, prior in zip(record['points'], original['points'], seed['points']):
        page = one(after['pages'], 'page_id', original_point['page'])
        previous_page = one(before['pages'], 'page_id', original_point['page'])
        frame = one(clock['pages'], 'page', original_point['page'])
        item = one(timeline['pages'], 'page_id', original_point['page'])
        actual = one(current_math['actualPerPageSources'], 'page', original_point['page'])['actualMath']
        expected = point_builder(original_point, prior, previous_page, page, frame, item, actual,
                                 read(actual['actualWordAlignment']), record['actualRecordedAt'], after['contentRevision'])
        if {k: v for k, v in selected.items() if k not in provenance_fields} != {k: v for k, v in expected.items() if k not in provenance_fields}:
            raise ValueError('The current target changed beyond explicitly revised timing/source provenance.')
