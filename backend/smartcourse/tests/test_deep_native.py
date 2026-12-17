from .test_m1_pronunciation_lexicon import api_server,http
import shutil,json,os,base64
from pathlib import Path
from app.lesson_manifest import load,commit,retime,rollback,FILE
from app.pptx_animation_compiler import inspect_deck,path_segments
from app.time_range_repair import parse_time_range
B=Path(os.environ['SMARTCOURSE_DEEP'])

def test_manifest_both_directions():
    source=load(B/'work/reflow')
    for label in ('longer','shorter'):
        proof=json.load(open(Path(os.environ['OLD'])/'audio/m1_20cases'/label/'result.json'))
        target=B/'work'/('clock-'+label+'-'+str(__import__('time').time_ns()))
        import copy
        m=copy.deepcopy(source)
        m['clicks']=[dict(pageId=2,sentence_id='L01-P02-S01',timeSec=103.3)]
        m['webCues']=[dict(pageId=2,sentence_id='L01-P02-S02',timeSec=112.32)]
        commit(target,m);initial=(target/FILE).read_bytes(),(target/FILE).stat().st_mtime_ns
        a,b=(12.74,17.34) if label=='longer' else (17.34,22.56)
        d=proof['deltaSeconds'];result=retime(m,proof['changedSentenceId'],a,b,b-a+d,proof['processedAudioAsr']['asrWords'])
        commit(target,result)
        for key,field in [('pages','start'),('webCues','timeSec'),('clicks','timeSec'),('sentences','start'),('subtitles','start')]:
            assert all(abs(y[field]-x[field]-d)<1e-6 for x,y in zip(m[key],result[key]) if x[field]>=b)
        assert abs(result['pages'][1]['actions'][0]['timeSec']-m['pages'][1]['actions'][0]['timeSec']-d)<1e-6
        rollback(target,result['revision']);assert initial==((target/FILE).read_bytes(),(target/FILE).stat().st_mtime_ns)
        (B/'logs'/('clock-'+label+'.json')).write_text(json.dumps(dict(delta=d,rollback=True,clicks=result['clicks'],cues=result['webCues'],sentenceCount=len(result['sentences']))))

def test_native_api_and_local_patch(api_server):
    api=api_server;app=api['app'];root=api['root'];demo=B/'work/demo'
    shutil.copy2(demo/'timeline.json',api['audio']/'timeline.json')
    shutil.copy2(demo/'before.mp4',root/'before.mp4')
    url='/artifacts/'+str((root/'before.mp4').relative_to(app.settings.artifact_root))
    app.mutate_task(root.name,lambda row,_:row['outputs'].update(s5={'languages':{'zh-CN':{'video':url}}}))
    endpoint='/lessons/L01/native-pptx'
    def upload(name):return http(api,'POST',endpoint,dict(data=base64.b64encode((B/'work'/name).read_bytes()).decode()))
    code,issues=upload('complex.pptx');assert code==422 and {v['effect'] for v in issues['unsupported']}=={'morph','scene3d'}
    code,result=upload('accepted.pptx');assert code==200,result
    code,bindings=http(api,'POST',endpoint+'/bind',dict(pageId=2,sentenceIds=['s1','s2','s3']));assert code==200,bindings
    code,preview=http(api,'POST',endpoint+'/preview',dict(pageId=2));assert code==200 and preview['frames']==210,preview
    before={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in [root/'before.mp4',root/FILE,root/load(root)['pptx']]}
    code,reply=http(api,'POST','/time-range-repair',dict(lessonId='L01',instruction='00:05-00:12 把页面上 5000 改成 6988 并把弹跳动画提前 0.5 秒'))
    (B/'logs/api-repair.json').write_text(json.dumps(reply,ensure_ascii=False,indent=2))
    assert code==202 and reply['status']=='RENDERED_PENDING_QA',reply
    new=app.pipeline_runner._task_root(reply['newTaskId']);m=load(new)
    assert next(x for x in m['pages'][1]['actions'] if x['type']=='scale')['timeSec']==7.5
    shutil.copy2(new/m['video'],B/'work/http-final.mp4')
    code,rolled=http(api,'POST','/revisions/'+reply['id']+'/rollback',{})
    assert code==200 and rolled['restoredTaskId']==root.name
    assert all((p.read_bytes(),p.stat().st_mtime_ns)==value for p,value in before.items())
    (B/'logs/native-http.json').write_text(json.dumps(dict(unsupported=issues,bindings=bindings,preview=preview,rollback=rolled,originalBytesAndMtimeEqual=True),ensure_ascii=False,indent=2))
