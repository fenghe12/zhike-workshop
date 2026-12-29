"""Perform the four requested edits on real accepted eight-lecture media."""
from __future__ import annotations

from .mooc_execution_scope import course_lesson_ids,operation_scope_name

from .authoring_gateway import authoring_gateway

import copy
import json
import time
from pathlib import Path

from .agent_request import checked_json
from .mooc_manim import write_json
from .mooc_operation_checks import snapshot_actual_course, _numeric_values


def _actual_candidates(snapshot,*,first_lecture=False):
    owners = {}
    for lesson_id, lesson in snapshot['lessons'].items():
        for page in lesson['pages']:
            for field in ('claims', 'visualObjects', 'sentences'):
                for item in page[field]:
                    owners[item['id']] = (lesson_id, page['page_id'])
    consumers = {}
    for lesson_id, lesson in snapshot['lessons'].items():
        for page in lesson['pages']:
            for claim in page['claims']:
                for identifier in claim.get('derivedFrom',[]):
                    parent=owners.get(identifier)
                    if parent and(parent[0]!=lesson_id or first_lecture and parent[1]!=page['page_id']):
                        consumers.setdefault(parent,[]).append({'consumerLesson':lesson_id,
                            'consumerPage':page['page_id'],'actualClaimId':claim['id'],
                            'actualStatement':claim['statement'],'actualDerivedFromId':identifier})
            for sentence in page['sentences']:
                for reference in sentence.get('previousReferences', []):
                    for field in ('claimIds', 'objectIds', 'sentenceIds'):
                        for identifier in reference.get(field, []):
                            parent = owners.get(identifier)
                            if parent and parent[0] != lesson_id:
                                consumers.setdefault(parent, []).append({
                                    'consumerLesson': lesson_id, 'consumerPage': page['page_id'],
                                    'actualSentenceId': sentence['id'], 'actualSentence': sentence['text'],
                                    'actualReference': reference})
    result = []
    for lesson_id, lesson in snapshot['lessons'].items():
        for page in lesson['pages']:
            values = [obj.get('semanticValues') for obj in page['visualObjects']]
            if not _numeric_values(values):
                continue
            downstream = consumers.get((lesson_id, page['page_id']), [])
            result.append({'lessonId': lesson_id, 'page': page['page_id'], 'actualUnit': page,
                           'actualDownstreamReferences': downstream})
    return result


def _first_parameter_comparison_candidates(candidates):
    """Use an existing given-value comparison, rather than inventing a model."""
    from .mooc_math import inspect_math_statement
    selected=[]
    for item in candidates:
        unit=item['actualUnit'];purpose=unit.get('title','')+' '+unit.get('purpose','')
        if '预测'not in purpose or not any(word in purpose for word in ('真实标签','已知','参考')):continue
        statements=[statement for claim in unit.get('claims',[])for statement in claim.get('mathStatements',[])]
        actual_comparison=False
        for statement in statements:
            try:
                if '-'in statement.get('left','')and inspect_math_statement(statement)['passed']:
                    actual_comparison=True;break
            except (ValueError,KeyError,TypeError):continue
        if actual_comparison:selected.append(item)
    return selected


def _wait_actual_course(app, course_id, owner, directory,*,first_lecture=False):
    while True:
        course = app.mooc.detail(course_id, owner)
        current = {key: course.get(key) for key in (
            'id', 'status', 'currentLesson', 'currentStep', 'completedCount', 'error', 'pendingOperationChecks')}
        write_json(Path(directory)/'execution-progress.json', current)
        if course['status'] != 'running':
            accepted=bool(course['lessons'][0].get('finalAccepted'))if first_lecture else course['completedCount']==len(course_lesson_ids(course))
            if not accepted or course['status'] == 'failed':
                raise ValueError(('实际修改后的第一讲'if first_lecture else'实际修改后的当前范围各讲')+'尚未全部通过：'+json.dumps(current,ensure_ascii=False))
            return course
        time.sleep(5)


def perform_acceptance_edits(app, course_id, owner, directory,*,first_lecture=False):
    """Use the normal public application methods, retaining every old release."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    completed = []
    for kind in ('script', 'parameter', 'layout', 'definition'):
        folder = directory/kind
        folder.mkdir(exist_ok=True)
        course = app.mooc.course(course_id, owner)
        existing = [record for record in course.get('operationValidations', [])
                    if record['kind'] == kind and record.get('status') == 'passed_actual_operation_checks'
                    and record.get('scope')==(
                        operation_scope_name(course,first_lecture))]
        if existing:
            completed.append(existing[-1])
            continue
        if course.get('pendingOperationChecks'):
            raise ValueError('仍有实际修改等待验收，不能同时开始另一项修改。')
        snapshot = snapshot_actual_course(app, course_id, owner, folder/'before',first_lecture=first_lecture)
        candidates = _actual_candidates(snapshot,first_lecture=first_lecture)
        if kind=='layout':
            candidates=[item for item in candidates if item['actualUnit']['visualKind']=='manim']
        if kind == 'parameter'and not first_lecture:
            candidates = [item for item in candidates if item['actualDownstreamReferences']]
        if kind=='parameter'and first_lecture:
            candidates=_first_parameter_comparison_candidates(candidates)
        if not candidates:
            raise ValueError('缺少可用于该项实际操作的教学内容或真实跨讲参数引用：'+kind)
        selected = candidates[0]
        if first_lecture and kind=='script':
            classifications=[item for item in candidates if'分类'in(item['actualUnit'].get('title','')+item['actualUnit'].get('purpose',''))]
            if classifications:selected=classifications[0]
        actual = {'kind': kind, 'selection': selected,
                  'glossary': snapshot['plan']['glossary'], 'audience': snapshot['plan']['audience']}
        if first_lecture and kind=='definition':
            actual['allActualUnits']=[{key:page.get(key)for key in('page_id','title','purpose','script_text','visualDescription','visualObjects')}
                for lecture in snapshot['lessons'].values()for page in lecture['pages']]
        def validate(value):
            if not isinstance(value, dict) or not isinstance(value.get('instruction'), str) or not value['instruction'].strip():
                raise ValueError('实际修改需要明确的教学修改要求。')
            if kind == 'definition':
                terms = {item['term']: item for item in actual['glossary']}
                if value.get('term') not in terms or not isinstance(value.get('definition'), str):
                    raise ValueError('全课定义修改须对应实际已有术语。')
                if value['definition'].strip() == terms[value['term']]['definition']:
                    raise ValueError('全课定义未发生实际修改。')
            return value
        request_path = folder/'actual-request.json'
        if request_path.is_file():
            saved = json.loads(request_path.read_text())
            if saved['input'] != actual:
                raise ValueError('实际教学版本已改变，需要重新制定该项修改。')
            edit = validate(saved['edit'])
        else:
            goals = {
                'script': 'Improve one concrete explanation or add a brief understanding question AND its answer. '
                          'Preserve all mathematical parameters, topic scope and normal teaching duration.',
                'parameter': 'Change one actual numerical teaching-case input or parameter and compute its consequences. '
                             'Name its actual object ID and before/after numeric values in the instruction. '
                             'Update every related claim, spoken sentence, equation and action. '
                             'The supplied real downstream references must remain meaningful and be updated as needed.',
                'layout': 'Change the actual geometry of one existing teaching object to improve readable spacing. '
                          'Name the actual object ID and a concrete placement or size change. '
                          'Preserve the entire script verbatim, every number, label meaning and instructional action.',
                'definition': 'Clarify one actual shared definition used by these lessons, using its existing scientific meaning. '
                              'Add a useful scope condition or remove a genuine ambiguity, without changing the course topic. '
                              'Return the existing term and complete revised definition too.'}
            if first_lecture and kind=='script':
                goals['script']+=(' For this handwritten-digit classification unit, add a short question and answer '
                    'explaining why two different handwritten forms of the same digit still belong to one class. '
                    'Request a coordinated visual demonstration using the existing teaching-object group, keeping '
                    'all existing numerical values and labels. State correct prediction as an example assumption, '
                    'without claiming every handwriting will be recognized accurately.')
                if selected['actualUnit']['visualKind']=='static':
                    goals['script']+=(' Keep the unit static: show the example handwriting images and class '
                        'comparison together in the actual PPT. Do not add runtime animation actions or delayed reveals.')
            if first_lecture and kind=='parameter':
                goals['parameter']=('Change one GIVEN prediction or GIVEN reference value in this existing '
                    'teaching comparison, then recompute the explicitly defined difference using the actual '
                    'existing arithmetic and units. Keep the input features and unspecified model function '
                    'unchanged. This is an edit of a declared example value, not a claim that a changed input '
                    'causes a newly calculated prediction. Do not infer a price function, hidden weights, '
                    'linearity or interpolation from two example points. Preserve the teaching-hypothesis '
                    'conditions and request all related statements, narration, displays and actual references '
                    'to be updated consistently.')
            if first_lecture and kind=='definition':
                goals['definition']+=(' Clarify the existing input-feature definition with a consistent encoded '
                    'numeric column-vector convention: components are arranged top to bottom in a stated feature '
                    'order. Keep the existing symbol and values. Request actual row-form expressions to be updated '
                    'across this lecture, with all resulting PPT and Manim changes independently reviewed.')
            with app.pipeline_runner.resources.acquire('language'):
                edit = checked_json(authoring_gateway(app.pipeline_runner.mooc_gateway()),
                    'Prepare ONE meaningful edit for the requested actual full-course operation acceptance. '
                    'Return JSON {"instruction":"specific edit for the normal application editor"'
                    +(',"term":"existing shared term","definition":"full revised definition"' if kind == 'definition' else '')+'}. '
                    +goals[kind]+' Do not claim any artifact was updated, reused or accepted; the program will perform '
                    'the actual operation, regenerate, measure and independently review all affected media. '
                    'Do not remove teaching content, switch renderers or use temporary examples.\n'
                    +json.dumps(actual, ensure_ascii=False), validate, folder/'edit-request-generation', max_output_tokens=1800)
            write_json(request_path, {'input': actual, 'edit': edit})
        if kind == 'definition':
            plan = copy.deepcopy(course['plan'])
            next(item for item in plan['glossary'] if item['term'] == edit['term'])['definition'] = edit['definition'].strip()
            app.mooc.save_plan(course_id, owner, {'revision': course['revision'], 'plan': plan})
            app.mooc.launch(course_id, owner, {'phase': 'all','firstLecture':first_lecture})
        else:
            row = next(item for item in course['lessons'] if item['id'] == selected['lessonId'])
            root = app.studio.root(row['taskId'])
            narrative = json.loads((root/'s1/mooc/narrative.json').read_text())
            app.mooc.edit_page(course_id, owner, {'lessonId': selected['lessonId'], 'page': selected['page'],
                                'revision': narrative['revision'], 'instruction': edit['instruction'],'changeKind':kind})
        _wait_actual_course(app, course_id, owner, folder,first_lecture=first_lecture)
        current = app.mooc.course(course_id, owner)
        checked = [record for record in current.get('operationValidations', []) if record['kind'] == kind
            and record.get('scope')==(
                operation_scope_name(course,first_lecture))]
        if not checked:
            raise ValueError('操作结果缺少对应类型的真实媒体修改与复用验收记录：'+kind)
        completed.append(checked[-1])
        write_json(directory/'actual-operation-results.json', {'operations': completed,
                   'courseAcceptance': 'pending_complete_course_and_delivery_checks'})
    if first_lecture:
        from .mooc_lecture_acceptance import aggregate_first_lecture_checks
        return aggregate_first_lecture_checks(app,course_id,owner)
    from .mooc_operation_checks import aggregate_actual_operations
    course = app.mooc.course(course_id, owner)
    return aggregate_actual_operations(app.mooc.folder(course_id), course, [record['report'] for record in completed])
