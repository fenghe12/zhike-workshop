"""Real incremental media for an explicitly authorized normal sentence edit."""
from pathlib import Path
import copy
import json
import shutil
import wave

from .mooc_manim import write_json


def _read(path):
    return json.loads(Path(path).read_text())


def _same(a, b):
    with Path(a).open('rb') as left, Path(b).open('rb') as right:
        while True:
            x, y = left.read(1024 * 1024), right.read(1024 * 1024)
            if x != y:
                return False
            if not x:
                return True


def normal_revision_plan(task, root):
    root = Path(root).resolve()
    options = task.get('inputs', {}).get('speechSentenceRevision', {})
    path = Path(options.get('actualEditPlan', '')).resolve()
    if path != root / 's3/normal-sentence-revision/actual-edit-plan.json':
        return None
    plan = _read(path)
    origin = _read(root / 'revision-origin.json')
    if (plan.get('revisionTaskId') != task['id'] or plan.get('baseTaskId') != task.get('baseTaskId')
            or origin.get('currentTaskId') != task['id'] or origin.get('baseTaskId') != task.get('baseTaskId')
            or plan.get('baselineFinalAcceptanceTransferred') is not False
            or plan.get('actualAfterJoint') != _read(root / 's1/mooc/joint-plan.json')
            or plan.get('actualCandidateAuthorization', {}).get('mode') not in {
                'actual_owned_server_bound_pending_candidate_release',
                'actual_owned_server_bound_pending_checked_baseline_release'}):
        raise ValueError('普通句级媒体修订缺少本次真实server候选来源。')
    permission = plan['actualCandidateAuthorization']
    binding = _read(permission['actualServerReleaseBinding'])
    if binding.get('newTaskId') != task['id'] or binding.get('baseTaskId') != task['baseTaskId']:
        raise ValueError('普通句级媒体修订的真实release绑定不同。')
    if(permission['mode']=='actual_owned_server_bound_pending_checked_baseline_release'and
       (binding.get('mode')!='actual_checked_baseline_revision'or
        binding.get('actualServerMethod')!='MoocCourses._bind_actual_candidate_release'or
        binding.get('courseId')!=task['inputs'].get('moocCourseId')or
        binding.get('lessonId')!=task['inputs']['moocContext']['lesson']['id']or
        Path(binding.get('actualOriginalBefore','')).resolve()!=Path(permission['actualBeforeSnapshot']).resolve())):
        raise ValueError('已审基线的普通增量与本次实际课程请求不一致。')
    return plan


def archive_direct_before_normal_directory(task,root,relative):
    """Retain only an exact declared clone of an old normal execution directory."""
    from .mooc_media import _stamp
    from .mooc_manim import write_json
    root=Path(root).resolve();plan=normal_revision_plan(task,root)
    if plan is None:raise ValueError('No exact current normal plan authorizes prior-input archival.')
    base=Path(task['inputs']['speechSentenceRevision']['baseTaskRoot']).resolve()
    directory=(root/relative).resolve();original=(base/relative).resolve()
    if not directory.is_relative_to(root)or not original.is_relative_to(base)or not directory.is_dir()or not original.is_dir():
        raise ValueError('The prior normal execution directory is absent or outside its exact current/base task.')
    def relocate(v):
        if isinstance(v,str):
            if v==base.name:return task['id']
            return v.replace(str(base),str(root)).replace('/tasks/'+base.name+'/', '/tasks/'+task['id']+'/')
        if isinstance(v,list):return [relocate(x)for x in v]
        if isinstance(v,dict):return {relocate(k):relocate(x)for k,x in v.items()}
        return v
    files=[]
    for file in directory.rglob('*'):
        if not file.is_file():continue
        source=original/file.relative_to(directory)
        if not source.is_file():raise ValueError('Unknown current normal execution file; preserve it, do not archive as a clone.')
        if file.suffix=='.json':equal=relocate(_read(source))==_read(file)
        elif file.suffix in {'.html','.css','.svg','.py','.md','.txt','.srt','.ass'}:equal=relocate(source.read_text())==file.read_text()
        else:equal=_same(source,file)
        if not equal:raise ValueError('A normal execution file is not the exact declared direct-base clone.')
        files.append((file,source))
    if not files:raise ValueError('The prior execution directory has no source files.')
    destination=root/'retained-prior-normal-execution-inputs'/('operation-'+task['inputs']['actualMoocOperationId'])/relative
    if destination.exists():raise FileExistsError('A prior normal execution archival already exists; preserve both attempts.')
    shutil.copytree(directory,destination,copy_function=shutil.copy2)
    rows=[]
    for file,source in files:
        copy=destination/file.relative_to(directory)
        if not _same(file,copy)or file.stat().st_mtime_ns!=copy.stat().st_mtime_ns:
            raise ValueError('The full prior execution archival lost actual bytes/ns.')
        rows.append({'actualBeforeSource':_stamp(source),'actualDeclaredClone':_stamp(file),'actualRetainedCopy':_stamp(copy)})
    write_json(destination.parent/(destination.name+'-actual-archive-source.json'),{'actualTaskId':task['id'],
        'actualOperationId':task['inputs']['actualMoocOperationId'],'actualRows':rows,
        'actualOnlyDeclaredCloneRelocationAllowed':True,'actualCurrentGenerationOrQAAcceptanceGranted':False})
    shutil.rmtree(directory)
    return str(destination)



def existing_normal_speech_ready(task, root):
    """Retain a real completed S3 when only subsequent media work is resumed."""
    root = Path(root).resolve()
    plan = normal_revision_plan(task, root)
    if plan is None or not task.get('outputs', {}).get('s3', {}).get('languages'):
        return False
    code = task['inputs']['moocContext']['language']
    from .selected_media import selected_speech_paths
    from .mooc_acceptance import read_report, require_checks
    from .mooc_caption_review import read_srt
    from pptx import Presentation
    paths = selected_speech_paths(root, code)
    expected = root / 'runtime' / code / task['inputs']['speechSentenceRevision']['outputName']
    if paths['directory'] != expected or _read(paths['selection']).get('taskId') != task['id']:
        raise ValueError('已生成普通语音与当前任务或目录不同。')
    joint = _read(root / 's1/mooc/joint-plan.json')
    narrative = _read(root / 's1/mooc/narrative.json')
    report = read_report(root / 'mooc-checks/acceptance.json', task['id'], narrative['revision'])
    require_checks(report, ['Q10'], '同版普通已生成语音恢复', revision=narrative['revision'])
    timeline = _read(paths['timeline'])
    if ([p['script_text'] for p in timeline['pages']] != [p['script_text'] for p in joint['pages']]
            or [r['text'] for r in read_srt(paths['subtitles'])] != [s['text'] for p in joint['pages'] for s in p['sentences']]
            or [s.notes_slide.notes_text_frame.text for s in Presentation(root / 's3' / code / 'course-with-narration.pptx').slides]
            != [p['script_text'] for p in joint['pages']]):
        raise ValueError('已生成普通语音、字幕或备注未对应当前共同讲稿。')
    return True


def complete_normal_revision_speech(runner, task, root, code, report):
    """Check the actual new page and exact retained PCM; record candidate selection."""
    root = Path(root).resolve()
    plan = normal_revision_plan(task, root)
    if plan is None:
        return None
    options = task['inputs']['speechSentenceRevision']
    base = Path(options['baseTaskRoot']).resolve()
    from .selected_media import selected_speech_paths
    paths = selected_speech_paths(base, code)
    original = _read(paths['selection'])
    audits = [_read(p) for p in original.get('audioIndependentChecks', [])]
    formal_before_voice=None
    permission=plan['actualCandidateAuthorization']
    if permission.get('mode')=='actual_owned_server_bound_pending_checked_baseline_release':
        from .mooc_acceptance import require_lecture_acceptance
        from .mooc_media import _stamp
        before_file=Path(permission['actualBeforeSnapshot']).resolve();before=_read(before_file)
        lesson=task['inputs']['moocLessonId'];entry=before['lessons'][lesson]
        if(entry['taskId']!=task['baseTaskId']or Path(entry['root']).resolve()!=base or
           _stamp(entry['actualBaselineFinalReport']['path'])!=entry['actualBaselineFinalReport']or
           _stamp(entry['jointFile']['path'])!=entry['jointFile']):
            raise ValueError('已审正式before的直属语音/共同稿真实版本不同。')
        accepted=require_lecture_acceptance(base,phase='final')
        if accepted['checks']['Q10']['status']!='passed':raise ValueError('真实正式before的Q10仍未通过。')
        base_full_wave=str(paths['audio'].resolve());base_wave_version=_stamp(paths['audio']);q10=accepted['checks']['Q10']
        if(base_full_wave not in q10['inspectedArtifacts']or base_full_wave not in q10['artifactVersions']or
           any(q10['artifactVersions'][base_full_wave].get(k)!=base_wave_version[k]for k in['bytes','modifiedNs'])):
            raise ValueError('当前直属选定完整WAV不属于原Q10实际检查的同一版本。')
        formal_before_voice={'actualBeforeSnapshot':str(before_file),'actualOriginalFinalReport':entry['actualBaselineFinalReport'],
            'actualOriginalQ10':copy.deepcopy(accepted['checks']['Q10']),'actualSelectedBaseFullWave':base_wave_version,
            'actualScope':'same real current selected base speech; unchanged PCM still directly compared below',
            'actualNewSentenceOrFinalAcceptanceTransferred':False}
    elif not any(a.get('actualReviewerAgent') == '/root' and a.get('voiceSubcheckAcceptance') == 'passed'
               and not a.get('issues') and Path(a.get('mediaVersion', '')).resolve() == paths['directory']
               for a in audits):
        raise ValueError('普通增量缺少直属语音同版真实独立通过记录。')
    output = root / 'runtime' / code / options['outputName']
    if (report.get('status') != 'candidate_ready_for_independent_scope_review'
            or report.get('requestedEdits') != plan['actualChangedSentenceRecords']
            or Path(report['baseDirectory']).resolve() != paths['directory']
            or not report.get('fullPcmEqualsActualPageConcatenation')):
        raise ValueError('普通增量语音真实产物与本次编辑不一致。')
    joint = _read(root / 's1/mooc/joint-plan.json')
    timeline = _read(output / 'timeline.json')
    if [p['script_text'] for p in timeline['pages']] != [p['script_text'] for p in joint['pages']]:
        raise ValueError('普通增量全轨讲稿与共同稿不同。')
    changed = {p['page_id'] for p in timeline['pages'] if p['changed']}
    retained = report['reusedSentences']
    for item in retained + report['reusedPages']:
        source, destination = Path(item['source']), Path(item['destination'])
        if not _same(source, destination) or source.stat().st_mtime_ns != destination.stat().st_mtime_ns:
            raise ValueError('实际未变语音组件字节或修改时间不同。')
        for key in ('words', 'timing'):
            if key in item:
                row = item[key]
                if not _same(row['source'], row['destination']):
                    raise ValueError('实际未变原词时或PCM句界记录不同。')
    fresh = []
    new_sentence_metrics = []
    from .mooc_spoken import canonical_spoken
    from .mooc_alignment import measured_word_alignment
    from difflib import SequenceMatcher
    import unicodedata
    import re
    changed_sentence_ids = {e['id'] for e in plan['actualChangedSentenceRecords']}
    artifacts = [output / 'sentence-revision-report.json', paths['selection'], *map(Path, original['audioIndependentChecks'])]
    if formal_before_voice is not None:
        artifacts.extend([before_file,Path(entry['actualBaselineFinalReport']['path']),Path(entry['jointFile']['path'])])
    for pid in sorted(changed):
        path = output / f'page_{pid:03d}-actual-alignment.json'
        alignment = _read(path)
        if (alignment['coverage'] < .97 or alignment['recognizedPrecision'] < .95
                or alignment.get('language') != 'zh' or alignment.get('languageProbability', 0) < .8
                or alignment.get('languageMode') != 'auto_detected_from_actual_audio'
                or alignment.get('audioVersionValidated') is not True):
            raise ValueError('普通增量页真实识别、覆盖或语种检查未通过。')
        expected = next(p for p in joint['pages'] if p['page_id'] == pid)
        current_audio = output / 'segments' / f'page_{pid:03d}.wav'
        with wave.open(str(current_audio)) as pcm:
            page_seconds = pcm.getnframes() / pcm.getframerate()
        speech_page = copy.deepcopy(expected)
        speech_page['actions'] = []
        recalculated = measured_word_alignment(speech_page, current_audio, page_seconds)
        for key in ('coverage', 'recognizedPrecision', 'sentences', 'words', 'sourceNumbers', 'recognizedNumbers'):
            if recalculated[key] != alignment[key]:
                raise ValueError('保存的实际声音计算与当前原始词时或音频版本不同。')
        if [s['text'] for s in alignment['sentences']] != [s['text'] for s in expected['sentences']]:
            raise ValueError('新增页逐句识别对应与当前讲稿不同。')
        for sentence in alignment['sentences']:
            if sentence['id'] not in changed_sentence_ids:
                continue
            source = canonical_spoken(sentence['text'])
            actual = canonical_spoken(sentence['recognizedText'])
            matches = sum(b.size for b in SequenceMatcher(None, source['text'], actual['text'], autojunk=False).get_matching_blocks())
            coverage = matches / max(1, len(source['text']))
            precision = matches / max(1, len(actual['text']))
            numbers = [n['value'] for n in source['numbers']]
            actual_numbers = [n['value'] for n in actual['numbers']]
            symbols = re.findall(r'[a-zŷ]+|[+\-*/×÷=^]', source['text'])
            actual_symbols = re.findall(r'[a-zŷ]+|[+\-*/×÷=^]', actual['text'])
            if coverage < .95 or precision < .95 or numbers != actual_numbers or symbols != actual_symbols:
                raise ValueError('真实新句覆盖、精度或数字符号顺序未通过：' + sentence['id'])
            new_sentence_metrics.append({'id': sentence['id'], 'actualRecognizedText': sentence['recognizedText'],
                'coverage': coverage, 'precision': precision, 'expectedNumbers': numbers,
                'actualNumbers': actual_numbers, 'expectedSymbolSequence': symbols,
                'actualSymbolSequence': actual_symbols, 'actualRawWordIndices': [sentence['firstWord'], sentence['lastWord']]})
        fresh.append({'page': pid, 'actualAlignment': str(path), 'coverage': alignment['coverage'],
                      'recognizedPrecision': alignment['recognizedPrecision'],
                      'languageProbability': alignment['languageProbability']})
        artifacts.extend([path, output / 'segments' / f'page_{pid:03d}.wav',
                          output / 'segments' / f'page_{pid:03d}.words.json'])
    with wave.open(str(output / 'full_audio.wav')) as pcm:
        samples, sample_rate = pcm.getnframes(), pcm.getframerate()
    rates = []
    for page in joint['pages']:
        for sentence in page['sentences']:
            clip = output / 'sentence-audio' / (sentence['id'] + '.wav')
            with wave.open(str(clip)) as pcm:
                seconds = pcm.getnframes() / pcm.getframerate()
            rate = sum(c.isalnum() for c in unicodedata.normalize('NFKC', sentence['text'])) / seconds
            if not 2.5 <= rate <= 6.5:
                raise ValueError('实际句音频语速未满足原标准：' + sentence['id'])
            rates.append({'id': sentence['id'], 'actualAudio': str(clip), 'actualSeconds': seconds,
                          'charactersPerSecond': rate, 'source': 'new_actual_PCM' if sentence['id'] in changed_sentence_ids else 'byte_identical_original_PCM'})
    if {r['id'] for r in new_sentence_metrics} != changed_sentence_ids:
        raise ValueError('新句声音指标没有覆盖全部实际变化句。')
    if not 840 <= samples / sample_rate <= 960:
        raise ValueError('普通增量全轨真实时长未满足14至16分钟。')
    scope_file = root / 's3/normal-sentence-revision/actual-speech-scope-check.json'
    scope = {'actualTaskId': task['id'], 'actualBaseTaskId': task['baseTaskId'],
        'actualFreshPageChecks': fresh, 'actualRetainedSentenceCount': len(retained),
        'actualNewSentenceMetrics': new_sentence_metrics, 'actualAllSentenceRates': rates,
        'actualRetainedPageCount': len(report['reusedPages']), 'actualFullSamples': samples,
        'sampleRate': sample_rate, 'actualSeconds': samples / sample_rate,
        'actualOriginalIndependentVoiceChecks': original['audioIndependentChecks'],
        'actualFormalBeforeQ10Source':formal_before_voice,
        'actualRetainedPcmDirectBytesAndModifiedTimeEqual': True,
        'actualRecognitionMethod': 'new affected page actual ASR plus byte-identical original pages and original independent voice review',
        'actualContinuousFullTrackRetranscriptionClaimed': False,
        'actualCurrentAutomaticSpeechScopePassed': True,
        'actualFinalVideoOrTeacherAcceptanceTransferred': False}
    write_json(scope_file, scope)
    production = root / 's3/normal-sentence-revision/actual-produced-speech.json'
    unresolved = copy.deepcopy(original.get('unresolvedVoiceItems', []))
    write_json(production, {'actualTaskId': task['id'], 'actualOriginalBaseSelection': str(paths['selection']),
        'unresolved': unresolved, 'actualScopeCheck': str(scope_file),
        'files': {role: {'path': str(output / name)} for role, name in
                  [('wav', 'full_audio.wav'), ('timeline', 'timeline.json'), ('words', 'words.json'), ('srt', 'subtitles.srt')]}})
    selection_file = root / 'runtime' / code / 'selected-media-version.json'
    retained_selection = scope_file.parent / 'retained-cloned-selection-before-new-speech.json'
    if not retained_selection.exists():
        shutil.copy2(selection_file, retained_selection)
    selection = copy.deepcopy(original)
    selection.update(taskId=task['id'], selectionId=task['id']+'-normal-sentence-revision-candidate',
        selectedS3Directory=str(output), speechSelectionMode='explicit-produced-candidate',
        actualProductionAuthorization=options['actualEditPlan'], actualProductionRecord=str(production),
        voiceSubcheckAcceptance='pending_independent_scope_review', unresolvedVoiceItems=unresolved,
        audioIndependentChecks=[*original['audioIndependentChecks'], str(scope_file)],
        actualOriginalVoiceSelection=str(paths['selection']), baselineFinalAcceptanceTransferred=False)
    selection['selectedAudio'] = {**selection['selectedAudio'], 'path': str(output / 'full_audio.wav'),
                                  'frames': samples, 'sampleRate': sample_rate, 'seconds': samples / sample_rate}
    selection['alignment'] = {**selection['alignment'], 'selectedFinalTimeline': str(output / 'timeline.json'),
        'selectedFinalWords': str(output / 'words.json'), 'selectedSubtitles': str(output / 'subtitles.srt'),
        'actualSourceAudio': str(output / 'full_audio.wav'),
        'status': 'actual_new_page_ASR_and_exact_retained_original_page_records',
        'actualScopeCheck': str(scope_file)}
    selection['ppt'] = {**selection['ppt'], 'selectedPptx': str(root / 's1/generated.pptx')}
    selection['composition'] = {'mode': 'normal-async-incremental-business-pending',
        'actualSourceComposition': copy.deepcopy(original.get('composition')), 'actualFinalAcceptance': 'pending'}
    write_json(selection_file, selection)
    from .mooc_incremental_business_s5 import _prepare_normal_owned_math_selection
    _prepare_normal_owned_math_selection(root,task,code,plan)
    from .mooc_acceptance import read_report, check_record, require_speech_duration
    measured = require_speech_duration(output / 'full_audio.wav', float(task['inputs']['durationMinutes']))
    write_json(root / 'mooc-checks' / f'speech-duration-{code}.json', measured)
    narrative = _read(root / 's1/mooc/narrative.json')
    checks = read_report(root / 'mooc-checks/acceptance.json', task['id'], narrative['revision'])
    checks['checks']['Q10'] = check_record('Q10', 'passed',
        method='actual_new_page_ASR_and_exact_unchanged_PCM_original_independent_voice_scope',
        artifacts=[scope_file, production, output / 'full_audio.wav', output / 'subtitles.srt', *artifacts],
        measurements=scope)
    write_json(root / 'mooc-checks/acceptance.json', checks)
    return {'actualScopeCheck': str(scope_file), 'actualSelectedMediaManifest': str(selection_file),
            'actualAutomaticSpeechScopePassed': True, 'finalVideoAcceptance': 'pending'}


def generate_normal_incremental_avatars(runner, task, root, codes, progress):
    """Generate only affected real pages; copy unchanged actual portraits exactly."""
    root = Path(root).resolve()
    plan = normal_revision_plan(task, root)
    if plan is None:
        return None
    if codes != ['zh-CN']:
        raise ValueError('普通增量数字人目前只处理明确的中文原声版本。')
    import os
    import subprocess
    if (task['inputs'].get('avatarEngine', os.environ.get('SMARTCOURSE_AVATAR_ENGINE')) != 'flashhead'
            or os.environ.get('SMARTCOURSE_FLASHHEAD_EXECUTION_MODE') != 'cpu-offload'):
        raise ValueError('本次普通增量须使用既定FlashHead及显式CPU卸载执行方式。')
    from .selected_media import selected_speech_paths
    code = codes[0]
    paths = selected_speech_paths(root, code)
    base = Path(task['inputs']['speechSentenceRevision']['baseTaskRoot']).resolve()
    base_paths = selected_speech_paths(base, code)
    current = _read(paths['timeline'])
    old = _read(base_paths['timeline'])
    old_pages = {p['page_id']: p for p in old['pages']}
    changed = [p for p in current['pages'] if p['changed']]
    changed_ids = {e['id'] for e in plan['actualChangedSentenceRecords']}
    expected_pages = {p['page_id'] for p in plan['actualAfterJoint']['pages']
                      if any(s['id'] in changed_ids for s in p['sentences'])}
    if {p['page_id'] for p in changed} != expected_pages:
        raise ValueError('数字人的实际变化页面范围不一致。')
    reference = runner._resolve_asset(task['assets']['referenceImage'])
    original_reference = base / reference.relative_to(root)
    if not _same(reference, original_reference):
        raise ValueError('当前数字人参考照片与真实直属版本不同。')
    output = root / 'runtime' / code / 's4_output/avatars'
    output.mkdir(parents=True, exist_ok=True)
    directory = root / 's4/normal-incremental-avatar'
    directory.mkdir(parents=True, exist_ok=True)
    records = []
    for page in current['pages']:
        pid = page['page_id']
        if page['changed']:
            continue
        original_audio = Path(old_pages[pid]['wav_path'])
        if not _same(page['wav_path'], original_audio) or Path(page['wav_path']).stat().st_mtime_ns != original_audio.stat().st_mtime_ns:
            raise ValueError('未变页实际音轨与原数字人输入不同。')
        source = base / 'runtime' / code / 's4_output/avatars' / f'page_{pid:03d}.mp4'
        destination = output / source.name
        if not destination.exists():
            shutil.copy2(source, destination)
        if not _same(source, destination) or source.stat().st_mtime_ns != destination.stat().st_mtime_ns:
            raise ValueError('未变页真实人物字节或修改时间不同。')
        records.append({'page_id': pid, 'video_path': str(destination), 'inferenceReused': True,
                        'actualOriginalVideo': str(source), 'actualOriginalAudio': str(original_audio),
                        'directBytesEqual': True, 'modifiedNsEqual': True})
    from agents.flashhead_agent import FlashHeadAvatarAgent
    agent = FlashHeadAvatarAgent(str(root / 'runtime'), str(reference))
    subset = directory / 'actual-changed-page-timeline.json'
    write_json(subset, {'pages': changed})
    if not agent.cache_ready(code, str(subset)):
        gpu = subprocess.run(['nvidia-smi', '-i', '0', '--query-compute-apps=pid,process_name,used_memory',
                              '--format=csv,noheader'], capture_output=True, text=True, check=True)
        write_json(directory / 'actual-GPU0-before-new-page.json', {'actualCommand': gpu.args,
                   'actualOutput': gpu.stdout, 'actualNoProcessTerminated': True})
        if gpu.stdout.strip():
            raise ValueError('GPU0有实际计算进程，保留其他进程并等待明确资源安排。')
        operation_id=task['inputs']['actualMoocOperationId']
        archive_root=directory/'retained-cloned-media-before-new-voice'
        def declared_clone(value):
            if isinstance(value,str):
                if value==base.name:return task['id']
                return value.replace(str(base),str(root)).replace('/tasks/'+base.name+'/', '/tasks/'+task['id']+'/')
            if isinstance(value,list):return [declared_clone(v)for v in value]
            if isinstance(value,dict):return {declared_clone(k):declared_clone(v)for k,v in value.items()}
            return value
        if archive_root.is_dir():
            base_archive=base/'s4/normal-incremental-avatar/retained-cloned-media-before-new-voice'
            for retained_old in archive_root.rglob('*'):
                if not retained_old.is_file()or ('operation-'+operation_id)in retained_old.relative_to(archive_root).parts:continue
                prior=base_archive/retained_old.relative_to(archive_root)
                if not prior.is_file():raise ValueError('继承人物归档含未知来源，保留原件。')
                equal=(declared_clone(_read(prior))==_read(retained_old)if retained_old.suffix=='.json'else _same(prior,retained_old))
                if not equal:raise ValueError('继承人物归档不等于直属before声明clone，保留原件。')
        for page in changed:
            name = f"page_{page['page_id']:03d}"
            for relative in [name + '.mp4', name + '.input.json', name + '.normalization.json',
                             'raw/' + name + '.mp4', 'raw/' + name + '.audio.wav']:
                path = output / relative
                if not path.is_file():
                    continue
                retained = archive_root / ('operation-'+operation_id) / relative
                if retained.exists():
                    raise ValueError('当前变化页已有未确认的增量运行文件，保留原件。')
                original = base / 'runtime' / code / 's4_output/avatars' / relative
                if not original.is_file():raise ValueError('变化页现有文件没有直属原clone来源，不能自动覆盖。')
                equal=(declared_clone(_read(original))==_read(path)if path.suffix=='.json'else _same(path,original))
                if not equal:raise ValueError('变化页现有媒体/输入文件与已知原clone不同，不能自动覆盖。')
                retained.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, retained)
                path.unlink()
    generated = agent.run(code, str(subset), progress_callback=lambda done, total, pid:
        progress(4, 'running', round(90 * done / max(1, total)),
                 {'page': pid, 'actualGeneratedPageCount': done, 'actualRetainedPages': len(records),
                  'step': '仅受影响页使用真实新音频驱动原FlashHead'}))
    if generated.get('success_pages') != len(changed):
        raise ValueError('普通增量真实变化页人物没有全部完成。')
    records.extend(generated['pages'])
    records.sort(key=lambda r: r['page_id'])
    selection = _read(base_paths['selection'])
    mixed = _read(selection['composition']['actualManifest'])
    original_bbox = Path(mixed['actualFinalLayout']['sourceBboxes'])
    bbox = root / 'runtime' / code / 's4_output/bbox.json'
    if bbox.exists() and not (directory / 'retained-cloned-bbox.json').exists():
        shutil.copy2(bbox, directory / 'retained-cloned-bbox.json')
    value = _read(original_bbox)
    value.update(pptx_path=str(root / 's2' / code / 'translated.pptx'),
                 actualOriginalUserSelectedBboxSource=str(original_bbox), total_slides=len(current['pages']))
    write_json(bbox, value)
    report = {'actualTaskId': task['id'], 'actualBaseTaskId': task['baseTaskId'], 'pages': records,
        'actualNewAudioDrivenPages': [p['page_id'] for p in changed], 'actualRetainedPages': len(current['pages']) - len(changed),
        'actualReferencePhotoUnchanged': True, 'actualNewBboxModelCalls': 0,
        'actualUnchangedFrameInferenceClaimedAsNew': False, 'actualFinalAcceptance': 'pending'}
    write_json(directory / 'actual-incremental-avatar-report.json', report)
    outputs = {code: {'bbox': runner._url(bbox), 'avatarDirectory': runner._url(output),
        'pageCount': len(records), 'successPages': len(records), 'referenceImage': runner._url(reference),
        'avatarEngine': 'flashhead', 'generationPages': [{**r, 'previewUrl': runner._url(r['video_path'])} for r in records],
        'actualIncrementalReport': runner._url(directory / 'actual-incremental-avatar-report.json')}}
    result = {'languageCount': 1, 'languages': outputs}
    progress(4, 'completed', 100, result)
    return result
