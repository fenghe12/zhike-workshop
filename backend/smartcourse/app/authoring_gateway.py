"""Explicit current-Codex author endpoint; independent reviewers keep their client."""
import os
from dataclasses import replace
from .gateway import ResponsesGateway


def authoring_gateway(review_gateway):
    url=os.environ.get('SMARTCOURSE_AUTHOR_GATEWAY_URL')
    model=os.environ.get('SMARTCOURSE_AUTHOR_GATEWAY_MODEL')
    if not url or not model:
        raise RuntimeError('内容作者接口未显式配置；不能使用独立审阅模型代写正文。')
    if model!='codex-host-agent':
        raise RuntimeError('当前实际作者接口标识必须为用户授权的codex-host-agent。')
    settings=replace(review_gateway.settings,gateway_url=url,gateway_model=model,
                     gateway_token='local-current-codex-transport')
    return ResponsesGateway(settings,timeout=review_gateway.timeout)


def independent_review_route(gateway):
    """Validate the explicitly authorized independent queue, without sending a request."""
    settings=getattr(gateway,'settings',None)
    model=getattr(settings,'gateway_model',None)
    endpoint=getattr(settings,'gateway_url',None)
    if (model!='codex-independent-supervisor' or
            endpoint!='http://127.0.0.1:17817/v1/chat/completions'):
        raise RuntimeError('独立审阅必须使用当前明确的Codex监督队列；旧模型和作者接口不能代替。')
    if endpoint==os.environ.get('SMARTCOURSE_AUTHOR_GATEWAY_URL') or model==os.environ.get('SMARTCOURSE_AUTHOR_GATEWAY_MODEL'):
        raise RuntimeError('作者和独立审阅入口必须分别配置。')
    return {'model':model,'endpoint':endpoint,
            'assignmentPolicy':'mathematics reviewed by /root; other content may use /root/codex_ppt_slide_01',
            'requiredAnswerPolicy':'actual current Codex reviewer response; no automatic answer'}


def _verified_review_source(route,identity,*,require_root=False):
    """Read the real transport records; identity strings alone cannot establish review."""
    import json
    from pathlib import Path
    if identity.get('route')!=route:raise RuntimeError('审阅身份属于其他路由或模型。')
    actor=identity.get('actualReviewerAgent')
    provider={'/root':'current Codex supervisor',
              '/root/codex_ppt_slide_01':'current Codex independent reviewer'}.get(actor)
    if provider is None or (require_root and actor!='/root'):
        raise RuntimeError('当前实际数学审阅必须由/root执行，其他审阅仅允许已授权的独立审阅者。')
    number=identity.get('actualRequestNumber')
    if isinstance(number,bool)or not isinstance(number,int)or number<1:raise RuntimeError('缺少真实独立队列请求编号。')
    queue=Path(os.environ['SMARTCOURSE_ROOT'])/'reports/supervision-20261129/independent-supervisor-review-queue'/f'request-{number:04d}'
    paths={'request':queue/'review-request.json','rawRequest':queue/'raw-request.json',
           'answer':queue/'supervisor-answer.json','response':queue/'actual-response.json',
           'gatewayResponse':Path(identity['gatewayResponse'])}
    if any(not p.is_file()for p in paths.values()):raise RuntimeError('独立审阅原始请求、回答或响应记录缺失。')
    records={key:json.loads(path.read_text())for key,path in paths.items()}
    request,answer,response,gateway=(records[k]for k in ['request','answer','response','gatewayResponse'])
    provenance=gateway.get('generationProvenance')or{}
    actual=response.get('generation_provenance')or{}
    if (gateway.get('model')!=route['model']or response.get('model')!=route['model']or
        records['rawRequest'].get('model')!=route['model']or request.get('requestedModel')!=route['model']or
        request.get('requestNumber')!=number or request.get('endpoint')!='/v1/chat/completions' or
        request.get('actualProvider')!=provider or request.get('actualReviewerAgent')!=actor or request.get('assignedReviewerAgent')!=actor or
        answer.get('actualReviewerAgent')!=actor or answer.get('actualProvider')!=provider or
        provenance.get('actualReviewerAgent')!=actor or provenance.get('actualProvider')!=provider or
        provenance.get('actualRequestNumber')!=number or actual!=provenance):
        raise RuntimeError('独立审阅的真实响应来源与指定模型、审阅者或请求编号不一致。')
    raw=response['choices'][0]['message']['content']
    if gateway.get('rawText','').strip()!=raw.strip()or json.loads(raw)!=answer.get('review'):
        raise RuntimeError('当前审阅结果与独立审阅者实际回答不同。')
    versions={key:{'path':str(path),'bytes':path.stat().st_size,'modifiedNs':path.stat().st_mtime_ns}for key,path in paths.items()}
    if identity.get('sourceVersions')is not None and identity['sourceVersions']!=versions:
        raise RuntimeError('已缓存审阅的实际来源文件版本发生变化，必须重新审阅。')
    return {'route':route,'actualReviewerAgent':actor,'actualProvider':provider,
            'actualRequestNumber':number,'gatewayResponse':str(paths['gatewayResponse']),
            'sourceVersions':versions,'actualTransportResponseVerified':True}


def independent_response_identity(gateway,directory,*,require_root=False):
    import json
    from pathlib import Path
    route=independent_review_route(gateway)
    directory=Path(directory);validation=json.loads((directory/'validation.json').read_text())
    if validation.get('passed')is not True or not validation.get('attempts'):
        raise RuntimeError('当前独立审阅没有实际完成并通过结构检查的响应。')
    run=Path(validation['runDirectory'])
    if not run.resolve().is_relative_to(directory.resolve()):raise RuntimeError('独立审阅响应目录不属于当前检查。')
    response=run/f"attempt-{validation['attempts']}"/'attempt-1.json'
    record=json.loads(response.read_text());provenance=record.get('generationProvenance')or{}
    return _verified_review_source(route,{'route':route,'actualReviewerAgent':provenance.get('actualReviewerAgent'),
        'actualRequestNumber':provenance.get('actualRequestNumber'),'gatewayResponse':str(response)},require_root=require_root)


def independent_identity_matches(record,route,*,require_root=False,rejection_directory=None):
    import json
    from pathlib import Path
    identity=record.get('independentReviewIdentity')
    reason=None
    if not isinstance(identity,dict):reason='Cached result has no actual independently verified reviewer identity.'
    else:
        try:
            verified=_verified_review_source(route,identity,require_root=require_root)
            answer=json.loads(Path(verified['sourceVersions']['answer']['path']).read_text())['review']
            if any(record.get(key)!=value for key,value in answer.items()):
                reason='Cached result content differs from the actual independent reviewer answer.'
        except (RuntimeError,ValueError,KeyError,TypeError,OSError)as error:
            reason=type(error).__name__+': '+str(error)
    if reason is None:return True
    if rejection_directory is not None:
        directory=Path(rejection_directory)/'cache-identity-rejections';directory.mkdir(parents=True,exist_ok=True)
        number=1
        while(directory/f'rejection-{number:04d}.json').exists():number+=1
        (directory/f'rejection-{number:04d}.json').write_text(json.dumps({'status':'rejected_for_current_cache_reuse',
            'reason':reason,'requiredRoute':route,'requiresRoot':require_root,
            'recordedIdentity':identity,'oldActualReviewNotRelabeled':True},ensure_ascii=False,indent=2))
    return False


def archive_prior_review_records(directory,paths):
    """Keep historical records before replacing a cache with an actual new review."""
    from pathlib import Path
    import shutil
    directory=Path(directory);existing=[Path(p)for p in paths if Path(p).exists()]
    if not existing:return
    history=directory/'historical-review-records';history.mkdir(exist_ok=True)
    number=1
    while (history/f'review-{number:04d}').exists():number+=1
    destination=history/f'review-{number:04d}';destination.mkdir()
    import json
    (destination/'history-record.json').write_text(json.dumps({'reason':'Prior cache was not accepted for this current input/route/actual reviewer identity; retained before saving an actual new independent review.',
        'retainedPaths':[str(p)for p in existing],'oldReviewerIdentityRewritten':False},ensure_ascii=False,indent=2))
    for path in existing:
        target=destination/path.name
        if path.is_dir():shutil.copytree(path,target,copy_function=shutil.copy2)
        else:shutil.copy2(path,target)
