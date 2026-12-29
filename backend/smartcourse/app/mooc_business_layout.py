"""Read the explicit layout measured from the current actual final composition."""
import json
from pathlib import Path
def actual_final_business_layout(root,code):
    path=Path(root)/'s5'/code/'mooc-manim/mixed-course.json'
    record=json.loads(path.read_text())
    layout=record.get('actualFinalLayout')
    if not isinstance(layout,dict) or layout.get('renderer')!='original-business-side-panel':
        raise ValueError('Current actual final video has no explicit original-business layout record.')
    for key in ('nativePptRegion','avatarRegion','captionRegion'):
        box=layout.get(key)
        if not isinstance(box,list) or len(box)!=4 or any(not isinstance(v,(int,float)) for v in box):
            raise ValueError('Current actual final region is absent or malformed: '+key)
    return layout
