"""Bind measured post-composition QA to one actual output and its source clock."""
from pathlib import Path
import fcntl
import json
import os
import re
import shutil
import time
import uuid

from .lesson_manifest import FILE,build,load
from .mooc_media import _stamp
from .pronunciation_lexicon import compile_utterance_tracks

LAYOUTS={
    'original-business-side-panel':([40,31,1419,798],[1575,780,225,225],[1620,795,135,130],[40,850,1419,190]),
    'stage_split':([32,120,1248,702],[1304,48,584,984],[1420,68,352,320],[32,856,1248,176]),
    'large_lecturer':([26,37,1376,774],[1448,206,430,430],[1560,255,205,235],[0,844,1920,236]),
    'native-viewport-4-absolute-pcm-frame-clock':([40,36,1500,844],[1540,548,320,320],[1580,563,240,240],[40,916,1840,132]),
}

def _write(path,value):
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.pending')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False))
    tmp.replace(path)

def _tracks(m,speech,code):
    path=speech/'utterance-tracks.json'
    if path.is_file():
        rows=json.loads(path.read_text())
        if not isinstance(rows,list) or [r['id'] for r in rows]!=[s['sentence_id'] for s in m['sentences']]:
            raise ValueError('句子发音轨与讲次清单不匹配')
        for row,s in zip(rows,m['sentences']):
            if row['displayText']!=s['text'] or not 0<=row['startSec']<row['endSec']<=m['duration']+.001:
                raise ValueError('发音轨原文或时间范围与当前讲次不符')
        return rows
    rows=[]
    for s in m['sentences']:
        context=dict(sentenceId=s['sentence_id'],lessonId=m['lessonId'],courseId=m.get('courseId'))
        track=compile_utterance_tracks(s['text'],code,m['lexicon'],context)
        rows.append(dict(track,id=s['sentence_id'],startSec=s['start'],endSec=s['end']))
    return rows

def review_output(root,code,speech,video,deck,*,layout,lesson_id,task_id,primary=True):
    from .mooc_risk_qa import run_pro_review
    if not re.fullmatch('[a-zA-Z0-9_-]+',code):raise ValueError('无效的语种')
    root=Path(root).resolve()
    speech=Path(speech).resolve()
    video=Path(video).resolve()
    deck=Path(deck).resolve()
    checks=root/'mooc-checks'
    checks.mkdir(parents=True,exist_ok=True)
    marker=checks/f'review-{code}.json'
    report=checks/f'risk-report-{code}.json'
    with (checks/f'.review-{code}.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        run=checks/'scans'/code/uuid.uuid4().hex
        run.mkdir(parents=True)
        state=dict(status='running',taskId=task_id,language=code,startedNs=time.time_ns(),report=report.name)
        _write(marker,state)
        try:
            if not all(p.is_relative_to(root) for p in (speech,video,deck)):
                raise ValueError('质检输入必须属于当前任务')
            clock=root/FILE
            if clock.exists() and primary:
                m=load(root)
                if m['taskId']!=task_id or m['lessonId']!=lesson_id:raise ValueError('讲次清单版本不匹配')
            else:
                clock=speech/'timeline.json'
                m=build(json.loads(clock.read_text()),lesson_id,task_id)
            if layout not in LAYOUTS:raise ValueError('缺少已测量的课件、讲师和字幕区域')
            slide,avatar,face,sub=LAYOUTS[layout]
            stamps=[_stamp(p) for p in (video,deck,clock,speech/'utterance-tracks.json',speech/'subtitles.srt') if p.is_file()]
            if not deck.is_file() or not video.is_file():raise FileNotFoundError('缺少实际视频或原生课件')
            tracks=_tracks(m,speech,code)
            if (speech/'subtitles.srt').exists():
                from .mooc_media import _srt_seconds
                captions=[]
                for block in re.split(r'\n\s*\n',(speech/'subtitles.srt').read_text(encoding='utf-8-sig').strip()):
                    lines=block.splitlines()
                    pos=next(i for i,x in enumerate(lines) if '-->' in x)
                    begin,end=map(_srt_seconds,lines[pos].split('-->'))
                    text='\n'.join(lines[pos+1:])
                    if not text:raise ValueError('字幕文件包含空字幕')
                    row=max(m['sentences'],key=lambda s:min(end,s['end'])-max(begin,s['start']))
                    captions.append(dict(start=begin,end=end,text=text,sentence_id=row['sentence_id']))
                m['measuredCaptions']=captions
            _write(run/'input-tracks.json',tracks)
            m['asrLanguage']=code.split('-')[0]
            result=run_pro_review(video,run,m,deck=deck,slide_rect=slide,avatar_rect=avatar,
                face_rect=face,subtitle_rect=sub,spoken_tracks=tracks,edit_points=m.get('editPoints',[]))
            if len(result['modalities'])!=6 or any(_stamp(p['path'])!=p for p in stamps):
                raise RuntimeError('质检未完成或质检期间输入发生变化')
            result.update(inputVersions=stamps,taskId=task_id,language=code,layout=layout)
            for dst in [report]+([checks/'risk-report.json'] if primary else []):
                if dst.exists():shutil.copy2(dst,run/('previous-'+dst.name))
                _write(dst,result)
            state.update(status='complete',layout=layout,primary=primary,lessonId=lesson_id,
                         speechPath=str(speech.relative_to(root)),deckPath=str(deck.relative_to(root)),inputVersions=stamps,completedNs=time.time_ns(),
                         reportVersion=_stamp(report),manualReviewRatio=result['manualReviewRatio'],
                         p0Count=sum(c['severity']=='P0' for c in result['cards']))
            _write(marker,state)
            return state
        except Exception as exc:
            state.update(status='failed',error=str(exc))
            _write(marker,state)
            raise


def review_composition(task,root,code,speech,result,*,primary,progress):
    """Review the actual delivered frames after S5 and before package assembly."""
    root=Path(root)
    speech=Path(speech)
    marker=result.get('reviewLayout')
    timeline=json.loads((speech/'timeline.json').read_text())
    if marker is None and not task.get('inputs',{}).get('moocContext'):
        marker=timeline.get('layout')
        if marker not in ('large_lecturer','stage_split'):
            return None
    if marker is None:
        if not result.get('mooc_manifest'):
            raise ValueError('合成记录缺少可复核的版式')
        manifest=json.loads(Path(result['mooc_manifest']).read_text())
        actual=manifest.get('actualFinalLayout',{})
        marker=actual.get('renderer') if actual else manifest.get('reviewLayout')
        if marker=='original-business-side-panel':
            slide,avatar,_,_=LAYOUTS[marker]
            if actual.get('nativePptRegion')!=slide or actual.get('avatarRegion')!=avatar:
                raise ValueError('当前侧栏与合成记录不一致')
        if marker not in LAYOUTS:raise ValueError('选定成片未声明质检画面区域')
    if result.get('actualPptxUsed'):
        deck=Path(result['actualPptxUsed'])
    elif result.get('explicitActualProducedRecord'):
        deck=Path(json.loads(Path(result['explicitActualProducedRecord']).read_text())['actualPptx'])
    else:
        deck=root/'s2'/code/'translated.pptx'
    progress(5,'running',99,{'language':code,'step':'正在检查实际视频、口播、课件与字幕'})
    state=review_output(root,code,speech,result['output_path'],deck,layout=marker,
        lesson_id=task['inputs']['moocLessonId'] if task['inputs'].get('moocContext') else (load(root)['lessonId'] if (root/FILE).exists() else task['id']),
        task_id=task['id'],primary=primary)
    return {k:state[k] for k in ('language','status','p0Count','manualReviewRatio')}


def review_repair(root,code,task_id,video,operation):
    """Recheck a new revision using the parent's actual layout and copied source assets."""
    root=Path(root).resolve()
    marker=root/'mooc-checks'/f'review-{code}.json'
    if not marker.is_file():
        return None
    parent=json.loads(marker.read_text())
    if not parent.get('layout'):
        raise ValueError('原任务缺少复检所需的版式记录')
    deck=root/parent['deckPath']
    if (root/FILE).is_file():
        from .lesson_manifest import commit
        m=load(root)
        if operation=='slide_text_or_animation_patch':
            deck=root/m['pptx']
        if m['taskId']!=task_id:
            m.update(previousRevision=m['revision'],revision=uuid.uuid4().hex,taskId=task_id)
            commit(root,m)
    return review_output(root,code,root/parent['speechPath'],video,deck,layout=parent['layout'],
                         lesson_id=parent['lessonId'],task_id=task_id,primary=parent['primary'])
