"""Joint teaching units, narration, visual objects and actions before PPT generation."""
from __future__ import annotations

from .authoring_gateway import authoring_gateway

import copy
import json
import math
import re
from pathlib import Path
from urllib.parse import urlparse

from .agent_request import checked_json
from .mooc_manim import write_json
from .mooc_plan import _text, canonical_concept, concept_name, finite_number
from .mooc_sources import retrieve_units,locate_source_quote
from .narration import validate_spoken_text,normalize_generated_spoken_aliases


MATHEMATICAL_VISUAL_POLICY={
    'revision':'20261128-mathematical-visualization',
    'pptPriority':'Generate and inspect the complete DeepPresenter-native deck before producing animations.',
    'manimUse':'Use new mathematical programs only when dynamic functions, formulas, parameters, vectors, matrices, geometry or numerical changes help explain the current teaching.',
    'staticUse':'Use static slides for conceptual diagrams, definitions, category comparisons and task illustrations.',
    'excludedAnimationUse':'Do not simulate robots walking, human motion, characters or complex real-world scenes with Manim.',
    'programFreedom':'Generate the mathematical program for the actual storyboard; do not select from four fixed scene templates.'}


def validate_outline(value, context, requested_pages=None):
    rows=value.get('pages') if isinstance(value,dict) else None
    if not isinstance(rows,list) or not rows or requested_pages is not None and len(rows)!=requested_pages:
        raise ValueError('联合教学计划必须覆盖本讲全部实际页面及指定页数。')
    concepts=set(context['lesson']['introduces']+context['lesson']['uses'])
    covered=set();pages=[];future_issues=[]
    for number,row in enumerate(rows,1):
        if not isinstance(row,dict) or row.get('page_id')!=number:
            raise ValueError('联合计划页码必须连续且保持教学顺序。')
        names=[];supporting=[]
        for name in list(dict.fromkeys(row.get('concepts',[])+row.get('supportingConcepts',[]))):
            try:names.append(canonical_concept(name,concepts))
            except ValueError:
                extra=concept_name(_text(name,160,'本讲补充解释概念'))
                if extra in context.get('reservedFutureConcepts',[]):
                    future_issues.append(f'第 {number} 页：{extra}')
                supporting.append(extra)
        covered.update(names)
        kind=row.get('visualKind')
        if kind not in {'static','manim'}:raise ValueError('页面必须明确静态或动态教学安排。')
        seconds=finite_number(row.get('targetSeconds'),'教学单元时间预算')
        if seconds<=0:raise ValueError('教学单元时间预算必须大于零。')
        pages.append({'page_id':number,'unitId':f"{context['lesson']['id']}-U{number:02d}",
            'title':_text(row.get('title'),200,'页面标题'),
            'purpose':_text(row.get('purpose'),2000,'教学目的'),'concepts':list(dict.fromkeys(names)),'supportingConcepts':list(dict.fromkeys(supporting)),
            'visualKind':kind,'visualDescription':_text(row.get('visualDescription'),4000,'实际视觉规划'),
            'targetSeconds':seconds,'modelProposedSeconds':finite_number(row.get('modelProposedSeconds',seconds),'原始教学时间提案'),
            'materialQuery':_text(row.get('materialQuery'),1200,'材料检索查询')})
    if future_issues:
        raise ValueError('以下页面提前解释了后续讲次保留的概念：'+'；'.join(future_issues)+
            '。须同时更新相关标题、目的、视觉步骤与概念清单，改为当前案例的直观解释；保留尚未教授的符号、公式和计算方法到对应讲次。')
    if not set(context['lesson']['introduces'])<=covered:
        raise ValueError('教学计划遗漏本讲首次介绍的概念。')
    target=context['lesson']['minutes']*60
    proposed_total=sum(p['targetSeconds'] for p in pages)
    # The model proposes relative teaching allocations. Calculate the schedule
    # before writing narration; actual audio and final video are checked later.
    allocated=[];used=0
    for index,page in enumerate(pages):
        seconds=round(page['targetSeconds']*target/proposed_total,3) if index<len(pages)-1 else round(target-used,3)
        allocated.append({**page,'modelProposedSeconds':page.get('modelProposedSeconds',page['targetSeconds']),
            'targetSeconds':seconds,'budgetAllocation':'proportional_full_lecture_schedule'})
        used+=seconds
    minimum=math.ceil(target/120)
    if len(pages)<minimum or any(p['targetSeconds']>120.001 for p in allocated):
        raise ValueError(f'本讲要求 {target} 秒。当前仅 {len(pages)} 个教学单元、原提案共 {proposed_total:g} 秒；'
            f'需要至少 {minimum} 个有具体教学目的的单元，预算随解释需要分配，单个单元不超过 120 秒。'
            '增加完整案例步骤、解释、理解检查与解答，不得只增加页码、重复内容或把短提案延长停留时间。')
    pages=allocated
    if not any(p['visualKind']=='manim' for p in pages):
        raise ValueError('本次完整课程要求每讲包含有教学作用的动态内容。')
    return pages


def recover_recorded_outline(directory,request,gateway):
    """Repair actual saved model proposals without regenerating their full text."""
    directory=Path(directory);candidates=[]
    for run in (directory/'outline-requests/runs').glob('run-*'):
        input_path=run/'input.json'
        if not input_path.is_file():continue
        try:
            prompt=json.loads(input_path.read_text())['prompt']
            recorded=json.loads(prompt[prompt.index('\n{')+1:])
        except (ValueError,KeyError):continue
        if any(recorded.get(key)!=request.get(key) for key in ('context','explicitPages')):continue
        for path in run.glob('attempt-*/attempt-1.json'):
            try:value=json.loads(json.loads(path.read_text())['rawText'])
            except (ValueError,KeyError):continue
            if not isinstance(value,dict) or not isinstance(value.get('pages'),list):continue
            try:return validate_outline(value,request['context'],request['explicitPages'])
            except (ValueError,TypeError,KeyError) as error:
                candidates.append((len(value['pages']),path.stat().st_mtime_ns,value,str(error),path))
    if not candidates:return None
    _,_,proposal,failure,path=max(candidates,key=lambda item:(item[0],item[1]))
    folder=directory/'recorded-outline-repair';folder.mkdir(exist_ok=True)
    write_json(folder/'actual-original-proposal.json',{'source':str(path),'proposal':proposal,'validationFailure':failure})
    reserved=set(request['context'].get('reservedFutureConcepts',[]))
    premature={p['page_id']:[concept_name(name) for name in p.get('concepts',[])+p.get('supportingConcepts',[]) if concept_name(name) in reserved]
        for p in proposal['pages']}
    premature={pid:names for pid,names in premature.items() if names}
    scope_fields={'title','purpose','concepts','visualDescription','materialQuery'}
    def validate(value):
        if not isinstance(value,dict) or not isinstance(value.get('pageEdits',[]),list) or not isinstance(value.get('insertAfter',[]),list):
            raise ValueError('大纲修订需要定位到实际页面字段或新增的具体教学单元。')
        pages=copy.deepcopy(proposal['pages'])
        edits={edit.get('page'):edit.get('changes',{}) for edit in value.get('pageEdits',[])}
        missing={pid:sorted(scope_fields-set(edits.get(pid,{}))) for pid in premature if not scope_fields<=set(edits.get(pid,{}))}
        if missing:
            raise ValueError('提前讲授的页面需要同时替换标题、教学目的、概念清单、视觉分镜和材料查询。仅改 purpose 会保留原来的权重公式和概念。缺失字段：'+json.dumps(missing,ensure_ascii=False))
        for edit in value.get('pageEdits',[]):
            page=next((p for p in pages if p['page_id']==edit.get('page')),None)
            if page is None or not isinstance(edit.get('changes'),dict):raise ValueError('大纲修订页码或字段无效。')
            if not set(edit['changes'])<={'title','purpose','concepts','supportingConcepts','visualKind','visualDescription','targetSeconds','materialQuery'}:
                raise ValueError('大纲修订不能修改页面身份或运行设置。')
            page.update(edit['changes'])
        for addition in reversed(value.get('insertAfter',[])):
            position=next((i for i,p in enumerate(pages) if p['page_id']==addition.get('page')),None)
            if position is None or not isinstance(addition.get('unit'),dict):raise ValueError('新增教学单元需要明确插入位置和完整教学内容。')
            pages.insert(position+1,addition['unit'])
        for number,page in enumerate(pages,1):page['page_id']=number
        result=validate_outline({'pages':pages},request['context'],request['explicitPages'])
        write_json(folder/'accepted-field-edits.json',value)
        return result
    return checked_json(authoring_gateway(gateway),
        'Repair this ACTUAL model-generated complete-lecture outline with localized field changes. '
        'Return JSON {"pageEdits":[{"page":8,"changes":{"title":"current-scope title",'
        '"purpose":"specific current-scope learning outcome","concepts":["exact current lesson concept"],'
        '"visualDescription":"actual current-scope diagram and teaching steps","materialQuery":"source retrieval terms"}}],'
        '"insertAfter":[{"page":2,"unit":{"title":"distinct teaching unit","purpose":"specific outcome",'
        '"concepts":[],"visualKind":"static|manim","visualDescription":"actual figure and changes",'
        '"targetSeconds":75,"materialQuery":"specific source query"}}]}. '
        'Preserve valid teaching units and every named example. Correct all reserved-future-topic explanations, '
        'including parenthesized symbol aliases, using current intuitive case explanations. '
        'For EVERY page listed in prematurePages, replace ALL requiredScopeFields in one pageEdits entry. '
        'Changing only purpose leaves the old advanced formula, diagram and concepts in place and will be rejected. '
        'Renaming a weight as an importance coefficient or influence factor still teaches the reserved weight concept. '
        'For the first input/output lecture, use observed case data, concrete feature/answer/prediction comparisons '
        'and classification/regression examples; leave parameterized formulas and coefficient changes for their assigned lecture. '
        'Add enough distinct explanation, example steps, understanding questions AND their answers for the full lecture. '
        'Do not add filler, duplicate slides, numerical-model derivations before their lecture, or long idle display time. '
        'Relative teaching time allocations will be calculated into the full requiredLectureSeconds, before substantive '
        'narration is generated; actual speech and video duration checks remain mandatory. '
        'Return only changed fields and necessary new units; preserve other planned details.\n'
        +json.dumps({'requirements':request,'actualProposal':proposal,'actualValidationFailure':failure,
            'prematurePages':premature,'requiredScopeFields':sorted(scope_fields)},ensure_ascii=False),
        validate,folder/'model-requests',max_output_tokens=4500)


def validate_joint_page(value, outline, context, source_units, previous_claims=(), characters_per_second=4.5,allow_source_aliases=False):
    if not isinstance(value,dict):
        raise ValueError('联合教学内容必须返回当前页面的JSON对象。')
    if value.get('page_id')!=outline['page_id']:
        raise ValueError('联合教学内容必须使用实际页码字段：'+json.dumps({
            'path':['page_id'],'beforePresent':'page_id'in value,'before':value.get('page_id'),
            'requiredActualValue':outline['page_id'],'receivedKeys':list(value),
            'correction':'正式字段不存在时用operation=add、beforePresent=false；存在时替换其实际原值。保留其他教学内容。'},ensure_ascii=False))
    value=copy.deepcopy(value)
    prefix=f"{context['lesson']['id']}-P{outline['page_id']:02d}"
    def identifier(raw,kind,label):
        if not isinstance(raw,dict):raise ValueError(label+'必须是包含实际编号和内容的对象。')
        value=raw.get('id')
        if not isinstance(value,str) or not re.fullmatch(re.escape(prefix)+'-'+kind+r'\d{2,}',value):
            raise ValueError(label+'需要使用本页稳定的唯一编号前缀：'+prefix+'-'+kind)
        return value
    sources={u['id']:u for u in source_units};claims=[];claim_ids=set(previous_claims)
    from .mooc_history import predecessor_indices
    parent_claims,parent_objects,parent_sentences,parent_origins=predecessor_indices(context)
    claim_ids.update(parent_claims)
    if allow_source_aliases:sources.update({f'M{i:03d}':u for i,u in enumerate(source_units,1)})
    def source_reference(ref):
        if not isinstance(ref,dict):raise ValueError('来源引用必须定位到实际材料与原文段落。')
        source=sources.get(ref.get('sourceId'))
        if source is None:raise ValueError('来源编号未出现在提供给本页的实际材料中：'+str(ref.get('sourceId')))
        if ref.get('spanId'):
            from .mooc_source_coverage import indexed_spans
            span=next((s for s in indexed_spans(source['text']) if s['id']==ref['spanId']),None)
            if span is None:raise ValueError('实际材料中不存在所选原文段落编号。')
            return {'sourceId':source['id'],'spanId':span['id'],'quote':span['text'],'quoteStart':span['start'],
                'quoteEnd':span['end'],'matchMethod':'program_selected_original_span'}
        located=locate_source_quote(source.get('text',''),ref.get('quote'))
        if located is None:raise ValueError('来源原句必须实际出现在对应材料单元中。')
        return {'sourceId':source['id'],**located}
    # Locate every actual reference error before another validation can stop at
    # an unrelated object link. Valid references remain unchanged.
    reference_errors=[];preceding=set(claim_ids)
    for group in ('claims','visualObjects','sentences'):
        for index,item in enumerate(value.get(group,[])):
            if not isinstance(item,dict):continue
            refs=item.get('sourceRefs',[])
            if not isinstance(refs,list):
                reference_errors.append({'path':[group,index,'sourceRefs'],'before':refs,
                    'problem':'来源引用须为实际材料引用数组。'});continue
            for number,ref in enumerate(refs):
                try:source_reference(ref)
                except ValueError as error:
                    reference_errors.append({'path':[group,index,'sourceRefs',number],'before':ref,'problem':str(error)})
            if group=='claims':
                if not refs and not item.get('derivedFrom'):
                    reference_errors.append({'path':[group,index,'sourceRefs'],'before':refs,
                        'claimId':item.get('id'),'statement':item.get('statement'),
                        'alternativePath':[group,index,'derivedFrom'],'alternativeBefore':item.get('derivedFrom',[]),
                        'availableActualPrecedingClaimIds':sorted(preceding),
                        'problem':'该论述缺少来源和前序推导；选择实际支持其含义的材料段落，或引用实际已成立的前序论述。不能删除全部引用以通过检查。'})
                if isinstance(item.get('id'),str):preceding.add(item['id'])
    if reference_errors:
        from .mooc_source_coverage import indexed_spans
        available={name:[span['id']for span in indexed_spans(source['text'])]for name,source in sources.items()
            if not allow_source_aliases or re.fullmatch(r'M\d{3}',name)}
        raise ValueError('实际来源引用需要定位修订：'+json.dumps({'fields':reference_errors,'availableMaterialSpans':available,
            'correction':'只修订列出的实际错误引用。必须重新阅读原文判断是否支持该论述；不能任意选第一个段落、制造来源或删除仍需来源的论述。'
                '教学示例数值不需要出现在教材中，但须明确假设，并引用真正支持其定义或关系的原文；其计算另行验证。'},ensure_ascii=False))
    for number,claim in enumerate(value.get('claims',[]),1):
        expected=identifier(claim,'C','教学论述')
        if expected in claim_ids:raise ValueError('教学论述编号重复：'+expected)
        refs=[]
        for ref in claim.get('sourceRefs',[]):
            refs.append(source_reference(ref))
        derived=claim.get('derivedFrom',[])
        if not isinstance(derived,list) or not set(derived)<=claim_ids:
            raise ValueError('推导只能引用实际存在的此前论述。')
        if not refs and not derived:
            raise ValueError('每项教学论述需要实际来源或可复查的前序推导。')
        claims.append({'id':expected,'statement':_text(claim.get('statement'),3000,'教学论述'),
            'sourceRefs':refs,'derivedFrom':derived,'conditions':claim.get('conditions',[]),
            'mathStatements':claim.get('mathStatements',[])})
        claim_ids.add(expected)
    objects=[];object_ids=set()
    for number,obj in enumerate(value.get('visualObjects',[]),1):
        expected=identifier(obj,'O','视觉对象')
        if expected in object_ids:raise ValueError('视觉对象编号重复。')
        objects.append({'id':expected,'description':_text(obj.get('description'),2500,'视觉对象'),
            'expectedLabels':obj.get('expectedLabels',[]),'semanticValues':obj.get('semanticValues',{}),
            'colorMeaning':obj.get('colorMeaning',{}),'sourceRefs':[source_reference(r) for r in obj.get('sourceRefs',[])]})
        object_ids.add(expected)
    if not objects:raise ValueError('本页必须规划实际可见的教学对象。')
    def previous_references(values,sentence_id):
        if not isinstance(values,list):raise ValueError('前置引用需要逐项定位到实际内容。')
        if values and not context['previousLessons']:
            raise ValueError(sentence_id+'：本讲没有前置讲次，previousReferences 必须为空列表；同一页的论述与对象使用 claimIds、objectIds，对应语句不能伪称上一讲。')
        result=[]
        for reference in values:
            if not isinstance(reference,dict):raise ValueError('前置引用格式无效。')
            locations=[];clean={}
            for key,index in [('claimIds',parent_claims),('objectIds',parent_objects),('sentenceIds',parent_sentences)]:
                identifiers=reference.get(key,[])
                if not isinstance(identifiers,list) or not set(identifiers)<=set(index):
                    raise ValueError(sentence_id+'：'+key+' 前置引用编号无效：'+str(identifiers)+'；本次可用的实际编号为 '+str(sorted(index)))
                clean[key]=identifiers
                for identifier in identifiers:
                    origin=parent_origins[identifier]
                    if origin['lessonId']!=reference.get('lessonId'):raise ValueError('前置引用讲次与实际内容位置不一致。')
                    locations.append({'id':identifier,'page':index[identifier]['page'],'sourceTaskId':origin['sourceTaskId'],
                        'contentRevision':origin['contentRevision'],'actualContentPath':origin['actualContentPath']})
            if not locations:raise ValueError('前置引用缺少实际原文、论述或图形对象编号。')
            aspects=reference.get('aspects',['meaning'])
            if not isinstance(aspects,list) or not aspects or not set(aspects)<={'meaning','values','labels','color','layout'}:
                raise ValueError('前置引用需要说明使用了定义、数值、标签、颜色或位置中的哪些内容。')
            result.append({**clean,'lessonId':reference['lessonId'],'aspects':aspects,'locations':locations,
                'relation':_text(reference.get('relation'),1500,'前置引用的实际用途')})
        return result
    raw_actions=value.get('actions',[]);raw_sentences=value.get('sentences',[])
    if not isinstance(raw_actions,list) or not isinstance(raw_sentences,list) or any(not isinstance(row,dict)for row in [*raw_actions,*raw_sentences]):
        raise ValueError('实际动作与语句必须逐项返回结构化对象。')
    declared_actions={action.get('id')for action in raw_actions};binding_repairs=[];cue_issues=[]
    raw_by_id={sentence.get('id'):sentence for sentence in raw_sentences}
    referenced={identifier for sentence in raw_sentences for identifier in sentence.get('actionIds',[])}
    if referenced-declared_actions:raise ValueError('语句引用了动作清单中尚未定义的步骤，必须保留并定义这些动作：'+str(sorted(referenced-declared_actions)))
    for index,action in enumerate(raw_actions):
        cue=action.get('triggerText');original_id=action.get('sentenceId')
        matches=[sentence['id']for sentence in raw_sentences if isinstance(cue,str) and cue and cue in sentence.get('text','')]
        if len(matches)==1:
            action['sentenceId']=matches[0]
            if original_id!=matches[0]:binding_repairs.append({'actionId':action.get('id'),'beforeSentenceId':original_id,'actualSentenceId':matches[0],
                'method':'unique_exact_phrase_in_actual_spoken_text'})
        elif original_id not in matches:
            cue_issues.append({'path':['actions',index,'triggerText'],'before':cue,'actionId':action.get('id'),
                'currentSentenceId':original_id,'actualCurrentSentence':raw_by_id.get(original_id,{}).get('text'),
                'problem':'动作定位词句须完整出现在一个实际语句内，不能跨句复制整个段落。选择与动作含义相符的原文短语；如更改 sentenceId，仍须使用实际语句编号。'})
    if cue_issues:raise ValueError('实际动作词句需要修订：'+json.dumps({'fields':cue_issues,
        'actualSentences':[{'id':s.get('id'),'text':s.get('text')}for s in raw_sentences]},ensure_ascii=False))
    for sentence in raw_sentences:
        sentence['actionIds']=[action['id']for action in raw_actions if action.get('sentenceId')==sentence.get('id')]
    linking_issues=[]
    for index,sentence in enumerate(value.get('sentences',[])):
        if not isinstance(sentence,dict):continue
        if not sentence.get('objectIds') and sentence.get('role') not in {'transition','recap','instruction'}:
            linking_issues.append({'path':['sentences',index,'objectIds'],'before':sentence.get('objectIds'),
                'sentenceId':sentence.get('id'),'problem':'知识解释需要关联实际可见对象；普通承接语可以明确标为 transition，但不能把知识解释改称承接语以绕过检查。'})
        if sentence.get('previousReferences') and not context['previousLessons']:
            linking_issues.append({'path':['sentences',index,'previousReferences'],'before':sentence['previousReferences'],
                'sentenceId':sentence.get('id'),'problem':'本讲没有前置讲次，previousReferences 必须为空列表。'})
    for index,action in enumerate(raw_actions):
        references=action.get('objectIds')
        if (not isinstance(references,list)or not references
                or not all(isinstance(identifier,str)for identifier in references)
                or not set(references)<=object_ids):
            linking_issues.append({'path':['actions',index,'objectIds'],'before':references,
                'beforePresent':'objectIds'in action,'actionId':action.get('id'),
                'problem':'动画动作必须关联本页真实对象；只修订此字段，保留动作、定位词句和教学内容。'})
    if linking_issues:raise ValueError('实际语句引用需要同时修订：'+json.dumps({'fields':linking_issues,'availableActualObjectIds':sorted(object_ids)},ensure_ascii=False))
    sentences=[];sentence_ids=set();claimed_actions=set()
    for number,sentence in enumerate(value.get('sentences',[]),1):
        expected=identifier(sentence,'S','讲稿句子')
        if expected in sentence_ids:raise ValueError('讲稿句子编号重复。')
        text=validate_spoken_text(sentence.get('text'))
        if not set(sentence.get('claimIds',[]))<=claim_ids or not set(sentence.get('objectIds',[]))<=object_ids:
            raise ValueError('讲稿引用了不存在的教学论述或实际画面对象。')
        if not sentence.get('objectIds') and sentence.get('role') not in {'transition','recap','instruction'}:
            raise ValueError('知识解释必须明确实际画面对象；承接语需记录用途。')
        sentences.append({'id':expected,'text':text,'claimIds':sentence.get('claimIds',[]),
            'objectIds':sentence.get('objectIds',[]),'actionIds':sentence.get('actionIds',[]),
            'role':_text(sentence.get('role'),100,'讲解用途'),
            'expectedVisualState':_text(sentence.get('expectedVisualState'),2500,'对应实际画面状态'),
            'colorReferences':sentence.get('colorReferences',[]),'sourceRefs':[source_reference(r) for r in sentence.get('sourceRefs',[])],
            'previousReferences':previous_references(sentence.get('previousReferences',[]),expected)})
        sentence_ids.add(expected);claimed_actions.update(sentence.get('actionIds',[]))
    if not sentences:raise ValueError('本页缺少逐句口述讲稿。')
    if set(outline['concepts'])&set(context['lesson']['uses']) and parent_claims:
        linked=any(s['previousReferences'] for s in sentences) or any(set(c['derivedFrom'])&set(parent_claims) for c in claims)
        if not linked:raise ValueError('本页沿用前置概念，但没有引用实际前置原文、对象或论述编号。')
    script=''.join(s['text'] for s in sentences)
    rate=outline.get('measuredCharacterRate',characters_per_second)
    estimated=outline['targetSeconds']*rate
    if context['language']=='zh-CN' and not estimated*.85<=len(script)<=estimated*1.3:
        minimum=math.ceil(estimated*.85);maximum=math.floor(estimated*1.3)
        raise ValueError(f'本页预算 {outline["targetSeconds"]:g} 秒，口述正文须为 {minimum}–{maximum} 字，目标约 {estimated:.0f} 字；'
            f'当前 {len(script)} 字，还缺至少 {max(0,minimum-len(script))} 字。只统计 sentences.text，教学目的、标签及来源不计入。'
            '增加有来源的解释、案例推理或理解检查与解答，不能重复或填充。')
    actions=[];action_ids=set()
    by_sentence={s['id']:s for s in sentences}
    for number,action in enumerate(value.get('actions',[]),1):
        expected=identifier(action,'A','动画动作')
        if expected in action_ids or action.get('sentenceId') not in sentence_ids:
            raise ValueError('动作必须使用本页唯一编号，并对应实际讲稿句子。')
        cue=_text(action.get('triggerText'),500,'语音动作定位词句')
        if cue not in by_sentence[action['sentenceId']]['text']:
            raise ValueError('动作定位词句未出现在指定的实际讲稿句子中。')
        from .mooc_spoken import canonical_spoken
        sentence_text=by_sentence[action['sentenceId']]['text'];cue_start=sentence_text.index(cue);cue_end=cue_start+len(cue)
        if any(a<cue_start<b or a<cue_end<b for a,b in canonical_spoken(sentence_text)['ranges']):
            raise ValueError('动作定位词句需要包含完整数值和运算词，不能从其中一部分开始。')
        if not action.get('objectIds') or not set(action['objectIds'])<=object_ids:
            raise ValueError('动画动作必须对应本页实际视觉对象。')
        actions.append({'id':expected,'sentenceId':action['sentenceId'],'triggerText':cue,
            'objectIds':action['objectIds'],'operation':_text(action.get('operation'),3000,'实际视觉动作'),
            'before':_text(action.get('before'),2500,'动作前状态'),
            'after':_text(action.get('after'),2500,'动作后状态'),
            'teachingPurpose':_text(action.get('teachingPurpose'),2000,'动作教学用途')})
        action_ids.add(expected)
    if claimed_actions!=action_ids:raise ValueError('讲稿动作引用与实际动作清单不一致。')
    sequence=[(next(i for i,s in enumerate(sentences) if s['id']==a['sentenceId']),
               by_sentence[a['sentenceId']]['text'].index(a['triggerText'])) for a in actions]
    if sequence!=sorted(set(sequence)):
        raise ValueError('教学动作必须按实际讲稿中的不同定位位置依次执行。')
    for action in actions:
        if action['id'] not in by_sentence[action['sentenceId']]['actionIds']:
            raise ValueError('动作与讲稿句子的双向引用不一致。')
    if outline['visualKind']=='manim' and not actions:
        raise ValueError('动态教学页面必须有实际动作，不能保留空分镜。')
    if outline['visualKind']=='static' and actions:
        raise ValueError('静态教学单元不能保留运行时动画动作。必须保留全部教学内容并修订静态讲稿与动作关联，或在共同规划中改为 Manim；不能把未执行动作报告为通过。')
    source_ids={r['sourceId'] for group in (claims,objects,sentences) for item in group for r in item['sourceRefs']}
    return {**copy.deepcopy(outline),'claims':claims,'visualObjects':objects,'sentences':sentences,
            'actions':actions,'script_text':script,'sourceIds':sorted(source_ids),
            'actionBindingRepairs':binding_repairs,'reverseActionLinks':'derived_from_actual_action_cues_without_omitting_any_action',
            'reviewStatus':'pending_independent_content_and_visual_review'}


def recorded_page_value(directory,request):
    """Restore only actual responses whose complete teaching inputs match."""
    keys=('courseContext','entireLectureOutline','currentPage','actualSourceUnits','previousPageClaims',
        *[key for key in ('acceptedSpokenScript','speechSentences') if key in request])
    def normalized_input(value):
        value=copy.deepcopy(value)
        for page in [value.get('currentPage',{}),*value.get('entireLectureOutline',[])]:
            for key in ('modelProposedSeconds','budgetAllocation'):page.pop(key,None)
        for claim in value.get('previousPageClaims',[]):
            claim['sourceRefs']=[{key:item for key,item in ref.items() if key!='quote'} for ref in claim.get('sourceRefs',[])]
        return {key:value.get(key) for key in keys}
    for run in sorted((Path(directory)/'runs').glob('run-*'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
        path=run/'input.json'
        if not path.is_file():continue
        try:
            prompt=json.loads(path.read_text())['prompt'];previous=json.loads(prompt[prompt.index('\n{')+1:])
        except (ValueError,KeyError):continue
        for item in previous.get('previousPageClaims',[]):
            item['sourceRefs']=[{k:v for k,v in ref.items() if k!='quote'} for ref in item.get('sourceRefs',[])]
        if normalized_input(previous)!=normalized_input(request):continue
        paths=[*run.glob('attempt-*-candidate.json'),*run.glob('attempt-*/attempt-1.json')]
        for source in sorted(paths,key=lambda p:p.stat().st_mtime_ns,reverse=True):
            try:
                value=json.loads(source.read_text())
                if 'rawText' in value:value=json.loads(value['rawText'])
            except (ValueError,TypeError):continue
            if not isinstance(value,dict):continue
            if value.get('page_id')==request['currentPage']['page_id']:return value,source
            expected=request.get('speechSentences')
            actual=value.get('sentences')
            if (expected and {'claims','visualObjects','sentences','actions'}<=value.keys()
                    and isinstance(actual,list) and all(isinstance(item,dict)for item in actual)
                    and [item.get('id')for item in actual]==[item['id']for item in expected]):
                # Matching full inputs and fixed spoken IDs identify an invalid
                # response for repair; this never marks the response accepted.
                return value,source
    return None,None


def draft_unit_script(request,gateway,directory):
    """Write enough teaching first; later annotation must retain every word."""
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    input_file=directory/'actual-input.json';output_file=directory/'spoken-script.json'
    budget=request['narrationBudget'];chinese=request['courseContext']['language']=='zh-CN'
    def validate(value):
        if not isinstance(value,dict):raise ValueError('逐页讲稿需要返回实际口述正文。')
        raw=value.get('script_text')
        spoken,normalizations=normalize_generated_spoken_aliases(raw,request['courseContext'].get('glossary',[]))
        text=validate_spoken_text(spoken)
        text=''.join(piece.strip() for piece in re.split(r'(?<=[。！？!?])',text) if piece.strip())
        from .mooc_script_review import check_spoken_unit_language
        check_spoken_unit_language(text,request)
        if chinese and not budget['minimumCharacters']<=len(text)<=budget['maximumCharacters']:
            raise ValueError(f'当前实际口述为 {len(text)} 字，需要 {budget["minimumCharacters"]}–{budget["maximumCharacters"]} 字；'
                '只计算 script_text 正文。通过来源支持的解释、案例推理、理解检查及解答满足讲解容量，不写填充语句或重复要点。')
        if normalizations:
            path=directory/'generated-notation-normalizations.json'
            records=json.loads(path.read_text())if path.is_file()else []
            record={'scope':'generated_explicit_alias_notation_only','rawGeneratedScript':raw,
                'normalizedSpokenScript':text,'normalizations':normalizations,
                'acceptanceAtNormalization':'pending_independent_content_and_actual_media_review'}
            if record not in records:records.append(record);write_json(path,records)
        return {'script_text':text,'characters':len(text),'reviewStatus':'pending_independent_teaching_and_visual_review'}
    cached=None;ready=None
    if input_file.is_file() and output_file.is_file():
        previous_input=json.loads(input_file.read_text())
        same_core={k:v for k,v in previous_input.items() if k!='withinLecturePosition'}=={k:v for k,v in request.items() if k!='withinLecturePosition'}
        if same_core:
            cached=json.loads(output_file.read_text())
            try:ready=validate(cached)
            except ValueError as error:
                from .mooc_script_review import check_spoken_unit_language
                try:check_spoken_unit_language(cached.get('script_text',''),request)
                except ValueError:
                    write_json(directory/'rejected-cached-spoken.json',{'actualCachedPassage':cached,
                        'actualValidationError':str(error),'currentRequest':request,
                        'resolution':'new_source_supported_full_passage_then_independent_review_required'})
                    cached=None
    from .mooc_script_review import recorded_spoken_candidate
    recovered,recovered_from=recorded_spoken_candidate(directory,request,(ready or{}).get('script_text'))
    if recovered is not None and(ready is None or recovered['script_text']!=ready['script_text']):
        ready=validate(recovered)
        write_json(directory/'restored-actual-spoken-candidate.json',{'source':str(recovered_from),
            'script_text':ready['script_text'],'reviewStatus':'pending_new_independent_review_with_current_inputs'})
    from urllib.parse import urlparse
    schema_options={}
    if chinese and urlparse(getattr(gateway.settings,'gateway_url','')).hostname in {'localhost','127.0.0.1','::1'}:
        schema_options['response_schema']={'type':'object','required':['script_text'],'additionalProperties':False,
            'properties':{'script_text':{'type':'string','minLength':budget['minimumCharacters'],'maxLength':budget['maximumCharacters']}}}
    from .mooc_script_review import historical_spoken_review,HISTORICAL_REVIEW_RULE
    historical=historical_spoken_review(directory/'independent-text-review/external-actual-spoken-review.json',request['currentPage']['unitId'])
    prior_guidance=(HISTORICAL_REVIEW_RULE+' Historical independent review data: '+json.dumps(historical,ensure_ascii=False)+'\n')if historical else''
    if ready is None:ready=checked_json(authoring_gateway(gateway),
        'Write the COMPLETE spoken teaching passage for THIS one planned unit of the full lecture. '
        'Return JSON {"script_text":"one continuous passage, ready to teach aloud"}. '
        'Do not output an outline, short summary, labels, production instructions, JSON about visual objects, or source quotations. '
        'Use the actual course audience, goals, previous teaching, whole-lecture sequence, current visual plan and supplied source spans. '
        'THIS unit teaches only currentPage.purpose, concepts and supportingConcepts. The whole-lecture goals are distributed '
        'across entireLectureOutline; do not put all later definitions or both full lecture cases into each introductory unit. '
        'An introduction with empty currentPage.concepts can legitimately teach its explicit supportingConcepts and purpose. '
        'Explain reasoning and assumptions in natural target-language speech; work through the selected case and explain answers '
        'when this unit contains a question. Keep examples, symbols and values consistent with the complete teaching plan. '
        'Preserve the original scope of source definitions; a definition of a subfield does not define the entire parent field. '
        'Do not explain reserved future concepts, rename them to bypass scope, repeat other units, or fill time with idle instructions. '
        'Use enough substantive teaching for narrationBudget.targetSeconds. For Chinese, script_text alone MUST contain '
        f'{budget["minimumCharacters"]} to {budget["maximumCharacters"]} characters, approximately {budget["estimatedCharacters"]}. '
        'The actual voice and final video durations will be checked separately. '
        'This passage will be retained exactly while claims, visual objects, sentence links and animation actions are annotated next; '
        'all actual content and rendered media will then be independently reviewed.\n'+prior_guidance+json.dumps(request,ensure_ascii=False),
        validate,directory/'model-requests',local_repair=True,initial_value=cached,
        initial_source=output_file if cached is not None else None,max_output_tokens=3000,**schema_options)
    write_json(input_file,request)
    write_json(output_file,{**ready,'reviewStatus':'pending_independent_teaching_and_visual_review'})
    from .mooc_script_review import review_and_revise_spoken_unit
    result=review_and_revise_spoken_unit(request,ready['script_text'],gateway,directory/'independent-text-review',validate,schema_options)
    write_json(input_file,request);write_json(output_file,result);return result['script_text']


def bind_spoken_annotation(value,speech_sentences,page_id):
    if not speech_sentences:raise ValueError('页码关联需要完整的实际口述语句。')
    if not isinstance(value,dict) or not isinstance(value.get('sentences'),list) or any(not isinstance(s,dict)for s in value['sentences']):
        raise ValueError('逐句标注必须覆盖全部实际语句，并逐项返回实际语句编号及标注。')
    spoken_by_id={sentence['id']:sentence['text']for sentence in speech_sentences}
    if [sentence.get('id')for sentence in value['sentences']]!=list(spoken_by_id):
        raise ValueError('语句编号和顺序须与speechSentences完全一致：'+str(list(spoken_by_id)))
    actual=copy.deepcopy(value)
    for sentence in actual['sentences']:
        text=spoken_by_id[sentence['id']]
        if 'text'in sentence and sentence['text']!=text:
            raise ValueError('标注不得改写实际口述语句：'+sentence['id'])
        sentence['text']=text
    actual['page_id']=page_id
    return actual,{'source':'actual_requested_page_after_matching_all_fixed_spoken_sentence_ids',
        'page_id':page_id,'modelPageFieldPresent':'page_id'in value,'modelPageField':value.get('page_id'),
        'matchedSentenceIds':list(spoken_by_id)}


def pending_joint_spoken_observations(joint,directory):
    from .mooc_script_review import active_spoken_observations
    pending=[]
    for page in joint['pages']:
        folder=Path(directory)/'script-drafts'/page['unitId']
        observations=folder/'independent-text-review/external-actual-spoken-review.json'
        if not observations.is_file():continue
        request=json.loads((folder/'actual-input.json').read_text())
        active=active_spoken_observations(json.loads(observations.read_text()),request,page['script_text'])
        if active:pending.append({'unitId':page['unitId'],'actualIndependentReview':active})
    return pending


def build_joint_plan(task, gateway, directory,progress=None):
    context=task['inputs']['moocContext'];directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    request={'context':context,'explicitPages':None if task['inputs'].get('autoPageCount') else task['inputs'].get('totalPages'),
             'visualToolPolicy':MATHEMATICAL_VISUAL_POLICY,
             'requiredLectureSeconds':context['lesson']['minutes']*60,'maxTeachingUnitSeconds':120,
             'minimumTeachingUnits':math.ceil(context['lesson']['minutes']*60/120),
             'estimatedNarrationCharacters':round(context['lesson']['minutes']*60*4.5),'schemaVersion':5}
    result_path=directory/'joint-plan.json';request_path=directory/'joint-plan-request.json'
    if request_path.is_file() and result_path.is_file() and json.loads(request_path.read_text())==request:
        cached_joint=json.loads(result_path.read_text())
        observations=pending_joint_spoken_observations(cached_joint,directory)
        if not observations:return cached_joint
        write_json(directory/'joint-plan-pending-actual-review.json',{
            'scope':'actual_saved_spoken_content_has_new_independent_observations','units':observations,
            'resolution':'retain_original_plan_and_revise_actual_spoken_units_before_new_media',
            'acceptance':'pending_actual_revision_and_reinspection'})
    full_material=context.get('sources',[])
    course_id=task['inputs'].get('moocCourseId')
    if course_id:
        if not isinstance(course_id,str) or not re.fullmatch(r'mooc_[a-f0-9]{16}',course_id):raise ValueError('课程材料索引编号无效。')
        from .config import Settings
        settings=Settings.from_env();index=settings.artifact_root/'mooc'/course_id/'source-material/source-index.json'
        if index.is_file():full_material=json.loads(index.read_text())['units']
    source_units_used={u['id']:u for u in context.get('sources',[])}
    outline_path=directory/'joint-outline.json';outline_input=directory/'joint-outline-input.json'
    recorded_outline_request=json.loads(outline_input.read_text()) if outline_input.is_file() else {}
    compatible_outline=all(recorded_outline_request.get(k)==request.get(k) for k in ('context','explicitPages','visualToolPolicy'))
    if outline_path.is_file() and compatible_outline:
        outline=validate_outline({'pages':json.loads(outline_path.read_text())},context,request['explicitPages'])
    else:outline=recover_recorded_outline(directory,request,gateway)
    if outline is None:outline=checked_json(authoring_gateway(gateway),
        'Jointly plan this ENTIRE lecture before generating its PPT, narration and animations. '
        'Return JSON {"pages":[{"page_id":1,"title":"specific title","purpose":"specific learning outcome",'
        '"concepts":["exact lesson concept"],"visualKind":"static|manim","visualDescription":"actual objects and changes",'
        '"targetSeconds":60,"materialQuery":"English and Chinese source retrieval keywords"}]}. '
        'Use the full audience, source scope, shared definitions and ACTUAL previous lecture content. '
        'Cover all current learning goals and examples, without explaining reserved future topics. '
        'Choose the number of pages from substantive teaching units, worked examples and explanation needs unless explicitly specified. '
        'The requiredLectureSeconds is the full lecture duration in SECONDS, not minutes. '
        'Use at least minimumTeachingUnits substantive teaching units; '
        'each unit must teach a distinct explanation, example step, comparison or understanding question with its answer. '
        'Cover EVERY named example in the lesson, not only the easiest one. '
        'A 15-minute lecture needs approximately 4050 Chinese narration characters at normal speech speed. '
        'Do not return a short demonstration outline. Your relative time budgets will be calculated into the full lecture schedule. '
        'Keep each resulting unit at most maxTeachingUnitSeconds, with transitions and case steps planned in detail. '
        'Apply visualToolPolicy: use static conceptual slides and reserve Manim for useful mathematical visualization, '
        'without restricting mathematical programs to existing animation templates. '
        'Respect the selected visual theme and leave presenter and subtitle regions.\n'
        +json.dumps(request,ensure_ascii=False),
        lambda v:validate_outline(v,context,request['explicitPages']),directory/'outline-requests',max_output_tokens=10000)
    from .mooc_outline_review import review_outline_sequence
    outline_progress={'lessonId':context['lesson']['id'],'phase':'checking_outline','plannedUnits':len(outline),
        'generatedUnits':0,'currentPage':None,'acceptance':'pending_independent_outline_and_actual_content_review'}
    write_json(directory/'joint-progress.json',outline_progress)
    if progress:progress(outline_progress)
    outline=review_outline_sequence(outline,context,gateway,directory/'joint-outline-review',validate_outline,requested_pages=request['explicitPages'])
    write_json(outline_path,outline);write_json(outline_input,request)
    pages=[];previous_claims=[]
    def update_progress(page=None,reused=False):
        record={'lessonId':context['lesson']['id'],'phase':'building_units','plannedUnits':len(outline),'generatedUnits':len(pages),
            'currentPage':page,'currentUnitReused':reused,'acceptance':'pending_independent_actual_content_review'}
        write_json(directory/'joint-progress.json',record)
        if progress:progress(record)
    update_progress()
    for item in outline:
        update_progress(item['page_id'])
        material=retrieve_units(full_material,item['materialQuery'],count=14)
        source_units_used.update({u['id']:u for u in material})
        if not material:
            raise ValueError('本教学单元没有可读取的来源材料：'+item['title'])
        page_path=directory/f'page-{item["page_id"]:03d}.json'
        from .mooc_source_coverage import indexed_spans
        indexed_material=[{'id':f'M{i:03d}','sourceUnitId':u['id'],'title':u['title'],'page':u.get('page'),
            'url':u.get('url'),'sourceSpans':indexed_spans(u['text'])} for i,u in enumerate(material,1)]
        previous_records=[]
        for previous_page in pages:
            for claim in previous_page['claims']:
                current=copy.deepcopy(claim)
                current['sourceRefs']=[{key:value for key,value in ref.items() if key!='quote'} for ref in claim['sourceRefs']]
                previous_records.append(current)
        page_request={'courseContext':{k:v for k,v in context.items() if k!='sources'},'entireLectureOutline':outline,
            'visualToolPolicy':MATHEMATICAL_VISUAL_POLICY,
            'currentPage':item,'actualSourceUnits':indexed_material,
            'previousPageClaims':previous_records, 'characterRateEstimate':4.5,
            'note':'Text-length budgeting is preliminary; real speech and final video durations are mandatory later.'}
        expected_characters=item['targetSeconds']*4.5
        page_request['narrationBudget']={'estimatedCharacters':round(expected_characters),
            'minimumCharacters':math.ceil(expected_characters*.85),'maximumCharacters':math.floor(expected_characters*1.3),
            'countedField':'concatenation_of_all_sentences_text_only','targetSeconds':item['targetSeconds']}
        page_request['withinLecturePosition']={'lessonId':context['lesson']['id'],'unitIndex':item['page_id'],'unitCount':len(outline),
            'precedingActualUnits':[{'page':page['page_id'],'title':page['title'],'script_text':page['script_text']}for page in pages[-2:]],
            'subsequentUnits':[{'page':page['page_id'],'title':page['title'],'purpose':page['purpose']}for page in outline if page['page_id']>item['page_id']],
            'instruction':'这些都是同一讲中的教学单元；只有 courseContext.previousLessons 才是前置讲次。中间单元不要重复欢迎开场或整讲总结。'}
        prefix=f"{context['lesson']['id']}-P{item['page_id']:02d}"
        unit_request=directory/f'page-{item["page_id"]:03d}-input.json'
        spoken=draft_unit_script(page_request,gateway,directory/'script-drafts'/item['unitId'])
        cached_unit=None;cached_unit_source=None
        if page_path.is_file() and unit_request.is_file() and json.loads(unit_request.read_text())==page_request:
            cached_unit=json.loads(page_path.read_text());cached_unit_source=page_path
            try:value=validate_joint_page(cached_unit,item,context,material,previous_claims)
            except ValueError as error:
                write_json(directory/f'page-{item["page_id"]:03d}-cached-validation-error.json',
                    {'actualPage':cached_unit,'actualError':str(error),'acceptance':'pending_actual_local_revision'})
            else:
                if value['script_text']==spoken:
                    pages.append(value);previous_claims.extend(c['id'] for c in value['claims']);update_progress(item['page_id'],True);continue
        seed,seed_source=recorded_page_value(directory/f'page-{item["page_id"]:03d}-requests',page_request)
        if seed is None and cached_unit is not None:seed,seed_source=cached_unit,cached_unit_source
        old_text=''.join(s.get('text','') for s in (seed or {}).get('sentences',[]) if isinstance(s,dict))
        budget=page_request['narrationBudget']
        parts=re.findall(r'.+?(?:[。！？!?]+[”’」』）]*|$)',spoken,flags=re.S)
        if ''.join(parts)!=spoken:raise ValueError('逐句分段没有完整保留实际口述正文。')
        speech_sentences=[{'id':prefix+f'-S{number:02d}','text':text} for number,text in enumerate(parts,1)]
        model_request={**page_request,'acceptedSpokenScript':spoken,'speechSentences':speech_sentences}
        def validate_unit(value):
            actual,binding=bind_spoken_annotation(value,speech_sentences,item['page_id'])
            result=validate_joint_page(actual,item,context,material,previous_claims,allow_source_aliases=True)
            if result['script_text']!=spoken:
                raise ValueError('逐句标注必须完整保留 acceptedSpokenScript；所有 sentences.text 连起来须与其逐字相同，不得缩写、遗漏或改写。')
            result['pageIdentityBinding']=binding
            return result
        annotated,annotated_source=recorded_page_value(directory/f'page-{item["page_id"]:03d}-requests',model_request)
        if annotated is not None:seed,seed_source=annotated,annotated_source
        elif seed is not None and ''.join(s.get('text','') for s in seed.get('sentences',[]) if isinstance(s,dict))!=spoken:
            seed,seed_source=None,None
        annotation_options={}
        if urlparse(getattr(gateway.settings,'gateway_url','')).hostname in {'localhost','127.0.0.1','::1'}:
            annotation_options['response_schema']={'type':'object',
                'required':['claims','visualObjects','sentences','actions'],'additionalProperties':False,
                'properties':{key:{'type':'array','items':{'type':'object'}}for key in ('claims','visualObjects','sentences','actions')}}
        from .mooc_script_review import historical_spoken_review,HISTORICAL_REVIEW_RULE
        actual_review=directory/'script-drafts'/item['unitId']/'independent-text-review'
        historical=historical_spoken_review(actual_review/'external-actual-spoken-review.json',item['unitId'])
        annotation_guidance=(HISTORICAL_REVIEW_RULE+' Preserve these actual independent corrections in every claim, object and action too. '
            +'Historical review data: '+json.dumps(historical,ensure_ascii=False)+'\n')if historical else''
        value=checked_json(authoring_gateway(gateway),
            'Produce the requested complete teaching unit using its actual sources and full lecture outline. '
            'Return JSON {"claims":[{"id":"'+prefix+'-C01","statement":"actual teaching claim",'
            '"sourceRefs":[{"sourceId":"M001","spanId":"S002"}],"derivedFrom":[],"conditions":[],"mathStatements":[]}],'
            '"visualObjects":[{"id":"'+prefix+'-O01","description":"actual visual object",'
            '"expectedLabels":[],"semanticValues":{},"colorMeaning":{},"sourceRefs":[]}],'
            '"sentences":[{"id":"'+prefix+'-S01",'
            '"claimIds":[],"objectIds":[],"role":"explanation|example|derivation|transition|recap|instruction",'
            '"expectedVisualState":"what is actually visible","colorReferences":[],"sourceRefs":[], '
            '"previousReferences":[]}],'
            '"actions":[{"id":"'+prefix+'-A01","sentenceId":"'+prefix+'-S01","triggerText":"exact spoken words",'
            '"objectIds":[],"operation":"visual change","before":"actual prior state",'
            '"after":"actual resulting state","teachingPurpose":"why movement helps explain"}]}. '
            'Use unique stable IDs with the requested prefix. Lists determine teaching order; preserve existing IDs during revisions. '
            'Each explanatory sentence must correspond to actual planned visual objects. '
            'For visualKind=static, actions MUST be [] and every sentence.actionIds MUST be []; all planned visual '
            'objects are already visible on that page. Do not add delayed reveals or describe a static object as changing. '
            'For visualKind=manim, retain every actual time-dependent teaching action and its exact speech cue. '
            'Select ONLY supplied material aliases and source span IDs; the program copies the actual original text. Do not invent or retype quotations. '
            'New numerical examples must preserve explicit assumptions and show verifiable derivations. '
            'Write natural, directly teachable source-language narration; pronounce formulae rather than putting raw equations into speech. '
            'The actual spoken passage has already been divided into speechSentences with fixed IDs. '
            'The application binds the actual requested page identity only after EVERY fixed sentence ID matches; '
            'do not regenerate page_id. Return the four complete teaching arrays requested above. '
            'Return one annotation for EVERY supplied sentence in the same order, using its exact ID. '
            'Do not retype, summarize or rewrite its text: the program copies the ORIGINAL text by ID. '
            'Each action triggerText must be a short meaningful exact phrase inside ONE actual speech sentence. '
            'Never concatenate two sentences into a trigger. Select the phrase describing that specific visual operation. '
            'The program binds a unique exact spoken phrase to its actual sentence and derives reverse actionIds; '
            'do not invent a sentence reference or omit an action to satisfy the format. '
            'Annotate ALL supplied words with their actual claim/object/action links and visual state. '
            'Preserve the original scope of source definitions: a subfield definition must not be presented as the definition of its entire parent field. '
            'Allocate enough explanation for THIS unit time budget using the estimated speaking rate. '
            'Meet the explicit narrationBudget minimumCharacters and maximumCharacters using ONLY actual sentence text. '
            'No repeated filler, artificial pauses, unexplained formulae, missing derivation steps, future-topic leakage or slide-reading reports. '
            'PPT, narration and animation use the SAME claims, symbols, values and states. '
            'For each sentence that depends on a predecessor, put previousReferences INSIDE that sentence record, '
            'with entries {"lessonId":"actual prior lesson","claimIds":["actual prior claim ID"],"objectIds":[], '
            '"sentenceIds":[],"aspects":["meaning"],"relation":"specific actual use"}. '
            'using actual supplied predecessor IDs and exact aspects (meaning, values, labels, color, layout). '
            'Leave the list empty when there is no actual predecessor; never invent self-references. '
            'A claim reusing a predecessor definition, numerical case or derivation should include its actual prior claim ID '
            'in derivedFrom. Do not pretend that the textbook itself supplied our original numerical example. '
            'These are plans requiring independent source, semantic and rendered-image review, not self-approved outcomes.\n'
            +annotation_guidance
            +json.dumps(model_request,ensure_ascii=False),
            validate_unit,
            directory/f'page-{item["page_id"]:03d}-requests',local_repair=True,initial_value=seed,initial_source=seed_source,max_output_tokens=12000,**annotation_options)
        write_json(unit_request,page_request);write_json(page_path,value);pages.append(value)
        previous_claims.extend(c['id'] for c in value['claims'])
        update_progress(item['page_id'])
    result={'schemaVersion':2,'lessonId':context['lesson']['id'],'planRevision':context['planRevision'],
        'courseContext':{k:copy.deepcopy(v) for k,v in context.items() if k!='sources'},
        'teachingRequirements':{'topic':task['inputs']['topic'],'audience':context['audience'],
            'minutes':context['lesson']['minutes'],'objectives':context['lesson']['objective']},
        'courseAgreements':{'glossary':context['glossary'],'visualTheme':context['visualTheme']},
        'previousContent':context['previousLessons'],'sourceMaterials':list(source_units_used.values()),
        'pages':pages,'targetSeconds':context['lesson']['minutes']*60,'acceptance':'pending_real_artifact_review'}
    write_json(request_path,request);write_json(result_path,result)
    return result


def recorded_joint_repair_value(directory,page_id,payload):
    """Recover real edit-program drafts only for identical complete inputs."""
    directory=Path(directory);page_name=f'page-{page_id:03d}'
    runs=[*(directory/page_name/'runs').glob('run-*'),
        *directory.parent.parent.glob('run-*/localized-repair/'+page_name+'/runs/run-*')]
    def stable(value):
        value=copy.deepcopy(value)
        if isinstance(value.get('context'),dict):
            claims=value['context'].get('relevantPriorClaims')
            if isinstance(claims,list):value['context']['relevantPriorClaims']=sorted(claims,key=lambda claim:claim['id'])
        return value
    expected=stable(payload)
    for run in sorted(set(runs),key=lambda path:path.stat().st_mtime_ns,reverse=True):
        source=run/'input.json'
        if not source.is_file():continue
        try:
            prompt=json.loads(source.read_text())['prompt'];previous=json.loads(prompt[prompt.index('\n{')+1:])
        except (ValueError,TypeError,KeyError):continue
        if stable(previous)!=expected:continue
        working_file=run.parent.parent/'actual-working-edit-program.json'
        if working_file.is_file():
            saved=json.loads(working_file.read_text())
            if stable(saved.get('input',{}))==expected:
                return saved['program'],working_file
        candidates=[*run.glob('attempt-*-candidate.json'),*run.glob('attempt-*/attempt-1.json')]
        combined={'replacements':[]};actual_sources=[]
        for source in sorted(candidates,key=lambda path:path.stat().st_mtime_ns):
            if source.parent.name.startswith('attempt-'):
                request=run/(source.parent.name+'-input.json')
                if request.is_file()and 'Repair ONLY incorrect fields of your actual previous JSON response' in json.loads(request.read_text())['prompt']:
                    continue
            value=json.loads(source.read_text())
            if isinstance(value,dict)and 'rawText'in value:
                from .gateway import extract_json
                try:value=extract_json(value['rawText'])
                except (ValueError,TypeError):continue
            if isinstance(value,dict)and isinstance(value.get('replacements'),list)and value['replacements']:
                try:combined=merge_page_edit_programs(combined,value,payload['actualPage'])
                except (ValueError,TypeError,KeyError):continue
                actual_sources.append(str(source))
        if combined['replacements']:
            record=directory/page_name/'restored-actual-combined-edit-program.json'
            write_json(record,{'input':payload,'program':combined,'actualResponseFiles':actual_sources,
                'method':'retain_actual_same_input_field_edits_later_explicit_edits_replace_same_field',
                'acceptance':'draft_only_independent_semantic_review_required'})
            return combined,record
    return None,None


def page_edit_program(value):
    """Resolve the explicit request-page anchor without changing edit values."""
    result=copy.deepcopy(value)
    edits=result.get('replacements')
    if not isinstance(edits,list):return result
    for edit in edits:
        if not isinstance(edit,dict):continue
        path=edit.get('path')
        if isinstance(path,list)and path and path[0]=='actualPage':edit['path']=path[1:]
    return result


def page_edit_schema(page):
    from .agent_request import _FIELD_PATH
    ids=[page['unitId'],*[record['id']for field in ('claims','visualObjects','sentences','actions')for record in page[field]]]
    return {'type':'object','required':['replacements'],'additionalProperties':False,'properties':{
        'replacements':{'type':'array','minItems':1,'items':{'type':'object','additionalProperties':False,
            'required':['path','targetId','beforeSource','after'],'properties':{
                'path':_FIELD_PATH,'targetId':{'type':'string','enum':ids},
                'beforeSource':{'const':'actualPage'},'after':{}}}}}}


def bind_page_edit_program(value,page):
    """Read exact originals from the supplied immutable page after ID matching."""
    result=page_edit_program(value)
    for edit in result.get('replacements',[]):
        if not isinstance(edit,dict)or 'beforeSource'not in edit:continue
        if edit['beforeSource']!='actualPage'or 'before'in edit or edit.get('operation','replace')!='replace':
            raise ValueError('原值引用必须明确指向actualPage，不能同时提供另一个原值或操作。')
        path=edit.get('path')
        if (not isinstance(path,list)or not path or any(not isinstance(key,(str,int))or isinstance(key,bool)
                or isinstance(key,int)and key<0 for key in path)):
            raise ValueError('页面原值引用需要实际字段路径。')
        current=page;owner=page['unitId']
        try:
            for key in path:
                if isinstance(current,dict)and current.get('id'):owner=current['id']
                current=current[key]
            if isinstance(current,dict)and current.get('id'):owner=current['id']
        except (KeyError,IndexError,TypeError)as error:
            raise ValueError('原值引用指向不存在的实际页面字段：'+str(path))from error
        if edit.get('targetId')!=owner:
            raise ValueError('修改目标编号与实际字段所属对象不一致：'+json.dumps({
                'path':path,'actualOwnerId':owner,'receivedTargetId':edit.get('targetId')},ensure_ascii=False))
        edit.pop('beforeSource');edit.pop('targetId');edit['before']=copy.deepcopy(current)
    return result


def merge_page_edit_programs(previous,current,page):
    """Keep actual earlier edits when a later reply only fixes another field."""
    from .agent_request import _apply_field_repairs
    current=bind_page_edit_program(current,page)
    _apply_field_repairs(page,current)
    edits={tuple(edit['path']):copy.deepcopy(edit)for edit in previous.get('replacements',[])}
    for edit in current['replacements']:
        path=tuple(edit['path'])
        for old in list(edits):
            if len(old)<len(path)and path[:len(old)]==old:
                raise ValueError('较早的实际修改已替换父字段，请返回该父字段的完整新值：'+str(list(old)))
            if old[:len(path)]==path:del edits[old]
        edits[path]=copy.deepcopy(edit)
    result={'replacements':list(edits.values())}
    _apply_field_repairs(page,result)
    return result


def require_complete_repaired_records(candidate,original):
    """Reject all explicitly emptied core fields before retaining an edit draft."""
    required={'sentences':('id','text','role','expectedVisualState'),
        'claims':('id','statement'),'visualObjects':('id','description'),
        'actions':('id','triggerText','operation','before','after','teachingPurpose')}
    defects=[]
    for name,fields in required.items():
        originals={record.get('id'):record for record in original.get(name,[])if isinstance(record,dict)}
        for index,record in enumerate(candidate.get(name,[])):
            if not isinstance(record,dict):continue
            prior=originals.get(record.get('id'),{})
            for field in fields:
                if field not in record and field not in prior:continue
                value=record.get(field)
                if value is None or isinstance(value,str)and not value.strip():
                    defects.append({'path':[name,index,field],'targetId':record.get('id'),
                        'actualProposedValue':value,'actualOriginalValue':prior.get(field)})
    if defects:raise ValueError('局部改稿不能保留空白的有效内容记录：'+json.dumps({'fields':defects,
        'correction':'一次修正全部缺项。原始有效句子与关联内容必须保留；删除套话时改写该句，不得清空相邻解释的正文、用途或画面说明。此次含空记录的提案未加入有效工作稿，可重新提交只含必要修改的完整程序。'},ensure_ascii=False))


def repair_joint_plan(joint, issues, gateway, directory):
    """Apply localized JSON edits, then validate all linked pages in order."""
    from .mooc_context import page_context
    from .agent_request import _apply_field_repairs
    context={**joint['courseContext'],'sources':joint['sourceMaterials']}
    revised=copy.deepcopy(joint);history=[];prior=[]
    for index,page in enumerate(revised['pages']):
        relevant=[i for i in issues if i.get('page')==page['page_id'] or not i.get('page')]
        if relevant:
            working={'replacements':[]};submitted=[]
            def validate(value):
                canonical=merge_page_edit_programs(working,value,page)if isinstance(value,dict)else value
                edits=canonical.get('replacements') if isinstance(canonical,dict) else None
                if not isinstance(edits,list) or not edits:raise ValueError('内容修订必须定位到实际字段。')
                candidate=_apply_field_repairs(page,canonical)
                require_complete_repaired_records(candidate,page)
                working.clear();working.update(copy.deepcopy(canonical));submitted.append(copy.deepcopy(value))
                write_json(page_directory/'actual-working-edit-program.json',{'input':payload,'program':canonical,
                    'actualSubmittedPrograms':submitted,'originalRecordedSource':str(seed_source)if seed_source else None,
                    'acceptance':'draft_only_structural_and_semantic_validation_pending'})
                outline={k:copy.deepcopy(candidate[k]) for k in ('page_id','unitId','title','purpose','concepts','visualKind','visualDescription','targetSeconds','materialQuery')}
                for key in ('page_id','unitId','concepts','visualKind','targetSeconds'):
                    if outline[key]!=page[key]:raise ValueError('内容修订不能改变页面编号、教学范围、展示方式或时间预算。')
                result=validate_joint_page(candidate,outline,context,joint['sourceMaterials'],prior)
                if canonical!=value:
                    write_json(page_directory/'normalized-edit-program.json',{
                        'originalProgram':value,'appliedProgram':canonical,
                        'normalization':'retain_actual_edits_resolve_page_anchor_bind_exact_original_later_addressed_fields_replace_previous_edits',
                        'originalRecordedSource':str(seed_source)if value==seed else None,
                        'acceptance':'structural_validation_only_independent_review_required'})
                return result
            payload={'actualPage':page,'specificIssues':relevant,
                'context':page_context(revised,page['page_id'],allow_unresolved=True),
                'currentActualSourceUnits':retrieve_units(revised['sourceMaterials'],page['materialQuery'],count=14)}
            seed,seed_source=recorded_joint_repair_value(directory,page['page_id'],payload)
            page_directory=Path(directory)/f'page-{page["page_id"]:03d}'
            corrected=checked_json(authoring_gateway(gateway),
                'Repair only the actual defects in this joint teaching unit. Return JSON '
                '{"replacements":[{"path":["sentences",0,"text"],"targetId":"exact actual sentence ID",'
                '"beforeSource":"actualPage","after":"corrected value"}]}. '
                'Preserve IDs, all unaffected teaching, source provenance, real lecture scope and the required teaching capacity. '
                'Replace an unnecessary filler sentence with a meaningful transition in its own actual text field. '
                'Do not blank that record or a neighboring valid explanation, role, visual state or source link. '
                'A proposal containing blank required record fields is rejected before it enters the working '
                'edit draft; after that failure return a complete necessary edit program without those invalid removals. '
                'Review comments may use shared source aliases such as S17. Read reviewReferenceResolution '
                'for their exact original sourceId, material spanId and quotation; never use the review alias '
                'as an original material paragraph ID. Several citations can jointly support different '
                'clauses. Ambiguous aliases may also denote current sentence IDs; use the actual reported '
                'record and full sentence ID, never infer a source citation from a bare sentence reference. '
                'Split a compound claim if needed while preserving its valid spoken explanation. '
                'Keep explicitly declared course-example assumptions distinct from textbook definitions. '
                'Correct every linked claim, sentence, value, object and action when a mathematical or conceptual value changes. '
                'When changing a spoken sentence, update every affected action triggerText with an exact contiguous '
                'phrase in the new sentence, retaining the corresponding actual sentence ID and teaching meaning. '
                'Return the field edits needed for this correction. Every path addresses the original actualPage. '
                'Paths may be relative to that page or start with the explicit actualPage request anchor; '
                'both identify the same page. Use beforeSource=actualPage and the actual targetId: the sentence, '
                'claim, object or action ID owning that field, or the unitId for a page-level field. '
                'The program checks that ID and reads the exact original value from the supplied page. '
                'Do not copy original prose into a before field; never include both before and beforeSource. '
                'Never return edits of an edit-program object, and never use a path starting with replacements. '
                'The program retains earlier actual edits when a retry only addresses another field. '
                'A later explicit edit of the same field replaces its earlier proposed value; omission does not '
                'discard earlier edits. To revert an unnecessary earlier edit, explicitly set its after value '
                'to the original field value. When a parent object or list was replaced, return its complete '
                'updated value instead of a conflicting child edit. Original values and types remain exact. '
                'Keep revised teaching prose in the current course language; original-language source quotations '
                'belong in sourceRefs rather than replacing the teaching explanation. '
                'Do not remove requirements, invent sources, repeat filler or mark reviews as approved. '
                'Visual-only layout issues may be fixed by precise visualDescription changes.\n'
                +json.dumps(payload,ensure_ascii=False),validate,page_directory,local_repair=False,
                initial_value=seed,initial_source=seed_source,response_schema=page_edit_schema(page),max_output_tokens=8000)
            write_json(page_directory/'actual-repaired-page.json',corrected)
            revised['pages'][index]=corrected;history.append({'page':page['page_id'],'before':page,'after':corrected,'issues':relevant})
        prior.extend(c['id'] for c in revised['pages'][index]['claims'])
    revised['contentRevision']=joint.get('contentRevision',0)+1
    write_json(Path(directory)/'localized-content-changes.json',history)
    write_json(Path(directory)/'joint-plan.json',revised)
    return revised


def repair_joint_duration(joint,timeline,gateway,directory):
    """Revise teaching capacity from actual audio, keeping the voice unchanged."""
    context={**joint['courseContext'],'sources':joint['sourceMaterials']}
    actual={p['page_id']:p for p in timeline['pages']};revised=copy.deepcopy(joint);prior=[]
    for index,page in enumerate(revised['pages']):
        measured=actual[page['page_id']];seconds=float(measured['duration'])
        rate=len(page['script_text'])/seconds
        outline={k:copy.deepcopy(page[k]) for k in ('page_id','unitId','title','purpose','concepts','visualKind','visualDescription','targetSeconds','materialQuery')}
        outline['measuredCharacterRate']=rate
        def validate(value):return validate_joint_page(value,outline,context,joint['sourceMaterials'],prior)
        value=checked_json(authoring_gateway(gateway),
            'Revise this complete teaching unit using the MEASURED duration of its real synthesized speech. '
            'Return the full current-page JSON with the same claim/object/sentence/action schema and all linked references. '
            'The same real voice and normal speaking rate will be used again. Adjust substantive explanation capacity '
            'to the target page duration using measured characters per second. Add source-supported explanation, '
            'worked reasoning or useful understanding checks if short; remove repetition or redistribute unnecessary '
            'detail if long. Preserve objective coverage, source conditions, numerical correctness and visual correspondence. '
            'Do not add silence, filler, repeated sentences or change playback speed to satisfy duration. '
            'Preserve this page ID and the full lecture scope. All content will be independently reviewed again.\n'
            +json.dumps({'page':page,'actualAudioSeconds':seconds,'actualCharacterRate':rate,
                'targetSeconds':page['targetSeconds'],'targetCharacters':round(rate*page['targetSeconds']),
                'sources':retrieve_units(joint['sourceMaterials'],page['materialQuery'],count=14),
                'priorClaimIds':prior},ensure_ascii=False),validate,
            Path(directory)/f'page-{page["page_id"]:03d}',max_output_tokens=12000)
        revised['pages'][index]=value;prior.extend(c['id'] for c in value['claims'])
    revised['contentRevision']=joint.get('contentRevision',0)+1
    write_json(Path(directory)/'joint-plan.json',revised)
    return revised
