"""M4 strict review of decoded video, including all edit boundaries."""
import json,os
from pathlib import Path
import numpy as np
from .mooc_risk_qa import visual_sensor_risks,UPPER,extract_audio16k
from .mooc_lip_sync import evaluate_final_lips
from .risk_signals import scan_video

def inspect(video,folder,rect,edges=(),*,mouth=False):
    folder=Path(folder)
    face=visual_sensor_risks(video,folder/'visual',avatar_region=rect,sample_fps=30,edit_points=edges)
    sync=evaluate_final_lips(video,folder/'lips',avatar_region=rect)
    screen=scan_video(video,rect,rect,[dict(pageId=1,start=0,end=face['durationSec'])],hand_roi=rect,hand_fps=30)
    (folder/'hands.json').write_text(json.dumps(screen,allow_nan=False))
    hand_errors=[x for x in screen['alarms'] if x['code'].startswith(('hand_','wrist_'))]
    hand_frames=sum(bool(r['hands']) for r in screen['handMeasurements'])
    trace=np.load(face['telemetry'])
    names=list(trace['blendshapeNames'])
    times=trace['times']
    values=trace['blendshapes']
    audio,rate=extract_audio16k(video,folder/'vad.wav')
    voiced=np.array([np.mean(np.square(audio[round(t*rate):round((t+1/30)*rate)]))>1e-4 for t in times])
    if not voiced.any():raise ValueError('No speech detected')
    activity=float(values[voiced][:,[names.index(k) for k in UPPER]].std(0).mean())
    smile=float(values[:,[names.index('mouthSmileLeft'),names.index('mouthSmileRight')]].mean())
    maxgap=float(np.max(np.diff([0,*face['blinkTimes'],face['durationSec']])))
    confidence=[w['confidence'] for w in sync['windows']]
    offsets=[w['absoluteOffsetSeconds'] for w in sync['windows']]
    transitions=[]
    for t in edges:
        block=np.flatnonzero(abs(times-t)<=10/30)
        before=block[times[block]<t]
        after=block[times[block]>=t]
        if min(len(before),len(after))<8:raise ValueError('Missing adjacent landmark samples')
        motion=np.linalg.norm(np.diff(trace['landmarks'][block],axis=0),axis=2).mean(1)
        seam_step=float(np.linalg.norm(trace['landmarks'][after[0]]-trace['landmarks'][before[-1]],axis=1).mean())
        baseline=max(float(np.median(motion)),0.35)
        speed=float(seam_step/baseline)
        color=float(np.linalg.norm(np.diff(trace['meanLab'][[before[-1],after[0]]],axis=0)))
        transitions.append(dict(time=t,speedRatio=speed,deltaE=color))
    flags=[a['code'] for a in face['alarms'] if a['severity']=='P0' or a['code'] in ('face_expression_distortion','edit_boundary_unmeasurable','upper_face_low_activity')]
    if face['missingFaceSamples']:flags.append('missing_face')
    if not hand_frames or hand_errors:flags.append('unseen_or_abnormal_hand')
    if maxgap>=12 or (face['durationSec']>=60 and not 6<=face['blinkRatePerMinute']<=28):flags.append('blink')
    if activity<.02:flags.append('upper_face')
    if min(confidence)<(4 if mouth else 3) or np.mean(np.asarray(confidence)>=4)<.9 or max(offsets)>.16:flags.append('lip_sync')
    if any(x['speedRatio']>=3 or x['deltaE']>(3 if mouth else 3.5) for x in transitions):flags.append('edit_boundary')
    q=dict(passed=not flags,flags=flags,edges=transitions,confidence=confidence,offsets=offsets,handErrors=hand_errors,handFrames=hand_frames,upperFaceActivity=activity,smile=smile,blinkRate=face['blinkRatePerMinute'],maxBlinkGap=maxgap)
    (folder/'m4-review.json').write_text(json.dumps(q,indent=2,allow_nan=False))
    return q
