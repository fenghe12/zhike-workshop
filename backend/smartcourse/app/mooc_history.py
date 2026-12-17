"""Actual predecessor pages, claims, objects and versioned reference locations."""
import copy
import json
from pathlib import Path


def lecture_content_record(root,task_id,narrative):
    result={k:copy.deepcopy(narrative[k]) for k in ('summary','coveredConcepts','conceptReferences','reviewMode')}
    if narrative.get('schemaVersion')!=2:return result
    path=Path(root)/'s1/mooc/joint-plan.json'
    if not path.is_file():raise ValueError('实际前置讲次缺少共同教学计划。')
    joint=json.loads(path.read_text())
    if [(p['page_id'],p['script_text']) for p in joint['pages']]!=[(p['page_id'],p['script_text']) for p in narrative['pages']]:
        raise ValueError('前置内容原文与已审阅讲稿不是同一版本。')
    result.update(sourceTaskId=task_id,contentRevision=narrative['revision'],actualContentPath=str(path),
        actualPages=copy.deepcopy(joint['pages']),actualIndexVersion=1)
    animations=Path(root)/'s1/mooc/animation-manifest.json'
    actual_manifest=None;actual_images=[]
    from .mooc_acceptance import require_lecture_acceptance,AcceptanceError
    try:
        require_lecture_acceptance(root,phase='final')
        for candidate in sorted(Path(root).glob('s5/*/mooc-manim/mixed-course.json')):
            value=json.loads(candidate.read_text())
            if value.get('contentRevision')==narrative['revision'] and value.get('taskId')==task_id:
                actual_manifest={str(p['page']):p for p in value['pages']}
                actual_images=sorted((Path(root)/'portable'/candidate.parents[1].name/'pages').glob('slide_*.png'))
                break
    except AcceptanceError:pass
    if len(actual_images)!=len(joint['pages']):
        review=json.loads((Path(root)/'mooc-checks/acceptance.json').read_text())
        actual_images=sorted(Path(name) for name in review['checks']['Q07'].get('inspectedArtifacts',[])
            if Path(name).name.startswith('slide_') and Path(name).suffix=='.png' and Path(name).is_file())
    if len(actual_images)==len(joint['pages']):
        for page,image in zip(result['actualPages'],actual_images):page['actualPptImage']=str(image)
    if animations.is_file():
        manifest=json.loads(animations.read_text())
        for page in result['actualPages']:
            item=manifest.get(str(page['page_id']),{})
            observed_render=(actual_manifest or {}).get(str(page['page_id']),{}).get('render') or item.get('result',{})
            timing=Path(observed_render.get('renderedTiming',''))
            if timing.is_file():
                execution=json.loads(timing.read_text());observed=execution.get('finalObjects',{})
                page['actualAnimation']={'video':observed_render.get('video'),'executionRecord':str(timing),
                    'events':execution.get('events',[]),'finalObjects':observed,
                    'phase':'independently_reviewed_final_media' if actual_manifest else 'reviewed_content_render_final_speech_timing_pending'}
                for obj in page['visualObjects']:
                    if obj['id'] in observed:
                        obj['observedLayout']=observed[obj['id']]
                        obj['layoutObservationSource']=str(timing)
    return result


def predecessor_context(previous,completed,lesson,reference_ids=()):
    """Retrieve relevant full original sentences while retaining the full index."""
    from .mooc_sources import retrieve_units
    entries=[];lookup={};required=set(lesson['uses']);selected=set();claim_owners={};all_claims={};reference_ids=set(reference_ids)
    for parent in previous:
        lid=parent['lessonId'];record=completed[lid]
        for page in record.get('actualPages',[]):
            key=lid+':'+str(page['page_id']);lookup[key]=(parent,page)
            text='\n'.join([page['title'],page['script_text'],*[c['statement'] for c in page['claims']],
                *[json.dumps(o.get('semanticValues',{}),ensure_ascii=False) for o in page['visualObjects']]])
            entries.append({'id':key,'title':page['title'],'text':text})
            actual_ids={v['id'] for group in ('claims','visualObjects','sentences') for v in page[group]}
            if reference_ids&actual_ids:selected.add(key)
            for claim in page['claims']:all_claims[claim['id']]=claim;claim_owners[claim['id']]=key
        reference_pages={r['page'] for r in record.get('conceptReferences',[]) if r['concept'] in required}
        selected.update(lid+':'+str(pid) for pid in reference_pages if lid+':'+str(pid) in lookup)
    query='\n'.join([lesson['title'],lesson['objective'],lesson.get('requirements',''),*lesson['examples'],*lesson['uses']])
    selected.update(item['id'] for item in retrieve_units(entries,query,count=6))
    needed={c['id'] for key in selected for c in lookup[key][1]['claims']};pending=list(needed)
    while pending:
        identifier=pending.pop()
        for parent_id in all_claims[identifier].get('derivedFrom',[]):
            if parent_id not in all_claims:raise ValueError('实际前置论述引用的原文记录缺失：'+parent_id)
            if parent_id not in needed:needed.add(parent_id);pending.append(parent_id)
    source_ids=set()
    for parent in previous:
        lid=parent['lessonId'];record=completed[lid];pages=[];claims=[];objects=[]
        for key in sorted(selected):
            origin,page=lookup[key]
            if origin['lessonId']!=lid:continue
            pages.append({k:copy.deepcopy(page[k]) for k in ('page_id','unitId','title','concepts')})
            if page.get('actualPptImage'):pages[-1]['actualPptImage']=page['actualPptImage']
            pages[-1]['sentences']=[{k:copy.deepcopy(s[k]) for k in ('id','text','claimIds','objectIds')} for s in page['sentences']]
            pages[-1]['actions']=copy.deepcopy(page['actions'])
            if page.get('actualAnimation'):pages[-1]['actualAnimation']=copy.deepcopy(page['actualAnimation'])
            objects.extend({**copy.deepcopy(o),'page':page['page_id']} for o in page['visualObjects'])
        for identifier in sorted(needed):
            if claim_owners[identifier].split(':',1)[0]!=lid:continue
            claim=copy.deepcopy(all_claims[identifier])
            source_ids.update(r['sourceId'] for r in claim['sourceRefs'])
            claim['sourceRefs']=[{k:v for k,v in r.items() if k!='quote'} for r in claim['sourceRefs']]
            claim['page']=int(claim_owners[identifier].split(':',1)[1]);claims.append(claim)
        if record.get('actualIndexVersion'):
            parent.update(actualIndexVersion=1,sourceTaskId=record['sourceTaskId'],contentRevision=record['contentRevision'],
                actualContentPath=record['actualContentPath'],actualPages=pages,actualClaims=claims,actualObjects=objects)
    return previous,source_ids


def predecessor_indices(context):
    claims={};objects={};sentences={};origins={}
    for parent in context.get('previousLessons',[]):
        for claim in parent.get('actualClaims',[]):claims[claim['id']]=claim;origins[claim['id']]=parent
        for obj in parent.get('actualObjects',[]):objects[obj['id']]=obj;origins[obj['id']]=parent
        for page in parent.get('actualPages',[]):
            for sentence in page['sentences']:sentences[sentence['id']]={**sentence,'page':page['page_id']};origins[sentence['id']]=parent
    return claims,objects,sentences,origins
