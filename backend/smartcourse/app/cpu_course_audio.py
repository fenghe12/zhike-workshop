"""Build a common frame/sample clock from native speech and observed ASR words."""
import math,re
from pathlib import Path
import numpy as np
from .pronunciation_audio import read_pcm,write_pcm,ffmpeg_loudness

def cue_at(words,phrase):
    chars=[(ch,w['start']) for w in words for ch in w['text'] if ch.isalnum()]
    position=''.join(c for c,_ in chars).find(phrase)
    if position<0:raise ValueError('听写中缺少动作词 '+phrase)
    return chars[position][1]

def assemble_voice(records,directory,target=-21.0):
    folder=Path(directory);folder.mkdir(exist_ok=True,parents=True)
    chunks=[];pages=[];cursor=0;subs=[]
    def stamp(frame):
        ms=round(frame*1000/30)
        return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
    for index,(row,actions) in enumerate(records,1):
        samples,sr=read_pcm(row['audio'])
        if sr!=24000:raise ValueError('Expected 24kHz mono CosyVoice output')
        measured=ffmpeg_loudness(row['audio'])
        gain=min(target-float(measured['input_i']),-1.5-float(measured['input_tp']))
        data=samples.astype(float)*10**(gain/20)
        if np.abs(data).max()>=32767:raise ValueError('Speech peak exceeds PCM range')
        n=round(sr*.008);ramp=.5-.5*np.cos(np.linspace(0,np.pi,n))
        data[:n]*=ramp;data[-n:]*=ramp[::-1]
        lead=5;count=math.ceil(len(data)/800)+lead+9
        pcm=np.pad(np.rint(data).astype('<i2'),(lead*800,(count-lead)*800-len(data)))
        chunks.append(pcm)
        words=row['asrWords'];text=row['tracks']['displayText']
        cues={key:round(cue_at(words,term)*30)+lead for key,term in actions.items()}
        pages.append(dict(id=row['id'],startFrame=cursor,frames=count,actions=cues,text=text,recognized=row['asrText'],gainDb=gain,originalLufs=float(measured['input_i'])))
        parts=re.findall(r'[^，。？！；]+[，。？！；]?',text)
        positions=[];offset=0
        chars=[w['start'] for w in words for c in w['text'] if c.isalnum()]
        if len(chars)!=sum(c.isalnum() for c in text):raise ValueError('听写与字幕字符数量不同 '+text)
        for part in parts:
            positions.append(lead+round(chars[offset]*30))
            offset+=sum(c.isalnum() for c in part)
        grouped=[]
        for i,(part,at) in enumerate(zip(parts,positions)):
            if grouped and len(grouped[-1][1])+len(part)<=21:
                grouped[-1][1]+=part
            else:grouped.append([at,part])
        for i,(at,part) in enumerate(grouped):
            end=grouped[i+1][0] if i+1<len(grouped) else count-3
            subs.append(f'{len(subs)+1}\n{stamp(cursor+at)} --> {stamp(cursor+end)}\n{part}\n')
        cursor+=count
    write_pcm(folder/'full_audio.wav',np.concatenate(chunks),24000)
    (folder/'subtitles.srt').write_text('\n'.join(subs))
    return pages
