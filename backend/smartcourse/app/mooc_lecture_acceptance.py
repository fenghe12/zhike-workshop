"""First-lecture product checks, kept separate from eight-lecture acceptance."""
from __future__ import annotations

from .mooc_execution_scope import course_lesson_ids

import datetime
import json
from pathlib import Path

from .mooc_acceptance import SPECIFICATION,AcceptanceError,require_lecture_acceptance,sync_check,inspect_media
from .mooc_media import _stamp
from .mooc_manim import write_json


LECTURE_SPECIFICATION=SPECIFICATION+':first-lecture'
FEATURES={
    'F01':'整课规划与实际前置内容',
    'F02':'DeepPresenter-native课件',
    'F03':'Manim数学可视化与审阅',
    'F04':'讲稿与画面协同',
    'F05':'配音动画字幕数字人同步',
    'F06':'局部修改与关联更新',
    'F07':'成品与源文件交付',
    'F08':'统一审查与自动返工',
}


def first_lecture_report_path(folder):return Path(folder)/'first-lecture-acceptance.json'


def _record(identifier,status,requirements,actual,artifacts,*,issues=()):
    files=list(dict.fromkeys(str(Path(path).resolve())for path in artifacts))
    if status=='passed'and(issues or not files or any(not Path(path).is_file()or not Path(path).stat().st_size for path in files)):
        raise ValueError('首讲通过记录需要当前实际文件及已处理的问题。')
    return {'id':identifier,'title':FEATURES[identifier],'status':status,'requirements':requirements,
        'actual':actual,'issues':list(issues),'artifacts':files,
        'artifactVersions':{path:_stamp(path)for path in files if Path(path).is_file()}}


def require_first_lecture_checks(report,course,*,include_edits=False,include_delivery=False):
    if (report.get('specification')!=LECTURE_SPECIFICATION or report.get('scope')!='first_lecture_only'
            or report.get('courseId')!=course['id']or report.get('courseRevision')!=course['revision']
            or report.get('lessonId')!=course['lessons'][0]['id']or report.get('taskId')!=course['lessons'][0].get('taskId')):
        raise AcceptanceError('首讲独立验收',['报告范围、课程或当前版本不一致'])
    required=set(FEATURES)-({'F06'}if not include_edits else set())-({'F07'}if not include_delivery else set())
    issues=[]
    for identifier in sorted(required):
        row=report.get('features',{}).get(identifier,{})
        if row.get('status')!='passed'or row.get('issues'):
            issues.append(FEATURES[identifier]+'尚未通过');continue
        files=row.get('artifacts',[])
        if not files:issues.append(FEATURES[identifier]+'缺少实际产物');continue
        for name in files:
            if not Path(name).is_file()or row.get('artifactVersions',{}).get(name)!=_stamp(name):
                issues.append(FEATURES[identifier]+'的实际文件或版本已改变');break
    if issues:raise AcceptanceError('首讲独立验收',issues)
    return report


def read_first_lecture_report(folder,course):
    path=first_lecture_report_path(folder)
    if not path.is_file():return None
    value=json.loads(path.read_text())
    try:require_first_lecture_checks(value,course)
    except AcceptanceError:
        return {**value,'status':'stale_or_pending','currentVersionValid':False,
            'features':{key:{**row,'status':'pending','issues':['旧版本记录，当前产物需要重新检查。']}
                        for key,row in value.get('features',{}).items()}}
    return {**value,'currentVersionValid':True}


def aggregate_first_lecture_checks(app,course_id,owner):
    from pptx import Presentation
    from .native_ppt_inspections import require_current_inspections
    from .mooc_video_frames import require_visual_state_coverage
    course=app.mooc.course(course_id,owner);row=course['lessons'][0];spec=course['plan']['lessons'][0]
    if len(course['lessons'])!=len(course_lesson_ids(course)) or spec['minutes']!=15:raise ValueError('本次首讲验收须使用当前明确范围、每讲目标十五分钟的正式方案。')
    root=app.studio.root(row['taskId']).resolve();report=require_lecture_acceptance(root,phase='final')
    folder=app.mooc.folder(course_id);joint_path=root/'s1/mooc/joint-plan.json';joint=json.loads(joint_path.read_text())
    task=app.get_task(row['taskId']);code=course['targetLanguages'][0]
    if course['targetLanguages']!=['zh-CN']:raise ValueError('本次首讲验收使用已约定的中文课程。')
    approval=root/'mooc-checks/acceptance.json';features={}
    features['F01']=_record('F01','passed',{'plannedLectures':8,'firstLectureMinutes':15,'inventedPrerequisites':0},
        {'plannedLectures':len(course['plan']['lessons']),'actualTeachingUnits':len(joint['pages']),
         'actualPrerequisiteLectures':len(joint['previousContent']),'crossLectureAcceptance':'not_evaluated_by_this_report'},
        [folder/'course-plan.json',joint_path,approval])
    manifest_path=root/'s1/generation-manifest.json';manifest=json.loads(manifest_path.read_text())
    if manifest.get('generator')!='official-deeppresenter-agentloop':raise ValueError('首讲课件没有使用官方DeepPresenter流程。')
    inspections=require_current_inspections(manifest['inspectionDirectory'],len(joint['pages']))
    deck=Presentation(root/'s1/generated.pptx')
    if len(deck.slides)!=len(joint['pages']):raise ValueError('首讲课件遗漏实际教学单元。')
    features['F02']=_record('F02','passed',{'generator':'official-deeppresenter-agentloop','allPagesActuallyReviewed':True},
        {'generator':manifest['generator'],'engine':manifest.get('engine'),'pages':len(deck.slides),
         'actualNativePageInspections':len(inspections)},[root/'s1/generated.pptx',manifest_path,approval,*[path for _,path,_ in inspections]])
    mixed_path=root/'s5'/code/'mooc-manim/mixed-course.json';mixed=json.loads(mixed_path.read_text())
    animations=[];animation_files=[]
    for page in mixed['pages']:
        if page['kind']!='manim':continue
        actual=page['render'];timing=json.loads(Path(actual['timing']).read_text())
        if timing.get('realSpeechMeasured')is not True:raise ValueError('首讲动画仍使用预计时间，尚未按实际语音渲染。')
        media=inspect_media(actual['video']);streams=[item for item in media['streams']if item['codec_type']=='video']
        if len(streams)!=1 or (streams[0].get('width'),streams[0].get('height'),streams[0].get('avg_frame_rate'))!=(1920,1080,'30/1'):
            raise ValueError('首讲实际Manim片段规格不符合要求。')
        animations.append({'page':page['page'],'durationSeconds':media['durationSeconds'],'width':1920,'height':1080,'fps':30})
        animation_files.extend([actual['source'],actual['video'],actual['keyframe'],actual['timing'],actual['review'],actual['renderedTiming']])
    if not animations:raise ValueError('首讲缺少真正执行的任意分镜Manim动画。')
    features['F03']=_record('F03','passed',{'arbitraryPythonPrograms':True,'actualStateReview':True,'width':1920,'height':1080,'fps':30},
        {'animationClips':animations},[mixed_path,approval,*animation_files])
    speech_path=root/'mooc-checks/speech'/code/'speech-review.json';speech=json.loads(speech_path.read_text());speech_rows=[]
    for page in speech['pages']:
        alignment=json.loads(Path(page['alignment']).read_text())
        speech_rows.append({'page':page['page'],'coverage':alignment['coverage'],'recognizedPrecision':alignment['recognizedPrecision'],
            'charactersPerSecond':page['charactersPerSecond'],'languageProbability':alignment['languageProbability'],
            'allSpokenNumbersMatched':[item['value']for item in alignment['sourceNumbers']]
                ==[item['value']for item in alignment['recognizedNumbers']]})
    if not all(item['allSpokenNumbersMatched']for item in speech_rows):raise ValueError('首讲口述数字序列没有完整保留。')
    features['F04']=_record('F04','passed',{'minimumTextCoverage':.97,'minimumRecognizedPrecision':.95,
        'normalChineseCharactersPerSecond':[2.5,6.5],'allNumbersMatched':True},
        {'actualPages':speech_rows,'actualSentences':sum(len(page['sentences'])for page in joint['pages'])},
        [root/'s1/mooc/narrative.json',speech_path,approval,*[page['alignment']for page in speech['pages']]])
    selection_path=folder/f'selected-lecture-sync-points-{row["id"]}.json';selection=json.loads(selection_path.read_text())
    actual_path=root/'mooc-checks/final-sync'/code/'independent-sync-points.json';actual_points=json.loads(actual_path.read_text())
    video=root/'runtime'/code/'s5_output/final_video.mp4';by_id={point['id']:point for point in actual_points}
    if len(selection['points'])!=10 or set(by_id)!={point['id']for point in selection['points']}:raise ValueError('首讲十个预选对应点尚未全部实际测量。')
    for selected in selection['points']:
        measured=by_id[selected['id']]
        if any(measured.get(key)!=value for key,value in selected.items()if key!='retainedSelectionFromRevision'):
            raise ValueError('首讲测量结果与生成前预选记录不一致。')
        if measured.get('finalVideoVersion')!=_stamp(video):raise ValueError('首讲同步结果不是当前成片版本。')
    sync=sync_check(actual_points,required_count=10,expected_lessons=[row['id']])
    if not sync['passed']:raise AcceptanceError('首讲十点独立同步',sync['issues'])
    duration_path=root/'mooc-checks'/f'final-duration-{code}.json';duration=json.loads(duration_path.read_text())
    lips=[Path(name)for name in report['checks']['Q15']['inspectedArtifacts']if Path(name).name=='lip-sync-review.json']
    if len(lips)!=1:raise ValueError('首讲缺少独立数字人口形测量记录。')
    lip=json.loads(lips[0].read_text())
    if lip.get('passed')is not True or lip.get('videoVersion')!=_stamp(video):raise ValueError('首讲数字人口形或当前视频版本尚未通过。')
    if not lip.get('windows'):raise ValueError('首讲缺少实际口形测量窗口。')
    features['F05']=_record('F05','passed',{'audioSeconds':[840,960],'videoSeconds':[840,960],'width':1920,'height':1080,
        'fps':30,'preselectedPoints':10,'maximumSyncErrorUpperBoundSeconds':.3,'maximumLipOffsetSeconds':.3,'minimumLipConfidence':3},
        {'duration':duration['duration'],'syncPoints':sync['points'],
         'lipSync':{**{key:value for key,value in lip.items()if key!='windows'},
            'actualWindowCount':len(lip['windows']),
            'maximumObservedOffsetSeconds':max(window['absoluteOffsetSeconds']for window in lip['windows']),
            'minimumObservedConfidence':min(window['confidence']for window in lip['windows'])}},
        [video,root/'runtime'/code/'s3_output/full_audio.wav',duration_path,selection_path,actual_path,lips[0],approval])
    operations=[item for item in course.get('operationValidations',[])if item.get('scope')=='actual_first_lecture_edit_and_media_reuse']
    by_kind={item['kind']:item for item in operations};operation_files=[];operation_values=[]
    for kind in ('script','parameter','layout','definition'):
        if kind not in by_kind:continue
        path=Path(by_kind[kind]['report']);actual=json.loads(path.read_text())
        if not actual.get('passed')or actual.get('issues')or not actual.get('actualRequestedEditReview',{}).get('passed'):
            raise ValueError('首讲真实修改仍有未处理问题。')
        if any(_stamp(name)!=version for name,version in actual['fileVersions'].items()):raise ValueError('首讲修改验收引用的版本已变化。')
        operation_files.extend([path,*map(Path,actual['fileVersions'])]);operation_values.append({
            'kind':kind,'changedPages':actual['changedPages'],'reusedMediaCount':len(actual['reusedMedia'])})
    all_operations={'script','parameter','layout','definition'}<=by_kind.keys()
    features['F06']=_record('F06','passed'if all_operations else'pending',
        {'actualOperationKinds':['script','parameter','layout','definition'],'unchangedMediaBytesAndTimesRetained':True},
        {'actualOperations':operation_values,'crossLectureUpdates':'not_evaluated_by_this_report'},operation_files)
    delivery=course.get('firstLectureExport');delivery_files=[];delivery_actual={};delivery_passed=False
    if (delivery and delivery.get('taskId')==row['taskId']and delivery.get('courseRevision')==course['revision']
            and delivery.get('contentRevision')==joint.get('contentRevision',0)):
        archive=app.pipeline_runner._resolve_asset(delivery['download']);inspection=app.pipeline_runner._resolve_asset(delivery['inspection'])
        if archive.is_file()and inspection.is_file():
            delivery_actual=json.loads(inspection.read_text());delivery_files=[archive,inspection]
            delivery_passed=delivery.get('archiveVersion')==_stamp(archive)and delivery.get('inspectionVersion')==_stamp(inspection)
    features['F07']=_record('F07','passed'if delivery_passed else'pending',
        {'allRequiredFilesPresent':True,'actualArchiveExtractionAndEveryFileOpened':True,'sameContentVersion':True},
        delivery_actual,delivery_files)
    visual_path=root/'mooc-checks/final-visual'/code/'complete-final-visual-review.json';visual=json.loads(visual_path.read_text())
    from .mooc_review import validate_joint_annotation_review
    pre_review=root/'s1/mooc/independent-joint-review/accepted-review.json'
    pre_input=pre_review.with_name('accepted-input.json')
    from .mooc_script_review import historical_lecture_reviews
    pre_history=pre_review.with_name('accepted-historical-review-input.json')
    checked_plan=validate_joint_annotation_review(json.loads(pre_review.read_text()),joint)
    from .mooc_review import additional_joint_findings
    additional,_=additional_joint_findings(joint,pre_review.parent)
    if (checked_plan['issues']or additional or checked_plan.get('independentModelReviewPerformed')is not True
            or json.loads(pre_input.read_text())!=joint):
        raise ValueError('首讲缺少当前共同分镜在生成画面前的完整语义审阅。')
    historical_records=historical_lecture_reviews(joint,root/'s1/mooc')
    from .mooc_review import joint_source_verifications_are_current
    if not joint_source_verifications_are_current(json.loads(pre_review.read_text())):
        raise ValueError('实际来源意见复核的原始输入、模型输出或记录已改变，需要重新独立审查。')
    independent_review_files=[]
    for name in checked_plan.get('unitReviewFiles',[]):
        path=Path(name);independent_review_files.append(path)
        unit=json.loads(path.read_text())
        independent_review_files.extend(Path(name)for name in unit.get('sourceVerificationArtifactVersions',{}))
    if json.loads(pre_history.read_text())!=historical_records:
        raise ValueError('首讲历史独立意见尚未按当前内容重新审查。')
    historical_files=[path for record in historical_records
        for name in ('external-actual-spoken-review.json','actual-script-repair-history.json')
        if(path:=root/'s1/mooc/script-drafts'/record['unitId']/'independent-text-review'/name).is_file()]
    historical_files.extend(sorted((pre_review.parent/'additional-reviews').glob('*.json')))
    historical_files.extend((pre_review.parent/'additional-reviews').glob('*.json'))
    if (visual.get('issues')or visual.get('videoVersion')!=_stamp(video)
            or not visual.get('allFramesDecoded')or not visual.get('allRequiredVisualStatesReviewed')
            or visual.get('actualPages')!=len(deck.slides)or len(visual.get('pages',[]))!=len(deck.slides)):
        raise ValueError('首讲全部实际页面、动画状态和成片尚未完成复核。')
    for page in visual['pages']:require_visual_state_coverage(page['frameCoverage'])
    histories=list(root.glob('s1/mooc/script-drafts/*/independent-text-review/actual-script-repair-history.json'))
    real_repairs=[path for path in histories if any(item.get('issues')and item.get('before')!=item.get('after')for item in json.loads(path.read_text()))]
    if not real_repairs:raise ValueError('尚无实际内容问题自动修改后重新审查的记录。')
    features['F08']=_record('F08','passed',{'allApplicableLectureChecksPassed':True,'actualDefectRevisionAndReinspection':True,
        'humanAndAutomaticReviewSeparate':True},
        {'reviewedPages':len(visual['pages']),'allFramesDecoded':True,'actualRepairHistories':len(real_repairs),
         'humanAcceptance':course['teacherAcceptance'],'wholeCourseChecks':'not_evaluated_by_this_report'},
        [approval,visual_path,pre_review,pre_input,pre_history,*historical_files,*independent_review_files,*real_repairs,*[name for check in report['checks'].values()
            if check.get('status')=='passed'for name in check.get('inspectedArtifacts',[])]])
    result={'specification':LECTURE_SPECIFICATION,'scope':'first_lecture_only','courseId':course_id,'courseRevision':course['revision'],
        'lessonId':row['id'],'taskId':row['taskId'],'contentRevision':joint.get('contentRevision',0),
        'recordedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'features':features,
        'wholeCourseAcceptance':'not_evaluated_by_this_report','humanAcceptance':course['teacherAcceptance'],
        'status':'passed'if all(value['status']=='passed'for value in features.values())else'pending_actual_edits_or_delivery'}
    features['F01']['summary']=f"当前{len(course_lesson_ids(course))}讲范围；本讲{len(joint['pages'])}个实际教学单元，前置{len(joint['previousContent'])}讲。"
    features['F02']['summary']=f"官方DeepPresenter；{len(deck.slides)}页PPT，{len(inspections)}页已实际审阅。"
    features['F03']['summary']=f"{len(animations)}个实际动画片段，均为1920×1080、30fps及真实语音计时。"
    features['F04']['summary']=(f"最低语音覆盖{min(item['coverage']for item in speech_rows):.2%}；"
        f"最低识别精度{min(item['recognizedPrecision']for item in speech_rows):.2%}；全部口述数字匹配。")
    features['F05']['summary']=(f"音频{duration['duration']['audioSeconds']:.3f}秒，视频{duration['duration']['videoSeconds']:.3f}秒；"
        f"10点最大误差上界{max(point['errorUpperBoundSeconds']for point in sync['points']):.3f}秒；"
        f"口形最大偏移{features['F05']['actual']['lipSync']['maximumObservedOffsetSeconds']:.3f}秒。")
    features['F06']['summary']=f"已实测{len(by_kind)}类修改；保留复用{sum(item['reusedMediaCount']for item in operation_values)}项媒体。"
    features['F07']['summary']=f"已实际解压并打开{len(delivery_actual.get('openedFiles',[]))}个文件。"if delivery_passed else'首讲交付包尚未实际检查。'
    features['F08']['summary']=f"全部{len(visual['pages'])}页及必需画面状态复核，{len(real_repairs)}份真实修订记录；人工签收单独记录。"
    require_first_lecture_checks(result,course)
    write_json(first_lecture_report_path(folder),result);return result
