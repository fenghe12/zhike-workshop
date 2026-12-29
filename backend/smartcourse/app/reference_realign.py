"""Correct constant mux delay against an independently retained, time-bound narration."""
import json,subprocess,os
from pathlib import Path
import numpy as np
from scipy.signal import correlate,correlation_lags

def read_track(source, start, seconds, rate):
    raw=subprocess.check_output([os.environ['SMARTCOURSE_FFMPEG'],'-v','error','-nostdin','-ss',str(start),'-i',str(source),'-t',str(seconds),'-vn','-ar',str(rate),'-ac','1','-f','f32le','pipe:1'])
    return np.frombuffer(raw,dtype='<f4')

def align_to_narration(video,narration,source_start,output,*,start,end):
    from .mooc_risk_qa import probe_media
    duration=float(next(x for x in probe_media(video)['streams'] if x['codec_type']=='video')['duration'])
    if not 0<=start<end<=duration+.00001:raise ValueError('Invalid repair interval')
    rate=48000
    actual=read_track(video,0,duration,rate).copy()
    ref=read_track(narration,source_start,duration,rate)
    a,b=round(start*rate),round(end*rate)
    if min(len(actual),len(ref))<b:raise ValueError('Source clock is incomplete')
    lags=[];scores=[]
    for chunk in np.array_split(np.arange(a,b),max(1,int((end-start)/5))):
        original=ref[chunk];observed=actual[chunk]
        if np.mean(original**2)<1e-6:continue
        corr=correlate(observed,original,mode='full',method='fft')
        lag=int(correlation_lags(len(observed),len(original))[np.argmax(corr)])
        if abs(lag)>=len(chunk)/2:raise ValueError('Offset cannot be verified')
        i=max(lag,0);j=max(-lag,0);length=len(chunk)-abs(lag)
        left=observed[i:i+length];right=original[j:j+length]
        score=float(np.dot(left,right)/max(1e-12,np.linalg.norm(left)*np.linalg.norm(right)))
        scores.append(min(1.0,score));lags.append(lag)
    if not lags or min(scores)<.97 or np.ptp(lags)>rate*.002:
        raise ValueError('No stable matching retained narration; manual review required')
    lag=int(np.median(lags))
    indices=np.arange(a,b)+lag;valid=(indices>=a)&(indices<b)
    new=ref[a:b].copy();new[valid]=actual[indices[valid]]
    # Blend the join between displaced samples and missing material from the verified master.
    width=min(round(.015*rate),len(new)//2)
    mix=np.sin(np.linspace(0,np.pi/2,width))**2
    if lag>0:new[-lag-width:-lag]=new[-lag-width:-lag]*(1-mix)+ref[b-lag-width:b-lag]*mix
    elif lag<0:new[-lag:-lag+width]=new[-lag:-lag+width]*mix+ref[a-lag:a-lag+width]*(1-mix)
    if a:new[:width]=actual[a:a+width]*(1-mix)+new[:width]*mix
    if b<len(actual):new[-width:]=actual[b-width:b]*mix+new[-width:]*(1-mix)
    actual[a:b]=new
    subprocess.run([os.environ['SMARTCOURSE_FFMPEG'],'-y','-v','error','-i',str(video),'-f','f32le','-ar',str(rate),'-ac','1','-i','pipe:0','-map','0:v:0','-map','1:a','-c:v','copy','-c:a','alac',str(output)],input=actual.astype('<f4').tobytes(),check=True)
    return dict(sampleRate=rate,lagSamples=lag,offsetSeconds=-lag/rate,restoredSamples=int((~valid).sum()),correlations=scores,sourceStartSec=source_start,source=str(narration))
