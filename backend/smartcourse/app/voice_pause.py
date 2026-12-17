"""Non-destructive attenuation of explicitly reviewed breathing intervals."""
import math
import numpy as np

def soften_breaths(pcm,sample_rate,spans,reduction_db=10,fade_ms=35):
    if pcm.ndim not in (1,2) or pcm.dtype!=np.int16 or not sample_rate>0:
        raise ValueError('输入必须是有采样率的 PCM16 音轨')
    if not all(math.isfinite(x) and x>0 for x in (fade_ms,reduction_db)):
        raise ValueError('淡化时长和衰减量必须为正数')
    out=pcm.copy()
    edge=round(fade_ms*sample_rate/1000)
    floor=10**(-reduction_db/20)
    ramp=np.sin(np.linspace(0,np.pi/2,edge))**2
    previous=0
    for start,end in spans:
        left,right=round(start*sample_rate),round(end*sample_rate)
        if not previous<=left<right<=len(pcm) or right-left<2*edge or edge<2:
            raise ValueError('呼吸声时间范围越界、重叠或缺少过渡时间')
        gain=np.full(right-left,floor)
        gain[:edge]=1-(1-floor)*ramp
        gain[-edge:]=gain[:edge][::-1]
        if out.ndim==2:gain=gain[:,None]
        out[left:right]=np.rint(pcm[left:right]*gain).astype(np.int16)
        previous=right
    return out


def attenuate_peaks(pcm,rate,measured,threshold_db=-.5,target_db=-1.5):
    """Shape gain around real peak events at the native rate and the QA rate."""
    if pcm.dtype!=np.int16 or pcm.ndim!=1 or not rate>0 or not target_db<threshold_db<0:
        raise ValueError('需要单声道 PCM16、有效采样率和低于告警阈值的目标')
    threshold=10**(threshold_db/20)
    target=10**(target_db/20)
    gain=np.ones(len(pcm),dtype='float32')
    attack=round(.015*rate)
    release=round(.06*rate)
    hold=round(.005*rate)
    for sr,x in [(rate,pcm.astype('float32')/32768),*measured]:
        if sr<=0 or abs(len(x)/sr-len(pcm)/rate)>.05 or not np.isfinite(x).all():
            raise ValueError('峰值测量与目标音轨时间不一致')
        indices=np.flatnonzero(np.abs(x)>threshold)
        if not len(indices):continue
        for group in np.split(indices,np.flatnonzero(np.diff(indices)>sr*.04)+1):
            first=round(group[0]*rate/sr)-hold
            last=round(group[-1]*rate/sr)+hold
            lo=max(first-attack,0)
            hi=min(last+release+1,len(gain))
            pos=np.arange(lo,hi)
            fraction=np.clip(np.maximum((first-pos)/attack,(pos-last)/release),0,1)
            depth=target/np.abs(x[group]).max()
            env=depth+(1-depth)*(.5-.5*np.cos(np.pi*fraction))
            np.minimum(gain[lo:hi],env,out=gain[lo:hi])
    return np.rint(pcm*gain).astype(np.int16),gain
