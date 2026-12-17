"""Compose one lecture from actual speech, static pages and timed Manim clips."""
from __future__ import annotations

from .selected_media import selected_speech_directory

from .authoring_gateway import authoring_gateway

import copy
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .agent_request import checked_json
from .mooc_manim import align_to_speech, render_scene, validate_scene, write_json, normalize


def _stamp(path):
    path = Path(path)
    stat = path.stat()
    return {'path': str(path.resolve()), 'bytes': stat.st_size, 'modifiedNs': stat.st_mtime_ns}


def _srt_seconds(value):
    match = re.fullmatch(r'(\d+):(\d+):(\d+)[,.](\d{3})', value.strip())
    if not match:
        raise ValueError('语音字幕时间格式无效。')
    h, m, s, ms = map(int, match.groups())
    return h*3600+m*60+s+ms/1000


def read_speech_sentences(path, page):
    rows = []
    start = float(page['start_time'])
    end = float(page['end_time'])
    content = Path(path).read_text(encoding='utf-8-sig').replace('\r\n', '\n')
    for block in re.split(r'\n\s*\n', content.strip()):
        lines = block.splitlines()
        marker = next((i for i, line in enumerate(lines) if '-->' in line), None)
        if marker is None:
            continue
        left, right = lines[marker].split('-->')
        a, b = _srt_seconds(left), _srt_seconds(right)
        if a >= start-.02 and b <= end+.02:
            rows.append({'start': max(0, a-start), 'end': min(end-start, b-start),
                         'text': ' '.join(lines[marker+1:])})
    return rows


def bind_actual_cues(scene, page, sentences, gateway, directory, resources):
    scene = validate_scene(scene)
    try:
        return scene, align_to_speech(scene, float(page['duration']), sentences)
    except ValueError:
        pass
    def validate(result):
        if not isinstance(result, dict) or not isinstance(result.get('steps'), list):
            raise ValueError('语音动作对应关系格式无效。')
        candidate = copy.deepcopy(scene)
        candidate['steps'] = result['steps']
        candidate = validate_scene(candidate)
        timing = align_to_speech(candidate, float(page['duration']), sentences)
        return {'scene': candidate, 'timing': timing}
    prompt = ('Match these visual teaching steps to the actual transcribed speech in the requested order. '
              'Return JSON {"steps":[{"id":"unchanged step id","cue":"exact beginning of an actual supplied sentence"}]}. '
              'Preserve every step ID and order. Select distinct measured sentences in order. '
              'Each cue must be the exact beginning of that sentence; do not invent, translate or paraphrase it. '
              'Use the sentence that actually describes the corresponding visual event. '
              'If the speech does not explain the visual process, return no match rather than making up a time.\n'
              +json.dumps({'scene': scene, 'spokenScript': page.get('script_text'), 'sentences': sentences}, ensure_ascii=False))
    with resources.acquire('language'):
        value = checked_json(authoring_gateway(gateway), prompt, validate, Path(directory)/'alignment-requests',
                             reasoning_effort='high', max_output_tokens=3000)
    return value['scene'], value['timing']


def insert_keyframes(pptx, frames):
    if not frames:
        return
    from pptx import Presentation
    deck = Presentation(pptx)
    for page, image in frames.items():
        slide = deck.slides[page-1]
        for shape in list(slide.shapes):
            slide.shapes._spTree.remove(shape._element)
        slide.shapes.add_picture(str(image), 0, 0, width=deck.slide_width, height=deck.slide_height)
    pending = Path(pptx).with_name('.'+Path(pptx).stem+'.keyframe.pptx')
    deck.save(pending)
    pending.replace(pptx)


def compose_mooc(runner, task, root, code, compose_agent, progress):
    narrative=json.loads((root/'s1/mooc/narrative.json').read_text())
    if narrative.get('schemaVersion')==2:
        from .mooc_final_repair import compose_reviewed_native_mooc
        return compose_reviewed_native_mooc(runner,task,root,code,compose_agent,progress)
    raise ValueError('旧的四类预设动画课程不能进入当前正式课程成片生成。')


def compose_legacy_mooc(runner, task, root, code, compose_agent, progress):
    from agents.code_video_composer import CodeVideoComposeAgent
    from .pptx_render import render_pptx
    runtime = root/'runtime'/code
    speech_root = selected_speech_directory(root,code)
    timeline = json.loads((speech_root/'timeline.json').read_text())
    narrative = json.loads((root/'s1/mooc/narrative.json').read_text())
    plans = {p['page_id']: p for p in narrative['pages']}
    translated = json.loads((root/'s2'/code/'translated_structure.json').read_text())
    titles = {p['page_id']: p.get('title', '') for p in translated['pages']}
    folder = root/'s5'/code/'mooc-manim'
    folder.mkdir(parents=True, exist_ok=True)
    images = render_pptx(root/'s2'/code/'translated.pptx', folder/'slides', width=1920)
    renderer = CodeVideoComposeAgent(str(root/'runtime'))
    ffmpeg = os.environ.get('SMARTCOURSE_FFMPEG') or shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('缺少课程合成程序 FFmpeg。')
    clips, frames, records = [], {}, []
    theme = task['inputs']['moocContext'].get('visualTheme', {})
    for index, page in enumerate(timeline['pages']):
        pid = int(page['page_id'])
        plan = plans[pid]
        duration = float(page['duration'])
        dest = folder/f'page-{pid:03d}'
        dest.mkdir(exist_ok=True)
        if plan['kind'] == 'manim':
            scene = copy.deepcopy(plan['scene'])
            scene['title'] = titles.get(pid) or scene['title']
            sentences = read_speech_sentences(speech_root/'subtitles.srt', page)
            scene, timing = bind_actual_cues(scene, page, sentences, runner.mooc_gateway(), dest, runner.resources)
            previous = json.loads((dest/'render-request.json').read_text()) if (dest/'render-request.json').is_file() else {}
            expected = {'scene': scene, 'timing': timing, 'theme': theme}
            result_path = dest/'result.json'
            result = json.loads(result_path.read_text()) if result_path.is_file() else {}
            if previous == expected and result.get('status') == 'rendered' and Path(result.get('video', '')).is_file():
                rendered = result
                reused = True
            else:
                rendered = render_scene(scene, dest, timing, theme)
                write_json(dest/'render-request.json', expected)
                reused = False
            background = Path(rendered['video'])
            frames[pid] = Path(rendered['keyframe'])
            record = {'page': pid, 'kind': 'manim', 'render': rendered, 'renderReused': reused}
        else:
            background = dest/'static.mp4'
            expected = {'image': _stamp(images[pid-1]), 'duration': duration}
            cached = json.loads((dest/'static-input.json').read_text()) if (dest/'static-input.json').is_file() else {}
            if not background.is_file() or expected != cached:
                subprocess.run([ffmpeg, '-y', '-v', 'error', '-loop', '1', '-i', str(images[pid-1]),
                    '-t', str(duration), '-r', '30', '-c:v', 'libx264', '-preset', 'veryfast',
                    '-pix_fmt', 'yuv420p', str(background)], check=True, capture_output=True, timeout=900)
                write_json(dest/'static-input.json', expected)
            record = {'page': pid, 'kind': 'static'}
        avatar = runtime/'s4_output/avatars'/f'page_{pid:03d}.mp4'
        audio = Path(page['wav_path'])
        if not avatar.is_file() or not audio.is_file():
            raise ValueError('本页缺少实际配音或数字人视频。')
        segment = dest/'composed.mp4'
        expected = {'background': _stamp(background), 'avatar': _stamp(avatar), 'audio': _stamp(audio),
                    'duration': duration, 'layoutVersion': 'mooc-framed-1'}
        saved = json.loads((dest/'composition-input.json').read_text()) if (dest/'composition-input.json').is_file() else {}
        if saved != expected or not segment.is_file():
            renderer._compose_scene(background, avatar, audio, duration, segment)
            write_json(dest/'composition-input.json', expected)
            record['compositionReused'] = False
        else:
            record['compositionReused'] = True
        clips.append(str(segment))
        records.append(record)
        progress(index+1, len(timeline['pages'])+2, pid, '静态课件与 Manim 页面合成')
    output = runtime/'s5_output/final_video.mp4'
    output.parent.mkdir(parents=True, exist_ok=True)
    compose_agent._concat_videos(clips, str(output), audio_path=str(speech_root/'full_audio.wav'),
                                  durations=[float(p['duration']) for p in timeline['pages']])
    if task['inputs'].get('subtitlesEnabled', True):
        renderer._subtitles(output, speech_root/'subtitles.srt', output.with_name('captioned.mp4'))
        output.with_name('captioned.mp4').replace(output)
    narrated = root/'s3'/code/'course-with-narration.pptx'
    insert_keyframes(narrated, frames)
    manifest = {'pages': records, 'video': str(output), 'sourceTiming': 'actual_speech_timestamps',
                'finalVideoSyncAcceptance': 'not_measured', 'teacherAcceptance': 'pending'}
    write_json(folder/'mixed-course.json', manifest)
    return {'output_path': str(output), 'total_pages': len(clips), 'composed_segments': len(clips),
            'file_size_mb': round(output.stat().st_size/1024/1024, 2), 'mooc_manifest': str(folder/'mixed-course.json')}
