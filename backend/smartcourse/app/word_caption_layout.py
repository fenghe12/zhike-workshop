"""Break canonical captions at measured word times, without changing the script."""
import difflib
import re

def _normalized(text):
    return ''.join(ch.casefold() for ch in text if ch.isalnum())

def segment(sentence,limit=26):
    text=sentence['text']
    begin,end=sentence['start'],sentence['end']
    if len(text)<=limit and .8<=end-begin<=8:
        return [dict(start=begin,end=end,text=text,sentence_id=sentence['sentence_id'])]
    normalized=_normalized(text)
    boundaries=[]
    recognized=''
    for word in sentence['words']:
        token=_normalized(word['text'])
        if token:
            boundaries.append((len(recognized),word['start']))
            recognized+=token
    matches=difflib.SequenceMatcher(None,recognized,normalized,autojunk=False).get_matching_blocks()
    lookup={x+k:y+k for x,y,n in matches for k in range(n)}
    offsets=[i for i,c in enumerate(text) if c.isalnum()]
    # Distinguish a literal break at a word boundary from an ASR substitution.
    candidates={0:begin,len(text):end}
    for j,t in boundaries:
        if j not in lookup or not begin<t<end:continue
        i=offsets[lookup[j]]
        if not i or re.search(r'[a-zA-Z0-9]',text[i-1]) and text[i].isascii():continue
        if text[i-1] in '“（《' or text[i] in '，。、；：！？）”》':continue
        candidates[i]=t
    best={0:(0,[])}
    for j,b in sorted(candidates.items()):
        if not j:continue
        possible=[]
        for i,(cost,path) in best.items():
            a=candidates[i]
            duration=b-a
            if j-i>limit or not .8<=duration<=8:continue
            penalty=0 if text[j-1] in '，。；：？！、' or j==len(text) else 6
            row=dict(start=a,end=b,text=text[i:j],sentence_id=sentence['sentence_id'])
            possible.append((cost+7+penalty+((j-i-17)/8)**2+max(0,2-duration)**2,path+[row]))
        if possible:best[j]=min(possible,key=lambda p:p[0])
    if len(text) not in best:raise ValueError('无法按实测词时排版 '+sentence['sentence_id'])
    return best[len(text)][1]

def layout(manifest):
    rows=[row for sentence in manifest['sentences'] for row in segment(sentence)]
    if ''.join(r['text'] for r in rows)!=''.join(s['text'] for s in manifest['sentences']):
        raise ValueError('字幕原文发生变化')
    for r in rows:
        for key in ('start','end'):r[key]=round(r[key],3)
    if any(left['end']>right['start'] for left,right in zip(rows,rows[1:])):
        raise ValueError('字幕时间重叠')
    return rows
