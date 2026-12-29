"""Whole-lecture narration and typed Manim storyboards sharing course context."""
from __future__ import annotations

from .authoring_gateway import authoring_gateway

import copy
import json
import re
from pathlib import Path

from .agent_request import checked_json
from .mooc_plan import teaching_prompt, validate_coverage, canonical_concept, _text
from .mooc_manim import validate_scene, write_json, KINDS
from .narration import validate_spoken_text


def build_narrative(task, structure, gateway, folder, slide_images=()):
    folder = Path(folder)
    context = task.get('inputs', {}).get('moocContext')
    if not context:
        raise ValueError('整课生成缺少当前讲的共享课程信息。')
    pages = structure.get('pages', [])
    if not pages:
        raise ValueError('本讲尚无可编排的课件。')
    provided = {p['page_id']: p['script_text'] for p in pages if p.get('script_source') in {'user_docx', 'teacher_patch'}}
    model_pages = [{key: copy.deepcopy(p.get(key)) for key in
                   ('page_id', 'title', 'key_points', 'formulas')} for p in pages]
    request = {'context': context, 'pages': model_pages,
               'preservedScripts': {str(k): v for k, v in provided.items()},
               'images': [{'path': str(Path(p)), 'bytes': Path(p).stat().st_size,
                           'modifiedNs': Path(p).stat().st_mtime_ns} for p in slide_images]}
    saved = folder/'narrative.json'
    checkpoint = folder/'request.json'
    if checkpoint.is_file() and saved.is_file() and json.loads(checkpoint.read_text()) == request:
        return validate_narrative(json.loads(saved.read_text()), pages, context, provided)
    scene_help = {
        'weighted_sum': {'parameters': {'inputs': [2, 3], 'weights': [.5, 1], 'bias': 1,
                                         'changedWeight': 0, 'weightTo': 1},
                         'stepIds': ['inputs', 'products', 'sum']},
        'parameter_change': {'sameParametersAs': 'weighted_sum', 'stepIds': ['inputs', 'products', 'sum', 'change']},
        'gradient_descent': {'parameters': {'initial': 0, 'center': 3, 'rate': .2, 'iterations': 2},
                             'function': 'L(w)=(w-center)^2', 'stepIds': ['curve', 'initial', 'update1', 'update2'],
                             'singleUpdate': 'Set iterations=1 and use only curve, initial, update1 when a page explains one update.'},
        'flow': {'parameters': {'nodes': ['input', 'process', 'output']}, 'stepIds': ['node1', 'node2', 'node3']},
    }
    prompt = (
        'Read this entire lecture before writing its page-aligned teaching narration and visual storyboard. '
        'Return JSON {"pages":[{"page_id":1,"kind":"static|manim","purpose":"learning purpose",'
        '"script_text":"complete spoken teaching narration", "concepts":["concept name"],'
        '"scene":null}], "summary":"what this lecture actually explains", '
        '"conceptReferences":[{"concept":"a planned concept","page":1,"quote":"exact words in its narration or slide"}]}. '
        'For manim pages, scene is {"kind":"one supported kind","title":"title",'
        '"parameters":{...},"steps":[{"id":"required step ID","cue":"exact beginning of a spoken sentence"}]}. '
        'Weighted scenes may specify inputLabels, weightLabels and outputSymbol to preserve the slide notation. '
        'Optional scene.layout is {"fontScale":1,"offsetX":0,"offsetY":0,"accent":"#267359"}; '
        'fontScale is 0.7 to 1.3, offsetX -0.5 to 0.5, offsetY -0.4 to 0.4. '
        'Keep the exact supplied page IDs and order. Keep every preserved script byte-for-byte. '
        'Use only the exact concept names listed in lesson.introduces and lesson.uses in concepts and references. '
        'Do not append translations to concept names. Do not teach reservedFutureConcepts in this lecture. '
        'For generated scripts explain concepts, symbols, calculations and cases directly to learners, '
        'using the entire lecture and actual previous-lecture context. Do not describe a slide as an object. '
        'Separate spoken text from production directions. Use the requested source language. '
        'Use that language for purpose, summary and scene titles too. '
        'Use objective, direct teaching sentences. Do not personify neurons as thinking or deciding, '
        'and avoid magic metaphors, dramatic secrets, promotional language and empty opening phrases. '
        'Spell equations, symbols and variable names as pronounceable words in script_text; '
        'keep mathematical operators and code only in scene parameters. '
        'Every animation step must refer to the beginning of a distinct sentence in script_text in order. '
        'Select Manim for pedagogically useful computations, parameter changes and processes only. '
        'Use static pages for ordinary introductions or definitions. Supported scene parameters are executable '
        'mathematical specifications, so preserve source values and do not invent a numeric demonstration. '
        'If a proposed visual cannot be expressed by a supported scene, keep the supplied source image static. '
        'For weighted_sum explain the original computation. For parameter_change explain original and modified results. '
        'The exact step meanings are: inputs displays the ORIGINAL inputs and ORIGINAL weights; '
        'products displays ORIGINAL input-times-weight contributions; sum displays the ORIGINAL output with bias; '
        'change replaces the weight, contributions and output with the MODIFIED values. '
        'Do not describe a modified product or output during the original products or sum steps. '
        'For gradient_descent, curve displays the loss function, initial displays the initial parameter and loss, '
        'and update1/update2 move the point to the first/second updated parameter and loss. '
        'Set iterations to the number of updates actually explained on THIS page (1 to 6), '
        'and include only those update steps. Do not animate an unexplained extra update. '
        'Use one distinct sentence for each step cue. A cue cannot concatenate multiple sentences. '
        'Compute each input contribution explicitly. Do not equate the ratio of weights with the ratio of '
        'weighted contributions when the input values differ. '
        'For gradient_descent explain the quadratic loss, initial parameter, learning rate and two updates. '
        'Cover every newly introduced concept, with quotes pointing into actual returned narration. '
        'Allocate the lecture time across substantive pages; allow extra time for calculations. '
        'Do not write questions, headings, Markdown or rendering instructions inside script_text.\n'
        +json.dumps({'supportedScenes': scene_help, 'lecture': request}, ensure_ascii=False)
        +teaching_prompt(context)
    )
    def validate(value):
        return validate_narrative(value, pages, context, provided)
    sheets = []
    if slide_images:
        from PIL import Image, ImageOps, ImageDraw
        folder.mkdir(parents=True, exist_ok=True)
        for first in range(0, len(slide_images), 6):
            sheet = Image.new('RGB', (1280, 1170), 'white')
            draw = ImageDraw.Draw(sheet)
            for local, path in enumerate(slide_images[first:first+6]):
                with Image.open(path) as image:
                    image = ImageOps.contain(image.convert('RGB'), (630, 350))
                x, y = (local % 2)*640, (local // 2)*390
                draw.text((x+8, y+5), str(first+local+1), fill='black')
                sheet.paste(image, (x+(640-image.width)//2, y+28))
            path = folder/f'slides-{first+1:03d}.png'
            sheet.save(path)
            sheets.append(path)
    result = checked_json(authoring_gateway(gateway), prompt, validate, folder/'model-requests',
                          image_paths=sheets, reasoning_effort='high', max_output_tokens=16000)
    write_json(checkpoint, request)
    write_json(saved, result)
    return result


def validate_narrative(value, source_pages, context, provided=None):
    if not isinstance(value, dict) or not isinstance(value.get('pages'), list):
        raise ValueError('整讲讲稿与分镜须返回页面列表。')
    if [p.get('page_id') if isinstance(p, dict) else None for p in value['pages']] != [p['page_id'] for p in source_pages]:
        raise ValueError('讲稿分镜页码与原课件不一致。')
    originals = {p['page_id']: p for p in source_pages}
    valid_concepts = set(context['lesson']['introduces']) | set(context['lesson']['uses'])
    result = {'pages': []}
    provided = provided or {}
    count = len(source_pages)
    for raw in value['pages']:
        pid = raw['page_id']
        try:
            script = validate_spoken_text(raw.get('script_text'))
        except ValueError as error:
            raise ValueError(f'第 {pid} 页：{error}') from error
        if pid in provided and script != provided[pid]:
            raise ValueError('用户讲稿须保持原文。')
        kind = raw.get('kind')
        if kind not in {'static', 'manim'}:
            raise ValueError('页面展示方式无效。')
        concepts = raw.get('concepts', [])
        if not isinstance(concepts, list):
            raise ValueError('页面概念不属于本讲方案。')
        concepts = [canonical_concept(c, valid_concepts) for c in concepts]
        row = {'page_id': pid, 'kind': kind, 'purpose': _text(raw.get('purpose'), 1200, '页面教学目的'),
               'script_text': script, 'concepts': list(dict.fromkeys(concepts)),
               'targetSeconds': context['lesson']['minutes']*60/count,
               'script_source': originals[pid].get('script_source') if pid in provided else 'mooc_whole_lecture_agent'}
        if kind == 'manim':
            scene = copy.deepcopy(raw.get('scene'))
            if isinstance(scene, dict) and scene.get('kind') in {'weighted_sum', 'parameter_change'}:
                parameters = scene.get('parameters')
                if isinstance(parameters, dict) and 'outputSymbol' not in parameters:
                    source = originals[pid]
                    text = '\n'.join([source.get('title', ''), *map(str, source.get('key_points', [])),
                                      *map(str, source.get('formulas', []))])
                    symbols = re.findall(r'\b([yz])\s*[=＝]', text)
                    if symbols:
                        parameters['outputSymbol'] = symbols[0]
                    else:
                        for term in context.get('glossary', []):
                            if term.get('term') in {'加权求和', '输出', '神经元输出'}:
                                symbol = term.get('symbol', '')
                                match = re.match(r'^\s*([A-Za-z])\s*(?:[=＝]|$)', symbol)
                                if match:
                                    parameters['outputSymbol'] = match[1]
                                    break
            row['scene'] = validate_scene(scene)
            previous = -1
            for step in row['scene']['steps']:
                position = script.find(step['cue'], previous+1)
                if position < 0:
                    raise ValueError('动画定位原句未按步骤顺序出现在讲稿中。')
                previous = position
        result['pages'].append(row)
    updated_pages = [{**originals[p['page_id']], 'script_text': p['script_text']} for p in result['pages']]
    result.update(validate_coverage(value, updated_pages, context['lesson']))
    result.update(schemaVersion=1, planRevision=context['planRevision'], visualAcceptance='pending')
    return result


def apply_narrative(structure, narrative):
    updated = copy.deepcopy(structure)
    by_page = {p['page_id']: p for p in narrative['pages']}
    for page in updated['pages']:
        row = by_page[page['page_id']]
        page.update(script_text=row['script_text'], script_source=row['script_source'],
                    teaching_purpose=row['purpose'], mooc_concepts=row['concepts'],
                    visual_kind=row['kind'], manim_scene=copy.deepcopy(row.get('scene')))
    updated['moocNarrative'] = {key: copy.deepcopy(value) for key, value in narrative.items() if key != 'pages'}
    return updated
