"""Real one-utterance Lite material and explicit composite native-page sources."""
from pathlib import Path
from fractions import Fraction
from datetime import datetime, timezone
import ast
import copy
import json
import os
import shutil
import sys
import subprocess
import wave

from .mooc_media import _stamp
from .mooc_manim import write_json

PROTOCOL = 'actual_task_owned_independent_quality_material_v1'


def _read(path):
    return json.loads(Path(path).read_text())


def _same(left, right):
    with Path(left).open('rb') as a, Path(right).open('rb') as b:
        while True:
            x, y = a.read(1048576), b.read(1048576)
            if x != y:
                return False
            if not x:
                return True


def _pcm(path):
    with wave.open(str(path)) as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype()) != (1, 2, 24000, 'NONE'):
            raise ValueError('Actual QC-avatar audio must be mono PCM16/24kHz.')
        return audio.readframes(audio.getnframes())


def _version_file(version, versions):
    if not isinstance(version, dict) or set(version) != {'path', 'bytes', 'modifiedNs'}:
        raise ValueError('An actual QC media role needs its complete path/bytes/ns version.')
    path = Path(version['path']).resolve()
    if versions.get(str(path)) != version or _stamp(path) != version:
        raise ValueError('A real QC-avatar source is missing or changed: ' + str(path))
    return path


def _probe(program, path, env):
    command = [str(program), '-v', 'error', '-select_streams', 'v:0', '-count_frames',
               '-show_entries', 'stream=width,height,avg_frame_rate,nb_read_frames,duration',
               '-of', 'json', str(path)]
    value = json.loads(subprocess.check_output(command, env=env))
    if len(value['streams']) != 1:
        raise ValueError('Actual native video has no unique video stream.')
    return value['streams'][0]


def _require_video(value, fps):
    if (value['width'], value['height']) != (512, 512) or Fraction(value['avg_frame_rate']) != fps or int(value['nb_read_frames']) <= 0:
        raise ValueError('Actual native/normalized geometry or frame rate differs.')


def _run(command, folder, label, env):
    argv = list(map(str, command))
    with (folder / (label + '.log')).open('wb') as log:
        process = subprocess.Popen(argv, stdout=log, stderr=log, env=env)
        record = {'actualArgv': argv, 'actualPid': process.pid, 'actualPpid': os.getpid(),
                  'actualStartedAt': datetime.now(timezone.utc).isoformat()}
        write_json(folder / (label + '.process.json'), record)
        code = process.wait()
    record['actualExitCode'] = code
    write_json(folder / (label + '.process.json'), record)
    if code:
        raise subprocess.CalledProcessError(code, argv)


def _actual_launcher_configuration(launcher, new_wave, raw_output, reference, folder, env, persistent):
    """Expand the real unchanged launcher setup without invoking its model command."""
    text = launcher.read_text()
    lines = text.splitlines()
    positions = [i for i, line in enumerate(lines) if line.strip().startswith('exec ')]
    if len(positions) != 1 or any(line.strip() for line in lines[positions[0] + 1:]):
        raise ValueError('The real native launcher has no unique final exec command.')
    command_expression = lines[positions[0]].strip()[5:]
    # This pre-call only evaluates the real setup/positional expansion and prints
    # the exact argv. The unchanged original launcher performs the actual call.
    lines[positions[0]] = ("printf '%s\\0' \"$TMPDIR\" \"$TMP\" \"$TEMP\" \"$XDG_CACHE_HOME\" \"$PYTHONPATH\" \"$PWD\"\n"
                         + "printf '%s\\0' " + command_expression)
    expansion = subprocess.run(['bash', '-s', '--', str(new_wave), str(raw_output), str(reference)],
                               input=('\n'.join(lines) + '\n').encode(), capture_output=True, env=env, check=True)
    fields = expansion.stdout.split(b'\0')
    if fields[-1] != b'' or len(fields) < 8:
        raise ValueError('Actual launcher setup did not return its exact argument fields.')
    values = [value.decode() for value in fields[:-1]]
    native_env = dict(zip(['TMPDIR', 'TMP', 'TEMP', 'XDG_CACHE_HOME', 'PYTHONPATH', 'PWD'], values[:6]))
    argv = values[6:]
    for key in ['TMPDIR', 'TMP', 'TEMP', 'XDG_CACHE_HOME']:
        value = Path(native_env[key]).resolve(strict=True)
        if not value.is_relative_to(persistent) or not value.is_dir():
            raise ValueError('The real native launcher selected a nonpersistent temporary/cache directory.')
    def option(name):
        if argv.count(name) != 1 or argv.index(name) + 1 >= len(argv):
            raise ValueError('Actual native launcher option is absent or duplicated: ' + name)
        return argv[argv.index(name) + 1]
    if (option('--model_type') != 'lite' or Path(option('--cond_image')).resolve() != reference
            or Path(option('--audio_path')).resolve() != new_wave or Path(option('--save_file')).resolve() != raw_output):
        raise ValueError('Expanded real native model/photo/driver/output roles differ.')
    config = Path(option('--config')).resolve(strict=True)
    weights = Path(option('--ckpt_dir')).resolve(strict=True)
    entry_files = [Path(value).resolve() for value in argv if value.endswith('.py') and Path(value).is_absolute()]
    if len(entry_files) != 1:
        raise ValueError('The real native entry source is not unique.')
    entry = entry_files[0]
    entry_ast = ast.parse(entry.read_text())
    modules = [node.args[0].value for node in ast.walk(entry_ast)
               if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
               and node.func.attr == 'run_module' and node.args and isinstance(node.args[0], ast.Constant)]
    if modules != ['flash_head.generate_video']:
        raise ValueError('The actual native entry does not execute the existing FlashHead generator.')
    search = [entry.parent, *[Path(v) for v in native_env['PYTHONPATH'].split(os.pathsep) if v]]
    inference_sources = [base / 'flash_head/generate_video.py' for base in search
                         if (base / 'flash_head/generate_video.py').is_file()]
    if not inference_sources:
        raise ValueError('The actual native generator source cannot be resolved from its real launcher path.')
    inference = inference_sources[0].resolve()
    if any(not value.is_relative_to(persistent) for value in [config, weights, entry, inference]):
        raise ValueError('The real native source/configuration leaves persistent storage.')
    source_text = inference.read_text()
    definitions = [node for node in ast.walk(ast.parse(source_text)) if isinstance(node, ast.Call)
                   and isinstance(node.func, ast.Attribute) and node.func.attr == 'add_argument'
                   and any(isinstance(arg, ast.Constant) and arg.value == '--use_face_crop' for arg in node.args)]
    if len(definitions) != 1:
        raise ValueError('The real executed source has no unique face-crop argument definition.')
    definition = definitions[0]
    keywords = {kw.arg: ast.literal_eval(kw.value) for kw in definition.keywords
                if kw.arg in {'action', 'default'}}
    if '--use_face_crop' in argv:
        if keywords.get('action') != 'store_true':
            raise ValueError('The actual face-crop flag uses an unsupported parser action.')
        face_crop = True
    elif 'default' in keywords and isinstance(keywords['default'], bool):
        face_crop = keywords['default']
    elif keywords.get('action') == 'store_true':
        face_crop = False
    else:
        raise ValueError('The actual missing face-crop flag has no verified boolean parser default.')
    record = {'actualLauncher': _stamp(launcher), 'actualEntry': _stamp(entry),
              'actualGeneratorSource': _stamp(inference), 'actualLiteralExpandedNativeArgv': argv,
              'actualNativeLauncherEnvironment': native_env, 'actualConfigFile': _stamp(config),
              'actualParsedConfiguration': {'weights': str(weights), 'faceCrop': face_crop},
              'actualFaceCropArgparseSource': {'source': str(inference), 'line': definition.lineno,
                  'text': ast.get_source_segment(source_text, definition), 'keywords': keywords,
                  'actualFlagProvided': '--use_face_crop' in argv,
                  'actualDerivation': 'Actual argparse store_true/explicit boolean default and real expanded argv'},
              'actualExpansionOnlyNoNativeModelInvoked': True}
    file = folder / 'actual-real-launcher-argv-and-configuration.json'
    write_json(file, record)
    return file, record, [launcher, entry, inference, config]


def _splice_native(original, short, audio, target, speech, folder, ffmpeg, ffprobe, env):
    """Use the actual old prefix/suffix and new native25fps clip; preserve PCM."""
    import cv2
    import numpy as np
    old_probe, new_probe = _probe(ffprobe, original, env), _probe(ffprobe, short, env)
    _require_video(old_probe, 25)
    _require_video(new_probe, 25)
    rate = speech['actualSourceSampleRate']
    start = round(Fraction(speech['actualOldStartSample'] * 25, rate))
    end = round(Fraction(speech['actualOldEndSample'] * 25, rate))
    old_count, short_count = int(old_probe['nb_read_frames']), int(new_probe['nb_read_frames'])
    total = round(Fraction(speech['actualAfterPageSamples'] * 25, rate))
    needed = total - start - (old_count - end)
    delta = needed - short_count
    if not (3 <= start < end < old_count) or needed < 3 or abs(delta) > 1:
        raise ValueError('Actual sentence/native boundaries cannot support the declared3-frame transitions and native quantization.')
    if target.exists():
        raise FileExistsError('Preserve an existing partial native composite.')
    old_cap, short_cap = cv2.VideoCapture(str(original)), cv2.VideoCapture(str(short))
    def frame(cap):
        ok, image = cap.read()
        if not ok or image.shape != (512, 512, 3):
            raise ValueError('A real512x512 source native frame is missing.')
        return image
    try:
        new_frames = [frame(short_cap) for _ in range(short_count)]
        if delta == 1:
            new_frames.append(new_frames[-1].copy())
        elif delta == -1:
            new_frames = new_frames[:-1]
        command = [str(ffmpeg), '-nostdin', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
                   '-s', '512x512', '-framerate', '25', '-i', 'pipe:0', '-i', str(audio),
                   '-map', '0:v:0', '-map', '1:a:0', '-frames:v', str(total), '-r', '25',
                   '-fps_mode', 'cfr', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18',
                   '-threads', '4', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k',
                   '-t', f'{total / 25:.9f}', '-movflags', '+faststart', str(target)]
        transitions, written = [], 0
        with (folder / 'actual-composite-native-encoder.log').open('wb') as log:
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=log, stderr=log, env=env)
            process_record = {'actualArgv': command, 'actualPid': process.pid, 'actualPpid': os.getpid()}
            write_json(folder / 'actual-composite-native-encoder.process.json', process_record)
            def output(image):
                nonlocal written
                process.stdin.write(np.ascontiguousarray(image).tobytes())
                written += 1
            try:
                for index in range(start):
                    image = frame(old_cap)
                    if index >= start - 3:
                        alpha = (index - (start - 3) + 1) / 4
                        image = cv2.addWeighted(image, 1 - alpha, new_frames[0], alpha, 0)
                        transitions.append({'outputFrame': written, 'kind': 'original_tail_to_new_initial_pose',
                                            'oldSourceFrame': index, 'newSourceFrame': 0, 'newWeight': alpha})
                    output(image)
                for index in range(start, end):
                    frame(old_cap)
                following = frame(old_cap)
                for index, image in enumerate(new_frames):
                    if index >= needed - 3:
                        alpha = (index - (needed - 3) + 1) / 4
                        image = cv2.addWeighted(image, 1 - alpha, following, alpha, 0)
                        transitions.append({'outputFrame': written, 'kind': 'new_tail_to_original_following_pose',
                                            'newSourceFrame': min(index, short_count - 1), 'oldSourceFrame': end,
                                            'oldWeight': alpha})
                    output(image)
                output(following)
                for index in range(end + 1, old_count):
                    output(frame(old_cap))
            finally:
                process.stdin.close()
                code = process.wait()
                process_record.update(actualExitCode=code, actualFramesWritten=written)
                write_json(folder / 'actual-composite-native-encoder.process.json', process_record)
            if code or written != total:
                raise ValueError('The actual native composite encoder failed or lost frames.')
    finally:
        old_cap.release()
        short_cap.release()
    actual = _probe(ffprobe, target, env)
    _require_video(actual, 25)
    if int(actual['nb_read_frames']) != total:
        raise ValueError('Actual composite native frame count differs from PCM-derived allocation.')
    return {'actualOriginalProbe': old_probe, 'actualNewProbe': new_probe, 'actualCompositeProbe': actual,
            'actualOriginalPrefixFrames': [0, start], 'actualOriginalSuffixFrames': [end, old_count],
            'actualNewClipFrames': [0, short_count], 'actualNewOutputFrames': [start, start + needed],
            'actualNativeOutputFrames': total, 'actualNewClipQuantizationFrameDelta': delta,
            'actualNativeFps': 25, 'actualTransitions': transitions,
            'actualTransitionPolicy': 'Exactly3 real25fps frames before each boundary blend the two recorded source poses; audio is not crossfaded; mixed frames are not claimed as new model-driven frames.',
            'actualPcmBoundaryRounding': {'oldStart': start / 25 - speech['actualOldStartSample'] / rate,
                                        'oldEnd': end / 25 - speech['actualOldEndSample'] / rate}}


def _boundary_material(normalized, speech, directory, ffmpeg, env):
    """Save actual225-pixel presenter-window frames using the real business scale."""
    from PIL import Image, ImageDraw
    rate = speech['actualSourceSampleRate']
    rows, contacts = [], []
    for key, sample in [('new-start', speech['actualNewStartSample']), ('original-following-start', speech['actualNewEndSample'])]:
        boundary = round(Fraction(sample * 30, rate))
        frames = []
        for relative in [-5, -3, -2, -1, 0, 1, 2, 3, 5]:
            index = boundary + relative
            if index < 0:
                raise ValueError('An actual boundary preview would precede the real page.')
            output = directory / (key + f'-{relative:+03d}-frame-{index:06d}-225.png')
            command = [ffmpeg, '-nostdin', '-v', 'error', '-i', normalized, '-vf',
                       f'select=eq(n\\,{index}),scale=225:225:flags=lanczos', '-frames:v', '1', output]
            _run(command, directory, key + f'-{relative:+03d}', env)
            if not output.is_file():
                raise ValueError('A real normalized boundary frame is missing.')
            frames.append({'actualNormalizedVideo': str(normalized), 'actualFrame': index,
                           'actualPageSeconds': index / 30, 'relativeFrame': relative,
                           'actual225PresenterWindowPng': str(output)})
        sheet = Image.new('RGB', (675, 795), 'white')
        draw = ImageDraw.Draw(sheet)
        for position, row in enumerate(frames):
            with Image.open(row['actual225PresenterWindowPng']) as image:
                if image.size != (225, 225):
                    raise ValueError('The real boundary presenter-window size differs.')
                x, y = position % 3 * 225, position // 3 * 265
                sheet.paste(image, (x, y))
                draw.text((x + 3, y + 231), f"n={row['actualFrame']} PTS={row['actualPageSeconds']:.6f}", fill='black')
        contact = directory / (key + '-actual-225-contact.png')
        sheet.save(contact)
        contacts.append(str(contact))
        rows.extend(frames)
    return {'actualFrames': rows, 'actual225BoundaryContacts': contacts,
            'actualScope': 'Only actual presenter window at original225x225 business scale; no fabricated complete course frame.',
            'actualIndependentPoseOrLipAcceptance': 'pending'}


def materialize_quality_avatar(runner, task, root, code, request, speech_record, progress=None, *, existing_native=None):
    """Generate one true short Lite driver, then compose real retained native ranges."""
    from .config import configured_persistent_storage_root
    from .mooc_actual_quality_materials import validate_quality_material_request, _validate_original_quality_native
    from agents.flashhead_agent import FlashHeadAvatarAgent
    root = Path(root).resolve()
    page = validate_quality_material_request(runner, task, root, request)
    if (code != request['language'] or speech_record['protocol'] != PROTOCOL
            or speech_record['actualCurrentTaskId'] != task['id']
            or speech_record['actualOperationId'] != request['actualOperationId']
            or speech_record['actualQualityRequest'] != request
            or speech_record['actualCurrentMaterialPage'] != page):
        raise ValueError('Actual QC avatar speech/task/operation/current page differs.')
    if request['actualAvatarProductionMode'] != 'single_native_segment_splice':
        raise ValueError('Whole-page native inference needs its own explicit Root authorization and mode.')
    persistent = configured_persistent_storage_root().resolve()
    if not root.is_relative_to(persistent):
        raise ValueError('Actual QC-avatar task is outside confirmed persistent storage.')
    versions = copy.deepcopy(speech_record['actualSourceFileVersions'])
    before = _version_file(speech_record['actualBeforePageWave'], versions)
    after = _version_file(speech_record['actualAfterPageWave'], versions)
    old_sentence = _version_file(speech_record['actualOldSentenceWave'], versions)
    new_sentence = _version_file(speech_record['actualNewSentenceWave'], versions)
    reference = _version_file(speech_record['actualReferenceImage'], versions)
    original_roles = _validate_original_quality_native(request, root.parent / task['baseTaskId'], code, page['page_id'])
    original = original_roles['actualOriginalNativeVideo']
    original_snapshot = original_roles['actualOriginalNativeAudioSnapshot']
    if not _same(original_snapshot, before):
        raise ValueError('The real old native input snapshot differs from the actual before page wave.')
    rate = speech_record['actualSourceSampleRate']
    old_pcm, new_pcm = _pcm(before), _pcm(after)
    first, last = speech_record['actualOldStartSample'], speech_record['actualOldEndSample']
    new_start, new_end = speech_record['actualNewStartSample'], speech_record['actualNewEndSample']
    if (rate != 24000 or new_start != first or old_pcm[first * 2:last * 2] != _pcm(old_sentence)
            or new_pcm != old_pcm[:first * 2] + _pcm(new_sentence) + old_pcm[last * 2:]
            or new_end - new_start != len(_pcm(new_sentence)) // 2
            or len(old_pcm) // 2 != speech_record['actualBeforePageSamples']
            or len(new_pcm) // 2 != speech_record['actualAfterPageSamples']):
        raise ValueError('The real QC page is not exact original PCM/new complete sentence/original PCM.')
    if (os.environ.get('SMARTCOURSE_AVATAR_ENGINE') != 'flashhead'
            or os.environ.get('SMARTCOURSE_FLASHHEAD_EXECUTION_MODE') != 'cpu-offload'
            or os.environ.get('SMARTCOURSE_REMOTE_MEDIA') == '1'
            or os.environ.get('SMARTCOURSE_VIDEO_FPS') != '30'):
        raise ValueError('Actual QC avatar must use the existing explicit Lite CPU-offload/30fps-normalization route.')
    launcher = Path(os.environ['SMARTCOURSE_FLASHHEAD_OFFLOAD_COMMAND']).resolve(strict=True)
    ffmpeg, ffprobe = (Path(os.environ[name]).resolve(strict=True) for name in ['SMARTCOURSE_FFMPEG', 'SMARTCOURSE_FFPROBE'])
    for program in [launcher, ffmpeg, ffprobe]:
        if not program.is_relative_to(persistent) or not program.is_file():
            raise ValueError('An actual QC native executable is outside persistent storage.')
        versions[str(program)] = _stamp(program)
    generation = _read(original_roles['actualOriginalNativeGenerationRecord'])
    original_config = Path(generation['originalNativeConfig']).resolve(strict=True)
    if str(original_config) not in versions or _stamp(original_config) != versions[str(original_config)]:
        raise ValueError('The original actual native configuration is not version-bound.')
    original_folder = root / 'runtime' / code / ('s4_qc-material-' + request['actualOperationId'] + '-page-' + str(page['page_id']).zfill(3))
    if existing_native is not None:
        if (existing_native['actualCurrentTaskId'] != task['id']
                or existing_native['actualOperationId'] != request['actualOperationId']
                or Path(existing_native['actualOriginalMaterialDirectory']).resolve() != original_folder):
            raise ValueError('The explicit existing-native continuation belongs to another exact task/operation/source.')
        for name, version in existing_native['actualSourceFileVersions'].items():
            if str(Path(name).resolve()) != name or _stamp(name) != version:
                raise ValueError('An explicitly selected actual native source changed.')
            if name in versions and versions[name] != version:
                raise ValueError('The existing native continuation conflicts with the exact speech source versions.')
            versions[name] = copy.deepcopy(version)
        folder = original_folder.with_name(original_folder.name + '-cpu-postprocess-attempt002')
    else:
        folder = original_folder
    result_file = folder / 'actual-qc-avatar-material.json'
    if result_file.exists():
        saved = _read(result_file)
        if (saved['actualQualityRequest'] != request or saved['actualNewNativeDriver'] != speech_record['actualNewSentenceWave']
                or saved.get('actualExistingNativeContinuation') != existing_native):
            raise ValueError('Existing actual QC-avatar material belongs to another immutable input/explicit continuation.')
        for name, version in saved['actualSourceFileVersions'].items():
            if _stamp(name) != version:
                raise ValueError('An existing actual QC-avatar source/output changed.')
        return saved
    if folder.exists():
        raise FileExistsError('Retain incomplete QC-avatar material; no implicit inference repetition or whole-page expansion.')
    folder.mkdir(parents=True)
    for name in ['tmp', 'cache', 'logs', 'boundaries']:
        (folder / name).mkdir()
    env = dict(os.environ)
    import inspect
    agent_source = Path(inspect.getfile(FlashHeadAvatarAgent)).resolve()
    versions[str(agent_source)] = _stamp(agent_source)
    env['PYTHONPATH'] = str(agent_source.parent.parent) + os.pathsep + os.environ.get('PYTHONPATH', '')
    env.update(TMPDIR=str(folder / 'tmp'), TMP=str(folder / 'tmp'), TEMP=str(folder / 'tmp'),
               XDG_CACHE_HOME=str(folder / 'cache'), CUDA_VISIBLE_DEVICES='')
    native_folder = original_folder if existing_native is not None else folder
    workspace = native_folder / 'new-native-workspace'
    raw_root = workspace / code / 's4_output/avatars/raw'
    short = raw_root / f'page_{page["page_id"]:03d}.mp4'
    completion_file = raw_root / (short.stem + '-actual-generation.json')
    new_snapshot = raw_root / (short.stem + '.audio.wav')
    new_input = raw_root.parent / (short.stem + '.input.json')
    short_normalization = raw_root.parent / (short.stem + '.normalization.json')
    execution_file = native_folder / 'actual-real-launcher-argv-and-configuration.json'
    input_file = native_folder / 'actual-native-call-input.json'
    agent_report = native_folder / 'actual-new-sentence-agent-return.json'
    expected = speech_record['actualExpectedAvatarConfiguration']
    if set(expected) != {'engine', 'modelType', 'precision', 'generationFps', 'frameSize', 'weights', 'faceCrop'}:
        raise ValueError('Actual expected original native configuration fields differ from the qualified protocol.')
    if existing_native is None:
        execution_file, execution, execution_sources = _actual_launcher_configuration(
            launcher, new_sentence, short, reference, folder, env, persistent)
        write_json(input_file, {'actualCurrentTaskId': task['id'], 'actualOperationId': request['actualOperationId'],
            'actualQualityRequest': request, 'actualNewSentence': _stamp(new_sentence), 'actualPhoto': _stamp(reference),
            'actualConfiguredLauncher': _stamp(launcher), 'actualOriginalNativeConfig': _stamp(original_config),
            'actualExpandedNativeExecution': _stamp(execution_file),
            'actualCpuStageEnvironment': {key: env[key] for key in ['TMPDIR', 'TMP', 'TEMP', 'XDG_CACHE_HOME', 'CUDA_VISIBLE_DEVICES']},
            'actualRequestedRetainedConfiguration': expected, 'actualOnlyNewSentenceNativeInferenceRequested': True})
        gpu_command = ['nvidia-smi', '-i', '0', '--query-compute-apps=pid,process_name,used_memory', '--format=csv,noheader']
        gpu = subprocess.run(gpu_command, capture_output=True, text=True, check=True)
        write_json(folder / 'actual-GPU0-before-new-sentence.json', {'actualArgv': gpu_command, 'actualOutput': gpu.stdout,
                   'actualNoProcessTerminated': True})
        if gpu.stdout.strip():
            raise RuntimeError('GPU0 has an actual compute process; preserve it and require explicit resource availability.')
        subset = folder / 'actual-new-sentence-timeline.json'
        sentence_seconds = len(_pcm(new_sentence)) / 2 / rate
        write_json(subset, {'pages': [{'page_id': page['page_id'], 'wav_path': str(new_sentence), 'duration': sentence_seconds,
                                     'script_text': request['actualSentenceEdits'][0]['text']}]})
        if progress:
            progress(0, 3, page['page_id'], '实际生成独立质量修订的一句Lite原始人物短片')
        agent_code = ('from agents.flashhead_agent import FlashHeadAvatarAgent; import json; from pathlib import Path; '
                      + 'value=FlashHeadAvatarAgent(' + repr(str(workspace)) + ',' + repr(str(reference)) + ').run('
                      + repr(code) + ',' + repr(str(subset)) + '); Path(' + repr(str(agent_report))
                      + ').write_text(json.dumps(value,ensure_ascii=False,indent=2))')
        _run([sys.executable, '-B', '-c', agent_code], folder, 'actual-new-sentence-agent', env)
    else:
        required = [short, completion_file, new_snapshot, new_input, short_normalization,
                    execution_file, input_file, agent_report, native_folder / 'page-native25-composite.mp4',
                    native_folder / 'actual-composite-native-encoder.process.json',
                    native_folder / 'actual-composite-normalization.log',
                    native_folder / 'actual-composite-normalization.process.json',
                    workspace / code / 's4_output/avatar_report.json']
        for source in required:
            if versions.get(str(source)) != _stamp(source):
                raise ValueError('The explicit completed native continuation lacks a required original actual file: ' + str(source))
        old_call = _read(input_file)
        if (old_call['actualCurrentTaskId'] != task['id'] or old_call['actualOperationId'] != request['actualOperationId']
                or old_call['actualQualityRequest'] != request or old_call['actualNewSentence'] != _stamp(new_sentence)
                or old_call['actualPhoto'] != _stamp(reference) or old_call['actualConfiguredLauncher'] != _stamp(launcher)
                or old_call['actualOriginalNativeConfig'] != _stamp(original_config)
                or old_call['actualExpandedNativeExecution'] != _stamp(execution_file)):
            raise ValueError('Original actual native invocation differs from this exact current sentence/photo/config/request.')
        old_error = (native_folder / 'actual-composite-normalization.log').read_text()
        old_process = _read(native_folder / 'actual-composite-normalization.process.json')
        if ('AttributeError' not in old_error or 'with_name' not in old_error
                or old_process['actualExitCode'] == 0):
            raise ValueError('The selected original failure is not this explicitly authorized Path-normalization failure.')
        execution = _read(execution_file)
        execution_sources = []
        for key in ['actualLauncher', 'actualEntry', 'actualGeneratorSource', 'actualConfigFile']:
            version = execution[key]
            if _stamp(version['path']) != version:
                raise ValueError('A recorded actual native configuration/source changed since the completed inference.')
            source = Path(version['path']).resolve()
            if str(source) in versions and versions[str(source)] != version:
                raise ValueError('The recorded existing native source conflicts with its selected version.')
            versions[str(source)] = version
            execution_sources.append(source)
        argv = execution['actualLiteralExpandedNativeArgv']
        for option, actual_path in [('--audio_path', new_sentence), ('--cond_image', reference), ('--save_file', short)]:
            if argv.count(option) != 1 or Path(argv[argv.index(option) + 1]).resolve() != actual_path:
                raise ValueError('The recorded actual completed native argv uses another driver/photo/output.')
        if progress:
            progress(0, 3, page['page_id'], '验证已产真实新句native并继续CPU处理，不再调用模型')
    if (Path(execution['actualConfigFile']['path']).resolve() != original_config
            or execution['actualLauncher'] != _stamp(launcher)):
        raise ValueError('Actual new native execution uses another original launcher/configuration.')
    for key in ['weights', 'faceCrop']:
        if expected[key] != execution['actualParsedConfiguration'][key]:
            raise ValueError('The actual completed new launcher/parser configuration differs: ' + key)
    for source in execution_sources:
        versions[str(source)] = _stamp(source)
    versions[str(execution_file)] = _stamp(execution_file)
    actual = _read(agent_report)
    if actual['success_pages'] != 1 or len(actual['pages']) != 1 or actual['pages'][0]['inferenceReused'] is not False:
        raise ValueError('The actual new utterance did not receive exactly one original fresh native inference.')
    generated_page = actual['pages'][0]
    if (generated_page['page_id'] != page['page_id'] or Path(generated_page['audio_path']).resolve() != new_sentence
            or Path(generated_page['reference_image']).resolve() != reference):
        raise ValueError('The completed actual agent return identifies another sentence/photo/page.')
    completion = _read(completion_file)
    if (completion.get('completed') is not True or completion['sameModel'] != 'FlashHead Lite'
            or completion['parameterDtype'] != 'bfloat16' or completion['nativeFps'] != 25
            or [completion['width'], completion['height']] != [512, 512]
            or Path(completion['actualOutput']).resolve() != short.resolve()
            or completion['outputBytes'] != short.stat().st_size or not _same(new_snapshot, new_sentence)):
        raise ValueError('Actual fresh native completion/model/audio/output binding is incomplete.')
    expected = speech_record['actualExpectedAvatarConfiguration']
    observed = {'engine': actual['engine'], 'modelType': 'Lite', 'precision': 'bf16',
                'generationFps': completion['nativeFps'], 'frameSize': [completion['width'], completion['height']]}
    for key, value in observed.items():
        if expected[key] != value:
            raise ValueError('Actual fresh native model/configuration differs: ' + key)
    composite = folder / 'page-native25-composite.mp4'
    splice = _splice_native(original, short, after, composite, speech_record, folder, ffmpeg, ffprobe, env)
    target_frames = round(Fraction(speech_record['actualAfterPageSamples'] * 30, rate))
    normalized = folder / 'page-normalized30.mp4'
    if progress:
        progress(1, 3, page['page_id'], '复用真实原始人物前后段并执行声明的三帧转场')
    # The real normalizer consumes the complete new page WAV; this is not a whole-page native driver.
    normalize_code = ('from pathlib import Path; from agents.flashhead_agent import FlashHeadAvatarAgent; '
                      + 'FlashHeadAvatarAgent.normalize_video(Path(' + repr(str(composite)) + '),Path('
                      + repr(str(after)) + '),Path(' + repr(str(normalized)) + '),'
                      + repr(target_frames / 30) + ')')
    _run([sys.executable, '-B', '-c', normalize_code], folder, 'actual-composite-normalization', env)
    normalized_probe = _probe(ffprobe, normalized, env)
    _require_video(normalized_probe, 30)
    if int(normalized_probe['nb_read_frames']) != target_frames:
        raise ValueError('Actual normalized composite differs from its actual page PCM-derived30fps allocation.')
    new_records = [completion_file, new_input, short_normalization, input_file, agent_report, execution_file, agent_source, *execution_sources]
    old_records = [original_roles[name] for name in ['actualOriginalNativeInputRecord', 'actualOriginalNormalizationRecord', 'actualOriginalNativeGenerationRecord']]
    source_records = list(dict.fromkeys(map(str, old_records + new_records)))
    total_old = speech_record['actualBeforePageSamples']
    total_new = speech_record['actualAfterPageSamples']
    segments = [
        {'role': 'original_prefix', 'actualTargetStartSample': 0, 'actualTargetEndSample': new_start,
         'actualSourceStartSample': 0, 'actualSourceEndSample': first, 'actualOriginalInputAudio': str(original_snapshot),
         'actualOriginalNativeVideo': str(original), 'actualGenerationSourceRecords': list(map(str, old_records)),
         'actualOriginalNativeFrameRange': splice['actualOriginalPrefixFrames'], 'actualOutputFrameRange': splice['actualOriginalPrefixFrames']},
        {'role': 'new_sentence', 'actualTargetStartSample': new_start, 'actualTargetEndSample': new_end,
         'actualSourceStartSample': 0, 'actualSourceEndSample': new_end - new_start, 'actualOriginalInputAudio': str(new_snapshot),
         'actualOriginalNativeVideo': str(short), 'actualGenerationSourceRecords': list(map(str, new_records)),
         'actualOriginalNativeFrameRange': splice['actualNewClipFrames'], 'actualOutputFrameRange': splice['actualNewOutputFrames']},
        {'role': 'original_suffix', 'actualTargetStartSample': new_end, 'actualTargetEndSample': total_new,
         'actualSourceStartSample': last, 'actualSourceEndSample': total_old, 'actualOriginalInputAudio': str(original_snapshot),
         'actualOriginalNativeVideo': str(original), 'actualGenerationSourceRecords': list(map(str, old_records)),
         'actualOriginalNativeFrameRange': splice['actualOriginalSuffixFrames'],
         'actualOutputFrameRange': [splice['actualNewOutputFrames'][1], splice['actualNativeOutputFrames']]}]
    cursor = 0
    for segment in segments:
        a, b = segment['actualTargetStartSample'], segment['actualTargetEndSample']
        x, y = segment['actualSourceStartSample'], segment['actualSourceEndSample']
        if a != cursor or b <= a or y - x != b - a or _pcm(segment['actualOriginalInputAudio'])[x * 2:y * 2] != new_pcm[a * 2:b * 2]:
            raise ValueError('The actual composite native PCM/source map has another sample sequence.')
        segment['actualNativeFrameRate'] = 25
        cursor = b
    if cursor != total_new:
        raise ValueError('The actual native segment map does not cover the complete new page PCM.')
    segment_file = folder / 'actual-executed-native-segment-map.json'
    write_json(segment_file, {'actualCurrentTaskId': task['id'], 'actualOperationId': request['actualOperationId'],
        'actualPcmSegments': segments, 'actualSplice': splice, 'actualNormalizedFrames': target_frames,
        'actualOriginalFullPageDriver': _stamp(original_snapshot), 'actualNewSentenceDriver': _stamp(new_snapshot),
        'actualNativeAudioDriveScope': 'qualified_composite_native_page', 'actualWholePageNewNativeInferenceClaimed': False})
    normalization_file = folder / 'actual-composite-normalization-and-config-record.json'
    write_json(normalization_file, {'actualCurrentTaskId': task['id'], 'actualOperationId': request['actualOperationId'],
        'actualNormalizedPageVideo': str(normalized), 'actualNormalizedPageAudio': str(after),
        'actualCompositeNative': str(composite), 'actualNormalizationFunction': 'FlashHeadAvatarAgent.normalize_video',
        'actualNormalizationInput': {'rawVideo': _stamp(composite), 'audio': _stamp(after), 'duration': target_frames / 30, 'fps': 30},
        'actualNormalizedProbe': normalized_probe, 'actualReferenceImage': str(reference),
        'actualRetainedRequestedConfiguration': copy.deepcopy(expected), 'actualNewCompletionObservedConfiguration': observed,
        'actualOriginalConfigSource': _stamp(original_config), 'actualNewNativeCallSource': _stamp(input_file),
        'actualNativeConfigurationIndependentSourceReview': 'pending_actual_Root_source_binding'})
    previews = _boundary_material(normalized, speech_record, folder / 'boundaries', ffmpeg, env)
    preview_file = folder / 'actual-boundary-presenter-window-materials.json'
    write_json(preview_file, previews)
    for name, version in versions.items():
        if _stamp(name) != version:
            raise ValueError('An actual QC-avatar source changed during production: ' + name)
    for path in folder.rglob('*'):
        if path.is_file() and path != result_file:
            versions[str(path.resolve())] = _stamp(path)
    def pointer(field):
        return {'record': str(normalization_file), 'fieldPath': [field]}
    binding = {'actualAvatarGenerationSourceRecords': source_records,
        'actualAvatarReferenceImage': pointer('actualReferenceImage'),
        'actualAvatarConfigurationFields': {
            'engine': {'record': str(workspace / code / 's4_output/avatar_report.json'), 'fieldPath': ['engine']},
            'modelType': {'record': str(completion_file), 'fieldPath': ['sameModel'],
                          'actualConfigurationDerivation': 'actual_completion_FlashHead_Lite_family'},
            'precision': {'record': str(completion_file), 'fieldPath': ['parameterDtype'],
                          'actualConfigurationDerivation': 'actual_completion_bfloat16_dtype'},
            'generationFps': {'record': str(completion_file), 'fieldPath': ['nativeFps']},
            'frameSize': {'record': str(completion_file), 'fieldPath': [],
                          'actualConfigurationDerivation': 'actual_completion_frame_dimensions',
                          'actualWidthFieldPath': ['width'], 'actualHeightFieldPath': ['height']},
            'weights': {'record': str(execution_file), 'fieldPath': ['actualLiteralExpandedNativeArgv'],
                        'actualDerivation': 'actual_native_command_option', 'actualOption': '--ckpt_dir'},
            'faceCrop': {'record': str(execution_file), 'fieldPath': ['actualParsedConfiguration', 'faceCrop']}},
        'actualAvatarAudioBinding': {'mode': 'qualified_composite_native_page',
            'normalizationOutput': pointer('actualNormalizedPageVideo'), 'normalizationAudio': pointer('actualNormalizedPageAudio'),
            'actualExecutedSegmentMap': str(segment_file), 'actualNativeSourceRecords': source_records,
            'actualPcmSegments': segments}}
    result = {'protocol': PROTOCOL, 'actualStatus': 'actual_qc_avatar_material_ready_pending_independent_review',
        'actualCurrentTaskId': task['id'], 'actualOperationId': request['actualOperationId'], 'language': code,
        'page': page['page_id'], 'sentenceId': speech_record['sentenceId'], 'actualQualityRequest': copy.deepcopy(request),
        'actualNormalizedPageVideo': _stamp(normalized), 'actualNormalizedPageAudio': _stamp(after),
        'actualNativeAudioDriveScope': 'qualified_composite_native_page', 'actualWholePageNativeAudioSnapshot': None,
        'actualOriginalNativeSegmentMap': str(segment_file), 'actualNativeSourceRecords': source_records,
        'actualNewNativeClip': _stamp(short), 'actualNewNativeDriver': _stamp(new_sentence),
        'actualActualNewNativeCalls': 1,
        'actualNewNativeCallsDuringThisInvocation': (0 if existing_native is not None else 1),
        'actualPreviouslyCompletedNativeCalls': (1 if existing_native is not None else 0),
        'actualExistingNativeContinuation': copy.deepcopy(existing_native),
        'actualCpuCompositeReexecutedFromVerifiedNative': existing_native is not None,
        'actualOriginalPcmAndFrameMappings': splice,
        'actualBoundaryPreviewFiles': previews, 'actualBoundaryPreviewRecord': _stamp(preview_file),
        'actualQualifiedComponentAvatarBinding': binding, 'actualSourceFileVersions': versions,
        'actualNoTaskOutputsSelectionFinalQAOrQ21Written': True}
    write_json(result_file, result)
    if progress:
        progress(3, 3, page['page_id'], '必要新句人物与真实原始前后段复合材料完成，独立审阅待处理')
    return result
