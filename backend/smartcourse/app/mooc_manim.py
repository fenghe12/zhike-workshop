"""Typed educational scenes, measured speech cues and portable Manim sources."""
from __future__ import annotations

import copy
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .mooc_plan import finite_number, _text

KINDS = {'weighted_sum', 'parameter_change', 'gradient_descent', 'flow'}
STEP_IDS = {'weighted_sum': ['inputs', 'products', 'sum'],
            'parameter_change': ['inputs', 'products', 'sum', 'change'],
            'gradient_descent': ['curve', 'initial', 'update1', 'update2']}


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(value, ensure_ascii=False, indent=2)
    if path.is_file() and path.read_bytes() == serialized.encode('utf-8'):
        return
    pending = path.with_name('.'+path.name+'.pending')
    pending.write_text(serialized, encoding='utf-8')
    pending.replace(path)


def validate_scene(value):
    if isinstance(value,dict) and value.get('schemaVersion')==2:
        from .mooc_animation import validate_program_scene
        return validate_program_scene(value)
    if not isinstance(value, dict) or value.get('kind') not in KINDS:
        raise ValueError('动画类型须为加权求和、参数变化、梯度下降或流程图。')
    kind = value['kind']
    parameters = value.get('parameters')
    if not isinstance(parameters, dict):
        raise ValueError('动画参数格式无效。')
    if kind in {'weighted_sum', 'parameter_change'}:
        inputs, weights = parameters.get('inputs'), parameters.get('weights')
        if not isinstance(inputs, list) or not isinstance(weights, list) or not 2 <= len(inputs) <= 5 or len(inputs) != len(weights):
            raise ValueError('输入与权重须为长度相同的 2 至 5 项列表。')
        inputs = [finite_number(x, '输入') for x in inputs]
        weights = [finite_number(x, '权重') for x in weights]
        index = parameters.get('changedWeight', 0)
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(weights):
            raise ValueError('待修改的权重位置无效。')
        clean = {'inputs': inputs, 'weights': weights, 'bias': finite_number(parameters.get('bias', 0), '偏置'),
                 'changedWeight': index, 'weightTo': finite_number(parameters.get('weightTo', weights[index]), '新权重')}
        for field, default in [('inputLabels', [f'x{i+1}' for i in range(len(inputs))]),
                               ('weightLabels', [f'w{i+1}' for i in range(len(inputs))])]:
            labels = parameters.get(field, default)
            if not isinstance(labels, list) or len(labels) != len(inputs):
                raise ValueError('输入与权重的符号数量不匹配。')
            clean[field] = [_text(v, 40, '数学符号') for v in labels]
        clean['outputSymbol'] = _text(parameters.get('outputSymbol', 'y'), 40, '输出符号')
        if kind == 'parameter_change' and clean['weightTo'] == weights[index]:
            raise ValueError('参数变化动画需要不同的新权重。')
        products = [x*w for x, w in zip(inputs, weights)]
        updated = list(weights)
        updated[index] = clean['weightTo']
        expected = {'products': products, 'sum': sum(products), 'output': sum(products)+clean['bias'],
                    'updatedProducts': [x*w for x, w in zip(inputs, updated)],
                    'updatedOutput': sum(x*w for x, w in zip(inputs, updated))+clean['bias']}
    elif kind == 'gradient_descent':
        clean = {name: finite_number(parameters.get(name, default), label) for name, default, label in
                 [('initial', 0, '初始参数'), ('center', 3, '最小值位置'), ('rate', .2, '学习率')]}
        if not 0 < clean['rate'] < 1:
            raise ValueError('当前二次函数演示的学习率须大于 0 且小于 1。')
        iterations = parameters.get('iterations', 2)
        if isinstance(iterations, bool) or not isinstance(iterations, int) or not 1 <= iterations <= 6:
            raise ValueError('梯度下降动画的更新次数须为 1 至 6。')
        clean['iterations'] = iterations
        w = clean['initial']
        states = []
        for index in range(iterations+1):
            states.append({'iteration': index, 'parameter': w, 'loss': (w-clean['center'])**2})
            w -= clean['rate']*2*(w-clean['center'])
        expected = {'states': states}
    else:
        nodes = parameters.get('nodes')
        if not isinstance(nodes, list) or not 2 <= len(nodes) <= 6:
            raise ValueError('流程图须包含 2 至 6 个节点。')
        clean = {'nodes': [_text(n, 80, '流程节点') for n in nodes]}
        expected = {'nodes': clean['nodes']}
    if any(not math.isfinite(x) for x in _numbers(expected)):
        raise ValueError('动画计算结果超出有效数值范围。')
    layout = value.get('layout', {})
    if not isinstance(layout, dict):
        raise ValueError('动画布局格式无效。')
    clean_layout = {}
    for name, default, low, high in [('fontScale', 1, .7, 1.3), ('offsetX', 0, -.5, .5), ('offsetY', 0, -.4, .4)]:
        number = finite_number(layout.get(name, default), '动画布局参数')
        if not low <= number <= high:
            raise ValueError('动画布局参数超出当前画面可用范围。')
        clean_layout[name] = number
    if 'accent' in layout:
        if not isinstance(layout['accent'], str) or not re.fullmatch(r'#[a-fA-F0-9]{6}', layout['accent']):
            raise ValueError('动画强调色格式无效。')
        clean_layout['accent'] = layout['accent']
    steps = value.get('steps')
    ids = STEP_IDS.get(kind, [f'node{i+1}' for i in range(len(clean['nodes']))] if kind == 'flow' else [])
    if kind == 'gradient_descent':
        ids = ['curve', 'initial']+[f'update{i+1}' for i in range(clean['iterations'])]
    if not isinstance(steps, list) or [s.get('id') if isinstance(s, dict) else None for s in steps] != ids:
        raise ValueError('动画步骤须按教学过程完整排列：'+', '.join(ids))
    return {'kind': kind, 'title': _text(value.get('title'), 200, '动画标题'), 'parameters': clean, 'layout': clean_layout,
            'steps': [{'id': s['id'], 'cue': _text(s.get('cue'), 500, '旁白定位原句')} for s in steps],
            'expected': expected}


def _numbers(value):
    if isinstance(value, (int, float)):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _numbers(child)
    elif isinstance(value, list):
        for child in value:
            yield from _numbers(child)


def normalize(value):
    return ''.join(c.casefold() for c in str(value) if c.isalnum())


def visual_spec(scene):
    scene = validate_scene(scene)
    if scene.get('schemaVersion')==2:
        return {k:copy.deepcopy(scene.get(k)) for k in ('schemaVersion','sceneId','title','program','objects','steps','assets','claims','sourceRefs')}
    return {k: scene[k] for k in ('kind', 'title', 'parameters', 'layout')} | {
        'steps': [s['id'] for s in scene['steps']]}


def align_to_speech(scene, duration, sentences):
    """Bind to supplied measured sentence or word starts; never invent cue times."""
    scene = validate_scene(scene)
    duration = finite_number(duration, '页面音频时长')
    if duration <= 0 or not isinstance(sentences, list) or not sentences:
        raise ValueError('需要实际语音时间记录后才能生成同步动画。')
    candidates = []
    for sentence in sentences:
        start = finite_number(sentence.get('start', sentence.get('start_time')), '语句开始时间')
        end = finite_number(sentence.get('end', sentence.get('end_time')), '语句结束时间')
        if not 0 <= start < end <= duration+.05:
            raise ValueError('语句时间超出当前页面音频范围。')
        candidates.append({'text': str(sentence.get('text', '')), 'start': start, 'end': end,
                           'level': 'sentence'})
        words = sentence.get('words', [])
        for index, word in enumerate(words):
            candidates.append({'text': ''.join(str(w.get('word', w.get('text', ''))) for w in words[index:]),
                               'start': finite_number(word.get('start'), '词语开始时间'), 'end': end,
                               'level': 'word'})
    result, previous = [], -1.0
    for step in scene['steps']:
        cue = normalize(step['cue'])
        matches = [c for c in candidates if normalize(c['text']).startswith(cue) and c['start'] > previous]
        if not matches:
            raise ValueError('实际语音中无法定位动画步骤：'+step['cue']+'。请将定位语句放在句首或提供词级时间。')
        match = min(matches, key=lambda x: x['start'])
        result.append({'id': step['id'], 'cue': step['cue'], 'start': match['start'],
                       'alignmentLevel': match['level'], 'recognizedText': match['text']})
        previous = match['start']
    for index, row in enumerate(result):
        row['end'] = result[index+1]['start'] if index+1 < len(result) else duration
        if row['end']-row['start'] < .1:
            raise ValueError('两个动画动作间隔不足，需调整讲稿停顿或动作安排。')
    return {'duration': duration, 'source': 'measured_speech', 'steps': result,
            'acceptance': 'not_measured_from_final_video'}


def preview_timing(scene, duration=12):
    scene = validate_scene(scene)
    return {'duration': duration, 'source': 'silent_preview_only',
            'acceptance': 'not_applicable_to_speech_sync',
            'steps': [{'id': s['id'], 'cue': s['cue'], 'start': index*duration/len(scene['steps']),
                       'end': (index+1)*duration/len(scene['steps'])} for index, s in enumerate(scene['steps'])]}


RUNTIME = r'''
from manim import *
import json, math
from pathlib import Path

config.pixel_width = 1920
config.pixel_height = 1080
config.frame_rate = 30
config.background_color = THEME.get("background", "#F9FAFC")
FG = THEME.get("foreground", "#193D2C")
ACCENT = THEME.get("accent", "#267359")
FONT = THEME.get("font", "Noto Sans CJK SC")
LAYOUT = SPEC.get("layout", {})
ACCENT = LAYOUT.get("accent", ACCENT)
OFFSET = RIGHT*LAYOUT.get("offsetX",0)+UP*LAYOUT.get("offsetY",0)

def label(value, size=32):
    item = Text(str(value), font=FONT, font_size=size*LAYOUT.get("fontScale",1), color=FG)
    if item.width > 11.5:
        item.scale_to_fit_width(11.5)
    return item

class TeachingScene(Scene):
    def construct(self):
        self.add(label(SPEC["title"], 38).to_edge(UP, buff=.3))
        self.events = []
        p = SPEC["parameters"]
        if SPEC["kind"] in {"weighted_sum", "parameter_change"}:
            cards = VGroup(*[VGroup(label(f'{p["inputLabels"][i]} = {x:g}'), label(f'{p["weightLabels"][i]} = {w:g}',26)).arrange(DOWN,buff=.2)
                             for i,(x,w) in enumerate(zip(p["inputs"],p["weights"]))]).arrange(RIGHT,buff=.65).move_to(UP*1.5+OFFSET)
            if cards.width>11.5:cards.scale_to_fit_width(11.5)
            products = label(" + ".join(f"{x:g} × {w:g}" for x,w in zip(p["inputs"],p["weights"]))+" = "+f'{SPEC["expected"]["sum"]:g}').move_to(ORIGIN+OFFSET)
            total = label(f'{p["outputSymbol"]} = {SPEC["expected"]["sum"]:g} + {p["bias"]:g} = {SPEC["expected"]["output"]:g}',38).move_to(DOWN*1.35+OFFSET)
            changed = label(f'{p["weightLabels"][p["changedWeight"]]}: {p["weights"][p["changedWeight"]]:g} → {p["weightTo"]:g}     {p["outputSymbol"]}: {SPEC["expected"]["output"]:g} → {SPEC["expected"]["updatedOutput"]:g}',34).move_to(DOWN*2.5+OFFSET)
            def change(t):
                updated=list(p["weights"])
                updated[p["changedWeight"]]=p["weightTo"]
                new_cards=VGroup(*[VGroup(label(f'{p["inputLabels"][i]} = {x:g}'),label(f'{p["weightLabels"][i]} = {w:g}',26)).arrange(DOWN,buff=.2)
                                  for i,(x,w) in enumerate(zip(p["inputs"],updated))]).arrange(RIGHT,buff=.65).move_to(cards)
                if new_cards.width>11.5:new_cards.scale_to_fit_width(11.5)
                subtotal=sum(SPEC["expected"]["updatedProducts"])
                new_products=label(" + ".join(f"{x:g} × {w:g}" for x,w in zip(p["inputs"],updated))+" = "+f"{subtotal:g}").move_to(products)
                new_total=label(f'{p["outputSymbol"]} = {subtotal:g} + {p["bias"]:g} = {SPEC["expected"]["updatedOutput"]:g}',38).move_to(total)
                self.play(ReplacementTransform(cards,new_cards),ReplacementTransform(products,new_products),ReplacementTransform(total,new_total),Write(changed),run_time=t)
            actions = {"inputs":lambda t:self.play(FadeIn(cards),run_time=t),
                       "products":lambda t:self.play(Write(products),run_time=t),
                       "sum":lambda t:self.play(Write(total),run_time=t),
                       "change":change}
        elif SPEC["kind"] == "gradient_descent":
            states = SPEC["expected"]["states"]
            center = p["center"]
            left = min(center,p["initial"])-1
            right = max(center,p["initial"])+1
            ymax = max(1, (left-center)**2, (right-center)**2, max(s['loss'] for s in states))*1.1
            axes = Axes(x_range=[left,right,max((right-left)/6,.1)],y_range=[0,ymax,max(ymax/5,.1)],
                        x_length=9,y_length=4,axis_config={"color":FG}).shift(DOWN*.25+OFFSET)
            curve = axes.plot(lambda x:(x-center)**2,color=ACCENT)
            axes_labels = axes.get_axis_labels(x_label=label('w',28),y_label=label('L(w)',28))
            function_label = label(f'L(w) = (w - {center:g})²;  rate = {p["rate"]:g}',26).move_to(UP*2.5+OFFSET)
            tracker = ValueTracker(states[0]["parameter"])
            point = always_redraw(lambda:Dot(axes.c2p(tracker.get_value(),(tracker.get_value()-center)**2),color="#D35400",radius=.08))
            caption = always_redraw(lambda:label(f'w = {tracker.get_value():.6g}, L = {(tracker.get_value()-center)**2:.6g}',30).to_edge(DOWN,buff=.4))
            def update(index,t):
                s=states[index]
                self.play(tracker.animate.set_value(s["parameter"]),run_time=t,rate_func=linear)
            actions={"curve":lambda t:self.play(Create(axes),Create(curve),FadeIn(axes_labels),Write(function_label),run_time=t),
                     "initial":lambda t:self.play(FadeIn(point),Write(caption),run_time=t)}
            for i in range(1,len(states)):
                actions[f'update{i}']=lambda t,i=i:update(i,t)
        else:
            nodes=VGroup(*[VGroup(RoundedRectangle(width=1.7,height=1.1,corner_radius=.12,color=ACCENT),label(n,23))
                           for n in p["nodes"]]).arrange(RIGHT,buff=.35)
            if nodes.width>11.5:nodes.scale_to_fit_width(11.5)
            nodes.shift(OFFSET)
            arrows=VGroup(*[Arrow(nodes[i].get_right(),nodes[i+1].get_left(),buff=.05,color=FG) for i in range(len(nodes)-1)])
            actions={}
            for i,node in enumerate(nodes):
                def show(t,i=i,node=node):
                    parts=[FadeIn(node)]
                    if i:parts.append(GrowArrow(arrows[i-1]))
                    self.play(*parts,run_time=t)
                actions[f"node{i+1}"]=show
        for step in TIMING["steps"]:
            if self.time<step["start"]:self.wait(step["start"]-self.time)
            actual=float(self.time)
            animation_time=max(1/30,min(.8,(step["end"]-max(actual,step["start"]))*0.6))
            actions[step["id"]](animation_time)
            self.events.append({"id":step["id"],"cue":step["cue"],"targetStart":step["start"],"renderedStart":actual})
        if self.time<TIMING["duration"]:self.wait(TIMING["duration"]-self.time)
        Path(__file__).with_name("rendered-timing.json").write_text(json.dumps({"duration":float(self.time),"events":self.events},ensure_ascii=False,indent=2))
'''


def scene_source(scene, timing, theme=None):
    scene = validate_scene(scene)
    header = 'import json\n'
    for name, value in [('SPEC', scene), ('TIMING', timing), ('THEME', theme or {})]:
        header += name+' = json.loads('+repr(json.dumps(value, ensure_ascii=False))+')\n'
    source = header+RUNTIME
    compile(source, '<generated-manim-scene>', 'exec')
    return source


def _render_scene(scene, folder, timing=None, theme=None):
    scene = validate_scene(scene)
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    timing = timing or preview_timing(scene)
    write_json(folder/'scene.json', scene)
    write_json(folder/'timing.json', timing)
    source = folder/'teaching_scene.py'
    source.write_text(scene_source(scene, timing, theme), encoding='utf-8')
    python = os.environ.get('SMARTCOURSE_MANIM_PYTHON', sys.executable)
    env = os.environ.copy()
    for name in ('TMPDIR', 'TMP', 'TEMP'):
        env[name] = str(folder/'tmp')
    (folder/'tmp').mkdir(exist_ok=True)
    env['XDG_CACHE_HOME'] = str(folder/'cache')
    command = [python, '-B', '-m', 'manim', str(source), 'TeachingScene', '--renderer', 'cairo',
               '--disable_caching', '--media_dir', str(folder/'media'), '-r', '1920,1080', '--fps', '30']
    with (folder/'render.log').open('ab') as log:
        result = subprocess.run(command, cwd=folder, env=env, stdout=log, stderr=log, timeout=1800)
    if result.returncode:
        raise RuntimeError('Manim 渲染未完成，请检查本片段的 render.log 和运行环境。')
    candidates = list((folder/'media/videos').rglob('TeachingScene.mp4'))
    if len(candidates) != 1:
        raise RuntimeError('Manim 没有返回唯一的实际动画文件。')
    ffprobe = os.environ.get('SMARTCOURSE_FFPROBE') or shutil.which('ffprobe')
    ffmpeg = os.environ.get('SMARTCOURSE_FFMPEG') or shutil.which('ffmpeg')
    if not ffprobe or not ffmpeg:
        raise RuntimeError('缺少动画媒体检查程序 FFmpeg 或 FFprobe。')
    video = candidates[0]
    probe = json.loads(subprocess.check_output([ffprobe, '-v', 'error', '-select_streams', 'v:0',
                    '-show_entries', 'stream=width,height,avg_frame_rate,duration', '-of', 'json', str(video)], timeout=30))
    stream = probe['streams'][0]
    if stream['width'] != 1920 or stream['height'] != 1080 or stream['avg_frame_rate'] not in {'30/1', '30'}:
        raise RuntimeError('动画尺寸或帧率不符合课程规格。')
    duration = float(stream['duration'])
    if abs(duration-timing['duration']) > .15:
        raise RuntimeError('动画时长与当前时间安排不一致。')
    frame = folder/'keyframe.png'
    extraction = subprocess.run([ffmpeg, '-y', '-v', 'error', '-sseof', '-0.1', '-i', str(video),
                    '-frames:v', '1', '-update', '1', str(frame)], capture_output=True, timeout=30)
    if extraction.returncode:
        (folder/'frame-extraction.log').write_bytes(extraction.stderr)
        raise RuntimeError('动画关键帧提取失败，请查看本片段的 frame-extraction.log。')
    record = {'status': 'rendered', 'video': str(video), 'keyframe': str(frame), 'source': str(source),
              'scene': str(folder/'scene.json'), 'timing': str(folder/'timing.json'),
              'renderedTiming': str(folder/'rendered-timing.json'), 'durationSeconds': duration,
              'timingSource': timing['source'], 'visualAcceptance': 'pending',
              'finalVideoSyncAcceptance': 'not_measured'}
    write_json(folder/'result.json', record)
    return record


def render_scene(scene, folder, timing=None, theme=None):
    folder = Path(folder)
    write_json(folder/'result.json', {'status': 'rendering', 'visualAcceptance': 'pending'})
    try:
        if scene.get('schemaVersion')==2:
            from .mooc_animation import render_program_scene
            return render_program_scene(scene,folder,timing or preview_timing(scene),theme or {},
                os.environ.get('SMARTCOURSE_MANIM_PYTHON',sys.executable))
        return _render_scene(scene, folder, timing, theme)
    except Exception as error:
        write_json(folder/'result.json', {'status': 'failed', 'message': str(error),
                                         'visualAcceptance': 'pending'})
        raise
