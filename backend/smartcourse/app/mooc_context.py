"""Select complete relevant records while keeping the full course index available."""
import copy


def page_context(joint_plan, page_id,allow_unresolved=False):
    page=next((p for p in joint_plan['pages'] if p['page_id']==page_id),None)
    if page is None:raise ValueError('请求的实际教学单元不存在。')
    all_claims={c['id']:c for p in joint_plan['pages'] for c in p.get('claims',[])}
    for prior in joint_plan.get('previousContent',[]):
        all_claims.update({c['id']:c for c in prior.get('actualClaims',[])})
    needed={c['id'] for c in page.get('claims',[])}
    pending=list(needed);unresolved=[]
    while pending:
        identifier=pending.pop()
        claim=all_claims.get(identifier)
        if claim is None:
            if not allow_unresolved:raise ValueError('推导引用了不存在的教学论述。')
            unresolved.append(identifier);continue
        for parent in claim.get('derivedFrom',[]):
            if parent not in needed:needed.add(parent);pending.append(parent)
    source_ids={r['sourceId'] for identifier in needed if identifier in all_claims for r in all_claims[identifier].get('sourceRefs',[])}
    source_ids.update(page.get('sourceIds',[]))
    from .mooc_material_locations import source_unit_reference
    material=[source_unit_reference(u) for u in joint_plan.get('sourceMaterials',[]) if u['id'] in source_ids]
    missing=source_ids-{u['id'] for u in material}
    if missing and not allow_unresolved:raise ValueError('实际材料索引缺少被引用的原文单元。')
    concepts=set(page.get('concepts',[]))
    explicit_references=set(needed)
    explicit_lessons=set()
    for sentence in page.get('sentences',[]):
        for reference in sentence.get('previousReferences',[]):
            explicit_lessons.add(reference['lessonId'])
            for kind in ('claimIds','objectIds','sentenceIds'):explicit_references.update(reference.get(kind,[]))
    previous=[]
    for lecture in joint_plan.get('previousContent',[]):
        references=[r for r in lecture.get('conceptReferences',[]) if r.get('concept') in concepts]
        actual_ids={v['id'] for key in ('actualClaims','actualObjects') for v in lecture.get(key,[])}
        actual_ids.update(s['id'] for p in lecture.get('actualPages',[]) for s in p['sentences'])
        if references or lecture['lessonId'] in explicit_lessons or explicit_references&actual_ids:
            previous.append({**copy.deepcopy(lecture),'conceptReferences':references})
    return {'teachingRequirements':copy.deepcopy(joint_plan['teachingRequirements']),
        'courseAgreements':copy.deepcopy(joint_plan['courseAgreements']),
        'currentTeachingUnit':copy.deepcopy(page),
        'relevantPriorClaims':[copy.deepcopy(all_claims[i]) for i in sorted(needed) if i in all_claims and i not in {c['id'] for c in page.get('claims',[])}],
        'unresolvedClaimIds':unresolved,'missingSourceIds':sorted(missing),
        'actualPreviousContent':previous,'actualSourceUnits':material,
        'fullCoursePlanRevision':joint_plan['planRevision'],
        'reservedFutureConcepts':joint_plan.get('courseContext',{}).get('reservedFutureConcepts',[]),
        'contextStatus':'actual_complete_relevant_records_not_quality_approval'}
