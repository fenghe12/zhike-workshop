"""Restore an identified outage from a verified same-lesson render, preserving the current audio."""
import cv2
import json
import numpy as np
import os
from pathlib import Path
import subprocess
from .time_range_repair import RepairValidationError

def verified_reference(app,base,owner,code,source):
    from .course_access import require_course
    from .mooc_media import _stamp
    parent_id=base.get('baseTaskId')
    if not parent_id:raise RepairValidationError('该版本没有可验证的上一版视频',['verifiedPreviousVideo'])
    previous=app.get_task(parent_id)
    require_course(previous,owner,'edit')
    root=Path(app.pipeline_runner._task_root(parent_id)).resolve()
    state_path=root/'mooc-checks'/f'review-{code}.json'
    if not state_path.is_file():raise RepairValidationError('上一版尚未完成视频质检',['verifiedPreviousVideo'])
    state=json.loads(state_path.read_text())
    active=json.loads((source/'mooc-checks'/f'review-{code}.json').read_text())
    if (state['status']!='complete' or state['taskId']!=parent_id or state['p0Count'] or
            state['lessonId']!=active['lessonId'] or state['layout']!=active['layout']):
        raise RepairValidationError('上一版与当前讲次或版式不符，或仍有严重风险',['verifiedPreviousVideo'])
    version=state['inputVersions'][0]
    video=Path(version['path']).resolve()
    if not video.is_relative_to(root) or not video.is_file() or _stamp(video)!=version:
        raise RepairValidationError('上一版视频与质检记录不一致',['verifiedPreviousVideo'])
    return video

def restore(source,reference,output,start,end):
    source,reference,output=map(Path,(source,reference,output))
    output.parent.mkdir(parents=True,exist_ok=True)
    first,last=round(start*30),round(end*30)
    left,right=[cv2.VideoCapture(str(p)) for p in (source,reference)]
    try:
        n=int(left.get(7))
        if not 0<=first<last<=n or last-first>=n:
            raise ValueError('无有效局部画面范围')
        if any(left.get(k)!=right.get(k) for k in (3,4,5,7)) or left.get(5)!=30:
            raise ValueError('两版视频的时钟或画面尺寸不一致')
        # Confirm neighboring frames independently on both sides of the edit.
        errors=[]
        for i in (*range(max(0,first-5),first),*range(last,min(n,last+5))):
            frames=[]
            for cap in [left,right]:
                cap.set(1,i)
                ok,img=cap.read()
                if not ok:raise ValueError('无法解码待比较的相邻画面')
                frames.append(img)
            errors.append(float(cv2.absdiff(*frames).mean()))
        if max(errors)>2:raise ValueError('前后相邻画面不匹配，拒绝跨版本替换')
    finally:
        left.release()
        right.release()
    # Use a single decoder for verification and RGB conversion, including chroma rounding.
    caps=[cv2.VideoCapture(str(p)) for p in (source,reference)]
    width,height=(int(caps[0].get(k)) for k in (3,4))
    cmd=[os.environ['SMARTCOURSE_FFMPEG'],'-v','error','-nostdin','-n','-f','rawvideo',
         '-video_size',f'{width}x{height}','-pix_fmt','bgr24','-framerate','30','-i','pipe:0',
         '-i',str(source),'-map','0:v:0','-map','1:a:0','-c:v','libx264rgb','-threads','3',
         '-crf','0','-preset','veryfast','-c:a','copy',str(output)]
    try:
        caps[1].set(1,first)
        with subprocess.Popen(cmd,stdin=subprocess.PIPE) as writer:
            for k in range(n):
                inside=first<=k<last
                if inside and not caps[0].grab():raise RuntimeError('当前视频缺帧')
                ok,frame=caps[int(inside)].read()
                if not ok:raise RuntimeError(f'原始帧读取失败 {k}')
                writer.stdin.write(frame.tobytes())
            writer.stdin.close()
            if writer.wait():raise RuntimeError('画面恢复编码失败')
    finally:
        for cap in caps:cap.release()
    return dict(firstFrame=first,endFrameExclusive=last,totalFrames=n,neighborMad=errors)
