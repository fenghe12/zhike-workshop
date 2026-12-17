"""Select the latest actual review for each page while retaining every attempt."""
import json
import re
from pathlib import Path


def current_inspections(directory, expected_pages=None):
    latest={}
    for path in sorted(Path(directory).rglob('review.json'),key=lambda p:p.stat().st_mtime_ns):
        value=json.loads(path.read_text());page=value.get('pageId')
        if page is None:
            numbers=re.findall(r'\d+',Path(value.get('html','')).stem)
            if numbers:page=int(numbers[-1])
        if not isinstance(page,int) or isinstance(page,bool) or page<1:
            raise ValueError('实际页面审阅缺少可定位的页码。')
        latest[page]=(path,value)
    if expected_pages is not None and set(latest)!=set(range(1,expected_pages+1)):
        raise ValueError('尚未对联合规划中的全部实际页面执行视觉审阅。')
    return [(page,*latest[page]) for page in sorted(latest)]


def require_current_inspections(directory,expected_pages):
    current=current_inspections(directory,expected_pages)
    for page,path,review in current:
        if review.get('issues') or review.get('inspectionStatus')!='reviewed':
            raise ValueError(f'第 {page} 页最新实际画面审阅尚未通过。')
        if review.get('nativeReviewProtocolVersion',0)>=2:
            expected=review.get('expectedObjectIds',[]);objects=review.get('objectAssessments',[])
            if len(objects)!=len(expected)or {row.get('objectId')for row in objects}!=set(expected)or any(row.get('status')!='satisfied'for row in objects):
                raise ValueError(f'第 {page} 页尚未逐项满足全部原教学对象。')
            if review.get('sourceVerificationRequired')and not Path(review.get('actualSourceVerification','')).is_file():
                raise ValueError(f'第 {page} 页缺少实际审阅意见的来源复查记录。')
        snapshots=review.get('inspectedInputSnapshots')
        if not isinstance(snapshots,list) or not snapshots:
            raise ValueError(f'第 {page} 页缺少实际页面与素材的审阅输入记录。')
        for pair in snapshots:
            original,snapshot=Path(pair['original']),Path(pair['snapshot'])
            if not original.is_file() or not snapshot.is_file() or original.read_bytes()!=snapshot.read_bytes():
                raise ValueError(f'第 {page} 页课件或素材在审阅后发生变化，需要重新审阅。')
    return current
