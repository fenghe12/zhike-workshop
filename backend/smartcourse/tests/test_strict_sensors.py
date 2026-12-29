import json,os
from pathlib import Path
import pytest
R=Path(os.environ['SMARTCOURSE_M2_RUNTIME'])
def read(p):return json.loads(p.read_text())
@pytest.mark.parametrize('kind,code,start,end',[
 ('3a','face_expression_distortion',10,10.6),('3b','face_expression_distortion',15,15.5),
 ('identity','identity_drift',22,27),('stiffness','upper_face_pixel_freeze',5,20),
 ('integrity','black_screen',8,8.4),('integrity','frozen_frame',15,15.8),
 ('misreading','speech_misreading',2.46,12.34)])
def test_physical_fault(kind,code,start,end):
    report=read(R/'work/final'/kind/('spoken-sensor-report.json' if kind=='misreading' else 'visual-sensor-report.json'))
    hits=[a for a in report['alarms'] if a['code']==code and start<a['endSec'] and a['startSec']<end]
    assert hits
    if kind=='identity':assert [a['startSec'] for a in hits]==[22,23,24,25,26]
    if kind in ('3a','3b'):assert max(min(end,a['endSec'])-max(start,a['startSec']) for a in hits)>=.3
    if kind=='misreading':assert hits[0]['metrics']['coverage']<.5

def test_full_and_clean():
    full=read(R/'work/final/full/risk-report.json')
    assert full['decodedFrames']==26796 and full['missingFaceSamples']==0
    assert full['elapsedSeconds']<=480 and full['manualReviewRatio']<=.3
    assert all(card['severity']!='P0' for card in full['cards'])
    assert not read(R/'work/final/baseline-30s/visual-sensor-report.json')['alarms']
    assert not any(x['severity']=='P0' for x in read(R/'work/final/baseline-30s/spoken-sensor-report.json')['alarms'])
    assert (R/'visuals/m2_l01_all_alarms_contact_sheet.jpg').is_file()
