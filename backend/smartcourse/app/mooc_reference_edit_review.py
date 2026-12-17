"""Review actual changed predecessor use before rewriting a dependent page."""
from pathlib import Path
import copy,json
from .mooc_manim import write_json
from .mooc_edit_intent import review_requested_edit
from .authoring_gateway import independent_response_identity

def actual_changed_records(before,after):
    old={p['page_id']:p for p in before['pages']};changes=[];identifiers=set()
    for page in after['pages']:
        prior=old[page['page_id']];fields=[]
        for key in ('claims','visualObjects','sentences','actions'):
            a={r['id']:r for r in prior[key]};b={r['id']:r for r in page[key]}
            for identifier in a.keys()|b.keys():
                if a.get(identifier)!=b.get(identifier):
                    identifiers.add(identifier);fields.append({'id':identifier,'recordType':key,'before':a.get(identifier),'after':b.get(identifier)})
        if fields:changes.append({'page':page['page_id'],'unitId':page['unitId'],'actualChangedRecords':fields})
    return identifiers,changes

def review_and_update_referenced_pages(before,after,affected,gateway,directory,requested_change):
    from .mooc_revision import page_reference_graph
    from .mooc_joint_plan import repair_joint_plan
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    graph=page_reference_graph(before);old={p['page_id']:p for p in before['pages']};revised=copy.deepcopy(after);history=[]
    originally_changed={p['page']for p in actual_changed_records(before,after)[1]}
    for page_id in sorted(set(affected)-originally_changed):
        identifiers,changes=actual_changed_records(before,revised)
        used=sorted(graph['pageReferences'][page_id]&identifiers)
        if not used:
            history.append({'page':page_id,'action':'preserved_no_actual_changed_reference','actualChangedReferenceIds':[]})
            continue
        attempt=1
        while True:
            page=next(p for p in revised['pages']if p['page_id']==page_id)
            instruction=('核对下列真实前序变更对本页的实际影响。只有原有引用因该变更导致本页论述、数值、条件或语义错误时才指出具体问题；'
                         '仍正确的独立例子、题目、金额及原文保持。不要为了产生非空修改而改写有效内容。'
                         '本次只评估引用一致性，媒体和发布验收另行处理。')
            request={'instruction':instruction,'changeKind':'reference_consistency','actualOwnerEdit':copy.deepcopy(requested_change),
                     'actualChangedPredecessorRecords':changes,'actualReferencedChangedIds':used,
                     'actualConsumerPageId':page_id,'actualConsumerRecordUnchangedUnlessDefect':True}
            folder=directory/f'page-{page_id:03d}'/f'review-{attempt:03d}'
            review=review_requested_edit(old[page_id],page,request,gateway,folder,kind='reference_consistency')
            identity=independent_response_identity(gateway,folder/'model-requests')
            write_json(folder/'actual-independent-identity.json',identity)
            history.append({'page':page_id,'attempt':attempt,'actualChangedReferenceIds':used,'actualReview':str(folder/'review.json'),
                            'actualIndependentIdentity':identity,'actualIssues':review['issues']})
            if not review['issues']:
                break
            issues=[{'page':page_id,'checkId':'Q19','location':d['location'],'message':d['message'],'correction':d['correction']}for d in review['issues']]
            revised=repair_joint_plan(revised,issues,gateway,folder/'actual-required-repair')
            attempt+=1
        current=next(p for p in revised['pages']if p['page_id']==page_id)
        history[-1]['actualConsumerContentChanged']=current!=old[page_id]
        write_json(directory/'actual-reference-impact-history.json',{'actualPageReviews':history,'humanAcceptance':'not_performed','mediaAcceptance':'pending'})
    write_json(directory/'actual-reference-impact-history.json',{'actualPageReviews':history,'humanAcceptance':'not_performed','mediaAcceptance':'pending'})
    return revised
