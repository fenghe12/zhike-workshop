"""Draft: real incremental original-business S5; no task or acceptance writes."""
from pathlib import Path
from fractions import Fraction
import copy
import json
import os
import shutil
import sys
import subprocess
import uuid
import wave
import zipfile


def _read(path):
    return json.loads(Path(path).read_text())


def _stamp(path):
    path = Path(path).resolve()
    stat = path.stat()
    return {'path': str(path), 'bytes': stat.st_size, 'modifiedNs': stat.st_mtime_ns}


def _same(left, right):
    with Path(left).open('rb') as a, Path(right).open('rb') as b:
        while True:
            x, y = a.read(1024 * 1024), b.read(1024 * 1024)
            if x != y:
                return False
            if not x:
                return True



def _prepare_normal_owned_math_selection(root,task,code,plan):
    """Declare this real revision's current consumption separately from old quality source approval."""
    from .selected_media import selected_speech_paths
    from .mooc_manim import write_json
    root=Path(root).resolve();base=root.parent/task['baseTaskId']
    current_paths=selected_speech_paths(root,code);base_paths=selected_speech_paths(base,code)
    selected=_read(current_paths['selection']);original=_read(base_paths['selection'])
    plan_file=root/'s3/normal-sentence-revision/actual-edit-plan.json'
    if(selected.get('taskId')!=task['id']or Path(selected['actualProductionAuthorization']).resolve()!=plan_file or
       _read(plan_file)!=plan or Path(selected['actualOriginalVoiceSelection']).resolve()!=base_paths['selection'].resolve()):
        raise ValueError('Current normal math declaration lacks the exact actual speech/plan/direct base binding.')
    expected={'resultSchema':'actual-normal-retained-math-source-v1','actualNormalPlan':str(plan_file),
        'actualDirectBaseTaskId':task['baseTaskId'],'actualOriginalSelection':str(base_paths['selection']),
        'actualOriginalMathematicalSelection':copy.deepcopy(original['math']),
        'selectedFinalRenders':copy.deepcopy(original['math']['selectedFinalRenders']),
        'selectedFinalKeyframes':copy.deepcopy(original['math']['selectedFinalKeyframes']),
        'actualCurrentOwnedSourceRecord':str(root/'s5'/code/'normal-incremental-business/actual-current-owned-math-sources.json'),
        'actualFinalAcceptanceTransferred':False,'actualRendererReexecuted':False}
    current_deck=root/'s3'/code/'course-with-narration.pptx'
    if not current_deck.is_file():raise ValueError('The actual current narrated PPT is not available for source declaration.')
    expected_composition={'mode':'normal-async-incremental-business-pending',
        'actualSourceComposition':copy.deepcopy(original.get('composition')),
        'actualManifest':str(root/'s5'/code/'mooc-manim/mixed-course.json'),
        'actualSelectedOutput':str(root/'runtime'/code/'s5_output/final_video.mp4'),
        'actualPacketFrameClock':str(root/'s5'/code/'normal-incremental-business/actual-final-global-frame-clock.json'),
        'actualProducedRecord':str(root/'s5'/code/'normal-incremental-business/actual-produced-business-revision.json'),
        'actualFinalAcceptance':'pending','actualSourceContractDoesNotAssertOutputExistence':True}
    if(selected.get('math')==expected and selected.get('composition')==expected_composition and
       Path(selected['ppt']['actualSourcePptx']).resolve()==current_deck):return
    if selected.get('math')not in[expected,original['math']]:raise ValueError('Unknown current mathematical marker; do not select a legacy source.')
    work=root/'s5'/code/'normal-incremental-business'
    old_checkpoint=work/'actual-composition-input.json'
    if old_checkpoint.is_file()and _read(old_checkpoint).get('actualPlan')!=plan:
        from .mooc_incremental_media import archive_direct_before_normal_directory
        archive_direct_before_normal_directory(task,root,Path('s5')/code/'normal-incremental-business')
    if(work/'actual-composition-input.json').exists()or(root/'runtime'/code/'s5_output/final_video.mp4').exists():
        raise ValueError('Existing actual production predates this source declaration; preserve it for an explicit association revision.')
    retained=root/'s3/normal-sentence-revision/retained-selected-before-current-owned-math'/(task['inputs']['actualMoocOperationId']+'.json')
    retained.parent.mkdir(parents=True,exist_ok=True)
    if retained.exists():
        if retained.read_bytes()!=current_paths['selection'].read_bytes():raise ValueError('Existing retained normal selection differs.')
    else:shutil.copy2(current_paths['selection'],retained)
    old_pending=selected.pop('actualQualityMathematicalSelectionStillPending',None)
    selected['actualHistoricalQualityMarkerAtSource']=old_pending
    selected['math']=expected
    selected['composition']=expected_composition
    selected['ppt']={**selected['ppt'],'actualSourcePptx':str(current_deck),
        'actualOriginalPptProducer':copy.deepcopy(original['ppt']),
        'actualCurrentPptSourceMethod':'actual_same_request_current_narrated_PPT_not_original_image_generation'}
    write_json(current_paths['selection'],selected)


def compose_normal_revision_business(runner, task, root, code, progress=None):
    """Compose actual new pages and exact base segments; return candidate files only.

    The normal runner keeps all final review and publication gates after this call.
    Only the exact current mathematical source declaration is written before the first checkpoint; task/store/acceptance are unchanged.
    """
    from app.config import configured_persistent_storage_root
    from app.mooc_incremental_media import normal_revision_plan
    from app.selected_media import selected_speech_paths
    from app.selected_native_components import global_pcm_frame_clock, verify_global_video_frame_clock, selected_math_render
    from app.mooc_caption_review import read_srt
    from app.mooc_manim import write_json
    from app.avatar_layout import map_avatar_box
    from app.caption_overlay import burn_captions, caption_font_coverage
    from agents.s5_video_composer import PPTVideoComposer, ComposeConfig, SegmentConfig
    from agents.s5_compose_agent import ComposeAgent
    from pptx import Presentation
    import cv2
    import numpy as np

    root = Path(root).resolve()
    persistent = configured_persistent_storage_root().resolve()
    if root.name != task['id'] or not root.is_relative_to(persistent):
        raise ValueError('The actual revision root differs from its task or persistent root.')
    plan = normal_revision_plan(task, root)
    if plan is None:
        raise ValueError('An explicit normal sentence-edit plan is required.')
    inherited=root/'s5'/code/'normal-incremental-business/actual-composition-input.json'
    if inherited.is_file()and _read(inherited).get('actualPlan')!=plan:
        from .mooc_incremental_media import archive_direct_before_normal_directory
        archive_direct_before_normal_directory(task,root,Path('s5')/code/'normal-incremental-business')
    base = Path(task['inputs']['speechSentenceRevision']['baseTaskRoot']).resolve()
    if base.name != task['baseTaskId'] or base == root or base.parent != root.parent:
        raise ValueError('The S5 base is not this actual direct parent task.')
    _prepare_normal_owned_math_selection(root,task,code,plan)
    paths = selected_speech_paths(root, code)
    base_paths = selected_speech_paths(base, code)
    selected = _read(paths['selection'])
    base_selected = _read(base_paths['selection'])
    if selected['composition']['mode'] != 'normal-async-incremental-business-pending':
        raise ValueError('The selected revision has not entered normal incremental business composition.')
    expected_speech = root / 'runtime' / code / task['inputs']['speechSentenceRevision']['outputName']
    if paths['directory'] != expected_speech:
        raise ValueError('The selected revision speech directory differs from this explicit edit.')
    joint = _read(root / 's1/mooc/joint-plan.json')
    before = _read(base / 's1/mooc/joint-plan.json')
    narrative = _read(root / 's1/mooc/narrative.json')
    timeline = _read(paths['timeline'])
    original_timeline = _read(base_paths['timeline'])
    page_ids = [p['page_id'] for p in joint['pages']]
    if (page_ids != [p['page_id'] for p in before['pages']]
            or page_ids != [p['page_id'] for p in timeline['pages']]
            or page_ids != [p['page_id'] for p in original_timeline['pages']]
            or [p['script_text'] for p in joint['pages']] != [p['script_text'] for p in timeline['pages']]
            or [p['script_text'] for p in joint['pages']] != [p['script_text'] for p in narrative['pages']]):
        raise ValueError('The actual current PPT narration, joint and PCM timeline differ.')
    changed = {p['page_id'] for p, q in zip(joint['pages'], before['pages'])
               if p['script_text'] != q['script_text']}
    if not changed:
        raise ValueError('This incremental entry requires an actual changed page.')
    if any(p['visualKind'] != 'static' for p in joint['pages'] if p['page_id'] in changed):
        raise ValueError('A changed mathematical page needs its actual new reviewed render; this static-page helper cannot create it.')
    speech_report = _read(paths['directory'] / 'sentence-revision-report.json')
    if (speech_report['status'] != 'candidate_ready_for_independent_scope_review'
            or speech_report['requestedEdits'] != plan['actualChangedSentenceRecords']
            or speech_report['fullPcmEqualsActualPageConcatenation'] is not True):
        raise ValueError('The S3 actual revision report is not this exact edit.')
    speech_scope_path = root / 's3/normal-sentence-revision/actual-speech-scope-check.json'
    speech_scope = _read(speech_scope_path)
    if (speech_scope['actualTaskId'] != task['id'] or speech_scope['actualBaseTaskId'] != task['baseTaskId']
            or speech_scope['actualCurrentAutomaticSpeechScopePassed'] is not True):
        raise ValueError('The actual normal S3 automatic scope check does not belong to this edit.')
    words = _read(paths['words'])
    if not words:
        raise ValueError('The actual selected word-time record is empty.')
    captions = read_srt(paths['subtitles'])
    if [r['text'] for r in captions] != [s['text'] for p in joint['pages'] for s in p['sentences']]:
        raise ValueError('Actual current SRT does not preserve the complete current sentences.')
    # Verify the actual PCM data, in addition to the existing integer sample clock.
    with wave.open(str(paths['audio'])) as complete:
        format_full = (complete.getnchannels(), complete.getsampwidth(), complete.getframerate())
        for item in timeline['pages']:
            with wave.open(item['wav_path']) as page_pcm:
                if (page_pcm.getnchannels(), page_pcm.getsampwidth(), page_pcm.getframerate()) != format_full:
                    raise ValueError('Page PCM format differs from the selected complete track.')
                while True:
                    data = page_pcm.readframes(65536)
                    if not data:
                        break
                    if complete.readframes(len(data) // (format_full[0] * format_full[1])) != data:
                        raise ValueError('The actual complete PCM is not the exact page concatenation.')
        if complete.readframes(1):
            raise ValueError('The complete PCM has an undeclared tail.')
    current_mixed_path = Path(base_selected['composition']['actualManifest']).resolve()
    current_mixed = _read(current_mixed_path)
    if (current_mixed['taskId'] != task['baseTaskId']
            or Path(current_mixed['video']).resolve() != Path(base_selected['composition']['actualSelectedOutput']).resolve()):
        raise ValueError('The direct base current mixed manifest is bound to another task/movie.')
    layout = current_mixed['actualFinalLayout']
    if (layout['renderer'] != 'original-business-side-panel' or layout['actualCanvas'] != [1920, 1080]
            or layout['nativePptRegion'] != [40, 31, 1419, 798]
            or layout['avatarRegion'] != [1575, 780, 225, 225]):
        raise ValueError('The selected base is not the existing 1080p original-business layout.')
    old_pages = {p['page']: p for p in current_mixed['pages']}
    if sorted(old_pages) != page_ids:
        raise ValueError('The base current mixed pages differ from the actual revision pages.')
    bbox_file = Path(current_mixed['actualFinalLayout']['sourceBboxes']).resolve()
    bbox_map = {int(b['slide_number']): b for b in _read(bbox_file)['bboxes']}
    deck = root / 's3' / code / 'course-with-narration.pptx'
    selected_deck = Path(selected['ppt']['selectedPptx']).resolve()
    for ppt in [deck, selected_deck]:
        if [s.notes_slide.notes_text_frame.text for s in Presentation(ppt).slides] != [p['script_text'] for p in joint['pages']]:
            raise ValueError('The actual current PPT original notes differ from the current complete script.')
    avatar_dir = root / 'runtime' / code / 's4_output/avatars'
    avatar_scope_path = root / 's4/normal-incremental-avatar/actual-incremental-avatar-report.json'
    for file in [current_mixed_path, bbox_file, deck, selected_deck, avatar_scope_path]:
        if not file.is_file() or not file.is_relative_to(persistent):
            raise FileNotFoundError('An explicit persistent composition source is missing: ' + str(file))
    avatar_scope = _read(avatar_scope_path)
    if (avatar_scope['actualTaskId'] != task['id'] or avatar_scope['actualBaseTaskId'] != task['baseTaskId']
            or set(avatar_scope['actualNewAudioDrivenPages']) != changed
            or avatar_scope['actualRetainedPages'] != len(page_ids) - len(changed)):
        raise ValueError('Actual S4 new/reused pages do not match this exact normal edit.')
    work = root / 's5' / code / 'normal-incremental-business'
    work.mkdir(parents=True, exist_ok=True)
    attempt = work / 'attempts' / uuid.uuid4().hex
    attempt.mkdir(parents=True)
    for name in ['tmp', 'cache', 'segments', 'templates']:
        (work / name).mkdir(exist_ok=True)
    for key in ['TMPDIR', 'TMP', 'TEMP']:
        os.environ[key] = str(work / 'tmp')
    os.environ['XDG_CACHE_HOME'] = str(work / 'cache')
    ffmpeg = Path(os.environ['SMARTCOURSE_FFMPEG']).resolve()
    ffprobe = Path(os.environ['SMARTCOURSE_FFPROBE']).resolve()
    cjk = Path(os.environ['SMARTCOURSE_CJK_FONT']).resolve()
    font_policy = caption_font_coverage([r['text'] for r in captions], cjk)
    latin = Path(font_policy['fonts']['latin_times']).resolve()
    for path in [ffmpeg, ffprobe, cjk, latin]:
        if not path.is_file() or not path.is_relative_to(persistent):
            raise FileNotFoundError('An explicit persistent tool/font is unavailable: ' + str(path))
    # The same existing font resolver is used by burn_captions; no separate font search.

    def probe(path):
        response = subprocess.run([str(ffprobe), '-v', 'error', '-select_streams', 'v:0', '-count_frames',
            '-show_entries', 'stream=width,height,avg_frame_rate,nb_read_frames,duration', '-of', 'json', str(path)],
            capture_output=True, text=True, check=True)
        return json.loads(response.stdout)['streams'][0]

    def execute(command, name):
        write_json(attempt / (name + '.command.json'), {'command': list(map(str, command))})
        with (attempt / (name + '.log')).open('w') as log:
            subprocess.run(list(map(str, command)), stdout=log, stderr=subprocess.STDOUT, check=True)

    clock = global_pcm_frame_clock(timeline, paths['audio'])
    frame_rows = {p['page']: p for p in clock['pages']}
    if clock['actualAudioSamples'] != speech_scope['actualFullSamples'] or clock['sampleRate'] != speech_scope['sampleRate']:
        raise ValueError('The actual PCM frame clock differs from the normal S3 scope version.')
    write_json(work / 'actual-global-pcm-frame-clock.json', clock)
    base_protected = {}
    for file in [base_paths['selection'], current_mixed_path, bbox_file, Path(base_selected['ppt']['selectedPptx']),
                 base_paths['audio'], base_paths['timeline'], base_paths['words'], base_paths['subtitles']]:
        base_protected[str(file)] = _stamp(file)
    # This is the normal notes-only branch, not a new graphic generation branch.
    visual_reuse_path = root / 's1/mooc/no-visual-change-revision/actual-visual-reuse.json'
    visual_reuse = _read(visual_reuse_path)
    visual_fields = ['page_id', 'unitId', 'title', 'purpose', 'visualKind',
                     'visualDescription', 'visualObjects', 'actions', 'claims']
    if (visual_reuse['actualBeforeTaskId'] != task['baseTaskId']
            or visual_reuse['actualCurrentTaskId'] != task['id']
            or visual_reuse['actualComparedVisualFields'] != visual_fields
            or visual_reuse['actualAllVisualFieldsEqual'] is not True
            or visual_reuse['actualPptBodyPartsBytesEqual'] is not True):
        raise ValueError('The actual S1 no-visual-change record differs from this exact edit.')
    for previous, current in zip(before['pages'], joint['pages']):
        if any(previous.get(key) != current.get(key) for key in visual_fields):
            raise ValueError('A current visual field changed outside the explicit notes-only branch.')
    for version in visual_reuse['actualOriginalVersions']:
        source = Path(version['path']).resolve()
        if not source.is_relative_to(persistent):
            raise ValueError('An original graphic version is outside persistent storage.')
        actual = _stamp(source)
        if actual['bytes'] != version['bytes'] or actual['modifiedNs'] != version['modifiedNs']:
            raise ValueError('An actual originally reviewed source version changed: ' + str(source))
        base_protected[str(source)] = actual
    legacy_source_deck=Path(base_selected['ppt']['selectedPptx']).resolve()
    marker=visual_reuse.get('actualPptSourceSelectionMethod')
    if marker=='actual_Root_reviewed_owned_quality_PPT_and_normal_outputs':
        from .selected_parameterized_math import _reviewed_owned_quality_context
        quality=_reviewed_owned_quality_context(base,code,base_selected,base_paths)
        version=visual_reuse['actualCurrentReviewedPpt']
        if quality is None or _stamp(version['path'])!=version:
            raise ValueError('The current reviewed source PPT version is absent or changed.')
        source_deck=Path(quality[0]['actualComposition']['ppt']).resolve()
        if source_deck!=Path(version['path']).resolve():
            raise ValueError('The current S5 PPT source differs from the genuine S1 quality context.')
    elif marker in {None,'legacy_selected_PPT_with_original_body_validation'}:
        source_deck=legacy_source_deck
        if marker is not None and _stamp(source_deck)!=visual_reuse['actualCurrentReviewedPpt']:
            raise ValueError('The original legacy selected PPT changed.')
    else:raise ValueError('The current S5 PPT source-selection marker is unknown.')
    producer_deck = Path(base_selected['ppt']['actualSourcePptx']).resolve()
    def same_non_notes_parts(left, right):
        with zipfile.ZipFile(left) as a, zipfile.ZipFile(right) as b:
            if set(a.namelist()) != set(b.namelist()):
                raise ValueError('The actual PPT package member set changed.')
            changed_parts = [name for name in a.namelist()
                             if not name.startswith('ppt/notesSlides/') and a.read(name) != b.read(name)]
            if changed_parts:
                raise ValueError('Actual PPT non-notes package bytes changed: ' + ', '.join(changed_parts))
    for left, right in [(source_deck, producer_deck), (source_deck, selected_deck), (selected_deck, deck)]:
        same_non_notes_parts(left, right)
    image_dir = Path(base_selected['ppt']['actualImages']).resolve()
    images = [image_dir / f'slide_{pid:03d}.png' for pid in page_ids]
    if [Path(x).resolve() for x in visual_reuse['actualImagesRetained']] != [x.resolve() for x in images]:
        raise ValueError('The S1 retained image list differs from the actually selected base images.')
    for pid, image in zip(page_ids, images):
        original_slide = Path(old_pages[pid]['actualSourceSlide']).resolve()
        if (not image.is_file() or not image.is_relative_to(persistent)
                or not _same(image, original_slide)
                or image.stat().st_mtime_ns != original_slide.stat().st_mtime_ns):
            raise ValueError('The retained actual PNG differs from the current mixed page source.')
    write_json(work / 'actual-no-rerender-ppt-image-reuse.json', {
        'actualCurrentPptx': str(deck), 'actualSelectedPptx': str(selected_deck),
        'actualDirectBasePptx': str(source_deck), 'actualOriginalProducerPptx': str(producer_deck),
        'actualRetainedLegacyPptPointer':str(legacy_source_deck), 'actualCurrentSourceSelectionMethod':marker,
        'actualS1VisualReuse': str(visual_reuse_path), 'actualImages': list(map(str, images)),
        'actualNonNotesZipMembersDirectBytesEqual': True,
        'actualRetainedPngsDirectBytesAndMtimesEqualToCurrentMixed': True,
        'actualNewPptRenderingOrImageGeneration': False})
    source_versions = {}
    for file in [paths['selection'], *map(Path, base_selected['math']['selectedFinalRenders'].values())]:
        source_versions[str(Path(file).resolve())] = _stamp(file)
    for item in timeline['pages']:
        pid = item['page_id']; old = old_pages[pid]
        declared = [Path(item['wav_path']), Path(item['wav_path']).with_suffix('.words.json'),
                    avatar_dir / f'page_{pid:03d}.mp4', Path(old['actualSourceSegment']),
                    Path(old['actualSourceSlide']), Path(old['alignment'])]
        if pid in changed:
            avatar = avatar_dir / f'page_{pid:03d}.mp4'
            declared += [avatar.with_suffix('.input.json'), avatar.with_suffix('.normalization.json'),
                         avatar_dir / 'raw' / avatar.name,
                         avatar_dir / 'raw' / f'page_{pid:03d}.audio.wav',
                         avatar_dir / 'raw' / f'page_{pid:03d}-actual-generation.json']
        for file in declared:
            if not file.resolve().is_relative_to(persistent):
                raise ValueError('A declared S5 source is outside persistent storage.')
            source_versions[str(file.resolve())] = _stamp(file)
    inputs = {'taskId': task['id'], 'directBaseTaskId': task['baseTaskId'], 'actualPlan': plan,
        'actualPageSourceVersions': source_versions,
        'actualRuntimeCodeVersions': [_stamp(Path(__file__)),
            *[_stamp(Path(sys.modules[name].__file__)) for name in
              [PPTVideoComposer.__module__, ComposeAgent.__module__, burn_captions.__module__, map_avatar_box.__module__]]],
        'currentSpeechFiles': {k: _stamp(paths[k]) for k in ['audio', 'timeline', 'words', 'subtitles']},
        'currentPptx': _stamp(deck), 'selectedPptx': _stamp(selected_deck), 'actualS4Scope': avatar_scope, 'actualS3Scope': speech_scope,
        'actualBaseSelection': base_selected, 'actualBaseCurrentMixed': current_mixed,
        'actualChangedPages': sorted(changed), 'actualFrameClock': clock,
        'actualBboxPolicy': _read(bbox_file), 'actualCaptionFonts': [_stamp(cjk), _stamp(latin)]}
    checkpoint = work / 'actual-composition-input.json'
    final = root / 'runtime' / code / 's5_output/final_video.mp4'
    produced_path = work / 'actual-produced-business-revision.json'
    mixed_path = root / 's5' / code / 'mooc-manim/mixed-course.json'
    source_maintenance=None
    if checkpoint.exists() and _read(checkpoint) != inputs:
        receipt=work/'actual-approved-S5-role-correction-maintenance.json'
        if not receipt.is_file():raise ValueError('Existing normal S5 artifacts differ; preserve them without an approved exact source correction.')
        maintenance=_read(receipt);previous=_read(checkpoint);old_identity=copy.deepcopy(previous);new_identity=copy.deepcopy(inputs)
        self_path=str(Path(__file__).resolve())
        old_self=[r for r in old_identity['actualRuntimeCodeVersions']if r['path']==self_path]
        new_self=[r for r in new_identity['actualRuntimeCodeVersions']if r['path']==self_path]
        if len(old_self)!=1 or len(new_self)!=1:raise ValueError('The exact S5 self-code version role is missing.')
        old_identity['actualRuntimeCodeVersions']=[r for r in old_identity['actualRuntimeCodeVersions']if r['path']!=self_path]
        new_identity['actualRuntimeCodeVersions']=[r for r in new_identity['actualRuntimeCodeVersions']if r['path']!=self_path]
        if(old_identity!=new_identity or maintenance.get('actualTaskId')!=task['id']or
           maintenance.get('actualOperationId')!=task['inputs']['actualMoocOperationId']or
           maintenance.get('actualReason')!='exact_owned_quality_normalized_result_role_KeyError_correction'or
           maintenance.get('actualBeforeCheckpoint')!=_stamp(checkpoint)or
           maintenance.get('actualBeforeSelfCode')!=old_self[0]or maintenance.get('actualCurrentSelfCode')!=new_self[0]or
           _stamp(maintenance['actualRetainedBeforeSelfCode']['path'])!=maintenance['actualRetainedBeforeSelfCode']or
           any(maintenance['actualRetainedBeforeSelfCode'].get(k)!=old_self[0][k]for k in['bytes','modifiedNs'])or
           maintenance.get('actualOtherInputsOrMediaChanged')is not False or final.exists()or produced_path.exists()):
            raise ValueError('The approved S5 source maintenance is not the sole exact self-code change with no final production.')
        partial=maintenance.get('actualPartialSegmentVersions')
        if not isinstance(partial,dict)or not partial:raise ValueError('The actual prior partial page versions were not preserved.')
        for name,version in partial.items():
            path=Path(name).resolve()
            if not path.is_relative_to(work/'segments')or _stamp(path)!=version:
                raise ValueError('A prior actual partial segment changed during source maintenance.')
        retained=work/'source-maintenance-role-correction-v1/actual-original-composition-input.json'
        retained.parent.mkdir(parents=True,exist_ok=True)
        if retained.exists():
            if not _same(checkpoint,retained)or retained.stat().st_mtime_ns!=checkpoint.stat().st_mtime_ns:raise ValueError('Retained original S5 checkpoint differs.')
        else:shutil.copy2(checkpoint,retained)
        checkpoint=retained.parent/'actual-composition-input-new-approved-code.json'
        if checkpoint.exists():
            if _read(checkpoint)!=inputs:raise ValueError('Existing new source-maintenance input differs.')
        else:write_json(checkpoint,inputs)
        source_maintenance={'actualApprovalReceipt':_stamp(receipt),'actualOriginalCheckpoint':_stamp(retained),
            'actualCurrentCheckpoint':_stamp(checkpoint),'actualOnlySelfCodeChanged':True,'actualPriorPartialSegmentsNotRegenerated':True}
    if not checkpoint.exists():
        write_json(checkpoint, inputs)
    if final.exists():
        if not produced_path.is_file() or not mixed_path.is_file():
            raise ValueError('An existing final candidate lacks its completed actual production record.')
        produced = _read(produced_path)
        if _stamp(final) != produced['actualFinalFile']:
            raise ValueError('The existing candidate differs from its actual production version.')
        verify_global_video_frame_clock(final, clock, str(ffmpeg), attempt)
        return produced['actualRunnerResult']

    records = []; clips = []; boundaries = []; owned_math_units = {}
    if progress:
        progress(0, len(page_ids) + 2, None, '复用已核对原图并按真实PCM增量合成')
    base_items = {p['page_id']: p for p in original_timeline['pages']}
    for item in timeline['pages']:
        pid = item['page_id']; n = frame_rows[pid]['frameCount']; old = old_pages[pid]
        source_segment = Path(old['actualSourceSegment']).resolve()
        source_slide = Path(old['actualSourceSlide']).resolve()
        source_audio = Path(base_items[pid]['wav_path']).resolve()
        avatar = avatar_dir / f'page_{pid:03d}.mp4'
        base_avatar = base / 'runtime' / code / 's4_output/avatars' / avatar.name
        for file in [source_segment, source_slide, source_audio, base_avatar, Path(old['actualSourceAudio'])]:
            if not file.is_file() or not file.is_relative_to(persistent):
                raise FileNotFoundError('A selected direct-base actual source is unavailable: ' + str(file))
            base_protected[str(file)] = _stamp(file)
        if Path(old['actualSourceAudio']).resolve() != source_audio:
            raise ValueError('The current base mixed page is tied to another selected page PCM.')
        face_probe = probe(avatar)
        if ([face_probe['width'], face_probe['height']] != [512, 512]
                or Fraction(face_probe['avg_frame_rate']) != 30
                or abs(int(face_probe['nb_read_frames']) - n) > 1):
            raise ValueError('The real normalized avatar differs from the current global allocation by more than one frame.')
        segment = work / 'segments' / f'page_{pid:03d}.mp4'
        page = next(p for p in joint['pages'] if p['page_id'] == pid)
        raw_word_file = Path(item['wav_path']).with_suffix('.words.json')
        raw_page_words = _read(raw_word_file)
        page_captions = [r for r in captions if r['start'] >= float(item['start_time']) - 1e-6
                         and r['end'] <= float(item['end_time']) + 1e-6]
        if [r['text'] for r in page_captions] != [q['text'] for q in page['sentences']]:
            raise ValueError('The current page SRT is not its actual sentence sequence.')
        inherited_alignment = _read(old['alignment'])
        if pid not in changed:
            base_word_file = source_audio.with_suffix('.words.json')
            if not _same(raw_word_file, base_word_file):
                raise ValueError('The retained page raw ASR record is not byte-identical to its direct base.')
        steps = copy.deepcopy(inherited_alignment['steps']) if pid not in changed else []
        if page['visualKind'] == 'manim' and [q['id'] for q in steps] != [q['id'] for q in page['actions']]:
            raise ValueError('Retained mathematical local actions differ from the current unchanged page.')
        alignment_file = work / f'page-{pid:03d}-actual-word-alignment.json'
        alignment = {'duration': float(item['duration']), 'steps': steps,
            'sentences': [{'id': q['id'], 'text': q['text'],
                'start': r['start'] - float(item['start_time']), 'end': r['end'] - float(item['start_time']),
                'actualGlobalStart': r['start'], 'actualGlobalEnd': r['end']}
                for q, r in zip(page['sentences'], page_captions)],
            'words': raw_page_words['words'], 'wordRecord': str(raw_word_file),
            'realSpeechMeasured': True, 'source': raw_page_words['method'],
            'actualSelectedMediaManifest': str(paths['selection']),
            'actualDirectBaseAlignmentRetained': str(old['alignment']) if pid not in changed else None,
            'actualRawAsrUnmodified': True, 'actualCurrentGlobalSrtRebased': True,
            'actualMathematicalLocalStepsReusedWithoutRetiming': pid not in changed and page['visualKind'] == 'manim',
            'method': 'actual current raw ASR plus exact current PCM/SRT; unchanged mathematical local steps retained',
            'finalVideoSynchronizationAcceptance': 'pending'}
        if pid not in changed and 'bindings' in inherited_alignment:
            alignment['bindings'] = copy.deepcopy(inherited_alignment['bindings'])
        write_json(alignment_file, alignment)
        record = {'page': pid, 'unitId': page['unitId'], 'alignment': str(alignment_file),
            'kind': old['kind'], 'duration': item['duration'], 'globalStart': item['start_time'],
            'actualSourceAudio': str(item['wav_path']), 'actualSourceAvatar': str(avatar),
            'actualSourceSlide': str(images[pid - 1]), 'globalPcmFrameAllocation': frame_rows[pid],
            'finalVideoViewport': {'x': 40, 'y': 31, 'width': 1419, 'height': 798},
            'actualDirectBaseMixedPage': copy.deepcopy(old), 'actualOriginalLipAndFinalChecksNotTransferred': True}
        if page['visualKind'] == 'manim':
            baseline_page = next(p for p in before['pages'] if p['page_id'] == pid)
            current_render = selected_math_render(base, code, baseline_page, base_items[pid])
            selected_result = Path(base_selected['math']['selectedFinalRenders'][page['unitId']]).resolve()
            if Path(current_render['selectedMediaResult']).resolve() != selected_result:
                raise ValueError('The actual selected mathematical adapter returned another version.')
            if 'actualQualityMathematicalResult' in old:
                declared_result = Path(old['actualQualityMathematicalResult']).resolve()
                relation = 'explicit_current_mixed_quality_mathematical_result'
            elif 'selectedMediaResult'in old['render']:
                declared_result = Path(old['render']['selectedMediaResult']).resolve()
                relation = 'explicit_current_mixed_render_selected_media_result'
            else:
                from .selected_parameterized_math import _reviewed_owned_quality_context
                exact_quality=_reviewed_owned_quality_context(base,code,base_selected,base_paths)
                if exact_quality is None:raise ValueError('Current mixed has no declared selected result or genuine owned-quality result role.')
                declared_result=Path(exact_quality[0]['actualMathematicalUnits'][page['unitId']]['actualNormalizedResult']).resolve()
                original_value=_read(declared_result)
                for key in['source','input','timing','renderEvents','video','keyframe','sourceAudio','sourceWords']:
                    if Path(old['render'][key]).resolve()!=Path(original_value[key]).resolve():
                        raise ValueError('Current mixed raw render differs from its exact Root-reviewed normalized result.')
                relation='exact_genuine_owned_quality_prepared_normalized_result_role_with_raw_render_files_verified'
            if declared_result != selected_result:
                raise ValueError('The current composed base page points to another selected mathematical version.')
            if (current_render['sourceAudio'] != base_items[pid]['wav_path']
                    or not _same(current_render['sourceAudio'], item['wav_path'])):
                raise ValueError('The retained mathematical program is not tied to byte-identical actual page PCM.')
            active=copy.deepcopy(current_render);copy_map={}
            owned_dir=work/'owned-math'/page['unitId'];owned_dir.mkdir(parents=True,exist_ok=True)
            for key,filename in [('video','unchanged-animation.mp4'),('source','source.py'),('renderedTiming','rendered-events.json')]:
                original=Path(current_render[key]).resolve();owned=owned_dir/filename
                if owned.exists():
                    if not _same(original,owned)or original.stat().st_mtime_ns!=owned.stat().st_mtime_ns:
                        raise ValueError('An existing owned mathematical activity copy differs from its actual base.')
                else:shutil.copy2(original,owned)
                if not _same(original,owned)or original.stat().st_mtime_ns!=owned.stat().st_mtime_ns:
                    raise ValueError('The actual current mathematical activity copy lost original bytes/ns.')
                active[key]=str(owned);copy_map[key]={'source':_stamp(original),'destination':_stamp(owned),
                    'directBytesEqual':True,'modifiedNsEqual':True}
            active.update(actualNormalRetainedMathSourceRegistry=str(work/'actual-current-owned-math-sources.json'),
                actualWordAlignment=str(alignment_file),actualRendererReexecuted=False,actualInheritedGlobalFieldsAreBaseHistory=True)
            from .selected_native_components import selected_actual_alignment
            reviewed_alignment=selected_actual_alignment(base,code,baseline_page,base_items[pid],current_render)
            if reviewed_alignment['words']!=raw_page_words['words']:
                raise ValueError('Current raw words differ from the actual reviewed mathematical source alignment.')
            alignment['actualOriginalMixedAlignmentHistory']=copy.deepcopy(inherited_alignment)
            alignment['actualOriginalReviewedRendererAlignment']=copy.deepcopy(reviewed_alignment)
            alignment['steps']=copy.deepcopy(reviewed_alignment['steps'])
            alignment['bindings']=copy.deepcopy(reviewed_alignment['bindings'])
            real_events=_read(current_render['renderedTiming'])['events']
            if [e['id']for e in real_events]!=[a['id']for a in page['actions']]:
                raise ValueError('Current reviewed renderer event action set differs.')
            for action,step,binding,event in zip(page['actions'],alignment['steps'],alignment['bindings'],real_events):
                if action['id']!=step['id']or action['id']!=binding['actionId']:
                    raise ValueError('Current reviewed timing/action binding order differs.')
                if 'actualRendererStartFrame'in event:actual_start=event['actualRendererStartFrame']
                elif 'actualRenderStart'in event:actual_start=round(Fraction(str(event['actualRenderStart']))*30)
                else:raise ValueError('Current actual renderer has no measured local start frame.')
                local=actual_start
                from .mooc_normal_retained_math import _binding_word
                actual_word_start,actual_word_index,actual_word_schema=_binding_word(binding,raw_page_words['words'])
                binding['actualOriginalReviewedBinding']=copy.deepcopy(binding)
                binding.update(wordSource=str(raw_word_file),scheduledLocalCueFrame=local,
                    scheduledGlobalCueFrame=frame_rows[pid]['globalStartFrame']+local,
                    actualASRWordStart=actual_word_start,actualSourceWordIndex=actual_word_index,
                    actualSourceWordIndexMethod=actual_word_schema,
                    actualAudioGlobalWordSeconds=float(item['start_time'])+actual_word_start,
                    actualCurrentVisualCueSource=current_render['renderedTiming'],actualAsrWordStartChanged=False)
                step['actualOriginalReviewedStep']=copy.deepcopy(step)
                step['scheduledLocalCueFrame']=local
                step['scheduledGlobalCueFrame']=frame_rows[pid]['globalStartFrame']+local
            alignment['actualMathematicalTiming']=current_render['timing']
            alignment['actualOriginalReviewedTimingSourceRetained']=True
            alignment['actualCurrentGlobalFrameProjectionUsesActualPCM']=True
            write_json(alignment_file,alignment)
            record['render'] = active
            unit_versions={str(alignment_file):_stamp(alignment_file),str(Path(item['wav_path']).resolve()):_stamp(item['wav_path']),
                str(raw_word_file.resolve()):_stamp(raw_word_file),str(selected_result):_stamp(selected_result)}
            for pair in copy_map.values():
                for version in[pair['source'],pair['destination']]:unit_versions[version['path']]=version
            owned_math_units[page['unitId']]={'page':pid,'unitId':page['unitId'],
                'actualOriginalSelectedResult':_stamp(selected_result),'actualOriginalReviewedRender':copy.deepcopy(current_render),
                'actualCurrentRender':active,'actualCurrentWave':str(Path(item['wav_path']).resolve()),
                'actualCurrentWords':str(raw_word_file.resolve()),'actualCurrentWordAlignment':str(alignment_file),
                'actualCopies':copy_map,'actualSourceFileVersions':unit_versions,
                'actualInheritedGlobalFieldsAreBaseHistory':True,'actualRendererReexecuted':False}
            record['actualSelectedMathToCurrentBaseSegment'] = {
                'actualRelation': relation, 'actualCurrentMixed': str(current_mixed_path),
                'actualCurrentSourceSegment': str(source_segment),
                'actualSelectedResult': str(selected_result),
                'actualSelectedMathematicalVideo': current_render['video'],
                'actualCurrentMixedProbe': old['actualProbe']}
            record['viewport'] = copy.deepcopy(old['viewport'])
            record['renderReused'] = True
            record['actualRenderSourceIsUnchangedDirectBase'] = True
            record['actualInheritedRenderGlobalFieldsAreBaseHistory'] = True
        if pid not in changed:
            if (not _same(item['wav_path'], source_audio)
                    or Path(item['wav_path']).stat().st_mtime_ns != source_audio.stat().st_mtime_ns
                    or not _same(avatar, base_avatar)
                    or avatar.stat().st_mtime_ns != base_avatar.stat().st_mtime_ns):
                raise ValueError('The unchanged page PCM/avatar was not retained directly with original mtime.')
            a, b = cv2.imread(str(images[pid - 1])), cv2.imread(str(source_slide))
            if a is None or b is None or not np.array_equal(a, b):
                raise ValueError(f'Unchanged page {pid} current PPT pixels differ from the selected base composition.')
            source_probe = probe(source_segment)
            if ([source_probe['width'], source_probe['height']] != [1920, 1080]
                    or Fraction(source_probe['avg_frame_rate']) != 30):
                raise ValueError('The actual direct-base segment is not 1080p30.')
            if int(source_probe['nb_read_frames']) != int(old['actualProbe']['nb_read_frames']):
                raise ValueError('The actual source segment frame count differs from the selected current mixed record.')
            delta = n - int(source_probe['nb_read_frames'])
            if abs(delta) > 1:
                raise ValueError('An unchanged segment differs by more than one actual global PCM boundary frame.')
            if not segment.exists():
                if delta == 0:
                    shutil.copy2(source_segment, segment)
                else:
                    filters = (['tpad=stop_mode=clone:stop_duration=0.033333334'] if delta == 1 else [])
                    filters += [f'trim=end_frame={n}', 'setpts=PTS-STARTPTS']
                    execute([ffmpeg, '-nostdin', '-v', 'error', '-i', source_segment, '-vf', ','.join(filters),
                        '-an', '-frames:v', str(n), '-r', '30', '-c:v', 'libx264', '-preset', 'veryfast',
                        '-crf', '20', '-pix_fmt', 'yuv420p', '-threads', '4', segment], f'page-{pid:03d}-boundary')
            if delta == 0 and (not _same(source_segment, segment) or segment.stat().st_mtime_ns != source_segment.stat().st_mtime_ns):
                raise ValueError('An unchanged copied actual segment differs from its selected direct base.')
            record.update(actualOriginalPageSegmentReused=True, actualOriginalComposedSource=_stamp(source_segment),
                          actualTerminalFrameDelta=delta, actualMathSourceAndLocalEventsRetained=old.get('render'))
            if delta:
                boundaries.append({'page': pid, 'source': _stamp(source_segment), 'derived': _stamp(segment),
                                   'terminalFrameDelta': delta, 'interiorEventTimingUnchanged': True})
        else:
            raw = avatar_dir / 'raw' / avatar.name
            snapshot = raw.with_name(raw.stem + '.audio.wav')
            completion = raw.with_name(raw.stem + '-actual-generation.json')
            generation = _read(completion)
            binding = _read(avatar.with_suffix('.input.json'))['input']
            normalization = _read(avatar.with_suffix('.normalization.json'))['input']
            if (generation.get('completed') is not True or binding['taskRoot'] != str(root / 'runtime')
                    or binding['language'] != code or binding['page'] != pid or binding['generationFps'] != 25
                    or abs(float(binding['duration']) - float(item['duration'])) > 1e-6
                    or not _same(snapshot, item['wav_path'])
                    or normalization['rawVideo'] != _stamp(raw) or normalization['audio'] != _stamp(item['wav_path'])
                    or float(normalization['fps']) != 30):
                raise ValueError('The genuinely new avatar is not bound to the exact current page audio.')
            raw_probe = probe(raw)
            if ([raw_probe['width'], raw_probe['height']] != [512, 512]
                    or Fraction(raw_probe['avg_frame_rate']) != 25
                    or float(raw_probe['duration']) < float(item['duration']) - .05):
                raise ValueError('The actual new native source lacks the original model geometry, rate or required speech length.')
            record.update(actualNewNativeGenerationRecord=str(completion), actualNewAvatarBinding=binding,
                          actualNormalizationInput=normalization, actualOriginalPageSegmentReused=False)
            if not segment.exists():
                template = work / 'templates' / f'page_{pid:03d}.png'
                composer = PPTVideoComposer(ComposeConfig(str(deck), str(avatar), str(segment), [], 0))
                try:
                    composer.load_ppt_images(list(map(str, images)))
                    ok, face = composer.cap.read()
                    if not ok:
                        raise ValueError('The genuine normalized new avatar cannot be decoded.')
                    canvas = composer._render_segment_frame(face, SegmentConfig(0, n / 30, pid,
                        'right_bottom', 'small', avatar_box=bbox_map[pid]))
                    rectangle = list(map_avatar_box(bbox_map[pid], 1920, 1080,
                                                   composer.face_w_orig, composer.face_h_orig))
                finally:
                    composer.cap.release()
                if canvas.shape[:2] != (1080, 1920) or rectangle != layout['avatarRegion']:
                    raise ValueError('The actual original composer geometry differs from its selected business policy.')
                if not cv2.imwrite(str(template), canvas):
                    raise RuntimeError('The actual original-business template could not be written.')
                x, y, w, h = rectangle
                actual_avatar_frames = int(face_probe['nb_read_frames'])
                face_filters = ['fps=30']
                if actual_avatar_frames == n - 1:
                    face_filters.append('tpad=stop_mode=clone:stop_duration=0.033333334')
                face_filters += [f'trim=end_frame={n}', 'setpts=PTS-STARTPTS',
                                 f'scale={w}:{h}:flags=lanczos', 'setsar=1']
                filters = '[1:v]' + ','.join(face_filters) + '[face];' + f'[0:v][face]overlay={x}:{y}:shortest=1,format=yuv420p[v]'
                execute([ffmpeg, '-nostdin', '-v', 'error', '-loop', '1', '-framerate', '30', '-i', template,
                    '-i', avatar, '-filter_complex_threads', '2', '-filter_complex', filters,
                    '-map', '[v]', '-an', '-frames:v', str(n), '-r', '30', '-c:v', 'libx264',
                    '-preset', 'veryfast', '-crf', '20', '-threads', '4', segment], f'page-{pid:03d}-composition')
                record.update(actualBusinessTemplate=str(template), actualAvatarRectangle=rectangle,
                              actualAvatarTerminalFrameDelta=n - actual_avatar_frames)
        actual_probe = probe(segment)
        if ([actual_probe['width'], actual_probe['height']] != [1920, 1080]
                or Fraction(actual_probe['avg_frame_rate']) != 30 or int(actual_probe['nb_read_frames']) != n):
            raise ValueError('The actually composed/copied segment differs from its exact global PCM frame allocation.')
        record.update(actualSourceSegment=str(segment), actualComposedVideo=str(segment), actualProbe=actual_probe,
                      inputPlayback='single pass; only explicitly recorded terminal one-frame correction')
        records.append(record); clips.append(str(segment))
        write_json(work / 'actual-page-records.json', records)
        if progress:
            progress(len(records), len(page_ids) + 2, pid, '实际变化页已合成或直属原片段已验证复用')
    before_captions = work / 'before-captions.mp4'
    compose = ComposeAgent(workspace_root=str(root / 'runtime'))
    if progress:
        progress(len(page_ids), len(page_ids) + 2, None, '按实际全局PCM帧钟合成完整视频')
    if not before_captions.exists():
        try:
            compose._concat_videos(clips, str(before_captions), str(paths['audio']),
                                   frame_counts=[frame_rows[p]['frameCount'] for p in page_ids])
        except subprocess.CalledProcessError as error:
            (attempt / 'actual-concat-captured-stderr.log').write_bytes(error.stderr or b'')
            (attempt / 'actual-concat-captured-stdout.log').write_bytes(error.stdout or b'')
            raise
    if int(probe(before_captions)['nb_read_frames']) != clock['totalFrames']:
        raise ValueError('Actual full concatenation has another frame count.')
    final.parent.mkdir(parents=True, exist_ok=True)
    if progress:
        progress(len(page_ids) + 1, len(page_ids) + 2, None, '按当前真实SRT呈现CJK和Times字幕')
    burn_captions(before_captions, paths['subtitles'], final, bbox_map, paths['audio'],
                  ComposeAgent._subtitle_horizontal_bounds, ComposeAgent._wrap_subtitle)
    actual_clock = verify_global_video_frame_clock(final, clock, str(ffmpeg), work)
    for path, version in source_versions.items():
        if _stamp(path) != version:
            raise ValueError('A current page input changed during actual S5: ' + path)
    for path, stamp in base_protected.items():
        if _stamp(path) != stamp:
            raise ValueError('A selected direct-base original changed during composition: ' + path)
    mixed = {'schemaVersion': 2, 'taskId': task['id'], 'contentRevision': narrative['revision'],
        'planRevision': joint['planRevision'], 'pages': records, 'video': str(final),
        'actualProducedRecord': str(produced_path), 'actualFinalLayout': layout,
        'sourceTiming': 'current actual complete PCM, retained/new raw word times and current SRT',
        'actualBaseSelectedManifest': str(base_paths['selection']), 'actualBaseCurrentMixed': str(current_mixed_path),
        'finalVideoSyncAcceptance': 'pending_independent_final_video_measurement', 'teacherAcceptance': 'pending_user'}
    mixed_path.parent.mkdir(parents=True, exist_ok=True)
    if mixed_path.exists():
        retained_mixed = work / 'retained-cloned-mixed-course.before.json'
        if retained_mixed.exists():
            raise ValueError('The existing canonical mixed record already has a retained predecessor; inspect it before replacing.')
        shutil.copy2(mixed_path, retained_mixed)
        mixed['actualPreviousClonedManifestRetained'] = str(retained_mixed)
    write_json(mixed_path, mixed)
    result = {'output_path': str(final), 'total_pages': len(records), 'composed_segments': len(records),
        'file_size_mb': round(final.stat().st_size / 1024 / 1024, 2), 'mooc_manifest': str(mixed_path),
        'explicitActualProducedRecord': str(produced_path), 'actualPptxUsed': str(deck),
        'actualBeforeCaptions': str(before_captions),
        'actualSelectedSpeechManifest': str(paths['selection']), 'actualGlobalPcmFrameClock': str(work / 'actual-global-pcm-frame-clock.json'),
        'actualFinalPacketClock': str(work / 'actual-final-global-frame-clock.json'),
        'actualNewPageEncodes': sorted(changed), 'actualFinalAcceptance': 'pending',
        'lipSyncAcceptance': 'pending_actual_new_final_measurement', 'teacherAcceptance': 'pending_user'}
    registry=work/'actual-current-owned-math-sources.json'
    registry_versions={str(paths['selection'].resolve()):_stamp(paths['selection']),
        str(base_paths['selection'].resolve()):_stamp(base_paths['selection']),
        str((root/'s3/normal-sentence-revision/actual-edit-plan.json').resolve()):_stamp(root/'s3/normal-sentence-revision/actual-edit-plan.json')}
    for unit in owned_math_units.values():registry_versions.update(unit['actualSourceFileVersions'])
    write_json(registry,{'schema':'actual-normal-owned-math-copy-registry-v1','actualTaskId':task['id'],
        'actualDirectBaseTaskId':task['baseTaskId'],'actualOperationId':task['inputs']['actualMoocOperationId'],
        'actualNormalPlanVersion':_stamp(root/'s3/normal-sentence-revision/actual-edit-plan.json'),
        'actualCurrentSelectedSpeechVersion':_stamp(paths['selection']),'actualUnits':owned_math_units,
        'actualSourceFileVersions':registry_versions,'actualRendererReexecuted':False,'actualFinalAcceptanceTransferred':False})
    if source_maintenance is not None:
        for name,version in _read(work/'actual-approved-S5-role-correction-maintenance.json')['actualPartialSegmentVersions'].items():
            if _stamp(name)!=version:raise ValueError('An actual existing partial page was modified instead of reused.')
    produced = {'actualTaskId': task['id'], 'actualDirectBaseTaskId': task['baseTaskId'], 'output': str(final),
        'actualFinalFile': _stamp(final), 'selectedVoice': str(paths['directory']),
        'actualInputContract':str(checkpoint),'actualSourceMaintenance':source_maintenance,
        'actualPptx': str(deck), 'actualFullAudio': str(paths['audio']), 'actualSubtitles': str(paths['subtitles']),
        'actualBboxMap': str(bbox_file), 'pages': records, 'actualChangedPages': sorted(changed),
        'actualOneFrameBoundaryDerivatives': boundaries, 'actualFinalClock': actual_clock,
        'actualDirectBaseOriginalsSizeAndMtimePreserved': list(base_protected),
        'actualBaseLipResultRetained': copy.deepcopy(base_selected['composition'].get('lipSyncAcceptance')),
        'actualBaseUserDeliveryExceptionsRetained': copy.deepcopy(base_selected.get('userApprovedDeliveryExceptions')),
        'actualNoNewTtsAsrAvatarOrMathInferenceDuringS5': True, 'actualRunnerResult': result,
        'actualOwnedMathSourceRecord':_stamp(registry),
        'actualFinalIndependentAudioVisualAndLipChecks': 'pending', 'teacherAcceptance': 'pending_user'}
    write_json(produced_path, produced)
    if progress:
        progress(len(page_ids) + 2, len(page_ids) + 2, None, '真实完整候选视频已生成，最终审阅状态待定')
    return result


def compose_qualified_component_revision(runner, task, root, code, plan, progress=None):
    """Assemble qualified same-request components; do not write selection, QA or store."""
    from datetime import datetime, timezone
    from app.config import configured_persistent_storage_root
    from app.mooc_qualified_revision_assets import (
        qualified_component_revision_plan, validate_qualified_current_math, _qpath)

    root = Path(root).resolve()
    persistent = configured_persistent_storage_root().resolve()
    if root.name != task['id'] or not root.is_relative_to(persistent):
        raise ValueError('Qualified S5 root differs from the actual task or persistent root.')
    actual_plan = qualified_component_revision_plan(runner, task, root)
    if actual_plan != plan or plan['protocol'] != 'actual_same_request_qualified_component_revision_v1':
        raise ValueError('The actual live qualified component plan differs from this invocation.')
    if plan['currentTaskId'] != task['id'] or plan['baseTaskId'] != task['baseTaskId']:
        raise ValueError('The qualified plan belongs to another direct task revision.')
    if os.environ.get('CUDA_VISIBLE_DEVICES') != '':
        raise RuntimeError('Qualified S5 requires explicit CPU execution with no CUDA device visible.')
    for key in ['TMPDIR', 'TMP', 'TEMP', 'XDG_CACHE_HOME']:
        directory = Path(os.environ[key])
        if (not directory.is_absolute() or not directory.resolve().is_relative_to(persistent)
                or not directory.is_dir() or not os.access(directory, os.W_OK)):
            raise ValueError('The qualified worker needs an explicit writable persistent directory: ' + key)
    from app.selected_media import selected_speech_paths
    from app.selected_native_components import global_pcm_frame_clock, verify_global_video_frame_clock
    from app.mooc_caption_review import read_srt
    from app.mooc_manim import write_json
    from app.avatar_layout import map_avatar_box
    from app.caption_overlay import burn_captions, caption_font_coverage
    from agents.s5_video_composer import PPTVideoComposer, ComposeConfig, SegmentConfig
    from agents.s5_compose_agent import ComposeAgent
    from pptx import Presentation
    import cv2
    operation_id = plan['actualOperationId']
    base = root.parent / task['baseTaskId']
    paths = selected_speech_paths(root, code)
    base_paths = selected_speech_paths(base, code)
    if Path(plan['actualBaseSelection']).resolve() != base_paths['selection'].resolve():
        raise ValueError('The plan does not reference the actual direct-base selected manifest.')
    base_selected = _read(base_paths['selection'])
    base_mixed_path = Path(base_selected['composition']['actualManifest']).resolve()
    if Path(plan['actualBaseMixed']).resolve() != base_mixed_path:
        raise ValueError('The qualified plan does not reference the base currently selected mixed record.')
    base_mixed = _read(base_mixed_path)
    if (base_mixed['taskId'] != task['baseTaskId'] or
            Path(base_mixed['video']).resolve() != Path(base_selected['composition']['actualSelectedOutput']).resolve()):
        raise ValueError('Base selected movie and actual mixed provenance differ.')
    layout = base_mixed['actualFinalLayout']
    if (layout['renderer'] != 'original-business-side-panel' or layout['actualCanvas'] != [1920, 1080]
            or layout['nativePptRegion'] != [40, 31, 1419, 798]
            or layout['avatarRegion'] != [1575, 780, 225, 225]):
        raise ValueError('The actual selected base has a different business layout.')

    versions = {}
    protected_records = {}

    def merge_versions(mapping):
        if not isinstance(mapping, dict):
            raise ValueError('Actual source versions must be a path-to-version mapping.')
        for name, version in mapping.items():
            file = Path(name).resolve()
            if (not Path(name).is_absolute() or not file.is_relative_to(persistent)
                    or not file.is_file() or version != _stamp(file)):
                raise ValueError('An exact qualified source file/version is unavailable: ' + str(file))
            if str(file) in versions and versions[str(file)] != version:
                raise ValueError('Two stages declare different versions of the same actual source.')
            versions[str(file)] = copy.deepcopy(version)

    def asset(name):
        file = Path(name).resolve()
        if str(file) not in versions or versions[str(file)] != _stamp(file):
            raise ValueError('A consumed component is absent from its exact version mapping: ' + str(file))
        return file

    def stage(relative, needs_code=True):
        file = _qpath(root,plan,relative)
        value = _read(file)
        if (value['actualOperationId'] != operation_id or value['actualCurrentTaskId'] != task['id']
                or (needs_code and value['actualCode'] != code)):
            raise ValueError('A completed stage belongs to another operation/task/language: ' + str(file))
        merge_versions(value['actualSourceFileVersions'])
        protected_records[str(file)] = _stamp(file)
        return value

    merge_versions(plan['actualSourceAssetVersions'])
    for key in ['actualBaseSelection', 'actualBaseMixed', 'actualOriginalBeforeSnapshot']:
        asset(plan[key])
    for key in ['actualBeforeJointVersion', 'actualAfterJointVersion']:
        if asset(plan[key]['path']) != Path(plan[key]['path']).resolve() or _stamp(plan[key]['path']) != plan[key]:
            raise ValueError('An exact before/current joint version differs from its plan.')
    plan_path = root / 's1/mooc/qualified-component-revision/actual-revision-plan.json'
    protected_records[str(plan_path)] = _stamp(plan_path)
    speech = stage('s3/qualified-component-revision/actual-produced-speech.json')
    avatars = stage('s4/qualified-component-revision/actual-produced-avatar-sources.json')
    ppt = stage('s1/mooc/qualified-component-revision/actual-produced-current-ppt.json', False)
    maths = stage('s5/' + code + '/qualified-component-revision/actual-produced-current-math.json')
    if speech['actualBaseTaskId'] != task['baseTaskId']:
        raise ValueError('The completed S3 belongs to another direct base.')
    if ppt['actualNotesMatchCurrentAllSentences'] is not True:
        raise ValueError('The PPT stage has not completed its current-sentence note check.')
    validate_qualified_current_math(runner, task, root, plan, maths)
    for key, field in [('audio', 'actualFullWave'), ('timeline', 'actualTimeline'),
                       ('words', 'actualWords'), ('subtitles', 'actualSubtitles')]:
        if paths[key].resolve() != asset(speech[field]):
            raise ValueError('The current selected speech differs from the qualified S3 record.')
    if paths['directory'].resolve() != Path(speech['actualOutputDirectory']).resolve():
        raise ValueError('The current selected speech directory differs from qualified S3.')
    joint_file = asset(plan['actualAfterJointVersion']['path'])
    before_joint_file = asset(plan['actualBeforeJointVersion']['path'])
    if (joint_file != (root / 's1/mooc/joint-plan.json').resolve()
            or before_joint_file != (base / 's1/mooc/joint-plan.json').resolve()):
        raise ValueError('Qualified before/current joint provenance differs from the actual tasks.')
    joint = _read(joint_file)
    before_joint = _read(before_joint_file)
    narrative_file = root / 's1/mooc/narrative.json'
    narrative = _read(narrative_file)
    protected_records[str(narrative_file)] = _stamp(narrative_file)
    timeline = _read(paths['timeline'])
    base_timeline = _read(base_paths['timeline'])
    page_ids = [p['page_id'] for p in joint['pages']]
    if (page_ids != list(range(1, len(page_ids) + 1))
            or page_ids != [p['page_id'] for p in before_joint['pages']]
            or page_ids != [p['page_id'] for p in timeline['pages']]
            or page_ids != [p['page_id'] for p in base_timeline['pages']]):
        raise ValueError('Actual joint and selected PCM pages differ.')
    if ([p['script_text'] for p in joint['pages']] != [p['script_text'] for p in narrative['pages']]
            or [p['script_text'] for p in joint['pages']] != [p['script_text'] for p in timeline['pages']]):
        raise ValueError('Current narrative, joint and complete speech text differ.')

    def page_map(rows, label):
        if not isinstance(rows, list) or [x['page'] for x in rows] != page_ids:
            raise ValueError(label + ' does not contain each current page in order.')
        return {x['page']: x for x in rows}

    planned = page_map(plan['pages'], 'Qualified plan')
    speech_pages = page_map(speech['actualPerPageSources'], 'Qualified S3')
    avatar_pages = page_map(avatars['actualPerPageSources'], 'Qualified S4')
    ppt_pages = page_map(ppt['actualPerPageSources'], 'Qualified PPT')
    math_pages = page_map(maths['actualPerPageSources'], 'Qualified mathematical stage')
    old_pages = page_map(base_mixed['pages'], 'Actual selected base mixed')
    current_pages = {p['page_id']: p for p in joint['pages']}
    prior_pages = {p['page_id']: p for p in before_joint['pages']}
    base_items = {p['page_id']: p for p in base_timeline['pages']}
    changed = plan['actualChangedPages']
    if (len(changed) != len(set(changed)) or not set(changed) <= set(page_ids)
            or changed != sorted(changed)):
        raise ValueError('The explicit pages to encode contain an invalid, duplicated or unordered page.')
    for pid in page_ids:
        entry = planned[pid]
        if entry['actualCurrentJointPage'] != current_pages[pid]:
            raise ValueError('Planned current page content differs from the actual joint.')
        if entry['actualReuseMode'] not in {'base_exact', 'qualified_exact', 'actual_new_render'}:
            raise ValueError('The page has an undeclared component reuse mode.')
        if (entry['actualReuseMode'] == 'base_exact') == (pid in changed):
            raise ValueError('The page encode list differs from explicit component reuse modes.')
        merge_versions(entry['actualOriginalFileVersions'])
    no_page_encodes = not changed
    if no_page_encodes:
        unchanged_fields = ('title', 'purpose', 'visualKind', 'visualDescription',
                            'visualObjects', 'actions', 'script_text')
        for pid in page_ids:
            if planned[pid]['actualReuseMode'] != 'base_exact':
                raise ValueError('An empty page encode list requires every real page to be base-exact.')
            if any(current_pages[pid].get(k) != prior_pages[pid].get(k) for k in unchanged_fields):
                raise ValueError('An empty page encode list cannot contain actual visual, spoken or action changes.')
    for pid, item in speech_pages.items():
        if item['page_id'] != pid:
            raise ValueError('Qualified S3 page aliases differ.')
    for pid in page_ids:
        math = math_pages[pid]['actualMath']
        if math is not None:
            merge_versions(math['actualSourceFileVersions'])
            math_files = [math[k] for k in ['result', 'source', 'input', 'timing', 'renderedTiming',
                'actualOriginalRendererVideo', 'actualDerivationRecord', 'actualWordAlignment',
                'actualCurrentWave', 'actualCurrentWords', 'video']]
            math_files += math['actualIndependentVisualReviews']
            for name in math_files:
                if str(Path(name).resolve()) not in math['actualSourceFileVersions']:
                    raise ValueError('A consumed mathematical source is absent from its own exact version record.')
                asset(name)
            for key in ['video', 'source', 'renderedTiming']:
                if not asset(math[key]).is_relative_to(root):
                    raise ValueError('An active mathematical snapshot source is not owned by this current task: ' + key)
            if math.get('actualRetainedUnchangedAnimationSource') is not None:
                retained_animation = asset(math['actualRetainedUnchangedAnimationSource'])
                if (planned[pid]['actualReuseMode'] != 'base_exact'
                        or not retained_animation.is_relative_to(root)
                        or str(retained_animation) not in math['actualSourceFileVersions']):
                    raise ValueError('Retained valid animation must be an exact owned before-source copy on an unchanged page.')
            if planned[pid]['actualReuseMode'] == 'base_exact':
                selected_result = Path(base_selected['math']['selectedFinalRenders'][current_pages[pid]['unitId']]).resolve()
                if asset(math['result']) != selected_result or math['viewport'] != old_pages[pid]['viewport']:
                    raise ValueError('An unchanged mathematical page differs from the base current selected source/policy.')
    captions = read_srt(paths['subtitles'])
    if not captions or [x['text'] for x in captions] != [s['text'] for p in joint['pages'] for s in p['sentences']]:
        raise ValueError('The actual complete SRT differs from every current sentence.')
    complete_words = _read(paths['words'])
    if not complete_words:
        raise ValueError('The selected complete word record is empty.')
    with wave.open(str(paths['audio'])) as pcm:
        audio_format = (pcm.getnchannels(), pcm.getsampwidth(), pcm.getframerate())
        for item in timeline['pages']:
            with wave.open(str(asset(item['wav_path']))) as page_pcm:
                if (page_pcm.getnchannels(), page_pcm.getsampwidth(), page_pcm.getframerate()) != audio_format:
                    raise ValueError('A qualified page has another PCM format.')
                while True:
                    data = page_pcm.readframes(65536)
                    if not data:
                        break
                    if pcm.readframes(len(data) // (audio_format[0] * audio_format[1])) != data:
                        raise ValueError('Current complete PCM is not the exact qualified page concatenation.')
        if pcm.readframes(1):
            raise ValueError('The current complete PCM has an undeclared tail.')
    clock = global_pcm_frame_clock(timeline, paths['audio'])
    if _read(asset(speech['actualGlobalPcmFrameClock'])) != clock:
        raise ValueError('Qualified S3 and actual recomputed global PCM clocks differ.')
    frame_rows = {x['page']: x for x in clock['pages']}
    for pid in page_ids:
        s = speech_pages[pid]
        frame = frame_rows[pid]
        for key, expected in [('actualPcmStartSample', frame['actualPcmStartSample']),
                              ('actualPcmEndSample', frame['actualPcmEndSample']),
                              ('actualGlobalStartFrame', frame['globalStartFrame']),
                              ('actualGlobalEndFrameExclusive', frame['globalEndFrameExclusive']),
                              ('actualFrames', frame['frameCount'])]:
            if s[key] != expected:
                raise ValueError('A qualified page clock differs from actual PCM: ' + key)
        if asset(s['actualWave']) != Path(timeline['pages'][pid - 1]['wav_path']).resolve():
            raise ValueError('The stage page WAV differs from its actual selected timeline.')
    deck = root / 's3' / code / 'course-with-narration.pptx'
    selected_deck = _read(paths['selection'])['ppt']['selectedPptx']
    stage_deck = asset(ppt['actualPptx'])
    for file in [deck, stage_deck, Path(selected_deck)]:
        if not file.resolve().is_relative_to(root) or not file.is_file():
            raise ValueError('The actual current PPT is not owned by this task.')
        if [s.notes_slide.notes_text_frame.text for s in Presentation(file).slides] != [p['script_text'] for p in joint['pages']]:
            raise ValueError('A current actual PPT note differs from current speech.')
        protected_records[str(file.resolve())] = _stamp(file)
    for left, right in [(deck, stage_deck), (deck, Path(selected_deck))]:
        with zipfile.ZipFile(left) as a, zipfile.ZipFile(right) as b:
            if set(a.namelist()) != set(b.namelist()) or any(
                    a.read(n) != b.read(n) for n in a.namelist() if not n.startswith('ppt/notesSlides/')):
                raise ValueError('Current narrated/selected/PPT-stage visual package parts differ.')
    images = [asset(p) for p in ppt['actualImages']]
    if len(images) != len(page_ids) or any(images[pid - 1] != asset(ppt_pages[pid]['actualCurrentPptImage']) for pid in page_ids):
        raise ValueError('Actual ordered current PPT images differ from the qualified PPT pages.')
    for image in images:
        pixels = cv2.imread(str(image))
        if pixels is None or pixels.shape[:2] != (1080, 1920):
            raise ValueError('A qualified PPT page is not an actual readable 1920x1080 image.')
    bbox_file = asset(layout['sourceBboxes'])
    bbox_map = {int(x['slide_number']): x for x in _read(bbox_file)['bboxes']}
    if set(bbox_map) != set(page_ids):
        raise ValueError('The actual original-business policy lacks an exact current page mapping.')
    work = _qpath(root,plan,Path('s5')/code/'qualified-component-revision')
    work.mkdir(parents=True, exist_ok=True)
    attempt = work / 'attempts' / uuid.uuid4().hex
    attempt.mkdir(parents=True)
    for name in ['tmp', 'cache', 'segments', 'templates']:
        (work / name).mkdir(exist_ok=True)
    for key in ['TMPDIR', 'TMP', 'TEMP']:
        os.environ[key] = str(work / 'tmp')
    os.environ['XDG_CACHE_HOME'] = str(work / 'cache')
    ffmpeg = Path(os.environ['SMARTCOURSE_FFMPEG']).resolve()
    ffprobe = Path(os.environ['SMARTCOURSE_FFPROBE']).resolve()
    cjk = Path(os.environ['SMARTCOURSE_CJK_FONT']).resolve()
    fonts = caption_font_coverage([x['text'] for x in captions], cjk)
    latin = Path(fonts['fonts']['latin_times']).resolve()
    for file in [ffmpeg, ffprobe, cjk, latin]:
        if not file.is_file() or not file.is_relative_to(persistent):
            raise FileNotFoundError('An explicit persistent CPU tool/font is missing: ' + str(file))
        protected_records[str(file)] = _stamp(file)
    for file in [paths['selection'], base_paths['selection'], base_mixed_path, Path(__file__)]:
        protected_records[str(file)] = _stamp(file)
    for module in [PPTVideoComposer.__module__, ComposeAgent.__module__,
                   burn_captions.__module__, map_avatar_box.__module__]:
        file = Path(sys.modules[module].__file__).resolve()
        protected_records[str(file)] = _stamp(file)
    input_record = {'actualOperationId': operation_id, 'actualCurrentTaskId': task['id'],
        'actualBaseTaskId': task['baseTaskId'], 'actualCode': code, 'actualPlan': plan,
        'actualStageRecords': {'speech': speech, 'avatar': avatars, 'ppt': ppt, 'math': maths},
        'actualSourceFileVersions': versions, 'actualRecordVersions': protected_records,
        'actualCurrentFrameClock': clock, 'actualCurrentNarratedPpt': str(deck),
        'actualWorker': {'pid': os.getpid(), 'ppid': os.getppid(), 'argv': [sys.executable, *sys.argv]},
        'actualCpuOnly': True, 'actualCaptionFonts': fonts}
    checkpoint = work / 'actual-S5-component-input.json'
    # Worker process identity is a launch record, not part of input-content identity.
    input_identity = {k: v for k, v in input_record.items() if k != 'actualWorker'}
    if checkpoint.exists() and _read(checkpoint) != input_identity:
        raise ValueError('Existing qualified S5 files belong to another exact input; retain them.')
    if not checkpoint.exists():
        write_json(checkpoint, input_identity)
    write_json(attempt / 'actual-launch.json', input_record['actualWorker'])
    write_json(work / 'actual-S5-recomputed-global-pcm-frame-clock.json', clock)
    final = root / 'runtime' / code / 's5_output/final_video.mp4'
    before_captions = work / 'before-captions.mp4'
    produced_path = work / 'actual-produced-qualified-business.json'
    mixed_path = root / 's5' / code / 'mooc-manim/mixed-course.json'
    if final.exists():
        if not produced_path.is_file() or not mixed_path.is_file():
            raise ValueError('An existing final file lacks its actual completed qualified record.')
        produced = _read(produced_path)
        if (produced['actualOperationId'] != operation_id or produced['actualInput'] != str(checkpoint)
                or produced['actualFinalFile'] != _stamp(final)
                or produced['actualMixedFile'] != _stamp(mixed_path)):
            raise ValueError('The existing final output differs from this exact operation.')
        if any(_stamp(name) != version for name, version in produced['actualOwnedFileVersions'].items()):
            raise ValueError('An actual completed owned output is missing or changed.')
        return produced['actualRunnerResult']

    def execute(command, name):
        argv = list(map(str, command))
        with (attempt / (name + '.log')).open('w') as log:
            process = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT)
            record = {'actualCommand': argv, 'actualPid': process.pid,
                'actualParentPid': os.getpid(), 'actualStartedAt': datetime.now(timezone.utc).isoformat()}
            write_json(attempt / (name + '.process.json'), record)
            result = process.wait()
            record.update(actualExitCode=result, actualFinishedAt=datetime.now(timezone.utc).isoformat())
            write_json(attempt / (name + '.process.json'), record)
            if result:
                raise subprocess.CalledProcessError(result, argv)

    def probe(file):
        response = subprocess.run([str(ffprobe), '-v', 'error', '-select_streams', 'v:0',
            '-count_frames', '-show_entries', 'stream=width,height,avg_frame_rate,nb_read_frames,duration',
            '-of', 'json', str(file)], capture_output=True, text=True, check=True)
        return json.loads(response.stdout)['streams'][0]

    def check_video(file, size, frames):
        value = probe(file)
        if ([value['width'], value['height']] != size or Fraction(value['avg_frame_rate']) != 30
                or int(value['nb_read_frames']) != frames):
            raise ValueError('An actual video differs from its declared size/rate/frame count: ' + str(file))
        return value

    clips = []
    records = []
    terminal_derivatives = []
    if progress:
        progress(0, len(page_ids) + 2, None, '校验同请求组件并按真实PCM组装')
    for pid in page_ids:
        page = current_pages[pid]
        item = timeline['pages'][pid - 1]
        old = old_pages[pid]
        n = frame_rows[pid]['frameCount']
        s, a, p, m = speech_pages[pid], avatar_pages[pid], ppt_pages[pid], math_pages[pid]
        wave_file = asset(s['actualWave'])
        word_file = asset(s['actualRawWordRecord'])
        raw_words = _read(word_file)
        avatar = asset(a['actualNormalizedAvatar'])
        normalization_audio = asset(a['actualNormalizedPageAudio'])
        if not _same(normalization_audio, wave_file):
            raise ValueError('The actual avatar normalization audio differs from current page PCM.')
        drive_scope = a['actualNativeAudioDriveScope']
        if drive_scope not in {'whole_page_native', 'whole_page_native_recorded_input', 'qualified_composite_native_page'}:
            raise ValueError('The actual native audio-driver provenance type is undeclared.')
        native_snapshot = a['actualWholePageNativeAudioSnapshot']
        if drive_scope == 'whole_page_native':
            if native_snapshot is None or not _same(asset(native_snapshot), wave_file):
                raise ValueError('A declared genuine whole-page native audio snapshot differs from current PCM.')
        elif native_snapshot is not None:
            raise ValueError('Recorded-input or composite sources cannot claim a whole-page native snapshot.')
        face_probe = probe(avatar)
        face_count = int(face_probe['nb_read_frames'])
        if ([face_probe['width'], face_probe['height']] != [512, 512]
                or Fraction(face_probe['avg_frame_rate']) != 30 or abs(n - face_count) > 1):
            raise ValueError('A qualified actual avatar differs from its exact current page allocation.')
        math = m['actualMath']
        if (page['visualKind'] == 'manim') != (math is not None):
            raise ValueError('The qualified mathematical stage differs from the current page type.')
        page_captions = [x for x in captions if x['start'] >= item['start_time'] - 1e-6
                         and x['end'] <= item['end_time'] + 1e-6]
        if [x['text'] for x in page_captions] != [x['text'] for x in page['sentences']]:
            raise ValueError('Actual page SRT rows do not preserve the complete current page.')
        alignment_file = work / f'page-{pid:03d}-actual-word-alignment.json'
        if math is not None:
            required = ['result', 'source', 'input', 'timing', 'renderedTiming',
                'actualOriginalRendererVideo', 'actualDerivationRecord', 'actualWordAlignment',
                'actualCurrentWave', 'actualCurrentWords', 'video']
            for key in required:
                asset(math[key])
            for review in math['actualIndependentVisualReviews']:
                asset(review)
            if not math['actualIndependentVisualReviews']:
                raise ValueError('Actual mathematical review sources are missing.')
            if asset(math['actualCurrentWave']) != wave_file or asset(math['actualCurrentWords']) != word_file:
                raise ValueError('The actual reviewed mathematics belongs to another current wave/word source.')
            if math['actualDerivedCfrFrames'] != n:
                raise ValueError('Current mathematical CFR count differs from the real PCM allocation.')
            check_video(asset(math['video']), math['sourceSize'], n)
            check_video(asset(math['actualOriginalRendererVideo']), math['sourceSize'], math['actualOriginalRendererFrames'])
            if math['actualTerminalHoldOrTrimFrames'] != n - math['actualOriginalRendererFrames']:
                raise ValueError('The actual renderer count and explicit terminal derivative disagree.')
            aligned = _read(asset(math['actualWordAlignment']))
            if ([x['id'] for x in aligned['steps']] != [x['id'] for x in page['actions']]
                    or aligned['words'] != raw_words['words']
                    or abs(float(aligned['duration']) - float(item['duration'])) > 1e-6):
                raise ValueError('Actual reviewed math alignment differs from current actions/raw words/PCM.')
            if [(x['id'], x['text']) for x in aligned['sentences']] != [(x['id'], x['text']) for x in page['sentences']]:
                raise ValueError('Actual mathematical alignment does not preserve current sentence identities.')
            if any(abs(x['actualGlobalStart'] - c['start']) > 1e-6 or
                   abs(x['actualGlobalEnd'] - c['end']) > 1e-6 for x, c in zip(aligned['sentences'], page_captions)):
                raise ValueError('Actual mathematical sentence times were not remapped to current PCM/SRT.')
            viewport = math['viewport']
            if (set(viewport) != {'x', 'y', 'width', 'height'} or viewport['x'] < 0 or viewport['y'] < 0
                    or viewport['width'] <= 0 or viewport['height'] <= 0
                    or viewport['x'] + viewport['width'] > 1920 or viewport['y'] + viewport['height'] > 1080):
                raise ValueError('The actual mathematical target viewport is not a declared PPT rectangle.')
            if Fraction(str(viewport['width'])) / Fraction(str(viewport['height'])) != Fraction(*math['sourceSize']):
                raise ValueError('The actual mathematical source and declared PPT target have different aspect ratios.')
            shutil.copy2(asset(math['actualWordAlignment']), alignment_file)
        else:
            aligned = {'duration': item['duration'], 'steps': [], 'words': raw_words['words'],
                'wordRecord': str(word_file), 'realSpeechMeasured': True,
                'sentences': [{'id': q['id'], 'text': q['text'],
                    'start': c['start'] - item['start_time'], 'end': c['end'] - item['start_time'],
                    'actualGlobalStart': c['start'], 'actualGlobalEnd': c['end']}
                    for q, c in zip(page['sentences'], page_captions)],
                'method': 'current original ASR rows and exact existing current SRT; no new alignment inference'}
            write_json(alignment_file, aligned)
        segment = work / 'segments' / f'page_{pid:03d}.mp4'
        page_record_path = work / 'segments' / f'page_{pid:03d}.actual-produced.json'
        page_input = {'page': pid, 'actualOperationId': operation_id,
            'actualPlannedPage': planned[pid], 'actualSpeech': s, 'actualAvatar': a,
            'actualPpt': p, 'actualMath': m, 'actualFrames': n,
            'actualSourceVersions': {k: v for k, v in versions.items()},
            'actualBaseMixedPage': old}
        if segment.exists() or page_record_path.exists():
            if not segment.is_file() or not page_record_path.is_file():
                raise ValueError('An existing qualified page is incomplete; retain and inspect it.')
            cached = _read(page_record_path)
            if cached['actualInput'] != page_input or cached['actualOutput'] != _stamp(segment):
                raise ValueError('An existing qualified page belongs to another actual input/version.')
            record = cached['actualMixedPage']
            check_video(segment, [1920, 1080], n)
        else:
            record = {'page': pid, 'unitId': page['unitId'], 'kind': page['visualKind'],
                'actualOperationId': operation_id, 'alignment': str(alignment_file),
                'duration': item['duration'], 'globalStart': item['start_time'],
                'actualSourceAudio': str(wave_file), 'actualSourceWords': str(word_file),
                'actualSourceSlide': str(images[pid - 1]), 'actualSourceAvatar': str(avatar),
                'actualComponentSourceTaskId': planned[pid]['actualSourceTaskId'],
                'actualComponentReuseMode': planned[pid]['actualReuseMode'],
                'actualNormalizedPageAudio': str(normalization_audio),
                'actualNormalizedAvatarInputProbe': copy.deepcopy(face_probe),
                'actualNormalizedAvatarOriginalVersion': _stamp(avatar),
                'actualAvatarPagePresentationTargetFrames': n,
                'actualNativeAudioDriveScope': drive_scope,
                'actualWholePageNativeAudioSnapshot': native_snapshot,
                'actualOriginalNativeSegmentMap': copy.deepcopy(a['actualOriginalNativeSegmentMap']),
                'actualNativeSourceQualificationRecord': copy.deepcopy(a),
                'globalPcmFrameAllocation': frame_rows[pid],
                'finalVideoViewport': copy.deepcopy(old['finalVideoViewport']),
                'actualOriginalLipAndFinalChecksNotTransferred': True}
            if math is not None:
                record.update(render=copy.deepcopy(math), viewport=copy.deepcopy(math['viewport']),
                    actualQualityMathematicalResult=math['result'])
            if pid not in changed:
                source_segment = asset(old['actualSourceSegment'])
                for current, original in [(wave_file, asset(base_items[pid]['wav_path'])),
                        (word_file, asset(Path(base_items[pid]['wav_path']).with_suffix('.words.json'))),
                        (avatar, asset(old['actualSourceAvatar'])), (images[pid - 1], asset(old['actualSourceSlide']))]:
                    if not _same(current, original) or current.stat().st_mtime_ns != original.stat().st_mtime_ns:
                        raise ValueError('A base-exact component differs from its real current base bytes/mtime.')
                if (page['script_text'] != prior_pages[pid]['script_text']
                        or page['actions'] != prior_pages[pid]['actions']
                        or page['visualKind'] != prior_pages[pid]['visualKind']):
                    raise ValueError('An unchanged base page changed its spoken text or actual actions.')
                if no_page_encodes and math is not None:
                    for key in ['source', 'renderedTiming']:
                        current_asset = asset(math[key])
                        original_asset = asset(old['render'][key])
                        if (not _same(current_asset, original_asset)
                                or current_asset.stat().st_mtime_ns != original_asset.stat().st_mtime_ns):
                            raise ValueError('An empty page encode list contains changed mathematical source or events.')
                    stable_animation = math.get('actualRetainedUnchangedAnimationSource')
                    if stable_animation is None:
                        compared = [(asset(math['video']), asset(old['render']['video']))]
                    else:
                        stable_original = _read(asset(plan['actualOriginalBeforeSnapshot']))['lessons'][plan['lessonId']][
                            'languages'][code]['pages'][str(pid)]['files']['animation']
                        original_animation = asset(stable_original['path'])
                        if _stamp(original_animation) != stable_original:
                            raise ValueError('The exact before-snapshot animation version changed.')
                        derivation = _read(asset(math['actualDerivationRecord']))
                        derived_presentation = asset(derivation['actualPresentation']['path'])
                        source_presentation = asset(derivation['actualSourcePresentation']['path'])
                        if (_stamp(derived_presentation) != derivation['actualPresentation']
                                or _stamp(source_presentation) != derivation['actualSourcePresentation']
                                or derivation['actualInteriorActionsRetimed'] is not False
                                or derivation['actualPresentationFrames'] != n
                                or derivation['actualSourcePresentationTerminalDelta'] != n - derivation['actualSourcePresentationFrames']
                                or abs(derivation['actualSourcePresentationTerminalDelta']) > 1):
                            raise ValueError('The unchanged animation presentation has no exact terminal-frame derivation.')
                        compared = [(asset(stable_animation), original_animation),
                            (asset(math['video']), derived_presentation),
                            (source_presentation, asset(old['render']['video']))]
                    for current_asset, original_asset in compared:
                        if (not _same(current_asset, original_asset)
                                or current_asset.stat().st_mtime_ns != original_asset.stat().st_mtime_ns):
                            raise ValueError('A stable animation or its declared presentation differs from the real source bytes/mtime.')
                source_probe = probe(source_segment)
                if ([source_probe['width'], source_probe['height']] != [1920, 1080]
                        or Fraction(source_probe['avg_frame_rate']) != 30
                        or int(source_probe['nb_read_frames']) != int(old['actualProbe']['nb_read_frames'])):
                    raise ValueError('The actual selected base segment differs from its actual mixed declaration.')
                delta = n - int(source_probe['nb_read_frames'])
                if abs(delta) > 1:
                    raise ValueError('An unchanged actual presentation needs more than one terminal boundary frame.')
                if delta == 0:
                    shutil.copy2(source_segment, segment)
                    if not _same(source_segment, segment) or source_segment.stat().st_mtime_ns != segment.stat().st_mtime_ns:
                        raise ValueError('An actual raw segment copy did not preserve source bytes/mtime.')
                else:
                    filters = ['tpad=stop_mode=clone:stop_duration=0.033333334'] if delta == 1 else []
                    filters += [f'trim=end_frame={n}', 'setpts=PTS-STARTPTS']
                    execute([ffmpeg, '-nostdin', '-v', 'error', '-i', source_segment, '-vf', ','.join(filters),
                        '-an', '-frames:v', n, '-r', '30', '-c:v', 'libx264', '-preset', 'veryfast',
                        '-crf', '20', '-pix_fmt', 'yuv420p', '-threads', '4', segment], f'page-{pid:03d}-terminal')
                record.update(actualOriginalPageSegmentReused=True,
                    actualOriginalComposedSource=_stamp(source_segment), actualTerminalFrameDelta=delta)
            else:
                template = work / 'templates' / f'page_{pid:03d}.png'
                composer = PPTVideoComposer(ComposeConfig(str(deck), str(avatar), str(segment), [], 0))
                try:
                    composer.load_ppt_images(list(map(str, images)))
                    ok, face = composer.cap.read()
                    if not ok:
                        raise ValueError('The actual qualified normalized avatar cannot be decoded.')
                    canvas = composer._render_segment_frame(face, SegmentConfig(
                        0, n / 30, pid, 'right_bottom', 'small', avatar_box=bbox_map[pid]))
                    rectangle = list(map_avatar_box(bbox_map[pid], 1920, 1080,
                        composer.face_w_orig, composer.face_h_orig))
                finally:
                    composer.cap.release()
                if canvas.shape[:2] != (1080, 1920) or rectangle != layout['avatarRegion']:
                    raise ValueError('The actual original business composer returned another viewport/avatar policy.')
                if not cv2.imwrite(str(template), canvas):
                    raise RuntimeError('The actual business composition template could not be written.')
                x, y, w, h = rectangle
                face_filters = ['fps=30']
                if face_count == n - 1:
                    face_filters.append('tpad=stop_mode=clone:stop_duration=0.033333334')
                face_filters += [f'trim=end_frame={n}', 'setpts=PTS-STARTPTS', f'scale={w}:{h}:flags=lanczos', 'setsar=1']
                command = [ffmpeg, '-nostdin', '-v', 'error', '-loop', '1', '-framerate', '30',
                    '-i', template, '-i', avatar]
                filters = ['[1:v]' + ','.join(face_filters) + '[face]']
                board_stream = '0:v'
                if math is not None:
                    box = math['viewport']
                    bx, by, bw, bh = layout['nativePptRegion']
                    target = [round(bx + box['x'] * bw / 1920), round(by + box['y'] * bh / 1080),
                              round(box['width'] * bw / 1920), round(box['height'] * bh / 1080)]
                    tx, ty, tw, th = target
                    command += ['-i', asset(math['video'])]
                    filters += [f'[2:v]trim=end_frame={n},setpts=PTS-STARTPTS,scale={tw}:{th}:flags=lanczos,setsar=1[math]',
                        f'[0:v][math]overlay={tx}:{ty}:shortest=1[board]']
                    board_stream = 'board'
                    record['finalVideoViewport'] = dict(zip(['x', 'y', 'width', 'height'], target))
                else:
                    record['finalVideoViewport'] = dict(zip(['x', 'y', 'width', 'height'], layout['nativePptRegion']))
                filters += [f'[{board_stream}][face]overlay={x}:{y}:shortest=1,format=yuv420p[v]']
                command += ['-filter_complex_threads', '2', '-filter_complex', ';'.join(filters),
                    '-map', '[v]', '-an', '-frames:v', n, '-r', '30', '-c:v', 'libx264',
                    '-preset', 'veryfast', '-crf', '20', '-threads', '4', segment]
                execute(command, f'page-{pid:03d}-composition')
                record.update(actualOriginalPageSegmentReused=False, actualBusinessTemplate=str(template),
                    actualAvatarRectangle=rectangle, actualAvatarTerminalFrameDelta=n - face_count)
            actual_probe = check_video(segment, [1920, 1080], n)
            record.update(actualSourceSegment=str(segment), actualComposedVideo=str(segment), actualProbe=actual_probe,
                inputPlayback='single pass; declared terminal CFR derivation only')
            write_json(page_record_path, {'actualInput': page_input, 'actualOutput': _stamp(segment), 'actualMixedPage': record})
        if record.get('actualTerminalFrameDelta', 0):
            terminal_derivatives.append({'page': pid, 'actualOriginal': record['actualOriginalComposedSource'],
                'actualDerived': _stamp(segment), 'actualTerminalFrameDelta': record['actualTerminalFrameDelta'],
                'actualOriginalRendererOrInteriorEventsChanged': False})
        clips.append(str(segment))
        records.append(record)
        write_json(work / 'actual-page-records.json', records)
        if progress:
            progress(len(records), len(page_ids) + 2, pid, '同请求真实页已编码或原选用段已验证复用')
    compose = ComposeAgent(workspace_root=str(root / 'runtime'))
    if progress:
        progress(len(page_ids), len(page_ids) + 2, None, '按实际PCM帧钟合成完整同请求候选')
    write_json(attempt / 'actual-existing-helper-invocations.json', {
        'actualWorkerPid': os.getpid(), 'actualWorkerParentPid': os.getppid(),
        'actualConcatHelper': ComposeAgent._concat_videos.__qualname__,
        'actualCaptionHelper': burn_captions.__qualname__, 'actualCurrentFullAudio': _stamp(paths['audio']),
        'actualDirectChildPidsForTheseExistingHelpersCaptured': False})
    concat_input = {'actualOperationId': operation_id, 'actualFullPcm': _stamp(paths['audio']),
        'actualFrames': [frame_rows[p]['frameCount'] for p in page_ids],
        'actualSegments': [_stamp(p) for p in clips]}
    concat_record = work / 'actual-concat-produced.json'
    if before_captions.exists() or concat_record.exists():
        if not before_captions.is_file() or not concat_record.is_file():
            raise ValueError('An unfinished prior concatenation is retained; inspect it before explicit recovery.')
        prior = _read(concat_record)
        if prior['actualInput'] != concat_input or prior['actualOutput'] != _stamp(before_captions):
            raise ValueError('A prior complete concatenation belongs to another actual input/version.')
    else:
        try:
            compose._concat_videos(clips, str(before_captions), str(paths['audio']),
                frame_counts=concat_input['actualFrames'])
        except subprocess.CalledProcessError as error:
            write_json(attempt / 'actual-concat-error.json', {
                'actualCommand': error.cmd, 'actualExitCode': error.returncode,
                'actualStdoutCaptured': error.stdout is not None,
                'actualStderrCaptured': error.stderr is not None})
            if error.stdout is not None:
                (attempt / 'actual-concat-error.stdout').write_bytes(error.stdout)
            if error.stderr is not None:
                (attempt / 'actual-concat-error.stderr').write_bytes(error.stderr)
            raise
        actual_concat_probe = check_video(before_captions, [1920, 1080], clock['totalFrames'])
        write_json(concat_record, {'actualInput': concat_input, 'actualOutput': _stamp(before_captions),
            'actualProbe': actual_concat_probe})
    if progress:
        progress(len(page_ids) + 1, len(page_ids) + 2, None, '呈现当前完整SRT与CJK及Times字幕')
    final.parent.mkdir(parents=True, exist_ok=True)
    burn_captions(before_captions, paths['subtitles'], final, bbox_map, paths['audio'],
        ComposeAgent._subtitle_horizontal_bounds, ComposeAgent._wrap_subtitle)
    final_clock = verify_global_video_frame_clock(final, clock, str(ffmpeg), work)
    for name, version in {**versions, **protected_records}.items():
        if _stamp(name) != version:
            raise ValueError('An actual component/source changed during S5: ' + name)
    mixed = {'schemaVersion': 2, 'taskId': task['id'], 'contentRevision': narrative['revision'],
        'planRevision': joint['planRevision'], 'actualOperationId': operation_id, 'pages': records,
        'video': str(final), 'actualProducedRecord': str(produced_path), 'actualFinalLayout': layout,
        'actualBaseSelectedManifest': str(base_paths['selection']), 'actualBaseCurrentMixed': str(base_mixed_path),
        'finalVideoSyncAcceptance': 'pending_independent_final_measurement', 'teacherAcceptance': 'pending_user'}
    mixed_path.parent.mkdir(parents=True, exist_ok=True)
    if mixed_path.exists():
        if not _same(mixed_path, base_mixed_path):
            raise ValueError('An existing owned mixed manifest is not the declared cloned direct-base record.')
        retained = attempt / 'actual-initial-cloned-mixed.before.json'
        shutil.copy2(mixed_path, retained)
        mixed['actualInitialClonedMixedRetained'] = str(retained)
    write_json(mixed_path, mixed)
    result = {'output_path': str(final), 'total_pages': len(records), 'composed_segments': len(records),
        'mooc_manifest': str(mixed_path), 'actualBeforeCaptions': str(before_captions),
        'actualProducedRecord': str(produced_path), 'actualGlobalFrameClock': str(work / 'actual-S5-recomputed-global-pcm-frame-clock.json'),
        'actualPptxUsed': str(deck), 'actualNewPageEncodes': list(changed),
        'actualFinalPacketClock': str(work / 'actual-final-global-frame-clock.json'),
        'actualFinalAcceptance': 'pending', 'teacherAcceptance': 'pending_user'}
    owned_files = [final, before_captions, mixed_path, checkpoint, concat_record,
        work / 'actual-S5-recomputed-global-pcm-frame-clock.json', work / 'actual-final-video-frame-packets.json',
        work / 'actual-final-global-frame-clock.json', final.with_suffix('.caption-render.json'),
        *[work / f'page-{pid:03d}-actual-word-alignment.json' for pid in page_ids],
        *map(Path, clips)]
    write_json(produced_path, {'actualOperationId': operation_id, 'actualCurrentTaskId': task['id'],
        'actualBaseTaskId': task['baseTaskId'], 'actualInput': str(checkpoint),
        'actualFinalFile': _stamp(final), 'actualMixedFile': _stamp(mixed_path),
        'actualBeforeCaptions': _stamp(before_captions), 'actualCurrentFullPcm': _stamp(paths['audio']),
        'actualCurrentSubtitles': _stamp(paths['subtitles']), 'actualCurrentPptx': _stamp(deck),
        'actualCurrentFrameClock': clock, 'actualFinalFrameClock': final_clock,
        'actualPages': records, 'actualTerminalDerivatives': terminal_derivatives,
        'actualOwnedFileVersions': {str(p): _stamp(p) for p in owned_files},
        'actualAllInputVersionsUnchanged': True, 'actualRunnerResult': result,
        'actualNewTtsAsrAvatarOrMathInferenceDuringS5': False,
        'actualEmptyEncodeListValidation': {'requested': no_page_encodes,
            'actualAllPagesDeclaredBaseExact': no_page_encodes,
            'actualCompleteCanonicalVisibleSpokenActionFieldsCompared': no_page_encodes,
            'actualEveryPagePcmRawWordsImageAvatarAndMathDirectlyCompared': no_page_encodes},
        'actualFinalIndependentReviews': 'pending', 'teacherAcceptance': 'pending_user'})
    if progress:
        progress(len(page_ids) + 2, len(page_ids) + 2, None, '同请求完整候选已生成，最终审阅保持待处理')
    return result
