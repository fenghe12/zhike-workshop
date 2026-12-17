"""Explicit correction of an actually failed final-video mathematical cue."""
from pathlib import Path
import copy
import json

from .mooc_qualified_revision_assets import (
    _qpath, _stamp, _read, validate_qualified_current_math,
)
from .mooc_manim import write_json

VERSION = 'final-sync-v3'


def apply_current_retiming(root, plan, page, timing_path, clock):
    if (plan['actualOperationId'] != '6988c47b35ec'
            or plan['currentTaskId'] != 'task_ce4a0aafdac6'
            or page['unitId'] != 'L01-U06'):
        raise ValueError('This explicit final-audio correction belongs to another operation or unit.')
    path = _qpath(root, plan, Path('s5') / plan['language'] /
                  'qualified-component-revision/actual-main-final-sync-retiming.json')
    control = _read(path)
    if (control['actualVersion'] != VERSION
            or control['actualOperationId'] != plan['actualOperationId']
            or control['actualTaskId'] != plan['currentTaskId']
            or control['actualChangedActionId'] != 'L01-P06-A05'
            or control['actualCanonicalActionIds'] != [a['id'] for a in page['actions']]
            or control['actualCanonicalActions'] != page['actions']
            or control['actualEarlierFinalPointAccepted'] is not False):
        raise ValueError('The explicit failed-final correction target differs.')
    for name, version in control['actualProtectedFileVersions'].items():
        if _stamp(name) != version:
            raise ValueError('An observed audio, failed-video or measurement source changed: ' + name)
    data = _read(timing_path)
    before = copy.deepcopy(data)
    if data != control['actualOriginalTiming']:
        raise ValueError('The real native timing input differs from the observed failed candidate.')
    frame = next(r for r in clock['pages'] if r['page'] == page['page_id'])
    if frame != control['actualPageFrameClock']:
        raise ValueError('Current actual PCM/frame allocation differs.')
    target = control['actualTargetGlobalCueFrame']
    local = target - frame['globalStartFrame']
    if not (isinstance(target, int) and local == 2470 and target == 15350):
        raise ValueError('The explicitly measured frame correction differs.')
    step = next(r for r in data['steps'] if r['id'] == control['actualChangedActionId'])
    if step['scheduledLocalCueFrame'] != 2456 or step['scheduledGlobalCueFrame'] != 15336:
        raise ValueError('The observed original cue frame differs.')
    step.update(start=local / 30, scheduledLocalCueFrame=local,
                scheduledGlobalCueFrame=target,
                actualOriginalAsrCue=copy.deepcopy(step),
                actualFinalAudioRetimingControl=str(path))
    for binding in data['bindings']:
        if binding['actionId'] == step['id']:
            binding.update(scheduledLocalCueFrame=local, scheduledGlobalCueFrame=target,
                           actualFinalAudioRetimingControl=str(path))
    data['source'] = (before['source'] +
                      '; A05 explicitly corrected from actual failed final audio NCC, '
                      'complete-source waveform and spectrum; original ASR rows retained')
    data['actualFinalAudioRetimingVersion'] = VERSION
    data['actualFinalAudioRetimingControl'] = str(path)
    data['actualOriginalTiming'] = before
    if (data['words'] != before['words'] or data['duration'] != before['duration']
            or data['steps'][:-1] != before['steps'][:-1]):
        raise ValueError('An unrelated word, duration or action changed.')
    write_json(timing_path, data)
    return [path, Path(__file__), *map(Path, control['actualProtectedFileVersions'])]



def request_qualified_current_math_review(runner,task,root,plan,math_record,gateway,*,phase='current_selected_speech'):
    """Request actual Root source/display review; no final synchronization/Q21 decision."""
    from .agent_request import checked_json
    from .authoring_gateway import independent_review_route,independent_response_identity
    if phase not in {'before_speech_source_preview','current_selected_speech'}:raise ValueError('The actual mathematical review phase is unknown.')
    math_record['actualReviewPhase']=phase
    if phase=='current_selected_speech':
        from .mooc_current_math_records import complete_current_review_record
        math_record=complete_current_review_record(root,plan,math_record)
    root=Path(root);units=[]
    for row,page in zip(math_record['actualPerPageSources'],plan['pages']):
        actual=row.get('actualMath')
        if actual is None:continue
        binding=copy.deepcopy(actual);binding.pop('actualIndependentVisualReviewIdentity',None)
        units.append({'page':row['page'],'unitId':page['actualCurrentJointPage']['unitId'],
            'actualCurrentCanonicalPage':page['actualCurrentJointPage'],'actualMath':binding})
    target={'courseId':plan['courseId'],'lessonId':plan['lessonId'],'actualOperationId':plan['actualOperationId'],
        'baseTaskId':task['baseTaskId'],'currentTaskId':task['id'],'language':plan['language'],'actualReviewPhase':phase,'actualUnits':units}
    versions=math_record['actualSourceFileVersions']
    for name,version in versions.items():
        if _stamp(name)!=version:raise ValueError('An actual current mathematical file changed before independent review.')
    schema={'type':'object','additionalProperties':False,'required':['actualCurrentMathTarget','actualReviewedMathFileVersions',
        'actualSourceAndVisualScopeApproved','issues','uncertainties','actualFinalSynchronizationOrQ21Granted'],
        'properties':{'actualCurrentMathTarget':{'type':'object'},'actualReviewedMathFileVersions':{'type':'object'},
        'actualSourceAndVisualScopeApproved':{'type':'boolean'},'issues':{'type':'array'},'uncertainties':{'type':'array'},
        'actualFinalSynchronizationOrQ21Granted':{'const':False}}}
    prompt=('ACTUAL_CURRENT_QUALIFIED_MATH_SOURCE_AND_DISPLAY_REVIEW_V1\n'
        'Review these exact actual normal-operation mathematical units and all source/actual output versions. '
        'Read actual current canonical data, real code/input, original raw speech/word and timing records, all action mappings, '
        'actual videos/events/key states and the real independent original observations. '
        'Retain original true renderer counts separately from current CFR and actual final-state hold/trim; '
        'a copy or one-frame presentation derivative is not a new renderer execution. '
        'Verify every original/current physical copy and all inherited source semantics/geometry/PCM/actions. '
        'For newly executed layout code actually view beginning/middle/end and required states. '
        'Only same-source observations with exact declared physical relations may retain bounded prior scope. '
        'Do not infer quality from status booleans or file presence and do not sign final movie synchronization/lip/Q21. '
        'Return this complete exact target/version matrix and actual issues/uncertainties.\n'
        +json.dumps({'actualCurrentMathTarget':target,'actualReviewedMathFileVersions':versions},ensure_ascii=False))
    def validate(value):
        if value.get('actualCurrentMathTarget')!=target or value.get('actualReviewedMathFileVersions')!=versions or value.get('actualFinalSynchronizationOrQ21Granted')is not False:
            raise ValueError('The actual independent mathematical review target/scope differs.')
        if not isinstance(value.get('issues'),list)or not isinstance(value.get('uncertainties'),list):raise ValueError('Actual mathematical findings are missing.')
        return value
    independent_review_route(gateway)
    directory=(root/'s1/mooc/qualified-component-revision/actual-independent-preview-math-review'if phase=='before_speech_source_preview'
        else _qpath(root,plan,Path('s5')/plan['language']/'qualified-component-revision/actual-independent-current-math-review-final-sync-v3'))
    answer=checked_json(gateway,prompt,validate,directory,response_schema=schema,max_output_tokens=262144)
    identity=independent_response_identity(gateway,directory,require_root=True)
    if answer['actualSourceAndVisualScopeApproved']is not True or answer['issues']!=[]or answer['uncertainties']!=[]:
        raise ValueError('Actual mathematical source/display review has unresolved findings.')
    math_record['actualIndependentVisualReviewIdentity']=identity
    for row in math_record['actualPerPageSources']:
        if row.get('actualMath')is not None:row['actualMath']['actualIndependentVisualReviewIdentity']=identity
    validate_qualified_current_math(runner,task,root,plan,math_record)
    output=(root/'s1/mooc/qualified-component-revision/actual-produced-preview-math.json'if phase=='before_speech_source_preview'
        else _qpath(root,plan,Path('s5')/plan['language']/'qualified-component-revision/actual-produced-current-math.json'))
    write_json(output,math_record)
    return math_record
