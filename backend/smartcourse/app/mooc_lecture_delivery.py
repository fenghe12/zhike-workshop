"""Deliver the accepted first lecture without changing whole-course checks."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import uuid
import zipfile

from .mooc_acceptance import require_lecture_acceptance
from .mooc_delivery import native_source_files,inspect_extracted_archive
from .mooc_lecture_acceptance import aggregate_first_lecture_checks,require_first_lecture_checks,first_lecture_report_path
from .mooc_manim import write_json
from .mooc_media import _stamp
from .task_model import utc_now


def export_first_lecture(app,course_id,owner):
    course=app.mooc.course(course_id,owner)
    if course.get('status')in {'running','planning'}:raise ValueError('第一讲仍在生成，不能导出变化中的文件。')
    review=aggregate_first_lecture_checks(app,course_id,owner)
    require_first_lecture_checks(review,course,include_edits=True)
    row=course['lessons'][0];task=app.studio.task(row['taskId'],owner,'edit')
    if task['status']!='completed':raise ValueError('第一讲尚未生成完整视频。')
    owned=app.studio.root(task['id']).resolve();require_lecture_acceptance(owned,phase='final')
    folder=app.mooc.folder(course_id).resolve();folder.mkdir(parents=True,exist_ok=True)
    destination=folder/f"first-lecture-r{course['revision']}-{uuid.uuid4().hex[:8]}.zip"
    inspection=folder/(destination.stem+'-inspection.json');records=folder/'delivery-records'/destination.stem
    records.mkdir(parents=True,exist_ok=True);files=[];catalog=[]
    spec=course['plan']['lessons'][0]
    for code in course['targetLanguages']:
        output=task.get('outputs',{}).get('s5',{}).get('languages',{}).get(code,{})
        mapping={}
        for key,name in [('video','course.mp4'),('coursePptx','course.pptx'),('lectureScript','lecture.txt'),
                         ('srt','subtitles.srt'),('audio','audio.wav')]:
            url=task.get('outputs',{}).get('s3',{}).get('languages',{}).get(code,{}).get('fullAudio')if key=='audio'else output.get(key)
            if not isinstance(url,str)or not url.startswith('/artifacts/'):
                raise ValueError('首讲交付缺少实际文件：'+name)
            path=app.pipeline_runner._resolve_asset(url).resolve()
            if owned not in path.parents or not path.is_file()or not path.stat().st_size:
                raise ValueError('首讲交付文件不属于当前讲次，或不存在。')
            relative=row['id']+'/'+code+'/'+name;files.append((relative,path));mapping[key]=relative
        files.extend((row['id']+'/'+code+'/'+name,path)for name,path in native_source_files(owned,code))
        catalog.append({'lesson':row['id'],'title':task['name'],'language':code,'files':mapping,
            'objective':spec['objective'],'prerequisites':spec['dependsOn'],'sourceTaskId':task['id'],
            'actualDurationReview':json.loads((owned/'mooc-checks'/f'final-duration-{code}.json').read_text()),
            'humanAcceptance':course['teacherAcceptance']})
    def record(name,path):
        path=Path(path).resolve()
        if not path.is_relative_to(folder)or not path.is_file()or not path.stat().st_size:
            raise ValueError('首讲交付缺少当前课程的实际审阅或修改记录。')
        files.append(('lecture-records/'+name,path))
    for name in ('course-plan.json','selected-sync-points.json',f'selected-lecture-sync-points-{row["id"]}.json'):
        record(name,folder/name)
    snapshot=copy.deepcopy(review)
    snapshot['features']['F07'].update(status='pending',artifacts=[],artifactVersions={},actual={},
        summary='当前交付包在生成后进行实际解压检查。')
    snapshot.update(status='pending_current_archive_extraction',finalDeliveryInspection=app.pipeline_runner._url(inspection))
    write_json(records/'checks-before-archive.json',snapshot);record('checks-before-archive.json',records/'checks-before-archive.json')
    versions={key:course.get(key,[])for key in ('history','pageRevisions','retainedLessons')}
    operations=[item for item in course.get('operationValidations',[])if item.get('scope')=='actual_first_lecture_edit_and_media_reuse']
    versions.update(courseId=course_id,revision=course['revision'],actualOperationValidations=operations,
        humanAcceptance=course['teacherAcceptance'],wholeCourseAcceptance='not_evaluated_by_this_archive')
    write_json(records/'version-history.json',versions);record('version-history.json',records/'version-history.json')
    for number,operation in enumerate(operations,1):
        report=Path(operation['report']);prefix=f'operations/{number:02d}-{operation["kind"]}/'
        record(prefix+'operation-review.json',report)
        for name in ('request.json','before-snapshot.json','snapshot.json','after/snapshot.json',
                     'intent-review/actual-input.json','intent-review/review.json'):
            path=report.parent/name
            if path.is_file():record(prefix+name,path)
    manifest={'scope':'first_lecture_only','courseId':course_id,'revision':course['revision'],
        'title':course['plan']['title'],'plan':course['plan'],'lessons':catalog,
        'teacherAcceptance':course['teacherAcceptance'],'wholeCourseAcceptance':'pending_remaining_seven_lectures'}
    pending=destination.with_suffix('.pending.zip')
    with zipfile.ZipFile(pending,'w',zipfile.ZIP_DEFLATED)as archive:
        archive.writestr('lecture.json',json.dumps(manifest,ensure_ascii=False,indent=2))
        for name,path in dict(files).items():archive.write(path,name)
    pending.replace(destination)
    opened=inspect_extracted_archive(destination,files,folder/'extracted-deliveries'/destination.stem,catalog,manifest_name='lecture.json')
    write_json(inspection,opened)
    result={'scope':'first_lecture_only','lessonCount':1,'taskId':task['id'],'courseRevision':course['revision'],
        'contentRevision':review['contentRevision'],'download':app.pipeline_runner._url(destination),
        'inspection':app.pipeline_runner._url(inspection),'acceptanceReport':app.pipeline_runner._url(first_lecture_report_path(folder)),
        'bytes':destination.stat().st_size,'archiveVersion':_stamp(destination),'inspectionVersion':_stamp(inspection),
        'createdAt':utc_now(),'teacherAcceptance':course['teacherAcceptance']}
    def remember(value):
        if value.get('firstLectureExport'):value.setdefault('firstLectureExportHistory',[]).append(value['firstLectureExport'])
        value['firstLectureExport']=result
    app.mooc.update(course_id,remember)
    current=app.mooc.course(course_id,owner);review=aggregate_first_lecture_checks(app,course_id,owner)
    require_first_lecture_checks(review,current,include_edits=True,include_delivery=True)
    return result
