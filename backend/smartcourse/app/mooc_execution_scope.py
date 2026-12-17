"""Read explicit user execution scope and prevent excluded lesson execution."""
from pathlib import Path
import json
import copy

def project_recorded_context_to_current_scope(original,current):
    """Apply only the recorded lesson-subset change, retaining all other comparisons."""
    scope=current.get('currentUserExecutionScope')
    if not isinstance(scope,dict):return original,None
    ids=explicit_scope_ids(scope)
    historical_path=scope.get('originalCoursePlanSnapshot')
    if not historical_path:return original,None
    path=Path(historical_path)
    if not path.is_file():raise ValueError('原课程方案快照缺失，不能推断历史需求视图。')
    snapshot=json.loads(path.read_text());historical=snapshot.get('plan',snapshot)
    active=current.get('currentScopeLessonSpecifications')
    expected_specs=[r for r in historical['lessons']if r['id']in ids]
    if active!=expected_specs:return original,None
    lesson=current['lesson'];old_lesson=next(r for r in historical['lessons']if r['id']==lesson['id'])
    if lesson!=old_lesson:return original,None
    allowed=set(lesson['introduces']+lesson['uses']+historical['prerequisites'])
    old_future=[c for r in historical['lessons']if r['id']>lesson['id']for c in r['introduces']if c not in allowed]
    new_future=[c for r in active if r['id']>lesson['id']for c in r['introduces']if c not in allowed]
    if current.get('reservedFutureConcepts')!=new_future:
        raise ValueError('当前需求视图与真实两讲方案的后续概念不一致。')
    if original.get('reservedFutureConcepts')!=old_future or old_future==new_future:return original,None
    result=copy.deepcopy(original);result['reservedFutureConcepts']=new_future
    record={'method':'recorded_explicit_user_lesson_subset_requirement_view',
        'actualUserScopeRecord':scope['scopeChangeRecord'],'actualOriginalPlanSnapshot':str(path),
        'actualActiveLessonIds':list(ids),'actualOriginalReservedFutureConcepts':old_future,
        'actualCurrentReservedFutureConcepts':new_future,'actualActiveLessonSpecsEqualHistoricalSubset':True,
        'actualOtherRequirementFieldsProjected':False,'actualOriginalGenerationRecordChanged':False}
    return result,record

def joint_current_scope_requirement_view(joint,plan):
    scope=plan.get('executionScope')
    if not isinstance(scope,dict):return joint,None
    lesson=next(r for r in plan['lessons']if r['id']==joint['lessonId'])
    allowed=set(lesson['introduces']+lesson['uses']+plan['prerequisites'])
    current={'currentUserExecutionScope':scope,'currentScopeLessonSpecifications':plan['lessons'],
        'lesson':lesson,'reservedFutureConcepts':[c for r in plan['lessons']if r['id']>lesson['id']for c in r['introduces']if c not in allowed]}
    context,record=project_recorded_context_to_current_scope(joint['courseContext'],current)
    if record is None:return joint,None
    result=copy.deepcopy(joint);result['courseContext']=context
    result['courseContext'].update(currentUserExecutionScope=copy.deepcopy(scope),currentScopeLessonSpecifications=copy.deepcopy(plan['lessons']))
    result['actualCurrentUserScopeRequirementView']=record
    return result,record
def explicit_scope_ids(scope):
    if not isinstance(scope,dict) or scope.get('kind')!='explicit_user_selected_lessons':
        raise ValueError('Missing explicit user-selected lesson scope.')
    ids=scope.get('lessonIds');count=scope.get('requestedLessonCount')
    if not isinstance(ids,list) or not ids or len(set(ids))!=len(ids) or count!=len(ids):
        raise ValueError('Declared user lesson scope is inconsistent.')
    path=Path(scope['scopeChangeRecord'])
    if not path.is_file():raise ValueError('Actual user scope-change record is absent.')
    record=json.loads(path.read_text())
    if record.get('activeLessonIds')!=ids or record.get('requestedLessonCount')!=count:
        raise ValueError('Current lesson scope differs from the actual user-change record.')
    return tuple(ids)
def user_scope(course):
    if isinstance(course.get('userExecutionScope'),dict):return course['userExecutionScope']
    if isinstance(course.get('executionScope'),dict):return course['executionScope']
    return None
def course_lesson_ids(course):
    scope=user_scope(course)
    if scope is not None:
        ids=explicit_scope_ids(scope)
    else:
        ids=tuple(row['id']for row in course['plan']['lessons'])
        if len(ids)!=8:raise ValueError('A changed lesson count needs the explicit actual user scope record.')
    if tuple(row['id']for row in course['plan']['lessons'])!=ids or tuple(row['id']for row in course['lessons'])!=ids:
        raise ValueError('Actual active plan/lesson rows differ from the requested execution scope.')
    return ids
def execution_scope_for_run(course,first_only):
    scope=user_scope(course)
    return scope if scope is not None else('first_lecture'if first_only else'course')
def operation_scope_name(course,first_lecture=False):
    if first_lecture:return 'actual_first_lecture_edit_and_media_reuse'
    return 'actual_current_scope_edit_and_media_reuse'if user_scope(course)is not None else'actual_eight_lecture_edit_and_media_reuse'
def snapshot_scope_name(course,first_lecture=False):
    if first_lecture:return 'actual_accepted_first_lecture_artifacts'
    return 'actual_accepted_current_scope_artifacts'if user_scope(course)is not None else'actual_accepted_eight_lecture_artifacts'
def assert_task_current_scope(task):
    inputs=task.get('inputs',{})
    if task.get('executionScopeStatus')=='out_of_current_user_scope' or inputs.get('executionScopeStatus')=='out_of_current_user_scope':
        raise ValueError('out_of_current_user_scope: latest user request retains this lesson as history only.')
    scope=inputs.get('currentUserExecutionScope')
    if isinstance(scope,dict) and inputs.get('moocLessonId')not in explicit_scope_ids(scope):
        raise ValueError('out_of_current_user_scope: this lesson is excluded from current execution.')
