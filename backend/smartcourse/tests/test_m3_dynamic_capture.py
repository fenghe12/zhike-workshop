"""M3 acceptance tests: real remote browser, encoded MP4s and existing L01 media."""
import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches

from app.dynamic_slide_capture import capture_dynamic_slide, persistent_capture_env, validate_dynamic_video
from app.slide_track_manifest import DynamicExportUnavailableError, build_slide_track_manifest, detect_pptx_dynamic_elements
from tools.deterministic_web_recorder.range_http import RangeRequestHandler

R = Path(os.environ['SMARTCOURSE_M3_RUNTIME'])
A = R / 'artifacts'
TOOLS = Path(__file__).resolve().parents[1] / 'tools/deterministic_web_recorder'
CUES = [{'timeSec': 4.333, 'cueId': 'robot_jump_1', 'payload': {'word': '起跳'}},
        {'timeSec': 9.667, 'cueId': 'robot_jump_2', 'payload': {'word': '再次起跳'}}]


def measurement(test_id, **values):
    destination = R / 'results'
    destination.mkdir(exist_ok=True)
    (destination / f'{test_id}.json').write_text(json.dumps(values, ensure_ascii=False, indent=2))


def run(command, log_name):
    with (A / log_name).open('w') as log:
        subprocess.run([str(value) for value in command], env=persistent_capture_env(), check=True,
                       stdout=log, stderr=subprocess.STDOUT)


def actual_frame(path, number):
    video = cv2.VideoCapture(str(path))
    try:
        video.set(cv2.CAP_PROP_POS_FRAMES, number)
        ok, frame = video.read()
        assert ok, f'Unable to decode frame {number} from {path}'
        return frame
    finally:
        video.release()


@pytest.fixture(scope='session')
def assets():
    A.mkdir(parents=True, exist_ok=True)
    return json.loads((R / 'input-assets.json').read_text())


@pytest.fixture(scope='session')
def demo_url():
    A.mkdir(parents=True, exist_ok=True)
    public = A / 'web'
    (public / 'fonts').mkdir(parents=True, exist_ok=True)
    shutil.copy2(TOOLS / 'demo_slides/robot_hop_demo.html', public / 'robot_hop_demo.html')
    shutil.copy2(R / 'fonts/cjk.otf', public / 'fonts/cjk.otf')
    handler = functools.partial(RangeRequestHandler, directory=str(public))
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/robot_hop_demo.html'
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture(scope='session')
def robot(demo_url):
    output = A / 'robot_15s.mp4'
    validation = capture_dynamic_slide(demo_url, 15, CUES, output, A / 'robot_15s.telemetry.json')
    return output, validation


def test_T4_01_robot_recording(robot):
    path, _ = robot
    validation = validate_dynamic_video(path, 15, A / 'robot_15s.telemetry.json', min_motion_fraction=.85)
    measurement('T4-01', **validation)
    assert validation['actualFrames'] == 450
    assert validation['maxPtsIntervalDeviationSec'] < .001


def test_T4_02_word_cue_pixel_onsets(robot, demo_url):
    path, initial_validation = robot
    baseline=A/'robot_no_cues_10s.mp4'
    capture_dynamic_slide(demo_url,10,[],baseline,A/'robot_no_cues_10s.telemetry.json')
    records = []
    # The trajectory status ROI changes color in the very frame receiving the cue.
    # Both pulses use separate colors, allowing detection of the second onset independently.
    for target, channel in [(130, 1), (290, 2)]:
        samples = []
        for number in range(target - 2, target + 3):
            frame = actual_frame(path, number)
            roi = frame[286:338, 1472:1794]
            samples.append((number, roi))
        before = samples[0][1]
        deltas = [{'frame': number, 'mad': float(cv2.absdiff(before, roi).mean())} for number, roi in samples]
        # Text and the cue indicator must change, while the ROI remains unchanged beforehand.
        starts = [item['frame'] for item in deltas if item['mad'] > 1.0]
        onset = min(starts) if starts else None
        robot_deltas=[]
        for number in range(target-2,target+3):
            actual=actual_frame(path,number)[340:965,112:1048]
            nominal=actual_frame(baseline,number)[340:965,112:1048]
            robot_deltas.append({'frame':number,'mad':float(cv2.absdiff(actual,nominal).mean())})
        noise=max(row['mad'] for row in robot_deltas if row['frame']<target)
        robot_starts=[row['frame'] for row in robot_deltas if row['frame']>=target and row['mad']>noise+.1]
        robot_onset=min(robot_starts) if robot_starts else None
        records.append({'cue': f'robot_jump_{channel}', 'targetFrame': target, 'detectedFrame': onset,
                        'requestedTimeSec':CUES[channel-1]['timeSec'],
                        'decodedOnsetPtsSec':initial_validation['pts'][onset] if onset is not None else None,
                        'wordTimeErrorMs':abs(initial_validation['pts'][onset]-CUES[channel-1]['timeSec'])*1000 if onset is not None else None,
                        'frameError': abs(onset-target) if onset is not None else None,
                        'onsetErrorMs': abs(onset-target)*1000/30 if onset is not None else None,
                        'roi': [1472,286,322,52], 'pixelComparisons': deltas,
                        'robotRoi':[112,340,936,625],'robotDetectedFrame':robot_onset,
                        'robotPixelComparisonsAgainstNoCueRecording':robot_deltas})
    measurement('T4-02', onsets=records)
    assert all(item['detectedFrame'] is not None and item['frameError'] <= 1 for item in records)
    assert all(item['onsetErrorMs'] <= 33.3 for item in records)
    assert all(item['wordTimeErrorMs'] <= 33.3 for item in records)
    assert all(item['robotDetectedFrame'] is not None and abs(item['robotDetectedFrame']-item['targetFrame'])<=1 for item in records)


def test_T4_03_four_cpu_workers_no_drop(demo_url):
    workers, streams = [], []
    def ticks(pid):
        fields = Path(f'/proc/{pid}/stat').read_text().split()
        return int(fields[13]) + int(fields[14])
    try:
        for index in range(4):
            log = (A / f'cpu-worker-{index}.log').open('w')
            streams.append(log)
            worker = subprocess.Popen([sys.executable, '-c', 'print("ready",flush=True)\nwhile True:\n sum(i*i for i in range(100000))'],
                                      env=persistent_capture_env(), stdout=log, stderr=subprocess.STDOUT)
            workers.append(worker)
        # All four are our own direct children, and their identities are recorded before termination.
        identities = subprocess.check_output(['ps', '-p', ','.join(str(worker.pid) for worker in workers),
                                              '-o', 'pid,ppid,args'], text=True, env=persistent_capture_env())
        start_ticks = [ticks(worker.pid) for worker in workers]
        started = time.monotonic()
        validation = capture_dynamic_slide(demo_url, 10, CUES, A / 'robot_cpu_stress_10s.mp4', A / 'robot_cpu_stress_10s.telemetry.json')
        elapsed = time.monotonic() - started
        cpu = [(ticks(worker.pid)-before)/os.sysconf('SC_CLK_TCK')/elapsed*100 for worker,before in zip(workers,start_ticks)]
        measurement('T4-03', **validation, workerCount=len(workers), workerCpuPercent=cpu,
                    workerIdentities=identities, recordingWallSeconds=elapsed)
        assert all(worker.poll() is None for worker in workers)
        assert all(percent >= 80 for percent in cpu), f'CPU workers were not saturated: {cpu}'
        assert validation['actualFrames'] == 300 and validation['droppedFrames'] == 0
        assert validation['maxPtsIntervalDeviationSec'] < .001
    finally:
        for worker in workers:
            if worker.poll() is None:
                worker.terminate()
            worker.wait()
        for stream in streams:
            stream.close()


def test_T4_04_identical_inputs_reproduce_pixels(robot, demo_url):
    first, _ = robot
    second = A / 'robot_repeat_15s.mp4'
    capture_dynamic_slide(demo_url, 15, CUES, second, A / 'robot_repeat_15s.telemetry.json')
    numbers = [0,49,99,129,130,209,289,290,389,449]
    comparisons = []
    for number in numbers:
        delta = float(cv2.absdiff(actual_frame(first,number), actual_frame(second,number)).mean())
        comparisons.append({'frame':number,'mad255':delta,'madNormalized':delta/255})
    measurement('T4-04', comparisons=comparisons, maxMad255=max(row['mad255'] for row in comparisons),
                normalizedLimit=.5/255, independentRecordings=[str(first),str(second)])
    assert all(row['mad255'] <= .5 for row in comparisons)


def test_T4_05_virtual_clock_contract(robot, demo_url):
    path, _ = robot
    shutil.copy2(path, A / 'web/robot_15s.mp4')
    output = A / 'virtual-clock-contract.json'
    run([os.environ['SMARTCOURSE_NODE'], TOOLS/'clock_contract.mjs', demo_url, output], 'virtual-clock-contract.log')
    (A/'web/robot_15s.mp4').unlink()
    result = json.loads(output.read_text())
    measurement('T4-05', **result, scope='Additional clock, timer, CSS animation and real video seek check')
    assert result['dateElapsed'] == 1000 and result['performanceNow'] == 1000
    assert result['timerTimes'] == [100,200] and result['intervalCount'] == 4
    assert result['rafCount'] == 1 and result['cues'] == 1
    assert result['animationTime'] == 1000 and abs(result['videoTime']-1) < .001


def test_T4_06_cjk_formula_contact_sheet(robot):
    from fontTools.ttLib import TTFont
    path, _ = robot
    source = (TOOLS/'demo_slides/robot_hop_demo.html').read_text()
    font = TTFont(str(R/'fonts/cjk.otf'))
    try:
        cmap = font.getBestCmap()
        characters = sorted(set(re.findall(r'[\u4e00-\u9fff]', source)))
        missing = [character for character in characters if ord(character) not in cmap]
        formula=source.split('<div class="formula">',1)[1].split('<div class="note">',1)[0]
        formula_characters=sorted(set(re.sub(r'<[^>]+>','',formula)) - set(' \n\t'))
        missing_formula=[character for character in formula_characters if ord(character) not in cmap]
    finally:
        font.close()
    telemetry = json.loads((A/'robot_15s.telemetry.json').read_text())
    sheet = Image.new('RGB',(1920,1160),'#091429')
    draw = ImageDraw.Draw(sheet)
    label_font = ImageFont.truetype(str(R/'fonts/cjk.otf'),22)
    for index, number in enumerate([0,130,290,449]):
        frame = actual_frame(path, number)
        Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)).save(A/f'robot_frame_{number:03d}.png')
        image = Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)).resize((960,540))
        x,y=(index%2)*960,(index//2)*580
        sheet.paste(image,(x,y+40))
        draw.text((x+18,y+6),f'第 {number} 帧 · t = {number/30:.3f} s',font=label_font,fill='white')
    contact = A/'robot_contact_sheet.png'
    sheet.save(contact)
    measurement('T4-06', contactSheet=str(contact),frameNumbers=[0,130,290,449],
                chineseGlyphCount=len(characters),missingGlyphs=missing,browserFonts=telemetry['fonts'],
                formulaGlyphCount=len(formula_characters),missingFormulaGlyphs=missing_formula,
                humanVisualReview='PENDING')
    assert not missing
    assert not missing_formula
    assert telemetry['fonts']['cjk']
    assert any(face['family']=='SmartCourse CJK' and face['status']=='loaded' for face in telemetry['fonts']['faces'])


@pytest.fixture(scope='session')
def native_fixture(assets):
    pptx = A/'native_animation_fixture.pptx'
    presentation = Presentation()
    for _ in range(3):
        presentation.slides.add_slide(presentation.slide_layouts[6])
    presentation.slides[1]._element.append(OxmlElement('p:timing'))
    gif = A/'fixture_motion.gif'
    Image.new('RGB',(64,64),'red').save(gif,save_all=True,append_images=[Image.new('RGB',(64,64),'blue')],duration=100,loop=0)
    presentation.slides[2].shapes.add_picture(str(gif), Inches(1), Inches(1))
    presentation.slides[2].shapes.add_movie(assets['manim'], Inches(3), Inches(1), Inches(3), Inches(2), mime_type='video/mp4')
    presentation.save(pptx)
    return pptx


def test_T4_07_native_pptx_detection(native_fixture):
    result = detect_pptx_dynamic_elements(native_fixture)
    measurement('T4-07', detection=result,fixturePath=str(native_fixture))
    assert result[0]['track_type'] == 'static_slide'
    assert result[1]['has_timing'] and result[1]['track_type'] == 'native_office_animation'
    assert {media['media_type'] for media in result[2]['media_references']} == {'mp4','gif'}


def test_T4_08_no_static_export_of_native_animation(native_fixture, monkeypatch):
    from agents.s5_compose_agent import ComposeAgent
    from agents.s5_video_composer import convert_pptx_to_images
    monkeypatch.delenv('SMARTCOURSE_OFFICE_ANIMATION_EXPORTER', raising=False)
    messages=[]
    with pytest.raises(DynamicExportUnavailableError) as error:
        build_slide_track_manifest(native_fixture,[{'page_id':1},{'page_id':2},{'page_id':3}])
    messages.append(str(error.value))
    output = A/'forbidden-static-export'
    with pytest.raises(DynamicExportUnavailableError) as error:
        convert_pptx_to_images(str(native_fixture),str(output))
    messages.append(str(error.value))
    timeline=A/'native-timeline.json'
    timeline.write_text(json.dumps({'pages':[{'page_id':i,'duration':1} for i in (1,2,3)]}))
    with pytest.raises(DynamicExportUnavailableError) as error:
        ComposeAgent(str(A)).run('native-blocked',str(native_fixture),str(timeline),str(A/'absent-avatars'))
    messages.append(str(error.value))
    pngs=list(output.glob('*.png'))
    measurement('T4-08', exceptionType='DynamicExportUnavailableError',blockedEntrypoints=3,
                errors=messages,staticPngCount=len(pngs))
    assert not pngs and not output.exists()


def test_T4_09_three_page_s5_course(robot, assets):
    from agents.s5_compose_agent import ComposeAgent
    robot_path,_=robot
    folder=A/'mixed-inputs'
    avatars=folder/'avatars'
    avatars.mkdir(parents=True,exist_ok=True)
    full_audio=folder/'full_audio.wav'
    run([os.environ['SMARTCOURSE_FFMPEG'],'-y','-i',assets['audio'],'-t','21','-c:a','pcm_s16le',full_audio], 'extract-L01-audio.log')
    for page_id in (1,2,3):
        target=avatars/f'page_{page_id:03d}.mp4'
        if target.exists():target.unlink()
        target.symlink_to(assets['avatar'])
    deck=folder/'mixed.pptx'
    presentation=Presentation()
    for _ in range(3):presentation.slides.add_slide(presentation.slide_layouts[6])
    presentation.save(deck)
    pages=[{'page_id':1,'duration':3,'visual_track':{'track_type':'static_slide','image_path':assets['static']}},
           {'page_id':2,'duration':3,'visual_track':{'track_type':'manim_animation','video_path':assets['manim']}},
           {'page_id':3,'duration':15,'visual_track':{'track_type':'dynamic_web_capture','video_path':str(robot_path)}}]
    timeline=folder/'timeline.json'
    timeline.write_text(json.dumps({'pages':pages},indent=2))
    bbox=folder/'bbox.json'
    bbox.write_text(json.dumps({'bboxes':[{'slide_number':i,'img_w':1920,'img_h':1080,'x_px':1600,'y_px':500,
        'width_px':280,'height_px':380,'size_px':280,'layout_mode':'side_panel',
        'slide_content_width_px':1560,'slide_content_height_px':940} for i in (1,2,3)]}))
    srt=folder/'subtitles.srt'
    srt.write_text('1\n00:00:00,000 --> 00:00:03,000\n人工智能入门 · 静态课件\n\n2\n00:00:03,000 --> 00:00:06,000\n数学可视化 · Manim 动画\n\n3\n00:00:06,000 --> 00:00:21,000\n连续运动与词级起跳演示\n',encoding='utf-8')
    result=ComposeAgent(str(A)).run('mixed-course',str(deck),str(timeline),str(avatars),str(bbox),str(srt))
    final=Path(result['output_path'])
    validation=validate_dynamic_video(final,21)
    original=json.loads(final.with_suffix('.validation.json').read_text())
    measurement('T4-09', **validation,audioStream=original['audioStream'],
                audioVideoDurationDifferenceSec=original['audioVideoDurationDifferenceSec'],
                sourceAssets=assets,visualTracks=result['visual_tracks'],
                composeCommandFile=str(final.with_suffix('.compose-command.json')))
    assert validation['actualFrames']==630
    assert original['audioVideoDurationDifferenceSec'] <= .0333
    # Decode one image from each actual composed page for independent visual review.
    sheet=Image.new('RGB',(1920,1080),'#091429')
    for index,number in enumerate([45,135,310,510]):
        image=Image.fromarray(cv2.cvtColor(actual_frame(final,number),cv2.COLOR_BGR2RGB)).resize((960,540))
        sheet.paste(image,((index%2)*960,(index//2)*540))
    sheet.save(A/'mixed_course_contact_sheet.png')
