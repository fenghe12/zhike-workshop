"""Quantitative risk sensors operating on actual decoded video and audio."""
from __future__ import annotations
import json,math,os,re,subprocess,time,wave
from difflib import SequenceMatcher
from pathlib import Path
import cv2
import numpy as np
from .risk_face_models import RiskFaceModels

UPPER=['browInnerUp','browOuterUpLeft','browOuterUpRight','cheekSquintLeft','cheekSquintRight']


def probe_media(path):
    result=subprocess.run([os.environ['SMARTCOURSE_FFPROBE'],'-v','error','-show_streams','-show_format','-of','json',str(path)],capture_output=True,text=True,check=True)
    return json.loads(result.stdout)


def extract_audio16k(video,destination):
    Path(destination).parent.mkdir(parents=True,exist_ok=True)
    subprocess.run([os.environ['SMARTCOURSE_FFMPEG'],'-y','-v','error','-i',str(video),'-vn','-ar','16000','-ac','1','-c:a','pcm_s16le',str(destination)],check=True,capture_output=True)
    with wave.open(str(destination)) as stream:
        if (stream.getframerate(),stream.getnchannels(),stream.getsampwidth())!=(16000,1,2):raise ValueError('Decoded sensor audio must be 16kHz mono PCM16')
        return np.frombuffer(stream.readframes(stream.getnframes()),dtype='<i2').astype(np.float32)/32768,16000


def risk(code,severity,start,end,**metrics):
    return {'code':code,'severity':severity,'startSec':float(start),'endSec':float(end),'metrics':metrics}


def intervals(times,flags,step,minimum):
    result=[];begin=None;last=None
    for moment,flag in zip(times,flags):
        if begin is not None and last is not None and moment-last>step*1.51:
            if last+step-begin>=minimum-1e-8:result.append((float(begin),float(last+step)))
            begin=None
        if flag and begin is None:begin=moment
        if flag:last=moment
        elif begin is not None:
            if last+step-begin>=minimum-1e-8:result.append((float(begin),float(last+step)))
            begin=None
    if begin is not None and last+step-begin>=minimum-1e-8:result.append((float(begin),float(last+step)))
    return result


def audio_activity(audio,rate,time_sec):
    start=max(0,round((time_sec-.05)*rate));end=min(len(audio),round((time_sec+.05)*rate))
    return end>start and float(np.mean(audio[start:end]**2))>10**(-45/10)


def measure_block(samples,fps,avatar_region):
    if avatar_region:ax,ay,_,_=map(int,avatar_region)
    models=RiskFaceModels(Path(os.environ['SMARTCOURSE_M2_RUNTIME'])/'models')
    try:
        result=[]
        fixed_upper=None
        for index,moment,frame in samples:
            second=index%round(fps)==0
            row=models.measure(frame,moment,None,detect=second,identity=second)
            row.update(frameIndex=index,upperPixelMad=None)
            if row['faceFound']:
                if fixed_upper is None:fixed_upper=tuple(map(round,row['faceBox']))
                x,y,w,h=fixed_upper
                row['upper']=cv2.cvtColor(frame[max(0,y):y+round(h*.5),max(0,x):x+w],cv2.COLOR_BGR2GRAY)
                if avatar_region:
                    row['landmarks'][:,:2]+=[ax,ay]
                    for key in ('faceBox','cropBox'):
                        row[key][0]+=ax
                        row[key][1]+=ay
            result.append(row)
        return result
    finally:models.close()


def bilateral_movements(samples,fps):
    from scipy.signal import find_peaks
    if len(samples)<fps:return []
    ts,peak,left,right,weak=np.asarray(samples).T
    ratios=(left+right)/2
    indices=find_peaks(-ratios,prominence=.11,distance=round(fps*.25))[0]
    result=[]
    for i in indices:
        radius=round(fps*.3)
        if i<radius or i+radius>=len(ts) or ts[i+radius]-ts[i-radius]>.65:continue
        if peak[i]<.30 or weak[i]<.20:continue
        changes=[]
        for eye in (left,right):
            opened=min(max(eye[i-radius:i]),max(eye[i+1:i+radius+1]))
            changes.append(float(1-eye[i]/max(opened,1e-6)))
        if min(changes)>=.24 and np.mean(changes)>=.32:
            result.append(dict(timeSec=float(ts[i]),relativeClosure=changes,blinkScore=float(peak[i])))
    return result


def _verify_blink_gap(args):
    """Resample only suspected gaps at the recording frame rate."""
    video,region,fps,a,b,duration=args
    from scipy.signal import find_peaks
    cv2.setNumThreads(1)
    cap=cv2.VideoCapture(str(video))
    model=RiskFaceModels(Path(os.environ['SMARTCOURSE_M2_RUNTIME'])/'models')
    start=max(0,round((a-.6)*fps))
    end=min(round(duration*fps),round((b+.6)*fps))
    cap.set(cv2.CAP_PROP_POS_FRAMES,start)
    samples=[];missing=[]
    try:
        for index in range(start,end):
            ok,frame=cap.read()
            if not ok:raise RuntimeError('Cannot decode blink review frame '+str(index))
            if region:
                x,y,w,h=region
                frame=frame[y:y+h,x:x+w]
            row=model.measure(frame,index/fps,None,detect=index==start or index%round(fps)==0,identity=False)
            if not row['faceFound']:
                missing.append(index)
                continue
            blend=row['blendshapes']
            points=row['landmarks']
            def distance(i,j):return float(np.linalg.norm(points[i,:2]-points[j,:2]))
            left=distance(159,145)/distance(33,133)
            right=distance(386,374)/distance(362,263)
            samples.append((index/fps,max(blend['eyeBlinkLeft'],blend['eyeBlinkRight']),left,right,
                            min(blend['eyeBlinkLeft'],blend['eyeBlinkRight'])))
    finally:
        cap.release()
        model.close()
    peaks=find_peaks([s[1] for s in samples],height=.45,distance=max(1,round(.15*fps)))[0]
    events=[samples[i][:2] for i in peaks if a+.2<samples[i][0]<b-.2 and
            samples[i+1][0]-samples[i-1][0]<2.1/fps]
    # This is a separate bilateral movement signal, never counted as a full blink.
    movements=bilateral_movements(samples,fps)
    return dict(startSec=float(a),endSec=float(b),fps=fps,observedFrames=len(samples),lidMovements=movements,
                missingFrames=missing,confirmedPeaks=events)


def visual_sensor_risks(video,directory,*,avatar_region=None,sample_fps=10,edit_points=()):
    clock=time.monotonic();directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    meta=probe_media(video);stream=next(s for s in meta['streams'] if s['codec_type']=='video')
    fps=float(eval_fraction(stream['avg_frame_rate']));duration=float(stream['duration'])
    width,height=stream['width'],stream['height'];audio,rate=extract_audio16k(video,directory/'decoded-16k.wav')
    stride=round(fps/sample_fps)
    if stride<1:raise ValueError('Face sampling rate exceeds actual video fps')
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing
    from collections import deque
    executor=ProcessPoolExecutor(max_workers=6,mp_context=multiprocessing.get_context('spawn'))
    pending=deque()
    batch=[]
    capture=cv2.VideoCapture(str(video))
    if not capture.isOpened():raise RuntimeError('Actual video cannot be opened')
    rows=[];frame_times=[];black=[];frozen=[];global_mads=[];roi_mads=[];prior=None;prior_roi=None;frame_index=0
    fixed_upper=None;previous_upper=None;identity_vectors=[];reference=None;identity_rows=[]
    try:
        while True:
            ok,frame=capture.read()
            if not ok:break
            moment=frame_index/fps;gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
            mad=cv2.norm(gray,prior,cv2.NORM_L1)/gray.size if prior is not None else None
            if avatar_region:
                ax,ay,aw,ah=map(int,avatar_region);portrait=gray[ay:ay+ah,ax:ax+aw]
            else:portrait=gray
            portrait_mad=float(cv2.absdiff(portrait,prior_roi).mean()) if prior_roi is not None else None
            frame_times.append(moment);global_mads.append(mad);roi_mads.append(portrait_mad)
            black.append(cv2.mean(gray)[0]<8 and cv2.meanStdDev(gray)[1].item()<3)
            frozen.append(mad is not None and mad<.05 and portrait_mad is not None and portrait_mad<.05)
            prior=gray;prior_roi=portrait
            boundary=any(abs(moment-float(point))<=10/fps for point in edit_points)
            if frame_index%stride==0 or boundary:
                crop=frame[ay:ay+ah,ax:ax+aw].copy() if avatar_region else frame
                batch.append((frame_index,moment,crop))
                if len(batch)>=round(30*sample_fps):
                    pending.append(executor.submit(measure_block,batch,fps,avatar_region))
                    batch=[]
                    if len(pending)>=8:rows.extend(pending.popleft().result())
            frame_index+=1
            if frame_index%900==0:
                (directory/'progress.json').write_text(json.dumps({'decodedFrames':frame_index,'timeSec':moment,'elapsedSeconds':time.monotonic()-clock}))
        if batch:pending.append(executor.submit(measure_block,batch,fps,avatar_region))
        for future in pending:rows.extend(future.result())
    finally:
        capture.release()
        executor.shutdown(wait=True)
    for row in rows:
        row['speaking']=audio_activity(audio,rate,row['timeSec'])
        if not row['faceFound']:continue
        upper=row.pop('upper')
        if previous_upper is not None and upper.shape==previous_upper.shape:row['upperPixelMad']=float(cv2.absdiff(upper,previous_upper).mean())
        previous_upper=upper
        if row['embedding'] is not None:
            if reference is None:
                identity_vectors.append(row['embedding'])
                if len(identity_vectors)==5:
                    reference=np.mean(identity_vectors,axis=0);reference/=np.linalg.norm(reference)
            else:identity_rows.append({'timeSec':row['timeSec'],'cosineSimilarity':float(np.dot(reference,row['embedding']))})
    if frame_index!=int(stream['nb_frames']):raise RuntimeError('Decoded frame count differs from actual container frame count')
    alarms=[]
    for a,b in intervals(frame_times,black,1/fps,.1):alarms.append(risk('black_screen','P0',a,b,maximumMeanGray=8))
    for a,b in intervals(frame_times,frozen,1/fps,.5+1/fps):alarms.append(risk('frozen_frame','P0',a,b,maximumGlobalMad=.05,maximumAvatarMad=.05))
    for a,b in intervals([row['timeSec'] for row in rows],[not row['faceFound'] for row in rows],1/sample_fps,.3):
        alarms.append(risk('face_unmeasurable','P1',a,b,reason='Actual MediaPipe face or landmark detection unavailable'))
    valid=[row for row in rows if row['faceFound']]
    if not valid:raise RuntimeError('No actual 478-point face measurements were obtained')
    sample_times=np.asarray([row['timeSec'] for row in valid]);step=1/sample_fps
    blinks=np.asarray([max(row['blendshapes']['eyeBlinkLeft'],row['blendshapes']['eyeBlinkRight']) for row in valid])
    from scipy.signal import find_peaks
    peaks,_=find_peaks(blinks,height=.45,distance=max(1,round(sample_fps*.15)))
    blink_times=sample_times[peaks];blink_rate=len(peaks)*60/duration
    gaps=[(video,avatar_region,fps,a,b,duration) for a,b in zip([0,*blink_times],[*blink_times,duration]) if b-a>=12]
    reviews=[]
    if gaps and stride>1:
        with ProcessPoolExecutor(max_workers=5,mp_context=multiprocessing.get_context('spawn')) as pool:
            reviews=list(pool.map(_verify_blink_gap,gaps))
        blink_times=np.sort(np.r_[blink_times,[t for row in reviews for t,value in row['confirmedPeaks']]])
        blink_rate=len(blink_times)*60/duration
    for a,b in zip([0,*blink_times],[*blink_times,duration]):
        if b-a>=12:alarms.append(risk('no_blink_12s','P1',a,b,noBlinkSeconds=float(b-a),blinkThreshold=.45))
    if blink_rate<4:alarms.append(risk('blink_rate_low','P1',0,duration,blinksPerMinute=blink_rate,minimumBlinksPerMinute=4))
    upper_windows=[]
    for finish in np.arange(5,duration+.001,.5):
        block=[row for row in valid if finish-5<=row['timeSec']<finish and row['speaking']]
        if len(block)<sample_fps*3:continue
        deviations=np.std([[row['blendshapes'][key] for key in UPPER] for row in block],axis=0)
        if float(max(deviations))<.015:
            upper_windows.append((finish-5,finish));alarms.append(risk('upper_face_low_activity','P1',finish-5,finish,channelStd=dict(zip(UPPER,map(float,deviations))),threshold=.015,speakingSamples=len(block)))
    points=np.stack([row['landmarks'] for row in valid])
    width3d=np.linalg.norm(points[:,61]-points[:,291],axis=1)
    aspect=width3d/np.linalg.norm(points[:,0]-points[:,17],axis=1)
    offset=((points[:,61,0]+points[:,291,0])/2-points[:,1,0])/width3d
    tilt=(points[:,61,1]-points[:,291,1])/width3d
    aspect_ref,offset_ref,tilt_ref=map(float,map(np.median,(aspect,offset,tilt)))
    if not np.isfinite([aspect_ref,offset_ref,tilt_ref]).all():raise ValueError('Invalid mouth geometry')
    shape_change=np.abs(aspect/aspect_ref-1)
    dx=np.abs(offset-offset_ref)
    skew=np.abs(tilt-tilt_ref)
    # Exclude the immediate articulation from the two-sided local reference.
    def local_residual(values):
        result=np.empty(len(values))
        for i,t in enumerate(sample_times):
            l,m,n,r=np.searchsorted(sample_times,[t-1,t-.35,t+.35,t+1])
            context=np.r_[values[l:m],values[n:r]]
            result[i]=abs(values[i]-np.median(context)) if len(context) else np.nan
        return result
    local_tilt=local_residual(tilt)
    local_aspect=local_residual(aspect)/aspect_ref
    local_offset=local_residual(offset)
    jaw=np.asarray([row['blendshapes']['jawOpen'] for row in valid])
    calm_closed=(aspect>aspect_ref)&(jaw<.04)&(skew<=.12)&(local_tilt<=.08)
    geometry=((skew>.15)&(local_tilt>.10)&(dx>.018)) | ((shape_change>.5)&(local_aspect>.35)&(~calm_closed)&((skew>.045)|(dx>.03))) | ((dx>.16)&(local_offset>.10)&(skew>.08))
    expr=[]
    for row in valid:
        values=row['blendshapes'];asym=max(abs(values['mouthSmileLeft']-values['mouthSmileRight']),abs(values['mouthFrownLeft']-values['mouthFrownRight']),abs(values['eyeSquintLeft']-values['eyeSquintRight']))
        asym=max(asym,abs(values['mouthLeft']-values['mouthRight']),abs(values['mouthStretchLeft']-values['mouthStretchRight']))
        row['expressionAsymmetry']=asym;expr.append(values['jawOpen']>.85 or asym>.35)
    for a,b in intervals(sample_times,expr,step,.3+step):
        block=[row for row in valid if a<=row['timeSec']<b]
        alarms.append(risk('face_expression_distortion','P0',a,b,maximumJawOpen=max(row['blendshapes']['jawOpen'] for row in block),maximumAsymmetry=max(row['expressionAsymmetry'] for row in block),jawThreshold=.85,asymmetryThreshold=.35))
    for a,b in intervals(sample_times,geometry,step,.3):
        mask=(sample_times>=a)&(sample_times<b)
        alarms.append(risk('face_expression_distortion','P0',a,min(duration,b),method='3D mouth geometry',
            medianAspect=aspect_ref,medianOffset=offset_ref,medianTilt=tilt_ref,
            peakRelativeAspectChange=float(shape_change[mask].max()),peakOffsetChange=float(dx[mask].max()),
            peakCornerTiltChange=float(skew[mask].max()),localTiltChange=float(local_tilt[mask].max()),localAspectChange=float(local_aspect[mask].max())))
    upper_frozen=[row['upperPixelMad'] is not None and row['upperPixelMad']<.2 for row in valid]
    for a,b in intervals(sample_times,upper_frozen,step,5):
        block=[row for row in valid if a<=row['timeSec']<b];speaking_fraction=sum(row['speaking'] for row in block)/len(block)
        if speaking_fraction>=.6:alarms.append(risk('upper_face_pixel_freeze','P0',a,b,maximumUpperPixelMad=.2,speakingFraction=speaking_fraction))
    for row in identity_rows:
        if row['cosineSimilarity']<.45:alarms.append(risk('identity_drift','P0',row['timeSec'],row['timeSec']+1,**row,threshold=.45,backend='OpenCV SFace CPU'))
    for point in edit_points:
        block=[row for row in valid if abs(row['timeSec']-point)<=10/fps]
        if len(block)<5:alarms.append(risk('edit_boundary_unmeasurable','P1',max(0,point-10/fps),point+10/fps,validSamples=len(block)));continue
        velocities=[float(np.mean(np.linalg.norm((right['landmarks']-left['landmarks'])/np.asarray([width,height,width]),axis=1))/(right['timeSec']-left['timeSec'])) for left,right in zip(block,block[1:])]
        baseline=float(np.median(velocities));peak=float(max(velocities))
        before=max((row for row in block if row['timeSec']<point),key=lambda row:row['timeSec'],default=None)
        after=min((row for row in block if row['timeSec']>=point),key=lambda row:row['timeSec'],default=None)
        delta_e=float(np.linalg.norm(after['meanLab']-before['meanLab'])) if before and after else None
        if peak>3.5*baseline or delta_e is not None and delta_e>4:
            alarms.append(risk('edit_boundary_jump','P1',max(0,point-10/fps),min(duration,point+10/fps),landmarkVelocityPeak=peak,neighborhoodMedianVelocity=baseline,velocityThresholdMultiplier=3.5,deltaE=delta_e,deltaEThreshold=4))
    telemetry=directory/'face-telemetry.npz'
    np.savez_compressed(telemetry,times=sample_times,meanLab=np.stack([row['meanLab'] for row in valid]),landmarks=np.stack([row['landmarks'] for row in valid]),
        blendshapeNames=np.asarray(list(valid[0]['blendshapes'])),blendshapes=np.asarray([list(row['blendshapes'].values()) for row in valid],dtype=np.float32),
        identityTimes=np.asarray([row['timeSec'] for row in identity_rows]),identityCosines=np.asarray([row['cosineSimilarity'] for row in identity_rows]))
    result={'source':str(video),'durationSec':duration,'width':width,'height':height,'fps':fps,'decodedFrameCount':frame_index,
        'faceSamples':len(valid),'missingFaceSamples':len(rows)-len(valid),'faceSampleFps':sample_fps,'landmarkCount':478,'blendshapeCount':52,
        'blinkGapReviews':reviews,'blinkCount':len(blink_times),'blinkRatePerMinute':blink_rate,'blinkTimes':blink_times.tolist(),'identitySamples':identity_rows,
        'alarms':alarms,'telemetry':str(telemetry),'elapsedSeconds':time.monotonic()-clock,'executionDevice':'cpu',
        'integrityPolicy':'Full-frame MAD plus actual avatar-region MAD; both must remain below 0.05 to mark a freeze'}
    (directory/'visual-sensor-report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));return result


def eval_fraction(text):
    from fractions import Fraction
    return Fraction(text)


def spoken_sensor_risks(video,directory,tracks,*,alignment="continuous"):
    from faster_whisper import WhisperModel
    from .mooc_spoken import canonical_spoken,verify_pronunciation_asr,canonical_asr_projection
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True);clock=time.monotonic()
    audio,rate=extract_audio16k(video,directory/'decoded-16k.wav')
    model=WhisperModel(os.environ['SMARTCOURSE_M2_ASR_MODEL'],device='cpu',compute_type='int8',cpu_threads=8)
    if not tracks:raise ValueError('A nonempty utterance timeline is required')
    if alignment=='utterance_pcm':
        # Only use this mode with complete sentence PCM boundaries, including their pauses.
        words=[];assigned=[];languages=[]
        prior=0
        for track in tracks:
            lo,hi=[round(rate*track[k]) for k in ('startSec','endSec')]
            if lo!=prior or hi<=lo or hi>len(audio):raise ValueError('Non-contiguous utterance PCM boundaries')
            prior=hi
            segments,info=model.transcribe(audio[lo:hi],language=None,beam_size=5,word_timestamps=True,vad_filter=False)
            languages.append(info.language)
            observed=[dict(text=w.word,start=lo/rate+w.start,end=lo/rate+w.end,probability=w.probability)
                      for segment in segments for w in segment.words or []]
            words.extend(observed)
            assigned.append([w['text'] for w in observed])
        if len(audio)-prior>rate/20:raise ValueError('Audio extends beyond utterance timeline')
    elif alignment=='continuous':
        segments,info=model.transcribe(str(directory/'decoded-16k.wav'),language=None,beam_size=5,word_timestamps=True,vad_filter=False)
        words=[]
        for segment in segments:words.extend({'text':w.word,'start':w.start,'end':w.end,'probability':w.probability} for w in segment.words or [])
        # Assign each decoded word once. Whisper often includes leading silence in word spans.
        assigned=[[] for _ in tracks]
        for word in words:
            if tracks and (word['start']+word['end'])/2>=tracks[-1]['endSec']:continue
            overlaps=[min(word['end'],track['endSec'])-max(word['start'],track['startSec']) for track in tracks]
            if overlaps and max(overlaps)>0:
                assigned[overlaps.index(max(overlaps))].append(word['text'])
        languages=[info.language]
    else:raise ValueError('Unknown alignment mode')
    del model
    alarms=[];measurements=[]
    for track,parts in zip(tracks,assigned):
        start,end=track['startSec'],track['endSec'];recognized=''.join(parts)
        spec=track.get('asrVerificationSpec',{});pronunciation=verify_pronunciation_asr(recognized,spec)
        transformed=canonical_asr_projection(recognized,spec)[0] if pronunciation['passed'] and spec.get('terms') else recognized
        expected=canonical_spoken(track['displayText']);actual=canonical_spoken(transformed)
        matches=sum(block.size for block in SequenceMatcher(None,expected['text'],actual['text'],autojunk=False).get_matching_blocks())
        coverage=matches/max(1,len(expected['text']));precision=matches/max(1,len(actual['text']))
        numeric_expected=[n['value'] for n in expected['numbers']];numeric_actual=[n['value'] for n in actual['numbers']]
        cps=sum(c.isalnum() for c in track['displayText'])/(end-start)
        row={'sentenceId':track['id'],'startSec':start,'endSec':end,'displayText':track['displayText'],'recognizedText':recognized,
            'coverage':coverage,'precision':precision,'expectedNumbers':numeric_expected,'recognizedNumbers':numeric_actual,
            'charactersPerSecond':cps,'pronunciationVerification':pronunciation}
        measurements.append(row)
        if coverage<.97 or precision<.95 or not pronunciation['passed'] or numeric_expected!=numeric_actual:
            alarms.append(risk('speech_misreading','P0',start,end,**row))
        if cps<2.5 or cps>6.5:alarms.append(risk('speech_rate_outside_range','P1',start,end,charactersPerSecond=cps,minimum=2.5,maximum=6.5))
    frame=round(.02*rate)
    rms2=np.mean(audio[:len(audio)//frame*frame].reshape(-1,frame)**2,axis=1)
    for a,b in intervals(np.arange(len(rms2))*.02,rms2<10**(-45/10),.02,2.02):
        alarms.append(risk('abnormal_long_silence','P1',a,b,thresholdSeconds=2))
    clipping=np.flatnonzero(np.abs(audio)>10**(-.5/20))
    if len(clipping):
        for run in np.split(clipping,np.flatnonzero(np.diff(clipping)>1)+1):
            alarms.append(risk('audio_peak_clipping','P0',run[0]/rate,(run[-1]+1)/rate,thresholdDbfs=-.5))
    result={'source':str(video),'asrModel':os.environ['SMARTCOURSE_M2_ASR_MODEL'],'language':languages[0] if len(set(languages))==1 else 'multilingual','detectedLanguages':languages,'alignmentMode':alignment,'words':words,
        'sentences':measurements,'alarms':alarms,'elapsedSeconds':time.monotonic()-clock,'audioSampleRate':rate}
    (directory/'spoken-sensor-report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));return result


def aggregate_risks(alarms,duration,*,source,scope):
    cards=[]
    for alarm in sorted(alarms,key=lambda row:(row['startSec'],row['endSec'])):
        if cards and alarm['startSec']<=cards[-1]['endSec']:
            card=cards[-1];card['endSec']=max(card['endSec'],alarm['endSec']);card['reasons'].append(alarm)
            if alarm['severity']=='P0':card['severity']='P0'
        else:cards.append({'id':f'risk-{len(cards)+1:04d}','startSec':max(0,alarm['startSec']),'endSec':min(duration,alarm['endSec']),
                           'severity':alarm['severity'],'reasons':[alarm]})
    review=[]
    for card in cards:
        card['playbackStartSec']=max(0,card['startSec']-1.5)
        if card['severity'] in {'P0','P1'}:
            if review and card['playbackStartSec']<=review[-1][1]:review[-1][1]=max(review[-1][1],card['endSec'])
            else:review.append([card['playbackStartSec'],card['endSec']])
    seconds=sum(b-a for a,b in review)
    normal=[];cursor=0.0
    for card in cards:
        if card['startSec']>cursor:
            normal.append({'id':f'normal-{len(normal)+1:04d}','startSec':cursor,'endSec':card['startSec'],'severity':'P2','reasons':[], 'playbackStartSec':cursor})
        cursor=max(cursor,card['endSec'])
    if cursor<duration:normal.append({'id':f'normal-{len(normal)+1:04d}','startSec':cursor,'endSec':duration,'severity':'P2','reasons':[],'playbackStartSec':cursor})
    cards=sorted([*cards,*normal],key=lambda row:row['startSec'])
    return {'schemaVersion':1,'sourceVideo':str(source),'durationSec':duration,'sensorScope':scope,'cards':cards,
        'reviewIntervals':review,'manualReviewSeconds':seconds,'manualReviewRatio':seconds/duration,
        'reviewRatioDefinition':'Union of P0/P1 card intervals with the actual 1.5-second playback pre-roll',
        'priorities':{'P0':'automatic_rework_block','P1':'teacher_review','P2':'folded_normal'},
        'falsePositiveRate':None,'falsePositiveRateStatus':'Independent annotated reference intervals are required'}


def attach_keyframes(report,directory):
    directory=Path(directory);images=directory/'keyframes';images.mkdir(parents=True,exist_ok=True)
    capture=cv2.VideoCapture(report['sourceVideo'])
    try:
        for card in report['cards']:
            if card['severity']=='P2':continue
            moment=min(report['durationSec']-1/30,(card['startSec']+card['endSec'])/2)
            capture.set(cv2.CAP_PROP_POS_MSEC,moment*1000);ok,frame=capture.read()
            if not ok:raise RuntimeError('Cannot decode risk card keyframe at '+str(moment))
            path=images/(card['id']+'.jpg')
            if not cv2.imwrite(str(path),cv2.resize(frame,(960,540))):raise RuntimeError('Cannot persist actual risk keyframe')
            card.update(thumbnail=str(path),thumbnailTimeSec=moment)
    finally:capture.release()
    return report


def run_risk_qa(video,directory,tracks,*,avatar_region,edit_points=(),face_sample_fps=10):
    from .mooc_lip_sync import evaluate_final_lips
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    if (directory/'risk-report.json').is_file():
        import shutil
        retained=directory/'retained-history'/str(time.time_ns());retained.mkdir(parents=True)
        shutil.copy2(directory/'risk-report.json',retained/'risk-report.json')
    visual=visual_sensor_risks(video,directory/'visual',avatar_region=avatar_region,sample_fps=face_sample_fps,edit_points=edit_points)
    speech=spoken_sensor_risks(video,directory/'speech',tracks)
    lips=evaluate_final_lips(video,directory/'lips',avatar_region=avatar_region)
    alarms=[*visual['alarms'],*speech['alarms']]
    for row in lips['windows']:
        if not row.get('faceLocated',True):alarms.append(risk('lip_face_unmeasurable','P0',row['start'],row['start']+row['duration'],measurement=row))
        elif row['severity']!='P2':alarms.append(risk('lip_sync','P0' if row['severity']=='P0' else 'P1',row['start'],row['start']+row['duration'],measurement=row))
    report=aggregate_risks(alarms,visual['durationSec'],source=video,scope=['A','B','C'])
    report['measurements']={'visual':str(directory/'visual/visual-sensor-report.json'),'speech':str(directory/'speech/spoken-sensor-report.json'),'lips':str(directory/'lips/lip-sync-review.json')}
    attach_keyframes(report,directory);(directory/'risk-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));return report


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--video',required=True);parser.add_argument('--directory',required=True)
    parser.add_argument('--utterance-tracks',required=True);parser.add_argument('--avatar-region',nargs=4,type=int,required=True);args=parser.parse_args()
    value=json.loads(Path(args.utterance_tracks).read_text());tracks=value['sentences'] if isinstance(value,dict) else value
    run_risk_qa(args.video,args.directory,tracks,avatar_region=args.avatar_region)


def run_pro_review(video,directory,manifest,*,deck,slide_rect,avatar_rect,face_rect,subtitle_rect,spoken_tracks,edit_points=(),reference=None):
    """Run the three stages on an owned lesson. Render outputs stay under the review directory."""
    from .lesson_manifest import validate
    from .risk_gate import gate
    from .risk_signals import speaker_scan,scan_video
    from .risk_funnel import lip_alarms,arbitrate,consistency,fix_once
    from .mooc_lip_sync import evaluate_final_lips
    from rapidocr_onnxruntime import RapidOCR
    m=validate(manifest);folder=Path(directory);folder.mkdir(exist_ok=True,parents=True)
    started=time.monotonic()
    audio,sr=extract_audio16k(video,folder/'signal.wav')
    structural=gate(video,dict(m,subtitles=m.get('measuredCaptions',m['subtitles'])),audio,sr,deck=deck,viewport=slide_rect,zones={'avatar':avatar_rect,'subtitle':subtitle_rect})
    t=time.monotonic()
    from concurrent.futures import ThreadPoolExecutor
    contiguous=(spoken_tracks[0]['startSec']==0 and abs(spoken_tracks[-1]['endSec']-m['duration'])<.001
                and all(abs(a['endSec']-b['startSec'])<1e-6 for a,b in zip(spoken_tracks,spoken_tracks[1:])))
    alignment='utterance_pcm' if contiguous else 'continuous'
    spans=[dict(sentence_id=x['id'],start=x['startSec'],end=x['endSec']) for x in spoken_tracks]
    with ThreadPoolExecutor(5) as workers:
        speech_future=workers.submit(spoken_sensor_risks,video,folder/'speech',spoken_tracks,alignment=alignment)
        voices_future=workers.submit(speaker_scan,audio,sr,spans)
        visual_future=workers.submit(visual_sensor_risks,video,folder/'visual',avatar_region=avatar_rect,sample_fps=10,edit_points=edit_points)
        screen_future=workers.submit(scan_video,video,slide_rect,face_rect,m['pages'],hand_roi=avatar_rect)
        lip_future=workers.submit(evaluate_final_lips,video,folder/'lip-sync',avatar_region=avatar_rect)
        speech=speech_future.result()
        voices,alerts=voices_future.result()
        visual=visual_future.result()
        video_data=screen_future.result()
        lips=lip_future.result()
    (folder/'screen.json').write_text(json.dumps(video_data,ensure_ascii=False,allow_nan=False))
    ocr=RapidOCR(intra_op_num_threads=4,inter_op_num_threads=1)
    cap=cv2.VideoCapture(str(video));observations=[];conflicts=[]
    try:
        x,y,w,h=slide_rect
        for page in m['pages']:
            candidates=[]
            for fraction in (.65,.76,.86):
                moment=page['start']+fraction*(page['end']-page['start']);cap.set(0,moment*1000)
                ok,f=cap.read();ok2,g=cap.read()
                if not ok or not ok2:raise ValueError('Unable to decode an OCR frame')
                roi=g[y:y+h,x:x+w];candidates.append((float(cv2.absdiff(roi,f[y:y+h,x:x+w]).mean()),moment,roi))
            mad,moment,roi=min(candidates,key=lambda q:q[0])
            lines,_=ocr(roi);text=' '.join(l[1] for l in lines or [])
            observations.append(dict(page=page['pageId'],at=moment,text=text,mad=mad))
            script=''.join(z['text'] for z in m['sentences'] if z['pageId']==page['pageId'])
            transcript=''.join(z['recognizedText'] for z in speech['sentences'] if page['start']<=z['startSec']<page['end'])
            from .risk_funnel import keywords
            targets=page.get('keyTerms')
            if targets is None:targets=sorted(x for x in keywords(script)&keywords(transcript) if len(x)>=4 and x.isascii())
            conflicts.extend(consistency(page,text,script,transcript,targets))
    finally:cap.release()
    signals=[*alerts,*speech['alarms'],*visual['alarms'],*video_data['alarms'],*conflicts,*lip_alarms(lips)]
    elapsed=time.monotonic()-t
    fixes={}
    offsets=[a for a in signals if a['code']=='lip_sync' and a['severity']=='P0']
    if offsets and all(abs(a['metrics']['offset']-offsets[0]['metrics']['offset'])<=.12 for a in offsets) and not any(a['endSec']<b['startSec'] for a,b in zip(offsets,offsets[1:])):
        def recheck(path):
            review=evaluate_final_lips(path,folder/'lip-recheck',avatar_region=avatar_rect)
            return lip_alarms(review)
        fixes['lip_sync']=fix_once(video,offsets,folder/'offset-repaired.mp4',recheck,reference=reference)
    from .risk_review import rescan,verify_signals,page_dictation
    with ThreadPoolExecutor(2) as pool:
        context=pool.submit(page_dictation,audio,sr,m,speech['alarms'])
        secondary,shifted=rescan(video,folder,speech,avatar_rect)
        secondary['pageWords']=context.result()
    (folder/'secondary.json').write_text(json.dumps(secondary,ensure_ascii=False))
    confirmed,rejected=verify_signals(signals,speech,secondary,shifted,visual['telemetry'],visual['blinkGapReviews'])
    summary=arbitrate(video,folder,m,[structural['alarms'],confirmed],face=face_rect,attempts=fixes,screen=video_data,avatar=avatar_rect)
    summary.update(rawSignals=signals,additionalDismissals=rejected,layer1=structural,
                   fullIntervals=True,layer3WallSeconds=time.monotonic()-t-elapsed)
    summary.update(voiceMeasurements=voices,ocr=observations,layer1Seconds=structural['elapsed'],layer2Seconds=elapsed,totalSeconds=time.monotonic()-started,manifestRevision=m['revision'])
    (folder/'risk-report.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False))
    return summary
