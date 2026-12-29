"""Render caption images once, then overlay them with FFmpeg at measured frame times."""
import heapq
import json
import math
import os
import re
import shutil
import subprocess
import time
import uuid
import unicodedata
from functools import lru_cache
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def _seconds(value):
    hours, minutes, remainder = value.strip().replace(',', '.').split(':')
    return int(hours) * 3600 + int(minutes) * 60 + float(remainder)


def caption_events(subtitles, fps, frame_count):
    """Keep the original first-matching-cue order, including shared boundary frames."""
    changes = {0: [], frame_count: []}
    active = set()
    earliest = []
    for index, (start, end, _text) in enumerate(subtitles):
        first = max(0, math.ceil(start * fps - 1e-7))
        stop = min(frame_count, math.floor(end * fps + 1e-7) + 1)
        if stop <= first:
            continue
        changes.setdefault(first, []).append((True, index))
        changes.setdefault(stop, []).append((False, index))
    boundaries = sorted(changes)
    result = []
    for position, frame in enumerate(boundaries[:-1]):
        for enabled, index in changes[frame]:
            if enabled:
                active.add(index)
                heapq.heappush(earliest, index)
            else:
                active.discard(index)
        while earliest and earliest[0] not in active:
            heapq.heappop(earliest)
        text = subtitles[earliest[0]][2] if earliest else None
        count = boundaries[position + 1] - frame
        if result and result[-1]['text'] == text:
            result[-1]['frames'] += count
        else:
            result.append({'startFrame': frame, 'frames': count, 'text': text})
    return result


def _font_role(char):
    return 'latin_times' if unicodedata.name(char,'').startswith('LATIN ') else 'cjk'


@lru_cache(maxsize=8)
def _font_characters(path,modified_ns):
    from fontTools.ttLib import TTFont
    with TTFont(path,fontNumber=0,lazy=True)as font:
        return frozenset((font.getBestCmap()or{}).keys())


def caption_font_coverage(texts,cjk_path,latin_path=None):
    """Check every actual source character against the explicitly assigned typeface."""
    if latin_path is None:
        from .config import configured_persistent_storage_root
        latin_path=os.environ.get('SMARTCOURSE_CAPTION_LATIN_FONT')or str(configured_persistent_storage_root()/'smartcourse/system/usr/share/fonts/truetype/smartcourse-times-new-roman/Times New Roman.ttf')
    paths={'cjk':Path(cjk_path).resolve(),'latin_times':Path(latin_path).resolve()}
    for path in paths.values():
        if not path.is_file():raise FileNotFoundError('The explicitly selected caption font is missing: '+str(path))
    maps={key:_font_characters(str(path),path.stat().st_mtime_ns)for key,path in paths.items()}
    assigned={key:set()for key in paths}
    for text in texts:
        for char in text:
            if char in '\r\n\t':continue
            role=_font_role(char)
            if ord(char)not in maps[role]:
                raise ValueError('Caption character '+repr(char)+' U+'+format(ord(char),'04X')+' is not covered by its explicitly assigned '+role+' font')
            assigned[role].add(char)
    return {'policy':'explicit_CJK_and_Latin_Times_New_Roman_v1','fonts':{key:str(path)for key,path in paths.items()},
        'actualCharactersByFont':{key:sorted(value)for key,value in assigned.items()},
        'allActualSourceCharactersCovered':True,'sourceUnicodeChanged':False,'automaticAlternativeFontSearch':False}


def _routed_runs(text,primary,latin):
    result=[]
    for char in text:
        role=_font_role(char)
        if result and result[-1][0]==role:result[-1]=(role,result[-1][1]+char)
        else:result.append((role,char))
    return [(role,part,latin if role=='latin_times'else primary)for role,part in result]


def _routed_line(text,primary,latin,stroke_width=0):
    cursor=0.0;boxes=[];runs=[]
    for role,part,font in _routed_runs(text,primary,latin):
        box=font.getbbox(part,anchor='ls',stroke_width=stroke_width)
        boxes.append((cursor+box[0],box[1],cursor+box[2],box[3]));runs.append((cursor,role,part,font));cursor+=font.getlength(part)
    if not boxes:return (0,0,0,0),runs
    return (min(b[0]for b in boxes),min(b[1]for b in boxes),max(b[2]for b in boxes),max(b[3]for b in boxes)),runs


class _RoutedWidthDraw:
    def __init__(self,primary,latin):self.primary,self.latin=primary,latin
    def textbbox(self,xy,text,**options):
        return _routed_line(text,self.primary,self.latin,options.get('stroke_width',0))[0]


def _render_tile(text,width,height,safe_width,band_height,font_path,wrap):
    image=Image.new('RGBA',(safe_width,band_height),(0,0,0,0))
    if text is None:return image
    coverage=caption_font_coverage([text],font_path);draw=ImageDraw.Draw(image);base_size=max(28,round(width*.018));available=safe_width-round(width*.04)
    for size in range(base_size,max(18,round(width*.011))-1,-1):
        primary=ImageFont.truetype(coverage['fonts']['cjk'],size);latin=ImageFont.truetype(coverage['fonts']['latin_times'],size)
        wrapped=wrap(text,_RoutedWidthDraw(primary,latin),primary,max_width=available)
        if ''.join(wrapped.split())!=''.join(text.split()):raise ValueError('字幕分行改变了原句的非空白字符，不能继续输出')
        lines=wrapped.split('\n');layouts=[_routed_line(line,primary,latin)for line in lines]
        step=max(sum(primary.getmetrics()),sum(latin.getmetrics()))+8
        left=min(box[0]for box,runs in layouts);top=min(box[1]+i*step for i,(box,runs)in enumerate(layouts));right=max(box[2]for box,runs in layouts);bottom=max(box[3]+i*step for i,(box,runs)in enumerate(layouts));text_width=math.ceil(right-left);text_height=math.ceil(bottom-top)
        if(len(lines)<=3 and text_height<=height*.16 and text_width<=available):break
    else:raise ValueError('字幕长度超出安全显示区域，请拆分讲稿语句')
    padding_x,padding_y=max(24,round(width*.018)),max(14,round(height*.014));box_width=min(safe_width,text_width+padding_x*2);box_left=(safe_width-box_width)//2;box_top=band_height-text_height-padding_y*2-round(height*.03)
    if box_top<0:raise ValueError('The actual complete caption does not fit its persistent output tile')
    draw.rounded_rectangle((box_left,box_top,box_left+box_width,box_top+text_height+padding_y*2),radius=max(12,round(height*.012)),fill=(0,0,0,255));actual_runs=[]
    for i,(box,runs)in enumerate(layouts):
        line_width=box[2]-box[0];x=(safe_width-line_width)/2-box[0];baseline=box_top+padding_y-top+i*step
        for advance,role,part,font in runs:
            draw.text((x+advance,baseline),part,font=font,anchor='ls',fill=(255,255,255,255));actual_runs.append({'line':i,'text':part,'fontRole':role,'fontFile':coverage['fonts'][role],'baselineX':x+advance,'baselineY':baseline})
    if ''.join(r['text']for r in actual_runs).replace(' ','')!=''.join(wrapped.splitlines()).replace(' ',''):raise ValueError('Actual typeface routing changed the source caption characters')
    image.info['actualCaptionLayout']={'sourceText':text,'wrappedText':wrapped,'fontPixels':size,'textWidth':text_width,'textHeight':text_height,'availableTextWidth':available,'tileWidth':safe_width,'tileHeight':band_height,'allOriginalNonWhitespaceCharactersPreserved':True,'fontPolicy':coverage,'actualRenderedTypefaceRuns':actual_runs}
    return image


def burn_captions(video_path, srt_path, output_path, bbox_map, audio_path, horizontal_bounds, wrap):
    started = time.perf_counter()
    video_path, output_path = Path(video_path).resolve(), Path(output_path).resolve()
    ffmpeg = os.environ.get('SMARTCOURSE_FFMPEG') or shutil.which('ffmpeg')
    ffprobe = os.environ.get('SMARTCOURSE_FFPROBE') or shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        raise RuntimeError('字幕合成需要 FFmpeg 和 FFprobe')
    probe = json.loads(subprocess.check_output([ffprobe, '-v', 'error', '-select_streams', 'v:0',
        '-show_entries', 'stream=width,height,avg_frame_rate,nb_frames,duration:format=duration',
        '-of', 'json', str(video_path)], timeout=30))
    stream = probe['streams'][0]
    rate = Fraction(stream['avg_frame_rate'])
    fps = float(rate)
    width, height = int(stream['width']), int(stream['height'])
    count = stream.get('nb_frames')
    frame_count = int(count) if count and count != 'N/A' else round(float(stream.get('duration') or probe['format']['duration']) * fps)
    subtitles = []
    for block in re.split(r'\n\s*\n', Path(srt_path).read_text(encoding='utf-8-sig').strip()):
        lines = block.splitlines()
        if len(lines) >= 3 and '-->' in lines[1]:
            start, end = map(_seconds, lines[1].split('-->'))
            subtitles.append((start, end, '\n'.join(lines[2:])))
    if not subtitles:
        return
    left, right = horizontal_bounds(width, height, bbox_map or {})
    safe_width = max(1, right - left)
    band_height = min(height, math.ceil(height * .16) + 2 * max(14, round(height * .014)) + round(height * .03) + 2)
    font = os.environ.get('SMARTCOURSE_CJK_FONT', '/home/ma-user/work/smartcourse/shared/smartcourse-cn-font.ttc')
    font_coverage=caption_font_coverage([text for start,end,text in subtitles],font)
    work = output_path.parent / 'caption-overlays' / uuid.uuid4().hex
    work.mkdir(parents=True, mode=0o700)
    events = caption_events(subtitles, fps, frame_count)
    tiles = {}
    tile_layouts=[]
    manifest = ['ffconcat version 1.0']
    for event in events:
        text = event['text']
        if text not in tiles:
            name = f'caption-{len(tiles):04d}.png'
            tile=_render_tile(text, width, height, safe_width, band_height, font, wrap)
            tile.save(work/name)
            if tile.info.get('actualCaptionLayout')is not None:
                tile_layouts.append({'actualImage':str(work/name),**tile.info['actualCaptionLayout']})
            tiles[text] = name
        manifest.append(f"file '{tiles[text]}'")
        if rate != 25:
            manifest.append(f'option framerate {rate}')
        manifest.append(f"duration {event['frames'] / fps:.9f}")
    manifest.append(f"file '{tiles[events[-1]['text']]}'")
    if rate != 25:
        manifest.append(f'option framerate {rate}')
    (work / 'captions.ffconcat').write_text('\n'.join(manifest) + '\n')
    pending = work / 'captioned.mp4'
    filters = (f'[1:v]fps={rate}:round=near,format=rgba[caption];'
        f'[0:v][caption]overlay=x={left}:y={height-band_height}:eof_action=pass:repeatlast=0:format=auto,format=yuv420p[video]')
    threads = max(1, int(os.environ.get('SMARTCOURSE_COMPOSE_THREADS', '2')))
    command = [ffmpeg, '-y', '-nostdin', '-v', 'error', '-threads', str(threads), '-i', str(video_path),
        '-f', 'concat', '-safe', '0', '-i', str(work/'captions.ffconcat'), '-i', str(audio_path or video_path),
        '-filter_complex_threads', str(threads), '-filter_complex', filters,
        '-map', '[video]', '-map', '2:a:0', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
        '-pix_fmt', 'yuv420p', '-threads', str(threads), '-c:a', 'aac', '-b:a', '128k',
        '-t', f'{frame_count/fps:.9f}', '-r', str(rate), '-movflags', '+faststart', str(pending)]
    with (work/'ffmpeg.log').open('w') as log:
        subprocess.run(command, stdout=log, stderr=log, check=True, timeout=max(600, frame_count/fps * 6))
    completed = json.loads(subprocess.check_output([ffprobe, '-v', 'error', '-select_streams', 'v:0',
        '-show_entries', 'stream=avg_frame_rate,nb_frames:format=duration', '-of', 'json', str(pending)], timeout=30))
    actual = completed['streams'][0]
    if Fraction(actual['avg_frame_rate']) != rate or int(actual['nb_frames']) != frame_count:
        raise RuntimeError('字幕合成后的帧率或帧数与原视频不一致')
    pending.replace(output_path)
    record = {'renderer':'ffmpeg-caption-images-v1','captionCount':len(subtitles),'uniqueImages':len(tiles),
              'frameCount':frame_count,'fps':str(rate),'elapsedSeconds':round(time.perf_counter()-started,3),
              'overlayDirectory':str(work),'actualCaptionLayouts':tile_layouts,
              'actualOriginalSrtTextAndTimesChanged':False,'actualFullSourceFontCoverage':font_coverage}
    output_path.with_suffix('.caption-render.json').write_text(json.dumps(record, ensure_ascii=False, indent=2))
