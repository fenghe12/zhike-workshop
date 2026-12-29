"""Explicit user-approved first-lecture reuse, separate from official generation."""
import copy
import json
import os
from pathlib import Path


def reuse_approved_temporary_deck(destination, request):
    destination=Path(destination)
    path=destination.parent/'generation-manifest.json'
    if not path.is_file():return None
    manifest=json.loads(path.read_text())
    if manifest.get('generator')!='user-approved-temporary-deck':return None
    task_id=destination.parent.parent.name
    if os.environ.get('SMARTCOURSE_USER_APPROVED_TEMPORARY_DECK')!=task_id:
        raise RuntimeError('当前PPT是用户批准的临时版本；临时复用开关未对本任务启用。保留原文件并显式返回，不自动重做或改用其他方案。')
    if manifest.get('temporaryApprovedTaskId')!=task_id:
        raise RuntimeError('临时课件授权与当前任务不一致。')
    approved=json.loads(Path(manifest['approvedTeachingPlan']).read_text())
    actual=copy.deepcopy(request.get('joint_plan'))
    for plan in (approved,actual):
        if not isinstance(plan,dict):raise ValueError('临时课件复用缺少原教学输入。')
        for page in plan['pages']:page.pop('previewAsset',None)
    if actual!=approved:
        raise RuntimeError('当前教学输入已变化，用户批准的旧临时PPT不能直接复用；请由当前已授权作者处理具体修改。')
    from pptx import Presentation
    deck=Presentation(destination)
    if len(deck.slides)!=len(actual['pages']):raise ValueError('临时课件真实页数不一致。')
    for slide,page in zip(deck.slides,actual['pages']):
        expected=''.join(s['text']for s in page['sentences'])
        if ''.join(slide.notes_slide.notes_text_frame.text.split())!=''.join(expected.split()):
            raise ValueError('临时PPT真实备注与原讲稿不一致。')
    from .mooc_ppt_binding import bind_approved_temporary_viewports
    bind_approved_temporary_viewports(destination,actual,manifest['viewportBindingsPath'])
    if not Path(manifest['course_structure']).is_file():raise ValueError('临时课件实际课程结构缺失。')
    return {**manifest,'manifest':str(path),'request':request,'reuseSource':'explicit_user_approved_temporary_deck'}
