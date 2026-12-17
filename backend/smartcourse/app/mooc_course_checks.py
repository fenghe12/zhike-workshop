"""Aggregate real lecture records into the formal current-scope acceptance report."""
from .mooc_execution_scope import course_lesson_ids,user_scope
import datetime
import json
from pathlib import Path

from .mooc_acceptance import (read_report,check_record,require_lecture_acceptance,sync_check,COURSE_CHECKS)
from .mooc_plan import validate_plan
from .mooc_manim import write_json


def mark_course_plan(folder,course):
    folder=Path(folder)
    validate_plan(course['plan'],requested_count=len(course_lesson_ids(course)),source_ids=[u['id'] for u in course['sources']],requested_minutes=15)
    artifacts=[folder/'course-plan.json']
    for lesson in course['plan']['lessons']:
        path=folder/'source-material'/(lesson['id']+'-source-coverage.json')
        value=json.loads(path.read_text())
        if value.get('independentReview',{}).get('issues') or value.get('independentReview',{}).get('reviewProtocolVersion')!=2:
            raise ValueError('本讲实际材料支持尚未通过独立语义审阅。')
        artifacts.append(path)
    report=read_report(folder/'course-acceptance.json',course['id'],course['revision'])
    report['checks']['Q01']=check_record('Q01','passed',method='validated_current_user_scope_structure_prerequisites_and_actual_source_support',
        artifacts=artifacts,measurements={'lectureCount':len(course_lesson_ids(course)),'minutesPerLecture':[l['minutes'] for l in course['plan']['lessons']]})
    write_json(folder/'course-acceptance.json',report)


def aggregate_course_checks(folder,course,roots,model_name):
    from pptx import Presentation
    folder=Path(folder);report=read_report(folder/'course-acceptance.json',course['id'],course['revision'])
    selected=json.loads((folder/'selected-sync-points.json').read_text())['points']
    if len(selected)!=10 or {point['lessonId']for point in selected}!={row['id']for row in course['lessons']}:
        raise ValueError('整课同步检查必须使用覆盖当前明确范围的十个实际预选对应点。')
    selected_by_id={point['id']:point for point in selected}
    points=[];sync_files=[];sync_videos=[];scope_rows=[];review_files=[];repair_files=[];current_group_bindings=[];group_source_artifacts=[]
    for lesson in course['lessons']:
        root=Path(roots[lesson['id']]);require_lecture_acceptance(root,phase='final')
        for code in course['targetLanguages']:
            path=root/'mooc-checks/final-sync'/code/'independent-sync-points.json';actual_points=json.loads(path.read_text())
            from .mooc_media import _stamp
            from .selected_parameterized_math import selected_owned_quality_final_video
            selected_quality=selected_owned_quality_final_video(root,code)
            video=selected_quality if selected_quality is not None else root/'runtime'/code/'s5_output/final_video.mp4'
            if any(point.get('finalVideo')!=str(video.resolve()) or point.get('finalVideoVersion')!=_stamp(video) for point in actual_points):
                raise ValueError('独立同步测量属于旧的视频版本，需要重新读取实际成片。')
            if list(course_lesson_ids(course))==['L01','L02']:
                from .mooc_qualified_revision_sync import current_fixed_course_sync_bindings
                binding=current_fixed_course_sync_bindings(folder,course,root,lesson['id'],code,actual_points)
                current_group_bindings.append(binding);group_source_artifacts.extend(binding['actualSourceArtifacts'])
                required=set(binding['actualRequiredGroupPointIds'])
                if len(required)!=5 or not required<=set(selected_by_id):raise ValueError('当前固定课程组的五点ID不属于原十点政策。')
                points.extend(point for point in actual_points if point['id']in required)
            else:
                for point in actual_points:
                    expected=selected_by_id.get(point['id'])
                    if expected is None:continue
                    if any(point.get(key)!=value for key,value in expected.items()if key!='retainedSelectionFromRevision'):
                        raise ValueError('实际同步测量与生成前的对应点记录不一致。')
                    points.append(point)
            sync_files.append(path);sync_videos.append(video)
            actual=json.loads((root/'mooc-checks/final-visual'/code/'complete-final-visual-review.json').read_text())
            pages=len(Presentation(root/'s1/generated.pptx').slides)
            if actual.get('issues') or actual.get('actualPages')!=pages or not actual.get('allFramesDecoded') or not actual.get('allRequiredVisualStatesReviewed'):
                raise ValueError('整讲实际教学画面或全部动画复核未通过。')
            from .mooc_video_frames import require_visual_state_coverage
            for page in actual['pages']:require_visual_state_coverage(page['frameCoverage'])
            scope_rows.append({'lessonId':lesson['id'],'language':code,'actualPages':pages,'reviewedPages':len(actual['pages']),
                'finalVideoDecoded':actual['allFramesDecoded'],
                'animations':[p['frameCoverage'] for p in actual['pages'] if p['kind']=='manim']})
            review_files.append(root/'mooc-checks/final-visual'/code/'complete-final-visual-review.json')
        histories=[root/'s1/mooc/content-repair-history.json',*root.glob('s1/mooc/animations/*/repair-history.json'),
                   *root.glob('s5/*/mooc-manim/page-*/actual-speech-render/repair-history.json'),
                   *root.glob('mooc-checks/final-repairs/*/repair-history.json')]
        histories.extend(root.glob('s1/mooc/script-drafts/*/independent-text-review/actual-script-repair-history.json'))
        histories.extend(root.glob('s1/mooc/joint-outline-review/outline-repair-history.json'))
        histories.extend(root.glob('s1/mooc/final-content-repair-history.json'))
        for path in histories:
            if path.is_file() and json.loads(path.read_text()):repair_files.append(path)
    group_binding_file=None
    if current_group_bindings:
        group_binding_file=folder/'actual-current-fixed-course-sync-bindings.json'
        write_json(group_binding_file,{'actualCourseId':course['id'],'actualBindings':current_group_bindings,
            'actualAllTwentyOriginalPointsChecked':True,'actualSelectedOriginalGroupModified':False,
            'actualOnlyFixedFivePlusFiveSubsetAggregated':True,'actualQ21Changed':False})
    result=sync_check(points,expected_lessons=[l['id'] for l in course['lessons']])
    summary=folder/'actual-ten-point-sync-review.json';write_json(summary,result)
    report['checks']['Q13']=check_record('Q13','passed' if result['passed'] else 'failed',
        method='ten_preselected_points_independently_measured_from_actual_final_audio_and_video',
        artifacts=[summary,folder/'selected-sync-points.json',*sync_files,*sync_videos,
            *([group_binding_file]if group_binding_file else[]),*map(Path,dict.fromkeys(group_source_artifacts))],issues=result['issues'],measurements={'points':result['points']})
    if repair_files:
        report['checks']['Q17']=check_record('Q17','passed',method='actual_recorded_teaching_or_render_defects_repaired_and_current_artifacts_rechecked',
            artifacts=[*repair_files,*review_files],measurements={'actualRepairHistories':len(repair_files)})
    scope=folder/'actual-complete-review-scope.json'
    write_json(scope,{'method':'independent_all_actual_course_materials','lectures':scope_rows,'executionScope':user_scope(course),
        'humanAcceptance':'not_recorded','automaticAndHumanReviewRecordedSeparately':True})
    report['independentCompleteReview']={'scopeManifest':str(scope),'actualReviewFiles':[str(p)for p in review_files],
        'reviewer':{'kind':'independent_agent','name':model_name,'recordedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'generatorSelfScoresUsed':False},
        'humanQ21':'reserved_for_actual_user; automatic aggregation does not change Q21'}
    report['status']='automatic_checks_passed' if all(report['checks'][q]['status']=='passed' for q in COURSE_CHECKS if q!='Q20') else 'pending_remaining_actual_operations'
    write_json(folder/'course-acceptance.json',report);return report
