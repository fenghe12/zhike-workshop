"""Persistent deterministic capture and independent validation of decoded MP4s."""
from __future__ import annotations

import json
import math
import os
import subprocess
from fractions import Fraction
from pathlib import Path


class DynamicCaptureValidationError(RuntimeError):
    pass


def persistent_capture_env():
    env = dict(os.environ)
    runtime = Path(env['SMARTCOURSE_M3_RUNTIME']).resolve()
    for name in ('TMPDIR', 'TEMP', 'TMP', 'PLAYWRIGHT_BROWSERS_PATH', 'npm_config_cache'):
        value = Path(env[name]).resolve()
        if not value.is_relative_to(runtime) or not value.is_dir():
            raise RuntimeError(f'{name} must be an existing directory inside {runtime}')
    return env


def probe_video(path, include_frames=True):
    command = [os.environ['SMARTCOURSE_FFPROBE'], '-v', 'error', '-count_frames',
               '-show_streams', '-show_format']
    if include_frames:
        command.append('-show_frames')
    command += ['-of', 'json', str(path)]
    result = subprocess.run(command, env=persistent_capture_env(), check=True, capture_output=True, text=True)
    return json.loads(result.stdout)


def validate_dynamic_video(path, duration_sec=None, telemetry_json=None, min_motion_fraction=None):
    """Validate actual decoded frame count, timestamp spacing and optional full-frame pixel motion."""
    probe = probe_video(path)
    videos = [stream for stream in probe['streams'] if stream['codec_type'] == 'video']
    if len(videos) != 1:
        raise DynamicCaptureValidationError('Expected exactly one video stream')
    video = videos[0]
    frames = [frame for frame in probe['frames'] if frame['media_type'] == 'video']
    expected = round(float(duration_sec) * 30) if duration_sec is not None else int(video['nb_frames'])
    if (video['width'], video['height']) != (1920, 1080):
        raise DynamicCaptureValidationError('Dynamic track must be 1920x1080')
    if Fraction(video['r_frame_rate']) != 30 or Fraction(video['avg_frame_rate']) != 30:
        raise DynamicCaptureValidationError('Dynamic track must be CFR 30fps')
    if int(video['nb_frames']) != expected or len(frames) != expected or int(video['nb_read_frames']) != expected:
        raise DynamicCaptureValidationError(f'Frame count differs from {expected}')
    timestamps = [float(frame['best_effort_timestamp_time']) for frame in frames]
    max_deviation = max((abs(b - a - 1 / 30) for a, b in zip(timestamps, timestamps[1:])), default=0)
    if max_deviation >= .001 or abs(timestamps[0]) >= .001:
        raise DynamicCaptureValidationError(f'Nonuniform PTS: maximum interval error {max_deviation}')
    result = {'path': str(path), 'videoStream': video, 'format': probe['format'],
              'actualFrames': len(frames), 'expectedFrames': expected, 'droppedFrames': expected - len(frames),
              'maxPtsIntervalDeviationSec': max_deviation, 'pts': timestamps}
    if min_motion_fraction is not None:
        import cv2
        capture = cv2.VideoCapture(str(path))
        if not capture.isOpened():
            raise DynamicCaptureValidationError('Cannot independently decode MP4 for pixel validation')
        previous, mads = None, []
        try:
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                if previous is not None:
                    mads.append(sum(cv2.mean(cv2.absdiff(previous, frame))[:3]) / 3)
                previous = frame
        finally:
            capture.release()
        if len(mads) != expected - 1:
            raise DynamicCaptureValidationError('Independent pixel decoder did not read every frame')
        fraction = sum(value > 1 for value in mads) / len(mads)
        result['decodedMotion'] = {'mad': mads, 'fractionAbove1': fraction, 'intervals': len(mads)}
        if not any(value > 0 for value in mads):
            raise DynamicCaptureValidationError('Dynamic MP4 has no decoded pixel motion')
        if fraction < min_motion_fraction:
            raise DynamicCaptureValidationError(f'Decoded motion fraction {fraction:.6f} is below {min_motion_fraction}')
    if telemetry_json:
        telemetry = json.loads(Path(telemetry_json).read_text())
        if telemetry['status'] != 'CAPTURED' or telemetry['frameCount'] != expected:
            raise DynamicCaptureValidationError('Capture telemetry is incomplete')
        if len(telemetry['frames']) != expected or any(item['frame'] != i for i, item in enumerate(telemetry['frames'])):
            raise DynamicCaptureValidationError('Capture telemetry contains missing or reordered frames')
        mads = [item['mad'] for item in telemetry['frames'][1:]]
        if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in mads) or not any(value > 0 for value in mads):
            raise DynamicCaptureValidationError('Capture telemetry contains no valid pixel motion')
        if min_motion_fraction is not None and telemetry['motionFractionAbove1'] < min_motion_fraction:
            raise DynamicCaptureValidationError('Raw screenshot motion is below the required fraction')
        result['captureMotionFractionAbove1'] = telemetry['motionFractionAbove1']
    return result


def capture_dynamic_slide(url, duration_sec, cues, output_mp4, telemetry_json, min_motion_fraction=None):
    env = persistent_capture_env()
    output = Path(output_mp4)
    output.parent.mkdir(parents=True, exist_ok=True)
    cue_path = output.with_suffix('.cues.json')
    cue_path.write_text(json.dumps(cues, ensure_ascii=False, indent=2))
    recorder = Path(__file__).resolve().parents[1] / 'tools/deterministic_web_recorder/record_slide.mjs'
    command = [env['SMARTCOURSE_NODE'], str(recorder), '--url', str(url), '--duration-sec', str(duration_sec),
               '--fps', '30', '--cues-json', str(cue_path), '--output-mp4', str(output),
               '--telemetry-json', str(telemetry_json)]
    with output.with_suffix('.capture.log').open('w') as log:
        subprocess.run(command, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
    validation = validate_dynamic_video(output, duration_sec, telemetry_json,
                                        0 if min_motion_fraction is None else min_motion_fraction)
    output.with_suffix('.validation.json').write_text(json.dumps(validation, ensure_ascii=False, indent=2))
    return validation


def export_native_office_slide(pptx_path, page_id, duration_sec, output_mp4):
    from app.slide_track_manifest import office_exporter
    command = [office_exporter(), '--pptx', str(pptx_path), '--slide-number', str(page_id),
               '--duration-sec', str(duration_sec), '--fps', '30', '--width', '1920', '--height', '1080',
               '--output-mp4', str(output_mp4)]
    subprocess.run(command, env=persistent_capture_env(), check=True)
    return validate_dynamic_video(output_mp4, duration_sec)
