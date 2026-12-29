"""Acceptance checks for the actual 4090 outputs. Missing media fails the test."""
import json
import os
from pathlib import Path
import cv2
import numpy as np
from agents.s4_v2_avatar_agent import choose,ENGINES
from app.avatar_layout import stage_split
from app.avatar_review import inspect
from app.risk_face_models import RiskFaceModels
from app.avatar_local_inpaint import jaw_mask

B=Path(os.environ['SMARTCOURSE_M4_RUNTIME'])
def read(p):return json.loads((B/p).read_text())
def video(name):
    p=B/'videos'/(name+'.mp4')
    assert p.is_file(),f'Missing real render: {p.name}'
    return p

def check_movie(file,seconds=None):
    cap=cv2.VideoCapture(str(file))
    assert cap.isOpened()
    fps=cap.get(5)
    n=0
    while cap.grab():n+=1
    cap.release()
    if seconds is not None:assert n==round(seconds*fps)
    assert n>0
    return n,fps

def compare(old,new,start,end,delta,mouth=False):
    left,right=[cv2.VideoCapture(str(p)) for p in [old,new]]
    assert left.get(5)==right.get(5)==30
    count=int(left.get(7))
    assert int(right.get(7))==count+delta
    changed=0
    detector=RiskFaceModels(B/'models') if mouth else None
    try:
        for i in range(count+delta):
            ok,y=right.read()
            assert ok
            if i==end+delta:left.set(1,end)
            if not mouth and start<=i<end+delta:continue
            ok,x=left.read()
            assert ok
            if start<=i<end+delta:
                pts=detector.measure(x,i/30,identity=False)['landmarks']
                mask=jaw_mask(x.shape,pts[:,:2]/[x.shape[1],x.shape[0]])
                assert np.array_equal(x[mask==0],y[mask==0])
                changed+=int(not np.array_equal(x,y))
            else:assert np.array_equal(x,y),i
    finally:
        left.release()
        right.release()
        if detector:detector.close()
    if mouth:assert changed>0

def test_T4_01():
    b=read('engine-benchmark.json')
    assert {r['engine'] for r in b['candidates']}==set(ENGINES)
    assert b['winner'] and b['winner']==choose(b['candidates'])
    for r in b['candidates']:
        if r['status']!='MEASURED':
            assert r['error'] and (B/r['log']).is_file()
            continue
        check_movie(B/r['forward'],10)
        check_movie(B/r['patch'],5)
        curve=[json.loads(line) for line in (B/r['curve']).read_text().splitlines()]
        assert max(x['usedMiB'] for x in curve)<=42000 and curve[-1]['usedMiB']<500
        assert not r['oom']
    assert (B/'visuals/benchmark_4models_compare.png').is_file()

def review(name,duration,edges=(),mouth=False):
    path=video(name)
    assert check_movie(path,duration)[1]==30
    cap=cv2.VideoCapture(str(path))
    rect=[0,0,int(cap.get(3)),int(cap.get(4))]
    cap.release()
    report=inspect(path,B/'tests'/name,rect,edges,mouth=mouth)
    assert report['passed'],report
    return report

def test_T4_02():
    q=review('lecturer_60s_podium',60)
    assert 6<=q['blinkRate']<=28 and q['maxBlinkGap']<12

def test_T4_03():
    a=review('warm_smile_point_left',10)
    b=review('serious_focused_emphasis_two_hands',10)
    assert a['smile']-b['smile']>=.15
    assert (B/'visuals/expression_gesture_compare.png').is_file()
    assert read('gesture-review.json')['directionAndFingersApproved'] is True

def test_T4_04():
    key='tier1_pronunciation_repaired'
    r=read('videos/'+key+'.json')
    assert r['tier']==1 and r['oldSpoken']=='APS' and r['newSpoken']=='PyAsk'
    compare(video('lecturer_60s_podium'),video(key),r['startFrame'],r['endFrame']+1,0,True)
    review(key,60,[r['startFrame']/30,(r['endFrame']+1)/30],True)
    assert r['mouthBoundaryDeltaE']<=3 and (B/'visuals/tier1_mouth_inpaint_strip.png').is_file()

def test_T4_05():
    for key,delta in [('tier2_expression_repaired',0),('tier2_longer_pronunciation_repaired',27)]:
        r=read('videos/'+key+'.json')
        assert r['tier']==2 and r['rollbackIdentical'] and r['anchorSteps']>0
        compare(video('lecturer_60s_podium'),video(key),r['startFrame'],r['endFrame']+1-delta,delta)
        review(key,60+delta/30,[r['startFrame']/30,(r['endFrame']+1)/30])
        assert r['audioFrameDifference']==0
    assert (B/'visuals/tier2_boundary_t1_t2_strip.png').is_file()

def test_T4_06():
    path=video('smartcourse_v2_final_demo')
    assert check_movie(path)[1]==30
    cap=cv2.VideoCapture(str(path))
    assert (cap.get(3),cap.get(4))==(1920,1080)
    cap.release()
    q=read('final/risk-report.json')
    assert len(q['modalities'])==6 and not any(c['severity']=='P0' for c in q['cards'])
    r=read('final/synchronization.json')
    assert r['observations'] and max(max(x)-min(x) for x in r['observations'])<=.25
    assert r['layout']==stage_split(1) and r['overlapPixels']==0
    assert r['visibleTerms']==['PyAsk','李行'] and not r['forbiddenAsrHits']
