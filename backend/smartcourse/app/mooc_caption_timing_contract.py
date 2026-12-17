"""Validate an explicit, genuinely reviewed subtitle-time source without changing raw ASR."""
from pathlib import Path
import json
import wave


def declared_caption_timing_source(runner, task, root, code, paths, timeline, subtitles):
    from .mooc_qualified_revision_assets import qualified_component_revision_plan, _qpath, _stamp
    from .authoring_gateway import independent_review_route, _verified_review_source
    from .mooc_caption_review import read_srt
    if runner is None or task.get('inputs', {}).get('qualifiedComponentRevision') is None:
        return None
    plan = qualified_component_revision_plan(runner, task, root)
    stage = _qpath(root, plan, 's3/qualified-component-revision/actual-produced-speech.json')
    speech = json.loads(stage.read_text())
    revision = speech.get('actualSubtitleTimingRevision')
    if revision is None:
        return None
    if revision.get('actualProtocol') != 'explicit_same_complete_pcm_subtitle_endpoint_revision_v3':
        raise ValueError('The explicitly declared subtitle timing protocol is unsupported.')
    source = Path(revision['actualMainObservationRecord']).resolve()
    if not source.is_relative_to(Path(root).resolve()):
        raise ValueError('The declared current subtitle timing source is not owned by this task.')
    report = json.loads(source.read_text())
    current = Path(paths['subtitles']).resolve()
    if (speech['actualSubtitles'] != str(current)
            or report['actualCandidateSrtVersion'] != _stamp(current)
            or report['actualPcmWordsCanonicalTextAndMathematicalActionsChanged'] is not False
            or report['actualNewTtsAsrAvatarOrMathematicalRenderCalls'] != 0):
        raise ValueError('The current explicit subtitle source differs from its actual revision.')
    review_file = _qpath(root, plan, 's3/qualified-component-revision/actual-independent-speech-review/actual-genuine-current-Q10-source.json')
    review = json.loads(review_file.read_text())
    route = independent_review_route(runner.mooc_gateway())
    identity = _verified_review_source(route, review['actualIdentity'], require_root=True)
    actual_answer = json.loads(Path(identity['sourceVersions']['answer']['path']).read_text())['review']
    if actual_answer != review['actualResponse']:
        raise ValueError('The current declared subtitle source has a different genuine response.')
    versions = actual_answer['actualReviewedFileVersions']
    for path in [stage, source, current, paths['audio'], paths['timeline'], paths['words']]:
        if versions.get(str(Path(path).resolve())) != _stamp(path):
            raise ValueError('A consumed current subtitle/speech source lacks its genuine version binding.')
    if actual_answer['actualSpeechTarget']['actualFullWave'] != _stamp(paths['audio']):
        raise ValueError('This actual subtitle timing source belongs to different complete audio.')
    original_version = report['actualOriginalSrtVersion']
    if _stamp(original_version['path']) != original_version:
        raise ValueError('The preserved original subtitle source changed.')
    original = read_srt(original_version['path'])
    if len(original) != len(timeline['subtitles']):
        raise ValueError('The original actual timeline/subtitle set differs.')
    for before, raw in zip(original, timeline['subtitles']):
        if (before['text'] != raw['text'] or abs(before['start'] - raw['start']) > .000501
                or abs(before['end'] - raw['end']) > .000501):
            raise ValueError('The preserved original time table differs from its real original SRT.')
    rows = report['actualAll109Rows']
    joint = json.loads((Path(root) / 's1/mooc/joint-plan.json').read_text())
    canonical = [s for p in joint['pages'] for s in p['sentences']]
    if len(rows) != len(canonical) or len(rows) != len(subtitles):
        raise ValueError('The declared subtitle revision does not cover every actual utterance.')
    cursor = 0
    full = []
    for row, sentence, current_row in zip(rows, canonical, subtitles):
        if (row['sentenceId'] != sentence['id'] or row['actualProposedSrt'] != current_row
                or row['actualSrt']['text'] != sentence['text']
                or current_row['text'] != sentence['text']):
            raise ValueError('The declared timing revision changed actual utterance identity or text.')
        source_wave = row['actualCompleteWave']
        if _stamp(source_wave['path']) != source_wave:
            raise ValueError('A complete physically observed utterance changed.')
        with wave.open(source_wave['path']) as stream:
            if (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) != (24000, 1, 2):
                raise ValueError('The actually observed source PCM format differs.')
            count = stream.getnframes()
            raw = stream.readframes(count)
        if (row['actualSourceStartSample24k'] != cursor
                or row['actualSourceEndSample24k'] != cursor + count):
            raise ValueError('The explicit original utterance PCM sequence differs.')
        head = row['actualMainObservedHeadEngineeringIntervalLocalSeconds']
        tail = row['actualMainObservedTailEngineeringIntervalLocalSeconds']
        if not (0 <= head[0] <= head[1] < tail[0] <= tail[1] <= count / 24000):
            raise ValueError('The declared actual source acoustic ranges are invalid.')
        if (abs(current_row['start'] - (cursor / 24000 + sum(head) / 2)) > .000501
                or abs(current_row['end'] - (cursor / 24000 + sum(tail) / 2)) > .000501):
            raise ValueError('The actual SRT differs from its explicitly observed source-time ranges.')
        page = next(p for p in timeline['pages'] if p['page_id'] == row['page'])
        if not (page['start_time'] - .001 <= current_row['start'] < current_row['end'] <= page['end_time'] + .001):
            raise ValueError('The declared current subtitle crosses an actual page.')
        cursor += count
        full.append(raw)
    with wave.open(str(paths['audio'])) as stream:
        actual = stream.readframes(stream.getnframes())
    if b''.join(full) != actual:
        raise ValueError('The declared subtitle utterances are not the actual complete selected PCM.')
    return {'actualExpectedSubtitles': [r['actualProposedSrt'] for r in rows],
            'actualTimingSourceKind': revision['actualProtocol'],
            'actualTimingSourceVersion': _stamp(source), 'actualGenuineSourceIdentity': identity,
            'actualOriginalTimelineAndOriginalSrtMatched': True,
            'actualOriginalTimelineRetained': True, 'actualCompletePcmDirectBytesEqual': True,
            'actualNoFinalQ14OrQ21Granted': True}
