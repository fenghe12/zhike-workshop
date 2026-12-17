"""16:9 Panoramic Studio Cyclorama Vidu-S3 Choreography & Multi-Speaker Generator.

Generates 16:9 widescreen (640x384 -> 1280x768 via NanoVSR 2x) full-motion lecturer videos
on a 100% blank studio cyclorama (actor-only kinematic prompts so zero background objects/doodles
are ever hallucinated by the video model) for seamless RVM matting into:
  - Mode A: Full-Canvas Electronic Whiteboard Fusion (whiteboard_fusion)
  - Mode B: Photorealistic Lecture-Hall Smart-Screen Stage (stage_screen_embedded)
  - Mode C: Dual-Stream Panoramic Lecturer + Courseware (dual_stream)
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


SPEAKER_PROFILES: Dict[str, Dict[str, str]] = {
    "teacher_a": {
        "id": "teacher_a",
        "label": "讲师 A（李行老师 · 女）",
        "pronoun": "She",
        "possessive": "her",
        "possessive_cap": "Her",
        "image_rel": "studio_v3/assets/teacher_a_1280x768.png",
        "subject_desc": (
            "The poised Chinese female university professor from the first frame, wearing a tailored dark emerald-green "
            "blazer over a crisp ivory blouse and charcoal tailored trousers, hair styled neatly back, empty-handed."
        ),
    },
    "teacher_b": {
        "id": "teacher_b",
        "label": "讲师 B（陈老师 · 男）",
        "pronoun": "He",
        "possessive": "his",
        "possessive_cap": "His",
        "image_rel": "studio_v3/assets/teacher_b_1280x768.png",
        "subject_desc": (
            "The poised Chinese male university lecturer from the first frame, wearing thin-rimmed glasses, a tailored "
            "deep navy blazer over a crisp light shirt and charcoal trousers, with neat short hair, empty-handed."
        ),
    },
    "teacher_a_fullbody": {
        "id": "teacher_a_fullbody",
        "label": "讲师 A 全身严谨教授（李行老师 · 女）",
        "possessive_cap": "Her",
        "image_rel": "studio_v3/assets/teacher_a_fullbody_1280x768.png",
        "voice_ref_rel": "studio_v3/assets/voices/FireRedTTS_prompt_1.wav",
        "voice_prompt": "You are a helpful assistant.<|endofprompt|>这还是香凝儿第一次听丁兰唱曲，她觉得很奇妙。",
        "image_hd_rel": "studio_v3/hd_proto/teacher_a_vertical_hd.jpg",
        "voice_label": "播音级温暖知性女声（真人零样本）",
        "subject_desc": (
            "The dignified, composed Chinese female university professor from the first frame, shown FULL-BODY from head to black leather dress shoes "
            "standing on the studio floor, wearing a tailored deep navy blazer over an ivory blouse and charcoal trousers, neat pulled-back dark hair, no glasses, empty-handed."
        ),
        "pronoun": "She",
        "possessive": "her",
    },
    "teacher_a_sweet_fullbody": {
        "id": "teacher_a_sweet_fullbody",
        "label": "讲师 A 全身甜美温柔女声（李行老师 · 女）",
        "possessive_cap": "Her",
        "image_rel": "studio_v3/assets/teacher_a_fullbody_1280x768.png",
        "image_hd_rel": "studio_v3/hd_proto/teacher_a_vertical_hd.jpg",
        "voice_ref_rel": "studio_v3/assets/voices/ref_sweet_gentle_female.wav",
        "voice_prompt": "You are a helpful assistant.<|endofprompt|>其实是和你聊天，才让我变得更厉害了呢。",
        "voice_label": "甜美温柔青年女声（真人零样本）",
        "subject_desc": (
            "The poised, warm Chinese female university professor from the first frame, shown FULL-BODY from head to black leather dress shoes "
            "standing on the studio floor, wearing a tailored deep navy blazer over an ivory blouse and charcoal trousers, neat pulled-back dark hair, no glasses, empty-handed."
        ),
        "pronoun": "She",
        "possessive": "her",
    },
    "teacher_b_fullbody": {
        "id": "teacher_b_fullbody",
        "label": "讲师 B 全身无镜严谨教授（陈老师 · 男）",
        "possessive_cap": "His",
        "image_rel": "studio_v3/assets/teacher_b_fullbody_noglasses_1280x768.png",
        "voice_ref_rel": "studio_v3/assets/voices/ref_male_cctv_broadcast.wav",
        "voice_prompt": "You are a helpful assistant.<|endofprompt|>吃燕窝就选燕之屋，本节目由二十六年专注高品质燕窝的燕之屋冠名播出。",
        "image_hd_rel": "studio_v3/hd_proto/teacher_b_vertical_hd.jpg",
        "voice_label": "央视级沉稳播音男声（真人零样本）",
        "subject_desc": (
            "The poised, dignified Chinese male broadcast anchor and keynote host from the first frame, with clean unobstructed bare skin across his nose bridge and cheeks and clear direct eyes, "
            "shown FULL-BODY from head to dark leather oxford shoes standing on the studio floor, wearing a tailored charcoal suit jacket, pale blue open-collar shirt, and charcoal trousers, neat short black hair, empty-handed."
        ),
        "pronoun": "He",
        "possessive": "his",
    },
}

STUDIO_SCENE_DESC = (
    "The completely blank, empty, seamless light warm-gray studio cyclorama background from the first frame, "
    "illuminated by soft even studio lighting. The entire left, center, and right background remains completely "
    "blank solid light-gray studio space with zero objects, zero drawings, and zero props."
)


def _format_vidu_chunk(
    *,
    profile: Dict[str, str],
    t0: float,
    t1: float,
    overview: str,
    expression: str,
    gaze: str,
    action: str,
    blink: bool,
) -> Dict[str, Any]:
    seg_dur = round(t1 - t0, 2)
    p_cap = profile["possessive_cap"]
    blink_clause = (
        f"{p_cap} eyes remain bright, clear, and naturally open, with one brief natural blink."
        if blink
        else f"{p_cap} eyes stay bright, alert, and naturally open without staring stiffly."
    )
    prompt = (
        "# Multimodal Input Description\nNone\n\n"
        "# Visual Style\nA crisp 16:9 broadcast studio solo presenter recording against a completely blank solid light-gray "
        "cyclorama background, with soft even studio lighting, natural skin texture, sharp blazer and hand contours, "
        "and fluid natural human body motion.\n\n"
        "# Static Description\n"
        f"<Subject1>: {profile['subject_desc']}\n"
        f"<Scene1>: {STUDIO_SCENE_DESC}\n\n"
        "# Retention Analysis\nNone\n\n"
        f"# Shot Overview\nIn <Scene1>, <Subject1> {overview}\n\n"
        "# Dynamic Description\n"
        f"At 0.0-{seg_dur:.1f} seconds, the camera stays completely locked in the initial 16:9 wide studio framing. "
        f"{expression} {gaze} {blink_clause} {action} "
        "Both hands remain completely empty with zero pens, sticks, or props, and all five fingers on each visible hand "
        "stay cleanly separated and anatomically natural. The solid light-gray studio wall on screen left and behind "
        "<Subject1> stays completely empty and blank throughout. "
        "While speaking, <Subject1>'s lips and jaw articulate clearly in exact rhythm with the spoken syllables.\n\n"
        "# Frame Overlays\nNo text, drawings, lines, sketches, icons, graphics, subtitles, or watermarks appear anywhere in the frame."
    )
    return {"time_range": [round(t0, 3), round(t1, 3)], "prompt": prompt}


def build_10s_motion_probe_segments(speaker_id: str = "teacher_a") -> List[Dict[str, Any]]:
    pf = SPEAKER_PROFILES[speaker_id]
    P, h = pf["pronoun"], pf["possessive"]
    specs = [
        (
            0.0, 3.0,
            "steps smoothly slightly leftward into an engaging stance and greets the audience.",
            f"{P} wears a warm, welcoming smile with relaxed cheeks.",
            f"{P} looks directly toward the camera.",
            f"Starting with both arms relaxed at {h} sides, <Subject1> takes a natural small lateral step toward screen left, shifting {h} hips and weight smoothly while briefly gesturing with an empty open right hand near waist height.",
            True,
        ),
        (
            3.0, 6.5,
            "turns toward screen left and points clearly leftward into open studio space.",
            f"{P} holds an engaged, clear explanatory expression.",
            f"<Subject1> turns {h} head, eyes, and shoulders 35 degrees toward screen left to look toward screen left.",
            f"<Subject1> raises {h} right arm smoothly to chest height and extends {h} empty pointing right hand clearly toward screen left into open space, while {h} left arm hangs naturally relaxed straight down at {h} left side.",
            False,
        ),
        (
            6.5, 10.0,
            "turns smoothly back to face the camera and lowers both arms back down to rest naturally at sides.",
            f"{P} smiles warmly and comfortably toward the camera.",
            f"<Subject1> turns {h} head and torso smoothly back to look directly at the camera.",
            f"<Subject1> lowers {h} right arm smoothly all the way back down so both arms hang naturally relaxed straight down along {h} sides below hip level, shifting half a step rightward into a balanced poised stance.",
            True,
        ),
    ]
    return [
        _format_vidu_chunk(profile=pf, t0=t0, t1=t1, overview=ov, expression=ex, gaze=gz, action=ac, blink=bl)
        for (t0, t1, ov, ex, gz, ac, bl) in specs
    ]


def build_15s_robot_demo_segments(speaker_id: str = "teacher_a") -> List[Dict[str, Any]]:
    """5-segment 15-second pure actor-kinematic choreography (zero background object nouns!)."""
    pf = SPEAKER_PROFILES[speaker_id]
    P, h = pf["pronoun"], pf["possessive"]
    specs = [
        (
            0.0, 3.0,
            "steps gently leftward into a lively teaching stance and greets the viewer.",
            f"{P} smiles warmly with lively academic energy.",
            f"{P} looks directly at the camera.",
            f"Starting with both arms relaxed down at {h} sides, <Subject1> takes a natural step slightly leftward and makes a brief welcoming open-palm right-hand gesture before relaxing {h} hand.",
            True,
        ),
        (
            3.0, 6.0,
            "turns toward screen left and points clearly leftward with an empty right hand.",
            f"{P} holds an attentive, enthusiastic expression.",
            f"<Subject1> turns {h} head, eyes, and shoulders 35 degrees toward screen left looking into the open space on screen left.",
            f"<Subject1> lifts {h} right arm smoothly to chest height and extends {h} empty right hand clearly toward screen left, while {h} left arm stays relaxed down at {h} side.",
            False,
        ),
        (
            6.0, 9.0,
            "turns gaze smoothly back toward the camera and lowers right arm completely down to rest at side.",
            f"{P} nods approvingly with a subtle warm smile.",
            f"<Subject1> turns {h} head and shoulders smoothly from screen left back toward the camera.",
            f"<Subject1> lowers {h} right arm all the way back down to hang naturally relaxed along {h} right side so both arms rest comfortably at {h} sides.",
            True,
        ),
        (
            9.0, 12.0,
            "steps slightly rightward and uses a balanced two-hand open-palm gesture.",
            f"{P} maintains a clear, focused explanatory expression.",
            f"{P} looks directly at the camera.",
            f"<Subject1> shifts half a step rightward and brings both empty open hands gently to lower-chest height shoulder-width apart.",
            False,
        ),
        (
            12.0, 15.0,
            "lowers both arms back down to rest relaxed at sides to conclude.",
            f"{P} smiles warmly toward the camera.",
            f"{P} looks steadily at the camera.",
            f"<Subject1> smoothly lowers both arms completely back down to hang naturally relaxed along {h} sides in a calm, poised standing posture.",
            True,
        ),
    ]
    return [
        _format_vidu_chunk(profile=pf, t0=t0, t1=t1, overview=ov, expression=ex, gaze=gz, action=ac, blink=bl)
        for (t0, t1, ov, ex, gz, ac, bl) in specs
    ]


def build_60s_master_lecture_segments(speaker_id: str = "teacher_a") -> List[Dict[str, Any]]:
    """20-segment x 3.0s full-60s pure actor-kinematic choreography synchronized to lesson-manifest.json.
    Zero external object nouns (no 'circle', 'arrow', 'robot', 'chart') so the cyclorama stays 100% spotless!
    """
    pf = SPEAKER_PROFILES[speaker_id]
    P, h = pf["pronoun"], pf["possessive"]

    cam_gaze = f"{P} looks directly and naturally toward the camera."
    left_gaze_strong = f"<Subject1> turns {h} head, eyes, and shoulders 35 degrees toward screen left to look toward screen left."
    left_gaze_mid = f"<Subject1> keeps {h} head and gaze angled 25 degrees toward screen left."
    return_gaze = f"<Subject1> turns {h} head and shoulders smoothly back from screen left to face the camera."

    specs: List[Tuple[float, float, str, str, str, str, bool]] = [
        # Seg 0 (0-3s): s0 greeting + step in
        (
            0.0, 3.0,
            "steps gently leftward into a poised stance and greets the audience.",
            f"{P} wears a bright, warm welcoming smile.",
            cam_gaze,
            f"Starting with both arms relaxed at {h} sides, <Subject1> takes a smooth natural lateral step slightly leftward across the studio floor while briefly lifting an empty open right palm to waist-chest height in greeting.",
            True,
        ),
        # Seg 1 (3-6s): s0 end -> rest arms completely at sides
        (
            3.0, 6.0,
            "stands poised and relaxes both arms completely down along sides.",
            f"{P} holds a friendly, approachable academic expression.",
            cam_gaze,
            f"<Subject1> lowers {h} right hand smoothly all the way down so both arms hang naturally relaxed straight down along {h} sides below hip level.",
            False,
        ),
        # Seg 2 (6-9s): s10 two-hand open palm gesture
        (
            6.0, 9.0,
            "presents two points using a balanced open two-hand gesture.",
            f"{P} holds an engaged, clear explanatory expression.",
            cam_gaze,
            f"<Subject1> lifts both empty open hands gently to waist-to-lower-chest height shoulder-width apart, keeping fingers relaxed and separated.",
            True,
        ),
        # Seg 3 (9-12s): s10 end -> step half-step right & lower both arms to sides
        (
            9.0, 12.0,
            "takes a gentle half-step rightward and lowers both arms back down to rest at sides.",
            f"{P} maintains a calm, attentive expression with a slight nod.",
            cam_gaze,
            f"<Subject1> shifts weight half a step rightward and smoothly lowers both arms completely back down to hang naturally relaxed at {h} sides.",
            False,
        ),
        # Seg 4 (12-15s): s12 -> turn left & point leftward
        (
            12.0, 15.0,
            "steps slightly left, turns toward screen left, and points clearly leftward.",
            f"{P} wears an inquisitive, engaging expression.",
            left_gaze_strong,
            f"<Subject1> takes a small step leftward, raises {h} right arm smoothly to chest height, and extends {h} empty pointing right hand clearly toward screen left into open space while {h} left arm hangs relaxed at {h} left side.",
            True,
        ),
        # Seg 5 (15-18s): s12 end -> turn back to camera & lower right arm to side
        (
            15.0, 18.0,
            "turns back toward the camera and lowers right arm smoothly down to side.",
            f"{P} smiles gently with encouraging curiosity.",
            return_gaze,
            f"<Subject1> lowers {h} right arm smoothly all the way back down so both arms rest naturally relaxed along {h} sides.",
            False,
        ),
        # Seg 6 (18-21s): s4 DEICTIC 1 ('请看左侧课件…') -> step left, turn 35 deg left, point clearly left!
        (
            18.0, 21.0,
            "steps leftward, turns 35 degrees toward screen left, and points clearly toward screen left.",
            f"{P} holds a clear, focused guiding expression.",
            left_gaze_strong,
            f"<Subject1> takes a clear natural lateral step toward screen left, raises {h} right arm to chest height, and extends {h} right forearm and empty pointing right hand distinctly toward screen left while {h} left arm stays relaxed down at {h} side.",
            True,
        ),
        # Seg 7 (21-24s): s4 second half -> gesture slightly across mid-left then lower arm smoothly down to side!
        (
            21.0, 24.0,
            "guides empty open right hand gently from left toward chest level and smoothly lowers right arm to side.",
            f"{P} maintains an attentive, clear expression.",
            left_gaze_mid,
            f"<Subject1> softens {h} open right palm slightly inward at chest height and then smoothly lowers {h} right arm all the way downward to rest naturally at {h} side by the end of the segment.",
            False,
        ),
        # Seg 8 (24-27s): s5 ('现在，预测结果出现了。6988。') -> arms resting completely at sides, warm expectant turn left
        (
            24.0, 27.0,
            "rests both arms naturally down at sides while turning head gently toward screen left.",
            f"{P} shows an expectant, pleased warm smile.",
            left_gaze_mid,
            f"<Subject1> stands comfortably empty-handed with both arms hanging naturally relaxed straight down along {h} sides, shifting weight subtly.",
            True,
        ),
        # Seg 9 (27-30s): s5/s6 -> brief open-palm gesture left then return to camera & lower hand
        (
            27.0, 30.0,
            "makes a brief open-palm gesture toward screen left and turns back to the camera.",
            f"{P} transitions from a pleased nod into an earnest explanatory expression.",
            return_gaze,
            f"<Subject1> makes one brief empty open-palm right-hand gesture toward screen left at waist-chest height, then lowers {h} right hand back down to {h} side.",
            False,
        ),
        # Seg 10 (30-33s): s6 -> serious focused two-hand comparison
        (
            30.0, 33.0,
            "uses a balanced open two-hand comparison gesture facing the camera.",
            f"{P} holds a serious, focused academic expression.",
            cam_gaze,
            f"<Subject1> raises both empty open palms symmetrically to waist-to-chest height shoulder-width apart, keeping all fingers clearly separated.",
            True,
        ),
        # Seg 11 (33-36s): s11 -> step half-step right & lower both arms completely to sides
        (
            33.0, 36.0,
            "steps gently rightward back to a balanced stance and lowers both arms completely to sides.",
            f"{P} softens into a calm, clear explanatory expression.",
            cam_gaze,
            f"<Subject1> takes a smooth small step rightward across the studio floor and lowers both arms all the way down so both arms hang naturally relaxed at {h} sides.",
            False,
        ),
        # Seg 12 (36-39s): s11 end -> natural rest at sides with subtle head nod
        (
            36.0, 39.0,
            "speaks with natural poised posture and both arms resting comfortably at sides.",
            f"{P} holds a composed, friendly expression with a gentle affirmative nod.",
            cam_gaze,
            f"<Subject1> keeps both arms hanging naturally relaxed straight down along {h} sides with subtle natural breathing and weight balance.",
            True,
        ),
        # Seg 13 (39-42s): s1 ('请使用 PyAsk 提问…') -> brief welcoming palm & lower
        (
            39.0, 42.0,
            "invites questions using a brief welcoming right-hand gesture.",
            f"{P} smiles warmly and encouragingly.",
            cam_gaze,
            f"<Subject1> briefly lifts an empty open right hand to waist height in a welcoming gesture while speaking clearly, then lowers {h} right hand back down to {h} side.",
            False,
        ),
        # Seg 14 (42-45s): s7 DEICTIC 2 ('把鼠标移到曲线上…') -> step left, turn 35 deg left, point clearly left!
        (
            42.0, 45.0,
            "steps leftward, turns 35 degrees toward screen left, and points clearly toward screen left.",
            f"{P} holds a lively, engaged expression.",
            left_gaze_strong,
            f"<Subject1> takes a clear lateral step toward screen left, raises {h} right arm smoothly to mid-chest height, and extends {h} right forearm and empty pointing right hand clearly toward screen left while {h} left arm hangs relaxed at {h} side.",
            True,
        ),
        # Seg 15 (45-48s): s7 second half -> keep looking left while smoothly lowering right arm all the way to side!
        (
            45.0, 48.0,
            "looks toward screen left while smoothly lowering right arm back down to rest at side.",
            f"{P} nods slightly with an attentive smile.",
            left_gaze_mid,
            f"<Subject1> smoothly lowers {h} right arm all the way back down to hang naturally relaxed along {h} right side so both arms rest comfortably at {h} sides.",
            False,
        ),
        # Seg 16 (48-51s): s8 -> turn back to camera, arms resting at sides
        (
            48.0, 51.0,
            "turns smoothly back to face the camera with arms resting naturally at sides.",
            f"{P} holds a clear, thoughtful expression.",
            return_gaze,
            f"<Subject1> stands naturally with both arms resting relaxed along {h} sides and shifts weight subtly into a centered stance.",
            True,
        ),
        # Seg 17 (51-54s): s8 -> two-hand narrowing gesture
        (
            51.0, 54.0,
            "brings both open palms gently to lower-chest height in a calm explanatory gesture.",
            f"{P} holds an expressive, clear academic look.",
            cam_gaze,
            f"<Subject1> brings both empty open palms gently to lower-chest height about 30 centimeters apart with relaxed separated fingers.",
            False,
        ),
        # Seg 18 (54-57s): s9 -> lower both arms completely to sides
        (
            54.0, 57.0,
            "lowers both arms completely to rest at sides and transitions into warm closing remarks.",
            f"{P} wears a warm, encouraging smile.",
            cam_gaze,
            f"<Subject1> shifts gently half a step into a relaxed closing stance while lowering both arms all the way down to hang naturally along {h} sides.",
            True,
        ),
        # Seg 19 (57-60s): s9 end -> poised warm finish with arms relaxed at sides
        (
            57.0, 60.0,
            "concludes warmly with relaxed natural posture.",
            f"{P} holds a friendly, confident smile.",
            cam_gaze,
            f"<Subject1> stands comfortably with both arms hanging naturally relaxed at {h} sides and finishes speaking with a gentle closing nod.",
            False,
        ),
    ]
    return [
        _format_vidu_chunk(profile=pf, t0=t0, t1=t1, overview=ov, expression=ex, gaze=gz, action=ac, blink=bl)
        for (t0, t1, ov, ex, gz, ac, bl) in specs
    ]


def ensure_wav_16k_mono(
    src_wav: Path,
    dst_wav: Path,
    *,
    start_sec: Optional[float] = None,
    duration_sec: Optional[float] = None,
    ffmpeg_bin: Optional[str] = None,
) -> Path:
    ff = ffmpeg_bin or os.environ.get("SMARTCOURSE_FFMPEG") or "ffmpeg"
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ff, "-nostdin", "-y", "-v", "error"]
    if start_sec is not None:
        cmd.extend(["-ss", f"{start_sec:.4f}"])
    cmd.extend(["-i", str(src_wav)])
    if duration_sec is not None:
        cmd.extend(["-af", "apad", "-t", f"{duration_sec:.4f}"])
    cmd.extend(["-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst_wav)])
    subprocess.run(cmd, check=True)
    return dst_wav


def resample_avatar_to_30fps(
    raw_video: Path,
    dst_video_30fps: Path,
    audio_wav: Path,
    duration_sec: float,
    *,
    ffmpeg_bin: Optional[str] = None,
) -> Path:
    ff = ffmpeg_bin or os.environ.get("SMARTCOURSE_FFMPEG") or "ffmpeg"
    dst_video_30fps.parent.mkdir(parents=True, exist_ok=True)
    total_frames = int(round(duration_sec * 30))
    cmd = [
        ff, "-nostdin", "-y", "-v", "error",
        "-i", str(raw_video),
        "-i", str(audio_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", "fps=30,scale=1280:768:flags=lanczos",
        "-frames:v", str(total_frames),
        "-shortest",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        str(dst_video_30fps),
    ]
    subprocess.run(cmd, check=True)
    return dst_video_30fps


def render_vidu_16x9_clip(
    *,
    runtime_root: Path,
    audio_16k_wav: Path,
    speaker_id: str,
    segments: List[Dict[str, Any]],
    job_dir: Path,
    out_30fps_mp4: Path,
    mux_audio_wav: Optional[Path] = None,
    duration_sec: float,
    seed: int = 42,
    override_ref_image: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run Vidu-S3-Avatar-Mini at 16:9 widescreen (640x384 -> 1280x768 NanoVSR 2x) with bf16 backbone cache."""
    from agents.s4_v2_avatar_agent import execute

    pf = SPEAKER_PROFILES[speaker_id]
    ref_img = Path(override_ref_image).resolve() if override_ref_image else (runtime_root / pf["image_rel"]).resolve()
    if not ref_img.is_file():
        raise FileNotFoundError(f"Missing 16:9 reference portrait: {ref_img}")

    if job_dir.exists():
        shutil.rmtree(job_dir)
    job_dir.mkdir(parents=True, exist_ok=True)

    models = runtime_root / "models/locraftapp/vidu-s3-avatar-mini-int4"
    binary = runtime_root / "work/locavatar-build-sm89/bin/vidu_generate"
    prompt_file = job_dir / "prompt.json"
    prompt_file.write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8")

    import torch

    torch_root = Path(torch.__file__).parent
    nv = torch_root.parent / "nvidia"
    ld_parts = [
        str(torch_root / "lib"),
        str(nv / "cudnn/lib"),
        str(nv / "cuda_nvrtc/lib"),
        str(nv / "nvjitlink/lib"),
        str(nv / "cuda_runtime/lib"),
        str(nv / "cublas/lib"),
        str(nv / "nccl/lib"),
        "/root/fh2/smartcourse/envs/manim/lib",
    ]
    if os.environ.get("LD_LIBRARY_PATH"):
        ld_parts.append(os.environ["LD_LIBRARY_PATH"])

    wcache = runtime_root / "cache/vidu-weight-cache-640x384"
    wcache.mkdir(parents=True, exist_ok=True)
    target = job_dir / "forward.mp4"
    nanovsr = models / "upscale_models/nanovsr_644k_x4.safetensors"

    cmd = [
        "env",
        "LD_LIBRARY_PATH=" + os.pathsep.join(ld_parts),
        "OMP_NUM_THREADS=8",
        "PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True",
        str(binary),
        "--model-root", str(models),
        "--image", str(ref_img),
        "--audio", str(audio_16k_wav.resolve()),
        "--prompt-file", str(prompt_file),
        "--duration", f"{duration_sec:.1f}",
        "--exact-duration",
        "--avatar-size", "640", "384",
        "--cache-backbone-bf16",
        "--seed", str(seed),
        "--cpu-threads", "8",
        "--benchmark",
        "--weight-cache", str(wcache),
        "--sage-attention", "all",
        "--nanovsr", str(nanovsr),
        "--upscale", "2",
        "--output", str(target),
    ]
    os.environ["CUDA_VISIBLE_DEVICES"] = "0"
    res = execute("Vidu-S3-Avatar-Mini", cmd, job_dir, target)
    resample_avatar_to_30fps(
        target,
        out_30fps_mp4,
        mux_audio_wav or audio_16k_wav,
        duration_sec,
    )
    res["video30fps"] = str(out_30fps_mp4)
    res["speakerId"] = speaker_id
    return res


def build_fullbody_stage_segments(
    speaker_id: str,
    total_duration_sec: float,
    point_windows: Optional[List[Tuple[float, float]]] = None,
) -> List[Dict[str, Any]]:
    """Build dynamic FULL-BODY head-to-shoes stage walking, turning, pointing, and arm-relaxation segments
    for ANY duration (15s..120s) and ANY academic course — zero object doodles, genuine lateral stage steps!
    """
    pf = SPEAKER_PROFILES[speaker_id]
    P = pf["pronoun"]
    poss = pf["possessive"]
    p_wins = point_windows or []
    dur = max(3.0, float(total_duration_sec))
    segs: List[Dict[str, Any]] = []
    t = 0.0
    step_idx = 0
    while t < dur - 0.15:
        t1 = min(dur, round(t + 3.0, 3))
        if dur - t1 < 1.2 and t1 < dur:
            t1 = dur
        mid = 0.5 * (t + t1)
        is_point = any(a <= mid <= b for a, b in p_wins)
        if is_point:
            ov = f"walks a clear step leftward on the floor, turns 38 degrees toward screen left, and points smoothly leftward."
            expr = f"{P} holds a composed, authoritative broadcast expression."
            gaze = f"<Subject1> turns {poss} head, eyes, and shoulders 38 degrees toward screen left to inspect screen left."
            act = (
                f"<Subject1> takes a clear natural walking step toward screen left with both shoes planted smoothly on the studio floor, "
                f"raises {poss} right arm to chest height, and extends {poss} empty pointing right index finger toward screen left while {poss} left arm hangs relaxed straight down."
            )
        elif step_idx % 4 == 0:
            ov = f"introduces the topic with a poised open-palm gesture while stepping gently on the studio floor."
            expr = f"{P} maintains a dignified, composed broadcast host demeanor with a faint warm smile."
            gaze = f"{P} looks directly and steadily toward the camera."
            act = (
                f"<Subject1> shifts weight smoothly onto {poss} left foot, briefly lifts {poss} empty right hand in a composed waist-height academic gesture, "
                f"and lets {poss} left arm hang naturally down at {poss} side."
            )
        elif step_idx % 4 == 1:
            ov = f"lowers both arms completely straight down at {poss} sides and shifts half a step rightward."
            expr = f"{P} holds a calm, authoritative keynote host expression."
            gaze = f"{P} looks steadily toward the camera with relaxed natural posture."
            act = (
                f"<Subject1> takes a gentle half step rightward on the floor while lowering BOTH arms all the way straight down to hang relaxed along {poss} thighs."
            )
        elif step_idx % 4 == 2:
            ov = f"gestures calmly with both empty open palms at waist height to explain structural relationships."
            expr = f"{P} wears an articulate, serious broadcast expression."
            gaze = f"{P} looks directly toward the camera."
            act = (
                f"<Subject1> takes a small steadying step leftward on the studio floor and brings both empty open palms softly to waist height about 30 centimeters apart with clean separated fingers."
            )
        else:
            ov = f"relaxes both arms fully down to {poss} sides in a poised full-body standing stance."
            expr = f"{P} holds a poised, reassuring broadcast expression."
            gaze = f"{P} looks calmly toward the camera."
            act = (
                f"<Subject1> smoothly lowers both arms completely down to rest straight along {poss} sides while standing balanced on both shoes on the blank studio floor."
            )
        segs.append(
            _format_vidu_chunk(
                profile=pf,
                t0=round(t, 3),
                t1=round(t1, 3),
                overview=ov,
                expression=expr,
                gaze=gaze,
                action=act,
                blink=(step_idx % 2 == 1),
            )
        )
        t = t1
        step_idx += 1
    return segs
