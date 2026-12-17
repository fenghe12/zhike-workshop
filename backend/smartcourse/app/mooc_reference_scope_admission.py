"""Read explicit main-session consumption review; retain literal reference differences."""
from pathlib import Path
import json
from .mooc_history import predecessor_indices


def scope_target(root, context, comparison):
    root=Path(root).resolve()
    joint=json.loads((root/'s1/mooc/joint-plan.json').read_text())
    before=predecessor_indices(joint['courseContext']);after=predecessor_indices(context)
    rows=[]
    for row in comparison['comparisons']:
        if row['unchanged']:continue
        index={'claimIds':0,'objectIds':1,'sentenceIds':2}[row['kind']]
        identifier=row['referenceId'];consumers=[]
        for page in joint['pages']:
            if page['page_id']!=row['consumerPage']:continue
            for claim in page['claims']:
                if identifier in claim.get('derivedFrom',[]):consumers.append({'consumerKind':'claim','actualRecord':claim})
            for sentence in page['sentences']:
                refs=[ref for ref in sentence.get('previousReferences',[])if identifier in ref.get(row['kind'],[])]
                if refs:consumers.append({'consumerKind':'sentence','actualRecord':sentence})
        rows.append({'referenceId':identifier,'kind':row['kind'],'usedAspects':row['usedAspects'],
            'consumerPage':row['consumerPage'],'actualBeforeReferencedRecord':before[index].get(identifier),
            'actualCurrentReferencedRecord':after[index].get(identifier),'actualConsumerRecords':consumers})
    rows.sort(key=lambda r:(r['referenceId'],r['kind'],r['consumerPage'],tuple(r['usedAspects'])))
    return {'actualConsumerTaskId':root.name,'actualComparisonReason':comparison['reason'],'actualChangedReferences':rows}


def read_consumption_admission(course,task,root,context,comparison):
    entries=course.get('options',{}).get('actualReadOnlyReferenceScopeAdmissions',{})
    file=entries.get(task['id'])
    if file is None:return None
    if comparison.get('reason')!='actual_referenced_attributes_compared':
        raise ValueError('The declared current reference admission does not cover changed lecture requirements or glossary.')
    path=Path(file).resolve()
    course_root=Path(root).resolve().parents[1]/'mooc'/course['id']
    if not path.is_relative_to(course_root):raise ValueError('The consumed-reference review is outside its owning course.')
    value=json.loads(path.read_text())
    if(value['actualReviewer']!='/root' or value['actualCourseId']!=course['id'] or
       value['actualOperationId']!=course.get('actualScheduledOperationId') or
       value['actualTarget']!=scope_target(root,context,comparison) or
       value['actualAnyContentOrMediaOrQaClaimedPassed']is not False or value['actualQ21Signed']is not False):
        raise ValueError('The explicit actual consumed-reference review has a different current target.')
    for name,version in value['actualSourceFileVersions'].items():
        p=Path(name).resolve();st=p.stat()
        if {'path':str(p),'bytes':st.st_size,'modifiedNs':st.st_mtime_ns}!=version:
            raise ValueError('An actually reviewed consumed-reference source changed: '+name)
    identifiers={r['referenceId']for r in value['actualTarget']['actualChangedReferences']}
    if {r['referenceId']for r in value['actualConsumedScopeObservations']}!=identifiers:
        raise ValueError('The consumed-reference review omits an actual changed source.')
    if value['issues']or value['uncertainties']:
        raise ValueError('The actual consumed-reference review has unresolved findings.')
    return {'actualRecord':str(path),'actualMainReviewer':'/root',
        'actualLiteralReferenceComparisonUnchanged':False,
        'actualConsumedMeaningAndValuesUnchanged':value['actualConsumedMeaningAndValuesUnchanged'],
        'actualObservations':value['actualConsumedScopeObservations'],
        'actualNoContentOrMediaQaTransferred':True}
