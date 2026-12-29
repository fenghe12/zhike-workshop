"""Retain actual preselected actions for an unchanged mathematical audio revision."""
from pathlib import Path
import copy
import json
import shutil

from .mooc_manim import write_json
from .mooc_media import _stamp
from .mooc_incremental_media import normal_revision_plan, _same


def normal_sync_selection(task, root):
    root = Path(root).resolve()
    if normal_revision_plan(task, root) is None:
        return None
    value = task['inputs'].get('actualNormalSyncSelection')
    path = root / 'mooc-checks/normal-sync-preselection/selected-sync-points.json'
    if value != str(path) or not path.is_file():
        raise ValueError('普通增量缺少本任务自己的实际原选点来源。')
    record = json.loads(path.read_text())
    if (record.get('actualTaskId') != task['id'] or record.get('actualBaseTaskId') != task['baseTaskId']
            or len(record.get('points', [])) != 10 or record.get('actualOriginalPointsReselected') is not False):
        raise ValueError('本任务的实际原十点继承记录不完整。')
    return path


def prepare_normal_sync_selections(coordinator, course_id, owner):
    from .selected_media import selected_speech_paths
    from .selected_native_components import selected_math_render, selected_actual_alignment, global_pcm_frame_clock
    from .mooc_incremental_content import VISUAL_FIELDS
    course = coordinator.course(course_id, owner)
    prepared = []
    rows=course['lessons'][:1]if course.get('executionScope')=='first_lecture'else course['lessons']
    for row in rows:
        task = coordinator.app.studio.task(row['taskId'], owner, 'edit')
        root = coordinator.app.studio.root(task['id']).resolve()
        plan = normal_revision_plan(task, root)
        if plan is None:
            continue
        previous=root/'mooc-checks/normal-sync-preselection/selected-sync-points.json'
        if previous.is_file():
            old_selection=json.loads(previous.read_text())
            if old_selection.get('actualBaseTaskId')!=task['baseTaskId']or old_selection.get('actualTaskId')!=task['id']:
                from .mooc_incremental_media import archive_direct_before_normal_directory
                archive_direct_before_normal_directory(task,root,Path('mooc-checks/normal-sync-preselection'))
        code = task['inputs']['moocContext']['language']
        base = Path(task['inputs']['speechSentenceRevision']['baseTaskRoot']).resolve()
        source = coordinator.folder(course_id) / ('selected-lecture-sync-points-' + row['id'] + '.json')
        original = json.loads(source.read_text())
        points = original.get('points', [])
        if len(points) != 10 or any(p['lessonId'] != row['id'] for p in points):
            raise ValueError('普通增量没有同讲原先已记录的十个实际动作。')
        before = json.loads((base / 's1/mooc/joint-plan.json').read_text())
        after = json.loads((root / 's1/mooc/joint-plan.json').read_text())
        paths = selected_speech_paths(root, code)
        parent_paths = selected_speech_paths(base, code)
        timeline = json.loads(paths['timeline'].read_text())
        parent_timeline = json.loads(parent_paths['timeline'].read_text())
        clock = global_pcm_frame_clock(timeline, paths['audio'])
        measured = {}
        for pid in sorted({p['page'] for p in points}):
            old_page = next(p for p in before['pages'] if p['page_id'] == pid)
            page = next(p for p in after['pages'] if p['page_id'] == pid)
            if any(page.get(k) != old_page.get(k) for k in (*VISUAL_FIELDS, 'sentences')):
                raise ValueError('原十点涉及的数学内容或原声句子已改变，须重新明确预选。')
            item = next(p for p in timeline['pages'] if p['page_id'] == pid)
            parent = next(p for p in parent_timeline['pages'] if p['page_id'] == pid)
            for current_file, parent_file in [(Path(item['wav_path']), Path(parent['wav_path'])),
                                              (Path(item['wav_path']).with_suffix('.words.json'), Path(parent['wav_path']).with_suffix('.words.json'))]:
                if not _same(current_file, parent_file) or current_file.stat().st_mtime_ns != parent_file.stat().st_mtime_ns:
                    raise ValueError('未变数学页实际PCM或原词时字节、修改时间不同。')
            rendered = selected_math_render(base, code, old_page, parent)
            alignment = selected_actual_alignment(base, code, old_page, parent, rendered)
            frame = next(p for p in clock['pages'] if p['page'] == pid)
            measured[pid] = {'page': page, 'item': item, 'alignment': alignment, 'render': rendered,
                             'clock': frame, 'parent': parent}
        updated = []
        for point in points:
            value = measured[point['page']]
            action = next(a for a in value['page']['actions'] if a['id'] == point['actionId'])
            for field, key in [('sentenceId', 'sentenceId'), ('cue', 'triggerText'), ('operation', 'operation'),
                               ('before', 'before'), ('after', 'after'), ('objectIds', 'objectIds')]:
                if point[field] != action[key]:
                    raise ValueError('当前动作与原实际十点记录不同：' + point['actionId'])
            binding = next(b for b in value['alignment']['bindings'] if b['actionId'] == action['id'])
            from .mooc_normal_retained_math import _binding_word
            local,actual_word_index,actual_word_schema=_binding_word(binding,value['alignment']['words'])
            events=json.loads(Path(value['render']['renderedTiming']).read_text())['events']
            event=next(e for e in events if e['id']==action['id'])
            if 'actualRendererStartFrame'in event:actual_local_cue=event['actualRendererStartFrame']
            elif 'actualRenderStart'in event:
                from fractions import Fraction
                actual_local_cue=round(Fraction(str(event['actualRenderStart']))*30)
            else:raise ValueError('当前已审renderer事件缺少真实动作帧，不能用旧binding schedule替代。')
            if isinstance(actual_local_cue,bool)or not isinstance(actual_local_cue,int)or not 0<=actual_local_cue<value['clock']['frameCount']:
                raise ValueError('当前已审renderer局部动作帧不合法。')
            current = copy.deepcopy(point)
            current.update(contentRevision=after['contentRevision'],
                actualOriginalSelectionPoint=copy.deepcopy(point),
                actualSourceTiming=value['render']['timing'],
                actualSourceRawWordRecord=value['alignment']['wordRecord'],
                actualCurrentRawWordRecord=str(Path(value['item']['wav_path']).with_suffix('.words.json')),
                actualOriginalAsrLocalSeconds=local,
                actualOriginalAsrWordIndex=actual_word_index,actualSourceWordIndexMethod=actual_word_schema,
                actualCurrentAsrGlobalSeconds=value['item']['start_time'] + local,
                actualCurrentPagePcmClock=value['clock'],
                actualOriginalReviewedBinding=copy.deepcopy(binding),
                actualCurrentScheduledGlobalFrame=value['clock']['globalStartFrame'] + actual_local_cue,
                actualCurrentLocalVisualCueFrame=actual_local_cue,
                actualCurrentVisualCueSource=value['render']['renderedTiming'],
                actualFinalSynchronizationMeasured=False)
            updated.append(current)
        directory = root / 'mooc-checks/normal-sync-preselection'
        directory.mkdir(parents=True, exist_ok=True)
        retained = directory / 'retained-original-ten-point-selection.json'
        if not retained.exists():
            shutil.copy2(source, retained)
        if not _same(source, retained):
            raise ValueError('原实际十点文件已改变，保留原选择并停止当前继承。')
        path = directory / 'selected-sync-points.json'
        record = {'actualTaskId': task['id'], 'actualBaseTaskId': task['baseTaskId'],
            'actualSourceSelection': str(source), 'actualSourceSelectionVersion': _stamp(source),
            'actualRetainedOriginalSelection': str(retained), 'actualOriginalPointsReselected': False,
            'method': 'same_preselected_actions_original_actual_ASR_and_math_timing_with_current_integer_PCM_page_offsets',
            'actualOldStrictSyncAndTeacherResultsChanged': False, 'points': updated}
        if path.exists():
            if json.loads(path.read_text()) != record:
                raise ValueError('本任务既有实际十点映射已变化，不能覆盖。')
        else:
            if (root / 'runtime' / code / 's5_output/final_video.mp4').exists():
                raise ValueError('本任务已经生成成片，不能新增预选来源。')
            write_json(path, record)
        coordinator.app.mutate_task(task['id'], lambda value, data: value['inputs'].update(actualNormalSyncSelection=str(path)))
        prepared.append(str(path))
    return prepared
