"""Repair specific planning defects without regenerating or reducing the course."""

from .authoring_gateway import authoring_gateway
import copy
import json
import collections
import uuid
from pathlib import Path

from .agent_request import checked_json
from .mooc_manim import write_json
from .mooc_plan import validate_plan,concept_name


def apply_plan_edits(plan, edits):
    if not isinstance(edits,list) or not edits:raise ValueError('规划修订必须给出具体字段修改。')
    result=copy.deepcopy(plan)
    repetitions=collections.Counter(concept_name(x) for row in plan['lessons'] for x in row.get('introduces',[]))
    repetitions.update(concept_name(x) for x in plan.get('prerequisites',[]))
    for edit in edits:
        field=edit.get('field')
        if edit.get('scope')=='course' and field=='prerequisites':
            result['prerequisites']=edit['value'];continue
        if edit.get('scope')=='glossary' and field in {'term','definition','symbol','aliases'}:
            matches=[t for t in result['glossary'] if concept_name(t['term'])==concept_name(edit.get('term'))]
            if len(matches)!=1:raise ValueError('术语修订必须唯一定位到实际名称。')
            matches[0][field]=copy.deepcopy(edit['value']);continue
        if field not in {'introduces','uses','dependsOn','sourceIds'}:
            raise ValueError('规划修订不能改变课程主题、讲数、目标时长、学习目标或用户要求。')
        matches=[l for l in result['lessons'] if l['id']==edit.get('lessonId')]
        if len(matches)!=1:raise ValueError('规划修订必须使用真实讲次编号，不能使用数组位置。')
        matches[0][field]=copy.deepcopy(edit['value'])
    for original,changed in zip(plan['lessons'],result['lessons']):
        old={concept_name(x) for x in original.get('introduces',[])}
        new={concept_name(x) for x in changed.get('introduces',[])}
        removed={name for name in old-new if repetitions[name]<=1}
        if removed:raise ValueError(original['id']+' 修订不能删除该讲原有教学概念：'+'、'.join(sorted(removed)))
        uses={concept_name(x) for x in original.get('uses',[])}
        retained={concept_name(x) for x in changed.get('uses',[])}|new
        if uses-retained:raise ValueError(original['id']+' 修订不能删除原有沿用概念以逃避前置检查。')
    return result


def repair_recorded_plan(value, gateway, directory, *, count, minutes, source_ids=()):
    parent=Path(directory);parent.mkdir(parents=True,exist_ok=True)
    directory=parent/'runs'/uuid.uuid4().hex[:12];directory.mkdir(parents=True,exist_ok=True)
    candidate=copy.deepcopy(value)
    for attempt in range(5):
        try:
            result=validate_plan(candidate,count,source_ids,minutes)
            write_json(directory/'validated-plan.json',result)
            write_json(directory/'validation.json',{'passed':True,'repairRounds':attempt,
                'scope':'plan_structure_only','courseAcceptance':'not_passed'})
            write_json(parent/'validation.json',{'passed':True,'repairRounds':attempt,
                'runDirectory':str(directory),'scope':'plan_structure_only','courseAcceptance':'not_passed'})
            write_json(parent/'validated-plan.json',result)
            return result
        except ValueError as error:
            write_json(directory/f'before-{attempt}.json',candidate)
            write_json(directory/'validation.json',{'passed':False,'repairRounds':attempt,'message':str(error)})
            write_json(parent/'validation.json',{'passed':False,'repairRounds':attempt,'message':str(error),'runDirectory':str(directory)})
            if attempt==4:raise
            def validate_patch(reply):
                edits=reply.get('edits') if isinstance(reply,dict) else None
                proposed=apply_plan_edits(candidate,edits)
                if proposed==candidate:raise ValueError('修订建议没有改变任何字段，也没有消除实际问题。')
                try:validate_plan(proposed,count,source_ids,minutes)
                except ValueError as remaining:
                    raise ValueError('这组修订仍未解决完整结构检查：'+str(remaining)+
                        '。被拒绝的建议为 '+json.dumps(edits,ensure_ascii=False)+'。请同时修正，不能重复无效修改。') from remaining
                return edits
            edits=checked_json(authoring_gateway(gateway),
                'Repair only the specific structural/terminology defect in this actual course plan. '
                'Return JSON {"edits":[{"lessonId":"actual Lxx ID","field":"introduces","value":["ALL retained concepts plus needed correction"]}]}. '
                'Address lectures ONLY by their explicit Lxx ID, never by numeric array indices. '
                'Allowed lecture fields: introduces/uses/dependsOn/sourceIds. '
                'A glossary edit uses {"scope":"glossary","term":"actual unique term","field":"symbol","value":"notation"}. '
                'Course prerequisites use {"scope":"course","field":"prerequisites","value":[]}. '
                'Keep ALL lecture IDs, titles, learning objectives, requirements, examples, duration and lecture count unchanged. '
                'Retain every existing non-duplicated concept in its original lecture. Do not replace a lecture concepts with another lecture concepts. '
                'Never remove required teaching goals or reused concepts to evade validation. Add a missing introducing declaration '
                'to the lecture whose real objective already teaches it, then revalidate dependencies. '
                'A concept cannot be both introduced and reused as previous knowledge within the SAME lecture. '
                'Every proposed edit set is applied atomically and must pass all structural checks before being accepted. '
                'Consistently assign a concept to its real introducing lecture '
                'and ensure actual dependency chains; use one canonical name and separate notation/translation. '
                'The full resulting plan will be revalidated and receive independent semantic/content review later.\n'
                +json.dumps({'validationFailure':str(error),'actualPlan':candidate,
                    'lectureOrder':[{'id':l['id'],'title':l['title']} for l in candidate['lessons']],
                    'requestedCount':count,'requestedMinutes':minutes,'availableSourceIds':list(source_ids)},ensure_ascii=False),
                validate_patch,directory/f'repair-{attempt+1}',max_output_tokens=3000)
            write_json(directory/f'edits-{attempt+1}.json',edits)
            candidate=apply_plan_edits(candidate,edits)
