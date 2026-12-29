"""Check real burned-in subtitles against final audio and page boundaries."""
from __future__ import annotations

from .selected_media import selected_speech_directory

import json
import os
import re
import subprocess
from pathlib import Path

from .mooc_alignment import normalized
from .mooc_media import _srt_seconds,_stamp
from .mooc_manim import write_json


def read_srt(path):
    rows=[]
    for block in re.split(r'\n\s*\n',Path(path).read_text(encoding='utf-8-sig').replace('\r\n','\n').strip()):
        lines=block.splitlines();marker=next((i for i,line in enumerate(lines) if '-->' in line),None)
        if marker is None:raise ValueError('实际字幕中存在无效段落。')
        a,b=lines[marker].split('-->');rows.append({'start':_srt_seconds(a),'end':_srt_seconds(b),'text':' '.join(lines[marker+1:]).strip()})
    if not rows:raise ValueError('实际成片字幕为空。')
    return rows


def recognize_caption(image):
    root=Path(os.environ['SMARTCOURSE_ROOT']);base=root/'software/tesseract';program=base/'usr/bin/tesseract'
    if not program.is_file():raise RuntimeError('实际字幕文字识别程序未配置。')
    env=os.environ.copy();env.update(OMP_THREAD_LIMIT='2',TESSDATA_PREFIX=str(base/'usr/share/tesseract-ocr/4.00/tessdata'),
        LD_LIBRARY_PATH=':'.join([str(base/'usr/lib/x86_64-linux-gnu'),str(root/'software/dvisvgm/usr/lib/x86_64-linux-gnu'),str(root/'envs/manim/lib'),env.get('LD_LIBRARY_PATH','')]))
    result=subprocess.run([str(program),str(image),'stdout','-l','chi_sim+eng','--psm','6'],env=env,capture_output=True,text=True,timeout=60)
    if result.returncode:raise RuntimeError('实际字幕画面文字识别失败：'+result.stderr[-300:])
    return result.stdout.strip()


def read_actual_caption(video,second,path,gateway):
    ffmpeg=os.environ.get('SMARTCOURSE_FFMPEG','ffmpeg');path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    subprocess.run([ffmpeg,'-y','-v','error','-ss',str(max(0,second)),'-i',str(video),'-frames:v','1',
        '-update','1',str(path)],check=True,capture_output=True,timeout=90)
    text=recognize_caption(path)
    return {'time':second,'image':str(path),'recognizedText':text,
        'actualInputScope':'complete_actual_final_video_frame',
        'actualVideo':str(Path(video).resolve()),'actualVideoVersion':_stamp(video),
        'actualFixedSubtitleCropUsed':False,
        'method':'actual_final_complete_frame_ocr_then_subtitle_only_independent_reading_on_disagreement'}


def resolve_ocr_disagreement(record,gateway,directory):
    from .authoring_gateway import independent_review_route,independent_response_identity
    route=independent_review_route(gateway)
    from .agent_request import checked_json
    def validate(value):
        if not isinstance(value,dict) or not isinstance(value.get('text'),str):raise ValueError('实际字幕转写必须返回画面中的文字。')
        return value
    value=checked_json(gateway,
        'The image is a complete actual final-video frame, including the teaching board and presenter. '
        'Transcribe ONLY the actually visible burned-in subtitle text in the bottom caption band. '
        'Exclude slide text, headings and presenter-panel labels. '
        'Return JSON {"text":"exact visible characters","unreadableRegions":[]}. '
        'Do not infer missing text, paraphrase, translate or use an expected transcript. '
        'If any characters are unreadable, identify the region instead of inventing them.',
        validate,Path(directory),image_paths=[record['image']],max_output_tokens=1000)
    identity=independent_response_identity(gateway,Path(directory))
    if value.get('unreadableRegions'):return {**record,'actualOcrText':record['recognizedText'],
        'independentVisualReading':value,'independentReviewRoute':route,'independentReviewIdentity':identity,'unreadable':True}
    return {**record,'actualOcrText':record['recognizedText'],'recognizedText':value['text'],
        'independentVisualReading':value,'independentReviewRoute':route,'independentReviewIdentity':identity,
        'method':'actual_ocr_and_independent_visual_transcription_without_expected_text'}


def inspect_final_captions(root,code,video,gateway):
    from .authoring_gateway import independent_review_route
    route=independent_review_route(gateway)
    root=Path(root);folder=root/'mooc-checks/final-captions'/code;folder.mkdir(parents=True,exist_ok=True)
    rows=read_srt(selected_speech_directory(root,code)/'subtitles.srt')
    joint=json.loads((root/'s1/mooc/joint-plan.json').read_text());source=''.join(p['script_text'] for p in joint['pages'])
    final=json.loads((root/'mooc-checks/final-sync'/code/'independent-final-alignment.json').read_text())
    timeline=json.loads((selected_speech_directory(root,code)/'timeline.json').read_text())
    mappings=final['sourceCharacterWordRanges'];ranges=final['sourceCharacterRanges'];words=final['words']
    records=[];issues=[];cursor=0;previous_end=0
    text_chars=[(i,c) for i,c in enumerate(source) if not c.isspace()]
    compact=''.join(c for i,c in text_chars)
    for number,row in enumerate(rows,1):
        if not previous_end<=row['start']<row['end']:raise ValueError('实际字幕顺序或时间区间无效。')
        previous_end=row['end'];needle=''.join(row['text'].split())
        from_compact=next((n for n,(i,c) in enumerate(text_chars) if i>=cursor),len(text_chars))
        found=compact.find(needle,from_compact)
        if found<0 or not needle:raise ValueError('实际字幕文字或顺序与经过审阅的完整讲稿不一致。')
        position=text_chars[found][0];end=text_chars[found+len(needle)-1][0]+1
        if any(c.isalnum() for c in source[cursor:position]):
            issues.append({'subtitle':number,'message':'实际字幕遗漏了此前讲稿内容。','sourceStart':cursor,'sourceEnd':position})
        cursor=end
        indices=[i for i,(a,b) in enumerate(ranges) if position<=a and b<=end]
        matched=[mappings[str(i)] for i in indices if str(i) in mappings]
        if not matched or len(matched)/max(1,len(indices))<.95:raise ValueError('最终音轨没有充分识别出本段字幕对应的实际语音。')
        first=min(a for a,b in matched);last=max(b for a,b in matched)
        actual_start=words[first]['start'];actual_end=words[last]['end']
        page=next((p for p in timeline['pages'] if p['start_time']-.001<=row['start'] and row['end']<=p['end_time']+.001),None)
        if page is None:issues.append({'subtitle':number,'message':'字幕跨越实际页面边界。','start':row['start'],'end':row['end']})
        if abs(row['start']-actual_start)>.3 or abs(row['end']-actual_end)>.3:
            issues.append({'subtitle':number,'message':'实际字幕边界与最终音轨识别的语句边界偏差超过 0.3 秒。',
                'subtitleStart':row['start'],'spokenStart':actual_start,'subtitleEnd':row['end'],'spokenEnd':actual_end})
        item=folder/f'caption-{number:04d}';item.mkdir(exist_ok=True)
        observations=[]
        for label,second in [('begin',row['start']+.05),('middle',(row['start']+row['end'])/2),('end',row['end']-.05)]:
            second=max(row['start']+.01,min(row['end']-.01,second))
            observed=read_actual_caption(video,second,item/(label+'.png'),gateway)
            if normalized(observed['recognizedText'])!=normalized(row['text']):
                observed=resolve_ocr_disagreement(observed,gateway,item/(label+'-visual-reading'))
            if observed.get('unreadable') or normalized(observed['recognizedText'])!=normalized(row['text']):
                issues.append({'subtitle':number,'time':second,'message':'最终字幕存在未显示完整、错字或不可读区域。',
                    'expected':row['text'],'observed':observed['recognizedText'],'image':observed['image']})
            observations.append(observed)
        records.append({'subtitle':number,'page':page['page_id'] if page else None,'actualSrt':row,
            'independentSpokenStart':actual_start,'independentSpokenEnd':actual_end,'observations':observations})
        write_json(item/'actual-caption-review.json',records[-1])
        write_json(folder/'progress.json',{'checkedSubtitles':len(records),'totalSubtitles':len(rows),'issues':issues})
    if any(c.isalnum() for c in source[cursor:]):issues.append({'message':'实际字幕遗漏了结尾讲稿内容。','sourceStart':cursor,'sourceEnd':len(source)})
    result={'method':'independent_final_audio_words_page_boundaries_and_actual_burned_subtitle_images',
        'independentReviewRoute':route,
        'video':str(video),'videoVersion':_stamp(video),'checkedSubtitles':len(records),'records':records,'issues':issues,'passed':not issues,
        'courseAcceptance':'caption_review_only'}
    write_json(folder/'caption-review.json',result);return result
