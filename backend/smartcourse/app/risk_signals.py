"""CPU measurements for speaker, signal integrity, slide motion, OCR and hands."""
from pathlib import Path
import os,json,re,time
import cv2,numpy as np
from .mooc_risk_qa import risk,intervals,extract_audio16k
from .lesson_manifest import load

def speaker_scan(audio,rate,tracks):
    import torch,torchaudio,onnxruntime as ort,pyloudnorm as pyln
    opts=ort.SessionOptions();opts.intra_op_num_threads=3;opts.inter_op_num_threads=1
    model=ort.InferenceSession(str(Path(os.environ['SMARTCOURSE_DEEP'])/'models/campplus.onnx'),sess_options=opts,providers=['CPUExecutionProvider'])
    torch.set_num_threads(2);meter=pyln.Meter(rate);features=[];rows=[]
    for row in tracks:
        x=audio[round(row['start']*rate):round(row['end']*rate)]
        if len(x)<rate*.4:raise ValueError('Speaker span too short')
        mel=torchaudio.compliance.kaldi.fbank(torch.from_numpy(x.copy())[None],num_mel_bins=80,dither=0,sample_frequency=rate)
        f=model.run(None,{model.get_inputs()[0].name:(mel-mel.mean(0)).numpy()[None]})[0].reshape(-1)
        if np.linalg.norm(f)==0:raise ValueError('No speaker embedding')
        features.append(f/np.linalg.norm(f))
        rms=lambda z:float(10*np.log10(np.mean(z*z)+1e-12))
        w=rate//100;energy=10*np.log10(np.mean(x[:len(x)//w*w].reshape(-1,w)**2,axis=1)+1e-12)
        level=float(meter.integrated_loudness(x));snr=float(np.percentile(energy,90)-np.percentile(energy,5))
        rows.append(dict(id=row['sentence_id'],start=row['start'],end=row['end'],lufs=level if np.isfinite(level) else None,
                         tailDb=rms(x[-3*w:]),priorDb=rms(x[-12*w:-3*w]),snrProxy=snr,endValue=float(abs(x[-1]))))
    matrix=np.stack(features);mean=matrix.mean(0);cos=matrix@(mean/np.linalg.norm(mean));alarms=[]
    snr_ref=np.median([q['snrProxy'] for q in rows])
    for i,row in enumerate(rows):
        row['cosine']=float(cos[i]);a,b=row['start'],row['end']
        if cos[i]<.50:alarms.append(risk('voice_identity','P1',a,b,**{'cosine':float(cos[i]),'threshold':.50}))
        if i and row['lufs'] is not None and rows[i-1]['lufs'] is not None:
            change=row['lufs']-rows[i-1]['lufs']
            if abs(change)>2.5:alarms.append(risk('loudness_jump','P1',a,b,changeDb=change))
        if row['tailDb']>-32 and row['tailDb']>row['priorDb']-6 and row['endValue']>.01:alarms.append(risk('abrupt_tail','P1',b-.12,b,tailDb=row['tailDb']))
        if row['snrProxy']<snr_ref-12:alarms.append(risk('snr_drop','P1',a,b,contrastDb=row['snrProxy'],medianDb=float(snr_ref)))
    return rows,alarms

def ssim(a,b):
    x=a.astype('float32');y=b.astype('float32')
    mx,my=x.mean(),y.mean()
    return float((2*mx*my+6.5025)*(2*((x-mx)*(y-my)).mean()+58.5225)/((mx*mx+my*my+6.5025)*(x.var()+y.var()+58.5225)))

def hand_features(frame,detector,t):
    result=detector.process(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
    hands=[]
    h,w=frame.shape[:2]
    aspect=np.array([w,h,w],dtype=float)
    world_list=result.multi_hand_world_landmarks or [None]*len(result.multi_hand_landmarks or [])
    for marks,wmarks,side in zip(result.multi_hand_landmarks or [],world_list,result.multi_handedness or []):
        raw=np.array([(p.x,p.y,p.z) for p in marks.landmark])
        if len(raw)!=21:raise ValueError('Missing hand keypoints')
        pts=np.array([(p.x,p.y,p.z) for p in wmarks.landmark],dtype=float) if wmarks is not None and len(wmarks.landmark)==21 else raw*aspect
        scale=max(float(np.linalg.norm(pts[0]-pts[9])),float(np.linalg.norm(pts[5]-pts[17])),1e-5)
        bones=[float(np.linalg.norm(pts[j]-pts[j-1])/scale) for j in range(1,21) if j%4!=1]
        tips=[float(np.linalg.norm(pts[j]-pts[j+4])/scale) for j in [8,12,16]]
        hands.append(dict(wrist=raw[0,:2].tolist(),side=side.classification[0].label,confidence=float(side.classification[0].score),
                          landmarks=raw.tolist(),bones=bones,tipDistances=tips))
    return dict(t=t,hands=hands)

def hand_alerts(rows,step):
    alarms=[];prev_row=None;lost=0
    all_bones=[h['bones'] for row in rows for h in row['hands']]
    if not all_bones:return []
    references={side:np.median([h['bones'] for r in rows for h in r['hands'] if h['side']==side],axis=0)
                for side in {h['side'] for r in rows for h in r['hands']}}
    geom_bad=[]
    for row in rows:
        t=row['t']
        bad_row=False
        curr_hands=row['hands']
        if prev_row is not None and curr_hands and prev_row['hands'] and t-prev_row['t']<1.6*step:
            pw=[np.array(h['wrist']) for h in prev_row['hands']]
            cw=[np.array(h['wrist']) for h in curr_hands]
            if len(pw)==2 and len(cw)==2:
                d_dir=[float(np.linalg.norm(cw[0]-pw[0])),float(np.linalg.norm(cw[1]-pw[1]))]
                d_swp=[float(np.linalg.norm(cw[0]-pw[1])),float(np.linalg.norm(cw[1]-pw[0]))]
                shifts=d_dir if sum(d_dir)<=sum(d_swp) else d_swp
            else:
                shifts=[min(float(np.linalg.norm(c-p)) for c in cw for p in pw)]
            for shift in shifts:
                if shift>.19:alarms.append(risk('wrist_jump','P1',t-step,t+step,normalizedShift=shift))
        if curr_hands:prev_row=row
        for h in curr_hands:
            bones=np.array(h['bones'])
            ratios=bones/np.maximum(references[h['side']],1e-5)
            fmeans=ratios.reshape(-1,3).mean(axis=1)
            if np.max(fmeans)>1.65 or np.min(fmeans)<.40 or max(ratios)>2.1 or float(bones.max())>.65 or float(bones.min())<.06 or min(h['tipDistances'])<.035:
                bad_row=True
        geom_bad.append(bad_row)
    for a,b in intervals([row['t'] for row in rows],geom_bad,step,.4):
        alarms.append(risk('hand_geometry','P1',a,b,duration=b-a))
    for flag,code in [('suspectedExtra','hand_extra_contour'),('suspectedFusion','hand_fused_contour')]:
        positive=[any(h.get('contour',{}).get(flag) for h in row['hands']) for row in rows]
        for a,b in intervals([row['t'] for row in rows],positive,step,.4):
            alarms.append(risk(code,'P1',a,b,method='registered_open_hand_silhouette',duration=b-a))
    seen=np.array([any(h['confidence']>=.65 for h in x['hands']) for x in rows],dtype=int)
    n=max(2,round(1/step))
    for i in range(0,len(rows)-n+1,n):
        if np.abs(np.diff(seen[i:i+n])).sum()>=4:alarms.append(risk('hand_flicker','P1',rows[i]['t'],rows[i+n-1]['t']+step))
    return alarms

def cue_motion_times(video,rect,pages,fps):
    """Measure sustained local changes on the HD slide, excluding the speaker and captions."""
    events=[]
    cap=cv2.VideoCapture(str(video))
    x,y,w,h=rect
    try:
        for p in pages:
            for cue in p.get('actions',[]):
                t=cue['timeSec']
                first=max(round(p['start']*fps),round((t-1.6)*fps))
                last=min(round(p['end']*fps),round((t+1.6)*fps))
                cap.set(1,first)
                baseline=[]
                threshold=max(1,round(w*h*.000042))
                hits=0
                observed=None
                for i in range(first,last):
                    ok,f=cap.read()
                    if not ok:raise RuntimeError('动作检查缺帧')
                    crop=cv2.cvtColor(f[y:y+h,x:x+w],cv2.COLOR_BGR2GRAY)
                    if not baseline:
                        reference=crop
                    mask=cv2.threshold(cv2.absdiff(crop,reference),30,255,cv2.THRESH_BINARY)[1]
                    changed=cv2.countNonZero(mask)
                    if i<first+min(5,max(1,round((t-first/fps)*fps))):
                        baseline.append(changed)
                        continue
                    hits=hits+1 if changed>max(threshold,3*max(baseline)) else 0
                    if hits>=3:
                        # Scattered compression differences can persist between keyframes.
                        _,_,components,_=cv2.connectedComponentsWithStats(mask)
                        if components[1:,cv2.CC_STAT_AREA].max(initial=0)>=np.sqrt(w*h)/32:
                            observed=(i-2)/fps
                            break
                events.append(dict(pageId=p['pageId'],expected=t,actual=observed,actionId=cue.get('id')))
    finally:
        cap.release()
    return events


def scan_video(video,slide,face,pages,*,hand_roi=None,hand_fps=5):
    import mediapipe as mp
    v=cv2.VideoCapture(str(video));fps=v.get(5);count=int(v.get(7));stride=max(1,round(fps/hand_fps))
    hands=mp.solutions.hands.Hands(static_image_mode=False,max_num_hands=2,model_complexity=1,min_detection_confidence=.5,min_tracking_confidence=.5)
    from .hand_contour import HandContour
    contour=HandContour()
    samples=[];mads=[];flips=[];prior=None;handrows=[]
    def roi(frame,b):
        x,y,w,h=b;return frame[y:y+h,x:x+w]
    def sharp(image):return float(cv2.Laplacian(image,cv2.CV_32F).var())
    try:
        for i in range(count):
            ok,f=v.read()
            if not ok:raise RuntimeError('Video ended before container frame count')
            t=i/fps;img=cv2.cvtColor(cv2.resize(roi(f,slide),(480,270),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
            mad=float(cv2.absdiff(img,prior).mean()) if prior is not None else 0.
            if prior is not None and mad>3:
                score=ssim(img,prior)
                if score<.88:flips.append((t,score))
            mads.append(mad);prior=img
            if i%stride==0:
                crop=cv2.cvtColor(roi(f,face),cv2.COLOR_BGR2GRAY)
                h=f if hand_roi is None else roi(f,hand_roi)
                h=cv2.resize(h,(min(640,h.shape[1]),round(h.shape[0]*min(640,h.shape[1])/h.shape[1])))
                item=hand_features(h,hands,t)
                for detected in item['hands']:
                    detected['contour']=contour.measure(h,detected)
                handrows.append(item)
                samples.append([t,sharp(img),sharp(crop),float(img.std()),float(np.percentile(img,99)-np.percentile(img,1)),float(img.mean())])
    finally:v.release();hands.close()
    s=np.array(samples);alarms=hand_alerts(handrows,stride/fps)
    for c,code in [(1,'slide_blur'),(2,'face_blur')]:
        ref=float(np.median(s[s[:,3]>=5,c])) if np.any(s[:,3]>=5) else 0
        for a,b in intervals(s[:,0],s[:,c]<.5*ref,stride/fps,.4):alarms.append(risk(code,'P1',a,min(b,count/fps),median=ref,minimum=float(s[(s[:,0]>=a)&(s[:,0]<b),c].min())))
    for code,mask in [('blank_slide',(s[:,3]<5)&(s[:,5]>210)),('low_contrast',(s[:,4]<45)&(s[:,3]>=5))]:
        for a,b in intervals(s[:,0],mask,stride/fps,.4):alarms.append(risk(code,'P1',a,min(b,count/fps)))
    mads=np.array(mads);timeline=np.arange(count)/fps
    for p in pages:
        a,b=p['start'],p['end']
        if a>0:
            actual=min(flips,key=lambda z:abs(z[0]-a),default=None)
            if actual is None or abs(actual[0]-a)>.5:alarms.append(risk('page_offset','P1',max(0,a-.3),min(count/fps,a+2.5),expected=a,observed=actual))
        if p.get('dynamic'):
            mask=(timeline>=a)&(timeline<b)
            for x,y in intervals(timeline[mask],mads[mask]<.1,1/fps,2+1/fps):alarms.append(risk('static_animation','P1',x,y,pageId=p['pageId']))
    events=cue_motion_times(video,slide,pages,fps)
    for event in events:
        t=event['expected']
        if event['actual'] is None or abs(event['actual']-t)>.25:
            alarms.append(risk('cue_offset','P1',max(0,t-.3),min(count/fps,t+2),**event))
    return dict(samples=samples,flips=flips,cueObservations=events,handMeasurements=handrows,alarms=alarms,decodedFrames=count,fps=fps)
