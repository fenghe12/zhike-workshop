"""Complete actual current render roles before source and picture review."""
from pathlib import Path
from fractions import Fraction
import copy,json,os,subprocess


def read(p):return json.loads(Path(p).read_text())

def stamp(p):
    p=Path(p).resolve();s=p.stat();return {'path':str(p),'bytes':s.st_size,'modifiedNs':s.st_mtime_ns}

def save_exact(p,value):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():
        if read(p)!=value:raise ValueError('Retain the current record with different actual inputs: '+str(p))
    else:p.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')


def actual_frames(math):
    video=Path(math['video']).resolve();folder=video.parent/'actual-current-reviewed-state-frames';manifest=folder/'actual-frame-manifest.json'
    if manifest.exists():
        value=read(manifest)
        if value['actualSourceVideoVersion']!=stamp(video):raise ValueError('Existing state frames belong to another actual video.')
        for row in value['states']:
            if stamp(row['image'])!=row['actualFileVersion']:raise ValueError('An actual state image changed.')
        return manifest,value['states']
    if folder.exists():raise FileExistsError('Retain unfinished current state extraction; no implicit repeat.')
    folder.mkdir();events=read(math['renderedTiming'])['events'];count=math['actualDerivedCfrFrames']
    targets=[{'actionId':None,'state':'page_begin','frame':0},{'actionId':None,'state':'page_middle','frame':count//2},{'actionId':None,'state':'page_end','frame':count-1}]
    for event in events:
        if 'actualRenderStart'in event:a=round(Fraction(str(event['actualRenderStart']))*30);b=round(Fraction(str(event['actualRenderEnd']))*30)
        elif 'actualRendererStartFrame'in event:a=event['actualRendererStartFrame'];b=event['actualRendererEndFrame']
        elif 'actualStart'in event:a=round(Fraction(str(event['actualStart']))*30);b=round(Fraction(str(event['actualEnd']))*30)
        else:raise ValueError('Unknown actual executed event schema.')
        if not 0<=a<b<=count:raise ValueError('An executed mathematical event is outside the current video.')
        for name,frame in [('before',max(0,a-1)),('begin',min(count-1,a+1)),('quarter',round(a+(b-a)*.25)),('middle',round((a+b)/2)),('three_quarters',round(a+(b-a)*.75)),('after',min(count-1,b+1))]:targets.append({'actionId':event['id'],'state':name,'frame':frame})
    frames=sorted({r['frame']for r in targets});version=stamp(video);expression='+'.join('eq(n\\,'+str(n)+')'for n in frames)
    command=[os.environ['SMARTCOURSE_FFMPEG'],'-nostdin','-v','error','-i',str(video),'-vf','select='+expression,'-fps_mode','vfr','-frames:v',str(len(frames)),'-compression_level','3',str(folder/'sequence-%03d.png')]
    with(folder/'actual-single-pass-extraction.log').open('w')as log:subprocess.run(command,stdout=log,stderr=log,check=True)
    images=sorted(folder.glob('sequence-*.png'))
    if len(images)!=len(frames)or stamp(video)!=version:raise ValueError('Actual extraction count or source video changed.')
    mapping=dict(zip(frames,images))
    for row in targets:row.update(image=str(mapping[row['frame']]),actualFileVersion=stamp(mapping[row['frame']]))
    value={'video':str(video),'actualSourceVideoVersion':version,'actualRendererFrames':math['actualOriginalRendererFrames'],'actualPresentationFrames':count,'states':targets,'actualExtractionCommand':command,'actualManualVisualReview':'pending'}
    save_exact(manifest,value);return manifest,targets


def complete_current_review_record(root,plan,record):
    if plan.get('actualDerivedPronunciationVersion')is None:return record
    if plan['actualDerivedPronunciationVersion']!='p6-pronunciation-v2':raise ValueError('Unknown current pronunciation record version.')
    result=copy.deepcopy(record);root=Path(root).resolve()
    for row in result['actualPerPageSources']:
        item=next(v for v in plan['pages']if v['page']==row['page'])
        if item.get('actualGenerateWholePageAvatar')is not True:continue
        math=row['actualMath'];producer=Path(math['actualOwnedSourceCopyMap']['video']['actualOriginal']['path']).parent/'actual-produced-native-math.json'
        if not producer.resolve().is_relative_to(root):raise ValueError('The actual producer record belongs to another task.')
        produced=read(producer)
        if(produced['actualProducerAgent']!='/root' or produced['actualCanonicalPage']!=item['actualCurrentJointPage']or produced['actualRecipe']!=item['actualMathSource']):raise ValueError('Actual current producer identity, page or recipe differs.')
        for name,version in produced['actualProductionFileVersions'].items():
            if stamp(name)!=version:raise ValueError('A real current renderer output changed.')
        frames,states=actual_frames(math);scene={'schemaVersion':'actual-qualified-native-cairo-scene-v1','sceneId':math['unitId'],'title':item['actualCurrentJointPage']['title'],'objects':copy.deepcopy(item['actualCurrentJointPage']['visualObjects']),'steps':[{'id':a['id'],'cue':a['triggerText'],'objectIds':copy.deepcopy(a['objectIds'])}for a in item['actualCurrentJointPage']['actions']],'actualProgram':{'source':math['source'],'className':item['actualMathSource']['className'],'renderer':'cairo','actualRendererNewlyExecuted':True,'actualOriginalResult':math['actualOriginalResult']},'claims':copy.deepcopy(item['actualCurrentJointPage']['claims']),'sourceRefs':copy.deepcopy(item['actualCurrentJointPage'].get('sourceIds',[]))}
        declaration=Path(math['video']).parent/'actual-native-scene-declaration-current-source.json';save_exact(declaration,scene)
        files=[producer,frames,declaration,Path(__file__).resolve(),*[Path(r['image'])for r in states]];versions={str(p.resolve()):stamp(p)for p in files}
        math.update(result=str(producer),frameManifest=str(frames),actualNativeSceneDeclaration=str(declaration),
            actualRendererExecutedDuringBinding=False,actualAdditionalRendererCallsInThisRecordAssembly=0,
            actualRendererExecutionScope='Existing earlier main-session real native render; this record assembly adds actual source roles and frame extractions without reexecuting the renderer',
            actualEarlierCurrentNativeRenderRecord=stamp(producer))
        math['actualSourceFileVersions'].update(versions);math['actualProductionFileVersions'].update({str(p.resolve()):stamp(p)for p in[frames,declaration,*[Path(r['image'])for r in states]]});result['actualSourceFileVersions'].update(versions);result['actualProductionFileVersions'].update(math['actualProductionFileVersions'])
    return result
