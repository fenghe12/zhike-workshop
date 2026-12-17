"""Render a same-text pronunciation edit with original word-timed avatar frames."""
from pathlib import Path
import json,os,subprocess
import cv2
import numpy as np
from .pronunciation_audio import read_pcm,write_pcm,locate_sentences,retime_subtitles,subtitle_body,ffmpeg_loudness

def acoustic_clock(original,replacement,rate,start,anchors):
    """Estimate a monotonic local time warp from spectral envelopes and word anchors."""
    from python_speech_features import mfcc
    from scipy.spatial.distance import cdist
    from scipy.ndimage import gaussian_filter1d
    def features(samples):
        f=mfcc(samples.astype(float),samplerate=rate,winlen=.025,winstep=.01,numcep=16,nfft=1024)
        return (f-f.mean(0))/(f.std(0)+1e-6)
    a,b=features(replacement),features(original)
    costs=cdist(a,b,'euclidean')
    new=np.arange(len(a))*.01;old=np.arange(len(b))*.01
    u,v=np.transpose(anchors)
    expected=np.interp(new+start,u,v)-start
    costs+=np.abs(expected[:,None]-old[None,:])*3
    loss=np.full((len(a)+1,len(b)+1),np.inf);loss[0,0]=0
    path=np.zeros(costs.shape,np.uint8)
    for i,j in zip(*np.where(np.abs(expected[:,None]-old[None,:])<.55)):
        options=(loss[i,j],loss[i+1,j]+1.6,loss[i,j+1]+1.6)
        choice=int(np.argmin(options))
        loss[i+1,j+1]=costs[i,j]+options[choice]
        path[i,j]=choice
    if not np.isfinite(loss[-1,-1]):raise RuntimeError('No acoustic alignment path')
    i,j=len(a)-1,len(b)-1;points=[]
    while i>=0 and j>=0:
        points.append((new[i],old[j]));choice=path[i,j]
        i-=int(choice!=1);j-=int(choice!=2)
    x,y=np.transpose(points[::-1]);mapped=gaussian_filter1d(np.interp(new,x,y),4)
    return np.r_[start,new[1:]+start,start+len(replacement)/rate],np.r_[start,mapped[1:]+start,start+len(original)/rate]

def _token_centres(words, offset):
    centres=[]
    for word in words:
        count=sum(c.isalnum() for c in word['text'])
        for i in range(count):
            centres.append(offset+word['start']+(i+.5)*(word['end']-word['start'])/count)
    return centres


def _interpolate_avatar(previous,frame,alpha,box):
    left,top,w,h=box
    first=previous[top:top+h,left:left+w]
    last=frame[top:top+h,left:left+w]
    a,b=[cv2.cvtColor(img,cv2.COLOR_BGR2GRAY) for img in (first,last)]
    flow=cv2.calcOpticalFlowFarneback(a,b,None,.5,3,13,3,5,1.1,0)
    y,x=np.mgrid[:h,:w].astype(np.float32)
    def warp(img,amount):
        return cv2.remap(img,x+amount*flow[:,:,0],y+amount*flow[:,:,1],cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT)
    blended=cv2.addWeighted(warp(first,-alpha),1-alpha,warp(last,1-alpha),alpha,0)
    mask=np.clip(np.minimum.reduce([x,y,w-1-x,h-1-y])/10,0,1)[:,:,None]
    output=(previous if alpha<.5 else frame).copy()
    roi=output[top:top+h,left:left+w]
    roi[:]=np.rint(blended*mask+roi*(1-mask)).astype(np.uint8)
    return output


def render_revision(source,speech,sentence_id,replacement,recognized,dest,*,caption_box,avatar_box=None):
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    source=Path(source).resolve();speech=Path(speech);ff=os.environ['SMARTCOURSE_FFMPEG']
    def run(*args):
        subprocess.run([ff,'-nostdin','-v','error','-y',*map(str,args)],check=True)
    rows,old,sr=locate_sentences(speech/'full_audio.wav',speech/'sentence-audio')
    idx=next(i for i,r in enumerate(rows) if r['id']==sentence_id)
    a,b=rows[idx]['startSample'],rows[idx]['endSample'];new,rate=read_pcm(replacement)
    if rate!=sr:raise ValueError('Sample rates differ')
    delta=(len(new)-(b-a))/sr;start=a/sr;end=b/sr
    audio=np.concatenate((old[:a],new,old[b:]));write_pcm(dest/'lecture.wav',audio,sr)
    proof=[]
    for row in rows:
        if row['id']==sentence_id:continue
        i,j=row['startSample'],row['endSample'];pos=i+(len(new)-(b-a) if i>=b else 0)
        equal=old[i:j].tobytes()==audio[pos:pos+j-i].tobytes()
        if not equal:raise RuntimeError(row['id'])
        proof.append(dict(sentence=row['id'],samples=j-i,identical=equal))
    timeline=json.loads((speech/'timeline.json').read_text());cue=next(c for c in timeline['subtitles'] if c['id']==sentence_id)
    words=json.loads(Path(cue['actualAsrPath']).read_text())['words']
    old_words=[words[i] for i in cue['actualWordIndices']]

    page=next(p for p in timeline['pages'] if p['start_time']<=start<p['end_time'])
    offsets=[(start,start)]
    old_centres=_token_centres(old_words,page['start_time'])
    new_centres=_token_centres(recognized,start)
    if not old_centres or len(old_centres)!=len(new_centres):
        raise ValueError('Retiming needs equal spoken character counts; use a new avatar render for wording changes')
    for y,x in zip(old_centres,new_centres):
        if offsets[-1][0]<x<end+delta and offsets[-1][1]<y<end:offsets.append((x,y))
    offsets.append((end+delta,end))
    x,y=acoustic_clock(old[a:b],new,sr,start,offsets)
    srt=(speech/'subtitles.srt').read_text()
    t1=start+recognized[0]['start'];t2=start+recognized[-1]['end']
    revised=retime_subtitles(srt,start,end,delta,canonical_sentence=cue['text'],replacement_interval=(t1,t2))
    if subtitle_body(revised)!=subtitle_body(srt):raise ValueError('Subtitle body changed')
    (dest/'subtitles.srt').write_text(revised)
    cap=cv2.VideoCapture(str(source));fps=cap.get(cv2.CAP_PROP_FPS)
    if fps!=30 or abs(cap.get(cv2.CAP_PROP_FRAME_COUNT)/fps-len(old)/sr)>1/fps:raise ValueError('Video and speech do not share the same clock')
    keys=subprocess.check_output([os.environ['SMARTCOURSE_FFPROBE'],'-v','error','-skip_frame','nokey','-select_streams','v','-show_entries','frame=pts_time','-of','csv=p=0',str(source)],text=True)
    keys=[float(k.split(',')[0]) for k in keys.splitlines() if k.strip()]
    lo=max(k for k in keys if k<min(start,cue['start'])-.15);hi=min(k for k in keys if k>max(end,cue['end'])+.15)
    if avatar_box is not None:
        x0,y0,w,h=avatar_box
        if not all(type(x) is int for x in avatar_box) or min(x0,y0)<0 or min(w,h)<32 or x0+w>cap.get(3) or y0+h>cap.get(4):
            raise ValueError('Invalid recorded avatar region')
    left,top,right,bottom=caption_box
    if (cap.get(3),cap.get(4))!=(1920,1080) or not (0<=left<right<=1920 and 0<=top<bottom<=1080):
        raise ValueError('Expected a 1080p recording with an in-frame caption box')
    def get(t):
        cap.set(cv2.CAP_PROP_POS_FRAMES,round(t*fps));ok,f=cap.read()
        if not ok:raise ValueError('No decoded frame')
        return f[top:bottom,left:right].copy()
    caption=get((cue['start']+cue['end'])/2)
    gap=(timeline['subtitles'][idx-1]['end']+cue['start'])/2
    empty=get(gap)
    if empty.mean()<190:raise ValueError('No clean subtitle gap')
    cap.set(cv2.CAP_PROP_POS_FRAMES,round(lo*fps))
    encoder=subprocess.Popen([ff,'-y','-v','error','-f','rawvideo','-s','1920x1080','-pix_fmt','bgr24','-r','30','-i','pipe:0','-an','-c:v','libx264','-crf','14','-preset','veryfast','-threads','5','-pix_fmt','yuv420p','-video_track_timescale','15360',str(dest/'patch.mp4')],stdin=subprocess.PIPE)
    current=round(lo*fps)-1
    try:
        for j in range(round((hi-lo+delta)*fps)):
            t=lo+j/fps;orig=t if t<start else float(np.interp(t,x,y)) if t<end+delta else t-delta
            target=int(np.ceil(orig*fps-1e-7)) if start<=t<end+delta else round(orig*fps)
            while current<target:
                if current>=round(lo*fps):previous=frame
                ok,frame=cap.read();current+=1
                if not ok:raise RuntimeError('Truncated video')
            output=frame.copy()
            if start<=t<end+delta and current>round(lo*fps):
                alpha=orig*fps-target+1
                if alpha>.001:
                    # Blend successive recorded frames only inside the retimed interval.
                    output=(_interpolate_avatar(previous,frame,alpha,avatar_box) if avatar_box is not None else cv2.addWeighted(previous,1-alpha,frame,alpha,0))
            if t1<=t<t2:output[top:bottom,left:right]=caption
            elif cue['start']<=orig<cue['end'] or start<=t<end+delta:output[top:bottom,left:right]=empty
            encoder.stdin.write(output.tobytes())
    finally:
        cap.release();encoder.stdin.close()
    if encoder.wait():raise RuntimeError('Encoding failed')
    for name,args in [('prefix',['-i',source,'-frames:v',round(lo*fps)]),('suffix',['-ss',hi,'-i',source])]:
        run(*args,'-map','0:v','-an','-c:v','copy',dest/(name+'.mp4'))
    (dest/'parts.txt').write_text('file prefix.mp4\nfile patch.mp4\nfile suffix.mp4\n')
    run('-f','concat','-safe',0,'-i',dest/'parts.txt','-i',dest/'lecture.wav','-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-b:a','192k','-movflags','+faststart',dest/'course.mp4')
    q=dict(avatarBox=avatar_box,sentenceId=sentence_id,originalInterval=[start,end],captionInterval=[t1,t2],deltaSec=delta,wordTimeMap=offsets,acousticClock=list(zip(x,y)),reencodedSourceSpan=[lo,hi],audioDuration=len(audio)/sr,reusedSentences=proof,subtitleBodyUnchanged=True)
    (dest/'alignment.json').write_text(json.dumps(q,indent=2))
    return q
