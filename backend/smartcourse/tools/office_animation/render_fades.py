#!/usr/bin/env python3
"""CPU exporter for the timed picture-layer fade subset of OOXML PresentationML."""
import argparse,os,subprocess
from pathlib import Path
from io import BytesIO
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn

def render(deck,num,seconds,fps,width,height,output):
    doc=Presentation(deck);slide=doc.slides[num-1];timing=slide._element.find(qn('p:timing'))
    if timing is None or slide._element.find(qn('p:transition')) is not None:
        raise ValueError('Expected a timed slide without transitions')
    allowed={'timing','tnLst','par','cTn','stCondLst','cond','childTnLst','animEffect','cBhvr','tgtEl','spTgt'}
    if any(node.tag.split('}')[-1] not in allowed for node in timing.iter()):raise ValueError('Unsupported native timing operation')
    effects={}
    for anim in timing.iter(qn('p:animEffect')):
        if anim.get('filter')!='fade' or anim.get('transition')!='in':raise ValueError('Only fade-in supported')
        target=int(next(anim.iter(qn('p:spTgt'))).get('spid'))
        duration=int(next(anim.iter(qn('p:cTn'))).get('dur'))
        start=int(next(anim.iter(qn('p:cond'))).get('delay'))
        if target in effects or duration<=0 or start<0 or start+duration>seconds*1000:raise ValueError('Invalid or repeated effect')
        effects[target]=(start,duration)
    if not effects or not set(effects).issubset({s.shape_id for s in slide.shapes}):raise ValueError('Missing native animation targets')
    layers=[]
    for s in slide.shapes:
        if s.shape_type!=MSO_SHAPE_TYPE.PICTURE or s.rotation or any([s.crop_left,s.crop_right,s.crop_top,s.crop_bottom]):raise ValueError('Only uncropped picture layers supported')
        box=[round(z*l/m) for z,l,m in zip([s.left,s.top,s.width,s.height],[width,height]*2,[doc.slide_width,doc.slide_height]*2)]
        im=Image.open(BytesIO(s.image.blob)).convert('RGBA').resize(tuple(box[2:]))
        layers.append((s.shape_id,box[:2],im))
    if layers[0][1]!=[0,0] or layers[0][2].size!=(width,height) or layers[0][0] in effects:raise ValueError('Static full-slide background required')
    proc=subprocess.Popen([os.environ['SMARTCOURSE_FFMPEG'],'-y','-v','error','-f','rawvideo','-s',f'{width}x{height}','-r',str(fps),'-pix_fmt','rgb24','-i','pipe:0','-threads','4','-c:v','libx264','-pix_fmt','yuv420p','-crf','15',str(output)],stdin=subprocess.PIPE)
    try:
        for i in range(round(seconds*fps)):
            frame=layers[0][2].convert('RGB')
            for target,xy,im in layers[1:]:
                alpha=im.getchannel('A')
                if target in effects:
                    start,duration=effects[target]
                    fraction=max(0,min(1,((i+1)*1000/fps-start)/duration))
                    alpha=alpha.point(lambda a:a*fraction)
                frame.paste(im,tuple(xy),alpha)
            proc.stdin.write(frame.tobytes())
    finally:proc.stdin.close()
    if proc.wait():raise RuntimeError('Native timing export failed')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for arg,kind in [('pptx',str),('slide-number',int),('duration-sec',float),('fps',int),('width',int),('height',int),('output-mp4',str)]:
        parser.add_argument('--'+arg,type=kind,required=True)
    opts=parser.parse_args()
    render(opts.pptx,opts.slide_number,opts.duration_sec,opts.fps,opts.width,opts.height,opts.output_mp4)
