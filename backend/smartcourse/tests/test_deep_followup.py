"""CPU integration checks using the measured course, fault videos and retained narration."""
import json
import os
from pathlib import Path
import subprocess

import cv2
import numpy as np
import pytest
from app.risk_signals import scan_video
from app.risk_funnel import arbitrate

B = Path(os.environ['SMARTCOURSE_DEEP'])
D = B / 'followup'

def load(p):
    return json.loads(p.read_text())

@pytest.mark.parametrize('name,expected', [('clean',None), ('extra','hand_extra_contour'), ('fused','hand_fused_contour')])
def test_hand_video(name,expected):
    cv2.setNumThreads(1)
    video = D/'media'/f'{name}.mp4'
    data = scan_video(video,[0,0,640,960],[170,320,250,230],[dict(start=0,end=5,pageId=1)],hand_fps=5)
    assert data['decodedFrames']==150
    report = arbitrate(video,D/'work'/name,dict(duration=5),[[],data['alarms']],screen=data,avatar=[0,0,640,960])
    alerts = [a for c in report['cards'] for a in c['reasons']]
    if not expected:
        assert not alerts
        return
    hits = [a for a in alerts if a['code']==expected]
    assert hits and all(a['frameVote']['positive']==3 and 1.5<=a['startSec']<2.1 and 3.4<=a['endSec']<=3.8 for a in hits)
    assert not any(a['code'].endswith('_contour') and a['code']!=expected for a in alerts)

@pytest.mark.parametrize('start,sample', [(745,'auto-full'),(615,'auto-pause')])
def test_actual_repair(start,sample):
    ref = B/'work'/sample/'baseline.mp4'
    out = D/'media'/f'{start}-repaired.mp4'
    result = load(D/'logs'/f'repair-{start}.json')
    assert result['passed'] and result['attempts']==1 and result['referenceAlignment']['lagSamples']==19200
    windows = load(D/'work'/f'check-{start}'/'lip-sync-review.json')['windows']
    assert len(windows)==6 and all(w['absoluteOffsetSeconds']<=.16 and w['confidence']>=4 for w in windows)
    def pcm(p):
        return subprocess.check_output([os.environ['FF'],'-nostdin','-v','error','-i',str(p),'-vn','-ar','48000','-ac','1','-f','s16le','-'])
    original=pcm(ref)
    assert len(original)==2880000 and original==pcm(out)
    left,right = (cv2.VideoCapture(str(p)) for p in (ref.with_name('injected.mp4'),out))
    try:
        for i in range(900):
            a,x=left.read()
            b,y=right.read()
            assert a and b and np.array_equal(x,y),i
        assert not left.read()[0] and not right.read()[0]
    finally:
        left.release()
        right.release()

def test_complete_spans():
    q=load(D/'work/full/reviewed.json')
    assert q['fullIntervals'] and len(q['modalities'])==6
    union=np.zeros(round(q['durationSec']*3000),dtype=bool)
    for c in q['cards']:
        if c['severity']=='P2':
            continue
        assert c['severity']=='P1'
        for a in c['reasons']:
            start,end=a.get('fullSpan',(a['startSec'],a['endSec']))
            assert c['startSec']<=start and end<=c['endSec']
        union[max(0,round((c['startSec']-1.5)*3000)):round(c['endSec']*3000)]=True
    assert union.mean()==pytest.approx(q['manualReviewRatio'],abs=.00001)
    assert union.mean()<=.18
