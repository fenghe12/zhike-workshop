"""Frame-accurate assembly of recorded slide motion, native speaker and phrase captions."""
import json,os,re,subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from PIL import Image,ImageDraw,ImageFont
from .mooc_risk_qa import probe_media

def execute(*args):
    subprocess.run([os.environ['SMARTCOURSE_FFMPEG'],'-nostdin','-y','-v','error',*map(str,args)],check=True)

def subtitles(timeline):
    result=[]
    for page in timeline['pages']:
        words=json.loads(Path(page['words_path']).read_text())['words']
        for row in timeline['subtitles']:
            if not page['start_time']<=row['start']<page['end_time']-1e-5:continue
            if Path(row['actualAsrPath']).resolve()!=Path(page['words_path']).resolve():raise ValueError('Unverified word clock')
            source=[words[i] for i in row['actualWordIndices']]
            line=row['text'];positions=[]
            for word in source:
                n=sum(c.isalnum() for c in word['text'])
                positions.extend(page['start_time']+word['start']+i*(word['end']-word['start'])/n for i in range(n))
            if not positions:raise ValueError('Empty speech alignment')
            total=sum(c.isalnum() for c in line);cuts=[0]
            while len(line)-cuts[-1]>31:
                i=cuts[-1];choices=[j+1 for j in range(i+9,min(i+31,len(line)-6)) if line[j] in '，。！？；：、']
                if choices:cuts.append(min(choices,key=lambda j:abs(j-i-22)))
                else:
                    # Preserve terms and numbers; a two-line caption can span a longer clause.
                    choices=[j+1 for j in range(i+31,min(i+52,len(line)-6)) if line[j] in '，。！？；：、']
                    if choices:cuts.append(choices[0])
                    elif len(line)-i<=52:break
                    else:raise ValueError('No safe caption break in '+line)
            times=[row['start']]
            for k in cuts[1:]:
                offset=round(sum(c.isalnum() for c in line[:k])*len(positions)/total)
                times.append(positions[offset])
            cuts.append(len(line));times.append(row['end'])
            for a,b,x,y in zip(cuts,cuts[1:],times,times[1:]):
                if y<=x:raise ValueError('Invalid phrase timestamp')
                result.append(dict(page=page['page_id'],id=row['id'],text=line[a:b],start=x,end=y))
    if ''.join(c['text'] for c in result)!=''.join(c['text'] for c in timeline['subtitles']):raise ValueError('Canonical text changed')
    return result

def stamp(t):
    n=round(t*1000)
    return f'{n//3600000:02}:{n//60000%60:02}:{n//1000%60:02},{n%1000:03}'

def write_srt(rows,path,offset=0):
    path.write_text('\n'.join(f"{i}\n{stamp(c['start']-offset)} --> {stamp(c['end']-offset)}\n{c['text']}\n" for i,c in enumerate(rows,1)))

def master(video,timeline,avatars,audio,titles,dest,font,*,slide_roi,focus=None):
    dest=Path(dest).resolve();dest.mkdir(parents=True,exist_ok=True)
    cues=subtitles(timeline);write_srt(cues,dest/'lecture.srt')
    if focus:
        for ident,info in focus.items():
            selected=[c for c in cues if c['id']==ident]
            cuts=info['cuts']
            if len(cuts)!=len(selected)+1 or any(y<=x for x,y in zip(cuts,cuts[1:])):raise ValueError('Incorrect phrase anchors')
            for part,start,end in zip(selected,cuts,cuts[1:]):part.update(start=start,end=end)
        if any(a['end']>b['start']+.001 for a,b in zip(cues,cues[1:])):raise ValueError('Overlapping subtitles')
        write_srt(cues,dest/'lecture.srt')
    (dest/'phrases.json').write_text(json.dumps(cues,ensure_ascii=False,indent=2))
    def page_clip(page):
        i=page['page_id'];start=round(page['start_time']*30);count=round(page['end_time']*30)-start
        avatar=Path(avatars)/f'page_{i:03}.mp4'
        stream=next(x for x in probe_media(avatar)['streams'] if x['codec_type']=='video')
        if abs(int(stream['nb_frames'])-count)>1:raise ValueError('Page clock mismatch')
        image=Image.new('RGB',(1920,1080),'#f3f6f8');pen=ImageDraw.Draw(image)
        def label(x,y,text,size,color,anchor='lm'):
            pen.text((x,y),text,font=ImageFont.truetype(str(font),size,index=2),fill=color,anchor=anchor)
        pen.rounded_rectangle((1430,37,1896,811),20,fill='white')
        label(1663,108,'人工智能入门',38,'#16334a','mm')
        pen.line((1480,164,1846,164),fill='#007e78',width=4)
        label(1663,699,f'第 {i:02} 页  /  {len(titles):02}',25,'#526a7a','mm')
        label(1663,756,titles[i-1],31,'#174657','mm')
        pen.line((29,846,1893,846),fill='#c4d8dc',width=5)
        for j in range(len(titles)):
            x=29+187*j
            pen.line((x,846,x+178,846),fill=('#008079' if j<i else '#d1dfe5'),width=6)
        background=dest/f'background-{i}.png';image.save(background)
        srt=dest/f'page-{i}.srt'
        write_srt([c for c in cues if c['page']==i],srt,start/30)
        x,y,w,h=slide_roi
        source_args=[];stage='panel';layers=[]
        for index,(ident,info) in enumerate((focus or {}).items()):
            if info['page']!=i:continue
            for at,path in info['cards']:
                number=3+len(layers)
                source_args.extend(['-i',str(path)])
                left=at-start/30;right=info['end']-start/30
                layers.append(f"[{stage}][{number}:v]overlay=1448:206:enable='gte(t,{left})*lt(t,{right})'[focus{number}]")
                stage=f'focus{number}'
        graph=(f'[0:v]crop={w}:{h}:{x}:{y},scale=1376:774:flags=lanczos,setsar=1,setpts=PTS-STARTPTS[slide];'
               '[1:v]scale=430:430:flags=lanczos,setsar=1,setpts=PTS-STARTPTS[teacher];'
               '[2:v][slide]overlay=26:37:shortest=1[panel0];[panel0][teacher]overlay=1448:206:eof_action=repeat[panel];'
               +''.join(layer+';' for layer in layers)+f"[{stage}]subtitles=filename='{srt}':force_style='FontName=Noto Sans CJK SC,FontSize=13,PrimaryColour=&H00483214,Outline=0,Shadow=0,Alignment=2,MarginV=22,MarginL=31,MarginR=31'[v]")
        out=dest/f'page-{i}.mp4'
        execute('-filter_complex_threads',2,'-ss',start/30,'-threads',2,'-i',video,'-threads',2,'-i',avatar,'-loop',1,'-framerate',30,'-i',background,*source_args,'-filter_complex',graph,'-map','[v]','-frames:v',count,'-an','-threads',4,'-c:v','libx264','-crf',16,'-preset','veryfast','-pix_fmt','yuv420p',out)
        if int(probe_media(out)['streams'][0]['nb_frames'])!=count:raise ValueError('Incomplete page output')
        print('page',i,count,flush=True)
        return out
    with ThreadPoolExecutor(4) as pool:parts=list(pool.map(page_clip,timeline['pages']))
    index=dest/'pages.txt';index.write_text(''.join(f'file {p.name}\n' for p in parts))
    execute('-f','concat','-safe',1,'-i',index,'-i',audio,'-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-b:a','192k','-movflags','+faststart',dest/'lecture.mp4')
