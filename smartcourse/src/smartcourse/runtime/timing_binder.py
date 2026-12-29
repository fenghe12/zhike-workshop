"""EcoVid symbolic @beat parsing and TTS duration timing binder."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from smartcourse.contracts.projector import resolve_template, tts_normalize

_BEAT_RE = re.compile(r"@beat\[([^\]]+)\]\s*")
_RESIDUAL_BEAT_MARKUP_RE = re.compile(r"(?:@beat\[[^\]]*\]|\b(?:id|target|intent)\s*=\s*[A-Za-z0-9_]+\]?)", flags=re.IGNORECASE)


def _strip_beat_markup(text: str) -> str:
    cleaned = _RESIDUAL_BEAT_MARKUP_RE.sub("", str(text or ""))
    return re.sub(r"\s{2,}", " ", cleaned).strip(" ,，;；]")


@dataclass
class BeatSegment:
    beat_id: str
    target: str
    intent: str
    raw_template: str
    subtitle_text: str
    tts_text: str
    is_qualitative_flip: bool
    audio_dur_s: float
    pause_after_s: float
    start_s: float
    end_s: float
    manim_run_time_s: float
    html_keyframe: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_attrs(attr_str: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for pair in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([^,\]]+)", attr_str):
        attrs[pair[0].strip()] = pair[1].strip().strip('"').strip("'")
    return attrs


def parse_beat_script(script_template: str) -> list[dict[str, str]]:
    """Parse @beat[id=..., target=..., intent=...] annotated lecturer script."""
    matches = list(_BEAT_RE.finditer(script_template))
    if not matches:
        text = _strip_beat_markup(script_template)
        return [{"beat_id": "b1", "target": "board", "intent": "explain", "template": text}] if text else []

    beats: list[dict[str, str]] = []
    for idx, m in enumerate(matches):
        attrs = _parse_attrs(m.group(1))
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(script_template)
        body = _strip_beat_markup(script_template[start:end])
        if not body:
            continue
        beats.append(
            {
                "beat_id": attrs.get("id", f"b{idx + 1}"),
                "target": attrs.get("target", "board"),
                "intent": attrs.get("intent", "explain"),
                "template": body,
            }
        )
    return beats


def estimate_zh_duration_s(tts_text: str, chars_per_sec: float = 4.6) -> float:
    """Deterministic speech duration estimate for offline planning/tests without GPU TTS."""
    clean = re.sub(r"[\s，。；：、,.!?;:]", "", tts_text)
    if not clean:
        return 0.6
    # Count punctuation pauses softly
    pauses = len(re.findall(r"[，；：,]", tts_text)) * 0.14 + len(re.findall(r"[。！？.!?]", tts_text)) * 0.22
    return round(max(0.8, len(clean) / chars_per_sec + pauses), 3)


def bind_beat_timings(
    script_template: str,
    derived_d: dict[str, Any],
    regimes_r: dict[str, Any],
    delta_r_keys: list[str] | None = None,
    measured_durations: dict[str, float] | None = None,
    duration_fn: Callable[[str, str], float] | None = None,
    ordinary_gap_s: float = 0.25,
    flip_pause_s: float = 1.1,
) -> list[BeatSegment]:
    """Bind @beat slots to exact measured audio durations and synchronized pauses."""
    raw_beats = parse_beat_script(script_template)
    flip_targets = set(delta_r_keys or [])
    gap = min(0.30, max(0.20, float(ordinary_gap_s)))
    flip_p = min(1.40, max(0.80, float(flip_pause_s)))

    segments: list[BeatSegment] = []
    cursor = 0.0
    for idx, rb in enumerate(raw_beats):
        sub_txt = resolve_template(rb["template"], derived_d, regimes_r)
        tts_txt = tts_normalize(sub_txt)
        bid = rb["beat_id"]
        if measured_durations and bid in measured_durations:
            dur = float(measured_durations[bid])
        elif duration_fn is not None:
            dur = float(duration_fn(bid, tts_txt))
        else:
            dur = estimate_zh_duration_s(tts_txt)
        dur = round(max(0.4, dur), 3)

        is_flip = (rb["intent"] in ("flip", "counterexample", "highlight_flip")) or (rb["target"] in flip_targets)
        pause = flip_p if is_flip else (gap if idx < len(raw_beats) - 1 else 0.25)
        pause = round(pause, 3)

        start_s = round(cursor, 3)
        end_s = round(cursor + dur + pause, 3)
        cursor = end_s
        # Drive Manim animation cleanly inside spoken duration, reserving pause for hold
        run_time = round(max(0.4, min(dur * 0.72, 2.8)), 3)

        segments.append(
            BeatSegment(
                beat_id=bid,
                target=rb["target"],
                intent=rb["intent"],
                raw_template=rb["template"],
                subtitle_text=sub_txt,
                tts_text=tts_txt,
                is_qualitative_flip=is_flip,
                audio_dur_s=dur,
                pause_after_s=pause,
                start_s=start_s,
                end_s=end_s,
                manim_run_time_s=run_time,
                html_keyframe={
                    "beat_id": bid,
                    "target": rb["target"],
                    "start_s": start_s,
                    "active_end_s": round(start_s + dur, 3),
                    "hold_end_s": end_s,
                    "highlight": is_flip,
                },
            )
        )
    return segments
