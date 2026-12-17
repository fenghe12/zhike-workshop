"""Mandatory checks from the user's 2026-11-25 MOOC specification.

Checker records describe inspected artifacts. Model-generated scores, task status,
and successful process exit are not course acceptance records.
"""
from __future__ import annotations

from .mooc_execution_scope import course_lesson_ids,explicit_scope_ids

import copy
import json
import math
import os
import shutil
import subprocess
from pathlib import Path


SPECIFICATION = 'zhike-user-pdf-20261125'
CHECKS = {
    'Q01': ('课程结构', 'course'),
    'Q02': ('前置实际内容与引用含义', 'content'),
    'Q03': ('概念覆盖与来源', 'content'),
    'Q04': ('全课术语符号案例一致', 'content'),
    'Q05': ('讲次语义范围', 'content'),
    'Q06': ('知识条件与数学推导', 'content'),
    'Q07': ('课件可读图文对应与遮挡', 'visual'),
    'Q08': ('整讲逻辑解释与重复内容', 'content'),
    'Q09': ('逐句讲稿与实际画面', 'visual'),
    'Q10': ('实际语音覆盖语种与语速', 'speech'),
    'Q11': ('动画执行与实际教学画面', 'visual'),
    'Q12': ('实际词句时间与全部动作', 'timing'),
    'Q13': ('最终视频十个独立同步测量点', 'course'),
    'Q14': ('最终字幕时间跨页与遮挡', 'final'),
    'Q15': ('数字人音画同步异常与布局', 'final'),
    'Q16': ('实际配音及最终视频时长', 'final'),
    'Q17': ('实际问题的自动审阅返工', 'course'),
    'Q18': ('真实媒体局部修改与复用', 'course'),
    'Q19': ('全课定义案例及实际引用更新', 'course'),
    'Q20': ('当前范围交付文件与版本完整', 'course'),
    'Q21': ('全部课件讲稿动画及成片复核', 'review'),
}
CONTENT_CHECKS = ('Q02', 'Q03', 'Q04', 'Q05', 'Q06', 'Q07', 'Q08', 'Q09', 'Q11')
LECTURE_CHECKS = CONTENT_CHECKS+('Q10', 'Q12', 'Q14', 'Q15', 'Q16')
COURSE_CHECKS = ('Q01', 'Q13', 'Q17', 'Q18', 'Q19', 'Q20', 'Q21')
STATES = {'pending', 'running', 'passed', 'failed', 'blocked', 'pending_human'}


class AcceptanceError(ValueError):
    def __init__(self, phase, problems):
        self.phase = phase
        self.problems = problems
        super().__init__(phase+'未通过：'+'；'.join(problems))


def pending_report(scope, revision):
    return {'specification': SPECIFICATION, 'scope': scope, 'revision': revision,
            'status': 'pending', 'checks': {key: {'id': key, 'title': title,
                'status': 'pending', 'method': None, 'inspectedArtifacts': [],
                'issues': [], 'measurements': {}} for key, (title, _) in CHECKS.items()}}


def check_record(check_id, status, *, method, artifacts=(), issues=(), measurements=None, reviewer=None):
    if check_id not in CHECKS or status not in STATES:
        raise ValueError('验收检查编号或状态无效。')
    if not isinstance(method, str) or not method.strip():
        raise ValueError('检查必须记录实际方法。')
    paths = [str(Path(p).resolve()) for p in artifacts]
    versions={p:{'bytes':Path(p).stat().st_size,'modifiedNs':Path(p).stat().st_mtime_ns} for p in paths if Path(p).is_file()}
    if status == 'passed':
        if not paths or any(not Path(p).is_file() or not Path(p).stat().st_size for p in paths):
            raise ValueError('通过记录必须包含实际检查的非空文件。')
        if issues:
            raise ValueError('仍有未处理问题的检查不能通过。')
        if check_id=='Q21':validate_complete_review(reviewer,measurements or {})
    return {'id': check_id, 'title': CHECKS[check_id][0], 'status': status,
            'method': method, 'inspectedArtifacts': paths,'artifactVersions':versions, 'issues': list(issues),
            'measurements': copy.deepcopy(measurements or {}), 'reviewer': copy.deepcopy(reviewer)}


def require_checks(report, required, phase, *, revision=None):
    problems = []
    if not isinstance(report, dict) or report.get('specification') != SPECIFICATION:
        raise AcceptanceError(phase, ['缺少对应用户要求的检查记录'])
    if revision is not None and report.get('revision') != revision:
        problems.append('检查记录属于旧版本')
    for key in required:
        record = report.get('checks', {}).get(key)
        if not isinstance(record, dict) or record.get('status') != 'passed':
            problems.append(CHECKS[key][0]+'：'+str((record or {}).get('status', '未检查')))
            continue
        if record.get('issues') or not record.get('method'):
            problems.append(CHECKS[key][0]+'：检查记录不完整或仍有问题')
        paths = record.get('inspectedArtifacts', [])
        if not paths or any(not Path(p).is_file() or not Path(p).stat().st_size for p in paths):
            problems.append(CHECKS[key][0]+'：实际检查文件不存在')
        for path in paths:
            source=Path(path)
            if source.is_file():
                current={'bytes':source.stat().st_size,'modifiedNs':source.stat().st_mtime_ns}
                if record.get('artifactVersions',{}).get(path)!=current:
                    problems.append(CHECKS[key][0]+'：检查文件版本已改变或缺少版本记录，需要重新审查')
                    break
        if key=='Q21':
            try:validate_complete_review(record.get('reviewer'),record.get('measurements',{}))
            except ValueError as error:problems.append(str(error))
    if problems:
        raise AcceptanceError(phase, problems)


def validate_complete_review(reviewer,measurements):
    """The PDF separates independent automatic review from human sign-off."""
    if not isinstance(reviewer,dict) or not reviewer.get('name') or not reviewer.get('recordedAt'):
        raise ValueError('完整复核需要实际审阅者、方法和时间记录。')
    if reviewer.get('kind')=='human':return
    if reviewer.get('kind')!='independent_agent' or reviewer.get('generatorSelfScoresUsed') is not False:
        raise ValueError('生成模型自评分不能替代独立的完整内容复核。')
    path=Path(measurements.get('scopeManifest',''))
    if not path.is_file():raise ValueError('独立完整复核缺少逐讲实际阅读与视频检查范围记录。')
    scope=json.loads(path.read_text())
    rows=scope.get('lectures',[])
    expected=set(explicit_scope_ids(scope['executionScope']))if isinstance(scope.get('executionScope'),dict)else{f'L{i:02d}'for i in range(1,9)}
    if scope.get('method')!='independent_all_actual_course_materials' or {r.get('lessonId')for r in rows}!=expected:
        raise ValueError('独立复核必须覆盖当前明确范围的全部实际课件、讲稿、动画和最终视频。')
    for row in rows:
        if not row.get('actualPages') or row.get('reviewedPages')!=row['actualPages'] or not row.get('finalVideoDecoded'):
            raise ValueError('完整复核未读取本讲全部实际页面、讲稿或最终视频。')
        if not row.get('animations'):raise ValueError('完整复核未覆盖全部实际动画片段。')
        from .mooc_video_frames import require_visual_state_coverage
        for item in row['animations']:require_visual_state_coverage(item)


def read_report(path, scope, revision):
    path = Path(path)
    if not path.is_file():return pending_report(scope,revision)
    value=json.loads(path.read_text())
    if value.get('scope')!=scope or value.get('revision')!=revision or value.get('specification')!=SPECIFICATION:
        return pending_report(scope,revision)
    return value


def require_lecture_acceptance(root, *, phase='content'):
    root = Path(root)
    narrative = root/'s1/mooc/narrative.json'
    if not narrative.is_file():
        raise AcceptanceError('单讲审查', ['实际逐句讲稿与分镜不存在'])
    revision = json.loads(narrative.read_text()).get('revision', 0)
    report = read_report(root/'mooc-checks/acceptance.json', root.name, revision)
    required = CONTENT_CHECKS if phase == 'content' else LECTURE_CHECKS
    actual_user_exception=None
    if phase!='content' and report.get('explicitUserLipExceptionBinding')is not None:
        from .mooc_reviewed_final_records import consume_explicit_lip_exception_for_gate
        actual_user_exception=consume_explicit_lip_exception_for_gate(root,report)
        if actual_user_exception is not None:required=tuple(q for q in required if q!='Q15')
    require_checks(report, required, '单讲内容审查' if phase == 'content' else '单讲成片审查', revision=revision)
    if actual_user_exception is not None:
        report=copy.deepcopy(report)
        report['effectiveDeliveryWithUserException']=actual_user_exception
        report['allOriginalStandardsPassed']=False
    return report


def require_course_acceptance(folder, course, *, include_delivery=False):
    try:course_lesson_ids(course)
    except ValueError as error:raise AcceptanceError('当前范围正式交付',[str(error)])from error
    report = read_report(Path(folder)/'course-acceptance.json', course['id'], course['revision'])
    required = COURSE_CHECKS if include_delivery else tuple(q for q in COURSE_CHECKS if q != 'Q20')
    require_checks(report, required, '整课验收', revision=course['revision'])
    return report


def duration_check(audio_seconds, video_seconds, *, target_minutes=15, tolerance_minutes=1, fps=30):
    for value in (audio_seconds, video_seconds, target_minutes, tolerance_minutes, fps):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError('真实媒体时长及验收设置必须为有效数值。')
    if target_minutes <= 0 or tolerance_minutes < 0 or fps <= 0:
        raise ValueError('时长及帧率设置无效。')
    minimum = (target_minutes-tolerance_minutes)*60
    maximum = (target_minutes+tolerance_minutes)*60
    issues = []
    for label, seconds in [('配音', audio_seconds), ('最终视频', video_seconds)]:
        if not minimum <= seconds <= maximum:
            issues.append(f'{label}实际 {seconds:.3f} 秒，要求 {minimum:g}–{maximum:g} 秒')
    if abs(audio_seconds-video_seconds) > 1/fps+.01:
        issues.append('配音与最终视频时长相差超过一帧')
    return {'passed': not issues, 'issues': issues, 'audioSeconds': audio_seconds,
            'videoSeconds': video_seconds, 'targetSeconds': target_minutes*60,
            'minimumSeconds': minimum, 'maximumSeconds': maximum,
            'source': 'independently_probed_media', 'acceptance': 'duration_only'}


def inspect_media(path):
    path = Path(path).resolve()
    if not path.is_file() or not path.stat().st_size:
        raise AcceptanceError('媒体读取', ['实际媒体文件不存在或为空'])
    program = os.environ.get('SMARTCOURSE_FFPROBE') or shutil.which('ffprobe')
    if not program:
        raise AcceptanceError('媒体读取', ['缺少 FFprobe，不能用模型返回的时长替代实际测量'])
    result = json.loads(subprocess.check_output([program, '-v', 'error', '-show_entries',
        'format=duration:stream=codec_type,width,height,avg_frame_rate,duration', '-of', 'json', str(path)], timeout=30))
    seconds = float(result.get('format', {}).get('duration', 0))
    if not math.isfinite(seconds) or seconds <= 0:
        raise AcceptanceError('媒体读取', ['实际媒体没有有效的播放时长'])
    return {'path': str(path), 'bytes': path.stat().st_size, 'durationSeconds': seconds,
            'streams': result.get('streams', []), 'method': 'ffprobe_actual_file'}


def require_speech_duration(path, target_minutes):
    media = inspect_media(path)
    if not any(s['codec_type'] == 'audio' for s in media['streams']):
        raise AcceptanceError('配音时长', ['实际文件没有音轨'])
    result = duration_check(media['durationSeconds'], media['durationSeconds'], target_minutes=target_minutes)
    if not result['passed']:
        raise AcceptanceError('配音时长', result['issues'])
    return media


def inspect_final_duration(audio, video, target_minutes):
    a, v = inspect_media(audio), inspect_media(video)
    problems = []
    if not any(s['codec_type'] == 'audio' for s in a['streams']):
        problems.append('配音文件没有有效音轨')
    if not any(s['codec_type'] == 'audio' for s in v['streams']):
        problems.append('最终视频没有有效音轨')
    streams = [s for s in v['streams'] if s['codec_type'] == 'video']
    if len(streams) != 1 or streams[0].get('width') != 1920 or streams[0].get('height') != 1080:
        problems.append('最终视频尺寸不符合 1920×1080')
    if streams and streams[0].get('avg_frame_rate') != '30/1':
        problems.append('最终视频帧率不是 30 fps')
    result = duration_check(a['durationSeconds'], v['durationSeconds'], target_minutes=target_minutes)
    problems.extend(result['issues'])
    return {'passed': not problems, 'issues': problems, 'audio': a, 'video': v, 'duration': result}


def sync_check(points, *, required_count=10, max_error=.3, expected_lessons=()):
    issues = []
    if len(points) != required_count:
        issues.append(f'需要提前选定的 {required_count} 个独立测量点')
    seen, lessons, rows = set(), set(), []
    for point in points:
        identifier = point.get('id')
        if not identifier or identifier in seen:
            issues.append('同步测量点缺少唯一编号')
        seen.add(identifier);lessons.add(point.get('lessonId'))
        if point.get('measurementSource') != 'final_video_independent':
            issues.append(str(identifier)+'：使用了计划时间或未独立测量')
        if not point.get('selectionRecordedAt') or not point.get('audioLocation') or not point.get('frameLocation'):
            issues.append(str(identifier)+'：缺少预选记录、实际声音或画面位置')
        a, v = point.get('audioSeconds'), point.get('visualSeconds')
        if any(isinstance(x, bool) or not isinstance(x, (float, int)) or not math.isfinite(x) or x < 0 for x in (a, v)):
            issues.append(str(identifier)+'：缺少有效的实测时间');continue
        delta = abs(a-v)
        uncertainty=point.get('uncertaintySeconds',0)
        if isinstance(uncertainty,bool) or not isinstance(uncertainty,(int,float)) or not math.isfinite(uncertainty) or uncertainty<0:
            issues.append(str(identifier)+'：测量不确定范围无效');continue
        rows.append({**copy.deepcopy(point), 'absoluteErrorSeconds': delta,'errorUpperBoundSeconds':delta+uncertainty})
        if delta > max_error+1e-9:
            issues.append(f'{identifier}：偏差 {delta:.3f} 秒超过 {max_error:g} 秒')
        elif delta+uncertainty>max_error+1e-9:
            issues.append(f'{identifier}：计入实际测量精度后的偏差上限超过 {max_error:g} 秒')
    missing = set(expected_lessons)-lessons
    if missing:
        issues.append('对应点未覆盖讲次：'+'、'.join(sorted(missing)))
    return {'passed': not issues, 'issues': issues, 'points': rows, 'maximumErrorSeconds': max_error}
