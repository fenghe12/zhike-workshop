"""Measured candidate-generation checks; independent final acceptance stays pending."""
from pathlib import Path
from fractions import Fraction
import json
import os
import re
import subprocess
import wave

from .mooc_manim import write_json
from .mooc_incremental_media import normal_revision_plan


def inspect_normal_generated_candidate(task, root, code, result,actual_runner=None):
    root = Path(root).resolve()
    if normal_revision_plan(task, root) is None:
        from .mooc_qualified_revision_assets import qualified_component_revision_plan
        if actual_runner is None or qualified_component_revision_plan(actual_runner,task,root)is None:
            raise ValueError('当前任务缺少正常候选生成来源。')
    from .selected_media import selected_speech_paths
    from .mooc_acceptance import inspect_media
    from .mooc_caption_review import read_srt
    paths = selected_speech_paths(root, code)
    video = Path(result['output_path']).resolve()
    if not video.is_relative_to(root) or not video.is_file():
        raise ValueError('实际候选视频不属于当前任务。')
    directory = root / 'mooc-checks/normal-candidate-generation' / code
    directory.mkdir(parents=True, exist_ok=True)
    mixed = json.loads(Path(result['mooc_manifest']).read_text())
    if mixed['taskId'] != task['id'] or Path(mixed['video']).resolve() != video:
        raise ValueError('实际候选合成记录与当前视频不同。')
    info = inspect_media(video)
    stream = next(s for s in info['streams'] if s['codec_type'] == 'video')
    if [stream['width'], stream['height']] != [1920, 1080] or Fraction(stream['avg_frame_rate']) != 30:
        raise ValueError('实际候选视频未满足1080p30。')
    write_json(directory / 'actual-video-probe.json', info)
    timeline = json.loads(paths['timeline'].read_text())
    joint = json.loads((root / 's1/mooc/joint-plan.json').read_text())
    subtitles = read_srt(paths['subtitles'])
    if [s['text'] for s in subtitles] != [s['text'] for p in joint['pages'] for s in p['sentences']]:
        raise ValueError('实际候选字幕正文与当前完整讲稿不同。')
    from .mooc_caption_timing_contract import declared_caption_timing_source
    explicit_timing = declared_caption_timing_source(actual_runner, task, root, code, paths, timeline, subtitles)
    expected_timing = explicit_timing['actualExpectedSubtitles'] if explicit_timing is not None else timeline['subtitles']
    original_timing_matches = (len(subtitles) == len(timeline['subtitles']) and all(
        a['text'] == b['text'] and abs(a['start']-b['start']) <= .000501 and abs(a['end']-b['end']) <= .000501
        for a,b in zip(subtitles,timeline['subtitles'])))
    if len(subtitles) != len(expected_timing):
        raise ValueError('实际字幕与所选真实时间表数量不同。')
    for row, source in zip(subtitles, expected_timing):
        if row['text'] != source['text'] or abs(row['start'] - source['start']) > .000501 or abs(row['end'] - source['end']) > .000501:
            raise ValueError('实际字幕时间或原文与同版时间表不同。')
    caption_file = video.with_suffix('.caption-render.json')
    captions = json.loads(caption_file.read_text())
    if (captions['captionCount'] != len(subtitles)
            or captions['actualFullSourceFontCoverage']['allActualSourceCharactersCovered'] is not True
            or {p['sourceText'] for p in captions['actualCaptionLayouts']} != {s['text'] for s in subtitles}):
        raise ValueError('实际字幕图层未覆盖完整原句或字形。')
    for layout in captions['actualCaptionLayouts']:
        if (layout['allOriginalNonWhitespaceCharactersPreserved'] is not True
                or layout['textWidth'] > layout['availableTextWidth']
                or layout['textHeight'] > 1080 * .16):
            raise ValueError('实际字幕图层长度或字符保留检查未通过。')
    ffmpeg = os.environ['SMARTCOURSE_FFMPEG']
    before = Path(result['actualBeforeCaptions'])
    decoded = []
    for label, source in [('before', before), ('after', video)]:
        target = directory / ('actual-' + label + '-same-decoder.wav')
        command = [ffmpeg, '-y', '-nostdin', '-v', 'error', '-i', str(source), '-vn', '-ac', '1',
                   '-ar', '16000', '-c:a', 'pcm_s16le', str(target)]
        subprocess.run(command, check=True, capture_output=True)
        write_json(directory / (label + '-decode-command.json'), {'command': command})
        with wave.open(str(target)) as pcm:
            decoded.append((pcm.getparams()[:4], pcm.readframes(pcm.getnframes())))
    if decoded[0] != decoded[1]:
        raise ValueError('同一解码器得到的字幕前后完整音轨PCM不同。')
    log = directory / 'actual-complete-avatar-black-freeze-decode.log'
    x, y, w, h = mixed['actualFinalLayout']['avatarRegion']
    command = [ffmpeg, '-nostdin', '-v', 'info', '-threads', '2', '-i', str(video), '-an', '-vf',
               f'crop={w}:{h}:{x}:{y},blackdetect=d=0.03:pic_th=0.98:pix_th=0.1,freezedetect=n=-60dB:d=2',
               '-f', 'null', '-']
    with log.open('w') as output:
        subprocess.run(command, stdout=subprocess.DEVNULL, stderr=output, check=True)
    text = log.read_text()
    black = [{'start': float(m[1]), 'end': float(m[2]), 'duration': float(m[3])}
             for m in re.finditer(r'black_start:([\d.]+) black_end:([\d.]+) black_duration:([\d.]+)', text)]
    frozen = []
    active = None
    for line in text.splitlines():
        start = re.search(r'freeze_start: ([\d.]+)', line)
        end = re.search(r'freeze_end: ([\d.]+)', line)
        if start:
            active = float(start[1])
        if end and active is not None:
            frozen.append([active, float(end[1])])
            active = None
    if active is not None:
        frozen.append([active, info['durationSeconds']])
    words = json.loads(paths['words'].read_text())['words']
    freeze_rows = [{'start': a, 'end': b,
                   'sourceRecognizedSpeechSeconds': sum(max(0, min(b, p['end']) - max(a, p['start'])) for p in words)}
                   for a, b in frozen]
    record = {'actualTaskId': task['id'], 'actualVideo': str(video), 'actualVideoProbe': str(directory / 'actual-video-probe.json'),
        'actualSubtitleCount': len(subtitles), 'actualSrtTextAndTimelineTimesMatched': original_timing_matches,
        'actualSrtTextAndDeclaredTimingSourceMatched': True,
        'actualExplicitSubtitleTimingSource': explicit_timing,
        'actualCaptionRenderRecord': str(caption_file), 'actualCaptionGlyphAndWidthChecksPassed': True,
        'actualSameDecoder': ffmpeg, 'actualBeforeAndAfterDecodedPcmEqual': True,
        'actualDecodedPcmBytes': len(decoded[0][1]), 'actualBlackIntervals': black,
        'actualFreezeIntervals': freeze_rows, 'actualAvatarDecodeLog': str(log),
        'actualSpeakingOverlapSource': str(paths['words']), 'actualFreshFinalTranscriptionClaimed': False,
        'actualNewSyncNetOrTenPointMeasurementsExecuted': False, 'actualIndependentFinalReview': 'pending',
        'teacherAcceptance': 'pending_user'}
    write_json(directory / 'actual-candidate-generation-checks.json', record)
    if black or any(r['sourceRecognizedSpeechSeconds'] > .4 for r in freeze_rows):
        raise ValueError('实际候选人物区域存在黑帧或说话期间持续停帧。')
    return directory / 'actual-candidate-generation-checks.json'
