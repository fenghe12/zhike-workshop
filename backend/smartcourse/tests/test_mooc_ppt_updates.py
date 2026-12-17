"""Actual PPTX geometry/update fixtures, not teaching or course approval."""
import os
import tempfile
import unittest
from pathlib import Path

from app.mooc_ppt_binding import insert_actual_keyframes
from app.narrated_document import prepare_narrated_document


class NativeKeyframeUpdateChecks(unittest.TestCase):
    def test_narration_copy_keeps_the_native_design_font(self):
        from pptx import Presentation
        from app.narrated_document import prepare_narrated_document
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as folder:
            root=Path(folder);source=root/'source';source.mkdir()
            deck=Presentation();slide=deck.slides.add_slide(deck.slide_layouts[6])
            shape=slide.shapes.add_textbox(100000,200000,2000000,1000000)
            run=shape.text_frame.paragraphs[0].add_run();run.text='Actual native font fixture';run.font.name='Courier New'
            before=shape._element.xml;deck.save(source/'translated.pptx')
            target=prepare_narrated_document(source,root/'narrated',{'pages':[{'page_id':1,'script_text':'实际备注。'}]},'zh-CN',preserve_native_layout=True)
            actual=Presentation(target).slides[0]
            self.assertEqual(actual.shapes[0]._element.xml,before)
            self.assertIn('实际备注。',actual.notes_slide.notes_text_frame.text)

    def test_repeated_media_revision_keeps_the_real_viewport_and_other_shapes(self):
        from pptx import Presentation
        from PIL import Image
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as folder:
            root=Path(folder)
            first,second=root/'first.png',root/'second.png'
            Image.new('RGB',(100,100),'red').save(first)
            Image.new('RGB',(100,100),'blue').save(second)
            deck=Presentation();slide=deck.slides.add_slide(deck.slide_layouts[6])
            original=slide.shapes.add_picture(str(first),100000,200000,width=1000000,height=1000000)
            original_id=original.shape_id
            label=slide.shapes.add_textbox(2000000,200000,1000000,1000000);label.text='Unchanged teaching label'
            label_xml=label._element.xml
            box={'x':original.left/deck.slide_width*1920,'y':original.top/deck.slide_height*1080,
                 'width':original.width/deck.slide_width*1920,'height':original.height/deck.slide_height*1080}
            output=root/'actual.pptx';deck.save(output)
            binding={'1':{'unitId':'actual-fixture-unit','shapeId':original_id,'box':box}}
            insert_actual_keyframes(output,{1:first},binding)
            insert_actual_keyframes(output,{1:second},binding)
            current=Presentation(output).slides[0]
            self.assertEqual(len(current.shapes),2)
            self.assertEqual(next(s for s in current.shapes if s.has_text_frame)._element.xml,label_xml)
            picture=next(s for s in current.shapes if s.name=='MANIM_VIEWPORT_actual-fixture-unit')
            self.assertEqual((picture.left,picture.top,picture.width,picture.height),(100000,200000,1000000,1000000))
            import io
            with Image.open(io.BytesIO(picture.image.blob))as image:self.assertEqual(image.getpixel((0,0)),(0,0,255))
            changed=Presentation(output);next(s for s in changed.slides[0].shapes if s.name.startswith('MANIM_VIEWPORT_')).left+=20000
            changed.save(output)
            with self.assertRaisesRegex(ValueError,'图像位置已经改变'):
                insert_actual_keyframes(output,{1:first},binding)
