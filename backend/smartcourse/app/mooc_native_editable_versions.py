"""Explicit native-PPT format versions with retained original media provenance."""
from pathlib import Path
import json


PROTOCOL = 'actual_native_editable_ppt_format_selection_v1'


def _read(path):
    return json.loads(Path(path).read_text())


def _stamp(path):
    path = Path(path).resolve(strict=True)
    stat = path.stat()
    return {'path': str(path), 'bytes': stat.st_size, 'modifiedNs': stat.st_mtime_ns}


def consumed_native_format_version(root, code, selection, paths):
    """Return the exact Root-reviewed format version or reject its declaration."""
    marker = selection.get('actualNativeEditableFormatReceipt')
    if marker is None:
        return None
    from .config import configured_persistent_storage_root
    from .authoring_gateway import _verified_review_source
    from .mooc_execution_scope import course_lesson_ids
    from .selected_native_components import global_pcm_frame_clock
    from pptx import Presentation

    root = Path(root).resolve(strict=True)
    persistent = configured_persistent_storage_root().resolve(strict=True)
    receipt_path = Path(marker).resolve(strict=True)
    if not receipt_path.is_relative_to(root / 'runtime' / code / 'quality-versions'):
        raise ValueError('Native format receipt is outside its exact task version directory.')
    receipt = _read(receipt_path)
    prepared_path = Path(receipt['actualPreparedReceipt']).resolve(strict=True)
    if not prepared_path.is_relative_to(receipt_path.parent) or receipt['protocol'] != PROTOCOL:
        raise ValueError('Native format receipt protocol or owner differs.')
    prepared = _read(prepared_path)
    if prepared['protocol'] != PROTOCOL or selection != prepared['actualProposedSelection']:
        raise ValueError('The selected native format differs from the exact reviewed proposal.')
    identity = receipt['actualRootReviewIdentity']
    reviewed = _verified_review_source(identity['route'], identity, require_root=True)
    answer = _read(reviewed['sourceVersions']['answer']['path'])['review']
    if (answer.get('actualNativeTarget') != prepared['actualNativeTarget']
            or answer.get('actualPreparedReceiptVersion') != _stamp(prepared_path)
            or answer.get('actualReviewedFileVersions') != prepared['actualFileVersions']
            or answer.get('actualNativeFormatSelectionApproved') is not True
            or answer.get('actualOldNativeAndMediaVersionsRetained') is not True
            or answer.get('actualFinalAcceptanceGranted') is not False
            or answer.get('Q21Changed') is not False
            or answer.get('issues') != [] or answer.get('uncertainties') != []):
        raise ValueError('The genuine Root response does not approve this exact native format version.')
    for name, version in prepared['actualFileVersions'].items():
        path = Path(name).resolve(strict=True)
        if not path.is_relative_to(persistent) or not path.is_file() or _stamp(path) != version:
            raise ValueError('A reviewed native-format source changed: ' + str(path))
    state_path = persistent / 'smartcourse/reports/mooc-20261125/app-data/state.json'
    if Path(prepared['actualStorePath']).resolve() != state_path:
        raise ValueError('The native format points to another application store.')
    state = _read(state_path)
    task = state['tasks'][root.name]
    course = state['moocCourses'][task['inputs']['moocCourseId']]
    target = prepared['actualNativeTarget']
    if (root != persistent / 'smartcourse/reports/mooc-20261125/artifacts/tasks' / task['id']
            or course['createdBy'] != task['createdBy'] or prepared['actualOwner'] != task['createdBy']
            or target['courseId'] != course['id'] or target['taskId'] != task['id']
            or target['lessonId'] != task['inputs']['moocLessonId'] or target['language'] != code
            or list(course_lesson_ids(course)) != ['L01', 'L02']):
        raise ValueError('The native format owner, course, task, language or two-lecture scope differs.')
    joint_path = root / 's1/mooc/joint-plan.json'
    joint = _read(joint_path)
    if (prepared['actualCanonicalJointVersion'] != _stamp(joint_path)
            or target['contentRevision'] != joint['contentRevision']):
        raise ValueError('Native format canonical content changed.')
    composition = prepared['actualComposition']
    for role in ['video', 'manifest', 'ppt']:
        path = Path(composition[role]).resolve(strict=True)
        if not path.is_relative_to(receipt_path.parent):
            raise ValueError('Native format output is outside its exact owned version.')
    if target['videoVersion'] != _stamp(composition['video']) or target['pptVersion'] != _stamp(composition['ppt']):
        raise ValueError('The reviewed native video/PPT version differs.')
    mixed = _read(composition['manifest'])
    if mixed['taskId'] != task['id'] or Path(mixed['video']).resolve() != Path(composition['video']).resolve():
        raise ValueError('Native format mixed manifest refers to another task/video.')
    if (selection['composition']['actualSelectedOutput'] != composition['video']
            or selection['composition']['actualManifest'] != composition['manifest']
            or selection['ppt']['actualSourcePptx'] != composition['ppt']):
        raise ValueError('Native format selected media pointers differ.')
    for role in ['audio', 'timeline', 'words', 'subtitles']:
        if prepared['actualSpeechFileVersions'][role] != _stamp(paths[role]):
            raise ValueError('Native format changed its retained actual speech or alignment source.')
    before_file = Path(prepared['actualOriginalSelection']).resolve(strict=True)
    before = _read(before_file)
    if _stamp(before_file) != prepared['actualOriginalSelectionVersion']:
        raise ValueError('Retained original native-format input selection changed.')
    output = task['outputs']['s5']['languages'][code]
    artifacts = persistent / 'smartcourse/reports/mooc-20261125/artifacts'
    for field, role in [('video', 'video'), ('coursePptx', 'ppt'), ('moocManifest', 'manifest')]:
        expected = '/artifacts/' + str(Path(composition[role]).relative_to(artifacts))
        if output[field] != expected:
            raise ValueError('Normal task outputs differ from the selected native format.')
    deck = Presentation(composition['ppt'])
    if len(deck.slides) != 10:
        raise ValueError('Selected native course does not contain exactly ten pages.')
    for slide, page in zip(deck.slides, joint['pages']):
        if not any(shape.has_text_frame and shape.text.strip() for shape in slide.shapes):
            raise ValueError('Selected native page has no editable body text.')
        if any(s['text'] not in slide.notes_slide.notes_text_frame.text for s in page['sentences']):
            raise ValueError('Selected native page omitted current complete spoken notes.')
        if page['visualKind'] == 'manim' and not any(s.name == 'MANIM_VIEWPORT_' + page['unitId'] for s in slide.shapes):
            raise ValueError('Selected native mathematical viewport is missing.')
    return {'prepared': prepared, 'actualRootReview': reviewed, 'originalSelection': before,
        'actualOriginalS5Output': prepared['actualOriginalS5Output'], 'composition': composition,
        'actualGlobalPcmClock': global_pcm_frame_clock(_read(paths['timeline']), paths['audio'])}
