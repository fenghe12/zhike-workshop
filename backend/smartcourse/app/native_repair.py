"""Revision-local OOXML edits and lossless decoded frame replacement."""
from pathlib import Path
import os,json,subprocess,copy,zipfile,uuid,re,shutil
from .pptx_animation_compiler import page_parts,xml,tag,P,A,ET,compile_page,record
from .lesson_manifest import load,commit

def parse_slide(text):
    change=re.search(r'把(?:页面上|课件上|标题中|幻灯片上)?\s*[“"]?([^\s”"]+?)[”"]?\s*(?:改成|改为|替换为)\s*[“"]?([^\s并，。；”"]+)',text)
    timing=re.search(r'(弹跳|缩放|旋转|淡入|飞入|擦除|路径)(?:动画)?\s*(提前|延后|延迟)\s*([0-9]+(?:\.[0-9]+)?)\s*(毫秒|秒|ms|s)',text)
    result={}
    if change:result.update(oldText=change[1],newText=change[2])
    if timing:
        result.update(effect=timing[1],deltaSeconds=float(timing[3])*(-1 if timing[2]=='提前' else 1)/ (1000 if timing[4] in ('毫秒','ms') else 1))
    if not result:raise ValueError('请指定原文及新文字或动画名称、方向和时间')
    return result

def edit_deck(deck,page,params,output):
    with zipfile.ZipFile(deck) as z:
        part=page_parts(z)[page-1];s=xml(z.read(part))
        if 'oldText' in params:
            hits=[e for e in s.iter(A+'t') if params['oldText'] in (e.text or '')]
            if len(hits)!=1 or hits[0].text.count(params['oldText'])!=1:raise ValueError('Text edit must have a unique native target')
            hits[0].text=hits[0].text.replace(params['oldText'],params['newText'])
        if 'deltaSeconds' in params:
            key={'弹跳':'animScale','缩放':'animScale','旋转':'animRot','路径':'animMotion','淡入':'fade','飞入':'fly','擦除':'wipe'}[params['effect']]
            targets=[e for e in s.iter() if tag(e)==key or (tag(e)=='animEffect' and e.get('filter','').startswith(key) and e.get('transition')!='out')]
            if len(targets)!=1:raise ValueError('Animation edit requires a unique effect')
            node=next((e for e in targets[0].iterancestors(P+'cTn') if e.get('nodeType') in ('clickEffect','afterEffect','withEffect')),None)
            if node is None:raise ValueError('Missing animation clock')
            condition=node.find(P+'stCondLst/'+P+'cond')
            if condition is None:raise ValueError('Missing animation delay')
            ms=int(condition.get('delay',0))+round(1000*params['deltaSeconds'])
            if ms<0:raise ValueError('Requested shift precedes the trigger')
            # Preserve the relative clock of siblings sharing this click.
            siblings=node.getparent()
            for sibling in siblings.itersiblings():
                other=sibling.find(P+'cTn')
                if other is None or other.get('nodeType')!='withEffect':break
                relative=other.find(P+'stCondLst/'+P+'cond')
                if relative is None:raise ValueError('Missing sibling delay')
                adjusted=int(relative.get('delay',0))-round(params['deltaSeconds']*1000)
                if adjusted<0:raise ValueError('Cannot preserve sibling timeline')
                relative.set('delay',str(adjusted))
                break
            condition.set('delay',str(ms))
        with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as dst:
            for n in z.namelist():dst.writestr(n,ET.tostring(s) if n==part else z.read(n))

def replace_frames(source,clip,output,start,end,rect):
    x,y,w,h=map(int,rect);first=round(start*30);last=round(end*30)
    if first<0 or first>=last or x<0 or y<0 or x+w>1920 or y+h>1080 or any(i%2 for i in [x,y,w,h]):raise ValueError('Invalid YUV420 replacement region')
    graph=(f'[1:v]scale={w}:{h}:flags=lanczos,format=yuv420p,setpts=PTS-STARTPTS+{first}/30/TB[local];'
           f"[0:v][local]overlay={x}:{y}:enable='between(n,{first},{last-1})':eof_action=pass:repeatlast=0[out]")
    subprocess.run([os.environ['SMARTCOURSE_FFMPEG'],'-nostdin','-v','error','-y','-i',str(source),'-i',str(clip),'-filter_complex',graph,'-map','[out]','-map','0:a:0','-c:a','copy','-c:v','libx264','-qp','0','-preset','veryfast','-threads','5','-pix_fmt','yuv420p',str(output)],check=True)

def repair(source,root,intent,task_id):
    root=Path(root);manifest=load(root);pages=intent['pageIds']
    if len(pages)!=1:raise ValueError('Select one native page')
    p=next(x for x in manifest['pages'] if x['pageId']==pages[0])
    a,b=intent['startSec'],intent['endSec']
    if not p['start']<=a<b<=p['end']:raise ValueError('Edit must be inside the page')
    folder=root/'native-edits'/uuid.uuid4().hex;folder.mkdir(parents=True)
    deck=(root/manifest['pptx']).resolve()
    if not deck.is_relative_to(root.resolve()):raise ValueError('Deck outside lesson')
    revised=folder/'updated.pptx'
    edit_deck(deck,p['pageId'],intent['parameters'],revised)
    links=[dict(c,timeSec=c['timeSec']-p['start']) for c in manifest['clicks'] if c['pageId']==p['pageId']]
    ir=compile_page(revised,p['pageId'],folder/'layers',links,p['end']-p['start'])
    record(ir,folder/'layers',folder/'patch.mp4',start=a-p['start'],end=b-p['start'])
    result=folder/'course.mp4'
    replace_frames(source,folder/'patch.mp4',result,a,b,manifest['slideRect'])
    manifest.update(taskId=task_id,previousRevision=manifest['revision'],revision=uuid.uuid4().hex,pptx=str(revised.relative_to(root)),video=str(result.relative_to(root)))
    p['animationIR']=str((folder/'layers/animation-ir.json').relative_to(root))
    p['actions']=[dict(type=e['type'],timeSec=e['start']+p['start'],spid=e['spid']) for e in ir['effects']]
    commit(root,manifest)
    return result
