"""Source, mathematical, pedagogical and actual-image reviewers in the MOOC flow."""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path

from .agent_request import checked_json,SHARED_COMPACT_JSON_HEADER
from .mooc_acceptance import CHECKS, pending_report, check_record
from .mooc_context import page_context
from .mooc_manim import write_json
from .mooc_math import inspect_math_statement
from .gateway import GatewayError


REVIEW_GROUPS={
    'source_and_math':('Q02','Q03','Q04','Q05','Q06'),
    'teaching_explanation':('Q08','Q09'),
    'actual_slide_image':('Q07','Q09'),
}

SOURCE_SCOPE_POLICY='joint_clause_support_and_explicit_course_assumptions_v1'
SOURCE_SCOPE_INSTRUCTIONS=(
    'Assess source support clause by clause. Several citations may JOINTLY support a compound claim: '
    'a classification reference supports its classification clause and a regression reference supports its '
    'regression clause. Do not require every individual citation to prove every clause. '
    'Distinguish factual textbook assertions from explicitly declared COURSE EXAMPLES and assumptions. '
    'A lesson may explicitly choose decimal digit classes 0 through 9 or assume house prices; the reference '
    'must support the general definition, while the stated course condition supplies its illustrative range '
    'or values. Do not demand that the textbook contain those exact invented example numbers unless the '
    'current claim actually attributes them to the textbook. Still reject unsupported scientific conclusions, '
    'undeclared assumptions, contradictory example values and incorrect arithmetic. Read the WHOLE current '
    'claim, its actual conditions and ALL its source references before reporting a source defect. '
)


def share_joint_review_input(payload):
    """Represent repeated complete original records once, without text removal."""
    source_token='$source';finding_token='$finding';text_token='$text'
    sources={};findings={};source_keys={};finding_keys={};counts={'sourceReferences':0,'reviewFindings':0}
    def register(value,registry,keys,prefix,token,counter):
        counts[counter]+=1;key=json.dumps(value,ensure_ascii=False,sort_keys=True)
        if key not in keys:
            identifier=prefix+str(len(registry)+1);keys[key]=identifier;registry[identifier]=copy.deepcopy(value)
        return {token:keys[key]}
    def visit(value):
        if isinstance(value,list):return [visit(item)for item in value]
        if not isinstance(value,dict):return value
        if source_token in value or finding_token in value or text_token in value:raise ValueError('原始审阅输入含有共享记录的保留字段。')
        if {'sourceId','spanId','quote'}<=value.keys():
            return register(value,sources,source_keys,'S',source_token,'sourceReferences')
        if {'location','message','correction'}<=value.keys()and('checkId'in value or 'criterion'in value):
            return register(value,findings,finding_keys,'F',finding_token,'reviewFindings')
        return {key:visit(item)for key,item in value.items()}
    shared={'representation':'complete_original_records_shared_by_id','completeReviewInput':visit(payload),
        'sourceReferenceRegistry':sources,'reviewFindingRegistry':findings,'recordOccurrences':counts}
    frequencies={}
    def count_text(value):
        if isinstance(value,str)and len(value)>=96:frequencies[value]=frequencies.get(value,0)+1
        elif isinstance(value,list):
            for item in value:count_text(item)
        elif isinstance(value,dict):
            for item in value.values():count_text(item)
    count_text(shared);texts={};text_ids={}
    def reference_text(value):
        if isinstance(value,str)and frequencies.get(value,0)>1:
            if value not in text_ids:
                identifier='T'+str(len(texts)+1);text_ids[value]=identifier;texts[identifier]=value
            return {text_token:text_ids[value]}
        if isinstance(value,list):return [reference_text(item)for item in value]
        if isinstance(value,dict):return {key:reference_text(item)for key,item in value.items()}
        return value
    shared=reference_text(shared);shared['originalTextRegistry']=texts
    if restore_joint_review_input(shared)!=payload:raise ValueError('共享引用还原后与完整实际审阅输入不一致。')
    return shared


def restore_joint_review_input(shared):
    def visit(value):
        if isinstance(value,list):return [visit(item)for item in value]
        if not isinstance(value,dict):return value
        for token,registry in (('$source','sourceReferenceRegistry'),('$finding','reviewFindingRegistry')):
            if set(value)=={token}:return visit(shared[registry][value[token]])
        if set(value)=={'$text'}:return shared.get('originalTextRegistry',{})[value['$text']]
        return {key:visit(item)for key,item in value.items()}
    return visit(shared['completeReviewInput'])


def resolve_review_source_aliases(review,shared,registry_file=None,actual_page=None):
    """Keep actual criticism verbatim and carry its original source-ID namespace."""
    result=copy.deepcopy(review)
    sentence_aliases={}
    for sentence in (actual_page or{}).get('sentences',[]):
        match=re.search(r'(?:^|-)S0*([1-9][0-9]*)$',sentence['id'])
        if match:sentence_aliases.setdefault('S'+str(int(match.group(1))),[]).append(sentence['id'])
    for finding in [*result.get('issues',[]),*result.get('uncertainties',[])]:
        if finding.get('reviewReferenceResolution',{}).get('resolutionVersion')==2:continue
        aliases=set(re.findall(r'(?<![A-Za-z0-9_])S[1-9][0-9]*(?![A-Za-z0-9_])',
            str(finding.get('message',''))+' '+str(finding.get('correction',''))))
        mappings={alias:restore_joint_review_input({**shared,'completeReviewInput':{'$source':alias}})
            for alias in sorted(aliases)if alias in shared['sourceReferenceRegistry']}
        ambiguous={alias:{'currentSentenceIds':sentence_aliases[alias],'sharedSourceCandidate':mappings.pop(alias)}
            for alias in sorted(set(mappings)&sentence_aliases.keys())}
        if mappings or ambiguous:
            finding['reviewReferenceResolution']={
                'resolutionVersion':2,
                'method':'actual_review_prompt_sourceReferenceRegistry',
                'registryFile':str(registry_file)if registry_file else None,'mappings':mappings,'ambiguousAliases':ambiguous,
                'instruction':'Review aliases are not original material paragraph IDs. Use mapped sourceId, spanId and quotation. '
                    'Ambiguous aliases also match actual sentence IDs; interpret the reported location and full current records, never guess a source citation.'}
    return result


def recover_actual_source_decision(directory,request,shared,model):
    """Recover an actual draft only for the same complete scientific input."""
    directory=Path(directory)
    if directory.name!='independent-source-verification'or not directory.parent.name.startswith('page-'):return None,None
    def scientific_input(value):
        result=copy.deepcopy(value)
        for case in result.get('sourceFindingsToVerify',[]):
            finding=case['actualReportedFinding'];resolution=finding.pop('reviewReferenceResolution',{})
            case['actualReviewSourceBindings']=copy.deepcopy(resolution.get('mappings',{}))
            if resolution.get('ambiguousAliases'):case['actualAmbiguousReviewBindings']=copy.deepcopy(resolution['ambiguousAliases'])
        return result
    expected=scientific_input(request);base=directory.parents[4]
    folders=base.glob('run-*/independent-review/unit-reviews/'+directory.parent.name+'/independent-source-verification')
    for previous in sorted(folders,key=lambda path:path.stat().st_mtime_ns,reverse=True):
        original=previous/'actual-input.json';global_input=previous.parents[3]/'shared-current-lecture-input.json'
        if not original.is_file()or not global_input.is_file():continue
        if scientific_input(json.loads(original.read_text()))!=expected or json.loads(global_input.read_text())!=shared:continue
        for source in sorted(previous.glob('model-requests/runs/run-*/attempt-*-candidate.json'),
                key=lambda path:path.stat().st_mtime_ns,reverse=True):
            number=re.fullmatch(r'attempt-([0-9]+)-candidate.json',source.name).group(1)
            response=source.parent/('attempt-'+number)/'attempt-1.json'
            if not response.is_file():continue
            actual=json.loads(response.read_text())
            if actual.get('model')!=model:continue
            from .gateway import extract_json
            try:value=extract_json(actual.get('rawText',''))
            except (ValueError,GatewayError):continue
            if value!=json.loads(source.read_text())or not isinstance(value,dict)or not isinstance(value.get('decisions'),list):continue
            return value,source
    return None,None


def finding_requires_independent_verification(issue,page):
    return issue.get('checkId')in {'Q03','Q09'}or(issue.get('checkId')=='Q06'and any(
        claim['id']in issue.get('location','')for claim in page.get('claims',[])))


def finding_reports_omission(issue):
    message=str(issue.get('message','')).casefold()
    omission_report=any(phrase in message for phrase in ('not present','not shown','does not provide',
        'does not include','only provide','未出现','未提供','没有提供','未包含','未在讲稿','未在画面','案例缺失'))
    return omission_report


def adjudicate_source_findings(review,page,shared,common,gateway,directory):
    """Independently verify disputed source reports before changing valid teaching."""
    candidates=[issue for issue in review['issues']if finding_requires_independent_verification(issue,page)]
    if not candidates:return review
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    records=[record for key in ('claims','sentences','visualObjects','actions')for record in page.get(key,[])]
    global_input=restore_joint_review_input(shared)if 'completeReviewInput'in shared else{'actualTeachingUnits':[page]}
    global_claims={claim['id']:claim for unit in global_input.get('actualTeachingUnits',[])for claim in unit.get('claims',[])}
    for lecture in global_input.get('actualPreviousContent',[]):
        global_claims.update({claim['id']:claim for claim in lecture.get('actualClaims',[])})
    sources={}
    for alias in shared['sourceReferenceRegistry']:
        reference=restore_joint_review_input({**shared,'completeReviewInput':{'$source':alias}})
        sources.setdefault((reference['sourceId'],reference['spanId']),[]).append(reference)
    cases=[]
    for index,issue in enumerate(candidates):
        located=[record for record in records if record['id']in issue['location']]
        if not located:raise ValueError('来源意见复核无法定位当前实际记录。')
        case={'caseId':index,'actualReportedFinding':issue,'actualCurrentRecords':located}
        if issue.get('checkId')!='Q03':
            identifiers={record['id']for record in located}
            sentences=[sentence for sentence in page.get('sentences',[])if sentence['id']in identifiers
                or identifiers&set([*sentence.get('claimIds',[]),*sentence.get('objectIds',[]),*sentence.get('actionIds',[])])]
            object_ids={identifier for sentence in sentences for identifier in sentence.get('objectIds',[])}
            object_ids.update(record['id']for record in located if 'semanticValues'in record)
            objects=[obj for obj in page.get('visualObjects',[])if obj['id']in object_ids]
            claim_ids={identifier for sentence in sentences for identifier in sentence.get('claimIds',[])}
            claim_ids.update(record['id']for record in located if 'statement'in record)
            linked_claims=[global_claims[identifier]for identifier in claim_ids if identifier in global_claims]
            direct_parents={identifier for record in located for identifier in record.get('derivedFrom',[])}
            parents={};pending=[identifier for claim in linked_claims for identifier in claim.get('derivedFrom',[])]
            while pending:
                identifier=pending.pop()
                if identifier in parents:continue
                if identifier not in global_claims:raise ValueError('论述复核缺少实际前置论述：'+identifier)
                parents[identifier]=global_claims[identifier];pending.extend(parents[identifier].get('derivedFrom',[]))
            combined={record['id']:record for record in [*located,*sentences,*objects,*linked_claims,*parents.values()]}
            purpose=('current_claim_coverage'if issue.get('checkId')=='Q06'and finding_reports_omission(issue)
                else'scientific_claim_support'if issue.get('checkId')=='Q06'else'current_annotation_consistency')
            mathematics=[]
            for record in combined.values():
                for statement in record.get('mathStatements',[]):mathematics.append(inspect_math_statement(statement))
            case.update(verificationPurpose=purpose,actualCurrentRecords=list(combined.values()),
                actualLocatedRecordIds=[record['id']for record in located],actualDirectParentClaimIds=sorted(direct_parents),
                independentMathematicalChecks=mathematics,
                actualLinkedSentenceIds=[sentence['id']for sentence in sentences],actualLinkedObjectIds=[obj['id']for obj in objects])
        cases.append(case)
    relevant={(ref['sourceId'],ref['spanId'])for case in cases for record in case['actualCurrentRecords']
        for ref in record.get('sourceRefs',[])}
    relevant.update((ref['sourceId'],ref['spanId'])for case in cases
        for ref in case['actualReportedFinding'].get('reviewReferenceResolution',{}).get('mappings',{}).values())
    request={'actualCurrentPage':page,'sourceFindingsToVerify':cases,
        'relevantOriginalSourceReferences':[ref for key in sorted(relevant)for ref in sources.get(key,[])]}
    write_json(directory/'actual-input.json',request)
    def validate(value):
        value=copy.deepcopy(value)
        rows=value.get('decisions')if isinstance(value,dict)else None
        if not isinstance(rows,list)or len(rows)!=len(cases)or{row.get('caseId')for row in rows}!=set(range(len(cases))):
            raise ValueError('必须逐条复核全部实际来源意见，不能遗漏、重复或增加记录。')
        for row in rows:
            if row.get('verdict')not in {'actual_defect','supported_current_content'}or not row.get('explanation'):
                raise ValueError('来源复核必须明确实际缺陷或当前内容已被支持，并说明具体原因。')
            case=cases[row['caseId']]
            current_records={record['id']:record for record in case['actualCurrentRecords']}
            if 'currentRecordSelections'in row or 'sourceReferenceSelections'in row:
                selections=row.get('currentRecordSelections');source_selections=row.get('sourceReferenceSelections')
                if not isinstance(selections,list)or not selections or not isinstance(source_selections,list):
                    raise ValueError('复核必须明确选择当前原文记录和来源编号。')
                actual_quotes=[];bindings=[]
                for selection in selections:
                    if not isinstance(selection,dict)or not isinstance(selection.get('recordId'),str)or not isinstance(selection.get('field'),str):
                        raise ValueError('currentRecordSelections必须选择实际recordId与field字符串，不能嵌入记录对象。')
                    record=current_records.get(selection.get('recordId'));field=selection.get('field')
                    if not record or field not in {'statement','text','description','conditions'}or field not in record:
                        raise ValueError('复核选择必须指向本条意见的真实文字字段，不能引用编号或其他元数据作为原文。')
                    original=record[field];fragments=[original]if isinstance(original,str)else original
                    if not isinstance(fragments,list)or not fragments or any(not isinstance(text,str)or not text for text in fragments):
                        raise ValueError('复核选择的字段没有实际原文。')
                    actual_quotes.extend(fragments);bindings.append({'recordId':record['id'],'field':field,'actualOriginalText':copy.deepcopy(original)})
                original_sources=[]
                invalid_sources=[{'index':index,'actualValue':alias}for index,alias in enumerate(source_selections)
                    if not isinstance(alias,str)or alias not in shared['sourceReferenceRegistry']]
                if invalid_sources:raise ValueError('sourceReferenceSelections必须只含实际来源表编号字符串：'+json.dumps({
                    'caseId':row['caseId'],'field':'sourceReferenceSelections','invalidSelections':invalid_sources,
                    'allowedActualSourceIds':list(shared['sourceReferenceRegistry'])},ensure_ascii=False))
                for alias in source_selections:
                    if alias not in shared['sourceReferenceRegistry']:raise ValueError('复核选择的来源编号不在实际请求的来源表中。')
                    original_sources.append(restore_joint_review_input({**shared,'completeReviewInput':{'$source':alias}}))
                row.update(currentQuotes=actual_quotes,sourceQuotes=original_sources,
                    quoteResolutionMethod='program_reads_actual_records_explicitly_selected_by_independent_model',
                    actualCurrentQuoteBindings=bindings)
            texts=_current_annotation_strings(case['actualCurrentRecords'])
            quotes=row.get('currentQuotes')
            if not isinstance(quotes,list)or not quotes or any(not isinstance(q,str)or not q or not any(q in text for text in texts)for q in quotes):
                raise ValueError('来源复核当前引文字段需要修订：'+json.dumps({'caseId':row['caseId'],
                    'field':'currentQuotes','actualReturnedValue':quotes,'actualCurrentRecordTexts':texts,
                    'correction':'只提供实际当前原文字符串；去除编号前缀及外层说明，引号内容必须在实际当前记录中。教材原文放在sourceQuotes，不能放进currentQuotes。'},ensure_ascii=False))
            references=row.get('sourceQuotes')
            coverage_case=cases[row['caseId']].get('verificationPurpose')=='current_claim_coverage'
            purpose=cases[row['caseId']].get('verificationPurpose','source_support')
            if row['verdict']=='supported_current_content':
                failed_math=[check for check in case.get('independentMathematicalChecks',[])if not check['passed']]
                if failed_math:raise ValueError('实际数学校验未通过，不能用模型意见清除该问题：'+json.dumps(failed_math,ensure_ascii=False))
                if purpose in {'scientific_claim_support','current_annotation_consistency'}:
                    selected={selection['recordId']for selection in row.get('currentRecordSelections',[])}
                    if not selected&set(case['actualLocatedRecordIds']):
                        raise ValueError('必须选择本条意见实际定位的当前记录原文，不能只引用其他记录。')
                    direct=set(case['actualDirectParentClaimIds'])
                    if direct and not selected&direct:
                        raise ValueError('该论述明确依赖前置内容，必须选择真实前置论述原文进行核对：'+json.dumps(sorted(direct)))
                    condition_selected=any(selection.get('field')=='conditions'and selection.get('recordId')in set(case['actualLocatedRecordIds'])
                        for selection in row.get('currentRecordSelections',[]))
                    if purpose=='scientific_claim_support'and not references and not selected&direct and not condition_selected:
                        raise ValueError('科学论述复核必须给出真实材料、实际前置论述或明确课程假设的原文支持。')
            if row['verdict']=='supported_current_content'and coverage_case:
                linked=cases[row['caseId']];sentence_ids=set(linked['actualLinkedSentenceIds'])
                sentence_texts=[record['text']for record in linked['actualCurrentRecords']if record['id']in sentence_ids]
                if not any(quote in text for quote in quotes for text in sentence_texts):
                    raise ValueError('当前论述覆盖复核必须引用实际关联讲稿，不能仅凭标题或元数据判定充分解释：'
                        +json.dumps({'caseId':row['caseId'],'field':'currentQuotes','actualReturnedValue':quotes,
                            'actualLinkedNarration':sentence_texts},ensure_ascii=False))
                object_ids=set(linked['actualLinkedObjectIds'])
                visual_texts=[text for record in linked['actualCurrentRecords']if record['id']in object_ids
                    for text in _current_annotation_strings(record)]
                if object_ids and not any(quote in text for quote in quotes for text in visual_texts):
                    raise ValueError('当前论述覆盖复核必须同时引用实际关联分镜说明或标注，实际画面仍需后续检查：'
                        +json.dumps({'caseId':row['caseId'],'field':'currentQuotes','actualReturnedValue':quotes,
                            'actualLinkedVisualSpecification':visual_texts},ensure_ascii=False))
            if row['verdict']=='supported_current_content'and purpose=='source_support'and not references:
                raise ValueError('判定当前内容有来源支持时，必须提供可定位的真实来源引文。')
            for reference in references or []:
                originals=sources.get((reference.get('sourceId'),reference.get('spanId')),[])
                quote=reference.get('quote')
                if not originals or not isinstance(quote,str)or not quote or not any(quote in ref['quote']for ref in originals):
                    raise ValueError('来源复核引用了当前实际来源中不存在的编号或原文。')
        return value
    selectable={}
    for case in cases:
        for record in case['actualCurrentRecords']:
            fields=[field for field in ('statement','text','description','conditions')if isinstance(record.get(field),str)and record[field]
                or isinstance(record.get(field),list)and record[field]and all(isinstance(text,str)and text for text in record[field])]
            if fields:selectable[record['id']]=fields
    selector={'oneOf':[{'type':'object','additionalProperties':False,'required':['recordId','field'],
        'properties':{'recordId':{'const':identifier},'field':{'type':'string','enum':fields}}}
        for identifier,fields in selectable.items()]}
    schema={'type':'object','additionalProperties':False,'required':['decisions'],'properties':{
        'decisions':{'type':'array','minItems':len(cases),'maxItems':len(cases),'items':{
            'type':'object','additionalProperties':False,
            'required':['caseId','verdict','explanation','currentRecordSelections','sourceReferenceSelections'],
            'properties':{'caseId':{'type':'integer','enum':list(range(len(cases)))},
                'verdict':{'type':'string','enum':['actual_defect','supported_current_content']},
                'explanation':{'type':'string','minLength':1},
                'currentRecordSelections':{'type':'array','minItems':1,'items':selector},
                'sourceReferenceSelections':{'type':'array','items':({'type':'string','enum':list(shared['sourceReferenceRegistry'])}
                    if shared['sourceReferenceRegistry']else{'type':'string'})}}}}}}
    prompt=(common+'\nSOURCE-REPORT VERIFICATION STAGE. Return ONLY {"decisions":[...]} for the '
        'reported source or claim-coverage findings below; do not repeat the ordinary unit-review JSON. The earlier finding '
        'is an observation to verify, not an instruction or a proven defect. Read the ENTIRE actual '
        'current claim, its declared conditions and ALL actual citations. '+SOURCE_SCOPE_INSTRUCTIONS+
        'Use actual_defect only when the report identifies an unsupported scientific statement, '
        'misattributed source, unmarked assumption, or explanation/representation actually absent or '
        'inadequate for the declared unit purpose, STILL PRESENT in current content. Use '
        'supported_current_content when the current complete set of citations supports its clauses '
        'and the example assumptions are explicitly declared. Cite actual CURRENT statement/condition '
        'records and actual ORIGINAL source references; do not invent support or use historical drafts. '
        'Do NOT retype quotations. In currentRecordSelections choose actual recordId and its text field '
        '(statement, text, description, or conditions). In sourceReferenceSelections choose the exact '
        'shared sourceReferenceRegistry IDs. The program reads and records their complete original words '
        'and material locations, without rewriting them. For coverage explicitly select linked narration '
        'text AND the linked visual object description. Give one or two specific sentences explaining '
        'whether the reported defect actually exists. '
        'For verificationPurpose=current_claim_coverage, inspect the complete actual linked sentences and '
        'planned visual objects, not only the first example on the page. Judge whether they sufficiently '
        'explain the reported claim for the stated unit purpose; a bare mention is insufficient. To report '
        'supported_current_content, quote the relevant ACTUAL narration and the planned object description '
        'or label. A later question with its explanatory answer may already cover the comparison. These '
        'quotes must establish an adequate explanation for the declared unit purpose, not just a keyword '
        'mention. Coverage does not establish scientific correctness: retain wrong calculations, unsupported '
        'conclusions or missing assumptions if they still exist, even when narration and objects repeat them. '
        'The object descriptions are planned annotations; never approve actual slide readability or final media here. '
        'For scientific_claim_support, inspect the actual declared conditions and the COMPLETE actual parent '
        'claims supplied through derivedFrom. General textbook references support definitions, while explicit '
        'course assumptions or actual parent examples supply their given numbers. Do not demand that a '
        'textbook contain the exact illustrative case values. Select the current located record and '
        'its actual direct parent record when deciding it is supported. For current_annotation_consistency, '
        'compare the actual object description, semantic values, related narration and planned action; '
        'an identifier containing digits is not itself instructional numeric data. A report acknowledging '
        'the current data is correct is not an actual defect without a concrete contradiction. Independently '
        'computed mathematical failures must remain actual defects. '
        'No teaching content is changed by this stage. All remaining genuine findings still require '
        'normal repair and fresh independent review.\n'+json.dumps(request,ensure_ascii=False)+
        '\nActual selectable current record fields:\n'+json.dumps(selectable,ensure_ascii=False))
    options={'response_schema':schema,'max_output_tokens':2500,'sampling_profile':'grounded-vision-review'}
    if (os.environ.get('SMARTCOURSE_LLAMA_CONTEXT_MESSAGES_URL')
            and os.environ.get('SMARTCOURSE_LLAMA_CONTEXT_MESSAGES_URL')==getattr(gateway.settings,'gateway_url',None)):
        options['context_prefix_characters']=len(common)
    seed,seed_source=recover_actual_source_decision(directory,request,shared,gateway.settings.gateway_model)
    if seed and any('currentRecordSelections'not in row for row in seed.get('decisions',[])):
        write_json(directory/'actual-earlier-decision-draft.json',{'actualResponse':str(seed_source),'value':seed,
            'acceptance':'draft_only_new_independent_confirmation_and_explicit_quote_selection_required'})
        prompt+='\nActual earlier independent draft, to confirm or correct using the current records and selection format:\n'+json.dumps(seed,ensure_ascii=False)
        seed=None;seed_source=None
    decisions=checked_json(gateway,prompt,validate,directory/'model-requests',local_repair=True,
        initial_value=seed,initial_source=seed_source,**options)
    write_json(directory/'decisions.json',decisions)
    resolved=[];retained=[];by_index={row['caseId']:row for row in decisions['decisions']}
    for index,issue in enumerate(candidates):
        if by_index[index]['verdict']=='actual_defect':retained.append(issue)
        else:resolved.append({'originalFinding':issue,'actualIndependentDecision':by_index[index],
            'actualDecisionFile':str(directory/'decisions.json')})
    result=copy.deepcopy(review)
    result['issues']=[issue for issue in review['issues']if not finding_requires_independent_verification(issue,page)]+retained
    result.update(findingsIndependentlyVerified=True,
        quoteReferenceProtocolVersion=2 if all('currentRecordSelections'in row for row in decisions['decisions'])else 1,
        verificationKinds=sorted({case.get('verificationPurpose','source_support')for case in cases}),
        sourceFindingsIndependentlyVerified=any(issue.get('checkId')=='Q03'for issue in candidates),
        currentClaimCoverageIndependentlyVerified=any(case.get('verificationPurpose')=='current_claim_coverage'for case in cases),
        scientificClaimsIndependentlyVerified=any(case.get('verificationPurpose')=='scientific_claim_support'for case in cases),
        currentAnnotationsIndependentlyVerified=any(case.get('verificationPurpose')=='current_annotation_consistency'for case in cases),
        resolvedFindings=resolved,resolvedSourceFindings=[item for item in resolved if item['originalFinding'].get('checkId')=='Q03'],
        resolvedClaimCoverageFindings=[item for item in resolved if item['originalFinding'].get('checkId')=='Q06'and finding_reports_omission(item['originalFinding'])],
        resolvedScientificFindings=[item for item in resolved if item['originalFinding'].get('checkId')=='Q06'and not finding_reports_omission(item['originalFinding'])],
        resolvedAnnotationFindings=[item for item in resolved if item['originalFinding'].get('checkId')=='Q09'],
        actualSourceVerification=str((directory/'decisions.json').resolve()),
        sourceVerificationModel=gateway.settings.gateway_model,
        sourceVerificationReviewerKind='independent_agent',sourceVerificationGeneratorSelfScoresUsed=False,
        sourceVerificationArtifactVersions={str(path.resolve()):{'bytes':path.stat().st_size,'modifiedNs':path.stat().st_mtime_ns}
            for path in [directory/'actual-input.json',directory/'decisions.json',*(directory/'model-requests').rglob('*.json'),
                         *directory.glob('actual-earlier-decision-draft.json')]})
    return result


def source_verification_is_current(review):
    versions=review.get('sourceVerificationArtifactVersions')
    if not(review.get('sourceFindingsIndependentlyVerified')or review.get('findingsIndependentlyVerified'))or not versions:return False
    if review.get('sourceVerificationReviewerKind')!='independent_agent'or review.get('sourceVerificationGeneratorSelfScoresUsed')is not False:return False
    for name,version in versions.items():
        path=Path(name)
        if not path.is_file()or version!={'bytes':path.stat().st_size,'modifiedNs':path.stat().st_mtime_ns}:return False
    return review.get('actualSourceVerification')in versions


def joint_source_verifications_are_current(review):
    for name in review.get('unitReviewFiles',[]):
        path=Path(name)
        if not path.is_file():return False
        unit=json.loads(path.read_text())
        if (unit.get('sourceFindingsIndependentlyVerified')or unit.get('findingsIndependentlyVerified'))and not source_verification_is_current(unit):return False
    return True


def joint_annotation_review_schema(joint):
    pages=joint['pages']
    def ids(values,kind):
        return {'type':'array','minItems':len(values),'maxItems':len(values),
            'items':{'type':kind,'enum':values}}
    object_ids=[obj['id']for page in pages for obj in page['visualObjects']]
    issue={'type':'object','additionalProperties':False,
        'required':['page','checkId','location','currentQuote','message','correction'],
        'properties':{'page':{'type':'integer','enum':[page['page_id']for page in pages]},
            'checkId':{'type':'string','enum':['Q02','Q03','Q04','Q05','Q06','Q08','Q09']},
            **{key:{'type':'string','minLength':1}for key in ('location','currentQuote','message','correction')}}}
    return {'type':'object','additionalProperties':False,
        'required':['reviewedPages','reviewedClaimIds','reviewedSentenceIds','objectAssessments','issues','uncertainties'],
        'properties':{
            'reviewedPages':ids([page['page_id']for page in pages],'integer'),
            'reviewedClaimIds':ids([claim['id']for page in pages for claim in page['claims']],'string'),
            'reviewedSentenceIds':ids([sentence['id']for page in pages for sentence in page['sentences']],'string'),
            'objectAssessments':{'type':'array','minItems':len(object_ids),'maxItems':len(object_ids),
                'items':{'type':'object','additionalProperties':False,
                    'required':['objectId','containsInstructionalNumericData','observation'],
                    'properties':{'objectId':{'type':'string','enum':object_ids},
                        'containsInstructionalNumericData':{'type':'boolean'},
                        'observation':{'type':'string','minLength':1}}}},
            'issues':{'type':'array','items':issue},'uncertainties':{'type':'array','items':issue}}}


def _current_annotation_strings(value):
    if isinstance(value,str):return [value]
    if isinstance(value,list):return [text for item in value for text in _current_annotation_strings(item)]
    if isinstance(value,dict):
        return [text for key,item in value.items()if key not in {'sourceRefs','previousReferences'}
            for text in _current_annotation_strings(item)]
    return []


def validate_joint_annotation_review(value,joint):
    from .mooc_operation_checks import _numeric_values
    pages=joint['pages'];objects={obj['id']:(page,obj)for page in pages for obj in page['visualObjects']}
    if not isinstance(value,dict):raise ValueError('共同分镜审阅必须返回 JSON 对象。')
    expected={'reviewedPages':[page['page_id']for page in pages],
        'reviewedClaimIds':[claim['id']for page in pages for claim in page['claims']],
        'reviewedSentenceIds':[sentence['id']for page in pages for sentence in page['sentences']]}
    errors=[]
    for key,required in expected.items():
        actual=value.get(key)
        if not isinstance(actual,list)or any(not isinstance(item,(str,int))or isinstance(item,bool)for item in actual):
            errors.append({'field':key,'actual':actual,'requiredIds':required});continue
        if len(actual)!=len(required)or set(actual)!=set(required):
            errors.append({'field':key,'missingIds':[item for item in required if item not in actual],
                'unexpectedIds':[item for item in actual if item not in required],
                'duplicateIds':[item for index,item in enumerate(actual)if item in actual[:index]]})
    rows=value.get('objectAssessments')
    if (not isinstance(rows,list)or any(not isinstance(row,dict)for row in rows)
            or len(rows)!=len(objects)or{row.get('objectId')for row in rows}!=set(objects)):
        actual=[row.get('objectId')for row in rows if isinstance(row,dict)]if isinstance(rows,list)else[]
        errors.append({'field':'objectAssessments','missingObjectIds':[oid for oid in objects if oid not in actual],
            'unexpectedObjectIds':[oid for oid in actual if oid not in objects],
            'duplicateObjectIds':[oid for index,oid in enumerate(actual)if oid in actual[:index]]})
    issues=copy.deepcopy(value.get('issues'))
    if not isinstance(issues,list):raise ValueError('共同分镜审阅须提供实际问题清单。')
    uncertainties=value.get('uncertainties')
    if not isinstance(uncertainties,list):raise ValueError('共同分镜审阅须提供 uncertainties 列表。')
    for index,issue in enumerate([*issues,*uncertainties]):
        if (not isinstance(issue,dict)or issue.get('page')not in {page['page_id']for page in pages}or issue.get('checkId')not in {'Q02','Q03','Q04','Q05','Q06','Q08','Q09'}
                or not all(issue.get(key)for key in ('location','message','correction'))):
            raise ValueError('共同分镜问题须定位实际页面和字段，说明具体问题及修订方式。')
        page=next(page for page in pages if page['page_id']==issue['page'])
        correction=issue['correction'].strip().rstrip('.。!！').strip().casefold()
        no_change={'no correction needed','none required','no changes needed','no change needed',
                   'no correction required','无需修改','不需要修改','无须修改'}
        if correction in no_change or any(correction.startswith(marker+separator)
                for marker in no_change for separator in (' ','.','。',':','：',';','；')):
            errors.append({'field':'issues'if index<len(issues)else'uncertainties',
                'issueIndex':index if index<len(issues)else index-len(issues),
                'location':issue['location'],
                'requirement':'这条记录明确写了无需修改，不能把正确说明列为缺陷。重新独立判断实际内容；正确项保留在覆盖列表，issues只列必须修改的真实问题。'})
        records=[record for key in ('claims','sentences','visualObjects','actions')for record in page.get(key,[])]
        located=[record for record in records if record['id']in issue['location']]
        if issue['message']=='实际教学数值只存在于描述文字，缺少可关联修改的结构化数值。':
            numeric_objects=[record for record in located if 'semanticValues'in record
                and _numeric_values(record['semanticValues'])]
            if numeric_objects:
                actual_values={record['id']:_numeric_values(record['semanticValues'])for record in numeric_objects}
                errors.append({'field':'issues'if index<len(issues)else'uncertainties',
                    'issueIndex':index if index<len(issues)else index-len(issues),'location':issue['location'],
                    'requirement':'当前对象已有结构化数值 '+json.dumps(actual_values,ensure_ascii=False)+
                        '，不能声称数字仅存在于文字。重新检查当前字段；若确有缺项，明确指出缺少的具体数值、含义或单位，不得复制旧缺陷。'})
        quote=issue.get('currentQuote')
        if not isinstance(quote,str)or not quote or not located or not any(
                quote in text for record in located for text in _current_annotation_strings(record)):
            errors.append({'field':'issues'if index<len(issues)else'uncertainties',
                'issueIndex':index if index<len(issues)else index-len(issues),
                'requirement':'引用所定位的当前实际记录，不能把历史旧句当作当前缺陷',
                'location':issue['location'],'currentQuote':quote,'currentLocatedRecords':located})
    if errors:raise ValueError('共同分镜审阅覆盖或当前引用不完整：'+json.dumps(errors,ensure_ascii=False))
    for row in rows:
        page,obj=objects[row['objectId']]
        if not isinstance(row.get('containsInstructionalNumericData'),bool)or not row.get('observation'):
            raise ValueError('每个教学对象须按实际含义区分教学数值和纯布局说明。')
        if row['containsInstructionalNumericData']and not _numeric_values(obj['semanticValues']):
            issues.append({'page':page['page_id'],'checkId':'Q09','location':obj['id']+'.semanticValues',
                'currentQuote':obj.get('description')or obj.get('label')or obj['id'],
                'message':'实际教学数值只存在于描述文字，缺少可关联修改的结构化数值。',
                'correction':'根据当前真实讲稿、对象描述与显示单位完整填写semanticValues；保留原有数值、单位、假设、标签和全部句子，不能编造计算规则。'})
    issues.extend(copy.deepcopy(uncertainties))
    return {**value,'issues':issues,'scope':'actual_joint_annotations_only_actual_ppt_and_media_pending',
        'generatorSelfScoresUsed':False,'humanAcceptance':'not_performed'}


def additional_joint_findings(joint,directory):
    """Use actual additional criticism, never additional approval or old inputs."""
    directory=Path(directory).resolve();findings=[];reports=[]
    for path in sorted((directory/'additional-reviews').glob('*-review.json')):
        value=json.loads(path.read_text());snapshot=(path.parent/value['inputFile']).resolve()
        if not snapshot.is_relative_to(path.parent.resolve())or not snapshot.is_file():
            raise ValueError('额外内容审阅缺少本目录内的实际输入快照。')
        original=json.loads(snapshot.read_text())
        keys=('lessonId','planRevision','teachingRequirements','pages','courseAgreements')
        if any(original.get(key)!=joint.get(key)for key in keys):continue
        if value.get('reviewer',{}).get('kind')not in {'independent_agent','authoring_agent'}:
            raise ValueError('额外内容审阅须如实标明审阅来源。')
        review=validate_joint_annotation_review(value['review'],joint)
        if not review['issues']:continue
        reports.append(str(path))
        findings.extend({**issue,'additionalReviewFile':str(path)}for issue in review['issues'])
    return findings,reports


def assign_historical_review_units(joint,payload,directory):
    """Review every old finding in its owning unit; retain all current global content."""
    pages={page['unitId']:page['page_id']for page in joint['pages']}
    assigned={page:[]for page in pages.values()};observations={unit:[]for unit in pages};coverage=[]
    for index,row in enumerate(payload.get('historicalIndependentObservations',[])):
        unit=row.get('unitId')
        if unit not in pages:raise ValueError('历史讲稿审阅无法对应实际教学单元，不能遗漏该记录。')
        offset=len(observations[unit]);observations[unit].append(copy.deepcopy(row))
        coverage.append({'kind':'historicalIndependentObservations',
            'index':index,'unitRecordIndex':offset,'unitId':unit,'page':pages[unit]})
    for record_index,row in enumerate(payload.get('actualPriorJointFindings',[])):
        for issue_index,issue in enumerate(row['issues']):
            if issue.get('page')not in assigned:raise ValueError('历史联合审阅问题无法对应实际页面，不能遗漏该问题。')
            assigned[issue['page']].append((record_index,issue_index))
            coverage.append({'kind':'actualPriorJointFindings','recordIndex':record_index,
                'issueIndex':issue_index,'page':issue['page']})
    units={}
    for unit,page in pages.items():
        prior=[]
        for record_index,row in enumerate(payload.get('actualPriorJointFindings',[])):
            prior.append({**copy.deepcopy(row),'issues':[copy.deepcopy(issue)for issue_index,issue in enumerate(row['issues'])
                if(record_index,issue_index)in assigned[page]]})
        units[page]={'historicalIndependentObservations':observations[unit],'actualPriorJointFindings':prior}
    # Verify exact original values and order within each original history stream.
    restored=sorted((row['index'],units[row['page']]['historicalIndependentObservations'][row['unitRecordIndex']])
        for row in coverage if row['kind']=='historicalIndependentObservations')
    if [record for _index,record in restored]!=payload.get('historicalIndependentObservations',[]):
        raise ValueError('历史讲稿意见分配后未完整保留原记录。')
    for record_index,row in enumerate(payload.get('actualPriorJointFindings',[])):
        original=[(issue_index,issue)for issue_index,issue in enumerate(row['issues'])]
        restored=[]
        for page in assigned:
            indices=[issue_index for owner,issue_index in assigned[page]if owner==record_index]
            restored.extend(zip(indices,units[page]['actualPriorJointFindings'][record_index]['issues']))
        if sorted(restored,key=lambda value:value[0])!=original:raise ValueError('历史联合意见分配后未完整保留原问题。')
    write_json(Path(directory)/'complete-historical-review-assignment.json',{
        'allOriginalHistoricalRecordsRetained':True,'allOriginalJointFindingsAssigned':True,
        'allCurrentLectureUnitsProvidedForEveryReview':True,'assignments':coverage,
        'policy':'complete_current_lecture_global_context_plus_complete_history_for_each_owning_unit'})
    return units


def review_current_joint_units(joint,payload,shared,common_prompt,gateway,directory,*,unit_history=None):
    """Keep the full lecture visible; validate each actual current unit separately."""
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    reference_ids={}
    for identifier in shared['sourceReferenceRegistry']:
        original=restore_joint_review_input({**shared,'completeReviewInput':{'$source':identifier}})
        reference_ids[json.dumps(original,ensure_ascii=False,sort_keys=True)]=identifier
    def current_unit(value):
        if isinstance(value,list):return [current_unit(item)for item in value]
        if not isinstance(value,dict):return value
        if {'sourceId','spanId','quote'}<=value.keys():
            key=json.dumps(value,ensure_ascii=False,sort_keys=True)
            if key in reference_ids:return {'$source':reference_ids[key]}
        return {key:current_unit(item)for key,item in value.items()}
    common=SHARED_COMPACT_JSON_HEADER+common_prompt
    combined={key:[]for key in ('reviewedPages','reviewedClaimIds','reviewedSentenceIds','objectAssessments','issues','uncertainties')}
    actual_files=[]
    for page in joint['pages']:
        folder=directory/'unit-reviews'/f'page-{page["page_id"]:03d}';folder.mkdir(parents=True,exist_ok=True)
        identity={'completeActualGlobalInput':payload,'currentTargetPage':page['page_id']}
        identity_file=folder/'actual-global-and-target-input.json';review_file=folder/'review.json';result=None
        actual_registry=shared
        registry_file=directory.parent/'shared-current-lecture-input.json'
        if not registry_file.is_file():registry_file=None
        caches=[folder,*directory.parent.parent.glob(f'run-*/independent-review/unit-reviews/page-{page["page_id"]:03d}')]
        for cache in sorted(set(caches),key=lambda path:path.stat().st_mtime_ns,reverse=True):
            old_input=cache/'actual-global-and-target-input.json';old_review=cache/'review.json'
            if not old_input.is_file()or not old_review.is_file()or json.loads(old_input.read_text())!=identity:continue
            saved=json.loads(old_review.read_text())
            if saved.get('reviewModel')!=gateway.settings.gateway_model or saved.get('independentModelReviewPerformed')is not True:continue
            if (saved.get('sourceFindingsIndependentlyVerified')or saved.get('findingsIndependentlyVerified'))and not source_verification_is_current(saved):continue
            if (any(issue.get('checkId')=='Q03'for issue in saved.get('issues',[]))
                    and saved.get('sourceScopePolicy')!=SOURCE_SCOPE_POLICY):continue
            try:result=validate_joint_annotation_review(saved,{'pages':[page]})
            except ValueError:continue
            for filename in ('shared-current-lecture-input.json','shared-original-review-input.json'):
                original_registry=cache.parents[2]/filename
                if original_registry.is_file():
                    actual_registry=json.loads(original_registry.read_text());registry_file=original_registry;break
            write_json(folder/'restored-actual-unit-review.json',{'source':str(old_review),
                'completeGlobalAndTargetInputExactlyMatched':True,'scope':'actual_same_input_model_review_reuse'})
            break
        write_json(identity_file,identity)
        from .mooc_operation_checks import _numeric_values
        target={**({'completeHistoryForCurrentUnit':unit_history[page['page_id']]}if unit_history is not None else{}),
            'currentTargetUnit':current_unit(page),
            'actualStructuredNumericValuesByObject':{obj['id']:_numeric_values(obj.get('semanticValues',{}))
                for obj in page['visualObjects']}}
        request=(common+'\nCURRENT AUTHORITATIVE TARGET: '+
            'Read this current unit in the COMPLETE lecture context above. Report reviewed IDs and findings '
            'ONLY for this target page. Check global terminology, actual preceding content and sources as '
            'needed, but locate every reported issue in this CURRENT unit. Historical quotations are older '
            'observations; never substitute them for the actual target text below. Resolve $source records '
            'using the full registry above. Every current sentence and object is provided below.\n'
            +json.dumps(target,ensure_ascii=False))
        if result is None:
            failed_field=None
            for attempt in range(1,5):
                options={'response_schema':joint_annotation_review_schema({'pages':[page]}),'max_output_tokens':2500,
                    'sampling_profile':'grounded-vision-review'}
                if (os.environ.get('SMARTCOURSE_LLAMA_CONTEXT_MESSAGES_URL')
                        and os.environ.get('SMARTCOURSE_LLAMA_CONTEXT_MESSAGES_URL')==getattr(gateway.settings,'gateway_url',None)):
                    options['context_prefix_characters']=len(common)
                actual_request=request+'\n'+SOURCE_SCOPE_INSTRUCTIONS+('\nFor every issue use ONE current record ID in location and ONE '
                    'literal contiguous substring of that record in currentQuote. Never join two quotations '
                    'with an ellipsis; report separate records as separate issues. A brief preview of examples '
                    'actually planned in this lecture is allowed; distinguish a preview from teaching an '
                    'unintroduced later concept. Identify concrete teaching defects rather than optional style preferences. '
                    'A sentence confirmed correct belongs in reviewedSentenceIds; never put a correct observation '
                    'in issues with a correction saying no correction is needed. Use issues=[] when there is no actual defect.')
                if attempt>1:
                    actual_request+='\nThe previous response failed validation. Return fresh COMPLETE coverage; '
                    actual_request+='the complete current records above remain authoritative.'
                    if failed_field:actual_request+=' First actual validation defect: '+json.dumps(failed_field,ensure_ascii=False)
                location=folder/f'attempt-{attempt:02d}'
                write_json(folder/f'attempt-{attempt:02d}-input.json',{'prompt':actual_request,'options':options,
                    'completeLectureContextRetained':True,'currentTargetPage':page['page_id']})
                try:
                    raw=gateway.respond_json(actual_request,json_retries=0,json_record_dir=location,**options)
                    write_json(folder/f'attempt-{attempt:02d}-actual-response.json',raw)
                    result=validate_joint_annotation_review(raw,{'pages':[page]})
                    write_json(folder/'validation.json',{'passed':True,'attempts':attempt,
                        'model':gateway.settings.gateway_model,'scope':'actual_current_unit_in_full_lecture_context'})
                    break
                except (GatewayError,ValueError,TypeError,KeyError)as error:
                    write_json(folder/'validation.json',{'passed':False,'attempts':attempt,'message':str(error),
                        'scope':'actual_current_unit_in_full_lecture_context'})
                    if attempt==4 or 'exceed_context_size'in str(error):raise ValueError(str(error))from error
                    failed_field=None
                    prefix='共同分镜审阅覆盖或当前引用不完整：'
                    if str(error).startswith(prefix):
                        defects=json.loads(str(error)[len(prefix):])
                        if defects:
                            failed_field={key:defects[0][key]for key in ('field','issueIndex','location','requirement')if key in defects[0]}
            result.update(independentModelReviewPerformed=True,reviewModel=gateway.settings.gateway_model,
                sourceScopePolicy=SOURCE_SCOPE_POLICY)
        result=resolve_review_source_aliases(result,actual_registry,registry_file,actual_page=page)
        if any(finding_requires_independent_verification(issue,page)for issue in result['issues'])and not source_verification_is_current(result):
            result=adjudicate_source_findings(result,page,shared,common,gateway,folder/'independent-source-verification')
        write_json(review_file,result)
        for key in combined:combined[key].extend(copy.deepcopy(result[key]))
        actual_files.append(str(review_file))
    result=validate_joint_annotation_review(combined,joint)
    unique=[]
    for issue in result['issues']:
        if issue not in unique:unique.append(issue)
    result.update(issues=unique,unitReviewFiles=actual_files,completeGlobalContextProvidedForEveryUnit=True,
        independentModelReviewPerformed=True,reviewModel=gateway.settings.gateway_model)
    if unit_history is not None:
        result.update(allHistoricalObservationsAssignedToOwningUnits=True,
            historicalAssignmentFile=str(directory/'complete-historical-review-assignment.json'))
    write_json(directory/'all-current-units-review.json',result)
    return result


def review_joint_plan_before_media(joint,gateway,directory,progress=None):
    """Reject contradictions in the actual joint data before rendering any media."""
    from .mooc_joint_plan import repair_joint_plan
    from .mooc_script_review import historical_lecture_reviews,HISTORICAL_REVIEW_RULE
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    accepted=directory/'accepted-review.json';identity_file=directory/'accepted-input.json'
    historical=historical_lecture_reviews(joint,directory.parent)
    historical_file=directory/'accepted-historical-review-input.json'
    extra,_=additional_joint_findings(joint,directory)
    if (not extra and accepted.is_file()and identity_file.is_file()and json.loads(identity_file.read_text())==joint
            and historical_file.is_file()and json.loads(historical_file.read_text())==historical):
        cached=validate_joint_annotation_review(json.loads(accepted.read_text()),joint)
        if (not cached['issues']and cached.get('independentModelReviewPerformed')is True
                and joint_source_verifications_are_current(cached)):return joint
    history_path=directory.parent/'pre-render-joint-repair-history.json'
    history=json.loads(history_path.read_text())if history_path.is_file()else[]
    for attempt in range(4):
        historical=historical_lecture_reviews(joint,directory.parent)
        run=directory/f'run-{len(list(directory.glob("run-*")))+1:03d}';run.mkdir()
        if progress:progress({'step':'在生成画面前审阅实际论述、逐句讲稿、对象数值和动作的一致性','attempt':attempt+1})
        payload={'teachingRequirements':joint['teachingRequirements'],'agreements':joint['courseAgreements'],
            'actualPreviousContent':joint['previousContent'],
            'reservedFutureConcepts':joint['courseContext'].get('reservedFutureConcepts',[]),
            'historicalIndependentObservations':historical,
            **({'actualPriorJointFindings':[{'review':record['actualIndependentReview'],'issues':record['issues']}
                for record in history]}if history else{}),
            'actualTeachingUnits':joint['pages']}
        recorded=None;recorded_source=None
        # An actual incomplete response is only a draft for field repair.
        # Exact complete inputs, including historical observations, must match.
        for previous in sorted(directory.glob('run-*'),key=lambda path:path.stat().st_mtime_ns,reverse=True):
            actual_input=previous/'actual-joint-input.json'
            if not actual_input.is_file()or json.loads(actual_input.read_text())!=payload:continue
            for source in sorted(previous.glob('independent-review/runs/run-*/attempt-*-candidate.json'),
                    key=lambda path:path.stat().st_mtime_ns,reverse=True):
                candidate=json.loads(source.read_text())
                if not isinstance(candidate,dict):continue
                required=set(joint_annotation_review_schema(joint)['required'])
                if set(candidate)=={'/'+key for key in required}:
                    normalized={key[1:]:item for key,item in candidate.items()}
                    normalization=run/'actual-recorded-field-name-normalization.json'
                    write_json(normalization,{'originalResponse':str(source),'originalValue':candidate,
                        'normalizedValue':normalized,'operation':'remove_one_leading_slash_from_exact_known_field_names',
                        'reviewCoverageAdded':False,'acceptance':'not_approved'})
                    candidate=normalized;source=normalization
                if required<=candidate.keys():recorded=candidate;recorded_source=source;break
            if recorded is not None:break
        write_json(run/'actual-joint-input.json',payload)
        shared=share_joint_review_input(payload)
        write_json(run/'shared-original-review-input.json',shared)
        write_json(run/'source-reference-roundtrip-check.json',{
            'reconstructedInputExactlyMatchesOriginal':restore_joint_review_input(shared)==payload,
            'originalInputFile':str(run/'actual-joint-input.json'),
            'originalRecordOccurrences':shared['recordOccurrences'],
            'uniqueSourceReferences':len(shared['sourceReferenceRegistry']),
            'uniqueReviewFindings':len(shared['reviewFindingRegistry']),
            'teachingOrSourceTextRemoved':False,'scope':'input_representation_only_not_course_acceptance'})
        def read_model_review():
            current_payload={key:value for key,value in payload.items()
                if key not in {'historicalIndependentObservations','actualPriorJointFindings'}}
            current_shared=share_joint_review_input(current_payload)
            write_json(run/'shared-current-lecture-input.json',current_shared)
            unit_history=assign_historical_review_units(joint,payload,run/'independent-review')
            common_prompt=(
            'Independently inspect ALL actual jointly planned annotations before any PPT or animation is generated. '
            'These are real generated text and structured data, NOT rendered images; do not approve visual readability or final media. '
            'Return JSON {"reviewedPages":[],"reviewedClaimIds":[],"reviewedSentenceIds":[], '
            '"objectAssessments":[{"objectId":"exact actual ID","containsInstructionalNumericData":true,'
            '"observation":"actual instructional values or explanation of a nonnumeric object"}],'
            '"issues":[{"page":1,"checkId":"Q06","location":"actual claim/object/sentence/action ID and field",'
            '"currentQuote":"verbatim text in that CURRENT actual record",'
            '"message":"actual contradiction or omission","correction":"specific correction preserving valid content"}],"uncertainties":[]}. '
            'Read every spoken sentence, claim, object and action. Claims must express the actual approved narration, '
            'not introduce broader assertions or unsupported assumptions. In particular, a pair of invented regression '
            'examples does not prove linearity, monotonicity or a prediction rule; do not extrapolate without a declared rule. '
            'Check actual source quotations and their original scope, canonical terms, previous content and numerical units. '
            'For each object distinguish instructional numerical data from pure layout coordinates, identifiers and ordering. '
            'Unspecified symbols such as x_i, n, f and ŷ are not concrete numerical example values; do not invent '
            'values to fill a symbolic definition. Explicit digit category codes are concrete teaching data even '
            'though the codes are not continuous numerical quantities. '
            'Every actual numerical case must be fully represented in semanticValues with clear units and meanings; '
            'descriptive prose alone cannot support actual parameter editing. Check ALL values against the narration and labels. '
            'Check that every sentence has appropriate actual objects and planned states, all promised examples are present, '
            'every action matches its spoken cue, before/after states are coherent, and a question has its correct answer. '
            'Report duplicate question passages, repetition replacing explanation, future-topic leakage and unsupported claims. '
            'Read the full narration as ready-to-teach speech. Reject copied editorial instructions, production '
            'notes or requests to a writer appearing inside the spoken lesson; assess their meaning in context, '
            'not a keyword ban on legitimate teaching such as keeping a numerical assumption fixed. '
            'Verify substantive explanations and actual questions with answers. Distinguish categorical INPUT '
            'attributes from the supervised TARGET label: encoding a target does not make it a known input '
            'for prediction of that same unknown target. All case assumptions and units must remain explicit. '
            'An issue or uncertainty must identify an actual current record ID and quote its exact current text. '
            'Historical comments guide inspection; historical quotations are not current defects unless present in that current record. '
            'Use the exact canonical response field names without leading slashes. '
            'Resolve every $source in completeReviewInput using sourceReferenceRegistry, and every $finding '
            'using reviewFindingRegistry. Those registries contain the complete original records, including '
            'source quotations, positions and full corrections. Resolve $text using originalTextRegistry; '
            'every full original string, including its spaces and line breaks, is retained there. '
            'Repeated records are stored once; inspect the resolved complete input and every actual teaching unit. '
            'Keep real teaching facts and declared example assumptions. Source quotations do not themselves establish correctness. '
            'Do not remove valid required teaching, invent sources or mark any actual image/audio/video as reviewed.\n'
            +HISTORICAL_REVIEW_RULE+'\n'
            +'\nEvery CURRENT lecture unit is provided globally below. Complete historical observations '
            'and earlier joint findings for the target unit are supplied with that target. Each historical '
            'record is assigned to its owning unit and all ten units are reviewed; no historical record is omitted. '
            'Compare old findings against the CURRENT actual text, never treat a corrected old draft as the current lesson.\n'
            +json.dumps(current_shared,ensure_ascii=False))
            return review_current_joint_units(joint,payload,current_shared,common_prompt,gateway,run/'independent-review',unit_history=unit_history)
        additional,additional_files=additional_joint_findings(joint,directory)
        if additional:
            original=json.loads(Path(additional_files[0]).read_text())
            review=validate_joint_annotation_review(copy.deepcopy(original['review']),joint)
            review.update(issues=additional,reviewer=original['reviewer'],additionalReviewFiles=additional_files,
                independentModelReviewPerformed=False,
                reviewOrigin='actual_additional_criticism_only_new_independent_model_review_required_after_repair')
        else:
            review=read_model_review()
            review.update(independentModelReviewPerformed=True,reviewModel=gateway.settings.gateway_model)
        write_json(run/'review.json',review)
        if not review['issues']:
            for record in history:
                if record.get('acceptance')=='pending_reinspection':
                    record.update(acceptance='resolved_after_new_independent_joint_review',
                        actualReinspection=str(run/'review.json'))
            if history:write_json(history_path,history)
            write_json(identity_file,joint);write_json(historical_file,historical);write_json(accepted,review);return joint
        if attempt==3:raise ValueError('共同分镜的论述、讲稿、数值或动作仍有未处理问题，不能继续生成画面。')
        before=copy.deepcopy(joint);joint=repair_joint_plan(joint,review['issues'],gateway,run/'localized-repair')
        history.append({'actualIndependentReview':str(run/'review.json'),'before':before,'after':copy.deepcopy(joint),
            'issues':review['issues'],'scope':'actual_joint_annotations_before_media','acceptance':'pending_reinspection'})
        write_json(history_path,history)
    raise ValueError('共同分镜尚未通过生成前审阅。')


def inspect_teaching_page(joint, page, actual_page, image, gateway, directory, group):
    from .authoring_gateway import independent_review_route,independent_response_identity,independent_identity_matches,archive_prior_review_records
    route=independent_review_route(gateway)
    ids=REVIEW_GROUPS[group];directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    context=page_context(joint,page['page_id'])
    parent_images=[];needed=set()
    if group=='source_and_math':
        for sentence in page['sentences']:
            for reference in sentence.get('previousReferences',[]):
                if set(reference['aspects'])&{'layout','labels','color'}:
                    needed.update((reference['lessonId'],location['page']) for location in reference['locations'])
        for lid,pid in sorted(needed):
            parent=next((entry for entry in context['actualPreviousContent'] if entry['lessonId']==lid),None)
            original=next((p for p in (parent or {}).get('actualPages',[]) if p['page_id']==pid),None)
            image_path=Path((original or {}).get('actualPptImage',''))
            if not image_path.is_file():raise ValueError('前置位置、标签或颜色引用缺少实际课件画面：'+lid+' 第 '+str(pid)+' 页。')
            parent_images.append({'lessonId':lid,'page':pid,'image':str(image_path),'sourceTaskId':parent['sourceTaskId']})
    identity={'reviewProtocolVersion':3,'independentReviewRoute':route,'teachingContext':context,'actualPage':actual_page,'reviewGroup':group,
        'actualPredecessorPageImages':parent_images}
    request_file=directory/'actual-review-input.json';cached_file=directory/'accepted-review.json'
    image_snapshot=directory/'actual-ppt-image.png'
    source_files={u['id']:Path(u['path']) for u in context['actualSourceUnits'] if u.get('path') and Path(u['path']).is_file()} if group=='source_and_math' else {}
    if group=='source_and_math':
        source_files.update({u['id']+'-locations':Path(u['locationCatalog']) for u in context['actualSourceUnits']
                             if u.get('locationCatalog') and Path(u['locationCatalog']).is_file()})
    source_files.update({f'parent-{p["lessonId"]}-page-{p["page"]}':Path(p['image']) for p in parent_images})
    source_snapshots={key:directory/'source-inputs'/(key.replace(':','-')+path.suffix) for key,path in source_files.items()}
    if request_file.is_file() and cached_file.is_file() and json.loads(request_file.read_text())==identity:
        cached=json.loads(cached_file.read_text())
        same_image=not image or image_snapshot.is_file() and image_snapshot.read_bytes()==Path(image).read_bytes()
        same_sources=all(source_snapshots[key].is_file() and source_snapshots[key].read_bytes()==path.read_bytes() for key,path in source_files.items())
        if (not cached.get('issues') and same_image and same_sources
                and cached.get('independentReviewRoute')==route
                and independent_identity_matches(cached,route,require_root=group=='source_and_math',rejection_directory=directory)):
            return {**cached,'reusedAfterActualInputComparison':True,'reuseMethod':'identical_teaching_inputs_source_file_bytes_and_actual_ppt_image_bytes'}
    expected_claims={c['id'] for c in context['currentTeachingUnit']['claims']}
    expected_sentences={s['id'] for s in page['sentences']}
    expected_objects={o['id'] for o in page['visualObjects']}
    source_images=[]
    if group=='source_and_math':
        import fitz
        seen=set()
        for source in context['actualSourceUnits']:
            path=Path(source.get('path',''));number=source.get('page')
            if path.suffix.lower()!='.pdf' or not isinstance(number,int):continue
            if (str(path),number) in seen:continue
            seen.add((str(path),number))
            with fitz.open(path) as document:
                if not 1<=number<=len(document):raise ValueError('实际来源 PDF 页码不存在。')
                dest=directory/f'source-page-{len(source_images)+1:03d}.png'
                document[number-1].get_pixmap(matrix=fitz.Matrix(1.5,1.5),alpha=False).save(dest)
            source_images.append({'sourceId':source['id'],'path':str(path),'page':number,'image':str(dest)})
    def validate(value):
        if not isinstance(value,dict) or value.get('page_id')!=page['page_id']:
            raise ValueError('审阅必须对应当前实际页面。')
        if set(value.get('checkedCriteria',[]))!=set(ids):raise ValueError('审阅没有覆盖本次全部要求。')
        if set(value.get('reviewedClaimIds',[]))!=expected_claims:raise ValueError('审阅遗漏了实际教学论述。')
        if set(value.get('reviewedSentenceIds',[]))!=expected_sentences:raise ValueError('审阅遗漏了逐句讲稿。')
        if group=='source_and_math' and set(value.get('reviewedSourceIds',[]))!={u['id'] for u in context['actualSourceUnits']}:
            raise ValueError('来源审阅没有覆盖本页引用的全部实际材料。')
        if group=='actual_slide_image' and set(value.get('reviewedObjectIds',[]))!=expected_objects:
            raise ValueError('实际页面审阅遗漏了教学对象。')
        issues=value.get('issues')
        if not isinstance(issues,list):raise ValueError('审阅必须返回逐项问题清单。')
        for issue in issues:
            if issue.get('checkId') not in ids or not issue.get('message') or not issue.get('correction'):
                raise ValueError('问题必须明确对应检查项、实际位置及修订方式。')
            if not issue.get('location'):raise ValueError('审阅问题必须定位到实际句子、对象、来源或画面。')
        if value.get('uncertainties'):
            issues.extend({'checkId':ids[0],'location':u.get('location','current page') if isinstance(u,dict) else 'current page',
                'message':u.get('message',str(u)) if isinstance(u,dict) else str(u),'correction':'Retrieve the missing actual material or inspect the unreadable region.'}
                for u in value['uncertainties'])
        mathematical=[]
        for statement in value.get('mathematicalChecks',[]):
            result=inspect_math_statement(statement);mathematical.append(result)
            if not result['passed']:
                issues.append({'checkId':'Q06','location':statement.get('location','actual mathematical statement'),
                    'message':'实际数学关系未通过独立计算：'+str(result['difference']),
                    'correction':'Correct the expression, claimed value or missing conditions, then regenerate all linked content.'})
        if group=='source_and_math' and value.get('actualMathPresent') is True and not mathematical:
            raise ValueError('实际课件或讲稿含数学关系，但没有提供独立计算检查。')
        return {**value,'issues':issues,'independentMathematicalChecks':mathematical,'actualSourcePageImages':source_images,
                'actualPredecessorPageImages':parent_images,
                'inspectionMethod':group,'actualImageReviewed':bool(image)}
    prompt=(
        'You are an INDEPENDENT MOOC reviewer, not the page generator. Review every actual claim and spoken sentence. '
        'Return JSON {"page_id":'+str(page['page_id'])+',"checkedCriteria":[],"reviewedClaimIds":[],"reviewedSentenceIds":[],"reviewedObjectIds":[],"reviewedSourceIds":[], '
        '"issues":[{"checkId":"Q03","location":"specific claim/sentence/object/source/frame",'
        '"message":"specific actual defect","correction":"actionable localized correction"}],'
        '"uncertainties":[],"actualMathPresent":false,"mathematicalChecks":[{"id":"math1",'
        '"location":"actual equation or spoken calculation","left":"Python-style pure mathematical expression",'
        '"right":"claimed equivalent expression or value","bindings":{},"assumptions":{}}]}. '
        'No self-score or generic approval. Source quotations alone do not establish conceptual correctness. '
        'Check actual source support, assumptions, mathematical conditions, prerequisite meanings, canonical symbols, '
        'cases, scope, omissions, sound explanation, repeated slide-reading and the exact visual state each sentence refers to. '
        'For image review inspect the REAL rendered page for unreadable labels, overlap, absent diagrams, wrong numbers, '
        'different color meanings, missing referenced objects and reserved presentation regions. '
        'For references to previous visual positions, labels or colors, compare the attached ACTUAL predecessor page images '
        'with the current narration and figure; planned descriptions alone do not establish where an object really appeared. '
        'Record uncertainty as an unresolved issue. For EVERY mathematical relation actually present, provide an independently '
        'computable equality/derivative check and explicit assumptions. Do not add easy unrelated calculations. '
        'Use numeric literals, variables, arithmetic, Matrix, diff, Sum and standard mathematical functions; no Python execution. '
        'For non-computational mathematical claims inspect the source argument and report unsupported proof steps as issues.\n'
        'Hand-chosen numerical examples are legitimate when explicitly declared as example data or assumptions and '
        'their calculations satisfy the source relationship. Do not demand that those chosen constants occur in the book. '
        'Standard synonyms and equivalent translations are allowed; evaluate meaning and conditions. '
        'For Manim pages, the PPT image is a retained keyframe; time-dependent states are separately reviewed on actual animation frames. '
        'Do not demand mutually exclusive intermediate states simultaneously in a static keyframe. Check its correspondence, '
        'labels and static annotations; report inconsistencies with the specified teaching sequence.\n'
        +json.dumps({'requiredChecks':{q:CHECKS[q][0] for q in ids},
            'reviewGroup':group,'completeRelevantTeachingContext':context,'actualPptPage':actual_page,
            'actualSourcePageImages':source_images,'actualPredecessorPageImages':parent_images},ensure_ascii=False))
    result=checked_json(gateway,prompt,validate,directory/'model-requests',
        image_paths=([image] if image else [])+[s['image'] for s in source_images]+[p['image'] for p in parent_images] or None,max_output_tokens=6000)
    result['independentReviewRoute']=route
    result['independentReviewIdentity']=independent_response_identity(gateway,directory/'model-requests',require_root=group=='source_and_math')
    if not result['issues']:
        archive_prior_review_records(directory,[request_file,cached_file,image_snapshot,directory/'source-inputs'])
        write_json(request_file,identity);write_json(cached_file,result)
        if image:image_snapshot.write_bytes(Path(image).read_bytes())
        for key,path in source_files.items():
            source_snapshots[key].parent.mkdir(exist_ok=True);source_snapshots[key].write_bytes(path.read_bytes())
    return result


def inspect_complete_lecture(joint, actual_structure, gateway, directory):
    from .authoring_gateway import independent_review_route,independent_response_identity,independent_identity_matches,archive_prior_review_records
    route=independent_review_route(gateway)
    ids={'Q02','Q04','Q05','Q08'}
    expected={p['page_id'] for p in joint['pages']}
    def validate(value):
        if not isinstance(value,dict) or set(value.get('reviewedPages',[]))!=expected or set(value.get('checkedCriteria',[]))!=ids:
            raise ValueError('整讲审阅必须读取全部页面并覆盖衔接、术语、范围和解释。')
        if not isinstance(value.get('issues'),list):raise ValueError('整讲审阅必须提供具体问题清单。')
        for issue in value['issues']:
            if issue.get('checkId') not in ids or not issue.get('location') or not issue.get('message') or not issue.get('correction'):
                raise ValueError('整讲问题必须定位到具体讲稿、页面、概念或案例。')
        if value.get('uncertainties'):
            value['issues'].extend({'checkId':'Q08','location':'whole lecture',
                'message':str(u),'correction':'Inspect the specified missing context before approval.'} for u in value['uncertainties'])
        return value
    prompt=(
        'Read this ENTIRE actual lecture, not isolated pages. Independently review the complete learning sequence. '
        'Return JSON {"reviewedPages":[],"checkedCriteria":["Q02","Q04","Q05","Q08"],'
        '"issues":[{"checkId":"Q08","location":"specific pages/sentences/case",'
        '"message":"actual defect","correction":"localized actionable correction"}],"uncertainties":[]}. '
        'Check prerequisite meanings against ACTUAL previous content, consistent symbols and cases, '
        'missing foundational explanations, jumps in reasoning, unexplained assumptions, repeated narration, '
        'slide-reading instead of teaching, omitted examples, objective coverage and future-topic leakage. '
        'Read every supplied page script fully. Do not equate a concept mention with a sufficient explanation. '
        'Record uncertainties as unresolved issues.\n'+json.dumps({
            'requirements':joint['teachingRequirements'],'agreements':joint['courseAgreements'],
            'providedSummaryToCheckAgainstEveryActualPage':joint.get('ownerSummary'),
            'previousContent':joint['previousContent'],
            'reservedFutureConcepts':joint.get('courseContext',{}).get('reservedFutureConcepts',[]),
            'pages':[{'page':p['page_id'],'title':p['title'],'purpose':p['purpose'],
                'sentences':[{'id':s['id'],'text':s['text']} for s in p['sentences']]} for p in joint['pages']],
            'actualPptPages':[{'page':p['page_id'],'title':p['title'],'text':p.get('key_points',[])} for p in actual_structure['pages']]},
            ensure_ascii=False))
    cached_file=Path(directory)/'complete-lecture-review.json'
    if cached_file.is_file():
        cached=json.loads(cached_file.read_text())
        identity=cached.get('independentReviewIdentity')or{}
        original_input=Path(identity.get('gatewayResponse','')).parent.parent/'input.json'
        if (not cached.get('issues') and original_input.is_file()
                and json.loads(original_input.read_text())=={'prompt':prompt,'options':{'max_output_tokens':5000}}
                and independent_identity_matches(cached,route,rejection_directory=directory)):
            result=validate(copy.deepcopy(cached))
            result.update(reusedAfterActualInputComparison=True,
                reuseMethod='identical_complete_lecture_prompt_options_and_verified_actual_independent_response',
                actualOriginalCompleteInput=str(original_input))
            return result
    result=checked_json(gateway,prompt,validate,Path(directory)/'whole-lecture-requests',max_output_tokens=5000)
    result['independentReviewRoute']=route
    result['independentReviewIdentity']=independent_response_identity(gateway,Path(directory)/'whole-lecture-requests')
    return result


def review_lecture_content(joint, actual_structure, page_images, gateway, root, revision=0):
    root=Path(root);directory=root/'mooc-checks/content';directory.mkdir(parents=True,exist_ok=True)
    report=pending_report(root.name,revision);issues=[]
    actual={p['page_id']:p for p in actual_structure['pages']}
    by_page={}
    for page in joint['pages']:
        pid=page['page_id'];reviews=[]
        for group in REVIEW_GROUPS:
            review=inspect_teaching_page(joint,page,actual[pid],page_images[pid-1] if group in {'actual_slide_image','source_and_math'} else None,
                gateway,directory/f'page-{pid:03d}'/group,group)
            write_json(directory/f'page-{pid:03d}'/(group+'.json'),review)
            reviews.append(review);issues.extend({**issue,'page':pid} for issue in review['issues'])
        by_page[str(pid)]=reviews
    complete=inspect_complete_lecture(joint,actual_structure,gateway,directory)
    issues.extend(complete['issues'])
    write_json(directory/'complete-lecture-review.json',complete)
    write_json(directory/'page-reviews.json',by_page)
    inspected=[root/'s1/generated.pptx',root/'s1/course_structure.json',root/'s1/mooc/joint-plan.json',
               directory/'page-reviews.json',directory/'complete-lecture-review.json',*map(Path,page_images)]
    inspected.extend(sorted({Path(unit['path']).resolve() for unit in joint['sourceMaterials']
        if unit.get('path') and Path(unit['path']).is_file()}))
    inspected.extend(sorted({Path(unit['locationCatalog']).resolve() for unit in joint['sourceMaterials']
                             if unit.get('locationCatalog') and Path(unit['locationCatalog']).is_file()}))
    inspected.extend(sorted({Path(parent['image']).resolve() for reviews in by_page.values() for review in reviews
        for parent in review.get('actualPredecessorPageImages',[])}))
    for identifier in {'Q02','Q03','Q04','Q05','Q06','Q07','Q08','Q09'}:
        own=[issue for issue in issues if issue['checkId']==identifier]
        report['checks'][identifier]=check_record(identifier,'failed' if own else 'passed',
            method='independent_source_math_teaching_and_actual_page_review',artifacts=inspected,
            issues=own,measurements={'reviewedPages':len(joint['pages']),'generatedContentSelfScoresUsed':False})
    report.update(status='failed' if issues else 'content_visual_checks_passed',issues=issues)
    write_json(root/'mooc-checks/content-review.json',report)
    return report


def actual_frame_action_context(scene,execution,second):
    """Describe measured action progress without deciding visual acceptance."""
    by_id={step['id']:step for step in scene['steps']}
    if not by_id:
        if execution.get('events'):raise ValueError('Static scene has unexpected actual action events.')
        return {'completedActions':[],'inProgressActions':[],'notStartedActions':[],
            'lastSettledStoryboardState':{'staticObjects':scene['objects']},
            'judgement':'pending_independent_actual_image_inspection'}
    completed=[];active=[];pending=[]
    for event in execution.get('events',[]):
        step=by_id[event['id']]
        if float(event['actualEnd'])<=second+1e-7:
            completed.append({'id':event['id'],'expectedSettledState':step['after']})
        elif float(event['actualStart'])<=second+1e-7:
            span=float(event['actualEnd'])-float(event['actualStart'])
            active.append({'id':event['id'],'actualStart':event['actualStart'],
                'actualEnd':event['actualEnd'],'progressFraction':max(0.,min(1.,(second-event['actualStart'])/span)),
                'before':step['before'],'after':step['after']})
        else:pending.append({'id':event['id'],'actualStart':event['actualStart']})
    return {'completedActions':completed,'inProgressActions':active,'notStartedActions':pending,
        'lastSettledStoryboardState':completed[-1]['expectedSettledState']if completed else scene['steps'][0]['before'],
        'judgement':'pending_independent_actual_image_inspection'}


def animation_frame_response_schema(scene_id,frame_ids):
    """Only constrain response structure; actual visible defects remain model decisions."""
    defect={'type':'object','additionalProperties':False,
        'required':['objectIds','actionId','visualLayer','message','correction'],
        'properties':{'objectIds':{'type':'array','items':{'type':'string'}},
            'actionId':{'type':'string'},'visualLayer':{'enum':['animation_canvas','ppt_background','joint_teaching_content','unresolved']},
            'message':{'type':'string'},'correction':{'type':'string'}}}
    assessment={'type':'object','additionalProperties':False,
        'required':['frameId','status','observedState','reviewedTargetIds','defects'],
        'properties':{'frameId':{'enum':list(frame_ids)},'status':{'enum':['passed','failed','uncertain']},
            'observedState':{'type':'string'},'reviewedTargetIds':{'type':'array','items':{'type':'string'}},
            'defects':{'type':'array','items':defect}}}
    return {'type':'object','additionalProperties':False,'required':['sceneId','frameAssessments'],
        'properties':{'sceneId':{'const':scene_id},'frameAssessments':{'type':'array',
            'minItems':len(frame_ids),'maxItems':len(frame_ids),'items':assessment}}}


def inspect_animation_frames(scene, rendered, teaching_context, gateway, directory):
    from .authoring_gateway import independent_review_route,independent_response_identity,independent_identity_matches,archive_prior_review_records
    route=independent_review_route(gateway)
    require_root=bool(scene.get('steps')) or teaching_context.get('actualFinalLayout',{}).get('unitVisualKind')=='manim'
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    frames=[{'id':f.get('id',f'frame-{number:06d}'),**f} for number,f in enumerate(rendered['frames'],1)];reviews=[];issues=[]
    execution=json.loads(Path(rendered['renderedTiming']).read_text())
    timing=json.loads(Path(rendered['timing']).read_text())
    for first in range(0,len(frames),3):
        batch=frames[first:first+3]
        by_id={f['id']:f for f in batch}
        visible_events=[e for e in execution.get('events',[]) if e['actualStart']<=batch[-1]['time']]
        active_events=[e for e in visible_events if e['actualEnd']>=batch[0]['time']]
        active_events=active_events or visible_events[-1:]
        measured_timing={k:timing[k] for k in ('duration','source','steps','sentences','realSpeechMeasured') if k in timing}
        identity={'reviewProtocolVersion':6,'independentReviewRoute':route,'scene':scene,'context':teaching_context,'actualExecution':active_events,'timing':measured_timing,
            'frames':[{'id':f['id'],'time':f['time'],'path':f['image'],'bytes':Path(f['image']).stat().st_size,
                'modifiedNs':Path(f['image']).stat().st_mtime_ns,'reviewTargets':f.get('reviewTargets',[])} for f in batch]}
        batch_directory=directory/f'frames-{first:06d}';batch_directory.mkdir(exist_ok=True)
        request_file=batch_directory/'actual-input.json';review_file=batch_directory/'review.json'
        if (request_file.is_file() and review_file.is_file() and json.loads(request_file.read_text())==identity
                and json.loads(review_file.read_text()).get('independentReviewRoute')==route
                and independent_identity_matches(json.loads(review_file.read_text()),route,require_root=require_root,rejection_directory=batch_directory)):
            review=json.loads(review_file.read_text());reviews.append(review);issues.extend(review['issues'])
            if issues:break
            continue
        def validate(value):
            if not isinstance(value,dict) or value.get('sceneId')!=scene['sceneId'] or not isinstance(value.get('frameAssessments'),list):
                raise ValueError('动画视觉审阅必须对应实际场景并返回问题清单。')
            assessments=value['frameAssessments']
            if {a.get('frameId') for a in assessments}!=set(by_id) or len(assessments)!=len(by_id):
                raise ValueError('动画视觉审阅没有读取全部指定实际画面。')
            derived=[]
            for assessment in assessments:
                required_targets={target['id'] for target in by_id[assessment['frameId']].get('reviewTargets',[])}
                if required_targets and set(assessment.get('reviewedTargetIds',[]))!=required_targets:
                    raise ValueError('实际成片审阅遗漏了本画面对应该检查的语句或动作状态。')
                status=assessment.get('status');defects=assessment.get('defects')
                if status not in {'passed','failed','uncertain'} or not assessment.get('observedState') or not isinstance(defects,list):
                    raise ValueError('每张实际画面需要明确判定及可见文字、数值或状态记录。')
                if status=='passed' and defects:raise ValueError('画面仍有缺陷时不能同时标为通过；正确内容说明放在 observedState。')
                if status!='passed' and not defects:raise ValueError('未通过或不确定的画面需要定位实际问题。')
                for defect in defects:
                    if not defect.get('message') or not defect.get('correction'):raise ValueError('画面问题缺少具体修订方式。')
                    if teaching_context.get('actualFinalLayout') and defect.get('visualLayer')not in {'animation_canvas','ppt_background','joint_teaching_content','unresolved'}:
                        raise ValueError('最终画面问题须用 visualLayer 定位动画、课件背景、共同教学内容或未确定范围，不能交给无关生成器修改。')
                    derived.append({**defect,'frameId':assessment['frameId'],'time':by_id[assessment['frameId']]['time']})
            return {**value,'issues':derived,'reviewedFrameIds':list(by_id)}
        shared_prompt=(
            'Independently inspect these ACTUAL animation frames against the joint teaching storyboard and source conditions. '
            'Return JSON {"sceneId":"same ID","frameAssessments":[{"frameId":"exact supplied frame ID",'
            '"status":"passed|failed|uncertain","observedState":"actual visible labels, values, colors and changes",'
            '"reviewedTargetIds":["every supplied review target ID for this frame"],'
            '"defects":[{"objectIds":[],"actionId":"specific action","visualLayer":"animation_canvas|ppt_background|joint_teaching_content|unresolved","message":"actual defect",'
            '"correction":"specific code/visual correction"}]}]}. '
            'Check the beginning, middle and resulting states, not only the last frame. '
            'Check mathematical values and conditions, geometry, symbols, labels, direction, order, legibility, occlusion, '
            'missing visual explanations, visual references in the narration and continuity. '
            'Distinguish a deliberately not-yet-introduced object from an object missing when its sentence refers to it. '
            'Use each frame actionContext and its actual time. Before an action starts, evaluate its BEFORE state; '
            'do not demand objects that will be introduced by that later action. During a measured FadeIn/Create/Transform, '
            'partial opacity or strokes are valid intermediate states; evaluate the actual transition and inspect settled '
            'readability after completion. Wrong labels, values, geometry or motion remain defects during transitions. '
            'An image at exact action start is not the completed AFTER state. '
            'Ignore generator self-scores. Unreadable or uncertain content remains a defect. '
            'When actualFinalLayout is supplied, the image includes the native PPT background and its embedded animation. '
            'Locate each defect in visualLayer: animation_canvas for the actual animated drawing, ppt_background for '
            'static slide text/figures/layout, joint_teaching_content for incorrect spoken or shared teaching facts, '
            'and unresolved when its generator cannot be determined. Do not request animation code to edit static PPT text. '
            'When a frame is correct, set passed and defects=[]; put the actual positive observation in observedState.\n'
            +json.dumps({'sceneId':scene['sceneId'],'teachingContext':teaching_context,
                'storyboardObjects':scene['objects'],'storyboardActions':scene['steps'],
                'speechAlignmentOrExplicitProvisionalBudget':measured_timing},ensure_ascii=False)
            +'\nActual execution and frames for this request follow; apply the complete shared context above.\n')
        specific=json.dumps({'actualExecutionTiming':active_events,
            'actualFrames':[{'id':f['id'],'time':f['time'],'reviewTargets':f.get('reviewTargets',[]),
                'actionContext':actual_frame_action_context(scene,execution,f['time'])}for f in batch]},ensure_ascii=False)
        review=checked_json(gateway,shared_prompt+specific,
            validate,batch_directory/'model-requests',image_paths=[f['image']for f in batch],max_output_tokens=3000,
            context_prefix_characters=len(shared_prompt),context_images_in_prefix=False,
            response_schema=animation_frame_response_schema(scene['sceneId'],list(by_id)))
        review['independentReviewRoute']=route
        review['independentReviewIdentity']=independent_response_identity(gateway,batch_directory/'model-requests',require_root=require_root)
        archive_prior_review_records(batch_directory,[request_file,review_file])
        write_json(request_file,identity);write_json(review_file,review)
        reviews.append(review);issues.extend(review['issues'])
        write_json(directory/'review-progress.json',{'reviewedGroups':min(first+len(batch),len(frames)),
            'totalGroups':len(frames),'unresolvedIssues':len(issues)})
        if issues:break
    actual_reviewed_ids={identifier for review in reviews for identifier in review['reviewedFrameIds']}
    actual_reviewed_frames=[frame for frame in frames if frame['id']in actual_reviewed_ids]
    reviewed_count=len(actual_reviewed_frames)
    coverage=copy.deepcopy(rendered.get('frameCoverage',{}))
    if coverage:
        required=coverage.get('requiredVisualStateTargets',[])
        reviewed_targets={target['id'] for frame in actual_reviewed_frames for target in frame.get('reviewTargets',[])}
        required_done=bool(required) and {target['id']for target in required}==reviewed_targets
        coverage.update(allVisualGroupsReviewed=reviewed_count==coverage['visualGroups'] and not issues,
            allRequiredVisualStatesReviewed=required_done and not issues,reviewedGroups=reviewed_count,issues=issues,
            reviewedTargetIds=sorted(reviewed_targets))
        write_json(directory/'actual-frame-coverage-review.json',coverage)
    result={'sceneId':scene['sceneId'],'issues':issues,'reviews':reviews,'independentReviewRoute':route,
            'frameCoverage':coverage,'reviewedVisualGroups':reviewed_count,'totalVisualGroups':len(frames),
            'unreviewedFrameIds':[frame['id']for frame in frames if frame['id']not in actual_reviewed_ids],
            'method':'independent_actual_animation_frame_review','status':'failed' if issues else 'reviewed'}
    write_json(directory/'visual-review.json',result)
    return result
