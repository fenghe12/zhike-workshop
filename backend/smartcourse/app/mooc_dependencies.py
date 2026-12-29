"""Compare actual referenced predecessor attributes rather than whole lectures."""
import json
from pathlib import Path

from .mooc_history import predecessor_indices


def reference_ids(root):
    path=Path(root)/'s1/mooc/joint-plan.json'
    if not path.is_file():return []
    joint=json.loads(path.read_text());own={c['id'] for p in joint['pages'] for c in p['claims']};result=set()
    for page in joint['pages']:
        for claim in page['claims']:result.update(set(claim['derivedFrom'])-own)
        for sentence in page['sentences']:
            for ref in sentence.get('previousReferences',[]):
                for key in ('claimIds','objectIds','sentenceIds'):result.update(ref.get(key,[]))
    return sorted(result)


def compare_references(root,new_context):
    path=Path(root)/'s1/mooc/joint-plan.json'
    if not path.is_file():return {'unchanged':False,'reason':'actual_joint_plan_missing','comparisons':[]}
    joint=json.loads(path.read_text());old_context=joint['courseContext']
    from .mooc_execution_scope import project_recorded_context_to_current_scope
    old_context,scope_view=project_recorded_context_to_current_scope(old_context,new_context)
    own_keys=('courseTitle','audience','language','courseRequirements','visualTheme','lesson','reservedFutureConcepts')
    if any(old_context.get(key)!=new_context.get(key) for key in own_keys):
        return {'unchanged':False,'reason':'current_lecture_requirements_changed','comparisons':[]}
    if old_context.get('glossary')!=new_context.get('glossary'):
        return {'unchanged':False,'reason':'shared_definitions_need_actual_semantic_review','comparisons':[],
            'affectedPages':[p['page_id'] for p in joint['pages']]}
    before=predecessor_indices(old_context);after=predecessor_indices(new_context);comparisons=[]
    own_ids={c['id'] for p in joint['pages'] for c in p['claims']}
    def inspect(identifier,kind,aspects,page):
        index={'claimIds':0,'objectIds':1,'sentenceIds':2}[kind]
        a,b=before[index].get(identifier),after[index].get(identifier)
        if kind=='claimIds':keys=('statement','conditions','derivedFrom','sourceRefs','mathStatements')
        elif kind=='sentenceIds':keys=('text',)
        else:
            keys=[]
            if 'meaning' in aspects:keys.extend(['description','expectedLabels','semanticValues'])
            if 'values' in aspects:keys.append('semanticValues')
            if 'labels' in aspects:keys.append('expectedLabels')
            if 'color' in aspects:keys.append('colorMeaning')
            if 'layout' in aspects:keys.extend(['description','observedLayout'])
        same=a is not None and b is not None and all(a.get(key)==b.get(key) for key in keys)
        comparisons.append({'referenceId':identifier,'kind':kind,'usedAspects':list(aspects),'consumerPage':page,
            'unchanged':same,'beforeOrigin':before[3].get(identifier),'currentOrigin':after[3].get(identifier)})
    for page in joint['pages']:
        for claim in page['claims']:
            for identifier in set(claim['derivedFrom'])-own_ids:inspect(identifier,'claimIds',['meaning','values'],page['page_id'])
        for sentence in page['sentences']:
            for ref in sentence.get('previousReferences',[]):
                for kind in ('claimIds','objectIds','sentenceIds'):
                    for identifier in ref.get(kind,[]):inspect(identifier,kind,ref['aspects'],page['page_id'])
    if not comparisons and new_context['previousLessons']:
        return {'unchanged':False,'reason':'actual_predecessor_reference_index_missing','comparisons':[]}
    return {'unchanged':all(row['unchanged'] for row in comparisons),'reason':'actual_referenced_attributes_compared',
        'actualCurrentUserScopeRequirementView':scope_view,
        'comparisons':comparisons,'affectedPages':sorted({row['consumerPage'] for row in comparisons if not row['unchanged']})}
