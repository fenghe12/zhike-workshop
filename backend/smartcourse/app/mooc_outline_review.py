"""Review the actual lecture sequence before writing its individual units."""

from .authoring_gateway import authoring_gateway
import copy
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from .agent_request import checked_json
from .mooc_manim import write_json


def inspect_outline_calculation(statement):
    from .mooc_math import inspect_math_statement, symbolic_expression
    checked = inspect_math_statement(statement)
    if not checked['passed']:
        difference = (symbolic_expression(statement['left'], statement.get('bindings'), statement.get('assumptions'))
                      - symbolic_expression(statement['right'], statement.get('bindings'), statement.get('assumptions')))
        if getattr(difference, 'free_symbols', set()):
            raise ValueError('数学审阅缺少实际变量条件，不能据此声称教学内容错误：'
                             + json.dumps(statement, ensure_ascii=False)
                             + '。只检查当前实际原文中的数值或等式；不要检查尚未实施的修订建议。'
                             '若实际原文已给出变量值，使用 bindings 返回这些实际值；'
                             '若没有对应数值等式，删除这条不适用的 mathematicalChecks，保留其余真实问题。')
    return checked


def locate_field_fragment(text,fragment):
    offset=text.find(fragment)
    if offset>=0:return {'start':offset,'end':offset+len(fragment),'quote':text[offset:offset+len(fragment)]}
    punctuation=str.maketrans({'“':'"','”':'"','‘':'"','’':'"',"'":'"','（':'(', '）':')','，':',','：':':','；':';','。':'.','！':'!','？':'?'})
    def normalized(value):
        chars=[];positions=[];space=False
        for index,char in enumerate(value):
            if char.isspace():
                if not space:chars.append(' ');positions.append(index)
                space=True
            else:chars.append(char.translate(punctuation));positions.append(index);space=False
        return ''.join(chars),positions
    actual,positions=normalized(text);expected,_=normalized(fragment);expected=expected.strip();offset=actual.find(expected)
    if offset<0 or not expected:return None
    start,end=positions[offset],positions[offset+len(expected)-1]+1
    return {'start':start,'end':end,'quote':text[start:end],'matchMethod':'same_actual_words_with_quote_punctuation_mapping'}


def validate_outline_issue_sources(issue,outline,lesson):
    references=issue.get('sourceQuotes')
    if not isinstance(references,list)or not references:
        raise ValueError('教学审阅问题需要 sourceQuotes 定位实际单元字段及原文。')
    pages={page['page_id']:page for page in outline}
    for ref in references:
        source=lesson if ref.get('page')==0 else pages.get(ref.get('page'))
        field=ref.get('field');quote=ref.get('quote')
        if not source or field not in source:raise ValueError('审阅问题的原文位置无效。')
        text=source[field]if isinstance(source[field],str)else json.dumps(source[field],ensure_ascii=False)
        if quote is None:
            ref.update(quote=text,matchMethod='program_selected_complete_actual_field');continue
        if not isinstance(quote,str)or not quote.strip():raise ValueError('审阅原文片段为空。')
        pieces=[piece.strip()for piece in re.split(r'\.{3,}|…+',quote)if piece.strip()]
        fragments=[]
        for piece in pieces:
            located=locate_field_fragment(text,piece)
            if located is None:raise ValueError('审阅引用了该实际字段中不存在的内容：'+json.dumps(ref,ensure_ascii=False))
            fragments.append(located)
        if not fragments:raise ValueError('审阅没有可定位的真实原文片段。')
        ref['actualFieldFragments']=sorted(fragments,key=lambda row:row['start'])
        ref['matchMethod']='actual_field_fragments_with_original_positions'
    pair=issue.get('duplicatePair')
    if re.search(r'word.for.word|逐字相同|(?:identical|exact same).{0,60}visual descriptions?',str(issue.get('message','')),re.I)and(not pair or pair.get('relation')!='identical_visual_description'):
        raise ValueError('声称实际视觉描述完全相同的审阅意见，必须提供 duplicatePair 的两个真实单元编号与 relation=identical_visual_description，供程序逐项验证。')
    if pair and pair.get('relation')=='identical_visual_description':
        first=pages.get(pair.get('firstPage'));second=pages.get(pair.get('secondPage'))
        if not first or not second or first['visualDescription']!=second['visualDescription']:
            raise ValueError('实际视觉描述不同，不能声称逐字相同。需根据实际学习任务重新审阅：'
                             +json.dumps({'firstActualUnit':first,'secondActualUnit':second},ensure_ascii=False))


def active_external_outline_review(record,outline,lesson):
    if not record or record.get('lecture')!=lesson:return None
    issues=[]
    for issue in record.get('issues',[]):
        quotes=[]
        for ref in issue.get('sourceQuotes',[]):
            field=ref.get('field');quote=ref.get('quote','')
            if ref.get('page')==0:
                value=lesson.get(field)
                if isinstance(value,str)and quote and quote in value:quotes.append(copy.deepcopy(ref))
                else:break
            else:
                matches=[page for page in outline if isinstance(page.get(field),str)and quote and quote in page[field]]
                if len(matches)!=1:break
                quotes.append({**ref,'page':matches[0]['page_id']})
        else:
            if quotes:issues.append({**copy.deepcopy(issue),'sourceQuotes':quotes,
                'pages':sorted({ref['page']for ref in quotes if ref['page']})})
    if not issues:return None
    return {'reviewer':record.get('reviewer'),'scope':'independent_agent_observations_matched_to_current_actual_fields',
            'issues':issues,'acceptance':'pending_actual_revision_and_new_independent_review'}


def recorded_outline_response(directory,payload,kind):
    for folder in sorted(Path(directory).glob('runs/run-*/version-*/'+kind),key=lambda p:p.stat().st_mtime_ns,reverse=True):
        for run in sorted((folder/'runs').glob('run-*'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
            file=run/'input.json'
            try:
                prompt=json.loads(file.read_text())['prompt'];previous=json.loads(prompt[prompt.index('\n{')+1:])
            except (OSError,ValueError,KeyError):continue
            if previous!=payload:continue
            for candidate in sorted(run.glob('attempt-*-candidate.json'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
                try:value=json.loads(candidate.read_text())
                except (OSError,ValueError):continue
                if isinstance(value,dict):return value,candidate
    return None,None


def teaching_field_changes(edit,page):
    changes=copy.deepcopy(edit['changes'])
    for derived in ('page_id','unitId','modelProposedSeconds','budgetAllocation'):
        if derived in changes:
            if changes[derived]!=page.get(derived):
                raise ValueError('程序计算的字段不能在 changes 中改变：'+derived+'。顺序通过 newOrder 指定，时间说明由程序保留。')
            changes.pop(derived)
    allowed={'title','purpose','concepts','supportingConcepts','visualKind','visualDescription','targetSeconds','materialQuery'}
    if not set(changes)<=allowed:
        raise ValueError('大纲修订包含未定义字段：'+str(sorted(set(changes)-allowed))+'。允许字段：'+str(sorted(allowed)))
    return changes


def apply_outline_revision(outline,value,context,validate_outline,requested_pages=None):
    if not isinstance(value,dict)or not isinstance(value.get('pageEdits'),list):raise ValueError('大纲修订须返回实际字段修改。')
    lookup={page['page_id']:copy.deepcopy(page)for page in outline}
    for edit in value['pageEdits']:
        if edit.get('page')not in lookup or not isinstance(edit.get('changes'),dict):raise ValueError('大纲修订页码或字段无效。')
        lookup[edit['page']].update(teaching_field_changes(edit,lookup[edit['page']]))
    order=value.get('newOrder',[page['page_id']for page in outline])
    if (not isinstance(order,list)or any(isinstance(pid,bool)or not isinstance(pid,int)for pid in order)
            or len(order)!=len(set(order))or not set(order)<=set(lookup)):
        raise ValueError('教学顺序必须使用不重复的实际单元编号。')
    removed=set(lookup)-set(order)
    if removed and requested_pages is not None:raise ValueError('已指定课件页数，需要重写重复单元，不能删除页面。')
    merges=[]
    for pid in sorted(removed):
        original=lookup[pid]
        targets=[other for other in order if original['visualDescription']in lookup[other]['visualDescription']
                 and (original['visualKind']!='manim'or lookup[other]['visualKind']=='manim')]
        if len(targets)!=1:
            raise ValueError('第 '+str(pid)+' 单元的全部视觉教学步骤尚未在唯一保留单元中完整保留；不能删除其知识或动画。需合并全部实际内容或重写为不同的有效教学任务。')
        target=lookup[targets[0]]
        for field in ('concepts','supportingConcepts'):
            target[field]=list(dict.fromkeys(target.get(field,[])+original.get(field,[])))
        merges.append({'sourcePage':pid,'originalTeaching':original,'targetOriginalPage':targets[0],
                       'targetPage':order.index(targets[0])+1,
                       'method':'all_original_visual_steps_retained_verbatim_and_concepts_transferred_pending_independent_review'})
    pages=[lookup[pid]for pid in order]
    for number,page in enumerate(pages,1):page['page_id']=number
    revised=validate_outline({'pages':pages},context,requested_pages)
    return revised,merges,order


def remap_merged_teaching(previous,new,order):
    result=copy.deepcopy(previous);redirect={row['sourcePage']:row['targetOriginalPage']for row in new}
    for row in result:
        target=row['targetPage']
        while target in redirect:target=redirect[target]
        row['targetPage']=order.index(target)+1
    return result+copy.deepcopy(new)


def recover_pending_outline_revision(directory,outline,context,validate_outline,requested_pages):
    folders=sorted(Path(directory).glob('runs/run-*/version-*/localized-repair'),key=lambda p:p.stat().st_mtime_ns,reverse=True)
    for folder in folders:
        for run in sorted((folder/'runs').glob('run-*'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
            try:
                prompt=json.loads((run/'input.json').read_text())['prompt'];payload=json.loads(prompt[prompt.index('\n{')+1:])
            except (OSError,ValueError,KeyError):continue
            if payload.get('actualOutline')!=outline or payload.get('lecture')!=context['lesson']:continue
            for path in sorted(run.glob('attempt-*-candidate.json'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
                try:revised,merges,order=apply_outline_revision(outline,json.loads(path.read_text()),context,validate_outline,requested_pages)
                except (OSError,ValueError,KeyError,TypeError):continue
                if revised!=outline:return revised,merges,order,path,payload.get('actualIndependentIssues',[])
    return None


def merge_reviewed_exact_duplicates(directory,outline,context,validate_outline,requested_pages):
    if requested_pages is not None:return None
    for path in sorted(Path(directory).glob('runs/run-*/version-*/review.json'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
        input_file=path.parent/'actual-input.json'
        if not input_file.is_file():continue
        actual=json.loads(input_file.read_text());review=json.loads(path.read_text())
        if actual.get('outline')!=outline or actual.get('lecture')!=context['lesson']:continue
        flagged=set()
        for issue in review.get('issues',[]):
            message=str(issue.get('message','')).casefold()
            if any(term in message for term in ('redundant unit','redundancy','repeats the exact','duplicate unit','重复')):
                flagged.update(issue.get('pages',[]))
        lookup={page['page_id']:page for page in outline};removed=set()
        for source in reversed(outline):
            pid=source['page_id']
            targets=[target for target in outline if target['page_id']<pid and
                     source['visualDescription']==target['visualDescription']and
                     (pid in flagged or target['page_id']in flagged)and
                     (source['visualKind']!='manim'or target['visualKind']=='manim')]
            if targets:removed.add(pid)
        if not removed:return None
        order=[page['page_id']for page in outline if page['page_id']not in removed]
        try:revised,merges,order=apply_outline_revision(outline,{'pageEdits':[],'newOrder':order},context,validate_outline,None)
        except ValueError:return None
        return revised,merges,order,path,review['issues']
    return None


def review_outline_sequence(outline,context,gateway,directory,validate_outline,requested_pages=None):
    from .mooc_joint_plan import MATHEMATICAL_VISUAL_POLICY
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    accepted=directory/'accepted-review.json'
    history=[];history_file=directory/'outline-repair-history.json';merged=[]
    merged_file=directory/'merged-teaching.json'
    original_input=directory.parent/'joint-outline-input.json'
    if history_file.is_file()and original_input.is_file():
        previous_history=json.loads(history_file.read_text())
        if previous_history and outline in (previous_history[0]['before'],previous_history[-1]['after']) and json.loads(original_input.read_text()).get('context')==context:
            outline=validate_outline({'pages':previous_history[-1]['after']},context)
            history=previous_history
            if merged_file.is_file():merged=json.loads(merged_file.read_text())
            write_json(directory/'restored-actual-outline.json',{'source':str(history_file),
                'actualPreviouslyRevisedOutline':outline,'acceptance':'pending_new_independent_sequence_review'})
    if original_input.is_file()and json.loads(original_input.read_text()).get('context')==context:
        pending=merge_reviewed_exact_duplicates(directory,outline,context,validate_outline,requested_pages)
        if pending is None:pending=recover_pending_outline_revision(directory,outline,context,validate_outline,requested_pages)
        if pending:
            revised,new_merges,order,path,issues=pending
            merged=remap_merged_teaching(merged,new_merges,order)
            history.append({'version':len(history)+1,'actualIssues':issues,'before':outline,'after':revised,
                'sourceActualResponse':str(path),'acceptance':'pending_new_independent_sequence_and_merged_teaching_review'})
            write_json(history_file,history);write_json(merged_file,merged);outline=revised
    external_path=directory/'external-actual-content-review.json'
    external_identity=active_external_outline_review(json.loads(external_path.read_text())if external_path.is_file()else None,outline,context['lesson'])
    identity={'protocolVersion':5,'outline':outline,'context':context,'mergedTeaching':merged,
              'visualToolPolicy':MATHEMATICAL_VISUAL_POLICY,
              'requestedPages':requested_pages,'externalActualReview':external_identity}
    if accepted.is_file():
        saved=json.loads(accepted.read_text())
        if saved.get('input')==identity and not saved['review']['issues']:return outline
    run=directory/'runs'/f'run-{len(list((directory/"runs").glob("run-*")))+1:03d}'
    run.mkdir(parents=True)
    for attempt in range(4):
        folder=run/f'version-{attempt+1:02d}';folder.mkdir()
        external_file=directory/'external-actual-content-review.json'
        external=active_external_outline_review(json.loads(external_file.read_text())if external_file.is_file()else None,outline,context['lesson'])
        actual={'reviewProtocolVersion':5,'outline':outline,'lecture':context['lesson'],'mergedTeachingToKeep':merged,
                'visualToolPolicy':MATHEMATICAL_VISUAL_POLICY,
                'entryKnowledge':context.get('prerequisites',[]),'actualPreviousLectures':context['previousLessons'],
                'reservedFutureConcepts':context.get('reservedFutureConcepts',[]),'additionalIndependentActualReview':external}
        write_json(folder/'actual-input.json',actual)
        required_pages=[page['page_id']for page in outline]
        required_criteria=['lecture_goal_coverage','within_lecture_prerequisites','distinct_substantive_units','case_and_scope']
        if merged:required_criteria.append('merged_teaching_preserved')
        schema_options={}
        if urlparse(getattr(gateway.settings,'gateway_url','')).hostname in {'127.0.0.1','localhost','::1'}:
            schema_options['response_schema']={'type':'object','required':['reviewedPages','checkedCriteria','issues'],
                'additionalProperties':False,'properties':{'reviewedPages':{'const':required_pages},
                'checkedCriteria':{'const':required_criteria},'issues':{'type':'array','items':{'type':'object',
                    'required':['pages','message','correction'],'properties':{
                        'pages':{'type':'array','items':{'type':'integer','enum':required_pages}},
                        'message':{'type':'string'},'correction':{'type':'string'}}}}}}
            quote_schema={'type':'object','required':['page','field'],'additionalProperties':False,'properties':{
                'page':{'type':'integer','enum':[0,*required_pages]},
                'field':{'type':'string','enum':['purpose','visualDescription','title','objective','requirements','examples','concepts','supportingConcepts']}}}
            issue_schema=schema_options['response_schema']['properties']['issues']['items']
            issue_schema['required'].append('sourceQuotes')
            issue_schema['properties']['sourceQuotes']={'type':'array','minItems':1,'items':quote_schema}
            schema_options['response_schema']['required'].append('mathematicalChecks')
            schema_options['response_schema']['properties']['mathematicalChecks']={'type':'array','items':{
                'type':'object','required':['id','page','left','right','sourceQuotes'],'properties':{
                    'id':{'type':'string'},'page':{'type':'integer','enum':required_pages},
                    'left':{'type':'string'},'right':{'type':'string'},
                    'bindings':{'type':'object','additionalProperties':{'anyOf':[{'type':'string'},{'type':'number'}]}},
                    'sourceQuotes':{'type':'array','minItems':1,'items':quote_schema}}}}
        def validate(value):
            pages={page['page_id']for page in outline}
            if not isinstance(value,dict) or set(value.get('reviewedPages',[]))!=pages:
                raise ValueError('教学顺序审阅须读取当前整讲全部实际单元，reviewedPages 必须完整返回实际编号：'+str(required_pages))
            if set(value.get('checkedCriteria',[]))!=set(required_criteria):
                raise ValueError('教学顺序审阅须覆盖整讲目标、讲内前置、解释容量及案例范围。')
            issues=value.get('issues')
            if not isinstance(issues,list):raise ValueError('教学顺序审阅需要具体问题清单。')
            for issue in issues:
                if not set(issue.get('pages',[]))<=pages or not issue.get('message') or not issue.get('correction'):
                    raise ValueError('大纲问题需要实际单元位置、具体问题和可执行修订要求。')
                validate_outline_issue_sources(issue,outline,context['lesson'])
            mathematical=[]
            from .mooc_math import symbolic_expression
            for math_index,statement in enumerate(value.get('mathematicalChecks',[])):
                validate_outline_issue_sources(statement,outline,context['lesson'])
                for field in ('left','right'):
                    try:symbolic_expression(statement[field],statement.get('bindings'),statement.get('assumptions'))
                    except (ValueError,TypeError)as error:
                        raise ValueError('实际数学检查字段需要修订：'+json.dumps({'path':['mathematicalChecks',math_index,field],
                            'before':statement[field],'problem':str(error),
                            'correction':'只将这个实际路径的值修订为纯数学表达式或数值，去掉其中的英文说明和单位文字。保留其他正确字段。'},ensure_ascii=False))from error
                checked=inspect_outline_calculation(statement);mathematical.append(checked)
                if not checked['passed']:issues.append({'pages':[statement['page']],
                    'message':'实际教学计划的数值关系不成立：'+str(checked),
                    'correction':'修订矛盾数值或假设，保留当前讲次知识范围。','sourceQuotes':statement['sourceQuotes']})
            if external:
                for issue in external.get('issues',[]):
                    validate_outline_issue_sources(issue,outline,context['lesson'])
                    if issue not in issues:issues.append(copy.deepcopy(issue))
            return {**value,'issues':issues,'independentMathematicalChecks':mathematical,'additionalIndependentReview':external}
        seed,seed_source=recorded_outline_response(directory,actual,'independent-review')
        review=checked_json(gateway,
            'Independently review this ACTUAL complete-lecture outline before any unit narration or PPT generation. '
            'Return JSON {"reviewedPages":'+json.dumps(required_pages)+',"checkedCriteria":'+json.dumps(required_criteria)+',"issues":[{"pages":[1],"message":"specific actual defect",'
            '"correction":"localized correction preserving the full lecture",'
            '"sourceQuotes":[{"page":1,"field":"visualDescription"}]}],'
            '"mathematicalChecks":[{"id":"actual calculation","page":1,"left":"pure mathematical expression",'
            '"right":"claimed value","sourceQuotes":[]}]}. '
            'Check the WHOLE lecture objective, every introduced/used concept and every named case across ALL units together. '
            'Individual introductory or example units need not repeat all whole-lecture goals. '
            'Evaluate an OUTLINE as a plan, not as an already generated final script: an explicit unit purpose to define '
            'a concept counts as a planned explanation, whose actual adequacy is checked later on real text and media. '
            'A comparison of two concepts must follow the first explanation of both. An understanding question may '
            'legitimately test just one concept and needs only the concepts it actually uses. Determine before/after '
            'from the supplied ordered units, not an older numbering or an imagined dependency. '
            'Check actual titles, purposes and visual plans for this. '
            'Report an actual contradiction or omitted required teaching step, not a speculative risk or personal layout preference. '
            'A concrete illustrative input/output pair does not teach its hidden coefficients; numeric examples and an intuitive '
            'line are allowed when the requirements allow intuitive linear relationships. Two input vectors that differ in another '
            'feature need not have the same prediction. A model prediction and an observed label may differ without a contradiction. '
            'Do not assume a house-price function of area alone when rooms are also an input. A qualitative case comparison and '
            'a concrete worked case can coexist. If claiming a numeric contradiction, identify the actual stated assumptions and '
            'supply the incompatible calculation in mathematicalChecks; do not infer an unstated truth function. '
            'mathematicalChecks concerns ONLY equations or numerical relationships in the CURRENT outline, never proposed '
            'corrections. Return [] when no actual calculation needs checking. Bind symbols to values actually given in '
            'the cited current field using bindings; an unbound y-yhat does not contradict a numeric difference. '
            'Definitions distributed over units do not require an extra summary page; request synthesis only if the existing '
            'model mapping and case comparisons actually fail to connect the symbols. Do not remove substantive examples to '
            'avoid an imagined contradiction. All actual content, source support and final media are still reviewed separately. '
            'Check that units contain distinct substantive explanations for the full normal-speed lecture, '
            'without repeated introductions, missing foundational scope, future-topic explanations or filler. '
            'Reusing the same case for a definition, a new worked reasoning step, an application and a question with '
            'its answer is legitimate when those teach different things. Report repetition only when the actual '
            'reasoning or answer is repeated without a distinct learning task; a shared case name alone is not a defect. '
            'Reusing a case for a definition, worked reasoning, counterexample or a question WITH its answer is legitimate. '
            'Report redundancy only when the SAME reasoning/answer is repeated with no distinct learning task; sharing '
            'the same house-price or digit example alone is not redundancy. Check actual numeric page order: a unit '
            'numbered 8 follows unit 6. Do not report a prerequisite violation that your own observation says is absent. '
            'Do not reject valid supporting concepts merely because they are not one of the canonical main concepts. '
            'First check every numerical example and stated coefficient by actual arithmetic, and check that a '
            'future concept is not being taught under a renamed coefficient or contribution. Provide independently '
            'computable mathematicalChecks for actual calculations, not unrelated easy arithmetic. '
            'left and right must contain ONLY Python-style pure mathematical expressions or numbers, such as '
            'Abs(y-yhat) with explicit bindings. Put prose, units and explanations in a separate rationale field, '
            'never after a numeric value in left/right. Do not introduce a new teaching formula merely to create a check. '
            'Every defect must quote its real page field verbatim. Comparisons must quote BOTH actual units. '
            'For sourceQuotes return ONLY page and field, never retype quotations. The program copies the COMPLETE '
            'actual field as the original source. All claims and comparisons are checked against that real content. '
            'Never claim descriptions are word-for-word identical when their actual fields differ; for that claim '
            'add duplicatePair {firstPage,secondPage,relation:"identical_visual_description"} for program verification. '
            'Verify additionalIndependentActualReview against the CURRENT actual input; it contains unresolved '
            'observations, never an approval. Do not repeat an earlier location error instead of reading actual fields. '
            'For EVERY mergedTeachingToKeep record, verify that the current target page still plans all original '
            'learning outcomes, case data and visual reasoning. Exact visual retention is only a structural check; '
            'report any missing teaching as an unresolved merged_teaching_preserved defect. '
            'Check static/dynamic consistency: static pages have no time-dependent reveal or changing geometry. '
            'If an answer must appear later, use Manim or plan a genuinely static question-and-answer layout. '
            'Keep all actual valid cases and teaching requirements. Do not claim actual content or media passed.\n'
            +json.dumps(actual,ensure_ascii=False),validate,folder/'independent-review',
            initial_value=seed,initial_source=seed_source,local_repair=True,max_output_tokens=4000,**schema_options)
        write_json(folder/'review.json',review)
        if not review['issues']:
            write_json(accepted,{'input':{'protocolVersion':4,'outline':outline,'context':context,'mergedTeaching':merged,
                'requestedPages':requested_pages,'externalActualReview':external},'review':review})
            return outline
        if attempt==3:raise ValueError('整讲目标或讲内教学顺序经过修订仍未通过，不能生成逐页内容。')
        def repaired(value):
            revised,new_merges,order=apply_outline_revision(outline,value,context,validate_outline,requested_pages)
            revised_metadata.clear();revised_metadata.update(merges=new_merges,order=order)
            return revised
        revised_metadata={}
        repair_input={'actualOutline':outline,'actualIndependentIssues':review['issues'],'lecture':context['lesson']}
        seed,seed_source=recorded_outline_response(directory,repair_input,'localized-repair')
        revised=checked_json(authoring_gateway(gateway),
            'Repair ONLY the independently identified defects in this actual full-lecture outline. '
            'Return JSON {"pageEdits":[{"page":1,"changes":{"purpose":"specific corrected teaching purpose"}}],'
            '"newOrder":[1,2,3]}. newOrder contains the retained actual page IDs once, in corrected teaching order. '
            'Move prerequisites before their comparison/questions when needed. Preserve all valid teaching, named cases, '
            'A duplicate page can be merged ONLY when its ENTIRE original visualDescription is retained verbatim '
            'inside ONE surviving page; transfer all its teaching and examples, do not omit knowledge or animation. '
            'The program preserves its concepts and requires a new independent merged-teaching review. Otherwise '
            'rewrite the redundant unit into a distinct current-scope reasoning step, application or question WITH its answer. '
            'actual static/Manim explanations and the full duration. Correct every linked title, purpose, concept, '
            'visual description and retrieval query when a scope change affects them. Do not substitute later topics, '
            'omit a goal or use renaming to avoid a defect. The result receives a new independent sequence review.\n'
            +json.dumps(repair_input,ensure_ascii=False),
            repaired,folder/'localized-repair',local_repair=True,initial_value=seed,initial_source=seed_source,max_output_tokens=3600)
        history.append({'version':len(history)+1,'actualIssues':review['issues'],'before':outline,'after':revised})
        merged=remap_merged_teaching(merged,revised_metadata['merges'],revised_metadata['order'])
        write_json(merged_file,merged)
        write_json(directory/'outline-repair-history.json',history);outline=revised
    raise ValueError('教学顺序尚未通过独立检查。')
