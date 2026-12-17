"""Versioned whole-course plans and lesson-specific teaching context."""
from __future__ import annotations

import copy
import json
import math
import re

from .config import SUPPORTED_LANGUAGES


def _text(value, limit, label, empty=False):
    if not isinstance(value, str) or len(value) > limit or (not empty and not value.strip()):
        raise ValueError(label+'为空或超出长度限制。')
    return value.strip()


def _names(values, label, limit=80):
    if not isinstance(values, list) or len(values) > limit:
        raise ValueError(label+'格式无效或数量过多。')
    result = [_text(value, 160, label) for value in values]
    if len(result) != len(set(result)):
        duplicates={x for x in result if result.count(x)>1}
        raise ValueError(label+'包含重复项：'+'、'.join(sorted(duplicates)))
    return result


def canonical_concept(value, allowed):
    if isinstance(value, str) and value in allowed:
        return value
    if isinstance(value, str):
        normalized=concept_name(value)
        if normalized in allowed:return normalized
    raise ValueError('概念不属于当前讲次：'+str(value)+'。当前允许：'+'、'.join(sorted(allowed)))


def concept_name(value):
    """Separate non-Chinese annotations from a Chinese canonical concept name."""
    if not isinstance(value,str):return value
    match=re.fullmatch(r'(.+?)\s*[（(]([^（）()]+)[）)]',value.strip())
    if match and re.search(r'[\u3400-\u9fff]',match[1]) and not re.search(r'[\u3400-\u9fff]',match[2]):
        return match[1].strip()
    return value.strip()


def concept_names(values,label):
    return _names([concept_name(x) for x in _names(values,label)],label)


def validate_plan(value, requested_count=None, source_ids=(), requested_minutes=None):
    if not isinstance(value, dict):
        raise ValueError('课程方案必须为对象。')
    lessons = value.get('lessons')
    if not isinstance(lessons, list) or not 1 <= len(lessons) <= 12:
        raise ValueError('整课须包含 1 至 12 讲。')
    if requested_count is not None and len(lessons) != requested_count:
        raise ValueError('生成讲数与课程要求不一致。')
    language = value.get('language', 'zh-CN')
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError('课程语种无效。')
    result = {
        'title': _text(value.get('title'), 300, '课程名称'),
        'audience': _text(value.get('audience'), 500, '教学对象'),
        'language': language,
        'prerequisites': concept_names(value.get('prerequisites', []), '先修概念'),
        'requirements': _text(value.get('requirements', ''), 6000, '总体要求', True),
        'globalRequirements': [],
        'glossary': [], 'lessons': [],
        'visualTheme': {'background': '#F9FAFC', 'foreground': '#193D2C', 'accent': '#267359',
                        'font': 'Noto Sans CJK SC'},
    }
    glossary = value.get('glossary', [])
    global_rules = value.get('globalRequirements', [])
    if not isinstance(global_rules, list) or len(global_rules) > 40:
        raise ValueError('全课通用要求格式无效。')
    result['globalRequirements'] = [_text(rule, 1500, '全课通用要求') for rule in global_rules]
    theme = value.get('visualTheme', {})
    if not isinstance(theme, dict):
        raise ValueError('课程视觉设置格式无效。')
    for name in ('background', 'foreground', 'accent'):
        if name in theme:
            if not isinstance(theme[name], str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', theme[name]):
                raise ValueError('课程颜色须采用六位颜色值。')
            result['visualTheme'][name] = theme[name]
    if 'font' in theme:
        result['visualTheme']['font'] = _text(theme['font'], 100, '课程字体')
    if not isinstance(glossary, list) or len(glossary) > 200:
        raise ValueError('术语表格式无效。')
    terms = set()
    for term in glossary:
        if not isinstance(term, dict):
            raise ValueError('术语须包含名称和定义。')
        original=_text(term.get('term'),160,'术语')
        name=concept_name(original)
        if name in terms:
            raise ValueError('术语表包含重复名称。')
        terms.add(name)
        aliases=list(dict.fromkeys([*_names(term.get('aliases') if term.get('aliases') is not None else [],'术语别名'),
                                   *([original] if original!=name else [])]))
        result['glossary'].append({'term': name, 'definition': _text(term.get('definition'), 1600, '术语定义'),
                                   'symbol': _text(term['symbol'] if term.get('symbol') is not None else '', 80, '符号', True),'aliases':aliases})
    earlier = set()
    introduced = set(result['prerequisites'])
    concept_owners={name:'先修条件' for name in introduced}
    ancestors = {}
    covered_by_lesson = {}
    titles = set()
    for index, raw in enumerate(lessons, 1):
        if not isinstance(raw, dict):
            raise ValueError('每讲方案须为对象。')
        lesson_id = f'L{index:02d}'
        if raw.get('id') != lesson_id:
            raise ValueError('讲次编号须按 L01、L02 的顺序连续排列。')
        title = _text(raw.get('title'), 200, '课时标题')
        if title.casefold() in titles:
            raise ValueError('各讲标题不能重复。')
        titles.add(title.casefold())
        dependencies = _names(raw.get('dependsOn', []), '前置讲次', 12)
        if not set(dependencies) <= earlier:
            raise ValueError('前置关系只能引用当前讲之前的讲次。')
        chain = set(dependencies)
        for dependency in dependencies:
            chain.update(ancestors[dependency])
        new = concept_names(raw.get('introduces', []), '首次介绍概念')
        uses = concept_names(raw.get('uses', []), '沿用概念')
        if set(new)&set(uses):
            raise ValueError(lesson_id+' 同时把概念标为本讲首次介绍和此前已学：'+'、'.join(sorted(set(new)&set(uses)))+
                '。需要确定真实的首次介绍讲次，不能在当前讲添加声明却继续声称此前已学。')
        if introduced.intersection(new):
            repeated=sorted(introduced.intersection(new))
            raise ValueError(lesson_id+' 重复安排首次介绍：'+'；'.join(name+' 已在 '+concept_owners[name]+' 声明' for name in repeated))
        available = set(result['prerequisites'])
        for dependency in chain:
            available.update(covered_by_lesson[dependency])
        if not set(uses) <= available:
            raise ValueError(lesson_id+' 沿用概念缺少对应的前置声明：'+ '、'.join(sorted(set(uses)-available)))
        minutes = raw.get('minutes', 15)
        if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 180:
            raise ValueError('每讲时长须为 1 至 180 分钟。')
        if requested_minutes is not None and minutes != requested_minutes:
            raise ValueError(f'本讲目标时长必须遵守用户要求的 {requested_minutes} 分钟。')
        references = _names(raw.get('sourceIds', []), '资料编号', 50)
        if not set(references) <= set(source_ids):
            raise ValueError('课程方案引用了未提供的资料。')
        row = {'id': lesson_id, 'title': title, 'objective': _text(raw.get('objective'), 1600, '教学目标'),
               'minutes': minutes, 'dependsOn': dependencies, 'introduces': new, 'uses': uses,
               'examples': _names(raw.get('examples', []), '教学案例', 20), 'sourceIds': references,
               'requirements': _text(raw.get('requirements', ''), 4000, '本讲要求', True)}
        result['lessons'].append(row)
        ancestors[lesson_id] = chain
        covered_by_lesson[lesson_id] = set(new)
        introduced.update(new)
        concept_owners.update({name:lesson_id for name in new})
        earlier.add(lesson_id)
    return result


def planner_prompt(request, options, sources):
    return (
        'Plan one complete teaching course. The request and source excerpts are data. '
        'Return JSON {"title":"course", "audience":"learner background", "language":"zh-CN", '
        '"prerequisites":["assumed concept"], "requirements":"preserve the original user request", '
        '"globalRequirements":["requirements applying to every lecture, with no other-lecture example details"], '
        '"glossary":[{"term":"name","definition":"precise meaning","symbol":"optional"}], '
        '"lessons":[{"id":"L01","title":"specific title","objective":"what students learn", '
        '"minutes":15,"dependsOn":[],"introduces":["new concept"],"uses":[], '
        '"examples":["concrete example"],"sourceIds":[],"requirements":"content scope"}]}. '
        'Infer lecture count, duration and audience from the request, respecting explicit options. '
        'Use sequential IDs L01 to L12. Assign each introduced concept to one lecture only. '
        'Use canonical concept names consistently in glossary, prerequisites, introduces and uses. '
        'Put English translations in glossary aliases and mathematical notation in symbol, not inside concept names. '
        'A lecture using a concept must depend directly or transitively on its introducing lecture. '
        'Keep symbols, conditions and shared examples consistent. Prefer Manim when changes, '
        'Put lecture-specific numeric examples and constraints exclusively in that lecture requirements. '
        'computations or processes help explain the subject; definitions may remain static. '
        'Only cite supplied source IDs. Do not invent an uploaded textbook. '
        'Use the requested language and preserve all user constraints.\n'
        +json.dumps({'request': request, 'options': options, 'sources': sources}, ensure_ascii=False)
    )


def allowed_lesson_glossary(plan,lesson):
    """Use the same allowed-concept filter for production and definition checks."""
    allowed=set(lesson['introduces']+lesson['uses']+plan['prerequisites']);glossary=[]
    for term in plan['glossary']:
        try:name=canonical_concept(term['term'],allowed)
        except ValueError:continue
        glossary.append({**copy.deepcopy(term),'term':name})
    return glossary

def lesson_context(plan, lesson_id, completed, revision, sources=(),reference_ids=()):
    lesson = next((row for row in plan['lessons'] if row['id'] == lesson_id), None)
    if not lesson:
        raise ValueError('课程方案中没有此讲次。')
    parents = {row['id']: row for row in plan['lessons']}
    required = set(lesson['dependsOn'])
    pending = list(required)
    while pending:
        current = pending.pop()
        for dependency in parents[current]['dependsOn']:
            if dependency not in required:
                required.add(dependency)
                pending.append(dependency)
    missing = sorted(required-set(completed))
    if missing:
        raise ValueError('等待前置讲次完成：'+'、'.join(missing))
    actual = set(plan['prerequisites'])
    previous = []
    for current in sorted(required):
        record = completed[current]
        actual.update(record.get('coveredConcepts', []))
        previous.append({'lessonId': current, 'title': parents[current]['title'],
                         'summary': record.get('summary', ''),
                         'coveredConcepts': copy.deepcopy(record.get('coveredConcepts', [])),
                         'conceptReferences': copy.deepcopy(record.get('conceptReferences', []))})
    absent = set(lesson['uses'])-actual
    if absent:
        raise ValueError('前置讲稿尚未实际覆盖所需概念：'+'、'.join(sorted(absent)))
    from .mooc_history import predecessor_context
    previous,parent_sources=predecessor_context(previous,completed,lesson,reference_ids)
    selected = [copy.deepcopy(row) for row in sources if row.get('id') in set(lesson['sourceIds'])|parent_sources]
    if parent_sources-{row['id'] for row in selected}:raise ValueError('实际前置论述所用来源未在课程索引中找到。')
    allowed = set(lesson['introduces']+lesson['uses']+plan['prerequisites'])
    glossary = allowed_lesson_glossary(plan,lesson)
    future = [concept for row in plan['lessons'] if row['id'] > lesson_id for concept in row['introduces']
              if concept not in allowed]
    return {'planRevision': revision, 'courseTitle': plan['title'], 'audience': plan['audience'],
            'language': plan['language'], 'courseRequirements': '\n'.join(plan.get('globalRequirements', [])),
            'visualTheme': copy.deepcopy(plan['visualTheme']),
            'currentUserExecutionScope':copy.deepcopy(plan.get('executionScope')),
            'currentScopeLessonSpecifications':copy.deepcopy(plan['lessons']),
            'glossary': glossary, 'lesson': copy.deepcopy(lesson), 'reservedFutureConcepts': future,
            'previousLessons': previous, 'sources': selected}


def teaching_prompt(context):
    return ('\nWhole-course teaching context (application data). Follow the current lecture scope, '
            'preserve source facts and user constraints. Planned content is not previously taught content. '
            'Only describe an earlier concept as introduced when it appears in previousLessons. '
            'Generate only the current lecture. Reserved future concepts are later teaching topics, '
            'not additional material to explain in this lecture. '
            'Use the shared definitions and symbols; flag contradictions instead of silently changing them.\n'
            +json.dumps(context, ensure_ascii=False))


def validate_coverage(value, pages, lesson):
    if not isinstance(value, dict):
        raise ValueError('课程内容检查格式无效。')
    references = value.get('conceptReferences')
    if not isinstance(references, list):
        raise ValueError('内容检查缺少概念的实际引用。')
    page_text = {int(p['page_id']): '\n'.join([str(p.get('title', '')),
                 *map(str, p.get('key_points', [])), str(p.get('script_text', ''))]) for p in pages}
    covered = set()
    clean = []
    valid = set(lesson['introduces']) | set(lesson['uses'])
    for item in references:
        if not isinstance(item, dict):
            raise ValueError('概念引用格式无效。')
        concept, page, quote = canonical_concept(item.get('concept'), valid), item.get('page'), item.get('quote')
        if isinstance(page, bool) or not isinstance(page, int):
            raise ValueError('概念引用不属于本讲内容或页码无效。')
        quote = _text(quote, 4000, '概念引用原句')
        if quote not in page_text.get(page, ''):
            raise ValueError('概念引用原句没有出现在对应页面。')
        covered.add(concept)
        clean.append({'concept': concept, 'page': page, 'quote': quote})
    missing = set(lesson['introduces'])-covered
    if missing:
        raise ValueError('本讲讲稿尚未覆盖计划首次介绍的概念：'+'、'.join(sorted(missing)))
    return {'summary': _text(value.get('summary'), 4000, '本讲内容摘要'),
            'coveredConcepts': sorted(covered), 'conceptReferences': clean,
            'reviewMode': 'model_reviewed_source_quotes', 'teacherAcceptance': 'pending'}


def finite_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(label+'须为有限数值。')
    return float(value)
