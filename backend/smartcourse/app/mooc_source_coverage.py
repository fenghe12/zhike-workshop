"""Select actual indexed spans, independently review support, and retrieve gaps."""
from __future__ import annotations

from .authoring_gateway import authoring_gateway

import copy
import json
import re
from pathlib import Path

from .agent_request import checked_json
from .mooc_manim import write_json
from .mooc_sources import retrieve_units


def coverage_input_identity(value):
    result=copy.deepcopy(value)
    for unit in result.get('sourceUnits',[]):
        for key in ('figures','tables','figureCount','tableCount','locationCatalog','visualReadingStatus'):
            unit.pop(key,None)
    return result


def indexed_spans(text,maximum=500):
    spans=[];start=0
    for match in re.finditer(r'[^.!?。！？]+[.!?。！？]*|[.!?。！？]+',text):
        left,right=match.span()
        if left>start:spans.append({'start':start,'end':left,'text':text[start:left]})
        while right-left>maximum:
            boundary=text.rfind(' ',left+maximum//2,left+maximum)
            if boundary<0:boundary=left+maximum
            spans.append({'start':left,'end':boundary,'text':text[left:boundary]});left=boundary
        if right>left:spans.append({'start':left,'end':right,'text':text[left:right]})
        start=right
    if start<len(text):spans.append({'start':start,'end':len(text),'text':text[start:]})
    if ''.join(span['text'] for span in spans)!=text:raise ValueError('来源分段没有完整保留实际原文。')
    return [{**span,'id':f'S{i:03d}'} for i,span in enumerate(spans,1)]


def refine_sources_with_spans(plan,units,gateway,directory):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    definitions={l['id']:{'title':l['title'],'objective':l['objective'],
        'concepts':{f'C{i:02d}':name for i,name in enumerate(dict.fromkeys(l['introduces']+l['uses']),1)}} for l in plan['lessons']}
    request={'title':plan['title'],'lectures':definitions,'glossary':plan['glossary']}
    query_file=directory/'concept-retrieval-queries.json';input_file=directory/'concept-retrieval-input.json'
    def query_validate(value):
        queries=value.get('queries') if isinstance(value,dict) else None
        if not isinstance(queries,dict) or set(queries)!=set(definitions):raise ValueError('材料检索须覆盖全部讲次。')
        for lid,definition in definitions.items():
            if not isinstance(queries[lid],dict) or set(queries[lid])!=set(definition['concepts']):raise ValueError('检索须逐项对应全部实际概念编号：'+lid)
            if any(not isinstance(q,str) or not q.strip() for q in queries[lid].values()):raise ValueError('实际概念检索查询不能为空。')
        return queries
    run=directory/'coverage-runs'/('run-'+str(len(list((directory/'coverage-runs').glob('run-*')))+1));run.mkdir(parents=True)
    if query_file.is_file() and input_file.is_file() and json.loads(input_file.read_text())==request:
        queries=query_validate({'queries':json.loads(query_file.read_text())})
    else:
        queries=checked_json(authoring_gateway(gateway),
            'Provide targeted English textbook retrieval terminology for EVERY exact supplied concept. '
            'Return JSON {"queries":{"L01":{"C01":"specific English retrieval keywords"}}}. '
            'Preserve ALL supplied lecture and concept IDs. Include standard English synonyms and terms for definitions '
            'and conditions. Do not add concepts from other lectures or return URLs. These queries will search actual '
            'already downloaded full textbook and university materials.\n'+json.dumps(request,ensure_ascii=False),
            query_validate,run/'concept-query-requests',max_output_tokens=4500)
        write_json(query_file,queries);write_json(input_file,request)
    result=copy.deepcopy(plan)
    for lesson in result['lessons']:
        lid=lesson['id'];definition=definitions[lid];concepts=definition['concepts'];candidates={}
        for concept_id in concepts:
            for source in retrieve_units(units,queries[lid][concept_id],count=4):candidates[source['id']]=source
        expected={'definition':definition,'sourceUnits':list(candidates.values())}
        cache=directory/(lid+'-source-coverage.json');cache_input=directory/(lid+'-span-coverage-input.json')
        if cache.is_file() and cache_input.is_file() and coverage_input_identity(json.loads(cache_input.read_text()))==coverage_input_identity(expected):
            accepted=json.loads(cache.read_text())
            if accepted.get('method')=='actual_span_selection_and_independent_support_review' and accepted.get('independentReview',{}).get('reviewProtocolVersion')==2:
                lesson['sourceIds']=accepted['sourceIds'];continue
        feedback=[]
        for attempt in range(4):
            attempt_directory=run/lid/f'round-{attempt+1}';attempt_directory.mkdir(parents=True,exist_ok=True)
            indexed=[];span_lookup={}
            for number,source in enumerate(candidates.values(),1):
                short=f'U{number:03d}';spans=indexed_spans(source['text'])
                indexed.append({'id':short,'title':source['title'],'page':source.get('page'),'spans':spans})
                for span in spans:span_lookup[short+':'+span['id']]=(source,span)
            def select_validate(value):
                selections=value.get('coverage') if isinstance(value,dict) else None
                if not isinstance(selections,list):raise ValueError('来源对应须返回逐项选择。')
                covered=set();coverage=[]
                for item in selections:
                    concept_id=item.get('conceptId')
                    if concept_id not in concepts:raise ValueError('只允许当前讲次概念编号：'+', '.join(concepts))
                    refs=item.get('spanIds')
                    if not isinstance(refs,list) or not refs:raise ValueError('概念来源必须选择实际原文段落编号。')
                    for ref in refs:
                        if ref not in span_lookup:raise ValueError('原文编号未在本次材料中提供：'+str(ref))
                        source,span=span_lookup[ref]
                        coverage.append({'concept':concepts[concept_id],'conceptId':concept_id,'sourceId':source['id'],
                            'quote':source['text'][span['start']:span['end']],'quoteStart':span['start'],'quoteEnd':span['end'],
                            'matchMethod':'program_selected_original_span','sourceSpanId':ref})
                    covered.add(concept_id)
                missing=value.get('missingConceptIds',[])
                if not isinstance(missing,list) or not set(missing)<=set(concepts) or covered&set(missing):raise ValueError('缺失概念须使用当前未覆盖的编号。')
                if covered|set(missing)!=set(concepts):raise ValueError('遗漏概念编号：'+', '.join(set(concepts)-covered-set(missing)))
                return {'coverage':coverage,'missingConceptIds':missing}
            selection=checked_json(authoring_gateway(gateway),
                'Select ACTUAL indexed source spans that explain each exact concept in this lecture. Return JSON '
                '{"coverage":[{"conceptId":"C01","spanIds":["U001:S002"]}],"missingConceptIds":[]}. '
                'Use ONLY the supplied concept IDs and actual span IDs. Do not compose quotations, paraphrase source text '
                'or add concepts. Select the definition, assumptions and necessary surrounding argument. '
                'A mere keyword mention, bibliography entry or unrelated use is not support. If support is absent, '
                'place that exact concept ID in missingConceptIds; do not invent a passage.\n'
                +json.dumps({'lecture':definition,'actualIndexedMaterial':indexed,'previousIndependentIssues':feedback},ensure_ascii=False),
                select_validate,attempt_directory/'selection',max_output_tokens=2500)
            selected_sources={row['sourceId'] for row in selection['coverage']}
            def review_validate(value):
                evaluations=value.get('evaluations') if isinstance(value,dict) else None
                if not isinstance(evaluations,list) or {e.get('conceptId') for e in evaluations}!=set(concepts) or len(evaluations)!=len(concepts):
                    raise ValueError('独立来源审阅必须检查全部指定概念。')
                issues=[]
                for evaluation in evaluations:
                    cid=evaluation['conceptId'];status=evaluation.get('supportStatus')
                    if status not in {'supported','unsupported','uncertain'} or not evaluation.get('rationale'):
                        raise ValueError('概念来源必须明确判定支持、不支持或不确定，并说明实际理由。')
                    cited=evaluation.get('sourceSpanIds',[])
                    valid={r['sourceSpanId'] for r in selection['coverage'] if r['conceptId']==cid}
                    if not isinstance(cited,list) or not set(cited)<=valid:raise ValueError('审阅引用了当前概念未实际选择的原文编号。')
                    if status=='supported' and (not cited or cid in selection['missingConceptIds']):raise ValueError('支持判定需要具体实际来源。')
                    if status!='supported':
                        if not evaluation.get('missingInformation') or not evaluation.get('retrievalQuery'):
                            raise ValueError('不支持或不确定的判定必须说明实际缺项及补充检索查询。')
                        issues.append({'conceptId':cid,'message':evaluation['missingInformation'],'retrievalQuery':evaluation['retrievalQuery']})
                unresolved={issue['conceptId'] for issue in issues}
                if not set(selection['missingConceptIds'])<=unresolved:raise ValueError('独立审阅不能把没有实际来源的概念计为通过。')
                return {**value,'reviewedConceptIds':list(concepts),'issues':issues,'reviewProtocolVersion':2}
            review=checked_json(gateway,
                'Independently check whether the ACTUAL selected source passages substantively support EVERY exact '
                'concept, its meaning and necessary conditions in this lecture. Return JSON '
                '{"evaluations":[{"conceptId":"C01","supportStatus":"supported|unsupported|uncertain",'
                '"sourceSpanIds":["U001:S002"],"rationale":"specific semantic support or contradiction",'
                '"missingInformation":"empty when supported, actual missing conditions otherwise",'
                '"retrievalQuery":"only needed for unsupported or uncertain concepts"}]}. '
                'A quotation existing or mentioning a word does not establish support. Check the actual full supplied '
                'source unit. Report every unsupported concept or ambiguity. Do not invent source content or approve '
                'missingConceptIds. Standard synonyms and scientifically equivalent translations are acceptable; '
                'judge meaning and conditions, not whether an identical capitalized compound noun appears. '
                'An observation that a passage DOES substantively explain the concept is supported, not a defect. '
                'Read the definition in the lecture context.\n'
                +json.dumps({'lecture':definition,'selection':selection,
                    'actualSourceUnits':[candidates[sid] for sid in selected_sources]},ensure_ascii=False),
                review_validate,attempt_directory/'independent-review',max_output_tokens=3000)
            write_json(attempt_directory/'selection.json',selection);write_json(attempt_directory/'independent-review.json',review)
            if not review['issues']:
                accepted={'method':'actual_span_selection_and_independent_support_review','coverage':selection['coverage'],
                    'sourceIds':sorted(selected_sources),'independentReview':review,'runDirectory':str(attempt_directory)}
                write_json(cache,accepted);write_json(cache_input,expected)
                lesson['sourceIds']=accepted['sourceIds'];break
            feedback=review['issues']
            for issue in feedback:
                found=retrieve_units(units,issue['retrievalQuery'],count=6)
                for source in found:candidates[source['id']]=source
            if attempt==3:raise ValueError('实际材料的概念支持仍未通过独立审阅：'+', '.join(concepts[i['conceptId']] for i in feedback))
    return result,units
