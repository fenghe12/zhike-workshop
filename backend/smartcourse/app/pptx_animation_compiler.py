"""Compile native PresentationML timing and LibreOffice-rendered layers to a frame clock."""
import copy,json,math,os,re,subprocess,zipfile,uuid,shutil,io
from pathlib import Path
from lxml import etree as ET
from PIL import Image,ImageSequence
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from .dynamic_slide_capture import capture_dynamic_slide
P='{http://schemas.openxmlformats.org/presentationml/2006/main}'
A='{http://schemas.openxmlformats.org/drawingml/2006/main}'
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
def tag(e):return ET.QName(e).localname
def xml(blob):return ET.fromstring(blob,parser=ET.XMLParser(resolve_entities=False,no_network=True))
def page_parts(z):
    doc=xml(z.read('ppt/presentation.xml'));rels=xml(z.read('ppt/_rels/presentation.xml.rels'))
    targets={r.get('Id'):r.get('Target') for r in rels}
    return [(t.lstrip('/') if t.startswith('/') else 'ppt/'+t) for t in (targets[x.get(R+'id')] for x in doc.find(P+'sldIdLst'))]
def inspect_deck(deck):
    with zipfile.ZipFile(deck) as z:
        issues=[]
        for i,part in enumerate(page_parts(z),1):
            for e in xml(z.read(part)).iter():
                if tag(e) in ('morph','scene3d','sp3d'):issues.append(dict(page=i,effect=tag(e)))
        return issues

def path_segments(value):
    tokens=re.findall(r'[a-zA-Z]|[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?',value)
    out=[];i=0
    while i<len(tokens):
        op=tokens[i].upper();i+=1
        if op=='E':break
        if op not in 'MLCZ':raise ValueError('Unsupported motion path operation '+op)
        n={'M':2,'L':2,'C':6,'Z':0}[op]
        coords=[float(tokens[i+j])*(1920 if j%2==0 else 1080) for j in range(n)]
        out.append([op,*coords]);i+=n
    if not out or out[0][0]!='M':raise ValueError('Motion path must begin with M')
    return out

def compile_tree(slide,bindings,page):
    timing=slide.find(P+'timing');effects=[];click=0
    def visit(node,base,prior,group,opts):
        nonlocal click
        kind=tag(node);attrs=dict(opts)
        if kind=='cTn':
            mode=node.get('nodeType')
            if mode=='clickEffect':
                if click>=len(bindings):raise ValueError(f'Page {page}: missing click binding {click+1}')
                link=bindings[click];click+=1;base=float(link['timeSec']);attrs['binding']=link;attrs['trigger']=mode
            elif mode=='withEffect':base=group;attrs['trigger']=mode
            elif mode=='afterEffect':base=prior;attrs['trigger']=mode
            delay=node.find(P+'stCondLst/'+P+'cond')
            if delay is not None and delay.get('delay','0')!='indefinite':base+=float(delay.get('delay','0'))/1000
            for field in ['dur','accel','decel','repeatCount','autoRev']:
                if node.get(field) is not None:attrs[field]=node.get(field)
        if kind in ['animEffect','animMotion','animScale','animRot','anim']:
            target=node.find('.//'+P+'spTgt');ct=node.find(P+'cBhvr/'+P+'cTn')
            if target is None or ct is None:raise ValueError('Incomplete native animation target')
            attrs.update(ct.attrib);cond=ct.find(P+'stCondLst/'+P+'cond')
            if cond is not None:base+=float(cond.get('delay',0))/1000
            raw_dur=attrs.get('dur')
            if raw_dur is None or str(raw_dur).lower()=='indefinite':raise ValueError('Invalid or indefinite animation duration')
            raw_rep=attrs.get('repeatCount',1000)
            dur=float(raw_dur)/1000;repeat=100.0 if str(raw_rep).lower()=='indefinite' else float(raw_rep)/1000
            rev=attrs.get('autoRev') in ('1','true');end=base+dur*repeat*(2 if rev else 1)
            if not 0<dur or repeat<=0 or not math.isfinite(end):raise ValueError('Invalid animation clock')
            para=target.find('.//'+P+'pRg')
            e=dict(spid=target.get('spid'),start=base,frame=round(base*30),duration=dur,end=end,repeat=repeat,reverse=rev,
                   accel=float(attrs.get('accel',0))/100000,decel=float(attrs.get('decel',0))/100000,trigger=attrs.get('trigger'),binding=attrs.get('binding'),
                   paragraph=[int(para.get('st')),int(para.get('end'))] if para is not None else None,exit=node.get('transition')=='out')
            if kind=='animEffect':
                match=re.fullmatch(r'(fade|fly|wipe|split)(?:\(([^)]+)\))?',node.get('filter',''),re.I)
                if not match:raise ValueError('Unsupported native filter '+node.get('filter',''))
                e.update(type=match[1].lower(),direction=match[2] or '')
            elif kind=='animMotion':e.update(type='motion',path=path_segments(node.get('path')))
            elif kind=='animRot':e.update(type='rotate',degrees=float(node.get('by',node.get('to','0')))/60000)
            elif kind=='animScale':
                def xy(name,default):
                    obj=node.find(P+name)
                    return [float(obj.get(k))/100000 for k in ['x','y']] if obj is not None else default
                e.update(type='scale',initial=xy('from',[1,1]),final=xy('to',xy('by',[1,1])),bounce=True)
            else:
                key=node.findtext('.//'+P+'attrName');values=[o.get('val') for o in node.iter() if tag(o)=='strVal']
                if key not in ('ppt_x','ppt_y') or not values:raise ValueError('Unsupported native property '+str(key))
                value=values[-1] if e['exit'] else values[0]
                e.update(type='fly',direction=('left' if '-' in value else 'right') if key=='ppt_x' else ('up' if '-' in value else 'down'))
            effects.append(e);return base,end
        if kind in ['animClr','animSkew','cmd','set'] and kind!='set':raise ValueError('Unsupported behavior '+kind)
        last=prior;group_start=group;first=None;finish=base
        for child in node:
            if tag(child) in ('stCondLst','endCondLst','prevCondLst','nextCondLst','iterate','endSync','tgtEl','extLst'):continue
            child_start,child_end=visit(child,last if kind=='seq' else base,last,group_start,attrs)
            if child_start is not None:
                if first is None:first=child_start
                group_start=child_start;last=child_end;finish=max(finish,child_end)
        return first,finish
    if timing is not None:visit(timing,0,0,0,{})
    return effects

def _one_deck(src,part,slide,path,page):
    with zipfile.ZipFile(src) as z,zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as w:
        pres=xml(z.read('ppt/presentation.xml'));ids=pres.find(P+'sldIdLst')
        for i,e in enumerate(list(ids),1):
            if i!=page:ids.remove(e)
        for n in z.namelist():
            value=ET.tostring(slide) if n==part else ET.tostring(pres) if n=='ppt/presentation.xml' else z.read(n)
            w.writestr(n,value)

def _raster(path):
    parent=path.parent;profile=parent/('profile-'+path.stem)
    soffice=os.environ.get('SMARTCOURSE_SOFFICE') or shutil.which('soffice')
    pdftoppm=os.environ.get('SMARTCOURSE_PDFTOPPM') or shutil.which('pdftoppm')
    if not soffice or not pdftoppm:raise RuntimeError('LibreOffice (soffice) and pdftoppm are required for native PPTX rasterization')
    subprocess.run([soffice,'-env:UserInstallation='+profile.as_uri(),'--headless','--convert-to','pdf','--outdir',str(parent),str(path)],stdin=subprocess.DEVNULL,check=True,capture_output=True)
    subprocess.run([pdftoppm,'-singlefile','-scale-to-x','1920','-scale-to-y','1080','-png',str(path.with_suffix('.pdf')),str(path.with_suffix(''))],check=True)
    return np.array(Image.open(path.with_suffix('.png')).convert('RGB'))

def _layer(job):
    deck,part,page,shape_id,prg,targets,folder,stem=job
    with zipfile.ZipFile(deck) as z:s=xml(z.read(part))
    for t in list(s):
        if tag(t) in ('timing','transition'):s.remove(t)
    cs=s.find(P+'cSld');tree=cs.find(P+'spTree')
    def _prune(container):
        for sh in list(container):
            local=tag(sh)
            if local=='grpSp':
                grp_id=sh.find(P+'nvGrpSpPr/'+P+'cNvPr')
                gid=grp_id.get('id') if grp_id is not None else None
                if shape_id is None and gid in targets:container.remove(sh);continue
                if shape_id is not None and gid==shape_id:continue
                _prune(sh)
                if not any(tag(c) in ('sp','pic','cxnSp','graphicFrame','grpSp') for c in sh):container.remove(sh)
                continue
            ident=sh.find('.//'+P+'cNvPr')
            if ident is None:continue
            sid=ident.get('id')
            if (shape_id is None and sid in targets) or (shape_id is not None and sid!=shape_id):container.remove(sh);continue
            if prg is not None:
                for j,para in enumerate(sh.iter(A+'p')):
                    if not prg[0]<=j<=prg[1]:
                        for run in para.iter(A+'r'):
                            props=run.find(A+'rPr')
                            if props is None:props=ET.Element(A+'rPr');run.insert(0,props)
                            for x in list(props):
                                if tag(x).endswith('Fill'):props.remove(x)
                            ET.SubElement(props,A+'noFill')
    _prune(tree)
    path=folder/(stem+'.pptx')
    if shape_id is None:
        _one_deck(deck,part,s,path,page);_raster(path);return dict(file=stem+'.png',spid=None,box=[0,0,1920,1080])
    s.set('showMasterSp','0')
    def background(color):
        old=cs.find(P+'bg')
        if old is not None:cs.remove(old)
        bg=ET.Element(P+'bg');props=ET.SubElement(bg,P+'bgPr');fill=ET.SubElement(props,A+'solidFill')
        ET.SubElement(fill,A+'srgbClr',val=color);cs.insert(0,bg)
    layers=[]
    for color in ['000000','FFFFFF']:
        background(color);tmp=folder/(stem+'-'+color+'.pptx');_one_deck(deck,part,s,tmp,page);layers.append(_raster(tmp).astype(np.float32))
    black,white=layers
    alpha=np.clip(255-np.median(white-black,axis=2),0,255)
    rgb=np.clip(black*255/np.maximum(alpha[:,:,None],1),0,255)
    result=Image.fromarray(np.rint(np.dstack([rgb,alpha])).astype('uint8'))
    bounds=result.getbbox()
    if not bounds:raise ValueError('Empty LibreOffice layer '+shape_id)
    if bounds==(0,0,1920,1080):raise ValueError('Opaque unisolated layer '+shape_id)
    result.save(folder/(stem+'.png'))
    bg=cs.find(P+'bg');props=bg.find(P+'bgPr');props.clear();ET.SubElement(props,A+'noFill')
    _one_deck(deck,part,s,path,page)
    return dict(file=stem+'.png',spid=shape_id,box=list(bounds),paragraph=prg)

def compile_page(deck,page,folder,bindings,duration):
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=True)
    unsupported=[r for r in inspect_deck(deck) if r['page']==page]
    if unsupported:raise ValueError(json.dumps(unsupported))
    with zipfile.ZipFile(deck) as z:
        part=page_parts(z)[page-1];s=xml(z.read(part));pres=xml(z.read('ppt/presentation.xml')).find(P+'sldSz')
        if abs(int(pres.get('cx'))/int(pres.get('cy'))-16/9)>.001:raise ValueError('Native player requires 16:9')
        fx=compile_tree(s,bindings,page);by_id={}
        for e in fx:by_id.setdefault(e['spid'],[]).append(e)
        rels=xml(z.read('ppt/slides/_rels/'+Path(part).name+'.rels'))
        targets={rel.get('Id'):rel.get('Target') for rel in rels if rel.get('TargetMode')!='External'}
        media=[];order=[]
        def _collect_shapes(container):
            for sh in container:
                if tag(sh)=='grpSp':
                    grp_id=sh.find(P+'nvGrpSpPr/'+P+'cNvPr')
                    if grp_id is not None and grp_id.get('id'):order.append(grp_id.get('id'))
                    _collect_shapes(sh);continue
                ident=sh.find('.//'+P+'cNvPr')
                if ident is None:continue
                sid=ident.get('id');order.append(sid)
                refs=[targets[v] for n in sh.iter() for k,v in n.attrib.items() if k.startswith(R) and v in targets and targets[v].lower().endswith(('.gif','.mp4'))]
                if not refs:continue
                ref=next((x for x in refs if x.lower().endswith('.mp4')),refs[0])
                blob=z.read('ppt/media/'+Path(ref).name)
                xf=sh.find('.//'+A+'xfrm');off,ext=xf.find(A+'off'),xf.find(A+'ext')
                box=[round(int(v)*size/int(pres.get(k))) for v,size,k in [(off.get('x'),1920,'cx'),(off.get('y'),1080,'cy'),(ext.get('cx'),1920,'cx'),(ext.get('cy'),1080,'cy')]]
                prefix='media-'+sid;src=folder/(prefix+Path(ref).suffix);src.write_bytes(blob)
                ff=os.environ.get('FF') or os.environ.get('SMARTCOURSE_FFMPEG') or shutil.which('ffmpeg')
                subprocess.run([ff,'-nostdin','-y','-v','error','-i',str(src),'-vf',f'fps=30,scale={box[2]}:{box[3]}','-threads','2',str(folder/(prefix+'-%05d.png'))],check=True)
                frames=sorted(x.name for x in folder.glob(prefix+'-*.png'))
                if not frames:raise ValueError('Unusable embedded stream')
                media.append(dict(spid=sid,rect=box,frames=frames,loop=ref.lower().endswith('.gif')))
        _collect_shapes(s.find(P+'cSld/'+P+'spTree'))
        ids=set(by_id)|{x['spid'] for x in media}
        if ids-set(order):raise ValueError('Missing animation target')
        jobs=[(deck,part,page,None,None,ids,folder,'background')]
        for sid in order:
            if sid not in by_id or any(m['spid']==sid for m in media):continue
            for prg in dict.fromkeys(tuple(e['paragraph']) if e['paragraph'] else None for e in by_id[sid]):
                jobs.append((deck,part,page,sid,prg,ids,folder,'layer-'+str(len(jobs))))
    with ThreadPoolExecutor(4) as pool:layers=list(pool.map(_layer,jobs))
    # Resolve subpixel quantization against an independent LibreOffice rendering.
    # Only edge rounding is corrected. Never replace missing shapes or mismatched layouts.
    if len(layers)>1:
        _one_deck(deck,part,s,folder/'reference.pptx',page)
        reference=_raster(folder/'reference.pptx').astype(np.int32)
        backdrop=np.array(Image.open(folder/'background.png').convert('RGB'),dtype=np.int32)
        for layer in layers[1:]:
            image=Image.open(folder/layer['file']).convert('RGBA')
            l,t,r,b=layer['box'];rgba=np.array(image.crop((l,t,r,b)),dtype=np.int32)
            bg=backdrop[t:b,l:r];target=reference[t:b,l:r]
            alpha=rgba[:,:,3:4];color=rgba[:,:,:3]
            composed=(color*alpha+bg*(255-alpha)+127)//255
            eligible=(alpha[:,:,0]>0)&(abs(composed-target).max(2)<=3)
            for inc in (0,1,2,3):
                a0=np.minimum(alpha+inc,255)
                best=np.clip(np.rint((255*target-(255-a0)*bg)/np.maximum(1,a0)),0,255).astype(np.int32)
                exact=eligible&np.all((best*a0+bg*(255-a0)+127)//255==target,axis=2)
                color[exact]=best[exact];alpha[exact]=a0[exact];eligible[exact]=False
            image.paste(Image.fromarray(rgba.astype(np.uint8)),(l,t));image.save(folder/layer['file'])
    ir=dict(page=page,duration=duration,fps=30,layers=layers,effects=fx,media=media,zOrder=order,bindings=bindings)
    (folder/'animation-ir.json').write_text(json.dumps(ir,ensure_ascii=False,indent=2))
    return ir

def record(ir,folder,output,*,start=0,end=None):
    folder=Path(folder).resolve();out=Path(output).resolve()
    start_frame=round(start*30);end_frame=round((end if end is not None else ir['duration'])*30)
    if start_frame<0 or not start_frame<end_frame<=round(ir['duration']*30):raise ValueError('Invalid recording range')
    data={**ir,'frameOffset':start_frame}
    page=folder/'player.html';page.write_text(Path(__file__).with_name('pptx_player.html').read_text().replace('__IR__',json.dumps(data).replace('<','\\u003c')))
    cues=[dict(cueId=f"step-{i}",timeSec=c['timeSec']-start,payload=c) for i,c in enumerate(ir['bindings']) if start<=c['timeSec']<end_frame/30]
    return capture_dynamic_slide(page.as_uri(),(end_frame-start_frame)/30,cues,out,out.with_suffix('.telemetry.json'))
