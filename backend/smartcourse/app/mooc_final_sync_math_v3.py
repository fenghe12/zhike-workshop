"""Retain real source slide parts and import explicitly chosen actual page images."""
from pathlib import Path
import copy
import json
import posixpath
import shutil
import zipfile
from lxml import etree as E

from .mooc_media import _stamp
from .mooc_manim import write_json
from .mooc_qualified_revision_assets import _copy,_bound,_read,_existing_stage,qualified_component_revision_plan,_qpath

REL='http://schemas.openxmlformats.org/package/2006/relationships'
DRAW='http://schemas.openxmlformats.org/drawingml/2006/main'
DOCREL='http://schemas.openxmlformats.org/officeDocument/2006/relationships'

def _slide_parts(pptx):
    with zipfile.ZipFile(pptx)as z:
        parts={n:z.read(n)for n in z.namelist()};relations=E.fromstring(parts['ppt/_rels/presentation.xml.rels'])
        targets={r.get('Id'):r.get('Target')for r in relations}
        ns={'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}
        raw_targets=[targets[n.get('{'+DOCREL+'}id')]for n in E.fromstring(parts['ppt/presentation.xml']).findall('p:sldIdLst/p:sldId',ns)]
        slides=[target.lstrip('/')if target.startswith('/')else posixpath.normpath('ppt/'+target)for target in raw_targets]
        return parts,slides

def _relations_part(slide):return posixpath.join(posixpath.dirname(slide),'_rels',posixpath.basename(slide)+'.rels')

def _import_slide(parts,target_slide,source_parts,source_slide,page,operation_id):
    source_rels=E.fromstring(source_parts[_relations_part(source_slide)])
    target_rels=E.fromstring(parts[_relations_part(target_slide)])
    before_targets={r.get('Type'):r.get('Target')for r in target_rels if r.get('Type').endswith(('/notesSlide','/slideLayout'))}
    copied=[]
    for index,relation in enumerate(source_rels,1):
        kind=relation.get('Type')
        if kind.endswith(('/notesSlide','/slideLayout')):
            if kind not in before_targets:raise ValueError('The actual current PPT lacks the required original page layout/notes relationship.')
            relation.set('Target',before_targets[kind]);continue
        if not kind.endswith('/image')or relation.get('TargetMode')=='External':
            raise ValueError('This explicit source page contains an unsupported non-image relationship; retain the failed input.')
        original_target=relation.get('Target')
        original=original_target.lstrip('/')if original_target.startswith('/')else posixpath.normpath(posixpath.join(posixpath.dirname(source_slide),original_target))
        if original not in source_parts:raise ValueError('The actual source PPT picture is absent.')
        extension=Path(original).suffix.lower();name=f'ppt/media/qualified-{operation_id}-page-{page:03d}-asset-{index:03d}{extension}'
        if name in parts and parts[name]!=source_parts[original]:raise ValueError('An existing explicit current PPT image differs; do not overwrite it.')
        parts[name]=source_parts[original];relation.set('Target',posixpath.relpath(name,posixpath.dirname(target_slide)))
        copied.append({'actualOriginalPart':original,'actualCurrentPart':name,'directOriginalBytesEqual':True})
    parts[target_slide]=source_parts[source_slide]
    parts[_relations_part(target_slide)]=E.tostring(source_rels,encoding='UTF-8',xml_declaration=True,standalone=True)
    return copied

def _replace_viewport(parts,slide,unit,keyframe,operation_id):
    xml=E.fromstring(parts[slide]);ns={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':DRAW}
    images=[]
    for picture in xml.findall('.//p:pic',ns):
        properties=picture.find('p:nvPicPr/p:cNvPr',ns)
        if properties is not None and properties.get('name')=='MANIM_VIEWPORT_'+unit:
            images.append(picture.find('p:blipFill/a:blip',ns))
    if len(images)!=1:raise ValueError('The actual named mathematical PPT viewport is not unique.')
    relation_id=images[0].get('{'+DOCREL+'}embed');rels=E.fromstring(parts[_relations_part(slide)])
    matches=[r for r in rels if r.get('Id')==relation_id and r.get('Type').endswith('/image')]
    if len(matches)!=1:raise ValueError('The actual mathematical viewport picture relationship is absent.')
    name=f'ppt/media/qualified-{operation_id}-{unit}-actual-keyframe.png'
    parts[name]=Path(keyframe).read_bytes();matches[0].set('Target',posixpath.relpath(name,posixpath.dirname(slide)))
    parts[_relations_part(slide)]=E.tostring(rels,encoding='UTF-8',xml_declaration=True,standalone=True)
    return name

def produce_qualified_component_ppt(runner,task,root,joint,plan,math_record):
    """Only import actual approved source pages; no image-text claim becomes native text."""
    root=Path(root);actual_plan=qualified_component_revision_plan(runner,task,root)
    if actual_plan!=plan:raise ValueError('The genuine qualified content plan differs from the current invocation.')
    relative=Path('s1/mooc/qualified-component-revision/actual-produced-current-ppt.json')
    previous=_existing_stage(root,relative,task,plan)
    if previous is not None:return previous
    operation=root/'s1/mooc/qualified-component-revision'/('operation-'+plan['actualOperationId'])
    import os
    for key in ['TMPDIR','TMP','TEMP','XDG_CACHE_HOME']:
        directory=operation/('cache'if key=='XDG_CACHE_HOME'else'tmp');directory.mkdir(parents=True,exist_ok=True);os.environ[key]=str(directory)
    base=_bound(plan,plan['actualBasePptx']);parts,slides=_slide_parts(base)
    before=_read(plan['actualBeforeJointVersion']['path'])
    if len(slides)!=len(joint['pages']):raise ValueError('The real current base deck/page set differs.')
    declared=[];notes={}
    mathematical={r['page']:r['actualMath']for r in math_record['actualPerPageSources']}
    for page,item in zip(joint['pages'],plan['pages']):
        if page['page_id']!=item['page']or item['actualCurrentJointPage']!=page:raise ValueError('Current real page/order differs.')
        source=item['actualPptSource'];source_file=_bound(plan,source['actualSourcePptx'])
        source_parts,source_slides=_slide_parts(source_file)
        source_part=source_slides[source['actualSourcePage']-1]
        visual_fields=('title','purpose','visualKind','visualDescription','visualObjects','actions')
        old=next(p for p in before['pages']if p['page_id']==page['page_id'])
        exact_base=(source_file==base and source['actualSourcePage']==page['page_id']and
            all(old.get(k)==page.get(k)for k in visual_fields)and (mathematical[page['page_id']]is None or item['actualReuseMode']=='base_exact'))
        imports=[]if exact_base else _import_slide(parts,slides[page['page_id']-1],source_parts,source_part,page['page_id'],plan['actualOperationId'])
        math=mathematical[page['page_id']]
        keyframe=None
        if math is not None and item['actualReuseMode']!='base_exact':
            keyframe=Path(math['keyframe']).resolve()
            if math['actualSourceFileVersions'].get(str(keyframe))!=_stamp(keyframe):
                raise ValueError('The actual produced mathematical keyframe has changed or has no real version.')
            imports.append({'actualCurrentPart':_replace_viewport(parts,slides[page['page_id']-1],page['unitId'],keyframe,plan['actualOperationId']),
                'actualKeyframeVersion':_stamp(keyframe),'actualSource':'real actual mathematical production; immutable plan unchanged'})
        declared.append({'page':page['page_id'],'actualSourcePptx':str(source_file),'actualSourcePage':source['actualSourcePage'],
            'actualImportedParts':imports,'actualBaseSlideBodyPartsPreserved':exact_base,
            'actualCompositionInputSource':str(_bound(plan,source['actualCompositionImage'])),
            'actualMathViewportChanged':keyframe is not None,
            'actualEditableTextClaim':'Original actual source package layers retained; raster text remains raster.'})
    content_types=E.fromstring(parts['[Content_Types].xml']);namespace='{http://schemas.openxmlformats.org/package/2006/content-types}'
    defaults={n.get('Extension'):n.get('ContentType')for n in content_types if n.tag==namespace+'Default'}
    for extension,mime in{'png':'image/png','jpg':'image/jpeg','jpeg':'image/jpeg'}.items():
        if extension not in defaults:E.SubElement(content_types,namespace+'Default',Extension=extension,ContentType=mime)
    parts['[Content_Types].xml']=E.tostring(content_types,encoding='UTF-8',xml_declaration=True,standalone=True)
    output=root/'s1/generated.pptx'
    if output.exists():_copy(output,operation/'retained-cloned-before-ppt/generated.pptx')
    with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED)as archive:
        for name,data in parts.items():archive.writestr(name,data)
    from .pptx_notes import write_speaker_notes
    write_speaker_notes(output,joint['pages'])
    from pptx import Presentation
    if [s.notes_slide.notes_text_frame.text for s in Presentation(output).slides]!=[p['script_text']for p in joint['pages']]:
        raise ValueError('The actual current PPT notes differ from the complete current joint.')
    from .pptx_render import render_pptx
    native_images=render_pptx(output,operation/'actual-native-ppt-images',width=1920)
    if len(native_images)!=len(joint['pages']):raise ValueError('Actual current native PPT rendering is incomplete.')
    images=[]
    for row in declared:
        target=operation/'actual-composition-images'/f'slide_{row["page"]:03d}.png'
        composition_source=Path(native_images[row['page']-1])if row['actualMathViewportChanged']else Path(row['actualCompositionInputSource'])
        row['actualCompositionInputSource']=str(composition_source)
        _copy(composition_source,target);images.append(target)
    versions={**plan['actualSourceAssetVersions'],**math_record['actualSourceFileVersions'],str(output):_stamp(output),**{str(p):_stamp(p)for p in[*images,*native_images]}}
    record={'actualOperationId':plan['actualOperationId'],'actualCurrentTaskId':task['id'],'actualPptx':str(output),
        'actualImages':list(map(str,images)),'actualPerPageSources':[{**row,'actualCurrentPptImage':str(images[row['page']-1])}for row in declared],
        'actualNativePptRenderImages':list(map(str,native_images)),
        'actualSourceFileVersions':versions,'actualProductionFileVersions':{str(output):_stamp(output),**{str(p):_stamp(p)for p in[*images,*native_images]}},
        'actualNotesMatchCurrentAllSentences':True,'actualNoNewImageModelCall':True,'actualContentOrFinalQA':'pending_actual_independent_review','Q21':'not_executed'}
    write_json(root/'s1/mooc/qualified-component-revision/actual-produced-current-ppt.json',record)
    return record


def produce_actual_native_math(runner,task,root,page,plan,recipe,clock,progress=None):
    """Use one real reviewed native render or execute its exact approved CPU program."""
    import os,sys,subprocess,wave
    from fractions import Fraction
    from datetime import datetime,timezone
    from .config import configured_persistent_storage_root
    root=Path(root).resolve();persistent=configured_persistent_storage_root().resolve()
    if(root.name!=task['id']or not root.is_relative_to(persistent)or
       qualified_component_revision_plan(runner,task,root)!=plan):
        raise ValueError('Actual native production differs from its exact approved current plan.')
    if page['unitId'] not in {'L01-U02','L01-U06','L02-U04','L02-U06'}:
        raise ValueError('This current two-lecture producer has no approved native unit for this page.')
    mode=recipe['mode']
    if mode not in {'reuse_actual_render','execute_actual_cairo_program'}:
        raise ValueError('The actual mathematical production mode is unknown.')
    item=next(x for x in plan['pages']if x['page']==page['page_id'])
    if item['actualReuseMode']=='base_exact'and mode!='reuse_actual_render':
        raise ValueError('An unchanged valid mathematical page cannot request a new renderer execution.')
    wave_file=_bound(plan,item['actualSourceWave']);words=_bound(plan,item['actualSourceRawWordRecord'])
    with wave.open(str(wave_file))as audio:
        samples=audio.getnframes();rate=audio.getframerate()
    frame=next(x for x in clock['pages']if x['page']==page['page_id'])
    if frame['actualPcmEndSample']-frame['actualPcmStartSample']!=samples or frame['sampleRate']!=rate:
        raise ValueError('The actual native page clock differs from its qualified PCM.')
    operation=root/'s1/mooc/qualified-component-revision'/('operation-'+plan['actualOperationId'])
    folder=(_qpath(root,plan,Path('s5')/plan['language']/'qualified-component-revision/new-native-source-final-sync-v3')if plan.get('actualDerivedPronunciationVersion')else operation/'math-preview')/page['unitId'];folder.mkdir(parents=True,exist_ok=True)
    marker=folder/'actual-produced-native-math.json'
    if marker.exists():
        old=_read(marker)
        if (old['actualOperationId']!=plan['actualOperationId']or old['actualCanonicalPage']!=page or old['actualRecipe']!=recipe
                or old['actualProducerSourceVersion']!=_stamp(Path(__file__))):
            raise ValueError('Existing native production belongs to another actual input.')
        for name,version in old['actualProductionFileVersions'].items():
            if _stamp(name)!=version:raise ValueError('A completed actual native output changed.')
        return old
    for key in ['TMPDIR','TMP','TEMP','XDG_CACHE_HOME']:
        directory=folder/('cache'if key=='XDG_CACHE_HOME'else'tmp');directory.mkdir(exist_ok=True);os.environ[key]=str(directory)
    os.environ['CUDA_VISIBLE_DEVICES']=''
    ffmpeg=Path(os.environ['SMARTCOURSE_FFMPEG']).resolve();ffprobe=Path(os.environ['SMARTCOURSE_FFPROBE']).resolve()
    if any(not p.is_file()or not p.is_relative_to(persistent)for p in[ffmpeg,ffprobe]):
        raise ValueError('Explicit persistent FFmpeg/FFprobe are required.')
    source=_bound(plan,recipe['source']);source_input=_bound(plan,recipe['input']);source_timing=_bound(plan,recipe['timing'])
    alignment=_bound(plan,recipe['actualWordAlignment']);source_reviews=[_bound(plan,p)for p in recipe['actualIndependentVisualReviews']]
    if not source_reviews:raise ValueError('The original actual mathematical review sources are missing.')
    owned_source=folder/source.name;_copy(source,owned_source)
    owned_input=folder/page['unitId']/'input.json';owned_timing=folder/page['unitId']/'timing.json'
    _copy(source_timing,owned_timing);owned_input.parent.mkdir(parents=True,exist_ok=True)
    retiming_sources=[]
    if page['unitId']=='L01-U06':
        from .mooc_final_sync_retiming import apply_current_retiming
        retiming_sources=apply_current_retiming(root,plan,page,owned_timing,clock)
    raw_input=_read(source_input);current_input=copy.deepcopy(raw_input)
    original_input_copy=folder/'actual-original-input.json';_copy(source_input,original_input_copy)
    if mode=='reuse_actual_render':
        _copy(source_input,owned_input)
    else:
        if page['unitId'].startswith('L01-'):
            if 'timing'in current_input:raise ValueError('The actual L01 adjacent-timing input schema unexpectedly changed.')
            current_input['page']=copy.deepcopy(page)
        elif page['unitId'].startswith('L02-'):
            current_input['canonicalPage']=copy.deepcopy(page);current_input['timing']=str(owned_timing)
        else:raise ValueError('The current native input family is unknown.')
        if owned_input.exists()and _read(owned_input)!=current_input:raise ValueError('Existing owned native input differs.')
        write_json(owned_input,current_input)
    events=folder/page['unitId']/Path(recipe['renderedTiming']).name
    class_name=recipe['className']
    if not class_name.isidentifier():raise ValueError('Actual native Manim class name is invalid.')
    for name in ['MPLCONFIGDIR','MANIM_CACHE_DIR']:
        directory=folder/'cache'/name.lower();directory.mkdir(parents=True,exist_ok=True);os.environ[name]=str(directory)
    env=dict(os.environ)
    for key,value in recipe['environment'].items():
        if key not in {'UNIT','MATH_UNIT'}:raise ValueError('The native recipe declares an unsupported environment change.')
        env[key]=str(value)
    commands=[]
    def execute(command,label):
        argv=list(map(str,command));log=folder/(label+'.log')
        with log.open('w')as output:
            process=subprocess.Popen(argv,cwd=folder,env=env,stdout=output,stderr=subprocess.STDOUT)
            record={'actualArgv':argv,'actualPid':process.pid,'actualPpid':os.getpid(),'actualStartedAt':datetime.now(timezone.utc).isoformat()}
            write_json(folder/(label+'.process.json'),record);exit_code=process.wait();record['actualExitCode']=exit_code
            write_json(folder/(label+'.process.json'),record);commands.append(record)
            if exit_code:raise subprocess.CalledProcessError(exit_code,argv)
    def probe(path):
        answer=subprocess.run([str(ffprobe),'-v','error','-select_streams','v:0','-count_frames','-show_entries',
            'stream=width,height,avg_frame_rate,nb_read_frames','-of','json',str(path)],capture_output=True,text=True,check=True,env=env)
        return json.loads(answer.stdout)['streams'][0]
    if mode=='reuse_actual_render':
        original=_bound(plan,recipe['actualOriginalRendererVideo']);_copy(original,folder/'actual-original-renderer.mp4')
        renderer=folder/'actual-original-renderer.mp4';_copy(_bound(plan,recipe['renderedTiming']),events)
        newly_executed=False
    else:
        python=Path(os.environ['SMARTCOURSE_MANIM_PYTHON']).resolve()
        if not python.is_file()or not python.is_relative_to(persistent):raise ValueError('The actual persistent Manim interpreter is missing.')
        media=folder/'media';media.mkdir(exist_ok=True)
        execute([python,'-m','manim','--renderer=cairo','--format=mp4','--fps','30','-r','1920,1080',
            '--media_dir',media,owned_source,class_name],'actual-cairo-render')
        renderer=media/'videos'/owned_source.stem/'1080p30'/(class_name+'.mp4')
        if not renderer.is_file()or not events.is_file():raise ValueError('Actual Cairo video or native renderer events are missing.')
        newly_executed=True
    raw_probe=probe(renderer);raw_frames=int(raw_probe['nb_read_frames'])
    if([raw_probe['width'],raw_probe['height']]!=recipe['sourceSize']or Fraction(raw_probe['avg_frame_rate'])!=30):
        raise ValueError('The actual native renderer dimensions/rate differ from its approved recipe.')
    event_data=_read(events);actual_events=event_data['events']
    if [e['id']for e in actual_events]!=[a['id']for a in page['actions']]:raise ValueError('The actual native events do not cover current action IDs/order.')
    presentation_source=_bound(plan,recipe['video'])if mode=='reuse_actual_render'else renderer
    presentation_probe=probe(presentation_source);source_frames=int(presentation_probe['nb_read_frames'])
    target=frame['frameCount'];presentation=folder/'actual-current-CFR.mp4';delta=target-raw_frames;source_delta=target-source_frames
    filters=[]
    if source_delta>0:filters.append('tpad=stop_mode=clone:stop_duration='+format(source_delta/30,'.12f'))
    filters += ['trim=end_frame='+str(target),'setpts=PTS-STARTPTS']
    if presentation.exists():raise FileExistsError('An uncompleted actual CFR output is retained for inspection.')
    if source_delta==0:_copy(presentation_source,presentation)
    else:execute([ffmpeg,'-nostdin','-v','error','-i',presentation_source,'-vf',','.join(filters),'-an','-frames:v',target,
        '-r','30','-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p','-threads','4',presentation],'actual-terminal-CFR')
    if ([presentation_probe['width'],presentation_probe['height']]!=recipe['sourceSize']or
        Fraction(presentation_probe['avg_frame_rate'])!=30):raise ValueError('Actual qualified presentation source has another geometry/rate.')
    final_probe=probe(presentation)
    if int(final_probe['nb_read_frames'])!=target:raise ValueError('Actual CFR presentation differs from current PCM allocation.')
    keyframe=folder/'actual-keyframe.png'
    execute([ffmpeg,'-nostdin','-v','error','-i',presentation,'-vf','select=eq(n\\,'+str(target-1)+')','-frames:v','1',keyframe],'actual-final-keyframe')
    if not keyframe.is_file():raise ValueError('The actual final mathematical keyframe is missing.')
    derivation=folder/'actual-CFR-derivation.json'
    write_json(derivation,{'actualOriginalRenderer':_stamp(renderer),'actualPresentation':_stamp(presentation),
        'actualOriginalRendererFrames':raw_frames,'actualSourcePresentation':_stamp(presentation_source),
        'actualSourcePresentationFrames':source_frames,'actualPresentationFrames':target,
        'actualTerminalHoldOrTrimFrames':delta,'actualSourcePresentationTerminalDelta':source_delta,
        'actualOriginalEventFile':_stamp(events),'actualInteriorActionsRetimed':bool(retiming_sources),'actualCommands':commands})
    owned_alignment=folder/'actual-source-word-alignment.json';_copy(alignment,owned_alignment)
    originals=[source,source_input,source_timing,wave_file,words,alignment,_bound(plan,recipe['result']),*source_reviews,*retiming_sources]
    if mode=='reuse_actual_render':originals.extend([_bound(plan,recipe['actualOriginalRendererVideo']),presentation_source])
    result={'actualOperationId':plan['actualOperationId'],'actualCurrentTaskId':task['id'],'actualCanonicalPage':copy.deepcopy(page),
        'actualRecipe':copy.deepcopy(recipe),'actualProducerSourceVersion':_stamp(Path(__file__)),
        'actualProducerAgent':'/root','unitId':page['unitId'],'source':str(owned_source),'input':str(owned_input),
        'timing':str(owned_timing),'renderedTiming':str(events),'video':str(presentation),'keyframe':str(keyframe),
        'actualOriginalResult':str(_bound(plan,recipe['result'])),'actualOriginalRendererVideo':str(renderer),
        'actualOriginalRendererFrames':raw_frames,'actualDerivedCfrFrames':target,'actualTerminalHoldOrTrimFrames':delta,
        'actualDerivationRecord':str(derivation),'actualWordAlignment':str(owned_alignment),
        'actualQualifiedSourceWave':str(wave_file),'actualQualifiedSourceWords':str(words),
        'actualIndependentVisualReviews':list(map(str,source_reviews)),'actualRendererNewlyExecuted':newly_executed,
        'viewport':copy.deepcopy(recipe['viewport']),'sourceSize':list(recipe['sourceSize']),'actualProbe':final_probe,
        'actualSourceFileVersions':{str(p):_stamp(p)for p in originals},
        'actualProductionFileVersions':{str(p):_stamp(p)for p in[original_input_copy,owned_source,owned_input,owned_timing,events,renderer,presentation,keyframe,derivation,owned_alignment]},
        'actualCurrentMathReview':'pending_genuine_Root_response','teacherAcceptance':'not_executed'}
    for name,version in plan['actualSourceAssetVersions'].items():
        if _stamp(name)!=version:raise ValueError('An actual approved native dependency changed during production: '+name)
    write_json(marker,result);return result


def _qualified_pcm_clock(plan):
    """Calculate all page boundaries from actual qualified WAV sample counts."""
    import wave
    from fractions import Fraction
    total=0;previous=0;rows=[];rate=None
    for item in plan['pages']:
        source=_bound(plan,item['actualSourceWave'])
        with wave.open(str(source))as audio:
            current=(audio.getnchannels(),audio.getsampwidth(),audio.getframerate());samples=audio.getnframes()
        if current!=(1,2,24000):raise ValueError('Actual qualified PCM must be mono16-bit24kHz.')
        rate=current[2];start=total;total+=samples;end=round(Fraction(total*30,rate))
        rows.append({'page':item['page'],'actualPcmStartSample':start,'actualPcmEndSample':total,
            'sampleRate':rate,'globalStartFrame':previous,'globalEndFrameExclusive':end,'frameCount':end-previous,
            'audioSeconds':samples/rate,'videoSeconds':(end-previous)/30,'actualQualifiedWave':str(source)})
        previous=end
    return {'method':'actual qualified complete-page PCM integer samples; no budget times',
        'pages':rows,'sampleRate':rate,'actualAudioSamples':total,'actualAudioSeconds':total/rate,'totalFrames':previous}


def _actual_event_frame(event):
    from fractions import Fraction
    if 'actualRendererStartFrame'in event and 'actualRendererEndFrame'in event:
        return int(event['actualRendererStartFrame']),int(event['actualRendererEndFrame'])
    if 'actualRenderStart'in event and 'actualRenderEnd'in event:
        return round(Fraction(str(event['actualRenderStart']))*30),round(Fraction(str(event['actualRenderEnd']))*30)
    if 'actualStart'in event and 'actualEnd'in event:
        return round(Fraction(str(event['actualStart']))*30),round(Fraction(str(event['actualEnd']))*30)
    raise ValueError('Actual native event has no supported measured renderer interval.')


def _actual_native_state_frames(native):
    """Extract real before/during/after frames from actual executed intervals."""
    import os,subprocess
    folder=Path(native['video']).parent/'actual-state-frames';folder.mkdir(exist_ok=True)
    existing=folder/'actual-frame-manifest.json'
    if existing.exists():
        retained=_read(existing)
        if retained['actualSourceVideoVersion']!=_stamp(native['video']):raise ValueError('Existing actual state frames belong to another video.')
        for row in retained['states']:
            if _stamp(row['image'])!=row['actualFileVersion']:raise ValueError('An actual retained state image changed.')
        return existing,retained['states']
    video=Path(native['video']);count=native['actualDerivedCfrFrames'];events=_read(native['renderedTiming'])['events']
    targets=[{'actionId':None,'state':'page_begin','frame':0},
        {'actionId':None,'state':'page_middle','frame':count//2},{'actionId':None,'state':'page_end','frame':count-1}]
    for event in events:
        start,end=_actual_event_frame(event)
        if not 0<=start<end<=min(count,native['actualOriginalRendererFrames']):
            raise ValueError('An actual action is outside the original renderer/current presentation interval.')
        for name,frame in [('before',max(0,start-1)),('begin',min(count-1,start+1)),
            ('quarter',round(start+(end-start)*.25)),('middle',round((start+end)/2)),
            ('three_quarters',round(start+(end-start)*.75)),('after',min(count-1,end+1))]:
            targets.append({'actionId':event['id'],'state':name,'frame':frame})
    paths={}
    for frame in sorted({r['frame']for r in targets}):
        output=folder/f'frame-{frame:06d}.png'
        command=[os.environ['SMARTCOURSE_FFMPEG'],'-nostdin','-v','error','-i',str(video),
            '-vf',f'select=eq(n\\,{frame})','-frames:v','1',str(output)]
        if output.exists():raise FileExistsError('An incomplete native frame export is retained; inspect it.')
        with (folder/f'frame-{frame:06d}.log').open('w')as log:
            process=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT)
            write_json(folder/f'frame-{frame:06d}.process.json',{'pid':process.pid,'ppid':os.getpid(),'argv':command})
            code=process.wait()
        if code:raise subprocess.CalledProcessError(code,command)
        if not output.is_file():raise ValueError('An actual renderer state image is missing.')
        paths[frame]=str(output)
    for row in targets:
        row['image']=paths[row['frame']];row['actualFileVersion']=_stamp(row['image'])
    manifest=folder/'actual-frame-manifest.json'
    write_json(manifest,{'video':str(video),'actualSourceVideoVersion':_stamp(video),'actualRendererFrames':native['actualOriginalRendererFrames'],
        'actualPresentationFrames':count,'states':targets,'actualManualVisualReview':'pending'})
    return manifest,targets


def produce_qualified_component_content(runner,task,root,joint,plan,gateway,progress=None):
    """Produce actual native mathematics and real slide parts for this approved plan."""
    from .mooc_final_sync_retiming import request_qualified_current_math_review
    root=Path(root).resolve()
    if qualified_component_revision_plan(runner,task,root)!=plan:raise ValueError('Actual current content plan differs.')
    clock=_qualified_pcm_clock(plan)
    operation=root/'s1/mooc/qualified-component-revision'/('operation-'+plan['actualOperationId'])
    operation.mkdir(parents=True,exist_ok=True);write_json(operation/'actual-qualified-PCM-clock.json',clock)
    previous=_existing_stage(root,Path('s1/mooc/qualified-component-revision/actual-produced-content.json'),task,plan)
    if previous is not None:return previous['actualReturn']
    rows=[];scenes={};versions=copy.deepcopy(plan['actualSourceAssetVersions']);production={}
    for page,item in zip(joint['pages'],plan['pages']):
        if item['actualCurrentJointPage']!=page:raise ValueError('Current canonical native page differs from the immutable plan.')
        if page['visualKind']=='manim':
            native=produce_actual_native_math(runner,task,root,page,plan,item['actualMathSource'],clock,progress)
            frames,states=_actual_native_state_frames(native)
            native['frameManifest']=str(frames)
            native['actualProductionFileVersions'].update({str(frames):_stamp(frames),
                **{r['image']:_stamp(r['image'])for r in states}})
            production.update(native['actualProductionFileVersions']);versions.update(native['actualSourceFileVersions']);versions.update(native['actualProductionFileVersions'])
            marker=Path(native['video']).parent/'actual-produced-native-math.json';versions[str(marker)]=_stamp(marker)
            math=copy.deepcopy(native)
            math.update(result=native['actualOriginalResult']if item['actualReuseMode']=='base_exact'else str(marker),
                actualCurrentWave=item['actualSourceWave'],actualCurrentWords=item['actualSourceRawWordRecord'],
                actualSourceFileVersions={**native['actualSourceFileVersions'],**native['actualProductionFileVersions'],str(marker):_stamp(marker)})
            scene={'schemaVersion':'actual-qualified-native-cairo-scene-v1','sceneId':page['unitId'],
                'title':page['title'],'objects':copy.deepcopy(page['visualObjects']),
                'steps':[{'id':a['id'],'cue':a['triggerText'],'objectIds':copy.deepcopy(a['objectIds'])}for a in page['actions']],
                'actualProgram':{'source':native['source'],'className':item['actualMathSource']['className'],'renderer':'cairo',
                    'actualRendererNewlyExecuted':native['actualRendererNewlyExecuted'],
                    'actualOriginalResult':native['actualOriginalResult']},
                'claims':copy.deepcopy(page['claims']),'sourceRefs':copy.deepcopy(page.get('sourceIds',[]))}
            declaration=Path(native['video']).parent/'actual-native-scene-declaration.json'
            write_json(declaration,scene);math['actualNativeSceneDeclaration']=str(declaration)
            math['actualSourceFileVersions'][str(declaration)]=_stamp(declaration)
            production[str(declaration)]=_stamp(declaration);versions[str(declaration)]=_stamp(declaration)
            scenes[str(page['page_id'])]={'scene':scene,'result':native}
        else:math=None
        rows.append({'page':page['page_id'],'actualMath':math})
        if progress:progress(len(rows),len(joint['pages'])+1,page['page_id'],'实际数学来源及页面资产已处理')
    math_record={'actualOperationId':plan['actualOperationId'],'actualCurrentTaskId':task['id'],'actualCode':plan['language'],
        'actualReviewPhase':'before_speech_source_preview','actualPerPageSources':rows,'actualSourceFileVersions':versions,
        'actualProductionFileVersions':production,'actualQualifiedPcmClock':clock,'actualBeforeAcceptanceTransferred':False}
    math_record=request_qualified_current_math_review(runner,task,root,plan,math_record,gateway,phase='before_speech_source_preview')
    ppt_record=produce_qualified_component_ppt(runner,task,root,joint,plan,math_record)
    result={'pptRecord':ppt_record,'mathRecord':math_record,'scenes':scenes}
    output={'actualOperationId':plan['actualOperationId'],'actualCurrentTaskId':task['id'],
        'actualProductionFileVersions':{**production,**ppt_record['actualProductionFileVersions']},'actualReturn':result}
    write_json(root/'s1/mooc/qualified-component-revision/actual-produced-content.json',output)
    return result


def _project_actual_word_alignment(source,page,raw,events,clock_row,current_words):
    """Project two existing native binding schemas without guessing acoustic cues."""
    from fractions import Fraction
    before=copy.deepcopy(source);bindings=[];steps=[]
    if [r['id']for r in source['steps']]!=[a['id']for a in page['actions']]:
        raise ValueError('The real source alignment action set/order differs from current canonical actions.')
    original_bindings={r['actionId']:r for r in source['bindings']};event_map={r['id']:r for r in events['events']}
    all_rows_equal=source['words']==raw['words']
    if not all_rows_equal:
        if not page['unitId'].startswith('L02-'):raise ValueError('Current L01 raw rows differ from the actual source alignment.')
        for binding in source['bindings']:
            if binding.get('rawAsrUnmodified')is not True or not binding.get('rawWordIndices'):
                raise ValueError('The real composite L02 source lacks original action-row indices.')
            indices=binding['rawWordIndices'];first,last=indices[0],indices[-1]
            if (not 0<=first<=last<len(raw['words'])or last>=len(source['words'])or
                source['words'][first:last+1]!=raw['words'][first:last+1]):
                raise ValueError('An actual bound L02 action row changed in the current composite word record.')
    for action,step in zip(page['actions'],source['steps']):
        old=original_bindings[action['id']];event=event_map[action['id']]
        if 'actualASRWordStart'in old:
            local=old['actualASRWordStart']
            if 'sourceWordIndex'in old:
                index=old['sourceWordIndex'];schema='actual_L01_recorded_index_and_original_ASR_start'
            else:
                candidates=[i for i,w in enumerate(raw['words'])if Fraction(str(w['start']))==Fraction(str(local))]
                if len(candidates)!=1:raise ValueError('The original L01 ASR start does not identify exactly one actual current raw row.')
                index=candidates[0];schema='actual_L01_unique_exact_original_ASR_start_in_unchanged_raw_words'
        elif 'actualWordStartSeconds'in old and 'rawWordIndices'in old and old.get('rawAsrUnmodified')is True:
            if not old['rawWordIndices']:raise ValueError('The actual L02 binding has no raw word index.')
            index=old['rawWordIndices'][0];local=old['actualWordStartSeconds'];schema='actual_L02_original_raw_indices_binding'
        else:raise ValueError('The actual native binding schema has no supported measured word start/index.')
        if isinstance(index,bool)or not isinstance(index,int)or not 0<=index<len(raw['words']):raise ValueError('The actual source word index is invalid.')
        if abs(float(raw['words'][index]['start'])-float(local))>1e-7:raise ValueError('The actual source ASR word start differs from the current original raw row.')
        notation=source.get('actualExplicitSentenceNotationSource')
        if notation is not None:
            if(page['unitId']!='L01-U06' or notation['actualSentenceId']!='L01-P06-S03' or
               notation['actualPolicyVersion']!='explicit_y_hat_name_v2' or step['sentenceId']!=action['sentenceId']):
                raise ValueError('The explicit new P6 step-cue schema differs from its actual notation source.')
            trigger=step['cue'];schema+='_explicit_P6_measured_step_cue_v2'
        else:
            trigger=old['originalTriggerText']
        if trigger!=action['triggerText']:raise ValueError('The actual source action trigger differs from current canonical text.')
        start,end=_actual_event_frame(event)
        binding=copy.deepcopy(old)
        binding.update(actionId=action['id'],originalTriggerText=action['triggerText'],sourceWordIndex=index,
            actualASRWordStart=float(local),wordSource=str(current_words),scheduledLocalCueFrame=start,
            scheduledGlobalCueFrame=clock_row['globalStartFrame']+start,
            actualCurrentAudioWordSample=clock_row['actualPcmStartSample']+round(Fraction(str(local))*clock_row['sampleRate']),
            actualBindingProjectionSchema=schema,actualOriginalBinding=copy.deepcopy(old),rawAsrUnmodified=True,
            actualOriginalFullWordRowsIdentical=all_rows_equal,
            actualWordProjectionScope='whole_original_rows'if all_rows_equal else'original_bound_action_rows_with_current_complete_composite_word_record')
        current=copy.deepcopy(step);current.update(start=start/30,end=end/30,actualOriginalStep=copy.deepcopy(step),
            actualStepEndMeaning='actual executed native animation end; original speech-slot fields retained in actualOriginalStep',
            scheduledLocalCueFrame=start,
            scheduledGlobalCueFrame=clock_row['globalStartFrame']+start,
            actualRendererStartFrame=start,actualRendererEndFrame=end,
            actualASRWordStart=float(local),sourceWordIndex=index,wordSource=str(current_words))
        bindings.append(binding);steps.append(current)
    return before,steps,bindings


def bind_qualified_current_math_after_speech(runner,task,root,code,plan,gateway,progress=None):
    """Bind real owned native files to current S3 without modifying preview versions."""
    from .selected_media import selected_speech_paths
    from .selected_native_components import global_pcm_frame_clock
    from .mooc_caption_review import read_srt
    from .mooc_final_sync_retiming import request_qualified_current_math_review
    root=Path(root).resolve()
    if qualified_component_revision_plan(runner,task,root)!=plan or code!=plan['language']:
        raise ValueError('Actual current math binding differs from the approved task/plan/language.')
    relative=Path('s5')/code/'qualified-component-revision/actual-produced-current-math.json'
    existing=_existing_stage(root,relative,task,plan)
    if existing is not None:
        from .mooc_qualified_revision_assets import validate_qualified_current_math
        return validate_qualified_current_math(runner,task,root,plan,existing)
    preview=_read(root/'s1/mooc/qualified-component-revision/actual-produced-preview-math.json')
    if(preview['actualOperationId']!=plan['actualOperationId']or preview['actualCurrentTaskId']!=task['id']or
       preview['actualReviewPhase']!='before_speech_source_preview'or not preview['actualIndependentVisualReviewIdentity']):
        raise ValueError('The real mathematical source preview review is missing or belongs to another request.')
    for name,version in preview['actualSourceFileVersions'].items():
        if _stamp(name)!=version:raise ValueError('An already reviewed mathematical preview dependency changed.')
    paths=selected_speech_paths(root,code);speech=_read(_qpath(root,plan,'s3/qualified-component-revision/actual-produced-speech.json'))
    if(speech['actualOperationId']!=plan['actualOperationId']or speech['actualCurrentTaskId']!=task['id']or speech['actualCode']!=code):
        raise ValueError('The actual S3 source belongs to another mathematical revision.')
    timeline=_read(paths['timeline']);clock=global_pcm_frame_clock(timeline,paths['audio']);captions=read_srt(paths['subtitles'])
    joint=_read(root/'s1/mooc/joint-plan.json');before=_read(plan['actualBeforeJointVersion']['path'])
    before_snapshot=_read(plan['actualOriginalBeforeSnapshot']);folder=_qpath(root,plan,Path('s5')/code/'qualified-component-revision/current-math-final-sync-v3')
    folder.mkdir(parents=True,exist_ok=True);clock_file=folder/'actual-current-PCM-clock.json';write_json(clock_file,clock)
    sources=copy.deepcopy(plan['actualSourceAssetVersions']);sources.update(preview['actualSourceFileVersions']);sources.update(speech['actualSourceFileVersions'])
    for p in [paths['audio'],paths['timeline'],paths['words'],paths['subtitles'],clock_file]:sources[str(p)]=_stamp(p)
    sources.pop(str(paths['selection'].resolve()),None)
    rows=[];produced={str(clock_file):_stamp(clock_file)}
    for page,item,pre,voice,frame in zip(joint['pages'],plan['pages'],preview['actualPerPageSources'],timeline['pages'],clock['pages']):
        pid=page['page_id']
        if not(pid==item['page']==pre['page']==voice['page_id']==frame['page']):raise ValueError('Actual current native binding page order differs.')
        if page['visualKind']!='manim':rows.append({'page':pid,'actualMath':None});continue
        native=pre['actualMath']
        if item.get('actualGenerateWholePageAvatar')is True:
            native=produce_actual_native_math(runner,task,root,page,plan,item['actualMathSource'],clock,progress)
        owned=folder/page['unitId'];owned.mkdir(exist_ok=True)
        current_wave=Path(voice['wav_path']).resolve();current_words=current_wave.with_suffix('.words.json');raw=_read(current_words)
        if(not _same_component_bytes(current_wave,_bound(plan,item['actualSourceWave']))or
           _read(_bound(plan,item['actualSourceRawWordRecord']))['words']!=raw['words']):
            raise ValueError('Current selected mathematical WAV/raw words differ from the real qualified source.')
        if native['actualDerivedCfrFrames']!=frame['frameCount']:raise ValueError('S3 actual PCM allocation differs from the actual source preview clock.')
        current=copy.deepcopy(native);mapping={};preview_root=Path(native['source']).parent
        for key in ['source','input','timing','renderedTiming','video','keyframe','actualOriginalRendererVideo','actualDerivationRecord']:
            source=Path(native[key]);destination=owned/source.relative_to(preview_root)
            _copy(source,destination);mapping[key]={'actualOriginal':_stamp(source),'actualOwned':_stamp(destination)};current[key]=str(destination);produced[str(destination)]=_stamp(destination)
        sentence_offset=sum(len(p['sentences'])for p in joint['pages']if p['page_id']<pid)
        page_srt=captions[sentence_offset:sentence_offset+len(page['sentences'])]
        if [r['text']for r in page_srt]!=[s['text']for s in page['sentences']]:raise ValueError('Current actual page SRT differs from canonical sentences.')
        if any(r['start']<voice['start_time']-.000501 or r['end']>voice['end_time']+.000501 for r in page_srt):
            raise ValueError('The ordinally matched current SRT exceeds its real page PCM interval beyond nearest-millisecond rounding.')
        source_alignment=_read(native['actualWordAlignment']);original,steps,bindings=_project_actual_word_alignment(source_alignment,page,raw,_read(native['renderedTiming']),frame,current_words)
        alignment=copy.deepcopy(source_alignment);alignment.update(duration=voice['duration'],steps=steps,bindings=bindings,
            actualMathematicalTiming=current['timing'],actualOriginalMathematicalTiming=source_alignment.get('actualMathematicalTiming'),
            words=copy.deepcopy(raw['words']),wordRecord=str(current_words),actualOriginalAlignment=original,
            sentences=[{'id':s['id'],'text':s['text'],'start':r['start']-voice['start_time'],'end':r['end']-voice['start_time'],
                'actualGlobalStart':r['start'],'actualGlobalEnd':r['end']}for s,r in zip(page['sentences'],page_srt)],
            actualProjectionMethod='actual source local renderer events and original raw ASR indices; current integer PCM/SRT global mapping',
            actualOriginalTimingAndRendererChanged=False,finalVideoSynchronizationAcceptance='pending')
        alignment_file=owned/'actual-current-word-alignment.json';write_json(alignment_file,alignment);produced[str(alignment_file)]=_stamp(alignment_file)
        current.update(actualCurrentWave=str(current_wave),actualCurrentWords=str(current_words),actualWordAlignment=str(alignment_file),
            actualCurrentGlobalPcmFrameClock=frame,actualOwnedSourceCopyMap=mapping,actualRendererExecutedDuringBinding=item.get('actualGenerateWholePageAvatar')is True,
            actualRendererExecutionScope='main current native producer with real new P6 PCM and word timing; unchanged pages reuse prior render')
        if item['actualReuseMode']=='base_exact':
            old=next(p for p in before['pages']if p['page_id']==pid)
            if old['script_text']!=page['script_text']or old['actions']!=page['actions']:raise ValueError('A declared unchanged mathematical page has different content/actions.')
            base_speech=selected_speech_paths(root.parent/task['baseTaskId'],code)
            original_wave=_bound(plan,base_speech['directory']/'segments'/f'page_{pid:03d}.wav')
            if not _same_component_bytes(current_wave,original_wave):raise ValueError('Retained animation source cannot be claimed for different actual page PCM.')
            version=before_snapshot['lessons'][plan['lessonId']]['languages'][code]['pages'][str(pid)]['files']['animation']
            retained=owned/'actual-retained-valid-before-presentation.mp4';_copy(_bound(plan,version['path']),retained)
            current['actualRetainedUnchangedAnimationSource']=str(retained);produced[str(retained)]=_stamp(retained)
            current['actualRetainedAnimationOriginalVersion']=copy.deepcopy(version)
        versions={**native['actualSourceFileVersions'],**{str(p):_stamp(p)for p in[current_wave,current_words,alignment_file]},
            **{entry['actualOwned']['path']:entry['actualOwned']for entry in mapping.values()}}
        if current.get('actualRetainedUnchangedAnimationSource')is not None:
            path=Path(current['actualRetainedUnchangedAnimationSource']);versions[str(path)]=_stamp(path)
        versions.pop(str(paths['selection'].resolve()),None)
        current['actualSourceFileVersions']=versions;sources.update(versions);rows.append({'page':pid,'actualMath':current})
    record={'actualFinalAudioRetimingVersion':'final-sync-v3','actualOperationId':plan['actualOperationId'],'actualCurrentTaskId':task['id'],'actualCode':code,
        'actualReviewPhase':'current_selected_speech','actualPerPageSources':rows,'actualSourceFileVersions':sources,
        'actualProductionFileVersions':produced,'actualFullPcmClock':str(clock_file),'actualPreviewVersionsUnchanged':True,
        'actualDeferredMutableSelectionExcludedFromReviewVersions':str(paths['selection'])}
    for name,version in preview['actualSourceFileVersions'].items():
        if _stamp(name)!=version:raise ValueError('A preview dependency was changed during current binding.')
    return request_qualified_current_math_review(runner,task,root,plan,record,gateway)


def _same_component_bytes(left,right):
    from .mooc_qualified_revision_assets import _same
    return _same(left,right)
