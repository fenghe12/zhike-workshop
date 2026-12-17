"""Reuse completed, genuinely reviewed current mathematics without changing its files."""
from pathlib import Path
import json


def bind_qualified_current_math_after_speech(runner,task,root,code,plan,gateway,progress=None):
    from .mooc_qualified_revision_assets import _qpath,validate_qualified_current_math
    path=_qpath(root,plan,Path('s5')/code/'qualified-component-revision/actual-produced-current-math.json')
    if not path.exists():
        from .mooc_qualified_revision_content import bind_qualified_current_math_after_speech as produce
        return produce(runner,task,root,code,plan,gateway,progress)
    value=validate_qualified_current_math(runner,task,root,plan,json.loads(path.read_text()))
    if value['actualReviewPhase']!='current_selected_speech':raise ValueError('A preview does not provide current speech-bound mathematics.')
    from .selected_media import selected_speech_paths
    from .selected_native_components import global_pcm_frame_clock
    paths=selected_speech_paths(root,code);clock=global_pcm_frame_clock(json.loads(paths['timeline'].read_text()),paths['audio'])
    if json.loads(Path(value['actualFullPcmClock']).read_text())!=clock:raise ValueError('Actual current speech clock differs from reviewed mathematical timing.')
    return value
