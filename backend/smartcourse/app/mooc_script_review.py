"""Independent source, sequence and spoken-content review before annotation."""

from .authoring_gateway import authoring_gateway
import copy
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from .agent_request import checked_json
from .mooc_manim import write_json

CRITERIA={'source_scope','current_unit_coverage','prerequisites','within_lecture_continuity','spoken_language','substantive_explanation'}
CRITERION_MEANINGS={
    'source_scope':'Scientific validity and actual source support of EVERY assertion and qualifier; parent fields, subfields and selected task examples must not be confused. Do not substitute a pacing comment for factual verification.',
    'current_unit_coverage':'This unit actually explains its planned purpose and case steps, leaving detailed topics assigned to later units in those units.',
    'prerequisites':'Only actual prior lecture content or declared entry knowledge is assumed; same-lecture units are not fictitious previous lectures.',
    'within_lecture_continuity':'Use actual preceding units, avoid repeated welcomes or repeating the whole lecture summary, and provide a meaningful next step.',
    'spoken_language':'Ready-to-teach natural speech, with no JSON/program fragments, production commentary, anthropomorphic phrasing or filler announcements.',
    'substantive_explanation':'Explain why and how with source-supported reasoning, declared numerical assumptions and useful case answers; character count alone is not sufficient.'}


def locate_review_fragments(script,quote):
    from .mooc_sources import locate_source_quote
    if not quote:return []
    pieces=[piece.strip()for piece in re.split(r'\.{3,}|…+',quote)if piece.strip()]
    if not pieces:raise ValueError('审阅引文只有省略号，不能定位实际正文。')
    cursor=0;result=[]
    for piece in pieces:
        located=locate_source_quote(script[cursor:],piece)
        if located is None:raise ValueError('讲稿审阅引用了实际正文中不存在的原句片段：'+piece)
        start=cursor+located['startOffset'];end=cursor+located['endOffset']
        result.append({'start':start,'end':end,'quote':script[start:end]});cursor=end
    return result


def check_spoken_unit_language(text,request):
    if not isinstance(text,str):raise ValueError('口述正文必须是实际讲解文字。')
    issues=[]
    if any(token in text for token in ('{','}',r'\"')):
        issues.append('口述正文混入程序或 JSON 输出字符，需要改为可直接朗读的完整讲解，不能用输出字符满足字数。')
    if re.search(r'[\u3400-\u9fff]',text)and not re.search(r'[。！？!?][”’」』）\"]*$',text.strip()):
        issues.append('实际讲稿在未完成的句子中结束，须完整解释并正常结束句子，不能在字数上限处截断。')
    if not request['courseContext']['previousLessons'] and re.search(r'上一(?:讲|课)|上节课|前一讲',text):
        issues.append('本讲没有前置讲次，不能声称上一讲已讲过某内容。同一讲中的前面单元须根据 precedingActualUnits 正确承接。')
    for previous in request.get('withinLecturePosition',{}).get('precedingActualUnits',[]):
        earlier=previous.get('script_text','')
        if earlier and re.sub(r'\s+','',text)==re.sub(r'\s+','',earlier):
            issues.append('当前单元完整正文与同一讲第'+str(previous.get('page'))+'单元实际正文完全重复。'
                '必须解释当前单元的实际教学目的：'+str(request.get('currentPage',{}).get('purpose',''))+
                '。不能将前一单元正文作为修订后的新内容。')
    if issues:raise ValueError('；'.join(issues))


def unit_review_contract(request):
    current=request['currentPage']
    return {'unitId':current['unitId'],'title':current['title'],'purpose':current['purpose'],
        'supportingExplanationTopics':current.get('supportingConcepts',[]),'currentConcepts':current['concepts'],
        'wholeLectureGoalsAreDistributedAcrossUnits':True,
        'laterUnitsNotRequiredInThisUnit':request['withinLecturePosition']['subsequentUnits']}


def validate_unit_review_scope(value,contract):
    if value.get('reviewedUnitId')!=contract['unitId'] or value.get('reviewedUnitPurpose')!=contract['purpose']:
        raise ValueError('审阅须先原样返回本单元编号与教学目的。整讲目标分配在不同单元，不能要求本单元重复完成后续单元目标。实际本单元：'
                         +json.dumps(contract,ensure_ascii=False))
    for row_index,row in enumerate(value.get('assessments',[])):
        if row.get('criterion')not in {'current_unit_coverage','substantive_explanation'}:continue
        for defect_index,defect in enumerate(row.get('defects',[])):
            quote=defect.get('requiredPurposeQuote')
            if quote is None:
                defect['requiredPurposeQuote']=contract['purpose']
                defect['purposeQuoteResolution']='program_copied_current_purpose_after_exact_reviewed_unit_id_and_purpose_match'
                continue
            if not isinstance(quote,str) or not quote.strip() or quote not in contract['purpose']:
                raise ValueError('单元问题须定位当前实际教学目的；只修订以下记录字段，不改写原问题或其他检查项：'
                    +json.dumps({'path':['assessments',row_index,'defects',defect_index,'requiredPurposeQuote'],
                        'beforePresent':'requiredPurposeQuote'in defect,'before':quote,
                        'requiredActualValue':contract['purpose'],
                        'correction':'原字段不存在时用 operation=add、beforePresent=false；原字段存在时替换其实际原值。'},ensure_ascii=False))


def active_spoken_observations(record,request,script):
    if not record or record.get('reviewedUnitId')!=request['currentPage']['unitId']:
        return None
    if record.get('reviewer',{}).get('kind')!='independent_agent':
        raise ValueError('额外讲稿审阅须明确记录独立审阅 agent，不能代替实际人工验收。')
    issues=[]
    for issue in record.get('issues',[]):
        if issue.get('criterion')not in CRITERIA or not all(issue.get(key)for key in ('quote','location','message','correction')):
            raise ValueError('额外讲稿审阅须明确检查项、实际原句、位置、问题和修订要求。')
        if issue['criterion']in {'current_unit_coverage','substantive_explanation'}:
            required=issue.get('requiredPurposeQuote')
            if not isinstance(required,str)or not required or required not in request['currentPage']['purpose']:
                raise ValueError('额外讲稿覆盖或解释问题须对应本单元实际教学目的。')
        try:fragments=locate_review_fragments(script,issue['quote'])
        except ValueError:continue
        issues.append({**copy.deepcopy(issue),'actualQuoteFragments':fragments})
    if not issues:return None
    return {'reviewer':record['reviewer'],'issues':issues,
        'scope':'independent_agent_observations_located_in_current_actual_spoken_text',
        'humanAcceptance':'not_performed'}


def historical_spoken_review(path,unit_id):
    path=Path(path)
    value=json.loads(path.read_text())if path.is_file()else None
    if value and value.get('reviewedUnitId')!=unit_id:value=None
    if value and(value.get('reviewer',{}).get('kind')!='independent_agent'or not isinstance(value.get('issues'),list)):
        raise ValueError('历史意见需要明确的独立审阅者和实际问题清单。')
    repair_path=path.with_name('actual-script-repair-history.json')
    repairs=json.loads(repair_path.read_text())if repair_path.is_file()else[]
    validated=[{'version':row.get('version'),'issues':copy.deepcopy(row['issues']),'sourceFile':str(repair_path)}
        for row in repairs if row.get('issues')and isinstance(row.get('before'),str)and isinstance(row.get('after'),str)]
    if not value and not validated:return None
    if value is None:value={'reviewedUnitId':unit_id,'reviewer':{'kind':'independent_agent',
        'name':'Stored actual independent text-review history'},'issues':[]}
    if validated:value['validatedTextReviewHistory']=validated
    if not value['issues']and not validated:return None
    return copy.deepcopy(value)


def recorded_spoken_candidate(directory,request,current_script=None):
    """Recover an actual revised draft, never an approval or invented passage."""
    directory=Path(directory);history=directory/'independent-text-review/actual-script-repair-history.json'
    accepted=history.with_name('accepted-preliminary-review.json')
    if accepted.is_file()and current_script is not None:
        approval=json.loads(accepted.read_text())
        if (approval.get('input',{}).get('request')==request
                and approval['input'].get('script_text')==current_script and not approval.get('review',{}).get('issues')):
            return None,None
    if not history.is_file():return None,None
    after={row['after']for row in json.loads(history.read_text())if isinstance(row.get('after'),str)and row.get('issues')}
    for path in sorted(directory.glob('independent-text-review/runs/run-*/version-*/actual-spoken-input.json'),
                       key=lambda item:item.stat().st_mtime_ns,reverse=True):
        value=json.loads(path.read_text())
        if value.get('request')==request and value.get('script_text')in after:
            return {'script_text':value['script_text']},path
    return None,None


def historical_lecture_reviews(joint,directory):
    result=[]
    for page in joint['pages']:
        uid=page.get('unitId')
        if not uid:continue
        value=historical_spoken_review(Path(directory)/'script-drafts'/uid/'independent-text-review/external-actual-spoken-review.json',uid)
        if value:result.append({'unitId':uid,'historicalIndependentReview':value})
    return result


HISTORICAL_REVIEW_RULE=(
    'Historical independent findings describe earlier versions. Check the underlying defect and whether the requested '
    'concrete explanation, example or question AND answer is now actually present. Removing or paraphrasing the old '
    'quoted words alone does not resolve a substantive omission. Apply findings to the CURRENT teaching purpose and '
    'actual sources. Latest approved requirements and current numerical examples take precedence over obsolete values '
    'or wording in old comments; do not revert a requested edit to historical values. Record any remaining defect '
    'against the CURRENT actual text, claim, object or action. ')


def recorded_spoken_revision(directory,actual_input):
    for run in sorted(Path(directory).glob('runs/run-*/version-*/spoken-revision/runs/run-*'),
                      key=lambda path:path.stat().st_mtime_ns,reverse=True):
        file=run/'input.json'
        if not file.is_file():continue
        try:
            prompt=json.loads(file.read_text())['prompt']
            previous=json.loads(prompt[prompt.index('\n{')+1:])
        except (ValueError,KeyError):continue
        if previous!=actual_input:continue
        files=[*run.glob('attempt-*-candidate.json'),*run.glob('attempt-*/attempt-1.json')]
        for source in sorted(files,key=lambda path:path.stat().st_mtime_ns,reverse=True):
            try:
                value=json.loads(source.read_text())
                if 'rawText'in value:value=json.loads(value['rawText'])
            except (ValueError,KeyError,TypeError):continue
            if (isinstance(value,dict)and isinstance(value.get('script_text'),str)
                    and value['script_text'].strip()!=actual_input['actualPreviousScript'].strip()):
                return value,source
    return None,None


def review_and_revise_spoken_unit(request,script,gateway,directory,validate,schema_options):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    accepted=directory/'accepted-preliminary-review.json'
    observations_path=directory/'external-actual-spoken-review.json'
    observations=json.loads(observations_path.read_text())if observations_path.is_file()else None
    historical=historical_spoken_review(observations_path,request['currentPage']['unitId'])
    external=active_spoken_observations(observations,request,script)
    identity={'protocolVersion':4,'request':request,'script_text':script,'additionalIndependentActualReview':external,'actualReviewerModel':gateway.settings.gateway_model,'actualReviewProviderProtocol':1}
    if accepted.is_file():
        saved=json.loads(accepted.read_text())
        if saved.get('input')==identity and not saved['review'].get('issues'):
            result=validate({'script_text':script});result['reviewStatus']='preliminary_text_checks_passed_actual_ppt_and_media_pending';return result
    run=directory/'runs'/f'run-{len(list((directory/"runs").glob("run-*")))+1:03d}';run.mkdir(parents=True)
    history_path=directory/'actual-script-repair-history.json'
    history=json.loads(history_path.read_text())if history_path.is_file()else[]
    for attempt in range(4):
        folder=run/f'version-{attempt+1:02d}';folder.mkdir()
        actual={'request':request,'script_text':script}
        observations=json.loads(observations_path.read_text())if observations_path.is_file()else None
        historical=historical_spoken_review(observations_path,request['currentPage']['unitId'])
        external=active_spoken_observations(observations,request,script)
        write_json(folder/'actual-spoken-input.json',actual)
        contract=unit_review_contract(request)
        def checked(value):
            if not isinstance(value,dict):raise ValueError('审阅需要返回实际单元检查记录。')
            validate_unit_review_scope(value,contract)
            rows=value.get('assessments')if isinstance(value,dict)else None
            if not isinstance(rows,list) or {row.get('criterion')for row in rows}!=CRITERIA or len(rows)!=len(CRITERIA):
                raise ValueError('讲稿独立审阅须检查全部六项来源、范围、前置、衔接、口述和解释要求。')
            issues=[];quote_errors=[]
            for row_index,row in enumerate(rows):
                if row.get('status')not in {'passed','failed','uncertain'} or not row.get('observation') or not isinstance(row.get('defects'),list):
                    raise ValueError('讲稿每项审阅需要明确判定、实际观察和具体问题。')
                if row['status']=='passed' and row['defects']:raise ValueError('存在问题时不能同时填写通过。')
                if row['status']!='passed' and not row['defects']:raise ValueError('未通过或不确定时需要定位实际问题与修订要求。')
                for defect_index,defect in enumerate(row['defects']):
                    if not defect.get('location') or not defect.get('message') or not defect.get('correction'):
                        raise ValueError('讲稿问题需要明确位置和具体修订方式。')
                    try:fragments=locate_review_fragments(script,defect.get('quote',''))
                    except ValueError as error:
                        quote_errors.append({'path':['assessments',row_index,'defects',defect_index,'quote'],
                            'beforePresent':'quote'in defect,'before':defect.get('quote'),
                            'criterion':row['criterion'],'problem':str(error)})
                        continue
                    issues.append({'criterion':row['criterion'],**defect,'actualQuoteFragments':fragments})
            if quote_errors:
                raise ValueError('审阅引文需要按实际字段修订：'+json.dumps({'fields':quote_errors,
                    'actualCurrentScript':script,'correction':'只修订列出的quote字段，保留原检查意见和其他字段。'
                        '复制一处真实连续原文即可；用省略号连接多处片段时须保持原文先后顺序。跨位置的说明写在location，不能倒序拼成引文。'},ensure_ascii=False))
            if external:issues.extend(copy.deepcopy(external['issues']))
            return {**value,'issues':issues,'additionalIndependentReview':external,
                'reviewScope':'preliminary_spoken_text_only_actual_ppt_and_media_still_pending'}
        payload={'unitAssessmentScope':contract,'reviewProtocolVersion':4,'criterionDefinitions':CRITERION_MEANINGS,
                 'requiredCriteria':sorted(CRITERIA),**actual,'additionalIndependentActualReview':external}
        payload['actualReviewerModel']=gateway.settings.gateway_model
        payload['actualReviewProviderProtocol']=1
        if historical:payload['historicalIndependentActualReview']=historical
        review_directory=folder/'independent-review'
        seed=None;source=None
        for previous in sorted(directory.glob('runs/run-*/version-*/independent-review/runs/run-*'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
            file=previous/'input.json'
            if not file.is_file():continue
            try:
                prompt=json.loads(file.read_text())['prompt'];previous_payload=json.loads(prompt[prompt.index('\n{')+1:])
            except (ValueError,KeyError):continue
            if previous_payload!=payload:continue
            responses=[*previous.glob('attempt-*-candidate.json'),*previous.glob('attempt-*/attempt-1.json')]
            for response in sorted(responses,key=lambda p:p.stat().st_mtime_ns,reverse=True):
                try:
                    candidate=json.loads(response.read_text())
                    if 'rawText'in candidate:candidate=json.loads(candidate['rawText'])
                except (ValueError,KeyError,TypeError):continue
                if not isinstance(candidate,dict)or not isinstance(candidate.get('assessments'),list):continue
                seed,source=candidate,response;break
            if seed is not None:break
        review_options={}
        if urlparse(getattr(gateway.settings,'gateway_url','')).hostname in {'localhost','127.0.0.1','::1'}:
            review_options['response_schema']={'type':'object','required':['reviewedUnitId','reviewedUnitPurpose','assessments'],
                'additionalProperties':False,'properties':{'reviewedUnitId':{'const':contract['unitId']},
                'reviewedUnitPurpose':{'const':contract['purpose']},'assessments':{'type':'array','minItems':6,'maxItems':6,
                'items':{'type':'object','required':['criterion','status','observation','defects'],
                'properties':{'criterion':{'enum':sorted(CRITERIA)},'status':{'enum':['passed','failed','uncertain']},
                'observation':{'type':'string'},'defects':{'type':'array','items':{'type':'object',
                'required':['location','quote','message','correction','requiredPurposeQuote'],'properties':{
                'location':{'type':'string'},'quote':{'type':'string'},'message':{'type':'string'},
                'correction':{'type':'string'},'requiredPurposeQuote':{'const':contract['purpose']}}}}}}}}}
        review=checked_json(gateway,
            'Act as an INDEPENDENT source and teaching reviewer of this ACTUAL spoken passage, before visual annotation. '
            'Review ONLY unitAssessmentScope.unitId and its EXACT purpose. The whole-lecture objective is distributed '
            'across the entireLectureOutline. Do not demand that this unit define topics assigned to later units. '
            'An introductory unit can have empty currentConcepts while its purpose and supportingExplanationTopics are valid. '
            'Return JSON {"reviewedUnitId":"actual unit ID","reviewedUnitPurpose":"copy exact current unit purpose",'
            '"assessments":[{"criterion":"exact supplied criterion","status":"passed|failed|uncertain",'
            '"observation":"specific actual content","defects":[{"location":"exact sentence or missing unit goal",'
            '"quote":"exact actual words when present","requiredPurposeQuote":"exact substring of THIS unit purpose for a coverage or explanation defect",'
            '"message":"specific defect","correction":"actionable correction"}]}]}. '
            'Read all actual source spans and the real sequence. A paragraph having enough characters is not adequate teaching. '
            'Check scientific scope: selected examples do not exhaust a whole field, and a subfield definition does not define '
            'the parent field. Verify each factual claim, numerical assumption, foundational explanation and source condition. '
            'Do not turn some/many/may or an example into all/must/impossible or an exhaustive definition. '
            'Check THIS unit purpose, required case reasoning and answers, without repeating the whole lecture summary. '
            'Distinguish prior LECTURES from preceding units of the SAME lecture. No invented previous lesson or assumed knowledge. '
            'Use precedingActualUnits to identify repetition, a repeated welcome, unsupported references and missing continuity. '
            'Detect JSON/program fragments inside speech, padding such as repeated readiness announcements, unexplained symbols, '
            'future-topic leakage and merely reading bullet points. Missing source support or ambiguity remains uncertain. '
            'Put positive observations in observation, not defects. This review never approves actual slides or media.\n'
            'Quote one actual contiguous passage per defect. If using ellipsis-separated fragments, keep their '
            'original order. Describe multiple locations in location; do not reorder the actual quoted words.\n'
            +(HISTORICAL_REVIEW_RULE+'\n'if historical else'')
            +'Apply each criterion according to these distinct meanings: '+json.dumps(CRITERION_MEANINGS,ensure_ascii=False)+'\n'
            +json.dumps(payload,ensure_ascii=False),checked,
            review_directory,local_repair=True,initial_value=seed,initial_source=source,max_output_tokens=3500,**review_options)
        write_json(folder/'review.json',review)
        if not review['issues']:
            result=validate({'script_text':script});result['reviewStatus']='preliminary_text_checks_passed_actual_ppt_and_media_pending'
            write_json(accepted,{'input':{'protocolVersion':4,'request':request,'script_text':script,
                'additionalIndependentActualReview':external,'actualReviewerModel':gateway.settings.gateway_model,'actualReviewProviderProtocol':1},'historicalIndependentReview':historical,'review':review})
            return result
        if attempt==3:raise ValueError('实际口述正文经过修订仍有来源、范围、衔接或解释问题，不能继续制作课件。')
        revision_input={'request':request,'actualPreviousScript':script,'actualIndependentDefects':review['issues']}
        if historical:revision_input['historicalIndependentActualReview']=historical
        recorded,recorded_source=recorded_spoken_revision(directory,revision_input)
        def validate_revision(value):
            result=validate(value)
            if result['script_text']==script:
                raise ValueError('修订后的实际全文与原稿完全相同，尚未落实实际问题。请根据完整历史意见及具体案例指导修改正文，保留正确内容。')
            return result
        revised=checked_json(authoring_gateway(gateway),
            'Revise the ACTUAL spoken passage according to every independent defect. Return JSON {"script_text":"complete corrected passage"}. '
            'Keep this unit in its proper place within the same lecture. Correct scientific scope, missing reasoning, '
            'actual prerequisites and the current unit goal. Preserve valid source facts, assumptions and examples. '
            'Do not rename a reserved future concept to bypass scope. Do not repeat welcomes, lecture summaries, '
            'readiness announcements or JSON syntax to satisfy length. Add source-supported explanation and concrete case reasoning. '
            'Check the reviewer suggestions against the actual sources too: do not copy a description of machine learning '
            'as the definition of the entire AI field, or define all AI as tasks impossible to program explicitly. '
            'Do not introduce parameter optimization outside the current unit scope merely to replace anthropomorphic language. '
            'Implement the concrete examples and answers requested by the reviewer; removing the criticized words alone is insufficient. '
            'Use the historicalIndependentActualReview guidance and its concrete current-case facts when present. '
            'Correct the cited passage itself; returning the original unchanged text does not implement the requested edit. '
            'Express variables and equations as natural spoken language, not underscore identifiers, LaTeX or code. '
            'Keep the full substantive narration budget and natural teaching language. A new independent review follows.\n'
            +json.dumps(revision_input,ensure_ascii=False),
            validate_revision,folder/'spoken-revision',local_repair=True,initial_value=recorded,initial_source=recorded_source,
            max_output_tokens=3000,**schema_options)
        history.append({'version':attempt+1,'issues':review['issues'],'before':script,'after':revised['script_text'],
            'actualIndependentReview':str(folder/'review.json')})
        write_json(history_path,history);script=revised['script_text']
    raise ValueError('实际讲稿审阅未通过。')
