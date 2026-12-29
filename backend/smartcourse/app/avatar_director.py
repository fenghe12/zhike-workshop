"""Semantic gesture scheduling in the lesson clock."""
import re
from .lesson_manifest import STATES

def direction(text):
    emotion='warm_smile' if re.search('微笑|笑容|warm_smile',text) else 'serious_focused' if re.search('严肃|专注|serious_focused',text) else 'neutral'
    actions=[bool(re.search(p,text)) for p in ('指向|抬左手|左侧|左边|请看|point_left','强调|双手|重点|注意|emphasis_two_hands','换位|移步|侧移|重心|举个例子|step_shift')]
    state=STATES[actions.index(True)+1] if any(actions) else STATES[0]
    if state==STATES[3]:
        shift=-30 if re.search('向左|往左|左移|左侧移',text) else 30
    else:
        shift=-12 if state==STATES[1] else 0
    return dict(state=state,expression=emotion,blink='眨眼' in text,nod='点头' in text,shiftCm=shift)

def plan(manifest,instruction=None):
    spans=[]
    if instruction and not 0<=instruction['startSec']<instruction['endSec']<=manifest['duration']:
        raise ValueError('表情指令超出讲次范围')
    for page in manifest['pages']:
        start,end=page['start'],page['end']
        events=[]
        for s in manifest['sentences']:
            if s['pageId']!=page['pageId']:continue
            action=direction(s['text'])
            if action['state']==STATES[0] and action['expression']=='neutral' and not action['blink'] and not action['nod']:continue
            words=s['words']
            cue=next((w['start'] for w in words if re.search('指|左|看|强调|重点|注意|移步|举',w.get('word',w.get('text','')))),s['start'])
            t=max(start+.16,cue)
            u=min(end-.5,s['end'],t+4)
            if t<u:events.append((t,u,action))
        bounds={start,end}
        for l,r,_ in events:bounds.update([l,r])
        if instruction:
            bounds.update(x for x in (instruction['startSec'],instruction['endSec']) if start<x<end)
        grid=sorted(bounds)
        for x,y in zip(grid,grid[1:]):
            a=next((z for l,r,z in events if l<=x<r),direction(''))
            source='script'
            if instruction and instruction['startSec']<=x<instruction['endSec']:
                a=direction(instruction['instruction']);source='teacher'
            spans.append(dict(start=x,end=y,pageId=page['pageId'],source=source,**a))
    return spans


def bind_gesture(intent,deck,layout='stage_split'):
    """Resolve a target in the actual PPTX slide coordinate system."""
    from .lesson_risk_review import LAYOUTS
    from .risk_gate import shapes
    from .pptx_animation_compiler import page_parts,xml,P
    from .time_range_repair import RepairValidationError
    import zipfile
    text=intent['instruction']
    action=direction(text)
    if action['state']!='Point_Left_Slide':
        return action
    if len(intent['pageIds'])!=1:
        raise RepairValidationError('指向动作需要明确一页课件',['pageId'])
    page=int(intent['pageIds'][0])
    region,avatar,_,_=LAYOUTS[layout]
    action['hand']='right' if '右手' in text else 'left' if '左手' in text else 'right'
    target=dict(box=region,kind='slide',elementId=None)
    quoted=re.search(r'[“「"]([^”」"]+)[”」"]',text)
    if '公式' in text or quoted:
        if deck is None:raise RepairValidationError('缺少用于定位元素的讲次课件',['deck'])
        items=shapes(deck,page,region)
        if '公式' in text:
            with zipfile.ZipFile(deck) as z:
                slide=xml(z.read(page_parts(z)[page-1]))
                formulas={s.find('.//'+P+'cNvPr').get('id') for s in slide.iter(P+'sp')
                          if s.xpath('.//*[local-name()="oMath"]')}
            items=[r for r in items if r['elementId'] in formulas or re.search(r'[=∑∫√≤≥]',r['text'])]
        if quoted:items=[r for r in items if quoted[1].casefold() in r['text'].casefold()]
        if len(items)!=1:raise RepairValidationError('没有唯一匹配的课件元素，请给出名称或公式片段',['targetElement'])
        target=items[0]
    x,y,w,h=target['box']
    ax,ay,aw,ah=avatar
    cx,cy=x+w/2,y+h/2
    if not (region[0]<=cx<region[0]+region[2] and region[1]<=cy<region[1]+region[3]):
        raise RepairValidationError('目标不在课件可视区域内',['visibleElement'])
    action.update(target=dict(pageId=page,elementId=target['elementId'],box=target['box'],center=[cx,cy],
        direction=[cx-(ax+aw/2),cy-(ay+ah*.32)]))
    return action


def patch_states(manifest,intent):
    """Split only overlapping state spans. Preserve previous teacher edits elsewhere."""
    a,b=intent['startSec'],intent['endSec']
    if not 0<=a<b<=manifest['duration']:raise ValueError('讲师动作区间越界')
    result=[]
    action=intent['parameters'].get('gesture') or direction(intent['instruction'])
    for prior in manifest['avatarStates']:
        x,y=prior['start'],prior['end']
        if y<=a or x>=b:
            result.append(dict(prior))
            continue
        if x<a:result.append(dict(prior,end=a))
        result.append(dict(action,start=max(x,a),end=min(y,b),source='teacher'))
        if y>b:result.append(dict(prior,start=b))
    return result
