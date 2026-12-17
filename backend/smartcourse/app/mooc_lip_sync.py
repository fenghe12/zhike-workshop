"""CPU SyncNet evaluation of the actual face and soundtrack in the final video."""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path


def locate_actual_face(video,start,seconds,avatar_region):
    import cv2
    import numpy as np
    from .risk_face_models import RiskFaceModels
    detector=RiskFaceModels(Path(os.environ['SMARTCOURSE_M2_RUNTIME'])/'models')
    ax,ay,aw,ah=map(int,avatar_region)
    if ax<0 or ay<0 or aw<32 or ah<32:raise ValueError('Explicit actual avatar region is invalid.')
    capture=cv2.VideoCapture(str(video));boxes=[]
    try:
        for offset in np.linspace(.15,max(.15,seconds-.15),10):
            capture.set(cv2.CAP_PROP_POS_MSEC,(start+float(offset))*1000);ok,frame=capture.read()
            if not ok:raise RuntimeError('最终视频的实际面部检查画面无法读取。')
            avatar=frame[ay:ay+ah,ax:ax+aw]
            if avatar.shape[:2]!=(ah,aw):raise ValueError('最终视频中的实际人物区域与合成布局不一致。')
            face=detector.locate(frame,avatar_region)
            if face is not None:boxes.append([face[0]-ax,face[1]-ay,face[2],face[3]])
    finally:capture.release();detector.close()
    if len(boxes)<8:raise ValueError('最终人物画面无法可靠定位面部，不能认定唇形同步通过。')
    boxes=np.asarray(boxes,dtype=float);centers=boxes[:,:2]+boxes[:,2:]/2
    size=min(aw,ah,math.ceil(max(boxes[:,2:].max()*1.5,(centers.max(axis=0)-centers.min(axis=0)).max()+boxes[:,2:].max())))
    center=np.median(centers,axis=0);x=max(0,min(aw-size,round(center[0]-size/2)));y=max(0,min(ah-size,round(center[1]-size/2)))
    return {'x':ax+x,'y':ay+y,'size':size,'actualAvatarRegion':[ax,ay,aw,ah],'locatedSamples':len(boxes),'requestedSamples':10,
            'method':'actual_final_video_face_detection_and_union_crop'}


def evaluate_final_lips(video,directory,*,example_only=False,avatar_region=None,review_starts=None):
    if not example_only and (not isinstance(avatar_region,(list,tuple)) or len(avatar_region)!=4):
        raise ValueError('Explicit actual avatar region is required for final-video face location.')
    import torch
    torch.set_num_threads(int(os.environ.get('SMARTCOURSE_SYNCNET_THREADS','8')))
    repository=Path(os.environ['SMARTCOURSE_SYNCNET_REPOSITORY'])
    model=Path(os.environ['SMARTCOURSE_M2_RUNTIME'])/'models/syncnet_v2.model'
    if not (repository/'SyncNetInstance.py').is_file() or not model.is_file():raise RuntimeError('独立 SyncNet 源码或模型未配置。')
    sys.path.insert(0,str(repository))
    from SyncNetInstance import SyncNetInstance
    from .mooc_acceptance import inspect_media
    from .mooc_manim import write_json
    from .mooc_media import _stamp
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    evaluator=SyncNetInstance(device='cpu');evaluator.loadParameters(str(model))
    actual_media=inspect_media(video);video_duration=actual_media['durationSeconds']
    actual_video_durations=[float(s['duration']) for s in actual_media['streams'] if s['codec_type']=='video' and s.get('duration')]
    actual_audio_durations=[float(s['duration']) for s in actual_media['streams'] if s['codec_type']=='audio' and s.get('duration')]
    if not actual_audio_durations:raise ValueError('Actual final video has no measured soundtrack duration.')
    duration=min(video_duration,*actual_video_durations,*actual_audio_durations);rows=[];issues=[]
    starts=[0] if example_only else sorted({*range(0,max(1,math.floor(duration-5)+1),5),max(0,duration-5)})
    scope='official_tool_validation_only' if example_only else 'actual_final_video_all_windows'
    if review_starts is not None:
        starts=sorted(set(review_starts))
        if example_only or not starts or any(not math.isfinite(t) or t<0 or t+5>duration+.0001 for t in starts):
            raise ValueError('复查窗口越界或为空')
        scope='targeted_overlapping_windows'
    ffmpeg=os.environ.get('SMARTCOURSE_FFMPEG','ffmpeg')
    for number,start in enumerate(starts,1):
        folder=directory/f'window-{number:04d}';folder.mkdir(exist_ok=True)
        seconds=min(5,duration-start);clip=Path(video)
        if example_only:
            crop={'method':'unaltered_official_syncnet_example','locatedSamples':None}
        else:
            try:crop=locate_actual_face(video,start,seconds,avatar_region)
            except (ValueError,RuntimeError)as error:
                issue={'window':number,'start':start,'duration':seconds,'message':str(error)}
                issues.append(issue);rows.append({'start':start,'duration':seconds,'faceLocated':False,
                    'sourceVideo':str(video),'status':'failed_actual_face_location','actualIssue':issue})
                write_json(folder/'measurement.json',rows[-1])
                write_json(directory/'progress.json',{'completedWindows':len(rows),'totalWindows':len(starts),
                    'issues':issues,'sourceVideo':str(video),'videoVersion':_stamp(video),
                    'scope':scope})
                continue
            clip=folder/'actual-face-and-audio.avi'
            subprocess.run([ffmpeg,'-y','-v','error','-ss',str(start),'-i',str(video),'-t',str(seconds),
                '-vf',f'crop={crop["size"]}:{crop["size"]}:{crop["x"]}:{crop["y"]},scale=224:224,fps=25',
                '-ar','16000','-ac','1','-c:v','libx264','-crf','18','-preset','veryfast','-c:a','pcm_s16le',str(clip)],
                check=True,capture_output=True,timeout=180)
        options=argparse.Namespace(tmp_dir=str(folder/'decoded-frames'),reference='actual',batch_size=8,vshift=15)
        with torch.inference_mode():offset,confidence,distances=evaluator.evaluate(options,str(clip))
        offset_frames=int(offset);confidence=float(confidence)
        row={'start':start,'duration':seconds,'actualFace':crop,'offsetFramesAt25Fps':offset_frames,
            'absoluteOffsetSeconds':abs(offset_frames)/25,'confidence':confidence,'sourceVideo':str(video),
            'inspectedFaceAndAudio':str(clip),'actualSensorInput':evaluator.actual_input_measurement,
            'method':'independent_syncnet_actual_final_video_cpu'}
        row['severity']='P0' if not math.isfinite(confidence) or confidence<3 or row['absoluteOffsetSeconds']>.30 else 'P1' if confidence<4 or row['absoluteOffsetSeconds']>.16 else 'P2'
        if not math.isfinite(confidence) or confidence<4:
            issues.append({'window':number,'start':start,'message':'实际面部与声音的同步置信度不足，无法通过。','measurements':row})
        if row['absoluteOffsetSeconds']>.16:
            issues.append({'window':number,'start':start,'message':'实际唇形与声音偏差超过 0.3 秒。','measurements':row})
        rows.append(row);write_json(folder/'measurement.json',row)
        write_json(directory/'progress.json',{'completedWindows':len(rows),'totalWindows':len(starts),'issues':issues,
            'scope':scope})
    result={'scope':scope,
        'method':'independent_syncnet_actual_sound_and_face','source':str(video),'videoVersion':_stamp(video),'durationSeconds':duration,'actualVideoDurationSeconds':video_duration,
        'actualSoundtrackDurationSeconds':min(actual_audio_durations),'trailingVideoWithoutSoundSeconds':video_duration-duration,
        'windows':rows,'issues':issues,'passed':not issues,'maximumAllowedOffsetSeconds':.3,
        'minimumAcceptedConfidence':4,'p0ConfidenceThreshold':3,'p0OffsetThresholdSeconds':.30,'p1OffsetThresholdSeconds':.16,'faceModel':'mediapipe_face_detector_multiscale_cpu','syncModel':'official_syncnet_v2_cpu',
        'manualReview':'pending','courseAcceptance':'not_passed' if example_only else 'lip_sync_only'}
    write_json(directory/'lip-sync-review.json',result);return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--video',required=True);parser.add_argument('--directory',required=True)
    parser.add_argument('--official-example-only',action='store_true')
    parser.add_argument('--avatar-region',nargs=4,type=int);args=parser.parse_args()
    result=evaluate_final_lips(Path(args.video),Path(args.directory),example_only=args.official_example_only,avatar_region=args.avatar_region)
    print(json.dumps({k:v for k,v in result.items() if k not in {'windows','issues'}},ensure_ascii=False))
    if not result['passed']:raise SystemExit(2)


if __name__=='__main__':main()
