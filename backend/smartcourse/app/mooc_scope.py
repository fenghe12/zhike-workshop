"""Locate reserved future concepts used as substantive current-slide topics."""
import json
from pathlib import Path


def inspect_scope(structure, context):
    reserved = context.get('reservedFutureConcepts', [])
    findings = []
    for page in structure.get('pages', []):
        title = str(page.get('title', ''))
        body = '\n'.join(str(x) for x in page.get('key_points', []))
        preview = any(word in title for word in ('课程目录', '课程安排', '下一讲', '下讲预告', '展望'))
        if preview and len(body) < 250:
            continue
        title_hits = [name for name in reserved if name in title]
        body_hits = [name for name in reserved if name in body]
        if title_hits or len(body_hits) >= 2:
            findings.append({'page': int(page['page_id']), 'title': title,
                             'reservedConcepts': sorted(set(title_hits+body_hits)),
                             'quote': title+'\n'+body,
                             'message': '本页正在解释后续讲次安排的概念。'})
    return {'mode': 'reserved_concept_topics', 'passed': not findings, 'issues': findings,
            'teacherAcceptance': 'pending'}


def scope_repair_requirements(requirements, report, context):
    return requirements+'\n'+(
        'The previous deck incorrectly taught topics reserved for later lectures. '
        'Rewrite those pages using ONLY this lecture introduces/uses and its concrete example. '
        'Do not teach any reserved future concepts or their formulas in this lecture. '
        'Keep the requested page count by explaining current concepts and calculations. '
        'Only a short final preview of later titles is allowed.\n'
        +json.dumps({'currentLesson': context['lesson'], 'rejectedPages': report['issues']}, ensure_ascii=False))
