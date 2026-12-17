"""Explicit consumption of an actually produced and selected business-format movie."""
from pathlib import Path
import json
import zipfile
def consume_actual_business_output(task,root,code,selection,progress):
    root=Path(root)
    composition=selection['composition']
    if composition.get('mode')!='original-business-explicit-produced-output':
        raise ValueError('The selected movie does not declare the explicit original-business output mode.')
    produced=Path(composition['actualProducedRecord'])
    record=json.loads(produced.read_text())
    selected=Path(composition['actualSelectedOutput'])
    expected=root/'runtime'/code/'s5_output/final_video.mp4'
    if selected.resolve()!=expected.resolve() or not selected.is_file():
        raise ValueError('The actual selected final movie is absent or belongs to another task.')
    original=Path(record['output'])
    if not original.is_file() or selected.read_bytes()!=original.read_bytes():
        raise ValueError('The canonical movie differs from the explicitly produced original-business output.')
    if Path(record['selectedVoice']).resolve()!=Path(selection['selectedS3Directory']).resolve():
        raise ValueError('Actual produced voice is not the selected voice version.')
    if Path(record['actualPptx']).read_bytes()!=Path(selection['ppt']['selectedPptx']).read_bytes():
        upgrade_path=selection['ppt'].get('actualImagePartUpgrade')
        if not upgrade_path:raise ValueError('Actual produced PPT source differs from the selected PPT version.')
        upgrade=json.loads(Path(upgrade_path).read_text())
        if Path(upgrade['originalActualProducedPptx']).resolve()!=Path(record['actualPptx']).resolve():
            raise ValueError('Recorded mathematical image upgrade belongs to another produced PPT.')
        changes=upgrade['changes']
        if {c['unitId']for c in changes}!=set(selection['math']['selectedFinalKeyframes']):
            raise ValueError('The explicit upgrade does not cover exactly the current mathematical pages.')
        with zipfile.ZipFile(record['actualPptx'])as old,zipfile.ZipFile(selection['ppt']['selectedPptx'])as current:
            if set(old.namelist())!=set(current.namelist()):raise ValueError('PPT structure changed outside the image-part upgrade.')
            changed={n for n in old.namelist()if old.read(n)!=current.read(n)}
            if changed!={c['actualImagePart']for c in changes}:raise ValueError('Unrecorded teaching parts changed after video production.')
            for item in changes:
                keyframe=Path(selection['math']['selectedFinalKeyframes'][item['unitId']])
                if keyframe.resolve()!=Path(item['actualSelectedKeyframe']).resolve() or current.read(item['actualImagePart'])!=keyframe.read_bytes():
                    raise ValueError('The current mathematical image is not the original selected Root-reviewed keyframe.')
    mixed=json.loads(Path(composition['actualManifest']).read_text())
    if mixed['taskId']!=task['id'] or Path(mixed['video']).resolve()!=selected.resolve():
        raise ValueError('Actual mixed-source record is bound to another task or video.')
    if mixed.get('actualFinalLayout',{}).get('renderer')!='original-business-side-panel':
        raise ValueError('The actual movie is missing its explicit original-business layout.')
    if len(mixed['pages'])!=len(record['pages']):raise ValueError('Actual page-source records differ.')
    if progress:progress(len(mixed['pages']),len(mixed['pages']),None,'使用已明确选用的实际原业务整讲视频')
    result={'output_path':str(selected),'total_pages':len(mixed['pages']),'composed_segments':len(mixed['pages']),
      'file_size_mb':round(selected.stat().st_size/1024/1024,2),'mooc_manifest':composition['actualManifest'],
      'explicitActualProducedRecord':str(produced),'actualExistingOutputReused':True,
      'newInferenceOrEncodingPerformed':False,'voiceSubcheckAcceptance':selection.get('voiceSubcheckAcceptance'),
      'unresolvedVoiceItems':selection.get('unresolvedVoiceItems',{}),'finalMediaIndependentAcceptance':'pending',
      'teacherAcceptance':'pending_user'}
    destination=root/'s5'/code/'mooc-manim/actual-mainline-produced-output-consumption.json'
    destination.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    return result
