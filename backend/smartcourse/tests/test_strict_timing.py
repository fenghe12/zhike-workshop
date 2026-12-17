from .test_m1_pronunciation_lexicon import api_server,http
import shutil,json,os,time,cv2,numpy as np
from pathlib import Path
from app.mooc_lip_sync import evaluate_final_lips
R=Path(os.environ['SMARTCOURSE_M1_RUNTIME'])
def dispatch(api):
    app=api['app'];root=api['root'];src=root/'s5/timing.mp4';src.parent.mkdir(exist_ok=True)
    shutil.copy2(R/'work/initial-faults/lip-offset.mp4',src)
    url='/artifacts/'+str(src.relative_to(app.settings.artifact_root))
    app.mutate_task(root.name,lambda row,_:row['outputs'].update(s5={'languages':{'zh-CN':{'video':url}}}))
    before=src.read_bytes(),src.stat().st_mtime_ns
    status,result=http(api,'POST','/time-range-repair',dict(lessonId='L01',startSec=.1,endSec=30.0,instruction='音画同步提前0.40秒'))
    assert status==202,result
    job=Path(result['result']['jobFile'])
    while True:
        state=json.loads(job.read_text())
        if state['state'] not in ['QUEUED','RUNNING']:break
        time.sleep(.5)
    assert state['state']=='RENDERED_PENDING_QA',state
    return src,Path(state['outputVideo']),before,result
def test_complete_render(api_server):
    src,dst,before,result=dispatch(api_server)
    videos=R/'videos'
    shutil.copy2(src,videos/'m2_timing_before.mp4');shutil.copy2(dst,videos/'m2_timing_repaired.mp4')
    a,b=cv2.VideoCapture(str(src)),cv2.VideoCapture(str(dst));frames=0;outside=0;images=[]
    while True:
        ok,x=a.read();ok2,y=b.read();assert ok==ok2
        if not ok:break
        assert np.array_equal(x,y)
        if frames<3:outside+=1
        if frames in [2,3,888,899]:
            z=np.hstack([cv2.resize(v[810:935,1620:1745],(300,300)) for v in [x,y]])
            cv2.putText(z,'%.3fs    before                     after'%(frames/30),(5,285),0,.55,(0,225,255),1)
            images.append(z)
        frames+=1
    a.release();b.release()
    assert frames==900 and outside==3
    cv2.imwrite(str(R/'visuals/m2_timing_repair_before_after.jpg'),np.vstack(images))
    reviews=[evaluate_final_lips(v,R/'work'/('sync-'+k),avatar_region=[1550,750,300,300]) for v,k in [(src,'before'),(dst,'after')]]
    offsets=[[w['absoluteOffsetSeconds'] for w in q['windows']] for q in reviews]
    (R/'logs/timing.json').write_text(json.dumps(dict(frames=frames,outsideIdentical=outside,offsets=offsets,revision=result['id']),indent=2))
    assert min(offsets[0])>=.4 and max(offsets[1])<=.16
def test_independent_rollback(api_server):
    api=api_server;app=api['app'];root=api['root']
    app.mooc.update(api['courseId'],lambda course:course['lessons'][0].update(taskId=root.name))
    src,dst,before,result=dispatch(api)
    status,data=http(api,'POST','/revisions/'+result['id']+'/rollback',{})
    assert status==200 and data['restoredTaskId']==root.name and (src.read_bytes(),src.stat().st_mtime_ns)==before
    assert (Path(result['historyDirectory'])/'previous-course.json').exists()
    (R/'logs/rollback.json').write_text(json.dumps(data,indent=2))
