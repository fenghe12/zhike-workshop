"""Render a lecture page from its original slide, original avatar and aligned speech."""
import json,os,subprocess,re
from pathlib import Path
import cv2,numpy as np
from PIL import Image,ImageDraw,ImageFont
from .local_course_render import _interpolate_avatar

def render_page(slide,portrait,soundtrack,captions,alignment,output,*,duration,font_path,title):
    output=Path(output);ff=os.environ['SMARTCOURSE_FFMPEG']
    base=Image.new('RGB',(1920,1080),'#f2f6f8')
    base.paste(Image.open(slide).convert('RGB').resize((1376,774),Image.Resampling.LANCZOS),(26,45))
    pen=ImageDraw.Draw(base)
    def font(size):return ImageFont.truetype(str(font_path),size,index=2)
    pen.rounded_rectangle((1428,45,1894,819),radius=22,fill='white')
    pen.text((1661,119),title,fill='#13394c',font=font(37),anchor='mm')
    pen.line((1480,177,1840,177),fill='#158476',width=4)
    pen.text((1661,729),'任务、经验与学习',fill='#226c65',font=font(32),anchor='mm')
    base=np.asarray(base)[:,:,::-1].copy()
    cues=[];words=[]
    for part in re.split(r'\n\s*\n',Path(captions).read_text().strip()):
        parts=part.splitlines()
        def seconds(txt):
            h,m,s=txt.replace(',','.').split(':');return 3600*int(h)+60*int(m)+float(s)
        a,b=map(seconds,parts[1].split(' --> '))
        if a>=duration-.001:break
        text=''.join(parts[2:]);lines=[]
        while len(text)>37:
            split=max((j+1 for j,ch in enumerate(text[:37]) if ch in '，。；：、' and j>=17),default=34)
            lines.append(text[:split]);text=text[split:]
        lines.append(text)
        if len(lines)>3:raise ValueError('Caption exceeds three rows')
        band=Image.new('RGB',(1920,236),'#f2f6f8');d=ImageDraw.Draw(band)
        for j,line in enumerate(lines):
            d.text((960,109+(j-(len(lines)-1)/2)*61),line,font=font(43),fill='#143448',anchor='mm')
        cues.append((a,b,np.asarray(band)[:,:,::-1].copy()))
    clock=np.array(alignment['acousticClock']);a,b=alignment['originalInterval'];delta=alignment['deltaSec']
    cap=cv2.VideoCapture(str(portrait));fps=cap.get(5)
    if fps!=30 or cap.get(7)/fps<duration-1/30:raise ValueError('Source avatar clock does not cover the page')
    count=round((duration+delta)*fps)
    proc=subprocess.Popen([ff,'-y','-v','error','-f','rawvideo','-pix_fmt','bgr24','-r','30','-s','1920x1080','-i','pipe:0','-i',str(soundtrack),'-t',str(duration+delta),'-threads','6','-c:v','libx264','-crf','15','-preset','veryfast','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart',str(output)],stdin=subprocess.PIPE)
    index=-1;last=None;current=None
    try:
        for j in range(count):
            t=j/fps;u=t if t<a else float(np.interp(t,*clock.T)) if t<b+delta else t-delta
            exact=min(cap.get(7)-1,u*fps);target=int(np.ceil(exact-1e-7))
            while index<target:
                last=current;ok,current=cap.read();index+=1
                if not ok:raise RuntimeError('Missing native avatar frame')
            img=current
            if last is not None and .001<target-exact<.999:
                img=_interpolate_avatar(last,current,1-(target-exact),(0,0,current.shape[1],current.shape[0]))
            base[216:646,1446:1876]=cv2.resize(img,(430,430),interpolation=cv2.INTER_AREA)
            base[844:1080]=(248,246,242)
            for begin,end,band in cues:
                if begin<=t<end:base[844:1080]=band;break
            cv2.line(base,(26,840),(26+round(1868*j/count),840),(118,128,10),4)
            proc.stdin.write(base.tobytes())
    finally:
        cap.release();proc.stdin.close()
    if proc.wait():raise RuntimeError('Page encoding failed')
