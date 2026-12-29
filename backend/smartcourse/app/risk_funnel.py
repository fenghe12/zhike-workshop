"""Combine media observations into review cards and bounded repair actions."""
import os,time,math,json,re,subprocess
from pathlib import Path
import numpy as np,cv2
from .mooc_risk_qa import risk,aggregate_risks
from .risk_signals import hand_features
GROUPS={'语音':{'speech_misreading','speech_rate_outside_range','snr_drop','voice_identity','loudness_jump','abrupt_tail','dead_silence','clipping','audio_peak_clipping','abnormal_long_silence'},
'字幕':{'caption_length','caption_dwell','caption_overlap','caption_source','duration_mismatch'},
'版面':{'shape_overlap','outside_canvas','occlusion','slide_source','low_contrast','blank_slide'},
'讲师':{'face_expression_distortion','face_unmeasurable','no_blink_12s','blink_rate_low','upper_face_low_activity','upper_face_pixel_freeze','identity_drift','hand_geometry','hand_extra_contour','hand_fused_contour','wrist_jump','hand_flicker','edit_boundary_jump','edit_boundary_unmeasurable','face_blur'},
'画面与动画':{'slide_blur','static_animation','cue_offset','black_screen','frozen_frame','pts_gap'},
'跨模态':{'page_offset','term_conflict','number_conflict','lip_sync','lip_face_unmeasurable'}}
def group(code):
    return next(key for key,values in GROUPS.items() if code in values)

def keywords(text):
    text=re.sub(r'(?<=\d),(?=\d{3}\b)','',text)
    return set(re.findall(r'(?<![\d.])\d+(?:\.\d+)?(?![\d.])|[a-zA-Z]{2,}(?:\+\+)?',text.casefold()))

def consistency(page,ocr,script,recognized,keys):
    shown=keywords(ocr);expected=keywords(script);actual=keywords(recognized);alerts=[]
    for key in keys:
        word=key.casefold()
        if word in expected and word in actual and word not in shown:
            alerts.append(risk('number_conflict' if word.replace('.','').isnumeric() else 'term_conflict','P0',page['start'],page['end'],page=page['pageId'],expected=word,shown=sorted(shown),asr=recognized,ocr=ocr))
    return alerts

def lip_alarms(review):
    out=[]
    for w in review['windows']:
        if w.get('faceLocated') is False:out.append(risk('lip_face_unmeasurable','P1',w['start'],w['start']+w['duration']));continue
        if w['severity']=='P2':continue
        # Low confidence alone is ambiguous; reserve automatic edits for measured offset.
        out.append(risk('lip_sync','P0' if w['absoluteOffsetSeconds']>.30 else 'P1',w['start'],w['start']+w['duration'],offset=w['offsetFramesAt25Fps']/25,confidence=w['confidence']))
    return out

def recipe(alert):
    code=alert['code'];g=group(code);m=alert['metrics'];params={'reason':code}
    op={'语音':'pronunciation_patch','讲师':'avatar_expression_gesture_patch','版面':'slide_text_or_animation_patch','字幕':'subtitle_patch','画面与动画':'slide_text_or_animation_patch','跨模态':'slide_text_or_animation_patch'}[g]
    if code=='lip_sync':op='timing_offset_patch';params['offsetSeconds']=m['offset']
    if code=='loudness_jump':op='gain_patch';params['gainDb']=-m['changeDb']
    if code in ('term_conflict','number_conflict'):params.update(newText=m['expected'],observed=m['shown'])
    return dict(operation=op,startSec=alert['startSec'],endSec=alert['endSec'],parameters=params)

def fix_once(video,alerts,output,inspect,*,reference=None):
    from .time_range_repair_job import audio_realign_command
    from .mooc_risk_qa import probe_media
    if not alerts:raise ValueError('No measured fault')
    duration=float(next(s for s in probe_media(video)['streams'] if s['codec_type']=='video')['duration'])
    code=alerts[0]['code'];a=min(x['startSec'] for x in alerts);b=min(duration,max(x['endSec'] for x in alerts))
    if code=='lip_sync':
        offsets=np.array([x['metrics']['offset'] for x in alerts]);offset=float(np.median(offsets))
        if abs(offset)<=.3 or max(abs(offsets-offset))>.12:raise ValueError('Inconsistent offsets require review')
        cmd=audio_realign_command(video,output,a,b,offset)
    elif code=='loudness_jump':
        gain=-alerts[0]['metrics']['changeDb']
        cmd=[os.environ['FF'],'-nostdin','-v','error','-y','-i',str(video),'-af',f"volume={gain}dB:enable='between(t,{a},{b})'",'-c:v','copy','-c:a','aac',str(output)]
    else:raise ValueError('No automatic renderer for this risk')
    proof=None
    if reference is not None and code=='lip_sync':
        from .reference_realign import align_to_narration
        proof=align_to_narration(video,reference['path'],reference['startSec'],output,start=a,end=b)
        offset=proof['offsetSeconds']
    else:
        subprocess.run(cmd,check=True,stdin=subprocess.DEVNULL)
    after=inspect(output)
    applied=recipe(alerts[0]);applied.update(startSec=a,endSec=b)
    if code=='lip_sync':applied['parameters']['offsetSeconds']=offset
    return dict(tier='P0-Block' if after else 'P0-AutoFix',attempts=1,referenceAlignment=proof,operation=applied,before=alerts,after=after,output=str(output),passed=not after)

def triptych(cap,moment,folder,stem,region=None):
    panels=[];last=(cap.get(7)-1)/cap.get(5)
    for sec in [moment-.3,moment,moment+.3]:
        t=max(0,min(last,sec));cap.set(0,1000*t);ok,f=cap.read()
        if not ok:raise RuntimeError('Missing arbitration frame')
        if region:
            x,y,w,h=map(int,region);f=f[y:y+h,x:x+w]
        size=(round(400*f.shape[1]/f.shape[0]),400) if region else (640,360)
        f=cv2.resize(f,size,interpolation=cv2.INTER_CUBIC)
        f=cv2.copyMakeBorder(f,0,36,0,0,0,value=(36,49,32));cv2.putText(f,'%.3f s'%t,(10,size[1]+25),0,.63,(255,255,255),1,cv2.LINE_AA)
        panels.append(f)
    path=Path(folder)/(stem+'.jpg');path.parent.mkdir(exist_ok=True,parents=True)
    if not cv2.imwrite(str(path),np.hstack(panels)):raise RuntimeError('Failed triptych write')
    return str(path)

def temporal_vote(alert,screen):
    """Revisit three timestamped measurements, counting distinct observed frames."""
    code=alert['code']
    flags={'hand_extra_contour':'suspectedExtra','hand_fused_contour':'suspectedFusion'}
    sharp={'slide_blur':1,'face_blur':2}
    if code not in flags and code not in sharp:return None
    t=(alert['startSec']+alert['endSec'])/2
    rows=screen['handMeasurements'] if code in flags else screen['samples']
    if not rows:raise ValueError('Missing secondary visual measurements')
    def stamp(row):return row['t'] if code in flags else row[0]
    votes={}
    for target in (t-.3,t,t+.3):
        row=min(rows,key=lambda r:abs(stamp(r)-target))
        if abs(stamp(row)-target)>.15:continue
        if code in sharp:
            votes[stamp(row)]=row[sharp[code]]<.5*alert['metrics']['median']
        else:
            visible=[h['contour'] for h in row['hands'] if h.get('contour',{}).get('measurable')]
            if visible:votes[stamp(row)]=any(h[flags[code]] for h in visible)
    count=sum(votes.values())
    # A short event can be real even when both outer frames are normal.
    return dict(samples=[dict(t=k,positive=v) for k,v in votes.items()],positive=count,
                decision='confirmed' if count>=2 else 'isolated' if len(votes)==3 and count<=1 and alert['endSec']-alert['startSec']>=.8 else 'review')

def arbitrate(video,folder,m,layers,*,face=None,attempts=None,screen=None,avatar=None):
    start=time.monotonic();records=[];dismissed=[];duration=m['duration']
    for level,observations in enumerate(layers,1):
        for signal in observations:
            if 'fullSpan' in signal:
                signal=dict(signal,startSec=signal['fullSpan'][0],endSec=signal['fullSpan'][1])
            a=dict(signal,layer=level,modality=group(signal['code']),repairRecipe=recipe(signal))
            code=a['code'];metric=a['metrics'];span=a['endSec']-a['startSec']
            if screen is not None:
                vote=temporal_vote(a,screen)
                if vote:
                    a['frameVote']=vote
                    if vote['decision']=='isolated' and a['severity']=='P1':
                        dismissed.append(dict(a,decision='inconsistent_three_samples'));continue
            if code=='static_animation':
                page=next(p for p in m['pages'] if p['pageId']==metric['pageId'])
                spans=page.get('activeSpans')
                if spans is not None and not any(min(y,a['endSec'])-max(x,a['startSec'])>2 for x,y in spans):
                    dismissed.append(dict(a,decision='outside_declared_motion'));continue
            if code=='snr_drop' and metric['contrastDb']>24:
                dismissed.append(dict(a,decision='noise_floor_still_low'));continue
            if code in ('hand_geometry','face_expression_distortion','slide_blur','face_blur') and span<.25:
                nearby=[x for x in observations if x['code']==code and abs(x['startSec']-a['startSec'])<.35]
                if len(nearby)<2:dismissed.append(dict(a,decision='isolated_detection'));continue
            if code=='speech_misreading' and not metric['pronunciationVerification']['forbiddenHitCount'] and metric['expectedNumbers']==metric['recognizedNumbers'] and min(metric['coverage'],metric['precision'])>.75:
                a['severity']='P1'
            a['tier']='P0-Block' if a['severity']=='P0' else 'P1-Review'
            if code in ('lip_sync','loudness_jump') and a['severity']=='P0':
                result=(attempts or {}).get(code)
                if result:
                    a['autoFix']=result
                    if result['passed']:a['tier']='P0-AutoFix';a['resolved']=True
            records.append(a)
    report=aggregate_risks([a for a in records if not a.get('resolved')],duration,source=video,scope=list(GROUPS))
    cap=cv2.VideoCapture(str(video))
    try:
        for c in report['cards']:
            if c['severity']=='P2':continue
            reasons=c['reasons'];worst=min(reasons,key=lambda a:a['severity'])
            c.update(tier=worst['tier'],repairRecipe=worst['repairRecipe'],modalities=sorted({x['modality'] for x in reasons}),layers=sorted({3,*[x['layer'] for x in reasons]}))
            t=(worst['startSec']+worst['endSec'])/2
            region=face if worst['modality']=='讲师' or worst['code']=='lip_sync' else None
            if avatar and worst['code'].startswith(('hand_', 'wrist_')):region=avatar
            c['thumbnail']=triptych(cap,t,Path(folder)/'triptychs',c['id'],region)
            c['arbitration']=dict(timeSec=t,method='three_frames_and_signal_persistence',observationCount=len(reasons))
    finally:cap.release()
    report.update(modalities=list(GROUPS),dismissed=dismissed,autoFixes=attempts or {},layer3Seconds=time.monotonic()-start)
    return report
