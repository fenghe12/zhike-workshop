"""Expose the complete teaching records without repeating identical annotations."""
from __future__ import annotations

import json
from typing import Any


def build_complete_teaching_reader(request: dict[str, Any], contexts: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    references: dict[str, tuple[str, dict[str, Any]]] = {}
    states: dict[str, str] = {}
    source_units: dict[str, dict[str, Any]] = {}
    previous: dict[str, dict[str, Any]] = {}

    def encoded(value: Any) -> str:
        return json.dumps(value,ensure_ascii=False,separators=(',',':'))

    def reference_ids(values: list[dict[str, Any]]) -> list[str]:
        result=[]
        for value in values:
            key=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
            if key not in references:references[key]=(f'R{len(references)+1:03d}',value)
            result.append(references[key][0])
        return result

    def state_id(value: str) -> str:
        if value not in states:states[value]=f'V{len(states)+1:03d}'
        return states[value]

    lines=['# '+request['topic']+'：完整教学阅读稿','',
        '当前阶段：仅生成正式PPT。Manim视频稍后单独制作；当前动态页绘制实际静态教学图并保留对应视口。',
        '本稿从已保存的真实教学记录逐项写出。全部逐句讲稿、论述、对象、数学条件、动作与引用保留。',
        '相同画面状态使用V编号、相同来源记录使用R编号，完整原文在文末对应表中各保存一次。',
        'course-input.json及teaching-units/*.json保留全部机器标注，attachments保留实际来源及图表索引，可按编号核对。',
        '请完整读取本稿，核对教学与来源后交给官方Design流程。无需重新撰写讲稿或查找尚未生成的动画Python文件。','',
        '## 教学要求','',json.dumps({k:request[k]for k in ('topic','pages','audience','minutes','language','requirements')},ensure_ascii=False,indent=2),'']
    if contexts:
        lines.extend(['## 整课约定与知识范围','',
            json.dumps({'teachingRequirements':contexts[0]['teachingRequirements'],
                'courseAgreements':contexts[0]['courseAgreements'],
                'reservedFutureConcepts':contexts[0].get('reservedFutureConcepts',[])},ensure_ascii=False,indent=2),''])
    for context in contexts:
        for unit in context['actualSourceUnits']:source_units[unit['id']]=unit
        for lecture in context.get('actualPreviousContent',[]):
            previous[encoded(lecture)]=lecture
        page=context['currentTeachingUnit']
        lines.extend([f'## 第{page["page_id"]}页：{page["title"]}',
            f'单元：{page["unitId"]}；展示：{page["visualKind"]}；讲解预算：{page["targetSeconds"]}秒。',
            '教学目的：'+page['purpose'],'画面规划：'+page['visualDescription'],
            '概念：'+encoded(page.get('concepts',[])+page.get('supportingConcepts',[])),
            '完整机器标注：teaching-units/page-'+str(page['page_id']).zfill(3)+'.json','',
            '### 论述、条件与计算'])
        for claim in [*context.get('relevantPriorClaims',[]),*page['claims']]:
            lines.extend([claim['id']+'：'+claim['statement'],
                '来源='+encoded(reference_ids(claim.get('sourceRefs',[])))+'；前序论述='+encoded(claim.get('derivedFrom',[])),
                '条件='+encoded(claim.get('conditions',[]))+'；数学关系='+encoded(claim.get('mathStatements',[]))])
        lines.extend(['','### 实际视觉对象'])
        for obj in page['visualObjects']:
            lines.extend([obj['id']+'：'+obj['description'],
                '标签='+encoded(obj.get('expectedLabels',[])),
                '数值与单位='+encoded(obj.get('semanticValues',{}))+'；颜色含义='+encoded(obj.get('colorMeaning',{})),
                '来源='+encoded(reference_ids(obj.get('sourceRefs',[])))])
        lines.extend(['','### 完整逐句讲稿与对应关系',
            'C表示论述编号，O表示对象编号，A表示动作编号，V表示完整画面状态，R表示完整来源记录。'])
        for sentence in page['sentences']:
            lines.extend([sentence['id']+'：'+sentence['text'],
                'C='+encoded(sentence.get('claimIds',[]))+'；O='+encoded(sentence.get('objectIds',[]))+'；A='+encoded(sentence.get('actionIds',[]))+
                '；V='+state_id(sentence.get('expectedVisualState',''))+'；用途='+sentence.get('role',''),
                'R='+encoded(reference_ids(sentence.get('sourceRefs',[])))+'；颜色指代='+encoded(sentence.get('colorReferences',[]))+
                '；前置引用='+encoded(sentence.get('previousReferences',[]))])
        lines.extend(['','### 数学动作计划'])
        if not page['actions']:lines.append('静态页：所有对象在本页可见，没有运行时动画动作。')
        for action in page['actions']:
            lines.extend([action['id']+'；对应句子='+action['sentenceId']+'；对象='+encoded(action['objectIds']),
                '准确语音定位词句：'+action['triggerText'],
                '动作：'+action['operation'],'之前：'+action['before'],'之后：'+action['after'],
                '教学作用：'+action['teachingPurpose']])
        lines.append('')
    lines.extend(['## 完整画面状态表',''])
    for value,identifier in states.items():lines.extend([identifier+'：'+value,''])
    lines.extend(['## 完整引用原文与位置',''])
    for identifier,value in references.values():
        lines.extend([identifier+'：'+encoded({k:v for k,v in value.items()if k!='quote'}),value.get('quote',''),''])
    lines.extend(['## 实际材料目录',''])
    for unit in source_units.values():
        lines.extend([encoded({k:unit[k]for k in ('id','title','page','path','url','locationCatalog')if k in unit})])
    lines.extend(['','## 实际前置内容','',json.dumps(list(previous.values()),ensure_ascii=False,indent=2),''])
    text='\n'.join(lines)
    mandatory=[]
    for context in contexts:
        page=context['currentTeachingUnit']
        mandatory.extend(sentence['text']for sentence in page['sentences'])
        mandatory.extend(claim['statement']for claim in [*context.get('relevantPriorClaims',[]),*page['claims']])
        mandatory.extend(obj['description']for obj in page['visualObjects'])
        mandatory.extend(sentence.get('expectedVisualState','')for sentence in page['sentences'])
        mandatory.extend(action[key]for action in page['actions']for key in ('triggerText','operation','before','after','teachingPurpose'))
    mandatory.extend(value.get('quote','')for _,value in references.values())
    if any(value not in text for value in mandatory):raise ValueError('完整教学阅读稿遗漏了实际教学原文。')
    audit={'pages':len(contexts),'sentences':sum(len(c['currentTeachingUnit']['sentences'])for c in contexts),
        'claims':sum(len(c['currentTeachingUnit']['claims'])for c in contexts),
        'visualObjects':sum(len(c['currentTeachingUnit']['visualObjects'])for c in contexts),
        'mathematicalActions':sum(len(c['currentTeachingUnit']['actions'])for c in contexts),
        'uniqueReferencedSourceRecords':len(references),'uniqueVisualStates':len(states),
        'allActualTeachingTextRetained':True,'completeCanonicalInputsRetained':True,
        'readerCharacters':len(text),'maximumLineCharacters':max(map(len,text.splitlines()),default=0),
        'courseAcceptance':'not_passed'}
    return text,audit


def build_complete_knowledge_reader(request: dict[str, Any], contexts: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    full,audit=build_complete_teaching_reader(request,contexts)
    lines=['# '+request['topic']+'：完整讲稿与教学来源','',
        '当前只制作正式PPT，数学动画在课件完成后单独生成。没有需要读取的动画Python脚本。',
        '所有讲稿和论述已经保存，请完整保留，不重新编写或缩短正文。',
        'Research阶段核对本稿与真实来源，可以直接沿用本稿作为研究产物。',
        'Design阶段逐页读取course-outline.json中的完整单元阅读文件，核对全部对象、颜色、数值、画面状态与视口。',
        '完整机器标注仍在course-input.json及teaching-units/*.json，可随时逐项核对。','',
        '## 教学要求','',json.dumps({k:request[k]for k in ('topic','pages','audience','minutes','language','requirements')},ensure_ascii=False,indent=2),'']
    if contexts:
        lines.extend(['## 整课约定与知识范围','',json.dumps({
            'teachingRequirements':contexts[0]['teachingRequirements'],
            'courseAgreements':contexts[0]['courseAgreements'],
            'reservedFutureConcepts':contexts[0].get('reservedFutureConcepts',[])},ensure_ascii=False,indent=2),''])
    for context in contexts:
        page=context['currentTeachingUnit']
        lines.extend([f'## 第{page["page_id"]}页：{page["title"]}',
            f'单元：{page["unitId"]}；展示：{page["visualKind"]}；讲解预算：{page["targetSeconds"]}秒。',
            '教学目的：'+page['purpose'],'画面安排：'+page['visualDescription'],'',
            '### 全部论述与数学条件'])
        for claim in [*context.get('relevantPriorClaims',[]),*page['claims']]:
            locations=[{k:ref[k]for k in ('sourceId','spanId')if k in ref}for ref in claim.get('sourceRefs',[])]
            lines.extend([claim['id']+'：'+claim['statement'],
                '条件='+json.dumps(claim.get('conditions',[]),ensure_ascii=False)+'；数学关系='+json.dumps(claim.get('mathStatements',[]),ensure_ascii=False),
                '来源='+json.dumps(locations,ensure_ascii=False)+'；前序论述='+json.dumps(claim.get('derivedFrom',[]),ensure_ascii=False)])
        lines.extend(['','### 完整逐句讲稿'])
        for sentence in page['sentences']:lines.append(sentence['id']+'：'+sentence['text'])
        values={obj['id']:obj.get('semanticValues',{})for obj in page['visualObjects']if obj.get('semanticValues')}
        if values:lines.extend(['','### 对象中的全部数值、单位与假设',json.dumps(values,ensure_ascii=False,indent=2)])
        lines.append('')
    lines.extend(['## 完整引用原文与位置'+full.split('## 完整引用原文与位置',1)[1]])
    text='\n'.join(lines)
    required=[sentence['text']for context in contexts for sentence in context['currentTeachingUnit']['sentences']]
    required.extend(claim['statement']for context in contexts for claim in context['currentTeachingUnit']['claims'])
    if any(value not in text for value in required):raise ValueError('完整知识阅读稿遗漏了实际讲稿或论述。')
    return text,{**audit,'readerRole':'complete_knowledge_and_sources','readerCharacters':len(text)}
