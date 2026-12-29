"""Actual independent standard content judgments for an explicit component revision."""
from pathlib import Path
import copy
import json

from .mooc_manim import write_json
from .mooc_media import _stamp
from .mooc_acceptance import CONTENT_CHECKS,pending_report,check_record,require_checks
from .agent_request import checked_json
from .authoring_gateway import independent_review_route,independent_response_identity,_verified_review_source

def review_current_qualified_content(runner,task,root,joint,structure,produced,gateway):
    root=Path(root);directory=root/'s1/mooc/qualified-component-revision/actual-independent-content-review'
    ppt=produced['pptRecord'];math=produced['mathRecord'];versions={}
    for record in[ppt,math]:
        for path,version in record['actualSourceFileVersions'].items():
            if _stamp(path)!=version:raise ValueError('A real current content input/output changed before independent review.')
            versions[path]=version
    for path in[root/'s1/mooc/joint-plan.json',root/'s1/course_structure.json',root/'s1/mooc/narrative.json']:
        versions[str(path)]=_stamp(path)
    target={'actualOperationId':task['inputs']['actualMoocOperationId'],'courseId':task['inputs']['moocCourseId'],
        'taskId':task['id'],'lessonId':joint['lessonId'],'contentRevision':joint['contentRevision'],
        'actualPptVersion':_stamp(ppt['actualPptx']),'actualCurrentJointVersion':_stamp(root/'s1/mooc/joint-plan.json')}
    schema={'type':'object','required':['actualContentTarget','actualReviewedFileVersions','actualChecks','issues','uncertainties','Q21Changed'],
        'properties':{'actualContentTarget':{'type':'object'},'actualReviewedFileVersions':{'type':'object'},
        'actualChecks':{'type':'array'},'issues':{'type':'array'},'uncertainties':{'type':'array'},'Q21Changed':{'const':False}}}
    prompt=('ACTUAL_CURRENT_QUALIFIED_COMPONENT_CONTENT_REVIEW_V1\n'
        'Review the exact complete current lesson joint/source/previous references, all actual current PPT pages and real mathematical outputs/states. '
        'Judge every Q02/Q03/Q04/Q05/Q06/Q07/Q08/Q09/Q11 individually; return actualChecks rows '
        '{id,status,actualMethod,actualInspectedArtifacts,issues,uncertainties}. '
        'Read real images, original genuine source reviews and actual mathematical code/input/render/state mappings. '
        'Exact retained source observations may retain their bounded real scope, but do not transfer the before Task passed status. '
        'For each required mathematical state use actual current frames or an explicitly verified same-pixel/source relation to original actually reviewed frames. '
        'Source approval or file presence alone does not establish actual current presentation. '
        'Preserve original renderer versus current CFR/hold distinction, raw ASR spellings, creator/reviewer attribution and original failures. '
        'Do not accept Q10/Q12/final synchronization/lip/teacher/Q21 here. Return the exact target and complete versions with real issues/uncertainties.\n'
        +json.dumps({'actualTarget':target,'actualCurrentJoint':str(root/'s1/mooc/joint-plan.json'),
            'actualCurrentStructure':str(root/'s1/course_structure.json'),'actualCurrentNarrative':str(root/'s1/mooc/narrative.json'),
            'actualPptRecord':ppt,'actualMathematicalRecord':math,'actualCompleteReviewedFileVersions':versions},ensure_ascii=False))
    def validate(value):
        if value.get('actualContentTarget')!=target or value.get('actualReviewedFileVersions')!=versions or value.get('Q21Changed')is not False:
            raise ValueError('The actual independent current content binding differs.')
        rows=value.get('actualChecks',[])
        if len(rows)!=len(CONTENT_CHECKS)or {r.get('id')for r in rows}!=set(CONTENT_CHECKS):raise ValueError('The actual standard content check scope is incomplete.')
        if value.get('issues')!=[]or value.get('uncertainties')!=[]:raise ValueError('Actual independent content review has unresolved findings.')
        for row in rows:
            if row.get('status')!='passed'or row.get('issues')!=[]or row.get('uncertainties')!=[]or not row.get('actualMethod'):
                raise ValueError('An actual current content check did not pass: '+str(row.get('id')))
            paths=row.get('actualInspectedArtifacts',[])
            if not paths or any(path not in versions for path in paths):raise ValueError('An actual content check has unbound source artifacts.')
        for path,version in versions.items():
            if _stamp(path)!=version:raise ValueError('An actually reviewed content dependency changed.')
        return value
    independent_review_route(gateway)
    answer=checked_json(gateway,prompt,validate,directory,response_schema=schema,max_output_tokens=262144)
    identity=independent_response_identity(gateway,directory,require_root=True)
    verified=_verified_review_source(identity['route'],identity,require_root=True)
    response_file=directory/'actual-genuine-current-content-response.json'
    write_json(response_file,{'actualResponse':answer,'actualIdentity':verified,'actualNoFinalOrQ21Granted':True})
    report=pending_report(task['id'],joint['contentRevision'])
    for row in answer['actualChecks']:
        report['checks'][row['id']]=check_record(row['id'],'passed',method=row['actualMethod'],
            artifacts=[*row['actualInspectedArtifacts'],response_file],reviewer=verified,
            measurements={'actualCurrentContentTarget':target,'actualIndependentResponse':str(response_file),
                'actualBeforeAcceptanceTransferred':False,'actualFinalMediaOrQ21Granted':False})
    report['status']='content_checks_passed_final_media_pending'
    require_checks(report,CONTENT_CHECKS,'当前明确组件版本完整内容检查',revision=joint['contentRevision'])
    write_json(root/'mooc-checks/content-review.json',report);write_json(root/'mooc-checks/acceptance.json',report)
    return report
