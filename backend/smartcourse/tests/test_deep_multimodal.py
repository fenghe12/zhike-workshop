import pytest,json,os
from pathlib import Path
from app.risk_gate import structure
from app.lesson_manifest import load
from app.risk_funnel import consistency
from app.pptx_animation_compiler import path_segments
B=Path(os.environ['SMARTCOURSE_DEEP'])
def read(n):return json.loads((B/n).read_text())
@pytest.mark.parametrize('n',range(1,13))
def test_measured_injection(n):
    case=read('logs/matrix.json')['cases'][n-1]
    assert case['passed'] and all(case['detections'].values()),case
    if n==2:assert case['detections']['identity'][0]['metrics']['cosine']<.5<case['originalCosine']
    if n==3:assert abs(case['measuredDelta']-6)<.05
    if n==5:assert case['detections']['overlap'][0]['metrics']['iou']>.08
    if n==6:assert case['detections']['face'][0]['endSec']<=4.4
    if n==7:assert case['detections']['frozen'][0]['endSec']>2
    if n==8:assert abs(case['detections']['offset'][0]['metrics']['observed'][0]-7)<.05
    if n==9:
        r=case['ocr']
        assert '5000' in r['before']['ocr'] and '6988' in r['after']['ocr']
        assert '6988' in r['actualAsr'].replace(',','')
        assert r['before']['issues'] and not r['after']['issues']
    if n==10:assert len(case['detections']['swap'])==5
    if n==11:assert any(len(h['landmarks'])==21 for a in read('work/faults/hands.json')['measurements'] for h in a['hands'])
    if n==12:
        assert read('work/auto-pause/after/lip-sync-review.json')['passed']
        assert len(case['after'])==6 and max(x['offset'] for x in case['after'])<=.16
        assert (B/'work/auto-pause/repaired.mp4').stat().st_size>0

def test_review():
    q=read('followup/work/full/risk-report.json')
    assert not read('logs/matrix.json')['baselineP0']
    assert not q['layer1']['alarms'] and q['layer1']['elapsed']<2
    assert not any(x['severity']=='P0' for x in q['cards'])
    assert q['manualReviewRatio']<=.18
    assert all(x['repairRecipe'] and Path(x['thumbnail']).is_file() for x in q['cards'] if x['severity']!='P2')
    assert len(q['ocr'])==10 and len(q['voiceMeasurements'])==109
    assert read('followup/work/full/screen.json')['decodedFrames']==26796 and len(read('followup/work/full/lip-sync/lip-sync-review.json')['windows'])==179

def test_actual_motion_and_pixels():
    q=read('logs/pixels.json');e=read('logs/fidelity.json')
    assert q['repeat']['identical']==q['repeat']['frames']==210
    assert q['patch']['frames']==450 and q['patch']['outsideEqual']==240 and q['patch']['avatarEqual']==450 and q['patch']['audioIdentical']
    assert e['layers']['maxDifference']==0
    assert all(abs(v['firstVisibleChange']-v['scheduled'])<1 for v in e['animation'] if v['type']!='gif')
    assert any(v['type']=='gif' and v['changedFrames']>30 for v in e['animation'])
    assert path_segments('M 0 0 L .2 0 C .2 .1 .3 .1 .4 .3 Z E')[-1]==['Z']
    assert read('logs/native-http.json')['originalBytesAndMtimeEqual']
    before=read('work/compiled/animation-ir.json');after=json.loads(next((B/'work/revised/native-edits').glob('*/layers/animation-ir.json')).read_text())
    for x,y in zip(before['effects'],after['effects'],strict=True):
        assert abs(x['start']-y['start']-(.5 if x['type']=='scale' else 0))<1e-6
