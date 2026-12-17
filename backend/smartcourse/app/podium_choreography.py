"""Continuous 30fps podium gesture/walking choreography, 3D-VAE 4k+1 chunking,
and 4-engine 14B prompt compilation (pure CPU, GPU-ready).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .avatar_layout import lecture_layout, stage_split
from .lesson_manifest import STATES

MAX_SHIFT_CM = 35.0
PODIUM_WIDTH_CM = 145.0
DEFAULT_FPS = 30
TRANSITION_SEC = 1.15
BREATH_HZ = 0.22
BREATH_AMP_CM = 0.25
STEP_FREQ_HZ = 1.65
STEP_BOB_CM = 1.15
MAX_VEL_CM_S = 75.0
MAX_ACC_CM_S2 = 260.0

ENGINES = (
    "Vidu-S3-Avatar-Mini",
    "LongCat-Video-Avatar-1.6",
    "OmniAvatar-14B",
    "InfiniteTalk",
)

STATE_DEFAULT_SHIFT_CM = {
    "Idle_Center": 0.0,
    "Point_Left_Slide": -12.0,
    "Emphasis_TwoHands": 0.0,
    "Step_Shift": 30.0,
}


def quintic_ease(tau: float) -> float:
    """Minimum-jerk 5th-order polynomial s(tau) = 10t^3 - 15t^4 + 6t^5."""
    t = max(0.0, min(1.0, float(tau)))
    return t * t * t * (10.0 + t * (-15.0 + 6.0 * t))


def _layout_boxes(layout: str, page_id: int = 1) -> Tuple[List[int], List[int], List[int]]:
    if layout == "stage_split":
        spec = stage_split(page_id)
        return (
            list(spec["slide_rect"]),
            [spec["x_px"], spec["y_px"], spec["width_px"], spec["height_px"]],
            list(spec["independent_caption_band"]),
        )
    spec = lecture_layout(page_id)
    return (
        [0, 0, spec["slide_content_width_px"], spec["slide_content_height_px"]],
        [spec["x_px"], spec["y_px"], spec["width_px"], spec["height_px"]],
        list(spec["independent_caption_band"]),
    )


def solve_pointing_kinematics(
    target_box: Sequence[float],
    layout: str = "stage_split",
    x_cm: float = 0.0,
    hand: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute anatomical hand, shoulder-to-target yaw/pitch and canvas vector."""
    slide_rect, avatar_rect, _ = _layout_boxes(layout)
    tx, ty, tw, th = [float(v) for v in target_box]
    cx, cy = tx + tw / 2.0, ty + th / 2.0
    sx0, sy0, sw, sh = slide_rect
    if not (sx0 - 1.0 <= cx <= sx0 + sw + 1.0 and sy0 - 1.0 <= cy <= sy0 + sh + 1.0):
        raise ValueError("指向目标中心超出课件可视区域")

    ax, ay, aw, ah = avatar_rect
    px_per_cm = aw / PODIUM_WIDTH_CM
    body_cx = ax + aw * 0.5 + x_cm * px_per_cm
    # Lecturer faces viewer on right pane -> anatomical right arm is on viewer-left (closest to slide)
    chosen_hand = hand if hand in ("left", "right") else "right"
    shoulder_offset = -0.14 * aw if chosen_hand == "right" else 0.14 * aw
    shoulder_x = body_cx + shoulder_offset
    shoulder_y = ay + ah * 0.30

    dx = cx - shoulder_x
    dy = cy - shoulder_y
    dist = math.hypot(dx, dy)
    # Elevation pitch: positive upward, negative downward (screen y increases downward)
    pitch_deg = round(math.degrees(math.atan2(-dy, max(1.0, abs(dx)))), 2)
    # Horizontal reach ratio across slide width (0 = near edge, 1 = far left edge)
    reach = round(max(0.15, min(1.0, abs(dx) / max(1.0, (ax + aw * 0.5) - sx0))), 3)
    # Yaw toward slide (-65 deg to -25 deg from camera axis)
    yaw_deg = round(-25.0 - 38.0 * reach, 2)

    return {
        "hand": chosen_hand,
        "viewerSide": "left" if chosen_hand == "right" else "right",
        "shoulderPx": [round(shoulder_x, 1), round(shoulder_y, 1)],
        "targetCenterPx": [round(cx, 1), round(cy, 1)],
        "targetBoxPx": [round(tx, 1), round(ty, 1), round(tw, 1), round(th, 1)],
        "vectorPx": [round(dx, 1), round(dy, 1)],
        "distancePx": round(dist, 1),
        "armPitchDeg": pitch_deg,
        "armYawDeg": yaw_deg,
        "reachIntensity": reach,
    }


def sanitize_segments(
    segments: Sequence[Dict[str, Any]],
    duration: float,
    pages: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Validate and normalize podium segments, enforcing shift limits and page-turn safety."""
    if not segments:
        return [
            {
                "start": 0.0,
                "end": round(float(duration), 6),
                "pageId": int(pages[0]["pageId"]) if pages else 1,
                "state": "Idle_Center",
                "expression": "warm_smile",
                "shiftCm": 0.0,
                "blink": True,
                "nod": False,
                "source": "default",
            }
        ]
    ordered = sorted((dict(s) for s in segments), key=lambda r: (float(r["start"]), float(r["end"])))
    step_sign = 1.0
    out: List[Dict[str, Any]] = []
    last_end = 0.0
    for seg in ordered:
        start = round(float(seg["start"]), 6)
        end = round(float(seg["end"]), 6)
        if not (math.isfinite(start) and math.isfinite(end)) or start < -1e-4 or end > duration + 1e-4 or start >= end:
            raise ValueError(f"讲台动作时间段非法: {start}..{end}")
        if start < last_end - 1e-3:
            raise ValueError(f"讲台动作时间段存在重叠: {start} < {last_end}")
        state = seg.get("state", "Idle_Center")
        if state not in STATES:
            raise ValueError(f"不支持的讲台动作状态: {state}")

        raw_shift = seg.get("shiftCm")
        if raw_shift is None:
            if state == "Step_Shift":
                shift = step_sign * STATE_DEFAULT_SHIFT_CM["Step_Shift"]
                step_sign *= -1.0
            else:
                shift = STATE_DEFAULT_SHIFT_CM[state]
        else:
            shift = float(raw_shift)
            if state == "Step_Shift" and abs(shift) < 5.0:
                shift = step_sign * STATE_DEFAULT_SHIFT_CM["Step_Shift"]
                step_sign *= -1.0
        shift = round(max(-MAX_SHIFT_CM, min(MAX_SHIFT_CM, shift)), 2)

        expr = seg.get("expression", "warm_smile")
        if expr not in ("warm_smile", "serious_focused", "neutral"):
            expr = "warm_smile"

        page_id = seg.get("pageId")
        if page_id is None and pages:
            mid = 0.5 * (start + end)
            match = next((p for p in pages if float(p["start"]) - 1e-4 <= mid <= float(p["end"]) + 1e-4), pages[0])
            page_id = int(match["pageId"])
        out.append(
            {
                **seg,
                "start": max(0.0, start),
                "end": min(round(float(duration), 6), end),
                "pageId": int(page_id or 1),
                "state": state,
                "expression": expr,
                "shiftCm": shift,
                "blink": bool(seg.get("blink", True)),
                "nod": bool(seg.get("nod", False)),
                "source": seg.get("source", "script"),
            }
        )
        last_end = end
    return out


def build_engine_prompt(segment: Dict[str, Any], engine: str, layout: str = "stage_split") -> Dict[str, str]:
    """Compile model-specific positive/negative motion prompts for the 4 14B engines."""
    state = segment["state"]
    expr = segment.get("expression", "warm_smile")
    shift = float(segment.get("shiftCm", 0.0))
    expr_desc = {
        "warm_smile": "clear continuous beaming warm smile with visibly lifted mouth corners and bright friendly eyes",
        "serious_focused": "solemn composed unsmiling serious academic expression, level horizontal lips, steady concentrated gaze",
        "neutral": "calm natural lecturer expression with subtle conversational micro-expressions and calm steady gaze",
    }[expr]

    if state == "Point_Left_Slide":
        kin = segment.get("kinematics")
        pitch = kin["armPitchDeg"] if kin else 5.0
        elev = "slightly upward" if pitch > 8 else "slightly downward" if pitch < -8 else "horizontally"
        action_desc = (
            f"turns shoulders slightly toward the left presentation screen and gestures {elev} "
            f"with an open natural right hand toward the left slide while keeping both hands comfortably separated with clear space between her hands, "
            f"then smoothly returns gaze to the audience"
        )
    elif state == "Emphasis_TwoHands":
        action_desc = (
            "uses natural balanced two-hand open-palm lecturing gestures at waist-to-chest height with both hands comfortably separated, "
            "keeping all five fingers relaxed, distinct, and anatomically accurate with clear open space between both palms"
        )
    elif state == "Step_Shift":
        side = "right" if shift >= 0 else "left"
        action_desc = (
            f"takes one calm measured half-step {abs(shift):.0f} cm to the {side} behind the classroom podium "
            f"with natural weight transfer, relaxed arms at sides or apart, and steady posture"
        )
    else:
        action_desc = (
            "stands naturally centered at the sunlit classroom podium with calm breathing, subtle head nods, "
            "steady open eyes with calm occasional blinks, and relaxed open lecturing posture keeping her left and right hands clearly separated apart near her sides"
        )

    framing = (
        "medium three-quarter standing shot beside a wooden classroom podium and green chalkboard, soft daylight"
        if layout == "stage_split"
        else "medium upper-body classroom lecturer shot with soft studio daylight"
    )
    positive = (
        f"A Chinese university lecturer in a dark green blazer and clean dark trousers in a {framing}; "
        f"{expr_desc}; {action_desc}. Pure uncropped classroom photography, fixed tripod camera, steady background."
    )
    negative = (
        "stiff frozen face, botox look, no blinking, deformed hands, extra fingers, fused fingers, "
        "warping chalkboard, background drift, teleporting limbs, sudden camera zoom"
    )
    # Engine-specific conditioning hints
    hints = {
        "LongCat-Video-Avatar-1.6": "mode=int8_dmd_opsd_mix4_8step, loraA=dmd, loraB=opsd, cross_chunk_stitch=true",
        "Vidu-S3-Avatar-Mini": "mode=int4_backbone_int8_refiner_sm89, sage_attention=all, nanovsr=2x, segment_prompt_sec=3.0",
        "LongCat-Video-Avatar-1.5": "mode=int8_dmd_8step, reference_skip_attention=true, cross_chunk_stitch=true",
        "InfiniteTalk": "mode=fp8_streaming, sparse_attention=true, audio_cfg=4.5, text_cfg=5.0",
        "OmniAvatar-14B": "mode=full_body_lora, audio_hierarchy=multi_scale, guidance_scale=5.0",
        "Wan2.2-S2V-14B": "mode=fp8_blockswap, s2v_anchor=first_last_latent",
    }
    return {
        "engine": engine,
        "positivePrompt": positive,
        "negativePrompt": negative,
        "conditioningHint": hints.get(engine, ""),
    }


def build_vae_chunks(
    duration: float,
    segments: Sequence[Dict[str, Any]],
    fps: int = DEFAULT_FPS,
    max_chunk_frames: int = 121,
    overlap_frames: int = 16,
) -> List[Dict[str, Any]]:
    """Partition lecture into 3D-VAE 4k+1 aligned chunks with anchor-keyframe bindings."""
    if (max_chunk_frames - 1) % 4 != 0:
        raise ValueError("max_chunk_frames must satisfy 4k+1")
    total_frames = max(5, round(duration * fps))
    chunks: List[Dict[str, Any]] = []
    stride = max_chunk_frames - overlap_frames
    start_f = 0
    idx = 0
    while start_f < total_frames:
        remaining = total_frames - start_f
        if remaining <= max_chunk_frames:
            # Pad count to 4k+1 >= remaining (or trim <= remaining if last)
            length = ((max(5, remaining) - 1 + 3) // 4) * 4 + 1
            if length > max_chunk_frames:
                length = max_chunk_frames
            end_f = min(total_frames, start_f + length)
        else:
            length = max_chunk_frames
            end_f = start_f + length
        t_mid = ((start_f + end_f) * 0.5) / fps
        seg = next(
            (s for s in segments if s["start"] - 1e-4 <= t_mid <= s["end"] + 1e-4),
            segments[-1],
        )
        chunks.append(
            {
                "chunkIndex": idx,
                "startFrame": start_f,
                "endFrameExclusive": end_f,
                "vaeFrameCount": length,
                "vaeAligned": (length - 1) % 4 == 0,
                "overlapFrames": overlap_frames if idx > 0 else 0,
                "startSec": round(start_f / fps, 4),
                "endSec": round(end_f / fps, 4),
                "anchorState": seg["state"],
                "anchorKeyframe": f"anchors/{seg['state']}.png",
                "targetShiftCm": seg["shiftCm"],
                "expression": seg["expression"],
                "referenceSkipAnchor": "visuals/lecturer.png",
            }
        )
        if end_f >= total_frames:
            break
        start_f += stride
        idx += 1
    return chunks


def compile_choreography(
    manifest: Dict[str, Any],
    layout: str = "stage_split",
    fps: int = DEFAULT_FPS,
    include_frame_track: bool = True,
) -> Dict[str, Any]:
    """Compile manifest avatarStates into a smooth 30fps podium kinematics & chunk plan."""
    duration = float(manifest["duration"])
    pages = manifest.get("pages") or [{"pageId": 1, "start": 0.0, "end": duration}]
    page_starts = sorted({round(float(p["start"]), 4) for p in pages if float(p["start"]) > 0.0})
    segments = sanitize_segments(manifest.get("avatarStates") or [], duration, pages)

    slide_rect, avatar_rect, caption_rect = _layout_boxes(layout)
    # Enrich Point_Left_Slide segments with exact kinematics + engine prompts
    enriched_segments: List[Dict[str, Any]] = []
    for seg in segments:
        item = dict(seg)
        if item["state"] == "Point_Left_Slide":
            tbox = (item.get("target") or {}).get("box") or slide_rect
            item["kinematics"] = solve_pointing_kinematics(
                tbox, layout=layout, x_cm=float(item["shiftCm"]), hand=item.get("hand")
            )
        item["enginePrompts"] = {
            eng: build_engine_prompt(item, eng, layout=layout) for eng in ENGINES
        }
        enriched_segments.append(item)

    total_frames = max(1, round(duration * fps))
    x_track = [0.0] * total_frames
    y_bob = [0.0] * total_frames
    gaze_x = [0.0] * total_frames
    gaze_y = [0.0] * total_frames
    lean_deg = [0.0] * total_frames
    state_track = ["Idle_Center"] * total_frames

    # Build piecewise target anchors with page-turn neutral resets and smooth minimum-jerk transitions
    # Evaluate segment target at each frame, then smooth step changes using exact quintic transition windows
    raw_target_x = [0.0] * total_frames
    raw_gaze_x = [0.0] * total_frames
    raw_gaze_y = [0.0] * total_frames
    raw_lean = [0.0] * total_frames

    seg_idx = 0
    for f in range(total_frames):
        t = f / fps
        while seg_idx + 1 < len(enriched_segments) and t >= enriched_segments[seg_idx]["end"] - 1e-6:
            seg_idx += 1
        seg = enriched_segments[seg_idx]
        state_track[f] = seg["state"]
        # Return gently to neutral 0cm right around page transitions (within 0.45s before turn)
        near_turn = any(0.0 < (pt - t) <= 0.45 for pt in page_starts)
        raw_target_x[f] = 0.0 if near_turn else float(seg["shiftCm"])
        if seg["state"] == "Point_Left_Slide":
            raw_gaze_x[f] = -0.65
            kin = seg.get("kinematics") or {}
            raw_gaze_y[f] = max(-0.4, min(0.4, float(kin.get("armPitchDeg", 0.0)) / 45.0))
            raw_lean[f] = -2.2
        elif seg["state"] == "Emphasis_TwoHands":
            raw_gaze_x[f] = 0.0
            raw_gaze_y[f] = 0.0
            raw_lean[f] = 0.4
        else:
            raw_gaze_x[f] = 0.0
            raw_gaze_y[f] = 0.0
            raw_lean[f] = 0.0

    # Apply exact quintic minimum-jerk transitions across target plateaus, ignoring sub-0.45s
    # boundary slivers left by interval splits so velocity & acceleration stay strictly physical.
    base_trans_frames = max(8, round(TRANSITION_SEC * fps))
    min_plateau_frames = max(6, round(0.45 * fps))

    def _suppress_micro_slivers(raw: List[float]) -> List[float]:
        n = len(raw)
        cleaned = list(raw)
        i = 0
        while i < n:
            j = i + 1
            while j < n and abs(cleaned[j] - cleaned[i]) <= 1e-4:
                j += 1
            if (j - i) < min_plateau_frames and i > 0 and j < n:
                # Replace tiny unphysical sliver with neighbor target so lecturer never whipsaws
                fill = cleaned[j]
                for k in range(i, j):
                    cleaned[k] = fill
            i = j
        return cleaned

    def smooth_piecewise(raw: List[float], scale_by_distance: bool = False) -> List[float]:
        raw = _suppress_micro_slivers(raw)
        n = len(raw)
        out = [raw[0]] * n
        cur_val = raw[0]
        i = 0
        while i < n:
            if abs(raw[i] - cur_val) > 1e-4:
                target_val = raw[i]
                j = i
                while j < n and abs(raw[j] - target_val) <= 1e-4:
                    j += 1
                start_val = out[i - 1] if i > 0 else cur_val
                delta = abs(target_val - start_val)
                want_frames = base_trans_frames
                if scale_by_distance:
                    # Keep peak velocity <= ~56 cm/s (1.875 * delta / T) and peak accel <= ~185 cm/s^2
                    min_sec = max(TRANSITION_SEC, delta / 30.0)
                    want_frames = max(base_trans_frames, round(min_sec * fps))
                span = min(want_frames, max(2, j - i))
                for k in range(span):
                    out[i + k] = start_val + (target_val - start_val) * quintic_ease((k + 1) / span)
                for k in range(i + span, j):
                    out[k] = target_val
                cur_val = target_val
                i = j
            else:
                out[i] = cur_val
                i += 1
        return out

    x_track = smooth_piecewise(raw_target_x, scale_by_distance=True)
    gaze_x = smooth_piecewise(raw_gaze_x)
    gaze_y = smooth_piecewise(raw_gaze_y)
    lean_deg = smooth_piecewise(raw_lean)

    # Compute velocities, accelerations, gait vertical micro-bob and natural standing breathing
    max_vel = 0.0
    max_acc = 0.0
    prev_v = 0.0
    for f in range(total_frames):
        t = f / fps
        v = (x_track[f] - x_track[f - 1]) * fps if f > 0 else 0.0
        a = (v - prev_v) * fps if f > 1 else 0.0
        prev_v = v
        max_vel = max(max_vel, abs(v))
        max_acc = max(max_acc, abs(a))
        move_factor = min(1.0, abs(v) / 25.0)
        gait_bob = -abs(math.sin(math.pi * STEP_FREQ_HZ * t)) * STEP_BOB_CM * move_factor
        breath = math.sin(2.0 * math.pi * BREATH_HZ * t) * BREATH_AMP_CM
        y_bob[f] = round(gait_bob + breath, 4)

    chunks = build_vae_chunks(duration, enriched_segments, fps=fps)

    # Check zero-overlap layout invariant across the 3 zones
    def _intersect(a: Sequence[int], b: Sequence[int]) -> int:
        x1 = max(a[0], b[0])
        y1 = max(a[1], b[1])
        x2 = min(a[0] + a[2], b[0] + b[2])
        y2 = min(a[1] + a[3], b[1] + b[3])
        return max(0, x2 - x1) * max(0, y2 - y1)

    overlap_px = (
        _intersect(slide_rect, avatar_rect)
        + _intersect(slide_rect, caption_rect)
        + _intersect(avatar_rect, caption_rect)
    )

    result: Dict[str, Any] = {
        "schemaVersion": 1,
        "layout": layout,
        "fps": fps,
        "durationSec": round(duration, 4),
        "totalFrames": total_frames,
        "zones": {
            "slideRect": slide_rect,
            "avatarRect": avatar_rect,
            "captionRect": caption_rect,
            "overlapPixels": overlap_px,
        },
        "bounds": {
            "maxShiftCm": MAX_SHIFT_CM,
            "observedMaxShiftCm": round(max(abs(v) for v in x_track), 3),
            "maxVelocityCmS": round(max_vel, 3),
            "maxAccelerationCmS2": round(max_acc, 3),
            "withinEnvelope": (
                max(abs(v) for v in x_track) <= MAX_SHIFT_CM + 1e-6
                and max_vel <= MAX_VEL_CM_S
                and max_acc <= MAX_ACC_CM_S2
                and overlap_px == 0
            ),
        },
        "segments": enriched_segments,
        "vaeChunks": chunks,
        "vaeAllAligned": all(c["vaeAligned"] for c in chunks),
    }
    if include_frame_track:
        result["frames"] = [
            {
                "f": f,
                "t": round(f / fps, 4),
                "state": state_track[f],
                "xCm": round(x_track[f], 3),
                "yBobCm": y_bob[f],
                "leanDeg": round(lean_deg[f], 3),
                "gaze": [round(gaze_x[f], 3), round(gaze_y[f], 3)],
            }
            for f in range(total_frames)
        ]
    return result


def build_vidu_prompt_segments(
    prompt_text: str,
    duration_sec: float,
    *,
    shot_overview: str = "In <Scene1>, <Subject1> delivers a clear university lecture with steady open eyes and poised posture.",
    expr_desc: str = "She holds a calm, attentive academic expression with relaxed cheeks and brows.",
    dynamic_action: Optional[str] = None,
    return_action: Optional[str] = None,
    chunk_sec: float = 3.0,
    blink_every_other: bool = True,
) -> List[Dict[str, Any]]:
    """Build Vidu-S3 structured 3-second segment prompts with natural ~12-18/min blink cadence."""
    total = max(1.0, float(duration_sec))
    out: List[Dict[str, Any]] = []
    t = 0.0
    seg_idx = 0
    base_action = dynamic_action or prompt_text
    while t < total - 1e-6:
        t1 = min(total, round(t + chunk_sec, 3))
        seg_dur = round(t1 - t, 2)
        action = return_action if (return_action and seg_idx > 0 and t1 >= total - 1e-6) else base_action
        if blink_every_other and seg_idx % 2 == 0:
            eye_line = "Her eyes stay bright, wide open, and steadily focused on the camera, with at most one brief natural blink."
        else:
            eye_line = "Her eyes stay bright, wide open, alert, and steadily focused on the camera throughout the segment."
        full_prompt = (
            "# Multimodal Input Description\nNone\n\n"
            "# Visual Style\nA photorealistic medium three-quarter classroom lecture recording illuminated by soft, even natural daylight from the left window, keeping the lecturer crisp and skin texture realistic.\n\n"
            "# Static Description\n"
            "<Subject1>: The Chinese university lecturer from the first frame, wearing a dark green blazer over an ivory blouse and dark trousers, hair tied neatly back.\n"
            "<Scene1>: The exact sunlit university classroom from the first frame, with the green chalkboard behind her, tall bright windows on screen left, and a wooden classroom podium on screen right. The room, podium, and lighting stay completely locked in place.\n\n"
            "# Retention Analysis\nNone\n\n"
            f"# Shot Overview\n{shot_overview}\n\n"
            "# Dynamic Description\n"
            f"At 0.0-{seg_dur:.1f} seconds, the camera stays locked in the initial medium three-quarter standing framing with zero zoom or pan. "
            f"{expr_desc} {eye_line} {action} "
            "All five fingers on each hand remain clearly separated, relaxed, and anatomically accurate, with clear open space maintained between her left and right hands. "
            "While speaking, <Subject1>'s mouth opens naturally, narrows, and closes in precise rhythm with speech without freezing.\n\n"
            "# Frame Overlays\nNo subtitles, watermarks, graphics, or other overlays are visible in the frame."
        )
        out.append({"time_range": [round(t, 3), t1], "prompt": full_prompt})
        t = t1
        seg_idx += 1
    return out
