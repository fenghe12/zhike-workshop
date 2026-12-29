"""Collect explicit current-Codex/official-converter sources without legacy invented files."""
from pathlib import Path
import ast,json,os
from .mooc_manim import write_json
from .selected_media import selected_speech_paths
from .config import configured_persistent_storage_root
def explicit_native_source_files(root,code,workflow):
    from .mooc_delivery import native_ppt_workspace_files,delivery_audit_copies
    root=Path(root).resolve();persistent=configured_persistent_storage_root();files={};path_map={}
    if workflow.get('styleDisposition')=='superseded_style':raise ValueError('Current PPT style is superseded; new template background binding is pending.')
    if workflow.get('workflow') not in {'current-codex-official-converter','builtin-imagegen-original-template-assembly'}:
        raise ValueError('Unknown explicitly declared PPT workflow.')
    def add(name,path):
        path=Path(path).resolve()
        if not path.is_relative_to(persistent) or not path.is_file() or not path.stat().st_size:
            raise ValueError('Actual declared source is missing or outside persistent storage: '+str(path))
        if Path(name).is_absolute() or '..'in Path(name).parts:raise ValueError('Invalid actual source archive name.')
        previous=files.get(name)
        if previous is not None and previous!=path:raise ValueError('Actual source archive name collision: '+name)
        files[name]=path;path_map[str(path)]=name
    for name in ('joint-plan.json','narrative.json','viewport-bindings.json','whole-lecture-spoken-source.json','actual-whole-text-binding.json','actual-ppt-workflow.json'):
        path=root/'s1/mooc'/name
        if path.is_file():add('sources/s1/mooc/'+name,path)
    joint_path=root/'s1/mooc/joint-plan.json'
    if not joint_path.is_file():raise ValueError('Final source export requires the actual canonical joint annotations.')
    joint=json.loads(joint_path.read_text())
    workspace=Path(workflow['workspace']).resolve()
    if workflow['workflow']=='builtin-imagegen-original-template-assembly':
        if workflow.get('actualImageBackend')!='built-in image_gen' or workflow.get('nativeEditableBodyTextClaimed')is not False:
            raise ValueError('The explicitly selected image route has incomplete real provider/editability declarations.')
        selected_images=workflow.get('actualSelectedImages',[])
        if len(selected_images)!=len(joint['pages']):
            raise ValueError('The selected original image sources do not cover every real teaching page.')
        for number,path in enumerate(selected_images,1):
            add(f'sources/native-ppt/selected-images/{number:02d}-'+Path(path).name,path)
        allowed={'.png','.jpg','.jpeg','.json','.txt','.md','.pptx','.py'}
        if not workspace.is_relative_to(persistent)or not workspace.is_dir():
            raise ValueError('The actual selected image-source workspace is outside persistent storage.')
        for path in sorted(workspace.rglob('*')):
            if path.is_file()and path.suffix.lower()in allowed and not any(part in {'cache','tmp','office-profile','__pycache__'}for part in path.relative_to(workspace).parts):
                add('sources/native-ppt/workspace/'+str(path.relative_to(workspace)),path)
    else:
        for path in native_ppt_workspace_files(persistent,workspace):
            add('sources/native-ppt/workspace/'+str(path.relative_to(workspace)),path)
    add('sources/native-ppt/actual-source-provenance.json',workflow['sourceProvenance'])
    for i,path in enumerate(workflow['actualIndependentReviews'],1):add(f'sources/native-ppt/reviews/{i:02d}-'+Path(path).name,path)
    for i,path in enumerate(workflow.get('actualExecutionSources',[]),1):add(f'sources/native-ppt/execution/{i:02d}-'+Path(path).name,path)
    add('sources/s3/'+code+'/narration_structure.json',root/'s3'/code/'narration_structure.json')
    speech=selected_speech_paths(root,code)
    for name in ('selection','audio','timeline','words','subtitles'):add('sources/speech/'+speech[name].name,speech[name])
    for page in json.loads(speech['timeline'].read_text())['pages']:
        audio=Path(page['wav_path']);add('sources/speech/segments/'+audio.name,audio)
        add('sources/speech/segments/'+audio.with_suffix('.words.json').name,audio.with_suffix('.words.json'))
        avatar=root/'runtime'/code/'s4_output/avatars'/f"page_{int(page['page_id']):03d}.mp4"
        add('sources/avatars/'+avatar.name,avatar)
    for path in (root/'references').glob('*'):
        if path.is_file():add('sources/references/'+path.name,path)
    mixed_path=root/'s5'/code/'mooc-manim/mixed-course.json';add('sources/composition/mixed-course.json',mixed_path)
    mixed=json.loads(mixed_path.read_text());mathematics=[]
    for page in mixed['pages']:
        pid=int(page['page']);add(f'sources/composition/page-{pid:03d}/actual-word-alignment.json',page['alignment'])
        if page['kind']!='manim':continue
        render=page['render'];unit=page.get('unitId')or f'page-{pid:03d}';prefix='sources/math/'+unit+'/'
        required=('source','input','timing','renderedTiming','video','keyframe','review')
        if any(not render.get(k)for k in required):raise ValueError('Actual mathematical source record is incomplete: '+unit)
        source=Path(render['source']);assets=[]
        for key in required:
            path=Path(render[key]);name=key+'/'+path.name;add(prefix+name,path);assets.append({'role':key,'originalPath':str(path),'archivePath':prefix+name})
        for index,path in enumerate(render.get('actualIndependentDecisionChain',[]),1):
            add(prefix+f'independent-decisions/{index:02d}-'+Path(path).name,path)
        if render.get('originalApprovedMathResult'):
            original_path=Path(render['originalApprovedMathResult'])
            add(prefix+'retained-math-dependency/result.json',original_path)
            original_result=json.loads(original_path.read_text())
            for key in ('source','input','timing'):
                source_path=Path(original_result[key])
                add(prefix+'retained-math-dependency/'+key+'/'+source_path.name,source_path)
            for key in ('actualPixelData',):
                if original_result.get(key):
                    source_path=Path(original_result[key])
                    add(prefix+'retained-math-dependency/data/'+source_path.name,source_path)
        data=json.loads(Path(render['input']).read_text())
        if render.get('actualInputSchema')=='parameterized-current-codex-math-v1':
            background=data['actualBackground']
        else:
            background=data['background']
        add(prefix+'assets/background/'+Path(background).name,background)
        if render.get('frameManifest'):add(prefix+'frames/'+Path(render['frameManifest']).name,render['frameManifest'])
        for i,frame in enumerate(render['frames'],1):
            if 'path'in frame:path=frame['path']
            elif 'image'in frame:path=frame['image']
            elif render.get('actualInputSchema')=='parameterized-current-codex-math-v1'and 'actualImagePath'in frame:
                path=frame['actualImagePath']
            else:raise ValueError('Actual mathematical frame has no declared image path.')
            add(prefix+f'frames/{i:03d}-'+Path(path).name,path)
        classes=[n.name for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef)]
        mathematics.append({'unitId':unit,'actualSource':str(source),'actualDefinedClasses':classes,'actualFiles':assets,
            'sceneSchema':'Original actual parameterized mathematical source/input/timing; no synthetic teaching_runtime or scene file.'})
    for path in (root/'mooc-checks').rglob('*.json'):
        if any(x in {'model-requests','generation-requests','localized-repair-requests','cache','tmp'}for x in path.relative_to(root).parts):continue
        add('sources/'+str(path.relative_to(root)),path)
    for index,path in enumerate(workflow.get('actualAdditionalInspectionSources',[]),1):
        add(f'sources/actual-inspections/{index:02d}-'+Path(path).name,path)
    for pattern in ('s1/mooc/independent-joint-review/accepted-*.json',
                    's1/mooc/joint-outline-review/accepted-*.json'):
        for path in root.glob(pattern):
            add('sources/'+str(path.relative_to(root)),path)
    catalog=[]
    for unit in joint['sourceMaterials']:
        catalog.append({k:unit.get(k)for k in('id','sourceId','title','url','page','paragraph','figures','tables','locationCatalog')})
        if unit.get('locationCatalog'):add('source-locations/'+Path(unit['locationCatalog']).name,unit['locationCatalog'])
        if unit.get('path'):
            add('source-materials/original-documents/'+Path(unit['path']).name,unit['path'])
    directory=root/'delivery'/code;directory.mkdir(parents=True,exist_ok=True)
    catalog_path=directory/'source-catalog.json';write_json(catalog_path,{'materials':catalog,'actualDeclaredOriginalDocumentsEmbedded':True})
    add('source-catalog.json',catalog_path)
    runtime=directory/'rendering-environment.json'
    write_json(runtime,{'nativePptWorkflow':workflow,'renderer':'actual selected Manim mathematical Python source',
      'width':1920,'height':1080,'fps':30,'actualMathematicalSources':mathematics,'originalPathToArchivePath':path_map,
      'reproduction':'Use retained actual source classes and original input/timing. Resolve each original asset/audio path through this archive mapping in a new persistent directory before rendering. Retain actual global PCM frame allocation.',
      'schoolInterpreter':os.environ.get('SMARTCOURSE_MANIM_PYTHON'),'persistentTemporaryAndCacheDirectoryMandatory':True,
      'original9BAgentLoopCompletionClaimed':False,'humanAcceptanceChanged':False})
    add('rendering-environment.json',runtime)
    return delivery_audit_copies(sorted(files.items()),root,code,joint)
