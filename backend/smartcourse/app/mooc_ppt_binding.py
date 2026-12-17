"""Bind actual PPT figures to joint Manim viewports without imposing a layout."""
import json
from pathlib import Path


def bind_actual_viewports(pptx_path, joint_plan, inspection_directory):
    from pptx import Presentation
    deck=Presentation(pptx_path);bindings={}
    inspected=[]
    from .native_ppt_inspections import require_current_inspections
    for page_id,path,review in require_current_inspections(inspection_directory,len(joint_plan['pages'])):
        for item in review.get('actualImageElements',[]):
            if item.get('alt','').startswith('MANIM_VIEWPORT_'):inspected.append((item,review))
    for page in joint_plan['pages']:
        if page['visualKind']!='manim':continue
        marker='MANIM_VIEWPORT_'+page['unitId']
        matching=[(item,review) for item,review in inspected if item['alt']==marker]
        if len(matching)!=1:raise ValueError('实际课件未唯一标识动态教学区域：'+page['unitId'])
        item,review=matching[0]
        boxes=[item]+([item['containedBox']] if item.get('containedBox') else [])
        expected=[{'x':box['x']/1280*1920,'y':box['y']/720*1080,
                   'width':box['width']/1280*1920,'height':box['height']/720*1080} for box in boxes]
        candidates=[]
        for shape in deck.slides[page['page_id']-1].shapes:
            if not hasattr(shape,'image'):continue
            box={'x':shape.left/deck.slide_width*1920,'y':shape.top/deck.slide_height*1080,
                 'width':shape.width/deck.slide_width*1920,'height':shape.height/deck.slide_height*1080}
            error=min(max(abs(box[k]-target[k]) for k in box) for target in expected)
            candidates.append((error,shape.shape_id,box))
        candidates.sort(key=lambda x:x[0])
        if not candidates or candidates[0][0]>5:
            raise ValueError('HTML 动态教学图像与实际 PPTX 图像位置不一致，必须修订实际课件。')
        if len([c for c in candidates if c[0]<=5])!=1:
            raise ValueError('实际 PPT 动态教学区域对应多个图像对象，需要处理重叠或明确对应关系。')
        _,identifier,box=candidates[0]
        if box['width']<=0 or box['height']<=0 or box['x']<0 or box['y']<0 or box['x']+box['width']>1921 or box['y']+box['height']>1081:
            raise ValueError('实际动态教学区域超出课件页面。')
        bindings[str(page['page_id'])]={'unitId':page['unitId'],'shapeId':identifier,'box':box,
            'source':'actual_pptx_shape_matched_to_rendered_html_geometry','inspection':str(review['image'])}
    return bindings


def insert_actual_keyframes(pptx_path, frames, bindings):
    from pptx import Presentation
    from PIL import Image,ImageOps
    deck=Presentation(pptx_path)
    for page_id,frame in frames.items():
        binding=bindings[str(page_id)];slide=deck.slides[int(page_id)-1]
        marker='MANIM_VIEWPORT_'+binding['unitId']
        matches=[shape for shape in slide.shapes if shape.name==marker]
        if not matches:matches=[shape for shape in slide.shapes if shape.shape_id==binding['shapeId']]
        if len(matches)!=1:raise ValueError('更新关键帧时实际 PPT 图像对象不存在。')
        original=matches[0];position=slide.shapes._spTree.index(original._element)
        box=binding['box'];size=(max(1,round(box['width'])),max(1,round(box['height'])))
        actual={'x':original.left/deck.slide_width*1920,'y':original.top/deck.slide_height*1080,
                'width':original.width/deck.slide_width*1920,'height':original.height/deck.slide_height*1080}
        if any(abs(actual[key]-box[key])>1 for key in actual):
            raise ValueError('更新关键帧前发现实际教学图像位置已经改变，需要重新检查课件布局。')
        with Image.open(frame) as image:
            image=image.convert('RGB');background=image.getpixel((0,0));contained=ImageOps.contain(image,size)
            canvas=Image.new('RGB',size,background);canvas.paste(contained,((size[0]-contained.width)//2,(size[1]-contained.height)//2))
        asset=Path(frame).with_name(binding['unitId']+'-ppt-keyframe.png');canvas.save(asset)
        replacement=slide.shapes.add_picture(str(asset),original.left,original.top,width=original.width,height=original.height)
        replacement.name='MANIM_VIEWPORT_'+binding['unitId']
        element=replacement._element
        full_page=all(abs(actual[key]-expected)<1 for key,expected in {'x':0,'y':0,'width':1920,'height':1080}.items())
        if full_page:
            # add_picture appended the actual full-frame image above every
            # native text/fill layer. Keep that order for mathematical frames.
            slide.shapes._spTree.remove(original._element)
            binding['keyframeLayer']='topmost_actual_full_slide_math_frame'
            binding['visibleMathTextEditability']='rendered_image; native layout source is preserved separately'
        else:
            slide.shapes._spTree.remove(element)
            slide.shapes._spTree.remove(original._element)
            slide.shapes._spTree.insert(position,element)
    target=Path(pptx_path);pending=target.with_name('.'+target.stem+'.keyframes.pptx')
    deck.save(pending);pending.replace(target)


def bind_approved_temporary_viewports(pptx_path,joint_plan,bindings_path):
    """Check real named PPTX pictures for the explicitly approved temporary deck."""
    from pptx import Presentation
    deck=Presentation(pptx_path)
    bindings=json.loads(Path(bindings_path).read_text())
    required={str(p['page_id']):p for p in joint_plan['pages']if p['visualKind']=='manim'}
    if set(bindings)!=set(required):raise ValueError('临时课件数学视口集合与原分镜不一致。')
    for page_id,page in required.items():
        marker='MANIM_VIEWPORT_'+page['unitId']
        candidates=[s for s in deck.slides[int(page_id)-1].shapes if s.name==marker and hasattr(s,'image')]
        if len(candidates)!=1:raise ValueError('实际临时课件数学图片对象必须唯一：'+marker)
        shape=candidates[0]
        actual={'x':shape.left/deck.slide_width*1920,'y':shape.top/deck.slide_height*1080,
                'width':shape.width/deck.slide_width*1920,'height':shape.height/deck.slide_height*1080}
        if any(abs(actual[k]-bindings[page_id]['box'][k])>.01 for k in actual):
            raise ValueError('临时课件实际数学图片位置已变化，需要重新检查。')
        bindings[page_id]['shapeId']=shape.shape_id
    return bindings
