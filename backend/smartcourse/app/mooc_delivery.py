"""Collect current native sources and open every extracted delivery artifact."""
from __future__ import annotations

from .selected_media import selected_speech_paths

import ast
import copy
import json
import os
from pathlib import Path

from .mooc_manim import write_json


def delivery_source_metadata(value,external_units,external_documents,catalog=False):
    """Keep own course data; deliver external-source locations rather than books."""
    if isinstance(value,list):return [delivery_source_metadata(item,external_units,external_documents,catalog)for item in value]
    if not isinstance(value,dict):return value
    unit_id=value.get('id')or value.get('sourceUnitId')
    if unit_id in external_units and ('text'in value or 'sourceSpans'in value):
        result={key:delivery_source_metadata(item,external_units,external_documents)
            for key,item in value.items()if key not in {'text','sourceSpans','figures','tables'}}
        result.update(externalSourceBodyRetainedInSchoolArchive=True,publicSourceUrl=external_units[unit_id])
        return result
    if {'sourceId','quote'}<=value.keys()and value['sourceId']in external_units:
        return {**{key:delivery_source_metadata(item,external_units,external_documents)
                    for key,item in value.items()if key!='quote'},
            'publicSourceUrl':external_units[value['sourceId']],'originalQuotationRetainedInSchoolArchive':True}
    is_catalog=catalog or(value.get('sourceId')in external_documents and isinstance(value.get('pages'),list))
    result={}
    for key,item in value.items():
        if is_catalog and key in {'paragraphs','captions'}and isinstance(item,list):
            result[key]=[{k:delivery_source_metadata(v,external_units,external_documents,True)
                for k,v in row.items()if k!='text'}for row in item]
        elif is_catalog and key=='tables'and isinstance(item,list):
            result[key]=[{**{k:delivery_source_metadata(v,external_units,external_documents,True)
                for k,v in row.items()if k not in {'rows','text'}},
                'originalTableContentRetainedInSchoolArchive':True}for row in item]
        elif is_catalog and key=='url'and isinstance(item,str)and item.startswith('data:'):
            result['originalInlineImageRetainedInSchoolArchive']=True
        else:result[key]=delivery_source_metadata(item,external_units,external_documents,is_catalog)
    if is_catalog and value.get('sourceId')in external_documents:
        result['publicSourceUrl']=external_documents[value['sourceId']]
    return result


def delivery_audit_copies(files,root,code,joint):
    """Project audit copies only; keep original runtime artifacts byte-identical."""
    from .mooc_media import _stamp
    root=Path(root);units={};documents={}
    for unit in joint.get('sourceMaterials',[]):
        url=unit.get('url','')
        if isinstance(url,str)and url.startswith(('http://','https://'))and unit.get('status')!='indexed_owned_course_content':
            units[unit['id']]=url
            if unit.get('sourceId'):documents[unit['sourceId']]=url
    folder=root/'delivery'/code/'audit-metadata-copies';result={};projections=[]
    runtime_json={'scene.json','timing.json','theme.json','rendered-timing.json'}
    for name,path in files:
        path=Path(path)
        if path.suffix!='.json'or path.name in runtime_json:
            result[name]=path;continue
        original=json.loads(path.read_text());projected=delivery_source_metadata(original,units,documents)
        if projected==original:result[name]=path;continue
        target=(folder/name).resolve()
        if not target.is_relative_to(folder.resolve()):raise ValueError('交付审阅副本路径超出持久化目录。')
        write_json(target,projected);result[name]=target
        projections.append({'archivePath':name,'originalFile':str(path),'originalVersion':_stamp(path),
            'deliveryCopy':str(target),'deliveryCopyVersion':_stamp(target),
            'scope':'external_source_bodies_and_unselected_original_document_content_only'})
    manifest=root/'delivery'/code/'source-metadata-projections.json'
    write_json(manifest,{'policy':'external_source_locations_and_public_urls_full_originals_retained_on_school',
        'courseRuntimeArtifactsChanged':False,'projections':projections})
    result['source-metadata-projections.json']=manifest
    return sorted(result.items())


def course_delivery_records(folder,course,review,directory,final_inspection_url):
    from .mooc_execution_scope import course_lesson_ids
    course_lesson_ids(course)
    folder=Path(folder).resolve();directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    files={}
    def add(name,path):
        path=Path(path).resolve()
        if not path.is_relative_to(folder)or not path.is_file()or not path.stat().st_size:
            raise ValueError('整课审阅或版本记录不存在，或不属于当前课程。')
        files['course-records/'+name]=path
    for name in ('course-plan.json','selected-sync-points.json','actual-ten-point-sync-review.json','actual-complete-review-scope.json'):
        add(name,folder/name)
    snapshot=copy.deepcopy(review)
    snapshot['checks']['Q20']={**snapshot['checks']['Q20'],'status':'pending',
        'method':'current_archive_will_receive_actual_extraction_and_file_opening_after_packaging',
        'inspectedArtifacts':[],'artifactVersions':{}}
    snapshot.update(scopeStage='before_current_archive_extraction',finalDeliveryInspection=final_inspection_url,
                    humanAcceptance=course['teacherAcceptance'])
    path=directory/'checks-before-archive.json';write_json(path,snapshot);add(path.name,path)
    from .mooc_execution_scope import course_lesson_ids,user_scope,operation_scope_name
    active_ids=set(course_lesson_ids(course))
    current_operations=[row for row in course.get('operationValidations',[])if row.get('scope')==operation_scope_name(course)]
    history=[]
    for item in course.get('history',[]):
        if item.get('kind')=='explicit_user_execution_scope_change':
            history.append({key:item.get(key)for key in ('kind','at','beforeLessonCount','afterLessonCount','scopeChangeRecord','contentRevisionChanged','teacherAcceptanceChanged')})
        else:
            history.append({key:item.get(key)for key in ('kind','at','revision')if key in item})
    version={'courseId':course['id'],'revision':course['revision'],'history':history,
        'executionScope':user_scope(course),'activeLessonIds':sorted(active_ids),
        'pageRevisions':[row for row in course.get('pageRevisions',[])if row.get('lessonId')in active_ids],
        'actualOperationValidations':current_operations,
        'retainedLectureVersions':[{key:row.get(key)for key in ('id','taskId','status','reusedFromRevision')}
                                   for row in course.get('retainedLessons',[])if row.get('id')in active_ids],
        'outOfCurrentScopeArtifacts':'Retained on school storage, excluded from this delivery.',
        'humanAcceptance':course['teacherAcceptance']}
    path=directory/'course-version-history.json';write_json(path,version);add(path.name,path)
    for number,operation in enumerate(current_operations,1):
        report=Path(operation['report']).resolve();add(f'operations/{number:02d}-{operation["kind"]}/operation-review.json',report)
        for name in ('request.json','before-snapshot.json','snapshot.json','after/snapshot.json',
                     'intent-review/actual-input.json','intent-review/review.json'):
            path=report.parent/name
            if path.is_file():add(f'operations/{number:02d}-{operation["kind"]}/'+name,path)
    def current_page_edit(path):
        parent=Path(path)
        while parent!=folder and parent.is_relative_to(folder):
            request=parent/'request.json'
            if request.is_file():
                value=json.loads(request.read_text())
                return value.get('lessonId')in active_ids
            parent=parent.parent
        return False
    for path in (folder/'page-edits').glob('*/*.json'):
        if current_page_edit(path.parent) and path.name in {'request.json','before-joint.json','after-joint.json','change-graph.json','failure.json'}:
            add(str(path.relative_to(folder)),path)
    for name in ('actual-input.json','review.json'):
        for path in (folder/'page-edits').glob('*/edit-intent-review/'+name):
            if current_page_edit(path.parent):add(str(path.relative_to(folder)),path)
    return sorted(files.items())


def native_ppt_workspace_files(root, workspace):
    """Retain editable slide sources and their existing graphics and licences."""
    root,workspace=Path(root).resolve(),Path(workspace).resolve()
    if not workspace.is_relative_to(root)or not workspace.is_dir():
        raise ValueError('当前DeepPresenter源码目录不属于本讲。')
    suffixes={'.html','.css','.svg','.png','.jpg','.jpeg','.webp','.gif',
              '.json','.txt','.md','.ttf','.otf','.woff','.woff2'}
    files=[]
    for name in ('slides','assets'):
        directory=workspace/name
        if not directory.is_dir():continue
        for path in sorted(directory.rglob('*')):
            if not path.is_file():continue
            if path.suffix.lower()not in suffixes and path.name.upper()not in {'LICENSE','NOTICE'}:continue
            if not path.resolve().is_relative_to(workspace)or not path.stat().st_size:
                raise ValueError('当前课件素材超出本讲目录或内容为空。')
            files.append(path)
    if not any(path.suffix.lower()=='.html'for path in files):
        raise ValueError('当前DeepPresenter课件缺少实际HTML源码。')
    return files


def native_source_files(root,code):
    root=Path(root).resolve()
    explicit_workflow=root/'s1/mooc/actual-ppt-workflow.json'
    if explicit_workflow.is_file():
        from .mooc_explicit_delivery import explicit_native_source_files
        return explicit_native_source_files(root,code,json.loads(explicit_workflow.read_text()))
    files={} 
    def add(path):
        path=Path(path).resolve()
        if not path.is_relative_to(root) or not path.is_file() or not path.stat().st_size:
            raise ValueError('当前课程源文件或素材不存在，或超出本讲目录。')
        files['sources/'+str(path.relative_to(root))]=path
    for name in ('joint-plan.json','narrative.json','viewport-bindings.json'):
        add(root/'s1/mooc'/name)
    generation_file=root/'s1/generation-manifest.json'
    generation=json.loads(generation_file.read_text())
    if generation.get('generator')!='official-deeppresenter-agentloop':
        raise ValueError('交付课件缺少实际官方DeepPresenter生成记录。')
    roles=generation.get('generationModels',{})
    from .native_ppt_runtime import validate_deeppresenter_model_roles
    validate_deeppresenter_model_roles(roles)
    workspace=Path(generation['workspace']).resolve()
    for path in native_ppt_workspace_files(root,workspace):add(path)
    for path in (generation_file,workspace.parent/'native-result.json',workspace/'course-input.json',workspace/'course-outline.json'):
        add(path)
    annotations=workspace/'course-review-annotations.json'
    if annotations.is_file():add(annotations)
    from .native_ppt_inspections import require_current_inspections
    for _,review_file,review in require_current_inspections(generation['inspectionDirectory'],generation['pages']):
        add(review_file)
        for key in ('actualReviewedPptx','image','rawActualImageReview','actualSourceVerification'):
            if review.get(key):add(review[key])
    add(root/'s3'/code/'narration_structure.json')
    speech_paths=selected_speech_paths(root,code)
    add(speech_paths['selection']);add(speech_paths['timeline']);add(speech_paths['words']);add(speech_paths['subtitles'])
    mixed=root/'s5'/code/'mooc-manim/mixed-course.json';add(mixed)
    for page in json.loads(mixed.read_text())['pages']:
        add(page['alignment'])
        if page['kind']!='manim':continue
        rendered=page['render'];source=Path(rendered['source']);folder=source.parent
        for path in (source,folder/'teaching_runtime.py',folder/'scene.json',folder/'timing.json',folder/'theme.json',
                     rendered['video'],rendered['keyframe'],rendered['renderedTiming'],rendered['review']):add(path)
        for frame in rendered['frames']:add(frame['image'])
        for asset in json.loads((folder/'scene.json').read_text()).get('assets',{}).values():add(folder/asset)
    for path in (root/'mooc-checks').rglob('*.json'):
        if any(part in {'model-requests','generation-requests','localized-repair-requests','cache','tmp'} for part in path.relative_to(root).parts):continue
        add(path)
    for pattern in ('s1/mooc/*repair-history.json','s1/mooc/animations/*/repair-history.json',
                    f's5/{code}/mooc-manim/page-*/actual-speech-render/repair-history.json'):
        for path in root.glob(pattern):add(path)
    for pattern in ('s1/mooc/script-drafts/*/independent-text-review/accepted-preliminary-review.json',
                    's1/mooc/script-drafts/*/generated-notation-normalizations.json',
                    's1/mooc/script-drafts/*/independent-text-review/external-actual-spoken-review.json',
                    's1/mooc/script-drafts/*/independent-text-review/actual-script-repair-history.json',
                    's1/mooc/joint-outline-review/accepted-review.json','s1/mooc/joint-outline-review/outline-repair-history.json',
                    's1/mooc/joint-outline-review/merged-teaching.json',
                    's1/mooc/joint-outline-review/external-actual-content-review.json'):
        for path in root.glob(pattern):add(path)
    for pattern in ('s1/mooc/independent-joint-review/accepted-review.json',
                    's1/mooc/independent-joint-review/accepted-input.json',
                    's1/mooc/independent-joint-review/accepted-historical-review-input.json',
                    's1/mooc/independent-joint-review/additional-reviews/*.json',
                    's1/mooc/independent-joint-review/run-*/review.json',
                    's1/mooc/independent-joint-review/run-*/independent-review/complete-historical-review-assignment.json',
                    's1/mooc/independent-joint-review/run-*/shared-current-lecture-input.json',
                    's1/mooc/independent-joint-review/run-*/independent-review/unit-reviews/page-*/review.json',
                    's1/mooc/independent-joint-review/run-*/independent-review/unit-reviews/page-*/validation.json',
                    's1/mooc/independent-joint-review/run-*/independent-review/unit-reviews/page-*/independent-source-verification/*.json',
                    's1/mooc/editorial-proposals/**/*.json',
                    's1/mooc/animations/*/actual-author-proposal.json',
                    's1/mooc/independent-joint-review/run-*/localized-repair/localized-content-changes.json'):
        for path in root.glob(pattern):add(path)
    catalog=[]
    for unit in json.loads((root/'s1/mooc/joint-plan.json').read_text())['sourceMaterials']:
        catalog.append({k:unit.get(k) for k in ('id','sourceId','title','url','page','paragraph','path','figures','tables','locationCatalog')})
        location=unit.get('locationCatalog')
        if location:
            location_path=Path(location)
            if not location_path.is_file():raise ValueError('当前使用的来源缺少实际图表索引。')
            files['source-locations/'+location_path.name]=location_path
    index=root/'delivery'/code/'source-catalog.json';write_json(index,{'materials':catalog,
        'locationFormat':'original_material_url_page_paragraph_figure_and_table','booksEmbedded':False})
    files['source-catalog.json']=index
    runtime=root/'delivery'/code/'rendering-environment.json'
    joint=json.loads((root/'s1/mooc/joint-plan.json').read_text())
    write_json(runtime,{'renderer':'Manim Community Cairo','width':1920,'height':1080,'fps':30,
        'sceneClass':'TeachingScene','schoolInterpreter':os.environ.get('SMARTCOURSE_MANIM_PYTHON'),
        'fontFamily':joint['courseAgreements']['visualTheme']['font'],
        'systemDependencies':['LaTeX','dvisvgm','FFmpeg'],
        'inputFilesInEachSceneDirectory':['teaching_scene.py','teaching_runtime.py','scene.json','timing.json','theme.json'],
        'assetLocations':'scene.json assets, relative to the same scene directory',
        'nativePptGeneration':{
            'generator':generation['generator'],'models':generation['generationModels'],
            'pinnedVersion':generation['runtimeVersion'],
            'originalHtmlAndGraphics':str(workspace.relative_to(root)),
            'originalHtmlStage':'official_native_authoring_before_final_mathematical_keyframe_replacement',
            'finalMathematicalKeyframes':'mixed-course.json pages[].render.keyframe',
            'finalViewportGeometry':'s1/mooc/viewport-bindings.json',
            'reproduction':'Export the retained HTML with the pinned DeepPresenter runtime, then insert the reviewed mathematical keyframes at the retained viewport geometry and use the delivered narration.'},
        'temporaryAndCacheDirectories':'a confirmed persistent directory must be used before rendering'})
    files['rendering-environment.json']=runtime
    return delivery_audit_copies(sorted(files.items()),root,code,joint)


def inspect_extracted_archive(archive_path,files,directory,catalog,*,manifest_name='course.json'):
    import zipfile
    from PIL import Image
    from pptx import Presentation
    from .mooc_acceptance import inspect_media,inspect_final_duration
    from .mooc_caption_review import read_srt
    directory=Path(directory).resolve();directory.mkdir(parents=True,exist_ok=True)
    expected=dict(files);opened=[]
    with zipfile.ZipFile(archive_path) as archive:
        if set(archive.namelist())!=set(expected)|{manifest_name}:raise ValueError('交付包目录与实际文件清单不一致。')
        for info in archive.infolist():
            target=(directory/info.filename).resolve()
            if not target.is_relative_to(directory):raise ValueError('交付包存在越出解压目录的路径。')
            target.parent.mkdir(parents=True,exist_ok=True)
            with archive.open(info) as source,target.open('wb') as output:
                while chunk:=source.read(1024*1024):output.write(chunk)
            if info.filename in expected:
                with target.open('rb') as actual,Path(expected[info.filename]).open('rb') as original:
                    while True:
                        a,b=actual.read(1024*1024),original.read(1024*1024)
                        if a!=b:raise ValueError('解压文件与已通过审查的原文件内容不同：'+info.filename)
                        if not a:break
            suffix=target.suffix.lower();detail={'name':info.filename,'bytes':target.stat().st_size}
            if suffix=='.pptx':
                deck=Presentation(target)
                if not deck.slides:raise ValueError('解压后的课件没有实际页面。')
                detail['openedPages']=len(deck.slides)
                detail['notes']=[bool(slide.notes_slide.notes_text_frame.text.strip()) for slide in deck.slides]
            elif suffix in {'.mp4','.wav'}:detail['media']=inspect_media(target)
            elif suffix in {'.png','.jpg','.jpeg','.webp','.gif'}:
                with Image.open(target) as image:image.verify()
                detail['imageOpened']=True
            elif suffix=='.json':json.loads(target.read_text());detail['jsonOpened']=True
            elif suffix=='.py':ast.parse(target.read_text());detail['sourceParsed']=True
            elif suffix=='.srt':detail['subtitleBlocks']=len(read_srt(target))
            elif suffix=='.html':
                from bs4 import BeautifulSoup
                document=BeautifulSoup(target.read_text(),'html.parser')
                if not document.find():raise ValueError('解压后的课件HTML源码没有实际元素。')
                detail['htmlOpened']=True
            elif suffix in {'.txt','.md','.css'}or target.name.upper()in {'LICENSE','NOTICE'}:
                if not target.read_text().strip():raise ValueError('解压后的讲稿或说明为空。')
                detail['textOpened']=True
            elif suffix=='.svg':
                from xml.etree import ElementTree
                ElementTree.parse(target);detail['svgOpened']=True
            elif suffix in {'.ttf','.otf','.woff','.woff2'}:
                from fontTools.ttLib import TTFont
                with TTFont(target)as font:
                    detail['fontOpened']=True;detail['fontGlyphs']=len(font.getGlyphOrder())
            else:detail['binaryOpenedAndCompared']=True
            opened.append(detail)
    lectures=[]
    for lesson in catalog:
        mapping=lesson['files'];audio=directory/mapping['audio'];video=directory/mapping['video']
        inspected=inspect_final_duration(audio,video,15)
        if not inspected['passed']:raise ValueError('解压后的整讲实际时长或媒体规格未通过。')
        deck=Presentation(directory/mapping['coursePptx'])
        if any(not slide.notes_slide.notes_text_frame.text.strip() for slide in deck.slides):
            raise ValueError('解压课件有页面缺少实际讲稿备注。')
        base=Path(lesson['lesson'])/lesson['language']/'sources'
        joint_path=directory/base/'s1/mooc/joint-plan.json'
        if joint_path.is_file():
            from .mooc_alignment import normalized
            joint=json.loads(joint_path.read_text())
            narrative=json.loads((directory/base/'s1/mooc/narrative.json').read_text())
            mixed=json.loads((directory/base/'s5'/lesson['language']/'mooc-manim/mixed-course.json').read_text())
            narration=json.loads((directory/base/'s3'/lesson['language']/'narration_structure.json').read_text())
            if mixed.get('contentRevision')!=narrative['revision'] or mixed.get('taskId')!=lesson['sourceTaskId']:
                raise ValueError('交付包内最终媒体与实际讲稿属于不同内容版本。')
            if len(deck.slides)!=len(joint['pages']) or len(narration['pages'])!=len(deck.slides):
                raise ValueError('交付课件、共同分镜和真实口述讲稿页数不一致。')
            for slide,page in zip(deck.slides,narration['pages']):
                if normalized(slide.notes_slide.notes_text_frame.text)!=normalized(page['script_text']):
                    raise ValueError('交付课件备注与该页真实配音讲稿不同。')
        lectures.append({'lesson':lesson['lesson'],'language':lesson['language'],'pages':len(deck.slides),
            'actualAudioAndVideo':inspected,'allDeliveredFilesComparedWithApprovedOriginals':True})
    report={'method':'actual_extraction_direct_byte_comparison_and_opening_every_delivered_file',
        'archive':str(archive_path),'extractedDirectory':str(directory),'openedFiles':opened,'lectures':lectures}
    write_json(directory.parent/(directory.name+'-inspection.json'),report);return report
