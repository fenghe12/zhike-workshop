"""Page-aligned course generation through the DeepPresenter framework."""
import json
import os
import socket
import subprocess
import time
import uuid
import urllib.parse
import urllib.request
from contextlib import contextmanager, ExitStack
from pathlib import Path

from .config import Settings
from .course_agent import CourseStructureAgent


def _verify_model_process(process, expected_command, log):
    actual=[part.decode()for part in Path(f'/proc/{process.pid}/cmdline').read_bytes().split(b'\0')if part]
    if process.pid <= 1 or actual!=expected_command:
        raise RuntimeError('模型进程与当前创建的进程不一致，未发送终止信号。')
    record=subprocess.check_output(['ps','-p',str(process.pid),'-o','pid=,ppid=,args='],text=True)
    log.write(('Verified owned model process before stopping: '+record).encode());log.flush()


@contextmanager
def managed_model():
    if os.environ.get('SMARTCOURSE_DEEPPRESENTER_MODEL_MODE')=='api':
        yield
        return
    control=os.environ.get('SMARTCOURSE_REMOTE_DEEPPRESENTER_CONTROL')
    local_command=os.environ.get('SMARTCOURSE_LOCAL_DEEPPRESENTER_COMMAND')
    if local_command:
        from .resource_scheduler import ResourceScheduler
        scheduler=ResourceScheduler(Settings.from_env().data_root)
        command=json.loads(local_command)
        if not isinstance(command,list) or not command or not all(isinstance(item,str) for item in command):
            raise ValueError('DeepPresenter 本地启动配置无效。')
        health=os.environ.get('SMARTCOURSE_DEEPPRESENTER_HEALTH','http://127.0.0.1:17815/health')
        log_path=Path(os.environ['SMARTCOURSE_LOCAL_DEEPPRESENTER_LOG'])
        log_path.parent.mkdir(parents=True,exist_ok=True)
        with ExitStack() as resources:
            for resource in sorted({scheduler.STAGES['S3'][0],scheduler.STAGES['S4'][0]}):
                resources.enter_context(scheduler.acquire(resource))
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            endpoint=urllib.parse.urlparse(health)
            if endpoint.hostname not in {'127.0.0.1','localhost','::1'} or endpoint.port is None:
                raise ValueError('DeepPresenter 健康检查必须使用本机地址和端口。')
            try:
                with socket.create_connection((endpoint.hostname,endpoint.port),timeout=2):
                    pass
            except OSError:
                pass
            else:raise RuntimeError('DeepPresenter 端口已有服务运行，请检查服务配置。')
            with log_path.open('ab') as log:
                env=os.environ.copy()
                if os.environ.get('SMARTCOURSE_DEEPPRESENTER_DEVICE')=='cpu':
                    env['CUDA_VISIBLE_DEVICES']=''
                    command=[value for index,value in enumerate(command)
                        if value not in {'--fit','--fit-target','--n-gpu-layers'}
                        and (index==0 or command[index-1] not in {'--fit','--fit-target','--n-gpu-layers'})]
                    command.extend(['--n-gpu-layers','0','--no-mmproj-offload'])
                process=subprocess.Popen(command,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
                try:
                    for _ in range(180):
                        if process.poll() is not None:
                            raise RuntimeError('DeepPresenter 模型服务启动失败，请查看服务日志。')
                        try:
                            with opener.open(health,timeout=2) as response:
                                if json.load(response).get('status')=='ok':break
                        except (OSError,ValueError):pass
                        time.sleep(1)
                    else:raise RuntimeError('DeepPresenter 模型服务启动超时。')
                    yield
                finally:
                    if process.poll() is None:
                        _verify_model_process(process,command,log)
                        process.terminate()
                        try:process.wait(timeout=20)
                        except subprocess.TimeoutExpired:
                            _verify_model_process(process,command,log)
                            process.kill();process.wait()
        return
    if not control:
        yield
        return
    from .remote_media import _connection
    flags,port,host=_connection()
    python=os.environ['SMARTCOURSE_REMOTE_PYTHON']
    import shlex
    def invoke(action):
        return subprocess.run(['ssh',*flags,'-p',str(port),host,shlex.join([python,control,action])],
                              capture_output=True,text=True,timeout=600)
    from .resource_scheduler import ResourceScheduler
    scheduler=ResourceScheduler(Settings.from_env().data_root)
    # Topic generation shares device memory with the speech and avatar engines.
    with ExitStack() as resources:
        for resource in sorted({scheduler.STAGES['S3'][0],scheduler.STAGES['S4'][0]}):
            resources.enter_context(scheduler.acquire(resource))
        started=invoke('start')
        if started.returncode:
            raise RuntimeError('DeepPresenter 模型启动失败：'+started.stderr[-600:])
        try:
            yield
        finally:
            stopped=invoke('stop')
            if stopped.returncode:
                raise RuntimeError('DeepPresenter 模型进程未正常停止，请检查模型服务日志。')


def generate_native(topic,destination,*,pages,audience,minutes,language,requirements='',source_material=None,teaching_plan=None,
                    repair_feedback=None,previous_generation=None):
    """Invoke the official Research/Design/render/review/PPTX workflow."""
    destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
    python=Path(os.environ.get('SMARTCOURSE_NATIVE_PPT_PYTHON',''))
    config=Path(os.environ.get('SMARTCOURSE_NATIVE_PPT_CONFIG',''))
    if not python.is_file() or not config.is_file():
        raise RuntimeError('DeepPresenter-native 官方运行环境或配置尚未就绪，不能改用简化课件生成。')
    work=destination.parent/'deeppresenter-native'
    work.mkdir(parents=True,exist_ok=True)
    from .mooc_material_locations import source_unit_reference
    if isinstance(source_material,list):
        source_material=[source_unit_reference(unit)if isinstance(unit,dict)else unit for unit in source_material]
    if isinstance(teaching_plan,dict)and isinstance(teaching_plan.get('sourceMaterials'),list):
        teaching_plan={**teaching_plan,'sourceMaterials':[source_unit_reference(unit)for unit in teaching_plan['sourceMaterials']]}
    request={'topic':topic,'pages':pages,'audience':audience,'minutes':minutes,'language':language,
             'requirements':requirements,'source_material':source_material,'joint_plan':teaching_plan,
             'repair_feedback':repair_feedback,'previous_workspace':(previous_generation or {}).get('workspace')}
    manifest_path=destination.parent/'generation-manifest.json'
    from .approved_temporary_deck import reuse_approved_temporary_deck
    approved=reuse_approved_temporary_deck(destination,request)
    if approved is not None:return approved
    if manifest_path.is_file() and destination.is_file():
        saved=json.loads(manifest_path.read_text())
        actual_request={k:v for k,v in request.items() if k!='previous_workspace'}
        old_request={k:v for k,v in saved.get('request',{}).items() if k!='previous_workspace'}
        if old_request==actual_request and saved.get('generator')=='official-deeppresenter-agentloop':
            structure=Path(saved.get('course_structure',''))
            if structure.is_file():
                from .native_ppt_inspections import require_current_inspections
                require_current_inspections(saved['inspectionDirectory'],pages)
                return {**saved,'manifest':str(manifest_path)}
    run=work/'runs'/uuid.uuid4().hex[:12];run.mkdir(parents=True,exist_ok=True)
    request_path=run/'generation-request.json'
    request_path.write_text(json.dumps(request,ensure_ascii=False,indent=2))
    env=os.environ.copy()
    for key in ('TMPDIR','TMP','TEMP'):env[key]=str(run/'tmp')
    env['XDG_CACHE_HOME']=str(run/'cache')
    env['DEEPPRESENTER_WORKSPACE_BASE']=str(run/'workspace')
    env['PYTHONDONTWRITEBYTECODE']='1'
    for path in (run/'tmp',run/'cache',run/'workspace'):path.mkdir(parents=True,exist_ok=True)
    command=[str(python),'-B','-m','app.native_ppt_runtime','--request',str(request_path),
             '--output',str(destination),'--workspace',str(run/'workspace'),'--config',str(config)]
    with managed_model(),(run/'execution.log').open('ab') as log:
        result=subprocess.run(command,env=env,stdout=log,stderr=log,timeout=43200)
    if result.returncode:
        raise RuntimeError('DeepPresenter-native 官方生成或实际页面审阅未通过，请查看本讲 execution.log。')
    outcome=run/'native-result.json'
    if not outcome.is_file() or not destination.is_file():
        raise RuntimeError('官方生成没有返回实际 PPTX 和运行记录。')
    manifest=json.loads(outcome.read_text())
    if manifest.get('generator')!='official-deeppresenter-agentloop':
        raise RuntimeError('课件来源与指定的官方 DeepPresenter 流程不一致。')
    structure=CourseStructureAgent().from_pptx(destination,destination.parent.name)
    if len(structure['pages'])!=pages:raise RuntimeError('实际课件与教学分镜页数不一致。')
    planned=(teaching_plan or {}).get('pages',[])
    if planned:
        if len(planned)!=pages:raise ValueError('联合教学分镜与课件页数不一致。')
        for page,plan in zip(structure['pages'],planned):
            page['script_text']=''.join(sentence['text'] for sentence in plan['sentences'])
            page['script_source']='joint_teaching_plan'
        from .pptx_notes import write_speaker_notes
        write_speaker_notes(destination,structure['pages'])
    structure.update(input_mode='topic',course_topic=topic,language=language,
                     generated_pptx=str(destination),total_pages=pages)
    structure_path=destination.parent/'generated-course-structure.json'
    structure_path.write_text(json.dumps(structure,ensure_ascii=False,indent=2))
    manifest.update(request=request,course_structure=str(structure_path),pages=pages,
                    source_language=language,courseAcceptance='pending_independent_course_review')
    manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    return {**manifest,'manifest':str(manifest_path)}
