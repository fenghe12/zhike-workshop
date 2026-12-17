"""Remote-only real media measurements and authenticated repair integration."""
import copy,json,os,shutil,time
from pathlib import Path
import pytest
from app.time_range_repair import parse_time_range,RepairValidationError
from .test_m1_pronunciation_lexicon import api_server,http
R=Path(os.environ['SMARTCOURSE_M2_RUNTIME']);RUN=R/'revision2';RESULTS=RUN/'results';RESULTS.mkdir(exist_ok=True)


def save(test,**value):(RESULTS/(test+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2))
def read(path):return json.loads(Path(path).read_text())
def visual(kind):return read(RUN/'final'/kind/'visual-sensor-report.json')
def overlapping(rows,code,a,b):return [r for r in rows if r['code']==code and r['startSec']<b and r['endSec']>a]


def test_T2_01_real_misreading():
    value=read(RUN/'misreading/spoken-sensor-report.json')
    hits=overlapping(value['alarms'],'speech_misreading',2.46,12.34)
    save('T2-01',passed=bool(hits),injection=[2.46,12.34],detected=hits,asrWords=value['words'],sentences=value['sentences'])
    assert hits
    assert value['audioSampleRate']==16000 and value['words']


def test_T2_02_real_upper_face_freeze():
    value=visual('stiffness');hits=overlapping(value['alarms'],'upper_face_pixel_freeze',5,20)
    save('T2-02',passed=bool(hits),injection=[5,20],detected=hits,allAlarms=value['alarms'])
    assert hits


def test_T2_03_real_mouth_distortion():
    value=visual('distortion');hits=overlapping(value['alarms'],'face_expression_distortion',10,10.5)
    assert not overlapping(visual('baseline-30s')['alarms'],'face_expression_distortion',0,30)
    assert any(abs(r['startSec']-10)<=.1 and abs(r['endSec']-10.5)<=.1 for r in hits)
    save('T2-03',passed=bool(hits),injection=[10,10.5],detected=hits,allAlarms=value['alarms'])
    assert hits,'The physical mouth deformation was not detected by the required expression sensor'


def test_T2_04_real_lip_offset():
    shifted=read(RUN/'lip-offset/syncnet/lip-sync-review.json')
    baseline=read(RUN/'baseline-30s/syncnet/lip-sync-review.json')
    pairs=[{'start':a['start'],'baselineOffsetFrames':a.get('offsetFramesAt25Fps'),'shiftedOffsetFrames':b.get('offsetFramesAt25Fps'),
        'shiftedConfidence':b.get('confidence'),'measuredOffsetDeltaSeconds':abs(a.get('offsetFramesAt25Fps',0)-b.get('offsetFramesAt25Fps',0))/25}
        for a,b in zip(baseline['windows'],shifted['windows'])]
    hits=[row for row in shifted['windows'] if row.get('absoluteOffsetSeconds',0)>.3]
    responsive=[p for p in pairs if abs(p['measuredOffsetDeltaSeconds']-.4)<=.08]
    save('T2-04',passed=bool(hits) and len(responsive)>=4,injectedAudioDelaySeconds=.4,detected=hits,pairedMeasurements=pairs)
    assert hits and len(responsive)>=4,'SyncNet must respond to the actual injected delay, beyond merely flagging baseline low confidence'


def test_T2_05_real_black_freeze_face_swap():
    value=visual('integrity');spec=[('black_screen',8,8.4),('frozen_frame',15,15.8),('identity_drift',22,27)]
    measurements=[{'code':code,'injection':[a,b],'detected':overlapping(value['alarms'],code,a,b)} for code,a,b in spec]
    base=visual('baseline-30s')
    reference=[row['cosineSimilarity'] for row in base['identitySamples']]
    swapped=[row['cosineSimilarity'] for row in value['identitySamples'] if 22<=row['timeSec']<27]
    assert len(swapped)==5 and max(swapped)<.45<min(reference)
    assert not any(r['code'] in {'identity_drift','frozen_frame'} for r in base['alarms'])
    assert [r['startSec'] for r in measurements[2]['detected']]==[22,23,24,25,26]
    assert any(r['startSec']<=15 and r['endSec']>=15.8 for r in measurements[1]['detected'])
    passed=all(row['detected'] for row in measurements)
    save('T2-05',passed=passed,measurements=measurements,sfaceThreshold=.45,baselineCosines=reference,swapCosines=swapped)
    assert passed


def test_T2_06_actual_full_L01():
    from collections import Counter
    from app.mooc_risk_qa import aggregate_risks
    base=visual('baseline-30s')
    baseline=aggregate_risks(base['alarms'],base['durationSec'],source=base['source'],scope=['B','integrity'])
    seconds=sum(c['endSec']-c['startSec'] for c in baseline['cards'] if c['severity'] in ('P0','P1'))
    rate=seconds/base['durationSec']
    full=visual('full')
    report=read(RUN/'final/full/risk-report.json')
    counts=dict(Counter(a['code'] for a in full['alarms']))
    for code in ('identity_drift','frozen_frame','face_expression_distortion','black_screen','no_blink_12s','upper_face_low_activity'):
        counts.setdefault(code,0)
    ok=(base['decodedFrameCount']==900 and rate==0 and full['durationSec']==893.2 and full['decodedFrameCount']==26796
        and full['elapsedSeconds']<=480 and report['manualReviewRatio']<=.30 and full['missingFaceSamples']==0)
    save('T2-06',passed=ok,baselineFalsePositiveRate=rate,baselineAlarmSeconds=seconds,baselineDurationSec=base['durationSec'],
        alarmCounts=counts,**{k:full[k] for k in ['durationSec','elapsedSeconds','decodedFrameCount','faceSamples','missingFaceSamples','faceSampleFps']},
        manualReviewRatio=report['manualReviewRatio'],manualReviewSeconds=report['manualReviewSeconds'])
    assert ok,read(RESULTS/'T2-06.json')


def test_T2_07_fifteen_valid_commands():
    cases=read(R/'instruction-cases.json')['valid'];timeline=read(R/'inputs/timeline.json');rows=[]
    for case in cases:
        result=parse_time_range({'lessonId':'L01','instruction':case['instruction']},timeline)
        rows.append({'instruction':case['instruction'],'expected':case['operation'],'actual':result,'correct':result['operation']==case['operation']})
    rate=sum(row['correct'] for row in rows)/len(rows);save('T2-07',passed=rate>=.95,total=len(rows),accuracy=rate,commands=rows)
    assert rate>=.95


def test_T2_08_five_invalid_commands(repair_api):
    cases=read(R/'instruction-cases.json')['invalid'];timeline=read(R/'inputs/timeline.json');rows=[]
    for case in cases:
        status,body=http(repair_api,'POST','/time-range-repair',{'lessonId':'L01',**case})
        rows.append({**case,'httpStatus':status,'response':body})
    rate=sum(row['httpStatus']==422 for row in rows)/len(rows);save('T2-08',passed=rate==1,total=len(rows),rejectionRate=rate,commands=rows)
    assert rate==1
    from app.risk_publication import publication_check
    api=repair_api;app=api['app'];cid=api['courseId']
    course=app.mooc.course(cid,app.get_task(api['root'].name)['createdBy'])
    gate=publication_check(app,course)
    allowed=publication_check(app,course,allow_unresolved_p0=True)
    assert gate['blocked'] and gate['unresolvedP0'] and allowed['overrideApplied'] and not allowed['blocked']
    for endpoint in ['/export','/export-first-lecture']:
        status,body=http(api,'POST',endpoint,{})
        assert status==409 and body['unresolvedP0']==gate['unresolvedP0']
        assert http(api,'POST',endpoint,{'allowUnresolvedP0':'false'})[0]==422
    pending=[]
    for instruction in ['表情太僵，改成自然微笑','重绘课件动画']:
        status,body=http(api,'POST','/time-range-repair',dict(lessonId='L01',instruction=instruction,startSec=13,endSec=16))
        assert status==202 and body['status']=='PENDING_M4' and body['mediaModified'] is False
        assert read(app.mooc.folder(cid)/'pending-m4'/(body['id']+'.json'))==body
        pending.append(body)
    save('T2-08',passed=True,total=len(rows),rejectionRate=rate,commands=rows,publicationGate=gate,explicitOverride=allowed,pendingM4=pending)


@pytest.fixture(scope='session')
def repair_api(api_server):
    api=api_server;app=api['app'];course=app.mooc.course(api['courseId'],app.get_task(api['root'].name)['createdBy']);tid=course['lessons'][0]['taskId']
    destination=api['root']/'s5/L01-完整课程.mp4';destination.parent.mkdir(exist_ok=True);shutil.copy2(R/'inputs/L01-完整课程.mp4',destination)
    report=api['root']/'mooc-checks/risk-report.json';report.parent.mkdir(exist_ok=True);shutil.copy2(RUN/'final/integrity/risk-report.json',report)
    url='/artifacts/'+str(destination.relative_to(app.settings.artifact_root))
    app.mutate_task(tid,lambda row,_:row.setdefault('outputs',{}).update(s5={'languages':{'zh-CN':{'video':url}}}))
    yield api


def snapshot(root):return {str(p.relative_to(root)):(p.read_bytes(),p.stat().st_mtime_ns) for p in root.rglob('*') if p.is_file()}
def unchanged(root,before):return all((root/name).read_bytes()==data and (root/name).stat().st_mtime_ns==mtime for name,(data,mtime) in before.items())


def test_T2_09_timing_dispatch_and_lossless_rollback(repair_api):
    api=repair_api;before=snapshot(api['root']);payload={'lessonId':'L01','startSec':12.68,'endSec':17.16,'instruction':'唇形提前0.20秒'}
    status,result=http(api,'POST','/time-range-repair',payload);assert status==202,result
    record=read(Path(result['historyDirectory'])/'revision.json');history=Path(result['historyDirectory'])/'failed-records/mooc-checks/risk-report.json'
    assert history.read_bytes()==before['mooc-checks/risk-report.json'][0]
    rollback_status,rolled=http(api,'POST','/revisions/'+result['id']+'/rollback',{})
    identical=unchanged(api['root'],before);save('T2-09',passed=rollback_status==200 and identical,httpStatus=status,dispatch=result,
        rollbackHttpStatus=rollback_status,rollback=rolled,originalFileCount=len(before),allOriginalBytesAndMtimeEqual=identical,failedHistoryRetained=history.exists())
    assert rollback_status==200 and identical


def test_T2_10_pronunciation_dispatch_and_lossless_rollback(repair_api):
    api=repair_api;before=snapshot(api['root']);entry={'id':'definition','displayTerm':'定义','language':'zh','mode':'pinyin_inpaint','spokenSpec':'定[y][ì]',
        'asrExpectedForms':['定义','定義'],'forbiddenAsrForms':['定语'],'scope':'sentence','sentenceId':'L01-P01-S03','lessonId':'L01','caseSensitive':False,'enabled':True}
    payload={'lessonId':'L01','startSec':12.68,'endSec':17.16,'instruction':'定义发音使用词典中的声调拼音','lexicon':{'entries':[entry]}}
    previous=os.environ['SMARTCOURSE_COSYVOICE_SPEED'];os.environ['SMARTCOURSE_COSYVOICE_SPEED']='0.70'
    try:status,result=http(api,'POST','/time-range-repair',payload)
    finally:os.environ['SMARTCOURSE_COSYVOICE_SPEED']=previous
    save('T2-10',passed=False,httpStatus=status,dispatch=result)
    assert status==202,result
    assert result['result']['ttsRegeneratedSentenceCount']==1 and result['result']['reuseRate']==1
    rollback_status,rolled=http(api,'POST','/revisions/'+result['id']+'/rollback',{})
    identical=unchanged(api['root'],before);save('T2-10',passed=rollback_status==200 and identical,httpStatus=status,dispatch=result,rollback=rolled,
        rollbackHttpStatus=rollback_status,allOriginalBytesAndMtimeEqual=identical,originalFileCount=len(before))
    assert rollback_status==200 and identical
