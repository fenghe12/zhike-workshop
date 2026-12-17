"""Check current lesson task reports before authorizing a course export."""
import json
from pathlib import Path


def publication_check(app, course, *, first_only=False, allow_unresolved_p0=False):
    if type(allow_unresolved_p0) is not bool:
        raise ValueError('allowUnresolvedP0 必须是布尔值')
    blocked, checked, incomplete = [], [], []
    for lesson in course['lessons'][:1] if first_only else course['lessons']:
        if not lesson.get('taskId'):
            incomplete.append(dict(lessonId=lesson['id'],reason='讲次没有关联生成任务'))
            continue
        root = Path(app.pipeline_runner._task_root(lesson['taskId']))
        checks=root/'mooc-checks'
        markers=sorted(checks.glob('review-*.json'))
        reports=[]
        if markers:
            from .mooc_media import _stamp
            task=app.get_task(lesson['taskId'])
            languages=task.get('outputs',{}).get('s5',{}).get('languages',{})
            for lang in languages:
                if checks/f'review-{lang}.json' not in markers:
                    incomplete.append(dict(lessonId=lesson['id'],language=lang,reason='此语种还没有当前版本质检结果'))
            for marker in markers:
                state=json.loads(marker.read_text())
                language=state['language']
                current=checks/f'risk-report-{language}.json'
                inputs=state.get('inputVersions',[])
                video=languages.get(language,{}).get('video')
                if (not video or not inputs or
                        (app.settings.artifact_root/video.removeprefix('/artifacts/')).resolve()!=Path(inputs[0]['path']).resolve()):
                    incomplete.append(dict(lessonId=lesson['id'],language=language,reason='当前发布视频与质检输入不一致'))
                    continue
                if (state.get('status')!='complete' or state['taskId']!=lesson['taskId']
                        or not inputs or not current.is_file() or _stamp(current)!=state.get('reportVersion')
                        or any(not Path(v['path']).resolve().is_relative_to(root.resolve()) or
                               not Path(v['path']).is_file() or _stamp(v['path'])!=v for v in inputs)):
                    incomplete.append(dict(lessonId=lesson['id'],language=language,reason='质检尚未完成，或输入和报告已变化'))
                    continue
                reports.append(current)
        else:
            existing=[p for p in (checks/'risk-report.json',root/'risk-report.json') if p.is_file()]
            if existing:
                reports.append(max(existing,key=lambda p:p.stat().st_mtime_ns))
            else:
                incomplete.append(dict(lessonId=lesson['id'],reason='本讲尚无质检报告'))
        for latest in reports:
            report=json.loads(latest.read_text())
            checked.append({'lessonId':lesson['id'],'taskId':lesson['taskId'],'report':str(latest.relative_to(root))})
            for card in report['cards']:
                if card['severity'] != 'P0' or card.get('resolved') is True or card.get('status') in ('resolved','fixed'):
                    continue
                severe=[x for x in card['reasons'] if x.get('severity','P0')=='P0']
                for reason in severe or card['reasons']:
                    code=reason['code']
                    start=reason.get('startSec',card['startSec'])
                    end=reason.get('endSec',card['endSec'])
                    instruction='表情与人物画面异常，请重绘此段'
                    required=[]
                    if code=='speech_misreading':
                        instruction='修正本句发音，使用已校验的词典'
                        required=['lexicon','singleSentenceRange']
                    elif code=='lip_sync':
                        instruction='修正唇形同步偏移'
                        required=['offsetSeconds']
                    elif code in {'black_screen','frozen_frame'}:
                        instruction='从上一版恢复这段课件画面'
                        required=['verifiedPreviousVideo']
                    elif reason.get('modality') in ('字幕','版面','画面与动画','跨模态'):
                        instruction='修正此段课件'
                        required=['slideTarget','change']
                    request=dict(lessonId=lesson['id'],startSec=start,endSec=end,instruction=instruction)
                    if report.get('language'):request['language']=report['language']
                    blocked.append(dict(cardId=card['id'],taskId=lesson['taskId'],codes=[code],
                        startSec=start,endSec=end,lessonId=lesson['id'],
                        repairUrl=f"/v1/mooc/courses/{course['id']}/time-range-repair",repairPayload=request,missing=required))
    return {'blocked':bool(incomplete) or (bool(blocked) and not allow_unresolved_p0),'incompleteReviews':incomplete,'unresolvedP0':blocked,
            'overrideApplied':not incomplete and bool(blocked) and allow_unresolved_p0,'checkedReports':checked}
