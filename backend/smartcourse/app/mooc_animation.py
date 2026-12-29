"""Storyboard-to-Manim programs, tracked rendering and independent visual repair."""
from __future__ import annotations

from .authoring_gateway import authoring_gateway

import ast
import copy
import json
import os
import shutil
import subprocess
from pathlib import Path

from .agent_request import checked_json
from .mooc_plan import _text
from .mooc_manim import write_json
from .gateway import GatewayError


PROGRAM_REPAIR_SCHEMA = {
    'type':'object','required':['replacements'],'additionalProperties':False,
    'properties':{'replacements':{'type':'array','minItems':1,'items':{
        'type':'object','required':['before','after'],'additionalProperties':False,
        'properties':{'before':{'type':'string','minLength':1},'after':{'type':'string'}}}}}
}


PORTABLE_RUNTIME = r'''"""Portable timing/object tracking; all teaching graphics are in teaching_scene.py."""
import json
from pathlib import Path
from manim import Scene, config

BASE = Path(__file__).parent

class CourseScene(Scene):
    def setup(self):
        self.spec=json.loads((BASE/'scene.json').read_text())
        self.timing=json.loads((BASE/'timing.json').read_text())
        self.theme=json.loads((BASE/'theme.json').read_text())
        self.camera.background_color=self.theme.get('background','#F9FAFC')
        self.objects={};self.actual_events=[];self.executed=[]

    def asset(self, name):
        value=Path(self.spec.get('assets',{}).get(name,''))
        path=(BASE/value).resolve()
        if not path.is_relative_to(BASE.resolve()) or not path.is_file():
            raise ValueError('Unknown local teaching asset: '+name)
        return str(path)

    def register(self, identifier, mobject):
        if identifier in self.objects:raise ValueError('Duplicate visual object: '+identifier)
        self.objects[identifier]=mobject
        return mobject

    def replace_registered(self, identifier, mobject):
        if identifier not in self.objects:raise ValueError('Unknown visual object: '+identifier)
        self.objects[identifier]=mobject
        return mobject

    def object_state(self):
        result={}
        for key,m in self.objects.items():
            center=m.get_center()
            result[key]={'center':[float(x) for x in center],'width':float(m.width),'height':float(m.height),
                         'text':str(getattr(m,'text',getattr(m,'tex_string',''))),
                         'color':str(m.get_color()),'inScene':any(m is x or m in x.get_family() for x in self.mobjects)}
        return result

    def play_action(self, identifier, *animations, run_time=None):
        event=next((e for e in self.timing['steps'] if e['id']==identifier),None)
        if event is None or identifier in self.executed:raise ValueError('Unknown or repeated action: '+identifier)
        if float(self.time)>event['start']+1/30+.001:raise ValueError('Action started after its actual speech cue: '+identifier)
        if event['start']>float(self.time):self.wait(event['start']-float(self.time))
        available=event['end']-event['start']
        duration=float(run_time if run_time is not None else min(1.2,available*.6))
        if not 0<duration<=available:raise ValueError('Action duration exceeds its speech interval: '+identifier)
        record={'id':identifier,'actualStart':float(self.time),'before':self.object_state()}
        self.play(*animations,run_time=duration)
        record.update(actualEnd=float(self.time),after=self.object_state())
        self.actual_events.append(record);self.executed.append(identifier)

    def finish_course_scene(self):
        required=[e['id'] for e in self.timing['steps']]
        if self.executed!=required:raise ValueError('Not every storyboard action executed in order')
        missing={o['id'] for o in self.spec['objects']}-self.objects.keys()
        if missing:raise ValueError('Required visual objects were never created: '+','.join(sorted(missing)))
        total=float(self.timing['duration'])
        if float(self.time)>total+1/30+.001:raise ValueError('Scene exceeds actual speech duration')
        if total>float(self.time):self.wait(total-float(self.time))
        (BASE/'rendered-timing.json').write_text(json.dumps({'duration':float(self.time),
            'events':self.actual_events,'finalObjects':self.object_state()},ensure_ascii=False,indent=2))
'''


def validate_program(program):
    program=_text(program,150000,'完整 Manim Python 程序')
    try:tree=ast.parse(program)
    except SyntaxError as error:
        raise ValueError(f'Manim Python 程序第 {error.lineno} 行语法错误：{error.msg}；实际原句：{(error.text or "").strip()}')from error
    classes=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='TeachingScene']
    if len(classes)!=1 or not any(isinstance(b,ast.Name) and b.id=='CourseScene' for b in classes[0].bases):
        raise ValueError('Manim 程序必须提供继承 CourseScene 的 TeachingScene。')
    forbidden={'os','sys','socket','subprocess','requests','urllib','ctypes','importlib','builtins','pathlib','io'}
    for node in ast.walk(tree):
        modules=([a.name.split('.')[0] for a in node.names] if isinstance(node,ast.Import)
                 else [node.module.split('.')[0]] if isinstance(node,ast.ImportFrom) and node.module else [])
        if set(modules)&forbidden:raise ValueError('教学动画程序不能导入系统、网络或进程管理模块。')
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in {'eval','exec','compile','__import__','open'}:
            raise ValueError('教学动画程序不能执行动态系统代码或任意文件操作。')
        if isinstance(node,ast.Attribute) and node.attr in {'write_text','write_bytes','unlink','rmdir','mkdir','rename','kill','killpg','system','popen','execv','execve'}:
            raise ValueError('教学动画程序不能修改运行文件、检查记录或系统进程。')
    try:compile(tree,'<storyboard-generated-manim>','exec')
    except SyntaxError as error:raise ValueError(f'Manim Python 程序第 {error.lineno} 行无法编译：{error.msg}')from error
    return program


def capture_render_artifact_versions(result):
    paths=[Path(result[name])for name in ('source','runtimeSource','scene','timing','renderedTiming','video','keyframe')]
    normalization=result.get('frameRateNormalization')
    if normalization:
        paths.extend(Path(normalization[name])for name in ('nativeVideo','log','record'))
    folder=Path(result['source']).parent;paths.append(folder/'theme.json')
    paths.extend(Path(frame['image'])for frame in result['frames'])
    if result.get('review'):paths.append(Path(result['review']))
    scene=json.loads(Path(result['scene']).read_text())
    paths.extend(folder/value for value in scene.get('assets',{}).values())
    if any(not path.is_file()or not path.stat().st_size for path in paths):
        raise RuntimeError('实际动画的程序、输入、媒体、画面或素材文件缺失。')
    return {str(path.resolve()):{'bytes':path.stat().st_size,'modifiedNs':path.stat().st_mtime_ns}for path in paths}


def render_checkpoint_matches(result,scene):
    try:
        versions=result.get('artifactVersions')
        if not versions:return False
        for name,version in versions.items():
            path=Path(name)
            if not path.is_file()or version!={'bytes':path.stat().st_size,'modifiedNs':path.stat().st_mtime_ns}:return False
        if Path(result['source']).read_text()!=scene['program']:return False
        if json.loads(Path(result['scene']).read_text())!=scene:return False
        return True
    except (OSError,ValueError,KeyError,TypeError):return False


def validate_program_scene(value):
    if not isinstance(value,dict):raise ValueError('动画程序与分镜必须为结构化对象。')
    objects=value.get('objects',[]);steps=value.get('steps',[])
    if not isinstance(objects,list) or not objects or any(not isinstance(o,dict) or not o.get('id') for o in objects):
        raise ValueError('动画必须提供可定位的实际视觉对象。')
    if len({o['id'] for o in objects})!=len(objects):raise ValueError('视觉对象编号重复。')
    if not isinstance(steps,list) or not steps or any(not isinstance(s,dict) or not s.get('id') for s in steps):
        raise ValueError('动画必须包含实际教学动作。')
    if len({s['id'] for s in steps})!=len(steps):raise ValueError('动画动作编号重复。')
    clean=[]
    for step in steps:
        if not set(step.get('objectIds',[]))<={o['id'] for o in objects}:
            raise ValueError('动画动作引用了不存在的视觉对象。')
        clean.append({**copy.deepcopy(step),'cue':_text(step.get('cue'),800,'实际旁白定位词句')})
    return {'schemaVersion':2,'sceneId':_text(value.get('sceneId'),200,'场景编号'),
            'title':_text(value.get('title'),300,'动画标题'),'program':validate_program(value.get('program')),
            'objects':copy.deepcopy(objects),'steps':clean,'assets':copy.deepcopy(value.get('assets',{})),
            'claims':copy.deepcopy(value.get('claims',[])),'sourceRefs':copy.deepcopy(value.get('sourceRefs',[]))}


def generate_program(page, context, gateway, directory, feedback=None):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    def validate(value):
        scene={'schemaVersion':2,'sceneId':page['unitId'],'title':page['title'],
            'program':value.get('program') if isinstance(value,dict) else None,'objects':page['visualObjects'],
            'steps':[{'id':a['id'],'cue':a['triggerText'],'sentenceId':a['sentenceId'],
                      'objectIds':a['objectIds'],'operation':a['operation'],'before':a['before'],'after':a['after']}
                     for a in page['actions']], 'claims':page['claims'],'sourceRefs':page['sourceIds'],
            'assets':value.get('assets',{}) if isinstance(value,dict) else {}}
        return validate_program_scene(scene)
    return checked_json(authoring_gateway(gateway),
        'Generate a NEW, complete pedagogical Manim program for this exact storyboard, not a selection from fixed scene templates. '
        'Return JSON {"program":"complete Python source", "assets":{}}. '
        'Use the installed Manim Community API with Cairo. Import from manim and from teaching_runtime import CourseScene. '
        'Provide class TeachingScene(CourseScene) and construct(). Use any suitable Manim geometric, graph, algebra, '
        'diagram or process representation that actually explains this teaching unit. '
        'Every specified visual object must be created and registered with self.register(object_id,mobject). '
        'Execute ALL specified actions in order through self.play_action(action_id,*animations,run_time=...). '
        'Timing is injected from real speech; do not invent fixed absolute seconds or use self.play for teaching actions. '
        'Static background objects can use self.add. End with self.finish_course_scene(). '
        'Use self.replace_registered(id,new_object) when replacing a logical object. '
        'Use self.theme for consistent fonts, background and colors. Preserve the storyboard claims, assumptions, '
        'symbols, units, source values, before/after states and reserved presenter/subtitle regions. '
        'Actually draw the promised diagrams; prose describing a diagram is not a substitute. '
        'Do not omit unsupported requests or replace dynamic teaching with static slides. '
        'Do not import OS/network/process modules, read arbitrary files or modify inspection records. '
        'Source will be compiled, executed, rendered, visually inspected and revised; successful rendering alone is insufficient.\n'
        +json.dumps({'wholeCourseContext':{k:v for k,v in context.items() if k!='sources'},
            'currentTeachingUnit':page,'runtimeAPI':PORTABLE_RUNTIME,'specificRepairFeedback':feedback},ensure_ascii=False),
        validate,directory/'generation-requests',local_repair=True,max_output_tokens=8000)


def normalize_actual_render_rate(video,folder,probe,env):
    """Preserve native rendering and correct its fractional concatenation time base."""
    from .mooc_acceptance import inspect_media
    stream=next((s for s in probe['streams']if s['codec_type']=='video'),{})
    if (stream.get('width'),stream.get('height'))!=(1920,1080):
        raise RuntimeError('实际动画不是 1080p。')
    if stream.get('avg_frame_rate')=='30/1':return probe,None
    ffmpeg=os.environ.get('SMARTCOURSE_FFMPEG')or shutil.which('ffmpeg')
    if not ffmpeg:raise RuntimeError('缺少实际动画恒定帧率转换工具。')
    conversion=Path(folder)/'frame-rate-normalization'
    conversion.mkdir(exist_ok=True)
    conversion=conversion/f'attempt-{len(list(conversion.glob("attempt-*")))+1:03d}'
    conversion.mkdir()
    converted=conversion/'constant-30fps.mp4';log_path=conversion/'ffmpeg.log'
    conversion_env=env.copy()
    for name in ('PATH','LD_LIBRARY_PATH'):
        if name in os.environ:conversion_env[name]=os.environ[name]
        else:conversion_env.pop(name,None)
    with log_path.open('wb')as log:
        subprocess.run([ffmpeg,'-y','-i',str(video),'-an','-vf','fps=30',
            '-c:v','libx264','-crf','0','-preset','fast','-pix_fmt','yuv420p',
            '-vsync','cfr','-video_track_timescale','15360',
            '-movflags','+faststart',str(converted)],stdout=log,stderr=log,
            check=True,timeout=3600,env=conversion_env)
    normalized_probe=inspect_media(converted)
    output_stream=next((s for s in normalized_probe['streams']if s['codec_type']=='video'),{})
    if ((output_stream.get('width'),output_stream.get('height'))!=(1920,1080)
            or output_stream.get('avg_frame_rate')!='30/1'
            or abs(normalized_probe['durationSeconds']-probe['durationSeconds'])>1/30+.001):
        raise RuntimeError('实际动画恒定帧率转换后尺寸、帧率或时长不符合原要求。')
    native=conversion/'native-render.mp4';Path(video).rename(native);converted.rename(video)
    normalized_probe['path']=str(video)
    record={'method':'actual_lossless_h264_constant_30fps_preserving_native_movie',
        'nativeVideo':str(native),'log':str(log_path),'before':probe,'after':normalized_probe,
        'record':str(conversion/'conversion.json')}
    write_json(conversion/'conversion.json',record)
    return normalized_probe,record


def render_program_scene(scene, folder, timing, theme, python):
    scene=validate_program_scene(scene);folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=True)
    write_json(folder/'scene.json',scene);write_json(folder/'timing.json',timing);write_json(folder/'theme.json',theme)
    (folder/'teaching_scene.py').write_text(scene['program']);(folder/'teaching_runtime.py').write_text(PORTABLE_RUNTIME)
    env=os.environ.copy()
    for name in ['TMPDIR','TMP','TEMP']:env[name]=str(folder/'tmp')
    env.update(XDG_CACHE_HOME=str(folder/'cache'),MPLCONFIGDIR=str(folder/'cache/matplotlib'),CUDA_VISIBLE_DEVICES='')
    for name,subdir in [('TEXMFVAR','texmf-var'),('TEXMFCONFIG','texmf-config'),('TEXMFCACHE','texmf-cache'),
                        ('TEXMFHOME','texmf-user'),('TEXMFOUTPUT','tex-output')]:
        path=folder/'cache'/subdir;path.mkdir(parents=True,exist_ok=True);env[name]=str(path)
    root=Path(os.environ['SMARTCOURSE_ROOT'])
    env['PATH']=str(root/'software/dvisvgm/usr/bin')+':'+str(Path(python).parent)+':'+env.get('PATH','')
    env['LD_LIBRARY_PATH']=str(root/'software/dvisvgm/usr/lib/x86_64-linux-gnu')+':'+str(Path(python).parent.parent/'lib')+':'+env.get('LD_LIBRARY_PATH','')
    tex_dist=root/'software/texlive/usr/share/texlive/texmf-dist'
    if tex_dist.is_dir():
        infra=root/'software/texlive/infra-2026'
        env.update(TEXMFROOT=str(infra if (infra/'tlpkg').is_dir() else tex_dist.parent),TEXMFDIST=str(tex_dist),TEXMFMAIN=str(tex_dist),
            TEXMF='{'+','.join(str(folder/'cache'/name) for name in ('texmf-config','texmf-var','texmf-user'))+','+str(tex_dist)+','+str(tex_dist.parents[1]/'texmf')+'}',
            TEXMFDBS='{'+str(tex_dist)+','+str(tex_dist.parents[1]/'texmf')+'}',TEXMFCNF=str(Path(python).parent.parent/'share/texmf-dist/web2c'))
        env['PERL5LIB']=str(infra/'tlpkg')+':'+str(tex_dist/'scripts/texlive')
        env['TEXFORMATS']=str(root/'software/texlive/formats')+'//:'
        formats=folder/'cache/texmf-config/web2c/fmtutil.cnf';formats.parent.mkdir(parents=True,exist_ok=True)
        formats.write_bytes((Path(python).parent.parent/'share/texmf-dist/web2c/fmtutil.cnf').read_bytes())
    for path in [folder/'tmp',folder/'cache/matplotlib']:path.mkdir(parents=True,exist_ok=True)
    from .runtime_fonts import configure_fonts,asset_environment
    font_paths=configure_fonts(env,folder);env=asset_environment(env)
    wrapper=os.environ.get('SMARTCOURSE_NATIVE_PPT_PYTHON',python)
    command=[wrapper,'-B','-m','app.execution_workspace','--workspace',str(folder)]
    for path in [root/'envs',root/'software',root/'source/backend/smartcourse',*font_paths]:
        command.extend(['--read-path',str(path)])
    command.extend(['--',str(python),'-B','-m','manim',str(folder/'teaching_scene.py'),'TeachingScene',
        '--renderer','cairo','--disable_caching','--media_dir',str(folder/'media'),'-r','1920,1080','--fps','30'])
    with (folder/'render.log').open('ab') as log:
        result=subprocess.run(command,cwd=folder,env=env,stdout=log,stderr=log,timeout=3600)
    if result.returncode:raise RuntimeError('新分镜 Manim 程序渲染失败，必须根据实际 render.log 修订。')
    candidates=list((folder/'media/videos').rglob('TeachingScene.mp4'))
    if len(candidates)!=1 or not (folder/'rendered-timing.json').is_file():
        raise RuntimeError('实际动画或动作执行记录缺失。')
    from .mooc_acceptance import inspect_media
    video=candidates[0]
    if not video.resolve().is_relative_to(folder):raise RuntimeError('动画文件不属于当前生成工作目录。')
    probe=inspect_media(video)
    probe,normalization=normalize_actual_render_rate(video,folder,probe,env)
    stream=next((s for s in probe['streams'] if s['codec_type']=='video'),{})
    if stream.get('width')!=1920 or stream.get('height')!=1080 or stream.get('avg_frame_rate')!='30/1':
        raise RuntimeError('实际动画不是 1080p、30fps。')
    if abs(probe['durationSeconds']-timing['duration'])>.05:
        raise RuntimeError('实际动画时长与真实语音时间安排不一致。')
    ffmpeg=os.environ.get('SMARTCOURSE_FFMPEG') or shutil.which('ffmpeg')
    if not ffmpeg:raise RuntimeError('缺少实际动画画面提取工具。')
    times={0,max(0,timing['duration']-.1)}
    executed=json.loads((folder/'rendered-timing.json').read_text())
    for event in executed['events']:
        a,b=event['actualStart'],event['actualEnd']
        times.update([max(0,a-.05),a,a+(b-a)*.25,a+(b-a)*.5,a+(b-a)*.75,min(timing['duration']-.05,b+.05)])
    frames=[]
    for number,second in enumerate(sorted(times),1):
        image=folder/f'frame-{number:03d}.png'
        subprocess.run([ffmpeg,'-y','-v','error','-ss',str(second),'-i',str(video),'-frames:v','1','-update','1',str(image)],
                       check=True,capture_output=True,timeout=30)
        frames.append({'time':second,'image':str(image)})
    keyframe=folder/'keyframe.png';shutil.copy2(frames[-1]['image'],keyframe)
    record={'status':'rendered','schemaVersion':2,'video':str(video),'keyframe':str(keyframe),
        'source':str(folder/'teaching_scene.py'),'runtimeSource':str(folder/'teaching_runtime.py'),
        'scene':str(folder/'scene.json'),'timing':str(folder/'timing.json'),
        'renderedTiming':str(folder/'rendered-timing.json'),'frames':frames,
        'durationSeconds':probe['durationSeconds'],'timingSource':timing['source'],
        'visualAcceptance':'pending','finalVideoSyncAcceptance':'not_measured'}
    if normalization:record['frameRateNormalization']=normalization
    record['artifactVersions']=capture_render_artifact_versions(record)
    write_json(folder/'result.json',record)
    return record


def restore_recorded_program_edit(prompt,options,validate,gateway,directory):
    """Restore an exact successful request and its genuine recorded model response."""
    if options.get('image_paths'):return None
    header=('Return compact JSON with no pretty-print indentation or extra whitespace OUTSIDE string values. '
            'Preserve ALL fields, items, teaching content, and every space or line break INSIDE string values, '
            'especially Python source code. Do not shorten the requested content.\n')
    expected_options={**options,'image_paths':[]}
    runs=Path(directory)/'localized-repair-requests/runs'
    if not runs.is_dir():return None
    for run in sorted(runs.glob('run-*'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
        try:
            saved=json.loads((run/'input.json').read_text())
            if saved['prompt']not in{prompt,header+prompt}or saved['options']!=expected_options:continue
            validation=json.loads((run/'validation.json').read_text())
            if validation.get('passed')is not True or validation.get('model')!=gateway.settings.gateway_model:continue
            attempt=validation['attempts']
            candidate_path=run/f'attempt-{attempt}-candidate.json'
            response_path=run/f'attempt-{attempt}/attempt-1.json'
            response=json.loads(response_path.read_text());candidate=json.loads(candidate_path.read_text())
            if response.get('model')!=gateway.settings.gateway_model or json.loads(response['rawText'])!=candidate:continue
            result=validate(copy.deepcopy(candidate))
            actual_after=Path(directory)/'after-repair.json'
            if actual_after.is_file()and json.loads(actual_after.read_text())!=result:continue
            return candidate,candidate_path
        except(OSError,ValueError,KeyError,TypeError):continue
    return None


def revise_program(scene, page, context, feedback, gateway, directory):
    """Local program edits preserve the complete teaching specification."""
    def validate(value):
        edits=value.get('replacements') if isinstance(value,dict) else None
        if not isinstance(edits,list) or not edits:raise ValueError('动画修订必须定位到实际代码。')
        program=scene['program']
        for edit in edits:
            before=edit.get('before');after=edit.get('after')
            if not isinstance(before,str) or not before or not isinstance(after,str) or program.count(before)!=1:
                raise ValueError('动画修订的原代码必须唯一且实际存在。')
            program=program.replace(before,after,1)
        revised=copy.deepcopy(scene);revised['program']=validate_program(program)
        return validate_program_scene(revised)
    prompt=(
        'Repair the specific defects in this ACTUAL generated Manim program. '
        'Return JSON {"replacements":[{"before":"exact unique original code", "after":"corrected code"}]}. '
        'Change only the code needed to address the runtime or actual rendered-image review. '
        'Preserve ALL teaching claims, object IDs, actions, source values, source assumptions and complete narration. '
        'Never remove an object, teaching action, inspection call or failure condition to make the program pass. '
        'Do not replace the requested animation with a fixed template or static slide. '
        'Use the current CourseScene API and installed Manim APIs. End with finish_course_scene(). '
        'The revised code will be compiled, actually rendered and independently reviewed again.\n'
        +json.dumps({'originalScene':scene,'teachingUnit':page,'courseAgreements':context.get('visualTheme'),
                    'specificFeedback':feedback},ensure_ascii=False))
    options={'max_output_tokens':7000,
             'image_paths':[Path(p)for p in feedback.get('actualImages',[])]if isinstance(feedback,dict)else[]}
    constrained_options={**options,'response_schema':PROGRAM_REPAIR_SCHEMA}
    for recorded_options in (constrained_options,options):
        restored=restore_recorded_program_edit(prompt,recorded_options,validate,gateway,directory)
        if restored:
            candidate,source=restored
            return checked_json(authoring_gateway(gateway),prompt,validate,Path(directory)/'localized-repair-requests',
                                initial_value=candidate,initial_source=str(source),**recorded_options)
    return checked_json(authoring_gateway(gateway),prompt,validate,Path(directory)/'localized-repair-requests',**constrained_options)


def produce_reviewed_animation(page, context, gateway, directory, timing, python, teaching_context, initial_scene=None):
    from .mooc_review import inspect_animation_frames
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    request={'page':page,'courseContext':context,'initialScene':initial_scene}
    request_path=directory/'program-input.json';initial_path=directory/'initial-scene.json'
    if request_path.is_file() and initial_path.is_file() and json.loads(request_path.read_text())==request:
        scene=validate_program_scene(json.loads(initial_path.read_text()))
    else:
        scene=validate_program_scene(initial_scene) if initial_scene else generate_program(page,context,gateway,directory/'initial-program')
        write_json(request_path,request);write_json(initial_path,scene)
    history=[];feedback=None
    for attempt in range(5):
        version=directory/f'version-{attempt+1:02d}';version.mkdir(exist_ok=True)
        try:
            expected={'scene':scene,'timing':timing,'theme':context['visualTheme'],'runtime':PORTABLE_RUNTIME}
            saved_path=version/'result.json';saved=json.loads(saved_path.read_text()) if saved_path.is_file() else {}
            video=Path(saved.get('video',''))
            same_video=video.is_file() and saved.get('videoVersion')=={'bytes':video.stat().st_size,'modifiedNs':video.stat().st_mtime_ns}
            same_sources=(version/'teaching_scene.py').is_file() and (version/'teaching_scene.py').read_text()==scene['program']
            if saved.get('renderInput')==expected and same_video and same_sources and render_checkpoint_matches(saved,scene):
                result=saved
            else:
                result=render_program_scene(scene,version,timing,context['visualTheme'],python)
                video=Path(result['video']);result.update(renderInput=expected,
                    videoVersion={'bytes':video.stat().st_size,'modifiedNs':video.stat().st_mtime_ns})
                write_json(saved_path,result)
            review_directory=directory/'independent-reviews'/f'version-{attempt+1:02d}'
            review=inspect_animation_frames(scene,result,teaching_context,gateway,review_directory)
            if not review['issues']:
                result.update(visualAcceptance='reviewed_actual_frames',review=str(review_directory/'visual-review.json'))
                result['artifactVersions']=capture_render_artifact_versions(result)
                write_json(version/'result.json',result)
                write_json(directory/'accepted-render.json',{'result':result,'scene':scene,
                    'repairHistory':history,'courseAcceptance':'pending_final_media_and_human_review'})
                return scene,result,history
            feedback={'type':'actual_rendered_visual_issues','issues':review['issues']}
        except GatewayError:raise
        except (RuntimeError,subprocess.CalledProcessError,subprocess.TimeoutExpired) as error:
            log=(version/'render.log').read_text(errors='replace') if (version/'render.log').is_file() else str(error)
            feedback={'type':'actual_compile_or_render_failure','message':str(error),'actualLog':log[-10000:]}
        history.append({'attempt':attempt+1,'feedback':feedback,'versionDirectory':str(version)})
        write_json(directory/'repair-history.json',history)
        if attempt==4:break
        before=copy.deepcopy(scene)
        scene=revise_program(scene,page,context,feedback,gateway,version)
        write_json(version/'before-repair.json',before);write_json(version/'after-repair.json',scene)
    raise RuntimeError('教学动画经过自动修订仍未通过实际画面检查，课程不能继续作为通过状态。')
