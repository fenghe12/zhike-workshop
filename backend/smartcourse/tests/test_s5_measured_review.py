"""Integration invariants on actual S5 media and retained HTTP-job artifacts."""
import json,os
from pathlib import Path
import numpy as np
import soundfile as sf
from app.server import SmartCourseApplication
from app.config import Settings
from app.risk_publication import publication_check
from app.risk_review import secondary_starts
from app.word_caption_layout import layout
from app.time_range_repair import parse_time_range

D=Path(os.environ['SMARTCOURSE_M4_RUNTIME'])/'integration'
def load(p):return json.loads(p.read_text())

def test_targeted_windows():
    a=load(D/'L01/original/risk-report.json')
    b=load(D/'L01/mooc-checks/risk-report.json')
    def alarms(v):
        return [(r['code'],r['startSec'],r['endSec']) for r in v['rawSignals']]
    assert alarms(a)==alarms(b)
    assert a['manualReviewSeconds']==b['manualReviewSeconds']==0
    assert len(b['voiceMeasurements'])==6
    primary=load(D/'L01/original/lip-sync/lip-sync-review.json')
    starts=secondary_starts(primary)
    assert len(primary['windows'])==6 and len(starts)==4
    assert all(w['severity']=='P2' or any(abs(w['start']-s)<2.51 for s in starts) for w in primary['windows'])

def test_gate_repair_rollback():
    root=D/'http'
    app=SmartCourseApplication(Settings(data_root=root/'data',artifact_root=root/'media',workspace_root=root/'media/tasks',source_root=Path(os.environ['A']).parents[1],gateway_url='http://127.0.0.1:1',gateway_model='unused',gateway_token='',host='127.0.0.1',port=0),start_background_services=False)
    http=load(root/'api-result.json')
    assert http['rollback']=='ROLLED_BACK' and http['originalFilesUnmodified']>0
    original=http['before']['unresolvedP0'][0]['taskId']
    revised=Path(http['video']).relative_to(root/'media/tasks').parts[0]
    course=dict(id='lecture',lessons=[dict(id='L01',taskId=original)])
    blocked=publication_check(app,course)
    assert blocked['blocked'] and not blocked['incompleteReviews']
    issue=blocked['unresolvedP0'][0]
    assert issue['codes']==['black_screen'] and issue['startSec']==8 and issue['endSec']==8.4
    intent=parse_time_range(issue['repairPayload'],load(root/'media/tasks'/original/'timeline.json'))
    assert intent['parameters']['restorePreviousFrames']
    allowed=publication_check(app,course,allow_unresolved_p0=True)
    assert allowed['overrideApplied'] and not allowed['blocked']
    course['lessons'][0]['taskId']=revised
    assert not publication_check(app,course)['blocked']
    assert Path(http['video']).read_bytes()==(D/'gate/restored-12-frames.mp4').read_bytes()
    r=load(D/'gate/frame-restore.json')
    assert r['restoredFrames']==12 and r['identicalOutside']==876 and r['audioPcmIdentical']

def test_word_boundary_captions():
    m=load(D/'L02/lesson-manifest.json')
    rows=layout(m)
    assert len(rows)==235
    assert all(len(r['text'])<=26 and .8<=r['end']-r['start']<=8 for r in rows)
    assert ''.join(r['text'] for r in rows)==''.join(r['text'] for r in m['sentences'])
    quality=load(D/'L02/quality.json')
    assert quality['audioPcmIdentical'] and quality['decoded']==27971 and quality['timestampsVerified']

def test_short_voice():
    q=load(D/'pronunciation/measurement.json')
    assert q['deltaFrames']==-7 and abs(q['loudness']+16)<=.5
    before,sr=sf.read(D.parent/'audio/corrected.wav',dtype='int16')
    after,rate=sf.read(D/'pronunciation/short-lecture.wav',dtype='int16')
    frames=load(D.parent/'audio/replacement.json')
    a,b=frames['startSample'],frames['endSample']
    assert sr==rate==24000 and len(before)-len(after)==5600
    assert np.array_equal(before[:a],after[:a]) and np.array_equal(before[b:],after[b-5600:])


def test_gesture_and_other_teacher_edits():
    from app.avatar_director import bind_gesture
    from app.lesson_manifest import load as manifest_load, direct_avatar
    from app.time_range_repair import RepairValidationError
    import pytest
    manifest=manifest_load(D.parent/'audio')
    deck=D.parent/'preview/lesson.pptx'
    data=load(D.parent/'audio/timeline.json')
    intent=parse_time_range({'lessonId':'L01','instruction':'00:22–00:24 表情太僵，改成自然微笑，同时用右手指向左侧公式。'},data)
    gesture=bind_gesture(intent,deck)
    assert gesture['hand']=='right' and gesture['expression']=='warm_smile'
    assert np.allclose(gesture['target']['center'],[370.975,656.575])
    intent['parameters']['gesture']=gesture
    directed=direct_avatar(manifest,'stage_split',intent)
    updated=direct_avatar(directed,'stage_split',parse_time_range({'lessonId':'L01','instruction':'00:28–00:30 双手强调'},data))
    assert all(j['hand']=='right' for j in updated['avatarJobs'] if 22<=j['start']<24)
    assert [j['state'] for j in updated['avatarJobs'] if 28<=j['start']<30]==['Emphasis_TwoHands']*sum(28<=j['start']<30 for j in updated['avatarJobs'])
    with pytest.raises(RepairValidationError):
        bind_gesture(dict(intent,instruction='用右手指向“没有这个标签”'),deck)

def test_asr_classifier_boundary():
    from app.mooc_spoken import canonical_spoken
    for text,numbers in [('面积110三间房',['110','3']),('1103间房',['1103']),('110.3',['110.3']),('110万元',['1100000']),('面积一百一十，三间房',['110','3'])]:
        result=canonical_spoken(text)
        assert [n['value'] for n in result['numbers']]==numbers
        assert all(text[n['start']:n['end']]==n['original'] for n in result['numbers'])

def test_corrected_media():
    root=D/'L02-reviewed'
    loud=load(root/'normalization.json')
    assert len(loud['measurements'])==123 and loud['maxDeviation']<=.5 and loud['afterMaxStep']<=2.5
    assert max(loud['peakDbfs'].values())<-.5
    assert all(row['changed']==0 for row in load(root/'deck-proof.json'))
    ocr=load(D.parent/'delivery/integration/reports/caption-ocr.json')
    assert ocr['count']==ocr['matched']==235 and not ocr['empty']
