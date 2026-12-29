"""Mandatory joint-planning, native PPT, rendered teaching review and revision."""
from __future__ import annotations

import copy
import json
import os
import shutil
from pathlib import Path

from .agent_request import checked_json
from .authoring_gateway import authoring_gateway
from .mooc_acceptance import pending_report,check_record,require_checks,read_report,CONTENT_CHECKS
from .mooc_animation import produce_reviewed_animation
from .mooc_context import page_context
from .mooc_joint_plan import build_joint_plan,repair_joint_plan
from .mooc_manim import write_json


def provisional_timing(page):
    """Internal visualization only. Never accepted as measured speech alignment."""
    script=page['script_text'];duration=float(page['targetSeconds']);position=0;steps=[]
    for action in page['actions']:
        sentence=next(s for s in page['sentences'] if s['id']==action['sentenceId'])
        prefix=''.join(s['text'] for s in page['sentences'][:page['sentences'].index(sentence)])
        offset=len(prefix)+sentence['text'].index(action['triggerText'])
        start=duration*offset/max(1,len(script))
        if steps:steps[-1]['end']=start
        steps.append({'id':action['id'],'start':start,'end':duration})
        position=offset
    if not steps or any(s['end']-s['start']<1/30 for s in steps):
        raise ValueError('分镜动作缺少可执行的时间间隔，需要修订共同教学计划。')
    return {'duration':duration,'steps':steps,'source':'joint_budget_internal_visual_review_only',
            'realSpeechMeasured':False,'finalAcceptance':False}


def narrative_from_joint(joint, scenes, structure, context, gateway, directory):
    from .mooc_plan import validate_coverage
    pages=[];effective_lesson=copy.deepcopy(context['lesson'])
    supplemental={name for page in joint['pages'] for name in page.get('supportingConcepts',[])}
    effective_lesson['introduces']=list(dict.fromkeys([*effective_lesson['introduces'],*sorted(supplemental-set(effective_lesson['uses']))]))
    for page in joint['pages']:
        row={'page_id':page['page_id'],'unitId':page['unitId'],'kind':page['visualKind'],
             'purpose':page['purpose'],'script_text':page['script_text'],'concepts':page['concepts']+page.get('supportingConcepts',[]),
             'targetSeconds':page['targetSeconds'],'script_source':'joint_teaching_plan',
             'sentences':page['sentences'],'visualObjects':page['visualObjects'],'claims':page['claims'],
             'actions':page['actions'],'sourceIds':page['sourceIds']}
        if page['visualKind']=='manim':row['scene']=copy.deepcopy(scenes[str(page['page_id'])]['scene'])
        pages.append(row)
    actual=[{**p,'script_text':next(v['script_text'] for v in pages if v['page_id']==p['page_id'])} for p in structure['pages']]
    coverage_input={'lesson':effective_lesson,'ownerSummary':joint.get('ownerSummary'),'actualPages':[{'page_id':p['page_id'],'title':p.get('title',''),
        'key_points':p.get('key_points',[]),'script_text':p['script_text']} for p in actual]}
    coverage_file=Path(directory)/'actual-coverage.json';coverage_request=Path(directory)/'actual-coverage-input.json'
    if coverage_file.is_file() and coverage_request.is_file() and json.loads(coverage_request.read_text())==coverage_input:
        coverage=validate_coverage(json.loads(coverage_file.read_text()),actual,effective_lesson)
    else:coverage=checked_json(authoring_gateway(gateway),
        'Index what this ENTIRE ACTUAL lecture explains. Return JSON '
        '{"summary":"actual specific teaching covered","conceptReferences":[{"concept":"exact planned name",'
        '"page":1,"quote":"exact original teaching words"}]}. '
        'Cover every concept introduced in this lecture using real narration or slide text. Do not invent references '
        'or count a mention as proof of adequate explanation; independent teaching review follows. '
        'When ownerSummary is supplied, preserve it exactly; its semantic accuracy will be independently reviewed.\n'
        +json.dumps(coverage_input,ensure_ascii=False),
        lambda value:validate_coverage(value,actual,effective_lesson),Path(directory)/'coverage-requests',max_output_tokens=5000)
    write_json(coverage_file,coverage);write_json(coverage_request,coverage_input)
    if joint.get('ownerSummary') is not None:
        coverage['summary']=joint['ownerSummary'];write_json(coverage_file,coverage)
    return {**coverage,'schemaVersion':2,'revision':joint.get('contentRevision',0),
            'planRevision':context['planRevision'],'pages':pages,'reviewMode':'independent_full_lecture_and_actual_frames',
            'visualAcceptance':'pending_independent_review','jointPlan':str(Path(directory)/'joint-plan.json')}


def complete_qualified_reviewed_content(runner,task,root,joint,gateway,progress):
    from .mooc_qualified_revision_assets import prepare_explicit_qualified_component_plan
    from .mooc_qualified_revision_content import produce_qualified_component_content
    from .mooc_qualified_revision_review import review_current_qualified_content
    from .mooc_narrative import apply_narrative
    from .course_agent import save_structure
    from .narration import export_lecture_text
    from .mooc_revision import media_repair_scope
    root=Path(root);directory=root/'s1/mooc'
    plan=prepare_explicit_qualified_component_plan(runner,task,root,joint,gateway)
    if plan is None:raise ValueError('明确组件内容入口缺少本次实际来源计划。')
    def content_progress(completed,total,page,step):
        progress(1,'running',28+round(50*completed/total),
            {'step':step,'page':page,'actualCompletedPageAssets':completed,'actualTotalPageAssets':total})
    produced=produce_qualified_component_content(runner,task,root,joint,plan,gateway,content_progress)
    base=root.parent/task['baseTaskId'];structure=copy.deepcopy(json.loads((base/'s1/course_structure.json').read_text()))
    if len(structure['pages'])!=len(joint['pages']):raise ValueError('明确组件版本不能更改当前实际页面集合。')
    for row,page in zip(structure['pages'],joint['pages']):
        if row['page_id']!=page['page_id']:raise ValueError('实际PPT结构和当前讲稿页序不同。')
        row.update(title=page['title'],purpose=page['purpose'],script_text=page['script_text'])
    structure.update(task_id=task['id'],generated_pptx=produced['pptRecord']['actualPptx'],total_pages=len(joint['pages']),
        generation={'provider':'actual_qualified_source_components','actualSourceChoice':plan['actualChoiceFile'],
            'actualRootSourceReview':plan['actualQualifiedSourceReviewIdentity'],'actualOriginalGenerationRecordsRetained':True,
            'actualNewImageModelCalls':0,'actualBeforeAcceptanceTransferred':False})
    narrative=narrative_from_joint(joint,produced['scenes'],structure,task['inputs']['moocContext'],gateway,directory)
    structure=apply_narrative(structure,narrative)
    write_json(directory/'narrative.json',narrative);save_structure(structure,root/'s1/course_structure.json')
    review_current_qualified_content(runner,task,root,joint,structure,produced,gateway)
    lecture=export_lecture_text(structure,root/'s1/lecture.txt')
    owner_request=directory/'pending-content-repair.json'
    if owner_request.is_file():
        retained=directory/'qualified-component-revision/actual-owner-change-request.json'
        if retained.exists()and retained.read_bytes()!=owner_request.read_bytes():raise ValueError('已有原始请求不能覆盖。')
        if not retained.exists():shutil.copy2(owner_request,retained)
        owner_request.unlink()
    return {'pageCount':len(joint['pages']),'courseStructure':str(root/'s1/course_structure.json'),
        'lectureScript':str(lecture),'pptx':str(root/'s1/generated.pptx'),'inputMode':'topic',
        'reviewStatus':'content_checks_passed_final_media_pending','contentAcceptance':str(root/'mooc-checks/acceptance.json'),
        'repairScope':media_repair_scope(json.loads((base/'s1/mooc/joint-plan.json').read_text()),joint)}


def retain_verified_actual_animation(root,page,baseline,previous_scenes,context,verification):
    """Keep the actual final program when unrelated teaching is regenerated."""
    if not baseline or baseline['courseAgreements']['visualTheme']!=context['visualTheme']:return None
    old=next((value for value in baseline['pages']if value['page_id']==page['page_id']),None)
    if old!=page or str(page['page_id'])not in previous_scenes:return None
    root=Path(root);code=context['language'];folder=root/'s5'/code/'mooc-manim'/f'page-{page["page_id"]:03d}'
    accepted=folder/'actual-speech-render/accepted-render.json';input_file=folder/'render-input.json'
    timeline_file=root/'runtime'/code/'s3_output/timeline.json'
    if not verification or not all(path.is_file()for path in (accepted,input_file,timeline_file)):return None
    try:
        require_checks(verification,['Q11'],'既有实际动画复用',revision=verification['revision'])
        timeline=json.loads(timeline_file.read_text())
        audio=next(item for item in timeline['pages']if item['page_id']==page['page_id'])
        from .mooc_alignment import measured_word_alignment
        timing=measured_word_alignment(page,audio['wav_path'],float(audio['duration']))
        scene=previous_scenes[str(page['page_id'])]['scene']
        if json.loads(input_file.read_text())!={'scene':scene,'timing':timing,'theme':context['visualTheme']}:return None
        saved=json.loads(accepted.read_text());result=saved['result']
        if saved['scene']!=scene:return None
        from .mooc_animation import render_checkpoint_matches
        if not render_checkpoint_matches(result,scene):return None
        source=Path(result['source']).resolve()
        if not source.is_relative_to(root.resolve())or source.read_text().strip()!=scene['program'].strip():return None
        if json.loads(Path(result['scene']).read_text())!=scene or json.loads(Path(result['timing']).read_text())!=timing:return None
        if not all(Path(result[key]).is_file()for key in ('video','keyframe','review','renderedTiming')):return None
        if json.loads(Path(result['review']).read_text()).get('issues'):return None
        return {'scene':scene,'result':result,'repairHistory':saved.get('repairHistory',[]),
                'actualSpeechRenderReusedForUnchangedTeaching':True}
    except (OSError,ValueError,KeyError,StopIteration):return None


def generate_reviewed_content(task, root, gateway, progress,actual_runner=None):
    from .course_agent import CourseStructureAgent,save_structure
    from .deeppresenter_native import generate_native
    from .mooc_review import review_lecture_content
    from .mooc_ppt_binding import bind_actual_viewports,insert_actual_keyframes
    from .mooc_narrative import apply_narrative
    from .pptx_render import render_pptx
    from .pptx_notes import write_speaker_notes
    from .narration import export_lecture_text
    root=Path(root);directory=root/'s1/mooc';directory.mkdir(parents=True,exist_ok=True)
    output=root/'s1/generated.pptx';context=task['inputs']['moocContext']
    baseline_path=directory/'joint-plan.json';baseline=json.loads(baseline_path.read_text()) if baseline_path.is_file() else None
    baseline_narrative=directory/'narrative.json'
    baseline_verification=(read_report(root/'mooc-checks/acceptance.json',root.name,json.loads(baseline_narrative.read_text())['revision'])
                           if baseline_narrative.is_file()else None)
    old_scenes=directory/'animation-manifest.json'
    previous_scenes=json.loads(old_scenes.read_text())if old_scenes.is_file()else{}
    from .mooc_reference_review import refresh_reference_content
    reused=refresh_reference_content(task,root,gateway,progress)
    if reused is not None:
        if task['inputs'].get('actualMoocOperationId')is None:return reused
        if actual_runner is None:raise ValueError('明确组件修改缺少当前实际normal runner。')
        joint=json.loads((directory/'joint-plan.json').read_text())
        from .mooc_qualified_revision_planner import plan_current_operation_components
        planned=plan_current_operation_components(actual_runner,task,root,joint,gateway,progress)
        if planned is not None:return complete_qualified_reviewed_content(actual_runner,task,root,joint,gateway,progress)
        raise ValueError('当前引用修订已保留正文，但实际组件规划要求真实新素材，需按具体生成要求继续。')
    progress(1,'running',8,{'step':'在课件生成前共同规划全部讲稿、来源、对象与动作'})
    override=directory/'joint-override.json'
    if override.is_file():
        candidate=json.loads(override.read_text())
        from .mooc_reference_review import OWN_CONTEXT_KEYS
        same_requirements=all(candidate['courseContext'].get(k)==context.get(k) for k in OWN_CONTEXT_KEYS)
        if candidate['lessonId']!=context['lesson']['id'] or candidate['planRevision']!=context['planRevision'] and not same_requirements:
            raise ValueError('内容修订属于其他整课版本或讲次。')
        joint=candidate
        joint['planRevision']=context['planRevision']
        materials={u['id']:copy.deepcopy(u) for u in joint['sourceMaterials']}
        materials.update({u['id']:copy.deepcopy(u) for u in context['sources']})
        joint.update(courseContext={k:copy.deepcopy(v) for k,v in context.items() if k!='sources'},
            previousContent=copy.deepcopy(context['previousLessons']),sourceMaterials=list(materials.values()),
            courseAgreements={'glossary':copy.deepcopy(context['glossary']),'visualTheme':copy.deepcopy(context['visualTheme'])})
    else:joint=build_joint_plan(task,gateway,directory,progress=lambda record:progress(1,'running',
        8+round(15*record['generatedUnits']/max(1,record['plannedUnits'])),
        {'step':'编排完整讲稿、画面和来源，随后执行独立审查','page':record['currentPage'],
         'generatedUnits':record['generatedUnits'],'totalUnits':record['plannedUnits']}))
    from .mooc_review import review_joint_plan_before_media
    from .mooc_material_locations import attach_location_catalog
    by_material={}
    for unit in joint['sourceMaterials']:
        if unit.get('path') and unit.get('sourceId'):
            by_material.setdefault((unit['path'],unit['sourceId']),[]).append(unit)
    for (path,source_id),units in by_material.items():
        attach_location_catalog(units,path,source_id)
    if actual_runner is not None and task['inputs'].get('actualMoocOperationId')is not None:
        from .mooc_actual_quality_materials import resume_accepted_quality_joint
        joint=resume_accepted_quality_joint(actual_runner,task,root,joint)
    manifest=root/'s1/generation-manifest.json'
    previous=json.loads(manifest.read_text()) if manifest.is_file() else None
    feedback=directory/'pending-content-repair.json'
    repair_feedback=json.loads(feedback.read_text()) if feedback.is_file() else None;repair_history=[]
    for attempt in range(4):
        joint=review_joint_plan_before_media(joint,gateway,directory/'independent-joint-review',
            progress=lambda record:progress(1,'running',24,record))
        version=directory/'content-versions'/f'version-{attempt+1:02d}';version.mkdir(parents=True,exist_ok=True)
        current_joint_file=directory/'joint-plan.json'
        if not current_joint_file.is_file() or json.loads(current_joint_file.read_text())!=joint:
            write_json(current_joint_file,joint)
        write_json(version/'joint-plan.json',joint)
        if task['inputs'].get('actualMoocOperationId')is not None and actual_runner is not None and task['inputs'].get('qualifiedComponentRevisionChoices')is None:
            from .mooc_qualified_revision_planner import plan_current_operation_components
            plan_current_operation_components(actual_runner,task,root,joint,gateway,progress)
        if task['inputs'].get('qualifiedComponentRevisionChoices')is not None:
            if actual_runner is None:raise ValueError('明确组件修改缺少当前实际normal runner。')
            return complete_qualified_reviewed_content(actual_runner,task,root,joint,gateway,progress)
        from .mooc_incremental_content import reuse_selected_no_visual_change_content
        unchanged_graphics = reuse_selected_no_visual_change_content(task,root,joint,gateway,progress)
        if unchanged_graphics is not None:
            return unchanged_graphics
        # The official renderer supplies a real teaching image before a reviewed
        # animation exists. Mathematical animation failures must not prevent PPT creation.
        native_joint=copy.deepcopy(joint)
        for page in native_joint['pages']:page.pop('previewAsset',None)
        progress(1,'running',25,{'step':'先生成官方 DeepPresenter-native 完整课件并审阅实际页面','attempt':attempt+1})
        generation=generate_native(task['inputs']['topic'],output,pages=len(joint['pages']),
            audience=context['audience'],minutes=context['lesson']['minutes'],language=context['language'],
            requirements=task['inputs'].get('requirements',''),source_material=joint['sourceMaterials'],
            teaching_plan=native_joint,repair_feedback=repair_feedback,previous_generation=previous)
        previous=generation
        if generation.get('generator')=='user-approved-temporary-deck':
            from .mooc_ppt_binding import bind_approved_temporary_viewports
            bindings=bind_approved_temporary_viewports(output,joint,generation['viewportBindingsPath'])
        else:
            bindings=bind_actual_viewports(output,joint,generation['inspectionDirectory'])
        write_json(directory/'viewport-bindings.json',bindings)
        initial_deck=version/'native-before-animations.pptx'
        shutil.copy2(output,initial_deck)
        initial_images=render_pptx(initial_deck,version/'native-before-animations-images',width=1920)
        if len(initial_images)!=len(joint['pages']):raise RuntimeError('官方初始课件的实际页面渲染不完整。')
        write_json(version/'native-ppt-stage.json',{'pptx':str(initial_deck),'images':[str(p)for p in initial_images],
            'generator':generation['generator'],'viewportBindings':bindings,
            'status':'native_ppt_generated_mathematical_animations_pending','courseAcceptance':'not_passed'})
        python=os.environ.get('SMARTCOURSE_MANIM_PYTHON') or str(Path(os.environ['SMARTCOURSE_ROOT'])/'envs/manim/bin/python')
        if any(page['visualKind']=='manim'for page in joint['pages'])and not Path(python).is_file():
            raise RuntimeError('正式课件已保存；数学动画解释器不存在，后续动画与课程验收仍未通过。')
        scenes={}
        for page in joint['pages']:
            if page['visualKind']!='manim':continue
            retained=retain_verified_actual_animation(root,page,baseline,previous_scenes,context,baseline_verification)
            if retained:
                scenes[str(page['page_id'])]=retained
                continue
            dest=directory/'animations'/page['unitId'];request_file=dest/'teaching-input.json'
            accepted=dest/'accepted-render.json'
            expected={'page':page,'theme':context['visualTheme'],'timing':provisional_timing(page)}
            cached=json.loads(accepted.read_text()) if accepted.is_file() else None
            from .mooc_animation import render_checkpoint_matches
            if cached and request_file.is_file() and json.loads(request_file.read_text())==expected and render_checkpoint_matches(cached['result'],cached['scene']):
                scene,result,history=cached['scene'],cached['result'],cached['repairHistory']
            else:
                progress(1,'running',42,{'step':'课件已生成，单独制作数学动画并检查实际画面','page':page['page_id']})
                scene,result,history=produce_reviewed_animation(page,context,gateway,dest,expected['timing'],python,page_context(joint,page['page_id']))
                write_json(request_file,expected)
            scenes[str(page['page_id'])]={'scene':scene,'result':result,'repairHistory':history}
        insert_actual_keyframes(output,{int(k):v['result']['keyframe'] for k,v in scenes.items()},bindings)
        # Save the actual replacement shape IDs, preserving the verified geometry.
        from pptx import Presentation
        deck=Presentation(output)
        for pid,binding in bindings.items():
            shape=next(s for s in deck.slides[int(pid)-1].shapes if s.name=='MANIM_VIEWPORT_'+binding['unitId'])
            binding['shapeId']=shape.shape_id
        write_json(directory/'viewport-bindings.json',bindings)
        structure=CourseStructureAgent().from_pptx(output,task['id'])
        narrative=narrative_from_joint(joint,scenes,structure,context,gateway,directory)
        structure=apply_narrative(structure,narrative)
        structure.update(input_mode='topic',course_topic=task['inputs']['topic'],generation=generation,
                         language_code=context['language'],total_pages=len(joint['pages']),generated_pptx=str(output))
        write_speaker_notes(output,structure['pages']);write_json(directory/'narrative.json',narrative)
        save_structure(structure,root/'s1/course_structure.json')
        images=render_pptx(output,version/'actual-ppt-images',width=1920)
        if len(images)!=len(joint['pages']):raise RuntimeError('实际课件页面渲染不完整。')
        progress(1,'running',76,{'step':'独立检查全部课件、讲稿、来源、数学、前置内容及动画画面','attempt':attempt+1})
        review=review_lecture_content(joint,structure,images,gateway,root,narrative['revision'])
        shutil.copytree(root/'mooc-checks/content',version/'reviews',dirs_exist_ok=True)
        write_json(version/'review.json',review)
        if review['issues']:
            repair_feedback=review['issues'];repair_history.append({'attempt':attempt+1,'issues':repair_feedback,'directory':str(version)})
            write_json(directory/'content-repair-history.json',repair_history)
            if attempt==3:raise RuntimeError('实际教学内容审查仍有未处理问题，已保留问题与修订历史。')
            joint=repair_joint_plan(joint,repair_feedback,gateway,version/'localized-joint-repair')
            continue
        report=pending_report(task['id'],narrative['revision'])
        report['checks'].update({k:v for k,v in review['checks'].items() if k in CONTENT_CHECKS})
        animation_files=[]
        for item in scenes.values():
            if not item['result'].get('artifactVersions'):raise ValueError('实际动画缺少完整程序、输入、素材和画面版本记录。')
            animation_files.extend(item['result']['artifactVersions'])
        write_json(directory/'animation-manifest.json',scenes)
        report['checks']['Q11']=check_record('Q11','passed',method='actual_generic_program_render_and_independent_frame_review',
            artifacts=animation_files,measurements={'scenes':len(scenes),'timingPhase':'internal_visual_review_only','realSpeechFinalRenderRequired':True})
        require_checks(report,CONTENT_CHECKS,'整讲真实内容审查',revision=narrative['revision'])
        report['status']='content_checks_passed_final_media_pending';write_json(root/'mooc-checks/acceptance.json',report)
        narrative['visualAcceptance']='reviewed_actual_ppt_and_animation_frames';write_json(directory/'narrative.json',narrative)
        feedback.unlink(missing_ok=True)
        if override.is_file():write_json(override,joint)
        lecture=export_lecture_text(structure,root/'s1/lecture.txt')
        from .mooc_revision import media_repair_scope
        scope=media_repair_scope(baseline,joint)
        write_json(directory/'actual-media-update-scope.json',{'repairScope':scope,'comparedActualJointVersions':True})
        return {'pageCount':len(joint['pages']),'courseStructure':str(root/'s1/course_structure.json'),
            'lectureScript':str(lecture),'pptx':str(output),'inputMode':'topic','reviewStatus':'content_checks_passed_final_media_pending',
            'contentAcceptance':str(root/'mooc-checks/acceptance.json'),'repairScope':scope}
    raise RuntimeError('实际课程内容尚未通过检查。')
