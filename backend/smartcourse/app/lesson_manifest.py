"""Versioned lesson clock. All public times are in seconds, aligned to the lesson origin."""
import copy,json,math,os,uuid,shutil,fcntl
from pathlib import Path
STATES=('Idle_Center','Point_Left_Slide','Emphasis_TwoHands','Step_Shift')
FILE='lesson-manifest.json'

def build(timeline,lesson_id,task_id,*,lexicon=None,clicks=(),cues=(),states=None):
    pages=timeline['pages'];duration=round(max(p['end_time'] for p in pages),6)
    speakers=states if states is not None else [dict(state='Idle_Center',start=0,end=duration,source='planned')]
    sentences=[];cache={}
    for row in timeline['subtitles']:
        page=next(p for p in pages if p['start_time']-.0001<=row['start']<p['end_time']-.0001)
        words=row.get('words')
        if words is None:
            path=Path(row['actualAsrPath'])
            if path not in cache:cache[path]=json.loads(path.read_text())['words']
            offset=row.get('actualAsrOffsetSeconds',page['start_time'])
            words=[dict(cache[path][i],start=round(cache[path][i]['start']+offset,6),end=round(cache[path][i]['end']+offset,6)) for i in row['actualWordIndices']]
        sentences.append(dict(sentence_id=row['id'],pageId=page['page_id'],text=row['text'],start=row['start'],end=row['end'],words=words))
    m=dict(schemaVersion=2,lessonId=lesson_id,taskId=task_id,revision=uuid.uuid4().hex,previousRevision=None,duration=duration,subtitleTrackDuration=duration,
           sentences=sentences,lexicon=lexicon or {'entries':[]},subtitles=[{k:v for k,v in s.items() if k!='words'} for s in sentences],
           pages=[dict(pageId=p['page_id'],start=p['start_time'],end=p['end_time']) for p in pages],
           clicks=list(clicks),webCues=list(cues),avatarStates=speakers,avatarContract=dict(allowedStates=list(STATES),clock='lesson_seconds',fps=30,executor='M4',required=['taskId','revision','start','end','state','sentenceIds','pageId']))
    return validate(m)

def avatar_jobs(m):
    jobs=[]
    for state in m['avatarStates']:
        for page in m['pages']:
            start=max(page['start'],state['start']);end=min(page['end'],state['end'])
            if start>=end:continue
            fields={k:state[k] for k in ('expression','blink','nod','hand','target','shiftCm','source') if k in state}
            jobs.append(dict(**fields,taskId=m['taskId'],revision=m['revision'],state=state['state'],pageId=page['pageId'],
                start=start,end=end,startFrame=round(start*30),endFrameExclusive=round(end*30),
                sentenceIds=[r['sentence_id'] for r in m['sentences'] if r['start']<end and r['end']>start]))
    return jobs


def validate(m):
    if m['schemaVersion']!=2 or not math.isfinite(m['duration']) or m['duration']<=0:raise ValueError('Invalid lesson clock')
    for name in ['pages','sentences','subtitles','avatarStates']:
        last=0
        for r in m[name]:
            if not last-.0001<=r['start']<r['end']<=m['duration']+.0001:raise ValueError(f'Invalid {name} span {r}')
            last=r['end']
    ids={s['sentence_id'] for s in m['sentences']}
    if len(ids)!=len(m['sentences']):raise ValueError('Duplicate sentence')
    for r in m['clicks']+m['webCues']:
        if not 0<=r['timeSec']<m['duration'] or r.get('sentence_id') and r['sentence_id'] not in ids:raise ValueError('Unbound cue')
    if any(a['state'] not in STATES for a in m['avatarStates']):raise ValueError('Unknown avatar state')
    m['avatarJobs']=avatar_jobs(m)
    return m

def retime(original,sid,old_start,old_end,new_duration,words,*,task_id=None):
    if not words or not 0<=old_start<old_end<=original['duration'] or new_duration<=0:raise ValueError('Invalid replacement')
    m=copy.deepcopy(original);delta=new_duration-(old_end-old_start)
    m.update(previousRevision=m['revision'],revision=uuid.uuid4().hex,taskId=task_id or m['taskId'],duration=round(m['duration']+delta,6))
    m['subtitleTrackDuration']=m['duration']
    def shift(t):
        return round(t+delta if t>=old_end else old_start+(t-old_start)*new_duration/(old_end-old_start) if t>old_start else t,6)
    selected=next(x for x in m['sentences'] if x['sentence_id']==sid)
    parts=[r for r in m['subtitles'] if r['sentence_id']==sid]
    bounds=[old_start+words[0]['start']]
    if len(parts)>1:
        import numpy as np
        weights=np.array([max(1,sum(ch.isalnum() for ch in part['text'])) for part in parts])
        positions=[old_start+w['start'] for w in words for ch in w['text'] if ch.isalnum()]
        if not positions:raise ValueError('No replacement word anchors')
        for cut in np.cumsum(weights)[:-1]:
            bounds.append(positions[min(len(positions)-1,round(cut/weights.sum()*len(positions)))])
    bounds.append(old_start+words[-1]['end'])
    for part,left,right in zip(parts,bounds,bounds[1:]):part.update(start=left,end=right)
    for group in ('pages','subtitles','sentences','avatarStates'):
        for row in m[group]:
            if row.get('sentence_id')==sid:
                if group=='subtitles':continue
                row.update(start=old_start+words[0]['start'],end=old_start+words[-1]['end'])
                if group=='sentences':row['words']=[dict(w,start=old_start+w['start'],end=old_start+w['end']) for w in words]
            else:
                for item in [row,*row.get('words',[])]:
                    for field in ('start','end'):item[field]=shift(item[field])
    for page in m['pages']:
        for event in page.get('actions',[]):event['timeSec']=shift(event['timeSec'])
        if 'activeSpans' in page:page['activeSpans']=[[shift(x),shift(y)] for x,y in page['activeSpans']]
    for item in m['clicks']+m['webCues']:
        if item.get('sentence_id')==sid and 'wordIndex' in item:item['timeSec']=selected['words'][item['wordIndex']]['start']
        else:item['timeSec']=shift(item['timeSec'])
    return validate(m)

def load(folder):return validate(json.loads((Path(folder)/FILE).read_text()))

def commit(folder,value):
    validate(value);root=Path(folder);root.mkdir(parents=True,exist_ok=True)
    with (root/'.lesson.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        current=root/FILE
        if current.exists():
            old=load(root)
            if value['previousRevision']!=old['revision']:raise ValueError('Stale lesson revision')
            dest=root/'retained-history'/old['revision']/FILE;dest.parent.mkdir(parents=True,exist_ok=True)
            if dest.exists() and dest.read_bytes()!=current.read_bytes():raise ValueError('Conflicting historical record')
            shutil.copy2(current,dest)
        tmp=root/(FILE+'.pending');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False));tmp.replace(current)
    return value

def rollback(folder,revision):
    root=Path(folder)
    with (root/'.lesson.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX);m=load(root)
        if revision!=m['revision'] or not m['previousRevision']:raise ValueError('Rollback requires active revision')
        previous=root/'retained-history'/m['previousRevision']/FILE
        validate(json.loads(previous.read_text()))
        dest=root/'retained-history'/revision/FILE;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/FILE,dest)
        tmp=root/(FILE+'.pending');shutil.copy2(previous,tmp);tmp.replace(root/FILE)
    return load(root)


def direct_avatar(manifest,layout,instruction=None,segments=None):
    from .avatar_director import plan,patch_states
    if layout not in ('stage_split','large_lecturer'):
        raise ValueError('未知讲台布局')
    m=copy.deepcopy(manifest)
    m.update(previousRevision=m['revision'],revision=uuid.uuid4().hex,layout=layout)
    if segments is not None:
        from .podium_choreography import sanitize_segments
        m['avatarStates']=sanitize_segments(segments,m['duration'],m['pages'])
    else:
        m['avatarStates']=patch_states(m,instruction) if instruction else plan(m)
    return validate(m)
