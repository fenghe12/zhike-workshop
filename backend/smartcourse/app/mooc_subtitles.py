"""Readable subtitle blocks with measured word boundaries and explicit 1080p layout."""

from .selected_media import selected_speech_directory
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .mooc_alignment import normalized
from .mooc_manim import write_json


def srt_time(value):
    milliseconds=round(value*1000);seconds,millis=divmod(milliseconds,1000);minutes,seconds=divmod(seconds,60);hours,minutes=divmod(minutes,60)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}'


def subtitle_blocks(page,alignment,global_start,maximum_characters=38,maximum_seconds=5.5):
    words=alignment['words'];mapping=alignment['sourceCharacterWordRanges']
    units=[{'start':a,'end':b,'firstWord':mapping[str(i)][0],'lastWord':mapping[str(i)][1]}
        for i,(a,b) in enumerate(alignment['sourceCharacterRanges']) if str(i) in mapping]
    word_ends={}
    for unit in units:
        for word in range(unit['firstWord'],unit['lastWord']+1):word_ends[word]=max(word_ends.get(word,0),unit['end'])
    rows=[];source_offset=0
    for sentence in page['sentences']:
        text=sentence['text'];first_character=0
        for index,char in enumerate(text):
            end=source_offset+index+1;start=source_offset+first_character
            selected=[u for u in units if start<=u['start'] and u['end']<=end]
            if not selected:continue
            first=min(u['firstWord'] for u in selected);last=max(u['lastWord'] for u in selected)
            span=words[last]['end']-words[first]['start']
            boundary=word_ends[last]<=end and not any(u['start']<end<u['end'] for u in units)
            piece=text[first_character:index+1]
            should_split=boundary and (span>=maximum_seconds or len(piece)>=maximum_characters or char in '。！？!?；;')
            if index==len(text)-1:should_split=True
            if should_split:
                rows.append({'text':piece,'start':global_start+words[first]['start'],
                    'end':global_start+words[last]['end'],'sentenceId':sentence['id'],'page':page['page_id'],
                    'firstWord':first,'lastWord':last,'timingSource':alignment['source']})
                first_character=index+1
        if first_character<len(text):
            if not rows or rows[-1]['sentenceId']!=sentence['id']:raise ValueError('实际语音没有可用于字幕的词级位置。')
            rows[-1]['text']+=text[first_character:]
        source_offset+=len(text)
    if ''.join(row['text'] for row in rows)!=''.join(s['text'] for s in page['sentences']):
        raise ValueError('字幕拆分没有完整保留实际口述讲稿。')
    return rows


def write_measured_subtitles(root,code,timeline,planned,maximum_characters=38,maximum_seconds=5.5):
    root=Path(root);directory=root/'mooc-checks/speech'/code;rows=[]
    for item in timeline['pages']:
        alignment=json.loads((directory/f'page-{item["page_id"]:03d}.json').read_text())
        rows.extend(subtitle_blocks(planned[item['page_id']],alignment,float(item['start_time']),maximum_characters,maximum_seconds))
    previous=0
    for row in rows:
        if not previous<=row['start']<row['end']:raise ValueError('拆分后的实际字幕时间存在重叠或无效区间。')
        previous=row['end']
    target=selected_speech_directory(root,code)/'subtitles.srt'
    if target.is_file() and not (directory/'original-subtitles.srt').is_file():shutil.copy2(target,directory/'original-subtitles.srt')
    target.write_text('\n\n'.join(f'{i}\n{srt_time(row["start"])} --> {srt_time(row["end"])}\n{row["text"]}' for i,row in enumerate(rows,1))+'\n',encoding='utf-8')
    write_json(directory/'measured-subtitle-blocks.json',{'pages':len(timeline['pages']),'blocks':rows,
        'method':'original_joint_narration_split_at_actual_recognized_word_boundaries'})
    return rows


def burn_native_subtitles(renderer,video,srt,output):
    from .mooc_media import _srt_seconds
    style_file=Path(srt).parent/'subtitle-style.json'
    style=json.loads(style_file.read_text())if style_file.is_file()else{}
    font_size=int(style.get('fontSize',40));display_width=int(style.get('maximumDisplayWidth',84))
    if not 36<=font_size<=56 or not 30<=display_width<=84:raise ValueError('字幕字体或显示宽度不适合实际 1080p 字幕区域。')
    rows=[]
    for block in re.split(r'\n\s*\n',Path(srt).read_text().strip()):
        lines=block.splitlines();marker=next((i for i,line in enumerate(lines) if '-->' in line),None)
        if marker is None:continue
        a,b=lines[marker].split('-->');text=''.join(lines[marker+1:])
        wrapped=renderer._wrap_subtitle_text(text,max_width=display_width)
        if len(wrapped.splitlines())>2:raise ValueError('实际字幕超过两行，需要按真实词级时间进一步分段。')
        def ass_time(seconds):
            total=round(seconds*100);whole,centiseconds=divmod(total,100);minutes,secs=divmod(whole,60);hours,minutes=divmod(minutes,60)
            return f'{hours}:{minutes:02d}:{secs:02d}.{centiseconds:02d}'
        escaped=wrapped.replace('\\','\\\\').replace('{','\\{').replace('}','\\}').replace('\n',r'\N')
        rows.append('Dialogue: 0,'+ass_time(_srt_seconds(a))+','+ass_time(_srt_seconds(b))+',Default,,0,0,0,,'+escaped)
    ass=Path(output).parent/'actual-subtitles.ass'
    header=f'''[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,Noto Sans CJK SC,{font_size},&H00FFFFFF,&H00FFFFFF,&H00121A20,&H000D2530,0,0,0,0,100,100,0,0,1,2,0,2,80,80,50,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
'''
    ass.write_text(header+'\n'.join(rows)+'\n',encoding='utf-8')
    def escape(value):return str(value).replace('\\','\\\\').replace(':','\\:').replace("'",r"\'")
    fonts=os.environ.get('SMARTCOURSE_SUBTITLE_FONTS')
    if not fonts:
        font=Path(os.environ.get('SMARTCOURSE_CJK_FONT',''))
        if not font.is_file():raise ValueError('字幕字体尚未配置到项目持久化目录。')
        fonts=str(font.parent)
    subprocess.run([renderer.ffmpeg,'-y','-v','error','-i',str(video),'-vf',f"ass=filename='{escape(ass)}':fontsdir='{escape(fonts)}'",
        '-c:v','libx264','-preset','medium','-crf','20','-r','30','-fps_mode','cfr','-c:a','copy','-movflags','+faststart',str(output)],
        check=True,capture_output=True,timeout=7200)
    return ass
