"""Deterministic OOXML, caption and decoded media checks."""
import os,json,time,re,zipfile,math
from pathlib import Path
import numpy as np
from .pptx_animation_compiler import P,A,page_parts,xml,tag
from .mooc_risk_qa import risk,intervals
from concurrent.futures import ThreadPoolExecutor

def overlap(a,b):
    return max(0,min(a[0]+a[2],b[0]+b[2])-max(a[0],b[0]))*max(0,min(a[1]+a[3],b[1]+b[3])-max(a[1],b[1]))

def shapes(deck,page,viewport=(0,0,1920,1080)):
    with zipfile.ZipFile(deck) as z:
        root=xml(z.read(page_parts(z)[page-1]));size=xml(z.read('ppt/presentation.xml')).find(P+'sldSz')
        x,y,w,h=viewport;sx=w/int(size.get('cx'));sy=h/int(size.get('cy'))
        boxes=[]
        def visit(tree,x,y,sx,sy):
            for shape in tree:
                typ=tag(shape)
                if typ not in ('grpSp','sp','pic','graphicFrame'):continue
                xf=shape.find('.//'+A+'xfrm')
                if xf is None:xf=shape.find(P+'xfrm')
                if xf is None:continue
                origin=xf.find(A+'off');extent=xf.find(A+'ext')
                left=x+int(origin.get('x'))*sx;top=y+int(origin.get('y'))*sy
                width=int(extent.get('cx'))*sx;height=int(extent.get('cy'))*sy
                if typ=='grpSp':
                    local=xf.find(A+'chOff');scale=xf.find(A+'chExt')
                    gx=width/int(scale.get('cx'));gy=height/int(scale.get('cy'))
                    visit(shape,left-int(local.get('x'))*gx,top-int(local.get('y'))*gy,gx,gy);continue
                text=''.join(n.text or '' for n in shape.iter() if tag(n)=='t')
                if typ=='sp' and not text.strip():continue
                angle=math.radians(int(xf.get('rot',0))/60000)
                rw=abs(width*math.cos(angle))+abs(height*math.sin(angle));rh=abs(height*math.cos(angle))+abs(width*math.sin(angle))
                boxes.append(dict(name=shape.find('.//'+P+'cNvPr').get('name',''),elementId=shape.find('.//'+P+'cNvPr').get('id'),text=text,kind=typ,
                                  box=[left+(width-rw)/2,top+(height-rh)/2,rw,rh]))
        visit(root.find(P+'cSld/'+P+'spTree'),x,y,sx,sy)
        return boxes

LEAK=re.compile(r'\\(?:frac|sum|begin|end|sqrt|int|left|right)\b|\$\$|\[[^\]]+\]|</?[a-zA-Z][^>]*>|\*\*[^*]+\*\*|^#{1,6}\s|\x60[^\x60]+\x60',re.M)

def structure(m,deck=None,viewport=(0,0,1920,1080),zones=None):
    out=[];last=0
    for line in m['subtitles']:
        a,b=line['start'],line['end'];t=line['text'];details={'text':t,'sentenceId':line.get('sentence_id')}
        if LEAK.search(t):out.append(risk('caption_source','P0',a,b,**details))
        if max(map(len,t.splitlines() or ['']))>26:out.append(risk('caption_length','P1',a,b,**details))
        if not .8-1e-6<=b-a<=8+1e-6:out.append(risk('caption_dwell','P1',a,b,**details))
        if a<last-1e-6 or b<=a:out.append(risk('caption_overlap','P0',a,max(b,last),**details))
        last=max(last,b)
    if deck:
        for p in m['pages']:
            i=p['pageId'];items=shapes(deck,i,viewport)
            for ix,item in enumerate(items):
                b=item['box'];x,y,w,h=b;details=dict(page=i,**item)
                def add(code,**kw):out.append(risk(code,'P0',p['start'],p['end'],**details,**kw))
                if x<-.001 or y<-.001 or x+w>1920.001 or y+h>1080.001:add('outside_canvas')
                if LEAK.search(item['text']):add('slide_source')
                for name,zone in (zones or {}).items():
                    if overlap(b,zone)>0:add('occlusion',zone=name,zoneBox=zone)
                for other in items[:ix]:
                    ob=other['box'];area=overlap(b,ob);union=w*h+ob[2]*ob[3]-area
                    roles={item['name'].split('_')[0],other['name'].split('_')[0]}
                    if roles=={'DIAGRAM','MANIM'} and all(r['kind']=='pic' and all(abs(k-v)<.01 for k,v in zip(r['box'],viewport)) for r in [item,other]):
                        continue
                    if union and area/union>.08:add('shape_overlap',other=other,iou=area/union)
    return out

def inspect_packets(video,m):
    import av
    with av.open(str(video)) as c:
        v=c.streams.video[0];a=c.streams.audio[0]
        durations=[float(s.duration*s.time_base) for s in [v,a]]+[m['subtitleTrackDuration']]
        pts=sorted(p.pts for p in c.demux(v) if p.pts is not None)
        alarms=[]
        if max(durations)-min(durations)>.0333:alarms.append(risk('duration_mismatch','P0',0,m['duration'],durations=durations))
        err=float(np.max(np.abs(np.diff(pts)*float(v.time_base)-1/30))) if len(pts)>1 else 1.
        if float(v.average_rate)!=30 or err>.001 or len(pts)!=v.frames:alarms.append(risk('pts_gap','P0',0,m['duration'],fps=float(v.average_rate),maxErrorSec=err))
        return alarms

def inspect_wave(samples,sr,m):
    out=[];n=sr//50
    blocks=samples[:len(samples)//n*n].reshape(-1,n)
    peak=np.max(np.abs(blocks),axis=1)
    if len(samples)%n:peak=np.r_[peak,np.max(np.abs(samples[len(blocks)*n:]))]
    for a,b in intervals(np.arange(len(peak))*.02,peak>10**(-.5/20),.02,.02):out.append(risk('clipping','P0',a,b,peakDbfs=float(20*np.log10(max(peak[round(a*50):round(b*50)])))))
    silent=peak<1e-7
    for a,b in intervals(np.arange(len(peak))*.02,silent,.02,2.02):
        if any(min(b,s['end'])-max(a,s['start'])>2 for s in m['sentences']):out.append(risk('dead_silence','P0',a,b))
    return out

def gate(video,m,samples,sr,**options):
    clock=time.monotonic()
    with ThreadPoolExecutor(3) as pool:
        work=[pool.submit(structure,m,**options),pool.submit(inspect_packets,video,m),pool.submit(inspect_wave,samples,sr,m)]
        alerts=[e for w in work for e in w.result()]
    return dict(alarms=alerts,elapsed=time.monotonic()-clock)
