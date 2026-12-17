"""Recheck existing actual teaching against changed predecessor content."""
import copy
import json
from pathlib import Path

from .mooc_manim import write_json
from .mooc_acceptance import read_report,require_checks,CONTENT_CHECKS


OWN_CONTEXT_KEYS=('courseTitle','audience','language','courseRequirements','visualTheme','glossary','lesson','reservedFutureConcepts')
REFERENCE_REVIEW_OWN_KEYS=tuple(k for k in OWN_CONTEXT_KEYS if k!='glossary')


def same_own_teaching_context(first,second):
    return all((first or {}).get(key)==(second or {}).get(key)for key in OWN_CONTEXT_KEYS)


def refresh_reference_content(task,root,gateway,progress):
    root=Path(root);directory=root/'s1/mooc';path=directory/'joint-plan.json';narrative_path=directory/'narrative.json'
    if not path.is_file() or not narrative_path.is_file() or not (root/'s1/generated.pptx').is_file():return None
    if (directory/'pending-content-repair.json').is_file():return None
    joint=json.loads(path.read_text());narrative=json.loads(narrative_path.read_text());context=task['inputs']['moocContext']
    if narrative.get('schemaVersion')!=2 or any(joint['courseContext'].get(k)!=context.get(k) for k in REFERENCE_REVIEW_OWN_KEYS):return None
    if all(joint['courseContext'].get(k)==context.get(k) for k in ('previousLessons','glossary')):return None
    from .mooc_dependencies import compare_references
    comparison=compare_references(root,context)
    materials={u['id']:copy.deepcopy(u) for u in joint['sourceMaterials']}
    materials.update({u['id']:copy.deepcopy(u) for u in context['sources']})
    updated=copy.deepcopy(joint);updated.update(courseContext={k:copy.deepcopy(v) for k,v in context.items() if k!='sources'},
        previousContent=copy.deepcopy(context['previousLessons']),sourceMaterials=list(materials.values()),planRevision=context['planRevision'],
        courseAgreements={'glossary':copy.deepcopy(context['glossary']),'visualTheme':copy.deepcopy(context['visualTheme'])})
    from .mooc_joint_plan import validate_joint_page,repair_joint_plan
    prior=[];structural_issues=[]
    for number,page in enumerate(updated['pages']):
        try:updated['pages'][number]=validate_joint_page(page,page,context,updated['sourceMaterials'],prior)
        except (ValueError,KeyError) as error:
            structural_issues.append({'page':page['page_id'],'checkId':'Q02','location':'actual predecessor reference IDs',
                'message':str(error),'correction':'Update only the affected references and statements using the current actual predecessor content.'})
        prior.extend(c['id'] for c in page['claims'])
    run=directory/'reference-reviews'/('run-'+str(len(list((directory/'reference-reviews').glob('run-*')))+1));run.mkdir(parents=True)
    write_json(run/'before-joint-plan.json',joint);write_json(run/'current-reference-comparison.json',comparison)
    if structural_issues:issues=structural_issues
    else:
        from .pptx_render import render_pptx
        from .mooc_review import review_lecture_content
        progress(1,'running',55,{'step':'对照最新前置内容复核现有课件和讲稿，定位真正需要修改的页面'})
        images=render_pptx(root/'s1/generated.pptx',run/'actual-existing-ppt-images',width=1920)
        structure=json.loads((root/'s1/course_structure.json').read_text())
        previous_report=read_report(root/'mooc-checks/acceptance.json',task['id'],narrative['revision'])
        write_json(path,updated)
        report=review_lecture_content(updated,structure,images,gateway,root,narrative['revision'])
        write_json(run/'actual-existing-content-review.json',report);issues=report['issues']
        if not issues:
            # New source references were reviewed. Existing media retain the
            # same spoken text and visuals; final-file checks remain separate.
            previous_report['checks'].update({k:report['checks'][k] for k in CONTENT_CHECKS if k!='Q11'})
            require_checks(previous_report,CONTENT_CHECKS,'现有实际内容的前置引用复核',revision=narrative['revision'])
            narrative['referenceRevision']=narrative.get('referenceRevision',0)+1
            by_page={p['page_id']:p for p in updated['pages']}
            for page in narrative['pages']:page['sentences']=copy.deepcopy(by_page[page['page_id']]['sentences'])
            write_json(narrative_path,narrative);write_json(root/'mooc-checks/acceptance.json',previous_report)
            write_json(run/'reuse-result.json',{'actualPptUnchanged':True,'actualScriptUnchanged':True,'modifiedTeachingPages':[],
                'referencesRecheckedAgainstActualPredecessors':True,'referenceRevision':narrative['referenceRevision']})
            return {'pageCount':len(updated['pages']),'courseStructure':str(root/'s1/course_structure.json'),
                'lectureScript':str(root/'s1/lecture.txt'),'pptx':str(root/'s1/generated.pptx'),'inputMode':'topic',
                'reviewStatus':'existing_actual_content_reviewed_with_current_predecessors','changedPages':[],
                'contentAcceptance':str(root/'mooc-checks/acceptance.json'),'repairScope':[]}
    repaired=repair_joint_plan(updated,issues,gateway,run/'localized-reference-repair')
    write_json(directory/'joint-override.json',repaired)
    write_json(directory/'pending-content-repair.json',{'actualReferenceIssues':issues,'sourceComparison':comparison})
    return None
