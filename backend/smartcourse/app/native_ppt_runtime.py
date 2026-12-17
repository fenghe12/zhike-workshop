"""Run the official DeepPresenter AgentLoop inside the persistent campus container."""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import shutil
from pathlib import Path


def validate_deeppresenter_model_roles(roles):
    expected={'research_agent','design_agent','long_context_model'}
    if set(roles)!=expected:
        raise ValueError('DeepPresenter生成记录必须包含研究、设计和长上下文模型。')
    for role,model in roles.items():
        if not isinstance(model,str) or not model.strip():
            raise ValueError('DeepPresenter模型尚未配置：'+role)
        if model != 'codex-host-agent':
            raise ValueError('当前用户授权的课件作者为当前Codex，研究、设计及生成辅助必须使用真实codex-host-agent标识：'+role)


def require_deeppresenter_generation_models(config):
    validate_deeppresenter_model_roles({role:getattr(config,role).model
        for role in ('research_agent','design_agent','long_context_model')})


def configure_native_roles(official, workspace):
    """Keep the official DeepPresenter roles focused on their current stages."""
    phase=('你是DeepPresenter的Research角色，只核对与组织已有教学知识稿。'
        'course-teaching.md已经是完整的Markdown文稿，包含主题、全部单元、逐句讲稿、论述、条件与原始来源引用。'
        '只需连续调用read_file读取这个文件；省略offset会继续取得下一部分。'
        '必须读到eof=true后，直接调用finalize返回course-teaching.md的路径。'
        '这是只读研究阶段，不复制、不抄写、不创建research.md，也不将工具的分页提示写进文稿。'
        '静态图片和HTML排版由后续DeepPresenter Design角色制作；'
        '本角色不制作图片、HTML、PPTX、Manim或其他视频源码。'
        '不能把工作总结作为正式课件或把未完成的工作写成已通过。')

    class Research(official.Research):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            self.chat_history[0].content.append({'type':'text','text':phase})
            self._memory_tools=self.tools
            self.tools=[tool for tool in self.tools if tool['function']['name']in{'read_file','finalize'}]

        async def compact_history(self,keep_head=2,keep_tail=4):
            active=self.tools;self.tools=self._memory_tools
            try:return await super().compact_history(keep_head=keep_head,keep_tail=keep_tail)
            finally:self.tools=active

        async def loop(self,request,outline_path=None):
            actual=request.model_copy(deep=True)
            actual.instruction=phase
            (Path(workspace).parent/'native-research-input.json').write_text(json.dumps({
                'researchModel':self.model,'contextWindow':self.context_window,
                'completeTeachingInputFile':str(Path(workspace)/'course-teaching.md'),
                'actualInstruction':actual.instruction,
                'officialResearchLoopRetained':True,'courseAcceptance':'not_passed'},ensure_ascii=False,indent=2))
            async for event in super().loop(actual,outline_path):yield event

    class Design(official.Design):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            from .native_input_reader import reset_source_cursors
            reset_source_cursors(Path(workspace).parent/'native-read-state')
            self.chat_history[0].content.append({'type':'text','text':
                '当前只制作PPT与静态素材，不生成Manim或其他视频源码。'
                '按course-outline.json给出的completeUnitFile读取每页完整画面文件；'
                'read_file的代码围栏内是原文，围栏外是读取状态；'
                '不得把分页提示或读取状态复制进文件或edit_block参数。'
                '修改之前从offset=0完整读取当前代码文件。'
                '所有页都须制作实际HTML并调用inspect_slide，修订后复审。'})

        async def compact_history(self,keep_head=2,keep_tail=4):
            return await super().compact_history(keep_head=keep_head,keep_tail=keep_tail)

    official.Research=Research
    official.Design=Design


async def generate(request_path, output_path, workspace, config_path):
    request_path=Path(request_path).resolve()
    output_path=Path(output_path).resolve()
    config_path=Path(config_path).resolve()
    from deeppresenter.agents.env import AgentEnv
    from deeppresenter.utils.config import DeepPresenterConfig
    from deeppresenter.utils.typings import InputRequest
    import deeppresenter.main as official

    class PersistentContainerEnv(AgentEnv):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            # Keep a complete ordinary HTML page plus explicit reader metadata.
            self.cutoff_len=max(self.cutoff_len,16000)

        async def _execute_tool(self, name, arguments):
            if name=='finalize':
                value=Path(arguments.get('outcome',''))
                value=(self.workspace/value).resolve() if not value.is_absolute() else value.resolve()
                if not value.is_relative_to(self.workspace):
                    raise ValueError('最终产物必须由当前工作目录内的实际生成文件组成。')
                if arguments.get('agent_name')=='Research'and(self.workspace/'course-teaching.md').is_file():
                    complete=self.workspace/'course-teaching.md'
                    if value!=complete.resolve():
                        raise ValueError('已有完整原稿不需复制；请读完course-teaching.md后直接finalize该文件，不能使用部分抄写稿。')
                    state_file=self.workspace.parent/'native-read-state/cursors.json'
                    state=json.loads(state_file.read_text())if state_file.is_file()else{}
                    position=state.get(str(complete.resolve()),{})
                    if position.get('line')!=len(complete.read_text().splitlines(keepends=True))or position.get('column')!=0:
                        raise ValueError('完整原稿尚未读至结尾；继续read_file("course-teaching.md")，省略offset直到eof=true，再finalize。')
                    (self.workspace.parent/'research-reading-complete.json').write_text(json.dumps({
                        'model':config.research_agent.model,'input':str(complete),'readPosition':position,
                        'mode':'read_only_provided_complete_manuscript','courseAcceptance':'not_passed'},ensure_ascii=False,indent=2))
            return await super()._execute_tool(name,arguments)

        async def __aenter__(self):
            # The task already executes inside its assigned campus container.
            # MCP tools use the supplied persistent workspace rather than a new
            # Docker daemon or access to the host's Docker socket.
            if any(s.command == 'docker' for s in self.mcp_configs):
                raise RuntimeError('当前运行配置不能启动宿主机或额外 Docker 容器。')
            await asyncio.wait_for(asyncio.gather(*(self.connect_server(server) for server in self.mcp_configs)),timeout=180)
            if not {'read_file', 'write_file', 'inspect_slide', 'finalize'} <= self._tools_dict.keys():
                raise RuntimeError('官方 DeepPresenter 流程缺少文件、实际画面审阅或最终产物工具。')
            return self

    official.AgentEnv = PersistentContainerEnv
    request = json.loads(Path(request_path).read_text())
    workspace = Path(workspace).resolve();workspace.mkdir(parents=True, exist_ok=True)
    os.chdir(workspace)
    if request.get('previous_workspace'):
        previous=Path(request['previous_workspace']).resolve()
        if not previous.is_dir() or not previous.is_relative_to(Path(request_path).resolve().parents[2]):
            raise ValueError('修订来源必须属于本讲已有的官方生成工作目录。')
        shutil.copytree(previous,workspace,dirs_exist_ok=True)
    attachments=[];seen=set();material_catalogs={}
    sources=request.get('source_material')
    source_units=sources.get('units',[]) if isinstance(sources,dict) else sources if isinstance(sources,list) else []
    joint=request.get('joint_plan')
    for entry in [*source_units,*((joint or {}).get('sourceMaterials',[]))]:
        if isinstance(entry,dict) and entry.get('path'):
            original=Path(entry['path']).resolve()
            if original.is_file():
                if str(original) not in seen:attachments.append(str(original));seen.add(str(original))
                entry['originalPersistentPath']=str(original);entry['path']='attachments/'+original.name
                location=entry.get('locationCatalog')
                if location:
                    from .mooc_material_locations import material_version
                    location=Path(location).resolve()
                    if not location.is_file():raise ValueError('课件引用的材料缺少图表定位索引。')
                    catalog=json.loads(location.read_text())
                    if catalog.get('sourceVersion')!=material_version(original):
                        raise ValueError('材料图表索引与实际来源版本不一致。')
                    catalog['originalPersistentPath']=str(original);catalog['path']='attachments/'+original.name
                    material_catalogs[location.name]=catalog
                    entry['locationCatalog']='attachments/'+location.name
    for page in (joint or {}).get('pages',[]):
        if page.get('previewAsset'):
            original=Path(page['previewAsset']).resolve()
            if not original.is_file():raise RuntimeError('联合规划中的实际动画关键帧不存在。')
            if str(original) not in seen:attachments.append(str(original));seen.add(str(original))
            page['previewAsset']='attachments/'+original.name
    context = workspace/'course-input.json'
    copied={};attachment_directory=workspace/'attachments';attachment_directory.mkdir(exist_ok=True)
    for attachment in attachments:
        source=Path(attachment)
        if source.name in copied and copied[source.name].read_bytes()!=source.read_bytes():
            raise ValueError('不同实际输入文件具有相同名称，需要明确区分后再生成课件。')
        copied[source.name]=source
        shutil.copy2(source,attachment_directory/source.name)
    attachments=[str(attachment_directory/name) for name in copied]
    catalog_inputs={}
    for name,catalog in material_catalogs.items():
        destination=attachment_directory/name
        if name in copied:raise ValueError('来源图表索引与已有附件名称冲突。')
        text=json.dumps(catalog,ensure_ascii=False,indent=2);destination.write_text(text)
        catalog_inputs[destination]=text;attachments.append(str(destination))
    input_text=json.dumps(request, ensure_ascii=False, indent=2)
    context.write_text(input_text)
    protected_inputs={context:input_text,**catalog_inputs}
    outline=workspace/'course-outline.json'
    if joint:
        from .mooc_context import page_context
        from .native_teaching_input import build_complete_teaching_reader,build_complete_knowledge_reader
        units=workspace/'teaching-units';units.mkdir(exist_ok=True);entries=[]
        complete_contexts=[]
        for page in joint['pages']:
            unit_file=units/f'page-{page["page_id"]:03d}.json'
            complete_context=page_context(joint,page['page_id']);complete_contexts.append(complete_context)
            unit_text=json.dumps(complete_context,ensure_ascii=False,indent=2)
            unit_file.write_text(unit_text);protected_inputs[unit_file]=unit_text
            unit_reader=unit_file.with_suffix('.md')
            reader_text,_=build_complete_teaching_reader(request,[complete_context])
            unit_reader.write_text(reader_text);protected_inputs[unit_reader]=reader_text
            entries.append({k:page[k] for k in ('page_id','unitId','title','purpose','visualKind','targetSeconds')})
            entries[-1]['completeUnitFile']=str(unit_reader.relative_to(workspace))
            entries[-1]['completeCanonicalUnitFile']=str(unit_file.relative_to(workspace))
        reading_file=workspace/'course-teaching.md'
        reading_text,reading_audit=build_complete_knowledge_reader(request,complete_contexts)
        reading_file.write_text(reading_text);protected_inputs[reading_file]=reading_text
        audit_file=workspace/'teaching-reader-audit.json'
        audit_text=json.dumps(reading_audit,ensure_ascii=False,indent=2)
        audit_file.write_text(audit_text);protected_inputs[audit_file]=audit_text
        outline_text=json.dumps({k:request[k] for k in ('topic','pages','audience','minutes','language','requirements')},ensure_ascii=False,indent=2)
        outline_text=json.dumps({**json.loads(outline_text),'units':entries,'agreements':joint['courseAgreements'],
            'fullInput':'course-input.json','actualMaterialsDirectory':'attachments'},ensure_ascii=False,indent=2)
        outline.write_text(outline_text);protected_inputs[outline]=outline_text
    required = ('topic', 'pages', 'audience', 'minutes', 'language', 'requirements')
    if any(key not in request for key in required):
        raise ValueError('DeepPresenter 缺少教学要求输入。')
    input_instruction=(
        '先完整读取 course-teaching.md 中已保存的全部逐句讲稿、论述、条件和引用原文。'
        'Research核对已有教学内容与来源后可直接沿用这份完整讲稿，不需要再撰写另一份讲稿。'
        'Design按 course-outline.json 逐页读取 completeUnitFile 指向的完整Markdown阅读文件；'
        '每页保留全部对象、颜色、数值、画面状态、动作及引用关系，重复原文以编号关联且完整保存在文件中。'
        '对应JSON和course-input.json保留全部机器记录供逐项核对。读取超过一屏时继续按行读取，不能遗漏后半部分。'
        'course-teaching.md、course-input.json、course-outline.json、teaching-units及原始材料均为只读输入；如需写研究产物，请另用research.md。'
        if joint else '先读取 course-input.json 中完整的主题、教学对象、来源及教学要求。')
    instruction = (input_instruction+
        'course-input.json 保留全部输入。材料的 locationCatalog 保存实际页码、段落、图像位置和表格单元格；'
        '这些位置记录不表示内容已经审阅。使用图表前读取原材料的对应实际页面，检查条件、标签和含义。'
        '根据这些材料制作整讲教学课件。各页使用 slide_01.html 等连续编号的文件名。完整遵循教学要求、整课约定、'
        '实际前置内容、来源材料和联合教学分镜。先研究材料，再设计实际图文页面。'
        '保持分镜中的页码、知识范围、数学条件、符号、案例和动态教学需求。'
        '动态页面需要为动画及其说明预留适当画面；普通页面需要实际图表、公式或图像，'
        '当前阶段只生成PPT，Manim视频将在后续单独制作；不要编写或寻找尚未生成的动画Python源码。'
        '每个 visualKind=manim 的页面必须包含实际 SVG 或 PNG 教学图像，并使用 img 标签，'
        '其 alt 精确写成 MANIM_VIEWPORT_ 加上该页 unitId。位置和大小按教学布局设计，'
        '该实际图像区域将在最终视频中显示对应的动态教学过程。若输入提供 previewAsset，'
        '直接使用该实际关键帧。动态图像外的数值说明必须明确区分初始、变化和最终状态，'
        '避免动画更新后静态文字继续声称旧值是当前值。'
        '不得把图片描述当成已生成的图片。每页必须调用 inspect_slide 查看实际渲染问题，'
        '修订后重新审阅；预算或时间不足不能省略审阅或把失败标为通过。'
        '课件服务于完整课堂讲授，目标为 '+str(request['minutes'])+' 分钟，教学对象为 '
        +str(request['audience'])+'。'
        '使用当前已安装的 Python、Node.js 和工具。所有文件、临时目录和缓存必须使用提供的'
        '持久化工作目录。禁止修改运行环境、凭据、项目源代码、服务或平台主命令。'
        '最终返回可转换成 PPTX 的实际课件。课件会在后续单独检查教学内容及实际 PPTX 页面。'
    )
    if request.get('repair_feedback'):
        instruction+='当前目录保留此前真实设计文件。根据 course-input.json 的 repair_feedback 修订具体问题，保留无关页面的有效设计，更新相关文字与图像，并重新执行全部页面审阅。禁止仅修改检查状态或省略问题。'
    config = DeepPresenterConfig.load_from_file(str(config_path))
    require_deeppresenter_generation_models(config)
    from yaml import safe_load
    raw_config=safe_load(config_path.read_text())
    if joint and raw_config.get('smartcourse_role_scoped_input'):
        configure_native_roles(official,workspace)
    loop = official.AgentLoop(config=config, session_id=workspace.name, workspace=workspace,
                              language='zh' if request['language'] in {'Simplified Chinese', 'Chinese', 'zh-CN', '中文'} else 'en')
    task = InputRequest(instruction=instruction, attachments=([str(reading_file),str(outline),str(context)]if joint else[str(context)])+attachments,
                        num_pages=str(request['pages']), powerpoint_type='16:9', enable_planner=False)
    events = workspace.parent/'native-events.jsonl'
    with events.open('a', encoding='utf-8') as log:
        async for event in loop.run(task):
            value = event.model_dump(mode='json') if hasattr(event, 'model_dump') else {'output': str(event)}
            log.write(json.dumps(value, ensure_ascii=False)+'\n');log.flush()
    final = Path(loop.intermediate_output.get('final', ''))
    if not final.is_absolute():final = workspace/final
    if not final.resolve().is_relative_to(workspace) or not final.is_file() or final.suffix.lower() != '.pptx':
        raise RuntimeError('官方 DeepPresenter 没有生成有效 PPTX；不能用 PDF 或固定模板替代。')
    from pptx import Presentation
    if len(Presentation(final).slides) != request['pages']:
        raise RuntimeError('实际 PPTX 页数与联合教学分镜不一致。')
    if any(not path.is_file() or path.read_text()!=text for path,text in protected_inputs.items()):
        raise RuntimeError('生成模型修改了已确定的课程输入或教学单元，需要恢复输入后重新生成。')
    for name,original in copied.items():
        supplied=attachment_directory/name
        if not supplied.is_file():raise RuntimeError('生成模型删除了实际来源附件。')
        with original.open('rb')as source,supplied.open('rb')as current:
            while True:
                first,second=source.read(1024*1024),current.read(1024*1024)
                if first!=second:raise RuntimeError('生成模型修改了实际来源或动画关键帧附件，必须恢复原始输入后重新生成。')
                if not first:break
    inspections = workspace.parent/'native-inspections'
    from .native_ppt_inspections import require_current_inspections
    require_current_inspections(inspections,request['pages'])
    output_path = Path(output_path);output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(final, output_path)
    result = {'engine': 'DeepPresenter', 'generator': 'official-deeppresenter-agentloop',
        'generationModels':{role:getattr(config,role).model for role in ('research_agent','design_agent','long_context_model')},
        'runtimeVersion': '1.1.38', 'generated_pptx': str(output_path),
        'intermediateOutputs': {k: str(v) for k,v in loop.intermediate_output.items()},
        'inspectionDirectory': str(inspections), 'jointInput': str(context),'workspace':str(workspace),
        'courseAcceptance': 'pending_independent_course_review'}
    (workspace.parent/'native-result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))


def main():
    from .runtime_fonts import asset_environment
    runtime_environment=asset_environment(dict(os.environ))
    for key in ('LD_LIBRARY_PATH','PATH'):
        if runtime_environment.get(key):os.environ[key]=runtime_environment[key]
    parser = argparse.ArgumentParser()
    parser.add_argument('--request', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--workspace', required=True)
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    asyncio.run(generate(args.request, args.output, args.workspace, args.config))


if __name__ == '__main__':main()
