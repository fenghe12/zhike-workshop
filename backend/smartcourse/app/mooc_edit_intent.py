"""Independently compare a requested edit with actual before/after teaching records."""
import copy
import json
import math
from pathlib import Path
from urllib.parse import urlparse

from .agent_request import checked_json
from .mooc_manim import write_json

CRITERIA=['requested_change_satisfied','unrelated_content_preserved','shared_meaning_preserved']


def numeric_value(page,object_id,path,number_index=None):
    objects={item['id']:item for item in page['visualObjects']}
    if object_id not in objects or not isinstance(path,list):raise ValueError('修改审阅需要定位实际教学对象和数值字段。')
    value=objects[object_id]['semanticValues']
    for key in path:
        if not isinstance(key,(str,int))or isinstance(key,bool):raise ValueError('教学数值字段路径无效。')
        try:value=value[key]
        except (KeyError,IndexError,TypeError)as error:raise ValueError('修改审阅引用了不存在的实际数值字段。')from error
    if isinstance(value,(int,float))and not isinstance(value,bool):result=float(value)
    elif isinstance(value,str):
        from .mooc_spoken import canonical_spoken
        numbers=canonical_spoken(value)['numbers']
        if number_index is None and len(numbers)!=1:raise ValueError('复合数值文字需要明确实际数字位置。')
        index=0 if number_index is None else number_index
        if isinstance(index,bool)or not isinstance(index,int)or not 0<=index<len(numbers):raise ValueError('实际数字位置无效。')
        result=float(numbers[index]['value'])
    else:raise ValueError('请求修改的实际字段不是可检查的数值。')
    if not math.isfinite(result):raise ValueError('请求修改的实际字段含无效数值。')
    return result


def validate_intent_review(value,before,after,request,kind):
    instruction=request.get('instruction')or json.dumps(request.get('pageContent',{}),ensure_ascii=False,sort_keys=True)
    if not isinstance(value,dict)or value.get('reviewedInstruction')!=instruction:
        raise ValueError('修改审阅须读取并原样记录实际修改要求。')
    rows=value.get('assessments')
    if not isinstance(rows,list)or len(rows)!=len(CRITERIA)or{row.get('criterion')for row in rows}!=set(CRITERIA):
        raise ValueError('修改审阅须检查请求是否满足、无关内容是否保留、共享含义是否一致。')
    issues=[]
    for row in rows:
        if row.get('status')not in {'passed','failed','uncertain'}or not row.get('observation')or not isinstance(row.get('defects'),list):
            raise ValueError('修改审阅每项需要明确结果、实际观察和具体问题。')
        if row['status']=='passed'and row['defects']:raise ValueError('存在修改问题时不能同时填写通过。')
        if row['status']!='passed'and not row['defects']:raise ValueError('修改未通过或不确定时需要明确问题。')
        for defect in row['defects']:
            if not all(defect.get(key)for key in ('location','message','correction')):raise ValueError('修改问题需要实际位置及修订要求。')
            issues.append({'criterion':row['criterion'],**copy.deepcopy(defect)})
    numbers=value.get('numericChecks')
    if not isinstance(numbers,list)or kind=='parameter'and not numbers:raise ValueError('参数修改须逐项检查请求的目标数值。')
    checked=[]
    for item in numbers:
        desired=item.get('requestedAfter')
        if not isinstance(desired,(int,float))or isinstance(desired,bool)or not math.isfinite(desired):
            raise ValueError('参数修改审阅需要从原始要求确定明确目标值。')
        old=numeric_value(before,item.get('objectId'),item.get('beforePath'),item.get('beforeNumberIndex'))
        new=numeric_value(after,item.get('objectId'),item.get('afterPath'),item.get('afterNumberIndex'))
        passed=math.isclose(new,float(desired),rel_tol=1e-12,abs_tol=0.0)
        record={**copy.deepcopy(item),'actualBefore':old,'actualAfter':new,'passed':passed,
            'method':'read_actual_object_fields_and_compare_with_requested_target'}
        checked.append(record)
        if not passed:issues.append({'criterion':'requested_change_satisfied','location':{'objectId':item['objectId'],'path':item['afterPath']},
            'message':f'实际数值为 {new:g}，原始修改要求的目标为 {desired:g}。',
            'correction':'将该实际参数修改为请求目标，并共同更新相关论述、讲稿、公式和动作。'})
    if kind=='parameter'and checked and not any(row['actualBefore']!=row['actualAfter']for row in checked):
        issues.append({'criterion':'requested_change_satisfied','location':'numericChecks',
            'message':'审阅没有检查真正改变的参数，只检查了未变化数值。','correction':'定位原始修改要求中的实际参数及目标值。'})
    for field,expected in (request.get('pageContent')or{}).items():
        if field not in {'script_text','purpose'}:continue
        if not isinstance(expected,str)or after.get(field)!=expected.strip():
            issues.append({'criterion':'requested_change_satisfied','location':field,
                'message':'实际内容与用户要求保留的原文不同：'+field,
                'correction':'保留用户提供的实际原文，更新与它关联的内容；无法同时满足时长或其他条件时保留未通过状态。'})
    return {**value,'numericComparisons':checked,'issues':issues,'passed':not issues,
        'scope':'independent_requested_edit_intent_and_actual_values','humanAcceptance':'not_performed'}


def review_requested_edit(before,after,request,gateway,directory,kind=None):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    instruction=request.get('instruction')or json.dumps(request.get('pageContent',{}),ensure_ascii=False,sort_keys=True)
    if not request.get('instruction')and not request.get('pageContent'):raise ValueError('缺少原始修改要求，不能验收实际修改。')
    kind=kind or request.get('changeKind')
    if kind is None:
        from .mooc_operation_checks import _numeric_values
        if _numeric_values([obj.get('semanticValues')for obj in before['visualObjects']])!=_numeric_values([obj.get('semanticValues')for obj in after['visualObjects']]):kind='parameter'
    identity={'protocolVersion':1,'kind':kind,'requestedChange':request,'actualBefore':before,'actualAfter':after}
    input_file=directory/'actual-input.json';review_file=directory/'review.json'
    if input_file.is_file()and review_file.is_file()and json.loads(input_file.read_text())==identity:
        saved=json.loads(review_file.read_text())
        if saved.get('passed')and not saved.get('issues'):return saved
    options={}
    if urlparse(getattr(gateway.settings,'gateway_url','')).hostname in {'localhost','127.0.0.1','::1'}:
        path_schema={'type':'array','items':{'anyOf':[{'type':'string'},{'type':'integer','minimum':0}]}}
        defect_schema={'type':'object','required':['location','message','correction'],
            'properties':{name:{'type':'string'}for name in ('location','message','correction')}}
        assessment_schema={'type':'object','required':['criterion','status','observation','defects'],
            'properties':{'criterion':{'enum':CRITERIA},'status':{'enum':['passed','failed','uncertain']},
                'observation':{'type':'string'},'defects':{'type':'array','items':defect_schema}}}
        number_schema={'type':'object','required':['objectId','beforePath','afterPath','requestedAfter'],
            'properties':{'objectId':{'type':'string'},'beforePath':path_schema,'afterPath':path_schema,
                'beforeNumberIndex':{'type':'integer','minimum':0},'afterNumberIndex':{'type':'integer','minimum':0},
                'requestedAfter':{'type':'number'}}}
        options['response_schema']={'type':'object','required':['reviewedInstruction','assessments','numericChecks'],
            'properties':{'reviewedInstruction':{'const':instruction},
                'assessments':{'type':'array','minItems':3,'maxItems':3,'items':assessment_schema},
                'numericChecks':{'type':'array','minItems':1 if kind=='parameter'else 0,'items':number_schema}}}
    review=checked_json(gateway,
        'Independently review whether this ACTUAL revised teaching unit satisfies the ORIGINAL owner edit. '
        'Return JSON {"reviewedInstruction":"copy actual instruction","assessments":[{"criterion":"exact required criterion",'
        '"status":"passed|failed|uncertain","observation":"specific actual comparison","defects":['
        '{"location":"actual object/sentence/field","message":"actual mismatch","correction":"localized correction"}]}],'
        '"numericChecks":[{"objectId":"actual ID","beforePath":["weights",0],"afterPath":["weights",0],"requestedAfter":1}]}. '
        'Check ALL three supplied criteria. Read the requested change, actual old content and actual revised content. '
        'A different number is not sufficient: it must equal the requested target. Infer that target from the ORIGINAL '
        'instruction, never from whatever value the revision produced. For every requested parameter change select '
        'its actual stable object ID and paths inside semanticValues; the program reads and compares the real values. '
        'For formatted numerical text specify beforeNumberIndex/afterNumberIndex when needed. Never invent a field or '
        'check an unrelated unchanged number. Check requested script explanations and layout changes, preservation of '
        'unrelated parameters, labels, actions and teaching scope, and consistency of affected claims and narration. '
        'Preserve exact manual script when supplied. The generator self-score is irrelevant; uncertainties remain defects. '
        'This checks teaching records; final audio, animation geometry and media reuse are checked separately.\n'
        +json.dumps({'requiredCriteria':CRITERIA,'actualInstructionToRead':instruction,**identity},ensure_ascii=False),
        lambda value:validate_intent_review(value,before,after,request,kind),directory/'model-requests',
        local_repair=True,max_output_tokens=3200,**options)
    write_json(input_file,identity);write_json(review_file,review);return review
