"""Revise authoritative teaching units and retain immutable task versions."""
from __future__ import annotations

from .authoring_gateway import authoring_gateway

import copy
import json
import shutil
from pathlib import Path

from .agent_request import checked_json
from .mooc_acceptance import pending_report
from .mooc_context import page_context
from .mooc_joint_plan import validate_joint_page,validate_outline,repair_joint_plan
from .mooc_manim import write_json


def validate_requested_edit(before,after,kind):
    if kind is None:return
    if kind not in {'script','parameter','layout'}:raise ValueError('页面修改类型无效。')
    from .mooc_operation_checks import _numeric_values
    old_values=[obj.get('semanticValues') for obj in before['visualObjects']]
    new_values=[obj.get('semanticValues') for obj in after['visualObjects']]
    numbers_changed=_numeric_values(old_values)!=_numeric_values(new_values)
    if before['visualKind']!=after['visualKind']:raise ValueError('当前修改不能更换该教学单元的展示方式。')
    if kind=='layout':
        if before['script_text']!=after['script_text'] or old_values!=new_values or before['claims']!=after['claims']:
            raise ValueError('布局修改必须保留完整讲稿、教学数值和论述，只调整实际视觉布局。')
        if all(before.get(key)==after.get(key)for key in ('visualDescription','visualObjects')):
            raise ValueError('布局修改尚未指定实际对象的位置或尺寸变化。')
    elif kind=='script':
        if before['script_text']==after['script_text']:raise ValueError('讲稿修改没有改变实际讲解。')
        if numbers_changed:raise ValueError('本次讲稿修改需要保留教学案例的原数值。')
    elif not numbers_changed:raise ValueError('参数修改必须改变实际教学数值，不能只修改文字标签。')


def media_repair_scope(before,after):
    previous={p['page_id']:p for p in (before or {}).get('pages',[])};scope=[]
    for page in after['pages']:
        old=previous.get(page['page_id'])
        if old is None or old['script_text']!=page['script_text']:
            scope.append({'page':page['page_id'],'language':'source','kind':'script'});continue
        visual=('title','purpose','visualKind','visualDescription','visualObjects','actions')
        if any(old.get(key)!=page.get(key) for key in visual):scope.append({'page':page['page_id'],'language':'source','kind':'layout'})
    return scope


def page_reference_graph(joint):
    owners={};references={}
    for page in joint['pages']:
        pid=page['page_id']
        for key in ('claims','visualObjects','sentences','actions'):
            for item in page[key]:owners[item['id']]=pid
        refs=set()
        for claim in page['claims']:refs.update(claim.get('derivedFrom',[]))
        for sentence in page['sentences']:
            refs.update(sentence.get('claimIds',[]));refs.update(sentence.get('objectIds',[]));refs.update(sentence.get('actionIds',[]))
        for action in page['actions']:refs.update(action.get('objectIds',[]));refs.add(action['sentenceId'])
        references[pid]=refs
    return {'owners':owners,'pageReferences':references}


def affected_pages(before,after,selected):
    graph=page_reference_graph(before);changed=set();affected={selected}
    original={p['page_id']:p for p in before['pages']}
    for page in after['pages']:
        old=original[page['page_id']]
        for key in ('claims','visualObjects','sentences','actions'):
            a={v['id']:v for v in old[key]};b={v['id']:v for v in page[key]}
            changed.update(identifier for identifier in a.keys()|b.keys() if a.get(identifier)!=b.get(identifier))
    while True:
        additions={pid for pid,refs in graph['pageReferences'].items() if refs&changed}-affected
        if not additions:break
        affected.update(additions)
        changed.update(identifier for identifier,pid in graph['owners'].items() if pid in additions)
    return sorted(affected),sorted(changed)


def edit_joint(joint,page_id,payload,gateway,directory):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    original=next(p for p in joint['pages'] if p['page_id']==page_id)
    prior=[c['id'] for p in joint['pages'] if p['page_id']<page_id for c in p['claims']]
    context={**joint['courseContext'],'sources':joint['sourceMaterials']}
    supplied=payload.get('pageContent') or {}
    def validate(value):
        if not isinstance(value,dict) or value.get('page_id')!=page_id:raise ValueError('修改必须对应指定的实际教学页面。')
        outline={k:copy.deepcopy(value.get(k,original[k])) for k in ('page_id','unitId','title','purpose','concepts','visualKind','visualDescription','targetSeconds','materialQuery')}
        for key in ('page_id','unitId','concepts','targetSeconds'):
            if outline[key]!=original[key]:raise ValueError('局部修改不能改变页面编号、概念范围或整讲时间预算。')
        if original.get('measuredCharacterRate'):outline['measuredCharacterRate']=original['measuredCharacterRate']
        page=validate_joint_page(value,outline,context,joint['sourceMaterials'],prior)
        if page['visualKind']=='static' and page['actions']:raise ValueError('静态页面不能保留需要随时间执行的动画动作。')
        if 'script_text' in supplied and page['script_text']!=supplied['script_text'].strip():raise ValueError('手工修改的讲稿需要保留实际原文；相关对象和动作须与其共同修订。')
        if 'purpose' in supplied and page['purpose']!=supplied['purpose'].strip():raise ValueError('页面教学目的与用户填写的内容不一致。')
        validate_requested_edit(original,page,payload.get('changeKind'))
        from .mooc_edit_intent import review_requested_edit
        intent=review_requested_edit(original,page,payload,gateway,directory/'edit-intent-review')
        if intent['issues']:
            raise ValueError('实际修改尚未满足原始要求：'+json.dumps(intent['issues'],ensure_ascii=False))
        return page
    revised=copy.deepcopy(joint)
    page=checked_json(authoring_gateway(gateway),
        'Apply the owner edit to this ACTUAL joint teaching unit. Return the full page JSON, including the existing '
        'page_id, unitId, title, purpose, concepts, visualKind, visualDescription, targetSeconds, materialQuery, claims, '
        'visualObjects, sentences and actions, with all original ID-prefix conventions. '
        'Update every linked spoken sentence, claim, mathematical assumption/value, figure object and action together. '
        'Retain unaffected teaching and real source support. Preserve the complete manual script exactly when supplied; '
        'split it into sentence records whose concatenation equals that exact text. '
        'If converting to static, represent all necessary reasoning in the actual static visual and remove temporal action references. '
        'If converting to Manim, define new useful visual actions without choosing a fixed animation template. '
        'Do not change the lesson scope or time budget, invent passages, add filler or self-approve the revision.\n'
        +json.dumps({'instruction':payload.get('instruction'),'requestedChangeKind':payload.get('changeKind'),
            'manualFields':supplied,'actualPage':original,
            'context':page_context(joint,page_id),'completePageOutline':[{k:p[k] for k in ('page_id','unitId','title','concepts','visualKind','purpose','targetSeconds','materialQuery','visualDescription')} for p in joint['pages']]},ensure_ascii=False),
        validate,directory/'selected-page-requests',local_repair=True,max_output_tokens=12000)
    revised['pages'][page_id-1]=page
    validate_outline({'pages':revised['pages']},context)
    affected,changed=affected_pages(joint,revised,page_id)
    other=[pid for pid in affected if pid!=page_id]
    if other:
        from .mooc_reference_edit_review import review_and_update_referenced_pages
        revised=review_and_update_referenced_pages(joint,revised,affected,gateway,
            directory/'referenced-page-impact-reviews',payload)
    revised['contentRevision']=joint.get('contentRevision',0)+1
    if payload.get('contentSummary') is not None:
        from .mooc_plan import _text
        revised['ownerSummary']=_text(payload['contentSummary'],4000,'用户填写的本讲内容')
    changed_pages=[p['page_id'] for p,old in zip(revised['pages'],joint['pages']) if p!=old]
    history={'selectedPage':page_id,'affectedPages':affected,'changedPages':changed_pages,'changedObjectOrClaimIds':changed,
        'beforeRevision':joint.get('contentRevision',0),'afterRevision':revised['contentRevision'],
        'method':'actual_declared_claim_sentence_object_action_references','acceptance':'pending_actual_regeneration_and_independent_review'}
    write_json(directory/'before-joint.json',joint);write_json(directory/'after-joint.json',revised)
    write_json(directory/'change-graph.json',history)
    return revised,history


def clone_task(app,base,owner):
    base_root=app.studio.root(base['id']).resolve()
    inputs=copy.deepcopy(base['inputs']);inputs.update(moocContentPause=True,moocSpeechPause=True)
    previous_execution={key:inputs.pop(key)for key in('actualMoocOperationId','speechSentenceRevision',
        'actualNormalSyncSelection','actualQualifiedSyncSelection','qualifiedComponentRevision','qualifiedComponentRevisionChoices')if key in inputs}
    task=app.add_task({'name':base['name'].split(' · 修订版')[0]+' · 修订版','mode':base['mode'],'inputs':inputs,
        'sourceLanguage':base['sourceLanguage'],'targetLanguages':base['targetLanguages'],'voiceId':base.get('voiceId','default'),
        'autoExecute':False},owner)
    root=app.studio.root(task['id']).resolve()
    shutil.copytree(base_root,root,dirs_exist_ok=True,ignore=shutil.ignore_patterns('tmp','cache','*.log','performance-report.json','execution-journal.json','execution-context.json','result-manifest.json','final_video.mp4','captioned.mp4','course.mp4'))
    def replace(value):
        if isinstance(value,str):
            if value==base['id']:return task['id']
            return value.replace(str(base_root),str(root)).replace('/tasks/'+base['id']+'/', '/tasks/'+task['id']+'/')
        if isinstance(value,list):return [replace(v) for v in value]
        if isinstance(value,dict):return {replace(k):replace(v) for k,v in value.items()}
        return value
    for path in root.rglob('*'):
        if not path.is_file():continue
        if path.suffix=='.json':
            before=json.loads(path.read_text());after=replace(before)
            if before!=after:write_json(path,after)
        elif path.suffix in {'.html','.css','.svg','.py','.md','.txt','.srt','.ass'}:
            try:before=path.read_text()
            except UnicodeError:continue
            after=replace(before)
            if before!=after:path.write_text(after)
    approval=root/'mooc-checks/acceptance.json';original_approval=base_root/'mooc-checks/acceptance.json'
    if approval.is_file() and original_approval.is_file():
        retained=json.loads(approval.read_text());original=json.loads(original_approval.read_text());comparisons={}
        def unchanged(source,target):
            key=(str(source),str(target))
            if key in comparisons:return comparisons[key]
            same=True
            with source.open('rb') as a,target.open('rb') as b:
                while True:
                    x,y=a.read(1024*1024),b.read(1024*1024)
                    if x!=y:same=False;break
                    if not x:break
            if not same and source.suffix=='.json':
                same=replace(json.loads(source.read_text()))==json.loads(target.read_text())
            elif not same and source.suffix in {'.html','.css','.svg','.py','.md','.txt','.srt','.ass'}:
                same=replace(source.read_text())==target.read_text()
            comparisons[key]=same;return same
        for qid,record in retained['checks'].items():
            if record.get('status')!='passed':continue
            versions={};valid=True
            for name in record.get('inspectedArtifacts',[]):
                target=Path(name);source=Path(str(target).replace(str(root),str(base_root)))
                if not target.is_file() or not source.is_file():valid=False;break
                source_stat=source.stat();expected={'bytes':source_stat.st_size,'modifiedNs':source_stat.st_mtime_ns}
                if original['checks'][qid].get('artifactVersions',{}).get(str(source))!=expected or not unchanged(source,target):
                    valid=False;break
                stat=target.stat();versions[str(target)]={'bytes':stat.st_size,'modifiedNs':stat.st_mtime_ns}
            if valid:record.update(artifactVersions=versions,relocationReview='actual_file_bytes_or_only_declared_workspace_path_relocation')
            else:record.update(status='pending',issues=[{'message':'当前版本文件或其原始通过记录已变化，需要重新审查。'}])
        write_json(approval,retained)
        for path in root.rglob('accepted-render.json'):
            cache=json.loads(path.read_text());render=cache.get('result',{});versions=render.get('artifactVersions')
            original_path=base_root/path.relative_to(root)
            if not versions or not original_path.is_file():continue
            original_cache=json.loads(original_path.read_text()).get('result',{}).get('artifactVersions',{})
            current_versions={};valid=True
            for name in versions:
                target=Path(name);source=Path(name.replace(str(root),str(base_root)))
                if not target.is_file()or not source.is_file():valid=False;break
                source_version={'bytes':source.stat().st_size,'modifiedNs':source.stat().st_mtime_ns}
                if original_cache.get(str(source))!=source_version or not unchanged(source,target):valid=False;break
                current_versions[str(target)]={'bytes':target.stat().st_size,'modifiedNs':target.stat().st_mtime_ns}
            if valid:
                render['artifactVersions']=current_versions
                cache['relocationReview']='original_file_versions_and_direct_bytes_or_only_declared_workspace_path_relocation'
                write_json(path,cache)
    retained_component_inputs=[]
    if previous_execution.get('qualifiedComponentRevision') is not None:
        for relative in ['s1/mooc/qualified-component-planning','s1/mooc/qualified-component-revision']:
            current_directory=root/relative;original_directory=base_root/relative
            if not current_directory.exists():continue
            for current_file in current_directory.rglob('*'):
                if not current_file.is_file():continue
                original_file=original_directory/current_file.relative_to(current_directory)
                if not original_file.is_file():raise ValueError('原组件计划复制中出现未知文件，保留当前新任务并停止。')
                if current_file.suffix=='.json':
                    equal=replace(json.loads(original_file.read_text()))==json.loads(current_file.read_text())
                elif current_file.suffix in {'.html','.css','.svg','.py','.md','.txt','.srt','.ass'}:
                    equal=replace(original_file.read_text())==current_file.read_text()
                else:equal=current_file.read_bytes()==original_file.read_bytes()
                if not equal:raise ValueError('原组件计划除声明路径迁移外发生变化，不能作为新请求输入。')
            retained=root/'retained-prior-qualified-component-inputs'/relative
            if retained.exists():raise ValueError('已有组件计划历史目录不能覆盖。')
            retained.parent.mkdir(parents=True,exist_ok=True);shutil.move(str(current_directory),str(retained))
            retained_component_inputs.append({'originalSource':str(original_directory),'actualRetainedCopy':str(retained),
                'actualMethod':'direct_bytes_or_exact_declared_clone_path_relocation','actualNewOperationAuthorizationGranted':False})
        write_json(root/'retained-prior-qualified-component-inputs/actual-retention.json',{
            'actualBaseTaskId':base['id'],'actualCurrentTaskId':task['id'],'actualRows':retained_component_inputs})
    def bind(value,data):
        value.update(inputs=replace(inputs),assets=replace(base.get('assets',{})),outputs={},
            baseTaskId=base['id'],rootTaskId=base.get('rootTaskId',base['id']),status='needs_regeneration')
        for key in ('teacherProfileId','teachingMemory','courseMemory','translationPolicy','courseMembers'):
            if key in base:value[key]=replace(copy.deepcopy(base[key]))
        for stage in value['stages']:stage.update(status='waiting',progress=0)
    app.mutate_task(task['id'],bind)
    write_json(root/'revision-origin.json',{'baseTaskId':base['id'],'retainedOriginalRoot':str(base_root),
        'currentTaskId':task['id'],'status':'new_revision_pending_actual_regeneration_and_checks',
        'reuseValidation':'input_and_actual_media_comparisons_required'})
    if previous_execution:write_json(root/'revision-retained-base-execution-inputs.json',{
        'actualBaseTaskId':base['id'],'actualCurrentTaskId':task['id'],'actualOriginalExecutionInputs':previous_execution,
        'actualNewOperationOrMediaAcceptanceTransferred':False})
    return app.get_task(task['id']),root
