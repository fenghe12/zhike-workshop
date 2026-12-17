from .test_m1_pronunciation_lexicon import api_server,http
import os,shutil,json,subprocess,cv2,numpy as np
from pathlib import Path
from app.dynamic_slide_capture import validate_dynamic_video
R=Path(os.environ['SMARTCOURSE_M1_RUNTIME']);M=Path(os.environ['M3']);F=os.environ['FF']
def ff(*args):subprocess.run([F,'-nostdin','-y','-v','error',*map(str,args)],check=True)
def test_web_to_mixed_course(api_server):
    api=api_server;root=api['root'];folder=root/'dynamic-composition';folder.mkdir(exist_ok=True)
    assets=json.loads((M/'input-assets.json').read_text())
    for name in ['mixed.pptx','bbox.json']:shutil.copy2(M/'artifacts/mixed-inputs'/name,folder/name)
    (folder/'avatars').mkdir(exist_ok=True)
    book=[]
    for page,(scene,word) in enumerate([('jump','起跳'),('gradient','学习率'),('network','输入')],1):
        narration=R/'work/more'/str(page+6)/f'{20+page}.wav'
        asr=json.loads(narration.with_suffix('.asr.json').read_text())
        words=asr['asrWords']
        path=api['audio']/f'segments/page_{page:03}.words.json'
        path.write_text(json.dumps({'words':words},ensure_ascii=False))
        endpoint=f'/lessons/L01/dynamic-pages/{page}'
        code,reg=http(api,'PUT',endpoint,dict(template=scene,word=word));assert code==200,reg
        captures=[]
        for index in range(2):
            code,res=http(api,'POST',endpoint+'/capture',{});assert code==200,res
            code,query=http(api,'GET',endpoint);assert code==200 and query==res
            assert res['actualFrames']==150 and res['droppedFrames']==0 and len(res['cueLog'])==1
            assert abs(res['cueLog'][0]['timeMs']/1000-reg['cue']['timeSec'])<=1/30
            src=api['app'].settings.artifact_root/res['video'].removeprefix('/artifacts/')
            captures.append(src)
        a,b=[cv2.VideoCapture(str(p)) for p in captures]
        for i in range(150):
            ok,x=a.read();ok2,y=b.read();assert ok and ok2 and np.array_equal(x,y)
        a.release();b.release()
        shutil.copy2(src,R/'videos'/(scene+'.mp4'))
        shutil.copy2(src.parent/'telemetry.json',R/'logs'/(scene+'.telemetry.json'))
        book.append(dict(scene=scene,registration=reg,preview=res,identicalDecodedFrames=150))
        (R/'logs/scenes.json').write_text(json.dumps(book,ensure_ascii=False,indent=2))
    # Three actual page tracks: native slide, middle of the mathematical scene, recorded forward pass.
    clip=folder/'curve.mp4'
    shutil.copy2(R/'work/manim/media/videos/teaching_scene/1080p30/TeachingScene.mp4',clip)
    movement=validate_dynamic_video(clip,4,min_motion_fraction=0)['decodedMotion']['mad']
    assert len(movement)==119 and min(movement)>.01
    for i,(t,dur) in enumerate([(0,3),(58,4),(0,5)],1):
        ff('-ss',t,'-i',assets['avatar'],'-t',dur,'-an','-c:v','libx264','-threads','3',folder/f'avatars/page_{i:03}.mp4')
    ff('-i',assets['audio'],'-i',narration,'-filter_complex','[0:a]atrim=end=2.16,asetpts=PTS-STARTPTS,apad,atrim=end_sample=72000,asetpts=N/SR/TB[a];[0:a]atrim=start=57.55:end=60.6,asetpts=PTS-STARTPTS,adelay=300:all=1,apad,atrim=end_sample=96000,asetpts=N/SR/TB[b];[1:a]loudnorm=I=-25:TP=-2:LRA=11,aresample=24000,apad,atrim=end_sample=120000,asetpts=N/SR/TB[c];[a][b][c]concat=n=3:v=0:a=1[out]','-map','[out]',folder/'full_audio.wav')
    pages=[dict(page_id=1,duration=3,visual_track=dict(track_type='static_slide',image_path=assets['static'])),dict(page_id=2,duration=4,visual_track=dict(track_type='manim_animation',video_path=str(clip))),dict(page_id=3,duration=5)]
    for page in pages:page['layout']='slide_only'
    (folder/'timeline.json').write_text(json.dumps(dict(pages=pages)))
    (folder/'subtitles.srt').write_text('1\n00:00:00,000 --> 00:00:03,000\n欢迎来到人工智能入门课程。\n\n2\n00:00:03,000 --> 00:00:07,000\n其性能随着经验的积累而提高。\n\n3\n00:00:07,000 --> 00:00:12,000\n输入信号逐层传递，最后得到输出结果。\n')
    code,res=http(api,'POST',endpoint+'/compose',{});assert code==200,res
    final=api['app'].settings.artifact_root/res['mixedVideo'].removeprefix('/artifacts/')
    shutil.copy2(final,R/'videos/mixed_academic_demo.mp4')
    (R/'logs/mixed.json').write_text(json.dumps(dict(result=res,manimMad=movement,validation=validate_dynamic_video(final,12)),ensure_ascii=False))
