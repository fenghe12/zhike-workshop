"""Multi-engine renderers and 1080p FFmpeg video composer."""

from smartcourse.renderers.asr_offline import (
    char_error_rate,
    normalize_domain_lexicon,
    transcribe_offline_wav,
)
from smartcourse.renderers.avatar_vidu import (
    compute_person_motion_score,
    render_vidu_clip,
)
from smartcourse.renderers.browser_renderer import export_interactive_html_deck
from smartcourse.renderers.composer import (
    append_outro_to_mp4,
    compose_lecture_mp4,
    composite_tv_onto_frame,
    render_intro_card_mp4,
    render_outro_card_mp4,
    synth_outro_chime_wav,
)
from smartcourse.renderers.manim_renderer import (
    generate_manim_scene_source,
    render_manim_scene,
)
from smartcourse.renderers.pillow_renderer import (
    build_subtitle_pill_overlay,
    render_question_card_frames,
    render_stepwise_frames,
    render_visual_plan_png,
)
from smartcourse.renderers.progressive_slide_renderer import (
    UnsupportedSlideObjectError,
    render_progressive_orig_slide,
)
from smartcourse.renderers.tts_cosyvoice import (
    concat_wavs_with_pauses,
    read_wav_duration_s,
    synthesize_beats_cosyvoice_remote,
    synthesize_beats_local_say,
)

__all__ = [
    "build_subtitle_pill_overlay",
    "render_question_card_frames",
    "render_visual_plan_png",
    "render_stepwise_frames",
    "UnsupportedSlideObjectError",
    "render_progressive_orig_slide",
    "generate_manim_scene_source",
    "render_manim_scene",
    "export_interactive_html_deck",
    "synthesize_beats_cosyvoice_remote",
    "synthesize_beats_local_say",
    "concat_wavs_with_pauses",
    "read_wav_duration_s",
    "render_vidu_clip",
    "compute_person_motion_score",
    "transcribe_offline_wav",
    "normalize_domain_lexicon",
    "char_error_rate",
    "composite_tv_onto_frame",
    "render_intro_card_mp4",
    "render_outro_card_mp4",
    "synth_outro_chime_wav",
    "append_outro_to_mp4",
    "compose_lecture_mp4",
]
