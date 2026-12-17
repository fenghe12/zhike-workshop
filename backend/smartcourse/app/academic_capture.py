"""Owned HTML templates and deterministic previews for course pages."""
import json,os,uuid
from pathlib import Path
from .dynamic_slide_capture import capture_dynamic_slide
from .time_range_repair import lesson_context,write_json

SCENES={'jump':'takeoff','gradient':'learning-rate','network':'activate'}

def dynamic_page(app,cid,owner,lesson,page,action,payload):
    _,_,task,root,language,timeline=lesson_context(app,cid,owner,{'lessonId':lesson})
    if page not in [p['page_id'] for p in timeline['pages']]:raise ValueError('课程页不存在')
    folder=root/'dynamic-slides'/str(page)
    state=folder/'page.json'
    if action=='register':
        scene=payload.get('template')
        word=payload.get('word')
        if scene not in SCENES or not isinstance(word,str) or not word.strip():raise ValueError('请选择模板和实际讲解词')
        source=next(p for p in timeline['pages'] if p['page_id']==page)
        path=Path(source['words_path']).resolve()
        if not path.is_relative_to(root.resolve()):raise ValueError('词时间轴不属于本讲')
        words=json.loads(path.read_text())['words']
        text=''.join(w['text'] for w in words);idx=text.find(word.strip())
        if idx<0:raise ValueError('本页听写未找到该讲解词')
        position=0
        for w in words:
            position+=len(w['text'])
            if position>idx:break
        moment=float(w['start']);start=max(0,moment-1)
        value=dict(page=page,template=scene,word=word,wordStartSec=moment,previewStartSec=start,
                   cue=dict(timeSec=moment-start,cueId=SCENES[scene],payload={'word':word}),
                   status='registered',version=uuid.uuid4().hex)
        from .lesson_manifest import load,build,commit,FILE
        if (root/FILE).exists():
            m=load(root);m.update(previousRevision=m['revision'],revision=uuid.uuid4().hex)
        else:m=build(timeline,lesson,task['id'])
        absolute=source['start_time']+moment
        target=next(s for s in m['sentences'] if s['pageId']==page and s['start']-.3<=absolute<s['end']+.3)
        wordIndex=min(range(len(target['words'])),key=lambda i:abs(target['words'][i]['start']-absolute))
        m['webCues']=[c for c in m['webCues'] if c['pageId']!=page]+[dict(pageId=page,timeSec=absolute,wordIndex=wordIndex,
            sentence_id=target['sentence_id'],cueId=value['cue']['cueId'],word=word)]
        commit(root,m)
        write_json(state,value);return value
    if not state.exists():raise ValueError('请先注册动态页')
    value=json.loads(state.read_text())
    if action=='status':return value
    destination=folder/value['version']/uuid.uuid4().hex
    destination.mkdir(parents=True)
    def url(path):return '/artifacts/'+str(path.relative_to(app.settings.artifact_root))
    if action=='capture':
        output=destination/'preview.mp4';telemetry=destination/'telemetry.json'
        value.update(status='recording');write_json(state,value)
        try:
            result=capture_dynamic_slide(Path(__file__).with_name('academic_scene.html').as_uri()+'#'+value['template'],5,[value['cue']],output,telemetry)
            t=json.loads(telemetry.read_text())
            value.update(status='ready',video=url(output),telemetry=url(telemetry),actualFrames=result['actualFrames'],
                         droppedFrames=result['droppedFrames'],cueLog=t['pageCueLog'],fps=30)
        except Exception as exc:
            value.update(status='failed',error=str(exc));write_json(state,value);raise
    elif action=='compose':
        if value.get('status')!='ready':raise ValueError('录屏尚未完成')
        from agents.s5_compose_agent import ComposeAgent
        assets=root/'dynamic-composition'
        video=app.settings.artifact_root/value['video'].removeprefix('/artifacts/')
        manifest=json.loads((assets/'timeline.json').read_text())
        selected=next(p for p in manifest['pages'] if p['page_id']==page)
        selected.update(duration=5,visual_track={'track_type':'dynamic_web_capture','video_path':str(video)})
        import shutil
        shutil.copy2(assets/'full_audio.wav',destination/'full_audio.wav')
        write_json(destination/'timeline.json',manifest)
        result=ComposeAgent(str(destination)).run('mixed',str(assets/'mixed.pptx'),str(destination/'timeline.json'),str(assets/'avatars'),str(assets/'bbox.json'),str(assets/'subtitles.srt'))
        value.update(mixedVideo=url(Path(result['output_path'])))
    if json.loads(state.read_text())['version']!=value['version']:raise ValueError('录屏期间页面已更新')
    write_json(state,value);return value
